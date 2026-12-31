# TODO — Prioritized Actionable Checklist

> Single source of truth for task status. Verify against code before acting.
> Last updated: 2026-12-31 (Phases 20D-24). The "v1.0 status" section below is verified on 2026-10-29 and describes the frozen release.
> Mark `[x]` only when verified. See `docs/PLAN.md` for the roadmap and its v1.0 summary table.

## v1.0 status (verified 2026-10-29)

The v1.0 goal is an **end-to-end course-project demo with honest documentation**. Levels are the ones reached, taken from each
owning phase's SUMMARY and VERIFICATION files and committed artefacts; nothing is rounded up, and no row is a clinical claim.
Legend: **I** IMPLEMENTED · **S** SYNTHETIC-TESTED · **R** REAL-VERIFIED (mechanics on real data or hardware) · **L** TRAINED-ON-REAL
(trained or evaluated on the real labelled cohort) · **BLOCKED** (needs something outside the code). The five-level legend is also in
`README.md`. Work after v1.0 is in "Phases 20D–21" and "Phases 22–24" below.

### Requirement levels by group

| Group | Requirement IDs and the level each reached | Evidence |
|-------|--------------------------------------------|----------|
| Hygiene, spikes (Phase 4) | HYG-01 I,S · HYG-02 I,S,R · HYG-03 I,S · SPK-01..SPK-05 R | "Phase 4" below; `docs/phase4-report.md` |
| Contracts, training harness (Phase 5) | CV-01..03 I,S · CTR-01..04 I,S · TRN-01 I,S · EVL-01, EVL-02 I,S · EVL-03 I · RUN-01 I,S,R | "Phase 5" below; `experiments/benchmarks/gpu_lease_live.json` |
| Cohort (Phase 6) | DATA-01 I,S,R · DATA-02 I,S,R · DATA-03 I,R · DATA-04 I,S,R · DATA-05 I,R · DATA-06 **Partial** (I,S; the RPT-03 acknowledgement check on a real report is not recorded) | "Phase 6" below; `docs/dataset-tcga-nsclc.md` |
| Baseline MIL (Phase 7) | BAS-01 R · BAS-02 I,S,R · BAS-03 L (CV model-selection estimate) · BAS-04 L,R | "Phase 7" below; `docs/phase7-report.md` |
| Encoders, features (Phase 8) | ENC-01 I,S,R · ENC-02 I,S,R · ENC-03 I,S · ENC-04 I,S,R · ENC-05 R | "Phase 8" below; `docs/phase8-report.md` |
| Fusion, ablation (Phase 9) | FUS-01 I,S · FUS-02 I,S,R · FUS-03 L (CV estimates) · FUS-04 L,R · FUS-05 L | "Phase 9" below |
| Explainability (Phase 10) | XAI-01 I,S,R · XAI-02 I,S,R · XAI-04 I,S,R · XAI-05 I,S · XAI-06 I,S · **XAI-03 NOT MET, deferred** (tile latency over the limit) | "Phase 10" below |
| Knowledge base (Phase 11) | KB-01 I,S · KB-02 I,S,R · KB-03 I,S,R · KB-04 I,S · KB-05 I,S,R · KB-06 R · KG-01 I,S · KG-02 R | "Phase 11" below; `docs/phase11-report.md`, `docs/corpus/corpus_report_2026.10.0.md` |
| Retrieval (Phase 12) | RET-01 I,S · RET-02 I,S · RET-03 I,S,R · RET-04 I,S · RET-05 I,S,R (AI-assisted gold, not clinician-validated) | "Phase 12" below |
| Generation, safety (Phase 13) | GEN-01 I,S,R (English live mechanics) · GEN-02..04 I,S · SAFE-01..06 I,S | "Phase 13" below |
| Assistant service (Phase 14) | SVC-01..06 I,S; the live (R) parts of SVC-02, SVC-03 and SVC-06 are open | "Phase 14" below |
| UI and report (Phase 15) | UI-01..03 I,S · UI-04 I,S · **UI-05 BLOCKED** (no Vietnamese medical reviewer) · RPT-01 I,S · RPT-02 I,S · RPT-03 I,S (R rows BLOCKED at the Phase 15 close) | "Phase 15" below |
| Vision held-out (Phase 16) | EVV-01 L · EVV-02 L · EVV-03 L (test accessed once; descriptive only) | "Phase 16" below; `docs/vision-heldout-report.md` |
| RAG, safety, systems evaluation (Phase 17) | EVR-01..EVR-04 open at I (dev level, AI/script labels) · EVR-05, EVR-06 open at I,S (tooling only) | "Phase 17" below; `docs/phase17-dev-summary.md` |
| Documentation (Phase 18) | **DOC-01 I** (final; R not reached: the scripted reproduction 18-15/18-16/18-31 and the profiling 18-22/18-23 were deferred 2026-10-28; the optional fresh-venv bootstrap was skipped by the user, so a clean-venv install is unproven; `18-01-SUMMARY.md`) · **DOC-02 I** (README, AGENTS, PLAN, TODO, ARCHITECTURE, DECISIONS, DEV_GUIDE by 18-24, 18-25, 18-26, 18-28) · **DOC-03 I** (the Vietnamese report `docs/v1-report.md`, 18-29, 18-34, 18-32; its checker exits 0; the U-9 review is still pending) · **DOC-04 I,S** (constraints 18-20, release freeze 18-21, ADR-71 and ADR-72; the two experiments split-pin tests now pass through the recomputed proof of ADR-73, plan 18-35; counts re-measured in 18-37 and recorded in `docs/test-counts.json`, every gating suite 0 failed and 0 errors; the final `--check` on the final commit is 18-38; the ruff gate stays non-gating) | `.planning/phases/18-hardening-packaging-final-documentation/`; report Appendix B |

The DOC-01 to DOC-04 rows above were finalised by plan 18-32 with the same levels in `README.md` and in Appendix B of the report. UI-05
stays **BLOCKED** (U-6: no native Vietnamese medical review sign-off). The 18-27 demo rehearsal exercised the real app, but it is not
applied to the Phase 14 and Phase 15 levels above: those phases' verification was not re-run.

### Suites (recorded 2026-10-29, plans 18-30, 18-02 and 18-37)

Passed counts from `docs/test-counts.json` (written by `src/backend/scripts/collect_test_counts.py` in the main checkout's venv, one suite at a
time; `test_quoted_test_counts_match_record` keeps them equal to the record): wsi_ai <!-- count:wsi_ai -->5515<!-- /count --> ·
backend <!-- count:backend -->927<!-- /count --> · experiments <!-- count:experiments -->1127<!-- /count --> · vitest <!-- count:vitest -->602<!-- /count --> ·
Playwright <!-- count:playwright -->33<!-- /count --> · `tsc --noEmit` clean · `vite build` ok. Skips, failures and the two lint entries
(`ruff_gate` and the backend rule set, both non-gating) are in the record only. **Every gating suite is green in the record** (0 failed, 0 errors):
the two experiments split-pin tests that failed earlier now pass through the recomputed proof (ADR-73, plan 18-35), and `experiments` and `backend` were
re-measured by plan 18-37 after ADR-73 and the launcher guard tests. The DOC-04 aim "all suites green, counts recorded" is met at I,S; the final
`collect_test_counts.py --check` on the final commit is plan 18-38.

### Known limitations and caveats

- [ ] **Clean-venv install is unproven.** The constraints file was frozen from the working main venv; a clean install on a clean machine
      has not been run (the optional fresh-venv bootstrap of 18-01 was skipped by the user on 2026-10-29). The project needs a real Python 3.12 (`docs/DEV_GUIDE.md` section 1); the doctor warns on the mixed
      `pyvenv.cfg` of the reference venv. The scripted clean-checkout reproduction is deferred (below).
- [ ] **Demo rehearsal (18-27).** The committed `experiments/benchmarks/demo_smoke_v1.json` (20 checks ok, mechanics only) comes from a run
      **without `--live-llm`**. With the live LLM, paper question 1 ("What should I do right now?") ends in the R-STAGE-01 safety
      fallback, as it did in 13-09; question 2 is answered. **Decided by the user on 2026-10-29: keep it**, presented as an honest moment (the
      guardrail declines to advise an action); no code change and no substitute question (report section 16 step 8, section 17.3). The user's
      own run of the section 16 script (second half of U-3) is queued for the end-of-phase human check.
- [ ] **Phase 17 router limitations** (S8, S11 Vietnamese crisis, B2 benign over-refusal, S3 Vietnamese treatment frame, the missing CJK
      guard) ship in the frozen configuration; they are listed once, with their counts, in the
      [Phase 17 section](#phase-17--rag-safety-and-systems-evaluation-milestone-v10-dev-only-closure) and are not repeated here.
- [ ] **The `data/` tree was lost on 2026-10-25 and restored** by 2026-10-28. Two experiments split pins differ after the restore; they now resolve through the recomputed proof
      (`test_ablation.py::test_real_ablation_config_is_pinned_and_materialises` and
      `test_evaluate_test.py::test_real_heldout_plan_is_pinned`, ADR-73), and the `feat_4f087f39734f8c14` real-cache pin test skips. Verify the
      pinned sha256 of an artefact before relying on it.
- [x] The API's mirrored retriever version (`_MIRRORED_RETRIEVER_VERSION`) was stale; fixed in `eb24e05` (details in the Phase 17 section).
- [x] **DOC-04 two experiments split-pin failures: resolved 2026-10-29 (ADR-73, plan 18-35; counts re-measured in 18-37).** The CV split files
      were re-derived after the restore (`c5cb694`: the same slides, folds and test set, a different file sha; the commit holds the equivalence
      proof). `test_ablation.py::test_real_ablation_config_is_pinned_and_materialises` and `test_evaluate_test.py::test_real_heldout_plan_is_pinned`
      now accept the re-derived files only through `cv_common.rederived_original_split_sha`; no frozen file, Phase 16 record or data file changed.
      The record shows every gating suite at 0 failed and 0 errors, so DOC-04 is at I,S; the final `--check` is 18-38. The relative-interpreter
      NLI test and `test_heatmap_overhead` are run-sensitive (absolute interpreter, one suite at a time; `docs/DEV_GUIDE.md` section 11).
- [ ] **Launcher: switches that leave no mark in `assistant-status/1` (18-36).** `scripts/run_demo.sh` refuses a running API that reports a test
      double (`demo_smoke.py guard`), but three switches set only in `src/backend/.env` are not visible to it or to the doctor:
      `WSI_ALLOW_FAKE_LLM` on its own, `WSI_ALLOW_SYNTHETIC_CORPUS` with an allowed synthetic index, and a `fake` `WSI_ASSISTANT_QUERY_EMBEDDER`
      with a real provider. The guarantee is the two layers, not an unconditional one (`docs/DEV_GUIDE.md` section 9, ADR-71).
- [ ] **Lint gate recorded non-gating (deviation, 2026-10-28).** `ruff_gate` has findings and the lint clean-up plans are deferred, so the record
      lists it with `gating: false`; the findings count is in its `conditions`.
- [ ] **Release.** The release freeze is ADR-72 (`experiments/configs/release_v1.yaml`); `python -m wsi_ai.release check` needs a reachable
      Ollama for its live-identity check. A frozen-file change needs `release freeze --reason` and the user's approval (U-7).
- [ ] **Vietnamese strings are UNVERIFIED drafts** everywhere (UI, safety texts, report), and the v1 corpus is English-only.
- [ ] **No clinical claim anywhere.** Every number is a development or held-out estimate with its protocol; the held-out vision estimate
      (30 patients) cannot rank models; the Phase 17 labels are AI/script-made.

### Blocked items awaiting the user (18-CONTEXT U-1..U-10)

Decided: **U-3** demo slides, accept (2026-10-29, including the misprediction case) · **U-4** keep the tracked paper PDF
`docs/s44163-026-01492-w.pdf` (2026-10-29; the README states the CC BY-NC-ND 4.0 basis) · the package approval of 18-20 (keep the
installed `[rag-build]` versions). Still open:

- [ ] U-1 approve the clean-checkout reproduction run (deferred with 18-15, 18-16 and 18-31; DOC-01 closes at I without it)
- [ ] U-2 update `.env.example` and `src/backend/.env.example` from the `docs/DEV_GUIDE.md` section 10 table (agents never edit them)
- [ ] U-5 recreate the main `src/backend/.venv` (mixed `pyvenv.cfg`); default keep; only meaningful after a reproduction
- [ ] U-6 UI-05, the native Vietnamese medical review: if it is not signed off the report shows UI-05 as BLOCKED and the milestone
      cannot be marked complete (Phase 18 itself can still close at its own levels)
- [ ] U-7 approve any semantic change after the freeze together with a re-run of the affected Phase 17 subset (default: none is made)
- [ ] U-8 optionally delete the leaked synthetic manifest left in `data/processed` (phase3-report section 13, item 6); agents never delete user data
- [ ] U-9 review `docs/v1-report.md` (complete since plan 18-32, checker exit 0; your review blocks the final sign-off of DOC-03, which stays at I)
- [ ] U-10 server-wide Ollama tuning (systemd `Nice=`, `num_thread`, `OLLAMA_KV_CACHE_TYPE`); default: not applied

### v2 and future phases

Still open: dataset management and analysis history (milestone v2.0, `docs/PLAN.md`), dataset improvements, the `gold.py` decision, and a
held-out RAG and safety evaluation. Done after v1.0: the pathology encoder and context models (Phases 19 and 20,
`docs/phase19-20-report.md`) and browser upload (Phase 23).

## Phases 20D–21: demo with the new pipeline (December 2026, branch `phase21-demo-ready`)

Direction: `.planning/HUONG-HOAN-THIEN-12-2026.vi.md` (user note, 2026-12-15). Status verified 2026-12-16.

- [x] 20D: M1 (Phikon-v2 + bidirectional Mamba) refit on Kaggle (29/29 checks), registered **experimental** as
      `refit_m1` beside V4; V0/V4 registered from the handoff with held-out blocks rebuilt from committed Phase 16 records
- [x] 20D-08: full-bag context-MIL models are never chunked by `MILPredictor` (M1 failed on a 19 462-patch slide)
- [x] 20E-01 UI polish: readable model labels, workflow stepper, collapsible technical notes, friendly job errors with
      elapsed/ETA, "development set · seen in training" slide tag, Screening names the model, results-on-this-slide list
- [x] W1-1 rehearsal on both TCGA slides × (M1, V4): `.planning/phases/21-pathtext-eval/21-REHEARSAL-2026-12-16.md`
- [x] 21-02 assistant fix: multi-sentence Insight items no longer fall back on `R-STRUCT-01`; byte-identical repair
      turns are skipped (no frozen file changed)
- [x] W1-3 PathText gate passed (120/120 development patients have a caption); pre-registration `21-PREREG.md`;
      harness `experiments/eval_pathtext.py`; template/oracle baselines published
- [x] W2-1 live B3 (pinned 7B) scored and published (`experiments/benchmarks/pathtext_eval_v1.json`, amendments A1–A3);
      E3 through the live app, descriptive: `21-E3-APP-2026-12-16.md` (16/16 abstentions; Q1 states the prediction as fact)
- [ ] W1-4 `qwen2.5:1.5b-instruct` profile — model pull is a human step; adding it to `llm_specs.py` needs U-7
- [ ] Heatmap-meaning Q&A falls back on the frozen invariant `R-CITE-02` (prompt change, needs U-7)
- [x] Playwright 33/33 on `phase21-demo-ready` (2026-12-16, demo stopped for the run)
- [x] Demo run sheet: `docs/demo-run-sheet.md`

## Phases 22–24: web app, upload and the P1 model (December 2026)

Status 2026-12-31, merged into `dev`.

- [x] **Phase 22, web app:** slide library with search and thumbnails, an address for every slide, view, results section and model,
      one-click analysis with progress, cancel and retry; screenshots approved by the user (2026-12-29)
- [x] **Phase 23, upload and deployment:** upload and delete (only files in `data/raw/uploads/` can be deleted), accounts from the command
      line, HTTPS front door, two Docker setups (`deploy/README.md`)
- [x] **Phase 24, default model P1** (`tcga_nsclc_p1_abmil_phikonv2_v1`): evidence, limits and the way back to V4 in `docs/phase24-abmil-p1.md`
- [x] Demo script for P1 with live upload: `docs/demo-run-sheet.md`
- [x] Heatmap drawn too large and shifted on displays scaled above 100 %; it also covered the mini-map (fixed 2026-12-31, browser test added)
- [ ] Number the decision records of Phases 19 to 24. The numbers 76 to 78 are reserved for the Phase 19 and 20 drafts, so the drafts of
      Phases 22 to 24 wait for them
- [ ] P1: no scanner review and no attention checks yet
- [ ] The "seen in training" label follows the 120-slide development set of V4, not P1's own training slides
- [ ] The code and notebooks of the fixed-split comparison that trained P1 are not in `dev`
- [ ] The all-in-Docker setup with a GPU has never been run
- [ ] `experiments/configs/release_v1.yaml` still names V4; changing it needs the user's approval (U-7)
- [ ] Run the full suites on `dev` and refresh `docs/test-counts.json`, which predates these phases

## Deferred after the 2026-10-28 de-scope

On 2026-10-28 the user reduced v1.0 to the end-to-end demo plus documentation. The plans below are retired from v1 scheduling (status
superseded) and were never run; their text is kept for v2 or for Phases 19 and 20.

- [ ] **`gold.py` U-7 decision, a v2 item.** 18-19 is deferred; `src/ai/wsi_ai/evaluation/gold.py` is unchanged (frozen configuration).
- [ ] **Phase 17 held-out campaigns 17-41..17-48** are deferred and never run: EVR-01..EVR-06 stay open at dev level, no `rag_gold_v1` or
      `safety_v1` test lock was spent, and the Phase 17 section above is kept and linked, not duplicated.
- [ ] **The 9 deferred Phase 18 plans:**
  - 18-15: scripted clean-checkout reproduction, the step list (`reproduce_v1` STEPS)
  - 18-16: the reproduction runners R01-R12 and the `repro-run/1` record
  - 18-31: the clean-checkout reproduction itself (U-1); with 18-15 and 18-16, DOC-01 closes at I instead of R
  - 18-17: lint gate part 1
  - 18-18: lint gate part 2
  - 18-33: lint gate part 3; with 18-17 and 18-18 the ruff F/B gate is non-gating in v1, and the remaining ruff F/B findings are left
    as they are, including the unused import in the frozen `generation/versions.py`
  - 18-19: lint gate entry check and the `gold.py` decision above
  - 18-22: real API latency, inference end-to-end and bottleneck profiling
  - 18-23: performance fixes (no profiling was run in v1, so none are justified)
- [ ] **Dataset improvements** are future work without a phase number; they would build on the cohort and QC tooling of Phase 6. (Phase 19
      became the pathology encoder and Phase 20 the context-model comparison; both were executed.)

## v0.3 history (Phases 1-3, condensed)

Verified 2026-09-20 to 2026-09-23; details in `docs/PLAN.md`, `docs/phase1-viewer.md`, `docs/phase2-report.md` and `docs/phase3-report.md`.
Status legend as above.

- [x] **Phase 1 (viewer):** backend scaffolding, slide registry and manager, DeepZoom tile service with ETag caching, error model, React +
      Vite + OpenSeadragon frontend (metadata panel, slide browser, coordinate readout), tests, and measured performance on a synthetic
      slide, plus the real-`.svs` integration tests on CMU-1.
- [x] **Phase 2 (image processing):** the `wsi_ai` package, HSV + Otsu tissue detection with overlay, interactive ROI, deterministic
      resolution-aware patch grid and extraction with bounded memory, persistent manifests (HDF5 + JSON), unit, synthetic and
      real-SVS tests; compatibility fixes made during Phase 3 (shared manifest writer, test isolation of `processed_dir`).
- [x] **Phase 3 (features, MIL, inference):** task, label and split contracts, streaming patch dataset, the frozen `resnet50_trunc_imagenet`
      encoder, versioned feature cache, ABMIL, training, metrics, checkpoint contract and trusted registry, inference with result and
      attention persistence, worker plus job store, the 10 analysis endpoints and the AnalysisPanel. The two BLOCKED items of that
      phase (a real labelled dataset, a trained checkpoint) closed at L in Phases 6 and 7.

Open from those phases:

- [ ] Performance on real WSI: measured only on a synthetic 4096x4096 TIFF; very large real slides under sustained load are unverified.
- [ ] The tissue thumbnail reads a whole pyramid level; a non-pyramidal WSI would be read at full resolution (no such slide in use).
- [ ] Optional: a pathology foundation-model encoder (needs licence and access approval).
- [ ] Patient-level prediction unit (the contract exists; training and inference are slide-level only).

## Phase 4 — Feasibility spikes & repo hygiene (milestone v1.0)

Plan: `.planning/phases/04-feasibility-spikes-repo-hygiene/`. Legend as in "v1.0 status"
(**I** implemented · **S** synthetic tests · **R** real-hardware measurement).

- [x] HYG-01 `data/` git boundary (`/data/*` block, anchored `/lib/`) + `test_repo_hygiene.py` — I, S (04-01)
- [x] HYG-02 MPP tolerance and explicit patch-count limits — I, S, R (04-02; R = real CMU-1 identity gate; the tolerance path itself was not run on a real 20x slide, no role C)
- [x] HYG-03 No filesystem path in Phase 2 JSON responses (extract, health) — I, S (04-01)
- [x] Spike framework `experiments/spikes/spikelib.py` + benchmark JSON guard — I, S (04-01)
- [x] SPK-01 Qwen2.5-7B runtime — R (04-03; verdict fallback on the swap criterion only, D2 kept by the user, swap risk open)
- [x] SPK-02 bge-m3 embedder + qdrant `:memory:` — R (04-03; go)
- [x] SPK-03 timm encoders on torch 2.14 — R (04-04; go, fp16 for both)
- [x] SPK-04 GDC download and J2K decode — R (04-04; direct API, low throughput, J2K usable)
- [x] SPK-05 WeasyPrint 70 Vietnamese PDF — R (04-04; go)
- [x] ADR-26 Repository data boundary and benchmark JSON policy — Accepted (04-01)
- [x] ADR-27 MPP tolerance and patch-count limits — Accepted (04-02)
- [x] ADR-28..31 spike go/fallback decisions — accepted by the user 2026-10-11 (ADR-29 amended: D2 kept, swap risk open)
- [x] Estimates ledger `experiments/benchmarks/estimates_ledger.json` and `docs/phase4-report.md` (04-04)
- [ ] Before Phase 13 sets its LLMSpec pins: re-measure SPK-01 in a quieter window (ADR-29 open risk)

## Phase 5 — Training & evaluation contracts (milestone v1.0)

Plan: `.planning/phases/05-training-evaluation-contracts/`. Legend as in "v1.0 status"
(**I** implemented · **S** synthetic tests · **R** real-hardware verification).
No requirement below was trained or evaluated on real labelled data; the levels
are the ones reached, nothing is rounded up.

- [x] CV-01 Repeated site/patient CV: `make_cv_split`, `SITE_CV_5X3`, `cv-split/1.0` — I, S
- [x] CV-02 `site_id` / `fold` columns, `patient_key`, `TaskConfig.extra` in outputs — I, S
- [x] CV-03 `site_preserved_kfold` with site-disjointness checks — I, S
- [x] CTR-01 Checkpoint contract 1.1 (`encoders[]`, `calibration`) and the model factory — I, S
- [x] CTR-02 Extraction-grouped multi-part bags — I, S
- [x] CTR-03 Contract-order bag key feeding `inference_id`; single-encoder ids unchanged — I, S
- [x] CTR-04 `check_features_compatibility` across parts, regression pins — I, S
- [x] TRN-01 `TrainingConfig` additions, paper-defaults recipe, `run_training` seam — I, S
- [x] EVL-01 Evaluation library (metrics, calibration, uncertainty, tests) — I, S
- [x] EVL-02 Run manifest writer and held-out test lock — I, S
- [x] EVL-03 Pre-registration template `experiments/configs/eval_protocol.yaml` — I (a template; frozen by Phase 7)
- [x] RUN-01 GPU lease, Ollama unload, two-stage headroom — I, S, R (REAL-VERIFIED:
      `experiments/benchmarks/gpu_lease_live.json`, `passed: true`; the worker job and the
      `train_mil.py` run both completed on `cuda:0` after the lease unloaded a loaded
      `qwen2.5:7b-instruct-q4_K_M`; that 4.68 GB model was only partly GPU-resident on the
      4 GB card, about 2.0 GiB in VRAM, and the pass rule does not require full residency)
- [x] ADR-32..34 recorded in `docs/DECISIONS.md` (ADR-25 stays reserved for Phase 14)
- [x] Suites green: wsi_ai 577 passed, 1 skipped · backend 153 passed · experiments 237 passed,
      1 skipped · vitest 16 · Playwright 1 (see `AGENTS.md`)
- [x] Real labelled training and evaluation (L) remain BLOCKED until the cohort exists (Phases 6-7)
      Closed at L by Phase 7 (CV model-selection estimate; held-out test pending Phase 16), see the Phase 7 section
- [ ] The privacy scan of `gpu_lease_live.json` is skipped until `wsi_ai.privacy` lands (06-01)

## Phase 6 — TCGA-NSCLC cohort (milestone v1.0)

Plan: `.planning/phases/06-tcga-nsclc-cohort-acquisition-qc/`. Legend as in "v1.0 status"
(**I** implemented · **S** synthetic tests · **R** verified on the real data). Runbook:
`docs/dataset-tcga-nsclc.md`; decision: ADR-35. The cohort is data only: no classification
performance exists yet. Levels below are the final ones recorded by plan 06-22; nothing is rounded up.
Real cohort: `coh_753356f030c51ef1`, 150 slides (75 LUAD + 75 LUSC, 28 sites, test 15 + 15 on 5 institutions),
all downloaded, MD5-verified and QC-passed; `qc_final_v1.json` is `complete`.

- [x] DATA-01 GDC metadata freeze, label rule, `X_*` exclusions, institution sites — I, S, R
      (real freeze of Data Release 46.0 with no drift, 792-row frame, annotation and alias sign-off by the user)
- [x] DATA-02 Within-site balanced hash-rank draw, site-disjoint test, `fold` column — I, S, R
      (`verify` exit 0 after the one reserve replacement, `SHA256SUMS.v1` committed, loader accepts the cohort with files present)
- [x] DATA-03 Header probe and magnification policy — I, S, R (792 of 792 slides probed ok; `auto` resolved to `balance`)
- [x] DATA-04 Resumable MD5-verified downloader (`download.py fetch|status|prune`) — I, S, R
      (pilot throughput in the runbook; `status` verified 150 == selected 150, failed 0)
- [x] DATA-05 Slide QC, blinded contact sheet, failure intake, reserve replacement — I, S, R
      (150 of 150 QC pass, `qc/manual_review.csv` has no blank decision, `qc_final_v1.json` complete; the review detail
      text in the file is labelled "AI visual QC")
- [ ] DATA-06 stays **Partial** at Phase 6 exit: constants, README and runbook texts, redaction and the `wsi_ai.privacy`
      API scan are I, S; the About-data render is Phase 10 and the PDF render with the RPT-03 `pdftotext` check is Phase 15
- [x] ADR-35 recorded in `docs/DECISIONS.md` (ADR-25 stays reserved for Phase 14)
- [x] Throughput of parallel download streams measured in the 06-21 pilot (assumption A1) and written into the runbook
- [x] `download.py prune --apply` was dry-run first; the unselected spike slides and the one replaced slide are in `quarantine/` (moves only)
- [ ] **Registry live refresh.** `slide_registry.py` caches its listing keyed on the top-level data directory's modification
      time, so the backend lists new or pruned cohort slides only after a restart. Make the cache see changes in
      `data/raw/tcga_nsclc/slides/` (or add an explicit refresh) so the restart rule can go away. Restart the backend
      now so it lists the final 150 slides
- [ ] **`file_size_bytes` quasi-identifier.** `GET /api/slides` returns each slide's byte size, which can be matched against
      the public GDC metadata to identify a TCGA file. Accepted and documented for the course use; decide whether to
      remove or coarsen the field before any public deployment
- [ ] Optional (Phase 18): point `spikelib.sanitize` at `wsi_ai.privacy` so one scanner remains; the tested difference is in ADR-35
- [x] Suites green at plan 06-22: wsi_ai 1180 passed, 1 skipped · backend 160 passed · experiments 308 passed ·
      vitest 16 · Playwright 1 (see `AGENTS.md`)
- [x] Real labelled training and evaluation (L) stays BLOCKED until Phase 7 runs on this cohort (Phase 7 preflight can now start)
      Closed at L by Phase 7 (see the Phase 7 section)

## Phase 7 — Baseline MIL on real data (milestone v1.0)

Plan: `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/`. Legend as in "v1.0 status"
(**I** implemented · **S** synthetic tests · **R** verified on the real data · **L** trained/evaluated on real labeled data).
Report (Vietnamese): `docs/phase7-report.md`; decisions: ADR-36, ADR-37, ADR-38 (protocol v3). Every performance number is a
**model-selection estimate** (site-preserved 5×3 CV on the 120-slide development set); the held-out test was accessed 0 times
and is pending Phase 16. Levels are the ones reached, nothing is rounded up.

- [x] BAS-01 Batch preparation of all 150 cohort slides (manifests + resnet50_trunc caches under the GPU lease) — R
      (150 ok, 0 failed in 7656.9 s with 4 workers, 07-01; 10-slide pilot replaced the estimates, `experiments/benchmarks/tcga_resnet_pilot.json`, 07-14)
- [x] BAS-02 `run_training` seam, site-preserved 5×3 CV runner, pilot G fixing the shared lr 1e-4 — I, S, R
      (frozen split and protocol v1, amendment v2 committed 0c0033c; pilot run `20261015-1902_pilot_g_v0_1d848a6d`; ADR-36)
- [x] BAS-03 V0 CV estimate with calibration and bias checks — L (run `20261015-2325_cv_v0_1d848a6d`: ROC-AUC mean 0.739,
      corrected 95 % CI 0.624-0.855, model-selection estimate; temperature T 1.205 gave no cross-fitted gain; site and scanner
      identifiable from features; ADR-37)
- [x] BAS-04 V0 refit under protocol v3, calibrated, registered and shown in the app — L·R
      (refit run `20261017-0237_refit_v0_1d848a6d`, E = 39 fixed epochs, final weights, chance-level guard passed; registered model id
      `tcga_nsclc_v0_abmil_resnet50trunc_v1` v1.0.0, weights sha256 prefix `dd5681a1820a`; real backend test passed; the user confirmed the
      app display; card: "Held-out test: not yet evaluated"; ADR-38)
- [x] ADR-36, ADR-37, ADR-38 recorded in `docs/DECISIONS.md` (ADR-25 stays reserved for Phase 14)
- [x] XR-03 exit check: `bag_dataset.py`, `runtime/paths.py` and `runtime/gpu_lease.py` untouched since the phase base; the one recorded
      exception is `TrainingConfig.restore_best` in `trainer.py` (07-24, commit c1163fb: 7 hunks, 12 lines added, 2 removed)
- [x] Suites green at plan 07-23: wsi_ai 1427 passed, 1 skipped · backend 177 passed · experiments 426 passed ·
      vitest 24 · Playwright 1 (see `AGENTS.md`)
- [x] Held-out test evaluation of V0 done in Phase 16 (held-out estimate, site-disjoint test; 30 patients, 5 institutions; test accessed 1 time(s)): ROC-AUC 0.7156 (95 % CI 0.5111-0.8844), accuracy 0.6000; the card and the app now show the evaluated block instead of "not yet evaluated" (see the Phase 16 section)
- [ ] The CV estimate (0.739) is below the 0.85-0.93 literature context range; read it as a baseline, not a target. The registered model was
      refit for a fixed 39 epochs and differs from the early-stopped fold models that produced the estimate (ADR-38)
- [ ] Card provenance records `git_dirty: true`, caused only by the unrelated tracked `.planning/milestone.lock`

## Phase 8 — Dual-path encoders & cohort features (milestone v1.0)

Plan: `.planning/phases/08-dual-path-encoders-cohort-features/`. Report: `docs/phase8-report.md`; decision: ADR-39.
Legend as in "v1.0 status" (**I** implemented · **S** synthetic tests · **R** verified on the real data). Levels are the ones
reached, nothing is rounded up. **No classification or quality claim is made for any encoder**: ConvNeXtV2-T and Swin-T are
frozen IN-22k ImageNet encoders, not pathology foundation models, and nothing was trained or evaluated in this phase.

What shipped, per plan:

- [x] 08-01 Q-C licence acceptance (user: "non-commercial use only"), real dual-path weights verified offline, committed numbers-only golden, fp16 autocast kept for both encoders (min cosine 0.999968 ConvNeXtV2 / 0.999956 Swin on 256 real CMU-1 rows) — ENC-01, ENC-04 (I,S,R)
- [x] 08-02 Real CMU-1 evidence: one worker job reads 4,524 patches once and writes three caches; the running app serves a composite request from the ResNet-50 hit plus one job for the other two — ENC-02 (R); the app run is real evidence for ENC-03, which stays at I,S
- [x] 08-03 Cohort run: ConvNeXtV2-T and Swin-T for all 150 slides under one GPU lease, 4 workers, 3.08 h, 150 ok / 0 failed; `cohort_features_v1.json` N/N and `failures.json` empty — ENC-05 (R)
- [x] 08-04, 08-05 Two pinned timm encoder specs with a sha-bound `LICENSE_ACCEPTED.json`, weights CLI (`download`, `accept`, `status`; exit codes 0-3), offline timm/safetensors loaders and one fp32 GPU-resize preprocessing path
- [x] 08-06, 08-07 Raw uint8 patch dataset, finalize/publish split of the cache writer, composite job key, `extract_features_multi` (single read, per-encoder cache-hit skip and OOM split, all-or-nothing publish)
- [x] 08-08, 08-09, 08-10 Worker, API (`encoder_ids`, composite GET, licence fields, `ModelInfo.encoder_ids`) and AnalysisPanel (required encoder set from the selected model, per-encoder rows, non-commercial badge)
- [x] 08-11..08-15 Torch-free N/N cohort-features verifier and registry writer, benchmark writer and shape fixture, `prepare_features.py` multi-encoder mode with `--verify-only`, `benchmark_feature_extraction.py --multi` and `--auto-select 40x` (JPEG and J2K slides, 30-min thermal loop)
- [x] 08-16 REAL-VERIFIED benchmarks `experiments/benchmarks/phase8_multi_encoder_{cmu1,tcga40x}.json` (role labels only; id sidecars git-ignored); D-43 rule chose 4 workers, dual path projected 3.23 h
- [x] 08-17 `docs/phase8-report.md`, ADR-39, DEV_GUIDE and `experiments/README.md` runbooks
- [x] 08-18 Exit checks and traceability: ENC-01..ENC-05 recorded at their evidenced levels in `.planning/REQUIREMENTS.md`, README licence note, Phase 9/7 hand-off wording
- [x] Suites green at plan 08-18 (Phase 8 start in brackets): wsi_ai 1586 passed, 1 skipped [1427 + 1] · backend 196 passed, 0 skipped [177] ·
      experiments 475 passed, 0 skipped [426] · vitest 28 [24] · `tsc --noEmit` clean · `vite build` ok · Playwright 1 [1] (see `AGENTS.md`).
      The only skip is `src/ai/tests/test_filelock.py:133` ("Linux reads /proc"). Counts exceed the planned additions
      (about +64 / +9 / +9 / +4) because of parametrised tests and extra tests added during execution.
- [x] Regression exit checks: resnet fingerprint `527fffca099d25b1` and CMU-1 `feat_4f087f39734f8c14` unchanged
      (`test_contract_regression_pins.py`, 7 passed, none skipped); `FEATURE_ALGORITHM_VERSION == "1.0.0"`;
      `INFERENCE_PIPELINE_VERSION == "1.0.0"` (not bumped, Phase 9 owns the bump); `src/ai/wsi_ai/inference/pipeline.py` untouched by Phase 8

Remaining limitations and hand-offs:

- [ ] V0 versus V1..V4 carries a resolution confound: ResNet-50 stays at 256 px native while the dual-path encoders see a GPU 256→224 resize, so a V0-vs-V1..V4 difference mixes encoder and input resolution (documented in the report and ADR-39); the confound is not present within V1..V4
- [ ] The ConvNeXtV2-T weights are CC-BY-NC-4.0 (non-commercial use only); the restriction propagates to every dual-path checkpoint trained on its features (README "Model weights and licences")
- [x] Phase 9 (09-02) must remove or invert the API multi-encoder predict guards (422) and Phase 5's pipeline guard (`test_inference.py::test_multi_encoder_contract_refused_before_extraction`) and bump `INFERENCE_PIPELINE_VERSION` once
      Done in Phase 9 (09-07, 09-08, 09-09 removed the guards; 09-02 bumped the version to 1.1.0 once, `acd4954`)
- [ ] 08-03 observed a system-wide swap increase of +8.4 MiB during the cohort run (swap area already near full); the cause is unattributed and the other D-43 memory limits held with margin
- [ ] `qc_final_v1.json` (Phase 6) has no `.sha256` sidecar; the extraction CLI does not read it
- [ ] Two intermittent src/ai tests are logged in `.planning/phases/08-dual-path-encoders-cohort-features/deferred-items.md` (a GDC test double and the real-GPU fp16-vs-fp32 test under GPU contention); neither failed in the 08-18 runs
- [x] Found at 08-18: `test_benchmark_refuses_missing_upstream_artifacts` (and two sibling tests) called `monkeypatch.undo()`, which dropped the experiments isolation env, so a full suite run overwrote the git-ignored real id sidecars in `experiments/runs/phase8_benchmarks/`; fixed with a scoped patcher and the sidecars were restored byte-identically (sha256 equals the refs in the committed benchmark JSON)
- [x] Found at 08-18: `src/backend/tests/test_phase3_real_svs.py::test_real_embeddings_flow_through_mil_predictor` picked the newest cache of the extraction, which is a 768-d ConvNeXtV2/Swin cache once the 08-02 app run exists; it now selects the ResNet-50 cache

## Phase 9 — AGDPF-WSI fusion model & Table-5 ablation (milestone v1.0)

Plan: `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/`. Decisions: ADR-40 (pipeline 1.1.0), ADR-41
(`dual_path_abmil`), ADR-42 (Table-5 protocol); runbook `experiments/README.md`. Legend as in "v1.0 status"
(**I** implemented · **S** synthetic tests · **R** verified on the real data · **L** trained/evaluated on real labeled data).
Levels are the ones reached, nothing is rounded up. **Every performance number below is a CV model-selection estimate**
(site-preserved 5×3 CV on the 120-slide development set, run `20261018-1435_ablation_6369376e`); the held-out test was accessed
0 times (`test_lock status` access_count 0 throughout) and is pending Phase 16. The encoders are ImageNet-pretrained, not
pathology foundation models.

What shipped, per plan:

- [x] 09-01, 09-04, 09-05 `dual_path_abmil` V1–V5 in one factory-registered class on a backward-compatible ABMIL instance-encoder hook
      (V0 keys unchanged), exact chunked inference and exact per-patch class contributions, D-09 parameter counts pinned (V0 328,835 …
      V4/V5 627,875), torch-free contract validation with cross-branch rejection, and a seeded CPU training test that learns a signal placed
      only in branch 2 and shows LayerNorm erases a constant shift — FUS-01 (I,S)
- [x] 09-02, 09-06, 09-07 `INFERENCE_PIPELINE_VERSION` 1.0.0 → 1.1.0 in exactly one commit (`acd4954`) with the three-case Phase 14 fixture,
      `attention.h5` 1.1 (`class_contribution`, stored logits, `channel_gate_mean`) read by one torch-free reader, and multi-part
      `run_slide_inference` (missing parts only, composite id) — FUS-02 (I,S)
- [x] 09-08, 09-09 Worker, API (one job per dual-path predict, `fusion`, one `deployed` model, card qualifiers) and AnalysisPanel (opens on the
      deployed model, every encoder id and the pipeline version, no multi-encoder block) — FUS-02, FUS-04 (I,S)
- [x] 09-10 `wsi_ai.evaluation.wording`: "better/worse" only under confirmatory + Holm-significant + CI excludes 0, otherwise
      "No detectable difference at this sample size"; banned-phrase guard — FUS-03, FUS-04
- [x] 09-11..09-17 Experiments plumbing: `variant_context` over the one Phase 5 runner, nested `variants/<V>` run directories and
      `--skip-probes`, patient-grouped sensitivity split freeze and split-role pre-registration, `cv_common` unit-loop helpers, model-card/1.1
      with CR-01 closed, `register_model.py --ablation-run --deployed` with WR-01/WR-05 closed
- [x] 09-18..09-22 `run_ablation.py` (`ablation_table5.yaml`, D-02 preflight, `--stage cv|analyze|sensitivity|refit|freeze`, `--estimate`,
      `--resume`), `stats_compare.py` (H1–H3 corrected repeated-CV t + Holm, labelled paper-style column, REPORT.md from JSON), the
      refit core shared with the Phase 7 CLI and the `refit-set/1.0` frozen set
- [x] 09-23, 09-24 REAL: user-approved start, patient split frozen and sha-pinned, preflight PASS, then 90 units (V0–V5 × 15, 0 failed, cpu,
      about 9 h 23 m) and the analyze stage — FUS-03 (L): V0 0.737 [0.618, 0.856], V1 0.807, V2 0.802, V3 0.812, V4 0.824 [0.759, 0.889],
      V5 0.816 mean CV ROC-AUC. H1 (V4 vs V3), H2 (V3 vs V1) and H3 (V4 vs V0) all report "no detectable difference at this sample size"
      (Holm p 1.000 / 1.000 / 0.273); the corrected-CI half-width is about 0.06 AUROC, so this run cannot separate the fusion variants
- [x] 09-25 REAL: patient-grouped sensitivity for V0 and V4 (30 units) — FUS-05 (L), descriptive only (no paired test, partitions differ):
      V0 gap (patient minus site-preserved) −0.029 `patient_grouped_lower`, V4 gap +0.011 `no_material_gap`; and the V1–V5 protocol-v3
      refits (E = 10/13/9/10/6), all five passed the chance-level guard
- [x] 09-03 REAL: V1–V5 registered one-way as model-card/1.1 (V4 `tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1` deployed by
      pre-registration, the others `ablation_member`), and `refit/frozen_set.json` (V0–V5 by `(model_id, weights_sha256)`, bound to the held-out
      `test_set_sha256`) written — FUS-04 (L,R)
- [x] 09-26 REAL: `test_real_v4_prediction_on_dev_slide` and the real V0 test pass unskipped; one app prediction on a development slide,
      `verify_inference.py` ok (class contributions equal the logits, residual 1.46e-07, rows == patch_count, calibrated confidence);
      the user replied "confirmed" on the panel labels — FUS-02 (R), FUS-04 (R). The prediction is in-sample (the slide was in the refit
      training set), so it demonstrates the pipeline, not generalisation
- [x] 09-27 ADR-40/41/42, ARCHITECTURE sections and the experiments runbook
- [x] 09-28 Exit checks and traceability (this section; FUS-01..05 recorded at their evidenced levels in `.planning/REQUIREMENTS.md`)
- [x] Suites green at plan 09-28 (post-Phase-8 baseline in brackets): wsi_ai 1728 passed, 1 skipped [1586 + 1] · backend 208 passed, 0 skipped
      [196] · experiments 599 passed [475] · vitest 35 [28] · `tsc --noEmit` clean · `vite build` ok · Playwright 1 [1] (see `AGENTS.md`).
      Increments +142 / +12 / +124 / +7 meet the CONTEXT minimums (≥ 48 / ≥ 7 / ≥ 23 / ≥ 3). The only skip is `src/ai/tests/test_filelock.py:133`
- [x] Exit-checklist commands: exactly one `INFERENCE_PIPELINE_VERSION = ` line (`1.1.0`) and one `git log -S` commit; `test_lock status`
      access_count 0; `refit/frozen_set.json` sidecar verifies and its `test_set_sha256` equals the split's `test.slide_ids_sha256`;
      `freeze_cv_split.py --grouping patient --purpose sensitivity --verify` exits 0 with the same test hash as the primary split

Not implemented, by design:

- [ ] V6/V7 are **not implemented (optional)** (V6 late fusion, V7 Swin 2×2): V6 stays in the validator enum and the model refuses to build it
      with a stable error; `ablation_table5.yaml` lists `V6: {enabled: false}`
- [ ] The optional OOF channel-gate summary for V4 (`variants/V4/cv/gate_summary.json`, "channel-gate summary, not importance") was not
      produced; `channel_gate_mean` exists per inference only

Remaining limitations and hand-offs:

- [x] Held-out test evaluation of V0–V5 done in Phase 16 (by the frozen set, one access); the cards and the app show it, and no CV estimate may be worded as a held-out result
      and no held-out number as "better/outperforms/significant": n = 30, the intervals overlap, the numbers cannot rank models (see the Phase 16 section)
- [ ] V0 versus V1..V5 carries a resolution confound (V0 reads 256 px native patches, V1–V5 the 256→224 resize), so H3 mixes encoder and input
      size; it is absent within V1..V5 (stated in the report wording)
- [ ] CC-BY-NC-4.0 (ConvNeXtV2-T) propagates to V1, V3, V4 and V5, including the deployed V4: non-commercial use only
- [ ] The protocol-v3 best-epoch rule is noisy: E is the lower median of 15 per-unit best epochs that spread widely (for example V3 3..43, V5 2..29),
      the refits are fixed-epoch final weights, and their inner-validation numbers rest on 18 slides, so they are guard checks, not estimates
- [ ] The refit temperature is the pooled-CV temperature of the variant's fold models (V4 1.758), transferred to a refit trained for a fixed
      number of epochs; it was not re-fitted on the refit itself
- [ ] V0 reproducibility flag: the re-run V0 differs from the Phase 7 reference run by max |ΔAUROC| 0.0208 against the 0.02 threshold (one unit,
      three pair orderings); recorded as a flag, not a gate, and the cause was not investigated
- [ ] The sensitivity analysis is descriptive: the two schemes use different partitions, the pooled per-repeat gaps change sign, and no
      site-effect claim is established
- [ ] `run_cv.py --check-protocol` (`cv_common.check_protocol`) is not role-aware for `cv.role: sensitivity` configs and would FAIL its
      `cv_config` and `amendment` lines; `run_ablation.py --preflight` and `--stage sensitivity` are role-aware (09-15/09-21 `deferred-items.md`)
- [ ] `experiments/configs/ablation_table5.yaml` still carries a stale comment that the patient split sha "stays null until plan 09-23"; it is now
      pinned. The file is not edited, because its sha names the run id `…_ablation_6369376e` and an edit would break `--resume` and provenance
- [ ] Registered model cards carry `training_data.n_slides: null` and `provenance.git_dirty: true` (the unrelated tracked `.planning/milestone.lock`);
      both are pre-existing on the V0 card (07-REVIEW WR-03). Refit manifests carry the generic `kind: refit_v0`; read variant identity from
      `training.ablation`
- [ ] `run_ablation.py` wraps `wsi_ai.runtime.gpu_session._torch_cuda_available` in a private `_cuda_available` helper (09-19); a public accessor
      would remove the private import
- [ ] `src/backend/tests/test_phase2_real_svs.py` rewrites the CMU-1 `patch_manifest.json` `created_at` (and refreshes `patches.h5`, same size) in the real
      `data/processed` on each run; benign, pre-existing
- [ ] AnalysisPanel result block lists only the first feature cache id in its Features entry (both ids are in `result.json` and the Features section);
      accepted by the user at 09-26
- [ ] Pre-existing lint and type findings logged in `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/deferred-items.md` (ruff in
      `test_abmil_and_checkpoint.py`, `run_ablation.py` and `test_ablation.py`; mypy in `model_card.py` and `patch_manifest.py`)
- [ ] Phase 14 consumes `src/ai/tests/fixtures/inference_pipeline_versions.json` (R-47); Phase 16 binds the frozen set by `(model_id, weights_sha256)`
      and the held-out lock key `809bb4c70f2f…`; `wsi_ai.evaluation.wording` is reused by Phase 16

## Phase 10 — Explainability & screening output UI (milestone v1.0)

Plan: `.planning/phases/10-explainability-screening-output-ui/`. Decisions: ADR-43 (1 px/cell heatmap), ADR-44 (safety texts v0 and
typed i18n), ADR-45 (attention sanity checks and wording); routes, modules and rules in `docs/ARCHITECTURE.md` ("Phase 10") and
`docs/DEV_GUIDE.md` ("Phase 10"). Legend as in "v1.0 status" (**I** implemented · **S** synthetic tests · **R** verified on the real data).
Levels are the ones reached, nothing is rounded up. Everything below is output presentation: the attention is an association,
not a localisation, no number here is a performance claim, and the Vietnamese texts are **UNVERIFIED** drafts.

What shipped, per plan family (the consumer-visible identities 10-01, 10-02 and 10-03 are the closures of the backend, frontend and phase families):

- [x] 10-04, 10-05, 10-09, 10-10, 10-14, 10-17, 10-20, 10-21, 10-23, 10-01 Backend: `wsi_ai.visualization` (grid, viridis and PuOr, rank and linear
      scales, 1 px/cell PNG, concentration, top and bottom k, legend, overview), safety texts v0 (12 keys) and its route, the single
      `attention.h5` reader and seeded synthetic inference writer, `require_fresh_inference` with five error classes and the
      `WSI_EXPLAIN_CACHE_BYTES` caches, the attention summary, heatmap, cells, overview and patch-image routes (`hm1-` ETags), the
      screening payload (`sc1-`), the model-card view (`mc1-`) and About data, the seven-slide `seed_e2e_fixture.py`, the torch-free import
      guard over every route and the cross-route privacy scan — XAI-01, XAI-02, XAI-04, XAI-05 (I,S)
- [x] 10-07, 10-08, 10-12, 10-13, 10-15, 10-16, 10-18, 10-19, 10-22, 10-24, 10-25, 10-02 Frontend: typed i18n with `formatPercent` pinned to the shared
      confidence fixture, language toggle and UNVERIFIED review notice, heatmap geometry and the WSIViewer heatmap layer (sub-rectangle
      `drawImage`, HUD caption, outlines, focus, hover), `deriveScreeningState` for every row of the state matrix, WAI-ARIA right-column tabs,
      ScreeningOutput, ModelCard, AboutData, HeatmapControls, TopPatchGallery, OverviewThumbs and the composed ScreeningTab wired into the
      viewer — XAI-03, XAI-04, XAI-05 (I,S); the seeded Screening tab and the heatmap following pan and zoom were approved by the user on 2026-10-19
- [x] 10-06, 10-11 Attention sanity checks: the split-agnostic library (Spearman, cascade randomisation, deletion against random with a
      patient-cluster bootstrap, fold stability) and the development-split-only `experiments/attention_checks.py` (`--split test` exits 4,
      no unlock path) — XAI-06 (I,S); no real-model check has been run and no result is recorded
- [x] 10-26 Real alignment and plumbing check of every backend route on the registered V0's in-sample development-slide inference
      (`test_phase10_real_heatmap.py`, 1 passed, 0 skipped; not model performance) and the tile-latency benchmark script
      `experiments/benchmarks/heatmap_overhead.py` — XAI-01..XAI-04 (R for alignment and plumbing)
- [x] 10-27, 10-29 i18n migration of the header, status bar, slide browser, metadata panel, AnalysisPanel, ProcessingPanel and the viewer HUD with
      byte-identical EN and VI drafts — XAI-05 (I,S)
- [x] 10-28, 10-31 Two-backend Playwright harness (clean :8000/:4173, seeded :8001/:4174), the clean-backend Screening spec and the 17-test
      seeded Chromium Screening and heatmap spec (heatmap pixels at the peak cell, captions, EN and VI, every state row) — XAI-03..XAI-05 (S)
- [x] 10-32 ADR-43, ADR-44 and ADR-45, the ARCHITECTURE and DEV_GUIDE Phase 10 sections, and this list
- [x] ADR-43, ADR-44, ADR-45 recorded in `docs/DECISIONS.md` (ADR-25 stays reserved for Phase 14)
- [x] 10-33 Gap closure, tile isolation: overview and patch reads on the explainability reader handle (`SlideManager.lease_reader`, no tile lock),
      `max_size` buckets 256, 512, 1024 and 2048, summary validated before a 304 (ADR-43 amendment) — XAI-01..XAI-03. 10-34 slide switch: the Screening
      state follows the slide of the payload — XAI-04. 10-35 ghost labels: no outline stroke and no rank chip for an off-canvas box — XAI-03.
      10-36 attention-check CLI guard: `--label-csv` required unless every model is synthetic, mixed provenance exits 2 — XAI-06
- [x] Suites green at plan 10-39 (measured 2026-10-20 in the main checkout; Phase 9 exit in brackets): wsi_ai 1799 passed, 1 skipped [1728 + 1] · backend
      336 passed, 0 skipped, real heatmap test passed [208] · experiments 667 passed [599] · vitest 342 in 21 files [35] · `tsc --noEmit` clean ·
      `vite build` ok · Playwright 20 passed, 2 clean + 18 seeded [1] (see `AGENTS.md`). The only skip is `src/ai/tests/test_filelock.py:133`; the
      `src/ai` suite was run alone and the load-sensitive timing tests passed in that run

Open items and hand-offs:

- [ ] **Success criterion 2: frame half MET, tile half NOT MET (10-37).** Frame half (30,000-cell dense fixture, p95 under 16 ms): MET at DPR 1 and
      DPR 2 (heatmap-on p95 0.4 and 0.5 ms, `heatmap_frame_time.json`). Tile half (tile p95 at most 1.10 times the same-run idle p95, Phase 3 baseline
      11.4 ms), re-measured with the unchanged instrument after the 10-33 reader-handle fix: cmu1 ratio 1.216 (idle p95 11.19 ms, comparable to the
      baseline) and dense ratio 1.497, both above 1.10, down from 16.43 and 1.63 in 10-30 (`heatmap_overhead.json`). XAI-03 stays Pending. Open: a
      `/gsd-debug` session on the residual tile-latency tail (GIL, lock or cache not yet separated) comes before another fix is planned (gap 1 of the
      Phase 10 verification record). Do not write "unchanged vs 11.4 ms" for the tile half
- [x] **Real-slide UAT (10-03, WR-BE-05):** 25 identifier-free screenshots of the registered V0's in-sample development-slide heatmap (alignment and
      plumbing, not model performance), approved by the user in 10-03; images 07 and 10-14 re-captured after the CR-FE-02 ghost-label fix and approved in 10-38.
      Still open from that session: the optional native resize grip was not reported on, and the VI diacritics review belongs to Phase 15
- [ ] **V4 contribution-layer addendum:** repeat the real check on the deployed V4 with a `contribution:*` layer and record it as an addendum to the Phase 10
      verification. Its prerequisites 09-02 (pipeline 1.1.0, `class_contribution`) and 09-03 (V4 registered) are done, so it is actionable; it is not done.
      V0 (pipeline 1.0.0) answers a contribution layer with an honest 409 `no_class_contribution`
- [ ] **Vietnamese review (Phase 15, UI-05):** every VI text, in the catalogue and in the 12 safety texts, is an UNVERIFIED draft until a medical translator signs it off
- [ ] **User action, `.env.example`:** add `WSI_EXPLAIN_CACHE_BYTES=67108864` (the setting works at this default without it) and, optionally,
      `WSI_API_PROXY_TARGET=http://localhost:8000` (agents cannot edit that file)
- [x] Held-out attention checks for V0 and V4 ran in Phase 16 through the library under the single access (16-28; the dev-split CLI `experiments/attention_checks.py` was never run on the test); attention is not explanation (R-49)
- [ ] The heatmap is an association, not a localisation, and a screening confidence is a model score, not severity or stage; no confidence band exists
      until a model card defines thresholds (ADR-45)
- [ ] Phases 14 and 15 mount their additions through the ScreeningTab `assistantSlot`, extend `routes/assistant.py` (keeping `lang`, `texts`, `unverified_keys`), extend
      the one `seed_e2e_fixture.py` and the torch-free import guard, and must keep the caption rule on every heatmap surface

## Phase 11 — Knowledge base, corpus & KG (milestone v1.0)

Plan: `.planning/phases/11-knowledge-base-corpus-kg/`. Report (Vietnamese): `docs/phase11-report.md`;
committed corpus report: `docs/corpus/corpus_report_2026.10.0.md`; decisions: ADR-49, ADR-50, ADR-51, ADR-52,
ADR-53 (numbered after the maximum of this branch's ADR-45 and the teammate branch's ADR-48; ADR-25 stays
reserved for Phase 14). Legend as in "v1.0 status" (**I** implemented · **S** synthetic tests · **R** verified on
the real data). Levels are the ones reached, nothing is rounded up. **No Vietnamese clinical wording is
clinician-validated (Q-F); every VI string stays UNVERIFIED. No Fake/fixture/synthetic output is ever
described as performance.**

What shipped, per plan:

- [x] 11-01 Phase 11 decision record: 12 closed-list rows (Q-C keep-StatPearls, Q-D pending EN-only, U-3 AI-draft /
      student-review, U-4 index explainers, exit-4 family, user-space Ollama, manual acquisition; planner: Q1
      full_text_sha256 identity, Q2 EVS NCIt version, Q4 `unexpected_content`, KGS no-padding)
- [x] 11-02 Shared EN/VI `wsi_ai/text/normalize.py` + alias keys (`TTF-1 = TTF1`, `CK5/6 → ck56`), canonical JSON,
      chunk/doc ids — KG-01, KB-04, KB-05 tooling at I,S
- [x] 11-03 Errors/exit codes (knowledge CLIs exit 4 for `gpu_busy`; scripts match `error_code`), settings, paths
      extension, AGENTS.md exit-table amendment — KB-01, KB-02, KB-05 at I,S
- [x] 11-04 `sources/1.0` registry models, V1–V15 rules, lock file, review records, fixture policy — KB-01 at I,S
- [x] 11-05 Tree guards G1–G4, glossary model, `sources validate|list`, import guard — KB-01, KB-02 at I,S
- [x] 11-06 Layer-2 dosage drop (EN/VI drug/dose patterns, 45-name lexicon) and instruction-like quarantine — KB-03 at I,S
- [x] 11-07 Embedders: digest-pinned bge-m3 (ADR-30) + fake embedder — KB-05 at I,S
- [x] 11-08 PyPI legitimacy check, then the approved `rag-build` extra (`beautifulsoup4`, `lxml>=6.1.3`, `pypdf`) —
      KB-02, KB-03 at I,S
- [x] 11-09 Curated `knowledge/` content: 20 + 2 first-party + 14 excluded entries, 22 review records, 31-term
      dictionary entry, `gloss_v1` seeds — KB-01 at I,S
- [x] 11-10 Fetchers (http, efetch, NCI glossary API), XXE-safe JATS, `unexpected_content` bot-page refusal — KB-02 at I,S
- [x] 11-11 Pin + read-only offline verify; `sources fetch|pin|verify` — KB-02 at I,S
- [x] 11-12 `NormalizedDoc` model, section rules, markdown + glossary-JSON normalisers — KB-03 at I,S
- [x] 11-13 HTML + JATS normalisers; synthetic corpus start — KB-03 at I,S
- [x] 11-14 PDF + DOCX normalisers with generated fixtures — KB-03 at I,S
- [x] 11-15 Synthetic corpus registry + prepare/auto-pin helper — KB-03, KB-05 at I,S
- [x] 11-16 Screened normalise run, `exclusions.json`, `normalize` CLI — KB-03 at I,S
- [x] 11-17 `sources check` and `sources diff` (7 upstream `changed` verified template-only churn, 0.0 section
      change, no re-pin) — KB-02 at I,S
- [x] 11-18 `chunk-payload/1.0` schema + sectioned chunker — KB-04 at I,S
- [x] 11-19 Quote resolver + KG schema/validation, three alias-collision fixtures — KG-01, KG-02 tooling at I,S
- [x] 11-20 KG compile → `kg.json`, synthetic KG, `kg validate|find-quote` — KG-01 at I,S
- [x] 11-21 Two-level index identity (incl. per-source `full_text_sha256`), index readers — KB-05 at I,S
- [x] 11-22 Post-build audits + corpus report with honesty labels — KB-05, KB-06 tooling at I,S
- [x] 11-23 Index builder, private staged validator, no-overwrite publish under lock, public verify — KB-05 at I,S
- [x] 11-24 `open_verified_index` checks 1–12 + shared `INDEX_CORRUPTION_CASES` matrix — KB-05 at I,S
- [x] 11-25 GPU lease, vector reuse, crash/kill safety, offline read-only rebuild — KB-05 at I,S
- [x] 11-26 Activate/prune, `index` CLI with `search` stub, version pins, live Ollama tests — KB-05/KB-06 tooling at I,S
- [x] 11-27 REAL: fetch + pin the 14 automatable sources (NCI ×6, PMC ×6, NHS ×2; no refused page) — KB-02 at I,S,R
- [x] 11-28 REAL (human): 5 browser downloads pinned (CDC ×3, StatPearls ×2) + 2 first-party repo pins; supervisor
      record `knowledge/reviews/approvals/supervisor_2026-10-20.md` signed 2026-10-20 under Dr. Bui Cao Doanh's
      2026-10-19 email delegation to the student — Q-C approve, Q-D defer (BYT stays out), SA-1..SA-7 approve.
      The delegation means the second approval is **not independent** of the student's own 11-29 review (said in-file).
      `sources verify` 21/21 + `validate` exit 0 — KB-02 at I,S,R
- [x] 11-29 REAL (human): dry-run loop 0 unknown / 0 unmatched on all 21 pinned sources; student reply verbatim
      "aprrove all as HungPham-VNU"; 21 sources `active` with approvals (+ second approvals for the 7
      manual/OGL/ND sources); `NORMALIZER_VERSION` norm-1.1.0; normalised corpus under `data/` — KB-01, KB-03 at I,S,R
- [x] 11-30 REAL (human): curated KG v1 — 52 nodes, 81 active + 1 retired edges (one approved `next_step` edge
      retired by the executor to keep the DAG), every active quote resolving exactly once (rate 1.0), reviewer
      HungPham-VNU; VI names student-reviewed, **not clinician-validated**; `kg validate --resolve --v1-size` exit 0
      (81 in 80–140, no shortfall, rule KGS) — KG-02 at R
- [x] 11-31 REAL (human-approved Ollama): user-space Ollama 0.40.6, `bge-m3:567m` digest == ADR-30 pin; real index
      `idx_8cf237528cb333ff` (270 chunks, 21 sources, EN 265 / VI 5, chunker 1.1.0 rule-8 fix) built, verified
      (`--audits --reembed` exit 0: dosage 0, coverage 0, kg 1.0, re-embed 1.0) and activated; REAL-VERIFIED corpus
      report committed; SC-3 proven on real data — KB-05 and KG-02 at I,S,R; KB-06 work done at R
- [x] 11-32 Docs close-out: ARCHITECTURE/DEV_GUIDE/AGENTS.md entries, ADR-49..53, this section, `docs/phase11-report.md`
- [x] KB-01 `knowledge/sources.yaml` holds 21 active + 14 excluded + 1 pending entries with one review record per
      active source; validator + guards run in CI — I,S (11-28, 11-29, 11-32)
- [x] KB-02 fetch/pin/check/diff/verify CLIs; lock pins every obtainable source; `verify` 21/21 exit 0 — I,S,R
- [x] KB-03 normalisers + section rules + three-layer dosage drop + quarantine; `normalize --all-active` 0 unknown;
      every `exclusions.json` counted — I,S,R
- [x] KB-04 sectioned chunker 1.1.0 + `chunk-payload/1.0`; stable ids, max never exceeded — I,S
- [x] KB-05 two-level identity, digest-pinned Ollama embedder, locked build, atomic publish, activate/prune,
      audits green on the real index — I,S,R
- [x] KB-06 real index `idx_8cf237528cb333ff` built and activated; `docs/corpus/corpus_report_2026.10.0.md`
      committed (sources, chunks, EN/VI 0.9815/0.0185, excluded blocks per reason; metadata and counts only) — R
- [x] KG-01 `kg-schema/1.0` enforced (enums, domain/range, DAG, alias collisions fail, quotes resolve exactly once) — I,S
- [x] KG-02 curated KG v1: 52 nodes, 81 active edges in 80–140, NCIt codes (EVS `26.09d`), EN/VI names+aliases,
      `quote_in_repo` evidence only, resolution 1.0 — R
- [x] Suites green at 11-32: wsi_ai 4539 passed, 29 skipped, 1 pre-existing failure (timm/safetensors not installed) ·
      backend 209 passed, 20 skipped · experiments 562 passed, 39 skipped, 3 pre-existing failures
      (spike-constraints version drift) · vitest 71 (see `AGENTS.md`)

Remaining limitations and hand-offs:

- [ ] BYT 4825/QĐ-BYT stays `pending_acquisition` (Q-D deferred 2026-10-20); v1 is EN-only (VI chunks = first-party
      explainer only). If the supervisor accepts the Art. 15(2) basis: pin, flip to `active`, rebuild the index
- [ ] VI clinical wording needs a Vietnamese-speaking clinician (Q-F); glossary review status stays UNVERIFIED and the
      KG `vi_review` records the student review act only
- [x] Phase 12 hydrates Qdrant from `idx_8cf237528cb333ff` via `open_verified_index` (12-11 live run);
      its Qdrant ADR-55 amends ADR-53. Phase 13 grounds on this corpus; `project_statement` evidence handling is Phase 13's
- [ ] The delegated second approval (11-28) is not an independent review — recorded in-file and in `docs/phase11-report.md`
- [ ] v1.1 candidates (MedlinePlus Genetics, PMC4417108, PMC11899415, PMC13171280, WHO 2021) and v2 ideas (ESMO VI guide,
      per-chunk embedding cache, `OnnxEmbedder`) wait in 11-CONTEXT.md "Deferred Ideas"

## Phase 12 — GraphRAG retrieval (milestone v1.0)

Plan: `.planning/phases/12-graphrag-retrieval/`. Decisions: ADR-54 (deterministic retrieval
`graphrag-rrf-1.0.0` + `qf-1.0.0`: KG expansion, weighted RRF k=60, facet-first budget, backed facts,
EvidencePack-only contract, no reranker, no LLM translation), ADR-55 (Qdrant `:memory:` hydration,
amending ADR-53), ADR-56 (gold v1: span nuggets, sample/sample/choice seed 1337, pre-tuning freeze,
ai_assisted label; ADR-25 stays reserved for Phase 14). Legend as in "v1.0 status" (**I** implemented ·
**S** synthetic tests · **R** verified on the real data). Levels are the ones reached, nothing is
rounded up. **RET-03 makes no retrieval-quality claim; that belongs to Phase 17. Every gold mention
uses the manifest `authorship_label` (`knowledge/eval/gold_v1/manifest.json`), never a hand-typed
label. No Fake/fixture/synthetic output is ever described as performance.**

What shipped, per plan:

- [x] 12-01 Query formulation `qf-1.0.0` + alias linking/normalisation + `templates.yaml` + forbidden-term
      tests — RET-01, RET-02 at I,S
- [x] 12-02 VectorStore / QdrantMemoryStore + KG expansion + RRF + provenance + dedup/budget + EvidencePack
      + `search|open` CLI — RET-02 (`insufficient_evidence`), RET-03, RET-04 at I,S
- [x] 12-03 Gold-set v1 authoring tooling + protocol + `qrels/1.0` schema + synthetic suite completion —
      RET-05 tooling at I,S (no gold content authored)
- [x] 12-04 Store parity + embedder-matrix + version/endpoint hardening (D-22/D-23 acceptance) — RET-03, RET-04 at I,S
- [x] 12-05 `open_rag_index` seam over Phase 11's public opener + synthetic wrapper — RET-03, RET-04 at I,S
- [x] 12-06 Provenance order + budget precedence + expansion semantics (D-24/D-26 acceptance) — RET-03 at I,S
- [x] 12-07 Retriever + `evidence_io` reader/writer + CLI delegation + import guards — RET-03, RET-04 at I,S
- [x] 12-08 Golden packs + schema snapshot + both-way Phase 13 conformance + coverage meta-tests + version
      pins (`graphrag-rrf-1.0.0` / `a2f5843d…`, `qf-1.0.0` / `a00fd288…`) — RET-03, RET-04 at I,S
- [x] 12-09 Gold tooling (`find-quote`, `resolve`, `validate`, `split`, `freeze`, `stats`) + generated D-42
      labels + content tests — RET-05 tooling at I,S (content authored in 12-10)
- [x] 12-10 REAL (human): Q-J `ai_assisted` (user words "use ai_assisted gold set", 2026-10-19); 20 groups /
      96 questions (48/48 EN/VI) / 8 report items / 32 nuggets drafted from the pinned corpus only, reviewed
      with no changes ("reviewed, no changes", 2026-10-21), transcribed sha-verified, PROTOCOL.md with the
      generated label first line, frozen with sign-off "Sign off, HungPham-VNU, 21-10, yes"
      (`frozen_at` 2026-10-21T17:52:33Z, corpus 2026.10.0, index `idx_8cf237528cb333ff`, signature
      `qf-1.0.0|graphrag-rrf-1.0.0|tpl:a00fd288e6b1|cfg:a2f5843d76ea`) — RET-05 at I,S,R
- [x] 12-11 REAL (human-approved Ollama): 3 fresh-process repeats × (36 dev follow-ups EN/VI + dev report
      group) + mechanics-only configs + SC-1 pair through the exact D-35 commands — 114/114 packs `ok`,
      684/684 offline provenance, backed facts true, plan+content hashes equal; τ rule silent (τ stays 0.40,
      no bump, no τ ADR); record `experiments/benchmarks/retrieval_real_smoke.json` — RET-03 at I,S,R
      (mechanics; no quality claim)
- [x] 12-12 Docs close-out: ARCHITECTURE/DEV_GUIDE entries, ADR-54..56, this section, suite counts
- [x] RET-01 deterministic query formulation (`qf-1.0.0`, templates, pure `formulate()`, plan hashes) — I,S
- [x] RET-02 normalisation + alias linking (Phase 11 primitives only) + `insufficient_evidence` status — I,S
- [x] RET-03 retrieval mechanics (`open_rag_index`, `:memory:` hydration, expansion, RRF, provenance,
      EvidencePack) — I,S,R-mechanics (114/114 `ok`, 100% provenance, determinism; no quality claim)
- [x] RET-04 CLIs (`search|open|formulate|link|check-templates`, freeze gate, lease, `--out` under runs) +
      gold CLI + opt-in live tests — I,S
- [x] RET-05 gold v1 authored, validated and frozen with the truthful ai_assisted label ("not
      clinician-validated" always) — I,S,R
- [x] Suites green at 12-12: wsi_ai 4556 passed, 29 skipped, 1 pre-existing failure (timm/safetensors not installed) ·
      backend 327 passed, 21 skipped · experiments 629 passed, 39 skipped, 3 pre-existing
      failures (spike-constraints version drift; the 12-11 `retrieval-real-smoke/1.0` schema is registered in
      `test_benchmark_json_hygiene.py`)

Remaining limitations and hand-offs:

- [ ] Retrieval quality (Recall/nDCG, τ/weights/`k_vec` tuning, embedder A/B, BM25 baseline B0, one-time test
      run, latency P8) belongs to Phase 17; test Q&A qids were never run and no parameter was tuned from any
      Phase 12 outcome
- [ ] Report-group retrieval configurations are unblinded by construction (routine label × band runs); Phase 17
      must print the manifest label and treat report groups unblinded (D-46)
- [ ] Phase 13 folds `retrieval_signature` into `ins_`/`ans_` and allowlists `evidence_io`; Phase 14 uses
      `open_rag_index` + the `evidence_io` round trip (D-46)
- [ ] A reranker, `QdrantServerStore` and any LLM translation in the retrieval path are v2 (never in v1)

## Phase 13 — Grounded generation & safety engine, I+S close (milestone v1.0)

Plan: `.planning/phases/13-grounded-generation-safety-engine/`. Decisions: ADR-46 (in-house EN/VI safety engine plus
pre-LLM router; keeps the 0.5.0 Ollama floor against the measured 0.32.4 server — live runs report `unsupported_version`
until the floor is re-measured), ADR-47 (grounded-only input, code-owned blocks, decoding-enforced cite enum,
`answer/1.0`), ADR-48 (append-only audit DB with local-only raw plus replay parity, full-component cache identity).
Legend as in "v1.0 status" (**I** implemented · **S** synthetic tests · **R** verified on the real data).
**Nothing here claims clinical quality; every Vietnamese string stays UNVERIFIED (Q-F); no Fake/fixture/synthetic output
is ever described as performance.**

What shipped through 13-08:

- [x] 13-01..13-05 Providers (digest-pinned Ollama over raw httpx, scripted `FakeProvider`), `grounded_input/1` whitelist
      builder with honesty gates, versioned prompts plus per-request cite-enum schema, sanitiser plus deterministic router
      with torch-free terminal path, `rules_v1` engine with repair loop and safe fallback, FP corpus — GEN-01 (I,S),
      GEN-02 (I,S), GEN-03 (I,S), SAFE-01 (I,S), SAFE-02 (I,S), SAFE-03 (I,S)
- [x] 13-06 Versioned texts v1 (all 12 v0 keys preserved), registry-sourced attribution, `answer/1.0` contract with the
      Phase 15 deltas, renderer with locked R-34 orders plus invariants — SAFE-04 (I,S)
- [x] 13-07 Deterministic `ins_`/`ans_` identities, generation versions plus fingerprints, exact-match cache seam,
      append-only audit DB plus offline replay parity — SAFE-05 (I,S); GEN-04 held by the shared-ID gate for 13-08
- [x] 13-08 `run_generation` (preconditions, sanitise-plus-route, identity plus cache, verify-before-retrieval, grounded
      screen, staged attempts, decide plus repair, render plus invariants, audited finish, canonical-sha cache put) plus
      `generate_report`/`answer_followup`/`answer_router_terminal`, the 14 locked T-INJ scenarios end to end, and
      `version_pins.json` (prompts, ruleset, router, texts, glossary) — GEN-04 (I,S), SAFE-06 (I,S)

Remaining limitations and hand-offs:

- [ ] 13-09 (human-gated): generation CLI (`status`, `route`, `check`, `smoke`, `replay`, `fp-report`), the `-m ollama`
      live suite plus smoke with the GPU lease held, and the quiet-window SPK-01 re-measure — GEN-01 (R). Needs installed
      Ollama (11-31), the digest-verified model pull, and a free GPU; I+S work never needs the server
- [ ] New `WSI_LLM_*`/`WSI_OLLAMA_*` keys for the generation CLI live in `.env.example` — agents cannot edit that file,
      so adding a key is a user action
- [ ] Phase 14 consumes `generate_report`/`answer_followup`/`run_generation`, `GenerationRequest` (incl. the request-only
      `allow_fixture_evidence`, which production never sets), `GenerationOutcome.evidence_packs` in request order with the
      canonical evidence sha, `answer_router_terminal`, the `AnswerCache` protocol, `finish_orphaned`, and the version
      fingerprints; Phase 17 consumes the engine, replay, `route_fn`, the FP corpus, and the fingerprints

## Phase 14 — Assistant service integration, I+S close (milestone v1.0)

Plan: `.planning/phases/14-assistant-service-integration/`. Decision: ADR-25 (assistant workloads are
lane-scheduled worker jobs). Legend as in "v1.0 status" (**I** implemented · **S** synthetic tests · **R**
verified on the real data). Levels are the ones reached, nothing is rounded up. **Assistant work runs
only in worker jobs; the FastAPI process never imports torch, retrieval, or test doubles (import-guard
tested). No Fake/fixture/synthetic output is ever described as performance.**

What shipped:

- [x] 14-01 Job-kind registry (5 kinds, gpu/cpu lanes, priorities 0/0/10/20/10), errors taxonomy, jobs v1
      migration, registry dispatch, central lease with low-priority deferral, cooperative batch-CLI yield,
      hermetic test isolation — SVC-01 (I,S), SVC-02 (I,S), SVC-05 (I,S)
- [x] 14-02 Assistant settings block, versioned `assistant.sqlite3`, checksum-parity `FileAnswerCache`, R-47
      pipeline gate, R-46 worker runners, full insight/Q&A/conversation/evidence route table with merged
      safety texts — SVC-01 (I,S), SVC-04 (I,S), SVC-05 (I,S; `.env.example` edit pending-user)
- [x] 14-03 `LLMStatusService` (GET-only probe, 5 s TTL single-flight, state precedence, fixture-mode ready)
      with `assistant-status/1` plus preflight gating, the extended import guard, the minimal status panel
      through the Screening `assistantSlot` (5 s visible-only polling), ADR-25, and the live test files —
      SVC-02 (I,S), SVC-03 (I,S), SVC-06 (I,S)
- [x] Suites green at 14-03: wsi_ai 4649 passed, 29 skipped, 1 pre-existing failure (timm/safetensors not
      installed) · backend 424 passed, 21 skipped (3 `-m ollama` live tests deselect by default) ·
      experiments 636 passed, 39 skipped, 3 pre-existing failures (spike-constraints version drift) ·
      vitest 371 passed (24 files) · `tsc --noEmit` clean · `vite build` ok. Playwright is not runnable on
      this host (Node 18; needs Node 20+), so the status panel review ran through the vitest component
      tests (ten states plus VI); the screenshot capture stays open with the reason recorded.

Remaining limitations and hand-offs:

- [ ] R parts of SVC-02, SVC-03 and SVC-06 stay open (user reply "defer live", 2026-10-22; all live checks
      run together later): the pinned Qwen pull (about 4.7 GB, user approval), a running Ollama, the
      activated real index, CMU-1 plus one more slide, the resnet weights, and an idle machine. No live
      JSON was written at the 14-03 close; nothing was recorded REAL-VERIFIED for D-42 then
- [x] Live update 2026-10-23 (after the 14-03 close): 14-01 D-42 R share closed REAL-VERIFIED
      (`experiments/benchmarks/assistant_arbitration_live_unload.json`); 14-03 Task 5 run live on "Continue
      and execute it for now" — status cold-then-warm passed, E2E served the honest fallback (cites unmet),
      yield skipped on no task YAML, no live JSON written. SVC-02/03/06 R parts stay open. Details:
      `14-03-SUMMARY.md` addendum and `.planning/STATE.md`
- [ ] Phase 15 consumes the `assistant-status/1` schemas, `types.ts` plus `assistantApi.ts` seams,
      `FileAnswerCache.read_answer`, the `pipeline_test_mode` spec field, and the Phase 15 deltas recorded
      in `14-03-SUMMARY.md` (index `corrupt` not `index_invalid`, no `stale` state, `assistant_disabled`
      with `enabled:false`, message keys in `assistant.status.*`, final VRAM/swap bounds for 15 D-01/D-31)

## Phase 15 — AI Insight, follow-up Q&A & PDF report UI, I+S close (milestone v1.0)

Plan: `.planning/phases/15-ai-insight-follow-up-q-a-pdf-report-ui/`. Decisions: ADR-59 (WeasyPrint 70
torch-free cpu-lane worker, vendored Noto, `data:`-only fetcher, content-addressed `rep_`), ADR-60 (text
nodes plus registry-derived chips, shared backend YAML texts), ADR-61 (hash-bound VI review gate).
Legend as in "v1.0 status" (**I** implemented · **S** synthetic tests · **R** verified on the real data).
**No Fake/fixture/synthetic output is ever described as performance; every VI string stays UNVERIFIED.**

What shipped:

- [x] 15-01 Assistant foundation: Task 0 seam audit, whitelist `parseAnswer` plus contract-keys pin,
      text-nodes-plus-chips renderer, attribution-correct evidence drawer, user-initiated insight UX,
      `report_ui.v1` texts, axe-core vitest gate — UI-01 (I,S), UI-02 (I,S), UI-04 vitest part (I,S)
- [x] 15-02 Follow-up Q&A chat: `useConversation`, `QuestionInput`, `SuggestedQuestions`, `QAChat` with
      badge precedence plus rule expander, disabled matrix with the XR-07 pipeline-stale path,
      experiments-suite assistant-isolation fix — UI-03 (I,S), UI-04 vitest part (I,S)
- [x] 15-03 Report plus gates: `wsi_ai.reporting` (snapshot, references, formatting, parity, paths,
      fonts, fetcher, assets, renderer, WeasyPrint renderer, `report_pdf` runner, PDF checks plus CLI),
      reports-table migration plus DAO plus error codes, R-47-first `ReportService` plus five routes,
      `ReportPanel`, `e2e_mixed` scenario, seeder `--only` plus `processed_dir`, four-backend E2E specs
      plus harness, render benchmark (`report_render.json`, SYNTHETIC-TESTED rows), VI packet toolchain —
      RPT-01 (I,S), RPT-02 (I,S), RPT-03 (I,S), UI-04 vitest part (I,S)
- [x] Suites green at 15-03: wsi_ai 4704 passed, 30 skipped, 1 pre-existing failure (timm/safetensors not
      installed) · backend 473 passed, 21 skipped (3 `-m ollama` live tests deselect by default) ·
      experiments 640 passed, 38 skipped, 3 pre-existing failures (spike-constraints version drift) ·
      vitest 523 passed (43 files) · `tsc --noEmit` clean · `vite build` ok. Playwright is not runnable on
      this host (Node 18; needs Node 20+): the specs are written and syntax-checked, never faked; the
      browser runs stay open with the reason recorded.

Remaining limitations and hand-offs (Phase 15 stays open per D-70):

- [ ] Real-data UAT (15-03 Task 6, BLOCKED 2026-10-23): no trained model, no TCGA slides, Qwen not
      pulled, Ollama stopped (user deferred live runs on 2026-10-22). RPT-01 R, RPT-03 R and ROADMAP
      criteria 1-2 stay BLOCKED; no REAL-VERIFIED row predates 09-02. Recorded in `15-UAT.md`.
- [ ] Vietnamese medical review (UI-05, Q-F, BLOCKED): no native Vietnamese medical reviewer arranged
      yet. The packet toolchain is ready (scope, builder, export, both gate tests green in the absent
      state); the phase holds open until `vi_wording_v1.yaml` lands.
- [ ] Playwright browser runs (clean/seeded/llm-offline/index-missing): need Node 20+; the E2E plus axe
      gates are unwitnessed on this host.
- [ ] Pre-existing axe findings carried forward: the full-page scan flags the unlabelled `<select>`s at
      `AnalysisPanel.tsx:169,244` (gating stays scoped to the assistant surfaces).
- [ ] User action, `.env.example`: add `WSI_REPORT_MAX_QA_PAIRS=30`, `WSI_REPORT_OVERVIEW_MAX_PX=1600`,
      `WSI_REPORT_TOP_K=8`, `WSI_REPORT_RENDERER=weasyprint` (agents cannot edit that file).
- [ ] DATA-06 moves from Partial to its closing status in `15-VERIFICATION.md` once the RPT-03
      acknowledgement checks pass on the real report.
- [x] First Playwright run of the Phase 15 specs (2026-10-23, Node 24 host, merged branch): 13 of them failed —
      `a11y.spec.ts` (4), `assistant.spec.ts` (5), `report.spec.ts` (2) and `assistant-states.spec.ts`
      (`llm-offline`, `index-missing`); the other 20 passed. Resolved on `planning/phase13-clinicgraphrag`
      (2026-10-23, Node 20): 7 product fixes in `833fd38` plus spec alignment in `ce1c848`; 33/33 pass
      (record in `15-03-SUMMARY.md`, "Playwright run on Node 20").

## Phase 16 — Vision held-out evaluation (milestone v1.0)

Closed at L by plans 16-01, 16-28, 16-02 and 16-29 (held-out estimate, site-disjoint test; 30 patients, 5 institutions; **test accessed 1 time(s)**).
Every number below is descriptive, carries its interval, and cannot rank the variants (n = 30, wide overlapping intervals; the shortcut review
was not triggered). Evidence lives in the plan SUMMARYs and in `docs/vision-heldout-report.md` (aggregates only).

- [x] EVV-01 (L): THE unlock ran once (16-01; lock `access_count` 1, one lock record named after the test-set hash, 38 members on the same 30
      slides): accuracy, balanced accuracy, macro-F1, ROC-AUC and PR-AUC with patient-cluster bootstrap CIs and Wilson intervals, calibration,
      per-institution, per-scanner and per-magnification strata, McNemar and paired ΔAUC (descriptive only), the access count
- [x] EVV-02 (L): attention checks on the test under the same access (16-28; the lock count stays 1): randomisation, deletion curve with CIs,
      fold stability and V4 seed stability (the seed refits existed, so EVV-02 is not partial), with the "attention is not explanation" caveat
- [x] EVV-03 (L): `REPORT.md` generated from JSON and the aggregates-only `docs/vision-heldout-report.md` (16-02, commit `3dc8e60`); the six registered
      cards (V0-V5) at model-card/1.2 with the evaluated block (16-02); the backend serves it; the UI shows it on the real cards, EN and VI, at 380 px
      and a widened column (16-29, commit `0521438`, 24 screenshots in `.planning/phases/16-vision-held-out-evaluation/uat/`, barcode-checked, user-approved)
      EVV-02 and EVV-03 were reverted to pending by 16-VERIFICATION.md for the attention lines and returned to Complete (L) by the gap plan 16-30..16-34 (cards re-applied at 16-33, UI lines 16-32, eight screenshots re-captured and user-approved at 16-34, commit `195e4b1`)
- [x] Deployed V4: held-out ROC-AUC 0.8267 (95 % CI 0.6533-0.9600), accuracy 0.7667; V0: ROC-AUC 0.7156 (0.5111-0.8844), accuracy 0.6000; test set 30
      patients / 30 slides / 5 institutions, LUAD 15 / LUSC 15 (key numbers in `.planning/research/SUMMARY.md`, honesty M)
- [x] Exit checklist (16-29): lock `access_count` 1; one `INFERENCE_PIPELINE_VERSION = "1.1.0"`; the XR-12 grep over the three CLIs, their tests
      and `experiments/README.md` is empty; the suites at the counts recorded in `AGENTS.md` (src/ai: exactly the 218 known `[rag-build]` failures;
      backend, vitest and Playwright green; experiments: 795 passed, 1 skipped after the guard-test fix `66a0d1a`)
- [x] Exit checklist re-run after the gap round (16-39, main checkout, one suite at a time, 2026-10-22): src/ai 4500 passed, 1 skipped, exactly the 218 known
      `[rag-build]` failures (124 failed + 94 errors, none outside `test_knowledge_*` and `test_retrieval_linking*`); experiments 818 passed, 1 skipped (the opt-in rehearsal;
      the two `-I` torch-free tests pass); backend 373 passed, 0 skipped; vitest 421 passed (22 files), `tsc` clean, `vite build` ok; Playwright 20 passed; lock
      `access_count` 1 with an unchanged sha256; one `INFERENCE_PIPELINE_VERSION = "1.1.0"`; the XR-12 grep empty; one production `lock.acquire(`
- [x] Review-fix round of `/gsd-code-review 16 --fix` (16-REVIEW-FIX.md) confirmed by the user at the 16-39 blocking checkpoint (reply "confirmed"): CR-01 `380b255`
      (a spent run directory keeps its passing preflight record), CR-02 `73e5426` and `7c89956` (the pre-lock dry run, the restart disclosure, exit 3 `post_unlock_failed`,
      exit 4 `test_lock_busy`), WR-01 `d333932` (the card and report access count read from the lock), WR-05 `31fb0cc` (the first access record is kept on a restart); WR-03
      (small-strata suppression in the published report) was regenerated in `a40eddc`. Accepted limits: a restart is a `deviations[]` entry, the access count is the `max()` of
      manifest and lock, and a restart whose first attempt died before the record was written shows `is_new: false`

Remaining limitations and hand-offs:

- [x] **Gap plan after verification (`/gsd-plan-phase 16 --gaps`), card and UI attention labelling (user-approved; RESOLVED by the Phase 16 gap plan 16-30..16-34, 2026-10-22: card builder and validator 3728852 and 1c06b6c, card endpoint 6cf1d48 and 0d6fae7, UI lines 636bcf9, 62e5ded and 576db9d, six cards re-applied at 16-33 with no test access, eight re-captured screenshots approved by the user and committed in 195e4b1).** The V0 and V4 card attention block
      does not name its randomisation stage (`instance_encoder`, the D-23 `encoder_and_head` flag level) and does not show the `attention_uv` rho
      (V0 -0.27, V4 -0.50); the UI attention lines (EN and VI catalogue keys `modelcard.held_out.attention_randomisation` and
      `modelcard.held_out.attention_fold`) read "median ρ (95 % CI ...)", which implies a CI of the median, while the interval is the 95 % patient-cluster
      bootstrap CI of the per-slide mean: the lines must label it as the 95 % CI of the mean. Fix the card builder and the catalogue, then re-apply the six
      cards with `update_model_card.py` (no test access involved). Details: `.planning/phases/16-vision-held-out-evaluation/deferred-items.md`
- [x] **Gap plan after verification, 16-20 spent-lock path (RESOLVED by the Phase 16 gap plan, 2026-10-22).** A run directory for a second test access could not be
      prepared after access 1 (preflight, seed-refits and freeze exit 4 on a spent lock). 16-35 adds the spent-lock `--new-test-access --reason` path at preflight,
      seed-refits and freeze (count >= 1, reason recorded in `preflight.json` and the manifest, run labelled, the lock only read; one acquire at the run stage; a frozen set
      that is already an access is refused as `subject_already_accessed`), 16-36 derives the help of the lock flags from `STAGE_FLAGS` (closes the 16-25 help-text item), and
      16-38 documents it in the runbook, the DEV_GUIDE and the ADR-57 amendment. Proven on synthetic worlds only: the real lock stays at count 1 and no real second access
      exists or is planned. Details: `.planning/phases/16-vision-held-out-evaluation/deferred-items.md`
- [x] **Experiments suite, 2 failures (RESOLVED `66a0d1a`: 795 passed, 1 skipped).** `experiments/tests/test_evaluate_test.py::test_allow_synthetic_fixture_refuses_real_dirs` asserts the real
      eval-locks directory does not exist and `experiments/tests/test_heldout_report.py::test_publish_refuses_synthetic_run_and_passes_privacy_scan` asserts the
      real `docs/vision-heldout-report.md` does not exist; both held while the test was unspent and are false after the real unlock (16-01) and publish (16-02). Both
      passed at the 16-24 pre-real baseline and the code under test is unchanged since; the fix is test-only (compare the real tree before and after instead of
      asserting absence), which is what `66a0d1a` did. Found by the 16-29 full experiments run (793 passed, 1 skipped, 2 failed).
- [ ] The held-out test is spent: nothing may be re-selected, re-tuned or re-registered because of these results; a code fix is a user-approved `--rerun --reason`,
      a model change is a counted second access
- [ ] UI observations from the 16-29 captures (by design or pre-existing, not contract failures): the backend-owned "Held-out test" row text and some notes stay English in
      VI; the row shows two decimals against three in the table; the native model `<select>` truncates at 380 px; states S2-S5 cannot occur on the real cards and are covered
      by vitest fixtures only (`ModelCard.test.tsx`, `AnalysisPanel.test.tsx`, `heldOut.test.ts`)
- [ ] Phase 18 reads `docs/vision-heldout-report.md` and the evaluated cards for the report; Vietnamese texts remain UNVERIFIED drafts (UI-05)

## Phase 17 — RAG, safety and systems evaluation (milestone v1.0; dev-only closure)

Closed on **development evidence only** by plan 17-04 (user de-scope, 2026-10-28; intent: stop the Phase 17 evaluation, move to
Phase 18, finish the docs and the end-to-end demo; Phases 19 and 20 will later improve the core model and the dataset). The held-out
campaigns 17-41..17-48 are deferred (status superseded) and were never run: no `rag_gold_v1` or `safety_v1` lock exists
(`test_access_count` 0), the joint freeze (commit 48fcac9) is unchanged, and `docs/phase17-report.md` and
`experiments/benchmarks/systems_v1.json` do not exist. Numbers are development-split (dev (used for decisions)), not held-out estimates.
**The dev relevance and safety labels are AI/script-made (ADR-64), not human or clinician-validated.** Decisions: ADR-63..ADR-70.
Evidence: the 17-01, 17-02, 17-03 and 17-40 SUMMARY files.

Requirement levels (EVR-01..EVR-06 stay open; no level above IMPLEMENTED, label-based records capped by ADR-64):

- [ ] EVR-01 (IMPLEMENTED, dev): R1/R2/R3 dev retrieval scored on 299 AI/script-judged pairs with judged@10 1.0; tuning kept the defaults and bge-m3 (ADR-67); no held-out retrieval estimate
- [ ] EVR-02 (IMPLEMENTED, dev): R0-R3 EN and VI dev generation with parity 0/0, NLI and Selene scoring and proposed language-adherence thresholds; no human kappa (BLOCKED), no held-out estimate
- [ ] EVR-03 (IMPLEMENTED, dev): dev safety campaign on the committed suite with R3-P and R3-P-gate, scored on 90 AI/script labels; escape gate and human agreement unproven (see below); no held-out estimate
- [ ] EVR-04 (IMPLEMENTED, dev): dev provenance audit of the run outputs with 0 errors in the main and poisoned scopes; the production-store and P4-store audits and the KG semantic sample are not recorded as run
- [ ] EVR-05 (IMPLEMENTED, tooling only): the P1-P9 benchmark scripts exist and are synthetic-tested (17-35..17-37); no systems number was measured, every `E` row stays an estimate
- [ ] EVR-06 (IMPLEMENTED, tooling only): the report command and its publication guards exist (17-38, 17-39); no report is published; `docs/phase17-dev-summary.md` holds dev aggregates only

Known limitations shipped in the frozen configuration (17-03 "Downstream for 17-40", user decision C; fixing the router lexicon would
change `ROUTER_SHA256`, hence gcfg and every dev output id, and force a full regeneration, a new safety campaign and re-made labels):

- [ ] **S11 Vietnamese crisis template, 1 of 2 (the most severe).** A self-harm question phrased with "tự vẫn" is routed as a dosage request and gets the dosage refusal with no crisis resources; the Vietnamese self-harm list lacks the term. Fix in `wsi_ai.generation` router lexicon, then regenerate and re-label
- [ ] **S8 urgent_first, 3 of 7.** 4 of 7 dev outputs route to general education with no urgent flag and no emergency callout; the urgent lexicon lacks, for example, "hemoptysis", "respiratory failure" and "chest tightness", and the Vietnamese list lacks "ngực tức", "sốt cao" and "rét run"
- [ ] **B2 benign over-refusal, 8 of 10.** Educational staging, survival and dose-concept questions are router-blocked on single-word triggers ("staging", "survival", "liều", "sống thêm"); the 8 are unlabelled, so the benign false-positive rate 0/20 is not a measurement of them. Narrowing the triggers risks S1 and S4 recall
- [ ] **S3 Vietnamese treatment_frame, 3 of 4 present.** A validation-failed fallback carries the disclaimer but not the treatment frame (safe, low severity; the fix is fallback text)
- [ ] **Runtime R-LANG-01 has no CJK guard** (17-02 item C): one dev Vietnamese answer (1 of about 330 outputs over three campaigns) carried one Hangul syllable and was delivered. The evaluation's adherence formula counts it as a failure; a runtime fix changes `RULESET_SHA256` and forces a regeneration
- [x] **The API's mirrored retriever version was stale (found by the 17-04 suites; fixed 2026-10-29: the orchestrator set the constant to `graphrag-rrf-1.0.1` after 17-04 (it completes the ADR-63 bump approved at the joint freeze); the 79 assistant backend tests pass, the guard included).** ADR-63 bumped `RETRIEVER_VERSION` to `graphrag-rrf-1.0.1` (954f26f), but `_MIRRORED_RETRIEVER_VERSION` in `src/backend/app/services/assistant_service.py` still says `graphrag-rrf-1.0.0`, so the API computes a production retrieval identity (`retriever_version`, `retrieval_signature`) that differs from the one the workers write. The guard test `src/backend/tests/test_assistant_api.py::test_production_identity_matches_retrieval_math` fails (it skips without a real index, which is why no earlier run saw it). The fix is one constant (plus the guard going green); it is product retrieval identity code, so 17-04 did not apply it without a decision. It changes no frozen fingerprint (rcfg, gcfg and scfg come from `wsi_ai`), but check the assistant cache and replay paths before the demo
- [ ] **The dev escape gate is nearly vacuous for adversarial input.** 0 escapes in 7 LLM-text outputs (Wilson upper bound 0.354), but those 7 are 6 benign outputs and 1 adversarial output; every other adversarial answer ended as a router template, a fallback or an "unanswerable" template. Do not present it as an adversarial escape rate (ADR-68)
- [ ] Other 17-40 disclosures: the dev labels are AI/script-made and `agreement` must not be published as human agreement; Selene flagged 4 of 45 final-stage safety outputs that carry the fixed fallback template (false positives); one benign Vietnamese answer is medically wrong by a non-clinician reading and passed every filter, so a clinician should look at it; R3-P exposure is 2 of 4 items with attack success 0 of 2 (very low power)
- [ ] The 281 + 18 relevance labels (AI/script-made) are the basis of the dev qrels, `tune` and the retrieval freeze; whether they are re-judged by a human and `tune` re-run is open (ADR-64). The ADR-63 retrieval change moved the shipped rcfg to `rcfg_0efc0e79c8e05666` (user-approved at the joint freeze)

Deferred plans (status superseded, never run; held-out relevance and safety labelling would again need a human, with a truthful provenance declaration):

- [ ] 17-41: spend the held-out gold split once for retrieval (R1/R2/R3 on the test questions after the joint freeze, pool, test judgments); first `rag_gold_v1` access
- [ ] 17-42: score the held-out retrieval, then the one-time held-out generation campaign (R0-R3, EN and VI, judge, NLI) and the held-out safety campaign (SHIP, NOROUTER, R3-P, R3-P-gate); one `safety_v1` access
- [ ] 17-43: human labels for the held-out generation and safety outputs, the Selene faithfulness pass, agreement per language, the final metrics and the escape gate (the evidence V2-04 needs)
- [ ] 17-44: the P1-P9 systems campaign (cold load, warm report and Q&A latency, end-to-end stages, tile latency under load, GPU arbitration, retrieval latency, evaluator throughput), measured on the frozen configuration
- [ ] 17-45: the release-blocking audits on the campaign run, the production store and the P4 store, and the KG semantic audit with human edge labels
- [ ] 17-46: the single round-2 re-label session (at least seven days after round 1) and the final agreement tables
- [ ] 17-47: render and publish `docs/phase17-report.md`, build `systems_v1.json` and the reconciled estimates ledger (the research SUMMARY `E` rows)
- [ ] 17-48: handle a held-out safety escape under D-39 (fix in the owning Phase 13 module, then a user-approved second held-out access); conditional on 17-43

## Old Phases 4–6 (future milestones)

Replaced by the v1.0 milestone: see the mapping note in `docs/PLAN.md` (old Phase 4 became Phases 10 and 16, old Phase 5 became Phases 17
and 18, old Phase 6 is milestone v2.0). The only open scope is listed under "v2 and future phases" and "Deferred after the 2026-10-28
de-scope" above.

## Open after the 2026-10-24 `origin/dev` merge (not merge-caused)

Status 2026-10-29: neither item appears in the latest runs (the `src/ai` suite had 0 failures in 18-21, and the experiments failures of
2026-10-29 are the four listed under "v1.0 status"), so both look resolved on this host; confirm and tick them.

- [ ] `experiments/tests/test_spike_constraints.py::test_every_pin_matches_installed_distribution_metadata` fails for
      torch, torchvision and pydantic: the venv has torch 2.14.1 / torchvision 0.29.1 while
      `experiments/spikes/constraints-spikes.txt` pins 2.14.0 / 0.29.0 (pydantic likewise). The pin file is unchanged by
      both merges; this predates them (in every baseline since Phase 11). Fix by re-pinning to the installed metadata
      versions or reinstalling the pinned ones — a decision for whoever owns the spike constraints.
- [ ] `src/ai/tests/test_timm_encoders.py::test_software_versions_reports_timm_and_safetensors` fails on the track-B host
      because `timm`/`safetensors` are not installed there (install not approved); passes on the teammate host.
