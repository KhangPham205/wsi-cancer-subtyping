# Phase 12: GraphRAG retrieval - Pattern Map

**Mapped:** 2026-10-19
**Files analyzed:** 41 new/modified files (grouped: testing corpus + gold data files share rows)
**Analogs found:** 39 / 41 rows (24 exact, 12 role-match, 3 partial). 2 rows have no analog.

Every analog path below was checked with `git ls-files -- <path>` (all tracked; none is a gitignored mirror) on branch `planning/phase12-clinicgraphrag`. Line numbers were read on 2026-10-19 from the landed Phase 11 code. Where 12-RESEARCH.md's as-built audit (rows A1–A20) corrects 12-CONTEXT.md expectations, the corrections here agree with RESEARCH.

**Three things the planner must not copy:**
1. `experiments/spikes/ollamalib.py` is not product code — `embedders.py` copies its shapes and never imports it (same rule as 11-PATTERNS). Phase 12's `embedding.py` likewise copies shapes from `knowledge/embedders.py`, never from the spike.
2. `runtime/gpu_session.py::gpu_session(device="cpu", …)` silently **skips** the lease (`required=False` path). The CLI must use `GpuLease` directly (RESEARCH A13), not `gpu_session`.
3. There is no `make_query_embedder` in Phase 11 (RESEARCH A12) and no `rag` extra (RESEARCH A16) — Phase 12 defines its own query-time construction and adds a new `rag` extra (not an extension of `rag-build`).

---

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|---|---|---|---|---|
| **12-01 foundation** | | | | |
| `src/ai/wsi_ai/retrieval/__init__.py` | config (versions + lazy `__getattr__`) | — | `src/ai/wsi_ai/knowledge/__init__.py:1-30` | exact |
| `src/ai/wsi_ai/retrieval/errors.py` | model (exception hierarchy + re-exports) | — | `src/ai/wsi_ai/knowledge/errors.py:71-100, 223-265` | exact |
| `src/ai/wsi_ai/retrieval/config.py` | config (env → frozen dataclass + plain frozen dataclass) | transform | `src/ai/wsi_ai/knowledge/settings.py:61-130` | exact |
| `src/ai/wsi_ai/retrieval/canonical.py` | utility | transform | `src/ai/wsi_ai/knowledge/canonical.py:22-40` | exact |
| `src/ai/wsi_ai/evidence_io.py` (12-01: `canonical_json_bytes` only) | utility (stdlib only) | transform | `src/ai/wsi_ai/knowledge/canonical.py:22-40` | exact |
| `src/ai/wsi_ai/retrieval/knowledge_io.py` | service (sole Phase 11 seam) | file-I/O | `src/ai/wsi_ai/knowledge/index_store.py:223-235` + `index_files.py` readers | role-match |
| `src/ai/wsi_ai/retrieval/request.py` | model (pydantic forbid/frozen) | — | `src/ai/wsi_ai/knowledge/registry.py:283` + `payload.py:48-78` | exact |
| `src/ai/wsi_ai/retrieval/templates.py` | model (YAML validator) | file-I/O | `src/ai/wsi_ai/evaluation/protocol.py:44-49, 74, 170-184` + `knowledge/_yaml.py:60-70` | role-match |
| `src/ai/wsi_ai/retrieval/forbidden_terms.py` | utility (regex rules + version constant) | transform | `src/ai/wsi_ai/privacy.py:46-77` | role-match |
| `src/ai/wsi_ai/retrieval/linking.py` | service | transform | `src/ai/wsi_ai/text/normalize.py:169-233` + `knowledge/kg.py:268-280` | role-match |
| `src/ai/wsi_ai/retrieval/kg_runtime.py` | service (graph loader + BFS) | transform | `src/ai/wsi_ai/knowledge/kg.py:50-87` (RELATIONS) | partial |
| `src/ai/wsi_ai/retrieval/query_formulation.py` | service (pure function) | transform | `src/ai/wsi_ai/knowledge/canonical.py:22-40` (hash discipline) | role-match |
| `src/ai/wsi_ai/retrieval/cli.py` | controller (CLI) | request-response | `src/ai/wsi_ai/knowledge/cli.py:44-60, 193-200, 473-518` | exact |
| `src/ai/wsi_ai/retrieval/testing/{__init__,fakes}.py` | test support | batch | `src/ai/wsi_ai/knowledge/testing/__init__.py:1-7` + `testing/synthetic.py:323-450` | role-match |
| `src/ai/wsi_ai/retrieval/testing/corpus/kg/synthetic.kg.yaml` + `testing/corpus/**` | test fixture (package data) | — | `src/ai/tests/fixtures/knowledge/alias_collisions/` + `knowledge/testing/synthetic.py:39` | role-match |
| `knowledge/queries/templates.yaml` | curated data | — | none (first `knowledge/queries/` file; YAML fixture style only via `experiments/configs/*.yaml`) | **no analog** |
| `src/ai/tests/fixtures/retrieval/version_pins.json` | test fixture | — | `src/ai/tests/fixtures/knowledge/version_pins.json` | exact |
| `src/ai/wsi_ai/__init__.py` (MODIFY docstring) | config | — | itself `:1-22` | exact (self-extension) |
| `src/ai/pyproject.toml` (MODIFY) | config | — | itself `:11-54` | exact (self-extension) |
| `src/backend/tests/test_paths_parity.py` (MODIFY: RetrievalSettings row) | test | — | itself `:33-70` | exact (self-extension) |
| `src/ai/tests/test_retrieval_{config,linking,templates,query_formulation,forbidden_terms}.py` | test | — | `src/ai/tests/test_knowledge_settings_paths.py` + `test_privacy.py` | role-match |
| `src/ai/tests/test_retrieval_import_guard.py` | test | — | `src/ai/tests/test_knowledge_import_guard.py:1-60` | exact |
| **12-02 retriever** | | | | |
| `src/ai/wsi_ai/retrieval/embedding.py` | service (Ollama query embedder) | request-response | `src/ai/wsi_ai/knowledge/embedders.py:75-101, 232-271, 479-517` | exact |
| `src/ai/wsi_ai/retrieval/vector_store.py` | service (vector store) | CRUD + file-I/O | `experiments/spikes/spike_qdrant_memory.py:136, 173-214` + `features/feature_store.py:115-166` | exact |
| `src/ai/wsi_ai/retrieval/index.py` | service (verified opener wrapper) | file-I/O | `src/ai/wsi_ai/knowledge/index_store.py:223-235` + `_index_checks.py` | exact |
| `src/ai/wsi_ai/retrieval/fusion.py` | service (pure RRF) | transform | none (no ranking/fusion in repo; arithmetic from CONTEXT D-25) | **no analog** |
| `src/ai/wsi_ai/retrieval/provenance.py` | service (ordered predicate chain) | transform | `src/ai/wsi_ai/knowledge/_index_checks.py` (ordered fail-closed checks) via `features/feature_store.py:179-196` pattern | role-match |
| `src/ai/wsi_ai/retrieval/selection.py` | service (dedup + budget) | transform | `src/ai/wsi_ai/privacy.py:186-200` (sorted deterministic output) — algorithm new | partial |
| `src/ai/wsi_ai/retrieval/evidence_pack.py` | model (pydantic pack) | transform | `src/ai/wsi_ai/knowledge/payload.py:48-134` | exact |
| `src/ai/wsi_ai/retrieval/retriever.py` | service (orchestrator) | batch | `src/ai/wsi_ai/datasets/download.py` (engine called by a thin CLI) | role-match |
| `src/ai/wsi_ai/evidence_io.py` (12-02 extension: RW) | utility (atomic file I/O) | file-I/O | `src/ai/wsi_ai/knowledge/_fsio.py:54-85` | exact |
| `src/ai/wsi_ai/retrieval/testing/synthetic.py` + `testing/corpus/**` (sources, raw docs) | test support | batch | `src/ai/wsi_ai/knowledge/testing/synthetic.py:323-450` | exact |
| `src/backend/tests/test_analysis_api.py` (MODIFY — verify-only) | test | — | itself `:178-194` (already asserts `qdrant_client` absent) | exact (self; no edit needed) |
| `src/ai/tests/test_retrieval_{vector_store,embedding,index_open,kg_expansion,fusion,provenance,selection,retriever,evidence_pack,cli}.py` | test | — | `src/ai/tests/test_knowledge_index_open.py` + `test_knowledge_index_cli.py:27-114` | role-match |
| `src/ai/tests/test_retrieval_live_ollama.py` | test (live, `-m ollama`) | — | `src/ai/tests/test_knowledge_live_ollama.py:1-40` | exact |
| **12-03 gold + suite** | | | | |
| `src/ai/wsi_ai/evaluation/gold.py` | model + service (gold models + CLI) | file-I/O + transform | `src/ai/wsi_ai/evaluation/protocol.py:44-184` + `test_lock.py:50-55, 254-294` | exact |
| `knowledge/eval/gold_v1/{groups,questions,report_items}.jsonl` + `manifest.json` + `PROTOCOL.md` | curated data + docs | — | `knowledge/sources.yaml` family (committed curated data) + `evaluation/run_manifest.py:35` | partial |
| `src/ai/tests/fixtures/{gold,retrieval/{evidence_pack.schema.json,packs}}.json` | test fixture | — | `src/ai/tests/fixtures/knowledge/registries/*.yaml` pattern | role-match |
| `src/ai/wsi_ai/retrieval/testing/regen_golden.py` | test support (script) | batch | `src/ai/wsi_ai/knowledge/report.py` (report writer) | role-match |
| `experiments/benchmarks/retrieval_real_smoke.py` + `experiments/tests/test_retrieval_smoke_script.py` | script + test | batch | `experiments/spikes/spike_qdrant_memory.py` + `experiments/tests/test_tcga_nsclc_qc_cli.py` | role-match |
| `src/ai/tests/{test_eval_gold_set,test_retrieval_suite_coverage,test_retrieval_golden_packs,test_retrieval_version_pins}.py` | test | — | `src/ai/tests/test_knowledge_version_pins.py:1-60` + `test_contract_regression_pins.py:1-30` | exact |

---

## Pattern Assignments

### `src/ai/wsi_ai/retrieval/__init__.py` (config, versions + lazy `__getattr__`)

**Analog:** `src/ai/wsi_ai/knowledge/__init__.py:1-30` (docstring-only package marker, no imports).

**Docstring convention** (`knowledge/__init__.py:1-10`):
```python
"""Phase 11 knowledge registry, corpus, KG and RAG index (torch-free, D-01).

No module here imports torch, qdrant_client, networkx, transformers or
sentence_transformers.  This file holds only this docstring: importing the
package has no side effects.
```

**Adapt for D-01:** same docstring shape, but with `RETRIEVER_VERSION = "graphrag-rrf-1.0.0"`, `EVIDENCE_PACK_SCHEMA = "evidence-pack/1.0"`, `SUPPORTED_QF_VERSIONS = ("qf-1.0.0",)` plus a PEP 562 `__getattr__` lazily resolving `open_rag_index` (from `.index`) and `GraphRAGRetriever` (from `.retriever`). No eager submodule imports. Also append `retrieval`/`evidence_io`/`evaluation.gold` lines to `src/ai/wsi_ai/__init__.py:1-22` in its existing two-column format.

---

### `src/ai/wsi_ai/retrieval/errors.py` (exception hierarchy + Phase 11 re-exports)

**Analog:** `src/ai/wsi_ai/knowledge/errors.py:71-100, 223-279`.

**Base class with class-level `error_code` + reason** (`errors.py:71-100`):
```python
class KnowledgeError(RuntimeError):
    ...
    #: Exit code when no ``EXIT_BY_REASON`` entry matches.
    DEFAULT_EXIT: ClassVar[int] = EXIT_INTERNAL
    EXIT_BY_REASON: ClassVar[Mapping[str, int]] = {}
```

**Re-exported trio — same class objects, never redefined** (`errors.py:223-265`):
```python
class IndexUnavailableError(KnowledgeError):
    error_code = "index_unavailable"
    REASONS = frozenset({"index_missing", "index_corrupt", "registry_missing"})
    DEFAULT_EXIT = EXIT_UNAVAILABLE
    EXIT_BY_REASON = {"index_corrupt": EXIT_INTEGRITY}


class IndexIncompatibleError(KnowledgeError):
    """``templates_incompatible`` is reserved for Phase 12's wrapper; Phase 11 never raises it."""

    error_code = "index_incompatible"
    REASONS = frozenset(
        {
            "schema_unsupported",
            "embedder_mismatch",
            "embedder_missing",
            "alias_collision",
            "synthetic_refused",
            "templates_incompatible",
        }
    )
```

**Adapt for D-08:** `retrieval/errors.py` does `from wsi_ai.knowledge.errors import IndexUnavailableError, IndexIncompatibleError, EmbedderUnavailableError` (same objects, `is`-tested), lists them in `__all__`, and adds only `RetrievalError`, `ConfigError`, `TaskUnsupportedError`, `BackedFactsInvariantError`, `QueryFormulationError`, `RequestValidationError` — each with `error_code` as a class attribute so Phase 14's protocol path needs no import table. `wsi_ai.knowledge.errors` is stdlib-only, so importing `retrieval.errors` stays light.

---

### `src/ai/wsi_ai/retrieval/config.py` (settings + retriever config)

**Analog:** `src/ai/wsi_ai/knowledge/settings.py:61-135`.

**CLI-flag resolver (copy verbatim for directory flags)** (`settings.py:61-72`):
```python
def resolve_dir_flag(value: str | os.PathLike[str]) -> Path:
    """Resolve a CLI directory flag against the repository root (D-05 CLI-argument rule).
    ...
    """
    expanded = Path(value).expanduser()
    if expanded.is_absolute():
        return expanded
    return paths.repo_root() / expanded
```

**Frozen dataclass + `from_env` shape** (`settings.py:76-130`): `@dataclass(frozen=True)`, `from_env(cls, environ=None)` reading `os.environ` by default, unknown-key rejection (`ConfigError(..., reason="unknown_key")`), loopback host via `resolve_ollama_host` mapped to `ConfigError(reason="non_loopback_host")`, `INDEX_ID_PATTERN.fullmatch` for the pinned id, and the synthetic capture:
```python
        captured = (
            {SYNTHETIC_CORPUS_ENV: env[SYNTHETIC_CORPUS_ENV]} if SYNTHETIC_CORPUS_ENV in env else {}
        )
```

**Adapt for D-06:** same shape with `WSI_RAG_*` prefix, `allow_synthetic_corpus` property (`environ.get(...) == "1"`, no keyword), `opener_environ()` returning `{}` or `{"WSI_ALLOW_SYNTHETIC_CORPUS": "1"}`, absolute-only `WSI_*` dirs via `paths.rag_indexes_dir(env)` / `paths.knowledge_dir(env)` (`paths.py:192-206`), and `RetrieverConfig` as a second frozen dataclass (defaults per D-07 table) with `config_sha256 = sha256(canonical_json_bytes(asdict(config)))`.

---

### `src/ai/wsi_ai/retrieval/canonical.py` + `src/ai/wsi_ai/evidence_io.py` (12-01 canonical part)

**Analog:** `src/ai/wsi_ai/knowledge/canonical.py:22-40`.

**Byte definition (copy; do not re-derive)** (`canonical.py:22-40`):
```python
def canonical_json_bytes(obj: Any) -> bytes:
    """``json.dumps(ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)`` in UTF-8.

    No trailing newline.  NaN and infinity raise ``ValueError``: they have no canonical JSON form.
    """
    text = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return text.encode("utf-8")


def canonical_json_line(obj: Any) -> bytes:
    """:func:`canonical_json_bytes` plus exactly one ``b"\\n"`` (one JSONL line or a whole file)."""
    return canonical_json_bytes(obj) + b"\n"


def sha256_hex(data: bytes) -> str:
    """Lowercase hex sha256 of *data*."""
    return hashlib.sha256(data).hexdigest()
```

**Adapt for D-09/D-34:** `evidence_io.canonical_json_bytes` is this exact encoding (may delegate to the Phase 11 helper only if bytes are identical and the import stays stdlib-only). `retrieval/canonical.py` re-exports it and adds the rounding helpers (cosine/fused 6 dp, confidence 4 dp).

---

### `src/ai/wsi_ai/retrieval/knowledge_io.py` (sole Phase 11 seam)

**Analog:** `src/ai/wsi_ai/knowledge/index_store.py:223-235` (the delegated opener signature).

```python
def open_verified_index(
    indexes_dir: Path | str,
    index_id: str | None = None,
    *,
    knowledge_dir: Path,
    pinned_index_id: str | None = None,
    embedder: Any = None,
    load_vectors: bool = True,
    environ: Mapping[str, str] | None = None,
) -> OpenedRagIndex:
    """Open one published index after running D-39 checks 1-12 (first failure raises).

    Resolution is explicit *index_id* > *pinned_index_id* > ``active.json``;
```

**Adapt:** `knowledge_io` is the **only** retrieval module importing `wsi_ai.knowledge.*`. It wraps `open_verified_index` (exact kwargs `indexes_dir, knowledge_dir, pinned_index_id, embedder, environ=opener_environ()`), builds the query embedder from the manifest `embedder` dict via `EMBEDDER_SPECS[key]` + digest equality (`embedders.py:75-101`), and exposes the compiled-KG/payload/chunk readers. Missing capabilities go to the owning Phase 11 module per D-05, never here.

---

### `src/ai/wsi_ai/retrieval/request.py` (pydantic contract)

**Analog:** `src/ai/wsi_ai/knowledge/registry.py:283` + `payload.py:48-78` (pydantic `forbid` + frozen).

```python
    model_config = ConfigDict(extra="forbid", frozen=True)
```

(`registry.py:283`, `payload.py:48`.) `ChunkPayload` (`payload.py:78-134`) shows the field style: regex-constrained ids, `str | None` nullable keys that stay present, `Literal` enums.

**Adapt for D-14:** `ConfidenceInput` + `RetrievalRequest` with `extra="forbid", frozen=True`, the `task_id`/`predicted_label` regexes, the `intent` Literal, and the follow-up-question validator. No patient/stage/path fields.

---

### `src/ai/wsi_ai/retrieval/templates.py` (YAML validator)

**Analog A (load → validate → problems list → raise):** `src/ai/wsi_ai/evaluation/protocol.py:44-49, 170-184`.

```python
class ProtocolError(ValueError):
    """The protocol file is missing, unreadable or violates the D-36 rules."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = list(problems)
        super().__init__("invalid evaluation protocol: " + "; ".join(self.problems))
```

**Analog B (strict loading):** `src/ai/wsi_ai/knowledge/_yaml.py:26-70` — `StrictLoader(yaml.SafeLoader)` accepting only `true`/`false` booleans and rejecting duplicate mapping keys (`_unique_mapping`, `:39-47`), loaded via `load_strict(data, *, origin)` (`:60`).

**Adapt for D-15:** `QueryTemplates` pydantic model (`extra="forbid"`) over `templates.yaml` (`query-templates/1.0`), loaded with `load_strict`, unknown-placeholder/relation/topic rejection, and template topics checked against `payload.TOPICS` (`payload.py:35-39`: `PAYLOAD_SCHEMA = "chunk-payload/1.0"`, `TOPICS = tuple(SECTION_TOPICS)`).

---

### `src/ai/wsi_ai/retrieval/forbidden_terms.py` (regex rules + version constant)

**Analog:** `src/ai/wsi_ai/privacy.py:46-77` (module-level compiled patterns; `privacy.py:186-200` for the scanner shape).

`scan_public_payload(obj, *, url_fields=(), forbid_internal_ids=False)` (`privacy.py:186-200`) walks JSON-like payloads, allows URLs only in `url_fields`, and returns de-duplicated sorted findings carrying pointer + kind only. Findings never carry matched text.

**Adapt for D-18:** `FORBIDDEN_EN`/`FORBIDDEN_VI` compiled constants, word-boundary matching on `alias_key`-normalised + stripped text, scope limited to confidence-origin facets + label display strings + band strings, `QueryFormulationError` on match. Pin the rule version like `test_knowledge_version_pins.py:1-60` does for `DOSAGE_RULES_VERSION`.

---

### `src/ai/wsi_ai/retrieval/linking.py` (alias index + entity linking)

**Analog A (key computation):** `src/ai/wsi_ai/text/normalize.py:169-233` — `alias_key(s)` (`:169`), `stripped_alias_key(s)` (`:205`), `AliasKeys` NamedTuple (`:216`), `alias_keys(s, lang)` (`:228`), `TEXTNORM_VERSION = "textnorm-1.0.0"` (`:39`), plus `nfc/strip_invisible/unify_hyphens/collapse_ws/clean_text/canonical_vi_tones/strip_vi_diacritics/fold/syllable_count` (`:112-200`).

**Analog B (key sets per node):** `src/ai/wsi_ai/knowledge/kg.py:268-280` (`node_alias_keys(node)` → `{en, vi, vi_stripped}` from names + aliases, stripped only for VI).

**Adapt for D-12/D-13:** import `alias_key` (parity test `linking.alias_key is normalize.alias_key`); `AliasIndex.build(kg)` maps each key to exactly one node and raises re-exported `IndexIncompatibleError("alias_collision")` on a second node; `link_entities` longest-first/leftmost on `(?<!\w)key(?!\w)`, stripped fallback on VI ≥2-syllable keys only. D-12 acceptance pairs (`ttf1`, `pdl1`, `ck56`, `p40≠p400`, `napsin a`) are linking tests; fixtures at `src/ai/tests/fixtures/knowledge/alias_collisions/`.

---

### `src/ai/wsi_ai/retrieval/kg_runtime.py` (graph loader + expansion)

**Analog (relation table):** `src/ai/wsi_ai/knowledge/kg.py:50-87` — `NODE_TYPES` (`:50-58`), `RELATIONS` (`:73-87`, priorities matching D-15 verbatim: `is_a:1, confirmed_by:1, has_feature:2, marker_positive:2, typically_tested_for:2, referred_to:3, next_step:3, marker_negative:4`).

**Adapt for D-24:** `load_kg` builds a networkx `MultiDiGraph` from active edges only (lazy `import networkx` inside `load_kg` — D-02; same lazy style as `import numpy as np` inside the vectors check, `_index_checks.py:186, 286`, and `index_files.py:395`). `neighbours/pathway_roots/expand` implement the multi-source outgoing BFS with `depth(u)+1 ≤ max_hop[r]`, edge order `(hop, seed_rank, relation_priority, edge_id)`. KG list = `evidence_chunk_ids` in traversal order, first occurrence wins. (BFS ordering itself has no in-repo analog — partial match.)

---

### `src/ai/wsi_ai/retrieval/query_formulation.py` (pure `formulate()`)

**Analog (hash discipline):** `src/ai/wsi_ai/knowledge/canonical.py:22-40` (above) + `ids.py:38-56` (`compute_chunk_id(source_id, section_path, text, dup_index=1)` with `\x1f`/`\x1e` separators at `ids.py:34-35` — note the `dup_index` parameter provenance checks must thread through).

**Adapt for D-16/D-17/D-19:** pure `formulate(req, kg, alias_index, templates, config) -> QueryPlan`; single-pass substitution; `TaskUnsupportedError` for unmapped labels; calibrated-low-only `differential`; `plan_sha256` over the plan minus itself; determinism test across processes (same pattern as `test_datasets_tcga_nsclc.py:272, 645` byte-identity checks cited in 11-PATTERNS).

---

### `src/ai/wsi_ai/retrieval/cli.py` (CLI controller)

**Analog:** `src/ai/wsi_ai/knowledge/cli.py:44-60, 193-200, 473-518`.

**Group delegation + `main(argv) -> int`** (`cli.py:503-518`):
```python
def main(argv: Sequence[str] | None = None) -> int:
    """Entry point: delegate each group to its module's ``main``."""
    args = build_parser().parse_args(argv)
    if args.group == "sources":
        return sources.main(args.sources_args)
```

**Forwarding stub (the contract this CLI fulfils)** (`cli.py:473-500`): `_run_index_search` lazily imports `wsi_ai.retrieval.cli` and calls `retrieval_cli.main(["search", *(args.search_args or [])])`, raising `RetrievalUnavailableError(reason="retrieval_unavailable")` when absent.

**JSON/error contract:** use `errors.run_cli(command, body, *, paths)` (`errors.py:298-340`) — exactly one `{ok, command, error{code,reason,message}|null, paths{…}}` object on stdout, logs to stderr, `exit_code_for` mapping (`errors.py:268-296`: 0/2/3/4/5 with `EXIT_BY_REASON` per reason). Phase 12's own exit table (D-35: +6 `--fail-on-insufficient`) lives in `retrieval/errors.py`, not shared.

**Adapt for D-35:** `main(argv) -> int` (int, not SystemExit — the stub calls in-process); subcommands `search/formulate/link/check-templates/open`; JSON stdout + stderr logs; `--out` confined via `paths.assert_run_dir_allowed` / `experiments_runs_dir()` (`paths.py:175, 208`); `resolved_paths` stderr line via `resolved_paths_summary` (`paths.py:321`); `GpuLease` directly for the embed call (never `gpu_session(device="cpu")`); lazy `from wsi_ai.inference.results import model_confidence` inside the flag handler (RESEARCH A14).

---

### `src/ai/wsi_ai/retrieval/embedding.py` (query embedder)

**Analog:** `src/ai/wsi_ai/knowledge/embedders.py:75-101, 232-271, 479-517`.

**Spec registry + factory** (`embedders.py:75-101`, `479-517`): `EMBEDDER_SPECS` dict (`"ollama:bge-m3:567m"` dim 1024 + `"fake:hash-v1"` dim 256), `make_embedder(key, *, host, timeout_s, device="cpu", environ=None, transport=None)` with cpu→`options={"num_gpu":0}`.

**Allowlist + norm tolerance** (`embedders.py:232-271`):
```python
_ALLOWED_PATHS = frozenset({"/api/tags", "/api/embed"})
_NORM_TOLERANCE = 1e-3
```

**Embedder protocol** (`embedders.py:123-140`): `verify() -> EmbedderStatus`, `embed_queries(texts) -> np.ndarray` (one request, float32 `[n,dim]`).

**Adapt for D-23 (RESEARCH A12):** Phase 12-local `make_query_embedder(manifest_embedder, *, host, timeout_s, environ)` resolving via `EMBEDDER_SPECS[key]` + digest equality, constructing `OllamaEmbedder` directly for query-time `keep_alive="0"`/`truncate:false` (the factory's build-time `"2m"` is wrong for retrieval). One `embed_queries(all plan texts)` per request; shape/finite/norm (`1±1e-3`) guard → `IndexIncompatibleError("embedder_mismatch")`. Tests use `httpx.MockTransport` (same as `test_datasets_gdc.py:171-188` pattern).

---

### `src/ai/wsi_ai/retrieval/vector_store.py` (VectorStore + QdrantMemoryStore)

**Analog A (measured Qdrant pattern):** `experiments/spikes/spike_qdrant_memory.py:136, 173-214`.

```python
        return models.Filter(must=[models.FieldCondition(key=key, match=models.MatchAny(any=values))])
...
        vectors_config=VectorParams(size=dim, distance=Distance.COSINE),
...
        client.upload_points(collection_name=COLLECTION, points=points, batch_size=UPLOAD_BATCH_SIZE)
...
        response = client.query_points(
```

**Analog B (reader/service shape):** `src/ai/wsi_ai/features/feature_store.py:115-166` (entry types + lazy heavy imports inside methods).

**Adapt for D-22:** `VectorStore` protocol (`upsert_many/search/count/close`), `QdrantMemoryStore` with `QdrantClient(location=":memory:")`, `create_collection(index_id, VectorParams(size=dim, distance=COSINE))`, `upload_points(batch_size=256)`, `query_points(…, with_payload=True, query_filter=Filter(must=[…]))` with `MatchAny` on all three keys (every point carries all three — Pitfall 3), point id `str(uuid5(POINT_NS, chunk_id))`, over-fetch + round-6dp + sort `(-score, chunk_id)` + cut. `from qdrant_client import …` only inside `QdrantMemoryStore.__init__`; `NumpyVectorStore` brute-force double in `testing/fakes.py` for parity (`scores within 1e-5`).

---

### `src/ai/wsi_ai/retrieval/index.py` (verified opener wrapper)

**Analog:** `src/ai/wsi_ai/knowledge/index_store.py:223-235` (signature above) + `knowledge/_index_checks.py` (private check list; `VerifyReport` lives there at `:96-104`, not in `index_store` — RESEARCH A4).

**Adapt for D-20/D-21:** exact pinned signature `open_rag_index(settings, index_id=None, *, embedder=None)`; steps resolve → build-or-accept embedder → delegate to `open_verified_index` (propagate unchanged; AST test forbids hash/identity/schema/fixture/registry/digest logic here) → templates check (`qf_version ∈ SUPPORTED_QF_VERSIONS`, topics ⊆ manifest topics, relations ⊆ `kg.RELATIONS`) → hydrate + `hydrate_ms`. `RagIndex` frozen dataclass takes `chunks/by_chunk_id/vectors/kg/…` from `OpenedRagIndex` (note `by_chunk_id: Mapping[str,int]` maps to row index — RESEARCH A4). The 23-row matrix comes from `testing/index_corruptions.py:84-280` (`INDEX_CORRUPTION_CASES`, `apply_index_corruption`).

---

### `src/ai/wsi_ai/retrieval/fusion.py` (weighted RRF)

**Analog:** none in-repo (no ranking/fusion exists). Use CONTEXT D-25 hand vectors as the test oracle (c2 0.040534, c3 0.027348, c1 0.016393, c4 0.012903; `[a,b]/[b,a]` tie 0.032522 → a first). Shared idiom only: `math.fsum` for order-independent summation (RESEARCH Standard Stack) and hits-below-τ dropped at stage `floor`.

---

### `src/ai/wsi_ai/retrieval/provenance.py` (10 checks + reason codes)

**Analog:** `src/ai/wsi_ai/features/feature_store.py:179-196` (ordered fail-closed checks, first failure raises — the shape Phase 11's `_index_checks.py` follows).

```python
    directory = Path(directory)
    if not FEATURE_ID_PATTERN.fullmatch(directory.name):
        raise FeatureCacheError(f"'{directory.name}' is not a published feature cache.")
```

**Adapt for D-26:** checks 1→10 in order, first failure sets the only reason, chunk → `dropped` at `provenance`; `REASON_CODES` (11 codes) + 6 non-provenance reasons as module constants. Check 3 uses `compute_chunk_id(source_id, section_path, text, dup_index)` (`ids.py:42-56` — thread `dup_index` from the payload row); check 5 reads `doc_length` from `manifest.sources[source_id]` (no payload field — RESEARCH A10/Pitfall 6), `None` = unbounded; check 2 validates `ChunkPayload` (`payload.py:78-134`); check 7's question-linked-KG exception and check 10's NFC-quote/span rule use `clean_text`/`resolve_quote` (`quotes.py:60-80`).

---

### `src/ai/wsi_ai/retrieval/selection.py` (dedup + facet-first budget)

**Analog (partial):** deterministic-output discipline from `privacy.py:186-200` (de-duplicated, sorted findings) — the algorithm (span-overlap ≥ `dedup_span_overlap`, cosine ≥ `dedup_cosine`, pass-1 plan order + pass-2 fused order, skip-never-truncate, `E1..Ek` keys, `selected_by`) is new. Budget sums payload `token_count_est`; caps `max_items/max_tokens_est/per_source_cap`.

---

### `src/ai/wsi_ai/retrieval/evidence_pack.py` (EvidencePack model)

**Analog:** `src/ai/wsi_ai/knowledge/payload.py:48-134` — `model_config = ConfigDict(extra="forbid", frozen=True)` (`:48`), `PayloadLicence` (`:51`), `ChunkPayload` (`:78`) with `url: str | None` key-always-present-nullable, `contains_dosage: Literal[False]`, `flags{synthetic,…}`.

**Adapt for D-33:** `EvidencePack` pydantic forbid/frozen superset of 13 D-16; contiguous `^E[1-9][0-9]?$` keys; `dropped` sorted stage-then-chunk_id; `content_sha256` over the pack minus `timings_ms`/`content_sha256`; schema snapshot at `tests/fixtures/retrieval/evidence_pack.schema.json` via `model_json_schema()`.

---

### `src/ai/wsi_ai/retrieval/retriever.py` (GraphRAGRetriever)

**Analog:** engine-behind-thin-CLI shape — `src/ai/wsi_ai/datasets/download.py` (engine called by a thin CLI; cf. 11-PATTERNS `normalizers/{__init__,run}.py` entry) + `gpu_session.py:102-135` for the lease-ordered call shape (NOT for lease acquisition — the retriever never acquires the lease, 14 D-12).

**Adapt for D-31/D-32:** `GraphRAGRetriever(index, embedder, *, config)` with `retrieve_pack/retrieve_with_trace/retrieve/index_identity`; one batched embed → per-facet search + `expand` → RRF → provenance → dedup/budget → backed facts + `assert_backed_facts`; `retrieve()` structurally satisfies 13 D-57; `mode` serialised only when ≠ hybrid; never writes files.

---

### `src/ai/wsi_ai/evidence_io.py` (12-02 file-I/O extension)

**Analog:** `src/ai/wsi_ai/knowledge/_fsio.py:54-85` (atomic write with sibling temp + fsync + `os.replace` + best-effort dir fsync + temp cleanup).

```python
def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write *data* to *path* through a sibling temp file, fsync and ``os.replace``.
    ...
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}-{secrets.token_hex(4)}")
```

**Adapt for D-34:** `write_evidence_json` = tmp + `os.replace` returning `sha256(evidence_json_bytes(packs))`; `read_evidence_json(path, *, expected_sha256=None)` checks file sha + canonical intent order (`summary→next_steps→follow_up`) + per-pack `content_sha256`; `pack_content_sha256` excludes `timings_ms` + `content_sha256`. Stdlib only — `test_evidence_io_is_stdlib_only` asserts no pydantic / no `wsi_ai.retrieval` in `sys.modules` (subprocess pattern below).

---

### `src/ai/wsi_ai/retrieval/testing/{__init__,fakes,synthetic}.py` + `testing/corpus/**`

**Analog:** `src/ai/wsi_ai/knowledge/testing/__init__.py:1-7` (docstring-only marker: "Never imported by production code paths") + `testing/synthetic.py:39, 323-450` (`SYNTHETIC_CORPUS_DIR`, `SyntheticKnowledge`, `_refuse_production_root`, `prepare_synthetic_knowledge`, `SyntheticIndex`, `build_synthetic_index(out_root, *, corpus_dir=SYNTHETIC_CORPUS_DIR, embedder_key="fake:hash-v1", activate=False)`).

**Adapt for D-21/D-43:** `build_synthetic_index(tmp, knowledge_src)` thin over Phase 11's builder with this phase's 4-source corpus (`synthetic_guideline_a/b/c` EN + `synthetic_patient_vi_d` VI, `flags.synthetic`, "SYNTHETIC TEST TEXT" header); `make_index()` in-memory + `ScriptedQueryEmbedder`; `NumpyVectorStore` double (here, per discretion); `regen_golden.py` like `knowledge/report.py`. Package data `"wsi_ai.retrieval" = ["testing/corpus/**/*"]` next to `pyproject.toml:48-49`. Import-guard test asserts production never imports `wsi_ai.retrieval.testing`.

---

### `src/ai/wsi_ai/evaluation/gold.py` (gold models + tooling CLI)

**Analog A (load → validate → problems → raise):** `src/ai/wsi_ai/evaluation/protocol.py:44-49, 74, 170-184` (see templates.py above for excerpts).

**Analog B (class-level `error_code` + `main(argv) -> int` CLI):** `src/ai/wsi_ai/evaluation/test_lock.py:46-55, 254-294`.

```python
class TestAccessRefused(RuntimeError):
    __test__ = False
    error_code = "test_access_refused"
```
plus `ArgumentParser(prog="python -m wsi_ai.evaluation.test_lock")` and `raise SystemExit(main())` (`:254-294`).

**Adapt for D-37/D-40/D-42:** pydantic forbid/frozen `GoldGroup/Nugget/SpanRef/GoldQuestion/ReportItem/QrelRow/QrelsMeta` with the D-38 id regexes; `load_gold_set(dir) -> GoldSet` (17 D-12 name); label constants generated from modes; subcommands `find-quote|resolve|validate|split|freeze|stats`; `find-quote` is `str.find` on NFC-folded text (no embeddings — import-guard asserted); `resolve` uses `quotes.resolve_quote` (`quotes.py:60-80`); `split` = fixed `rng.sample` algorithm (never shuffle); honesty vocabulary from `run_manifest.py:35` (`HONESTY_LEVELS = ("IMPLEMENTED", "SYNTHETIC-TESTED", "REAL-VERIFIED", "TRAINED-ON-REAL", "BLOCKED")`).

---

### Tests (all `src/ai/tests/test_retrieval_*.py`, `test_eval_gold_set.py`)

**Analog A (subprocess import guard):** `src/ai/tests/test_knowledge_import_guard.py:1-60`.

```python
API_SAFE_MODULES = [
    "wsi_ai.text.normalize",
    "wsi_ai.knowledge.errors",
    ...
    "wsi_ai.knowledge.index_files",
]

FORBIDDEN = ("torch", "numpy", "httpx", "qdrant_client", "networkx", "bs4", "lxml", "pypdf")


def _env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    return env


@pytest.mark.parametrize("module", API_SAFE_MODULES)
def test_api_safe_modules_light(module: str) -> None:
    code = (
        f"import sys; import {module}; "
        f"bad = [m for m in {FORBIDDEN!r} if m in sys.modules]; "
        "assert not bad, f'heavy import: {bad}'"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], env=_env(), capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr[-2000:]
```

Required because `conftest.py:16-23` imports imaging — every import-boundary test runs in a clean subprocess.

**Analog B (version pins):** `src/ai/tests/test_knowledge_version_pins.py:1-60` (fixture `fixtures/knowledge/version_pins.json` maps each version constant to its source sha; a source change without a version bump fails) + `src/ai/tests/test_contract_regression_pins.py:1-30` (measured-literal discipline, "Never edit a literal except in the commit that deliberately bumps the matching version").

**Analog C (live tests):** `src/ai/tests/test_knowledge_live_ollama.py:1-40` — `pytestmark = pytest.mark.ollama` (`:16`), live host from `WSI_LIVE_OLLAMA_HOST` (conftest points `WSI_OLLAMA_HOST` at dead port 9), every test skips with a stated reason when unreachable — never passes vacuously. Marker text pinned in `pyproject.toml:54` (`"ollama: needs a live local Ollama with the pinned model; run with -m ollama"`, `addopts = "-ra -q -m 'not ollama'"` at `:53`).

**Analog D (CLI tests):** `src/ai/tests/test_knowledge_index_cli.py:27-114` (in-process `main(argv)` + tmp dirs + capsys) and `:226-252` (`test_search_stub_retrieval_unavailable`, `test_search_stub_forwards` — the delegation tests Phase 12 extends).

**Analog E (isolation):** `src/ai/tests/conftest.py:188-210` (`_isolate_wsi_env` sets `WSI_OLLAMA_HOST→127.0.0.1:9`, `WSI_JOBS_DIR`, `WSI_KNOWLEDGE_DATA_DIR`, `WSI_INDEXES_DIR` to tmp; `WSI_KNOWLEDGE_DIR` stays unset).

**Analog F (paths parity):** `src/backend/tests/test_paths_parity.py:33-70` (`PATH_CONSUMERS` table + `EXPECTED` totality test; Phase 11's row comment "Phase 11 appended the KnowledgeSettings row; Phase 12 appends a RetrievalSettings row here" at `:38`).

---

### `src/ai/pyproject.toml` (MODIFY) + backend guard (verify-only)

**Analog:** itself, `src/ai/pyproject.toml:11-54` — core already has `httpx>=0.27,<1` + `pydantic>=2.6,<3` (`:20-21`, so D-04's core-add is a no-op), `rag-build` extra (`:44-48`), package-data `"wsi_ai.knowledge" = ["testing/corpus/**/*"]` (`:48-49`), pytest `testpaths/addopts/markers` (`:52-54`).

**Adapt for D-04:** add new extra `rag = ["qdrant-client>=1.19.1,<1.20", "networkx>=3.6,<4"]` (separate from `rag-build`), add `"wsi_ai.retrieval" = ["testing/corpus/**/*"]`, keep the single `ollama` marker entry (register only if Task 0 finds 11-01's missing). Backend `pyproject.toml` unchanged.

**Backend guard:** `src/backend/tests/test_analysis_api.py:178-194` already asserts `torch`, `timm`, `qdrant_client`, `weasyprint` absent from `sys.modules` — 12-02 keeps a verify-only task, no edit (RESEARCH A17).

---

### `experiments/benchmarks/retrieval_real_smoke.py` + gold data files

**Analog A (measured benchmark JSON):** `experiments/benchmarks/qdrant_memory.json` (`honesty_level: REAL-VERIFIED`, `recommended: {location: ":memory:", distance: cosine, upload_batch_size: 256}`) written by `experiments/spikes/spike_qdrant_memory.py` — smoke JSON holds IDs/counts/hashes only, scanned by `privacy.scan_public_payload(pack, url_fields={"url"}, forbid_internal_ids=True)` (`privacy.py:186-200`).

**Analog B (CLI arg style + GPU lease):** `experiments/datasets/tcga_nsclc/download.py:292-365` (`_Parser` usage-errors-as-JSON exit 2, `build_parser`, `_COMMANDS` table, `main(argv)->int`) + `runtime/gpu_lease.py:133-175` (`GpuLease(lock_path, *, holder_kind, holder_id, purpose)`; `holder_kind="cli"`, `holder_id="rag_search_<pid>"`, `purpose="rag_search"`; `acquire(timeout_s=…)`; `GpuBusyError` → exit 4).

**Gold data** (`knowledge/eval/gold_v1/`, `knowledge/queries/templates.yaml`): `templates.yaml` has **no analog** (first `knowledge/queries/` file — planner uses RESEARCH patterns); gold JSONL/manifest follow the committed-curated-data shape of `knowledge/sources.yaml` + `sources.lock.yaml`, with sha-pinning discipline from `test_knowledge_version_pins.py`.

---

## Shared Patterns

### CLI/JSON contract
**Source:** `src/ai/wsi_ai/knowledge/errors.py:268-340` (`exit_code_for`, `error_payload`, `run_cli`).
**Apply to:** `retrieval/cli.py`, `evaluation/gold.py` CLI, `retrieval_real_smoke.py`.
One `{ok, command, error{code,reason,message}|null, paths{…}}` object on stdout; logs on stderr; exit codes 0/2/3/4/5 (+6 `--fail-on-insufficient` in retrieval). Usage errors as JSON exit 2 (`download.py:292-297` `_Parser.error` shape, adapted to the stdout payload).

### Settings `from_env`
**Source:** `src/ai/wsi_ai/knowledge/settings.py:61-135`.
**Apply to:** `retrieval/config.py::RetrievalSettings`.
`resolve_dir_flag` for CLI args (repo-root-relative); absolute-only `WSI_*` env (`PathConfigError` on relative); unknown-key rejection; loopback-only host; captured synthetic env passthrough; `allow_synthetic_corpus` property.

### Atomic writes
**Source:** `src/ai/wsi_ai/knowledge/_fsio.py:21-85` (`ensure_within` `:21-53`, `atomic_write_bytes` `:54-85`).
**Apply to:** `evidence_io.write_evidence_json`, `regen_golden.py`, gold `freeze` (manifest write).
Tmp sibling + fsync + `os.replace` + best-effort dir fsync; root confinement for YAML-derived paths.

### Strict YAML loading
**Source:** `src/ai/wsi_ai/knowledge/_yaml.py:26-70` (`StrictLoader`, `load_strict(data, *, origin)`).
**Apply to:** `retrieval/templates.py`, gold loaders.
Rejects duplicate keys, non-`true`/`false` booleans, unquoted dates — the `jurisdiction: NO → False` class of bug.

### Canonical JSON + content ids
**Source:** `src/ai/wsi_ai/knowledge/canonical.py:22-40`, `ids.py:21-56`, `text/normalize.py:39-233`.
**Apply to:** `canonical.py`, `evidence_io.py`, `query_formulation.py`, `linking.py`, `provenance.py`, `selection.py`, `fusion.py`.
One byte encoding (no trailing newline); `\x1f`/`\x1e` id separators; `alias_key` imported, never re-implemented.

### Lazy heavy imports + subprocess guards
**Source:** `src/ai/tests/test_knowledge_import_guard.py:1-60`; lazy style `_index_checks.py:24` (policy), `:186, 286`, `index_files.py:395`, `cli.py:485`.
**Apply to:** `vector_store.py` (`qdrant_client` in `__init__` only), `kg_runtime.load_kg` (`networkx` inside function), `retrieval/__init__.py` (versions + `__getattr__` only), all `test_retrieval_import_guard.py` tests.
`qdrant_client` absent until store construction; `networkx` absent until `load_kg`; torch never.

### Synthetic fixtures + failure matrix
**Source:** `src/ai/wsi_ai/knowledge/testing/synthetic.py:39-450`, `testing/index_corruptions.py:84-280`.
**Apply to:** `retrieval/testing/*`, `test_retrieval_index_open.py` (23-row matrix through the wrapper asserting identical class object/`.reason`/`error_code`), `test_retrieval_linking.py` (XR-14 triple-outcome over `fixtures/knowledge/alias_collisions/`).

### Schema snapshots + version pins
**Source:** `src/ai/tests/test_knowledge_version_pins.py:1-60`, `test_contract_regression_pins.py:1-30`.
**Apply to:** `fixtures/retrieval/version_pins.json` (`{retriever_version, default_config_sha256, qf_version, templates_sha256}`), `evidence_pack.schema.json` (`model_json_schema()`), `test_retrieval_version_pins.py`, `test_retrieval_golden_packs.py`.

### Live `ollama` tests
**Source:** `src/ai/tests/test_knowledge_live_ollama.py:1-40`, `pyproject.toml:52-54`.
**Apply to:** `test_retrieval_live_ollama.py`.
`pytestmark = pytest.mark.ollama`, deselected by default; skip with reason when no pinned digest / no non-synthetic active index / unfrozen gold — never pass vacuously.

### GPU lease
**Source:** `src/ai/wsi_ai/runtime/gpu_lease.py:133-175`, `paths.py:154-208` (`gpu_lock_path`, `experiments_runs_dir`, `rag_indexes_dir`, `knowledge_dir`).
**Apply to:** CLI `search` (embed call only), `retrieval_real_smoke.py`.
`GpuLease(gpu_lock_path(), holder_kind="cli", holder_id="rag_search_<pid>", purpose="rag_search")`; `run.json` records `held|not_needed` (fake only); missing module → exit 4 `gpu_lease_unavailable`, no bypass. Never `gpu_session(device="cpu")`.

---

## No Analog Found

| File | Role | Data Flow | Reason |
|------|------|-----------|--------|
| `knowledge/queries/templates.yaml` | curated data | — | First `knowledge/queries/` file; no tracked YAML under `knowledge/` has the facet/relation-priority shape — planner uses RESEARCH D-15 content verbatim |
| `src/ai/wsi_ai/retrieval/fusion.py` (weighted RRF core) | service | transform | No ranking/fusion code exists in the repo; arithmetic + oracles come from CONTEXT D-25, idioms (`math.fsum`, total-order sort) from the Standard Stack |

Partial-match notes (analog covers module conventions, not the algorithm): `kg_runtime.py` expansion BFS (no graph traversal in repo — use networkx, not hand-rolled adjacency), `selection.py` facet-first budget (no budget code in repo), `provenance.py` checks 1–10 (check *shape* from `_index_checks`/`feature_store`, check *bodies* from D-26), gold `PROTOCOL.md` prose (executor-draftable docs, not content).

---

## Metadata

**Analog search scope:** `src/ai/wsi_ai/knowledge/`, `src/ai/wsi_ai/text/`, `src/ai/wsi_ai/runtime/`, `src/ai/wsi_ai/evaluation/`, `src/ai/wsi_ai/__init__.py`, `src/ai/wsi_ai/privacy.py`, `src/ai/tests/` (knowledge/contract/guard/live/cli/pins tests + fixtures), `src/ai/pyproject.toml`, `src/backend/tests/test_paths_parity.py`, `src/backend/tests/test_analysis_api.py`, `experiments/spikes/spike_qdrant_memory.py`, `experiments/datasets/tcga_nsclc/download.py`
**Files scanned:** ~45 (reads) + grep sweeps over `src/ai/wsi_ai`, `src/ai/tests`, `experiments`
**Pattern extraction date:** 2026-10-19
