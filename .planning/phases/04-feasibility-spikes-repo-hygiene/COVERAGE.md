# API Coverage — Phase 4 feasibility spikes (Ollama HTTP API, GDC API, Hugging Face file download, qdrant-client)

> Full coverage by default. Opt-outs are explicit, reasoned decisions.
>
> Phase 4 calls these services only from operator-run measurement scripts under
> `experiments/spikes/` (never imported by `src/`). The product integrations are owned by later
> phases: Ollama provider → Phase 13 (GEN) and Phase 14; GDC client/downloader → Phase 6 (DATA-01..05);
> encoder weights CLI → Phase 8 (ENC); qdrant index/retrieval → Phase 12. INTEGRATE below means
> "exercised and measured by a Phase 4 spike".

## Ollama HTTP API (local server 0.32.4, 127.0.0.1:11434)

| capability | decision | reason |
|---|---|---|
| ollama.version (GET /api/version) | INTEGRATE | |
| ollama.tags (GET /api/tags, digest source) | INTEGRATE | |
| ollama.ps (GET /api/ps, placement and residency) | INTEGRATE | |
| ollama.chat (POST /api/chat, streaming with inline JSON-schema format) | INTEGRATE | |
| ollama.unload (POST /api/generate with keep_alive 0) | INTEGRATE | |
| ollama.embed (POST /api/embed, truncate and options.num_gpu) | INTEGRATE | |
| ollama.show (POST /api/show) | OPT-OUT | not needed: it exposes no digest (RESEARCH); allowlisted read-only but unused by the spikes |
| ollama.generate_completion (POST /api/generate with a prompt) | OPT-OUT | not needed: generation is measured through /api/chat exactly as Phase 13 will call it |
| ollama.pull (POST /api/pull) | OPT-OUT | explicitly out of scope: ADR-28 — the user pulls models; the app and spikes never pull (ollamalib refuses the path) |
| ollama.model_management (create, copy, delete, push, blobs) | OPT-OUT | explicitly out of scope: model store management belongs to the user (ADR-28, Q-E) |

## GDC API (open-access DX slides)

| capability | decision | reason |
|---|---|---|
| gdc.status (GET /status, data_release) | INTEGRATE | |
| gdc.files_query (files endpoint with the DATASET §1.1 DX filter) | INTEGRATE | |
| gdc.data_range_get (GET /data/<file_id> with Range, 206 resume, Content-MD5) | INTEGRATE | |
| gdc.data_head (HEAD /data/<file_id>, informational 400) | INTEGRATE | |
| gdc.cases_query (cases endpoint, clinical metadata) | OPT-OUT | not needed yet: cohort metadata builder is Phase 6 DATA-01 |
| gdc.manifest_and_bulk_download (POST /data multi-file, manifests) | OPT-OUT | not needed yet: Phase 6 D-35 owns the cohort downloader; Phase 4 measures single-file Range resume |
| gdc.projects_and_annotations | OPT-OUT | not needed yet: annotation and exclusion handling is Phase 6 (X_ANNOT) |
| gdc.controlled_access_token | OPT-OUT | explicitly out of scope: only open-access DX slides are used |
| gdc_client_tool (gdc-client transfer tool) | OPT-OUT | not needed: recorded only as the ADR-31 fallback if the direct API path fails (DATASET §5.2) |

## Hugging Face Hub (pinned encoder weights)

| capability | decision | reason |
|---|---|---|
| hf.resolve_file_download (timm/<name> at a pinned revision, model.safetensors) | INTEGRATE | |
| hf.hub_api (model info, search, listing via huggingface_hub) | OPT-OUT | not needed: revisions and sha256 are pinned in code (R-05); loading is offline with HF_HUB_OFFLINE=1 |
| hf.auth_token | OPT-OUT | not needed: both weight files are public |

## qdrant-client (in-process library, no server)

| capability | decision | reason |
|---|---|---|
| qdrant.local_memory (:memory: create_collection, upload_points, query_points) | INTEGRATE | |
| qdrant.server_rest_grpc (remote Qdrant server) | OPT-OUT | explicitly out of scope: R-13 uses :memory: hydrated from index files; no Qdrant server or docker |
| qdrant.snapshots_and_persistence | OPT-OUT | explicitly out of scope: indexes are immutable files owned by Phase 11/12 (R-13) |
