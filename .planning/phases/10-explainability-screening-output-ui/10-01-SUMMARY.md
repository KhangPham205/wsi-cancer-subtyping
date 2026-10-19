---
phase: 10-explainability-screening-output-ui
plan: 01
subsystem: testing
tags: [backend-closure, seeder, import-guard, privacy-scan, xr-17, xr-18, synthetic-fixture]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "10-04 heatmap library, 10-05 safety-texts library + YAML, 10-09 synthetic inference writer, 10-10 safety-texts route + schema, 10-14 render cache and settings, 10-17 and 10-20 explainability read routes, 10-21 and 10-23 screening/card/About routes"
provides:
  - "scripts/seed_e2e_fixture.py: the single E2E seeder (--root DIR or --data-dir/--processed-dir/--models-dir/--out; main, seed, SEEDED_SLIDES) writing seven synthetic slides and a fixture JSON of ids only"
  - "tests/test_seed_e2e_fixture.py: seeder tests against the API (sample, dense, stale, noinfer, noattn, nocard, badcard)"
  - "test_api_process_does_not_import_torch extended in place: seeds a synthetic inference, GETs every D-11 route (200), asserts transformers absent too"
  - "test_public_payloads_pass_privacy_scan: scan_public_payload over every Phase 10 JSON body and the 404/409/422 error bodies"
affects: [10-02, 10-03, 13-01, 14-02, 14-03, 15-03, phase-15-e2e-seeder]

actuals:
  tokens: 6840
  tasks: 3
  commits: 4

tech-stack:
  added: []
  patterns:
    - "One E2E seeder: ids-only fixture JSON, relative paths resolved from repo_root(), idempotent re-seed (removes only processed/<slide_id> of its own slides)"
    - "Public-payload tests use wsi_ai.privacy.scan_public_payload instead of ad-hoc substring checks"
    - "Import guard seeds its own synthetic inference inside the subprocess, so the fixture writer is also proven torch-free"

key-files:
  created:
    - src/backend/scripts/seed_e2e_fixture.py
    - src/backend/tests/test_seed_e2e_fixture.py
  modified:
    - src/backend/tests/test_analysis_api.py
    - src/backend/tests/test_explainability_api.py

key-decisions:
  - "The dense slide uses its own model id synthetic_fixture_dense: its checkpoint contract (patch extraction signature, output 32) differs from the 128 px slides, and the shared id synthetic_fixture_abmil would be republished with the wrong contract"
  - "dense.tif keeps the D-51 parameters unchanged (base 4096, output 32, stride 23 = 177 x 177 = 31,329 patches); the extraction config accepted both values, and they are recorded in the fixture JSON under notes.dense on every run"
  - "The fixture JSON gains a top-level notes key beyond {slides}; Phase 10 specs read only slides.*, so it is backward compatible (same spirit as the accepted 15 D-05h extension)"
  - "Re-seeding is idempotent: each slide's file is rewritten and processed/<slide_id> removed first; nothing outside the seeder's own slides and the models it republishes is touched"
  - "The import-guard keeps its pre-existing multi-encoder POST assertion (status < 500) unchanged: with a tmp encoder dir (no weights) it returns a 4xx, still < 500, so no REAL_WEIGHTS reappears for the Phase 10 GETs"

patterns-established:
  - "Seeder tests share one module-scoped seeded root (seeding the 4096 px dense slide is the slow part)"

requirements-completed: [XAI-01, XAI-02, XAI-04, XAI-05]

coverage:
  - id: D1
    description: "scripts/seed_e2e_fixture.py seeds sample.tif (256 patches, peak and low patch) through --root DIR or the four explicit flags, resolves relative paths from repo_root() and is idempotent"
    requirement: XAI-01
    verification:
      - kind: unit
        ref: "src/backend/tests/test_seed_e2e_fixture.py#test_seed_root_creates_sample, test_seed_cli_forms_are_exclusive, test_seed_paths_resolve_from_repo_root, test_seed_explicit_dirs_form, test_seed_is_deterministic_and_idempotent"
        status: pass
      - kind: other
        ref: "src/backend/.venv/bin/python src/backend/scripts/seed_e2e_fixture.py --help (exit 0, lists --root)"
        status: pass
    human_judgment: false
  - id: D2
    description: "The seven seeded slides exist with the documented fixture keys and behave as the D-36 state matrix expects: sample screening 200, stale 409 stale_inference, noattn summary 409 heatmap_unavailable (attention_missing), nocard card 404, badcard card 409, dense summary patch_count 31,329 with grid.overlap true, noinfer manifest only"
    requirement: XAI-02
    verification:
      - kind: unit
        ref: "src/backend/tests/test_seed_e2e_fixture.py#test_seed_root_creates_all_slides, test_seeded_rows_match_d36"
        status: pass
    human_judgment: false
  - id: D3
    description: "The FastAPI process stays free of torch, torchvision, timm, safetensors.torch, qdrant_client, weasyprint and transformers while serving every D-11 route (200) on a seeded synthetic inference, with every data directory including encoder weights in tmp"
    requirement: XAI-04
    verification:
      - kind: integration
        ref: "src/backend/tests/test_analysis_api.py#test_api_process_does_not_import_torch"
        status: pass
    human_judgment: false
  - id: D4
    description: "Every Phase 10 JSON body (summary, cells, screening en and vi, card, safety texts en and vi, About with url_fields acknowledgement and gdc_citation) and the 404/409/422 error bodies scan clean with wsi_ai.privacy.scan_public_payload"
    requirement: XAI-05
    verification:
      - kind: unit
        ref: "src/backend/tests/test_explainability_api.py#test_public_payloads_pass_privacy_scan"
        status: pass
    human_judgment: false
  - id: D5
    description: "Full backend and ai suites pass and INFERENCE_PIPELINE_VERSION = has exactly one definition in src/ai/wsi_ai, unchanged by Phase 10"
    verification:
      - kind: other
        ref: "cd src/backend && .venv/bin/python -m pytest -q -rA (315 passed, 0 failed, 0 skipped); cd src/ai && ../backend/.venv/bin/python -m pytest -q (exit 0, 1800 collected = 1799 passed + 1 skipped); grep -rn 'INFERENCE_PIPELINE_VERSION = ' src/ai/wsi_ai | wc -l prints 1"
        status: pass
    human_judgment: false

duration: 32min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 01: Backend Closure (Seeder, Import Guard, Privacy Scan) Summary

**One E2E seeder writing seven synthetic slides (sample, 31,329-patch dense, stale, noinfer, noattn, nocard, badcard) with an ids-only fixture JSON, a torch-free import guard over every D-11 route, and a cross-route privacy scan over all Phase 10 JSON and error bodies**

## Performance

- **Duration:** about 32 min (the start time was not captured at spawn; estimated from the first task commit)
- **Completed:** 2026-10-19T14:01Z (21:01 +07:00)
- **Tasks:** 3 (1 tracer, 2 auto/tdd)
- **Files modified:** 4 (2 created, 2 modified); 612 lines added, 4 removed

## Accomplishments

- `scripts/seed_e2e_fixture.py` (D-51): `--root DIR` (maps to `DIR/raw`, `processed`, `models`, `fixture.json`) or the four explicit flags, mutually exclusive; relative paths resolve from `repo_root()` (R-25). It seeds seven slides through the 10-09 writers and prints one summary line with absolute paths.
- Seeded rows behave as the state matrix expects: sample screening 200; stale 409 `stale_inference` (mtime moved forward one hour after seeding); noattn summary 409 `heatmap_unavailable` with detail `attention_missing`; nocard card 404 `model_card_not_found`; badcard card 409 `model_card_invalid`; dense summary `patch_count` 31,329 with `grid.overlap` true; noinfer has a manifest and no inference.
- `test_api_process_does_not_import_torch` extended in place: tmp encoder dir and `allow_synthetic_models`, seeds one synthetic inference inside the subprocess, GETs attention/summary, heatmap.png, attention/cells, overview.jpg (original and heatmap), patches/0/image, screening?lang=en, models/{id}/card, assistant/safety-texts?lang=vi and about/data (each 200), keeps the earlier GET/POST checks, and asserts seven heavy modules absent (adds `transformers`).
- `test_public_payloads_pass_privacy_scan`: nine JSON bodies, the About body with the two url_fields, six custom error bodies (404 inference_not_found, 409 stale_inference, 409 heatmap_unavailable, 422 invalid_heatmap_params, 404 model_card_not_found, 409 model_card_invalid) and FastAPI's own 422 body, all with zero findings. It replaced the ad-hoc tmp-path substring check on the attention summary in 10-17's tracer test (R-28).

## Task Commits

1. **Task 1 (tracer): seed_e2e_fixture --root seeds sample.tif and the API serves its screening payload** - `05a0216` (feat)
2. **Task 2 RED: failing tests for the seven seeded slides** - `d73f18f` (test)
3. **Task 2 GREEN: dense, stale, noinfer, noattn, nocard and badcard slides** - `0bbeadc` (feat)
4. **Task 3: extended import guard and cross-route privacy scan** - `f5da5c8` (test)

**Plan metadata:** the docs(10-01) commit that follows this file.

### Tracer gate

The tracer gate ran in its AUTONOMOUS form per the user decision of 2026-10-19: after committing Task 1 (`05a0216`) its `<verify>` (`pytest tests/test_seed_e2e_fixture.py -q`) was re-run end to end, passed, and execution continued ("Tracer verified end-to-end - expanding") with no human checkpoint.

## Seeder parameters (D-51)

| Slide | Base | Output / stride | Patches | Model id | Setup |
|---|---|---|---|---|---|
| sample | 2048 | 128 / native | 256 | synthetic_fixture_abmil | peak and low patch |
| dense | 4096 | 32 / 23 | 31,329 (177 x 177, overlap) | synthetic_fixture_dense | the extraction config accepted the D-51 values, no adjustment |
| stale | 2048 | 128 / native | 256 | synthetic_fixture_abmil | result, then mtime +3600 s |
| noinfer | 2048 | 128 / native | 256 (manifest only) | none | inference_id null |
| noattn | 2048 | 128 / native | 256 | synthetic_fixture_abmil | `write_attention=False` |
| nocard | 2048 | 128 / native | 256 | synthetic_fixture_nocard | `card="missing"` |
| badcard | 2048 | 128 / native | 256 | synthetic_fixture_badcard | `card="invalid"` |

Seed 1337 throughout, so inference ids and peak indices are identical across runs (tested).

## Logical 10-01: the backend family

The consumer-visible identity "10-01" (cited by Phases 13-16) is the whole backend family: 10-04, 10-05, 10-09, 10-10, 10-14, 10-17, 10-20, 10-21, 10-23 and this plan. This plan's `depends_on`: 10-20, 10-23, 10-21, 10-17, 10-14, 10-10, 10-09, 10-05, 10-04. Its Task 1 precondition (`pytest tests/test_explainability_api.py tests/test_screening_api.py tests/test_safety_texts_api.py tests/test_about_data_api.py -q`) exited 0 (90 tests) before any edit.

Commit ranges of the family (first and last commits by plan tag): 10-04 `b53f9a4`..`a3626a3`; 10-05 `17e3455`..`ab85e14`; 10-09 `20acc86`..`6edf071`; 10-10 `0b5a02b`..`9588789`; 10-14 `b8e3b9a`..`8d0eded`; 10-17 `73e1197`..`0852497`... `ceb1b3d`; 10-20 `89e849f`..`9401023`; 10-21 `880808d`..`60f2fa1`; 10-23 `f56f794`..`b4d544b`; 10-01 `05a0216`..`f5da5c8`.

## Gates (XR-17, D-19)

- **Code gate 06-01 / 07-03 / 05-02, recorded by 10-04.** The 10-04 SUMMARY records the gate modules and the producing commits, which this plan relies on unchanged: `wsi_ai.privacy.scan_public_payload` and `TCGA_ACKNOWLEDGEMENT` / `GDC_CITATION` from 06-01 (`fd5718e`, `a7b6513`, `1a22c0e`); `load_model_card`, `validate_model_card`, `HELD_OUT_NOT_EVALUATED` from 07-03 (`065e4a5`, `7a76ed9`); `model_confidence`, `format_confidence_percent` from 07-03 (`bf1974d`, `33ab9af`); `tests/fixtures/confidence_format_cases.json` from 07-03 (`644d0a5`); `CHECKPOINT_FORMAT_VERSION = "1.1"` from 05-02 (`571adf1`..`7bc7be8`).
- **Re-confirmed before this plan's first task:** `python -I` imported `wsi_ai.privacy`, `wsi_ai.datasets.tcga_nsclc`, `wsi_ai.models.model_card` and `wsi_ai.inference.results` with `torch` absent from `sys.modules`; the confidence fixture file exists; `CHECKPOINT_FORMAT_VERSION = "1.1"` count is 1.
- No Phase 7 module appears in any file list of this plan. The real gate (07-03 complete) belongs to 10-03 task 7 and is not needed here: this plan runs entirely on the synthetic fixtures.

## Ownership (XR-18)

The backend family owns, within Phase 10:

- **Safety-texts backend:** the library `wsi_ai/generation/safety_texts.py` and `texts/safety_texts.v0.yaml` come from 10-05; the route `GET /api/assistant/safety-texts` and the `SafetyTextsResponse` schema come from 10-10.
- **Heatmap library:** `wsi_ai.visualization` (10-04) and the single attention reader (10-09).
- **Every backend read endpoint:** attention summary, heatmap.png, attention cells, overview.jpg and patch image (10-17, 10-20); screening, model card and About data (10-21, 10-23).
- **Import guard:** `test_api_process_does_not_import_torch`, extended here.
- **Seeder:** `scripts/seed_e2e_fixture.py`, extended here; Phase 15 (15-03) adds `--only` and a `processed_dir` field to the same file.

10-02 owns the i18n core and 10-03 only the D-42 migration, per CONTEXT; this plan creates neither.

## Amendments for later phases

- **13-01:** keep all 12 safety-texts v0 keys with the same dotted names and meaning, and the `allowed_negations` / `allowed_data_terms` semantics (guarded by 13's `test_v0_keys_preserved`); recorded in the 10-05 SUMMARY.
- **14-02:** `routes/assistant.py` and `schemas/assistant.py` already exist (10-10), so 14-02 changes from "create" to "create or extend"; the merged response must keep `lang`, `texts` and `unverified_keys`; recorded in the 10-10 SUMMARY.
- **14-03:** extends this same `test_api_process_does_not_import_torch` and must keep the Phase 10 GETs (the list of ten URLs above). Its encoder directory is now tmp, so Phase 14 should add its own assistant/audit/indexes/knowledge directories to the isolated `Settings` rather than reintroduce `REAL_WEIGHTS`.
- **15-03:** extends `seed_e2e_fixture.py` with `--only NAME` and `processed_dir` in the fixture JSON; both are backward compatible with this plan's tests.

## Test counts

- `src/backend`: 315 passed, 0 failed, 0 skipped (collected 315). This plan added 9 tests in `test_seed_e2e_fixture.py` (2 tracer, 7 for the seven slides and CLI behaviour; `test_seed_root_creates_all_slides`, `test_seeded_rows_match_d36`, `test_seed_is_deterministic_and_idempotent`, `test_seed_paths_resolve_from_repo_root`, `test_seed_explicit_dirs_form`, `test_seed_root_creates_sample`, `test_seed_cli_forms_are_exclusive`) and 1 in `test_explainability_api.py`; the import guard is the same test, extended.
- `src/ai`: exit 0, 1800 collected = 1799 passed + 1 skipped (`test_filelock.py:133`, Linux reads /proc). No ai test was added or changed by this plan. The timing-sensitive tests listed in `deferred-items.md` (`test_dual_path.py` budgets, `test_gdc_test_doubles.py` range test) passed in this run on a quiet machine, so no re-run was needed.
- `grep -rn 'INFERENCE_PIPELINE_VERSION = ' src/ai/wsi_ai | wc -l` prints 1 (`results.py:31`, `"1.1.0"`), unchanged by Phase 10.

## Files Created/Modified

- `src/backend/scripts/seed_e2e_fixture.py` - the seeder (`main`, `seed`, `SEEDED_SLIDES`, `resolve_path`)
- `src/backend/tests/test_seed_e2e_fixture.py` - seeder tests against the API
- `src/backend/tests/test_analysis_api.py` - extended torch-free import guard
- `src/backend/tests/test_explainability_api.py` - `test_public_payloads_pass_privacy_scan`; the tracer test's path substring check replaced by the scan

## Decisions Made

See `key-decisions`: own model id for the dense slide, D-51 dense parameters accepted unchanged, `notes` key in the fixture JSON, idempotent re-seed confined to the seeder's own slides, pre-existing multi-encoder POST assertion left as is.

## Deviations from Plan

None - plan executed exactly as written. Three points to record for honesty rather than as deviations:

- **Task 3 tests passed at once.** The extended guard and the privacy scan test exercise code that earlier plans already shipped, so there was no failing state to commit; they are committed as one `test(10-01)` commit. Task 2 did show a RED state (`SEEDED_SLIDES` had one entry), committed before the implementation. I did not break a route on purpose to prove the new guard assertions bite, so they are known to pass but have not been shown to fail.
- **Ad-hoc checks kept.** In 10-21's tests `assert "/home" not in response.text and "internal_note" not in response.text` and `"Expecting"`/`"checkpoint.json"` checks remain: they assert that one specific injected string is redacted, which is not a general no-path check. Every other 10-21 and 10-23 test already used `scan_public_payload`. 10-17's `"../x" not in response.text` is the same kind of targeted check.
- **Scratch lint on the touched test files.** `ruff` reports I001 (import order) and two B905 (`zip` without `strict=`) in `test_analysis_api.py` and `test_explainability_api.py`; the B905 lines are 10-17 code this plan did not write, and the import blocks were already unsorted. Not changed (scope boundary); the commit hooks accepted all four commits.

## Issues Encountered

None.

## Known Stubs

None.

## User Setup Required

None for this plan. Still-open user action carried over from 10-14: add `WSI_EXPLAIN_CACHE_BYTES=67108864` to `.env.example` (agents are blocked from editing that file by a deny rule). The setting has a working default, so nothing fails until it is done.

## Next Phase Readiness

- The backend family is closed: seeded, torch-free, privacy-clean and recorded. 10-02 and 10-03 (and the Playwright harness of D-52) can call `seed_e2e_fixture.py --root DIR` and read `slides.*` from `DIR/fixture.json`.
- Doc drift noticed, not edited here: `AGENTS.md` still lists 208 backend and 1728 ai tests; the counts are now 315 and 1800 collected. Whichever plan closes Phase 10 docs should refresh them.
- No blockers.

## Self-Check: PASSED

- Created files exist: `src/backend/scripts/seed_e2e_fixture.py`, `src/backend/tests/test_seed_e2e_fixture.py` (FOUND).
- Commits exist: `05a0216`, `d73f18f`, `0bbeadc`, `f5da5c8` (FOUND).
- Acceptance greps: `--help` exits 0 and lists `--root`; `synthetic_fixture_nocard` and `synthetic_fixture_badcard` each count 1 in the seeder; `"transformers"` count 1, `assistant/safety-texts?lang=vi` count 1 and `/api/about/data` count 1 in `test_analysis_api.py`; `INFERENCE_PIPELINE_VERSION = ` count 1.
- Plan-level verification: backend suite 315 passed, ai suite exit 0, pipeline-version grep 1.

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*
