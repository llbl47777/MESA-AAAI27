#!/usr/bin/env python3
"""Rebuild the supplement's six-row development-screening table from JSON."""
from __future__ import annotations

import argparse
import json
from pathlib import Path


ARMS = {
    "long": "longest",
    "ldel": "least_delayed",
    "mixer": "mixer",
    "bgse": "gated_bandit",
}


def select(summary: dict[str, dict[str, object]], suffix: str) -> dict[str, object]:
    matches = [value for key, value in summary.items() if key.endswith(f"_{suffix}")]
    if len(matches) != 1:
        raise SystemExit(f"expected one '*_{suffix}' record, found {len(matches)}")
    value = matches[0]
    return {"delay_percent": float(value["delay%"]), "n": int(value["n"])}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development-root", type=Path, default=Path("development"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    rows = []
    inputs = sorted((args.development_root / "results").glob("accept_cucb_*.json"))
    inputs = [path for path in inputs if path.name != "accept_cucb_serial_verdict.json"]
    if len(inputs) != 6:
        raise SystemExit(f"expected six development-screen JSON files, found {len(inputs)}")

    for path in inputs:
        payload = json.loads(path.read_text(encoding="utf-8"))
        arguments = payload["args"]
        summary = payload["summary"]
        arms = {label: select(summary, key) for key, label in ARMS.items()}
        sample_sizes = sorted({int(value["n"]) for value in arms.values()})
        if len(sample_sizes) != 1 or sample_sizes[0] not in {6, 9}:
            raise SystemExit(f"{path.name}: inconsistent or unexpected paired sample sizes {sample_sizes}")
        rows.append({
            "map": arguments["map"],
            "agents": int(arguments["agents"]),
            "paired_instances": sample_sizes[0],
            "arms": arms,
            "source": f"development/results/{path.name}",
        })

    report = {"schema": "mesa-development-screen-v1", "rows": rows}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8", newline="\n")
    print(f"wrote {args.out}")
    print("paired sample sizes:", {row["map"]: row["paired_instances"] for row in rows})


if __name__ == "__main__":
    main()
