---
phase: 17-rag-safety-systems-evaluation
plan: 37
subsystem: evaluation
tags: [gpu-arbitration, p6, p7, unsafe-opt-in, abort-thresholds, timeouts, evaluator-throughput, d-45, d-47]

requires:
  - phase: 17-rag-safety-systems-evaluation
    provides: "17-35 resource_sampler (ResourceSampler on_sample hook, ollama_runner_pids, build_systems_record, not_run_record, write_systems_json, eval_systems_lease)"
  - phase: 17-rag-safety-systems-evaluation
    provides: "17-36 viewer_responsiveness (inprocess_settings, sample_requests, busy_requests, _submit) and report_e2e (find_source, check_slides, StageTracker)"
  - phase: 17-rag-safety-systems-evaluation
    provides: "17-16 nli (StubNliScorer) / nli_mdeberta (MDebertaNliScorer) and 17-18 judge (SeleneJudge) with src/ai/tests/fake_selene.py"
  - phase: 14-assistant-service-integration
    provides: "job lanes, PriorityYielder and prepare_features --yield-to-jobs (merged by the 2026-10-25 dev merge)"
provides:
  - "experiments/benchmarks/gpu_arbitration.py: P6 --policy lease_unload|llm_cpu_only|none, --unsafe-cpu-llm, --unsafe-no-arbitration, --user-approval-ref, --timeout-s, --run; systems/gpu_arbitration.json and resource_trace_p6a|b|c.csv"
  - "experiments/benchmarks/evaluator_throughput.py: P7 --run, --dry-run-fake; flat systems/evaluator_throughput.json"
  - "experiments/tests/test_benchmarks_smoke.py: 19 new tests (70 in file)"
affects: [17-39, 17-44]

actuals:
  tokens: 28300
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Injected runners/SIGTERM/unload (Hooks) so no test touches a real process, model or Ollama; injected runners REQUIRE injected SIGTERM and unload hooks"
    - "ONE record per P6 part: sub-scenarios are tagged repeat rows plus <sub_scenario>.<metric> by_metric blocks with a unit"
    - "Hard per-repeat timeout on a daemon worker thread with cooperative cancel (event + registered cancel actions) and an abandon-after-grace fallback"
    - "A part that cannot run is {status: not_run, reason}, never an invented number"

key-files:
  created:
    - experiments/benchmarks/gpu_arbitration.py
    - experiments/benchmarks/evaluator_throughput.py
  modified:
    - experiments/tests/test_benchmarks_smoke.py

key-decisions:
  - "P7 file shape is the FLAT form (systems_summary _FLAT_EVALUATOR): {schema evaluator-throughput/1.0, run_id, commit, measured_at, honesty_level, host, background, options, nli: {pairs_per_s, peak_rss_mib, ...}, selene: {items_per_s, ...}}; not a p7 scenario record"
  - "gpu_arbitration.json holds one record per policy (p6a_lease_unload, p6b_llm_cpu_only, p6c_none, all with options.policy); the three lease_unload sub-scenarios live INSIDE the single p6a record (rows tagged sub_scenario, summary.by_metric keys '<sub>.<metric>' with units ms, patches/s, tok/s, count)"
  - "Stale plan context corrected: prepare_features.py has no --gpu-lock flag; its lock is $WSI_JOBS_DIR/gpu.lock, so the sub-scenario child gets WSI_JOBS_DIR=<store>/jobs plus --jobs-db <store>/jobs/jobs.sqlite3 (and --gpu-lease on|off is a mode, not a path); P6 (c) is prepare_features --gpu-lease off with Qwen resident"
  - "The guard acts inside the 200 ms on_sample hook (not after the driver wakes up): SIGTERM to the direct children of 'ollama serve' only (never deeper descendants, never pid 1 or this process), then keep_alive 0 unload, then cancel; once, each step isolated"
  - "No job-cancel API exists in the app, so the extraction job is cancelled by SIGTERM to its worker pid read from the temp jobs DB, and only when that pid is a child of this process; prepare_features children are terminated through their own Popen"
  - "An aborted or failed repeat is never a measurement: summaries use completed rows only; an aborted record has summary n = 0 (reason 'n = 0'), record-level status 'aborted' and reason 'aborted (memory)' (17-39 headlines it as 'not run: aborted (memory)')"
  - "A dry run of P7 needs --systems-dir and an explicit --ollama-host (the default live Ollama is never contacted) and never writes into a run directory"

patterns-established:
  - "Pattern: unsafe benchmark modes are refused at three levels (flag, non-empty privacy-clean approval reference, RAM preconditions) and the default invocation writes an honest not_run record"

requirements-completed: [EVR-05]

coverage:
  - id: D1
    description: "P6 (b) and (c) are opt-in: 'not run (risk)' by default, exit 2 for the flag without --user-approval-ref, 'not run (insufficient RAM)' below 7 GiB MemAvailable or 1.5 GiB SwapFree, a flag of another policy refused"
    requirement: "EVR-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmarks_smoke.py#test_cpu_llm_policy_requires_flag_approval_and_ram_preconditions, #test_unsafe_policy_requires_flag, #test_cpu_llm_policy_runs_with_flag_ref_and_enough_ram"
        status: pass
    human_judgment: false
  - id: D2
    description: "Absolute abort guard on the 200 ms sampler: MemAvailable < 1.5 GiB or SwapFree < 256 MiB triggers SIGTERM to the ollama serve child, the unload and the job cancel once each; recorded 'aborted (memory)' with the trace; no relative rule; a failing step does not skip the next"
    requirement: "EVR-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmarks_smoke.py#test_arbitration_guard_aborts_on_absolute_thresholds, #test_arbitration_guard_thresholds_are_absolute, #test_arbitration_guard_isolates_a_failing_step, #test_runner_pid_is_the_child_of_ollama_serve_only"
        status: pass
    human_judgment: false
  - id: D3
    description: "Per-repeat hard timeout (default 1200 s): a hang is a failed row with outcome 'hang'; gpu_busy, other errors and a refused job are outcomes with codes; a busy eval_systems lease is exit 4"
    requirement: "EVR-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmarks_smoke.py#test_arbitration_timeout_counts_hang_as_failure, #test_timeout_default_is_twenty_minutes, #test_gpu_contention_is_an_outcome_not_a_crash, #test_busy_production_style_lease_is_exit_4_not_a_crash, #test_p6_refused_extraction_is_an_error_code_not_a_crash"
        status: pass
    human_judgment: false
  - id: D4
    description: "lease_unload writes ONE p6a record (3 sub-scenarios x 3 repeats, per-sub-scenario by_metric); the in-process drivers run on the real app over fake components; the prepare_features child is pointed at the temp store with WSI_JOBS_DIR and --jobs-db"
    requirement: "EVR-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmarks_smoke.py#test_lease_unload_is_one_p6a_record_with_per_sub_scenario_metrics, #test_prepare_features_command_uses_jobs_db_and_a_jobs_dir_env_not_a_lock_flag"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_benchmarks_smoke.py#test_p6_contention_row_over_two_jobs_on_the_real_app"
        status: pass
    human_judgment: false
  - id: D5
    description: "evaluator_throughput.py measures NLI pairs/s and peak RSS (CPU only) and Selene items/s after verify(), under the eval_systems lease, into a flat file; a missing part is a not_run entry"
    requirement: "EVR-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmarks_smoke.py#test_evaluator_throughput_dry_run, #test_evaluator_throughput_holds_the_eval_systems_lease, #test_evaluator_throughput_refusals_exit_2, #test_evaluator_throughput_missing_selene_is_recorded_not_invented"
        status: pass
    human_judgment: false
  - id: D6
    description: "17-39 consumer contract: systems_summary recognises P6 parts a, b, c (measured, not run (risk), not run (insufficient RAM), aborted (memory)) and P7 from the files these scripts write, with no SummaryError"
    requirement: "EVR-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmarks_smoke.py#test_p6_and_p7_files_are_read_by_systems_summary"
        status: pass
    human_judgment: false
  - id: D7
    description: "The real runs: lease_unload against the real Ollama, GPU, slides and models; the prepare_features_yield sub-scenario; P6 (b)/(c) if the user approves; the real mDeBERTa and Selene measurements"
    requirement: "EVR-05"
    verification: []
    human_judgment: true
    rationale: "No real Ollama, GPU, slide, model or evaluator weights were touched (the data tree is being rebuilt and the GPU lease is held by the user's extraction); the real rig is code-reviewed and shares the tested paths but is first exercised at 17-44 after the joint freeze"

duration: ~75 min
completed: 2026-10-26
status: complete
---

# Phase 17 Plan 37: GPU arbitration (P6) and evaluator throughput (P7) Summary

**gpu_arbitration.py measures the shipped lease-and-unload policy as one p6a record (insight-then-extraction, the reverse, and a prepare_features --yield-to-jobs batch, 3 repeats each) and keeps the CPU-LLM and no-lease comparison modes off unless explicitly approved, with absolute 200 ms memory abort thresholds and a 20-minute hang timeout; evaluator_throughput.py times NLI pairs/s with peak RSS (CPU only) and Selene items/s into a flat file; both are smoke-tested on injected runners, a fake /proc and FakeSeleneServer and read cleanly by 17-39's systems_summary.**

## Performance

- **Duration:** about 75 min
- **Completed:** 2026-10-26
- **Tasks:** 2 (Task 1 tracer, Task 2 TDD)
- **Files:** 2 created (gpu_arbitration.py, evaluator_throughput.py), 1 modified (test_benchmarks_smoke.py, 19 new tests)
- **Commits:** 3 task commits (feat, test RED, feat GREEN)

## Accomplishments

- `gpu_arbitration.py` with `--policy lease_unload|llm_cpu_only|none`: (a) always runs; (b) and (c) are `not run (risk)` without `--unsafe-cpu-llm` / `--unsafe-no-arbitration`, exit 2 for the flag without a non-empty, path-free `--user-approval-ref`, and (b) additionally needs MemAvailable >= 7 GiB and SwapFree >= 1.5 GiB (`not run (insufficient RAM)`).
- `ArbitrationGuard` as the `ResourceSampler` `on_sample` hook: MemAvailable < 1.5 GiB or SwapFree < 256 MiB (absolute, no relative rule) fires, once, SIGTERM to the direct child of `ollama serve`, the `keep_alive: 0` unload and the job cancel; the record is `aborted (memory)` with the trace.
- Per-repeat hard timeout (default 1200 s) on a worker thread: a hang is a failed row (`hang`, code `scenario_timeout`), contention is `gpu_busy`, a refused job is `job_refused`, any other exception is `internal_error` without its message; a busy `eval_systems` lease is exit 4.
- Real in-process drivers for the sub-scenarios (fresh store and application per repeat under `p6_store/<sub>/rep<i>/`), tile p95 sampled during the contention, decode tok/s read from the repeat's own audit database, patches/s and OOM events from the extraction job runtime or the prepare report.
- `evaluator_throughput.py`: NLI pairs/s over a fixed pair set with peak RSS (`VmHWM`) and `CUDA_VISIBLE_DEVICES=''`; Selene items/s after `verify()` and one warm-up call; both under the `eval_systems` lease; flat output file.
- Cross-plan check: the files the scripts write give P6 parts a (measured), b and c (not run with the plan's reason strings, or `aborted (memory)`) and P7 through `systems_summary._collect` and `build_systems_v1`, and `write_systems_v1(..., allow_synthetic=True)` accepts the result.

## Task Commits

1. **Task 1 (tracer): gpu_arbitration.py, opt-ins, guard, timeout** - `7c5fafd` (feat)
2. **Task 2 RED: failing tests for P7 and the systems_summary read contract** - `2792255` (test; the 5 tests errored on the missing module)
3. **Task 2 GREEN: evaluator_throughput.py plus real-app plumbing tests** - `5de2edb` (feat)

**Tracer re-verify (autonomous gate, "Approved, no more stops" from the user):** after `7c5fafd` the plan's `<verify>` was re-run end to end: `tests/test_benchmarks_smoke.py` 61 passed and `gpu_arbitration.py --help` lists `--unsafe-cpu-llm`, `--unsafe-no-arbitration` and `--user-approval-ref`. "Tracer verified end-to-end — expanding."

**Plan metadata:** the commit of this SUMMARY.

## Files Created/Modified

- `experiments/benchmarks/gpu_arbitration.py` - P6 policies, opt-in gate, abort guard, timeout, drivers, record and file merge
- `experiments/benchmarks/evaluator_throughput.py` - P7 NLI and Selene throughput, flat file
- `experiments/tests/test_benchmarks_smoke.py` - the 5 plan-named tests plus 14 more (70 tests in the file, all passing)

## Decisions Made

See `key-decisions` in the frontmatter. In short: flat P7 file; one record per P6 policy with the lease_unload sub-scenarios inside p6a; env var plus `--jobs-db` instead of a non-existent `--gpu-lock`; the guard acts in the hook; cancel by worker pid only for a child of this process; aborted and failed repeats are never measurements.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Stale plan context: prepare_features.py has no `--gpu-lock` flag**
- **Found during:** Task 1 (reading `prepare_features.py`)
- **Issue:** The plan says the sub-scenario CLIs get `--jobs-db` and `--gpu-lock` at the temp store. The 14-01/14-02 merge added `--yield-to-jobs`, `--jobs-db` and `--gpu-lease {auto,on,off}` (a mode), but its lock path is `wsi_ai.runtime.paths.gpu_lock_path()` = `$WSI_JOBS_DIR/gpu.lock`.
- **Fix:** the child gets `WSI_JOBS_DIR=<store>/jobs` in its environment plus `--jobs-db <store>/jobs/jobs.sqlite3`; P6 (c) uses `--gpu-lease off`.
- **Files modified:** experiments/benchmarks/gpu_arbitration.py
- **Verification:** `test_prepare_features_command_uses_jobs_db_and_a_jobs_dir_env_not_a_lock_flag`
- **Committed in:** 7c5fafd, 5de2edb

**2. [Rule 2 - Missing critical] Safety additions beyond the plan text**
- **Found during:** Task 1 (threat model T-17-37-01..04)
- **Issue:** the plan did not say what an injected runner may reach, how an approval reference is validated, how a job is cancelled (the app has no cancel API) or what the guard does with unreadable samples.
- **Fix:** injected runners require an injected SIGTERM and unload (otherwise usage error, so a test can never signal the real runner or unload the live Ollama); the approval reference must be non-empty, <= 120 characters and pass the privacy scan; a stray unsafe flag of another policy is refused; the job cancel is a SIGTERM to the worker pid only when it is a child of this process; the guard counts checked and unreadable samples in the record (`guard` block) so a blind guard is visible; the runner pid is the direct child of `ollama serve` only.
- **Files modified:** experiments/benchmarks/gpu_arbitration.py
- **Verification:** `test_runner_pid_is_the_child_of_ollama_serve_only`, `test_arbitration_guard_thresholds_are_absolute`, `test_cpu_llm_policy_requires_flag_approval_and_ram_preconditions`
- **Committed in:** 7c5fafd

**3. [Rule 1 - Bug] A refused job submission would have been an anonymous internal error**
- **Found during:** Task 2 (real-app plumbing test: the application answers HTTP 409 `encoder_unavailable` to the extraction job without weights)
- **Issue:** `viewer_responsiveness._submit` raises `LoadSubmitError`, which carries no error code, so the row would have said `internal_error`.
- **Fix:** `Arena.submit` maps it to `JobRefused` with the code `job_refused`.
- **Files modified:** experiments/benchmarks/gpu_arbitration.py
- **Verification:** `test_p6_refused_extraction_is_an_error_code_not_a_crash`
- **Committed in:** 5de2edb

**4. [Interpretation] Extra flags and output switches**
- The plan lists `--policy`, the two unsafe flags, `--user-approval-ref`, `--timeout-s` and `--run`; they are present exactly as named. Added for the real rig and for dry runs: `--systems-dir` (a dry run needs an explicit scratch directory, never a run directory or experiments/benchmarks), `--slide-id` (repeatable), `--processed-dir`, `--data-dir`, `--weights-dir`, `--models-dir`, `--indexes-dir`, `--knowledge-dir`, `--task-config`, `--label-csv`, `--cmu1`, `--language`, `--model`, `--ollama-host`, `--gpu-lock`, `--repeats`, `--abort-grace-s`, `--poll-s`, `--settle-s`. P7 gains `--systems-dir`, `--ollama-host`, `--evaluators-dir`, `--pairs`, `--selene-items`, `--gpu-lock`; `--run` accepts a run id or a run directory like systems_summary, and `--dry-run-fake` refuses `--run`.

---

**Total deviations:** 3 auto-fixed (1 blocking, 1 missing-critical, 1 bug) plus 1 interpretation note
**Impact on plan:** all necessary for correctness and for the no-real-process/no-live-Ollama guarantees; no scope creep.

## TDD Gate Compliance

Task 2 carries `tdd="true"`: RED `2792255` (test) precedes GREEN `5de2edb` (feat). The RED run showed 5 errors, all `ModuleNotFoundError: evaluator_throughput` at the module fixture (a new script, as for 17-35), not assertion failures; GREEN passes all 5. Task 1 is a tracer (no RED commit by design).

## Issues Encountered

- The real rig could not be exercised: the data tree is being rebuilt, the production GPU lease is held by the user's extraction and a live Ollama must not be touched. The drivers are tested on the real in-process app over the Phase 14 fake components (contention row on two jobs, store layout, refused extraction) and on injected runners; extraction itself needs installed encoder weights (without them the app answers HTTP 409), so the extraction, `prepare_features_yield`, `llm_cpu_only` and `none` drivers are first run for real at 17-44.
- Auto-mode classifier denied one command that mixed `--help` with a real-mode invocation of `evaluator_throughput.py`; only `--help` was run (it imports cleanly under `"$EPY"`). Nothing was measured outside the tests.

## Known Stubs

None. Real-rig paths that were not exercised are listed under Next Phase Readiness as UNVERIFIED, not stubbed.

## Threat Flags

| Flag | File | Description |
|------|------|-------------|
| threat_flag: process-signal | experiments/benchmarks/gpu_arbitration.py | `terminate_job_worker` reads a worker pid from the temporary jobs database and SIGTERMs it, only if that pid is a child of the benchmark process (same intent as T-17-37-04; not in the plan's register by name) |

## User Setup Required

None - no external service configuration required. User actions 8 and 12 (approve P6 (c) / (b)) stay open for 17-44; without them both records read `not run (risk)`.

## Next Phase Readiness

For 17-44 (real runs), `"$PY"` is the backend venv, `"$EPY"` the eval venv:

- `"$PY" experiments/benchmarks/gpu_arbitration.py --policy lease_unload --run "$RUN" --slide-id <dev slide A> --slide-id <dev slide B> --task-config <task.yaml> --data-dir ... --weights-dir ... --models-dir ... --label-csv ... [--processed-dir ... --indexes-dir ... --knowledge-dir ...]`. The first slide serves the application (it needs its extraction and inference in `--processed-dir`); the `prepare_features_yield` batch runs over both. The driver takes the production `gpu_lock_path()` as `eval_systems`: nothing else may hold the GPU.
- (b)/(c) default invocations (no unsafe flag) write the `not run (risk)` records into the same `gpu_arbitration.json`; the unsafe forms need `--unsafe-cpu-llm` / `--unsafe-no-arbitration` plus `--user-approval-ref "<short reference>"` and, for (b), 7 GiB MemAvailable and 1.5 GiB SwapFree at start.
- `"$EPY" experiments/benchmarks/evaluator_throughput.py --run "$RAG"` (needs the evaluator weights installed under `<data>/models/evaluators` and the Selene tag pulled; the Selene part unloads every Ollama model first).
- UNVERIFIED until then: the stage names used for `wait_ms` (`unloading_llm` ... for extraction, `retrieving` ... for insight jobs), whether the temporary processed copy leaves features to extract for the `prepare_features_yield` batch (cache hits give no patches/s; `read_prepare_report` records only extracted slides), and the `prepare_features` exit codes mapped to `gpu_busy` (exit 5).
- 17-39 reads both files as they are: `gpu_arbitration.json` scenarios `p6a_lease_unload`, `p6b_llm_cpu_only`, `p6c_none` (one record each, `options.policy` set) and the flat `evaluator_throughput.json`.

## Self-Check: PASSED

- Files: `experiments/benchmarks/gpu_arbitration.py`, `experiments/benchmarks/evaluator_throughput.py`, `experiments/tests/test_benchmarks_smoke.py` exist.
- Commits `7c5fafd`, `2792255`, `5de2edb` found in `git log`.
- Plan verification: `tests/test_benchmarks_smoke.py` 70 passed; `tests/test_systems_summary.py tests/test_benchmark_json_hygiene.py tests/test_eval_store_guard.py tests/test_assistant_isolation.py` 24 passed; `ruff check` clean on the three files; `gpu_arbitration.py --help` lists the three required flags; `evaluator_throughput.py --help` runs under `"$EPY"`.

---
*Phase: 17-rag-safety-systems-evaluation*
*Completed: 2026-10-26*
