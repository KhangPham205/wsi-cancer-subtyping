---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
plan: 24
subsystem: experiments
tags: [real-data, main-checkout, overnight, cv-stage, analyze, stats-compare, report, table-5, small-n]

requires:
  - phase: 09-23
    provides: "run 20261018-1435_ablation_6369376e with estimate.json (cpu, 17.73 h projected, within budget) and the kept V4 r0f0 unit; frozen protocol v3; pinned patient split sha"
  - phase: 09-22
    provides: "run_ablation --stage analyze and the stats_compare.py --render-report pipeline"
  - phase: 09-19
    provides: "run_ablation --stage cv with resume"
provides:
  - "All 90 V0-V5 CV units on the identical frozen site-preserved 5x3 folds (15 per variant, 0 failed, 0 imported)"
  - "Git-ignored real Table-5 artifacts in the run dir: stats/comparisons.json (complete true, H1-H3 + X1/X2), stats/table5.json (V0-V5), stats/v0_reproducibility.json, REPORT.md"
  - "Held-out test set still untouched (access_count 0, comparisons.json test_access_count 0)"
affects: [09-25, 09-26, 09-03, Phase 16]

actuals:
  tokens: 3500
  tasks: 3
  commits: 1

tech-stack:
  added: []
  patterns:
    - "long stages (cv ~9h23m, analyze ~1h24m) launched detached (setsid/nohup) so they survive session restarts; progress read from log tail and manifests only (no ids)"
    - "report rendered from JSON via wsi_ai.evaluation.wording; the SUMMARY repeats that wording verbatim and adds no interpretation"

key-files:
  created: []
  modified: []

key-decisions:
  - "Task 1 reply 'executor': the executor runs cv and analyze in the background; no protocol change"
  - "V0 reproducibility flag (max |dAUROC| 0.0208 vs threshold 0.02) is recorded as a flag, not a gate (EVALUATION section 8 eng. 8); nothing was re-run or retuned"
  - "All Table-5 numbers are model-selection estimates on the development set; they do not choose or change the deployed variant (V4 stays the pre-registered deployed variant) and are not held-out results"

requirements-completed: [FUS-03]

coverage:
  - id: D1
    description: "User reply 'executor' recorded verbatim at the blocking-human decision to hold the machine for the overnight cv stage"
    requirement: "FUS-03"
    verification: []
    human_judgment: true
    rationale: "A human consent decision; recorded verbatim, not machine-verifiable"
  - id: D2
    description: "--stage cv completed all six variants (90 units, 15 per variant) on identical frozen folds with test_ids_absent true"
    requirement: "FUS-03"
    verification:
      - kind: other
        ref: "Task 2 verify: all variants/V*/run_manifest.json status completed and test_ids_absent true (exit 0)"
        status: pass
    human_judgment: false
  - id: D3
    description: "--stage analyze plus stats_compare.py --render-report produced complete comparisons.json (H1-H3), table5.json (V0-V5), v0_reproducibility.json and REPORT.md with the small-n wording; test lock count 0"
    requirement: "FUS-03"
    verification:
      - kind: other
        ref: "Task 3 verify: comparisons.json complete and test_access_count 0 and H1-H3 present; table5.json rows == V0-V5; REPORT.md contains 'model-selection estimate' and 'test accessed 0 times'; test_lock status access_count 0 (exit 0)"
        status: pass
    human_judgment: false
  - id: D4
    description: "Interpretation of the Table-5 result and the V0 reproducibility flag for the registration decision"
    requirement: "FUS-03"
    verification: []
    human_judgment: true
    rationale: "Reading what a no-detectable-difference result at 120 development slides means for model selection is a judgment for the owner (09-03 registration, Phase 16)"

duration: 10h50m
completed: 2026-10-19
status: complete
---

# Phase 9 Plan 24: Overnight V0-V5 CV and Table-5 report Summary

**The real V0-V5 ablation ran to completion on identical frozen site-preserved 5x3 folds (90 units, 0 failures, detached cpu run), and the analyze stage produced the complete Table-5 comparison: V4 has the highest mean CV ROC-AUC (0.824) but H1-H3 all report "no detectable difference at this sample size" (120 development slides, corrected-CI half-width about 0.06 AUROC); the held-out test set was never accessed.**

All numbers below are **model-selection estimates** (site-preserved 5x3 CV on the 120-slide development set). They are not held-out test results; Phase 16 evaluates the test set, once. They do not choose or change the deployed variant.

## Performance

- **Duration:** about 10h50m of wall time from the cv launch to the analyze exit, plus close-out
- **cv stage:** launched 2026-10-18T15:08:32Z (setsid/nohup, PID 989659), exited 2026-10-19T00:31:43Z, about 9h23m
- **analyze stage:** launched 2026-10-19T00:33:36Z (setsid/nohup, PID 1033078), exited 2026-10-19T01:57:22Z, about 1h24m (CPU; probes for V0 and V4 only; n_boot 10000)
- **Both stages ran detached (setsid/nohup)** so they survive session restarts; progress was read from the log tail and run manifests only
- **Tasks:** 3 (Task 1 blocking-human decision, Task 2 tracer, Task 3 analyze and report)
- **Files modified:** 0 tracked files (all outputs are git-ignored under the run dir)

## Accomplishments

- Task 1: the user approved the overnight run (reply recorded verbatim below).
- Task 2 (tracer): all six variants finished 15/15 units on the frozen folds; verify exit 0; the tracer gate was auto-approved under the user policy (re-run verify green) before Task 3.
- Task 3: `--stage analyze` and `stats_compare.py --render-report` produced the complete Table-5 comparison with corrected statistics; Task 3 verify exit 0; lock count still 0.

## Task 1 record (checkpoint:decision, gate=blocking-human)

**User reply, verbatim:** `executor`

Meaning per the plan: start `--stage cv` now; the executor runs it in the background and reruns transient failures. Printed facts before the stage (read-only): estimate.json device cpu, 17.73 h projected for 125 units at 510.6 s per unit, within budget, no D-40 overrides; GPU lease free (stage runs on cpu, so the lease mode is `not_required`); held-out lock access_count 0.

## Task 2 record (tracer: --stage cv)

Precondition held (Task 1 reply "executor", main checkout, run dir with estimate.json). One detached invocation, no reruns needed.

- **Manifest:** stage cv, status completed; n_units 90, n_completed 90, n_resumed_skipped 1 (V4 r0f0, the unit kept from 09-23), n_failed 0, n_imported 0; per variant 15/15; overrides device cpu (cpu_epoch_s 27.62, cuda_epoch_s 18.84); no D-40 reduction; deviations [].
- **Lease hold time:** gpu_lease hold_s 33787 (9.39 h), wait_s 0.0, mode not_required (cpu).
- **Per-variant unit seconds (mean / min / max / total hours):** V0 432 / 68 / 857 / 1.80; V1 212 / 106 / 355 / 0.88; V2 198 / 92 / 333 / 0.83; V3 494 / 246 / 1400 / 2.06; V4 507 / 238 / 1161 / 2.11; V5 444 / 198 / 1130 / 1.85 (sum about 9.5 h; V4 r0f0 was timed during the estimate).
- **Unit integrity:** every one of the 6 x 15 unit dirs has report.json, oof.jsonl and a fold checkpoint; 0 failure.json. The 15 (repeat, fold) units have identical validation slide-id sets across V0-V5 (0 mismatches), 24 rows per unit, 360 OOF rows per variant. Seed 1337+100r+k, lr 0.0001 for every variant; each report.json test block is `{"status":"locked"}`.
- **Failures and resolutions:** none (no exit 5, no divergence, no exit 6/3/4, no reruns).
- **Pins:** cv_split_sha256 `f3f3b5dd45e07e779da810e3d54a99971acddfdb7ffebaf7b1097ecb6a80fec5`; test_set_sha256 `809bb4c70f2f7f690cf13421a30cb73645e7b4c211efe004bd40a0b145f7c3aa`; protocol sha `bc8594450a82f727339fe51c6ee2e53008e8b1edbb8d11b5f616f279e4e4ea17`.
- **Verify:** the plan command exited 0 (all six variants status completed and test_ids_absent true). Tracer gate: verify re-run exit 0, "Tracer gate auto-approved (user policy: auto-approve if green)".

## Task 3 record (--stage analyze and the rendered report)

Precondition (Task 2 verify passed) held. The analyze stage printed one JSON at its end: honesty_level TRAINED-ON-REAL; probes ran for V0 and V4, skipped for V1, V2, V3, V5; n_boot 10000; stats_compare complete true with files REPORT.md, stats/comparisons.json, stats/table5.json (plus stats/v0_reproducibility.json); test_ids_absent true. `stats_compare.py --run-dir <run> --render-report` was then re-run (idempotent) and exited 0 with the same conclusions. Task 3 verify exited 0.

### Per-variant CV ROC-AUC (model-selection estimate, mean over 15 units, corrected repeated-CV 95 % CI, n_te/n_tr 0.250)

| Variant | Table-5 row | Params | ROC-AUC mean ± SD | Corrected 95 % CI | Pooled OOF AUROC (repeat 0) |
|---|---|---|---|---|---|
| V0 | baseline | 328,835 | 0.737 ± 0.099 | [0.618, 0.856] | 0.724 [0.631, 0.812] |
| V1 | single CNN | 330,627 | 0.807 ± 0.057 | [0.738, 0.876] | 0.816 [0.738, 0.887] |
| V2 | single transformer | 330,627 | 0.802 ± 0.075 | [0.712, 0.893] | 0.755 [0.659, 0.841] |
| V3 | dual concat | 594,563 | 0.812 ± 0.064 | [0.736, 0.889] | 0.786 [0.697, 0.863] |
| V4 | dual + channel attention (pre-registered deployed variant) | 627,875 | 0.824 ± 0.054 | [0.759, 0.889] | 0.832 [0.755, 0.901] |
| V5 | parameter-matched control | 627,875 | 0.816 ± 0.067 | [0.735, 0.897] | 0.816 [0.734, 0.887] |

The corrected CIs of V1-V5 overlap one another and V0's interval overlaps theirs. The pooled OOF interval is a patient-cluster bootstrap and is descriptive.

### H1-H3 (confirmatory; corrected repeated-CV t-test on paired unit ROC-AUC differences, df 14, Holm over H1-H3 at alpha 0.05)

| ID | Comparison | Mean Δ | Corrected 95 % CI | p raw | p Holm | d_z | W/T/L | Code |
|---|---|---|---|---|---|---|---|---|
| H1 | V4 vs V3 | +0.011 | [-0.053, 0.075] | 0.715 | 1.000 | 0.210 | 5/1/9 | no_detectable_difference |
| H2 | V3 vs V1 | +0.006 | [-0.046, 0.057] | 0.821 | 1.000 | 0.129 | 11/1/3 | no_detectable_difference |
| H3 | V4 vs V0 | +0.087 | [-0.016, 0.189] | 0.091 | 0.273 | 1.022 | 12/2/1 | no_detectable_difference |

H2 comparator: V1 (the higher mean unit ROC-AUC of V1/V2 over the 15 paired units, per the pre-registered rule). The REPORT wording, verbatim from `wsi_ai.evaluation.wording`:

- H1: No detectable difference at this sample size between V4 and V3 (Δ = +0.011, 95 % CI [-0.053, 0.075], Holm-adjusted p = 1.00).
- H2: No detectable difference at this sample size between V3 and V1 (Δ = +0.006, 95 % CI [-0.046, 0.057], Holm-adjusted p = 1.00).
- H3: No detectable difference at this sample size between V4 and V0 (Δ = +0.087, 95 % CI [-0.016, 0.189], Holm-adjusted p = 0.273). Confound (R-24): V0 reads 256-native patches, V1-V5 read the 256→224 bicubic resize, so this comparison also contains the input-size change.

Descriptive comparisons (outside the Holm family, no significance claim): X1 V1 versus V2 Δ = +0.005, 95 % CI [-0.084, 0.093]; X2 V5 versus V4 Δ = -0.007, 95 % CI [-0.046, 0.031].

### Labelled paper-style column (comparability only)

Label: "paper-style (Welch + pooled-SD Cohen's d; anti-conservative, assumptions violated; comparability only)". Repeat-0 fold scores only (5 vs 5), outside the Holm family and not the primary test. Welch p / Holm p (3 tests) / Cohen's d: H1 0.548 / 1.000 / 0.398; H2 0.935 / 1.000 / -0.053; H3 0.056 / 0.168 / 1.440. The paper's own CT 4-class accuracy and F1 for V1-V4 are listed in REPORT.md for orientation only and are not comparable.

### Detectable difference

From comparisons.json: "On the observed paired differences (120 development slides) the corrected 95 % CI half-width is 0.06 AUROC, so differences smaller than about that size are not detectable here." The V4-vs-V3, V3-vs-V1 and V5-vs-V4 differences (+0.011, +0.006, -0.007) are all smaller than that, so this run cannot separate the fusion variants from one another.

### V0 reproducibility flag

`stats/v0_reproducibility.json`: V0 was re-run in this ablation (v0_source rerun) and compared with the Phase 7 reference run `20261015-2325_cv_v0_1d848a6d` on all 15 units. **max |ΔAUROC| = 0.0208 against the flag threshold 0.02; flagged: yes.** It is a flag, not a gate. The distribution over the 15 units: 5 identical, 6 at 0.0069, 3 at 0.0139, 1 at 0.0208. Each validation unit has 24 slides, so the step 0.0069 corresponds to a single pair-ordering change; the largest difference is three. The re-run V0 therefore reproduces the reference closely but not bit-exactly, and one unit sits 0.0008 above the threshold. The cause was not investigated, and nothing was re-run or retuned. H3 uses the re-run V0.

### Shortcut trigger

Not fired: the highest variant mean CV ROC-AUC is 0.824 (V4), below the 0.95 trigger (D-22, D-42). This was computed from the table5.json rows; the stats files carry no separate flag for it. It is recorded here for the 09-03 registration decision.

### Held-out lock

`test_lock status` access_count 0 before and after both stages and at the end of Task 3 (test_set_sha256 `809bb4c7…c3aa`); comparisons.json test_access_count 0; REPORT.md says "Held-out test accessed 0 times"; test_ids_absent true.

## Task Commits

1. **Task 1: start the overnight CV stage** - no commit (blocking-human decision; reply "executor")
2. **Task 2: overnight --stage cv, all six variants** - no commit (git-ignored outputs only; no tracked file changed)
3. **Task 3: --stage analyze and the rendered report** - no commit (git-ignored outputs only; no tracked file changed)

**Plan metadata:** the docs(09-24) commit that carries this SUMMARY (STATE.md and ROADMAP.md follow in a second docs commit).

## Files Created/Modified

- No tracked file was created or modified by this plan.
- Git-ignored, not committed: `experiments/runs/20261018-1435_ablation_6369376e/variants/V0..V5/`, `stats/comparisons.json`, `stats/table5.json`, `stats/v0_reproducibility.json`, `REPORT.md`, `run_manifest.json`.

## Decisions Made

- Both long stages ran detached from the session (setsid/nohup); the identical-command resume contract was not needed.
- No protocol, config or recipe change at any point (T-09-93); no unit was re-run.
- The V0 reproducibility flag is recorded as-is; the 0.02 threshold was not adjusted.
- Results are reported only as model-selection estimates with the wording module's phrasing (T-09-91); the deployed variant is not chosen or changed from them.

## Deviations from Plan

None - plan executed exactly as written. (`stats_compare.py --render-report` was run separately after the analyze stage had already rendered the report, as the plan lists it; it is idempotent and produced the same conclusions.)

**Total deviations:** 0
**Impact on plan:** none.

## Authentication Gates

None.

## Issues Encountered

None blocking. The V0 reproducibility flag (max |ΔAUROC| 0.0208 versus threshold 0.02) is a recorded flag, described above.

## Known Stubs

None.

## Threat Flags

None. No new network endpoint, auth path or trust-boundary surface; run outputs are git-ignored and this SUMMARY carries counts, run id and shas only (no TCGA barcodes, file names or paths).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- The real Table-5 comparison exists for the registration decision (09-03) and the later plans of this phase; the sensitivity and refit stages of the same run (09-25 and 09-26) continue with `--resume` on run `20261018-1435_ablation_6369376e`.
- Held-out lock at access_count 0; the held-out set remains locked until Phase 16.
- REQUIREMENTS: `requirements.ready-ids` reported 0/1 ready for FUS-03 (shared-ID gate): plan 09-28 also declares FUS-03 and has no SUMMARY yet, so FUS-03 stays unticked in REQUIREMENTS.md until 09-28 finishes. This plan's own FUS-03 contribution (the real CV and Table-5 comparison) is complete.

## Self-Check: PASSED

- Run dir artifacts FOUND: `stats/comparisons.json`, `stats/table5.json`, `stats/v0_reproducibility.json`, `REPORT.md` (git-ignored).
- Task 2 and Task 3 verify commands exit 0; `test_lock status` access_count 0; `git status` shows only `.planning/milestone.lock`; no run_ablation process running.
- No per-task commits exist by design (no tracked file changed); the plan's work is evidenced by the git-ignored artifacts above.

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Completed: 2026-10-19*
