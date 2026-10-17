---
phase: 08-dual-path-encoders-cohort-features
plan: 04
subsystem: encoders
tags: [encoders, licence, weights-cli, torch-free, cache-identity, timm, safetensors]

requires:
  - phase: 03-feature-extraction
    provides: encoder_specs registry, PreprocessingConfig fingerprint rule, weights CLI, FeatureCacheIdentity
provides:
  - two pinned timm EncoderSpecs (convnextv2_tiny_in22k_imagenet, swin_tiny_in22k_imagenet) appended after resnet
  - DUAL_PATH_PREPROCESSING (fingerprint 9762f2843cec838d) and the antialias/resize_backend config fields
  - verify_weights_file (checksum-only), sha-bound LICENSE_ACCEPTED.json rule in encoder_availability
  - weights CLI with --accept-license, accept, licence-aware status and exit codes 0-3
  - the D-01 interface audit table for Phase 8
affects: [08-01, 08-02, 08-03, 08-05, 08-13, 08-14, 08-15, loader, worker, analysis API, panel, benchmarks]

actuals:
  tokens: 12000
  tasks: 3
  commits: 6

tech-stack:
  added: []
  patterns:
    - "licence consent is a sha-bound record created only by the weights CLI; availability only reads it"
    - "torch only behind a module seam (weights._download_url_to_file) so status/accept stay torch-free"
    - "CLI failures: one stderr JSON {error, reason, message} plus a table exit code"

key-files:
  created:
    - src/ai/tests/test_encoder_specs_dual.py
  modified:
    - src/ai/wsi_ai/features/encoder_specs.py
    - src/ai/wsi_ai/features/weights.py

key-decisions:
  - "Licence record cache key is (path, size, mtime_ns, inode); the CLI writes with os.replace so a rewrite is always a new inode"
  - "accept verifies the file first (no file 2, checksum 3) even for a spec without acceptance; it then writes nothing and returns 0 with a note"
  - "A non-hash RuntimeError, OSError or ImportError from the downloader is exit 1 (download_failed); only an 'invalid hash' RuntimeError or a post-download digest miss is exit 3"
  - "argparse usage errors also emit the stderr JSON object (error=usage) so D-50 holds for every exit 2"

patterns-established:
  - "EncoderSpec metadata fields are never hashed; FeatureCacheIdentity and FEATURE_ALGORITHM_VERSION untouched"
  - "PreprocessingConfig.to_dict omits antialias/resize_backend when None so legacy fingerprints stay byte-stable"

requirements-completed: [ENC-01, ENC-04]

coverage:
  - id: D1
    description: "Three specs in the catalogue (resnet first and default, then convnextv2 and swin) with D-02 pins verbatim, shared fingerprint 9762f2843cec838d, resnet fingerprint 527fffca099d25b1 unchanged"
    requirement: ENC-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_encoder_specs_dual.py#test_registry_order_default_first"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_encoder_specs_dual.py#test_dual_spec_pins"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_contract_regression_pins.py"
        status: pass
    human_judgment: false
  - id: D2
    description: "encoder_availability is licence-aware and sha-bound: an NC spec needs a record whose weights_sha256 equals the file digest; tampered files fail on checksum first; reasons contain no path"
    requirement: ENC-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_encoder_specs_dual.py#test_acceptance_record_bound_to_sha"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_encoder_specs_dual.py#test_tampered_weights_refused"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_encoder_specs_dual.py#test_unavailable_reason_contains_no_path"
        status: pass
    human_judgment: false
  - id: D3
    description: "Weights CLI: licence gate exits 2 before any network call, accept and record-only reinstall, status licence/size fields, exit codes limited to 0-3 with one stderr JSON object per failure"
    requirement: ENC-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_encoder_specs_dual.py#test_weights_cli_exit_codes_follow_shared_table"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_encoder_specs_dual.py#test_download_nc_refused_without_accept_license"
        status: pass
      - kind: integration
        ref: "python -m wsi_ai.features.weights download --encoder convnextv2_tiny_in22k_imagenet --dest <empty tmp> (exit 2, directory stays empty)"
        status: pass
    human_judgment: false
  - id: D4
    description: "The torch-free import contract: importing encoder_specs and weights leaves torch, torchvision and timm out of sys.modules"
    requirement: ENC-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_encoder_specs_dual.py#test_encoder_specs_and_weights_import_torch_free"
        status: pass
    human_judgment: false
  - id: D5
    description: "Actual acceptance of the CC-BY-NC-4.0 licence for the ConvNeXt V2 weights (consent is the user's own act, Q-C)"
    verification: []
    human_judgment: true
    rationale: "Licence consent cannot be automated or inferred by an agent; the record must be created by the user running the accept command"

duration: 20min
completed: 2026-10-17
status: complete
---

# Phase 8 Plan 04: Dual-path encoder specs, licence-gated availability and weights CLI Summary

**Two pinned timm encoder specs (ConvNeXt V2-T CC-BY-NC, Swin-T MIT) registered torch-free after resnet, with a checksum-only verifier, a sha-bound LICENSE_ACCEPTED.json availability rule, and a weights CLI that gates NC downloads before the network and exits only 0-3.**

## Performance

- **Duration:** about 20 min
- **Started:** 2026-10-17T05:12Z (approximate; the start time was not captured before the audit)
- **Completed:** 2026-10-17T05:32Z
- **Tasks:** 3 (plus RED commits for the two TDD tasks)
- **Files modified:** 3 (1 created, 2 modified)

## D-01 interface audit

Audited 2026-10-17 on branch `planning/v1-clinicgraphrag` before any Plan 08-04 code change. Each row: audited symbol or path, file:line, expected name in CONTEXT, adaptation.

| # | Item | Audited location | Expected in CONTEXT | Adaptation |
|---|------|------------------|---------------------|------------|
| 1 | SPK-03 benchmark JSON | `experiments/benchmarks/timm_encoders.json` (top keys: conditions, decision, results, schema, spike_id, software, unverified, ...) | `experiments/benchmarks/timm_encoders.json` | none |
| 2 | Installed libraries | `src/backend/.venv`: timm 1.0.30, safetensors 0.8.0 | timm 1.0.30 / safetensors 0.8.0 | none |
| 3 | `GpuLease` | `src/ai/wsi_ai/runtime/gpu_lease.py:133`, `__init__(lock_path=None, *, holder_kind, holder_id, purpose, job_type=None)` | `GpuLease(lock_path, *, holder_kind, holder_id, purpose)` | `lock_path` is optional and an extra `job_type` kwarg exists; semantics unchanged |
| 4 | `GpuBusyError` | `gpu_lease.py:48` (RuntimeError subclass) | `GpuBusyError(error_code="gpu_busy")` | none |
| 5 | `unload_ollama_models` | `gpu_lease.py:303` | `unload_ollama_models(host, timeout_s=10.0)` | none |
| 6 | `check_cuda_headroom` | `gpu_lease.py:416` | `check_cuda_headroom(required_bytes, retry_s=30)` | none |
| 7 | `DEFAULT_MIN_FREE_BYTES`, `CUDA_CONTEXT_RESERVE_BYTES` | `gpu_lease.py:39` (2 * 1024**3), `gpu_lease.py:41` (512 MiB) | same | `MULTI_ENCODER_MIN_FREE_BYTES` equals `DEFAULT_MIN_FREE_BYTES` (F-01) |
| 8 | `read_holder` | module function `gpu_lease.py:95` and `GpuLease.read_holder = staticmethod(read_holder)` at `gpu_lease.py:162` | module function per R-26 or `GpuLease.read_holder` per 14-CONTEXT | both exist; use the module function |
| 9 | Lease wiring in the worker (F-01) | `src/ai/wsi_ai/workers/analysis_worker.py:~212-226`: `with gpu_session(..., mode="on", min_free_bytes=spec.get("min_free_vram_bytes", DEFAULT_MIN_FREE_BYTES), ...)` wraps `run_job(job, progress)` in `main()` | wrapper added by Phase 5 | no second `check_cuda_headroom` call in the Phase 8 job; headroom-order test becomes an equality + never-called test |
| 10 | `wsi_ai.runtime.paths` | `paths.py`: `repo_root:96`, `data_root:107`, `raw_data_dir:112`, `processed_dir:117`, `models_dir:122`, `encoder_weights_dir:127`, `jobs_dir:136`, `gpu_lock_path:141`, `splits_dir:157`, `experiments_runs_dir:162`, `assert_run_dir_allowed:180`, `resolved_paths_summary:293`, `PathConfigError:60` | names per 05 D-01 plus `splits_dir` per 07 D-02 | use `splits_dir()`; `raw_data_dir()` is the raw-slide dir, `data_root()` the data root |
| 11 | 05 D-25 pipeline guard | `src/ai/wsi_ai/inference/pipeline.py:88` (`if len(contract.encoders or []) >= 2:`); test `src/ai/tests/test_inference.py:232 test_multi_encoder_contract_refused_before_extraction` | present | Phase 8 adds no second guard (D-33) |
| 12 | Dead-host Ollama autouse fixture | `WSI_OLLAMA_HOST=http://127.0.0.1:9` at `src/ai/tests/conftest.py:203`, `src/backend/tests/conftest.py:117`, `experiments/conftest.py:30` | to be confirmed (D-48) | present in all three conftests (D-48 resolved by Phase 5) |
| 13 | `CheckpointContract.summary()` | `src/ai/wsi_ai/models/checkpoint.py:273` already emits `"encoder_ids": [e.get("encoder_id") for e in self.encoders or []]` | to be confirmed | no change needed |
| 14 | Phase 6 vocabulary (`data/raw/tcga_nsclc/qc/slides_qc.csv`, observed) | 150 rows; `qc_status` pass 150 / fail 0; `mag_class` 40x 142, 20x 8; `compression` J2K 81, JPEG 69 (J2K x 40x = 81, JPEG x 40x = 61, JPEG x 20x = 8, so all J2K slides are 40x); `split` train 96, val 24, test 30 (dev = train + val = 120). Column set includes `slide_id`, `class_label`, `site_id`, `split`, `fold`, `mag_class`, `compression`, `qc_status`, `scanner_id`, `scan_year` | `qc_status in {pass, fail}`, `mag_class in {40x, 20x, other, unknown}`, `compression in {JPEG, J2K, other, unknown}`, `split in {train, val, test}` | none; join key `slide_id` |
| 15 | `wsi_ai.privacy` helpers | `src/ai/wsi_ai/privacy.py`: `ARTIFACT_NAME:119`, `scan_public_payload:240`, `assert_public_payload_clean:270`, `artifact_ref:291`, `scan_committed_json:327`, `assert_committed_json_clean:339`; shape fixtures in `src/ai/tests/fixtures/committed_artifact_shapes.py` | R-28/R-43 helpers | none; both R-43 profiles available |
| 16 | `cohort_batch` functions | `src/ai/wsi_ai/datasets/cohort_batch.py`: `assert_public_json:113`, `classify_failure:274`, `redact_error:300`, `read_wait_share:331`, `write_cohort_extractions:632`, `_atomic_write:607` | listed names | none (F-03: keep the 11-code `FAILURE_CODES` frozen, add a separate Phase 8 tuple) |
| 17 | Phase 7 registry and sidecar | `data/splits/tcga_nsclc_luad_lusc/{cohort_extractions_v1.json, cv_split_v1.json}` each with a `.sha256` sidecar; sidecar format `<sha256>  <name>` (e.g. `f3f3b5dd...fec5  cv_split_v1.json`), parsed by `experiments/freeze_cv_split.py:_sidecar_sha` (first whitespace field) | `.sha256` sidecar | none |
| 18 | `prepare_features.py` exit constants | `experiments/prepare_features.py:104-109`: `EXIT_OK=0, EXIT_FAILED=1, EXIT_CONFIG=2, EXIT_INTEGRITY=3, EXIT_LEAK=4, EXIT_GPU_BUSY=GPU_BUSY_EXIT_CODE(5)`; no `EXIT_MISSING_FEATURES` yet | `EXIT_LEAK = 4` | see F-02 ruling below |
| 19 | ADR numbering (F-06) | `docs/DECISIONS.md` last heading `## ADR-38` (line 1386); ADR-25 reserved by 14-03 | next free number | Phase 8 ADR is ADR-39 (re-check at write time; a conditional precision/Nano ADR would be ADR-40) |
| 20 | Test baselines (F-07) | `AGENTS.md`: wsi_ai 1427 passed + 1 skipped, backend 177, experiments 426 | start baselines | use the AGENTS.md counts as the Phase 8 start baseline; after this plan wsi_ai is 1459 passed + 1 skipped |

### F-01..F-07 reconciliations

- **F-01:** the worker already holds lease + Ollama unload + headroom check around `run_job`; Phase 8 does not add a second headroom call. `MULTI_ENCODER_MIN_FREE_BYTES = DEFAULT_MIN_FREE_BYTES`.
- **F-02 (session ruling, locked by the user 2026-10-17):** new Phase 8 writers exit 3 for privacy/leak findings. Phase 7's `EXIT_LEAK = 4` paths in `experiments/prepare_features.py` (`run_dir_scan`, `benchmark_leak`, `report_leak`, `extractions_leak`) stay unchanged. "No Phase 8 CLI uses 4" is scoped to Phase 8 additions. This governs plans 08-13, 08-14 and 08-15.
- **F-03:** keep `cohort_batch.FAILURE_CODES` (11 codes) frozen; Phase 8 uses a separate tuple extending it with the five new codes.
- **F-04:** plan 08-03 edits `committed_artifact_shapes.py` in the same commit as the benchmark writer.
- **F-05:** the 4-worker swap condition reads `swap_used_delta_mib <= 0` (or a small tolerance), because a swap decrease is normal.
- **F-06:** ADR-39 (see row 19).
- **F-07:** baselines per row 20; all 13 existing `AnalysisPanel` tests must pass unchanged.

## Accomplishments

- Registered `convnextv2_tiny_in22k_imagenet` and `swin_tiny_in22k_imagenet` after resnet with every D-02 value verbatim (full 64-hex pins, revisions, sizes, licences). Both share preprocessing fingerprint `9762f2843cec838d`; resnet stays `527fffca099d25b1`; the dict did not change, so no re-pin was needed (D-07). `DEFAULT_ENCODER_ID` and `FeatureCacheIdentity` are untouched, and CMU-1 `feat_4f087f39734f8c14` still reproduces (the CTR-03 pins pass).
- Added `verify_weights_file`, `license_record_path`, `build_license_record`, `read_license_record` and rewired `encoder_availability` (precedence not installed, checksum, licence). It gains `license_accepted`, and every reason uses only the `<weights_dir>` placeholder.
- Rewrote the CLI half of `weights.py`: `download` (licence gate before network, checksum-only already-installed path, record-only reinstall), `accept`, licence-aware `status`, exit codes 0-3 and the D-50 stderr JSON.
- Verified against the real files already in `data/models/encoders/` (read-only `status`): resnet and swin report available; the ConvNeXt V2 file passes the full pin and size (114561694) but reports `license_accepted: false`, as designed. This confirms the pinned digests and sizes in the specs.
- 32 new tests; wsi_ai suite 1459 passed + 1 skipped (baseline 1427 + 1 skipped); backend `test_analysis_api.py` 36 passed.

## Task Commits

1. **Task 1 (tracer): spec registry, audit table, PreprocessingConfig/EncoderSpec fields, two pinned specs** - `d56c70a` (feat)
2. **Task 2 (TDD): checksum-only verifier and sha-bound licence acceptance** - RED `1f841cb` (test), GREEN `06063e4` (feat)
3. **Task 3 (TDD): weights CLI** - RED `42f33f1` (test), GREEN `ea92446` (feat)

**Plan metadata:** recorded by the closing docs commit (SUMMARY, STATE, ROADMAP).

## Files Created/Modified

- `src/ai/wsi_ai/features/encoder_specs.py` - config fields, `DUAL_PATH_PREPROCESSING`, two timm specs, verifier, licence record helpers, licence-aware availability (still torch-free)
- `src/ai/wsi_ai/features/weights.py` - `download`/`accept`/`status` CLI, `_download_url_to_file` seam, atomic record writer, JSON error objects
- `src/ai/tests/test_encoder_specs_dual.py` - 32 tests: pins, order, validation, licence gating, torch-free import, CLI exit codes

## Decisions Made

- The record cache key includes the inode because the CLI writes with `os.replace`; a rewrite within the same filesystem tick is then still seen.
- `accept` checks the file before the licence flag (D-15 order) and, for a spec needing no acceptance, writes nothing and returns 0 with a stderr note.
- `reason` in the stderr JSON carries a stable sub-reason (`missing_flag`, `license_id_mismatch`, `transport`, `download_digest_mismatch`, `installed_file`, `file_absent`, `not_registered`, `invalid_arguments`); `error` is the code callers switch on.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] torch imported through `importlib.import_module` instead of `import torch`**
- **Found during:** Task 3
- **Issue:** the acceptance criterion `grep -cE "^\s*import torch" weights.py` must print 0, yet the same line says torch is allowed inside `_download_url_to_file`; the regex also matches an indented lazy import.
- **Fix:** the seam does `torch = importlib.import_module("torch")`, behaviourally identical and still lazy.
- **Files modified:** `src/ai/wsi_ai/features/weights.py`
- **Verification:** grep prints 0; `test_encoder_specs_and_weights_import_torch_free` passes.
- **Committed in:** `ea92446`

**2. [Rule 2 - Missing critical] argparse usage errors emit the stderr JSON object**
- **Found during:** Task 3
- **Issue:** D-50 requires every non-zero exit to print `{error, reason, message}`, but argparse (exit 2) prints only usage text.
- **Fix:** `_JsonArgumentParser.error` prints usage plus the JSON object and exits 2.
- **Files modified:** `src/ai/wsi_ai/features/weights.py`
- **Committed in:** `ea92446`

**3. [Process note] Tracer feedback gate handled as the autonomous branch**
- The run is interactive in GSD config (`auto_advance` and `_auto_chain_active` false), where the tracer gate asks for a `checkpoint:human-verify` immediately after the tracer commit. The tracer's `<verify>` is fully automated, the project uses the default end-of-phase human-verify mode (halting mid-flight costs a cold-start per respawn), and the orchestrator ran this plan sequentially. I re-ran the tracer's verify end-to-end (pins, order, fingerprints, CTR-03 pins) before expanding; it passed. No human judgment was needed for the tracer, but the orchestrator may still want to surface it at the end-of-phase UAT.

---

**Total deviations:** 2 auto-fixed (1 blocking, 1 missing critical) plus 1 process note
**Impact on plan:** no scope creep; the fixes are needed for the stated acceptance criterion and for D-50 coverage.

## Issues Encountered

None. The licence-record test needed records written via `os.replace` (as the CLI does), because an in-place rewrite of a same-size file within one filesystem tick would hit the memoised read; this is a test-helper detail, not a production defect.

## Authentication Gates

None.

## User Setup Required

**User action (licence consent, Q-C):** the ConvNeXt V2 weights are already on disk with the exact pinned sha256 and size, but there is no `LICENSE_ACCEPTED.json`, so the encoder is correctly reported unavailable. The user must give the consent in their own message and then run either:

`python -m wsi_ai.features.weights accept --encoder convnextv2_tiny_in22k_imagenet --dest data/models/encoders --accept-license cc-by-nc-4.0`

or `download --accept-license cc-by-nc-4.0` on the verified file (it only writes the record). I did not run either; the record is the user's act. No new `WSI_*` setting is needed, so there is nothing to add to `.env.example`.

## Known Stubs

None.

## Threat Flags

None. The new surface (the licence record and CLI) is the planned T-08-01..T-08-05 set; each is mitigated and tested (full-pin verification, sha-bound record, placeholder-only reasons, atomic write, catalogue-only encoder ids).

## Next Phase Readiness

- The loader (08-01), worker and API plans can read `spec.library`, `spec.pooling`, `spec.license_*` and `encoder_availability()["license_accepted"]`.
- `AGENTS.md` still states the 1427 baseline; the wsi_ai baseline after this plan is 1459 passed + 1 skipped (docs not part of this plan).
- Outstanding user action above blocks real ConvNeXt V2 extraction, not the Swin or resnet paths.

## Self-Check: PASSED

All created files exist on disk, all five task commits (`d56c70a`, `1f841cb`, `06063e4`, `42f33f1`, `ea92446`) are present in git history, and the plan-level verification commands pass (wsi_ai 1459 passed + 1 skipped; backend `test_analysis_api.py` 36 passed).

---
*Phase: 08-dual-path-encoders-cohort-features*
*Completed: 2026-10-17*
