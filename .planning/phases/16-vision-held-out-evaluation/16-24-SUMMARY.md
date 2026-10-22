---
phase: 16-vision-held-out-evaluation
plan: 24
subsystem: evaluation
tags: [end-to-end-dry-run, real-dev-rehearsal, exit-gates, full-suites, xr-12, run-dir-confinement, t-16-81, t-16-82, t-16-83]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "evaluate_test.py stages preflight, seed-refits, freeze, run (--confirm-unlock, --rerun), attention (16-11, 16-13, 16-15, 16-17, 16-20, 16-21)"
  - phase: 16-vision-held-out-evaluation
    provides: "heldout_report.py with --publish (16-22) and update_model_card.py (16-23), the backend projection _card_public_fields (16-14) and the synthetic world with make_trained_provenance and the real-state guard (16-08)"
provides:
  - "test_full_pipeline_synthetic_end_to_end: the whole Phase 16 chain through the real CLIs on a trained-provenance tmp world, one counted access"
  - "test_report_and_card_cli_refuse_run_dir_outside_experiments_runs: the shared run-dir confinement of heldout_report.py and update_model_card.py"
  - "experiments/tests/test_heldout_real_dev_rehearsal.py: the opt-in (HELDOUT_REAL_DEV_REHEARSAL=1) real development-slide rehearsal and its rehearse() function, also exercised on the synthetic world"
  - "the pre-real baseline of all five suites and the held checked exit gates"
affects: [16-25 docs, 16-26 real preflight and rehearsal, 16-01/16-02/16-27/16-28 real unlock, report and card update]

actuals:
  tokens: 7600
  tasks: 3
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Fixture relabel of every checkpoint a real-mode freeze reads: make_trained_provenance for the registered members and the folds, and a relabel of the seed-refit checkpoints between seed-refits and freeze (tmp world only)"
    - "A test-only function with a path argument (rehearse) keeps the real-data rehearsal and its synthetic-world check on one code path; the opt-in module is skipped by pytestmark skipif (not a module-level skip) so other modules can import the function"
    - "The shell's WSI_* variables are captured at import and restored by a fixture, undoing the autouse isolation only for the opt-in real test"

key-files:
  created:
    - experiments/tests/test_heldout_real_dev_rehearsal.py
  modified:
    - experiments/tests/test_evaluate_test.py
    - experiments/tests/test_heldout_report.py

key-decisions:
  - "The end-to-end chain includes the seed-refits stage: the seed checkpoints of a fixture world come out labelled synthetic, so they are relabelled trained between seed-refits and freeze exactly as make_trained_provenance relabels the registered members (a real-mode freeze refuses a synthetic member, exit 4)"
  - "The rehearsal does not call check_parity: that gate writes parity.json and falls back to the in-process app path, which could write inference results under the real processed directory. The rehearsal compares the deployed member with EVERY stored development result.json of its exact weights (id re-derived) at most 1e-3, and prints 'NOT COMPARED' when none exists"
  - "No metric value is printed or returned by the rehearsal; its result is counts, timings, peak memory and the parity residual, and every output line carries the label 'development, in-sample for refit members - not performance'"
  - "The rehearse() function sits in the opt-in module and a second test in test_evaluate_test.py runs it on the synthetic world, so 16-26 is not its first execution (the plan declares both files)"

patterns-established:
  - "Refusal tests that must not be vacuous carry a control (a real direct child passes the check with another reason) and are mutation-checked by monkeypatching the resolver in each CLI"

requirements-completed: [EVV-01, EVV-02, EVV-03]

coverage:
  - id: D1
    description: "The whole chain on a trained-provenance copy of the synthetic world: preflight, seed refits, freeze, run --confirm-unlock (refused first without it), attention, heldout_report --publish into the tmp repository, update_model_card for V4 (1.1) and the V0-shaped 1.0 card, then the backend projection reads evaluated, a two-number CI and access count 1; the lock holds 0 accesses until the run and 1 after every later stage, no refusal, manifest equal to the lock"
    requirement: EVV-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_full_pipeline_synthetic_end_to_end"
        status: pass
    human_judgment: false
  - id: D2
    description: "heldout_report.py and update_model_card.py both exit 2 run_dir_outside_runs for a sibling directory, a nested path, a dotdot escape and a symlink that resolves outside the runs dir, write nothing, and let a real direct child through to another reason (control)"
    requirement: EVV-03
    verification:
      - kind: integration
        ref: "experiments/tests/test_heldout_report.py#test_report_and_card_cli_refuse_run_dir_outside_experiments_runs"
        status: pass
    human_judgment: false
  - id: D3
    description: "The opt-in real development-slide rehearsal module skips cleanly with the reason naming HELDOUT_REAL_DEV_REHEARSAL, and its rehearse() code (development-only scoring, disjointness from the test ids, parity, B=10 000 timing, report and published rendering, both scan profiles, in-memory card validation, no metric value emitted, no lock touched) runs and passes on the synthetic world"
    requirement: EVV-02
    verification:
      - kind: integration
        ref: "experiments/tests/test_heldout_real_dev_rehearsal.py (1 skipped, reason names HELDOUT_REAL_DEV_REHEARSAL=1)"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_development_rehearsal_logic_on_the_synthetic_world"
        status: pass
    human_judgment: false
  - id: D4
    description: "The behaviour of the rehearsal on the real development slides (timing, memory, parity with the stored app results, scan profiles over real strata levels, in-memory validation of the six real cards' V4 and V0 blocks)"
    verification: []
    human_judgment: true
    rationale: "Opt-in and deliberately not run in this plan: it reads the real data and runs with the user in 16-26. Only its skip and its synthetic-world execution are verified here."
  - id: D5
    description: "Exit gates: no 'exit 75 / 75 gpu_busy' string in the six Phase 16 files (XR-12), one INFERENCE_PIPELINE_VERSION line ('1.1.0'), the API torch-import guard green"
    verification:
      - kind: other
        ref: "! grep -nE 'exit.{0,12}75|75.{0,12}gpu_busy' <six files> (empty); grep -rn 'INFERENCE_PIPELINE_VERSION = ' src/ai/wsi_ai (one line, 1.1.0); src/backend tests#test_api_process_does_not_import_torch (inside the backend suite, 367 passed)"
        status: pass
    human_judgment: false
  - id: D6
    description: "Five suites at the pre-real baseline: src/ai 4685 selected, the 218 known [rag-build] failures and nothing else, 4466 passed; experiments 795 passed + 1 skipped; backend 367 passed + 1 skipped; vitest 413 passed (22 files), tsc and vite build clean; Playwright 20 passed"
    verification:
      - kind: other
        ref: "src/ai pytest, experiments pytest tests, backend pytest, vitest + tsc + vite build, playwright test (logs 16-24-*.txt in the session scratchpad)"
        status: pass
    human_judgment: false

duration: 62min
completed: 2026-10-21
status: complete
---

# Phase 16 Plan 24: End-to-end proof, run-dir confinement and the opt-in real rehearsal Summary

**The whole held-out chain (preflight, seed refits, freeze, `run --confirm-unlock`, attention, `heldout_report --publish`, `update_model_card` for V4 and V0, backend projection) runs through the real CLIs on a trained-provenance tmp world with exactly one counted access; both downstream CLIs refuse any run dir outside `experiments/runs`; the opt-in development-slide rehearsal is written, skips cleanly and its code is executed on the synthetic world; all five suites are at the pre-real baseline**

## Performance

- **Duration:** 62 min (04:17Z to 05:19Z), of which the experiments suite took 37 min 50 s and the `src/ai` suite 5 min 45 s
- **Started:** 2026-10-21T04:17:16Z
- **Completed:** 2026-10-21T05:19Z
- **Tasks:** 3 (a tracer, a TDD task, an auto task)
- **Files modified:** 3 (one new)

## Accomplishments

- **End to end (D1, tracer).** `test_full_pipeline_synthetic_end_to_end` drives `evaluate_test.main`, `heldout_report.main` and `update_model_card.main` in order on a copy of the synthetic world relabelled trained (fixture only, tmp). The lock count is read only through `TestLock.from_cv_split_dict(...).access_count()` and `lock_files`: 0 and no lock file after preflight, seed refits and freeze; `run` without `--confirm-unlock` is refused (`first_access_requires_confirmation`, still 0); after `run` the count is 1 and stays 1 after attention (`is_new` false), the report with `--publish` and both card updates. It asserts the stage outputs, the published copy in the tmp repository (no slide id, no root path, the held-out label and the access line), both cards loading at `model-card/1.2`, the backend projection (`held_out_test_status` evaluated, `held_out_roc_auc` with a two-float CI and `n_patients`, access count 1, rerun count 0), a lock with one access and no refusal, and a manifest equal to the lock with no rerun.
- **Run-dir confinement (D2).** `test_report_and_card_cli_refuse_run_dir_outside_experiments_runs`: sibling, nested, `..` and symlink-resolved run dirs exit 2 `run_dir_outside_runs` in both CLIs with an empty stdout, a message without a path and no file created anywhere under the tmp tree; a real direct child passes the check and fails later for another reason, so the refusal is not blanket. Mutation check: replacing the resolver in `heldout_report` or in `update_model_card` makes the test fail.
- **Opt-in rehearsal (D3).** `experiments/tests/test_heldout_real_dev_rehearsal.py` skips with "HELDOUT_REAL_DEV_REHEARSAL=1 is not set: the real development-slide rehearsal is opt-in (it runs with the user in 16-26)" (and with a named reason when a real artifact is missing). With the switch it would load the real plan read only, score the six registered members and the V0/V4 fold checkpoints (36 members) through `score_members` on the development ids taken from the frozen split's refit and folds (asserted a subset of the development ids, `isdisjoint` from the test ids, and 120 of them, then again against the raw split file's `test.slide_ids`), compare the deployed member with every stored development `result.json` (at most 1e-3), time the prediction and `compute_artifacts` at B = 10 000, render REPORT.md and the published copy into tmp, apply the run-directory and the published scan profiles, validate the V4 and V0 card blocks in memory against their contracts, and prove that the real models, runs, locks, splits, a shallow processed tree and the docs file are unchanged. Output is labelled "development, in-sample for refit members - not performance"; no metric value is printed. The same `rehearse()` runs in `test_development_rehearsal_logic_on_the_synthetic_world` (18 members, 36 development slides, 648 rows, B = 10 000 in 46 s, parity 0, 14 sections, both scans, V4 card validated).
- **Gates and suites (D5, D6).** XR-12 grep empty over the six files, one `INFERENCE_PIPELINE_VERSION = "1.1.0"`, the API import guard inside the backend suite; counts below.

## Pre-real baseline (all five suites, 2026-10-21, this branch at the commit of this plan)

| Suite | Result |
|---|---|
| `src/ai` (`-o addopts="" -m "not ollama"`) | 4685 selected: **4466 passed, 124 failed + 94 errors = 218, 1 skipped**, 7 `ollama` deselected, 5 min 45 s. The 218 are exactly the known ones: 215 across 18 `test_knowledge_*.py` files and 3 `test_retrieval_linking.py` errors, all `ModuleNotFoundError: bs4` from the `[rag-build]` extra that is not installed; nothing else fails. The suite cannot exit 0 on this host (documented in AGENTS.md); "green" here means that set and no other. |
| experiments (`tests`) | **795 passed, 1 skipped** (the opt-in rehearsal), 37 min 50 s (792 before this plan plus 3 tests) |
| backend | **367 passed, 1 skipped** (`test_phase16_heldout_card.py:100`, the real evaluated card, skips until the unlock) |
| frontend | vitest **413 passed in 22 files**, `tsc --noEmit` clean, `vite build` ok |
| Playwright | **20 passed** (2 clean + 18 seeded) |

## Task Commits

1. **Task 1: End-to-end dry run through every CLI (tracer)** - `a353bb5` (feat). Passed in 76 s before the commit; it ran again inside the full experiments suite (the tracer gate after the commit: 795 passed).
2. **Task 2: Shared run-dir refusal of the downstream CLIs (TDD)** - `752b683` (test). A regression pin, not a RED/GREEN pair: both CLIs already confined the run dir through `paths.resolve_run_dir`, so the test passed at its first run; soundness was shown by the two mutation runs above. The exit gates and the five suites then ran green; no regression was found, so there is no `feat` commit.
3. **Task 3: The opt-in real development-slide rehearsal** - `ff24d21` (test)

**Plan metadata:** the docs(16-24) commit that carries this file.

## Files Created/Modified

- `experiments/tests/test_evaluate_test.py` - `test_full_pipeline_synthetic_end_to_end` with `cli_json`; `test_development_rehearsal_logic_on_the_synthetic_world`
- `experiments/tests/test_heldout_report.py` - `test_report_and_card_cli_refuse_run_dir_outside_experiments_runs`
- `experiments/tests/test_heldout_real_dev_rehearsal.py` - new: `rehearse`, `real_state_snapshot`, `_skip_reason`, `real_environment` and `test_real_development_slide_rehearsal`

## Decisions Made

See `key-decisions`. The one that matters for 16-26: the rehearsal never runs the in-process app path and never writes to `parity.json` under a real directory; if no development slide holds a stored result of the deployed weights it says "parity: NOT COMPARED" instead of failing.

## Deviations from Plan

### Auto-fixed Issues

None - no defect was found in any CLI of the earlier plans; no file outside the plan's three was touched.

### Plan-text deviations (documented, no behaviour lost)

**1. [Design] The seed-refit checkpoints are relabelled trained inside the end-to-end test**
- **Found during:** Task 1
- **Issue:** the plan chain includes `seed-refits`, but in a fixture world the seed refits are trained on synthetic labels and their checkpoints say `synthetic`; a real-mode freeze refuses them (`synthetic_member_in_real_run`, exit 4). The other trained-provenance tests (16-22, 16-23) skip the seed stage.
- **Fix:** between `seed-refits` and `freeze` the test rewrites the provenance word of the two seed `checkpoint.json` files (tmp only), the same fixture relabel `make_trained_provenance` does for the registered members. The freeze then records 2 seed members.
- **Files modified:** `experiments/tests/test_evaluate_test.py`

**2. [Scope] A fourth test, in a declared file, runs the rehearsal code on the synthetic world**
- **Found during:** Task 3
- **Issue:** the opt-in module cannot be run in this plan (the real switch is forbidden here), so its first execution would be the real one in 16-26.
- **Fix:** `rehearse(plan_path, out_dir, ...)` takes the plan as an argument and `test_development_rehearsal_logic_on_the_synthetic_world` (in `test_evaluate_test.py`) calls it on the synthetic world. The opt-in module therefore skips with `pytestmark = skipif` rather than a module-level skip, so it can be imported.
- **Files modified:** `experiments/tests/test_evaluate_test.py`, `experiments/tests/test_heldout_real_dev_rehearsal.py`

**3. [Interpretation] The rehearsal compares parity itself instead of calling `check_parity`**
- `check_parity` writes `parity.json` into a run dir and, when no stored result exists, runs the in-process app path on a development slide, which can write an inference result under the real processed directory. The rehearsal reads every stored development result of the deployed weights instead (the id must re-derive from the bag key, model and weights hash) and asserts at most 1e-3; with no stored result it prints "NOT COMPARED". The real preflight (16-26) still runs the full parity gate.

**4. [Process] Task 2 is a regression pin and has no `feat` commit**
- The behaviour pinned already existed (16-22, 16-23). No TDD RED was possible; the mutation runs prove the test can fail.

**5. [Process] `src/ai` did not exit 0**
- The acceptance line "all exit 0" cannot hold for `src/ai` on this host (218 known failures from the missing `[rag-build]` extra); the failing set was verified to be exactly the known one.

---

**Total deviations:** 0 auto-fixed, 5 documented plan-text or process notes
**Impact on plan:** None on behaviour; the end-to-end and rehearsal checks are stronger than the plan's minimum.

## Issues Encountered

- `ruff check` reports 4 findings in `experiments/tests/test_evaluate_test.py` at lines 386, 429, 465 and 2220 (RUF059 x3, PLC3002) that exist at `HEAD` before this plan; none is in the added code and they were left alone (scope boundary). New code and the new module pass `ruff check` from the repository root with `--config src/ai/pyproject.toml` (the result of `ruff` differs when run from `experiments/`, as in earlier plans).
- Each run of the end-to-end test takes about 75 s (the synthetic template is built once per session).

## Known Stubs

None.

## Threat Flags

None. T-16-81 (the rehearsal touching test slides): development ids from the split's refit and folds, asserted disjoint from the test ids twice (in `rehearse` and against the raw split file), opt-in switch, outputs under `tmp_path`, before and after snapshot of the real trees. T-16-82 (rehearsal numbers read as performance): no metric value is printed or returned, every line and a marker file carry the label. T-16-83 (regressions reaching the irreversible step): all five suites and the gates are green at the baseline above.

## Hand-offs

- **Real state, verified before and after every run of this plan:** `data/eval_locks/` absent, `git status --porcelain data/ experiments/runs/ docs/` empty, `docs/vision-heldout-report.md` absent, the sha256 of the six registered `data/models/checkpoints/*/model_card.json` byte-identical (before and after the `src/ai`, experiments, backend, frontend and Playwright runs). No stage, lock acquisition, `--publish` or `update_model_card.py` ran against the real tree, and `HELDOUT_REAL_DEV_REHEARSAL` was never set.
- **16-26 (real rehearsal, with the user):** `cd experiments && HELDOUT_REAL_DEV_REHEARSAL=1 ../src/backend/.venv/bin/python -m pytest tests/test_heldout_real_dev_rehearsal.py -s -rs`. It needs the six registered models, the real frozen set under `experiments/runs/20261018-1435_ablation_6369376e/refit/`, the processed feature caches and the raw data directory (all present on this host at the time of writing). Expect 36 members (6 frozen + 30 fold), a CPU run (the plan's device is cpu), the B = 10 000 bootstrap over each of them (the synthetic world needed 46 s for 18 members and 36 slides) and a printed "parity: ..." line; if it reads "NOT COMPARED", no development slide holds a stored app result of the deployed weights and the preflight's parity gate will run the app path itself. Read the timings for the real unlock plan's budget; do not read any value as performance.
- **16-25 docs:** none of the three new tests changes a CLI; document the switch `HELDOUT_REAL_DEV_REHEARSAL=1` as test-only (not a `WSI_*` setting).
- **Deferred (not mine):** `src/backend/tests/test_phase10_real_heatmap.py` (about lines 258 and 273) still asserts "not yet evaluated" for the real V0 card and will fail after the real update; recorded in `deferred-items.md` by 16-14 for 16-02.

## Self-Check: PASSED

- Files: `experiments/tests/test_heldout_real_dev_rehearsal.py` exists; `grep -c isdisjoint` prints 5; `grep -c 'score_members('` prints 1.
- Commits: `a353bb5`, `752b683`, `ff24d21` are in `git log --grep="(16-24)"`.
- Acceptance: Task 1 test passes and `git status --porcelain data/ experiments/runs/ docs/vision-heldout-report.md` is empty; Task 2 test passes, the gate grep is empty and `INFERENCE_PIPELINE_VERSION = ` appears once; Task 3 reports skipped with the reason naming `HELDOUT_REAL_DEV_REHEARSAL`.
- Plan verification: the three task commands green, five suites at the baseline above (src/ai: exactly the 218 known), gates empty and single.
- Real state unchanged: `data/eval_locks/` absent, the six real model cards byte-identical, nothing under `data/`, `experiments/runs/` or `docs/` changed.
