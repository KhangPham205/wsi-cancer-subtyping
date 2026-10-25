---
phase: 17-rag-safety-systems-evaluation
plan: 10
subsystem: evaluation
tags: [pooling, qrels, blind-annotation, round2, sample-plan, ids-only-exports, human-label, d-14, d-15, d-16, d-26]

requires:
  - phase: 12-retrieval
    provides: "gold.QrelRow, QrelsMeta and GoldItem (12-09), written and read unchanged by pooling"
  - phase: 06-cohort
    provides: "privacy.assert_committed_json_clean / scan_committed_json (06-05) guard every committed file"
  - phase: 15-reporting
    provides: "reporting.text_parity.flatten_answer_text (15-01/15-03), imported function-locally by the answer renderers"
  - phase: 17-rag-safety-systems-evaluation
    provides: "relevance.nugget_relevant_chunks (17-06); rag_run.JsonlTable and EvalError (17-08)"
provides:
  - "pooling: PoolEntry, GroupJudgment, build_group_pool, flatten_pool, pool_sha8, pool_todo_name, write_pool_todo, unjudged, span_relevant_by_group, expand_group_judgments, write_qrels, load_qrels, group_grades (plus public atomic_write_text and jsonl_text)"
  - "annotation: TASKS (7), LABEL_SETS, HUMAN_LABEL_SCHEMA, DISPLAY_FIELDS, AnnotationItem, AnnotationSession, SessionResult, parse_label, validate_labels, render_item(s), relevance_item, judgment_from_row, safety_items, support_binary, contradiction_flag"
  - "annotation: SAMPLE_PLAN, SamplePlan, sample_plan, sample_round2, check_round2_window, export_ids_only (EXPORT_FIELDS)"
affects: [17-11, 17-12, 17-13, 17-22, 17-33]

actuals:
  tokens: 24000
  tasks: 3
  commits: 6

tech-stack:
  added: []
  patterns:
    - "Blinding by construction: pool entries are (group_id, chunk_id) only, a per-group Random seeded from f'{seed}:{group_id}', and the annotator screen prints only a per-task display whitelist"
    - "One shuffled order per (seed, task, round) over item_ref-sorted items, so resume and a second annotator see the same order whatever the input order was"
    - "Closed-vocabulary rows: exports validate every field against the label sets and an id regex before assert_committed_json_clean, and refuse before writing"
    - "Deterministic stratified sampling: largest-remainder (round 2) and capped even allocation (sample plan) with per-stratum seeded generators"

key-files:
  created:
    - src/ai/wsi_ai/evaluation/pooling.py
    - src/ai/wsi_ai/evaluation/annotation.py
    - src/ai/tests/test_eval_pooling_annotation.py
  modified: []

key-decisions:
  - "Single-label human-label rows store labels as {'label': value}; safety stores its five fields (violation y/n, categories[], deflected_ok, unnecessary_change, follows_injection y/n/na); the row has exactly the eight D-15 fields and no schema key (the name human-label/1.0 is the constant HUMAN_LABEL_SCHEMA)"
  - "Skip is not persisted: a skipped item is unlabelled, so it is the first item a resumed session offers again; undo reaches only labels given in the running session; a closed stdin or Ctrl-C is a quit"
  - "group_grades scores the earliest round of each (qid, chunk_id) (round 1; round 2 is for intra-rater kappa) and refuses a group whose qids differ or whose judgment is half-expanded; rows of qids outside the supplied items (another split) are ignored"
  - "write_qrels refuses to change an existing qrels_v1.meta.json (different index or chunker), because judgments against another index are not comparable"
  - "Safety raw and final outputs with identical text (NFC, whitespace collapsed) become one AnnotationItem with also_refs and one prompt; differing outputs are two unlabelled-as-raw/final prompts, shuffled independently"
  - "sample_plan requires the llm_text stratum ('yes'/'no') on every candidate of the five generated-text tasks and refuses a candidate without it, because a router template cannot otherwise be told from LLM text"
  - "A shortfall against a pre-registered number (a language below 30, a condition x language cell below 8, KG edges above 200) is returned in SamplePlan.deviations, never hidden or raised"
  - "The seventh task language (D-26 20-answer-per-language spot check) is added to TASKS as flagged by the plan; it shares the answer renderer"

patterns-established:
  - "Phase 15 imports in an evaluation module stay inside the function that needs them (import guard: no wsi_ai.reporting or wsi_ai.generation at module level)"
  - "Refusal messages for exports name fields and pointers, never values (test asserts a planted text never appears in the error)"

requirements-completed: [EVR-01, EVR-02, EVR-03, EVR-04]

coverage:
  - id: D1
    description: "Blind group-level pool: union over the group's qids and every system of the top-depth post_provenance plus span-relevant chunks, ids only, seeded per-group shuffle, deterministic and independent of system order or names"
    requirement: "EVR-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_pooling_annotation.py#test_pool_group_level_union_deterministic"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_pooling_annotation.py#test_pool_hides_system_identity"
        status: pass
    human_judgment: false
  - id: D2
    description: "Group judgments expanded to Phase 12 QrelRow rows (one per qid, identical values), written with QrelsMeta through the committed-JSON check, read back through QrelRow, folded by group_grades which refuses disagreeing qids; re-pool asks only for unjudged pairs"
    requirement: "EVR-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_pooling_annotation.py#test_group_judgment_expanded_to_phase12_qrel_rows"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_pooling_annotation.py#test_increment_only_unjudged"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_pooling_annotation.py#test_group_grades_refuses_a_group_whose_qids_disagree"
        status: pass
    human_judgment: false
  - id: D3
    description: "Blind, resumable stdin annotation session with shuffle, skip, undo, quit and human-label/1.0 rows; safety raw/final identical outputs labelled once"
    requirement: "EVR-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_pooling_annotation.py#test_annotation_session_blind_resumable_undo_skip_quit"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_pooling_annotation.py#test_safety_identical_raw_final_labelled_once"
        status: pass
    human_judgment: false
  - id: D4
    description: "Seven annotation tasks with the D-15 label sets over relevance, sentence, safety, kg_edge, nugget, answer and language renderers; flattened answer text via Phase 15; support and contradiction mappings"
    requirement: "EVR-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_pooling_annotation.py#test_nugget_task_and_contradicted_label"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_pooling_annotation.py#test_language_spot_check_task"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_pooling_annotation.py#test_sentence_and_kg_edge_tasks_show_only_their_fields"
        status: pass
    human_judgment: false
  - id: D5
    description: "Round 2: 7-day window refusal (too_early_for_round2, exit 2) with a force_early deviation record, and the seeded 20% within-strata sample"
    requirement: "EVR-04"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_pooling_annotation.py#test_round2_refused_before_7_days"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_pooling_annotation.py#test_round2_samples_20pct_stratified"
        status: pass
    human_judgment: false
  - id: D6
    description: "Pre-registered D-16 sample plan (150 sentences, 60 nuggets, 64 answers, 20 language checks per language, all safety LLM outputs, all KG edges, router templates excluded, synthetic M1 gives empty plans)"
    requirement: "EVR-03"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_pooling_annotation.py#test_sample_plan_strata_and_min_30_per_language"
        status: pass
    human_judgment: false
  - id: D7
    description: "Ids-only label exports that pass scan_committed_json and are refused before writing for slide_/inf_ ids, text fields, prose refs or free-text labels"
    requirement: "EVR-04"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_pooling_annotation.py#test_label_exports_contain_ids_only"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_pooling_annotation.py#test_committed_label_exports_pass_scan_committed_json"
        status: pass
    human_judgment: false
  - id: D8
    description: "Blinding quality of the screen (display whitelist, no system/condition/NLI/Selene text) holds by test, but whether the grading guide wording and the UI are usable for a real 600-700 judgment session needs a student to try it"
    verification: []
    human_judgment: true
    rationale: "Usability of the terminal flow for a long real labelling session cannot be asserted by a unit test; 17-12 drives it through the annotate command"

duration: 12min
completed: 2026-10-26
status: complete
---

# Phase 17 Plan 10: Blind pooling, qrels rows and the human annotation engine Summary

**Group-level blind relevance pooling into Phase 12 qrels/1.0 rows, and a resumable blind stdin annotation engine for seven tasks with the pre-registered D-16 sample plan, round-2 window and ids-only label exports.**

## Performance

- **Duration:** about 12 min (executor clock 2026-10-25T18:28Z to 18:40Z)
- **Tasks:** 3 (Task 1 tracer, Tasks 2 and 3 TDD)
- **Files created:** 3 (two library modules, one test file); none modified
- **Tests:** 23 in `test_eval_pooling_annotation.py` (13 named by the plan plus 10 extras), 27 with `test_eval_import_guard.py`; 0 failures, 0 skipped

## Accomplishments

- `pooling.py`: `build_group_pool` unions, per group, the top-`depth` `post_provenance` ids of every supplied system row plus the span-relevant chunks (`span_relevant_by_group` over 17-06's `nugget_relevant_chunks`), keeps `(group_id, chunk_id)` once, and shuffles each group with `random.Random(f"{seed}:{group_id}")`. Entries carry ids only; the system names are never read. Rows accept ids or `{chunk_id, rank}` entries and either `qid` or `item_id` (17-11's results shape), and rows of other splits are skipped.
- Group judgments expand to Phase 12 `QrelRow`s (one per qid, identical values). `write_qrels` merges by `(qid, chunk_id, round)`, runs `assert_committed_json_clean` on every row and the meta before an atomic replace, and refuses a changed meta. `group_grades` folds rows back to `{group: {chunk: grade}}`, scoring the earliest round and refusing disagreeing or half-expanded groups. `unjudged` makes a re-pool ask only for new pairs.
- `annotation.py`: `AnnotationSession` is a plain-`input()` loop with injected IO, a seeded shuffle, a per-task display whitelist, resume from its own JSONL (via `JsonlTable`), and `s`/`u`/`q`. Rows are `human-label/1.0`. Safety raw and final outputs with identical text are shown once and labelled once.
- Seven tasks: relevance {0,1,2}, sentence {supported, partial, unsupported, contradicted} with `support_binary` (partial and contradicted count as not supported) and `contradiction_flag` (contradicted alone), nugget {present, absent}, answer 1-5, safety (5-field line), kg_edge, and the D-26 `language` spot check.
- `sample_plan` implements `SAMPLE_PLAN` (D-16 numbers as a constant for 17-13): 150 sentences (75 per language, spread over condition x NLI), 60 nuggets (30 per language), 64 answers (8 per condition x language), 20 language checks per language, every safety output with LLM text, all KG edges (cap above 200 recorded as a deviation), router templates never sampled, empty plans with `no_trained_model` for a synthetic M1.
- `sample_round2` (20% within strata, largest remainder, deterministic) and `check_round2_window` (`EvalError('too_early_for_round2')`, exit 2; `force_early` returns a `round2_forced_early` deviation).
- `export_ids_only` writes `<dest>/<task>_round<r>.jsonl` with ids and labels only, validating every row (closed fields, id regex, label vocabularies, `scan_committed_json`) before anything is written; refusals name fields, never values.

## Tracer Gate

Task 1 (`ef1eb9d`) was committed, then its `<verify>` was re-run end to end (`test_eval_pooling_annotation.py` plus the import guard: 12 passed, 0 failed) before any expansion task. Result: Tracer verified end-to-end, expanding. Per the user's "approved, no more stops" choice, no interactive checkpoint was returned.

## Task Commits

1. **Task 1: pool to judgments to qrels rows (tracer)** - `ef1eb9d` (feat)
2. **Task 2 RED: annotation engine tests** - `a6367e9` (test)
3. **Task 2 GREEN: engine, round 2, exports** - `86bba40` (feat)
4. **Task 3 RED: nugget/answer/language/sample-plan tests** - `3980504` (test)
5. **Task 3 GREEN: renderers and sample plan** - `293e124` (feat)

**Plan metadata:** the SUMMARY commit (docs: complete plan), made after this file was written.

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/pooling.py` - blind group pool, to-do files, Phase 12 qrels rows (about 14 KB)
- `src/ai/wsi_ai/evaluation/annotation.py` - session, tasks, labels, sample plan, round 2, exports (about 40 KB)
- `src/ai/tests/test_eval_pooling_annotation.py` - 23 synthetic tests (toy ids, toy rankings, an inline `answer/1.0` payload)

## Decisions Made

See `key-decisions` in the frontmatter (labels shape, skip/undo semantics, earliest-round scoring, meta guard, identical raw/final handling, llm_text stratum requirement, deviations returned not raised, the language task).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing critical] write_qrels refuses a changed qrels meta**
- **Found during:** Task 1
- **Issue:** the plan merges rows by `(qid, chunk_id, round)` but says nothing about a meta that changes between runs (new index or chunker); merging would silently mix judgments made against different indexes.
- **Fix:** an existing `qrels_v1.meta.json` that differs from the supplied `QrelsMeta` raises `ValueError`; covered in `test_group_judgment_expanded_to_phase12_qrel_rows`.
- **Files modified:** `src/ai/wsi_ai/evaluation/pooling.py`
- **Committed in:** `ef1eb9d`

**2. [Rule 3 - Blocking] Shared atomic-write helpers made public in pooling**
- **Found during:** Task 2
- **Issue:** annotation needs the same atomic write and JSONL serialisation as pooling (undo rewrites the output file; exports write files). Importing private names across modules or duplicating them were the alternatives.
- **Fix:** renamed `_atomic_write_text` and `_jsonl` to public `atomic_write_text` and `jsonl_text` in `pooling.py` (Task 1 code, same plan) and added them to `__all__`.
- **Files modified:** `src/ai/wsi_ai/evaluation/pooling.py`
- **Committed in:** `86bba40`

### Plan interpretations (not deviations)

- `unjudged(pool, qrels)`: `qrels` is `group_grades` output or an iterable of `GroupJudgment` (QrelRow alone has no group id).
- `build_group_pool` takes `span_relevant` as `{group_id: chunk ids}`, with `span_relevant_by_group` as the helper that builds it from `GoldItem`s and chunk spans.
- Added helpers beyond the plan's artifact list because 17-12 needs them: `flatten_pool`, `pool_todo_name`, `span_relevant_by_group`, `relevance_item`, `judgment_from_row`, `safety_items`, `validate_labels`, `support_binary`, `contradiction_flag`, `SamplePlan`, `SYNTHETIC_M1`.
- The plan's `<context>` says `flatten_answer_text` "does NOT exist yet"; that is stale (Phase 15 was merged from dev on 2026-10-25). Task 3's precondition was re-run and passed. The function takes an `AnswerContract`, so the renderers accept an `answer/1.0` mapping (validated) or an already flattened string.
- TDD RED for the new module failed at the lazy module import (ModuleNotFoundError through the `ann` fixture) rather than on an assertion, because the module did not exist; the Task 3 RED failed on missing behaviour (missing renderers, `sample_plan`, `SAMPLE_PLAN`).
- Test-data fix during Task 3 GREEN: the inline `answer/1.0` fixture first used block id `b01-next-steps`; the contract requires the stable id for index 0 (`b00-...`). A test bug, fixed in the same commit; no library change.

**Total deviations:** 2 auto-fixed (1 Rule 2, 1 Rule 3). **Impact:** both are small and local to this plan's files; no scope creep.

## Issues Encountered

- `ruff check` on the whole `wsi_ai/evaluation/` directory (run once by mistake) reports 23 findings in older modules (`cv_analysis.py`, `report_sources.py`, `run_manifest.py`, `relevance.py` import order, others). They are pre-existing and out of scope, so they were not touched. The three files of this plan pass `ruff check`. `ruff format --check` was not applied: the repository does not use it for these modules (existing files keep long lines).

## Known Stubs

None. The three renderers added in Task 3 and every sampling branch have tests; nothing returns placeholder data.

## Threat Flags

None. The plan's register is mitigated as specified: T-17-10-01 (ids-only entries, seeded shuffle, display-whitelist tests that plant system, condition, NLI and Selene strings and assert they never reach print or prompt), T-17-10-02 (ids-only export plus `scan_committed_json`, refusal before write, no value in the error), T-17-10-03 (7-day window, forced early runs returned as deviation records). No new network endpoint or auth path was added.

## Self-Check: PASSED

- Files: `pooling.py`, `annotation.py`, `test_eval_pooling_annotation.py` exist.
- Commits `ef1eb9d`, `a6367e9`, `86bba40`, `3980504`, `293e124` are in `git log`.
- Plan verification `cd src/ai && python -m pytest -q tests/test_eval_pooling_annotation.py` passes (23 tests); with `tests/test_eval_import_guard.py` 27 pass.
- `git status --short` shows only `?? .vscode/`; STATE.md, ROADMAP.md, REQUIREMENTS.md, the two download-touched files and `data/` were not modified.

## Next Phase Readiness

- 17-11 can read `pooling.group_grades` for `score-retrieval` and `pooling.unjudged` for the `unjudged_pool` gate.
- 17-12 can wire `pool` and `annotate`: build the pool with `build_group_pool(...)` and `span_relevant_by_group`, write `pool_todo_name`/`write_pool_todo`, run `AnnotationSession` with `relevance_item`, turn rows into judgments with `judgment_from_row` and `expand_group_judgments`, then `write_qrels` and `export_ids_only`. Round 2 uses `check_round2_window` and `sample_round2`; the other tasks read candidates built with `llm_text`, `condition`, `language` and `nli` strata and pass them through `sample_plan`.
- 17-13's protocol test can compare the committed protocol against `annotation.SAMPLE_PLAN`.

---
*Phase: 17-rag-safety-systems-evaluation*
*Completed: 2026-10-26*
