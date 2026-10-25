---
phase: 17-rag-safety-systems-evaluation
plan: 36
subsystem: evaluation
tags: [tile-latency, llm-load, report-e2e, in-process-app, temp-stores, p4, p5, d-45, d-46, d-52]

requires:
  - phase: 17-rag-safety-systems-evaluation
    provides: "17-35 resource_sampler (ResourceSampler, build_systems_record, summarize, write_systems_json, eval_systems_lease)"
  - phase: 14-assistant-service-integration
    provides: "POST /api/inference/{id}/insight, GET /api/insights/{id}, POST /api/inference/{id}/followups, GET /api/qa/{id}, assistant_dir/audit_db settings, job stages"
  - phase: 15-ai-insight-follow-up-q-a-pdf-report-ui
    provides: "POST /api/inference/{id}/reports, GET /api/reports/{id}, render.json (render/1.0), report_pdf stages"
provides:
  - "experiments/benchmarks/viewer_responsiveness.py: --load {feature_extraction, llm_report, llm_qa, extraction+llm}, counted failed_tiles, tile_reuse, inprocess_settings (absolute, temp-store), run_load, write_load_report"
  - "experiments/benchmarks/report_e2e.py: P4 end-to-end report timing over per-repeat temp stores, systems/report_e2e.json"
  - "experiments/tests/test_benchmarks_smoke.py: 26 new smoke tests (47 in file)"
affects: [17-39, 17-44, 17-47, 18-22]

actuals:
  tokens: 31000
  tasks: 3
  commits: 6

tech-stack:
  added: []
  patterns:
    - "Stub TestClient with scripted job states and a per-request job snapshot proves the busy phase only runs while the job is at its trigger stage"
    - "Settings for an in-process app are built by one function that refuses any writable store outside the temporary store (IsolationError)"
    - "Stage timings merge four sources and every uncovered sub-stage is the literal string 'not instrumented', never an invented number"

key-files:
  created:
    - experiments/benchmarks/report_e2e.py
  modified:
    - experiments/benchmarks/viewer_responsiveness.py
    - experiments/tests/test_benchmarks_smoke.py

key-decisions:
  - "Tracer gate ran in the auto-mode branch by the user's choice 'approved, no more stops': after the tracer commit its verify was re-run (29 passed, --help lists --load) before Tasks 2 and 3"
  - "The default feature_extraction load keeps today's arguments, top-level report keys and default output; failed_tiles lives inside each tile-latency block (additive), never as a new top-level key of the Phase 3 report"
  - "A non-200 tile or a raised client error is a counted failed tile (status code or 'exception') and is excluded from the percentiles; an all-failed block has null percentiles instead of crashing"
  - "inprocess_settings places processed, jobs, assistant, audit_db and gpu_lock_path inside the temporary store and raises IsolationError otherwise; models, encoders, indexes and knowledge are the given real dirs, with absolute repo defaults when a flag is omitted (never ../../data)"
  - "LLM loads keep the plan's generating trigger as the default but add --trigger-stage loading_model, because the Phase 13 pipeline emits generating only after chat() returns (decode runs inside loading_model)"
  - "P5 store is systems/p5_store/<load>/ (one per load, retained) and an existing store is refused rather than reused, since a reused store would answer from its answer cache and leave no busy phase"
  - "P4 repeat stores systems/p4_store/rep<i>/ are likewise never reused; label x language x repeat order, rep index 1-based and global"

patterns-established:
  - "assert_not_test_slide runs through vr.check_slide_allowed before any copy, lease or app start; a slide missing from the label CSV is refused unless --cmu1"
  - "Benchmark reports written to the runs directory go through rs.write_systems_json (privacy gate: no slide, inference, job or path in the file)"

requirements-completed: [EVR-05]

coverage:
  - id: D1
    description: "viewer_responsiveness.py --load with the default unchanged (arguments, top-level report keys, default output) and the three LLM loads"
    requirement: "EVR-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmarks_smoke.py#test_viewer_load_flag_default_unchanged"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_benchmarks_smoke.py#test_tracer_real_app_serves_tiles_over_a_temp_store"
        status: pass
    human_judgment: false
  - id: D2
    description: "Non-200 tiles are counted with status codes (failed_tiles), never asserted; all-failed gives null percentiles"
    requirement: "EVR-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmarks_smoke.py#test_tile_failures_counted_not_asserted, #test_viewer_llm_load_counts_failed_tiles_in_the_report"
        status: pass
    human_judgment: false
  - id: D3
    description: "Every Settings directory explicit and absolute; processed, jobs, assistant, audit and the lease inside the temporary store; models, encoders, indexes and knowledge the real dirs, for every load and for the command lines of the LLM loads"
    requirement: "EVR-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmarks_smoke.py#test_inprocess_settings_use_temp_assistant_audit_jobs, #test_inprocess_settings_never_fall_back_to_cwd_relative_defaults, #test_llm_load_command_line_builds_absolute_temp_store_settings, #test_llm_load_command_line_refusals_exit_2_before_anything_is_created"
        status: pass
    human_judgment: false
  - id: D4
    description: "LLM loads submit through the Phase 14 insight and follow-up endpoints in one in-process client, wait for the trigger stage, sample until terminal, cycle levels max-1 and max-2 and record tile_reuse, and write tile_latency_<load>.json"
    requirement: "EVR-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmarks_smoke.py#test_viewer_llm_load_waits_for_generating_stage, #test_viewer_llm_qa_load_posts_a_suggested_follow_up, #test_viewer_extraction_plus_llm_waits_for_both_stages, #test_viewer_load_that_never_generates_is_not_measured, #test_viewer_llm_trigger_stage_loading_model_samples_during_the_decode, #test_tile_reuse_recorded, #test_llm_load_report_is_written_under_the_run_systems_dir"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_benchmarks_smoke.py#test_viewer_llm_loads_through_the_real_app_on_fake_components"
        status: pass
    human_judgment: false
  - id: D5
    description: "report_e2e.py P4: per-repeat stores with absolute settings, stage timings from job polling, audit latency_json, EvidencePack.timings_ms and render.json, unseen sub-stages listed as 'not instrumented', test-split slides refused"
    requirement: "EVR-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmarks_smoke.py#test_report_e2e_store_layout_and_absolute_settings, #test_report_e2e_refuses_a_test_split_slide_before_anything_is_created, #test_stage_tracker_and_tables_mark_unseen_stages_not_instrumented"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_benchmarks_smoke.py#test_report_e2e_stage_timings_with_not_instrumented"
        status: pass
    human_judgment: false
  - id: D6
    description: "The real-run paths of P4 and P5 (real Ollama and Qwen, real index and knowledge, a real dev slide and trained model, production eval_systems lease)"
    requirement: "EVR-05"
    verification: []
    human_judgment: true
    rationale: "No real Ollama, GPU, trained model, index or slide was touched (the real data tree is being re-downloaded); the real rig shares every code path with the fake-component runs and is first exercised at 17-44 after the joint freeze"

duration: ~25 min
completed: 2026-10-26
status: complete
---

# Phase 17 Plan 36: Tile latency under LLM load (P5) and end-to-end report timing (P4) Summary

**viewer_responsiveness.py gains `--load` (default Phase 3 behaviour unchanged) with LLM-report, LLM-Q&A and extraction+LLM loads, counted failed tiles, tile reuse and absolute temp-store settings, and a new report_e2e.py times insight-to-PDF stage by stage over per-repeat temporary stores, both running the real app in process and smoke-tested on a synthetic slide with the Phase 14/15 fake components.**

## Performance

- **Duration:** about 25 min
- **Completed:** 2026-10-26
- **Tasks:** 3 (Task 1 tracer, Tasks 2 and 3 TDD)
- **Files:** 1 created (`report_e2e.py`), 2 modified (`viewer_responsiveness.py`, `test_benchmarks_smoke.py`)
- **Commits:** 6 task commits (plus this summary)

## Accomplishments

- `viewer_responsiveness.py`: `--load {feature_extraction, llm_report, llm_qa, extraction+llm}`; `sample_requests`/`sample_tiles` count non-200 answers and raised errors as `failed_tiles` with status codes; `inprocess_settings` builds `Settings` with every directory explicit and absolute and raises `IsolationError` if a writable store leaves the temporary store; `run_load` submits through the Phase 14 endpoints in the same `TestClient`, waits for every job's trigger stage, samples until all are terminal, cycles through levels max-1 and max-2 when coordinates run out (`tile_reuse`, `tile_reuse_count`) and reports `not_measured` when a job ends before its trigger.
- New flags: `--models-dir`, `--inference-dir` (copied into the temporary processed dir like `--manifest`), `--run`, `--llm-options` (`num_thread=N` for P9), `--indexes-dir`, `--knowledge-dir`, `--label-csv`/`--cmu1`, `--language`, `--trigger-stage`, `--gpu-lock`, `--lease-wait-s`. LLM loads write `experiments/runs/<run>/systems/tile_latency_<load>.json` through the privacy gate and keep `systems/p5_store/<load>/`; the driver holds the `eval_systems` lease.
- `report_e2e.py` (P4): per repeat, a new store `systems/p4_store/rep<i>/` with a copy of the dev slide's extraction and inference dirs plus fresh jobs, assistant and audit stores, a fresh in-process app, `POST insight`, poll, `POST reports`, poll (0.25 s). Stage timings merge job-poll first-seen times, the audit `latency_json`, `EvidencePack.timings_ms` from the answer cache and `render.json`; anything unseen is `"not instrumented"` and is also listed per repeat in `not_instrumented`. Output `systems/report_e2e.json` plus `resource_trace_p4.csv`.
- 26 new smoke tests (21 from 17-35 plus 26 = 47 in the file): stub-client tests of the busy-phase contract, a real synthetic-slide tile run, and two real in-process runs on fake components (insight, follow-up and report PDF through real worker subprocesses).

## Task Commits

1. **Task 1 (tracer): --load, counted failures, absolute settings** - `3d3a801` (feat)
2. **Task 2 (TDD): LLM loads** - `941ed46` (test, RED: 8 failing) then `3dfa751` (feat, GREEN)
3. **Task 3 (TDD): report_e2e.py** - `c51d26f` (test, RED: 4 errors, module absent) then `0541b18` (feat, GREEN)
4. **Review fix: optional `--trigger-stage loading_model`** - `15c07ba` (fix)

**Tracer gate:** ran in the auto-mode branch by the user's choice ("approved, no more stops"). After `3d3a801` the tracer's verify was re-run: `pytest -q tests/test_benchmarks_smoke.py` 29 passed and `viewer_responsiveness.py --help` lists `--load`. Log line: "Tracer verified end-to-end - expanding".

## Verification

- Plan verify, Task 3 form: `pytest -q tests/test_benchmarks_smoke.py tests/test_eval_store_guard.py` 50 passed after the last commit.
- Requested targeted run `pytest -q tests/test_benchmarks_smoke.py tests/test_eval_store_guard.py tests/test_benchmark_json_hygiene.py tests/test_assistant_isolation.py`: 61 passed, 0 failed, 0 skipped (before the last small commit; the file gained one test since, the 50-test run above covers it). The experiments session-scoped production-store guard (data/assistant, data/jobs, data/eval_locks/rag_gold_v1 and safety_v1) reported no change; no file appeared under `experiments/benchmarks/` or `experiments/runs/`.
- `ruff check` on the three files: clean. Full src/ai, backend and experiments suites not run (orchestrator post-wave gate).

## Decisions Made

See key-decisions. The plan's design was followed; the calls were the additive placement of `failed_tiles`, the never-reuse store rule, and the `--trigger-stage` option below.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing Critical] `--trigger-stage loading_model` for LLM loads**
- **Found during:** Task 3 review (reading `pipeline.py` around line 905-917 to wire the report stage names)
- **Issue:** `run_generation` emits `generating` only after `provider.chat()` returned (the 17-35 TTFT finding, same cause). A P5 busy phase that waits for the first `generating` stage therefore starts after the decode has finished and would measure almost nothing of the LLM load.
- **Fix:** the default stays `generating` as the plan and tests require; `--trigger-stage loading_model` (and the `llm_trigger` argument of `run_load`) starts sampling while the model loads and decodes. The trigger is recorded per job (`trigger_stage`). 17-44 must choose it deliberately (see Findings).
- **Files modified:** `experiments/benchmarks/viewer_responsiveness.py`, `experiments/tests/test_benchmarks_smoke.py`
- **Verification:** `test_viewer_llm_trigger_stage_loading_model_samples_during_the_decode`
- **Committed in:** `15c07ba`

**2. [Rule 1 - Bug] Stage wait of the default load looped forever on a failed job**
- **Found during:** Task 1 (rewriting `run_default_load`)
- **Issue:** the Phase 3 loop waited for `stage == feature_extraction` with no exit when the job failed first.
- **Fix:** the loop also stops on a terminal status. Default arguments, keys and output are unchanged.
- **Committed in:** `3d3a801`

Other in-plan notes (not deviations): the plan's `<context>` said the Phase 14/15 routes do not exist yet; they do, and the follow-up route is `/api/inference/{id}/followups` (plural). `assert_not_test_slide` is applied to P5 as well as P4 (`--label-csv`, `--cmu1`), as the threat register T-17-36-03 lists both. Commit `3dfa751` was amended once (own fresh, unpushed commit) to fix an import-sort lint. Task 3's RED was shown by moving the module aside, running the new tests (4 errors, `ModuleNotFoundError`) and committing the tests before the module.

**Total deviations:** 2 auto-fixed (1 Rule 2, 1 Rule 1). **Impact:** both are small, additive and tested; no architectural change.

## Findings for later plans

- **17-44 must pick the P5 trigger.** With the current pipeline `generating` is emitted after the decode. Run P5 with `--trigger-stage loading_model` (recommended) until Phase 13 emits `generating` at the first chunk, or accept a near-empty busy phase and record that. `tile_latency_<load>.json` states the trigger per job.
- **Output files and top-level keys for 17-44 and 18-22** (all under `experiments/runs/<run>/systems/`, git-ignored):
  - `tile_latency_llm_report.json`, `tile_latency_llm_qa.json`, `tile_latency_extraction+llm.json`: keys `schema` ("viewer-load/1.0"), `load`, `honesty_level`, `llm_options`, `commit`, `measured_at`, `deep_zoom_level`, `tile_latency_idle`, `tile_latency_busy` (each: `n`, `p50_ms`, `p95_ms`, `max_ms`, `failed_tiles{count,status_codes}`, `tile_reuse_count`), `busy_sampling`, `failed_tiles{count,status_codes}` (the gate is `count == 0`), `tile_reuse`, `tile_reuse_count`, `jobs[{kind,status,trigger_stage,trigger_reached}]`, `status` ("ok" or "not_measured", with `reason`). The default load still writes `perf_results/phase3_viewer_responsiveness.json` (Phase 3 top-level keys; `failed_tiles` added inside the two tile blocks). P5 stores: `systems/p5_store/<load>/`.
  - `report_e2e.json`: `{schema: "report-e2e/1.0", scenarios: {p4: systems-benchmark/1.0 record}}`, so a pointer is `/scenarios/p4`. Record `summary.metric` is `e2e_ms` with `summary.by_metric.{e2e_ms, insight_ms, report_ms}`; each `repeats[]` row has `repeat`, `label`, `language`, `cell_repeat`, `status`, `store`, `e2e_ms`, `insight_ms`, `report_ms`, `insight_stage_ms`, `audit_latency_ms`, `evidence_timings_ms`, `report_stage_ms`, `render_ms`, `report{pages,pdf_bytes,peak_rss_mb}`, `not_instrumented[]`; failed repeats carry `failed_at` and `error_code`; `failed_repeats` is set when any failed. Also `resource_trace_p4.csv` and `p4_store/rep<i>/`.
  - Neither file is registered in the benchmark hygiene test; 17-39 owns schema registration when a systems JSON is first committed (F-07).
- **Stage resolution is 250 ms** (the poll). On a fake job most insight stages (retrieving, generating, validating, persisting) and some report stages are never seen and appear as `"not instrumented"`; on a real 7B run the long stages (`loading_model`, `rendering_pdf`) are seen. Sub-poll values come from the audit `latency_json` (retrieval, llm, filter, render, total_ms) and `render.json` (image_ms, render_ms) instead.
- P4 `ollama` block is `{version: null, models: []}`: the in-process app does not expose the Ollama version to the driver; P1 carries it.
- Real-run flags for P4: `--run`, `--slide-id` (one per label, dev slides or CMU-1 with `--cmu1`), `--processed-dir`, `--data-dir`, `--weights-dir`, `--models-dir`, `--label-csv`, optional `--indexes-dir`, `--knowledge-dir`, `--repeats 5`, `--gpu-lock` (default the production lease). P5: `--load`, `--run`, `--manifest`, `--inference-dir`, `--models-dir`, `--label-csv`, `--trigger-stage`, `--llm-options num_thread=N`.

## Issues Encountered

None blocking. The fake-provider P4 run takes about 2.5 s per repeat (WeasyPrint dominates); a real run is bounded by `--max-wait-s` per job (a repeat that does not finish is recorded `failed`, the run continues).

## Known Stubs

None. The fake components appear only through the `overrides` argument of `report_e2e.main` and `inprocess_settings` (tests); the command lines have no switch that enables them.

## Threat Flags

None beyond the plan's register. T-17-36-01 (in-process app writing production stores): every writable Settings path is explicit, absolute and checked to lie inside the temporary store; tested for each load and for both command lines; the session production-store guard passed. T-17-36-02 (a failed tile hiding contention): failures counted with status codes, gate 0 failures, tested. T-17-36-03 (test-split slides): `assert_not_test_slide` before any copy, lease or app start, tested for P4 and P5.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

17-39 can register `report-e2e/1.0` and `viewer-load/1.0` when it first commits a systems JSON; 17-44 runs P4 and P5 after the joint freeze (choose `--trigger-stage` first, see Findings); 18-22 reads the pointers 17-44/17-47 write into `systems_v1.json`.

## Self-Check: PASSED

- Files exist: `experiments/benchmarks/report_e2e.py`, `experiments/benchmarks/viewer_responsiveness.py`, `experiments/tests/test_benchmarks_smoke.py`.
- Commits found in git log: 3d3a801, 941ed46, 3dfa751, c51d26f, 0541b18, 15c07ba.
- Plan verify re-run: `tests/test_benchmarks_smoke.py tests/test_eval_store_guard.py` 50 passed; ruff clean.
