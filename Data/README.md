# MESA Data Release

This directory stores all archived/historical compact experimental records, benchmark maps, frozen experiment configurations, and expected reference outputs (~52 MB total). Run `python3 Source_Code/reproduce.py` to materialize the bundles into `Data/materialized/` (gitignored) and verify all outputs automatically.

## Directory Layout

- `Benchmarks/` — Packaged official MovingAI benchmark archive (`movingai_33maps_825scens_20260719.tar.gz`, 33 maps × 25 scenarios = 825 scenarios).
- `Breadth/` — Full 146,660-row official & generated-map breadth table (`runlevel_all.csv.gz`), pre-computed per-batch aggregates (`aggregates/*.json`), `genmap_N_and_initfail.csv`, and figure inputs (`figure_inputs/figdata.json`).
- `Bundles/` — Compact `.tar.gz` archives unpacked automatically by `Source_Code/scripts/materialize_data.py`:
  - `revision_records.tar.gz` — 29,300 shared-start primary + follow-up run records and config matrices.
  - `bridge_records.tar.gz` — 10,000-run bridge attribution & ordering records, aggregates, and LaTeX tables.
  - `generated_instances.tar.gz` — 178 frozen generated maps and 1,424 scenarios across 8 synthetic families.
- `Development/` — Development screen records (`results/`: 6 primary `accept_cucb_*.json` files consumed by `reproduce_development_screen.py`, plus 16 archival development provenance JSONs).
- `Expected_Outputs/` — Reference JSONs, CSVs, and LaTeX tables checked by `Source_Code/scripts/verify_outputs.py` and `Source_Code/tests/test_artifact_contracts.py`.
- `Frozen_Configs/` — Three frozen experiment matrix definitions (`sata.json`, `bridge.json`, `auc.json`). Primary and follow-up shared-start configs live inside `Bundles/revision_records.tar.gz`.
