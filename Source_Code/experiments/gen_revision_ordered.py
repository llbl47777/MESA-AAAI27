#!/usr/bin/env python3
"""Final entry point for the split, order-balanced revision configs."""
from __future__ import annotations

import os

from gen_revision_split import *  # re-export the frozen design contract
import gen_revision_split as S


def freeze_block_order(cfg):
    phases = sorted({block["phase"] for block in cfg["blocks"]}, key=lambda p: (p != "I0", p))
    cfg["phase_order"] = phases
    for block in cfg["blocks"]:
        if block["phase"] == "R":
            # runner.py may otherwise apply its own block-level permutation and destroy the
            # Latin-style arm-position balance produced by balanced_arm_order().
            block["shuffle_arms"] = False
            block["requires_phase"] = "I0"
    return cfg


def build_split_configs():
    p0_cfg, main_cfg = S.build_split_configs()
    return freeze_block_order(p0_cfg), freeze_block_order(main_cfg)


def main() -> None:
    outdir = os.path.join(S.I.HERE, "configs")
    p0_cfg, main_cfg = build_split_configs()
    smoke_cfg = freeze_block_order(S.I.build_smoke_config())
    outputs = (
        ("revision_p0.json", p0_cfg),
        ("revision_main.json", main_cfg),
        ("revision_smoke.json", smoke_cfg),
    )
    for name, cfg in outputs:
        path = os.path.join(outdir, name)
        S.I.emit(path, cfg)
        nb, nr, phases = S.I.summarize(cfg)
        print(f"{name}: blocks={nb} runs={nr} phases={phases} core_cap={cfg['core_cap']}")
    print("ORDER: revision_p0.json must finish before revision_main.json starts")


if __name__ == "__main__":
    main()
