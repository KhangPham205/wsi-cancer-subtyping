---
phase: 08-dual-path-encoders-cohort-features
plan: 05
subsystem: encoders
tags: [timm, offline-load, gpu-preprocessing, safetensors, package-install, test-fixtures]

requires:
  - phase: 08-dual-path-encoders-cohort-features
    provides: 08-04 encoder specs (library, pooling, DUAL_PATH_PREPROCESSING, licence-aware availability)
provides:
  - timm_backbones.py offline builder (HF offline flags before import timm, strict local safetensors load, reset_classifier(0), forward_head pre_logits)
  - load_encoder dispatch on spec.library (torchvision resnet unchanged, timm lazy, else EncoderUnavailableError)
  - preprocess_uint8_batch, the single device-side resize/normalise path, plus UnsupportedPreprocessingError
  - preprocess_patch torch-backend branch sharing that path
  - software_versions() timm and safetensors keys without importing them
  - conftest markers and fixtures for later Phase 8 and Phase 9 tests
  - test_timm_encoders.py with skip-guarded real-weight, golden and CUDA tests
affects: [08-01, 08-07, 08-08, 08-13, 08-14, Phase 9]

actuals:
  tokens: 7700
  tasks: 3
  commits: 3

tech-stack:
  added: [timm>=1.0.30,<1.1 ([ml] extra), safetensors>=0.4 ([ml] extra)]
  patterns:
    - "HF_HUB_OFFLINE / HF_HUB_DISABLE_TELEMETRY assigned (not setdefault) at module top before import timm"
    - "timm imported only inside the timm branch of load_encoder so encoder.py and the API process stay timm-free"
    - "one fp32 uint8-batch preprocessing function used by CPU previews, GPU extraction and tests"
    - "real-CUDA tests read the REAL gpu lock captured at conftest import and skip, never acquire"

key-files:
  created:
    - src/ai/wsi_ai/features/timm_backbones.py
    - src/ai/tests/test_timm_encoders.py
  modified:
    - src/ai/pyproject.toml
    - src/ai/wsi_ai/features/encoder.py
    - src/ai/wsi_ai/features/extractor.py
    - src/ai/tests/conftest.py

key-decisions:
  - "timm and safetensors pinned in the [ml] extra only (D-10); install ran only after the blocking-human package-legitimacy approval"
  - "Unsupported pooling or a resize_to without the torch backend raise EncoderUnavailableError subclasses rather than silently feeding 256-px input to ConvNeXtV2 (T-08-19)"
  - "Real-weight tests are written skip-guarded; the golden file is NOT committed here (08-01 writes it with WSI_TEST_WRITE_GOLDEN=1 after the licence is accepted)"

patterns-established:
  - "Encoder library dispatch: new libraries add a branch in load_encoder, never a new loader"
  - "Test fixture keywords on make_tiny_encoder (encoder_id, resize_to, resize_backend, weights_sha256) are a Phase 9 contract"

requirements-completed: [ENC-01, ENC-04]

coverage:
  - id: D1
    description: "Package legitimacy approval recorded before the timm/safetensors install"
    verification: []
    human_judgment: true
    rationale: "Trust decision by the user; recorded verbatim below, no automated test can assert it"
  - id: D2
    description: "timm encoder loads strictly offline from a local safetensors file with the network blocked and yields pooled finite embeddings"
    requirement: ENC-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_timm_encoders.py#test_timm_offline_load_from_local_safetensors"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_timm_encoders.py#test_unknown_pooling_rejected"
        status: pass
    human_judgment: false
  - id: D3
    description: "preprocess_uint8_batch is the single device-side preprocessing path (resnet parity, 224x224 range, torch-backend preprocess_patch sharing, PIL sanity bound, legacy resize rejected)"
    requirement: ENC-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_timm_encoders.py#test_uint8_preprocess_matches_preprocess_patch_cpu"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_timm_encoders.py#test_uint8_preprocess_resize_224_shape_and_range"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_timm_encoders.py#test_torch_backend_preprocess_patch_uses_uint8_path"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_timm_encoders.py#test_pil_vs_torch_resize_sanity"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_timm_encoders.py#test_legacy_pil_resize_rejected_on_uint8_path"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_timm_encoders.py#test_gpu_resize_matches_cpu_resize"
        status: pass
    human_judgment: false
  - id: D4
    description: "Offline flags set before timm import and encoder module import stays timm-free; software_versions reports timm and safetensors without importing them"
    requirement: ENC-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_timm_encoders.py#test_timm_backbones_sets_offline_before_import"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_timm_encoders.py#test_encoder_module_import_does_not_import_timm"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_timm_encoders.py#test_software_versions_does_not_import_timm"
        status: pass
    human_judgment: false
  - id: D5
    description: "Conftest fixtures (requires_timm, requires_dual_weights, gpu_lease_free over REAL_GPU_LOCK_PATH, cmu1_manifest, make_tiny_encoder keywords)"
    requirement: ENC-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_timm_encoders.py#test_make_tiny_encoder_keywords"
        status: pass
    human_judgment: false
  - id: D6
    description: "Real-weight tests (768-d offline, golden embeddings, fp16-vs-fp32 cosine on CMU-1) written and skip-guarded"
    requirement: ENC-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_timm_encoders.py#test_real_dual_encoders_output_768_offline"
        status: unknown
    human_judgment: true
    rationale: "Cannot run until the ConvNeXtV2 CC-BY-NC licence is accepted (08-01); these tests currently skip with the requires_dual_weights reason"

duration: 15min
completed: 2026-10-17
status: complete
---

# Phase 8 Plan 05: Offline timm encoder load and device-side preprocessing Summary

**timm ConvNeXtV2/Swin backbones load strictly offline from pinned local safetensors through one fp32 uint8-batch preprocessing function, behind a user-approved `[ml]` install, with the shared test fixtures later plans need.**

## Performance

- **Duration:** 15 min
- **Started:** 2026-10-17T06:59:12Z
- **Completed:** 2026-10-17T07:14:00Z
- **Tasks:** 3 (Task 1 checkpoint resolved by the user's reply, no commit)
- **Files modified:** 6

## Task 1: Package legitimacy checkpoint (blocking-human)

Presented to the user by the orchestrator before dispatch (publishers huggingface/pytorch-image-models and huggingface/safetensors; timm 1.0.30 and safetensors 0.8.0 already in `src/backend/.venv`). The user's reply, verbatim:

> approved

The install command ran only after this reply. No code commit for this task.

## Accomplishments

- `timm_backbones.py`: HF offline and telemetry flags assigned before `import timm`; `build_timm_backbone` rejects pooling outside {gap, gap_prelogits} and a missing `library_model_name`, loads through `pretrained_cfg_overlay={"file": ...}` (strict, no pickle), `reset_classifier(0)`, wraps in `TimmPooledBackbone`.
- `encoder.py`: `UnsupportedPreprocessingError`, `preprocess_uint8_batch` (uint8 check, torch-backend guard, x/255, bicubic antialiased resize with `align_corners=False`, clamp, ImageNet normalisation in fp32 on the batch's device), `preprocess_patch` torch-backend branch, and `load_encoder` dispatch on `spec.library` after the sha-then-licence availability check. The resnet branch is unchanged.
- `extractor.software_versions()` adds `timm` and `safetensors` via `importlib.metadata` (None when absent) without importing them.
- conftest: `requires_timm`, `dual_weights_available`, `requires_dual_weights`, `REAL_GPU_LOCK_PATH`, `gpu_lease_free`, `cmu1_manifest`, and the `make_tiny_encoder` keywords with defaults unchanged.
- `test_timm_encoders.py`: 17 non-real tests pass; 3 real-weight tests skip with the `requires_dual_weights` reason; `test_gpu_resize_matches_cpu_resize` ran on the real GPU (lease free) and passed.

## Task Commits

1. **Task 1: package legitimacy** - no commit (user reply "approved", recorded above)
2. **Task 2 (tracer): offline timm load end to end** - `6c147af` (feat)
3. **Task 3 RED: failing tests and conftest fixtures** - `bfefe30` (test)
4. **Task 3 GREEN: torch-backend preprocess_patch, software_versions** - `20c70ce` (feat)

**Tracer feedback gate:** pre-approved by the user's standing Phase 8 decision when the tracer's automated verify passes. `tests/test_timm_encoders.py tests/test_encoder_and_dataset.py tests/test_inference.py` passed with no skip (34 passed) and was re-run before Task 3 (`test_timm_offline_load_from_local_safetensors` passed again), so expansion proceeded.

**Plan metadata:** committed with this SUMMARY (docs: complete plan).

## Files Created/Modified

- `src/ai/wsi_ai/features/timm_backbones.py` - offline timm builder and `TimmPooledBackbone`
- `src/ai/wsi_ai/features/encoder.py` - preprocessing function, error subclass, library dispatch
- `src/ai/wsi_ai/features/extractor.py` - `software_versions` additions
- `src/ai/pyproject.toml` - `[ml]` pins
- `src/ai/tests/conftest.py` - markers, fixtures, `make_tiny_encoder` keywords
- `src/ai/tests/test_timm_encoders.py` - synthetic, parity, isolation and skip-guarded real tests

## Decisions Made

- Followed the plan as specified. Golden file `src/ai/tests/data/encoder_golden.json` is intentionally not created here; 08-01 runs the golden writer once the licence record exists.
- `test_fp16_matches_fp32_on_real_cmu1_patches` maps `spec.auto_precision` ("fp16" / "bf16" / "fp32") to the autocast dtype and falls back to fp16, matching D-18.

## Deviations from Plan

None - plan executed exactly as written.

TDD note (Task 3): the RED commit had 3 failing tests (torch-backend `preprocess_patch`, two `software_versions` tests). The other new parity and range tests passed at RED because `preprocess_uint8_batch` already landed in the Task 2 tracer; this was investigated, not a vacuous test, and is why only the genuinely new behaviour appears in RED.

## Issues Encountered

None. Full `src/ai` suite: 1545 passed, 4 skipped (3 real-weight guard skips, 1 pre-existing `/proc` skip). Backend `test_api_process_does_not_import_torch` and `test_repo_hygiene.py` pass (timm and safetensors still absent from the API process). The plan's `-k no_torch` filter selects nothing in `test_analysis_api.py` (the test is named `test_api_process_does_not_import_torch`), so it was run by name.

## User Setup Required

None - no external service configuration required. No new `WSI_*` setting was introduced.

## Next Phase Readiness

- 08-01 can run the real-weight tests and write the golden file (`WSI_TEST_WRITE_GOLDEN=1`) once the ConvNeXtV2 `LICENSE_ACCEPTED.json` exists; until then the three tests skip with the documented reason.
- `test_fp16_matches_fp32_on_real_cmu1_patches` needs the dual weights available plus CUDA and a free GPU lease.
- Later plans can import `make_tiny_encoder(encoder_id=, resize_to=, resize_backend="torch", weights_sha256=)`, `gpu_lease_free`, `cmu1_manifest`, `requires_dual_weights` from conftest.

## Known Stubs

None.

## Threat Flags

None - no new network endpoints, auth paths or trust-boundary schema beyond the plan's threat model (T-08-SC, T-08-17..T-08-20 mitigations implemented as specified).

## Self-Check: PASSED

- Created files exist: `timm_backbones.py`, `test_timm_encoders.py`, this SUMMARY.
- Commits `6c147af`, `bfefe30`, `20c70ce` present in `git log`.
- Acceptance criteria re-run: pyproject pin count 1 and in `[ml]` only; `HF_HUB_OFFLINE` (line 19) before `import timm` (line 24); `software_versions` timm/safetensors truthy; `gpu_lease_free` defined once and `REAL_GPU_LOCK_PATH` appears twice; full `src/ai` suite green.
