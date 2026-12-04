#!/usr/bin/env python3
"""Final validator: design, order balance, and one-to-one P0 result provenance."""
from __future__ import annotations

import json
import os
import sys

import gen_revision as R
import validate_revision_impl as V
import validate_revision_ordered as O

HERE = os.path.dirname(os.path.abspath(__file__))


def validate_p0_provenance(path):
    with open(path, encoding="utf-8") as fh:
        cfg = json.load(fh)
    search = [run for block in cfg.get("blocks", []) if block.get("phase") == "R"
              for run in block.get("runs", [])]
    if not search:
        return
    if cfg.get("experiment") == "aaai27_revision_main":
        O.E.S.require(cfg.get("p0_results_dir") == "results/revision_p0",
                      "main config must name the P0 result ledger")
        reference = cfg.get("p0_config")
        p0_path = os.path.join(os.path.dirname(path), os.path.basename(reference))
        with open(p0_path, encoding="utf-8") as fh:
            p0_cfg = json.load(fh)
        expected = {run["p0_key"]: run["run_id"] for block in p0_cfg["blocks"]
                    for run in block["runs"]}
    else:
        expected = {run["p0_key"]: run["run_id"] for block in cfg["blocks"]
                    if block.get("phase") == "I0" for run in block["runs"]}
    O.E.S.require(len(expected) == len(set(expected.values())), "P0 result ids are not one-to-one")
    for run in search:
        O.E.S.require(run.get("p0_run_id") == expected.get(run["p0_key"]),
                      f"{run['run_id']}: p0_run_id does not match its unique P0 generator")


def validate_path(path):
    O.validate_frozen_order(path)
    validate_p0_provenance(path)
    O.E.validate_path(path)


def main():
    paths = sys.argv[1:] or [
        os.path.join(HERE, "configs", "revision_p0.json"),
        os.path.join(HERE, "configs", "revision_main.json"),
        os.path.join(HERE, "configs", "revision_smoke.json"),
    ]
    try:
        for path in paths:
            validate_path(os.path.abspath(path))
    except (OSError, KeyError, ValueError, V.ValidationError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        raise SystemExit(2)


if __name__ == "__main__":
    main()
