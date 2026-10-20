---
phase: 16-vision-held-out-evaluation
plan: 13
subsystem: evaluation
tags: [preflight, access-set-members, leakage, prior-peeks, coverage, parity-gate, sanitisation, recipe-dry-check, d-03, d-04, d-05, d-11, d-13, d-14, d-38, xr-12, xr-17]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "evaluate_test.py preflight part 1 (HeldoutInputs, load_heldout_inputs, run_preflight_stage, _fail, _write_stage_manifest; 16-11), batch_predict.predict_member / resolve_member_bags / BagResolutionError (16-06), attention_probes.randomize_cascade and attention_checks.CASCADE_STAGES semantics (16-04), the synthetic held-out world and its fixtures (16-08)"
  - phase: 10-explainability-screening-output-ui
    provides: "the XAI-06 attention library (attention_probes.randomize_cascade, attention_for_bag), 10-03 hard gate"
  - phase: 08-feature-extraction-encoders
    provides: "cohort_batch.verify_cohort_features (torch-free N/N coverage check)"
  - phase: 09-fusion-ablation
    provides: "refit/frozen_set.json, the fold checkpoints under variants/<V>/cv/ and the refit run directories"
provides:
  - "evaluate_test.Member and enumerate_members: frozen:V0..V5, fold:V0/V4:r<r>f<k>, seed:V4:<s> and registered:<model_id> aliases, with the D-05 weights, contract and temperature checks"
  - "evaluate_test.check_leakage: training and inner-validation ids derived from each member's recorded provenance, cv_split_sha256 pin and test_ids_absent of every source run"
  - "evaluate_test.check_coverage: verify_cohort_features on the test rows only, preflight_coverage.json, exit 6 missing_test_features / misaligned_features"
  - "evaluate_test.scan_prior_test_inferences, run_manifest.prior_test_inferences and preflight.json.disclosure"
  - "evaluate_test.build_metadata_records and sanitisation_dry_run (exit 3 sanitisation_failed before any lock access)"
  - "evaluate_test.check_parity (parity.json, 1e-3 inclusive, plan device) and recipe_dry_check (every plan level of V0 and V4 through randomize_cascade)"
  - "preflight.json keys members, leakage, disclosure, recipe_dry_check, real_data_gates.phase8_test_caches; files preflight_coverage.json and parity.json"
affects: [16-15 seed-refits and freeze, 16-17 run, 16-21 attention, 16-26 real preflight, 16-27 report]

actuals:
  tokens: 20400
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "Partial-results ledger: every preflight section appends to an extras dict (members, leakage, disclosure) that is written even when a later check fails, so a failing preflight keeps what it had verified, counts and ids of models only"
    - "Device context: _inference_device yields 'cpu' (no lease) or a ResolvedDevice obtained under gpu_session; a GpuBusyError is exit 5 and there is no CPU fallback"
    - "Test-slide caches in the synthetic world are installed by the test helper install_test_caches (real patch manifest plus one cache per encoder under the pinned extraction id)"

key-files:
  created: []
  modified:
    - experiments/evaluate_test.py
    - experiments/tests/test_evaluate_test.py

key-decisions:
  - "Source runs of a member are the ablation run, the refit run named by the frozen entry's refit_run_ref, the run named by training.cv.cv_run_id (an ablation variant run for <ablation id>__v<k>, else a runs-dir run) and, for a seed refit, its own aux/seed_refits/V4_seed<s> directory; every one must hold run_manifest.test_ids_absent true"
  - "A refit checkpoint's recorded train_n and inner_val_n must equal the pinned split.refit sizes, otherwise leakage_detected (a consistency check on top of the plan's id derivation)"
  - "Encoder identities for the coverage check come from the members' own contracts; two identities for one encoder id exit 3 frozen_set_mismatch"
  - "When test caches are both missing and misaligned the exit reason is misaligned_features (the verify_cohort_features rule); both counts are in the message and the file"
  - "The deployed member id is the literal frozen:V4 of D-05; a registered deployed model that aliases another frozen member, or none, exits 3"
  - "The parity reference is the first development slide (sorted) with a completed result of exactly the deployed weights, proven by compute_inference_id(bag_feature_key, model_id, weights_sha256) == inference_id; otherwise the app path runs in process on the first development slide"
  - "The inclusive tolerance treats float noise at exactly the boundary (1e-9 relative) as equal, so a difference of exactly 1e-3 passes and 2e-3 does not"
  - "The effective inference device is --device if given, else the plan's inference.device; cuda runs parity and the recipe check under gpu_session(mode='on')"

patterns-established:
  - "Tests that pass the whole preflight in the synthetic world call prepare(), which installs real test-slide caches and a stored development-slide app result; a test that needs the in-process app path passes app_result=False and replaces evaluate_test.run_slide_inference"

requirements-completed: [EVV-01, EVV-02]

coverage:
  - id: D1
    description: "Access-set members: frozen V0..V5, fold V0/V4 models (plan lists pinned to the split), seed refits when present and registered aliases by full weights sha; frozen weights, contract and temperature equal the frozen set; the registered deployed model must alias frozen:V4; a synthetic member outside fixture mode exits 4"
    requirement: EVV-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_preflight_records_members_and_leakage"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_evaluate_test.py#test_deployed_registered_must_alias_frozen_v4_exit_3"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_registered_model_not_in_frozen_set_exit_3"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_fold_models_pin_must_equal_the_split"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_synthetic_member_in_real_run_exit_4"
        status: pass
    human_judgment: false
  - id: D2
    description: "Leakage from recorded provenance: the split pin, the training and inner-validation ids against the test ids, and test_ids_absent of every source run, with counts only in preflight.json.leakage"
    requirement: EVV-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_member_trained_on_test_slide_exit_3"
        status: pass
    human_judgment: false
  - id: D3
    description: "Test-cache coverage through verify_cohort_features on the test rows only: missing exits 6 missing_test_features, misaligned exits 6 misaligned_features, preflight_coverage.json holds slide ids and counts, Phase 8's registry file is untouched and the phase8_test_caches gate is filled"
    requirement: EVV-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_preflight_missing_test_features_exit_6"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_preflight_misaligned_extraction_exit_6"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_preflight_coverage_passes_and_fills_the_phase8_gate"
        status: pass
    human_judgment: false
  - id: D4
    description: "Prior-peek disclosure: completed trained-provenance results on test slides go to run_manifest.prior_test_inferences and preflight.json.disclosure per model, never blocking; synthetic-provenance and development-slide results are not counted"
    requirement: EVV-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_prior_test_inference_is_disclosed"
        status: pass
    human_judgment: false
  - id: D5
    description: "Output sanitisation dry run: the metadata of every (member, test slide) record is scanned before the lock and a barcode exits 3 sanitisation_failed without echoing the text"
    requirement: EVV-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_preflight_sanitisation_dry_run_blocks_a_leak"
        status: pass
    human_judgment: false
  - id: D6
    description: "Parity gate: predict_member logits of the deployed member against the stored development-slide app class_logits within 1e-3 inclusive (2e-3 exits 3), the in-process app path on the first development slide with the plan device and never auto, cuda under gpu_session with a busy GPU exiting 5"
    requirement: EVV-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_preflight_parity_gate_inclusive_tolerance"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_preflight_parity_uses_plan_device_and_dev_slide"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_preflight_cuda_busy_gpu_exits_5_without_cpu_fallback"
        status: pass
    human_judgment: false
  - id: D7
    description: "Recipe dry check: every plan level (attention_uv, instance_encoder) of frozen:V0 and frozen:V4 is instantiated through randomize_cascade and attention_for_bag on the development parity slide's bag; an unknown stage exits 2 config_invalid"
    requirement: EVV-02
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_preflight_recipe_dry_check_instantiates_every_stage"
        status: pass
    human_judgment: false
  - id: D8
    description: "Behaviour on the real data and hardware: the real run_slide_inference path on a real development slide with real encoder weights, a real GPU lease and the real registry and caches"
    requirement: EVV-01
    verification: []
    human_judgment: true
    rationale: "The synthetic world has no raw slides and no GPU, so the in-process app path and the real lease are exercised only with a recorder and a stubbed gpu_session; the first real run is the 16-26 real preflight, which the user starts."

duration: 37min
completed: 2026-10-20
status: complete
---

# Phase 16 Plan 13: evaluate_test preflight part 2 Summary

**The held-out preflight now enumerates every checkpoint that will touch the test with its registry aliases, proves from recorded provenance that none trained on a test slide, checks test-cache coverage (exit 6), discloses prior peeks, dry-runs the output sanitisation, gates on app/evaluation parity within 1e-3 and instantiates every pre-registered randomisation stage, all before any lock acquisition**

## Performance

- **Duration:** 37 min
- **Started:** 2026-10-20T19:47:00Z (from the previous plan's last commit; this run did not read a clock at start)
- **Completed:** 2026-10-20T20:24:00Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 2

## Accomplishments

- `enumerate_members` builds 6 frozen, 2 x repeats x folds fold and (when present) seed members, resolves `registry:` and `run:` references, checks each frozen member's full weights file, `weights_sha256`, `contract_sha256` and temperature against the frozen set, and turns every registry model into a `registered:<id>` alias of the frozen member with the same weights (else exit 3); the registered deployed model must alias `frozen:V4`; a synthetic member outside fixture mode exits 4.
- `check_leakage` derives each member's training and inner-validation ids from its own checkpoint (`training.refit` to `split.refit`, `training.cv.{repeat, fold}` to the pinned fold), requires the pinned `cv_split_sha256` and `test_ids_absent` true in every source run; `preflight.json.leakage` holds counts only and survives a failure.
- `check_coverage`, `scan_prior_test_inferences` and `sanitisation_dry_run` close D-11, D-04 and D-14 before the lock; `check_parity` and `recipe_dry_check` close D-13 and the D-23 dry check, with `--device cuda` under `gpu_session`.
- Verified on the synthetic world: 30 tests in `test_evaluate_test.py` (15 new), experiments suite 725 passed (710 plus 15), `data/eval_locks/` still absent and `git status --porcelain data/ experiments/runs/` empty.

## Task Commits

1. **Task 1 (tracer): members, aliases and leakage from recorded provenance** - `e7d87c2` (feat). The tracer feedback gate re-ran the plan's `-k` selection and `test_preflight_records_members_and_leakage` (pass) before the expansion tasks.
2. **Task 2 (TDD): coverage, prior-peek disclosure and the sanitisation dry run** - RED `59c5ae6` (test, 6 failed: the preflight passed where it had to refuse and the new names were missing), GREEN `3310592` (feat)
3. **Task 3 (TDD): parity gate and recipe dry check** - RED `ba29f6d` (test, failed on the missing `run_slide_inference` name), GREEN `1af421f` (feat)

**Plan metadata:** the docs(16-13) commit that holds this file, STATE.md and ROADMAP.md.

## Files Created/Modified

- `experiments/evaluate_test.py` - `Member`, `enumerate_members`, `check_leakage`, `check_coverage`, `scan_prior_test_inferences`, `build_metadata_records`, `sanitisation_dry_run`, `check_parity`, `recipe_dry_check`, `_inference_device`, the wiring in `run_preflight_stage` and the extended `preflight.json` writer
- `experiments/tests/test_evaluate_test.py` - 15 new tests and the helpers `install_test_caches`, `write_app_result`, `deployed_prediction`, `plant_result`, `load_world_inputs`; `prepare()` installs test caches and a stored app result

## Decisions Made

See `key-decisions`. In short: source runs are located from the frozen entry and the checkpoint's own `cv_run_id`; refit sizes are cross-checked; misaligned wins over missing; the parity reference is proven by its derived inference id; the inclusive 1e-3 boundary absorbs float noise; the effective device is `--device` over the plan.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] The synthetic world cannot satisfy `verify_cohort_features`**
- **Found during:** Task 2
- **Issue:** `heldout_world.py` (16-08, outside this plan's files) writes feature caches against a stand-in manifest: there is no `patch_manifest.json` under `<processed>/<slide>/<extraction id>`, and the registry's patch counts (20-29) differ from the caches' rows (12-19), so every test slide reads `missing`/`misaligned` and no preflight on the world could pass.
- **Fix:** the test helper `install_test_caches` (called by `prepare()`) replaces the TEST slides' caches by real ones: a one-row grid of `patch_count` patches written with `write_patch_manifest` under the pinned extraction id and one cache per world encoder with the identity strings the checkpoints record. Development slides are untouched.
- **Files modified:** `experiments/tests/test_evaluate_test.py`
- **Committed in:** `59c5ae6`

**2. [Rule 3 - Blocking] The synthetic world has no raw slides, so the real app path cannot run**
- **Found during:** Task 3
- **Issue:** `run_slide_inference` needs the slide file and encoder weights; the world has neither, so the parity gate would always fail.
- **Fix:** `prepare()` stores a development-slide app `result.json` of the deployed model (`write_app_result`, the evaluation path's own logits plus an optional shift); the in-process test replaces `evaluate_test.run_slide_inference` by a recorder.
- **Files modified:** `experiments/tests/test_evaluate_test.py`
- **Committed in:** `ba29f6d`

**3. [Rule 2 - Missing critical] Float noise at the inclusive parity boundary**
- **Found during:** Task 3
- **Issue:** a difference of exactly 1e-3 computed in float64 can come out as 0.0010000000000000009, which a literal `<=` would refuse although the plan says it must pass.
- **Fix:** `_within` accepts `difference <= tolerance` or a 1e-9 relative match; 2e-3 still fails.
- **Files modified:** `experiments/evaluate_test.py`
- **Committed in:** `1af421f`

**4. [Rule 2 - Missing critical] Three tests beyond the plan's twelve**
- **Issue:** the plan names twelve tests; three behaviours it requires had no test.
- **Fix:** `test_fold_models_pin_must_equal_the_split` (the C12 pin and a missing fold checkpoint, exit 3), `test_preflight_coverage_passes_and_fills_the_phase8_gate` (N/N coverage, the fifth D-38 gate, Phase 8's registry file untouched) and `test_preflight_cuda_busy_gpu_exits_5_without_cpu_fallback` (gpu_session, exit 5).
- **Committed in:** `e7d87c2`, `59c5ae6`, `ba29f6d`

**5. [Process note - an existing test changed]** `test_preflight_passes_on_heldout_world` (16-11) now expects the fifth gate `phase8_test_caches`, as the plan's must_haves require; both files are in this plan's declared files.

**6. [Process note - the plan's `-k` selection]** `-k "members or leakage or alias or synthetic_member or trained_on_test"` does not match `test_registered_model_not_in_frozen_set_exit_3`; it was run by name and in the full module.

**7. [Process incident - an accidental `git stash`]** While checking ruff output I ran `git stash list | head -1; git stash -q` by mistake, which stashed this plan's uncommitted edits and the other session's uncommitted Phase 18 planning edits for a few seconds. I ran `git stash pop` at once: it applied cleanly, `git status` was identical to before, and the stash list is empty. No file was lost or changed, and no stash was used again; the orchestrator should know the Phase 18 working-tree edits were briefly out of the tree.

---

**Total deviations:** 4 auto-fixed (2 Rule 3, 2 Rule 2) plus 3 process notes
**Impact on plan:** The two Rule 3 items are test-side helpers only (the shared world file was not touched); Rule 2 items tighten the gate and cover required behaviour. No scope creep: no `src/ai` file was touched.

## Issues Encountered

- A first world build under the scratchpad failed `test_ids_in_run_dir` because the scratchpad path contains a UUID that the identifier scan flags; the exploration world was built under `/tmp/w1613` instead. Tests use pytest's `tmp_path`, which is unaffected.
- `batch_predict._load_bag` is private; the recipe dry check calls it (one bag loader, no duplicate). A public alias in `batch_predict.py` would be cleaner but that file belongs to 16-06.
- Ruff's import autofix reformatted a few existing import lines of `evaluate_test.py`; three pre-existing RUF059 warnings in 16-11 tests were left as they were.

## Known Stubs

None. `check_parity` writes a result under a development slide's `inference/` directory when it runs the app path in process, as D-13 prescribes; nothing is written for a test slide.

## Hand-offs

- 16-15 (seed-refits): a seed refit under `<run>/aux/seed_refits/V4_seed<s>/` must have a `run_manifest.json` with `test_ids_absent: true` next to its `checkpoint/` directory, because the leakage check reads exactly that file for `seed:V4:<s>`; its checkpoint must record `training.refit` and `training.cv.cv_split_sha256`.
- 16-15 to 16-21: reuse `prepare()` (it now installs test caches and a stored app result) and consider moving `install_test_caches` and `write_app_result` into `heldout_world.py`; stages that score test slides in the synthetic world need the real test caches this plan installs.
- 16-26 (real preflight): the first run of the real in-process app path (`run_slide_inference` with real encoder weights and `--device cuda`), the real registry and the real test caches. The preflight stays read-only for the lock; `parity.json` and `preflight_coverage.json` are written into the new held-out run directory only.
- 16-17: `preflight.json.members` lists ids and 12-hex prefixes; the access-set file (D-06) still needs the full weights and contract hashes, which `Member` carries.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 16-14 (same wave) and later plans: the preflight is complete and read-only for the held-out test.
- The held-out test is unspent: `data/eval_locks/` does not exist and `git status --porcelain data/ experiments/runs/` is empty after the experiments suite.

## Test Counts

- `experiments/tests/test_evaluate_test.py`: 30 passed (15 before, 15 new).
- Full experiments suite: 725 passed in 13 min 21 s (710 after 16-11 plus 15). The `src/ai` suite was not run: no `src/ai` file was touched.

## Self-Check: PASSED

- Files: `experiments/evaluate_test.py` and `experiments/tests/test_evaluate_test.py` exist; `grep -c "def enumerate_members"` 1, `synthetic_member_in_real_run` 4, `verify_cohort_features(` 1, `sanitisation_failed` 4, `parity_failed` 6, `randomize_cascade(` 1.
- Commits: `e7d87c2`, `59c5ae6`, `3310592`, `ba29f6d`, `1af421f` are in `git log`.
- TDD gates: Task 2 and Task 3 each have a `test(16-13)` commit before the `feat(16-13)` commit; Task 1 is a tracer (single feat commit).

---
*Phase: 16-vision-held-out-evaluation*
*Completed: 2026-10-20*
