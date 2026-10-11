# wsi-cancer-subtyping — ClinicGraphRAG-WSI

## What This Is

A local, single-user web application for histopathology whole-slide images (WSI), built as a
university medical-image-processing project. Users can view WSIs and run tissue/patch processing.
They then get a lung-cancer subtype prediction (LUAD vs LUSC) from a multiple-instance-learning
model trained on real labelled TCGA slides, along with an attention heatmap. The current milestone
adds a re-implementation of the paper *ClinicGraphRAG* (Melon et al., Discover AI 2026, 6:833,
`docs/s44163-026-01492-w.pdf`), adapted from 2-D CT to WSI. A local LLM (Qwen2.5-7B-Instruct via
Ollama) turns the prediction into an evidence-grounded, safety-filtered, bilingual (EN/VI) "AI
Insight". It also answers follow-up questions and produces an "AI Screening Support Report" PDF.
The tool supports screening and education; it does not diagnose.

## Core Value

**Everything the user sees is honest.**
- The subtype comes from a model trained and evaluated on genuinely labelled data under a
  leakage-safe protocol.
- Every generated sentence cites allowlisted evidence and passes deterministic safety rules.
- If any of this is not possible, the app says so plainly instead of inventing output.

## Requirements

### Validated

<!-- Shipped in milestone v0.3 "WSI Foundation" (Phases 1–3), verified 2026-09-20..23. -->

- ✓ Local WSI discovery, metadata and Deep Zoom viewing (OpenSlide + OpenSeadragon) — Phase 1
- ✓ Tissue detection, ROI selection, deterministic MPP-aware patch grids, persisted Phase 2
  manifests — Phase 2
- ✓ Frozen-encoder feature extraction (resnet50_trunc ImageNet baseline) with a versioned,
  atomic HDF5 cache — Phase 3 (REAL-VERIFIED on CMU-1)
- ✓ Gated ABMIL training/inference, checkpoint contract 1.0, trusted model registry, patient-grouped
  single split — Phase 3 (SYNTHETIC-TESTED; real training was BLOCKED for lack of labels)
- ✓ SQLite job store + worker subprocess + JobService; the API process never imports torch —
  Phase 3
- ✓ AI Analysis panel with honest unavailable states — Phase 3

<!-- Milestone v1.0 "ClinicGraphRAG-WSI" — verified per phase. -->

- ✓ Repo hygiene: root `data/` git boundary, path-free API JSON, MPP tolerance for 20× slides with
  unchanged CMU-1 extraction ID, `PatchCountLimitError` → 422 (HYG-01..03) — Phase 4 (I+S; HYG-02 also R
  on CMU-1)
- ✓ Feasibility spikes measured on this machine (SPK-01..05): Qwen2.5-7B runtime, bge-m3 + qdrant
  `:memory:`, timm encoders (fp16), GDC direct download + J2K decode, WeasyPrint-VI; estimates ledger;
  ADR-26..31 accepted — Phase 4 (REAL-VERIFIED measurements, no product claims)

### Active

<!-- Milestone v1.0 "ClinicGraphRAG-WSI" — see REQUIREMENTS.md for IDs and ROADMAP.md for phases. -->

- [ ] Re-measure SPK-01 (swap criterion, Ollama RSS instrument) in a quiet window before Phase 13 sets
  its LLMSpec pins — ADR-29 open risk (emerged in Phase 4)
- [ ] Close the Phase 4 review warnings: nested `*/data/` ignore rules, spike sanitizer gaps (mid-string
  paths, NaN), WeasyPrint https-probe evidence, GDC stream byte caps (04-REVIEW.md WR-01..05)
- [ ] Leakage-safe CV protocol, checkpoint contract 1.1, multi-encoder bags, evaluation statistics,
  test lock, GPU lease (CV, CTR, TRN, EVL, RUN)
- [ ] TCGA-NSCLC LUAD/LUSC cohort: site-balanced, downloaded, QC'd, labelled from GDC metadata
  only (DATA)
- [ ] First real trained checkpoint (resnet baseline) registered with a model card (BAS)
- [ ] AGDPF-style dual-path encoders (ConvNeXtV2 + Swin) with read-once cohort extraction (ENC)
- [ ] Dual-path channel-attention fusion MIL and a Table-5 ablation with correct statistics (FUS)
- [ ] Attention heatmap, top-k patches and a screening-output panel with a model card (XAI)
- [ ] Allowlisted corpus, registry, evidence-quoted knowledge graph and immutable RAG index (KB, KG)
- [ ] Deterministic GraphRAG retrieval producing an EvidencePack (RET)
- [ ] Grounded Qwen2.5 generation with an EN/VI router, rule engine, repair/fallback and audit log
  (GEN, SAFE)
- [ ] Assistant jobs, GPU/CPU job lanes, status and insight/Q&A/report APIs (SVC)
- [ ] AI Insight, evidence drawer, follow-up Q&A and PDF "AI Screening Support Report" in the UI
  (UI, RPT)
- [ ] Vision held-out evaluation (test unlocked once) and a model report (EVV)
- [ ] RAG, safety, provenance, KG and systems evaluation — beyond the paper (EVR)
- [ ] Hardening, reproducible setup and final documentation (DOC)

### Out of Scope

- **Diagnosis, staging, prognosis, treatment or dosing advice.** The paper and the project are
  screening support only; safety rules enforce this.
- **A Normal / non-tumour class.** Every TCGA lung normal slide is a frozen section, so such a
  class would learn preparation type rather than tissue.
- **Pathology foundation encoders** (UNI, CONCH, Virchow, …). They are gated or licensed, and we
  report that instead of bypassing it; deferred to v2.
- **CLAM, TransMIL and other MIL architectures beyond gated ABMIL and dual-path fusion.** They are
  not part of the paper and add no value to its re-implementation.
- **A faithful re-run of AGDPF-Net on the CT dataset.** The user chose the WSI adaptation (D1);
  deferred to v2 as an optional track.
- **Hosted LLM APIs as the default.** The user chose local Qwen2.5 (D2). The provider interface
  allows adding one later.
- **Streaming unvalidated LLM text** (SSE token streaming). It would bypass the post-generation
  filters; deferred to v2, gated on the safety evaluation.
- **Qdrant server, Redis, Celery, microservices, cloud deployment.** They contradict the
  single-machine architecture and are not needed at this corpus size.
- **NCCN, ESMO, WHO/IARC, A.D.A.M. and ACS content.** Their licence terms forbid this use, which
  is recorded as `excluded` in the registry.
- **LLM-extracted knowledge-graph edges.** They cannot be validated and would break the provenance
  guarantee.
- **Fine-tuning the LLM.** It is out of scope for hardware, data and safety reasons.
- **Browser upload and dataset management UI.** Moved to milestone v2.0 (formerly "Phase 6").
- **Clinical deployment claims.** This is a research and education project, with no regulatory
  pathway.

## Context

- **Brownfield.** Phases 1–3 shipped; see `docs/phase3-report.md`, `docs/ARCHITECTURE.md` and
  `docs/DECISIONS.md` (ADR-1..24). The codebase map is in `.planning/codebase/`. The contract
  extension points are in `.planning/research/CODEBASE-INTEGRATION.md`.
- **Source paper.** `.planning/research/PAPER.md` gives the full spec, the gaps P1–P11 and the
  paper → project mapping. The paper's KG is unspecified and its RAG layer is unevaluated. We
  specify both and evaluate both.
- **Hardware** (measured 2026-09-28):
  - i5-12500H, 16 threads.
  - 15 GiB RAM, of which about 4–5 GiB is usually free.
  - RTX 3050 Laptop GPU with 4 GB (about 3.3–3.5 GiB usable).
  - 589 GB free disk; Linux, on an ntfs3 volume.
  - Ollama 0.32.4 is installed.
- **Data.** Only `data/raw/CMU-1.svs` is present locally (unlabelled). TCGA DX slides are open
  access on GDC (DR46).
- **User.** A Vietnamese student. Communicate in Vietnamese; code, config, schemas, tests and
  technical docs are in English.

## Constraints

- **Architecture:**
  - The FastAPI process never imports torch, timm, qdrant_client, weasyprint or transformers.
  - Heavy work runs only in worker subprocesses; the job store is SQLite.
  - No new services.
  - Why: responsiveness, a single-machine design, and ADR-17/21.
- **Honesty.** Every capability and number carries an honesty level. Synthetic results are never
  presented as performance. When no trained model is available, the app shows "Model unavailable —
  training/checkpoint required." Why: the core value.
- **Data governance:**
  - Labels come only from documented metadata (GDC).
  - Splits are patient- and site-grouped.
  - The test set is evaluated once.
  - Data, weights and indexes live under `data/` (git-ignored), never in `src/`.
  - APIs expose opaque IDs, never paths.
- **Weights and models:** installed explicitly, pinned by sha256 or digest, never auto-downloaded.
  Gated or licensed items are reported, never bypassed.
- **Licensing:**
  - ConvNeXtV2 weights are CC-BY-NC-4.0, so the project stays non-commercial.
  - Corpus sources follow the per-source permissions in `knowledge/sources.yaml`.
- **Hardware.** The LLM and GPU torch jobs never run at the same time, and there is no silent CPU
  fallback for an explicitly requested CUDA device.
- **Language.** Output can be English or Vietnamese. Evidence stays in its source language. Safety
  rules and fixed texts exist for both languages.

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| D1: Adapt AGDPF-Net to WSI (frozen ConvNeXtV2 + Swin → per-patch channel-attention fusion → ABMIL; Table-5 ablation; attention heatmap replaces Grad-CAM) | Faithful to the paper's vision contribution while fitting gigapixel MIL | — Pending (user, 2026-09-28) |
| D2: Qwen2.5-7B-Instruct via local Ollama, behind a provider interface | Matches the paper; local, no cost, private | — Pending (user, 2026-09-28); ADR-29 accepted-amended (user, 2026-10-11): D2 kept (q4_K_M), swap risk open until re-measured before Phase 13 |
| D3: TCGA-NSCLC LUAD vs LUSC, open-access DX slides, subset of about 150 patients | Documented labels; domain matches the paper (adenocarcinoma / squamous) | — Pending (user, 2026-09-28) |
| D4: Bilingual EN/VI output, selectable in the UI; evidence stays in its source language | Vietnamese users; evidence integrity | — Pending (user, 2026-09-28) |
| R-01: All retrieval, generation and PDF work runs in worker jobs; Q&A = job + polling; no raw token streaming | No-torch API rule; post-generation governance | — Pending |
| R-02: Kernel-flock GPU lease, Ollama unload before CUDA, gpu/cpu job lanes, priorities | 4 GB VRAM + 4.5 GB RAM cannot host both workloads | — Pending |
| R-10: Site-preserved 5-fold × 3 CV + site-disjoint test unlocked once, corrected paired t-test | TCGA site effects; small n; honest statistics | — Pending |
| R-13/R-14: Qdrant `:memory:` from our immutable index files; bge-m3 via Ollama; curated evidence-quoted KG | Keeps the paper's Qdrant with no service, no pickle and full provenance | — Pending (KG part); runtime ✓ ADR-30 accepted (user, 2026-10-11): bge-m3 on CPU + qdrant `:memory:` measured go |
| R-15: Code-owned fixed safety blocks, deterministic router, EN+VI rule engine, dynamic cite enum | Makes the paper's governance concrete and testable | — Pending |
| ADR-28: Ollama is an external, digest-pinned runtime; app and spikes never pull | User-controlled model store; reproducible pins | ✓ Accepted (user, 2026-10-11) — Phase 4 |
| ADR-31: timm 1.0.30 encoders in fp16 (bf16 fails the 0.999 cosine rule → fp32 fallback), direct GDC API download with Range resume, WeasyPrint with a data:-only fetcher in a torch-free child | Measured in SPK-03..05; GDC throughput 0.5–1.4 MB/s is far below plan and shapes Phase 6 | ✓ Accepted (user, 2026-10-11) — Phase 4 |

The full decision register is `.planning/research/SUMMARY.md` (R-01..R-24). ADRs are added to
`docs/DECISIONS.md` as phases land.

## Evolution

**After each phase transition:**
1. Move invalidated requirements to Out of Scope with the reason.
2. Move validated requirements to Validated, with the phase and honesty level.
3. Add newly emerged requirements to Active.
4. Log decisions in Key Decisions (and as ADRs in `docs/DECISIONS.md`).
5. Re-check that "What This Is" is still accurate.

**After the milestone:** do a full review of every section. Re-check Core Value, and audit Out of
Scope (especially the v2 items).

---
*Last updated: 2026-10-12 after Phase 4 (feasibility spikes & repo hygiene)*
