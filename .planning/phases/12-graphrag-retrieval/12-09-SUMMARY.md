---
phase: 12-graphrag-retrieval
plan: 09
subsystem: evaluation
tags: [gold-tooling, gold-schema, qrels, find-quote, resolve]

# Dependency graph
requires:
  - phase: 11-knowledge-base-corpus-kg
    provides: [NormalizedDoc and load_normalized_doc, registry with quote_in_repo permissions, resolve_quote exactly-once resolver]
  - phase: 05-training-evaluation-contracts
    provides: [run_manifest honesty levels and git_state, runtime paths]
provides:
  - gold-set/1.0 and qrels/1.0 models, load_gold_set with the 17-field GoldItem view, generated D-42 authorship labels
  - find-quote/resolve/validate/split/freeze/stats CLI proven on mini-gold fixtures (26 tests green)
affects: [12-10-gold-authoring, 17-rag-safety-systems-evaluation]

# Actuals (#2632) — pairs with the plan's `estimate` to calibrate future estimates.
actuals:
  tokens: 22000
  tasks: 2
  commits: 2
plan_head_before: d6ab426c921a79e03b1c6d32eacfad3d841dfaab
plan_head_after: 97520ac240a84ec079a7395e75aa044dc072309a

# Tech tracking
tech-stack:
  added: []
  patterns: [pydantic forbid/frozen gold models, per-item drafted_by with derived modes, fixed-seed sample/sample/choice split, frozen-manifest sha gate]

key-files:
  created:
    - src/ai/wsi_ai/evaluation/gold.py
    - src/ai/tests/test_eval_gold_set.py
    - src/ai/tests/fixtures/gold/mini_groups.jsonl
    - src/ai/tests/fixtures/gold/mini_questions.jsonl
    - src/ai/tests/fixtures/gold/mini_report_items.jsonl
    - src/ai/tests/fixtures/gold/mini_doc.json
  modified:
    - src/ai/wsi_ai/evaluation/__init__.py

key-decisions:
  - "Loader reads canonical groups/questions/report_items names with a mini_* fallback so the tooling fixtures load directly"
  - "RET-05 stays open: this plan ships the tooling slice only; 12-10 also declares RET-05 so the shared-ID gate keeps it Pending until authoring lands"
  - "Report groups carry zero nuggets (qa groups 1-4); enforced in the GoldGroup validator"
  - "resolve --rebase re-hashes quoteless spans from current text (gold_span_stale on drift); default resolve only reconciles quoted spans"

patterns-established:
  - "Gold CLI exit table: 0 ok, 1 problems found, 2 usage, 3 refused on frozen sets"
  - "Quotable-source gate accepts a Registry or a {source_id: bool} mapping so tests need no registry fixture"

requirements-completed: []  # RET-05 shared with 12-10 (authoring) — tooling slice only, stays Pending

# Coverage metadata (#1602) — one entry per shipped deliverable.
coverage:
  - id: D1
    description: "Gold/qrels models, load_gold_set with the 17-field GoldItem view, derived modes and generated D-42 labels"
    requirement: "RET-05"
    verification:
      - kind: unit
        ref: "tests/test_eval_gold_set.py#test_mini_gold_schema_valid + test_label_all_four_mode_combinations + test_phase17_gold_item_fields"
        status: pass
    human_judgment: false
  - id: D2
    description: "find-quote as retrieval-free plain string search with <=300-char excerpts"
    requirement: "RET-05"
    verification:
      - kind: unit
        ref: "tests/test_eval_gold_set.py#test_find_quote_import_purity + test_find_quote_hits_mini_doc"
        status: pass
    human_judgment: false
  - id: D3
    description: "resolve with Phase 11 resolver, rebase, unresolved/ambiguous/stale codes and kept_in_drafts"
    requirement: "RET-05"
    verification:
      - kind: unit
        ref: "tests/test_eval_gold_set.py#test_resolve_synthetic_round_trip + test_resolve_unresolved_and_ambiguous_codes + test_resolve_rebase_stale + test_resolve_kept_in_drafts"
        status: pass
    human_judgment: false
  - id: D4
    description: "validate with parallels, caps, forbidden prefixes, span re-verification, quotable gate, mode/label agreement and the frozen sha gate"
    requirement: "RET-05"
    verification:
      - kind: unit
        ref: "tests/test_eval_gold_set.py#test_validate_mini_clean_with_spans_and_registry + test_freeze_and_refusals"
        status: pass
    human_judgment: false
  - id: D5
    description: "Deterministic D-39 split at seed 1337 pinning the LUAD/LUSC/report dev sets"
    requirement: "RET-05"
    verification:
      - kind: unit
        ref: "tests/test_eval_gold_set.py#test_schema_split_seed_1337_pinned + test_split_deterministic_seed_1337"
        status: pass
    human_judgment: false
  - id: D6
    description: "freeze with manifest, pins, attestation and frozen_at plus split/freeze refusal semantics"
    requirement: "RET-05"
    verification:
      - kind: unit
        ref: "tests/test_eval_gold_set.py#test_freeze_and_refusals"
        status: pass
    human_judgment: false

# Metrics
duration: 5min
completed: 2026-10-19
status: complete
---

# Phase 12 Plan 09: Gold-Set Tooling Summary

**Gold-set tooling (models, loader, generated authorship labels, find-quote/resolve/validate/split/freeze/stats CLI) proven on mini-gold fixtures with 26 green tests and zero authored content**

## Performance

- **Duration:** 5 min
- **Started:** 2026-10-19T08:49:51Z
- **Completed:** 2026-10-19T08:54:22Z
- **Tasks:** 2
- **Files modified:** 8

## Accomplishments

- Gold/qrels models with pydantic forbid/frozen, `gold-set/1.0` schema, D-38 id patterns, per-item `drafted_by`, the 8-intent enum with retrieval_intents and expected-behavior defaults; QrelRow/QrelsMeta carry qrels/1.0 shapes and Phase 12 writes no qrels rows
- `load_gold_set` returning the denormalised 17-field GoldItem view Phase 17 expects; modes derived from `drafted_by`, labels generated from constants with `not clinician-validated` always present
- find-quote as plain NFC case-insensitive string search (no embeddings, no retriever — subprocess import guard plus AST scan); resolve with the Phase 11 resolver, rebase and unresolved/ambiguous/stale codes; non-quotable quotes stay in drafts
- validate covering schema, parallels, 300-char caps, forbidden prefixes, span re-verification, the quotable-source gate, drafted_by presence and mode/label agreement, with a frozen-manifest sha gate
- Deterministic D-39 split (seed 1337, pinned outcome reproduced on this host) and freeze with counts, file hashes, pins, modes, label, attestation and frozen_at, refusing split/freeze post-freeze
- Mini-gold fixtures (2 groups, EN/VI questions, 1 report item, 1 normalised doc) with real computed spans and hashes; no gold-set questions or nuggets authored (awaits the Q-J decision in 12-10)

## Task Commits

Each task was committed atomically:

1. **Task 1: Gold/qrels models, loader, label generator and CLI skeleton** - `1dde002` (feat)
2. **Task 2: find-quote, resolve, validate, deterministic split and freeze** - `97520ac` (feat)

**Plan metadata:** pending (docs: complete plan — next commit)

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/gold.py` - Gold/qrels models, loader, label generator, split/freeze logic, gold CLI
- `src/ai/tests/test_eval_gold_set.py` - 26 mini-gold tooling tests (16 Task 1 + 10 Task 2)
- `src/ai/tests/fixtures/gold/mini_groups.jsonl` - 1 QA + 1 report group with real spans
- `src/ai/tests/fixtures/gold/mini_questions.jsonl` - EN/VI parallel pair
- `src/ai/tests/fixtures/gold/mini_report_items.jsonl` - 1 report item (LUSC high EN)
- `src/ai/tests/fixtures/gold/mini_doc.json` - Valid NormalizedDoc containing the quoted spans
- `src/ai/wsi_ai/evaluation/__init__.py` - Docstring line for the new gold module

## Decisions Made

- Loader reads canonical names with a `mini_*` fallback (canonical wins) so the tooling fixtures load directly via `--gold-dir tests/fixtures/gold`.
- RET-05 stays open: this plan ships the tooling slice at I,S on fixtures; 12-10 declares RET-05 too, so the shared-ID gate keeps it Pending until authoring lands. `requirements-completed` is empty by design.
- Report groups carry zero nuggets while QA groups need 1–4 (CONTEXT D-37 lists 1–4 on the group without splitting by kind); enforced in the GoldGroup validator.
- `resolve --rebase` re-hashes quoteless spans from the current normalised text (`gold_span_stale` on drift); default resolve reconciles quoted spans only.

## Deviations from Plan

None - plan executed exactly as written. (Intra-plan staging only: Task 1 wired the find-quote/resolve/split/freeze subcommands to Task 2 bodies, replaced in the next commit of the same plan.)

## Issues Encountered

- Frozen-sha gate used canonical filenames while split on a mini dir records `mini_*` names, so a frozen mini set reported "hash not recorded". Fixed by checking the resolved filenames from `_gold_filenames` (Rule 1 bug, fixed in `97520ac`, proven by `test_freeze_and_refusals`).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Gold tooling complete and provably retrieval-free; the Q-J authorship decision and real authoring in 12-10 are unblocked.
- Real `validate --normalized-dir` / `resolve` / `split` / `freeze` run against `data/knowledge/normalized` and the committed registry once Phase 11 lands them (11-29..11-31 pending); tooling tests use the mini-doc fixture only.
- No blockers. No human input faked; no gold content authored.

## Self-Check: PASSED

- All 7 paths (gold.py, test file, 4 fixtures, docstring edit covered via `__init__.py`) exist on disk.
- Commits `1dde002` and `97520ac` are ancestors of HEAD; ledger count is 2.
- `tests/test_eval_gold_set.py`: 26 passed, exit 0 (full run and the Task 1 `-k` subset).

---
*Phase: 12-graphrag-retrieval*
*Completed: 2026-10-19*
