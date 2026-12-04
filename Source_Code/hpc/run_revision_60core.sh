#!/usr/bin/env bash
# One-shot 60-core launcher.  Order is deliberately fixed: dry-run -> smoke I0/R -> P0 -> main.
set -euo pipefail

PKG="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${PYTHON:-python3}"
P0_CFG="${MESA_P0_CONFIG:-$PKG/experiments/configs/revision_p0.json}"
MAIN_CFG="${MESA_MAIN_CONFIG:-$PKG/experiments/configs/revision_main.json}"
SMOKE_CFG="${MESA_SMOKE_CONFIG:-$PKG/experiments/configs/revision_smoke.json}"
RUNS_ROOT="${MESA_RUNS_ROOT:-$PKG/hpc_runs}"
LOCK_PATH="${MESA_GLOBAL_LOCK:-/tmp/mesa_revision_experiments_${USER:-$(id -u)}.lock}"
RESERVE_CPUS="${MESA_RESERVE_CPUS:-4}"
MAX_WORKERS="${MESA_MAX_WORKERS:-56}"
MAIN_RETRIES="${MESA_MAX_RETRIES:-1}"
P0_RETRIES="${MESA_P0_RETRIES:-1}"

log() { printf '[%s] %s\n' "$(date '+%F %T')" "$*"; }
die() { log "FATAL: $*" >&2; exit 1; }
need() { command -v "$1" >/dev/null 2>&1 || die "required command not found: $1"; }
need flock; need sha256sum; need tar; need "$PY"

mkdir -p "$RUNS_ROOT"
exec 9>"$LOCK_PATH"
flock -n 9 || die "another launcher/collector owns $LOCK_PATH"
printf 'pid=%s host=%s started=%s package=%s\n' "$$" "$(hostname)" "$(date -Is)" "$PKG" 1>&9

cd "$PKG"
if [[ ! -f "$P0_CFG" || ! -f "$MAIN_CFG" || ! -f "$SMOKE_CFG" ]]; then
  [[ -f experiments/gen_revision.py ]] || die "split configs are missing"
  "$PY" experiments/gen_revision.py
fi
for f in "$P0_CFG" "$MAIN_CFG" "$SMOKE_CFG" experiments/runner.py experiments/retry_failed.py; do
  [[ -f "$f" ]] || die "required artifact missing: $f"
done
[[ -f experiments/validate_revision.py ]] || die "missing experiments/validate_revision.py"
"$PY" experiments/validate_revision.py "$P0_CFG" "$MAIN_CFG" "$SMOKE_CFG"

AVAILABLE="$(nproc 2>/dev/null || getconf _NPROCESSORS_ONLN)"
[[ "$AVAILABLE" =~ ^[0-9]+$ ]] || die "cannot determine CPU affinity"
(( AVAILABLE > RESERVE_CPUS )) || die "$AVAILABLE CPUs do not leave $RESERVE_CPUS reserved"
SEARCH_WORKERS=$((AVAILABLE - RESERVE_CPUS)); (( SEARCH_WORKERS > MAX_WORKERS )) && SEARCH_WORKERS="$MAX_WORKERS"
P0_WORKERS="$SEARCH_WORKERS"; (( P0_WORKERS > 8 )) && P0_WORKERS=8
SMOKE_WORKERS="$P0_WORKERS"
export OMP_NUM_THREADS=1 OMP_DYNAMIC=FALSE MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export NUMEXPR_NUM_THREADS=1 BLIS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1

# The run identity covers configs, harness, scientific sources, build recipe/logs and executables.
HASH_TMP="$(mktemp)"; trap 'rm -f "$HASH_TMP"' EXIT
{
  printf '%s\n' "$P0_CFG" "$MAIN_CFG" "$SMOKE_CFG"
  find experiments setup src -type f ! -path '*/__pycache__/*' ! -name '*.pyc' \
    \( ! -path '*/build/*' ! -path '*/CMakeFiles/*' ! -name 'Makefile' ! -name 'cmake_install.cmake' -o -name 'CMakeCache.txt' -o -name 'CMakeOutput.log' -o -name 'CMakeError.log' -o -name 'build*.log' \) -print
  printf '%s\n' src/lns2/lns src/balance/balance src/address/address src/tackle/tackle
} | while IFS= read -r f; do
  [[ -f "$f" ]] || continue
  case "$f" in src/lns2/lns|src/balance/balance|src/address/address|src/tackle/tackle)
    [[ -x "$f" ]] || die "binary absent/not executable: $f";; esac
  sha256sum "$f" | awk -v p="$f" '{print $1 "  " p}'
done | sort -u -k2 >"$HASH_TMP"
ARTIFACT_FP="$(sha256sum "$HASH_TMP" | awk '{print $1}')"
HOST_TAG="$(hostname | tr -cs 'A-Za-z0-9._-' '_')"
RUN_DIR="$RUNS_ROOT/${HOST_TAG}-${ARTIFACT_FP:0:16}"
mkdir -p "$RUN_DIR/config" "$RUN_DIR/stages" "$RUN_DIR/logs" "$RUN_DIR/shared/work"
cp "$HASH_TMP" "$RUN_DIR/artifacts.sha256"

{
  echo "captured_at=$(date -Is)"; echo "hostname=$(hostname)"; echo "artifact_fingerprint=$ARTIFACT_FP"
  echo "available_cpus=$AVAILABLE"; echo "reserved_cpus=$RESERVE_CPUS"
  echo "p0_workers=$P0_WORKERS"; echo "search_workers=$SEARCH_WORKERS"; echo "uname=$(uname -a)"
  echo "python=$($PY --version 2>&1)"; echo "gcc=$(gcc --version 2>/dev/null | head -n1 || true)"
  echo "cmake=$(cmake --version 2>/dev/null | head -n1 || true)"
  echo '===== lscpu ====='; lscpu 2>&1 || true
  echo '===== affinity/cgroup ====='; grep -E 'Cpus_allowed|Mems_allowed' /proc/self/status 2>/dev/null || true
  for f in /sys/fs/cgroup/cpu.max /sys/fs/cgroup/cpuset.cpus.effective /sys/fs/cgroup/memory.max; do
    [[ -r "$f" ]] && echo "$f=$(<"$f")"
  done
  echo '===== memory/disk/limits ====='; free -h 2>&1 || true; df -h "$PKG" "$RUNS_ROOT" 2>&1 || true; ulimit -a 2>&1 || true
  echo '===== thread environment ====='; env | grep -E '^(OMP|MKL|OPENBLAS|NUMEXPR|BLIS|VECLIB)_' | sort
} >"$RUN_DIR/hardware_manifest.txt.tmp"
mv "$RUN_DIR/hardware_manifest.txt.tmp" "$RUN_DIR/hardware_manifest.txt"

# P0 and main deliberately share workdir and the same absolute p0/ tree.  Main is additionally
# bound to the runtime P0 results/config, so producer records and SHA-256 values are checked.
runtime_config() {
  local src="$1" label="$2" cap="$3" p0_runtime="${4:-}" out
  out="$RUN_DIR/config/$label.json"
  "$PY" - "$src" "$out" "$RUN_DIR" "$label" "$cap" "$p0_runtime" <<'PY'
import json, os, sys
src, out, root, label, cap, p0_runtime = sys.argv[1:]
with open(src, encoding="utf-8") as f: cfg=json.load(f)
cfg["core_cap"]=int(cap); cfg["token_budget"]=999
cfg["results_dir"]=os.path.join(root,label,"results")
cfg["workdir"]=os.path.join(root,"shared","work")
if cfg.get("traj_dir") is not None: cfg["traj_dir"]=os.path.join(root,label,"traj")
if label == "main":
    if not p0_runtime: raise SystemExit("main runtime config requires P0 runtime config")
    cfg["p0_results_dir"]=os.path.join(root,"p0","results")
    cfg["p0_config"]=p0_runtime
path_root=os.path.join(root,"smoke") if label=="smoke" else root
for block in cfg.get("blocks",[]):
    for run in block.get("runs",[]):
        for key in ("input_paths","output_paths"):
            val=run.get(key)
            if val and not os.path.isabs(val): run[key]=os.path.join(path_root,val)
if label in ("p0","main"):
    path_key="output_paths" if label=="p0" else "input_paths"
    expected_root=os.path.realpath(os.path.join(root,"p0"))
    for block in cfg.get("blocks",[]):
        for run in block.get("runs",[]):
            p=run.get(path_key)
            if p and os.path.commonpath([expected_root,os.path.realpath(p)])!=expected_root:
                raise SystemExit(f"{label}: {path_key} escaped shared P0 root: {p}")
if label=="main":
    if not cfg.get("requires_completed_p0"): raise SystemExit("main must require completed P0")
    if cfg["p0_results_dir"]!=os.path.join(root,"p0","results"): raise SystemExit("bad runtime P0 ledger")
    if cfg["p0_config"]!=p0_runtime: raise SystemExit("bad runtime P0 config link")
tmp=out+".tmp"
with open(tmp,"w",encoding="utf-8") as f: json.dump(cfg,f,indent=1,sort_keys=True); f.write("\n")
os.replace(tmp,out)
PY
  sha256sum "$out" >"$out.sha256"; printf '%s\n' "$out"
}

stage_key() { { echo "$ARTIFACT_FP"; sha256sum "$1"; } | sha256sum | awk '{print $1}'; }
done_for() { [[ -f "$RUN_DIR/stages/$1.done" ]] && [[ "$(head -n1 "$RUN_DIR/stages/$1.done")" == "$2" ]]; }
mark_done() { local p="$RUN_DIR/stages/$1.done"; { echo "$2"; date -Is; } >"$p.tmp"; mv "$p.tmp" "$p"; }

validate_results() {
  local cfg="$1" label="$2" out
  out="$RUN_DIR/${label}_completeness.json"
  "$PY" - "$cfg" "$out" "$label" <<'PY'
import collections,hashlib,json,os,sys
cfgp,out,label=sys.argv[1:]
with open(cfgp,encoding="utf-8") as f: cfg=json.load(f)
pairs=[(b,r) for b in cfg["blocks"] for r in b["runs"]]
runs=[r for _,r in pairs]; ids=[r["run_id"] for r in runs]
if len(ids)!=len(set(ids)): raise SystemExit("duplicate run_id")
missing=[]; corrupt=[]; statuses=collections.Counter(); reasons=collections.Counter(); records={}; rd=cfg["results_dir"]
for _,run in pairs:
    rid=run["run_id"]
    p=os.path.join(rd,rid+".json")
    if not os.path.isfile(p): missing.append(rid); continue
    try:
        with open(p,encoding="utf-8") as f: rec=json.load(f)
    except Exception as e: corrupt.append({"run_id":rid,"error":type(e).__name__}); continue
    records[rid]=rec
    st=str(rec.get("status","missing_status")); statuses[st]+=1
    if st!="ok": reasons[str(rec.get("reason","unspecified"))]+=1
smoke_p0_bad=[]
if label=="smoke":
    for block,run in pairs:
        if block.get("phase")!="I0": continue
        rid=run["run_id"]; rec=records.get(rid,{})
        p=rec.get("output_paths") or rec.get("p0_path")
        if rec.get("status")!="ok": smoke_p0_bad.append({"run_id":rid,"reason":"p0_not_ok"}); continue
        if not p or not os.path.isfile(p): smoke_p0_bad.append({"run_id":rid,"reason":"missing_p0"}); continue
        h=hashlib.sha256()
        with open(p,"rb") as f:
            for chunk in iter(lambda:f.read(1<<20),b""): h.update(chunk)
        if rec.get("p0_sha256")!=h.hexdigest(): smoke_p0_bad.append({"run_id":rid,"reason":"sha_mismatch"})
    if not any(b.get("phase")=="I0" for b,_ in pairs): smoke_p0_bad.append({"reason":"no_I0_runs"})
all_ok=(statuses.get("ok",0)==len(ids))
report={"config":cfgp,"results_dir":rd,"expected":len(ids),"present":len(ids)-len(missing),"missing":missing,
        "corrupt":corrupt,"status_counts":dict(statuses),"failure_reasons":dict(reasons),
        "smoke_p0_bad":smoke_p0_bad,"all_ok":all_ok,
        "complete":not missing and not corrupt and (label!="smoke" or (all_ok and not smoke_p0_bad))}
tmp=out+".tmp"
with open(tmp,"w",encoding="utf-8") as f: json.dump(report,f,indent=2)
os.replace(tmp,out); print(json.dumps({k:report[k] for k in ("expected","present","status_counts","complete")},sort_keys=True))
if not report["complete"]: raise SystemExit(3)
PY
}

validate_p0_files() {
  local cfg="$1" out="$RUN_DIR/p0_file_audit.json"
  "$PY" - "$cfg" "$out" <<'PY'
import hashlib,json,os,sys
cfgp,out=sys.argv[1:]
with open(cfgp,encoding="utf-8") as f: cfg=json.load(f)
bad=[]; ok=failed=0; rd=cfg["results_dir"]
for block in cfg["blocks"]:
  for run in block["runs"]:
    rp=os.path.join(rd,run["run_id"]+".json")
    if not os.path.isfile(rp): bad.append({"run_id":run["run_id"],"reason":"missing_result"}); continue
    with open(rp,encoding="utf-8") as f: rec=json.load(f)
    if rec.get("status")!="ok": failed+=1; continue
    p=rec.get("output_paths") or rec.get("p0_path")
    if not p or not os.path.isfile(p): bad.append({"run_id":run["run_id"],"reason":"missing_p0"}); continue
    h=hashlib.sha256()
    with open(p,"rb") as f:
      for chunk in iter(lambda:f.read(1<<20),b""): h.update(chunk)
    if rec.get("p0_sha256")!=h.hexdigest(): bad.append({"run_id":run["run_id"],"reason":"sha_mismatch"})
    else: ok+=1
report={"ok_p0":ok,"valid_initialization_failures":failed,"bad":bad,"pass":not bad}; tmp=out+".tmp"
with open(tmp,"w",encoding="utf-8") as f: json.dump(report,f,indent=2)
os.replace(tmp,out); print(json.dumps(report,sort_keys=True))
if bad: raise SystemExit(4)
PY
}

run_runner() { local cfg="$1"; shift; "$PY" experiments/runner.py --root "$PKG" --config "$cfg" "$@"; }
retry_main() {
  local cfg="$1" i
  for ((i=1;i<=MAIN_RETRIES;i++)); do
    "$PY" experiments/retry_failed.py --root "$PKG" --config "$cfg" --only R --max "$MAIN_RETRIES"
    run_runner "$cfg" --only R
  done
}
retry_p0() {
  local cfg="$1" i
  for ((i=1;i<=P0_RETRIES;i++)); do
    "$PY" experiments/retry_failed.py --root "$PKG" --config "$cfg" --only I0 --max "$P0_RETRIES"
    run_runner "$cfg" --only I0
  done
}

P0_RT="$(runtime_config "$P0_CFG" p0 "$P0_WORKERS")"
MAIN_RT="$(runtime_config "$MAIN_CFG" main "$SEARCH_WORKERS" "$P0_RT")"
SMOKE_RT="$(runtime_config "$SMOKE_CFG" smoke "$SMOKE_WORKERS")"
P0_KEY="$(stage_key "$P0_RT")"; MAIN_KEY="$(stage_key "$MAIN_RT")"; SMOKE_KEY="$(stage_key "$SMOKE_RT")"
log "run directory: $RUN_DIR"; log "CPU plan: available=$AVAILABLE reserve=$RESERVE_CPUS P0=$P0_WORKERS search=$SEARCH_WORKERS"

if ! done_for preflight "$MAIN_KEY"; then
  log "dry preflight: smoke, P0, main"
  run_runner "$SMOKE_RT" --dry; run_runner "$P0_RT" --dry; run_runner "$MAIN_RT" --dry
  mark_done preflight "$MAIN_KEY"
fi
if ! done_for smoke "$SMOKE_KEY"; then
  log "mandatory real smoke: I0 first, then R"
  run_runner "$SMOKE_RT" --only I0
  run_runner "$SMOKE_RT" --only R
  validate_results "$SMOKE_RT" smoke; mark_done smoke "$SMOKE_KEY"
fi
if ! done_for p0 "$P0_KEY"; then
  log "shared P0: at most $P0_WORKERS workers; valid initialization failures are retained and not retried"
  run_runner "$P0_RT" --only I0
  retry_p0 "$P0_RT"
  validate_results "$P0_RT" p0; validate_p0_files "$P0_RT"; mark_done p0 "$P0_KEY"
fi
if ! done_for main "$MAIN_KEY"; then
  log "main search: $SEARCH_WORKERS workers, consuming only hash-checked frozen P0"
  run_runner "$MAIN_RT" --only R
  retry_main "$MAIN_RT"
  validate_results "$MAIN_RT" main; mark_done main "$MAIN_KEY"
fi

if [[ -f analysis/aggregate_revision.py ]] && ! done_for aggregate "$MAIN_KEY"; then
  "$PY" analysis/aggregate_revision.py --main-config "$MAIN_RT" --p0-config "$P0_RT" --main-results "$RUN_DIR/main/results" --p0-results "$RUN_DIR/p0/results" --outdir "$RUN_DIR/analysis"
  mark_done aggregate "$MAIN_KEY"
elif [[ -n "${MESA_AGGREGATE_CMD:-}" ]] && ! done_for aggregate "$MAIN_KEY"; then
  RUN_DIR="$RUN_DIR" P0_CONFIG="$P0_RT" MAIN_CONFIG="$MAIN_RT" bash -lc "$MESA_AGGREGATE_CMD"; mark_done aggregate "$MAIN_KEY"
else
  log "raw validated results are ready; no revision-specific aggregator detected"
fi
log "DONE. status: bash hpc/status_60core.sh '$RUN_DIR'"
log "collect: bash hpc/collect_60core.sh '$RUN_DIR'"
