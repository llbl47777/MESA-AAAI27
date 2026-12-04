#!/usr/bin/env python3
"""Emit the split revision battery: low-load P0, high-throughput search, and smoke.

The design construction lives in :mod:`gen_revision_impl`.  This entry point separates
the already-deduplicated block union into two configs so initialization runs at eight
workers before any 56-worker search starts.  Both configs deliberately use the same
workdir and P0-relative paths; they must be executed strictly in that order.
"""
from __future__ import annotations

import os

from gen_revision_impl import *  # re-export constants/helpers used by the validator
import gen_revision_impl as I


def _split_counts():
    total = I.EXPECTED
    p0 = {
        "p0_runs": total["p0_runs"], "search_runs_unique": 0,
        "total_runs": total["p0_runs"], "p0_blocks": total["p0_blocks"],
        "search_blocks": 0, "total_blocks": total["p0_blocks"],
        "design_membership_runs": {},
    }
    main = {
        "p0_runs": 0, "search_runs_unique": total["search_runs_unique"],
        "total_runs": total["search_runs_unique"], "p0_blocks": 0,
        "search_blocks": total["search_blocks"], "total_blocks": total["search_blocks"],
        "design_membership_runs": total["design_membership_runs"],
    }
    return p0, main


def build_split_configs():
    builder = I.DesignBuilder()
    builder.add_full_design()
    all_blocks = builder.emit_blocks()
    p0_blocks = [block for block in all_blocks if block["phase"] == "I0"]
    search_blocks = [block for block in all_blocks if block["phase"] == "R"]
    p0_counts, main_counts = _split_counts()

    p0_cfg = I.common_config(
        results_dir="results/revision_p0", workdir="work/revision", core_cap=8,
        t_limit=I.G.T_LIMIT,
    )
    p0_cfg.update({
        "experiment": "aaai27_revision_p0", "stage": "p0",
        "p0_dir": "p0", "must_complete_before": "revision_main.json",
        "preregistered_counts": p0_counts, "preregistered_total": I.EXPECTED,
        "blocks": p0_blocks,
    })

    main_cfg = I.common_config(
        results_dir="results/revision", workdir="work/revision", core_cap=I.CORE_CAP,
        t_limit=I.G.T_LIMIT,
    )
    main_cfg.update({
        "experiment": "aaai27_revision_main", "stage": "search",
        "p0_dir": "p0", "p0_config": "experiments/configs/revision_p0.json",
        "requires_completed_p0": True, "preregistered_counts": main_counts,
        "preregistered_total": I.EXPECTED, "blocks": search_blocks,
    })
    return p0_cfg, main_cfg


def main() -> None:
    outdir = os.path.join(I.HERE, "configs")
    p0_cfg, main_cfg = build_split_configs()
    outputs = (
        ("revision_p0.json", p0_cfg),
        ("revision_main.json", main_cfg),
        ("revision_smoke.json", I.build_smoke_config()),
    )
    for name, cfg in outputs:
        path = os.path.join(outdir, name)
        I.emit(path, cfg)
        nb, nr, phases = I.summarize(cfg)
        print(f"{name}: blocks={nb} runs={nr} phases={phases} core_cap={cfg['core_cap']}")
    print("ORDER: revision_p0.json must finish before revision_main.json starts")


if __name__ == "__main__":
    main()
