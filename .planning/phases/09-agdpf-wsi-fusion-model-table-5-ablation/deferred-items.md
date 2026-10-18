# Deferred items (Phase 09)

Out-of-scope discoveries logged by executors; not fixed in the plan that found them.

## From 09-01

- `src/ai/tests/test_abmil_and_checkpoint.py:43` ruff C408 (`dict()` call) and `:249` RUF059 (unused unpacked `model`): pre-existing, untouched lines.
- `mypy wsi_ai/models` reports pre-existing errors in `model_card.py` (lines 113, 165) and a missing `h5py` stub in `imaging/patch_manifest.py`: none in `abmil.py`, `dual_path.py`, `factory.py` or `checkpoint.py`.

## From 09-21

- `cv_common.check_protocol` (the `run_cv.py --check-protocol` report) is still not role-aware: for a `cv.role: sensitivity` config it would FAIL its `cv_config` and `amendment` lines (first noted by 09-15). Nothing in the 09-21 path goes through it (`run_ablation --stage sensitivity` and its preflight use the role-aware `check_preregistration` and `verify_cv_mapping(split_role=)`), so it was left untouched; it only matters if someone runs `run_cv.py --check-protocol` on a materialised sensitivity config.
- `experiments/run_ablation.py` / `experiments/tests/test_ablation.py` carry ruff findings that pre-date 09-21 (RUF100 unused `noqa: E731` at the `_check_pairing` lambda, RUF059 unused `checklist` in `run_analyze_stage` / `run_estimate`, import order and unused unpacks in older tests); 09-21 only removed the ones it introduced.
