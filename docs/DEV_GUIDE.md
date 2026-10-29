# Developer Guide

> Verified commands as of 2026-09-23 (Phase 5 sections added 2026-10-12, Phase 10 sections and measured test counts 2026-10-19). Run from the repository root unless noted.

## Prerequisites

| Requirement | Version | Check |
|-------------|---------|-------|
| Python | ≥3.11, <3.15 (verified 3.12.3) | `python3 --version` |
| Node.js | ≥18 | `node --version` |
| libopenslide0 | 3.4.1 | `openslide-show-properties` or backend health |
| NVIDIA driver + GPU | optional (verified RTX 3050 Laptop 4 GB, driver CUDA 13.2) | `nvidia-smi` |

```bash
sudo apt install openslide-tools libopenslide0      # Debian/Ubuntu
brew install openslide                              # macOS
```

## Python environment (one venv for API, worker, and experiments)

```bash
cd src/backend
python -m venv .venv
.venv/bin/pip install -e "../ai[ml,dev]" -e ".[dev]"   # wsi-ai (+PyTorch) and backend
.venv/bin/python -c "import torch; print(torch.__version__, torch.cuda.is_available())"
```

`wsi-ai[ml]` installs PyTorch/torchvision (verified torch 2.14.0+cu130). The
FastAPI process does not import torch; worker processes and experiments do.

### Encoder weights (explicit, one-time)

```bash
src/backend/.venv/bin/python -m wsi_ai.features.weights download \
    --encoder resnet50_trunc_imagenet --dest data/models/encoders
src/backend/.venv/bin/python -m wsi_ai.features.weights status --dest data/models/encoders
```

Downloads torchvision `IMAGENET1K_V1` ResNet-50 (102 MB, BSD-3) and verifies
its SHA-256 prefix. This is an ImageNet engineering baseline, not a pathology
foundation model. The loader never downloads implicitly.

#### Dual-path encoders (Phase 8: ConvNeXtV2-T and Swin-T, 768-d each)

All commands run from the repo root; `PY=src/backend/.venv/bin/python`. The `timm` and
`safetensors` dependencies are in the `[ml]` extra:
`cd src/backend && .venv/bin/pip install -e "../ai[ml,dev]"`.

```bash
# ConvNeXtV2-T (CC-BY-NC-4.0): downloads, verifies the pinned sha256 and size, records the acceptance
$PY -m wsi_ai.features.weights download --encoder convnextv2_tiny_in22k_imagenet \
    --dest data/models/encoders --accept-license cc-by-nc-4.0
# Swin-T (MIT): no acceptance needed
$PY -m wsi_ai.features.weights download --encoder swin_tiny_in22k_imagenet --dest data/models/encoders
# File already in place (e.g. copied or fetched earlier): verify it and record only the acceptance
$PY -m wsi_ai.features.weights accept --encoder convnextv2_tiny_in22k_imagenet \
    --dest data/models/encoders --accept-license cc-by-nc-4.0
# Per-encoder availability, licence state, expected vs installed size
$PY -m wsi_ai.features.weights status --dest data/models/encoders
```

Licences:

| Encoder | Licence | Note |
|---------|---------|------|
| `convnextv2_tiny_in22k_imagenet` | CC-BY-NC-4.0 (Meta) | Non-commercial use only. The restriction propagates to every checkpoint trained on its features (dual-path V1, V3-V5); it is shown in `/api/encoders` and the AnalysisPanel badge. |
| `swin_tiny_in22k_imagenet` | MIT (Microsoft, via timm) | none |
| `resnet50_trunc_imagenet` | BSD-3-Clause (torchvision) | none |

**Q-C:** the user must confirm strictly non-commercial use in their own message before an
agent passes `--accept-license cc-by-nc-4.0`. A relayed or assumed confirmation does not count.
The acceptance is written to `<weights dir>/<encoder_id>/LICENSE_ACCEPTED.json`, bound to the
sha256 of the installed file (a different file is not accepted); it is git-ignored and never
committed. Until it exists, `status` reports `available: false` for ConvNeXtV2.

Offline loading: the loader reads `<weights dir>/<encoder_id>/model.safetensors` only and never
downloads. `HF_HUB_OFFLINE=1` and `HF_HUB_DISABLE_TELEMETRY=1` are set in code
(`wsi_ai.features.timm_backbones`) before `timm` is imported; only the `download` CLI touches the network.

Weights CLI exit codes:

| Code | Meaning |
|------|---------|
| 0 | Installed and verified (acceptance recorded where required) |
| 1 | Download failed (transport or runtime error; nothing was installed) |
| 2 | Usage: licence not accepted, unknown encoder, `accept` without an installed file, bad arguments |
| 3 | Checksum failed (downloaded or installed file does not match the pinned sha256/size) |

Golden rule: `src/ai/tests/data/encoder_golden.json` pins the CPU fp32 embeddings of a fixed
uint8 batch (numbers, versions, weights sha256 and the recipe only). A `timm`/`torch` upgrade
that breaks it requires an `encoder_version` bump, not a silent re-write. Regenerate only
deliberately: `cd src/ai && WSI_TEST_WRITE_GOLDEN=1 ../backend/.venv/bin/python -m pytest tests/test_timm_encoders.py -k golden`.

Precision: both dual-path encoders run fp16 autocast (`auto_precision=None`); the real-patch
parity test (`test_fp16_matches_fp32_on_real_cmu1_patches`, 256 CMU-1 rows) requires min cosine >= 0.999.

### Evaluation environment (Phase 17): the one exception to the one-venv rule

The generation evaluation scores NLI with a pinned mDeBERTa model, which needs `torch` and `transformers`. The backend venv must
not gain them (a test proves `import transformers` fails there), so the NLI scorer runs in a second, isolated, hash-locked CPU
environment, `experiments/.venv-eval/` (git-ignored, Python 3.12, about 1.5 GB). It is the only exception to the one-venv rule above;
every other Phase 17 command, including the benchmark scripts, runs in the shared backend venv. Decision: ADR-66.

```bash
REPO="$(git rev-parse --show-toplevel)"; cd "$REPO"
# Create it only after approving the exact pins in experiments/requirements-eval.in (package-legitimacy gate; the lock holds
# 52 packages with one sha256 each, wsi-ai excluded; torch 2.14.0+cpu, transformers 5.16.1)
/usr/bin/python3.12 -m venv experiments/.venv-eval
experiments/.venv-eval/bin/python -m pip install --require-hashes \
    --extra-index-url https://download.pytorch.org/whl/cpu \
    -r experiments/requirements-eval.lock
experiments/.venv-eval/bin/python -m pip install --no-deps -e src/ai
experiments/.venv-eval/bin/python -m pip check                  # expected: No broken requirements found
```

The weights are installed explicitly, never by the scorer. The CLI is torch-free, so either interpreter can run it:

```bash
EPY="$REPO/experiments/.venv-eval/bin/python"
"$EPY" -m wsi_ai.evaluation.evaluator_weights install --evaluator nli_mdeberta_v3_xnli    # 7 files, every sha256 verified
"$EPY" -m wsi_ai.evaluation.evaluator_weights status                                       # missing | installed | verified | mismatch
```

`install` writes `data/models/evaluators/nli_mdeberta_v3_xnli/` (revision `b5113eb38ab63efdd7f280f8c144ea8b13f978ce`, 552 MB,
git-ignored); `status` prints one JSON object per evaluator and never a path. The Selene judge is an Ollama model, reported as
`external` with its pinned digest; `ollama pull` installs it. Exit codes: 0 ok, 1 download failed, 2 usage, 3 sha256 mismatch.

Run the NLI scorer's tests and the `nli` command with the eval interpreter; in the backend venv those tests skip with a reason:

```bash
"$EPY" -m pytest src/ai/tests/test_eval_nli_mdeberta.py          # 7 passed in the eval env; 7 skipped in the backend venv
"$EPY" experiments/eval_rag.py nli --run <run> --split dev        # CPU only; exit 4 nli_runtime_missing without transformers
```

## Frontend setup

```bash
cd src/frontend && npm install     # postinstall copies OSD nav images
```

## Running

```bash
# Terminal 1 — backend (http://localhost:8000); also starts the AI job dispatcher
cd src/backend && .venv/bin/uvicorn app.main:app --reload
# Terminal 2 — frontend (http://localhost:5173, proxies /api → :8000)
cd src/frontend && npm run dev
```

Workflow in the UI: select slide → Processing: detect tissue → (ROI) → Extract &
Save → AI Analysis: Extract features → select model → Run prediction. Without a
registered trained checkpoint the panel shows "Model unavailable —
training/checkpoint required."

## Configuration (`WSI_` prefix; copy `.env.example` to `src/backend/.env`)

| Variable | Default | Description |
|----------|---------|-------------|
| `WSI_DATA_DIR` | `../../data/raw` | Slide directory |
| `WSI_PROCESSED_DIR` | `../../data/processed` | Manifests, feature caches, inference results |
| `WSI_MODELS_DIR` | `../../data/models/checkpoints` | Trusted MIL checkpoint registry |
| `WSI_ENCODER_WEIGHTS_DIR` | `../../data/models/encoders` | Installed encoder weights |
| `WSI_JOBS_DIR` | `../../data/jobs` | SQLite job store + worker logs |
| `WSI_AI_DEVICE` | `auto` | `auto` / `cpu` / `cuda` (explicit `cuda` never falls back silently) |
| `WSI_AI_PRECISION` | `auto` | `auto` (fp16 autocast on CUDA, fp32 on CPU) / `fp32` / `fp16` / `bf16` |
| `WSI_AI_BATCH_SIZE` | `32` | Encoder batch size |
| `WSI_AI_NUM_WORKERS` | `2` | DataLoader workers per job |
| `WSI_AI_MAX_CONCURRENT_JOBS` | `1` | Concurrent worker processes |
| `WSI_AI_WORKER_ENABLED` | `true` | Start the dispatcher with the app |
| `WSI_ALLOW_SYNTHETIC_MODELS` | `false` | Tests only |
| `WSI_EXPLAIN_CACHE_BYTES` | `67108864` | Phase 10: byte budget of the in-memory explainability render caches (64 MiB); add it to `.env.example` by hand |
| `WSI_API_PROXY_TARGET` | `http://localhost:8000` | Phase 10: Vite `/api` proxy target for `npm run dev` and `vite preview` (read by `vite.config.ts`, not by the backend) |
| `WSI_ALLOW_FAKE_LLM` | `false` | Phase 13 generation tests only: admits `FakeProvider`/`FixtureRetriever` (and implies fixture evidence). A pipeline parameter `allow_fixture_evidence` (no env key, no CLI flag) admits fixture evidence only; production never sets it (R-45). New `WSI_LLM_*`/`WSI_OLLAMA_*` keys for the generation CLI live in `.env.example` — agents cannot edit that file, so adding a key is a user action (record the exact key here when the user adds it) |
| `WSI_ASSISTANT_ENABLED` | `true` | Phase 14: serve insight, follow-up, conversation and evidence routes (`false` → 503 `assistant_disabled`) |
| `WSI_ASSISTANT_DIR` | `<data>/assistant` | Phase 14: `assistant.sqlite3` home (absolute only; R-42) |
| `WSI_AUDIT_DB` | `<assistant>/audit.sqlite3` | Phase 14: append-only generation audit (absolute only; R-42) |
| `WSI_AUDIT_STORE_RAW` | `true` | Phase 13 name: keep raw LLM text in the gated audit row |
| `WSI_KNOWLEDGE_DIR` | `<repo>/knowledge` | Phase 11/13 name: git-tracked registry, glossary, query templates (absolute only; R-42) |
| `WSI_INDEXES_DIR` | `<repo>/data/indexes/rag` | Phase 14: RAG index directory (absolute only; R-42) |
| `WSI_RAG_INDEX_ID` | unset | Phase 12 name: pin overriding `active.json` |
| `WSI_RETRIEVER` | `graphrag` | Phase 14: `graphrag` or `fixture` (`fixture` needs `WSI_ALLOW_FAKE_LLM`) |
| `WSI_ALLOW_SYNTHETIC_CORPUS` | `false` | Phase 11/12 name: test and evaluation only; only the string `1` is true; requires `WSI_ALLOW_FAKE_LLM`; reaches workers only through the child-process environment, never a job spec (R-32/R-46) |
| `WSI_ASSISTANT_QUERY_EMBEDDER` | `ollama` | Phase 14: `ollama` or `fake` (`fake` needs `WSI_ALLOW_FAKE_LLM` and `WSI_ALLOW_SYNTHETIC_CORPUS`) |
| `WSI_LLM_PROVIDER` | `ollama` | Phase 13 name: `ollama` or `fake` (`fake` needs `WSI_ALLOW_FAKE_LLM`) |
| `WSI_LLM_FAKE_SCENARIO` | `normal` | Phase 13 name: `FakeProvider` scenario |
| `WSI_LLM_MODEL` | `qwen2.5:7b-instruct-q4_K_M` | Phase 13 name: must be a key of `LLM_SPECS` (digest pinned in code) |
| `WSI_LLM_NUM_CTX` | `8192` | Phase 13 name |
| `WSI_LLM_NUM_THREAD` | unset | Phase 13 name |
| `WSI_LLM_KEEP_ALIVE` | `10m` | Phase 13 name |
| `WSI_LLM_MAX_REPAIRS_REPORT` | `2` | Phase 13 name (validator: ≤ 2) |
| `WSI_LLM_MAX_REPAIRS_FOLLOWUP` | `1` | Phase 13 name (validator: ≤ 1) |
| `WSI_LLM_NUM_PREDICT_REPORT` | `700` | Phase 13 name |
| `WSI_LLM_NUM_PREDICT_FOLLOWUP` | `400` | Phase 13 name |
| `WSI_LLM_FIRST_CHUNK_TIMEOUT_S` | `180` | Phase 13 name |
| `WSI_LLM_IDLE_TIMEOUT_S` | `60` | Phase 13 name |
| `WSI_LLM_TOTAL_TIMEOUT_S` | `300` | Phase 13 name |
| `WSI_OLLAMA_HOST` | `http://127.0.0.1:11434` | Phase 13 name: loopback only, server-side |
| `WSI_OLLAMA_PROBE_TIMEOUT_S` | `1.0` | Phase 13 name, shared with the Phase 14 status probe |
| `WSI_ASSISTANT_STATUS_TTL_S` | `5` | Phase 14: status snapshot cache TTL (seconds) |
| `WSI_GPU_LEASE_WAIT_S` | `1800` | Phase 14: GPU lease wait for worker jobs (seconds) |
| `WSI_AI_MAX_CONCURRENT_CPU_JOBS` | `1` | Phase 14: concurrent cpu-lane workers |
| `WSI_QA_MAX_TURNS` | `30` | Phase 14: Q&A turns per conversation |
| `WSI_QA_MAX_QUESTION_CHARS` | `500` | Phase 14: Q&A question cap (NFC code points) |
| `WSI_REPORT_MAX_QA_PAIRS` | `30` | Phase 15: Q&A pairs per report (an agent deny rule blocks `.env.example`, so the user adds these four lines by hand) |
| `WSI_REPORT_OVERVIEW_MAX_PX` | `1600` | Phase 15: overview long edge (JPEG q85) |
| `WSI_REPORT_TOP_K` | `8` | Phase 15: top-attended patches per report (256 px tiles) |
| `WSI_REPORT_RENDERER` | `weasyprint` | Phase 15: only `weasyprint` is implemented (anything else fails closed at startup) |
| `WSI_TILE_SIZE`, `WSI_JPEG_QUALITY`, `WSI_MAX_OPEN_SLIDES`, `WSI_CORS_ORIGINS` | see `.env.example` | Phase 1 |

Relative paths resolve against the backend working directory (`src/backend`).

### Paths and environment

`wsi_ai` (workers, experiments, CLIs) resolves every directory through
`wsi_ai.runtime.paths`. Each variable below is optional; when it is unset the
default is rooted at the repository, never at the current working directory.

| Variable | Default (repository-rooted) | Meaning |
|----------|-----------------------------|---------|
| `WSI_REPO_ROOT` | the checkout containing `src/ai/wsi_ai` and `experiments/` | Repository root override (rarely needed) |
| `WSI_DATA_DIR` | `<repo>/data/raw` | Raw slide directory (the backend's name for it) |
| `WSI_PROCESSED_DIR` | `<repo>/data/processed` | Manifests, feature caches, inference results |
| `WSI_MODELS_DIR` | `<repo>/data/models/checkpoints` | Trusted checkpoint registry |
| `WSI_ENCODER_WEIGHTS_DIR` | `<repo>/data/models/encoders` | Installed encoder weights |
| `WSI_JOBS_DIR` | `<repo>/data/jobs` | Job store, worker logs and `gpu.lock` |
| `WSI_EVAL_LOCKS_DIR` | `<repo>/data/eval_locks` | Held-out test locks |
| `WSI_SPLITS_DIR` | `<repo>/data/splits` | `cv_split.json` files and cohort registries |
| `WSI_EXPERIMENTS_RUNS_DIR` | `<repo>/experiments/runs` | Run directories (every run dir must sit directly inside it) |
| `WSI_OLLAMA_HOST` | `http://127.0.0.1:11434` | Ollama server the GPU lease unloads models from (loopback only) |
| `WSI_KNOWLEDGE_DIR` | `<repo>/knowledge` | Phase 11 knowledge registry (git): `sources.yaml`, lock, reviews, glossary, KG |
| `WSI_KNOWLEDGE_DATA_DIR` | `<repo>/data/knowledge` | Phase 11 knowledge data root: `raw/`, `staging/`, `normalized/` (git-ignored) |
| `WSI_INDEXES_DIR` | `<repo>/data/indexes/rag` | Phase 11 RAG index root: `idx_*/`, `.tmp-*`, `.lock-*`, `active.json` (git-ignored) |
| `WSI_RAG_INDEX_ID` | unset (`^idx_[0-9a-f]{16}$`) | Phase 11 pinned index id (beats `active.json`; never a fallback to another index) |

- **Absolute only.** After `~` expansion every `WSI_*` directory value read by
  `wsi_ai` must be absolute. A relative value raises `PathConfigError`; a CLI
  prints the message and exits 2. Nothing is ever resolved against the working
  directory. CLI arguments (not environment values) may be relative and resolve
  against the repository root.
- **Backend launch directory.** The backend keeps its working-directory-relative
  defaults, so start it from `src/backend` or export an absolute `WSI_JOBS_DIR`.
  Otherwise the worker refuses the job with the error code `path_config`
  (it would create a second `gpu.lock`).
- **Probe.** `python -m wsi_ai.runtime.paths --json` prints every resolved path
  (and the lock path), or exits 2 with the configuration error.

```bash
src/backend/.venv/bin/python -m wsi_ai.runtime.paths --json
```

### GPU arbitration

Every GPU consumer (the analysis worker, `prepare_features.py`, `train_mil.py`,
`run_cv.py`, `refit_model.py` and the feature benchmark) holds one machine-wide lease at `data/jobs/gpu.lock`
(ADR-34). The order is: lease, unload Ollama models, check free VRAM before CUDA
initialisation, check again after it. A busy or too-small GPU stops the run with
`gpu_busy`; it never falls back to the CPU silently.

```bash
src/backend/.venv/bin/python -m wsi_ai.runtime.gpu_lease status     # holder JSON, or {"held": false}
src/backend/.venv/bin/python -m wsi_ai.runtime.gpu_lease unload     # unload every loaded Ollama model
src/backend/.venv/bin/python -m wsi_ai.runtime.gpu_lease unload --host http://127.0.0.1:11434
```

The GPU CLIs share these flags: `--gpu-lease auto|on|off` (default
`auto`; `off` with a non-CPU device is a configuration error),
`--lease-wait-s SECONDS` (default 1800), `--ollama-host URL` (loopback only) and
`--min-free-vram-gib GIB` (default 2.0, and 1.0 for `train_mil.py`, `run_cv.py` and `refit_model.py`).

Exit codes 0 to 9: **the one table shared by every CLI of Phases 5 to 9 and 16** (the Phase 5 and Phase 6 CLIs, the
Phase 7 batch, cross-validation, refit and registration CLIs, and the later ablation and held-out CLIs; XR-12). No
number is reused with another meaning. A CLI uses only the rows that apply to it (the cohort CLIs of Phase 6 never
use 4 to 9; `register_model.py` and the Phase 16 `update_model_card.py` are the only users of 7 and 8; the refit CLIs are the only users of 9):

| Code | Meaning |
|------|---------|
| 0 | ok |
| 1 | at least one batch item failed: a `prepare_features.py` slide, or a diverged training unit (`run_cv.py`, `refit_model.py`, `train_mil.py`; stderr JSON `training_diverged`). Rerunning resumes or retries; nothing is silently skipped |
| 2 | usage, configuration, protocol or preflight error (including a relative `WSI_*` value) |
| 3 | integrity problem: split, protocol or registry sha mismatch, leakage, a failed amendment check, refusal to overwrite (for example the run directory already exists) |
| 4 | held-out test access refused, or a test id or identifier leaked into a run directory |
| 5 | `gpu_busy` (stderr JSON `{"error": "gpu_busy", "reason", "message"}`), in GPU-using CLIs only |
| 6 | missing or misaligned features, including an extraction-pin mismatch (stderr JSON with a count, never ids or paths) |
| 7 | model card invalid or registration inputs missing (`register_model.py`); `model_card_invalid` of `update_model_card.py` (Phase 16) |
| 8 | shortcut review required: CV mean ROC-AUC above 0.95 without a review note (`register_model.py`); held-out ROC-AUC of the deployed member above 0.95 without a note, `shortcut_review_note_required` (`update_model_card.py`) |
| 9 | refit only (`refit_model.py`, the Phase 9 refit stage): the protocol v3 chance-level guard refused the checkpoint (stderr JSON `refit_uninformative` with the failed checks); the run is kept as evidence with status `refused_uninformative` and is never registrable |

Codes 5 and 6 never fall back to the CPU: a busy GPU is `gpu_busy`, and features that do not exist or do not match
their pin are `missing_features`, never recomputed silently and never trained on a CPU instead. Code 5 is
distinct from 6 in every CLI (XR-12). Phase 16's earlier 75 and its "5 = missing features" are retired.

Phase 8 scope of row 4: the new Phase 8 writers (`--features-out`, the `--verify-only` report, `failures.json`, the
benchmark JSON and its sidecars) exit **3** on an identifier or privacy finding and write nothing; no Phase 8 addition exits
4, 7, 8 or 75. The existing Phase 7 identifier-leak paths in `prepare_features.py` keep exit 4 unchanged.

**Dev-slide rule (D-04).** Until Phase 16 no script and no app check makes a prediction on a test-institution slide of
the TCGA-NSCLC cohort. A real-data check of the app path uses the first development slide of the pinned extraction
registry; the held-out lock (`access_count` 0) is read, never incremented, before Phase 16.

The live check that verified this against a real Ollama model (RUN-01) is
`experiments/benchmarks/gpu_lease_live_check.py`; see `experiments/README.md`.

### Held-out test lock

The held-out test set of a task is guarded by a lock keyed by the content hash of
the test slide ids (`test_set_sha256`), stored at
`data/eval_locks/<task_id>/<test_set_sha256>.json` (ADR-33). The read-only status
command prints the access count:

```bash
src/backend/.venv/bin/python -m wsi_ai.evaluation.test_lock status --task-id <task_id> --test-set-sha256 <64-hex>
src/backend/.venv/bin/python -m wsi_ai.evaluation.test_lock status --cv-split data/splits/<task_id>/cv_split.json
```

Use `--root DIR` to read a lock directory other than `WSI_EVAL_LOCKS_DIR`.

**One unlock, then a spent test (Phase 16, ADR-57).** The lock file holds `accesses[]` (each with its subject sha256, its
reason when it is not the first, and `evaluations[{run_id, at}]`) and `refusals[]`. It is advisory: it records and gates honest
access, it is not a tamper-proof boundary, so its sha256 is also written into the run manifest, the model card block (as a 12-hex
prefix) and the committed report, and a mismatch shows at the next run. Only `TestLock` writes it: never edit, move or delete the
file and never repoint `WSI_EVAL_LOCKS_DIR` to get a fresh count. The access count is `1` after the single unlock
(`experiments/evaluate_test.py --stage run --confirm-unlock`) and stays `1` through the attention stage and every rerun; it
becomes `2` only through a reasoned new access. Read it without side effects in any of three ways: the `status` command above,
`<run>/test/test_access.json` (`test_access_count`, `acquired_at`, `reason`, the lock sha after the access) and
`<run>/run_manifest.json` (`test_access_count`, `reruns[]`). Every held-out CLI also ends its stdout with
`Held-out test accessed N time(s)`.

**The rule after the unlock (D-02).** The test is spent after access 1. From then on nothing is re-selected, re-tuned,
re-calibrated or re-registered because of what the test showed: the deployed variant stays the pre-registered V4, the
temperature is the checkpoint's and is never fitted on the test, and no threshold is chosen on it.

- A **code fix** that changes no model reruns under the same access: `--stage run --rerun --reason "<why>" --run-dir <run>`
  (or `--stage attention --rerun ...`). Outputs go to `test/rerun_<n>/`, access-1 outputs are never overwritten, the count
  does not move, and the rerun is disclosed with its reason, commit and changed files in `run_manifest.reruns[]`, the report
  and the card ("test accessed N time(s); recomputed R time(s)").
- Any **model change** is evaluated only as `--stage run --new-test-access --reason "<why>"` in a new run directory, and is
  reported as access #2 in every report and card of that run. The reason needs at least 10 non-space characters.
- **Second access after access 1 (gap plans 16-35 and 16-36).** After access 1, a new run directory is prepared with
  `--new-test-access --reason "<why>"` at `--stage preflight`, `--stage seed-refits` and `--stage freeze` (the lock stays read-only)
  and evaluated with the same flags at `--stage run` as access #2; the reason is recorded and must repeat unchanged at every stage.
  A frozen set that is already recorded as an access is refused (exit 4 `subject_already_accessed`); the commands and every
  refusal are in the runbook, and the capability is proven on synthetic worlds only (no second access of the real test exists).

The full procedure, flags and exit codes are in `experiments/README.md`, section "Phase 16 held-out evaluation".

## Knowledge base, corpus and RAG index (Phase 11)

Curator/CI tools only: **fetch and index build never run at app start or at
request time.** Every command prints one JSON object on stdout (logs on
stderr); directory flags may be relative and resolve against the repository
root, never the CWD; `WSI_*` directory values must be absolute. Exit codes
(D-06): 0 ok · 2 usage/validation/refusal · 3 integrity/build/verify failure ·
4 runtime unavailable or busy (`fetch_failed`, `llm_unavailable`,
`embedder_*`, `gpu_busy`, `lock_busy`, `rag_build_extra_missing`) · 5 internal
error. Scripts must match on `error_code: "gpu_busy"`, never on the number
(the knowledge/retrieval family exits 4 where the Phase 5 family exits 5).

```bash
PY=src/backend/.venv/bin/python
$PY -m wsi_ai.knowledge.sources validate [--knowledge-dir DIR] [--allow-fixtures]  # registry, lock, reviews, glossary, guards, KG schema
$PY -m wsi_ai.knowledge.sources list [--status S]
$PY -m wsi_ai.knowledge.sources fetch --source-id X | --all-auto                    # http/efetch/api only, into staging (network)
$PY -m wsi_ai.knowledge.sources pin --source-id X --pinned-by NAME --from-staging <ts> | (--manual --file PATH --acquired-by NAME --retrieved-at YYYY-MM-DD [--acquired-from-url URL]) | --from-repo
$PY -m wsi_ai.knowledge.sources verify [--source-id X] [--raw-dir DIR]...           # read-only offline re-hash against the lock
$PY -m wsi_ai.knowledge.sources check [--source-id X | --all] [--write-staging]     # upstream states, never touches raw/registry (network)
$PY -m wsi_ai.knowledge.sources diff --source-id X [--to staging:<ts> | raw:<version>]
$PY -m wsi_ai.knowledge.cli normalize (--source-id X | --all-active) [--dry-run]    # --dry-run prints counts + heading tree, writes nothing
$PY -m wsi_ai.knowledge.cli kg validate [--kg PATH] [--resolve] [--v1-size] [--allow-proposed]
$PY -m wsi_ai.knowledge.cli kg find-quote --source-id X --text "..."                # count/offsets/section/±80 chars to the terminal only
$PY -m wsi_ai.knowledge.cli index build [--embedder ollama:bge-m3:567m] [--device cpu|gpu] [--batch-size 1] [--gpu-lease on|off] [--raw-dir DIR]... [--normalized-dir DIR] [--indexes-dir DIR] [--knowledge-dir DIR] [--reembed] [--dry-run]
$PY -m wsi_ai.knowledge.cli index verify --index-id <idx_> [--audits] [--reembed]   # exit 3 on any error; --reembed holds the GPU lease
$PY -m wsi_ai.knowledge.cli index activate --index-id <idx_> [--note TEXT] [--by NAME]
$PY -m wsi_ai.knowledge.cli index list | prune [--keep 2] [--protect idx_...]... [--clean-tmp] [--apply]
$PY -m wsi_ai.knowledge.cli index report --index-id <idx_> --format md --out docs/corpus/corpus_report_<version>.md
$PY -m wsi_ai.knowledge.cli index search ...                                        # stub forwarding to wsi_ai.retrieval.cli (Phase 12)
```

(`python -m wsi_ai.knowledge.cli sources …` runs the same implementation as
`python -m wsi_ai.knowledge.sources …`.)

Remaining Phase 11 env keys (all optional; set by the user, never hard-coded,
logged or persisted):

| Variable | Default | Description |
|----------|---------|-------------|
| `WSI_ALLOW_SYNTHETIC_CORPUS` | unset | Only the value `"1"` enables synthetic/fixture corpora, fake embedders and synthetic activation outside a non-production `indexes_dir` |
| `WSI_NCBI_TOOL` / `WSI_NCBI_EMAIL` / `WSI_NCBI_API_KEY` | unset | E-utilities `tool`/`email`/`api_key` for PMC efetch and the NCI glossary API |
| `WSI_KB_EMBED_TIMEOUT_S` / `WSI_KB_HTTP_TIMEOUT_S` | `120` / `30` | Ollama embed and fetch HTTP timeouts |
| any other `WSI_KB_*` | — | Rejected with `ConfigError` (unknown-key fail-closed) |

Manual acquisition (student, browser): save CDC/StatPearls/NHS pages exactly as
the plan's hand-off describes, then the executor runs the `pin --manual`
commands on instruction; a manual pin requires `--acquired-by` and
`--retrieved-at`, and manual/OGL/ND/VN sources need the supervisor's second
approval in `knowledge/reviews/approvals/supervisor_<date>.md` before they can
go `active`. BYT 4825/QĐ-BYT stays `pending_acquisition` until the supervisor
accepts the Art. 15(2) basis (Q-D); the v1 build is EN-only. Licensed text and
anything derived from ND sources (chunks, index) stays local and is never
published. Procedure and per-source commands: 11-CONTEXT.md "User Actions &
Approvals" and `knowledge/README.md`; decisions:
ADR-49..53.

`rag-build` install (approved 2026-10-17; adds `beautifulsoup4`, `lxml>=6.1.3`,
`pypdf` for the HTML/JATS/PDF normalisers):

```bash
cd src/backend && .venv/bin/pip install -e "../ai[ml,dev,rag-build]"
```

User-space Ollama for the real build and live tests (approved per-run; no
sudo, no system-wide changes; loopback only; only `bge-m3:567m` pulled):

```bash
export OLLAMA_HOST=127.0.0.1:11434 OLLAMA_MODELS=$HOME/.local/ollama/models
nohup $HOME/.local/ollama/bin/ollama serve > $HOME/.local/ollama/ollama.log 2>&1 &
curl -s http://127.0.0.1:11434/api/tags | jq '.models[] | {name, digest}'  # digest must equal the ADR-30 pin 7907646426070047…; never re-pin without a new ADR
```

Knowledge live tests carry the same `ollama` marker (deselected by default;
needs the pinned model and a free GPU/CPU slot):

```bash
cd src/ai && ../backend/.venv/bin/python -m pytest -m ollama tests/test_knowledge_live_ollama.py
```

## GraphRAG retrieval (Phase 12)

Workers/CLI only: **retrieval never runs at app start or at request time.**
The FastAPI process never imports `wsi_ai.retrieval` (import-guard tested); Phase 14 holds the GPU
lease centrally, so `GraphRAGRetriever` never acquires it. Exit codes follow the knowledge/retrieval
family table above (0 ok incl. `insufficient_evidence` unless `--fail-on-insufficient`, which exits 6;
2 usage/refusal; 3 index unavailable/incompatible; 4 `llm_unavailable`/`gpu_busy`/`gpu_lease_unavailable`;
5 internal). Scripts must match on `error_code`, never on the number.

```bash
PY=src/backend/.venv/bin/python
$PY -m wsi_ai.retrieval.cli formulate --label LUAD --intent next_steps [--confidence X --calibrated]   # QueryPlan only: no vectors, no Ollama, no gate
$PY -m wsi_ai.retrieval.cli link --question "..."                                                       # linked entities only
$PY -m wsi_ai.retrieval.cli check-templates                                                             # templates vs KG schema + forbidden terms
$PY -m wsi_ai.retrieval.cli open [--index-id idx_...]                                                  # D-20 open + template check; prints index status JSON
$PY -m wsi_ai.retrieval.cli search --label LUAD --intent next_steps [--intent summary] [--question Q --intent follow_up] [--lang en|vi]
    [--task-id tcga_nsclc_luad_lusc] [--confidence X --calibrated | --result PATH | --slide-id S --inference-id inf_... --processed-dir DIR]
    [--index-id idx_...] [--mode hybrid|vector_only|kg_only] [--set key=value]... [--trace] [--out DIR] [--lease-wait-s 600]
    [--gold-dir DIR --gold-split dev [--qid Q]] [--before-gold-freeze] [--fail-on-insufficient]
$PY -m wsi_ai.knowledge.cli index search --label LUAD --intent next_steps                               # exact SC-1 command: same implementation, bare flags forwarded
$PY -m wsi_ai.knowledge.cli index search --label LUAD --question "<VI dev question>" --lang vi          # = --intent follow_up
$PY -m wsi_ai.evaluation.gold ...                                                                        # gold CLI: find-quote | resolve | validate | split | freeze | stats
```

Retrieval env keys (all optional; set by the user, never hard-coded, logged or persisted):

| Variable | Default | Description |
|----------|---------|-------------|
| `WSI_RAG_INDEX_ID` | unset (`^idx_[0-9a-f]{16}$`) | Pinned index id (beats `active.json`; never a fallback to another index) |
| `WSI_RAG_EMBED_TIMEOUT_S` | `60` | Ollama embed timeout for the one batched `/api/embed` call per request |
| `WSI_OLLAMA_HOST` | `http://127.0.0.1:11434` | Ollama server (loopback only, otherwise `ConfigError`) |
| `WSI_ALLOW_SYNTHETIC_CORPUS` | unset | Only the value `"1"` opens a synthetic/fixture index (tests and evaluation only; no CLI flag duplicates it) |
| any other `WSI_RAG_*` | — | Rejected with `ConfigError` (unknown-key fail-closed) |

`WSI_INDEXES_DIR` / `WSI_KNOWLEDGE_DIR` keep their Phase 11 meaning (absolute only); explicit CLI
directory arguments may be relative and resolve against the repo root, never the CWD, and are printed
as one `resolved_paths` JSON line on stderr. New `WSI_RAG_*` keys for the retrieval CLI live in
`.env.example` — agents cannot edit that file, so adding a key is a user action (record the exact key
here when the user adds it).

Freeze gate: non-synthetic `search` exits 2 (`gold_not_frozen`) until
`knowledge/eval/gold_v1/manifest.json` carries `frozen_at`; `--before-gold-freeze` overrides with a
warning recorded as `before_gold_freeze: true` in `run.json`. `open`, `formulate`, `link` and
`check-templates` show no retrieval outputs and skip the gate. `--gold-split test` is always refused
(the test split belongs to Phase 17); `--result`/`--inference-id` read `(value, calibrated)` only from
`model_confidence(result)`. Every gold mention cites the manifest `authorship_label`, never a hand-typed
label. `--out DIR` must resolve inside `experiments/runs_dir()` (git-ignored, so
licensed chunk text never lands in a tracked path).

Opt-in live tests (deselected by default; need the pinned bge-m3 digest, the frozen gold manifest and a
non-synthetic active index, read-only; they skip with a reason otherwise):

```bash
cd src/ai && ../backend/.venv/bin/python -m pytest -m ollama tests/test_retrieval_live_ollama.py   # pinned-digest open, dev provenance, VI link + pack (3 passed at the 12-11 close)
```

The full R mechanics run (human-approved Ollama + free GPU; repeats 3× in fresh processes, decision
dev + mechanics-only configs + SC-1 pair, hashes-only committed record):

```bash
src/backend/.venv/bin/python experiments/benchmarks/retrieval_real_smoke.py --gold-dir knowledge/eval/gold_v1 --split dev --repeat 3 --out experiments/benchmarks/retrieval_real_smoke.json
```

Result at the Phase 12 close: 114/114 packs `ok`, 684/684 offline provenance, backed facts true,
plan+content hashes equal, τ rule silent (τ stays 0.40, no version bump). Record: `D-44`
(`experiments/benchmarks/retrieval_real_smoke.json`, honesty `REAL-VERIFIED (retrieval mechanics on
the real index; no quality claim)`). Decisions: ADR-54..56. No retrieval-quality claim belongs here;
that is Phase 17.

## Assistant service integration (Phase 14)

Assistant work runs **only in worker jobs**; the FastAPI process stays free of
torch, timm, qdrant-client, weasyprint, transformers, sentence-transformers,
safetensors.torch, `wsi_ai.workers.analysis_worker`,
`wsi_ai.workers.assistant_jobs`, `wsi_ai.retrieval` and `wsi_ai.testing`
(`src/backend/tests/test_import_guard.py`, subprocess-tested in two
configurations: fake components with a real worker running the full
insight-poll-followup-conversation-delete cycle, and the real provider against
the dead-port host asserting the status plus preflight 503s). No new CLI ships
in Phase 14, so no exit-code row is added: worker jobs report codes in their
rows, and the per-family tables above (Phase 5 CLIs, knowledge/retrieval CLIs)
are unchanged.

Lanes and scheduling: `gpu`/`cpu` lanes (max 1 each), priorities
followup 20 > report 10 > batch 0; every gpu-lane job holds the central lease,
CUDA kinds unload Ollama first, and `prepare_features.py` yields at slide
boundaries to queued jobs with priority ≥ 10
(`--yield-to-jobs/--no-yield-to-jobs`, `--jobs-db`, `--yield-min-priority`;
the jobs DB is never created by the yielder). Q&A is job plus polling with no
token streaming; router-terminal answers are served by the API with no job.

Status and preflight: `GET /api/assistant/status?lang=en|vi` always answers
200 (`assistant-status/1`: LLM/embedder/index/GPU/queue snapshot,
`can_generate`, D-38 `reasons`, backend-owned message with an `ollama pull`
admin hint only for `model_missing`; no host, port, path or PID). One probe
set (`GET /api/version`, `/api/tags`, `/api/ps`, each bounded by
`WSI_OLLAMA_PROBE_TIMEOUT_S`) per `WSI_ASSISTANT_STATUS_TTL_S` window behind a
single-flight lock. Preflight maps the cached snapshot to the locked table
(disabled/unreachable/unsupported/missing/mismatch/index states to their 503
codes; busy or cold to 202 queued), creates no job on failure, and runs only
when a job must be submitted (router-terminal answers and valid cached
artifacts skip it). The Screening tab mounts `AssistantStatusPanel` through
its `assistantSlot` (5 s polling while mounted and visible).

Live runs (all human-gated; user reply "defer live", 2026-10-22 — run together
later). Prerequisites: the pinned `qwen2.5:7b-instruct-q4_K_M` pull (about
4.7 GB, user approval, digest must match the `LLM_SPECS` pin), `bge-m3:567m`,
a running Ollama, the activated real index, `data/raw/CMU-1.svs` plus one more
slide, the resnet weights, the cohort task YAML under `data/`, CUDA, and an
otherwise idle machine. The machine must stay idle: a yield run that breaks a
bound is recorded FAIL with numbers, never passed.

```bash
cd src/backend && .venv/bin/python -m pytest -m ollama tests/test_assistant_live_ollama.py   # status cold-then-warm, CMU-1 E2E, batch-CLI yield (all skip naming the gap until "run live")
cd src/ai && ../backend/.venv/bin/python -m pytest -m ollama tests/test_gpu_arbitration_live.py   # unload proof (14-01, same gate)
WSI_E2E_REPORT=../../experiments/benchmarks/assistant_e2e_cmu1.json .venv/bin/python -m pytest -m ollama tests/test_assistant_live_ollama.py  # default E2E record path
```

The E2E uses a 16-patch ROI with resnet features plus a synthetic checkpoint
with the real task id and LUAD/LUSC labels (`allow_synthetic_models`,
watermarked, R-47-exempt), so generated content stays SYNTHETIC-TESTED and
only the runtime mechanics are REAL-VERIFIED
(`assistant_e2e_cmu1.json` honesty field). The yield run asserts the D-42
bounds (CLI `memory_reserved()` ≤ 64 MiB after release, process VRAM ≤ 600
MiB, SwapFree drop ≤ 256 MiB) into `assistant_arbitration_live_yield.json`
with `honesty_level`. Live tests read the real index/knowledge/slides but
write only to tmp assistant, audit and jobs directories (R-40); `$WSI_E2E_REPORT`
must stay under `experiments/` (committed records carry pointers and hashes
only — never chunk text, question text, paths or PIDs).

## Testing

```bash
cd src/ai && ../backend/.venv/bin/python -m pytest            # wsi_ai: 5133 passed, 28 skipped (real-data prerequisites absent), 0 failed (the gold-set tests pass on the restored data/knowledge/); run it alone
cd src/backend && .venv/bin/python -m pytest                  # 859 passed, 23 skipped (real .svs, encoder weights and registered V0/V4 absent), 3 live-deselected (`-m ollama`); real-model/real-SVS tests skip without their prerequisites
cd experiments && ../src/backend/.venv/bin/python -m pytest tests   # 839 passed, 40 skipped, 1 failed — `test_vi_review_packet.py::test_packet_lists_every_scoped_vi_string` hit ENOSPC (inotify watch limit 65536 exhausted by open editors; passed on this host 2026-10-23), about 82 min
cd src/frontend && npx vitest run                             # 602 passed (44 files)
cd src/backend && .venv/bin/python -m pytest tests/test_phase2_real_svs.py -rs   # real-SVS tests; skipped with a named reason without data/raw/*.svs
cd src/frontend && npx tsc --noEmit && npx vite build         # clean / success
cd src/frontend && npx playwright test                        # 33 passed 2026-10-23 (uses dist/: build first; ports 8000-8003, 4173-4176 free; needs Node 20+: user-space ~/.local/node20, run in the foreground)
```

Counts measured 2026-10-25 on the reference host after the origin/dev merge; the real data/ tree was lost that day, so every real-data test skips; they are a snapshot, re-measure rather than copy them. Track-B host re-measure 2026-10-24 after the origin/dev merge: backend 514 passed / 6 skipped; wsi_ai 5030 passed / 12 skipped / 1 failed (timm/safetensors); experiments 857 passed / 2 skipped / 3 spike-constraints drift failures; vitest 602; Playwright 33 (Node 20). The plan's
`-k "not ollama"` form additionally deselects unmarked tests whose names
contain "ollama" (49 in `src/ai`, all green individually; 2 in
`src/backend/tests/test_assistant_settings.py`, both green): the canonical
non-live suite is the marker filter (`addopts -m 'not ollama'`), which is what
the counts above use. Run the `src/ai` suite
alone: the 20 s wall-time budgets in `tests/test_dual_path.py` and
`tests/test_gdc_test_doubles.py::test_data_requests_are_recorded_with_range_and_accept_encoding` are load-sensitive and fail under
parallel load; if one fails, re-run it alone before treating it as a regression.

- Generation suites: `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_generation_pipeline.py tests/test_generation_injection.py tests/test_generation_versions.py` (41 passed at the 13-08 close: pipeline, T-INJ-01..14, pins). Live Ollama tests carry the `ollama` marker and deselect by default (`addopts -m 'not ollama'`); run them only with a pinned model present: `../backend/.venv/bin/python -m pytest -m ollama tests/test_generation_live_ollama.py` (13-09, human-gated; re-run 13-10 on prompts-1.1.0, human-gated, 5 passed un-skipped with EN insight served clean). The EN repeat-3 smokes write `experiments/benchmarks/generation_live_smoke_en_13_10.json` (insight) and `generation_live_followup_en_13_10.json` (follow-up) via `python -m wsi_ai.generation.cli smoke --kind {insight,followup} --lang en ... --repeat 3` with a scratch `--audit-db` under `/tmp/opencode` (never the real `data/assistant`). No test contacts a real Ollama unless run with `-m ollama`.
- Generation tests point `assistant_dir` at tmp copies; a session guard fails if the real `data/assistant/*.sqlite3` change during the run (R-40).

- Real-SVS tests run when `data/raw/*.svs` exists; Phase 3 real tests also need
  the encoder weights and a saved Phase 2 manifest (created by
  `test_phase2_real_svs.py`).
- Tests that need encoder weights or CUDA skip with an explicit reason otherwise.
- All synthetic fixtures (tiny CNN, random-init checkpoints, synthetic feature
  caches) verify software behavior only — never classification performance.

## Phase 10: explainability, the Screening tab and the browser harness

Routes, modules and data flow are in `docs/ARCHITECTURE.md` ("Phase 10: explainability and the Screening tab"); decisions are
ADR-43 (heatmap rendering), ADR-44 (safety texts and i18n) and ADR-45 (attention sanity checks and wording). Everything on
this page is development tooling: the synthetic fixtures verify software behaviour only, never classification performance.

### Settings

- `WSI_EXPLAIN_CACHE_BYTES` (default `67108864`, 64 MiB): byte budget of the in-memory heatmap, cells, overview and thumbnail
  caches of the API process. A single value larger than the budget is rendered but not stored. It is a backend setting read by
  `Settings.explain_cache_bytes`. **It is not in `.env.example` yet: add the line `WSI_EXPLAIN_CACHE_BYTES=67108864` by hand**
  (agents cannot edit that file); the default works without it.
- `WSI_API_PROXY_TARGET` (default `http://localhost:8000`): the target of the Vite `/api` proxy for `npm run dev` and
  `vite preview`. It is read by `src/frontend/vite.config.ts` through `loadEnv`, not by the backend, and exists so the browser
  harness can point a second preview at a second backend. Add `WSI_API_PROXY_TARGET=http://localhost:8000` to `.env.example`
  by hand if you want it documented there.

### Seeding synthetic data: `seed_e2e_fixture.py`

```bash
src/backend/.venv/bin/python src/backend/scripts/seed_e2e_fixture.py --root /tmp/wsi-seed          # DIR/raw, processed, models, fixture.json
src/backend/.venv/bin/python src/backend/scripts/seed_e2e_fixture.py \
    --data-dir D --processed-dir P --models-dir M --out FIXTURE_JSON                                # the four-flag form (exclusive with --root)
```

It writes seven synthetic pyramidal TIFFs and their inferences with seed 1337 (so ids and peak patches are identical on every
run) and a fixture JSON of ids only: `sample` (256 patches, a peak patch and a low patch), `dense` (31,329 overlapping patches,
its own model id), `stale` (the slide file is newer than the result), `noinfer` (manifest, no inference), `noattn` (no
`attention.h5`), `nocard` (no model card) and `badcard` (an invalid card). Together they cover every row of the Screening state
matrix. Re-seeding is idempotent and touches only its own slides. A relative path resolves against the repository root, never
the working directory. Every model is a synthetic checkpoint, visible only to an API started with
`WSI_ALLOW_SYNTHETIC_MODELS=1` (it is hidden with 404 `model_unavailable` otherwise). Phase 15 extends this one file; it does
not fork a second seeder. Phase 15 adds `--only NAME` (seed one slide, used by the llm-offline/index-missing backends)
and a `processed_dir` field in the fixture JSON (used by `tests/browser/helpers/pdf.ts` to locate a download's `report.json`).

### Browser (Playwright) harness: four backends, four projects

`cd src/frontend && npm run build` first (the previews serve `dist/`), then `npx playwright test`. `globalSetup`
(`tests/browser/global.setup.ts`) starts two isolated FastAPI backends and two `vite preview` servers, every `WSI_*`
directory of each under its own temporary root, so a developer `.env` or the real `data/` tree can never leak in or be written:

| Project | Backend | Preview (base URL) | Data | Specs |
|---------|---------|--------------------|------|-------|
| `clean` | A, port 8000 | 4173 | one plain synthetic slide, no patch data, no model (the honest empty states) | `viewer.spec.ts`, `screening-clean.spec.ts` |
| `seeded` | B, port 8001 (`WSI_ALLOW_SYNTHETIC_MODELS=1`, fake LLM + fixture retriever, `e2e_mixed`) | 4174 (`WSI_API_PROXY_TARGET=http://localhost:8001`) | the seven `seed_e2e_fixture.py` slides | Phase 10 `screening.spec.ts` and `heatmap-perf.spec.ts` plus `assistant.spec.ts` (5), `report.spec.ts` (2) and `a11y.spec.ts` (4) |
| `llm-offline` | C, port 8002 (ollama provider, dead-port host, fixture retriever) | 4175 | `--only sample` | `assistant-states.spec.ts` `@llm-offline` |
| `index-missing` | D, port 8003 (graphrag retriever, empty indexes dir, fake LLM) | 4176 | `--only sample` | `assistant-states.spec.ts` `@index-missing` |

Every backend isolates every `WSI_*` data setting (including `WSI_ASSISTANT_DIR`, `WSI_AUDIT_DB`,
`WSI_INDEXES_DIR` and a temp copy of `WSI_KNOWLEDGE_DIR`) under its own temp root; C and D seed
`--only sample` with synthetic models plus fake LLM allowed, so reason 4 never masks the LLM/index
reason under test. The E2E never seeds a TRAINED-ON-REAL model; pipeline-stale UI state is
fault-injected with `page.route` while the backend path is covered by pytest.

Ports 8000-8003 and 4173-4176 must be free (`--strictPort`). `workers` stays 1. Seeded specs read the fixture JSON path from
`WSI_E2E_FIXTURE_JSON`, with `test-results/e2e-fixture-path.txt` as a fallback. `--project` takes a list, so a per-project run needs the equals form:
`npx playwright test --project=seeded screening.spec.ts` (and `--project=clean` for the other two). Seeded specs open a slide
through `openSeeded(page, name, {modelId})` and assert one specific message per state row, using `page.route` fault injection for
the network-dependent rows.

### Phase 15: the AI Screening Support Report

Routes, modules and data flow are in `docs/ARCHITECTURE.md` ("Phase 15 report"); decisions are ADR-59
(renderer, fonts, fetcher, identity), ADR-60 (text-node rendering, shared texts) and ADR-61 (VI review
gate). The operator runbook (`docs/PDF-REPORT.md`) covers rendering, verification, the benchmark, the
E2E and the VI packet. Notes for developers:

- **Install.** `cd src/backend && .venv/bin/pip install -e "../ai[report]"` (`weasyprint>=70,<71`,
  BSD-3 plus `jinja2>=3.1`; needs user approval like every install). No `sudo`/`apt`: Pango 1.52.1
  and `fonts-noto-core` come from the OS image. `src/backend/pyproject.toml` depends on
  `wsi-ai[ml,report]`.
- **Fonts.** Five Noto TTFs are vendored under `src/ai/wsi_ai/reporting/fonts/` with `OFL.txt` plus
  `fonts.sha256`; `verify_fonts()` fails closed (`FontIntegrityError`, no system fallback), so
  `pdffonts` shows embedded Noto subsets only.
- **Tests need poppler** (`pdftotext`, `pdffonts`, `pdfinfo`; poppler-utils 24.02 on the reference
  host). Render tests skip with a reason when a binary is missing, never fail.
- **Settings.** `WSI_REPORT_MAX_QA_PAIRS` (30), `WSI_REPORT_OVERVIEW_MAX_PX` (1600), `WSI_REPORT_TOP_K`
  (8), `WSI_REPORT_RENDERER` (`weasyprint`, the only implementation) — an agent deny rule blocks
  `src/backend/.env.example`, so the user adds these four lines by hand.
- **Never compare pipeline versions in Phase 15 product code.** The R-47 gate is Phase 14's
  `require_current_pipeline`, called from `ReportService` and the `report_pdf` runner and proven by
  the 0-hit `INFERENCE_PIPELINE_VERSION` grep over `report_service.py` plus `wsi_ai/reporting/`.
- **VI review procedure (UI-05, Q-F).** Name a native Vietnamese medical reviewer with a turnaround
  date; send `packet.md` plus `packet.csv` from `experiments/i18n/build_vi_review_packet.py build`
  (catalogue via `npx vite-node scripts/export-i18n.ts --out ...`); apply the returned CSV with
  `build_vi_review_packet.py apply` (writes `knowledge/reviews/language/vi_wording_v1.yaml`,
  flips the scoped YAMLs, bumps versions under the Phase 13 pin rule). Without the record UI-05 is
  BLOCKED and Phase 15 stays open.

### i18n rules

- **Typed catalogue.** `src/frontend/src/i18n/en.ts` is the source; its keys are the `MessageKey` type, and `vi.ts` must provide
  every key. No UI string is an inline literal: a component calls `t(key, vars)`. There is no i18n library (ADR-44).
- **Byte-identical English on migration.** Moving an existing string into the catalogue must not change one EN character, so the
  existing tests stay unmodified. The Phase 8 and Phase 9 strings (encoder rows, the deployed-model and `Pipeline {version}`
  lines, the licence badge, the card qualifiers) were migrated under this rule, and any later string for those panels follows it:
  an EN key plus a VI draft, never a new inline string.
- **Vietnamese is UNVERIFIED until reviewed.** The VI texts are executor drafts; `i18n/review.ts` hard-codes `VI_REVIEW` as
  `UNVERIFIED`, which drives the review notice strip and the inline `UnverifiedMark`. Phase 15 (UI-05) replaces it with a
  hash-bound record signed off by a medical translator; until then no VI text may be described as reviewed. The server side has
  the same flag: `unverified_keys('vi')` lists all 12 safety texts.
- **Wording.** The forbidden-term lists of the backend (`FORBIDDEN_EN_PATTERN`, `FORBIDDEN_VI_TERMS` in
  `wsi_ai.generation.safety_texts`) are applied by a vitest helper to the whole catalogue; an interpolation variable is never
  named after a forbidden term (`{step}`, never `{stage}`), and VI says "bước", never "giai đoạn".
- **Numbers.** Every probability goes through `formatPercent(value, lang)` (EN `34.5%`, VI `34,5%`); `formatNumber` formats the
  rest (`46,000` against `46.000`). Production code has no `style: "percent"` outside `i18n/format.ts` and no copy of the
  confidence fixture under `src/frontend`.
- **Confidence-display contract (XR-11, R-44, D-43).**
  `src/ai/tests/fixtures/confidence_format_cases.json` (schema `confidence-format-cases/1.0`, owned by 07-03 together with
  `format_confidence_percent`) is the single shared confidence-format fixture contract; Phases 13, 15 and 17 (C5) consume it for
  EN/VI parity of confidence strings across the insight, the Screening tab and the PDF. The frontend twin is `formatPercent` in
  `src/frontend/src/i18n/format.ts`, pinned to that file by `i18n.test.tsx` through a relative import with no copy under
  `src/frontend`, and a change to the display rule changes the fixture first.
- **Language state.** The choice is persisted under `wsi.lang` (allowlisted to `en` and `vi`, also at runtime) and `<html lang>`
  follows it. Safety texts are fetched from `/api/assistant/safety-texts?lang=` and shown verbatim; the acknowledgement and
  citation of the About-data section are fetched from `/api/about/data` and are never typed into the frontend or a doc.

### The heatmap-caption rule

Every surface that draws or shows an attention heatmap carries the caption "association, not localisation", taken from the
backend safety texts (`heatmap_caption`, `heatmap_note`, `gallery_note`, `contribution_note`), never typed in a component:

- the viewer HUD (pinned while the heatmap is drawn, also when another tab is shown), `HeatmapControls`, the heatmap image of
  `OverviewThumbs`, `TopPatchGallery` and the contribution tabs each render their caption, and the component tests assert it;
- the viewer receives a heatmap only when the caption text is non-empty, so a failed texts request removes the heatmap rather
  than showing it unlabelled;
- a new heatmap surface (the Phase 14 insight, the Phase 15 PDF figure) must carry the same caption and add the same test. A
  heatmap is never described as a tumour region, and no confidence band is shown without thresholds in the model card (ADR-45).

### Attention sanity checks (dev-only CLI)

```bash
src/backend/.venv/bin/python experiments/attention_checks.py --model-id <registry id> \
    --inference-id inf_<16 hex> [--inference-id ...] [--checks randomization,deletion,stability] \
    [--fold-checkpoint DIR ...] [--label-csv PATH] [--device cpu|cuda] [--gpu-lease on|off] [--allow-synthetic]
```

- **Development split only.** `--split` accepts only `dev` (the label CSV puts the patient in `train` or `val`). `--split test` is
  refused with exit 4 before any file is opened, and a slide whose patient is test, blank or missing in the label CSV exits 4
  before any bag is loaded. There is no unlock option and no grant machinery. Held-out attention is produced only through the
  `wsi_ai.evaluation.attention_checks` library under Phase 16's own frozen evaluation subject (R-49), never by this CLI.
- **Exit codes** (the shared table above): 0 ok, 2 usage or configuration, 3 integrity (an inference, model or feature
  disagreement, an existing run directory, an identifier in the output), 4 test access refused, 5 `gpu_busy`, 6 missing,
  incompatible or misaligned features.
- **Run directory.** `experiments/runs/<YYYYMMDD-HHMM>_attention_checks_<sha8>/` holds `run_manifest.json` and, written last and
  atomically after a privacy scan, `attention_checks.json` (`attention-checks/1`). A run directory is never overwritten, so an
  interrupted run leaves no result claim. Rows carry only `patient_key` and `inference_id`; the seed is 1337 and CPU results are
  deterministic. Randomisation checks the model, deletion compares top-attention against random deletion in the predicted
  class's raw probability, and stability compares fold checkpoints. Every number is an association; attention is not an
  explanation, and the output says so.
- **`--label-csv` is required unless every model of the run is synthetic.** The registered model and every `--fold-checkpoint`
  count: a run with any trained model and no label CSV exits 2 before a bag is loaded, so the split proof always runs before a
  trained model touches a slide. A run that **mixes synthetic and trained models exits 2** as well (neither
  `SYNTHETIC-TESTED` nor `TRAINED-ON-REAL` would be true for it), so every accepted run carries exactly one provenance label.
- A synthetic run is labelled `SYNTHETIC-TESTED`. `build_synthetic_world` in `experiments/tests/test_attention_checks_cli.py` is the
  reusable synthetic setup.

### Real-data checks and the tile-latency gate

- `src/backend/tests/test_phase10_real_heatmap.py` runs only in the main checkout (the real `data/` is git-ignored and absent from
  a worktree). It reads the registered model and a completed inference of a development-split slide read-only and skips with a
  named reason when a prerequisite is missing. It verifies alignment and plumbing, not model quality (the slide may be in the
  refit training set). No script or app check predicts on a test-institution slide before Phase 16 (the dev-slide rule above).
- `experiments/benchmarks/heatmap_overhead.py --manifest data/processed/<slide_id>/<extraction_id>` measures whether heatmap
  traffic slows Deep Zoom tile serving. Method (D-54 (a) as amended by the user on 2026-10-20, `10-CONTEXT.md`): the app runs
  under uvicorn in its own process, the tile sampler (`http.client`) is a second process and the heatmap traffic a third, paced to at
  most `--pace-hz` (15) requests per second with cold overviews every cycle (10-REVIEW WR-01); each role runs at least `--trials`
  (20) interleaved paired idle/traffic trials, and the gate passes only if the **upper 95 % bootstrap bound** of the pooled
  traffic-over-idle p95 ratio is at most 1.10 (the limit itself is unchanged). The idle p95 is compared with the Phase 3 value of
  11.4 ms (comparable within 20 %, otherwise the run is repeated up to `--max-runs` and the report may only say that the ratio was
  met and the absolute comparison is not comparable). Run it alone on a quiet machine (it takes about one minute); the JSON records
  the method, the load average of every trial and the interval. The output keeps role labels and aggregates only and is refused if
  the privacy scan finds an identifier. The old in-process TestClient instrument (back-to-back traffic, one run, point estimate) is
  gone: a `/health` loop through one TestClient inflated the tile p95 as much as the heatmap did, so it measured the harness.
- Overview and patch reads go through the explainability reader handle (`SlideManager.lease_reader`), not the tile lock (gap
  closure 10-33; ADR-43 amendment). The recorded outcome is in `experiments/benchmarks/heatmap_overhead.json` (the first run
  of the amended instrument, 20 trials per role): **cmu1 met**, ratio 1.020, 95 % interval [1.000, 1.034] (idle p95 11.65 ms,
  traffic p95 11.88 ms, comparable to the 11.4 ms baseline); **dense not met**, ratio 1.050, interval [0.991, 1.111] (idle p95
  2.54 ms, traffic p95 2.66 ms), so the tile half of criterion 2 is **NOT MET** and XAI-03 stays Pending. The frame half
  (`heatmap_frame_time.json`, p95 under 16 ms) is **MET** at DPR 1 and DPR 2. A 20-trial dense verdict is noisy (with no
  traffic at all it failed the interval rule in 2 of 4 runs); the debug session record
  (`.planning/debug/resolved/tile-p95-heatmap-traffic.md`) holds the controls. Nothing here is a performance claim about the model.
- `src/backend/tests/test_analysis_api.py::test_api_process_does_not_import_torch` is the torch-free guard for every route; a new
  route extends it instead of adding a second guard.

## Data policy

`data/` is local-only: slides, derived artifacts, weights, indexes, databases,
reviews, staging and spike outputs are never committed. The only tracked file
is `data/raw/README.txt`. `src/backend/tests/test_repo_hygiene.py` proves it
(`git check-ignore --no-index` plus `git ls-files data/`); API responses carry
IDs, never filesystem paths (ADR-26).

## Experiments

See `experiments/README.md` (prepare features → train → register) and, for the TCGA-NSCLC V0 baseline, its
"TCGA-NSCLC V0 runbook (Phase 7)": prepare, freeze the protocol and the split, pilot G, cross-validation,
analysis, refit and registration, every command run from the repository root.

**Held-out evaluation (Phase 16).** The single unlock of the site-disjoint test set is the "Phase 16 held-out evaluation"
section of `experiments/README.md`: `evaluate_test.py --stage preflight → seed-refits → freeze → run → attention`, then
`heldout_report.py` and `update_model_card.py`, with the exit table (2 to 8; 5 is `gpu_busy`, 6 is missing or misaligned
features) and the user approvals. The rules to keep in mind while developing:

- **The test is spent after access 1.** After the unlock there is no re-selection, re-tuning, re-calibration or re-registration
  from the test. A code fix is a `--rerun --reason` (same access, versioned in `test/rerun_<n>/`); any model change is a new,
  reasoned, counted access (`--new-test-access --reason`, access #2) in a new run directory. See "Held-out test lock" above for
  how to read the lock read-only.
- **Tests never touch the real tree.** Every Phase 16 test builds a synthetic world in a temporary directory, points the
  `WSI_*` overrides at it and uses `--allow-synthetic-fixture`, which refuses the real `data/` and `experiments/runs/`.
  `experiments/tests/test_heldout_real_dev_rehearsal.py` is the only real-data test and is skipped unless
  `HELDOUT_REAL_DEV_REHEARSAL=1` is set (development slides only, no metric printed).
- **Wording.** Every held-out string (report, card block, UI) is checked by `wsi_ai.evaluation.wording`: the label is rendered from
  the access count, and "outperform", "no difference", "equivalent", "proves", "state-of-the-art", "clinically proven",
  "diagnostic accuracy", "evaluated once", "severity" (except in "not severity") and an unqualified "validated" are rejected.

Real data for milestone v1.0 is the TCGA-NSCLC cohort (LUAD vs LUSC). Acquiring it (freeze, header probe, draw,
resumable download, QC, replacements), its operating rules (restart the backend after downloads and after prune,
`WSI_DATA_DIR` unset or absolute) and the acknowledgement text are in
[`docs/dataset-tcga-nsclc.md`](dataset-tcga-nsclc.md).

## Feasibility spikes

Phase 4 measurement scripts live in `experiments/spikes/` (see its `README.md`).
They are not product code; results are `spike-result/1.0` JSON in
`experiments/benchmarks/`, guarded by `experiments/tests/test_benchmark_json_hygiene.py`.

```bash
# Install sequence (after review; the user approves installs): dry-run with constraints first
cd src/backend && .venv/bin/pip install --dry-run \
  -r ../../experiments/spikes/requirements-spikes.txt -c ../../experiments/spikes/constraints-spikes.txt
# review: torch 2.14.0+cu130, torchvision 0.29.0+cu130, numpy 2.5.3, pydantic 2.13.5 must not change; then rerun without --dry-run
# Run (from any CWD, always the shared venv)
src/backend/.venv/bin/python experiments/spikes/<script>.py --out experiments/benchmarks/<name>.json
```

- Measurement hygiene (D-20): serialized sessions, no test suite / build / pip /
  download during a window; GPU spikes refuse below 3.5 GiB MemAvailable.
- Outputs: committed JSON only inside `experiments/benchmarks/`; local artifacts
  (selections, downloads, PDFs) only under `data/spikes/` or a `WSI_*` directory.

## Local LLM runtime (Ollama)

The local LLM and the query embedder run in Ollama, an external system service
(ADR-28). Tested server version: **0.32.4** (`curl -s http://127.0.0.1:11434/api/version`).
The model store stays at Ollama's default location, outside `data/`;
`OLLAMA_MODELS` is not touched.

**The app and the spikes never pull.** `experiments/spikes/ollamalib.py` has no
pull method and refuses `/api/pull`; downloading a model is always a user
action:

```bash
ollama pull qwen2.5:7b-instruct-q4_K_M   # about 4.68 GB, digest 845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e
ollama pull bge-m3:567m                  # about 1.2 GB,  digest 7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab
curl -s http://127.0.0.1:11434/api/tags | jq '.models[] | {name, digest}'   # compare with the digests above
```

A missing model or a digest that differs from the pin is reported as BLOCKED by
the spikes, never measured silently. Unload a model (frees its RAM and VRAM):

```bash
curl -s http://127.0.0.1:11434/api/generate -d '{"model": "<tag>", "keep_alive": 0}'
curl -s http://127.0.0.1:11434/api/ps   # {"models":[]} once nothing is loaded
```

Spike commands (from the repository root, always the shared venv; the measured
results and the ADR-29/ADR-30 drafts are in `experiments/benchmarks/` and
`docs/DECISIONS.md`):

```bash
src/backend/.venv/bin/python experiments/spikes/spike_llm_runtime.py \
  --model qwen2.5:7b-instruct-q4_K_M \
  --expect-digest 845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e \
  --overflow-test --out experiments/benchmarks/llm_runtime.json
src/backend/.venv/bin/python experiments/spikes/spike_embedder_runtime.py \
  --model bge-m3:567m --expect-digest-prefix 790764642607 \
  --llm-model qwen2.5:7b-instruct-q4_K_M --out experiments/benchmarks/embedder_runtime.json
src/backend/.venv/bin/python experiments/spikes/spike_qdrant_memory.py \
  --points 2000 --dim 1024 --queries 200 --seed 0 --out experiments/benchmarks/qdrant_memory.json
```

Measurement window rules (D-20):

- Run the three scripts one after another, never concurrently, and run no test
  suite, build, `pip` command or download while the LLM or embedder script
  measures (the qdrant script is CPU-only; run it with nothing else executing).
- Close GPU- and RAM-heavy applications first. The GPU scripts refuse to run
  (exit 3, nothing written) when non-Ollama GPU use exceeds 1024 MiB or
  MemAvailable is below 3.5 GiB, and warn below 4.5 GiB; free resources and
  re-run, never lower the thresholds. The LLM script unloads models that are
  already loaded and names them in the JSON notes.
- After the window, unload everything and confirm `/api/ps` is empty, then run
  the offline suite and `test_benchmark_json_hygiene.py`.
- Re-run SPK-01 and SPK-02 when the server version, a tag or a digest changes.
  Spike numbers are runtime measurements on synthetic fixtures, not product or
  evaluation claims.

## Benchmarks

### Phase 8 multi-encoder benchmark (CMU-1 and TCGA 40x)

Run from the repository root, in the main checkout only (the real data under `data/` is git-ignored and absent from a
worktree), with the shared venv:

```bash
REPO="$(git rev-parse --show-toplevel)"; PY="$REPO/src/backend/.venv/bin/python"; cd "$REPO"

# CMU-1: every encoder reads the slide once per pass (the production extract_features_multi path)
"$PY" experiments/benchmarks/benchmark_feature_extraction.py \
  --slide data/raw/CMU-1.svs --manifest data/processed/<slide_id>/<extraction_id> \
  --weights-dir data/models/encoders --multi --device cuda --gpu-lease on \
  --encoder-id resnet50_trunc_imagenet --encoder-id convnextv2_tiny_in22k_imagenet \
  --encoder-id swin_tiny_in22k_imagenet \
  --output experiments/benchmarks/phase8_multi_encoder_cmu1.json

# TCGA 40x: picks one development 40x JPEG slide and the required development 40x J2K slide (strict, never relaxed to
# JPEG), measures 2 and 4 workers on both, runs the 30-minute thermal loop on the JPEG slide and fills cohort_projection
"$PY" experiments/benchmarks/benchmark_feature_extraction.py \
  --auto-select 40x --task-config experiments/configs/tcga_nsclc_luad_lusc.yaml \
  --extractions-in data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json \
  --split-file data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json \
  --qc-csv data/raw/tcga_nsclc/qc/slides_qc.csv --multi --num-workers-list 2,4 \
  --encoder-id resnet50_trunc_imagenet --encoder-id convnextv2_tiny_in22k_imagenet \
  --encoder-id swin_tiny_in22k_imagenet --device cuda --gpu-lease on --thermal-minutes 30 \
  --output experiments/benchmarks/phase8_multi_encoder_tcga40x.json
```

`data/processed/<slide_id>/<extraction_id>` is the Phase 2 manifest directory of the CMU-1 slide. Optional CMU-1 flags: `--expect-feature-id ENC=<feature id>` (repeatable; asserts that an
encoder's identity is unchanged, a difference exits 3) and `--compare-cache DIR` (a processed directory holding an existing
ResNet-50 cache to compare cosines with). `--auto-select` implies `--multi`, needs `--task-config`, `--extractions-in`,
`--split-file` and `--qc-csv`, and needs `--num-workers-list` to contain both 2 and 4 (the D-43 worker rule reads both).
Test-institution slides are never benchmarked. The committed JSON holds role labels and aggregates only
(`cmu1`, `tcga_40x_bench_a`, `tcga_j2k_bench_b`); the internal ids go to git-ignored sidecars under
`experiments/runs/phase8_benchmarks/`, and a privacy finding writes nothing. The measured results and their reading are in
`docs/phase8-report.md`.

**The GPU lock is always `gpu_lock_path()`** (`$WSI_JOBS_DIR/gpu.lock`, otherwise `<repo>/data/jobs/gpu.lock`). There is no
`--jobs-dir` flag and no lock path in any config, so the lock is identical from any working directory: a benchmark started
from `src/backend` and a cohort run started from the repository root exclude each other. Order: lease, unload Ollama
models, check free VRAM, only then device resolution and encoder loads.

**VRAM headroom.** The check requires the 2 GiB default (`--min-free-vram-gib`, default 2.0) plus a 512 MiB CUDA-context
reserve, so about 2.5 GiB of free VRAM is needed before the run starts. A busy or too-small GPU exits 5 (`gpu_busy`) with
no encoder loaded, and the benchmark never falls back to the CPU: `--device auto` resolving to the CPU exits 2
(`cpu_fallback_refused`); pass `--device cpu` to benchmark the CPU on purpose. The benchmark's `--gpu-lease` default is `on` (the other GPU CLIs default
to `auto`), and `off` is accepted only with `--device cpu`.

**Memory fields, by what they measure.** Each `read_throughput[]` and `configs[]` entry carries two kinds of memory value:

| Field | Covers |
|-------|--------|
| `main_process_peak_rss_mib` (and `process_peak_rss_bytes` in the extractor runtime and prepare-report rows) | the main process only; it misses the DataLoader workers entirely and plays no part in the worker rule |
| `memory.process_tree_peak_pss_mib` | the main process plus all descendants (the workers), proportional set size, summed from `/proc/<pid>/smaps_rollup`; the figure the worker-rule limit of 3584 MiB applies to |
| `memory.process_tree_peak_rss_mib` | the same process tree, resident set size; shared pages are counted once per process, so it is an upper bound and is not comparable with the PSS limit |
| `memory.system_mem_available_min_mib` | whole system, the minimum of `MemAvailable` (limit: at least 1024) |
| `memory.swap_used_delta_mib` | whole system, `SwapTotal - SwapFree` at the end minus at the start (limit: at most 0; a negative value passes); it is system-wide and not attributed to the process |
| `memory.gpu_used_peak_mib`, `memory.sampler_interval_s` | whole-GPU sampled peak and the sampling period |

The `memory` values come from `wsi_ai.runtime.memory.ProcessTreeMemorySampler` (a background thread sampling `/proc` every
0.5 s; every field is `None` off Linux). The worker rule of the cohort run (`--num-workers 4` only if the dual
configuration's `read_wait_share` at 2 workers is above 0.10 and the 4-worker dual configuration kept all three memory
limits; otherwise 2) is computed from the committed TCGA file.

Benchmark exit codes (the shared table above; the benchmark never uses 1, 4, 7 or 8):

| Code | Meaning |
|------|---------|
| 0 | ok |
| 2 | usage, configuration or precondition: both or neither slide mode, `--slide` without `--manifest`, a missing QC table, extraction registry or split (it names the producing plan), no development candidate (`BLOCKED`), a refused synthetic measurement in `experiments/benchmarks/`, `--device auto` resolving to the CPU |
| 3 | integrity: a `.sha256` sidecar mismatch, a manifest of another slide or extraction, `--expect-feature-id` differs (`feature_id_mismatch`), an identifier or privacy finding in an output (nothing written) |
| 5 | `gpu_busy`: lease timeout, Ollama unload failure or too little free VRAM (never a CPU run) |
| 6 | missing features: the registry row's manifest directory or ResNet-50 cache is absent |

Measurement hygiene: be present, keep the laptop on AC power in the `performance` power profile (the thermal block records
both), and run no other GPU consumer, test suite or build during the window (serialized sessions, as for the spikes).

### Phase 17 systems benchmarks (present, not run in v1)

The P1-P9 systems benchmark scripts exist and are tested on synthetic worlds, but the campaign that would run them (17-44) is
deferred by the 2026-10-28 de-scope, so **no Phase 17 systems number has been measured, no `systems_v1.json` exists, and every `E`
row of the research SUMMARY that they would replace stays an estimate**. They run in the shared backend venv, hold the production
GPU lease with purpose `eval_systems`, and their `--dry-run-fake` mode writes `SYNTHETIC-TESTED` plumbing records that say nothing
about speed.

| Scenario | Script | What it would measure |
|----------|--------|-----------------------|
| P1, P2, P3 (P9 optional) | `experiments/benchmarks/llm_latency.py` | LLM cold load, warm insight, warm follow-up, `num_thread` sweep |
| P4 | `experiments/benchmarks/report_e2e.py` | end-to-end insight and report timing over the in-process API |
| P5 | `experiments/benchmarks/viewer_responsiveness.py` | tile latency under each load |
| P6 | `experiments/benchmarks/gpu_arbitration.py` | the shipped lease-and-unload policy; two risky comparison modes only with `--unsafe-*` and a user approval reference |
| P7 | `experiments/benchmarks/evaluator_throughput.py` | NLI pairs/s and Selene items/s (run it with the eval interpreter) |
| P8 | `experiments/benchmarks/retrieval_latency.py` | cold and warm retrieval latency on development queries only |
| summary | `experiments/benchmarks/systems_summary.py` | would compile the P1-P9 headlines into `systems_v1.json` (never produced in v1) |

Do not run them in v1 without a new decision: a real run is meant for after the joint freeze, needs a free GPU, and the
estimates ledger update belongs to the deferred 17-47.

### Legacy single-encoder benchmark (Phase 3)

The original single-encoder report (no `--multi`), kept for reference; it writes into `perf_results/` and is not a Phase 8
artefact:

```bash
cd src/backend
.venv/bin/python scripts/perf_check.py                                   # Phase 1
.venv/bin/python ../../experiments/benchmarks/benchmark_feature_extraction.py \
  --slide ../../data/raw/CMU-1.svs --manifest ../../data/processed/<slide_id>/<extraction_id> \
  --weights-dir ../../data/models/encoders --output ../../perf_results/phase3_feature_extraction.json
.venv/bin/python ../../experiments/benchmarks/viewer_responsiveness.py \
  --data-dir ../../data/raw --manifest ../../data/processed/<slide_id>/<extraction_id> \
  --weights-dir ../../data/models/encoders
```

## 14. Clean setup (manual)

A short, manual path from a fresh checkout to a running demo on a Linux machine of the reference class (Python 3.12,
Node 18 or newer, libopenslide, an NVIDIA GPU, a local Ollama). Every step is a shipped script or a named user action; there
is no other step. `$REPO` is the repository root (`REPO="$(git rev-parse --show-toplevel)"`); quote it, because a
checkout path may contain spaces.

1. **Provide a real Python 3.12 interpreter**, for example `uv python install 3.12` or the distribution's `python3.12`
   package (section 1, "Python 3.12"). The `src/backend/.venv` this step builds is the only environment the app needs.
2. **Install the project** with the bootstrap script. Preview it first: `--dry-run` prints every command and runs none.

   ```bash
   cd "$REPO"
   bash scripts/bootstrap.sh --python <path to python3.12> --dry-run
   bash scripts/bootstrap.sh --python <path to python3.12> --with-frontend
   ```

   It creates `src/backend/.venv`, installs `src/ai` and `src/backend[dev]` (editable) under
   `-c requirements/constraints-linux-py312.txt`, runs `npm ci` with `--with-frontend`, and ends with
   `doctor.py --scope install`. It installs packages only: it never downloads weights, models or data (section 2).
3. **User actions the script does not do** (each is documented once, and the doctor reports any that is missing):
   - the encoder weights, with the licence acceptance made by the user only (section 4);
   - the two Ollama pulls, `qwen2.5:7b-instruct-q4_K_M` and `bge-m3:567m`, digests verified by the doctor (section 5);
   - the knowledge index, built and activated (section 6);
   - the registered model and, for the demo, the slides of the cohort (sections 7 and 8).
4. **Check the runtime** with the doctor; the demo launcher refuses to start unless this exits 0:

   ```bash
   "$REPO/src/backend/.venv/bin/python" "$REPO/src/backend/scripts/doctor.py" --scope runtime
   ```

5. **Start the demo** with the launcher (loopback only: the API on `127.0.0.1:8000`, the UI on `127.0.0.1:4173`):

   ```bash
   bash scripts/run_demo.sh
   ```

What this section does not claim. The scripted clean-checkout reproduction (`reproduce_v1.py`, steps R01 to R12 and a
`repro_v1.json` record; plans 18-15, 18-16 and 18-31) was deferred on 2026-10-28 and does not exist in v1, so no step
duration or download size is measured here. A clean-venv install from the constraints file has not been proven on this host:
the file was frozen from the working main venv, and the optional evidence run belongs to plan 18-01.

## Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| `encoder_unavailable` (409) | Weights not installed / checksum mismatch | Run the weights download command |
| `model_unavailable` (404) | No trained checkpoint in `WSI_MODELS_DIR` | Train + `experiments/register_model.py` |
| `stale_patch_manifest` (409) | Slide file changed after Phase 2 extraction | Re-run Extract & Save |
| Job `failed` / `cuda_out_of_memory` | Batch too large for VRAM (after split retries) | Lower `WSI_AI_BATCH_SIZE`, use fp16, or `WSI_AI_DEVICE=cpu` |
| Job `failed` / `device_unavailable` | `cuda` requested without a usable GPU | Use `auto` or `cpu` |
| Job `failed` / `interrupted` | Backend restarted while the job ran | Submit again (cache/result reuse is automatic) |
| Job `failed` / `gpu_busy`, CLI exit 5 | Another GPU consumer holds the lease, or too little VRAM is free | `gpu_lease status`; wait, or free the GPU and re-run |
| Job `failed` / `path_config` | Relative `WSI_JOBS_DIR`, or the backend was started outside `src/backend` | Start from `src/backend` or export an absolute `WSI_JOBS_DIR` |
| `gpu_lock_divergent` warning at startup | The resolved jobs-dir lock differs from the dispatcher lock path (a relative `WSI_JOBS_DIR` from another CWD) | Use an absolute `WSI_JOBS_DIR` so CLIs and the backend lock the same file |
| R-40 guard failing (tests changed `data/assistant` or `data/jobs`) | A test submitted jobs in the dev app while tests ran, or a builder pointed at the real trees | Stop submitting jobs in the dev app while tests run; builders must resolve under tmp |
| `assistant_disabled` (503) | `WSI_ASSISTANT_ENABLED=false` | Enable it, or use only status/texts routes |
| `llm_unavailable` / `llm_unsupported_version` / `llm_model_missing` / `llm_digest_mismatch` (503) | Ollama unreachable or < 0.5.0, model tag absent, or digest differs from the `LLM_SPECS` pin | Start Ollama, `ollama pull <tag>`, check the digest pin |
| `index_unavailable` / `index_incompatible` (503) | No active index, or a corrupt/incompatible one (including the embedder) | Build/activate a compatible index; check the embedder digest |
| `synthetic_model_refused` (409) | A synthetic test-fixture result outside test mode | Enable `WSI_ALLOW_SYNTHETIC_MODELS` (tests only) or use a trained result |
| `conversation_limit_reached` / `turn_in_progress` (409) | Turn cap reached, or a turn still running | Wait for the turn, or start a new conversation |
| `inference_pipeline_stale` (409) | A trained-provenance result from an older inference pipeline | Re-run the analysis, then request the insight again |
| `question_too_long` / `question_empty` (422) | Question over `WSI_QA_MAX_QUESTION_CHARS` NFC code points, or empty after sanitising | Shorten the question |
| `insight_not_found` / `qa_not_found` / `conversation_not_found` / `evidence_not_found` (404) | Unknown or malformed opaque id, or a fixture-mode evidence read | Check the id; evidence needs a real index |
| `train_mil.py` exit 4 | Held-out test access refused | See `experiments/README.md` (`--new-test-access --reason`) |
| Worker details | — | `data/jobs/logs/<job_id>.log` |
| `ModuleNotFoundError: openslide` | libopenslide missing | Install the system package |
| Playwright: no tiles | OSD renders to canvas | Test asserts network requests (see `global.css` notes) |

## Notes

- CPU feature extraction works but is slow (measured ~19 patches/s vs ~500 on
  the RTX 3050); a 5k-patch slide takes minutes on CPU.
- Production deployment, multi-user operation, and very large slides under
  sustained load are not verified.
