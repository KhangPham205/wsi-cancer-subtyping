---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
plan: 17
subsystem: registration
tags: [registration, deployed, ablation-run, wr-01, wr-05, dr-03, one-way, model-card-1.1]

requires:
  - phase: 09-agdpf-wsi-fusion-model-table-5-ablation
    provides: "09-16 build_model_card(ablation=, deployment=), validate_model_card(deployed_variant=), DEPLOYED_SELECTED_BY; 09-12 nested refit/analyze run refs and analysis.probes == skipped; 09-15 sensitivity and frozen-protocol plumbing"
provides:
  - "register_model.py --ablation-run RUN (stats/comparisons.json -> card ablation block) and --deployed, no new exit code"
  - "--cv-run resolved with cv_common.resolve_run_ref (nested <abl>/variants/<V> accepted, outside the runs dir exit 2)"
  - "deployment by pre-registration: --deployed only for eval_protocol.deployed_variant (exit 2) under a matching protocol sha in the contract and comparisons.json (exit 3)"
  - "07-REVIEW WR-05 bindings (CV temperature, CV summary, TRAINED-ON-REAL n_boot) and WR-01 live TestLock re-read, all exit 7"
  - "cv_common.load_completed_cv_run accepts a --skip-probes analysis (null probe entries, confounder baselines still required)"
affects: [09-03 real V0 registration of members, 09-18..09-28 real V1-V5 registration and frozen set, 09-20 comparisons.json consumer, Phase 16 held-out evaluation]

actuals:
  tokens: 8600
  tasks: 3
  commits: 4

tech-stack:
  added: []
  patterns:
    - "register_model gathers every refusal first and writes nothing until all pass; exits 2/3 are raised the moment their cause is known, everything else is an exit-7 problem list"
    - "deployment comes from the frozen protocol file read through the CV run's config, never from results"
    - "run files the card quotes are re-bound to the contract at registration (temperature, summary) and to the protocol (n_boot)"

key-files:
  created: []
  modified:
    - experiments/register_model.py
    - experiments/cv_common.py
    - experiments/tests/test_refit_register.py

key-decisions:
  - "The protocol that decides --deployed is the live frozen file named by the CV run's config copy (resolved against the config's recorded original path); its sha must equal training.ablation.eval_protocol_sha256 and comparisons.json protocol_sha256 (exit 3), also for an ablation_member card"
  - "Temperature, summary and live-lock bindings apply to every non-synthetic contract; the n_boot binding applies only when the CV run's honesty is TRAINED-ON-REAL (synthetic worlds analyse with n_boot 100 against a protocol B of 10000)"
  - "detectable_delta_note is taken from comparisons.json when present, else derived with detectable_delta_statement(train_n + inner_val_n) from the contract's refit block"
  - "A trained registration needs comparisons.json complete == true only for TRAINED-ON-REAL CV runs; a synthetic partial ablation can still be registered for pipeline tests"
  - "--ablation-run/--deployed on a synthetic checkpoint is an exit-7 refusal (a synthetic fixture has no ablation block)"

patterns-established:
  - "Ablation-member registration fixture: ablation_world() builds a refit whose CV run is copied to <runs>/<abl>/variants/V0, a hand-written comparisons.json, and a trained-provenance checkpoint copy carrying a training.ablation block"

requirements-completed: [FUS-04]

coverage:
  - id: D1
    description: "An ablation member registers from its nested CV run with a model-card/1.1 card that records the ablation hypotheses and deployed status, and the card loads through load_model_card"
    requirement: FUS-04
    verification:
      - kind: unit
        ref: "experiments/tests/test_refit_register.py#test_register_nested_cv_run_with_ablation_and_deployed"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_refit_register.py#test_register_ablation_member_card"
        status: pass
    human_judgment: false
  - id: D2
    description: "Only the protocol's pre-registered variant can be registered as deployed (exit 2), under an unedited protocol (exit 3); nothing is written otherwise"
    requirement: FUS-04
    verification:
      - kind: unit
        ref: "experiments/tests/test_refit_register.py#test_register_deployed_requires_protocol_variant"
        status: pass
    human_judgment: false
  - id: D3
    description: "Run directories are contained in the runs dir (exit 2) and a --skip-probes analysed CV run registers with null probe entries while a silently deleted probe file is still refused"
    requirement: FUS-04
    verification:
      - kind: unit
        ref: "experiments/tests/test_refit_register.py#test_register_cv_run_outside_runs_dir_exit_2"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_refit_register.py#test_register_skipped_probe_run_accepted"
        status: pass
    human_judgment: false
  - id: D4
    description: "A one-way registration cannot cite run files that disagree with the checkpoint (temperature, summary, reduced bootstrap) or a held-out set whose live lock records an access"
    requirement: FUS-04
    verification:
      - kind: unit
        ref: "experiments/tests/test_refit_register.py#test_register_refuses_temperature_mismatch"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_refit_register.py#test_register_refuses_summary_mismatch"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_refit_register.py#test_register_refuses_reduced_bootstrap_for_trained"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_refit_register.py#test_register_refuses_live_lock_nonzero"
        status: pass
    human_judgment: false

duration: 28min
completed: 2026-10-18
status: complete
---

# Phase 9 Plan 17: Ablation-member registration Summary

**register_model.py now registers V1-V5 ablation members from nested CV runs with --ablation-run and --deployed (deployment fixed by the frozen protocol, exit 2/3), closing the 07-REVIEW WR-05 file bindings and the WR-01 live held-out lock re-read with no new exit code.**

## Performance

- **Duration:** 28 min
- **Started:** 2026-10-18T08:12:00Z
- **Completed:** 2026-10-18T08:40:00Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 3

## Accomplishments

- `--ablation-run RUN` reads `stats/comparisons.json` (schema `ablation-comparisons/1.0`, `run_id` equal to the run directory name, `complete` true for TRAINED-ON-REAL) into the card's `ablation` block (H1-H3 as `{id, comparison, mean_delta, ci95, p_holm, conclusion_code, wording}`, `estimate_label`, `detectable_delta_note`); without `--deployed` the card gets `deployment.status = ablation_member`.
- `--deployed` is accepted only when `training.ablation.variant_id` equals the frozen protocol's `deployed_variant` (else exit 2) and the protocol file sha equals the sha in `training.ablation` and in `comparisons.json` (else exit 3); the card then validates with `deployed_variant` taken from the protocol (T-09-58).
- `--cv-run` goes through `resolve_run_ref`, so a nested `<abl>/variants/<V>` run works and a path outside the runs dir exits 2 (also `--ablation-run`, T-09-61).
- `load_completed_cv_run` accepts a run analysed with `--skip-probes` (probe entries null, confounder baselines required); a probe file that is merely missing still gives `bias None` and the old refusal.
- WR-05: the CV run's temperature and summary metrics must equal what the contract recorded, and a TRAINED-ON-REAL CV run's `analysis.n_boot` must equal the protocol `bootstrap.B` (exit 7). WR-01: the live `TestLock` of the frozen split is re-read; any access count but 0, or a key other than the CV run's `test_set_sha256`, refuses (exit 7).
- The existing copytree -> write card -> `load_model_card(tmp)` non-None -> rename order is unchanged (T-09-62); the five exit codes 0/2/3/7/8 are unchanged.

## Task Commits

1. **Task 1: Register a refit whose CV run is nested, with --ablation-run and --deployed (tracer)** - `e2dd1fc` (feat)
2. **Task 2: Deployment by pre-registration and the ablation-member card** - `38efab3` (test; the behaviour already existed from the tracer, see Deviations)
3. **Task 3: WR-05 run-file bindings and the WR-01 live lock re-read** - `a2f2682` (test, RED: 4 failing) then `8056807` (feat, GREEN)

**Plan metadata:** recorded in the docs(09-17) commit that follows this summary.

Tracer gate auto-approved (user policy: auto-approve if green): the tracer verify `pytest tests/test_refit_register.py` ran green (39 passed) after the tracer commit and before any expansion task.

## Files Created/Modified

- `experiments/register_model.py` - `--ablation-run`, `--deployed`, `_ablation_problems`, `_ablation_block`, `_cv_protocol`, `_binding_problems`, `_live_lock_problems`; nested `--cv-run`; docstring documents the new rules.
- `experiments/cv_common.py` - `load_completed_cv_run` skipped-probe support.
- `experiments/tests/test_refit_register.py` - 9 new tests, the `ablation_world` / `_write_comparisons` fixtures, and `set_cv_auc(world, mean, contract_dir)` keeping the contract summary consistent.

## Decisions Made

See `key-decisions` above. In short: the live frozen protocol named by the CV config decides deployment; the sha binding covers ablation_member cards too; the n_boot rule is limited to TRAINED-ON-REAL runs because synthetic worlds legitimately use a reduced bootstrap.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Existing shortcut-review test contradicted the new WR-05 summary binding**
- **Found during:** Task 3 (GREEN)
- **Issue:** `test_register_shortcut_review_required` edited only `cv/summary.json` after the refit and expected exit 8/0; the new binding (correctly) refuses a summary that differs from `training.cv.summary` with exit 7.
- **Fix:** `set_cv_auc` gained an optional `contract_dir` and the test now doctors the trained checkpoint copy's `training.cv.summary` the same way, so the shortcut rule is still exercised in isolation.
- **Files modified:** experiments/tests/test_refit_register.py
- **Verification:** the test passes; the full experiments suite is green.
- **Committed in:** `a2f2682`

### Process note

**Task 2 had no RED phase.** Its four tests (deployed variant/sha refusals, ablation-member card, runs-dir containment, skipped-probe runs) exercise behaviour the tracer commit had to build to be a working vertical slice (`--deployed` checks, `_ablation_problems`, `resolve_run_ref`, skipped-probe loading). They were written after it and passed on first run, so Task 2 is a verification commit; no implementation gap was found and none was added. Task 3 followed the full RED (4 failing) then GREEN sequence.

---

**Total deviations:** 1 auto-fixed (1 bug in an existing test), 1 process note
**Impact on plan:** No scope creep. No new exit code, no change outside the three planned files.

## Issues Encountered

- A first draft of `test_register_ablation_member_card` flipped both manifests to TRAINED-ON-REAL to test the `complete` refusal through the CLI; the canonical-guard refusal of a synthetic refit fires first. The test now calls `_ablation_problems` directly for that case.

## Authentication Gates

None.

## Known Stubs

None. No stub, skipped test or unrun verify was introduced, so no `.planning/WINDOWS.md` entry was appended.

## Threat Flags

None. The new surface (`--ablation-run`, `--deployed`) is the plan's threat register (T-09-58..T-09-62), all mitigated and tested.

## Verification

- `experiments`: `pytest tests -o addopts=""` -> 534 passed (baseline 525 + 9 new). `tests/test_refit_register.py tests/test_run_cv.py` -> 85 passed.
- Acceptance greps: `"--ablation-run"` 1, `"--deployed"` 1, `resolve_run_ref(args.cv_run)` 1, `^EXIT_[A-Z_]+ = [0-9]+` 5.
- `ruff check` clean on the two touched modules and the test file (cv_common.py has one pre-existing I001 that this plan did not introduce).
- GPU lease was free before the full suite; `data/` and `experiments/runs` file listing (path, size, mtime) is byte-for-byte identical before and after; no real registration was run, the registered V0 model/card is untouched. src/ai and backend suites were not re-run (no change in those trees).

## Next Phase Readiness

- Real registration plans (09-03 onwards) can register V1-V5 with `--cv-run <runs>/<abl>/variants/<V>`, `--refit-run <runs>/refit/<V>`, `--ablation-run <runs>/<abl>` and `--deployed` for the protocol variant only.
- Preconditions they must meet: the refit contract carries `training.ablation.eval_protocol_sha256` equal to the sha of the live frozen protocol; `stats/comparisons.json` has `run_id` equal to the ablation run directory name, `protocol_sha256` equal to that sha, H1-H3 entries and `complete: true`; each CV run is analysed with the protocol's `n_boot` (10000) on the real cohort.
- If 09-20's `comparisons.json` writes a different field name for the detectable-delta note, only the fallback (derived from the refit block) is used; no code change is needed.

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Completed: 2026-10-18*

## Self-Check: PASSED

- Files found: experiments/register_model.py, experiments/cv_common.py, experiments/tests/test_refit_register.py
- Commits found: e2dd1fc, 38efab3, a2f2682, 8056807
- All nine plan-named tests present and passing
