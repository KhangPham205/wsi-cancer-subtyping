---
phase: 18-hardening-packaging-final-documentation
plan: 38
subsystem: testing
tags: [gap-closure, doc-04, final-check, collect-test-counts, d-47, d-03, verification-gap-1]

requires:
  - phase: 18-37
    provides: docs/test-counts.json with the nine measured suites (every gating suite 0 failed, 0 errors) and the 18-37 documents
provides:
  - "the final-commit reproduction of the committed record: collect_test_counts.py --check printed {\"checked\": 9, \"drifted\": []} on a clean tree"
  - "the same-commit D-03 and D-47 gate results and DOC-04's level from that evidence"
affects: [DOC-04]

actuals:
  tokens: 6000
  tasks: 2
  commits: 1

tech-stack:
  added: []
  patterns:
    - "Final --check run detached with setsid nohup, real PID by pgrep -n -f, bounded kill -0 wait loops, nothing else running"

key-files:
  created: []
  modified: []

key-decisions:
  - "DOC-04 is recorded at I,S: every exit item holds on the final clean commit; no repository file was edited"

requirements-completed: [DOC-04]

metrics:
  duration: about 95 min (the --check run; 16:52:23Z to 18:28:03Z)
  completed: 2026-10-29

status: complete
---

# Phase 18 Plan 38: final --check on the clean final commit, DOC-04 at I,S Summary

The committed record `docs/test-counts.json` reproduces on the final commit: one detached `collect_test_counts.py --check docs/test-counts.json` re-ran all nine suites alone and printed `{"checked": 9, "drifted": []}`; the release check, the report checker with `--verify-origins` and the 21 docs tests also pass on the same commit, so DOC-04 is recorded at I,S. No repository file was edited.

## Run record

| Item | Value |
| ---- | ----- |
| Commit under test | `5e786eae5fd3c844aaf91900055199e63c35135c` (5e786ea), tree clean before and after (`git status --porcelain` empty) |
| Start | 2026-10-29T16:52:23Z |
| End | about 2026-10-29T18:28:00Z (final stdout and stderr line written 18:27 UTC; the process had exited when the wait loop returned at 18:27:59Z) |
| Duration | about 95 min (18-02 precedent about 97 min) |
| Command | `env TMPDIR=/home/khangpt4/.cache/gsd-pytest-tmp "$PY" "$REPO/src/backend/scripts/collect_test_counts.py" --check docs/test-counts.json`, started with `setsid nohup`, stdin `/dev/null`, PID 2390799 |
| stdout | `{"checked": 9, "drifted": []}` |
| Exit code | 0 by construction: the process had exited, stderr holds no `count_drift` or other error line, and the success line is printed only immediately before `return EXIT_OK` (`collect_test_counts.py` line 904 to 905). The detached run did not record `$?` directly. |
| stderr | `running wsi_ai`, `running backend`, `running experiments`, `running vitest`, `running tsc`, `running vite_build`, `running playwright`, `running ruff_gate`, `running ruff_backend_ruleset` (all nine ids, in order, nothing else) |

Before the run: ports 8000, 8001, 4173 and 4174 were free and no pytest, suite, stub or app process was alive. After the run: ports free again, no `stub_api` or `sleep 300` process survives.

## DOC-04 exit items

| Item | Command | Result |
| ---- | ------- | ------ |
| Record green | `python -c` assertion over `docs/test-counts.json`: every gating suite has `failed == 0` and `errors == 0` | passes; wsi_ai, backend, experiments, vitest, tsc, vite_build, playwright all 0 failed, 0 errors; the two ruff entries are non-gating (1 each) |
| `--check` equal | `collect_test_counts.py --check docs/test-counts.json` | `{"checked": 9, "drifted": []}`, collected and passed equal for all nine suites |
| Quotes equal | `tests/test_docs_consistency.py` (the count-marker and quote tests) | 21 passed, 0 skipped (`-rs` printed no skip) |
| Release check | `python -m wsi_ai.release check --release experiments/configs/release_v1.yaml` | exit 0, `"ok": true`, `"issues": []`, `frozen_tree_sha256` `8cfad94afd9c875569a164a24564191e426cb0cec4254aa513e72a823e87bfec` (D-03) |
| Report checker | `experiments/check_report_sources.py check docs/v1-report.md --requirements .planning/REQUIREMENTS.md --verify-origins` | exit 0, `"issues": []`, checks sources, requirements, forbidden, acknowledgement, verify_origins |
| Docs tests | `pytest -q -rs tests/test_docs_consistency.py` in `src/backend` | 21 passed, 0 skipped |

## Achieved level

**DOC-04: I,S.** Every row above holds. The aim "all suites green, counts recorded" is met; the ruff gate stays non-gating per the 2026-10-28 de-scope. DOC-01 (I) and DOC-03 (I, awaiting U-9) are not changed by this plan.

## What --check does not prove

`--check` compares `collected` and `passed` per suite id only. It does not compare `failed`, `errors` or `skipped`. The zero-failure claim therefore rests on the committed record (every gating suite 0 failed and 0 errors, measured for experiments and backend in 18-37 and for the others in 18-02 and 18-37) together with the `--check` equality of collected and passed. With collected and passed both equal, a test that passed in the record cannot now fail, but a skip turning into a failure inside one suite leaves both numbers unchanged and is not excluded by `--check` alone. The run also does not prove a clean-venv install (DOC-01 R not reached), real-slide behaviour (S, not R) or the `-m ollama` live suites (not run).

## 18-37 documents versus the evidence

They match. `docs/TODO.md` (v1.0 status and the 18-35 resolved note), `docs/v1-report.md` (section 15 and Appendix B DOC-04 row) and `README.md` state DOC-04 at I,S and name the final `--check` as 18-38; the counts they quote (wsi_ai 5529/5515, backend 940/927, experiments 1129/1127, vitest 602, tsc 1, vite_build 1, playwright 33) equal the `--check` result, and the docs tests that pin the quotes pass. No document needs a change.

## Deviations from Plan

None. The plan executed as written: no drift, no failing gate, no experiments re-run of the heatmap pacing test needed, no tracked file changed. The only note is that the detached run's numeric exit code was not captured; its exit 0 is inferred from the success line and the empty error stream as described above.

## Known Stubs

None (no file was created or modified).

## Threat Flags

None.

## Self-Check: PASSED

- `git status --porcelain` empty before this SUMMARY was written (no tracked file changed by the run or the gates).
- `/home/khangpt4/.cache/gsd-pytest-tmp/18-38/check.out` and `check.err` hold the stdout and stderr quoted above.
- No `stub_api` or `sleep 300` process, ports 8000, 8001, 4173, 4174 free.
