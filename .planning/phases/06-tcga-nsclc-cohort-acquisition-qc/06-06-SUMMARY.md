---
phase: 06-tcga-nsclc-cohort-acquisition-qc
plan: 06
subsystem: data-acquisition
tags: [gdc, httpx, metadata-freeze, institutions, site-id]

requires:
  - phase: 06-01
    provides: "wsi_ai.datasets.errors (GdcError, SelectionError, ERROR_CODES) and wsi_ai.privacy.GDC_UUID"
  - phase: 06-04
    provides: "gdc_fixtures.make_cohort / SyntheticGdc and fake_gdc_server.FakeGdc (live synthetic GDC over HTTP)"
provides:
  - "wsi_ai.datasets.gdc: GdcClient (status, query, manifest, stream_range), filters and field lists, fetch_metadata_snapshot, cross_check_manifest, parse_release, check_release, ContentRange, parse_content_range, md5_file, ManifestRow, parse_manifest_tsv, manifest_tsv_bytes"
  - "wsi_ai.datasets.institutions: canonical_key, site_slug, INSTITUTION_ALIASES, KEEP_DISTINCT, Institution, resolve_institutions"
  - "httpx declared as a wsi-ai runtime dependency (D-03)"
affects: [06-02, 06-08, 06-11, 06-13, 06-14, 06-16]

actuals:
  tokens: 14800
  tasks: 3
  commits: 5

tech-stack:
  added: ["httpx>=0.27,<1 (declared only; 0.28.1 already installed in src/backend/.venv)"]
  patterns:
    - "Injected transport/sleep/backoff in the HTTP client so retry behaviour is observable and instant in tests"
    - "Library error messages carry counts and codes only (D-57)"
    - "Alias/KEEP_DISTINCT parameters on resolve_institutions so guards are testable without touching module constants"

key-files:
  created:
    - src/ai/wsi_ai/datasets/gdc.py
    - src/ai/wsi_ai/datasets/institutions.py
    - src/ai/tests/test_datasets_gdc.py
    - src/ai/tests/test_datasets_institutions.py
  modified:
    - src/ai/pyproject.toml

key-decisions:
  - "GdcClient refuses a non-https base URL unless its host is 127.0.0.1, localhost or ::1; the URL is never echoed in the ValueError (T-06-09)"
  - "stream_range yields the response whatever its status; 416/adopt/resume decisions and body-drop retries belong to the downloader (06-02)"
  - "Institution representative = exact alias-target string when present in the group, else lexicographically smallest raw name (RESEARCH C9); the OICR (Ottawa) campus is NOT merged by the acronym rule so 39/28 counts hold; the merge decision stays with the user at 06-16"
  - "canonical_key keeps accents (only site_slug ASCII-folds), so names differing only by accent surface as E_SITE_SLUG_COLLISION rather than merging silently"

requirements-completed: [DATA-01]

coverage:
  - id: D1
    description: "GdcClient fetches a cross-checked, sorted metadata snapshot over HTTP from the synthetic GDC (paginated hits, /manifest md5/size cross-check, empty cohort)"
    requirement: DATA-01
    verification:
      - kind: integration
        ref: "src/ai/tests/test_datasets_gdc.py#test_fetch_metadata_snapshot_against_fake_server"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_datasets_gdc.py#test_query_paginates_until_total"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_gdc.py#test_cross_check_manifest_inconsistent"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_datasets_gdc.py#test_query_empty_total_zero"
        status: pass
    human_judgment: false
  - id: D2
    description: "Client contract: exact filters, never HEAD, no redirects, identity encoding and user agent, retries with backoff [5, 10, 20], https-or-loopback URL guard, lowercase-UUID stream_range"
    requirement: DATA-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_gdc.py#test_client_headers_user_agent_identity_encoding_never_head"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_gdc.py#test_metadata_retries_then_unavailable"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_gdc.py#test_gdc_url_scheme_guard"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_gdc.py#test_stream_range_sends_range_and_rejects_unsafe_id"
        status: pass
    human_judgment: false
  - id: D3
    description: "Release guard, Content-Range parser, md5_file and the normalised manifest TSV writer/parser"
    requirement: DATA-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_gdc.py#test_parse_release"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_gdc.py#test_check_release_mismatch_and_accept"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_gdc.py#test_parse_content_range_with_and_without_bytes_prefix"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_gdc.py#test_md5_file_matches_hashlib"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_gdc.py#test_manifest_tsv_sorted_and_trailing_newline_normalised"
        status: pass
    human_judgment: false
  - id: D4
    description: "Institution canonical keys, aliases, KEEP_DISTINCT guard and collision-free site slugs that satisfy SITE_ID_PATTERN"
    requirement: DATA-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_institutions.py#test_aliases_merge_oicr_fox_chase_st_joseph"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_institutions.py#test_site_representative_and_slug_truncation"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_institutions.py#test_slug_collision_raises"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_institutions.py#test_canonical_key_nfkc_casefold_saint_ampersand"
        status: pass
    human_judgment: false
  - id: D5
    description: "Names the real DR46 institution strings map correctly (alias strings, Ottawa campus decision) - needs the frozen metadata and a user decision"
    verification: []
    human_judgment: true
    rationale: "INSTITUTION_ALIASES are reconciled against the frozen strings and the OICR/Ottawa merge is the user's call at 06-16; nothing here touches the real GDC"

duration: 11min
completed: 2026-10-12
status: complete
---

# Phase 6 Plan 06: GDC Client, Metadata Snapshot and Institution Normaliser Summary

**Torch-free `GdcClient` (httpx; never HEAD, no redirects, identity encoding, https-or-loopback URLs, backoff retries) that fetches a paginated, md5/size-cross-checked, sorted open-access metadata snapshot, plus `institutions.py` turning GDC tissue-source-site names into collision-free `site_id` slugs.**

## Performance

- **Duration:** 11 min (plan clock 14:13:15Z to 14:24Z; Task 1 was executed by the previous executor before this resume)
- **Started:** 2026-10-12T14:13:15Z
- **Completed:** 2026-10-12T14:24:00Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 5 (4 created, 1 modified)

## Accomplishments

- **Tracer (Task 1):** `fetch_metadata_snapshot(client, projects)` against a live `FakeGdc` returns status, projects, files, cases, annotations and manifest rows, each list sorted and every file's md5/size cross-checked against `/manifest` (E_METADATA_INCONSISTENT with counts only). Pagination is accepted only when hits equal `pagination.total` with unique ids (E_GDC_PAGINATION); total 0 costs one request.
- **Contract details (Task 2):** `parse_release`/`check_release` (E_RELEASE_MISMATCH with a `--accept-release` hint), `ContentRange`/`parse_content_range` (GDC's unit-less form and `*` totals), `md5_file` (8 MiB chunks), `manifest_tsv_bytes` (sorted, one trailing newline) and `GdcClient.stream_range` (Range only when needed, lowercase GDC UUID enforced before any request). Retries on transport errors, 429 and 5xx use the injected backoff (5, 10, 20) then E_GDC_UNAVAILABLE; other non-2xx, including an unfollowed 3xx, fail at once.
- **Institutions (Task 3):** `canonical_key`, `site_slug` (<= 48 chars, no trailing `_`), `resolve_institutions` with aliases (OICR, Fox Chase, St Joseph's), the Mayo Rochester / Washington University - Mayo Clinic guard and E_SITE_SLUG_COLLISION. Every slug also satisfies `labels.SITE_ID_PATTERN`.
- **D-03:** httpx declared in wsi-ai (nothing installed).

### pyproject diff (D-03, for the user)

```diff
--- a/src/ai/pyproject.toml
+++ b/src/ai/pyproject.toml
@@ -17,6 +17,7 @@ dependencies = [
     "h5py>=3.10",
     "PyYAML>=6.0",
     "scipy>=1.11",
+    "httpx>=0.27,<1",
 ]
```

`grep -c httpx src/ai/pyproject.toml` prints 1. httpx 0.28.1 was already installed in `src/backend/.venv` (backend `[dev]`, Phase 4 spike); no package was installed or substituted.

## Task Commits

1. **Task 1 (tracer): metadata snapshot over HTTP** - `b78a3d3` (feat)
2. **Task 2: client contract details** - `d242e3f` (test, RED), `a677751` (feat, GREEN)
3. **Task 3: institution normalisation and site slugs** - `0473341` (test, RED), `7bf03e8` (feat, GREEN)

**Plan metadata:** committed separately (docs: complete plan).

## Files Created/Modified

- `src/ai/wsi_ai/datasets/gdc.py` - GDC client, filters/fields, snapshot, release guard, Content-Range, md5, manifest TSV
- `src/ai/wsi_ai/datasets/institutions.py` - canonical keys, aliases, slugs, `resolve_institutions`
- `src/ai/tests/test_datasets_gdc.py` - 37 collected tests (live FakeGdc and MockTransport)
- `src/ai/tests/test_datasets_institutions.py` - 9 tests
- `src/ai/pyproject.toml` - `"httpx>=0.27,<1",`

## Decisions Made

- Base URL guard (T-06-09): https, or http on a loopback host; the offending URL is never put in the message.
- `stream_range` hands back the raw response and leaves status handling (206/200/416) and mid-stream retries to the downloader.
- Representative rule per RESEARCH C9 (exact alias-target string, else smallest raw string); the OICR/Ottawa campus keeps its own key.
- `canonical_key` keeps accents; only `site_slug` folds them, so accent-only differences fail loudly as a slug collision.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing critical] Deterministic tie-break for annotation sorting**
- **Found during:** Task 1 (done by the previous executor)
- **Issue:** The plan sorts annotations by case_submitter_id, entity_submitter_id, category only; annotations equal on all three would order by GDC response order, breaking byte-equal freezes (RESEARCH Pitfall 3: GDC order is unspecified).
- **Fix:** `_annotation_sort_key` appends `classification` and the hit's own id as tie-breakers; the primary order is exactly the plan's.
- **Files modified:** src/ai/wsi_ai/datasets/gdc.py
- **Committed in:** b78a3d3

**2. [Rule 2 - Missing critical] Empty-name and empty-slug guards**
- **Found during:** Task 3
- **Issue:** The plan does not say what happens for a blank institution name or a name with no ASCII letters/digits; an empty slug would violate `SITE_ID_PATTERN` and could collide silently.
- **Fix:** `resolve_institutions` raises `ValueError` for a blank name; `site_slug` raises `ValueError` for an empty slug.
- **Files modified:** src/ai/wsi_ai/datasets/institutions.py
- **Committed in:** 7bf03e8

**3. [Rule 2 - Missing critical] Extra tests beyond the plan's list**
- **Found during:** Tasks 2-3
- **Issue:** Redirect refusal, 429/transport retry, 4xx no-retry, `stream_range` against the live fake and a source-level never-HEAD pin were not named in the plan but back the stated mitigations (T-06-09/T-06-11).
- **Files modified:** src/ai/tests/test_datasets_gdc.py
- **Committed in:** d242e3f

---

**Total deviations:** 3 auto-fixed (all Rule 2, no scope change)
**Impact on plan:** Additive hardening only; every must_have truth holds as written.

## Issues Encountered

None. RED runs failed for the intended reasons (missing attributes, unguarded URL) before the GREEN commits.

## TDD Gate Compliance

Tasks 2 and 3 each have a `test(06-06)` commit (d242e3f, 0473341) followed by a `feat(06-06)` commit (a677751, 7bf03e8). Task 1 is the tracer (`type="tracer"`, single feat commit by plan design).

## Verification Results

- Acceptance criteria re-run at the end: `grep -c httpx src/ai/pyproject.toml` = 1; one `class GdcClient`; test_datasets_torch_free collects `wsi_ai.datasets.gdc` (httpx allowed there) and `wsi_ai.datasets.institutions` (stdlib-only case), both pass; `grep -c '"HEAD"' gdc.py` = 0; one `follow_redirects=False`; `SITE_ID_MAX_LEN = 48` present; test_datasets_gdc.py collects 37 tests (>= 17).
- Plan verification: `tests/test_datasets_gdc.py tests/test_datasets_institutions.py tests/test_datasets_torch_free.py` all pass (46 + 20 in the per-task runs); full suite `cd src/ai && ../backend/.venv/bin/python -m pytest` = **771 passed, 1 skipped** (was 722 passed / 1 skipped before this plan).
- `ruff check` on the four touched Python files: clean.

## Known Stubs

None.

## Threat Flags

None. The only new network surface is the GDC client already modelled as T-06-09/T-06-10/T-06-11; all three `mitigate` dispositions are implemented and tested (URL guard + `follow_redirects=False`, pagination and manifest cross-checks, UUID validation in `stream_range`). T-06-SC (httpx promoted to a runtime dependency) is accepted as planned.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 06-13 (`build_selection.py freeze`) can write `fetch_metadata_snapshot` output and `manifest_tsv_bytes`; 06-02/06-14 can reuse `stream_range`, `parse_content_range` and `md5_file`; 06-08 can call `resolve_institutions`.
- Open for 06-16: reconcile `INSTITUTION_ALIASES` against the frozen strings and decide the OICR/Ottawa merge (user decision). Nothing here was run against the live GDC.

## Self-Check: PASSED

All four created files exist; commits b78a3d3, d242e3f, a677751, 0473341 and 7bf03e8 are present in history.

---
*Phase: 06-tcga-nsclc-cohort-acquisition-qc*
*Completed: 2026-10-12*
