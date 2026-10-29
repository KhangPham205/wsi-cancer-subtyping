---
phase: 18-hardening-packaging-final-documentation
plan: 34
subsystem: documentation
tags: [report, vietnamese, d-42, d-43, d-46, report-sources, provenance, honesty, appendix-b]

requires:
  - phase: 18-29
    provides: first part of docs/v1-report.md, the 124-row snapshot and the S-ID numbering (S1-S162)
  - phase: 18-27
    provides: demo_smoke_v1.json (REAL-VERIFIED, mechanics only) and the demo roles in release_v1.yaml
  - phase: 18-28
    provides: docs/TODO.md "v1.0 status" levels and the deferred-work list
provides:
  - "docs/v1-report.md sections 13, 14, 16, 17 and Appendices B and C"
  - "Appendix B: all 96 v1 REQ-IDs exactly once with the level reached and a reason where below target or not closed"
  - "Appendix A rows S163-S172 (demo API response times from demo_smoke_v1.json)"
  - "check_report_sources.py check --verify-origins exits 0"
affects: [18-32, DOC-03]

actuals:
  tokens: 12000
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "A section 14 or 17 fact with a count (Phase 17 router limitations) is named, not counted, and points to docs/TODO.md, so no number is left without an [Sxx]"
    - "Demo step times are the measured API response times of the 18-27 rehearsal; steps with no measurement show a dash"

key-files:
  created: []
  modified:
    - docs/v1-report.md

key-decisions:
  - "Appendix B shows the level reached by the part already done for requirements that are still open (DOC-01 to DOC-04 at I, UI-05 at I for the review toolchain); the reason column says BLOCKED or in progress, because the checker only accepts the letters I S R L in the level column"
  - "The a-priori 'delta below 0.04 AUROC undetectable' figure from D-43 is not repeated; section 14 uses the observed held-out CI of the delta AUC (S138, S139, S145, S146), because docs/phase4-report.md measured a larger detectable delta than that plan label"
  - "Requirement levels follow docs/TODO.md 'v1.0 status' (verified 2026-10-29) where REQUIREMENTS.md traceability rows still read Pending for Phases 12-15"

patterns-established:
  - "Appendix C lists the ADR log from the DECISIONS.md headings (ADR-1..ADR-72) so the list cannot drift from the log"

requirements-completed: []  # DOC-03 is declared by this plan, but it stays in progress: sections 12 and 15 (18-32) and the U-9 review are still open

coverage:
  - id: D1
    description: "Sections 13 (P1-P11 and R-24 extras) and 14 (union of limitations, de-scope items, paper section 7 marked addressed or not) written, every number carrying an existing [Sxx]"
    requirement: "DOC-03"
    verification:
      - kind: other
        ref: "experiments/check_report_sources.py check docs/v1-report.md --requirements .planning/REQUIREMENTS.md --verify-origins (after task 1: only requirement_missing)"
        status: pass
    human_judgment: true
    rationale: "Whether each reason and limitation is accurate and honestly worded is a judgment; the checker proves provenance and forbidden-content rules only"
  - id: D2
    description: "Section 16 demo script (11 steps) with action, expected observation, measured API time (S163-S172) and fallback; section 17 blockers, open user actions and deferred work with destinations"
    requirement: "DOC-03"
    verification:
      - kind: other
        ref: "check_report_sources.py check --verify-origins exit 0; S163-S172 resolve to demo_smoke_v1.json"
        status: pass
    human_judgment: true
    rationale: "The script has not been walked through by a presenter; the observations restate D-46 and the 18-27 rehearsal"
  - id: D3
    description: "Appendix B lists all 96 v1 REQ-IDs exactly once; Appendix C lists ADR-1..ADR-72 and the artefacts"
    requirement: "DOC-03"
    verification:
      - kind: other
        ref: "check_report_sources.py check --requirements .planning/REQUIREMENTS.md (no requirement_missing, requirement_repeated, level_invalid or level_below_target_without_reason)"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_docs_consistency.py (19 passed, includes test_adr_references_resolve and the host-path scan)"
        status: pass
    human_judgment: true
    rationale: "The levels are taken from REQUIREMENTS.md and docs/TODO.md; a reader should confirm none is rounded up"

duration: "about 30 min (approximate; no start epoch was recorded)"
completed: 2026-10-29
status: complete
---

# Phase 18 Plan 34: Second part of the Vietnamese final report Summary

**Vietnamese `docs/v1-report.md` now has sections 13, 14, 16, 17 and Appendices B and C: P1-P11 deviations, a union of limitations with the de-scope items, an 11-step demo script timed from the real rehearsal, blockers and deferred work, all 96 requirements at the level actually reached, and the ADR-1..ADR-72 log; the provenance checker with origin verification exits 0.**

## Performance

- **Duration:** about 30 min (approximate)
- **Completed:** 2026-10-29
- **Tasks:** 2 (the first is the tracer; its interactive stop was waived by the caller)
- **Files modified:** 1 (`docs/v1-report.md`; the snapshot and `report_sources.py` needed no change)

## Accomplishments

- **Section 13.** P1-P11 table (paper, this system, reason, ADRs) plus the six R-24 extras (symmetric branch alignment, GAP, bicubic resize, no image augmentation, one bag per step, corrected paired statistics).
- **Section 14.** Five subsections: data and vision model, explanation and UI, RAG and safety (Phase 17, dev-only), system and deployment, and a table marking each limitation the paper admits as addressed, partly addressed or not addressed. It carries the gold-set label verbatim with "not clinician-validated", the router limitations (named, counts left in `docs/TODO.md`), the missing CJK guard, the near-vacuous dev escape gate, the unproven clean-venv install, the data tree loss and restore, the release freeze that needs Ollama, and the demo rehearsal without `--live-llm`.
- **Section 16.** 11 steps from `run_demo.sh` to the misprediction case and the assistant-status check, each with action, expected observation, time and fallback. The time column holds the measured API response times from the 18-27 rehearsal (S163-S172); steps with no measurement show a dash. Step 8 states the open R-STAGE-01 question.
- **Section 17.** Blockers, the open user actions (U-1, U-2, U-5 to U-10; U-3 and U-4 decided), other open items, the deferred plans with destinations (17-41..17-48, 18-15/16/31, 18-22/23, 18-17/18/19/33 and the `gold.py` decision), and Phases 19 and 20 as future work.
- **Appendix B.** 96 rows, each ID once. Levels reached: I,S 48 · I,S,R 19 · I 10 · R 9 · L 6 · I,R 2 · L,R 2. Highest letter per row: S 48, R 30, I 10, L 8.
- **Appendix C.** ADR-1..ADR-72 generated from the `docs/DECISIONS.md` headings (ADR-A is ADR-71, ADR-B is ADR-72) and the artefact table.
- **Checker.** `check docs/v1-report.md --requirements .planning/REQUIREMENTS.md --verify-origins` exits 0 with no issues, so sections 12 and 15 add nothing the checker demands.
- **Counts.** Appendix A now has 172 rows (162 plus S163-S172); the body has 234 `[Sxx]` marker occurrences outside Appendices A and B; the snapshot still has 124 rows (no new git-ignored source).

## Task Commits

1. **Task 1 (tracer): sections 13 and 14** - `3208232` (docs)
2. **Task 2: sections 16 and 17, Appendices B and C, S163-S172** - `6805ec6` (docs)

**Plan metadata:** the commit that adds this SUMMARY (docs: complete plan).

## Files Created/Modified

- `docs/v1-report.md` - sections 13, 14, 16, 17, Appendices B and C, ten new Appendix A rows

## Decisions Made

- Appendix B puts the letter reached by the finished part for requirements that are still open, with BLOCKED, NOT MET, Partial or "đang thực hiện" at the start of the reason, because the level column only accepts `I S R L`. DOC-01 reads I (the scripted setup parts exist; 18-01 closes it at I; R is not claimed), DOC-02/03/04 read I, UI-05 reads I with the reason **BLOCKED**.
- The report keeps the Phase 17 router counts out of the body and points to `docs/TODO.md`, in line with section 10, so every number in the report still resolves to an [Sxx].
- The D-43 label "delta below 0.04 AUROC is undetectable" is replaced by the observed held-out confidence intervals of the delta AUC.
- Levels come from `docs/TODO.md` "v1.0 status" where `.planning/REQUIREMENTS.md` traceability is stale (Phases 12 to 15 still read Pending there).

## Deviations from Plan

**1. [Plan allowance] Demo step times are measured API response times, not presentation times**
- **Found during:** Task 2 (section 16)
- **Issue:** D-46 asks for a time per step, but the report's rule is that every number resolves to an artefact, and no artefact measures presentation time.
- **Fix:** the time column holds the API response time of the matching rehearsal check (`demo_smoke_v1.json`, S163-S172) and a dash where none exists; the section says it is not presentation time.
- **Files modified:** `docs/v1-report.md`
- **Verification:** the checker resolves S163-S172 against the tracked benchmark.
- **Committed in:** `6805ec6`

**2. [Plan allowance] The 0.04 AUROC detectability figure is not repeated**
- **Found during:** Task 1 (section 14)
- **Issue:** D-43 lists "delta below 0.04 AUROC undetectable"; `docs/phase4-report.md` measured a larger detectable delta than that figure and `docs/DECISIONS.md` calls 0.04 an a-priori label.
- **Fix:** section 14 cites the observed held-out CI of the delta AUC (S138, S139, S145, S146) instead.
- **Committed in:** `3208232`

**3. [Rule 1 - Bug] A path-like token tripped the forbidden-content scan**
- **Found during:** Task 1
- **Issue:** the words "cây `data/`" matched `PATH_LIKE`, giving `forbidden_content` and `published_scan_refused`.
- **Fix:** reworded to "cây dữ liệu `data`" before the first commit.
- **Verification:** the checker reported only `requirement_missing` afterwards.
- **Committed in:** `3208232` (the fix was made before the commit)

**Total deviations:** 1 bug fixed before commit, 2 recorded plan allowances. **Impact:** none on scope.

## Issues Encountered

- `REQUIREMENTS.md` traceability still says Pending for Phases 12 to 15 while `docs/TODO.md` (verified 2026-10-29) has the levels; this plan does not edit `REQUIREMENTS.md`, so the orchestrator may want to reconcile it.

## Verification

- Checker: `check docs/v1-report.md --requirements .planning/REQUIREMENTS.md --verify-origins` exit 0, no issues. `snapshot` rewrote the same 124 rows, so `experiments/benchmarks/v1_report_sources.json` is unchanged.
- Backend `tests/test_docs_consistency.py`: 19 passed. Experiments `tests/test_benchmark_json_hygiene.py`: 10 passed.
- Full backend suite (detached): 911 collected, 898 passed, 13 skipped, 0 failures (baseline 898 passed, 13 skipped).
- `src/ai` `test_report_sources.py` and the experiments report-checker tests were not run: `report_sources.py`, the snapshot and the checker CLI were not touched.
- Frozen-tree check: `docs/v1-report.md` matches no entry of `DEFAULT_FROZEN_PATTERNS` in `src/ai/wsi_ai/release.py`; no frozen file changed.

## Known Stubs

Sections 12 and 15 of the report still hold owner notes for 18-32 (reproduction text and test counts). They are intentional and pre-date this plan; they hold no number. No stub was added.

## Threat Flags

None. The edit adds prose and ten rows that cite an existing tracked benchmark; no endpoint, file access path or schema.

## Next Phase Readiness

- 18-32 writes sections 12 and 15, sets the final levels of DOC-01 to DOC-04 in Appendix B (rows say "final level set in 18-32"), and decides the open question of demo step 8 (paper question 1 ends in R-STAGE-01 with the live LLM).
- If 18-32 adds a number, it needs an [Sxx] and a re-run of `check_report_sources.py snapshot`, then `check ... --verify-origins`.

## Self-Check: PASSED

- FOUND: `docs/v1-report.md` and this SUMMARY
- FOUND commits: `3208232`, `6805ec6`

---
*Phase: 18-hardening-packaging-final-documentation*
*Completed: 2026-10-29*
