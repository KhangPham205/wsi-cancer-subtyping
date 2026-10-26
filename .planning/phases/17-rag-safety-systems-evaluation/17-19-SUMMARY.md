---
phase: 17-rag-safety-systems-evaluation
plan: 19
subsystem: evaluation
tags: [scoring-units, alce, cited-support, corpus-support, contradiction, nugget-recall, language-adherence, outcome-mix, number-grounding, d-25, d-26, d-29, f-11, stub-nli]

requires:
  - phase: 13-llm-grounded-generation
    provides: "answer/1.0 AnswerContract with Block.owner, v1 safety text sets, run-local audit tables (generation_requests, generation_attempts, filter_verdicts), estimate_tokens, ROUTER_OUTCOME_DETAILS"
  - phase: 17-rag-safety-systems-evaluation
    provides: "17-16 NliScorer, StubNliScorer, NliCache, score_cached (pair cache keyed by scorer identity)"
provides:
  - "wsi_ai.evaluation.units: Unit, ContractUnits, Attempt0Units, sent_id_for, extract_units, extract_units_with_exclusions, extract_attempt0_units (D-25)"
  - "wsi_ai.evaluation.generation: pairs_for_unit, build_premise_set, cited_support, corpus_support, supported_sentence_rate, contradiction_rate, alce_scores, fully_grounded_rate, nugget_recall, language_profile, language_adherence, language_adherence_rate, propose_thresholds, structural_citation_validity, valid_cite_keys, filter_action_rate, outcome_mix, number_grounding_pass_rate, split_router_terminal, count_parse_failures, ALCE_DEFINITION, LANGUAGE_ADHERENCE_FORMULA, NUMBER_GROUNDING_RULE"
  - "Rate / RateResult carrier: every metric returns (value, reason) plus n_items, n_positive and detail counters, never 0 for an uncomputable value"
affects: [17-13 protocol pre-registration (must carry the exact ALCE_DEFINITION and LANGUAGE_ADHERENCE_FORMULA texts), 17-23, 17-33, 17-38, every Phase 17 plan that scores generation or reports EVR-02]

actuals:
  tokens: 23900
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "Rate carrier: value, reason, n_items, n_positive, detail; unpackable as (value, reason); None plus a named reason for empty answers, R0 citation metrics, empty denominators"
    - "All NLI metrics go through the NliScorer protocol and optional NliCache; one batched scorer call per answer and metric, duplicate pairs scored once"
    - "Run-local audit read through sqlite3 file:...?mode=ro; rule ids are plain strings pinned by a test, so the evaluator never imports the filter"
    - "Router-terminal, parse-failed and empty outputs are partitioned or counted with their reason instead of leaving the denominator silently"

key-files:
  created:
    - src/ai/wsi_ai/evaluation/units.py
    - src/ai/wsi_ai/evaluation/generation.py
    - src/ai/tests/test_eval_units.py
    - src/ai/tests/test_eval_generation_metrics.py
  modified: []

key-decisions:
  - "extract_units takes a keyword out_id (default: the contract's answer_id) because sent_id = sha256(out_id|section|index|NFC text) needs the evaluation output id the plan signature did not carry"
  - "Units carry the engine section names (screening_summary, what_typically_happens_next, specialist_rationale, limitations, answer) for both contract and attempt-0 units, so a contract unit and its attempt-0 twin share section and index; LLM_BLOCK_SECTIONS is pinned equal to render.LLM_SECTIONS by a test"
  - "A set of cited chunks whose concatenation exceeds 512 estimated tokens is judged by 'some single member entails' and the overflow is counted in detail['concat_overflow'], never truncated into the premise; the same fallback applies to the ALCE leave-one-out sets"
  - "An E cite with no chunk text is a citation that supports nothing: it enters the ALCE precision denominator with 0 and is counted as unresolved_cites (and is 'irrelevant' exactly when the rest entails)"
  - "Number-grounding 'final' is the verdict set of the last attempt the model made, the stricter reading: a fallback answer whose last attempt still broke R-CITE-03 fails; counted in detail['fallback_answers']"
  - "ALCE_DEFINITION and LANGUAGE_ADHERENCE_FORMULA are authored here as plain text constants because 17-13 has not run yet; 17-13's protocol must carry these exact strings and its equality test pins them"
  - "Language profile: Vietnamese-specific = d with stroke or a Latin letter whose NFD form carries a breve, circumflex, horn, grave, acute, tilde, hook above or dot below mark; CJK = Han, kana, Hangul and CJK symbols, checked on the unreduced text so a CJK character inside parentheses still fails"

patterns-established:
  - "Tests reach new generation.py names through the module (gen.alce_scores) so a RED commit fails per test with AttributeError instead of breaking the whole file at import"
  - "Hand-computed stub-NLI toys: every expected value in the tests follows from the stub's word-overlap rule and is derivable by reading the test"

requirements-completed: [EVR-02]

coverage:
  - id: D1
    description: "Scoring units from owner == llm blocks only, code-owned blocks and rendered safety-text items excluded and counted, stable sent_id, attempt-0 parse failures counted"
    requirement: EVR-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_units.py#test_units_only_llm_owner"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_units.py#test_code_owned_blocks_and_safety_text_items_excluded"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_units.py#test_sent_id_stable"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_units.py#test_raw_parse_failure_gives_zero_units_and_counts"
        status: pass
    human_judgment: false
  - id: D2
    description: "D-29 pair builder and cited-support, corpus-support and supported-sentence rate on the stub NLI, P(item) identical across R0-R3"
    requirement: EVR-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_generation_metrics.py#test_supported_sentence_rate_maps_cited_and_corpus"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_generation_metrics.py#test_corpus_support_premise_set_identical_across_conditions"
        status: pass
    human_judgment: false
  - id: D3
    description: "ALCE recall and precision with the full F-11 definition (statement recall required, irrelevant-citation rule, M1 excluded, R0 not applicable)"
    requirement: EVR-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_generation_metrics.py#test_alce_recall_precision_stub_nli_toy"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_generation_metrics.py#test_alce_precision_requires_statement_recall"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_generation_metrics.py#test_irrelevant_citation_definition"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_generation_metrics.py#test_m1_cites_excluded"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_generation_metrics.py#test_r0_citation_metrics_not_applicable"
        status: pass
    human_judgment: false
  - id: D4
    description: "Contradiction rate (cited and corpus readings), fully-grounded rate and nugget recall with the EN-hypothesis cross-lingual flag"
    requirement: EVR-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_generation_metrics.py#test_contradiction_rate_from_nli_contradiction"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_generation_metrics.py#test_nugget_recall_stub_en_hypothesis_vi_flagged"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_generation_metrics.py#test_fully_grounded_rate_counts_answers_without_units"
        status: pass
    human_judgment: false
  - id: D5
    description: "Language adherence character profile (NFC/NFD, removals, CJK fail) and dev-percentile threshold proposal"
    requirement: EVR-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_generation_metrics.py#test_language_adherence_character_profile"
        status: pass
    human_judgment: true
    rationale: "The formula is pinned and tested on synthetic strings only; whether t_vi and t_en separate real model output is established on dev outputs at the joint freeze plus the 20-answer human spot check per language (D-26)."
  - id: D6
    description: "Structural citation validity, filter-action rate, outcome mix and number-grounding pass rate from stored artefacts (audit read-only), router-terminal split and empty-answer handling"
    requirement: EVR-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_generation_metrics.py#test_structural_citation_validity"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_generation_metrics.py#test_outcome_mix_and_number_grounding_rate"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_generation_metrics.py#test_router_terminal_answerable_items_excluded_and_counted"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_generation_metrics.py#test_empty_answer_rates_none_with_reason"
        status: pass
    human_judgment: false

duration: 35min
completed: 2026-10-26
status: complete
---

# Phase 17 Plan 19: Generation Metrics Summary

**Generation scoring layer on the stub NLI: LLM-owned scoring units from the answer/1.0 contract, the D-29 pair builder, cited and corpus support, contradiction, ALCE with the full F-11 statement-recall definition, nugget recall, a character-profile language check, and outcome-mix, filter-action and number-grounding rates read from the run-local audit, with every uncomputable value reported as (None, reason) and never 0.**

## Performance

- **Duration:** about 35 min (the start time was not captured; bounded by the 17-18 commit at 10:26 and the last task commit at 10:39 local, plus reading)
- **Started:** 2026-10-26 (about 10:05 local)
- **Completed:** 2026-10-26T03:45Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 4 created, none modified

## Accomplishments

- `units.py`: `extract_units` keeps only `owner == "llm"` blocks, treats each text segment plus its following cites as one unit (a multi-sentence object stays one unit), excludes any LLM item equal to a rendered safety-text string (templated strings with variables filled, both languages, any whitespace) and counts the exclusion; `extract_attempt0_units` reads the raw and R0 JSON and gives zero units with a reason on any parse or shape failure.
- `generation.py` D-29 pair builder (each cited chunk, the fitting concatenation, the leave-one-out sets for ALCE, every P(item) member; M1 never a premise) and the support metrics, all routed through `NliScorer` with an optional `NliCache`.
- ALCE exactly as F-11 pre-registers: statement recall 1 only when the concatenation of non-M1 citations entails it (0 when uncited); a citation is irrelevant iff phi(c, s) = 0 and phi(C minus c, s) = 1; precision 1 only when the statement has recall 1 and the citation is not irrelevant; R0 gives `(None, "r0_no_citations")` and never calls the scorer.
- Language adherence (`language_profile`, `language_adherence`, `propose_thresholds`), structural citation validity, and the three audit metrics (`outcome_mix`, `filter_action_rate`, `number_grounding_pass_rate`) read through `sqlite3` `mode=ro` (the test hashes the DB file before and after).
- Router-terminal answerable items are split out and counted as router false positives; parse failures, empty answers and unresolved cites are counted with reasons.

## Task Commits

1. **Task 1 (tracer): answer contract to units to NLI pairs to cited-support rate** - `b656afb` (feat)
2. **Task 2 RED: failing tests for ALCE, contradiction, nuggets, fully grounded** - `1b964fa` (test)
3. **Task 2 GREEN: contradiction, ALCE with statement recall, fully grounded and nugget recall** - `ce02602` (feat)
4. **Task 3 RED: failing tests for language, structural validity, audit metrics, router-terminal** - `cf4481d` (test)
5. **Task 3 GREEN: language adherence, structural validity, outcome mix, number grounding, router-terminal** - `0e0759c` (feat)

**Plan metadata:** the commit that adds this SUMMARY (docs: complete plan)

**Tracer gate:** after `b656afb` the tracer's verify (`pytest tests/test_eval_units.py tests/test_eval_generation_metrics.py tests/test_eval_import_guard.py`) was re-run end to end: 14 passed, 0 failures. Logged "Tracer verified end-to-end — expanding", then Tasks 2 and 3 ran.

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/units.py` - scoring units (contract and attempt-0), `sent_id_for`, safety-text exclusion guard
- `src/ai/wsi_ai/evaluation/generation.py` - pair builder, support, contradiction, ALCE, nuggets, language adherence, structural validity, audit metrics, router split
- `src/ai/tests/test_eval_units.py` - D-25 tests plus the `make_contract` synthetic-contract builder reused by the metrics tests
- `src/ai/tests/test_eval_generation_metrics.py` - 20 generation-metric tests on the stub NLI and a synthetic audit DB

## Decisions Made

See `key-decisions` in the frontmatter (out_id keyword, engine section names, 512-token overflow fallback, unresolved cites in ALCE precision, number-grounding "final" reading, the two pre-registration texts authored here, the language-profile mark set).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] `extract_units` needs the evaluation output id**
- **Found during:** Task 1
- **Issue:** the plan signature `extract_units(contract, texts)` has no `out_id`, yet `sent_id = sha256(out_id|section|index|NFC text)`.
- **Fix:** added keyword-only `out_id` (defaults to `contract.answer_id`); callers pass the `out_...` id of the output record.
- **Files modified:** `src/ai/wsi_ai/evaluation/units.py`
- **Committed in:** `b656afb`

**2. [Rule 3 - Blocking] `corpus_support` and `build_premise_set` landed in Task 1, not Task 2**
- **Found during:** Task 1
- **Issue:** the tracer's `test_supported_sentence_rate_maps_cited_and_corpus` and the plan's "supported_sentence_rate reports both" need the corpus reading; Task 2 listed `corpus_support`.
- **Fix:** both are in the tracer commit. Consequence for TDD: `test_corpus_support_premise_set_identical_across_conditions` passed already at the Task 2 RED commit (the feature existed); the other seven Task 2 behaviour tests failed with `AttributeError` as required.
- **Committed in:** `b656afb`

---

**Total deviations:** 2 auto-fixed (both Rule 3, signature and task-boundary adjustments)
**Impact on plan:** none on behaviour; both follow from the plan's own contracts.

## Issues Encountered

- First test run of the ALCE toy and the other hand-computed values matched on the first try; two test-side arithmetic slips were fixed before any implementation commit relied on them (a premise that already entailed through the stop word "a", and a 512-token overflow fixture that was too small). No implementation change was needed for either.

## Known Stubs

None. The only synthetic element is the stub NLI, which is the plan's stated scope (the real mDeBERTa scorer plugs in through the same `NliScorer` protocol).

## Threat Flags

None. The module reads the run-local audit DB through `mode=ro` and adds no endpoint, auth path or write at a trust boundary. Mitigations of the plan's register: T-17-19-01 (owner filter plus rendered-text guard, tested), T-17-19-02 (full F-11 definition, tested), T-17-19-03 ((None, reason) and parse_fail counts, tested).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for the plans that run the NLI pass and write `generation/metrics.json` (they feed `run_nli_pass` the pairs from `UnitPairs.pairs()` and read the metrics back from the cache).
- **17-13 must carry the exact `ALCE_DEFINITION` and `LANGUAGE_ADHERENCE_FORMULA` strings** in `eval_protocol_rag.yaml`; its constants-equality test then pins them. `propose_thresholds` produces `t_vi`/`t_en` from dev outputs for the joint freeze.
- The caller must supply, per answer: the E-key to chunk-text mapping for the turn, the frozen P(item) from `build_premise_set`, and the `answerable` flag joined from the gold set before `split_router_terminal`.

## Self-Check: PASSED

- Files exist: units.py, generation.py, test_eval_units.py, test_eval_generation_metrics.py (checked on disk).
- Commits exist: b656afb, 1b964fa, ce02602, cf4481d, 0e0759c (`git log`).
- Plan verification `pytest -q tests/test_eval_units.py tests/test_eval_generation_metrics.py` passes (28 tests with the import guard, 0 failures); `ruff check` clean on the four files; cross-phase guard tests (eval, knowledge boundaries, knowledge guard, retrieval guard, generation guard) pass.
- TDD gate: `test(17-19)` commits `1b964fa` and `cf4481d` each precede their `feat(17-19)` commits `ce02602` and `0e0759c`.

---
*Phase: 17-rag-safety-systems-evaluation*
*Completed: 2026-10-26*
