---
phase: 16-vision-held-out-evaluation
plan: 17
subsystem: evaluation
tags: [run-stage, unlock, test-lock-acquire, scoring, atomic-publish, predictions, attention-h5, privacy, d-02, d-07, d-12, d-14, d-28, d-29, d-40, xr-12]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "evaluate_test.py stages preflight, seed-refits and freeze, test/test_access_set.json, access_subject, enumerate_members, Member, _open_stage, _write_stage_manifest, _fail (16-11, 16-13, 16-15), predict_member / resolve_member_bags / BagResolutionError / torch_threads (16-06), wsi_ai.evaluation.heldout aggregation (16-05, 16-12), the synthetic held-out world and trained-provenance helper (16-08)"
  - phase: 05-evaluation-libraries
    provides: "TestLock.acquire, TestAccessRefused, write_test_access_record, subject_sha256, access_count_line, gpu_session"
  - phase: 09-fusion-ablation
    provides: "stats/comparisons.json and stats/table5.json of the analysed ablation run"
provides:
  - "evaluate_test --stage run: the single unlock; every refusal before the lock, one TestLock.acquire under the frozen subject read from disk, every frozen, fold and seed member scored on the identical test slides through predict_member, all EVV-01 artifacts published atomically with metrics.json last, then the run-directory scan and the manifest rewrite"
  - "evaluate_test.score_members, compute_artifacts, publish_outputs, write_attention_h5, member_key, run_label, ScoredMembers, run_run_stage, ARTIFACT_SCHEMAS"
  - "run files test/{predictions.jsonl, attention.h5, metrics.json, calibration.json, strata.json, comparisons.json, cv_vs_test.json, aux_metrics.json, test_access.json}; every JSON top level carries test_access_count, rerun_count, subject_sha256, honesty_level and label"
  - "run manifest keys run, lock_file_sha256_after and torch_threads, member weight shas in models[], and an interim status running manifest written right after the acquire"
affects: [16-20 rerun and new access, 16-21 attention stage, 16-23 card update, 16-24 real development-slide rehearsal, 16-26 real preflight, 16-27 real run]

actuals:
  tokens: 17600
  tasks: 3
  commits: 4

tech-stack:
  added: []
  patterns:
    - "Refusals before the lock: access set read from disk and checked against the manifest, outputs absent, live members equal to the frozen subject, read-only first-access confirmation, every member's bags resolved (exit 6), then the GPU session, then acquire"
    - "Rehearsable trio: score_members(members, slide_ids, inputs, device) -> compute_artifacts(rows, inputs, plan, access) -> publish_outputs(run_dir, artifacts, target_rel); explicit members and slide ids so 16-24 and the rerun path reuse them"
    - "Atomic directory publish: files are written and scanned in test/.run_tmp, then moved with metrics.json last; 'outputs exist' is metrics.json present, so a crash leaves a state the same command restarts from (idempotent acquire)"
    - "Ledger follows the lock: the manifest is rewritten with status running and the spent count immediately after the acquire, then completed at the end"

key-files:
  created: []
  modified:
    - experiments/evaluate_test.py
    - experiments/tests/test_evaluate_test.py

key-decisions:
  - "The first TRAINED-ON-REAL access without --confirm-unlock is refused from the read-only count before anything else, so the lock file is never created or given a refusal entry; TestAccessRefused from acquire is still mapped to exit 4 with its reason_code as the backstop"
  - "The subject is read from test/test_access_set.json and must equal the subject_sha256 the freeze recorded in the manifest; the live members, aliases and recipes (enumerate_members rebuilt only to compare) must equal it, else exit 3 frozen_set_mismatch before any access"
  - "The run stage opens with allow_spent: a restart meets count 1 and a lock held by another subject is refused by TestLock.acquire itself (exit 4 new_test_access_requires_reason, refusal logged), which is what 16-20 expects; --rerun, --new-test-access and --reason are not accepted by this stage until 16-20"
  - "A synthetic run is labelled with the SYNTHETIC banner everywhere, including the nested cv_vs_test test label that heldout.cv_vs_test renders with the held-out wording; a TRAINED-ON-REAL run gets wording.held_out_label from the counts"
  - "Artifacts are scanned (barcode and GDC UUID profile, absolute paths) in the staging directory before anything is moved, so a finding publishes nothing and the same command restarts; scan_run_dir over the whole run directory runs again after the publish; cv_common.final_scan is never used on this run directory"
  - "test/test_access.json is rewritten from the latest grant on a restart (is_new false); the lock file keeps first_run_id and the first access time, and the manifest run record keeps the outputs' sha256"

patterns-established:
  - "A stage that spends an irreversible resource writes an interim manifest straight after, so a crash leaves a ledger that matches the lock"
  - "Test helpers for the unlock: frozen_run (preflight, optional seed-refits, freeze), unlock, trained_frozen_run (relabelled tmp world, real mode), no_test_outputs; a helper must not start with test_ (pytest collects it)"

requirements-completed: [EVV-01]

coverage:
  - id: D1
    description: "--stage run spends exactly one access after preflight, seed refits and freeze on the synthetic world: every D-28 test/ file is present (predictions rows = members x test slides in access-set member order, attention.h5 groups with float32 attention and the V4 channel gate, metrics, calibration, strata, comparisons, cv_vs_test, aux_metrics, test_access.json), every JSON top level carries the five header keys, the access record carries task_id and test_set_sha256, the manifest mirrors the lock and stdout ends with the access-count line"
    requirement: EVV-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_unlock_single_access_writes_every_evv01_artifact"
        status: pass
    human_judgment: false
  - id: D2
    description: "Every refusal happens before the lock: a first trained-provenance access without --confirm-unlock exits 4 first_access_requires_confirmation and the lock file is never created, a busy GPU exits 5 gpu_busy with nothing scored, a missing cache exits 6 missing_test_features, a differing member slide set exits 6 slide_set_mismatch, run before freeze exits 2 frozen_set_missing, published outputs exit 2 outputs_exist_without_rerun, a lock held by another subject exits 4 with nothing scored"
    requirement: EVV-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_run_requires_confirm_unlock_exit_4"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_gpu_busy_exit_5_never_cpu_fallback"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_slide_set_mismatch_exit_6"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_run_without_frozen_set_exit_2"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_run_outputs_exist_without_rerun_exit_2"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_run_against_a_lock_held_by_another_subject_is_refused_exit_4"
        status: pass
    human_judgment: false
  - id: D3
    description: "Every member is scored on exactly the split's test ids once each; score_members and compute_artifacts take explicit members and slide ids so the development-slide rehearsal can reuse them"
    requirement: EVV-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_all_members_scored_on_identical_test_slide_set"
        status: pass
    human_judgment: false
  - id: D4
    description: "Honest labels: in fixture mode every JSON label is the SYNTHETIC banner (also the nested cv_vs_test test label) and no test/ file or manifest contains the phrase held-out estimate; a trained-provenance run carries the held-out label rendered from the counts"
    requirement: EVV-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_synthetic_run_labelled_never_held_out_estimate"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_run_requires_confirm_unlock_exit_4"
        status: pass
    human_judgment: false
  - id: D5
    description: "Pseudonymous, path-free, scanned outputs: no barcode, patient id or absolute path in any test/ file or the manifest, attention.h5 attrs carry patient_key, a barcode in an artifact exits 3 sanitisation_failed and publishes nothing, the preflight dry run scanned the metadata before the lock"
    requirement: EVV-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_run_outputs_pseudonymous_and_scanned_before_lock"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_evaluate_test.py#test_publish_outputs_orders_metrics_last_and_a_finding_publishes_nothing"
        status: pass
    human_judgment: false
  - id: D6
    description: "Atomic publish and restart: files are staged and moved with metrics.json last; a crash after the acquire leaves no test/metrics.json and a status running manifest with the spent count, and the same command restarts with is_new false, count 1, one more evaluation on the same access and no refusal in the lock"
    requirement: EVV-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_run_restart_after_crash_is_idempotent"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_evaluate_test.py#test_publish_outputs_orders_metrics_last_and_a_finding_publishes_nothing"
        status: pass
    human_judgment: false
  - id: D7
    description: "Behaviour on the real data and hardware: the real unlock on the 30 real test slides with real encoder caches, the real registry and a real GPU lease or CPU run, and the real artifact values"
    requirement: EVV-01
    verification: []
    human_judgment: true
    rationale: "Every test runs on the synthetic world under tmp with a stubbed gpu_session; the one real unlock is the user-approved plan 16-01 (after 16-26 and 16-27), which this plan must not run. data/eval_locks/ is still absent."

duration: 48min
completed: 2026-10-20
status: complete
---

# Phase 16 Plan 17: run stage (the single unlock) Summary

**`evaluate_test.py --stage run` refuses everything it can before the lock (frozen subject checks, first-access confirmation, every member's bags, the GPU session), spends exactly one `TestLock.acquire` under the frozen access set, scores every frozen, fold and seed member on the identical test slides through the app path and publishes all EVV-01 artifacts atomically (metrics.json last), pseudonymously and with honest labels, restartable after a crash**

## Performance

- **Duration:** 48 min (start taken from the end of 16-16; this run did not read a clock at its start)
- **Started:** 2026-10-20T21:14:00Z
- **Completed:** 2026-10-20T22:02:00Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 2

## Accomplishments

- `--stage run --run-dir RUN [--confirm-unlock] [--device cpu|cuda]`: needs a passing preflight and `test/test_access_set.json`; reads the subject from disk (never rebuilt), checks it against the manifest's freeze record and against the live members, refuses published outputs, confirms the first trained access read-only, resolves every member's bags on the test slides (exit 6 `missing_test_features`, `misaligned_features`, `slide_set_mismatch`), opens `gpu_session` for cuda (exit 5 `gpu_busy`, purpose `heldout_eval`), then calls `TestLock.acquire` once.
- `score_members(members, slide_ids, inputs, device)` runs `predict_member` for every member on the identical slides and builds the `heldout-prediction/1.0` rows (applied temperature, never fitted); `compute_artifacts(rows, inputs, plan, access)` builds `metrics.json` (frozen V0-V5, aliases marked, V4 deployed, selective prediction from the deployed card's own bands), `calibration.json`, `strata.json`, `comparisons.json`, `cv_vs_test.json` and `aux_metrics.json` from ONE shared bootstrap index list.
- `publish_outputs` stages and scans (barcode/UUID profile, absolute paths) before moving, `metrics.json` last; `write_attention_h5` writes `/<member_key>/<slide_id>` with float32 attention, the V4 channel gate and `patch_count`, `extraction_id`, `patient_key` attrs; the manifest is rewritten with the spent count, lock sha, torch threads, member weight shas and the output hashes.
- Verified on the synthetic and trained-provenance tmp worlds: 57 tests in `test_evaluate_test.py` (12 new), experiments suite 752 passed, `data/eval_locks/` still absent, `git status --porcelain data/ experiments/runs/` empty.

## Task Commits

1. **Task 1 (tracer): unlock once and publish every EVV-01 artifact** - `a45e954` (feat). The tracer feedback gate re-ran `-k unlock_single_access_writes` (passed) before the expansion task.
2. **Task 2 (TDD): refusals before the lock**
   - RED - `60ce7f0` (test): 2 failed (`test_run_requires_confirm_unlock_exit_4`: the refusal came from `acquire` and created the lock file; `test_slide_set_mismatch_exit_6`: bag problems were found only after the lock); the GPU-busy, frozen-set-missing and outputs-exist tests already passed from the tracer.
   - GREEN - `da6eb1c` (feat): all pass; no refactor commit.
3. **Task 3 (TDD): identical slide sets, synthetic labels, pseudonymity, atomic publish and restart** - `b1e1939` (test). The tracer already implemented the behaviour, so these tests passed at first run (see TDD Gate Compliance).

**Plan metadata:** the docs(16-17) commit that holds this file, STATE.md and ROADMAP.md.

## Files Created/Modified

- `experiments/evaluate_test.py` - the run stage (`run_run_stage`, `_unlock`, `score_members`, `compute_artifacts`, `publish_outputs`, `write_attention_h5`, `_check_first_access`, `_check_bags`, `_acquire_access`, `_read_access_set`, `_frozen_members`, `_load_phase9_stats`), the `run` entry of `STAGES` and `STAGE_FLAGS`, `allow_spent` on `check_lock_state` and `_open_stage`, a `purpose` keyword on `_inference_device`, `models` and `gpu_lease` on `_write_stage_manifest`, three more `_CARRIED_MANIFEST_KEYS`
- `experiments/tests/test_evaluate_test.py` - 12 new tests and the helpers `frozen_run`, `unlock`, `trained_frozen_run`, `no_test_outputs`, `run_test_dir`, `lock_count`, `read_predictions`

## Decisions Made

See `key-decisions`. In short: the confirmation, subject and member checks are read-only and come first, so the lock file only exists once an access is really intended; the run stage lets `TestLock` decide a different subject; labels and scans are enforced on the artifacts before they are published; the ledger is written right after the acquire.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing critical] Read-only first-access confirmation**
- **Found during:** Task 2
- **Issue:** the plan maps a `TestAccessRefused` to exit 4, but `TestLock.acquire` writes a refusal entry into (and creates) the lock file when it refuses, which breaks "the lock is absent or at count 0 until the access is intended" (RESEARCH Pattern 2, Pitfall 1).
- **Fix:** `_check_first_access` refuses a TRAINED-ON-REAL run without `--confirm-unlock` from `access_count()` before anything else; the `TestAccessRefused` mapping stays as the backstop.
- **Files modified:** `experiments/evaluate_test.py`, `experiments/tests/test_evaluate_test.py`
- **Verification:** `test_run_requires_confirm_unlock_exit_4` (lock file absent after the refusal)
- **Committed in:** `da6eb1c`

**2. [Rule 2 - Missing critical] The frozen subject is checked against the manifest and the live members before any access**
- **Found during:** Task 1
- **Issue:** reading the subject from disk (Pattern 4) does not stop a tampered access-set file or a registry that changed after the freeze; either would produce a second access (T-16-52).
- **Fix:** `_read_access_set` requires `subject_sha256(access_subject(document))` to equal the freeze record in the manifest; `_frozen_members` rebuilds the access set from the live members only to compare it (the subject used is always the one on disk); a difference exits 3 `frozen_set_mismatch`.
- **Files modified:** `experiments/evaluate_test.py`
- **Verification:** `test_unlock_single_access_writes_every_evv01_artifact` (passes through both checks); no dedicated tamper test (the 16-21 attention plan owns the tamper case)
- **Committed in:** `a45e954`

**3. [Rule 2 - Missing critical] Interim manifest after the acquire, Phase 9 stats pre-check, staged scan**
- **Found during:** Task 1
- **Issue:** a crash after the lock would leave a manifest that still says "locked, count 0"; unreadable Phase 9 stats files would fail after the lock; a barcode in an artifact would already sit in `test/` when a post-publish scan found it.
- **Fix:** `_write_stage_manifest(status="running", test_access=unlocked)` right after the grant; `_load_phase9_stats` runs before the lock; `publish_outputs` scans the staging directory before moving anything, and `scan_run_dir` runs again over the whole run directory afterwards.
- **Files modified:** `experiments/evaluate_test.py`
- **Verification:** `test_run_restart_after_crash_is_idempotent`, `test_run_outputs_pseudonymous_and_scanned_before_lock`, `test_publish_outputs_orders_metrics_last_and_a_finding_publishes_nothing`
- **Committed in:** `a45e954`

**4. [Rule 2 - Missing critical] Synthetic label also on the nested cv_vs_test label**
- **Found during:** Task 1
- **Issue:** `heldout.cv_vs_test` renders `test.label` with `wording.held_out_label`, so a synthetic `cv_vs_test.json` would contain the phrase "held-out estimate" (D-01 forbids it for SYNTHETIC-TESTED).
- **Fix:** `compute_artifacts` replaces that label with the SYNTHETIC banner when the honesty level is not TRAINED-ON-REAL. Mutation check: removing the override makes `test_synthetic_run_labelled_never_held_out_estimate` fail.
- **Files modified:** `experiments/evaluate_test.py`
- **Verification:** `test_synthetic_run_labelled_never_held_out_estimate`
- **Committed in:** `a45e954`

**5. [Rule 3 - Blocking, same file] Small hooks the run stage needs on shared helpers**
- **Found during:** Task 1
- **Issue:** `check_lock_state` and `_open_stage` demanded count 0 (a restart meets 1), `_inference_device` had a fixed lease purpose, and `_write_stage_manifest` could not record the member weight shas (D-29) or the lease mode.
- **Fix:** keyword `allow_spent` (default false, the preflight, seed-refits and freeze are unchanged), keyword `purpose` (default `heldout_preflight`), keywords `models` and `gpu_lease` (default: carried or `not_required`).
- **Files modified:** `experiments/evaluate_test.py`
- **Verification:** the 45 earlier tests of the module still pass
- **Committed in:** `a45e954`

**6. [Process note - TDD gate]** Task 3's four tests (and three of Task 2's) passed at their first run because the tracer already implemented those paths. Their soundness was checked by one mutation (the synthetic label override) and by assertions on state that would differ (lock file absent, `.run_tmp` absent, `is_new` false, manifest `running`). There is a RED commit only for the two Task 2 tests that failed.

**7. [Process note - tests beyond the plan's nine]** Three more tests: `test_run_outputs_exist_without_rerun_exit_2` (the plan's must-have on published outputs), `test_publish_outputs_orders_metrics_last_and_a_finding_publishes_nothing` (publish order, absolute path, `member_key`) and `test_run_against_a_lock_held_by_another_subject_is_refused_exit_4` (the allow_spent path never scores).

**8. [Process note - helper name]** A first helper named `test_dir` was collected by pytest as a test and errored; it is now `run_test_dir`.

**9. [Process note - scope]** `--rerun`, `--new-test-access` and `--reason` are not accepted by `--stage run` (exit 2 `config_invalid`); `acquire` is called with `new_access=False, reason=None`. Those paths are plan 16-20.

---

**Total deviations:** 5 auto-fixed (4 Rule 2, 1 Rule 3) plus 4 process notes
**Impact on plan:** All five protect the single access or the D-01 labelling; no file outside the plan's two was touched and no `src/ai` change was needed.

## Issues Encountered

- Each test that builds a frozen world (preflight, optional seed refits, freeze, run) takes 20-70 s; the module takes about 7 minutes and the suite 19 min 32 s.
- Ruff reports the three RUF059 warnings of 16-11 tests only (found before this plan, left as they were); the new code is clean.

## Known Stubs

None. Nothing in the run stage returns placeholder data; `selective_prediction` is `{bands: null, reason}` when the deployed card defines no bands, which is the D-18 rule and not a stub.

## Threat Flags

None. T-16-52 (a second access from a rebuilt subject: subject read from disk, checked against the freeze record and the live members, restart test), T-16-53 (first access without confirmation: read-only exit 4 before the lock), T-16-54 (crash after the access: staged atomic publish, interim manifest, idempotent restart), T-16-55 (barcodes and paths: staged scan, whole-directory scan, patient_key only), T-16-56 (HDF5 group injection: `member_key` pattern checked before the lock) and T-16-57 (GPU contention: exit 5 before acquire, spy test) are mitigated as planned. The real held-out test was not touched: no lock acquired, `data/eval_locks/` absent, no real stage run.

## Hand-offs

- 16-20 (rerun, new access): `--stage run` already opens with `allow_spent`, so a count of 1 reaches `TestLock.acquire`; a different subject is refused there with the refusal logged. Add `--rerun`, `--new-test-access` and `--reason` to `STAGE_FLAGS["run"]`, pass `new_access`/`reason` to `_acquire_access` (it hard-codes `False, None` now) and call `score_members`, `compute_artifacts` and `publish_outputs(run_dir, artifacts, target_rel="test/rerun_<n>")` (the staging directory lives under `target_rel`). `compute_artifacts` takes `rerun_count` from the `access` mapping. `_unlock` writes `test/test_access.json` with the default relpath; a rerun uses `relpath=`.
- 16-21 (attention): `test/attention.h5` holds every member (frozen, fold, seed) under `/<member_key>/<slide_id>`; `channel_gate_mean` only for `frozen__V4`. The manifest carries `run.outputs` (sha256 per file) and `lock_file_sha256_after`; extend `_CARRIED_MANIFEST_KEYS` with the keys the attention stage adds. A tampered access set already exits 3 `frozen_set_mismatch` in the run stage; the attention stage must make its own exit-4 check.
- 16-24 (rehearsal): `compute_artifacts` needs `access["test_access_count"] >= 1` for the label (`wording.held_out_label` refuses 0) and one slide per patient; pass explicit members and development slide ids to `score_members`; without `access["members"]` it derives roles from the member id prefix.
- 16-26 and 16-27: the real run is `--stage run --run-dir <the real run> --confirm-unlock [--device cuda]` after a passing real preflight, seed refits (or the recorded skip) and freeze, only after the user's approval at 16-01. A first run without `--confirm-unlock` exits 4 and leaves `data/eval_locks/` absent.
- Docs: `experiments/README.md` and `docs/DEV_GUIDE.md` do not describe `--stage run` yet; that belongs to the docs plan (16-25).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 16-18 (same wave, no shared files) and 16-20, 16-21: the unlock path, its artifacts and its manifest keys exist and are tested on the synthetic world.
- The held-out test is unspent: `data/eval_locks/` does not exist and `git status --porcelain data/ experiments/runs/` is empty after the experiments suite.

## TDD Gate Compliance

Task 2: `test(16-17)` commit `60ce7f0` precedes `feat(16-17)` commit `da6eb1c` (RED had 2 failures). Task 1 is a tracer (single feat commit). Task 3 has a `test(16-17)` commit `b1e1939` but no later `feat(16-17)` commit, because its behaviour already existed from the tracer (deviation 6); this is a warning, not a failure of the plan's tests.

## Test Counts

- `experiments/tests/test_evaluate_test.py`: 57 passed (45 before, 12 new).
- Full experiments suite: 752 passed in 19 min 32 s (740 after 16-15 plus 12). The `src/ai` suite was not run: no `src/ai` file was touched.

## Self-Check: PASSED

- Files: `experiments/evaluate_test.py` and `experiments/tests/test_evaluate_test.py` exist; `grep -c "def run_run_stage"` 1, `grep -c 'subject_kind="heldout_access_set"'` 1, `grep -c "slide_set_mismatch"` 7, `grep -c "frozen_set_missing"` 6, `grep -c "scan_run_dir("` 2, `grep -cE "final_scan\("` 0.
- Commits: `a45e954`, `60ce7f0`, `da6eb1c`, `b1e1939` are in `git log`.
- Real state: `data/eval_locks/` absent; `git status --porcelain data/ experiments/runs/` empty.

---
*Phase: 16-vision-held-out-evaluation*
*Completed: 2026-10-20*
