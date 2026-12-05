# MESA: Equal Cost Is Not Equal Search

[![AAAI-27](https://img.shields.io/badge/AAAI--27-Accepted%20(Main%20Track)-blue.svg)](#citation)
[![Python](https://img.shields.io/badge/Python-3.10%E2%80%933.12-3776AB.svg)](#quickstart-offline-reproduction)
[![Tests](https://img.shields.io/badge/Contract%20Tests-6%2F6%20Pass-brightgreen.svg)](#quickstart-offline-reproduction)
[![License](https://img.shields.io/badge/License-Mixed%20(MIT%20%2B%20USC%20Non--Commercial)-informational.svg)](#license--third-party-notices)

Official code and data repository for the AAAI-27 Main Technical Track paper:

> **Equal Cost Is Not Equal Search: Rethinking Acceptance and Replanning Order in Large Neighborhood Search for Multi-Agent Path Finding**  
> Xiaochuan Zhang, Shufeng Kong, Caihua Liu

**[Technical Supplement (PDF)](https://github.com/llbl47777/MESA-AAAI27/releases/download/supp-v4/MESA_AAAI27_Technical_Supplement_Final.pdf)**

---

## Overview

In the evaluated serial MAPF-LNS configurations, objective-based stopping can prevent a repair from reaching an equal-cost candidate, and strict acceptance discards completed ties. **MESA-Tie** disables that stop and retains completed feasible ties under the host's random repair order. It adds no acceptance temperature, schedule, or positive band. **MESA-TS** and **MESA-Band5** add optional ordering and acceptance extensions.

### Paper & Artifact Highlights

- **Camera-ready primary comparison (`MESA-Tie`):** Across 33 MovingAI maps and five configurations from four codebases, Tie reduces delay by **6.92%** versus stock (97.5% CI [4.34%, 9.86%], median paired change −424 units) and **6.86%** versus complete-strict (97.5% CI [4.48%, 9.75%]), with 4,075 shared-start pairs per comparison. The release includes the core implementation and the historical archive described below. The camera-ready A–F/S5 run records, dedicated runtime extensions, and associated analysis inputs are maintained separately.
- **Packaged Offline Verification Suite (`Source_Code/reproduce.py` & `verify_outputs.py`):** Reproduces and automatically verifies all archived experimental tables and figures from the released run records (`146,660` breadth rows + `29,300` shared-start revision records + `10,000` bridge runs), including:
  - `headline_tie_ts_vs_stock` (`MESA-TS` across all 33 maps, `4,105` shared-start pairs): **11.85%** delay reduction (`95% CI [8.62, 15.63]%`).
  - `ladder_2_tie_random_vs_complete_strict` (`MESA-Tie` 4-map ablation ladder, `1,000` pairs): **12.34%** delay reduction.
  - `MESA-Band5` (`rr5_v5`) official-map breadth across 285 `(host, map, N)` cells: **9.6%** (`95% CI [7.1, 12.9]%`, `278/285` cells with favorable point estimates).
- **Four MAPF-LNS Host Codebases:**
  - `MAPF-LNS2` (`Source_Code/src/lns2/`, vendored with MESA hooks)
  - `BALANCE` (`Source_Code/src/balance/`, vendored with MESA hooks)
  - `ADDRESS` (`Source_Code/src/address/`, vendored with MESA hooks)
  - `TACKLE` & `MAPF-LNS (ALNS)` (`Source_Code/patches/tackle-mesa.patch`, patch-only — see [License & Third-Party Notices](#license--third-party-notices))

## Repository Structure

`Source_Code/` and `Data/` are maintained as sibling directories to preserve cross-platform case-insensitive filesystem safety (preventing `data/` vs. `Data/` collisions on macOS/Windows) and exact path compatibility across all reproduction scripts and contract tests.

```text
.
├── README.md                    # Project overview, quickstart, and citation
├── LICENSE                      # MIT license (original code) + third-party scope
├── NOTICE                       # Upstream attributions, commit pins, and license boundaries
├── CITATION.cff                 # Machine-readable citation metadata
├── CONTRIBUTING.md              # Contribution and contract-test guidelines
├── docs/
│   ├── REPRODUCTION_GUIDE.md    # Detailed offline table/figure reproduction & troubleshooting
│   └── SOLVER_RERUN.md          # Building C++ solvers, patching TACKLE, and re-running benchmarks
├── Source_Code/
│   ├── reproduce.py             # One-command offline reproduction & verification driver
│   ├── requirements.txt         # Pinned Python dependencies (numpy, scipy, matplotlib)
│   ├── analysis/                # Statistical aggregation, tables, and figure scripts
│   ├── bridge_analysis/         # 10,000-run bridge attribution & ordering analysis
│   ├── scripts/                 # Data materialization, verification, and smoke tests
│   ├── tests/                   # Scientific contract unit tests (6/6)
│   ├── setup/                   # Benchmark installation, TACKLE fetch/patch, and C++ build scripts
│   ├── hpc/                     # Linux HPC multi-core runner & collection scripts
│   ├── patches/                 # Frozen TACKLE MESA patch (SHA-256 verified)
│   └── src/                     # Vendored MAPF-LNS2, BALANCE, and ADDRESS C++ sources
└── Data/
    ├── Benchmarks/              # Packaged 33 MovingAI maps & 825 scenarios
    ├── Breadth/                 # 146,660-row breadth runlevel data & aggregates
    ├── Bundles/                 # Compact tar.gz bundles (revision, bridge, generated instances)
    ├── Development/             # Development screen records
    ├── Expected_Outputs/        # Reference tables/JSONs checked by verify_outputs.py
    └── Frozen_Configs/          # Frozen benchmark experiment matrices (sata, bridge, auc)
```

## Quickstart (Offline Reproduction)

After installing the Python dependencies, the offline entry point reproduces the packaged historical analyses without a C++ compiler or network access. Its checks cover the historical archive. The camera-ready 4,075-pair primary table uses separate inputs.

**Prerequisites:** Python `3.10–3.12` (tested with `numpy==2.0.2`, `scipy==1.14.1`, `matplotlib==3.9.2`) and ~350 MB free disk space for materialized data and outputs.

```bash
cd Source_Code

# 1. Create a virtual environment (recommended; avoids PEP 668 system-Python errors)
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt

# 2. Run scientific contract tests (~0.2s, stdlib only)
python3 -m unittest discover -s tests -p "test_*.py" -v

# 3. Fast end-to-end verification (~30s, 200 bootstrap resamples, skips PNG plots)
python3 reproduce.py --bootstrap 200 --skip-figures

# 4. Full packaged historical archive reproduction (~3–5 min, 5,000 bootstrap resamples + all figures)
python3 reproduce.py --bootstrap 5000
```

Outputs are written to `Reproduced/` (see `Reproduced/INDEX.txt` after completion) and verified automatically against `Data/Expected_Outputs/` (`REPRODUCTION CHECK: PASS`).

## Documentation

- **[Offline Reproduction Guide](docs/REPRODUCTION_GUIDE.md)** — Exact script-to-output mapping, CLI flags, runtime/disk notes, and troubleshooting.
- **[C++ Solver Build & Fresh Rerun Guide](docs/SOLVER_RERUN.md)** — Compiling `MAPF-LNS2`, `BALANCE`, `ADDRESS`, fetching & patching `TACKLE`, MESA environment variables, and running smoke tests or full benchmarks.
- **[Source Code Guide](Source_Code/README.md)** — Directory layout and script reference under `Source_Code/`.
- **[Data Inventory](Data/README.md)** — Detailed breakdown of all released bundles, benchmarks, and expected outputs under `Data/`.

## License & Third-Party Notices

This repository uses a **mixed-license** structure:

- **Original MESA code, patches, analysis scripts, and documentation** (Copyright © 2026 Xiaochuan Zhang, Shufeng Kong, Caihua Liu) are released under the **MIT License** — see [`LICENSE`](LICENSE).
- **Vendored host solvers** (`Source_Code/src/lns2/`, `Source_Code/src/balance/`, `Source_Code/src/address/`) remain under their respective upstream **USC non-commercial academic/research licenses** (and MIT for embedded PIBT components) — see `license.txt` inside each solver directory and [`NOTICE`](NOTICE).
- **TACKLE (`counterfactual-mapf-lns`)** is distributed **strictly as a patch** (`Source_Code/patches/tackle-mesa.patch`) because the upstream repository (`thomyphan/counterfactual-mapf-lns`, pinned commit `02f091a3d3d4124c81bed2e0c173bba38fa43bf4`) does not grant redistribution rights. Run `bash Source_Code/setup/01_fetch_tackle.sh` to clone upstream TACKLE locally and apply the SHA-256-verified patch.

## Citation

If you use MESA or this artifact in your research, please cite our AAAI-27 paper (see also [`CITATION.cff`](CITATION.cff)):

```bibtex
@inproceedings{zhang2027mesa,
  title     = {Equal Cost Is Not Equal Search: Rethinking Acceptance and Replanning Order in Large Neighborhood Search for Multi-Agent Path Finding},
  author    = {Zhang, Xiaochuan and Kong, Shufeng and Liu, Caihua},
  booktitle = {Proceedings of the AAAI Conference on Artificial Intelligence (AAAI-27)},
  year      = {2027}
}
```
