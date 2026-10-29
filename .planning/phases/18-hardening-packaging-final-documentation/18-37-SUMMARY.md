---
phase: 18-hardening-packaging-final-documentation
plan: 37
subsystem: testing
tags: [gap-closure, doc-04, test-counts, fixed-point, count-markers, v1-report, adr-73, verification-gap-1]

requires:
  - phase: 18-35
    provides: the experiments split-pin tests that pass through the recomputed proof (ADR-73); N35 = 8; experiments collected 1129
  - phase: 18-36
    provides: the live test_mode guard in run_demo.sh; N36 = 26; backend collected 940
provides:
  - "docs/test-counts.json with measured experiments and backend entries (0 failed, 0 errors for every gating suite)"
  - "count markers, honest-state prose and the Vietnamese report at the measured state"
  - "DOC-04 written at I,S from the evidence"
affects: [18-38, DOC-04]

actuals:
  tokens: 9700
  tasks: 3
  commits: 1

tech-stack:
  added: []
  patterns:
    - "Seeded predictions live in the working tree only between Task 1 and the driver run; the single content commit holds measured values"

key-files:
  created: []
  modified:
    - docs/test-counts.json
    - AGENTS.md
    - docs/DEV_GUIDE.md
    - docs/TODO.md
    - README.md
    - docs/v1-report.md

key-decisions:
  - "DOC-04 is written at I,S: the measured record shows every gating suite at 0 failed and 0 errors; the ruff entries stay non-gating; the final --check is 18-38"

requirements-completed: []

metrics:
  duration: about 1h 45m (experiments run 82 min, backend run 6 min)
  completed: 2026-10-29

status: complete
---

# Phase 18 Plan 37: re-measure experiments and backend, honest-state prose, DOC-04 at I,S Summary

The experiments and backend suites were re-measured with the 18-30 fixed-point driver (experiments 1129 collected, 1127 passed, 0 failed, 2 skipped, 0 errors; backend 940 collected, 927 passed, 0 failed, 13 skipped, 0 errors), both equal to the predictions, and every document that stated the two failures or "DOC-04 partly met" now states the measured state with DOC-04 at I,S.

## Commits

| Task | Commit | Files |
| ---- | ------ | ----- |
| 1 (tracer, seeded, not committed), 2 and 3 (single content commit) | f35b064 | `docs/test-counts.json`, `AGENTS.md`, `docs/DEV_GUIDE.md`, `docs/TODO.md`, `README.md`, `docs/v1-report.md` |

The tracer stop was waived by the user; the tracer's verify ran on the seeded values (quote tests 2 passed, checker `"issues": []`) and nothing was committed in Task 1.

## Driver output (18-30-recollect.py, run one suite at a time, detached with setsid nohup)

| Suite | Driver line | Run duration | Log's last lines |
| ----- | ----------- | ------------ | ---------------- |
| experiments | `experiments collected 1129 passed 1127 failed 0 skipped 2 errors 0` | 4929 s wall (record `duration_s` 4916.284, about 82 min) | `running experiments` / the driver line |
| backend | `backend collected 940 passed 927 failed 0 skipped 13 errors 0` | 362 s wall (record `duration_s` 349.863) | `running backend` / the driver line |

- Measured counts equal the predictions in both suites (1129/1127/0/2/0 and 940/927/0/13/0); the skip reasons are unchanged (experiments: the opt-in held-out rehearsal and the absent raw-data slide; backend: the same four reasons as before).
- No re-run was needed: `test_heatmap_overhead` did not fail in the experiments run, and the backend count matched its seed.
- The record's `commit` is `fc2e18002d303bb1e7d97448ee956e96d88324f0` (the HEAD noted before the run, the parent of f35b064) and `dirty` is `true` (the documentation edits were uncommitted); `generated_at` is 2026-10-29T16:49:53Z. The report's section 15 sentence says exactly that.
- After the backend run no `stub_api`, `sleep 300` or `run_demo` process survives, and ports 8000, 8001, 4173 and 4174 are free (checked with /dev/tcp probes).

## What changed

- **`docs/test-counts.json`:** experiments and backend entries replaced in place by the driver (SUITES order kept, ids unique); the other seven entries untouched; `commit`, `dirty` and `generated_at` re-stamped.
- **Count markers** (`AGENTS.md`, `docs/DEV_GUIDE.md`, `docs/TODO.md`): backend 927, experiments 1127; `grep -c "<!-- count:" AGENTS.md` is 5.
- **`AGENTS.md`:** the experiments dev-command comment no longer says "two tests FAIL on this host" (127 passed, 0 failed, about 82 min); the failing-tests paragraph is replaced by a note on the two split-pin tests accepting re-derived split files only through `cv_common.rederived_original_split_sha` (ADR-73), with the absent-record behaviour and the 18-38 pointer; the run-sensitive tests sentence is kept.
- **`docs/DEV_GUIDE.md` section 11:** the experiments comment and the "Recorded state" paragraph (three runs: 18-30, 18-02, 18-37; every gating suite 0 failed; ruff non-gating; the final `--check` is 18-38).
- **`docs/TODO.md`:** the Documentation row (DOC-04 I,S with its basis), the Suites heading and paragraph, the data-tree caveat (the two pins resolve through the proof), the DOC-04 caveat item now `[x]` with the resolution, and a new known-limitation item naming the three switches that leave no mark in `assistant-status/1` (from 18-36-SUMMARY).
- **`README.md`:** the status row and the paragraph state DOC-04 at I,S with the basis; the row's status column stays IMPLEMENTED (DOC-01 to DOC-03 are at I, nothing rounded up).
- **`docs/v1-report.md` (Vietnamese):** section 15 provenance sentence (which entries come from 18-30, 18-02, 18-37; the record's commit and dirty fields), the table cells (backend 927 [S176]; experiments 1127 [S179], 0 [S180] unbolded), the paragraph replacing the failures (the two pin tests pass through the recomputed proof of c5cb694; ADR-73; DOC-04 reaches I,S; final `--check` is 18-38), section 17.3 final-levels bullet, Appendix A S176, S179, S180 values, the Appendix B intro list of open requirements (DOC-04 no longer listed as partial), Appendix B DOC-04 row (level I,S, reason citing 18-35, 18-37, 18-38 and the non-gating ruff gate), Appendix C.1 (ADR-1 to ADR-73 and the ADR-73 row with its English title verbatim).

## DOC-04 level and basis

**I,S.** Basis: the measured record shows every gating suite at 0 failed and 0 errors (wsi_ai, backend, experiments, vitest, tsc, vite_build, playwright); the two ruff entries stay non-gating per the 2026-10-28 de-scope. The final `--check` on the final commit is plan 18-38, and the documents say so. Nothing is rounded up.

## Verification (committed tree, after the driver runs)

| Check | Result |
| ----- | ------ |
| Record: ids unique, in SUITES order, every gating suite 0 failed and 0 errors | ok (see deviation 1 for the check form) |
| `tests/test_docs_consistency.py` (backend) | 21 passed, 0 skipped |
| `experiments/tests/test_benchmark_json_hygiene.py` | 10 passed |
| `check_report_sources.py check docs/v1-report.md --requirements .planning/REQUIREMENTS.md --verify-origins` | `"ok": true`, `"issues": []` |
| `python -m wsi_ai.release check --release experiments/configs/release_v1.yaml` | `"ok": true`, `"issues": []`, frozen tree `8cfad94afd9c875569a164a24564191e426cb0cec4254aa513e72a823e87bfec` |
| `git show --stat HEAD` | exactly the six files of this plan; `git status --porcelain` empty afterwards |

## Deviations from Plan

**1. [Rule 1 - Bug in the plan's verify command] Suite-order assertion.**
- **Found during:** Task 3 verify chain.
- **Issue:** the plan's first command asserts `ids == [s.id for s in SUITES]`, but `collect_test_counts.SUITES` also holds three optional suites (`wsi_ai_ollama`, `backend_ollama`, `eval_env`) that are not in the default record, so the assertion fails on a correct record (AssertionError).
- **Fix:** checked the intended property instead: the record's ids appear in SUITES order, are unique, and every gating suite has 0 failed and 0 errors (passed). The record itself needed no change.
- **Files modified:** none.
- **Commit:** none.

No other deviation. The driver file still existed and was used unchanged. No `.env*` file was opened; no app was started; no Ollama generation (the release check's fingerprint probe only); no install or download; `data/` and `data/eval_locks/` were not touched; STATE.md, ROADMAP.md and REQUIREMENTS.md were not edited.

## Requirements

`requirements-completed: []`. DOC-04 is left out on purpose: the final `collect_test_counts.py --check` on the final commit is plan 18-38, and the plan does not mark DOC-04 complete here.

## Known Stubs

None.

## Threat Flags

None. The plan edits documentation and a record; the record passed the hygiene test and the report passed the checker's forbidden-content scan.

## Self-Check: PASSED

- Commit f35b064 exists and lists the six files.
- `docs/test-counts.json` holds the driver's measured entries (experiments 1129/1127/0/2/0, backend 940/927/0/13/0), equal to the driver lines.
- The markers equal `suites[id].passed`; the docs tests (21 passed) and the report checker confirm it.
