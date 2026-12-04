#!/usr/bin/env python3
"""Validate the split revision configs and their combined preregistered design."""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile

import gen_revision as R
import validate_revision_impl as V

HERE = os.path.dirname(os.path.abspath(__file__))


def require(condition, message):
    if not condition:
        raise V.ValidationError(message)


def load(path):
    V.validate_md5(path)
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def validate_split_main(main_path):
    main_cfg = load(main_path)
    require(main_cfg.get("experiment") == "aaai27_revision_main", "not a revision main config")
    require(main_cfg.get("core_cap") == 56, "revision main must use 56 workers")
    require(main_cfg.get("requires_completed_p0") is True, "main does not require completed P0")
    reference = main_cfg.get("p0_config")
    require(reference, "main config has no p0_config reference")
    p0_path = os.path.join(os.path.dirname(main_path), os.path.basename(reference))
    p0_cfg = load(p0_path)
    require(p0_cfg.get("experiment") == "aaai27_revision_p0", "referenced config is not P0")
    require(p0_cfg.get("core_cap") == 8, "P0 generation must use eight workers")
    require(p0_cfg.get("workdir") == main_cfg.get("workdir"), "P0 and main workdirs differ")
    require(p0_cfg.get("p0_dir") == main_cfg.get("p0_dir") == "p0", "P0 directories differ")
    require(p0_cfg.get("must_complete_before") == os.path.basename(main_path),
            "P0 config does not require ordering before this main config")
    require(all(b.get("phase") == "I0" for b in p0_cfg["blocks"]), "P0 config contains search")
    require(all(b.get("phase") == "R" for b in main_cfg["blocks"]), "main config contains P0")

    # Reuse the exhaustive validator against the exact combined view.  The temporary
    # artifact never enters the experiment package or results directory.
    combined = dict(main_cfg)
    combined.update({
        "experiment": "aaai27_revision", "preregistered_counts": R.EXPECTED,
        "blocks": p0_cfg["blocks"] + main_cfg["blocks"],
    })
    with tempfile.TemporaryDirectory(prefix="mesa_revision_validate_") as td:
        path = os.path.join(td, "revision_combined.json")
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(combined, fh, indent=1)
            fh.write("\n")
        digest = hashlib.md5(open(path, "rb").read()).hexdigest()
        with open(path + ".md5", "w", encoding="ascii", newline="\n") as fh:
            fh.write(f"{digest}  revision_combined.json\n")
        V.validate(path)
    print("PASS split contract: revision_p0.json(8) -> revision_main.json(56), shared workdir/P0")


def validate_path(path):
    cfg = load(path)
    if cfg.get("experiment") == "aaai27_revision_main":
        validate_split_main(path)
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
