---
phase: 08-dual-path-encoders-cohort-features
plan: 11
subsystem: cohort-registry
tags: [cohort-registry, coverage, benchmark-slide, failure-codes, memory-sampler, torch-free]

requires:
  - phase: 07-real-data-training
    provides: "cohort_batch.py (failure taxonomy, registry writer pattern), pinned cohort-extractions registry"
  - phase: 08-dual-path-encoders-cohort-features
    provides: "feature_store identity/cache API (08-06), PHASE8_COHORT_FEATURES shape fixture"
provides:
  - "verify_cohort_features / write_cohort_features / build_feature_failures: the N/N cohort-features/1.0 coverage registry (D-39)"
  - "select_benchmark_slide with allow_relax (D-42), incl. the strict J2K variant"
  - "FEATURE_FAILURE_CODES, ManifestMissingError, ManifestMismatchError and class-name mapping for encoder/device/GPU errors (F-03)"
  - "wsi_ai.runtime.memory.ProcessTreeMemorySampler (D-49)"
affects: [08-12, 08-13, 08-14, 08-15, 08-16, 08-17, 08-18, cohort-features-cli, benchmark-cli, worker-rule]

actuals:
  tokens: 13100
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "Registry writer: round-trip JSON, registry privacy profile, canonical sorted bytes, atomic write plus '<sha>  <name>' sidecar (mirrors write_cohort_extractions)"
    - "Phase 8 failure codes live in a separate tuple so Phase 7's eleven stay a stable contract"
    - "Heavy-module exceptions recognised by class name over the MRO, never by import or message"

key-files:
  created:
    - src/ai/wsi_ai/runtime/memory.py
    - src/ai/tests/test_runtime_memory.py
  modified:
    - src/ai/wsi_ai/datasets/cohort_batch.py
    - src/ai/tests/test_cohort_batch.py

key-decisions:
  - "A slide with both a validation-failing cache and an absent cache reports misaligned_features (the stronger claim) over missing_features; manifest failures short-circuit before any cache is looked at"
  - "Cache lookup is by the exact expected feature_id directory (a hash of the full identity), so 'exactly one completed cache per encoder' holds by construction; stale caches of other identities are ignored, not flagged"
  - "select_benchmark_slide validates the Phase 6 vocabulary and the qc-split/registry-partition agreement on every qc row that joins to the registry; rows with no registry entry are ignored"
  - "ProcessTreeMemorySampler reports gpu_used_peak_mib as None off Linux as well (spec: every measurement None, no thread), and a raising gpu_probe is treated as a skipped tick"

patterns-established:
  - "Registry ids used as directory names go through _path_component (single plain component, no separators, no '..')"
  - "Sampler helpers (_rss_kib, _pss_kib, _swap_used_kib, _descendants, _is_linux) are module-level seams that tests monkeypatch instead of patching sys.platform or threading"

requirements-completed: [ENC-05, ENC-02]

coverage:
  - id: D1
    description: "verify_cohort_features returns a cohort-features/1.0 registry whose key tree equals PHASE8_COHORT_FEATURES; per slide one validated cache per encoder or status missing/misaligned with stable error codes; empty registry and duplicate ids refused"
    requirement: "ENC-05"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cohort_batch.py#test_verify_cohort_features_all_ok_key_tree"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cohort_batch.py#test_verify_cohort_features_detects_misalignment"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cohort_batch.py#test_verify_cohort_features_refuses_empty_registry"
        status: pass
    human_judgment: false
  - id: D2
    description: "write_cohort_features and build_feature_failures write canonical atomic bytes with a sha sidecar only after the registry privacy profile; barcode, GDC UUID and path injections write nothing"
    requirement: "ENC-05"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cohort_batch.py#test_cohort_features_schema_has_no_paths"
        status: pass
    human_judgment: false
  - id: D3
    description: "select_benchmark_slide picks the median-sized dev slide (smallest slide_id on ties), relaxes compression only when allowed, never relaxes the required J2K slide, validates vocabulary"
    requirement: "ENC-05"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cohort_batch.py#test_select_benchmark_slide_rule"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cohort_batch.py#test_select_benchmark_slide_j2k_never_relaxed"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cohort_batch.py#test_select_benchmark_slide_rejects_unknown_vocabulary"
        status: pass
    human_judgment: false
  - id: D4
    description: "Phase 8 failure codes kept apart from the eleven Phase 7 codes, classified by class name, all routed to fix_and_rerun"
    requirement: "ENC-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cohort_batch.py#test_classify_failure_new_codes"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cohort_batch.py#test_foreign_exception_class_names_exist_in_their_modules"
        status: pass
    human_judgment: false
  - id: D5
    description: "ProcessTreeMemorySampler measures system MemAvailable minimum, process-tree peak RSS and PSS, swap delta and optional GPU peak from /proc only; a 64 MiB child raises the tree peak by at least 48 MiB over main-only"
    requirement: "ENC-05"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_runtime_memory.py#test_process_tree_sampler_counts_children"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_runtime_memory.py#test_summary_keys_and_gpu_probe"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_runtime_memory.py#test_memory_module_imports_without_torch"
        status: pass
    human_judgment: false

duration: 16min
completed: 2026-10-17
status: complete
---

# Phase 8 Plan 11: Cohort coverage registry, benchmark-slide picker, Phase 8 failure codes and process-tree memory sampler Summary

**Torch-free N/N cohort-features/1.0 coverage verifier with privacy-checked atomic registry writer, a D-42 median-slide picker with a strict (never relaxed) J2K variant, five Phase 8 failure codes kept apart from Phase 7's eleven, and a /proc-only process-tree memory sampler.**

## Performance

- **Duration:** 16 min
- **Started:** 2026-10-17T06:04:00Z (approximate; start time was not captured at spawn)
- **Completed:** 2026-10-17T06:20:00Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 4 (2 created, 2 modified)

## Accomplishments

- `verify_cohort_features` computes the cohort-features/1.0 registry: per slide it loads the patch manifest, checks it against the registry row, then requires one cache per encoder whose identity, patch count and embedding dim validate. Misalignment is never reported as ok; an empty registry raises instead of passing 0/0. `write_cohort_features` / `build_feature_failures` run the registry privacy profile before any byte is written.
- `select_benchmark_slide` implements D-42 (median-sized dev slide, id tiebreak) and the user's strict J2K requirement via `allow_relax=False`; qc barcodes and GDC ids never leave it.
- `FEATURE_FAILURE_CODES` (manifest_missing, manifest_mismatch, encoder_unavailable, device_unavailable, gpu_busy) are separate from `FAILURE_CODES` (still 11); class-name classification covers `UnsupportedPreprocessingError` through the MRO; all route to `fix_and_rerun`.
- `ProcessTreeMemorySampler` gives the D-43 worker rule process-tree RSS/PSS, system MemAvailable, swap delta and an optional GPU probe peak, with no torch import.

## Task Commits

1. **Task 1 (tracer): Coverage registry end to end** - `8614166` (feat)
2. **Task 2: D-42 picker and Phase 8 failure codes** - `cf8b2b9` (test, RED) then `e5ed654` (feat, GREEN)
3. **Task 3: Process-tree memory sampler** - `334eb4b` (test, RED) then `07e936d` (feat, GREEN)

**Plan metadata:** docs commit follows this summary (docs: complete plan).

**Tracer feedback gate:** the tracer's `<verify>` (`pytest tests/test_cohort_batch.py tests/test_datasets_torch_free.py`) passed after commit `8614166` and was re-run green after each later task. The checkpoint is pre-approved by the user's standing Phase 8 decision for a passing tracer verify; execution continued into the expansion tasks.

## Files Created/Modified

- `src/ai/wsi_ai/datasets/cohort_batch.py` - verifier, registry writer, failure rows, benchmark picker, Phase 8 failure codes and errors
- `src/ai/tests/test_cohort_batch.py` - nine new tests plus extended foreign-class-name test (synthetic TIFF manifests and real FeatureCacheWriter caches; encoder ids read from the shape fixture)
- `src/ai/wsi_ai/runtime/memory.py` - `ProcessTreeMemorySampler` (stdlib only)
- `src/ai/tests/test_runtime_memory.py` - five sampler tests (spawned 64 MiB child, key set, off-Linux, vanished pid, torch-free import)

## Decisions Made

See `key-decisions` above. In short: misaligned beats missing when both occur on one slide; cache lookup is by exact expected feature_id; picker validates vocabulary on every qc row that joins the registry; the sampler reports every measurement None off Linux.

## Deviations from Plan

None - plan executed exactly as written. (Lint-driven touch-ups only: `datetime.UTC`, a `noqa: BLE001` with reason on the intentionally broad GPU-probe guard, import sorting. The acceptance criterion `grep -c "cohort-features/1.0"` = 1 was kept by referring to the constant by name in docstrings.)

**Total deviations:** 0.

## Issues Encountered

None. Full `src/ai` run with the two known flakes from `deferred-items.md` deselected: 1462 passed, 1 skipped (the existing `/proc` filelock test). The two flakes were not hit and no new ones were observed.

## Known Stubs

None.

## User Setup Required

None - no external service configuration required. (No new `WSI_*` setting was introduced.)

## Next Phase Readiness

- The CLIs of later 08 plans can call `verify_cohort_features` -> `write_cohort_features` / `build_feature_failures`, `select_benchmark_slide` (JPEG default; `compression="J2K", allow_relax=False` for the required J2K slide) and `ProcessTreeMemorySampler` directly.
- `UnsupportedPreprocessingError` (08-05) needs no change here: the MRO walk already classifies it as `encoder_unavailable` when it subclasses `EncoderUnavailableError`.
- ENC-02 and ENC-05 are shared with other plans in this phase; completion marking is gated until the last declaring plan has a SUMMARY.

---
*Phase: 08-dual-path-encoders-cohort-features*
*Completed: 2026-10-17*

## Self-Check: PASSED

- Files exist: cohort_batch.py, test_cohort_batch.py, memory.py, test_runtime_memory.py.
- Commits exist: 8614166, cf8b2b9, e5ed654, 334eb4b, 07e936d.
- Plan verification `pytest tests/test_cohort_batch.py tests/test_runtime_memory.py tests/test_datasets_torch_free.py tests/test_privacy.py` green; acceptance greps and the `FAILURE_CODES`/`FEATURE_FAILURE_CODES` one-liner pass.
