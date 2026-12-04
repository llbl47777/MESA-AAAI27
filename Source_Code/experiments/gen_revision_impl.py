#!/usr/bin/env python3
"""Generate the preregistered AAAI revision experiment and smoke configs.

The generator deliberately builds a union of the requested designs before it emits
runs.  A run shared by the all-map, factorial, seed, or scale experiments therefore
appears exactly once, while every planned contrast remains inside one sequential
worker block.  Phase I0 creates one initial solution per (host,map,N,scenario);
phase R consumes that same saved solution for every arm and search replicate.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import zlib
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gen_config_aaai as G


CORE_ARMS = ("stock", "tie_ts", "band5_ts")
FACTORIAL_ARMS = (
    "stock", "complete_strict", "tie_random", "tie_uniform", "tie_ts", "band5_ts"
)
SEED_ARMS = CORE_ARMS
FROZEN_ARMS = ("frozen_stock", "frozen_tie_ts")
SCALE_ARMS = ("tie_ts_k8", "tie_ts", "tie_ts_k32")

COMPONENT_MAPS = (
    "warehouse-20-40-10-2-2",
    "Paris_1_256",
    "den520d",
    "random-32-32-20",
)
COMPONENT_FRACS = (0.6, 1.0)
ADAPTIVE_HOSTS = ("lns2", "balance", "tackle_alns")
SEARCH_REPS = tuple(range(5))
CORE_CAP = 56
INIT_SEED_BASE = 910_000
TS_SEED_XOR = 0x4D455341  # ASCII "MESA", kept below signed 32-bit after masking.
HOST_SEED_XOR = 0x484F5354  # ASCII "HOST"; independent from TS stream.

EXPECTED = {
    "p0_runs": 4625,
    "search_runs_unique": 20875,
    "total_runs": 25500,
    "p0_blocks": 4625,
    "search_blocks": 6025,
    "total_blocks": 10650,
    "design_membership_runs": {
        "core": 12375,
        "factorial": 6000,
        "seed": 3000,
        "frozen": 1200,
        "scale": 600,
    },
}


def search_seed(scen: int, rep: int) -> int:
    return G.SEED_BASE + scen + 1000 * rep


def ts_seed(seed: int) -> int:
    value = (TS_SEED_XOR ^ int(seed)) & 0x7FFFFFFF
    return value or 1


def host_seed(seed: int) -> int:
    value = (HOST_SEED_XOR ^ int(seed)) & 0x7FFFFFFF
    return value or 1


def p0_key(sota: str, mp: str, n_agents: int, scen: int) -> str:
    return f"{sota}|{mp}|N{n_agents}|s{scen}"


def p0_path(sota: str, mp: str, n_agents: int, scen: int) -> str:
    return f"p0/{sota}/{mp}.N{n_agents}.s{scen}.paths"


def arm_env(sota: str, arm: str, seed: int) -> dict[str, str]:
    """Return a fully explicit environment for one revision arm."""
    p = G.PFX[sota]
    env: dict[str, str] = {p + "STRICT_CUTOFF": "1"}
    if arm in {"complete_strict"}:
        env.update({p + "ACCEPT": "rr", p + "RR_DELTA": "-1"})
    elif arm in {"tie_random"}:
        env.update({p + "ACCEPT": "rr", p + "RR_DELTA": "0"})
    elif arm in {"tie_uniform"}:
        env.update({
            p + "ACCEPT": "rr", p + "RR_DELTA": "0", p + "REPAIR": "20",
            p + "RB_ARMS": "0,2,3,4", p + "RB_EPS": "1.0",
            p + "TS_SEED": str(ts_seed(seed)),
        })
    elif arm in {"tie_ts", "frozen_tie_ts", "tie_ts_k8", "tie_ts_k32"}:
        scale = "8" if arm == "tie_ts_k8" else "32" if arm == "tie_ts_k32" else "16"
        env.update({
            p + "ACCEPT": "rr", p + "RR_DELTA": "0", p + "REPAIR": "v5",
            p + "TS_SCALE": scale, p + "TS_SEED": str(ts_seed(seed)),
        })
    elif arm == "band5_ts":
        env.update({
            p + "ACCEPT": "rr", p + "RR_DELTA": "5", p + "REPAIR": "v5",
            p + "TS_SCALE": "16", p + "TS_SEED": str(ts_seed(seed)),
        })
    elif arm not in {"stock", "frozen_stock"}:
        raise ValueError(f"unknown revision arm: {arm}")
    if arm.startswith("frozen_"):
        env[p + "FREEZE_DESTROY"] = "1"
    if sota == "lns2":
        env["L2_MKSPAN"] = "1"
    if sota in {"address", "tackle", "tackle_alns"}:
        env[p + "HOST_SEED"] = str(host_seed(seed))
    return env


def balanced_arm_order(arms, *, sota: str, mp: str, n_agents: int, scen: int, rep: int, mode: str):
    """Cyclic/reversed order; positions differ by at most one over 25 scenarios."""
    arms = list(arms)
    if len(arms) < 2:
        return arms
    token = f"{mode}|{sota}|{mp}|{n_agents}|{rep}".encode("utf-8")
    base = zlib.crc32(token) % len(arms)
    offset = (base + scen - 1) % len(arms)
    ordered = arms[offset:] + arms[:offset]
    if ((scen - 1) // len(arms)) % 2:
        ordered.reverse()
    return ordered


class DesignBuilder:
    def __init__(self):
        # Search block key -> arm -> set(design memberships).
        self.search = defaultdict(lambda: defaultdict(set))

    def add(self, design: str, sota: str, mp: str, n_agents: int, scen: int, rep: int,
            mode: str, arms) -> None:
        key = (sota, mp, int(n_agents), int(scen), int(rep), mode)
        for arm in arms:
            self.search[key][arm].add(design)

    def add_full_design(self) -> None:
        # Core: all 33 official maps at N*, five hosts, 25 scenarios, rep 0.
        for mp, n_agents in sorted(G.NSTAR.items()):
            for sota in G.SOTAS:
                for scen in G.SCENS_OFFICIAL:
                    self.add("core", sota, mp, n_agents, scen, 0, "active", CORE_ARMS)

        # Six-arm component factorial at two densities.
        for mp in COMPONENT_MAPS:
            for frac in COMPONENT_FRACS:
                n_agents = G.frac_n(G.NSTAR[mp], frac)
                for sota in G.SOTAS:
                    for scen in G.SCENS_OFFICIAL:
                        self.add("factorial", sota, mp, n_agents, scen, 0, "active", FACTORIAL_ARMS)

        # Five search seeds on TACKLE; rep 0 is shared with the factorial.
        for mp in COMPONENT_MAPS:
            for frac in COMPONENT_FRACS:
                n_agents = G.frac_n(G.NSTAR[mp], frac)
                for rep in SEARCH_REPS:
                    for scen in G.SCENS_OFFICIAL:
                        self.add("seed", "tackle", mp, n_agents, scen, rep, "active", SEED_ARMS)

        # Frozen destroy learner on the three genuinely adaptive hosts.
        for mp in COMPONENT_MAPS:
            for frac in COMPONENT_FRACS:
                n_agents = G.frac_n(G.NSTAR[mp], frac)
                for sota in ADAPTIVE_HOSTS:
                    for scen in G.SCENS_OFFICIAL:
                        self.add("frozen", sota, mp, n_agents, scen, 0, "frozen", FROZEN_ARMS)

        # Reward-scale diagnostic on TACKLE.  kappa=16 is the ordinary tie_ts arm.
        for mp in COMPONENT_MAPS:
            for frac in COMPONENT_FRACS:
                n_agents = G.frac_n(G.NSTAR[mp], frac)
                for scen in G.SCENS_OFFICIAL:
                    self.add("scale", "tackle", mp, n_agents, scen, 0, "active", SCALE_ARMS)

    def emit_blocks(self):
        p0_specs = {}
        search_blocks = []
        for (sota, mp, n_agents, scen, rep, mode), arm_memberships in sorted(self.search.items()):
            pk = p0_key(sota, mp, n_agents, scen)
            pp = p0_path(sota, mp, n_agents, scen)
            p0_specs[pk] = (sota, mp, n_agents, scen, pp)
            canonical = sorted(arm_memberships)
            ordered = balanced_arm_order(
                canonical, sota=sota, mp=mp, n_agents=n_agents, scen=scen, rep=rep, mode=mode
            )
            bid = f"R.{mode}.{sota}.{mp}.N{n_agents}.s{scen}.r{rep}"
            runs = []
            for arm in ordered:
                seed = search_seed(scen, rep)
                runs.append({
                    "run_id": f"{bid}.{arm}", "block_id": bid, "sota": sota, "map": mp,
                    "N": n_agents, "scen": scen, "rep": rep, "arm": arm, "seed": seed,
                    "source": "official", "env": arm_env(sota, arm, seed),
                    "p0_key": pk, "input_paths": pp, "requires_p0": True,
                    "designs": sorted(arm_memberships[arm]), "mode": mode,
                })
            search_blocks.append({
                "block_id": bid, "phase": "R", "designs": sorted({d for ds in arm_memberships.values() for d in ds}),
                "mode": mode, "map": mp, "N": n_agents, "scen": scen, "rep": rep,
                "sota": sota, "level": G.LEVEL[mp], "machine": "revision", "p0_key": pk,
                "runs": runs,
            })

        p0_blocks = []
        for pk, (sota, mp, n_agents, scen, pp) in sorted(p0_specs.items()):
            bid = f"I0.{sota}.{mp}.N{n_agents}.s{scen}"
            run = {
                "run_id": bid + ".p0_init", "block_id": bid, "sota": sota, "map": mp,
                "N": n_agents, "scen": scen, "rep": 0, "arm": "p0_init",
                "seed": INIT_SEED_BASE + scen, "source": "official", "env": {},
                "p0_key": pk, "p0_generate": True, "output_paths": pp, "maxiter": "0",
                "t": G.T_LIMIT,
            }
            p0_blocks.append({
                "block_id": bid, "phase": "I0", "designs": ["initialization"], "mode": "p0",
                "map": mp, "N": n_agents, "scen": scen, "rep": 0, "sota": sota,
                "level": G.LEVEL[mp], "machine": "revision", "p0_key": pk, "runs": [run],
            })
        return p0_blocks + search_blocks


def common_config(*, results_dir: str, workdir: str, core_cap: int, t_limit: int):
    return {
        "machine": "revision", "core_cap": core_cap, "token_budget": 999,
        "results_dir": results_dir, "workdir": workdir, "t_limit": t_limit,
        "maxiter": G.MAXITER, "tokens": G.TOKENS, "cli": G.CLI, "bin": G.BIN_REL,
        "mapdir": "data/maps", "scendir": "data/scen-random", "run_timeout": G.RUN_TIMEOUT,
        "heartbeat_s": 60, "keep_csv_cells": [], "traj_dir": results_dir + "_traj",
        "capture_stdout": True, "p0_failure_policy": "skip_downstream_block",
    }


def build_main_config():
    builder = DesignBuilder()
    builder.add_full_design()
    blocks = builder.emit_blocks()
    cfg = common_config(
        results_dir="results/revision", workdir="work/revision", core_cap=CORE_CAP, t_limit=G.T_LIMIT
    )
    cfg.update({
        "experiment": "aaai27_revision", "preregistered_counts": EXPECTED,
        "blocks": blocks,
    })
    return cfg


def build_smoke_config():
    mp, n_agents, scen = "random-32-32-20", 150, 1
    builder = DesignBuilder()
    smoke_active = FACTORIAL_ARMS + ("tie_ts_k8", "tie_ts_k32")
    for sota in G.SOTAS:
        builder.add("smoke", sota, mp, n_agents, scen, 0, "active", smoke_active)
    for sota in ADAPTIVE_HOSTS:
        builder.add("smoke_frozen", sota, mp, n_agents, scen, 0, "frozen", FROZEN_ARMS)
    blocks = builder.emit_blocks()
    # Keep the initial-solution gate realistic; search runs themselves are five seconds.
    for block in blocks:
        if block["phase"] == "I0":
            block["runs"][0]["t"] = 30
        else:
            for run in block["runs"]:
                run["t"] = 5
                run["timeout"] = 120
    expected = {
        "p0_runs": 5, "search_runs_unique": 46, "total_runs": 51,
        "p0_blocks": 5, "search_blocks": 8, "total_blocks": 13,
        "design_membership_runs": {"smoke": 40, "smoke_frozen": 6},
    }
    cfg = common_config(
        results_dir="results/revision_smoke", workdir="work/revision_smoke", core_cap=8, t_limit=5
    )
    cfg.update({
        "experiment": "aaai27_revision_smoke", "preregistered_counts": expected,
        "run_timeout": 120, "heartbeat_s": 15, "blocks": blocks,
    })
    return cfg


def emit(path: str, cfg) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(cfg, fh, indent=1, sort_keys=False)
        fh.write("\n")
    with open(path, "rb") as fh:
        digest = hashlib.md5(fh.read()).hexdigest()
    with open(path + ".md5", "w", encoding="ascii", newline="\n") as fh:
        fh.write(f"{digest}  {os.path.basename(path)}\n")


def summarize(cfg):
    blocks = cfg["blocks"]
    runs = [r for b in blocks for r in b["runs"]]
    by_phase = defaultdict(int)
    for b in blocks:
        by_phase[b["phase"]] += len(b["runs"])
    return len(blocks), len(runs), dict(sorted(by_phase.items()))


def main() -> None:
    outdir = os.path.join(HERE, "configs")
    outputs = (
        ("revision.json", build_main_config()),
        ("revision_smoke.json", build_smoke_config()),
    )
    for name, cfg in outputs:
        path = os.path.join(outdir, name)
        emit(path, cfg)
        nb, nr, phases = summarize(cfg)
        print(f"{name}: blocks={nb} runs={nr} phases={phases} core_cap={cfg['core_cap']}")


if __name__ == "__main__":
    main()
