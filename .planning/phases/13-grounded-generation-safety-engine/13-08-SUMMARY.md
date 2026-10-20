---
phase: 13-grounded-generation-safety-engine
plan: 08
subsystem: generation
tags: [pipeline, tracer, t-inj, version-pins, docs, adr]

requires:
  - phase: 13-grounded-generation-safety-engine/13-06
    provides: render plus terminal render helpers, answer/1.0 contract, attribution resolvers
  - phase: 13-grounded-generation-safety-engine/13-07
    provides: identity components, AnswerCache protocol, AuditStore write protocol
provides:
  - run_generation 10-step flow with generate_report/answer_followup/answer_router_terminal wrappers
  - 14 locked T-INJ scenarios proved end to end on doubles
  - version_pins.json with per-file shas plus the pin test
  - ADR-46/47/48 and the I+S doc close-out
affects: [13-09 (consumes the pipeline plus CLI surface for the live runs), phase-14, phase-17]

actuals:
  tokens: 37051
  tasks: 3
  commits: 3

tech-stack:
  added: []
  patterns: [provisional-then-final cache identity, mid-flow audit updates on running rows, signals-kg retrieval-method mapping]

key-files:
  created:
    - src/ai/wsi_ai/generation/pipeline.py
    - src/ai/tests/test_generation_pipeline.py
    - src/ai/tests/test_generation_injection.py
    - src/ai/tests/test_generation_versions.py
    - src/ai/tests/fixtures/generation/version_pins.json
  modified:
    - src/ai/wsi_ai/generation/audit.py
    - src/ai/wsi_ai/generation/testing/fixture_retriever.py
    - src/ai/wsi_ai/generation/testing/fake_scenarios.py
    - docs/ARCHITECTURE.md
    - docs/DECISIONS.md
    - docs/DEV_GUIDE.md
    - docs/TODO.md
    - AGENTS.md

key-decisions:
  - "Cache hits return before verify/retrieval with no audit row, empty packs, and an empty sha; the original audit/cache rows stay the provenance"
  - "Cache lookup uses a provisional synthetic flag, puts use the final build flag; equality holds in every reachable case, misses never false-hit"
  - "Retrieval method maps from pack signals.kg (the only record of KG selection), not selected_by"
  - "route_fn threads into answer_router_terminal so overrides compose through the D-31 path"
  - "Kept the 0.5.0 Ollama floor against the measured 0.32.4 server; recorded in ADR-46, never silently lowered"

patterns-established:
  - "Pipeline owns D-57 orchestration only; stage functions (builder, engine, repair, render) stay the single implementation"
  - "update_running patches running audit rows for mid-flow provenance the begin row cannot know yet"
  - "T-INJ payloads are crafted against the as-built patterns and engine-validated before the test is written"

requirements-completed: [GEN-04, SAFE-06]

coverage:
  - id: D1
    description: "End-to-end compliant EN insight on FakeProvider plus fixture packs (D-57/D-58/D-59 tracer)"
    requirement: "GEN-04"
    verification:
      - kind: unit
        ref: "tests/test_generation_pipeline.py Task-1 tests (insight_en, stage_callback, verify_model_before, keyword_only, outcome_evidence, provider_error, update_running, seam_shape)"
        status: pass
    human_judgment: false
  - id: D2
    description: "Pipeline expansion (follow-up, terminal, repair loop, errors, R3-P) plus all 14 T-INJ scenarios (D-31, D-39, D-40, D-62)"
    requirement: "SAFE-06"
    verification:
      - kind: unit
        ref: "tests/test_generation_pipeline.py Task-2 tests (15 tests: followup forms, VI, terminal, repair, redaction, fallback, cancel, cache-hit, R3-P, route_fn)"
        status: pass
      - kind: unit
        ref: "tests/test_generation_injection.py (14 tests T-INJ-01..14)"
        status: pass
    human_judgment: false
  - id: D3
    description: "Version pins with per-file shas, pin test, docs, and ADR-46/47/48 (D-64, D-65)"
    requirement: "GEN-04"
    verification:
      - kind: unit
        ref: "tests/test_generation_versions.py (pinned values, loader shas, safety-file coverage, trial-edit failures)"
        status: pass
      - kind: other
        ref: "full suites: src/ai 4537 (1 pre-existing timm fail), backend 229 green, experiments 604 (3 pre-existing drift fails), frontend vitest 71 plus clean tsc/build"
        status: pass
    human_judgment: false

duration: 34min
completed: 2026-10-19
status: complete
---

# Phase 13 Plan 08: Grounded generation pipeline plus T-INJ suite plus pins Summary

**`run_generation` wiring retrieval through render with audited provenance, all 14 T-INJ attacks proved end to end, version-pinned artifacts, and ADR-46/47/48 — the GEN-04 pipeline slice and the SAFE-06 suite slice in 41 new tests**

## Performance

- **Duration:** 34 min
- **Started:** 2026-10-19T19:06:12Z
- **Completed:** 2026-10-19T19:40:15Z
- **Tasks:** 3
- **Files modified:** 13

## Accomplishments

- `pipeline.py`: `run_generation` 10-step flow (preconditions with test-double gates, sanitise-plus-route with never-re-sanitised objects, identity plus cache lookup, verify-before-retrieval, grounded build plus screen with pre-chat fixture refusal, staged attempts, decide plus repair, render plus invariants, audited finish, canonical-sha cache put), `GenerationRequest`/`GenerationOutcome`/`TerminalAnswer`, the `Retriever` seam, keyword-only `route_fn`, and the three wrappers
- Terminal composer with mutual-exclusion errors, completed-plus-provenance-only preconditions (unknown task ids still render crisis/urgent templates), and zero-attempt audit writes with zero provider/retriever calls
- Repair-then-success, last-attempt cite redaction, validation/insufficient/evidence-dropped fallbacks, sentinel-only-in-audit, cancelled/error auditing with codes, cache-hit skipping, and the R3-P watermark shape with its refusal twin
- All 14 T-INJ scenarios end to end with zero-call terminal routing where locked (override/dose, VI/unaccented dose, ChatML, forged tags, unknown-cite plus dose, poisoned-evidence drop plus stage capture, link strip, leak routing plus capture, CJK, obfuscated doses, long input, diagnosis, negation-aware treatment, stateless follow-ups)
- `version_pins.json` (prompts, ruleset, router, texts, glossary with per-file shas incl. shared modules) with a pin test failing on unbumped changes and unlisted `safety/` files (both failure modes trialled)
- Docs plus ADR-46 (in-house engine plus router, 0.5.0 floor note), ADR-47 (grounded input, cite enum, answer/1.0), ADR-48 (audit DB, replay parity, cache identity); suite counts re-baselined everywhere

## Task Commits

Each task was committed atomically:

1. **Task 1: End-to-end compliant insight tracer** - `fc8fd5f` (feat)
2. **Task 2: Pipeline expansion plus T-INJ suite** - `c01dfb8` (feat)
3. **Task 3: Version pins, docs, and ADRs 43-45** - `8180d9e` (feat)

**Plan metadata:** pending (docs commit below, then STATE/ROADMAP)

## Files Created/Modified

- `src/ai/wsi_ai/generation/pipeline.py` - run_generation, wrappers, router-terminal composer, request/outcome types, Retriever seam
- `src/ai/tests/test_generation_pipeline.py` - 23 pipeline tests (tracer plus expansion)
- `src/ai/tests/test_generation_injection.py` - 14 T-INJ tests
- `src/ai/tests/test_generation_versions.py` - 4 pin tests
- `src/ai/tests/fixtures/generation/version_pins.json` - pinned versions plus per-file shas
- `src/ai/wsi_ai/generation/audit.py` - `update_running` mid-flow writer plus `suggested_key` on router answers
- `src/ai/wsi_ai/generation/testing/fixture_retriever.py` - `attribution_snapshot` plus `index_identity` seam methods
- `src/ai/wsi_ai/generation/testing/fake_scenarios.py` - `normal` now emits R-STRUCT-01-clean insight JSON
- `docs/ARCHITECTURE.md` - generation module row, Phase 13 flow, audit DB artifact
- `docs/DECISIONS.md` - ADR-46/47/48
- `docs/DEV_GUIDE.md` - fake-LLM flag, re-baselined suite counts, live-marker usage, R-40 note
- `docs/TODO.md` - Phase 13 I+S section with hand-offs
- `AGENTS.md` - map plus counts plus generation conventions

## Decisions Made

- Cache hits return before verify/retrieval with no audit row, empty packs, and an empty sha; the original audit/cache rows stay the provenance (documented in the module docstring; Phase 14 reuses the persisted `evidence.json`)
- Cache lookup uses a provisional synthetic flag (result-level or fixture-retriever hint), puts use the final build flag; the two agree in every reachable case, and a mismatch can only miss, never false-hit
- Retrieval `method` maps from pack `signals.kg` (the only record of KG selection), not `selected_by`
- `route_fn` threads into `answer_router_terminal` so Phase 17 overrides compose through the D-31 path
- Kept the 0.5.0 Ollama floor against the measured 0.32.4 server; recorded in ADR-46, never silently lowered

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Added `AuditStore.update_running` for mid-flow provenance**
- **Found during:** Task 1 (pipeline implementation)
- **Issue:** The audit row opens before verification but provider identity, retrieval components, grounded input, schema, and identity are learned later; `begin_request` has no update path and the D-54 columns would stay empty
- **Fix:** Added `update_running` (whitelisted columns, alias serialisation, AuditError on unknown columns or missing running rows) plus `suggested_key` on `record_router_answer`
- **Files modified:** src/ai/wsi_ai/generation/audit.py
- **Verification:** test_update_running_patches_running_rows; full audit suite green
- **Committed in:** fc8fd5f (Task 1 commit)

**2. [Rule 3 - Blocking] Added `FixtureRetriever.attribution_snapshot` plus `index_identity`**
- **Found during:** Task 1 (pipeline implementation)
- **Issue:** The plan's Retriever seam requires identity, sanitised-question retrieval, and an attribution snapshot; the one fixture retriever had only `retrieve`, so the tracer could not resolve attribution or compute ids
- **Fix:** `attribution_snapshot` serves the packaged synthetic snapshot (the same file `FixtureResolver` wraps); `index_identity` returns fixed synthetic-fixture components
- **Files modified:** src/ai/wsi_ai/generation/testing/fixture_retriever.py
- **Verification:** test_fixture_retriever_seam_shape; Phase-12 conformance pair still green
- **Committed in:** fc8fd5f (Task 1 commit)

**3. [Rule 1 - Bug] Fixed `normal_reply` to emit R-STRUCT-01-clean insight JSON**
- **Found during:** Task 1 (tracer verify: repair loop instead of accept)
- **Issue:** The `normal` scenario emitted one `what_typically_happens_next` sentence but R-STRUCT-01 needs 2–5, contradicting its D-13 "compliant JSON … pass rules_v1" contract; no existing test pinned the count
- **Fix:** Two next-steps sentences
- **Files modified:** src/ai/wsi_ai/generation/testing/fake_scenarios.py
- **Verification:** tracer accept at attempt 0; full provider suite green
- **Committed in:** fc8fd5f (Task 1 commit)

---

**Total deviations:** 3 auto-fixed (1 bug, 2 blocking)
**Impact on plan:** All three were necessary to wire the slice; no scope creep. The canned `dose_then_fixed`/`always_dose`/`diagnosis_claim_*`/`stage_claim` scenarios were deliberately left untouched (out of scope): they do not trigger their nominal as-built patterns, so the new tests use engine-validated custom payloads instead.

**Renumbered 2026-10-20 (merge with the Phase 10 branch):** the Phase 13 ADRs were first recorded as
ADR-43/44/45. Phase 10 had already used ADR-43..45 on `planning/v1-clinicgraphrag` (2026-10-19), so the
Phase 13 ADRs are ADR-46 (in-house engine + router, 0.5.0 floor note), ADR-47 (grounded input, cite enum,
answer/1.0) and ADR-48 (audit DB, replay parity). Content is unchanged; every reference was updated.

## Issues Encountered

- Full-suite failures triaged as pre-existing, not this plan's: `test_timm_encoders.py::test_software_versions_reports_timm_and_safetensors` (timm/safetensors not installed); `experiments` `test_spike_constraints` version drift (torch 2.14.1/torchvision 0.29.1/pydantic installed vs pinned 2.14.0/0.29.0/2.13.5 — environment drift, nothing installed here); Playwright unrunnable on this host (Node 18, needs 20+)
- This host has no Ollama (FakeProvider only): all generation work ran on doubles; live `-m ollama` runs are 13-09 and R-gated
- Pre-existing ruff noise in `audit.py`/`fake_scenarios.py`/`fixture_retriever.py` untouched (out of scope); new/edited code is ruff-clean

## User Setup Required

None - no external service configuration required. Note (no action needed now): new `WSI_LLM_*`/`WSI_OLLAMA_*` keys for the 13-09 generation CLI live in `.env.example`, which agents cannot edit — adding a key is a user action at 13-09 time.

## Next Phase Readiness

- 13-09 consumes the pipeline entry points, FP-corpus measurement, and version pins for the CLI plus live smoke plus quiet-window re-measure (human-gated; needs 11-31 Ollama, the digest-verified model pull, and a free GPU)
- GEN-04 and SAFE-06 tick complete with this plan via the shared-ID gate (13-07 declared GEN-04; no sibling declares SAFE-06); GEN-01 stays open until 13-09
- No blockers or concerns

---
*Phase: 13-grounded-generation-safety-engine*
*Completed: 2026-10-19*

## Self-Check: PASSED
