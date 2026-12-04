#!/usr/bin/env python3
"""Regenerate the main-table effects (hierarchical bootstrap), the stratified
dev/untouched/all effects, and the global non-inferiority lower bound from
run-level data.

Inputs : runlevel_all.csv.gz  (146,660-row run-level table; uses batch=A, arms
         stock/<arm>, status=ok)
         per-cell aggregate JSON for improving-cell counts and ub95 flags.
         Accepts either schema:
           A_allarms.json     {host: {cellkey: {map,N,arms:{arm:{hl_l,ub95_l,..}}}}}
           A_full_permap.json {host: [ {map,N,hl_l,ub95_l,..} ]}   (arm=full only)

Arm selection (--arm):
  full    = MESA-Auto  (SPSA-adapted acceptance band + Thompson order)
  rr5_v5  = MESA-Band5 (fixed delta=5 acceptance band + Thompson order)

Strata (--strata, comma list):
  dev       = the 11 official maps used during development (hardcoded below)
  untouched = the 22 official maps never touched during development
  all       = all 33 official maps (this is the paper's pooled headline row)

Statistic (per host and per stratum):
  point   : median of the pooled scenario-paired log effects
            l = 100*ln((delay_MESA+1)/(delay_original+1)) over all complete pairs
            (pairing unit (host,map,N,scen)).
  interval: hierarchical bootstrap, B=2000. Each replicate resamples (i) the
            stratum's maps with replacement, (ii) within each sampled map its
            cells (map,N combinations), (iii) within each cell its scenario
            pairs; the replicate statistic is the median of the pooled
            resampled l. Percentile 2.5/97.5.
  display : bt = (1 - exp(l/100)) * 100 (true % reduction).

Non-inferiority lower bound:
  proportion of the 285 official cells with ub95(l) <= 100*ln(1.03) (per-cell
  BCa upper bounds precomputed in the released per-cell table); cluster
  bootstrap resamples MAPS (B=5000), one-sided 95% lower bound = 5th
  percentile of the resampled proportion.

Determinism: every bootstrap consumes its OWN generator, seeded
np.random.default_rng([SEED, crc32("<arm>.<host|stratum|margin tag>")]).
Outputs are therefore independent of invocation order and of which subset of
hosts/strata is requested: any run reproduces identical values. Cite these
script outputs, not ad-hoc recomputations (a shared-stream bootstrap wobbles
by ~0.1 in the CI endpoints depending on call order).

Canonical paper invocation:
  python3 regen_table1.py runlevel_all.csv.gz A_allarms.json \
      --arm rr5_v5 --strata dev,untouched,all
"""
import argparse
import csv
import gzip
import json
import math
import sys
from collections import defaultdict
from zlib import crc32

import numpy as np

SEED = 20260716
B_TABLE = 2000
B_MARGIN = 5000
MARGIN_L = 100.0 * math.log(1.03)
HOSTS = ["lns2", "balance", "address", "tackle", "tackle_alns"]
LABEL = {"lns2": "MAPF-LNS2", "balance": "BALANCE", "address": "ADDRESS",
         "tackle": "TACKLE", "tackle_alns": "MAPF-LNS (ALNS)"}
ARMNAME = {"full": "MESA-Auto", "rr5_v5": "MESA-Band5"}
# The 11 official maps consulted at any point during development (all other
# 22 official maps were first run in the frozen confirmatory battery).
DEV_MAPS = {"maze-32-32-2", "maze-128-128-10", "maze-32-32-4",
            "random-32-32-20", "random-64-64-10", "room-32-32-4",
            "room-64-64-8", "warehouse-10-20-10-2-1", "den312d",
            "empty-48-48", "Paris_1_256"}


def bt(l):
    return (1.0 - math.exp(l / 100.0)) * 100.0


def rng_for(tag):
    return np.random.default_rng([SEED, crc32(tag.encode())])


def load_pairs(runlevel_path, arm):
    """host -> map -> cell(N) -> np.array of paired l (scenario level)."""
    raw = defaultdict(dict)
    with gzip.open(runlevel_path, "rt", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["batch"] != "A" or r["arm"] not in ("stock", arm):
                continue
            if r["status"] != "ok" or not r["delay"]:
                continue
            raw[(r["host"], r["map"], r["N"], r["scen"])][r["arm"]] = float(r["delay"])
    tree = {h: defaultdict(lambda: defaultdict(list)) for h in HOSTS}
    for (h, mp, N, sc), d in raw.items():
        if "stock" in d and arm in d:
            l = 100.0 * math.log((d[arm] + 1.0) / (d["stock"] + 1.0))
            tree[h][mp][N].append(l)
    return {h: {mp: {N: np.asarray(v) for N, v in cells.items()}
                for mp, cells in maps.items()} for h, maps in tree.items()}


def hier_boot(maps_dict, rng, B):
    """maps_dict: map -> cell -> np.array(l). Returns (point, lo, hi) of the pooled
    scenario-pair median under the map->cell->pair hierarchical bootstrap."""
    map_names = sorted(maps_dict)
    pooled = np.concatenate([maps_dict[m][c] for m in map_names for c in maps_dict[m]])
    point = float(np.median(pooled))
    reps = np.empty(B)
    for b in range(B):
        chunks = []
        for m in rng.choice(map_names, size=len(map_names), replace=True):
            cells = sorted(maps_dict[m])
            for c in rng.choice(len(cells), size=len(cells), replace=True):
                arr = maps_dict[m][cells[c]]
                chunks.append(arr[rng.integers(0, len(arr), size=len(arr))])
        reps[b] = np.median(np.concatenate(chunks))
    return point, float(np.percentile(reps, 2.5)), float(np.percentile(reps, 97.5))


def load_percell(percell_path, arm):
    """Yield (host, map, hl_l, ub95_l) per official cell for the chosen arm.
    Accepts the A_allarms.json nested schema or the flat A_full_permap.json
    schema (the latter only carries arm=full)."""
    cells = json.load(open(percell_path, encoding="utf-8"))
    out = []
    for h in HOSTS:
        entries = cells[h]
        if isinstance(entries, dict):          # A_allarms.json
            for ck, c in entries.items():
                a = c.get("arms", {}).get(arm)
                if a and a.get("hl_l") is not None:
                    out.append((h, c["map"], a["hl_l"], a.get("ub95_l")))
        else:                                  # A_full_permap.json (flat)
            if arm != "full":
                sys.exit(f"ERROR: {percell_path} only carries arm=full; "
                         f"pass A_allarms.json for --arm {arm}")
            for c in entries:
                if c.get("hl_l") is not None:
                    out.append((h, c["map"], c["hl_l"], c.get("ub95_l")))
    return out


def margin_bound(percell, rng):
    per_map = defaultdict(list)   # map -> [pass(0/1) per cell, across hosts]
    n = ok = 0
    for h, mp, hl_l, ub in percell:
        if ub is None:
            continue
        p = 1 if ub <= MARGIN_L else 0
        per_map[mp].append(p)
        n += 1
        ok += p
    maps = sorted(per_map)
    reps = np.empty(B_MARGIN)
    for b in range(B_MARGIN):
        sel = rng.choice(maps, size=len(maps), replace=True)
        flags = [f for m in sel for f in per_map[m]]
        reps[b] = sum(flags) / len(flags)
    return ok, n, ok / n, float(np.percentile(reps, 5.0))


def stratum_maps(name, all_names):
    if name == "dev":
        return sorted(m for m in all_names if m in DEV_MAPS)
    if name == "untouched":
        return sorted(m for m in all_names if m not in DEV_MAPS)
    if name == "all":
        return sorted(all_names)
    sys.exit(f"ERROR: unknown stratum '{name}' (use dev,untouched,all)")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runlevel", nargs="?", default="runlevel_all.csv.gz")
    ap.add_argument("percell", nargs="?", default="A_allarms.json")
    ap.add_argument("--arm", choices=["full", "rr5_v5"], default="rr5_v5",
                    help="MESA arm to contrast against the original host "
                         "(full=MESA-Auto, rr5_v5=MESA-Band5; default: rr5_v5)")
    ap.add_argument("--strata", default="dev,untouched,all",
                    help="comma list from {dev,untouched,all} (default: all three)")
    args = ap.parse_args()
    arm = args.arm
    strata = [s.strip() for s in args.strata.split(",") if s.strip()]

    tree = load_pairs(args.runlevel, arm)
    percell = load_percell(args.percell, arm)
    impr = defaultdict(lambda: [0, 0])   # map -> [improving, total] cells
    for h, mp, hl_l, ub in percell:
        impr[mp][1] += 1
        impr[mp][0] += 1 if hl_l < 0 else 0

    print(f"arm = {arm} ({ARMNAME[arm]}) vs original; "
          f"B_table={B_TABLE}, B_margin={B_MARGIN}, seed base={SEED} "
          f"(per-output substreams, order-independent)")

    print(f"\n-- per-host (all 33 official maps) --")
    print(f"{'Host':16s} {'median l':>9s} {'95% CI (l)':>20s} {'bt':>6s} {'CI (bt)':>16s} {'impr':>9s}")
    all_maps = defaultdict(dict)
    for h in HOSTS:
        pt, lo, hi = hier_boot(tree[h], rng_for(f"{arm}.host.{h}"), B_TABLE)
        hi_, ht_ = (sum(1 for hh, mp, l_, u in percell if hh == h and l_ < 0),
                    sum(1 for hh, mp, l_, u in percell if hh == h))
        print(f"{LABEL[h]:16s} {pt:9.2f} [{lo:8.2f},{hi:8.2f}] {bt(pt):5.1f}% "
              f"[{bt(hi):5.1f},{bt(lo):5.1f}]% {hi_:>4d}/{ht_:<4d}")
        for mp, cells in tree[h].items():
            for N, arr in cells.items():
                all_maps[mp][(h, N)] = arr
    all_names = sorted(all_maps)

    print(f"\n-- strata (pooled across the 5 hosts) --")
    print(f"{'Stratum':16s} {'maps':>5s} {'cells':>6s} {'median l':>9s} "
          f"{'95% CI (l)':>20s} {'bt':>6s} {'CI (bt)':>16s} {'impr':>9s}")
    for s in strata:
        names = stratum_maps(s, all_names)
        sub = {m: all_maps[m] for m in names}
        pt, lo, hi = hier_boot(sub, rng_for(f"{arm}.stratum.{s}"), B_TABLE)
        si = sum(impr[m][0] for m in names)
        st = sum(impr[m][1] for m in names)
        ncell = sum(len(c) for c in sub.values())
        print(f"{s:16s} {len(names):5d} {ncell:6d} {pt:9.2f} "
              f"[{lo:8.2f},{hi:8.2f}] {bt(pt):5.1f}% [{bt(hi):5.1f},{bt(lo):5.1f}]% "
              f"{si:>4d}/{st:<4d}")

    ok, n, prop, lb = margin_bound(percell, rng_for(f"{arm}.margin"))
    print(f"\nnon-inferiority (3% margin): {ok}/{n} = {prop:.1%}; "
          f"map-clustered one-sided 95% lower bound = {lb:.1%} (B={B_MARGIN})")


if __name__ == "__main__":
    main()
