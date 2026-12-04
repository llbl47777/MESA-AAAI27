#!/usr/bin/env python3
"""Generate final split revision configs with verifiable P0 provenance."""
from __future__ import annotations

import os

from gen_revision_ordered import *  # re-export frozen design constants/helpers
import gen_revision_ordered as O


def p0_run_id(run):
    return f"I0.{run['sota']}.{run['map']}.N{run['N']}.s{run['scen']}.p0_init"


def add_p0_provenance(cfg):
    if cfg.get("experiment") == "aaai27_revision_main":
        cfg["p0_results_dir"] = "results/revision_p0"
    for block in cfg["blocks"]:
        if block["phase"] == "R":
            for run in block["runs"]:
                run["p0_run_id"] = p0_run_id(run)
    return cfg


def build_split_configs():
    p0_cfg, main_cfg = O.build_split_configs()
    return add_p0_provenance(p0_cfg), add_p0_provenance(main_cfg)


def main() -> None:
    outdir = os.path.join(O.S.I.HERE, "configs")
    p0_cfg, main_cfg = build_split_configs()
    smoke_cfg = add_p0_provenance(O.freeze_block_order(O.S.I.build_smoke_config()))
    outputs = (
        ("revision_p0.json", p0_cfg),
        ("revision_main.json", main_cfg),
        ("revision_smoke.json", smoke_cfg),
    )
    for name, cfg in outputs:
        path = os.path.join(outdir, name)
        O.S.I.emit(path, cfg)
        nb, nr, phases = O.S.I.summarize(cfg)
        print(f"{name}: blocks={nb} runs={nr} phases={phases} core_cap={cfg['core_cap']}")
    print("ORDER: revision_p0.json must finish before revision_main.json starts")


if __name__ == "__main__":
    main()
