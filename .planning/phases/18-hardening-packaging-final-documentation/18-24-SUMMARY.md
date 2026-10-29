---
phase: 18-hardening-packaging-final-documentation
plan: 24
subsystem: docs
tags: [docs, architecture, docs-consistency, d-27, d-28, f-10, r-17, r-27]

requires:
  - phase: 18-21
    provides: experiments/configs/release_v1.yaml and rag_run.live_fingerprints (the release freeze the new section 9.3 describes)
  - phase: 18-08
    provides: the OpenAPI-based route inventory pattern (get_paths over app.openapi()) and the no-path-leak and route-id tests the section 4 conventions cite
  - phase: 17-04
    provides: the dev-only Phase 17 evaluation section and its caveats, merged into section 3.14 and section 10.3
  - phase: 15-03
    provides: the report flow, merged into section 3.13
  - phase: 14-03
    provides: the assistant request path and status snapshot, described in section 3.12
provides:
  - src/backend/tests/test_docs_consistency.py (helpers REPO, parse_md_tables, numbered_section, table_with_header, strip_code, load_script; four tests)
  - docs/ARCHITECTURE.md as the v1.0 architecture (ten numbered sections, 1509 lines, 46-row one-row-per-route API table, 23-row wsi_ai package table with a torch column)
affects: [18-25, 18-26, 18-28, 18-32 (later DOC-02 tests reuse the helpers), 18-27 demo block]

actuals:
  tokens: 37500   # chars/4 over this run's diff (5b56d8d..HEAD, 150187 added and removed lines)
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "docs-as-tested: a markdown table is parsed (backtick-aware pipe split) and compared by set equality with the code inventory (app.openapi()['paths'], src/ai/wsi_ai directory listing)"
    - "OpenAPI document, never app.routes, is the route source (the routers are included with prefix /api and the route list does not flatten them)"
    - "a not-blind guard next to each comparison (minimum inventory size plus named members) so an empty inventory cannot pass"

key-files:
  created:
    - src/backend/tests/test_docs_consistency.py
  modified:
    - docs/ARCHITECTURE.md

key-decisions:
  - "docs/ARCHITECTURE.md is not in DEFAULT_FROZEN_PATTERNS: checked against DEFAULT_FROZEN_PATTERNS in src/ai/wsi_ai/release.py and the 114-file list of release_v1.yaml before editing, so no freeze --reason entry is needed"
  - "The package-coverage test covers every top-level module of wsi_ai (privacy, evidence_io, slide_identity as well as release, maintenance, committed_json), stricter than the plan's minimum, and also rejects a row naming a package that is gone"
  - "The torch column takes four values (no, yes, mixed, lazy), assigned from an AST scan of top-level versus function-level imports of torch, timm, torchvision and transformers per package, not from the older prose table"
  - "Held-out and Phase 13 statements that had gone stale are corrected in the merged text, not copied: the Phase 16 test was accessed once (aggregates in docs/vision-heldout-report.md) and the Phase 13 live runs happened; the Phase 17 dev-only caveats are kept verbatim in meaning"
  - "No systems benchmark record, Phase 17 report, reproduction script, lint gate or profiling artefact is described as existing; the acceptance grep for systems_v1 and phase17-report returns 0"

patterns-established:
  - "Section 4 is the one place a route is documented; the Phase 10 parameter and ETag tables sit under it as 4.1 and are linked, not duplicated"
  - "One owner section per topic with ADR numbers cited; phase reports are linked, not copied"

requirements-completed: [DOC-02]

coverage:
  - id: D1
    description: "test_every_api_route_is_documented fails when a route is added, renamed or removed without a row in the ARCHITECTURE section 4 table (46 rows, one per (METHOD, path) of app.openapi())"
    requirement: DOC-02
    verification:
      - kind: unit
        ref: "src/backend/tests/test_docs_consistency.py::test_every_api_route_is_documented"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_docs_consistency.py::test_openapi_inventory_is_not_blind"
        status: pass
      - kind: other
        ref: "mutation check: deleting the GET /api/health row makes the test fail naming the route; restored byte-identical"
        status: pass
    human_judgment: false
  - id: D2
    description: "test_architecture_lists_every_wsi_ai_package fails when a wsi_ai package or top-level module has no row in the section 2 package table, when a row names a missing one, or when the torch column is not no, yes, mixed or lazy"
    requirement: DOC-02
    verification:
      - kind: unit
        ref: "src/backend/tests/test_docs_consistency.py::test_architecture_lists_every_wsi_ai_package"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_docs_consistency.py::test_wsi_ai_inventory_is_not_blind"
        status: pass
      - kind: other
        ref: "mutation check: deleting the wsi_ai.maintenance row makes the test fail naming maintenance; restored byte-identical"
        status: pass
    human_judgment: false
  - id: D3
    description: "docs/ARCHITECTURE.md is retitled v1.0 and has exactly the ten D-28 sections, no absolute host path, barcode or GDC UUID, and still states that the held-out campaigns 17-41..17-48 are deferred"
    requirement: DOC-02
    verification:
      - kind: other
        ref: "grep -cE '^## (1|2|3|4|5|6|7|8|9|10)\\. ' docs/ARCHITECTURE.md = 10; head -1 contains v1.0; grep -cE '/home/|/media/' = 0; grep -q 17-41 succeeds; grep -cE 'systems_v1|phase17-report' = 0"
        status: pass
      - kind: other
        ref: "wsi_ai.privacy TCGA_BARCODE and GDC_UUID scan of the document: 0 and 0; every backticked repo path and wsi_ai module in the document exists"
        status: pass
    human_judgment: false
  - id: D4
    description: "Every behavioural claim of the new sections (job kinds and lanes, GPU session order, assistant request path, identifiers, caches, security model, cleanup tools, release freeze, honesty rules) matches the source it cites"
    requirement: DOC-02
    verification: []
    human_judgment: true
    rationale: "Prose accuracy is not asserted by a test; each claim was checked against the code or a committed doc while writing (see Self-Check), but a reader should confirm the security model and honesty wording"

duration: 23 min
completed: 2026-10-29
status: complete
---

# Phase 18 Plan 24: ARCHITECTURE v1.0 and the docs-consistency tests Summary

**docs/ARCHITECTURE.md rewritten as the ten-section v1.0 architecture with a 46-row route table and a 23-row `wsi_ai` package table, both enforced against the code by `test_docs_consistency.py`.**

## Performance

- **Duration:** about 23 min (start taken from the first command of this run, 2026-10-29T08:12+07:00; the full backend suite then ran 5 min 43 s)
- **Started:** 2026-10-29T01:12Z
- **Completed:** 2026-10-29T01:35Z
- **Tasks:** 2 (Task 1 is a tracer; the interactive tracer stop was waived by the user's instruction to run the de-scoped phase straight through, so Task 1's verify was re-run and passed before Task 2 started)
- **Files modified:** 2 (1 created, 1 rewritten)

## Accomplishments

- Task 1: `test_docs_consistency.py` with the shared helpers and `test_every_api_route_is_documented`, written first and run red (no section 4 existed), then the API section was rewritten as `| Method | Path | Purpose | Response / errors |` with one row per route: 46 operations from `app.openapi()["paths"]`, exact FastAPI path patterns (`/api/slides/{slide_id}/slide_files/{level}/{tile}.jpeg`), upper-case methods. Error codes per row come from `app/errors.py` and the route code.
- Task 2: the ten D-28 sections.
  1. System overview: diagram, processes, the five job kinds with lane, priority, scope, lease, Ollama-unload and torch-free columns read from `JOB_KINDS`, and the CLI inventory.
  2. Components: backend services table, the `wsi_ai` package table with the torch column (checked by an AST scan), the retained module reference with Phase 16, 17 and 18 rows added, and a frontend table extended with the Phase 15 assistant, report and held-out components.
  3. Data flows: vision (3.1 to 3.8), knowledge build (3.9), GraphRAG retrieval (3.10), GPU arbitration (3.11), assistant request path plus generation (3.12), report (3.13), the Phase 17 harness (3.14), coordinates (3.15).
  4. API contracts: conventions, the route table, and the explainability parameter, ETag and error tables as 4.1.
  5. Identifiers: 16 prefixes with regexes and derivations from the code, plus the non-prefixed ids.
  6. On-disk artefacts: the retained inventory plus `dispatcher.json` and `release_v1.yaml`.
  7. Caches and identities, 8. Security model (loopback, no auth, CORS as configured, the accepted `file_size_bytes` quasi-identifier deferred to v2), 9. Resource lifecycle and cleanup (start-up order, `maintenance du` and `prune-tmp`, `index prune`, the release freeze), 10. Honesty surfaces (levels, screening wording, what the numbers are, wording and sources).
- The Phase 17 section is merged into 3.14 and 10.3 with its caveats: numbers are dev-only, the dev labels are AI/script-made (ADR-64), the held-out campaigns 17-41..17-48 are deferred and never ran, and no systems measurement or Phase 17 report exists.
- Two statements that had gone stale in the older text were corrected while merging (see Deviations).

## Task Commits

1. **Task 1: docs-consistency helpers and the route test against a one-row-per-route API table** - `2aeb027` (docs)
2. **Task 2: the full v1.0 ARCHITECTURE and the package-coverage test** - `1c237da` (docs)

**Plan metadata:** the docs commit carrying this SUMMARY (STATE.md, ROADMAP.md and REQUIREMENTS.md are left to the orchestrator).

## Files Created/Modified

- `src/backend/tests/test_docs_consistency.py` - helpers (`REPO`, `DOCS`, `parse_md_tables`, `numbered_section`, `table_with_header`, `strip_code`, `load_script`) and four tests (two inventories guarded against being blind, two comparisons)
- `docs/ARCHITECTURE.md` - the v1.0 architecture, 1509 lines

## Decisions Made

See `key-decisions`. In short: the document is not frozen (verified before editing); the package test is stricter than the plan; the torch column comes from an AST scan; stale statements were corrected rather than copied.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Stale Phase 16 statement in the merged section**
- **Found during:** Task 2 (merge of the Phase 16 owner section)
- **Issue:** the older text said "Everything here is implemented and synthetic-tested; no real held-out number exists" and the title block said the section "contains no real result". The vision test was accessed once (`docs/vision-heldout-report.md`, `release_v1.yaml` `test_access_count: 1`).
- **Fix:** section 3.8 now states the single real access and points to the published report as the only source of held-out numbers; no number is copied.
- **Files modified:** docs/ARCHITECTURE.md
- **Verification:** the statement matches the committed report and release manifest.
- **Committed in:** 1c237da

**2. [Rule 1 - Bug] Stale Phase 13 and Phase 9 statements in the merged sections**
- **Found during:** Task 2
- **Issue:** the Phase 13 heading said "live runs pending 13-09" and the Phase 9 text said "Nothing in this section is a result ... implemented and tested on clearly synthetic fixtures", although the live `-m ollama` suite and the real ablation have run.
- **Fix:** 3.12 says the unit suites use `FakeProvider` and fixtures and only the CLI `smoke` and the `-m ollama` suite call a live server; 3.7 says the mechanics were also run on the real cohort and that numbers live in run directories and model cards.
- **Files modified:** docs/ARCHITECTURE.md
- **Committed in:** 1c237da

**3. [Rule 2 - Missing critical] A not-blind guard beside each comparison, and a stricter package test**
- **Found during:** Task 1 and Task 2
- **Issue:** the plan names two tests; a comparison against an empty inventory would pass silently (the failure mode `test_no_path_leaks.py` documents).
- **Fix:** added `test_openapi_inventory_is_not_blind` and `test_wsi_ai_inventory_is_not_blind`; the package test also covers every top-level module and fails on a row for a package that no longer exists.
- **Files modified:** src/backend/tests/test_docs_consistency.py
- **Committed in:** 2aeb027, 1c237da

---

**Total deviations:** 3 auto-fixed (2 stale-text bugs, 1 missing guard)
**Impact on plan:** all three are corrections to what the plan asked to merge or test; no scope growth beyond two guard tests.

## Issues Encountered

- The first RED run failed on `no '## 4. ' section found` as intended. The section lookup initially ended at the next numbered heading, which would have swallowed the unnumbered legacy sections during Task 1; it now ends at the next `## ` heading of any kind.
- `docs/ARCHITECTURE.md` was verified not to be frozen: it is absent from `DEFAULT_FROZEN_PATTERNS` and from the file list of `release_v1.yaml`, so no `freeze --reason` entry was needed.

## Verification

- Targeted: `tests/test_docs_consistency.py` 4 passed, 0 failed.
- Full backend suite (detached, `--junitxml`): 895 tests, 882 passed, 13 skipped, 3 deselected (the `ollama` marker), 0 failed, 0 errors, 343 s. Baseline was 878 passed and 13 skipped; the difference is the 4 new tests.
- Plan acceptance: ten `## N. ` headings; `head -1` contains v1.0; no `/home/` or `/media/`; `17-41` present; no `systems_v1` or `phase17-report`.

## Known Stubs

None. No placeholder text, empty value or unwired data source was added.

## Threat Flags

None. No endpoint, auth path, file access or schema was added; the change is documentation and a read-only test. T-18-24-01 is mitigated by the route-set equality test; T-18-24-02 by the host-path, barcode and UUID scans run on the document (the permanent docs-wide test arrives in 18-28).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- The helpers are in place for the later DOC-02 tests (settings, error codes, ADR numbering, links, counts) of 18-25, 18-26, 18-28 and 18-32; `load_script` is ready for `reproduce_v1` if that plan runs.
- `DOC-02` is declared by 18-02, 18-25, 18-26, 18-28, 18-32 and this plan; the sibling plans without a SUMMARY mean the shared-ID gate (#2388) should keep it from reading Complete yet.

## Self-Check: PASSED

- FOUND: src/backend/tests/test_docs_consistency.py
- FOUND: docs/ARCHITECTURE.md (1509 lines, ten numbered sections)
- FOUND commit 2aeb027 and commit 1c237da
- Re-ran all acceptance criteria of both tasks and the plan-level verification: pass
- Claims checked against source while writing: job kinds and lanes (`job_kinds.py`, `job_service.py`), GPU session order and constants (`gpu_session.py`, `gpu_lease.py`, `lease_yield.py`), assistant request path (`assistant_service.py`), identifiers (the owning modules), settings and CORS (`core/config.py`, `main.py`), cleanup tools (`maintenance.py`, `index_store.py`), release checks (`release.py`), torch column (AST scan), and the honesty and held-out wording (`vision-heldout-report.md`, `docs/TODO.md` "Phase 17")

---
*Phase: 18-hardening-packaging-final-documentation*
*Completed: 2026-10-29*
