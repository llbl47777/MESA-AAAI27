#!/usr/bin/env python3
"""Fail-closed audit for the <=50 MB compact AAAI artifact."""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import tarfile
from pathlib import Path

from check_paper_data import audit_breadth


def require(value: bool, message: str) -> None:
    if not value:
        raise SystemExit(f"COMPACT DATA AUDIT FAILED: {message}")


def json_files(path: Path) -> list[Path]:
    return sorted(path.rglob("*.json"))


def gz_rows(path: Path) -> int:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        return sum(1 for _ in csv.DictReader(handle))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--bridge-root", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    data = args.data_root.resolve()
    revision = data / "revision"
    breadth = data / "breadth"

    main_records = json_files(revision / "primary/main/results")
    p0_records = json_files(revision / "primary/p0/results")
    active = json_files(revision / "followup/active/results")
    frozen = json_files(revision / "followup/frozen/results")
    require(len(main_records) == 20875, f"primary main count {len(main_records)}")
    require(len(p0_records) == 4625, f"P0 result count {len(p0_records)}")
    require(len(active) == 3000, f"follow-up active count {len(active)}")
    require(len(frozen) == 800, f"follow-up frozen count {len(frozen)}")

    failures = 0
    valid_hashes = 0
    for path in p0_records:
        record = json.loads(path.read_text(encoding="utf-8"))
        if record.get("status") != "ok":
            failures += 1
        else:
            digest = str(record.get("p0_sha256", ""))
            require(len(digest) == 64, f"invalid P0 digest in {path.name}")
            valid_hashes += 1
    require((valid_hashes, failures) == (4605, 20),
            f"P0 census {(valid_hashes, failures)}")

    dep = json.loads((revision / "followup/primary_dependencies.json").read_text(encoding="utf-8"))
    require(len(dep.get("files", {})) == 2001, "follow-up dependency ledger is not 2001 hashes")
    require(len(dep.get("cells", {})) == 1000, "follow-up dependency cell ledger is not 1000")

    breadth_report = audit_breadth(breadth / "runlevel_all.csv.gz")
    require(gz_rows(breadth / "runlevel_supplement.csv.gz") == 24625,
            "historical supplement run-level count")
    maps = list((data / "generated_maps").rglob("*.map"))
    scenarios = list((data / "generated_maps").rglob("*.scen"))
    require((len(maps), len(scenarios)) == (178, 1424), "generated instance census")

    archives = list((data / "benchmarks").glob("*.tar.gz"))
    require(len(archives) == 1, "MovingAI archive count")
    with tarfile.open(archives[0], "r:gz") as archive:
        names = [m.name for m in archive.getmembers() if m.isfile()]
    require((sum(n.endswith(".map") for n in names), sum(n.endswith(".scen") for n in names))
            == (33, 825), "MovingAI instance census")

    bridge = args.bridge_root.resolve() / "bridge_runlevel.csv.gz"
    require(gz_rows(bridge) == 10000, "bridge run-level count")
    require(not any((breadth / "trajectories").rglob("*.traj")),
            "compact tier unexpectedly contains raw trajectories")
    require(not any((revision / "primary/p0/paths").rglob("*.paths")),
            "compact tier unexpectedly contains full P0 paths")

    report = {
        "tier": "compact",
        "revision": {"primary_main": len(main_records), "p0_results": len(p0_records),
                     "p0_valid_hash_ledger": valid_hashes, "p0_failures": failures,
                     "followup_active": len(active), "followup_frozen": len(frozen)},
        "breadth": breadth_report,
        "generated_instances": {"maps": len(maps), "scenarios": len(scenarios)},
        "bridge_rows": 10000,
        "omitted_by_design": ["4605 P0 path payloads", "7500 raw trajectory files"],
    }
    payload = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload, encoding="utf-8")
    print(payload, end="")
    print("Compact paper-data audit: PASS")


if __name__ == "__main__":
    main()
