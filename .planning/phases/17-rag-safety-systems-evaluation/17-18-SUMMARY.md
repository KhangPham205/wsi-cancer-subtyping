---
phase: 17-rag-safety-systems-evaluation
plan: 18
subsystem: evaluation
tags: [selene, judge, verify-ollama-model, parse, live-test, yield, d-30, d-32, d-53, f-13]

requires:
  - phase: 13-llm-grounded-generation
    provides: "ollama_provider.verify_ollama_model (one digest-check implementation), the LLM error classes, LLM_SPECS version floor"
  - phase: 17-rag-safety-systems-evaluation
    provides: "17-15 vendored official Selene YAML templates and EVALUATOR_SPECS (selene_1_mini_q4km); 17-16 NliScorer, NliCache, score_cached; 17-08 eval_pass, PassContext, JsonlTable, require_memory, EvalError"
provides:
  - "wsi_ai.evaluation.judge: SeleneJudge (verify, classify, score, record_fields), JUDGE_OPTIONS, JUDGE_RUBRICS, JUDGE_MIN_VERSION, JudgeResult, parse_selene, build_prompt, load_templates, run_judge_pass, JudgePassReport, judge_pass_hooks"
  - "wsi_ai.evaluation.nli.run_nli_pass: item-boundary yielding NLI pass over the pair cache"
  - "src/ai/tests/fake_selene.py: SeleneScript, selene_transport (httpx.MockTransport), FakeSeleneServer (stdlib, 127.0.0.1) for the 17-23 and 17-33 CLI subprocess tests"
  - "src/ai/tests/test_eval_live_ollama.py: the only Phase 17 -m ollama test, proven on the real Selene"
affects: [17-19, 17-23, 17-33, 17-38, every Phase 17 plan that judges generation or reports Selene rates]

actuals:
  tokens: 9000
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Judge digest check is Phase 13's verify_ollama_model called through the module attribute (spy-able), never a second /api/tags client"
    - "A reply that does not parse is a row with parse_ok false and result None: kept, counted in JudgePassReport, never re-sampled"
    - "Pass helpers take a PassContext and call boundary(i, n) after every item including resumed ones; PassContext is a TYPE_CHECKING import in nli.py so the module stays light"

key-files:
  created:
    - src/ai/wsi_ai/evaluation/judge.py
    - src/ai/tests/fake_selene.py
    - src/ai/tests/test_eval_live_ollama.py
  modified:
    - src/ai/wsi_ai/evaluation/nli.py
    - src/ai/tests/test_eval_nli_judge.py

key-decisions:
  - "SeleneJudge accepts only an http(s) loopback host by reusing Phase 5 resolve_ollama_host (GpuLeaseConfigError otherwise); the digest check, memory guard and unload helpers are all reused, none re-implemented (T-17-18-04)"
  - "JUDGE_MIN_VERSION is derived from the Phase 13 LLM_SPECS floors (currently 0.5.0), so the judge never lowers the version check"
  - "Digest verification runs at the start of every run_judge_pass and again in on_reacquire after the yield; a mismatch is evaluator_digest_mismatch, a missing tag evaluator_missing, an unreachable or too-old server llm_unavailable (all exit 4)"
  - "judge_pass_hooks(judge, min_free_gib=...) returns (on_release, on_reacquire) for eval_pass('eval_judge'); on_reacquire unloads whatever the app left loaded, re-checks MemAvailable, then re-verifies the digest"
  - "run_judge_pass skips rows already in the JsonlTable (resume) and spends no Selene call on them; boundaries are still yielded for skipped items"
  - "Faithfulness puts the retrieved context ahead of the question inside the template's Instruction block, so the rubric's 'provided context' is actually in the prompt"
  - "The parser anchors Result at a line start or after a bold marker, takes the last match, and rejects values like 4.5 or 7 for absolute scores"

patterns-established:
  - "Live tests skip with a stated reason (host, tag, MemAvailable below 5 GiB) and fail on a digest mismatch; they unload the judge in a finally block"
  - "Scripted fake Ollama shared by a MockTransport front end and a loopback socket front end; an exhausted script answers HTTP 500 so a stray extra call fails loudly"

requirements-completed: [EVR-02, EVR-03]

coverage:
  - id: D1
    description: "SeleneJudge posts a non-streaming /api/chat with trust_env=False, fixed JUDGE_OPTIONS and no format field"
    requirement: "EVR-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_nli_judge.py#test_judge_options_fixed_and_no_format_field"
        status: pass
    human_judgment: false
  - id: D2
    description: "Digest check reuses Phase 13 verify_ollama_model and maps its errors to exit-4 EvalError codes"
    requirement: "EVR-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_nli_judge.py#test_judge_reuses_phase13_model_verification"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_nli_judge.py#test_judge_digest_mismatch_refused"
        status: pass
    human_judgment: false
  - id: D3
    description: "Prompts come from the official vendored templates with the three rubrics; parse_selene reads the last Result and keeps unparseable replies with parse_ok false"
    requirement: "EVR-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_nli_judge.py#test_judge_prompts_come_from_the_official_templates"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_nli_judge.py#test_selene_parse_ok"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_nli_judge.py#test_selene_parse_failure_counted_not_dropped"
        status: pass
    human_judgment: false
  - id: D4
    description: "run_judge_pass and run_nli_pass yield at item boundaries; judge hooks unload on release and recheck memory and digest on reacquire"
    requirement: "EVR-03"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_nli_judge.py#test_judge_and_nli_passes_yield_at_item_boundaries"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_nli_judge.py#test_judge_pass_hooks_unload_then_recheck_digest"
        status: pass
    human_judgment: false
  - id: D5
    description: "The parser reads a real Selene classification reply and a real absolute reply (parse_ok true) and the installed tag carries the pinned digest"
    requirement: "EVR-02"
    verification:
      - kind: integration
        ref: "cd src/ai && python -m pytest -m ollama -q tests/test_eval_live_ollama.py -rs"
        status: pass
    human_judgment: false
  - id: D6
    description: "Selene judgment quality, and its reliability on Vietnamese, are not established by this plan"
    verification: []
    human_judgment: true
    rationale: "The live test proves format and digest only; agreement with human labels is measured by kappa in later plans (D-31) and Selene does not list Vietnamese"

duration: 30min
completed: 2026-10-26
status: complete
---

# Phase 17 Plan 18: Selene judge, yielding passes and live parse test Summary

**Selene-1-Mini judge client over a loopback Ollama with the Phase 13 digest check reused, the official vendored YAML prompts, a last-Result-wins parser that keeps and counts parse failures, item-boundary yielding judge and NLI passes, and a live `-m ollama` test that parsed real Selene replies.**

## Performance

- **Duration:** about 30 min
- **Completed:** 2026-10-26T03:27Z
- **Tasks:** 2 (3 code commits: tracer, TDD RED, TDD GREEN)
- **Files modified:** 5 (3 created, 2 modified)

## Accomplishments

- `judge.py`: `SeleneJudge` posts `{model, messages, stream: false, options}` to `/api/chat` through `httpx.Client(trust_env=False)`, with `JUDGE_OPTIONS = {temperature 0, seed 42, num_ctx 4096, num_predict 512}` on every call and no `format` or `keep_alive` field. `verify()` calls `ollama_provider.verify_ollama_model` with the Phase 13 floor; there is no model-listing client in the module (a test asserts the string is absent from the source).
- Prompts are the parsed `user_template` of the vendored official templates, filled in a single regex pass with the rubrics in `JUDGE_RUBRICS` (relevance 1-5, faithfulness Yes/No, violation Yes/No). A literal `{with braces}` in user text survives.
- `parse_selene` reads Reasoning and Result, last Result wins, tolerates `**No**`, `<yes>.` and `5/5`, and refuses `maybe`, `7`, `4.5` and a Yes/No value on an absolute task. Failures keep `parse_ok=False`, `result=None` and the reply sha256.
- `run_judge_pass` verifies the digest, writes one `{item_ref, task, condition, lang, result, parse_ok, raw_sha256, options, digest}` row per item to the JsonlTable (resume skips existing rows with no Selene call) and returns a `JudgePassReport(n, written, skipped, parse_failures)`. `run_nli_pass` scores each item's pairs through the cache. Both call `pass_ctx.boundary(i, n)` after every item.
- `judge_pass_hooks` gives `eval_pass("eval_judge", ...)` its `on_release` (Phase 5 `unload_ollama_models`) and `on_reacquire` (unload leftovers, `MemAvailable` guard, digest re-verify).
- `fake_selene.py` provides one `SeleneScript` behind both an `httpx.MockTransport` and a stdlib `FakeSeleneServer`, ready for the 17-23 and 17-33 subprocess tests.

## Task Commits

1. **Task 1 (tracer): Template to /api/chat (mock) to parsed result, with the Phase 13 digest check first** - `d8068e6` (feat)
2. **Task 2 (TDD): Yielding judge and NLI passes and the live -m ollama test**
   - RED: `ab9b536` (test) - `test_judge_and_nli_passes_yield_at_item_boundaries` and `test_judge_pass_hooks_unload_then_recheck_digest` failed with ImportError (no `run_judge_pass`, `run_nli_pass`, `judge_pass_hooks`)
   - GREEN: `082f2da` (feat)

**Plan metadata:** the SUMMARY commit that follows this file.

## Tracer gate

After `d8068e6`, `cd src/ai && python -m pytest -q tests/test_eval_nli_judge.py` was re-run end to end: 51 passed, 0 failed (the 17-15 and 17-16 tests plus the new judge tests), and the five cross-phase import-guard files passed. Result: "Tracer verified end-to-end — expanding". No checkpoint was returned, per the run's "Approved, no more stops" choice.

## Verification

| Check | Result |
|---|---|
| `pytest -q tests/test_eval_nli_judge.py` | 53 passed |
| Guard files (eval, knowledge boundaries, knowledge, retrieval, generation import guards) with the judge tests | 99 passed, 0 failed, 0 skipped |
| `pytest -m ollama -q tests/test_eval_live_ollama.py -rs` | **passed, not skipped** (about 41 s wall clock; MemAvailable was 6.0 GiB, above the 5 GiB floor) |
| Default `pytest tests/test_eval_live_ollama.py` | 1 deselected (addopts excludes the `ollama` marker) |
| `ruff check` on judge.py, nli.py, fake_selene.py, test_eval_live_ollama.py, test_eval_nli_judge.py | clean |
| `GET /api/ps` after the live run | `{"models":[]}`: Selene unloaded (the test also unloads it in `finally`) |

The live test ran the real `hf.co/AtlaAI/Selene-1-Mini-Llama-3.1-8B-Q4_K_M-GGUF:latest` (digest equals the pin, so `verify()` passed), then one faithfulness classification and one relevance score on a one-line synthetic question; both replies parsed (`parse_ok` true, Yes/No and an integer 1-5, non-empty reasoning). That settles RESEARCH A5 for the Reasoning/Result literal tokens. It asserts nothing about judgment quality.

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/judge.py` - SeleneJudge, options, rubrics, templates, parser, yielding pass and pass hooks
- `src/ai/wsi_ai/evaluation/nli.py` - `run_nli_pass` (and a TYPE_CHECKING-only `PassContext` import)
- `src/ai/tests/fake_selene.py` - scripted fake Ollama (MockTransport and loopback server)
- `src/ai/tests/test_eval_nli_judge.py` - 13 new test functions (about 30 new cases with parametrisation); every earlier test still passes
- `src/ai/tests/test_eval_live_ollama.py` - the one live test

## Decisions Made

See `key-decisions` in the frontmatter (orchestrator copies them to STATE.md). The one worth repeating: `JUDGE_MIN_VERSION` is derived from `LLM_SPECS`, not hard-coded, so a future Phase 13 floor change reaches the judge.

## Deviations from Plan

### Auto-fixed Issues

None needed fixing, but three additions go beyond the plan text; they are all inside the plan's files:

**1. [Rule 2 - Missing critical] Loopback-host refusal and transport-error mapping**
- **Found during:** Task 1
- **Issue:** The plan lists T-17-18-04 (non-loopback host) as `mitigate` but names no code path.
- **Fix:** `SeleneJudge.__init__` calls Phase 5 `resolve_ollama_host`; timeouts, connect errors, HTTP >= 400 and unreadable bodies map to `EvalError("llm_unavailable")` with messages that never echo prompt or reply text.
- **Tests:** `test_judge_refuses_non_loopback_host`, `test_judge_unreachable_host_is_llm_unavailable`
- **Commit:** `d8068e6`

**2. [Rule 2 - Missing critical] `judge_pass_hooks` helper and a hooks test**
- **Found during:** Task 2
- **Issue:** `eval_pass` builds the `PassContext`, so `run_judge_pass` cannot register `on_release` / `on_reacquire` itself; the plan's "the judge pass registers" needed a concrete carrier.
- **Fix:** `judge_pass_hooks(judge, min_free_gib=, meminfo_path=)` returns the two callables for `eval_pass(...)`; tested against `FakeSeleneServer` (unload, leftover Qwen unloaded, memory refusal exit 5, digest swap exit 4).
- **Commit:** `082f2da` (tests in `ab9b536`)

**3. [Rule 2 - Missing critical] Resume support in `run_judge_pass`**
- **Found during:** Task 2
- **Issue:** `out_table` is a `JsonlTable` with a resume key; re-judging rows already on disk would waste Selene calls and could change a recorded verdict.
- **Fix:** rows whose key exists are skipped (counted in `JudgePassReport.skipped`), boundaries still yielded; covered in the yield test.
- **Commit:** `082f2da`

---

**Total deviations:** 3 additive (all Rule 2), no plan behaviour changed.
**Impact on plan:** none negative; the extras are what the threat register and the pass contract needed.

## Issues Encountered

- A mid-task `ruff check` on the whole `wsi_ai/evaluation` directory (a mistake in scope) printed 23 pre-existing findings in other modules (`cv_analysis.py`, `gold.py`, `protocol.py`, `records.py`, `relevance.py`, `report_sources.py`, `run_manifest.py`, `evaluator_specs.py`). They are not from this plan, were not touched, and are out of scope; none are in the five files this plan changed.
- No tracked-file changes were made outside the five plan files; the download-touched `tcga_nsclc_luad_lusc.yaml` and `SHA256SUMS.v1` were not touched.

## Known Stubs

None. `fake_selene.py` replies are test doubles by design, not product stubs.

## Threat Flags

None. The only new network surface is the loopback Ollama client the plan's threat model already covers (T-17-18-01..04): digest re-check on every pass and on reacquire (01), parse failures kept and counted (02), unload on release, `num_ctx` 4096 and the 5 GiB memory guard via `judge_pass_hooks` (03), loopback-only host and `trust_env=False` (04).

## User Setup Required

None - no external service configuration required. The live test needs the already-installed Selene tag and at least 5 GiB of free memory, and skips with a reason otherwise.

## Next Phase Readiness

- Ready for the plans that run judged conditions (17-19 onward) and the CLI subprocess tests (17-23, 17-33), which can use `FakeSeleneServer` and `judge_pass_hooks`.
- Open for later plans: wiring `judge_pass_hooks` into the real `eval_pass("eval_judge", ...)` call and reporting Selene VI results only next to their measured VI kappa (D-31). The Selene card lists no Vietnamese, so VI judgments stay unvalidated until that kappa exists.

---
*Phase: 17-rag-safety-systems-evaluation*
*Completed: 2026-10-26*

## Self-Check: PASSED

- FOUND: src/ai/wsi_ai/evaluation/judge.py, src/ai/tests/fake_selene.py, src/ai/tests/test_eval_live_ollama.py
- FOUND commits: d8068e6, ab9b536, 082f2da
- TDD gate: `test(17-18)` commit ab9b536 precedes `feat(17-18)` commit 082f2da
