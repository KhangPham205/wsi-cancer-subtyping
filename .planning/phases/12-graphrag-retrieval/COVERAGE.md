# API Coverage — Phase 12 external services (Ollama embed API, qdrant-client local mode, networkx, PyPI)

> Full coverage by default. Opt-outs are explicit, reasoned decisions.

| capability | decision | reason |
|---|---|---|
| ollama.api-tags | INTEGRATE | query-embedder digest pin check against `/api/tags` (D-23) |
| ollama.api-embed | INTEGRATE | exactly one batched `embed_queries` call per retrieval (D-23, D-32) |
| ollama.unload-via-gpu-lease | OPT-OUT | no CUDA init in the retrieval path, so no unload/headroom step applies; the CLI holds `GpuLease` for arbitration only (D-35) |
| ollama.api-pull | OPT-OUT | explicitly out of scope — models are never pulled by code; the operator pulls bge-m3:567m by hand and the digest is verified (D-23) |
| ollama.api-chat-generate | OPT-OUT | explicitly out of scope — no LLM translation in retrieval; the embedder allowlist forbids these paths (D-02, RET-02) |
| ollama.api-show-ps-version | OPT-OUT | not needed — `/api/tags` provides model and digest; Phase 5 owns `/api/ps` use in the lease |
| qdrant-client.local-memory | INTEGRATE | `QdrantClient(location=":memory:")`, `upload_points`/`query_points` + `MatchAny`, measured by SPK-02 (D-22) |
| qdrant-client.server-mode | OPT-OUT | explicitly out of scope — corpus < 20k points; `QdrantServerStore` is v2 (D-22) |
| networkx.multidigraph-bfs | INTEGRATE | KG `MultiDiGraph`, BFS expansion, `pathway_roots` (D-24) |
| pypi.qdrant-client-1-19-1 | INTEGRATE | approval-gated install via the new `rag` extra (D-04, 12-04) |
| pypi.networkx-3-x | INTEGRATE | approval-gated install via the new `rag` extra, pinned explicit (D-04, 12-04) |
