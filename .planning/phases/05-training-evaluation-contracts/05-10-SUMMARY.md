---
phase: 05-training-evaluation-contracts
plan: 10
subsystem: runtime
tags: [gpu-session, post-init-headroom, worker-arbitration, jobs-dir-guard, xr-08]
requires: [05-04, 05-09]
provides:
  - gpu_session context manager (lease, unload, headroom, policy)
  - post-init VRAM policy in resolve_device
  - worker lease wiring with D-49 guard, gpu_busy and path_config error codes
affects: [05-11, 05-03]
key-files:
  created:
    - src/ai/wsi_ai/runtime/gpu_session.py
    - src/ai/tests/test_worker_gpu_arbitration.py
    - src/ai/tests/test_device_headroom.py
    - src/ai/tests/test_gpu_session.py
  modified:
    - src/ai/wsi_ai/runtime/device.py
    - src/ai/wsi_ai/workers/analysis_worker.py
    - src/ai/wsi_ai/runtime/__init__.py
requirements-completed: [RUN-01]
status: complete
commits: 2
plan_head_before: ade975f6f2c02bb0618843e21c549f5e63cc970c
plan_head_after: c3416a059c57b8e50553b3133615a4129646a9d9
actuals:
  tokens: 28000
  tasks: 3
  commits: 2
completed: 2026-10-10
---

# Phase 5 Plan 10: GPU session and worker arbitration Summary

One `gpu_session` order (lease, Ollama unload, nvidia-smi pre-init check, post-init mem_get_info policy) now wraps GPU worker jobs, with gpu_busy/path_config recorded as ordinary job failures and no CPU fallback.

## Accomplishments
- `gpu_session.py`: `gpu_session`, `GpuSession.summary()` (path-free), `GPU_BUSY_EXIT_CODE = 5`, `add_gpu_lease_arguments`, `validate_lease_mode`; torch only inside `_torch_cuda_available`.
- `device.py`: `verify_cuda_headroom`, `set/get_cuda_headroom_policy`; `resolve_device` verifies only while `memory_reserved == 0`.
- `analysis_worker.main`: `worker_gpu_lock_path(args.db)` guard first, then `gpu_session(mode="on")` around feature_extraction/inference; `classify_error` rows `gpu_busy`, `path_config` (path-free message); module top still imports only job_store.
- Observed session event order (CUDA): lease_acquired, unloading_llm, unload, headroom_checked, policy_set, body, policy_restored, lease_released (also on body exception).

## Test counts
- src/ai: 481 passed / 14 skipped (baseline 463/14; +18 new: worker_gpu_arbitration 7, device_headroom 5, gpu_session 7... counted by suite delta).
- src/backend: only the 4 known worktree-artifact failures in test_paths_parity (processed_dir resolves inside worktree); no others.
- Torch-free import check passes.

## Deviations from Plan
Tasks 2 and 3 were committed together in one commit (c3416a0) because `gpu_session.py` carried both the headroom steps and the CLI helpers; TDD RED commits were not made separately (tests and implementation landed together). No Rule 1-4 deviations otherwise.

## Commits
- 98e0789: feat(05-10) worker lease, D-49 guard, gpu_busy/path_config (Task 1)
- c3416a0: feat(05-10) two-stage headroom, CLI helpers, no-CPU-fallback tests (Tasks 2-3)

## Known Stubs
None.

## Self-Check: PASSED
