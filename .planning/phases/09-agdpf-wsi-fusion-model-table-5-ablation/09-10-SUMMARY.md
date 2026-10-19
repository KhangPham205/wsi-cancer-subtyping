---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
plan: 10
subsystem: evaluation
tags: [wording, small-n, honesty, torch-free, phase16-reuse]

requires:
  - phase: 09-agdpf-wsi-fusion-model-table-5-ablation
    provides: "frozen protocol wording.no_difference string ('no detectable difference at this sample size'), D-33 rule set"
provides:
  - "wsi_ai.evaluation.wording: comparison_wording, detectable_delta_statement, BANNED_PHRASES, CODES, FAMILIES (torch-free, numpy-free, stdlib only)"
  - "One small-n wording implementation for the Phase 9 ablation report (09-20), the model card and Phase 16"
affects: [09-20 stats_compare, 09-ablation-report, phase-16-comparisons, model-card]

actuals:
  tokens: 9500
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Pure string-builder module with module-level constants and a defence-in-depth banned-phrase check that raises ValueError"
    - "Undefined statistics reported as code 'undefined' with the reason (None + reason convention), never silently worded"

key-files:
  created:
    - src/ai/wsi_ai/evaluation/wording.py
    - src/ai/tests/test_evaluation_wording.py
  modified: []

key-decisions:
  - "Direction of better/worse is read from the CI (lo > 0 / hi < 0) and the reported delta must lie inside its own CI, else the comparison is 'undefined' rather than worded"
  - "Descriptive family never inspects significance: always code 'descriptive', text prefixed 'Descriptive only: ' and tolerant of missing delta/CI"
  - "detectable_delta_statement keeps the VISION section 6 value (about 0.04) only as an a-priori label; when the caller passes an observed corrected-CI half-width it states that number (2 decimals) and omits the a-priori text (Pitfall 8, DR-14)"

patterns-established:
  - "Wording codes are a stability contract (CODES order from D-33); Phase 16 relies on 'descriptive'"
  - "p formatted as 'p = 0.0100' (3 significant digits) or 'p < 0.001'"

requirements-completed: [FUS-03, FUS-04]

coverage:
  - id: D1
    description: "comparison_wording words better/worse only for a confirmatory comparison with p_adj < alpha and a CI excluding 0; otherwise 'No detectable difference at this sample size between {a} and {b} (...)'"
    requirement: FUS-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_evaluation_wording.py#test_better_requires_significance_and_ci"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_evaluation_wording.py#test_no_detectable_difference_wording"
        status: pass
    human_judgment: false
  - id: D2
    description: "Descriptive family always returns code 'descriptive' with 'Descriptive only: ' text; missing or unusable statistics for a confirmatory comparison return code 'undefined' naming the reason"
    requirement: FUS-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_evaluation_wording.py#test_descriptive_family_never_better"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_evaluation_wording.py#test_undefined_when_statistics_missing"
        status: pass
    human_judgment: false
  - id: D3
    description: "No produced text contains a banned phrase (case-insensitive) across a grid of deltas, CIs, p values, both families and the detectability statement; the internal guard raises ValueError"
    requirement: FUS-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_evaluation_wording.py#test_banned_phrases_absent"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_evaluation_wording.py#test_banned_phrase_guard_raises"
        status: pass
    human_judgment: false
  - id: D4
    description: "detectable_delta_statement gives the a-priori 0.04 statement labelled a-priori, or the observed corrected-CI half-width rounded to 2 decimals"
    requirement: FUS-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_evaluation_wording.py#test_detectable_delta_statement_a_priori_and_observed"
        status: pass
    human_judgment: false

duration: 25min
completed: 2026-10-18
status: complete
---

# Phase 9 Plan 10: Small-n Comparison Wording Summary

**Torch-free `wsi_ai.evaluation.wording` that words a comparison better/worse only under the confirmatory + Holm-significant + CI-excludes-0 rule, otherwise "No detectable difference at this sample size", with a banned-phrase guard and a data-conditional detectability statement.**

## Performance

- **Duration:** about 25 min
- **Completed:** 2026-10-18
- **Tasks:** 2 (1 tracer, 1 TDD)
- **Files modified:** 2 (both created)

## Accomplishments
- `comparison_wording(*, a, b, metric, delta, ci95, p_adj, alpha, family)` returns `{"code", "text"}` with codes `better | worse | no_detectable_difference | descriptive | undefined`, following D-33 exactly; the no-difference text is consistent with the frozen protocol's `wording.no_difference`.
- `BANNED_PHRASES = ("no difference", "equivalent", "outperform", "proves")` is enforced by a final internal check that raises `ValueError`, and by a grid sweep test (2 families x 7 deltas x 3 CI widths x 8 p values, all five codes reached).
- `detectable_delta_statement(n_dev, *, observed_ci_half_width=None)` is a pure formatter: a-priori (VISION section 6, about 0.04, labelled a-priori) or the observed corrected-CI half-width supplied by the caller (09-20), per Pitfall 8 / DR-14.

## Task Commits

1. **Task 1: One confirmatory comparison worded end to end with the banned-phrase guard (tracer)** - `e672721` (feat)
2. **Task 2 RED: failing tests for no-detectable-difference, descriptive, undefined and detectability wording** - `0ea890c` (test)
3. **Task 2 GREEN: detectable-delta statement and wording polish** - `badb84e` (feat)

**Plan metadata:** committed separately (docs: complete plan)

**Tracer gate auto-approved (user policy: auto-approve if green).** The tracer `<verify>` (`pytest tests/test_evaluation_wording.py`) was re-run after the commit and passed before Task 2 began.

## Files Created/Modified
- `src/ai/wsi_ai/evaluation/wording.py` - small-n wording constants and pure formatting functions (stdlib only)
- `src/ai/tests/test_evaluation_wording.py` - 8 test functions, 13 cases (the 6 plan-named tests plus an unknown-family/alpha rejection test and a guard-raises test; undefined test is parametrized over 6 cases)

## Decisions Made
- The reported delta must lie inside its own 95 % CI, otherwise the comparison is `undefined` (inconsistent inputs are never worded as a result).
- better vs worse is read from the CI sign, so an inconsistent delta sign cannot flip the claim.
- `family` outside `FAMILIES` and `alpha` outside (0, 1) raise `ValueError` (programmer error), while data problems yield `undefined`.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] "Holm-adjusted p = < 0.001" read badly**
- **Found during:** Task 2 (manual output inspection after GREEN)
- **Issue:** the plan's "p with 3 significant digits, '< 0.001' below that" produced "p = < 0.001" if the sign was prefixed unconditionally.
- **Fix:** `_format_p` returns the relation with the value ("= 0.0100" or "< 0.001"); added an assertion to the tracer test.
- **Files modified:** wording.py, test_evaluation_wording.py
- **Verification:** 13 tests pass.
- **Committed in:** badb84e

**2. [Rule 3 - Blocking] mypy/ruff cleanliness**
- **Found during:** Task 2 verification
- **Issue:** unused `Mapping` import and mypy `arg-type` errors on optional values.
- **Fix:** removed the import, typed `_is_number` / `_usable_ci` as `TypeGuard`.
- **Verification:** `ruff check` and `mypy` clean on the module.
- **Committed in:** badb84e

---

**Total deviations:** 2 auto-fixed (1 bug, 1 blocking)
**Impact on plan:** cosmetic and typing only; no scope change.

## TDD Gate Compliance

Task 2 RED commit `0ea890c` (collection failed with ImportError for `detectable_delta_statement`) precedes GREEN `badb84e`. Note: the tracer already implemented all of `comparison_wording` (needed for its better/no-difference logic), so the comparison tests added in the RED commit would have passed on their own; only the detectability tests (and the import) were genuinely red. No REFACTOR commit.

## Issues Encountered
None. Full `src/ai` suite after the plan: 1634 passed, 1 skipped (baseline 1621 + 13 new); GPU lease was free.

## User Setup Required
None - no external service configuration required.

## Next Phase Readiness
- 09-20 (`experiments/stats_compare.py`) can call `comparison_wording` per comparison and pass the observed corrected-CI half-width to `detectable_delta_statement`; Phase 16 can rely on the `descriptive` code.
- No blockers.

## Self-Check: PASSED

- FOUND: src/ai/wsi_ai/evaluation/wording.py, src/ai/tests/test_evaluation_wording.py
- FOUND commits: e672721, 0ea890c, badb84e
- Acceptance: `def comparison_wording` count 1, `def detectable_delta_statement` count 1, torch/numpy import count 0, plan verification green.

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Completed: 2026-10-18*
