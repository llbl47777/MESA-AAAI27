#!/usr/bin/env bash
set -euo pipefail
PKG="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUNS_ROOT="${MESA_RUNS_ROOT:-$PKG/hpc_runs}"
PY="${PYTHON:-python3}"
RUN_DIR="${1:-}"
if [[ -z "$RUN_DIR" ]]; then
  RUN_DIR="$(find "$RUNS_ROOT" -mindepth 1 -maxdepth 1 -type d -printf '%T@ %p\n' 2>/dev/null | sort -nr | head -n1 | cut -d' ' -f2-)"
fi
[[ -n "$RUN_DIR" && -d "$RUN_DIR" ]] || { echo "No HPC run directory found under $RUNS_ROOT" >&2; exit 1; }

echo "run_dir=$RUN_DIR"
grep -E '^(captured_at|hostname|artifact_fingerprint|available_cpus|reserved_cpus|p0_workers|search_workers)=' \
  "$RUN_DIR/hardware_manifest.txt" 2>/dev/null || true
echo
echo "Stages:"
if compgen -G "$RUN_DIR/stages/*.done" >/dev/null; then
  for f in "$RUN_DIR"/stages/*.done; do printf '  %-24s %s\n' "$(basename "$f" .done)" "$(tail -n1 "$f")"; done
else
  echo "  (none)"
fi

echo
echo "Result completeness:"
"$PY" - "$RUN_DIR" <<'PY'
import collections, glob, json, os, sys
root = sys.argv[1]
for cfgp in sorted(glob.glob(os.path.join(root, "config", "*.json"))):
    cfg = json.load(open(cfgp, encoding="utf-8"))
    expected = [r["run_id"] for b in cfg.get("blocks", []) for r in b.get("runs", [])]
    rd = cfg.get("results_dir", "")
    counts, reasons = collections.Counter(), collections.Counter(); missing = corrupt = 0
    for rid in expected:
        p = os.path.join(rd, rid + ".json")
        if not os.path.isfile(p): missing += 1; continue
        try: rec = json.load(open(p, encoding="utf-8"))
        except Exception: corrupt += 1; continue
        counts[str(rec.get("status", "missing_status"))] += 1
        if rec.get("status") != "ok": reasons[str(rec.get("reason", "unspecified"))] += 1
    print(f"  {os.path.basename(cfgp)} expected={len(expected)} present={len(expected)-missing} "
          f"missing={missing} corrupt={corrupt} status={dict(counts)}")
    if reasons: print("    failures:", dict(reasons.most_common(8)))
PY

echo
echo "Recent progress:"
for f in "$RUN_DIR"/shared/work/progress.log; do
  [[ -f "$f" ]] || continue
  echo "--- $f"
  tail -n 8 "$f"
done

