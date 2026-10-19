---
phase: 13-grounded-generation-safety-engine
plan: 02
subsystem: generation
tags: [provider, ollama, fake, grounded-input, schema, evidence-pack, gates]

requires:
  - phase: 13-grounded-generation-safety-engine/13-01
    provides: errors/config/llm_specs foundation plus import-guard and R-40 session guard
  - phase: 05-runtime-paths-gpu-lease
    provides: unload_ollama_models delegation target and loopback host rule
  - phase: 07-real-data-training
    provides: model_confidence helper and INFERENCE_ID_PATTERN (never re-read)
  - phase: 11-knowledge-base-corpus-kg
    provides: text.normalize composition root and is_fixture_source gate helper
  - phase: 12-graphrag-retrieval
    provides: evidence-pack/1.0 field contract, evidence_io hashing, golden packs
provides:
  - LLMProvider protocol with frozen dataclasses plus make_provider (D-09)
  - OllamaProvider over MockTransport with deadlines/cancel/digest/probe (D-10/D-11)
  - FakeProvider with recorded calls plus the locked FAKE_SCENARIOS table (D-13)
  - FixtureRetriever plus packaged fixture packs/result/snapshot (D-58)
  - GroundedInput contract plus shared SanitizedQuestion/RouteDecision/Glossary types (D-14)
  - build_grounded_input with whitelist, markup, leak scan, quotas, R-45 gates, R-50 sha (D-08/D-15..D-20)
  - Dynamic cite-enum schema builder plus output models (D-23)
  - safety/normalize plus partial safety_texts.v1 plus attribution resolvers (D-32/D-42-partial/D-45)
affects: [13-03 (prompts/router/sanitiser consume contracts, markup, normaliser), 13-04 (pipeline consumes providers, grounding, schemas), phase-14 (GenerationRequest/Retriever seams), phase-17 (route_fn/judge hooks)]

actuals:
  tokens: 50700
  tasks: 3
  commits: 3
  plan_head_before: 7eb0a4d8b07b4209d54ba1b9cb28a8af56c3d78c
  plan_head_after: eda74b0af4054a9bd47e0d2f9d7134b935077687

tech-stack:
  added: []
  patterns: [reader-thread plus queue chat stream with injectable clock/sleep, round-robin per-intent quota with unused release, gate-first builder with refusal before chat]

key-files:
  created:
    - src/ai/wsi_ai/generation/provider.py
    - src/ai/wsi_ai/generation/ollama_provider.py
    - src/ai/wsi_ai/generation/fake_provider.py
    - src/ai/wsi_ai/generation/testing/__init__.py
    - src/ai/wsi_ai/generation/testing/fake_scenarios.py
    - src/ai/wsi_ai/generation/testing/fixture_retriever.py
    - src/ai/wsi_ai/generation/testing/packs/evidence_pack.summary.json
    - src/ai/wsi_ai/generation/testing/packs/evidence_pack.next_steps.json
    - src/ai/wsi_ai/generation/testing/packs/evidence_pack.follow_up.json
    - src/ai/wsi_ai/generation/testing/results/result.synthetic.json
    - src/ai/wsi_ai/generation/testing/sources_snapshot.synthetic.json
    - src/ai/wsi_ai/generation/safety/__init__.py
    - src/ai/wsi_ai/generation/safety/normalize.py
    - src/ai/wsi_ai/generation/contracts.py
    - src/ai/wsi_ai/generation/schema_builder.py
    - src/ai/wsi_ai/generation/attribution.py
    - src/ai/wsi_ai/generation/texts/safety_texts.v1.en.yaml
    - src/ai/wsi_ai/generation/texts/safety_texts.v1.vi.yaml
    - src/ai/wsi_ai/generation/grounding.py
    - src/ai/tests/test_generation_provider.py
    - src/ai/tests/test_generation_normalize.py
    - src/ai/tests/test_generation_schema.py
    - src/ai/tests/test_generation_grounded_input.py
    - src/ai/tests/fixtures/generation/result_trained_fixture.json
    - src/ai/tests/fixtures/generation/result_poisoned.json
    - src/ai/tests/fixtures/generation/pack_insufficient.json
    - src/ai/tests/fixtures/generation/pack_fixture_sources.json
  modified:
    - src/ai/wsi_ai/generation/safety_texts.py

key-decisions:
  - "Stream open runs inside the reader thread so first-chunk/idle/total deadlines plus cancel also cover connection setup"
  - "Cancel/deadline poll slice 0.05 s (at least as often as the 0.5 s D-10 cadence); httpx read timeout stays as a total-bound backstop"
  - "Attribution snapshot is fallback-only: consulted solely when pack publisher/language are missing, else unknown ids would fail closed on real packs"
  - "Fixture gate runs before the insufficient fallback (plan: gates first); a fixture-marked insufficient pack still needs its permission"
  - "No watermark/markup fields on GroundedBuild beyond synthetic/honesty_level/fixture: the watermark block renders in 13-06 from these flags"

patterns-established:
  - "Test doubles take an explicit allow_fake_llm constructor flag and refuse in chat/retrieve; no env reads"
  - "Fixture packs are generated once by a /tmp script, then committed as static hash-valid JSON (generator never committed)"

requirements-completed: [GEN-01, GEN-02, GEN-03]

coverage:
  - id: D1
    description: "Provider protocol, OllamaProvider over MockTransport, FakeProvider scenarios, FixtureRetriever, packaged fixtures"
    requirement: "GEN-01"
    verification:
      - kind: unit
        ref: "tests/test_generation_provider.py (36 tests: body shape, identical options, schema-None, digest/404/unreachable/version, all three timeouts, cancel, protocol errors, length, overflow, progress, six states, trust_env, no-pull, probe, unlisted tag, cache, wiring, fake scenarios/status/refusal)"
        status: pass
    human_judgment: false
  - id: D2
    description: "Shared types, normalisation, dynamic cite-enum schema, partial v1 texts, attribution resolvers"
    requirement: "GEN-03"
    verification:
      - kind: unit
        ref: "tests/test_generation_normalize.py (6 tests: NFD/NFC, tone pairs vs shared module, digits, decimal comma, stripped copy, markup)"
        status: pass
      - kind: unit
        ref: "tests/test_generation_schema.py (9 tests: cite-enum equality, inlining, language fix, specialists, extra rejection, v0-keys-preserved)"
        status: pass
    human_judgment: false
  - id: D3
    description: "Grounded-input builder with whitelist, markup, leak scan, quotas, R-45 gate matrix, R-50 sha; Phase 12 conformance green"
    requirement: "GEN-02"
    verification:
      - kind: unit
        ref: "tests/test_generation_grounded_input.py (62 tests incl. 8-combination gate matrix, zero-chat refusal, sha reorder parity with no file writes, quota/dedup/release, remap, leak TP/FP)"
        status: pass
      - kind: unit
        ref: "tests/test_retrieval_golden_packs.py::test_generation_fixture_packs_validate + ::test_golden_packs_validate_against_phase13_read_model (un-skipped)"
        status: pass
    human_judgment: false

duration: 26min
completed: 2026-10-19
status: complete
---

# Phase 13 Plan 02: Providers plus grounded input and schema Summary

**GEN-01 provider layer with MockTransport Ollama plus scripted FakeProvider, and GEN-02/GEN-03 grounded-input builder with enforced honesty gates plus dynamic cite-enum schemas — Phase 12 conformance green a wave early**

## Performance

- **Duration:** 26 min
- **Started:** 2026-10-19T15:51:00Z
- **Completed:** 2026-10-19T16:17:01Z
- **Tasks:** 3
- **Files modified:** 27 (26 created, 1 modified)

## Accomplishments

- Provider protocol with frozen dataclasses and `make_provider` (one frozen `RunnerOptions` per provider); OllamaProvider posts stream plus keep-alive plus frozen options, enforces first-chunk/idle/total deadlines with cancel polling, maps timeouts/cancel/overflow/404/unreachable, refuses post-done overflow, caches `verify_model`, probes with one GET per endpoint into six states, delegates unload lazily
- FakeProvider records every call and serves the locked scenario table including the schema-reading `normal` callable; FixtureRetriever serves the packaged packs; both refuse without `allow_fake_llm`
- Grounded-input builder copies result fields by whitelist only (calibrated-ness via `model_confidence`, fixture detection via `is_fixture_source`, hashing via `evidence_json_bytes` in memory); full 8-combination R-45 gate matrix holds with refusal before any chat call; per-intent 4-item/1200-token quotas with round-robin, dedup, unused-quota release under the 8-item cap; contiguous renumbering with KG remap; insufficient packs yield the fallback with no LLM call
- Dynamic cite-enum schemas fully inlined with fixed language and locked specialist defaults; shared `SanitizedQuestion`/`RouteDecision`/`Glossary` types round-trip; normalisation composes the shared module with no second tone table; partial v1 texts keep every v0 key with its meaning; attribution resolves over the snapshot shape with both display permissions required for snippets
- Plan verification: `pytest tests/test_generation_provider.py tests/test_generation_normalize.py tests/test_generation_schema.py tests/test_generation_grounded_input.py tests/test_retrieval_golden_packs.py` → 120 passed; both Phase 12 conformance tests run un-skipped and pass
- Full `src/ai` suite: 3220 tests, 1 pre-existing environmental failure (see Issues), 29 skipped

## Task Commits

Each task was committed atomically:

1. **Task 1: Provider protocol, OllamaProvider, FakeProvider, testing doubles** - `793f3e0` (feat)
2. **Task 2: Shared types, normalisation, schema builder, partial texts, attribution** - `3401115` (feat)
3. **Task 3: Grounded-input builder with gates, screens wiring, fixture packs** - `eda74b0` (feat)

**Plan metadata:** pending (docs: complete plan commit after STATE/ROADMAP update)

_Note: the three packaged fixture packs were generated during Task 1 (the FixtureRetriever serves them) and landed in the Task 1 commit; Task 3 consumes them unchanged._

## Files Created/Modified

- `src/ai/wsi_ai/generation/provider.py` - LLMProvider protocol, frozen dataclasses, make_provider
- `src/ai/wsi_ai/generation/ollama_provider.py` - OllamaProvider, verify_ollama_model, probe/status/placement/unload
- `src/ai/wsi_ai/generation/fake_provider.py` - FakeProvider with recorded calls and test-mode refusal
- `src/ai/wsi_ai/generation/testing/{__init__,fake_scenarios,fixture_retriever}.py` - scenario table plus the one fixture retriever
- `src/ai/wsi_ai/generation/testing/packs/*.json`, `testing/results/result.synthetic.json`, `testing/sources_snapshot.synthetic.json` - hash-valid fixture data
- `src/ai/wsi_ai/generation/safety/{__init__,normalize}.py` - normalize_for_rules plus neutralise_markup
- `src/ai/wsi_ai/generation/contracts.py` - GroundedInput plus shared request types
- `src/ai/wsi_ai/generation/schema_builder.py` - dynamic schemas plus output models
- `src/ai/wsi_ai/generation/safety_texts.py` - extended in place: load_text_set plus load_texts
- `src/ai/wsi_ai/generation/texts/safety_texts.v1.{en,vi}.yaml` - partial v1 files (v0 keys plus task/class/scope/encoder keys; VI UNVERIFIED)
- `src/ai/wsi_ai/generation/attribution.py` - resolver protocol, snapshot resolver, FixtureResolver, licence labels
- `src/ai/wsi_ai/generation/grounding.py` - EvidencePackIn plus build_grounded_input
- `src/ai/tests/test_generation_{provider,normalize,schema,grounded_input}.py` - 113 tests
- `src/ai/tests/fixtures/generation/{result_trained_fixture,result_poisoned,pack_insufficient,pack_fixture_sources}.json` - case fixtures

## Decisions Made

- Stream open runs inside the reader thread so deadlines and cancel also cover connection setup (a blocking transport otherwise wedges the main thread past the first-chunk deadline)
- Cancel/deadline poll slice 0.05 s — at least as often as the D-10 0.5 s cadence; httpx read timeout stays as a total-bound backstop only
- Attribution snapshot is fallback-only (consulted solely when pack publisher/language are missing); always consulting it would fail closed on real packs whose ids are absent from the test snapshot
- Fixture gate runs before the insufficient fallback exactly as the plan orders ("the gate matrix first"); a fixture-marked insufficient pack still needs its permission
- GroundedBuild carries `synthetic`/`honesty_level`/`fixture` plus `fallback`/`grounded_input_sha256` but no rendered watermark text: the watermark block renders in 13-06 from these flags

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered

- Full-suite regression check (`src/ai`, 3220 tests): single failure `tests/test_timm_encoders.py::test_software_versions_reports_timm_and_safetensors`, which is the declared pre-existing environmental failure (timm/safetensors not installed, install pending user approval; install forbidden in this plan). All 113 new tests pass; the 5-file plan verification (120 tests) is green; the Phase 12 conformance pair runs un-skipped.
- `FixtureRetriever.retrieve` takes no `pack_dir` per call (constructor only) and `build_grounded_input` takes no `num_ctx`: the D-20 full inequality (system plus user plus repair reserve against `num_ctx`) belongs to the 13-04 pipeline which owns settings; the builder enforces the quota/token guard that drops lowest-rank items while keeping at least one (fallback when zero remain). No code change; recorded here so the pipeline plan does not assume the guard exists in the builder.

## Known Stubs

None - no stub patterns in created/modified files (scanned for TODO/FIXME/placeholder/empty-value patterns; `or ""`/`or "unknown"` fallbacks in grounding.py are fail-closed metadata defaults, not unwired surfaces).

## Threat Flags

None - no new security surface beyond the plan's own register: T-13-03 (whitelist plus markup plus anchored scan with regression negatives, covered by the leak TP/FP tests), T-13-04 (three separate gates plus the 8-combination matrix test plus refusal before any chat call), T-13-05 (never-truncate skipping plus quota drops plus post-done overflow refusal; the pre-call num_ctx guard lands with the pipeline), T-13-SC (no install occurred).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 13-03: shared types, markup helper, normaliser, texts loader, glossary type, injection-free builder output, and the FakeProvider scenario table (including `e2e_mixed` hook) are importable torch-free
- Ready for 13-04: providers, grounding with `GroundedBuild`, schemas, and fixture packs; pipeline must enforce gates-before-chat order, the D-20 num_ctx inequality, and `route_fn`
- Watch item: `fake_scenario` key validation against `FAKE_SCENARIOS` now lives in `FakeProvider.__post_init__` (raises `GenerationConfigError`), closing the 13-01 watch item
- Watch item: VI strings in v1 texts and glossary-adjacent wording stay UNVERIFIED (Q-F) until Phase 15 UI-05

---
*Phase: 13-grounded-generation-safety-engine*
*Completed: 2026-10-19*

## Self-Check: PASSED

- All 27 key files FOUND on disk (`provider`, `make_provider`, `verify_ollama_model`, `EvidencePackIn`, `build_output_schema`, `normalize_for_rules`, `load_text_set`, `FixtureResolver` all present)
- All 3 task commits (`793f3e0`, `3401115`, `eda74b0`) are ancestors of HEAD
- Plan verification re-run: 120 passed (`test_generation_provider.py` + `test_generation_normalize.py` + `test_generation_schema.py` + `test_generation_grounded_input.py` + `test_retrieval_golden_packs.py`, conformance pair un-skipped)
