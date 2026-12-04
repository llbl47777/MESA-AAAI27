#!/usr/bin/env python3
"""Final fail-closed validator, including preservation of balanced arm order."""
from __future__ import annotations

import json
import os
import sys

import validate_revision_entry_impl as E
import validate_revision_impl as V

HERE = os.path.dirname(os.path.abspath(__file__))


def validate_frozen_order(path):
    with open(path, encoding="utf-8") as fh:
        cfg = json.load(fh)
    phases = {block.get("phase") for block in cfg.get("blocks", [])}
    if "I0" in phases and "R" in phases:
        E.S.require(cfg.get("phase_order") == ["I0", "R"],
                    "mixed P0/search config must declare phase_order [I0,R]")
    for block in cfg.get("blocks", []):
        if block.get("phase") == "R":
            E.S.require(block.get("shuffle_arms") is False,
                        f"{block.get('block_id')}: shuffle_arms must be explicitly false")
            E.S.require(block.get("requires_phase") == "I0",
                        f"{block.get('block_id')}: search block lacks I0 dependency")


def validate_path(path):
    validate_frozen_order(path)
    E.validate_path(path)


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
