---
phase: 17-rag-safety-systems-evaluation
plan: 22
subsystem: evaluation
tags: [select-m1, generate, oracle-label, run-generation, rag-eval-output, parity, resume, router-terminal, d-02, d-22, d-23, d-24, d-32, d-38, f-04, f-08, f-10, f-24]

requires:
  - phase: 13-grounded-generation-safety-engine
    provides: run_generation, GenerationRequest, GenerationSettings, AuditStore, FakeProvider, OllamaProvider and make_provider, the answer/1.0 contract
  - phase: 17-rag-safety-systems-evaluation
    provides: 17-09 CLI dispatcher and rag_world, 17-11 retrieval command module (gates, index opener, m1-sources/1.0 reader, gold_test_ids), 17-20 parity, 17-21 ModeRetriever and R0Runner
provides:
  - "experiments/eval_rag_cmds/generation.py: register, cmd_select_m1, cmd_generate, build_request, build_r0_input, OUTPUT_SCHEMA (rag-eval-output/1.0), OUTPUT_FIELDS, TIMING_FIELDS"
  - "eval_rag.py select-m1 (--model-id, --slide-id, --allow-synthetic-m1) and generate (--split dev|test, --conditions, --new-test-access, --reason)"
  - "run-dir files: m1_sources.json (m1-sources/1.0), generation/<cond>/outputs.jsonl, generation/<cond>/answers/<out_id>.json, generation/R0/raw.jsonl, generation/audit.sqlite3, generation/meta.json, generation/parity.json"
  - "wsi_ai.evaluation.testing.gen_world: GenWorld, build_gen_world (tmp registry with a synthetic and a trained-provenance test model, cohort-layout label CSV, made-up M1 results)"
  - "error code no_trained_model (exit 2) in EXIT_BY_CODE"
affects: [17-14, 17-23, 17-24, 17-34, 17-42, eval-generation-campaign, rag-eval-output-consumers]

actuals:
  tokens: 24000
  tasks: 3
  commits: 7

tech-stack:
  added: []
  patterns:
    - "A command module reuses the retrieval module's gates, index opener, M1 reader and test-id set (lazy import inside handlers) instead of copying them"
    - "A recorded per-item failure is a result: same row key set, outcome error with a stable reason code, counted in the summary; only item-independent failures abort the invocation"
    - "Parity runs over every request id of the run's rows that has no recorded result yet and is merged with the recorded report, so a resumed run never loses or double-counts a record"

key-files:
  created:
    - experiments/eval_rag_cmds/generation.py
    - experiments/tests/test_eval_rag_generation_cli.py
    - src/ai/wsi_ai/evaluation/testing/gen_world.py
  modified:
    - src/ai/wsi_ai/evaluation/rag_config.py
    - experiments/eval_rag.py

key-decisions:
  - "select-m1 requires --model-id and resolves it through ModelRegistry: a trained model is always usable, a synthetic_test_fixture model only with --allow-synthetic-m1, anything else is no_trained_model (exit 2, added to EXIT_BY_CODE). m1_provenance is the model's registered provenance."
  - "m1_sources.json uses the one shape of 17-11 (schema constant imported from retrieval.py) with extra fields (model_id, pipeline_version, n_candidates, skipped, per-label reasons); a bucket without a candidate is null with reasons[bucket] = not_available. The manifest gets only m1_sources_sha256, m1_provenance and m1_model_id through update_run_manifest."
  - "A result is a candidate only with the current INFERENCE_PIPELINE_VERSION and the registered model's provenance; stale and mismatched results are skipped and counted in the stdout skipped block."
  - "generate loops items outer, conditions inner, yields once per item (item i/n), resumes by (item_id, condition, lang, gcfg) and computes gcfg live from the hybrid rcfg and the Phase 13 pins; in a dry run the Ollama version of the gcfg is the synthetic constant the synthetic freeze uses."
  - "Row outcomes: the pipeline's generated/repaired/fallback, router_terminal for any router template answer (outcome_detail keeps the template kind), error with a reason code for an item that could not be generated, invalid_output for an R0 reply that fails the schema."
  - "TTFT is the audit's first_chunk_ms of attempt 0. The pipeline emits the generating stage only after provider.chat returns, so the stage interval brackets the whole first chat call; it is recorded as ttft_stage_ms and cross-checked (meta.ttft_check) as an upper bound, not used as the TTFT."
  - "R0 has no router: the route is computed only to pick the treatment prompt and is recorded informationally; R0 raw rows are keyed by out_id."

patterns-established:
  - "Phase 13 test-double gates stay separate: allow_synthetic follows M1 provenance, allow_fixture_evidence is never set, allow_fake_llm only with the dry-run FakeProvider; an AST test pins the three keywords"
  - "Test worlds that need a model registry write contracts directly (CheckpointContract) and result.json files, labelled as test data, instead of running the inference pipeline"

requirements-completed: [EVR-02]

coverage:
  - id: D1
    description: "select-m1 buckets (high, low, mispredicted, N/A) from completed development-slide results through model_confidence, written to m1_sources.json in the m1-sources/1.0 shape that retrieve accepts"
    requirement: EVR-02
    verification:
      - kind: unit
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_select_m1_buckets_high_low_mispredicted_and_na"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_m1_sources_accepted_by_retrieve"
        status: pass
    human_judgment: false
  - id: D2
    description: "select-m1 never reads the held-out test split, refuses without a trained model, skips stale pipeline versions, and records only a sha256 and the provenance in the manifest (config unchanged)"
    requirement: EVR-02
    verification:
      - kind: unit
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_select_m1_refuses_test_partition_slide"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_select_m1_blocked_without_trained_model"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_select_m1_requires_current_pipeline_version"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_m1_sources_written_to_run_dir_not_config"
        status: pass
    human_judgment: false
  - id: D3
    description: "generate runs R0-R3 through R0Runner and the real Phase 13 run_generation into rag-eval-output/1.0 rows with answer files, router_terminal outcomes, ms timings with a TTFT cross-check, and a parity pass that ends every invocation"
    requirement: EVR-02
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_generate_writes_rag_eval_output_records_and_answers"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_generate_runs_parity_at_end"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_generate_records_router_terminal_outcome"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_generate_timings_in_ms_with_ttft_cross_check"
        status: pass
    human_judgment: false
  - id: D4
    description: "The Phase 13 empty-retrieval follow-up failure is recorded per item with a stable reason code and counted, never dropped and never crashing the invocation; the pin keeps passing once Phase 13 renders the fallback"
    requirement: EVR-02
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_generate_records_phase13_empty_followup_failure"
        status: pass
    human_judgment: false
  - id: D5
    description: "Resume by (item_id, condition, lang, gcfg), item-boundary yields, the memory guard before any provider call, and the dry-run watermark with SYNTHETIC-TESTED honesty"
    requirement: EVR-02
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_generate_resumable_skips_done_items"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_generate_yields_at_every_item_boundary"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_memory_guard_exit_5"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_generate_dry_run_watermarked_synthetic"
        status: pass
    human_judgment: false
  - id: D6
    description: "generate --split test applies the HEAD gate, the joint freeze and the rcfg and gcfg drift checks before taking the rag_gold_v1 access, which it shares with retrieval (access count stays 1)"
    requirement: EVR-02
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_generate_test_split_shares_rag_gold_access"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_generate_test_split_refused_before_the_joint_freeze"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_generate_test_split_refuses_gcfg_drift_without_spending_the_access"
        status: pass
    human_judgment: false
  - id: D7
    description: "No generate request opens the fixture-evidence gate, the fake-LLM gate exists only under --allow-synthetic-dry-run, a real run refuses a fake provider, and the run-local audit and assistant stores keep the production ones untouched"
    requirement: EVR-02
    verification:
      - kind: unit
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_generate_requests_never_set_fixture_or_fake_flags_in_real_mode"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_real_mode_refuses_a_test_double_provider"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_store_guard.py"
        status: pass
    human_judgment: false
  - id: D8
    description: "The real generation campaign (a registered trained M1, live Ollama with the pinned digest, the real index) is not exercised here; only the synthetic, FakeProvider path is"
    requirement: EVR-02
    verification: []
    human_judgment: true
    rationale: "No trained model is registered on this host (the real data tree was lost 2026-10-25) and no live Ollama is contacted; the real campaign needs user action 9 and the human-gated live run"

duration: 23min
completed: 2026-10-26
status: complete
---

# Phase 17 Plan 22: select-m1 and generate Summary

**`select-m1` (oracle-label M1 records from completed development-slide results, trained or explicitly synthetic) and `generate` (R0 through R0Runner, R1-R3 through the real Phase 13 `run_generation`) write `rag-eval-output/1.0` rows with answer files, resume by `(item_id, condition, lang, gcfg)`, yield per item, share the one `rag_gold_v1` access on the test split and end every invocation with filter parity.**

## Performance

- **Duration:** about 23 min (start estimated from the dispatch time; the clock was not recorded at start)
- **Started:** 2026-10-26T03:42:00Z (estimated)
- **Completed:** 2026-10-26T04:05:00Z
- **Tasks:** 3
- **Files modified:** 5 (3 created, 2 edited)

## Accomplishments

- `select-m1` fills `high`, `low` and `mispredicted` per label through `model_confidence` only, from completed results on development slides (label CSV `split != test`), with the current pipeline version and the registered model's provenance. The held-out slides (confidence 0.99 and 0.98 in the test world, above every development one) and a stale 0.97 result are never chosen. The file is `m1-sources/1.0`, git-ignored in the run dir, accepted by `retrieve`; the manifest gets only its sha256 and the provenance.
- `generate` runs the gold items of a split: Q&A items as `followup`, report items as `insight`. R1-R3 use `run_generation(ModeRetriever, ...)` with a run-local `AuditStore` and an `assistant_dir` inside the run; R0 uses `R0Runner` with the eval-only prompts. Each row has the D-24 key set (asserted), an answer file and ms timings; `router_terminal` outcomes, per-item error rows and resume work as specified.
- Every invocation ends with `parity.run_parity` over the requests of the run's rows (merged with the recorded report), writing `generation/parity.json` and exiting 3 on any mismatch.
- `--split test` applies the HEAD gate, `frozen.joint`, the rcfg and gcfg drift checks, then takes `rag_gold_v1` with the joint subject and `gold_test_ids`: after `retrieve --split test`, `generate --split test` leaves `access_count` at 1.
- The synthetic generation world (`gen_world`) gives the tests a tmp model registry, a cohort-layout label CSV and made-up M1 results.

## Tracer gate

Task 1 (`1ad35ce`) was committed, then its `<verify>` was re-run end to end in the autonomous mode the orchestrator set: `pytest tests/test_eval_rag_generation_cli.py` gave 2 passed, 0 failed (junit totals). Log line: "Tracer verified end-to-end — expanding". Tasks 2 and 3 then ran. No checkpoint was returned, as instructed ("Approved, no more stops").

## Task Commits

1. **Task 1: tracer, select-m1 then generate R1-R3 to rows, answers and parity** - `1ad35ce` (feat)
2. **Task 2: select-m1 rules** - `29707f6` (test, RED: 6 failed, 3 passed) then `88a9c65` (feat, GREEN)
3. **Task 3: generate R0-R3, resume, guards, test split** - `346f27f` (test, RED: 8 failed, 13 passed) then `c24742e` (feat, GREEN)
4. **Follow-up test** - `e2654c5` (test: `--reason` without `--new-test-access` is refused before any work)

**Plan metadata:** the SUMMARY commit that follows this file (docs).

## Files Created/Modified

- `experiments/eval_rag_cmds/generation.py` - `select-m1` and `generate`, `build_request`, `build_r0_input`, the D-24 row builders, the per-item failure classification, parity merge
- `src/ai/wsi_ai/evaluation/testing/gen_world.py` - `GenWorld`, `build_gen_world`, `GenWorld.add_result`
- `experiments/tests/test_eval_rag_generation_cli.py` - 22 tests (the plan's 12 plus 10 more: contract, drift, yields, reason flag, router terminal, timings, Phase 13 pin, real-mode provider refusal, change-after-rows refusal, no-freeze refusal)
- `src/ai/wsi_ai/evaluation/rag_config.py` - `"no_trained_model": 2` in `EXIT_BY_CODE`
- `experiments/eval_rag.py` - the exit-2 line of the docstring table names `no_trained_model`

## Decisions Made

See `key-decisions` in the frontmatter. Two interpretations worth a second look by the user:

- **`--model-id` is required**, so "no registered trained model" means: the given id is unregistered, invalid, or registered only as a synthetic fixture without the flag. The plan lists the flag without brackets.
- **Parity covers every row's request that has no recorded result**, not only the ids written by this very invocation, so a run killed before its parity pass is still checked by the next one. Rerunning with nothing new rewrites `parity.json` with the same content.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] `no_trained_model` added to the shared error table**
- **Found during:** Task 2
- **Issue:** `EvalError` only accepts codes in `EXIT_BY_CODE`; `no_trained_model` (named by the plan and 17-23, "flagged") did not exist, and `rag_config.py` is outside the plan's `files_modified`.
- **Fix:** one entry `"no_trained_model": 2` (comment flags it as a 17-22 addition) and the matching word in the `eval_rag.py` docstring. The 17-08 tests iterate the table, so none pins its exact contents.
- **Files modified:** `src/ai/wsi_ai/evaluation/rag_config.py`, `experiments/eval_rag.py`
- **Verification:** `src/ai/tests/test_eval_rag_config.py` and the 17-09/17-11 `run_command` test pass.
- **Committed in:** `88a9c65`

**2. [Rule 2 - Missing critical] A different M1 selection after rows exist is refused**
- **Found during:** Task 2
- **Issue:** re-running `select-m1` with changed results would silently change the M1 behind rows that `retrieve` and `generate` already wrote, breaking the run's identity.
- **Fix:** if `m1_sources.json` differs from the new selection and `retrieval/` or `generation/` exists, the command exits 2 with `config_drift`; an identical selection is idempotent.
- **Files modified:** `experiments/eval_rag_cmds/generation.py`
- **Verification:** `test_select_m1_refuses_to_change_records_after_rows_exist`
- **Committed in:** `88a9c65`

**3. [Plan instruction - Phase 13 latent bug] Empty-retrieval follow-ups are recorded, not fixed**
- **Found during:** Task 1 (the first multi-condition run exited 6 on the first R2 follow-up) and handled in Task 3
- **Issue:** `pipeline._empty_grounded()` builds a follow-up `GroundedInput` without a question block, so `run_generation(kind="followup")` with empty retrieval raises `pydantic.ValidationError` instead of rendering the `insufficient_evidence` fallback. On the synthetic world R2 (kg_only) hits it for 7 of 8 follow-ups (the eighth is routed to a template); the insight items render the fallback correctly.
- **Fix:** Phase 13 code is not edited. `generate` recognises exactly that error (type and the text "followup requires a question block"), writes a row with `outcome: error`, `outcome_detail: phase13_empty_grounded_followup`, `request_id: null`, closes the dangling `running` audit row through `AuditStore.finish_orphaned(job_id=out_id, ...)`, counts it in `counts.<cond>.errors` and `error_reasons` (stdout and `generation/meta.json`) and continues. Any other `ValidationError` still propagates.
- **Pin:** `test_generate_records_phase13_empty_followup_failure` accepts either the recorded error row or a rendered `fallback` / `insufficient_evidence` row, so it keeps passing once Phase 13 is fixed; the module docstring names the entry to remove then.
- **Files modified:** `experiments/eval_rag_cmds/generation.py`, `experiments/tests/test_eval_rag_generation_cli.py`
- **Committed in:** `346f27f` (test), `c24742e` (code)

**4. [Rule 1 - Interpretation of F-04] TTFT source**
- **Found during:** Task 3
- **Issue:** the plan takes the TTFT from the `on_stage` timestamps (`loading_model` until the first `generating`) cross-checked with the audit's `first_chunk_ms`. The pipeline emits `generating` only after `provider.chat` returned, so that interval is the whole first chat call, not the time to the first token.
- **Fix:** `timings.ttft_ms` is the audit's attempt-0 `first_chunk_ms` (F-04); the stage interval is kept as `timings.ttft_stage_ms` (one field beyond the plan's five) and `generation/meta.json` carries `ttft_check` (rows where `first_chunk_ms` exceeds the stage interval by more than 5 ms must be zero for a real provider).
- **Files modified:** `experiments/eval_rag_cmds/generation.py`
- **Committed in:** `c24742e`

### Interpretations, not deviations

- The plan's stale lines are honoured as the orchestrator said: no real `result.json` exists on this host, so every test uses `gen_world` results; the `PriorityYielder` exists and is used through `eval_pass` (a test injects a recording yielder).
- `gen_world` rewrites the RAG world's label CSV into the cohort layout (`class_label`; `train`, `val`, `test`) because the RAG world's CSV uses `label` and `dev`/`test`; the real CSV was only read for its header.
- `allow_fixture_evidence` is `False` on every request, as the plan says. In a dry run the synthetic corpus still builds because Phase 13's `build_grounded_input` admits fixture evidence under `allow_fake_llm` (`grounding.py`, `fixture_found and not (allow_fixture_evidence or allow_fake_llm)`); a real run on a fixture index would be refused per `TestDoubleRefusedError` and aborts with `synthetic_refused`.
- Failures that say nothing about an item abort with their D-11 code instead of becoming rows: `LLMUnavailableError` (`llm_unavailable`), `LLMModelMissingError` (`llm_model_missing`), `SyntheticModelRefusedError` and `TestDoubleRefusedError` (`synthetic_refused`), `R0PromptError` (`internal`). Item-specific `GenerationError`s (timeout, grounding, unknown task) are recorded with their `error_code`. An errored row counts as done on a rerun; a transient failure that aborts leaves the item unwritten.
- The plan's `test_generate_resumable_skips_done_items` simulates the kill by truncating `outputs.jsonl` to two rows and deleting `parity.json` (the state after a kill before the parity pass), not by sending a signal, to avoid a polling or timing test.

---

**Total deviations:** 4 (1 Rule 3, 1 Rule 2, 1 Rule 1 interpretation, 1 plan-directed handling of the Phase 13 bug)
**Impact on plan:** none on the plan's goal; the shared error table gained one code and no Phase 13 code changed.

## Issues Encountered

- **Run ids have minute resolution**, so two runs of the same config in one test need separate runs directories; the first draft of the select-m1 tests failed for that reason and was fixed before the RED commit.
- **Open issue for the user (Phase 13):** until `_empty_grounded()` carries a question block, R2 follow-up rows with empty retrieval are `error` rows, and the generation metrics must count them (or the Phase 13 gap fix must land before the real dev campaign). Persist to `deferred-items.md` if not already there.
- A passing-at-RED note for the TDD gate: `test_m1_sources_accepted_by_retrieve` (contract pin), `test_generate_yields_at_every_item_boundary`, `test_memory_guard_exit_5` (both rely on `eval_pass`, already in the tracer), `test_generate_requests_never_set_fixture_or_fake_flags_in_real_mode` and `test_real_mode_refuses_a_test_double_provider` passed before their feature commits; each RED commit still had failing tests for the new behaviour.

## Known Stubs

None. No placeholder, hardcoded-empty data path or unwired component in the files of this plan, so nothing was appended to `.planning/WINDOWS.md`. The `gen_world` weights file is a labelled test placeholder that is never loaded.

## Threat Model Coverage

| Threat | Mitigation | Evidence |
|---|---|---|
| T-17-22-01 FakeProvider in a real campaign | FakeProvider only when `ctx.dry_run`; a real run asserts `OllamaProvider`; the environment's synthetic switch refuses a real command | `test_real_mode_refuses_a_test_double_provider`, `test_generate_requests_never_set_fixture_or_fake_flags_in_real_mode` |
| T-17-22-02 test-split slide as M1 | development-slide candidates only; `assert_not_test_slide` on explicit slides | `test_select_m1_refuses_test_partition_slide` |
| T-17-22-03 `inf_`/`slide_` ids in tracked files | ids only in `<run>/m1_sources.json`; manifest holds the sha256 and provenance | `test_m1_sources_written_to_run_dir_not_config` |
| T-17-22-04 production audit written | run-local `AuditStore`, `assistant_dir` inside the run; production-store snapshot guard | `test_generate_writes_rag_eval_output_records_and_answers`, `test_eval_store_guard.py` |
| T-17-22-05 stale-pipeline M1 results | `pipeline_version == INFERENCE_PIPELINE_VERSION`; skipped and counted | `test_select_m1_requires_current_pipeline_version` |

## Threat Flags

None. The commands read the run directory, the local index and the model registry and write only under the run directory (and the tmp test lock in tests).

## User Setup Required

None for this plan. The real campaign still needs user action 9 (a registered trained model with completed development-slide results, live Ollama with the pinned digest, the real index) and the Phase 13 fix or acceptance of the `phase13_empty_grounded_followup` rows.

## Verification

- `experiments/tests/test_eval_rag_generation_cli.py`: 22 tests; the file with `test_eval_store_guard.py` and `test_assistant_isolation.py`: 28 passed, 0 failed, 0 skipped (junit totals).
- `experiments/tests/test_eval_rag_retrieval_cli.py` (17-11, shared `rag_world` and m1-sources contract): 39 passed, 0 failed.
- Cross-phase guards after Task 1 and again at the end: `src/ai` import and boundary guards 46 passed; `src/ai/tests/test_eval_rag_config.py` passes with the new error code.
- `ruff check` clean on `generation.py`, the test file, `gen_world.py`, `rag_config.py` and `eval_rag.py`.
- Not run by this executor (the orchestrator's post-wave gate owns them): the full `src/ai`, backend and experiments suites. Real Ollama, a real trained M1 and the real index were not exercised.
- `git diff --name-only 4cf9b45..HEAD` shows no change to `STATE.md`, `ROADMAP.md`, `REQUIREMENTS.md`, Phase 13 code, the two download-touched files or `data/`.

## Next Phase Readiness

- Ready for the 17-02 style dev campaign steps that consume `generation/<cond>/outputs.jsonl` (17-23 reports, 17-24 and later scorers) and for 17-42 (`generate --split test` after the joint freeze, sharing the retrieval access).
- Concerns: the Phase 13 empty-retrieval follow-up failure (above); the stage-based TTFT cannot be a first-token time with the current pipeline hook placement.

## Post-wave follow-up (Wave 4 fix)

Cross-plan gap found by the Wave 4 review (coverage D7): 17-28's provenance audit (D-41) reads `<run>/generation/<cond>/evidence/<out_id>.json` for every cite of every R1-R3 output, but `generate` wrote only the answer file, so every output of a real run would have failed the audit with `evidence_unavailable`. Fixed by `test(17-22)` `4609b91` (RED) and `fix(17-22)` `c77b4e0` (GREEN); no Phase 12/13 code and no `provenance_audit.py` contract was changed.

- **New run-dir file:** `generation/<cond>/evidence/<out_id>.json` for R1-R3, written by Phase 12's `write_evidence_json` from the outcome's `evidence_packs` (as received, request order), at the path of `provenance_audit.default_evidence_path` (imported inside `cmd_generate`, so the two plans cannot drift). It is written before the answer file and the output row. The `rag-eval-output/1.0` row and the schema version are unchanged (the sha256 is not added to the row; it is recomputable from the file).
- **Cache hit:** `generate` passes `cache=None` to `run_generation`, so a Phase 13 cache hit (empty `evidence_packs`) cannot occur; pinned by a static test. Should an outcome ever carry no packs, `_write_turn_evidence` writes nothing (never an empty file), so any cite of that answer fails the audit closed.
- **R0:** no retrieval, no evidence directory; the audit skips R0 (`NO_EVIDENCE_CONDITIONS`).
- **router_terminal rows:** no retrieval, `evidence_packs` is empty, no file; the answers carry no chunk cites, so the audit counts none.
- **Error rows** (including `phase13_empty_grounded_followup`): no answer path, no file; `collect_run_citations` skips them (they are counted in the summary, not passed by the audit).
- **Resume:** a recorded row is skipped before anything is written, so an existing evidence file keeps its bytes and a row whose file is missing (a run made before this fix) is not regenerated: the audit reports `evidence_unavailable` (fail closed). A crash between the evidence write and the row append re-runs that item and rewrites both its files consistently.
- **Tests** (`experiments/tests/test_eval_rag_generation_cli.py`, 6 new): end-to-end select-m1, generate, audit with zero C1-C3 errors; a deleted evidence file gives `evidence_unavailable` for exactly that output; R0, router_terminal and error rows get no file; no empty file; `cache=None`; resume bytes and fail-closed resume.

## TDD Gate Compliance

Tasks 2 and 3 each have a `test(17-22)` commit followed by a `feat(17-22)` commit (`29707f6` then `88a9c65`; `346f27f` then `c24742e`); no refactor commit was needed. Task 1 is a tracer (a `feat` commit with its two tests).

## Self-Check: PASSED

- Files: `experiments/eval_rag_cmds/generation.py`, `src/ai/wsi_ai/evaluation/testing/gen_world.py` and `experiments/tests/test_eval_rag_generation_cli.py` exist.
- Commits `1ad35ce`, `29707f6`, `88a9c65`, `346f27f`, `c24742e` and `e2654c5` are in `git log`.
- `OUTPUT_SCHEMA`, `build_request`, `cmd_select_m1` and `cmd_generate` are defined in `generation.py`; it calls `run_generation(` and `run_parity`.

---
*Phase: 17-rag-safety-systems-evaluation*
*Completed: 2026-10-26*
