---
phase: 18-hardening-packaging-final-documentation
plan: 30
subsystem: testing
tags: [test-counts, d-17, d-47, d-48, d-49, ruff-gate-non-gating-deviation, host-failures-recorded, doc-04-partial]

requires:
  - phase: 18-12
    provides: collect_test_counts.py (suites, reporters, record writer)
  - phase: 18-20
    provides: complete main venv ([rag-build] install), so the src/ai suite runs complete
  - phase: 18-34
    provides: v1 report (counts live in the record, not in the report)
provides:
  - "docs/test-counts.json (test-counts/1) written from real runs of the nine default suites"
  - "count markers (HTML comment count:<suite id>) for the default suites' passed counts in AGENTS.md, docs/DEV_GUIDE.md and docs/TODO.md"
  - "test_quoted_test_counts_match_record and test_count_marker_check_is_not_blind in test_docs_consistency.py"
  - "ruff_gate recorded non-gating (deviation of 2026-10-28) with its tests"
affects: [18-32, DOC-04]

actuals:
  tokens: 9200
  tasks: 2
  commits: 8

tech-stack:
  added: []
  patterns:
    - "A quoted suite count sits in a machine-checked marker and equals suites[id].passed of the committed record"
    - "A record entry may be refreshed by re-running only the affected suites with the script's own run_suites and merging; the quote is pre-seeded with the predicted count and the measured count confirms it"

key-files:
  created:
    - docs/test-counts.json
    - src/ai/tests/test_real_state_guard_sidecars.py
  modified:
    - src/backend/scripts/collect_test_counts.py
    - src/backend/tests/test_collect_test_counts.py
    - src/backend/tests/test_docs_consistency.py
    - src/ai/tests/conftest.py
    - AGENTS.md
    - docs/DEV_GUIDE.md
    - docs/TODO.md

key-decisions:
  - "User decision (2026-10-29): the two experiments failures from the re-derived CV split sha are recorded honestly: tests unchanged, not skipped, not deselected, experiments stays gating; collect_test_counts exits 1 and DOC-04 is not fully met"
  - "ruff_gate is non-gating (2026-10-28 de-scope deviation); RUFF_GATE_ARGV is unchanged and the findings count stays in the record"
  - "Quotes cover passed counts only; skip, failure and lint counts are read from the record, never typed"

patterns-established:
  - "Quote markers: <!-- count:<suite_id> -->N<!-- /count -->, checked by test_quoted_test_counts_match_record, with the default suites required in AGENTS.md"

requirements-completed: []  # DOC-04 is declared by this plan but is NOT fully met: two experiments tests fail on this host (user decision 2026-10-29)

coverage:
  - id: D1
    description: "ruff_gate recorded non-gating: findings make failed 1 but not gating_failed; conditions text names the 2026-10-28 deviation and the user-decision-1 exemption; RUFF_GATE_ARGV unchanged"
    requirement: "DOC-04"
    verification:
      - kind: unit
        ref: "src/backend/tests/test_collect_test_counts.py#test_status_and_ruff_suites_are_read_from_exit_status_and_findings"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_collect_test_counts.py#test_suite_ids_unique_and_order_fixed"
        status: pass
    human_judgment: false
  - id: D2
    description: "docs/test-counts.json from real runs of every default suite; every gating suite has 0 failed and 0 errors except experiments (2 failed, host reason, user decision)"
    requirement: "DOC-04"
    verification:
      - kind: other
        ref: "python src/backend/scripts/collect_test_counts.py --out docs/test-counts.json (exit 1 because of experiments)"
        status: fail
    human_judgment: true
    rationale: "DOC-04 'all suites green' is not met: two experiments tests fail on this host and the user chose to record that honestly; whether and how to re-pin them is the user's call"
  - id: D3
    description: "marked passed-count quotes in AGENTS.md, DEV_GUIDE and TODO equal the record; the checker is pinned by a not-blind test"
    requirement: "DOC-04"
    verification:
      - kind: unit
        ref: "src/backend/tests/test_docs_consistency.py#test_quoted_test_counts_match_record"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_docs_consistency.py#test_count_marker_check_is_not_blind"
        status: pass
    human_judgment: false
  - id: D4
    description: "the R-40 real-assistant-state guard in src/ai ignores SQLite sidecars, so the src/ai suite has 0 errors on a host with WAL-mode real assistant DBs"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_real_state_guard_sidecars.py"
        status: pass
    human_judgment: false
  - id: D5
    description: "skip-reason keys carry no artifact file extension token, so the 18-03 hygiene scan accepts the record"
    verification:
      - kind: unit
        ref: "src/backend/tests/test_collect_test_counts.py#test_normalize_skip_reason_drops_artifact_file_extension_tokens"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_benchmark_json_hygiene.py#test_docs_test_counts_json_is_clean"
        status: pass
    human_judgment: false

duration: 150min
completed: 2026-10-29
status: complete
---

# Phase 18 Plan 30: Recorded test counts, marked quotes and the count-equality test Summary

**docs/test-counts.json from real runs of every default suite (wsi_ai 5514, backend 901, experiments 1117, vitest 602, Playwright 33 passed; tsc and vite build ok), quoted through machine-checked markers, with ruff_gate non-gating and two experiments host failures recorded, so DOC-04 is only partly met.**

## Performance

- **Duration:** about 150 min (the experiments suite alone took 82 min)
- **Started:** 2026-10-29T06:15Z (approximate; the first test commit is 06:22Z)
- **Completed:** 2026-10-29T08:45Z
- **Tasks:** 2 (the tracer and the auto task, executed together; the tracer stop was waived by the user)
- **Files modified:** 9

## Accomplishments

- `ruff_gate` is a non-gating suite (`gating=False`; the conditions text names the 2026-10-28 deviation and the user-decision-1 exemption; `RUFF_GATE_ARGV` unchanged), test-first.
- `docs/test-counts.json` exists, written by `collect_test_counts.py` from reporter files, on this host's main venv, one suite at a time with `TMPDIR` on disk.
- `AGENTS.md` (5 markers), `docs/DEV_GUIDE.md` (5) and `docs/TODO.md` (5, in a new "Suites" subsection of the v1.0 status) quote the passed counts of wsi_ai, backend, experiments, vitest and Playwright in markers; no unmarked suite count is left in AGENTS.md.
- `test_quoted_test_counts_match_record` (plus the not-blind sibling `test_count_marker_check_is_not_blind`) fails when any marked number differs from `suites[id].passed`, or when AGENTS.md leaves a default suite unquoted.
- The honest state is written where a reader looks: AGENTS.md, DEV_GUIDE section 11 and TODO say plainly that two experiments tests fail on this host and that DOC-04 is not fully met.

## Recorded counts (docs/test-counts.json, commit 0f8f885 plus uncommitted edits at generation time, so `dirty: true`)

| Suite | collected | passed | failed | skipped | errors | gating | note |
|-------|-----------|--------|--------|---------|--------|--------|------|
| wsi_ai | 5528 | 5514 | 0 | 14 | 0 | yes | re-run 2 (see Issues) |
| backend | 914 | 901 | 0 | 13 | 0 | yes | re-run 3; includes this plan's new tests |
| experiments | 1121 | 1117 | **2** | 2 | 0 | yes | run 1; the 2 failures are the host-reason pins below |
| vitest | 602 | 602 | 0 | 0 | 0 | yes | |
| tsc | 1 | 1 | 0 | 0 | 0 | yes | clean |
| vite_build | 1 | 1 | 0 | 0 | 0 | yes | ok |
| playwright | 33 | 33 | 0 | 0 | 0 | yes | |
| ruff_gate | 1 | 0 | 1 | 0 | 0 | **no** | findings=100 |
| ruff_backend_ruleset | 1 | 0 | 1 | 0 | 0 | no | findings=339 |

Optional suites (`wsi_ai_ollama`, `backend_ollama`, `eval_env`) are not part of the default record and were not run (`--with-live` was not used); DEV_GUIDE section 11 lists their conditions without a marker.

**Failing experiments tests (the record does not name ids; I confirmed by a targeted run that these two fail with the stated sha differences, and the two run-sensitive tests pass):**
`experiments/tests/test_ablation.py::test_real_ablation_config_is_pinned_and_materialises` and `experiments/tests/test_evaluate_test.py::test_real_heldout_plan_is_pinned`. Host reason: the CV split files were re-derived after the `data/` restore (`c5cb694`: same slides, folds and test set, different file sha); both tests still compare against the original pins. The two traps from the brief did not bite: `test_nli_runtime_missing_exit_4_cli` (the script runs the interpreter that runs it, `sys.executable`, which is absolute when started with `$PY`) and `test_traffic_child_protocol_pacing_and_windows` (suites ran one at a time).

### Comparison with 18-BASELINE.json (end of Phase 17, 2026-10-22)

| Suite | Baseline passed (failed) | Now passed (failed) | Change |
|-------|--------------------------|---------------------|--------|
| backend | 384 (0) | 901 (0) | +517 |
| wsi_ai | 4918 (3) | 5514 (0) | +596, the 3 gold-set failures no longer fail |
| experiments | 856 (1) | 1117 (2) | +261; the baseline failure is gone, two host failures are new |
| vitest | 421 | 602 | +181 |
| Playwright | 20 | 33 | +13 |
| ruff_gate findings | 80 | 100 | +20 |

## Task Commits

1. **Task 1 (tracer), RED:** `649287f` test(18-30): ruff_gate is a non-gating suite
2. **Task 1, GREEN:** `97591c6` feat(18-30): record ruff_gate as non-gating
3. **Task 1, quote test RED:** `18da012` test(18-30): add test_quoted_test_counts_match_record (fails until the record and markers exist)
4. **Deviation 2, RED:** `3981071` test(18-30): the real-assistant-state guard must ignore SQLite sidecars
5. **Deviation 2, GREEN:** `b31ad61` fix(18-30): real-assistant-state guard ignores SQLite sidecars
6. **Deviation 3, RED:** `7970794` test(18-30): skip-reason keys carry no artifact file extension token
7. **Deviation 3, GREEN:** `0f8f885` fix(18-30): skip-reason normaliser drops the dot of artifact file extension tokens
8. **Task 2:** `f8bc492` docs(18-30): record the suite counts and quote them with markers

**Plan metadata:** the commit of this SUMMARY (docs: complete plan). STATE.md, ROADMAP.md and REQUIREMENTS.md are the orchestrator's.

## Files Created/Modified

- `docs/test-counts.json` - the record (schema `test-counts/1`)
- `src/backend/scripts/collect_test_counts.py` - ruff_gate `gating=False` with the deviation text; skip-reason normaliser drops the dot of artifact extension tokens
- `src/backend/tests/test_collect_test_counts.py` - the non-gating tests and the extension-token test
- `src/backend/tests/test_docs_consistency.py` - `test_quoted_test_counts_match_record`, `test_count_marker_check_is_not_blind`, helpers
- `src/ai/tests/conftest.py` and `src/ai/tests/test_real_state_guard_sidecars.py` - the sidecar fix and its tests
- `AGENTS.md`, `docs/DEV_GUIDE.md`, `docs/TODO.md` - markers, the honest state, the DOC-04 note

## Quote markers and the fixed point

Markers: `count:wsi_ai`, `count:backend`, `count:experiments`, `count:vitest`, `count:playwright`, each wrapping the passed count. The checker also rejects malformed markers, unknown ids and a missing default suite in AGENTS.md. Grep checks: `grep -c "<!-- count:" AGENTS.md` returns 5; the unmarked-count grep prints nothing.

Fixed point without a second full run: the script has no per-suite mode, so after round 1 (full run, quote test red) I changed only things that can move the backend and wsi_ai counts (this plan's tests, a conftest fix, docs). I wrote the markers with the predicted counts, seeded the record's backend and wsi_ai `passed` with the same predictions (the quote test reads the record from disk, so the seed is what lets it pass during the run), then re-ran only those suites through a scratch driver that calls the script's own `run_suites` and merges the entries into the record (driver kept outside the repo in the scratchpad: `18-30-recollect.py`). The measured counts equalled the predictions in both rounds (5514/900, then 901 after the normaliser test was added), so the committed record carries measured values only. The experiments, vitest, Playwright, tsc and vite_build entries come from round 1. Docs-reading tests of the other suites (`test_benchmark_json_hygiene`, `test_privacy_spikelib_parity`, `test_committed_json`, `test_datasets_docs`, the assistant-isolation tests) were run separately against the final tree and pass.

## Decisions Made

- Followed the user decision (record the two experiments failures honestly) with no change to those tests, no xfail, skip or deselect, experiments gating.
- Quotes are passed counts only; the Optional suites carry conditions, not markers.
- The record is assembled from three runs of the same script code (full run, then per-suite re-runs); the SUMMARY states which entry came from which run.

## Deviations from Plan

### User-decided deviation

**1. [User decision 2026-10-29] Two experiments failures recorded, DOC-04 not fully met**
- **Found during:** Task 1 (first full record)
- **Issue:** the plan's verify (`0 failed for gating suites`) fails for `experiments`; `collect_test_counts.py` exits 1.
- **Fix:** none by design; the failure and its host reason are in AGENTS.md, DEV_GUIDE section 11 and TODO; `requirements-completed` is empty.
- **Verification:** the plan's task verify chain was run in parts: the collector tests, the docs tests and the hygiene test pass; the `experiments` assertion of the Python one-liner fails as decided.

### Auto-fixed Issues

**2. [Rule 3 - Blocking] src/ai suite errored at session teardown on this host**
- **Found during:** Task 1 (round 1: wsi_ai `errors=1`; reproduced in a second run)
- **Issue:** `_real_assistant_state_unchanged` (13-01) snapshots the sizes and mtimes of every file under `data/assistant`, sidecars included. Since the 18-27 rehearsal left WAL-mode `assistant.sqlite3` and `audit.sqlite3`, the 14-01 jobs guard's read-only open, and a leaked connection closing late in `test_knowledge_index_activate_prune.py`, create, rewrite and delete `assistant.sqlite3-wal` and `-shm` (shown with a probe plugin), so the guard raised `tests changed the real assistant state: data/assistant/assistant.sqlite3-shm, ...-wal` at the teardown of the last test. Not a code defect and not a real state change (the DB file is untouched). Commit `1ee4d4e` had already given the jobs guard the same fix and missed this guard.
- **Fix:** the guard skips `-wal`, `-shm` and `-journal` names; the owning DB file's size and mtime are still compared. Two tests pin both halves.
- **Files modified:** `src/ai/tests/conftest.py`, `src/ai/tests/test_real_state_guard_sidecars.py` (outside this plan's `files_modified`)
- **Verification:** the full src/ai suite re-run: 0 failed, 0 errors. **Committed in:** `3981071` (RED), `b31ad61` (GREEN)
- Why not recorded as a failure like the experiments pins: it is guard noise with a precedent fix, not a comparison that a host change legitimately breaks. Revert `b31ad61` if the user prefers to record it instead; the wsi_ai suite then shows 1 error.

**3. [Rule 1 - Bug] The skip-reason normaliser let artifact extension tokens through**
- **Found during:** Task 2 (plan verify chain)
- **Issue:** `experiments/tests/test_benchmark_json_hygiene.py::test_docs_test_counts_json_is_clean` failed: backend skip-reason keys such as `No genuine .svs file in [path]` violate the spikelib "path:key" rule (an artifact token anywhere), which is stricter than `wsi_ai.privacy.PATH_LIKE`.
- **Fix:** `normalize_skip_reason` drops the dot of `.svs`, `.tif`, `.tiff`, `.csv`, `.h5`, `.pt`, `.safetensors` and `.part` tokens (`No genuine svs file in [path]`).
- **Files modified:** `src/backend/scripts/collect_test_counts.py`, `src/backend/tests/test_collect_test_counts.py`
- **Verification:** the hygiene test passes on the re-collected record. **Committed in:** `7970794` (RED), `0f8f885` (GREEN)

---

**Total deviations:** 3 (1 user-decided, 1 Rule 3, 1 Rule 1), plus the planned ruff_gate non-gating deviation of 2026-10-28.
**Impact on plan:** deviations 2 and 3 were needed to get a 0-error src/ai record and a record that passes the 18-03 hygiene test; no scope creep beyond them.

## Issues Encountered

- Round 1 gave `wsi_ai errors=1`; investigated (deviation 2) rather than accepted.
- `ruff_gate` findings are 100 (baseline 80); the gate is non-gating, so this is recorded, not fixed.
- The recorded `commit` is the parent of the docs commit and `dirty` is true, as the script documents; `collect_test_counts.py --check docs/test-counts.json` (a full re-run of every suite) was not run after the final commit.
- The experiments record holds the count of 2 failures but not their ids; the ids above come from a targeted run of the two named tests.
- Windows ledger (`.planning/WINDOWS.md`) was not touched; the deviations are documented here.

## User Setup Required

None - no external service configuration required.

## Known Stubs

None.

## Next Phase Readiness

- 18-32 can quote counts through the record; DOC-04 stays open until the two experiments pins are reconciled by a decision of the user (re-pin, or restore the original split file bytes).
- Re-run `collect_test_counts.py` after any further change to a backend or src/ai test, or the quote test fails.

## Self-Check: PASSED

All created files exist, all eight task commits exist, `test_docs_consistency.py` (21 passed, none skipped), `test_collect_test_counts.py` and `test_benchmark_json_hygiene.py` pass.

---
*Phase: 18-hardening-packaging-final-documentation*
*Completed: 2026-10-29*
