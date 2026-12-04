#!/usr/bin/env bash
set -euo pipefail
PKG="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUNS_ROOT="${MESA_RUNS_ROOT:-$PKG/hpc_runs}"
LOCK_PATH="${MESA_GLOBAL_LOCK:-/tmp/mesa_revision_experiments_${USER:-$(id -u)}.lock}"
PART_SIZE="${MESA_PART_SIZE:-1024m}"
RUN_DIR="${1:-}"
if [[ -z "$RUN_DIR" ]]; then
  RUN_DIR="$(find "$RUNS_ROOT" -mindepth 1 -maxdepth 1 -type d -printf '%T@ %p\n' 2>/dev/null | sort -nr | head -n1 | cut -d' ' -f2-)"
fi
[[ -n "$RUN_DIR" && -d "$RUN_DIR" ]] || { echo "No HPC run directory found" >&2; exit 1; }
command -v flock >/dev/null 2>&1 || { echo "flock is required" >&2; exit 1; }
command -v sha256sum >/dev/null 2>&1 || { echo "sha256sum is required" >&2; exit 1; }

# Refuse to snapshot files while the launcher is mutating them.
exec 9>"$LOCK_PATH"
flock -n 9 || { echo "The battery is still active; collect after it releases $LOCK_PATH" >&2; exit 2; }

PACK="$RUN_DIR/pack"
mkdir -p "$PACK"
STAMP="$(date -u '+%Y%m%dT%H%M%SZ')"
BASE="mesa_revision_$(basename "$RUN_DIR")_$STAMP"
ARCHIVE="$PACK/$BASE.tar.gz"
TMP="$ARCHIVE.tmp"

tar --exclude='./pack' -czf "$TMP" -C "$RUN_DIR" .
tar -tzf "$TMP" >/dev/null
mv "$TMP" "$ARCHIVE"
sha256sum "$ARCHIVE" >"$ARCHIVE.sha256"

rm -f "$PACK/$BASE.part_"*
size="$(stat -c '%s' "$ARCHIVE")"
if (( size > 1073741824 )); then
  split -b "$PART_SIZE" -d -a 4 "$ARCHIVE" "$PACK/$BASE.part_"
  sha256sum "$PACK/$BASE.part_"* >"$PACK/$BASE.parts.sha256"
fi

{
  echo "archive=$ARCHIVE"
  echo "bytes=$size"
  echo "created_at=$(date -Is)"
  echo "verify_remote: sha256sum -c '$ARCHIVE.sha256'"
  echo "verify_local:  sha256sum -c '$(basename "$ARCHIVE").sha256'"
  if compgen -G "$PACK/$BASE.part_*" >/dev/null; then
    echo "parts_manifest=$PACK/$BASE.parts.sha256"
    echo "reassemble: cat '$BASE.part_'* > '$BASE.tar.gz'"
  fi
} >"$PACK/$BASE.download.txt"

echo "Collection package ready: $ARCHIVE"
echo "Checksum: $ARCHIVE.sha256"
[[ -f "$PACK/$BASE.parts.sha256" ]] && echo "Split-part checksums: $PACK/$BASE.parts.sha256"
echo "Download the archive + .sha256 (or all part_* + parts.sha256 + .download.txt)."

