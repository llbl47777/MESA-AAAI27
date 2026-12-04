#!/usr/bin/env python3
"""Run and verify the real 5-P0/46-search revision smoke battery."""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RUN_ROOT = ROOT / "artifact_runs/smoke"
CONFIG = RUN_ROOT / "revision_smoke.json"


def call(*args: str) -> None:
    subprocess.run([sys.executable, *args], cwd=ROOT, check=True)


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def result_files() -> list[Path]:
    return sorted((RUN_ROOT / "results").glob("*.json"))


def main() -> None:
    call("experiments/gen_revision.py")
    call("experiments/validate_revision.py")
    source = ROOT / "experiments/configs/revision_smoke.json"
    cfg = json.loads(source.read_text(encoding="utf-8"))
    cfg["results_dir"] = str((RUN_ROOT / "results").resolve())
    cfg["workdir"] = str((RUN_ROOT / "work").resolve())
    cfg["p0_results_dir"] = str((RUN_ROOT / "results").resolve())
    for block in cfg["blocks"]:
        for run in block["runs"]:
            for key in ("input_paths", "output_paths"):
                if run.get(key):
                    run[key] = str((RUN_ROOT / run[key]).resolve())
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")

    runner = "experiments/runner.py"
    call(runner, "--config", str(CONFIG), "--root", str(ROOT), "--only", "I0")
    call(runner, "--config", str(CONFIG), "--root", str(ROOT), "--only", "R")

    records = []
    for path in result_files():
        try:
            records.append((path, json.loads(path.read_text(encoding="utf-8"))))
        except json.JSONDecodeError as exc:
            raise SystemExit(f"invalid JSON {path}: {exc}") from exc
    if len(records) != 51:
        raise SystemExit(f"expected 51 smoke records, found {len(records)}")
    failed = [(p.name, r.get("status")) for p, r in records if r.get("status") != "ok"]
    if failed:
        raise SystemExit(f"non-ok smoke records: {failed[:10]}")

    p0_by_id: dict[str, tuple[Path, str]] = {}
    for _, record in records:
        if not record.get("p0_generate"):
            continue
        p0_path = Path(record["p0_path"])
        if not p0_path.is_absolute():
            p0_path = ROOT / p0_path
        if not p0_path.is_file():
            raise SystemExit(f"missing P0 file: {p0_path}")
        p0_by_id[record["run_id"]] = (p0_path, digest(p0_path))
    if len(p0_by_id) != 5:
        raise SystemExit(f"expected five P0 producers, found {len(p0_by_id)}")

    for _, record in records:
        if record.get("p0_generate"):
            continue
        producer = record.get("p0_run_id")
        if producer not in p0_by_id:
            raise SystemExit(f"unknown P0 producer: {producer}")
        expected = p0_by_id[producer][1]
        observed = record.get("p0_sha256")
        if observed != expected:
            raise SystemExit(f"P0 hash mismatch in {record['run_id']}")
    print("PASS: 5 P0 records, 46 search records, shared-P0 hashes verified")


if __name__ == "__main__":
    main()
