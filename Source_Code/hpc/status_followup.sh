#!/usr/bin/env bash
set -euo pipefail
PKG="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ROOT="${MESA_FOLLOWUP_RUNS_ROOT:-$PKG/followup_runs}"
PY="${PYTHON:-python3}"
RUN_DIR="${1:-}"
if [[ -z "$RUN_DIR" ]]; then
  RUN_DIR="$(find "$ROOT" -mindepth 1 -maxdepth 1 -type d -printf '%T@ %p\n' 2>/dev/null | sort -nr | head -n1 | cut -d' ' -f2-)"
fi
[[ -n "$RUN_DIR" && -d "$RUN_DIR" ]] || { echo "No follow-up run under $ROOT" >&2; exit 1; }
echo "run_dir=$RUN_DIR"
grep -E '^(captured_at|hostname|artifact_fingerprint|primary_run_dir|available_cpus|followup_workers|smoke_workers)=' \
  "$RUN_DIR/hardware_manifest.txt" 2>/dev/null || true
echo; echo 'Stages:'
if compgen -G "$RUN_DIR/stages/*.done" >/dev/null; then
  for f in "$RUN_DIR"/stages/*.done; do printf '  %-15s %s\n' "$(basename "$f" .done)" "$(tail -n1 "$f")"; done
else echo '  (none)'; fi

echo; echo 'Matrices:'
"$PY" - "$RUN_DIR" <<'PY'
import collections,glob,json,os,sys
root=sys.argv[1]
for cp in sorted(glob.glob(os.path.join(root,"config","*.json"))):
  with open(cp,encoding="utf-8") as f:c=json.load(f)
  runs=[r for b in c.get("blocks",[]) for r in b.get("runs",[])]; counts=collections.Counter(); missing=corrupt=0
  for r in runs:
    p=os.path.join(c.get("results_dir",""),r["run_id"]+".json")
    if not os.path.isfile(p):missing+=1;continue
    try:
      with open(p,encoding="utf-8") as f:rec=json.load(f)
    except Exception:corrupt+=1;continue
    counts[str(rec.get("status","missing_status"))]+=1
  print(f"  {os.path.basename(cp)} expected={len(runs)} present={len(runs)-missing} missing={missing} corrupt={corrupt} status={dict(counts)}")
snap=os.path.join(root,"primary_dependencies.json")
if os.path.isfile(snap):
  with open(snap,encoding="utf-8") as f:s=json.load(f)
  changed=[]
  import hashlib
  for p,want in s.get("files",{}).items():
    if not os.path.isfile(p):changed.append(p);continue
    h=hashlib.sha256()
    with open(p,"rb") as f:
      for x in iter(lambda:f.read(1<<20),b""):h.update(x)
    if h.hexdigest().lower()!=want.lower():changed.append(p)
  print(f"  primary_dependency_files={len(s.get('files',{}))} changed={len(changed)}")
PY

echo; echo 'Recent progress:'
[[ -f "$RUN_DIR/shared/work/progress.log" ]] && tail -n 12 "$RUN_DIR/shared/work/progress.log" || echo '  (none)'
echo; echo 'Packages:'
find "$RUN_DIR/pack" -maxdepth 1 -type f \( -name '*.tar.gz' -o -name '*.sha256' \) -printf '  %f\n' 2>/dev/null | sort || true
