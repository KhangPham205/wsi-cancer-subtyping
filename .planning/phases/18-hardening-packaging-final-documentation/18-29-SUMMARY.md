---
phase: 18-hardening-packaging-final-documentation
plan: 29
subsystem: documentation
tags: [report, vietnamese, d-39, d-40, d-41, d-42, d-43, d-46, report-sources, provenance, honesty]

requires:
  - phase: 18-11
    provides: report_sources.py and check_report_sources.py (parse, check, snapshot, verify origins)
  - phase: 16
    provides: held-out run (accessed once), paper_reference_values.yaml
  - phase: 18-27
    provides: demo_smoke_v1.json rehearsal record
provides:
  - "docs/v1-report.md first part: header, 22 D-40 headings, status table, section 3 paper-vs-ours table, sections 1-2 and 4-11, closing acknowledgement"
  - "experiments/benchmarks/v1_report_sources.json: report-sources/1 snapshot, 124 rows of git-ignored Phase 7, 9 and 16 sources"
  - "six ORIGIN_ARTIFACTS entries in report_sources.py"
  - "test_v1_report_has_required_sections (+ blindness check)"
affects: [18-32, 18-34]

actuals:
  tokens: 31000
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Report numbers are generated from the artefacts (value, decimals, S-ID, Appendix A row from one registry), never typed"
    - "Git-ignored run artefacts are cited through the committed snapshot with origin=<logical>#<pointer> notes"

key-files:
  created:
    - docs/v1-report.md
    - experiments/benchmarks/v1_report_sources.json
  modified:
    - src/ai/wsi_ai/evaluation/report_sources.py
    - src/backend/tests/test_docs_consistency.py
    - experiments/configs/paper_reference_values.yaml
    - README.md
    - AGENTS.md
    - docs/PLAN.md

key-decisions:
  - "Section 3 metric cells show our values as percent next to the paper's percent; Appendix A keeps the raw fraction (unit 'fraction')"
  - "Phase 17 dev numbers are omitted from the report (allowed by the plan); section 10 points to docs/phase17-dev-summary.md and ADR-63..ADR-70"
  - "heatmap_overhead.json and report_render.json are named in section 11 but not cited numerically: they carry honesty per entry, not at the top, which the checker requires"
  - "requirements-completed left empty: DOC-03 completes only when 18-32 and 18-34 finish the report and the checker exits 0"

patterns-established:
  - "Vietnamese report with English identifiers; decimal point stated in the header; slides by role only"

requirements-completed: []  # DOC-03 is declared by this plan and by 18-34; the report is incomplete until the checker exits 0 (Appendix B)

coverage:
  - id: D1
    description: "docs/v1-report.md has the 22 D-40 headings verbatim and in order"
    requirement: "DOC-03"
    verification:
      - kind: unit
        ref: "src/backend/tests/test_docs_consistency.py#test_v1_report_has_required_sections"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_docs_consistency.py#test_v1_report_heading_check_is_not_blind"
        status: pass
    human_judgment: false
  - id: D2
    description: "Every number in the written sections is followed by [Sxx] and resolves through Appendix A to a tracked artefact or a sha256-verified snapshot row"
    requirement: "DOC-03"
    verification:
      - kind: other
        ref: "experiments/check_report_sources.py check docs/v1-report.md --requirements .planning/REQUIREMENTS.md --verify-origins (only requirement_missing, 96 issues, Appendix B for 18-34)"
        status: pass
    human_judgment: false
  - id: D3
    description: "Section 3 paper-vs-ours table with BLOCKED RAG, safety and latency cells and the small-n wording"
    requirement: "DOC-03"
    verification: []
    human_judgment: true
    rationale: "Whether each cell's wording is honest and readable for a Vietnamese reader is a judgment; the checker proves provenance and level only"
  - id: D4
    description: "Sections 1-2, 4-11 and the closing acknowledgement written; sections 12-17 and Appendices B, C hold owner notes"
    requirement: "DOC-03"
    verification:
      - kind: other
        ref: "check_acknowledgement part of check_report_sources.py (TCGA_ACKNOWLEDGEMENT and GDC_CITATION verbatim)"
        status: pass
    human_judgment: true
    rationale: "Prose accuracy against ADRs and README could only be spot-checked by the author"

duration: 25min
completed: 2026-10-29
status: complete
---

# Phase 18 Plan 29: First part of the Vietnamese final report Summary

**Vietnamese `docs/v1-report.md` (header, 22 headings, status table, section 3 paper-vs-ours table, sections 1-2 and 4-11, closing acknowledgement) with 162 sourced numbers, a 124-row sha256-verified snapshot of the git-ignored vision sources, and a heading-structure test.**

## Performance

- **Duration:** about 25 min (the targeted and full test runs took about 11 of them)
- **Started:** 2026-10-29T05:31Z (approximate)
- **Completed:** 2026-10-29T06:00Z (approximate)
- **Tasks:** 2 (the first is the tracer; its stop was waived by the caller)
- **Files modified:** 8

## Accomplishments

- **Report written (437 lines).** Header with the decimal point (dot), status table, all 22 D-40 headings, section 3 and sections 1-2, 4-11, plus the closing section with `TCGA_ACKNOWLEDGEMENT` and `GDC_CITATION` verbatim. Sections 12 and 15 (18-32) and 13, 14, 16, 17 and Appendices B, C (18-34) are headings with a note naming the owner and the content.
- **Section 3 table.** 29 rows. Cells with values (all TRAINED-ON-REAL, held-out estimate or model selection estimate, with CI, n and CI method): best accuracy, CV accuracy, per-class ROC-AUC/PR-AUC, the four Table-5 rows against V1-V4, V0 and V5 rows, calibration (T and Brier). Paper values come from `paper_reference_values.yaml` with `comparable: false`. BLOCKED cells (value and artefact "—"): safety metrics, RAG evaluation, latency/systems. Non-metric rows (modality, classes, split, encoders, fusion, MIL, interpretability, training config, statistics, query formulation, embedding, corpus, KG, LLM, outputs, languages) are text with ADR references and no unsourced number.
- **Provenance.** 162 Appendix A rows (38 body-side S-IDs are BLOCKED or tracked, 124 resolve through the snapshot), 204 `[Sxx]` marker occurrences in the body. `check_report_sources.py snapshot` wrote 124 rows; `check ... --verify-origins` reports only `requirement_missing` (96, Appendix B owned by 18-34). Sources, forbidden-content, acknowledgement and origin checks all pass.
- **Test.** `test_v1_report_has_required_sections` plus `test_v1_report_heading_check_is_not_blind`.

## Task Commits

1. **Task 1: header, 22 headings, section 3 table, snapshot, ORIGIN_ARTIFACTS, test** - `05b2005` (docs)
2. **Task 2: sections 1-2, 4-11, closing, README/AGENTS/PLAN links** - `2d9ab42` (docs)

**Plan metadata:** the commit that adds this SUMMARY (docs: complete plan).

## Files Created/Modified

- `docs/v1-report.md` - the report, first part
- `experiments/benchmarks/v1_report_sources.json` - `report-sources/1` snapshot (124 rows; origins are logical names plus sha256, no paths)
- `src/ai/wsi_ai/evaluation/report_sources.py` - `ORIGIN_ARTIFACTS`: `phase16_heldout_metrics`, `phase16_heldout_calibration`, `phase16_heldout_comparisons`, `phase9_table5`, `phase9_comparisons`, `phase7_features_manifest`
- `src/backend/tests/test_docs_consistency.py` - the two report-structure tests
- `experiments/configs/paper_reference_values.yaml` - one top-level key (see deviation 1)
- `README.md`, `AGENTS.md`, `docs/PLAN.md` - the report mentions are now relative links and the "does not exist yet" wording is replaced by the true state

## Decisions Made

- Our section 3 values are shown as percent beside the paper's percent so a reader compares like with like; Appendix A holds the raw fraction with unit `fraction` and the body `%` rendering is checked by the existing times-100 rule.
- Phase 17 dev numbers are omitted. No tracked artefact with a top-level `honesty_level` holds them, and the plan allows omission; section 10 points to `docs/phase17-dev-summary.md`.
- Section 11 cites only benchmark JSON with a top-level honesty level: arbitration, GPU lease, LLM runtime, retrieval real smoke (684 of 684 provenance rechecks, section 7), heatmap frame time (SYNTHETIC-TESTED, labelled as a system measurement on a synthetic fixture) and the demo smoke statuses. Bottleneck table, performance fixes and the systems campaign are `not_measured` with their deferred owners.
- Host caveat recorded in section 4: data restored after 2026-10-25, two experiments pins differ from restored files, one real-cache test skips, the Phase 16 run and its predictions are intact, V4/V0 weights sha agree (18-21). Snapshot rows carry the real current sha256 of each source.

## Deviations from Plan

**1. [Rule 3 - Blocking] `paper_reference_values.yaml` had no top-level `honesty_level`**
- **Found during:** Task 1 (planning the section 3 paper cells)
- **Issue:** `check_sources` requires a top-level `honesty_level` on every cited artefact (`artefact_honesty_missing` otherwise), so no paper value could be cited.
- **Fix:** added `honesty_level: REAL-VERIFIED` with a comment stating that it describes the transcription checked against the local PDF, not any result of this system. The file is not matched by `DEFAULT_FROZEN_PATTERNS`, so the release tree is unchanged.
- **Files modified:** `experiments/configs/paper_reference_values.yaml`
- **Verification:** `test_paper_reference_values.py` and `test_heldout_report.py` pass (32 passed with the hygiene test); the checker resolves all paper rows.
- **Committed in:** `05b2005`

**2. [Rule 3 - Blocking] The plan's snapshot command uses a relative `--snapshot-out`**
- **Found during:** Task 1
- **Issue:** `check_report_sources.py snapshot` rejects a relative `--snapshot-out` (usage error, exit 2).
- **Fix:** ran it with the absolute path of the same target file. No code change.

**3. [Plan allowance] Items not cited numerically**
- `heatmap_overhead.json` and `report_render.json` have no top-level honesty level, so section 11 names them without numbers. `demo_smoke_v1.json` has no scalar for the number of checks, so the section says every check is `ok` and cites the first and last statuses instead of "20 of 20".
- Phase 17 dev numbers omitted (see Decisions).

**4. [Extra test, not in the plan]** a blindness test for the heading checker, following the file's own `*_is_not_blind` pattern.

**5. [Wording]** README, AGENTS and PLAN said the report "does not exist yet" and "is written by 18-34"; I replaced that with the true state (first part by 18-29, the rest by 18-32 and 18-34) when turning the mentions into links.

**Total deviations:** 2 blocking fixes (1 file edit, 1 command form), 3 recorded choices.
**Impact on plan:** none on scope; the report carries every section 3 number the plan lists.

## Issues Encountered

None that blocked. The first snapshot and check run was clean once the paper file had its honesty key.

## Verification

- `check_report_sources.py check docs/v1-report.md --requirements .planning/REQUIREMENTS.md --verify-origins`: exit 1, 96 issues, all `requirement_missing` (Appendix B, 18-34).
- Backend `tests/test_docs_consistency.py`: 19 passed (17 before, plus 2 new; includes `test_relative_links_resolve`, `test_adr_references_resolve` and the host-path scan over the new report).
- Full backend suite (detached): 911 collected, 898 passed, 13 skipped, 0 failures (baseline 896 passed, 13 skipped; +2 tests).
- `src/ai` `tests/test_report_sources.py`: 17 passed. `experiments` `test_check_report_sources.py`, `test_benchmark_json_hygiene.py`, `test_paper_reference_values.py`: 22 passed; with `test_heldout_report.py` 32 passed.

## Known Stubs

None in code. The placeholder notes in report sections 12-17 and Appendices B and C are intentional and name their owner (18-32 for 12 and 15, 18-34 for 13, 14, 16, 17 and Appendices B, C).

## Threat Flags

None. The report adds no endpoint or file access path; the snapshot holds logical names and sha256 only and passed the committed-JSON leak scan.

## Next Phase Readiness

- 18-32 completes sections 12 and 15; 18-34 writes sections 13, 14, 16, 17 and Appendices B and C, after which the checker should exit 0 (it currently exits 1 only for the 96 Appendix B rows).
- A session that changes any cited run artefact must regenerate the snapshot (`check_report_sources.py snapshot`) or `--verify-origins` will report `origin_not_found`.

## Self-Check: PASSED

- FOUND: docs/v1-report.md, experiments/benchmarks/v1_report_sources.json, this SUMMARY
- FOUND commits: 05b2005, 2d9ab42

---
*Phase: 18-hardening-packaging-final-documentation*
*Completed: 2026-10-29*
