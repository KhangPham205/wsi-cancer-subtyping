---
phase: 16-vision-held-out-evaluation
plan: 03
subsystem: evaluation-wording
tags: [wording, honesty-label, banned-phrases, descriptive-comparison, d-01, d-02, d-20, d-30]

requires:
  - phase: 09-dual-path-ablation
    provides: wsi_ai.evaluation.wording (comparison_wording, BANNED_PHRASES, _checked) and the stats_compare report constants
provides:
  - "wording.held_out_label / held_out_access_line / HELD_OUT_LABEL_PREFIX (label always rendered from the access count)"
  - "wording.SYNTHETIC_FIXTURE_BANNER and wording.R24_CONFOUND_NOTE as the single source (stats_compare rebinds them)"
  - "wording.descriptive_comparison_wording (descriptive test-set wording, V0 confound appended)"
  - "wording.HELD_OUT_BANNED_PATTERNS / check_heldout_text (D-30 phrase gate for held-out text)"
affects: [16-heldout-module, 16-cli, 16-report, 16-model-card, 16-ui-fixtures]

actuals:
  tokens: 9000
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "label text always rendered from a count argument, never hard-coded"
    - "second regex-based banned-phrase checker next to the unchanged Phase 9 tuple"

key-files:
  created: []
  modified:
    - src/ai/wsi_ai/evaluation/wording.py
    - src/ai/tests/test_evaluation_wording.py
    - experiments/stats_compare.py

key-decisions:
  - "descriptive_comparison_wording builds its own undefined reason from _missing_reasons (placeholder valid p) because comparison_wording(family='descriptive') never returns code undefined"
  - "the 'validated' pattern is a clause-scoped regex (no 'not' earlier in the same clause), not the plan's literal (?<!not )validated, so that 'not clinically validated' passes as D-30 requires"
  - "Phase 9 phrases keep substring semantics in the held-out patterns (so 'improves' is rejected through 'proves'), a strict superset of BANNED_PHRASES"

patterns-established:
  - "Held-out text passes check_heldout_text before it leaves wording.py"

requirements-completed: [EVV-01, EVV-03]

coverage:
  - id: D1
    description: "held_out_label and held_out_access_line render the D-01/D-02 sentences from the counts, reject a count below 1, and the label passes scan_public_payload(forbid_internal_ids=True)"
    requirement: "EVV-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_evaluation_wording.py#test_held_out_label_renders_access_count_and_passes_privacy_scan"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_evaluation_wording.py#test_held_out_access_line_counts"
        status: pass
    human_judgment: false
  - id: D2
    description: "SYNTHETIC_FIXTURE_BANNER and R24_CONFOUND_NOTE defined once in wording.py; stats_compare binds its SYNTHETIC_BANNER and R24_CONFOUND_NOTE to the same objects (Phase 9 report text unchanged)"
    requirement: "EVV-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_evaluation_wording.py#test_synthetic_banner_and_confound_single_source"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_ablation.py (68 passed)"
        status: pass
    human_judgment: false
  - id: D3
    description: "descriptive_comparison_wording returns code descriptive (never better/worse), carries the R-24 note for V0 pairs, and returns undefined with a reason for unusable delta or CI"
    requirement: "EVV-03"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_evaluation_wording.py#test_descriptive_comparison_wording_adds_test_context"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_evaluation_wording.py#test_descriptive_comparison_wording_v0_pair_carries_confound"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_evaluation_wording.py#test_descriptive_comparison_wording_undefined_inputs"
        status: pass
    human_judgment: false
  - id: D4
    description: "check_heldout_text raises on every D-30 pattern and passes the three negated forms; BANNED_PHRASES unchanged"
    requirement: "EVV-03"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_evaluation_wording.py#test_heldout_banned_patterns_reject_d30_phrases"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_evaluation_wording.py#test_heldout_banned_patterns_negations_allowed"
        status: pass
    human_judgment: false

duration: 30min
completed: 2026-10-20
status: complete
---

# Phase 16 Plan 03: Held-out honesty wording Summary

**Held-out label and access line rendered from the test-access count, descriptive-only test-set comparison wording with the V0 input-size confound, and a regex D-30 banned-phrase gate, all in `wsi_ai.evaluation.wording` with the Phase 9 banner and confound text now defined once.**

## Performance

- **Duration:** about 30 min (start time was not captured; approximate)
- **Completed:** 2026-10-20
- **Tasks:** 2 (tracer + TDD), 3 commits
- **Files modified:** 3

## Accomplishments

- `held_out_label(30, 5, 1)` returns the exact D-01 sentence; the count is an argument (counts below 1 and non-integers raise ValueError); the text passes the privacy scan with `forbid_internal_ids=True`. `held_out_access_line(2, 1)` returns "test accessed 2 time(s); recomputed 1 time(s)".
- `SYNTHETIC_FIXTURE_BANNER` and `R24_CONFOUND_NOTE` live in wording.py; `experiments/stats_compare.py` rebinds `SYNTHETIC_BANNER` and `R24_CONFOUND_NOTE` to them (identity checked), so the Phase 9 report text is byte-identical (experiments `test_ablation.py`, 68 passed).
- `descriptive_comparison_wording` wraps `comparison_wording(family="descriptive")`, formats "Descriptive test-set difference {a} − {b}: Δ = …, 95 % CI […] (not a confirmatory test; n = …)", appends the R-24 note for any pair with V0, and returns code `undefined` (with the reason, no number) for an unusable delta or CI.
- `HELD_OUT_BANNED_PATTERNS` and `check_heldout_text` implement D-30; every wrapper text goes through the checker. `BANNED_PHRASES` is unchanged.

## Task Commits

1. **Task 1 (tracer): held-out label and access line, single-source banner and confound** - `6c2bc64` (feat)
2. **Task 2 (TDD) RED: failing tests for descriptive wording and banned patterns** - `22c6283` (test)
3. **Task 2 (TDD) GREEN: descriptive wording and the checker** - `4c29f60` (feat)

No REFACTOR commit (nothing to clean up). Tracer gate: the verify command (wording tests plus the stats_compare identity check) passed after the tracer commit and again at the end.

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/wording.py` - label, access line, constants, descriptive wrapper, banned patterns and checker
- `src/ai/tests/test_evaluation_wording.py` - 7 plan-named tests (plus 15 parametrized D-30 cases); 35 tests in the file, all pass, the pre-existing ones unchanged
- `experiments/stats_compare.py` - two literal constants replaced by rebinding to wording

## Decisions Made

See `key-decisions` in the frontmatter. The first two are deviations from the plan's literal text (below).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Plan's `(?<!not )validated` rejects "not clinically validated"**
- **Found during:** Task 2 (writing the negation test)
- **Issue:** the lookbehind only allows "validated" directly after "not ", but D-30 and the plan's own behaviour require "not clinically validated" to pass.
- **Fix:** the pattern is clause-scoped: "validated" matches only when no "not" occurs earlier in the same clause (clause = text between `.;:!?` or line breaks). "not clinically validated", "not validated explanations" pass; "The model is validated." raises. `severity` keeps the plan's `(?<!not )severity`.
- **Files modified:** `src/ai/wsi_ai/evaluation/wording.py`
- **Verification:** `test_heldout_banned_patterns_reject_d30_phrases`, `test_heldout_banned_patterns_negations_allowed`
- **Committed in:** 4c29f60

**2. [Rule 1 - Bug] `comparison_wording(family="descriptive")` never returns `undefined`**
- **Found during:** Task 2
- **Issue:** the plan says an undefined delta or CI takes "the reason from comparison_wording", but the descriptive family silently omits missing parts and returns code `descriptive`.
- **Fix:** the wrapper still calls `comparison_wording(family="descriptive")`, and derives the reason from the shared `_missing_reasons` checker (placeholder valid p, since a descriptive comparison has no Holm p); the text format matches comparison_wording's "Undefined for ... : reason." Non-finite or reversed CI is also undefined.
- **Files modified:** `src/ai/wsi_ai/evaluation/wording.py`
- **Verification:** `test_descriptive_comparison_wording_undefined_inputs`
- **Committed in:** 4c29f60

---

**Total deviations:** 2 auto-fixed (2 Rule 1). **Impact:** both make the plan's stated behaviour achievable; no scope change.

## Issues Encountered

- `ruff check experiments/stats_compare.py` reports 14 pre-existing findings (for example ISC004 at lines 827 and 845, outside this plan's edit); not touched. `ruff format --check` also fails on wording.py before and after (formatting is not enforced in this repo); my two Python files have no ruff check findings.
- The `src/ai` suite was run while an experiments test run (`test_ablation.py`) was executing in the same call batch, then re-run alone; the numbers below are from the isolated run.

## Verification Results

- `tests/test_evaluation_wording.py`: 35 passed.
- stats_compare identity check: exit 0. `experiments/tests/test_ablation.py` (the stats_compare consumer): 68 passed. The full experiments suite (about 14 min) was not run: only two constants were rebound.
- `src/ai` suite alone: 4591 tests collected, 218 failed or errored, 1 skip expected; pass count is derived (4591 - 218 - 1 = 4372), because the repo's quiet pytest config prints no totals line. The failing set is exactly the known Phase 11 set: all 218 are in `test_knowledge_*` files plus `test_retrieval_linking.py` (3 setup errors), the root causes being `No module named 'bs4'`, `'lxml'`, `'pypdf'` (the `[rag-build]` extra). Nothing outside those files failed; `test_evaluation_wording.py` has no failures.
- Held-out test untouched: `data/eval_locks/` still absent; no TestLock, no `evaluate_test.py`, no test slide was used.

## Known Stubs

None.

## Threat Flags

None (the new text holds counts only; T-16-01..03 mitigated as planned).

## Next Phase Readiness

Plans that render held-out text (heldout module, CLI, REPORT, card, UI fixtures) can import `held_out_label`, `held_out_access_line`, `descriptive_comparison_wording` and `check_heldout_text` from `wsi_ai.evaluation.wording`.

## Self-Check: PASSED

- Files exist: wording.py, test_evaluation_wording.py, stats_compare.py (modified, tracked); commits 6c2bc64, 22c6283, 4c29f60 present in `git log`.
- TDD gate: `test(16-03)` commit (22c6283) precedes `feat(16-03)` (4c29f60).
