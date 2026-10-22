---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
plan: 22
subsystem: experiments
tags: [refit, protocol-v3, frozen-set, registration-binding, r-29, q1-refit-factoring]

requires:
  - phase: 09-21
    provides: "run_ablation helpers (_build_variants, _open_session, update_run_manifest pattern) and the sensitivity stage"
  - phase: 09-17
    provides: "register_model --ablation-run/--deployed binding (protocol sha, deployed variant, comparisons.json)"
  - phase: 09-11
    provides: "runner.variant_context and the training.ablation block merged by run_refit"
  - phase: 09-12
    provides: "nested variants/<V> and refit/<V> run references"
  - phase: 09-02
    provides: "INFERENCE_PIPELINE_VERSION 1.1.0 (the refit and freeze stages need it)"
provides:
  - "refit_model.refit_from_cv_run: the one refit core (Phase 7 CLI and Phase 9 stage), RECIPE_KEYS gains dual_path"
  - "run_ablation --stage refit (V1-V5, --dry-run E preview) and --stage freeze (refit/frozen_set.json, refit-set/1.0 + .sha256)"
  - "reason code frozen_set_mismatch (exit 3); refit stage stops on exit 9"
affects: [09-03, 09-23, 09-26, 09-27, Phase 16]

actuals:
  tokens: 16700
  tasks: 3
  commits: 4

tech-stack:
  added: []
  patterns:
    - "one refit implementation: a context_hook and a held lease turn the Phase 7 CLI core into the Phase 9 per-variant refit"
    - "pre-lease checks for every variant to refit (CV run, rule, E, temperature bound) so no GPU session is taken for a stage bound to stop"
    - "a frozen set is a pure function of its inputs (sorted keys, newest refit manifest timestamp, no wall clock)"

key-files:
  created: []
  modified:
    - experiments/refit_model.py
    - experiments/run_ablation.py
    - experiments/tests/test_ablation.py

key-decisions:
  - "Q1 option a: refit_model._run body factored into refit_from_cv_run(cfg, cfg_path, cv_run_dir, *, model_id, model_version, lease_cfg, run_dir, run_id, cfg_bytes, context_hook, held_lease, session_held, log); the CLI only parses arguments and prints the returned summary"
  - "the recipe check compares against yaml.safe_load(cfg_bytes) when cfg_bytes is given, so the run-level training.device (dropped from variant_bytes, D-29) never counts as a recipe difference"
  - "session_held flag beside held_lease: a lease-less (not required) caller session still means 'do not open another one'; the manifest gpu_lease mode is held_by_caller"
  - "--stage all stays preflight-only: the user-approved registrations sit between refit and freeze, so a chained all cannot be complete"
  - "frozen set created_at is the newest refit-run manifest timestamp (not the wall clock) so a rewrite of the same inputs is byte-identical (D-36)"
  - "freeze requires a valid model_card.json for V1-V5 (registered by register_model.py), not only a checkpoint.json"

patterns-established:
  - "Refusals of a stage carry the D-45 {error, reason, message} shape and are recorded in the run manifest under the stage's own block"

requirements-completed: []

coverage:
  - id: D1
    description: "refit_from_cv_run factored out of refit_model; the Phase 7 CLI behaves as before and V4 refits through it with its variant context"
    requirement: FUS-04
    verification:
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_refit_stage_v4_through_shared_core"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_refit_register.py (47 tests, unchanged)"
        status: pass
    human_judgment: false
  - id: D2
    description: "--stage refit refuses V0, pipeline 1.0.0 and an at-bound temperature before any lease, stops at the first exit-9 guard refusal and previews E before the GPU is taken"
    requirement: FUS-04
    verification:
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_refit_stage_refuses_v0"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_refit_stage_refuses_pipeline_1_0_0"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_refit_guard_refusal_stops_stage_exit_9"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_refit_dry_run_prints_e_preview"
        status: pass
    human_judgment: false
  - id: D3
    description: "--stage freeze writes refit/frozen_set.json (refit-set/1.0) listing only registered, sha-matched checkpoints with the test_set_sha256 lock key, deployed variant from the protocol"
    requirement: FUS-04
    verification:
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_refit_register_freeze_from_protocol"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_freeze_refuses_unregistered_member_or_sha_mismatch"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_freeze_records_test_set_sha256_and_rechecks_lock"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_frozen_set_bytes_stable"
        status: pass
    human_judgment: false
  - id: D4
    description: "The refit rule itself (E, guard thresholds, calibration approximation) is the pre-registered protocol-v3 rule; this plan changes none of it and no real refit or registration ran"
    requirement: FUS-04
    verification: []
    human_judgment: true
    rationale: "Real V1-V5 refits and registrations are 09-26/09-03 behind user checkpoints; synthetic tests prove the plumbing only"

duration: 52min
completed: 2026-10-18
status: complete
---

# Phase 9 Plan 22: Refit stage and frozen set Summary

**refit_from_cv_run (one refit core for the Phase 7 CLI and Phase 9) with `--stage refit` for V1-V5 under the protocol-v3 rule (guard stop on exit 9, E preview) and `--stage freeze` writing the byte-stable `refit-set/1.0` frozen set of registered checkpoints**

## Performance

- **Duration:** 52 min
- **Started:** 2026-10-18T13:09:40Z
- **Completed:** 2026-10-18T14:01:48Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 3 (plus the `.planning` close-out files)

## Accomplishments

- `refit_model.py`: the `_run` body became `refit_from_cv_run(...)` (Open Question 1, option a). `cfg_bytes` goes to `load_cv_inputs` and to the recipe check, `context_hook(ctx)` runs right after the context is built, `held_lease`/`session_held` skip opening a second session. `RECIPE_KEYS` gained `dual_path`. `epochs_from_cv_run` and `check_temperature_not_at_bound` are shared with the stage and its preview. The 47 Phase 7 refit/register tests pass unchanged.
- `run_ablation --stage refit`: V1-V5 only (`--variants V0` exits 2), one GPU session for the invocation, each variant through `refit_from_cv_run` with a `variant_context` hook (the very context its CV units used), D-26 model id, `refit/<V>` run dir, E = lower median of that variant's CV best epochs, calibration from `variants/<V>/calibration/temperature.json`. A refused guard exits 9 `refit_uninformative`, keeps the run dir, is not registrable and stops before the next variant. `--dry-run` prints `{E, best_epochs_sorted, guard, temperature_at_bound}` per variant and takes no lease.
- `run_ablation --stage freeze`: writes `refit/frozen_set.json` (schema `refit-set/1.0`) and `.sha256` only after checking each V1-V5 registry entry (checkpoint.json full weights sha equals the refit checkpoint's, valid model card) and V0 against `run_manifest.v0_reference` (exit 3 `frozen_set_mismatch`), re-reading the lock under `test_set_sha256` (exit 4), and the deployed variant from the protocol.
- 12 new tests; experiments suite 599 passed, src/ai 1728 passed + 1 skipped.

## Task Commits

1. **Task 1: Factor the refit core and refit V4 through it (tracer)** - `01f5065` (feat)
2. **Task 2: --stage freeze (TDD)** - RED `ab3c173` (test), GREEN `3f11f6a` (feat)
3. **Task 3: Refit stage refusals and the E preview** - `a2e3dab` (test, with the pre-lease checks and `reason` key it exposed)

**Plan metadata:** the docs commit that carries this file.

Tracer gate auto-approved (user policy: auto-approve if green): after `01f5065` the tracer `<verify>` (`pytest tests/test_refit_register.py tests/test_ablation.py -k refit`) was re-run end to end, 49 passed.

## Files Created/Modified

- `experiments/refit_model.py` - refit core factored out; `dual_path` in RECIPE_KEYS; shared helpers
- `experiments/run_ablation.py` - `run_refit_stage`, `run_freeze_stage`, `write_frozen_set`, constants, dispatch, docstring
- `experiments/tests/test_ablation.py` - 12 tests, the V3-deployed registered-chain fixture

## Decisions Made

See `key-decisions` above. Notes worth keeping:

- **Why the held-lease signature grew `session_held`:** with `held_lease` alone, a caller whose lease is not required (CPU) would make the core open its own session. The flag says "the caller owns the session" independent of the lease.
- **Freeze determinism:** D-36 wants identical bytes for identical inputs, so `created_at` cannot be the wall clock. It records when the newest member was made.
- **`--stage all`** was left preflight-only (no plan text requires the chain, and registration is the user's step).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] The recipe check compared a cfg with `training.device` against a CV copy without it**
- **Found during:** Task 1
- **Issue:** `variant_bytes` drops `training.device` (run-level override, D-29), so `check_cv_run_config(cfg, cv_run)` would have reported `training` as different for every materialised variant.
- **Fix:** when `cfg_bytes` is passed, the recipe is compared against `yaml.safe_load(cfg_bytes)`.
- **Files modified:** `experiments/refit_model.py` (`check_cv_run_config` optional `recipe_cfg`)
- **Verification:** tracer test; Phase 7 refit tests unchanged
- **Committed in:** `01f5065`

**2. [Rule 2 - Missing critical] Pre-lease refusals for every variant, and the D-45 `reason` key**
- **Found during:** Task 3 (the at-bound and exit-9 tests)
- **Issue:** the stage opened its one GPU session before the per-variant checks, so a bound-to-stop stage (at-bound temperature, no v3 rule) would hold the lease first; exit-9 payloads lacked the `reason` key every other ablation refusal has.
- **Fix:** `_refit_prechecks` runs the CV-run, rule/E and temperature checks for every variant to refit before `_open_session`; stage failures re-raise with `reason` and are recorded in the manifest `refit` block.
- **Files modified:** `experiments/run_ablation.py`, `experiments/refit_model.py`
- **Verification:** `test_refit_stage_refuses_an_at_bound_temperature`, `test_refit_guard_refusal_stops_stage_exit_9`
- **Committed in:** `a2e3dab`

**3. [Rule 3 - Blocking] Synthetic test world needs a usable pooled temperature and a documented task**
- **Found during:** Tasks 1-2
- **Issue:** the 3-epoch synthetic OOF logits carry no signal, so the pooled T of V1-V4 really is at its fitting bound (T = e^3) and the pre-registered refit correctly refuses it; model-card building needs the task's public dataset block.
- **Fix (tests only):** `unbound_temperature` doctors the copy's `temperature.json` before the refit (the contract copies it and registration re-binds it); `document_task` reuses `test_refit_register._document_task`. The refusal itself is tested on the natural at-bound V4.
- **Files modified:** `experiments/tests/test_ablation.py`
- **Committed in:** `01f5065`, `ab3c173`

**4. [Test technique] The exit-9 test substitutes the guard thresholds instead of building an IMPOSSIBLE_GUARD world**
- The plan describes "a world whose v3 block uses IMPOSSIBLE_GUARD". `run_ablation_world` has no guard parameter and `site_cohort_fixtures.py` is not in this plan's files, so the test wraps `refit_model.evaluate_refit_guard` to judge with `IMPOSSIBLE_GUARD`. The exit-9 path, the kept run dir, the manifest status and the stage stop are the real code; only the threshold source differs.

---

**Total deviations:** 4 (1 bug, 1 missing critical, 1 blocking, 1 test technique)
**Impact on plan:** all changes are inside the plan's three files; no scope creep.

## Issues Encountered

None beyond the deviations. Pre-existing ruff findings (`I001`, `RUF100`, `RUF059`) in the three files were left alone.

## Known Stubs

None.

## Threat Flags

None. T-09-82 (dual_path in RECIPE_KEYS, exit 3), T-09-83 (registry entry plus full sha, exit 3), T-09-84 (lock re-read, exit 4), T-09-85 (guard, exit 9 stops the stage, evidence not registrable) and T-09-86 (registry:/run: refs, privacy gate) are mitigated and tested.

## User Setup Required

None - no external service configuration required.

## Verification

- `experiments` suite: 599 passed (587 before, +12). `src/ai`: 1728 passed, 1 skipped. Backend not run: nothing it reads changed (all edits are under `experiments/`).
- GPU lease was free before the suites; no CUDA was used.
- `data/models` and `experiments/runs` (161 files) are byte-identical before and after (sha256 compared); the registered V0 model and card are untouched.
- Acceptance greps: `def refit_from_cv_run` 1, `"dual_path"` 1, `frozen_set_mismatch` 5, `refit-set/1.0` 3.

## Next Phase Readiness

- 09-03 (the real freeze) and 09-26/09-27 can call `--stage refit`, register with `register_model.py --ablation-run <run> [--deployed]`, then `--stage freeze --resume <run>`. The real V1-V5 refits and registrations remain behind their user checkpoints; the freeze is one-way for the real set.
- Note for those plans: the real cohort's pooled temperatures must not be at the bound, or the refit refuses (exit 2) before the lease.

## Self-Check: PASSED

- Files: `experiments/refit_model.py`, `experiments/run_ablation.py`, `experiments/tests/test_ablation.py` found.
- Commits: `01f5065`, `ab3c173`, `3f11f6a`, `a2e3dab` found in git log.

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Completed: 2026-10-18*
