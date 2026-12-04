#!/usr/bin/env python3
"""One-command reproduction of the packaged historical archive (breadth, historical shared-start, and bridge results; excludes camera-ready Studies A-F & S5)."""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tarfile
import tempfile
from collections import Counter
from pathlib import Path


SOURCE = Path(__file__).parent.absolute()
ROOT = SOURCE.parent


def run(label: str, command: list[str], log: Path) -> None:
    print(f"\n[{label}] {' '.join(command)}", flush=True)
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    result = subprocess.run(
        command, cwd=SOURCE, text=True, encoding="utf-8", errors="backslashreplace",
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False, env=env,
    )
    print(result.stdout, end="")
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(result.stdout, encoding="utf-8")
    if result.returncode:
        raise SystemExit(f"{label} failed with exit code {result.returncode}")


def require_release() -> None:
    required = (
        ROOT / "Data/Bundles/revision_records.tar.gz",
        ROOT / "Data/Bundles/generated_instances.tar.gz",
        ROOT / "Data/Bundles/bridge_records.tar.gz",
        ROOT / "Data/Breadth/runlevel_all.csv.gz",
        SOURCE / "analysis/aggregate_revision_final.py",
    )
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise SystemExit(
            "Source_Code and Data must be sibling folders. Missing:\n  "
            + "\n  ".join(missing)
        )


def write_index(path: Path, skip_figures: bool = False) -> None:
    fig_block_main = (
        "  Figures: skipped (--skip-figures)\n"
        if skip_figures
        else (
            "  Overview figure: figures/fig_overview.png\n"
            "  Breadth headline figure: figures/fig_headline.png\n"
            "  Anytime profile figure: figures/fig_anytime.png\n"
            "  Generated-map figure: figures/fig_gmaze.png\n"
        )
    )
    fig_block_supp = (
        "  Supplement figures: skipped (--skip-figures)\n"
        if skip_figures
        else (
            "  Supplement figures: figures/fig_permap_heat.png, figures/fig_spine.png,\n"
            "                      figures/fig_armgrid.png, figures/fig_side_by_regime.png,\n"
            "                      figures/fig_latedom.png, figures/fig_gen_ecdf.png,\n"
            "                      figures/fig_lock_load.png\n"
        )
    )
    path.write_text(
        f"""MESA reproduction outputs (paths relative to Reproduced/)

Shared-start & factorial analyses
  Contrasts and component statistics: revision/revision_contrasts.csv
  Summary JSON and tables: revision/revision_summary.json, revision/*.csv
{fig_block_main}
Breadth, supplement controls & bridge experiment
  Official-map breadth table: tables/breadth_table.txt
  Historical supplement controls: tables/historical_supplement.json
  Development screen: tables/development_screen.json
  Bridge attribution & ordering tables: bridge/tables/
{fig_block_supp}
Validation
  paper_data_audit.json records the released row/map census.
  logs/verify.txt ends with REPRODUCTION CHECK: PASS.
""",
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap", type=int, default=5000)
    parser.add_argument("--skip-figures", action="store_true")
    parser.add_argument("--force-materialize", action="store_true")
    args = parser.parse_args()
    require_release()

    py = sys.executable
    out = ROOT / "Reproduced"
    logs = out / "logs"

    materialize = [py, "scripts/materialize_data.py", "--artifact-root", str(ROOT)]
    if args.force_materialize:
        materialize.append("--force")
    run("unpack compact data", materialize, logs / "materialize.txt")
    data = ROOT / "Data/materialized/data_release"
    bridge = ROOT / "Data/materialized/bridge_analysis"

    run("validate released records", [py, "analysis/check_compact_data.py",
        "--data-root", str(data), "--bridge-root", str(bridge),
        "--output", str(out / "paper_data_audit.json")], logs / "data_audit.txt")

    revision = data / "revision"
    run("shared-start and factorial analyses", [py, "analysis/aggregate_revision_final.py",
        "--p0-config", str(revision / "primary/config/p0.json"),
        "--main-config", str(revision / "primary/config/main.json"),
        "--p0-results", str(revision / "primary/p0/results"),
        "--main-results", str(revision / "primary/main/results"),
        "--extra-main-config", str(revision / "followup/config/active.json"),
        "--extra-main-results", str(revision / "followup/active/results"),
        "--extra-main-config", str(revision / "followup/config/frozen.json"),
        "--extra-main-results", str(revision / "followup/frozen/results"),
        "--bootstrap", str(args.bootstrap), "--outdir", str(out / "revision")],
        logs / "revision.txt")

    breadth = data / "breadth"
    run("official-map breadth table", [py, "analysis/regen_table1.py",
        str(breadth / "runlevel_all.csv.gz"),
        str(breadth / "aggregates/A_allarms.json"),
        "--arm", "rr5_v5", "--strata", "dev,untouched,all"],
        out / "tables/breadth_table.txt")
    run("supplement controls", [py, "analysis/reproduce_historical_supplement.py",
        "--data-root", str(data),
        "--out", str(out / "tables/historical_supplement.json")],
        logs / "historical_supplement.txt")
    run("development screen", [py, "analysis/reproduce_development_screen.py",
        "--development-root", str(ROOT / "Data/Development"),
        "--out", str(out / "tables/development_screen.json")],
        logs / "development_screen.txt")

    raw_archive = bridge / "raw/bridge_results.tgz"
    with tempfile.TemporaryDirectory(prefix="mesa-bridge-") as temporary:
        extracted = Path(temporary)
        with tarfile.open(raw_archive, "r:gz") as archive:
            if hasattr(tarfile, "data_filter"):
                archive.extractall(extracted, filter="data")
            else:
                root_resolved = extracted.resolve()
                members = archive.getmembers()
                for m in members:
                    if m.issym() or m.islnk() or m.isdev():
                        raise SystemExit(f"unsafe archive member type: {m.name}")
                    target = (extracted / m.name).resolve()
                    if not target.is_relative_to(root_resolved):
                        raise SystemExit(f"unsafe archive path: {m.name}")
                archive.extractall(extracted, members=members)
        counts = Counter(path.parent for path in extracted.rglob("*.json"))
        candidates = [(n, path) for path, n in counts.items() if n >= 10000]
        if not candidates or max(candidates)[0] != 10000:
            raise SystemExit("bridge archive does not contain exactly 10,000 result JSONs")
        results = max(candidates)[1]
        bridge_out = out / "bridge"
        bridge_out.mkdir(parents=True, exist_ok=True)
        run("bridge run-level table", [py, "bridge_analysis/scripts/build_runlevel.py",
            str(results), str(bridge_out / "bridge_runlevel.csv.gz")],
            logs / "bridge_runlevel.txt")
        run("bridge component analysis", [py, "bridge_analysis/scripts/analyze_bridge.py",
            "--results", str(results), "--out", str(bridge_out / "aggregates")],
            logs / "bridge_analysis.txt")
        run("bridge supplement tables", [py, "bridge_analysis/scripts/gen_supp_tables.py",
            "--aggregates", str(bridge_out / "aggregates"),
            "--out", str(bridge_out / "tables")], logs / "bridge_tables.txt")

    if not args.skip_figures:
        figures = out / "figures"
        run("conceptual overview", [py, "analysis/regen_fig_overview.py",
            "--out", str(figures)], logs / "fig_overview.txt")
        run("main empirical figures", [py, "analysis/make_breadth_figures.py",
            "--data-root", str(data), "--out", str(figures)], logs / "fig_main.txt")
        run("headline figure", [py, "analysis/regen_fig_headline.py",
            str(breadth / "runlevel_all.csv.gz"),
            str(breadth / "aggregates/A_allarms.json"),
            "--arm", "rr5_v5", "--outdir", str(figures)], logs / "fig_headline.txt")
        run("supplement figures", [py, "analysis/make_supplement_figures.py",
            "--data-root", str(data), "--out", str(figures)], logs / "fig_supplement.txt")

    verify = [py, "scripts/verify_outputs.py", "--reproduced", str(out)]
    if not args.skip_figures:
        verify.append("--require-figures")
    if args.bootstrap != 5000:
        verify.append("--allow-bootstrap-variation")
    run("verify packaged historical archive outputs", verify, logs / "verify.txt")
    run("scientific contract tests", [py, "-m", "unittest", "discover",
        "-s", "tests", "-p", "test_*.py", "-q"], logs / "tests.txt")
    write_index(out / "INDEX.txt", skip_figures=args.skip_figures)

    print(f"\nCOMPLETE: packaged historical archive reproduced in {out} (excludes camera-ready Studies A-F & S5)")
    print("Open Reproduced/INDEX.txt for the table/figure map.")


if __name__ == "__main__":
    main()
