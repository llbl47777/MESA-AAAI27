#!/usr/bin/env python3
"""Aggregate the primary and follow-up AAAI revision experiments.

This release entry point reuses the original strict completeness/P0 audit,
accepts repeatable follow-up config/result locations, and adds direct component
comparisons, cluster-synchronized bootstrap sensitivity, per-host success and
McNemar ledgers, telemetry-key compatibility, and repair-arm pull summaries.
Posterior values that were not captured are never imputed.
"""

from __future__ import annotations

import argparse
import json
import random
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

try:
    from . import aggregate_revision as base
except ImportError:
    import aggregate_revision as base


def load_expected(paths: Sequence[Path]) -> tuple[list[dict[str, Any]], list[str]]:
    runs, ids = [], []
    for path in paths:
        _, loaded = base.load_config(path)
        runs.extend(loaded)
        ids.extend(str(run.get("run_id")) for run in loaded)
    duplicates = sorted(run_id for run_id, count in Counter(ids).items() if count > 1)
    return runs, duplicates


def load_records(paths: Sequence[Path]) -> tuple[list[dict[str, Any]], list[str]]:
    records, errors = [], []
    for path in paths:
        loaded, load_errors = base.load_result_records(path)
        records.extend(loaded)
        errors.extend(load_errors)
    return records, errors


def synchronized_scenario_draw(values: Sequence[Mapping[str, Any]], rng: random.Random) -> float:
    """Resample map/scenario clusters, retaining every host/setting in a cluster."""
    tree: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for row in values:
        tree[str(row["map"])][str(row["scen"])].append(float(row["value"]))
    maps, sample = sorted(tree), []
    for _ in maps:
        map_name = rng.choice(maps)
        scenarios = sorted(tree[map_name])
        for _ in scenarios:
            scenario = rng.choice(scenarios)
            sample.extend(tree[map_name][scenario])
    return base.median(sample)


def summarize_contrast(label, family, arm_a, arm_b, pairs, bootstrap_reps, seed):
    row = base.summarize_contrast(label, family, arm_a, arm_b, pairs, bootstrap_reps, seed)
    if not pairs:
        row.update({"cluster_sync_ci95_log_low": None, "cluster_sync_ci95_log_high": None,
                    "cluster_sync_upper95_log": None})
        return row
    point = float(row["median_log_points"])
    if bootstrap_reps:
        rng = random.Random(base.stable_seed(seed, f"cluster_sync|{label}"))
        draws = [synchronized_scenario_draw(pairs, rng) for _ in range(bootstrap_reps)]
    else:
        draws = [point]
    row.update({
        "cluster_sync_ci95_log_low": base.quantile(draws, 0.025),
        "cluster_sync_ci95_log_high": base.quantile(draws, 0.975),
        "cluster_sync_upper95_log": base.quantile(draws, 0.95),
    })
    return row


TELEMETRY_FIELDS = {
    "planner_calls": ("planner_calls",), "max_planner_s": ("max_planner_s",),
    "replanned_agents": ("replanned_agents",),
    "complete_repairs": ("complete_repairs", "complete"),
    "partial_repairs": ("partial_repairs", "partial"),
    "accept_improve": ("accept_improve",), "accept_tie": ("accept_tie",),
    "accept_uphill": ("accept_uphill",), "reject": ("reject",),
    "infeasible": ("infeasible",), "deadline_reject": ("deadline_reject",),
    "callback_strict_success": ("callback_strict_success",),
}


def telemetry_value(telemetry, aliases):
    for alias in aliases:
        value = telemetry.get(alias)
        if base.finite_number(value):
            return float(value)
    return None


def summarize_telemetry(entries):
    groups = defaultdict(list)
    for entry in entries:
        if entry.get("outcome") == "ok" and entry.get("result"):
            groups[(str(entry.get("mode") or "active"), str(entry.get("arm")))].append(entry)
    rows = []
    for (mode, arm), group in sorted(groups.items()):
        runtimes, walls, overruns, rss_values = [], [], [], []
        values, missing = defaultdict(list), 0
        for entry in group:
            result, metrics = entry["result"], entry["result"].get("metrics") or {}
            runtime, wall, limit = metrics.get("runtime"), result.get("wall_s"), result.get("t_limit")
            if base.finite_number(runtime):
                runtimes.append(float(runtime))
                if base.finite_number(limit):
                    overruns.append(max(0.0, float(runtime) - float(limit)))
            if base.finite_number(wall): walls.append(float(wall))
            if base.finite_number(result.get("rss_kb")): rss_values.append(float(result["rss_kb"]))
            telemetry = metrics.get("mesa_telemetry")
            if not isinstance(telemetry, dict):
                missing += 1
                continue
            for field, aliases in TELEMETRY_FIELDS.items():
                value = telemetry_value(telemetry, aliases)
                if value is not None: values[field].append(value)
        row = {"mode": mode, "arm": arm, "n_ok": len(group), "missing_telemetry": missing,
               "runtime_median": base.quantile(runtimes, .5), "runtime_p95": base.quantile(runtimes, .95),
               "wall_median": base.quantile(walls, .5), "wall_p95": base.quantile(walls, .95),
               "overrun_n": sum(value > 0 for value in overruns),
               "overrun_max": max(overruns) if overruns else None,
               "rss_kb_median": base.quantile(rss_values, .5)}
        for field in TELEMETRY_FIELDS:
            field_values = values[field]
            row.update({f"{field}_n": len(field_values), f"{field}_median": base.quantile(field_values, .5),
                        f"{field}_p95": base.quantile(field_values, .95),
                        f"{field}_max": max(field_values) if field_values else None,
                        f"{field}_sum": sum(field_values) if field_values else None})
        rows.append(row)
    return rows


def summarize_repair_pulls(entries):
    groups = defaultdict(list)
    for entry in entries:
        if entry.get("outcome") != "ok" or not entry.get("result"): continue
        raw = (entry["result"].get("metrics") or {}).get("repair_arms")
        if not isinstance(raw, list) or len(raw) != 5 or not all(base.finite_number(v) for v in raw): continue
        pulls = [float(v) for v in raw]
        if sum(pulls) <= 0: continue
        groups[(str(entry.get("mode") or "active"), str(entry.get("sota")), str(entry.get("arm")))].append(pulls)
    rows = []
    for (mode, sota, arm), group in sorted(groups.items()):
        totals = [sum(pulls) for pulls in group]
        row = {"mode": mode, "sota": sota, "arm": arm, "n_runs_with_pull_counts": len(group),
               "median_total_pulls": base.quantile(totals, .5),
               "posterior_values": "not_captured; no imputation"}
        for index in range(5):
            shares = [pulls[index] / sum(pulls) for pulls in group]
            row[f"arm{index}_pulls_sum"] = sum(pulls[index] for pulls in group)
            row[f"arm{index}_mean_run_share"] = sum(shares) / len(shares)
        rows.append(row)
    return rows


def host_success_rows(p0_expected, main_entries, p0_by_id):
    hosts = sorted({str(run.get("sota")) for run in p0_expected} |
                   {str(entry.get("sota")) for entry in main_entries})
    rows = []
    for host in hosts:
        host_p0 = [run for run in p0_expected if str(run.get("sota")) == host]
        host_main = [entry for entry in main_entries if str(entry.get("sota")) == host]
        p0_status = Counter("missing" if str(run.get("run_id")) not in p0_by_id else
                            "ok" if p0_by_id[str(run.get("run_id"))].get("status") == "ok" else "fail"
                            for run in host_p0)
        main_status = Counter(str(entry.get("outcome")) for entry in host_main)
        rows.append({"sota": host, "p0_expected": len(host_p0), "p0_ok": p0_status["ok"],
                     "p0_fail": p0_status["fail"], "p0_missing": p0_status["missing"],
                     "search_expected": len(host_main), "search_ok": main_status["ok"],
                     "search_fail": main_status["fail"], "search_missing": main_status["missing"]})
    return rows


def render_markdown(summary):
    audit = summary["audit"]
    lines = ["# MESA revision experiment report (v2)", "",
             f"Audit: **{'PASS' if audit['complete_and_hash_clean'] else 'FAIL'}** "
             f"(fatal findings: {audit['fatal_count']}).", "",
             "The ablations below are an incremental component ladder. They do not identify "
             "orthogonal main effects or interactions.", "", "## Paired delay contrasts", "",
             "Negative log points and positive delay reduction favor arm A.", "",
             "| Family | Contrast (A vs B) | Pairs | Median | Primary 95% CI | Cluster-sync 95% CI |",
             "|---|---|---:|---:|---:|---:|"]
    for row in summary["contrasts"]:
        lines.append(f"| {row['family']} | {row['arm_a']} vs {row['arm_b']} | {row['n_pairs']} | "
                     f"{base.fmt(row.get('median_log_points'))} | "
                     f"[{base.fmt(row.get('ci95_log_low'))}, {base.fmt(row.get('ci95_log_high'))}] | "
                     f"[{base.fmt(row.get('cluster_sync_ci95_log_low'))}, "
                     f"{base.fmt(row.get('cluster_sync_ci95_log_high'))}] |")
    lines.extend(["", "## Audit outputs", "",
                  "Per-host P0/search success counts are in `revision_host_success.csv`; per-host "
                  "discordant outcomes and exact McNemar p-values are in `revision_host_mcnemar.csv`.", "",
                  "Telemetry aliases `complete`/`partial` are normalized to "
                  "`complete_repairs`/`partial_repairs`. Pull counts are in `revision_repair_pulls.csv`; "
                  "posterior values were not captured and are not imputed.", "",
                  "Do not use inferential rows as final evidence unless the audit passes.", ""])
    return "\n".join(lines)


def analyze(p0_config_path, main_config_path, p0_results_path, main_results_path, outdir,
            bootstrap_reps=base.DEFAULT_BOOTSTRAP, seed=base.DEFAULT_SEED,
            extra_main_config_paths=(), extra_main_results_paths=()):
    p0_expected, p0_config_dups = load_expected([p0_config_path])
    main_expected, main_config_dups = load_expected([main_config_path, *extra_main_config_paths])
    p0_records, p0_errors = load_records([p0_results_path])
    main_records, main_errors = load_records([main_results_path, *extra_main_results_paths])
    audit, p0_by_id, main_by_id = base.audit_results(
        p0_expected, main_expected, p0_records, main_records, p0_errors, main_errors)
    audit["config_duplicate_run_ids"] = {"p0": p0_config_dups, "main": main_config_dups}
    audit["fatal_count"] += len(p0_config_dups) + len(main_config_dups)
    audit["complete_and_hash_clean"] = audit["fatal_count"] == 0
    entries = base.build_entries(main_expected, main_by_id)
    contrasts, failure_rows, host_mcnemar = [], [], []

    def add(label, family, arm_a, arm_b, design, predicate=None):
        pred = predicate or (lambda _: True)
        pairs, failure = base.pair_entries(entries, arm_a, arm_b, design, pred, label)
        result = summarize_contrast(label, family, arm_a, arm_b, pairs, bootstrap_reps, seed)
        contrasts.append(result); failure_rows.append(failure)
        hosts = sorted({str(e.get("sota")) for e in entries if base.has_design(e, design)
                        and pred(e) and e.get("arm") in (arm_a, arm_b)})
        for host in hosts:
            _, host_failure = base.pair_entries(
                entries, arm_a, arm_b, design,
                lambda entry, h=host: pred(entry) and str(entry.get("sota")) == h, label)
            host_failure.update({"family": family, "sota": host})
            host_mcnemar.append(host_failure)
        return pairs, failure, result

    active_rep0 = lambda e: (e.get("mode") or "active") == "active" and int(e.get("rep", 0)) == 0
    _, _, headline = add("headline_tie_ts_vs_stock", "headline", "tie_ts", "stock", "core", active_rep0)
    _, _, ni = add("noninferiority_tie_ts_vs_band5_ts", "noninferiority",
                   "tie_ts", "band5_ts", "core", active_rep0)
    ni.update({"margin_percent": base.NI_MARGIN_PERCENT, "margin_log_points": base.NI_MARGIN_LOG_POINTS,
               "conclusion": "noninferior" if ni.get("upper95_log") is not None and
               ni["upper95_log"] < base.NI_MARGIN_LOG_POINTS else
               "not_established" if ni.get("upper95_log") is not None else "insufficient_data",
               "cluster_sync_conclusion": "noninferior" if ni.get("cluster_sync_upper95_log") is not None and
               ni["cluster_sync_upper95_log"] < base.NI_MARGIN_LOG_POINTS else
               "not_established" if ni.get("cluster_sync_upper95_log") is not None else "insufficient_data"})

    ladder = (("ladder_1_complete_strict_vs_stock", "complete_strict", "stock"),
              ("ladder_2_tie_random_vs_complete_strict", "tie_random", "complete_strict"),
              ("ladder_3_tie_uniform_vs_tie_random", "tie_uniform", "tie_random"),
              ("ladder_4_tie_ts_vs_tie_uniform", "tie_ts", "tie_uniform"),
              ("ladder_5_band5_ts_vs_tie_ts", "band5_ts", "tie_ts"),
              ("direct_tie_ts_vs_tie_random", "tie_ts", "tie_random"))
    for label, arm_a, arm_b in ladder:
        add(label, "component_ladder", arm_a, arm_b, "factorial", active_rep0)

    for label, arm_a, arm_b in (
        ("followup_strict_ts_vs_complete_strict", "strict_ts", "complete_strict"),
        ("followup_tie_ts_vs_strict_ts", "tie_ts", "strict_ts"),
        ("followup_sa_ts_vs_tie_ts", "sa_ts", "tie_ts"),
        ("followup_ta_ts_vs_tie_ts", "ta_ts", "tie_ts")):
        add(label, "acceptance_followup", arm_a, arm_b, None, active_rep0)

    for arm_a, arm_b in (("tie_ts", "stock"), ("tie_ts", "band5_ts")):
        label = f"seed_collapsed_{arm_a}_vs_{arm_b}"
        raw_pairs, failure = base.pair_entries(entries, arm_a, arm_b, "seed",
                                              lambda e: (e.get("mode") or "active") == "active", label)
        collapsed = base.collapse_seed_pairs(raw_pairs)
        contrasts.append(summarize_contrast(label, "seed_collapsed", arm_a, arm_b,
                                            collapsed, bootstrap_reps, seed)); failure_rows.append(failure)
        for rep in sorted({int(pair.get("rep", 0)) for pair in raw_pairs}):
            rep_pairs = [pair for pair in raw_pairs if int(pair.get("rep", 0)) == rep]
            contrasts.append(summarize_contrast(f"seed_rep{rep}_{arm_a}_vs_{arm_b}", "seed_by_rep",
                                                arm_a, arm_b, rep_pairs, bootstrap_reps, seed))

    adaptive_hosts = {"lns2", "balance", "address", "tackle", "tackle_alns"}
    active_pairs, _, _ = add("active_tie_ts_vs_stock_on_frozen_hosts", "active_frozen",
                             "tie_ts", "stock", "factorial",
                             lambda e: e.get("sota") in adaptive_hosts and active_rep0(e))
    frozen_pairs, _, _ = add("frozen_tie_ts_vs_stock", "active_frozen",
                             "frozen_tie_ts", "frozen_stock", None,
                             lambda e: e.get("sota") in adaptive_hosts and
                             (e.get("mode") or "") == "frozen" and int(e.get("rep", 0)) == 0)
    effect = base.combine_active_frozen(active_pairs, frozen_pairs)
    frozen_difference = summarize_contrast("active_minus_frozen_effect", "active_frozen",
                                           "active_effect", "frozen_effect", effect, bootstrap_reps, seed)
    frozen_difference["equivalence_margin_log_points"] = base.NI_MARGIN_LOG_POINTS
    frozen_difference["equivalent_within_3_percent"] = bool(
        frozen_difference.get("ci95_log_low") is not None and
        frozen_difference["ci95_log_low"] > -base.NI_MARGIN_LOG_POINTS and
        frozen_difference["ci95_log_high"] < base.NI_MARGIN_LOG_POINTS)
    contrasts.append(frozen_difference)

    add("scale_k8_vs_k16", "scale", "tie_ts_k8", "tie_ts", "scale", active_rep0)
    add("scale_k32_vs_k16", "scale", "tie_ts_k32", "tie_ts", "scale", active_rep0)
    telemetry, pull_rows = summarize_telemetry(entries), summarize_repair_pulls(entries)
    success_rows = host_success_rows(p0_expected, entries, p0_by_id)
    summary = {
        "schema_version": 2, "estimator": "median of 100*ln((delay_A+1)/(delay_B+1))",
        "bootstrap": {"primary_scheme": "map -> setting -> scenario",
                      "sensitivity_scheme": "map -> scenario cluster; retain all hosts/settings",
                      "reps": bootstrap_reps, "seed": seed,
                      "ci": "percentile 95%; noninferiority uses one-sided upper 95%"},
        "inputs": {"p0_config": str(p0_config_path),
                   "main_configs": [str(main_config_path), *map(str, extra_main_config_paths)],
                   "p0_results": str(p0_results_path),
                   "main_results": [str(main_results_path), *map(str, extra_main_results_paths)]},
        "audit": audit, "headline": headline, "noninferiority": ni, "contrasts": contrasts,
        "failure_ledger": failure_rows, "host_success": success_rows,
        "host_mcnemar": host_mcnemar, "telemetry": telemetry, "repair_pulls": pull_rows,
        "notes": {"component_analysis": "Incremental component ladder; no orthogonal-effect or interaction claim.",
                  "seed_analysis": "Replicate effects are collapsed by median within scenario before resampling.",
                  "delay_offset": "+1 prevents log(0) while preserving pair direction.",
                  "failure_policy": "Contrasts use both-OK pairs; discordant failures remain in McNemar ledgers.",
                  "posterior_values": "Not captured in result JSON and not recoverable; only pull counts are analyzed."}}
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "revision_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    base.write_csv(outdir / "revision_contrasts.csv", contrasts)
    base.write_csv(outdir / "revision_completeness.csv", base.audit_csv_rows(audit))
    base.write_csv(outdir / "revision_failures.csv", failure_rows)
    base.write_csv(outdir / "revision_host_success.csv", success_rows)
    base.write_csv(outdir / "revision_host_mcnemar.csv", host_mcnemar)
    base.write_csv(outdir / "revision_telemetry.csv", telemetry)
    base.write_csv(outdir / "revision_repair_pulls.csv", pull_rows)
    (outdir / "revision_report.md").write_text(render_markdown(summary), encoding="utf-8")
    return summary


def self_test():
    with tempfile.TemporaryDirectory(prefix="mesa_revision_aggregate_v2_") as temporary:
        paths = base.make_synthetic_fixture(Path(temporary))
        target = paths[3] / "main.map_a.s0.tie_ts.json"
        record = json.loads(target.read_text(encoding="utf-8"))
        record["metrics"]["mesa_telemetry"].update({"complete": 7, "partial": 2})
        record["metrics"]["repair_arms"] = [5, 1, 2, 3, 4]
        target.write_text(json.dumps(record), encoding="utf-8")
        summary = analyze(*paths, bootstrap_reps=100, seed=17)
        assert summary["audit"]["complete_and_hash_clean"]
        assert summary["headline"]["n_pairs"] == 6
        assert summary["headline"]["cluster_sync_ci95_log_low"] is not None
        telemetry = next(row for row in summary["telemetry"] if row["arm"] == "tie_ts")
        assert telemetry["complete_repairs_n"] == 1 and telemetry["partial_repairs_sum"] == 2
        assert summary["repair_pulls"][0]["posterior_values"].startswith("not_captured")
        assert summary["host_success"][0]["p0_ok"] == 6
        for filename in ("revision_summary.json", "revision_contrasts.csv", "revision_completeness.csv",
                         "revision_failures.csv", "revision_host_success.csv", "revision_host_mcnemar.csv",
                         "revision_telemetry.csv", "revision_repair_pulls.csv", "revision_report.md"):
            assert (paths[-1] / filename).is_file(), filename
    print("aggregate_revision_v2.py synthetic self-test: PASS")


def parse_args(argv=None):
    project = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--p0-config", type=Path, default=project / "experiments/configs/revision_p0.json")
    parser.add_argument("--main-config", type=Path, default=project / "experiments/configs/revision_main.json")
    parser.add_argument("--p0-results", type=Path, default=project / "results/revision_p0")
    parser.add_argument("--main-results", type=Path, default=project / "results/revision")
    parser.add_argument("--extra-main-config", action="append", type=Path, default=[])
    parser.add_argument("--extra-main-results", action="append", type=Path, default=[])
    parser.add_argument("--outdir", type=Path, default=project / "results/revision_analysis_v2")
    parser.add_argument("--bootstrap", type=int, default=base.DEFAULT_BOOTSTRAP)
    parser.add_argument("--seed", type=int, default=base.DEFAULT_SEED)
    parser.add_argument("--allow-incomplete", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    if args.bootstrap < 0: parser.error("--bootstrap must be nonnegative")
    return args


def main(argv=None):
    args = parse_args(argv)
    if args.self_test:
        self_test(); return 0
    summary = analyze(args.p0_config, args.main_config, args.p0_results, args.main_results,
                      args.outdir, args.bootstrap, args.seed,
                      args.extra_main_config, args.extra_main_results)
    audit = summary["audit"]
    print(f"Wrote revision v2 analysis to {args.outdir}")
    print(f"Audit: {'PASS' if audit['complete_and_hash_clean'] else 'FAIL'}; fatal_count={audit['fatal_count']}")
    if audit["fatal_count"] and not args.allow_incomplete:
        print("Reports were written, but inference is not release-ready.")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
