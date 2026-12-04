#!/usr/bin/env python3
"""Aggregate the preregistered AAAI revision battery.

The script is deliberately self-contained (Python standard library only).  It
audits run completeness and shared-P0 integrity before computing paired delay
contrasts.  Statistical uncertainty is estimated with the preregistered
hierarchical bootstrap: map -> setting -> scenario.

Examples
--------
python analysis/aggregate_revision.py
python analysis/aggregate_revision.py --bootstrap 5000 --seed 20260719
python analysis/aggregate_revision.py --self-test
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import statistics
import sys
import tempfile
import zlib
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence


DEFAULT_BOOTSTRAP = 5000
DEFAULT_SEED = 20260719
NI_MARGIN_PERCENT = 3.0
NI_MARGIN_LOG_POINTS = 100.0 * math.log1p(NI_MARGIN_PERCENT / 100.0)


def finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def median(values: Sequence[float]) -> float:
    return float(statistics.median(values))


def quantile(values: Sequence[float], probability: float) -> float | None:
    if not values:
        return None
    ordered = sorted(float(v) for v in values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * probability
    low = int(math.floor(position))
    high = int(math.ceil(position))
    if low == high:
        return ordered[low]
    weight = position - low
    return ordered[low] * (1.0 - weight) + ordered[high] * weight


def reduction_from_log_points(value: float | None) -> float | None:
    """Convert 100*log(D_a/D_b) to percent delay reduction of a over b."""
    if value is None:
        return None
    return 100.0 * (1.0 - math.exp(value / 100.0))


def stable_seed(base_seed: int, label: str) -> int:
    return (int(base_seed) ^ zlib.crc32(label.encode("utf-8"))) & 0xFFFFFFFF


def load_config(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    with path.open("r", encoding="utf-8") as handle:
        config = json.load(handle)
    runs: list[dict[str, Any]] = []
    for block in config.get("blocks", []):
        for raw in block.get("runs", []):
            run = dict(raw)
            run.setdefault("block_id", block.get("block_id"))
            run.setdefault("designs", block.get("designs", []))
            run.setdefault("mode", block.get("mode"))
            run.setdefault("p0_key", block.get("p0_key"))
            run.setdefault("p0_run_id", block.get("p0_run_id"))
            runs.append(run)
    return config, runs


def load_result_records(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    records: list[dict[str, Any]] = []
    errors: list[str] = []
    paths = [path] if path.is_file() else sorted(path.rglob("*.json")) if path.exists() else []
    for candidate in paths:
        if candidate.name.endswith(".tmp"):
            continue
        try:
            with candidate.open("r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except (OSError, ValueError) as exc:
            errors.append(f"{candidate}: {type(exc).__name__}")
            continue
        if isinstance(payload, dict) and payload.get("run_id"):
            payload = dict(payload)
            payload["_source_file"] = str(candidate)
            records.append(payload)
    return records, errors


def index_records(records: Sequence[Mapping[str, Any]]) -> tuple[dict[str, dict[str, Any]], list[str]]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for record in records:
        grouped[str(record.get("run_id"))].append(record)
    duplicates = sorted(run_id for run_id, group in grouped.items() if len(group) > 1)
    return {run_id: dict(group[0]) for run_id, group in grouped.items()}, duplicates


IDENTITY_FIELDS = ("block_id", "sota", "map", "N", "scen", "rep", "arm", "p0_key", "p0_run_id")


def audit_results(
    p0_expected: Sequence[Mapping[str, Any]],
    main_expected: Sequence[Mapping[str, Any]],
    p0_records: Sequence[Mapping[str, Any]],
    main_records: Sequence[Mapping[str, Any]],
    p0_parse_errors: Sequence[str],
    main_parse_errors: Sequence[str],
) -> tuple[dict[str, Any], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    p0_by_id, p0_duplicates = index_records(p0_records)
    main_by_id, main_duplicates = index_records(main_records)
    expected_p0 = {str(run["run_id"]): dict(run) for run in p0_expected}
    expected_main = {str(run["run_id"]): dict(run) for run in main_expected}

    missing_p0 = sorted(set(expected_p0) - set(p0_by_id))
    unexpected_p0 = sorted(set(p0_by_id) - set(expected_p0))
    unexpected_main = sorted(set(main_by_id) - set(expected_main))

    producer_status: dict[str, str] = {}
    for run_id in expected_p0:
        record = p0_by_id.get(run_id)
        producer_status[run_id] = "missing" if record is None else str(record.get("status", "unknown"))

    missing_main: list[str] = []
    expected_skips: list[str] = []
    for run_id, run in expected_main.items():
        if run_id in main_by_id:
            continue
        producer_id = str(run.get("p0_run_id") or "")
        if producer_id and producer_status.get(producer_id) not in (None, "ok"):
            expected_skips.append(run_id)
        else:
            missing_main.append(run_id)

    identity_mismatches: list[dict[str, Any]] = []
    for expected, observed_by_id in ((expected_p0, p0_by_id), (expected_main, main_by_id)):
        for run_id in sorted(set(expected) & set(observed_by_id)):
            discrepancies = {}
            for field in IDENTITY_FIELDS:
                if field in expected[run_id] and expected[run_id].get(field) != observed_by_id[run_id].get(field):
                    discrepancies[field] = {
                        "expected": expected[run_id].get(field),
                        "observed": observed_by_id[run_id].get(field),
                    }
            if discrepancies:
                identity_mismatches.append({"run_id": run_id, "fields": discrepancies})

    config_bad_p0_references: list[str] = []
    producer_not_ok_for_success: list[str] = []
    consumer_hash_missing: list[str] = []
    consumer_hash_mismatches: list[dict[str, str]] = []
    p0_key_hashes: dict[str, set[str]] = defaultdict(set)
    for run_id, expected in expected_main.items():
        producer_id = str(expected.get("p0_run_id") or "")
        if not producer_id or producer_id not in expected_p0:
            config_bad_p0_references.append(run_id)
            continue
        consumer = main_by_id.get(run_id)
        if consumer is None:
            continue
        producer = p0_by_id.get(producer_id)
        if consumer.get("status") == "ok" and (producer is None or producer.get("status") != "ok"):
            producer_not_ok_for_success.append(run_id)
            continue
        if consumer.get("status") != "ok" or producer is None or producer.get("status") != "ok":
            continue
        producer_hash = producer.get("p0_sha256")
        consumer_hash = consumer.get("p0_sha256")
        if not producer_hash or not consumer_hash:
            consumer_hash_missing.append(run_id)
        elif producer_hash != consumer_hash:
            consumer_hash_mismatches.append(
                {"run_id": run_id, "producer": str(producer_hash), "consumer": str(consumer_hash)}
            )
        if consumer_hash and expected.get("p0_key"):
            p0_key_hashes[str(expected["p0_key"])].add(str(consumer_hash))
    inconsistent_p0_keys = {
        key: sorted(hashes) for key, hashes in sorted(p0_key_hashes.items()) if len(hashes) > 1
    }

    p0_status = Counter(str(record.get("status", "unknown")) for record in p0_records)
    main_status = Counter(str(record.get("status", "unknown")) for record in main_records)
    fatal_count = sum(
        (
            len(p0_parse_errors), len(main_parse_errors), len(p0_duplicates), len(main_duplicates),
            len(missing_p0), len(unexpected_p0), len(missing_main), len(unexpected_main),
            len(identity_mismatches), len(config_bad_p0_references),
            len(producer_not_ok_for_success), len(consumer_hash_missing),
            len(consumer_hash_mismatches), len(inconsistent_p0_keys),
        )
    )
    audit = {
        "expected": {"p0": len(expected_p0), "main": len(expected_main)},
        "observed": {"p0": len(p0_records), "main": len(main_records)},
        "status": {"p0": dict(sorted(p0_status.items())), "main": dict(sorted(main_status.items()))},
        "parse_errors": {"p0": list(p0_parse_errors), "main": list(main_parse_errors)},
        "duplicates": {"p0": p0_duplicates, "main": main_duplicates},
        "missing": {
            "p0": missing_p0,
            "main_unexplained": missing_main,
            "main_expected_skip_due_p0": expected_skips,
        },
        "unexpected": {"p0": unexpected_p0, "main": unexpected_main},
        "identity_mismatches": identity_mismatches,
        "p0_integrity": {
            "bad_config_references": config_bad_p0_references,
            "producer_not_ok_for_successful_consumer": producer_not_ok_for_success,
            "consumer_hash_missing": consumer_hash_missing,
            "hash_mismatches": consumer_hash_mismatches,
            "inconsistent_hash_within_p0_key": inconsistent_p0_keys,
        },
        "fatal_count": fatal_count,
        "complete_and_hash_clean": fatal_count == 0,
    }
    return audit, p0_by_id, main_by_id


def scientific_key(run: Mapping[str, Any], include_mode: bool = True) -> tuple[Any, ...]:
    key = (run.get("sota"), run.get("map"), run.get("N"), run.get("scen"), run.get("rep", 0))
    return key + (run.get("mode") or "active",) if include_mode else key


def has_design(run: Mapping[str, Any], design: str | None) -> bool:
    return design is None or design in (run.get("designs") or [])


def build_entries(
    expected: Sequence[Mapping[str, Any]], result_by_id: Mapping[str, Mapping[str, Any]]
) -> list[dict[str, Any]]:
    entries = []
    for raw in expected:
        entry = dict(raw)
        result = result_by_id.get(str(raw.get("run_id")))
        entry["result"] = dict(result) if result is not None else None
        entry["outcome"] = "missing" if result is None else ("ok" if result.get("status") == "ok" else "fail")
        metrics = (result or {}).get("metrics") or {}
        entry["delay"] = metrics.get("delay") if finite_number(metrics.get("delay")) else None
        if entry["outcome"] == "ok" and entry["delay"] is None:
            entry["outcome"] = "fail"
        entries.append(entry)
    return entries


def exact_mcnemar_p(only_a_failed: int, only_b_failed: int) -> float | None:
    discordant = only_a_failed + only_b_failed
    if discordant == 0:
        return None
    tail = min(only_a_failed, only_b_failed)
    probability = sum(math.comb(discordant, k) for k in range(tail + 1)) / (2.0 ** discordant)
    return min(1.0, 2.0 * probability)


def pair_entries(
    entries: Sequence[Mapping[str, Any]],
    arm_a: str,
    arm_b: str,
    design: str | None,
    predicate: Callable[[Mapping[str, Any]], bool] | None = None,
    label: str = "",
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    predicate = predicate or (lambda _: True)
    selected = [e for e in entries if has_design(e, design) and predicate(e) and e.get("arm") in (arm_a, arm_b)]
    by_key_arm: dict[tuple[Any, ...], dict[str, Mapping[str, Any]]] = defaultdict(dict)
    duplicate_cells = 0
    for entry in selected:
        key = scientific_key(entry)
        if entry.get("arm") in by_key_arm[key]:
            duplicate_cells += 1
        by_key_arm[key][str(entry.get("arm"))] = entry

    ledger = Counter()
    pairs: list[dict[str, Any]] = []
    for key, arms in sorted(by_key_arm.items(), key=lambda item: repr(item[0])):
        a = arms.get(arm_a)
        b = arms.get(arm_b)
        if a is None or b is None:
            ledger["unpaired_config_cell"] += 1
            continue
        outcome_a, outcome_b = str(a["outcome"]), str(b["outcome"])
        if "missing" in (outcome_a, outcome_b):
            ledger["pair_with_missing_result"] += 1
            continue
        if outcome_a == "ok" and outcome_b == "ok":
            ledger["both_ok"] += 1
            value = 100.0 * math.log((float(a["delay"]) + 1.0) / (float(b["delay"]) + 1.0))
            pairs.append(
                {
                    "label": label,
                    "sota": a.get("sota"), "map": a.get("map"), "N": a.get("N"),
                    "scen": a.get("scen"), "rep": a.get("rep", 0),
                    "setting": f"{a.get('sota')}|{a.get('map')}|N{a.get('N')}",
                    "value": value,
                }
            )
        elif outcome_a == "fail" and outcome_b == "ok":
            ledger["only_a_failed"] += 1
        elif outcome_a == "ok" and outcome_b == "fail":
            ledger["only_b_failed"] += 1
        else:
            ledger["both_failed"] += 1
    failure = {
        "label": label, "arm_a": arm_a, "arm_b": arm_b,
        "both_ok": ledger["both_ok"], "only_a_failed": ledger["only_a_failed"],
        "only_b_failed": ledger["only_b_failed"], "both_failed": ledger["both_failed"],
        "pair_with_missing_result": ledger["pair_with_missing_result"],
        "unpaired_config_cell": ledger["unpaired_config_cell"],
        "duplicate_config_cells": duplicate_cells,
        "mcnemar_exact_p": exact_mcnemar_p(ledger["only_a_failed"], ledger["only_b_failed"]),
    }
    return pairs, failure


def hierarchical_draw(values: Sequence[Mapping[str, Any]], rng: random.Random) -> float:
    tree: dict[str, dict[str, dict[str, list[float]]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(list))
    )
    for row in values:
        tree[str(row["map"])][str(row["setting"])][str(row["scen"])].append(float(row["value"]))
    maps = sorted(tree)
    sample: list[float] = []
    for _ in maps:
        map_name = rng.choice(maps)
        settings = sorted(tree[map_name])
        for _ in settings:
            setting = rng.choice(settings)
            scenarios = sorted(tree[map_name][setting])
            for _ in scenarios:
                scenario = rng.choice(scenarios)
                sample.append(rng.choice(tree[map_name][setting][scenario]))
    return median(sample)


def summarize_contrast(
    label: str,
    family: str,
    arm_a: str,
    arm_b: str,
    pairs: Sequence[Mapping[str, Any]],
    bootstrap_reps: int,
    seed: int,
) -> dict[str, Any]:
    values = [float(pair["value"]) for pair in pairs]
    row: dict[str, Any] = {
        "family": family, "label": label, "arm_a": arm_a, "arm_b": arm_b,
        "n_pairs": len(values), "n_maps": len({p.get("map") for p in pairs}),
        "n_settings": len({(p.get("map"), p.get("setting")) for p in pairs}),
        "n_scenarios": len({(p.get("map"), p.get("setting"), p.get("scen")) for p in pairs}),
        "bootstrap_reps": bootstrap_reps,
    }
    if not values:
        row.update({"status": "insufficient_data", "median_log_points": None,
                    "ci95_log_low": None, "ci95_log_high": None, "upper95_log": None,
                    "delay_reduction_percent": None, "delay_reduction_ci95_low": None,
                    "delay_reduction_ci95_high": None, "wins_a": 0, "ties": 0, "wins_b": 0})
        return row
    draws: list[float] = []
    if bootstrap_reps > 0:
        rng = random.Random(stable_seed(seed, label))
        draws = [hierarchical_draw(pairs, rng) for _ in range(bootstrap_reps)]
    point = median(values)
    low = quantile(draws, 0.025) if draws else point
    high = quantile(draws, 0.975) if draws else point
    upper95 = quantile(draws, 0.95) if draws else point
    row.update(
        {
            "status": "ok", "median_log_points": point,
            "ci95_log_low": low, "ci95_log_high": high, "upper95_log": upper95,
            "delay_reduction_percent": reduction_from_log_points(point),
            "delay_reduction_ci95_low": reduction_from_log_points(high),
            "delay_reduction_ci95_high": reduction_from_log_points(low),
            "wins_a": sum(v < 0 for v in values), "ties": sum(v == 0 for v in values),
            "wins_b": sum(v > 0 for v in values),
        }
    )
    return row


def collapse_seed_pairs(pairs: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[Any, ...], list[Mapping[str, Any]]] = defaultdict(list)
    for pair in pairs:
        grouped[(pair.get("sota"), pair.get("map"), pair.get("N"), pair.get("scen"))].append(pair)
    collapsed = []
    for (sota, map_name, n_agents, scen), group in sorted(grouped.items(), key=repr):
        collapsed.append(
            {
                "sota": sota, "map": map_name, "N": n_agents, "scen": scen, "rep": "collapsed",
                "setting": f"{sota}|{map_name}|N{n_agents}",
                "value": median([float(item["value"]) for item in group]),
                "seed_reps": len(group),
            }
        )
    return collapsed


def summarize_telemetry(entries: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    fields = (
        "planner_calls", "max_planner_s", "replanned_agents", "complete_repairs",
        "partial_repairs", "accept_improve", "accept_tie", "accept_uphill", "reject",
        "infeasible", "deadline_reject", "callback_strict_success",
    )
    groups: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for entry in entries:
        if entry.get("outcome") == "ok" and entry.get("result"):
            groups[(str(entry.get("mode") or "active"), str(entry.get("arm")))].append(entry)
    rows: list[dict[str, Any]] = []
    for (mode, arm), group in sorted(groups.items()):
        runtimes, walls, overruns, rss_values = [], [], [], []
        telemetry_values: dict[str, list[float]] = defaultdict(list)
        missing_telemetry = 0
        for entry in group:
            result = entry["result"]
            metrics = result.get("metrics") or {}
            runtime = metrics.get("runtime")
            wall = result.get("wall_s")
            limit = result.get("t_limit")
            if finite_number(runtime):
                runtimes.append(float(runtime))
                if finite_number(limit):
                    overruns.append(max(0.0, float(runtime) - float(limit)))
            if finite_number(wall):
                walls.append(float(wall))
            if finite_number(result.get("rss_kb")):
                rss_values.append(float(result["rss_kb"]))
            telemetry = metrics.get("mesa_telemetry")
            if not isinstance(telemetry, dict):
                missing_telemetry += 1
                continue
            for field in fields:
                if finite_number(telemetry.get(field)):
                    telemetry_values[field].append(float(telemetry[field]))
        row: dict[str, Any] = {
            "mode": mode, "arm": arm, "n_ok": len(group), "missing_telemetry": missing_telemetry,
            "runtime_median": quantile(runtimes, 0.5), "runtime_p95": quantile(runtimes, 0.95),
            "wall_median": quantile(walls, 0.5), "wall_p95": quantile(walls, 0.95),
            "overrun_n": sum(v > 0 for v in overruns), "overrun_max": max(overruns) if overruns else None,
            "rss_kb_median": quantile(rss_values, 0.5),
        }
        for field in fields:
            values = telemetry_values[field]
            row[f"{field}_n"] = len(values)
            row[f"{field}_median"] = quantile(values, 0.5)
            row[f"{field}_p95"] = quantile(values, 0.95)
            row[f"{field}_max"] = max(values) if values else None
            row[f"{field}_sum"] = sum(values) if values else None
        rows.append(row)
    return rows


def combine_active_frozen(
    active: Sequence[Mapping[str, Any]], frozen: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    def key(row: Mapping[str, Any]) -> tuple[Any, ...]:
        return row.get("sota"), row.get("map"), row.get("N"), row.get("scen")
    active_index = {key(row): row for row in active}
    frozen_index = {key(row): row for row in frozen}
    combined = []
    for cell in sorted(set(active_index) & set(frozen_index), key=repr):
        a, f = active_index[cell], frozen_index[cell]
        combined.append(
            {
                "sota": a.get("sota"), "map": a.get("map"), "N": a.get("N"),
                "scen": a.get("scen"), "rep": 0, "setting": a.get("setting"),
                "value": float(a["value"]) - float(f["value"]),
            }
        )
    return combined


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields: list[str] = []
    for row in rows:
        for key in row:
            if key not in fields:
                fields.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        if not fields:
            handle.write("")
            return
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value
                             for key, value in row.items()})


def audit_csv_rows(audit: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows = []

    def add(metric: str, value: Any, detail: Any = None) -> None:
        rows.append({"metric": metric, "value": value,
                     "detail": json.dumps(detail, ensure_ascii=False, sort_keys=True) if detail is not None else ""})

    add("expected_p0", audit["expected"]["p0"])
    add("observed_p0", audit["observed"]["p0"])
    add("expected_main", audit["expected"]["main"])
    add("observed_main", audit["observed"]["main"])
    add("missing_p0", len(audit["missing"]["p0"]), audit["missing"]["p0"][:50])
    add("missing_main_unexplained", len(audit["missing"]["main_unexplained"]), audit["missing"]["main_unexplained"][:50])
    add("main_expected_skip_due_p0", len(audit["missing"]["main_expected_skip_due_p0"]))
    add("p0_hash_mismatches", len(audit["p0_integrity"]["hash_mismatches"]), audit["p0_integrity"]["hash_mismatches"][:20])
    add("p0_key_inconsistent_hash", len(audit["p0_integrity"]["inconsistent_hash_within_p0_key"]))
    add("identity_mismatches", len(audit["identity_mismatches"]), audit["identity_mismatches"][:20])
    add("fatal_count", audit["fatal_count"])
    return rows


def fmt(value: Any, digits: int = 3) -> str:
    return "NA" if value is None else f"{value:.{digits}f}" if isinstance(value, float) else str(value)


def render_markdown(summary: Mapping[str, Any]) -> str:
    audit = summary["audit"]
    lines = [
        "# MESA revision experiment report", "",
        f"Audit: **{'PASS' if audit['complete_and_hash_clean'] else 'FAIL'}** "
        f"(fatal findings: {audit['fatal_count']}).", "",
        f"Observed {audit['observed']['p0']}/{audit['expected']['p0']} P0 records and "
        f"{audit['observed']['main']}/{audit['expected']['main']} main records.", "",
        "## Paired delay contrasts", "",
        "Negative log points and positive delay reduction favor arm A.", "",
        "| Family | Contrast (A vs B) | Pairs | Median log points | 95% CI | Delay reduction |", 
        "|---|---|---:|---:|---:|---:|",
    ]
    for row in summary["contrasts"]:
        lines.append(
            f"| {row['family']} | {row['arm_a']} vs {row['arm_b']} | {row['n_pairs']} | "
            f"{fmt(row.get('median_log_points'))} | [{fmt(row.get('ci95_log_low'))}, "
            f"{fmt(row.get('ci95_log_high'))}] | {fmt(row.get('delay_reduction_percent'))}% |"
        )
    ni = summary.get("noninferiority", {})
    lines.extend(
        ["", "## Noninferiority", "",
         f"tie_ts vs band5_ts uses a {NI_MARGIN_PERCENT:.1f}% margin "
         f"({NI_MARGIN_LOG_POINTS:.3f} log points). One-sided upper 95% bound: "
         f"{fmt(ni.get('upper95_log'))}; conclusion: **{ni.get('conclusion', 'insufficient_data')}**.", "",
         "## Failure ledger", "",
         "| Contrast | Both OK | Only A failed | Only B failed | Both failed | Missing | McNemar p |",
         "|---|---:|---:|---:|---:|---:|---:|"]
    )
    for row in summary["failure_ledger"]:
        lines.append(
            f"| {row['label']} | {row['both_ok']} | {row['only_a_failed']} | "
            f"{row['only_b_failed']} | {row['both_failed']} | {row['pair_with_missing_result']} | "
            f"{fmt(row.get('mcnemar_exact_p'))} |"
        )
    lines.extend(
        ["", "## Deadline and telemetry", "",
         "Telemetry is summarized by mode and arm in `revision_telemetry.csv`; missing telemetry is explicit.", "",
         "## Interpretation guardrail", "",
         "Do not use inferential rows as final paper evidence unless the audit passes. A failed P0 producer "
         "is reported separately from an unexplained missing main result.", ""]
    )
    return "\n".join(lines)


def analyze(
    p0_config_path: Path,
    main_config_path: Path,
    p0_results_path: Path,
    main_results_path: Path,
    outdir: Path,
    bootstrap_reps: int = DEFAULT_BOOTSTRAP,
    seed: int = DEFAULT_SEED,
) -> dict[str, Any]:
    _, p0_expected = load_config(p0_config_path)
    _, main_expected = load_config(main_config_path)
    p0_records, p0_errors = load_result_records(p0_results_path)
    main_records, main_errors = load_result_records(main_results_path)
    audit, _, main_by_id = audit_results(
        p0_expected, main_expected, p0_records, main_records, p0_errors, main_errors
    )
    entries = build_entries(main_expected, main_by_id)
    contrasts: list[dict[str, Any]] = []
    failure_rows: list[dict[str, Any]] = []

    def add(
        label: str, family: str, arm_a: str, arm_b: str, design: str | None,
        predicate: Callable[[Mapping[str, Any]], bool] | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
        pairs, failure = pair_entries(entries, arm_a, arm_b, design, predicate, label)
        result = summarize_contrast(label, family, arm_a, arm_b, pairs, bootstrap_reps, seed)
        contrasts.append(result)
        failure_rows.append(failure)
        return pairs, failure, result

    headline_pairs, _, headline = add(
        "headline_tie_ts_vs_stock", "headline", "tie_ts", "stock", "core",
        lambda e: (e.get("mode") or "active") == "active" and int(e.get("rep", 0)) == 0,
    )
    ni_pairs, _, ni = add(
        "noninferiority_tie_ts_vs_band5_ts", "noninferiority", "tie_ts", "band5_ts", "core",
        lambda e: (e.get("mode") or "active") == "active" and int(e.get("rep", 0)) == 0,
    )
    ni.update(
        {
            "margin_percent": NI_MARGIN_PERCENT, "margin_log_points": NI_MARGIN_LOG_POINTS,
            "conclusion": (
                "noninferior" if ni.get("upper95_log") is not None and ni["upper95_log"] < NI_MARGIN_LOG_POINTS
                else "not_established" if ni.get("upper95_log") is not None else "insufficient_data"
            ),
        }
    )

    factorial = (
        ("factor_1_complete_strict_vs_stock", "complete_strict", "stock"),
        ("factor_2_tie_random_vs_complete_strict", "tie_random", "complete_strict"),
        ("factor_3_tie_uniform_vs_tie_random", "tie_uniform", "tie_random"),
        ("factor_4_tie_ts_vs_tie_uniform", "tie_ts", "tie_uniform"),
        ("factor_5_band5_ts_vs_tie_ts", "band5_ts", "tie_ts"),
    )
    for label, arm_a, arm_b in factorial:
        add(label, "factorial", arm_a, arm_b, "factorial",
            lambda e: (e.get("mode") or "active") == "active" and int(e.get("rep", 0)) == 0)

    for arm_a, arm_b in (("tie_ts", "stock"), ("tie_ts", "band5_ts")):
        label = f"seed_collapsed_{arm_a}_vs_{arm_b}"
        raw_pairs, failure = pair_entries(
            entries, arm_a, arm_b, "seed", lambda e: (e.get("mode") or "active") == "active", label
        )
        collapsed = collapse_seed_pairs(raw_pairs)
        contrasts.append(summarize_contrast(label, "seed_collapsed", arm_a, arm_b,
                                            collapsed, bootstrap_reps, seed))
        failure_rows.append(failure)
        for rep in sorted({int(pair.get("rep", 0)) for pair in raw_pairs}):
            rep_pairs = [pair for pair in raw_pairs if int(pair.get("rep", 0)) == rep]
            contrasts.append(summarize_contrast(
                f"seed_rep{rep}_{arm_a}_vs_{arm_b}", "seed_by_rep", arm_a, arm_b,
                rep_pairs, bootstrap_reps, seed
            ))

    adaptive_hosts = {"lns2", "balance", "tackle_alns"}
    active_frozen_hosts, _, _ = add(
        "active_tie_ts_vs_stock_on_frozen_hosts", "active_frozen", "tie_ts", "stock", "factorial",
        lambda e: e.get("sota") in adaptive_hosts and (e.get("mode") or "active") == "active"
        and int(e.get("rep", 0)) == 0,
    )
    frozen_pairs, _, _ = add(
        "frozen_tie_ts_vs_stock", "active_frozen", "frozen_tie_ts", "frozen_stock", "frozen",
        lambda e: e.get("sota") in adaptive_hosts and (e.get("mode") or "") == "frozen"
        and int(e.get("rep", 0)) == 0,
    )
    active_minus_frozen = combine_active_frozen(active_frozen_hosts, frozen_pairs)
    frozen_difference = summarize_contrast(
        "active_minus_frozen_effect", "active_frozen", "active_effect", "frozen_effect",
        active_minus_frozen, bootstrap_reps, seed
    )
    frozen_difference["equivalence_margin_log_points"] = NI_MARGIN_LOG_POINTS
    frozen_difference["equivalent_within_3_percent"] = bool(
        frozen_difference.get("ci95_log_low") is not None
        and frozen_difference["ci95_log_low"] > -NI_MARGIN_LOG_POINTS
        and frozen_difference["ci95_log_high"] < NI_MARGIN_LOG_POINTS
    )
    contrasts.append(frozen_difference)

    add("scale_k8_vs_k16", "scale", "tie_ts_k8", "tie_ts", "scale",
        lambda e: (e.get("mode") or "active") == "active" and int(e.get("rep", 0)) == 0)
    add("scale_k32_vs_k16", "scale", "tie_ts_k32", "tie_ts", "scale",
        lambda e: (e.get("mode") or "active") == "active" and int(e.get("rep", 0)) == 0)

    telemetry = summarize_telemetry(entries)
    summary = {
        "schema_version": 1,
        "estimator": "median of 100*ln((delay_A+1)/(delay_B+1))",
        "bootstrap": {
            "scheme": "map -> setting -> scenario", "reps": bootstrap_reps, "seed": seed,
            "ci": "hierarchical percentile 95%; noninferiority uses one-sided upper 95%",
        },
        "audit": audit, "headline": headline, "noninferiority": ni,
        "contrasts": contrasts, "failure_ledger": failure_rows,
        "telemetry": telemetry,
        "notes": {
            "seed_analysis": "Replicate effects are collapsed by median within scenario before hierarchy resampling.",
            "delay_offset": "+1 prevents log(0) while preserving pair direction.",
            "failure_policy": "Statistical contrasts use both-OK pairs; discordant failures remain in the McNemar ledger.",
        },
    }
    outdir.mkdir(parents=True, exist_ok=True)
    with (outdir / "revision_summary.json").open("w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2, ensure_ascii=False, sort_keys=True, allow_nan=False)
        handle.write("\n")
    write_csv(outdir / "revision_contrasts.csv", contrasts)
    write_csv(outdir / "revision_completeness.csv", audit_csv_rows(audit))
    write_csv(outdir / "revision_failures.csv", failure_rows)
    write_csv(outdir / "revision_telemetry.csv", telemetry)
    (outdir / "revision_report.md").write_text(render_markdown(summary), encoding="utf-8")
    return summary


def make_synthetic_fixture(root: Path) -> tuple[Path, Path, Path, Path, Path]:
    p0_dir, main_dir, outdir = root / "p0", root / "main", root / "analysis"
    p0_dir.mkdir(parents=True)
    main_dir.mkdir(parents=True)
    p0_runs, main_runs = [], []
    arms = ("stock", "tie_ts", "band5_ts")
    for map_index, map_name in enumerate(("map_a", "map_b")):
        for scen in range(3):
            p0_id = f"p0.{map_name}.s{scen}"
            p0_key = f"solver|{map_name}|N10|s{scen}"
            p0_run = {
                "run_id": p0_id, "block_id": p0_id, "sota": "solver", "map": map_name,
                "N": 10, "scen": scen, "rep": 0, "arm": "p0_init", "mode": "p0",
                "p0_key": p0_key, "p0_run_id": p0_id,
            }
            p0_runs.append(p0_run)
            p0_record = dict(p0_run, status="ok", p0_sha256=f"hash-{map_name}-{scen}", metrics={})
            (p0_dir / f"{p0_id}.json").write_text(json.dumps(p0_record), encoding="utf-8")
            for arm_index, arm in enumerate(arms):
                run_id = f"main.{map_name}.s{scen}.{arm}"
                run = {
                    "run_id": run_id, "block_id": f"B.{map_name}.s{scen}", "sota": "solver",
                    "map": map_name, "N": 10, "scen": scen, "rep": 0, "arm": arm,
                    "mode": "active", "designs": ["core"], "p0_key": p0_key, "p0_run_id": p0_id,
                }
                main_runs.append(run)
                # tie_ts is always best; band5_ts is close; stock is worst.
                delay = 120.0 + 5 * map_index + scen - (20.0 if arm == "tie_ts" else 18.0 if arm == "band5_ts" else 0.0)
                record = dict(
                    run, status="ok", p0_sha256=f"hash-{map_name}-{scen}", wall_s=1.1,
                    t_limit=1.0, rss_kb=1000,
                    metrics={"delay": delay, "runtime": 1.0,
                             "mesa_telemetry": {"planner_calls": 10 + arm_index, "deadline_reject": 0}},
                )
                (main_dir / f"{run_id}.json").write_text(json.dumps(record), encoding="utf-8")
    p0_config = root / "p0_config.json"
    main_config = root / "main_config.json"
    p0_config.write_text(json.dumps({"blocks": [{"block_id": "P0", "runs": p0_runs}]}), encoding="utf-8")
    main_config.write_text(json.dumps({"blocks": [{"block_id": "B", "runs": main_runs}]}), encoding="utf-8")
    return p0_config, main_config, p0_dir, main_dir, outdir


def self_test() -> None:
    with tempfile.TemporaryDirectory(prefix="mesa_revision_aggregate_") as temporary:
        paths = make_synthetic_fixture(Path(temporary))
        summary = analyze(*paths, bootstrap_reps=200, seed=17)
        assert summary["audit"]["complete_and_hash_clean"]
        assert summary["headline"]["n_pairs"] == 6
        assert summary["headline"]["median_log_points"] < 0
        assert summary["noninferiority"]["conclusion"] == "noninferior"
        for filename in (
            "revision_summary.json", "revision_contrasts.csv", "revision_completeness.csv",
            "revision_failures.csv", "revision_telemetry.csv", "revision_report.md",
        ):
            assert (paths[-1] / filename).is_file(), filename
        # Prove that the P0 audit catches a consumer using the wrong shared initialization.
        target = paths[3] / "main.map_a.s0.tie_ts.json"
        bad = json.loads(target.read_text(encoding="utf-8"))
        bad["p0_sha256"] = "wrong-hash"
        target.write_text(json.dumps(bad), encoding="utf-8")
        broken = analyze(*paths, bootstrap_reps=10, seed=17)
        assert broken["audit"]["fatal_count"] > 0
        assert len(broken["audit"]["p0_integrity"]["hash_mismatches"]) == 1
    print("aggregate_revision.py synthetic self-test: PASS")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    project = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--p0-config", type=Path, default=project / "experiments/configs/revision_p0.json")
    parser.add_argument("--main-config", type=Path, default=project / "experiments/configs/revision_main.json")
    parser.add_argument("--p0-results", type=Path, default=project / "results/revision_p0")
    parser.add_argument("--main-results", type=Path, default=project / "results/revision")
    parser.add_argument("--outdir", type=Path, default=project / "results/revision_analysis")
    parser.add_argument("--bootstrap", type=int, default=DEFAULT_BOOTSTRAP)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--allow-incomplete", action="store_true",
                        help="Return success even when completeness/P0 audit fails (reports are still written).")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    if args.bootstrap < 0:
        parser.error("--bootstrap must be nonnegative")
    return args


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.self_test:
        self_test()
        return 0
    summary = analyze(
        args.p0_config, args.main_config, args.p0_results, args.main_results,
        args.outdir, args.bootstrap, args.seed,
    )
    audit = summary["audit"]
    print(f"Wrote revision analysis to {args.outdir}")
    print(f"Audit: {'PASS' if audit['complete_and_hash_clean'] else 'FAIL'}; fatal_count={audit['fatal_count']}")
    if audit["fatal_count"] and not args.allow_incomplete:
        print("Reports were written, but inference is not release-ready. Use --allow-incomplete only for diagnostics.",
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
