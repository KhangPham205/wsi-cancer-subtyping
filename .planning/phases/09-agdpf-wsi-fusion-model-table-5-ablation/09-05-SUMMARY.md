---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
plan: 05
subsystem: testing
tags: [behaviour-tests, synthetic-signal, layernorm-invariance, train_mil, cpu, dual-path]

requires:
  - phase: 09-agdpf-wsi-fusion-model-table-5-ablation
    provides: "09-01: DualPathABMIL, DualPathABMILConfig (input_norm layernorm|none), factory entry dual_path_abmil"
provides:
  - "make_branch_signal_bags + InMemoryBagDataset test helpers (train_mil dataset protocol over arrays)"
  - "test_v4_learns_branch_two_signal_tracer: seeded V4 run through train_mil via the factory"
  - "test_signal_only_in_branch_two_is_learned: V4/V3 learn the branch-2 signal, V1 on branch 1 does not, branch permutations attribute the decision"
  - "test_constant_shift_signal_is_invisible_under_layernorm: LN invariance pinned with an input_norm none positive control"
  - "test_gradients_reach_both_branches and test_eval_deterministic"
affects: [09-06, 09-07, ablation-runner, report-ui]

actuals:
  tokens: 2400
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Learning-behaviour tests share one fixture builder, one budget context manager (each test asserts its own wall time <= 20 s) and restore_best=False so no best-epoch selection on 40 val bags inflates the chance-level controls"
    - "Branch attribution by permuting one branch block across val bags of a trained model (fixed seeded permutation)"

key-files:
  created: []
  modified:
    - src/ai/tests/test_dual_path.py

key-decisions:
  - "Training config for the fixture tests: 16 epochs, lr 5e-3, weight_decay 0, restore_best=False, so the reported accuracy is the final epoch's and the three-model test fits the 20 s budget"
  - "Signal direction and every CONTEXT threshold (0.9 / 0.7 / 0.85) unchanged; no model change was needed"

patterns-established:
  - "Synthetic accuracies stay in tests only (09-05 prohibition, T-09-09): thresholds are asserted, never written to any report or JSON"

requirements-completed: [FUS-01]

coverage:
  - id: D1
    description: "A V4 model trained through the shared trainer (train_mil, architecture dual_path_abmil) learns a signal that exists only in branch 2"
    requirement: FUS-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_dual_path.py#test_v4_learns_branch_two_signal_tracer"
        status: pass
    human_judgment: false
  - id: D2
    description: "The decision follows the branch carrying the signal: V4/V3 >= 0.9, V1 on branch 1 <= 0.7, permuting branch 2 drops V4 to <= 0.7, permuting branch 1 keeps it >= 0.85"
    requirement: FUS-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_dual_path.py#test_signal_only_in_branch_two_is_learned"
        status: pass
    human_judgment: false
  - id: D3
    description: "LayerNorm invariance pinned: a +2 shift on all 16 branch-2 dims is unlearnable under input_norm layernorm (<= 0.7) and learnable with input_norm none (>= 0.9)"
    requirement: FUS-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_dual_path.py#test_constant_shift_signal_is_invisible_under_layernorm"
        status: pass
    human_judgment: false
  - id: D4
    description: "One backward pass leaves non-zero gradients on both branch aligners; two eval forwards of one bag are bit-identical"
    requirement: FUS-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_dual_path.py#test_gradients_reach_both_branches"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_dual_path.py#test_eval_deterministic"
        status: pass
    human_judgment: false

duration: 9 min
completed: 2026-10-18
status: complete
---

# Phase 9 Plan 05: Dual-path learning-behaviour tests Summary

**Seeded CPU training of the dual-path model through train_mil proves it learns a signal placed only in branch 2, attributes the decision to that branch by block permutation, and pins that LayerNorm erases a constant shift (with an input_norm none positive control).**

## Performance

- **Duration:** 9 min
- **Started:** 2026-10-18T04:58:03Z
- **Completed:** 2026-10-18T05:07:00Z
- **Tasks:** 2
- **Files modified:** 1 (tests only; no model change)

## Accomplishments

- Fixture `make_branch_signal_bags`: 64-instance bags, 16+16 branch columns of N(0,1) noise, positives add +2 on branch-2 dims 0-3 in round(0.1 x 64) = 6 instances (the LayerNorm-preserved direction); 80 train / 40 val balanced bags, numpy `default_rng` seeds.
- Tracer: V4 (align 8, hidden 16, attention 8, ca_reduction 2, input_norm layernorm) trained through `train_mil(..., architecture="dual_path_abmil")` reaches the val accuracy threshold (>= 0.9) inside the 20 s budget.
- Branch attribution matrix: V4 and V3 >= 0.9, V1 on columns 0-15 <= 0.7, and a fixed seeded permutation of branch-2 blocks across val bags drops V4 to <= 0.7 while permuting branch-1 blocks keeps it >= 0.85.
- LayerNorm invariance (RESEARCH Pitfall 1): the same fixture with +2 on all 16 branch-2 dims stays <= 0.7 under layernorm and reaches >= 0.9 with `input_norm: none`, showing the fixture is learnable and that the failure is the norm, not the data.
- `test_gradients_reach_both_branches` (non-zero grads on `aligners.0.proj.weight` and `aligners.1.proj.weight`) and `test_eval_deterministic` (logits, attention, class contributions and channel gates bit-identical across two eval forwards).
- Tracer gate auto-approved (user policy: auto-approve if green): the tracer `<verify>` was re-run after its commit and passed before any expansion task started.

## Task Commits

1. **Task 1: Tracer, V4 learns the branch-2 signal end to end through train_mil** - `a87f617` (test)
2. **Task 2: Attribution matrix, LayerNorm invariance with control, gradients, determinism** - `39e6d09` (test)

**Plan metadata:** recorded by the docs commit that follows this file (`docs(09-05): complete ...`).

_Note: Task 2 is marked `tdd="true"` but adds tests over the already-implemented 09-01 model; the plan is `type: execute`, so no RED/GREEN gate applies and every new test passed on first run against the unchanged model._

## Files Created/Modified

- `src/ai/tests/test_dual_path.py` - fixture builder, in-memory bag dataset, budget context manager, five learning-behaviour tests (+185 lines; existing tests untouched)

## Decisions Made

- 16 epochs at lr 5e-3, weight_decay 0, `restore_best=False`. The last epoch's weights are reported, so best-of-N-epochs selection on 40 val bags cannot inflate the chance-level controls (V1, constant shift under LN). 16 epochs keeps the three-model test around 5 s; observed final-epoch values were V4 0.975, V3 0.925, V1 0.525, permuted branch 2 0.475, permuted branch 1 0.975, constant shift with LN 0.525 and with input_norm none 1.0.
- No threshold was loosened, the signal direction was not changed and `dual_path.py` was not touched (the plan allowed a model fix only if a test revealed a defect; none did).

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered

- None. Ruff reports I001 (import order) on `test_dual_path.py`; this is pre-existing at `e51829d` and was left alone (out of scope), as was the file's pre-existing non-ruff-format style.
- Test wall time varied between roughly 3 s and 9.5 s per test across runs (CPU thread contention); all stay well under the asserted 20 s.

## Known Stubs

None.

## Threat Flags

None. No new network, auth, file or schema surface; T-09-09 (synthetic accuracies quoted as performance) is mitigated because the thresholds exist only as assertions in the test file, and T-09-10 (slow CPU tests) by the per-test 20 s budget assertion and tiny dims.

## User Setup Required

None - no external service configuration required.

## Verification

- `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_dual_path.py -o addopts="" -q`: 36 passed.
- `... -k "signal_only or constant_shift or gradients_reach or eval_deterministic"`: all four pass; `grep -c "0.9"` prints 4 and `grep -c "0.85"` prints 1; `grep -c 'architecture="dual_path_abmil"'` prints 1 (at Task 1).
- Full `src/ai` suite (GPU lease free): 1677 passed, 1 skipped (baseline 1672 + 5 new tests; skip is tests/test_filelock.py:133).

## Next Phase Readiness

- FUS-01 first sentence of ROADMAP SC1 ("a synthetic test puts the signal only in branch 2") is covered and passing, with the LN invariance pinned.
- `make_branch_signal_bags` and `InMemoryBagDataset` are reusable by later dual-path tests in `test_dual_path.py`.

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Completed: 2026-10-18*

## Self-Check: PASSED

- FOUND: src/ai/tests/test_dual_path.py (five new tests present)
- FOUND commits: a87f617, 39e6d09
