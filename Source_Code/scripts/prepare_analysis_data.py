#!/usr/bin/env python3
"""Extract the analysis-sufficient run records from verified result archives."""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path


SELECTIONS = (
    ("primary/config", "primary/config"),
    ("primary/main/results", "primary/main/results"),
    ("primary/p0/results", "primary/p0/results"),
    ("followup/config", "followup/config"),
    ("followup/active/results", "followup/active/results"),
    ("followup/frozen/results", "followup/frozen/results"),
)


def copy_tree(source: Path, destination: Path) -> None:
    if not source.is_dir():
        raise SystemExit(f"missing source directory: {source}")
    shutil.copytree(source, destination, dirs_exist_ok=True)


def json_count(directory: Path) -> int:
    return sum(1 for path in directory.glob("*.json") if path.is_file())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--primary-extracted", type=Path, required=True)
    parser.add_argument("--followup-extracted", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    primary = args.primary_extracted.resolve()
    followup = args.followup_extracted.resolve()
    output = args.output.resolve()
    if output.exists():
        raise SystemExit(f"refusing to overwrite existing directory: {output}")

    copy_tree(primary / "config", output / "primary/config")
    copy_tree(primary / "main/results", output / "primary/main/results")
    copy_tree(primary / "p0/results", output / "primary/p0/results")
    copy_tree(followup / "config", output / "followup/config")
    copy_tree(followup / "active/results", output / "followup/active/results")
    copy_tree(followup / "frozen/results", output / "followup/frozen/results")

    counts = {
        "primary_main_results": json_count(output / "primary/main/results"),
        "primary_p0_results": json_count(output / "primary/p0/results"),
        "followup_active_results": json_count(output / "followup/active/results"),
        "followup_frozen_results": json_count(output / "followup/frozen/results"),
    }
    expected = {
        "primary_main_results": 20875,
        "primary_p0_results": 4625,
        "followup_active_results": 3000,
        "followup_frozen_results": 800,
    }
    if counts != expected:
        raise SystemExit(f"unexpected run-record counts: {counts}; expected {expected}")
    (output / "DATASET_MANIFEST.json").write_text(
        json.dumps({"schema": "mesa-analysis-data-v1", "counts": counts}, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"prepared {output}: {sum(counts.values())} run records")


if __name__ == "__main__":
    main()
