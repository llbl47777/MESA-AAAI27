#!/usr/bin/env python3
"""Fail-closed validator for the frozen second revision battery."""
from __future__ import annotations

import copy
import hashlib
import json
import os
import sys
from collections import Counter, defaultdict

import gen_revision as R
import gen_revision_followup as F


HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_DIR = os.path.join(HERE, "configs")


class ValidationError(RuntimeError):
    pass


def require(condition, message: str) -> None:
    if not condition:
        raise ValidationError(message)


def load_with_md5(path: str) -> dict:
    sidecar = path + ".md5"
    require(os.path.isfile(sidecar), f"missing md5 sidecar: {sidecar}")
    expected = open(sidecar, encoding="ascii").read().split()[0]
    actual = hashlib.md5(open(path, "rb").read()).hexdigest()
    require(actual == expected, f"md5 mismatch for {path}")
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def load_p0_contract() -> tuple[dict[str, dict], str]:
    path = os.path.join(CONFIG_DIR, "revision_p0.json")
    config = load_with_md5(path)
    records = {}
    for block in config["blocks"]:
        for run in block["runs"]:
            require(run["p0_key"] not in records, f"duplicate source P0 key {run['p0_key']}")
            records[run["p0_key"]] = run
    return records, F.file_sha256(path)


def expected_cells(hosts) -> set[tuple]:
    return {
        (sota, map_name, R.G.frac_n(R.G.NSTAR[map_name], fraction), scenario, 0)
        for map_name in R.COMPONENT_MAPS for fraction in R.COMPONENT_FRACS
        for sota in hosts for scenario in R.G.SCENS_OFFICIAL
    }


def validate_environment(run: dict, design: str) -> None:
    arm, sota, seed = run["arm"], run["sota"], run["seed"]
    prefix, env = R.G.PFX[sota], run["env"]
    require(env.get(prefix + "STRICT_CUTOFF") == "1", f"{run['run_id']}: strict cutoff missing")
    uses_host_rng = sota in {"address", "tackle", "tackle_alns"}
    if uses_host_rng:
        require(env.get(prefix + "HOST_SEED") == str(R.host_seed(seed)),
                f"{run['run_id']}: HOST_SEED contract broken")
    else:
        require(prefix + "HOST_SEED" not in env, f"{run['run_id']}: unexpected HOST_SEED")

    if design == "followup_active":
        require(env == F.followup_env(sota, arm, seed), f"{run['run_id']}: active env is not exact")
        require(env.get(prefix + "REPAIR") == "v5", f"{run['run_id']}: REPAIR must be v5")
        require(env.get(prefix + "TS_SCALE") == "16", f"{run['run_id']}: TS_SCALE must be 16")
        require(env.get(prefix + "TS_SEED") == str(R.ts_seed(seed)),
                f"{run['run_id']}: TS_SEED contract broken")
        require(prefix + "FREEZE_DESTROY" not in env, f"{run['run_id']}: active arm freezes destroy")
        # There is deliberately no SA_SEED: g_sata_rng is a fixed per-process stream in this binary.
        require(prefix + "SA_SEED" not in env, f"{run['run_id']}: ineffective SA_SEED is forbidden")
        if arm == "strict_ts":
            require(env.get(prefix + "ACCEPT") == "rr" and env.get(prefix + "RR_DELTA") == "-1",
                    f"{run['run_id']}: strict_ts acceptance broken")
            require(prefix + "SA_T0" not in env and prefix + "TA_TAU0" not in env,
                    f"{run['run_id']}: strict_ts carries SA/TA temperature")
        elif arm == "sa_ts":
            require(env.get(prefix + "ACCEPT") == "sa" and env.get(prefix + "SA_T0") == "20",
                    f"{run['run_id']}: sa_ts acceptance/T0 broken")
            require(prefix + "RR_DELTA" not in env and prefix + "TA_TAU0" not in env,
                    f"{run['run_id']}: sa_ts carries incompatible keys")
        elif arm == "ta_ts":
            require(env.get(prefix + "ACCEPT") == "ta" and env.get(prefix + "TA_TAU0") == "20",
                    f"{run['run_id']}: ta_ts acceptance/tau0 broken")
            require(prefix + "RR_DELTA" not in env and prefix + "SA_T0" not in env,
                    f"{run['run_id']}: ta_ts carries incompatible keys")
        else:
            raise ValidationError(f"{run['run_id']}: unknown active arm")
    else:
        require(env == R.arm_env(sota, arm, seed), f"{run['run_id']}: frozen env is not exact")
        require(env.get(prefix + "FREEZE_DESTROY") == "1",
                f"{run['run_id']}: frozen arm does not freeze destroy")
        if arm == "frozen_stock":
            require(prefix + "ACCEPT" not in env and prefix + "REPAIR" not in env,
                    f"{run['run_id']}: frozen_stock is not stock")
        elif arm == "frozen_tie_ts":
            require(env.get(prefix + "ACCEPT") == "rr" and env.get(prefix + "RR_DELTA") == "0",
                    f"{run['run_id']}: frozen_tie_ts acceptance broken")
            require(env.get(prefix + "REPAIR") == "v5" and env.get(prefix + "TS_SCALE") == "16",
                    f"{run['run_id']}: frozen_tie_ts portfolio broken")
            require(env.get(prefix + "TS_SEED") == str(R.ts_seed(seed)),
                    f"{run['run_id']}: frozen_tie_ts TS_SEED broken")
        else:
            raise ValidationError(f"{run['run_id']}: unknown frozen arm")


def validate_balance(blocks: list[dict], arms: tuple[str, ...]) -> None:
    positions = defaultdict(lambda: {arm: Counter() for arm in arms})
    for block in blocks:
        cell = (block["sota"], block["map"], block["N"])
        for position, run in enumerate(block["runs"]):
            positions[cell][run["arm"]][position] += 1
    for cell, by_arm in positions.items():
        for arm, counts in by_arm.items():
            values = [counts[position] for position in range(len(arms))]
            require(max(values) - min(values) <= 1,
                    f"{cell}/{arm}: unbalanced arm positions {values}")


def validate_config(config: dict, p0_by_key: dict[str, dict], p0_sha256: str) -> None:
    experiment = config.get("experiment")
    if experiment == "aaai27_revision_followup_active":
        design, hosts, arms, expected = "followup_active", F.ACTIVE_HOSTS, F.ACTIVE_ARMS, F.EXPECTED_ACTIVE
        mode, prefix = "active", "R2A."
    elif experiment == "aaai27_revision_followup_frozen":
        design, hosts, arms, expected = "followup_frozen", F.FROZEN_EXTENSION_HOSTS, F.FROZEN_ARMS, F.EXPECTED_FROZEN
        mode, prefix = "frozen", "R2F."
    else:
        raise ValidationError(f"wrong experiment: {experiment}")

    require(config.get("frozen_before_primary_results") is True, "follow-up is not marked pre-result frozen")
    require(config.get("amendment") == F.AMENDMENT, "dated amendment reference missing")
    require(config.get("stage") == "followup_search" and config.get("phase_order") == ["R"],
            "follow-up must be search-only phase R")
    require(config.get("requires_completed_p0") is True and config.get("p0_runtime_binding_required") is True,
            "runtime P0 binding is not fail-closed")
    require(config.get("p0_config") == "experiments/configs/revision_p0.json",
            "source P0 config placeholder changed")
    require(config.get("p0_results_dir") == "results/revision_p0", "source P0 ledger placeholder changed")
    require(config.get("source_p0_config_sha256") == p0_sha256, "source P0 config hash changed")
    require(config.get("workdir") == "work/revision", "follow-up must share the P0 workdir")
    require(config.get("capture_stdout") is True and config.get("p0_failure_policy") == "skip_downstream_block",
            "telemetry or P0 failure policy changed")

    blocks = config.get("blocks", [])
    runs = [run for block in blocks for run in block.get("runs", [])]
    require(len(blocks) == expected["search_blocks"], f"block count {len(blocks)} != {expected['search_blocks']}")
    require(len(runs) == expected["search_runs_unique"], f"run count {len(runs)} != {expected['search_runs_unique']}")
    require(config.get("preregistered_counts") == expected, "preregistered count object changed")
    require(len({block.get("block_id") for block in blocks}) == len(blocks), "duplicate block id")
    require(len({run.get("run_id") for run in runs}) == len(runs), "duplicate run id")
    require(all(str(run["run_id"]).startswith(prefix) for run in runs), "follow-up run ID namespace broken")
    require(Counter(run["arm"] for run in runs) == Counter(expected["arm_runs"]), "per-arm counts changed")
    require(Counter(d for run in runs for d in run.get("designs", [])) == Counter({design: len(runs)}),
            "design membership counts changed")

    observed_cells = set()
    for block in blocks:
        require(block.get("phase") == "R" and block.get("mode") == mode, f"{block.get('block_id')}: phase/mode")
        require(block.get("shuffle_arms") is False and block.get("requires_phase") == "I0",
                f"{block.get('block_id')}: arm order/P0 phase contract")
        require(tuple(sorted(run["arm"] for run in block["runs"])) == tuple(sorted(arms)),
                f"{block['block_id']}: wrong arm set")
        require(len(block["runs"]) == len(arms), f"{block['block_id']}: wrong block width")
        host_seeds = set()
        for run in block["runs"]:
            require(run["block_id"] == block["block_id"], f"{run['run_id']}: block id mismatch")
            require(run["rep"] == 0 and run["source"] == "official", f"{run['run_id']}: rep/source changed")
            require(run["seed"] == R.search_seed(run["scen"], 0), f"{run['run_id']}: search seed changed")
            require(run.get("requires_p0") is True, f"{run['run_id']}: does not require P0")
            expected_key = R.p0_key(run["sota"], run["map"], run["N"], run["scen"])
            require(run["p0_key"] == expected_key and ".r" not in expected_key,
                    f"{run['run_id']}: P0 key changed or contains rep")
            require(run["input_paths"] == R.p0_path(run["sota"], run["map"], run["N"], run["scen"]),
                    f"{run['run_id']}: P0 path mismatch")
            producer = p0_by_key.get(expected_key)
            require(producer is not None, f"{run['run_id']}: P0 producer missing")
            require(run["p0_run_id"] == producer["run_id"], f"{run['run_id']}: P0 run id mismatch")
            require(run["input_paths"] == producer["output_paths"], f"{run['run_id']}: producer path mismatch")
            validate_environment(run, design)
            host_key = R.G.PFX[run["sota"]] + "HOST_SEED"
            if host_key in run["env"]:
                host_seeds.add(run["env"][host_key])
        if block["sota"] in {"address", "tackle", "tackle_alns"}:
            require(len(host_seeds) == 1, f"{block['block_id']}: arms do not share HOST_SEED")
        observed_cells.add((block["sota"], block["map"], block["N"], block["scen"], block["rep"]))
    require(observed_cells == expected_cells(hosts),
            f"cell matrix changed: missing={len(expected_cells(hosts)-observed_cells)} extra={len(observed_cells-expected_cells(hosts))}")
    validate_balance(blocks, arms)

    configured_arms = set(run["arm"] for run in runs)
    forbidden = set(config.get("external_controls", {}).get("do_not_rerun", []))
    require(not configured_arms.intersection(forbidden), "primary control was accidentally rerun")
    print(f"PASS {experiment}: blocks={len(blocks)} runs={len(runs)} arms={dict(sorted(Counter(r['arm'] for r in runs).items()))}")


def validate_path(path: str, p0_by_key: dict[str, dict], p0_sha256: str) -> None:
    validate_config(load_with_md5(path), p0_by_key, p0_sha256)


def self_test(active: dict, frozen: dict, p0_by_key: dict[str, dict], p0_sha256: str) -> None:
    mutations = []
    broken = copy.deepcopy(active)
    run = next(run for block in broken["blocks"] for run in block["runs"] if run["arm"] == "sa_ts")
    del run["env"][R.G.PFX[run["sota"]] + "SA_T0"]
    mutations.append(("missing SA_T0", broken))
    broken = copy.deepcopy(active)
    run = next(run for block in broken["blocks"] for run in block["runs"] if run["arm"] == "ta_ts")
    run["env"][R.G.PFX[run["sota"]] + "RR_DELTA"] = "0"
    mutations.append(("TA carries RR_DELTA", broken))
    broken = copy.deepcopy(active)
    broken["blocks"][0]["runs"][0]["p0_run_id"] = "wrong.producer"
    mutations.append(("wrong P0 producer", broken))
    broken = copy.deepcopy(frozen)
    run = broken["blocks"][0]["runs"][0]
    del run["env"][R.G.PFX[run["sota"]] + "FREEZE_DESTROY"]
    mutations.append(("missing freeze", broken))
    broken = copy.deepcopy(active)
    run = broken["blocks"][0]["runs"][0]
    run["env"][R.G.PFX[run["sota"]] + "SA_SEED"] = "123"
    mutations.append(("ineffective SA_SEED", broken))
    for label, config in mutations:
        try:
            validate_config(config, p0_by_key, p0_sha256)
        except ValidationError:
            continue
        raise AssertionError(f"negative validation did not reject: {label}")
    print(f"PASS negative validation: rejected {len(mutations)} contract mutations")


def main() -> None:
    p0_by_key, p0_sha256 = load_p0_contract()
    paths = sys.argv[1:]
    run_self_test = "--self-test" in paths
    paths = [path for path in paths if path != "--self-test"] or [
        os.path.join(CONFIG_DIR, "revision_followup_active.json"),
        os.path.join(CONFIG_DIR, "revision_followup_frozen.json"),
    ]
    try:
        configs = []
        for path in paths:
            path = os.path.abspath(path)
            config = load_with_md5(path)
            validate_config(config, p0_by_key, p0_sha256)
            configs.append(config)
        if len(configs) == 2:
            ids = [{run["run_id"] for block in config["blocks"] for run in block["runs"]}
                   for config in configs]
            require(not ids[0].intersection(ids[1]), "active/frozen run IDs overlap")
            require(sum(len(group) for group in ids) == 3800, "follow-up grand total is not 3800")
        if run_self_test:
            active = next(config for config in configs if config["experiment"].endswith("_active"))
            frozen = next(config for config in configs if config["experiment"].endswith("_frozen"))
            self_test(active, frozen, p0_by_key, p0_sha256)
    except (OSError, KeyError, ValueError, ValidationError, AssertionError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        raise SystemExit(2)


if __name__ == "__main__":
    main()
