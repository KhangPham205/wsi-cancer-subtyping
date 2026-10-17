---
phase: 08-dual-path-encoders-cohort-features
plan: 13
subsystem: cohort-cli
tags: [cohort-cli, extractions-in, split-file, verify-only, exit-codes, xr-12, xr-17, torch-free]

requires:
  - phase: 07-real-data-training
    provides: "prepare_features.py batch CLI, cohort_extractions_v1.json registry + sidecar, frozen cv_split_v1.json (write_cv_split / load_cv_split)"
  - phase: 08-dual-path-encoders-cohort-features
    provides: "extract_features_multi (08-07), multi-encoder worker + import guard (08-08), cohort_batch verify_cohort_features / write_cohort_features / build_feature_failures (08-11), ProcessTreeMemorySampler (08-11)"
provides:
  - "prepare_features.py cohort run: repeatable --encoder-id, --extractions-in (read-only pinned grid), --split-file, --min-free-gb"
  - "prepare_features.py --verify-only: torch-free, lease-free N/N coverage proof into --features-out (cohort-features/1.0) with failures.json and verify report"
  - "resolve_extraction: the one read-only extraction-id computation shared by prepare_manifest and the --extractions-in mode"
  - "EXIT_MISSING_FEATURES = 6, CliError(reason, extra), lazy torch import wrappers, report keys encoder_ids / memory / cv_split_sha256, row keys feature_ids / cache_hits / encode_seconds"
  - "experiments/tests/test_prepare_features_multi.py with the XR-12 and XR-17 acceptance tests for this CLI"
affects: [08-03, 08-14, 08-15, 08-17, 09-feature-fusion]

actuals:
  tokens: 15500
  tasks: 3
  commits: 4

tech-stack:
  added: []
  patterns:
    - "Module-level lazy wrappers keep historic names (monkeypatch-compatible) while deferring the torch import to first call"
    - "Every Phase 8 output is privacy-scanned (registry profile) before the first byte is written; a finding is exit 3"
    - "Read-only grid mode: recompute the extraction id per slide and compare with the pinned registry row, never write a manifest"

key-files:
  created:
    - experiments/tests/test_prepare_features_multi.py
  modified:
    - experiments/prepare_features.py

key-decisions:
  - "The --target-mpp / --native-level group is no longer argparse-required; _validate_flags requires one of them except with --verify-only (the documented 5b command carries no patch flags)"
  - "--verify-only skips the patch-definition and grid-drift checks and the run manifest: the grid is pinned by the registry and the prepare run's run_manifest.json must not be overwritten"
  - "The Phase 7 report writer keeps EXIT_LEAK = 4 even in a Phase 8 run; only the new Phase 8 writers (features registry, failures.json, verify report) exit 3"
  - "Row-level runtime numbers (extract_seconds, patches_per_second, read_wait_share, peak memory) come from the first freshly written cache, else part 0"

patterns-established:
  - "Registry files are read through one sidecar-checked loader (_read_pinned_file): a missing or stale sidecar is integrity (3), an absent file is a missing precondition (2)"

requirements-completed: [ENC-05, ENC-02]

# Metrics
duration: 30min
completed: 2026-10-17
status: complete
---

# Phase 8 Plan 13: Cohort CLI (multi-encoder run + torch-free verify) Summary

**`prepare_features.py` now extracts several encoders per slide on the pinned Phase 7 grid (never writing a manifest), refuses drifted or tampered upstream artefacts, and ships a separate torch-free `--verify-only` N/N coverage command with the shared exit codes (3 integrity, 5 gpu_busy, 6 missing/misaligned features).**

## Performance

- **Duration:** about 30 min (approximate: start time was not recorded; first commit 15:25 +0700, last 15:39 +0700)
- **Started:** 2026-10-17T08:10Z (approximate)
- **Completed:** 2026-10-17T08:41Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 2 (1 new test file, 1 CLI)

## Accomplishments

- Tracer: a Phase 7 world, then a Phase 8 run with three `--encoder-id` and `--extractions-in` (exit 0, rows carry `feature_ids`, `cache_hits`, `encode_seconds`, part 0 a cache hit, manifest directories unchanged), then `--verify-only` (registry N/N, `failures.json == []`, no `GpuLease`, no `gpu_session`, no `load_encoder`, no `resolve_device`). A subprocess run proves `torch` is absent from `sys.modules`.
- `--extractions-in` is read-only and guarded: absent file exit 2 `precondition_missing` naming 07-01; sidecar, schema, task or dataset mismatch exit 3; a patch flag or tissue key differing from the registry exits 3 `extractions_drift` before any slide; per slide the extraction id is recomputed by `resolve_extraction` and a difference is row `manifest_mismatch`, an absent or stale manifest dir is `manifest_missing`.
- `--split-file` verifies its sidecar (absent file exit 2 naming the 07-02 split freeze, mismatch exit 3), loads through `load_cv_split` and records its sha256 as `cv_split_sha256` in the prepare report and the features registry.
- `--verify-only` exits 0 only at N/N; otherwise it still writes the registry and `failures.json` and exits 6 with stderr JSON `{error: missing_features, reason: missing|misaligned, n_missing, n_misaligned}`. A privacy finding in any Phase 8 output exits 3 with nothing written.
- `--min-free-gb` (default 20) refuses to start below the value, exactly equal passes.
- XR-12 (`test_phase8_cli_exit_codes_follow_shared_table`, 5 cases) and XR-17 (`test_phase8_clis_refuse_missing_upstream_artifacts`) pass for this CLI; observed exit codes stay within {0,1,2,3,5,6}.

## Task Commits

1. **Task 1: cohort multi-encoder run then torch-free verify (tracer)** - `a5862ee` (feat)
2. **Task 2: upstream preconditions and integrity** - RED `10e4085` (test), GREEN `c2e8f92` (feat)
3. **Task 3: XR-12 and XR-17 acceptance tests** - `0f2ad6a` (test; the tests passed without code changes)

**Plan metadata:** docs commit follows this file.

Tracer feedback gate: the user's standing Phase 8 decision pre-approves the gate when the tracer's automated verify passes. The verify (`test_prepare_features_multi.py`, `test_prepare_features_batch.py`, `test_prepare_manifest_tolerance.py`) was re-run after the tracer commit: 22 passed. Continued to the expansion tasks.

## Files Created/Modified

- `experiments/prepare_features.py` - Phase 8 flags, lazy torch wrappers, `resolve_extraction`, pinned-grid mode, `--verify-only`, disk guard, memory aggregate, `EXIT_MISSING_FEATURES`
- `experiments/tests/test_prepare_features_multi.py` - 17 tests (tracer, torch-free subprocess, 8 behaviour tests incl. leak exit 3, XR-12 x5, XR-17)

## Decisions Made

- See `key-decisions` above. Additional notes: the registry rows are validated structurally (string ids, int patch counts, no repeated slide id) and a selected slide absent from the registry, or a registry slide absent from the dataset, exits 3 rather than silently skipping a slide (the plan prohibition).
- `--features-out` must resolve strictly inside `splits_dir()` or `experiments_runs_dir()` (both git-ignored), like the Phase 7 `--extractions-out` rule.
- `failures.json` is written next to `--report`, or next to `--features-out` when no report is given, even when empty.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] `--target-mpp` / `--native-level` group no longer required by argparse**
- **Found during:** Task 1 (designing `--verify-only`)
- **Issue:** The documented verification command 5b (08-CONTEXT) carries no patch flags, but the mutually exclusive group was `required=True`, so argparse would have rejected the command before `--verify-only` ran.
- **Fix:** Group is not required; `_validate_phase8_flags` raises `CliError(EXIT_CONFIG, "config", ...)` (exit 2) when neither flag is given outside `--verify-only`. The no-flag 5b form is exercised by the tracer test.
- **Files modified:** experiments/prepare_features.py
- **Committed in:** a5862ee

**2. [Rule 2 - Missing critical] Registry/dataset consistency, unknown encoder id and encoder-load refusals**
- **Found during:** Tasks 1 and 2
- **Issue:** A registry for another task or dataset, a slide set that disagrees with the dataset, an unknown `--encoder-id`, or an encoder whose weights are unavailable would have surfaced as a traceback or a silently shorter run.
- **Fix:** Registry `task_id` / `dataset_sha256` mismatch and slide-set disagreement exit 3 `extractions_mismatch`; unknown encoder id exits 2; `EncoderUnavailableError` / `DeviceUnavailableError` from `load_encoder` (inside the lease, after it is acquired) exit 2 with their code. `--verify-only` names an unavailable encoder and exits 2.
- **Files modified:** experiments/prepare_features.py
- **Committed in:** a5862ee, c2e8f92

**3. [Rule 1 - Behaviour-preserving refactor] `prepare_manifest` reuse check moved before the thumbnail read**
- **Found during:** Task 2 (`resolve_extraction` refactor)
- **Issue:** The legacy order read the thumbnail and ran tissue detection even when an identical manifest was about to be reused (its result was discarded).
- **Fix:** `prepare_manifest` calls `resolve_extraction` (header-only open, precheck), checks for a reusable manifest, and only then reads the thumbnail and builds the grid. Extraction ids and written manifests are unchanged; `test_prepare_manifest_tolerance.py` and every Phase 7 prepare test pass unchanged.
- **Files modified:** experiments/prepare_features.py
- **Committed in:** c2e8f92

---

**Total deviations:** 3 auto-fixed (1 blocking, 1 missing-critical, 1 refactor)
**Impact on plan:** No scope creep; all are needed for the documented commands to run and for the refusal semantics of D-38 / D-50.

## TDD Gate Compliance

Task 2 RED commit `10e4085` precedes its GREEN commit `c2e8f92`. At RED, 6 of the 11 tests in the file failed for the intended reasons; 5 passed because the tracer already implemented their behaviour (sidecar/schema exit 3, duplicate ids, Phase 8 writers exit 3 not 4, tracer tests). Task 3's tests passed on first run (the behaviour was already implemented by Tasks 1 and 2), so no code fix was needed.

## Issues Encountered

None. The full experiments suite passed (443 passed = 426 baseline + 17 new) and `src/ai` `test_cohort_batch.py` plus `test_features_import_guard.py` pass. No new flakes; nothing appended to `deferred-items.md`.

## Known Stubs

None.

## Threat Flags

None beyond the plan's threat register (T-08-42..46 are mitigated: sidecar/schema/drift/id-recompute checks, privacy scan before writing with exit 3, exit 6 unless N/N with the registry still written, single `gpu_session` and no lease for `--verify-only`, `--min-free-gb` guard).

## User Setup Required

None - no external service configuration required. No new `WSI_*` setting was added (no `.env.example` change needed).

## Notes for later plans

- 08-17 (docs): the `--verify-only` command takes no patch flags, `--gpu-lease`, `--device` or `--num-workers`; `--min-free-gb` (default 20) also applies to Phase 7 style runs; a Phase 7 report leak still exits 4 while Phase 8 outputs exit 3.
- 08-03 (real run): `--extractions-in` rejects any patch-flag difference from the registry including `--min-patches`, so the real command must repeat the Phase 7 flags exactly (as the plan's 5a command does).

## Next Phase Readiness

Ready for 08-14 / 08-15 (benchmark CLI halves of XR-12 / XR-17) and the checkpointed real cohort run in 08-03; the cohort CLI was not run on real data here.

## Self-Check: PASSED

- FOUND: experiments/tests/test_prepare_features_multi.py, experiments/prepare_features.py
- FOUND commits: a5862ee, 10e4085, c2e8f92, 0f2ad6a
- Acceptance greps: `"--verify-only"` 1, `EXIT_MISSING_FEATURES = 6` 1, `EXIT_LEAK = 4` 1, top-level `from wsi_ai.features.(encoder|extractor) import` 0, `def resolve_extraction` 1 with 3 call sites, `test_phase8_cli_exit_codes_follow_shared_table` 1
- Experiments suite: 443 passed; ruff clean on both files

---
*Phase: 08-dual-path-encoders-cohort-features*
*Completed: 2026-10-17*
