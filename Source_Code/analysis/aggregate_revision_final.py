#!/usr/bin/env python3
"""Final release wrapper for primary + follow-up MESA revision analysis.

It extends aggregate_revision_v2 with the preregistered same-cell 2x2
interaction, unambiguous primary-block matching for follow-up arms, SA/TA versus
stock, and ADDRESS/TACKLE-only frozen-learning analyses.  The five-host frozen
summary is retained only as a robustness result.
"""

from __future__ import annotations

import json
import math
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

try:
    from . import aggregate_revision as base
    from . import aggregate_revision_v2 as v2
except ImportError:
    import aggregate_revision as base
    import aggregate_revision_v2 as v2


FOLLOWUP_LABELS = {
    "followup_strict_ts_vs_complete_strict",
    "followup_tie_ts_vs_strict_ts",
    "followup_sa_ts_vs_tie_ts",
    "followup_ta_ts_vs_tie_ts",
}


def interaction_entries(entries):
    """Build same-cell (tie_ts-strict_ts)-(tie_random-complete_strict)."""
    required = ("tie_ts", "strict_ts", "tie_random", "complete_strict")
    selected = [
        entry for entry in entries
        if (entry.get("mode") or "active") == "active"
        and int(entry.get("rep", 0)) == 0
        and entry.get("arm") in required
        and (entry.get("arm") == "strict_ts" or "factorial" in (entry.get("designs") or []))
    ]
    cells = defaultdict(dict)
    duplicates = 0
    for entry in selected:
        key = base.scientific_key(entry)
        arm = str(entry.get("arm"))
        if arm in cells[key]: duplicates += 1
        cells[key][arm] = entry
    ledger = Counter()
    pairs = []
    for _, arms in sorted(cells.items(), key=lambda item: repr(item[0])):
        if any(arm not in arms for arm in required):
            ledger["incomplete_config_cell"] += 1
            continue
        outcomes = [str(arms[arm]["outcome"]) for arm in required]
        if "missing" in outcomes:
            ledger["cell_with_missing_result"] += 1
            continue
        if any(outcome != "ok" for outcome in outcomes):
            ledger["cell_with_failed_result"] += 1
            continue
        tie_ts, strict_ts, tie_random, complete = (arms[arm] for arm in required)
        value = 100.0 * (
            math.log((float(tie_ts["delay"]) + 1.0) / (float(strict_ts["delay"]) + 1.0))
            - math.log((float(tie_random["delay"]) + 1.0) / (float(complete["delay"]) + 1.0))
        )
        pairs.append({"sota": tie_ts.get("sota"), "map": tie_ts.get("map"),
                      "N": tie_ts.get("N"), "scen": tie_ts.get("scen"), "rep": 0,
                      "setting": f"{tie_ts.get('sota')}|{tie_ts.get('map')}|N{tie_ts.get('N')}",
                      "value": value})
        ledger["all_four_ok"] += 1
    failure = {
        "label": "interaction_tie_acceptance_x_ts_portfolio",
        "arm_a": "tie_ts_minus_strict_ts",
        "arm_b": "tie_random_minus_complete_strict",
        "required_arms": list(required),
        "both_ok": ledger["all_four_ok"],
        "all_four_ok": ledger["all_four_ok"],
        "only_a_failed": 0, "only_b_failed": 0, "both_failed": 0,
        "pair_with_missing_result": ledger["cell_with_missing_result"],
        "unpaired_config_cell": ledger["incomplete_config_cell"],
        "cell_with_failed_result": ledger["cell_with_failed_result"],
        "duplicate_config_cells": duplicates, "mcnemar_exact_p": None,
    }
    return pairs, failure


def analyze(p0_config_path, main_config_path, p0_results_path, main_results_path, outdir,
            bootstrap_reps=base.DEFAULT_BOOTSTRAP, seed=base.DEFAULT_SEED,
            extra_main_config_paths=(), extra_main_results_paths=()):
    # v2 writes its own report before the final-only contrasts below are computed.
    # Keep those intermediate files outside the requested output directory so an
    # interrupted final run cannot be mistaken for a complete final analysis.
    with tempfile.TemporaryDirectory(prefix="mesa_revision_final_intermediate_") as temporary:
        summary = v2.analyze(
            p0_config_path, main_config_path, p0_results_path, main_results_path,
            Path(temporary), bootstrap_reps, seed,
            extra_main_config_paths, extra_main_results_paths)
    main_expected, _ = v2.load_expected([main_config_path, *extra_main_config_paths])
    main_records, _ = v2.load_records([main_results_path, *extra_main_results_paths])
    main_by_id, _ = base.index_records(main_records)
    entries = base.build_entries(main_expected, main_by_id)

    # Remove v2's intentionally generic follow-up rows: without this restriction,
    # core/seed duplicates of tie_ts could overwrite the original component cell.
    summary["contrasts"] = [row for row in summary["contrasts"] if row.get("label") not in FOLLOWUP_LABELS]
    summary["failure_ledger"] = [row for row in summary["failure_ledger"]
                                 if row.get("label") not in FOLLOWUP_LABELS]
    summary["host_mcnemar"] = [row for row in summary["host_mcnemar"]
                               if row.get("label") not in FOLLOWUP_LABELS]

    def add(label, family, arm_a, arm_b, predicate):
        pairs, failure = base.pair_entries(entries, arm_a, arm_b, None, predicate, label)
        row = v2.summarize_contrast(label, family, arm_a, arm_b, pairs, bootstrap_reps, seed)
        summary["contrasts"].append(row); summary["failure_ledger"].append(failure)
        hosts = sorted({str(e.get("sota")) for e in entries if predicate(e)
                        and e.get("arm") in (arm_a, arm_b)})
        for host in hosts:
            _, host_failure = base.pair_entries(
                entries, arm_a, arm_b, None,
                lambda entry, h=host: predicate(entry) and str(entry.get("sota")) == h, label)
            host_failure.update({"family": family, "sota": host})
            summary["host_mcnemar"].append(host_failure)
        return pairs, row

    def followup_predicate(new_arms):
        return lambda entry: (
            (entry.get("mode") or "active") == "active"
            and int(entry.get("rep", 0)) == 0
            and (entry.get("arm") in new_arms or "factorial" in (entry.get("designs") or []))
        )

    for label, arm_a, arm_b, new_arms in (
        ("followup_strict_ts_vs_complete_strict", "strict_ts", "complete_strict", {"strict_ts"}),
        ("followup_tie_ts_vs_strict_ts", "tie_ts", "strict_ts", {"strict_ts"}),
        ("followup_sa_ts_vs_tie_ts", "sa_ts", "tie_ts", {"sa_ts"}),
        ("followup_ta_ts_vs_tie_ts", "ta_ts", "tie_ts", {"ta_ts"}),
        ("followup_sa_ts_vs_stock", "sa_ts", "stock", {"sa_ts"}),
        ("followup_ta_ts_vs_stock", "ta_ts", "stock", {"ta_ts"}),
    ):
        add(label, "acceptance_followup", arm_a, arm_b, followup_predicate(new_arms))

    interaction_pairs, interaction_failure = interaction_entries(entries)
    interaction = v2.summarize_contrast(
        "interaction_tie_acceptance_x_ts_portfolio", "two_by_two_interaction",
        "tie_ts_minus_strict_ts", "tie_random_minus_complete_strict",
        interaction_pairs, bootstrap_reps, seed)
    summary["contrasts"].append(interaction)
    summary["failure_ledger"].append(interaction_failure)

    # The preregistered frozen test is ADDRESS/TACKLE only. Rename the v2
    # five-host outputs explicitly as robustness, then add the primary subset.
    rename = {
        "active_tie_ts_vs_stock_on_frozen_hosts": "robustness_active_tie_ts_vs_stock_all_adaptive",
        "frozen_tie_ts_vs_stock": "robustness_frozen_tie_ts_vs_stock_all_adaptive",
        "active_minus_frozen_effect": "robustness_active_minus_frozen_effect_all_adaptive",
    }
    for collection in (summary["contrasts"], summary["failure_ledger"], summary["host_mcnemar"]):
        for row in collection:
            if row.get("label") in rename:
                row["label"] = rename[row["label"]]
                if "family" in row: row["family"] = "active_frozen_robustness"

    target_hosts = {"address", "tackle"}
    active_pred = lambda e: (e.get("sota") in target_hosts and
                             (e.get("mode") or "active") == "active" and
                             int(e.get("rep", 0)) == 0 and
                             "factorial" in (e.get("designs") or []))
    frozen_pred = lambda e: (e.get("sota") in target_hosts and
                             (e.get("mode") or "") == "frozen" and int(e.get("rep", 0)) == 0)
    active_pairs, _ = add("primary_active_tie_ts_vs_stock_address_tackle", "active_frozen_primary",
                          "tie_ts", "stock", active_pred)
    frozen_pairs, _ = add("primary_frozen_tie_ts_vs_stock_address_tackle", "active_frozen_primary",
                          "frozen_tie_ts", "frozen_stock", frozen_pred)
    difference = base.combine_active_frozen(active_pairs, frozen_pairs)
    primary_effect = v2.summarize_contrast(
        "primary_active_minus_frozen_effect_address_tackle", "active_frozen_primary",
        "active_effect", "frozen_effect", difference, bootstrap_reps, seed)
    primary_effect["equivalence_margin_log_points"] = base.NI_MARGIN_LOG_POINTS
    primary_effect["equivalent_within_3_percent"] = bool(
        primary_effect.get("ci95_log_low") is not None and
        primary_effect["ci95_log_low"] > -base.NI_MARGIN_LOG_POINTS and
        primary_effect["ci95_log_high"] < base.NI_MARGIN_LOG_POINTS)
    summary["contrasts"].append(primary_effect)
    summary["notes"]["two_by_two_interaction"] = (
        "Same-cell (tie_ts-strict_ts)-(tie_random-complete_strict); negative favors the combined tie+TS cell."
    )
    summary["notes"]["frozen_primary_scope"] = "ADDRESS and TACKLE; five-host pooling is robustness only."

    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "revision_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8")
    base.write_csv(outdir / "revision_contrasts.csv", summary["contrasts"])
    base.write_csv(outdir / "revision_completeness.csv", base.audit_csv_rows(summary["audit"]))
    base.write_csv(outdir / "revision_failures.csv", summary["failure_ledger"])
    base.write_csv(outdir / "revision_host_success.csv", summary["host_success"])
    base.write_csv(outdir / "revision_host_mcnemar.csv", summary["host_mcnemar"])
    base.write_csv(outdir / "revision_telemetry.csv", summary["telemetry"])
    base.write_csv(outdir / "revision_repair_pulls.csv", summary["repair_pulls"])
    report = v2.render_markdown(summary).replace(
        "The ablations below are an incremental component ladder. They do not identify orthogonal main effects or interactions.",
        "The original six-arm ablations are an incremental component ladder. The follow-up strict_ts cell completes the prespecified 2x2 interaction."
    )
    (outdir / "revision_report.md").write_text(report, encoding="utf-8")
    return summary


def self_test():
    with tempfile.TemporaryDirectory(prefix="mesa_revision_final_") as temporary:
        paths = base.make_synthetic_fixture(Path(temporary))
        summary = analyze(*paths, bootstrap_reps=20, seed=17)
        assert summary["audit"]["complete_and_hash_clean"]
        assert any(row["label"] == "followup_sa_ts_vs_stock" for row in summary["contrasts"])
        fake = []
        for arm, delay in (("tie_ts", 80), ("strict_ts", 90),
                           ("tie_random", 100), ("complete_strict", 105)):
            fake.append({"sota": "h", "map": "m", "N": 10, "scen": 0, "rep": 0,
                         "mode": "active", "arm": arm,
                         "designs": [] if arm == "strict_ts" else ["factorial"],
                         "outcome": "ok", "delay": delay})
        pairs, failure = interaction_entries(fake)
        assert len(pairs) == 1 and failure["all_four_ok"] == 1
        assert v2.summarize_contrast("i", "i", "a", "b", pairs, 20, 17)["status"] == "ok"
    print("aggregate_revision_final.py synthetic self-test: PASS")


def main(argv=None):
    args = v2.parse_args(argv)
    if args.self_test:
        self_test(); return 0
    summary = analyze(args.p0_config, args.main_config, args.p0_results, args.main_results,
                      args.outdir, args.bootstrap, args.seed,
                      args.extra_main_config, args.extra_main_results)
    audit = summary["audit"]
    print(f"Wrote final revision analysis to {args.outdir}")
    print(f"Audit: {'PASS' if audit['complete_and_hash_clean'] else 'FAIL'}; fatal_count={audit['fatal_count']}")
    return 2 if audit["fatal_count"] and not args.allow_incomplete else 0


if __name__ == "__main__":
    raise SystemExit(main())
