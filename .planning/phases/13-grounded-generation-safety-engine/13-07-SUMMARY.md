---
phase: 13-grounded-generation-safety-engine
plan: 07
subsystem: generation
tags: [identity, versions, cache, audit, replay]

requires:
  - phase: 13-grounded-generation-safety-engine/13-05
    provides: repair.decide decision parity for replay
  - phase: 13-grounded-generation-safety-engine/13-06
    provides: answer/1.0 contract shape for audit storage and cache values
provides:
  - Deterministic ins_/ans_/gen_ identities over the full component set with terminal reduced-set ids
  - GENERATION_VERSIONS eight locked versions plus lru-cached name-at-sha12 fingerprints
  - AnswerCache exact-equality protocol plus MemoryAnswerCache
  - Append-only AuditStore with the locked three-table schema, triggers, and write protocol
  - replay_request offline parity with sha-drift and raw-off refusal
affects: [13-08 (consumes ids, cache protocol, audit store for the pipeline), phase-14 (consumes finish_orphaned and version fingerprints)]

actuals:
  tokens: 28917
  tasks: 3
  commits: 3
  plan_head_before: ba82e9ce3252a394f5094dab8bb65308905f0a86
  plan_head_after: 11de5314a53a7d2aef4e63b58fdc3f4602721231

tech-stack:
  added: []
  patterns: [canonical-JSON identity hashing shared with evidence_io, frozen-row trigger immutability, per-attempt recompute parity]

key-files:
  created:
    - src/ai/wsi_ai/generation/identity.py
    - src/ai/wsi_ai/generation/versions.py
    - src/ai/wsi_ai/generation/cache.py
    - src/ai/wsi_ai/generation/audit.py
    - src/ai/wsi_ai/generation/replay.py
    - src/ai/tests/test_generation_identity_versions.py
    - src/ai/tests/test_generation_audit.py
  modified: []

key-decisions:
  - "Five retrieval components are index_id/kg_version/qf_version/retriever_version/embedding_model_id with retrieval_signature alongside, so retriever and formulation bumps both change ins_/ans_"
  - "Router-terminal ids hash the reduced eight-field set with settings and index inputs ignored, proving no-index/no-LLM availability by construction"
  - "Audit stores engine rule actions on verdict rows and repair decisions on attempt rows, keeping the decide outcome out of filter_verdicts"
  - "Replay reports mismatches per attempt and refuses only on drift, raw-off, or unknown requests, so Phase 17 can wrap it as a checker"

patterns-established:
  - "Identity via canonical_json_bytes over a frozen dataclass dict, mirroring knowledge/identity and feature_store id shapes"
  - "Audit discipline copied from workers/job_store: WAL, busy_timeout 30000, short connections, BEGIN IMMEDIATE, gen_-prefixed ids"
  - "Replay parity as recompute-and-compare with zero-mismatch assertions, no stored-truth trust"

requirements-completed: [GEN-04, SAFE-05]

coverage:
  - id: D1
    description: "Deterministic identity, version fingerprints, and the cache seam (D-50, D-51, D-52)"
    requirement: "GEN-04"
    verification:
      - kind: unit
        ref: "tests/test_generation_identity_versions.py (45 tests: id patterns, per-component sensitivity, five-component sensitivity, retriever/formulation bumps, terminal independence, exact-match cache, locked versions, fingerprint key set)"
        status: pass
    human_judgment: false
  - id: D2
    description: "Append-only audit store with the locked schema (D-53, D-54, D-55)"
    requirement: "SAFE-05"
    verification:
      - kind: unit
        ref: "tests/test_generation_audit.py non-replay tests (schema version plus locked columns plus indexes, newer-DB refusal, delete/update trigger rejection, finalised immutability, raw gating, two-process writers, zero-attempt router rows, engine-action storage, provenance, orphaned scoping)"
        status: pass
    human_judgment: false
  - id: D3
    description: "Offline replay parity with sha-drift refusal (D-56)"
    requirement: "SAFE-05"
    verification:
      - kind: unit
        ref: "tests/test_generation_audit.py replay tests (multi-attempt parity identity, drop/fallback decision parity, decision-drift detection, ruleset/prompt/glossary drift refusal, raw-off refusal, router-answer empty replay)"
        status: pass
    human_judgment: false

duration: 15min
completed: 2026-10-19
status: complete
---

# Phase 13 Plan 07: Identity, audit, and replay Summary

**Deterministic ins_/ans_ identities over every versioned input, the eight locked generation versions, an exact-match cache seam, an append-only SQLite audit with tamper-evident triggers, and offline replay parity — the GEN-04 cache-identity slice and the full SAFE-05 slice in 71 new tests**

## Performance

- **Duration:** 15 min
- **Started:** 2026-10-19T18:47:15Z
- **Completed:** 2026-10-19T19:02:15Z
- **Tasks:** 3
- **Files modified:** 7

## Accomplishments

- `identity.py`: `IdentityComponents` (22 fields incl. the five retrieval components plus the formulation signature, version-at-sha ruleset/router/prompt/glossary/texts, pinned LLM digest, options hash, synthetic flag, question marker), `components_for` with null-router/null-question insights and the reduced router-terminal set needing no index or LLM, `ins_`/`ans_` constructors over canonical JSON bytes, `gen_` request ids, and the locked id patterns
- `versions.py`: `GENERATION_VERSIONS` with the eight locked strings read from their owner modules, plus lru-cached `version_fingerprints()` returning `name@sha12` for ruleset, router, prompts, texts, and glossary
- `cache.py`: `AnswerCache` protocol (exact-equality hit with `cache_identity_mismatch` logging; `put` carrying the canonical evidence sha a persistent cache must reproduce byte for byte) plus `MemoryAnswerCache`; Phase 13 writes no answer files
- `audit.py`: `AuditStore` opening the assistant-dir DB (parent created, WAL, 30 s busy timeout, short connections, immediate transactions, `user_version` v1 with newer-DB refusal), the three locked tables with the inference and rule indexes, delete-rejecting plus finalised-freezing triggers, the begin/start/finish/verdicts/finish protocol with zero-attempt `record_router_answer` and `finish_orphaned` job scoping, and env/HEAD version-commit provenance with no subprocesses; raw text stored only when enabled and read only by replay
- `replay.py`: `replay_request` re-parsing every stored raw attempt with the current engine, refusing on ruleset/prompt/glossary sha drift or disabled raw storage, and reporting zero verdict plus decision mismatches (verdict tuples plus re-applied `decide` against stored verdict/decision JSON)
- Plan verification green: `tests/test_generation_identity_versions.py` plus `tests/test_generation_audit.py` — 71 passed; full `src/ai` suite: 4496 tests with only the two known pre-existing failures (timm/safetensors versions uninstalled; one-off GDC doubles flake that passes in isolation)

## Task Commits

Each task was committed atomically:

1. **Task 1: Deterministic identity, version fingerprints, and the cache seam** - `0d31d22` (feat)
2. **Task 2: Append-only audit store with the locked schema** - `d1d3034` (feat)
3. **Task 3: Offline replay parity** - `11de531` (feat)

**Plan metadata:** pending (docs commit below)

## Files Created/Modified

- `src/ai/wsi_ai/generation/identity.py` - IdentityComponents, components_for, ins/ans/gen constructors, options_hash
- `src/ai/wsi_ai/generation/versions.py` - GENERATION_VERSIONS plus version_fingerprints
- `src/ai/wsi_ai/generation/cache.py` - AnswerCache protocol plus MemoryAnswerCache
- `src/ai/wsi_ai/generation/audit.py` - AuditStore with locked DDL, triggers, write protocol, readers
- `src/ai/wsi_ai/generation/replay.py` - replay_request plus AttemptReplay
- `src/ai/tests/test_generation_identity_versions.py` - 45 identity/version/cache tests
- `src/ai/tests/test_generation_audit.py` - 26 audit plus replay tests

## Decisions Made

- Five retrieval components are index_id/kg_version/qf_version/retriever_version/embedding_model_id with retrieval_signature alongside, so retriever and formulation bumps both change ins_/ans_
- Router-terminal ids hash the reduced eight-field set with settings and index inputs ignored, proving no-index/no-LLM availability by construction
- Audit stores engine rule actions on verdict rows and repair decisions on attempt rows, keeping the decide outcome out of filter_verdicts
- Replay reports mismatches per attempt and refuses only on drift, raw-off, or unknown requests, so Phase 17 can wrap it as a checker

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered

- Full-suite failures triaged as pre-existing, not this plan's: `test_timm_encoders.py::test_software_versions_reports_timm_and_safetensors` (timm/safetensors not installed, listed in the dispatch brief) and `test_gdc_test_doubles.py::test_data_requests_are_recorded_with_range_and_accept_encoding` (passes in isolation; matches the 12-08 SUMMARY's documented one-off flake; zero code overlap — this plan adds new files only and its tests run alphabetically after the GDC file)
- Empty-table DELETE/UPDATE fires no trigger by construction, so the append-only tests seed violating-sentence rows first (test design, not a product gap)

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 13-08 consumes `components_for`/`compute_insight_id`/`compute_answer_id`, the `AnswerCache` protocol, and `AuditStore` (incl. `finish_orphaned`) for the pipeline; Phase 14 consumes the same plus `version_fingerprints`
- GEN-04 stays open until 13-08 (shared-ID gate); SAFE-05 is complete with this plan
- No blockers or concerns

---
*Phase: 13-grounded-generation-safety-engine*
*Completed: 2026-10-19*

## Self-Check: PASSED
