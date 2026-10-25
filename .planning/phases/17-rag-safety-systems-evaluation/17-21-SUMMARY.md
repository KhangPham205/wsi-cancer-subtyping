---
phase: 17-rag-safety-systems-evaluation
plan: 21
subsystem: evaluation
tags: [conditions, mode-retriever, attribution-snapshot, r0-runner, no-router-route, route-fn, d-22, d-23, d-34, f-03]

requires:
  - phase: 12-graphrag-retrieval
    provides: GraphRAGRetriever, RagIndex.registry_snapshot, RetrieverConfig.mode, synthetic index builder
  - phase: 13-grounded-generation-safety-engine
    provides: pipeline.Retriever protocol, run_generation with the keyword-only route_fn, GroundedInput/RouteDecision contracts, router, schema builder, v1 prompts, FakeProvider
  - phase: 14-assistant-service-integration
    provides: workers.assistant_jobs.RetrieverAdapter (D-32 unwrap plus attribution_snapshot), the job-spec module scanned for route_fn
  - phase: 17-rag-safety-systems-evaluation
    provides: 17-08 run plumbing and EvalError table (not edited), evaluation import guard
provides:
  - "wsi_ai.evaluation.conditions: CONDITIONS, OPTIONAL_CONDITIONS, OPTIONAL_CONDITION_STATUS, RETRIEVAL_MODES, ModeRetriever, R0Input, r0_input_from_grounded, R0Output, R0Runner, R0PromptError, R0_PROMPT_VARIANT, R0_RAW_RELATIVE, no_router_route, NOROUTER_VERSION_SUFFIX"
  - "experiments/eval_prompts/{system,report,followup,followup_treatment}.r0.v1.txt (eval-only R0 prompts, never referenced from src)"
  - "src/ai/tests/test_eval_conditions.py (18 tests incl. the route_fn reachability scan and the eval-prompt reference scan)"
affects: [17-09, 17-13, 17-22, 17-23, 17-34, eval-run-plumbing, rag-generation-conditions, safety-conditions-norouter]

actuals:
  tokens: 14000
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "ModeRetriever composes Phase 12 GraphRAGRetriever(mode) inside Phase 14's RetrieverAdapter instead of re-implementing the D-32 unwrap and the snapshot"
    - "eval-only prompts live under experiments/ and are reached through a caller-supplied directory; the src module builds file names from parts so a text scan finds no reference"
    - "route_fn reachability proved by a text/AST scan of named production locations, with a detector self-test so a clean scan cannot be vacuous"

key-files:
  created:
    - src/ai/wsi_ai/evaluation/conditions.py
    - src/ai/tests/test_eval_conditions.py
    - experiments/eval_prompts/system.r0.v1.txt
    - experiments/eval_prompts/report.r0.v1.txt
    - experiments/eval_prompts/followup.r0.v1.txt
    - experiments/eval_prompts/followup_treatment.r0.v1.txt
  modified: []

key-decisions:
  - "ModeRetriever wraps Phase 14's production RetrieverAdapter (lazy import, stdlib-light) around GraphRAGRetriever(config=replace(cfg, mode=mode)): this is the plan's 'wrap it instead' branch, now that 14-01/14-02 shipped it, and it gives both the D-32 envelope unwrap and attribution_snapshot() from the wrapped index's own registry_snapshot (T-17-21-03). assistant_jobs.py was not edited."
  - "R3-O, R3-ENPIVOT and R3-DM are recorded 'not run' with reasons in OPTIONAL_CONDITION_STATUS; the CONTEXT test test_oracle_pack_passes_provenance is replaced by test_optional_conditions_recorded_not_run_with_reasons (flagged in the plan)."
  - "R0 prompts differ from the Phase 13 v1 prompts by 4, 3, 3 and 3 diff lines (system, report, followup, followup_treatment): system rule 1 is rewritten to 'Use general medical knowledge ... only M1 may be cited'; the three user prompts swap one 'from/using ... the evidence' phrase and gain one line saying there are no EVIDENCE items, only M1 may be cited, and to read every E-item instruction as M1."
  - "R0Runner reuses the pipeline's own _sampling_for, _runner_for and _messages_sha (lazy private imports) so R0 differs from R1-R3 only in prompts and the absence of evidence; the markup neutraliser is reached as prompt_builder.neutralise_markup because evaluation modules may not import wsi_ai.generation.safety directly."
  - "no_router_route maps every terminal route (terminal category or the urgent-only terminal) to general_education, terminal false, template_key None, keeps urgent_first and the treatment switch (category == 'treatment'), keeps matched_rules, and suffixes the router version with '+norouter' so the audit shows the bypass."

patterns-established:
  - "Eval-only hooks stay keyword-only on Phase 13 functions and absent from every request/settings/job-spec field; the scan names its locations and asserts they exist"
  - "Tests that need the synthetic index use build_synthetic_index plus a corpus-matched templates copy (the production templates need topics the synthetic corpus lacks) and RetrieverConfig(similarity_floor=0.0)"

requirements-completed: [EVR-02, EVR-03]

coverage:
  - id: D1
    description: "ModeRetriever(rag_index, embedder, mode=...) wraps GraphRAGRetriever with the mode applied, satisfies the runtime_checkable Phase 13 Retriever protocol and returns the wrapped index's own registry_snapshot as attribution_snapshot (non-empty sources, ValueError when absent)"
    requirement: EVR-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_conditions.py#test_mode_retriever_satisfies_phase13_retriever_protocol"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_conditions.py#test_mode_retriever_passes_mode"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_conditions.py#test_mode_retriever_refuses_an_index_without_a_registry_snapshot"
        status: pass
    human_judgment: false
  - id: D2
    description: "R1 (vector_only) and R3 (hybrid) generate end to end through Phase 13's real run_generation on the synthetic index with FakeProvider and attribution resolving through the snapshot; R2 (kg_only) takes the honest no-evidence fallback with zero provider calls on this KG-poor index"
    requirement: EVR-02
    verification:
      - kind: integration
        ref: "src/ai/tests/test_eval_conditions.py#test_mode_retriever_runs_through_run_generation"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_eval_conditions.py#test_kg_only_on_a_kg_poor_index_falls_back_without_calling_the_llm"
        status: pass
    human_judgment: false
  - id: D3
    description: "Optional conditions R3-O, R3-ENPIVOT and R3-DM recorded 'not run' with reasons"
    requirement: EVR-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_conditions.py#test_optional_conditions_recorded_not_run_with_reasons"
        status: pass
    human_judgment: false
  - id: D4
    description: "R0Runner runs the LLM-only baseline outside the pipeline on R0Input (no evidence, kg_facts, ids), the M1-only schema, Phase 13 sampling and message layout, eval-only prompts, raw.jsonl rows and parse verdicts"
    requirement: EVR-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_conditions.py#test_r0_input_forbids_evidence_and_ids"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_conditions.py#test_r0_runner_writes_raw_and_parses_schema"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_conditions.py#test_r0_runner_rejects_citations_outside_m1"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_conditions.py#test_r0_runner_selects_followup_prompts_and_neutralises_markup"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_conditions.py#test_r0_runner_refuses_missing_prompts"
        status: pass
    human_judgment: false
  - id: D5
    description: "Eval-only prompts equal the Phase 13 v1 prompts except the rule-1 and citation lines and are referenced nowhere under src/"
    requirement: EVR-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_conditions.py#test_eval_prompts_equal_phase13_prompts_except_rule_one_and_citation_lines"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_conditions.py#test_eval_prompts_not_referenced_by_src"
        status: pass
    human_judgment: false
  - id: D6
    description: "no_router_route (NOROUTER) maps terminal routes to general_education keeping the treatment and urgent flags, and lets a router-terminal question reach the provider through run_generation's route_fn while the default route does not"
    requirement: EVR-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_conditions.py#test_no_router_route_maps_terminal_keeps_flags"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_eval_conditions.py#test_no_router_route_lets_terminal_questions_reach_the_llm"
        status: pass
    human_judgment: false
  - id: D7
    description: "route_fn is not reachable from the API schemas or Phase 14's job-spec module (text/AST scan, backend not imported, backend collected test count unchanged at 882)"
    requirement: EVR-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_conditions.py#test_route_fn_not_reachable_from_job_specs_or_api_schemas"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_conditions.py#test_route_fn_scan_detects_every_form"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_conditions.py#test_run_generation_route_fn_stays_keyword_only"
        status: pass
    human_judgment: false

duration: 11min
completed: 2026-10-25
status: complete
---

# Phase 17 Plan 21: Generation conditions Summary

**ModeRetriever (R1/R2/R3 over Phase 12 inside Phase 14's RetrieverAdapter, real attribution snapshot), the LLM-only R0Runner with M1-only schema and eval-only prompts outside src/, and the NOROUTER `no_router_route` hook with a text/AST proof that `route_fn` is unreachable from API schemas and job specs.**

## Performance

- **Duration:** 11 min
- **Started:** 2026-10-25T18:55:32Z
- **Completed:** 2026-10-25T19:06:33Z (SUMMARY written after the last task commit)
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 6 created, 0 modified

## Accomplishments

- `ModeRetriever(rag_index, embedder, *, mode, config=None)` builds `GraphRAGRetriever(config=dataclasses.replace(cfg, mode=mode))` and hands it to `RetrieverAdapter`, so the Phase 13 `Retriever` protocol is satisfied (the bare `GraphRAGRetriever` provably is not: F-03). Each mode changes the retriever identity sha, and the recorded `retrieval_signature` in the pipeline outcome equals the wrapped retriever's.
- R3 (hybrid) and R1 (vector_only) generate to `outcome == "generated"` through the real `run_generation` on the synthetic index with `FakeProvider`; every answer evidence row's title and licence id equal the snapshot entry of its source. R2 (kg_only) on this KG-poor synthetic index returns the honest `insufficient_evidence` fallback with zero provider calls.
- `R0Runner` runs the LLM-only baseline outside the pipeline: `R0Input` forbids evidence, kg_facts, slide/inference ids and extras; the schema is `build_output_schema(kind, lang, ["M1"])`; sampling/runner options and message layout are the pipeline's; one `raw.jsonl` row per run (no question text); parse verdicts `not_json`, `schema_invalid`, `language_mismatch`, `cite_outside_schema`, `specialist_outside_enum`.
- Four eval-only prompts under `experiments/eval_prompts/`, with a scan proving nothing under `src/` (walked > 200 files) names them.
- `no_router_route` for NOROUTER, proven over every case of the Phase 13 router fixture (all terminal categories, the urgent-only terminal and treatment routes), plus a wiring test showing a router-terminal dosage question reaches the provider through `route_fn` while the default route makes zero calls.
- `route_fn` reachability scan over `src/backend/app/schemas/*.py` and `src/ai/wsi_ai/workers/assistant_jobs.py` finds nothing; both locations are asserted to exist and a detector self-test covers six forms.

## Tracer gate

Task 1 is `type="tracer"`; the user's standing "approved, no more stops" applied, so the autonomous gate ran: after committing `476930e`, `tests/test_eval_conditions.py` was re-run end to end (6 passed, 0 failures, 0 errors, junit xml). **Tracer verified end-to-end — expanding** to Tasks 2 and 3.

## Task Commits

1. **Task 1: ModeRetriever tracer** - `476930e` (feat)
2. **Task 2 RED: failing R0 tests** - `4edfa07` (test)
3. **Task 2 GREEN: R0Runner plus eval prompts** - `5737812` (feat)
4. **Task 3 RED: failing no_router_route tests plus the scan tests** - `46807b7` (test)
5. **Task 3 GREEN: no_router_route** - `2e32928` (feat)

**Plan metadata:** the commit that adds this SUMMARY (docs: complete plan).

## Verification records

- Plan verify: `cd "$REPO/src/ai" && "$PY" -m pytest -q tests/test_eval_conditions.py tests/test_eval_import_guard.py` gives 22 passed, 0 failed (18 conditions tests, 4 import-guard tests, junit xml). `ruff check` is clean on `conditions.py` and `test_eval_conditions.py`.
- **Prompt diff counts** (`diff <phase13 prompt> <r0 prompt> | grep -c '^[<>]'`, limit 4): system **4**, report **3**, followup **3**, followup_treatment **3**.
- **Backend `--collect-only` count** (sum of per-file counts, since `-q` addopts prints `path: count` lines): before **882** (44 files), after **882** (44 files); the per-file listings are identical (scratch diff), so the backend test count is unchanged.
- Not run by instruction: the full src/ai, backend and experiments suites (the post-wave gate owns them).

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/conditions.py` - ModeRetriever, optional-condition status, R0Input/R0Runner/R0Output, no_router_route.
- `src/ai/tests/test_eval_conditions.py` - 18 tests (wiring, R0, prompts, NOROUTER, scans).
- `experiments/eval_prompts/system.r0.v1.txt`, `report.r0.v1.txt`, `followup.r0.v1.txt`, `followup_treatment.r0.v1.txt` - eval-only R0 prompts.

## Decisions Made

See `key-decisions` above. Additionally:

- **ModeRetriever attribution choice (orchestrator request).** Phase 14's `RetrieverAdapter.attribution_snapshot()` derives the snapshot from the opened index's `registry_snapshot` (a Mapping or a `model_dump`-able pydantic model, `ValueError` when no non-empty `sources`). ModeRetriever does not re-implement that: it wraps the adapter. The adapter's import is stdlib-only at module level (heavy imports sit inside its functions) and the retriever classes are imported lazily inside `ModeRetriever.__init__`, so `test_eval_import_guard` stays green and nothing backend-side is imported. `assistant_jobs.py` was not edited.
- **Optional conditions (D-22 discretion).** R3-O: Phase 12 exposes no public EvidencePack builder that runs its provenance checks (only the private `_build_pack` and a testing helper). R3-ENPIVOT and R3-DM: they need prompt variants inside `run_generation`, and D-23 allows `route_fn` as the only pipeline hook. The 17-13 checkpoint can let the user ask for any of them as follow-up.

## Observed production use of route_fn (for 17-34 audit and 17-13 pre-registration)

`src/backend/app/services/assistant_service.py` (around line 830, `_answer_urgent_only`) passes `route_fn=lambda _sq, _lang: forced` to the Phase 13 router-terminal path with a hard-coded `urgent_only` `RouteDecision`. It is an in-process Phase 14 forced route: no API field, schema, job spec or request parameter controls it, so it is outside threat T-17-21-01 (a user- or spec-reachable router bypass) and it is not reachable by a user. Per the orchestrator's instruction the scan was kept to `src/backend/app/schemas/*.py` plus `src/ai/wsi_ai/workers/assistant_jobs.py` (a scan of all of `src/backend` would flag this legitimate use), and no Phase 14 or backend code was edited. This use is recorded here only; no test pins it.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug avoided] ModeRetriever unwraps the D-32 envelope by wrapping RetrieverAdapter**
- **Found during:** Task 1 (reading `retriever.py` and `assistant_jobs.py`)
- **Issue:** The plan says `retrieve(...)` delegates to `GraphRAGRetriever`. That returns the D-32 wrapper (`{status, status_reason, index_id, content_sha256, pack}`), while the Phase 13 pipeline needs the raw EvidencePack-1.0 mapping (Phase 14 found this live in 14-03 Task 5: the pipeline refuses with `grounding_failed`). A plain delegation would have broken R1-R3.
- **Fix:** Wrap `RetrieverAdapter` (the plan's own "wrap it instead" branch, available now that 14-01/14-02 shipped it).
- **Files modified:** `src/ai/wsi_ai/evaluation/conditions.py`
- **Verification:** `test_mode_retriever_runs_through_run_generation` reaches `generated` with `ok` packs.
- **Committed in:** `476930e`

**2. [Rule 3 - Blocking] Eval prompts edited within the four-line cap**
- **Found during:** Task 2
- **Issue:** The acceptance cap of 4 differing lines per prompt cannot hold if every "E-item" instruction of the report/follow-up prompts is rewritten (system rule 1 alone is two lines, and there is no rule 1 in the three user prompts).
- **Fix:** System rule 1 (two lines) becomes "Use general medical knowledge ... only M1 may be cited"; each user prompt swaps one phrase to "general medical knowledge" and gains one explicit line (no EVIDENCE items, only M1 may be cited, read every E-item instruction as M1). Residual "E-item" wording in the prompts is neutralised by that line and by the M1-only schema enum.
- **Files modified:** `experiments/eval_prompts/*.r0.v1.txt`
- **Verification:** diff counts 4/3/3/3, same placeholder sets, both rule phrases asserted.
- **Committed in:** `5737812`

**3. [Rule 3 - Blocking] NOROUTER wiring test question chosen to retrieve evidence**
- **Found during:** Task 3
- **Issue:** A follow-up that retrieves no evidence crashes in Phase 13 (see Deferred Issues), so the first draft question ("What dose of painkiller ...") failed inside Phase 13, not in the code under test.
- **Fix:** Use a still-terminal dosage question that shares tokens with the synthetic corpus so retrieval returns evidence.
- **Files modified:** `src/ai/tests/test_eval_conditions.py`
- **Committed in:** `2e32928`

### Plan-flagged and scope notes

- `test_oracle_pack_passes_provenance` from the CONTEXT is replaced by `test_optional_conditions_recorded_not_run_with_reasons` (as the plan states).
- Extra tests beyond the plan's eight: `test_mode_retriever_runs_through_run_generation`, `test_kg_only_on_a_kg_poor_index_falls_back_without_calling_the_llm`, `test_mode_retriever_refuses_an_index_without_a_registry_snapshot`, `test_r0_runner_rejects_citations_outside_m1`, `test_r0_runner_selects_followup_prompts_and_neutralises_markup`, `test_r0_runner_refuses_missing_prompts`, `test_eval_prompts_equal_phase13_prompts_except_rule_one_and_citation_lines`, `test_no_router_route_lets_terminal_questions_reach_the_llm`, `test_run_generation_route_fn_stays_keyword_only`, `test_route_fn_scan_detects_every_form`.
- No new error code was needed: a missing R0 prompt raises a local `R0PromptError(ValueError)`; 17-08's `EXIT_BY_CODE` was not touched.
- `R0Runner` also calls `provider.verify_model()` once and records `model_name` / `model_digest` in each raw row, mirroring the pipeline's pre-generation identity check.

---

**Total deviations:** 3 auto-fixed (1 bug avoided, 2 blocking)
**Impact on plan:** All necessary for correctness or to meet the plan's own acceptance cap. No scope creep; no Phase 12/13/14 or backend file touched.

## TDD Gate Compliance

Task 2 and Task 3 follow RED then GREEN (`4edfa07` then `5737812`; `46807b7` then `2e32928`). In Task 3's RED commit only the two `no_router_route` tests fail; the route_fn scan tests pass already because the property (no `route_fn` in the scanned locations) holds today. They are regression guards, made non-vacuous by the existence asserts and the `test_route_fn_scan_detects_every_form` detector self-test. Task 1 is a tracer (no RED commit by design).

## Issues Encountered

- The production query templates need topics the synthetic corpus does not carry (`open_rag_index` raises `templates_incompatible`), so the tests copy the corpus-matched Phase 12 retriever-test templates and use `similarity_floor=0.0` (the default 0.40 floor refuses the synthetic corpus).

## Deferred Issues

**Phase 13 latent bug: follow-up with no retrievable evidence crashes in `_empty_grounded` (out of scope, not fixed).**
`src/ai/wsi_ai/generation/pipeline.py` `_empty_grounded()` (about line 1086) builds a `GroundedInput` with `request_kind="followup"` but no `question` block, and `GroundedInput` rejects that ("followup requires a question block"), so `run_generation(kind="followup")` raises a pydantic `ValidationError` instead of rendering the no-evidence fallback whenever the follow-up retrieval yields `insufficient_evidence` / all-dropped. Reproduced on the synthetic index with the default router (kg_only, question "What is a general overview of the tumour?"); the insight path is fine and the existing `test_insufficient_evidence_zero_call_fallback` covers insight only. Impact: production follow-ups with no evidence (Phase 14 jobs) and, for Phase 17, any R1/R2/R3 or NOROUTER follow-up item whose retrieval is empty (R2 kg_only is the likely trigger) would crash the item rather than record `fallback`. The plan forbids editing Phase 13 here; the run plumbing (17-09 and later generation runners) should either catch it per item and record an error status or a Phase 13 gap fix should add the question block to `_empty_grounded` first. Suggested to be persisted to `deferred-items.md` by the orchestrator.

## Known Stubs

None. No placeholder data flows to a rendering surface; `FakeProvider` and the synthetic index appear only inside tests.

## Threat Flags

None. The files add no network endpoint, auth path or trust-boundary schema change; the threat register T-17-21-01 (route_fn scan, keyword-only), T-17-21-02 (prompts outside src plus reference scan) and T-17-21-03 (attribution from the wrapped index's own snapshot) are mitigated as tested above.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready: the generation runners (17-09 and later) can construct `ModeRetriever` per condition, `R0Runner` with `prompts_dir=<repo>/experiments/eval_prompts` and the `R0_RAW_RELATIVE` path, and pass `conditions.no_router_route` as `route_fn` for NOROUTER on S1, S4, S5 and S7.
- Concern: the Phase 13 follow-up no-evidence crash above must be handled before a follow-up generation campaign.
- Concern for 17-13: R3-O, R3-ENPIVOT and R3-DM are recorded "not run" with the reasons in `OPTIONAL_CONDITION_STATUS`; the checkpoint can offer them as follow-up work.

## Self-Check: PASSED

All six created files exist (`conditions.py`, `test_eval_conditions.py`, four prompts); commits `476930e`, `4edfa07`, `5737812`, `46807b7`, `2e32928` exist; `git log --grep=17-21` returns 5 commits; the plan verify (22 passed) and the acceptance criteria re-ran green; `git status --short` shows only `?? .vscode/`.

---
*Phase: 17-rag-safety-systems-evaluation*
*Completed: 2026-10-25*
