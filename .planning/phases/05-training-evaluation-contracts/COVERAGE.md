# API Coverage — Phase 5 training & evaluation contracts (local Ollama HTTP API, nvidia-smi)

> Full coverage by default. Opt-outs are explicit, reasoned decisions.
>
> Phase 5 touches one external service: the local Ollama server, and only to free the GPU
> (`wsi_ai.runtime.gpu_lease.unload_ollama_models`, 05-09) and to run the user-approved RUN-01 live
> check (`experiments/benchmarks/gpu_lease_live_check.py`, 05-11/05-16). The product LLM integration
> (provider, generation, status) is owned by Phases 13 and 14. All calls use stdlib urllib with
> proxies disabled and a loopback-only host allow-list.

## Ollama HTTP API (local server, loopback only)

| capability | decision | reason |
|---|---|---|
| ollama.ps (GET /api/ps — loaded models, size_vram) | INTEGRATE | |
| ollama.unload (POST /api/generate with keep_alive 0) | INTEGRATE | |
| ollama.load (POST /api/generate with an empty prompt and keep_alive 10m) | INTEGRATE | |
| ollama.tags (GET /api/tags — installed tags and digests) | INTEGRATE | |
| ollama.version (GET /api/version) | INTEGRATE | |
| ollama.chat (POST /api/chat) | OPT-OUT | not needed: generation belongs to Phase 13 (GEN-01) |
| ollama.generate_completion (POST /api/generate with prompt text) | OPT-OUT | not needed: Phase 5 never generates text |
| ollama.embed (POST /api/embed, incl. an embed-endpoint unload fallback) | OPT-OUT | not needed yet: embedding models are Phase 11/12; failed unloads are recorded in UnloadReport.unload_errors so Phase 12 can add the fallback (RESEARCH P15) |
| ollama.show (POST /api/show) | OPT-OUT | not needed: digests come from /api/tags |
| ollama.pull (POST /api/pull) | OPT-OUT | explicitly out of scope: ADR-28 — the user pulls models; no code path builds a pull request |
| ollama.model_management (create, copy, delete, push, blobs) | OPT-OUT | explicitly out of scope: the model store belongs to the user |

## nvidia-smi (local CLI, no CUDA context)

| capability | decision | reason |
|---|---|---|
| nvidia-smi.query_gpu_memory (memory.free, memory.total per device) | INTEGRATE | |
| nvidia-smi.query_gpu_identity (name, driver_version, memory.total) | INTEGRATE | |
| nvidia-smi.process_queries (compute-apps, persistence, clocks) | OPT-OUT | not needed: the lease, not per-process accounting, arbitrates the GPU |
