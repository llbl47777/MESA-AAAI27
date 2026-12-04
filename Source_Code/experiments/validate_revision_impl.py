#!/usr/bin/env python3
"""Static, fail-closed validation for gen_revision.py output."""
from __future__ import annotations

import hashlib
import json
import os
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gen_config_aaai as G
import gen_revision as R


class ValidationError(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise ValidationError(message)


def validate_md5(path):
    sidecar = path + ".md5"
    require(os.path.isfile(sidecar), f"missing md5 sidecar: {sidecar}")
    expected = open(sidecar, encoding="ascii").read().split()[0]
    actual = hashlib.md5(open(path, "rb").read()).hexdigest()
    require(expected == actual, f"md5 mismatch for {path}: {expected} != {actual}")


def expected_prefix(run):
    return G.PFX[run["sota"]]


def validate_arm_env(run):
    arm, env, p = run["arm"], run["env"], expected_prefix(run)
    require(env.get(p + "STRICT_CUTOFF") == "1", f"{run['run_id']}: missing STRICT_CUTOFF=1")
    is_ts = arm in {"tie_ts", "band5_ts", "frozen_tie_ts", "tie_ts_k8", "tie_ts_k32"}
    uses_ts_rng = is_ts or arm == "tie_uniform"
    if is_ts:
        require(env.get(p + "REPAIR") == "v5", f"{run['run_id']}: TS arm is not REPAIR=v5")
    if uses_ts_rng:
        require(env.get(p + "TS_SEED") == str(R.ts_seed(run["seed"])),
                f"{run['run_id']}: TS_SEED is not the stable search-seed derivation")
    else:
        require(p + "TS_SEED" not in env, f"{run['run_id']}: arm unexpectedly sets TS_SEED")
    uses_host_rng = run["sota"] in {"address", "tackle", "tackle_alns"}
    if uses_host_rng:
        require(env.get(p + "HOST_SEED") == str(R.host_seed(run["seed"])),
                f"{run['run_id']}: HOST_SEED is not the stable search-seed derivation")
    else:
        require(p + "HOST_SEED" not in env, f"{run['run_id']}: host unexpectedly sets HOST_SEED")
    if arm == "complete_strict":
        require(env.get(p + "ACCEPT") == "rr" and env.get(p + "RR_DELTA") == "-1",
                f"{run['run_id']}: complete-strict contract broken")
    if arm in {"tie_random", "tie_uniform", "tie_ts", "frozen_tie_ts", "tie_ts_k8", "tie_ts_k32"}:
        require(env.get(p + "ACCEPT") == "rr" and env.get(p + "RR_DELTA") == "0",
                f"{run['run_id']}: tie arm must use rr delta 0")
    if arm == "tie_uniform":
        require(env.get(p + "REPAIR") == "20" and env.get(p + "RB_ARMS") == "0,2,3,4"
                and env.get(p + "RB_EPS") == "1.0", f"{run['run_id']}: uniform portfolio contract broken")
    if arm == "band5_ts":
        require(env.get(p + "ACCEPT") == "rr" and env.get(p + "RR_DELTA") == "5",
                f"{run['run_id']}: band5 arm contract broken")
    expected_scale = "8" if arm == "tie_ts_k8" else "32" if arm == "tie_ts_k32" else "16"
    if is_ts:
        require(env.get(p + "TS_SCALE") == expected_scale,
                f"{run['run_id']}: TS_SCALE {env.get(p + 'TS_SCALE')} != {expected_scale}")
    frozen = arm.startswith("frozen_")
    require((env.get(p + "FREEZE_DESTROY") == "1") == frozen,
            f"{run['run_id']}: FREEZE_DESTROY does not match arm mode")
    if arm in {"stock", "frozen_stock"}:
        require(p + "ACCEPT" not in env and p + "REPAIR" not in env,
                f"{run['run_id']}: stock arm is not stock")


def validate_order_balance(search_blocks):
    groups = defaultdict(list)
    for block in search_blocks:
        armset = tuple(sorted(r["arm"] for r in block["runs"]))
        key = (block["mode"], block["sota"], block["map"], block["N"], block["rep"], armset)
        groups[key].append(block)
    for key, blocks in groups.items():
        # Only a multi-scenario stratum can demonstrate positional balance.
        if len(blocks) < 2:
            continue
        armset = key[-1]
        position = {arm: Counter() for arm in armset}
        for block in blocks:
            require(tuple(sorted(r["arm"] for r in block["runs"])) == armset,
                    f"arm set drift in order-balance group {key}")
            for pos, run in enumerate(block["runs"]):
                position[run["arm"]][pos] += 1
        for arm, counts in position.items():
            values = [counts[pos] for pos in range(len(armset))]
            require(max(values) - min(values) <= 1,
                    f"arm-order positions not balanced for {key}, {arm}: {values}")


def validate_design_pairs(search_blocks):
    required = {
        "core": set(R.CORE_ARMS), "factorial": set(R.FACTORIAL_ARMS),
        "seed": set(R.SEED_ARMS), "frozen": set(R.FROZEN_ARMS), "scale": set(R.SCALE_ARMS),
        "smoke": set(R.FACTORIAL_ARMS + ("tie_ts_k8", "tie_ts_k32")),
        "smoke_frozen": set(R.FROZEN_ARMS),
    }
    for block in search_blocks:
        by_design = defaultdict(set)
        for run in block["runs"]:
            for design in run.get("designs", []):
                by_design[design].add(run["arm"])
        for design in block.get("designs", []):
            require(by_design[design] == required[design],
                    f"{block['block_id']}: incomplete {design} pairing: {sorted(by_design[design])}")


def validate_counts(cfg, p0_blocks, search_blocks):
    expected = cfg["preregistered_counts"]
    p0_runs = [r for b in p0_blocks for r in b["runs"]]
    search_runs = [r for b in search_blocks for r in b["runs"]]
    actual = {
        "p0_runs": len(p0_runs), "search_runs_unique": len(search_runs),
        "total_runs": len(p0_runs) + len(search_runs), "p0_blocks": len(p0_blocks),
        "search_blocks": len(search_blocks), "total_blocks": len(cfg["blocks"]),
    }
    for key, value in actual.items():
        require(expected[key] == value, f"count {key}: expected {expected[key]}, got {value}")
    memberships = Counter()
    for run in search_runs:
        memberships.update(run.get("designs", []))
    require(dict(sorted(memberships.items())) == dict(sorted(expected["design_membership_runs"].items())),
            f"design membership counts differ: expected={expected['design_membership_runs']} actual={dict(memberships)}")


def validate(path):
    validate_md5(path)
    with open(path, encoding="utf-8") as fh:
        cfg = json.load(fh)
    require(cfg.get("capture_stdout") is True, "capture_stdout must be true")
    require(cfg.get("p0_failure_policy") == "skip_downstream_block", "unsafe P0 failure policy")
    if cfg["experiment"] == "aaai27_revision":
        require(cfg["core_cap"] == R.CORE_CAP, f"main revision must use {R.CORE_CAP} workers")

    blocks = cfg["blocks"]
    require(len({b["block_id"] for b in blocks}) == len(blocks), "duplicate block_id")
    runs = [r for b in blocks for r in b["runs"]]
    require(len({r["run_id"] for r in runs}) == len(runs), "duplicate run_id")
    scientific_keys = [(r["sota"], r["map"], r["N"], r["scen"], r["rep"], r["arm"],
                        r.get("mode", "p0")) for r in runs]
    require(len(set(scientific_keys)) == len(scientific_keys), "duplicate scientific run key")

    p0_blocks = [b for b in blocks if b["phase"] == "I0"]
    search_blocks = [b for b in blocks if b["phase"] == "R"]
    require(len(p0_blocks) + len(search_blocks) == len(blocks), "unknown phase in revision config")
    p0_by_key = {}
    path_by_key = {}
    for block in p0_blocks:
        require(len(block["runs"]) == 1, f"{block['block_id']}: P0 block must contain one run")
        run = block["runs"][0]
        require(run.get("p0_generate") is True and run.get("maxiter") == "0",
                f"{run['run_id']}: invalid P0 generation contract")
        pk = run["p0_key"]
        require(pk not in p0_by_key, f"duplicate P0 key {pk}")
        require(".r" not in pk, f"P0 key improperly contains a search replicate: {pk}")
        p0_by_key[pk] = run
        path_by_key[pk] = run["output_paths"]
    require(len(set(path_by_key.values())) == len(path_by_key), "two P0 keys share output_paths")

    for block in search_blocks:
        require(block["runs"], f"empty search block {block['block_id']}")
        if block["sota"] in {"address", "tackle", "tackle_alns"}:
            prefix = G.PFX[block["sota"]]
            host_seeds = {run["env"].get(prefix + "HOST_SEED") for run in block["runs"]}
            require(len(host_seeds) == 1 and None not in host_seeds,
                    f"{block['block_id']}: search arms do not share one HOST_SEED")
            require(host_seeds == {str(R.host_seed(block["runs"][0]["seed"]))},
                    f"{block['block_id']}: block HOST_SEED derivation broken")
        for run in block["runs"]:
            require(run.get("requires_p0") is True, f"{run['run_id']}: does not require P0")
            pk = run["p0_key"]
            require(pk in p0_by_key, f"{run['run_id']}: missing P0 generator for {pk}")
            require(run["input_paths"] == path_by_key[pk], f"{run['run_id']}: P0 path mismatch")
            require(run["seed"] == R.search_seed(run["scen"], run["rep"]),
                    f"{run['run_id']}: search seed mapping broken")
            validate_arm_env(run)

    referenced = {r["p0_key"] for b in search_blocks for r in b["runs"]}
    require(referenced == set(p0_by_key), "orphan or unreferenced P0 key")
    validate_design_pairs(search_blocks)
    validate_order_balance(search_blocks)
    validate_counts(cfg, p0_blocks, search_blocks)

    counts = cfg["preregistered_counts"]
    print(f"PASS {os.path.basename(path)}: blocks={counts['total_blocks']} runs={counts['total_runs']} "
          f"(P0={counts['p0_runs']}, search={counts['search_runs_unique']}) "
          f"memberships={counts['design_membership_runs']}")


def main():
    paths = sys.argv[1:] or [
        os.path.join(HERE, "configs", "revision.json"),
        os.path.join(HERE, "configs", "revision_smoke.json"),
    ]
    try:
        for path in paths:
            validate(os.path.abspath(path))
    except (OSError, KeyError, ValueError, ValidationError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        raise SystemExit(2)


if __name__ == "__main__":
    main()
