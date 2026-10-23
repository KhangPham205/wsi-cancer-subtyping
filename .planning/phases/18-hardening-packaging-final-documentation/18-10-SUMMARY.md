---
phase: 18-hardening-packaging-final-documentation
plan: 10
subsystem: profiling
tags: [profiling, triage, budgets, perf_triage, profile_api, benchmark, d-06, d-07, d-08, d-09, r-26, r-32]

requires:
  - phase: 18-03
    provides: wsi_ai.committed_json (resolve_pointer, honesty_tokens, git_state, active_test_doubles, write_committed_json)
  - phase: 17-35
    provides: experiments/benchmarks/resource_sampler.ResourceSampler (importable by path on this branch)
  - phase: 10
    provides: heatmap_overhead.json and heatmap_frame_time.json budget sources, screening and model-card routes
provides:
  - src/backend/scripts/perf_triage.py (Source, SOURCES, Budget, BUDGETS B1..B11 plus six informational rows, triage, main)
  - src/backend/scripts/profile_api.py (api-latency/1 in-process profiler, B5 and B11, read-only snapshot, test-double refusal)
  - experiments/benchmarks/benchmark_inference_e2e.py (inference-e2e/1, B10, dry-run plan, test-double refusal)
affects: [18-22 real measurement runs, 18-15 extends test_setup_scripts.py, Phase 17 systems_v1.json pointer reconciliation]

actuals:
  tokens: 28500
  tasks: 3
  commits: 3

tech-stack:
  added: []
  patterns:
    - "row pointers stored as URI fragments (#/a/b) because a bare RFC 6901 pointer is a PATH_LIKE finding in the committed-JSON scan"
    - "summary blocks in producer JSON (summary/B5, summary/B11, summary/spawn_load_share_pct) are the pointer contract perf_triage reads"
    - "gap rows (route absent, id unavailable, writes under processed) instead of guessed measurements"

key-files:
  created:
    - src/backend/scripts/perf_triage.py
    - src/backend/tests/test_setup_scripts.py
    - src/backend/scripts/profile_api.py
    - src/backend/tests/test_profile_api.py
    - experiments/benchmarks/benchmark_inference_e2e.py
    - experiments/tests/test_benchmark_inference_e2e.py
  modified: []

key-decisions:
  - "perf_triage rows carry pointer as a URI fragment (#/entries/cmu1/...): the bare /a/b form fails assert_committed_json_clean as PATH_LIKE (verified); the resolver still takes RFC 6901 pointers"
  - "B5 and B11 are read from a summary block of api_latency_v1.json (summary/B5/p95_ms_max, summary/B5/complete, summary/B11/p95_ms); a within-budget figure from partial route coverage is recorded not_measured, an over-budget partial figure stays over_budget"
  - "Informational rows (LLM decode tok/s and TTFT, embedder runtime, Qdrant memory, ResNet pilot read-wait share, GPU lease live) use status within_budget with verdict n/a and reason 'informational, no budget' because the status enum has no neutral value"
  - "not_measured rows carry honesty_level BLOCKED (the repository's could-not-verify level) and value null; a mixed honesty label is recorded as its lowest level"
  - "B6 falls back to the Phase 4 weasyprint_vi.json 5-page spike when report_render.json is absent, and the reason names it as a spike, not the Phase 15 report path"
  - "profile_api takes explicit Settings with _env_file=None; assistant_dir and audit_db are passed only if the Settings class already has those fields (Phase 14-02 not executed on this branch)"
  - "profile_api in real mode does not call POST followups (router-terminal answer): it writes under the processed dir, so the row is a gap with a reason; measure it on a synthetic root"
  - "benchmark child gets os.environ minus every WSI_* key plus explicit values, WSI_GPU_LOCK_PATH=production lock, WSI_GPU_LEASE_WAIT_S=10 (a busy GPU fails the job fast with gpu_busy instead of waiting 30 min)"
  - "spawn plus model load for B10 is the time from the POST to the first observed compute stage (mil_inference, result_reused or completed), at the 0.25 s poll resolution; the share is the sum over jobs whose stage was observed"

patterns-established:
  - "Producer scripts expose a pointer-friendly summary block; the aggregator never computes over rows"
  - "Real-mode measurement scripts refuse on active_test_doubles(os.environ) before touching any directory or process"

requirements-completed: [DOC-01]

coverage:
  - id: D1
    description: "perf_triage holds the SOURCES table and the D-07 budgets B1..B11 verbatim plus informational rows, writes a guard-clean bottlenecks/1 file, marks missing artefacts, unresolvable pointers and partial coverage not_measured with the owner phase, applies budgets at the boundary and records mixed honesty labels as the lower level"
    requirement: DOC-01
    verification:
      - kind: unit
        ref: "src/backend/tests/test_setup_scripts.py (9 tests: test_perf_triage_marks_missing_artefacts_not_measured, test_perf_triage_applies_budgets, over-budget fix verdict, partial coverage, mixed honesty, unresolvable pointer, malformed input exit 2, D-07 table, system-measurement scope)"
        status: pass
      - kind: other
        ref: "python src/backend/scripts/perf_triage.py --out <tmp>/b.json from the repo root: exit 0, B1..B11 all present (17 rows: 9 within_budget, 8 not_measured)"
        status: pass
    human_judgment: false
  - id: D2
    description: "profile_api times the B5 and B11 routes in-process over explicit Settings, writes api-latency/1 with route templates only, fails on any change of the profiled data or processed directory and refuses real mode while a test double is on"
    requirement: DOC-01
    verification:
      - kind: unit
        ref: "src/backend/tests/test_profile_api.py (10 tests: test_profile_api_smoke_on_synthetic_app, seeded-root measurement, read-only snapshot, run-modifies-dir failure, test_profile_api_refuses_real_mode_with_test_doubles, .env isolation, cprofile location, absolute root, perf_triage pointer contract)"
        status: pass
    human_judgment: false
  - id: D3
    description: "benchmark_inference_e2e selects development-partition slides only, copies manifests and caches to a temp processed dir, spawns the server child with a scrubbed env and temp cwd, initialises no CUDA, writes role-labelled inference-e2e/1 and refuses a real run while a test double is on"
    requirement: DOC-01
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmark_inference_e2e.py (13 tests: test_benchmark_inference_e2e_dry_run_plan, test_benchmark_inference_e2e_refuses_with_test_doubles, selection, copy, child env and cwd, stage times, payload, resource fallback, torch-free import)"
        status: pass
    human_judgment: false
  - id: D4
    description: "The real-data measurement runs (api_latency_v1.json, inference_e2e_v1.json, bottlenecks_v1.json) and the Phase 17 systems_v1.json / Phase 15 report_render.json pointer names are confirmed in 18-22"
    verification: []
    human_judgment: true
    rationale: "No real data, GPU, dispatcher or committed JSON was used here by design; the pointer names for artefacts that later plans write are contract assumptions that the owners' SUMMARY files must confirm"

duration: 17min
completed: 2026-10-23
status: complete
---

# Phase 18 Plan 10: Profiling and Triage Tooling Summary

**Budget aggregator (B1..B11 with honest not_measured gaps), in-process API latency profiler with a read-only snapshot proof, and a vision-predict end-to-end benchmark, each refusing real mode while a test double is on and each smoke-tested on synthetic inputs only.**

## Performance

- **Duration:** about 17 min (first scratch output 16:12 +0700, last task commit 16:20, then verification and this summary)
- **Started:** 2026-10-23T09:05:00Z (approximate; the start time was not captured at spawn)
- **Completed:** 2026-10-23T09:25:00Z
- **Tasks:** 3 (Task 1 was the tracer; its verify was re-run and passed before Tasks 2 and 3)
- **Files modified:** 6 created, 0 modified

## Accomplishments

- `perf_triage.py`: `SOURCES` (`Source(id, path, json_pointer, unit, owner_phase)` plus honesty, n and completeness extractors), `BUDGETS` B1..B11 verbatim from D-07 plus six informational rows, `triage()` and `main()`. Against today's committed artefacts it yields 17 rows: B1, B4 and B6 (Phase 4 spike fallback) are within budget, B2, B3, B5, B7..B11 are `not_measured` with their owner phase because `systems_v1.json`, `api_latency_v1.json`, `inference_e2e_v1.json` do not exist yet.
- `profile_api.py`: TestClient over explicit Settings, temp jobs/assistant/audit, dispatcher and worker off, `_env_file=None`; one warm-up plus `--repeats` timed requests per route; `(relpath, size, mtime_ns)` snapshot of the data and processed dirs fails the run; `--cprofile` writes `.pstats` under the runs dir only; `--synthetic DIR` is always SYNTHETIC-TESTED.
- `benchmark_inference_e2e.py`: frozen-split development filter (lowest `slide_id` first, test slides never selected), cache-miss-forcing temp processed copy, uvicorn child with scrubbed env, peak RSS/VRAM via Phase 17's `ResourceSampler` (present on this branch) or the `/proc` plus `nvidia-smi` fallback, `--dry-run` plan with role labels only.
- 32 new tests (9 + 10 + 13), all passing; ruff F,B clean on the three scripts and three test files.

## Task Commits

1. **Task 1 (tracer): perf_triage with guard-clean bottlenecks/1 output** - `eec6dd4` (feat)
2. **Task 2: profile_api with synthetic smoke tests** - `242be73` (feat)
3. **Task 3: benchmark_inference_e2e with dry-run smoke tests** - `04254c7` (feat)

**Plan metadata:** the commit of this SUMMARY (docs). Tracer gate: Task 1's verify was re-run after its commit (9 passed) and passed, so the expansion tasks followed without a checkpoint (user-approved auto-mode branch).

## Files Created/Modified

- `src/backend/scripts/perf_triage.py` - budget aggregator, torch-free
- `src/backend/tests/test_setup_scripts.py` - generic `_load_script(name)` loader plus the 9 triage tests (18-15 adds its two tests here)
- `src/backend/scripts/profile_api.py` - in-process API latency profiler
- `src/backend/tests/test_profile_api.py` - profiler smoke, refusal and read-only tests
- `experiments/benchmarks/benchmark_inference_e2e.py` - B10 benchmark
- `experiments/tests/test_benchmark_inference_e2e.py` - dry-run, refusal, selection and wiring tests

## Decisions Made

See `key-decisions` above. The two that later plans must know: row pointers are URI fragments (`#/...`), and the producers' `summary` blocks (`summary/B5`, `summary/B11`, `summary/spawn_load_share_pct`) are the pointer contract for B5, B11 and B10.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] RFC 6901 pointers in committed rows fail the committed-JSON scan**
- **Found during:** Task 1 (designing the row `pointer` field)
- **Issue:** `assert_committed_json_clean({"pointer": "/entries/cmu1/x"})` raises `PrivacyLeakError` (PATH_LIKE, absolute-path shape), so the plan's `pointer` field cannot hold a bare pointer in a file that must pass `write_committed_json`.
- **Fix:** rows store the URI-fragment form `#/entries/cmu1/...` (RFC 6901 section 6), which passes; the resolver is unchanged.
- **Files modified:** src/backend/scripts/perf_triage.py (part of Task 1)
- **Verification:** `test_perf_triage_applies_budgets` asserts the pointer text and that `main` writes through the guard.
- **Committed in:** eec6dd4

### Plan or instruction discrepancies (no code deviation)

- The orchestrator note says `test_setup_scripts.py` already exists; it did not (not in the working tree or in git history), so Task 1 created it, as the plan itself states. No existing tests were touched.
- `Settings` has no `assistant_dir` or `audit_db` field on this branch (14-02 is unexecuted); `profile_api` passes them only when the fields exist. Temp jobs are always passed.
- Four of the six B5 routes (assistant status, insight GET, evidence chunk, router-terminal answer) do not exist yet, and the evidence route's ids are not discoverable: they are gap rows (`status_codes: {}`, reason with owner), so the B5 summary is `complete: false` today.

**Total deviations:** 1 auto-fixed (1 bug), 0 extra files touched beyond the plan's list.
**Impact on plan:** the fix is required for the plan's own guard-clean output requirement; no scope change.

## Issues Encountered

- Handled warning in test logs: `OpenSlideCache construction failed; using default cache` (OpenSlide < 4.0 on this host); `SlideManager` already falls back. Not related to this plan.
- Nothing flaked. Only the commands named by the plan were run, plus `ruff` on touched files and, as a cheap sanity check, `experiments/tests/test_benchmark_json_hygiene.py`, `test_benchmarks_smoke.py` (30 passed) and `src/backend/tests/test_repo_hygiene*.py` (passed); the five-suite gate is the orchestrator's.

For the orchestrator's issues review:
1. The pointer names for `systems_v1.json` (`/scenarios/P4|P5|P6|P6a/...`), `report_render.json` (`/summary/render_ms_max`) and the producers' summary blocks are this plan's assumption of the owners' contracts; they need to be reconciled with 17-44/17-47 and 15-03 output before 18-22 (a wrong name gives an honest `not_measured`, never a wrong number).
2. `profile_api.discover_ids` cannot yet find `index_id`/`chunk_id` (evidence route) and the router-terminal answer is skipped in real mode (it writes under processed); 18-22 should extend both once the Phase 14 routes exist.
3. B10 `spawn_load_share_pct` is measured at 0.25 s poll resolution; a job that finishes between two polls without an observed compute stage is excluded from the share (`jobs_with_stage_observed` says how many were used).

## Known Stubs

None. Gap rows for absent routes are deliberate and carry a reason; no value is hardcoded or mocked into a result.

## Threat Flags

| Flag | File | Description |
|------|------|-------------|
| threat_flag: loopback-listener | experiments/benchmarks/benchmark_inference_e2e.py | The real run (not executed here) binds a uvicorn child to 127.0.0.1 on an ephemeral port for the duration of the benchmark, with no `.env` read and a scrubbed `WSI_*` environment; not a new product endpoint |

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 18-22: run `profile_api.py --repeats 30 --cprofile`, `benchmark_inference_e2e.py --model-id <deployed> --slides 3 --runs 3` and `perf_triage.py` on the real data after confirming the pointer names above.
- Nothing was committed to `experiments/benchmarks/*.json`, nothing written under `experiments/runs/`, no GPU lease taken, no CUDA initialised, no dispatcher or worker started.

## Self-Check: PASSED

- Created files exist: perf_triage.py, profile_api.py, benchmark_inference_e2e.py, test_setup_scripts.py, test_profile_api.py, test_benchmark_inference_e2e.py (all FOUND).
- Commits exist: eec6dd4, 242be73, 04254c7 (all FOUND in `git log`).
- Plan verification re-run after the last task: `pytest tests/test_setup_scripts.py -k perf_triage` (9 passed), `pytest tests/test_profile_api.py` (10 passed), `pytest tests/test_benchmark_inference_e2e.py` (13 passed), ruff F,B on the three scripts clean; `perf_triage.py --out <tmp>` exits 0 with B1..B11 present; `grep -c "api-latency/1" profile_api.py` = 2.
- `git stash list` empty; no uvicorn or other background process left; `.vscode/` untouched.

---
*Phase: 18-hardening-packaging-final-documentation*
*Completed: 2026-10-23*
