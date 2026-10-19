---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 14
subsystem: experiments
tags: [real-data, pilot, gpu, benchmark, key-numbers, worker-trial, bas-01]

requires:
  - phase: 07-baseline-mil-on-real-data-first-real-checkpoint
    provides: "07-09 prepare_features.py batch CLI (--pilot, --benchmark-out, --worker-trial-of, --preflight); 07-04 cohort_batch (select_pilot, build_pilot_benchmark, worker-trial rule)"
provides:
  - "experiments/benchmarks/tcga_resnet_pilot.json: committed REAL-VERIFIED bench-tcga-prepare/1.0 pilot measurement (10 dev slides, rows pilot_01..pilot_10 only)"
  - "Measured patches/slide, read_wait_share, patches/s, peak VRAM/RSS and the D-08 worker-trial decision (adopted_num_workers 4)"
  - "SUMMARY.md Key numbers: two rows labelled M (Phase 7 pilot) replacing the E estimates"
affects: [07-01, 07-10, 07-11, 07-12, phase-08, phase-09, phase-14]

estimate_ref: "plan estimate tokens 45000 (low confidence)"
actuals:
  tokens: 1842
  tasks: 3
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Real pilot driven detached (nohup + bounded polls) under the GPU lease; only role labels and aggregates reach git"
    - "Worker trial in a fresh process into an empty git-ignored data/cache dir that is deleted afterwards"

key-files:
  created:
    - experiments/benchmarks/tcga_resnet_pilot.json
  modified:
    - .planning/research/SUMMARY.md

key-decisions:
  - "Adopted num_workers 4 for the full run: trial gain 0.785412 (>= 15 %) and trial peak RSS 1589850112 B (< 3 GiB), per the D-08 rule"
  - "Pilot report, run manifest and the role to slide map stay git-ignored under experiments/runs/tcga_nsclc_prepare_resnet_pilot_v1/; only the sha256 of the report is cited in the committed JSON"

requirements-completed: [BAS-01]

coverage:
  - id: D1
    description: "Committed REAL-VERIFIED pilot benchmark: 10 role-labelled dev slides (5 LUAD + 5 LUSC), 10 ok / 0 failed, measured patches/slide, read_wait_share, patches/s, peak VRAM and RSS, one artifact_ref to the git-ignored pilot report"
    requirement: BAS-01
    verification:
      - kind: unit
        ref: "assert_public_json and assert_committed_json_clean on experiments/benchmarks/tcga_resnet_pilot.json"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_benchmark_json_hygiene.py (4 passed)"
        status: pass
      - kind: other
        ref: "python acceptance one-liner: honesty REAL-VERIFIED, rows pilot_01..pilot_10, patches_per_slide.median not null"
        status: pass
    human_judgment: false
  - id: D2
    description: "D-08 worker trial applied because the median read_wait_share was 0.680832 (> 0.10): 4 workers on the 2 slowest ok slides in a fresh process, adopted; trial cache deleted"
    requirement: BAS-01
    verification:
      - kind: other
        ref: "test ! -e data/cache/pilot_workers_trial; benchmark num_workers_trial.adopted true"
        status: pass
    human_judgment: true
    rationale: "The adoption rests on two J2K slides whose bytes were in the OS page cache, so the gain is an upper bound; whether to size the full run on it is a planning judgment"
  - id: D3
    description: "SUMMARY.md Key numbers: Patches/slide row replaced and a resnet-rate-with-slide-reads row added, every number copied from the committed JSON, labelled M (Phase 7 pilot)"
    requirement: BAS-01
    verification:
      - kind: other
        ref: "grep 'M, Phase 7 pilot' and 'resnet rate with slide reads' in .planning/research/SUMMARY.md"
        status: pass
    human_judgment: false

duration: 17min
completed: 2026-10-15
status: complete
---

# Phase 7 Plan 14: Real 10-slide TCGA pilot Summary

**The approved real pilot ran 10 development slides (10 ok, 0 failed, 643.3 s) on the RTX 3050 under the GPU lease: median 6643 patches/slide and 171.74 patches/s with a median read-wait share of 0.680832, so the D-08 worker trial adopted 4 workers (median gain 0.785412) and the committed role-labelled benchmark projects the 150-slide extraction at 1.39 h.**

## Performance

- **Duration:** 17 min
- **Started:** 2026-10-15T13:11:06Z
- **Completed:** 2026-10-15T13:27:49Z
- **Tasks:** 3 (1 decision checkpoint, 1 tracer, 1 auto)
- **Files modified:** 2 (1 new committed benchmark, 1 edited planning summary)

## Task 1 - user decision (recorded verbatim)

The decision checkpoint ("Approve the real 10-slide pilot on the GPU", `gate="blocking-human"`) was presented by the orchestrator before dispatch. The user's reply, verbatim:

> approve

No commit belongs to Task 1. Task 2's precondition was verified read-only before anything ran: main checkout (`git-dir` equals `git-common-dir`), `qc_final_v1.json` status `complete`, GPU idle (343 MiB used of 4096 MiB), 8.7 GiB RAM available.

## Accomplishments

- **Preflight (exit 0), all ten lines PASS:** task config, dataset load (150 slides), label sha, `qc_final_v1.json` status complete, slides present 10/10 (partition dev), encoder weights, patch config equals `PATCH_DEFINITION` with `--min-patches 50`, processed dir writable, `gpu_lock`, holder none.
- **Pilot run (exit 0):** 10 selected, 10 ok, 0 failed, no error codes, 643.3 s, `from_cache` false on every row (two pre-existing slide cache dirs in `data/processed` were not hit). `worker_trial_recommended: true`.
- **Measured aggregates (from the committed JSON, pilot with 2 workers):**
  - patches per slide: mean 8712.3, median 6643.0, p90 14054, max 24100
  - patches per second: median 171.74, min 69.11
  - read_wait_share: median 0.680832, max 0.87003
  - peak RSS (max) 1710944256 B, peak VRAM (max) 294634496 B
  - projected cohort hours at 2 workers: 2.48
- **Role mix:** by role label, J2K slides are pilot_02, pilot_07, pilot_08, pilot_10 (69.11 to 95.58 patches/s, read_wait_share 0.816431 to 0.87003); 20x slides are pilot_01 and pilot_06 (494.55 and 527.68 patches/s, read_wait_share 0.034877 and 0.016411); the remaining JPEG 40x slides run 166.65 to 181.74 patches/s.
- **Worker trial (D-08), triggered because the median read_wait_share was above 0.10:** 4 workers on the two slowest ok slides (pilot_02, pilot_07) in a fresh process into `data/cache/pilot_workers_trial`: median patches/s 73.35 (base) to 130.96 (trial), gain 0.785412, trial peak RSS 1589850112 B. Gain is at least 15 % and RSS is under 3 GiB, so `adopted_num_workers` is 4. The benchmark `projected_cohort_hours` became 1.39. The trial cache was deleted (`test ! -e data/cache/pilot_workers_trial` passes; the empty `data/cache` parent was removed too).
- **Committed benchmark:** `honesty_level` REAL-VERIFIED, rows `pilot_01..pilot_10` only, `sources` holds the single `artifact_ref` `tcga_nsclc_prepare_resnet_pilot_v1_prepare_report` (sha256 `99cd4639...ba3`, truncated here), `replaces_estimates` = `patches_per_slide`, `j2k_decode_patches_per_s`. A grep of the file for `slide_`, `TCGA-` and absolute-path prefixes returns 0 matches.
- **Key numbers:** the "Patches / slide" row is replaced and a "resnet rate with slide reads (Phase 7 pilot)" row is added in `.planning/research/SUMMARY.md`, both labelled M; all numbers copied from the committed JSON. The estimates ledger file is unchanged (pointer approach, D-36).

## Task Commits

1. **Task 1: pilot approval** - no commit (decision recorded above)
2. **Task 2: real pilot, worker trial, committed benchmark** - `2bbd265` (bench)
3. **Task 3: Key numbers from the pilot** - `ebecc41` (docs)

**Plan metadata:** the `docs(07-14)` close-out commit that follows.

## Files Created/Modified

- `experiments/benchmarks/tcga_resnet_pilot.json` - committed REAL-VERIFIED pilot measurement (bench-tcga-prepare/1.0)
- `.planning/research/SUMMARY.md` - Key numbers: two rows now M
- Not committed (git-ignored): `experiments/runs/tcga_nsclc_prepare_resnet_pilot_v1/prepare_report.json` and `run_manifest.json` (label-free scan clean, exit 0), plus the 10 pilot feature caches under `data/processed`.

## Decisions Made

- `adopted_num_workers` 4 for the 07-01 full run (D-08 rule satisfied: gain 0.785412 >= 0.15, trial peak RSS 1589850112 B < 3 GiB).
- Reported projection: 1.39 h (adopted rate) next to 2.48 h (2 workers), so the full-run planning can use either bound.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Worker-trial command line in the plan includes `--report`, which the CLI rejects**
- **Found during:** Task 2 (worker trial)
- **Issue:** the plan's `<interfaces>` trial command passes `--report data/cache/pilot_workers_trial/trial_report.json`, but 07-09's CLI exits 2 (`worker_trial`: "--worker-trial-of takes its slides from the pilot report: no --pilot, --slide-ids, --limit or --report"). No work had started (exit before the lease).
- **Fix:** reran the same command without `--report`; every other flag as specified. The trial writes no report of its own by design; it only rewrites the benchmark.
- **Files modified:** none (command-line only)
- **Verification:** trial ran 2/2 ok and rewrote the benchmark (`num_workers_trial` populated)
- **Committed in:** `2bbd265` (the resulting benchmark)

---

**Total deviations:** 1 auto-fixed (1 blocking, command line only)
**Impact on plan:** none on outcome; the plan text for 07-01-style trial invocations should drop `--report`.

## Issues Encountered

- None beyond the deviation above. No pilot slide failed, so there are no per-role error codes to record.

## Caveats on the projection

- The adopted-rate projection (1.39 h) multiplies the pilot median rate (171.74 patches/s) by 1 + 0.785412, a gain measured only on the two slowest slides, both J2K and both just read in the pilot (OS page cache), so it is an upper bound and is extrapolated to JPEG slides whose read-wait share is lower. The 2-worker figure (2.48 h) is the conservative bound. Neither includes the other encoders' passes.
- The pilot is 10 development slides; the cohort-wide patches/slide distribution (full 150) is not claimed.

## Known Stubs

None.

## Threat Flags

None. T-07-52, T-07-53 and T-07-54 mitigated: `assert_public_json`, `assert_committed_json_clean` and the hygiene test passed before the commit; this SUMMARY carries role labels, codes and aggregates only; the user approved the GPU run, the lease was held, and no test suite ran in parallel with the GPU work. The experiments suite ran afterwards: 365 passed, and `git status` shows `experiments/benchmarks/` unchanged by the test run.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- The full 150-slide extraction (07-01 path) can use `--num-workers 4`; projected time 1.39 h at that rate, 2.48 h at 2 workers (both from the committed JSON). RAM: peak RSS stayed below 1.8 GB in all runs.
- BAS-01 is REAL-VERIFIED for the pilot part only; the full-cohort feature caches are still outstanding.

## Self-Check: PASSED

- File exists: `experiments/benchmarks/tcga_resnet_pilot.json`; `.planning/research/SUMMARY.md` contains both rows.
- Commits found: `2bbd265`, `ebecc41`.
- Acceptance: honesty/rows/median one-liner exit 0; `git check-ignore` on the pilot report exit 0; `data/cache/pilot_workers_trial` absent; verify commands (public json, committed-json clean, hygiene test 4 passed) pass; no background process left running.

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-15*
