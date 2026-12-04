#!/usr/bin/env python3
"""Generate the frozen, search-only second revision battery.

This amendment is intentionally separate from revision_main.json.  It reuses
that battery's P0 producers and controls, and emits only genuinely new runs:

* active: strict_ts, sa_ts, ta_ts on 1,000 component cells (3,000 runs);
* frozen: frozen_stock, frozen_tie_ts for ADDRESS/TACKLE (800 runs).

No primary config is read for outcomes and no primary config is rewritten.
"""
from __future__ import annotations

import hashlib
import json
import os
from collections import Counter

import gen_revision as R


HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_DIR = os.path.join(HERE, "configs")
P0_CONFIG = os.path.join(CONFIG_DIR, "revision_p0.json")
AMENDMENT = "REVISION_FOLLOWUP_AMENDMENT.md"

ACTIVE_HOSTS = tuple(R.G.SOTAS)
FROZEN_EXTENSION_HOSTS = ("address", "tackle")
ACTIVE_ARMS = ("strict_ts", "sa_ts", "ta_ts")
FROZEN_ARMS = ("frozen_stock", "frozen_tie_ts")
ACTIVE_CELLS = len(ACTIVE_HOSTS) * len(R.COMPONENT_MAPS) * len(R.COMPONENT_FRACS) * len(R.G.SCENS_OFFICIAL)
FROZEN_CELLS = len(FROZEN_EXTENSION_HOSTS) * len(R.COMPONENT_MAPS) * len(R.COMPONENT_FRACS) * len(R.G.SCENS_OFFICIAL)

EXPECTED_ACTIVE = {
    "p0_runs": 0, "search_runs_unique": 3000, "total_runs": 3000,
    "p0_blocks": 0, "search_blocks": 1000, "total_blocks": 1000,
    "design_membership_runs": {"followup_active": 3000},
    "arm_runs": {arm: 1000 for arm in ACTIVE_ARMS},
}
EXPECTED_FROZEN = {
    "p0_runs": 0, "search_runs_unique": 800, "total_runs": 800,
    "p0_blocks": 0, "search_blocks": 400, "total_blocks": 400,
    "design_membership_runs": {"followup_frozen": 800},
    "arm_runs": {arm: 400 for arm in FROZEN_ARMS},
}


def file_sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def followup_env(sota: str, arm: str, seed: int) -> dict[str, str]:
    """Build a new arm by changing only acceptance on the tie_ts base."""
    if arm not in ACTIVE_ARMS:
        raise ValueError(f"unknown follow-up active arm: {arm}")
    env = dict(R.arm_env(sota, "tie_ts", seed))
    prefix = R.G.PFX[sota]
    if arm == "strict_ts":
        env[prefix + "ACCEPT"] = "rr"
        env[prefix + "RR_DELTA"] = "-1"
    elif arm == "sa_ts":
        env[prefix + "ACCEPT"] = "sa"
        env.pop(prefix + "RR_DELTA", None)
        env[prefix + "SA_T0"] = "20"
    elif arm == "ta_ts":
        env[prefix + "ACCEPT"] = "ta"
        env.pop(prefix + "RR_DELTA", None)
        env[prefix + "TA_TAU0"] = "20"
    return env


def p0_run_id(sota: str, map_name: str, n_agents: int, scenario: int) -> str:
    return f"I0.{sota}.{map_name}.N{n_agents}.s{scenario}.p0_init"


def new_run(
    block_id: str, design: str, mode: str, sota: str, map_name: str,
    n_agents: int, scenario: int, arm: str,
) -> dict:
    seed = R.search_seed(scenario, 0)
    env = (followup_env(sota, arm, seed) if design == "followup_active"
           else R.arm_env(sota, arm, seed))
    return {
        "run_id": f"{block_id}.{arm}", "block_id": block_id,
        "sota": sota, "map": map_name, "N": n_agents, "scen": scenario,
        "rep": 0, "arm": arm, "seed": seed, "source": "official", "env": env,
        "p0_key": R.p0_key(sota, map_name, n_agents, scenario),
        "p0_run_id": p0_run_id(sota, map_name, n_agents, scenario),
        "input_paths": R.p0_path(sota, map_name, n_agents, scenario),
        "requires_p0": True, "designs": [design], "mode": mode,
    }


def build_blocks(design: str) -> list[dict]:
    if design == "followup_active":
        hosts, arms, mode, tag = ACTIVE_HOSTS, ACTIVE_ARMS, "active", "R2A"
    elif design == "followup_frozen":
        hosts, arms, mode, tag = FROZEN_EXTENSION_HOSTS, FROZEN_ARMS, "frozen", "R2F"
    else:
        raise ValueError(design)
    blocks = []
    for map_name in R.COMPONENT_MAPS:
        for fraction in R.COMPONENT_FRACS:
            n_agents = R.G.frac_n(R.G.NSTAR[map_name], fraction)
            for sota in hosts:
                for scenario in R.G.SCENS_OFFICIAL:
                    ordered = R.balanced_arm_order(
                        arms, sota=sota, mp=map_name, n_agents=n_agents,
                        scen=scenario, rep=0, mode=design,
                    )
                    block_id = f"{tag}.{mode}.{sota}.{map_name}.N{n_agents}.s{scenario}.r0"
                    runs = [new_run(block_id, design, mode, sota, map_name, n_agents, scenario, arm)
                            for arm in ordered]
                    blocks.append({
                        "block_id": block_id, "phase": "R", "designs": [design],
                        "mode": mode, "map": map_name, "N": n_agents, "scen": scenario,
                        "rep": 0, "sota": sota, "level": R.G.LEVEL[map_name],
                        "machine": "revision_followup", "p0_key": runs[0]["p0_key"],
                        "requires_phase": "I0", "shuffle_arms": False, "runs": runs,
                    })
    return blocks


def common_followup(
    name: str, expected: dict, blocks: list[dict], source_p0_config_sha256: str
) -> dict:
    config = R.common_config(
        results_dir=f"results/{name}", workdir="work/revision", core_cap=R.CORE_CAP,
        t_limit=R.G.T_LIMIT,
    )
    config.update({
        "experiment": name, "stage": "followup_search", "phase_order": ["R"],
        "frozen_before_primary_results": True, "amendment": AMENDMENT,
        "p0_dir": "p0", "p0_config": "experiments/configs/revision_p0.json",
        "p0_results_dir": "results/revision_p0", "p0_runtime_binding_required": True,
        "requires_completed_p0": True,
        "source_p0_config_sha256": source_p0_config_sha256,
        "external_controls_config": "experiments/configs/revision_main.json",
        "preregistered_counts": expected, "blocks": blocks,
    })
    return config


def build_configs(source_p0_config_sha256: str | None = None) -> tuple[dict, dict]:
    # Production generation binds the follow-up to the actual P0 config.  Tests
    # may inject a sentinel digest because they validate the design matrix
    # before any generated configuration files exist.
    if source_p0_config_sha256 is None:
        source_p0_config_sha256 = file_sha256(P0_CONFIG)
    active = common_followup(
        "aaai27_revision_followup_active", EXPECTED_ACTIVE,
        build_blocks("followup_active"), source_p0_config_sha256,
    )
    active["external_controls"] = {
        "2x2_interaction": ["complete_strict", "tie_random", "strict_ts", "tie_ts"],
        "acceptance_baselines": ["stock", "tie_ts"],
        "do_not_rerun": ["stock", "complete_strict", "tie_random", "tie_ts"],
    }
    frozen = common_followup(
        "aaai27_revision_followup_frozen", EXPECTED_FROZEN,
        build_blocks("followup_frozen"), source_p0_config_sha256,
    )
    frozen["external_controls"] = {
        "active_effect": ["stock", "tie_ts"],
        "do_not_rerun": ["stock", "tie_ts"],
    }
    return active, frozen


def emit(path: str, config: dict) -> None:
    R.emit(path, config)


def main() -> None:
    os.makedirs(CONFIG_DIR, exist_ok=True)
    active, frozen = build_configs()
    outputs = (
        ("revision_followup_active.json", active),
        ("revision_followup_frozen.json", frozen),
    )
    for filename, config in outputs:
        path = os.path.join(CONFIG_DIR, filename)
        emit(path, config)
        blocks = config["blocks"]
        runs = [run for block in blocks for run in block["runs"]]
        counts = Counter(run["arm"] for run in runs)
        print(f"{filename}: blocks={len(blocks)} runs={len(runs)} arms={dict(sorted(counts.items()))}")
    print("FROZEN FOLLOW-UP: active=3000 frozen=800 total=3800; primary controls/P0 are reused")


if __name__ == "__main__":
    main()
