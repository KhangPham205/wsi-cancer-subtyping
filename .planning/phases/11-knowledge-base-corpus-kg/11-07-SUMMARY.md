---
phase: 11-knowledge-base-corpus-kg
plan: 07
subsystem: knowledge-index
tags: [embedder, ollama, bge-m3, digest-pin, fake-embedder, mocktransport]

requires:
  - phase: 11-knowledge-base-corpus-kg (11-03)
    provides: "errors.{IndexIncompatibleError, EmbedderUnavailableError, ConfigError} with D-06 reasons; resolve_ollama_host loopback rule"
  - phase: 11-knowledge-base-corpus-kg (11-04)
    provides: "registry.synthetic_corpus_allowed single switch"
provides:
  - "wsi_ai.knowledge.embedders: EmbedderSpec, EMBEDDER_SPECS, EmbedderStatus, EmbedResult, Embedder protocol, OllamaEmbedder, FakeHashEmbedder, make_embedder, FAKE_EMBEDDER_DIGEST"
  - "Digest-pinned ollama:bge-m3:567m spec (full ADR-30 digest) with loopback-only /api/tags verify and /api/embed truncate:false client"
  - "Deterministic FakeHashEmbedder for synthetic builds, switch-gated verify"
affects: [11-10 index-build, 11-26 ollama live test, 11-31 real build, phase-12 retrieval, phase-17 challenger]

actuals:
  tokens: 9435
  tasks: 3
  commits: 3
  plan_head_before: 161caa5fb7b198dd613e407cf54a2814ffb57f81
  plan_head_after: b2e8cf8f4ff537d25dde9ee587fbc38a2cdbce45

tech-stack:
  added: []
  patterns:
    - "Single private _request helper owns the path allowlist; every check fires before any transport call"
    - "Embedder errors map to domain reasons at the raise site; messages are static strings that never carry the host URL"
    - "Golden-literal pins for spec_fingerprint with a measured-once docstring rule"

key-files:
  created:
    - src/ai/wsi_ai/knowledge/embedders.py
    - src/ai/tests/test_knowledge_embedders.py
  modified: []

key-decisions:
  - "Full bge-m3 digest lives once as BGE_M3_567M_DIGEST; EMBEDDER_SPECS references the constant so the acceptance grep counts exactly 1"
  - "OllamaEmbedder.verify returns the pinned spec digest in EmbedderStatus (not the observed one), so status always states what was pinned"
  - "embed_documents requires prompt_eval_count as a non-negative int when batch_size == 1 and returns token_counts None otherwise (fail-closed token accounting)"
  - "Non-allowlisted internal paths raise ConfigError invalid_value before any transport call, keeping every failure in the KnowledgeError family"

patterns-established:
  - "TDD tasks commit test() RED then feat() GREEN; tracer commits once"

requirements-completed: [KB-05]

coverage:
  - id: D1
    description: "EmbedderSpec registry pinning the full ADR-30 bge-m3 digest, dim 1024, templates and MIT licence; spec_fingerprint pins; make_embedder device mapping"
    requirement: KB-05
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_embedders.py#test_embedder_specs_full_digest"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_embedders.py#test_spec_fingerprint_stable"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_embedders.py#test_make_embedder_cpu_gpu_options"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_embedders.py#test_specs_open_for_challenger"
        status: pass
    human_judgment: false
  - id: D2
    description: "FakeHashEmbedder deterministic across calls and processes, unit-norm float32, whole-text fallback, switch-gated verify"
    requirement: KB-05
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_embedders.py#test_fake_deterministic_and_normalised"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_embedders.py#test_fake_deterministic_across_processes"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_embedders.py#test_fake_verify_requires_switch"
        status: pass
    human_judgment: false
  - id: D3
    description: "OllamaEmbedder loopback-only allowlisted client: truncate false bodies, sha256-prefix-stripped verify, fail-closed response checks and error mapping"
    requirement: KB-05
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_embedders.py#test_embed_body_truncate_false_and_options"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_embedders.py#test_verify_digest_prefix_stripped"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_embedders.py#test_digest_mismatch_and_missing"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_embedders.py#test_unreachable_llm_unavailable"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_embedders.py#test_queries_single_request"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_embedders.py#test_bad_dim_nonfinite_norm_rejected"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_embedders.py#test_input_too_long_400"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_embedders.py#test_batch_size_1_token_counts"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_embedders.py#test_never_calls_pull_chat_generate"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_embedders.py#test_non_loopback_host_rejected"
        status: pass
    human_judgment: false

duration: 22 min
completed: 2026-10-18
status: complete
---

# Phase 11 Plan 07: Embedder Layer Summary

**Digest-pinned bge-m3 Ollama client with allowlisted loopback requests plus a deterministic switch-gated fake embedder for synthetic builds**

## Performance

- **Duration:** 22 min
- **Started:** 2026-10-18T17:28:18Z
- **Completed:** 2026-10-18T17:49:49Z
- **Tasks:** 3
- **Files modified:** 2

## Accomplishments

- EmbedderSpec registry with the full 64-hex ADR-30 bge-m3 digest, FakeHashEmbedder and make_embedder (KB-05)
- OllamaEmbedder talking only to loopback `/api/tags` + `/api/embed` with `truncate: false`, digest-prefix-stripped verify and fail-closed response checks
- make_embedder device/keep-alive mapping with golden spec-fingerprint pins and a Phase-17 challenger extension test
- 18/18 embedder tests pass; full src/ai suite 1602 passed, 14 skipped, 0 failures

## Task Commits

Each task was committed atomically:

1. **Task 1: Embedder tracer** - `6378e3d` (feat)
2. **Task 2: OllamaEmbedder** - `a5270ed` (feat)
3. **Task 3: make_embedder options and fingerprint pins** - `b2e8cf8` (feat)

**Plan metadata:** pending final docs commit (see Task Commits after STATE/ROADMAP update)

## Files Created/Modified

- `src/ai/wsi_ai/knowledge/embedders.py` - EmbedderSpec, EMBEDDER_SPECS, EmbedderStatus, EmbedResult, Embedder protocol, OllamaEmbedder, FakeHashEmbedder, make_embedder, FAKE_EMBEDDER_DIGEST
- `src/ai/tests/test_knowledge_embedders.py` - MockTransport and determinism tests (18 tests)

## Decisions Made

- Full bge-m3 digest lives once as BGE_M3_567M_DIGEST; EMBEDDER_SPECS references the constant so the acceptance grep counts exactly 1
- OllamaEmbedder.verify returns the pinned spec digest in EmbedderStatus, so status always states what was pinned
- embed_documents requires prompt_eval_count as a non-negative int when batch_size == 1 and returns token_counts None otherwise
- Non-allowlisted internal paths raise ConfigError invalid_value before any transport call

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered

- NaN test vector could not be built with `httpx.Response(json=...)` (httpx encodes JSON strictly and rejects NaN): hand-built the raw response content with a `NaN` token instead, which `response.json()` still parses. Test-only fix, no production impact.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- KB-05 embedder layer ready for 11-10 (index build) and the 11-26 live `-m ollama` test / 11-31 real build
- A re-pulled or swapped bge-m3 surfaces as embedder_mismatch; non-loopback hosts are refused at construction

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-18*

## Self-Check: PASSED
