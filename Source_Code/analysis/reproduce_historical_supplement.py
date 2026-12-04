#!/usr/bin/env python3
"""Recompute historical supplement controls from the two released row tables."""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from scipy.stats import wilcoxon


def median(values):
    return float(statistics.median(values))


def hodges_lehmann(values):
    values = list(values)
    return median((values[i] + values[j]) / 2.0
                  for i in range(len(values)) for j in range(i, len(values)))


def bt(log_point):
    return 100.0 * (1.0 - math.exp(log_point / 100.0))


def load(path: Path):
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def key(row):
    return row["host"], row["map"], int(row["N"]), int(row["scen"]), int(row["rep"])


def paired(rows, arm_a, arm_b, metric="delay", batch=None):
    indexed = defaultdict(dict)
    for row in rows:
        if batch and row["batch"] != batch:
            continue
        if row["arm"] not in {arm_a, arm_b} or row["status"] != "ok" or not row.get(metric):
            continue
        indexed[key(row)][row["arm"]] = float(row[metric])
    effects = [100.0 * math.log((arms[arm_a] + 1.0) / (arms[arm_b] + 1.0))
               for arms in indexed.values() if arm_a in arms and arm_b in arms]
    if not effects:
        return {"n": 0}
    estimate = hodges_lehmann(effects)
    nonzero = [value for value in effects if value != 0]
    p_value = float(wilcoxon(effects, alternative="less", zero_method="pratt").pvalue) if nonzero else 1.0
    return {
        "n": len(effects), "hl_log_points": estimate, "reduction_percent": bt(estimate),
        "wins": sum(value < 0 for value in effects), "ties": sum(value == 0 for value in effects),
        "losses": sum(value > 0 for value in effects), "wilcoxon_less_p": p_value,
    }


def per_cell_effects(rows, comparisons):
    """Return every paired cell estimate used by the breadth/supplement tables.

    A cell is a (host, map, agent-count) triple.  Pairing is performed within
    scenario and replicate before the Hodges--Lehmann cell estimate is formed.
    Keeping this ledger in the regenerated output makes the reported medians,
    N-sweeps, adverse cases, and margin counts independently auditable.
    """
    output = {}
    for batch, arm_a, arm_b, metric in comparisons:
        indexed = defaultdict(dict)
        for row in rows:
            if (row["batch"] != batch or row["status"] != "ok"
                    or row["arm"] not in {arm_a, arm_b} or not row.get(metric)):
                continue
            indexed[key(row)][row["arm"]] = float(row[metric])
        by_cell = defaultdict(list)
        for (host, map_name, agents, _scenario, _replicate), arms in indexed.items():
            if arm_a in arms and arm_b in arms:
                by_cell[(host, map_name, agents)].append(
                    100.0 * math.log((arms[arm_a] + 1.0) / (arms[arm_b] + 1.0)))
        cells = []
        for (host, map_name, agents), values in sorted(by_cell.items()):
            estimate = hodges_lehmann(values)
            cells.append({
                "host": host, "map": map_name, "N": agents, "n_pairs": len(values),
                "hl_log_points": estimate, "reduction_percent": bt(estimate),
                "wins": sum(value < 0 for value in values),
                "ties": sum(value == 0 for value in values),
                "losses": sum(value > 0 for value in values),
            })
        output[f"{batch}:{arm_a}_vs_{arm_b}:{metric}"] = cells
    return output


def lock_table(rows):
    selected = [row for row in rows if row["batch"] == "L" and row["status"] == "ok"
                and row["arm"] in {"stock", "full"} and row.get("delay")]
    per_scenario = defaultdict(lambda: defaultdict(list))
    for row in selected:
        cell = row["host"], row["map"], int(row["N"]), int(row["scen"])
        per_scenario[cell][row["arm"]].append(float(row["delay"]))
    cells = defaultdict(lambda: defaultdict(list))
    for (host, map_name, agents, _scenario), arms in per_scenario.items():
        if arms["stock"] and arms["full"]:
            cell = host, map_name, agents
            cells[cell]["stock"].append(median(arms["stock"]))
            cells[cell]["full"].append(median(arms["full"]))
    output = []
    for (host, map_name, agents), arms in sorted(cells.items()):
        effects = [100.0 * math.log((a + 1.0) / (b + 1.0))
                   for a, b in zip(arms["full"], arms["stock"])]
        estimate = hodges_lehmann(effects)
        output.append({
            "host": host, "map": map_name, "N": agents, "n_scenarios": len(effects),
            "original_median": median(arms["stock"]), "mesa_auto_median": median(arms["full"]),
            "hl_log_points": estimate, "reduction_percent": bt(estimate),
            "wins": sum(value < 0 for value in effects), "ties": sum(value == 0 for value in effects),
            "losses": sum(value > 0 for value in effects),
            "wilcoxon_less_p": float(wilcoxon(effects, alternative="less", zero_method="pratt").pvalue),
        })
    return output


def anytime_auc(rows):
    output = {}
    for arm in ("full", "rr5_v5", "spsa_20", "rr20_v5", "rr50_v5"):
        output[f"{arm}_vs_stock_auc"] = paired(rows, arm, "stock", "traj_auc_delay", "B")
    return output


def pull_summary(rows):
    columns = ("pull_random", "pull_longest", "pull_shortest", "pull_mostdel", "pull_leastdel")
    accum = defaultdict(list)
    for row in rows:
        if row["status"] != "ok" or not any(row.get(column) for column in columns):
            continue
        values = [float(row[column] or 0) for column in columns]
        total = sum(values)
        if total:
            accum[row["arm"]].append([value / total for value in values])
    output = {}
    for arm, vectors in sorted(accum.items()):
        output[arm] = {"n": len(vectors), "mean_share": {
            column.removeprefix("pull_"): sum(vector[i] for vector in vectors) / len(vectors)
            for i, column in enumerate(columns)}}
    return output


def failure_census(rows):
    status = Counter((row["batch"], row["status"]) for row in rows)
    reasons = Counter((row["batch"], row["reason"] or "<none>") for row in rows if row["status"] != "ok")
    return {
        "status": {f"{batch}:{value}": count for (batch, value), count in sorted(status.items())},
        "failure_reasons": {f"{batch}:{reason}": count for (batch, reason), count in sorted(reasons.items())},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=Path("data_release"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    breadth = args.data_root / "breadth"
    main_rows = load(breadth / "runlevel_all.csv.gz")
    supplement_rows = load(breadth / "runlevel_supplement.csv.gz")

    sa_ta = {}
    for arm_a, arm_b in (
        ("sa", "stock"), ("ta", "stock"), ("rr5_v5", "sa"), ("rr5_v5", "ta"),
        ("full", "sa"), ("full", "ta"), ("sa", "ta"),
        ("rr5_v5", "sa5"), ("rr5_v5", "sa50"), ("rr5_v5", "ta5"), ("rr5_v5", "ta50"),
    ):
        sa_ta[f"{arm_a}_vs_{arm_b}"] = paired(supplement_rows, arm_a, arm_b, batch="SA")

    report = {
        "schema": "mesa-historical-supplement-reproduction-v1",
        "main_rows": len(main_rows), "supplement_rows": len(supplement_rows),
        "failure_census_main": failure_census(main_rows),
        "failure_census_supplement": failure_census(supplement_rows),
        "low_concurrency_lock": lock_table(main_rows),
        "sa_ta_controls": sa_ta,
        "auc_controls": anytime_auc(supplement_rows),
        "repair_arm_pulls": pull_summary(supplement_rows),
        "breadth_cell_effects": per_cell_effects(main_rows, (
            ("A", "rr5_v5", "stock", "delay"),
            ("A", "full", "stock", "delay"),
            ("A", "spsa_20", "stock", "delay"),
            ("A", "rr20_v5", "stock", "delay"),
            ("A", "rr50_v5", "stock", "delay"),
            ("G", "rr5_v5", "stock", "delay"),
            ("L", "full", "stock", "delay"),
        )),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8", newline="\n")
    print(f"wrote {args.out}")
    print(f"LOCK cells={len(report['low_concurrency_lock'])}; "
          f"SA/TA contrasts={len(sa_ta)}; supplement rows={len(supplement_rows)}")


if __name__ == "__main__":
    main()
