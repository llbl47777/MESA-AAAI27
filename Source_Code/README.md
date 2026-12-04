# MESA Source Code

This directory contains all Python analysis scripts, reproduction drivers, scientific contract tests, setup/build scripts, the frozen TACKLE patch, and the vendored C++ host solvers (`MAPF-LNS2`, `BALANCE`, `ADDRESS`).

## Quickstart

Run from `Source_Code/` using Python `3.10–3.12`:

```bash
python3 -m venv .venv && source .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 -m unittest discover -s tests -p "test_*.py" -v
python3 reproduce.py --bootstrap 200 --skip-figures
```

For full details, see the root [`README.md`](../README.md), [`docs/REPRODUCTION_GUIDE.md`](../docs/REPRODUCTION_GUIDE.md), and [`docs/SOLVER_RERUN.md`](../docs/SOLVER_RERUN.md).

## Directory Layout

- `reproduce.py` — End-to-end offline reproduction and verification driver (writes to `../Reproduced/`).
- `requirements.txt` — Pinned Python dependencies (`numpy==2.0.2`, `scipy==1.14.1`, `matplotlib==3.9.2`).
- `analysis/` — Primary statistical aggregators (`aggregate_revision_final.py`, `regen_table1.py`, `regen_table3_perhost.py` (historical 4,105-pair `MESA-TS` per-host breakdown), `reproduce_historical_supplement.py`, `reproduce_development_screen.py`), compact-data auditor (`check_compact_data.py`), and figure generators (`regen_fig_*.py`, `make_supplement_figures.py`).
- `bridge_analysis/` — Scripts for the 10,000-run bridge attribution & replanning-order experiment (`build_runlevel.py`, `analyze_bridge.py`, `gen_supp_tables.py`).
- `scripts/` — Bundle materializer (`materialize_data.py`), output verifier (`verify_outputs.py`), and smoke-test harness (`run_smoke.sh`, `run_smoke.py`).
- `tests/` — Fast stdlib-only contract tests (`test_artifact_contracts.py`) verifying frozen patch integrity, reward parity, and regression bounds.
- `setup/` — Benchmark installers (`00_install_packaged_benchmarks.sh`, `00_download_movingai.sh`), upstream TACKLE fetch/patch (`01_fetch_tackle.sh`), C++ builder (`01_build_all.sh`), and archival map-generation/N-probing utilities (`02_gen_maps.py`, `03_nprobe.py`).
- `hpc/` — Linux HPC multi-core runner and collection scripts (`run_revision_60core.sh`, `run_followup_112.sh`, `status_*.sh`, `collect_*.sh`).
- `patches/` — Frozen `tackle-mesa.patch` (SHA-256 verified before application).
- `src/` — Vendored `lns2/`, `balance/`, and `address/` C++ host codebases. (`src/tackle/` is intentionally excluded and gitignored; fetch via `setup/01_fetch_tackle.sh`.)
- `experiments/`, `development/`, `tools/` — Archival experiment-matrix generators (`gen_revision_impl.py`, `gen_supp.py`, `agg_*.py`), early development diagnostics (`smoke_accept.py`), and maintainer patch utility (`generate_tackle_patch.py`).
