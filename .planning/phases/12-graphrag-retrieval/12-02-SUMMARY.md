---
phase: 12-graphrag-retrieval
plan: 02
subsystem: retrieval
tags: [linking, alias-index, question-normalisation, vi-normalisation, xr-14]

# Dependency graph
requires:
  - phase: 11-knowledge-base-corpus-kg
    provides: [text/normalize alias_key primitives, KG compile with alias-collision rejection, alias_collisions fixtures, build_synthetic_index plus index-corruption helpers]
  - phase: 12-graphrag-retrieval-plan-01
    provides: [retrieval errors trio, RetrieverConfig.question_max_chars, knowledge_io seam, synthetic KG fixture]
provides:
  - D-11 question normalisation with cap, empty rejection and question_sha256
  - D-12 AliasIndex over both languages plus multisyllable VI stripped keys with alias_collision assertion
  - D-13 link_entities with longest-first/leftmost matching and stripped fallback on uncovered spans
  - XR-14 triple-outcome collision tests plus tolerance-identifier and second-normaliser absence guards
affects: [12-03-formulation, 12-05-index-open, 12-06-kg-proof, 13-grounded-generation]

# Actuals (#2632) — pairs with the plan's `estimate` to calibrate future estimates.
actuals:
  tokens: 6377
  tasks: 2
  commits: 2

# Tech tracking
tech-stack:
  added: []
  patterns: [span-enumeration linking through the imported alias_key, per-fixture triple-outcome collision tests]

key-files:
  created:
    - src/ai/wsi_ai/retrieval/linking.py
    - src/ai/tests/test_retrieval_linking.py
  modified: []

key-decisions:
  - "Token-span enumeration keyed through the imported alias_key instead of literal key regexes: separator-dropped marker variants (ttf-1 vs ttf1) cannot match literally without re-implementing marker joining, so each candidate span is keyed with the single Phase 11 function"
  - "Open leg of the XR-14 test runs through the knowledge_io seam (Phase 11 public opener), not the 12-05 wrapper, which is still the 12-01 honest placeholder; 12-05 re-runs the same rows through the wrapper"
  - "One entry per node keeping the earliest span; output ordered by (start, node_id)"

patterns-established:
  - "Linking reuses alias_key/stripped_alias_key on candidate spans, so any normaliser change propagates without a second implementation"

requirements-completed: [RET-02]

# Coverage metadata (#1602) — one entry per shipped deliverable.
coverage:
  - id: D1
    description: "D-11 question normalisation (NFC, invisible-strip, collapse, strip, 1000-char cap, empty rejection, question_sha256)"
    requirement: "RET-02"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_linking.py#test_question_nfc_composes"
        status: pass
      - kind: unit
        ref: "tests/test_retrieval_linking.py#test_question_caps_at_max_chars"
        status: pass
      - kind: unit
        ref: "tests/test_retrieval_linking.py#test_question_empty_rejected"
        status: pass
    human_judgment: false
  - id: D2
    description: "D-12/D-13 AliasIndex plus link_entities: acceptance pairs, p40 boundary, longest-wins, VI variants, stripped fallback, EN/VI same-node"
    requirement: "RET-02"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_linking.py#test_marker_token_variants_link_same_node"
        status: pass
      - kind: unit
        ref: "tests/test_retrieval_linking.py#test_alias_keys_match_kg_compile_normaliser"
        status: pass
    human_judgment: false
  - id: D3
    description: "XR-14 triple-outcome collision tests, Phase 11 build consumer test, and absence guards"
    requirement: "RET-02"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_linking.py#test_alias_collision_same_outcome_compile_open_link"
        status: pass
      - kind: unit
        ref: "tests/test_retrieval_linking.py#test_no_collision_tolerance_identifier"
        status: pass
    human_judgment: false

# Metrics
duration: 2min
completed: 2026-10-19
status: complete
plan_head_before: e50b43ad986b1a0708d46a9065275e40b0d72056
plan_head_after: c09be986d90b08933e7f5cb4e36058c68afa0b9a
---

# Phase 12 Plan 02: Linking and Alias Collisions Summary

**EN/VI question normalisation plus AliasIndex and longest-first link_entities through the single Phase 11 alias_key, with XR-14 same-outcome collision tests green on all three fixture kinds.**

## Performance

- **Duration:** 2 min
- **Started:** 2026-10-19T09:00:15Z
- **Completed:** 2026-10-19T09:02:23Z
- **Tasks:** 2
- **Files modified:** 2

## Accomplishments

- D-11 normaliser on the imported Phase 11 primitives with the 1000-char cap, empty rejection and `question_sha256`.
- D-12 `AliasIndex.build` over every EN/VI name and alias plus multisyllable VI stripped keys; a second node for a key raises the re-exported `IndexIncompatibleError("alias_collision")`.
- D-13 `link_entities` with longest-first/leftmost span claiming, stripped fallback on uncovered spans only, both tables always run, one entry per node ordered by `(start, node_id)`.
- XR-14 triple-outcome tests green for per-language, cross-language and stripped-key fixtures; absence guards prove no tolerance identifier and no second normaliser.

## Task Commits

Each task was committed atomically:

1. **Task 1: Question normalisation plus AliasIndex and link_entities end-to-end** - `886fbf9` (feat)
2. **Task 2: XR-14 triple-outcome collision tests and the no-second-normaliser guards** - `c09be98` (test)

**Plan metadata:** this SUMMARY commit (docs: complete plan, recorded below)

## Files Created/Modified

- `src/ai/wsi_ai/retrieval/linking.py` - `normalize_question`, `AliasIndex`, `link_entities`, `LinkedEntity`, re-exported `alias_key`
- `src/ai/tests/test_retrieval_linking.py` - 21 tests: normalisation, acceptance pairs, XR-14 outcomes, parity, absence guards

## Decisions Made

- Token-span enumeration keyed through the imported `alias_key` instead of literal `(?<!\w)key(?!\w)` regexes on folded text: a literal regex cannot match separator-dropped marker variants (`ttf-1` vs key `ttf1`) without re-implementing the marker joining that R-31 forbids duplicating. Each candidate token span is keyed with the single Phase 11 function, which preserves the specified longest-first/leftmost order and word boundaries (token spans are word-bounded; verified by the p40/p400 tests).
- The XR-14 open leg runs through the `knowledge_io` seam (Phase 11's public opener), the exact check the 12-05 wrapper will delegate to; the wrapper itself is still the 12-01 honest placeholder, so the seam carries this leg until 12-05 re-runs the same rows through it (see deviations).
- One entry per node keeps the earliest span (ties: longest), ordered by `(start, node_id)`; `start`/`end` are character offsets into the normalised question.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Open leg through the seam instead of the 12-05 wrapper**
- **Found during:** Task 2 (XR-14 triple-outcome test)
- **Issue:** The plan's triple-outcome test names "the 12-05 wrapper open", but `open_rag_index` is still the 12-01 honest placeholder (12-05 has not run); calling it cannot raise `alias_collision`.
- **Fix:** The open leg builds a Phase 11 synthetic index, injects each colliding fixture pair with `apply_index_corruption`, and opens it through the `knowledge_io` seam — the public opener whose check the wrapper delegates to unchanged. Asserts the same re-exported class object, reason and error code. 12-05's failure-matrix test subsumes this leg through the wrapper.
- **Files modified:** src/ai/tests/test_retrieval_linking.py
- **Verification:** `test_alias_collision_same_outcome_compile_open_link` passes for all three kinds; class identity `is` asserted.
- **Committed in:** c09be98 (part of task commit)

---

**Total deviations:** 1 auto-fixed (1 blocking-ordering)
**Impact on plan:** The open outcome is proven through the identical check the wrapper delegates to; no scope creep and no second implementation.

## Issues Encountered

- A first-draft NFC test used a hand-written decomposition (`Sư + combining horn`, `pane + combining circumflex`) whose NFC form keeps those marks; replaced with a `unicodedata.normalize("NFD", ...)` round-trip so the test asserts NFC rather than diacritic removal.
- The absence-guard negative control (planted tolerance identifier) fails the suite as required, then was reverted; `linking.py` is byte-identical to its Task 1 commit.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 12-03 (formulation): `normalize_question` with `question_sha256`, `link_entities` anchor input and `LinkedEntity` spans are landed and tested.
- Ready for 12-05 (index open): the seam-level open outcome is proven; the wrapper matrix test can reuse the same three fixture kinds.
- Watch item: `AliasIndex.build` takes any node model with `name`/`aliases`; 12-06+ callers pass the loaded KG file or compiled model without trusting the precomputed index.

## Self-Check: PASSED

- Both created files exist on disk (`[ -f ]` each).
- Both commits are ancestors of HEAD (`886fbf9`, `c09be98`).
- Plan verification re-run green on the committed tree: 21 linking tests passed, 0 skipped (`--junitxml` evidence); full retrieval set 84 passed, 0 skipped.
- `pytest -rs` reports zero skipped; the parity assertion compares function identity with no skip marker.
- `.planning/milestone.lock` untouched (excluded from every commit).

---
*Phase: 12-graphrag-retrieval*
*Completed: 2026-10-19*
