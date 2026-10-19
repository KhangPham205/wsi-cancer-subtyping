---
phase: 11-knowledge-base-corpus-kg
plan: 20
subsystem: knowledge-base
tags: [kg-compile, kg-compiled-1.0, quote-to-chunk-mapping, kg-version, alias-index, kg-cli, find-quote]

# Dependency graph
requires:
  - phase: 11-knowledge-base-corpus-kg (11-19)
    provides: "kg-schema/1.0 models, validate_kg, node_alias_keys, alias_collisions, RELATIONS"
  - phase: 11-knowledge-base-corpus-kg (11-18)
    provides: "chunk_document, build_payloads, ChunkerConfig, ChunkPayload char ranges"
  - phase: 11-knowledge-base-corpus-kg (11-16)
    provides: "normalize_source, normalize_all_active, load_normalized_doc"
  - phase: 11-knowledge-base-corpus-kg (11-15)
    provides: "prepare_synthetic_knowledge packaged synthetic corpus"
  - phase: 11-knowledge-base-corpus-kg (11-21)
    provides: "read_index_manifest, iter_chunk_rows, INDEX_ID_PATTERN readers"
  - phase: 11-knowledge-base-corpus-kg (11-05)
    provides: "load_glossary_file, cli groups, errors.run_cli"
  - phase: 11-knowledge-base-corpus-kg (11-02)
    provides: "canonical_json_bytes/line, sha256_hex, alias_key, TEXTNORM_VERSION"
provides:
  - "KG compile (kg.py): KG_COMPILER_VERSION, CompiledKG, compute_kg_version, compile_kg, compiled_kg_bytes, load_compiled_kg, validate_compiled_kg, glossary_vi_warnings"
  - "Fixture KG testing/corpus/knowledge/kg/synthetic_kb.kg.yaml compiling at resolution rate 1.0"
  - "kg validate | find-quote CLI (kg.py + cli.py umbrella group)"
affects: [11-knowledge-base-corpus-kg (11-23, 11-30), 12-graphrag-retrieval, 17-release-audits]

# Actuals (#2632) — pairs with the plan's `estimate` to calibrate future estimates.
actuals:
  tokens: 22861
  tasks: 3
  commits: 3
plan_head_before: 48adade7ff33e33ee54ae28ae7a96ed78249c9f3
plan_head_after: 8c0b07f5b576b24c2b4672b9a956db1a3b126e61

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "exact-once quote resolution with edge-remapped KgValidationError issues (exit 3)"
    - "formatting-independent kg_version over NFC canonical validated-model bytes"
    - "shared add_kg_commands flag definition for standalone and umbrella parsers"

key-files:
  created:
    - src/ai/wsi_ai/knowledge/testing/corpus/knowledge/kg/synthetic_kb.kg.yaml
    - src/ai/tests/test_knowledge_kg_compile.py
    - src/ai/tests/test_knowledge_kg_cli.py
  modified:
    - src/ai/wsi_ai/knowledge/kg.py
    - src/ai/wsi_ai/knowledge/cli.py
    - src/ai/wsi_ai/knowledge/testing/corpus/knowledge/sources.yaml

key-decisions:
  - "compile_kg validates with allow_proposed=True, then skips proposed edges with a kg_unreviewed_edges:<n> warning; retired edges compile evidence-free"
  - "kg_version is kg_ + sha256(canonical validated-model bytes in NFC); YAML comments, key order and formatting never change it"
  - "synthetic registry template gains display_allowed:true (V7-consistent) so fixture evidence is quotable"
  - "find-quote human context goes to stderr, machine JSON to stdout; the command writes no file"
  - "kg CLI shares one flag definition (add_kg_commands) between the standalone and umbrella parsers so cli kg --help lists sub-commands"

patterns-established:
  - "Span-to-chunk mapping by overlap (chunk_ids) vs whole containment (chunk_ids_full), ordered by (source_id, chunk_ordinal)"
  - "Open-time re-verification via validate_compiled_kg (version shape, chunk existence, recomputed D-08 collisions)"

requirements-completed: [KG-01]

# Coverage metadata (#1602) — one entry per shipped deliverable. Drives DETERMINISTIC UAT routing in verify-work.
coverage:
  - id: D1
    description: "KG compile to canonical kg-compiled/1.0 (resolved chunk ids, alias index, formatting-independent kg_version, re-verifier)"
    requirement: "KG-01"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_kg_compile.py (13 tests)"
        status: pass
    human_judgment: false
  - id: D2
    description: "Synthetic fixture KG (12 nodes, 14 edges, every relation, retired + proposed) compiling at resolution rate 1.0 on the prepared synthetic corpus"
    requirement: "KG-01"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_kg_compile.py#test_compile_synthetic_resolution_rate_1"
        status: pass
    human_judgment: false
  - id: D3
    description: "kg validate | find-quote CLI with glossary VI warning and --compiled index check"
    requirement: "KG-01"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_kg_cli.py (8 tests)"
        status: pass
    human_judgment: false

# Metrics
duration: 15min
completed: 2026-10-19
status: complete
---

# Phase 11 Plan 20: KG Compile and Curator CLI Summary

**KG compile to canonical `kg-compiled/1.0` with exact-once quote-to-chunk resolution and a formatting-independent `kg_version`, plus the `kg validate | find-quote` curator CLI and a 12-node synthetic fixture KG resolving 100% on the prepared synthetic corpus**

## Performance

- **Duration:** 15 min
- **Started:** 2026-10-19T03:28:31Z
- **Completed:** 2026-10-19T03:43:46Z
- **Tasks:** 3
- **Files modified:** 6

## Accomplishments

- `kg.py` compile core: `KG_COMPILER_VERSION = "kgc-1.0.0"`, `COMPILED_SCHEMA = "kg-compiled/1.0"`,
  `CompiledKG` (+ nested node/edge/evidence/alias-entry/relation/counts models), `compute_kg_version`,
  `compile_kg`, `compiled_kg_bytes`, `load_compiled_kg`, `validate_compiled_kg`, `glossary_vi_warnings`.
- Fixture `synthetic_kb.kg.yaml`: 12 nodes, 14 edges (12 active covering all 8 relations, a 3-step
  `next_step` chain, 1 retired, 1 proposed), verbatim kept-block quotes, fictional-human reviewers,
  `curated_by: claude-assisted`, EN hyphen (`TTF-1`) and VI old-style tone (`hoá`) alias variants.
- CLI: `kg validate` (default corpus path, `--resolve` via `load_normalized_doc` + default chunks +
  bge-m3 template, `--v1-size`, `--allow-proposed`, `--compiled idx_…` via the 11-21 readers, exits
  0 or 3) and `kg find-quote` (count, offsets, section path, ±80-char context on stderr, machine JSON
  on stdout, no file written); `glossary_vi_missing` warns at exit 0.
- Full `src/ai` suite: 1861 passed, 14 skipped; backend suite: 148 passed, 18 skipped.

## Task Commits

Each task was committed atomically:

1. **Task 1: Compile tracer** - `24fdf4f` (feat)
2. **Task 2: Retired/proposed/alias/version/identity/re-verify** - `2a2450f` (test)
3. **Task 3: kg validate and find-quote CLI** - `8c0b07f` (feat)

**Plan metadata:** pending `docs(11-20)` commit (STATE.md, ROADMAP.md, this SUMMARY).

## Files Created/Modified

- `src/ai/wsi_ai/knowledge/kg.py` - compile models and functions plus the `kg` CLI (parser, validate, find-quote)
- `src/ai/wsi_ai/knowledge/cli.py` - `kg` umbrella group sharing one flag definition
- `src/ai/wsi_ai/knowledge/testing/corpus/knowledge/kg/synthetic_kb.kg.yaml` - fixture KG (new)
- `src/ai/wsi_ai/knowledge/testing/corpus/knowledge/sources.yaml` - `display_allowed: true` on all six fixture entries
- `src/ai/tests/test_knowledge_kg_compile.py` - 13 compile tests (new)
- `src/ai/tests/test_knowledge_kg_cli.py` - 8 CLI tests over subprocesses (new)

## Decisions Made

- compile_kg validates with `allow_proposed=True`, then skips proposed edges with a
  `kg_unreviewed_edges:<n>` warning; retired edges compile evidence-free (D-31).
- `kg_version` is `kg_` + sha256 over the NFC canonical validated-model bytes, so YAML comments, key
  order and formatting never change it while any qualifier/quote/review change does (D-32 step 4).
- The synthetic registry template gains `display_allowed: true` (V7-consistent: every fixture entry has
  truthy `display_excerpt`) so fixture evidence passes `evidence_source_not_allowed`.
- `find-quote` human context goes to stderr and the machine JSON summary to stdout, keeping the
  one-JSON-object stdout contract while printing context "on the terminal only".
- The `kg` CLI shares one flag definition (`add_kg_commands`) between the standalone
  (`python -m wsi_ai.knowledge.kg`) and umbrella (`cli kg`) parsers, so `cli kg --help` lists
  `validate` and `find-quote` per the acceptance probe.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing Critical] Synthetic registry entries lacked `display_allowed`**
- **Found during:** Task 1 (fixture compile tracer)
- **Issue:** `_evidence_allowed` requires `display_allowed is True`; the packaged synthetic registry sets
  no `display_allowed`, so every fixture evidence item failed validation with `evidence_source_not_allowed`
  and the D-42 resolution-rate-1.0 compile was unreachable.
- **Fix:** Added `display_allowed: true` to all six fixture entries in
  `testing/corpus/knowledge/sources.yaml` (V7-consistent; no reason field needed with truthy
  `display_excerpt`). No pin or raw is touched, so existing pins stay valid.
- **Files modified:** `src/ai/wsi_ai/knowledge/testing/corpus/knowledge/sources.yaml`
- **Verification:** `test_knowledge_synthetic_corpus`, `test_knowledge_registry`, `test_knowledge_guards`,
  `test_knowledge_kg` all pass (185 passed across the related files); `validate_registry` on the prepared
  tree stays `[]`.
- **Committed in:** `24fdf4f` (part of task commit)

**2. [Rule 1 - Bug] Two Task-2 test bugs found at RED**
- **Found during:** Task 2 (TDD)
- **Issue:** (a) the alias-key equality test rebuilt a `CompiledNode` without its required `alias_keys`
  field; (b) the missing-chunk test popped an arbitrary (possibly unreferenced) chunk id, yielding no issue.
- **Fix:** Rebuild a plain `Node` for recomputation; remove a referenced chunk id instead.
- **Files modified:** `src/ai/tests/test_knowledge_kg_compile.py`
- **Verification:** 13 passed in `test_knowledge_kg_compile.py` (≥ 12 required).
- **Committed in:** `2a2450f` (part of task commit)

**3. [Rule 2 - Missing Critical] `--help` swallowing under REMAINDER delegation**
- **Found during:** Task 3 (acceptance probe `cli kg --help`)
- **Issue:** With REMAINDER delegation (the `sources` pattern), `cli kg --help` prints only the umbrella
  wrapper help and never lists `validate`/`find-quote`, failing the plan acceptance criterion.
- **Fix:** The `kg` commands attach as real nested subparsers via one shared `add_kg_commands`
  definition used by both the standalone and umbrella parsers (single implementation, no flag duplication).
- **Files modified:** `src/ai/wsi_ai/knowledge/kg.py`, `src/ai/wsi_ai/knowledge/cli.py`
- **Verification:** `cli kg --help` lists both commands; `test_kg_help_lists_commands` passes.
- **Committed in:** `8c0b07f` (part of task commit)

---

**Total deviations:** 3 auto-fixed (2 missing-critical, 1 bug including 2 test corrections)
**Impact on plan:** All auto-fixes necessary for correctness and the acceptance criteria. No scope creep:
`--knowledge-data-dir`/`--indexes-dir` are additive optional flags for hermetic runs; no new behavior beyond the plan.

## Issues Encountered

- One `src/ai` full-suite run showed a single order-dependent failure in
  `tests/test_gdc_test_doubles.py` (Phase 6 area, untouched by this plan); the rerun in isolation passed,
  and the final full background run passed clean: 1861 passed, 14 skipped. No action taken (out of scope;
  pre-existing flakiness, not caused by this plan's changes).
- `NamedTuple`/`get_args` are pre-existing unused imports in `kg.py`; left untouched.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- KG-01 complete at I,S: Phase 12 can consume `CompiledKG` (`validate_kg`, `compile_kg`,
  `validate_compiled_kg` per the D-02 ledger), the stored `alias_keys`, and `kg.json` evidence chunk ids.
- The real KG v1 is curated in 11-30 (KG-02, R) using `kg validate --resolve` and `kg find-quote`.
- Index check 8 in 11-23 consumes `validate_compiled_kg` against index chunk rows.

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-19*

## Self-Check: PASSED
- All 7 created/modified files found on disk; all 3 task commits are ancestors of HEAD.
