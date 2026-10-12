---
phase: 06-tcga-nsclc-cohort-acquisition-qc
plan: 01
subsystem: privacy
tags: [privacy, redaction, data-06, r-28, r-39, torch-free, exit-codes]

requires:
  - phase: 04-spike-and-hygiene
    provides: HYG-03 (no data_dir in /api/health) and the two TCGA spike slides under data/raw/tcga_nsclc/slides/
  - phase: 05-cv-and-paths
    provides: wsi_ai.runtime.paths (PathConfigError, is_absolute_path_string, pointer escaping)
provides:
  - wsi_ai.privacy torch-free leak scanner (TCGA_BARCODE, GDC_UUID, INTERNAL_ID, PATH_LIKE, URL_OR_DOI, PrivacyFinding, PrivacyLeakError, scan_public_payload, assert_public_payload_clean)
  - slide_identity.public_display_name wired into the slide registry (no barcode/UUID in any API body)
  - wsi_ai.datasets package skeleton and tcga_nsclc single-source TCGA_ACKNOWLEDGEMENT / GDC_CITATION / ATTRIBUTION_TEMPLATE / PUBLIC_TEXT_FIELDS / attribution_text
  - wsi_ai.datasets.errors shared D-53 error codes and D-54 exit-code table with cli_guard
affects: [06-05, 06-07, phase-07, phase-10, phase-13, phase-14, phase-15, phase-16]

actuals:
  tokens: 11900
  tasks: 3
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Findings carry a JSON pointer and a kind only; a leaking key is rendered *key<n>, so reporting a leak never re-leaks it"
    - "GET routes are enumerated from app.openapi()['paths'], never app.routes (routers under /api are not flattened)"
    - "Every dataset CLI wraps its body in errors.cli_guard: one JSON object on stderr, exit 1/2/3 by D-54"
    - "Subprocess-per-module torch-free import test, plus a stdlib-only name check"

key-files:
  created:
    - src/ai/wsi_ai/privacy.py
    - src/ai/wsi_ai/datasets/__init__.py
    - src/ai/wsi_ai/datasets/tcga_nsclc.py
    - src/ai/wsi_ai/datasets/errors.py
    - src/ai/tests/test_slide_display_name.py
    - src/ai/tests/test_privacy.py
    - src/ai/tests/test_datasets_torch_free.py
    - src/ai/tests/test_datasets_errors.py
    - src/backend/tests/test_tcga_redaction.py
  modified:
    - src/ai/wsi_ai/slide_identity.py
    - src/ai/wsi_ai/__init__.py
    - src/backend/app/services/slide_registry.py

key-decisions:
  - "privacy.py exported pattern names are a stability contract (Phase 13 hashes the file): later changes must be additive"
  - "A TCGA barcode in any path part wins over a GDC UUID: display name is 'TCGA slide <slide_id[6:14]>', else 'Slide <slide_id[6:14]>', else the plain stem"
  - "'data/' at a token boundary is flagged as PATH_LIKE even in prose ('training data/labels'); documented and pinned by test_prose_data_slash_cases"
  - "DATA-06 stays Partial at Phase 6 exit (Phase 10 About-data and Phase 15 PDF complete it), so it is not marked complete here"

patterns-established:
  - "Public-text constants live once in tcga_nsclc; renderers import them, never copy the wording (R-39)"
  - "Dataset errors: DatasetError(code, message) validates code against ERROR_CODES; subclasses may fix a default code"

requirements-completed: [DATA-06]

coverage:
  - id: D1
    description: "GET /api/slides and /api/slides/{id} show 'TCGA slide <8 hex>' / 'Slide <8 hex>' instead of barcode or UUID; other names unchanged and CMU-1 still sorts first (D-49)"
    requirement: DATA-06
    verification:
      - kind: unit
        ref: "src/ai/tests/test_slide_display_name.py (5 tests)"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_tcga_redaction.py#test_tcga_display_name_redacted_in_list_and_metadata"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_tcga_redaction.py#test_non_tcga_names_unchanged"
        status: pass
    human_judgment: false
  - id: D2
    description: "All 16 GET paths from app.openapi() requested with fixture, corrupt-slide and unknown ids leak no barcode, UUID, file name or path (D-50)"
    requirement: DATA-06
    verification:
      - kind: integration
        ref: "src/backend/tests/test_tcga_redaction.py#test_no_barcode_uuid_filename_or_path_in_api_bodies"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_tcga_redaction.py#test_openapi_enumeration_not_blind"
        status: pass
    human_judgment: false
  - id: D3
    description: "wsi_ai.privacy pattern contract (D-56): barcode, UUID, anchored PATH_LIKE, URL/DOI allowed only in url_fields, INTERNAL_ID switch, keys scanned, pointer-only findings, empty/encoding/concurrency edges"
    requirement: DATA-06
    verification:
      - kind: unit
        ref: "src/ai/tests/test_privacy.py (38 cases)"
        status: pass
    human_judgment: false
  - id: D4
    description: "TCGA acknowledgement, GDC citation and attribution template exist exactly once, importable torch-free (R-39, D-51)"
    requirement: DATA-06
    verification:
      - kind: unit
        ref: "src/ai/tests/test_privacy.py#test_urls_and_dois_allowed_only_in_url_fields"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_torch_free.py#test_privacy_and_tcga_texts_import_no_http_or_openslide"
        status: pass
    human_judgment: false
  - id: D5
    description: "Shared D-53 error codes (22) and D-54 exit-code table (1/2/3, never 4-8) with cli_guard"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_errors.py (5 tests)"
        status: pass
    human_judgment: false
  - id: D6
    description: "The single-source rule for the acknowledgement wording (no second copy anywhere)"
    requirement: DATA-06
    verification: []
    human_judgment: true
    rationale: "Absence of duplicated prose across the repo is a judgment; test_datasets_docs (a later plan) compares README/runbook strings to the constants"

duration: 29min
completed: 2026-10-12
status: complete
---

# Phase 6 Plan 01: Privacy scanner, TCGA text constants, display-name redaction and shared error table Summary

**A torch-free `wsi_ai.privacy` leak scanner, a barcode/UUID-redacting `public_display_name` wired into the slide registry and proven across all 16 OpenAPI GET routes, the single-source TCGA acknowledgement constants, and the shared 22-code / exit-1-2-3 error table for the Phase 6 CLIs.**

## Performance

- **Duration:** 29 min (Tasks 2 and 3 after the tracer checkpoint)
- **Started:** 2026-10-12T12:59:20Z
- **Completed:** 2026-10-12T13:28:54Z
- **Tasks:** 3
- **Files modified:** 12 (9 created, 3 modified)

## Accomplishments

- A TCGA-named slide lists as `TCGA slide <8 hex>` through the real registry and API; the spike slides under `data/raw/tcga_nsclc/slides/` no longer show a barcode.
- `test_no_barcode_uuid_filename_or_path_in_api_bodies` requests all **16 GET paths** found through `app.openapi()["paths"]` (health, slides list/detail, DZI, tile, tissue mask and overlay, patch preview, encoders, models, analysis-status, patch-extractions, features, feature detail, inference, jobs) with a valid slide, a corrupt TCGA-named `.svs` and an unknown id, plus a real tissue-mask id; JSON bodies scan clean, the DZI XML scans clean under `url_fields={"xml"}`, images are skipped, and the literal barcodes/UUIDs/file names occur in no text body (including 404/422 bodies).
- `test_privacy.py` (38 cases) pins every D-56 rule: project ids `TCGA-LUAD`/`TCGA-LUSC` and the filled attribution pass, `/api/...` routes and `LUAD/LUSC`, `1/2`, `and/or` pass, URLs/DOIs only inside `url_fields`, `INTERNAL_ID` only with `forbid_internal_ids=True`, leaking keys appear as `*key<n>`, pointers and `PrivacyLeakError` messages never contain the leaked text, plus the empty/scalar, case/non-ASCII and 8-thread edges.
- `wsi_ai.datasets` package (docstring only) with `tcga_nsclc` constants (`TCGA_ACKNOWLEDGEMENT`, `GDC_CITATION` with the U+2013 dash, `ATTRIBUTION_TEMPLATE`, `PUBLIC_TEXT_FIELDS`, `attribution_text`) and `errors.py` (`ERROR_CODES` = the 22 D-53 codes, `EXIT_CODES` per D-54, `NEVER_USED_EXIT_CODES`, `DatasetError` family, `exit_code_for`, `error_payload`, `cli_guard`).
- Torch-free guarantee: each of `wsi_ai.privacy`, `wsi_ai.datasets.errors`, `wsi_ai.datasets.tcga_nsclc` is imported in its own subprocess with torch/timm/qdrant_client/transformers/weasyprint absent; the combined privacy+tcga_nsclc import also has httpx and openslide absent; the stdlib-only modules import only stdlib names plus `wsi_ai`.

## Task Commits

1. **Task 1: A barcode never reaches /api/slides (tracer)** - `1a22c0e` (feat)
2. **Task 2: The pattern contract, single-source texts and datasets package** - `a7b6513` (feat; TDD: the first run of `test_privacy.py` failed at collection because `wsi_ai.datasets` did not exist, then exposed the PATH_LIKE defect below)
3. **Task 3: Every GET route scanned, torch-free imports, error/exit-code table** - `fd5718e` (feat)

**Plan metadata:** see the `docs(06-01)` commit that adds this file.

_Note: Tasks 2 and 3 are `tdd="true"` but share one commit each; the privacy implementation already existed from the tracer, so a separate RED commit would have been mostly green tests._

## Files Created/Modified

- `src/ai/wsi_ai/privacy.py` - leak scanner and patterns (stdlib only)
- `src/ai/wsi_ai/slide_identity.py` - `public_display_name(relative_path, slide_id)`
- `src/backend/app/services/slide_registry.py` - `display_name = public_display_name(rel, slide_id)`
- `src/ai/wsi_ai/datasets/__init__.py` - docstring-only package
- `src/ai/wsi_ai/datasets/tcga_nsclc.py` - acknowledgement, citation, attribution constants
- `src/ai/wsi_ai/datasets/errors.py` - D-53 codes, D-54 exit codes, `cli_guard`
- `src/ai/wsi_ai/__init__.py` - docstring lists `datasets` and `privacy`
- `src/ai/tests/test_slide_display_name.py`, `test_privacy.py`, `test_datasets_torch_free.py`, `test_datasets_errors.py` - unit tests
- `src/backend/tests/test_tcga_redaction.py` - redaction and all-GET-routes scan

## Decisions Made

- Followed the plan for pattern shapes, kinds and exit-code mapping; see `key-decisions` above for the choices the plan left implicit (barcode beats UUID in display names; `data/` in prose is flagged and documented).
- Distinguished the valid and the corrupt fixture in the route test by whether `GET /api/slides/{id}` opens, because both redact to "TCGA slide ..." and display names cannot tell them apart.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] PATH_LIKE `~/` alternative was silently disabled**
- **Found during:** Task 2 (`test_path_like_anchored_positive_cases[~/x]` and the parity test failed)
- **Issue:** In the VERBOSE pattern, the UNC alternative's trailing comment ended with a backslash; the regex parser reads backslash plus newline as an escape pair, so the comment swallowed the next line and the `~/` alternative never compiled into the pattern.
- **Fix:** Reworded the comment so it does not end in a backslash and added a note; the D-56 alternatives, names and order are unchanged.
- **Files modified:** `src/ai/wsi_ai/privacy.py`
- **Verification:** `test_privacy.py` 38 passed; ruff clean on touched files.
- **Committed in:** `a7b6513`

---

**Total deviations:** 1 auto-fixed (1 bug)
**Impact on plan:** Needed for correctness of the leak scanner (home-directory paths would have gone undetected); no scope change.

## Issues Encountered

- First draft of the route test chose the "valid" slide by display-name prefix; both fixtures redact to "TCGA slide ...", so the tissue-mask POST hit the corrupt slide and the mask routes were only exercised with an unknown id. Caught by printing the request matrix, fixed by selecting the slide that opens, and now the test asserts the mask POST returns 200.

## Observed counts

- Baseline (AGENTS.md): src/ai 577 passed + 1 skipped; src/backend 153; experiments 237 + 1 skipped.
- After this plan: **src/ai 633 passed, 1 skipped** (+56: privacy 38, display name 5, errors 5, torch-free 8); **src/backend 157 passed** (+4: 2 tracer, 2 route tests); **experiments 238 passed, 0 skipped** (`test_gpu_lease_live_json_public` now runs instead of skipping).
- Tracer tests (verified by the orchestrator): `test_slide_display_name.py` 5 passed; `test_tcga_redaction.py` + `test_registry.py` + `test_api_slides.py` 15 passed.
- GET paths found through OpenAPI: **16** (guard asserts at least 14, including `/api/slides/{slide_id}` and `/api/health`).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- The STATE operator rule "do not run the backend or UI against `data/raw` while the Phase 4 spike slides are present" can be lifted: display names are redacted in registry and API (D-49), and every GET route is scan-tested (D-50).
- Phases 10, 13 and 15 can import `wsi_ai.privacy.scan_public_payload` and `wsi_ai.datasets.tcga_nsclc.TCGA_ACKNOWLEDGEMENT/GDC_CITATION`; 06-05 adds the R-43 committed-JSON profile additively to `privacy.py`; 06-07 extends `tcga_nsclc.py`.
- DATA-06 remains Partial after Phase 6 by design (Phase 10 "About data" and Phase 15 PDF render complete it).

## Known Stubs

None.

## Threat Flags

None - no new network endpoints, auth paths or schema changes at trust boundaries; the change reduces disclosure (T-06-01, T-06-02, T-06-03 mitigated and tested; T-06-04 and T-06-SC accepted as planned).

## Self-Check: PASSED

- Files: all 9 created files and 3 modified files verified present.
- Commits: `1a22c0e`, `a7b6513`, `fd5718e` present in history.
- Acceptance criteria re-run: `def public_display_name` once; `public_display_name(rel, slide_id)` once in the registry; privacy.py imports only `__future__`, `re`, `collections.abc`, `dataclasses`; `test_privacy.py` collects 38 tests, all pass; `datasets/__init__.py` has 0 `def` and 0 imports; the acknowledgement URL occurs once in `tcga_nsclc.py`; `openapi()` present in `test_tcga_redaction.py`; torch-free test has one case each for privacy, errors, tcga_nsclc plus the combined httpx/openslide case.
- Plan-level verification: ai 633 passed 1 skipped, backend 157 passed, experiments 238 passed.

---
*Phase: 06-tcga-nsclc-cohort-acquisition-qc*
*Completed: 2026-10-12*
