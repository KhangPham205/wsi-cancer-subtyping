---
phase: 10-explainability-screening-output-ui
plan: 36
subsystem: experiments
tags: [gap-closure, experiments, cli, held-out, r-49, xr-15, honesty, cr-ai-01]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "10-VERIFICATION gap 2 (CR-AI-01): synthetic main model plus trained folds skipped the development-split proof"
provides:
  - "attention_checks.py label guard reads every model's provenance (provenances != {PROVENANCE_SYNTHETIC})"
  - "Mixed synthetic and trained provenance runs are refused with exit 2 (error config) before any inference, label, feature or result file is opened"
  - "honesty_level is the level of the one shared provenance; RunManifestError maps to exit 3 (error provenance)"
  - "Regression tests for CR-AI-01, WR-AI-08 (patient-level leakage) and WR-AI-09 (unconditional no-overwrite)"
affects: [10-39 (full experiments suite), 16 (consumes the attention-check library)]

actuals:
  tokens: 4200
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Guard on the provenance set of the whole run, not on the registered model alone"
    - "Pin make_run_id in tests so a no-overwrite assertion can never be skipped by a minute rollover"

key-files:
  created: []
  modified:
    - experiments/attention_checks.py
    - experiments/tests/test_attention_checks_cli.py

key-decisions:
  - "Mixed-provenance runs are refused (exit 2) instead of labelled with the least honest level: with synthetic and trained weights in one run neither SYNTHETIC-TESTED (under-reports real-data contact) nor TRAINED-ON-REAL (over-claims the synthetic model's numbers) is true, and no legitimate use mixes them, so every accepted run carries exactly one provenance level"
  - "Tracer gate satisfied by re-running the tracer verify (whole CLI test file) after the commit, not a human-verify stop: the verify is fully automated pytest"

requirements-completed: [XAI-06]

duration: 6 min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 36: Attention-check CLI provenance guard Summary

**attention_checks.py now refuses any run in which a trained model could read an unproven slide: the --label-csv guard checks all models' provenance, mixed synthetic and trained runs exit 2, and the honesty label is the single shared provenance's level.**

## Performance

- **Duration:** 6 min
- **Started:** 2026-10-19T19:28:00Z (approx.)
- **Completed:** 2026-10-19T19:35:00Z
- **Tasks:** 2
- **Files modified:** 2

## Accomplishments

- Closed CR-AI-01: a synthetic registered model with trained `--fold-checkpoint` models and no `--label-csv` exits 2 before anything is loaded and creates no run directory.
- Honesty is computed once from the single remaining provenance; the any-synthetic shortcut is gone, so a run in which trained weights ran can never be labelled SYNTHETIC-TESTED.
- WR-AI-08: the patient-level clause of `_require_dev_slides` is now pinned by a test that fails without it.
- WR-AI-09: the overwrite test pins the run id and asserts EXIT_INTEGRITY unconditionally, with `attention_checks.json` byte-identical.

## Task Commits

1. **Task 1: refuse trained models without the split proof and mixed-provenance runs** - `8fa2266` (fix)
2. **Task 2: single honesty level, patient-level, overwrite tests, docstring** - `7f42e46` (fix)

**Plan metadata:** committed with this SUMMARY (docs: complete plan).

## RED evidence (Task 1)

Before the guard change, `test_cli_refuses_trained_fold_with_synthetic_main_without_labels` failed: `cli.main` returned 0, wrote
a run directory `..._attention_checks_c12e23f3` with `"honesty_level": "SYNTHETIC-TESTED"` and `"split_check": "not_performed"`
although the two fold models were `trained_on_labeled_data`. After the change the file passed 15/15.

## Mutation check (Task 2, WR-AI-08)

Removed ` or dataset.patient_group_id(sample) in test_patients` from `_require_dev_slides` (one-off, via sed, backed up and
restored; `git diff` empty afterwards). Result: only `test_cli_refuses_patient_with_a_test_slide` failed (1 failed, 17 passed), including
`test_cli_refuses_test_split_without_grant`, which still passes because its slide is itself split test. So the new test is the one
that pins the patient-level clause.

## Test counts

`experiments/tests/test_attention_checks_cli.py`: 14 tests before the plan, 18 after (four added: `test_cli_refuses_trained_fold_with_synthetic_main_without_labels`,
`test_cli_refuses_mixed_provenance_even_with_labels`, `test_cli_trained_run_with_dev_labels_is_trained_on_real`,
`test_cli_refuses_patient_with_a_test_slide`; `test_cli_never_overwrites_an_existing_run` rewritten), all 18 pass. The full experiments suite
runs in 10-39.

## Files Created/Modified

- `experiments/attention_checks.py` - all-models label guard, mixed-provenance refusal, single-provenance honesty, docstring
- `experiments/tests/test_attention_checks_cli.py` - four new tests and the rewritten overwrite test

## Decisions Made

See key-decisions: mixed-provenance runs are refused rather than labelled with a "least honest" level (planner decision from the plan, recorded and
implemented as written).

## Deviations from Plan

None - plan executed exactly as written. Note on test ordering: because Task 1's guard already refuses mixed provenance, the Task 2 tests
for mixed-with-labels, trained-with-labels and patient leakage passed on first run (they pin existing or just-added behaviour); only the
rewritten overwrite test and the honesty change are new behaviour, and the patient test was verified with the mutation check above.

## Issues Encountered

None. `ruff check` reports 5 findings on the two files (import-block sorting, UP031, PLW1510, PERF102); all pre-existing and out of scope
(the import-order finding also exists on the file at its pre-plan revision).

## Known Stubs

None.

## Threat Flags

None. No new endpoint, auth path or file-access pattern; the change only tightens argument validation (T-10-36-01..04 mitigated).

## Acceptance criteria

- `grep -c "provenances != {PROVENANCE_SYNTHETIC}" experiments/attention_checks.py` = 1 (PASS)
- `grep -c "if cli.main(argv) == cli.EXIT_INTEGRITY" experiments/tests/test_attention_checks_cli.py` = 0 (PASS)
- `grep -cE "new[-_]test[-_]access|TestLock|test_lock|acquire_test" experiments/attention_checks.py` = 0 (PASS)
- `pytest tests/test_attention_checks_cli.py -q` = 18 passed (PASS)

## Next Phase Readiness

Gap 2 (CR-AI-01) is closed in code. Ready for the next gap-closure plan; the full experiments suite is run in 10-39.

## Self-Check: PASSED

- `experiments/attention_checks.py` and `experiments/tests/test_attention_checks_cli.py` exist; commits `8fa2266` and `7f42e46` found in git log.

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*
