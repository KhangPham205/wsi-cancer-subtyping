---
phase: 18-hardening-packaging-final-documentation
plan: 28
subsystem: documentation
tags: [docs, readme, agents, todo, plan-pointer, u-4, d-30, d-31, d-32, d-33, d-27, r-39, r-25, r-26, r-27, r-28, r-32, r-33, r-40]

requires:
  - phase: 18-26
    provides: ADR-71 and ADR-72, the R-xx traceability table, the ADR tests in test_docs_consistency.py
  - phase: 18-27
    provides: demo_smoke_v1.json and the live-LLM finding on paper question 1
  - phase: 06-03
    provides: TCGA_ACKNOWLEDGEMENT, GDC_CITATION and the Phase 6 README test
provides:
  - "README.md v1.0: status table with the five honesty levels, legend, quick start, licence table, reference-paper note with the U-4 decision"
  - "AGENTS.md v1.0: reading order, tech stack, repo map, the v1.0 rules, absolute-interpreter dev commands, latest measured counts"
  - "docs/PLAN.md v1.0 summary table; docs/TODO.md v1.0 status by requirement group, caveats, U-items, deferred section"
  - "four general docs tests (README notices, README licences, relative links, host paths and identifiers) plus two probes"
affects: [18-30 count markers, 18-32 DOC finalisation, 18-34 v1-report]

actuals:
  tokens: 22200   # chars/4 over the realized diff 5b138de..HEAD before this SUMMARY (88771 chars)
  tasks: 2        # Task 1 was answered by the user before this run; Tasks 2 and 3 executed
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Licences in the README are enumerated from ENCODER_SPECS, LLM_SPECS and the active sources of knowledge/sources.yaml, never retyped"
    - "A forward reference to a document a later plan writes is inline code, never a link, so the link test needs no exception"

key-files:
  created: []
  modified:
    - README.md
    - AGENTS.md
    - docs/PLAN.md
    - docs/TODO.md
    - src/backend/tests/test_docs_consistency.py

key-decisions:
  - "U-4 reply keep (2026-10-29): docs/s44163-026-01492-w.pdf stays tracked; the README states the CC BY-NC-ND 4.0 basis"
  - "docs/v1-report.md is named as inline code with '(written by plan 18-34; it does not exist yet)', not as a link; no placeholder file, no test skip"
  - "The ADR-33 pattern-table line containing file:/// is allowlisted by exact content with its reason, and a stale allowlist entry fails the test"
  - "Suite counts appear only in the AGENTS dev-commands block; repo-map lines point to it"

requirements-completed: [DOC-02]

coverage:
  - id: D1
    description: "README v1.0 states screening support (not diagnosis, not clinically validated), the non-commercial notice, the five-level legend and a status table that only uses legend levels"
    requirement: DOC-02
    verification:
      - kind: unit
        ref: "src/backend/tests/test_docs_consistency.py#test_readme_required_notices"
        status: pass
    human_judgment: false
  - id: D2
    description: "Every registered encoder, LLM and active corpus licence appears in the README; the Phase 6 acknowledgement section is unchanged and still tested"
    requirement: DOC-02
    verification:
      - kind: unit
        ref: "src/backend/tests/test_docs_consistency.py#test_readme_lists_registered_licences"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_docs.py (9 passed)"
        status: pass
    human_judgment: false
  - id: D3
    description: "Every relative link of the docs resolves; no host path, TCGA barcode or GDC UUID in any doc"
    requirement: DOC-02
    verification:
      - kind: unit
        ref: "src/backend/tests/test_docs_consistency.py#test_relative_links_resolve"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_docs_consistency.py#test_docs_contain_no_absolute_paths_or_barcodes"
        status: pass
    human_judgment: false
  - id: D4
    description: "AGENTS, PLAN and TODO are at v1.0: the v1.0 rules, the absolute-interpreter experiments command, the requirement-level table and the deferred section"
    requirement: DOC-02
    verification: []
    human_judgment: true
    rationale: "Whether each status row, level and caveat states the evidence faithfully is a content judgment; the tests guard structure, links, identifiers and licences, not the truth of a level"

duration: 50min
completed: 2026-10-29
status: complete
---

# Phase 18 Plan 28: README, AGENTS, PLAN and TODO at v1.0 Summary

**README with a five-level honesty legend, status table and licence table built from the code registries, AGENTS with the v1.0 rules and an absolute-interpreter test command, PLAN and TODO with a per-requirement-group status and the de-scope deferrals, guarded by four new docs tests (17 pass, none skipped).**

## Performance

- **Duration:** about 50 min (Tasks 2 and 3; Task 1 was answered by the user earlier the same day)
- **Completed:** 2026-10-29T05:28Z
- **Tasks:** 3 (Task 1 user decision, Tasks 2 and 3 executed)
- **Files modified:** 5

## Task 1 (U-4, recorded before Task 2)

The user replied **"keep"** on 2026-10-29: `docs/s44163-026-01492-w.pdf` stays tracked. The README states why (CC BY-NC-ND 4.0 allows verbatim non-commercial redistribution with attribution, the copy is unmodified and is not part of the MIT-licensed code) in its "Reference paper" subsection. No `git rm --cached` was needed. The tracer stop after Task 2 was waived because the user approved running the de-scoped Phase 18 straight through; each task's verify was still run before its commit.

## Accomplishments

- **README (D-30).**
  - Lead sections: what the system is (screening support, not a diagnostic tool, not clinically validated), a `v1.0 status` table (13 capability rows, each row only names legend levels) and the legend of IMPLEMENTED, SYNTHETIC-TESTED, REAL-VERIFIED, TRAINED-ON-REAL and BLOCKED.
  - Quick start: `scripts/bootstrap.sh`, the runtime doctor, `scripts/run_demo.sh`, with the user-action and unproven-clean-install caveats.
  - Phase 6 "Acknowledgements & data" section kept (heading, intro, the three quoted texts, the single-source paragraph), plus the reference-paper citation (Melon et al., Discover Artificial Intelligence 2026, 6:833, doi:10.1007/s44163-026-01492-w, CC BY-NC-ND 4.0) and the U-4 note.
  - Licences: MIT code, a non-commercial notice with propagation to derived checkpoints, a component table (ResNet-50 BSD-3-Clause, ConvNeXt V2-T CC-BY-NC-4.0, Swin-T MIT, Qwen2.5 Apache-2.0, bge-m3 MIT, Noto Sans OFL-1.1, WeasyPrint, axe-core MPL-2.0, mDeBERTa MIT, Selene's licence ambiguity, the paper), the encoder table and a knowledge-corpus section (NCI credit and no-endorsement of translations, CDC public domain with no endorsement, NHS Open Government Licence v3.0, CC-BY-4.0, CC-BY-NC-4.0, CC-BY-NC-ND-4.0, first-party MIT texts).
- **AGENTS (D-31).**
  - Reading order names `docs/v1-report.md` (inline code, "written by plan 18-34").
  - Tech stack gains timm, safetensors, qdrant-client, networkx, httpx, scipy, WeasyPrint/Jinja2 and Ollama.
  - Repo map gains `requirements/`, `scripts/`, the new backend scripts, `release`, `maintenance`, `committed_json`, `evaluation/report_sources`, `experiments/datasets/` and the `data/` layout.
  - A "v1.0 rules" block with every rule of the plan: the `FORBIDDEN_MODULES` import guard, the 300-character rule, no pull or download by the app, paths from `wsi_ai.runtime.paths`, the GPU order (R-02, R-26 added to the existing rule), identifiers and `wsi_ai.privacy` (R-27, R-28), fixture source prefixes and `WSI_ALLOW_SYNTHETIC_CORPUS` (R-32), the `ollama` marker (R-33), test isolation (R-40), the test lock, raw LLM output never served, code-owned safety blocks, the release freeze (ADR-72), `.env.example` user-edited, ADR numbering and the docs consistency test.
- **AGENTS fixes.** The experiments suite command now uses the absolute interpreter (`"$PY"`, as in DEV_GUIDE section 11); all three suite commands are written with `"$REPO"`/`"$PY"`. Suite counts are the latest measured ones and appear only in the dev-commands block: backend 890 passed / 13 skipped / 3 deselected / 0 failed (18-26), src/ai 5526 tests / 0 failed / 14 skipped (18-21), experiments 1121 tests: 1115 passed / 2 skipped / 4 failed (the four failures are described), vitest 602 and Playwright 33 (17-04). The counts in the repo-map lines and in the Phase 17 blob were removed or replaced by a pointer. No marker syntax was invented (18-30 owns it).
- **PLAN (D-32).** Pointer note and Phase 1-3 history kept; a v1.0 summary table (20 rows: phase, status, levels, with Phases 19 and 20 as future) and links to ROADMAP, TODO and `docs/v1-report.md` (inline code); the old FUTURE sections 4-6 are replaced by a mapping table.
- **TODO (D-33).**
  - New first section "v1.0 status (verified 2026-10-29)": a requirement-level table with one row per requirement group giving each ID's level and an evidence pointer; known limitations and caveats (clean-venv unproven, the demo rehearsal and the paper question 1 fallback, Phase 17 limitations linked not duplicated, the data/ tree loss and two pins, the `feat_4f087f39734f8c14` pin skip, the mirrored retriever version fixed in `eb24e05`, the four experiments failures, release freeze and `release check` needing Ollama); the U-items (U-3, U-4 and the 18-20 package approval decided; U-1, U-2, U-5..U-10 open); a v2 pointer.
  - New "Deferred after the 2026-10-28 de-scope" section: the `gold.py` v2 item, 17-41..17-48, the nine deferred Phase 18 plans with one line each (including the frozen `generation/versions.py` unused import), and the Phase 19 and Phase 20 pointers.
  - Phases 1-3 condensed into "v0.3 history" with the four still-open items kept; the old Phase 4-6 stub replaced; a status note added to the "Open after the 2026-10-24 merge" items.
- **Tests.** `test_readme_required_notices`, `test_readme_lists_registered_licences`, `test_relative_links_resolve`, `test_docs_contain_no_absolute_paths_or_barcodes`, and two probes that keep the link extractor and the host-path scan from being blind.

## Requirement levels table (summary)

Taken from the owners' SUMMARY and VERIFICATION files and from REQUIREMENTS.md; nothing rounded up:

- EVR-01..EVR-04 open at I (dev level, AI/script labels), EVR-05 and EVR-06 open at I,S (tooling only).
- DOC-01 open (targets I in 18-01), DOC-02 in progress (finalised in 18-32), DOC-03 and DOC-04 in progress.
- BLOCKED: UI-05; NOT MET (deferred): XAI-03; DATA-06 Partial.
- L: BAS-03, BAS-04, FUS-03, FUS-04, FUS-05, EVV-01..EVV-03 (CV model-selection estimates, and a held-out estimate that cannot rank models).
- Everything else at I,S or I,S,R as recorded by the owning phase; the live R parts of SVC-02, SVC-03 and SVC-06 are open.

## How the v1-report.md forward reference was handled

AGENTS.md and README.md and PLAN.md name `docs/v1-report.md` as inline code with "(written by plan 18-34; it does not exist yet)". It is never a markdown link, so `test_relative_links_resolve` passes without an exception, and no placeholder file was created. When 18-34 writes the report, the three mentions can become links. The verify grep `grep -q "docs/v1-report.md" AGENTS.md` passes.

## Task Commits

1. **Task 1: U-4 keep or remove the tracked paper PDF** - no commit (user reply "keep", recorded above)
2. **Task 2: README v1.0 with the two README tests** - `716c7de` (docs)
3. **Task 3: AGENTS, PLAN and TODO with the link and identifier tests** - `e064e4b` (docs)

**Plan metadata:** the SUMMARY commit follows this file; the orchestrator owns STATE.md, ROADMAP.md and REQUIREMENTS.md.

## Files Created/Modified

- `README.md` - v1.0 README (status, legend, quick start, acknowledgements kept, reference paper, licences)
- `AGENTS.md` - v1.0 entry point (reading order, stack, map, rules, commands, counts)
- `docs/PLAN.md` - v1.0 summary table and the mapping note that replaces old sections 4-6
- `docs/TODO.md` - v1.0 status, deferred section, condensed v0.3 history
- `src/backend/tests/test_docs_consistency.py` - the four general docs tests and two probes (17 tests in the file, 6 added)

## Decisions Made

- The README's Phase 6 acknowledgement section is kept; the one paragraph that stood after the old licence section ("These texts live in one place ...") now closes that section, since it describes the acknowledgement constants. Its text is unchanged and `test_datasets_docs.py` passes.
- The old Vietnamese install and workflow section was replaced by the English quick start; a short Vietnamese summary stays at the top and the Vietnamese duplicate of the font licence paragraph was dropped (the English paragraph is kept).
- The README tests enumerate licences from `ENCODER_SPECS`, `LLM_SPECS` and the active sources of `knowledge/sources.yaml` (a licence id with no README token fails the test, so a new source cannot ship unlisted).
- `release.py` was checked first: README, AGENTS, docs/PLAN and docs/TODO are not in `DEFAULT_FROZEN_PATTERNS` (the patterns are `knowledge/**`, generation, retrieval, knowledge and privacy modules, `encoder_specs.py`, `inference/results.py` and the frozen configs), so no freeze entry was needed.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] The plan counts twelve docs tests, the file collects seventeen**
- **Found during:** Task 3 (verify)
- **Issue:** the plan's "twelve docs tests collected" predates the 18-24..18-26 additions; the file already held eleven tests, so the four new ones plus two probes give seventeen.
- **Fix:** none needed beyond recording it; the acceptance intent (every docs test collected, none skipped) is met: `17 passed`, no skips with `-rs`.
- **Verification:** `pytest -rs tests/test_docs_consistency.py` from `src/backend`.

**2. [Rule 2 - Missing critical] Two probe tests added**
- **Found during:** Task 3
- **Issue:** a link extractor or host-path scan that matches nothing would pass silently (the 18-24 lesson about blind inventories).
- **Fix:** `test_relative_link_extraction_is_not_blind` and `test_host_path_scan_is_not_blind`, plus minimum-count asserts in the real tests.
- **Committed in:** `e064e4b`

**3. [Plan alternative] Task 2 commit carries only the README tests**
- **Found during:** Task 2
- **Issue:** both tasks edit one test file; to keep the commits per task the Task 2 commit stages the README-only version of the file (via the index) and Task 3 adds the other tests.
- **Committed in:** `716c7de`, `e064e4b`

**Total deviations:** 3 (1 plan miscount, 1 missing-critical probes, 1 commit-splitting note). **Impact:** none on scope.

## Issues Encountered

- The first full README test run failed as intended (RED: no legend, no licence lines); the README and its tests were then brought to green. No other problems.

## Verification

- `cd src/backend && pytest -rs tests/test_docs_consistency.py`: 17 passed, 0 skipped.
- `src/ai/tests/test_datasets_docs.py`: 9 passed (the Phase 6 acknowledgement test reads the README).
- The Task 3 grep chain (`docs/v1-report.md` in AGENTS, `v1.0 status` in TODO, the fourteen TODO needles) exits 0.
- Full backend suite, one run, detached, junit in scratch: **909 tests, 896 passed, 13 skipped, 3 deselected, 0 failed, 0 errors** (baseline 890 passed, 13 skipped; the six new tests account for the difference), 333 s.

## Known Stubs

None. `docs/v1-report.md` is referenced as a not-yet-written deliverable of 18-34 and is stated as such in every mention.

## Threat Flags

None. No endpoint, auth path or schema changed; the identifier and host-path tests mitigate T-18-28-01, the licence enumeration T-18-28-02 and the evidence-pointer levels T-18-28-03.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 18-30 can add the count markers to the AGENTS dev-commands block (the counts there are the unmarked snapshot of 2026-10-29).
- 18-32 finalises the DOC-01..DOC-04 rows of TODO and the README note, and decides the paper question 1 presentation; 18-34 writes `docs/v1-report.md`, after which the three inline-code mentions can become links.

## Self-Check: PASSED

- Files exist: README.md, AGENTS.md, docs/PLAN.md, docs/TODO.md, src/backend/tests/test_docs_consistency.py.
- Commits exist: `716c7de`, `e064e4b`.
