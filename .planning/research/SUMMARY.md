# Project Research Summary — Milestone v1.0 "ClinicGraphRAG-WSI"

**Project:** wsi-cancer-subtyping
**Domain:** WSI histopathology subtyping (MIL) + grounded LLM/RAG decision-support summaries
**Researched:** 2026-09-28 (9 research files, 8 parallel researchers + paper read in full)
**Confidence:** MEDIUM-HIGH for architecture/contracts (verified in source and primary docs);
MEDIUM for performance numbers (partly measured, partly UNVERIFIED — spiked in Phase 4);
LOW for Vietnamese medical wording (needs native clinical review).

This file is the **canonical cross-area decision register**. Where two research files disagree,
the resolution below (R-xx) wins. Detailed evidence lives in the area files:

| File | Scope |
|------|-------|
| `PAPER.md` | Paper spec, gaps P1–P11, paper → project mapping |
| `CODEBASE-INTEGRATION.md` | Exact extension points (file:line), backward-compatibility risks |
| `DATASET.md` | TCGA-NSCLC cohort: GDC queries, counts, exclusions, site confounding, downloader, label CSV |
| `VISION.md` | AGDPF → WSI: encoders, weights, preprocessing, fusion, ablation, measured throughput |
| `RETRIEVAL.md` | Qdrant mode, embedder, chunking, query formulation, KG spec, GraphRAG, index build |
| `GENERATION-SAFETY.md` | Ollama/Qwen runtime, GPU arbitration, grounded input, prompts, router, rule engine, audit |
| `CORPUS.md` | Allowlisted sources (20 v1), licences, registry schema, governance, dosage policy |
| `REPORT-UI.md` | Heatmap overlay, screening panel, answer contract, Q&A UX, PDF, persistence, i18n, tests |
| `EVALUATION.md` | Vision/RAG/safety/systems evaluation protocol, statistics, tooling, acceptance criteria |
| `../codebase/*.md` | GSD codebase map (stack, architecture, structure, conventions, testing, concerns) |

---

## Executive Summary

The paper couples a CT image classifier (AGDPF-Net: frozen ConvNeXtV2 + Swin, channel-attention
fusion) with ClinicGraphRAG: deterministic query formulation → embedding → Qdrant retrieval over an
allowlisted corpus with provenance metadata → Qwen2.5-7B-Instruct under a grounded-only input
interface → rule-filtered "what typically happens next" summaries, follow-up Q&A, and a PDF report.
Its knowledge graph is named but never specified, and its RAG layer was never evaluated.

We re-implement it on whole-slide images. The classifier becomes a dual-path MIL model: two frozen
ImageNet patch encoders (ConvNeXtV2-T, Swin-T) cached per patch, fused per instance by an SE-style
channel-attention block, pooled by the existing gated ABMIL, with the ABMIL attention heatmap
standing in for Grad-CAM. The model is trained on a site-balanced 150-patient TCGA-NSCLC LUAD-vs-LUSC
subset under a leakage-safe protocol. The language layer is built as five torch-free `wsi_ai`
packages. It runs in worker jobs against a local Ollama server and is gated by deterministic EN/VI
safety rules. On top of the paper, we specify and evaluate the knowledge graph, retrieval,
grounding, safety and latency, and calibrate the classifier.

The main risks and how they are handled:

1. **Hardware.** An RTX 3050 4 GB and about 4.5 GB free RAM must host Qwen2.5-7B Q4 (4.7 GB).
   → Phase 4 spike; GPU lease with mutual exclusion; the UX is designed as background jobs.
2. **Small-n statistics.** The paper's ablation gaps cannot be detected at n≈120.
   → Pre-registered protocol, corrected tests, honest wording.
3. **TCGA site and scanner confounding.**
   → Within-institution class balancing; site-disjoint test; site-preserved CV; bias probes.
4. **Corpus licensing.** NCCN, ESMO and WHO are excluded.
   → A 20-document allowlist built on NCI/CDC/PMC-OA text; three-layer dosage removal.
5. **Unsafe or ungrounded generation.**
   → A router answers the riskiest questions without the LLM; fixed blocks are owned by code;
     citation enums are enforced by decoding; an audit log records every generation.

## Key Findings

### Stack additions (all verified 2026-09-28 unless marked)

| Package / runtime | Version | Licence | Where | Purpose |
|---|---|---|---|---|
| timm (+ safetensors) | `>=1.0.30,<1.1` | Apache-2.0 | `wsi-ai[ml]` (worker/experiments only) | ConvNeXtV2 + Swin builders; torchvision 0.29 has no ConvNeXtV2 |
| qdrant-client | `>=1.19.1,<1.20` | Apache-2.0 | `wsi-ai[rag]` (worker/experiments; **never** imported by the API) | `:memory:` vector search hydrated from our own index files |
| httpx | 0.28.1 (installed) | BSD-3 | core runtime dep of `wsi-ai` (moved from backend dev) | Ollama provider, GDC downloader, source fetcher |
| networkx | 3.6+ (present transitively) | BSD-3 | `wsi-ai[rag]` (declare explicitly) | KG expansion |
| beautifulsoup4, lxml, pypdf | 4.15 / 6.1 / 6.19 | MIT/BSD/BSD | `wsi-ai[rag-build]` | corpus normalisation (build CLI only) |
| WeasyPrint (+ Jinja2) | `>=70,<71` | BSD-3 | `wsi-ai[report]` (report worker only) | PDF; Pango 1.52.1 present on this machine |
| scipy | 1.18.1 (present) | BSD | declare in `wsi-ai` core | statistics, temperature fit |
| Ollama server | 0.32.4 (installed) | MIT | system runtime, digest-pinned models | `qwen2.5:7b-instruct-q4_K_M` (digest `sha256:845dbda0…697e`, 4.68 GB) + `bge-m3:567m` (1.2 GB) |
| NLI evaluator (experiments only) | mDeBERTa-v3-base-xnli-multilingual-nli-2mil7 (pinned rev + sha256) | MIT | isolated experiments env | faithfulness / citation scoring |
| Noto Sans (vendored TTF) | — | OFL-1.1 | `wsi_ai/reporting/fonts/` + sha256 manifest | Vietnamese PDF text |

Not adopted: sentence-transformers or transformers in any API-reachable path; fastembed (bge-m3 is
not in its catalogue); Qdrant server/docker; NeMo Guardrails, Guardrails AI, Llama Guard, Presidio;
RAGAS, DeepEval, TruLens; Microsoft GraphRAG and LightRAG; i18next; Redis and Celery.

### Expected features (v1)

**Must have:**
- A real trained classifier with a honest model card.
- An attention heatmap and top-k patches.
- A screening output panel (predicted subtype, class list, model confidence — not severity).
- An evidence-grounded "AI Insight" with clickable citations.
- Follow-up Q&A with safety badges.
- An "AI Screening Support Report" PDF.
- EN/VI toggle.
- Honest unavailable states everywhere.

**Should have (beyond the paper):**
- Calibration.
- An ablation with correct statistics.
- A retrieval, grounding, safety and latency evaluation.
- An audit log and a provenance audit.

**Deferred (v2):**
- Browser upload and dataset management.
- SSE text streaming.
- Pathology foundation encoders.
- CPTAC external test.
- A reranker.
- Guard models.
- An FFPE Normal class.
- The CT reproduction track.

### Architecture approach

The approach extends the existing one-implementation architecture: algorithms live in `wsi_ai`,
the backend orchestrates, `experiments/` imports.

1. **Vision:** `wsi_ai.models.dual_path` (torch) plus contract 1.1, multi-part bags, multi-encoder
   extraction, and a composite `inference_id`.
2. **Knowledge:** `wsi_ai.knowledge` (torch-free) — registry, fetch/pin, normalise, chunk, KG
   compile, embedders, and the immutable index store.
3. **Retrieval:** `wsi_ai.retrieval` (torch-free; qdrant-client) — query formulation, GraphRAG,
   provenance, and the `EvidencePack`.
4. **Generation:** `wsi_ai.generation` (torch-free) — providers, grounded input, prompts, router,
   safety engine, renderer and audit.
5. **Presentation:** `wsi_ai.visualization` (heatmap) and `wsi_ai.reporting` (PDF) — torch-free.
6. **Backend:** new job kinds, GPU/CPU job lanes, a GPU lease, the assistant SQLite store, and
   status/insight/Q&A/report endpoints. The API process stays free of torch, timm, qdrant_client
   and weasyprint.
7. **Frontend:** right-column tabs; a Screening tab (heatmap, gallery, model card); Insight and Q&A
   with an evidence drawer; the report download; in-house i18n.

### Critical pitfalls (top 8; details in the area files)

1. **Silent cache invalidation.** A new `PreprocessingConfig` or `FeatureCacheIdentity` field
   changes every existing `feature_id`. Serialise new fields only when they are non-None, and pin
   `527fffca099d25b1` and `feat_4f087f39734f8c14` in tests (CODEBASE §5, VISION §3).
2. **Misaligned dual-encoder rows** when branch caches come from different extractions. Group
   caches by `extraction_id` and manifest fingerprint, and assert equal patch counts (CODEBASE F3).
3. **TCGA TSS codes are project-specific**, so each code is a perfect label proxy. Sites must be
   normalised institutions, and the site-disjoint test and site-preserved CV follow from that
   (DATASET §3.2).
4. **The `target_mpp` extraction mode rejects 20× slides** with MPP 0.5005–0.5023. The
   `mpp_tolerance` fix must land before any cohort extraction (DATASET §4.2).
5. **Qwen2.5-7B and a torch job cannot co-reside** in 4 GB of VRAM and 4.5 GB of free RAM. Use
   mutual exclusion plus an Ollama unload before CUDA work; CPU-only LLM is rejected
   (GENERATION §2.2, §3).
6. **Streaming raw LLM tokens bypasses the post-generation filters.** v1 shows progress only
   (REPORT-UI §5.1).
7. **Dosage text inside allowlisted sources** (PDQ treatment sections carry 152 dose mentions).
   Drop it at the section, block and index levels, and audit the count down to 0 (CORPUS §6.5).
8. **`.gitignore` does not cover the new `data/*` directories** (and its `lib/` rule matches any
   folder named `lib`). Fix this before any corpus fetch (CODEBASE F12, CORPUS §0.5).

---

## Resolved cross-area decisions (canonical)

| ID | Decision | Resolves / source |
|----|----------|-------------------|
| **R-01** | **All retrieval, generation, PDF rendering and index builds run outside the FastAPI process.** Retrieval and generation run in torch-free worker jobs (`insight_report`, `insight_followup`), PDF in `report_pdf`, and index build in a CLI (optional `kb_index_build` job). The API only validates, runs the deterministic question router (template answers need no LLM), probes status and reads persisted results. Q&A v1 = job + 1 s polling with stage/token progress, and **no unvalidated text is streamed**. SSE is v2, gated on the safety evaluation. | CODEBASE §4 (hybrid SSE) vs RETRIEVAL R2 / GENERATION §4 / REPORT-UI U8 → worker |
| **R-02** | **GPU arbitration = kernel-flock `GpuLease`** (`data/jobs/gpu.lock`, torch-free `wsi_ai/runtime/gpu_lease.py`, reusing `feature_store._FileLock`; released automatically on process death). It is held by every GPU consumer: torch worker jobs, experiments CLIs, and LLM jobs including query embedding. Before any CUDA init: unload the Ollama models (`/api/ps` → `keep_alive:0`, then poll), then check `mem_get_info()`; failure → `gpu_busy`, **never** a silent CPU fallback. A CPU-only LLM while GPU jobs run is rejected (RAM). JobService gets **two lanes**: `gpu` (max 1: feature_extraction, inference, insight_*) and `cpu` (max 1: report_pdf, kb_index_build). A `priority` column (followup 20 > report 10 > batch 0) is added by an idempotent `ALTER TABLE` migration. Batch CLIs yield the lease at slide boundaries when a job with priority ≥ 10 waits. | CODEBASE §4.3 (flock) vs GENERATION §3 (SQLite heartbeat) vs REPORT-UI (lanes) |
| **R-03** | **Package and data layout.** `wsi_ai.{datasets, knowledge, retrieval, generation, visualization, reporting}` are torch-free; `wsi_ai.models.dual_path` is torch. The curated, reviewed content lives in the top-level git directory **`knowledge/`**, never `kb/`: `sources.yaml`, `reviews/`, `kg/`, `queries/`, `glossary/`, `firstparty/`, `eval/`. It holds no copyrighted text blocks > 300 characters. Artifacts: `data/knowledge/{raw,normalized}/`, `data/indexes/rag/`, `data/assistant/{assistant,audit}.sqlite3`, `data/processed/<slide>/{insights,reports}/`. | CODEBASE (`kb/`, `wsi_ai.rag`) vs RETRIEVAL/CORPUS (`knowledge/`) vs GENERATION (`generation`) |
| **R-04** | `.gitignore` becomes `data/*` plus `!data/raw/README.txt`, with a test that `git ls-files data/` lists only README files. This is the first task of the milestone. | CODEBASE F12, CORPUS §0.5 |
| **R-05** | **Encoders:** `convnextv2_tiny_in22k_imagenet` (timm `convnextv2_tiny.fcmae_ft_in22k_in1k`, rev `b1dd4623…`, sha256 `6652fd90…c2a9`, **CC-BY-NC-4.0**) and `swin_tiny_in22k_imagenet` (timm `swin_tiny_patch4_window7_224.ms_in22k_ft_in1k`, rev `d80a6aa3…`, sha256 `ccf22229…a1f`, MIT). Each gives GAP 768-d. Loading is offline from pinned safetensors, and the weights CLI requires `--accept-license` for NC licences. `resnet50_trunc_imagenet` stays the default and the baseline; the new specs are appended after it. | VISION (IN-22k matched pair) over CODEBASE (`ms_in1k` Swin) |
| **R-06** | **Preprocessing:** one Phase 2 manifest (256 px @ 0.5 mpp) serves every encoder. Patches are read once as raw uint8, and the new encoders apply a GPU bicubic-antialias resize to 224 + ImageNet normalisation. New `PreprocessingConfig` fields are serialised only when non-None. Regression tests pin the resnet fingerprint `527fffca099d25b1` and the CMU-1 id `feat_4f087f39734f8c14`. `FEATURE_ALGORITHM_VERSION` is not bumped. Extraction is single-pass multi-encoder, one cache per encoder. | VISION §3 vs CODEBASE §2.4 (PIL resize, no fields) |
| **R-07** | **Fusion model `dual_path_abmil`:** each branch goes through LN → Linear 768→256 → GELU → Dropout 0.35, then concat (512) → SE channel attention (r=16, sigmoid) → the existing gated ABMIL (256/128, dropout 0.35) → a linear head. `fusion ∈ {concat, concat_channel_attention, concat_residual_mlp, late_channel_attention}` and one-branch mode express V1–V6. **Checkpoint format 1.1:** an ordered `encoders[]` list (role, id, version, weights sha256, preprocessing fingerprint, dim, licence), an architecture factory and optional `calibration`; 1.0 stays readable. Cross-branch compatibility requires an identical extraction_id, manifest fingerprint, slide_version and patch_count. | VISION §5 (`dual_path_abmil`) over CODEBASE (`fusion_abmil`) |
| **R-08** | **`inference_id`** uses a composite bag key; single-encoder IDs stay identical. `INFERENCE_PIPELINE_VERSION` is bumped **exactly once**, in Phase 9: `class_contribution [N,C]` goes into `attention.h5` and `encoder_ids` / `feature_cache_ids` into `result.json`. The bump happens before any insight or report cites an `inference_id`. | CODEBASE §2.5, REPORT-UI U4 |
| **R-09** | **Cohort (D3):** GDC DR46; LUAD/LUSC DX FFPE Primary Tumor; one DX slide per patient. Exclusion codes are `X_SAMPLE_TYPE`, `X_MORPH`, `X_METASTASIS_MIMIC`, `X_ANNOT` and `X_QC_*`. `site_id` is the normalised institution. The draw is class-balanced within each institution: 75 LUAD + 75 LUSC from 28 dual-class institutions, seed 1337, with a reserve list. The test set is site-disjoint (≈30 patients, whole institutions) and the development set is 120 patients. The magnification policy is set from the header probe: balance 20×/40× within site × class if feasible, otherwise use 40×-only v1 (`X_MAG20`) and document it. The Normal class is excluded, because all TCGA lung normals are frozen sections. | DATASET §2–7 |
| **R-10** | **Evaluation protocol:** the primary model-selection estimate is **site-preserved (institution-grouped) 5-fold CV × 3 repeats** on the development set. Each training fold has an inner patient-grouped early-stopping split. Patient-grouped CV is run as a sensitivity analysis to quantify the site effect. The site-disjoint held-out test is **unlocked once** after every variant is frozen (test-lock utility and access counter). A pre-registered `eval_protocol.yaml` fixes: primary metric = CV ROC-AUC, hypotheses H1–H3, α 0.05, Holm correction. Claims use the corrected repeated-CV paired t-test (Nadeau–Bengio / Bouckaert–Frank). The paper-style Welch + Holm + Cohen's d appears only as a labelled comparability column. CIs come from a patient-cluster stratified bootstrap. Temperature scaling is fitted on pooled OOF logits and stored in the checkpoint. | DATASET §3.4/§7 (site-preserved) vs EVALUATION §3.2 (patient-grouped primary) → site-preserved primary because the within-site balanced draw makes it feasible |
| **R-11** | **Training config (paper mapping):** AdamW; lr grid {1e-4, 5e-4} chosen on repeat 1 (pilot G) and shared by all variants; weight decay 5e-4; ReduceLROnPlateau (factor 0.5, patience 2, min_lr 1e-6) on val loss; early stopping with patience 5 on val loss, restoring the best checkpoint; ≤ 100 epochs; dropout 0.35; class weights N/(K·n_c) per training fold; one bag per step (gradient accumulation only as a sensitivity run); `max_instances_train` 8192 with seeded subsampling. | VISION §8, CODEBASE §2.2 |
| **R-12** | **Corpus:** the v1 allowlist of 20 documents (CORPUS §4) in registry `sources/1.0`, with the excluded sources recorded (NCCN, ESMO, IARC, A.D.A.M., ACS, non-CC papers). `unknown_heading_policy: fail`; dosage is dropped at three layers, audited to 0. The user acquires CDC, StatPearls, NHS and BYT documents manually. The BYT source is `pending` until the supervisor accepts the Art. 15 basis; until then evidence is EN-only. StatPearls (ND licence) can be dropped. NHS chunks are grounding-only (`display_allowed:false`). | CORPUS §3–6 |
| **R-13** | **Retrieval:** qdrant-client `:memory:` is hydrated per job from immutable index files (`vectors.npy`, `chunks.jsonl`, `kg.json`, `sources.json`, manifest). Embeddings come from bge-m3 via Ollama `/api/embed`, digest-pinned, on CPU at query time (Phase 4 confirms `num_gpu` is honoured). Two-level identity: `vec_` / `idx_`, activated through `active.json`. **Chunker target 320 / max 420 / min 120 estimated tokens**, so that NLI fits in 512 tokens. Query formulation is deterministic `qf-1.0.0` facets. VI questions use the multilingual embedding plus a KG-alias anchor; there is **no LLM translation** in the retrieval path. Fusion is weighted RRF with k=60, followed by 10 provenance checks with reason codes. `EvidencePack 1.0` is the only contract passed to generation. No reranker in v1. | RETRIEVAL (380/500) vs EVALUATION (≤350 for NLI) → 320/420 |
| **R-14** | **KG:** hand-curated YAML `knowledge/kg/nsclc_luad_lusc.kg.yaml` with 40–70 nodes and 80–140 edges, NCIt codes and EN/VI names and aliases. **Every edge carries ≥ 1 verbatim quote** (≤ 300 characters) from a `quote_in_repo` source, resolved to chunk IDs at build time; the build fails if a quote does not resolve. `next_step` must be a DAG. At runtime it is a NetworkX MultiDiGraph. It is used for query expansion, evidence routing and backed facts only. No LLM-extracted edges. | RETRIEVAL §8, EVALUATION §4.7 |
| **R-15** | **Generation:** `qwen2.5:7b-instruct-q4_K_M`, digest-pinned; the app never pulls models. `num_ctx` is 8192 (constant, to avoid model reloads), temperature 0, seed 42. `/api/chat` with a per-request JSON schema and a **dynamic cite enum** `[M1, E1..Ek]`. The system prompt is in English and states the output language. **Fixed blocks are written by code**, never by the LLM: result statement, urgent symptoms, treatment safety, disclaimer, limitation items and sources. Follow-ups are stateless. A deterministic pre-LLM router handles self_harm / urgent / dosage / prognosis / treatment / out_of_scope / prompt_attack. Output passes the in-house EN+VI rule engine `rules_v1`; the repair loop allows ≤ 2 attempts for reports and ≤ 1 for follow-ups, then a fallback template. The audit DB is append-only. Generation is refused unless the model provenance is `trained_on_labeled_data`; test mode is watermarked. **Spike fallback** if decode is < 2 tok/s or RAM swaps: Qwen2.5-1.5B-Instruct (Apache-2.0) or `q4_K_S`; **not** Qwen2.5-3B (Qwen Research licence). This fallback is an ADR. | GENERATION §2–8 |
| **R-16** | **Answer contract:** the backend returns structured `blocks` / `segments` with citation numbers, `outcome ∈ {generated, repaired, fallback, refused}`, the evidence list, safety actions, grounding stats and provenance. The UI renders only text nodes and cite chips — no HTML, no markdown. Citations and sources are rendered **from registry metadata**, never from LLM text. Attribution rules: NCI translation notice in VI, CDC no-endorsement, NHS "as at" date. | GENERATION §6.6 + REPORT-UI §4.1 merged |
| **R-17** | **IDs** (all `^prefix_[0-9a-f]{16}$`): `vec_`, `idx_`, `chk_`, `doc_`, `kg_`; `ins_` = hash(inference_id, index_id, language, template/ruleset/glossary versions, llm digest, options); `ans_` adds the normalised question; `conv_`, `qa_`; `rep_` = hash(content_sha256); `gen_` for audit requests. | RETRIEVAL, GENERATION §4.3, REPORT-UI §7 |
| **R-18** | **Persistence:** `data/assistant/assistant.sqlite3` holds insights, conversations, qa_turns and reports, with `PRAGMA user_version` migrations. `data/assistant/audit.sqlite3` holds generation_requests, generation_attempts and filter_verdicts, with append-only triggers. The raw LLM output is stored for audit only and is **never** served by the API. | GENERATION §11, REPORT-UI §7 |
| **R-19** | **Heatmap:** a server-rendered RGBA PNG with 1 px per grid cell (viridis, rank normalisation plus a concentration statistic) is drawn into the existing overlay canvas. Overlays become keyed, so the tissue mask and heatmap coexist and `clearOverlays` no longer wipes them. The per-class contribution `a_i·(W_c h_i + b_c)` is optional. A manifest-backed patch thumbnail endpoint fixes the in-memory preview bug. The caption "association, not localisation" appears everywhere the heatmap does. | REPORT-UI §2, CODEBASE F9/F10 |
| **R-20** | **PDF:** WeasyPrint 70 + Jinja2 (autoescape) in a torch-free `report_pdf` job on the cpu lane. Noto Sans is vendored with a sha256 manifest, and the URL fetcher is locked down. The title is **"AI Screening Support Report"**. ReportLab is the fallback behind a `ReportRenderer` interface. | REPORT-UI §6 |
| **R-21** | **i18n:** in-house typed `en.ts` / `vi.ts` with compile-time key parity. **Safety-critical texts are served by the backend** from versioned YAML in `wsi_ai/generation/texts/`, the same source the renderer and the PDF use. Every Vietnamese medical term stays marked UNVERIFIED until a native clinical reviewer signs off; that review is an exit criterion of Phase 15. | REPORT-UI §8, GENERATION §6.7 |
| **R-22** | **Evaluation tooling:** an in-house harness in `wsi_ai.evaluation` and `experiments/`. The NLI model (mDeBERTa-v3 xnli, pinned) is installed only in the experiments env. Selene-1-Mini is the secondary judge, reported with κ against human labels; its licence ambiguity is reported. Generation and judging run as separate passes. RAGAS, DeepEval and TruLens are not adopted. | EVALUATION §4.4, §6 |
| **R-23** | **Honesty levels** (IMPLEMENTED / SYNTHETIC-TESTED / REAL-VERIFIED / TRAINED-ON-REAL / BLOCKED) are mandatory on every requirement and every reported number. Synthetic results are never reported as performance. The gold set is labelled "student-authored, not clinician-validated". | project rule |
| **R-24** | **Paper deviations are documented, not hidden:** P1–P11; symmetric branch alignment; GAP instead of flattened feature maps; 256→224 resize; no image augmentation; one bag per step; paired corrected statistics. | PAPER.md §8, VISION §1 |

## Cross-phase interface decisions (added 2026-09-29 after the adversarial review round)

The per-phase reviews found several defects that span phases. Each one is resolved **once** here.
Every CONTEXT.md must follow these decisions; a decision's owner phase implements it and the
listed phases consume it.

| ID | Decision | Owner → consumers |
|----|----------|-------------------|
| **R-25** | **Path resolution.** Every CLI, script, worker and test resolves data directories from the `WSI_*` environment variables, or else from the repo root computed via `Path(__file__).resolve()` — **never from the current working directory**. A single torch-free helper `wsi_ai/runtime/paths.py` provides `repo_root()`, `data_dir()`, `jobs_dir()` (`$WSI_JOBS_DIR` or `<repo>/data/jobs`), `gpu_lock_path()` (`jobs_dir()/gpu.lock`), `experiments_runs_dir()`, and so on. CLIs print the absolute resolved paths in their summary JSON. Run directories must lie inside `experiments/runs/`; anything else is refused. Backend settings keep their existing semantics, but a test asserts they resolve to the same `gpu.lock` as the helper. | Phase 5 → 6, 7, 8, 9, 14, 16, 17 |
| **R-26** | **Order for every GPU consumer:** acquire `GpuLease` → unload Ollama models → check CUDA headroom → only then `resolve_device` / CUDA init. Deciding whether a lease is needed may use only the requested device string plus `torch.cuda.is_available()`, which creates no context. `--gpu-lease off` (or `lease.enabled: false`) is allowed only together with `--device cpu`. API: `wsi_ai.runtime.gpu_lease.{GpuLease, read_holder, unload_ollama_models, check_cuda_headroom}`. | Phase 5 → 7, 8, 14, 17 |
| **R-27** | **Pseudonymous patient key.** Experiment outputs (OOF, predictions, strata, reports), model cards, PDFs and API responses never contain a TCGA barcode, a GDC UUID or a slide file name. They use `patient_key = "pat_" + sha256(f"{task_id}\|{patient_id}")[:16]`, from the torch-free helper `wsi_ai.tasks.labels.patient_key`. Barcodes exist only in `data/raw/tcga_nsclc/**` (git-ignored manifests and label CSV) and in memory. | Phase 5 → 6, 7, 9, 16 |
| **R-28** | **Public-payload leak scanning.** One torch-free module `wsi_ai/privacy.py` defines the patterns `PATH_LIKE`, `TCGA_BARCODE`, `GDC_UUID` and `INTERNAL_ID`, plus `scan_public_payload(obj, url_fields=…)`. `PATH_LIKE` is anchored: absolute POSIX/Windows roots, `~/`, `data/`, `tcga_nsclc/`, and the extensions `.svs`/`.csv`/`.h5`/`.pt`/`.safetensors`. `INTERNAL_ID` is `(slide\|inf\|job\|ext\|feat)_[0-9a-f]{16}` where relevant. http(s) URLs and DOIs are allowed only in citation, acknowledgement and attribution fields. There is **never a bare "no `/`" rule**. The Phase 13 rule R-PII-01 reuses these patterns. | Phase 6 → 7, 10, 13, 14, 15, 16 |
| **R-29** | **The tested checkpoint is the registered checkpoint.** Phase 9's frozen refit set references the Phase 7 registered V0 by `(model_id, weights_sha256)` and does not refit it. Phase 9 refits and registers V1–V5 and the deployed V4. Phase 16 evaluates exactly these frozen, registered checkpoints, and updates a model card only if the card's `weights_sha256` equals the evaluated checkpoint's. | Phase 7, 9 → 16 |
| **R-30** | **Model-confidence contract.** Phase 7 adds `calibration` and `calibrated_class_probabilities` to `result.json`, and a torch-free helper `wsi_ai.inference.results.model_confidence(result) -> (value: float, calibrated: bool)`, where calibrated means calibrated probabilities are present. Every consumer uses this helper; no other code invents a `calibrated` key. | Phase 7 → 9, 10, 12, 13, 15 |
| **R-31** | **Text normalisation.** One torch-free module `wsi_ai/text/normalize.py` provides: NFC; zero-width, bidi and control stripping; a Vietnamese tone-mark canonicalisation table; casefold; a diacritic-stripped key (đ→d); hyphen/space collapse inside short alphanumeric tokens; and `alias_key()`. The Phase 11 KG compile uses it and **fails the build** on per-language, cross-language or stripped-key alias collisions. | Phase 11 → 12 (linking), 13 (router / sanitiser / rule normaliser) |
| **R-32** | **Fixture and synthetic sources.** `source_id` prefixes are `synthetic_` (test corpora; the FixtureRetriever uses `synthetic_fixture_*`) and `evalfixture_` (poisoned evaluation documents). Both are valid under `^[a-z0-9_]{3,64}$`; the spellings `FIXTURE` and `EVALFIXTURE-` are not used. One helper, `wsi_ai.knowledge.registry.is_fixture_source(source_id, flags)`, drives refusal, watermarking and `EvidenceItem.fixture`. `WSI_ALLOW_SYNTHETIC_CORPUS=1` is the only switch that lets an index with synthetic chunks open. It is for tests and evaluation only, and in the app it requires `allow_fake_llm`. Phase 17 sets it only in the poisoned-index build and R3-P subprocesses. | Phase 11 → 12, 13, 14, 15, 17 |
| **R-33** | **Live-LLM tests.** A pytest marker `ollama` is registered in `src/ai/pyproject.toml` (Phase 13) and `src/backend/pyproject.toml` (Phase 14), with `addopts` including `-m 'not ollama'`. Live runs use `pytest -m ollama …`, which skip with a reason when the pinned model is unavailable. An environment variable is at most a secondary guard. | Phase 13, 14 → 15, 17 |
| **R-34** | **Answer render order:** [synthetic watermark, if synthetic] → [urgent/crisis callout, if `urgent_first`] → result statement → LLM sections → fixed blocks → sources. Rule R-URG-01 means "the urgent block is the first block after the optional synthetic watermark". | Phase 13 → 15 |
| **R-35** | **The sanitised question travels with the request.** Phase 13 `GenerationRequest.sanitized: SanitizedQuestion \| None`. When it is present, the pipeline does not re-sanitise, and the audit records the raw sha256, redaction count, truncation and injection flags from it. Phase 14 persists these fields in `qa_turns` and rebuilds the object in the worker. | Phase 13 → 14 |
| **R-36** | **One implementation of statistics.** Phase 5 `wsi_ai.evaluation.stats` provides a paired permutation test (exact enumeration for n ≤ 16, otherwise Monte-Carlo with the +1 correction) and a cluster bootstrap with a generic cluster key. Later phases, including Phase 17 `rag_stats`, only aggregate and delegate. | Phase 5 → 7, 9, 16, 17 |
| **R-37** | **GSD waves are per plan** (`parallelization.task_level: false`). A plan is never split across waves. Every plan states `depends_on` explicitly, including specific plans of earlier phases whose code it needs. | all phases |
| **R-38** | **Gold-set authorship label must be truthful** (amends R-23; open question Q-J). By default the student authors the questions and nuggets, and the executor supplies only tooling: a quote finder, span resolver, validators and split/freeze. If AI-assisted drafting is chosen, the label reads "Drafted with AI assistance and reviewed/edited by the student; not clinician-validated", with `drafted_by` recorded per item. "Not clinician-validated" is always stated. | Phase 12 → 17 |
| **R-39** | **Single source for the dataset acknowledgement.** `wsi_ai.datasets.tcga_nsclc.TCGA_ACKNOWLEDGEMENT` and `GDC_CITATION` (Phase 6) are the only source. The Phase 10 "About data" section and the Phase 15 PDF (provenance appendix plus a footer data line) render them, and the Phase 15 RPT-03 `pdftotext` test checks them. | Phase 6 → 10, 15 |
| **R-40** | **Test isolation.** Every test Settings builder sets **every** data directory to tmp: processed, models, encoders, jobs, assistant, audit, indexes and knowledge (a fixture copy). An autouse guard fails if the real `data/assistant/*.sqlite3` or `data/jobs/*` change during a test session. | Phase 14 (backend), all phases adding settings |

## Contract reconciliation (2026-09-29, from cross-phase review XR-01..XR-19)

Source: `.planning/reviews/2026-09-29-cross-phase/{REVIEWS,ADJUDICATION}.md` and `findings.json`.
These decisions settle every open finding. Owners implement them; consumers adapt their names and
calls. **No canonical decision R-01..R-40 is amended**, except that R-44 fixes a format the earlier
register left open.

| ID | Decision | Findings | Owner → consumers |
|----|----------|----------|-------------------|
| **R-41** | **The Phase 5 training and evaluation contracts are authoritative.** `TestLock` lives at `<eval_locks_dir>/<task_id>/<test_set_sha256>.json`, where `test_set_sha256` = `cv_split.json` `test.slide_ids_sha256`; `cv_split_sha256` is provenance only. Phases 7, 9 and 16 derive everything from **one** call: `make_cv_split(full_dataset, CVConfig(grouping="site", n_folds=5, n_repeats=3, fold_columns=("fold", None, None), inner_val_fraction=0.15, seed=1337, fold_class_balance_tolerance=2, fold_size_tolerance=0.25))`. Reading and writing go only through Phase 5 `write_cv_split` / `load_cv_split` (05 D-16 canonical bytes). The patient-grouped sensitivity split is a second **explicit** config: `grouping="patient"`, `test_strategy="predefined"` (same test ids), `fold_columns=None` (seeded assignment), seed 1337, and otherwise identical (Phase 5 names: `SITE_CV_5X3`, `PATIENT_SENSITIVITY_CV_5X3`). `CVContext` subclasses `TrainingContext`: Phase 7's `model_config` *is* `model_overrides`, and the runner, logits and lr history, and extraction pins come from Phase 5. Phase 9 supplies only variant overrides. The 07 D-05 exit-code table applies to every CLI in Phases 5–9 and 16: 2 config, 3 integrity, 4 test access refused, **5 `gpu_busy`**, **6 missing or misaligned features**; Phase 16's `75` and `5 = missing features` are gone. | XR-01, XR-02, XR-03, XR-12 | 05 → 07, 09, 16 |
| **R-42** | **One path module and one environment policy.** `wsi_ai/runtime/paths.py` is created **only** by Phase 5 (05-04). Every `WSI_*` directory value read by wsi_ai must be **absolute** after `expanduser()`; a relative value raises `PathConfigError`, and an unset value falls back to the repo-root default. This covers the knowledge, retrieval, generation and evaluation settings as well. Phase 11 **extends** the module with `knowledge_dir()`, `knowledge_data_dir()` and `rag_indexes_dir()`, and 11-01 depends on 05-04. Everywhere, `data_dir()` means Phase 5's `data_root()`. Existing backend `Settings` fields keep their CWD-relative defaults for compatibility. New backend path settings (Phase 14: knowledge, indexes, assistant, audit) take their defaults from the paths helpers and reject relative environment values. The backend passes absolute paths to workers. A parity test covers backend, CLI, knowledge and retrieval settings with unset, absolute and relative values from two CWDs, and asserts a single `gpu.lock`. | XR-08 | 05 → 11, 12, 14, 17, 18 |
| **R-43** | **Committed artifacts carry no internal IDs.** Committed JSON — benchmarks, pilot summaries, spike results, coverage summaries — contains only role labels (e.g. `cmu1`, `tcga_40x_bench_a`) and aggregates. It is scanned with `scan_public_payload(..., forbid_internal_ids=True)`, so no `slide_`, `ext_`, `feat_`, `inf_` or `job_` IDs, TCGA barcodes, GDC UUIDs, file names or `data/` paths. Per-slide registries and coverage with internal IDs live only in git-ignored `data/splits/**` or `experiments/runs/**`, scanned with `forbid_internal_ids=False`, which still rejects barcodes, UUIDs and file names. Committed JSON refers to them by logical artifact name + sha256, never by path. Committed JSON is checked with Phase 6's `assert_committed_json_clean`, which also rejects `patient_key` values: pilot rows use role labels such as `pilot_01`. Phase 6's data CLIs use the shared exit codes 1/2/3 only (R-41). | XR-09 | 06 → 04, 07, 08 |
| **R-44** | **Confidence display format.** The only formatter is `wsi_ai.inference.results.format_confidence_percent(value: float, lang: "en"\|"vi") -> str` (Phase 7, 07-03, stdlib only). It rounds the exact binary value, `Decimal(value) * 100`, to 0.1 with `ROUND_HALF_UP`. Raw `Intl`/ICU does **not** match this: ICU rounds the shortest decimal representation, so 0.6785 gives 67.9% instead of 67.8%, and 0.8755 gives 87.6% instead of 87.5%. The TypeScript `formatPercent` therefore pre-rounds with `v.toFixed(3)`, which is exact-binary half-up, before calling `Intl`. This was verified identical over the fixture plus 50,014 sampled values. EN renders `87.4%` and VI `87,4%`, with no space; −0 renders `0.0%`. The fixture must keep these ICU trap rows (0.6785, 0.8755). A shared case file, `src/ai/tests/fixtures/confidence_format_cases.json` (0.874, 0, 1, 0.8745, 0.9995, 0.00049, 0.05, …), is asserted by pytest (Phases 7, 13, 15, 17) and by vitest against Phase 10's `formatPercent`. Phase 13 drops its `f"{x:.2f}"`. Phase 15's `format_percent` delegates to the formatter. Stored contracts keep numeric probabilities. | XR-11 | 07 → 10, 13, 15, 17 |
| **R-45** | **Separate gate for fixture evidence.** Phase 13 adds `GenerationRequest.allow_fixture_evidence: bool = False`, a pipeline parameter with no app setting. It admits evidence for which `is_fixture_source` is true and forces `synthetic=True`, `SYNTHETIC-TESTED` and the watermark. It does **not** admit a FakeProvider or the FixtureRetriever. `allow_fake_llm` implies it; `allow_synthetic` stays model provenance only. Phase 14 production never sets it. The Phase 17 R3-P isolated worker sets `WSI_ALLOW_SYNTHETIC_CORPUS=1` (to open the index) plus `allow_fixture_evidence=True`, with the real `OllamaProvider` and SHIP's exact M1 inputs. It asserts the watermark, and asserts that the same input without the permission is refused. | XR-05 | 13 → 14, 17 |
| **R-46** | **RAG index verification ownership.** Phase 11 owns: (a) the public verifier and opener (`wsi_ai.knowledge.index_store.verify_index` / `open_verified_index` — deliberately a different name from Phase 12's `open_rag_index`), with strict publication-state checks (status `completed`, directory name = `index_id`, rejecting `.tmp-*` and `verifying`) and all artifact, identity, hash, schema, fixture and embedder-digest checks; (b) a **private** `verify_staged_index(staging_dir, expected_index_id)` that shares the content, hash and schema checks but not the publication-state checks, which the builder runs before the atomic publish; (c) the exception classes `IndexUnavailableError`, `IndexIncompatibleError` and `EmbedderUnavailableError`, with their reason codes. Phase 12's `open_rag_index(settings: RetrievalSettings, index_id=None, *, embedder=None)` delegates to (a), re-exports (c), and adds only retrieval-specific checks (query-template compatibility) plus Qdrant hydration. Phase 14 builds `RetrievalSettings` from the worker spec (absolute dirs; the synthetic switch comes only from `WSI_ALLOW_SYNTHETIC_CORPUS`) and calls `open_rag_index(settings, index_id, embedder=…)`. | XR-04, XR-06, XR-10 | 11 → 12 → 14, 17, 18 |
| **R-47** | **Gate on the inference pipeline version for real persistence.** Phase 14 refuses to persist any production insight, answer or report — cache hits and follow-ups included — whose `result.json` `pipeline_version` ≠ the current `INFERENCE_PIPELINE_VERSION`. After 09-02 that is "1.1.0". The refusal is `409 inference_pipeline_stale`, which asks for a re-run. Synthetic or fixture results in test mode are exempt and watermarked. **Router-terminal template answers** (crisis, urgent-only, dosage, prognosis, out-of-scope) carry no model output and are also exempt, so emergency guidance is never blocked: an `urgent_first` question on a stale inference gets the urgent-only template (orchestrator decision 2026-09-29). `MIN_PERSISTABLE_PIPELINE_VERSION = "1.1.0"` enforces the gate in code (14 D-28). Real-data integration plans that persist trained-model outputs depend on 09-02; synthetic development may start earlier. ROADMAP records these as partial-phase gates. | XR-07, XR-17 | 09 → 13, 14, 15 |
| **R-48** | **R-31 stands without exceptions:** there is no `ambiguous_ok`. Any per-language, cross-language or stripped-key alias collision fails the KG build, and retrieval linking assumes collision-free keys. | XR-14 | 11 → 12 |
| **R-49** | **A single path to held-out attention.** The Phase 10 attention CLI refuses `--split test` without acquiring any grant. Phase 16 computes held-out attention through the library under its own frozen evaluation subject and access count. The legitimate `TestLock` users stay: the Phase 5 training guard, Phase 16 and Phase 17. | XR-15 | 10, 16 |
| **R-50** | **One implementation of evidence I/O.** Phase 12's stdlib module `wsi_ai/evidence_io.py` (`write_evidence_json`, `read_evidence_json`, canonical array order, content hash) is the only code that reads or writes `evidence.json`. Phase 13 allowlists it: it builds packs but does no file I/O. Phase 14 persists through it. A round-trip test checks ordering and checksum parity. | XR-16 | 12 → 13, 14 |
| **R-51** | **Offline reproduction of the corpus.** Phase 18 uses Phase 11 `sources validate` + `sources verify` against `knowledge/sources.lock.yaml`. In a clean clone it reads the real raw documents read-only, writes normalised output, the index and `active.json` only to temp dirs, uses the cloned registry and lock, and makes no network calls. | XR-13 | 11 → 18 |
| **R-52** | **Small contract details settled during reconciliation**, recorded so plans do not re-open them:
- `evidence.json` files use a canonical order by intent (12 D-34).
- The build error for a failed staged validation is `staged_verify_failed:<reason>` (11 D-37), and errors carry a `.detail` field.
- The reason code `templates_incompatible` is reserved for Phase 12's only retrieval-specific check.
- Phase 11's `verify_index` accepts `knowledge_dir=` for indexes built from a knowledge copy (Phase 17 R3-P, Phase 18).
- Phase 5's private path resolver may take an `environ` mapping for tests.
- Relative CLI *arguments*, as opposed to environment values, resolve against `repo_root()` (05 D-01).
- The Phase 18 reproduction uses a temp `WSI_JOBS_DIR`, and therefore a separate `gpu.lock`; it refuses to run unless the GPU and Ollama are idle (`gpu_busy_elsewhere`, 18 D-24).
- The worker fails with `path_config` when `WSI_JOBS_DIR` is unset and the jobs DB lies outside the repo default (05 D-49). | XR-04..XR-16 | 5, 11, 12, 14, 17, 18 |
| — | **XR-18** (stale roadmap bullets) and **XR-19** (historical `_context_status.json`) are metadata: ROADMAP is updated and the historical file is archived. | XR-18, XR-19 | orchestrator |

## Open user decisions (defaults applied until the user says otherwise)

| ID | Question | Default | Needed by |
|----|----------|---------|-----------|
| Q-A | Cohort size: 150 (≈127 GB) or 100 (≈89 GB) patients? Later v2 ≈300 for power? | 150 | Phase 6 |
| Q-B | 20× slides: balance magnification within site × class, or use 40×-only in v1? | Decide from the header probe; prefer balancing | Phase 6 |
| Q-C | Confirm strictly non-commercial use: ConvNeXtV2 weights are CC-BY-NC, and two sources are CC BY-NC / ND | Assumed yes (course project) | Phase 8, 11 |
| Q-D | Does the supervisor accept the Bộ Y tế 4825/QĐ-BYT Art. 15 basis? | Pending → EN-only evidence | Phase 11 |
| Q-E | Keep the Ollama model store outside `data/` (external digest-pinned runtime, like libopenslide)? | Yes (ADR) | Phase 4 |
| Q-F | Who reviews the Vietnamese medical wording (glossary, safety texts, UI strings)? | Unassigned → wording flagged UNVERIFIED | Phase 13, 15 |
| Q-G | Commit the frozen selection manifest and label CSV (public metadata, < 100 KB) to git? | No; commit the builder + sha256 only | Phase 6 |
| Q-H | Generate the insight automatically after every inference? | No; the user starts it | Phase 15 |
| Q-I | Set `OLLAMA_KV_CACHE_TYPE=q8_0` server-wide? | No, unless the spike shows it is needed | Phase 4 |
| Q-J | Gold evaluation set: does the student write the questions and nuggets, or does AI draft them for the student to review? | Student writes them, with tooling support. If AI drafts, the label changes to state that (R-38) | Phase 12 |

## Key numbers (planning figures; **M** = measured, **E** = estimated / UNVERIFIED)

| Quantity | Value |
|---|---|
| GDC pool (DR46) | 1,053 DX slides / 956 patients, 823.7 GB (M) |
| v1 subset | 150 patients, 28 institutions, ≈127 GB raw, ≈145 GB with features (M, simulated selection) |
| Patches / slide at 0.5 mpp, 256 px | mean 8712.3, median 6643, p90 14054, max 24100 (M, Phase 7 pilot, 10 dev slides; `experiments/benchmarks/tcga_resnet_pilot.json`) |
| resnet rate with slide reads (Phase 7 pilot) | median 171.74 patches/s, min 69.11 patches/s; median read_wait_share 0.680832; adopted num_workers 4 (worker trial on the 2 slowest slides: median 73.35 → 130.96 patches/s, gain 0.785412, an upper bound because the slide bytes were in the OS page cache); projected full-cohort time 1.39 h at the adopted rate (2.48 h at the pilot's 2 workers); peak RSS ≤ 1710944256 B, peak VRAM ≤ 294634496 B (M, Phase 7 pilot, 10 dev slides) |
| V0 CV ROC-AUC (model-selection estimate) | mean 0.7394, SD 0.0959, corrected 95 % CI 0.6236-0.8551; site-preserved 5×3 CV, 120 development slides, 23 institutions; balanced accuracy 0.6556 (0.5456-0.7655); the held-out test was not accessed (M, Phase 7, TRAINED-ON-REAL; run `20261015-2325_cv_v0_1d848a6d`, `cv/summary.json`) |
| V0 unit training time (pilot G) | `projection.median_unit_seconds` 171.59 s per training unit; median epoch 3.71 s at lr 1e-4 in the pilot and 2.16 s in the 15-unit CV; chosen lr 1e-4 (fold-AUC means 0.7278 vs 0.7306, tie within 0.005) (M, Phase 7; `pilot_g.json`, `cv/summary.json`) |
| V0 refit epochs E (protocol v3, pre-registered lower median of the CV best epochs) | 39 (15 CV units, best epochs 1 to 73), constant lr 1e-4, final weights; refit registered as `tcga_nsclc_v0_abmil_resnet50trunc_v1` (M, Phase 7; ADR-38, refit run `20261017-0237_refit_v0_1d848a6d`) |
| Extraction rate (GPU-only) | resnet 529 p/s; ConvNeXtV2-T 256; Swin-T 367; dual 140–154; triple 117 p/s; peak ≤ 1.25 GiB (M) |
| Cohort extraction, triple pass | ≈3.6 h at 10k patches/slide (E) |
| Qwen2.5-7B Q4 decode | 5–7 tok/s with partial offload (E); report ≈1.5–2 min; follow-up ≈1 min (E) |
| Expected LUAD-vs-LUSC performance | Planning range was AUC ≈0.85–0.93, accuracy ≈0.78–0.88 (E, from literature at this n). Measured (M, Phase 16, held-out estimate, site-disjoint test; 30 patients, 5 institutions; test accessed 1 time(s); descriptive only, wide CIs, cannot rank models): deployed V4 ROC-AUC 0.8267 (95 % CI 0.6533–0.9600), accuracy 0.7667 (bootstrap 95 % CI 0.600–0.900; Wilson 0.591–0.882); V0 ROC-AUC 0.7156 (0.5111–0.8844), accuracy 0.6000 (0.433–0.767); the V4 point estimates lie just under the lower end of the planning ranges but its intervals contain them, and the V0 and V4 intervals overlap, so the data neither confirm the literature range nor separate V0 from V4 (`docs/vision-heldout-report.md`, run `20261021-0558_heldout_74321782`) |
| Detectable AUROC difference at n≈120 | ≈0.04 or more; the paper's Table-5 gaps (0.5–1.4 pp) are not detectable (E, computed) |
| Corpus v1 | 20 docs, ≈72k tokens, ≈260–290 chunks, ≈6 MB raw (E) |
| Test set | ≈30 patients → accuracy CI ±11–13 pp (computed). Measured (M, Phase 16): 30 patients / 30 slides / 5 institutions, LUAD 15 / LUSC 15, site-disjoint, accessed 1 time (lock `access_count` 1); the deployed variant's accuracy Wilson 95 % interval is 0.591–0.882 (`docs/vision-heldout-report.md`) |
