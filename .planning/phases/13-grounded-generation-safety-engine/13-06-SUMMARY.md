---
phase: 13-grounded-generation-safety-engine
plan: 06
subsystem: generation
tags: [texts, answer-contract, render, attribution]

requires:
  - phase: 13-grounded-generation-safety-engine/13-02
    provides: partial v1 texts, attribution resolvers, loader, shared formatter case file
  - phase: 13-grounded-generation-safety-engine/13-04
    provides: SafetyEngine.check_sentence plus rule ids and message keys
provides:
  - Completed texts/safety_texts.v1.{en,vi}.yaml (73 keys each) plus loader completion and v0 read-through shim
  - answer/1.0 AnswerContract with the Phase 15 deltas and locked outcome table
  - render.py with locked R-34 block orders, assert_invariants, and terminal helpers
  - Attribution completion (source_version, snippet/citation helpers) plus pinned schema snapshot
affects: [13-07 (consumes the contract shape for audit storage), 13-08 (consumes render plus terminal helpers), phase-14 (route, worker, status), phase-15 (contract, render order, texts loader)]

actuals:
  tokens: 35944
  tasks: 2
  commits: 3
  plan_head_before: 3c0d2dc5b2bea24974a4e3507ab77ba811a4fcf
  plan_head_after: 8eee01a96b99952f24f4a8da5724287d0a9c4a51

tech-stack:
  added: []
  patterns: [fixed-text allowlist pinned as an exact per-key per-language fixture, render pass-through of pipeline rules_applied with R-34 orders owned by the renderer, invariant failures recorded to safety.input_flags with the fallback as terminus]

key-files:
  created:
    - src/ai/wsi_ai/generation/answer_contract.py
    - src/ai/wsi_ai/generation/render.py
    - src/ai/tests/test_generation_texts.py
    - src/ai/tests/test_generation_render.py
    - src/ai/tests/fixtures/generation/fixed_text_expected_hits.yaml
    - src/ai/tests/fixtures/generation/answer_contract.schema.json
  modified:
    - src/ai/wsi_ai/generation/safety_texts.py
    - src/ai/wsi_ai/generation/attribution.py
    - src/ai/wsi_ai/generation/texts/safety_texts.v1.en.yaml
    - src/ai/wsi_ai/generation/texts/safety_texts.v1.vi.yaml
    - src/ai/tests/test_generation_schema.py

key-decisions:
  - "Number-bearing required content (115, filled confidence, as_at date) hits R-CITE-03 by design: M1 never grounds a number and the D-46 re-check covers LLM-owned segments only"
  - "Render carries pipeline rules_applied verbatim and never invents entries; the R-REF-01 appended entry comes from the pipeline fix, matching the engine auto-fix"
  - "Fallback contracts are the D-40 terminus and are not re-checked; violations are recorded as invariant:<rule> in safety.input_flags"
  - "VI stripped-twin TX collisions (noi dung/dung before dieu tri, lieu dung before thuoc) are avoided by rewording, never by touching the frozen 13-04 ruleset"

patterns-established:
  - "Fixed-text harness: whole filled text through check_sentence with E1 plus generic evidence, asserted exactly against the pinned fixture"
  - "Render-path AST absence: no round/Decimal, no float-precision specs, no locale imports, no *confidence* helpers, and render never names the shared formatter"

requirements-completed: [SAFE-04]

coverage:
  - id: D1
    description: "Completed v1 EN/VI texts with loader completion, v0 read-through shim, and exact rule allowlist"
    requirement: "SAFE-04"
    verification:
      - kind: unit
        ref: "tests/test_generation_texts.py (12 tests: header plus key parity, VI unverified, placeholder parity plus NFC, v0 preservation, both-file sha plus strict substitution, flat-dict access, v0 shim, 115 presence, exact allowlist match, designed-hits-only, suggested-questions shape plus non-terminal routing)"
        status: pass
    human_judgment: false
  - id: D2
    description: "answer/1.0 contract with Phase 15 deltas, locked outcome table, and pinned schema snapshot"
    requirement: "SAFE-04"
    verification:
      - kind: unit
        ref: "tests/test_generation_render.py::test_outcome_table_locked plus test_schema_snapshot_pinned plus test_raw_text_never_appears"
        status: pass
    human_judgment: false
  - id: D3
    description: "Renderer with locked R-34 orders, registry-sourced evidence, invariants, and terminal helpers"
    requirement: "SAFE-04"
    verification:
      - kind: unit
        ref: "tests/test_generation_render.py (block-order, router-template, fallback, evidence, invariant, confidence-equality, AST-absence tests)"
        status: pass
    human_judgment: false

duration: 19min
completed: 2026-10-19
status: complete
---

# Phase 13 Plan 06: Versioned texts, answer contract, and renderer Summary

**Completed bilingual v1 safety texts (73 keys, exact rule-hit allowlist), the answer/1.0 contract with locked outcomes, and the deterministic renderer with R-34 orders plus invariants — the full SAFE-04 slice in 37 new tests**

## Performance

- **Duration:** 19 min
- **Started:** 2026-10-19T18:25:21Z
- **Completed:** 2026-10-19T18:44:37Z
- **Tasks:** 2
- **Files modified:** 11

## Accomplishments

- Both `safety_texts.v1.{en,vi}.yaml` completed under the `texts/1.0` header: all 12 v0 keys kept with meaning (11 byte-identical, `synthetic_watermark` in the mandated D-42 wording), plus result statements, headings, specialist names, urgent/crisis/refusal texts, treatment frame plus safety, limitation items, disclaimers, fallback notices, watermarks, rule messages, attribution strings, closing statement, and both task entries; VI stays UNVERIFIED
- Loader completed with the thin v0 read-through shim (`load_v0_read_through`), so v0 call sites read v1 with no backend changes; both-file sha, strict substitution, review status, unverified keys, and flat-dict access all covered
- `fixed_text_expected_hits.yaml` pins the exact per-key per-language `rules_v1` hits: negated treatment-safety and refusal keys hit by design, number-bearing required content hits R-CITE-03 by design, everything else zero
- `answer_contract.py` ships the forbid `AnswerContract` (stable block ids, segment shapes, full Phase 15 evidence fields with fixture flag, safety/grounding/provenance, Phase 15 deltas, locked D-48 outcome table, raw-text exclusion) with the schema snapshot pinned byte for byte
- `attribution.py` completed with `source_version`, `select_snippet`, and `resolve_citation`
- `render.py` composes the locked D-44 orders for insight, follow-up, router templates, and fallbacks with `assert_invariants` (disclaimer, emergency-first, treatment frame, cite subset, link cleanliness, LLM-only engine re-check), failing to the `render_invariant_failed` fallback; exposes `render_router_answer` and `render_urgent_block` for Phase 14
- Every rendered confidence string equals the shared formatter output on every shared case-file row in both languages; the render path carries no local formatter (AST scan)

## Task Commits

Each task was committed atomically:

1. **Task 1: Complete v1 texts with the fixed-text rule allowlist** - `c998b6a` (feat)
2. **Task 2: Answer contract, attribution completion, renderer, and invariants** - `304df26` (feat)
3. **Verification fix: v0-keys test allows the mandated v1 watermark wording** - `8eee01a` (fix, part of Task 1 scope)

**Plan metadata:** pending (docs commit below)

## Files Created/Modified

- `src/ai/wsi_ai/generation/texts/safety_texts.v1.en.yaml` - completed v1 EN texts (73 keys)
- `src/ai/wsi_ai/generation/texts/safety_texts.v1.vi.yaml` - completed v1 VI texts (UNVERIFIED)
- `src/ai/wsi_ai/generation/safety_texts.py` - v0 read-through shim over the v1 set
- `src/ai/wsi_ai/generation/answer_contract.py` - answer/1.0 contract with locked outcomes
- `src/ai/wsi_ai/generation/render.py` - deterministic renderer with invariants
- `src/ai/wsi_ai/generation/attribution.py` - source_version plus snippet/citation helpers
- `src/ai/tests/test_generation_texts.py` - 12 texts plus allowlist tests
- `src/ai/tests/test_generation_render.py` - 25 contract plus render plus invariant tests
- `src/ai/tests/fixtures/generation/fixed_text_expected_hits.yaml` - exact allowlist fixture
- `src/ai/tests/fixtures/generation/answer_contract.schema.json` - pinned schema snapshot
- `src/ai/tests/test_generation_schema.py` - 13-02 test updated for the mandated watermark wording

## Decisions Made

- Number-bearing required content (115, filled confidence, as_at date) hits R-CITE-03 by design: M1 never grounds a number and the D-46 re-check covers LLM-owned segments only. The allowlist records these explicitly rather than gaming the harness with number-bearing evidence.
- Render carries the pipeline's `rules_applied` verbatim and never invents entries; the R-REF-01 appended entry comes from the pipeline fix, matching the engine auto-fix that fills defaults for both kinds.
- Fallback contracts are the D-40 terminus and are not re-checked; each violation is recorded as `invariant:<rule>` in `safety.input_flags`.
- VI stripped-twin TX collisions (`noi dung`/`dung` before `dieu tri`, `lieu dung` before `thuoc`) are avoided by rewording, never by touching the frozen 13-04 ruleset (whose fingerprint pins it).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] 13-02 v0-keys test contradicted the mandated v1 watermark wording**
- **Found during:** verification (full `src/ai` suite after Task 2)
- **Issue:** `test_generation_schema.py::test_v0_keys_preserved` asserted all 12 v0 keys byte-identical, but 13-06 D-42 mandates the new v1 `synthetic_watermark` wording ("SYNTHETIC MODEL — NOT A REAL PREDICTION", same meaning)
- **Fix:** updated the 13-02 test to assert 11 keys identical plus the mandated new wording in both languages
- **Files modified:** src/ai/tests/test_generation_schema.py
- **Verification:** full `src/ai` suite green except the known pre-existing timm failure
- **Committed in:** 8eee01a

---

**Total deviations:** 1 auto-fixed (1 bug: stale cross-plan test assertion).
**Impact on plan:** plan-mandated wording change; no scope creep. The frozen ruleset was deliberately left untouched.

## Issues Encountered

- Full `src/ai` suite (4425 tests): 1 failure in `test_timm_encoders.py::test_software_versions_reports_timm_and_safetensors` — pre-existing (timm/safetensors not installed on this host), not caused by this plan, left untouched.
- Backend suite: 209 passed, 20 skipped, 0 failed (run because the backend imports the touched safety-texts loader).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 13-07 can consume the contract shape for audit storage; 13-08 can consume render plus the terminal render helpers (`render_router_answer`, `render_urgent_block`, `RouterContext` field names per D-31).
- SAFE-04 is complete at I,S (single-plan requirement; no sibling declares it). GEN-01 stays open until 13-09 per the shared-ID gate.
- VI strings ship UNVERIFIED and need native review (Phase 15 UI-05); never mark them reviewed.

---
*Phase: 13-grounded-generation-safety-engine*
*Completed: 2026-10-19*
