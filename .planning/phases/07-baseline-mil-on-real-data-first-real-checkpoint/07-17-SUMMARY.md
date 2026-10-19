---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 17
subsystem: cv-runner
tags: [pilot-g, lr-selection, amendment-v2, reproducibility, run-cv, analyze-cv]

requires:
  - phase: 07-baseline-mil-on-real-data-first-real-checkpoint
    provides: "07-10 select_learning_rate / record_pilot_g / check_amendment, 07-13 run_cv.py and cv_common, 07-15 analyze_cv.py, 07-08 site-cohort fixtures"
provides:
  - "run_cv.py --pilot-g: V0 x lr grid x repeat 0 x every fold in one gpu_session; pilot_g.json (pilot-g/1.0) with the pre-registered choice and projection; run kind pilot_g_v0"
  - "run_cv.py --record-pilot-g RUN_DIR: amendment v2 plus the derived shared-hparams file, check_amendment == [] printed"
  - "cv/reproducibility.json (repeat 0 vs the pilot's chosen-lr arm, flag at max |delta| > 0.02) and an in-process analyze_cv call that finishes every complete CV run"
  - "REPORT.md of a v2 run states 'lr chosen on V0 repeat 0; its CV score is slightly optimistic'"
affects: [07-18 refit_model, 07-21 real pilot-G and CV run, phase-09 run_ablation]

actuals:
  tokens: 16500
  tasks: 3
  commits: 3

tech-stack:
  added: []
  patterns:
    - "the lr rule lives only in protocol.select_learning_rate; run_cv.py computes display statistics but never compares learning rates"
    - "pilot and CV invocations share one helper set (gpu session, lease/lock blocks, run-dir creation, final test-id scan)"
    - "a complete CV run calls analyze_cv.main in process with stdout/stderr captured, so run_cv stdout stays one JSON object"

key-files:
  created: []
  modified:
    - experiments/run_cv.py
    - experiments/analyze_cv.py
    - experiments/cv_common.py
    - experiments/tests/test_run_cv.py
    - experiments/tests/test_analyze_cv.py

key-decisions:
  - "Pilot units use model ids <prefix>__pg{i}_r0f{k} under pilot_g/lr{i}/fold_{k}_rep_0/; a diverged pilot unit is an undefined fold AUC (excluded and counted) and the pilot goes on"
  - "Pilot fold AUC is computed from the unit's OOF rows with cv_analysis.unit_metrics (the same ROC-AUC the CV analysis uses); the unit report only carries macro_auroc, not roc_auc"
  - "Projection uses the chosen arm's median unit seconds; v0_cv_hours scales by the number of units of the frozen split (15 for the real cohort, 6 for the reduced synthetic one), phase9_hours by 126 x 1.5, refit_hours by n_dev / mean(|unit train| + |unit inner val|)"
  - "--pilot-g refuses --resume, --repeats and --folds (the pilot is all-or-nothing); --record-pilot-g is argparse-mutually-exclusive with --pilot-g and refuses --preflight, --check-protocol, --resume, --repeats, --folds"
  - "--record-pilot-g exits 3 for sha / amendment / rule mismatches (pilot ran under another protocol or split, chosen_lr not following the rule) and 2 for state problems (already amended, wrong run kind, outside the runs dir); a real cohort also needs a tracked, clean v1"
  - "reproducibility.json is tolerant of a pilot summary without fold AUCs (the 07-08 fixture): comparable false, nothing flagged; the flag uses a 1e-12 guard so exactly 0.02 is not flagged"
  - "The analysis runs only when every unit of the split completed; partial and resumed-incomplete runs write neither reproducibility.json nor REPORT.md"
  - "analyze_cv.py passes lr_selection to render_report_md for any protocol copy with version >= 2 and a set shared_hparams.learning_rate"

patterns-established:
  - "Hidden --n-boot / --probe-permutations on run_cv.py pass through to the in-process analysis (defaults are the pre-registered values)"
  - "pilot_g.json arms carry their fold ids so later comparisons never rely on list position"

requirements-completed: [BAS-02]

duration: 45min
completed: 2026-10-16
status: complete
---

# Phase 7 Plan 17: Pilot G, amendment v2 and the end-of-run analysis Summary

**run_cv.py now runs the pre-registered pilot-G learning-rate selection (select_learning_rate only), records it as protocol v2 plus the shared-hparams file, and finishes every complete CV run with a repeat-0 reproducibility check and the in-process analysis; the whole chain is proven on the synthetic world.**

## Performance

- **Duration:** ~45 min
- **Completed:** 2026-10-16
- **Tasks:** 3 (1 tracer, 2 auto/tdd)
- **Files modified:** 5 (run_cv.py, analyze_cv.py, cv_common.py, two test files)

## Accomplishments

- `--pilot-g` (protocol v1): `check_preregistration("pilot_g")`, then every grid lr x every fold of repeat 0 in one `gpu_session`; `pilot_g.json` holds per-lr fold AUC, mean, `n_undefined`, epoch seconds (median/p90), load share, epochs run, best epoch, unit seconds, the rule, `chosen_lr`, tie, delta, both split shas, the honest label and a projection. The choice comes only from `protocol.select_learning_rate`; an undefined mean writes the summary (status `undefined_mean`, no chosen lr) and exits 2.
- `--record-pilot-g RUN_DIR`: validates the pilot run (kind, honesty, test-id scan, split and held-out shas), calls `record_pilot_g`, re-loads both files and prints `check_amendment == []`, the v2 and shared-hparams shas and the "commit both files together" reminder.
- Complete CV runs write `cv/reproducibility.json` and call `analyze_cv.main` in process; `REPORT.md` of a v2 run carries the D-18 sentence.
- `test_run_cv_end_to_end_synthetic` drives freeze -> v1 -> pilot G -> record v2 -> CV -> analysis and checks every D-17 file, no split copy, OOF `n_dev x repeats` with `patient_key`, no test id in any file, SYNTHETIC-TESTED honesty and T > 0.

## Task Commits

1. **Task 1 (tracer): Pilot G end to end on the synthetic world** - `d6180b3` (feat)
2. **Task 2: --record-pilot-g writes amendment v2 and the shared-hparams file** - `7cc349e` (feat; RED confirmed by an argparse failure before the implementation, tests and code in one commit)
3. **Task 3: reproducibility.json, in-process analysis, full chain test** - `87f94fd` (feat; RED confirmed before the implementation)

The tracer gate ran in auto mode: the tracer `<verify>` was re-run after the Task 1 commit (4 passed) before the expansion tasks.

## Files Created/Modified

- `experiments/run_cv.py` - `--pilot-g`, `--record-pilot-g`, reproducibility payload, in-process analysis, shared run helpers
- `experiments/analyze_cv.py` - `_lr_selection` from the run's protocol copy into `render_report_md`
- `experiments/cv_common.py` - `write_cv_manifest` accepts a null learning rate and extra manifest keys
- `experiments/tests/test_run_cv.py` - 8 new tests (pilot rule + record, requires v1, refusals, undefined mean, record refusals, flag threshold, end to end, analysis failure propagation)
- `experiments/tests/test_analyze_cv.py` - reduced analysis flags for the in-process run, lr sentence assertion, refusal test clears the run's own analysis first

## Decisions Made

See `key-decisions` above. The two that matter downstream: the pilot fold AUC is the CV analysis' ROC-AUC computed from OOF rows, and `pilot_g.json` arms carry their fold ids.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Plan says unit reports hold `metrics.outer_val.roc_auc`; they hold `macro_auroc` only**
- **Found during:** Task 1
- **Fix:** fold AUC computed from the unit's OOF rows with `cv_analysis.unit_metrics(...)["roc_auc"]`, the identical definition the CV analysis uses, so pilot and CV values are comparable
- **Files modified:** experiments/run_cv.py
- **Committed in:** d6180b3

**2. [Rule 3 - Blocking] cv_common.py edited although not in the plan's files_modified**
- **Found during:** Task 1
- **Issue:** `write_cv_manifest` required a float learning rate and had no way to add pilot keys; a pilot run with an undefined mean has no lr
- **Fix:** `learning_rate: float | None` and an optional `extra` mapping (backward compatible)
- **Files modified:** experiments/cv_common.py
- **Committed in:** d6180b3

**3. [Rule 3 - Blocking] test_analyze_cv.py edited although not in the plan's files_modified**
- **Found during:** Task 3
- **Issue:** its `completed_run` helper completes a CV run, which now runs the analysis with the pre-registered 10000-resample bootstrap; one test asserted the absence of analysis files on a run that now has them
- **Fix:** pass the existing reduced `SMALL` flags to the helper's run, clear the run's own analysis files before the incomplete-run refusal test
- **Files modified:** experiments/tests/test_analyze_cv.py
- **Committed in:** 87f94fd

**4. [Rule 3 - Interpretation] Projection basis**
- `v0_cv_hours` uses the unit count of the frozen split (15 on the real cohort, as the plan states; 6 on the reduced synthetic split) and `refit_hours` scales by `n_dev / mean(|unit train| + |unit inner val|)` (the plan's "|refit train|" read as the refit's whole training-plus-inner-val set so numerator and denominator count the same slides).

---

**Total deviations:** 4 (3 blocking fixes outside the listed files, 1 interpretation)
**Impact on plan:** none on behavior or scope; all necessary to finish the planned tasks.

## Issues Encountered

- The fixture `make_v2_protocol` (07-08) writes a pilot_g.json without `per_lr`; reproducibility.json therefore tolerates a pilot without fold AUCs (comparable false) instead of failing, and the real chain test uses a real pilot.
- `ruff check` reports I001 on files whose import layout (local modules in a trailing block) predates this plan; left as is. `ruff --fix` was not used on the shipped files.

## Verification

- `cd experiments && ../src/backend/.venv/bin/python -m pytest -q -o pythonpath=../src/ai tests`: 378 passed (370 before this plan).
- All 15 CONTEXT test names exist across `test_run_cv.py` and `test_train_mil_contracts.py` and pass.
- `grep select_learning_rate experiments/run_cv.py` finds the single rule call; no other lr comparison exists in `run_cv.py`.
- No real training run was started; the real pilot-G run belongs to 07-21.

## User Setup Required

None - no external service configuration required.

## Threat Flags

None. `--record-pilot-g` takes its run directory only through `resolve_run_dir` (T-07-62), pilot runs never get a `REPORT.md` and carry the "not a performance estimate" label (T-07-63), and the lr choice is only `select_learning_rate` with v1 / clean-commit checks before and `check_amendment == []` after (T-07-61).

## Next Phase Readiness

- 07-18 (refit_model) and 07-21 (real pilot G -> record v2 -> V0 CV with its repeat-0 reproducibility check) can use these modes unchanged.
- 07-21 must commit `eval_protocol.yaml` and `tcga_nsclc_shared_hparams.yaml` together after `--record-pilot-g`, before the CV run (real cohorts check git-clean).

## Self-Check: PASSED

All five modified files exist; commits d6180b3, 7cc349e, 87f94fd exist; the full experiments suite is green.

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-16*
