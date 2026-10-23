# API Coverage — Phase 18 external services (Ollama, PyPI, npm registry, GDC, encoder weight hosts)

> Full coverage by default. Opt-outs are explicit, reasoned decisions.
> Phase 18 adds no new integration. It consumes existing clients of Phases 6, 8, 11-13 from its doctor, setup scripts
> and reproduction; Phase 13's COVERAGE owns the Ollama generation capabilities and Phase 17's the evaluation services.

| capability | decision | reason |
|---|---|---|
| ollama.api-version | INTEGRATE | doctor ollama.server and reproduction R04, read-only, through Phase 13 verify_ollama_model (18-09, 18-16) |
| ollama.api-tags | INTEGRATE | digest triple check LLM_SPECS == release == /api/tags and embedder digest == index manifest (18-09, 18-16, D-22, D-24 R04) |
| ollama.api-ps | INTEGRATE | doctor runtime scope and the reproduction's GPU-idle preflight (gpu_busy_elsewhere) (18-09, 18-16) |
| ollama.api-pull | INTEGRATE | only through `ollama pull` when the user chooses --pull-models at U-1; fails closed on any digest mismatch; the app and the doctor never pull (18-16, 18-31, D-26) |
| ollama.api-chat | OPT-OUT | not needed: Phase 18 has no direct chat client; the demo (18-27) and R12 exercise it through the Phase 14/15 app |
| ollama.api-generate | OPT-OUT | not needed: no generate calls anywhere in v1 |
| ollama.api-embed | OPT-OUT | not needed directly: index build, verify --reembed and retrieval open use Phase 11/12 embedders |
| pypi.install-and-index | INTEGRATE | pip install -c constraints in bootstrap/R01 and the [rag-build] install behind the blocking-human legitimacy checkpoint; `pip index versions` read-only for the approval (18-14, 18-20) |
| npm-registry.ci | INTEGRATE | `npm ci` from the committed lockfile in bootstrap --with-frontend and R01 (18-14, 18-16) |
| gdc.api | INTEGRATE | reproduction R07 runs Phase 6's download.py fetch --dry-run (0 bytes planned) and status; no download (18-16) |
| encoder-weights.download | INTEGRATE | only with --fresh-weights at U-1 through Phase 8's weights CLI; --accept-license only from the user's own message (18-16, 18-31) |
