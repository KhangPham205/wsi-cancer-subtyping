---
phase: 17-rag-safety-systems-evaluation
plan: 20
subsystem: evaluation
tags: [filter-parity, replay, skip-buckets, r0-offline-view, d-38, d-39, f-09]

requires:
  - phase: 13-grounded-generation-safety-engine
    provides: "replay.replay_request / ReplayError / AttemptReplay (13-07), AuditStore and ROUTER_OUTCOME_DETAILS, NO_EVIDENCE_FALLBACKS (13-08), SafetyEngine, FakeProvider, FixtureRetriever"
  - phase: 17-rag-safety-systems-evaluation
    provides: "17-08 EvalError / EXIT_BY_CODE (filter_parity_mismatch exit 3) and atomic_write_text"
provides:
  - "parity.run_parity: classify every request from its audit row, replay the rest through Phase 13 replay_request, count verdict and decision mismatches as Phase 13 reports them"
  - "parity.write_parity: atomic {generation,safety}/parity.json with per-request outcomes and engine identity, then EvalError filter_parity_mismatch (exit 3) on any mismatch or unreplayable request"
  - "parity.merge_parity / load_parity: post-fix re-run rule, recorded pre-fix results stand"
  - "parity.require_parity_records: ids of a run without a usable parity record, for 17-28 audit"
  - "parity.r0_offline_view: Phase 13 engine over R0 raw outputs, R-CITE excluded, labelled 'offline, no repair loop'"
affects: [17-22 generate, 17-28 provenance audit, 17-32 R3-P audit_then_delete, 17-33 safety campaign]

actuals:
  tokens: 9900
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Wrap, never re-implement: parity calls wsi_ai.generation.replay through the module attribute so a spy or monkeypatch on replay.replay_request is seen"
    - "Write the evidence file first, then raise the refusal (write_parity)"
    - "Fail closed: an unreplayable request or a corrupt parity.json counts as no parity result"

key-files:
  created:
    - src/ai/wsi_ai/evaluation/parity.py
    - src/ai/tests/test_eval_parity.py
  modified: []

key-decisions:
  - "parity.json keys: top-level counts n_requests, replayed, skipped_router_terminal, skipped_refused_probe, skipped_no_llm_call, unreplayable, verdict_mismatches, decision_mismatches (ints), mismatched_request_ids, engine (current identity) and engines (all identities after a merge), plus a per-request requests list with request_id, status, attempts and mismatch counts; 17-22/17-33 gates read the int fields"
  - "Public signatures for downstream plans: run_parity(audit_db, request_ids, *, knowledge_dir) -> ParityReport; write_parity(run_dir, scope in {generation,safety}, report, *, raise_on_failure=True) -> Path; merge_parity(recorded, rerun); load_parity(path) -> ParityReport | None; require_parity_records(run_dir, request_ids) -> list[str]; r0_offline_view(raw_outputs, *, knowledge_dir) -> R0OfflineView"
  - "Unreplayable requests (unknown id, sha drift, raw storage off, unreadable grounded input) are a third outcome, not a skip and not a pass: they are recorded with a path-scrubbed Phase 13 reason and fail the gate like a mismatch"
  - "merge_parity refuses an overlap between recorded and re-run request ids (EvalError internal, exit 6): a recorded pre-fix result is never rewritten"
  - "R0 offline view takes rows {kind, language, text|raw_output_text, done_reason?, id?} and uses a placeholder one-item GroundedInput because R0 has no evidence; every R-CITE verdict is dropped but counted in excluded_cite_verdicts"
  - "classify_request tests outcome_detail alone for the router bucket (router template details are unique to terminal answers)"

patterns-established:
  - "Skip classification from the audit row before replay, one explicit counted bucket per request class (F-09)"

requirements-completed: [EVR-02, EVR-03]

coverage:
  - id: D1
    description: "run_parity replays every replayable request through Phase 13 replay_request and counts verdict-tuple and decision mismatches exactly as reported; nothing of the engine is re-implemented"
    requirement: EVR-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_parity.py#test_campaign_parity_uses_phase13_replay"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_parity.py#test_parity_decision_mismatch_and_unreplayable_fail_the_gate"
        status: pass
    human_judgment: false
  - id: D2
    description: "Three explicit counted skip buckets (router terminal, refused probe, no LLM call) classified from the audit row before replay"
    requirement: EVR-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_parity.py#test_parity_skips_router_terminal_explicitly"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_parity.py#test_parity_skip_buckets_probe_and_no_llm_call"
        status: pass
    human_judgment: false
  - id: D3
    description: "write_parity writes {generation,safety}/parity.json with engine identity, then raises filter_parity_mismatch exit 3 on any mismatch"
    requirement: EVR-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_parity.py#test_parity_mismatch_exit_3"
        status: pass
    human_judgment: false
  - id: D4
    description: "Post-fix re-run rule: only re-run requests are checked and merge_parity keeps the recorded pre-fix results unchanged"
    requirement: EVR-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_parity.py#test_parity_only_rerun_requests_after_ruleset_bump"
        status: pass
    human_judgment: false
  - id: D5
    description: "require_parity_records returns the request ids lacking a usable parity record"
    requirement: EVR-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_parity.py#test_require_parity_records_flags_missing"
        status: pass
    human_judgment: false
  - id: D6
    description: "r0_offline_view applies the Phase 13 engine to R0 raw outputs with R-CITE excluded, labelled 'offline, no repair loop'; parity.py is the only evaluation module importing the filter (import guard passes)"
    requirement: EVR-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_parity.py#test_r0_offline_view_excludes_cite_rules_labelled"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_import_guard.py"
        status: pass
    human_judgment: false

duration: 25min
completed: 2026-10-26
status: complete
---

# Phase 17 Plan 20: Campaign Filter Parity Summary

**Filter-parity gate that wraps Phase 13's replay_request over a run's audit DB with three counted skip buckets, a written-then-raised exit-3 mismatch gate, a post-fix merge that never rewrites recorded results, a parity-record completeness check, and an offline R0 verdict view with R-CITE excluded**

## Performance

- **Duration:** about 25 min
- **Tasks:** 2 (1 tracer, 1 TDD), 3 task commits plus this SUMMARY commit
- **Files modified:** 2 created (`parity.py`, `test_eval_parity.py`), none modified

## Accomplishments

- `run_parity` classifies each request from its audit row (`router_template` / `urgent_template` / `crisis_template` details, the `synthetic_model_refused` zero-attempt probe, the `insufficient_evidence` / `evidence_all_dropped` fallbacks), replays the rest through `wsi_ai.generation.replay.replay_request(..., knowledge_dir=...)` and sums the verdict-tuple and decision mismatches Phase 13 returns. The engine is not re-implemented.
- `write_parity` writes `{generation,safety}/parity.json` atomically (counts, per-request outcomes, engine identity `ruleset` / `prompt_set` / `glossary` as `version@sha12` plus `generation_pipeline_version`) and only then raises `EvalError("filter_parity_mismatch")`, exit 3.
- `merge_parity` / `load_parity` implement the D-39 rule: after a version bump `replay_request` refuses old requests, so only re-run requests are checked and the recorded pre-fix results are kept verbatim.
- `require_parity_records` returns the ids with no usable parity record across both scopes, for 17-28's `require_parity_complete`.
- `r0_offline_view` runs the same Phase 13 engine over R0 raw outputs, drops every R-CITE verdict (counting them), and labels the result `offline, no repair loop`.

## Task Commits

1. **Task 1: Synthetic audit DB to classified requests to Phase 13 replay to parity.json (tracer)** - `cbd22ee` (feat)
2. **Task 2: Probe and no-LLM buckets, post-fix re-run rule, parity-record check, R0 offline view (TDD)**
   - RED `3aa320f` (test): four behaviour tests added, all failed (skip-bucket assertion, three AttributeErrors for the missing functions)
   - GREEN `d8ab14a` (feat): all 13 tests pass
   - REFACTOR: none needed

**Plan metadata:** the docs(17-20) SUMMARY commit that follows this file.

## Tracer Gate

Tracer re-verify after committing Task 1 (`pytest -q tests/test_eval_parity.py`, junit totals): 5 tests, 0 failures, 0 errors, 0 skipped. Parity.json of the generated-request case showed `replayed` 1, zero verdict and decision mismatches and the engine identity block. Logged "Tracer verified end-to-end — expanding" and continued with Task 2, as the user's "approved, no more stops" instruction required.

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/parity.py` - `SKIP_BUCKETS`, `classify_request`, `RequestParity`, `ParityReport`, `engine_identity`, `run_parity`, `write_parity`, `merge_parity`, `load_parity`, `require_parity_records`, `R0OfflineView`, `r0_offline_view`
- `src/ai/tests/test_eval_parity.py` - the seven plan tests plus two extras, over a tmp audit DB built with Phase 13 `run_generation` paths (`generate_report`, `answer_router_terminal`) on `FakeProvider` and fixture packs

## Decisions Made

See `key-decisions` in the frontmatter (parity.json layout, downstream signatures, unreplayable handling, overlap refusal, R0 row shape and placeholder grounded input).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing Critical] Unreplayable requests fail the gate and are recorded**
- **Found during:** Task 1 (run_parity design)
- **Issue:** Plan names only mismatch counts. `replay_request` can also raise `ReplayError` (unknown id, sha drift, raw storage off, bad grounded input). Letting it propagate would lose the evidence file; swallowing it would silently exclude the request (T-17-20-02).
- **Fix:** A third per-request status `unreplayable` carrying the Phase 13 reason (filesystem paths scrubbed to `<path>`); `ParityReport.ok` is false and `write_parity` raises `filter_parity_mismatch` for it; `require_parity_records` treats it as having no parity result.
- **Files modified:** `src/ai/wsi_ai/evaluation/parity.py`, `src/ai/tests/test_eval_parity.py`
- **Verification:** `test_parity_decision_mismatch_and_unreplayable_fail_the_gate`, `test_parity_only_rerun_requests_after_ruleset_bump`, `test_require_parity_records_flags_missing`
- **Committed in:** `cbd22ee`, `d8ab14a`

**2. [Rule 2 - Missing Critical] Missing audit DB refused instead of created**
- **Found during:** Task 1
- **Issue:** `AuditStore(path)` creates and migrates a DB file when the path does not exist, so a wrong path would silently yield "unknown request" for every id and leave a stray empty DB.
- **Fix:** `run_parity` raises `EvalError("upstream_missing")` (exit 4, an existing 17-08 code) when the file is absent, before opening a store.
- **Files modified:** `src/ai/wsi_ai/evaluation/parity.py`
- **Verification:** `test_run_parity_refuses_a_missing_audit_db` (also asserts no file is created)
- **Committed in:** `cbd22ee`

**3. [Rule 2 - Missing Critical] merge_parity refuses an overlap**
- **Found during:** Task 2
- **Issue:** T-17-20-03 requires that a post-fix replay never rewrites pre-fix evidence; a merge where a re-run id is already recorded would have to pick one silently.
- **Fix:** Overlap raises `EvalError("internal")` (existing code, exit 6); the recorded entries are never replaced.
- **Files modified:** `src/ai/wsi_ai/evaluation/parity.py`
- **Verification:** assertion inside `test_parity_only_rerun_requests_after_ruleset_bump`
- **Committed in:** `d8ab14a`

**4. [Staging note] Task 1 classifier handled only the router bucket**
- The plan's Task 1 lists `classify_request` and Task 2 owns the probe and no-LLM buckets with a RED test for them. To keep the Task 2 RED test genuinely failing (TDD fail-fast), Task 1 shipped the router-terminal classification only and Task 2 added the other two. The final code is the one the plan specifies.

---

**Total deviations:** 3 auto-fixed (all Rule 2), 1 staging note
**Impact on plan:** Additions harden the gate (fail closed, no silent exclusion); no scope creep. No new error code was needed: `filter_parity_mismatch`, `upstream_missing` and `internal` already exist in 17-08's `EXIT_BY_CODE`, whose table was not touched.

## Issues Encountered

None. Phase 13 modules were not edited; replay was used as shipped.

## Known Stubs

None. The R0 offline view uses a deliberate placeholder `GroundedInput` (R0 has no evidence); it only supplies request kind and language to the non-citation rules and every R-CITE verdict is excluded, so no stub reaches any output.

## Threat Flags

None. `parity.py` adds no network endpoint or auth path; it reads an audit DB the caller names and writes one JSON file under the run dir. Messages recorded from Phase 13 are path-scrubbed.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 17-22 and 17-33 can end each invocation with `run_parity(...)` then `write_parity(run_dir, "generation"|"safety", report)`; 17-32 reuses it for the R3-P probe row (`skipped_refused_probe`); 17-28 can call `require_parity_records`.
- 17-21's R0 runner rows should carry `kind`, `language`, `text` (or `raw_output_text`), `done_reason`; `r0_offline_view` consumes that shape.
- Plan verification: `pytest -q tests/test_eval_parity.py tests/test_eval_import_guard.py` gives 13 passed (junit: 13 tests, 0 failures, 0 errors, 0 skipped); `ruff check` clean on both files. Full suites were not run (orchestrator post-wave gate).

---
*Phase: 17-rag-safety-systems-evaluation*
*Completed: 2026-10-26*

## Self-Check: PASSED

- Created files found: `src/ai/wsi_ai/evaluation/parity.py`, `src/ai/tests/test_eval_parity.py`
- Commits found: `cbd22ee`, `3aa320f`, `d8ab14a`
- TDD gate: `test(17-20)` commit `3aa320f` precedes `feat(17-20)` commit `d8ab14a`
