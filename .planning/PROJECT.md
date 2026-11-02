# wsi-cancer-subtyping — ClinicGraphRAG-WSI

## What This Is

A local, single-user web application for histopathology whole-slide images (WSI), built as a
university medical-image-processing project. Users can view WSIs and run tissue/patch processing.
They then get a lung-cancer subtype prediction (LUAD vs LUSC) from a multiple-instance-learning
model trained on real labelled TCGA slides, along with an attention heatmap. Since Phase 7 the V0
baseline (resnet50_trunc + gated ABMIL) is a real registered checkpoint: its site-preserved 5×3 CV
ROC-AUC is 0.739 (corrected 95 % CI 0.624–0.855), a model-selection estimate below the 0.85–0.93
literature context. The site-disjoint held-out test was unlocked once in Phase 16 (30 patients, 5
institutions): the deployed V4 reaches ROC-AUC 0.827 (95 % CI 0.653–0.960), a descriptive held-out
estimate that cannot rank the variants. The current milestone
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
- ✓ Training & evaluation contracts: site/patient-grouped 5×3 CV with `cv-split/1.0` and leakage
  asserts, checkpoint contract 1.1 + `build_model` factory, extraction-grouped multi-part bags (old
  IDs pinned), the paper's plateau scheduler / val-loss early stopping + `training.runner`, the
  evaluation statistics library, run manifest, content-keyed test lock, pre-registration template,
  GPU lease + Ollama unload + repo-rooted `WSI_*` paths; ADR-32..34 (CV-01..03, CTR-01..04, TRN-01,
  EVL-01..03, RUN-01) — Phase 5 (I+S; EVL-03 I; RUN-01 also R — live check with a loaded
  qwen2.5:7b-instruct-q4_K_M passed, `experiments/benchmarks/gpu_lease_live.json`)
- ✓ TCGA-NSCLC LUAD/LUSC cohort from frozen GDC DR46 metadata: 150 patients (75 + 75) from 28 sites,
  site-disjoint test (15 + 15, 5 whole institutions) and five site-preserved folds (12 + 12 each);
  150 of 150 slides MD5-verified, open in OpenSlide with MPP, QC pass; one manual-review fail
  replaced from the reserve; label CSV, selection and task YAML byte-reproducible (`verify`, cohort
  `coh_753356f030c51ef1`); `wsi_ai.privacy`, display-name redaction and the TCGA acknowledgement;
  ADR-35 (DATA-01..05; DATA-06 Partial) — Phase 6 (tooling I+S, cohort R; the manual QC review is
  AI-assisted, user-confirmed)
- ✓ First real trained checkpoint: V0 (resnet50_trunc ImageNet features + gated ABMIL) on the real
  cohort — 150 of 150 slides prepared with a 10-slide pilot; site-preserved 5×3 CV (15 units, 120
  development slides) with OOF predictions, corrected-CI ROC-AUC 0.739 [0.624, 0.855]
  (model-selection estimate; the lr 1e-4 was chosen on repeat 0, so slightly optimistic), pooled-OOF
  temperature T = 1.205 (no calibration gain reported as it came out: Brier 0.2143 → 0.2181), site and
  scanner probes and strata; refit under protocol v3 (fixed E = 39 epochs, final weights, chance-level
  guard), registered as `tcga_nsclc_v0_abmil_resnet50trunc_v1` v1.0.0 with a `model-card/1.0` saying
  "held-out test: not yet evaluated" (access count 0); real prediction shown in the AnalysisPanel
  (user-confirmed); ADR-36..38 (BAS-01 R, BAS-02 I·S·R, BAS-03 L, BAS-04 L·R) — Phase 7 (REAL-VERIFIED;
  the held-out test stays pending until Phase 16, so no held-out performance claim)
- ✓ Dual-path encoders with read-once cohort extraction: ConvNeXtV2-T and Swin-T (IN-22k, timm, 768-d,
  sha256-pinned safetensors, offline loading, CC-BY-NC licence accepted explicitly and bound to the file
  sha) next to the ResNet-50 baseline; GPU 224 preprocessing, composite multi-encoder jobs and API with
  `encoder_ids`, licence-gated weights CLI; cohort features for 150 of 150 slides (3.08 h, 0 failed,
  label-free, test lock untouched); CMU-1 and 40x TCGA benchmarks on the RTX 3050 (triple path 123.36
  patches/s on `cmu1`); ADR-39 (ENC-01..05) — Phase 8 (REAL-VERIFIED; no classification or
  feature-quality claim). The 08-REVIEW Critical and Warning findings were fixed on 2026-10-18
  (08-REVIEW-FIX.md)
- ✓ Dual-path fusion MIL and the Table-5 ablation: `dual_path_abmil` (V1–V5 in one class, V6 refused)
  with exact per-patch class contributions; checkpoint 1.1 for two encoders; multi-part inference with
  a composite inference id, served by the API, worker and AnalysisPanel; `INFERENCE_PIPELINE_VERSION`
  bumped once to 1.1.0; model card 1.1. The real ablation ran V0–V5 on identical frozen site-preserved
  folds (90/90 units, test lock untouched) and was compared with corrected repeated-CV t-tests and Holm.
  Result: H1–H3 show no detectable difference at this sample size. Model-selection estimates: V4 CV
  ROC-AUC 0.824 [0.759, 0.889], V0 0.737; detectable Δ ≈ 0.06. A descriptive patient-grouped
  sensitivity analysis gives V0 −0.029 and V4 +0.011. V1–V5 were refit under protocol v3 and registered,
  with V4 deployed by pre-registration and a frozen Phase 16 set. A user-confirmed V4 prediction in the
  app (residual 1.46e-7) is the end-to-end evidence. ADR-40..42 (FUS-01 I,S · FUS-02 I,S,R · FUS-03 L ·
  FUS-04 L,R · FUS-05 L) — Phase 9 (REAL-VERIFIED; CV estimates only, held-out test pending Phase 16)
- ✓ Explainability and screening output.
  - A torch-free heatmap core and a manifest-backed patch gallery.
  - A Screening tab with the "model-predicted subtype", the class list, the scope statement, "model
    confidence (not severity)", the model card, the non-diagnostic banner and About data. A slide switch
    never shows another slide's result.
  - Backend-served safety texts and EN/VI i18n, with VI marked UNVERIFIED.
  - Split-safe attention sanity checks; the CLI refuses unproven or mixed-provenance runs.
  - Real-slide UAT on V0 was user-approved, and the exit checklist was green.
  - ADR-43 (XAI-01 I,S,R · XAI-02 I,S,R · XAI-04 I,S,R · XAI-05 I,S · XAI-06 I,S) — Phase 10.
  - XAI-03 is deferred and Phase 10 stays open (reopened 2026-10-20 after a brief override closure):
    the success-criterion-2 tile gate is not met (see Active).
- ✓ Vision held-out evaluation and model report.
  - The site-disjoint test was unlocked once for the frozen V0–V5 set (lock access count 1, printed on
    every report, card and UI label). V4 (deployed) ROC-AUC 0.8267 (95 % CI 0.6533–0.9600), V0 0.7156
    (0.5111–0.8844); 30 patients, 5 institutions; descriptive only, wide CIs, cannot rank models.
  - Patient-cluster bootstrap CIs, Wilson intervals, calibration before and after T (T never fitted on
    the test), strata with small levels suppressed, and an honest comparison with the paper's Tables 3–5
    in `docs/vision-heldout-report.md`.
  - Attention checks with the "attention is not an explanation" caveat: randomisation at the
    pre-registered encoder_and_head level and at the attention_head level, deletion and fold stability;
    the six evaluated model cards (model-card/1.2) and the UI show them with the 95 % CI of the
    per-slide mean (gap closure 16-30..16-34, user-approved screenshots).
  - A reasoned second access can be prepared after access 1 (`--new-test-access --reason`), proven on
    synthetic worlds only; no second access of the real test exists.
  - ADR-57, ADR-58 (EVV-01 L · EVV-02 L · EVV-03 L) — Phase 16 (held-out estimate; re-verification
    passed 8/8 on 2026-10-22).
- ✓ Hardening, packaging and final documentation for the course demo.
  - Local single-user Linux target with `scripts/bootstrap.sh`, `scripts/run_demo.sh` (loopback only,
    doctor `--scope runtime` and a live test-double guard), 105 exact constraint pins and `doctor.py`.
  - Release freeze `experiments/configs/release_v1.yaml` checked by `wsi_ai.release check` (frozen tree,
    live `rcfg_`/`gcfg_`); committed-JSON hygiene, path-leak and route-id fuzz tests.
  - Docs, ADR-71..73 and the Vietnamese report `docs/v1-report.md` with checked report sources; all
    gating suites green and recorded in `docs/test-counts.json` (ruff non-gating).
  - DOC-02 I · DOC-03 I · DOC-04 I,S; DOC-01 at I only (R not reached) — Phase 18 (29/38 plans, 9
    superseded by the 2026-10-28 de-scope; verification passed 6/6, UAT 2/2 incl. the report sign-off
    and the demo rehearsal, SECURITY 102/102 closed, 2026-11-03).

### Active

<!-- Milestone v1.0 "ClinicGraphRAG-WSI" — see REQUIREMENTS.md for IDs and ROADMAP.md for phases. -->

- [ ] Re-measure SPK-01 (swap criterion, Ollama RSS instrument) in a quiet window before Phase 13 sets
  its LLMSpec pins — ADR-29 open risk (emerged in Phase 4)
- [ ] Close the Phase 4 review warnings: nested `*/data/` ignore rules, spike sanitizer gaps (mid-string
  paths, NaN), WeasyPrint https-probe evidence, GDC stream byte caps (04-REVIEW.md WR-01..05)
- [ ] Close the Phase 5 re-review warnings before Phase 7's first real-data run: argv path scrub in
  the run manifest, test-lock access recorded before evaluation, `train_mil.py` exit codes and
  orphan run dirs, patient-level overlap check in `run_training`, live-check `lease_waited_s`,
  `fitted_on` rule, browser-setup cleanup, docs accuracy (05-REVIEW.md WR-01..10; emerged in Phase 5)
- [ ] Close the Phase 6 review and security follow-ups before Phase 7 sends exception text and job
  payloads through the privacy scanner: stale runbook and `experiments/README.md` (WR-07), scanner
  path/container gaps (WR-02/03), GDC UUIDs in download CLI stdout (WR-04), file name in a registry
  log (WR-08), annotation keep-before-exclude order (WR-06), CSV formula injection (IN-01), public
  TCGA identifiers in pre-Phase-6 committed files (06-REVIEW.md; 06-SECURITY.md T-06-63..68;
  emerged in Phase 6)
- [ ] DATA-06 remainder: the PDF acknowledgement + RPT-03 (Phase 15). The About-data render shipped
  in Phase 10.
- [ ] Close the remaining Phase 7 review follow-up (non-blocking, 07-REVIEW.md): WR-03 `git_dirty` true on
  every registered card (tracked `.planning/milestone.lock`, which GSD rewrites). CR-01 was fixed in 09-16,
  WR-01 in 09-17 and WR-04 in 09-08/09-09 (emerged in Phase 7)
- [ ] Close the Phase 8 review Info findings (non-blocking, 08-REVIEW.md IN-01..09): IN-08 offline
  Hugging Face guarantee depends on import order, IN-05 legacy `encoder_id` unvalidated, IN-09 legacy
  benchmark writes a slide file name into `perf_results/`; confirm REAL-VERIFIED on the next real CMU-1
  CUDA `--multi` run after the CR-01 fix (emerged in Phase 8)
- [ ] Close the remaining Phase 9 follow-ups (09-REVIEW.md); WR-01..04 were fixed on 2026-10-19 in
  09-REVIEW-FIX.md:
  - IN-01..07 and the role-unaware `run_cv.py --check-protocol` are open.
  - Explain or accept the V0 re-run reproducibility flag (max |ΔAUROC| 0.021 > 0.02), which is recorded
    as a flag, not a gate.
  (emerged in Phase 9)
- [ ] XAI-03 (deferred by user decision on 2026-10-20; Phase 10 stays open on it). Tile p95 under heatmap
  traffic must be ≤ 1.10× idle. 10-37 measured 1.216 on cmu1 and 1.497 on dense; the frame half is MET.
  Steps:
  - Finish the `/gsd-debug` session in `.planning/debug/`.
  - Fix review WR-01 so the overview traffic in `heatmap_overhead.py` is cold again.
  - Re-measure. XAI-03 becomes Complete only if gate (a) is met on cmu1 and dense.
  (emerged in Phase 10)
- [ ] Close the Phase 10 follow-ups:
  - 10-REVIEW.md: WR-02, a slide-tagged `loadError`; WR-03, the CLI exit-code order; IN-01..06.
  - Five human checks listed in 10-VERIFICATION.md: native resize grip, outline contrast over dark
    viridis, the V4 contribution layer, the VI wording review, and the ADR-43 amendment read.
  (emerged in Phase 10)
- [ ] Allowlisted corpus, registry, evidence-quoted knowledge graph and immutable RAG index (KB, KG)
- [ ] Deterministic GraphRAG retrieval producing an EvidencePack (RET)
- [ ] Grounded Qwen2.5 generation with an EN/VI router, rule engine, repair/fallback and audit log
  (GEN, SAFE)
- [ ] Assistant jobs, GPU/CPU job lanes, status and insight/Q&A/report APIs (SVC)
- [ ] AI Insight, evidence drawer, follow-up Q&A and PDF "AI Screening Support Report" in the UI
  (UI, RPT)
- [ ] RAG, safety, provenance, KG and systems evaluation — beyond the paper (EVR)
- [ ] DOC-01 at R: real-data profiling and fixes (18-22, 18-23) and the scripted clean-checkout
  reproduction (18-15, 18-16, 18-31). Deferred by the 2026-10-28 de-scope; v1 records DOC-01 at I.
  (carried from Phase 18)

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
- **Container images, service managers, multi-user or remote access in v1.** ADR-71 fixes a local,
  single-user, loopback-only workstation target with no authentication (Phase 18).
- **The ruff lint gate and the `gold.py` U-7 fix in v1.** Plans 18-17, 18-18, 18-19 and 18-33 were
  deferred on 2026-10-28; ruff is recorded non-gating and the fix waits for v2 (ADR-72).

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
- **Data.** `data/raw/CMU-1.svs` (unlabelled) and, since Phase 6, the 150-slide TCGA-NSCLC
  cohort under `data/raw/tcga_nsclc/` (git-ignored; only the task YAML and `SHA256SUMS.v1` are
  committed). TCGA DX slides are open access on GDC (DR46).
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
| D3: TCGA-NSCLC LUAD vs LUSC, open-access DX slides, subset of about 150 patients | Documented labels; domain matches the paper (adenocarcinoma / squamous) | ✓ Realised in Phase 6 (ADR-35): 150 patients, 75 LUAD / 75 LUSC, GDC DR46; user chose the defaults at 06-18 |
| D4: Bilingual EN/VI output, selectable in the UI; evidence stays in its source language | Vietnamese users; evidence integrity | — Pending (user, 2026-09-28) |
| R-01: All retrieval, generation and PDF work runs in worker jobs; Q&A = job + polling; no raw token streaming | No-torch API rule; post-generation governance | — Pending |
| R-02: Kernel-flock GPU lease, Ollama unload before CUDA, gpu/cpu job lanes, priorities | 4 GB VRAM + 4.5 GB RAM cannot host both workloads | ✓ Lease + Ollama unload implemented (ADR-34, Phase 5) and verified live (RUN-01 R); job lanes/priorities pending (Phase 14) |
| R-10: Site-preserved 5-fold × 3 CV + site-disjoint test unlocked once, corrected paired t-test | TCGA site effects; small n; honest statistics | ✓ Protocol, test lock and corrected t-test implemented on synthetic data (ADR-33, Phase 5); real cohort built and site-disjoint (Phase 6); the single unlock is pending (Phase 15) |
| R-13/R-14: Qdrant `:memory:` from our immutable index files; bge-m3 via Ollama; curated evidence-quoted KG | Keeps the paper's Qdrant with no service, no pickle and full provenance | — Pending (KG part); runtime ✓ ADR-30 accepted (user, 2026-10-11): bge-m3 on CPU + qdrant `:memory:` measured go |
| R-15: Code-owned fixed safety blocks, deterministic router, EN+VI rule engine, dynamic cite enum | Makes the paper's governance concrete and testable | — Pending |
| ADR-28: Ollama is an external, digest-pinned runtime; app and spikes never pull | User-controlled model store; reproducible pins | ✓ Accepted (user, 2026-10-11) — Phase 4 |
| ADR-31: timm 1.0.30 encoders in fp16 (bf16 fails the 0.999 cosine rule → fp32 fallback), direct GDC API download with Range resume, WeasyPrint with a data:-only fetcher in a torch-free child | Measured in SPK-03..05; GDC throughput 0.5–1.4 MB/s is far below plan and shapes Phase 6 | ✓ Accepted (user, 2026-10-11) — Phase 4 |
| ADR-32: Checkpoint contract 1.1, `build_model` factory, extraction-grouped multi-part bags with a contract-order bag key; multi-encoder inference refused until Phase 9 | Multi-encoder fusion without re-keying Phase 3 IDs (pins 527fffca099d25b1 / feat_4f087f39734f8c14 / inf_ec4db68eb1718257) | ✓ Accepted — Phase 5 |
| ADR-33: One `make_cv_split` (SITE_CV_5X3), `cv-split/1.0` canonical bytes, `test_set_sha256`-keyed test lock, `run-manifest/1.0`, pre-registration template frozen in Phase 7 | Leakage-safe, test-once evaluation that later phases cannot bypass | ✓ Accepted — Phase 5 |
| ADR-34: GPU lease (flock + sidecar), Ollama unload without pulls, two-stage VRAM headroom, absolute-only `WSI_*` paths, shared exit codes (5 = gpu_busy) | One arbitration path for every GPU consumer; never a silent CPU fallback | ✓ Accepted — Phase 5; RUN-01 REAL-VERIFIED 2026-10-12 |
| ADR-35: TCGA-NSCLC cohort — GDC-metadata labels (`project_id` + ICD-O-3 cross-check), institution sites, within-site balanced sha256 hash-rank draw, site-disjoint test + site-preserved folds, magnification policy (`auto` → `balance`), own resumable MD5-verified downloader, QC replacement from the reserve | Leakage-safe, reproducible real cohort with no identifier in committed files | ✓ Accepted — Phase 6 |
| ADR-36: Site-preserved 5×3 CV runner (one frozen `cv_split_v1.json`, per-slide pinned extractions, locked test policy), in-place protocol freeze in `eval_protocol.yaml`, V0 lr chosen by pilot G and recorded as amendment v2 (lr 1e-4 by the tie rule) | Leakage-safe, pre-registered V0 estimate that later phases cannot bypass; the refit V0 is the Phase 16 V0 member | ✓ Accepted — Phase 7; real V0 CV ROC-AUC 0.739 [0.624, 0.855], model-selection estimate, test access 0 |
| ADR-37: Pooled-OOF temperature in checkpoint 1.1, optional calibrated `result.json` fields read through `model_confidence()` (no pipeline-version bump), one-decimal display rule, `model-card/1.0` bound to the weights sha | One calibrated-ness rule for every consumer; a card that cannot describe another checkpoint | ✓ Accepted — Phase 7; T = 1.205 fitted on 360 pooled OOF predictions; calibration did not improve Brier/ECE/NLL and the card says so |
| ADR-38: Protocol v3 refit rule — fixed E epochs (E = 39, lower median of the CV best epochs), constant lr, final weights (`restore_best` XR-03 exception), chance-level guard before registration | The v2 refit early-stopped at best epoch 2 (inner-val ROC-AUC 0.531) and was never registered; thresholds were chosen after reading those metrics and fixed before the v3 refit; any further change needs protocol v4 | ✓ Accepted — Phase 7; v3 refit passed the guard, V0 registered (07-32) |
| ADR-39: Dual-path frozen encoders — IN-22k ConvNeXtV2-T/Swin-T via timm, explicit licence acceptance, GPU 224 resize, read-once multi-encoder extraction, finalize-all-before-publish | Phase 9 fuses two 768-d embeddings on one shared patch grid for the whole cohort on a 4 GiB GPU, offline, without re-keying the ResNet-50 caches | ✓ Accepted — Phase 8; cohort 150/150 in 3.08 h; benchmarks REAL-VERIFIED |
| ADR-40: Inference pipeline 1.1.0. Adds a composite bag key, exact class contributions and stored logits; it is the single pipeline-version bump of v1.0 | Serves multi-encoder checkpoints with per-class attention contributions; stale 1.0.0 results stay readable, and Phase 14 refuses them through the R-47 fixture | ✓ Accepted — Phase 9; real V4 prediction verified (residual 1.46e-7, user-confirmed) |
| ADR-41: `dual_path_abmil` adapts AGDPF-Net to WSI MIL. V1–V5 are one class (V6 refused). It is built on an ABMIL instance-encoder hook, keeps `instance_encoder.0.*` keys unchanged, and validates both branches in the torch-free checkpoint 1.1 contract | One implementation of the paper's fusion on frozen ImageNet encoders, with no new training loop | ✓ Accepted — Phase 9; synthetic behaviour tests (branch-2 signal, LayerNorm control, chunk equivalence) |
| ADR-42: Table-5 ablation protocol. V0–V5 run on identical frozen folds and are compared with a corrected repeated-CV t-test plus Holm and a labelled paper-style column. The refit set of registered checkpoints is frozen for Phase 16 by (model_id, weights_sha256). Deployment follows pre-registration | Pairing- and fold-dependence-aware comparison under small n. The deployed model is chosen before the results | ✓ Accepted — Phase 9; H1–H3 no detectable difference; V4 deployed by pre-registration |
| ADR-43: A server-rendered 1 px/cell heatmap PNG is drawn into the overlay canvas, with keyed DOM overlays and an `update-viewport` redraw. The 10-39 amendment moves overview and patch reads to a bounded reader-handle pool off the tile lock, makes `max_size` an upper bound snapped to 256/512/1024/2048, and puts the post-snap values into the ETag params | The heatmap must not cost frame time or tile latency, and must not depend on a client-side colour pipeline | ⚠ Accepted with a gap — Phase 10. Frame half MET; tile half NOT MET (1.216/1.497 vs 1.10); XAI-03 deferred; Phase 10 open |
| ADR-57: Single held-out unlock with a frozen access set, an idempotent lock, versioned reruns and CPU evaluation through the app predictor; gap-closure amendment (16-35, 16-36): a reasoned second access is prepared read-only with `--new-test-access --reason` and refused for an already-accessed set | The only unbiased estimate must come from one access after every variant is frozen, and any later access must be visible as access #2 | ✓ Accepted (Phase 16; one real access, lock count 1; the second-access path is proven on synthetic worlds only) |
| ADR-58: Model card 1.2 held-out block; descriptive-only test comparisons; T never fitted on the test; pseudonymous patient keys; gap-closure amendment (16-30..16-33): the attention block names the randomisation level and carries the attention_uv rho, `held_out_roc_auc` is typed | A 30-patient test cannot rank models, and the card and UI must label each attention interval as what it is | ✓ Accepted (Phase 16; six cards re-applied with user approval, no test access) |
| ADR-71: v1 packaging target — local single-user Linux workstation, one Python 3.12 venv, `bootstrap.sh` with 105 exact constraints, `run_demo.sh` gated by the doctor and a live test-double check, loopback only, no auth, no container | A course demo for one user with the data on local disk; anything multi-user or networked needs new work | ✓ Accepted — Phase 18 (not reproduced from a clean clone in v1) |
| ADR-72: Post-evaluation release freeze — non-semantic changes allowed, semantic ones need U-7 approval; `release_v1.yaml` and `wsi_ai.release check` (frozen-tree hash, live `rcfg_`/`gcfg_`) | Reported numbers must keep describing the shipped system while Phase 18 still edits the repository | ✓ Accepted — Phase 18; release check exit 0 on 5e786ea |
| ADR-73: Re-derived CV split files accepted only through a recomputed byte-for-byte equivalence proof; test pins follow the run configs | The 2026-10-25 data loss changed extraction ids, not membership; tests must keep naming the evaluated splits without trusting an unverified record | ✓ Accepted — Phase 18 gap closure (18-35); frozen tree unchanged |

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
*Last updated: 2026-11-03 after Phase 18 (hardening, packaging and final documentation)*
