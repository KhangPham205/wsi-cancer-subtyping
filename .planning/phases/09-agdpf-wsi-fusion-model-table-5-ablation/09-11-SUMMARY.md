---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
plan: 11
subsystem: training
tags: [runner, variant-context, xr-03, wr-02, dr-06, training-ablation, shared-runner]

requires:
  - phase: 09-agdpf-wsi-fusion-model-table-5-ablation
    provides: "09-04 dual_path_abmil checkpoint contract validation; 09-01 DualPathABMILConfig"
  - phase: 05-training-seam
    provides: "run_training / TrainingContext / resolve_bags / FeatureBagDataset (D-22 subsampling)"
  - phase: 07-baseline-mil-on-real-data-first-real-checkpoint
    provides: "CVContext, run_cv_unit, run_refit, _refuse_locked_ids (07-REVIEW WR-02)"
provides:
  - "runner.variant_context: validated dataclasses.replace of a locked CVContext (only overrides differ)"
  - "runner.selector_dims: torch-free branch dims read from the pinned caches' manifests"
  - "default-closed _refuse_locked_ids (WR-02) with access_count -1 for an unreadable lock"
  - "training.ablation (deep copy of ctx.cfg['ablation']) in run_refit contracts, and a deep copy in run_cv_unit"
  - "XR-03 acceptance test: a V0 unit and a V4 unit through one run_training"
affects: [09-12, 09-16, 09-17, 09-23, 09-24, 09-25, 09-26, phase-9-variant-runs, refit]

actuals:
  tokens: 6540
  tasks: 3
  commits: 4

tech-stack:
  added: []
  patterns:
    - "Variant = base CVContext + dataclasses.replace; the shared runner is never forked (D-25)"
    - "Guards are default-closed: unknown policy or locked-without-ids raises instead of disabling the guard"

key-files:
  created:
    - src/ai/tests/test_runner_dual_path.py
  modified:
    - src/ai/wsi_ai/training/runner.py
    - src/ai/tests/test_cv_runner.py

key-decisions:
  - "variant_context refuses (ValueError) an unlocked or id-less base, so no variant context can bypass the test-id guard"
  - "branch_dims come from selector_dims (cache manifests on the pinned extraction), model_overrides may not carry in_dim or num_classes"
  - "The model_config of a dual-path variant must carry fusion_scope explicitly: the contract validator reads the dict, not the config-class default"

patterns-established:
  - "XR-03: per-variant contexts differ from the base only in architecture, selectors, encoder_roles, model_overrides and cfg {variant, ablation, config_sha256}"

requirements-completed: [FUS-03, FUS-04]

coverage:
  - id: D1
    description: "variant_context and selector_dims on the shared runner; V0 and V4 units both go through run_training, V4 contract carries the ablation block, roles and dims from the caches"
    requirement: FUS-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_runner_dual_path.py#test_v0_unit_and_v4_variant_share_phase5_runner"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_runner_dual_path.py#test_runner_dual_path_dims_from_caches"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_runner_dual_path.py#test_runner_contract_roles_and_licences"
        status: pass
    human_judgment: false
  - id: D2
    description: "Variant recipe identity: identical instance subsampling across variants and only-overrides-differ context rule with refusals"
    requirement: FUS-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_runner_dual_path.py#test_variants_share_instance_subsample"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_runner_dual_path.py#test_variant_contexts_differ_only_in_overrides"
        status: pass
    human_judgment: false
  - id: D3
    description: "Default-closed test-id guard (WR-02): empty test_ids, unknown policy and unreadable lock handled before any training"
    requirement: FUS-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cv_runner.py#test_locked_guard_refuses_empty_test_ids"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_runner.py#test_unknown_test_policy_refused"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_runner.py#test_guard_unreadable_lock_reports_minus_one"
        status: pass
    human_judgment: false
  - id: D4
    description: "V1-V5 refit contracts carry training.ablation (DR-06); a refit without an ablation block is unchanged"
    requirement: FUS-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cv_runner.py#test_refit_contract_carries_training_ablation"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_runner.py#test_refit_without_ablation_unchanged"
        status: pass
    human_judgment: false

duration: 25min
completed: 2026-10-18
status: complete
---

# Phase 9 Plan 11: Shared runner variant context Summary

**`variant_context` and cache-derived `selector_dims` let V0 and V4 train through the one Phase 5 `run_training`; the test-id guard is now default-closed and refit contracts carry `training.ablation`.**

## Performance

- **Duration:** about 25 min (including about 15 min of full-suite runs)
- **Started:** 2026-10-18T06:35:00Z (approx.)
- **Completed:** 2026-10-18T06:59:00Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 3 (1 created, 2 modified)

## Accomplishments

- `runner.variant_context(base, *, architecture, selectors, encoder_roles, model_overrides, cfg_updates)` returns `dataclasses.replace(base, ...)` with `MappingProxyType` overrides and cfg. It refuses `in_dim` / `num_classes` in the overrides, an architecture outside `supported_architectures()`, cfg keys other than `variant` / `ablation` / `config_sha256`, a roles/selectors length mismatch and any base that is not `locked` with non-empty `test_ids`.
- `runner.selector_dims(processed_dir, selectors, slide_id, extraction_id)` reads each selector's `embedding_dim` from the cache manifest on the pinned extraction without loading embeddings; an absent part raises `MissingFeaturesError` (count only).
- XR-03 acceptance: one test runs a V0 unit and a V4 dual-path unit through `run_cv_unit`, a spy on `runner.run_training` sees exactly one call each, the V4 contract has `training.ablation`, two `encoders[]` in role order, `model_config` = Σ dims + overrides, and OOF rows carry per-slide logits and a per-epoch lr history.
- WR-02 closed: `_refuse_locked_ids` raises `ValueError` for an unknown policy and for `locked` with empty `test_ids`; an unreadable lock reports `access_count == -1` inside `TestAccessRefused` (exit-4 path) instead of escaping.
- DR-06: `run_refit` merges a deep copy of `ctx.cfg["ablation"]` into `training_meta`; `run_cv_unit` now also passes a deep copy instead of the context's own object.

## Tracer gate

Tracer gate auto-approved (user policy: auto-approve if green). The tracer `<verify>` (`tests/test_runner_dual_path.py` and `tests/test_cv_runner.py`) was re-run after the tracer commit: 28 passed.

## Task Commits

1. **Task 1: V4 variant unit through run_cv_unit (tracer)** - `f18c929` (feat)
2. **Task 2 RED: guard and refit-ablation tests** - `c9623cb` (test)
3. **Task 2 GREEN: default-closed guard and run_refit ablation meta** - `9db08bc` (fix)
4. **Task 3: dims, roles/licences, shared subsampling, only-overrides-differ** - `dc8100d` (test; no production change needed)

**Plan metadata:** the docs commit that follows this summary.

## Files Created/Modified

- `src/ai/wsi_ai/training/runner.py` - `variant_context`, `selector_dims`, `VARIANT_CFG_KEYS`, `TEST_POLICIES`, default-closed `_refuse_locked_ids`, ablation meta in `run_refit`, deep copy in `run_cv_unit`.
- `src/ai/tests/test_runner_dual_path.py` - new: XR-03 acceptance, dims, roles and licences, shared subsampling, only-overrides-differ, replaced-context shape (6 tests).
- `src/ai/tests/test_cv_runner.py` - `HELD_OUT_ID` and a default `test_ids` in `_cv_ctx`; 8 new guard / refit-ablation tests (5 functions, one parametrised twice).

Existing tests changed because the guard is now default-closed: only the shared `_cv_ctx` helper in `test_cv_runner.py` (it now defaults `test_ids` to `{HELD_OUT_ID}`, an id outside every unit role); every test that builds a locked CVContext goes through that helper or passes explicit `test_ids`. `test_training_runner.py::_CVLike` is not a `CVContext` and never reaches the guard, so it is unchanged. No production caller changed (`cv_common.build_cv_context` already sets both fields).

## Decisions Made

- `selector_dims` picks the newest matching cache per selector within the pinned extraction (same newest-first rule as `resolve_bags`), without re-implementing group selection; dims are identical across candidates of one selector identity.
- `variant_context` additionally requires `encoder_roles` to have one entry per selector, so a role/selector skew fails before any bag is resolved.
- The full-suite verification of this plan covers `src/ai` and `experiments` (the shared runner is used by Phase 7 `run_cv` / `refit`).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] V4 test overrides needed an explicit `fusion_scope`**
- **Found during:** Task 1 (tracer test)
- **Issue:** the plan's V4 override list omits `fusion_scope`; the checkpoint validator (`_validate_dual_path`, 09-04) reads `model_config` as a dict and rejects `fusion_scope=None` ("must be 'instance' for fusion ..."), even though `DualPathABMILConfig` defaults it to `"instance"`.
- **Fix:** the test overrides carry `"fusion_scope": "instance"`. No runner change: the validator is the correct place for the rule.
- **Files modified:** `src/ai/tests/test_runner_dual_path.py`
- **Committed in:** `f18c929`

**2. [Rule 1 - Bug] Licence assertion adjusted to the real contract field**
- **Found during:** Task 3
- **Issue:** the plan names the licences as `cc-by-nc-4.0` / `mit`, but the contract's `encoders[].license` is the descriptive `EncoderSpec.license` string (`license_id` is the short id).
- **Fix:** the test asserts equality with `ENCODER_SPECS[...].license` and that the strings carry `cc-by-nc-4.0` plus "non-commercial" and `mit`.
- **Files modified:** `src/ai/tests/test_runner_dual_path.py`
- **Committed in:** `dc8100d`

**3. [Rule 2 - Missing critical] `run_cv_unit` also deep-copies the ablation block**
- **Found during:** Task 2
- **Issue:** `run_cv_unit` handed `ctx.cfg["ablation"]` itself to `training_meta`; the plan only specified the copy for `run_refit`.
- **Fix:** `copy.deepcopy(dict(...))` in both places (test `test_cv_unit_ablation_is_a_copy`). The acceptance grep (`training_meta["ablation"]` at least 2) holds.
- **Files modified:** `src/ai/wsi_ai/training/runner.py`
- **Committed in:** `9db08bc`

---

**Total deviations:** 3 auto-fixed (1 blocking, 1 bug in the plan text, 1 missing-critical)
**Impact on plan:** none on scope; all three are test-side corrections or a tiny hardening of the same line.

## Issues Encountered

- Task 3 needed no production change: the four behaviours already held after Tasks 1 and 2.
- Downstream note for the 09-xx variant configs: V1-V5 `model` blocks must include `fusion_scope` (and `align_*`, `ca_*`) explicitly, because the contract validator does not read the config-class defaults.
- Pre-existing ruff findings in `runner.py` (I001) and `test_cv_runner.py` (F401 `make_ctx`, C408, RUF059) are untouched (out of scope); the new test file is ruff-clean.

## Verification

- `tests/test_runner_dual_path.py tests/test_cv_runner.py tests/test_runner_hardening.py tests/test_training_runner.py`: 61 passed; `experiments/tests/test_run_cv.py tests/test_refit_register.py`: 76 passed.
- Full `src/ai` suite: 1715 passed, 1 skipped (baseline 1701 + 14 new; skip is `test_filelock.py:133`). Full `experiments` suite: 525 passed (unchanged). Backend suite not re-run (no backend file touched; the API process does not import the runner).
- GPU lease was free (`{"held": false}`) before the runs; a metadata checksum of `data/` and `experiments/runs` was identical before and after.
- Acceptance greps: `def variant_context` 1, `def selector_dims` 1, `def run_training` 1, `training_meta["ablation"]` 2.

## Known Stubs

None.

## Threat Flags

None. T-09-36..T-09-39 are mitigated as planned (default-closed guard, one `run_training`, DR-06 merge, access_count -1).

## Next Phase Readiness

- The Phase 9 variant runners (CV, refit) can build every V1-V5 context with `variant_context` and `selector_dims`, and refit contracts record `training.ablation`.

## Self-Check: PASSED

- FOUND: src/ai/tests/test_runner_dual_path.py, src/ai/wsi_ai/training/runner.py, src/ai/tests/test_cv_runner.py
- FOUND commits: f18c929, c9623cb, 9db08bc, dc8100d

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Completed: 2026-10-18*
