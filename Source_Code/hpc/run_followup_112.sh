#!/usr/bin/env bash
# Search-only follow-up: sealed primary P0 -> real smoke -> 3,000 active + 800 frozen runs.
set -Eeuo pipefail
umask 027

PKG="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${PYTHON:-python3}"
PRIMARY="${PRIMARY_RUN_DIR:-}"
ACTIVE_SRC="${MESA_FOLLOWUP_ACTIVE_CONFIG:-$PKG/experiments/configs/revision_followup_active.json}"
FROZEN_SRC="${MESA_FOLLOWUP_FROZEN_CONFIG:-$PKG/experiments/configs/revision_followup_frozen.json}"
RUNS_ROOT="${MESA_FOLLOWUP_RUNS_ROOT:-$PKG/followup_runs}"
LOCK_PATH="${MESA_GLOBAL_LOCK:-/tmp/mesa_revision_experiments_${USER:-$(id -u)}.lock}"
WORKERS="${MESA_FOLLOWUP_WORKERS:-112}"
SMOKE_WORKERS="${MESA_FOLLOWUP_SMOKE_WORKERS:-2}"
RETRIES="${MESA_FOLLOWUP_RETRIES:-0}"

log() { printf '[%s] %s\n' "$(date '+%F %T')" "$*"; }
die() { log "FATAL: $*" >&2; exit 1; }
need() { command -v "$1" >/dev/null 2>&1 || die "required command not found: $1"; }
for c in flock sha256sum tar nproc realpath "$PY"; do need "$c"; done
[[ -n "$PRIMARY" ]] || die "set explicit PRIMARY_RUN_DIR=/absolute/path/to/completed-primary-run"
[[ "$PRIMARY" = /* ]] || die "PRIMARY_RUN_DIR must be an absolute path"
PRIMARY="$(realpath -e "$PRIMARY")"
[[ -d "$PRIMARY" ]] || die "PRIMARY_RUN_DIR is not a directory"

mkdir -p "$RUNS_ROOT"
log "waiting for the primary launcher/collector lock: $LOCK_PATH"
exec 9>"$LOCK_PATH"
flock 9
printf 'pid=%s host=%s started=%s package=%s primary=%s\n' \
  "$$" "$(hostname)" "$(date -Is)" "$PKG" "$PRIMARY" 1>&9
log "lock acquired; primary can no longer be active"

cd "$PKG"
if [[ ! -f "$ACTIVE_SRC" || ! -f "$FROZEN_SRC" ]]; then
  [[ -f experiments/gen_revision_followup.py ]] || die "follow-up configs and generator are missing"
  "$PY" experiments/gen_revision_followup.py
fi
for f in "$ACTIVE_SRC" "$ACTIVE_SRC.md5" "$FROZEN_SRC" "$FROZEN_SRC.md5" \
         experiments/gen_revision_followup.py experiments/validate_revision_followup.py \
         experiments/runner.py experiments/retry_failed.py; do
  [[ -f "$f" ]] || die "required follow-up artifact missing: $f"
done
log "validating the frozen follow-up matrix, including negative self-tests"
"$PY" experiments/validate_revision_followup.py "$ACTIVE_SRC" "$FROZEN_SRC" --self-test

# A follow-up may only consume a primary run that is complete and already archived with a
# verified checksum.  The archive is evidence of the pre-follow-up sealed state.
for f in stages/p0.done stages/main.done stages/aggregate.done config/p0.json \
         p0_completeness.json main_completeness.json p0_file_audit.json artifacts.sha256; do
  [[ -f "$PRIMARY/$f" ]] || die "primary is not complete/sealed: missing $PRIMARY/$f"
done
mapfile -t PRIMARY_SEALS < <(find "$PRIMARY/pack" -maxdepth 1 -type f -name '*.tar.gz.sha256' -print 2>/dev/null | sort)
(( ${#PRIMARY_SEALS[@]} > 0 )) || die "primary has no collected .tar.gz.sha256 seal under pack/"
for seal in "${PRIMARY_SEALS[@]}"; do
  (cd "$(dirname "$seal")" && sha256sum -c "$(basename "$seal")") >/dev/null \
    || die "primary archive checksum failed: $seal"
done

AVAILABLE="$(nproc)"
[[ "$AVAILABLE" =~ ^[0-9]+$ && "$WORKERS" =~ ^[0-9]+$ && "$SMOKE_WORKERS" =~ ^[0-9]+$ ]] \
  || die "CPU counts must be positive integers"
(( WORKERS > 0 && SMOKE_WORKERS > 0 && AVAILABLE >= WORKERS )) \
  || die "requested workers=$WORKERS smoke=$SMOKE_WORKERS but nproc=$AVAILABLE"
(( SMOKE_WORKERS > WORKERS )) && SMOKE_WORKERS="$WORKERS"
export OMP_NUM_THREADS=1 OMP_DYNAMIC=FALSE MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export NUMEXPR_NUM_THREADS=1 BLIS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1

# Keep changed follow-up code/configs and the exact sealed primary dependency in the run identity.
HASH_TMP="$(mktemp)"; trap 'rm -f "$HASH_TMP"' EXIT
{
  printf '%s\n' "$ACTIVE_SRC" "$ACTIVE_SRC.md5" "$FROZEN_SRC" "$FROZEN_SRC.md5" \
    experiments/gen_revision_followup.py experiments/validate_revision_followup.py \
    experiments/runner.py experiments/retry_failed.py "$PRIMARY/config/p0.json" \
    "$PRIMARY/artifacts.sha256" "${PRIMARY_SEALS[@]}"
  find setup src analysis -type f ! -path '*/__pycache__/*' ! -name '*.pyc' \
    \( ! -path '*/build/*' ! -path '*/CMakeFiles/*' ! -name 'Makefile' ! -name 'cmake_install.cmake' -o -name 'CMakeCache.txt' -o -name 'CMakeOutput.log' -o -name 'CMakeError.log' -o -name 'build*.log' \) -print
  printf '%s\n' src/lns2/lns src/balance/balance src/address/address src/tackle/tackle
} | while IFS= read -r f; do
  [[ -f "$f" ]] || continue
  case "$f" in src/lns2/lns|src/balance/balance|src/address/address|src/tackle/tackle)
    [[ -x "$f" ]] || die "binary absent/not executable: $f";; esac
  sha256sum "$f" | awk -v p="$f" '{print $1 "  " p}'
done | sort -u -k2 >"$HASH_TMP"
printf 'workers=%s\nsmoke_workers=%s\n' "$WORKERS" "$SMOKE_WORKERS" >>"$HASH_TMP"
ARTIFACT_FP="$(sha256sum "$HASH_TMP" | awk '{print $1}')"
HOST_TAG="$(hostname | tr -cs 'A-Za-z0-9._-' '_')"
RUN_DIR="$RUNS_ROOT/${HOST_TAG}-${ARTIFACT_FP:0:16}"
[[ "$(realpath -m "$RUN_DIR")" != "$PRIMARY"* ]] || die "follow-up root must not be inside PRIMARY_RUN_DIR"
mkdir -p "$RUN_DIR/config" "$RUN_DIR/stages" "$RUN_DIR/logs" "$RUN_DIR/shared/work"
cp "$HASH_TMP" "$RUN_DIR/artifacts.sha256"

{
  echo "captured_at=$(date -Is)"; echo "hostname=$(hostname)"; echo "artifact_fingerprint=$ARTIFACT_FP"
  echo "primary_run_dir=$PRIMARY"; echo "available_cpus=$AVAILABLE"; echo "followup_workers=$WORKERS"
  echo "smoke_workers=$SMOKE_WORKERS"; echo "uname=$(uname -a)"; echo "python=$($PY --version 2>&1)"
  echo '===== lscpu ====='; lscpu 2>&1 || true
  echo '===== affinity/cgroup ====='; grep -E 'Cpus_allowed|Mems_allowed' /proc/self/status 2>/dev/null || true
  echo '===== memory/disk/limits ====='; free -h 2>&1 || true; df -h "$PKG" "$RUNS_ROOT" 2>&1 || true; ulimit -a 2>&1 || true
  echo '===== thread environment ====='; env | grep -E '^(OMP|MKL|OPENBLAS|NUMEXPR|BLIS|VECLIB)_' | sort
} >"$RUN_DIR/hardware_manifest.txt.tmp"
mv "$RUN_DIR/hardware_manifest.txt.tmp" "$RUN_DIR/hardware_manifest.txt"

# Bind a frozen search-only config to the primary runtime P0.  Relative p0/... templates become
# absolute primary paths; no output_paths or initialization phase is permitted.
bind_config() {
  local src="$1" label="$2" out
  out="$RUN_DIR/config/$label.json"
  "$PY" - "$src" "$out" "$RUN_DIR" "$PRIMARY" "$label" "$WORKERS" <<'PY'
import json, os, sys
src,out,root,primary,label,cap=sys.argv[1:]
with open(src,encoding="utf-8") as f: cfg=json.load(f)
blocks=cfg.get("blocks",[]); runs=[r for b in blocks for r in b.get("runs",[])]
expected=(1000,3000,{"strict_ts","sa_ts","ta_ts"}) if label=="active" else (400,800,{"frozen_stock","frozen_tie_ts"})
if len(blocks)!=expected[0] or len(runs)!=expected[1] or {r.get("arm") for r in runs}!=expected[2]:
    raise SystemExit(f"{label}: frozen count/arm contract changed")
if any(b.get("phase")!="R" for b in blocks) or cfg.get("phase_order")!=["R"]:
    raise SystemExit(f"{label}: follow-up must contain only phase R")
if any(r.get("p0_generate") or r.get("output_paths") for r in runs):
    raise SystemExit(f"{label}: initialization/output generation is forbidden")
if not cfg.get("requires_completed_p0") or not cfg.get("p0_runtime_binding_required"):
    raise SystemExit(f"{label}: runtime P0 binding contract missing")
cfg["core_cap"]=int(cap); cfg["token_budget"]=999
cfg["results_dir"]=os.path.join(root,label,"results"); cfg["workdir"]=os.path.join(root,"shared","work")
cfg["p0_results_dir"]=os.path.join(primary,"p0","results")
cfg["p0_config"]=os.path.join(primary,"config","p0.json")
cfg["primary_run_dir"]=primary
p0root=os.path.realpath(os.path.join(primary,"p0"))
for run in runs:
    p=run.get("input_paths")
    if not p: raise SystemExit(f"{run.get('run_id')}: missing input_paths")
    if not os.path.isabs(p): p=os.path.join(primary,p)
    p=os.path.realpath(p); run["input_paths"]=p
    if os.path.commonpath([p0root,p])!=p0root: raise SystemExit(f"{run['run_id']}: P0 path escaped primary")
tmp=out+".tmp"
with open(tmp,"w",encoding="utf-8") as f: json.dump(cfg,f,indent=1,sort_keys=True); f.write("\n")
os.replace(tmp,out)
PY
  sha256sum "$out" >"$out.sha256"; printf '%s\n' "$out"
}

ACTIVE_RT="$(bind_config "$ACTIVE_SRC" active)"
FROZEN_RT="$(bind_config "$FROZEN_SRC" frozen)"

# Join every referenced cell to the primary P0 producer ledger.  Successful producers must have
# the exact identity/path/hash; terminal failed producers are retained for downstream skip records.
SNAPSHOT="$RUN_DIR/primary_dependencies.json"
"$PY" - "$ACTIVE_RT" "$FROZEN_RT" "$PRIMARY" "$SNAPSHOT" "$RUN_DIR/primary_dependency_audit.json" <<'PY'
import hashlib,json,os,sys
active,frozen,primary,out,auditp=sys.argv[1:]
def load(p):
  with open(p,encoding="utf-8") as f:return json.load(f)
def digest(p):
  h=hashlib.sha256()
  with open(p,"rb") as f:
    for c in iter(lambda:f.read(1<<20),b""):h.update(c)
  return h.hexdigest()
for name in ("p0_completeness.json","main_completeness.json","p0_file_audit.json"):
  report=load(os.path.join(primary,name))
  if name=="p0_file_audit.json":
    if not report.get("pass") or report.get("bad"): raise SystemExit("primary P0 file audit did not pass")
  elif not report.get("complete"): raise SystemExit(f"primary {name} is incomplete")
configs=[load(active),load(frozen)]; entries={}; cells={}; failures=[]
for cfg in configs:
  for block in cfg["blocks"]:
    seen=set()
    for run in block["runs"]:
      rid=run.get("p0_run_id"); rp=os.path.join(primary,"p0","results",rid+".json")
      if not os.path.isfile(rp): raise SystemExit(f"missing primary producer record: {rid}")
      rec=load(rp); expected={"run_id":rid,"sota":run["sota"],"map":run["map"],"N":run["N"],"scen":run["scen"],"p0_key":run["p0_key"]}
      bad=[k for k,v in expected.items() if rec.get(k)!=v]
      if bad: raise SystemExit(f"{rid}: producer identity mismatch {bad}")
      p=os.path.realpath(run["input_paths"]); seen.add(p); state={"status":rec.get("status"),"reason":rec.get("reason"),"path":p,"sha256":rec.get("p0_sha256")}
      if rec.get("status")=="ok":
        if not os.path.isfile(p): raise SystemExit(f"{rid}: successful P0 path missing")
        actual=digest(p)
        if not state["sha256"] or actual.lower()!=str(state["sha256"]).lower(): raise SystemExit(f"{rid}: P0 hash mismatch")
        if rec.get("p0_path") and os.path.realpath(rec["p0_path"])!=p: raise SystemExit(f"{rid}: producer path mismatch")
        entries[p]=actual
      else: failures.append({"p0_run_id":rid,"status":rec.get("status"),"reason":rec.get("reason")})
      entries[rp]=digest(rp); cells[rid]=state
    if len(seen)!=1: raise SystemExit(f"{block['block_id']}: paired arms do not share one P0")
p0cfg=os.path.join(primary,"config","p0.json"); entries[p0cfg]=digest(p0cfg)
snap={"primary_run_dir":primary,"files":entries,"cells":cells}
tmp=out+".tmp"
with open(tmp,"w",encoding="utf-8") as f:json.dump(snap,f,indent=2,sort_keys=True)
os.replace(tmp,out)
audit={"unique_cells":len(cells),"successful_p0":sum(v["status"]=="ok" for v in cells.values()),"failed_p0":len(failures),"failures":failures,"pass":True}
with open(auditp+".tmp","w",encoding="utf-8") as f:json.dump(audit,f,indent=2)
os.replace(auditp+".tmp",auditp); print(json.dumps({k:audit[k] for k in ("unique_cells","successful_p0","failed_p0","pass")},sort_keys=True))
PY

verify_primary_snapshot() {
  "$PY" - "$SNAPSHOT" <<'PY'
import hashlib,json,os,sys
with open(sys.argv[1],encoding="utf-8") as f:s=json.load(f)
bad=[]
for p,want in s["files"].items():
  if not os.path.isfile(p):bad.append([p,"missing"]);continue
  h=hashlib.sha256()
  with open(p,"rb") as f:
    for c in iter(lambda:f.read(1<<20),b""):h.update(c)
  if h.hexdigest().lower()!=want.lower():bad.append([p,"sha256_mismatch"])
if bad: print(json.dumps(bad[:20]),file=sys.stderr);raise SystemExit(5)
print(f"primary dependency snapshot OK: {len(s['files'])} immutable files")
PY
}

# Pick one fully available block from each matrix and shorten it to five seconds.  Smoke has new
# IDs/results and therefore cannot make a full run look complete.
SMOKE_RT="$RUN_DIR/config/smoke.json"
"$PY" - "$ACTIVE_RT" "$FROZEN_RT" "$SNAPSHOT" "$SMOKE_RT" "$RUN_DIR" "$SMOKE_WORKERS" <<'PY'
import copy,json,os,sys
a,f,snap_p,out,root,cap=sys.argv[1:]
def load(p):
  with open(p,encoding="utf-8") as f:return json.load(f)
snap=load(snap_p); chosen=[]
for label,path in (("active",a),("frozen",f)):
  cfg=load(path); block=next((b for b in cfg["blocks"] if all(snap["cells"][r["p0_run_id"]]["status"]=="ok" for r in b["runs"])),None)
  if block is None: raise SystemExit(f"no P0-valid {label} block available for smoke")
  block=copy.deepcopy(block); old=block["block_id"]; block["block_id"]="SMOKE."+old
  for run in block["runs"]:
    run["block_id"]=block["block_id"]; run["run_id"]="SMOKE."+run["run_id"]; run["t"]=5; run["timeout"]=120
  chosen.append(block)
base=load(a); base.update({"experiment":"aaai27_revision_followup_smoke","core_cap":int(cap),"token_budget":999,
 "results_dir":os.path.join(root,"smoke","results"),"workdir":os.path.join(root,"shared","work"),"blocks":chosen,
 "phase_order":["R"],"smoke_only":True})
with open(out+".tmp","w",encoding="utf-8") as f:json.dump(base,f,indent=1,sort_keys=True);f.write("\n")
os.replace(out+".tmp",out)
PY
sha256sum "$SMOKE_RT" >"$SMOKE_RT.sha256"

stage_key() { { echo "$ARTIFACT_FP"; sha256sum "$1" "$SNAPSHOT"; } | sha256sum | awk '{print $1}'; }
done_for() { [[ -f "$RUN_DIR/stages/$1.done" ]] && [[ "$(head -n1 "$RUN_DIR/stages/$1.done")" == "$2" ]]; }
mark_done() { local p="$RUN_DIR/stages/$1.done"; { echo "$2"; date -Is; } >"$p.tmp"; mv "$p.tmp" "$p"; }
run_runner() { local cfg="$1"; shift; "$PY" experiments/runner.py --root "$PKG" --config "$cfg" "$@"; }
retry_r() {
  local cfg="$1" i
  for ((i=1;i<=RETRIES;i++)); do
    "$PY" experiments/retry_failed.py --root "$PKG" --config "$cfg" --only R --max "$RETRIES"
    run_runner "$cfg" --only R
  done
}

# Result audit: every runnable cell must be OK.  A primary producer failure may only yield the
# runner's explicit valid_p0_failure terminal records; missing/corrupt/other failures abort.
audit_results() {
  local cfg="$1" label="$2" out
  out="$RUN_DIR/${label}_completeness.json"
  "$PY" - "$cfg" "$SNAPSHOT" "$out" "$label" <<'PY'
import collections,json,os,sys
cfgp,snapp,out,label=sys.argv[1:]
with open(cfgp,encoding="utf-8") as f:cfg=json.load(f)
with open(snapp,encoding="utf-8") as f:snap=json.load(f)
runs=[r for b in cfg["blocks"] for r in b["runs"]]; missing=[];corrupt=[];bad=[];counts=collections.Counter()
for run in runs:
  p=os.path.join(cfg["results_dir"],run["run_id"]+".json")
  if not os.path.isfile(p):missing.append(run["run_id"]);continue
  try:
    with open(p,encoding="utf-8") as f:rec=json.load(f)
  except Exception as e:corrupt.append({"run_id":run["run_id"],"error":type(e).__name__});continue
  identity=(rec.get("run_id")==run["run_id"] and rec.get("block_id")==run["block_id"] and rec.get("p0_sha256")==snap["cells"][run["p0_run_id"]]["sha256"])
  producer=snap["cells"][run["p0_run_id"]]; counts[str(rec.get("status"))]+=1
  if producer["status"]=="ok":
    if rec.get("status")!="ok" or not identity:bad.append({"run_id":run["run_id"],"reason":"runnable_not_ok_or_identity"})
  elif rec.get("status")!="fail" or rec.get("reason")!="valid_p0_failure":
    bad.append({"run_id":run["run_id"],"reason":"producer_failure_not_propagated"})
report={"label":label,"expected":len(runs),"present":len(runs)-len(missing),"missing":missing,"corrupt":corrupt,"bad":bad,"status_counts":dict(counts),"complete":not missing and not corrupt and not bad}
with open(out+".tmp","w",encoding="utf-8") as f:json.dump(report,f,indent=2)
os.replace(out+".tmp",out);print(json.dumps({k:report[k] for k in ("expected","present","status_counts","complete")},sort_keys=True))
if not report["complete"]:raise SystemExit(6)
PY
}

ACTIVE_KEY="$(stage_key "$ACTIVE_RT")"; FROZEN_KEY="$(stage_key "$FROZEN_RT")"; SMOKE_KEY="$(stage_key "$SMOKE_RT")"
log "follow-up run directory: $RUN_DIR"
log "CPU plan: nproc=$AVAILABLE full=$WORKERS smoke=$SMOKE_WORKERS; PRIMARY is read-only"
verify_primary_snapshot

if ! done_for preflight "$ACTIVE_KEY"; then
  log "dry preflight: smoke, active, frozen (R only)"
  run_runner "$SMOKE_RT" --dry --only R; run_runner "$ACTIVE_RT" --dry --only R; run_runner "$FROZEN_RT" --dry --only R
  mark_done preflight "$ACTIVE_KEY"
fi
if ! done_for smoke "$SMOKE_KEY"; then
  log "mandatory real follow-up smoke"
  run_runner "$SMOKE_RT" --only R
fi
audit_results "$SMOKE_RT" smoke
mark_done smoke "$SMOKE_KEY"
verify_primary_snapshot

if ! done_for active "$ACTIVE_KEY"; then
  log "active follow-up: 1,000 paired cells / 3,000 runs"
  run_runner "$ACTIVE_RT" --only R; retry_r "$ACTIVE_RT"
fi
audit_results "$ACTIVE_RT" active
mark_done active "$ACTIVE_KEY"
verify_primary_snapshot

if ! done_for frozen "$FROZEN_KEY"; then
  log "frozen extension: ADDRESS/TACKLE, 400 paired cells / 800 runs"
  run_runner "$FROZEN_RT" --only R; retry_r "$FROZEN_RT"
fi
audit_results "$FROZEN_RT" frozen
mark_done frozen "$FROZEN_KEY"
verify_primary_snapshot

if ! done_for aggregate "$FROZEN_KEY"; then
  if [[ -f analysis/aggregate_followup.py ]]; then
    "$PY" analysis/aggregate_followup.py --active-config "$ACTIVE_RT" --frozen-config "$FROZEN_RT" --outdir "$RUN_DIR/analysis"
  elif [[ -n "${MESA_FOLLOWUP_AGGREGATE_CMD:-}" ]]; then
    RUN_DIR="$RUN_DIR" ACTIVE_CONFIG="$ACTIVE_RT" FROZEN_CONFIG="$FROZEN_RT" bash -lc "$MESA_FOLLOWUP_AGGREGATE_CMD"
  else
    log "no follow-up aggregator installed; validated raw results retained"
  fi
  mark_done aggregate "$FROZEN_KEY"
fi

# Collect while still holding the global lock, so the snapshot cannot race a launcher.
if ! done_for collect "$FROZEN_KEY"; then
  verify_primary_snapshot
  mkdir -p "$RUN_DIR/pack"
  STAMP="$(date -u '+%Y%m%dT%H%M%SZ')"; BASE="mesa_followup_$(basename "$RUN_DIR")_$STAMP"
  ARCHIVE="$RUN_DIR/pack/$BASE.tar.gz"
  tar --exclude='./pack' -czf "$ARCHIVE.tmp" -C "$RUN_DIR" .
  tar -tzf "$ARCHIVE.tmp" >/dev/null; mv "$ARCHIVE.tmp" "$ARCHIVE"
  sha256sum "$ARCHIVE" >"$ARCHIVE.sha256"
  mark_done collect "$FROZEN_KEY"
  log "collection package: $ARCHIVE"
fi
log "DONE: 3,800 follow-up records audited; primary dependency snapshot unchanged"
