---
phase: 08-dual-path-encoders-cohort-features
plan: 07
subsystem: features
tags: [read-once, multi-encoder, atomic-publish, oom-split, per-encoder-precision]

requires:
  - phase: 08-05
    provides: preprocess_uint8_batch, UnsupportedPreprocessingError, timm encoders, conftest fixtures (make_tiny_encoder, cmu1_manifest, gpu_lease_free)
  - phase: 08-06
    provides: ManifestPatchDataset(raw=True), FeatureCacheWriter.finalize/publish split
provides:
  - extractor.extract_features_multi (one raw read, one cache per missing encoder, all-or-nothing publish)
  - extractor.MULTI_ENCODER_MIN_FREE_BYTES (= gpu_lease.DEFAULT_MIN_FREE_BYTES, 2 GiB)
  - extractor.effective_precision (D-18 per-encoder precision rule)
  - D-25 delegation of torch-backend encoders from extract_features to the multi path
  - runtime block key multi_encoder_pass and encoder metadata keys library, library_model_name, weights_revision, license_id, pooling
affects: [08-08 worker, 08-13 cohort CLI, 08-14 benchmark]

actuals:
  tokens: 10000
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "ExitStack of FeatureCacheWriter objects: finalize every writer, then publish in input order; any exception aborts all"
    - "Encoders grouped by preprocessing fingerprint per batch: preprocess once per group, encode each member, free before next group"

key-files:
  created: []
  modified:
    - src/ai/wsi_ai/features/extractor.py
    - src/ai/tests/test_multi_encoder_extraction.py

key-decisions:
  - "F-01 adopted: MULTI_ENCODER_MIN_FREE_BYTES aliases gpu_lease.DEFAULT_MIN_FREE_BYTES; the headroom is checked by gpu_session, never inside extract_features_multi"
  - "Preprocessing is grouped by fingerprint inside the batch loop (preprocess, encode all members, free) so at most one preprocessed batch is alive at a time"
  - "Preprocess time is synchronised on CUDA before it is read, so preprocess_seconds is real work and not kernel launch time"
  - "A publish() failure between two publishes leaves complete valid caches plus .tmp-* dirs for the rest (documented in FeatureCacheWriter by 08-06); a rerun cache-hits the finished ones"

patterns-established:
  - "Multi-path caches keep the legacy runtime keys per encoder and add pass-wide multi_encoder_pass; no runtime or encoder metadata value is a filesystem path"

requirements-completed: [ENC-02]

coverage:
  - id: D1
    description: "extract_features_multi reads each manifest patch once and publishes one cache per encoder in input order, with feature ids and values equal to single-encoder runs"
    requirement: ENC-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_extraction.py#test_multi_single_read_writes_one_cache_per_encoder"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_extraction.py#test_multi_feature_ids_and_values_equal_single_path"
        status: pass
    human_judgment: false
  - id: D2
    description: "Per-encoder cache-hit skip, no loader when all hit, preprocessing once per fingerprint, patch-unit progress"
    requirement: ENC-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_extraction.py#test_multi_skips_cached_encoder"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_extraction.py#test_multi_all_hit_builds_no_loader"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_extraction.py#test_multi_preprocess_once_per_fingerprint"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_extraction.py#test_multi_progress_counts_patches_through_all_encoders"
        status: pass
    human_judgment: false
  - id: D3
    description: "All-or-nothing publish: encoder failure, finalize failure and preprocessing OOM publish nothing, leave no .tmp dir and free every lock"
    requirement: ENC-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_extraction.py#test_multi_failure_publishes_nothing"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_extraction.py#test_multi_finalize_failure_aborts_all"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_extraction.py#test_multi_preprocess_oom_raises_without_split"
        status: pass
    human_judgment: false
  - id: D4
    description: "Per-encoder OOM split (no patch dropped, other encoders untouched) and refusals (legacy PIL resize, duplicate ids, empty list)"
    requirement: ENC-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_extraction.py#test_multi_oom_split_is_per_encoder"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_extraction.py#test_multi_oom_policy_fail_and_min_batch_raise"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_extraction.py#test_multi_rejects_legacy_pil_resize_spec"
        status: pass
    human_judgment: false
  - id: D5
    description: "Runtime block per encoder plus multi_encoder_pass, pathless metadata, and extract_features delegation for torch-backend encoders only"
    requirement: ENC-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_extraction.py#test_multi_runtime_block_per_encoder_and_pathless"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_extraction.py#test_extract_features_delegates_for_torch_backend"
        status: pass
    human_judgment: false
  - id: D6
    description: "Per-encoder precision rule (effective_precision), CUDA per-encoder precision record, and the real resnet CMU-1 identity cache-hit via the multi path"
    requirement: ENC-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_extraction.py#test_effective_precision_rule"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_multi_encoder_extraction.py#test_multi_cuda_extraction_records_per_encoder_precision"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_multi_encoder_extraction.py#test_resnet_identity_via_multi_equals_pinned_cmu1_id"
        status: pass
    human_judgment: false

duration: 9min
completed: 2026-10-17
status: complete
---

# Phase 8 Plan 07: Read-once multi-encoder extraction Summary

**`extract_features_multi` reads each patch once from a raw uint8 loader, preprocesses once per fingerprint, encodes per encoder with its own precision and OOM split, and publishes one cache per encoder all-or-nothing; `extract_features` delegates torch-backend encoders to it.**

## Performance

- **Duration:** 9 min
- **Started:** 2026-10-17T07:34:12Z
- **Completed:** 2026-10-17T07:43:00Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 2

## Accomplishments

- One raw `DataLoader`, one host-to-device copy per batch, one `preprocess_uint8_batch` per distinct preprocessing fingerprint; encoders sharing a fingerprint reuse the batch. Verified by a `read_patch` call counter (== patch_count with `num_workers=0`) and a preprocess spy (batches x distinct fingerprints).
- Writers live in an `ExitStack`; every writer is finalized before the first `publish()`, and publishing follows input order. Encoder failure, finalize failure and preprocessing OOM publish nothing, leave no `.tmp-*` dir and release every lock (reruns succeed).
- Per-encoder `_encode_resilient` with its own stats: an OOM split in one encoder leaves the other's `oom_events == 0`; split values equal an unsplit run (no patch dropped). A preprocessing OOM raises `ExtractionOOMError` without a split.
- Each cache keeps the legacy runtime keys per encoder and adds `multi_encoder_pass {pass_id, written_encoder_ids, cache_hit_encoder_ids, shared_read, rows_loaded, preprocess_seconds}`; encoder metadata adds library, library_model_name, weights_revision, license_id, pooling; a test asserts no string value is a path.
- `effective_precision` implements D-18 (spec.auto_precision only for config auto on CUDA). The legacy body of `extract_features` still uses `config.precision`.
- Regression pin on this host: the real resnet encoder on CMU-1 via the multi path returns `cache_hit=True`, `feat_4f087f39734f8c14`, emits `cache_hit` progress only and leaves the `features/` listing unchanged (the test skips rather than write if that cache is absent).

## Task Commits

1. **Task 1: extract_features_multi happy path (tracer)** - `5bf464c` (feat)
2. **Task 2: skips, all-or-nothing, OOM split, progress, refusals, runtime block, delegation** - `18aad5f` (test, RED: delegation test failing, all other behaviour tests already green on Task 1 code), `5d422de` (feat, GREEN: D-25 delegation)
3. **Task 3: per-encoder precision rule and real-data checks** - `014a064` (test, RED), `c48ef4a` (feat, GREEN: `effective_precision`)

**Plan metadata:** committed with this SUMMARY (docs: complete plan)

**Tracer gate:** Task 1 verify (`test_multi_encoder_extraction.py` + `test_feature_cache_and_extraction.py`) re-run after the tracer commit, all passing. The user's standing Phase 8 decision pre-approves the tracer feedback checkpoint when the automated verify passes; continued to expansion tasks on that basis.

## Files Created/Modified

- `src/ai/wsi_ai/features/extractor.py` - `extract_features_multi`, `effective_precision`, `MULTI_ENCODER_MIN_FREE_BYTES`, D-25 delegation block in `extract_features` (rest of its body untouched).
- `src/ai/tests/test_multi_encoder_extraction.py` - 19 new tests (file now 29): ENC-02 synthetic suite plus precision and real-data checks.

## Decisions Made

See `key-decisions` above. Notably: grouping the preprocess/encode loop by fingerprint keeps at most one preprocessed batch alive; `MULTI_ENCODER_MIN_FREE_BYTES` is only a constant for callers (worker, CLI) to hand to `gpu_session`.

## Deviations from Plan

None - plan executed exactly as written.

Additions beyond the listed tests (not deviations from behaviour): `test_multi_oom_policy_fail_and_min_batch_raise` and `test_multi_preprocess_oom_raises_without_split` cover the T-08-30 mitigation and the D-21 no-split preprocessing OOM explicitly.

## Issues Encountered

- Task 2's RED commit contains one intentionally failing test (the delegation test) because the other behaviour tests are satisfied by the Task 1 implementation; no hook blocked it.
- Ruff: new code is clean for the project config except pre-existing findings (BLE001 in `software_versions`/`_peak_rss_bytes`, unused `noqa` in `_encode_resilient`, SIM117/C408 in earlier tests). These predate the plan and were left alone.
- GPU: the host GPU is mostly held by another project's process, but the tiny-encoder CUDA test needs little memory and passed here (it is guarded by `gpu_lease_free` and `requires_cuda`). No real-GPU result for this plan is deferred. The known `test_real_v0_prediction_on_dev_slide` failure is backend-side and unrelated.
- Full `src/ai` run: all passed, 4 skipped (filelock /proc, 3 ConvNeXtV2/Swin real-weight tests awaiting 08-01 licence acceptance). Neither known intermittent flake was hit, so deferred-items.md gets no new entry.

## User Setup Required

None - no external service configuration required. No new `WSI_*` setting was added.

## Next Phase Readiness

- 08-08 (worker), 08-13 (cohort CLI) and 08-14 (benchmark) can call `extract_features_multi` and wrap it in `gpu_session(min_free_bytes=MULTI_ENCODER_MIN_FREE_BYTES)`.
- Real ConvNeXtV2 weights are still unavailable until 08-01 runs; any multi-path test with real dual weights must stay skip-guarded.

## Known Stubs

None.

## Threat Flags

None - no new endpoints, auth paths or trust-boundary file access beyond the plan's threat model (T-08-27 to T-08-30 mitigated and tested).

## Self-Check: PASSED

- `src/ai/wsi_ai/features/extractor.py` and `src/ai/tests/test_multi_encoder_extraction.py` exist and contain `def extract_features_multi` / `test_multi_single_read_writes_one_cache_per_encoder`.
- Commits `5bf464c`, `18aad5f`, `5d422de`, `014a064`, `c48ef4a` present in `git log`.
- Acceptance greps: `def extract_features_multi` count 1, `ExitStack` present, `cudnn.benchmark` count 0.

---
*Phase: 08-dual-path-encoders-cohort-features*
*Completed: 2026-10-17*
