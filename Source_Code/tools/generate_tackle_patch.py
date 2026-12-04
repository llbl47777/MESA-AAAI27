#!/usr/bin/env python3
"""Create the distributable MESA patch against a pinned TACKLE checkout."""
from __future__ import annotations

import argparse
import difflib
from pathlib import Path


FILES = ("inc/LNS.h", "src/LNS.cpp", "src/driver.cpp")


def read_lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines(keepends=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--upstream", type=Path, required=True)
    parser.add_argument("--evaluated", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    chunks: list[str] = []
    for relative in FILES:
        before = args.upstream / relative
        after = args.evaluated / relative
        if not before.is_file() or not after.is_file():
            raise SystemExit(f"missing patch input: {relative}")
        chunks.extend(
            difflib.unified_diff(
                read_lines(before),
                read_lines(after),
                fromfile=f"a/{relative}",
                tofile=f"b/{relative}",
                n=3,
            )
        )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("".join(chunks), encoding="utf-8", newline="\n")
    print(f"wrote {args.output} ({args.output.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
