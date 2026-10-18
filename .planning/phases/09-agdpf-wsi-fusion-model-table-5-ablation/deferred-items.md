# Deferred items (Phase 09)

Out-of-scope discoveries logged by executors; not fixed in the plan that found them.

## From 09-01

- `src/ai/tests/test_abmil_and_checkpoint.py:43` ruff C408 (`dict()` call) and `:249` RUF059 (unused unpacked `model`): pre-existing, untouched lines.
- `mypy wsi_ai/models` reports pre-existing errors in `model_card.py` (lines 113, 165) and a missing `h5py` stub in `imaging/patch_manifest.py`: none in `abmil.py`, `dual_path.py`, `factory.py` or `checkpoint.py`.
