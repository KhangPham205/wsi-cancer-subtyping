---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
fixed_at: 2026-10-19T00:00:00Z
review_path: .planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-REVIEW.md
iteration: 1
findings_in_scope: 4
fixed: 4
skipped: 0
status: all_fixed
---

# Phase 9: Code Review Fix Report

**Fixed at:** 2026-10-19
**Source review:** .planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-REVIEW.md
**Iteration:** 1

**Summary:**
- Findings in scope: 4 (0 critical, 4 warning; fix_scope critical_warning, so IN-01..IN-07 were not attempted)
- Fixed: 4
- Skipped: 0

## Fixed Issues

### WR-01: A single undefined confirmatory p-value shrinks the Holm family

**Files modified:** `experiments/stats_compare.py`, `experiments/tests/test_ablation.py`
**Commit:** 5033112
**Status:** fixed: requires human verification (statistical logic)
**Applied fix:** New `stats_compare._holm_fixed_family`. For the adjustment only, an undefined p counts as 1.0 so the
family stays at the pre-registered size 3. The returned value for an undefined entry stays `None`, so the stored
`p_raw` / `p_holm` and the "undefined" wording are unchanged. It is used for both the exact family and the paper-style
Welch family. `wsi_ai.evaluation.stats.holm_adjust` itself is not changed (src/ai untouched).
**Regression test:** `test_holm_family_stays_three_when_one_p_is_undefined` (H1 0.02, H2 undefined, H3 0.04 gives
0.06 / 0.08, not 0.04 / 0.04; H1 stays "no detectable difference" through `comparison_wording`; a family with no
undefined entry is identical to plain Holm).
**Effect on the real run:** none. All three H1-H3 p-values were defined on `20261018-1435_ablation_6369376e`, and with
no undefined entry the new helper returns exactly the plain `holm_adjust` result, so the committed
`stats/comparisons.json` and its conclusions keep their meaning. `stats_compare` was not re-run against the real run.

### WR-02: `_reason_for_prereg` assigns the wrong D-45 reason code

**Files modified:** `experiments/cv_common.py`, `experiments/run_ablation.py`, `experiments/tests/test_sensitivity_prereg.py`
**Commit:** dd7ca5f
**Status:** fixed
**Applied fix:** New `cv_common.reasoned_error(code, reason, message)` builds a `CliError` whose payload carries an
explicit `reason`. The four Phase 9 sensitivity-split refusals in `check_preregistration` now use it:
`split_config_mismatch` (sensitivity split under role primary; role sensitivity on a non-sensitivity split),
`split_sha_mismatch` (another primary split), `protocol_sha_mismatch` (split not built under this protocol file).
`run_ablation._reason_for_prereg` reads `payload["reason"]` first and keeps the substring map only for legacy
payload-less errors. Exit numbers are unchanged. `run_cv` stderr for these four errors now also carries the extra
`reason` key.
**Regression tests:** `assert_reason` added to the four refusal tests in `test_sensitivity_prereg.py` (each message maps
through `_reason_for_prereg` to its own code), plus `test_reason_code_is_explicit_not_message_text` (a reworded message
keeps its reason; legacy fallback unchanged).

### WR-03: `register_model` ablation checks fail open on absent fields in a trained registration

**Files modified:** `experiments/register_model.py`, `experiments/tests/test_refit_register.py`
**Commit:** 93d32e5
**Status:** fixed
**Applied fix:** When `trained_real`, a missing `schema`, a missing `test_access_count` (and anything other than the
integer 0) and a checkpoint `training.ablation` without `ablation_run_id` (or with another one) are now problems.
Synthetic registrations keep the lenient defaults the hand-written fixtures rely on. The real registered cards carry all
three fields (checked read-only on `comparisons.json` and the five registered checkpoints); `register_model` was not
re-run against the real registry.
**Regression test:** `test_trained_registration_requires_the_ablation_bindings` (each of the three absences refused for
trained, accepted for synthetic; a wrong `test_access_count` and a wrong `ablation_run_id` refused; the complete fixture
passes as a control).

### WR-04: GPU session opened with no work, and a busy lease strands a run directory

**Files modified:** `experiments/run_ablation.py`, `experiments/tests/test_ablation.py`
**Commit:** ec54fa0
**Status:** fixed: requires human verification (control flow around the lease)
**Applied fix:** New `run_ablation._session_for(...)` context manager over `_open_session`.
- `_run_units` (cv and sensitivity): computes whether any unit still needs training (not imported, not
  `unit_complete`). If none, an idle `GpuSession(required=False)` is used, so there is no lease wait, no Ollama unload
  and no CUDA init; the manifest lease block reads `not_required`.
- `run_refit_stage`: `needed=bool(todo)` (no session when every variant is `resumed`).
- When the session cannot be opened, the run directory created by THIS invocation is removed with
  `refit_model._remove_created` (fresh cv/sensitivity run and `--estimate`); a resumed directory is always kept. A
  failure after the session opened keeps the directory as evidence, as before.
`run_ablation.py` still imports neither torch nor `run_cv` (the 09-18 source guard test passes).
**Regression tests:** `test_ablation_resume_without_work_opens_no_gpu_session` (no session on a complete resume, exactly
one `ablation_cv` session when one unit is missing), `test_ablation_estimate_busy_gpu_leaves_no_orphan_run_dir`, the
refit tracer extended (no session on the no-op refit resume, lease `not_required`).
`test_ablation_gpu_busy_exit_5_no_cpu_fallback` encoded the orphan directory (it unpacked the one leftover run dir and
resumed it); it was rewritten: a busy lease and a headroom failure on a fresh run now leave no run directory, and a
resumed directory with a missing unit is kept intact when its session cannot be opened.

## Verification

Run location: all fixes and tests ran in the isolated git worktree (`.claude/worktrees/rf-09-...`, branch fast-forwarded
into `planning/v1-clinicgraphrag` afterwards, worktree and temp branch removed), using the main checkout's venv. The
worktree has no `data/`, so nothing under `data/` or `experiments/runs/` could be touched.
- Per-fix: the affected test files after each fix (`test_ablation.py`, `test_sensitivity_prereg.py`,
  `test_cv_common_units.py`, `test_refit_register.py`, plus `src/ai/tests/test_cv_runner.py` after WR-02).
- Full experiments suite (once, in the worktree): 598 passed, 3 skipped, 3 failed (baseline 599; +5 new tests).
  The 3 failures are worktree-environment artefacts in files this review did not touch:
  `test_run_cv.py::test_git_tracked_and_clean_uses_fixed_argv` (the worktree sits under the git-ignored `.claude/`) and
  two `test_benchmark_multi.py` tests (committed benchmarks dir). Re-run in the main checkout after the fast-forward:
  `test_run_cv.py::test_git_tracked_and_clean_uses_fixed_argv` plus the whole `test_benchmark_multi.py`, 37 passed.
- `src/ai` and `src/backend` suites were not re-run: no file under `src/` changed.
- `git status` after the run shows only the pre-existing `D .planning/milestone.lock` (not touched).

---

_Fixed: 2026-10-19_
_Fixer: Claude (gsd-code-fixer)_
_Iteration: 1_
