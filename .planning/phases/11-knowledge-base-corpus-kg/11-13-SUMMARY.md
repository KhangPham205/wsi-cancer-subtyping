---
phase: 11-knowledge-base-corpus-kg
plan: 13
subsystem: knowledge-base
tags: [html-normalizer, bs4, profiles, tables, jats-normalizer, licence-mismatch, synthetic-corpus]

# Dependency graph
requires:
  - phase: 11-knowledge-base-corpus-kg plan 12
    provides: RawBlock/ParseResult/PREAMBLE_SECTION model, sections.decide, assemble_doc
  - phase: 11-knowledge-base-corpus-kg plan 10
    provides: _jats.parse_jats_article/jats_licence_urls shared with the fetcher
  - phase: 11-knowledge-base-corpus-kg plan 08
    provides: bs4/lxml in the rag-build extra (precondition import check)
provides:
  - Profile-driven HTML normaliser (5 profiles, counted drops, 12-row tables)
  - JATS normaliser with fail-closed licence re-check
  - Packaged synthetic corpus seeds (HTML + JATS raw specs, SYNTHETIC_CORPUS_DIR)
affects: [11-14 dosage/quarantine, 11-15 synthetic builders, 11-16 normalize run, 11-23 failure matrix, 11-29 dry run]

# Actuals (#2632) — pairs with the plan's `estimate` to calibrate future estimates.
actuals:
  tokens: 10413
  tasks: 3
  commits: 5
  plan_head_before: 5191621307db09324222a6bfb8bed273ce980d64
  plan_head_after: cffb8abbd632f219992bfe67d116553c5c1d6a8e

# Tech tracking
tech-stack:
  added: []
  patterns: [lazy bs4/lxml imports inside parser functions, counted-drop pre-pass before silent drops, pure render_table_rows helper shared HTML/JATS]

key-files:
  created:
    - src/ai/wsi_ai/knowledge/normalizers/html.py
    - src/ai/wsi_ai/knowledge/normalizers/jats.py
    - src/ai/wsi_ai/knowledge/testing/__init__.py
    - src/ai/wsi_ai/knowledge/testing/synthetic.py
    - src/ai/wsi_ai/knowledge/testing/corpus/raw_specs/synthetic_html_guideline_a/page.html
    - src/ai/wsi_ai/knowledge/testing/corpus/raw_specs/synthetic_jats_review_b/article.xml
  modified:
    - src/ai/tests/test_knowledge_normalizers.py

key-decisions:
  - "Group main selectors try alternatives in order so <main> wins over <body>"
  - "Table rows join with '; ' because clean_text collapses newlines"
  - "JATS licence check is fail-closed: missing/differing/extra-CC licence raises licence_mismatch"
  - "FetchError not_jats converts to NormalizationError parse_error at the normaliser boundary"

patterns-established:
  - "Counted drops run before silent profile drops so nav is counted, not silently removed"
  - "Synthetic docs start with the prefix via a preamble block ruled like any section"

requirements-completed: [KB-03]

# Coverage metadata (#1602)
coverage:
  - id: D1
    description: "Profile-driven HTML normaliser for all five profiles with counted drops and 12-row tables"
    requirement: "KB-03"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_normalizers.py#test_html_generic_paths_and_list_items +drop/table/override/profiles tests"
        status: pass
    human_judgment: false
  - id: D2
    description: "JATS normaliser with label/title headings and fail-closed licence re-check"
    requirement: "KB-03"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_normalizers.py#test_jats_label_title_heading +drops/mismatch/e2e tests"
        status: pass
    human_judgment: false
  - id: D3
    description: "Packaged synthetic corpus seeds (HTML + JATS raw specs, testing package)"
    requirement: "KB-03"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_normalizers.py#test_html_end_to_end_offsets + test_jats_synthetic_spec_end_to_end"
        status: pass
    human_judgment: false

# Metrics
duration: 13min
completed: 2026-10-18
status: complete
---

# Phase 11 Plan 13: HTML/JATS Normalisers + Synthetic Corpus Seeds Summary

**Profile-driven HTML and JATS normalisers with counted drops, 12-row table rendering and a fail-closed JATS licence re-check, plus the first packaged synthetic raw specs.**

## Performance

- **Duration:** 13 min
- **Started:** 2026-10-18T19:00:11Z
- **Completed:** 2026-10-18T19:13:00Z
- **Tasks:** 3
- **Files modified:** 7

## Accomplishments

- `normalizers/html.py`: `PROFILE_DEFAULTS` for cancer_gov/cdc_gov/nhs_uk/ncbi_bookshelf/generic, `parse_html` with h2-h4 paths, citation-marker removal, anchor unwrapping, `figure/image/caption/navigation/reference_list` drop counts, `TABLE_MAX_ROWS = 12` tables via pure `render_table_rows`
- `normalizers/jats.py`: `parse_jats` through `_jats.parse_jats_article`, label+title headings, fig/xref-bibr/back drops counted, `licence_mismatch` on missing/differing/extra-CC licence, table-wrap kept via shared `render_table_rows`
- `testing/{__init__,synthetic}.py` with `SYNTHETIC_CORPUS_DIR` and `SYNTHETIC_TEXT_PREFIX`, plus both synthetic raw specs (15-row HTML table, Treatment/dose/injection sections, near-miss negatives; JATS label/title secs, xref, fig, back, CC-BY-4.0)
- Full `src/ai` suite: 1694 passed, 14 skipped (all pre-existing ResNet-weights skips); normalisers file reports 0 skipped

## Task Commits

Each task was committed atomically (TDD tasks RED then GREEN):

1. **Task 1: HTML tracer** - `84e6573` (feat)
2. **Task 2: HTML profiles, drops, tables** - `34148ac` (test, RED) + `3f5ae91` (feat, GREEN)
3. **Task 3: JATS normaliser + spec** - `038f40f` (test, RED) + `cffb8ab` (feat, GREEN)

**Plan metadata:** pending `docs(11-13)` commit (STATE.md, ROADMAP.md + this SUMMARY).

## Files Created/Modified

- `src/ai/wsi_ai/knowledge/normalizers/html.py` - profile-driven HTML parser, lazy bs4
- `src/ai/wsi_ai/knowledge/normalizers/jats.py` - JATS parser with licence re-check
- `src/ai/wsi_ai/knowledge/testing/__init__.py` - package docstring (never production-imported)
- `src/ai/wsi_ai/knowledge/testing/synthetic.py` - `SYNTHETIC_CORPUS_DIR`, `SYNTHETIC_TEXT_PREFIX`
- `src/ai/wsi_ai/knowledge/testing/corpus/raw_specs/synthetic_html_guideline_a/page.html` - HTML fixture
- `src/ai/wsi_ai/knowledge/testing/corpus/raw_specs/synthetic_jats_review_b/article.xml` - JATS fixture
- `src/ai/tests/test_knowledge_normalizers.py` - 15 new tests (3 tracer + 8 Task-2 cases + 4 JATS)

## Decisions Made

- Group main selectors try alternatives in order: a single `select_one("main, article, body")` returns the `body` ancestor, so each alternative is tried until the first match and `<main>` wins.
- Table rows join with `"; "` inside one block: `clean_text` collapses newlines, so newline-joined rows did not survive; the D-22 `Header: value; …` sketch already reads this way.
- JATS licence check is fail-closed (T-11-40): missing registry URL, embedded set without the reviewed URL, or an extra CC licence URL all raise `licence_mismatch` with a static detail (no licence values in messages).
- `FetchError("not_jats")` from the shared `_jats` parser converts to `NormalizationError("parse_error", detail="not_jats")` at the normaliser boundary, keeping the normaliser contract total on `NormalizationError`.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Silent profile drops ran before the counted pass, hiding nav**
- **Found during:** Task 2 (GREEN verification)
- **Issue:** The Task-1 drop loop (`nav` in profile defaults) decomposed `<nav>` before the new navigation counter ran, so `dropped["navigation"]` stayed 0.
- **Fix:** Reordered `parse_html`: counted drops first, silent structural drops after; documented that a profile selector only removes what the counter already classified.
- **Files modified:** `src/ai/wsi_ai/knowledge/normalizers/html.py`
- **Verification:** `test_html_profile_drops_figures_refs_nav` passes
- **Committed in:** `3f5ae91` (part of task commit)

**2. [Rule 1 - Bug] Fixture `<nav>` outside `<main>` was never walked**
- **Found during:** Task 2 (GREEN verification)
- **Issue:** The synthetic nav sat directly under `<body>` while the generic profile walks `<main>`, so no navigation block was ever seen.
- **Fix:** Moved the nav inside `<main>` in the fixture (pages nest nav in main; outside-main nav is excluded by construction).
- **Files modified:** `synthetic_html_guideline_a/page.html`
- **Verification:** same test passes
- **Committed in:** `3f5ae91` (part of task commit)

**3. [Rule 1 - Bug] JATS end-to-end doc did not start with the synthetic prefix**
- **Found during:** Task 3 (GREEN verification)
- **Issue:** Headings join `full_text`, so the doc started with `"1. Background"`, failing the prefix assertion (same shape as the HTML preamble).
- **Fix:** Added a preamble `<p>` as the first `<body>` child plus a `_preamble` section rule in the test entry.
- **Files modified:** `synthetic_jats_review_b/article.xml`, `src/ai/tests/test_knowledge_normalizers.py`
- **Verification:** `test_jats_synthetic_spec_end_to_end` passes
- **Committed in:** `cffb8ab` (part of task commit)

---

**Total deviations:** 3 auto-fixed (3 bugs)
**Impact on plan:** All three were required for correctness of the must_haves truths; no scope creep. No architectural changes, no new dependencies.

## Issues Encountered

None beyond the auto-fixed bugs above. The `bs4`/`lxml` precondition passed; no Ollama/corpus steps in this plan.

## Threat Flags

| Flag | File | Description |
|------|------|-------------|
| threat_flag: existing-register | `normalizers/html.py`, `normalizers/jats.py` | New untrusted-markup parsers, but covered by plan threats T-11-39 (XXE via shared safe parser), T-11-40 (licence re-check) and T-41 (drop counts tested); no new endpoints, auth paths or schema changes. |

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- KB-03 HTML/JATS normalisers at I,S; per-source selectors stay UNVERIFIED until the 11-29 dry run on pinned files (documented in `html.py`).
- Ready for 11-14 (dosage/quarantine drops consume these blocks; fixture already carries dose, injection-like and near-miss texts), 11-15 (synthetic builders grow `synthetic.py`), 11-16 (`run.py` orchestration: parse → decide → assemble).

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-18*

## Self-Check: PASSED

- All 7 key files exist on disk (6 created + test file modified).
- All 5 task commits are ancestors of HEAD (`git rev-list` measured, not narrated).
- `TABLE_MAX_ROWS = 12` greps exactly once; top-level bs4 import count is 0; `licence_mismatch` present 3× in `jats.py`.
- Full `src/ai` suite 1694 passed / 14 pre-existing skips; normalisers file 0 skipped.
