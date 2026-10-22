---
phase: 08-dual-path-encoders-cohort-features
reviewed: 2026-10-18T00:00:00Z
depth: standard
files_reviewed: 52
files_reviewed_list:
  - AGENTS.md
  - docs/ARCHITECTURE.md
  - docs/DECISIONS.md
  - docs/DEV_GUIDE.md
  - docs/phase8-report.md
  - docs/TODO.md
  - experiments/benchmarks/benchmark_feature_extraction.py
  - experiments/benchmarks/phase8_multi_encoder_cmu1.json
  - experiments/benchmarks/phase8_multi_encoder_tcga40x.json
  - experiments/prepare_features.py
  - experiments/README.md
  - experiments/tests/test_benchmark_json_hygiene.py
  - experiments/tests/test_benchmark_multi.py
  - experiments/tests/test_prepare_features_multi.py
  - experiments/tests/test_refit_register.py
  - README.md
  - src/ai/pyproject.toml
  - src/ai/tests/conftest.py
  - src/ai/tests/data/encoder_golden.json
  - src/ai/tests/fixtures/committed_artifact_shapes.py
  - src/ai/tests/test_cohort_batch.py
  - src/ai/tests/test_encoder_specs_dual.py
  - src/ai/tests/test_features_import_guard.py
  - src/ai/tests/test_multi_encoder_benchmark.py
  - src/ai/tests/test_multi_encoder_extraction.py
  - src/ai/tests/test_runtime_memory.py
  - src/ai/tests/test_timm_encoders.py
  - src/ai/tests/test_worker.py
  - src/ai/wsi_ai/datasets/cohort_batch.py
  - src/ai/wsi_ai/features/encoder.py
  - src/ai/wsi_ai/features/encoder_specs.py
  - src/ai/wsi_ai/features/extractor.py
  - src/ai/wsi_ai/features/feature_store.py
  - src/ai/wsi_ai/features/multi_encoder_benchmark.py
  - src/ai/wsi_ai/features/patch_dataset.py
  - src/ai/wsi_ai/features/timm_backbones.py
  - src/ai/wsi_ai/features/weights.py
  - src/ai/wsi_ai/runtime/memory.py
  - src/ai/wsi_ai/workers/analysis_worker.py
  - src/ai/wsi_ai/workers/job_store.py
  - src/backend/app/schemas/analysis.py
  - src/backend/app/services/analysis_service.py
  - src/backend/app/services/job_service.py
  - src/backend/tests/test_analysis_api.py
  - src/backend/tests/test_multi_encoder_api.py
  - src/backend/tests/test_phase3_real_svs.py
  - src/backend/tests/test_tcga_redaction.py
  - src/frontend/src/features/analysis/AnalysisPanel.test.tsx
  - src/frontend/src/features/analysis/AnalysisPanel.tsx
  - src/frontend/src/services/api.ts
findings:
  critical: 1
  warning: 8
  info: 9
  total: 18
status: issues_found
---

# Phase 8: Code Review Report

**Reviewed:** 2026-10-18
**Depth:** standard
**Files Reviewed:** 52
**Status:** issues_found

## Summary

Source files were read in full (encoder specs, loader, timm builder, weights CLI, extractor, feature store, memory
sampler, worker, job store, backend schema/service, cohort batch, prepare_features, benchmark CLI and its artifact
writer, AnalysisPanel and api.ts). The two committed benchmark JSONs and `encoder_golden.json` were skimmed for
privacy and shape: no barcode, GDC UUID, `.svs` name, absolute path or internal `slide_`/`ext_`/`feat_` id is
present, and the numbers quoted in `docs/phase8-report.md` match the JSON (CMU-1 and TCGA tables, thermal block,
D-43 inputs, projected 3.23 h). Test counts in AGENTS.md match a `--collect-only` run (ai 1587 = 1586 + 1 skip,
backend 196, experiments 475). The Phase 8 targeted tests, the backend multi-encoder, redaction and hygiene tests
all pass. `ruff` with F/E9/B/BLE/UP reports no unused imports or undefined names.

The API/worker/feature-store core is sound: licence gating is enforced in `encoder_availability` and therefore
on every load path, the FastAPI process stays torch/timm-free, SQL is parameterised, ids are validated before any
path is built, and GPU consumers go through `gpu_session`. The defects found are concentrated in the benchmark
honesty labelling, the D-43 rule inputs, the memory sampler's fail-open behaviour, CLI error mapping and a few
documented-guarantee mismatches.

## Critical Issues

### CR-01: Benchmark honesty label ignores the slide and the device; default output is the committed CMU-1 evidence file

**File:** `experiments/benchmarks/benchmark_feature_extraction.py:1183-1192, 1297` (also `732-733`, `755-757`)
**Issue:** `honesty_level()` returns `REAL-VERIFIED` whenever every encoder's weights match the catalogue pin; it
never looks at the slide or the device. `_prepare_multi` hard-codes `role=CMU1_ROLE` for *any* `--slide`, and the
default `--output` for `--multi` is `experiments/benchmarks/phase8_multi_encoder_cmu1.json` (the committed file).
So `--multi --slide <any synthetic or ad hoc TIFF> --manifest ...` (explicitly allowed by the module docstring:
"or any ad hoc slide") with real weights produces a payload labelled `REAL-VERIFIED`, role `cmu1`, passes the
T-08-15 gate in `write_benchmark_artifacts` (that gate only fires for non-`REAL-VERIFIED`), and silently overwrites
the committed CMU-1 measurement. A `--device cpu` run is likewise labelled `REAL-VERIFIED` and carries the same
`comparison_to_research` block. The tests only cover synthetic *weights* (`test_benchmark_multi.py:347-363`), not
this combination. This violates the project rule that synthetic results are never reported as performance, and it
is a data-loss path for committed evidence.
**Fix:**
```python
# only the CMU-1 reference slide (pinned slide_id) or an --auto-select cohort pick may be REAL-VERIFIED
def honesty_level(encoders, weights_dir, *, slide_is_real: bool, device_is_cuda: bool) -> str:
    if not (slide_is_real and device_is_cuda):
        return "SYNTHETIC-TESTED"
    ...  # existing weight checks

# _prepare_multi: derive role from the slide identity (compute_slide_id == the pinned CMU-1 id), else refuse
# a default --output inside experiments/benchmarks for an unrecognised slide (require an explicit --output).
```

## Warnings

### WR-01: `cohort_parameters` evaluates only the first dual config per worker count, but the docstring says "some"/"every"

**File:** `src/ai/wsi_ai/features/multi_encoder_benchmark.py:278-289, 309-331`
**Issue:** `_dual_config` returns the first config with a matching `num_workers`. `--batch-sizes 16,32` (accepted
together with `--auto-select`, `benchmark_feature_extraction.py:705,719`) produces several dual configs per worker
count; the D-43 rule then silently reads whichever came first, while the docstring promises "some dual config at 2
workers" and "every dual config at 4 workers". The committed run used a single batch size, so the committed rule
outcome is unaffected, but the function does not implement what it documents and the cohort run uses batch 32.
**Fix:** Either reject more than one batch size in `--auto-select`, or make `_dual_config` return all matches and
apply `any()` (wait share at 2 workers) and `all()` (memory limits at 4 workers) over them; additionally require
`batch_size == 32` (the cohort run's batch size) or record which batch size the rule used.

### WR-02: `--verify-only` without `--split-file` writes a registry with `cv_split_sha256: null`

**File:** `experiments/prepare_features.py:726, 1298-1301`
**Issue:** `cv_split_sha256` is `None` when `--split-file` is absent, and `verify_cohort_features` (typed `str`) stores
it unchecked in `cohort_features_v1.json`, the file Phase 9 plan 09-03 reads as the N/N coverage proof. The registry
then claims coverage with no frozen-split binding, and no test covers this flag combination
(`test_prepare_features_multi.py` only exercises `--verify-only` with `--split-file`).
**Fix:** In `_validate_phase8_flags`, require `--split-file` with `--verify-only` (exit 2), or make
`verify_cohort_features` raise `ValueError` when `cv_split_sha256` is not a 64-hex string.

### WR-03: Memory sampler fails open: unreadable `/proc` values become `0.0`, and a test locks that in

**File:** `src/ai/wsi_ai/runtime/memory.py:108-115, 62-63`; `src/ai/tests/test_runtime_memory.py:124-128`
**Issue:** `_sum_kib` swallows `FileNotFoundError`/`PermissionError`/`ProcessLookupError` per pid and returns 0 when
every pid failed, so a kernel without `smaps_rollup` (or a restricted `/proc`) yields `process_tree_peak_pss_mib ==
0.0`, not `None`. `cohort_parameters` documents "a missing or non-numeric value fails closed to 2 workers"
(`multi_encoder_benchmark.py:310-315`), but `_memory_ok_w4` treats `0.0 <= 3584` as passing, so missing PSS data would
select 4 workers. The test asserts exactly this `0.0`.
**Fix:** Track whether at least one pid was read successfully; report `None` for RSS/PSS when none was, and change the
test to expect `None`:
```python
def _sum_kib(reader, pids):
    total, seen = 0, False
    for pid in pids:
        try:
            total += reader(pid); seen = True
        except _VANISHED:
            continue
    return total if seen else None
```

### WR-04: `prepare_features` leaks `DeviceUnavailableError` as a traceback with exit 1

**File:** `experiments/prepare_features.py:1138, 1451-1453`
**Issue:** `resolve_device(args.device)` inside `_extract_rows` is not wrapped. `--device cuda` (or `cuda:N`) on a host
without that device, or an unknown device string, raises `DeviceUnavailableError`, which `main()` does not catch
(only `CliError` and `GpuBusyError`). The result is an unstructured traceback and exit status 1, which the shared exit
table reserves for "at least one slide failed"; the "one stderr JSON object per non-zero exit" convention is broken.
`_load_encoders` already maps the same exception class for encoder loading, so the intent was clearly there. The
benchmark CLI wraps it (`measure_multi`, line 1209).
**Fix:**
```python
try:
    device = resolve_device(args.device)
except DeviceUnavailableError as exc:
    raise CliError(EXIT_CONFIG, "device_unavailable", str(exc)) from None
```

### WR-05: "All-or-nothing publish" is documented but the publish loop is not atomic

**File:** `src/ai/wsi_ai/features/extractor.py:269-274, 456-457`; `src/ai/wsi_ai/features/feature_store.py:454-468`; `AGENTS.md` ("all-or-nothing publish")
**Issue:** `extract_features_multi` states "a pass either publishes every missing cache or none". `finalize()` for all
writers is indeed done first, but `publish()` is a sequence of renames: if the second `publish()` (or its
`open_feature_cache` verification) raises, the first cache is already visible and `_committed`, and the job reports
failure. `FeatureCacheWriter`'s own docstring admits this ("A crash between two publish() calls leaves complete,
independently valid caches"), so the two docs contradict each other and the user-facing guarantee is overstated.
**Fix:** Reword the extractor docstring and AGENTS.md to "all caches are finalised before any is published; a crash
or error between publishes can leave a subset, which is individually valid and is reused on rerun", or make
`publish()` failures roll back already-published caches.

### WR-06: Benchmark spawns `nvidia-smi` twice a second inside the measured region

**File:** `experiments/benchmarks/benchmark_feature_extraction.py:275-284, 982, 1073, 1133`
**Issue:** `gpu_memory_used_mib` runs `subprocess.run(["nvidia-smi", ...])` from the sampler thread every 0.5 s while
`patches_per_second` and `read_wait_share` are being timed. On a 16-thread laptop CPU that is also decoding JPEG/J2K in
DataLoader workers, the extra process spawns perturb exactly the quantities that drive the D-43 worker decision and the
committed numbers. `prepare_features` uses the cheap `torch.cuda.mem_get_info()` probe instead, so the two tools sample
differently.
**Fix:** Use `torch.cuda.mem_get_info()` (as `prepare_features._gpu_probe` does) or sample at a much lower rate and
outside the timed span; record the probe kind next to `gpu_used_peak_mib`.

### WR-07: UI enables "Run prediction" for multi-encoder models the API will always refuse

**File:** `src/frontend/src/features/analysis/AnalysisPanel.tsx` (the `disabled={... !encodersReady ...}` on the predict button, around line 318); `src/backend/app/services/analysis_service.py:341-342`
**Issue:** `requiredEncoderIds` now follows `selectedModel.encoder_ids`, and `encodersReady` only checks weights. For a
model with two or more encoders the button is enabled, the click POSTs, and `submit_prediction` raises
`IncompatibleModelError("Multi-encoder inference is not available in this version.")`, so the user always lands on an
error banner after extracting features.
**Fix:** `const multiEncoderModel = requiredEncoderIds.length > 1;` disable the button (and show the same message) when
true, until Phase 9 removes the guard.

### WR-08: Import-guard test silently skips a removed or renamed module

**File:** `src/ai/tests/test_features_import_guard.py:75-78`
**Issue:** `if not _module_exists(module): pytest.skip("... does not exist yet")` turns a renamed or deleted torch-free
module into a skip, so the "FastAPI must not import torch" guard degrades without any failing test. Every listed module
exists today.
**Fix:** Drop the skip and let `importlib.import_module` fail, or assert `_module_exists(module)`.

## Info

### IN-01: Unused constants and a duplicated constant with a different type

**File:** `src/ai/wsi_ai/datasets/cohort_batch.py:47, 813`; `src/ai/wsi_ai/features/extractor.py:58`; `experiments/prepare_features.py:126`
**Issue:** `_FEATURES_HEADER_KEYS`, `VERIFY_STATUSES` and `MULTI_ENCODER_MIN_FREE_BYTES` are not used by any non-test
code. `DEV_SPLITS` is a `frozenset` in `cohort_batch` and a `tuple` in `prepare_features`.
**Fix:** Delete the dead constants or use them (e.g. validate registry keys/statuses); import `DEV_SPLITS` from
`cohort_batch`.

### IN-02: `feature_job_key` is wedged against the next constant

**File:** `src/ai/wsi_ai/features/feature_store.py:71-72`
**Issue:** `STATUS_COMPLETED = "completed"` follows the function body with no blank lines (E305), and the module
constants are now split around a function.
**Fix:** Move `STATUS_COMPLETED` above `feature_job_key` (or add two blank lines).

### IN-03: Negative zero appears in committed JSON and sampler output

**File:** `src/ai/wsi_ai/runtime/memory.py:118-119`; `experiments/benchmarks/phase8_multi_encoder_*.json` (`"swap_used_delta_mib": -0.0`)
**Issue:** `round(kib / 1024.0, 1)` of a tiny negative swap delta yields `-0.0`, which is serialised as `-0.0` and
quoted in the report (`-0.0`). It satisfies `<= 0` but reads as noise.
**Fix:** `return None if kib is None else round(kib / 1024.0, 1) + 0.0` and regenerate on the next measurement.

### IN-04: `.match` used with `^...$` id patterns; the new helper correctly uses `fullmatch`

**File:** `src/backend/app/services/analysis_service.py:201, 307, 379, 406`
**Issue:** `Pattern.match` with a trailing `$` accepts an id followed by `\n`. It is harmless today (the path lookup or
SQL bind then finds nothing) but is inconsistent with `feature_job_key`, which uses `fullmatch`.
**Fix:** Use `fullmatch` for `EXTRACTION_ID_PATTERN`, `FEATURE_ID_PATTERN`, `INFERENCE_ID_PATTERN`, `JOB_ID_PATTERN`.

### IN-05: Legacy `encoder_id` request field is unvalidated and unbounded

**File:** `src/backend/app/schemas/analysis.py:124`
**Issue:** `encoder_ids` items are checked against `ENCODER_ID_REGEX`, but `encoder_id` is a bare `str`; an oversized
value is echoed back in `UnknownEncoderError("Unknown encoder '...'")`.
**Fix:** `encoder_id: str = Field(default="resnet50_trunc_imagenet", pattern=ENCODER_ID_REGEX)`.

### IN-06: Misleading names in the encoder spec

**File:** `src/ai/wsi_ai/features/encoder_specs.py:177, 204`; `src/ai/wsi_ai/features/timm_backbones.py:31-60`
**Issue:** `weights_sha256_prefix` holds a full 64-hex digest for the timm specs. `pooling` ("gap" vs "gap_prelogits") is
validated but both values execute the identical `forward_head(..., pre_logits=True)` path, so the field is metadata
only.
**Fix:** Rename to `weights_sha256_pin` (or document), and either branch on `pooling` or note it is descriptive.

### IN-07: Frontend tests use encoder ids that are not registered

**File:** `src/frontend/src/features/analysis/AnalysisPanel.test.tsx` (new tests, ids `convnextv2_base_imagenet`, `swin_tiny_imagenet`)
**Issue:** The fixtures name encoders that do not exist in `ENCODER_SPECS` (`convnextv2_tiny_in22k_imagenet`,
`swin_tiny_in22k_imagenet`), which can mislead future readers and would hide a contract drift.
**Fix:** Use the real registered ids in the fixtures.

### IN-08: Offline-Hugging-Face guarantee is import-order dependent

**File:** `src/ai/wsi_ai/features/timm_backbones.py:17-26`
**Issue:** `HF_HUB_OFFLINE=1` is set before `import timm`, but `huggingface_hub` reads it at its own import. If
`huggingface_hub` is already in `sys.modules` (another library imported first), the "nothing can reach the Hub" claim no
longer holds, and nothing asserts otherwise.
**Fix:** Add `assert "huggingface_hub" not in sys.modules or huggingface_hub.constants.HF_HUB_OFFLINE`, or set
`huggingface_hub.constants.HF_HUB_OFFLINE = True` explicitly after import.

### IN-09: Legacy benchmark path writes a slide file name and uses `__import__`

**File:** `experiments/benchmarks/benchmark_feature_extraction.py:1542, 1548`
**Issue:** The pre-existing legacy `_run` still writes `args.slide.name` into the report (git-ignored `perf_results/`,
but the project rule is that slide names never reach CLI output or files) and calls `__import__("os")` although `os`
is imported at the top. Separately, `weights.cmd_download` (`weights.py:206-207`) records `accepted_via: "download"` even
when the file was already installed and nothing was downloaded.
**Fix:** Drop the `slide` name (use `slide_id` only), use `os.cpu_count()`, and pass `"accept"` when no download ran.

---

_Reviewed: 2026-10-18_
_Reviewer: Claude (gsd-code-reviewer)_
_Depth: standard_
