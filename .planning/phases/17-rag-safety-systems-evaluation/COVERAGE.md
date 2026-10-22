# API Coverage — Phase 17 external services (Ollama, Hugging Face Hub, GitHub raw, PyPI + PyTorch CPU index)

> Full coverage by default. Opt-outs are explicit, reasoned decisions.
> Phase 13's COVERAGE.md owns the Ollama generation capabilities; Phase 17 consumes them unchanged and adds only
> the Selene judge client, the benchmark timing, the evaluator download and the hash-locked eval env.

| capability | decision | reason |
|---|---|---|
| ollama.api-chat | INTEGRATE | consumes Phase 13's OllamaProvider for R0-R3 and safety runs; adds a non-streaming judge client with fixed options and no format (17-18); P1-P3/P9 timing via on_stage (17-35) |
| ollama.api-tags | INTEGRATE | Qwen, bge-m3 and Selene digest pins via Phase 13 verify_ollama_model, never re-implemented (17-09, 17-18); challenger digest read once for its EmbedderSpec (17-14) |
| ollama.api-version | INTEGRATE | consumed through verify_ollama_model and Phase 13's min_version floor |
| ollama.api-ps | INTEGRATE | empty-check before the CPU NLI pass and after unloads (D-32); size_vram placement for P1-P6 (D-44) |
| ollama.unload-via-gpu-lease | INTEGRATE | every pass enters Phase 5 gpu_session (lease, unload, headroom); the judge pass unloads again on release (D-32, R-26) |
| ollama.api-embed | INTEGRATE | consumed through Phase 11/12 embedders (query embedding, poisoned re-embed, challenger build); no direct client in Phase 17 |
| ollama.options-num_thread-num_gpu | INTEGRATE | num_thread for optional P9 and num_gpu 0 for opt-in P6(b), both behind explicit flags and user approval (17-37, 17-44) |
| ollama.api-pull | OPT-OUT | explicitly out of scope for code; the executor pulls qwen3-embedding:0.6b once by CLI only after user approval at 17-14 |
| ollama.api-generate | OPT-OUT | not needed; all generation uses /api/chat |
| huggingface.resolve-download | INTEGRATE | evaluator_weights install: httpx GET resolve/<revision>/<file>, follow_redirects, host allowlist, sha256 verify-then-rename (17-15, 17-17) |
| huggingface.api-models-tree | INTEGRATE | read-only metadata at pin time: the 40-hex revision and LFS sha256s (17-15, F-12) |
| huggingface.hub-client-library | OPT-OUT | not needed; httpx downloads directly and loading runs offline (HF_HUB_OFFLINE=1, local_files_only) |
| github.raw-content-selene-templates | INTEGRATE | one-time read-only fetch of the two official Selene templates at a pinned commit, vendored unmodified with sha256 (17-15) |
| pypi-and-pytorch-cpu-index | INTEGRATE | hash-locked (--require-hashes) eval-env install after the blocking package-legitimacy checkpoint (17-17, D-28, T-17-SC) |
| pypi.pip-tools | OPT-OUT | not needed; pip's own --dry-run --report builds the lock and pip-tools was flagged too-new |
| httpx.pinned-reuse | INTEGRATE | httpx already in wsi-ai core deps; trust_env=False for the judge and the weight download |
