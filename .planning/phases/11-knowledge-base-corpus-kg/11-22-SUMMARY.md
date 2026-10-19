---
phase: 11-knowledge-base-corpus-kg
plan: 22
subsystem: knowledge-base
tags: [audits, dosage-zero, registry-consistency, coverage, kg-resolution, reembed, corpus-report, honesty-labels]

# Dependency graph
requires:
  - phase: 11-knowledge-base-corpus-kg (11-06)
    provides: "dosage.scan_dosage and quarantine.scan_instruction_like layer-2 screens"
  - phase: 11-knowledge-base-corpus-kg (11-07)
    provides: "embedders.EmbedderSpec, FakeHashEmbedder, OllamaEmbedder with MockTransport"
  - phase: 11-knowledge-base-corpus-kg (11-16)
    provides: "normalize_all_active, NormalizeResult, EXCLUSION_COUNTER_KEYS"
  - phase: 11-knowledge-base-corpus-kg (11-18)
    provides: "chunk_document, build_payloads, ChunkerConfig, ChunkPayload"
  - phase: 11-knowledge-base-corpus-kg (11-20)
    provides: "compile_kg, CompiledKG, synthetic fixture KG at resolution 1.0"
  - phase: 11-knowledge-base-corpus-kg (11-21)
    provides: "SourcesSnapshot, IndexManifest readers, INDEX_ID_PATTERN"
provides:
  - "Post-build audits (audits.py): AUDIT_NAMES, AuditInputs/Results, run_audits, failed_audits"
  - "Corpus statistics report (report.py): REPORT_SCHEMA, honesty labels, build_corpus_report, report_bytes, render_report_md"
affects: [11-knowledge-base-corpus-kg (11-23, 11-25, 11-26, 11-31), 12-graphrag-retrieval, 17-release-audits]

# Actuals (#2632) — pairs with the plan's `estimate` to calibrate future estimates.
actuals:
  tokens: 15935
  tasks: 3
  commits: 3
plan_head_before: bcaf9c89bb34966907c2d26f13c9c8f9f4bf52bc
plan_head_after: f3937e0b27f4dce7e00b041eb2856ad572eaf8dd

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "frozen-dataclass audit inputs with row-i-chunks[i] vector contract"
    - "deterministic RNG sampling seeded by int(index_id[4:], 16)"
    - "Decimal ROUND_HALF_EVEN 4-place language shares over integer chunk counts"

key-files:
  created:
    - src/ai/wsi_ai/knowledge/audits.py
    - src/ai/wsi_ai/knowledge/report.py
    - src/ai/tests/test_knowledge_audits.py
    - src/ai/tests/test_knowledge_report.py
  modified: []

key-decisions:
  - "Coverage checks only sources holding >= 1 chunk; zero-chunk sources belong to the registry audit (error for non-fixture, warning for vanished fixture), keeping the Phase-17 vanish path warning-only"
  - "Re-embed threshold dispatches on embedder.spec.provider: >= 1 - 1e-6 for fake, >= 0.999 for Ollama; cosine in float64"
  - "run_audits keeps the pinned (inputs, *, reembed=True) shape; the 11-25 vector-reuse skip travels on AuditInputs.reembed_skipped_reason and reports n = 0 without failing"
  - "Report embeds audits as given and tolerates missing docs/exclusions rows as zeros; per-source tokens_embedder is None when no counts exist; kg edges counts active edges"
  - "Synthetic render refusal resolves out_path against the repo root and compares resolved containment under docs/corpus/"

patterns-established:
  - "Planted-error isolation: retext targets disjoint KG-unreferenced chunks with doc/vector/hash updates; publisher-only tamper for registry; chunk-drop plus row-drop for coverage"
  - "Ollama-threshold tests use a seeded 1024-d stored matrix with a MockTransport handler answering exact-cosine vectors per request text"

requirements-completed: [KB-05, KB-06]

# Coverage metadata (#1602) — one entry per shipped deliverable.
coverage:
  - id: D1
    description: "D-38 post-build audits with per-audit planted-error proof and deterministic re-embed sampling"
    requirement: "KB-05"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_audits.py (14 tests)"
        status: pass
    human_judgment: false
  - id: D2
    description: "D-41 corpus statistics report with honesty labels, explicit zeros, deterministic bytes and exact shares"
    requirement: "KB-06"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_report.py (8 tests)"
        status: pass
    human_judgment: false

# Metrics
duration: 17min
completed: 2026-10-19
status: complete
---

# Phase 11 Plan 22: Post-Build Audits and Corpus Report Summary

**D-38 post-build audits gating every index publish (dosage 0, registry 0, coverage 0, KG 100%, re-embed cosine bar) plus the deterministic D-41 corpus statistics report with SYNTHETIC-TESTED / REAL-VERIFIED honesty labels, both proven on the synthetic pipeline**

## Performance

- **Duration:** 17 min
- **Started:** 2026-10-19T03:45:35Z
- **Completed:** 2026-10-19T04:02:06Z
- **Tasks:** 3
- **Files modified:** 4

## Accomplishments

- `audits.py`: `AUDIT_NAMES`, `REEMBED_MIN_COSINE = 0.999`,
  `FAKE_REEMBED_TOLERANCE = 1e-6`, `NLI_BUDGET_TOKENS = 480`, frozen
  `AuditInputs` (row `i` of vectors is `chunks[i]`, plus the 11-25 reuse
  skip), pydantic `AuditResults` (per-audit values, overall `passed`,
  `fixture_source_fully_excluded` / `nli_budget_exceeded` warnings), one
  function per audit and `run_audits` / `failed_audits` in `AUDIT_NAMES`
  order. Re-embed samples `min(20, n_chunks)` rows from
  `random.Random(int(index_id[4:], 16))`, re-hashes the rebuilt embed text
  and checks cosine in float64.
- `report.py`: `REPORT_SCHEMA = "corpus-report/1.0"`,
  `honesty_label` (`SYNTHETIC-TESTED`, else `REAL-VERIFIED (real pinned
  corpus, bge-m3 digest <12hex>)` validated against `HONESTY_LEVELS`),
  `build_corpus_report` (sources sorted by id, every D-25 key explicit,
  Decimal HALF_EVEN shares, `vi_clinical_evidence`, no timestamps, absolute-path
  asserted), `report_bytes` (one canonical line) and `render_report_md`
  (metadata/counts tables only; synthetic refused under `docs/corpus/`).
- 22 tests (14 audits + 8 report) over a shared session helper that
  materialises the synthetic artifacts once per session in tmp
  (prepare → normalise → chunk → compile → fake embed); full `src/ai`
  suite green: 1883 passed, 14 pre-existing skips.
- Threats T-11-61 (layer-3 audits + planted tests), T-11-62 (re-embed
  cosine + hash check), T-11-63 (metadata/counts only + no-text and
  no-absolute-path tests), T-11-64 (honesty labels + render refusal)
  mitigated as planned.

## Task Commits

Each task was committed atomically:

1. **Task 1: Audit tracer** - `924027b` (feat)
2. **Task 2: Planted errors, sampling, thresholds** - `7b96a6b` (test)
3. **Task 3: Corpus report** - `f3937e0` (feat)

**Plan metadata:** pending `docs(11-22)` close-out commit

## Files Created/Modified

- `src/ai/wsi_ai/knowledge/audits.py` - D-38 audits, thresholds, inputs/results, run/failed entry points
- `src/ai/wsi_ai/knowledge/report.py` - D-41/D-44 corpus report, honesty labels, Markdown renderer
- `src/ai/tests/test_knowledge_audits.py` - session artifact helper + 14 audit tests
- `src/ai/tests/test_knowledge_report.py` - 8 report tests reusing the helper

## Decisions Made

- Coverage checks only sources holding ≥ 1 chunk; zero-chunk sources belong
  to the registry audit (error for non-fixture, warning for a vanished
  fixture source), keeping the Phase-17 quarantined-vanish path warning-only.
- Re-embed threshold dispatches on `embedder.spec.provider`: ≥ 1 − 1e-6 for
  the deterministic fake embedder, ≥ 0.999 for Ollama; cosine in float64.
- `run_audits` keeps the pinned `(inputs, *, reembed=True)` shape; the 11-25
  vector-reuse skip travels on `AuditInputs.reembed_skipped_reason` and
  reports `n = 0` without failing.
- The report embeds audits as given and tolerates missing docs/exclusions
  rows as zeros; per-source `tokens_embedder` is None when no counts exist;
  `kg.edges` counts active edges; skipped rows require exact
  `{id, status, reason}` mappings sorted by id.
- The synthetic render refusal resolves `out_path` against the repo root and
  compares resolved containment under `docs/corpus/`.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Retext plant broke KG resolution via content-addressed ids**
- **Found during:** Task 2 (TDD RED: `dosage`/`instruction` cases failed with `kg_resolution` too)
- **Issue:** Appending a dose/injection sentence changes the chunk text, so the
  recomputed `chunk_id` no longer matches the ids the fixture KG evidence lists.
- **Fix:** Test-only: the retext helper targets chunks that are both disjoint
  and unreferenced by any KG evidence. No production change.
- **Files modified:** `src/ai/tests/test_knowledge_audits.py`
- **Verification:** `test_each_audit_detects_planted_error[dosage|instruction]` pass with exactly one failing audit
- **Committed in:** `7b96a6b` (part of task commit)

**2. [Rule 1 - Bug] Ollama mock answered 256-d rows against a 1024-d spec**
- **Found during:** Task 2 (TDD RED: both Ollama threshold tests failed closed as `embed_failed`)
- **Issue:** The session artifacts carry 256-d fake vectors, but the Ollama
  spec requires dim 1024, so every mock response failed shape validation —
  the 0.9985 case passed for the wrong reason.
- **Fix:** Test-only: the Ollama helper builds a seeded 1024-d stored matrix
  and the MockTransport handler answers exact-cosine vectors per request text.
- **Files modified:** `src/ai/tests/test_knowledge_audits.py`
- **Verification:** `test_reembed_ollama_threshold_fail/pass` assert the cosine outcome, 14 passed
- **Committed in:** `7b96a6b` (part of task commit)

---

**Total deviations:** 2 auto-fixed (both test-construction bugs caught at RED; the tracer implementation passed GREEN first-try, mirroring the 11-21 Task 2 precedent)
**Impact on plan:** No scope creep; production modules unchanged after Task 1. No new threat surface (audits embed only through the passed-in embedder; the report writes only to an explicit `out_path`).

## Issues Encountered

- None beyond the two RED-phase test-setup bugs above, both fixed within the task.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- KB-05 audits at I,S: 11-23 calls `audits.{AuditInputs, run_audits,
  failed_audits}` at staged-validation step 9 and stores the results in the
  manifest; the `reembed_skipped_reason` contract is ready for the 11-25
  vector-reuse path.
- KB-06 report at I,S: 11-23 calls `report.{build_corpus_report,
  report_bytes}` for `corpus_report.json`; the real report is produced in
  11-31. No stubs; `failed_audits` order and the honesty vocabulary are fixed.

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-19*

## Self-Check: PASSED

- FOUND: all 4 created files plus the SUMMARY on disk.
- FOUND: commits `924027b`, `7b96a6b`, `f3937e0` (ancestors of HEAD).
- Task 1 `<verify>` (audits suite) green; `grep -c "def run_audits\|def failed_audits"` prints 2.
- Task 2 acceptance: audits suite 14 passed (≥ 12).
- Task 3 acceptance: `grep -c 'REPORT_SCHEMA = "corpus-report/1.0"'` prints 1; report + audits suites 22 passed; full `src/ai` suite exit 0 (1883 passed, 14 pre-existing skips).
- Plan `<verification>` (audits + report suites) green.
