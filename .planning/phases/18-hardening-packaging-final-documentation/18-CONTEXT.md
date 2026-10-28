# Phase 18: Hardening, packaging & final documentation - Context

**Gathered:** 2026-09-28 (reviewed 2026-09-29) (reconciled 2026-09-29)
**Status:** Ready for planning
**Milestone:** v1.0 ClinicGraphRAG-WSI · **Requirements:** DOC-01, DOC-02, DOC-03, DOC-04 · **Honesty target:** DOC-01 R (REAL-VERIFIED reproduction run and real-data profiling) · DOC-02 I · DOC-03 I · DOC-04 I+S · **Depends on:** Phase 16 (held-out vision results, updated model card), Phase 17 (RAG/safety/systems evaluation, `systems_v1.json`, `docs/phase17-report.md`, frozen config fingerprints). It also consumes artefacts of Phases 4–15 (listed in D-01). The cross-phase decisions R-25..R-40 (SUMMARY.md, 2026-09-29) apply to every script, test and document here and win over any older wording (D-05a). **De-scope 2026-10-28 (user-approved; dated note, the text below is kept as history):** Phase 17 closes on development evidence only (17-04 rescoped; the held-out campaigns 17-41..17-48 are deferred), so `experiments/benchmarks/systems_v1.json`, `systems/*.json` and `docs/phase17-report.md` are not produced in v1; Phase 18 consumes the joint freeze (48fcac9) and the dev-only 17-04 SUMMARY instead. Phase 18 keeps 14 of its 23 remaining plans for an end-to-end course demo and the docs (18-14, 18-20, 18-21, 18-24, 18-27, 18-25, 18-26, 18-28, 18-29, 18-34, 18-30, 18-01, 18-32, 18-02) and defers 9 (18-15, 18-16 and 18-31 scripted clean-checkout reproduction; 18-17, 18-18, 18-33 and 18-19 lint gate and the gold.py U-7 decision; 18-22 and 18-23 profiling and fixes), marked `status: superseded` with a `deferred:` note. DOC-01 closes at I (scripts plus doctor), not R; the ruff gate is recorded non-gating. Future Phases 19 (core model) and 20 (dataset) are not yet planned. Where the text below names those artefacts or plans, it describes the original plan.
**Reconciliation 2026-09-29:** applies SUMMARY R-41..R-51 from the cross-phase review (`.planning/reviews/2026-09-29-cross-phase/`, `18-REVIEWS.md`) and the now-existing 05- and 11-CONTEXT; these win over any older wording below. XR-06 (R-46): the reproduction checks the rebuilt index only through the public verifier/opener after publish; staged validation is internal to Phase 11's builder (D-24 R06). XR-13 (R-51): R05/R06 use Phase 11's exact `sources validate` + `sources verify` against `knowledge/sources.lock.yaml` and the `index build` directory flags, with read-only real raw inputs, temp normalized/index/`active.json` outputs, the cloned registry and lock, and no network; the former "UNVERIFIED Phase 11 CLI/env name" notes are replaced by 11-CONTEXT's exact names (D-01, D-22, D-24). R-42: every `WSI_*` directory value is absolute (D-05a).

<domain>
## Phase Boundary

**Delivers.** Phase 18 closes milestone v1.0. It takes over the scope of the former PLAN Phase 5 (performance and packaging). It adds **no new infrastructure**: no containers, services, Redis, Celery, Qdrant server or new runtime dependencies.

1. **Profiling and bottleneck triage.** Every measurement from the earlier phases goes into one budget table, `experiments/benchmarks/bottlenecks_v1.json`. Phase 18 adds only the three measurements nobody has taken yet: API endpoint latency, vision predict end to end, and slide-registry cost on the cohort layout. At most three **non-semantic** performance fixes are applied, each with before/after evidence.
2. **Hardening that is always applied:**
   - `/api/health`: re-verify that no path is served (Phase 4 HYG-03 already removes `data_dir`) and add `app_version`;
   - nested-directory slide discovery (Phase 6 deferred it here);
   - a path-leak test and an ID-fuzz test over every route;
   - a temp-dir cleanup and disk-usage CLI;
   - a bug-class lint gate.
3. **Packaging and a reproducible setup:**
   - version 1.0.0 everywhere;
   - a pip constraints file;
   - `scripts/bootstrap.sh`, `src/backend/scripts/doctor.py` and `scripts/run_demo.sh`;
   - a scripted **clean-checkout reproduction run**, whose results go to `experiments/benchmarks/repro_v1.json`.
4. **A release freeze.** `experiments/configs/release_v1.yaml` and a frozen-tree hash guarantee that nothing Phase 18 changes alters the configuration that Phases 16 and 17 evaluated.
5. **Documentation that matches the code:**
   - ARCHITECTURE, DECISIONS (ADR audit plus two new ADRs), DEV_GUIDE, PLAN (pointer), TODO, AGENTS and README;
   - these are enforced by `src/backend/tests/test_docs_consistency.py`;
   - suite counts are recorded in `docs/test-counts.json`.
6. **The final Vietnamese report `docs/v1-report.md`:**
   - the paper-vs-ours table, honesty levels per requirement, deviations P1–P11, limitations and the demo script;
   - every number resolves to an artefact through `[Sxx]` source IDs, checked by `experiments/check_report_sources.py`.
7. **A demo:** a deterministic choice of demo slides, pre-generated cached insights, and an API-level rehearsal in `experiments/benchmarks/demo_smoke_v1.json`.

**Not in this phase:**
- **No new model training, evaluation, corpus, KG or index content.** Phases 7–9, 11, 12, 16 and 17 own these. Phase 18 re-verifies their outputs by hash or determinism and never regenerates them semantically.
- **Re-doing work that Phases 4–17 own.** Phase 18 re-verifies and reuses the following:
  - from Phase 4: the health `data_dir` removal and the Phase 2 path-leak test (HYG-03, 04 D-14/D-15), the benchmark-JSON hygiene test (04 D-04), and the ADR-28 Ollama policy;
  - from Phase 5: the paths and GpuLease helpers (R-25/R-26);
  - from Phase 6: the privacy patterns (R-28), and the TCGA acknowledgement constants with their README section (R-39);
  - from Phase 16: the paper reference values;
  - from Phase 17: the published-report guards.
- **Changes to prompts, rules, router, retriever parameters, LLM runner options, checkpoints, calibration or `INFERENCE_PIPELINE_VERSION`** (bumped once, in Phase 9, R-08). The release freeze forbids them (D-03). A proposed semantic change becomes a v2 recommendation, or goes to the user under U-7 together with a re-run of the affected Phase 17 subset.
- **The Vietnamese medical wording review** (UI-05, Phase 15, Q-F). Phase 18 only reports its status.
- **New UI features.** This includes an About/licences page (Phase 15 deferred it as "docs polish"; v1 relies on the README plus the existing `AboutLicences` block), SSE streaming, a job cancel endpoint, upload and dataset management (all v2).
- **Git tag, milestone archive and codebase-map refresh:** `/gsd-complete-milestone`.
</domain>

<decisions>
## Implementation Decisions

### A. Inputs, release manifest and release freeze

- **D-01 Consumed artefacts:** Paths are the ones fixed by the owning phase's CONTEXT. CONTEXT files now exist for every Phase 04–17, including 05 and 11 (both reconciled 2026-09-29). Items still marked UNVERIFIED are names a CONTEXT leaves open, and the executor takes them from that phase's `NN-SUMMARY.md`. If an artefact is missing, its triage row becomes `not_measured` or its report row BLOCKED, naming the owner phase. **Nothing is estimated in its place.**
  - **Phase 4:**
    - `experiments/benchmarks/{llm_runtime, embedder_runtime, qdrant_memory, timm_encoders, gdc_download, weasyprint_vi, estimates_ledger}.json`, plus `llm_runtime_<slug>.json` on fallback;
    - ADR-26..ADR-30. ADR-29 is the go/fallback decision that fixes `llm.tag` (Qwen2.5-7B Q4_K_M, or the R-15 fallback). ADR-28 is the external, digest-pinned Ollama runtime.
  - **Phase 6:**
    - committed: `experiments/configs/tcga_nsclc_luad_lusc.yaml`, `SHA256SUMS.v1` and the runbook `docs/dataset-tcga-nsclc.md`;
    - git-ignored, under `data/raw/tcga_nsclc/`: `summary_v1.json`, `qc/qc_final_v1.json` and `_logs/download_status.json` (sub-paths per 06-CONTEXT).
  - **Phase 7:** `experiments/benchmarks/tcga_resnet_pilot.json` (patches/slide, read-wait share), and the registered `tcga_nsclc_v0_abmil_resnet50trunc_v1` with its `model_card.json` (`model-card/1.0`, 07 D-30/D-31).
  - **Phase 8:** `experiments/benchmarks/phase8_multi_encoder_{cmu1,tcga40x}.json` and `docs/phase8-report.md`.
  - **Phase 9:** `experiments/runs/<ablation>/stats/comparisons.json` and the registered V4.
    - V4 is `tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1` (09 D-26), and T1 still reads it from the registry.
    - The older spelling `tcga_nsclc_dual_path_abmil_v4_v1` is wrong and must not appear in any Phase 18 output.
  - **Phase 10:** `experiments/benchmarks/heatmap_frame_time.json` (overlay p95 at DPR 1 and 2) and `heatmap_overhead.json` (tile p95 under heatmap traffic).
  - **Phase 11** (11 D-11, D-36, D-41):
    - git-ignored: `data/indexes/rag/active.json` (`rag-active/1.0`), `data/indexes/rag/<idx>/index_manifest.json` (`index-manifest/1.0`, read with `wsi_ai.knowledge.index_files.read_index_manifest`), `data/indexes/rag/<idx>/corpus_report.json` (`corpus-report/1.0`), and the pinned raw documents under `data/knowledge/raw/<source_id>/<source_version>/`;
    - committed: `knowledge/sources.yaml`, `knowledge/sources.lock.yaml` (`sources-lock/1.0`, the pin source for R05) and `docs/corpus/corpus_report_<corpus_version>.md`.
  - **Phases 12–13:** `experiments/benchmarks/{retrieval_real_smoke, generation_live_smoke, rules_v1_fp_corpus}.json`.
  - **Phase 14:** `experiments/benchmarks/assistant_e2e_cmu1.json`.
  - **Phase 15:** `experiments/benchmarks/report_render.json`, and the UI-05 record `knowledge/reviews/language/vi_wording_v1.yaml` (or its BLOCKED state).
  - **Phase 16:**
    - `experiments/runs/<run_id>/test/{test_access.json, predictions.jsonl, metrics.json, calibration.json, comparisons.json, cv_vs_test.json}`;
    - `model_cards/<model_id>.{before,after}.json` and `REPORT.md` (16 D-28);
    - the committed aggregate `docs/vision-heldout-report.md`;
    - `experiments/configs/paper_reference_values.yaml` (16 D-31: paper values with page numbers).
  - **Phase 17:**
    - `experiments/benchmarks/systems_v1.json` and `experiments/runs/<run>/systems/*.json`; *(deferred 2026-10-28: not produced in v1, 17-44/17-47 deferred)*
    - `docs/phase17-report.md`; *(deferred 2026-10-28: not produced in v1, 17-47 deferred)*
    - the `rcfg_`/`gcfg_` fingerprints from `eval_rag.py freeze` (17 D-01);
    - the reconciled SUMMARY.md "Key numbers" (17 D-48).
- **D-02 `experiments/configs/release_v1.yaml`:** (committed; schema `release/1`; IDs, digests and sha256 values only; no absolute paths; no TCGA barcodes):
  ```yaml
  schema_version: release/1
  release: 1.0.0
  deployed_model_id: tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1  # 09 D-26; read from the registry
  baseline_model_id: tcga_nsclc_v0_abmil_resnet50trunc_v1  # per Phase 7
  model_weights_sha256: {<model_id>: <64hex>}               # == registry == Phase 16 evaluated sha (R-29)
  inference_pipeline_version: "<value after the single Phase 9 bump>"
  llm: {tag: qwen2.5:7b-instruct-q4_K_M, digest: "sha256:845dbda0…697e"}  # or the ADR-29 fallback entry
  embedder: {tag: bge-m3:567m, digest: "<from the active index manifest>"}
  index_id: idx_<16hex>
  kg_version: "<from index manifest>"
  rcfg_id: rcfg_<16hex>
  gcfg_id: gcfg_<16hex>              # Phase 17 D-01
  cohort: {gdc_release: "46.0", label_csv_sha256: <hex>, selection_sha256: <hex>}
  test_access_count: 1               # Phase 16
  frozen_tree: {algorithm: sha256-tree/1, sha256: <hex>, patterns: [...], history: [{at, reason}]}
  demo: {slides: [{slide_id, role}], languages: [en, vi]}   # D-44
  ```
  18-01 T1 creates it from the registry, the index manifest and the Phase 16/17 outputs.
- **D-03 Post-evaluation change policy (release freeze; ADR-B):**
  - **Allowed after the Phase 17 freeze:** non-semantic changes only (I/O, caching, HTTP headers, process lifecycle, frontend rendering, docs, tests, packaging).
  - **Forbidden without user approval (U-7):** anything that changes an identity or an evaluated behaviour: `feature_id`, `inference_id`, `model_id`/weights, calibration, `idx_`/`vec_`, `active.json`, `knowledge/**`, prompts/texts/rules/router/glossary versions, `LLM_SPECS` or runner options, retriever config (`rcfg_`), `eval_protocol.yaml`, the test split and lock state.
  - **Enforcement:** a torch-free `src/ai/wsi_ai/release.py` (dataclasses, stdlib + PyYAML):
    - `compute_frozen_tree(repo_root: Path, patterns: list[str]) -> FrozenTree(sha256: str, files: list[tuple[str, str]])`, where sha256 is taken over sorted `"<posix relpath>\0<sha256(bytes)>\n"` lines;
    - `load_release(path) -> Release`;
    - `check_release(repo_root, release) -> list[str]` (empty means ok). It checks three things:
      1. the frozen-tree hash;
      2. that `rcfg_`/`gcfg_`, recomputed with Phase 17's `records.config_fingerprint` over the current configuration, equal the Phase 17 frozen values. This proves that the shipped configuration is the evaluated one, not merely unchanged since T1;
      3. `INFERENCE_PIPELINE_VERSION`, `index_id` and, for each model, that registry weights sha256 == Phase 16 evaluated sha256 == release (R-29);
    - CLI `python -m wsi_ai.release check --release PATH` (exit 0/1) and `python -m wsi_ai.release freeze --release PATH --reason TEXT`. `freeze` rewrites only `frozen_tree` and appends to `history`.
  - **Non-semantic byte edits to frozen files** (for example the D-17 lint fixes) need a `freeze --reason` entry, the applicable D-04 evidence and a green check 2. U-7 approval is needed only when an edit is semantic or check 2 fails.
  - **Minimum patterns:**
    - `knowledge/**`, `src/ai/wsi_ai/generation/prompts/**`, `src/ai/wsi_ai/generation/texts/**`;
    - `src/ai/wsi_ai/inference/results.py`, `src/ai/wsi_ai/features/encoder_specs.py`;
    - `experiments/configs/{eval_protocol.yaml, eval_rag_v1.yaml, tcga_nsclc_luad_lusc.yaml, ablation_table5.yaml, tcga_nsclc_shared_hparams.yaml}`;
    - the Phase 13 modules `src/ai/wsi_ai/generation/{__init__,llm_specs,versions,router}.py` and the rule sources hashed by `RULESET_SHA256` (13 D-06/D-28/D-33/D-51; exact paths per 13-SUMMARY).

    The executor completes the list with every file whose content feeds an identity or an evaluated protocol.
- **D-04 Semantic-equivalence evidence:** for any fix touching a runtime path. It is stored per fix in `phase18_perf_v1.json`:
  - (a) vision: `result.json` probabilities within 1e-6 and identical argmax on 3 dev-partition TCGA slides; attention max-abs-diff ≤ 1e-6;
  - (b) retrieval: EvidencePack sha256 identical for the first 20 dev gold queries (EN+VI) via `index search`;
  - (c) generation: byte-identical FakeProvider pipeline outputs on the Phase 13 fixture set;
  - (d) PDF: `pdftotext` text identical on a fixture report (images may differ; a new `rep_` is expected, R-17).
- **D-05 Honesty of Phase 18 outputs:** Every JSON row carries `honesty_level`:
  - REAL-VERIFIED for measurements on real artefacts;
  - SYNTHETIC-TESTED for fixture runs.

  System measurements are never presented as model performance (R-23).
- **D-05a Cross-phase rules for every Phase 18 script, CLI and test:**
  - **Paths (R-25).**
    - Directories come from `wsi_ai.runtime.paths` (05 D-01, plus Phase 11's `knowledge_dir`, `knowledge_data_dir` and `rag_indexes_dir`): the `WSI_*` env first, else the repo root from `Path(__file__).resolve()`. The CWD is never used.
    - Every `WSI_*` directory value must be absolute after `expanduser()`; a relative one raises `PathConfigError` (R-42). `reproduce_v1.py`, `doctor.py` and the other scripts therefore only ever export absolute directories. Existing backend `Settings` fields keep their CWD-relative defaults for compatibility (R-42), which is exactly what the doctor's `paths.consistent` check compares against the helpers.
    - A script that needs backend `Settings` passes explicit directories from the helper, so it behaves the same from the repo root or from `src/backend`. Today `config.py:30` resolves relative defaults against the CWD.
    - `bootstrap.sh` and `run_demo.sh` locate the repo from `${BASH_SOURCE[0]}`.
  - **Committed JSON.**
    - Stdout summaries print absolute resolved paths (R-25).
    - Committed files (`experiments/benchmarks/*.json`, `docs/test-counts.json`, `release_v1.yaml`) hold only repo-relative paths or the placeholders `<repo>`, `<clone>` and `<data-root>`. They hold no host or user name.
    - Phase 4's `test_benchmark_json_hygiene.py` (04 D-04) therefore covers every new benchmark JSON.
  - **Isolation (R-40).**
    - New backend tests use the Phase 14 isolated Settings builder (14 D-17) under the autouse guard. Every dir is tmp, including `WSI_AUDIT_DB`, and Ollama points at the dead port `127.0.0.1:9`.
    - Scripts that start an app (`profile_api.py`, `demo_smoke.py`, R12) use temp `WSI_JOBS_DIR`, `WSI_ASSISTANT_DIR` and `WSI_AUDIT_DB`.
  - **GPU (R-26).** Code that initialises CUDA outside a worker job (the flagged `torch.profiler` subprocess, the D-04(a) re-runs) takes the lease, unloads Ollama and checks headroom first. D-04(b) query embedding also holds the lease (R-02).
  - **Identifiers (R-27/R-28).** Outputs reference slides by `slide_id` and patients by `patient_key`. Leak checks reuse the `wsi_ai.privacy` patterns and never define a private regex.
    - Phase 18 never edits `privacy.py` or `text/normalize.py`. Both feed `RULESET_SHA256`, so an edit would change `gcfg_` and would need U-7.

### B. Profiling and bottleneck triage (DOC-01)

- **D-06 `src/backend/scripts/perf_triage.py`:** (torch-free).
  - **Inputs:** a `SOURCES` table in code: `Source(id, path, json_pointer, unit, owner_phase)`.
  - **Output:** `experiments/benchmarks/bottlenecks_v1.json`, schema `bottlenecks/1`:
    - `{schema_version, generated_at, commit, dirty, rows[]}`;
    - each row: `{id, area, metric, value, unit, n, source, pointer, budget, budget_source, status: within_budget|over_budget|not_measured, verdict: fix|accept|defer|n/a, reason, owner_phase, honesty_level}`.
  - **Exit codes:** 0, or 2 on malformed input.
  - Committed file names must not end in `.perf.json`, because `.gitignore:255` ignores that pattern.
- **D-07 Budgets:** (triage thresholds, not guarantees):

  | ID | Metric | Budget | Source |
  |---|---|---|---|
  | B1 | Tile p95, idle, real slide | ≤ 14.3 ms (1.25 × 11.4) | XAI-03 "unchanged"; Phase 3 §12 |
  | B2 | Tile p95 during feature extraction | ≤ 22.0 ms (1.25 × 17.6), 0 failures | ADR-21 |
  | B3 | Tiles during LLM generation (P5) | 0 failed requests; p95 ≤ 2 × measured idle p95 | EVALUATION §8 eng. 7; Phase 18 rule |
  | B4 | Heatmap pan/zoom p95 frame (30k synthetic patches) | < 16 ms | XAI-03 |
  | B5 | Torch-free API reads (assistant status cached, screening, model card, insight GET, evidence chunk, router-terminal answer) | p95 ≤ 20 ms | GENERATION §4.2 |
  | B6 | PDF render, 5 pages | ≤ 5 s | REPORT-UI UI-3; Phase 15 D-63 |
  | B7 | GPU arbitration P6(a) | 0 OOM crashes, 0 hangs; contention surfaces as an error code | EVALUATION §8 eng. 7 |
  | B8 / B9 | Non-LLM share of report e2e (P4) / follow-up e2e | ≤ 20% of wall time, excluding `waiting_gpu` | Phase 18 rule |
  | B10 | Vision predict job with cached features | spawn + model load ≤ 50% of job wall time | Phase 18 rule |
  | B11 | `GET /api/slides` on the real cohort layout | p95 ≤ 50 ms | Phase 18 rule |

  LLM decode tok/s and TTFT are reported with no budget. They are hardware-bound, and the < 2 tok/s fallback rule belongs to Phase 4 (R-15).
- **D-08 New measurements:** (only gaps no earlier phase covers):
  - **(a) API latency.** `src/backend/scripts/profile_api.py --repeats 30 [--cprofile] --out experiments/benchmarks/api_latency_v1.json`, schema `api-latency/1`, rows `{route, method, n, p50_ms, p95_ms, max_ms, status_codes}`.
    - It runs an in-process `TestClient` over the real read-only `data/` dirs, with the dispatcher off and temp `WSI_JOBS_DIR`, `WSI_ASSISTANT_DIR` and `WSI_AUDIT_DB` (D-05a).
    - Raw `.pstats` files go to `experiments/runs/<YYYYMMDD-HHMM>_profile_api/`.
    - It covers B5 and B11.
  - **(b) Vision predict end to end.** `experiments/benchmarks/benchmark_inference_e2e.py --model-id <release.deployed_model_id> --slides 3 --runs 3 --out experiments/benchmarks/inference_e2e_v1.json`.
    - Slides: the 3 dev-partition slides with cached features and the lowest `slide_id`s.
    - It copies their manifests and feature caches into a temp processed dir, which forces a result-cache miss, then POSTs predict with the dispatcher on.
    - It records job wall time, stage times and peak RSS/VRAM through Phase 17's `experiments/benchmarks/resource_sampler.py`.
    - Test-partition slides are never used here.
  - **(c)** Registry signature cost on the cohort layout (inside (a)).
- **D-09 Tools:** Only tools that are already installed: `cProfile`/`pstats`, `python -X importtime`, `torch.profiler` (only inside a benchmark subprocess, for a flagged GPU stage, in the R-26 order), Chrome DevTools (manual notes) and the Phase 17 `ResourceSampler`. py-spy and scalene are not adopted.
- **D-10 Fix selection:** `over_budget` rows are ranked by the user-visible seconds a fix would save.
  - At most **3** performance fixes are applied.
  - Each must be non-semantic (D-03), improve its target metric by ≥ 10% (median of ≥ 3 repeats), leave every other budget within 10%, and pass D-04.
  - Otherwise it is reverted, and the row gets verdict `defer` with a reason.
  - Semantic candidates get `defer` plus a written recommendation (U-10). Examples: Ollama `num_thread`/`num_ctx`/KV cache type/`keep_alive`, retriever k, the evidence budget.
- **D-11 Pre-analysed candidates:** Apply one only if it is triaged over budget:
  - **PF-1** index hydration (P8 cold): `np.load(vectors, mmap_mode="r", allow_pickle=False)` and batched upserts; equivalence (b).
  - **PF-2** torch-free job spawn: an `-X importtime` audit; move heavy top-level imports into functions (the Phase 14 torch `sys.modules` guard stays).
  - **PF-3** heatmap, overview and patch-image routes: ETag/304 and `Cache-Control` only where missing. Phase 10's endpoints already send ETags.
  - **PF-4** PDF: cap the raster images given to WeasyPrint (longest side ≤ 1600 px); equivalence (d).
  - **PF-5** frontend: memoise or throttle the heatmap hover and redraw path if B4 fails (Phase 10 code).
  - **PF-6** vision predict: one contiguous HDF5 read per cache; equivalence (a).

### C. Hardening (always applied)

- **D-12 H-1 `/api/health` (verify, then extend):**
  - Removing `data_dir` is Phase 4's work (HYG-03, 04 D-15), and there `test_api_slides.py::test_health` asserts `"data_dir" not in body`. Phase 18 re-verifies it and does not redo it. If `data_dir` is still served at execution time, that is a Phase 4 gap: apply the 04 D-15 change and record it as a deviation.
  - Add `app_version: str` (D-19) and `data_dir_ok: bool` to `HealthResponse` and to the TS type (`api.ts:29-34` today). `fetchHealth` (`:63-65`) has no TSX consumer (grep-verified). Playwright only waits on `r.ok` (`tests/browser/global.setup.ts:69`).
- **D-13 H-2 Nested slide discovery:**
  - **Today:** the cache key is only the top-level mtime (`slide_registry.py:58, 64-70, 92`). A slide published into `data/raw/tcga_nsclc/slides/<file_id>/` is not seen until the app restarts (the Phase 6 deferral).
  - **Change:** the cache key becomes a tree signature: a hash over sorted `(relpath, st_mtime_ns)` for `data_dir` and every subdirectory, collected by `os.scandir` recursion with `follow_symlinks=False` and no file stats.
  - **Fallback:** if the real-layout cost breaks B11, use a 5 s TTL constant (no new setting).
- **D-14 H-3 Path-leak tests:** (`src/backend/tests/test_no_path_leaks.py`).
  - A synthetic app flow calls every GET route whose params the fixture can fill.
  - Fake provider and fixture retriever are used when the Phase 14 settings allow them.
  - Each body is scanned with `wsi_ai.privacy.scan_public_payload` in the API profile (R-28): opaque IDs are allowed; `PATH_LIKE`, `TCGA_BARCODE` and `GDC_UUID` are forbidden. Bodies and headers also get a literal check for `str(tmp_path)` and the repo root.
  - Error bodies (404/409/422) are checked too.
  - The test complements four existing ones: Phase 4 `test_no_filesystem_paths_in_phase2_json_responses`, Phase 6 `test_tcga_redaction.py`, Phase 10 `test_no_paths_in_responses` and Phase 14 `test_no_raw_output_in_any_response`. What it adds is route-inventory completeness: it enumerates `app.routes`, as D-15 does.
- **D-15 H-4 ID fuzz:** (`src/backend/tests/test_route_id_validation.py`).
  - Parametrised over the path parameters of every `APIRoute` with GET or DELETE.
  - Values: `..%2F..%2Fetc%2Fpasswd`, `slide_../../x`, `"x"*300` and `inf_0000000000000000'`.
  - Expected status ∈ {400, 404, 405, 422}; never 500; no traceback text or path in the body.
  - An `EXEMPT` dict with reasons covers typed tile converters.
  - `test_route_inventory_is_complete` fails when a new parametrised route is neither fuzzed nor exempt.
- **D-16 H-5 `python -m wsi_ai.maintenance`:** (torch-free CLI; never run at app start; not a job kind).
  - **`du --data-root DIR [--json PATH]`.** Reports bytes per class: raw slides, manifests, feature caches per `encoder_id`, inference results, assistant (insights, reports), indexes, encoders, checkpoints, job logs, knowledge raw, and `.tmp-*` leftovers.
  - **`prune-tmp --data-root DIR [--min-age-hours 24] [--apply]`.**
    - **Candidates** match `^\.tmp-.+-[0-9a-f]{8}$` (`feature_store.py:330`; also Phase 11's `.tmp-idx_<16hex>-<8hex>` staging dirs, 11 D-36, whose `.lock-idx_<16hex>` sibling is the lock probed below) or `^\..+\.tmp-[0-9a-f]{8}$` (`patch_manifest.py:94`, `checkpoint.py:243`). A Phase 11 staging dir can hold a `completed` manifest after a crash; it is still only a tmp candidate, because Phase 11's public readers never treat it as an index (11 D-37, D-39).
    - **Skipped:** candidates younger than `--min-age-hours`, and any candidate whose sibling `.lock-<id>` is held, probed with a non-blocking `flock` as in `_FileLock` (`feature_store.py:259-284`).
    - **Safety:** dry-run by default; never follows symlinks; never touches non-matching names. It will not remove the leaked `data/processed/slide_5ba9d48a1b38abdf/` (U-8).
- **D-17 H-6 Lint gate:**
  - `python -m ruff check --isolated --select F,B --ignore B008 src/ai/wsi_ai src/backend/app src/backend/scripts experiments` must report 0 findings.
    - ruff 0.16.8 is installed. B008 is the FastAPI `Depends` idiom. `--isolated` keeps user-level ruff configs from changing the result.
  - **Baseline (run 2026-09-29): 14 findings, all non-semantic.**
    - 13 are F401 unused imports, in `imaging/patch_extraction.py`, `imaging/patch_sampling.py`, `routes/patches.py`, `app/errors.py`, `schemas/slides.py` and `services/patch_service.py`.
    - 1 is B904, at `routes/tiles.py:80`.
    - Edits to frozen files follow the D-03 byte-edit rule.
  - A non-gating count uses the backend rule set (`--isolated --select E,F,I,B,UP,W --ignore E501`) and is recorded in `docs/test-counts.json`.

### D. Packaging and reproducible setup (DOC-01)

- **D-18 Deployment target (ADR-A):**
  - A local, single-user Linux workstation on bare metal, with one Python 3.12 venv.
  - Uvicorn is bound to `127.0.0.1` and there is no auth (CONCERNS §Security).
  - The frontend is built with `vite build`. Demo mode serves it through `vite preview` with the `/api` proxy (`vite.config.ts:18-26`), the pattern Playwright already uses. FastAPI gets no static mount.
  - Ollama is an external, digest-pinned system runtime whose store lives outside `data/` (Q-E). ADR-A cites Phase 4's ADR-28 for this and does not restate it.
  - No container, no service manager, no cloud. This resolves `docs/DECISIONS.md:347`.
- **D-19 Version 1.0.0:**
  - Files: `src/ai/pyproject.toml:7`, `src/ai/wsi_ai/__init__.py:19`, `src/backend/pyproject.toml:7`, the backend dependency `wsi-ai[…]>=1.0.0,<2` (`:22`), and `src/frontend/package.json:3` (via `npm version 1.0.0 --no-git-tag-version`, which also updates the lockfile).
  - `app/main.py:84` reads the version with `importlib.metadata.version("wsi-backend")`.
  - **Safe for identities (verified):** `wsi_ai.__version__` appears only in the `software` blocks (`extractor.py:268`, `checkpoint.py:310`). `compute_inference_id` hashes `feature_id`, `model_id`, the weights sha256 and `INFERENCE_PIPELINE_VERSION`, never `__version__` (`results.py:25, 28-30`).
- **D-20 `requirements/constraints-linux-py312.txt`:**
  - Generated by `src/backend/scripts/freeze_constraints.py --out …` from the verified venv: `pip freeze --exclude-editable`, dropping pip, setuptools and wheel.
  - The header records the date, commit, Python 3.12.x and the regeneration command. It notes that torch 2.14.0 comes from PyPI with the CUDA 13 `nvidia-*-cu13` wheels, as verified by `pip freeze` on 2026-09-28.
  - Used as `pip install -c`. No hashes in v1.
  - The eval env keeps Phase 17's `experiments/requirements-eval.txt`.
- **D-21 `scripts/bootstrap.sh`:**
  - **Invocation:** `bash scripts/bootstrap.sh`. Files are mode 100644 and the ntfs3 mount uses `fmask=0022`, so nothing relies on exec bits. The script uses `set -euo pipefail` and quotes every path, because the repo path contains `02. project`.
  - **Flags:**
    - `--python PATH`: the default is the first `python3.12` on PATH. The script refuses any other minor version unless `--allow-python-minor` is given, because system `python3` is miniconda 3.14.6.
    - `--venv DIR`: the default is `src/backend/.venv`. The script refuses an existing venv unless `--recreate`.
    - `--extras ml,rag,rag-build,report,dev`.
    - `--with-frontend`: runs `npm ci`; its postinstall copies the OSD images.
    - `--dry-run`.
  - **Steps:**
    1. Pre-check `import venv, ensurepip`. `python3.12-venv` is installed here.
    2. Create the venv.
    3. `pip install -c requirements/constraints-linux-py312.txt -e "src/ai[<extras>]" -e "src/backend[dev]"`.
    4. `doctor.py --scope install`.
  - It never downloads weights, models or data.
- **D-22 `src/backend/scripts/doctor.py --scope {install,runtime,full} [--json PATH] [--release experiments/configs/release_v1.yaml]`:**
  - **Output:** schema `doctor/1`: `{schema_version, generated_at, commit, dirty, scope, checks[{id, level: required|recommended|optional, status: ok|warn|fail|skip, observed, expected, hint}], summary{ok,warn,fail,skip}, exit_code}`.
  - **Exit codes:** 0 when no required check fails, 1 otherwise, 2 on a usage error.
  - **Paths:** JSON output uses repo-relative paths only.
  - **Check IDs:**
    - install scope: `python.version`, `python.venv_config` (pyvenv.cfg `version` vs the running interpreter), `pkg.constraints`, `pkg.extras.{ml,rag,report}` (subprocess imports), `sys.openslide`, `sys.pango` (`ctypes.util.find_library("pango-1.0")`; WeasyPrint itself is covered by `pkg.extras.report`), `sys.poppler`, `sys.node`, `paths.consistent` (backend `Settings` resolved from `src/backend` equal the `wsi_ai.runtime.paths` dirs, including `gpu_lock_path()`; R-25);
    - runtime scope adds: `gpu.nvidia_smi` (via `nvidia-smi --query-gpu`; never creates a CUDA context), `weights.<encoder_id>` (Phase 8 availability + licence acceptance), `models.deployed`, `models.baseline`, `models.synthetic_hidden`, `ollama.server` (≥ 0.5.0), `ollama.llm_digest` (== `LLM_SPECS[release.llm.tag]` == `release.llm.digest`), `ollama.embedder_digest` (== the index manifest), `index.active` (`wsi_ai.knowledge.index_files.read_active_index` == `release.index_id`, and `read_index_manifest` succeeds, i.e. Phase 11's publication-state checks only, no hashing), `knowledge.registry` (the library behind `python -m wsi_ai.knowledge.sources validate`, offline; 11 D-12, D-17), `disk.free` (warn < 20 GiB), `frontend.deps`, `frontend.build`, `env.unknown_wsi_keys` (`WSI_*` env vars not in `Settings.model_fields`, because `extra="ignore"` at `config.py:26` silently drops misspelt keys), `env.test_doubles_off` (fail if `WSI_ALLOW_SYNTHETIC_CORPUS`, `WSI_ALLOW_SYNTHETIC_MODELS` or `WSI_ALLOW_FAKE_LLM` is truthy, or `WSI_LLM_PROVIDER=fake` / `WSI_RETRIEVER=fixture` / `WSI_ASSISTANT_QUERY_EMBEDDER=fake`; R-32), so a demo can never show test doubles as real;
    - full scope adds: `cohort.labels` (sha256 == release), `cohort.slides` (verified sidecar count), `git.data_ignored`, `release.frozen_tree`.
  - **Ollama probes** use only `/api/version`, `/api/tags` and `/api/ps`, never `/api/pull|generate|chat|embed`. The doctor reuses Phase 14 `LLMStatusService` if it can be built without the app; otherwise it uses Phase 13 `OllamaProvider.status()` plus `read_active_index`.
  - It never opens or echoes `.env*` files. It does report whether `src/backend/.env` exists, because pydantic-settings loads that file (`config.py:24`) and it can change the effective values.
- **D-23 `scripts/run_demo.sh [--no-build] [--port-ui 4173]`:** The API port stays 8000 because the `vite preview` proxy target is fixed in `vite.config.ts:18-26`.
  1. Requires `doctor --scope runtime` to pass.
  2. Builds the frontend when `dist/index.html` is missing or older than `src/`.
  3. Starts `.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000` (no `--reload`) in `src/backend`, and `npx vite preview --port 4173 --strictPort` in `src/frontend`.
  4. Writes logs to `data/logs/demo-<ts>-{api,ui}.log`.
  5. Waits for `/api/health`, prints `http://localhost:4173`, and kills both processes on exit with `trap`.

  It never binds to `0.0.0.0`.
- **D-24 `src/backend/scripts/reproduce_v1.py --clone-to DIR --data-root DIR --out PATH [--fresh-weights [--accept-license LICENSE_ID]] [--pull-models] [--live-llm] [--steps …] [--dry-run]`:**
  - **Guards:**
    - It refuses to run on a dirty working tree, so 18-01 tasks 1–5 are committed before task 6.
    - It clones with `git clone --no-hardlinks <repo> DIR` at `HEAD` and records that commit.
    - It never deletes anything, and never touches the real `active.json`, the real registry, the real knowledge store or the real assistant data.
    - It downloads only when the matching flag is given. `--accept-license` is passed through only when the user supplied it in their own message (Q-C; 08-CONTEXT).
    - The temp `WSI_JOBS_DIR` gives the clone its own `gpu.lock` (05 D-01: `gpu_lock_path()` follows `WSI_JOBS_DIR`), so the clone's lease cannot arbitrate with the real app (R-02). Before R01 the script therefore checks that no other GPU consumer is active: `wsi_ai.runtime.gpu_lease.read_holder(<data-root>/jobs/gpu.lock)` reports no live holder and Ollama `/api/ps` lists no loaded model. Otherwise it refuses with exit 1 and `gpu_busy_elsewhere`. U-1 therefore includes stopping the dev app and any batch CLI.
  - **Environment** (resolved per D-05a; every `WSI_*` directory value is absolute, R-42; the script sets the variables per step):
    - **real, read-only:**
      - `WSI_DATA_DIR=<data-root>/raw`;
      - `WSI_ENCODER_WEIGHTS_DIR=<data-root>/models/encoders`;
      - R12 only: `WSI_MODELS_DIR=<data-root>/models/checkpoints` and `WSI_INDEXES_DIR=<data-root>/indexes/rag`;
      - the real pinned raw documents `<data-root>/knowledge/raw`, passed **only** as the `--raw-dir` input of R05 and R06 (R-51; 11 D-17, D-37). Phase 11 has no raw-dir environment variable, and `WSI_KNOWLEDGE_DATA_DIR` is deliberately **not** pointed at `<data-root>/knowledge`, because the build writes `normalized/` under it by default;
    - **temp** (under one `<tmp>` root that the script creates and records):
      - `WSI_JOBS_DIR`, `WSI_ASSISTANT_DIR` and `WSI_AUDIT_DB`;
      - R05–R06: `WSI_KNOWLEDGE_DATA_DIR=<tmp>/knowledge-data` (so `normalized/` and any `staging/` land there), the normalized dir `<tmp>/knowledge-data/normalized`, and the indexes dir `<tmp>/indexes/rag`, also exported as `WSI_INDEXES_DIR`. The indexes dir receives the builder's `.tmp-*`/`.lock-*` entries, the published `idx_*` and the temp `active.json`;
      - the R09 models dir;
      - for R12, a `WSI_PROCESSED_DIR` copy of the demo slides' extraction, feature and inference dirs (the Phase 17 D-45 P4-store pattern), so insights and reports never land in the real `data/processed/`;
    - **cloned:** `WSI_KNOWLEDGE_DIR=<clone>/knowledge`, i.e. the clone's reviewed `sources.yaml`, `sources.lock.yaml`, review records and KG YAML;
    - **unset:** `WSI_RAG_INDEX_ID` and `WSI_ALLOW_SYNTHETIC_CORPUS` (a real index needs neither, R-32);
    - **no network** for R05–R06: `sources fetch` and `sources check` are never run, the build never imports `fetch` (11 D-37), and `WSI_OLLAMA_HOST` is loopback, so Ollama is the only peer (tags and embeddings).
  - **Steps:**
    - **R01** bootstrap in the clone (`--python /usr/bin/python3.12 --with-frontend`).
    - **R02** doctor install scope.
    - **R03** weights CLI (08 D-14).
      - `python -m wsi_ai.features.weights status --dest <weights>` shows every release encoder available and sha256-matched, and licence-accepted for CC-BY-NC.
      - With `--fresh-weights`: `download --encoder ID --dest <tmp> [--accept-license cc-by-nc-4.0]` into a fresh dir, followed by the same sha256 comparison.
    - **R04** Ollama digests: `/api/tags` digests == `LLM_SPECS[release.llm.tag]` == `release.llm.digest`, and the embedder digest == the index manifest.
      - There is no pull by default. The store is a shared system runtime (ADR-28), and a pull can replace the pinned blob when the upstream tag has moved.
      - `--pull-models` (U-1) pulls both tags and fails closed on any digest mismatch.
    - **R05** knowledge registry and pins, offline only (R-51; 11 D-17, D-19):
      - `python -m wsi_ai.knowledge.sources validate --knowledge-dir <clone>/knowledge` exits 0 (registry, lock, review records, glossary, tree guards and KG schema).
      - `python -m wsi_ai.knowledge.sources verify --knowledge-dir <clone>/knowledge --raw-dir <data-root>/knowledge/raw` exits 0. It re-hashes every pinned raw file, read-only, against the clone's `knowledge/sources.lock.yaml` (pins live in the lock, not in `sources.yaml`; 11 D-11). `raw_missing` or `raw_sha_mismatch` (exit 3) fails R05.
      - The networked `sources check` and `sources fetch` are excluded, because upstream drift is not a reproduction failure.
    - **R06** index build, public verification and activation (R-46, R-51; 11 D-37, D-39, D-40):
      - `python -m wsi_ai.knowledge.cli index build --device cpu --knowledge-dir <clone>/knowledge --raw-dir <data-root>/knowledge/raw --normalized-dir <tmp>/knowledge-data/normalized --indexes-dir <tmp>/indexes/rag`. The summary's `index_id` must equal `release.index_id` (an input identity, 11 D-35), and its `published_verified` must be true. Phase 11's staged validation runs inside the builder before the atomic publish (11 D-37). The reproduction never calls `verify_staged_index`, never reads a `.tmp-*` directory, and does not count staging as verification.
      - **After publish, only the public readers verify the index:** `python -m wsi_ai.knowledge.cli index verify --index-id <idx> --audits --reembed --indexes-dir <tmp>/indexes/rag --knowledge-dir <clone>/knowledge` exits 0. This is Phase 11's public `verify_index`: checks 1–12, all audits, and a re-embed cosine ≥ 0.999.
      - Then `index activate --index-id <idx> --indexes-dir <tmp>/indexes/rag` runs **inside the temp dir**, `read_active_index(<tmp>/indexes/rag)` resolves it, and `python -m wsi_ai.retrieval.cli open` (with `WSI_INDEXES_DIR=<tmp>/indexes/rag` and `WSI_KNOWLEDGE_DIR=<clone>/knowledge`) opens it through Phase 12's wrapper over Phase 11's public `open_verified_index`, including the pinned embedder digest and the template check (12 D-20, D-35). This covers DOC-01 "index build and activate".
      - **Post-conditions**, recorded in `checks{}`: no `.tmp-idx_*` entry is left in `<tmp>/indexes/rag`; the sha256 listing of `<data-root>/knowledge/raw` and the clone's `knowledge/sources.lock.yaml` are identical before and after R05–R06; the real `<data-root>/indexes/rag/active.json` sha256 is unchanged; nothing was created under `<data-root>/knowledge`.
    - **R07** dataset builder and downloader:
      - `build_selection.py verify` exits 0 with a byte-identical re-draw;
      - `download.py status` shows `verified == selected` and `failed == 0`;
      - `download.py fetch --dry-run` plans 0 bytes;
      - the label and selection sha256 equal the release.
    - **R08** torch-free recompute of the feature identity for 3 dev slides == the existing caches.
    - **R09** `register_model.py` into the temp models dir; `model_id` and weights sha256 == release.
    - **R10** doctor full scope.
    - **R11** `collect_test_counts.py` in the clone. All default suites are green; real-data tests may skip with their reasons.
    - **R12** start the app against the real read-only models and index and the temp dirs above, then run `demo_smoke.py run --profile repro`. The cached-insight and PDF checks become `skipped_by_policy` unless `--live-llm` is given.
  - **Output:** schema `repro-run/1`: `{commit, started_at, machine{cpu, ram_gib, gpu, driver, os}, mode: verify|fresh, steps[{id, title, command, status: ok|failed|skipped_by_policy, duration_s, checks{}, notes}], doctor, honesty_level}`. `command` strings use the D-05a placeholders.
  - `honesty_level` is REAL-VERIFIED only when every non-skipped step is ok and R10 has `fail = 0`.
- **D-25 Reproduction scope wording:** The run re-creates the software setup and re-derives the deterministic artefacts (selection, index, registration, feature identities). Raw slides, feature caches and training runs are **verified by hash, not regenerated**. Regenerating them would take about 127 GB of download, about 3.6 h of extraction, and the CV hours (SUMMARY Key numbers). DEV_GUIDE and the report say so explicitly.
- **D-26 Ollama documentation:** Pull `qwen2.5:7b-instruct-q4_K_M` (or the Phase 4 fallback) and `bge-m3:567m`. The digests are verified by the doctor, and the app never pulls. Pulling is a user action. If a digest differs after a pull, the tag has moved upstream: that is a hard failure, handled under U-7 and never by silently editing `LLM_SPECS`. Server-wide settings (`OLLAMA_KV_CACHE_TYPE`, systemd `Nice=`) stay at their defaults (Q-I; U-10).

### E. Documentation (DOC-02)

- **D-27 `src/backend/tests/test_docs_consistency.py`:** (torch-free).
  - **Inputs:** `create_app` routes, `Settings.model_fields`, `WsiError` subclass codes (`app/errors.py:23-27`), the worker codes `wsi_ai.workers.errors.KNOWN_ERROR_CODES` (14 D-11), `reproduce_v1.STEPS`, and the markdown files.
  - **Tests:**
    - `test_every_api_route_is_documented` (ARCHITECTURE API table);
    - `test_every_setting_is_documented` (DEV_GUIDE config table);
    - `test_documented_wsi_keys_exist` (allowlist, with reasons, for non-Settings vars such as `WSI_E2E_REPORT`);
    - `test_every_api_error_code_is_documented`;
    - `test_architecture_lists_every_wsi_ai_package`;
    - `test_adr_numbers_unique_and_contiguous`;
    - `test_adr_references_resolve`;
    - `test_relative_links_resolve`;
    - `test_quoted_test_counts_match_record`;
    - `test_readme_required_notices`: the screening-support notice, the non-commercial notice and the honesty legend. The acknowledgement itself stays with Phase 6 `test_datasets_docs.py` (R-39);
    - `test_readme_lists_registered_licences` (every `EncoderSpec.license` and `LLM_SPECS` licence);
    - `test_docs_contain_no_absolute_paths_or_barcodes`:
      - barcodes and UUIDs: `wsi_ai.privacy.TCGA_BARCODE` and `GDC_UUID` (R-28);
      - forbidden paths: user- or machine-specific absolute paths (`/home/`, `/media/`, `/Users/`, `file://`, drive letters, the repo root);
      - allowed: system paths such as `/usr/bin/python3.12`;
    - `test_v1_report_has_required_sections`;
    - `test_dev_guide_reproduce_section_matches_steps`: every `reproduce_v1.STEPS` id and command appears in DEV_GUIDE §14, so the guide and the script cannot drift (ROADMAP criterion 1: "a clean-venv setup following DEV_GUIDE").
  - **Scope:** `docs/*.md`, `README.md`, `AGENTS.md` and `experiments/README.md`. `.planning/` and `.env*` are never read.
- **D-28 `docs/ARCHITECTURE.md` rewritten as the "v1.0" architecture:** (today it is titled "Phases 1–3", `:1`). Sections:
  1. system overview: processes, the lanes and job kinds `feature_extraction`, `inference`, `insight_report`, `insight_followup` and `report_pdf`, Ollama, the CLIs;
  2. components (backend services; `wsi_ai` packages with a torch column; frontend features);
  3. data flows (vision, knowledge build, assistant, report, GPU arbitration);
  4. API contracts (every route);
  5. the ID table with regexes (R-17, `pat_` from R-27, plus the existing IDs);
  6. on-disk artefacts;
  7. caches and identities;
  8. security model (localhost, no auth, and the known `file_size_bytes` quasi-identifier; see Deferred);
  9. resource lifecycle and cleanup;
  10. honesty surfaces.
- **D-29 `docs/DEV_GUIDE.md` sections:**
  1. prerequisites (verified versions: Python 3.12.3, Node ≥ 18 (24.18 present), libopenslide, NVIDIA driver, Ollama 0.32.4, Pango, poppler-utils);
  2. bootstrap;
  3. doctor;
  4. weights;
  5. Ollama;
  6. knowledge and index;
  7. cohort (a pointer to the Phase 6 runbook `docs/dataset-tcga-nsclc.md`, not a copy);
  8. features, training and registration (pointer to `experiments/README.md`);
  9. running (dev and demo);
  10. configuration (every `WSI_*` key);
  11. testing (default and optional suites, markers, counts from `docs/test-counts.json`);
  12. benchmarks and profiling;
  13. maintenance;
  14. reproduce v1 (R01–R12, each with size, time and the approval it needs);
  15. troubleshooting (every error code).
- **D-30 `README.md`:**
  - what it is (screening support, not diagnosis);
  - v1.0 status table per capability, with honesty levels;
  - a legend of the 5 honesty levels;
  - quick start (bootstrap → doctor → run_demo);
  - documentation links;
  - **Acknowledgements.**
    - Phase 6's "Acknowledgements & data" section stays as written: `ATTRIBUTION_TEMPLATE` (release 46.0, dbGaP phs000178), `TCGA_ACKNOWLEDGEMENT` and `GDC_CITATION`, rendered verbatim from `wsi_ai.datasets.tcga_nsclc` (R-39; 06 D-51/D-52; checked by Phase 6 `test_datasets_docs.py`).
    - Phase 18 adds only the paper citation (Melon et al., Discover AI 2026, 6:833, doi:10.1007/s44163-026-01492-w, CC BY-NC-ND 4.0), and a note that the tracked PDF copy is redistributed under that licence (U-4);
  - **Licences:**
    - code: MIT;
    - ConvNeXtV2 weights: CC-BY-NC-4.0, hence a **non-commercial** notice;
    - Swin: MIT; ResNet-50: BSD-3; Qwen2.5: Apache-2.0; bge-m3: MIT; Noto Sans: OFL-1.1;
    - corpus: per `knowledge/sources.yaml` (NCI credit, CDC no-endorsement, NHS OGL v3.0);
    - eval-only: mDeBERTa MIT; Selene's licence ambiguity.
- **D-31 `AGENTS.md`:**
  - reading order, now including `docs/v1-report.md`;
  - v1.0 status;
  - the tech stack (timm, qdrant-client, httpx, networkx, WeasyPrint/Jinja2, scipy, Ollama);
  - the repo map (`knowledge/`, `requirements/`, `scripts/`, the new `wsi_ai` packages, `experiments/datasets/`, the `data/` layout);
  - **new rules:**
    - the FORBIDDEN_MODULES API rule;
    - the 300-character rule for `knowledge/`;
    - the app never pulls or downloads;
    - paths come from `wsi_ai.runtime.paths`, never the CWD (R-25);
    - the GPU order is lease → Ollama unload → headroom check → CUDA init, for CUDA and LLM work (R-02, R-26);
    - only `patient_key` is written; no barcode, GDC UUID or slide file name appears in any output (R-27); leaks are checked with `wsi_ai.privacy` (R-28);
    - fixture source prefixes and the `WSI_ALLOW_SYNTHETIC_CORPUS` switch (R-32);
    - the `ollama` pytest marker (R-33);
    - every data dir is isolated in tests (R-40);
    - the test lock;
    - raw LLM output is never served;
    - fixed safety blocks are code-owned;
    - the release freeze;
    - `.env.example` is user-edited;
    - ADR numbering;
    - the docs consistency test;
  - dev commands with counts taken from `docs/test-counts.json`.
- **D-32 `docs/PLAN.md`:** becomes a pointer (its `:6-15` pointer note, committed in `72ea79c`, is kept and finalised): a v1.0 summary table (phase → status → honesty level) and links to ROADMAP and v1-report. The Phase 1–3 history stays. The FUTURE sections 4–6 are replaced by the mapping note.
- **D-33 `docs/TODO.md`:** gets a "v1.0 status (verified <date>)" section:
  - one row per requirement group, with each ID's achieved level (I/S/R/L/BLOCKED) and its evidence pointer;
  - known limitations;
  - blocked items awaiting the user;
  - a v2 pointer.

  The v0.3 sections are condensed to their open items. The old stub `:115-119` is replaced.
- **D-34:** `experiments/README.md` gets a "v1 reproduction" pointer to DEV_GUIDE §14; the link check covers it.
- **D-35:** `.env.example` and `src/backend/.env.example` are **user-edited** (the agent deny rule), taking the DEV_GUIDE table as their source (U-2).

### F. ADRs

- **D-36 ADR audit:**
  - ADR numbers in `docs/DECISIONS.md` must be unique and contiguous from 1. ADR-25 is Phase 14's; Phases 4–17 take the next free numbers.
  - Append an "R-xx → ADR" traceability table covering R-01..R-40, including the cross-phase interface decisions R-25..R-40. Each row gives the ADR number, or "SUMMARY only" with a reason.
  - Rewrite "Not yet decided" (`:343-347`) as resolved or deferred:
    - pathology FM → v2 V2-01;
    - evaluation protocol → the Phase 5/7 ADR (R-10);
    - deployment → ADR-A.
- **D-37 ADR-A "v1 packaging and deployment target":** (D-18..D-21, D-26). **Revisit if:** multi-user or remote access, or a second machine class.
- **D-38 ADR-B "Post-evaluation change policy (release freeze)":** (D-03/D-04). **Revisit if:** v2 re-evaluation.

  A perf fix that changes a contract or data format would need its own ADR. None is expected, because such fixes are forbidden by D-03.

### G. Final Vietnamese report (DOC-03)

- **D-39 `docs/v1-report.md`:**
  - Vietnamese prose; identifiers, code, commands and the honesty level names stay in English (IMPLEMENTED / SYNTHETIC-TESTED / REAL-VERIFIED / TRAINED-ON-REAL / BLOCKED).
  - **Decimal point**, stated in the header.
  - Same style as `docs/phase3-report.md`:
    - a header line, as at `:3-4` there: date, language split (Tiếng Việt; code, API and technical names in English), the decimal point, and a statement that every number comes from an artefact run on this machine;
    - then the status table first, the commands actually run, the measured tables and the explicit blockers.
  - Slides are referenced by `slide_id` and patients by `patient_key` only (R-27).
- **D-40 Required headings:** (checked by the test):
  - `## Tóm tắt trạng thái`
  - `## 1. Mục tiêu, phạm vi và các quyết định D1–D4`
  - `## 2. Kiến trúc hệ thống`
  - `## 3. So sánh bài báo và hệ thống`
  - `## 4. Dữ liệu TCGA-NSCLC`
  - `## 5. Mô hình thị giác, ablation kiểu Table 5 và đánh giá held-out`
  - `## 6. Heatmap attention và màn hình Screening`
  - `## 7. Kho tri thức, knowledge graph và GraphRAG`
  - `## 8. Sinh văn bản có căn cứ và cơ chế an toàn`
  - `## 9. AI Insight, hỏi đáp và báo cáo PDF`
  - `## 10. Đánh giá RAG, an toàn và hệ thống`
  - `## 11. Hiệu năng, tối ưu hóa và hardening`
  - `## 12. Tái lập từ bản checkout sạch`
  - `## 13. Khác biệt so với bài báo (P1–P11)`
  - `## 14. Giới hạn`
  - `## 15. Kiểm thử và các lệnh đã thực sự chạy`
  - `## 16. Kịch bản demo`
  - `## 17. Blocker, việc còn lại và v2`
  - `## Phụ lục A — Nguồn số liệu`
  - `## Phụ lục B — Mức trung thực theo yêu cầu`
  - `## Phụ lục C — ADR và artefact`
  - `## Lời cảm ơn và giấy phép`
- **D-41 Paper-vs-ours table:** (§3).
  - **Columns:** `Thành phần / chỉ số | Bài báo (CT 2-D, 4 lớp) | Hệ thống này (WSI, LUAD/LUSC) | Mức trung thực | Nguồn`.
  - **Rows:** modality/data, classes, split protocol, encoders, fusion, MIL, interpretability, training config, statistics, best accuracy, CV accuracy, per-class ROC-AUC, the four Table-5 rows vs V1–V4 (+V0, V5), calibration, query formulation, embedding + Qdrant, corpus, KG, LLM, safety, outputs (web + PDF title), RAG evaluation, latency, languages.
  - **Paper values** come from the committed `experiments/configs/paper_reference_values.yaml` (16 D-31: page, modality, `comparable: false`) and are cited through `[Sxx]` IDs, like ours. PAPER.md §4 serves only as the cross-check.
  - **Our metric cells.**
    - Each shows value [95% CI], n (patients and slides) and the CI method.
    - Each carries the label "model selection estimate" (CV) or "held-out estimate" (test, accessed once), per EVALUATION §8 honest reporting items 1–3.
    - A cell whose source is not TRAINED-ON-REAL (vision) or REAL-VERIFIED (RAG, safety, systems) shows BLOCKED and "—". Synthetic values never appear in this table (R-23).
  - **RAG rows** carry the truthful gold-set label (R-38: "student-authored", or "drafted with AI assistance and reviewed by the student"; always "not clinician-validated"). Every automatic-evaluator number sits next to its κ.
  - **Caveat:** every metric row says "không so sánh trực tiếp được (CT 4 lớp vs WSI 2 lớp)".
  - **Differences** are worded with the small-n rules ("no detectable difference at this sample size", with Δ and its CI; EVALUATION §3.8). Δ and CIs are read from the Phase 9, 16 and 17 artefacts; Phase 18 computes no new statistics (R-36).
- **D-42 Number provenance:**
  - **Markers:** every number in the body is followed by `[Sxx]`. Appendix A rows are `| Sxx | value | unit | artefact (repo-relative) | JSON pointer (RFC 6901) | honesty level | note |`.
  - **Module:** a torch-free `src/ai/wsi_ai/evaluation/report_sources.py`:
    - `parse_report(text) -> ParsedReport`;
    - `check_sources(parsed, repo_root) -> list[Issue]`. It checks that:
      - the artefact exists and is **git-tracked**;
      - the pointer resolves, and the value equals the rounded resolved value (or ×100 when the body shows `%`);
      - the row's honesty level equals the artefact's `honesty_level`, and no SYNTHETIC-TESTED row backs a performance number;
      - there are no unused or undefined IDs;
    - `check_requirements(parsed, requirements_md) -> list[Issue]`: Appendix B lists every v1 REQ-ID exactly once with a valid level, and any level below target has a reason;
    - `check_forbidden_content(text) -> list[Issue]`:
      - the `wsi_ai.privacy` patterns (R-28) and the user-specific absolute paths of D-27;
      - the Phase 17 D-50 published-report guard: no overlap of ≥ 80 characters with any active-index chunk, no raw LLM output, no canary (function name per 17-SUMMARY);
    - `check_acknowledgement(text) -> list[Issue]`: the closing section contains `TCGA_ACKNOWLEDGEMENT` and `GDC_CITATION` verbatim, imported from `wsi_ai.datasets.tcga_nsclc` (R-39).
  - **Git-ignored sources.** Some numbers live only in `experiments/runs/**` or `data/**`.
    - `check_report_sources.py snapshot` copies them into the committed `experiments/benchmarks/v1_report_sources.json`, schema `report-sources/1`, rows `{sid, value, unit, origin{path, pointer, sha256}, honesty_level}`. Appendix A cites that file.
    - As a result, `check` also works on a clean clone.
    - `--verify-origins`, used for the exit criterion on this machine, re-resolves every snapshot row against its origin and its sha256.
  - **CLI:** `experiments/check_report_sources.py {check,snapshot} REPORT [--requirements .planning/REQUIREMENTS.md] [--repo-root .] [--verify-origins]`, exit 0 (ok), 1 (issues) or 2 (usage).
  - **BLOCKED rows:** value "—" and no artefact.
- **D-43 Content rules:**
  - **§14** is the union of EVALUATION §8 honest reporting item 5, the Phase 16 REPORT limitations and Phase 17 D-51, plus Phase 18 items. It lists:
    - from EVALUATION §8: TCGA is not a screening population; FFPE DX only; ImageNet encoders, not pathology FMs; no external test; site effects; attention is not explanation; the VI evaluator limits; Selene's licence ambiguity;
    - the gold-set authorship label exactly as recorded (R-38, Q-J), always with "not clinician-validated";
    - from Phase 17 D-51: single annotator and pooling bias; cross-lingual NLI unverified; a ≈ 90% EN corpus; in-sample M1 confidences; KG self-audit; one machine;
    - further items: n ≈ 30 test patients; Δ < 0.04 AUROC is undetectable; Q4 quantisation and hardware latency; no clinician validation; the UI-05 status; the Q-D EN-only evidence status; non-commercial licences; local, single-user, no auth.
  - **§13** covers P1–P11 (PAPER §8) plus the R-24 extras (symmetric branch alignment, GAP, 256→224, no image augmentation, one bag per step, corrected paired statistics), each with its reason.
  - **Never:** clinical claims, or synthetic results presented as performance.
  - **Paper §7:** each admitted limitation is marked as addressed (calibration, RAG evaluation, latency) or not addressed (external validation, clinician assessment). The two remaining items are also answered: the small single dataset (ours: 150 TCGA patients, still small) and augmentation bias (ours: no image augmentation).

### H. Demo

- **D-44 Demo slides:** (a default; the user can override, U-3). The rule reads the Phase 16 `test/predictions.jsonl`, keeping only rows with `model_id == release.deployed_model_id` (the deployed member). Confidence is `calibrated_probabilities` when present, else `probabilities`, which is the R-30 `model_confidence` rule. It picks:
  - for LUAD and for LUSC, the correctly predicted slide whose confidence is closest to that class's median among correct predictions (ties go to the lowest `slide_id`);
  - plus the highest-confidence misprediction, if one exists, shown as the honest failure case.

  Reading the stored predictions evaluates no model, so it is not a new test access. `prepare` may then run app inference on these slides. After the Phase 16 unlock this is display, not evaluation: it never touches the test lock, and `test_access_count` stays 1. The result is written to `release_v1.yaml: demo`.
- **D-45 — `src/backend/scripts/demo_smoke.py {select, prepare, run} [--base-url http://127.0.0.1:8000] [--profile demo|repro] [--live-llm] [--out experiments/benchmarks/demo_smoke_v1.json]`** (schema `demo-smoke/1`). Under `--profile repro` (D-24 R12), the cached-insight and PDF checks become `skipped_by_policy` unless `--live-llm` is given.
  - **`select`:** applies D-44.
  - **`prepare`:** makes sure the inference results exist, generates and caches the EN and VI insights for the demo slides through the API, renders one report PDF, and waits on the jobs.
  - **`run`:** API-level rehearsal:
    - status;
    - screening/model card;
    - heatmap summary;
    - cached insight;
    - a dosage question (router template, 0 provider calls);
    - an emergency question: the urgent block is the first block after the optional synthetic watermark (R-34), and the phrase is taken from the Phase 13 router suite;
    - with `--live-llm`, the two paper questions ("What should I do right now?", "What tests or evaluations might the doctor recommend?");
    - PDF download (checks `%PDF-` and the title "AI Screening Support Report").
- **D-46 Demo script (report §16):** 11 steps, each with the action, the expected observation, the time and a fallback:
  1. `run_demo.sh`;
  2. choose the LUAD slide and pan/zoom;
  3. saved tissue mask and patch grid;
  4. Screening tab: subtype, class list, scope, "model confidence (not severity)", model card with CV and test metrics, banner;
  5. heatmap toggle, fade, threshold and hover; gallery click; caption;
  6. AI Insight (EN): chips, evidence drawer, licence;
  7. VI toggle: NCI translation notice, UNVERIFIED markers if UI-05 is not done;
  8. the two paper questions;
  9. dosage (out-of-scope badge) and emergency (callout first);
  10. PDF download and a walk through its sections;
  11. the LUSC slide, the misprediction case, and the assistant-status honesty (stop Ollama → "AI Insight unavailable", prediction unaffected).

  The fallback for a cold or busy LLM is the pre-generated cached insights, plus router-terminal questions, which need no LLM.

### I. Test counts and suites (DOC-04)

- **D-47 `src/backend/scripts/collect_test_counts.py [--with-live] [--out docs/test-counts.json]`:**
  - **Runs, with machine-readable reporters:**
    - `src/ai` pytest `--junitxml`;
    - `src/backend` pytest `--junitxml`;
    - `experiments` pytest `--junitxml`;
    - `npx vitest run --reporter=json --outputFile`;
    - `npx tsc --noEmit` and `npx vite build` (status only);
    - `npx playwright test --reporter=json` (field names UNVERIFIED);
    - the ruff gate (D-17);
    - with `--with-live`:
      - `pytest -m ollama` in `src/ai` and `src/backend`. Under R-33 the marker is the gate, `addopts` deselects it by default, and `WSI_RUN_OLLAMA_TESTS` is dropped (13 D-04/D-62);
      - the Phase 17 eval-env suite.
  - **Output:** schema `test-counts/1`: `{generated_at, commit, dirty, machine, suites[{id, command, cwd, collected, passed, failed, skipped, errors, skip_reasons{}, duration_s, conditions}]}`.
  - **Exit code:** ≠ 0 when anything fails.
  - **`--check PATH`** re-runs the suites and compares collected and passed counts with an existing record. It is used after the final commit, because at generation time the recorded `commit` is the parent and `dirty` is true.
- **D-48 Where counts are quoted:** AGENTS.md dev commands (`:72-83`), DEV_GUIDE §Testing and the TODO header quote the passed counts of the default suites only. The optional suites appear in DEV_GUIDE with their conditions. `test_quoted_test_counts_match_record` enforces this.
- **D-49 Baselines:** The v0.3 counts (207/88/4/16/1) are history. The Phase 18 baseline is whatever the suites count at the end of Phase 17, plus Phase 18's additions. No total is assumed in advance.

### Claude's Discretion
- Internal structure of the scripts, the table layout of doctor and triage output, and the exact wording of prose in English docs.
- Whether `doctor.py` reuses `LLMStatusService` or calls the provider directly (D-22).
- Which ≤ 3 fixes to apply among triaged candidates, and how, within D-10/D-11.
- The final list of frozen-tree patterns, as long as it covers every identity-bearing file (D-03).
- Vietnamese phrasing of the report (content rules in D-40..D-43 are fixed), Mermaid vs ASCII diagrams, and extra appendix tables.
- Adding a synthetic smoke test for `benchmark_inference_e2e.py`.
- Where to condense the historical v0.3 TODO items.
</decisions>

<plan_breakdown>
## Plan Breakdown

Setup for all commands below:

```bash
REPO="/media/Data/MyDocuments/D/Lecture/SE374_ComputerVisionInMedical/02. project/wsi-cancer-subtyping"
PY="$REPO/src/backend/.venv/bin/python"
SCRATCH="$(mktemp -d)"
```

### 18-01: Profiling + fixes + reproducible setup scripts + clean-venv verification

- **Objective:** Freeze the evaluated release, triage the measured bottlenecks, apply the hardening and ≤ 3 non-semantic fixes, package v1.0.0, and prove a clean-checkout reproduction on real artefacts.
- **Requirements:** DOC-01 (R). It also keeps DOC-04 green.
- **depends_on (R-37):**
  - the evaluated inputs: 16-02 (evaluated cards, `REPORT.md`, `docs/vision-heldout-report.md`) and 17-04 (`systems_v1.json`, `docs/phase17-report.md`; the 17-01/17-02 freezes come before it); *(2026-10-28: 17-04 is the dev-only closure; `systems_v1.json` and `docs/phase17-report.md` are deferred and not produced in v1)*
  - the code it calls:
    - 04-01 (JSON hygiene test, health change);
    - 05-04 (`wsi_ai.runtime.{paths,gpu_lease}`: the R-25/R-42 path helper and `GpuLease`/`read_holder`; 05 D-01, D-41);
    - 06-02 and 06-03 (downloader, builder `verify`);
    - 07-03 (`register_model.py`, V0), 08-01 (weights CLI), 09-03 (registered V4);
    - 11-02 (`sources validate`/`verify` with `--knowledge-dir`/`--raw-dir`) and 11-04 (`index build` with the R-51 directory flags, the public `index verify`, `index activate`);
    - 12-02 (`python -m wsi_ai.retrieval.cli open`, the public-opener check in R06);
    - 13-04 (pipeline, `LLM_SPECS`, versions), 14-03 (`LLMStatusService`, import guard), 15-03 (`report_pdf`, `report_render.json`).
- **Create:**
  - `experiments/configs/release_v1.yaml`
  - `src/ai/wsi_ai/release.py`, `src/ai/wsi_ai/maintenance.py`
  - `src/ai/tests/test_release.py`, `src/ai/tests/test_maintenance.py`
  - `requirements/constraints-linux-py312.txt`
  - `scripts/bootstrap.sh`, `scripts/run_demo.sh`
  - `src/backend/scripts/{doctor.py, perf_triage.py, profile_api.py, freeze_constraints.py, reproduce_v1.py}`
  - `experiments/benchmarks/benchmark_inference_e2e.py`
  - `src/backend/tests/{test_doctor.py, test_setup_scripts.py, test_no_path_leaks.py, test_route_id_validation.py}`
  - outputs `experiments/benchmarks/{bottlenecks_v1.json, api_latency_v1.json, inference_e2e_v1.json, phase18_perf_v1.json, repro_v1.json}`
- **Modify:**
  - `src/backend/app/api/routes/slides.py`, `src/backend/app/schemas/slides.py`, `src/frontend/src/services/api.ts`
  - `src/backend/tests/test_api_slides.py`
  - `src/backend/app/services/slide_registry.py`, `src/backend/tests/test_registry.py`
  - `src/backend/app/main.py`, `src/ai/pyproject.toml`, `src/ai/wsi_ai/__init__.py`, `src/backend/pyproject.toml`, `src/frontend/package.json` (+ `package-lock.json`)
  - the files touched by the triaged fixes
- **Ordered tasks:**
  1. **Release manifest.** Write `wsi_ai.release` and `release_v1.yaml` (D-02/D-03). Verify: `test_release.py` green; `"$PY" -m wsi_ai.release check --release experiments/configs/release_v1.yaml` exits 0.
  2. **Triage inputs.** Write `perf_triage.py`, `profile_api.py` and `benchmark_inference_e2e.py`, then run them on the real data (the GPU lease is held by the worker job) to produce `bottlenecks_v1.json`. Verify: every D-07 budget has a row; missing sources are `not_measured` with an owner.
  3. **Hardening H-1..H-6** (D-12..D-17). Verify with the tests below and the ruff gate.
  4. **Fixes.** Apply ≤ 3 fixes per D-10/D-11, with before/after (≥ 3 repeats) and D-04 evidence recorded in `phase18_perf_v1.json`. Verify: the release check still exits 0, or a user-approved `freeze --reason` is recorded (U-7).
  5. **Packaging** (D-19..D-23). Version bump, constraints, bootstrap, doctor and run_demo. Verify: `bash scripts/bootstrap.sh --dry-run`; `doctor --scope runtime` exits 0 on this machine; `run_demo.sh` serves `/api/health` on 127.0.0.1 only. Then **commit tasks 1–5**, because the reproduction clones `HEAD` and refuses a dirty tree.
  6. **Clean-checkout reproduction** (D-24/D-25, after U-1). Verify: `repro_v1.json` has `honesty_level: REAL-VERIFIED`, every step `ok` or `skipped_by_policy` with a reason, and IDs equal to the release.
  7. **All suites green**, then commit.
- **Tests to add:**
  - `test_release.py`:
    - `::test_frozen_tree_is_order_independent_and_path_sensitive`;
    - `::test_check_release_reports_changed_file`;
    - `::test_release_yaml_has_no_absolute_paths_or_barcodes`;
    - `::test_frozen_tree_matches_release` (skips with a reason if the YAML is absent);
    - `::test_release_module_imports_no_torch`.
  - `test_maintenance.py`:
    - `::test_prune_tmp_dry_run_lists_only_tmp_patterns`;
    - `::test_prune_tmp_skips_young_and_locked`;
    - `::test_prune_tmp_apply_removes_only_candidates`;
    - `::test_prune_tmp_never_follows_symlinks`;
    - `::test_du_reports_classes`;
    - `::test_maintenance_imports_no_torch`.
  - `test_api_slides.py`: `::test_health` (updated: `app_version` and `data_dir_ok` present; Phase 4's no-`data_dir` assertion kept) and `::test_health_reports_app_version` (equals `importlib.metadata.version("wsi-backend")`).
  - `test_registry.py`:
    - `::test_new_slide_in_nested_dir_is_discovered_without_restart`;
    - `::test_unchanged_tree_reuses_cache`;
    - `::test_tree_signature_cost_is_bounded` (300 synthetic dirs, < 50 ms).
  - `test_no_path_leaks.py`: `::test_get_responses_contain_no_filesystem_paths` and `::test_error_responses_contain_no_filesystem_paths`.
  - `test_route_id_validation.py`: `::test_every_path_parameter_rejects_malformed_ids[...]` and `::test_route_inventory_is_complete`.
  - `test_doctor.py`:
    - `::test_doctor_json_schema_and_exit_codes` (Ollama host `127.0.0.1:9`);
    - `::test_doctor_output_has_no_absolute_paths`;
    - `::test_doctor_flags_unknown_wsi_env_keys`;
    - `::test_doctor_never_calls_mutating_ollama_endpoints` (httpx MockTransport);
    - `::test_doctor_fails_when_test_doubles_enabled` (R-32);
    - `::test_doctor_does_not_import_torch`.
  - `test_setup_scripts.py`:
    - `::test_bootstrap_dry_run_quotes_paths_with_spaces`;
    - `::test_bootstrap_refuses_non_312_python` (a fake interpreter shim);
    - `::test_run_demo_binds_localhost_only`;
    - `::test_freeze_constraints_filters_editable_and_tools`;
    - `::test_reproduce_dry_run_plans_all_steps_and_refuses_dirty_tree`;
    - `::test_reproduce_knowledge_steps_offline_readonly_temp_outputs` (R-51, XR-13: in the dry-run plan, R05 is exactly `sources validate` + `sources verify --knowledge-dir <clone>/knowledge --raw-dir <data-root>/knowledge/raw`; R06's `index build` gets the real raw dir only as `--raw-dir` and temp `--normalized-dir`/`--indexes-dir`; `WSI_KNOWLEDGE_DIR` is the clone's `knowledge/`; no planned env value points `WSI_KNOWLEDGE_DATA_DIR` or `WSI_INDEXES_DIR` for R05–R06 at the data root; no `sources check`/`fetch` step exists; every `WSI_*` directory value is absolute);
    - `::test_reproduce_verifies_index_only_via_public_opener` (R-46, XR-06: after `index build`, the plan checks the index only with `index verify --audits --reembed`, `index activate` in the temp dir and `retrieval.cli open`; no planned command references `verify_staged_index` or a `.tmp-*` path, and a fixture run whose temp indexes dir still contains a `.tmp-idx_*` entry marks R06 failed);
    - `::test_reproduce_refuses_when_gpu_busy_elsewhere` (a live holder in the real `gpu.lock` sidecar, or a loaded Ollama model, gives exit 1 `gpu_busy_elsewhere` before R01);
    - `::test_perf_triage_marks_missing_artefacts_not_measured`;
    - `::test_perf_triage_applies_budgets`;
    - `::test_scripts_resolve_paths_independent_of_cwd` (doctor `--scope install --json` and `perf_triage` give the same output from the repo root and from a tmp CWD, R-25; with a relative `WSI_JOBS_DIR` the `wsi_ai.runtime.paths` helpers raise `PathConfigError`, and the doctor reports `paths.consistent: fail` instead of resolving it against the CWD, R-42).
- **Verification commands:**
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q`
  - `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q`
  - `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests -q`
  - `cd "$REPO/src/frontend" && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test`
  - `cd "$REPO" && "$PY" -m ruff check --isolated --select F,B --ignore B008 src/ai/wsi_ai src/backend/app src/backend/scripts experiments`
  - `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests/test_benchmark_json_hygiene.py -q` (Phase 4's guard over every new benchmark JSON)
  - `cd "$REPO" && "$PY" -m wsi_ai.release check --release experiments/configs/release_v1.yaml`
  - `cd "$REPO" && "$PY" src/backend/scripts/perf_triage.py --out experiments/benchmarks/bottlenecks_v1.json`
  - `cd "$REPO/src/backend" && .venv/bin/python scripts/profile_api.py --repeats 30 --out ../../experiments/benchmarks/api_latency_v1.json`
  - `cd "$REPO" && "$PY" src/backend/scripts/doctor.py --scope full --json "$SCRATCH/doctor.json"`
  - `cd "$REPO" && bash scripts/bootstrap.sh --dry-run --python /usr/bin/python3.12`
  - `cd "$REPO" && "$PY" src/backend/scripts/reproduce_v1.py --clone-to "$HOME/wsi-repro-v1" --data-root "$REPO/data" --out experiments/benchmarks/repro_v1.json`
- **Done when:**
  - all five suites are green, plus tsc, vite build and the ruff gate;
  - `bottlenecks_v1.json` has a verdict on every row;
  - every applied fix has before/after and equivalence evidence;
  - the release check passes;
  - `repro_v1.json` is REAL-VERIFIED;
  - `/api/health` carries no path.
- **Wave:** 1. The whole plan sits in this wave and is never split (R-37). Tasks 1–5 run on this machine; task 6 needs U-1.

### 18-02: Documentation + ADRs + final Vietnamese report + demo

- **Objective:** Make every doc match the code (enforced by tests), add the ADRs, write the Vietnamese v1 report with traceable numbers, prepare and rehearse the demo, and record the final suite counts.
- **Requirements:** DOC-02 (I), DOC-03 (I), DOC-04 (I,S).
- **depends_on (R-37):**
  - 18-01 (scripts, `release_v1.yaml`, the triage, perf and repro JSONs);
  - 16-02 and 17-04 (the numbers the report cites);
  - 06-03 (the README acknowledgement section and the runbook);
  - 14-03 (settings table, `KNOWN_ERROR_CODES`);
  - 15-03 (UI-05 state, report benchmark).
- **Create:**
  - `src/backend/tests/test_docs_consistency.py`
  - `src/ai/wsi_ai/evaluation/report_sources.py`, `src/ai/tests/test_report_sources.py`
  - `experiments/check_report_sources.py`, `experiments/tests/test_check_report_sources.py`
  - `src/backend/scripts/collect_test_counts.py`, `src/backend/tests/test_collect_test_counts.py`
  - `src/backend/scripts/demo_smoke.py`, `src/backend/tests/test_demo_smoke.py`
  - `docs/v1-report.md`, `docs/test-counts.json`, `experiments/benchmarks/demo_smoke_v1.json`, `experiments/benchmarks/v1_report_sources.json`
- **Modify:** `docs/{ARCHITECTURE,DECISIONS,DEV_GUIDE,PLAN,TODO}.md`, `AGENTS.md`, `README.md`, `experiments/README.md`, `experiments/configs/release_v1.yaml` (the `demo` block).
- **Ordered tasks:**
  1. **Docs consistency tests first** (D-27). They are expected to fail.
  2. **`report_sources` module, CLI and tests** (D-42). Verify on a fixture report.
  3. **ARCHITECTURE** (D-28).
  4. **DEV_GUIDE** (D-29), including the Reproduce section mirroring R01–R12.
  5. **DECISIONS** (D-36..D-38). Verify: the ADR tests pass.
  6. **README, AGENTS, PLAN, TODO and experiments/README** (D-30..D-34).
  7. **Demo** (D-44..D-46): `demo_smoke.py select`, then `prepare`, then `run`, writing `demo_smoke_v1.json` (U-3 confirms the slides).
  8. **`docs/v1-report.md`** (D-39..D-43). Verify: `check_report_sources.py snapshot`, then `check --verify-origins`, exits 0.
  9. **Counts.** `collect_test_counts.py` → `docs/test-counts.json`; update the quoted counts; the docs tests go green; all suites green; commit. After the commit, run `collect_test_counts.py --check docs/test-counts.json`.
- **Tests to add:**
  - `test_docs_consistency.py::*`: the 14 tests listed in D-27.
  - `test_report_sources.py`:
    - `::test_parse_sids_and_appendix`;
    - `::test_unresolved_pointer_is_an_issue`;
    - `::test_value_mismatch_is_an_issue`;
    - `::test_percent_rendering_accepted`;
    - `::test_unused_and_undefined_sids_reported`;
    - `::test_requirement_coverage_exactly_once`;
    - `::test_lower_than_target_requires_reason`;
    - `::test_forbidden_content_detected`;
    - `::test_acknowledgement_must_match_constants` (R-39);
    - `::test_untracked_artefact_or_snapshot_origin_mismatch_is_an_issue`;
    - `::test_report_sources_imports_no_torch`.
  - `test_check_report_sources.py::test_cli_exit_codes_on_fixture_report`.
  - `test_collect_test_counts.py`: `::test_parse_junit_counts`, `::test_parse_vitest_json` and `::test_counts_json_schema` (all on fixtures).
  - `test_demo_smoke.py`: `::test_select_rule_is_deterministic_and_prefers_median_confidence` and `::test_select_output_has_no_barcodes_or_paths`.
- **Verification commands:**
  - `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q tests/test_docs_consistency.py`
  - `cd "$REPO" && "$PY" experiments/check_report_sources.py check docs/v1-report.md --requirements .planning/REQUIREMENTS.md --verify-origins`
  - `cd "$REPO" && "$PY" src/backend/scripts/demo_smoke.py run --base-url http://127.0.0.1:8000 --out experiments/benchmarks/demo_smoke_v1.json` (with `bash scripts/run_demo.sh` running)
  - `cd "$REPO" && "$PY" src/backend/scripts/collect_test_counts.py --out docs/test-counts.json`
  - then the five suite commands from 18-01.
- **Done when:**
  - the docs tests and every suite are green, and the counts are recorded and quoted consistently;
  - both ADRs are present and the audit passes;
  - v1-report passes the checker with `--verify-origins`: every S-ID resolves to a tracked artefact, all 96 REQ-IDs are listed, the acknowledgement is verbatim, and there is no forbidden content;
  - the demo rehearsal passes;
  - U-9 review is requested.
- **Wave:** 2, the whole plan, after 18-01. The plan is never split across waves (R-37); its tasks need 18-01's scripts, numbers and `repro_v1.json`.
</plan_breakdown>

<specifics>
## Specific Ideas

- **Paper elements reproduced here:**
  - the paper's own limitations list (PAPER §7) becomes a checklist of what was addressed:
    - calibration: yes (Phases 7, 16);
    - RAG, grounding, provenance and KG evaluation: yes (Phase 17);
    - latency and throughput: yes (Phase 17 P1–P9 and Phase 18);
    - external or multi-institution validation: no (site-disjoint TCGA only);
    - clinician assessment: no;
  - Figs 8–9 become demo steps 4–10;
  - the report title (P9) is enforced in the demo rehearsal.
- **Paper deviations reported in §13, with reasons:**
  - P1 CT → WSI MIL (D1);
  - P2 lr/bs inconsistency → small grid with a shared lr;
  - P3 test vs validation → a site-disjoint test unlocked once;
  - P4 no patient grouping → patient and site grouping;
  - P5 image augmentation → class weights plus seeded subsampling;
  - P6 Grad-CAM → ABMIL attention;
  - P7 unspecified KG → a curated, evidence-quoted KG;
  - P8 RAG not evaluated → Phase 17;
  - P9 title;
  - P10 RTX 3080 → RTX 3050 4 GB with Q4 and GPU arbitration (or the Phase 4 fallback model);
  - P11 EN → EN/VI;
  - plus the R-24 extras.
- **Paper reference values** (PAPER §4; "CT, 4 classes — not comparable"):
  - best "test" accuracy 98.67%;
  - CV validation accuracy 98.74 ± 0.19;
  - per-class ROC-AUC 0.9989–1.0000;
  - Table 5: single CNN 96.85/96.40, single transformer 97.42/96.98, concat 97.88/97.45, concat + channel attention 98.67/98.21 (acc/F1).
- **Our reference values for triage:**
  - Phase 3: idle tile p95 11.4 ms; tile p95 during extraction 17.6 ms; resnet extraction 504 patches/s; cache hit 1.7 ms; ABMIL forward 0.94 ms on CUDA.
  - Phase 1 (synthetic): 85 MB backend RSS; 308 rps.
  - Where they are: `docs/phase3-report.md` §10 (504 patches/s) and §12, and `docs/PLAN.md` (Phase 1).
  - The raw `perf_results/{phase1, phase3_feature_extraction, phase3_viewer_responsiveness}.json` exist locally but are git-ignored (`.gitignore:254`). The committed triage therefore cites the report sections, and reads the local JSON only as a cross-check.
  - SUMMARY Key numbers: planning estimates, as reconciled by Phase 17.
- **Detectability wording** for the Table-5 comparison: at n ≈ 120 development slides, differences of about 0.04 AUROC or less cannot be detected (VISION §6; EVALUATION §3.8).
</specifics>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Milestone decisions and scope
- `.planning/research/SUMMARY.md`:
  - R-01..R-40, especially R-01, R-02, R-03, R-17, R-23, R-24 and the cross-phase interface decisions R-25..R-40, which win (R-25 paths, R-26 GPU order, R-27/R-28 identifiers and leak scans, R-29 tested = registered, R-30 confidence, R-32 fixture switches, R-33 `ollama` marker, R-34 render order, R-36 statistics, R-37 waves, R-38 gold-set label, R-39 acknowledgement, R-40 isolation);
  - the contract reconciliation R-41..R-51 (2026-09-29), which wins over older wording here, in particular R-42 (absolute-only `WSI_*` directories), R-46 (index verification: public opener after publish, staged validation internal to the builder) and R-51 (offline corpus reproduction);
  - open questions Q-A..Q-J;
  - Key numbers.
- `.planning/ROADMAP.md` §Phase 18 (goal, success criteria, plans 18-01/18-02).
- `.planning/REQUIREMENTS.md` §Hardening and documentation (DOC-01..04), §Traceability (the 96 v1 IDs), §v2, §Out of Scope.
- `.planning/PROJECT.md` §Constraints, §Key Decisions.
- `.planning/research/PAPER.md` §4 (reference values), §7 (limitations), §8 (P1–P11), §9 (component mapping).

### Area research (the Recommendations sections)
- `.planning/research/EVALUATION.md` §5 (systems method), §7 (artefact layout), §8 (acceptance and honest reporting; mandatory limitations), §3.8 (small-n wording).
- `.planning/research/CODEBASE-INTEGRATION.md` §3 (dependency deltas), §5 (backward-compatibility risks), §7.
- `.planning/research/DATASET.md` §6 (exact acknowledgement and citation wording), §12.
- `.planning/research/CORPUS.md` §6.6 (attribution rendering), §10.
- `.planning/research/GENERATION-SAFETY.md` §2.7 (status texts), §4.2 (API < 20 ms rule), §12 (settings), §14.
- `.planning/research/RETRIEVAL.md` §10 (index identity, layout, CLI, `WSI_RAG_INDEX_ID`).
- `.planning/research/REPORT-UI.md` §6 (PDF), §Recommendations (the docs/ADR row; ≤ 5 s render).
- `.planning/research/VISION.md` §6 (ablation matrix, detectability), §11.
- `.planning/codebase/CONCERNS.md` (loose pins, path leak, synchronous API work, PID liveness, no auth).

### Neighbouring phase contexts (interfaces consumed)
- `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md`:
  - D-01 (fingerprints);
  - D-41..D-43 (audits);
  - D-44..D-48 (systems method, P1–P9, reconciliation);
  - D-49..D-51 (report generator, published-report guards, wording and mandatory limitations).
- `.planning/phases/16-vision-held-out-evaluation/16-CONTEXT.md` D-03/D-04 (test identity, prior-peek disclosure), D-28 (run layout), D-30/D-31 (report, `paper_reference_values.yaml`), D-33/D-34 (model card 1.1).
- `.planning/phases/15-ai-insight-follow-up-q-a-pdf-report-ui/15-CONTEXT.md` D-63 (render benchmark), D-70 (UI-05 closure), Deferred (the About/licences page).
- `.planning/phases/14-assistant-service-integration/14-CONTEXT.md`:
  - D-03 (import rule) and D-11 (`KNOWN_ERROR_CODES`, `PUBLIC_MESSAGES`);
  - D-17 (test isolation) and D-18 (settings table);
  - D-36/D-37 (`LLMStatusService`, `assistant-status/1`);
  - D-40..D-42 (guard, `ollama` marker, live runs);
  - D-43 (ADR-25).
- `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md` D-06 (`LLM_SPECS`), D-28 (router), D-33 (ruleset), D-51 (`GENERATION_VERSIONS`), D-60/D-62 (CLI, live-test markers). The revised ruleset hash also covers `privacy.py` and `text/normalize.py`.
- `.planning/phases/12-graphrag-retrieval/12-CONTEXT.md` (`retrieval_real_smoke.json`; D-20 the public-opener wrapper; D-35 `retrieval.cli open` and `index search`).
- `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md` (reconciled 2026-09-29): D-02 row 18 (the exact R05/R06 commands), D-05 (knowledge env names: `WSI_KNOWLEDGE_DIR`, `WSI_KNOWLEDGE_DATA_DIR`, `WSI_INDEXES_DIR`, `WSI_RAG_INDEX_ID`), D-11 (`sources.lock.yaml`), D-17/D-19 (`sources validate`/`verify`), D-35–D-37 (identity, layout, build inputs vs outputs), D-39/D-40 (public `verify_index`/`open_verified_index`, `index verify`/`activate`), D-41 (corpus report).
- `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md` D-01 (paths API, absolute-only env policy), D-41 (`GpuLease`, `read_holder`).
- `.planning/reviews/2026-09-29-cross-phase/{REVIEWS,ADJUDICATION}.md`, `findings.json` (XR-06, XR-13) and `.planning/phases/18-hardening-packaging-final-documentation/18-REVIEWS.md`.
- `.planning/phases/10-explainability-screening-output-ui/10-CONTEXT.md` (heatmap perf gates and outputs; ETag endpoints).
- `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md` (variant ids table, report wording, deferred fp16 cache).
- `.planning/phases/08-dual-path-encoders-cohort-features/08-CONTEXT.md` D-14..D-16 (weights CLI, `--accept-license`, availability), D-45.
- `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md` D-04 (no test-slide predictions before Phase 16), D-30/D-31 (model card, `register_model.py`).
- `.planning/phases/06-tcga-nsclc-cohort-acquisition-qc/06-CONTEXT.md`:
  - D-07 (offline builder), D-40 (downloader CLI);
  - D-49..D-52 (redaction, leak test, acknowledgement constants, docs);
  - Deferred (the registry refresh, and the `file_size_bytes` quasi-identifier).
- `.planning/phases/04-feasibility-spikes-repo-hygiene/04-CONTEXT.md` D-04 (benchmark-JSON policy), D-14/D-15 (HYG-03 path removals), D-39 (ADR-26..ADR-30).
- 05- and 11-CONTEXT now exist (listed above); their names are used here verbatim. Not present yet: every `NN-SUMMARY.md`. Take the names that actually landed from the SUMMARY files once they exist, and report any difference from the CONTEXT names as a deviation.

### Docs to rewrite or verify
- `docs/ARCHITECTURE.md`, `docs/DECISIONS.md` (ADR-1..24, plus ADR-25 and later from earlier phases), `docs/DEV_GUIDE.md`, `docs/PLAN.md`, `docs/TODO.md`, `AGENTS.md`, `README.md`, `experiments/README.md`.
- `docs/phase3-report.md`: the style template for `docs/v1-report.md`.
- `docs/phase8-report.md`, `docs/dataset-tcga-nsclc.md`, `docs/vision-heldout-report.md` and `docs/phase17-report.md` (created by Phases 8, 6, 16 and 17).
- `.planning/templates` (GSD): `/home/khangpt4/.claude/gsd-core/templates/context.md`.
</canonical_refs>

<code_context>
## Existing Code Insights

Line numbers were verified on 2026-09-28 at commit `8b2dd35`. Earlier phases will shift them; re-verify before editing.

### Reusable Assets
- **`src/backend/scripts/perf_check.py:25-28`:** runs the backend through `.venv/bin/python` and measures over HTTP with httpx. Template for `profile_api.py` and `demo_smoke.py`.
- **`src/frontend/tests/browser/global.setup.ts`:**
  - `:17` venv python;
  - `:47-55` isolated `WSI_*` env;
  - `:56-65` uvicorn + `vite preview --port 4173 --strictPort`;
  - `:69-70` health wait.

  This is the pattern for `run_demo.sh`.
- **`src/ai/wsi_ai/features/feature_store.py`:**
  - `:259-284` `_FileLock` (non-blocking `LOCK_EX|LOCK_NB` at `:280`);
  - `:330-331` tmp and lock naming.
- **`src/ai/wsi_ai/imaging/patch_manifest.py`:** `:94` tmp naming, `:149-157` `atomic_publish_dir`.
- **`src/ai/wsi_ai/models/checkpoint.py`:** `:243` tmp naming, `:293-311` `software_versions`.
- **`src/ai/wsi_ai/features/extractor.py:250-268`:** `software_versions`.
- **`src/ai/wsi_ai/features/weights.py`:** `:25-50` download (`torch.hub`, sha prefix), `:53-68` CLI (Phase 8 extends it).
- **`experiments/register_model.py:27-31`:** CLI arguments (Phase 7 extends them).
- **Existing benchmarks:** `experiments/benchmarks/benchmark_feature_extraction.py:91-100` and `viewer_responsiveness.py:45-51` (Phase 17 adds `--load`).
- **`src/backend/tests/test_analysis_api.py`:**
  - `:25-28` weights skip marker;
  - `:56-64` `ai_settings`;
  - `:67-93` `write_synthetic_checkpoint`;
  - `:178-196` subprocess import guard (Phase 14 switches it to FORBIDDEN_MODULES).
- **`src/backend/tests/conftest.py:52-99`:** fixtures `data_dir`, `wsi_path`, `settings` (isolated dirs), `app`, `client`, `slide_id`.
- **`src/backend/app/errors.py:23-27`:** `WsiError.code` and `status_code` class attributes, which allow introspection for the docs test.

### Established Patterns
- IDs, never paths, in APIs.
- Atomic tmp-then-rename publishes.
- Explicit installs, pinned by sha256 or digest.
- Synthetic results are never reported as performance.
- Honesty levels on every claim.
- The API process is torch-free (tested).
- Tests isolate every writable dir.
- Committed small JSON goes in `experiments/benchmarks/` (the Phase 4/8/14/15/17 precedent); raw runs go in git-ignored `experiments/runs/` (`.gitignore:232`).
- Phase reports are `docs/phaseN-report.md`.
- ruff is configured at `src/backend/pyproject.toml:49-55`; ruff 0.16.8, pytest 9.1.1 and mypy 2.3.1 are installed in the venv.
- `uv` exists (miniconda) but is not part of the documented setup.

### Integration Points
- **Health route** (Phase 4 HYG-03 removes `data_dir` first, so these lines will shift): `src/backend/app/api/routes/slides.py:17-27` (`:25` puts `data_dir` in the response today); `src/backend/app/schemas/slides.py:25-29` (`:28`); `src/frontend/src/services/api.ts:29-34` type, `:63-65` `fetchHealth` (no TSX consumer); `src/backend/tests/test_api_slides.py:10-16`.
- **Registry:** `src/backend/app/services/slide_registry.py:58` (cache field), `:61-70` (top-level mtime check), `:77` (`os.walk`), `:92` (cache set), `:98-109` (`resolve` scans `discover()`).
- **Versions:**
  - `src/backend/app/main.py:84` (`version="0.3.0"`);
  - `src/ai/pyproject.toml:7` (`0.2.0`), `:24-27` `[ml]`;
  - `src/ai/wsi_ai/__init__.py:19`;
  - `src/backend/pyproject.toml:7`, `:22` (`wsi-ai[ml]>=0.2.0`);
  - `src/frontend/package.json:3` (`0.1.0`).
- **App factory:** `src/backend/app/main.py:61-72` (lifespan, JobService), `:85-91` (CORS; `allow_headers=["*"]`).
- **Settings:** `src/backend/app/core/config.py:22-27` (`WSI_` prefix, `env_file=".env"` at `:24`, `extra="ignore"` at `:26`), `:30` (the comment says relative paths resolve against the process CWD, which is why D-05a is needed), `:31-68` (fields), `:75-95` (resolved dirs).
- **Identity:** `src/ai/wsi_ai/inference/results.py:25` (`INFERENCE_PIPELINE_VERSION`), `:28-30` (`compute_inference_id`).
- **Worker error table:** `src/ai/wsi_ai/workers/analysis_worker.py:148-162` (local to `_classify`; not enumerable, hence D-27 uses `wsi_ai.workers.errors` from Phase 14).
- **Job lifecycle:** `src/backend/app/services/job_service.py:35-39` (PID liveness via `os.kill`; PID-reuse fragility deferred); `src/ai/wsi_ai/workers/job_store.py:147-148` (WAL, `busy_timeout`).
- **Git-ignore:** `.gitignore:225-235` (data rules; Phase 4 rewrites them), `:153` (`.venv`), `:254-255` (`perf_results/`, `*.perf.json`).
- **Docs anchors:**
  - `docs/ARCHITECTURE.md:1` (title "Phases 1–3"), `:122-140` (API table);
  - `docs/DECISIONS.md:343-347` ("Not yet decided");
  - `docs/DEV_GUIDE.md:63-81` (config), `:83-99` (testing), `:118-130` (troubleshooting);
  - `AGENTS.md:72-83` (commands with counts);
  - `README.md:6-13` (status);
  - `docs/PLAN.md:6-15` (pointer note, committed in `72ea79c`);
  - `docs/TODO.md:115-119`.
- **Environment facts:**
  - `src/backend/.venv/pyvenv.cfg` says `version = 3.14.6` with miniconda as `home`, but `bin/python → /usr/bin/python3.12` (3.12.3) is what actually runs. This is a mixed venv; D-21 and D-22 handle it.
  - `pip freeze`: torch 2.14.0 with `nvidia-*-cu13` wheels; 76 packages; editables `wsi_ai` and `wsi_backend`.
  - Ollama 0.32.4 at `/usr/local/bin/ollama`.
  - `pdftotext` and `pdffonts` are present.
  - The disk has 589 GB free (ntfs3, `fmask=0022`).
  - Scripts are tracked as mode 100644.
  - The leaked synthetic manifest `data/processed/slide_5ba9d48a1b38abdf/ext_71127863600863c3` is still present.
  - `docs/s44163-026-01492-w.pdf` is tracked (committed in `72ea79c`), not untracked.
  - `python3.12-venv` is installed (`import venv, ensurepip` works), and Pango is found as `libpango-1.0.so.0`.
  - The ruff F/B gate currently reports 14 findings (D-17), identical with and without `--isolated`.
</code_context>

<risks>
## Risks

| Risk | Impact | Mitigation | How detected |
|---|---|---|---|
| Earlier-phase artefacts missing or renamed (Phase 4/10/16 paths UNVERIFIED) | Triage or report rows cannot be filled | The rows become `not_measured` or BLOCKED with the owner phase; names come from the SUMMARY files; nothing is estimated | `perf_triage.py` rows; `check_report_sources.py` issues |
| A post-evaluation fix silently changes evaluated behaviour | Phase 16/17 numbers no longer describe v1 | Release freeze (D-03), equivalence evidence (D-04), non-semantic-only rule; U-7 for exceptions | `test_frozen_tree_matches_release`; `wsi_ai.release check`; EvidencePack hash compare |
| The UI-05 VI review or a Q-D decision lands after the freeze | The VI generation numbers are stale | `freeze --reason` with user approval; report §10 names the affected Phase 17 numbers | `frozen_tree.history`; report checker |
| The clean install resolves differently (Python 3.14 default, torch wheel, missing libopenslide or Pango) | Reproduction fails | The bootstrap enforces 3.12; the constraints file; doctor install checks | bootstrap exit code; doctor `pkg.*` / `sys.*` |
| The mixed working venv hides reproducibility problems | False confidence | A fresh clone plus a fresh venv for R01; the `python.venv_config` warning | `repro_v1.json` R01/R02; doctor |
| Docs drift after rewriting | DOC-02 regresses | `test_docs_consistency.py` in the backend suite | the backend suite |
| Mistyped numbers in the Vietnamese report | Dishonest report | `[Sxx]` provenance and the checker; dot decimals | `check_report_sources.py` exit ≠ 0 |
| Live demo fails (cold LLM, GPU busy, 4 GB VRAM) | Bad demo | Pre-generated cached insights, router-terminal questions, doctor pre-flight, rehearsal | `demo_smoke_v1.json` |
| Path or identifier leaks (health, errors, report) | Violates the no-paths / DATA-06 rules | H-1, H-3, H-4, checker forbidden-content rules | the path-leak, ID-fuzz and forbidden-content tests |
| Stale `.tmp-*` dirs or caches fill the disk | Jobs fail | `maintenance du/prune-tmp`; doctor disk check | `du` report; `disk.free` |
| `.env.example` stays stale (agent deny rule) | New users miss settings | U-2 with the DEV_GUIDE table as the source | Manual check by the user |
| ADR number collisions from parallel phases | Broken references | Audit test; renumber on landing | `test_adr_numbers_unique_and_contiguous` |
| Fix scope creep | The phase never closes | ≤ 3 fixes; everything else deferred with a reason | `bottlenecks_v1.json` verdicts |
| Spaces in the repo path; ntfs3 exec bits | Scripts break | Quote every path; invoke with `bash` and `python`; test with a space in the tmp dir | `test_bootstrap_dry_run_quotes_paths_with_spaces` |
| Scripts resolve data dirs from the CWD (`config.py:30`) | Wrong or empty dirs; false reproduction results | D-05a path helper (R-25); explicit dirs into `Settings` | `test_scripts_resolve_paths_independent_of_cwd`; doctor `paths.consistent` |
| `ollama pull` replaces a pinned digest because the tag moved upstream | The evaluated LLM is gone; generation numbers go stale | No pull in verify mode; pulling is a user action; fail closed on a mismatch (D-24 R04, D-26) | doctor `ollama.llm_digest` |
| The report cites git-ignored run artefacts | Its numbers cannot be checked from the repo | Committed `v1_report_sources.json` snapshot with origin sha256 (D-42) | `check_report_sources.py check` on a clone; `--verify-origins` here |
| Test doubles left enabled during the demo or R12 | Fake output presented as real | `env.test_doubles_off` doctor check (R-32); `run_demo.sh` requires the doctor to pass | `test_doctor_fails_when_test_doubles_enabled` |
| The reproduction writes into the real knowledge store, or defaults miss the real raw files (XR-13) | The read-only promise is broken, or R05/R06 verify nothing | Real raw only as `--raw-dir`; `WSI_KNOWLEDGE_DATA_DIR`, normalized and index outputs under `<tmp>`; cloned registry and lock; no network (R-51) | `test_reproduce_knowledge_steps_offline_readonly_temp_outputs`; R06 `checks{}` sha listings |
| The reproduction "verifies" a staged or half-published index (XR-06) | A false REAL-VERIFIED claim | Verification only through the public `index verify`, `read_active_index` and `retrieval.cli open` after publish; staged validation stays internal to the builder (R-46) | `test_reproduce_verifies_index_only_via_public_opener`; no `.tmp-idx_*` left |
| The clone's temp `gpu.lock` does not arbitrate with a running dev app (R-02) | GPU/RAM contention or OOM during R06/R12 | Pre-run GPU-idle check on the real lock and Ollama `/api/ps`; U-1 asks the user to stop the dev app | `test_reproduce_refuses_when_gpu_busy_elsewhere` |
</risks>

<user_actions>
## User Actions & Approvals

- **U-1 Approve the clean-checkout reproduction run.**
  - **Default:** verify mode. A fresh `git clone` goes to `~/wsi-repro-v1` and a fresh venv is created. The pip and npm caches may be reused; otherwise torch and CUDA wheels, several GB (UNVERIFIED), are downloaded.
  - **Rebuilt:** the RAG index (built from the real pinned raw documents, read-only, and activated inside a temp dir; R-51) and the model registration (into a temp dir).
  - **Before the run:** stop the dev app and any batch CLI, and leave no Ollama model loaded; the script refuses otherwise (`gpu_busy_elsewhere`, D-24).
  - **Verified by hash, not downloaded again:** slides, features, runs and the Ollama models (digest check only).
  - **Optional:**
    - `--fresh-weights` re-downloads the 3 encoders. `--accept-license cc-by-nc-4.0` for ConvNeXtV2 is passed only if the user gives it in their own message (Q-C).
    - `--pull-models` can replace blobs in the system Ollama store, so it is off by default.
    - `--live-llm`.
  - **Blocks:** DOC-01 at R.
- **U-2 Update `.env.example` and `src/backend/.env.example`** from the DEV_GUIDE configuration table. Agents and tests never read or edit them.
- **U-3 Confirm the demo slides** chosen by D-44, including showing a misprediction, or name other slides. Then rehearse the demo once. **Blocks:** the final demo section.
- **U-4 Keep or remove the tracked paper PDF `docs/s44163-026-01492-w.pdf`** (committed in `72ea79c`).
  - **Default:** keep it. CC BY-NC-ND 4.0 allows verbatim non-commercial redistribution with attribution, and the README states this (D-30).
  - Removing it (`git rm --cached`) is the user's call; git history keeps the blob either way.
- **U-5 Decide whether to recreate the main `src/backend/.venv`** (mixed pyvenv.cfg) after the reproduction passes. **Default:** keep it; recreating is recommended.
- **U-6 Q-F / UI-05.** If the native Vietnamese medical review is not signed off, the report shows UI-05 as BLOCKED and **the milestone cannot be marked complete**. Phase 18 itself can still close at its own levels.
- **U-7 Approve any semantic change** after the freeze, together with a re-run of the affected Phase 17 subset. **Default:** none are made.
- **U-8 Optionally delete** the leaked synthetic manifest `data/processed/slide_5ba9d48a1b38abdf/` (phase3-report §13 item 6). Agents never delete user data dirs.
- **U-9 Review `docs/v1-report.md`** for content accuracy and any supervisor format requirements. **Blocks:** the final sign-off of DOC-03. The I level is reached without it.
- **U-10 Server-wide Ollama tuning** (systemd `Nice=`, `num_thread`, `OLLAMA_KV_CACHE_TYPE`). Only if the triage recommends it. **Default:** not applied (Q-I precedent).
</user_actions>

<exit_checklist>
## Exit Checklist

- **DOC-01 (R):**
  - `experiments/benchmarks/bottlenecks_v1.json` covers every D-07 budget, each row with a verdict and a source (or `not_measured` plus the owner phase).
  - `experiments/benchmarks/phase18_perf_v1.json` has before/after (≥ 3 repeats, ≥ 10% improvement) and D-04 evidence for each applied fix (≤ 3).
  - `api_latency_v1.json` and `inference_e2e_v1.json` are REAL-VERIFIED.
  - `experiments/benchmarks/repro_v1.json` is `REAL-VERIFIED`:
    - all steps are `ok`, or `skipped_by_policy` with a reason;
    - doctor full scope has `fail = 0`;
    - `idx_`, `model_id` and weights sha256 equal `release_v1.yaml`;
    - the weights CLI, the digest check, the builder and downloader, index build and activate (temp), and registration (temp) are all covered;
    - **XR-13 (R-51):** R05 shows `sources validate` and `sources verify` exit 0 against the clone's `knowledge/sources.lock.yaml` with `--raw-dir <data-root>/knowledge/raw`. R06's `checks{}` show the raw-tree and lock sha256 listings unchanged, nothing created under `<data-root>/knowledge`, the real `active.json` unchanged, and the normalized, index and `active.json` outputs only under the recorded `<tmp>` root. `test_reproduce_knowledge_steps_offline_readonly_temp_outputs` is green;
    - **XR-06 (R-46):** R06 records the build's `published_verified: true`, then `index verify --audits --reembed` exit 0, `read_active_index` in the temp dir, and `retrieval.cli open` ok, with no `.tmp-idx_*` left behind. `test_reproduce_verifies_index_only_via_public_opener` is green;
    - `test_reproduce_refuses_when_gpu_busy_elsewhere` is green, and `repro_v1.json` records the pre-run GPU-idle check.
  - `python -m wsi_ai.release check` exits 0, covering the frozen tree, the Phase 17 fingerprints and the R-29 weights.
  - Phase 4's `test_benchmark_json_hygiene.py` is green over every new `experiments/benchmarks/*.json`.
  - Tests green:
    - Phase 4 `test_health` (no `data_dir`) and `test_health_reports_app_version`
    - `test_new_slide_in_nested_dir_is_discovered_without_restart`
    - `test_scripts_resolve_paths_independent_of_cwd`
    - `test_get_responses_contain_no_filesystem_paths`
    - `test_every_path_parameter_rejects_malformed_ids`
    - `test_route_inventory_is_complete`
    - `test_doctor_*`
    - `test_setup_scripts.py::*`
    - `test_maintenance.py::*`
    - `test_release.py::*`
  - The ruff F/B gate (`--isolated`) reports 0 findings, down from 14.
- **DOC-02 (I):**
  - `test_docs_consistency.py::*` (14 tests) green.
  - Updated: `docs/ARCHITECTURE.md` (v1.0), `docs/DEV_GUIDE.md` (15 sections, including Reproduce R01–R12), `docs/DECISIONS.md` (ADR audit, R-xx table, "Not yet decided" resolved), `docs/PLAN.md` (pointer), `docs/TODO.md` (v1.0 status by requirement), `AGENTS.md` (rules, map, counts), `README.md` (status, legend, acknowledgements, licences), `experiments/README.md` (pointer).
- **DOC-03 (I):**
  - `docs/v1-report.md` exists with the D-40 headings, the D-41 table, P1–P11 plus the R-24 extras, the §14 limitations and the §16 demo script.
  - `experiments/check_report_sources.py check docs/v1-report.md --requirements .planning/REQUIREMENTS.md --verify-origins` exits 0:
    - every `[Sxx]` resolves to a tracked artefact with a matching honesty level;
    - all 96 v1 REQ-IDs are listed once with their achieved level;
    - the TCGA acknowledgement and GDC citation are verbatim (R-39);
    - nothing forbidden appears.
  - The paper-vs-ours table shows no synthetic value, and every metric cell has n, a CI and a model-selection or held-out label.
  - `demo_smoke_v1.json` passes.
  - U-9 review requested.
- **DOC-04 (I,S):**
  - `docs/test-counts.json` (from `collect_test_counts.py`) shows 0 failures across wsi_ai, backend, experiments, vitest and Playwright, plus tsc, vite build and the ruff gate.
  - The counts quoted in AGENTS.md, DEV_GUIDE §Testing and TODO equal the record (`test_quoted_test_counts_match_record`).
  - New counts = end-of-Phase-17 baseline + Phase 18 additions. The expected additions are about +22 wsi_ai; about +40 backend plus 4 × the number of fuzzed path parameters; +1 experiments; 0 vitest and Playwright. The exact values come from the JSON.
  - `collect_test_counts.py --check docs/test-counts.json` passes after the final commit.
- **Invariants:**
  - the API import guard (FORBIDDEN_MODULES) is still green;
  - `527fffca099d25b1` and `feat_4f087f39734f8c14` are still pinned;
  - `INFERENCE_PIPELINE_VERSION` is unchanged since Phase 9;
  - `test_access_count` is still 1.
- **ADRs added** (next free numbers after ADR-25 and the Phase 4–17 ADRs): ADR-A "v1 packaging and deployment target"; ADR-B "Post-evaluation change policy (release freeze)".
</exit_checklist>

<deferred>
## Deferred Ideas

- **Containers or Docker, remote or multi-user deployment, authentication:** v2 or out of scope (ADR-A "Revisit if").
- **Semantic tuning** (Ollama `num_thread`/`num_ctx`/KV cache type, retriever k, evidence budget, prompts): v2 with re-evaluation (U-7/U-10).
- **fp16 feature-cache format and an in-RAM per-fold bag cache** (Phase 9 deferral): v2. Training is complete, and the change would alter feature identity.
- **Moving tissue-mask and patch persistence into worker jobs** (CONCERNS): v2 (DMU), unless triage shows tile failures.
- **Other job and process items:**
  - the `kb_index_build` job kind: v2 (the CLI suffices);
  - an assistant-data prune CLI (deleting insights, conversations and reports by age): v2;
  - a job cancel endpoint: v2;
  - PID-reuse-robust worker liveness: v2.
- **An About/licences UI page:** v2 (README plus the `AboutLicences` block suffice).
- **The `file_size_bytes` quasi-identifier** (a Phase 6 deferral): GDC file sizes are public, so a size can be matched to a file. This is accepted for v1 because the app is local and single-user and already holds the slides. ARCHITECTURE §8 documents it, and removal goes to v2 DMU-02.
- **Stricter tooling:**
  - a hash-locked requirements file (`--require-hashes`): v2;
  - a mypy gate: v2;
  - a full-rule ruff gate: v2.
- **Report formats:** PDF or DOCX export of `docs/v1-report.md`, at the user's request (open question).
- **Milestone housekeeping:** refreshing `.planning/codebase/*` and `.planning/OVERVIEW.vi.md`, the git tag and the milestone archive go to `/gsd-complete-milestone`.
- **Model and RAG extensions:** SSE streaming (V2-04), reranker (V2-05), guard model (V2-06), CPTAC external test (V2-02), a ~300-patient cohort (V2-03), pathology foundation encoders (V2-01), FFPE Normal class (V2-07), CT reproduction track (V2-08), VI patient corpus (V2-09), patient-level prediction (V2-10).
</deferred>

---
*Phase: 18-hardening-packaging-final-documentation*
*Context gathered: 2026-09-28 · adversarial review and revision: 2026-09-29*
