#!/usr/bin/env python3
"""Fail-closed entry point for the split revision battery validators."""
from __future__ import annotations

import os
import sys

import gen_revision as R
import validate_revision_impl as V
import validate_revision_split_impl as S

HERE = os.path.dirname(os.path.abspath(__file__))


def validate_p0_only(path, cfg):
    S.require(cfg.get("core_cap") == 8, "P0 generation must use eight workers")
    blocks = cfg.get("blocks", [])
    S.require(len(blocks) == R.EXPECTED["p0_blocks"], "wrong number of P0 blocks")
    S.require(all(b.get("phase") == "I0" and len(b.get("runs", [])) == 1 for b in blocks),
              "P0 config contains a non-I0 or non-singleton block")
    keys, paths = set(), set()
    for block in blocks:
        run = block["runs"][0]
        S.require(run.get("p0_generate") is True and run.get("maxiter") == "0",
                  f"{run.get('run_id')}: invalid P0 generation contract")
        S.require(run["p0_key"] not in keys, f"duplicate P0 key {run['p0_key']}")
        S.require(run["output_paths"] not in paths, f"duplicate P0 path {run['output_paths']}")
        S.require(".r" not in run["p0_key"], f"P0 key contains search replicate: {run['p0_key']}")
        keys.add(run["p0_key"]); paths.add(run["output_paths"])
    print(f"PASS {os.path.basename(path)}: blocks={len(blocks)} runs={len(blocks)} "
          "(P0 only, core_cap=8)")


def validate_path(path):
    cfg = S.load(path)
    if cfg.get("experiment") == "aaai27_revision_p0":
        validate_p0_only(path, cfg)
    elif cfg.get("experiment") == "aaai27_revision_main":
        S.validate_split_main(path)
    else:
        V.validate(path)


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
