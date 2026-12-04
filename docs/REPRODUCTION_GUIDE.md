# Offline Reproduction Guide

This guide explains how to reproduce and verify all packaged tables, statistical aggregates, and figures for the AAAI-27 paper *Equal Cost Is Not Equal Search: Rethinking Acceptance and Replanning Order in Large Neighborhood Search for Multi-Agent Path Finding* without recompiling C++ solvers.

## Paper Headline vs. Packaged Verification Contrasts

- **AAAI-27 Camera-Ready Primary Headline (`MESA-Tie`, zero hyperparameters):** Across all 33 official MovingAI maps and 5 solver configurations (`4,075` shared-start pairs at N*), `MESA-Tie` achieves a **6.92%** delay reduction (`97.5% CI [4.34, 9.86]%`, median `-424` units) over stock baseline and **6.86%** (`[4.48, 9.75]%`) over complete-strict (`0.00% [-0.22, 0.07]%`). *Provenance note:* Camera-ready Studies A, D, E, and S5 run on the exact C++ solver hooks shipped in `Source_Code/src/` and `patches/tackle-mesa.patch` (see `docs/SOLVER_RERUN.md`), whereas Studies B (`Novel-window128`/`Thin05`), C (path-identity tracing), and F (reservation probes) used separate experimental runtime extensions and probe workers not shipped here. Raw run logs for Studies A–F & S5 are maintained separately from the packaged historical archive in `Data/`.
- **Automated Offline Verification (`Source_Code/reproduce.py` & `scripts/verify_outputs.py`):** Recomputes and verifies all archived experimental bundles in `Data/` against `Data/Expected_Outputs/`, including:
  - `headline_tie_ts_vs_stock` (`MESA-TS` across all 33 maps, `4,105` shared-start pairs): **11.85%** (`95% CI [8.62, 15.63]%`).
  - `ladder_2_tie_random_vs_complete_strict` (`MESA-Tie` 4-map ablation ladder, `1,000` pairs): **12.34%**.
  - `MESA-Band5` (`rr5_v5`) official-map breadth across 285 `(host, map, N)` cells: **9.6%** (`95% CI [7.1, 12.9]%`, `278/285` favorable point estimates).

## One-Command Reproduction

Run all commands from the `Source_Code/` directory (with your Python `3.10–3.12` virtual environment activated):

```bash
cd Source_Code
python3 -m venv .venv && source .venv/bin/activate
python3 -m pip install -r requirements.txt

# Fast check (~30s, 200 bootstrap resamples, skips PNG figures)
python3 reproduce.py --bootstrap 200 --skip-figures

# Full packaged historical archive reproduction (~3–5 min, 5,000 bootstrap resamples + all 11 PNG figures)
python3 reproduce.py --bootstrap 5000
```

Expected disk footprint: ~250 MB in `Data/materialized/` and ~50–100 MB in `Reproduced/` (both are gitignored).

## Script-to-Output Reference

`reproduce.py` runs the full pipeline automatically. If you want to invoke individual analysis scripts directly from `Source_Code/` (after `python3 scripts/materialize_data.py` has unpacked `Data/materialized/`), use the exact commands below:

| Analysis | Standalone Command (run from `Source_Code/`) | Output Location |
|---|---|---|
| Materialize bundles | `python3 scripts/materialize_data.py` | `../Data/materialized/` |
| Compact data census | `python3 analysis/check_compact_data.py --data-root ../Data/materialized/data_release --bridge-root ../Data/materialized/bridge_analysis --output ../Reproduced/paper_data_audit.json` | `../Reproduced/paper_data_audit.json` |
| Shared-start & factorial contrasts | `python3 analysis/aggregate_revision_final.py --p0-config ../Data/materialized/data_release/revision/primary/config/p0.json --main-config ../Data/materialized/data_release/revision/primary/config/main.json --p0-results ../Data/materialized/data_release/revision/primary/p0/results --main-results ../Data/materialized/data_release/revision/primary/main/results --extra-main-config ../Data/materialized/data_release/revision/followup/config/active.json --extra-main-results ../Data/materialized/data_release/revision/followup/active/results --extra-main-config ../Data/materialized/data_release/revision/followup/config/frozen.json --extra-main-results ../Data/materialized/data_release/revision/followup/frozen/results --bootstrap 5000 --outdir ../Reproduced/revision` | `../Reproduced/revision/` |
| Official-map breadth table (`MESA-Band5`) | `python3 analysis/regen_table1.py ../Data/Breadth/runlevel_all.csv.gz ../Data/Breadth/aggregates/A_allarms.json --arm rr5_v5 --strata dev,untouched,all` | `stdout` (saved by `reproduce.py` to `../Reproduced/tables/breadth_table.txt`) |
| Historical per-host breakdown (`MESA-TS` vs. `stock`, 4,105 pairs; not camera-ready Table 3) | `python3 analysis/regen_table3_perhost.py --main-results ../Data/materialized/data_release/revision/primary/main/results` | `stdout` |
| Historical supplement controls | `python3 analysis/reproduce_historical_supplement.py --data-root ../Data/materialized/data_release --out ../Reproduced/tables/historical_supplement.json` | `../Reproduced/tables/historical_supplement.json` |
| Development screen | `python3 analysis/reproduce_development_screen.py --development-root ../Data/Development --out ../Reproduced/tables/development_screen.json` | `../Reproduced/tables/development_screen.json` |
| Bridge component analysis (10,000 runs) | Extract `../Data/materialized/bridge_analysis/raw/bridge_results.tgz` to `<TMP_DIR>`, then run `python3 bridge_analysis/scripts/analyze_bridge.py --results <TMP_DIR>/bridge --out ../Reproduced/bridge/aggregates` | `../Reproduced/bridge/aggregates/` |
| Output verification | `python3 scripts/verify_outputs.py --reproduced ../Reproduced` | `stdout` (`REPRODUCTION CHECK: PASS`) |

> **Note on `aggregate_revision*.py`:** `analysis/aggregate_revision_final.py` is the canonical entry point; it imports shared helpers from `aggregate_revision_v2.py` and `aggregate_revision.py`. Do not invoke the older helper modules directly unless inspecting individual routines.

> **Optional dependencies:** `pogema` and `pogema-toolbox` are **not** required for offline reproduction; they are only needed if regenerating synthetic maps from scratch via `Source_Code/setup/02_gen_maps.py`.

## Troubleshooting

- **PEP 668 `externally-managed-environment` on Debian 12+ / Ubuntu 24.04+ / Homebrew:** Always create and activate a virtual environment (`python3 -m venv .venv && source .venv/bin/activate`) before running `pip install -r requirements.txt`.
- **Windows path-length (`MAX_PATH`) limits:** Enable Git long paths (`git config --system core.longpaths true`) or map the repository root to a short drive alias (e.g., `subst M: <repo_path>`) before running `reproduce.py`.
- **Stale or partial materialization:** Pass `--force-materialize` to `reproduce.py` (or `--force` to `scripts/materialize_data.py`) to atomically rebuild `Data/materialized/`.
