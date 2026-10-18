---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
plan: 15
subsystem: testing
tags: [sensitivity, preregistration, split-role, confounder-baseline, dr-04, cv]

requires:
  - phase: 09-13
    provides: patient-grouped sensitivity split (extra.purpose, extra.primary_split_sha256)
  - phase: 09-12
    provides: nested variant run refs in analyze_cv
  - phase: 09-14
    provides: cv_common unit-loop helpers
provides:
  - "cv_common.check_preregistration role handling (cv.role, cv.primary_split_sha256)"
  - "cv_common.verify_cv_mapping(..., split_role=) and SPLIT_ROLES / SENSITIVITY_PURPOSE"
  - "bias.confounder_baselines(..., require_site_preserved=) and result key site_preserved_required"
  - "analyze_cv passes require_site_preserved False exactly for a purpose-sensitivity split"
  - "run_cv reproducibility works under a v3 protocol and skips the pilot comparison for a patient-grouped split"
affects: [09-ablation-stage-sensitivity, 09-table-5, phase-16]

actuals:
  tokens: 7000
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "explicit, guarded split role: a relaxed check needs the split's own frozen purpose AND the primary sha, never config alone"

key-files:
  created:
    - experiments/tests/test_sensitivity_prereg.py
  modified:
    - experiments/cv_common.py
    - experiments/analyze_cv.py
    - experiments/run_cv.py
    - src/ai/wsi_ai/evaluation/bias.py
    - src/ai/tests/test_bias_checks.py

key-decisions:
  - "Role sensitivity verifies the amendment chain against the PRIMARY split sha (cv.primary_split_sha256) and the shared held-out set; the split's extra must name that sha, purpose sensitivity and the CURRENT protocol file sha (all exit 3)"
  - "Role sensitivity is a cv-mode role only: refit and pilot_g exit 2; a split with extra.purpose sensitivity under role primary exits 3 in every mode"
  - "analyze_cv decides site_preserved from the loaded split's extra.purpose, never from the config role, so a config cannot relax the site-leak refusal for a primary split"

patterns-established:
  - "Keyword defaults keep the primary path byte-identical: split_role='primary', require_site_preserved=True"

requirements-completed: [FUS-05]

coverage:
  - id: D1
    description: "A V0 CV run on the patient-grouped split passes pre-registration (chain verified against the primary split) and is analysed with the site baseline reported"
    requirement: FUS-05
    verification:
      - kind: integration
        ref: "experiments/tests/test_sensitivity_prereg.py#test_sensitivity_v0_run_passes_preregistration_and_analysis"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_sensitivity_prereg.py#test_analyze_sensitivity_run_reports_site_baseline"
        status: pass
    human_judgment: false
  - id: D2
    description: "Role refusals: sensitivity split as primary, primary sha mismatch, split frozen under another protocol, refit/pilot_g with role sensitivity, role sensitivity on a primary split, unknown role"
    requirement: FUS-05
    verification:
      - kind: unit
        ref: "experiments/tests/test_sensitivity_prereg.py (7 refusal tests)"
        status: pass
    human_judgment: false
  - id: D3
    description: "Primary behaviour unchanged: site-leak refusal kept for primary splits, confounder_baselines default raises, verify_cv_mapping primary comparison identical"
    requirement: FUS-05
    verification:
      - kind: unit
        ref: "src/ai/tests/test_bias_checks.py#test_confounder_baselines_keyword"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_sensitivity_prereg.py#test_primary_run_analysis_keeps_the_site_leak_refusal"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_sensitivity_prereg.py#test_primary_preregistration_unchanged_by_the_role_logic"
        status: pass
    human_judgment: false

duration: 29min
completed: 2026-10-18
status: complete
---

# Phase 9 Plan 15: Sensitivity Split Role in Pre-registration and Analysis Summary

**Guarded `cv.role: sensitivity` lets a patient-grouped V0 CV run pass the Phase 7 pre-registration (amendment chain verified against the primary split) and analysis (site-only baseline reported with `site_preserved_required: false`) while every primary site-preserved check stays mandatory.**

## Performance

- **Duration:** 29 min
- **Started:** 2026-10-18T05:32:19Z
- **Completed:** 2026-10-18T06:01:22Z
- **Tasks:** 2 (1 tracer, 1 auto/tdd)
- **Files modified:** 6 (1 created, 5 modified)

## Accomplishments

- `check_preregistration` derives the split role from `cfg["cv"]["role"]` (default `primary`). Role `sensitivity` runs `verify_amendment` with the PRIMARY split sha (`cv.primary_split_sha256`) and the shared held-out set sha, and requires the loaded split's `extra.purpose == "sensitivity"`, `extra.primary_split_sha256 == configured sha` and `extra.eval_protocol_sha256 == current protocol file sha` (exit 3 on any mismatch). It refuses `refit`/`pilot_g` (exit 2), a missing or malformed primary sha (exit 2) and an unknown role (exit 2). A sensitivity split under role primary exits 3 in every mode.
- `verify_cv_mapping(..., split_role="sensitivity")` compares the split config with `CVConfig.from_protocol_cv(protocol["cv"], sensitivity=True)` (real cohorts: `PATIENT_SENSITIVITY_CV_5X3`); the primary comparison is unchanged.
- `bias.confounder_baselines(..., require_site_preserved=True)`: with `False` a non-0.5 per-fold site baseline never raises; `per_fold_site_auc_ok` is still computed and `site_preserved_required` is recorded. `analyze_cv.compute_bias` passes `False` exactly when the loaded split's `extra.purpose` is `sensitivity`.
- Tracer test builds the full chain on a synthetic world (primary split, v2, v3, patient split under v3), runs `run_cv.main` to completion (its in-process analysis included), then `analyze_cv.main` exits 0 with `bias/strata.json` and `confounder_baselines.json` (`site_preserved_required: false`).
- Four mutation checks (disabling each new refusal in turn) each made exactly one refusal test fail, so the refusal tests do bite.

## Tracer Gate

Tracer gate auto-approved (user policy: auto-approve if green). After the tracer commit `e851ef7`, `<verify>` was re-run (`tests/test_sensitivity_prereg.py tests/test_run_cv.py tests/test_analyze_cv.py`): 49 passed.

## Task Commits

1. **Task 1: V0 CV run on the patient-grouped split passes pre-registration and analysis (tracer)** - `e851ef7` (feat)
2. **Task 2: Role refusals and the unchanged primary behaviour** - `5792b0c` (test)

**Plan metadata:** recorded in the docs commit that follows this summary.

_Note on TDD: Task 2 is `tdd="true"` but its behaviours are exactly the guards the tracer had to implement to make the end-to-end run safe, so they existed before the Task 2 tests. The tracer test was RED first (amendment recorded for another frozen split file); the Task 2 tests were written green against the guarded implementation and then validated by mutation (each guard disabled, the matching test fails)._

## Files Created/Modified

- `experiments/cv_common.py` - `SPLIT_ROLES`, `SENSITIVITY_PURPOSE`, role-aware `verify_cv_mapping` and `check_preregistration`
- `experiments/analyze_cv.py` - `compute_bias` passes `require_site_preserved` from the split's `extra.purpose`
- `experiments/run_cv.py` - `_write_reproducibility` reads the pilot record at `amendments[0]`; skips the pilot comparison for a sensitivity split
- `src/ai/wsi_ai/evaluation/bias.py` - `require_site_preserved` keyword and `site_preserved_required` result key
- `experiments/tests/test_sensitivity_prereg.py` - 10 tests (tracer, site baseline, primary refusal kept, 7 role refusal/unchanged-primary tests)
- `src/ai/tests/test_bias_checks.py` - `test_confounder_baselines_keyword`

## Decisions Made

- The relaxed site baseline is decided from the loaded split's own frozen `extra.purpose`, never from the config role, so a config that claims role sensitivity on a primary split is refused at pre-registration (exit 3) and could not relax analysis either (T-09-50).
- For role sensitivity, `extra.eval_protocol_sha256` must equal the CURRENT protocol file sha (the patient split is frozen under the amended v3 file), whereas a primary split keeps the "protocol the amendment started from" rule.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] `run_cv._write_reproducibility` read the pilot record from `amendments[-1]`**
- **Found during:** Task 1 (tracer run under the v3 protocol)
- **Issue:** under protocol v3 the last amendment is the refit-rule record, which has no `pilot_run_id`; the sensitivity CV run (necessarily run under v3) died with `KeyError: 'pilot_run_id'` after training. Phase 7 never ran a CV under v3, so no test covered it.
- **Fix:** read `amendments[0]`, which is the pilot-G record in v2 and v3 (the same index `cv_common.load_chain_copies` uses). Identical behaviour for v2.
- **Files modified:** experiments/run_cv.py
- **Verification:** tracer and the existing test_run_cv.py / test_analyze_cv.py pass
- **Committed in:** e851ef7

**2. [Rule 1 - Bug] Pilot reproducibility flag compared patient-grouped folds with the pilot's site-grouped folds**
- **Found during:** Task 1 (same code path)
- **Issue:** the `cv/reproducibility.json` flag compares repeat-0 fold AUCs with the pilot's fold AUCs by fold index; for a patient-grouped split the folds differ, so a spurious flag could appear (a flag, not a gate, but misleading).
- **Fix:** for a split with `extra.purpose == "sensitivity"` the pilot AUCs are not read (`comparable: false`, nothing flagged) and the payload carries `skipped_reason`. Primary payloads are unchanged (no new key).
- **Files modified:** experiments/run_cv.py
- **Verification:** `test_analyze_sensitivity_run_reports_site_baseline` asserts `comparable` false, `flagged` false and `skipped_reason`
- **Committed in:** e851ef7

**3. [Rule 2 - Missing critical] Extra tests beyond the five named**
- **Found during:** Task 2
- **Issue:** the plan's prohibition (primary checks stay mandatory) and threat T-09-50 (role sensitivity on a primary split) were not covered by the five listed tests; `test_analyze_sensitivity_run_reports_site_baseline` is also named in the plan artifacts.
- **Fix:** added `test_analyze_sensitivity_run_reports_site_baseline`, `test_primary_run_analysis_keeps_the_site_leak_refusal`, `test_sensitivity_role_on_a_primary_split_refused`, `test_unknown_role_is_a_usage_error`, `test_primary_preregistration_unchanged_by_the_role_logic`.
- **Files modified:** experiments/tests/test_sensitivity_prereg.py
- **Committed in:** 5792b0c

---

**Total deviations:** 3 auto-fixed (1 blocking, 1 bug, 1 missing critical tests)
**Impact on plan:** `run_cv.py` is outside the plan's `files_modified`, but a sensitivity CV run cannot complete under v3 without the fix; no scope creep beyond that.

## Issues Encountered

- `--check-protocol` / `--preflight` for a sensitivity config were not in scope (the plan names `check_preregistration` and `verify_cv_mapping`); `check_protocol`'s own `cv_config` and `amendment` lines still compare the split with the primary mapping and the split file's sha, so `run_cv.py --check-protocol` on a sensitivity config would report FAIL. Not fixed here, logged below.

## Deferred Items

- `cv_common.check_protocol` (`--check-protocol` report) is not role-aware: for a config with `cv.role: sensitivity` it checks the patient split against the primary mapping and the amendment against the patient split sha. `--preflight` already goes through `check_preregistration` and is role-aware. A later plan wiring `--stage sensitivity` should make the report role-aware.

## Verification Results

- `experiments`: `tests/test_sensitivity_prereg.py tests/test_run_cv.py tests/test_analyze_cv.py` 49 passed (tracer re-run after commit).
- `src/ai`: `tests/test_bias_checks.py` 17 passed.
- Full suites: experiments 525 passed (515 + 10), src/ai 1691 passed + 1 skipped (1690 + 1), backend 196 passed.
- Files under `data/` and `experiments/runs` were byte-identical before and after the experiments and src/ai suites (tree sha256 equal); the backend suite ran afterwards and only touches what the known persistent-extraction test refreshes.

## Known Stubs

None.

## Threat Flags

None. T-09-50..53 are mitigated: role sensitivity requires the split's own purpose and the primary sha (exit 3), refit/pilot_g refuse it (exit 2), the site-only baseline is reported with `site_preserved_required: false`, and `extra.eval_protocol_sha256` must equal the current protocol file sha.

## Next Phase Readiness

- `--stage sensitivity` (D-39) can reuse the Phase 7 CV path with a config whose `cv` block carries `role: sensitivity` and `primary_split_sha256`.
- Open item: role-aware `--check-protocol` (see Deferred Items).

## Self-Check: PASSED

- FOUND: experiments/tests/test_sensitivity_prereg.py, experiments/cv_common.py, experiments/analyze_cv.py, experiments/run_cv.py, src/ai/wsi_ai/evaluation/bias.py, src/ai/tests/test_bias_checks.py
- FOUND commits: e851ef7, 5792b0c
- Acceptance: `grep -c require_site_preserved bias.py` = 4 (>= 1); `grep -c split_role cv_common.py` = 5 (>= 2); tracer and the five named Task 2 tests pass; test_run_cv.py and test_analyze_cv.py pass unchanged.

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Completed: 2026-10-18*
