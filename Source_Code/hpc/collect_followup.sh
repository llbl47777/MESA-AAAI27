#!/usr/bin/env bash
set -euo pipefail
PKG="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ROOT="${MESA_FOLLOWUP_RUNS_ROOT:-$PKG/followup_runs}"
LOCK="${MESA_GLOBAL_LOCK:-/tmp/mesa_revision_experiments_${USER:-$(id -u)}.lock}"
PY="${PYTHON:-python3}"
RUN_DIR="${1:-}"
if [[ -z "$RUN_DIR" ]]; then
  RUN_DIR="$(find "$ROOT" -mindepth 1 -maxdepth 1 -type d -printf '%T@ %p\n' 2>/dev/null | sort -nr | head -n1 | cut -d' ' -f2-)"
fi
[[ -n "$RUN_DIR" && -d "$RUN_DIR" ]] || { echo "No follow-up run found" >&2; exit 1; }
for f in stages/active.done stages/frozen.done stages/aggregate.done active_completeness.json frozen_completeness.json primary_dependencies.json; do
  [[ -f "$RUN_DIR/$f" ]] || { echo "Refusing incomplete follow-up: missing $f" >&2; exit 2; }
done
command -v flock >/dev/null; command -v sha256sum >/dev/null; command -v tar >/dev/null
exec 9>"$LOCK"; flock -n 9 || { echo "A primary/follow-up launcher is active; collection refused" >&2; exit 3; }

"$PY" - "$RUN_DIR" <<'PY'
import hashlib,json,os,sys
root=sys.argv[1]
for n in ("active_completeness.json","frozen_completeness.json"):
  with open(os.path.join(root,n),encoding="utf-8") as f:r=json.load(f)
  if not r.get("complete"):raise SystemExit(f"{n} is not complete")
with open(os.path.join(root,"primary_dependencies.json"),encoding="utf-8") as f:s=json.load(f)
for p,want in s["files"].items():
  if not os.path.isfile(p):raise SystemExit(f"primary dependency missing: {p}")
  h=hashlib.sha256()
  with open(p,"rb") as f:
    for c in iter(lambda:f.read(1<<20),b""):h.update(c)
  if h.hexdigest().lower()!=want.lower():raise SystemExit(f"primary dependency changed: {p}")
PY

mkdir -p "$RUN_DIR/pack"
STAMP="$(date -u '+%Y%m%dT%H%M%SZ')"; BASE="mesa_followup_$(basename "$RUN_DIR")_$STAMP"
ARCHIVE="$RUN_DIR/pack/$BASE.tar.gz"
tar --exclude='./pack' -czf "$ARCHIVE.tmp" -C "$RUN_DIR" .
tar -tzf "$ARCHIVE.tmp" >/dev/null; mv "$ARCHIVE.tmp" "$ARCHIVE"
sha256sum "$ARCHIVE" >"$ARCHIVE.sha256"
SIZE="$(stat -c '%s' "$ARCHIVE")"
if (( SIZE > 1073741824 )); then
  split -b 1024m -d -a 4 "$ARCHIVE" "$RUN_DIR/pack/$BASE.part_"
  sha256sum "$RUN_DIR/pack/$BASE.part_"* >"$RUN_DIR/pack/$BASE.parts.sha256"
fi
echo "archive=$ARCHIVE"
echo "checksum=$ARCHIVE.sha256"
