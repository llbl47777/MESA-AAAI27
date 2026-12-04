# Contributing to MESA

Thank you for your interest in contributing to this repository! Because this repository serves as the archival companion artifact for our AAAI-27 paper, please follow these guardrails:

1. **Never commit upstream TACKLE source code (`Source_Code/src/tackle/`)**: TACKLE has no stated redistribution grant and is intentionally excluded via `.gitignore`. Only `Source_Code/patches/tackle-mesa.patch` is distributed; upstream source is fetched locally via `Source_Code/setup/01_fetch_tackle.sh`.
2. **Preserve frozen paper-reproduction artifacts**: Do not modify `Source_Code/patches/tackle-mesa.patch` or frozen evaluation records in `Data/` without documenting the change and updating contract checks in `Source_Code/tests/test_artifact_contracts.py`.
3. **Preserve sibling directory layout (`Source_Code/` and `Data/`)**: Do not flatten `Source_Code/` into the repository root; benchmark setup scripts create lowercase `Source_Code/data/`, which would collide with uppercase `Data/` on case-insensitive filesystems (macOS/Windows).
4. **Run tests before opening a PR**:
   ```bash
   cd Source_Code
   python3 -m unittest discover -s tests -p "test_*.py" -v
   ```
