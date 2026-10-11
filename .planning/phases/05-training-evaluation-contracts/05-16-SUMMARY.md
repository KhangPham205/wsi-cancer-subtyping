---
phase: 05-training-evaluation-contracts
plan: 16
subsystem: gpu-arbitration
tags: [live-verification, real-verified, ollama, gpu-lease, r-43, run-01]
requires:
  - phase: 05-training-evaluation-contracts
    provides: "05-03 GPU lease runtime; 05-11 gpu_lease_live_check.py closed-schema live script"
provides:
  - "experiments/benchmarks/gpu_lease_live.json: RUN-01 REAL-VERIFIED evidence (passed true, both scenarios completed_cuda on cuda:0, model gone from /api/ps)"
affects: [05-17]
actuals:
  tokens: 900
  tasks: 3
  commits: 1
tech-stack:
  added: []
  patterns: ["read-only preflight, then blocking user approval, then a single measured live run, then guard tests after the window closes"]
key-files:
  created:
    - experiments/benchmarks/gpu_lease_live.json
  modified: []
key-decisions:
  - "RUN-01 reached I+S+R (REAL-VERIFIED): the live check passed on the approved tag qwen2.5:7b-instruct-q4_K_M"
requirements-completed: [RUN-01]
coverage:
  - id: D1
    description: "Live GPU arbitration: a loaded Ollama model plus a CUDA worker job and a CUDA training run end with the model unloaded and the work on cuda, never on CPU"
    requirement: "RUN-01"
    verification:
      - kind: other
        ref: "jq -e '.passed == true and .honesty_level == \"REAL-VERIFIED\" and ([.scenarios[].outcome] | all(. == \"completed_cuda\" or . == \"gpu_busy\"))' experiments/benchmarks/gpu_lease_live.json"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_gpu_lease_cli.py and experiments/tests/test_benchmark_json_hygiene.py (12 passed, 1 skipped)"
        status: pass
    human_judgment: false
duration: 3min
completed: 2026-10-11
status: complete
---

# Phase 5 Plan 16: RUN-01 Live GPU-Arbitration Check Summary

**RUN-01 verified live (I+S+R): with qwen2.5:7b-instruct-q4_K_M resident in Ollama, both the worker feature-extraction job and the MIL training run completed on cuda:0 after the lease unloaded the model, and the closed-schema REAL-VERIFIED evidence is committed.**

## RUN-01 level reached

**I+S+R (REAL-VERIFIED).** `experiments/benchmarks/gpu_lease_live.json` has `honesty_level: REAL-VERIFIED` and `passed: true`. Nothing was rounded up and no scenario ran on CPU. No blocking reason applies, so there is no I+S downgrade for 05-17 to carry.

## Performance

- **Duration:** 3 min of executor wall time (the plan start was 2026-10-11T19:17:34Z; the user-approval wait is not counted here)
- **Started:** 2026-10-11T19:17:34Z
- **Completed:** 2026-10-11T19:20:43Z
- **Tasks:** 3 (1 tracer, 1 checkpoint, 1 auto)
- **Files modified:** 1 (one new evidence file)

## Task 1 results (read-only preflight)

- `python -m wsi_ai.runtime.gpu_lease status` returned `{"held": false}` with exit 0.
- Ollama answered on the loopback interface (port 11434) and `/api/ps` was empty.
- GPU: NVIDIA GeForce RTX 3050 Laptop GPU, 475 MiB used of 4096 MiB (about 3.6 GiB free), no compute processes.
- Installed tags: `qwen2.5:7b-instruct-q4_K_M` (4.68 GB, the Phase 4 default); `hf.co/AtlaAI/Selene-1-Mini-Llama-3.1-8B-Q4_K_M-GGUF:latest` (4.92 GB); `qwen3:30b-a3b-instruct-2507-q4_K_M` (18.56 GB, far above VRAM); `bge-m3:567m` (1.16 GB, an embedding model and not a candidate).
- `gpu_lease_live_check.py --check-preconditions --model <tag>` exited 0 for each of the three chat tags, printing `{"cuda_available": true, "resnet_weights_verified": true, "ollama_reachable": true, "model_present": true}`.
- Lock volume: `data/jobs` is on filesystem type ntfs3 (`stat -f -c %T` prints `UNKNOWN (0x7366746e)`, which is the ntfs3 magic number).
- Two-process flock probe on `data/jobs/.flock_probe`: `uses_flock` true, the holder acquired, the second process's `try_acquire()` returned False (excluded), re-acquire after release returned True, and the probe file was removed. The P18 condition for scenario B is cleared.
- The Task 1 verify command passed. `git status --porcelain` showed only the pre-existing orchestrator edits.
- VRAM caveat: the 4.68 GB model is only partly GPU-resident on the 4 GB card (measured `size_vram_bytes` is about 2.0 GiB). The pass rule does not require full residency.

## Task 2 (checkpoint) and user reply

The user's reply, recorded verbatim: approved qwen2.5:7b-instruct-q4_K_M (selected option: "Approve qwen2.5 (Recommended)").

Task 2's verification was re-run in this continuation before any load: `--check-preconditions --model qwen2.5:7b-instruct-q4_K_M` exited 0 with all four booleans true. The lease showed no holder, `/api/ps` was empty and no live JSON existed.

## Task 3 results (live run)

Command: `gpu_lease_live_check.py --model qwen2.5:7b-instruct-q4_K_M --out experiments/benchmarks/gpu_lease_live.json`, exit 0. Nothing else (no test suite, build, pip run or other GPU work) ran during the measurement window.

| Scenario | Outcome | Device | Model in VRAM (bytes) | Unload after (s) | Free VRAM before / after (MiB) |
| --- | --- | --- | --- | --- | --- |
| worker_feature_extraction | completed_cuda | cuda:0 | 2142534368 | 0.256 | 1122 / 3241 |
| cli_train_mil | completed_cuda | cuda:0 | 2142534368 | 2.008 | 1120 / 3236 |

Ollama 0.32.4, model digest prefix 845dbda0ea48, driver 595.91.07, `passed: true`.

Acceptance criteria, re-run after the run:

- PASS: `jq -e '.passed == true and .honesty_level == "REAL-VERIFIED" and ([.scenarios[].outcome] | all(. == "completed_cuda" or . == "gpu_busy"))'` exited 0.
- PASS: `jq -r '.scenarios[].name'` prints exactly `worker_feature_extraction` and `cli_train_mil`.
- PASS: `grep -cE "(slide|job|ext|feat|inf)_[0-9a-f]{16}"` on the JSON printed 0.
- PASS: `git log -1 --format=%s -- experiments/benchmarks/gpu_lease_live.json` prints "test(05-16): RUN-01 live GPU-arbitration evidence" (contains 05-16).
- PASS: `/api/ps` afterwards is `{"models":[]}` (nothing the check loaded remains) and `gpu_lease status` is `{"held": false}`.
- PASS: guard tests after the window closed: `tests/test_gpu_lease_cli.py` and `tests/test_benchmark_json_hygiene.py` gave 12 passed, 1 skipped. The skip is `test_gpu_lease_live_json_public`, which waits for `wsi_ai.privacy` (planned for 06-01) as the plan anticipated.

## Task Commits

1. **Task 1: Read-only preflight** - no commit (read-only task)
2. **Task 2: Approve the RUN-01 live check and name the model tag** - no commit (checkpoint)
3. **Task 3: Live run, validation and commit** - `56c2160` (test)

**Plan metadata:** committed separately as `docs(05-16): complete RUN-01 live check plan`.

## Files Created/Modified

- `experiments/benchmarks/gpu_lease_live.json` - closed-schema `gpu-lease-live/1.0` evidence with role-labelled scenarios only (no ids, paths, URLs, host or user names).

## Decisions Made

- The model tag was named by the user (qwen2.5:7b-instruct-q4_K_M); the executor pulled nothing and chose no other tag.
- The JSON was committed because `passed` is true. Had it been false, the plan required it to stay uncommitted and RUN-01 to be recorded as I+S.

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered

None. `test_gpu_lease_live_json_public` is skipped until `wsi_ai.privacy` exists (06-01); this is the plan's documented expectation. The check was confined to the user-approved tag and left the Ollama model store unchanged.

## Authentication Gates

None. Task 2 was the planned consent checkpoint, handled as normal flow.

## Known Stubs

None.

## User Setup Required

None - the Ollama server and the installed model were already in place.

## Next Phase Readiness

- 05-17 can state RUN-01 as REAL-VERIFIED (I+S+R) in the docs, citing `experiments/benchmarks/gpu_lease_live.json`.
- Caveat for 05-17 to carry: the measurement used the Phase 4 default model, which is only partly GPU-resident on a 4 GB card, and the pass rule does not require full residency.

## Self-Check: PASSED

- FOUND: experiments/benchmarks/gpu_lease_live.json
- FOUND: commit 56c2160

---
*Phase: 05-training-evaluation-contracts*
*Completed: 2026-10-11*
