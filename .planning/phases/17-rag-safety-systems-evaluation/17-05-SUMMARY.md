---
phase: 17-rag-safety-systems-evaluation
plan: 05
subsystem: evaluation
tags: [harness, records, fingerprints, import-guard, r-40, baseline, d-01, d-03, d-06, d-52, f-06, f-17, f-21]

requires:
  - phase: 05-evaluation-harness
    provides: "run_manifest.HONESTY_LEVELS (05-14), wsi_ai.runtime.paths.repo_root (05-04), the autouse _isolate_wsi_env in experiments/conftest.py"
provides:
  - "wsi_ai.evaluation.records: MetricRecord (metric-record/1.0, 19 D-49 fields, extra=forbid), METRIC_FAMILIES, canonical_json, config_fingerprint (rcfg_/gcfg_/scfg_ + 16 hex), write_metrics_file / read_metrics_file (metric-records/1.0 envelope)"
  - "Import guard: every module in wsi_ai.evaluation is torch-free (dynamic discovery) and no evaluator imports generation.safety or generation.replay except parity.py"
  - "R-40 session guard for the experiments suite: sha256 snapshot of data/assistant, data/jobs and the rag_gold_v1/safety_v1 locks"
  - "17-BASELINE.json: measured results of the five AGENTS.md suites at Phase 17 start plus the sorted failing-id set"
affects: [17-06, 17-07, 17-15, 17-24, 17-26, 17-27, 17-35, every later Phase 17 plan that writes metrics or fingerprints]

actuals:
  tokens: 24000
  tasks: 3
  commits: 4

tech-stack:
  added: []
  patterns:
    - "One fingerprint implementation (ensure_ascii=False canonical JSON), never test_lock.canonical_json"
    - "Dynamic glob discovery for import guards, so modules added later are covered automatically"
    - "Content-hash (not mtime-only) production-store snapshot as a session autouse guard"

key-files:
  created:
    - src/ai/wsi_ai/evaluation/records.py
    - src/ai/tests/test_eval_records.py
    - src/ai/tests/test_eval_import_guard.py
    - experiments/tests/test_eval_store_guard.py
    - .planning/phases/17-rag-safety-systems-evaluation/17-BASELINE.json
  modified:
    - experiments/conftest.py

key-decisions:
  - "17-05 tracer stop: user response recorded verbatim: \"Approved, no more stops\" (tracer approved; the remaining Wave 1 plans run without tracer stops)"
  - "The experiments production-store guard excludes the same runtime noise as the src/ai guard (gpu.lock*, dispatcher.json, logs/, SQLite -wal/-shm/-journal sidecars) so a running dev backend cannot trip an 80-minute run"
  - "17-BASELINE.json stores ids with a repo-relative prefix (src/ai/..., experiments/...) and only measured counts"

patterns-established:
  - "Tracer first: records.py and the import guard landed together in cf0dcd4 so every later module is covered from its first commit"

requirements-completed: []

coverage:
  - id: D1
    description: "config_fingerprint is canonical, prefixed and stable for non-ASCII payloads; MetricRecord cannot be built without family, honesty level, CI method and reason"
    requirement: "EVR-05"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_records.py (4 tests, 8 passed with the import guard file)"
        status: pass
    human_judgment: false
  - id: D2
    description: "wsi_ai.evaluation stays free of torch/transformers/qdrant_client/weasyprint/timm/sentence_transformers and no evaluator evaluates a filter with itself"
    requirement: "EVR-06"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_import_guard.py#test_evaluation_modules_import_no_heavy_packages, #test_evaluators_do_not_import_generation_safety"
        status: pass
    human_judgment: false
  - id: D3
    description: "Any experiments test that changes the real assistant, jobs or RAG/safety lock stores fails the session"
    requirement: "EVR-06"
    verification:
      - kind: unit
        ref: "experiments/tests/test_eval_store_guard.py (3 tests); full experiments run: the autouse guard raised no teardown error"
        status: pass
    human_judgment: false
  - id: D4
    description: "17-BASELINE.json holds measured suite counts and the failing-id set"
    verification:
      - kind: other
        ref: "Task 3 verify command (schema, five suites, integer passed, sorted ai ids) -> OK"
        status: pass
    human_judgment: false

duration: ~1h 50m for Tasks 2-3 (about 1h 45m of it the five suites); Task 1 ran before the restart
completed: 2026-10-22
status: complete
---

# Phase 17 Plan 05: Harness rails Summary

**Torch-free MetricRecord plus a single D-01 config_fingerprint, an import guard with dynamic discovery and an AST self-evaluation rule, an sha256 production-store guard for the experiments suite, and a measured five-suite baseline with its failing-id set.**

## Performance

- **Tasks:** 3 (Task 1 tracer, Task 2 TDD, Task 3 baseline)
- **Files:** 5 created, 1 modified (plus this SUMMARY)
- **Commits:** 4 task commits (cf0dcd4, 3ff0d32, fc7b1af, b0d16ad)

## Accomplishments

- `records.py` fixes the honest metric contract (all 19 D-49 fields required, value None needs a reason, a ci95 needs a ci_method) and the one fingerprint function; F-21 respected (own canonical_json with ensure_ascii=False, no import from test_lock).
- The import guard discovers modules by glob, so modules later Phase 17 plans add are covered with no test edit.
- `_real_production_stores_unchanged` runs over the whole experiments session (831 tests, 1h 21m) and did not trip: no test touched the real stores.
- Baseline recorded before any other Phase 17 code: the failing-id set is exactly the 4 known data-dependent failures.

## Task Commits

1. **Task 1 (tracer): MetricRecord and config_fingerprint with the import guards** - `cf0dcd4` (feat)
2. **Task 2: production-store guard** - `3ff0d32` (test, RED: 3 failing) then `fc7b1af` (feat, GREEN)
3. **Task 3: suite baseline** - `b0d16ad` (chore)

**Tracer gate:** after cf0dcd4 the run stopped for the interactive tracer checkpoint. The user's response, verbatim: "Approved, no more stops". Task 1's verify was re-run before resuming (8 passed).

## Suite evidence (measured this run on commit fc7b1af, one suite at a time; junit XML in the scratchpad)

| Suite | Result | Reference (AGENTS.md) |
|-------|--------|-----------------------|
| backend | 384 passed, 0 failed, 0 skipped (5m26s) | 384 |
| src/ai | 4791 passed, 3 failed, 2 skipped, 8 deselected (6m15s) | 4783 passed (+8 = Task 1 tests), same 3 failures |
| experiments | 831 passed, 1 failed, 1 skipped (1h21m40s), no guard error | 821 passed |
| vitest | 421 passed (22 files); tsc clean; vite build ok | 421 |
| Playwright | 20 passed (1.1m) | 20 |

Failing ids (pre-existing, not fixed, recorded in 17-BASELINE.json): `src/ai/tests/test_eval_gold_set.py::{test_gold_v1_freeze_gates_on_real_shape, test_gold_v1_spans_resolve_against_corpus, test_gold_v1_validate_clean_full}` (real normalised corpus under git-ignored data/knowledge/ absent) and `experiments/tests/test_retrieval_smoke_script.py::test_smoke_refuses_before_gold_freeze` (real RAG index absent).

Experiments shows +10 over the AGENTS.md reference of 821, but only 3 tests were added (git shows no other experiments change since 21177c3); the other 7 are most likely a stale reference count. This is not verified, and the baseline stores only the measured 831.

## Decisions Made

See key-decisions. No architectural decisions.

## Deviations from Plan

**1. [Rule 2 - Correctness] Guard excludes live runtime noise**
- **Found during:** Task 2
- **Issue:** The plan says to snapshot "every file" under data/jobs. A running dev backend rewrites gpu.lock, dispatcher.json, logs/ and SQLite sidecars, which 14-01 (commit 1ee4d4e) already found trips the sibling src/ai guard falsely. A false trip would waste an 80-minute experiments run.
- **Fix:** Same exclusions as the src/ai guard (names gpu.lock, gpu.lock.json, dispatcher.json; dir logs; suffixes -wal, -shm, -journal). Everything else is hashed. A real write to the owning database file still changes its sha256 once checkpointed.
- **Files modified:** experiments/conftest.py
- **Commit:** fc7b1af

**Total deviations:** 1 (Rule 2). **Impact:** negligible; the guard is slightly narrower on volatile runtime files only.

Additions beyond the plan (not deviations, extra strictness from Task 1): MetricRecord also rejects NaN/inf values, an unordered ci95 and negative counts; read_metrics_file raises ValueError on a wrong envelope schema; two extra guard tests (test_evaluation_modules_discovered, test_self_evaluation_rule_detects_the_forbidden_forms), which is why the new src/ai test count is 8, not 6.

## Issues Encountered

- The Claude session restarted during Task 3. The backend suite's detached run survived and was read from its .rc/.xml, not re-run.
- `requirements.ready-ids` held EVR-05 and EVR-06 back (later Phase 17 plans declare them too), so they are not marked complete (`requirements-completed: []`).

## Known Stubs

None.

## Threat Flags

None. T-17-05-01..04 are mitigated by the guard, MetricRecord validators, the AST rule and the import guard.

## Next Phase Readiness

Ready for 17-06. Later plans compare the phase gate against `failing_ids` in 17-BASELINE.json.

## Self-Check: PASSED

- Files exist: records.py, test_eval_records.py, test_eval_import_guard.py, test_eval_store_guard.py, experiments/conftest.py, 17-BASELINE.json.
- Commits found in git log: cf0dcd4, 3ff0d32, fc7b1af, b0d16ad.
- Acceptance re-run: 8 + 3 tests pass; `def config_fingerprint` 1; `from wsi_ai.evaluation.test_lock` 0; torch absent after import; `_real_production_stores_unchanged` 1; `def _isolate_wsi_env` 1; experiments/tests/conftest.py unchanged; baseline verify OK.
