# C++ Solver Build & Fresh Benchmark Rerun Guide

Follow this guide only if you want to recompile the four C++ MAPF-LNS host solvers (`MAPF-LNS2`, `BALANCE`, `ADDRESS`, and `TACKLE`) and execute fresh solver runs from scratch.

## 1. Prerequisites

- **Linux (recommended, tested on Ubuntu 22.04 / 24.04):**
  ```bash
  sudo apt-get update
  sudo apt-get install -y build-essential cmake git libboost-program-options-dev libboost-filesystem-dev libboost-system-dev libeigen3-dev
  ```
- **macOS (Homebrew):**
  ```bash
  brew install cmake boost eigen
  ```
  > **Note on modern CMake / Boost:** The vendored host `CMakeLists.txt` files are preserved verbatim to match the evaluated artifacts and call `find_package(Boost REQUIRED COMPONENTS program_options system filesystem)`. On Ubuntu 22.04/24.04 system toolchains this builds cleanly out of the box; on rolling-release systems with Boost >= 1.89 / CMake >= 3.30, you may need an older Boost formula or `CMP0167=OLD`.

## 2. Install Benchmark Maps & Scenarios

From `Source_Code/`, unpack the packaged 33 official MovingAI maps, 825 scenarios, and frozen generated map suite offline:

```bash
cd Source_Code
bash setup/00_install_packaged_benchmarks.sh
```

(Alternatively, `bash setup/00_download_movingai.sh` unpacks the packaged MovingAI subset or downloads it online if missing.)

## 3. Fetch & Patch Upstream TACKLE, Then Build All Four Solvers

Upstream `TACKLE` (`thomyphan/counterfactual-mapf-lns`, pinned commit `02f091a3d3d4124c81bed2e0c173bba38fa43bf4`) is not redistributed in this repository due to upstream license restrictions. `setup/01_fetch_tackle.sh` clones the pinned commit, verifies the SHA-256 of `patches/tackle-mesa.patch` (`edff6f678aabedef177542270fb2346f87246c2d564f44c106c8e7d47d39fb4d`), and applies it cleanly.

`setup/01_build_all.sh` automatically invokes `01_fetch_tackle.sh` if `src/tackle/src/LNS.cpp` is not yet present, and builds all four Release binaries:

```bash
bash setup/01_fetch_tackle.sh   # optional explicit step (requires git + internet)
bash setup/01_build_all.sh
```

Compiled binaries:
- `Source_Code/src/lns2/lns` (`MAPF-LNS2`)
- `Source_Code/src/balance/balance` (`BALANCE`)
- `Source_Code/src/address/address` (`ADDRESS`)
- `Source_Code/src/tackle/tackle` (`TACKLE` & `MAPF-LNS (ALNS)`)

## 4. MESA Runtime Environment Variables

All four hosts expose identical MESA controls via host-prefixed environment variables (`L2_` for MAPF-LNS2, `BL_` for BALANCE, `AD_` for ADDRESS, `TK_` for TACKLE):

| Configuration | Environment Variables |
|---|---|
| **Stock baseline** | `<PFX>_STRICT_CUTOFF=1` *(or unset for legacy breadth runs)* |
| **Complete-strict** (`D(Q) < c*`, no early break) | `<PFX>_ACCEPT=rr` `<PFX>_RR_DELTA=-1` `<PFX>_STRICT_CUTOFF=1` |
| **MESA-Tie** (primary zero-hyperparameter base) | `<PFX>_ACCEPT=rr` `<PFX>_RR_DELTA=0` `<PFX>_STRICT_CUTOFF=1` |
| **MESA-TS** (tie + adaptive replanning order) | `<PFX>_ACCEPT=rr` `<PFX>_RR_DELTA=0` `<PFX>_REPAIR=v5` `<PFX>_TS_SCALE=16` `<PFX>_STRICT_CUTOFF=1` |
| **MESA-Band5** (bounded band + adaptive order) | `<PFX>_ACCEPT=rr` `<PFX>_RR_DELTA=5` `<PFX>_REPAIR=v5` `<PFX>_TS_SCALE=16` `<PFX>_STRICT_CUTOFF=1` |

Note: `<PFX>_STRICT_CUTOFF=1` enforces the hard 60 s repair-credit deadline cutoff (`t_Q >= T -> break`, Algorithm 1 Line 9) across all shared-start arms; strict improvement (`D(Q) < c*`) is controlled by `<PFX>_RR_DELTA=-1`, whereas tie acceptance (`D(Q) <= c*`) uses `<PFX>_RR_DELTA=0`. Optional determinism flags: `<PFX>_TS_SEED=<int>` (Thompson-sampling RNG), plus `AD_HOST_SEED=<int>` / `TK_HOST_SEED=<int>` for deterministic ADDRESS/TACKLE host bandit streams.

## 5. Single-Instance Example & Smoke Test

Verify a freshly compiled binary on a single MovingAI instance:

```bash
L2_ACCEPT=rr L2_RR_DELTA=0 \
  ./src/lns2/lns \
  -m data/maps/random-32-32-20.map \
  -a data/scen-random/random-32-32-20-random-1.scen \
  -k 100 -t 5 --seed=1
```

To run the multi-host smoke test across all compiled binaries:

```bash
bash scripts/run_smoke.sh
```

## 6. Large-Scale HPC Reruns (Linux Only)

The multi-core batch launchers under `Source_Code/hpc/` (`run_revision_60core.sh`, `run_followup_112.sh`, `status_*.sh`, `collect_*.sh`) are designed for **Linux HPC nodes** (requiring GNU `coreutils`, `findutils`, and `flock`). Override worker concurrency via `MESA_WORKERS` / `MESA_FOLLOWUP_WORKERS` to match your node's CPU count before launching.
