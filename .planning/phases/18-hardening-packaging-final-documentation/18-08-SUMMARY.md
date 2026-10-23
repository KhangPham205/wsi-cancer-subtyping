---
phase: 18-hardening-packaging-final-documentation
plan: 08
subsystem: testing
tags: [path-leak, id-fuzz, openapi-inventory, fastapi, pytest, h-3, h-4, d-14, d-15, r-28, r-40]

requires:
  - phase: 06-tcga-cohort
    provides: "tests/test_tcga_redaction.py helpers (PARAM_PATTERN, UNKNOWN_IDS, get_paths, fill) and the URL_FIELDS set"
  - phase: 10-explainability-screening
    provides: "inference, attention, heatmap and screening GET routes now inside the scanned inventory"
  - phase: 14-service-layer
    provides: "tests.settings_factory.make_test_settings (used through the conftest settings fixture)"
  - phase: 18-hardening-packaging-final-documentation
    provides: "18-06 backend test baseline"
provides:
  - "test_no_path_leaks.py: route-inventory-complete path-leak scan (success pass, error pass, health, scanner self-test)"
  - "test_route_id_validation.py: 135 fuzz cases over every parametrised GET/DELETE route plus test_route_inventory_is_complete and an EXEMPT mechanism"
affects: [18-13 phase gate, secure-phase 18, Phase 14/15 merge from dev]

actuals:
  tokens: 3815
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Route inventory from app.openapi()['paths'], never the app route list (include_router prefix is not flattened)"
    - "Leak failures name route, status and finding kind only, never the matched text"
    - "Inventory rule as a pure function (uncovered_routes) with its own self-test, so the completeness check cannot be vacuous"

key-files:
  created:
    - src/backend/tests/test_no_path_leaks.py
    - src/backend/tests/test_route_id_validation.py
  modified: []

key-decisions:
  - "Task 1 (approved at the tracer checkpoint): conftest app/client/slide_id fixtures are used directly; the conftest settings fixture already delegates to tests.settings_factory.make_test_settings"
  - "Task 1 (approved): response headers get the literal str(tmp_path)/repo_root() check only; scan_public_payload (API profile) runs on JSON, XML and text bodies"
  - "Task 1 (approved): routes needing unseeded inference, job, feature or patch-preview state are covered by their scanned 404 bodies (plan-allowed); their success bodies are not exercised (known limitation, below)"
  - "MIN_GET_PATHS = 23 (measured on this branch: 30 OpenAPI paths, 23 with GET, 7 POST-only, no DELETE operations); a lower bound so the Phase 14/15 merge passes"
  - "Task 2: fuzz cases are built at collection time from app.openapi() over a throwaway tmp tree (create_app has no side effects outside its lifespan); 135 cases = 27 (method, path, param) pairs x 5 values"
  - "Task 2: a fifth bad value (backslash traversal) is added to the four D-15 values because it is the one separator form the router does not decode into a path split, so it reaches the handler; the four D-15 values are verbatim"
  - "Task 2: the other parameters of a case are filled with the real fixture slide_id plus well-formed unknown ids, so a fuzzed later parameter (mask_id, extraction_id, ...) is reached instead of being masked by an early unknown-slide 404"
  - "Task 2: the fuzz uses the conftest client and turns a re-raised unhandled server exception into a failure (a 500) instead of a second TestClient on the same app, which would start a second lifespan"
  - "Task 2: EXEMPT is empty; the one typed parameter (patch_index, integer) is still fuzzed because it answers 422 before the handler and a stale or unreasoned exemption is worse than a redundant case; the check rejects empty reasons and EXEMPT entries naming routes that do not exist"
  - "No route module was changed: no case returned 500"

patterns-established:
  - "Inventory completeness: a (METHOD, path, param) is either parametrised or in EXEMPT with a written reason; the test fails otherwise"
  - "Collection-time OpenAPI enumeration over a throwaway app, run-time checks over the isolated fixtures"

requirements-completed: [DOC-01]

coverage:
  - id: D1
    description: "Every GET route in the OpenAPI document is requested on a success pass and an error pass, and every body and header is scanned for filesystem paths (scan_public_payload API profile plus tmp-path and repo-root literals); /api/health included"
    requirement: "DOC-01"
    verification:
      - kind: unit
        ref: "src/backend/tests/test_no_path_leaks.py#test_get_responses_contain_no_filesystem_paths"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_no_path_leaks.py#test_error_responses_contain_no_filesystem_paths"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_no_path_leaks.py#test_health_is_covered_and_clean"
        status: pass
    human_judgment: false
  - id: D2
    description: "Not-blind guards: minimum GET path count (23), every placeholder fillable, and a planted-path self-test proving the scanner reports without echoing the leak"
    requirement: "DOC-01"
    verification:
      - kind: unit
        ref: "src/backend/tests/test_no_path_leaks.py#test_openapi_enumeration_is_not_blind"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_no_path_leaks.py#test_leak_check_detects_a_planted_path"
        status: pass
    human_judgment: false
  - id: D3
    description: "Every (GET/DELETE, path, parameter) in the OpenAPI inventory rejects the D-15 malformed ids (plus a backslash traversal) with 400/404/405/422, never 500, with no Traceback, tmp path or repo root in the body"
    requirement: "DOC-01"
    verification:
      - kind: unit
        ref: "src/backend/tests/test_route_id_validation.py#test_every_path_parameter_rejects_malformed_ids"
        status: pass
    human_judgment: false
  - id: D4
    description: "Inventory completeness: a parametrised GET/DELETE route that is neither fuzzed nor exempt fails the build; EXEMPT values must be non-empty reasons and name existing routes; the rule has its own detection self-test"
    requirement: "DOC-01"
    verification:
      - kind: unit
        ref: "src/backend/tests/test_route_id_validation.py#test_route_inventory_is_complete"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_route_id_validation.py#test_inventory_check_detects_an_unfuzzed_route"
        status: pass
    human_judgment: false

duration: 40min
completed: 2026-10-23
status: complete
---

# Phase 18 Plan 08: Path-leak scan and ID fuzz Summary

**Two backend test files that scan every OpenAPI GET route (success and error bodies, headers) for filesystem paths, barcodes and UUIDs, and fuzz all 27 GET/DELETE path parameters with five malformed ids (135 cases), with an inventory check that fails when a new parametrised route is neither fuzzed nor exempt.**

## Performance

- **Duration:** about 40 min across the tracer and the continuation (the tracer checkpoint wait is excluded)
- **Completed:** 2026-10-23
- **Tasks:** 2
- **Files modified:** 2 (both new; no route module touched)

## Accomplishments

- H-3 (D-14): `test_no_path_leaks.py` enumerates GET paths from `app.openapi()["paths"]` (23 on this branch, `MIN_GET_PATHS = 23`), requests each with real fixture ids (slide and a real mask id from POST tissue-mask) and again with unknown ids, and scans every body with `wsi_ai.privacy.scan_public_payload` (API profile) plus a literal tmp-path and repo-root check on bodies and headers. On the success pass 11 routes answer 200 and 12 answer 404.
- H-4 (D-15): `test_route_id_validation.py` parametrises 135 cases (27 `(method, path, param)` pairs x 5 values) with ids `"<METHOD> <path> <param> <value-label>"`. Observed statuses: 404 for 130 cases, 422 for the 5 integer `patch_index` cases; no 500 and no leak. `test_route_inventory_is_complete` covers the inventory rule and the EXEMPT hygiene.
- Both detectors are proven live: a planted tmp path is reported without being echoed (Task 1), and the fuzz assertions were exercised against fake clients returning a raised exception, a 500, a Traceback body and a tmp-path body, all of which fail with the case id and kind only.
- DELETE is handled generically: this branch has no DELETE operations, the enumeration and parametrisation take them from OpenAPI when they appear, and nothing fails because none exist today.

## Task Commits

1. **Task 1 (tracer): path-leak scan over every GET route and its error bodies** - `60ac24f` (test)
2. **Task 2: ID fuzz over every parametrised GET/DELETE route and the inventory check** - `1d22a0a` (test)

**Plan metadata:** committed with this SUMMARY (docs: summary of the path-leak scan and ID fuzz plan)

## Files Created/Modified

- `src/backend/tests/test_no_path_leaks.py` - route-inventory path-leak scan (5 tests)
- `src/backend/tests/test_route_id_validation.py` - 135 fuzz cases, `EXEMPT`, `test_route_inventory_is_complete`, inventory self-test (137 tests collected)

## Decisions Made

See `key-decisions` in the frontmatter: the three Task 1 decisions approved by the user at the tracer checkpoint, `MIN_GET_PATHS = 23`, and the Task 2 decisions (collection-time enumeration, fifth backslash value, real slide fill for the other parameters, 500 detection through the conftest client, empty `EXEMPT`).

## Deviations from Plan

None - plan executed exactly as written, with two choices inside the plan's latitude recorded as decisions: a fifth fuzz value (the plan requires at least 4 cases per pair) and filling the non-fuzzed parameters with the real fixture slide instead of an unknown one. No route returned 500, so the route-fix branch of the plan did not run and no extra file was touched.

**Total deviations:** 0 auto-fixed.

## Known limitations

- **12 routes' success bodies are not exercised by the leak scan.** Routes that need seeded inference, job, feature-extraction, model-card or patch-preview state (the `inference/{id}/...` family, `jobs/{id}`, `models/{id}/card`, `slides/{id}/features...`, `patches/.../preview/...` and their siblings) answer 404 on the unseeded fixture, so only their 404 bodies are scanned. The plan allows this; a seeded variant (for example through `scripts/seed_e2e_fixture.py` or `wsi_ai.inference.synthetic_fixture`) would close it and is a candidate for a later plan or `/gsd-secure-phase 18`.
- **Slash-bearing fuzz values never reach a handler.** `..%2F..%2Fetc%2Fpasswd` and `slide_../../x` are decoded or normalised into path splits by the client and router and answer 404 from routing. The oversize, quote and backslash values do reach the handlers. This is router behaviour, and the cases still pin that no 500 or leak results.
- **Dev-branch routes are not in this branch's inventory.** The 14-02/14-03 and Phase 15 routes live on branch `dev` (the user holds that merge), so nothing here exempts or fixtures them. When they land, `test_route_inventory_is_complete`, the not-blind guard and both scans pick them up automatically from OpenAPI; a new path-parameter name outside `UNKNOWN_IDS` is fuzzed through `FALLBACK_ID` but fails the Task 1 not-blind guard until a fill value is added, which is the intended loud signal.

## Issues Encountered

None. The mid-plan checks (statuses 404/422 only, no 500) passed on the first run, so no fix attempt was needed. Ruff F/B (`--ignore B008`) is clean on both files; `grep -c "app.routes"` is 0 in both.

## Verification

- `pytest -q tests/test_route_id_validation.py tests/test_no_path_leaks.py tests/test_tcga_redaction.py`: all passed (137 + 5 + the existing redaction tests).
- Plan `<verification>` (`tests/test_no_path_leaks.py tests/test_route_id_validation.py`) is a subset of the run above and passed.
- The orchestrator owns the full backend suite as the post-wave gate; it was not run here by instruction.

## Threat Flags

None - tests only; no new network endpoint, auth path or schema.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- H-3 and H-4 are green over the complete route inventory of this branch. Wave 3 continues with 18-09 and 18-13.
- When the user merges `dev` (Phase 14-02/14-03 and Phase 15 routes), re-run these two files; a 500 or a leak on a new route will show with the route and kind, and a route fix belongs in its own module under `src/backend/app/api/routes/`.

## Self-Check: PASSED

- FOUND: src/backend/tests/test_no_path_leaks.py
- FOUND: src/backend/tests/test_route_id_validation.py
- FOUND commits: 60ac24f, 1d22a0a (git log)
- Acceptance criteria re-run: pytest chain exit 0, 137 cases collected for the fuzz file (135 cases, at least 5 per pair), EXEMPT non-empty-string assertion inside `test_route_inventory_is_complete`, ruff clean, `app.routes` count 0.

---
*Phase: 18-hardening-packaging-final-documentation*
*Completed: 2026-10-23*
