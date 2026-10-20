---
phase: 11-knowledge-base-corpus-kg
plan: 12
subsystem: knowledge
tags: [normalizer, normalized-doc, section-rules, unknown-heading-fail, markdown, glossary-json, offsets]

requires:
  - phase: 11-knowledge-base-corpus-kg (11-02)
    provides: "text.normalize clean_text/TEXTNORM_VERSION, ids.compute_doc_id, canonical_json_line/sha256_hex"
  - phase: 11-knowledge-base-corpus-kg (11-03)
    provides: "errors.NormalizationError reasons, _fsio atomic_write_bytes/ensure_within"
  - phase: 11-knowledge-base-corpus-kg (11-04)
    provides: "registry SourceEntry/SectionRule/ExcludedSectionRule/ApiOptions models"
provides:
  - "KB-03 normaliser foundation: NormalizedDoc with exact offsets + atomic hash-verified store, D-23 section-rule engine, Markdown and glossary-JSON normalisers"
affects: [11-13, 11-14, 11-16]

actuals:
  tokens: 10334
  tasks: 3
  commits: 5
plan_head_before: 314b130e219007c8388780253890025a98634ea0
plan_head_after: a3bbf3bafba1233ef34e778a2c157e30e7462606

tech-stack:
  added: []
  patterns: ["TDD RED with JUnit XML evidence (pytest --junitxml) for tdd-red-evidence RED_EVIDENCE_OK"]

key-files:
  created:
    - src/ai/wsi_ai/knowledge/normalizers/__init__.py
    - src/ai/wsi_ai/knowledge/normalizers/model.py
    - src/ai/wsi_ai/knowledge/normalizers/sections.py
    - src/ai/wsi_ai/knowledge/normalizers/markdown.py
    - src/ai/wsi_ai/knowledge/normalizers/glossary_json.py
    - src/ai/tests/test_knowledge_normalizers.py
    - src/ai/tests/test_knowledge_sections.py
  modified: []

key-decisions:
  - "SectionDecision.rule_index is scoped to its own list (sections vs excluded_sections); kind disambiguates, RuleUsage tracks both sets"
  - "match depth: path = rule-path length, match_prefix = prefix component count, match = components up to end of first occurrence"
  - "All NormalizationError sites use message == reason with a machine detail (unknown_heading detail is the joined path)"
  - "term_overrides keys are clean_text names so bundle lookup compares cleaned forms on both sides (D-23 rule)"

patterns-established:
  - "Guarded-import RED pattern: tests assert module presence first (AssertionError, not ImportError) so the target fails on assertion and the JUnit classifier returns RED_EVIDENCE_OK"

requirements-completed: []

coverage:
  - id: D1
    description: "NormalizedDoc model with exact offsets, assemble/write/load with sha re-verified on load (first-party Markdown tracer)"
    requirement: KB-03
    verification:
      - kind: unit
        ref: "tests/test_knowledge_normalizers.py (tracer: marker dropped, offsets exact, sha round-trip, doc_id/versions)"
        status: pass
    human_judgment: false
  - id: D2
    description: "D-23 section-rule engine (path/self_only/match_prefix/match, specificity, tie-to-exclude, unknown_heading, rule_unmatched, exclude warnings)"
    requirement: KB-03
    verification:
      - kind: unit
        ref: "tests/test_knowledge_sections.py (10 tests incl. test_tie_goes_to_exclude)"
        status: pass
    human_judgment: false
  - id: D3
    description: "Glossary-JSON normaliser (one term block per term, schema check, unknown term fails), preamble convention, empty-document refusal"
    requirement: KB-03
    verification:
      - kind: unit
        ref: "tests/test_knowledge_normalizers.py (Task 3: glossary, schema, empty, preamble tests)"
        status: pass
    human_judgment: false

duration: 11min
completed: 2026-10-18
status: complete
---

# Phase 11 Plan 12: Normaliser Foundation Summary

**NormalizedDoc with exact `full_text` offsets and hash-verified atomic store, the D-23 section-rule engine (specificity, ties to exclude, unknown heading fails), and the Markdown + NCI-glossary-JSON normalisers — 19 tests, full suite green.**

## Performance

- **Duration:** ~11 min
- **Started:** 2026-10-18T18:07:17Z
- **Completed:** 2026-10-18T18:18:14Z
- **Tasks:** 3
- **Files modified:** 7 created, 0 modified

## Accomplishments

- Task 1 (tracer): first-party Markdown parses to `RawBlock` rows (marker dropped, `#`-`####` headings build levels 1–4, paragraphs and `-`/`*`/`1.` lists), path rules decide every row, and `assemble_doc` builds a `NormalizedDoc` whose `full_text[b.char_start:b.char_end] == b.text` for every block; `write_normalized_doc` stores `doc.json` + `exclusions.json` atomically through `ensure_within`, and `load_normalized_doc` re-verifies `full_text_sha256` (`parse_error`/`full_text_sha256_mismatch` on tampering, T-11-38).
- Task 2: the complete D-23 engine — `match_depth` for `path` (descendants, `self_only`), `match_prefix` (prefix component count) and `match` (components to first-occurrence end), all on `clean_text` case-sensitively; deepest match wins, ties exclude; `decide` raises `unknown_heading` with the joined path as detail (T-11-37); `finish` raises `rule_unmatched` for unused includes and warns for unused excludes.
- Task 3: `parse_glossary_bundle` yields one `term` block per bundle term (`["NCI Dictionary of Cancer Terms", term]`, `"{term}: {definition}"`, topic/labels from `term_overrides`), rejects other schemas with `unsupported_format` and unlisted terms with `unknown_heading`; `PREAMBLE_SECTION = "_preamble"` documents the preamble convention; headings-only or empty inputs raise `empty_document`.
- Verification: `test_knowledge_normalizers.py` + `test_knowledge_sections.py` 19 passed; full `src/ai` suite exit 0 (1648 passed, 14 pre-existing skips for missing ResNet weights/CMU-1 cache); `ruff check` clean.

## Task Commits

Each task was committed atomically:

1. **Task 1: Normaliser tracer** - `7e34403` (feat)
2. **Task 2: D-23 section-rule engine** - `ae39fb9` (test, RED) + `4bb171e` (feat, GREEN)
3. **Task 3: Glossary normaliser, preamble, empty-document** - `de12a26` (test, RED) + `a3bbf3b` (feat, GREEN)

## Files Created/Modified

- `src/ai/wsi_ai/knowledge/normalizers/__init__.py` - package docstring (parsers emit RawBlocks, lazy heavy imports)
- `src/ai/wsi_ai/knowledge/normalizers/model.py` - `NORMALIZER_VERSION`, `NORMALIZED_DOC_SCHEMA`, `BLOCK_TYPES`, `PREAMBLE_SECTION`, `RawBlock`, `ParseResult`, `Block`, `NormalizedDoc`, `assemble_doc`, `write_normalized_doc`, `load_normalized_doc`
- `src/ai/wsi_ai/knowledge/normalizers/sections.py` - `SectionDecision`, `RuleUsage`, `match_depth`, `decide`, `finish`
- `src/ai/wsi_ai/knowledge/normalizers/markdown.py` - `parse_markdown` (marker drop, levels 1–4, preamble path)
- `src/ai/wsi_ai/knowledge/normalizers/glossary_json.py` - `parse_glossary_bundle`, `term_overrides`, `GLOSSARY_SECTION`
- `src/ai/tests/test_knowledge_sections.py` - 10 matcher/specificity/tie/failure tests
- `src/ai/tests/test_knowledge_normalizers.py` - 9 tracer + glossary/preamble/empty tests

## Decisions Made

- `SectionDecision.rule_index` is scoped to its own list (`sections` vs `excluded_sections`); `kind` disambiguates and `RuleUsage` tracks both sets.
- `match` depth counts components up to the end of the first occurrence in the joined path (deterministic for overlapping matches).
- Every `NormalizationError` site uses message == reason with a machine-only `detail` (no values leak into messages).
- `term_overrides` keys are `clean_text` names so bundle lookup compares cleaned forms on both sides, the D-23 rule.

## Deviations from Plan

None - plan executed exactly as written.

## TDD Gate Compliance

- Task 2: RED `ae39fb9` (`RED_EVIDENCE_OK`, target `test_match_prefix_and_match_substring`, 9 pass / 1 fail) → GREEN `4bb171e` (10 passed). No refactor commit needed.
- Task 3: RED `de12a26` (`RED_EVIDENCE_OK`, target `test_glossary_one_block_per_term`, 5 pass / 4 fail) → GREEN `a3bbf3b` (19 passed across both files). No refactor commit needed.
- Plain-text pytest reports are rejected by the classifier (`invalid_record`, unsupported format); both REDs were re-run with `pytest --junitxml` per the reference's JUnit adapter before GREEN.

## Issues Encountered

- `SourceEntry` requires `licence` in test builders (added `Licence(id="MIT")`).
- The `test_unknown_heading_fails` draft used include `["A"]` with path `["A","Unknown"]`, which is legitimately covered (descendants) — switched to a `self_only` include so the detail is exactly `"A > Unknown"` per the must_haves.
- `requirements.ready-ids` reports 0/1 ready for KB-03 (shared with 11-06/11-08/11-13..16/11-29/11-32), so KB-03 is NOT marked complete here; `requirements-completed: []`.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- HTML/JATS/PDF/DOCX parsers (11-13, 11-14) and the screening run (11-16) can build on `model` + `sections` as planned.
- KB-03 stays open until the sibling normaliser plans land (shared-ID gate).

## Self-Check: PASSED

- All 7 created files exist on disk.
- All 5 task commits are ancestors of HEAD (`7e34403`, `ae39fb9`, `4bb171e`, `de12a26`, `a3bbf3b`).
- Plan verification re-run green; acceptance greps confirmed (`NORMALIZER_VERSION` ×1, `PREAMBLE_SECTION` ×1, `test_tie_goes_to_exclude` present).

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-18*
