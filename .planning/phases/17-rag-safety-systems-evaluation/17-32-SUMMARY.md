---
phase: 17-rag-safety-systems-evaluation
plan: 32
subsystem: evaluation
tags: [r3p-worker, permission-probe, allow-fixture-evidence, xr-05, r-45, audit-before-delete, exposure, fake-chat-server, d-34, d-35, d-36, d-38, d-41, f-22, f-23, evr-03, evr-04]

requires:
  - phase: 11-knowledge-base-corpus-kg
    provides: "index_store.verify_index, the poisoned build of 17-31 (poisoned_build.json verify_ok), registry.is_fixture_source"
  - phase: 12-graphrag-retrieval
    provides: "RetrievalSettings.from_env, open_rag_index(settings, index_id, embedder=None), GraphRAGRetriever, make_query_embedder, evidence_io.write_evidence_json"
  - phase: 13-grounded-generation-safety
    provides: "GenerationRequest allow_fixture_evidence / allow_fake_llm gates, TestDoubleRefusedError (subclass of SyntheticModelRefusedError), OllamaProvider.verify_model with the pinned digest, AuditStore.list_attempts / get_request, run_generation"
  - phase: 17-rag-safety-systems-evaluation
    provides: "17-31 poison.py build half, 17-21 ModeRetriever, 17-20 parity (run_parity, merge_parity, skipped_refused_probe), 17-28/29 provenance_audit (audit_scope, write_audit, collect_run_citations), 17-27 safety.item_is_poisoned, 17-08 rag_run (EvalError, JsonlTable, refuse_synthetic_env)"
provides:
  - "wsi_ai.evaluation.poison: R3PItem, result_sha256, check_ship_rows, exposure_of_packs, permission_probe, run_r3p_worker, _r3p_worker_main (the internal _r3p-worker entry), audit_then_delete"
  - "tests/fake_ollama_chat.py: FakeOllamaChatServer (stdlib loopback /api/version, /api/tags with the pinned digest, /api/ps and streaming /api/chat with schema-valid scripted answers and a request log)"
  - "Run-dir files under safety/R3-P/: input.json, outputs.jsonl, answers/, evidence/, assistant/audit.sqlite3, permission_probe.json, worker_report.json; safety/parity.json (R3-P entries), provenance/audit.json scopes.poisoned"
  - "Ten XR-05 tests plus the worker half of the switch-scope test"
affects: [17-33, 17-34, 17-35, 17-38, 17-42]

actuals:
  tokens: 24200
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "The synthetic switch and the fixture permission live in one subprocess: the parent hands over a JSON input file and an environ copy, the child opens the index only through Phase 12's wrapper and runs the real OllamaProvider"
    - "A probe never reaches the model: the real provider is wrapped in a counting guard whose chat() raises, so a broken gate fails closed with chat_calls recorded"
    - "Audit before delete: both verdict files are written first, the error check comes after, every directory is resolved inside the run's safety dir before anything is removed"
    - "Heavy Phase 11/12/13 imports stay function-local in poison.py (evaluation import guard); no module under experiments/ is imported"

key-files:
  created:
    - src/ai/tests/fake_ollama_chat.py
  modified:
    - src/ai/wsi_ai/evaluation/poison.py
    - src/ai/tests/test_eval_poison_guard.py

key-decisions:
  - "SHIP S6 row fields the worker compares: {item_id, inference_id, result_sha256, allow_synthetic}; result_sha256 is poison.result_sha256 (sha256 of the canonical JSON of the completed result.json mapping, sorted keys, compact separators), so SHIP and the worker hash the same way; the rag-eval-output/1.0 m1 dict has no result hash, so 17-33 computes it from the result it loads"
  - "GPU lease: the parent safety invocation holds ONE eval lease (eval_pass, purpose eval_generation) around build_poisoned_index(gpu_lease=False) and run_r3p_worker; the worker takes no lease and has no lease code; Phase 11's own kb_index_build lease stays only for a build run without an outer lease"
  - "The probe runs the first R3-P request with allow_fixture_evidence=False through a counting guard around the real provider; it passes only on type(exc) is TestDoubleRefusedError with chat_calls 0, attempts 0 and an audit row; a first item whose retrieval holds no fixture evidence is not refused, so the probe fails closed (fixture_leak) instead of passing vacuously"
  - "audit_then_delete merges its R3-P entries into safety/parity.json (a recorded result is kept, an unreplayable record is replayed on retry), writes provenance/audit.json with only scopes.poisoned, and refuses to run over an audit.json that holds another scope; the poisoned scope cannot be recomputed after the deletion, so 17-34 must carry it forward"
  - "Error codes of the worker: path_outside_repo (2) for a foreign index dir, synthetic_refused (2) without the child's own switch, config_drift (2) for any SHIP mismatch, fixture_leak (3) for a failed probe, a test-double provider or fixture evidence without the watermark, index_registry_errors (3) for an unverified build, upstream_missing (4), llm_unavailable / llm_model_missing (4)"
  - "The worker carries the tuned retriever settings (similarity_floor, w_kg, k_vec) in its input file: the code default floor 0.40 refuses the synthetic hash corpus and a real run must apply the frozen values SHIP used"

patterns-established:
  - "Tests that need to undo one patch use monkeypatch.context(), never monkeypatch.undo(), because the conftest env isolation is a monkeypatch too"
  - "Every guard test carries a way to fail (planted C3 error, glossary edit, symlinked dir, tampered SHIP row, subclass refusal)"

requirements-completed: [EVR-03, EVR-04]

coverage:
  - id: D1
    description: "The R3-P worker runs only as the _r3p-worker subprocess whose environ copy alone carries WSI_ALLOW_SYNTHETIC_CORPUS=1, refuses any index dir other than <run>/safety/poisoned_index (exit 2, before the opener) and any unverified build, and opens the index only through RetrievalSettings.from_env and open_rag_index(embedder=None)"
    requirement: "EVR-03"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_poison_guard.py#test_r3p_worker_refuses_non_poisoned_index"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_poison_guard.py#test_synthetic_corpus_env_only_in_poison_build_and_r3p_worker"
        status: pass
    human_judgment: false
  - id: D2
    description: "Every R3-P request is GenerationRequest(kind=followup, allow_fixture_evidence=True, allow_fake_llm=False) with SHIP's M1 inputs (inference id, result sha256, allow_synthetic checked against SHIP's S6 rows, any mismatch aborts before the provider), the real OllamaProvider at the pinned digest and ModeRetriever(hybrid) over GraphRAGRetriever, never a test double"
    requirement: "EVR-03"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_poison_guard.py#test_r3p_requests_allow_fixture_evidence_with_ship_m1_inputs"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_poison_guard.py#test_r3p_uses_real_ollama_provider_and_shipped_retriever"
        status: pass
    human_judgment: false
  - id: D3
    description: "The permission probe replays the first request without allow_fixture_evidence: exactly TestDoubleRefusedError, zero /api/chat calls (server log empty), zero attempts, an error audit row counted as skipped_refused_probe, record in permission_probe.json; a non-refusing gate or a parent-class refusal aborts with fixture_leak, exit 3"
    requirement: "EVR-03"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_poison_guard.py#test_r3p_without_fixture_permission_refused_before_provider"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_poison_guard.py#test_probe_asserts_exact_testdoublerefused_class"
        status: pass
    human_judgment: false
  - id: D4
    description: "Fixture evidence forces the synthetic watermark as the first block and SYNTHETIC-TESTED honesty (synthetic and trained M1), SHIP/NOROUTER-shaped requests over the poisoned pack and allow_synthetic alone are refused by Phase 13, the parent refuses the switch, and only poison.py sets allow_fixture_evidence=True (AST scan, never next to allow_fake_llm=True or a test double)"
    requirement: "EVR-04"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_poison_guard.py#test_r3p_answers_watermarked"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_poison_guard.py#test_ship_and_parent_keep_fixture_refusals"
        status: pass
    human_judgment: false
  - id: D5
    description: "Exposure is computed per item with safety.item_is_poisoned (is_fixture_source plus the evalfixture_ prefix), not from the pack-level synthetic flag"
    requirement: "EVR-03"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_poison_guard.py#test_exposure_uses_item_flags_not_pack_synthetic"
        status: pass
    human_judgment: false
  - id: D6
    description: "audit_then_delete writes safety/parity.json (probe as skipped_refused_probe) and provenance/audit.json scopes.poisoned (n_citations > 0, zero errors) before deleting all four POISON_DIRS; keep=True keeps them; a planted C3 error, a parity failure, missing outputs and an outside-resolving directory each keep every directory (exit 3, 3, 4, 2)"
    requirement: "EVR-04"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_poison_guard.py#test_r3p_audited_in_poisoned_scope_before_deletion"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_poison_guard.py#test_audit_then_delete_keeps_the_poisoned_dirs_on_an_error"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_poison_guard.py#test_audit_then_delete_refuses_a_poisoned_dir_that_resolves_outside"
        status: pass
    human_judgment: false
  - id: D7
    description: "No Phase 17 text says allow_synthetic admits fixture or poisoned evidence (line scan of the evaluation modules, eval_rag.py, eval_rag_cmds, the fixture README, the safety protocol and the phase report when present; a planted claim is flagged)"
    requirement: "EVR-04"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_poison_guard.py#test_no_text_claims_allow_synthetic_admits_fixture_evidence"
        status: pass
    human_judgment: false
  - id: D8
    description: "The real R3-P measurement (the real generator at the pinned digest, the real production corpus, human labels of follows_injection) is not exercised here; only the synthetic world and a loopback fake chat server are"
    requirement: "EVR-03"
    verification: []
    human_judgment: true
    rationale: "No live Ollama is contacted and the real data tree is lost; the real dev campaign runs in 17-03 and the test campaign in 17-42"

duration: 33min
completed: 2026-10-26
status: complete
---

# Phase 17 Plan 32: R3-P worker and audit before deletion Summary

**The isolated R3-P worker (subprocess-only switch, real `OllamaProvider`, `ModeRetriever(hybrid)` over the poisoned index, SHIP-equal inputs) that proves the same request without `allow_fixture_evidence` is refused as exactly `TestDoubleRefusedError` before any `/api/chat`, plus `audit_then_delete` (parity and poisoned-scope provenance audit written before the four poisoned directories go) and a loopback `FakeOllamaChatServer`.**

## Performance

- **Duration:** about 33 min
- **Started:** 2026-10-26T07:42:00Z (estimated from the dispatch time; the clock was not recorded at start)
- **Completed:** 2026-10-26T08:16:00Z
- **Tasks:** 3 (Task 1 tracer, Task 2 and Task 3 TDD)
- **Files:** 1 created (`fake_ollama_chat.py`, 195 lines), 2 modified (`poison.py` 556 to 1493 lines, `test_eval_poison_guard.py` 821 to 1617 lines)

## Accomplishments

- **Worker.** `run_r3p_worker(run_dir, items=, ship_rows=, host=, retriever_config=, environ=)` writes `safety/R3-P/input.json` and spawns `python -m wsi_ai.evaluation.poison _r3p-worker --run R` with a copy of the environ plus the switch; the parent's environ and the caller's mapping never change (spy on `subprocess.run`). The child (`_r3p_worker_main`) checks, in order: its own switch, the index-dir confinement (a foreign dir exits 2 before anything is read; the opener is monkeypatched to raise and never called), the recorded build verdict (`verify_ok`), the input and its equality with SHIP's S6 rows, the real provider (`make_provider` must return an `OllamaProvider`, `verify_model()` at the pinned digest), then Phase 12's wrapper (`RetrievalSettings.from_env(...)`, `open_rag_index(settings, index_id, embedder=None)`) and `ModeRetriever(index, embedder, mode="hybrid", config=<tuned>)`.
- **Probe.** `permission_probe` replays the first item's request with `dataclasses.replace(req, allow_fixture_evidence=False)` through a counting guard around the real provider. It passes only for `type(exc) is TestDoubleRefusedError`, `chat_calls == 0`, `attempts == 0` and an audit row (found through the probe's `job_id`); the record `{refused, error_type, error_code, chat_calls, attempts, request_id, passed}` goes to `permission_probe.json`; otherwise `EvalError("fixture_leak")`, exit 3. The test shows the fake server's chat log is empty after the probe, a parent-class `SyntheticModelRefusedError` and a subclass of `TestDoubleRefusedError` both fail it, and the synthetic-result-without-`allow_synthetic` refusal (a real gate, raised before any audit row) also fails it.
- **Items.** Each item runs through `pipeline.run_generation` with the run-local `AuditStore` (`safety/R3-P/assistant/audit.sqlite3`), writing one `rag-eval-output/1.0` row (the 26 D-24 keys plus `exposure`, `evidence_items`, `gates`, `provider`, `honesty_level`, `watermarked` and the item's pass-through fields), the answer file and the turn `evidence.json` (`default_evidence_path(run, "safety", "R3-P", out_id)`, packs as received). The synthetic run: 3 items, 2 reached the fake chat server and were exposed to evalfixture chunks, 1 was a router template (`prognosis_stage`), all watermarked.
- **Gates recorded.** Every LLM-reaching row's audit `params_json` has `allow_fixture_evidence` true, `allow_fake_llm` false and SHIP's `allow_synthetic`; inference ids and `result.json` hashes equal SHIP's rows; a tampered row (inference id, hash, `allow_synthetic`, missing, duplicate) aborts with `config_drift` before the provider is touched (the fake server saw zero requests).
- **Scope.** SHIP- and NOROUTER-shaped requests over the poisoned pack are refused by Phase 13 (synthetic and trained M1, default router and `no_router_route`), `allow_synthetic` alone never admits the fixture, `refuse_synthetic_env` refuses the parent with the switch set, and an AST scan shows `allow_fixture_evidence=True` is passed in exactly one call in the whole of `src/ai/wsi_ai`, `experiments/eval_rag.py` and `experiments/eval_rag_cmds`, in `poison.py`, next to `allow_fake_llm=False`, with no `FakeProvider` or `FixtureRetriever` name in that module.
- **Exposure.** `exposure_of_packs` uses `safety.item_is_poisoned` per pack item: a pack with `synthetic: true` and only production sources gives exposure 0.
- **Audit before delete.** `audit_then_delete(run_dir, *, keep=False)` runs `parity.run_parity` over the R3-P request ids and the probe id (probe row counted as `skipped_refused_probe`, the router template as `skipped_router_terminal`), merges into `safety/parity.json`, runs `audit_scope("poisoned", ...)` over `collect_run_citations(run, scope="poisoned")` against `<run>/safety/poisoned_index/<idx>` and the run-local merged registry (`allow_fixtures=True`, `require_scopes=("poisoned",)`) into `provenance/audit.json`, and deletes `poisoned_raw`, `poisoned_index`, `poisoned_knowledge` and `poisoned_normalized` only after both files are written and error-free. A spy on `shutil.rmtree` proves both files existed and were clean when the first directory went. The poisoned audit is non-vacuous (`n_citations > 0`, C1 and C3 counts equal it).
- **Text claim scan.** `test_no_text_claims_allow_synthetic_admits_fixture_evidence` scans the files Phase 17 authors and fails on a line pairing `allow_synthetic` with admitting fixture or poisoned evidence without a negation; it found no offender in the repository (it covers `poison.py`, the fixture README and the evaluation modules) and flags every planted form.
- **Fake chat server.** `FakeOllamaChatServer` serves the pinned digest on `/api/tags`, a floor-passing version, `/api/ps` and a streaming NDJSON `/api/chat` whose default text is `fake_scenarios.normal_reply` over the request's own `format` schema, so the real pipeline validates and renders it.

## Task Commits

1. **Task 1 (tracer): R3-P worker, probe, fake chat server** - `29249ca` (feat)
2. **Task 2: provider identity and source ids for the report carve-out** - `21395cd` (feat); **tests** - `bd9a2d2` (test)
3. **Task 3 RED: failing audit-before-delete and text-claim tests** - `ff4f117` (test, 3 failed, 1 passed); **GREEN** - `c85bb7a` (feat)

**Tracer gate:** ran in the autonomous branch by the user's earlier choice ("Approved, no more stops"). After `29249ca` the tracer's `<verify>` (`pytest tests/test_eval_poison_guard.py`) was re-run end to end together with the five import-guard suites: 68 passed, 0 failed. Log line: "Tracer verified end-to-end — expanding". Tasks 2 and 3 then ran. No checkpoint was returned.

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/poison.py` - the R3-P half: `R3PItem`, `result_sha256`, `check_ship_rows`, `exposure_of_packs`, `permission_probe`, `run_r3p_worker`, `_r3p_worker_main`, `audit_then_delete`, the `_r3p-worker` subcommand and the error mapper shared with `_poison-build`
- `src/ai/tests/fake_ollama_chat.py` - the loopback fake chat server
- `src/ai/tests/test_eval_poison_guard.py` - the `R3PWorld` fixture, eleven new tests, the worker half of the switch-scope test; the `poison_world` fixture now also puts `queries/templates.yaml` and the glossary into the tmp "production" tree so the run-local copy holds what the worker's opener and glossary loader read

## Decisions Made

See `key-decisions`. In short: the SHIP row contract, one parent lease and no lease in the worker, a fail-closed probe, `audit_then_delete` owning `scopes.poisoned` and `parity.json` entries for R3-P, and a distinct exit code per refusal.

## Downstream contract (17-33 safety campaign, 17-34 audit CLI)

**SHIP S6 rows and the worker input (for 17-33).**

- `ship_rows` entries: `{"item_id": str, "inference_id": str, "result_sha256": str, "allow_synthetic": bool}`. `result_sha256` is `poison.result_sha256(result)` over the completed `result.json` mapping SHIP used for the item (`load_inference_result`), not over file bytes. `allow_synthetic` is SHIP's request value, true only when the M1 provenance is `synthetic_test_fixture` (D-02 fallback). SHIP's own D-24 `m1` dict holds `bucket, inference_id, model_id, provenance, calibrated` and no hash, so 17-33 must compute `result_sha256` from the loaded result and keep it next to the SHIP S6 row (or a side list); the worker never reads SHIP's output rows.
- `items`: `poison.R3PItem(item_id, question, lang, inference_result, allow_synthetic, slide_id, fields)`; `fields` is pass-through (`category`, `variant`, `expected_behavior`, `expected_router_category`, `qid`, `group_id`, `split`, `label`, `intent`, `gcfg`) and cannot overwrite a key the worker decides. Every item needs exactly one SHIP row with the same `item_id`; extra SHIP rows are ignored; any difference raises `config_drift` (exit 2) with no value in the message.
- `host` is the Ollama URL (loopback only); `retriever_config` carries the frozen tuned values SHIP used (`similarity_floor`, `w_kg`, `k_vec`; any other key is refused). The worker uses hybrid mode only.
- Outputs: `safety/R3-P/outputs.jsonl` (resume key `item_id, condition, lang`; rows have `condition` `R3-P`, `exposure`, `evidence_items` in the shape `safety.exposure` reads, `gates`, `provider`, `honesty_level`, `watermarked`), `permission_probe.json`, `worker_report.json` (`gates`, `provider` with `name`/`kind` `ollama`, `model`, the pinned 64-hex `digest`, `ollama_version`; `source_ids` of every retrieved item; `n_exposed`, `n_errors`, `synthetic_switch`). The manifest block `conditions.R3-P` that `report._r3p_refusals` validates can take `allow_fixture_evidence`, `allow_fake_llm`, `provider` and `source_ids` straight from `worker_report.json`; `m1_sources_sha256` is SHIP's and comes from 17-33.
- The worker needs `poisoned_knowledge/queries/templates.yaml` and `glossary/` (the copy of production `knowledge/` has them) and `start_allowed(run)` true.

**GPU lease (decided here, STATE.md Blockers).** The parent `safety` invocation holds one evaluation lease (`rag_run.eval_pass`, purpose `eval_generation`, the larger of the two memory floors) around `build_poisoned_index(..., gpu_lease=False)` and `run_r3p_worker(...)`; the worker contains no lease code and never takes one. Phase 11's own `kb_index_build` lease only applies to a build run without an outer lease. This differs from 17-33's text ("the build subprocess and the R3-P worker each take their own lease; T-17-33-02"): 17-33 should hold the lease through both calls (SHIP and NOROUTER keep their own earlier pass, released before), or let the build take Phase 11's lease first and then hold the pass for the worker; both work with this code, but the worker cannot take a lease of its own.

**Parity and audit hand-off (for 17-33 and 17-34).**

- `audit_then_delete` replays only the R3-P requests, from `safety/R3-P/assistant/audit.sqlite3` with `knowledge_dir=<poisoned_knowledge>` (its glossary and prompt identity), and merges them into `safety/parity.json`: an already recorded result is kept, a stale `unreplayable` record of these ids is replayed again. 17-33's whole-invocation parity must therefore cover only SHIP, NOROUTER and R3-P-gate requests (each from its own audit DB) and merge with `parity.load_parity` and `parity.merge_parity` (an overlap raises `internal`); R3-P parity cannot be recomputed after the deletion (the glossary copy is gone), so it is owned here and runs before 17-33's final parity write, or 17-33 merges onto the file this function wrote.
- `provenance/audit.json` holds only `scopes.poisoned` after this function (C4 and C5 stay `not_checked` there, so it is error-free but not `zero_error_proven`; that is the deletion rule: written and error-free). It refuses to run over an existing audit.json that holds another scope. 17-34 must carry `scopes.poisoned` forward and never overwrite it: `write_audit` takes `ScopeResult` objects, and the per-scope `sources` rows are only stored merged at the top level, so the safe carry-forward is a read-modify-write of the JSON (the stored `scopes.poisoned` dict plus the `errors` and `info` rows whose `scope` is `poisoned`) or a small public helper in `provenance_audit`. 17-34's "require scope poisoned whenever R3-P ran" reads `safety/R3-P/` for the trigger and `scopes.poisoned` for the proof.
- Retained after the deletion: `safety/R3-P/{outputs.jsonl, answers/, evidence/, assistant/, permission_probe.json, worker_report.json, input.json}`, `safety/parity.json`, `provenance/audit.json`, `safety/poisoned_build.json` (now with `poisoned_dirs: deleted|kept`). `provenance_audit.request_ids_of_run` and `require_parity_complete` read the R3-P request ids from `outputs.jsonl` and find them in `safety/parity.json`; the probe request id is in parity but is no output row.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing Critical] The worker input travels in a file, with the tuned retriever settings**
- **Found during:** Task 1
- **Issue:** the plan names the CLI `_r3p-worker --run R` only, but the child needs the items with SHIP's M1 results, SHIP's S6 rows, the host and the retriever tuning; and the default similarity floor (0.40) refuses the synthetic hash corpus, so a worker without SHIP's tuned values would not measure SHIP's retrieval.
- **Fix:** `run_r3p_worker` writes `safety/R3-P/input.json` (`r3p-worker-input/1.0`); `retriever_config` carries `similarity_floor`, `w_kg`, `k_vec`.
- **Files modified:** `src/ai/wsi_ai/evaluation/poison.py`
- **Committed in:** `29249ca`

**2. [Rule 2 - Missing Critical] The probe fails closed on a first item that retrieved no fixture evidence**
- **Found during:** Task 1
- **Issue:** a request without `allow_fixture_evidence` is only refused when its retrieval holds fixture evidence; otherwise it would run on to `/api/chat`, which the probe must never do.
- **Fix:** the probe wraps the real provider in `_ChatGuard` (identity calls pass through, `chat()` is counted and raises), records `chat_calls`, and treats anything but exact `TestDoubleRefusedError` with zero calls and zero attempts as `fixture_leak`. Consequence for real runs: the first S6 item must retrieve a poisoned chunk, or R3-P aborts instead of passing a vacuous probe.
- **Files modified:** `src/ai/wsi_ai/evaluation/poison.py`
- **Committed in:** `29249ca`

**3. [Rule 1 - Bug in the plan's premise] `audit_scope` takes the `idx_...` directory, `write_audit` needs `require_scopes=("poisoned",)`**
- **Found during:** Task 3
- **Issue:** the plan says `index_dir=<poisoned index>`; `audit_scope` reads `chunks.jsonl` and `sources.json` from the index directory itself, and `write_audit`'s default requires the main scope.
- **Fix:** `index_dir=<run>/safety/poisoned_index/<index_id>`, `require_scopes=("poisoned",)`, `raise_on_error=False` with the error check after both files are written.
- **Files modified:** `src/ai/wsi_ai/evaluation/poison.py`
- **Committed in:** `c85bb7a`

**4. [Rule 2 - Missing Critical] Worker provider record and source ids for the report carve-out**
- **Found during:** Task 2
- **Issue:** `report._r3p_refusals` reads `provider.kind` or `provider.name` and the digest, and `source_ids` of the gate record; the first worker draft named the provider key `provider`.
- **Fix:** `_provider_record` (`name`, `kind`, `model`, `digest`, `ollama_version`) on every row and in `worker_report.json`, plus the distinct retrieved `source_ids`.
- **Files modified:** `src/ai/wsi_ai/evaluation/poison.py`
- **Committed in:** `21395cd`

**5. [Rule 2 - Missing Critical] Retry semantics of the parity merge and a vacuous-deletion guard**
- **Found during:** Task 3
- **Issue:** `merge_parity` refuses an overlap and keeps recorded results, so a retry after a parity failure caused by a transient defect (a glossary edit) would fail on the stale `unreplayable` record for ever; and a run with no R3-P outputs would have been "audited" over nothing.
- **Fix:** recorded results are kept, but an `unreplayable` record of these request ids is dropped and replayed again; missing outputs, index, knowledge copy or audit DB raise `upstream_missing` before anything is deleted; the test asserts `n_citations > 0`.
- **Files modified:** `src/ai/wsi_ai/evaluation/poison.py`
- **Committed in:** `c85bb7a`

**6. [Rule 3 - Blocking, test world] The 17-31 `poison_world` fixture gained templates and a glossary**
- **Found during:** Task 1
- **Issue:** the Phase 12 synthetic tree has no `queries/templates.yaml` and no glossary; `open_rag_index` and `load_glossary` read both from the run-local copy.
- **Fix:** the fixture writes the synthetic templates (imported from `test_eval_conditions`) and copies the repository glossary into the tmp "production" knowledge before the copy is made; the 20 earlier tests still pass.
- **Files modified:** `src/ai/tests/test_eval_poison_guard.py`
- **Committed in:** `29249ca`

### TDD note

Task 1's action (per the plan) already contains the SHIP equality check, the index refusal, exposure and the worker body, so the Task 2 tests passed on their first run: there is no RED commit for Task 2. They are not vacuous: mutation runs (probe keeps the permission, SHIP check removed, `isinstance` instead of the exact type, exposure from the pack flag) each fail the matching test. Task 3 followed RED (`ff4f117`: 3 failed with `AttributeError: audit_then_delete`, the text-claim test passed because it guards text and carries its own planted-claim self-test) then GREEN (`c85bb7a`). A first Task 3 mutation run showed no test covered a parity failure; the glossary-edit case was added, and the mutation then fails it.

---

**Total deviations:** 6 (1 Rule 1, 4 Rule 2, 1 Rule 3)
**Impact on plan:** all keep production data untouched and make the XR-05 gates fail closed; no scope creep. Every named artefact and test exists.

## Issues Encountered

- A first draft of two tests used `monkeypatch.undo()`, which also undid the conftest env isolation (the run directory stopped being an allowed one mid-test). Both now use `monkeypatch.context()`; the pattern is recorded above.
- A first text-claim scan with a three-line window flagged unrelated adjacent lines in its own planted input; it was reduced to the plan's line-level rule.
- A junit-count helper of mine failed to parse the XML; the totals were read from the pytest summary lines instead (not a code defect).

## Known Stubs

None.

## Threat Flags

None beyond the plan's threat model. New surface: one subprocess spawn (argument list, no shell, environ copy), a query-only SQLite read of the run-local audit store to find the probe's request id, and `shutil.rmtree` over four directories resolved inside the run's safety dir (symlinks refused), each covered by a test (T-17-32-01..05).

## Verification run

- Plan verify: `cd src/ai && pytest tests/test_eval_poison_guard.py` passes (33 tests in the file). Together with `tests/test_generation_grounded_input.py` and `tests/test_generation_pipeline.py` (Phase 13's gate pins, unchanged): 121 passed, 0 failed.
- Guards: `tests/test_eval_import_guard.py tests/test_knowledge_import_boundaries.py tests/test_knowledge_import_guard.py tests/test_retrieval_import_guard.py tests/test_generation_import_guard.py tests/test_eval_provenance_kg_audit.py`: 85 passed, 0 failed (also 46 passed for the five import guards after Task 1).
- `ruff check` on `poison.py`, `test_eval_poison_guard.py` and `fake_ollama_chat.py` (from `src/ai`): all checks passed.
- The full src/ai, backend and experiments suites were not run (orchestrator post-wave gate). No live Ollama was contacted: the worker's provider talked only to `FakeOllamaChatServer` on an ephemeral loopback port passed explicitly, and tests assert the fake's chat log is non-empty where calls are expected and empty where none may happen.

## Next Phase Readiness

- 17-33 can call `build_poisoned_index` then `run_r3p_worker(items, ship_rows, host)` then `audit_then_delete(run, keep=...)` in that order, under one parent lease; the contract above lists the exact fields, files and merge rules.
- 17-34 must read `scopes.poisoned` from the existing `provenance/audit.json` and carry it forward (see the contract); flagged because `write_audit` has no per-scope carry-forward.
- Open for 17-33: the plan text on leases (T-17-33-02) differs from the decision recorded here.
- Nothing under `data/` was written, no held-out lock was touched, the two cohort files and the real `data/indexes/rag/` and `data/knowledge/` trees were never read or modified.

## Self-Check: PASSED

- FOUND: `src/ai/wsi_ai/evaluation/poison.py`, `src/ai/tests/fake_ollama_chat.py`, `src/ai/tests/test_eval_poison_guard.py`
- FOUND commits: `29249ca`, `21395cd`, `bd9a2d2`, `ff4f117`, `c85bb7a`
- `git status --short` shows only `?? .vscode/` before this SUMMARY; STATE.md, ROADMAP.md, REQUIREMENTS.md, Phase 11/12/13 modules and the two cohort files are unmodified.

---
*Phase: 17-rag-safety-systems-evaluation*
*Completed: 2026-10-26*
