---
phase: 06-tcga-nsclc-cohort-acquisition-qc
plan: 04
subsystem: testing
tags: [test-doubles, synthetic, gdc, fake-server, range, fixtures, httpx, stdlib]

requires:
  - phase: 04-feasibility-spikes-repo-hygiene
    provides: "experiments/tests/conftest.py (Phase 4 path-insertion loop), spike_gdc_download.py client side (parse_content_range, download_role) that the fake /data server must satisfy"
provides:
  - "gdc_fixtures.py: CohortSpec, SiteSpec, PRESET_SMALL, PRESET_DR46_LIKE, SYNTHETIC_RELEASE, synthetic_status, make_cohort, SyntheticGdc (with_file_bytes), header_record, header_outcome, manifest_order, manifest_tsv_bytes, HEADER_KEYS"
  - "fake_gdc_server.py: FakeGdc (GET /status, POST /projects|/files|/cases|/annotations paginated, POST /manifest, GET+HEAD /data/{id} with Range, per-file fault queue, unavailable, short_pagination) and streaming_response for httpx.MockTransport"
  - "experiments/tests/conftest.py puts src/ai/tests on sys.path from __file__ (one shared copy, no duplicate)"
  - "64 named traps with their exact expected D-10 outcome, for 06-06..06-19 to cite"
affects: [06-02, 06-03, 06-05, 06-06, 06-07, 06-08, 06-09, 06-10, 06-11, 06-12, 06-13, 06-14, 06-15, 06-17, 06-19, datasets-gdc, datasets-selection, header-probe, downloader, qc]

actuals:
  tokens: 20200
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "One synthetic GDC generator (stdlib only, uuid5 ids, TCGA-Z* barcodes, always flagged synthetic) imported by both suites"
    - "In-thread stdlib ThreadingHTTPServer on 127.0.0.1 ephemeral port in the FakeOllama shape, plus a streaming httpx.MockTransport helper"
    - "Per-file fault queue consumed one entry per /data request, then normal behaviour resumes"
    - "expected dict is derived from the builder (by_trap from by_file) so a trap outcome has a single source of truth"

key-files:
  created:
    - src/ai/tests/gdc_fixtures.py
    - src/ai/tests/fake_gdc_server.py
    - src/ai/tests/test_gdc_test_doubles.py
    - experiments/tests/test_shared_test_doubles_import.py
  modified:
    - experiments/tests/conftest.py

key-decisions:
  - "Every traps[name] value is a gdc_file_id (for institution traps the LUAD partner's file; the LUSC partner is <name>_partner) and expected['by_trap'][name] is that file's outcome after the metadata stage"
  - "Patient-level failures take precedence over X_EXTRA_SLIDE on the patient's other files (D-10 table order); X_SITE_SINGLE_CLASS is applied in _finalize, so by_file and by_trap both show it"
  - "annot_unknown (only with include_unknown_annotation=True) is a run-level failure: its by_file/by_trap value is E_UNKNOWN_ANNOTATION_CATEGORY, not a D-10 file code, and it is excluded from eligible_by_site"
  - "expected['canonical_institution'] maps a raw institution spelling to the GROUP that must merge into one site (equal group = one site_id); it is not a display name"
  - "dx_tie keeps the file with the lexicographically smaller file_name but gives it the LARGER file id, so a 'smallest id' implementation cannot pass by accident"
  - "Trap TSS codes are allocated from the back of the Z* pool and skip any code the spec's own sites use; PRESET_DR46_LIKE has include_traps=False and one code per site (28 sites, 36 codes)"
  - "A Range header that is not bytes=N- / bytes=a-b (e.g. a suffix range) is answered as a plain 200 with Content-MD5, like no Range"

patterns-established:
  - "Fixture-level traps are asserted by name against expected['by_trap']; later plans cite trap names, never recompute outcomes"
  - "Test doubles for streaming use httpx.SyncByteStream (never Response(content=bytes), which raises StreamConsumed in iter_raw)"

requirements-completed: [DATA-01, DATA-03, DATA-04]

coverage:
  - id: D1
    description: "Deterministic synthetic GDC generator (stdlib only, uuid5, TCGA-Z*), marked synthetic, with D-17 header records and an unsorted newline-less manifest"
    requirement: "DATA-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_gdc_test_doubles.py#test_cohort_is_deterministic"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_gdc_test_doubles.py#test_status_marks_synthetic"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_gdc_test_doubles.py#test_headers_cover_every_file_and_use_d17_keys"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_gdc_test_doubles.py#test_manifest_tsv_unsorted_without_trailing_newline"
        status: pass
    human_judgment: false
  - id: D2
    description: "Every real-data trap (swapped TSS, multi-slide sample, DX ties, morphology, sample/preservation, incomplete metadata, six unsafe identities, 17 verified annotation spellings plus Redaction/consent/unknown, alias/Mayo/long institutions, single-class site) with its exact expected outcome"
    requirement: "DATA-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_gdc_test_doubles.py#test_cohort_traps_present"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_gdc_test_doubles.py#test_expected_outcomes_are_complete"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_gdc_test_doubles.py#test_institution_traps_present"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_gdc_test_doubles.py#test_dr46_like_preset_shape"
        status: pass
    human_judgment: false
  - id: D3
    description: "FakeGdc serves paginated metadata, /manifest, /data Range semantics (206 without 'bytes ' prefix, Content-MD5, 416, HEAD 400, 404) and every fault, over real HTTP"
    requirement: "DATA-04"
    verification:
      - kind: integration
        ref: "src/ai/tests/test_gdc_test_doubles.py#test_fake_server_range_206_without_bytes_prefix_and_content_md5"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_gdc_test_doubles.py#test_fake_server_faults"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_gdc_test_doubles.py#test_fake_server_416_past_end_and_head_400"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_gdc_test_doubles.py#test_manifest_endpoint_returns_requested_ids_unsorted"
        status: pass
    human_judgment: false
  - id: D4
    description: "streaming_response MockTransport helper (iter_raw streams, fail_after raises httpx.ReadError) and shared import from experiments/tests"
    requirement: "DATA-03"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_gdc_test_doubles.py#test_mock_transport_streaming_helper"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_shared_test_doubles_import.py#test_gdc_fixtures_and_fake_server_importable_from_experiments"
        status: pass
    human_judgment: false

duration: 16min
completed: 2026-10-12
status: complete
---

# Phase 6 Plan 04: Synthetic GDC test doubles Summary

**One stdlib-only synthetic GDC generator with 64 named real-data traps and a stdlib in-thread fake GDC server (paginated metadata, unsorted /manifest, /data Range 206/416 without the `bytes ` prefix, and a per-file fault queue), importable from both the src/ai and experiments suites**

## Performance

- **Duration:** 16 min
- **Started:** 2026-10-12T13:35:56Z
- **Completed:** 2026-10-12T13:52:00Z
- **Tasks:** 3 (Task 1 tracer by the previous executor, Tasks 2 and 3 here)
- **Files modified:** 5 (4 created, 1 modified)

## Accomplishments

- `gdc_fixtures.make_cohort(spec)` is deterministic, stdlib-only, and carries the D-08 synthetic marker; with traps enabled it emits 64 named traps in `PRESET_SMALL` (65 with `include_unknown_annotation=True`), each with an exact expected outcome in `expected["by_trap"]` and `expected["by_file"]`.
- `FakeGdc` answers every endpoint later plans need, so 06-02, 06-03 and the downloader/probe/QC plans never edit it: `/status`, four paginated POST endpoints, `/manifest`, `GET`/`HEAD /data/{id}` with Range and ten fault kinds.
- `streaming_response` gives MockTransport tests a body that `iter_raw()` can stream and that drops with `httpx.ReadError` after N bytes.
- `experiments/tests` imports the same doubles through the `__file__`-derived path insertion (no copy, R-25).

## Trap catalogue (for 06-06..06-19 to cite)

`traps[name]` is a gdc_file_id; `expected["by_trap"][name]` is that file's outcome after the metadata stage. `X_SITE_SINGLE_CLASS` is applied by the generator (the frame stage).

| Trap name(s) | Expected outcome |
|---|---|
| `swapped_tss` (LUAD case with a LUSC-site TSS in its barcode), `non_primary_diagnosis` (extra non-primary 8070/3 row), `multi_slide_sample` (sample lists DX1, DX2, DX10), `two_dx_files` (DX1 kept), `dx_tie` (smaller file_name kept, larger file id) | eligible |
| `dx10_file`, `two_dx_files_extra`, `dx_tie_extra` | `X_EXTRA_SLIDE` |
| `morph_outside` (LUAD 8070/3), `mixed_morph` (8560/3), `mixed_8045` (8045/3), `not_reported` | `X_MORPH` |
| `mimic` (8490/3), `mimic_8310` (8310/3) | `X_METASTASIS_MIMIC` |
| `recurrent` (Recurrent Tumor, code 02) | `X_SAMPLE_TYPE` |
| `not_dx` (preservation OCT), `not_dx_slide_name` (slide TS1) | `X_NOT_DX` |
| `filename_inconsistent`, `two_primary`, `missing_tss_name` | `X_META_INCOMPLETE` |
| `unsafe_dotdot_name` (`../x.svs`), `unsafe_slash_name` (`a/b.svs`), `unsafe_backslash_name` (`a\b.svs`), `unsafe_double_dot_name` (`x..svs`), `unsafe_leading_dot_name` (`.x.svs`), `unsafe_file_id` (`../../etc`) | `X_UNSAFE_NAME` |
| `annot_keep` (Prior malignancy), `annot_acceptable` (long "History of acceptable ..."), `annot_item_is_noncanonical`, `annot_bcr_notification`, `annot_qualification_metrics_changed`, `annot_general`, `annot_molecular_analysis_outside_specification` | eligible (keep) |
| `annot_neoadjuvant`, `annot_unacceptable` (long "History of unacceptable ..."), `annot_synchronous_malignancy`, `annot_redaction` (Genotype mismatch, Redaction), `annot_sample_compromised`, `annot_item_may_not_meet_study_protocol`, `annot_item_does_not_meet_study_protocol`, `annot_case_submitted_is_found_to_be_a_recurrence_after_submission`, `annot_tumor_tissue_origin_incorrect` (Redaction), `annot_duplicate_case` (Redaction), `annot_redaction_keep_category` (keep-category with Redaction classification), `annot_mixed` (keep + exclude), `annot_consent` (excluded by rule) | `X_ANNOT` |
| `annot_unknown` (only with `include_unknown_annotation=True`, "Synthetic novel category") | `E_UNKNOWN_ANNOTATION_CATEGORY` (run-level failure; `expected["unknown_categories"]` lists the string) |
| `mirax` (J2K, AppMag 20 at mpp 0.2325), `header_20x` | metadata eligible; `expected["header_outcome"]` = `ok` |
| `no_mpp` / `mpp_range` (0.35) / `header_error` (E_RANGE_UNSUPPORTED) | metadata eligible; header outcome `X_QC_NO_MPP` / `X_QC_MPP_RANGE` / `X_QC_HEADER` |
| `single_class_site` (LUSC-only institution) | `X_SITE_SINGLE_CLASS` |
| `alias_fox_chase`, `alias_oicr`, `alias_st_josephs` (+ `_partner` for the other class), `mayo_rochester`, `mayo_washington` (+ `_partner`), `long_institution` (+ `_partner`, name > 48 chars) | eligible; `expected["trap_institution"]` lists the raw spellings and `expected["canonical_institution"]` the merge group (Mayo pair stays distinct) |

Other `expected` keys: `eligible_by_site`, `header_outcome`, `trap_patient`, `annotation_categories` (keep / exclude / exclude_by_rule), `class_of_file`, `patient_of_file`, `site_of_file`.

## Task Commits

1. **Task 1 (tracer): Synthetic GDC over real HTTP** - `a5d41d9` (feat)
2. **Task 2: Every real-data trap** - `c7518ff` (test, RED) then `bd6d4be` (feat, GREEN)
3. **Task 3: /data Range semantics, faults, streaming helper** - `7dba1ec` (test, RED) then `ccbfad2` (feat, GREEN)

**Plan metadata:** recorded by the docs(06-04) commit that follows this summary.

## Files Created/Modified

- `src/ai/tests/gdc_fixtures.py` - synthetic GDC generator: specs, presets, builder, 64 traps, D-17 header records, manifest helpers
- `src/ai/tests/fake_gdc_server.py` - FakeGdc server (metadata, manifest, /data Range, faults) and `streaming_response`
- `src/ai/tests/test_gdc_test_doubles.py` - 21 tests pinning both doubles
- `experiments/tests/conftest.py` - adds `src/ai/tests` to `sys.path` from `__file__`
- `experiments/tests/test_shared_test_doubles_import.py` - proves the shared import and `make_cohort` from the experiments suite

## Decisions Made

See `key-decisions` in the frontmatter. The two with downstream impact: `by_trap` values are metadata-stage outcomes (header outcomes live in `expected["header_outcome"]`), and an unknown annotation category is a run-level error rather than a file reason code.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Determinism test rejected the deliberate non-UUID file id**
- **Found during:** Task 2 (GREEN)
- **Issue:** Task 1's `test_cohort_is_deterministic` applied the lowercase-UUID regex to every file id of `PRESET_SMALL`; the plan's `unsafe_file_id` trap (`../../etc`) is intentionally not a UUID once traps are on.
- **Fix:** The test skips exactly that one id (named constant) and still checks every other id; the RED commit carries the change so it passes both before and after the trap exists.
- **Files modified:** `src/ai/tests/test_gdc_test_doubles.py`
- **Committed in:** `c7518ff`

**2. [Rule 1 - Bug] Streaming test assumed iter_raw(4096) keeps the partial chunk on error**
- **Found during:** Task 3 (GREEN)
- **Issue:** httpx re-chunks `iter_raw(n)` and loses the buffered partial chunk when the stream raises, so `received == 5000` was wrong for `iter_raw(4096)`.
- **Fix:** The helper is unchanged (it delivers exactly `min(fail_after, len(body))` bytes then raises). The test asserts the exact 5000 with un-rechunked `iter_raw()` and `0 < received <= 5000` for the re-chunked read.
- **Files modified:** `src/ai/tests/test_gdc_test_doubles.py`
- **Committed in:** `ccbfad2`

### Additions beyond the plan's trap list (Rule 2, completeness of the trap table)

Extra named traps so later plans can pin rules the plan listed only in prose: `not_dx_slide_name` (a TS slide with FFPE), `mixed_8045`, `mimic_8310`, `annot_redaction_keep_category` (Redaction on an otherwise-keep category), `annot_mixed`, `header_20x`, the other 12 verified annotation spellings as `annot_<slug>` patients, and the `*_partner` keys for institution pairs. Plan-listed trap names are unchanged.

---

**Total deviations:** 2 auto-fixed (2 Rule 1, both in test expectations), plus the additive traps above.
**Impact on plan:** No scope creep: the two fixes corrected test assumptions only; the additive traps stay inside the generator.

## Issues Encountered

None beyond the two test-expectation fixes above.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 06-05..06-19 can import `gdc_fixtures` and `fake_gdc_server` unchanged from both suites; the trap table above is the citation list.
- The fake server binds 127.0.0.1 on an ephemeral port only and is started and stopped per test (T-06-05); fixtures contain only synthetic `TCGA-Z*` barcodes and uuid5 ids (T-06-06), and the status payload marks itself `synthetic: true`, release "Data Release 0.0 - SYNTHETIC" (D-08).
- Observed test counts at plan end: `src/ai/tests/test_gdc_test_doubles.py` 21 passed (about 7 s); `src/ai` 654 passed, 1 skipped; `src/backend` 157 passed; `experiments` 239 passed.
- Known stubs: none. No new security surface beyond the plan's threat model.

## Self-Check: PASSED

- Files exist: `src/ai/tests/gdc_fixtures.py`, `src/ai/tests/fake_gdc_server.py`, `src/ai/tests/test_gdc_test_doubles.py`, `experiments/tests/conftest.py`, `experiments/tests/test_shared_test_doubles_import.py` (all FOUND).
- Commits exist: `a5d41d9`, `c7518ff`, `bd6d4be`, `7dba1ec`, `ccbfad2` (all FOUND in `git log`).
- Acceptance criteria re-run: gdc_fixtures imports stdlib only; conftest has the `"src" / "ai" / "tests"` line; unacceptable-history string count 1, `"Redaction"` count 4; `streaming_response` defined once; fake_gdc_server imports stdlib plus local `gdc_fixtures`; 21 tests collected, all pass in about 7 s.
- Plan-level verification: `test_gdc_test_doubles.py` passes; `experiments` suite 239 passed.
- TDD gates: RED (`test(06-04)`) precedes GREEN (`feat(06-04)`) for Tasks 2 and 3.

---
*Phase: 06-tcga-nsclc-cohort-acquisition-qc*
*Completed: 2026-10-12*
