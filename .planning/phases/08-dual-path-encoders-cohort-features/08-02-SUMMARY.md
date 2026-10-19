---
phase: 08-dual-path-encoders-cohort-features
plan: 02
subsystem: ai-encoders
tags: [real-data, cmu1, sc2, app-run, architecture, main-checkout, gpu, multi-encoder]

requires:
  - phase: 08-dual-path-encoders-cohort-features
    provides: "08-01 licence acceptance, real dual-encoder weights, precision decision (fp16); 08-08 multi-encoder worker job; 08-09 encoder_ids API, composite job key; 08-10 frontend panel"
provides:
  - "SC2 evidenced: the real worker test passes without a skip (one job, three caches, 4524 rows read once)"
  - "Real app run on CMU-1 through the API: one composite job for the two missing encoders, ResNet-50 cache reused untouched"
  - "Real ConvNeXtV2-T and Swin-T caches for CMU-1 under the git-ignored processed dir (final: fp16, shared extraction identity)"
  - "docs/phase8-report.md skeleton (honesty legend, placeholder sections for 08-03/08-17) with the SC2 and app-run sections"
  - "docs/ARCHITECTURE.md Phase 8 data flow, encoder registry and licences, API additions, on-disk artefacts"
affects: [08-03, 08-17, phase-09-V1-V3-V5]

actuals:
  tokens: 17000
  tasks: 3
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Real-data evidence is committed as role labels and measured numbers only; a grep gate on the id pattern guards every report edit"
    - "Composite feature request: the job covers only the missing parts; cache hits are visible on the submit response, not in the job result"

key-files:
  created:
    - docs/phase8-report.md
  modified:
    - src/ai/tests/test_worker.py
    - docs/ARCHITECTURE.md

key-decisions:
  - "Cache-hit evidence for the composite request is taken from the submit response and the untouched ResNet-50 cache (same id, original created_at); the job result lists only the two computed encoders, so its cache_hits is [false, false]"
  - "SC2 test prints numbers only (multi_encoder_pass without the pass id, per-encoder encode_seconds) so the report can copy them without an id"

requirements-completed: [ENC-02, ENC-03]

coverage:
  - id: D1
    description: "SC2 on real data: one feature_extraction job over CMU-1 writes three caches from one patch read (rows_loaded 4524, shared_read true), resnet id equals the pinned id, all caches share the extraction id"
    requirement: "ENC-02"
    verification:
      - kind: integration
        ref: "src/ai/tests/test_worker.py#test_real_worker_multi_encoder_extraction_end_to_end"
        status: pass
    human_judgment: false
  - id: D2
    description: "Through the running backend, POST features/extract with encoder_ids returns 202 and one job; the ResNet-50 cache is reused untouched, the job writes ConvNeXtV2-T and Swin-T caches, and GET features lists three caches with one extraction identity"
    requirement: "ENC-03"
    verification:
      - kind: e2e
        ref: "scripted real app run (uvicorn + worker + CUDA) on CMU-1; numbers in docs/phase8-report.md section '08-02 CMU-1 app run (REAL-VERIFIED)'"
        status: pass
    human_judgment: false
  - id: D3
    description: "docs/phase8-report.md has the CMU-1 sections with role label cmu1 and no internal id, name or path"
    requirement: "ENC-02"
    verification:
      - kind: other
        ref: "grep -cE '(slide|ext|feat|inf|job|pat)_[0-9a-f]{16}' docs/phase8-report.md -> 0; grep -c 'TCGA-' -> 0"
        status: pass
    human_judgment: false
  - id: D4
    description: "docs/ARCHITECTURE.md describes the read-once multi-encoder flow, registry with licences, API additions, predict guard and the Phase 8 on-disk artefacts"
    verification:
      - kind: other
        ref: "grep for extract_features_multi, LICENSE_ACCEPTED.json, cohort_features_v1.json, encoder_ids in docs/ARCHITECTURE.md"
        status: pass
    human_judgment: true
    rationale: "Documentation accuracy was checked against the code by the executor; greps only prove the key strings exist and a human read is needed for completeness"

duration: 25min
completed: 2026-10-17
status: complete
---

# Phase 8 Plan 02: SC2 on real data, CMU-1 app run and ARCHITECTURE Summary

**Real CMU-1 evidence that one worker job reads 4524 patches once and writes three encoder caches (36.6 s pass), that the running app serves a composite request by reusing the ResNet-50 cache and computing ConvNeXtV2-T and Swin-T in one 29.4 s job, plus the Phase 8 architecture write-up.**

## Performance

- **Duration:** about 25 min
- **Completed:** 2026-10-17
- **Tasks:** 3 (Task 1 tracer, Tasks 2 and 3 auto)
- **Files modified:** 3 (1 created, 2 modified); 3 task commits

## Accomplishments

- **SC2 (tracer, REAL-VERIFIED):** `test_real_worker_multi_encoder_extraction_end_to_end` passed on CUDA with no skip (`1 passed`, run three times). One job, 4524 rows loaded once, three caches, ResNet-50 id equal to the pinned CMU-1 id, shared extraction id. Pass wall time 36.632 s, 123.5 patches/s, encode seconds 8.246 / 15.519 / 11.853 (ResNet-50 / ConvNeXtV2-T / Swin-T, fp16 autocast), shared preprocess 0.659 s.
- **Real app run (REAL-VERIFIED):** backend started with the worker, `GET /api/encoders` 200 with all three encoders available and ConvNeXtV2-T showing `license_requires_acceptance` true and `license_accepted` true. `POST features/extract` with the three encoder ids returned 202 and one queued job; the job completed (no error); `GET features` then listed three caches, one extraction identity, 4524 patches each. Job pass 29.41 s, 153.83 patches/s, encode seconds 16.43 (ConvNeXtV2-T) and 11.855 (Swin-T), wait for data 0.141 s, peak GPU 729.1 MiB. The ResNet-50 cache was untouched (same feature id, original creation date).
- **Cleanup verified:** backend stopped, port 8000 refuses connections, GPU lease `held: false`, `git status --porcelain data/` empty.
- **`docs/phase8-report.md`:** created with the honesty legend, placeholder headings for 08-03 and 08-17 (Benchmarks, Cohort parameters, Cohort extraction run, Failures during the run and their resolution, Precision decision, Storage) and two evidence sections. The id grep gate prints 0 and `TCGA-` count is 0.
- **`docs/ARCHITECTURE.md`:** AI-package table rows for `timm_backbones.py`, `multi_encoder_benchmark.py`, `runtime/memory.py` (and updated encoder/extractor/feature-store rows); new data-flow section "Phase 8 read-once multi-encoder extraction" and "Phase 8: dual-path encoders" (three-encoder registry with licences, 224-px bicubic antialiased GPU resize, no crop, about 0.571 µm/px, ResNet-50 stays at 256); API rows for `encoder_ids`, `feature_ids`/`encoder_ids`/`caches`, licence fields, `ModelInfo.encoder_ids` and the predict 422 `incompatible_model` guard; on-disk artefacts `LICENSE_ACCEPTED.json`, `cohort_features_v1.json`, the cohort extraction run files and the benchmark artefacts; the main-process-only `process_peak_rss_bytes` note.

## Task Commits

1. **Task 1: SC2 real multi-encoder worker run and report skeleton** - `09182c9` (test)
2. **Task 2: CMU-1 app run through the real API** - `1020db4` (docs)
3. **Task 3: ARCHITECTURE multi-encoder data flow, API and artefacts** - `116a53b` (docs)

**Plan metadata:** the final docs commit (SUMMARY, STATE, ROADMAP, REQUIREMENTS).

**Tracer gate:** Task 1 is `type="tracer"`; the user's standing Phase 8 decision pre-approves the tracer feedback gate when the automated verify passes. The verify (the real test, `1 passed`, no skip, plus the id grep gate) was re-run after the commit and passed, so execution continued on that pre-approval.

## Files Created/Modified

- `docs/phase8-report.md` - Phase 8 report skeleton with the SC2 worker-test section and the CMU-1 app-run section
- `src/ai/tests/test_worker.py` - the real multi-encoder test now prints `multi_encoder_pass` (without the pass id) and per-encoder encode seconds, numbers only
- `docs/ARCHITECTURE.md` - Phase 8 components, data flow, API contracts and on-disk artefacts

## Decisions Made

- The composite request's cache-hit evidence is the submit response (`caches` already holds the existing ResNet-50 cache) plus the untouched cache, because the implemented job covers only the missing parts. See deviation 1.
- The report states the loader-wait share only where it was measured (the app run: 0.141 s of 29.41 s); the SC2 test did not record it, so none is claimed there.

## Deviations from Plan

### Auto-fixed Issues

**1. [Plan expectation vs implemented API] Job result `cache_hits` has two entries, not three**
- **Found during:** Task 2
- **Issue:** The plan expected the job result to show `cache_hits` with ResNet-50 true and the two new encoders false. The implemented composite job (08-09, decision D-30: one job for the missing parts, spec carries the missing encoders only) lists only ConvNeXtV2-T and Swin-T, so `cache_hits` is `[false, false]` and `encoder_ids` has two entries.
- **Fix:** No code change (the behaviour is the designed one). The ResNet-50 cache hit is evidenced by the 202 response already carrying that cache in `caches`, by its unchanged feature id and creation date, and by the job writing exactly the two new caches. The report states this explicitly.
- **Files modified:** `docs/phase8-report.md`, `docs/ARCHITECTURE.md` (describes the semantics)
- **Verification:** `GET features` lists three caches with one extraction identity; the ResNet-50 manifest `created_at` is the 2026-09-23 value.
- **Committed in:** `1020db4`, `116a53b`

**2. [Rule 3 - Blocking/Minor] Test print added**
- **Found during:** Task 1
- **Issue:** The plan says to add a print of the pass info and per-encoder encode seconds to the test if absent; it was absent.
- **Fix:** Added a numbers-only print (no pass id) at the end of the real test.
- **Files modified:** `src/ai/tests/test_worker.py`
- **Verification:** test still passes (`1 passed`); output used for the report.
- **Committed in:** `09182c9`

---

**Total deviations:** 2 (1 plan expectation reconciled with the implemented design, 1 instructed test print)
**Impact on plan:** None on scope or outcome; both evidence statements are accurate to what ran.

## Issues Encountered

None. The GPU was free (lease `held: false`, about 500 MiB used of 4096 MiB) for every real run, so no GPU checkpoint was needed. The `.planning/milestone.lock` file was left untouched.

## Verification

- `pytest tests/test_worker.py -k real_worker_multi_encoder`: `1 passed`, no skip.
- Report gates: id pattern count 0, `TCGA-` count 0, no `/media`, `/home` or `.svs` strings.
- Three feature caches exist for CMU-1 under `data/processed` (git-ignored, not tracked).
- Four ARCHITECTURE greps succeed; encoder/error/guard claims were cross-checked against `analysis_service.py`, `errors.py`, `encoder_specs.py` and `analysis_worker.py`.
- Backend stopped (port free), lease free.

## User Setup Required

None - no external service configuration required. No new `WSI_*` setting (`.env.example` untouched).

## Known Stubs

None. The report's placeholder headings ("Filled by plan 08-03 / 08-16 / 08-17") are intentional and owned by the named later plans.

## Threat Flags

None. No new endpoints or trust-boundary changes; the committed docs carry no ids, names or paths (T-08-56), the backend was stopped and the lease checked free (T-08-57), and the SC2 claim rests on a test that really passed (T-08-58).

## Next Phase Readiness

- 08-03 can fill the cohort sections of `docs/phase8-report.md`; 08-17 completes the report. Real CMU-1 caches for all three encoders now exist (fp16, final), so any benchmark parity or cache-hit comparison has a stable reference.
- 09-02 can rely on `extract_features_multi`, `encoder_ids` and the D-33 predict guard as documented in ARCHITECTURE.

## Self-Check: PASSED

- `docs/phase8-report.md` and `docs/ARCHITECTURE.md` exist; `git ls-files` tracks the report.
- Commits `09182c9`, `1020db4`, `116a53b` exist in `git log`.
- Acceptance criteria re-run: real test `1 passed`; report id and barcode greps 0; at least three CMU-1 caches; connection to port 8000 refused; four ARCHITECTURE greps succeed.

---
*Phase: 08-dual-path-encoders-cohort-features*
*Completed: 2026-10-17*
