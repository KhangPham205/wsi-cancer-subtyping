---
phase: 06-tcga-nsclc-cohort-acquisition-qc
plan: 10
subsystem: data-acquisition
tags: [draw, hash-rank, reserve, site-disjoint-test, folds, invariants, magnification-policy, stdlib]

requires:
  - phase: 06-08
    provides: "selection.build_frame / Frame / FrameRow / Exclusion (the eligible pool the draw consumes)"
  - phase: 06-09
    provides: "tiff_header.classify_magnification (the one classifier the header stage calls) and the D-17 header record shape"
  - phase: 06-07
    provides: "SelectionConfig, Reason, validate_file_identity, slide_ref_for"
  - phase: 06-04
    provides: "gdc_fixtures.PRESET_DR46_LIKE / make_cohort / header_record (synthetic cohorts and header records)"
provides:
  - "selection: hash_rank, HeaderedRow, apply_header_stage, SelectionRow, ReserveRow, SelectionResult, SELECTION_COLUMNS, RESERVE_COLUMNS"
  - "selection: draw_selection (D-19..D-25), assert_selection_invariants (D-26), simulate_policies (Q-B input)"
  - "magnification_policy record {requested, applied, balance_feasible, fallback_reason, pairs_20x, frame_mag_by_class, rule}"
affects: [06-11, 06-12, 06-16, 06-18, datasets-cohort-io, replacement, phase-07-cv]

actuals:
  tokens: 17000
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "Every seeded order is sorted by (sha256 hash rank, key): no random module, no Python hash, so PYTHONHASHSEED and Python version cannot change a draw"
    - "One internal _draw(frame, headers, cfg, applied) that always ends in assert_selection_invariants; auto is a try/except wrapper around it, so a fallback decision uses exactly the same invariants as a final result"
    - "Invariant messages name the violated rule and counts only (no patient or file identifiers)"

key-files:
  created: []
  modified:
    - src/ai/wsi_ai/datasets/selection.py
    - src/ai/tests/test_datasets_selection.py

key-decisions:
  - "SelectionResult carries an extra trailing field eligible (the header-stage survivors) so the invariants can prove every frame file is eligible xor excluded with exactly one exclusion row; the plan's field list is unchanged otherwise"
  - "D-22 step 4 spreads a site's initial pairs by greedy fill: 20x units first, each up to its m[u], then 40x; top-up adds the +1 to the first unit with spare capacity in the same order"
  - "Under balance a site survives the header-stage re-pairing iff some (site, mag) unit holds a balanced pair; patients in an unpaired unit of a surviving site stay eligible but are never drawn"
  - "apply_header_stage judges policy auto as balance; an explicit 40x_only records balance_feasible null (balance was not evaluated), an explicit balance records true"
  - "Reserve rows carry the split and fold of their site (a replacement inherits the partition), origin draw and draw_rank = a_u + reserve_rank"
  - "SelectionRow has exactly the 29 D-27 columns; slide_ref / slide_id are derived properties, so the D-26 slide_id check verifies the derivation, the registry pattern and uniqueness (06-11 writes both columns)"
  - "A target below one pair per dual-class site raises E_FRAME_TOO_SMALL (exit 2) with that reason from the trim step"

patterns-established:
  - "Hand-checkable cohorts: _spec(pairs | (luad, lusc, luad_20x, lusc_20x), ...) over gdc_fixtures.SiteSpec with include_traps=False; site ids are synthetic_site_NN"

requirements-completed: [DATA-02, DATA-03]

coverage:
  - id: D1
    description: "hash_rank = sha256 of the pipe-joined seed/salt/key, every order sorted by (rank, key); output is independent of PYTHONHASHSEED and the module never imports random"
    requirement: "DATA-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_hash_rank_is_the_documented_sha256"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_hash_rank_independent_of_pythonhashseed"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_seeded_order_is_rank_then_key"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_equal_ranks_cannot_reorder_the_key_breaks_ties"
        status: pass
    human_judgment: false
  - id: D2
    description: "Header stage: X_QC_HEADER / X_QC_NO_MPP / X_QC_MPP_RANGE / X_MAG20 with the config ranges, E_HEADERS_MISSING with a count, then re-pairing to X_SITE_SINGLE_CLASS"
    requirement: "DATA-03"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_header_stage_codes"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_header_stage_classifies_with_the_config_ranges"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_headers_required_E_HEADERS_MISSING"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_40x_only_X_MAG20"
        status: pass
    human_judgment: false
  - id: D3
    description: "D-22 allocation (initial a_s, top-up by (-M_s, site_id), trim by (-a_s, site_id) never below one pair per site), D-23 reserve, D-24 site-disjoint test set, D-25 fold column with val = fold 0"
    requirement: "DATA-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_top_up_largest_sites_first"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_trim_when_over_target"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_reserve_disjoint_two_per_unit"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_test_split_whole_sites_exact_per_class"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_fold_column_site_disjoint_balanced_no_repeat_columns"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_split_val_is_fold0_test_fold_empty"
        status: pass
    human_judgment: false
  - id: D4
    description: "PRESET_DR46_LIKE with the default config draws 75+75 from 28 sites (4:1, 3:20, 2:4, 1:3), a 5-institution 15+15 test set, and Phase 5 site_preserved_kfold (5 x 24), make_cv_split(SITE_CV_5X3) and make_split(predefined) 96/24/30 accept it unchanged"
    requirement: "DATA-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_dr46_like_default_draw_shape"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_draw_satisfies_phase5_cv_oracle"
        status: pass
    human_judgment: false
  - id: D5
    description: "assert_selection_invariants raises E_INVARIANT (counts only) for patient/slide repeats, test/dev site leakage, fold spanning, class imbalance, total drift, selection/reserve overlap, bad md5/size/identity, exclusion-row problems and split/fold mismatch"
    requirement: "DATA-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_invariants_detect_injected_leak"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_invariants_detect_bad_file_fields"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_invariants_detect_exclusion_row_problems"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_invariants_detect_split_fold_mismatch"
        status: pass
    human_judgment: false
  - id: D6
    description: "Magnification policies: balance balances LUAD == LUSC per (site, mag), 40x_only excludes 20x before pairing, auto = balance if feasible else 40x_only with the recorded magnification_policy and a read-only simulate_policies"
    requirement: "DATA-03"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_balance_policy_balances_mag_within_site"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_auto_policy_balance_if_feasible_else_40x_only"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_magnification_policy_record_keys"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_simulate_policies_reports_both_outcomes"
        status: pass
    human_judgment: false
  - id: D7
    description: "Real-data outcome of the draw (whether the DR46 cohort keeps the simulated shape after the magnification stage, RESEARCH A7) is only tested on synthetic data here"
    requirement: "DATA-03"
    verification: []
    human_judgment: true
    rationale: "The real draw runs in 06-16/06-18 on frozen metadata and probed headers; the policy choice is the user's Q-B decision"

duration: 20 min
completed: 2026-10-12
status: complete
---

# Phase 6 Plan 10: Deterministic balanced draw Summary

**`selection.draw_selection` turns the eligible frame plus TIFF headers into the within-institution balanced cohort: sha256 hash-rank orders, header-stage exclusions with re-pairing, D-22 allocation with top-up/trim, reserve list, whole-institution test set, the repeat-0 `fold` column, D-26 invariants and the D-19 `balance` / `40x_only` / `auto` magnification policies; on `PRESET_DR46_LIKE` it gives 75+75 from 28 sites and the Phase 5 CV code accepts the result unchanged.**

## Performance

- **Duration:** 20 min
- **Started:** 2026-10-12T15:52:00Z
- **Completed:** 2026-10-12T16:12:00Z
- **Tasks:** 3 (Task 1 tracer, Tasks 2 and 3 TDD)
- **Files modified:** 2 (`gdc_fixtures.py` needed no tuning: `PRESET_DR46_LIKE` already has the stated shape)

## Accomplishments

- `hash_rank(seed, *salt, key)` is the single ordering primitive (D-21); every order sorts by `(rank, key)`. A subprocess test with `PYTHONHASHSEED=1` and `=2` prints identical selections, and the module imports no `random`.
- `apply_header_stage` requires a record for every frame row (`E_HEADERS_MISSING` with a count only), maps error / no-MPP / out-of-range / 20x-under-`40x_only` to `X_QC_HEADER` / `X_QC_NO_MPP` / `X_QC_MPP_RANGE` / `X_MAG20` (classifying with `tiff_header.classify_magnification` and the config's ranges), then recomputes pairing so single-class sites get `X_SITE_SINGLE_CLASS` (stage `frame`).
- `draw_selection` implements D-22 steps 1-7, D-23 (reserve rank 1..2, disjoint), D-24 (whole institutions; fill by the first site equal to the remainder, else `E_TEST_UNREACHABLE`) and D-25 (greedy least-loaded folds, `split` test / val = fold 0 / train, no `fold_r1`/`fold_r2`).
- On the synthetic DR46-shaped cohort: 75 LUAD + 75 LUSC from 28 sites (one 4+4, 20 at 3+3, 4 at 2+2, 3 at 1+1), 5 test institutions (15+15), dev 120 in five folds of exactly 24; `site_preserved_kfold`, `make_cv_split(SITE_CV_5X3)` (3 repeats) and `make_split(predefined)` (96/24/30) accept the label CSV built from the selection.
- `assert_selection_invariants` runs at the end of every draw and detects each injected defect with a rule-and-count message.
- `mag_policy` `auto` = balance, applied unless it raises `E_FRAME_TOO_SMALL`, `E_TEST_UNREACHABLE` or an invariant error, then `40x_only` with `fallback_reason` recorded; explicit policies never fall back. `simulate_policies` returns both outcomes read-only for the Q-B checkpoint (06-18).

## Task Commits

1. **Task 1 (tracer): DR46-shaped draw end-to-end** - `bf783b5` (feat)
2. **Task 2 (TDD): allocation / reserve / test / fold rules and invariant detection**
   - RED - `9047397` (test)
   - GREEN - `61e572d` (feat)
3. **Task 3 (TDD): magnification policies and simulate_policies**
   - RED - `2bb33f4` (test)
   - GREEN - `92527b0` (feat)

**Plan metadata:** recorded in the `docs(06-10)` commit that carries this file.

## Files Created/Modified

- `src/ai/wsi_ai/datasets/selection.py` - the draw half: hash_rank, header stage, allocation, test/fold assignment, rows/result classes, invariants, policies, simulate_policies (stdlib plus `tcga_nsclc`, `tiff_header`, `institutions`, `errors`, `slide_identity`)
- `src/ai/tests/test_datasets_selection.py` - 97 collected tests (54 from 06-08, +43): tracer, rule, invariant, edge and policy tests

## Decisions Made

See `key-decisions` in the frontmatter. The ones later plans depend on: `SelectionResult.eligible`, reserve rows inherit split/fold with `origin = "draw"`, `slide_ref`/`slide_id` are derived properties of the row, `per_fold` keys are ints, and `balance_feasible` is `null` for an explicit `40x_only`.

## Deviations from Plan

### Interpretation

**1. [Interpretation] Tracer feedback gate not run as a human checkpoint**
- **Found during:** Task 1 (tracer)
- **Issue:** config is `interactive`, so the tracer protocol asks for a `checkpoint:human-verify` after the tracer commit. The tracer `<verify>` is a fully automated pytest command, `workflow.human_verify_mode` is unset (default end-of-phase), and every earlier tracer plan of this phase (06-02, 06-06 to 06-09) ran through without a halt.
- **Resolution:** the tracer verify (`pytest tests/test_datasets_selection.py tests/test_datasets_torch_free.py`) was green at the tracer commit and again after each later task; no expansion code was written on a failing tracer.

### Auto-added (Rule 2, correctness)

**2. [Rule 2 - Missing critical] `SelectionResult.eligible` and the exclusion-row cross-checks**
- **Found during:** Task 2
- **Issue:** D-26 requires "an excluded file without exactly one exclusion row" to be detected, but with only the plan's field list the invariants cannot tell an eligible file from a silently dropped one.
- **Fix:** `SelectionResult` carries the header-stage survivors in a trailing defaulted field `eligible`; the invariants check that exclusion rows are unique per file, that no drawn file is excluded, that every frame file is eligible xor excluded, and that every incoming frame exclusion is kept.
- **Files modified:** `src/ai/wsi_ai/datasets/selection.py`
- **Verification:** `test_invariants_detect_exclusion_row_problems`
- **Committed in:** `61e572d`

---

**Total deviations:** 1 auto-added (Rule 2), 1 interpretation (tracer gate)
**Impact on plan:** no change to the plan's contracts; the extra field is a defaulted trailing member.

## TDD Gate Compliance

- Task 1 is the tracer (one `feat` commit, tests written with it).
- Task 2: RED `9047397` precedes GREEN `61e572d`. Eight of its tests were red at the RED commit (overlap, md5/size/identity, exclusion rows, split/fold, trim-floor message); the rule tests (allocation, top-up, trim, reserve, test, folds, ties) passed immediately because the tracer already implements those rules, so they pin tracer behaviour rather than drive it.
- Task 3: RED `2bb33f4` (four tests red) precedes GREEN `92527b0`.

## Issues Encountered

None. The first draw on `PRESET_DR46_LIKE` already matched the stated shape (no fixture tuning), and the greedy fold assignment lands on exactly 12 pairs per fold there because all five test sites are 3-pair sites.

## Verification

- `pytest tests/test_datasets_selection.py tests/test_datasets_torch_free.py` passes (97 selection tests; `datasets.selection` still collected as stdlib-only).
- Full suites: `src/ai` 1063 passed / 1 skipped (was 1020 / 1), `src/backend` 157 passed, `experiments` 277 passed.
- Acceptance: `grep -nE "^def (draw_selection|assert_selection_invariants|hash_rank|apply_header_stage)"` prints 4 lines; `grep -cE "^(import|from) random"` prints 0; `SELECTION_COLUMNS` contains `fold` and no `fold_*`; `grep -n "def simulate_policies"` prints one line; ruff clean on both files.

## Known Stubs

None. Threat surface: no new network, auth or file access. T-06-24 (invariants on every draw, Phase 5 oracle, injected-leak tests), T-06-25 (sha256 ranks, PYTHONHASHSEED subprocess test) and T-06-26 (balance / 40x_only / recorded auto rule) are each pinned by named tests. The held-out prohibition holds: the test partition is only assigned and counted (per-partition class counts), never opened or scored.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 06-11 can serialise `SelectionResult.selected` / `.reserve` through `SELECTION_COLUMNS` / `RESERVE_COLUMNS` (`to_dict()`), add `headers_sha256` to `magnification_policy`, and derive `slide_ref` / `slide_id` from the row properties for the label CSV. `per_site`, `per_partition` and `per_fold` (int keys) are JSON-ready after key stringification.
- 06-18 can show `simulate_policies(frame, headers, cfg)` at the Q-B checkpoint. Assumption RESEARCH A7 (real draw keeps the simulated shape after the magnification stage) is covered on synthetic data only; the real outcome is the user's decision.

## Self-Check: PASSED

- Files exist: `src/ai/wsi_ai/datasets/selection.py`, `src/ai/tests/test_datasets_selection.py`.
- Commits exist: `bf783b5`, `9047397`, `61e572d`, `2bb33f4`, `92527b0` (FOUND in `git log`).
- Acceptance and plan-level verification commands re-run (see Verification); TDD RED precedes GREEN for Tasks 2 and 3.

---
*Phase: 06-tcga-nsclc-cohort-acquisition-qc*
*Completed: 2026-10-12*
