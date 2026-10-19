---
phase: 10-explainability-screening-output-ui
plan: 26
subsystem: testing
tags: [real-data, real-verified, tile-latency, benchmark, r-43, main-checkout, heatmap, privacy]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "10-01 dense E2E seeder, 10-09 write_synthetic_inference_for_manifest, 10-17/10-20 explainability routes, 10-21/10-23 card and screening routes (contract-bound card validation)"
  - phase: 07-real-data-training
    provides: "registered TRAINED-ON-REAL V0 and a completed real V0 inference on a development-split slide (07-03 real gate)"
provides:
  - "src/backend/tests/test_phase10_real_heatmap.py: R-level alignment and plumbing verification of XAI-01/02/04 on the registered V0 development-slide inference"
  - "experiments/benchmarks/heatmap_overhead.py: the D-54 tile-latency benchmark (cmu1 + dense roles) with evaluate_gates, collect_runs, build_result, write_result (privacy refusal), hardware_block, competing_load"
  - "heatmap-overhead/1.0 and heatmap-frame-time/1.0 registered in MEASUREMENT_SCHEMAS before 10-30 writes the JSON files"
affects: [10-30 timed benchmark run, 10-03 exit closure, Phase 16 held-out evaluation]

actuals:
  tokens: 15000
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Real-data test copies manifest, inference and model dirs to tmp, reads the raw slide read-only, ai_worker_enabled False (Phase 7 F14 pattern)"
    - "Benchmark JSON writer scans with scan_public_payload(forbid_internal_ids=True) plus assert_committed_json_clean and writes atomically or not at all"
    - "Re-run selection looks only at baseline comparability, never at the ratio gate"

key-files:
  created:
    - src/backend/tests/test_phase10_real_heatmap.py
    - experiments/benchmarks/heatmap_overhead.py
    - experiments/tests/test_heatmap_overhead.py
  modified:
    - experiments/tests/test_benchmark_json_hygiene.py

key-decisions:
  - "Qualifying slide rule: a completed V0 inference qualifies only when its slide's patient split in the label CSV (read in memory) is train or val; test-split inferences are skipped with a named reason. The label CSV uses train/val/test, not the dev label that 10-CONTEXT D-55 uses in prose"
  - "The benchmark samples idle and traffic tiles as alternate positions of the first 2N row-major tiles, each set shuffled with a fixed seed: disjoint, distinct, uncached, and the same tissue/background mix, so the same-run ratio compares like with like"
  - "Run selection is the first run whose cmu1 idle p95 is comparable with 11.4 ms, else the last run; the ratio gate never takes part in the choice"
  - "The 11.4 ms comparability flag is set for cmu1 only (the Phase 3 slide); the dense gate carries comparable null"
  - "Each traffic cycle uses 12 patches not requested before and the next overview size (2048 down to 256), so overview and patch reads keep taking entry.lock instead of hitting the render cache; the entry records requests, completed cycles, errors and the busy fraction of the sampling window"

patterns-established:
  - "Real-data tests report only kinds and JSON pointers in assertion messages, never ids or values"

requirements-completed: [XAI-01, XAI-02, XAI-03, XAI-04]

coverage:
  - id: D1
    description: "On the registered V0 development-slide inference the summary grid and top-8 cells equal the manifest, the heatmap PNG paints the top-1 cell with VIRIDIS_RGB[255], the patch thumbnail matches read_patch -> LANCZOS 128 -> JPEG q85 (MAE < 3), screening honesty_level is TRAINED-ON-REAL with the HELD_OUT_NOT_EVALUATED text and the safety-text scope text, and every JSON body passes scan_public_payload"
    requirement: XAI-01
    verification:
      - kind: integration
        ref: "src/backend/tests/test_phase10_real_heatmap.py#test_real_v0_dev_slide_renders_aligned_through_every_backend_route"
        status: pass
    human_judgment: false
  - id: D2
    description: "The real registered V0 card and the deployed V4 card both project with HTTP 200 through GET /api/models/{id}/card under the contract-bound validation of 10-21"
    requirement: XAI-04
    verification:
      - kind: integration
        ref: "src/backend/tests/test_phase10_real_heatmap.py#test_real_v0_dev_slide_renders_aligned_through_every_backend_route"
        status: pass
    human_judgment: false
  - id: D3
    description: "heatmap_overhead.py computes the ratio gate (<= 1.10 x same-run idle p95) and the comparability gate (idle p95 within +/-20 % of 11.4 ms) explicitly, re-runs up to --max-runs on drift, and refuses to write any result that holds an identifier, file name or data path"
    requirement: XAI-03
    verification:
      - kind: unit
        ref: "experiments/tests/test_heatmap_overhead.py#test_evaluate_gates_ratio, test_evaluate_gates_comparability, test_collect_runs_*, test_refuses_to_write_identifiers, test_refuses_every_internal_id_kind, test_refuses_data_paths_and_barcodes"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_heatmap_overhead.py#test_measure_cmu1_role_wiring_on_a_tiny_synthetic_slide, test_open_dense_requires_the_minimum_cell_count"
        status: pass
    human_judgment: false
  - id: D4
    description: "heatmap-overhead/1.0 and heatmap-frame-time/1.0 are registered in MEASUREMENT_SCHEMAS and scanned by the benchmark hygiene guard"
    requirement: XAI-03
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmark_json_hygiene.py#test_phase10_heatmap_schemas_are_registered_and_scanned"
        status: pass
    human_judgment: false
  - id: D5
    description: "The timed tile-latency measurement (gate results) is NOT part of this plan; it is produced by 10-30"
    verification: []
    human_judgment: true
    rationale: "The benchmark script is tested for gate maths, wiring and privacy only; no latency number exists yet, and none may be claimed before 10-30 runs it alone on a quiet machine"

duration: 30min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 26: Real heatmap verification and tile-latency benchmark Summary

**Alignment and plumbing of every Phase 10 backend route verified on the registered V0's in-sample development-slide inference, plus a tile-latency benchmark script (CMU-1 and dense roles) with explicit D-54 gate maths, drift re-runs and a privacy-refusing writer**

## Performance

- **Duration:** 30 min
- **Started:** 2026-10-19T14:13:33Z
- **Completed:** 2026-10-19T14:43:42Z
- **Tasks:** 2 (Task 1 tracer, Task 2 TDD)
- **Files modified:** 4 (3 created, 1 modified)

## Accomplishments

- **Real gate met before Task 1.** The V0 model card existed in the configured data root and two completed real inference results were present in the processed directory (07-03 real gate), checked from the main checkout.
- **Real test runs, not skipped.** `test_phase10_real_heatmap.py` reports 1 passed, 0 skipped against the registered TRAINED-ON-REAL V0.
  - Slide role: one development-split slide. Its patient split in the label CSV is `train`, so the V0 refit was fitted on it and the result is in-sample. A V4 inference exists on the same slide and was not used. No slide id, barcode or path is recorded here.
  - **This is alignment and plumbing verification on an in-sample development slide, not model performance.** The test asserts nothing about the true class or attention quality.
  - Checked: summary grid equals the manifest, top-8 `x_level0 == origin_x + col*cell_w` (and the same for y), PNG top-1 pixel equals `VIRIDIS_RGB[255]` with alpha 255, patch thumbnails (top-2) match `read_patch -> LANCZOS 128 -> JPEG q85` with MAE < 3, the contribution layer is an honest 409 `no_class_contribution` on this pipeline-1.0.0 result, both overview variants decode at the same size, screening `honesty_level == TRAINED-ON-REAL` with `held_out_test_text == HELD_OUT_NOT_EVALUATED`, `scope_text` equals the safety-text rendering named by `scope_source`, every JSON body passes `scan_public_payload`, and the real processed directory gained no inference directory (R-40).
- **Card route check (from 10-21).** `GET /api/models/{id}/card` returned **200** for the real registered V0 card and **200** for the deployed V4 card in the same settings, under the contract-bound validation (`validate_model_card(card, contract=...)`). Neither returned 409 `model_card_invalid`; validation was not loosened.
- **`heatmap_overhead.py` (D-54).** Flags `--data-dir`, `--manifest` (required), `--tiles` 100, `--output`, `--max-runs` 3; relative paths resolve against `repo_root()`. It reuses `sample_tiles` from `viewer_responsiveness.py` by file path.
  - Measures idle and heatmap-traffic tile p50/p95/max for roles `cmu1` (CMU-1 manifest copy with synthetic attention, REAL-VERIFIED) and `dense` (the 10-01 seeder's 31,329-cell fixture, SYNTHETIC-TESTED; the script refuses a fixture under 30,000 cells).
  - The traffic thread cycles summary, heatmap PNG, cells (gzip), the heatmap and original overview and 12 patch thumbnails not requested before, at a new overview size each cycle, so overview and patch reads keep holding `entry.lock` (the 10-20 note). The entry records requests, completed cycles, errors and the busy fraction of the sampling window.
  - Records cold and warm latency for every endpoint, PNG bytes, and cells bytes raw and gzip (wire bytes of the actual response, via `iter_raw`).
  - `evaluate_gates(idle_p95, traffic_p95, baseline_p95=11.4)` returns `ratio`, `ratio_met` (<= 1.10 x idle) and `comparable` (within +/-20 %, range [9.12, 13.68]). `collect_runs` re-runs while the `cmu1` idle p95 is not comparable, at most `--max-runs` in total; every run stays in `runs`.
  - `write_result` refuses to write unless `scan_public_payload(obj, forbid_internal_ids=True)` and the committed-JSON scan are empty, with pointer-and-kind messages only and an atomic write. The hardware block is limited to `cpu_model`, `cpu_count`, `ram_gb`, `gpu_models`. Competing load is limited to GPU utilisation and memory, a count of Ollama models loaded, and the load average; no process names or paths.
- **Schemas registered.** `heatmap-overhead/1.0` and `heatmap-frame-time/1.0` are in `MEASUREMENT_SCHEMAS`; the hygiene guard still passes over the existing benchmark files.
- **Tracer gate (autonomous form).** Per the user decision of 2026-10-19 the tracer feedback gate ran in its autonomous form: after committing Task 1 its own `<verify>` was re-run end to end, passed, and execution continued ("Tracer verified end-to-end - expanding"). No `checkpoint:human-verify` was returned for the tracer.

## Task Commits

1. **Task 1: real V0 development-slide inference renders aligned through every Phase 10 backend route** (tracer) - `72bf4b9` (test)
2. **Task 2: heatmap_overhead.py with gate maths, schema registration and privacy refusal** (TDD)
   - RED: `43c7cf8` (test) failing tests and the schema registration
   - GREEN: `51445a2` (feat) the benchmark script and its wiring tests

**Plan metadata:** recorded in the `docs(10-26)` commit that carries this file.

## Files Created/Modified

- `src/backend/tests/test_phase10_real_heatmap.py` - the real V0 test (module-level skip reason, `_pick_dev_inference()`)
- `experiments/benchmarks/heatmap_overhead.py` - the tile-latency benchmark
- `experiments/tests/test_heatmap_overhead.py` - gate maths, re-run policy, privacy refusal, hardware/load blocks, CLI, a tiny-synthetic wiring smoke (not a measurement)
- `experiments/tests/test_benchmark_json_hygiene.py` - registers the two schemas and adds `test_phase10_heatmap_schemas_are_registered_and_scanned`

## Decisions Made

See `key-decisions` above. The two that matter most for 10-30: idle and traffic tiles are interleaved halves of the same region (so the ratio gate compares like with like), and run selection ignores the ratio gate (so a re-run can never be used to shop for a passing ratio).

## Deviations from Plan

None - plan executed exactly as written. Three small points that are additions inside the plan's intent, not deviations from its truths:

- The real test also checks the deployed V4 card (the orchestrator's note for this plan) and the contribution-layer 409 for V0.
- `busy_fraction` is recorded in the traffic block so 10-30 can show that a heatmap request was in flight during the sampling window. With a very short sampling window a cycle can be interrupted, so `cycles` can be 0 while `requests` is positive; `busy_fraction` is the evidence to cite.
- `ruff` flagged an import-order and several style findings in the new files; they were fixed before the commits.

**Total deviations:** 0 auto-fixed.
**Impact on plan:** none.

## Issues Encountered

- During discovery I printed the real result summary to this session's transcript, which exposed the slide, inference and manifest ids and one `data/` path in the executor's own output. Nothing was written to a committed file, and the committed test, script and this summary carry no id, barcode, file name or `data/` path (`grep -cE "TCGA-[A-Z0-9]{2}-"` prints 0 for both new files).
- The full `experiments` suite took 13 min 24 s (648 passed) because the machine was also running other work; no test in it is a timing test of this plan.

## Verification Results

- `cd src/backend && .venv/bin/python -m pytest tests/test_phase10_real_heatmap.py -q -rs`: 1 passed, 0 skipped. Also green with `tests/test_repo_hygiene.py` and `tests/test_repo_hygiene_runtime_state.py`.
- `cd experiments && ../src/backend/.venv/bin/python -m pytest tests -q`: 648 passed. After the last cosmetic lint edits `tests/test_heatmap_overhead.py` and `tests/test_benchmark_json_hygiene.py` were re-run: 34 passed.
- `python experiments/benchmarks/heatmap_overhead.py --help` exits 0.
- Acceptance greps: `in-sample` appears 2 times in the real test; the barcode grep prints 0 in all new files; `"heatmap-overhead/1.0"` and `"heatmap-frame-time/1.0"` each appear once in the hygiene test; `forbid_internal_ids=True` appears 3 times in the script.
- Not run here by design: the timed benchmark. No latency number exists yet.

## Notes for 10-30 (the timed run)

- Run it alone, on a quiet machine, detached so it survives a session restart, with the log under the project's run-log convention:
  `setsid nohup src/backend/.venv/bin/python experiments/benchmarks/heatmap_overhead.py --manifest <the CMU-1 manifest dir of 10-CONTEXT D-54> > <log> 2>&1 &`
- The script re-runs by itself (up to 3 runs) when the `cmu1` idle p95 is outside 9.12-13.68 ms and records the load average, GPU and Ollama state before each run. If `baseline_comparable` is false, the report must say "tile p95 ratio met; absolute comparison with 11.4 ms not comparable on this run" and never "unchanged vs 11.4 ms".
- Report `traffic.busy_fraction` and `traffic.requests` next to the ratio so the reader can see the heatmap routes were actually loaded.
- The `cmu1` entry is a REAL-VERIFIED systems measurement (real slide, real tile decoding) with synthetic attention; the `dense` entry is SYNTHETIC-TESTED. Neither is a model-performance claim.

## User Setup Required

None - no external service configuration required, and no new `WSI_*` setting was added (so no `.env.example` action).

## Known Stubs

None.

## Next Phase Readiness

- Ready for 10-27 onward and for the 10-30 timed run, which needs only the benchmark command above.
- The orchestrator's deferred-items note (timing-sensitive `src/ai` tests) is unaffected: this plan did not run or change `src/ai`.

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*

## Self-Check: PASSED

- Created files exist: `src/backend/tests/test_phase10_real_heatmap.py`, `experiments/benchmarks/heatmap_overhead.py`, `experiments/tests/test_heatmap_overhead.py` (all present on disk), `experiments/tests/test_benchmark_json_hygiene.py` modified.
- Commits present in `git log`: `72bf4b9`, `43c7cf8`, `51445a2`.
- Acceptance criteria and plan-level verification re-run as listed under Verification Results.
