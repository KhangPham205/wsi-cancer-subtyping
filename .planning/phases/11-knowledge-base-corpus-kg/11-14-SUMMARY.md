---
phase: 11-knowledge-base-corpus-kg
plan: 14
subsystem: knowledge-base
tags: [pdf-normalizer, pypdf, docx-normalizer, zipfile, vietnamese, nfc, deterministic-generators]

# Dependency graph
requires:
  - phase: 11-knowledge-base-corpus-kg plan 12
    provides: RawBlock/ParseResult/PREAMBLE_SECTION model, sections.decide, assemble_doc
  - phase: 11-knowledge-base-corpus-kg plan 13
    provides: render_table_rows shared table helper, SYNTHETIC_CORPUS_DIR/prefix seeds
  - phase: 11-knowledge-base-corpus-kg plan 08
    provides: pypdf in the rag-build extra (precondition import check, 6.21.1)
provides:
  - DOCX normaliser (Heading1-4 styles, heading-rules fallback, run joining, tables, numbered lists, OLE2 refusal, 50 MiB cap)
  - PDF normaliser (lazy pypdf, header/footer removal, lowercase-only de-hyphenation, rules-only headings, version in stats)
  - Deterministic synthetic generators (make_docx, make_minimal_pdf, load_raw_spec) plus VI/EN raw specs
affects: [11-15 synthetic builders, 11-16 normalize run, 11-23 failure matrix, 11-29 dry run]

# Actuals (#2632) — pairs with the plan's `estimate` to calibrate future estimates.
actuals:
  tokens: 9969
  tasks: 2
  commits: 3
  plan_head_before: 6c587b00badb9720730173c9cf128a2f93217a99
  plan_head_after: 26a8b4df391839eb2a361cb5bcd6f838e29bd50e

# Tech tracking
tech-stack:
  added: []
  patterns: [shared match_heading_rule helper for style-less formats, fixed-timestamp sorted-zip deterministic binaries, hand-written minimal PDF with fixed ID and computed xref]

key-files:
  created:
    - src/ai/wsi_ai/knowledge/normalizers/docx.py
    - src/ai/wsi_ai/knowledge/normalizers/pdf.py
    - src/ai/wsi_ai/knowledge/testing/corpus/raw_specs/synthetic_docx_vi_e/spec.yaml
    - src/ai/wsi_ai/knowledge/testing/corpus/raw_specs/synthetic_pdf_note_d/spec.yaml
  modified:
    - src/ai/wsi_ai/knowledge/normalizers/model.py
    - src/ai/wsi_ai/knowledge/testing/synthetic.py
    - src/ai/tests/test_knowledge_normalizers.py

key-decisions:
  - "Shared match_heading_rule lives in model.py: exact compares cleaned equality, pattern uses re.search, first rule wins"
  - "Repeated-line removal needs count >= 2 on >= 2 pages: a line on 1 of 1 pages is not repeated"
  - "Hyphen-ending lines join without a space when de-hyphenation does not apply (PD-L1, Ki-67 stay hyphenated)"
  - "PDF generator encodes lines as cp1252 (WinAnsi byte 0x97 round-trips the prefix em dash through pypdf)"

patterns-established:
  - "Style-less formats detect headings only through entry.heading_rules via the shared matcher"
  - "Synthetic binaries are generated from strict-YAML text specs, never committed as binaries"

requirements-completed: [KB-03]

# Coverage metadata (#1602)
coverage:
  - id: D1
    description: "DOCX normaliser with VI NFC handling plus deterministic make_docx and the VI raw spec"
    requirement: "KB-03"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_normalizers.py#test_docx_heading_styles_vi_nfc +determinism/rules-fallback/member-refused/legacy-doc/e2e tests"
        status: pass
    human_judgment: false
  - id: D2
    description: "PDF normaliser with header/footer removal and de-hyphenation plus deterministic make_minimal_pdf and the EN raw spec"
    requirement: "KB-03"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_normalizers.py#test_pdf_headers_footers_removed_and_heading_rules +dehyphenation/determinism/version tests"
        status: pass
    human_judgment: false

# Metrics
duration: 15min
completed: 2026-10-18
status: complete
---

# Phase 11 Plan 14: PDF/DOCX Normalisers + Deterministic Synthetic Generators Summary

**DOCX and PDF normalisers for KB-03 with Vietnamese NFC handling, header/footer removal and lowercase-only de-hyphenation, plus byte-identical synthetic DOCX/PDF generators driven by strict-YAML text specs.**

## Performance

- **Duration:** 15 min
- **Started:** 2026-10-18T19:48:35Z
- **Completed:** 2026-10-18T20:03:16Z
- **Tasks:** 2
- **Files modified:** 7

## Accomplishments

- `normalizers/docx.py`: `W_NS`, stdlib-only `parse_docx` — `word/document.xml` via zipfile + ElementTree, Heading1–4 style levels, `heading_rules` fallback, run joining, `w:tbl` tables through shared `render_table_rows`, numbered paragraphs as `list_item`, every text `clean_text`; OLE2 bytes refused as `unsupported_format` (detail `legacy_doc_convert_to_docx`), any member over 50 MiB refused as `parse_error` before reading
- `normalizers/pdf.py`: lazy-pypdf `parse_pdf` page by page, lines on ≥ 50% of pages and `PAGE_NUMBER_LINE` footers dropped, de-hyphenation only for lower-case–hyphen–break–lower-case, paragraphs ending at `.` `!` `?` `:` or headings, headings only from `entry.heading_rules`, pypdf version in stats
- `normalizers/model.py`: shared `match_heading_rule` (cleaned exact equality, `re.search` patterns, first rule wins) used by both style-less formats
- `testing/synthetic.py`: `load_raw_spec` (strict YAML from `raw_specs/<id>/spec.yaml`) and deterministic `make_docx` (sorted members, fixed 1980-01-01 stamps, stored bytes); `make_minimal_pdf` (hand-written Helvetica/WinAnsi objects, fixed `/ID`, no timestamps, computed xref, repeated header + auto `Page N` footer, cp1252 lines)
- Raw specs: `synthetic_docx_vi_e` (vi, NFD escapes, U+200B, `liều 500 mg`, tables, numbered items) and `synthetic_pdf_note_d` (en, repeated header, hyphen breaks); both normalise end to end with the synthetic prefix first
- Full `src/ai` suite: exit 0, 0 failures, 14 pre-existing environmental skips (missing ResNet weights / CMU-1 cache / `/proc`); normalisers file 34 passed, 0 skipped

## Task Commits

Each task was committed atomically (Task 2 TDD: RED then GREEN):

1. **Task 1: DOCX tracer** - `d3bcd53` (feat)
2. **Task 2: PDF normaliser + generator** - `1c345c3` (test, RED: 4 failures observed) + `26a8b4d` (feat, GREEN)

**Plan metadata:** pending `docs(11-14)` commit (STATE.md, ROADMAP.md + this SUMMARY).

## Files Created/Modified

- `src/ai/wsi_ai/knowledge/normalizers/docx.py` - DOCX parser, stdlib only, OLE2 + 50 MiB refusals
- `src/ai/wsi_ai/knowledge/normalizers/pdf.py` - PDF parser, lazy pypdf, version in stats
- `src/ai/wsi_ai/knowledge/normalizers/model.py` - shared `match_heading_rule` helper
- `src/ai/wsi_ai/knowledge/testing/synthetic.py` - `load_raw_spec`, `make_docx`, `make_minimal_pdf`
- `src/ai/wsi_ai/knowledge/testing/corpus/raw_specs/synthetic_docx_vi_e/spec.yaml` - VI text spec
- `src/ai/wsi_ai/knowledge/testing/corpus/raw_specs/synthetic_pdf_note_d/spec.yaml` - EN text spec
- `src/ai/tests/test_knowledge_normalizers.py` - 10 new tests (6 DOCX + 4 PDF)

## Decisions Made

- Shared `match_heading_rule` lives in `model.py`: `exact` compares cleaned equality, `pattern` uses `re.search` on the cleaned text, first registry rule wins. Both style-less formats (PDF has no styles at all, DOCX only Heading1–4) use it, so heading semantics have one implementation.
- Repeated-line removal requires count ≥ 2 on ≥ 2 pages: a line present on 1 of 1 pages is at 100% but is not "repeated", and dropping it would empty every single-page document.
- Hyphen-ending lines join with no space when de-hyphenation does not apply: `PD-` + `L1` → `PD-L1`, `Ki-` + `67` → `Ki-67`. An end-of-line hyphen in justified text is nearly always a word break, so keeping the hyphen without a space preserves the token.
- PDF generator encodes lines as cp1252: WinAnsi byte `0x97` round-trips the synthetic prefix's em dash through pypdf under `/WinAnsiEncoding` (verified empirically); non-encodable text is a spec authoring `ValueError`, never silently replaced.

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered

- `clean_text` (NFC-then-strip order) does not compose a combining run split by U+200B, so the VI fixture places the zero-width character between complete characters (`mi\u200b\u1ec5n`), not inside a combining sequence — verified empirically, fixture stays NFC-clean.
- This pytest (v9) prints no final `N passed` count line under `-q`; suite health was read from exit code 0 plus zero `F`/`E` result chars. The 14 skips are pre-existing environmental (ResNet weights, CMU-1 cache, `/proc`), untouched by this plan's files.

## Threat Flags

| Flag | File | Description |
|------|------|-------------|
| threat_flag: existing-register | `normalizers/docx.py`, `normalizers/pdf.py` | New untrusted-binary parsers, but covered by plan threats T-11-42 (50 MiB member cap tested; pypdf 6.21.1 within the ≥ 6.19 pin) and T-11-43 (header/footer removal); no new endpoints, auth paths or schema changes. |

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- KB-03 has all six normalisers (HTML, JATS, glossary JSON, Markdown, PDF, DOCX); ready for 11-15 (synthetic builders grow `synthetic.py` with `load_raw_spec`/`make_*` already in place) and 11-16 (`run.py` orchestration: parse → decide → assemble).
- Per-source HTML selectors and PDF paragraph heuristics stay UNVERIFIED until the 11-29 dry run on pinned files (documented in the modules).

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-18*

## Self-Check: PASSED

- All 4 created + 3 modified key files exist on disk (`[ -f ]` verified).
- All 3 task commits are ancestors of HEAD (`git merge-base --is-ancestor` verified).
- `W_NS` greps in `docx.py`; top-level pypdf import count is 0; `PAGE_NUMBER_LINE` literal matches the plan.
- Normalisers file: 34 passed, 0 skipped; `-k pdf` 4 passed; `-k "docx or legacy_doc"` 6 passed; full `src/ai` suite exit 0 with 14 pre-existing environmental skips.
