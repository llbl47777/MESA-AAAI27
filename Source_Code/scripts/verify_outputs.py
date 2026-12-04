#!/usr/bin/env python3
"""Check the reproduced censuses, headline values, tables, and figures."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"REPRODUCTION CHECK FAILED: {message}")


def contrasts(path: Path) -> dict[str, dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    require(len(rows) == 35, f"expected 35 contrasts, found {len(rows)}")
    return {row["label"]: row for row in rows}


def near(row: dict[str, str], field: str, expected: float, tolerance: float = 0.03) -> None:
    value = float(row[field])
    require(abs(value - expected) <= tolerance, f"{field}: {value} != {expected}")


def check_revision(path: Path, exact_intervals: bool) -> None:
    table = contrasts(path / "revision_contrasts.csv")
    headline = table["headline_tie_ts_vs_stock"]
    require(headline["n_settings"] == "165", "headline setting count changed")
    near(headline, "delay_reduction_percent", 11.8527042578)
    if exact_intervals:
        near(headline, "delay_reduction_ci95_low", 8.6249699688)
        near(headline, "delay_reduction_ci95_high", 15.6251846422)
    near(table["ladder_2_tie_random_vs_complete_strict"],
         "delay_reduction_percent", 12.3442122287)
    ordering = table["direct_tie_ts_vs_tie_random"]
    near(ordering, "delay_reduction_percent", 3.9900502669)
    if exact_intervals:
        require(float(ordering["delay_reduction_ci95_low"]) < 0 <
                float(ordering["delay_reduction_ci95_high"]),
                "direct ordering interval must include zero")
    summary = json.loads((path / "revision_summary.json").read_text(encoding="utf-8"))
    require(summary["audit"]["fatal_count"] == 0, "revision audit has fatal findings")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reproduced", type=Path, required=True)
    parser.add_argument("--require-figures", action="store_true")
    parser.add_argument("--allow-bootstrap-variation", action="store_true")
    args = parser.parse_args()
    out = args.reproduced.resolve()

    check_revision(out / "revision", exact_intervals=not args.allow_bootstrap_variation)
    audit = json.loads((out / "paper_data_audit.json").read_text(encoding="utf-8"))
    require(audit["revision"]["primary_main"] == 20875, "primary run count changed")
    require(audit["revision"]["p0_results"] == 4625, "initializer count changed")
    require(audit["revision"]["followup_active"] == 3000, "active follow-up count changed")
    require(audit["revision"]["followup_frozen"] == 800, "frozen follow-up count changed")
    require(audit["breadth"]["rows"] == 146660, "breadth row count changed")
    require(audit["bridge_rows"] == 10000, "bridge row count changed")
    require(audit["generated_instances"] == {"maps": 178, "scenarios": 1424},
            "generated instance count changed")

    for path in (
        out / "tables/breadth_table.txt",
        out / "tables/historical_supplement.json",
        out / "tables/development_screen.json",
        out / "bridge/bridge_runlevel.csv.gz",
    ):
        require(path.is_file(), f"missing {path.relative_to(out)}")
    require(any((out / "bridge/aggregates").glob("*.json")), "bridge aggregates missing")
    require(any((out / "bridge/tables").glob("*.tex")), "bridge tables missing")

    if args.require_figures:
        names = (
            "fig_overview", "fig_headline", "fig_anytime", "fig_gmaze",
            "fig_permap_heat", "fig_spine", "fig_armgrid", "fig_side_by_regime",
            "fig_latedom", "fig_gen_ecdf", "fig_lock_load",
        )
        for name in names:
            require((out / "figures" / f"{name}.png").is_file(), f"missing figure {name}")

    print("REPRODUCTION CHECK: PASS")


if __name__ == "__main__":
    main()
