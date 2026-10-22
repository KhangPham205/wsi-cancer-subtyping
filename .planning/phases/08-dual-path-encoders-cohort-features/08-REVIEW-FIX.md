---
phase: 08-dual-path-encoders-cohort-features
fixed_at: 2026-10-18T09:25:00Z
review_path: .planning/phases/08-dual-path-encoders-cohort-features/08-REVIEW.md
iteration: 1
findings_in_scope: 9
fixed: 9
skipped: 0
status: all_fixed
---

# Phase 8: Code Review Fix Report

**Fixed at:** 2026-10-18
**Source review:** .planning/phases/08-dual-path-encoders-cohort-features/08-REVIEW.md
**Iteration:** 1

**Summary:**
- Findings in scope: 9 (CR-01, WR-01..WR-08; Info findings out of scope)
- Fixed: 9
- Skipped: 0

All fixes were made in an isolated git worktree on a temporary branch, committed one per finding, then
fast-forwarded onto `planning/v1-clinicgraphrag` (nine commits, `29eadf3..ea42c10`). The worktree, the temporary branch and the
recovery sentinel were removed afterwards. The unrelated uncommitted changes in `.planning/milestone.lock` and
`08-VERIFICATION.md` were never staged. The committed evidence files
(`phase8_multi_encoder_cmu1.json`, `phase8_multi_encoder_tcga40x.json`, `encoder_golden.json`) are untouched.

## Fixed Issues

### CR-01: Benchmark honesty label ignores the slide and the device; default output is the committed CMU-1 evidence file

**Files modified:** `experiments/benchmarks/benchmark_feature_extraction.py`, `src/ai/wsi_ai/features/multi_encoder_benchmark.py`, `experiments/tests/test_benchmark_multi.py`
**Commit:** 29eadf3
**Status:** fixed: requires human verification (logic change in the honesty gate)
**Applied fix:**
- `honesty_level(encoders, weights_dir, *, slide_is_real, device_is_cuda)` returns `SYNTHETIC-TESTED` unless the slide is real AND the device is CUDA; the existing pin/availability checks follow.
- New `is_cmu1_reference(slide)`: the slide's path relative to `raw_data_dir()` must have the same `compute_slide_id` as the pinned `CMU-1.svs` location (no `slide_` literal is committed). `_prepare_multi` gives role `cmu1` and `slide_is_real=True` only then; every other `--slide` gets the new role `adhoc_slide` (added to `SLIDE_ROLES`; the sidecar-role check now allows the J2K sidecar only for `tcga_40x_bench_a`). `--auto-select` sets `slide_is_real=True` (a cohort pick) and keeps its CUDA-only path to `REAL-VERIFIED`.
- For an unrecognised slide, `_prepare_multi` exits 2 (`error: config`, `reason: unrecognised_slide_output`) before any GPU work if the effective `--output` (default or explicit) lies inside `experiments/benchmarks`.
- Tests: the `world` fixture now places the synthetic slide at the pinned CMU-1 location of a tmp raw root (so the existing CMU-1-mode tests keep their meaning); new tests cover (a) real-looking weights + non-CMU-1 slide gives `SYNTHETIC-TESTED`, role `adhoc_slide`, default and explicit `experiments/benchmarks` outputs refused, committed file bytes unchanged; (b) real-looking weights + `--device cpu` on the CMU-1 stand-in gives `SYNTHETIC-TESTED`; the unit test covers CMU-1 + CUDA + real weights giving `REAL-VERIFIED` and each single condition failing; CMU-1 recognition (including a same-named file outside the raw root and a refused data root).
- Note for the reviewer: the genuine CMU-1 CUDA and `--auto-select` CUDA paths keep their behaviour and labels, so the committed JSONs stay reproducible. A genuine CMU-1 run needs the slide at `<WSI_DATA_DIR or data/raw>/CMU-1.svs` (as in the documented command).

### WR-01: `cohort_parameters` evaluates only the first dual config per worker count

**Files modified:** `src/ai/wsi_ai/features/multi_encoder_benchmark.py`, `experiments/benchmarks/benchmark_feature_extraction.py`, `src/ai/tests/test_multi_encoder_benchmark.py`, `experiments/tests/test_benchmark_multi.py`
**Commit:** eb81a9d
**Status:** fixed: requires human verification (rule input change)
**Applied fix:** `--auto-select` now requires exactly one `--batch-sizes` value (exit 2, `single_batch_size_required`), and `_dual_config` raises `ValueError` when more than one dual config matches a worker count (so a hand-edited payload cannot make the D-43 rule read an arbitrary first match). Docstring corrected. Tests: CLI guard case and a lib test for the ambiguity (JPEG and J2K).

### WR-02: `--verify-only` without `--split-file` writes a registry with `cv_split_sha256: null`

**Files modified:** `experiments/prepare_features.py`, `experiments/tests/test_prepare_features_multi.py`
**Commit:** c73c0f1
**Applied fix:** `_validate_phase8_flags` requires `--split-file` with `--verify-only` (exit 2, `error: config`, nothing written). The `verify_args` test helper now supplies a frozen split of the world's dataset; new test covers the missing flag. I did not add the second (ValueError in `verify_cohort_features`) guard: the CLI guard is the only caller path, and the review offered the two as alternatives.

### WR-03: Memory sampler fails open: unreadable `/proc` values become `0.0`

**Files modified:** `src/ai/wsi_ai/runtime/memory.py`, `src/ai/tests/test_runtime_memory.py`
**Commit:** 5d1347d
**Status:** fixed: requires human verification (fail-closed semantics)
**Applied fix:** `_sum_kib` returns `None` when no pid could be read; `_sample` skips `None` so RSS/PSS stay `None` (reported as `None` in `summary()`). The only caller of `_sum_kib` is `_sample`; `_memory_ok_w4` already treats `None` as a failed limit (2 workers), and the `pss_none` / `memory_block_missing` rows of the existing worker-rule tests confirm it. The test that asserted `0.0` now asserts `None` (and that RSS is still measured); a direct `_sum_kib` test covers all-unreadable, empty, a real zero, and partial reads. Docstring updated.

### WR-04: `prepare_features` leaks `DeviceUnavailableError` as a traceback with exit 1

**Files modified:** `experiments/prepare_features.py`, `experiments/tests/test_prepare_features_batch.py`
**Commit:** 0bc5787
**Applied fix:** `resolve_device(args.device)` is wrapped; `DeviceUnavailableError` becomes `CliError(EXIT_CONFIG, "device_unavailable", ...)` (exit 2, one stderr JSON). New test fakes the lease and an unavailable device and asserts exit 2, the structured payload and no traceback.

### WR-05: "All-or-nothing publish" is documented but the publish loop is not atomic

**Files modified:** `src/ai/wsi_ai/features/extractor.py`, `AGENTS.md`
**Commit:** 8c62fcb
**Applied fix:** Doc-correction option (no rollback added). The `extract_features_multi` docstring and the AGENTS.md encoder bullet now say that all caches are finalised before any is published, a failure before the first publish publishes nothing, and an error between publishes can leave a subset, each individually valid and reused on rerun. `.planning/` documents that repeat the old wording (STATE, ROADMAP, REQUIREMENTS, 08-06/08-07 summaries) were not edited; they are planning history.

### WR-06: Benchmark spawns `nvidia-smi` twice a second inside the measured region

**Files modified:** `experiments/benchmarks/benchmark_feature_extraction.py`, `experiments/tests/test_benchmark_multi.py`
**Commit:** f41babc
**Applied fix:** `gpu_memory_used_mib` (the sampler's `gpu_probe`) now uses `torch.cuda.mem_get_info()` (whole-device used MiB, the same quantity and probe as `prepare_features._gpu_probe`); no subprocess is spawned from the sampler thread. The "record the probe kind" part of the suggested fix was not applied: it would add a key to the per-entry `memory` block and break the committed shape fixtures and hygiene deep-key-tree checks. A test asserts no process is spawned and a driver error gives `None`. The one-off `gpu_idle_snapshot` and the thermal windows still use `nvidia-smi` (unchanged, not per-0.5 s).

### WR-07: UI enables "Run prediction" for multi-encoder models the API will always refuse

**Files modified:** `src/frontend/src/features/analysis/AnalysisPanel.tsx`, `src/frontend/src/features/analysis/AnalysisPanel.test.tsx`
**Commit:** 8f52fca
**Applied fix:** `multiEncoderModel = selectedModel !== null && requiredEncoderIds.length > 1` disables the predict button and shows "Multi-encoder inference is not available in this version." (the API's `IncompatibleModelError` text) with `data-testid="analysis-multi-encoder-unavailable"`. Two vitest cases: a two-encoder model with every encoder and cache ready is disabled and explained; a single-encoder model stays enabled.

### WR-08: Import-guard test silently skips a removed or renamed module

**Files modified:** `src/ai/tests/test_features_import_guard.py`
**Commit:** ea42c10
**Applied fix:** the `pytest.skip` is replaced by an assertion that the listed module exists, with a message pointing at `TORCH_FREE_MODULES`.

## Skipped Issues

None.

## Verification

**Where the gates ran:** the Python suites below ran in the isolated worktree (editable `wsi_ai` of the shared venv overridden by `PYTHONPATH=<worktree>/src/ai`; the worktree has no `data/`, so real-weight/real-slide tests skip there). Vitest/tsc ran in the worktree with a temporary symlink to the main checkout's `node_modules` (unlinked with a plain `rm` of the symlink before teardown). After the fast-forward the affected modules were re-run once in the main checkout. No GPU, real weights, real slides or real data were used by any run that I started.

| Suite | Where | Result |
|-------|-------|--------|
| `src/ai` full (`pytest`) | worktree | 1567 passed, 23 skipped (all skips are missing local data/weights in the worktree plus the known `/proc` skip; the AGENTS.md baseline is 1586 passed, 1 skipped on the reference host with data) |
| `src/ai` `test_multi_encoder_benchmark`, `test_runtime_memory`, `test_features_import_guard` | main checkout, after merge | 64 passed |
| `experiments` full (`pytest tests`) | worktree | 478 passed, 3 skipped (baseline 475 passed) |
| `experiments` `test_benchmark_multi`, `test_prepare_features_multi`, `test_benchmark_json_hygiene` | main checkout, after merge | 58 passed |
| `experiments` `test_prepare_features_batch` | worktree | 17 passed |
| `src/backend` `test_repo_hygiene`, `test_multi_encoder_api`, `test_tcga_redaction` | worktree | 52 passed |
| `src/frontend` vitest (full) | worktree and main checkout | 30 passed (4 files); `tsc --noEmit` clean |

Test-count note: AGENTS.md quotes 1586 passed, 1 skipped (ai), 475 passed (experiments) and 28 vitest tests; with these fixes the reference-host counts become ai 1589 passed + 1 skipped (+3), experiments 478 passed (+3 net, with 3 local skips here), vitest 30 passed. AGENTS.md and docs/TODO.md counts were not updated by this iteration.

**Residual risks (for the verifier):**
- CR-01 and WR-01..WR-03 change measurement/rule logic and cannot be exercised end to end without a GPU and real data; they are covered by unit and synthetic CLI tests only. The first genuine CMU-1 CUDA re-run should confirm the output is still labelled `REAL-VERIFIED` with role `cmu1` (needs the slide at `<raw root>/CMU-1.svs`).
- A real run whose `/proc` lacks `smaps_rollup` now records `process_tree_peak_pss_mib: null`; the D-43 rule then keeps 2 workers.

---

_Fixed: 2026-10-18_
_Fixer: Claude (gsd-code-fixer)_
_Iteration: 1_
