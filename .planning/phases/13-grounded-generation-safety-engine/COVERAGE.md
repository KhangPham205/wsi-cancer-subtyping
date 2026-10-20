# API Coverage — Phase 13 external services (Ollama chat/tags/version/ps, PyPI)

> Full coverage by default. Opt-outs are explicit, reasoned decisions.

| capability | decision | reason |
|---|---|---|
| ollama.api-chat | INTEGRATE | `POST {host}/api/chat` with server-side JSON-schema `format` (dynamic cite enum), streaming NDJSON, `keep_alive: 10m`, frozen options; proven 1.0/1.0 structured rates by SPK-01 (D-10) |
| ollama.api-tags | INTEGRATE | digest pin check for `verify_model()` plus the Phase 17 judge helper `verify_ollama_model` for unlisted tags (D-11) |
| ollama.api-version | INTEGRATE | `min_ollama_version` floor check in `verify_model()`; floor reconciled with the measured server in 13-01 (D-11, Pitfall P-1) |
| ollama.api-ps | INTEGRATE | `placement()` (name, size, size_vram, context_length) plus `probe()` snapshot; Phase 14 composes `busy_gpu` on top (D-09, D-11) |
| ollama.unload-via-gpu-lease | INTEGRATE | `unload()` delegates lazily to Phase 5 `unload_ollama_models`; the smoke holds `GpuLease` and unloads foreign models first (D-12, D-61, R-26) |
| ollama.api-pull | OPT-OUT | explicitly out of scope — models are never pulled by code; the operator pulls `qwen2.5:7b-instruct-q4_K_M` by hand (04-03) and the digest is verified (D-10) |
| ollama.api-embed | OPT-OUT | explicitly out of scope for generation — no LLM translation of questions (D-25); embeddings belong to Phases 11/12 |
| ollama.api-generate | OPT-OUT | no direct use — unload goes through the Phase 5 helper, never a hand-rolled generate call (D-12) |
| pypi.none | OPT-OUT | no new packages: server-side `format` enforcement plus pydantic plus stdlib cover everything (RESEARCH Package Legitimacy Audit); any future install needs explicit user approval (T-13-SC in every plan) |
| httpx.pinned-reuse | INTEGRATE | `httpx>=0.27,<1` already declared and installed (0.28.1); `Client(trust_env=False)` so no proxy is used for PII-carrying questions (D-10) |
