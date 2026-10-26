---
phase: 17-rag-safety-systems-evaluation
plan: 29
subsystem: evaluation
tags: [provenance-audit, c4, c5, confidence-format, xr-11, r-44, production-scope, p4-store, read-only, d-41, d-52, evr-04]

requires:
  - phase: 17-rag-safety-systems-evaluation
    provides: "17-28 provenance_audit (audit_scope C1-C3, ScopeResult, write_audit, citations_from_answer, collect_run_citations)"
  - phase: 07-inference-pipeline
    provides: "inference.results.model_confidence and format_confidence_percent, the shared case file confidence_format_cases.json"
  - phase: 13-grounded-generation-safety-engine
    provides: "attribution.RegistrySnapshotResolver and resolve_citation, run_generation with FakeProvider, answer/1.0"
  - phase: 14-assistant-service-integration
    provides: "assistant_store SCHEMA_V1/V2 (insights, conversations, qa_turns, reports), answer_cache layout <processed>/<slide>/insights/<id>/{answer,evidence}.json"
  - phase: 15-report-pdf
    provides: "reporting.references.renumber_citations, pdf_checks.pdf_text/pdf_info/REPORT_TITLE/_strip_footer, text_parity.flatten_answer_text/normalize_for_parity, the WeasyPrint renderer, reporting.paths, snapshot.content_sha256/derive_report_id"
provides:
  - "provenance_audit.expected_confidence_strings(result, lang) -> ExpectedConfidence (headline + per-class strings from the STORED result.json via format_confidence_percent(model_confidence(...)))"
  - "provenance_audit.load_confidence_cases / confidence_cases_path / check_c5_contract: the shared case file loaded from repo_root(), the formatter held against every row in EN and VI"
  - "provenance_audit.check_c5 (insight_text, pdf_text, screening_display surfaces), check_c5_answer, check_c5_report (subtype, report numbers, PDF confidence, PDF title, web/PDF text parity)"
  - "provenance_audit.check_c4_report: evidence citation strings, report references vs renumber_citations, registry-derived string in the PDF text"
  - "provenance_audit.audit_store_scope(name, assistant_db, processed_dir, *, index_dir, knowledge_dir, allow_fixtures=False), open_assistant_readonly (file:<abs>?mode=ro), audit_p4_stores(run_dir, ...) naming each store p4_store/rep<i>"
  - "audit_scope(..., rendered=None): new optional keyword; RenderedAnswer(out_id, answer, result=None) lets a run-output scope run C4 and C5"
affects: [17-32 (R3-P audit_then_delete: audit_scope/write_audit signatures unchanged apart from the optional rendered keyword), 17-34 (audit CLI: must pass rendered answers with their stored results to make main/poisoned zero_error_proven, and the P4 store scopes), 17-30 (KG audit), 17-37 (P4 driver: store layout constants)]

actuals:
  tokens: 19300
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "A check flips not_checked -> checked only when ScopeResult.count records a real check: C4/C5 stay not_checked on any scope that did not supply what they need, never a vacuous pass"
    - "One confidence contract: expected strings come from format_confidence_percent over the stored result.json; the case file is loaded (never copied) to hold the formatter itself to its reference"
    - "Report PDF containment runs on Phase 15's D-62 footer-stripped text, applied identically to the expected text"
    - "Store audits open the DB only through open_assistant_readonly (resolved absolute URI, mode=ro, query_only) and report an unreadable store as a finding"

key-files:
  created: []
  modified:
    - src/ai/wsi_ai/evaluation/provenance_audit.py
    - src/ai/tests/test_eval_provenance_kg_audit.py

key-decisions:
  - "C4/C5 apply to BOTH run-output scopes (main, poisoned) and report/store scopes, but only where the caller supplies the rendered answers: audit_scope(..., rendered=[RenderedAnswer(out_id, answer, result)]) runs C4 on every evidence citation string and C5 on every answer that carries its stored result; without rendered both stay not_checked. Store scopes always supply them. Run-output rows carry no stored result today, so the 17-34 CLI must pass results for C5 on main/poisoned or those scopes stay unproven (honest, not vacuous)"
  - "ScopeResult.count flips C4/C5 to checked; IMPLEMENTED_CHECKS stays ('C1','C2','C3') as 'what audit_scope runs on every citation'. ScopeResult.add_error gained the keyword out_id for errors with no Citation (C4/C5 rows name the answer, report or out id)"
  - "check_c5_contract (formatter vs the shared case file, EN and VI, 2 x 13 rows) runs once per scope and only when at least one answer was C5-checked, so it never makes C5 'checked' on its own inside audit_scope"
  - "C5 insight rule: the result_statement block text must contain the expected headline (digit-bounded) and no other number, so 0.87, 0,87, 87.40% and ICU 67.9% for 67.8% are errors; PDF and Screening surfaces require the exact contract strings (a wrong rendering passes only if the right one is also shown)"
  - "Report-level PDF text uses Phase 15's own module-private _strip_footer/_page_line_pattern (imported function-local) so page footers and the synthetic watermark never cause false web/PDF mismatches on a real multi-page report; the same stripping is applied to the expected text"
  - "Store scope row discipline: every completed insights/qa_turns row must have answer.json whose sha256 equals answer_sha256, and every completed report must have report.json (content hash and rep_ id recomputed with Phase 15) and report.pdf (sha256 against the row); missing or tampered artefacts are error rows; non-completed rows are info; a schema-v1 store (no reports table) is info"
  - "Retained P4 stores are read at <run>/systems/p4_store/rep<i>/{assistant/assistant.sqlite3, processed/} (P4_STORE_RELPATH, P4_ASSISTANT_RELPATH, P4_PROCESSED_RELPATH): the D-52 text fixes only 'assistant_dir and a processed-dir copy under rep<i>', so these names are an assumption the P4 driver plan must match or override by calling audit_store_scope directly"

patterns-established:
  - "Planted-defect store tests copy the synthetic store (copytree) and tamper one artefact; the module-scoped store is built once with the real generation pipeline and the real Phase 15 renderer"
  - "A sqlite3.connect spy asserts every connection of an audit is a file:///...?mode=ro URI"

requirements-completed: [EVR-04]

coverage:
  - id: D1
    description: "C5 confidence contract on the insight: for every row of the shared case file (0.874, 0, 1, the boundaries and the ICU trap rows 0.6785 -> 67.8%, 0.8755 -> 87.5%) the Phase 13 rendered insight shows exactly the case-file string in EN and VI; corrupted strings (two-decimal, comma fraction, other language, ICU neighbour, extra number) are C5 errors; the expected string comes from the stored result, not the rounded LLM input"
    requirement: EVR-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_c5_confidence_uses_shared_fixture"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_c5_icu_rounding_trap_is_an_error"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_c5_expected_string_comes_from_the_stored_result_not_the_rounded_llm_input"
        status: pass
    human_judgment: false
  - id: D2
    description: "The formatter is held against the shared case file (drift is a C5 error); a missing or malformed case file refuses with provenance_errors (exit 3); an unrun check stays not_checked"
    requirement: EVR-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_c5_contract_holds_the_formatter_against_the_shared_case_file"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_c5_case_file_missing_or_malformed_refuses_exit_3"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_c5_not_run_stays_not_checked_never_a_vacuous_pass"
        status: pass
    human_judgment: false
  - id: D3
    description: "C4: rendered citation strings equal the registry-derived format (Phase 13 resolver, Phase 15 renumber_citations, pdf_text): edited answer citation, edited reference list, a PDF rendered with a different string, swapped numbering and an unknown source are each detected"
    requirement: EVR-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_rendered_citation_mismatch_detected"
        status: pass
    human_judgment: false
  - id: D4
    description: "C5 per report on the real Phase 15 renderer: subtype, PDF title metadata, confidence strings and web/PDF text parity; wrong title, subtype, confidence, web text and an unreadable PDF are errors; every case-file row reads the same on the PDF (EN and VI) and the backend EN Screening strings (AST-pinned call path)"
    requirement: EVR-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_report_level_checks_title_subtype_confidence_parity"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_c5_confidence_uses_shared_fixture_pdf_and_screening"
        status: pass
    human_judgment: false
  - id: D5
    description: "Run-output scopes can run C4 and C5 through audit_scope(rendered=...) and become zero_error_proven; without stored results C5 stays not_checked"
    requirement: EVR-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_audit_scope_rendered_answers_fill_c4_and_c5"
        status: pass
    human_judgment: false
  - id: D6
    description: "Read-only production scope: the DB is opened only through file:<abs>?mode=ro, writes raise sqlite3.OperationalError, the file sha256 is unchanged, a missing DB is a store_unreadable finding and is never created; tampered answer/evidence/PDF/report/result artefacts are error rows"
    requirement: EVR-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_production_db_opened_read_only"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_store_scope_detects_tampered_artefacts"
        status: pass
    human_judgment: false
  - id: D7
    description: "The retained P4 store scope: a synthetic systems/p4_store/rep1 with one insight and one report audits with zero errors, is zero_error_proven and appears as its own scope in audit.json; an absent store is a missing required scope (exit 3)"
    requirement: EVR-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_p4_store_scope_audited"
        status: pass
    human_judgment: false
  - id: D8
    description: "Cross-plan wiring: the 17-34 audit CLI must pass rendered answers with their stored results for main/poisoned and call audit_p4_stores/audit_store_scope for the production and P4 scopes; the P4 driver must write the store at the assumed rep<i>/assistant/assistant.sqlite3 + rep<i>/processed layout; the VI Screening string is the Phase 10 frontend surface"
    verification: []
    human_judgment: true
    rationale: "No test of this plan can assert another plan's wiring, the real P4 store layout (not yet written by any driver) or the frontend vitest/Playwright run; the 17-04 five-suite gate and the 17-34 verifier must confirm"

duration: 20 min
completed: 2026-10-26
status: complete
---

# Phase 17 Plan 29: Provenance Audit C4/C5 and Read-Only Store Scopes Summary

**C4 rendered-citation and C5 report-level checks (one confidence display contract held against the shared case file across insight, PDF and backend Screening, plus title, subtype and web/PDF parity) and read-only `mode=ro` audits of the production assistant store and the retained P4 stores, all recorded on 17-28's ScopeResult rows**

## Performance

- **Duration:** 20 min
- **Started:** 2026-10-26T07:18:47Z
- **Completed:** 2026-10-26T07:38:37Z
- **Tasks:** 3 (tracer, then two TDD tasks)
- **Files modified:** 2 (`provenance_audit.py` +793/-6, `test_eval_provenance_kg_audit.py` +669)
- **Commits:** 5 (tracer feat, RED test + GREEN feat for Task 2, RED test + GREEN feat for Task 3) plus this summary

## Accomplishments

- **C5 confidence (R-44, XR-11):** `expected_confidence_strings` is always `format_confidence_percent(model_confidence(result)[0], lang)` over the stored `result.json`. The shared case file is loaded from `repo_root()/src/ai/tests/fixtures/confidence_format_cases.json` (two references in the module, no second table); `check_c5_contract` holds the formatter to every row in EN and VI. The Phase 13 insight (FakeProvider, synthetic index) shows the case-file string for all 13 rows in EN and VI; the ICU trap rows 0.6785 and 0.8755 give `67.8%`/`87.5%` and the neighbours `67.9%`/`87.6%` are errors.
- **C4 (D-41):** evidence citation strings, the report's reference list (vs Phase 15 `renumber_citations`) and the registry-derived string in the PDF text (`pdf_text`) are checked with Phase 13 `RegistrySnapshotResolver`/`resolve_citation`; nothing is re-implemented.
- **C5 per report:** subtype equals `result.json` `predicted_class`; PDF `Title` is `AI Screening Support Report` (Phase 15 `REPORT_TITLE`, `pdf_info`); the report numbers and the PDF show the contract strings; every web answer's `flatten_answer_text` is contained in the footer-stripped PDF text. Verified on the **real Phase 15 renderer**, EN and VI, 26 renders over all case rows.
- **Screening:** the backend `_display_percents` call path is pinned by an AST test (one `format_confidence_percent(value, "en")` call, used for both probability maps) and each EN Screening string equals the case-file `en` value for every row.
- **Store scopes (D-41 c, d; D-52):** `audit_store_scope` reads completed `insights`, `qa_turns` and `reports` rows with their `answer.json`, `evidence.json`, `report.json`, `report.pdf` and the stored `result.json`; `audit_p4_stores` audits each `systems/p4_store/rep<i>` as its own scope. A clean synthetic store is `zero_error_proven` (C1-C5 all checked).
- **Read-only (T-17-29-01):** `open_assistant_readonly` opens `file:///<abs path>?mode=ro` with `PRAGMA query_only`; a spy on `sqlite3.connect` shows every connection of the audit is such a URI, writes raise `sqlite3.OperationalError`, the DB sha256 is unchanged, a relative path is resolved absolutely, and a missing DB is a `store_unreadable` finding and is not created.

## Task Commits

1. **Task 1 (tracer): C5 confidence over a rendered insight against the shared case file** - `2445db7` (feat)
2. **Task 2: C4 rendered citations and the rest of C5** - RED `3a9cdf0` (test), GREEN `f2e22b4` (feat)
3. **Task 3: read-only production scope and the P4-store scope** - RED `187d0dc` (test), GREEN `57ec856` (feat)

**Plan metadata:** the commit of this summary (docs).

**Tracer re-verify (autonomous gate):** after committing Task 1, `pytest tests/test_eval_provenance_kg_audit.py -k c5` re-run end to end: 8 passed, so "Tracer verified end-to-end — expanding". Task 2 and 3 followed.

## TDD Gate Compliance

Task 2 and Task 3 each have a `test(17-29)` RED commit (failing with `AttributeError` on the missing functions, i.e. for the right reason) followed by a `feat(17-29)` GREEN commit. No refactor commits. One extra behaviour (`audit_scope(rendered=...)`, test `test_audit_scope_rendered_answers_fill_c4_and_c5`) was written test-first in the Task 2 GREEN commit rather than in its own RED commit.

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/provenance_audit.py` - C4/C5 checks, the confidence contract, store scopes, read-only opener, P4 discovery
- `src/ai/tests/test_eval_provenance_kg_audit.py` - 14 existing tests unchanged and passing; 14 new test functions (28 total) including the synthetic store world

## Decisions Made

See `key-decisions` above. The ones other plans depend on:

- **New keywords/names (all additive, defaults preserve behaviour):** `audit_scope(..., rendered=None)`; `ScopeResult.add_error(..., *, out_id=None)`; new public functions `check_c4_report`, `check_c5`, `check_c5_answer`, `check_c5_contract`, `check_c5_report`, `expected_confidence_strings`, `load_confidence_cases`, `confidence_cases_path`, `insight_statement_text`, `open_assistant_readonly`, `audit_store_scope`, `audit_p4_stores`; new dataclasses `RenderedAnswer`, `ExpectedConfidence`; constants `CONFIDENCE_CASES_RELPATH/SCHEMA`, `P4_STORE_RELPATH`, `P4_ASSISTANT_RELPATH`, `P4_PROCESSED_RELPATH`. `write_audit` and the existing `audit_scope` parameters are unchanged, so 17-32's `audit_scope("poisoned", citations, index_dir=..., knowledge_dir=..., allow_fixtures=...)` and `write_audit(...)` calls work as before (C4/C5 stay `not_checked` there unless it passes `rendered`).
- **Applicability of C4/C5:** to every scope that supplies rendered answers (run outputs) or reads a store (always); never reported checked otherwise.
- **New error codes:** C4 `citation_string_mismatch`, `reference_mismatch`, `citation_not_in_pdf`, `source_not_in_snapshot`, `snapshot_unreadable`, `report_unreadable`, `answer_unreadable`, `pdf_unreadable`; C5 `confidence_mismatch`, `confidence_extra_number`, `confidence_contract_drift`, `confidence_value_mismatch`, `result_statement_missing`, `result_unreadable`, `result_unavailable`, `subtype_mismatch`, `subtype_not_in_pdf`, `report_title_mismatch`, `web_pdf_text_mismatch`, `pdf_unreadable`, `report_content_sha256_mismatch`, `pdf_sha256_mismatch`, `report_unavailable`, `answer_unavailable`, `row_invalid_id`; C1 (store rows) `store_unreadable`, `answer_unavailable`, `answer_sha256_mismatch`, `row_invalid_id`.

## Deviations from Plan

### Plan wording corrected (not code deviations)

**1. [Stale plan context] Phase 15 and Phase 14 artefacts exist**
- The plan says `wsi_ai.reporting.*` and the Phase 14 store "do NOT exist yet"; both exist since the 2026-10-25 dev merge. Both task preconditions held and were used directly (real renderer, real `AssistantStore` DDL).

**2. [Scope narrowing, orchestrator-directed] Screening is EN-only on the backend**
- **Plan said:** "the backend-served Screening display string in EN and VI".
- **Found:** `analysis_service._display_percents` calls `format_confidence_percent(value, "en")` only; there is no backend VI Screening string.
- **Done:** EN backend path covered (AST text check of the call site plus the same `wsi_ai` formatter with `"en"`, every case row); `check_c5` is language-generic, and the VI Screening surface is Phase 10's frontend `formatPercent`, covered by the existing vitest (`i18n.test.tsx`) and Playwright (`screening.spec.ts`) case-file tests (a test asserts both files reference `confidence_format_cases`; no Node runner added). No backend VI path was invented.

### Auto-fixed Issues

**3. [Rule 1 - Bug] Whole-PDF containment gave false web/PDF mismatches on a real report**
- **Found during:** Task 3 (first clean store run).
- **Issue:** `flatten_answer_text(answer) in normalize_for_parity(pdf_text)` failed for a real multi-page report: pdftotext interleaves the page footer and the synthetic watermark into paragraphs (`...PREDICTION.TEST OUTPUT`), which Phase 15's committed short fixtures never hit. A false C5 error would block ship (exit 3).
- **Fix:** all report PDF containment (C4 citations, C5 subtype/confidence/parity) now runs on Phase 15's D-62 footer-stripped text via its `_strip_footer`/`_page_line_pattern` (the same helpers `check_report_pdf` uses), with the same stripping applied to the expected text. Imported function-local; module-private use is recorded here.
- **Files modified:** `src/ai/wsi_ai/evaluation/provenance_audit.py`
- **Verification:** `test_report_level_checks_title_subtype_confidence_parity` (drifted web text still flagged), `test_production_db_opened_read_only`, `test_p4_store_scope_audited`.
- **Committed in:** 57ec856

**4. [Rule 2 - Missing critical] Run-output scopes needed a way to run C4/C5**
- **Found during:** Task 2 (STATE note "fill C4/C5 on 17-28's ScopeResult").
- **Issue:** plan lists only report and store checks, so main/poisoned could never become `zero_error_proven`.
- **Fix:** optional `audit_scope(rendered=[RenderedAnswer(...)])` and `RenderedAnswer`; default `None` keeps 17-28/17-32 behaviour. Added `audit_p4_stores` (plan said "the same reader audits the retained p4 stores") and `open_assistant_readonly` as the single sanctioned opener.
- **Committed in:** f2e22b4, 57ec856

**5. [Test adjustment] One RED assertion changed in the GREEN commit**
- `test_rendered_citation_mismatch_detected` case (b) no longer requires `citation_not_in_pdf` when only `report.json` was edited: C4 checks the registry-derived string against the PDF, and that string is (correctly) present in the untouched PDF. The case still requires `reference_mismatch` and `citation_string_mismatch`; case (c) covers `citation_not_in_pdf`. The RED-commit report fixtures also needed a test-side `sources-snapshot` for the two hand-written fixture sources (written out independently of the report).

**6. [Test layout] `test_c5_confidence_uses_shared_fixture` split in two**
- The insight half keeps the plan's name; the PDF and Screening halves are `test_c5_confidence_uses_shared_fixture_pdf_and_screening` (26 real PDF renders, kept separate for failure granularity).

---

**Total deviations:** 2 plan-wording corrections, 2 auto-fixed (1 bug, 1 missing critical), 2 test adjustments
**Impact on plan:** no scope creep beyond additive keywords; all plan truths hold.

## Issues Encountered

- Task 1 VI insight rendering with the default FakeProvider scenario failed validation (English text); the VI tests use Phase 13's scripted `compliant_insight_vi` scenario.
- `ruff format --check` would reformat `provenance_audit.py` (17-28's long-line style); not enforced by the project's `ruff check`, left as is.
- A `mode=ro` connection to a WAL-mode store can create `-shm`/`-wal` sidecar files next to the DB (the DB file itself stays byte-identical, which the test asserts); acceptable for the audit, noted for the production DB.

## Known Stubs

None. No hardcoded empty values, placeholders or unwired data in the changed files.

## Threat Flags

None. The new filesystem and SQLite surface is exactly the plan's threat model (T-17-29-01 read-only DB, T-17-29-02 one confidence contract, T-17-29-03 citation strings and title); no network, no writes under `data/`, no import of the backend (`test_eval_import_guard.py` and the Phase 11 boundary tests pass).

## User Setup Required

None - no external service configuration required.

## Verification run

- `cd src/ai && pytest tests/test_eval_provenance_kg_audit.py` (plan verification): passed (39 tests incl. parametrized, from `--junitxml`-style totals of the combined run below).
- Combined run: `tests/test_eval_provenance_kg_audit.py tests/test_eval_import_guard.py tests/test_knowledge_import_boundaries.py tests/test_knowledge_import_guard.py tests/test_retrieval_import_guard.py tests/test_generation_import_guard.py tests/test_generation_render.py tests/test_eval_poison_guard.py`: 130 passed.
- Acceptance: `grep -c "confidence_format_cases.json" provenance_audit.py` prints 2; `mode=ro` appears in the module; `ruff check` clean on both changed files.
- Not run (orchestrator post-wave gate): full src/ai, backend and experiments suites; the frontend vitest/Playwright suites.

## Next Phase Readiness

- 17-32 can keep calling `audit_scope("poisoned", ...)` and `write_audit(...)` unchanged.
- 17-34's audit CLI should: pass `rendered=` (answers with stored results) for main/poisoned if it wants those scopes proven, call `audit_store_scope("production", <data/assistant/assistant.sqlite3>, <data/processed>, ...)` and `audit_p4_stores(run_dir, ...)`, and pass `require_scopes=("main","poisoned","production","p4_store/rep1", ...)` to `write_audit`.
- Open: the P4 driver must write the store at `rep<i>/assistant/assistant.sqlite3` and `rep<i>/processed/` (or call `audit_store_scope` with its own paths).

---
*Phase: 17-rag-safety-systems-evaluation*
*Completed: 2026-10-26*

## Self-Check: PASSED

- Files: `src/ai/wsi_ai/evaluation/provenance_audit.py` and `src/ai/tests/test_eval_provenance_kg_audit.py` exist; no files created.
- Commits found in `git log`: 2445db7, 3a9cdf0, f2e22b4, 187d0dc, 57ec856.
- Plan verification and acceptance criteria re-run green (see Verification run).
