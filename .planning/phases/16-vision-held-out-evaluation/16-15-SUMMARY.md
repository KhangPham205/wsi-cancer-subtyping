---
phase: 16-vision-held-out-evaluation
plan: 15
subsystem: evaluation
tags: [seed-refits, freeze, access-set, subject-sha256, derived-recipes, gpu-session, budget-rule, d-05, d-06, d-08, d-09, d-23]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "evaluate_test.py preflight parts 1 and 2 (HeldoutInputs, enumerate_members, Member, check_leakage, check_lock_state, _write_stage_manifest, _fail; 16-11, 16-13), run_ablation.refit_variant_with_seed (16-07), the synthetic held-out world and its fixtures (16-08)"
  - phase: 09-fusion-ablation
    provides: "refit/frozen_set.json, the analysed ablation run, refit/V4/report.json (epoch_seconds, history) and the ablation run manifest (config path, overrides.device)"
  - phase: 05-evaluation-libraries
    provides: "test_lock.subject_sha256 and canonical_json, TestLock (read only here), wsi_ai.runtime.gpu_session (gpu_session, GPU_BUSY_EXIT_CODE)"
provides:
  - "evaluate_test --stage seed-refits: two V4 seed refits (3337, 3338) on split.refit through run_ablation.refit_variant_with_seed into aux/seed_refits/V4_seed<s>/ (checkpoint tcga_nsclc_aux_v4_seed<s>, seed_refit.json), one gpu_session for cuda, the D-08 budget rule and the enabled-false skip"
  - "evaluate_test --stage freeze: test/test_access_set.json (heldout-access-set/1.0) written once, with members, aliases, 20 derived recipes and the canonical-JSON subject sha"
  - "evaluate_test.ACCESS_SET_SCHEMA, build_access_set, access_subject, derived_recipes, run_freeze_stage, run_seed_refits_stage, seed_refit_plan, SeedRefitPlan, seed_refit_budget, phase9_refit_seconds, SEED_SKIP_MESSAGE"
  - "run manifest keys freeze, subject_sha256, evv02_partial and seed_refits; stage manifests now carry plan_git_check, test_lock, device and prior_test_inferences forward"
  - "run_ablation.refit_variant_with_seed(..., device=None): an optional device override (default unchanged)"
affects: [16-17 run (unlock), 16-21 attention, 16-23 card update, 16-26 real preflight, 16-27 real seed refits and freeze]

actuals:
  tokens: 15300
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Stage prelude: _open_stage requires a passing preflight.json of the same plan in --run-dir, re-runs the git, protocol, inputs and read-only lock checks, and every later stage records its last failure in the run manifest"
    - "Access set is a pure document: build_access_set returns the D-06 mapping, access_subject drops created_at, subject_sha256 comes from test_lock, and the stage only adds created_at and writes it once"
    - "Budget rule as a pure function (seed_refit_budget) fed by the Phase 9 report; the skip is recorded as a deviations[] entry plus evv02_partial, by the seed-refits stage or, for enabled false, also by freeze (deduplicated)"
    - "GPU discipline: one gpu_session for every refit of the stage, opened only when something must be trained; GpuBusyError becomes exit GPU_BUSY_EXIT_CODE gpu_busy and no refit helper is called"

key-files:
  created: []
  modified:
    - experiments/evaluate_test.py
    - experiments/tests/test_evaluate_test.py
    - experiments/run_ablation.py

key-decisions:
  - "The access set holds exactly the D-06 fields plus the schema key; the TestLock subject is that mapping without created_at, so the 'derived' scheme (cumulative stages, seed + stage index) is described by the recipe ids and RECIPE_SCHEME in the preflight, not by an extra key"
  - "freeze refuses (exit 3 frozen_set_mismatch) when the plan asks for seed refits that are not on disk, unless the manifest records evv02_partial true; a plan with enabled false needs no seed member and freeze records that deviation itself (idempotent) so it can never be forgotten"
  - "The budget rule projects len(seeds) x (epoch_seconds x len(history)) of refit/<V>/report.json against max_hours x 3600, strict greater-than; an unreadable Phase 9 report fails closed with exit 2 config_invalid"
  - "The ablation config for the refit helper is the file the Phase 9 run manifest recorded (config.path), accepted only when its bytes equal the recorded sha and the run directory copy"
  - "--device overrides the Phase 9 manifest device through a new optional device keyword of refit_variant_with_seed, so the lease and the training device cannot disagree"
  - "A seed-refit directory without a completed run exits 2 outputs_exist_without_rerun before anything is trained; a completed one is reused (status resumed) and never retrained"

patterns-established:
  - "A later stage that rewrites the held-out manifest adds its own keys through extra and relies on _CARRIED_MANIFEST_KEYS for the earlier ones; 16-17 and 16-21 extend that tuple with the keys they own"
  - "Tests that need a Phase 9 refit time set epoch_seconds in the tmp world's refit/V4/report.json (set_phase9_refit_seconds), because a synthetic refit takes milliseconds"

requirements-completed: [EVV-01, EVV-02]

coverage:
  - id: D1
    description: "freeze writes test/test_access_set.json once with the D-06 fields: 6 frozen members, the V0 and V4 fold models, registered models as aliases of their frozen member, deployed_member_id frozen:V4, every checkpoint fully loaded with its weights SHA verified"
    requirement: EVV-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_freeze_writes_access_set_with_20_recipes_and_subject_sha"
        status: pass
    human_judgment: false
  - id: D2
    description: "derived holds the 20 recipes rand:<parent>:<stage>:<seed> (frozen:V0 and frozen:V4, attention_uv and instance_encoder, seeds 1337..1341); subject_sha256 equals test_lock.subject_sha256 of the access set without created_at and the sha256 of its canonical JSON, and is in the manifest freeze record"
    requirement: EVV-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_freeze_writes_access_set_with_20_recipes_and_subject_sha"
        status: pass
    human_judgment: false
  - id: D3
    description: "freeze refusals and lock discipline: an existing access set (exit 2 outputs_exist_without_rerun), a missing or corrupted member (exit 3), a synthetic member in real mode (exit 4), a missing planned seed refit (exit 3), no passing preflight (exit 2); acquire is never called and the lock file stays absent"
    requirement: EVV-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_freeze_refuses_overwrite"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_freeze_refuses_missing_member_exit_3"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_freeze_leaves_lock_untouched"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_freeze_requires_the_planned_seed_refits_exit_3"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_freeze_synthetic_member_in_real_mode_exit_4"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_freeze_needs_a_passing_preflight_of_the_same_plan_exit_2"
        status: pass
    human_judgment: false
  - id: D4
    description: "seed-refits trains V4 with seeds 3337 and 3338 on split.refit only: other weights than frozen:V4 and than each other, the frozen:V4 temperature, seed_refit.json with the calibration note and test_ids_absent true, never registered, listed by the following freeze as role seed; a completed refit is reused and a stub directory refused"
    requirement: EVV-02
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_seed_refit_changes_weights_default_seed_unchanged"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_seed_refits_resume_does_not_retrain_and_refuses_a_stub"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_seed_refit_temperature_must_equal_frozen_v4_exit_3"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_seed_refits_need_a_preflight_and_take_only_their_flags"
        status: pass
    human_judgment: false
  - id: D5
    description: "Budget rule and the user's skip: max_hours 0.0001 and enabled false each skip both refits, add 'seed stability not run; fold stability only' to deviations[], set evv02_partial true and the freeze lists no seed member; at the measured cost of about 6 minutes per refit the 3 h budget does not trigger and exactly the limit is inside it"
    requirement: EVV-02
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_seed_refits_budget_skip_records_deviation"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_evaluate_test.py#test_seed_refit_budget_rule_at_the_measured_cost"
        status: pass
    human_judgment: false
  - id: D6
    description: "GPU discipline: --device cuda holds one gpu_session for both refits and passes its lease to the one refit helper; a busy GPU exits 5 gpu_busy with no aux checkpoint and no training; GPU_BUSY_EXIT_CODE is imported from wsi_ai.runtime.gpu_session"
    requirement: EVV-02
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_seed_refits_gpu_busy_exit_5_no_cpu_fallback"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_seed_refits_one_session_for_both_refits_on_the_requested_device"
        status: pass
    human_judgment: false
  - id: D7
    description: "Behaviour on the real data and hardware: the real V4 seed refits on the real split.refit with the real ablation config, the measured refit time against the budget, and the real freeze of the 6 frozen, 30 fold and 2 seed members"
    requirement: EVV-02
    verification: []
    human_judgment: true
    rationale: "Every test runs on the synthetic world under tmp; the first real seed-refits and freeze runs are the user-approved plan 16-27, which this plan must not run."

duration: 27min
completed: 2026-10-20
status: complete
---

# Phase 16 Plan 15: seed refits and freeze stages Summary

**`evaluate_test.py --stage seed-refits` (two auxiliary V4 refits on the development data, budget rule, one GPU session, exit 5 gpu_busy) and `--stage freeze` (the write-once `heldout-access-set/1.0` file with members, registry aliases, 20 derived recipes and the canonical-JSON subject sha), neither of which touches the lock**

## Performance

- **Duration:** 27 min
- **Started:** 2026-10-20T20:37:26Z
- **Completed:** 2026-10-20T21:04:19Z
- **Tasks:** 2 (1 tracer, 1 TDD)
- **Files modified:** 3

## Accomplishments

- `--stage freeze --run-dir RUN`: needs a passing preflight of the same plan, re-runs the D-38 gates, `enumerate_members` and `check_leakage` (seed members included), fully `load_checkpoint`s every member, scans the document with the sanitisation profile and writes `test/test_access_set.json` once. The document holds the D-06 fields and the schema; the subject is the document without `created_at`, hashed by `test_lock.subject_sha256` and recorded in the manifest (`freeze`, `subject_sha256`).
- `derived_recipes` freezes the 20 recipes `rand:<parent>:<stage>:<seed>` from the plan's attention block, so no stage or seed can be added after the freeze. Registered models are `aliases` of their frozen member, never members.
- `--stage seed-refits --run-dir RUN`: two V4 refits (3337, 3338) through the one refit helper into `aux/seed_refits/V4_seed<s>/`, each with `seed_refit.json` (frozen:V4 temperature asserted, calibration note, `test_ids_absent` true) and never registered. The budget rule (`len(seeds) x refit seconds > max_hours x 3600`) and `enabled: false` skip both refits, record `seed stability not run; fold stability only` and `evv02_partial`. With cuda one `gpu_session` is held for both refits; a busy GPU exits 5 `gpu_busy` before anything is trained.
- Verified on the synthetic world: 45 tests in `test_evaluate_test.py` (15 new), experiments suite 740 passed, `data/eval_locks/` still absent, `git status --porcelain data/ experiments/runs/` empty.

## Task Commits

1. **Task 1 (tracer): freeze writes the hashed access set** - `32ed1f1` (feat). The tracer feedback gate re-ran `-k freeze` (7 passed) before the expansion task.
2. **Task 2 (TDD): seed refits, budget rule and GPU discipline**
   - RED - `43c64a8` (test): 8 failed (`--stage` had no `seed-refits` choice and `seed_refit_budget` did not exist); the freeze test that needs the planned seeds already passed from Task 1.
   - GREEN - `92ab635` (feat): all pass; no refactor commit.

**Plan metadata:** the docs(16-15) commits that hold this file, STATE.md and ROADMAP.md.

## Files Created/Modified

- `experiments/evaluate_test.py` - `ACCESS_SET_SCHEMA`, `build_access_set`, `access_subject`, `derived_recipes`, `run_freeze_stage`, `run_seed_refits_stage`, `seed_refit_plan`, `seed_refit_budget`, `phase9_refit_seconds`, the stage prelude, the `seed-refits` and `freeze` stage flags, and manifest carry-forward
- `experiments/tests/test_evaluate_test.py` - 15 new tests (7 for freeze, 8 for the seed refits)
- `experiments/run_ablation.py` - optional `device` keyword of `refit_variant_with_seed` (default behaviour unchanged)

## Decisions Made

See `key-decisions`. In short: the access set is the D-06 fields plus the schema key; freeze refuses a missing planned seed refit unless EVV-02 is recorded partial; the budget reads the Phase 9 report and fails closed; the refit helper takes the ablation config the Phase 9 manifest recorded; `--device` overrides the manifest device end to end.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing critical] freeze must not silently drop the seed members**
- **Found during:** Task 1
- **Issue:** the plan makes seed members optional in `enumerate_members` and only says freeze refuses "a missing member". A freeze before `--stage seed-refits` would write an access set without the seed members, and adding them after the unlock is a second access (T-16-45).
- **Fix:** `_check_seed_members`: with `seed_refits.enabled` true and a planned seed not on disk, freeze exits 3 `frozen_set_mismatch` unless the manifest records `evv02_partial` (the budget skip). With `enabled: false`, freeze records the D-08 deviation and `evv02_partial` itself (deduplicated against the seed-refits entry), so the skip cannot be forgotten.
- **Files modified:** `experiments/evaluate_test.py`, `experiments/tests/test_evaluate_test.py`
- **Verification:** `test_freeze_requires_the_planned_seed_refits_exit_3`, `test_freeze_writes_access_set_with_20_recipes_and_subject_sha` (disabled plan), `test_seed_refits_budget_skip_records_deviation`
- **Committed in:** `32ed1f1`

**2. [Rule 1 - Bug] Stage rewrites dropped earlier manifest keys**
- **Found during:** Task 1
- **Issue:** `_write_stage_manifest` (16-11) rewrites `run_manifest.json` whole and carried forward only deviations, test access, stage seconds, models and the run start. `prior_test_inferences` (the D-04 disclosure the report reads), `test_lock`, `plan_git_check` and `device` written by the preflight would have been lost by the first later stage.
- **Fix:** `_CARRIED_MANIFEST_KEYS` (those four plus `seed_refits`, `evv02_partial`, `freeze`) are copied from the prior manifest unless the stage passes the key itself; `last_failure` is not carried, so a successful stage clears it.
- **Files modified:** `experiments/evaluate_test.py`
- **Verification:** asserted in `test_freeze_writes_access_set_with_20_recipes_and_subject_sha` and `test_seed_refit_changes_weights_default_seed_unchanged`
- **Committed in:** `32ed1f1`

**3. [Rule 3 - Blocking, file outside the plan] `--device` could not override the Phase 9 device**
- **Found during:** Task 2
- **Issue:** the plan says the device comes from the Phase 9 run manifest "unless `--device` overrides it" and the gpu_busy test passes `--device cuda`, but `refit_variant_with_seed` (16-07) reads the device only from the manifest. Opening a cuda session for a refit that trains on cpu would make the lease and the device disagree.
- **Fix:** one optional keyword `device: str | None = None` on `refit_variant_with_seed` (`device or manifest device or "cpu"`); every existing call is unchanged.
- **Files modified:** `experiments/run_ablation.py` (not in the plan's `files_modified`)
- **Verification:** `test_seed_refits_one_session_for_both_refits_on_the_requested_device`; the 16-07 test `test_refit_variant_with_seed_produces_aux_checkpoint` still passes
- **Committed in:** `92ab635`

**4. [Rule 2 - Missing critical] Guards the plan implies but does not list**
- **Found during:** Task 2
- **Issue:** a stage in a run directory that is not a passing preflight of the same plan, a refit directory left half written, a temperature that differs from frozen:V4's and a seed refit without `test_ids_absent` would each corrupt the access set or the leakage proof.
- **Fix:** `_open_stage` (passing preflight of this plan, honesty mode equal to the preflight's, exit 2), a stub directory exits 2 `outputs_exist_without_rerun` before any training, a completed one is reused, and `_seed_refit_record` asserts the recorded seed, the frozen temperature (exit 3) and `test_ids_absent` (exit 3 `leakage_detected`).
- **Files modified:** `experiments/evaluate_test.py`, `experiments/tests/test_evaluate_test.py`
- **Verification:** `test_seed_refits_resume_does_not_retrain_and_refuses_a_stub`, `test_seed_refit_temperature_must_equal_frozen_v4_exit_3`, `test_seed_refits_need_a_preflight_and_take_only_their_flags`, `test_freeze_needs_a_passing_preflight_of_the_same_plan_exit_2`
- **Committed in:** `32ed1f1`, `92ab635`

**5. [Process note - test counts]** The plan names 4 freeze tests and 3 seed tests; 7 and 8 were written (the extra ones cover the items above and the pure budget rule). The tests build their expected member counts from `world.n_repeats` and `world.n_folds` (the synthetic world has 3 repeat x fold units per variant, so 18 members before seeds), not from the real plan's 30 fold models.

**6. [Process note - budget input]** The budget is read from `refit/<V>/report.json` (`epoch_seconds` x epochs), as the plan says. A synthetic refit takes milliseconds, so the budget test sets `epoch_seconds` in its tmp world's report instead of depending on timing.

**7. [Process note - read-only git stash calls]** Two `git stash list` calls were made while checking the working tree. They only list; no stash was created, pushed or popped and the other session's files were not touched.

---

**Total deviations:** 4 auto-fixed (2 Rule 2, 1 Rule 1, 1 Rule 3) plus 3 process notes
**Impact on plan:** The Rule 2 and Rule 1 items protect the single access (no silent omission, no lost disclosure). The one out-of-plan file change is an additive keyword with its default pinned by the existing 16-07 test. No scope creep: no `src/ai` file was touched.

## Issues Encountered

- A first version of the member-count assertions used the real plan's numbers (36 fold members); the synthetic world has fewer folds, so the tests now derive the counts from the world.
- Ruff reports the import-order finding I001 and three RUF059 warnings in `test_evaluate_test.py` and I001 in `evaluate_test.py`; they follow the existing import style of both files (found before this plan) and were left as they were.

## Known Stubs

None. Nothing in `evaluate_test.py` returns placeholder data. `seed_refits.members` in the manifest is empty only when the refits were skipped by the budget rule or the plan.

## Threat Flags

None. T-16-45 (a member or recipe added after the freeze: the access set is written once, 20 recipes and the subject sha recorded, missing planned seeds refused), T-16-46 (seed refits on test slides: `split.refit` only, `test_ids_absent` asserted, leakage check over the seed members at freeze, aux-only run dirs), T-16-47 (silent CPU fallback: one `gpu_session`, exit 5 test) and T-16-48 (corrupt member: full `load_checkpoint` at freeze, exit 3) are mitigated as planned. The real held-out test was not touched: no lock acquired, `data/eval_locks/` absent, no real stage run.

## Hand-offs

- 16-17 (run): read the subject from `test/test_access_set.json` with `access_subject(document)`; never rebuild it. The manifest carries `freeze.{file, sha256, subject_sha256, n_members, n_seed, n_derived}`, `subject_sha256` and `evv02_partial`. A stage that rewrites the manifest keeps the earlier keys through `_CARRIED_MANIFEST_KEYS`; extend that tuple with the keys `run` and `attention` add.
- 16-21 (attention): seed members are `seed:V4:<s>` with the checkpoint under `aux/seed_refits/V4_seed<s>/checkpoint/tcga_nsclc_aux_v4_seed<s>/`; `evv02_partial` true means no seed members exist and seed stability is not computed.
- 16-26 and 16-27 (real data): `--stage seed-refits` and `--stage freeze` need `--run-dir` of a passing real preflight and no `--device` for freeze. The real seed refit needs the ablation config recorded by the Phase 9 manifest (`experiments/configs/ablation_table5.yaml`) unchanged and git-clean (`check_preregistration("refit")`), and about 6 minutes per refit on cpu; if the user chooses to skip it, set `seed_refits.enabled: false` in the plan before the real preflight, which records the deviation and EVV-02 as partial.
- Docs: `experiments/README.md` and `docs/DEV_GUIDE.md` do not describe the two stages yet; that belongs to the docs plan (16-25).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 16-16 (same wave) and 16-17: the access set is writable, hashed and complete, and the seed refits exist or are a recorded deviation before the freeze.
- The held-out test is unspent: `data/eval_locks/` does not exist and `git status --porcelain data/ experiments/runs/` is empty after the experiments suite.

## Test Counts

- `experiments/tests/test_evaluate_test.py`: 45 passed (30 before, 15 new).
- Full experiments suite: 740 passed in 13 min 36 s (725 after 16-13 plus 15). The `src/ai` suite was not run: no `src/ai` file was touched.
- `experiments/tests/test_ablation.py -k refit_variant_with_seed`: 1 passed (the helper I extended).

## Self-Check: PASSED

- Files: `experiments/evaluate_test.py`, `experiments/tests/test_evaluate_test.py` and `experiments/run_ablation.py` exist; `grep -c 'ACCESS_SET_SCHEMA = "heldout-access-set/1.0"'` 1, `def run_freeze_stage` 1, `def run_seed_refits_stage` 1, `refit_variant_with_seed(` 1, `GPU_BUSY_EXIT_CODE` 3.
- Commits: `32ed1f1`, `43c64a8`, `92ab635` are in `git log`.
- TDD gates: Task 2 has a `test(16-15)` commit (`43c64a8`) before its `feat(16-15)` commit (`92ab635`); Task 1 is a tracer (single feat commit).
- Real state: `data/eval_locks/` absent; `git status --porcelain data/ experiments/runs/` empty.

---
*Phase: 16-vision-held-out-evaluation*
*Completed: 2026-10-20*
