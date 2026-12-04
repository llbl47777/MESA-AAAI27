#!/usr/bin/env bash
# Fetch the pinned TACKLE source and apply the evaluated MESA patch.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEST="$ROOT/src/tackle"
UPSTREAM="https://github.com/thomyphan/counterfactual-mapf-lns.git"
COMMIT="02f091a3d3d4124c81bed2e0c173bba38fa43bf4"
PATCH_FILE="$ROOT/patches/tackle-mesa.patch"

if [[ -e "$DEST" ]]; then
  if [[ -f "$DEST/.mesa-pinned-commit" ]] && \
     [[ "$(cat "$DEST/.mesa-pinned-commit")" == "$COMMIT" ]]; then
    echo "[tackle] pinned source already prepared"
    exit 0
  fi
  echo "[tackle] REFUSED: $DEST exists but is not the prepared pinned checkout" >&2
  echo "Remove or move that directory, then rerun this script." >&2
  exit 1
fi

command -v git >/dev/null || { echo "[tackle] git is required" >&2; exit 1; }
[[ -f "$PATCH_FILE" ]] || { echo "[tackle] missing $PATCH_FILE" >&2; exit 1; }

TMP="$(mktemp -d "${TMPDIR:-/tmp}/mesa-tackle.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT
git clone --filter=blob:none --no-checkout "$UPSTREAM" "$TMP/repo"
git -C "$TMP/repo" checkout --detach "$COMMIT"
git -C "$TMP/repo" apply --check "$PATCH_FILE"
git -C "$TMP/repo" apply "$PATCH_FILE"
rm -rf "$TMP/repo/.git"
printf '%s\n' "$COMMIT" > "$TMP/repo/.mesa-pinned-commit"
mv "$TMP/repo" "$DEST"
echo "[tackle] prepared $DEST from $COMMIT"
