---
phase: 18-hardening-packaging-final-documentation
plan: 32
subsystem: documentation
tags: [report, vietnamese, reproduction-deferred, test-counts, appendix-b, doc-levels, d-39, d-42, d-46, descope-2026-10-28]
status: complete

requires:
  - phase: 18-01
    provides: DOC-01 at I and the skipped fresh-venv bootstrap
  - phase: 18-29
    provides: report_sources.py, check_report_sources.py and the snapshot
  - phase: 18-30
    provides: docs/test-counts.json (the suite record)
  - phase: 18-34
    provides: report sections 13, 14, 16, 17 and Appendices B and C
provides:
  - "docs/v1-report.md sections 12 and 15, Appendix A rows S173-S199, final Appendix B levels for DOC-01..DOC-04"
  - "README and TODO status rows with the same final DOC levels"
  - "report checker reads a record's per-entry honesty level (tracked artefact without a top-level label)"
  - "paper question 1 (demo step 8) decision closed in sections 14.4, 16 and 17.3 and in TODO"
affects: [DOC-01, DOC-02, DOC-03, DOC-04, UI-05]

actuals:
  tokens: 10900   # chars/4 over the realized diff adb3fa1..1300af5 (43520 chars), before this SUMMARY
  tasks: 2
  commits: 3

key-files:
  created: []
  modified:
    - docs/v1-report.md
    - README.md
    - docs/TODO.md
    - src/ai/wsi_ai/evaluation/report_sources.py
    - src/ai/tests/test_report_sources.py

key-decisions:
  - "User decision 2026-10-29: paper question 1 stays in the demo script, presented as the safety guardrail working as designed (R-STAGE-01 fallback); no code change, no substitute question"
  - "User decision 2026-10-29: the 18-01 fresh-venv bootstrap is reported as skipped; the clean-venv install is stated as unproven"
  - "Final levels: DOC-01 I, DOC-02 I, DOC-03 I, DOC-04 I (partly met); UI-05 BLOCKED; nothing rounded up"

requirements-completed: [DOC-02, DOC-03]  # DOC-01 was already recorded at I by 18-01; DOC-04 is partly met and is NOT listed; whether the REQUIREMENTS boxes flip is the orchestrator's call

completed: 2026-10-29
---

# Phase 18 Plan 32: Report sections 12 and 15, final DOC levels Summary

**The Vietnamese v1 report is complete: section 12 states the scripted reproduction is deferred and the fresh-venv bootstrap was skipped, section 15 reports every suite from `docs/test-counts.json` with [S173]-[S199] including the two experiments host failures and the non-gating ruff gate, and Appendix B, README and TODO carry the same evidence-backed levels (DOC-01 I, DOC-02 I, DOC-03 I, DOC-04 I partly met, UI-05 BLOCKED); the checker exits 0.**

## Accomplishments

- **Section 12** (`Tái lập từ bản checkout sạch`): the scripted reproduction (`reproduce_v1`, R01-R12, `repro_v1.json`) is stated as deferred on 2026-10-28 (ADR-71) with no number and no evidence cited from it; the manual path is DEV_GUIDE section 14 (bootstrap.sh, doctor, run_demo.sh); 18-01's kept checklist is cited as supporting evidence only (`18-01-SUMMARY.md`, 672617b, 9b269d6); the fresh-venv bootstrap is reported as **skipped by the user (2026-10-29)**, so the clean-venv install is stated as unproven; the host caveat (no system `python3.12`, the venv runtime is another application's cached Python 3.12) is given without a patch version.
- **Section 15**: a 9-row table (passed, failed, skipped, gating) with an [Sxx] on every cell (S173-S199, pointers `/suites/{0..8}/{passed,failed,skipped}` of the tracked `docs/test-counts.json`); the record's `commit` 0f8f885 and `dirty: true`; the two experiments failures by id (`test_ablation.py::test_real_ablation_config_is_pinned_and_materialises`, `test_evaluate_test.py::test_real_heldout_plan_is_pinned`) with the host reason (split files re-derived after the `data` restore, same slides, folds and test set, different file sha, tests still compare to the original pins); the skip reasons by kind without counts; the ruff gate as non-gating with the engine.py F401/F841 exemption (user decision 1) and its basis; the commands from the record and the other Phase 18 commands.
- **Appendix B** (and its intro): DOC-01 I (reason: R not reached), DOC-02 I, DOC-03 I, DOC-04 I (partly met). Snapshot re-run: `experiments/benchmarks/v1_report_sources.json` is unchanged (124 rows) because no new row cites a git-ignored source.
- **README** and **TODO**: a new README status row and rewritten paragraph; the TODO "Documentation (Phase 18)" row, the closing note, U-9, the clean-venv caveat, and the demo-rehearsal caveat. No count marker was touched.
- **Paper question 1** (user decision 2026-10-29, "Keep it, presented as an honest moment"): section 16 step 8 now says the live-LLM outcome is the R-STAGE-01 safety fallback, "the guardrail working as designed, an honest moment, not a failure to hide", and the fallback cell says "decided by the user on 2026-10-29: keep, do not change the question or the code"; section 17.3's "open decision for 18-32" bullet is now "decided, no longer open (user, 2026-10-29)"; section 14.4 carries the same decision; the TODO demo-rehearsal item says "Decided by the user on 2026-10-29: keep it".

## Final levels

| Requirement | Level | Evidence | Where written |
|-------------|-------|----------|---------------|
| DOC-01 | I (target R, not reached) | `18-01-SUMMARY.md` (672617b, 9b269d6): release check ok, named tests green; scripted reproduction (18-15/16/31) and profiling (18-22/23) deferred 2026-10-28; fresh-venv bootstrap skipped | report section 12 and Appendix B; README row and paragraph; TODO row, caveats |
| DOC-02 | I (target I, met) | owners 18-24, 18-25, 18-26, 18-28 (all `requirements-completed: [DOC-02]`); the 21 docs tests pass | Appendix B; README; TODO |
| DOC-03 | I (target I, met) | all 22 sections written, `check_report_sources.py check ... --verify-origins` exit 0; U-9 review still pending (blocks the final sign-off, not the level) | Appendix B; README; TODO |
| DOC-04 | I, **partly met** (target I,S not reached) | `docs/test-counts.json` (18-30, `requirements-completed: []`): `experiments` has 2 failures (split-sha pins after the `data` restore); S and "all suites green" not claimed; ruff gate non-gating | report section 15 and Appendix B; README; TODO |
| UI-05 | BLOCKED | U-6: no native Vietnamese review sign-off; Appendix B row unchanged (level I for the toolchain, reason says BLOCKED) | report 14.2, 17.1 and Appendix B; README row; TODO row |

## Checker and tests

- `check_report_sources.py check docs/v1-report.md --requirements .planning/REQUIREMENTS.md --verify-origins`: `ok: true`, exit 0, no issues. `snapshot` re-run first: 124 rows, no issue, file unchanged.
- `[Sxx]` markers in the report: 199 distinct (S1-S199); snapshot rows: 124.
- Tests (all with `TMPDIR=/home/khangpt4/.cache/gsd-pytest-tmp`, default addopts): `src/backend/tests/test_docs_consistency.py` 21 passed, none skipped (includes `test_quoted_test_counts_match_record`); `src/ai` `tests/test_datasets_docs.py` and `tests/test_report_sources.py` 27 passed (9 and 18); `experiments` `tests/test_check_report_sources.py` and `tests/test_benchmark_json_hygiene.py` 15 passed. No full suite was run.

## Task Commits

1. **Rule 3 fix (before Task 1):** `11cf818` fix(18-32): report checker reads a record's per-entry honesty level
2. **Task 1 (tracer; stop waived by the user):** `bcf34dd` docs(18-32): report sections 12 and 15, final Appendix B levels and the closed demo decision
3. **Task 2:** `1300af5` docs(18-32): final DOC-01..DOC-04 levels in README and TODO, demo decision closed

**Plan metadata:** the commit of this SUMMARY. STATE.md, ROADMAP.md and REQUIREMENTS.md are the orchestrator's and were not touched.

## Task 2 human check (demo rehearsal)

Queued for the end-of-phase human check. I did not run the app and did not rehearse. Report section 17.3 says the user's rehearsal is not done yet and that its outcome goes in the SUMMARY of this plan, not into the report.

## Deviations from Plan

**1. [Rule 3 - Blocking] The report checker could not accept a tracked artefact with per-entry honesty labels**
- **Found during:** Task 1 (first Appendix A row into `docs/test-counts.json`)
- **Issue:** `check_sources` required a top-level `honesty_level` and failed every row with `artefact_honesty_missing`; `docs/test-counts.json` labels each suite (`suites[i].honesty_level`) and has no top-level label, so the plan's premise "a tracked Appendix A row, no snapshot origin needed" could not pass.
- **Fix:** `_artefact_level(doc, pointer)` falls back to the nearest enclosing object on the pointer path that has a `honesty_level` when the top level has none; a top-level label still wins and an unlabelled path is still `artefact_honesty_missing`. Test-first (`test_per_entry_honesty_level_of_a_record_without_a_top_level_label`, RED then GREEN). The record file was not changed.
- **Files modified:** `src/ai/wsi_ai/evaluation/report_sources.py`, `src/ai/tests/test_report_sources.py` (outside the plan's `files_modified`; neither is a frozen-pattern file). **Commit:** `11cf818`.

**2. [Rule 2 - honesty gap] The ruff findings count has no [Sxx]**
- **Issue:** the findings count (100) exists only inside the record's `conditions` string and the baseline (80) in `18-BASELINE.json`, which has no honesty label; neither can back a checker row (`_cell_matches` compares a number to a numeric value).
- **Fix:** section 15 states both numbers and says explicitly that they have no [Sxx] and Appendix A does not prove them; every other number in sections 12 and 15 carries one. The checker passes. If the user prefers, drop the two numbers from the prose.
- **Orchestrator follow-up (2026-10-29):** the two numbers were dropped from the prose to keep the report rule "every number carries an [Sxx]"; section 15 now points the reader to the record's `conditions` field and 18-BASELINE.json instead. Checker re-run: exit 0; docs tests 21 passed.

**3. [Rule 1 - privacy scan] `data/` tripped PATH_LIKE**
- Two lines said "`data/`"; the forbidden-content scan flags that. Reworded to "cây `data`" before the Task 1 commit.

## Authentication gates

None.

## Known Stubs

None.

## Threat Flags

None. No new endpoint, auth path or file access; the checker change reads an already-loaded JSON document.

## Notes for the orchestrator

- `requirements-completed: [DOC-02, DOC-03]`. DOC-01 is at I (recorded by 18-01) and DOC-04 is partly met, so neither is claimed here. The U-9 user review of the report is still open (documented in TODO and section 17.2).
- DEV_GUIDE and `.planning/REQUIREMENTS.md` were not edited. The report and README cite section 14 of DEV_GUIDE and `docs/test-counts.json` as they are.

## Self-Check: PASSED

- Files exist: `docs/v1-report.md`, `README.md`, `docs/TODO.md`, `src/ai/wsi_ai/evaluation/report_sources.py`, `src/ai/tests/test_report_sources.py`.
- Commits exist: `11cf818`, `bcf34dd`, `1300af5`.
