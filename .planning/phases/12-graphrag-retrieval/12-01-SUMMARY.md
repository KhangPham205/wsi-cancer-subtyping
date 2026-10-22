---
phase: 12-graphrag-retrieval
plan: 01
subsystem: retrieval
tags: [foundation, settings, errors, canonical, knowledge-io, kg-loader, paths-parity, import-guard]

requires:
  - phase: 11-knowledge-base-corpus-kg
    provides: [registry and is_fixture_source, text/normalize alias_key, chunk-payload/1.0, KG schema and compile, embedders, index store and CLI, normalised corpus]
  - phase: 05-training-evaluation-contracts
    provides: [wsi_ai/runtime/paths.py absolute-only policy, GpuLease]
provides:
  - torch-free retrieval foundation (lazy skeleton, errors trio, strict settings, canonical bytes, sole knowledge seam, KG loader)
  - synthetic KG fixture with all 8 relations and LUAD/LUSC plus synthetic_a/synthetic_b labels
  - D-05 interface audit resolving every ledger row to a landed symbol
affects: [12-02-linking, 12-03-formulation, 12-04-vector-store, 12-05-index-open, 12-06-kg-proof, 12-07-retriever, 12-09-gold-tooling, 13-grounded-generation, 14-assistant-service]

actuals:
  tokens: 16181
  tasks: 3
  commits: 4

tech-stack:
  added: []
  patterns: [lazy PEP 562 package skeleton, sole-seam Phase 11 adapter, frozen strict settings with opener_environ]

key-files:
  created:
    - src/ai/wsi_ai/retrieval/__init__.py
    - src/ai/wsi_ai/retrieval/errors.py
    - src/ai/wsi_ai/retrieval/canonical.py
    - src/ai/wsi_ai/retrieval/index.py
    - src/ai/wsi_ai/retrieval/retriever.py
    - src/ai/wsi_ai/retrieval/config.py
    - src/ai/wsi_ai/retrieval/knowledge_io.py
    - src/ai/wsi_ai/retrieval/kg_runtime.py
    - src/ai/wsi_ai/retrieval/testing/__init__.py
    - src/ai/wsi_ai/retrieval/testing/corpus/kg/synthetic.kg.yaml
    - src/ai/wsi_ai/evidence_io.py
    - src/ai/tests/test_retrieval_import_guard.py
    - src/ai/tests/test_retrieval_config.py
    - src/ai/tests/test_retrieval_kg_runtime.py
  modified:
    - src/ai/wsi_ai/__init__.py
    - src/ai/pyproject.toml
    - src/backend/tests/test_paths_parity.py

key-decisions:
  - "Placeholder index.py/retriever.py raise honest unavailable errors until 12-05/12-07 implement them (acceptance gate needs resolvable lazy names)"
  - "Seam rule enforced for runtime imports; errors.py trio (D-08) and config.py pattern import are declared, test-pinned exceptions"
  - "RetrievalError carries optional reason/detail mirroring Phase 11 (Phase 14 maps by error_code plus reason)"
  - "evidence_io.py duplicates the D-09 encoding instead of importing Phase 11, keeping it stdlib-only"

patterns-established:
  - "Sole-seam adapter: one module owns every Phase 11 import; an AST test allowlists exactly the trio re-export and the pattern constant"
  - "Lazy foundation: plain package import loads no submodule and no heavy library; canonical paths resolve through __getattr__"

requirements-completed: [RET-01, RET-02, RET-04]

coverage:
  - id: D1
    description: "Lazy retrieval skeleton with versions and PEP 562 hook resolving both canonical paths"
    requirement: "RET-04"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_import_guard.py#test_package_import_is_lazy"
        status: pass
    human_judgment: false
  - id: D2
    description: "Six retrieval error classes plus the same-object Phase 11 trio re-export"
    requirement: "RET-04"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_import_guard.py#test_errors_reexport_phase11_classes"
        status: pass
    human_judgment: false
  - id: D3
    description: "D-09 canonical bytes pinned byte-identical to Phase 11 plus rounding and identity formats"
    requirement: "RET-01"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_import_guard.py#test_canonical_bytes_match_phase11"
        status: pass
    human_judgment: false
  - id: D4
    description: "Strict RetrievalSettings (absolute-only dirs, loopback host, env-only synthetic switch, unknown-key rejection)"
    requirement: "RET-01"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_config.py"
        status: pass
    human_judgment: false
  - id: D5
    description: "Frozen RetrieverConfig with D-07 defaults and deterministic config_sha256"
    requirement: "RET-01"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_config.py#test_retriever_config_sha256_deterministic"
        status: pass
    human_judgment: false
  - id: D6
    description: "rag extra declared but not installed; retrieval testing-corpus package data; ollama marker kept"
    requirement: "RET-04"
    verification:
      - kind: other
        ref: "grep -c 'rag =' src/ai/pyproject.toml prints 1"
        status: pass
    human_judgment: false
  - id: D7
    description: "RetrievalSettings row in the backend paths-parity matrix; single-gpu.lock holds"
    requirement: "RET-04"
    verification:
      - kind: integration
        ref: "src/backend/tests/test_paths_parity.py (36 passed)"
        status: pass
    human_judgment: false
  - id: D8
    description: "knowledge_io sole Phase 11 seam with pass-through opener and readers"
    requirement: "RET-02"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_kg_runtime.py#test_only_seam_imports_knowledge"
        status: pass
    human_judgment: false
  - id: D9
    description: "KG loader primitives (active-only graph, neighbours, pathway roots) on the synthetic fixture"
    requirement: "RET-02"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_kg_runtime.py#test_pathway_roots_single_intake"
        status: pass
    human_judgment: false
  - id: D10
    description: "Synthetic KG fixture: 15 nodes, 18 active edges, all 8 relations, collision-free aliases"
    requirement: "RET-02"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_kg_runtime.py#test_load_synthetic_kg_counts"
        status: pass
    human_judgment: false
  - id: D11
    description: "D-05 interface audit table resolving every ledger row to a landed symbol"
    requirement: "RET-04"
    verification: []
    human_judgment: true
    rationale: "The audit is prose evidence; each row cites the symbol and the test that pins it, but no single test asserts the whole table"

duration: 28 min
completed: 2026-10-19
status: complete
plan_head_before: 3098fe65c7290a5636feabf1a8f7695b51bf9032
plan_head_after: 996025e48ec9b7bd5a7c758b44b770345750d0dc
---

# Phase 12 Plan 01: Retrieval foundation Summary

**Torch-free retrieval foundation: lazy skeleton, same-object error trio, strict settings, D-09 canonical bytes, sole knowledge seam, KG loader, and a 15-node synthetic KG — with every D-05 interface row audited against landed code.**

## Performance

- **Duration:** 28 min
- **Started:** 2026-10-19T08:18:34Z
- **Completed:** 2026-10-19T08:47:04Z
- **Tasks:** 3
- **Files modified:** 17 (14 created, 3 modified)

## Accomplishments

- Package skeleton imports lazily (no submodule, no torch/qdrant_client/networkx/httpx) while both canonical paths resolve through the PEP 562 hook.
- Error trio re-exported as the identical Phase 11 class objects with Phase 11 error codes; six retrieval-specific classes carry `error_code` plus optional `reason`/`detail`.
- `RetrievalSettings.from_env` matches `KnowledgeSettings` directory resolution from two CWDs, refuses relative `WSI_*` values, and passes exactly `{}` or the one-key mapping to the opener.
- `evidence_io.canonical_json_bytes` is byte-identical to Phase 11's with no import beyond the stdlib.
- `knowledge_io` is the only module holding Phase 11 runtime imports; `kg_runtime.load_kg` keeps networkx inside the function.
- Synthetic KG fixture loads with 15 nodes, 18 active edges, all 8 relations, roots `[step:intake]`, and zero alias collisions.
- Backend parity matrix gains the `RetrievalSettings` row (36 passed); the `rag` extra is declared, not installed.

## Task Commits

Each task was committed atomically:

1. **Task 1: D-05 audit, lazy skeleton, errors trio, canonical bytes** - `c011fb4` (feat)
2. **Task 2: Strict settings, rag extra, paths-parity row** - `d75a64e` (feat)
3. **Task 3: knowledge_io seam, KG loader, synthetic KG** - `477bdb1` (feat)
4. **Fixup: reason/detail support and seam prose** (slipped past task commits, see deviations) - `996025e` (fix)

**Plan metadata:** this SUMMARY commit (docs: complete plan, recorded below)

## Files Created/Modified

- `src/ai/wsi_ai/retrieval/__init__.py` - versions, lazy `__getattr__` for the two canonical paths
- `src/ai/wsi_ai/retrieval/errors.py` - six retrieval classes plus the same-object Phase 11 trio
- `src/ai/wsi_ai/retrieval/canonical.py` - canonical re-export, 6dp/4dp helpers, `sha256_hex`, `embedding_model_id`, `retrieval_signature`
- `src/ai/wsi_ai/retrieval/index.py` - unavailable placeholder; 12-05 implements `open_rag_index`
- `src/ai/wsi_ai/retrieval/retriever.py` - unavailable placeholder; 12-07 implements `GraphRAGRetriever`
- `src/ai/wsi_ai/retrieval/config.py` - `RetrievalSettings`, `RetrieverConfig`, `resolve_dir_flag`
- `src/ai/wsi_ai/retrieval/knowledge_io.py` - sole Phase 11 seam (opener wrap + readers)
- `src/ai/wsi_ai/retrieval/kg_runtime.py` - `KnowledgeGraph`, `load_kg`, `neighbours`, `pathway_roots`
- `src/ai/wsi_ai/retrieval/testing/__init__.py` - docstring-only production-never-imports marker
- `src/ai/wsi_ai/retrieval/testing/corpus/kg/synthetic.kg.yaml` - 15 nodes / 18 active edges
- `src/ai/wsi_ai/evidence_io.py` - D-09 `canonical_json_bytes`, stdlib only
- `src/ai/wsi_ai/__init__.py` - retrieval/evidence_io/evaluation.gold docstring lines
- `src/ai/pyproject.toml` - `rag` extra + retrieval package-data (nothing installed)
- `src/ai/tests/test_retrieval_import_guard.py` - lightness, laziness, trio identity, canonical bytes (9 tests)
- `src/ai/tests/test_retrieval_config.py` - strictness, agreement, switch shapes, config pins (29 tests)
- `src/ai/tests/test_retrieval_kg_runtime.py` - loader, seam and normaliser guards (8 tests)
- `src/backend/tests/test_paths_parity.py` - `RetrievalSettings` row (+6 cells, 36 passed)

## Decisions Made

- Placeholder `index.py`/`retriever.py` raise honest unavailable errors until 12-05/12-07 implement them (deviation 1).
- Seam rule enforced for runtime imports with two declared, test-pinned exceptions (deviation 2).
- `RetrievalError` carries optional `reason`/`detail` mirroring Phase 11 so Phase 14 can map by `error_code` plus `reason` (deviation 3).
- `evidence_io.py` duplicates the D-09 encoding instead of importing Phase 11, keeping it stdlib-only for Phase 13.
- `sha256_hex` lives in `retrieval/canonical.py` (12-09 needs span/manifest hashing from 12-01).
- Kept the single `ollama` pytest marker untouched: Task 1 found 11-01's entry with the exact required text.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Created honest placeholder index.py/retriever.py**
- **Found during:** Task 1 (lazy skeleton)
- **Issue:** The plan's files list omits `index.py`/`retriever.py` (owned by 12-05/12-07), but the task acceptance gate requires `from wsi_ai.retrieval import open_rag_index, GraphRAGRetriever` to exit 0 — impossible with no modules to resolve to.
- **Fix:** Two tiny modules defining the canonical names with the D-20 signature; calling them raises `RetrievalError` naming the owning plan. No behavior is faked.
- **Files modified:** `src/ai/wsi_ai/retrieval/index.py`, `src/ai/wsi_ai/retrieval/retriever.py`
- **Verification:** acceptance command exits 0; laziness test asserts hook identity with the canonical modules.
- **Committed in:** `c011fb4` (part of task commit)

**2. [Rule 3 - Blocking] Seam grep enforced modulo two declared imports**
- **Found during:** Task 3 (seam isolation)
- **Issue:** The literal acceptance grep ("no `wsi_ai.knowledge` outside `knowledge_io.py`") is unsatisfiable: Task 1/D-08 mandates the trio import in `errors.py`, and `config.py` takes the index-id pattern from its single source.
- **Fix:** `test_only_seam_imports_knowledge` parses imports with `ast` and allowlists exactly the trio names in `errors.py` and `INDEX_ID_PATTERN` in `config.py`; prose mentions of the package name were removed from other docstrings.
- **Files modified:** `src/ai/tests/test_retrieval_kg_runtime.py`, docstring wording
- **Verification:** the test passes; residual grep hits are only the two allowlisted import sites.
- **Committed in:** `477bdb1` (part of task commit)

**3. [Rule 2 - Missing Critical] reason/detail on retrieval errors**
- **Found during:** Task 2 (settings validation errors needed reason codes)
- **Issue:** `ConfigError(..., reason="unknown_key")` had nowhere to go: `RuntimeError` takes no `reason` kwarg, and Phase 14 maps failures by `error_code` plus `.reason`.
- **Fix:** `RetrievalError` (and `ValueError`-based `RequestValidationError`) accept optional `reason`/`detail`, mirroring the Phase 11 shape.
- **Files modified:** `src/ai/wsi_ai/retrieval/errors.py`
- **Verification:** config rejection tests assert the reasons; guard trio-identity test still passes.
- **Committed in:** `996025e` (fixup; the edit slipped past the Task 2 commit)

**4. [Rule 1 - Process] Follow-up edits committed as fixup, not with their tasks**
- **Found during:** Close-out (`git status` before SUMMARY)
- **Issue:** The reason/detail support (Task 2 content) and the seam prose reword (Task 3 content) were edited after their task commits and left uncommitted.
- **Fix:** Committed together as `996025e` with per-file attribution instead of rewriting pushed history (branch is local-only; no amend of recorded task hashes).
- **Files modified:** `src/ai/wsi_ai/retrieval/errors.py`, `src/ai/wsi_ai/retrieval/__init__.py`
- **Verification:** all 46 retrieval tests plus the parity file re-run green on the committed tree.
- **Committed in:** `996025e`

---

**Total deviations:** 4 auto-fixed (1 blocking-structure, 1 blocking-contract, 1 missing-critical, 1 process).
**Impact on plan:** All required by the plan's own acceptance gates or downstream contracts. No scope creep: no index check, exception class, or runtime module was created in `wsi_ai.retrieval` beyond the plan's list plus the two honest placeholders.

## D-05 Interface Audit (Task 1 acceptance criterion 3)

Every row of the 12-CONTEXT D-05 ledger against landed code (reconciled 11-CONTEXT D-02 authoritative; 05-CONTEXT D-01 for paths). Checked 2026-10-19 on branch `planning/phase12-clinicgraphrag`.

| # | Owner | Interface | Resolution |
|---|-------|-----------|------------|
| 1 | P11 11-01 | `text.normalize.{nfc, strip_invisible, unify_hyphens, collapse_ws, clean_text, canonical_vi_tones, strip_vi_diacritics, fold, alias_key, stripped_alias_key, alias_keys, syllable_count, TEXTNORM_VERSION}` | RESOLVED — all 13 names present in `src/ai/wsi_ai/text/normalize.py` (`TEXTNORM_VERSION = "textnorm-1.0.0"`); live probe: ttf1/pdl1/ck56 shared, p40≠p400, `napsin a`; `alias_keys` raises on non-en/vi |
| 2 | P11 11-03 | KG compile fails every per-language/cross-language/stripped-key collision, no exception | RESOLVED — `validate_kg`/`compile_kg` with `alias_collision` issues, `grep ambiguous_ok` clean; fixtures `per_language/cross_language/stripped_key.kg.yaml` all present under `src/ai/tests/fixtures/knowledge/alias_collisions/` |
| 3 | P11 11-01 | `registry.{load_registry, Registry, SourceEntry, SnapshotEntry, is_fixture_source, synthetic_corpus_allowed, FIXTURE_SOURCE_PREFIXES}` | RESOLVED — all present (`registry.py`); `FIXTURE_SOURCE_PREFIXES = ("synthetic_", "evalfixture_")` covers `synthetic_fixture_*` via the `synthetic_` prefix; `Registry.get` returns None, `snapshot_entry` raises `RegistryError(pin_missing)` |
| 4 | P11 11-04 | `index_store.{open_verified_index, OpenedRagIndex, verify_index, VerifyReport}` + `index_files.{INDEX_ID_PATTERN, IndexManifest, read_active_index, read_index_manifest, read_chunk, iter_chunk_rows, read_sources_snapshot, list_indexes, load_vectors}` | RESOLVED — all present; `VerifyReport` defined in `_index_checks.py`, re-exported through `index_store`; `INDEX_ID_PATTERN` in `ids.py` (`^idx_[0-9a-f]{16}$`); `open_verified_index` signature matches D-20 exactly |
| 5 | P11 11-01/11-04 | `errors.{IndexUnavailableError, IndexIncompatibleError, EmbedderUnavailableError}` with reason codes | RESOLVED — present with codes `index_unavailable`/`index_incompatible`/`llm_unavailable`; `templates_incompatible` reserved for Phase 12 (never raised by Phase 11); re-exported as identical objects (guard test asserts `is`) |
| 6 | P11 11-04 | `testing.{build_synthetic_index, SyntheticIndex, SYNTHETIC_CORPUS_DIR, INDEX_CORRUPTION_CASES, apply_index_corruption}` | RESOLVED — all present (`testing/synthetic.py`, `testing/index_corruptions.py`) |
| 7 | P11 11-04 | Layout: `active.json` (`rag-active/1.0`), `idx_<16hex>/` files, manifest `index-manifest/1.0` fields, `WSI_RAG_INDEX_ID` precedence | RESOLVED (by code reading: `ACTIVE_SCHEMA`, `MANIFEST_SCHEMA`, `STATUS_COMPLETED/VERIFYING`, resolution order in `open_verified_index`); behaviorally proven by 12-05's wrapper tests |
| 8 | P11 11-04 | Index CLI `index {build, verify, list, activate, prune, report, search}`; `search` forwards to `wsi_ai.retrieval.cli` | RESOLVED — all seven subparsers present in `knowledge/cli.py`; stub lazily imports `wsi_ai.retrieval.cli` and exits 2 `retrieval_unavailable` when absent (`RetrievalUnavailableError` exists) |
| 9 | P11 11-04 | `index_build.{BuildRequest, build_index, BuildResult}` | RESOLVED — all present (`index_build.py`) |
| 10 | P11 11-03 | `payload.{ChunkPayload, PAYLOAD_SCHEMA, TOPICS, EVIDENCE_TYPES}`; `ids.{CHUNK_ID_PATTERN, DOC_ID_PATTERN, compute_chunk_id, compute_doc_id}`; `canonical.{canonical_json_bytes, sha256_hex}` | RESOLVED — `PAYLOAD_SCHEMA = "chunk-payload/1.0"`, `TOPICS` from registry `SECTION_TOPICS`, `EVIDENCE_TYPES` via registry; id patterns and compute functions present; canonical has no trailing newline (`canonical_json_line` for files) |
| 11 | P11 11-03 | `kg.{KnowledgeGraphFile, CompiledKG, NODE_TYPES, RELATIONS, validate_kg, compile_kg, validate_compiled_kg}` + `node_alias_keys` | RESOLVED — all present; 8 `RELATIONS` with priorities matching D-15; `node_alias_keys` returns `{en, vi, vi_stripped}`; `load_kg_file`/`load_compiled_kg`/`compute_kg_version` present |
| 12 | P11 11-04 | `embedders.{EmbedderSpec, EMBEDDER_SPECS, Embedder, OllamaEmbedder, FakeHashEmbedder, make_embedder}` | RESOLVED — all present; `make_embedder(key, *, host, timeout_s, device, environ, transport)`; there is deliberately no `make_query_embedder` in Phase 11 (12-05 defines the Phase 12-local one) |
| 13 | P11 11-02/11-03 | `normalizers.model.{NormalizedDoc, load_normalized_doc}`; `quotes.{resolve_quote, QuoteSpan, QuoteUnresolvedError, QuoteAmbiguousError}` | RESOLVED — all present |
| 14 | P5 05-04 | `gpu_lease.{GpuLease, read_holder, unload_ollama_models, check_cuda_headroom}` | RESOLVED — all present; `GpuLease(lock_path, *, holder_kind, holder_id, purpose[, job_type])` |
| 15 | P5 05-04 + P11 11-01 | `paths.{PathConfigError, repo_root, data_root, jobs_dir, gpu_lock_path, experiments_runs_dir, assert_run_dir_allowed, knowledge_dir, knowledge_data_dir, rag_indexes_dir}` | RESOLVED — all present; no `data_dir()`; absolute-only policy with `expanduser` in `_env_dir` |
| 16 | P7 soft | `inference.results.model_confidence(result)` (R-30) | MISSING, owner Phase 7 — `results.py` has `load_inference_result` but no `model_confidence`; consumed only by 12-07 CLI `--result` flags (lazy import + exit-2 stub per 12-07 plan) |
| 17 | P6 soft | `privacy.scan_public_payload` (R-28) | RESOLVED — present (`privacy.py:186`) |
| 18 | P4 04-03 | SPK-02 JSON in `experiments/benchmarks/` | RESOLVED — `qdrant_memory.json`, `embedder_runtime.json` and siblings present; consumed by 12-04 |

No index check, exception class, or runtime module was created inside `wsi_ai.retrieval` (D-01, D-05). Environment notes: `networkx` 3.7 present in the venv, `qdrant_client` absent (12-04 owns the INSTALL-12-approved install); 11-01's `ollama` marker already carries the exact required text, so it was kept.

## Issues Encountered

- **pytest 9 `-q` prints no trailing count line under redirect** on this host (three full-suite runs exited 0 with the log ending at the SKIPPED list). Counts above come from `--junitxml` parsing, which is exact: ai 2060 tests / 0 failures / 0 errors / 14 skipped; backend 172 / 0 / 0 / 18 skipped. Not a code issue.
- No blockers. No authentication gates. Nothing installed (the `rag` extra is declared only; INSTALL-12's approval is recorded for 12-04 Task 1).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 12-02 (linking): `errors.IndexIncompatibleError`, `config.question_max_chars == 1000`, `kg_runtime.load_kg`, and the synthetic KG fixture are landed and tested.
- Ready for 12-03/12-05/12-06/12-07: `RetrieverConfig`, canonical hashing, `knowledge_io` opener wrap, and loader primitives are in place.
- Watch items for later plans: placeholder `index.py`/`retriever.py` must be replaced by 12-05/12-07 (never shipped as-is); `model_confidence` is still Phase 7's to land; the `rag` extra install belongs to 12-04 (approved as INSTALL-12).
- Suite baselines for the phase exit checklist: src/ai 2014 → 2060 (+46 new here), src/backend 166 → 172 (+6 parity cells), experiments untouched.

## Self-Check: PASSED

- All 14 created files exist on disk (`[ -f ]` each).
- All 4 commits are ancestors of HEAD (`c011fb4`, `d75a64e`, `477bdb1`, `996025e`).
- Plan verification commands re-run green on the committed tree: 46 retrieval tests passed; parity 36 passed; full ai 2060 (0 fail) and backend 172 (0 fail) suites green with `--junitxml` evidence.
- `grep -c "rag =" src/ai/pyproject.toml` prints 1.
- `.planning/milestone.lock` untouched (tracked, unmodified, excluded from every commit).

---
*Phase: 12-graphrag-retrieval*
*Completed: 2026-10-19*
