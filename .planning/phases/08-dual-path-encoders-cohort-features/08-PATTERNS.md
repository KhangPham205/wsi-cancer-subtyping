# Phase 8: Dual-path encoders & cohort features - Pattern Map

**Mapped:** 2026-10-17
**Files analyzed:** 24 new/modified
**Analogs found:** 24 / 24 (3 are partial; see "No Analog Found")

All paths are relative to the repo root. Line numbers refer to the tree as it is today (Phases 4-7 have landed). Paths in CONTEXT that point at old line numbers have drifted; use the numbers here.

## Audit facts that change CONTEXT's assumptions (D-01 Task 0 should confirm)

1. **Phase 5's lease wiring is already in the worker `main()`** (`src/ai/wsi_ai/workers/analysis_worker.py:203-226`): `gpu_session(...)` wraps `run_job(...)`, with `min_free_bytes=spec.get("min_free_vram_bytes", DEFAULT_MIN_FREE_BYTES)` and `DEFAULT_MIN_FREE_BYTES = 2 * 1024**3` (`gpu_lease.py:39`), which equals `MULTI_ENCODER_MIN_FREE_BYTES`. So `run_feature_extraction_job` already runs after lease + Ollama unload + nvidia-smi headroom check, and `resolve_device` (`:80`) is already below them. D-27 step 5 needs no second `check_cuda_headroom` call and no reordering. The 08-02 job only needs to pass a spec `min_free_vram_bytes` if it wants more.
2. **`gpu_session` can only skip the lease when `lease_required(device, mode, ...)` is false** (`gpu_session.py:107-112`); the worker uses `mode="on"`. `GPU_BUSY_EXIT_CODE = 5` and `add_gpu_lease_arguments` / `validate_lease_mode` already exist (`gpu_session.py:46,157-163`). Reuse them; do not write a new CLI lease flag block.
3. **`classify_error` already maps `GpuBusyError`, `DeviceUnavailableError`, `EncoderUnavailableError`** (`analysis_worker.py:150-176`). `UnsupportedPreprocessingError(EncoderUnavailableError)` needs no row (D-28 confirmed).
4. **`prepare_features.py` already uses `gpu_session`** with `holder_id=f"prepare_features:{pid}"` (`experiments/prepare_features.py:797-812`), already has `EXIT_*` constants (`:104-109`, `EXIT_LEAK = 4`, `EXIT_GPU_BUSY = 5`; there is no `EXIT_MISSING_FEATURES = 6` yet), `--extractions-out`, `--qc-csv`, `--min-patches`, `--slide-ids`, `--limit`, `--partition`, `--allow-cpu`, `--preflight`, and `_write_json_atomic` (`:422-436`). Phase 8 adds only `--encoder-id` repeatable, `--extractions-in`, `--split-file`, `--verify-only`, `--features-out`, `--min-free-gb`.
5. **`benchmark_feature_extraction.py` already uses `gpu_session`** (`:120-142`) with `holder_id=f"benchmark:{pid}"`, `add_gpu_lease_arguments`, `ap.set_defaults(gpu_lease="on")`, `GPU_BUSY_EXIT_CODE`. Phase 8 changes the holder id to `benchmark_feature_extraction:{pid}` and moves the `torch.cuda.get_device_name` probe (`:158`) below the lease (the file imports `torch` at top, `:34`, so the D-47 "torch-free until lease" order is only about CUDA init, which `gpu_session` already guarantees).
6. **Phase 8 committed-artifact shape fixtures already exist**: `src/ai/tests/fixtures/committed_artifact_shapes.py` defines `PHASE8_BENCH_CMU1` (`:193`), `PHASE8_BENCH_TCGA40X` (`:199`), `PHASE8_COHORT_FEATURES` (`:346`), `PHASE8_BENCH_IDS_SIDECAR` (`:384`). Writers must be tested against these key trees. Note `_BENCH_ENCODERS` (`:98`) lists `convnextv2_base_fcmae_in22k` / `swin_base_in22k`; these are fixture-only names, and the real ids are the tiny ones in D-02. The planner should check whether the fixture's key tree, not its encoder names, is what the test compares (see `_key_tree` in `src/ai/tests/test_cohort_batch.py:127`).
7. **`src/ai/tests/data/` does not exist.** 08-01 creates it (`encoder_golden.json`).
8. **`wsi_ai.runtime.paths` already has** `repo_root, data_root, raw_data_dir, processed_dir, models_dir, encoder_weights_dir, jobs_dir, gpu_lock_path, splits_dir (:157), experiments_runs_dir, assert_run_dir_allowed (:180), resolved_paths_summary (:293), worker_gpu_lock_path (:299)`. Use `splits_dir()` for the `data/splits` resolver (07 D-02 is done).
9. **There is no `JobStore.latest_containing` and no `feature_job_key`** yet. `JobStore.latest` is at `src/ai/wsi_ai/workers/job_store.py:200-206` and `JobService.latest` at `src/backend/app/services/job_service.py:115`.

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match |
|---|---|---|---|---|
| `src/ai/wsi_ai/features/encoder_specs.py` (mod: fields, `DUAL_PATH_PREPROCESSING`, 2 specs, `verify_weights_file`, availability+licence) | config/model (torch-free) | transform | itself (`encoder_specs.py:37-172`) | exact |
| `src/ai/wsi_ai/features/timm_backbones.py` (new) | model builder | transform | `encoder.py:134-153` (`ResNetTrunk`, `build_resnet50_trunk`) | role-match |
| `src/ai/wsi_ai/features/encoder.py` (mod: `preprocess_uint8_batch`, `UnsupportedPreprocessingError`, `load_encoder` dispatch) | service/utility | transform | itself (`:40-61`, `:156-175`) | exact |
| `src/ai/wsi_ai/features/patch_dataset.py` (mod: `raw=True`) | dataset | file-I/O | itself (`:274-302`) | exact |
| `src/ai/wsi_ai/features/extractor.py` (mod: `extract_features_multi`, `software_versions`, delegation) | service | streaming/batch | `extract_features` (`:105-218`) | exact |
| `src/ai/wsi_ai/features/feature_store.py` (mod: `finalize`/`publish`, `feature_job_key`) | store | file-I/O | `FeatureCacheWriter.commit` (`:392-427`) | exact |
| `src/ai/wsi_ai/features/weights.py` (mod: CLI `--accept-license`, `accept`, `status`, `urllib` fallback) | CLI/utility | file-I/O, request-response | itself (`:197-244`) | exact |
| `src/ai/pyproject.toml` (mod: `[ml]`) | config | n/a | itself (`:24-27`) | exact |
| `src/ai/wsi_ai/workers/analysis_worker.py` (mod: `run_feature_extraction_job`) | worker | batch | itself (`:60-104`) | exact |
| `src/ai/wsi_ai/workers/job_store.py` (mod: `latest_containing`) | store | CRUD | `JobStore.latest` (`:200-206`) | exact |
| `src/ai/wsi_ai/models/checkpoint.py` (mod only if `summary()` lacks `encoder_ids`) | model/contract | transform | `CheckpointContract.summary()` | exact |
| `src/ai/wsi_ai/datasets/cohort_batch.py` (mod: `verify_cohort_features`, `select_benchmark_slide`, extra failure codes) | utility (torch-free) | batch/transform | `select_pilot` (`:131`), `write_cohort_extractions` (`:632`), `classify_failure` (`:274`) | exact |
| `src/backend/app/schemas/analysis.py` (mod) | schema | request-response | itself (`:47-72`, `:102-125`) | exact |
| `src/backend/app/services/analysis_service.py` (mod) | service | request-response | itself (`:191-267`, `:270-311`) | exact |
| `src/backend/app/services/job_service.py` (mod: `latest_for_feature`) | service | CRUD | `latest` (`:115`) | exact |
| `src/frontend/src/services/api.ts` (mod) | client | request-response | itself (`:272-283`, `:400-412`) | exact |
| `src/frontend/src/features/analysis/AnalysisPanel.tsx` (mod) | component | request-response | itself (`:83-105`, `:223`) | exact |
| `experiments/prepare_features.py` (mod) | CLI | batch | itself (`:353-421`, `:787-833`) | exact |
| `experiments/benchmarks/benchmark_feature_extraction.py` (mod) | CLI/benchmark | batch | itself (`:54-142`) + Phase 7 `_pilot_benchmark` in `prepare_features.py:770` | exact |
| `experiments/benchmarks/phase8_multi_encoder_{cmu1,tcga40x}.json` (new, committed) | artifact | file-I/O | `experiments/benchmarks/tcga_resnet_pilot.json` | role-match |
| `src/ai/tests/test_multi_encoder_extraction.py`, `test_encoder_specs_dual_path.py`, `test_timm_backbones.py` (+`data/encoder_golden.json`) (new) | test | n/a | `test_feature_cache_and_extraction.py`, `test_encoder_and_dataset.py` | role-match |
| `src/ai/tests/test_weights_cli.py` (new) | test | n/a | `test_encoder_and_dataset.py:65-77` | partial |
| `src/ai/tests/test_cohort_batch.py` (mod: add `verify_cohort_features`, `select_benchmark_slide`) | test | n/a | itself | exact |
| `src/ai/tests/test_worker.py` / new multi worker tests | test | n/a | `test_worker.py:22-33` (`extraction_spec`) | exact |
| `src/backend/tests/test_analysis_api.py` (mod) + `src/frontend/.../AnalysisPanel.test.tsx` (mod) | test | n/a | itself | exact |

## Pattern Assignments

### `src/ai/wsi_ai/features/encoder_specs.py` (config, torch-free)

**Analog:** itself. Keep the module free of torch/timm (module docstring `:1-18`).

**Fingerprint rule that D-07 must keep byte-stable for resnet** (`:49-57`):
```python
def to_dict(self) -> dict[str, Any]:
    d = asdict(self)
    d["mean"] = list(self.mean)
    d["std"] = list(self.std)
    return d

def fingerprint(self) -> str:
    blob = json.dumps(self.to_dict(), sort_keys=True).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:16]
```
Add `antialias`/`resize_backend` as trailing defaulted fields after `value_scale`; in `to_dict()` pop only those two keys when None (so resnet stays `527fffca099d25b1`). Add `__post_init__` (the class is `@dataclass(frozen=True)`, so validate with plain `raise ValueError`, no assignment).

**Spec append pattern** (`:85-111`): copy the resnet `EncoderSpec(...)` literal field by field; new fields go after `notes` (`:77`) with defaults. `DEFAULT_ENCODER_ID` (`:113`) is untouched.

**Availability to extend** (`:151-172`) and where `verify_weights_file` slots in. Current shape to refactor:
```python
path = encoder_weights_path(spec, weights_dir)
info = {"encoder_id": ..., "available": False, "weights_sha256": None, "reason": None}
if not path.is_file(): info["reason"] = "...not installed. Download them explicitly with: python -m wsi_ai.features.weights download --encoder {id} --dest <weights_dir>"; return info
digest = file_sha256(path)
if spec.weights_sha256_prefix and not digest.startswith(spec.weights_sha256_prefix):
    info["reason"] = "Encoder weights file failed checksum verification."; return info
info["available"] = True; info["weights_sha256"] = digest
```
`file_sha256` is memoised by (path,size,mtime) (`:133-148`); `verify_weights_file` should call it. No reason string may contain a path (existing reasons use `<weights_dir>`; keep that).

**Test pattern for the torch-free import contract:** `src/ai/tests/test_cohort_batch.py:261-269` (subprocess + `sys.modules` assertion). Copy it for `encoder_specs` and `feature_store` ("no torch, no timm").

---

### `src/ai/wsi_ai/features/timm_backbones.py` (new; model builder)

**Analog:** `src/ai/wsi_ai/features/encoder.py:134-153`
```python
class ResNetTrunk(nn.Module):
    def __init__(self, resnet): super().__init__(); ...
    def forward(self, x):
        x = self.layer3(self.layer2(self.layer1(self.stem(x))))
        return torch.flatten(self.pool(x), 1)

def build_resnet50_trunk() -> nn.Module:
    from torchvision.models import resnet50
    return ResNetTrunk(resnet50(weights=None))
```
Follow the same shape: small `nn.Module` wrapper plus a `build_*` function, with the heavy import inside the builder. Env assignments (`HF_HUB_OFFLINE`, `HF_HUB_DISABLE_TELEMETRY`) go before `import timm` at module top (D-11). `weights_only=True` loading in `load_encoder` (`encoder.py:168-170`) is the resnet precedent; timm path loads safetensors instead.

---

### `src/ai/wsi_ai/features/encoder.py` (utility/service)

**Imports** (`:16-35`): keep `from wsi_ai.features.encoder_specs import (...)`; add `import torch.nn.functional as F`.

**Error class pattern** (`:40-42`):
```python
class EncoderUnavailableError(RuntimeError):
    """The encoder cannot be loaded (weights missing or failing checksum)."""
```
Add `class UnsupportedPreprocessingError(EncoderUnavailableError)` right below it.

**Existing PIL path to keep for legacy specs and to branch on `resize_backend == "torch"`** (`:50-61`). The `preprocess_uint8_batch` normalisation (`(x - mean) / std` with `mean = torch.tensor(config.mean).view(3,1,1)`) must mirror `:59-61` so the resnet arithmetic is identical.

**`load_encoder` dispatch point** (`:156-175`): the availability check is already first (`:159-161`); replace the `if spec.encoder_id == "resnet50_trunc_imagenet":` test with `if spec.library == "torchvision"` / `elif spec.library == "timm"` (lazy `from wsi_ai.features.timm_backbones import build_timm_backbone`) and keep the `else: raise EncoderUnavailableError(...)` (`:172-173`). Note: `resolve_device` is called at `:158`, before availability; for timm leave as is.

**Shape guard to rely on** (`:115-118`): `Encoder.encode_batch` already raises `RuntimeError` when output is not `(B, embedding_dim)`.

**Autocast note:** `Encoder.encode_batch` moves the batch to the device itself (`:106`); in the multi path the batch is already on-device, so the `.to` is a no-op.

---

### `src/ai/wsi_ai/features/patch_dataset.py` (dataset)

**Analog:** itself. Insert `*, raw: bool = False` after `indices` (`:280`). Today:
```python
def __getitem__(self, i):
    row = int(self.indices[i])
    image = self.read_image(row)
    return preprocess_patch(image, self.preprocessing), row
```
With `raw=True` return `torch.from_numpy(np.asarray(image, np.uint8)).permute(2, 0, 1).contiguous()` (the `.contiguous()` is needed, as `np.asarray` of a PIL image is HWC). `self.preprocessing` becomes optional; raise `ValueError` in `__init__` when `raw=False` and it is None. Process-local OpenSlide handle logic (`:308-317`) and `__getstate__` (`:328-332`) stay unchanged.

---

### `src/ai/wsi_ai/features/extractor.py` (service, streaming/batch)

**Analog:** `extract_features` (`:105-218`). `extract_features_multi` is its generalisation; copy these blocks verbatim:

- Stale/empty preconditions (`:117-123`).
- Cache-hit skip (`:125-134`); for the multi version emit `progress("cache_hit", n, n)` only when every encoder hits.
- Loader kwargs (`:141-153`), including `prefetch_factor`/`persistent_workers=False`/`multiprocessing_context` only when `num_workers > 0`.
- Per-encoder stats dict (`:155`): `{"oom_events": 0, "smallest_batch_used": config.batch_size}`, one per encoder.
- Metadata assembly (`:164-169`) with `encoder.identity() | {...}`; the multi path adds `library`, `library_model_name`, `weights_revision`, `license_id`, `pooling`.
- Runtime dict keys (`:191-211`).
- Cleanup (`:213-217`): `del loader; dataset.close(); if use_cuda: release_cuda_memory()`.

**Writer lifecycle to replace with `ExitStack` + two-phase publish** (`:171-212`): today it is `with FeatureCacheWriter(...) as writer: ... entry = writer.commit(runtime)`. Multi version: `with ExitStack() as stack: writers = [stack.enter_context(FeatureCacheWriter(...)) for each missing]`; loop; `finalize(runtime_i)` for all; then `publish()` in input order.

**OOM split to reuse unchanged per encoder** (`:221-247`), signature `_encode_resilient(encoder, batch, autocast_dtype, config, stats)`; note it recurses on halves and `.cpu()`s them, and raises `ExtractionOOMError`.

**Software versions to extend** (`:250-269`): add lazy `importlib.metadata.version` for `timm`/`safetensors` in the same dict, wrapped to return `None` on `PackageNotFoundError`.

**Delegation (D-25):** at the top of `extract_features` after the stale/empty checks, `if encoder.preprocessing.resize_backend == "torch": return extract_features_multi(..., encoders=[encoder], ...)[0]`.

**Precision per encoder** (`resolve_precision` at `:136` -> `src/ai/wsi_ai/runtime/device.py:129`): returns `(autocast_dtype, label)`; for `spec.auto_precision` pass that string instead of `config.precision` when `config.precision == "auto"` and the device is CUDA.

**Test double to reuse:** `CountingEncoder` (`src/ai/tests/test_feature_cache_and_extraction.py:57-76`) with `fail_after` / `oom_above` to test "one encoder fails -> nothing published" and "OOM split per encoder". `make_tiny_encoder` is the synthetic encoder; give it a torch-backend preprocessing config for multi tests. `CPU_CFG` (`:33`) is the test config.

---

### `src/ai/wsi_ai/features/feature_store.py` (store)

**`FeatureCacheWriter.commit`** (`:392-427`) is split at the `atomic_publish_dir` call:
```python
(self.tmp_dir / FEATURE_MANIFEST).write_text(json.dumps(manifest, indent=2))   # end of finalize()
atomic_publish_dir(self.tmp_dir, self.final_dir)                                # start of publish()
self._committed = True
self._lock.release()
return open_feature_cache(self.final_dir, expected_identity=self.identity,
                          expected_patch_count=self.manifest.patch_count, expected_dim=self.embedding_dim)
```
`commit(runtime)` stays as `finalize(runtime); return publish()`. Keep `abort()` semantics (`:429-444`): `__exit__` aborts when `exc_type` is set or `not self._committed`, so a finalized-but-unpublished writer is still aborted correctly (it removes `tmp_dir`); preserve that by not setting `_committed` in `finalize`.

**`feature_job_key`:** place next to `FEATURE_ID_PATTERN` (`:55`) and `FeatureCacheIdentity.feature_id` (`:81-83`). Torch-free; the module already imports only stdlib/numpy/h5py lazily.

**Busy-lock error:** `FeatureCacheBusyError` (`:63-64`) is raised by `open()` through `_FileLock`; the multi path must abort all writers already opened (the `ExitStack` handles it).

---

### `src/ai/wsi_ai/features/weights.py` (CLI)

**Analog:** itself (`:197-244`).

CLI skeleton to extend (`:225-240`): `argparse` with `sub = parser.add_subparsers(dest="command", required=True)`; `--encoder` uses `choices=sorted(ENCODER_SPECS)` (so an unknown encoder exits 2 via argparse already); `main(argv) -> int`. Add `--accept-license` to `download`, a new `accept` subparser, and extend the `status` dict.

Existing `download()` raises `SystemExit(msg)` on failure (exit code 1 with message); D-14 wants explicit exit codes 1/2/3, so convert to returning ints from `main` (as `main` already returns `int`) and `print(..., file=sys.stderr)`.

Download primitive (`:214-216`):
```python
torch.hub.download_url_to_file(spec.weights_url, str(target), hash_prefix=spec.weights_sha256_prefix, progress=True)
```
Keep `import torch` inside `download()` (`:198`) so `status`/`accept` stay torch-free (module top currently imports only stdlib + `encoder_specs`).

Atomic-write precedent for `LICENSE_ACCEPTED.json`: `src/ai/wsi_ai/datasets/cohort_batch.py:607-617` (`_atomic_write`: tmp file named `f"{path.name}.tmp{os.getpid()}"`, write, flush, `os.fsync`, `os.replace`, unlink tmp in `finally`).

Test precedents for weights tests: `src/ai/tests/test_encoder_and_dataset.py:65-77` (missing weights, corrupt weights fail checksum using `tmp_path / spec.encoder_id / spec.weights_filename`). For a test that never touches the network, monkeypatch `torch.hub.download_url_to_file` and assert it is not called when the licence flag is missing.

---

### `src/ai/wsi_ai/workers/analysis_worker.py` (worker)

**Analog:** itself, `run_feature_extraction_job` (`:60-104`). Heavy imports are lazy inside the function (`:61-69`); keep that. Current core:
```python
config = FeatureExtractionConfig(**spec["extraction"])
device = resolve_device(config.device)
progress("loading_encoder", 0, manifest.patch_count)
encoder = load_encoder(EncoderConfig(spec["encoder_id"], Path(spec["encoder_weights_dir"])), device)
try:
    outcome = extract_features(...)
finally:
    del encoder
```
New flow: ids = `spec.get("encoder_ids") or [spec["encoder_id"]]`; torch-free availability + identities via `encoder_availability` / `FeatureCacheIdentity.build` (same calls as `analysis_service.py:202-217`); cache-hit short-circuit; `DeviceUnavailableError` (from `wsi_ai.runtime.device`, already imported in `classify_error` `:146`) when `config.device == "auto"` and CUDA unavailable and any missing encoder is timm; then `resolve_device`, load only the missing encoders, `extract_features_multi`, and `del encoders; release_cuda_memory()` in `finally`. Do not add a lease/headroom call (see audit fact 1).

Result shape: keep the legacy keys exactly (`:96-104`) and add `feature_ids, encoder_ids, cache_hits, embedding_dims`.

Stale-weights check: only when `"feature_ids" in spec`.

**Test analogs:** `src/ai/tests/test_worker.py:22-33` (`extraction_spec` helper has no `feature_ids`; must keep passing) and `src/ai/tests/test_worker_gpu_arbitration.py:21-47` (`_claim`, `monkeypatch.setattr(analysis_worker, "run_job", runner)`, run via `analysis_worker.main(["--db", ..., "--job-id", ...])`). `classify_error` test style: `:124`.

---

### `src/ai/wsi_ai/workers/job_store.py` + `src/backend/app/services/job_service.py` (store/service, CRUD)

**Analog:** `JobStore.latest` (`job_store.py:200-206`):
```python
"SELECT * FROM jobs WHERE dedup_key = ? ORDER BY created_at DESC, rowid DESC LIMIT 1", (dedup_key,)
```
Add `latest_containing(token, *, job_type)` with the D-32 SQL using the same connection/row-conversion idiom as `latest` (copy its `with self._conn() ...` context and `_to_record` call; read `:195-210` when implementing). `JobService.latest_for_feature` mirrors `JobService.latest` (`job_service.py:115-116`) as a one-line delegate. The dedup index is `idx_jobs_dedup ON jobs (dedup_key, status)` (`job_store.py:56`), which `submit` uses for `dedup_key = ?` (`:171`); joined keys still match exactly for identical sets.

Test analog: `src/ai/tests/test_worker.py` `TestJobStore.test_lifecycle` (`:36-60`) for submit/dedup/latest.

---

### `src/ai/wsi_ai/datasets/cohort_batch.py` (torch-free utility)

**Analog functions:** `select_pilot` (`:131`) for selection with `ValueError` on bad input and deterministic tie-breaks; `write_cohort_extractions` (`:632`) + `_atomic_write` (`:607`) for registry writing with sidecar sha; `assert_public_json` (`:113-121`) for the committed profile; `classify_failure` (`:274-282`) for class-name-based classification.

Failure-code extension (`:229-243`, `:246-255`): `FAILURE_CODES` is a tuple of the eleven D-07 codes; `_FOREIGN_CLASS_CODES` maps exception class names over the MRO "never the message, never an import". Add:
```python
"EncoderUnavailableError": "encoder_unavailable",
"UnsupportedPreprocessingError": "encoder_unavailable",
"DeviceUnavailableError": "device_unavailable",
"GpuBusyError": "gpu_busy",
```
plus `manifest_missing` and `manifest_mismatch` as `PrepareCheckError` subclasses with `.code` (pattern: `SlideMissingError` etc. at `:202-226`). Check `test_cohort_batch.py:289-340` (`test_classify_failure_codes`, `test_foreign_exception_class_names_exist_in_their_modules`, `test_replaceable_codes_match_phase6_map`); the "foreign names exist in their modules" test will require the new class names to exist in `wsi_ai.features.encoder`, `wsi_ai.runtime.device` and `wsi_ai.runtime.gpu_lease`, and `REPLACEABLE_CODES`/`NOT_REPLACEABLE_PREPARE_CODES` (used by `route_failure`, `:285-293`) must be made to classify the new codes or the "route" test will fail; read those tests before editing `FAILURE_CODES`.

`verify_cohort_features` must stay torch-free; `open_feature_cache` (in `feature_store.py`) imports h5py lazily, so it is allowed here. Guard test: `test_cohort_batch.py:261-269` plus `src/ai/tests/test_datasets_torch_free.py:1-25` (whitelist of modules that must stay stdlib-only).

Synthetic-row builders to mimic in tests: `_qc_rows()` (`test_cohort_batch.py:34`, `slide_{n:016x}` ids, fields `qc_status`, `split`, ...) and `_extractions_report()` (`:491`).

**Registry write pattern (copy for `cohort_features_v1.json`):** `write_cohort_extractions(report, out, *, prepare_report_sha256)` writes canonical JSON atomically plus a `.sha256` sidecar after `assert_public_payload_clean` (registry profile); test analog `test_write_cohort_extractions_canonical_no_paths_no_labels` (`:518`) and `test_write_cohort_extractions_refuses_leaking_payload` (`:558`).

---

### `src/backend/app/schemas/analysis.py` (schema)

**Analog:** itself. Pydantic v2 models with defaults:
```python
class FeatureExtractionRequest(ExtractionOverrides):          # :102-104
    extraction_id: str = Field(pattern=EXTRACTION_ID_REGEX)
    encoder_id: str = "resnet50_trunc_imagenet"
```
Add `encoder_ids: list[str] | None = Field(default=None, min_length=1, max_length=4)` plus a `@model_validator(mode="after")` that checks `"encoder_id" in self.model_fields_set` (reject both) and unique/pattern items. `EncoderInfo` (`:47-57`) and `ModelInfo` (`:60-72`) gain the new optional fields (`ModelInfo` uses `Field(default_factory=list)` for lists, `:67`; use the same for `encoder_ids`). The `FeatureStatusResponse` and `FeatureCacheInfo` are around `:119-135`; read before editing.

Error mapping reference: `app/errors.py:99-101` (`unknown_encoder` 422), `:104-106` (`encoder_unavailable` 409).

---

### `src/backend/app/services/analysis_service.py` (service)

**Analog:** itself.

`_encoder` (`:191-199`) is the per-id validator to loop over:
```python
spec = get_encoder_spec(encoder_id)           # AiUnknownEncoderError -> UnknownEncoderError
avail = encoder_availability(spec, self.encoder_weights_dir)
if not avail["available"]: raise EncoderUnavailableError(avail["reason"])
return spec, avail["weights_sha256"]
```
`_identity` (`:201-209`) builds the `FeatureCacheIdentity`. `submit_feature_extraction` (`:224-247`): the single-id version is the base; its job spec (`:238-247`) keys are `slide_id, slide_path, expected_slide_version, extraction_dir, encoder_id, encoder_weights_dir, processed_dir, extraction`. Add `encoder_ids`, `feature_ids` (missing only, same order), and keep `encoder_id == encoder_ids[0]`. Dedup key: `feature_job_key(missing_feature_ids)` in the `self.jobs.submit(JOB_FEATURE_EXTRACTION, slide_id, <key>, spec)` call (3rd positional arg, currently `feature_id`).

`get_feature` (`:249-267`): the job fallback today is `job = self.jobs.latest(feature_id); if job is None or job.slide_id != slide_id: raise FeatureNotFoundError(...)`, then reads `job.spec["encoder_id"]`. Replace with `latest_for_feature` and the index lookup from D-32.

`submit_prediction` (`:270-311`): the guard goes right after `contract = ...load_contract(...)` and the `check_patch_compatibility` block, raising `IncompatibleModelError(...)` (already imported/used at `:296-300`). Use `contract.encoders` or the checkpoint accessor identified in D-01; `contract.encoder` (`:292` use) is part 0.

The service must stay torch-free; test analog `src/backend/tests/test_analysis_api.py:454` (`test_api_process_does_not_import_torch`). Existing `TestUnavailableStates` tests (`:97-165`) are the pattern for new validation tests (`test_request_validation` at `:144` is parametrised on bodies).

---

### `src/frontend/src/services/api.ts` + `src/frontend/src/features/analysis/AnalysisPanel.tsx`

**`api.ts` analog:** `EncoderInfo` interface (`:272-283`) already uses optional fields (`unavailable_reason?: string | null;`); add new fields the same way (all optional, D-31). `startFeatureExtraction` is at `:404-409`; extend its argument type with `encoder_ids?: string[]`.

**`AnalysisPanel.tsx`:** `:83` `const encoder = status?.encoders[0] ?? null;` is the single point to replace (note: today the file has `?? null`). `featureCache` lookup at `:90-94` (matches on `extraction_id` and `encoder_id`). `selectedModel` derives at `:88`; `requiredEncoderIds` must be computed after it. Existing testids to keep: `analysis-encoder-unavailable` (`:223`), `analysis-features-ready`, `analysis-features-missing`, `analysis-extract-features`, `analysis-model-unavailable` (`:259`). Row testid conventions: `data-testid="analysis-..."`.

Test analog: `AnalysisPanel.test.tsx:98-101` asserts the exact `{extraction_id, encoder_id}` request body; fixtures at `:8-19` and `:135-136` must not change.

---

### `experiments/prepare_features.py` (CLI, batch)

**Analog:** itself.

Exit constants (`:104-109`): add `EXIT_MISSING_FEATURES = 6`.
`CliError(code, kind, message)` (`:115`) is how config errors exit; every precondition failure in the new flags should be `raise CliError(EXIT_CONFIG, "precondition_missing", "...07-01...")` / `CliError(EXIT_INTEGRITY, ...)`.

Per-slide row builder `process_slide` (`:353-421`): swap lines `:401-404` (`extract_features(... encoder=encoder ...)`) for `extract_features_multi(... encoders=encoders ...)`; the row currently has scalar `feature_id`, `feature_cache_hit`, and runtime-derived keys (`:407-415`); add `feature_ids`, `cache_hits`, per-encoder `encode_seconds`. The `except Exception` block (`:416-420`) with `classify_failure` + `redact_error` is the failure-row precedent; do not add raw text.

Manifest id computation to reuse without writing: `prepare_manifest` (`:125-180`); read it before implementing `--extractions-in` so the verify path uses the same arguments but never persists.

Encoder loading in the GPU session (`:797-813`): `encoder = load_encoder(EncoderConfig(args.encoder_id, ctx.weights), device)`; becomes a list comprehension over `args.encoder_ids`. Keep the CPU-fallback refusal block (`:803-812`).

Atomic JSON writes: `_write_json_atomic(path, payload)` (`:422-436`; canonical, sorted keys, fsync). Use it for `cohort_features_v1.json`, `failures.json`, `verify_report.json`.

`--encoder-id` today is `ap.add_argument("--encoder-id", default=DEFAULT_ENCODER_ID)` (`:187`); change to `action="append", default=None` and fill after parse in `_validate_flags` (`:233`), the single flag-validation function (raise `CliError(EXIT_CONFIG, ...)` for duplicates, and for `--verify-only` with `--gpu-lease on`).

GPU-session wrapper to NOT duplicate: `:797-802`. `--verify-only` must return before `_extract_rows`.

---

### `experiments/benchmarks/benchmark_feature_extraction.py` (CLI/benchmark)

**Analog:** itself plus Phase 7 benchmark writer `_pilot_benchmark` / `_write_benchmark` in `experiments/prepare_features.py:762-783` (the committed-JSON profile with leak check: `EXIT_LEAK`/`benchmark_leak` is the precedent for D-41's "finding writes nothing"; the D-41 text says exit 3 but the Phase 7 writer uses `EXIT_LEAK = 4`; reconcile in 08-03/08-01 audit). Also `build_pilot_benchmark` in `cohort_batch.py:396` for the honesty-level + `inputs[]` shape and `HONESTY_LEVELS` (`:48`).

`main` (`:120-142`) is the GPU-order template:
```python
try: validate_lease_mode(args.gpu_lease, args.device)
except GpuLeaseConfigError as exc: print(str(exc), file=sys.stderr); return 2
try:
    with gpu_session(device=args.device, mode=args.gpu_lease, holder_kind="cli",
                     holder_id=f"benchmark:{os.getpid()}", purpose="benchmark", wait_s=args.lease_wait_s,
                     ollama_host=args.ollama_host, min_free_bytes=int(args.min_free_vram_gib * 1024**3)) as session:
        code = _run(args)
except GpuBusyError as exc:
    print(json.dumps({"error": "gpu_busy", "reason": exc.reason, "message": str(exc)}), file=sys.stderr)
    return GPU_BUSY_EXIT_CODE
```
Select the slide (`--auto-select`) before entering `gpu_session`; keep resolved paths on stdout only through `resolved_paths_summary(...)` (`:139-140`).

Throughput helpers to generalise: `read_throughput` (`:54-63`, uses `ManifestPatchDataset(...)` and `DataLoader`; use `raw=True` for the multi mode) and `encode_throughput` (`:66-98`; warm-up batch excluded from timing, `torch.cuda.synchronize()` around the timed region, `reset_peak_memory_stats`). Hard-coded `DEFAULT_ENCODER_ID` sites: `:68`, `:149`, `:156`, `:185`. Note `"slide": args.slide.name` is at `:151` (not `:108`); the slide file name must not be written to the committed JSON.

Sidecar write: `assert_run_dir_allowed` (`wsi_ai.runtime.paths:180`) and `experiments_runs_dir()` (`:162`); canonical JSON via the `_write_json_atomic` idiom.

Privacy helpers: `privacy.artifact_ref(name, sha256)` (`privacy.py:291`), `assert_committed_json_clean` (`:339`), `assert_public_payload_clean` (`:270`; defaults `forbid_internal_ids=False`).

nvidia-smi sampling precedent: `_gpu_idle_snapshot` in `experiments/prepare_features.py:707-718` (reuse or import; it is a private helper, so move it into a shared module or call it via the module).

---

### Tests (new)

**Synthetic extraction tests:** `src/ai/tests/test_feature_cache_and_extraction.py` (fixtures `manifest`, `slide_path` come from `src/ai/tests/conftest.py`; read its fixtures before writing). Patterns: `run(...)` helper (`:45-54`), `identity_for(...)` (`:36-42`) with `encoder_weights_sha256="synthetic-test-weights"`.

**Fingerprint pins:** put the `527fffca099d25b1` and `9762f2843cec838d` assertions in a new `test_encoder_specs_dual_path.py`, modelled on `TestIdentity` (`test_feature_cache_and_extraction.py:79`).

**Golden test:** `WSI_TEST_WRITE_GOLDEN=1` write-once pattern (no existing analog in the repo; `confidence_format_cases.json` in `src/ai/tests/fixtures/` is the only JSON-golden precedent, create `src/ai/tests/data/`). Real-weights tests should use `requires_real_encoder` / `REAL_ENCODER_WEIGHTS_DIR` / `requires_cuda` from `src/ai/tests/conftest.py` (imported at `test_encoder_and_dataset.py:9`). Check that conftest for how real-weights skipping is wired before writing timm-weight tests; timm-weight tests need a synthetic safetensors fixture (`safetensors.torch.save_file`) of a randomly initialised `timm.create_model(..., pretrained=False)` to avoid needing the 114 MB file in CI.

**Dead-host Ollama fixture (D-48):** `FakeOllama` (`src/ai/tests/fake_ollama.py`) and `monkeypatch.setenv("WSI_OLLAMA_HOST", fake.url)` (`test_worker_gpu_arbitration.py:49-62`); check the conftests for an autouse `WSI_OLLAMA_HOST=http://127.0.0.1:9` before adding one.

## Shared Patterns

### Torch-free boundary (API/FastAPI process)
**Source:** `src/ai/tests/test_cohort_batch.py:261-269`, `src/backend/tests/test_analysis_api.py:454`
**Apply to:** `encoder_specs.py`, `feature_store.py`, `weights.py` (module top level), `cohort_batch.py`, `analysis_service.py`, `schemas/analysis.py`, `job_store.py`.
```python
code = ("import sys, wsi_ai.datasets.cohort_batch;"
        "assert 'torch' not in sys.modules, 'torch imported';"
        "assert 'openslide' not in sys.modules, 'openslide imported'")
done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
assert done.returncode == 0, done.stderr
```
Add `timm` to the asserted-absent list for the new torch-free modules (`HEAVY = ("torch", "timm", ...)` already exists in `test_datasets_torch_free.py:21`).

### Atomic JSON/registry write
**Source:** `experiments/prepare_features.py:422-436` (`_write_json_atomic`) and `src/ai/wsi_ai/datasets/cohort_batch.py:607-617`
**Apply to:** `cohort_features_v1.json`, `failures.json`, `verify_report.json`, benchmark sidecar and committed benchmark, `LICENSE_ACCEPTED.json`.
```python
tmp = path.with_name(f"{path.name}.tmp{os.getpid()}")
try:
    with open(tmp, "wb") as handle:
        handle.write(data); handle.flush(); os.fsync(handle.fileno())
    os.replace(tmp, path)
finally:
    if tmp.exists(): tmp.unlink()
```

### Two privacy profiles
**Source:** `src/ai/wsi_ai/privacy.py:270` (`assert_public_payload_clean(obj, *, url_fields=(), forbid_internal_ids=False)`), `:339` (`assert_committed_json_clean`), `:291` (`artifact_ref`), and the delegate `cohort_batch.assert_public_json` (`:113-121`, which round-trips through `json.loads(json.dumps(obj))` first).
**Apply to:** registries/sidecars -> `assert_public_payload_clean` (internal ids allowed); committed benchmark JSON -> `assert_committed_json_clean`.

### GPU session and exit code 5
**Source:** `src/ai/wsi_ai/runtime/gpu_session.py:94-151` (`gpu_session`), `:46` (`GPU_BUSY_EXIT_CODE`), usage at `benchmark_feature_extraction.py:120-142` and `prepare_features.py:797-802`
**Apply to:** benchmark, prepare_features (already wired); worker (already wired in `main()`); `--verify-only` must not enter it.
```python
except GpuBusyError as exc:  # never fall back to CPU
    print(json.dumps({"error": "gpu_busy", "reason": exc.reason, "message": str(exc)}), file=sys.stderr)
    return GPU_BUSY_EXIT_CODE
```

### Failure rows without raw text
**Source:** `prepare_features.py:416-420` + `cohort_batch.classify_failure` (`:274`) + `redact_error` (`:300`)
**Apply to:** per-slide report rows, `failures.json` rows (these carry `error_code` and `missing_encoder_ids` only, no message).

### Cache-identity safety
**Source:** `feature_store.py:66-105` (`FeatureCacheIdentity`) and `PreprocessingConfig.fingerprint` (`encoder_specs.py:55-57`)
**Apply to:** every change to `PreprocessingConfig`/`EncoderSpec`. Tests must assert the resnet fingerprint and the CMU-1 `feat_4f087f39734f8c14` stay unchanged.

### Progress callbacks
**Source:** `ThrottledProgress` (`analysis_worker.py:34-49`; emits when stage changes, `done >= total` or interval elapsed) and call shape `progress("feature_extraction", done, total)` (`extractor.py:175,187`). Stages `loading_encoder`, `feature_extraction`, `cache_hit` all in patch units.

## No Analog Found

| File / piece | Role | Data Flow | Reason |
|---|---|---|---|
| `TimmPooledBackbone` / timm offline load | model builder | transform | No timm usage in `src/` yet; use `experiments/benchmarks/timm_encoders.json` (SPK-03 output) and the SPK-03 spike under `experiments/spikes/` plus RESEARCH.md code examples for the exact `create_model(..., pretrained_cfg_overlay={"file": ...})` call. |
| `encoder_golden.json` write-once golden mechanism | test fixture | file-I/O | No env-flag golden writer exists; only static JSON fixtures. |
| `urllib` streaming downloader (conditional, D-17) | utility | streaming | No stdlib streamed-sha256 downloader exists; closest is `gpu_lease.py:255` (`_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))`) for urllib usage style, and `datasets/download.py` (Phase 6) for resumable download with checksum; read it before writing. |
| D-49 memory sampler (`system_mem_available_min_mib`, `process_tree_peak_pss_mib`, `swap_used_delta_mib`) | benchmark utility | sampling | Not found in `src/` or `experiments/`; grep for `PSS`/`MemAvailable` returned nothing in the files examined. New code (read `/proc/meminfo`, `/proc/<pid>/smaps_rollup`); the planner should place it in a shared helper importable by the benchmark and `prepare_features.py` report. |
| Thermal loop (`--thermal-minutes`) | benchmark | periodic sampling | Only `_gpu_idle_snapshot` (`prepare_features.py:707-718`) for the `nvidia-smi` call idiom; the loop is new. |

## Metadata

**Analog search scope:** `src/ai/wsi_ai/{features,workers,runtime,datasets,models}`, `src/ai/tests`, `src/backend/app/{services,schemas}`, `src/backend/tests`, `src/frontend/src/{services,features/analysis}`, `experiments/` (prepare_features, benchmarks).
**Files scanned/read:** about 25 (large ones read by targeted ranges; `cohort_batch.py`, `prepare_features.py`, `paths.py`, `privacy.py`, `committed_artifact_shapes.py` were grepped for symbols and only the cited ranges were read).
**Not read (planner should open before implementing):** `src/ai/tests/conftest.py`, `src/ai/wsi_ai/models/checkpoint.py`, `src/ai/wsi_ai/runtime/device.py` (`resolve_precision`), `src/backend/app/errors.py`, `FeatureStatusResponse` definition, `AnalysisPanel.test.tsx`, `experiments/spikes/` (SPK-03), the second halves of 08-CONTEXT.md (from D-43 on, lines 381-1074) and 08-RESEARCH.md (lines 397-1031), which this mapping did not consume beyond D-45.
**Pattern extraction date:** 2026-10-17
