---
phase: 18-hardening-packaging-final-documentation
plan: 02
subsystem: closure
tags: [closure, doc-02, doc-03, doc-04, exit-checklist, u-2, u-5, u-9, d-35, d-47, closure-18-02, descope-2026-10-28]
status: complete   # U-5 keep; U-9 sign-off and the demo rehearsal deferred by the user to after the phase ("later", 2026-10-29)

requires:
  - phase: 18-32
    provides: report sections 12 and 15, final DOC levels
  - phase: 18-28
    provides: DEV_GUIDE and the docs tests
  - phase: 18-30
    provides: docs/test-counts.json and the count markers
  - phase: 18-01
    provides: DOC-01 at I
provides:
  - "DOC-02 exit checklist verified on the final commit (docs tests 21 passed, none skipped)"
  - "DOC-03 exit checklist verified on the final commit (report checker with --verify-origins exit 0, demo_smoke_v1.json all ok); U-9 sign-off requested"
  - "DOC-04 exit checklist verified on the final commit as far as it can be: --check passes (9 of 9 suites equal the record) but the record is NOT all green (2 experiments failures on this host, user decision 2026-10-29), so DOC-04 stays I, partly met"
affects: [DOC-02, DOC-03, DOC-04]

actuals:
  tokens: 2400    # chars/4 over the realized diff dda1cc4..4f6c767 (9566 chars), before this SUMMARY
  tasks: 3        # Task 1 (user, dda1cc4), Task 2 (agent), Task 3 (U-5: keep)
  commits: 1      # 4f6c767; the user's dda1cc4 is not counted

key-files:
  created: []
  modified:
    - docs/test-counts.json
    - docs/v1-report.md
    - AGENTS.md
    - docs/DEV_GUIDE.md
    - docs/TODO.md

key-decisions:
  - "DOC-04 stays I, partly met: --check exits 0 because it compares collected and passed counts only, but the record still holds 2 experiments failures (user decision 2026-10-29, 'Record the failure honestly')"
  - "Final levels: DOC-02 I, DOC-03 I (U-9 sign-off pending), DOC-04 I (partly met); nothing rounded up"

requirements-completed: [DOC-02]   # DOC-03 is left to the U-9 outcome (the orchestrator adds it); DOC-04 is partly met and is NOT listed

completed: 2026-10-29
---

# Phase 18 Plan 02: Closure for DOC-02, DOC-03 and DOC-04 Summary

**DOC-02 is green on the final commit (21 docs tests, none skipped), DOC-03 is green except the pending U-9 human sign-off (report checker with `--verify-origins` exit 0, demo record 20 of 20 ok), and DOC-04 is only partly met: `collect_test_counts.py --check docs/test-counts.json` passed with 9 of 9 suites equal to the record, after one stale `wsi_ai` count (5514, now 5515) was refreshed, but the record still contains the two experiments failures of this host.**

## Task 1 (U-2): done by the user

The user updated `.env.example` and `src/backend/.env.example` from DEV_GUIDE section 10 and committed them as `dda1cc4` ("chore(env): sync .env.example and src/backend/.env.example with DEV_GUIDE section 10"). No agent read or edited any `.env*` file (D-35). `git status --porcelain` was empty before Task 2 and again after it.

## Task 2: final-commit checks

All commands ran from the main checkout with `REPO="$(git rev-parse --show-toplevel)"`, `PY="$REPO/src/backend/.venv/bin/python"` and `TMPDIR=/home/khangpt4/.cache/gsd-pytest-tmp`. No app, no Ollama generation, no live suite, nothing installed or downloaded. The final commit under test is `4f6c767` (the count refresh below); the tree was clean when `--check` started.

### DOC-02 exit items

| Item | Command or evidence | Result |
|------|--------------------|--------|
| All docs tests pass, none skipped | `cd "$REPO/src/backend" && TMPDIR=... .venv/bin/python -m pytest -q -rs tests/test_docs_consistency.py` | 21 passed, 0 skipped, 0 failed. The plan says fourteen; the suite grew in 18-26, 18-28 and 18-30. Re-run after the refresh commit below. |
| ARCHITECTURE v1.0, ten sections | `grep -c "^## " docs/ARCHITECTURE.md`; title line 1 | 10 sections; the title reads `Architecture — v1.0 "ClinicGraphRAG-WSI"` |
| DEV_GUIDE 15 sections incl. manual clean setup (section 14) | `grep -n "^## " docs/DEV_GUIDE.md` | 15 sections; section 14 `Clean setup (manual)`, section 15 `Troubleshooting` |
| DECISIONS: ADR audit, R-01..R-52 table, "Not yet decided" resolved, ADR-A and ADR-B | `grep` of `docs/DECISIONS.md`; the docs tests | `R-xx to ADR traceability (R-01..R-52)` table present; the Deployment-target ADR says it resolves the former "Not yet decided" list; the docs tests that cover ADR gaps pass |
| PLAN (pointer), TODO (v1.0 status), AGENTS (rules, map, counts), README (status, legend, acknowledgements, licences), experiments/README (pointer) | the docs tests (links, paths, routes, settings, error codes, quoted counts) | pass (same 21) |

Every DOC-02 item is green, so `requirements-completed` lists DOC-02.

### DOC-03 exit items

| Item | Command or evidence | Result |
|------|--------------------|--------|
| Report checker with origin verification | `"$PY" experiments/check_report_sources.py check docs/v1-report.md --requirements .planning/REQUIREMENTS.md --verify-origins` | exit 0; `{"ok": true, "checks": ["sources","requirements","forbidden","acknowledgement","verify_origins"], "issues": []}`. This covers every `[Sxx]` resolving to a tracked artefact or verified snapshot origin with a matching honesty level, all 96 v1 REQ-IDs listed once, the TCGA acknowledgement and GDC citation verbatim, and nothing forbidden |
| D-40 headings, D-41 table, P1-P11, section 14 limitations, section 16 demo script | `grep -n "^## " docs/v1-report.md`; the checker | 17 numbered sections plus Appendices A-C and the acknowledgement block; section 13 is `Khác biệt so với bài báo (P1-P11)` and P1..P11 all appear; section 14 `Giới hạn`; section 16 `Kịch bản demo` |
| Paper-vs-ours table: no synthetic value, every metric cell has n, a CI and a model-selection or held-out label | the checker plus 18-32's review of section 3 | no issue reported; no new check beyond the checker was run by this plan |
| `demo_smoke_v1.json` passes | `"$PY" -c "import json; d=json.load(open('experiments/benchmarks/demo_smoke_v1.json')); assert all(c['status'] in ('ok','skipped_by_policy') for c in d['checks'])"` | exit 0; 20 checks, all `ok` |
| U-9 review requested | text below | **U-9: later** (user, 2026-10-29); open user action, DOC-03 stays at I |

### DOC-04 exit items

| Item | Command or evidence | Result |
|------|--------------------|--------|
| `--check` passes on the final commit | `setsid nohup "$PY" "$REPO/src/backend/scripts/collect_test_counts.py" --check docs/test-counts.json` on `4f6c767`, clean tree, detached, started 2026-10-29 16:30 local (09:30Z), finished 18:07 local (about 97 min) | stdout `{"checked": 9, "drifted": []}`; that line is printed only on the success path, so the exit code was 0. Every suite's collected and passed count equals the record (see the table below). |
| Zero failures across wsi_ai, backend, experiments, vitest, Playwright, tsc, vite build | the record `docs/test-counts.json` | **NOT met**: `experiments` records 2 failures (see the finding below). wsi_ai, backend, vitest, Playwright, tsc and vite build record 0 failures |
| ruff_gate recorded non-gating with its findings count | the record (18-30 deviation of 2026-10-28) | as recorded: `ruff_gate` and `ruff_backend_ruleset` are non-gating, each `failed: 1` |
| Quoted counts equal the record | `test_quoted_test_counts_match_record` (inside the 21 docs tests) | pass, after the refresh below |
| The three 18-12 edges (unique suite ids with exact comparison, empty output is an error, fixed suite order) | `src/backend/tests/test_collect_test_counts.py` (18-12, 18-30) | not re-run by this plan; the full backend suite inside `--check` passed with the recorded 901 |

Per-suite result of `--check` (record equals the fresh run, `drifted: []`; `--check` prints no per-suite numbers, so the figures below are the record's, which the check proved equal):

| Suite | Collected | Passed | Failed | Skipped | Gating |
|-------|-----------|--------|--------|---------|--------|
| wsi_ai | 5529 | 5515 | 0 | 14 | yes |
| backend | 914 | 901 | 0 | 13 | yes |
| experiments | 1121 | 1117 | 2 | 2 | yes |
| vitest | 602 | 602 | 0 | 0 | yes |
| tsc | 1 | 1 | 0 | 0 | yes |
| vite_build | 1 | 1 | 0 | 0 | yes |
| playwright | 33 | 33 | 0 | 0 | yes |
| ruff_gate | 1 | 0 | 1 | 0 | no |
| ruff_backend_ruleset | 1 | 0 | 1 | 0 | no |

**Finding (not hidden):** `--check` exits 0 here although the record holds two failing tests, because it compares only `collected` and `passed` per suite. Collected equal to the record and passed equal to the record means the same 2 experiments tests failed again: `test_ablation.py::test_real_ablation_config_is_pinned_and_materialises` and `test_evaluate_test.py::test_real_heldout_plan_is_pinned` (inferred from 1121 = 1117 + 2 + 2, not observed directly, because `--check` does not print per-test results). The cause is the one recorded by 18-30 and 18-32: the split files were re-derived after the `data/` restore. Per the user decision of 2026-10-29 ("Record the failure honestly") the tests were not changed, skipped, xfailed or deselected and experiments stays gating. **DOC-04 is therefore not claimed complete.** A green `--check` is not the same as a green DOC-04 exit item.

## Task Commits

1. **Task 1 (user, U-2):** `dda1cc4` chore(env): sync .env.example and src/backend/.env.example with DEV_GUIDE section 10
2. **Task 2 (Rule 1 deviation, count refresh):** `4f6c767` docs(18-02): refresh the wsi_ai count record to 5515 after the 18-32 test

**Plan metadata:** the commit of this SUMMARY. STATE.md, ROADMAP.md and REQUIREMENTS.md are the orchestrator's and were not touched.

## Deviations from Plan

**1. [Rule 1 - Bug] The DOC-04 record was stale for `wsi_ai`**
- **Found during:** Task 2, before the final count check.
- **Issue:** the record (taken at 0f8f885) had `wsi_ai` 5528 collected / 5514 passed. 18-32's commit `11cf818` added one `src/ai` test (`test_report_sources.py::test_per_entry_honesty_level_of_a_record_without_a_top_level_label`), so a fresh run would give 5529 / 5515 and `--check` would fail with `count_drift`. The plan says the agent changes no repository file, but a stale record would fail DOC-04 itself.
- **Check of other suites:** `git diff --stat 0f8f885..HEAD -- '*test*' src experiments` shows only `src/ai/tests/test_report_sources.py` and `src/ai/wsi_ai/evaluation/report_sources.py` (and `src/backend/.env.example`, not a test). No backend, experiments or frontend test changed, so only `wsi_ai` was re-measured.
- **Fix:** re-ran `wsi_ai` alone with the scratch driver `18-30-recollect.py` (the script's own `run_suites`, merged into the record): 5529 collected, 5515 passed, 0 failed, 14 skipped, 0 errors, 416 s. Updated the three count markers `<!-- count:wsi_ai -->` (AGENTS.md, docs/DEV_GUIDE.md, docs/TODO.md) from 5514 to 5515, and the report's section 15 row and Appendix A row S173 (5514 to 5515); the checker would otherwise fail on S173. The record's `commit` and `dirty` fields became `dda1cc4` and `false` because the driver stamps the current state, although only `wsi_ai` was measured there; the other eight entries come from the 0f8f885 run. Report section 15 now says exactly that instead of "commit 0f8f885, dirty true" (a stale claim). The checker (exit 0) and the 21 docs tests passed again after the edit.
- **Files modified:** `docs/test-counts.json`, `docs/v1-report.md`, `AGENTS.md`, `docs/DEV_GUIDE.md`, `docs/TODO.md`. **Commit:** `4f6c767`.

Otherwise the plan ran as written. The tracer stop was waived by the user.

## Achieved levels (nothing rounded up)

| Requirement | Level | Basis |
|-------------|-------|-------|
| DOC-02 | I (met) | every DOC-02 item above is green; 21 docs tests pass |
| DOC-03 | I (met); the final sign-off waits for U-9 | checker exit 0, demo record all ok; the I level does not need U-9, the sign-off does (U-9) |
| DOC-04 | I, **partly met** (I,S not reached) | `--check` equal to the record, but 2 recorded experiments failures, 2 non-gating ruff entries, and only `wsi_ai` was re-measured at the refresh commit |

## Edge-probe assumptions (flagged, status unresolved)

DOC-02 and DOC-03 were unclassified by the edge probe. Their boundary behaviour is covered only by the docs tests (missing or extra routes, settings, error codes, ADR gaps, links, paths) and the report checker (unused or undefined S-IDs, unresolved pointers, missing REQ-IDs). No further boundary case was checked in this plan. A reviewer should check manually that none was missed. The same applies to the DOC-04 edges (suite ids, empty output, suite order): this plan relied on the 18-12 and 18-30 tests and did not re-prove them.

## Open user actions

- **U-6 / UI-05: BLOCKED.** No native Vietnamese medical review sign-off. Report 14.2 and 17.1, Appendix B and README say so; DOC-02..04 do not depend on it.
- **U-9: later (user, 2026-10-29).** Requested at the end of the phase; the user will review after the phase. DOC-03 stays at I until the sign-off is recorded. Review request below.
- **U-5: keep (user, 2026-10-29).** The main venv is kept; the doctor `python.venv_config` warning remains; no re-check is needed because every recorded count came from this venv. Original question: Keep (default) or recreate the main venv with `bash scripts/bootstrap.sh --recreate --with-frontend`. Task 3 belongs to the orchestrator and was not run. After a recreate, the plan requires `doctor.py --scope install`, `"$PY" -c "import bs4, lxml.etree, pypdf"` and `collect_test_counts.py --check docs/test-counts.json` in the new venv, with all three recorded here.
- **End-of-phase demo rehearsal** (report section 16, `run_demo.sh`), from 18-32: asked at the end of the phase; the user answered "later" (2026-10-29) and will rehearse before the presentation. Report section 17.3 says the outcome goes in a SUMMARY, not in the report. Paper question 1 (demo step 8) stays as decided on 2026-10-29: the R-STAGE-01 safety fallback is shown as the guardrail working as designed.
- **DOC-04 follow-up (decision for the user):** the two experiments pins (`test_real_ablation_config_is_pinned_and_materialises`, `test_evaluate_test.py::test_real_heldout_plan_is_pinned`) still compare to the original split-file sha. Either re-pin them to the re-derived files under a recorded ADR, or restore the original split files. Until then DOC-04 cannot reach all-green.

## U-9 review request (text for the user)

> Please read `docs/v1-report.md` (Vietnamese). I need your check on content accuracy and on any format your supervisor requires. Look especially at: the paper-vs-ours table (section 3) and the honesty level on every number; the deviations P1-P11 (section 13); the limitations (section 14); the test section (section 15), which states that two experiments tests fail on this host because the split files were re-derived after the data restore; the demo script (section 16); and the blockers and v2 list (section 17), including UI-05 BLOCKED (no native Vietnamese medical review). Reply "approved", "changes: ..." (I apply them as docs-only edits and re-run the report checker and the docs tests), or "later". DOC-03 stays at level I until you sign off.

**U-9: later (user, 2026-10-29)**

## Authentication gates

None.

## Known Stubs

None.

## Threat Flags

None. No new endpoint, auth path or file access; only documentation and a count record changed.

## Self-Check: PASSED

- Files exist: `docs/test-counts.json`, `docs/v1-report.md`, `AGENTS.md`, `docs/DEV_GUIDE.md`, `docs/TODO.md`.
- Commits exist: `dda1cc4`, `4f6c767`.
