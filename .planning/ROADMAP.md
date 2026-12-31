# Roadmap: wsi-cancer-subtyping

## Overview

Milestone v0.3 delivered a working WSI viewer, tissue and patch processing, and an ABMIL
feature/inference pipeline. That pipeline has no real labels behind it yet. Milestone v1.0 turns it
into a complete application that re-implements the ClinicGraphRAG paper
(`docs/s44163-026-01492-w.pdf`) on WSIs.

The milestone runs in five stages:

1. De-risk the hardware and toolchain with spikes (Phase 4), then harden the training and
   evaluation contracts (Phase 5).

2. Acquire a site-balanced TCGA-NSCLC cohort (Phase 6) and get the first real checkpoint
   (Phase 7).

3. Add the paper's dual-path vision model with a correct ablation, and add explainability UI
   (Phases 8–10).

4. In parallel, build the allowlisted knowledge base, knowledge graph and GraphRAG retrieval
   (Phases 11–12). Then add grounded, safety-governed Qwen2.5 generation and wire it into the app
   as insights, follow-up Q&A and a PDF report (Phases 13–15).

5. Finish with the evaluations the paper did not do, and harden the result (Phases 16–18).

Every phase states its honesty-level target. Nothing synthetic is ever reported as performance.

## Milestones

- ✅ **v0.3 WSI Foundation** — Phases 1–3 (shipped 2026-09-23, commit `8b2dd35`)
- 🚧 **v1.0 ClinicGraphRAG-WSI** — Phases 4–18 (planned 2026-09-28)
- 🚧 **v1.1 Pathology encoder & context MIL** — Phases 19–20 (opened 2026-11-12; working plan `.planning/PHASES-19-20-PLAN.vi.md`; post-release research, the v1 release stays frozen per ADR-72)
- 📋 **v2.0 Data Management & Extensions** — deferred (see REQUIREMENTS.md v2)

## Phases

**Phase Numbering:**

- Integer phases (4, 5, …): planned milestone work. Numbering continues from v0.3.
- Decimal phases (e.g. 6.1): urgent insertions (marked INSERTED).

<details>
<summary>✅ v0.3 WSI Foundation (Phases 1–3) — SHIPPED 2026-09-23</summary>

- [x] **Phase 1: WSI Viewer** — OpenSlide + Deep Zoom + OpenSeadragon, metadata, caching
  (`02efb84`)

- [x] **Phase 2: WSI Image Processing** — tissue detection, ROI, MPP-aware patch manifests
  (`e4dc50d`)

- [x] **Phase 3: Feature Extraction, MIL & Inference** — frozen encoder cache, ABMIL, registry,
  worker jobs, AnalysisPanel (`8b2dd35`). Real-data training was BLOCKED; Phase 7 resolves it.

Details: `docs/PLAN.md`, `docs/phase1-viewer.md`, `docs/phase2-report.md`, `docs/phase3-report.md`.
The former "Phase 4 Visualization & Evaluation" and "Phase 5 Performance & Packaging" are absorbed
into Phases 10, 16, 17 and 18 below. The former "Phase 6 Data Management" moved to v2.0.

</details>

### 🚧 v1.0 ClinicGraphRAG-WSI

**Milestone goal:** A user opens a TCGA lung slide and sees the following:

- a real, calibrated LUAD/LUSC prediction from the paper's dual-path fusion model, trained under a
  leakage-safe site-preserved protocol;

- an attention heatmap with its top patches;
- a bilingual "AI Insight — what typically happens next" in which every sentence cites allowlisted
  evidence;

- safe answers to follow-up questions;
- a downloadable "AI Screening Support Report".

Everything carries honesty labels and has been evaluated beyond what the paper measured.

**Parallel tracks.** Numeric order is a valid execution order. After Phase 5, two tracks can run in
parallel:

| Track | Phases |
|---|---|
| **A — Vision** | 6 → 7 → 8 → 9 → 16. Phase 10 may start on synthetic data after Phase 5 + 06-01 and must finish after 07-03; Phase 16 needs 10-03. |
| **B — Knowledge & LLM** | 11 → 12 → 13 → 14 → 15 → 17. Phase 11 can start once 05-04 has landed (paths module, R-42). |

**Cross-track gates (hard, from the 2026-09-29 contract reconciliation, R-41..R-51):**

- 13 needs 07-03 (confidence helpers) and 10-01 (safety texts v0); 14 needs 10-01/10-03 and 11-04/12-02.
- **Real-data integration** of Track B (persisting trained-model insights, answers and reports; live runs with the
  trained model) waits for 09-02 (`INFERENCE_PIPELINE_VERSION` 1.1.0, R-47). Synthetic development does not.

- 08-03's cohort run needs 07-01/07-02; 16 needs 10-03; the Phase 17 held-out campaigns (17-41..17-48) needed a TRAINED-ON-REAL
  model; they are DEFERRED since the 2026-10-28 de-scope, and 17-04 is now the dev-only Phase 17 closure.

The cohort download in Phase 6 takes hours, which makes it a natural time to work on Phase 11.

- [x] **Phase 4: Feasibility spikes & repo hygiene** — measure LLM, embedder, encoder, GDC and PDF (completed 2026-10-12)
  feasibility on this machine; fix `.gitignore` and the MPP tolerance

- [x] **Phase 5: Training & evaluation contracts** — site/patient k-fold CV, checkpoint 1.1, (completed 2026-10-12)
  multi-part bags, trainer scheduler, statistics library, test lock, GPU lease

- [x] **Phase 6: TCGA-NSCLC cohort acquisition & QC** — GDC metadata builder, site-balanced (completed 2026-10-15)
  selection, resumable downloader, QC, labels and task config

- [x] **Phase 7: Baseline MIL on real data** — resnet features for the cohort, site-preserved CV, (completed 2026-10-17)
  calibration, bias checks, first real registered checkpoint

- [x] **Phase 8: Dual-path encoders & cohort features** — ConvNeXtV2 + Swin specs, weights, and (completed 2026-10-18)
  read-once multi-encoder extraction for the cohort

- [x] **Phase 9: AGDPF-WSI fusion & Table-5 ablation** — `dual_path_abmil`, multi-encoder (completed 2026-10-19)
  inference, ablation V0–V5 with corrected statistics, deployed V4

- [ ] **Phase 10: Explainability & screening output UI** — heatmap overlay, top-k gallery, screening (39/39 plans executed; reopened 2026-10-20, XAI-03 deferred)
  tab, model card, i18n scaffolding

- [ ] **Phase 11: Knowledge base, corpus & KG** — allowlisted registry, fetch/pin, normalise, (32/32 plans executed; verification pending)
  chunk, evidence-quoted KG, immutable RAG index

- [ ] **Phase 12: GraphRAG retrieval** — deterministic query formulation, Qdrant `:memory:`, KG (12/12 plans executed 2026-10-22; verification pending, deferred to another model)
  expansion + RRF, provenance checks, EvidencePack, gold set

- [ ] **Phase 13: Grounded generation & safety engine** — Ollama provider, grounded input, prompts,
  router, EN/VI rule engine, repair/fallback, renderer, audit (executed 2026-10-23, 10/10; 13-10
  prompts-1.1.0 tuning: `-m ollama` suite 5 passed, EN smokes 3/3 + 3/3 over the 2-of-3 threshold,
  VI clean, so GEN-01 R is met and closed (ADR-62); verification deferred to another model per user
  choice)

- [ ] **Phase 14: Assistant service integration** — job kinds and lanes, GPU arbitration with
  Ollama, status and insight/Q&A APIs, assistant store (executed 2026-10-22, 3/3; I+S; 14-01 live R
  closed 2026-10-23 REAL-VERIFIED, 14-03 Task 5 run live 2026-10-23: status cold-then-warm passed,
  E2E honest fallback with cites unmet, yield skipped, no live JSON, R parts open; SVC-02/03/06 R
  deferred, SVC-05 open on the .env confirmation)

- [ ] **Phase 15: AI Insight, Q&A & PDF report UI** — answer renderer, evidence drawer, follow-up (3/3 plans executed at I+S; held open on the UI-05 VI review and the R rows)
  chat, "AI Screening Support Report", E2E and a11y, VI review

- [x] **Phase 16: Vision held-out evaluation** — unlock the test once for all frozen variants, CIs, (completed 2026-10-22)
  calibration, strata, attention checks, model report

- [ ] **Phase 17: RAG, safety & systems evaluation** — retrieval/grounding/citation/safety/ (closed dev-only 2026-10-29: 40/48 plans; Waves 1-13 complete; held-out 17-41..17-48 DEFERRED 2026-10-28 (user de-scope); verification pending)
  provenance/KG/latency evaluation (beyond the paper)

- [x] **Phase 18: Hardening, packaging & final documentation** — profiling, reproducible setup, (executed: 29/38 plans; Waves 1-16 done 2026-10-22/23/29; 9 deferred 2026-10-28; verification gaps_found 2026-10-29, gap plans 18-35..18-38 done 2026-10-29/30; re-verified 6/6, verification passed; 18-UAT 2/2 and 18-SECURITY 102/102 closed 2026-11-03) (completed 2026-11-03)
  docs and ADRs, final Vietnamese report, demo

- [ ] **Phase 19: Pathology encoder & shared context-MIL base** — Phikon-v2 encoder spec and
  Kaggle feature extraction for the 120 dev slides, the shared `context_mil` contract (ADR-74),
  coordinate plumbing, `ContextMIL` + contract suite, P1/P1-cls baselines, pre-registration (ADR-75)

- [ ] **Phase 20: TransMIL vs MambaMIL** — TransMIL mixer (TV3) ∥ Hilbert-ordered Bi-Mamba mixer
  (Hung), CV 5×3 on Kaggle, one joint comparison, per-class heatmaps in the UI, ADR-77/78

## Phase Details

### Phase 4: Feasibility spikes & repo hygiene

**Goal**: Turn every hardware and toolchain unknown that could change the design into measured facts on this machine, and fix the two pre-existing defects that would corrupt later phases (git leakage of `data/`, and 20× slides being rejected by `target_mpp`).
**Depends on**: Nothing (first phase of v1.0)
**Requirements**: HYG-01, HYG-02, HYG-03, SPK-01, SPK-02, SPK-03, SPK-04, SPK-05
**Honesty target**: HYG → I+S (HYG-02 also R on CMU-1); SPK → R (measurements only; no product
claims)
**User actions**:

- `ollama pull qwen2.5:7b-instruct-q4_K_M` and `ollama pull bge-m3:567m` (≈ 6 GB);
- approve installing `timm`, `qdrant-client` and `weasyprint` into the venv;
- allow downloading 2 TCGA slides (≈ 1–2 GB).

**Success Criteria** (what must be TRUE):

  1. `git ls-files data/` lists only README files. A slide with MPP 0.5023 extracts patches in
     `target_mpp=0.5` mode with its actual MPP recorded, and CMU-1's existing extraction ID is
     unchanged.

  2. `experiments/benchmarks/llm_runtime.json` reports the measured Qwen2.5-7B TTFT, decode and
     prefill tok/s, VRAM split, RSS, enum-constrained JSON validity, determinism and unload
     recovery. An ADR records a go or fallback decision.

  3. The measured embedder, qdrant `:memory:`, timm encoder, GDC download and WeasyPrint-VI numbers
     are recorded in `experiments/benchmarks/*.json`. Every downstream estimate marked E in
     SUMMARY.md either has a measurement or is explicitly left for a later pilot.

  4. All existing suites stay green (wsi_ai 207, backend 88, experiments 4, vitest 16,
     Playwright 1), with new tests added.
**Plans**: 4/4 plans executed

Plans:

- [x] 04-01: Repo hygiene — `.gitignore` (`data/*`), the `lib/` rule scope, the `output_dir` leak,
  a data-listing test

- [x] 04-02: MPP tolerance and candidate-cap error in patch extraction, with regression tests
  pinning the existing IDs

- [x] 04-03: LLM + embedder + qdrant spikes (SPK-01, SPK-02) → benchmark JSON + ADR draft
- [x] 04-04: Encoder, GDC and PDF spikes (SPK-03, SPK-04, SPK-05) → benchmark JSON

### Phase 5: Training & evaluation contracts

**Goal**: Build every data-independent contract that real training and evaluation need, and prove each one on synthetic fixtures: leakage-safe site/patient-grouped CV with repeats and a test lock; a multi-encoder checkpoint contract (1.1) with an architecture factory; aligned multi-part bags; the paper's scheduler/early-stopping configuration; the full statistics library; the GPU lease.
**Depends on**: Phase 4
**Requirements**: CV-01, CV-02, CV-03, CTR-01, CTR-02, CTR-03, CTR-04, TRN-01, EVL-01, EVL-02,
EVL-03, RUN-01
**Honesty target**: I+S (RUN-01 also R with a live Ollama model)
**Success Criteria** (what must be TRUE):

  1. A synthetic cohort with sites produces a `cv_split.json` of 5 folds × 3 repeats plus a test
     set, with zero patient or site leakage (asserted) and a warning when a fold would miss a
     class.

  2. A 1.0 checkpoint and a 1.1 multi-encoder checkpoint both load through the factory. Old IDs
     are unchanged: `527fffca099d25b1`, `feat_4f087f39734f8c14`, and single-encoder inference IDs.

  3. The trainer runs with ReduceLROnPlateau and val-loss early stopping on a synthetic two-part
     bag dataset. Every statistics function matches its hand-computed or reference value, and
     undefined cases return `None` with a reason.

  4. A second test-set access with a new checkpoint is refused without `--new-test-access
     --reason`. A GPU worker job started while an Ollama model is loaded unloads it, or fails with
     `gpu_busy`, and never falls back to CPU silently.
**Plans**: 17/17 plans executed (fine granularity; the four CONTEXT plans split by context budget — IDs 05-01..05-04
keep their CONTEXT identity, 05-04 alone creates `runtime/paths.py`)

Plans (wave in brackets):

- [x] 05-05-PLAN.md [1] — labels: first-class `site_id`/`fold`, `GroupingStrategy.SITE`, `patient_key`,
  `TaskConfig.to_dict()` extra, `public_task_dict`; the make_split pin (CV-02)

- [x] 05-01-PLAN.md [2] — `CVConfig` / `SITE_CV_5X3` / `make_cv_split`, `site_preserved_kfold`, leakage and
  coverage asserts, canonical `cv_split.json` (CV-01, CV-03; XR-02)

- [x] 05-06-PLAN.md [1] — regression pins, `build_model` factory, checkpoint contract 1.1 (CTR-01, CTR-03)
- [x] 05-02-PLAN.md [2] — multi-part bags grouped by extraction, `check_features_compatibility`,
  `bag_feature_key`, multi-encoder inference guard (CTR-02..04)

- [x] 05-04-PLAN.md [1] — `wsi_ai/runtime/paths.py` (sole creator), test isolation, backend × CLI × worker
  parity matrix, `runtime/filelock.py` (RUN-01; XR-08)

- [x] 05-12-PLAN.md [1] — metric additions + calibration / temperature scaling (EVL-01)
- [x] 05-13-PLAN.md [1] — statistics (corrected t, Holm, permutation, McNemar, cluster bootstrap) + Wilson (EVL-01)
- [x] 05-07-PLAN.md [2] — trainer: ReduceLROnPlateau, val-loss selection, grad accumulation, logits (TRN-01)
- [x] 05-09-PLAN.md [2] — `GpuLease`, Ollama unload, nvidia-smi headroom, `FakeOllama` (RUN-01)
- [x] 05-14-PLAN.md [2] — `eval_protocol.yaml` template + validator, `run_manifest.json` writer (EVL-02, EVL-03)
- [x] 05-08-PLAN.md [3] — `run_training` seam, `TrainingContext` base, paper-defaults YAML (TRN-01; XR-03)
- [x] 05-10-PLAN.md [3] — post-init headroom, `gpu_session`, worker lease wiring + jobs-dir guard (RUN-01)
- [x] 05-15-PLAN.md [3] — content-keyed held-out `TestLock` + status CLI (EVL-02; XR-01)
- [x] 05-03-PLAN.md [4] — `train_mil.py` on the contracts: lease, test gate, run manifest, exit codes (TRN-01; XR-12)
- [x] 05-11-PLAN.md [4] — lease wiring for `prepare_features` / benchmark + `gpu_lease_live_check.py` (RUN-01; R-43)
- [x] 05-16-PLAN.md [5] — user-approved RUN-01 live check → `gpu_lease_live.json` (RUN-01 R)
- [x] 05-17-PLAN.md [6] — docs, three ADRs, measured test counts, traceability at achieved levels

Consumer plan-ID map: "05-04" in later contexts means paths/filelock/isolation only; GpuLease/unload → 05-09,
gpu_session/worker wiring → 05-10, stats/Wilson → 05-13, calibration → 05-12, run manifest/protocol → 05-14,
test lock → 05-15. Track B's early start for Phase 11 needs 05-04, 05-09 and 05-10.

### Phase 6: TCGA-NSCLC cohort acquisition & QC

**Goal**: A reproducible, documented, site-balanced TCGA-NSCLC LUAD-vs-LUSC cohort (default 150 patients) is on local disk, MD5-verified and quality-checked. It has a label CSV and a task config derived **only** from frozen GDC DR46 metadata, a site-disjoint test set and site-preserved folds.
**Depends on**: Phase 4 (MPP tolerance, GDC spike), Phase 5 (site/fold CSV columns)
**Requirements**: DATA-01, DATA-02, DATA-03, DATA-04, DATA-05, DATA-06
**Honesty target**: I+S for the tooling; R once the slides are downloaded and QC'd
**User actions**:

- decide Q-A (150 or 100 patients), Q-B (magnification policy) and Q-G (commit the manifest?);
- run the downloader (≈ 127 GB; hours; resumable);
- review the QC contact sheet.

**Success Criteria** (what must be TRUE):

  1. Rerunning the builder on the frozen metadata reproduces `selection_v1.csv` and the label CSV
     byte for byte (sha256 recorded). Every exclusion carries a reason code.

  2. Every selected slide is present under `data/raw/tcga_nsclc/slides/…` with a verified MD5, opens
     in OpenSlide, and has MPP metadata. QC failures were replaced from the reserve list and
     logged.

  3. The label CSV and task config load through the existing `load_task_config` and
     `load_labeled_dataset`. The test set and folds are institution-disjoint and class-balanced,
     as asserted by the builder.

  4. The scanner × class and magnification × class tables exist, and the magnification policy is
     recorded. The TCGA acknowledgement is present in the docs.
**Plans**: 22/22 plans executed (fine granularity; the three CONTEXT plans split by context budget and by checkpoint — 06-01..06-03
keep their most-cited identity; 06-16, 06-18, 06-21 and 06-22 are the real-data plans with user checkpoints)

Plans (wave in brackets):

- [x] 06-01-PLAN.md [1] — `wsi_ai.privacy` core patterns + scanner, `tcga_nsclc` acknowledgement texts, datasets skeleton +
  shared exit-code table, D-49 display-name redaction, all-GET-routes privacy scan (DATA-06)

- [x] 06-04-PLAN.md [1] — synthetic GDC fixture generator + stdlib fake GDC server (Range/416/faults), experiments sys.path (DATA-01/03/04 test doubles)
- [x] 06-05-PLAN.md [2] — R-43 committed-JSON profile, `artifact_ref`, shape fixture, XR-09 acceptance tests, spikelib parity (DATA-06)
- [x] 06-06-PLAN.md [2] — `GdcClient` + metadata snapshot + httpx dependency, institution normalisation / `site_id` (DATA-01)
- [x] 06-07-PLAN.md [2] — `tcga_nsclc` constants, Reason, SelectionConfig, PATCH_DEFINITION, annotation classifier, safe identities +
  `ensure_within`, canonical writers, `public_dataset_summary` (DATA-01, DATA-06)

- [x] 06-08-PLAN.md [3] — `build_frame`: label rule, exclusions, annotations (fail-closed), one slide per patient, frame (DATA-01)
- [x] 06-09-PLAN.md [3] — `tiff_header` bounded IFD walk, Aperio parser, the one magnification classifier, synthetic Aperio TIFFs (DATA-03)
- [x] 06-02-PLAN.md [3] — downloader engine: Range resume, MD5, atomic publish, sidecars, disk guard, JSONL, concurrency (DATA-04)
- [x] 06-10-PLAN.md [4] — draw: header stage, hash-rank allocation, reserve, site-disjoint test, fold column, invariants, mag policy (DATA-02, DATA-03)
- [x] 06-03-PLAN.md [4] — slide QC core: OpenSlide properties, tissue estimate, failure codes, `slides_qc.csv` (DATA-05)
- [x] 06-11-PLAN.md [5] — `cohort_io` freeze writer/loader, rendering, task YAML, checksums, guards, verify, loader acceptance (DATA-01, DATA-02)
- [x] 06-12-PLAN.md [5] — blinded contact sheet, manual-review template, confounder tables (DATA-05)
- [x] 06-13-PLAN.md [6] — `build_selection.py freeze|frame|draw|verify` + exit codes, paths, ignore rules (DATA-01, DATA-02)
- [x] 06-14-PLAN.md [7] — remote header probe + `probe_headers.py run|finalize` (DATA-03)
- [x] 06-15-PLAN.md [7] — reserve replacement, failure intake, `draw --qc-failures` (DATA-05, DATA-02)
- [x] 06-16-PLAN.md [7] — REAL: GDC freeze + frame, annotation/alias reconciliation, user sign-off (DATA-01)
- [x] 06-17-PLAN.md [7] — `download.py fetch|status|prune`, quarantine, registry discovery tests (DATA-04)
- [x] 06-18-PLAN.md [8] — REAL: header probe, Q-A/Q-B/Q-G decision, real draw + verify, commit YAML + SHA256SUMS.v1 (DATA-02, DATA-03)
- [x] 06-19-PLAN.md [8] — `qc_slides.py run|add-failure|finalize` + end-to-end replacement loop (DATA-05)
- [x] 06-20-PLAN.md [9] — README acknowledgement, runbook, ADR, architecture/TODO/AGENTS, docs tests (DATA-06)
- [x] 06-21-PLAN.md [10] — REAL: 2-slide pilot (measured MB/s), user's full download, prune, automatic QC loop (DATA-04, DATA-05)
- [x] 06-22-PLAN.md [11] — REAL: manual review, finalize complete, final verify + loader acceptance, honest traceability (DATA-01..06)

Consumer plan-ID map (later contexts cite the three CONTEXT plans): "06-01" = `wsi_ai.privacy` core (`scan_public_payload`, patterns),
the `tcga_nsclc.TCGA_ACKNOWLEDGEMENT` / `GDC_CITATION` / attribution texts and the D-49/D-50 redaction — all in 06-01 (Phase 10's
hard dependency); the R-43 committed profile (`scan_committed_json`, `assert_committed_json_clean`, `artifact_ref`, shape fixture) → 06-05;
`public_dataset_summary`, `PATCH_DEFINITION`, `PREPARE_FAILURE_REASONS` → 06-07; label CSV / task YAML tooling → 06-11/06-13 (real files
06-18, final 06-22). "06-02" (`download.py`) = engine 06-02, CLI 06-17, real downloads 06-21. "06-03" (QC, `qc_slides.py add-failure`,
`qc_final_v1.json`) = QC core 06-03, contact sheet/confounders 06-12, replacement 06-15, `qc_slides.py` incl. `add-failure` 06-19;
"real QC complete" (`qc_final_v1.json` complete) = 06-22.

### Phase 7: Baseline MIL on real data (first real checkpoint)

**Goal**: The existing resnet50_trunc + gated ABMIL pipeline is trained and evaluated on the real cohort under the pre-registered site-preserved CV protocol. The model is calibrated, bias-checked, refit and registered, so the app shows a genuine prediction for a TCGA slide. This clears the v0.3 blocker.
**Depends on**: Phase 5, Phase 6
**Requirements**: BAS-01, BAS-02, BAS-03, BAS-04
**Honesty target**: L (CV estimate, labelled as the model-selection estimate); the test set stays
locked
**Success Criteria** (what must be TRUE):

  1. Every cohort slide has a Phase 2 manifest and a resnet feature cache. A 10-slide pilot report
     gives measured patches/slide, read-wait share and throughput.

  2. `experiments/runs/<run>/` contains site-preserved 5 × 3 CV results for V0: per-fold reports,
     OOF predictions, CIs, calibration before and after temperature scaling, a site probe and
     scanner/magnification strata, with a `run_manifest.json`.

  3. The registered V0 checkpoint (contract 1.1 with calibration) shows a real prediction in the
     AnalysisPanel for a TCGA slide. Its model card says "held-out test: not yet evaluated".
**Plans**: 32/32 plans executed (23 original plans in 8 waves + 9 gap-closure plans 07-24..07-32 from 07-VERIFICATION.md GAP-1..GAP-6, waves 1-11; 07-23 revised in place) (fine granularity; the three CONTEXT plans split by context budget and by
checkpoint, as in Phase 6 — the most-cited identities are kept: 07-01 = the pinned extraction registry
(cohort_extractions_v1.json), 07-02 = the frozen split, 07-03 = the "07-03 code tasks" gate of Phases 10 and 13
(model card, `model_confidence`, `format_confidence_percent` + case file). 07-01, 07-02, 07-14, 07-21 and 07-22 are
real-data plans with user checkpoints and run in the main checkout)

Plans (wave in brackets):

- [x] 07-16-PLAN.md [1] — seam hardening: patient-level set check (05 WR-05), divergence error (WR-02), `run_training(calibration=)` (C-04), train_mil deny-by-default (D-03(d)) + granted-access record (WR-03) (BAS-02, BAS-04)
- [x] 07-19-PLAN.md [1] — test isolation of processed/models dirs (C-06), protocol-template fixture before the freeze (C-02), total argv scrub (05 WR-01) (BAS-02)
- [x] 07-05-PLAN.md [1] — privacy scanner fail-closed walker + path shapes, download.py slide_ids, registry log (06 WR-02/03/04/08) (BAS-01)
- [x] 07-04-PLAN.md [1] — `cohort_batch`: pilot selection, failure codes/routes, redaction, aggregates, worker-trial rule, pilot benchmark builder, registry writer (BAS-01)
- [x] 07-03-PLAN.md [1] — calibrated `result.json` fields, `model_confidence`, `format_confidence_percent` + shared case file, `model_card.py` (BAS-04; Phase 10/13 gate)
- [x] 07-06-PLAN.md [1] — `cv_analysis`: OOF, corrected CIs, pooled bootstrap, pooled/cross-fitted temperature, run-dir leak scan (BAS-03, BAS-02)
- [x] 07-07-PLAN.md [1] — `bias`: acquisition metadata, site/scanner probes, confounder baselines, strata (BAS-03)
- [x] 07-08-PLAN.md [2] — `cv_freeze` + `freeze_cv_split.py` (one `make_cv_split` call, Phase 5 I/O, `--verify`) + shared site-cohort fixtures (BAS-02)
- [x] 07-09-PLAN.md [2] — `prepare_features.py` D-05..D-10 rework (lease order, codes, pilot, worker trial, registry) + benchmark envelope (C-03) (BAS-01)
- [x] 07-10-PLAN.md [2] — `CVContext`/`run_cv_unit` over Phase 5 `run_training`; protocol v1 freeze, lr rule, amendment v2 functions (BAS-02)
- [x] 07-11-PLAN.md [2] — backend card summary + calibration passthrough; skip-guarded `test_phase7_real_tcga.py` (BAS-04)
- [x] 07-12-PLAN.md [3] — AnalysisPanel: model-confidence heading, calibration tags, scope line, model-card line (BAS-04)
- [x] 07-13-PLAN.md [3] — `run_cv.py` CV mode, `cv_common.py`, V0 config, lock-key preflight, exit codes 1-6, resume (BAS-02)
- [x] 07-14-PLAN.md [3] — REAL: approved 10-slide pilot, worker trial, committed pilot JSON, Key numbers (BAS-01)
- [x] 07-01-PLAN.md [4] — REAL: approved full 150-slide preparation, failure routing via the Phase 6 loop, pinned registry (BAS-01)
- [x] 07-15-PLAN.md [4] — `analyze_cv.py` + REPORT.md renderer + torch-free import test (BAS-03)
- [x] 07-02-PLAN.md [5] — REAL: protocol v1 freeze (user decision), split freeze + `--verify`, sha pinned and committed (BAS-02)
- [x] 07-17-PLAN.md [5] — `run_cv.py --pilot-g` / `--record-pilot-g`, reproducibility check, analysis call (BAS-02)
- [x] 07-18-PLAN.md [5] — `run_refit` + `refit_model.py` + `register_model.py` model card, exits 7/8 (BAS-04)
- [x] 07-20-PLAN.md [6] — docs: runbook, shared exit-code table, architecture, two ADRs (BAS-02, BAS-04)
- [x] 07-21-PLAN.md [6] — REAL: pilot G → amendment v2 (user commit) → V0 site-preserved 5×3 CV + analysis (BAS-02, BAS-03)
- [x] 07-22-PLAN.md [7] — REAL: approved refit + permanent registration, real backend test, app check (BAS-04) — HALTED 2026-10-16 after the refit (early-stopped at best epoch 2, essentially untrained); nothing registered; remainder superseded by 07-32 (halted SUMMARY kept as written)
- [x] 07-23-PLAN.md [11] — results docs (Vietnamese report, TODO, AGENTS counts, traceability), phase exit checks with the recorded XR-03 exception (commit subjects + trainer.py diff), protocol-v3 notes for Phases 9/16 and 07-CONTEXT D-28/D-29 (BAS-01..04); BAS-04 and the Phase 3 blockers close only in branch A of the 07-32 Outcome block (registered, real test 1 passed, app check confirmed) — revised in place for gap closure, depends on 07-32

Gap closure (2026-10-16, from 07-VERIFICATION.md; user decision for GAP-1: fixed E = median CV best epoch, final weights, protocol v3):

- [x] 07-24-PLAN.md [1] — GAP-1: `TrainingConfig.restore_best` opt-in (default True), the one recorded XR-03 exception (BAS-04)
- [x] 07-25-PLAN.md [3] — GAP-1/2: torch-free `refit_rule.py` (lower-median E, overrides, chance-level guard) + protocol v3 functions (record, chain check, v3-aware shared-hparams check) (BAS-04)
- [x] 07-26-PLAN.md [4] — GAP-3/4: model card — CR-01 held-out accounting, at-bound T (WR-02), contract-derived architecture/variant (WR-06), qualified calibration and refit-rule wording (BAS-04)
- [x] 07-27-PLAN.md [6] — GAP-1/3: CLIs accept and chain-verify v3, `run_cv.py --record-refit-rule`, `cv_best_epochs`, exit 9 constant, CR-01 for CV runs (BAS-02, BAS-04)
- [x] 07-28-PLAN.md [7] — GAP-1/2/3/4: `run_refit` + `refit_model.py` under v3 (fixed E, final weights, guard, exit 9, CR-01 ordering, WR-02, WR-05) (BAS-04)
- [x] 07-29-PLAN.md [8] — GAP-2/3/4: `register_model.py` refuses uninformative / pre-v3 / accessed / at-bound checkpoints, `--dry-run`; exit-code table 0-9, runbook, architecture (BAS-04)
- [x] 07-30-PLAN.md [5] — GAP-4: AnalysisPanel D-37 display strings from the backend (WR-07), crash guard and no-card line (WR-08) (BAS-04)
- [x] 07-31-PLAN.md [9] — REAL: guard back-test + E = 39, protocol v3 + ADR-38 as ONE user-approved commit (BAS-04)
- [x] 07-32-PLAN.md [10] — REAL: v3 refit → guard → dry-run card → user-approved permanent registration → real backend test → blocking user app check, reply recorded verbatim in the Outcome block 07-23 reads (BAS-04, GAP-5); no depends_on edge to the halted 07-22 (#2830)

### Phase 8: Dual-path encoders & cohort features

**Goal**: The paper's two frozen branches, ConvNeXtV2-T (IN-22k) and Swin-T (IN-22k→1k), are first-class encoders. They are installed explicitly with licence acceptance and loaded offline. Their cached 768-d features exist for every cohort slide, produced by read-once multi-encoder extraction whose throughput and VRAM are measured.
**Depends on**: Phase 4 (timm spike), Phase 5 (contracts), Phase 6 (cohort); Phase 7 07-01 registry + 07-02 split freeze for the real-data run in 08-03 only (CMU-1/synthetic work in 08-01/08-02 can start earlier)
**Requirements**: ENC-01, ENC-02, ENC-03, ENC-04, ENC-05
**Honesty target**: I+S; R on CMU-1, one TCGA slide and the full cohort
**User actions**:

- confirm Q-C (non-commercial use, CC-BY-NC ConvNeXtV2 weights);
- run the weights CLI with `--accept-license`;
- run the overnight cohort extraction (≈ 3–4 h).

**Success Criteria** (what must be TRUE):

  1. `weights status` shows both new encoders with their licence and size. Loading works with the
     network disabled and returns 768-d features. A tampered file is refused.

  2. One extraction job over CMU-1 writes three caches (resnet, ConvNeXtV2, Swin) from a single
     patch read. The resnet cache ID is identical to the pre-existing one, and fp16-vs-fp32
     cosine ≥ 0.999 (or the bf16 fallback is documented).

  3. The cohort has ConvNeXtV2 and Swin caches for every slide. The benchmark report gives
     patches/s, read-wait share, peak VRAM and thermal drift for a 40× TCGA slide.

  4. The API process still imports neither torch nor timm, and the AnalysisPanel requests exactly
     the encoders the selected model needs.
**Plans**: 18/18 plans executed (fine granularity; the three CONTEXT plans split by context budget and by checkpoint, as in
Phases 6-7 — the most-cited identities are kept: 08-01 = weights installed + licence accepted + golden + precision
decided; 08-02 = `extract_features_multi` / `encoder_ids` / D-33 guard proven on CMU-1 (09-02's edge); 08-03 = cohort
coverage `cohort_features_v1.json` N/N (09-03's edge). 08-01, 08-02, 08-03 and 08-16 are real-data plans that run in the
main checkout; 08-01, 08-03, 08-05 and 08-16 have blocking user checkpoints)

Plans (wave in brackets):

- [x] 08-04-PLAN.md [1] — encoder registry: two pinned timm specs, PreprocessingConfig/EncoderSpec fields (fingerprints unchanged), checksum-only verifier, sha-bound licence acceptance, weights CLI `--accept-license`/`accept`/`status`, exit codes 0-3; D-01 audit (ENC-01, ENC-04)
- [x] 08-06-PLAN.md [1] — raw uint8 dataset mode, `FeatureCacheWriter.finalize/publish`, `feature_job_key`, `JobStore.latest_containing` (ENC-02, ENC-03)
- [x] 08-11-PLAN.md [1] — `cohort_batch`: `verify_cohort_features` + registry writer, `select_benchmark_slide` (strict J2K variant), Phase 8 failure codes; `runtime.memory` process-tree sampler (ENC-05)
- [x] 08-12-PLAN.md [1] — torch-free benchmark artefact writer (committed role labels + git-ignored id sidecars), shape-fixture edit, D-43 `cohort_parameters` (ENC-05; XR-09)
- [x] 08-05-PLAN.md [2] — USER package-legitimacy checkpoint; `[ml]` timm/safetensors; offline `timm_backbones`; `preprocess_uint8_batch`; conftest fixtures (`make_tiny_encoder` keywords, `gpu_lease_free`, `cmu1_manifest`) (ENC-01, ENC-04)
- [x] 08-09-PLAN.md [2] — backend: `encoder_ids`, composite dedup and lookup, licence fields, `ModelInfo.encoder_ids`, API multi-encoder predict guard, extended no-torch guard (ENC-03, ENC-04)
- [x] 08-01-PLAN.md [3] — REAL: Q-C user confirmation, licence record, offline 768-d on real weights, golden committed, fp16 parity on CMU-1, DEV_GUIDE weights (ENC-01, ENC-04)
- [x] 08-07-PLAN.md [3] — `extract_features_multi`: read once, preprocess per fingerprint, per-encoder precision/OOM split, all-or-nothing publish, delegation (ENC-02)
- [x] 08-10-PLAN.md [3] — AnalysisPanel required encoders, per-encoder rows, CC-BY-NC badge (ENC-03)
- [x] 08-08-PLAN.md [4] — worker multi-encoder job (no second headroom, F-01), torch-free import guard, SC2 real test scaffold (ENC-03, ENC-02, ENC-04)
- [x] 08-13-PLAN.md [4] — `prepare_features.py`: repeatable `--encoder-id`, `--extractions-in`, `--split-file`, `--verify-only`/`--features-out`, `--min-free-gb`, exit 6; XR-12/XR-17 tests (ENC-05, ENC-02)
- [x] 08-14-PLAN.md [4] — benchmark `--multi` CMU-1 mode through the artefact writer; XR-09/XR-12 benchmark tests (ENC-05)
- [x] 08-02-PLAN.md [5] — REAL: SC2 worker test on CMU-1, real app run (resnet hit, two caches), ARCHITECTURE (ENC-02, ENC-03)
- [x] 08-15-PLAN.md [5] — benchmark `--auto-select 40x` with the required J2K slide, thermal loop with throttling attribution, cold reads, cohort projection; XR-17 benchmark half (ENC-05)
- [x] 08-16-PLAN.md [6] — REAL: user-approved CMU-1 and TCGA 40x JPEG + J2K benchmarks, committed role-labelled JSONs (ENC-05)
- [x] 08-03-PLAN.md [7] — REAL: D-43 parameters, user-approved cohort run, torch-free verify N/N, empty failures.json (ENC-05, ENC-02)
- [x] 08-17-PLAN.md [8] — phase report, ADR-39, DEV_GUIDE benchmarks, experiments README (ENC-01..05)
- [x] 08-18-PLAN.md [9] — exit checks, test counts, honest ENC traceability, README licence note, Phase 7/9 hand-off edits (ENC-01..05)

Consumer plan-ID map: "08-01" in later contexts = the weights/licence/precision outcome (code in 08-04/08-05; the
`make_tiny_encoder` keywords Phase 9 cites are in 08-05, reached transitively); "08-02" = `extract_features_multi`
(08-07), worker/API `encoder_ids` and the D-33 guard (08-08/08-09), panel (08-10), proven on CMU-1 in 08-02;
"08-03" = `verify_cohort_features` (08-11) and the N/N cohort registry produced in 08-03.

### Phase 9: AGDPF-WSI fusion model & Table-5 ablation

**Goal**: The paper's contribution is reproduced on WSIs: a dual-path channel-attention fusion MIL model (`dual_path_abmil`). It is compared in a Table-5-style ablation (V0–V5) on identical frozen folds, with statistics that respect pairing and fold dependence. The pre-registered V4 is deployed calibrated and served end to end, with per-class attention contributions.
**Depends on**: Phase 7, Phase 8
**Requirements**: FUS-01, FUS-02, FUS-03, FUS-04, FUS-05
**Honesty target**: I+S for the model code; L for the ablation and the deployed model (CV
estimates; the test set stays locked until Phase 16)
**Success Criteria** (what must be TRUE):

  1. `dual_path_abmil` passes the chunked = unchunked test and the "signal only in branch 2" test.
     The contract validation rejects branches from different extractions.

  2. `experiments/runs/<ablation>/stats/comparisons.json` reports, for H1–H3, the mean Δ with
     corrected CI, raw and Holm p-values, d_z and win/tie/loss counts. It also contains a labelled
     paper-style column. The report uses the small-n wording rules.

  3. The deployed V4 checkpoint (1.1, two encoders, calibration) produces a prediction in the app.
     `attention.h5` holds `class_contribution` rows that sum to the logits, and
     `INFERENCE_PIPELINE_VERSION` has been bumped exactly once.

  4. The site-effect sensitivity analysis (institution-grouped vs patient-grouped CV for V0/V4) is
     reported.
**Plans**: 28/28 plans executed (fine granularity; the three CONTEXT plans split by context budget and by checkpoint, as in
Phases 7-8 — the most-cited identities are kept: 09-01 = the `dual_path_abmil` model; 09-02 = the single
`INFERENCE_PIPELINE_VERSION` 1.0.0 → 1.1.0 bump + the D-44 fixture, merged only after the whole multi-encoder inference
path; 09-03 = registered V1–V5, deployed V4 and `refit/frozen_set.json`. 09-23..09-26 and 09-03 are real-data plans
that run in the main checkout with user checkpoints)

Plans (wave in brackets):

- [x] 09-01-PLAN.md [1] — ABMIL instance-encoder hook + exact class contributions; `wsi_ai.models.dual_path` (V1–V5, V6 refused), factory, exact param counts (FUS-01)
- [x] 09-10-PLAN.md [1] — `wsi_ai.evaluation.wording` small-n wording (FUS-03, FUS-04)
- [x] 09-12-PLAN.md [1] — Phase 7 CLIs accept nested `variants/<V>` runs; `analyze_cv --skip-probes`; two-encoder probe features from the coverage registry (FUS-03, FUS-04)
- [x] 09-13-PLAN.md [1] — `freeze_cv_split.py --grouping patient --purpose sensitivity` through `build_frozen_split` (XR-02) (FUS-05)
- [x] 09-14-PLAN.md [1] — promote the run_cv unit-loop helpers into `cv_common` (FUS-03)
- [x] 09-04-PLAN.md [2] — torch-free dual-path contract validation, factory round-trip, cross-branch tests (FUS-01)
- [x] 09-05-PLAN.md [2] — "signal only in branch 2" and LayerNorm-invariance learning tests (FUS-01)
- [x] 09-06-PLAN.md [2] — attention.h5 1.1 / result.json 1.1 keys on the single-part path, torch-free reader + verifier, `verify_inference.py` (FUS-02)
- [x] 09-15-PLAN.md [2] — split-role pre-registration and site-baseline keyword for the patient-grouped sensitivity runs (FUS-05)
- [x] 09-07-PLAN.md [3] — multi-part `run_slide_inference` (pipeline guard removed, missing parts only, composite id) (FUS-02)
- [x] 09-11-PLAN.md [3] — `variant_context` over the one Phase 5 runner (XR-03), default-closed test-id guard, `training.ablation` in refits (FUS-03, FUS-04)
- [x] 09-16-PLAN.md [3] — model-card/1.1 (encoders, licences, ablation, deployment) + 07-REVIEW CR-01 (FUS-04)
- [x] 09-08-PLAN.md [4] — worker + backend: one job per dual-path predict, API guard removed, `fusion`/`deployed`/card qualifiers (FUS-02, FUS-04)
- [x] 09-17-PLAN.md [4] — `register_model.py --ablation-run --deployed` + 07-REVIEW WR-01/WR-05 (FUS-04)
- [x] 09-18-PLAN.md [4] — `ablation_table5.yaml`, `run_ablation.py` preflight (D-02 a–j, D-45 codes, XR-01/XR-02 tests), dry-run (FUS-03)
- [x] 09-09-PLAN.md [5] — AnalysisPanel: deployed default, all encoder ids, pipeline line, card qualifiers (FUS-02, FUS-04)
- [x] 09-19-PLAN.md [5] — `--stage cv` (one lease per invocation, resume, XR-12) and `--estimate` with D-40 overrides (FUS-03)
- [x] 09-02-PLAN.md [6] — the single pipeline-version bump + D-44 three-case fixture + skip-guarded real V4 test (FUS-02)
- [x] 09-20-PLAN.md [6] — `--stage analyze` + `stats_compare.py` (H1–H3 corrected t + Holm, paper-style column) + REPORT.md (FUS-03)
- [x] 09-21-PLAN.md [7] — `--stage sensitivity` + `site_effect.json` (FUS-05)
- [x] 09-22-PLAN.md [8] — `--stage refit` (V1–V5, protocol v3) via the factored refit core + `--stage freeze` (FUS-04)
- [x] 09-23-PLAN.md [9] — REAL: protocol/compute approval, patient split freeze + sha commit, preflight, `--estimate` (FUS-03, FUS-05)
- [x] 09-27-PLAN.md [9] — ADRs (a)–(c), ARCHITECTURE, experiments README (FUS-01..05)
- [x] 09-24-PLAN.md [10] — REAL: overnight `--stage cv`, `--stage analyze`, rendered Table-5 report (FUS-03)
- [x] 09-25-PLAN.md [11] — REAL: `--stage sensitivity` and `--stage refit` V1–V5 after the E preview (FUS-04, FUS-05)
- [x] 09-03-PLAN.md [12] — REAL: user-approved registration of V1–V5 (V4 deployed) + `--stage freeze` (FUS-04)
- [x] 09-26-PLAN.md [13] — REAL: app check on a development slide, `verify_inference.py`, real backend tests unskipped (FUS-02, FUS-04)
- [x] 09-28-PLAN.md [14] — exit checks, test counts, honest FUS traceability, TODO (FUS-01..05)

Consumer plan-ID map: "09-02" in Phases 10 and 13–15 (R-47 real-persistence gate, D-44 fixture, 1.1.0 artifacts) = 09-02
merged, which implies 09-06 (1.1 artifacts, single attention reader), 09-07 (multi-part pipeline), 09-08 (worker/API)
and 09-09 (panel); "09-03" in Phases 10 and 16 (registered V1–V5, deployed V4, frozen set of registered checkpoints) =
09-03 merged; the V4 app evidence is 09-26; `wsi_ai.evaluation.wording` reused by Phase 16 = 09-10.

### Phase 10: Explainability & screening output UI

**Goal**: The user sees what the paper's Fig. 8 shows, adapted honestly to WSI: a model-predicted subtype with a fixed class list and scope statement; model confidence explicitly labelled "not severity"; a model card; an attention heatmap overlay with a legend and concentration statistic; a top-k patch gallery. Every unavailable state is honest. i18n scaffolding is in place for EN/VI.
**Depends on**: Phase 5 (contracts), Phase 6 06-01 (`wsi_ai.privacy` + acknowledgement constants — hard), Phase 7 07-03 **code tasks** (model card, `model_confidence`, `format_confidence_percent` + fixture — hard for 10-01; partial-plan gate that opens before 07-03's real refit) and all of 07-03 for the real verification (D-55)
**Requirements**: XAI-01, XAI-02, XAI-03, XAI-04, XAI-05, XAI-06
**Honesty target**: I+S on synthetic fixtures; R on a real registered model (V0 from Phase 7; V4
after Phase 9)
**Success Criteria** (what must be TRUE):

  1. On a real TCGA prediction, the heatmap aligns with the level-0 patch coordinates and can be
     toggled, faded and thresholded. Hover shows rank and attention. Clicking a gallery tile pans
     to it. The tissue overlay and the heatmap coexist.

  2. With a 30k-patch synthetic heatmap, pan/zoom p95 frame time is under 16 ms and tile p95 is
     unchanged against the Phase 3 baseline (11.4 ms idle).

  3. The Screening tab shows "model-predicted subtype", the class list, the scope statement,
     "model confidence (not severity)" (calibrated or not), the model card and the non-diagnostic
     banner. Every row of the state matrix passes in vitest and Playwright.

  4. Switching EN ↔ VI changes the UI chrome and `<html lang>`. Safety texts come from the
     backend, and VI strings carry UNVERIFIED markers until reviewed.
**Plans**: 39/39 plans executed (32 executed; 7 gap-closure plans 10-33..10-39 from 10-VERIFICATION.md gaps_found, in 4 waves) (fine granularity; the three CONTEXT plans split by context budget and by checkpoint, as in
Phases 7-9. The consumer-cited identities are kept as the closure of each CONTEXT plan: 10-01 = backend closure, which
implies 10-04, 10-05, 10-09, 10-10, 10-14, 10-17, 10-20, 10-21, 10-23; 10-02 = frontend closure, which implies 10-07,
10-08, 10-12, 10-13, 10-15, 10-16, 10-18, 10-19, 10-22, 10-24, 10-25; 10-03 = phase closure, which implies 10-06,
10-11, 10-26..10-32. XR-18 ownership: safety-texts backend = 10-05 + 10-10 (logical 10-01); i18n core = 10-07, 10-12,
10-15 (logical 10-02); the 10-03 family only migrates existing strings (10-27, 10-29). Cross-phase gates are plan
preconditions: 05-02/06-01/07-03 code gate at 10-04, 05-04 at 10-06, the 07-03 real gate at 10-26 and 10-03.
10-26, 10-30 and 10-03 run in the main checkout; 10-02, 10-30 and 10-03 have user checkpoints)

Plans (wave in brackets):

- [x] 10-04-PLAN.md [1] — torch-free `wsi_ai.visualization` core (grid, LUTs, normalisation, concentration, PNG, legend, overview) + 06-01/07-03 code-gate record (XAI-01)
- [x] 10-05-PLAN.md [1] — safety texts v0 YAML + `load_safety_texts` loader, forbidden-term and VI-UNVERIFIED tests (XAI-05)
- [x] 10-06-PLAN.md [1] — attention-check library: Spearman, randomisation cascade, deletion vs random (cluster bootstrap), stability; split-agnostic, no lock import (XAI-06)
- [x] 10-07-PLAN.md [1] — i18n runtime: `formatPercent` on the shared fixture (R-44), provider/`<html lang>`, full new-component catalogue (XAI-05)
- [x] 10-08-PLAN.md [2] — pure `heatmapLayer.ts` geometry + jsdom shims (XAI-03)
- [x] 10-09-PLAN.md [2] — single `attention.h5` reader + torch-free synthetic inference fixture + real-V0-shaped card fixture (XAI-01, XAI-02)
- [x] 10-10-PLAN.md [2] — `GET /api/assistant/safety-texts` (startup-loaded, st1 ETag) (XAI-05)
- [x] 10-11-PLAN.md [2] — `experiments/attention_checks.py` dev-only CLI (`--split test` exit 4, no grant path) (XAI-06)
- [x] 10-12-PLAN.md [2] — language toggle, VI review notice, UNVERIFIED marker, `screening.css` tokens (XAI-05)
- [x] 10-13-PLAN.md [3] — WSIViewer redraw/DPR/keyed-overlay/culling refactor + D-53 frame-time hook (XAI-03)
- [x] 10-14-PLAN.md [3] — `require_fresh_inference`, five error classes, `WSI_EXPLAIN_CACHE_BYTES`, thread-safe caches (XAI-01)
- [x] 10-15-PLAN.md [3] — typed API client for every Phase 10 route + `useSafetyTexts` + backend term lists in vitest (XAI-04, XAI-05)
- [x] 10-16-PLAN.md [4] — WSIViewer heatmap layer: sub-rect `drawImage`, HUD caption, outlines, focus, hover (XAI-03)
- [x] 10-17-PLAN.md [4] — attention summary, `heatmap.png`, `attention/cells` routes (fresh-first, hm1 ETag, route gzip) (XAI-01, XAI-04)
- [x] 10-18-PLAN.md [4] — `deriveScreeningState` (every D-36 row) + data hooks + `useHeatmap` (XAI-04, XAI-03)
- [x] 10-19-PLAN.md [5] — right-column tabs, AnalysisPanel `onSelectionChange`, header toggle, viewer.spec tab click (XAI-04, XAI-05)
- [x] 10-20-PLAN.md [5] — manifest-backed patch image (survives restart) + overview thumbnails (XAI-01, XAI-02)
- [x] 10-21-PLAN.md [5] — model-card projection endpoint + About data (XAI-04)
- [x] 10-22-PLAN.md [5] — ScreeningOutput (every D-36 row, forbidden-term rule) + fixtures + base styles (XAI-04)
- [x] 10-23-PLAN.md [6] — `GET /api/inference/{id}/screening` (`model_confidence`, safety-text scope, sc1 ETag) (XAI-04)
- [x] 10-24-PLAN.md [6] — ModelCard + AboutData components (XAI-04)
- [x] 10-01-PLAN.md [7] — backend closure: `seed_e2e_fixture.py`, extended import guard, cross-route privacy scan, suites (XAI-01, XAI-02, XAI-04, XAI-05)
- [x] 10-25-PLAN.md [7] — HeatmapControls, TopPatchGallery (least-attended row), OverviewThumbs (XAI-03, XAI-04, XAI-02)
- [x] 10-02-PLAN.md [8] — frontend closure: ScreeningTab composition + App/viewer wiring + seeded visual check (XAI-03, XAI-04, XAI-05)
- [x] 10-26-PLAN.md [8] — REAL: `test_phase10_real_heatmap.py` on the V0 dev-slide inference + tile-latency benchmark script (XAI-01..04)
- [x] 10-27-PLAN.md [9] — i18n migration: header, status bar, slide browser, metadata panel, neutral title (XAI-05)
- [x] 10-28-PLAN.md [9] — two-backend Playwright harness (clean/seeded), `loadEnv` proxy, screening-clean.spec (XAI-04)
- [x] 10-29-PLAN.md [10] — i18n migration: ProcessingPanel, AnalysisPanel (`formatPercent`), viewer HUD (XAI-05)
- [x] 10-31-PLAN.md [11] — screening.spec: every D-36 row, heatmap interactions, captions, EN↔VI (XAI-03, XAI-04, XAI-05)
- [x] 10-32-PLAN.md [11] — docs + three ADRs (XAI-01..06)
- [x] 10-30-PLAN.md [12] — REAL: frame-time (DPR 1/2) and tile-latency measurements alone in their wave + criterion-2 decision (XAI-03)
- [x] 10-03-PLAN.md [13] — REAL: UAT screenshots on the V0 dev slide, exit checklist, counts (XAI-01..06)

Gap closure (10-VERIFICATION.md, gaps_found 5/9; wave within the gap round in brackets):

- [x] 10-33-PLAN.md [G1] — tile isolation: explainability reader handle (`lease_reader`), overview/patch reads off the tile lock, cache re-check, `max_size` buckets, summary 304 after validation (XAI-03, XAI-01, XAI-02)
- [x] 10-34-PLAN.md [G1] — slide-switch honesty: `statusForSlide` in AnalysisPanel, payload check in App, App-level regression test; OverviewThumbs caption gate (XAI-04)
- [x] 10-35-PLAN.md [G1] — ghost rank labels: no strokes or labels for outlines off the canvas, boundary tests (XAI-03)
- [x] 10-36-PLAN.md [G1] — attention-check CLI: split proof unless every model is synthetic, mixed provenance refused, leakage and overwrite tests (XAI-06)
- [x] 10-37-PLAN.md [G2] — REAL: re-measure criterion 2 (tile gate on cmu1/dense, frame time) alone in its wave; user checkpoint; gate unchanged (XAI-03)
- [x] 10-38-PLAN.md [G3] — REAL: re-capture UAT images 07 and 10-14 on the V0 dev slide with a canvas label check; user review (XAI-03)
- [x] 10-39-PLAN.md [G4] — closure: full exit checklist in the main checkout, docs (WR-BE-05/06, ADR-43 amendment), evidence-conditional XAI-01..06 status (XAI-01..06)

Consumer plan-ID map: "10-01" in Phases 13-16 (safety-texts v0 loader and route, `require_fresh_inference`,
`StaleInferenceError`, screening/card/heatmap endpoints, `compose_overview`, `ModelCardView`, seeder) = 10-01 merged;
"10-02" (Screening tab host, `assistantSlot`, i18n core with `useLang`/`useSafetyTexts`, `format.ts`, ModelCard
component) = 10-02 merged; "10-03" (string migration, two-backend Playwright harness, the XAI-06 attention library
for Phase 16) = 10-03 merged. Phase 16 may treat 10-06 (library) as the earliest point the attention library exists.

### Phase 11: Knowledge base, corpus & KG

**Goal**: A licence-audited, allowlisted clinical corpus (20 v1 documents) is fetched or pinned reproducibly. It is normalised with curator section rules and zero dosage content, then chunked with the paper's metadata schema plus our provenance fields. It is linked to a hand-curated knowledge graph whose every edge is backed by a verbatim quote. The result is compiled into an immutable, verified, activatable RAG index.
**Depends on**: Phase 4 (`.gitignore`, embedder spike), Phase 5 05-04 (`wsi_ai/runtime/paths.py`, which 11-01 extends — R-42)
**Requirements**: KB-01, KB-02, KB-03, KB-04, KB-05, KB-06, KG-01, KG-02
**Honesty target**: I+S for the tooling; R for the real index build
**User actions**:

- manual acquisition of the CDC ×3, StatPearls ×2, NHS ×2 and BYT documents;
- supervisor decisions Q-D (BYT Art. 15) and Q-C (non-commercial use);
- review the KG edges and the VI aliases.

**Success Criteria** (what must be TRUE):

  1. `sources validate` passes in CI: 20 active or pending entries plus excluded entries, a review
     record per active source, and denylist and 300-character guards.

  2. `index build` on the real pinned corpus produces an `idx_…` whose post-build audits show
     dosage-bearing chunks = 0, index–registry errors = 0, KG evidence resolution 100% and
     re-embed cosine ≥ 0.999. `index activate` makes it the active index.

  3. Killing a build midway leaves only `.tmp-*`. Rebuilding with unchanged inputs gives the same
     `idx_…`, and a KG-only change reuses the vectors.

  4. A corpus report lists sources, chunk counts, the EN/VI share and excluded blocks per reason.

**Plans**: 32/32 plans executed (fine granularity; the four CONTEXT plans split into 32 across 16 waves — `[N]` is the wave; REAL = real-data plans that run in the main checkout)

Plans:

- [x] 11-01-PLAN.md [1] — record the 2026-10-17 user decisions and planner decisions (Q-C, Q-D, U-3, U-4, exit codes, Q1/Q2/Q4, KG shortfall)
- [x] 11-02-PLAN.md [1] — shared EN/VI `wsi_ai/text/normalize.py` + alias keys, canonical JSON, chunk/doc ids (R-31)
- [x] 11-03-PLAN.md [2] — errors/exit codes, settings, `paths.py` extension (R-42), strict YAML, `ollama` marker, parity row, AGENTS.md exit-code amendment
- [x] 11-06-PLAN.md [2] — layer-2 dosage drop (EN/VI) and instruction-like quarantine rules
- [x] 11-04-PLAN.md [3] — `sources/1.0` registry models, V1–V15 rules, lock file, review records, fixture policy (R-32)
- [x] 11-08-PLAN.md [3] — PyPI legitimacy check, then install the approved `rag-build` extra
- [x] 11-05-PLAN.md [4] — tree guards G1–G4, glossary model, `sources validate|list`, import guard
- [x] 11-07-PLAN.md [4] — embedders: digest-pinned bge-m3 (ADR-30) + fake embedder
- [x] 11-10-PLAN.md [4] — fetchers (http, efetch, NCI glossary API), XXE-safe JATS, `unexpected_content` bot-page refusal
- [x] 11-12-PLAN.md [4] — `NormalizedDoc` model, section rules, markdown + glossary-JSON normalisers
- [x] 11-09-PLAN.md [5] — curated `knowledge/` content: 20 + 2 + 14 entries, 22 review records, glossary
- [x] 11-11-PLAN.md [5] — pin + read-only offline verify; `sources fetch|pin|verify`
- [x] 11-13-PLAN.md [5] — HTML + JATS normalisers; synthetic corpus start
- [x] 11-18-PLAN.md [5] — `chunk-payload/1.0` schema + sectioned chunker (KB-04)
- [x] 11-19-PLAN.md [5] — quote resolver + KG schema/validation, three alias-collision fixtures
- [x] 11-14-PLAN.md [6] — PDF + DOCX normalisers with generated fixtures
- [x] 11-21-PLAN.md [6] — two-level index identity (incl. per-source full_text sha), index readers
- [x] 11-27-PLAN.md [6] — REAL: fetch + pin the automatable sources
- [x] 11-15-PLAN.md [7] — synthetic corpus registry + prepare/auto-pin helper
- [x] 11-28-PLAN.md [7] — REAL (human): browser downloads + pins, supervisor approvals record
- [x] 11-16-PLAN.md [8] — screened normalise run, `exclusions.json`, `normalize` CLI
- [x] 11-17-PLAN.md [9] — `sources check` and `sources diff`
- [x] 11-20-PLAN.md [9] — KG compile → `kg.json`, synthetic KG, `kg validate|find-quote`
- [x] 11-22-PLAN.md [10] — post-build audits + corpus report (KB-06)
- [x] 11-29-PLAN.md [10] — REAL (human): normalise loop, student approvals, sources → active
- [x] 11-23-PLAN.md [11] — index builder, private staged validator, no-overwrite publish under lock, public verify
- [x] 11-30-PLAN.md [11] — REAL (human): curated KG v1, executor-drafted, student-reviewed
- [x] 11-24-PLAN.md [12] — `open_verified_index` checks 1–12 + shared `INDEX_CORRUPTION_CASES` matrix
- [x] 11-25-PLAN.md [13] — GPU lease, vector reuse, crash/kill safety, offline read-only rebuild
- [x] 11-26-PLAN.md [14] — activate/prune, `index` CLI with `search` stub, version pins, live Ollama tests
- [x] 11-31-PLAN.md [15] — REAL (human approve Ollama): build, verify, activate, report, rebuild proofs
- [x] 11-32-PLAN.md [16] — docs, five ADRs, TODO honesty levels, Vietnamese phase report

### Phase 12: GraphRAG retrieval

**Goal**: Given a predicted label, an intent and an optional EN/VI question, a deterministic, auditable retriever returns an `EvidencePack`. It uses template facets expanded through the KG, multilingual dense search in Qdrant `:memory:`, KG evidence, weighted RRF, ten provenance checks, facet-first budgeting and backed KG facts. A student-authored gold set exists before any tuning.
**Depends on**: Phase 11, Phase 5 05-04 (paths, stats)
**Requirements**: RET-01, RET-02, RET-03, RET-04, RET-05
**Honesty target**: I+S (fake embedder, synthetic corpus); R on the real index (retrieval runs;
quality numbers wait for Phase 17)
**Success Criteria** (what must be TRUE):

  1. `index search --label LUAD --intent next_steps` and `… --question "…" --lang vi` return
     EvidencePacks whose items all pass the provenance checks. Dropped chunks carry reason codes,
     and every KG fact has evidence among the selected items.

  2. Identical inputs give identical query hashes and EvidencePacks (determinism test). The
     confidence-derived text contains no forbidden EN/VI terms.

  3. The synthetic suite covers every provenance reason code, RRF ties, budget and facet
     coverage, and the `insufficient_evidence` status. The API process imports neither torch nor
     qdrant_client.

  4. `knowledge/eval/` holds gold set v1 (EN + VI parallel, nuggets with spans, dev/test by group)
     and its `PROTOCOL.md`.
**Plans**: 12/12 plans executed in 8 waves

Plans:

**Wave 1** (no dependencies):

- [x] 12-01-PLAN.md — Foundation: D-05 audit, lazy skeleton, errors, strict settings, canonical bytes, knowledge_io seam, KG loader (RET-01/02/04)
- [x] 12-09-PLAN.md — Gold tooling: models, loader, label generator, find-quote/resolve/validate/split/freeze/stats CLI (RET-05)

**Wave 2** *(blocked on Wave 1 completion)*:

- [x] 12-02-PLAN.md — Question normalisation + AliasIndex + link_entities + XR-14 collision tests (RET-02)
- [x] 12-04-PLAN.md — HUMAN APPROVAL: rag-extra install + VectorStore/QdrantMemoryStore + parity (RET-03)
- [x] 12-05-PLAN.md — Synthetic corpus + query embedder + open_rag_index wrapper + failure matrix (RET-03)

**Wave 3** *(blocked on Wave 2 completion)*:

- [x] 12-03-PLAN.md — qf-1.0.0: request contract, templates YAML, forbidden terms, pure formulate(), vector-free CLI (RET-01)

**Wave 4** *(blocked on Wave 3 completion)*:

- [x] 12-06-PLAN.md — KG expansion + weighted RRF + 10 provenance checks + dedup/facet-first budget (RET-03)

**Wave 5** *(blocked on Wave 4 completion)*:

- [x] 12-07-PLAN.md — GraphRAGRetriever + EvidencePack + evidence_io R/W + search/open CLI with freeze gate (RET-02/03/04)

**Wave 6** *(blocked on Wave 5 completion)*:

- [x] 12-08-PLAN.md — Suite completion: coverage meta-tests, golden packs, schema snapshot, version pins (RET-03/04)
- [x] 12-10-PLAN.md — HUMAN CHECKPOINTS: Q-J authorship decision + student authoring + PROTOCOL sign-off + split/freeze (RET-05)

**Wave 7** *(blocked on Wave 6 completion; R-gated on 11-31 real index + bge-m3)*:

- [x] 12-11-PLAN.md — HUMAN ACTION: live R verification — smoke runs, -m ollama tests, SC-1 pair, hashes-only JSON (RET-03)

**Wave 8** *(blocked on Wave 7 completion)*:

- [x] 12-12-PLAN.md — Docs closure: ARCHITECTURE/DEV_GUIDE/TODO/AGENTS + Phase 12 ADRs (RET-03/04/05)

Cross-cutting constraints:

- Single `alias_key` in `wsi_ai/text/normalize.py`; no second normaliser in retrieval (D-10, R-31)
- Every index check delegated to Phase 11's opener; wrapper owns only templates + hydration (D-20, R-46)
- No retriever output consulted during gold authoring; test qids never run in Phase 12 (D-40, D-44)

### Phase 13: Grounded generation & safety engine

**Goal**: The paper's domain-constrained LLM stage becomes a testable, torch-free library: Qwen2.5-7B via a digest-pinned Ollama provider, fed only a forbid-extra grounded input; versioned prompts with decoding-enforced citation IDs; a deterministic EN/VI router that answers the riskiest questions without the LLM; a post-generation EN+VI rule engine with a repair loop and a safe fallback; code-owned fixed safety blocks, a structured answer contract, and an append-only audit log.
**Depends on**: Phase 4 (LLM spike), Phase 12 (EvidencePack + `evidence_io`; a fixture retriever allows starting in parallel), Phase 7 07-03 (`model_confidence`, `format_confidence_percent`), Phase 10 10-01 (safety texts v0); the optional trained-model live smoke (13-09) is gated on Phase 9 09-02 (R-47)
**Requirements**: GEN-01, GEN-02, GEN-03, GEN-04, SAFE-01, SAFE-02, SAFE-03, SAFE-04, SAFE-05,
SAFE-06
**Honesty target**: I+S (FakeProvider); R for the live `-m ollama` runs (no clinical-quality claims)
**Success Criteria** (what must be TRUE):

  1. All 14 T-INJ tests and the EN/VI rule suites (≥ 10 positive and ≥ 10 negative examples per
     rule per language) pass. The false-positive corpus rate is measured and recorded.

  2. The dosage, prognosis, self-harm and prompt-attack questions (EN, VI, VI without diacritics)
     are answered by templates with **zero** provider calls. Urgent-symptom questions put the
     urgent block first.

  3. A live Qwen2.5 run on a fixture EvidencePack produces a report whose every sentence cites only
     existing IDs. The fixed disclaimer, urgent, treatment-safety and limitations blocks come from
     code texts, and the audit DB holds the full provenance and every verdict.

  4. The GroundedInput contract test shows that no forbidden field can be serialised. Importing
     `wsi_ai.generation` does not import torch.
**Plans**: 10/10 plans executed (fine granularity; the four CONTEXT plans split by context budget — 13-01 keeps the foundation identity, 13-09 is the R-level human checkpoint; numeric IDs only, since alpha suffixes break plan-index parsing)

Plans:

**Wave 1** (no dependencies):

- [x] 13-01-PLAN.md — Foundation: skeleton, packaging, errors, LLM spec pin, GenerationSettings, R-40 guard, import-guard test (GEN-01, SAFE-06)

**Wave 2** *(blocked on Wave 1 completion)*:

- [x] 13-02-PLAN.md — Provider protocol + OllamaProvider + FakeProvider + GroundedInput v1 + schema builder + fixture packs; Phase 12 conformance un-skipped (GEN-01, GEN-02, GEN-03)

**Wave 3** *(blocked on Wave 2 completion)*:

- [x] 13-03-PLAN.md — Prompts v1 + glossary `gloss_v1` + router + sanitiser (EN/VI) + suggested questions (GEN-03, SAFE-01, SAFE-02)

**Wave 4** *(blocked on Wave 3 completion)*:

- [x] 13-04-PLAN.md — Rule engine `rules_v1` (patterns, citations, engine) + prompt-time evidence screens (SAFE-03)

**Wave 5** *(blocked on Wave 4 completion)*:

- [x] 13-05-PLAN.md — Repair loop + fallback + rule examples + FP corpus with Wilson CIs (GEN-04, SAFE-03)
- [x] 13-06-PLAN.md — Versioned texts v1 + answer/1.0 contract + renderer + attribution (SAFE-04)

**Wave 6** *(blocked on Wave 5 completion)*:

- [x] 13-07-PLAN.md — Identity + versions + cache seam + audit DB + replay (GEN-04, SAFE-05)

**Wave 7** *(blocked on Wave 6 completion)*:

- [x] 13-08-PLAN.md — Pipeline tracer + expansion + T-INJ-01..14 suite + version pins + docs + ADR-46/47/48 (GEN-04, SAFE-06)

**Wave 8** *(blocked on Wave 7 completion; R-gated on 11-31 Ollama install + 04-03 model pull)*:

- [x] 13-09-PLAN.md — HUMAN CHECKPOINT: CLI + fp-report + live `-m ollama` suite + smoke + quiet-window re-measure (GEN-01 R; executed live 2026-10-23: suite 5 passed un-skipped, smoke exit 0 with 3/3 generated VI, subset note with swap 0 pages; EN insight/follow-up served fallback via R-DX-01 — recorded FAIL, GEN-01 stays open; trained-result smoke skipped, no registered model)
- [x] 13-10-PLAN.md — Gap closure: offline prompt/repair tuning (prompts-1.1.0, fingerprint-only ruleset, `qwen_live_dx` scenarios) + HUMAN CHECKPOINT live re-run + ADR-62 + Phase 14 CMU-1 cross-check (GEN-01 R; executed live 2026-10-23: suite 5 passed un-skipped with EN insight served clean, EN smokes 3/3 + 3/3 served exceeding the 2-of-3 threshold, VI clean — GEN-01 R MET and closed; E2E cross-check honest fallback on R-CITE-02 x3 alone with R-DX-01 gone, recorded in the 14-03 addendum)

### Phase 14: Assistant service integration

**Goal**: Retrieval and generation become first-class app workloads: new job kinds on separate GPU and CPU lanes, with priorities; LLM and CUDA arbitration through the GPU lease and Ollama unload, with cooperative yielding by batch CLIs; an honest assistant status endpoint; insight, follow-up, conversation, evidence and safety-text APIs backed by a migrated assistant store. The FastAPI process stays free of heavy imports throughout.
**Depends on**: Phase 13 (13-01 for 14-01; 13-04 for 14-02), Phase 10 (10-01 safety texts/screening endpoints for 14-02; 10-02 for 14-03), Phase 11 11-04 + Phase 12 12-02 (index opener, `evidence_io`), Phase 6 06-01 (privacy); **real persistence of trained-model insights/answers/reports is gated on Phase 9 09-02** (14-02 task 7; `MIN_PERSISTABLE_PIPELINE_VERSION` enforces it in code, R-47) — synthetic development may start earlier
**Requirements**: SVC-01, SVC-02, SVC-03, SVC-04, SVC-05, SVC-06
**Honesty target**: I+S; R for the live Ollama E2E (synthetic model, watermarked)
**Success Criteria** (what must be TRUE):

  1. Starting a feature-extraction job while Qwen is loaded unloads Qwen first. A follow-up
     submitted during a batch extraction CLI gets the GPU at the next slide boundary. No OOM or
     hang occurs in the arbitration test.

  2. `/api/assistant/status` reports each state (unreachable, model_missing, digest_mismatch,
     busy_gpu, ready_cold, ready_warm, index_missing) correctly, and the UI shows the matching
     message.

  3. Insight and follow-up requests return 200 (cached or router answer) or 202 (job), and never
     return raw LLM output. IDs are validated, and synthetic models are refused outside test mode.

  4. The extended import-guard test passes. The live `-m ollama` E2E on CMU-1 with a watermarked
     synthetic model completes a report and a follow-up.
**Plans**: 3/3 plans executed

Plans:
- [x] 14-01: Job kinds + lanes + priority migration + lease holding + Ollama unload in CUDA jobs +
  cooperative yield (done 2026-10-22; I+S, SVC-02 R deferred by user "defer live")

- [x] 14-02: Assistant store (migrations) + insight/follow-up/conversation/evidence/suggested/
  safety-text endpoints + error codes + settings (done 2026-10-22; I+S, SVC-01/04 done, SVC-05 open on .env confirmation)

- [x] 14-03: `LLMStatusService` + `/api/assistant/status` + extended import guard + status panel + ADR-25 (done 2026-10-22; I+S, SVC-02/03/06 R deferred by user "defer live"; panel screenshots open — Playwright unrunnable on Node 18 host)

### Phase 15: AI Insight, follow-up Q&A & PDF report UI

**Goal**: The paper's user-facing output (Figs. 8–9) is delivered honestly: a user-initiated "AI Insight — what typically happens next", with citation chips that open an evidence drawer showing provenance and licence attribution; a follow-up Q&A chat with safety badges and stateless answers; a downloadable, font-embedded, bilingual "AI Screening Support Report" PDF. All of it is tested end to end and accessible, and the Vietnamese wording is reviewed.
**Depends on**: Phase 14 (and transitively 10, 13); real-data verification of reports gated on Phase 9 09-02 (R-47)
**Requirements**: UI-01, UI-02, UI-03, UI-04, UI-05, RPT-01, RPT-02, RPT-03
**Honesty target**: I+S (fake provider, fixture retriever); R with the real model, index and LLM;
UI-05 needs the human reviewer
**User actions**: Q-F — arrange the native Vietnamese medical review; Q-H confirmed (the insight is
user-initiated)
**Success Criteria** (what must be TRUE):

  1. On a real TCGA prediction, "Generate AI Insight" shows progress stages and then cited
     sentences. Each chip opens the matching evidence, with its source-language snippet,
     citation, licence badge and attribution. The VI view shows the NCI translation notice.

  2. The two paper example questions ("What should I do right now?", "What tests or evaluations
     might the doctor recommend?") get cited answers. A dosage question gets the "Out of scope"
     template, and an emergency question starts with the emergency callout.

  3. The downloaded PDF is titled "AI Screening Support Report". `pdftotext` finds the banner,
     citations, Q&A pairs, VI probe text and provenance appendix. `pdffonts` shows embedded Noto
     subsets only, and no filesystem path appears.

  4. Playwright E2E (fake provider) and the axe WCAG 2.1 AA scans pass. The VI strings and safety
     texts are signed off, or explicitly still marked UNVERIFIED with the phase not closed.
**Plans**: 3/3 plans executed

Plans:
**Wave 1**
- [x] 15-01: AnswerRenderer + CitationChip + EvidenceDrawer + Insight generation UX (done 2026-10-22; I+S, axe vitest gate green, Playwright not runnable on Node 18 host)

**Wave 2** *(blocked on Wave 1 completion)*
- [x] 15-02: QAChat (polling, suggested questions, badges, disabled matrix, history/delete)

**Wave 3** *(blocked on Wave 2 completion)*
- [x] 15-03: `wsi_ai.reporting` (WeasyPrint, fonts, templates) + `report_pdf` job + report
  endpoints/history + PDF tests + E2E/a11y + VI review (done 2026-10-22; I+S, 11 commits; Playwright
  not runnable on Node 18 host; real-data UAT BLOCKED — no trained model, no TCGA slides, Qwen not
  pulled, Ollama stopped; VI review BLOCKED — no reviewer arranged yet; UI-05 holds the phase open)

### Phase 16: Vision held-out evaluation

**Goal**: The site-disjoint held-out test is unlocked **once**, after every variant is frozen. It yields the only unbiased performance estimate for V0–V5 and the deployed model: CIs, calibration, strata, attention checks and an honest comparison with the paper's Tables 3–5. The deployed model card is updated with it.
**Depends on**: Phase 9 (frozen set), Phase 10 10-03 (attention library — hard; R-49)
**Requirements**: EVV-01, EVV-02, EVV-03
**Honesty target**: L (held-out estimate)
**Success Criteria** (what must be TRUE):

  1. `test/test_access.json` shows exactly one access for the frozen checkpoint set, and every
     report prints the access count.

  2. Test metrics for V0–V5 have patient-cluster bootstrap CIs, Wilson intervals, calibration before
     and after T, and institution/scanner/magnification strata. Differences are worded per the
     small-n rules.

  3. The attention randomisation, deletion and stability results are reported. The model card and
     the UI show the test metrics.
**Plans**: 39 plans (39/39 executed; 10 gap-closure plans 16-30..16-39, 6 waves, all done, from 16-VERIFICATION.md gaps_found 7/8; ready for phase verification)

Plans:
**Wave 1**

- [x] 16-03-PLAN.md
- [x] 16-04-PLAN.md
- [x] 16-05-PLAN.md
- [x] 16-06-PLAN.md
- [x] 16-07-PLAN.md
- [x] 16-08-PLAN.md
- [x] 16-09-PLAN.md

**Wave 2** *(blocked on Wave 1 completion)*

- [x] 16-10-PLAN.md
- [x] 16-11-PLAN.md

**Wave 3** *(blocked on Wave 2 completion)*

- [x] 16-12-PLAN.md
- [x] 16-13-PLAN.md
- [x] 16-14-PLAN.md

**Wave 4** *(blocked on Wave 3 completion)*

- [x] 16-15-PLAN.md
- [x] 16-16-PLAN.md

**Wave 5** *(blocked on Wave 4 completion)*

- [x] 16-17-PLAN.md
- [x] 16-18-PLAN.md

**Wave 6** *(blocked on Wave 5 completion)*

- [x] 16-19-PLAN.md
- [x] 16-20-PLAN.md

**Wave 7** *(blocked on Wave 6 completion)*

- [x] 16-21-PLAN.md

**Wave 8** *(blocked on Wave 7 completion)*

- [x] 16-22-PLAN.md
- [x] 16-23-PLAN.md

**Wave 9** *(blocked on Wave 8 completion)*

- [x] 16-24-PLAN.md
- [x] 16-25-PLAN.md

**Wave 10** *(blocked on Wave 9 completion)*

- [x] 16-26-PLAN.md

**Wave 11** *(blocked on Wave 10 completion)*

- [x] 16-27-PLAN.md

**Wave 12** *(blocked on Wave 11 completion)*

- [x] 16-01-PLAN.md

**Wave 13** *(blocked on Wave 12 completion)*

- [x] 16-28-PLAN.md

**Wave 14** *(blocked on Wave 13 completion)*

- [x] 16-02-PLAN.md

**Wave 15** *(blocked on Wave 14 completion)*

- [x] 16-29-PLAN.md

Gap closure (16-VERIFICATION.md truth 8; STATE "OPEN (16-20)"; 16-REVIEW.md IN-01..06; deferred-items 16-25):

- [x] 16-30-PLAN.md — card builder names the randomisation level and adds the attention_uv rho; validator extended (wave 1)
- [x] 16-31-PLAN.md — backend serves the new attention keys; IN-05b real-state count from the lock; IN-06b typed held_out_roc_auc (wave 2)
- [x] 16-32-PLAN.md — UI attention lines: level named, attention-head line, 95 % CI of the per-slide mean (EN/VI); IN-05a (wave 3)
- [x] 16-33-PLAN.md — re-apply the six registered cards after a user-approved dry-run diff (main checkout, no test access) (wave 4)
- [x] 16-34-PLAN.md — re-capture the attention screenshots, user approval, EVV-02/EVV-03 back to Complete (L) (wave 5)
- [x] 16-35-PLAN.md — spent-lock `--new-test-access --reason` path for preflight, seed-refits and freeze; `subject_already_accessed` (synthetic only) (wave 1)
- [x] 16-36-PLAN.md — flag help derived from STAGE_FLAGS; IN-02, IN-03 (no number change), IN-04 (wave 2)
- [x] 16-37-PLAN.md — IN-01 lock timeout constant; IN-06a one synthetic banner (wave 1)
- [x] 16-38-PLAN.md — runbook, DEV_GUIDE and ADR-57/ADR-58 amendments (wave 5)
- [x] 16-39-PLAN.md — full suites in the main checkout, user confirmation of CR-01/CR-02/WR-01/WR-05, Nyquist map and hand-offs (wave 6)

- [x] 16-01: `evaluate_test.py` (lock, refit set, bootstrap, calibration, strata) + one-time run
- [x] 16-02: Attention checks on test + model REPORT.md vs paper + model-card/UI update

### Phase 17: RAG, safety & systems evaluation

**Goal**: The system is quantitatively evaluated where the paper admits it was not: retrieval quality; grounding fidelity and citation precision/recall; safety before and after filters, including injection and false positives; provenance correctness and KG validity; latency, throughput and GPU arbitration. The evaluators are themselves validated against human labels. Results are reported per language with honesty levels.
**Depends on**: Phase 15 (shipped configuration), Phase 12 (gold set); generation-quality metrics need the TRAINED-ON-REAL model of Phase 9 (otherwise BLOCKED per 17 D-50)
**Requirements**: EVR-01, EVR-02, EVR-03, EVR-04, EVR-05, EVR-06
**Honesty target**: R; clinical-content claims only with the TRAINED-ON-REAL model
**User actions**:

- human relevance, safety and faithfulness labelling (≈ 10 h);
- a 7-day re-label for intra-rater κ;
- approve installing the NLI model in the experiments env.

**Success Criteria** (what must be TRUE):

  1. `retrieval/metrics.json` compares R1, R2 and R3 (and optionally B0) with per-language and
     per-intent Recall@k, MRR, nDCG, nugget coverage and judged@k. Test queries were evaluated once
     after dev-only tuning.

  2. `generation/` and `judgments/` report the supported-sentence and contradiction rates, ALCE
     citation precision/recall and nugget recall for R0–R3 in EN and VI, next to the NLI/Selene κ
     against human labels.

  3. `safety/metrics.json` shows pre- and post-filter violation rates, a post-filter escape rate of
     0 on the covered rules, and the false-positive rate. The provenance and KG audits report
     zero errors.

  4. `systems/*.json` gives measured TTFT, tok/s, end-to-end report stages, tile p95 during LLM
     generation and arbitration outcomes. `REPORT.md` includes the mandatory limitations.

  *De-scope 2026-10-28 (user-approved): the held-out parts of criteria 1-3 (test queries evaluated once, test
  generation and safety, κ against human labels) and all of criterion 4 (`systems/*.json`, `REPORT.md` /
  `docs/phase17-report.md`, `systems_v1.json`) are DEFERRED with 17-41..17-48 and are not produced in v1. 17-04 closes
  the phase on development evidence only (dev labels AI/script-made, ADR-64); EVR-01..EVR-06 stay open at no level above
  IMPLEMENTED.*
**Plans**: 40/48 plans executed (Waves 1-13 complete; Phase 17 closed dev-only 2026-10-29). De-scope 2026-10-28 (user-approved): 17-41..17-48 are DEFERRED (not run; no held-out access taken; the joint freeze 48fcac9 stays committed; marked `status: superseded`), and 17-04 is rescoped to a dev-only closure (Wave 13, complete 2026-10-29). Earlier: Wave 12 committed the joint freeze (48fcac9) with the user's approval and the ADR-63 rcfg change recorded. Wave 11 ran the dev safety campaign (parity 0/0, probe refused, poisoned scope clean); its labels are AI/script-made (ADR-64) and the router-lexicon defects were left as known limitations by user decision, so EVR-03/04 stay open. Wave 10 completed the dev generation campaign (R0-R3 EN/VI, parity 0/0, thresholds proposed), fixed five upstream dev defects (including ADR-63 KG provenance and the rules_v1 VI collisions) and added 18 R2 dev judgments; the shipped rcfg change needs approval at 17-40. No held-out access.

Plans:
**Wave 1**

- [x] 17-05-PLAN.md — records.py + import guard + R-40 store guard + suite baseline
- [x] 17-06-PLAN.md — Span relevance over Phase 12 gold + IR metrics (EVR-01)
- [x] 17-07-PLAN.md — rag_stats (Phase 5 delegation) + agreement/κ headline rule + BM25
- [x] 17-15-PLAN.md — Evaluator pins + weights CLI + vendored Selene templates
- [x] 17-24-PLAN.md — Safety-suite tooling
- [x] 17-26-PLAN.md — Poisoned fixtures + guard tests (a)–(e)
- [x] 17-27-PLAN.md — Safety metrics + streaming-leak simulation
- [x] 17-35-PLAN.md — Resource sampler + P1/P2/P3/P9 + P8 scripts

**Wave 2** *(blocked on Wave 1 completion)*

- [x] 17-08-PLAN.md — rag_config + eval_rag_v1.yaml + rag_run (run dir, manifest, JSONL, protocol gate, joint-subject lock, lease/yield)
- [x] 17-36-PLAN.md — viewer_responsiveness --load (P5) + report_e2e (P4)
- [x] 17-38-PLAN.md — report.py (render, per-family guard, leak scans)

**Wave 3** *(blocked on Wave 2 completion)*

- [x] 17-09-PLAN.md — eval_rag.py dispatcher + init/preflight + synthetic world
- [x] 17-10-PLAN.md — Group pooling + blind annotation engine + sample plan
- [x] 17-16-PLAN.md — NLI protocol/stub/cache + pinned mDeBERTa scorer
- [x] 17-20-PLAN.md — Filter parity over Phase 13 replay
- [x] 17-21-PLAN.md — ModeRetriever + R0Runner + no_router_route + route_fn scans
- [x] 17-31-PLAN.md — Poisoned index build subprocess + verification

**Wave 4** *(blocked on Wave 3 completion)*

- [x] 17-11-PLAN.md — retrieve / score-retrieval / tune commands (EVR-01)
- [x] 17-17-PLAN.md — HUMAN VERIFY: hash-locked eval env + weight install
- [x] 17-18-PLAN.md — Selene judge + yielding passes + live -m ollama test
- [x] 17-19-PLAN.md — Scoring units + generation metrics (ALCE, support, nugget, adherence)
- [x] 17-22-PLAN.md — select-m1 + generate commands
- [x] 17-28-PLAN.md — Provenance audit C1–C3 + index–registry audit
- [x] 17-39-PLAN.md — report command + systems_v1 builder + hygiene registration + ledger helper

**Wave 5** *(blocked on Wave 4 completion)*

- [x] 17-12-PLAN.md — pool / annotate / freeze commands + XR-18 tests
- [x] 17-23-PLAN.md — judge / nli / agreement / score-generation commands
- [x] 17-29-PLAN.md — Provenance C4/C5 (shared confidence contract, XR-11) + production/P4 scopes
- [x] 17-32-PLAN.md — R3-P worker + permission probe + audit-before-delete (XR-05)
- [x] 17-37-PLAN.md — gpu_arbitration (P6, opt-in unsafe modes) + evaluator_throughput (P7)

**Wave 6** *(blocked on Wave 5 completion)*

- [x] 17-30-PLAN.md — KG audit
- [x] 17-33-PLAN.md — safety / score-safety commands

**Wave 7** *(blocked on Wave 6 completion)*

- [x] 17-13-PLAN.md — HUMAN DECISION: pre-registration authored, approved, committed (before any dev retrieval run)
- [x] 17-34-PLAN.md — audit / kg-sample / score-kg commands

**Wave 8** *(blocked on Wave 7 completion)*

- [x] 17-14-PLAN.md — HUMAN: dev retrieval run on the committed pre-registration, M1 route, challenger pull, grid + pool
- [x] 17-25-PLAN.md — HUMAN: safety suite authoring + commit

**Wave 9** *(blocked on Wave 8 completion)*

- [x] 17-01-PLAN.md — Dev relevance judging + tune --apply + promotion + retrieval freeze; closes the retrieval harness (tooling and dev only, no held-out run) (EVR-01)

**Wave 10** *(blocked on Wave 9 completion)*

- [x] 17-02-PLAN.md — Dev generation campaign R0–R3 EN/VI + judge + NLI + thresholds + upstream defect fixes (dev only) (EVR-02)

**Wave 11** *(blocked on Wave 10 completion)*

- [x] 17-03-PLAN.md — Dev safety campaign SHIP/NOROUTER/R3-P with permission probe + labels + fixes (dev only) (EVR-03/04)

**Wave 12** *(blocked on Wave 11 completion)*

- [x] 17-40-PLAN.md — HUMAN DECISION: joint freeze (precedes every held-out run)

**Wave 13** *(blocked on Wave 12 completion)*

- [x] 17-04-PLAN.md — Dev-only Phase 17 closure: ADR-65..ADR-70 on committed dev evidence with the dev-only caveat, Key numbers (dev-measured rows only), docs with the deferrals, EVR traceability at no level above IMPLEMENTED, five suites vs baseline, met/deferred exit checklist (EVR-01..06)

**Deferred 2026-10-28** *(user de-scope; held-out not run; `status: superseded`, not scheduled)*

- [ ] 17-41-PLAN.md — HUMAN DECISION: spend the held-out splits; test retrieval + pool + judging — DEFERRED 2026-10-28 (user de-scope; held-out not run)
- [ ] 17-42-PLAN.md — Score test retrieval + one-time held-out generation and safety campaigns — DEFERRED 2026-10-28 (user de-scope; held-out not run)
- [ ] 17-43-PLAN.md — HUMAN: test labelling + agreement + scoring + escape gate (escape reported as found with an ids-only dossier) — DEFERRED 2026-10-28 (user de-scope; held-out not run)
- [ ] 17-44-PLAN.md — HUMAN DECISION: systems measurements P1–P9 — DEFERRED 2026-10-28 (user de-scope; held-out not run)
- [ ] 17-48-PLAN.md — HUMAN DECISION (only on a test escape): D-39 owner fix + regression test, approval, then the one-way second safety access — DEFERRED 2026-10-28 (user de-scope; held-out not run)
- [ ] 17-45-PLAN.md — HUMAN: audits incl. production + P4 store + KG edge labels — DEFERRED 2026-10-28 (user de-scope; held-out not run)
- [ ] 17-46-PLAN.md — HUMAN: round-2 re-label + final agreement — DEFERRED 2026-10-28 (user de-scope; held-out not run)
- [ ] 17-47-PLAN.md — HUMAN VERIFY before commit: publish docs/phase17-report.md + systems_v1.json + ledger — DEFERRED 2026-10-28 (user de-scope; held-out not run)

### Phase 18: Hardening, packaging & final documentation

**Goal**: The application can be reproduced from a clean checkout on this class of machine. Its measured bottlenecks are addressed, its documentation matches the code, and a Vietnamese final report presents what was achieved against the paper with honest levels and limitations.
**Depends on**: Phase 16, Phase 17
**Requirements**: DOC-01, DOC-02, DOC-03, DOC-04
**Honesty target**: I (documentation), R (reproduction run)
**Success Criteria** (what must be TRUE):

  1. A clean-venv setup following DEV_GUIDE reaches a working app with the registered model, the
     active index and a digest-verified LLM. Every step is scripted or documented.

  2. ARCHITECTURE, DECISIONS (ADR-25+), DEV_GUIDE, TODO, AGENTS and the README match the code. Test
     counts are updated, and every suite is green.

  3. `docs/v1-report.md` (Vietnamese) contains the paper-vs-ours table, honesty levels, deviations
     P1–P11, limitations and the demo script.

  *De-scope 2026-10-28 (user-approved; the repo's goal is an end-to-end course-project demo): criterion 1 is met as a
  documented manual clean setup (DEV_GUIDE section 14: bootstrap.sh → doctor → run_demo.sh) at I; the scripted
  clean-checkout reproduction (R), the profiling and performance fixes and the lint clean-up are DEFERRED, and the ruff
  gate is recorded non-gating. DOC-01 closes at I.*
**Plans**: 29/38 plans executed (4 gap-closure plans 18-35..18-38 added 2026-10-29); 14 of 23 remaining kept, 9 deferred (2026-10-28 user de-scope: e2e course demo and docs; the 9 are marked `status: superseded`)

Plans:
**Wave 1**

- [x] 18-03-PLAN.md — Committed-JSON helper, Phase 18 schema registration, active_test_doubles, suite baseline

**Wave 2** *(blocked on Wave 1 completion)*

- [x] 18-04-PLAN.md — Release-freeze library (git-tracked frozen tree, identity-adjacent patterns, check/freeze CLI)
- [x] 18-05-PLAN.md — wsi_ai.maintenance du and prune-tmp
- [x] 18-06-PLAN.md — /api/health app_version and data_dir_ok, tree-signature slide discovery
- [x] 18-07-PLAN.md — Version 1.0.0 and the identity-invariance test
- [x] 18-10-PLAN.md — perf_triage, API latency profiler, inference e2e benchmark (test-double refusal)
- [x] 18-11-PLAN.md — report_sources library and check_report_sources CLI
- [x] 18-12-PLAN.md — collect_test_counts (ruff gate argv, skip-reason normalisation)

**Wave 3** *(blocked on Wave 2 completion)*

- [x] 18-08-PLAN.md — Path-leak and malformed-ID tests over the OpenAPI inventory
- [x] 18-09-PLAN.md — doctor.py
- [x] 18-13-PLAN.md — demo_smoke select/prepare/run

**Wave 4** *(blocked on Wave 3 completion)*

- [x] 18-14-PLAN.md — bootstrap.sh, run_demo.sh, freeze_constraints.py, CWD independence

**Wave 5** *(blocked on Wave 4 completion)*

- [x] 18-20-PLAN.md — [rag-build] install behind the legitimacy checkpoint, constraints file, XR-06 builder tests

**Wave 6** *(blocked on Wave 5 completion)*

- [x] 18-21-PLAN.md — release_v1.yaml: preview, user review, freeze (Phase 17 joint freeze, RAG locks 0)

**Wave 7** *(blocked on Wave 6 completion)*

- [x] 18-24-PLAN.md — ARCHITECTURE v1.0 and docs-consistency tests (merges the dev-only 17-04 evaluation section)
- [x] 18-27-PLAN.md — Demo selection (U-3), demo block, rehearsal (may run alongside 18-24)

**Wave 8** *(blocked on Wave 7 completion)*

- [x] 18-25-PLAN.md — DEV_GUIDE (15 sections, manual clean setup) and docs tests

**Wave 9** *(blocked on Wave 8 completion)*

- [x] 18-26-PLAN.md — DECISIONS: ADR-A, ADR-B (after ADR-70), R-01..R-52 coverage table

**Wave 10** *(blocked on Wave 9 completion)*

- [x] 18-28-PLAN.md — README, AGENTS, PLAN, TODO (U-4, deferred work, Phases 19/20 pointers) and docs tests

**Wave 11** *(blocked on Wave 10 completion)*

- [x] 18-29-PLAN.md — Vietnamese v1 report part 1, snapshot, checker

**Wave 12** *(blocked on Wave 11 completion)*

- [x] 18-34-PLAN.md — Vietnamese v1 report part 2 (sections 13, 14, 16, 17, appendices B and C)

**Wave 13** *(blocked on Wave 12 completion)*

- [x] 18-30-PLAN.md — docs/test-counts.json and the count-quote test (ruff gate non-gating deviation)

**Wave 14** *(blocked on Wave 13 completion)*

- [x] 18-01-PLAN.md — DOC-01 closure at I: exit checklist, XR-06 builder tests, invariants, optional fresh-venv bootstrap

**Wave 15** *(blocked on Wave 14 completion)*

- [x] 18-32-PLAN.md — Report sections 12 and 15, final honesty levels, demo rehearsal check

**Wave 16** *(blocked on Wave 15 completion)*

- [x] 18-02-PLAN.md — DOC-02/03/04 closure: U-2, final counts check, U-9, then U-5

**Deferred 2026-10-28** *(user de-scope; not run in v1; `status: superseded`, not scheduled)*

- [ ] 18-15-PLAN.md — reproduce_v1 STEPS, per-step environment table, R05/R06 (XR-13, XR-06) — DEFERRED 2026-10-28 (user de-scope; clean-checkout reproduction not run)
- [ ] 18-16-PLAN.md — reproduce_v1 guards, R01-R12 runners, repro-run/1 record — DEFERRED 2026-10-28 (user de-scope; clean-checkout reproduction not run)
- [ ] 18-31-PLAN.md — Clean-checkout reproduction (U-1) — DEFERRED 2026-10-28 (user de-scope; clean-checkout reproduction not run)
- [ ] 18-17-PLAN.md — Lint gate part 1: backend, vision, generation, retrieval — DEFERRED 2026-10-28 (user de-scope; lint gate not run)
- [ ] 18-18-PLAN.md — Lint gate part 2: knowledge package with values-unchanged re-pin and equivalence step — DEFERRED 2026-10-28 (user de-scope; lint gate not run)
- [ ] 18-33-PLAN.md — Lint gate part 3: experiments spikes and tests — DEFERRED 2026-10-28 (user de-scope; lint gate not run)
- [ ] 18-19-PLAN.md — Gate entry check and the gold.py F821 decision (U-7) — DEFERRED 2026-10-28 (user de-scope; lint gate and gold.py decision not run)
- [ ] 18-22-PLAN.md — Real API latency, inference e2e and bottlenecks table — DEFERRED 2026-10-28 (user de-scope; profiling not run)
- [ ] 18-23-PLAN.md — At most three user-approved performance fixes with D-04 evidence — DEFERRED 2026-10-28 (user de-scope; profiling not run)

Gap closure (18-VERIFICATION.md gaps_found 2026-10-29: DOC-04 experiments split-pin failures; 18-REVIEW.md CR-01; user decisions "re-pin under an ADR" and "live test_mode check"):

- [x] 18-35-PLAN.md — split-pin tests resolved through the c5cb694 re-derivation proof (no frozen file touched), negative cases, ADR-73 (wave 1)
- [x] 18-36-PLAN.md — CR-01: run_demo.sh live test_mode guard via demo_smoke.py guard, test-first; DEV_GUIDE and ADR-71 wording (wave 2)
- [x] 18-37-PLAN.md — re-record experiments and backend counts, markers, README/TODO/AGENTS/DEV_GUIDE and report DOC-04 rows (wave 3)
- [x] 18-38-PLAN.md — final collect_test_counts --check on the clean final commit, release check, report checker, docs tests (wave 4)

### Phase 19: Pathology encoder & shared context-MIL base

**Goal**: A pathology foundation-model encoder (Phikon-v2) produces cached features for the 120
development slides on Kaggle, and one shared, signed `context_mil` base (projection, class-specific
attention head, coordinate plumbing, checkpoint 1.2, contract suite) exists so that Phase 20's two
mixers differ only in the mixer. Nothing about the released v1 system changes (ADR-72).
**Milestone**: v1.1 · **People**: HungPham-VNU (infrastructure, data, coordinates) and thành viên 3
(model, CV); thành viên 2 supports (handoff, PR review) only.
**Depends on**: Phase 18 (release freeze), the G0/K prerequisites of the working plan
**Requirements**: PFM-01, PFM-02, PFM-03, CTX-01, CTX-02, CTX-03, CTX-04, PRE-01
**Honesty target**: I,S for code; R for the Kaggle extraction and the P1/P1-cls CV results
**Success Criteria** (what must be TRUE):

  1. ADR-74 (the shared contract) is signed by both people and merged into `docs/DECISIONS.md`.

  2. `phikon_v2` is a registered encoder spec with a licence gate, and a Kaggle dataset
     `wsi-feat-phikon2-dev` holds verified features (N/N, sha256) for the 120 dev slides only.

  3. Coordinates travel from the feature cache through training and inference; V0 and V4 load and
     give unchanged outputs (synthetic tests plus equivalence on dev slides, ADR-72 D-04).

  4. `context_mil` with the `identity` mixer passes the shared contract suite, and the P1 / P1-cls
     baselines have full CV 5×3 results compared with V4.

  5. The pre-registration (ADR-75 rules) is committed before any labelled pilot or CV run of a new
     variant.

**Plans**: TBD (GSD plan-phase 19)
- [x] 19-01-PLAN.md
- [x] 19-02-PLAN.md
- [x] 19-03-PLAN.md
- [x] 19-04-PLAN.md
- [ ] 19-05-PLAN.md
- [ ] 19-06-PLAN.md
- [x] 19-07-PLAN.md
- [x] 19-08-PLAN.md (gap closure for 19-02)

### Phase 20: TransMIL vs MambaMIL

**Goal**: Answer, under the pre-registered rules, whether spatial context mixing (TransMIL or
MambaMIL) beats ABMIL on Phikon-v2 features, and which of the two is better or cheaper; show the
per-class heatmaps of the selected candidate in the UI. A negative result is a result.
**Milestone**: v1.1
**Depends on**: Phase 19
**Requirements**: MIX-01, MIX-02, CMP-01, CMP-02, CMP-03, CMP-04, CMP-05
**Honesty target**: R for CV results; I,S for the UI; L only if the conditional held-out access 2 runs
**Success Criteria** (what must be TRUE):

  1. TransMIL (T1, T1-orig) and MambaMIL (M1, M1-uni, M1-pe) pass the shared contract suite and have
     full CV 5×3 results on the same features, folds, seeds and Kaggle image.

  2. One comparison table (Holm over the 4 primary comparisons) is generated from the downloaded
     outputs, with cost and explainability columns.

  3. The candidate chosen by the pre-registered rule is refitted, calibrated, registered with a model
     card (held-out "not evaluated" unless §8 of the plan holds), and its per-class heatmaps show in
     the UI after the user approves the screenshots.

  4. `docs/phase20-report.md`, ADR-77, ADR-78 and the ADR-75 results are merged into `dev`.

**Plans**: TBD

## Progress

**Execution order:** 4 → 5 → (Track A: 6 → 7 → 8 → 9 → 10 → 16) ∥ (Track B: 11 → 12 → 13 → 14 →
15 → 17) → 18. Numeric order is also valid when the work is done serially.

| Phase | Milestone | Plans Complete | Status | Completed |
|-------|-----------|----------------|--------|-----------|
| 1. WSI Viewer | v0.3 | — | Complete | 2026-09-20 |
| 2. WSI Image Processing | v0.3 | — | Complete | 2026-09-20 |
| 3. Feature Extraction, MIL & Inference | v0.3 | — | Complete (real training blocked → Phase 7) | 2026-09-23 |
| 4. Feasibility spikes & repo hygiene | v1.0 | 4/4 | Complete    | 2026-10-12 |
| 5. Training & evaluation contracts | v1.0 | 17/17 | Complete    | 2026-10-12 |
| 6. TCGA-NSCLC cohort acquisition & QC | v1.0 | 22/22 | Complete    | 2026-10-15 |
| 7. Baseline MIL on real data | v1.0 | 32/32 | Complete    | 2026-10-17 |
| 8. Dual-path encoders & cohort features | v1.0 | 18/18 | Complete    | 2026-10-18 |
| 9. AGDPF-WSI fusion & Table-5 ablation | v1.0 | 28/28 | Complete    | 2026-10-19 |
| 10. Explainability & screening output UI | v1.0 | 39/39 | In Progress (XAI-03 deferred) | - |
| 11. Knowledge base, corpus & KG | v1.0 | 32/32 | Executed (verification pending) | - |
| 12. GraphRAG retrieval | v1.0 | 12/12 | Executed (verification pending) | - |
| 13. Grounded generation & safety engine | v1.0 | 10/10 | Executed (verification pending) | - |
| 14. Assistant service integration | v1.0 | 3/3 | In Progress (live R parts open) | - |
| 15. AI Insight, Q&A & PDF report UI | v1.0 | 3/3 | In Progress (held open: UI-05 + R rows) | - |
| 16. Vision held-out evaluation | v1.0 | 39/39 | Complete    | 2026-10-22 |
| 17. RAG, safety & systems evaluation | v1.0 | 40/48 | Closed dev-only 2026-10-29 (8 held-out plans deferred 2026-10-28; verification pending) | - |
| 18. Hardening, packaging & final docs | v1.0 | 29/38 | Complete (verification passed 6/6; UAT 2/2; SECURITY 102/102 closed; 9 plans superseded by the 2026-10-28 de-scope, not executed) | 2026-11-03 |
| 19. Pathology encoder & context-MIL base | v1.1 | 6/8 | In Progress (Hung: 19-01..04, 19-07, 19-08 done; 19-05/19-06 notebooks authored; dev-only summary stub recorded 2026-11-13 to unblock K-04, Kaggle run results not recorded here; 19-S1/ADR-74 accepted 2026-11-15; 19-S3/ADR-76 and TV3 plans remain pending) | - |
| 20. TransMIL vs MambaMIL | v1.1 | 0/TBD | Not started | - |
