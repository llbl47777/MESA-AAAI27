#!/usr/bin/env bash
# Install the offline 33-map / 825-scenario MovingAI subset and frozen generated suite from ../Data/.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TAR="$ROOT/../Data/Benchmarks/movingai_33maps_825scens_20260719.tar.gz"
GEN_TAR="$ROOT/../Data/Bundles/generated_instances.tar.gz"
if [[ ! -f "$TAR" ]]; then
  echo "ERROR: packaged MovingAI archive not found at $TAR" >&2
  exit 1
fi
mkdir -p "$ROOT/data/maps" "$ROOT/data/scen-random" "$ROOT/data/gen_maps"
tar -xzf "$TAR" -C "$ROOT/data"
N_MAPS=$(find "$ROOT/data/maps" -maxdepth 1 -name '*.map' | wc -l | tr -d ' ')
N_SCENS=$(find "$ROOT/data/scen-random" -name '*.scen' | wc -l | tr -d ' ')
if [[ "$N_MAPS" -ne 33 || "$N_SCENS" -ne 825 ]]; then
  echo "ERROR: expected 33 maps and 825 scenarios, found $N_MAPS and $N_SCENS" >&2
  exit 1
fi
if [[ -f "$GEN_TAR" ]]; then
  tar -xzf "$GEN_TAR" --strip-components=1 -C "$ROOT/data/gen_maps"
  echo "OK: installed 33 MovingAI maps, 825 scenarios, and the frozen generated suite into $ROOT/data/"
else
  echo "OK: installed 33 MovingAI maps and 825 scenarios into $ROOT/data/ (generated_instances.tar.gz not found)"
fi
