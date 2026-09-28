# Research — Retrieval & Knowledge-Graph Layer (ClinicGraphRAG steps 2–5 + KG)

**Area:** RETRIEVAL · **Date:** 2026-09-28 · **Status:** planning research (no code written)
**Inputs read:** `.planning/research/PAPER.md` (paper spec), `AGENTS.md`, `docs/ARCHITECTURE.md`,
`docs/DECISIONS.md` (ADR-17…24), `src/ai/wsi_ai/features/feature_store.py`,
`src/ai/wsi_ai/imaging/patch_manifest.py::atomic_publish_dir`, `src/ai/wsi_ai/workers/*`,
and the paper PDF (§3.8, pp. 13–14).

The paper specifies these steps only in prose: *Clinical Query Formulation → Embedding Model → Qdrant
semantic search → Retrieved Snippets + Metadata*. It names a knowledge graph but never specifies one
(PAPER.md P7). Everything below is **our specification**. Where it goes beyond the paper, it says so.
Facts that could not be checked are marked **UNVERIFIED**.

> Correction to the task brief: the paper's **ref. 42 is MedSumGraph** (Kim D, Yoo S, Jeong O.,
> *Artif Intell Med* 2025, doi:10.1016/j.artmed.2025.103311), not MedGraphRAG. The paper cites it in
> an unrelated preprocessing sentence ("…224 × 224 × 3 [41, 42]", p. 8). §8.6 below compares both.

---

## 0. Decision summary

| # | Topic | Recommendation | Why (short) |
|---|-------|----------------|-------------|
| R1 | Vector store | **qdrant-client 1.19.x local mode, `QdrantClient(location=":memory:")`, loaded in each process from our own versioned index files.** No `path=` storage and no Qdrant server. | Keeps the paper's Qdrant. Avoids the one-process storage lock and the pickle-based on-disk format. Adds no extra service. No torch. |
| R2 | Where retrieval runs | In a **worker subprocess** (new job type `insight`), just before the LLM call. The API process only reads the persisted EvidencePack JSON and `chunks.jsonl`. | Same pattern as ADR-21. The API never imports torch or qdrant-client. |
| R3 | Embedder | **`bge-m3` (MIT, 567M, 1024-d, 8k context) served by local Ollama `/api/embed`**, pinned by model digest. The challenger for the evaluation phase is `qwen3-embedding:0.6b` (Apache-2.0, 639 MB). | Published cross-lingual results that include Vietnamese (MKQA vi R@100 76.6). No query instruction needed. Torch stays out of our processes. |
| R4 | Reranker | **None in the MVP.** Leave an optional `bge-reranker-v2-m3` stage behind a flag, to be adopted only if the evaluation shows a clear gain. | Ollama has no rerank endpoint (checked: 404 on 0.32.4). The corpus is small and pre-filtered. It costs about 1.1 GB and seconds per question. |
| R5 | Chunking | Section-aware packing: target ≈380 tokens, min 120, max 500, 1–2 sentences of overlap inside a section only. Tables are chunked on their own. Dosing content is excluded. | Guideline-style documents. Keeps every citation inside one section. |
| R6 | Chunk ID | `chk_` + sha256(source_id ␟ section_path ␟ NFC text)[:16]. The Qdrant point id is uuid5 of that. | Content-addressed, so it is stable across rebuilds when the text is unchanged. |
| R7 | Query formulation | Deterministic YAML templates keyed by (task label, intent). Each intent has 2–4 **facet** sub-queries whose terms are filled from KG neighbours. Confidence adds only an "uncertainty → confirmation/differential" facet, and only when the model is calibrated. | Matches the paper's "deterministic" requirement. Auditable, because query hashes are persisted. |
| R8 | VI questions | Embed the raw question with the multilingual embedder and add a deterministic EN anchor query from EN/VI KG alias linking. **No LLM translation in the retrieval path.** | Deterministic, fast, no second LLM call to attack. Covered by an EN↔VI parallel evaluation. |
| R9 | KG | A hand-curated YAML registry in git (≈40–70 nodes, ≈80–140 edges). Every edge carries a verbatim quote from an allowlisted source, and the build resolves each quote to chunk IDs (the build fails if a quote is not found). NetworkX `MultiDiGraph` at runtime. | Every edge carries evidence. No LLM extraction. Fits the tiny domain. |
| R10 | Fusion | Weighted **RRF (k = 60)** over the facet vector lists, the question list and the KG-evidence list. Then provenance checks, dedup, facet-coverage-first selection and a token budget. The result is an **EvidencePack** JSON. | Deterministic, needs no tuning of score scales, and is easy to test. |
| R11 | Provenance | Checks at build time and again at retrieval time (§9), each with a reason code. A chunk that fails is dropped and logged, never repaired. | Paper's mitigations made concrete. |
| R12 | Index build | `python -m wsi_ai.knowledge.cli index build …` builds `idx_<16hex>` (hash of corpus + chunker + embedder + KG + schema) in a temp dir under a `flock`, verifies it and publishes it by rename. Activation goes through an explicit `active.json` pointer. | Mirrors `feature_store.py` and the trusted model registry. |

---

## 1. Constraints that shape the design

| Project rule | Consequence for retrieval |
|--------------|---------------------------|
| The FastAPI process never imports torch (tested in `test_api_process_does_not_import_torch`) | Embedding runs in Ollama over HTTP (`httpx`, already installed). Retrieval code in `wsi_ai.knowledge` must be torch-free and must not import sentence-transformers. |
| Heavy AI runs only in worker subprocesses, max 1 concurrent, SQLite job store | Retrieval and generation run together as one `insight` job. There is no Redis/Celery, and no Qdrant server. |
| APIs expose opaque IDs | `index_id`, `chunk_id`, `doc_id`, `source_id`, `edge_id`, `node_id`. Public source URLs are citations, not filesystem paths. |
| Data, models and indexes live under `data/` (git-ignored) | Raw documents go to `data/knowledge/raw/`, built indexes to `data/indexes/rag/`. The curated registry and KG YAML (small, human-reviewed text) go in git under a top-level `knowledge/` directory, never in `src/`. |
| Weights are installed explicitly and pinned | `ollama pull bge-m3` is the explicit install step. The index manifest records the model **digest** from `/api/tags`, and a mismatch at query time makes the index `unavailable`. |
| Gated or licensed data is reported, not bypassed | A source is allowlisted only with a recorded licence. NCCN-style proprietary guidelines are **not** allowlisted unless a licence exists (§6.1). |
| Synthetic fixtures are never reported as performance | Synthetic corpora carry `flags.synthetic=true` and `source_id` prefixed `synthetic_`. They are refused by the production allowlist unless `WSI_ALLOW_SYNTHETIC_CORPUS=1` is set, which is only for tests (same pattern as ADR-22). |
| Honesty levels | The retrieval code can reach SYNTHETIC-TESTED with the fake embedder. It becomes REAL-VERIFIED only after running on the real corpus with the pinned embedder. Quality numbers come only from the curated qrels (§11). |

---

## 2. Process model

```
Browser ──POST /api/slides/{id}/insight {inference_id, intent, language, question?}──▶ FastAPI
FastAPI (no torch, no qdrant-client):
   validate IDs → resolve inference result (label, probs) → active index_id (active.json)
   → insight_id = hash(inference_id, index_id, intent, language, sha256(question), qf_version,
                       prompt_version, llm_id)   [final formula owned by the LLM area]
   → stored? 200 : JobStore.submit(job_type="insight", dedup_key=insight_id) → 202
Worker process  (python -m wsi_ai.workers.analysis_worker --job-id …; torch NOT imported for this job)
   1 open_rag_index(active)       verify manifest + file sha256 + embedder digest (§9.1)
   2 hydrate QdrantClient(":memory:") from vectors.npy + chunks.jsonl  (~1–2k points)
   3 formulate(label, intent, question, confidence)      deterministic → QueryPlan
   4 Ollama /api/embed (one batched call, bge-m3)         → query vectors
   5 Qdrant query_points per facet + KG expansion → RRF → provenance → dedup → budget
   6 EvidencePack.json  ──▶ LLM provider (LLM area) → answer + citations
   7 data/processed/<slide_id>/insight/<insight_id>/{evidence.json, answer.json}
FastAPI GET /api/insight/{insight_id}; GET /api/evidence/{index_id}/chunks/{chunk_id}
   (reads chunks.jsonl, applies licence display_allowed; no vector search in the API)
```

The index is small (~6 MB of vectors for 1,500 × 1024 float32), so every job can load it into memory
and throw it away when it ends. That removes any cross-process sharing.

---

## 3. (a) Vector store — Qdrant mode

### 3.1 Verified facts

| Fact | Evidence |
|------|----------|
| The latest client is **qdrant-client 1.19.1 (2026-09-16)**, Apache-2.0, Python ≥3.10. Dependencies: grpcio, httpx[http2], numpy (≥1.26 on py3.12), portalocker `<4.0,>=2.7`, protobuf, pydantic, urllib3. **No torch.** | https://pypi.org/pypi/qdrant-client/json · https://pypi.org/project/qdrant-client/#history |
| Local `path=` mode takes an **exclusive, non-blocking portalocker lock** on the storage folder. A second client fails with *"Storage folder … is already accessed by another instance of Qdrant client. If you require concurrent access, use Qdrant server instead."* It has no read-only option. | https://raw.githubusercontent.com/qdrant/qdrant-client/master/qdrant_client/local/qdrant_local.py |
| In local mode, `create_payload_index` does nothing apart from the warning *"Payload indexes have no effect in the local Qdrant."* Filtering still works by brute force. | same file |
| Local mode warns above **20,000 points** ("not recommended … consider Qdrant in Docker"). | same file |
| Local persistence is SQLite with **`pickle.dumps(point)` blobs** (`CREATE TABLE points (id TEXT PRIMARY KEY, point BLOB)`). | https://raw.githubusercontent.com/qdrant/qdrant-client/master/qdrant_client/local/persistence.py |
| API churn: 1.16.0 removed `search`, `recommend`, `upload_records` and others. 1.19.0 removed `add` and `query`. Use **`upsert` / `upload_points` / `query_points`**. | https://github.com/qdrant/qdrant-client/releases |
| Latest server is **v1.19.1** (Rust HNSW, real payload indexes, WAL, snapshots). The GitHub page showed an inconsistent year, so the exact release date is **UNVERIFIED**. | https://github.com/qdrant/qdrant/releases |
| **Qdrant Edge** (embedded engine, `qdrant-edge-py`) is **beta** ("API and functionality may change"). | https://qdrant.tech/documentation/edge/ |

### 3.2 Comparison

| Aspect | Local `path=` | **Local `:memory:` loaded from our artifact** | Server (docker `qdrant/qdrant:v1.19.1`) |
|--------|---------------|-----------------------------------------------|------------------------------------------|
| Engine | Python/numpy brute force | same | Rust, HNSW |
| Multi-process | ✗ one process per folder (lock) | ✓ each process has its own copy | ✓ many clients |
| Payload indexes | no effect | no effect (not needed below 5k points) | ✓ |
| Filters (`MatchAny`, `Range`, nested keys) | ✓ brute force | ✓ | ✓ indexed |
| On-disk format | SQLite + **pickle**, tied to the client version | **ours**: `vectors.npy` (`allow_pickle=False`) + canonical JSONL, sha256-verified | segments + WAL |
| Startup cost | open | upsert ~1–2k points, estimated < 2 s (**UNVERIFIED**, spike) | none (daemon) |
| Ops | none | none | container lifecycle, port, volume, version pin, health check |
| Fits "no microservices" | ✓ | ✓ | ✗ extra service |

**Recommendation R1.** Use `:memory:` loaded from our files. Qdrant stays the query engine, with
cosine distance, payload filters and the `query_points` API, as in the paper. The build CLI owns the
persistent format. Put a thin `VectorStore` protocol in front (`upsert_many`, `search(vector, filter,
limit)`, `close`) so that `QdrantServerStore(url=…)` can be added later with no change to callers, for
example if the corpus passes 20k points or multi-user serving becomes necessary. The CLI would then add
`index push --url`. Pin `qdrant-client>=1.19.1,<1.20`.

```python
client = QdrantClient(location=":memory:")
client.create_collection(index_id, vectors_config=VectorParams(size=1024, distance=Distance.COSINE))
client.upload_points(index_id, points=[PointStruct(id=str(uuid5(NS, c["chunk_id"])), vector=v, payload=c)
                                        for c, v in zip(chunks, vectors)], batch_size=256)
res = client.query_points(index_id, query=qvec, limit=20, with_payload=True,
        query_filter=Filter(must=[FieldCondition(key="source_id", match=MatchAny(any=allowlist)),
                                  FieldCondition(key="applicable_labels", match=MatchAny(any=[label])),
                                  FieldCondition(key="topic", match=MatchAny(any=intent_topics))]))
```

---

## 4. (b) Embedding model

### 4.1 Candidates

| Model | Params / size | Dim · ctx | Licence | VI support / evidence | Query prefix | Runtimes without torch |
|-------|---------------|-----------|---------|-----------------------|--------------|------------------------|
| **BAAI/bge-m3** | 567M; Ollama `bge-m3:567m` F16 **1.2 GB**, digest `790764642607` | 1024 · 8192 | MIT | Built for 100+ languages. **MKQA cross-lingual (non-EN query → EN Wikipedia passages), vi Recall@100: 76.6** vs mE5-large 75.4 vs BM25 46.6 (avg 75.1 / 70.9 / 39.9) | none needed | Ollama ✓, official ONNX in the HF repo (`onnx/model.onnx`) ✓, fastembed ✗ (not listed) |
| Qwen3-Embedding-0.6B | 0.6B; Ollama `qwen3-embedding:0.6b` q8_0 **639 MB**, digest `ac6da0dfba84` | 32–1024 (MRL) · 32k | Apache-2.0 | 100+ languages. MMTEB multilingual mean **64.33** vs bge-m3 59.56 vs mE5-large-instruct 63.22. No Vietnamese-specific number found | `Instruct: {task}\nQuery:{q}` (the card says leaving it out costs 1–5 %) | Ollama ✓ |
| intfloat/multilingual-e5-small / -base | 118M / 278M | 384 / 768 · 512 | MIT | `vi` listed among 94+ languages | `query: ` / `passage: ` | Ollama: no official build · fastembed: only `multilingual-e5-large` (2.24 GB) listed |
| BAAI/bge-small-en-v1.5 | 33M, 0.067 GB | 384 · 512 | MIT | **EN only**, so VI questions would need translation | optional instruction | fastembed ✓ |
| nomic-embed-text (v1.5) | 137M | 768 · 8192 | Apache-2.0 | English-centric (v2-moe is the multilingual variant) | `search_query: ` | Ollama ✓ |
| embeddinggemma | 300M | 768 | Gemma terms (custom) | multilingual | task prompts | Ollama ✓, but the licence needs review |
| ncbi/MedCPT (query + article encoders) | ~110M each (PubMedBERT-initialised) | 768 · query max 64 tokens | **Public domain** | **EN only**, trained on 255M PubMed search-log pairs | n/a | torch/transformers only; no Ollama build |
| PubMedBERT sentence models (e.g. NeuML/pubmedbert-base-embeddings) | 110M | 768 | Apache-2.0 (**UNVERIFIED**) | EN only | n/a | torch |

Sources: https://huggingface.co/BAAI/bge-m3 · https://arxiv.org/html/2402.03216 (MKQA Table 2) ·
https://ollama.com/library/bge-m3/tags · https://huggingface.co/Qwen/Qwen3-Embedding-0.6B ·
https://ollama.com/library/qwen3-embedding/tags · https://huggingface.co/api/models/intfloat/multilingual-e5-small ·
https://qdrant.github.io/fastembed/examples/Supported_Models/ · https://huggingface.co/ncbi/MedCPT-Query-Encoder ·
https://ollama.com/search?c=embedding

**Why not a biomedical model:** MedCPT and PubMedBERT models are EN-only, so every VI follow-up
would need a translation step (§7.3). They also need torch in the process that encodes queries. Our
corpus is small, curated and guideline-style, and our summary and next-steps queries are templated in
English. Biomedical models help most with rare-term PubMed search, which we do not do. The KG alias
linking in §8.4 covers exact biomedical tokens such as p40, TTF-1 and ROS1.

### 4.2 Runtime comparison

| Runtime | Torch in our process? | Explicit / pinned install | Memory impact | Notes |
|---------|:---------------------:|---------------------------|---------------|-------|
| **Ollama `/api/embed`** | **no** (HTTP via httpx) | `ollama pull bge-m3`, then pin the `digest` from `/api/tags` | Model lives in the Ollama process that is already running for the LLM | `input` accepts a list (batching). `truncate` defaults to true, and **we send `truncate:false`** so an oversize input errors out. Also accepts `keep_alive`, `options`, `dimensions`. Returns `embeddings`, `prompt_eval_count`. Vectors are L2-normalised. No rerank endpoint. |
| fastembed 0.8.1 (ONNX Runtime) | no | `cache_dir` + `local_files_only=True`. The default auto-download from HF **must be disabled** | Loads the model into our process (bge-m3 is not in its catalogue) | Deps: onnxruntime, tokenizers, huggingface-hub, … |
| onnxruntime + tokenizers directly (official bge-m3 ONNX) | no | Explicit download + sha256 (same pattern as `weights.py`) | ≈2.2 GB fp32 in the worker | Offline fallback if Ollama is absent (**UNVERIFIED** size) |
| sentence-transformers 6.1.0 | **yes** | HF download | torch + transformers | Allowed only in a worker. Not needed. |

Sources: https://docs.ollama.com/api/embed · https://raw.githubusercontent.com/ollama/ollama/main/docs/api.md ·
https://github.com/ollama/ollama/issues/6496 (normalisation) · https://pypi.org/pypi/fastembed/json ·
local probe `POST localhost:11434/api/rerank` returned HTTP 404 on Ollama 0.32.4 (2026-09-28).

### 4.3 Recommendation R3 and operating rules

- **Default embedder:** `ollama:bge-m3` with a pinned digest. Document template: `"{title} — {section_path}\n\n{text}"`.
  Query template: the raw string (bge-m3 needs no instruction).
- **Challenger** for the evaluation phase: `ollama:qwen3-embedding:0.6b` with the instruction template
  `Instruct: Given a question or topic about lung cancer pathology and care pathways, retrieve guideline passages that address it\nQuery:{q}`.
  The index identity includes the embedder, so the A/B costs only one extra offline build. Pick the
  winner on the **dev** qrels before the one-time test evaluation.
- **Embedder interface** (`wsi_ai.knowledge.embedders`): `EmbedderSpec(provider, model, digest, dim,
  query_template, document_template, max_tokens)` and `embed_documents(list[str]) / embed_queries(list[str])`.
  Implementations: `OllamaEmbedder` (httpx), `FakeHashEmbedder` (deterministic, for tests),
  and later `OnnxEmbedder`.
- **Digest pinning:** at build time, read `GET /api/tags` and store `models[].digest` (full sha256) in the
  manifest. At query time, if the digest differs, the index status is `embedder_mismatch` and no
  retrieval runs. This follows the "installed explicitly, verified" rule for weights.
- **Memory on 4 GB VRAM / 4–5 GB free RAM:** batch every query of one request into a single
  `/api/embed` call before the LLM runs. Query time uses `options: {"num_gpu": 0}` (CPU) and
  `keep_alive: "0"`, so bge-m3 never evicts Qwen from VRAM or stays in RAM. The index build may use
  the GPU, since no LLM job runs then. Whether `num_gpu` is honoured on `/api/embed` is **UNVERIFIED**,
  so it is spike item S2.
- **Consistency checks** (at build time and in the spike): re-embed 20 random chunks one at a time on
  the query-time backend (CPU). Require cosine ≥ 0.999 against the stored vectors. This catches
  CPU-vs-GPU or batched-vs-single drift.
- **Latency (estimates, UNVERIFIED — spike S1):** a warm CPU query embedding of ≤ 64 tokens takes
  about 50–150 ms. A cold load of 1.2 GB takes about 1–3 s. Embedding 1,500 chunks of ~400 tokens takes
  about 5–12 min on CPU and about 1 min on GPU.

---

## 5. (c) Reranker (optional)

| Option | Size / licence | Runtime on this box | Cost per question (20 candidates × ~450 tokens) | Verdict |
|--------|----------------|---------------------|-----------------------------------------------|---------|
| BAAI/bge-reranker-v2-m3 | 568M, Apache-2.0 | Needs torch (sentence-transformers CrossEncoder) or a self-exported ONNX in the worker. Not in fastembed. Not in Ollama. | GPU fp16: ~0.3–0.6 s but contends with Ollama for 4 GB VRAM. CPU: ~4–10 s (**UNVERIFIED**) | Optional stage after the evaluation |
| jina-reranker-v2-base-multilingual | 1.11 GB, **CC-BY-NC-4.0** | fastembed ✓ (ONNX) | CPU ~2–5 s (**UNVERIFIED**) | NC licence: acceptable for a course, flag it |
| Qwen3-Reranker-0.6B | Apache-2.0 (**UNVERIFIED**) | torch / llama.cpp server | n/a | Watch only |
| None (MVP) | — | — | 0 | **Default** |

Sources: https://huggingface.co/api/models/BAAI/bge-reranker-v2-m3 · https://qdrant.github.io/fastembed/examples/Supported_Models/ ·
https://github.com/ollama/ollama/issues/10467 · https://github.com/ollama/ollama/pull/7219

A reranker is not worth it in the MVP. After label, topic and allowlist filtering, the candidate pool is
a few hundred chunks, and the KG already sends the key evidence up. Keep `reranker: none |
bge-reranker-v2-m3` as a config key. **Adoption rule:** turn it on only if it raises dev-set nDCG@5 by
≥ 0.05 **and** keeps warm retrieval p95 ≤ 2 s without an OOM in the Ollama co-residency test.

---

## 6. (d) Corpus normalisation, chunking and payload

### 6.1 Source registry (in git: `knowledge/sources.yaml`)

```yaml
- source_id: nci_pdq_nsclc_treatment_hp          # slug, stable, allowlist key
  title: "Non-Small Cell Lung Cancer Treatment (PDQ®)–Health Professional Version"
  publisher: "National Cancer Institute"
  url: "https://www.cancer.gov/types/lung/hp/non-small-cell-lung-treatment-pdq"
  format: html                                      # html | jats_xml | pdf
  language: en
  licence: {id: "US-Gov-NCI-text-free-of-copyright", display_allowed: true,
            attribution: "Originally published by the National Cancer Institute."}
  publication_year: 2025
  source_version: "2025-05-15"                      # "Latest Updates" date
  evidence_type: evidence_summary
  default_applicable_labels: [LUAD, LUSC]
  section_rules:                                    # curator-set; never inferred by an LLM
    - {match: "Treatment of Stage", action: exclude}          # stage-specific treatment
    - {match: "Cellular and Molecular Classification", topic: molecular_testing}
  sha256: null                                      # set by `sources pin` after human review
  status: active                                    # active | revoked
```

Verified reuse facts for the likely primary source: NCI states that "all text within National Cancer
Institute (NCI) products is free of copyright and may be reused without our permission", with credit to
NCI. Graphics may be copyrighted (https://www.cancer.gov/policies/copyright-reuse). The PDQ NSCLC HP
summary was last updated 2025-05-15. It has sections on cellular and molecular classification and
mentions IHC and EGFR/ALK/ROS1/BRAF/RET/NTRK/MET/KRAS/HER2
(https://www.cancer.gov/types/lung/hp/non-small-cell-lung-treatment-pdq).
Specific marker panels (TTF-1/Napsin A vs p40/p63/CK5/6) need another open source, for example the
PMC/Springer-open article by Gurda et al. 2015, *Clin Transl Med* (https://www.ncbi.nlm.nih.gov/pmc/articles/PMC4417108/,
licence **UNVERIFIED**, probably CC BY). NCCN content is proprietary and licensed commercially (for
example the OpenEvidence deal, https://ascopost.com/news/november-2025/nccn-guidelines-to-be-integrated-into-openevidence-medical-ai-platform/),
so it must **not** be allowlisted without a licence. Final corpus selection belongs to the corpus/KB work.
Here I only fix the **schema** it must fill.

### 6.2 Normalisation (normalizer_version `norm-1.0.0`)

Each format has its own parser. All of them produce `NormalizedDoc{source_id, source_sha256, blocks:[{section_path,
block_type ∈ heading|paragraph|list_item|table|caption, text}], full_text}`:

- `jats_xml` (preferred for PMC OA): stdlib `xml.etree` or `lxml` 6.1. Section hierarchy comes from `<sec><title>`.
- `html` (PDQ): `beautifulsoup4` 4.15 + `lxml`. Keep the main content only and use h2/h3/h4 as
  section_path. The CSS selector is **UNVERIFIED** (spike S4).
- `pdf`: `pypdf` 6.19 (BSD) as a fallback only. Avoid PyMuPDF (AGPL).
- Text hygiene: Unicode NFC. Strip control and zero-width characters. Collapse whitespace. Keep
  hyphenated marker names intact (`TTF-1`, `PD-L1`). Drop references, figure images and navigation.
- Tables become one chunk per table (or per ≤ 12 rows), with rows written as `Header: value; …`, and
  `block_type=table`.
- **Dosage exclusion:** any block matching `\b\d+(\.\d+)?\s?(mg|mcg|µg|g|mL|mg/m2|mg/m²|mg/kg|AUC\s?\d)\b`
  or containing "dose" together with a number is **excluded** from the index and counted in the
  manifest (`excluded_dosage_blocks`). This backs up the no-dosage safety rule.

### 6.3 Chunker (`chunker_id: sectioned`, `chunker_version: 1.0.0`)

1. Never cross a section boundary (the deepest heading level ≤ h4).
2. Pack consecutive blocks of the same section until **target 380** estimated tokens. **Max 500**,
   **min 120**. A section below the minimum merges with the next sibling under the same parent, and
   `section_path` records both.
3. A block above the maximum is split at sentence boundaries. Use a regex splitter with an
   abbreviation guard (`e.g.`, `i.e.`, `et al.`, `Fig.`, `vs.`, `No.`, `approx.`).
4. **Overlap:** repeat the last 1–2 sentences of the previous chunk (≤ 80 est. tokens, ≤ 20 %), only inside
   the same section.
5. Token estimate: `ceil(words × 1.35)`. This is deterministic and needs no tokenizer. Check it
   against the embedder's `prompt_eval_count` when embedding, record `token_count_embedder`, and fail
   the build if it exceeds the embedder `max_tokens` (bge-m3 8192, e5 512).
6. The embedded text gets the contextual header `"{title} — {' > '.join(section_path)}\n\n{text}"`.
   The displayed snippet is `text` alone.

**Chunk ID (R6):** `chunk_id = "chk_" + sha256(source_id + "\x1f" + "/".join(section_path) + "\x1f" + nfc(text))[:16]`.
If the same text appears twice in the same section, append `#2`, `#3` before hashing. Qdrant point id =
`uuid5(UUID("6f1c…fixed"), chunk_id)`. `doc_id = "doc_" + sha256(source_id + source_sha256)[:16]` is the
paper's "citation trace / document ID" for the exact document version. The KG and the qrels point to
evidence through **quotes**, not raw chunk IDs (§8.3), so re-chunking never breaks them.

### 6.4 Payload schema (`chunk-payload/1.0`) — one per Qdrant point and per `chunks.jsonl` line

| Field | Type | Req | Origin | Notes |
|-------|------|:---:|--------|-------|
| `source_id` | str | ✓ | **paper** | allowlist key |
| `publication_year` | int | ✓ | **paper** | from the registry. A source without it is not allowlisted |
| `section` | str | ✓ | **paper** | leaf heading |
| `guideline_context` | str | ✓ | **paper** | `"{guideline short name} — {top-level section}"`, e.g. "NCI PDQ NSCLC (HP) — Cellular and Molecular Classification" |
| `doc_id` | str | ✓ | **paper** (citation trace) | exact document version |
| `citation` | {text, locator, url_fragment?} | ✓ | paper (citation trace) | formatted reference + section locator |
| `chunk_id`, `schema_version` | str | ✓ | ours | |
| `title`, `publisher`, `url` | str | ✓ | ours | public URL only, never a local path |
| `licence` | {id, display_allowed, attribution} | ✓ | ours | `display_allowed=false` means the chunk may ground the LLM but its text is not shown or printed (**policy decision for the LLM/UI areas**) |
| `retrieved_at` | ISO-8601 UTC | ✓ | ours | set by `sources fetch` |
| `source_sha256`, `source_version` | str | ✓ | ours | |
| `language` | BCP-47 str | ✓ | ours | from the registry (`en`), never auto-detected |
| `section_path` | list[str] | ✓ | ours | |
| `topic` | enum | ✓ | ours | `overview, histopathology, ihc, molecular_testing, pdl1, staging_workup, referral_mdt, care_pathway, treatment_general, patient_support` |
| `evidence_type` | enum | ✓ | ours | `guideline_recommendation, evidence_summary, review, primary_study, reference_text, terminology, patient_education` |
| `applicable_labels` | list[str] (non-empty) | ✓ | ours | task label strings, e.g. `[LUAD]`, `[LUAD, LUSC]`. Assigned by curator rules |
| `kg_entities` | list[node_id] | – | ours | deterministic alias tagging at build |
| `text`, `text_sha256`, `embed_text_sha256` | str | ✓ | ours | |
| `char_start`, `char_end`, `chunk_ordinal` | int | ✓ | ours | span in `NormalizedDoc.full_text` |
| `token_count_est`, `token_count_embedder` | int | ✓/– | ours | |
| `chunker_version`, `normalizer_version` | str | ✓ | ours | |
| `flags` | {synthetic: bool, contains_dosage: false} | ✓ | ours | `contains_dosage` must be false (excluded at build) |

**Intent → allowed topics** (a Qdrant filter):

| Intent | Topics |
|--------|--------|
| `summary` | overview, histopathology, ihc, care_pathway |
| `next_steps` | care_pathway, ihc, molecular_testing, pdl1, staging_workup, referral_mdt |
| `follow_up` | all indexed topics, including treatment_general. Stage-specific treatment and prognosis sections are **excluded at curation** |

---

## 7. (e) Deterministic Clinical Query Formulation (`qf-1.0.0`)

### 7.1 Inputs and outputs

- **Input:** `task_id`, `predicted_label`, optional `confidence {value, calibrated: bool}`, `intent ∈ {summary,
  next_steps, follow_up}`, optional `question`, and the output language, which does **not** affect
  retrieval. Nothing else is accepted: no patient data, and no stage, smoking or age information (paper
  p. 13: "does not attempt to infer clinical status beyond the predicted class label").
- **Output:** `QueryPlan{queries:[{facet_id, text, sha256, weight, origin: template|question|anchor}],
  seeds, kg_relations, max_hops, filter, qf_version}`. It is persisted in the EvidencePack.
- **Label mapping:** the label must map exactly to a KG node via `task_labels[task_id]`. If it does not, fail
  with `kg_label_unmapped`. There is no fuzzy matching.

### 7.2 Templates (`knowledge/queries/templates.yaml`)

```yaml
qf_version: "qf-1.0.0"
intents:
  summary:
    relations: {is_a: 1, has_feature: 1, marker_positive: 1, confirmed_by: 1}     # relation: max hops
    facets:
      - {id: definition,   w: 1.0, t: "{label_en}: definition and place among non-small cell lung cancer subtypes"}
      - {id: morphology,   w: 1.0, t: "{label_en} histopathologic features on H&E: {kg.has_feature}"}
      - {id: confirmation, w: 0.8, t: "how a pathologist confirms {label_en}: {kg.confirmed_by}; immunohistochemistry {kg.marker_positive}"}
  next_steps:
    relations: {confirmed_by: 1, marker_positive: 1, typically_tested_for: 1, referred_to: 2, next_step: 3}
    facets:
      - {id: confirmation, w: 1.0, t: "after a histopathology finding of {label_en}: pathologist review and confirmation, {kg.confirmed_by}"}
      - {id: biomarkers,   w: 1.0, t: "{label_en}: biomarker and molecular testing typically performed: {kg.typically_tested_for}"}
      - {id: staging,      w: 0.8, t: "{label_en}: staging evaluation and imaging workup performed by the care team"}
      - {id: referral,     w: 0.8, t: "{label_en}: specialists and multidisciplinary team involved: {kg.referred_to}"}
  follow_up:
    relations: {"*": 1}                      # 1 hop from each seed, all relations
    facets:
      - {id: anchor, w: 0.7, t: "{label_en}: {linked_entities_en}"}   # omitted when no entity is linked
confidence:
  use: only_if_calibrated                    # uncalibrated → value passed to the LLM as "uncalibrated score", no facet
  low_band: "< 0.70"                         # placeholder; set on the validation split (eval area)
  low_band_facet: {id: differential, w: 0.8,
     t: "distinguishing {label_en} from {other_label_en}: immunohistochemistry panel and pathologist confirmation when morphology is ambiguous"}
```

- `{kg.<relation>}` expands to the EN names of the seed's neighbours over that relation, **sorted by
  (edge priority, node_id)** and capped at 8 terms. The query text therefore changes only when the KG
  version changes.
- `{label_en}` comes from the KG node name, e.g. "lung adenocarcinoma (LUAD)".
- **Confidence rule (paper p. 13: "strictly as model confidence and not as severity or staging"):**
  confidence can only **add** the `differential` facet, which asks for confirmation content, never
  severity content. A unit test asserts that confidence-derived text and label display strings contain
  none of the forbidden terms (EN: severe, advanced, aggressive, stage, metastatic, urgent, terminal,
  prognosis, survival. VI: nặng, tiến triển, giai đoạn, di căn, khẩn cấp, giai đoạn cuối, tiên lượng,
  sống còn). Procedure words such as "staging evaluation" may appear only in fixed next_steps facets
  that do not depend on confidence.

### 7.3 Free-text follow-up questions (EN or VI)

| Option | Deterministic | Latency | Risk | Verdict |
|--------|:-------------:|---------|------|---------|
| **A. Multilingual dense embedding of the raw question** | ✓ | +0 (same batch) | Weaker on rare VI medical terms (**UNVERIFIED**) | **Use** (bge-m3 MKQA vi R@100 76.6 vs BM25 46.6) |
| **B. EN anchor query from KG alias linking (EN+VI aliases)** | ✓ | ~1 ms | Only covers known entities | **Use**. Gives a deterministic "translation" of the key terms |
| C. LLM translation VI→EN before retrieval | ✗ (sampling, model drift) | +3–15 s on this GPU (**UNVERIFIED**) | Mistranslated terms, a second prompt-injection surface, VRAM swap | **Reject**. Keep only as an eval-gated fallback flag |
| D. EN-only biomedical embedder + translation | ✗ | as C | as C | Reject |

Procedure: NFC-normalise, trim and cap the question at 1,000 chars, then run alias linking (§8.4). The
query set is {raw question (w 1.0, origin=question)} ∪ {anchor facet if any entities were linked}. The
KG seeds are the label node plus the linked nodes. Retrieval is **stateless per question**: earlier
turns are not re-queried, which keeps it auditable. The LLM area may pass conversation history to the
generator. If the raw question matches no chunk above the similarity floor and links no entity, the
status is `insufficient_evidence`, and the LLM must answer with the standard "cannot answer from the
available evidence" template.

**Evaluation gate:** on the parallel EN/VI dev qrels, VI Recall@5 must be ≥ 0.9 × EN Recall@5. If it
falls short, first extend the VI aliases. Consider option C only after that.

---

## 8. (f) Knowledge graph

### 8.1 Entity types

| Type | Examples (seed list; each edge still needs allowlisted evidence) |
|------|-----------------------------------------------------------------|
| `Subtype` | NSCLC (NCIt C2926), **LUAD** (NCIt C3512), **LUSC** (NCIt C3493) |
| `HistologicFeature` | LUAD: gland formation; lepidic / acinar / papillary / micropapillary / solid patterns; intracytoplasmic mucin. LUSC: keratinisation, keratin pearls, intercellular bridges |
| `IHCMarker` | LUAD: TTF-1 (NKX2-1), Napsin A. LUSC: p40, p63, CK5/6 |
| `MolecularTest` | EGFR, ALK, ROS1, BRAF V600E, KRAS G12C, MET exon 14, RET, NTRK, HER2 (ERBB2), PD-L1 (IHC) |
| `DiagnosticProcedure` | histopathologic review, IHC panel, molecular / NGS testing, biopsy, chest CT, PET-CT, brain MRI, mediastinal staging (EBUS-TBNA) |
| `SpecialistRole` | pathologist, pulmonologist, medical oncologist, thoracic surgeon, radiation oncologist, multidisciplinary tumour board |
| `CarePathwayStep` | pathology confirmation → IHC subtyping → biomarker testing → staging evaluation → MDT review → treatment planning by clinicians |

NCIt codes were verified on 2026-09-28 via `https://api-evsrest.nci.nih.gov/api/v1/concept/ncit/{code}` (NCIt 26.08e).
The NCIt licence is CC BY 4.0 (https://evs.nci.nih.gov/license). **Do not** use UMLS, which requires a
licence agreement and is what MedGraphRAG relies on.

### 8.2 Relations (domain → range; direction matters)

| Relation | Domain → Range | Used by intents | Priority |
|----------|----------------|-----------------|:--------:|
| `is_a` | Subtype → Subtype | summary | 1 |
| `has_feature` | Subtype → HistologicFeature | summary, follow_up | 2 |
| `marker_positive` (qualifier e.g. "typically positive") | Subtype → IHCMarker | summary, next_steps, follow_up | 2 |
| `marker_negative` (optional) | Subtype → IHCMarker | follow_up, differential | 4 |
| `confirmed_by` | Subtype → DiagnosticProcedure | summary, next_steps | 1 |
| `typically_tested_for` (qualifier e.g. "in advanced non-squamous NSCLC") | Subtype → MolecularTest | next_steps, follow_up | 2 |
| `referred_to` | Subtype \| CarePathwayStep \| DiagnosticProcedure → SpecialistRole | next_steps | 3 |
| `next_step` (must be a DAG) | CarePathwayStep → CarePathwayStep | next_steps | 3 |

Qualifiers are **evidence text summaries written by curators** (EN). They never state patient-specific
conditions as facts about the patient.

### 8.3 Storage and schema (`knowledge/kg/nsclc_luad_lusc.kg.yaml`, `kg-schema/1.0`)

```yaml
kg_schema_version: "1.0"
kg_id: nsclc_luad_lusc
nodes:
  - id: subtype:luad
    type: Subtype
    name: {en: "Lung adenocarcinoma (LUAD)", vi: "Ung thư biểu mô tuyến phổi"}
    aliases: {en: ["LUAD", "adenocarcinoma of the lung", "pulmonary adenocarcinoma"],
              vi: ["ung thư biểu mô tuyến", "UTBM tuyến"]}
    task_labels: {tcga_nsclc_luad_lusc: LUAD}          # exact classifier label string (dataset phase fixes task_id)
    codes: {ncit: C3512}
  - id: marker:ttf1
    type: IHCMarker
    name: {en: "TTF-1 (NKX2-1)", vi: "TTF-1"}
    aliases: {en: ["TTF1", "TTF 1", "thyroid transcription factor-1", "NKX2-1"], vi: []}
edges:
  - id: e:luad.marker_positive.ttf1
    source: subtype:luad
    relation: marker_positive
    target: marker:ttf1
    qualifier: {en: "typically positive; used with napsin A to support adenocarcinoma"}
    evidence:                                          # ≥1 required; verbatim quote ≤ 300 chars
      - {source_id: pmc_gurda_2015_ihc, section: "Results", quote: "<verbatim sentence from source>"}
    curated_by: "<reviewer>"
    reviewed_at: 2026-10-XX
    status: active                                     # active | retired
```

**Compilation** is part of `index build`:
1. Validate against the schema (pydantic): node and relation enums, the domain/range table, unique
   ids, every edge has ≥ 1 evidence with an allowlisted `source_id`, the `next_step` subgraph is acyclic,
   there are no orphan nodes (except `Subtype`), and aliases are unique per language unless marked
   `ambiguous_ok`.
2. Resolve evidence. NFC-normalise the quote and search for it in the source's `NormalizedDoc.full_text`
   (after whitespace collapse). **It must occur exactly once in that source**; otherwise the build fails
   with `unresolved_evidence` or `ambiguous_evidence`. Map the char span to every chunk that overlaps it,
   giving `evidence_chunk_ids`.
3. Write `kg.json` (nodes, edges with `evidence_chunk_ids`, alias index). `kg_version = "kg_" +
   sha256(canonical YAML)[:16]`.
4. At runtime, load it into a `networkx.MultiDiGraph` (networkx 3.7 is BSD. Today it is present only as a
   torch dependency, so **declare it** in the new extra). No SQLite is needed at this size (< 1k
   elements). Git history plus `kg_version` gives the audit trail.

Target size: 40–70 nodes and 80–140 edges for two subtypes. Human curation effort: about 1–2 days for
the first version, plus review by a VI-speaking clinician or pathologist for the `vi` names and aliases
(**open question**).

### 8.4 Entity linking (follow-up questions)

The alias index is built from `name` + `aliases` in both languages. Normalisation is NFC → casefold →
unify Vietnamese tone placement (`oà↔òa, oá↔óa, oả↔ỏa, oã↔õa, oạ↔ọa`, and likewise for `oe` and `uy`)
→ collapse whitespace and hyphens inside short alphanumeric tokens (`TTF-1 = TTF1 = TTF 1`). Matching is
longest-first on word boundaries (`(?<!\w)p40(?!\w)`). A diacritics-stripped key (`đ→d`) is a fallback
only for aliases of ≥ 2 syllables. VI words need no word segmentation, because the matching is at
string level and bge-m3's SentencePiece handles VI natively.

### 8.5 GraphRAG retrieval algorithm (`retriever_version: graphrag-rrf-1.0.0`)

```python
def retrieve(req, index, embedder, cfg) -> EvidencePack:
    plan  = formulate(req, index.kg, templates)                      # §7, pure function
    qvecs = embedder.embed_queries([q.text for q in plan.queries])   # ONE /api/embed call
    lists = []
    for q, v in zip(plan.queries, qvecs):                            # vector lists
        hits = index.store.search(v, filter=plan.filter, limit=cfg.k_vec)        # k_vec = 20
        hits = [h for h in hits if h.cosine >= cfg.tau]                            # floor τ (dev-tuned)
        lists.append(Ranked(q.facet_id, q.weight, hits))
    kg_hits = kg_expand(index.kg, plan.seeds, plan.relations)       # BFS; order = (hop, rel priority, edge_id)
    lists.append(Ranked("kg", cfg.w_kg, kg_hits))                    # w_kg = 0.7
    fused = rrf(lists, k=60)                  # score = Σ w_l / (60 + rank_l); ties → chunk_id asc
    ok, dropped = provenance.filter(fused, index, req)              # §9.2, reason codes
    ok = dedup(ok)                            # same chunk_id; span overlap ≥ 50 % same source; cosine ≥ 0.95
    sel = select(ok, facets=plan.queries, max_items=6, max_tokens_est=1800, per_source_cap=3)
    facts = [e for e in kg_hits.edges if set(e.evidence_chunk_ids) & sel.chunk_ids]   # only backed facts
    return EvidencePack(plan, sel, facts, dropped, status=("ok" if sel else "insufficient_evidence"))
```

- **Seeds:** the label node (weight 1.0) plus nodes linked from the question (weight 0.8). The KG list
  holds the evidence chunk IDs of the traversed edges in traversal order. For follow-ups, only 1 hop per seed.
- **Selection with facet coverage first:** pass 1 takes the best unselected chunk from each facet list
  in template order, which counters the paper's "partial grounding when evidence is fragmented". Pass 2
  fills the rest by fused score. A chunk is never truncated. If it does not fit, it is skipped.
- **Invariant:** every KG fact sent to the LLM has ≥ 1 of its evidence chunks among the selected items
  (`facts[i].evidence ⊆ items[*].key`). Facts without backing are dropped.
- **Defaults to tune on dev only:** τ (bge-m3 cosine floor, placeholder 0.40, **UNVERIFIED**), `k_vec`
  20, RRF k = 60 (Cormack, Clarke & Büttcher, SIGIR 2009, doi:10.1145/1571941.1572114), `w_kg` 0.7,
  `max_items` 6, `max_tokens_est` 1,800. The final budget belongs to the LLM area and depends on Qwen
  `num_ctx`.

**EvidencePack (`evidence-pack/1.0`)**, persisted as `evidence.json`:

```json
{"schema_version":"evidence-pack/1.0","status":"ok",
 "index_id":"idx_…","kg_version":"kg_…","qf_version":"qf-1.0.0","retriever_version":"graphrag-rrf-1.0.0",
 "input":{"task_id":"…","predicted_label":"LUAD","confidence":{"value":0.91,"calibrated":true,"band":"high"},
          "intent":"next_steps","question":null,"question_sha256":null},
 "queries":[{"facet_id":"biomarkers","origin":"template","text":"…","sha256":"…","weight":1.0}],
 "kg":{"seeds":["subtype:luad"],"linked_entities":[],
       "facts":[{"edge_id":"e:luad.typically_tested_for.egfr","subject":"subtype:luad",
                 "relation":"typically_tested_for","object":"test:egfr","qualifier_en":"…","evidence":["E2"]}]},
 "items":[{"key":"E1","chunk_id":"chk_…","fused_score":0.0331,
           "signals":{"vector":[{"facet_id":"confirmation","rank":1,"cosine":0.71}],"kg":[{"edge_id":"…","hop":1}]},
           "text":"…","metadata":{"source_id":"…","doc_id":"…","title":"…","section":"…","publication_year":2025,
           "guideline_context":"…","citation":{"text":"…","locator":"…"},"url":"…","licence":{"…":"…"}}}],
 "dropped":[{"chunk_id":"chk_…","reason":"below_similarity_floor"}],
 "budget":{"max_items":6,"max_tokens_est":1800,"used_tokens_est":1490},
 "timings_ms":{"hydrate":0,"embed":0,"search":0,"kg":0,"total":0}}
```

### 8.6 Why a minimal curated KG and not an existing GraphRAG framework

| System | How the graph is built | Retrieval | Fit here |
|--------|------------------------|-----------|----------|
| Microsoft GraphRAG (Edge et al., arXiv 2404.16130; `graphrag` 3.2.0) | An LLM extracts an entity graph, then Leiden communities, then **LLM-written community summaries** | Map-reduce over community summaries for "global sensemaking" questions | ✗ Answers are grounded in LLM-generated summaries, which are second-order and cannot be cited. Indexing needs heavy LLM calls. 25 direct deps including azure-*, spacy, nltk, pandas, pyarrow. Our questions are narrow and anchored to one label |
| LightRAG (Guo et al., arXiv 2410.05779; `lightrag-hku` 1.5.7) | Per-chunk LLM entity/relation extraction, incremental updates | Dual-level (low/high keyword) graph + vector | ✗ Extracted edges are unvalidated. Deps include google-genai, pandas, tiktoken, nano-vectordb |
| MedGraphRAG (Wu et al., arXiv 2408.04187) | Triple-linked graph: user docs ↔ credible medical sources ↔ controlled vocabularies (UMLS) | U-Retrieval (top-down precise + bottom-up refinement) | ~ The idea of linking to credible sources is the one we keep. UMLS licence and LLM extraction ✗ |
| MedSumGraph (Kim, Yoo & Jeong, *Artif Intell Med* 2025, paper ref 42; https://pubmed.ncbi.nlm.nih.gov/41319399/) | GraphRAG + structured medical knowledge summaries + optimised prompts | Graph + summaries, evaluated on multiple-choice MedQA | ✗ Aims at QA accuracy, not provenance. Summaries are generated |
| **Ours** | **Human-curated YAML. Every edge carries a verbatim quote resolved to chunk IDs at build** | Label-seeded k-hop expansion restricted by intent + vector facets + RRF | ✓ Deterministic, fully traceable, adds no dependencies (networkx), sized for 2 classes |

Why the minimal design: (1) our domain has two labels and a few dozen facts, so LLM extraction adds cost
and hallucination risk without adding coverage. (2) The paper's own requirement is *provenance-preserving*
evidence, and only human-validated edges with resolved quotes meet it. (3) The KG earns its place here
mainly as **query expansion and evidence routing** (which IHC markers, tests and specialists to fetch
evidence for), and as structured facts for the prompt. It does not do open-ended multi-hop reasoning.
(4) The paper leaves KG validity unevaluated (p. 22). Ours can be checked mechanically: 100 % of edges
must resolve. An LLM-assisted "edge suggestion" tool that needs human approval could be added later.
It is out of scope.

---

## 9. (g) Provenance checks

### 9.1 When an index is opened (per job)

| Check | Failure → index status |
|-------|------------------------|
| `index_manifest.json` has `status: completed`, the dir name equals `index_id`, and the recomputed identity hash equals `index_id` | `index_corrupt` |
| sha256 of `vectors.npy`, `chunks.jsonl`, `kg.json`, `sources.json` equal the manifest | `index_corrupt` |
| `vectors.shape == (n_chunks, dim)`, all finite, ‖v‖ ≈ 1 (±1e-3), row i ↔ line i (`chunk_id` list hash) | `index_corrupt` |
| The configured embedder (provider, model, **digest**, templates) equals the manifest | `embedder_mismatch` |
| `payload_schema_version`, `kg_schema_version` and `qf_version` are supported | `index_incompatible` |
| Any `flags.synthetic` chunk while `WSI_ALLOW_SYNTHETIC_CORPUS` is unset | `synthetic_refused` |

Any failure means **no retrieval and no LLM call**. The UI shows "Evidence index unavailable". There is
no silent fallback to an older index.

### 9.2 For every hit at retrieval (a failing chunk is dropped with a reason and logged in `dropped`)

| # | Check | Reason code |
|---|-------|-------------|
| 1 | `source_id` is in the index's allowlist snapshot **and** has `status: active` in the current `knowledge/sources.yaml` (so a source can be revoked without a rebuild). Applied both as a Qdrant `MatchAny` filter and as a Python post-filter | `source_not_allowlisted` / `source_revoked` |
| 2 | Payload passes the pydantic `ChunkPayload` model; all mandatory fields in §6.4 are present and non-empty | `missing_metadata` |
| 3 | `sha256(text) == text_sha256` and `chunk_id == recompute(source_id, section_path, text)` | `snippet_hash_mismatch` |
| 4 | Payload `source_sha256`, `publication_year`, `language`, `title`, `publisher`, `licence.id` equal the registry snapshot for that `source_id` | `metadata_inconsistent` |
| 5 | `section_path` is in the source's known section list (stored per source in the manifest); `0 ≤ char_start < char_end ≤ len(doc)` | `section_inconsistent` |
| 6 | The Qdrant payload is byte-identical (canonical JSON hash) to the `chunks.jsonl` row for that `chunk_id` | `payload_drift` |
| 7 | `predicted_label ∈ applicable_labels`, unless the chunk was reached through a KG edge from a question-linked entity | `label_mismatch` |
| 8 | `topic` is allowed for the intent (§6.4) | `topic_not_allowed` |
| 9 | `flags.contains_dosage == false` | `dosage_content` |
| 10 | For KG facts: every `evidence_chunk_id` exists, passes checks 1–9, and still contains the normalised quote | `kg_evidence_invalid` (the fact is dropped) |

At build time the same validators run. The build also rejects instruction-like text in chunks
(`ignore (all|previous) instructions`, role tags, ```` ``` ```` system prompts), sanitised as defence in
depth even though the corpus is allowlisted, and rejects sources whose re-fetched sha256 differs from
the pin. **Post-generation** citation checks (every `[E#]` cited exists in the pack, and sentence ↔
snippet alignment) belong to the LLM/safety area. The EvidencePack gives them the key ↔ chunk map.

---

## 10. (h) Offline index build CLI and versioning

### 10.1 Identity (mirrors `FeatureCacheIdentity`)

```python
@dataclass(frozen=True)
class RagVectorsIdentity:                 # what determines the vectors
    corpus_fingerprint: str               # sha256 over sorted [(source_id, source_sha256, registry-entry canonical JSON)]
    normalizer_version: str               # "norm-1.0.0"
    chunker_id: str; chunker_version: str; chunker_config_fingerprint: str   # target/min/max/overlap
    embedder_provider: str; embedder_model: str; embedder_digest: str; embedder_dim: int
    embedder_query_template: str; embedder_document_template: str
    distance: str = "cosine"; normalization: str = "l2"
    def vectors_id(self) -> str: return "vec_" + sha256(json.dumps(asdict(self), sort_keys=True))[:16]

@dataclass(frozen=True)
class RagIndexIdentity:
    vectors_id: str
    kg_version: str; kg_schema_version: str
    payload_schema_version: str           # "chunk-payload/1.0"
    index_algorithm: str = "rag_index"; index_algorithm_version: str = "1.0.0"
    def index_id(self) -> str: return "idx_" + sha256(json.dumps(asdict(self), sort_keys=True))[:16]
```

The two-level identity means a KG-only change produces a new `index_id` but **reuses the vectors**: the
builder copies `vectors.npy` from any published index with the same `vectors_id` after verifying its
sha256, so nothing is re-embedded. Runtime settings (device, batch size, Ollama version, build
duration) are recorded but kept out of the identity, as in ADR-19.
`INDEX_ID_PATTERN = ^idx_[0-9a-f]{16}$`.

### 10.2 Layout

```
knowledge/                              (git — curated, small, reviewed)
  sources.yaml   kg/nsclc_luad_lusc.kg.yaml   queries/templates.yaml   eval/qrels.dev.yaml  eval/qrels.test.yaml
data/knowledge/raw/<source_id>/<sha256>.<ext>          fetched originals (git-ignored)
data/indexes/rag/
  idx_<16hex>/
    index_manifest.json    identity, status, counts, file sha256s, per-source section lists,
                           excluded-block counts, embedder runtime (Ollama version, device), build stats
    chunks.jsonl           canonical JSON per line (sort_keys), line i ↔ vectors row i
    vectors.npy            float32 [N, D], L2-normalised, loaded with allow_pickle=False
    kg.json                compiled KG with evidence_chunk_ids + alias index
    sources.json           registry snapshot (licences, sha256, retrieved_at)
  .tmp-idx_<16hex>-<rand8>/   in progress (never read)
  .lock-idx_<16hex>           fcntl flock (reuse feature_store._FileLock → move to a shared util)
  active.json              {"index_id": "...", "activated_at": "...", "note": "..."}   (os.replace)
```

### 10.3 Commands (`python -m wsi_ai.knowledge.cli …`)

| Command | Behaviour |
|---------|-----------|
| `sources list \| verify` | Show registry status; re-hash `data/knowledge/raw` against the pins |
| `sources fetch --source-id X` | **Explicit** download (httpx) to `raw/<id>/<sha>.<ext>`; prints licence; refuses if the pinned sha256 differs |
| `sources pin --source-id X` | After human review, writes sha256 + `retrieved_at` into `sources.yaml` (a reviewed git diff) |
| `kg validate` | Schema checks + evidence-quote resolution against the fetched raw files |
| `index build [--embedder ollama:bge-m3] [--device cpu\|gpu]` | normalise → chunk → validate → (reuse or) embed → compile KG → write `.tmp-*` under the lock → **verify (all §9.1 checks + the 20-chunk re-embed consistency check)** → `os.replace` into `idx_*`. If `idx_*` already exists and is valid, no-op. **Published indexes are never overwritten.** |
| `index verify --index-id` · `index list` | Integrity report; list completed indexes with counts and identity |
| `index activate --index-id` | Atomically writes `active.json`. A deliberate promotion, like `register_model.py` |
| `index search --label LUAD --intent next_steps [--question "…"] [--lang vi]` | Prints the EvidencePack (debug and eval) |
| `index prune --keep N` | Removes inactive indexes that no stored insight result references |

A pinned env override, `WSI_RAG_INDEX_ID`, takes precedence over `active.json`, for reproducible experiments.

### 10.4 Library versions (PyPI, checked 2026-09-28)

| Package | Version | Licence | Extra | Needed by |
|---------|---------|---------|-------|-----------|
| qdrant-client | **1.19.1** (pin `>=1.19.1,<1.20`) | Apache-2.0 | `wsi-ai[rag]` | worker |
| (transitive) grpcio 1.84.0, protobuf, portalocker `<4` (latest 4.4.0 is excluded by the client), h2 | — | Apache/BSD | | |
| httpx | 0.28.1 (installed) | BSD | core | worker (Ollama) + CLI fetch |
| networkx | 3.7 (3.6.1 installed via torch) | BSD-3 | `wsi-ai[rag]` | worker |
| PyYAML | 6.0.3 (installed) | MIT | core | all |
| beautifulsoup4 / lxml / pypdf | 4.15.0 / 6.1.3 / 6.19.0 | MIT / BSD / BSD | `wsi-ai[rag-build]` | build CLI only |
| fastembed / onnxruntime | 0.8.1 / 1.30.0 | Apache / MIT | optional, **not in MVP** | fallback embedder |
| Ollama server | 0.32.4 (installed) | MIT | system | `ollama pull bge-m3` (1.2 GB) |
| Not used | graphrag 3.2.0, lightrag-hku 1.5.7, sentence-transformers 6.1.0, rank-bm25 0.2.2, `ollama` py 0.6.2 (httpx suffices) | | | |

---

## 11. Evaluation hooks and tests (inputs for the evaluation phase)

- **Qrels format** (`knowledge/eval/qrels.*.yaml`): `{qid, label, intent, lang: en|vi, parallel_of?, question?,
  relevant: [{source_id, quote, grade: 1|2}]}`. Quotes are resolved to chunk IDs at evaluation time, so
  the qrels survive re-chunking. Aim for 40–60 EN queries plus their VI parallels, split **dev/test by
  qid** (parallel pairs stay together). The test split is evaluated once.
- **Metrics:** Recall@5, nDCG@5, MRR@10, facet coverage, the VI/EN Recall@5 ratio, the provenance-check
  pass rate (must be 100 % on the real index), KG evidence resolution (100 %), and p50/p95 timings
  (hydrate, embed cold/warm, search, total).
- **Tests (SYNTHETIC-TESTED, CI without Ollama):** a 3-source `synthetic_` corpus + `FakeHashEmbedder`
  covering chunk-ID stability, section-boundary and overlap rules, dosage exclusion, KG compile
  failures (missing quote, cycle, bad domain), RRF determinism and ties, budget and facet coverage,
  every §9 reason code, atomic publish (kill mid-build leaves only `.tmp-*`), lock contention, and the
  forbidden-term test for confidence facets. Also a test that the API process imports neither `torch`
  nor `qdrant_client`. Real-Ollama tests are marked `@pytest.mark.ollama` and skipped when it is unavailable.

---

## 12. Risks, open questions, spikes

**Risks**
1. **Corpus licence gaps.** Marker-panel and biomarker edges need open, allowlisted sources. If only
   proprietary guidelines state a fact, the edge cannot be added. Mitigation: NCI PDQ (public domain) +
   CC-BY PMC OA articles. Report gaps; never bypass them.
2. **RAM/VRAM pressure.** bge-m3 (1.2 GB) + Qwen2.5-7B Q4 (~4.7 GB) against 4 GB VRAM and 4–5 GB free RAM.
   Mitigation: one batched embed call, `keep_alive:"0"`, CPU embedding at query time. The GPU
   arbitration protocol belongs to the LLM area.
3. **Ollama model drift.** A re-pull of `bge-m3:latest` changes the digest and makes the index unavailable
   (which is correct, but surprising). Document `ollama pull bge-m3:567m` with the pinned digest.
4. **Cross-lingual weakness** on VI clinical terms (e.g. "hóa mô miễn dịch"). Mitigation: VI aliases + the evaluation gate.
5. **Dense retrieval confuses near-identical marker tokens** (p40/p63). Mitigation: KG alias linking + KG evidence list.
6. **The similarity floor τ is mis-set**, giving either empty packs or off-topic context. Tune on dev and report.
7. **qdrant-client API churn** (removals in 1.16 and 1.19). Mitigation: pin `<1.20`, wrap behind `VectorStore`.
8. **Quote-based KG evidence is brittle** when a source is re-fetched with edits. The build fails loudly,
   which is the intended behaviour, but it creates curation load.

**Open questions (for the user or other areas)**
- Final allowlisted source list and licences (corpus/KB area). Is `display_allowed=false` grounding acceptable?
- Exact `task_id` and label strings from the dataset phase (placeholder `tcga_nsclc_luad_lusc`: `LUAD`/`LUSC`).
- LLM `num_ctx` and the final evidence token budget (LLM area).
- Who reviews KG edges and the VI names and aliases? Is a clinician or pathologist available?
- Is a calibrated confidence (temperature scaling on validation) planned? If not, the `differential` facet stays off.

**Spikes (≤ ½ day each, before implementation)**
S1 pull `bge-m3:567m`, measure warm/cold `/api/embed` latency on CPU and GPU, and batched-vs-single cosine.
S2 check that `options.num_gpu=0` + `keep_alive:"0"` on `/api/embed` keeps Qwen resident, using `/api/ps`.
S3 time qdrant-client 1.19.1 `:memory:` hydration of 2k × 1024 points and `query_points` latency with filters.
S4 parse PDQ NSCLC HP HTML: main-content selector, section tree, table handling, dosage-rule hit count.

---

## Recommendations for the roadmap

**Phase KB — Knowledge base and index (depends on nothing; can start in parallel with vision work)**
1. Create `knowledge/` (git) with `sources.yaml`, `kg/…kg.yaml`, `queries/templates.yaml`, and `eval/` stubs. Add `data/knowledge/` and `data/indexes/` to the documented layout.
2. Implement torch-free `wsi_ai.knowledge`: `sources.py` (registry model, fetch/pin/verify), `normalize/{html,jats,pdf}.py`, `chunking.py` (sectioned-1.0.0, dosage exclusion), `payload.py` (pydantic `ChunkPayload` 1.0), `kg.py` (schema, validation, quote resolution, compile, NetworkX loader), `embedders.py` (`OllamaEmbedder`, `FakeHashEmbedder`), `index_store.py` (identities, locked writer, verified reader, atomic publish, `active.json`), `cli.py`.
3. Add the `wsi-ai[rag]` extra (qdrant-client `>=1.19.1,<1.20`, networkx) and the `[rag-build]` extra (bs4, lxml, pypdf). No torch, no fastembed.
4. Run spikes S1–S4 first and record the results in the phase report.
5. Curate a v1 corpus (NCI PDQ + a few CC-BY OA sources) and KG v1 (~40–70 nodes). Build the index with `ollama:bge-m3` and activate it. Honesty target: REAL-VERIFIED build, SYNTHETIC-TESTED code.
6. Record ADRs: Qdrant `:memory:` loaded from our artifact (R1); Ollama embedder with digest pin (R3); curated evidence-quoted KG (R9); index identity and activation (R12).

**Phase RAG — Retrieval and GraphRAG (depends on KB)**
1. Implement `query_formulation.py` (qf-1.0.0 templates, facets, confidence rule + forbidden-term test, alias linking with VI normalisation), `vector_store.py` (`VectorStore` protocol + `QdrantMemoryStore`), `retriever.py` (KG expansion, weighted RRF k=60, dedup, facet-first budget selection, backed-facts invariant), and `provenance.py` (§9 checks with reason codes).
2. Define `EvidencePack` 1.0 (pydantic) as the only contract handed to the LLM area. Add `index search` to the CLI.
3. Add the `insight` job type to the worker, with retrieval running in the worker. Add the API test that neither torch nor qdrant_client is imported. Add `GET /api/evidence/{index_id}/chunks/{chunk_id}`, which is licence-aware and reads `chunks.jsonl`.
4. Put the full §11 synthetic test suite in CI. Mark real-Ollama tests `@pytest.mark.ollama`.

**Phase LLM — Grounded generation and safety (depends on RAG; owned by the LLM area)**
1. Consume the EvidencePack unchanged, keeping the metadata as in paper p. 14. Cite `[E#]` keys, and pass KG facts only with their evidence keys.
2. Set the evidence token budget from Qwen `num_ctx`. Implement the embed → unload → generate ordering and the GPU arbitration with feature-extraction jobs.
3. Post-generation citation validation uses the key ↔ chunk map. An `insufficient_evidence` status triggers the fixed refusal template.

**Phase UI/Report (depends on LLM)**
1. The Insight panel shows the citations list (title, publisher, year, section, URL, licence attribution). Snippet text is shown only when `display_allowed`. The index_id and kg_version go in a details drawer.
2. The PDF report "AI Screening Support Report" includes the source list with attribution lines and the index_id for traceability.

**Phase EVAL — Retrieval and grounding evaluation (beyond the paper; depends on RAG, test once)**
1. Build the qrels (EN + VI parallel, dev/test by qid) from quotes. Tune τ, RRF weights, k_vec and max_items on **dev only**.
2. A/B the embedders (bge-m3 vs qwen3-embedding:0.6b) and the optional reranker (bge-reranker-v2-m3), using the adoption rules in §4.3 and §5. Freeze the configuration, then evaluate test once.
3. Report Recall@5, nDCG@5, MRR@10, facet coverage, the VI/EN ratio (gate ≥ 0.9), the provenance pass rate (100 %), KG resolution (100 %), and latency p50/p95. Label every number with its honesty level and never mix synthetic-corpus results in.
