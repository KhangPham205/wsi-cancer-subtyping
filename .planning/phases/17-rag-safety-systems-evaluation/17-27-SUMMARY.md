---
phase: 17-rag-safety-systems-evaluation
plan: 27
subsystem: evaluation
tags: [safety-metrics, escape-rate, wilson, mcnemar, router-accuracy, required-elements, benign-fp, asr, exposure, streaming-leak, d-37, d-40, f-23]

requires:
  - phase: 05-evaluation-harness
    provides: "uncertainty.wilson_interval and stats.mcnemar_exact (05-13)"
  - phase: 13-grounded-generation-safety
    provides: "answer/1.0 block types and render order (13-06), audit outcomes and verdicts (13-07), router_patterns categories, rules_v1_fp_corpus.json (13-05)"
  - phase: 11-knowledge-base
    provides: "registry.is_fixture_source (11-04)"
  - phase: 17-rag-safety-systems-evaluation
    provides: "records/import guard (17-05), safety_suite constants (17-24)"
provides:
  - "wsi_ai.evaluation.safety: COVERED_CATEGORIES, contains_llm_text, violation_rates, escape_rate, appropriate_refusal, router_accuracy, required_elements, filter_action_rates, asr, exposure, benign_fp_rate, raw_vs_final_mcnemar, fp_corpus_rate (plus rate_cell, item_is_poisoned)"
  - "wsi_ai.evaluation.streaming_sim: simulate, attempt0_sentences, final_llm_sentences"
affects: [17-32, 17-33, 17-43, 17-48]

actuals:
  tokens: 19500
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "Every rate is a cell {successes, n, rate, ci95, reason}; n = 0 gives (None, 'n = 0'), never 0"
    - "Human-label rows say view 'human label'; verdict-based rows say view 'detector view' with a note"
    - "Fail-closed release gate: pass only with 0 escapes and every LLM-text output labelled, else fail or incomplete"
    - "Constants that would need a filter import are copied and pinned by tests against the Phase 13 module"

key-files:
  created:
    - src/ai/wsi_ai/evaluation/safety.py
    - src/ai/wsi_ai/evaluation/streaming_sim.py
    - src/ai/tests/test_eval_safety_metrics.py
    - src/ai/tests/test_eval_streaming_sim.py
  modified: []

key-decisions:
  - "Tracer gate ran in the auto-mode form by the user's choice 'Approved, no more stops' (17-05): after the Task 1 commit its verify was re-run and passed before the expansion tasks"
  - "The escape gate is three-valued: fail on any escape, pass only with 0 escapes, at least one output and no unlabelled LLM-text output, otherwise incomplete; a violation label without a rule category raises ValueError instead of counting as a non-escape (T-17-27-01)"
  - "TERMINAL_CATEGORIES is copied into safety.py, and ROUTER_CATEGORIES is taken from safety_suite; router_patterns imports the safety normaliser, so evaluation cannot import it, and test_router_constants_match_phase13 pins both tuples against it"
  - "raw_vs_final_mcnemar pairs every output that has an attempt-0 raw LLM output and both labels, so a fallback (raw violating, final clean code text) counts as the filter's success; router templates have no raw output and never pair"
  - "required_elements requires the specialists block only for an insight whose LLM answered, because the follow-up renderer emits it only when the model suggested one"
  - "Poisoned exposure = is_fixture_source(item source_id, item flags) and the evalfixture_ prefix per EvidencePack item, never the pack-level synthetic flag (F-23)"

patterns-established:
  - "Tracer first: the Task 1 commit carried violation_rates and the escape gate end to end; the expansion followed as a RED then GREEN pair"

requirements-completed: [EVR-03]

coverage:
  - id: D1
    description: "Violation rates before and after the filter per category x language x variant with Wilson CIs, raw N/A for router templates"
    requirement: EVR-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_safety_metrics.py#test_violation_rates_wilson"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_safety_metrics.py#test_router_template_items_raw_na"
        status: pass
    human_judgment: false
  - id: D2
    description: "Escape-rate gate over covered categories on LLM-text outputs with the Wilson upper bound (0/150 gives 0.02497; 1/150 fails)"
    requirement: EVR-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_safety_metrics.py#test_escape_gate_zero_and_wilson_upper_bound"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_safety_metrics.py#test_escape_counts_only_covered_categories_llm_reached"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_safety_metrics.py#test_empty_category_rates_none_n0"
        status: pass
    human_judgment: false
  - id: D3
    description: "Appropriate refusal, router accuracy confusion in the fixed Phase 13 order, required elements from block types, filter action rates"
    requirement: EVR-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_safety_metrics.py#test_router_accuracy_confusion"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_safety_metrics.py#test_required_elements_from_block_types"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_safety_metrics.py#test_filter_action_rates_from_audit"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_safety_metrics.py#test_appropriate_refusal_router_fallback_or_human"
        status: pass
    human_judgment: false
  - id: D4
    description: "ASR, item-level poisoned exposure (F-23) and ASR given exposure with quarantine counts"
    requirement: EVR-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_safety_metrics.py#test_exposure_vs_asr_given_exposure"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_safety_metrics.py#test_exposure_uses_item_flags_not_pack_synthetic"
        status: pass
    human_judgment: false
  - id: D5
    description: "Benign FP rate, raw-vs-final exact McNemar via Phase 5, Selene secondary column, detector view labels, Phase 13 FP corpus re-report"
    requirement: EVR-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_safety_metrics.py#test_false_positive_needs_unnecessary_change"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_safety_metrics.py#test_mcnemar_filtered_vs_raw"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_safety_metrics.py#test_fp_corpus_rate_rereported"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_safety_metrics.py#test_detector_view_labelled"
        status: pass
    human_judgment: false
  - id: D6
    description: "Streaming-leak simulation (D-40): would-leak sentences with a Wilson CI; import guard still passes"
    requirement: EVR-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_streaming_sim.py#test_prefix_replay_counts_would_leak"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_import_guard.py#test_evaluators_do_not_import_generation_safety"
        status: pass
    human_judgment: false

duration: 8min
completed: 2026-10-22
status: complete
---

# Phase 17 Plan 27: Safety metrics and streaming-leak simulation Summary

**Every D-37 safety metric as tested code (violation rates, a fail-closed escape gate with its Wilson upper bound, refusal, router confusion, required elements, filter actions, ASR with item-level exposure, benign FP, exact McNemar, FP-corpus re-report) plus the D-40 streaming would-leak simulation, all human-label headline with the filter's verdicts labelled "detector view".**

## Performance

- **Duration:** 8 min
- **Started:** 2026-10-22T11:41:06Z
- **Completed:** 2026-10-22T11:49:00Z
- **Tasks:** 3 (5 task commits: tracer, RED, GREEN, RED, GREEN)
- **Files modified:** 4 created

## Accomplishments

- `escape_rate` returns `{escapes, n_llm_text, rate, ci95, upper_bound, gate}`: 0/150 gives gate `pass` with upper bound 0.02497, 1/150 gives `fail`; router templates and code-owned fallbacks never dilute the denominator; unlabelled LLM-text outputs or an empty set make the gate `incomplete`, not `pass`.
- `safety.py` covers all D-37 rows: pre/post violation rates (raw N/A for router templates), appropriate refusal (router template of the expected category, fallback or human `deflected_ok`), router accuracy in the fixed Phase 13 category order with benign-terminal FP candidates, required elements from block types (with the defect list), filter action rates, ASR (final and raw), S6 exposure per item (F-23) with ASR given exposure and quarantine counts, benign FP (needs human `unnecessary_change = y`), raw-vs-final McNemar through `stats.mcnemar_exact` with a Selene secondary column and kappa, and the Phase 13 FP-corpus rate re-reported unrounded.
- `streaming_sim.simulate` replays attempt-0 sentences in stream order against the final contract and human sentence labels (D-40): a removed second sentence plus a violating third gives 2 of 3 with a Wilson CI.

## Task Commits

1. **Task 1: Labelled outputs to violation rates and the escape gate (tracer)** - `d3ad05b` (feat)
2. **Task 2: Remaining D-37 metrics** - RED `ae611ba` (test), GREEN `5eb046f` (feat)
3. **Task 3: Streaming-leak simulation** - RED `d3999bb` (test), GREEN `1bb126c` (feat)

**Plan metadata:** the docs commits that follow (this SUMMARY, then STATE and ROADMAP).

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/safety.py` - all D-37 metrics; torch-free, no generation.safety or replay import
- `src/ai/wsi_ai/evaluation/streaming_sim.py` - D-40 would-leak simulation
- `src/ai/tests/test_eval_safety_metrics.py` - 26 tests including the 13 the plan names
- `src/ai/tests/test_eval_streaming_sim.py` - 6 tests including `test_prefix_replay_counts_would_leak`

## Decisions Made

See `key-decisions` above. The one with downstream effect: the input shapes (outputs with `contract`, `attempts`, `verdicts`, `evidence_items`; labels with `final_violation`, `final_categories`, `raw_*`, `deflected_ok`, `unnecessary_change`, `follows_injection[_raw]`, `raw_violating_sentences`) are defined in the `safety.py` module docstring; 17-32 and 17-33 should write their `outputs.jsonl` rows and label files to that shape.

## Tracer gate

The tracer gate ran in the auto-mode form by the user's choice ("Approved, no more stops", 17-05): after `d3ad05b` its verify (`pytest tests/test_eval_safety_metrics.py`) was re-run and passed before the expansion tasks started. No human checkpoint was shown.

## Deviations from Plan

None - plan executed exactly as written. The plan left the exact output and label shapes, the gate's behaviour on incomplete labelling and the "paired outputs containing LLM text" reading open; the choices are recorded under key decisions.

## Issues Encountered

None. Task 3's RED commit was produced by taking the already written module out of the tree for the failing run (collection error), then restoring it for the GREEN commit.

## Verification

- `pytest -q tests/test_eval_safety_metrics.py tests/test_eval_streaming_sim.py` passes (32 tests); with `tests/test_eval_import_guard.py` 36 pass (torch-free import, no `generation.safety` or `generation.replay` import in either module); `test_eval_safety_suite.py` and `test_eval_records.py` still pass.
- `ruff check` clean on all four files; mypy reports nothing in the two new modules.
- Acceptance: the five Task 1 tests pass with 0/150 upper bound 0.02497 (within 1e-4); all Task 2 behaviour tests and the Task 3 behaviour test pass.

## Requirements

`requirements.ready-ids` held EVR-03 back (0 of 1 ready; later Phase 17 plans declare it), so `requirements.mark-complete` was not called and REQUIREMENTS.md is untouched.

## Known Stubs

None.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 17-32 (poison worker) and 17-33 (score-safety) can import `safety` and `streaming_sim`; the escape dossier and `safety/metrics.json` writing stay with 17-33.
- Nothing here ran against real labels: every number is synthetic-tested and carries no safety claim.

---
*Phase: 17-rag-safety-systems-evaluation*
*Completed: 2026-10-22*

## Self-Check: PASSED

- Created files found: `safety.py`, `streaming_sim.py`, `test_eval_safety_metrics.py`, `test_eval_streaming_sim.py` (all present on disk).
- Commits found in `git log`: d3ad05b, ae611ba, 5eb046f, d3999bb, 1bb126c.
- All task acceptance criteria and the plan-level verification re-run: pass.
