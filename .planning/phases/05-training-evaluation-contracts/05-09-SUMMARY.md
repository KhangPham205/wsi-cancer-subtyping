---
phase: 05-training-evaluation-contracts
plan: 09
subsystem: runtime
tags: [gpu-lease, flock, ollama-unload, vram-headroom, arbitration]

requires:
  - phase: 05-training-evaluation-contracts
    provides: "05-04 gpu_lock_path, FileLock, pid_alive, proc_start_ticks"
provides:
  - "wsi_ai.runtime.gpu_lease: GpuLease, LeaseHolder, read_holder, GpuBusyError, GpuLeaseConfigError, unload_ollama_models, UnloadReport, check_cuda_headroom, query_gpu_memory, lease_required, status/unload CLI"
  - "tests/fake_ollama.py FakeOllama test server"
affects: [05-10, 05-11, 05-03, phase-08, phase-11, phase-12, phase-13, phase-14, phase-17]

actuals:
  tokens: 21000
  tasks: 3
  commits: 3
plan_head_before: e7e6422ecc2cc6a311dc7ca62de741cca2f2c0ef
plan_head_after: 61bc866

tech-stack:
  added: []
  patterns: ["flock + atomic JSON holder sidecar with pid/start-tick staleness", "loopback-only urllib opener with empty ProxyHandler"]

key-files:
  created:
    - src/ai/wsi_ai/runtime/gpu_lease.py
    - src/ai/tests/fake_ollama.py
    - src/ai/tests/test_gpu_lease.py
  modified: []

key-decisions:
  - "lease_required: mode 'on' is True for any device string; unknown device strings raise only in auto mode"
  - "Sidecar JSON carries an extra 'schema' key beyond the LeaseHolder fields"

requirements-completed: [RUN-01]

coverage:
  - id: D1
    description: "GpuLease flock + holder sidecar, lease_timeout with holder message, stale-holder detection"
    requirement: RUN-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_gpu_lease.py#test_second_lease_same_process_times_out_with_holder"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_gpu_lease.py#test_lock_released_on_process_kill"
        status: pass
    human_judgment: false
  - id: D2
    description: "Ollama unload helper (loopback-only, proxy-proof, never pulls) against FakeOllama"
    requirement: RUN-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_gpu_lease.py#test_unload_unloads_all_and_polls"
        status: pass
    human_judgment: false
  - id: D3
    description: "nvidia-smi headroom check and lease_required policy"
    requirement: RUN-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_gpu_lease.py#test_headroom_ok_retry_and_fail"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_gpu_lease.py#test_lease_required_matrix"
        status: pass
    human_judgment: false

duration: 20min
completed: 2026-10-10
status: complete
---

# Phase 5 Plan 09: GPU Lease Summary

**Torch-free flock GPU lease with holder sidecar and stale-holder detection, loopback-only Ollama unload (never pulls), nvidia-smi headroom gate, and the lease_required policy, tested against a stdlib FakeOllama.**

## Accomplishments
- `GpuLease` (flock via `FileLock`, `gpu.lock.json` sidecar schema `gpu-lease-holder/1`), `read_holder` that never probes the flock and ignores dead pids / mismatched start ticks, `GpuBusyError(reason=lease_timeout)` with a path-free holder message, `on_wait` hook, `update_holder`.
- `unload_ollama_models`: `/api/ps` -> `keep_alive: 0` -> poll; foreign models named in the report and a warning; `unload_errors` field for P15; unreachable server reports `reachable=False`.
- `check_cuda_headroom` / `query_gpu_memory` (CUDA_VISIBLE_DEVICES index or UUID mapping), `lease_required` matrix, `status` / `unload` CLI.
- `FakeOllama` stdlib server for this and later phases.

## Task Commits
1. **Task 1: lease end to end (tracer)** - `726c79f`
2. **Task 2: Ollama unload + FakeOllama** - `1e0b088`
3. **Task 3: headroom, lease_required, remaining guarantees** - `61bc866`

(Commits on branch: `git log e7e6422..61bc866`.)

## Test counts
- `test_gpu_lease.py`: 21 tests, all pass on Linux (process-kill and /proc start-tick tests ran; they skip only on win32).
- src/ai full suite: 418 passed / 14 skipped (baseline 397 / 14). Backend `does_not_import_torch`: pass.

## Deviations from Plan
None - plan executed exactly as written.

## Issues Encountered
The worktree sandbox refused `PYTHONPATH=` overrides; `python -m pytest` from `src/ai` resolves `wsi_ai` to the worktree copy (verified), so it was not needed.

## Known Stubs
None.

## Threat Flags
None.

## Next Phase Readiness
05-10 (worker jobs) and 05-11 / 05-03 GPU CLIs can import `wsi_ai.runtime.gpu_lease`. Live Ollama checks remain for 05-16.

## Self-Check: PASSED
