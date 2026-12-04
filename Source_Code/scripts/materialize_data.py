#!/usr/bin/env python3
"""Safely and atomically materialize compact release data bundles."""
from __future__ import annotations

import argparse
import os
import shutil
import tarfile
from pathlib import Path


EXPECTED = {
    "primary_main": 20875,
    "primary_p0_results": 4625,
    "primary_configs": 3,
    "followup_active": 3000,
    "followup_frozen": 800,
    "followup_configs": 3,
    "generated_maps": 178,
    "generated_scenarios": 1424,
    "bridge_raw_archive": 1,
    "breadth_runlevel": 1,
}


def safe_extract(archive_path: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    root = destination.resolve()
    with tarfile.open(archive_path, "r:gz") as archive:
        members = archive.getmembers()
        for member in members:
            if member.issym() or member.islnk() or member.isdev():
                raise SystemExit(f"unsafe archive member type: {member.name}")
            target = (destination / member.name).resolve()
            if not target.is_relative_to(root):
                raise SystemExit(f"unsafe archive path: {member.name}")
        extract_kwargs = {"members": members}
        if hasattr(tarfile, "data_filter"):
            extract_kwargs["filter"] = "data"
        archive.extractall(destination, **extract_kwargs)


def count(root: Path, pattern: str) -> int:
    if not root.exists():
        return 0
    return sum(1 for _ in root.rglob(pattern))


def census(destination: Path) -> dict[str, int]:
    release = destination / "data_release"
    return {
        "primary_main": count(release / "revision/primary/main", "*.json"),
        "primary_p0_results": count(release / "revision/primary/p0/results", "*.json"),
        "primary_configs": count(release / "revision/primary/config", "*.json"),
        "followup_active": count(release / "revision/followup/active", "*.json"),
        "followup_frozen": count(release / "revision/followup/frozen", "*.json"),
        "followup_configs": count(release / "revision/followup/config", "*.json"),
        "generated_maps": count(release / "generated_maps", "*.map"),
        "generated_scenarios": count(release / "generated_maps", "*.scen"),
        "bridge_raw_archive": int((destination / "bridge_analysis/raw/bridge_results.tgz").is_file()),
        "breadth_runlevel": int((release / "breadth/runlevel_all.csv.gz").is_file()),
    }


def atomic_replace_dir(staging: Path, destination: Path) -> None:
    backup = destination.parent / f".materialized.old-{os.getpid()}"
    if backup.exists():
        shutil.rmtree(backup)
    if destination.exists():
        destination.rename(backup)
    try:
        staging.rename(destination)
    except Exception:
        if backup.exists() and not destination.exists():
            backup.rename(destination)
        raise
    finally:
        if backup.exists():
            shutil.rmtree(backup)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--artifact-root", type=Path, default=Path(__file__).absolute().parents[2]
    )
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    # Keep an explicitly supplied Windows drive alias (for example, a short
    # mapped path) instead of expanding it back to a path that may exceed the
    # legacy MAX_PATH limit.
    root = args.artifact_root.absolute()
    data = root / "Data"
    destination = data / "materialized"

    if destination.exists() and not args.force:
        existing = census(destination)
        if existing == EXPECTED:
            print(f"Materialized data already exists and passed census: {destination}")
            print(existing)
            return
        print(f"Incomplete materialization found; rebuilding: {existing}")

    staging = data / f".materialized.tmp-{os.getpid()}"
    if staging.exists():
        shutil.rmtree(staging)
    try:
        release = staging / "data_release"
        safe_extract(data / "Bundles/revision_records.tar.gz", release)
        safe_extract(data / "Bundles/generated_instances.tar.gz", release)
        safe_extract(data / "Bundles/bridge_records.tar.gz", staging)
        shutil.copytree(data / "Breadth", release / "breadth")
        shutil.copytree(data / "Benchmarks", release / "benchmarks")
        shutil.copytree(data / "Frozen_Configs", release / "frozen_configs")

        checks = census(staging)
        if checks != EXPECTED:
            raise SystemExit(f"materialized census mismatch: {checks} != {EXPECTED}")
        atomic_replace_dir(staging, destination)
    finally:
        if staging.exists():
            shutil.rmtree(staging)

    print(f"Materialized compact data: {destination}")
    print(checks)


if __name__ == "__main__":
    main()
