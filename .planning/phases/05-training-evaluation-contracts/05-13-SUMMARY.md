---
phase: 05-training-evaluation-contracts
plan: 13
subsystem: evaluation
tags: [statistics, cluster-bootstrap, wilson, corrected-t-test, holm, permutation, mcnemar, evl-01]

requires:
  - phase: 05-training-evaluation-contracts
    provides: "05-12 evaluation library conventions (value | None, reason), scipy declared in src/ai/pyproject.toml"
provides:
  - "stats.py: BootstrapResult, cluster_bootstrap_indices, cluster_bootstrap, TTestResult, MeanCI, corrected_repeated_cv_ttest, corrected_cv_mean_ci, holm_adjust, dz_effect_size, win_tie_loss, WelchResult, welch_ttest, cohens_d_pooled, PAPER_STYLE_LABEL, paper_style_comparison, monte_carlo_p_value, PermutationResult, paired_permutation_test, McNemarResult, mcnemar_exact, mcnemar_from_predictions"
  - "uncertainty.py: wilson_interval, patient_cluster_bootstrap (delegates to stats.cluster_bootstrap, strata = patient label)"
affects: [phase-07, phase-09, phase-10, phase-12, phase-13, phase-16, phase-17]

actuals:
  tokens: 12490       # chars/4 over the added lines of src/ (49959 chars)
  tasks: 3
  commits: 5          # MEASURED rev-list 95469a5..HEAD before the SUMMARY commit (tracer + RED/GREEN + RED/GREEN)
plan_head_before: 95469a543a09e17c71f6976f495e9dd642833fa6
plan_head_after: 7edd98190d818b183337ba4d9296f7f0350bedf8

tech-stack:
  added: []
  patterns:
    - "NumPy at module top, SciPy imported inside functions, no torch (import checked in a subprocess and in-process)"
    - "undefined quantities are None plus a reason; malformed input (non-finite, wrong shape, out-of-range counts) raises ValueError"
    - "resampling cost caps: n_boot / n_permutations in 1..100000, exact_max_n <= 20, chunked 2^n enumeration and chunked sign-flip draws"

key-files:
  created:
    - src/ai/wsi_ai/evaluation/stats.py
    - src/ai/wsi_ai/evaluation/uncertainty.py
    - src/ai/tests/test_stats.py
    - src/ai/tests/test_uncertainty.py
  modified: []

key-decisions:
  - "cluster resampling is replicate-major: one default_rng(seed) stream, per replicate each stratum (sorted by str(key)) draws len(clusters) via rng.integers; this stream layout is the reproducibility contract Phase 16 and 17 wrap"
  - "malformed input (non-finite values, length mismatch, negative counts, bad alternative, n_boot / n_permutations / exact_max_n outside their caps) raises ValueError; only statistically undefined cases return None + reason"
  - "corrected_cv_mean_ci with zero variance or J < 2 reports the mean with ci None and a reason, rather than a degenerate zero-width interval"
  - "wilson_interval snaps the analytically exact boundaries (0 successes -> low 0.0, n successes -> high 1.0) to remove floating-point residue"
  - "a non-integer n_boot / n_permutations / exact_max_n raises TypeError (ruff TRY004); out-of-range values raise ValueError"

patterns-established:
  - "bootstrap CI endpoints are never pinned as literals (P11): tests assert analytic values, determinism, order independence and cluster integrity"
  - "Monte-Carlo p-value +1 rule lives only in monte_carlo_p_value; the permutation branch calls it"

requirements-completed: [EVL-01]

duration: 6min
completed: 2026-10-07
status: complete

coverage:
  - deliverable: "Patient-cluster stratified bootstrap and Wilson interval (D-34, D-35)"
    human_judgment: false
    verification:
      - {kind: test, ref: "src/ai/tests/test_uncertainty.py", status: pass}
      - {kind: test, ref: "src/ai/tests/test_stats.py#test_cluster_bootstrap_indices_order_independent_and_strata_constant", status: pass}
  - deliverable: "Corrected repeated-CV t-test, mean CI, Holm, d_z, win/tie/loss, Welch, pooled d and labelled paper-style column"
    human_judgment: false
    verification:
      - {kind: test, ref: "src/ai/tests/test_stats.py#test_corrected_ttest_hand_example", status: pass}
      - {kind: test, ref: "src/ai/tests/test_stats.py#test_paper_style_label", status: pass}
  - deliverable: "Exact/Monte-Carlo paired permutation, generic Monte-Carlo p-value, exact McNemar and input guards"
    human_judgment: false
    verification:
      - {kind: test, ref: "src/ai/tests/test_stats.py#test_permutation_mc_matches_bruteforce_n20", status: pass}
      - {kind: test, ref: "src/ai/tests/test_stats.py#test_permutation_exact_max_n_capped", status: pass}
  - deliverable: "No verdict wording (better / significant / winner) anywhere in the statistics library"
    human_judgment: true
    rationale: "Prohibition is verified by judgment plus a grep; no test can assert absence of phrasing in future edits"
---

# Phase 05 Plan 13: Statistics and Uncertainty Library Summary

**Single NumPy/SciPy statistics implementation: stratified patient-cluster bootstrap with the Phase 16 `to_dict` keys, Wilson intervals, Nadeau-Bengio corrected t-test and CI, Holm, exact/Monte-Carlo sign-flip permutation and exact McNemar, every function pinned to a CONTEXT hand value and degrading to None plus a reason.**

## Performance

- **Duration:** about 6 min (start 2026-10-06T17:54:40Z, end 2026-10-06T18:00:27Z by the host clock)
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files:** 4 created, 0 modified

## Accomplishments

- Hand values reproduced on the first GREEN run, no formula adjustments needed: corrected t 1.830417 / p 0.141159 / CI [-0.007236, 0.035236] (mean 0.014, s2 1.3e-4, df 4); factor 0.316667 at J = 15; Holm [0.03, 0.06, 0.06, 0.02]; exact permutation d = [1, 2, 3] -> 0.25 (n_permutations 8); McNemar 0.03125 / 0.0625 / 1.0 / 0.038574; Welch t -1.897367, df 5.882353, p 0.107531, pooled d -1.2; d_z 0.632456; Wilson 27/30 -> [0.743789, 0.965400], 0/10 -> [0, 0.277533], 10/10 -> [0.722467, 1.0].
- Resampling is order independent: shuffling rows (with their cluster and stratum labels) yields identical resamples as row-identity multisets; a cluster spanning two strata raises ValueError.
- Monte-Carlo permutation (n = 20, B = 20000, seed 1337) agrees with a chunked 2^20 brute-force enumeration inside the test to within 0.01; the all-equal extreme vector with B = 999 gives p = 1/1000, never 0.
- **Measured runtime of the exact n = 16 enumeration (65,536 sign vectors): about 11 ms** (5 runs: 10.6, 11.3, 11.2, 11.8, 10.9 ms on the Windows laptop, Python 3.12.13, numpy 2.5.2). For reference, the n = 20 cap (1,048,576 vectors, chunked) takes about 200 ms.
- Resource caps hold: `exact_max_n = 21` and `n_boot` / `n_permutations` of 0 or 100001 raise before any work is done.
- `wsi_ai.evaluation.stats` and `uncertainty` import without pulling torch into `sys.modules`.

## Test counts

| Suite | Result |
|-------|--------|
| `src/ai/tests/test_stats.py` | 26 tests, all pass (plan minimum 21) |
| `src/ai/tests/test_uncertainty.py` | 11 tests, all pass (plan minimum 7) |
| `src/ai` full suite | **376 passed, 4 skipped** (before this plan: 339 passed, 4 skipped; +37 new) |

The backend and experiments suites were not touched by this plan and were not re-run.

## Task Commits

1. **Task 1 (tracer): cluster bootstrap end to end + Wilson** - `05fa6ed` (feat)
2. **Task 2 (TDD): corrected t-test, CI, Holm, d_z, win/tie/loss, paper-style column** - RED `8b9b59c` (test), GREEN `7f1bb56` (feat)
3. **Task 3 (TDD): permutation, Monte-Carlo p-value, McNemar, guards** - RED `67a3fdf` (test), GREEN `7edd981` (feat)

Tracer gate: the task `<verify>` (16 tests) re-ran green before expansion; no human-verify gate was declared. Logged: tracer verified end-to-end, expanding.

## TDD Gate Compliance

RED and GREEN commits exist for Tasks 2 and 3 in order (`test(05-13)` before `feat(05-13)`). RED caveat: the RED runs failed with `AttributeError: module 'wsi_ai.evaluation.stats' has no attribute '<function>'` (11 failures for Task 2, 10 for Task 3, the other tests in the module still passing) rather than on an assertion about behaviour, because the functions did not exist yet. The failures are scoped to exactly the target tests and nothing else, so I treated them as valid RED, but a strict reading of the "failing on an assertion" rule would call them weaker than a stub-based RED. The strict `gsd_run check tdd-red-evidence` verdict was not run.

## Deviations from Plan

None - plan executed exactly as written. Judgement calls inside the plan's latitude are listed under key-decisions (ValueError for malformed input, degenerate-CI handling, Wilson boundary snap). Two small lint-driven edits happened during Task 1 (a non-integer resample count raises `TypeError`; two test lines reworded) and are folded into the Task 1 commit.

**Total deviations:** 0 auto-fixed. **Impact:** none.

## Authentication Gates

None.

## Known Stubs

None. A scan of the four new files for empty-value placeholders, TODO/FIXME and unwired data found nothing.

## Prohibition check

`grep -ciE '"(better|significant|winner)"' stats.py` prints 0, and a looser case-insensitive grep for the three words finds no match anywhere in `stats.py`. `PAPER_STYLE_LABEL` is pinned by `test_paper_style_label`.

## Threat Flags

None. No network, auth, file-access or schema surface was added; T-05-34 (hand-value pins, MC vs brute-force, None + reason, method/n on every result) and T-05-35 (input caps with tests) are mitigated as planned.

## Platform notes

Everything here is pure NumPy/SciPy and ran on the Windows host. Nothing in this plan is Linux-specific, so no verification gap needs to be re-run on the reference host. New files use CRLF in the working tree to match neighbours (git stores LF via autocrlf).

## Issues Encountered

None.

## Next Phase Readiness

Ready for the next Phase 05 plan. Phases 7, 9, 10, 12, 13, 16 and 17 can delegate every interval and test to `wsi_ai.evaluation.stats` / `uncertainty`.

## Self-Check: PASSED

- Files present: stats.py, uncertainty.py, test_stats.py, test_uncertainty.py (checked on disk).
- Commits present: 05fa6ed, 8b9b59c, 7f1bb56, 67a3fdf, 7edd981 (checked with `git log`).
- Acceptance greps: 3 task-1 definitions found, 8 task-2 definitions found, `monte_carlo_p_value(` appears 2 times, no module-level torch/scipy import in stats.py or uncertainty.py.
- Plan-level verification: both test modules pass (37), torch-free import assertion passes, full `src/ai` suite 376 passed / 4 skipped.
