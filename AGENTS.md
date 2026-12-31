# AGENTS.md — AI Coding Entry Point

> **Reading order:** this file → `docs/TODO.md` (its "v1.0 status" section first) → task-specific docs.
> The project-level account of what v1.0 shipped, at which honesty level, is the final report [`docs/v1-report.md`](docs/v1-report.md)
> (Vietnamese; its first part exists from plan 18-29 and the rest follows in 18-32 and 18-34, so until it is complete read "v1.0 status" in `docs/TODO.md`).
> For milestone v1.0 work, also read `.planning/STATE.md` → `.planning/ROADMAP.md`, then
> `.planning/phases/<NN-*>/<NN>-CONTEXT.md` for the phase in hand.
> Verify code before modifying; docs are navigation aids, not proof.

## Project

Cancer subtyping from histopathological whole-slide images (WSI). Roadmap
(canonical: `docs/PLAN.md`):
1. WSI Viewer ✅
2. WSI Image Processing ✅ (tissue detection, ROI, patches)
3. Feature Extraction, MIL & Inference ✅ engineering · real-data training done in Phase 7 (below), held-out test accessed once in Phase 16 (below)
4–18. **Milestone v1.0 "ClinicGraphRAG-WSI"** (planned 2026-09-28; Phases 4–5 done, Phase 6
   TCGA-NSCLC cohort acquired and QC-complete: 150 slides, DATA-06 Partial; Phase 7: V0 trained,
   calibrated and registered under pre-registered protocol v3, its CV model-selection estimate is
   ROC-AUC 0.739 (corrected 95 % CI 0.624-0.855), held-out test then not yet evaluated (evaluated once in Phase 16);
   report `docs/phase7-report.md`, ADR-36..38; Phase 8: ConvNeXtV2-T and Swin-T features extracted for all
   150 cohort slides next to the ResNet-50 caches, N/N, no classification claim for any encoder; report
   `docs/phase8-report.md`, ADR-39; Phase 9: `dual_path_abmil` V1–V5 trained next to V0 in a Table-5 ablation on the
   identical frozen folds, V4 (ConvNeXtV2-T + Swin-T with channel attention) registered and deployed by pre-registration,
   its CV model-selection estimate is ROC-AUC 0.824 (corrected 95 % CI 0.759-0.889) against V0 0.737 and H1-H3 report
   "no detectable difference at this sample size"; held-out test then not yet evaluated (evaluated once in Phase 16); ADR-40..42;
   Phase 10: explainability and the Screening tab, namely an attention heatmap over the viewer, a top-k patch gallery, a screening
   payload with a scope statement and model confidence "not severity or stage", a model card, backend-owned safety texts and typed
   EN/VI i18n (VI UNVERIFIED); real-slide UAT screenshots user-approved in 10-03, images 07 and 10-14 re-captured after the ghost-label fix and
   user-approved in 10-38; success criterion 2 re-measured in 10-37 after the reader-handle fix of the gap round 10-33..10-39: frame half MET at
   DPR 1 and 2, tile half NOT MET (cmu1 ratio 1.216, dense 1.497, limit 1.10; 10-30 had 16.43 and 1.63), XAI-03 stays Pending, a debug session on
   the residual tile-latency tail is next; ADR-43..45;
   Phase 11: knowledge base, corpus & KG — 21 sources active (EN-only v1, BYT pending acquisition), normalised at
   norm-1.1.0, KG v1 (52 nodes, 81 active + 1 retired edges, reviewer HungPham-VNU; VI wording student-reviewed,
   not clinician-validated), real index `idx_8cf237528cb333ff` (270 chunks) built, verified and activated with
   digest-pinned bge-m3; corpus report `docs/corpus/corpus_report_2026.10.0.md`; report `docs/phase11-report.md`, ADR-49..53;
   Phase 16 (vision held-out evaluation): the site-disjoint test (30 patients, 5 institutions) was accessed exactly once (lock count 1,
   "test accessed 1 time(s)"); deployed V4 held-out ROC-AUC 0.8267 (95 % CI 0.6533-0.9600), accuracy 0.7667, V0 0.7156 (0.5111-0.8844),
   accuracy 0.6000, a held-out estimate that is descriptive only and cannot rank models; held-out attention checks for V0 and V4
   under the same access (attention is not explanation); the six registered cards carry the evaluated block and the UI shows it
   (EN/VI, user-approved screenshots; the attention lines re-captured at the 16-30..16-34 gap plan); report
   `docs/vision-heldout-report.md`, EVV-01..03 at L; no open gap items (a reasoned second access can be prepared after access 1 with
   `--new-test-access --reason`, proven on synthetic worlds only, gap plans 16-35, 16-36 and 16-38; the review-fix round was confirmed by the user at 16-39);
   Phase 17 (RAG, safety and systems evaluation): dev-only closure (user de-scope 2026-10-28): the in-house harness
   `experiments/eval_rag.py` plus `wsi_ai.evaluation` ran on the development split only; the held-out campaigns 17-41..17-48 are
   deferred and never run (no `rag_gold_v1` or `safety_v1` lock exists, test access count 0; the joint freeze 48fcac9 is unchanged);
   the dev relevance and safety labels are AI/script-made (ADR-64), not human or clinician-validated, so every number is a dev decision
   metric; retrieval defaults and bge-m3 kept, four router limitations and a CJK guard gap ship (`docs/TODO.md`, "Phase 17"); the NLI
   evaluator runs in the isolated `experiments/.venv-eval` (`docs/DEV_GUIDE.md`); EVR-01..EVR-06 stay open at no level above
   IMPLEMENTED; the eval-env NLI tests and the `-m ollama` live Selene test pass; no systems number and no `docs/phase17-report.md` exist; dev aggregates in `docs/phase17-dev-summary.md`; ADR-63..70;
   Phase 13 (grounded generation and safety engine): I+S closed through 13-08 on FakeProvider plus fixture packs
   (providers, grounded_input/1, prompts plus cite-enum schema, sanitiser plus router with terminal path, rules_v1
   engine with repair plus fallback, v1 texts, answer/1.0 renderer, identity plus cache seam, audit plus replay,
   run_generation plus the 14 T-INJ scenarios and version pins; GEN-02/03/04 and SAFE-01..06 at I,S; live CLI plus
   -m ollama suite pending human-gated 13-09; ADR-46..48) — re-implements
   `docs/s44163-026-01492-w.pdf` on WSI:
   - TCGA-NSCLC data;
   - dual-path fusion MIL;
   - an LLM/RAG layer with safety rules;
   - Insight, Q&A and a PDF report;
   - evaluation.

   **Plan: `.planning/ROADMAP.md`** (GSD). State: `.planning/STATE.md`. Decisions:
   `.planning/research/SUMMARY.md`. Supersedes the old future Phases 4–5.
19–20. Pathology encoder Phikon-v2, shared `context_mil`, TransMIL vs Bi-Mamba: executed, `docs/phase19-20-report.md`, ADR-74 and ADR-75
21. PathText evaluation and demo rehearsal: executed except two items (`docs/TODO.md`, "Phases 20D–21")
22–23. Web app (library, URLs, one-click analysis), then upload, sign-in, HTTPS and Docker: complete, `deploy/README.md`; decision drafts in
   `.planning/phases/22-*` and `23-*`, not numbered yet
24. ABMIL on Phikon-v2 (P1, `tcga_nsclc_p1_abmil_phikonv2_v1`) is the application's default model since 2026-12-30; V4 stays selectable and
   stays the model of the frozen v1.0 release. Evidence, limits and how to go back: `docs/phase24-abmil-p1.md`.
v2. Dataset management, dataset improvements and analysis history (future; upload was done in Phase 23)

**v1.0 status (2026-10-29).** The goal of v1.0 is an end-to-end course-project demo with honest documentation. Phase 18 was
de-scoped on 2026-10-28 to that goal: the scripted clean-checkout reproduction, the profiling and performance fixes, the lint
clean-up (the ruff gate is non-gating) and the `gold.py` decision are deferred, and so are the Phase 17 held-out campaigns
17-41..17-48. Levels per requirement group, the open items and the deferred plans are in `docs/TODO.md` ("v1.0 status",
"Deferred after the 2026-10-28 de-scope"); the honesty legend is in `README.md`. Nothing synthetic is described as performance.

## Tech stack (verified 2026-09-23)

| Layer | Stack |
|-------|-------|
| Backend | FastAPI + OpenSlide + DeepZoom + Pydantic v2; SQLite job store; worker subprocesses |
| Frontend | React 18 + TypeScript + Vite 5 + OpenSeadragon 4.1 |
| AI | `wsi_ai`: OpenCV/scikit-image/NumPy/HDF5/scipy (statistics); `[ml]` extra: PyTorch 2.14 + torchvision + timm + safetensors (workers only); `[rag]` extra: qdrant-client (`:memory:` hydration, lazy) + networkx (KG runtime, lazy); `httpx` for the Ollama and GDC clients; `[rag-build]` extra: beautifulsoup4 + lxml + pypdf (Phase 11 normalisers); `[report]` extra: WeasyPrint + Jinja2 (PDF report worker) |
| LLM | Ollama on loopback: `qwen2.5:7b-instruct-q4_K_M` (generation) and `bge-m3:567m` (embeddings), digest-pinned; the app never pulls a model |
| Tests | pytest (wsi_ai, backend, experiments), vitest, Playwright |
| Runtime | Python ≥3.11,<3.15 · Node 18+ · libopenslide0 3.4.1 · optional CUDA GPU |

## Repository map

```
src/backend/app/        FastAPI: core/config.py, schemas/, services/, api/routes/, errors.py, main.py
  services/             slide_registry, slide_manager, tile_service, tissue_service,
                        patch_service, analysis_service (Phase 3; Phase 10 require_fresh_inference), job_service (Phase 3)
                        Phase 10: explainability_service, screening_service, render_cache (ByteLRU, WSI_EXPLAIN_CACHE_BYTES)
  api/routes/           Phase 10: explainability.py, screening.py, assistant.py (schemas/explainability.py, schemas/assistant.py)
src/backend/scripts/    make_synthetic_wsi.py, perf_check.py, seed_e2e_fixture.py (Phase 10: the one E2E seeder, --root DIR;
                        Phase 15: --only NAME plus processed_dir in fixture.json)
                        Phase 15: app/api/routes/reports.py, app/services/report_service.py, app/schemas/reports.py
                        (five report routes, R-47-first service, reconciled history)
src/backend/tests/      backend suite (counts: see "Development commands"); test_docs_consistency.py guards the docs, test_import_guard.py the API process imports
deploy/                 Phase 23: Docker images, compose files and the HTTPS front door for a shared deployment (README.md there);
                        backend side: services/upload_service.py, services/auth_service.py, auth_middleware.py, auth_cli.py
src/ai/wsi_ai/          imaging/ features/ models/ tasks/ training/ evaluation/ inference/ workers/ runtime/
                        datasets/ (TCGA-NSCLC cohort, Phase 6), privacy.py (identifier scans)
                        evaluation/refit_rule.py (protocol-v3 fixed-epoch refit rule + chance-level guard, ADR-38)
                        text/normalize.py (Phase 11: shared EN/VI text normalisation + alias keys, API-safe)
                        knowledge/ (Phase 11: errors/settings/canonical/ids/registry/glossary/index_files/payload
                        [API-safe], guards/fetch/sources/cli, normalizers + dosage/quarantine, chunking/quotes/kg,
                        embedders/identity/index_store/_index_checks/index_build/audits/report/index_refs, testing/)
                        retrieval/ (Phase 12, ADR-54..55: request/templates/linking/forbidden_terms/query_formulation,
                        embedding/vector_store/index/kg_runtime/fusion/provenance/selection/evidence_pack/retriever/cli,
                        knowledge_io seam-only Phase 11 reach, testing/{synthetic,regen_golden}; torch-free, qdrant_client
                        lazy in QdrantMemoryStore, networkx lazy in kg_runtime; never imported by the API process)
                        evidence_io.py (Phase 12: the only evidence.json I/O, stdlib-only, API-safe)
                        evaluation/gold.py (Phase 12, ADR-56: gold-set/1.0 + qrels/1.0 tooling — find-quote/resolve/
                        validate/split/freeze/stats; drafts under git-ignored data/eval/gold_v1_drafts/)
src/ai/wsi_ai/         Phase 10: visualization/ (heatmap, colormaps; torch-free), generation/ (Phase 10: safety_texts.py + texts/safety_texts.v0.yaml; extended by Phase 13, see below),
                        evaluation/attention_checks.py (torch-free numerics), inference/attention_probes.py (torch, workers and experiments only),
                        inference/synthetic_fixture.py (seeded synthetic inference writer)
                        generation/ (Phase 13: torch-free grounded generation — pipeline, providers, grounding, prompts,
                        sanitize/router, safety engine, texts, contract/render, identity/cache/audit, ADR-46..48)
                        reporting/ (Phase 15: snapshot/references/formatting/parity/paths API-safe; fonts/fetcher/assets/
                        renderer/render_weasy/job worker-only; templates/ plus vendored Noto fonts; pdf_checks CLI)
src/ai/tests/           wsi_ai suite (counts: see "Development commands"); run it alone
knowledge/              Phase 11 registry (git): sources.yaml, sources.lock.yaml, reviews/ (+ approvals/), glossary/,
                        firstparty/, kg/, CHANGELOG.md, README.md
                        queries/templates.yaml (Phase 12: query-templates/1.0, qf-1.0.0; sha pinned in
                        src/ai/tests/fixtures/retrieval/version_pins.json)
                        eval/gold_v1/ (Phase 12, frozen 2026-10-21, reviewer HungPham-VNU, ai_assisted — cite the
                        manifest authorship_label, never retype it; "not clinician-validated" always)
src/frontend/src/       features/{wsi-viewer,processing,analysis,...}, services/api.ts
                        Phase 22: routes.ts (every slide, view, results section and model has a URL), pages/ (LibraryPage, SlideWorkspace,
                        NotFoundPage), theme tokens (light default, dark switch), features/analysis/AnalyzeCard.tsx (one-click analysis, cancel);
                        tabs Analyze / Results / Advanced keep the ids processing / screening / analysis
                        Phase 23: features/upload/ (one upload at a time, kept across pages), features/auth/ (sign-in page, session end)
                        Phase 15: features/assistant/ (ReportPanel, QAChat, InsightPanel, AnswerRenderer, EvidenceDrawer),
                        scripts/export-i18n.ts (VI packet catalogue export)
                        Phase 10: i18n/ (typed en.ts and vi.ts, formatPercent, I18nProvider), features/screening/ (ScreeningTab, deriveScreeningState,
                        heatmap and gallery components), features/wsi-viewer/heatmapLayer.ts, components/Tabs.tsx
src/frontend/tests/browser/  Playwright: global.setup.ts starts four backends (clean :8000/:4173, seeded :8001/:4174, llm-offline :8002/:4175, index-missing :8003/:4176); projects clean, seeded, llm-offline and index-missing (needs Node 20+; counts: see "Development commands")
experiments/            prepare_features.py, train_mil.py, register_model.py, configs/ (release_v1.yaml: the release freeze), benchmarks/,
                        spikes/, tests/, eval_rag.py + eval_rag_cmds/ (Phase 17 harness), datasets/tcga_nsclc/ (cohort CLIs),
                        requirements-eval.{in,lock} (the isolated evaluation environment); counts: see "Development commands"
                        Phase 15: benchmarks/benchmark_report_render.py (report_render.json, SYNTHETIC-TESTED rows),
                        i18n/vi_review_scope.yaml plus build_vi_review_packet.py (554-item VI packet)
                        Phase 7: freeze_cv_split.py, run_cv.py (+ --pilot-g, --record-pilot-g, --record-refit-rule),
                        analyze_cv.py, refit_model.py, register_model.py --dry-run (prints the exact card, writes nothing)
                        Phase 9: run_ablation.py (--preflight/--estimate/--stage cv|analyze|sensitivity|refit|freeze),
                        stats_compare.py, verify_inference.py, configs/ablation_table5.yaml
                        Phase 10: attention_checks.py (development split only), benchmarks/heatmap_overhead.py (tile-latency gate)
                        Phase 12: benchmarks/retrieval_real_smoke.py (fresh-process R repeats, hashes-only record;
                        human-approved Ollama + free GPU) + benchmarks/retrieval_real_smoke.json (committed
                        REAL-VERIFIED mechanics record, IDs/counts/hashes only)
src/ai/wsi_ai/models/   dual_path.py (`dual_path_abmil`, V1-V5); evaluation/wording.py (small-n comparison wording)
src/ai/wsi_ai/          Phase 18 modules (all torch-free): release.py (release manifest, frozen-tree hash, `check`/`freeze` CLI, ADR-72),
                        maintenance.py (`prune-tmp`, `du` over the data root), committed_json.py (the one write path of every committed
                        JSON: schema key, leak scan before write, atomic publish), evaluation/report_sources.py (number provenance of
                        the final report); runtime/paths.py is the one source of every data directory
docs/                   PLAN, TODO, ARCHITECTURE, DECISIONS, DEV_GUIDE, phase reports (v1-report.md: first part by 18-29, completed by 18-32 and 18-34)
                        corpus/corpus_report_2026.10.0.md (Phase 11 REAL-VERIFIED report, metadata and counts only)
requirements/           constraints-linux-py312.txt (exact pins of the verified venv, generated by freeze_constraints.py, never hand-edited)
scripts/                bootstrap.sh (venv + editable installs + doctor, installs packages only), run_demo.sh (runtime doctor, API and UI on loopback)
src/backend/scripts/    doctor.py, collect_test_counts.py, demo_smoke.py, freeze_constraints.py, profile_api.py, perf_triage.py (plus the Phase 1-15 scripts above)
experiments/datasets/   tcga_nsclc/ cohort CLIs (build_selection, probe_headers, download, qc_slides)
data/ (local-only)      everything git-ignored except data/raw/README.txt (test_repo_hygiene.py); layout: raw/, processed/<slide_id>/,
                        splits/, models/ (registry, encoders, evaluators), jobs/, assistant/ (assistant.sqlite3, audit.sqlite3),
                        eval_locks/, logs/, knowledge/{raw,staging,normalized}/, indexes/rag/ (idx_*/, .tmp-*, .lock-*, active.json)
```

## Critical conventions

- **Formats:** `.svs`, `.tif`, `.tiff`. **Coordinates:** level-0 WSI pixels, top-left origin.
- **IDs, never paths, in APIs:** `slide_id` (`wsi_ai.slide_identity`), `extraction_id`,
  `feature_id`, `model_id`, `inference_id`, `job_id`.
- **MPP/magnification** from metadata only; never assume 40× or level = magnification.
- **One implementation:** algorithms/models live in `wsi_ai`; backend orchestrates,
  `experiments/` imports. The FastAPI process must not import torch (tested).
- **Model text is never rendered as HTML; citations come only from registry metadata:**
  answers render as text nodes plus citation chips from `attribution.citation`
  (verbatim, never composed); no `dangerouslySetInnerHTML`, no markdown renderer
  (CI-gated).
- **Heavy AI work** runs only in worker processes (`wsi_ai.workers.analysis_worker`),
  each owning its OpenSlide handles and CUDA context; max 1 concurrent by default.
  Assistant work (retrieval, generation, PDF) runs only in lane-scheduled worker jobs
  (`insight_report`/`insight_followup` gpu, `report_pdf` cpu); the API serves only
  validated results plus router-terminal answers, and imports neither torch, nor
  `wsi_ai.retrieval`, nor test doubles (import-guard tested, ADR-25).
- **Phase 2 manifests** are read/written only via `wsi_ai/imaging/patch_manifest.py`.
- **Feature caches** are keyed by slide version + manifest fingerprint + encoder weights
  + preprocessing; written atomically; row i == manifest row i.
- **Encoders (Phase 8 registered three ImageNet encoders):**
  `resnet50_trunc_imagenet` (default, 1024-d, BSD-3, the V0 baseline),
  `convnextv2_tiny_in22k_imagenet` (768-d, **CC-BY-NC-4.0, non-commercial use only**) and
  `swin_tiny_in22k_imagenet` (768-d, MIT). Phase 19 added a fourth, `phikon_v2` (1024-d, a pathology foundation model, **non-commercial
  use only**), the encoder of P1 and M1. Weights are installed explicitly with
  `python -m wsi_ai.features.weights {download,accept,status}`, never auto-downloaded and never
  committed. ConvNeXtV2 needs `--accept-license cc-by-nc-4.0` (or `weights accept`), recorded in a
  sha-bound, git-ignored `LICENSE_ACCEPTED.json`; **the non-commercial restriction propagates to
  every checkpoint trained on its features**. `timm` and `safetensors` are in the `[ml]` extra only,
  imported lazily inside worker processes (the API stays torch- and timm-free). Several caches of one
  extraction are produced by `extract_features_multi` (one patch read, one cache per encoder,
  every cache is finalised before any is published; an error between publishes can leave a subset,
  each individually valid and reused on rerun); the API takes `encoder_ids` (legacy `encoder_id` still
  accepted). Since Phase 9 (09-08, 09-09) the pipeline, worker, API and AnalysisPanel serve dual-path models:
  one inference job per predict, keyed by the composite `bag_feature_key`, and the panel opens on the deployed model.
- **`dual_path_abmil` (Phase 9, ADR-41):** two frozen ImageNet encoders (contract 1.1 roles `cnn` = ConvNeXtV2-T,
  `transformer` = Swin-T) are fused per patch inside the ABMIL instance encoder (per-branch LayerNorm + Linear 768 to 256,
  then `concat` V3, `concat_channel_attention` V4 or the parameter-matched `concat_residual_mlp` V5), so the chunked
  two-pass pooling stays exact. V1/V2 are the single-branch variants; V6/V7 are not implemented (optional). Parameter counts
  are pinned (V0 328,835; V1/V2 330,627; V3 594,563; V4/V5 627,875). `attention.h5` schema 1.1 stores exact per-patch
  `class_contribution [N,C]` (columns sum to the logits) and, for V4, `channel_gate_mean`; `result.json` 1.1.0 carries
  `encoder_ids` and `feature_cache_ids`. `INFERENCE_PIPELINE_VERSION` was bumped exactly once, to `1.1.0` (09-02, ADR-40).
  Fusion models are registered through `register_model.py --ablation-run [--deployed]`; the deployed variant is fixed by the
  frozen protocol (V4), never chosen from the results. Every ablation number is a CV model-selection estimate on the
  120-slide development set; wording comes from `wsi_ai.evaluation.wording` (no "better/outperforms/significant" unless
  the confirmatory rule holds); the ConvNeXtV2 non-commercial licence propagates to V1, V3, V4 and V5.
- **Explainability and screening output (Phase 10, ADR-43..45):** every heatmap and screening route calls
  `AnalysisService.require_fresh_inference` first (stale 409, hidden synthetic or unknown 404) and the API stays torch-free
  (one import guard, `test_api_process_does_not_import_torch`, covers every route). Every surface that shows an attention map
  carries "association, not localisation" from the backend safety texts (`/api/assistant/safety-texts`, 12 keys; the frontend
  never types a safety text), never describes a region as a tumour, and shows no confidence band unless the model card defines
  thresholds. The scope statement of the Screening tab comes from the safety texts, not from the card. UI strings go through the
  typed catalogue (`i18n/en.ts`, EN byte-identical on migration) and probabilities through `formatPercent`, pinned to the shared
  fixture `src/ai/tests/fixtures/confidence_format_cases.json`; Vietnamese is **UNVERIFIED** until a medical translator reviews it
  (Phase 15). `experiments/attention_checks.py` accepts the development split only (`--split test` exits 4, no unlock path).
  `WSI_EXPLAIN_CACHE_BYTES` and `WSI_API_PROXY_TARGET` are documented in `docs/DEV_GUIDE.md`.
- **Generation (Phase 13, ADR-46..48):** every `wsi_ai.generation.*` module stays torch-free at import
  (subprocess-tested, `wsi_ai.retrieval` included); three separate test gates — `WSI_ALLOW_SYNTHETIC_MODELS`
  (model provenance only), `WSI_ALLOW_FAKE_LLM` (doubles; implies fixture evidence), request-only
  `allow_fixture_evidence` (no env/CLI surface, production never sets it); `ins_`/`ans_` hash the full component set
  and cache hits need exact equality; raw LLM text lives only in the gated audit row; version pins fail on unbumped
  changes or unlisted `safety/` files; nothing Fake/fixture/synthetic is described as performance and every VI string
  stays UNVERIFIED.
- **Models:** only from the trusted registry (`WSI_MODELS_DIR`), `weights_only` loading,
  contract-checked. No trained model → "Model unavailable — training/checkpoint required."
- **Labels:** explicit task config + validated CSV; never inferred; patient-grouped splits;
  test set evaluated once. Synthetic fixtures must never be reported as performance.
- **TCGA names/paths never exposed; outputs use `patient_key`; public payloads go through
  `wsi_ai.privacy`.** Barcodes, GDC UUIDs and slide file names exist only under
  `data/raw/tcga_nsclc/**` and in memory; docs, committed files, CLI output and API bodies carry
  counts, `slide_id` and `patient_key` (`wsi_ai.tasks.labels.patient_key`). The acknowledgement
  and citation texts come from `wsi_ai.datasets.tcga_nsclc` constants, never retyped.
- **Paths come from `WSI_*` (absolute only) or the repo root (`wsi_ai.runtime.paths`);
  never CWD-relative.** Probe: `python -m wsi_ai.runtime.paths --json`.
- **Knowledge curator tools never run at app start or request time.** `sources fetch/pin/check`,
  `normalize`, `kg` and `index build/verify/activate` are curator/CI CLIs (`wsi_ai.knowledge.*`);
  only `--file` may be CWD-relative (a user input file), directory flags resolve against the repo root.
- **Retrieval runs in workers and the CLI only — never at app start or request time.**
  `python -m wsi_ai.retrieval.cli {search,open,formulate,link,check-templates}` and the gold CLI
  (`python -m wsi_ai.evaluation.gold {find-quote,resolve,validate,split,freeze,stats}`) hold no state
  outside their process; the FastAPI process never imports `wsi_ai.retrieval` (tested). Non-synthetic
  `search` is refused before the gold freeze (`gold_not_frozen`, `--before-gold-freeze` override recorded
  in `run.json`); `--gold-split test` is always refused (test split belongs to Phase 17). No pack, run file
  or committed record carries chunk text, quotes, question text, paths or internal ids — counts, `chunk_id`,
  `source_id`, statuses, reason codes and hashes only. Nothing synthetic is reported as retrieval quality;
  every gold mention cites the manifest `authorship_label`, never a hand-typed label.
- **Every GPU consumer holds the lease** (`gpu_session`: lease, then unload Ollama, then check headroom, then CUDA init, in
  that order; R-02, R-26); each CLI family has its own exit table — Phase 5 CLIs exit 5 for
  `gpu_busy`, the knowledge and retrieval CLIs (Phases 11/12) exit 4 for `gpu_busy` /
  `gpu_lease_unavailable` / `llm_unavailable` and 5 for internal errors — so scripts
  must match on `error_code: "gpu_busy"`, never on the number; never a silent CPU
  fallback (user decision 2026-10-17, 11-01 row Q3).

### v1.0 rules (Phase 18; the list is guarded where a test is named)

- **API process imports.** The FastAPI process never imports `FORBIDDEN_MODULES` (`torch`, `torchvision`, `timm`, `qdrant_client`,
  `weasyprint`, `transformers`, `sentence_transformers`, `safetensors.torch`) nor the worker, retrieval and test-support modules of
  `ABSENT_MODULES`; both tuples live in `src/backend/tests/test_import_guard.py` and run in clean subprocesses.
- **`knowledge/` holds no third-party text over 300 characters:** every YAML/JSON string scalar outside `firstparty/` and every
  Markdown quote paragraph is at most 300 characters, and no source bytes are committed (tree guards G1-G4, ADR-49).
- **The app never pulls or downloads.** No `ollama pull`, no `/api/pull`, no weight, model or data download at app start or request
  time; those are user actions or curator CLIs (`docs/DEV_GUIDE.md` section 14). `scripts/bootstrap.sh` installs packages only.
- **Paths come from `wsi_ai.runtime.paths`, never the CWD** (R-25); an environment path is absolute or it is refused.
- **Identifiers (R-27, R-28).** Only `patient_key` identifies a patient: no barcode, GDC UUID or slide file name in any output, doc,
  committed file or log. Every public payload and every committed JSON is leak-checked with `wsi_ai.privacy` (`wsi_ai.committed_json`
  is the one write path of committed JSON); `test_docs_contain_no_absolute_paths_or_barcodes` covers the docs.
- **Fixture sources (R-32).** Fixture corpus sources use the prefixes `synthetic_` and `evalfixture_` with `flags.synthetic: true`;
  the only switch that admits them is `WSI_ALLOW_SYNTHETIC_CORPUS=1`, and production refuses them.
- **The `ollama` pytest marker (R-33).** Live-model tests carry `-m ollama` and are deselected by default (`addopts`); select them with
  the marker, never with `-k ollama`.
- **Every data directory is isolated in tests (R-40).** Tests point `assistant_dir`, the audit and job stores, `processed_dir`,
  `models_dir` and the index directory at tmp copies; a session guard fails if the real `data/assistant/*.sqlite3` or `data/jobs` change.
- **The held-out test lock.** The test split is opened only through `wsi_ai.evaluation.test_lock` (`status` prints the count). The vision
  test was accessed once (Phase 16); the Phase 17 RAG and safety locks were never spent. Never spend or reset a lock unasked.
- **Raw LLM output is never served.** Raw model text lives only in the gated audit row; the API serves validated `answer/1.0` bodies or
  router-terminal templates. **The fixed safety blocks (disclaimer, urgent-first, treatment frame) are code-owned** texts, never
  model-composed and never typed by the frontend.
- **The release freeze (ADR-72).** `experiments/configs/release_v1.yaml` freezes the files of `wsi_ai.release.DEFAULT_FROZEN_PATTERNS`.
  A frozen file changes only through `python -m wsi_ai.release freeze --reason "..."` after the user approves the semantic change
  (U-7) and the affected Phase 17 subset is re-run; `python -m wsi_ai.release check` needs a reachable Ollama for its live-identity check.
- **`.env.example` is user-edited.** Agents and tests never read or edit `.env*`; a new setting is documented in `docs/DEV_GUIDE.md`
  section 10 and the user copies it.
- **ADR numbering.** ADRs in `docs/DECISIONS.md` are numbered contiguously (`test_adr_numbers_unique_and_contiguous`); check the highest
  number before adding one, and never reuse a number from another branch.
- **Docs follow the code.** `src/backend/tests/test_docs_consistency.py` compares the API table, package table, settings table, `WSI_*`
  keys, error codes, ADR references, README notices, relative links and host paths with the code; run it after any docs change.
- **Counts live in one block.** Suite counts appear only in "Development commands" below, as a measured snapshot of one host; do not
  copy them elsewhere.

## Development commands (verified)

Run each suite alone, from its own directory, with the venv interpreter by an **absolute** path (`$PY`): with a relative
interpreter such as `../src/backend/.venv/bin/python`, `sys.executable` keeps the `..` segment and
`experiments/tests/test_eval_rag_generation_cli.py::test_nli_runtime_missing_exit_4_cli` fails for that reason alone
(`docs/DEV_GUIDE.md` section 11). Set `TMPDIR` to a disk-backed directory: the suites write several GB.

```bash
REPO="$(git rev-parse --show-toplevel)"; PY="$REPO/src/backend/.venv/bin/python"
cd "$REPO/src/backend" && .venv/bin/pip install -e "../ai[ml,dev]" -e ".[dev]"
"$PY" -m wsi_ai.features.weights download --encoder resnet50_trunc_imagenet --dest "$REPO/data/models/encoders"
cd "$REPO/src/backend" && TMPDIR="$HOME/.cache/wsi-pytest-tmp" "$PY" -m pytest         # <!-- count:backend -->927<!-- /count --> passed, 0 failed; the skips need real .svs or encoder weights; the `-m ollama` live tests deselect by default
cd "$REPO/src/ai"      && TMPDIR="$HOME/.cache/wsi-pytest-tmp" "$PY" -m pytest         # <!-- count:wsi_ai -->5515<!-- /count --> passed, 0 failed; run it alone (load-sensitive timing tests)
cd "$REPO/experiments" && TMPDIR="$HOME/.cache/wsi-pytest-tmp" "$PY" -m pytest tests   # <!-- count:experiments -->1127<!-- /count --> passed, 0 failed; about 82 min
cd "$REPO/src/frontend" && npx vitest run && npx tsc --noEmit && npx vite build   # <!-- count:vitest -->602<!-- /count --> passed, tsc clean, build ok
cd "$REPO/src/frontend" && npx playwright test                    # <!-- count:playwright -->33<!-- /count --> passed (clean + seeded + llm-offline + index-missing; Node 24) - needs Node 20+; build first: the previews serve dist/; run in the foreground
cd "$REPO/src/frontend" && npx playwright test --project=seeded screening.spec.ts   # one project (use the equals form; --project takes a list: clean | seeded | llm-offline | index-missing)
cd "$REPO/src/backend" && .venv/bin/uvicorn app.main:app --reload # + npm run dev in src/frontend
```

Counts: every number of passed tests quoted in this file, in `docs/DEV_GUIDE.md` and in `docs/TODO.md` sits in a `count:<suite id>` marker
(an HTML comment before the number), and `test_quoted_test_counts_match_record` (`src/backend/tests/test_docs_consistency.py`) compares each
with `docs/test-counts.json`, the record written by `src/backend/scripts/collect_test_counts.py` from the suites' own reporter files. Skip,
failure and lint counts are in the record only; never type a suite count without a marker.

**The two split-pin tests pass through a recomputed proof (ADR-73).** After the `data/` tree was restored, the CV split files were
re-derived (commit `c5cb694`: the same slides, folds and test set, but a different file sha). `test_ablation.py::test_real_ablation_config_is_pinned_and_materialises`
and `test_evaluate_test.py::test_real_heldout_plan_is_pinned` now accept a re-derived split file only through
`cv_common.rederived_original_split_sha`, the recomputed equivalence proof, so no frozen file, Phase 16 record or data file changed
(ADR-73, plan 18-35). Without the git-ignored record the new ablation proof test skips with its reason, and the held-out plan test
then fails. The record `docs/test-counts.json` shows every gating suite at 0 failed and 0 errors (plan 18-37), so the DOC-04 aim "all suites green" is met
at I,S; the final `collect_test_counts.py --check` on the final commit is plan 18-38. Two tests depend on how the suite is run: `test_heatmap_overhead`
(pacing; run the suites one at a time) and the NLI test above (needs the absolute `$PY`).

Demo: `bash scripts/bootstrap.sh --python <python3.12> --with-frontend`, then
`"$PY" src/backend/scripts/doctor.py --scope runtime`, then `bash scripts/run_demo.sh` (loopback only; `docs/DEV_GUIDE.md` section 14).

TCGA-NSCLC cohort CLIs (Phase 6; flags, order and operating rules in `docs/dataset-tcga-nsclc.md`, decision ADR-35):

```bash
experiments/datasets/tcga_nsclc/build_selection.py {freeze,frame,draw,verify}   # metadata freeze, frame, draw [--dry-run], byte-verify
experiments/datasets/tcga_nsclc/probe_headers.py   {run,finalize}               # remote header probe (Range reads)
experiments/datasets/tcga_nsclc/download.py        {fetch,status,prune}         # resumable MD5-verified download; prune never deletes
experiments/datasets/tcga_nsclc/qc_slides.py       {run,add-failure,finalize}   # QC, Phase 7 failure intake, honest finalize
```

Phase 9 CLIs (flags, exit codes and the runbook in `experiments/README.md`; decisions ADR-40..42):

```bash
experiments/run_ablation.py --config experiments/configs/ablation_table5.yaml --preflight|--dry-run|--estimate
experiments/run_ablation.py --config ... --stage {cv,analyze,sensitivity,refit,freeze} --resume <run dir>   # one stage at a time
experiments/stats_compare.py --run-dir <run> [--render-report]   # H1-H3 corrected t + Holm, table5.json, REPORT.md
experiments/verify_inference.py --inference-id inf_...           # class contributions sum to the logits, rows == patch_count
```

Phase 10 commands (rules and exit codes in `docs/DEV_GUIDE.md`, "Phase 10"; decisions ADR-43..45):

```bash
src/backend/.venv/bin/python src/backend/scripts/seed_e2e_fixture.py --root DIR        # seven synthetic slides + fixture.json (ids only)
src/backend/.venv/bin/python experiments/attention_checks.py --model-id ID --inference-id inf_...   # dev split only; exit 4 on --split test
src/backend/.venv/bin/python experiments/benchmarks/heatmap_overhead.py --manifest data/processed/<slide_id>/<extraction_id>   # run alone
```

Run the `src/ai` suite on its own: the 20 s wall-time budgets in `tests/test_dual_path.py` and the request-recording test in
`tests/test_gdc_test_doubles.py` are load-sensitive and fail under parallel load.

Phase 11 knowledge CLIs (curator/CI only, never at app start or request time; flags and exit codes in `docs/DEV_GUIDE.md`, decisions ADR-49..53):

```bash
.venv/bin/python -m wsi_ai.knowledge.sources {validate,list,fetch,pin,check,diff,verify}   # registry + acquisition
.venv/bin/python -m wsi_ai.knowledge.cli {sources,normalize,kg,index} ...                  # umbrella: same implementations
.venv/bin/python -m wsi_ai.knowledge.cli index {build,verify,activate,list,prune,report,search}
```

Phase 12 retrieval CLIs (workers/CLI only, never at app start or request time; flags, gates and exit codes in `docs/DEV_GUIDE.md`, decisions ADR-54..56):

```bash
.venv/bin/python -m wsi_ai.retrieval.cli {formulate,link,check-templates} ...              # vector-free: no Ollama, no freeze gate
.venv/bin/python -m wsi_ai.retrieval.cli open [--index-id idx_...]                         # D-20 open + template check
.venv/bin/python -m wsi_ai.retrieval.cli search --label LUAD --intent next_steps ...       # gold-freeze gate, GPU lease, --out under experiments/runs/ only
.venv/bin/python -m wsi_ai.evaluation.gold {find-quote,resolve,validate,split,freeze,stats} # gold authoring (freeze needs sign-off + attestation + pins)
```

Details: `docs/DEV_GUIDE.md`, `experiments/README.md`.

## Updating context

- After a milestone: update `docs/TODO.md` + only the docs affected.
- If code and docs disagree: inspect code, fix the discrepancy, update docs.
- One source of truth per topic; link instead of duplicating.
- Never commit secrets, patient data, slides, embeddings, or checkpoints.
