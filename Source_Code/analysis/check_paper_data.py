#!/usr/bin/env python3
"""Fail-closed audit of the data needed by the paper and supplement.

This script deliberately recomputes the generated-map and anytime headline
values from run-level records.  Other high-dimensional/bootstrap results are
recomputed by ``aggregate_revision_final.py`` and ``regen_table1.py`` from the
same release in ``scripts/reproduce_all.py``.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import csv
import gzip
import hashlib
import json
import math
import os
import statistics
import tarfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Iterable


EXPECTED_BATCHES = {"A": 57000, "B": 7500, "E0": 2000, "G": 78960, "L": 1200}
EXPECTED_FAMILIES = {
    "grandom": (150, 17.2),
    "gpogr": (25, 16.1),
    "gtiles": (120, 12.2),
    "gware": (150, 10.2),
    "gmazeb": (120, 5.8),
    "gpogm": (25, 5.6),
    "groom": (150, 4.8),
    "gmaze": (150, 1.8),
}
EXPECTED_ANYTIME = {
    "rr5_v5": [0.8572767201779738, 0.8396141479099679, 0.8331182489771747,
                0.8306516315349555, 0.815529543796389],
    "full": [0.8370658544700673, 0.8216590790534453, 0.823267156834816,
             0.8469767783180435, 0.8275977769585794],
    "rr20_v5": [0.8728350359708897, 0.8618516802776178, 0.8566284048631179,
                0.866974267961478, 0.8557431944861589],
    "rr50_v5": [0.8704946772932, 0.8722429821363471, 0.8982381056393361,
                0.9021149142166802, 0.9139002407828757],
}
CHECKPOINTS = (60, 120, 180, 240, 300)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"DATA AUDIT FAILED: {message}")


def read_gzip_csv(path: Path) -> Iterable[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        yield from csv.DictReader(handle)


def median(values: Iterable[float]) -> float:
    return float(statistics.median(values))


def hodges_lehmann(values: list[float]) -> float:
    require(bool(values), "Hodges-Lehmann estimator received an empty sample")
    walsh = [(values[i] + values[j]) / 2.0
             for i in range(len(values)) for j in range(i, len(values))]
    return median(walsh)


def family_of(map_name: str) -> str:
    for family in ("gmazeb", "gmaze", "gpogm", "gpogr", "grandom", "groom", "gtiles", "gware"):
        if map_name.startswith(family):
            return family
    raise ValueError(f"unknown generated-map family: {map_name}")


def audit_breadth(path: Path) -> dict[str, object]:
    rows = 0
    batches: Counter[str] = Counter()
    generated: dict[tuple[str, str, int, int, int], dict[str, float]] = defaultdict(dict)
    anytime: dict[tuple[str, str, int], dict[str, dict[int, list[float]]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(list))
    )
    needed_arms = set(EXPECTED_ANYTIME) | {"stock"}

    for row in read_gzip_csv(path):
        rows += 1
        batch = row["batch"]
        batches[batch] += 1
        if batch == "G" and row["arm"] in {"stock", "rr5_v5"} and row["status"] == "ok":
            delay = row.get("delay", "")
            if delay:
                key = (row["host"], row["map"], int(row["N"]), int(row["scen"]), int(row["rep"]))
                generated[key][row["arm"]] = float(delay)
        if batch == "B" and row["arm"] in needed_arms and row["status"] == "ok":
            key = (row["host"], row["map"], int(row["N"]))
            for checkpoint in CHECKPOINTS:
                value = row.get(f"traj_d{checkpoint}", "")
                if value:
                    anytime[key][row["arm"]][checkpoint].append(float(value))

    require(rows == 146660, f"runlevel_all row count is {rows}, expected 146660")
    require(dict(batches) == EXPECTED_BATCHES,
            f"batch census is {dict(batches)}, expected {EXPECTED_BATCHES}")

    per_map: dict[tuple[str, str], list[float]] = defaultdict(list)
    for (host, map_name, _agents, _scenario, _rep), arms in generated.items():
        if "stock" in arms and "rr5_v5" in arms:
            per_map[(host, map_name)].append(
                100.0 * math.log((arms["rr5_v5"] + 1.0) / (arms["stock"] + 1.0))
            )
    map_effects = {(host, map_name): hodges_lehmann(values)
                   for (host, map_name), values in per_map.items()}
    require(len(map_effects) == 890, f"generated host-map effects: {len(map_effects)}, expected 890")
    improved = sum(value < 0 for value in map_effects.values())
    require(improved == 841, f"generated improvements: {improved}/890, expected 841/890")

    family_values: dict[str, list[float]] = defaultdict(list)
    for (_host, map_name), effect in map_effects.items():
        family_values[family_of(map_name)].append(effect)
    family_summary: dict[str, dict[str, float | int]] = {}
    for family, (expected_n, expected_reduction) in EXPECTED_FAMILIES.items():
        values = family_values[family]
        log_point = median(values)
        reduction = 100.0 * (1.0 - math.exp(log_point / 100.0))
        require(len(values) == expected_n, f"{family}: {len(values)} points, expected {expected_n}")
        require(abs(reduction - expected_reduction) <= 0.06,
                f"{family}: {reduction:.4f}% does not round to paper value {expected_reduction:.1f}%")
        family_summary[family] = {"n": len(values), "hl_log_point_median": log_point,
                                  "reduction_percent": reduction}

    anytime_summary: dict[str, list[float]] = {}
    require(len(anytime) == 50, f"anytime cells: {len(anytime)}, expected 50")
    for arm, expected in EXPECTED_ANYTIME.items():
        ratios: list[float] = []
        for checkpoint_index, checkpoint in enumerate(CHECKPOINTS):
            cell_ratios = []
            for arms in anytime.values():
                if arms[arm][checkpoint] and arms["stock"][checkpoint]:
                    cell_ratios.append(median(arms[arm][checkpoint]) / median(arms["stock"][checkpoint]))
            require(len(cell_ratios) == 50,
                    f"{arm} at {checkpoint}s has {len(cell_ratios)} cells, expected 50")
            value = median(cell_ratios)
            require(abs(value - expected[checkpoint_index]) < 1e-12,
                    f"{arm} at {checkpoint}s: {value}, expected {expected[checkpoint_index]}")
            ratios.append(value)
        anytime_summary[arm] = ratios

    return {
        "rows": rows,
        "batches": dict(sorted(batches.items())),
        "generated": {"host_map_estimates": 890, "improved": improved,
                      "families": family_summary},
        "anytime_ratios": anytime_summary,
    }


def count_csv_rows(path: Path) -> int:
    return sum(1 for _ in read_gzip_csv(path))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def audit_primary_p0(revision: Path) -> dict[str, int]:
    result_files = sorted((revision / "primary/p0/results").glob("*.json"))
    path_root = revision / "primary/p0/paths"
    path_files = sorted(path_root.rglob("*.paths"))
    require(len(result_files) == 4625,
            f"primary P0 result files: {len(result_files)}, expected 4625")
    require(len(path_files) == 4605,
            f"primary P0 path files: {len(path_files)}, expected 4605")

    expected: dict[Path, str] = {}
    failures = 0
    for result_file in result_files:
        record = json.loads(result_file.read_text(encoding="utf-8"))
        if record.get("status") != "ok":
            failures += 1
            continue
        path_name = Path(str(record["p0_path"])).name
        local_path = path_root / str(record["sota"]) / path_name
        require(local_path.is_file(), f"missing shared-start path {local_path}")
        expected[local_path] = str(record["p0_sha256"])
    require(failures == 20, f"primary P0 failures: {failures}, expected 20")
    require(len(expected) == 4605,
            f"successful primary P0 dependencies: {len(expected)}, expected 4605")
    require(set(expected) == set(path_files), "P0 path directory has missing or unreferenced files")

    workers = min(16, max(4, os.cpu_count() or 4))
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
        actual = dict(zip(expected, executor.map(sha256, expected, chunksize=8)))
    mismatches = [path for path, digest in actual.items() if digest != expected[path]]
    require(not mismatches,
            f"P0 SHA-256 mismatches: {', '.join(str(path) for path in mismatches[:5])}")
    return {"result_records": len(result_files), "valid_paths": len(path_files),
            "validation_failures": failures, "sha256_mismatches": 0}


def audit_followup_dependencies(revision: Path) -> dict[str, int]:
    followup = revision / "followup"
    dependency_file = followup / "primary_dependencies.json"
    audit_file = followup / "primary_dependency_audit.json"
    require(dependency_file.is_file(), f"missing follow-up dependency ledger {dependency_file}")
    require(audit_file.is_file(), f"missing follow-up dependency audit {audit_file}")
    payload = json.loads(dependency_file.read_text(encoding="utf-8"))
    dependencies = payload.get("files", {})
    require(len(dependencies) == 2001,
            f"follow-up primary dependency hashes: {len(dependencies)}, expected 2001")
    run_root = Path(str(payload["primary_run_dir"]))
    path_dependencies: dict[Path, str] = {}
    result_dependencies: dict[Path, str] = {}
    config_digest: str | None = None
    for remote_name, digest in dependencies.items():
        relative = Path(remote_name).relative_to(run_root)
        if relative.parts[:2] == ("p0", "results"):
            local = revision / "primary/p0/results" / Path(*relative.parts[2:])
            result_dependencies[local] = str(digest)
        elif relative.parts[0] == "p0":
            local = revision / "primary/p0/paths" / Path(*relative.parts[1:])
            path_dependencies[local] = str(digest)
        elif relative.as_posix() == "config/p0.json":
            local = revision / "primary/config/p0.json"
            config_digest = str(digest)
        else:
            require(False, f"unexpected frozen follow-up dependency {relative}")
        require(local.is_file(), f"missing frozen follow-up dependency {local}")
    require(len(path_dependencies) == 1000,
            f"frozen P0 path dependencies: {len(path_dependencies)}, expected 1000")
    require(len(result_dependencies) == 1000,
            f"frozen P0 result dependencies: {len(result_dependencies)}, expected 1000")
    require(config_digest is not None, "frozen P0 configuration dependency is missing")

    # The scientific path files are byte-identical to the frozen inputs and can
    # therefore be checked against their original run-time digests.  The JSON
    # result records and p0.json have provenance strings normalized for public release
    # review, so their original byte digests are retained as evidence but are
    # validated below through their immutable scientific identifiers instead.
    workers = min(16, max(4, os.cpu_count() or 4))
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
        actual = dict(zip(path_dependencies,
                          executor.map(sha256, path_dependencies, chunksize=8)))
    mismatches = [path for path, digest in actual.items()
                  if digest != path_dependencies[path]]
    require(not mismatches,
            f"follow-up P0 path SHA-256 mismatches: "
            f"{', '.join(str(path) for path in mismatches[:5])}")

    cells = payload.get("cells", {})
    require(len(cells) == 1000,
            f"follow-up dependency cells: {len(cells)}, expected 1000")
    seen_paths: set[Path] = set()
    seen_results: set[Path] = set()
    for cell_id, cell in cells.items():
        require(cell.get("status") == "ok", f"follow-up dependency cell failed: {cell_id}")
        result_path = revision / "primary/p0/results" / f"{cell_id}.json"
        require(result_path in result_dependencies,
                f"dependency ledger does not bind P0 result {result_path}")
        record = json.loads(result_path.read_text(encoding="utf-8"))
        path_file = (revision / "primary/p0/paths" / str(record["sota"])
                     / Path(str(cell["path"])).name)
        require(path_file in path_dependencies,
                f"dependency ledger does not bind P0 path {path_file}")
        require(cell.get("sha256") == record.get("p0_sha256")
                == path_dependencies[path_file],
                f"P0 identity/hash chain differs for {cell_id}")
        require(record.get("config_file_sha256") == config_digest,
                f"P0 configuration binding differs for {cell_id}")
        seen_paths.add(path_file)
        seen_results.add(result_path)
    require(len(seen_paths) == len(path_dependencies),
            "not every frozen P0 path is referenced by a follow-up cell")
    require(len(seen_results) == len(result_dependencies),
            "not every frozen P0 result is referenced by a follow-up cell")
    preregistered_p0 = revision.parents[1] / "experiments/configs/revision_p0.json"
    require(preregistered_p0.is_file(),
            f"missing preregistered P0 template {preregistered_p0}")
    preregistered_digest = sha256(preregistered_p0)
    for name in ("active.json", "frozen.json"):
        config = json.loads((followup / "config" / name).read_text(encoding="utf-8"))
        require(config.get("source_p0_config_sha256") == preregistered_digest,
                f"{name} does not bind the preregistered P0 template")

    audit = json.loads(audit_file.read_text(encoding="utf-8"))
    require(audit.get("pass") is True, "archived follow-up dependency audit did not pass")
    require(audit.get("unique_cells") == 1000,
            f"follow-up dependency cells: {audit.get('unique_cells')}, expected 1000")
    require(audit.get("successful_p0") == 1000 and audit.get("failed_p0") == 0,
            "follow-up dependency audit has missing registered P0 cells")
    return {"dependency_ledger_hashes": len(dependencies),
            "exact_p0_path_hashes": len(path_dependencies),
            "anonymized_config_and_result_records": len(result_dependencies) + 1,
            "scientific_identity_links": len(cells), "sha256_mismatches": 0,
            "preregistered_p0_template_hash_verified": 1,
            "registered_cells": audit["unique_cells"]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=Path("data_release"))
    parser.add_argument("--bridge-root", type=Path, default=Path("bridge_analysis"))
    parser.add_argument("--paper-root", type=Path, default=Path("paper"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    data = args.data_root.resolve()
    breadth = data / "breadth"

    required = [
        breadth / "runlevel_all.csv.gz",
        breadth / "runlevel_supplement.csv.gz",
        breadth / "percell_10478.csv",
        breadth / "genmap_N_and_initfail.csv",
        breadth / "figure_inputs/figdata.json",
        breadth / "aggregates/A_allarms.json",
        breadth / "aggregates/anytime_tables.json",
        breadth / "aggregates/contrasts_tables.json",
        breadth / "aggregates/gen_tables.json",
        data / "revision/DATASET_MANIFEST.json",
    ]
    for path in required:
        require(path.is_file(), f"missing required file {path}")

    report = {
        "breadth": audit_breadth(breadth / "runlevel_all.csv.gz"),
        "primary_p0": audit_primary_p0(data / "revision"),
        "followup_dependencies": audit_followup_dependencies(data / "revision"),
    }
    supplement_rows = count_csv_rows(breadth / "runlevel_supplement.csv.gz")
    require(supplement_rows == 24625,
            f"runlevel_supplement row count is {supplement_rows}, expected 24625")
    report["supplement_runlevel_rows"] = supplement_rows

    with (breadth / "percell_10478.csv").open(encoding="utf-8", newline="") as handle:
        percell_rows = sum(1 for _ in csv.DictReader(handle))
    require(percell_rows == 10478, f"per-cell rows: {percell_rows}, expected 10478")
    report["breadth_percell_rows"] = percell_rows

    trajectories = list((breadth / "trajectories").glob("*.traj"))
    require(len(trajectories) == 7500, f"trajectory files: {len(trajectories)}, expected 7500")
    report["trajectory_files"] = len(trajectories)

    maps = list((data / "generated_maps").rglob("*.map"))
    scenarios = list((data / "generated_maps").rglob("*.scen"))
    require(len(maps) == 178, f"generated maps: {len(maps)}, expected 178")
    require(len(scenarios) == 1424, f"generated scenarios: {len(scenarios)}, expected 1424")
    report["generated_instances"] = {"maps": len(maps), "scenarios": len(scenarios)}

    benchmark_archives = list((data / "benchmarks").glob("*.tar.gz"))
    require(len(benchmark_archives) == 1, "expected one offline MovingAI archive")
    with tarfile.open(benchmark_archives[0], "r:gz") as archive:
        names = [member.name for member in archive.getmembers() if member.isfile()]
    official_maps = sum(name.endswith(".map") for name in names)
    official_scenarios = sum(name.endswith(".scen") for name in names)
    require((official_maps, official_scenarios) == (33, 825),
            f"MovingAI archive has {(official_maps, official_scenarios)}, expected (33, 825)")
    report["official_instances"] = {"maps": official_maps, "scenarios": official_scenarios}

    bridge_csv = args.bridge_root.resolve() / "bridge_runlevel.csv.gz"
    require(bridge_csv.is_file(), f"missing bridge run-level table {bridge_csv}")
    bridge_rows = count_csv_rows(bridge_csv)
    require(bridge_rows == 10000, f"bridge rows: {bridge_rows}, expected 10000")
    report["bridge_rows"] = bridge_rows

    for tex in ("CameraReady2027.tex", "supplementary.tex"):
        require((args.paper_root.resolve() / tex).is_file(), f"missing paper source {tex}")
    expected_figures = {
        "fig_overview", "fig_headline", "fig_anytime", "fig_gmaze", "fig_permap_heat",
        "fig_spine", "fig_latedom", "fig_side_by_regime", "fig_gen_ecdf", "fig_lock_load",
        "fig_armgrid",
    }
    for figure in expected_figures:
        require((args.paper_root.resolve() / "figs" / f"{figure}.pdf").is_file(),
                f"missing final figure {figure}.pdf")
    report["paper_figures"] = len(expected_figures)

    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8", newline="\n")
    print(text, end="")
    print("Paper/supplement data audit: PASS")


if __name__ == "__main__":
    main()
