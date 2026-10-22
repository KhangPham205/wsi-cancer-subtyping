---
phase: 05-training-evaluation-contracts
plan: 06
subsystem: models
tags: [checkpoint-contract, format-1.1, model-factory, regression-pins, ctr-01, ctr-03]

requires:
  - phase: 03-ai-analysis
    provides: CheckpointContract 1.0, ABMIL, FeatureCacheIdentity, compute_inference_id
provides:
  - "test_contract_regression_pins.py: literal pins for the resnet preprocessing fingerprint, the CMU-1 feature id, the single-encoder inference id, the algorithm/pipeline versions and the FeatureCacheIdentity / PreprocessingConfig field names"
  - "wsi_ai.models.factory: ARCHITECTURES, register_architecture, supported_architectures, build_model (torch-free until a model is built)"
  - "CheckpointContract format 1.1: ordered encoders[], feature_composition, optional calibration, training.cv; 1.0 files still load and re-serialise with the exact Phase 3 key set"
  - "load_checkpoint builds every module through build_model"
affects: [05-02, 05-07, 05-08, phase-07, phase-08, phase-09, phase-10, phase-16]

actuals:
  tokens: 8406        # chars/4 over the added lines of src/ (33624 chars)
  tasks: 3
  commits: 6          # MEASURED rev-list b8b9253..HEAD (pin + factory + RED/GREEN x2)
plan_head_before: b8b9253d6e418afb2f9ebdffd45bd8ccc3d312e7
plan_head_after: 23e66efb290b62b321889336f1f0f4cb1ca9e47f

tech-stack:
  added: []
  patterns:
    - "lazy module:Class allow-list registry; only registered targets are ever imported"
    - "tolerant __post_init__ normalisation, strict validate(): malformed input never raises at construction"
    - "version-exact to_dict(): a 1.0 contract never writes the 1.1-only keys"

key-files:
  created:
    - src/ai/wsi_ai/models/factory.py
    - src/ai/tests/test_contract_regression_pins.py
    - src/ai/tests/test_checkpoint_v11.py
  modified:
    - src/ai/wsi_ai/models/checkpoint.py
    - src/ai/wsi_ai/models/__init__.py

key-decisions:
  - "The legacy single encoder stays as a mirror of encoders[0] (validate() requires equality) so analysis_service.py and pipeline.py keep working untouched; consumers of new code read contract.encoders"
  - "from_dict rejects only encoders/calibration in a raw 1.0 dict (the plan's stated rule); a stray feature_composition in a 1.0 file is ignored on write because to_dict drops it"
  - "cv_split_sha256 and the temperature bound are strict: lower-case 64-hex (hexdigest form) and finite non-bool int/float with 0 < T <= 1000"
  - "ENCODER_ROLE_PATTERN is matched with fullmatch so a trailing newline cannot slip past the $ anchor"

patterns-established:
  - "Pins are written and committed alone on unmodified code before any edit to the code they guard"

requirements-completed: [CTR-01, CTR-03]

coverage:
  - id: D1
    description: "Old identities pinned on unmodified code: resnet fingerprint 527fffca099d25b1, CMU-1 feature id feat_4f087f39734f8c14 (literal identity), inference id inf_ec4db68eb1718257, versions 1.0.0, identity field names"
    requirement: CTR-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_contract_regression_pins.py"
        status: pass
    human_judgment: false
  - id: D2
    description: "Real CMU-1 cache recomputation of the pinned feature id (needs data/processed, absent on this host)"
    requirement: CTR-03
    verification: []
    human_judgment: true
    rationale: "Skipped here (no real slide or cache); must be re-run and PASS on the reference host after Phase 4 is merged"
  - id: D3
    description: "build_model factory; load_checkpoint dispatches through it; unknown architecture raises CheckpointError; torch-free imports"
    requirement: CTR-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_checkpoint_v11.py#test_build_model_abmil_and_unknown_architecture_error"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_checkpoint_v11.py#test_contract_and_factory_import_without_torch"
        status: pass
    human_judgment: false
  - id: D4
    description: "Contract 1.1 fields, 1.0 round-trip with the exact Phase 3 key set, tolerant normalisation, and the unmodified train_mil.py contract shape is a valid 1.1 primary-role contract"
    requirement: CTR-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_checkpoint_v11.py#test_v10_literal_fixture_loads_validates_and_serialises_without_new_keys"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_checkpoint_v11.py#test_writer_default_is_valid_11_primary_role"
        status: pass
      - kind: integration
        ref: "experiments tests (test_experiment_scripts.py) via train_mil.py"
        status: pass
    human_judgment: false
  - id: D5
    description: "1.1 validation rules and a two-part ABMIL checkpoint loading through the factory"
    requirement: CTR-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_checkpoint_v11.py#test_v11_two_part_abmil_loads_through_factory"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_checkpoint_v11.py#test_calibration_block_validated"
        status: pass
    human_judgment: false

duration: 17min
completed: 2026-10-07
status: complete
---

# Phase 5 Plan 06: Checkpoint contract 1.1 and model factory Summary

**Checkpoint contract 1.1 (ordered `encoders[]`, temperature calibration, `training.cv`) beside 1.0, every model built through a lazy allow-list `build_model` factory, and the Phase 3 cache/inference identities pinned before the first edit.**

## Performance

- **Duration:** about 17 min
- **Started:** 2026-10-06T17:28Z (approximate; start time was not captured at spawn)
- **Completed:** 2026-10-06T17:45Z
- **Tasks:** 3
- **Files modified:** 5 (3 created, 2 modified; no Phase 4-owned file touched)

## Accomplishments

- `test_contract_regression_pins.py` committed alone (`483a21b`) and green on the unmodified tree: 5 passed, 1 skipped.
- `factory.py` with `ARCHITECTURES`, `register_architecture`, `supported_architectures`, `build_model`; `load_checkpoint` now calls `build_model(contract.architecture, contract.model_config)` and keeps the strict-load message verbatim. `wsi_ai.models`, `checkpoint` and `factory` import without torch.
- `CheckpointContract` 1.1: `encoders`, `feature_composition`, `calibration`; tolerant `__post_init__` (single `primary` entry, licence from `ENCODER_SPECS` or null); explicit `to_dict()` that drops the three new keys for 1.0; `from_dict` rejects `encoders`/`calibration` in a raw 1.0 dict; `summary()` gains `format_version`, `encoder_ids`, `calibrated`.
- 1.1 `validate()`: non-empty `encoders` with all `ENCODER_ENTRY_KEYS`, unique roles matching `^[a-z][a-z0-9_]{0,31}$`, `sum(dims) == embedding_dim == model_config.in_dim`, `encoder == encoders[0]` on the identity keys, composition, calibration bounds, `training.cv.cv_split_sha256`; `1.2` rejected with the unchanged message.
- The unmodified `experiments/train_mil.py` contract shape is a valid 1.1 contract with `encoders[0].role == "primary"` (`test_writer_default_is_valid_11_primary_role`; experiments suite green).

## Task Commits

1. **Task 1 (tracer): pin identities, then factory end to end**
   - Pin file alone, on unmodified code: `483a21b` (test)
   - Factory + `load_checkpoint` dispatch + factory tests: `fadd804` (feat)
2. **Task 2 (TDD): contract 1.1 fields and serialisation**
   - RED: `e9bb7ce` (test), 9 failing on assertions for the planned behaviour
   - GREEN: `613d7d0` (feat)
3. **Task 3 (TDD): 1.1 validation rules**
   - RED: `b64f5fe` (test), 18 failing on assertions
   - GREEN: `23e66ef` (feat)

**Plan metadata:** the docs commit that carries this SUMMARY, STATE.md and ROADMAP.md.

## Files Created/Modified

- `src/ai/tests/test_contract_regression_pins.py` - CTR-03 literal pins, `CMU1_IDENTITY`, `PREPROCESSING_CONFIG_FIELDS_PHASE5` (comment "Phase 8 D-07 extends this deliberately")
- `src/ai/wsi_ai/models/factory.py` - architecture registry and `build_model`
- `src/ai/wsi_ai/models/__init__.py` - torch-free re-exports of the factory API
- `src/ai/wsi_ai/models/checkpoint.py` - contract 1.1, `_validate_v11`, `_validate_calibration`, `_is_valid_temperature`, `_encoder_license`, factory dispatch
- `src/ai/tests/test_checkpoint_v11.py` - 44 tests (plan asked for at least 18)

## Decisions Made

See `key-decisions` above. No architecture-specific rule was added to `validate()` (Phase 9); `ModelRegistry` is not edited.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Version check moved to `SUPPORTED_FORMAT_VERSIONS` in Task 2, not Task 3**
- **Found during:** Task 2 (GREEN)
- **Issue:** raising the default `CHECKPOINT_FORMAT_VERSION` to "1.1" made the old `!= CHECKPOINT_FORMAT_VERSION` check reject every Phase 3 1.0 file, so the 1.0 round-trip test could not pass without it. The plan assigns that change to Task 3.
- **Fix:** switched the check to `not in SUPPORTED_FORMAT_VERSIONS` (message text unchanged) in the Task 2 commit.
- **Files modified:** `src/ai/wsi_ai/models/checkpoint.py`
- **Committed in:** `613d7d0`

**2. [Rule 1 - Bug] Overflow guard for huge integer temperatures**
- **Found during:** Task 3 (GREEN)
- **Issue:** `math.isfinite(10**400)` raises `OverflowError`, which would escape `validate()` for a hostile `checkpoint.json`.
- **Fix:** `_is_valid_temperature` catches `OverflowError` and returns False; a `10**400` case was added to `test_calibration_block_validated`.
- **Files modified:** `src/ai/wsi_ai/models/checkpoint.py`, `src/ai/tests/test_checkpoint_v11.py`
- **Committed in:** `23e66ef`

---

**Total deviations:** 2 auto-fixed (1 blocking, 1 bug). **Impact:** both necessary for correctness; no scope creep.

## TDD Gate Compliance

Tasks 2 and 3 each have a `test(05-06)` RED commit before the `feat(05-06)` GREEN commit. Task 3's RED set also contained tests that already passed because earlier behaviour covered them (`test_unknown_format_version_rejected`, the two-part load, the torch-free import check); these are guards, not RED evidence, and the 18 failing tests were all assertion failures for the planned rules. Task 1 is a tracer (non-TDD): the pin file is its own first commit as the plan requires.

## Test Results

- `src/ai`: 310 passed, 4 skipped (before this plan: 261 passed, 3 skipped). The added skip is the CMU-1 real-cache pin.
- `src/ai/tests/test_abmil_and_checkpoint.py`: 38 passed (pre-plan count unchanged); `test_inference.py` and `test_training.py` pass unchanged.
- `src/backend`: 98 passed, 13 skipped, 3 failed. The 3 failures are the known pre-existing Windows-only ones (`test_shutdown_terminates_and_fails_running_jobs`, `test_restart_recovers_interrupted_jobs`, `test_symlink_escape_skipped`); counts identical to before.
- `experiments`: 4 passed.
- `ruff check` clean on every file this plan touched.

## Real-cache pin: SKIPPED on this host

`test_cmu1_feature_id_real_cache` skips with "CMU-1 feature cache not present on this host (data/processed/slide_f1b85e66658ec8c9/features/feat_4f087f39734f8c14/feature_manifest.json)". There is no real slide or cache here (EXECUTOR_ENV.md). The literal-identity pin `test_cmu1_feature_id_from_literal_identity` runs and passes. The real-cache check must PASS, not skip, on the reference host after Phase 4 is merged (05-DECOUPLING.md). The Linux-only behaviours (fcntl, /proc) were not exercised; this plan does not depend on them.

## Issues Encountered

None. An early attempt to apply a scripted edit with a non-venv `python` failed silently; I redid it with the project venv interpreter and confirmed the file state before committing.

## Known Stubs

None.

## Threat Flags

None. T-05-16 (tampering via `checkpoint.json`) and T-05-17 (only registered `module:Class` targets are imported; `torch.load(weights_only=True)` and the sha256 check are unchanged) are mitigated as planned.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 05-02 can add the `bag_feature_key` pin to `test_contract_regression_pins.py`; Phases 7-10/16 can write and read 1.1 contracts and register architectures via `register_architecture`.
- The `analysis_service.py` and `pipeline.py` readers of `contract.encoder` keep working because `encoder` mirrors `encoders[0]`; the multi-encoder guard is a later plan (D-23, D-25).

## Self-Check: PASSED

- Files present: `factory.py`, `test_contract_regression_pins.py`, `test_checkpoint_v11.py`, `checkpoint.py`, `models/__init__.py`.
- Commits present: 483a21b, fadd804, e9bb7ce, 613d7d0, b64f5fe, 23e66ef.
- Acceptance greps: fingerprint/feature-id/inference-id literals present (3+ lines), "Phase 8 D-07 extends this deliberately" present once, `ABMIL(ABMILConfig` count 0, `build_model(contract.architecture` once, format constants present, `__post_init__` once inside `CheckpointContract`, torch-free import exits 0.

---
*Phase: 05-training-evaluation-contracts*
*Completed: 2026-10-07*
