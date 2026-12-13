---
phase: 20-transmil-vs-mambamil
plan: 20D-D1
status: complete
commits: 3
plan_head_before: 1590a48e7a56cccea7d1a17b2c89a90f351f81dc
plan_head_after: 313a4eb3e4664d5e47b5793381e9c795d33ad093
tasks: 3
files:
  created:
    - experiments/notebooks/phase20/20D-01_m1_refit_source.ipynb
    - experiments/tests/test_refit_context_baselines.py
    - experiments/kaggle/phase20d_m1_refit/make_notebook.py
    - experiments/kaggle/phase20d_m1_refit/phase20d_m1_refit.ipynb
    - experiments/kaggle/phase20d_m1_refit/kernel-metadata.json
  modified:
    - experiments/refit_context_baselines.py
---

# Phase 20D-D1: Refit script supports M1 (+ Mamba) — Summary

One-liner: `refit_context_baselines.py` accepts M1 with CPU-only tests, a local executed
notebook reproduces the M1 source/calibration half (E=2, T=3.0487), and the Kaggle
phase20d M1 refit kernel directory is prepared (not pushed).

## Tasks

| # | Task | Commit | Result |
|---|------|--------|--------|
| 1 | Prototype the M1 refit source/calibration half in a local notebook | `f6ac021` | Executed notebook asserts all signed M1 CV pins (protocol/split/cache/binding/training-defaults SHAs, 15/15 units, test_access_count 0), best epochs `[2,4,2,2,1,3,1,3,2,1,3,1,3,4,1]`, E=2, pooled-OOF T=3.0487; counts/hashes only |
| 2 | Accept M1 in refit_context_baselines.py with a CPU-only test | `13a1acf` | `--variant` gains M1; `validate_cv_output()` extracted and used by `main()` with frozen 3x5 defaults; new test file passes |
| 3 | Prepare the Kaggle phase20d_m1_refit kernel directory (no push) | `313a4eb` | Generator + notebook + kernel-metadata; regen clean; cells compile; never pushed |

## Test report

- `experiments/tests/test_refit_context_baselines.py` (6 new tests: M1 in `--help`,
  synthetic 2x2 accept, tampered-variant / tampered-config / test-access / incomplete-coverage
  rejections) + `experiments/tests/test_run_context_cv.py` (28 tests, P1/P1-cls behaviour guard):
  **34 passed, 0 failed** (foreground, absolute venv python, `TMPDIR=$HOME/.cache/wsi-pytest-tmp`).
- Notebook executed in place with the `wsi-repo` kernel (`nbconvert --inplace`); no cell errors;
  source grep clean (`slide_id`/`patient_key` absent), output grep clean (`slide_id`/barcode absent).
- Kernel generator re-runs deterministically (no diff); all 7 code cells `ast.parse`-clean;
  no `kaggle kernels push` / dataset create/version references anywhere in the new files.
- Real-data equivalence: the refactored `validate_cv_output()` accepts the signed M1 CV dir
  unchanged (15 units, 360 rows, same best-epoch list) before the test-only synthetic coverage.

## Deviations from Plan

### Auto-fixed issues

**1. [Rule 1 - Bug] Test fixture helper missed `mkdir` before writing files**
- **Found during:** Task 2 (first pytest run: 5 failed / 29 passed).
- **Issue:** `_write_cv_dir` wrote `run_config.json` into a never-created directory (`FileNotFoundError`).
- **Fix:** Added `cv_dir.mkdir(parents=True)` in the helper; no production code changed.
- **Commit:** `13a1acf` (fix included before commit; final run 34 passed).

**2. [Rule 1 - Bug] Wrong cell-count assertion in my own Task 3 check**
- **Found during:** Task 3 verification.
- **Issue:** I asserted 9 notebook cells; the generator writes 8 (1 markdown + 7 code).
- **Fix:** Corrected the ad-hoc check to the plan's exact verify command, which passes.
  No file changes; the plan's verify does not pin a cell count.

### Deliberate design points (plan-compatible, no behaviour change to frozen paths)

- **Coverage check generalised, acceptance identical on real inputs.** The old inline
  `len(rows) != 360` check is now `validate_cv_output(..., repeats=3, folds=5)`: per-repeat
  slide-set equality plus `len(rows) == repeats * |set|` (no duplicates). On the signed M1
  output it accepts exactly the same data (verified: 360 rows); on tampered grids (differing
  repeat sets, dropped rows) it rejects — strictly stronger, serving threat T-20D-01.
  P1/P1-cls call the same defaults, so their real-run behaviour is unchanged.
- **Parity logits file for D2.** Kernel cell 6 logs hashes/counts only (per plan) and saves
  `parity_kernel_logits.json` with the 3x2 logits rounded to 3 decimals (preserves the 2e-3
  D2 comparison: rounding error <= 5e-4) plus exact-byte sha256 and shapes. The cell-7
  manifest stays counts/hashes-only; the logits file carries no identifiers and passes the
  same identifier scan. This is the D2 parity input the plan asks cell 5 to produce.
- Notebook generator lives at `~/.cache/wsi-gen/make_nb20d_01.py` (outside the repo, per plan);
  only the generated `.ipynb` is committed. Generator sources contain no `slide_id`/`patient_key`.

## Known Stubs

None. No placeholders, TODOs, or unwired paths in the committed files. `REQUIRED_COMMIT = None`
in the kernel generator is the plan-mandated fill-at-push placeholder, documented in the
notebook's first markdown cell ("MUST be filled ... before pushing") with a fail-fast assert.

## Threat Flags

None beyond the plan's `<threat_model>`. Mitigations implemented as specified: pin asserts
(T-20D-01) in the notebook (Task 1), the refit validator (Task 2) and the kernel (Task 3);
counts/hashes-only outputs plus identifier scan (T-20D-02); sha256-checked wheels and no push
(T-20D-SC).

## Human checkpoints (not run, per plan)

- No `kaggle kernels push`, dataset create/version, or download was run; no upload of any kind.
- The GPU refit itself (D3 run) and the D2 parity decision stay for the follow-up plans.

## Self-Check: PASSED

- Files exist: all 5 created + 1 modified file verified on disk.
- Commits exist: `f6ac021`, `13a1acf`, `313a4eb` are ancestors of HEAD on `phase20c-compare`.
- Working tree holds only the pre-existing unrelated user changes
  (`.planning/phases/20-transmil-vs-mambamil/20C-COMPARE-RUN.md`,
  `docs/s44163-026-01492-w.pdf`, plus untracked items listed in the task constraints);
  none were staged or modified by this plan.
- SUMMARY.md, PLAN.md and STATE.md are intentionally uncommitted (orchestrator commits them).

## Orchestrator follow-up (2026-12-13)

The parity cell originally saved rounded kernel logits for a later local comparison, but the development
Phikon-v2 features exist only on Kaggle. Fixed in `fix(20D-01)`: the Kaggle notebook now builds the same
weights with `scan_backend: reference`, runs both scans on three bags (smallest >= 100 patches, median, largest),
writes `parity_kernel_vs_reference.json` (full-precision logits, max abs diff, argmax agreement) and asserts
max abs diff <= 2e-3. The reference half was smoke-tested locally on an M1 fold checkpoint (CUDA, strict state load).
