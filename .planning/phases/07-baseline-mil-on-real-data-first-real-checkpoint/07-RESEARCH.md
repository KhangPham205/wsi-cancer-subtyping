# Phase 7: Baseline MIL on real data (first real checkpoint) - Research

**Researched:** 2026-10-15
**Domain:** Real-data MIL training, site-preserved repeated CV, temperature calibration, bias probes and model registration, built on the Phase 4/5/6 contracts that now exist on disk
**Confidence:** HIGH for every interface claim (each symbol was opened with `Read` or executed in the project venv this session); MEDIUM for the runtime figures (probes on this host, extrapolated to the cohort)

`REPO="/media/Data/MyDocuments/D/Lecture/SE374_ComputerVisionInMedical/02. project/wsi-cancer-subtyping"` (quote it; the path has spaces).

<user_constraints>
## User Constraints (from CONTEXT.md)

`07-CONTEXT.md` (1,306 lines, status "Ready for planning", reconciled 2026-09-29) is the authoritative text for every locked decision. It is too long to copy without transcription risk, so this section reproduces the **verbatim decision titles** and the **verbatim Discretion and Deferred sections**. The planner must read the full D-NN text in CONTEXT.md; nothing in this file restates, weakens or replaces it. Where research found that a D-NN literal does not match the shipped code, the correction is in "CONTEXT-vs-code corrections" below, and it changes **names and file locations, never semantics**.

### Locked Decisions (titles, verbatim; full text in `07-CONTEXT.md` `<decisions>` lines 100-747)

- A. Honesty, inputs, test lock: **D-01** Honesty labels (R-23; EVALUATION §8 "Honest reporting" 1 and 3). **D-02** Consumed interfaces, paths and preflight. **D-03** Test policy = LOCKED (R-10). **D-04** App-verification slide.
- B. Batch preparation and pilot (BAS-01): **D-05** `experiments/prepare_features.py` extensions. **D-06** Lease (R-02, R-26). **D-07** Failure codes. **D-08** Pilot. **D-09** Stable prepare artifacts. **D-10** Fixed patch definition (identical for Phases 8-9).
- C. Pre-registration and frozen split: **D-11** `experiments/configs/eval_protocol.yaml` v1, frozen by the user **before pilot G**. **D-12** Amendment v2 (records the pilot outcome under the pre-registered rule). **D-13** Frozen split.
- D. Training machinery (BAS-02): **D-14** `experiments/configs/tcga_nsclc_v0_cv.yaml`. **D-15** Runner seam: consumed from Phase 5 (R-41, XR-03; reconciled 2026-09-29). **D-16** `run_cv_unit` (the Phase 9 interface). **D-17** `experiments/run_cv.py`. **D-18** Pilot G (`--pilot-g`, protocol v1). **D-19** OOF schema.
- E. Metrics, calibration and wording (BAS-03): **D-20** Metrics. **D-21** Temperature (EVALUATION §3.6). **D-22** Wording and the shortcut trigger.
- F. Bias checks (BAS-03; DATASET §3.4): **D-23** Acquisition metadata. **D-24** Site probe (Howard-style). **D-25** Scanner probe and confounder-only baselines. **D-26** Strata. **D-27** Placement.
- G. Refit, contract, model card, registration and app (BAS-04): **D-28** Refit. **D-29** Contract 1.1 content. **D-30** `model_card.json` (`model-card/1.0`). **D-31** `experiments/register_model.py`. **D-32** Calibrated inference output and the model-confidence contract (R-30; no version bump). **D-33** Backend (additive, torch-free, no new route or `WSI_*` key). **D-34** AnalysisPanel (minimal; the Screening tab is Phase 10). **D-35** Real verification (R-40 test isolation). **D-37** Confidence display formatter (R-44, XR-11; added 2026-09-29). 07-03 owns it.
- H. Docs and ADRs: **D-36** Documentation.
- Standing rules restated in CONTEXT and binding here: the held-out test stays LOCKED with 0 accesses until Phase 16; every number is a "model-selection estimate"; V0 is refit once, registered once, never refit by Phase 9 (R-29); no new installs, downloads (other than Phase 6 replacements), licences or `.env` changes; plans execute 07-01 -> 07-02 -> 07-03 with waves per plan (R-37).

### Claude's Discretion (verbatim)

- Internal structure, logging and progress output of `run_cv.py`, `analyze_cv.py` and `refit_model.py`.
- HDF5 I/O, if pilot G shows `load_share` > 0.5:
  - rely on the page cache;
  - read only the sampled rows with sorted fancy indexing, which must give byte-identical bags for a fixed seed (add a test);
  - an in-RAM per-unit cache only if RSS stays < 3 GiB.
  - Cache formats do not change.
- The PCA dimension (16-64) if 32 is ill-conditioned (record the value used). Probe permutations may use 5-fold site-stratified CV instead of LOPO if LOPO × 200 takes more than 30 min (recorded).
- An optional OOF risk-coverage curve `calibration/risk_coverage.json` (descriptive; the card keeps `confidence_bands: null`).
- Figure rendering from JSON (never the only record) and caching of the model-card read in AnalysisService.

### Deferred Ideas (OUT OF SCOPE, verbatim)

| Item | Owner |
|---|---|
| V1-V5 ablation, `stats_compare.py`, paper-style column, patient-grouped sensitivity for V0/V4 (FUS-05), V1-V5 + V4 refit/registration (reusing `run_cv_unit`, `run_refit`, `model_card.py`, `cv_split_v1.json`, protocol v2, `tcga_nsclc_shared_hparams.yaml`), `class_logits`, the pipeline bump. V0 is referenced from the Phase 7 registration, never refit (R-29) | Phase 9 |
| Repeatable `--encoder-id`, `extract_features_multi` on the pinned `extraction_id`s (`--extractions-in cohort_extractions_v1.json`), `--split-file`, the `cohort_batch` extensions | Phase 8 |
| `GET /api/models/{id}/card`, ModelCard component, Screening tab, VI class names, confidence bands, heatmap/top-k, attention sanity-check scripts | Phase 10 |
| Cooperative lease yielding in `prepare_features.py`, lanes and priorities | Phase 14 |
| Test unlock, test metrics, attention stability on the kept fold checkpoints, model-card test update (only on a `weights_sha256` match) | Phase 16 |
| fp16 cache format; stain/colour augmentation as a cached experiment (P5); a ≈300-patient cohort (V2-03); CPTAC external test (V2-02); patient-level unit (V2-10); pathology foundation encoders (V2-01) | v2 / optional |
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| BAS-01 (R) | Batch Phase 2 manifests + resnet50_trunc caches for every cohort slide under the GPU lease; 10-slide pilot | 150/150 slides present, MD5-verified, QC-complete; 0/150 prepared today. `prepare_features.py` needs the D-05..D-09 rework (its current shape is in "Verified Interface Ledger"). Read-bound, not GPU-bound: single-thread level-0 reads measured at ≈45 patches/s (J2K 40×), ≈161 (JPEG 40×), ≈358 (JPEG 20×). Failure intake path `qc_slides.py add-failure` exists with the flags D-07 names. Committed pilot JSON must match `PHASE7_PILOT`, and it will **fail an existing hygiene test** unless that test is amended (C-03). |
| BAS-02 (I,S,R) | `run_training` seam + `run_cv.py` site-preserved 5×3 CV, inner early-stopping split, OOF export, pilot G | The seam, `TrainingContext`, `make_cv_split`, `write_cv_split`/`load_cv_split`, `TestLock`, `gpu_session`, `write_run_manifest` all exist and match CONTEXT except the drifts C-01, C-02, C-04, C-05. The real cohort already splits cleanly under `SITE_CV_5X3` (dry-run executed here): 15 outer folds, every val fold 12 LUAD + 12 LUSC, inner-val 14, refit 102/18. A V0 unit costs minutes, not hours (synthetic-bag epoch benchmark: ≈2-3 s per 82-bag epoch). |
| BAS-03 (L) | V0 CV results: corrected + pooled CIs, calibration before/after, site/scanner probes, strata, wording | `corrected_cv_mean_ci`, `cluster_bootstrap`, `patient_cluster_bootstrap`, `wilson_interval`, `monte_carlo_p_value`, `fit_temperature`, `apply_temperature`, `calibration_summary`, `classification_metrics` all exist with the signatures in the ledger. scikit-learn is NOT installed (probes must use SciPy, as D-24 says). `slides_qc.csv` has every D-23 column; 7 slides have empty `scanner_id`/`scan_year`. |
| BAS-04 (L,R) | V0 refit, contract 1.1 + calibration, `register_model.py` + card, calibrated app prediction | Contract 1.1 validator accepts the D-29 `calibration` block (`_validate_calibration`). **`run_training` has no calibration hook** (C-04). `register_model.py`, `inference/{pipeline,predictor,results}.py`, `schemas/analysis.py`, `analysis_service.py`, `api.ts`, `AnalysisPanel.tsx` are all still in their Phase 3 state, as CONTEXT expects. D-37's rounding table was re-verified in Python and Node 24.18 / ICU 78.3. |
</phase_requirements>

## Summary

Phase 7 is almost entirely **integration of shipped contracts on a real cohort**. Phases 4-6 delivered everything CONTEXT consumes, and the reconciliation of the five cross-AI findings (XR-01, XR-02, XR-03, XR-09, XR-12) **holds against the code**: the test lock is keyed by `test.slide_ids_sha256`, `make_cv_split` takes one `CVConfig` call, `TrainingContext` is a subclass-friendly frozen dataclass with a Phase 5 test that already proves a CVContext-shaped subclass runs through `run_training`, the privacy module has the two artifact profiles plus `artifact_ref`, and the exit codes 5 and 6 are distinct constants. Phase 7 itself still has to build all of its own modules: `cohort_batch.py`, `cv_freeze.py`, `cv_analysis.py`, `bias.py`, `model_card.py`, `CVContext`/`run_cv_unit`/`run_refit`, `freeze_cv_split.py`, `run_cv.py`, `analyze_cv.py`, `refit_model.py`, and the `format_confidence_percent` + shared case file. None of that exists yet (verified by `ls`).

The research found **three HIGH-severity conflicts that CONTEXT could not know** and that will break existing, currently-green tests or the first protocol load if followed literally: (C-01) the D-11 YAML literal fails `CVConfig.from_protocol_cv` (`repeat_index_base` inside `cv`, and literal `"1337+100*r+k"` seed-rule strings where the code pins `"seed+100*r+k"`); (C-02) freezing `experiments/configs/eval_protocol.yaml` in place breaks Phase 5 tests that read that same file as "the template" (`status == "template"`); (C-03) the committed pilot JSON's `schema: "bench-tcga-prepare/1.0"` fails `test_spike_results_have_valid_envelope`. A fourth (C-04) is a design gap: D-28/D-29 say the refit's `calibration` block "goes into the contract", but `run_training` builds and saves the contract without any calibration input.

The real state is favourable: all 150 cohort slides are on disk and verified, the GPU (RTX 3050 4 GiB, 264 MiB used) and the lease are free, Ollama is up with nothing loaded, 372 GB disk is free. The bottleneck of BAS-01 is **slide decoding, not the encoder**, so the worker trial in D-08 will almost certainly trigger. The bottleneck of BAS-02 is **not training time** (V0 units cost minutes); it is the pre-registration choreography (commit/git-clean gates, user approvals).

**Primary recommendation:** Plan 07-01/07-02 around the shipped signatures in the Verified Interface Ledger, apply corrections C-01..C-08 as Wave-0 tasks (protocol file from the shipped template, decouple the Phase 5 template tests before the freeze, extend the benchmark-envelope test, add `calibration` to `run_training` as an optional kwarg), do a CPU-only real-cohort split dry run first (already proven to pass), and keep every real run in the main checkout (`data/raw` is git-ignored).

## Architectural Responsibility Map

This phase has no browser/SSR/CDN tiers except the final app check; the relevant tiers are the library, the experiment CLIs, the backend and the UI.

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| Batch manifest + feature cache, failure codes, pins | `experiments/prepare_features.py` (CLI, holds GPU lease) | `wsi_ai.datasets.cohort_batch` (torch-free logic) | Heavy work only in CLI/worker processes; pure logic (pilot pick, failure map, redaction, summaries) torch-free for tests |
| Split freeze, protocol amendments | `wsi_ai.tasks.cv_freeze`, `wsi_ai.evaluation.protocol` | `experiments/freeze_cv_split.py`, `run_cv.py` (thin argparse) | One implementation in the library; Phase 5 owns serialisation |
| Training of CV units and refit | `wsi_ai.training.runner` (`run_cv_unit`, `run_refit` over `run_training`) | `experiments/run_cv.py`, `refit_model.py` (lease holder) | CLI holds the lease for the whole invocation; units never acquire |
| Metrics, calibration, probes, REPORT.md | `wsi_ai.evaluation.{cv_analysis,bias}` (NumPy/SciPy, torch-free) | `experiments/analyze_cv.py` | Statistics stay in `evaluation` (R-36), CPU-only |
| Held-out protection | Phase 5 `TestLock` (read-only here) + runner guards | `train_mil.py` deny-by-default | Test ids must never reach a bag resolver |
| Model card + registration | `wsi_ai.models.model_card` (torch-free) | `experiments/register_model.py` | API process must stay torch-free |
| Calibrated confidence contract | `wsi_ai.inference.results` (`model_confidence`, `format_confidence_percent`) | backend schema passthrough, TS mirror | One rule for every consumer (R-30, R-44) |
| Display | `AnalysisPanel.tsx`, `api.ts` | backend `ModelInfo`/`InferenceResult` | Additive fields only; no `calibrated` key anywhere |

## Standard Stack

All of it is already installed in `src/backend/.venv`; nothing is added (CONTEXT user action 8). Versions were read from the live venv this session.

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| Python | 3.12.3 | runtime (`requires-python >=3.11,<3.15`) | project baseline |
| torch / torchvision | 2.14.0+cu130 / 0.29.0+cu130 | ABMIL training, resnet50_trunc encoder | pinned by Phase 4 `constraints-spikes.txt`; `torch.cuda.is_available()` is True on the RTX 3050 |
| numpy | 2.5.3 | arrays, seeded resampling | Phase 5 pinned `make_split` under numpy 2.5.2; the dry-run split here is deterministic under 2.5.3 |
| scipy | 1.18.1 | `minimize_scalar` (temperature), `t`/`norm` (CIs), `optimize.minimize` L-BFGS-B (probes) | core dependency in `src/ai/pyproject.toml` |
| h5py | 3.16.0 | feature caches (`features.h5`) | existing cache format; formats do not change |
| PyYAML | 6.0.3 | protocol/config (`safe_load`/`safe_dump`) | existing |
| openslide-python | 1.4.6 | slide reads for prepare | existing |
| pytest | 9.1.1 | all Python suites | `addopts = "-ra -q"` in `src/ai/pyproject.toml` |

### Supporting
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| vitest / tsc / vite / playwright | per `src/frontend/package.json` | AnalysisPanel tests | 07-03 UI task; Node 24.18.0 present (AGENTS says 18+) |
| git | system | protocol/config clean-state gates (`git ls-files --error-unmatch`, `git status --porcelain <file>`) | D-12 guards; fixed argv, no shell |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| SciPy L-BFGS-B probes | scikit-learn | **Not installed and not to be installed** (no new installs); D-24 already says "no scikit-learn" |
| In-place protocol freeze | a second committed protocol file | Breaks `write_run_manifest`, which always reads `eval_protocol_path()` (see C-02) |

**Installation:** none. **Version verification:** executed `importlib` + `__version__` in `src/backend/.venv` (output: torch 2.14.0+cu130, torchvision 0.29.0+cu130, numpy 2.5.3, scipy 1.18.1, h5py 3.16.0, yaml 6.0.3, openslide 1.4.6, pytest 9.1.1, sklearn MISSING, timm 1.0.30, safetensors 0.8.0).

## Package Legitimacy Audit

Phase 7 installs **no external packages** (CONTEXT user action 8: "No new installs"). Every dependency above is already declared in `src/ai/pyproject.toml` / `src/backend/pyproject.toml` and present in the venv, so the registry gate does not apply.

| Package | Registry | Age | Downloads | Source Repo | Verdict | Disposition |
|---------|----------|-----|-----------|-------------|---------|-------------|
| (none installed) | - | - | - | - | n/a | Nothing to approve |

**Packages removed due to [SLOP] verdict:** none
**Packages flagged as suspicious [SUS]:** none
Any plan that proposes `pip install` or `npm install` for this phase contradicts a locked constraint and must be rejected.

## Real data and hardware state (verified 2026-10-15)

| Fact | Value | Tag |
|------|-------|-----|
| Cohort | `cohort_id: coh_753356f030c51ef1`, `label_csv_sha256: 753356f030c51ef166d9717aa19bf9a68f78f22337479260d4aa4c898cd7a264`, 150 patients (75 LUAD + 75 LUSC), 28 institutions (23 dev, 5 test) | [VERIFIED: experiments/configs/tcga_nsclc_luad_lusc.yaml `dataset.cohort_id`, `dataset.label_csv_sha256`, `counts`] |
| QC status | `qc_final_v1.json`: `{"pending_replacements":0,"qc_pass":150,"selected":150,"status":"complete","unreviewed":0,"verified":150}` | [VERIFIED: data/raw/tcga_nsclc/qc/qc_final_v1.json] |
| Slides on disk | 150/150 present, 122.4 GB (36 MB to 2.57 GB each); strict `load_labeled_dataset(..., data_dir=raw, require_files=True)` loads and 0 `slide_id` mismatches; all 150 have MPP (range 0.2265-0.5005) | [VERIFIED: executed] |
| Splits | `split`: train 96, val 24, test 30; `fold` filled for the 120 dev rows, 24 per fold 0..4 | [VERIFIED: label CSV] |
| Acquisition mix | `mag_class` 142×`40x` + 8×`20x`; `compression` 81×`J2K` + 69×`JPEG`; 12 scanner levels incl. 7 slides with empty `scanner_id`/`scan_year` (6 LUAD, 1 LUSC); all 150 `qc_status: pass`; `vendor: aperio` | [VERIFIED: data/raw/tcga_nsclc/qc/slides_qc.csv] |
| Tissue patches (QC estimate) | min 663, median 10,434.5, mean 10,228.8, max 28,345; total 1,534,322 (dev 1,225,601); `grid_candidates` max 69,452 (< `max_patch_count` 100,000) | [VERIFIED: slides_qc.csv `est_tissue_patches`, `grid_candidates`] |
| Existing caches | `data/processed/` holds only 2 spike slides (19 MB); **0 of 150 cohort slides** have a manifest or feature cache | [VERIFIED: executed set overlap = 0] |
| Cache size model | 4,524 patches = 19 MB => ≈4.2 KB/patch (float32 × 1024 + coordinates); cohort ≈6.4 GB, dev ≈5.1 GB | [VERIFIED: data/processed/slide_f1b85e66658ec8c9/features/feat_4f087f39734f8c14 + feature_manifest.json] |
| GPU | NVIDIA GeForce RTX 3050 Laptop, 4096 MiB, 264 MiB used; no lease holder (`data/jobs/gpu.lock` exists, no `.json` sidecar); Ollama answers `{"models":[]}` | [VERIFIED: nvidia-smi, curl] |
| Host | Linux, 16 CPUs, RAM 15 GiB total / ≈8.5 GiB available, swap 3.1 of 4 GiB used, 372 GB free on `/media/Data` | [VERIFIED: /proc/meminfo, df, nproc] |
| Weights | `data/models/encoders/resnet50_trunc_imagenet/resnet50-0676ba61.pth` present (plus convnextv2 + swin for Phase 8); resnet preprocessing fingerprint is `527fffca099d25b1` | [VERIFIED: ls; ENCODER_SPECS fingerprint printed] |
| Not yet existing | `data/splits/`, `data/eval_locks/`, `experiments/runs/`, `data/models/checkpoints/` (all git-ignored; `data/*` rule at `.gitignore:235`) | [VERIFIED: ls, `git check-ignore -v`] |
| Git | branch `planning/v1-clinicgraphrag`, only `D .planning/milestone.lock` modified; the three Python suites leave the tree clean | [VERIFIED: git status after running suites] |

**Operational rule from STATE.md:** real-data plans must run in the main checkout, not an executor worktree, because `data/raw` is git-ignored. Restart the backend before the UI check so the slide registry sees the final cohort (STATE blocker).

### Runtime measurements taken for this research (not a substitute for the pilot)

| Probe | Result | Tag |
|-------|--------|-----|
| Read-only OpenSlide level-0 reads, 150 random regions, single thread, cold cache, one median-size slide per kind | J2K 40× ≈45 patches/s (512×512 px reads); JPEG 40× ≈161/s; JPEG 20× ≈358/s (256×256 px reads); no 20× J2K slide exists | [VERIFIED: executed this session] |
| Projection from the probe | 81 J2K + 69 JPEG slides of ≈10k patches: ≈3 h at 2 workers, ≈1.5-2 h at 4, floor ≈50 min at the encoder's 529 patches/s. `read_wait_share` will be ≫ 0.10, so D-08's worker trial will trigger. 16 CPUs exist but RAM is tight (RSS guard 3 GiB) | [ASSUMED: linear scaling of single-thread reads] |
| Synthetic ABMIL epoch: 82 random bags (mean 11.8k × 1024 float32, 8192-instance subsample), `gpu_session` + AdamW | 1.7-2.9 s per training epoch (read + subsample + step), 0.19 s to evaluate 14 full bags, peak GPU memory 169 MiB | [VERIFIED: executed this session; synthetic bags, real code path shape] |
| Projection | a V0 unit of 15-40 epochs ≈ 1-5 min; pilot G (10 units) and V0 CV (15 units) ≈ 0.5-2 h each; the CONTEXT worry "days of HDF5 re-reads" does not materialise on warm page cache. Pilot G measures the real value | [ASSUMED: real caches behave like the synthetic ones] |

## CONTEXT-vs-code corrections (the planner must apply these)

Severity: HIGH = breaks green tests or a first run if followed literally; MED = wrong name/location, fails at import or hides a bug; LOW = cosmetic.

| # | Sev | CONTEXT says | Shipped code says | Required handling |
|---|-----|--------------|-------------------|-------------------|
| C-01 | HIGH | D-11 YAML: `cv: {..., repeat_index_base: 0, ..., inner_split: {..., seed_rule: "1337+100*r+k"}, unit_seed_rule: "1337+100*r+k", ...}` | `CVConfig.from_protocol_cv` raised `Unknown protocol cv key(s): ['repeat_index_base'].` when run on that literal (executed). It also pins `_SEED_RULE = "seed+100*r+k"` and compares `inner_split.seed_rule` / `unit_seed_rule` against it. After removing the key and using `"seed+100*r+k"` the block equals `SITE_CV_5X3` and, with `sensitivity=True`, `PATIENT_SENSITIVITY_CV_5X3` (executed) | Build v1 from the **shipped template** `experiments/configs/eval_protocol.yaml` (which already round-trips): fill `task_id`, `cohort_id`, `label_csv_sha256`, `status: frozen`; add `training_defaults_sha256` and `repeat_index_base: 0` as **top-level** keys (`validate_protocol` ignores unknown top-level keys). Never put new keys inside `cv` (a change there is a Phase 5 `splits.py` edit). Also keep `schema: eval-protocol/1.0`: the D-11 literal omits it, and `validate_protocol` reports `schema: missing`, which makes `write_run_manifest` raise `RunManifestError` on every run |
| C-02 | HIGH | D-11 freezes `experiments/configs/eval_protocol.yaml` in place | Phase 5 tests read that exact file as the template: `src/ai/tests/test_eval_protocol_template.py` (`_template()` reads `eval_protocol_path()`; asserts `data["status"] == "template"` at :37, `load_protocol()` default raises at :52-56, `load_protocol(require_frozen=False)["status"] == "template"` at :65) and `src/ai/tests/test_run_manifest.py:53` (`payload["eval_protocol"]["status"] == "template"`). `write_run_manifest` always reads `eval_protocol_path()` (`run_manifest.py:250`), so a second protocol file would put the wrong sha into every manifest | Freeze in place (provenance is then correct) **and** add a Wave-0 task, before the user freezes: copy the template to `src/ai/tests/fixtures/eval_protocol_template.yaml`, point the template-specific assertions at it, and make `test_run_manifest.py:53` assert the status read from the loaded protocol. Keep `test_template_values_match_R10_R11_evaluation` and `test_training_runner.py:463 test_template_cv_block_equals_r41_configs` reading the live file (they stay true) |
| C-03 | HIGH | D-08 commits `experiments/benchmarks/tcga_resnet_pilot.json` with `schema: "bench-tcga-prepare/1.0"` | `experiments/tests/test_benchmark_json_hygiene.py::test_spike_results_have_valid_envelope` raises `AssertionError(f"{path.name}: unknown schema")` for any benchmark JSON whose `schema` is neither `spike-result/1.0` nor `estimates-ledger/1.0`. (`gpu_lease_live.json` avoids this by having no `schema` key.) The pilot payload does pass `spikelib.sanitize(..., forbid_internal_ids=True)` and `assert_committed_json_clean` (executed on `PHASE7_PILOT`) | 07-01 must extend that test to skip `bench-tcga-prepare/1.0` (and, for Phase 8, its schemas) in the same commit as the writer. `committed_artifact_shapes.py` says a schema change edits the fixture in the same commit |
| C-04 | HIGH (design) | D-28: `run_refit` "... one Phase 5 `run_training(...)`, and the `calibration` block goes into the contract" | `run_training` (`runner.py:192-347`) constructs `CheckpointContract(...)` without `calibration` and publishes it through `save_checkpoint` before returning; `training_meta` is `dict.update`-ed into `contract.training`, so it cannot carry `calibration` | Recommended: add an optional `calibration: Mapping[str, Any] | None = None` kwarg to `run_training` that is passed to `CheckpointContract(calibration=...)` (additive, one `save_checkpoint`, no orphan uncalibrated checkpoint, `validate()` already checks it). Fallback: train into a scratch `out_dir`, then `save_checkpoint(final_dir, dataclasses.replace(output.contract, calibration=..., weights_sha256=None), output.model)` and never register the scratch copy. Either way the card binds to the **final** `weights_sha256`. Decide explicitly; it touches the Phase 5-owned `runner.py` (the exit checklist only forbids `trainer.py`, `bag_dataset.py`, `paths.py`, `gpu_lease.py`) |
| C-05 | MED | D-17 `run_manifest.lease = {...}`, `inputs{...}`, `test_lock{...}`, `test_ids_absent` | Core keys are `_CORE_KEYS = frozenset({"schema","run_id","kind","status","created_at","finished_at","honesty_level","git","command","config","eval_protocol","data","split","models","encoders","seeds","hardware","software","gpu_lease","test_access","test_access_count","deviations"})` (`run_manifest.py:55-62`); `extra` keys that collide raise `RunManifestError`; `update_run_manifest` may change only non-core keys plus `status`/`finished_at` | Use `gpu_lease=session.summary()` (core) not `lease`; put the CV split reference in `split={...}` (as `train_mil.py` does); put `inputs`, `test_lock`, `test_ids_absent` in `extra=` (none collides) and set `test_ids_absent` later with `update_run_manifest`. `test_access_count` is derived from `test_access["test_access_count"]`. `data.source` must **not** be the label CSV file name (see C-07) |
| C-06 | MED | "Phase 5 (05-04, 05 D-04) creates `experiments/tests/conftest.py` with the autouse `_isolate_wsi_env`... 07-01 extends it" | The Phase 5 fixture is in **`experiments/conftest.py`** (docstring: "(07-01 adds ``WSI_PROCESSED_DIR`` and ``WSI_MODELS_DIR``) extend it in place"). `experiments/tests/conftest.py` is Phase 4's sys.path helper. The same fixture also exists at `src/ai/tests/conftest.py:190` and `src/backend/tests/conftest.py:104`. Today it sets `WSI_OLLAMA_HOST`, `WSI_JOBS_DIR`, `WSI_EVAL_LOCKS_DIR`, `WSI_SPLITS_DIR`, `WSI_EXPERIMENTS_RUNS_DIR` (= `tmp_path` itself) | Extend `experiments/conftest.py` (and mirror in the two other conftests so wsi_ai unit tests and backend tests are isolated too) |
| C-07 | MED | D-03(e): scan every JSON/JSONL/YAML/MD file in a run dir with the registry profile `assert_public_payload_clean` | That profile flags legitimate content (executed): any string ending in a name like `x.csv`/`.pt`/`.h5`/`.svs` (`PATH_LIKE` last alternative), and any string starting `data/` or `tcga_nsclc/`. Concretely it flags `"model_weights.pt"` (every `checkpoint.json` has `weights_file`), `tcga_nsclc_luad_lusc_v1.csv` (`contract.training.dataset.source` and `public_task_dict` basename), `run_manifest.command.argv` entries such as `data/raw/.../slides_qc.csv`, and prose like "joined with slides_qc.csv". `experiments/runs/...` and `../../data/...` are not flagged | Define the scan precisely: (i) test-id check = substring search for every test `slide_id` and test `patient_key` in **all** text files incl. checkpoints; (ii) barcode/UUID check = `scan_public_payload` filtered to kinds `TCGA_BARCODE`/`GDC_UUID` for `checkpoint/**`; (iii) the full registry profile only for run-level JSON/MD that Phase 7 writes, and keep file names, `data/...` argv values and `*.csv`/`*.pt` words out of REPORT.md, reports and `run_manifest.data`. Prefer defaults from `wsi_ai.runtime.paths` over data-path CLI flags so argv stays clean |
| C-08 | MED | D-30 `training_data{dataset, ..., n_patients{LUAD, LUSC}, n_slides, n_institutions, ...}` "built from `public_dataset_summary`" | `public_dataset_summary(task)` returns exactly `PUBLIC_SUMMARY_KEYS = ("name","source","gdc_data_release","dbgap_accession","counts","cohort_id","label_source","label_csv_sha256","selection_manifest_sha256","selection_config_fingerprint","synthetic","acknowledgement","attribution","gdc_citation","class_display_names")` (`tcga_nsclc.py:447-463`); counts live under `counts` (`patients`, `per_class`, `institutions{selected,test,dev}`, `test`, `dev`, `per_fold`) | The card builder maps `counts` -> `n_patients`/`n_slides`/`n_institutions`; keep `acknowledgement`/`attribution`/`gdc_citation` verbatim from the summary (they are in `PUBLIC_TEXT_FIELDS`, so URLs/DOIs pass `url_fields`) |
| C-09 | MED | D-20 `ci95`, `ci_method`, `ratio` for the corrected CI; Brier as headline | `MeanCI.to_dict()` keys are `mean, ci, confidence, correction_factor, n, reason` (`stats.py:253-274`); `BootstrapResult.to_dict()` keys are `value, ci95, ci_method, n_clusters, n_samples, undefined_resamples, reason` (`stats.py:45-70`); `brier_score` halves the two-class score by default (`scale_by_half=None`), i.e. the mean of `(p-y)²` in [0,1] | `cv_analysis` maps `MeanCI.ci` -> `ci95` and records `ratio`; state the Brier convention in REPORT.md and the card |
| C-10 | LOW | D-13 "refuses to overwrite (exit 3)"; D-03(c) `TestAccessRefused(reason_code="test_id_in_training_sets")` | `write_cv_split(path, split, dataset, *, extra=None, overwrite=False, sha256_sidecar=True) -> str` raises `FileExistsError` and writes `<name>.sha256` itself (`"{sha}  {path.name}\n"`); `TestAccessRefused.__init__(self, message, *, reason_code, access_count)` requires both keywords; the lock file knows only `first_access_requires_confirmation`, `new_test_access_requires_reason`, `reason_too_short`, so the guard code is a new value raised before the lock is touched | Map `FileExistsError` -> exit 3; do not write a second sidecar (reuse the format for `cohort_extractions_v1.json.sha256`); construct the exception with the lock's current `access_count()` |
| C-11 | LOW | Line numbers (`prepare_features.py:87-89`, `:127`, `:134-154`, `:156-168`, `:173`; `api.ts:278-291`, `:333-361`; `_result_fields` `:386-387`) | Now: required path args `:108-110`, `resolve_device` `:159` with the NOTE at `:160-161`, per-slide loop `:166-188`, summary `:194-209`, exit `:214`; `api.ts` `ModelInfo` `:285`, `InferenceResult` `:340`; `_result_fields` `:387`; `AnalysisPanel.tsx` anchors still match (`:238-255`, `:322-369`) | Anchor edits on symbols, not line numbers |
| C-12 | MED | D-06 says Phase 5 already wired `gpu_session` into `prepare_features.py` | True (`prepare_features.py:153-158`), but `train_mil.py::_preflight_features` (`:163-175`) calls `resolve_bags` **without** `extraction_ids`, and `train_mil.py` holds the reusable helpers (`CliError`, `_resolve`, `_training_settings`, `_encoder_entries`, `_build_selector`, `_lease_settings`) | `run_cv.py` preflight must pass `extraction_ids=ctx.extraction_ids`; import the helpers from `train_mil` (experiments dir is on `sys.path` for scripts and in `experiments/tests/conftest.py`) or move them to a shared experiments module; training headroom default is `DEFAULT_MIN_FREE_VRAM_GIB = 1.0` (`train_mil.py:100`), prepare uses 2.0 |
| C-13 | LOW | "ADR numbers: next free at landing" | Highest existing is ADR-35 (`docs/DECISIONS.md:1019`); ADR-25 stays reserved for Phase 14 | Phase 7's two ADRs are ADR-36 and ADR-37 unless another phase lands first |
| C-14 | MED | D-27/D-24 use `bias.py` helpers on `load_embeddings` | `FeatureCacheEntry.load_embeddings()` (`feature_store.py:133-137`) reads the whole `embeddings` dataset as float32 | Fine for mean-pooling 120 slides (≈5 GB total, one slide at a time) |

### Open Phase 5/6 review items that STATE.md says to close before the first real run

| Item | Where | Relevance to Phase 7 | Recommendation |
|------|-------|----------------------|----------------|
| 05 WR-05 | `runner.py:168-186` `_check_sets` compares slide ids only | `run_cv_unit` relies on `make_cv_split` for patient/site disjointness, but the seam itself would pass two slides of one patient | Add the patient-level check in `_check_sets` via `assert_partitions_disjoint(distinct, ctx.dataset, check_sites=False)` (Phase 5 owner fix) or in the wrapper before `run_training`; either way add a test with two slides of one patient |
| 05 WR-02 | `evaluate_bags` -> `classification_metrics` raises `ValueError("y_prob contains non-finite values (NaN/inf)...")` mid-training; `train_mil.py` maps it to exit 2 | A diverged lr arm in pilot G aborts the whole invocation, mislabelled as a config error | Catch it in `run_cv_unit`, record the unit as `failed: diverged`, keep going or stop cleanly with a distinct code; `--resume` then skips completed units |
| 05 WR-01 | `run_manifest._scrub_arg` handles only `--flag=/abs` (`run_manifest.py:192-199`); a bare `~/x` argv crashes the manifest write after training | Low for scripted runs, high cost if it hits after a 2 h CV | Use relative or absolute paths in argv, never `~`; or fix `_scrub_arg` |
| 05 WR-03 | held-out access recorded before the evaluation runs (`train_mil.py:413-420`) | Phase 7 never evaluates test (locked); `train_mil.py` gets the D-03(d) guard | Not a Phase 7 task; do not regress |
| 06 WR-02/03 | privacy scanner misses `label:/abs/path`, `..`-relative paths, and ignores `MappingProxyType`, `set`, `frozenset`, `bytes`, numpy scalars | Phase 7 passes exception text and report dicts through `wsi_ai.privacy` | Scan the **JSON round-tripped** object (`json.loads(json.dumps(obj))`) so unsupported containers cannot hide; make `cohort_batch.redact_error` token-based (replace any whitespace-delimited token containing `/` or `\`, plus barcode/UUID/file-name matches) instead of relying on the scanner |
| 06 WR-08 | slide registry logs a stat error with the file name | The backend log could print a TCGA file name during the UI check | Run the app check with a clean log; do not paste backend logs |

## Verified Interface Ledger

Every row was opened with `Read` this session. "Drift" is relative to the CONTEXT call sites; "none" means CONTEXT is correct.

### Phase 5 (`wsi_ai`)

| Symbol | Location | Verbatim signature or value | Drift |
|--------|----------|-----------------------------|-------|
| `CVConfig` | `tasks/splits.py:238-256` | `n_folds: int = 5`, `n_repeats: int = 3`, `grouping: str = "patient"`, `test_strategy: str = "predefined"`, `test_fraction: float = 0.2`, `fold_columns: tuple[str \| None, ...] \| None = None`, `inner_val_fraction: float = 0.15`, `seed: int = 1337`, `on_missing_class: str = "fail"`, `fold_class_balance_tolerance: int \| None = None`, `fold_size_tolerance: float \| None = None` | none (two extra fields exist: `test_fraction`, `on_missing_class`) |
| `SITE_CV_5X3` | `splits.py:397-406` | `CVConfig(grouping="site", n_folds=5, n_repeats=3, fold_columns=("fold", None, None), inner_val_fraction=0.15, seed=1337, fold_class_balance_tolerance=2, fold_size_tolerance=0.25)` | none |
| `PATIENT_SENSITIVITY_CV_5X3` | `splits.py:407-409` | `dataclasses.replace(SITE_CV_5X3, grouping="patient", test_strategy="predefined", fold_columns=None)` | none |
| `CVConfig.from_protocol_cv` | `splits.py:317-376` | `(cls, cv_block: Mapping[str, Any], *, sensitivity: bool = False) -> CVConfig`; `_PROTOCOL_CV_KEYS = ("grouping","n_folds","n_repeats","test_strategy","fold_columns","seed","fold_class_balance_tolerance","fold_size_tolerance")`, `_PROTOCOL_DOC_KEYS = ("inner_split", "unit_seed_rule", "refit", "sensitivity")`, `_SEED_RULE = "seed+100*r+k"` | **C-01** |
| `make_cv_split` | `splits.py:994-1047` | `(dataset: LabeledDataset, config: CVConfig) -> CrossValidationSplit`; runs `assert_cv_leakage_free` and `_check_quality` (raises `CVSplitError`) | none |
| `CVFold` / `RefitSplit` / `OuterFold` | `splits.py:412-434` | `CVFold(repeat, fold, unit_seed, fold_source, train, inner_val, val)` (tuples of slide ids; `fold_source` is `"column:<name>"` or `"assigned"`); `RefitSplit(seed, train, inner_val)` | none; `CVUnitSpec` maps `train_ids=f.train`, `inner_val_ids=f.inner_val`, `outer_val_ids=f.val` |
| `test_set_sha256` | `splits.py:437-439` | `hashlib.sha256("\n".join(sorted(slide_ids)).encode("utf-8")).hexdigest()`; also property `CrossValidationSplit.test_set_sha256` | none |
| `cv_split_canonical_bytes` | `splits.py:1203-1213` | `(split, dataset, *, extra=None) -> bytes`; `json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=True, allow_nan=False)` + `"\n"`, ASCII; scans for raw patient ids first | none |
| `write_cv_split` | `splits.py:1229-1249` | `(path, split, dataset, *, extra=None, overwrite=False, sha256_sidecar=True) -> str` | **C-10** |
| `load_cv_split` | `splits.py:1257-1331` | `(path, dataset) -> CrossValidationSplit`; verifies `dataset_sha256`, re-derives test ids and `slide_ids_sha256`, rebuilds folds and re-runs `assert_cv_leakage_free`. A changed label CSV therefore makes every frozen split invalid | none |
| Real-cohort result | executed | `make_cv_split(ds, SITE_CV_5X3)`: 15 folds, test 30, 0 warnings; repeat 0 `fold_source` `column:fold`, repeats 1-2 `assigned`; every val fold 24 slides = 12 LUAD + 12 LUSC in all 3 repeats; inner_val 14 per unit; refit train 102 / inner 18; byte output identical on a second call; `PATIENT_SENSITIVITY_CV_5X3` also OK with the **same test set hash** | confirms R-41 shape |
| `TestLock` | `evaluation/test_lock.py:100-126` | `self.path = base / task_id / f"{test_set_sha256}.json"`; `TestLock.from_cv_split_dict(cv_split: Mapping, *, root=None)`; `access_count() -> int`; `acquire(subject, *, subject_kind, run_id, honesty_level, protocol_sha256=None, new_access=False, reason=None, confirm_first_access=False)`; CLI `python -m wsi_ai.evaluation.test_lock status --cv-split PATH` | none (XR-01 holds) |
| `TrainingContext` | `training/runner.py:73-89` | frozen dataclass: `task, dataset, processed_dir, selectors, training_config, architecture="abmil", model_overrides=<factory MappingProxyType>, provenance=PROVENANCE_TRAINED, model_version="1.0.0", extraction_ids: Mapping[str,str] \| None = None, missing_features="error", encoder_roles=None` | none (XR-03 holds; `extraction_ids` is `slide_id -> extraction_id`) |
| `run_training` | `runner.py:192-204` | `(ctx, *, train_ids, val_ids, eval_sets, out_dir, model_id, seed=None, learning_rate=None, training_meta=None, log=print) -> TrainingRunOutput`; saves to `Path(out_dir) / "checkpoint" / model_id` | **C-04** (no calibration input) |
| `TrainingRunOutput` | `runner.py:92-103` | `checkpoint_dir, contract, model, report, predictions, metrics, history, best_epoch, stopped_early, epoch_seconds` | none |
| Prediction rows | `training/trainer.py:333-342` | keys `slide_id, true_index, true_label, predicted_index, predicted_label, logits, probabilities, patch_count`; history keys include `lr`, `load_seconds`, `epoch_seconds` (`trainer.py:248-264`) | none |
| `resolve_bags` | `training/bag_dataset.py:146-153` | `(processed_dir, dataset, slide_ids, selectors, *, extraction_ids=None) -> (bags, missing, notes)`; a pin filters candidates to that `extraction_id`; a missing pinned cache is `missing` | none |
| `load_training_defaults` / `merge_training_config` | `runner.py:353`, `:373` | `(path) -> dict`; `(defaults, overrides) -> (training, model)`; `required_overrides` forces `training.learning_rate` | none |
| `gpu_session` | `runtime/gpu_session.py:101-116` | `@contextmanager gpu_session(*, device, mode="auto", holder_kind, holder_id, purpose, wait_s=..., ollama_host=None, min_free_bytes=..., lock_path=None, job_type=None, on_wait=None, on_stage=None)` yields `GpuSession` (`.lease`, `.summary()`); `GPU_BUSY_EXIT_CODE = 5` (`:49`); `validate_lease_mode(mode, device)`; `add_gpu_lease_arguments(parser, *, default_min_free_gib=2.0)` | the lease object is `session.lease`, not a `ctx` field; CVContext.lease receives it |
| `GpuLease` | `runtime/gpu_lease.py:133-250` | `GpuLease(lock_path=None, *, holder_kind, holder_id, purpose, job_type=None)`; `holder_kind` must be `"job"` or `"cli"`; `acquire(timeout_s=0.0, *, poll_s, on_wait)`; `held`; `update_holder(*, progress=None)`; staticmethod `read_holder(lock_path=None)` (never probes the flock) | none |
| `lease_required` | `gpu_lease.py:469-492` | `(device, mode="auto", *, cuda_available: bool \| Callable[[], bool]) -> bool`; `off` with a non-cpu device raises `GpuLeaseConfigError` | none |
| Paths | `runtime/paths.py` | `repo_root`, `data_root`, `raw_data_dir` (env `WSI_DATA_DIR`), `processed_dir`, `models_dir`, `encoder_weights_dir`, `jobs_dir`, `gpu_lock_path`, `eval_locks_dir`, `splits_dir`, `experiments_runs_dir`, `experiments_configs_dir`, `eval_protocol_path`, `assert_run_dir_allowed`, `resolve_run_dir(ref, *, must_exist=True)` (direct child only), `relative_to_repo`, `assert_no_absolute_paths`, `resolved_paths_summary(**paths)`, `RUN_ID_PATTERN = ^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$` | none (`data_dir()` does not exist; R-42 rename confirmed) |
| `write_run_manifest` | `evaluation/run_manifest.py:223-241` | `(run_dir, *, run_id, kind, honesty_level, config_path=None, config_sha256=None, data, split=None, models=(), encoders=(), seeds=None, gpu_lease=None, test_access=None, deviations=(), extra=None, status="completed") -> Path`; `HONESTY_LEVELS = ("IMPLEMENTED", "SYNTHETIC-TESTED", "REAL-VERIFIED", "TRAINED-ON-REAL", "BLOCKED")`; `make_run_id(kind, config_sha256)` -> `YYYYMMDD-HHMM_<kind>_<sha8>` with `kind` matching `^[a-z][a-z0-9_]{0,31}$` | **C-05**; note `kind` cannot contain `-`, so `pilotg-v0`/`cv-v0` from D-17 cannot be `kind` (use `pilot_g_v0`/`cv_v0`) or build the run id by hand |
| Protocol | `evaluation/protocol.py` | `load_protocol(path=None, *, require_frozen=True)`, `protocol_file_sha256(path=None)`, `validate_protocol(data, *, require_frozen)`, `ProtocolError(problems)`; `REQUIRED_KEYS = ("schema","protocol_version","status","primary_metric","hypotheses","alpha","multiplicity","ci","bootstrap","ece_bins","calibration","deployed_variant","cv","test","amendments")`; frozen additionally needs non-null `task_id`, `cohort_id` and a 64-hex `label_csv_sha256`. `check_amendment` / `record_pilot_g` do **not** exist yet (Phase 7 adds them) | **C-01**, **C-02** |
| Stats | `evaluation/stats.py` | `cluster_bootstrap(statistic, clusters, *, strata=None, n_boot=10000, seed=1337, confidence=0.95) -> BootstrapResult` (`:133`); `corrected_cv_mean_ci(values, test_train_ratio, *, confidence=0.95) -> MeanCI` (`:325`); `monte_carlo_p_value(observed, null_values, *, alternative="greater") -> (p \| None, reason)` (`:475`) | **C-09** |
| Uncertainty | `evaluation/uncertainty.py` | `wilson_interval(successes, n, *, confidence=0.95) -> ((lo, hi) \| None, reason)`; `patient_cluster_bootstrap(metric_fn, y_true, y_score, patient_keys, *, n_boot=10000, seed=1337, confidence=0.95, stratify_by_label=True) -> BootstrapResult` | CONTEXT's "cluster key = patient_key, class-stratified" = this function |
| Calibration | `evaluation/calibration.py` | `fit_temperature(logits, y_true, *, log_t_bounds=(-3.0, 3.0), xatol=1e-6) -> TemperatureFit(temperature, log_t, nll_before, nll_after, n, converged, at_bound, method, reason)`; `apply_temperature(logits, temperature)`; `calibration_summary(y_true, y_prob, *, equal_mass_bins=5, equal_width_bins=10)` keys `brier, nll, ece_em5, ece_ew10, reliability_em5, reliability_ew10, n, reason`; `expected_calibration_error(y_true, y_prob, *, n_bins, strategy)` | none; check `at_bound` and report it |
| Metrics | `evaluation/metrics.py` | `classification_metrics(y_true, y_prob, class_names)` (raises `ValueError` on non-finite probabilities), `binary_auroc(y_binary, scores) -> (value \| None, reason)`, `balanced_accuracy(y_true, y_pred, num_classes)`, `average_precision`, `brier_score`, `negative_log_likelihood`, `nll_from_logits(y_true, logits, temperature=1.0)` | none |
| Contract 1.1 | `models/checkpoint.py` | `CHECKPOINT_FORMAT_VERSION = "1.1"`, `SUPPORTED_ARCHITECTURES = ("abmil",)`, `CALIBRATION_METHODS = ("temperature",)`, `MAX_CALIBRATION_TEMPERATURE = 1000.0`; `_validate_calibration` needs `method == "temperature"`, a finite `0 < temperature <= 1000`, a non-empty `fitted_on` that does not contain `"test"`; `training.cv` needs `cv_split_sha256` as 64 lower-case hex; `save_checkpoint(directory, contract, model)` sets `weights_sha256` and publishes atomically; `CheckpointContract.summary()` includes `"calibrated": self.calibration is not None` (`:274`) | the internal `calibrated` key must never be forwarded to the API or `result.json` (R-30): `AnalysisService.list_models` builds `ModelInfo` from named keys, so it does not leak it today |
| Privacy | `privacy.py` | patterns `TCGA_BARCODE`, `GDC_UUID`, `INTERNAL_ID = (?:slide\|inf\|job\|ext\|feat)_[0-9a-f]{16}`, `PATH_LIKE`, `PATIENT_KEY = pat_[0-9a-f]{16}`; `scan_public_payload(obj, *, url_fields=(), forbid_internal_ids=False)`, `assert_public_payload_clean(...)`, `artifact_ref(name, sha256) -> {"artifact","sha256"}`, `scan_committed_json(obj)`, `assert_committed_json_clean(obj)`; `PrivacyLeakError` messages carry `pointer:kind` only | **C-07**; WR-02/03 caveats above |
| Fixtures | `src/ai/tests/fixtures/committed_artifact_shapes.py` | `PHASE7_PILOT` (schema `bench-tcga-prepare/1.0`; `rows` is a **dict keyed `pilot_01..pilot_10`**; keys `schema, honesty_level, measured_at, host, gpu_idle_snapshot, software, patch_config, rows, aggregate, num_workers_trial, adopted_num_workers, replaces_estimates, sources`) and `PHASE7_COHORT_EXTRACTIONS` (keys `schema, task_id, cohort_id, dataset_sha256, label_csv_sha256, encoder_id, patch_config, tissue_config_key, prepare_report_sha256, slides[{slide_id, partition, extraction_id, patch_count, feature_id}]`) | note `measured_at`, `host`, `gpu_idle_snapshot` are required by the fixture's key tree; D-08's prose does not list them |
| Feature cache layout | `features/feature_store.py:52-53` | `FEATURES_H5 = "features.h5"`, `FEATURE_MANIFEST = "feature_manifest.json"`; layout `data/processed/<slide_id>/<extraction_id>/{patches.h5, patch_manifest.json}` and `data/processed/<slide_id>/features/<feat_id>/{feature_manifest.json, features.h5}`; manifest `runtime` holds `patches_per_second`, `main_process_wait_for_data_seconds`, `runtime_seconds`, `peak_gpu_memory_allocated_bytes`, `process_peak_rss_bytes` (`extractor.py:191-211`) | `process_peak_rss_bytes` is `ru_maxrss` of the process, so it is a **running maximum across slides** in one invocation; only the GPU peak is reset per slide |

### Phase 4 / Phase 6

| Symbol | Location | Value | Drift |
|--------|----------|-------|-------|
| `PatchExtractionConfig.mpp_tolerance` | `imaging/patch_extraction.py:96`, `DEFAULT_MPP_TOLERANCE = 0.05`, `MAX_MPP_TOLERANCE = 0.10` | exists; errors `MppOutOfToleranceError`, `PatchCountLimitError` | `prepare_features.py` does not expose `--mpp-tolerance` yet, so 07-01 adds it (default 0.05) |
| `PATCH_DEFINITION` | `datasets/tcga_nsclc.py:225-232` | `target_mpp=0.5, patch_px=256, mpp_tolerance=0.05, min_tissue_fraction=0.1, max_patch_count=100_000, thumbnail_max_dimension=1024`; `TissueDetectionConfig.thumbnail_max_dimension: int = 1024` | the prepare run should assert its config equals this (the module says "asserted by Phase 7") |
| `PREPARE_FAILURE_REASONS` | `tcga_nsclc.py:326-334` | `{"slide_unreadable": Reason.X_QC_OPEN, "no_mpp": Reason.X_QC_NO_MPP, "mpp_out_of_tolerance": Reason.X_QC_MPP_RANGE, "candidate_cap_reached": Reason.X_QC_GRID_CAP, "too_few_patches": Reason.X_QC_TISSUE}`; `NOT_REPLACEABLE_PREPARE_CODES = frozenset({"slide_id_mismatch","cuda_out_of_memory","feature_cache_error","internal_error","manifest_error","slide_missing"})` (`:336-340`) | none; `REPLACEABLE_CODES` = the five keys |
| `qc_slides.py add-failure` | `experiments/datasets/tcga_nsclc/qc_slides.py:19,432-442` | `(--slide-id ID \| --gdc-file-id ID \| --patient-key KEY) (--reason X_QC_* \| --prepare-code CODE) --source {manual,prepare} [--detail TEXT]`; `run --only-new`, `draw --qc-failures`, `download.py fetch` all exist | none |
| `public_dataset_summary(task)` | `tcga_nsclc.py:480-504` | see C-08 | **C-08** |
| Label CSV header | `data/raw/tcga_nsclc/labels/tcga_nsclc_luad_lusc_v1.csv` line 1 | `slide_id,slide_ref,patient_id,class_label,split,fold,site_id,tss_code,gdc_file_id,gdc_case_id,md5sum,file_size,sample_submitter_id,slide_submitter_id,project_id,primary_diagnosis,morphology_icdo3,gdc_data_release,selection_version,mag_class,compression,annotation_flags` | none; `mag_class`/`compression`/`annotation_flags` land in `LabeledSample.extra`. **The label CSV holds barcodes and file names, so no Phase 7 output may copy rows from it** |
| `slides_qc.csv` header | `data/raw/tcga_nsclc/qc/slides_qc.csv` line 1 | `patient_id,slide_id,gdc_file_id,class_label,site_id,split,fold,md5_verified,open_ok,vendor,level_count,level0_width,level0_height,mpp_x,mpp_y,objective_power,app_mag,mag_class,appmag_mpp_mismatch,header_mpp_delta,scanner_id,scan_year,compression,mirax_converted,tissue_fraction,est_tissue_patches,grid_candidates,qc_status,qc_reason,qc_detail` | superset of D-43's locked columns |

### Backend / frontend / existing tests

| Item | State | Note |
|------|-------|------|
| `ModelInfo` (`schemas/analysis.py:60-72`), `InferenceResult` (`:134-161`), `list_models` (`analysis_service.py:119-137`), `_result_fields` (`:387`) | Phase 3 shape; no `calibrat*` string anywhere in backend, frontend or `wsi_ai/inference` | additive edits only |
| `INFERENCE_PIPELINE_VERSION = "1.0.0"` | `inference/results.py:25` | stays untouched (Phase 9 bumps once) |
| Existing tests to keep green | `test_train_mil_contracts.py` (the Phase 5 CLI tests, incl. `locked_not_evaluated` on real provenance), `test_experiment_scripts.py` (synthetic fixture: no `split` column, stratified split, so the D-03(d) guard stays inactive), `test_phase3_real_svs.py` (empty tmp models dir, expects "model unavailable") | registering V0 into the real `data/models/checkpoints` changes none of them (tests use tmp dirs) |
| Reusable test helpers | `src/ai/tests/test_training_runner.py`: `build_world`, `write_cache`, `make_ctx`, `quick_cfg`, `selector`; its `test_consumer_context_subclass_runs_through_run_training` already proves a CVContext-shaped subclass with pins and `model_config` alias; `test_cv_splits.py::_site_rows`/`_write_dataset`/`_load`; `experiments/tests/test_train_mil_contracts.py::test_gpu_busy_exit_5` holds a real `GpuLease` in-process and runs the CLI with `--gpu-lease on --lease-wait-s 0.3` (no GPU needed) | share helpers rather than re-implementing; the experiments conftest already puts `src/ai/tests` on `sys.path` |

## Cross-AI review reconciliation: does it hold?

| Finding | CONTEXT/R-41 claim | Verdict against shipped code | Evidence |
|---------|--------------------|------------------------------|----------|
| XR-01 lock key | Lock keyed by `test.slide_ids_sha256`; `cv_split_sha256` provenance only | **Holds.** `TestLock.path = base / task_id / f"{test_set_sha256}.json"`; `from_cv_split_dict` verifies `slide_ids_sha256` against `slide_ids`; read-only `access_count()` and `status --cv-split` exist; PATIENT sensitivity split yields the same test hash (executed) | `evaluation/test_lock.py:111,113-126,134,254-290` |
| XR-02 one call, Phase 5 I/O | one `make_cv_split(full_dataset, SITE_CV_5X3)`; `write_cv_split`/`load_cv_split`/`cv_split_canonical_bytes`; extensions under `extra` | **Holds**, and the real cohort passes it today. **But** the D-11 protocol literal that feeds `CVConfig.from_protocol_cv` does not (C-01) | `splits.py:317-406,994-1047,1203-1331`; executed dry run |
| XR-03 runner | `CVContext(TrainingContext)`, `model_config` alias, units through `run_training` | **Holds.** Frozen dataclass designed for subclassing; `run_training` reads `ctx.model_overrides` only; Phase 5's own test proves a CVContext-shaped subclass, pins and logits/history keys. Gap: no calibration input (C-04) | `runner.py:12-15,73-89`; `test_training_runner.py:334-388` |
| XR-09 committed JSON | role labels + aggregates + `artifact_ref`; `assert_committed_json_clean` | **Holds** for the scanner and the fixture shape (both pass, executed). **New conflict:** the schema name fails an existing envelope test (C-03) | `privacy.py:236-289`; `test_benchmark_json_hygiene.py` |
| XR-12 exit codes | 5 = `gpu_busy`, 6 = missing/misaligned features | **Holds.** `GPU_BUSY_EXIT_CODE = 5` (`gpu_session.py:49`), `EXIT_MISSING_FEATURES = 6` (`train_mil.py:98`), DEV_GUIDE already carries the shared table for 0/2/3/4/5/6; Phase 7 must add rows 1, 7, 8 there | `docs/DEV_GUIDE.md:137-146` |
| XR-11 formatter | exact-binary `ROUND_HALF_UP` rule; ICU traps | **Holds as specified.** Re-executed: Python `Decimal(v)*100` quantised to `0.1` gives 87.4, 100.0, 0.0, 87.5, 100.0, 0.0, 5.0, 0.1, 0.2, 67.8, 87.5, 99.9 for the table's inputs; Node 24.18.0 / ICU 78.3 `Intl.NumberFormat` gives 0.6785 -> `67.9%` and 0.8755 -> `87.6%` (traps), float `(0.0015*100).toFixed(1)` gives `0.1`; `Decimal(-0.0)*100` quantises to `-0.0`, so the `-0 -> "0.0%"` normalisation is required | executed |

## Architecture Patterns

### System Architecture Diagram

```
 data/raw/tcga_nsclc/{labels,qc}/*.csv ──> load_labeled_dataset(data_dir=None, require_files=False)
        │                                       │
        │   (slides on disk, 150)               ├─ per-slide pre-checks: exists? compute_slide_id==slide_id? MPP?
        ▼                                       ▼
 prepare_features.py ──gpu_session(lease → Ollama unload → headroom → resolve_device)──> prepare_manifest ──> extract_features
   --partition/--pilot/--min-patches 50          │                          (Phase 2 manifest)      (resnet cache, row i == manifest row i)
        │                                        └─ failure codes ──> REPLACEABLE? ──yes──> qc_slides.py add-failure → Phase 6 loop → (CSV sha changes → rerun, cache hits)
        ▼                                                                   └─no──> fix + rerun
 prepare_report.json (git-ignored, registry profile) ──> cohort_extractions_v1.json(+.sha256)   ──> tcga_resnet_pilot.json (committed, roles only)
        │
        ▼  (user: freeze + commit eval_protocol.yaml v1, then the split)
 freeze_cv_split.py ── ONE make_cv_split(full_dataset, SITE_CV_5X3) ── write_cv_split(extra=pins, cohort ids) ──> data/splits/<task>/cv_split_v1.json(+.sha256)
        │                                                                    (test.slide_ids_sha256 = TestLock key; file sha = provenance only)
        ▼  (user: commit tcga_nsclc_v0_cv.yaml with the split sha)
 run_cv.py --pilot-g ──gpu_session once──> run_cv_unit × 10 ──> pilot_g.json ──> --record-pilot-g ──> eval_protocol v2 + shared_hparams.yaml (user commits)
 run_cv.py            ──gpu_session once──> run_cv_unit × 15 (train ids / inner val / outer val; test ids refused) ──> OOF jsonl, per-unit report + kept fold checkpoints
        │                                          each unit = TestAccessRefused guard → run_training(ctx, …) → OOF rows (patient_key, logits)
        ▼
 analyze_cv.py (CPU) ──> cv/summary.json (corrected CI, pooled bootstrap) · calibration/{temperature,oof_reliability}.json (fit on pooled OOF, cross-fit)
        │                  bias/{site_probe,scanner_probe,confounder_baselines,strata}.json · REPORT.md
        │                  run-dir scan (test ids absent; barcode/UUID) → run_manifest.test_ids_absent
        ▼
 refit_model.py ──gpu_session──> run_refit (train=split.refit.train, early stop on split.refit.inner_val, T from temperature.json) ──> contract 1.1 + calibration
        ▼
 register_model.py (--cv-run --refit-run) ──> model_card.json bound to weights_sha256 ──> data/models/checkpoints/<model_id>/
        ▼
 backend list_models ← load_model_card · inference pipeline adds calibration + calibrated_class_probabilities · model_confidence()/format_confidence_percent()
        ▼
 AnalysisPanel: calibrated tag, "Model confidence (not severity)", model-card line, "Held-out test: not yet evaluated" ── dev slide only (D-04)
```

### Recommended Project Structure (new files; paths from CONTEXT, nothing else added)

```
src/ai/wsi_ai/
├── datasets/cohort_batch.py        # torch-free: select_pilot, classify_failure, REPLACEABLE_CODES, redact_error, summarize_runtime, assert_public_json, write_cohort_extractions
├── tasks/cv_freeze.py              # build_frozen_split / verify_frozen_split (no json.dump in this file)
├── evaluation/{cv_analysis,bias}.py
├── evaluation/protocol.py          # + check_amendment, record_pilot_g (file exists; extend)
├── training/runner.py              # + CVContext, CVUnitSpec, CVUnitResult, run_cv_unit, run_refit (+ optional calibration kwarg, C-04)
├── models/model_card.py            # torch-free
└── inference/{pipeline,predictor,results}.py   # + calibrated fields, model_confidence, format_confidence_percent
experiments/
├── {freeze_cv_split,run_cv,analyze_cv,refit_model}.py ; prepare_features.py, register_model.py, train_mil.py (guard) modified
├── configs/{tcga_nsclc_v0_cv.yaml, tcga_nsclc_shared_hparams.yaml (written by --record-pilot-g)} ; eval_protocol.yaml (v1, v2)
└── benchmarks/tcga_resnet_pilot.json (committed)
src/ai/tests/fixtures/{eval_protocol_template.yaml (C-02), confidence_format_cases.json}
```

### Pattern 1: One split call, Phase 5 I/O only
**What:** `build_frozen_split` makes exactly one `make_cv_split(full_dataset, CVConfig.from_protocol_cv(protocol["cv"]))`, then `write_cv_split(path, split, full_dataset, extra={...})`; verification re-builds and byte-compares `cv_split_canonical_bytes`.
**Example (all names verified above):**
```python
# Source: src/ai/wsi_ai/tasks/splits.py (read this session)
from wsi_ai.tasks.splits import (CVConfig, SITE_CV_5X3, make_cv_split, write_cv_split,
                                  load_cv_split, cv_split_canonical_bytes)
cfg = CVConfig.from_protocol_cv(protocol["cv"])           # == SITE_CV_5X3 for the real cohort
assert cfg == SITE_CV_5X3
split = make_cv_split(full_dataset, cfg)                  # includes the split == "test" rows
sha = write_cv_split(out, split, full_dataset, extra=extra)   # FileExistsError -> exit 3; writes <out>.sha256 itself
assert (out.read_bytes() == cv_split_canonical_bytes(make_cv_split(full_dataset, cfg), full_dataset, extra=extra))
```

### Pattern 2: Read the lock key without ever acquiring it
```python
# Source: src/ai/wsi_ai/evaluation/test_lock.py:113-126,134
import json
from wsi_ai.evaluation.test_lock import TestLock
lock = TestLock.from_cv_split_dict(json.loads(split_path.read_text()))   # verifies slide_ids_sha256
count = lock.access_count()          # 0 until Phase 16
# lock.path == <eval_locks_dir()>/<task_id>/<test.slide_ids_sha256>.json
```

### Pattern 3: One lease per invocation; units never acquire
```python
# Source: src/ai/wsi_ai/runtime/gpu_session.py:101-155
from wsi_ai.runtime.gpu_session import gpu_session, GPU_BUSY_EXIT_CODE
from wsi_ai.runtime.gpu_lease import GpuBusyError
try:
    with gpu_session(device="cuda", mode="auto", holder_kind="cli", holder_id=f"run_cv:{os.getpid()}",
                     purpose="cv_training", wait_s=1800.0, min_free_bytes=1024**3) as session:
        ctx = dataclasses.replace(ctx, lease=session.lease)       # None only for cpu
        for i, unit in enumerate(units, 1):
            run_cv_unit(unit, ctx)
            if session.lease is not None:
                session.lease.update_holder(progress={"done": i, "total": len(units)})
except GpuBusyError as exc:
    print(json.dumps({"error": "gpu_busy", "reason": exc.reason, "message": str(exc)}), file=sys.stderr)
    return GPU_BUSY_EXIT_CODE        # never a CPU fallback
```

### Pattern 4: Cross-fitted temperature (analysis side)
Fit `fit_temperature(logits_pooled, y_pooled)` over all 3 repeats (360 rows); report `at_bound`; "after" metrics use, per repeat and fold, the T fitted on the other four folds of that repeat and `apply_temperature`; also report in-sample "after" labelled "in-sample for T". All math already exists in `evaluation.calibration`; `cv_analysis` only orchestrates.

### Pattern 5: Registry-profile scan of a JSON-able object
```python
# Source: src/ai/wsi_ai/privacy.py:215-224; 06-REVIEW WR-03 (scanner ignores sets/bytes/mappingproxy)
import json
from wsi_ai.privacy import assert_public_payload_clean
assert_public_payload_clean(json.loads(json.dumps(report)))     # round-trip first, so nothing escapes the walker
```

### Anti-Patterns to Avoid
- **A second serialiser or per-repeat `make_cv_split` calls** for the split (XR-02). `grep -n "json.dump" src/ai/wsi_ai/tasks/cv_freeze.py` must be empty.
- **Copying `cv_split_v1.json`, label-CSV rows or `slide_ref` values into a run dir or a committed file** (barcodes and test ids).
- **Reading calibrated-ness from anywhere but `model_confidence()`**, or adding a `calibrated` key to `result.json`, the schema or the TS types (R-30).
- **Evaluating or resolving test ids** in any Phase 7 path; `train_mil.py` must exit 4 on a cohort or `split == "test"` rows by default.
- **Opening CUDA before the lease** (`resolve_device` initialises CUDA; `train_mil` calls it inside `train_mil()`, so the `gpu_session` must already be active).
- **Reporting the pilot-G numbers or the synthetic REPORT as performance** (D-01 wording rules).

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Split generation/serialisation | own folds, own JSON writer | `make_cv_split`, `write_cv_split`, `load_cv_split`, `cv_split_canonical_bytes` | One call, canonical bytes, leakage checks, sidecar |
| Held-out lock | own counter file | `TestLock.from_cv_split_dict(...)` (read) | Key is `test.slide_ids_sha256`; Phase 16 acquires |
| Training loop | CV-specific trainer | `run_training` via `run_cv_unit` | Scheduler, logits, pins, 1.1 contract already there |
| GPU arbitration | own flock | `gpu_session` / `GpuLease` | Order lease -> Ollama unload -> headroom -> CUDA; exit 5 |
| Corrected CI, bootstrap, p-values | local formulas | `corrected_cv_mean_ci`, `cluster_bootstrap`/`patient_cluster_bootstrap`, `wilson_interval`, `monte_carlo_p_value` | R-36: statistics exist once; add missing generic helpers inside `evaluation.stats` |
| Temperature, ECE, Brier | local calibration code | `fit_temperature`, `apply_temperature`, `calibration_summary` | Bounds, `at_bound`, convention fixed |
| Run manifest, run-dir confinement | ad-hoc JSON | `write_run_manifest`, `update_run_manifest`, `resolve_run_dir`, `assert_run_dir_allowed`, `relative_to_repo` | Absolute-path guard, protocol sha, git state |
| Leak scanning | regexes in Phase 7 | `wsi_ai.privacy` (three calls only) | One pattern set, hashed by Phase 13 |
| Public cohort facts | re-typing counts/acknowledgement | `public_dataset_summary`, `TCGA_ACKNOWLEDGEMENT`, `GDC_CITATION` | Allowlist projection, single source |
| Percent text | `f"{x:.1%}"`, `toFixed`, raw `Intl` | `format_confidence_percent` (new, D-37) | ICU and float traps verified above |
| Multinomial logistic regression for probes | scikit-learn | SciPy `optimize.minimize(method="L-BFGS-B")` | sklearn is absent and may not be installed |

**Key insight:** every hard part (split correctness, lock semantics, lease order, statistics) is already implemented and tested in Phase 5; Phase 7's risk is not algorithms but **drift between documents and code, privacy scanner edge cases, and the human gating around real runs**.

## Common Pitfalls

### Pitfall 1: The first `write_run_manifest` fails because the protocol file is invalid
**What goes wrong:** `RunManifestError("the evaluation protocol file is missing or invalid")` after training finished.
**Why:** it validates the repo protocol with `require_frozen=False` on every write (`run_manifest.py:250-255`); a v1 built from the D-11 literal lacks `schema` and has an invalid `cv` block for `from_protocol_cv`.
**How to avoid:** build v1 from the shipped template; add a unit test that `load_protocol(path)` and `CVConfig.from_protocol_cv(...)` accept the committed file; run `run_cv.py --check-protocol` in preflight.
**Warning signs:** `schema: missing` in `validate_protocol` output.

### Pitfall 2: Freezing the protocol turns Phase 5 tests red
See C-02. Do the decoupling **before** the user commits v1, otherwise the working tree is red while the pre-registration commit is being made.

### Pitfall 3: Committing the pilot JSON turns an unrelated hygiene test red
See C-03. Also remember that the global guard scans every `experiments/benchmarks/*.json` for `INTERNAL_ID`, paths, barcodes and UUIDs, so a leftover `slide_...` anywhere fails it.

### Pitfall 4: Scanner false positives on legitimate artifact text
See C-07. Typical offenders: `model_weights.pt`, `*.csv` names, `data/...` argv values. Run the scan against a synthetic run dir in a test so the rule is proven before the real run.

### Pitfall 5: Replacing a failed slide silently invalidates everything downstream
A replacement changes the label CSV, so `label_csv_sha256`, `cohort_id` and `dataset_sha256` change; `load_cv_split` then refuses the frozen split (`dataset_sha256` mismatch) and `cohort_extractions_v1.json` is stale. D-07 already requires the full prepare re-run before the freeze; add a preflight check that the protocol's `label_csv_sha256` equals the task YAML's. With QC at 150/150 pass and `est_tissue_patches` min 663, replacements are unlikely, but not impossible (OpenSlide errors, OOM).

### Pitfall 6: Read-bound extraction and a tight RAM budget
Reads dominate; 4+ workers help, but each worker holds an OpenSlide handle and a patch queue while 8.5 GiB are available and swap is 3.1/4 GiB used. Respect the 3 GiB RSS adoption rule; remember `process_peak_rss_bytes` is cumulative across slides, so compare a worker trial in a fresh process.

### Pitfall 7: A diverged learning-rate arm aborts the whole invocation
See the WR-02 row. Pilot G's 5e-4 arm is the likeliest candidate. Make the failure per-unit and resumable.

### Pitfall 8: Inner early-stopping split is patient-grouped, not site-grouped
`_stratified_holdout` (`splits.py:638-675`) holds out 15 % of patients per class from the outer-train, regardless of site. Early stopping therefore sees validation patients from training sites (14 slides). This is pre-registered and affects only the stopping epoch, not the outer-val estimate; state it in REPORT.md limitations and report the `best_epoch` distribution.

### Pitfall 9: Seven slides have no scanner or scan year
The `scanner_id`/`scan_year` baselines and strata must treat missing as `None` + reason and not infer from file names (D-23). The missing group is 6 LUAD vs 1 LUSC, so a naive "missing" level carries class signal; D-25's `other` bucket handles levels with < 2 slides, but the missing group has 7, so decide explicitly (recommend: a separate level named `missing`, flagged if its AUC contribution exceeds 0.60).

### Pitfall 10: `register_model.py` copies the whole checkpoint directory
It `copytree`s the checkpoint into a temp dir and renames (`register_model.py:46-48`); the card must be written into the temp copy before the rename (D-31) and `checkpoint.json` stays immutable. Never register the scratch or fold checkpoints.

### Pitfall 11: Backend `GET /api/models` shows V0 only if the registry path points at the real dir
Registering into `data/models/checkpoints` does not change the Playwright suite (own `WSI_MODELS_DIR`) or `test_phase3_real_svs.py` (empty tmp dir). The D-35 test copies the model dir into tmp; it also needs a symlink to the installed `resnet50_trunc_imagenet` dir because `AnalysisService.submit_prediction` re-hashes the encoder weights (`analysis_service.py:284-288`).

## Code Examples

### Pilot selection inputs (verified columns)
```python
# Source: data/raw/tcga_nsclc/qc/slides_qc.csv header (read this session); D-08 rule
import csv
rows = [r for r in csv.DictReader(open(slides_qc_csv, encoding="utf-8"))
        if r["split"] in ("train", "val") and r["qc_status"] == "pass"]
# per class: <=1 mag_class == "20x", <=1 compression == "J2K", then <=1 per site_id; order by
# random.Random(f"1337|pilot|{class}") over sorted slide_ids
```

### Frozen-protocol amendment guard (shape to implement in `protocol.py`)
```python
# Source: D-12 text + validate_protocol (protocol.py:74-167)
def check_amendment(v1: dict, v2: dict) -> list[str]:
    allowed = {"protocol_version", "shared_hparams", "amendments"}
    return sorted(f"{k}: changed" for k in set(v1) | set(v2) if k not in allowed and v1.get(k) != v2.get(k))
```

### Calibrated contract (C-04, recommended form)
```python
# Source: models/checkpoint.py:395-414 (save_checkpoint), :483-499 (_validate_calibration), runner.py:291-305
calibration = {"method": "temperature", "temperature": T, "fitted_on": "pooled_oof_logits",
               "n_predictions": n, "repeats": 3, "log_t_bounds": [-3.0, 3.0], "source_run_id": cv_run_id,
               "after_crossfit": {"brier": ..., "ece_em5": ..., "nll": ...}, "note": "T from CV fold models applied to the refit model (approximation)"}
contract = CheckpointContract(..., calibration=calibration, training=training)   # inside run_training, via the new optional kwarg
```

## State of the Art

| Old Approach (CONTEXT text) | Current Approach (shipped) | Impact |
|-----------------------------|----------------------------|--------|
| `data_dir()` | `raw_data_dir()` (+ `encoder_weights_dir()`, `eval_protocol_path()`) | use the new names |
| lock keyed by `cv_split_sha256` | `test.slide_ids_sha256` | already enforced by Phase 5 |
| `CVConfig(strategy, fold_column, inner_fraction)` | `grouping`, `fold_columns`, `inner_val_fraction` | `from_dict` raises with the replacement name |
| Phase 3 `train_mil` evaluates test freely | Phase 5 gate: first real access needs `--confirm-test-access`, others need `--new-test-access --reason` | D-03(d) adds a stricter deny-by-default for cohort data |

**Deprecated/outdated:** none beyond the renames above.

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | Extraction throughput scales ≈linearly with workers up to 4 and RAM allows it | Runtime measurements | Prepare takes longer than the 1.5-3 h projection; the pilot's worker trial corrects it |
| A2 | Real HDF5 caches behave like the synthetic benchmark (page cache warm after epoch 1) | Runtime measurements | Pilot G `load_share` > 0.5 triggers the Discretion I/O options |
| A3 | A diverged lr arm is possible but rare for ABMIL at 5e-4 with AdamW | Pitfall 7 | If it never happens the per-unit failure path is just defensive |
| A4 | Recommended handling of the 7 missing-scanner slides (own `missing` level) | Pitfall 9 | Planner/user may prefer folding them into `other` per D-25 literal text |
| A5 | Recommended fix location for WR-05 (Phase 5 `_check_sets` vs Phase 7 wrapper) | Open review items | Either location is acceptable; choose and test one |
| A6 | `estimates_ledger.json` entries `patches_per_slide` and `j2k_decode_patches_per_s` should be refreshed after the pilot | Open Questions 6 | Ledger keeps showing UNVERIFIED rows that Phase 7 measured |

## Open Questions

1. **Freeze `eval_protocol.yaml` in place (recommended) or keep a separate frozen file?**
   - Known: `write_run_manifest` and `run_manifest` tests bind the live file; in-place freezing needs the C-02 test decoupling (edits Phase 5-owned tests).
   - Unclear: whether the user accepts editing Phase 5 tests as part of Phase 7.
   - Recommendation: in place, plus a template fixture copy; record it in ADR-36.
2. **Where does `calibration` enter the checkpoint?** (C-04) Recommendation: optional `calibration` kwarg on `run_training`, with a test; fallback re-save.
3. **Per-unit divergence policy** (WR-02): record-and-continue with a distinct exit code, or stop. Recommendation: record the unit as failed, stop at the end with exit 3, rely on `--resume`.
4. **Which exact schema string does Phase 8 use for its benchmarks?** The envelope test fix should whitelist `bench-tcga-prepare/1.0` now and accept a documented prefix list so Phase 8 does not need another test edit.
5. **Worker trial range.** D-08 tries 4 workers when `read_wait_share > 0.10`. With 16 CPUs and J2K reads at ≈45 patches/s/thread, 6-8 workers could be worth a trial, but RAM is the limit. Treat any change as a CONTEXT amendment, not a silent edit.
6. **Estimates ledger.** `experiments/benchmarks/estimates_ledger.json` has `patches_per_slide` (deferred to Phase 7 BAS-01) and `j2k_decode_patches_per_s` (UNVERIFIED); `test_estimates_ledger.py` pins the entries. D-08's `replaces_estimates[]` and the SUMMARY "Key numbers" update should say whether the ledger is regenerated (it has a builder in the spikes dir) or left with a pointer.
7. **Prepare `--preflight` and the labelled dataset load.** `load_labeled_dataset(..., data_dir=None, require_files=False)` (D-07) skips the registry-id check; the per-slide `compute_slide_id` pre-check replaces it. Today all 150 pass the strict load, so this is purely defensive.

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| NVIDIA GPU + CUDA | prepare, CV, refit, real prediction | ✓ | RTX 3050 Laptop 4096 MiB (264 MiB used), CUDA 13.0, torch 2.14.0+cu130 | none; CPU only for explicit `--device cpu` tests |
| GPU lease | every GPU consumer | ✓ free | `data/jobs/gpu.lock`, no sidecar | none |
| Ollama | unload step | ✓ running, nothing loaded | `/api/ps` -> `{"models":[]}` | closed port in tests (`WSI_OLLAMA_HOST=http://127.0.0.1:9`) |
| OpenSlide | prepare | ✓ | openslide-python 1.4.6 | none |
| Cohort slides | BAS-01 | ✓ | 150/150, 122.4 GB | `download.py fetch` for `slide_missing` |
| resnet50_trunc weights | prepare, app | ✓ | `resnet50-0676ba61.pth` | `python -m wsi_ai.features.weights download --encoder resnet50_trunc_imagenet --dest data/models/encoders` (only if missing; never auto-downloaded) |
| scipy / h5py / PyYAML / numpy | analysis, caches, protocol | ✓ | 1.18.1 / 3.16.0 / 6.0.3 / 2.5.3 | none |
| scikit-learn | - | ✗ | - | not needed (SciPy L-BFGS-B) |
| Node + vitest/tsc/vite/playwright | 07-03 UI | ✓ (Node 24.18.0, `node_modules` present) | per package.json | none |
| Disk | caches, runs | ✓ | 372 GB free; caches ≈6.4 GB | none |
| RAM | extraction workers, page cache | ⚠ | 8.5 GiB available, swap 3.1/4 GiB used | fewer workers; run when the laptop is otherwise idle |

**Missing dependencies with no fallback:** none.
**Missing dependencies with fallback:** scikit-learn (not required).

## Synthetic-now versus real/GPU/user-gated

| Work item (plan) | Can be built and tested now, synthetic/CPU | Needs real cohort / GPU / user action |
|------------------|--------------------------------------------|----------------------------------------|
| 07-01 T1 `cohort_batch.py` + `test_cohort_batch.py` | ✓ fully | - |
| 07-01 T2 `prepare_features.py` rework + `test_prepare_features_batch.py`, conftest + envelope-test edits | ✓ (`--device cpu --gpu-lease off`, synthetic TIFFs; needs resnet weights, which exist) | - |
| 07-01 T3 real pilot | - | GPU lease, user approval; any time (no Phase 6 gate left) |
| 07-01 T4/T5 full run, replacement loop | - | GPU, ≈1.5-3 h, user approval; replacements need network (≈1 GB each) |
| 07-01 T6 SUMMARY/ledger update | after pilot | - |
| Early de-risk (new, recommended): split dry run | ✓ CPU-only, counts only (already shown to pass); add `freeze_cv_split.py --dry-run` or a Wave-0 script | - |
| 07-02 T1-T5 (`CVContext`, protocol funcs, `cv_freeze`, `run_cv.py`, `cv_analysis`, `bias`, `analyze_cv`) | ✓ synthetic 8-site cohort on CPU | - |
| 07-02 T6 freeze + commit v1 + split | - | needs the full prepare (`cohort_extractions_v1.json`), then **user** commits protocol v1 and the v0 config |
| 07-02 T7 pilot G, `--record-pilot-g` | - | GPU (≈0.5-2 h), user approval, user commits v2 + shared-hparams |
| 07-02 T8 real V0 CV + analyze | - | GPU (≈0.5-2 h), user approval |
| 07-03 T1-T6 (`model_card`, inference fields, formatter + case file, backend, frontend, `register_model`, `refit_model`) | ✓ synthetic; vitest/tsc/vite/playwright | - |
| 07-03 T7 real refit, register, `test_phase7_real_tcga.py`, manual screenshot | - | GPU lease **must be free** or the real test skips; user approval; backend restart; D-04 dev slide only |
| 07-03 T8 docs/ADRs (ADR-36, ADR-37) | ✓ | - |

**Gating chain for real runs (must be ordered):** prepare (all 150 ok) -> user commits protocol v1 -> freeze split (+verify) -> pin split sha in `tcga_nsclc_v0_cv.yaml` -> user commits it -> pilot G -> `--record-pilot-g` -> user commits v2 + shared-hparams -> V0 CV -> `analyze_cv.py` -> refit -> register -> real test + manual check.

## Validation Architecture

(`workflow.nyquist_validation` is `true` in `.planning/config.json`.)

### Test Framework
| Property | Value |
|----------|-------|
| Framework | pytest 9.1.1 (`src/ai`, `src/backend`, `experiments`), vitest + Playwright (frontend) |
| Config file | `src/ai/pyproject.toml [tool.pytest.ini_options]` (`testpaths=["tests"]`, `addopts="-ra -q"`); `experiments/pytest.ini` (empty, makes `experiments/` the rootdir so `experiments/conftest.py` loads); backend `src/backend/pyproject.toml` |
| Baselines (executed this session) | `src/ai` **1180 passed, 1 skipped** (`tests/test_filelock.py:133` "Linux reads /proc"); `experiments` **308 passed in 199 s**; `src/backend` **160 passed** (72+72+16 dots, no failures); frontend 16 vitest + 1 Playwright per AGENTS.md (not re-run) |
| Quick run command | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest tests/<file>.py -q` ; `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests/<file>.py -q` |
| Full suite command | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q` ; `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests -q` ; `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q` ; `cd "$REPO/src/frontend" && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test` |

### Phase Requirements -> Test Map
All test files below are new (❌ Wave 0) unless marked. Test names are CONTEXT's; they are not duplicated in Phase 5's suite.

| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| BAS-01 | pilot selection deterministic, class-balanced, dev-only, includes 20×/J2K | unit | `pytest tests/test_cohort_batch.py -k select_pilot -q` (src/ai) | ❌ Wave 0 |
| BAS-01 | failure codes, `REPLACEABLE_CODES == set(PREPARE_FAILURE_REASONS)`, `redact_error`, runtime summary | unit | `pytest tests/test_cohort_batch.py -q` | ❌ Wave 0 |
| BAS-01 | committed pilot JSON passes `assert_committed_json_clean`, key tree == `PHASE7_PILOT`; prepare report passes registry profile | unit/script | `pytest tests/test_cohort_batch.py -k "public or registry_profile" -q`; `pytest tests/test_prepare_features_batch.py::test_pilot_benchmark_json_public -q` (experiments) | ❌ Wave 0 |
| BAS-01 | `--partition dev`, no silent CPU fallback, lease off needs cpu, lease/unload before `resolve_device`, per-slide codes, CWD independence | script | `pytest tests/test_prepare_features_batch.py -q` (experiments) | ❌ Wave 0 |
| BAS-01 | benchmark envelope test accepts `bench-tcga-prepare/1.0` | unit | `pytest tests/test_benchmark_json_hygiene.py -q` (experiments) | ✅ exists, **must be edited** (C-03) |
| BAS-01 (R) | pilot JSON committed; every cohort slide ok + pinned `extraction_id`; `cohort_extractions_v1.json` + sidecar | real, user-approved | the D-08 and D-10 commands; `python -c "…assert_committed_json_clean(json.load(open('experiments/benchmarks/tcga_resnet_pilot.json')))"` | manual gate |
| BAS-02 | `CVContext` subclass, `run_cv_unit` through `run_training`, test-id guard, caller-held lease, seeds, `patient_key` OOF rows | unit | `pytest tests/test_cv_runner.py -q` (src/ai) | ❌ Wave 0 |
| BAS-02 | protocol v1 keys, amendment rule, shared-hparams file, `training_defaults_sha256` | unit | `pytest tests/test_eval_protocol.py -q` (src/ai) | ❌ Wave 0 |
| BAS-02 | one `make_cv_split` call, R-41 shape, byte-identical verify, extras under `extra`, sensitivity hook | unit | `pytest tests/test_cv_freeze.py -q` (src/ai) | ❌ Wave 0 |
| BAS-02 | end-to-end synthetic CV (8 sites × 6 patients, reduced 3×2), pilot-G rule, resume, exits 2/3/4/5/6, lock key preflight | script | `pytest tests/test_run_cv.py -q` (experiments) | ❌ Wave 0 |
| BAS-02 | `train_mil.py` deny-by-default (cohort/test rows -> exit 4) without breaking the synthetic tests | script | `pytest tests/test_run_cv.py -k train_mil -q`; `pytest tests/test_experiment_scripts.py tests/test_train_mil_contracts.py -q` | ❌ Wave 0 / ✅ existing |
| BAS-02 | Phase 5 template tests decoupled from the live protocol file (C-02) | unit | `pytest tests/test_eval_protocol_template.py tests/test_run_manifest.py -q` (src/ai) | ✅ exist, **must be edited** |
| BAS-02 (R) | frozen split verify, pilot G, v2 amendment, V0 CV run dir, `test_access_count: 0`, `test_ids_absent: true` | real, user-approved | `freeze_cv_split.py … --verify`; `run_cv.py --check-protocol`; `--pilot-g`; `--record-pilot-g`; full run; `check_amendment == []` | manual gate |
| BAS-03 | corrected CI hand value (J=15, ratio 0.25 -> factor 0.31667), OOF once per slide per repeat, planted T recovered (2.5 ± 0.2), cross-fit uses other folds, bootstrap delegates | unit | `pytest tests/test_cv_analysis.py -q` (src/ai) | ❌ Wave 0 |
| BAS-03 | site probe detects planted offset / null near chance, per-fold site baseline 0.5, strata single-class reasons, metadata mismatch warns | unit | `pytest tests/test_bias_checks.py -q` (src/ai) | ❌ Wave 0 |
| BAS-03 | torch-free imports of `cv_analysis, bias, protocol, cv_freeze, cohort_batch, model_card, inference.results` | unit | `pytest tests/test_cv_analysis.py::test_modules_import_without_torch -q` | ❌ Wave 0 |
| BAS-03 (L) | REPORT.md labelled, `summary.json`, `temperature.json`, `bias/*.json` exist; no "model-selection estimate" in a synthetic report | script + real | `analyze_cv.py --run <cv_run> --qc-csv …` | manual gate |
| BAS-04 | model card required fields, held-out text, weights-sha binding, stale/invalid -> None, privacy scan | unit | `pytest tests/test_model_card.py -q` (src/ai) | ❌ Wave 0 |
| BAS-04 | calibrated fields in `result.json`, no `calibrated` key, `inference_id` unchanged, `model_confidence()` | unit | `pytest tests/test_inference.py -q` (src/ai) | ✅ exists, extend |
| BAS-04 | `format_confidence_percent` vs shared case file incl. traps, stdlib-only | unit | `pytest tests/test_confidence_format.py -q` (src/ai) | ❌ Wave 0 (+ `fixtures/confidence_format_cases.json`) |
| BAS-04 | synthetic refit -> register (format 1.1, calibration T, card sha), exits 7/8, fold checkpoint refused, run-dir confinement | script | `pytest tests/test_refit_register.py -q` (experiments) | ❌ Wave 0 |
| BAS-04 | `/api/models` card summary, result passthrough without `calibrated`, API process torch-free | integration | `pytest tests/test_analysis_api.py -q` (backend) | ✅ exists, extend |
| BAS-04 | AnalysisPanel calibrated tag, scope, held-out line, wording rule, `modelConfidence` | UI | `npx vitest run src/features/analysis/AnalysisPanel.test.tsx` (frontend) | ✅ exists, extend |
| BAS-04 (R) | real V0 prediction on a dev slide, calibrated probabilities, privacy scan of API bodies | real | `pytest tests/test_phase7_real_tcga.py -rs` (backend; skips unless model, label CSV, extractions registry, slide caches exist and the lease is free) | ❌ Wave 0 (skip-guarded) |

### Sampling Rate
- **Per task commit:** the new/edited test file for that task (≤ 30 s each except `test_run_cv.py`, which trains on CPU and is expected to take a minute or more; keep the synthetic CV tiny: 4 epochs, 3 folds × 2 repeats).
- **Per wave (plan) merge:** `src/ai` full suite (expect 1180 + new), `experiments` full suite (expect 308 + new, ≈3.5 min now), backend suite; frontend suites in 07-03.
- **Phase gate:** all three Python suites, vitest, `tsc`, `vite build`, Playwright green; real gates evidenced by their run dirs; exit-checklist counts (+≥57 wsi_ai, +≥3 backend, +≥29 experiments, +3 vitest) recorded in AGENTS.md.

### Wave 0 Gaps
- [ ] `experiments/conftest.py` (+ `src/ai/tests/conftest.py:190`, `src/backend/tests/conftest.py:104`): add `WSI_PROCESSED_DIR`, `WSI_MODELS_DIR` (absolute tmp) (C-06)
- [ ] `src/ai/tests/fixtures/eval_protocol_template.yaml` + edits to `test_eval_protocol_template.py` and `test_run_manifest.py:53` (C-02) **before** the real protocol freeze
- [ ] edit `experiments/tests/test_benchmark_json_hygiene.py` envelope test (C-03)
- [ ] shared synthetic site-cohort fixture (8 sites × 6 patients, `split`/`site_id`/`fold` columns, caches with a pinned `extraction_id`, plus the 5-fold Phase 6-shaped fixture for `test_cv_freeze.py`); reuse `test_training_runner.build_world/write_cache` and `test_cv_splits._site_rows`
- [ ] `src/ai/tests/fixtures/confidence_format_cases.json` (13 rows from D-37 incl. the mandatory trap rows)
- [ ] new test files listed above; no new framework install

## Security Domain

`security_enforcement` is enabled (ASVS level 1, block on high).

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | no | no new auth surface (no new route; API stays read-only for cards) |
| V3 Session Management | no | - |
| V4 Access Control | yes (data/test boundary) | held-out lock (`TestLock`), test-id guards, dev-slide-only app check (D-04); run dirs confined by `resolve_run_dir`/`assert_run_dir_allowed` |
| V5 Input Validation | yes | `yaml.safe_load`/`safe_dump` only; protocol validation (`validate_protocol`); label/QC CSV parsed by existing loaders; model ids by `MODEL_ID_PATTERN`; CLI path args resolved against `repo_root()`; run ids by `RUN_ID_PATTERN` |
| V6 Cryptography | yes (integrity only) | `hashlib.sha256` for split, protocol, cache and weights identity; no custom crypto, no secrets in this phase |
| V7 Error handling/logging | yes | counts and role labels in CLI output; `redact_error` for exception text; no slide file names in logs |
| V8 Data protection | yes (TCGA identifiers) | `patient_key` only; `wsi_ai.privacy` profiles; git-ignored `data/splits/**`, `experiments/runs/**`, `data/models/**`; committed JSON only role labels + `artifact_ref` |
| V10 Malicious code | yes | `torch.load(..., weights_only=True)` in `load_checkpoint`; models only from the trusted registry; no `shell=True` |
| V12 Files/resources | yes | atomic writes (`write_cv_split`, `save_checkpoint`, `write_run_manifest`); refuse overwrite (exit 3); no copies of the split into run dirs; symlinks followed before the run-dir check |
| V14 Configuration | yes | pre-registration: protocol sha, `training_defaults_sha256`, git-clean gates (fixed-argv `git ls-files`/`git status`) |

### Known Threat Patterns for this stack

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| TCGA barcode / GDC UUID / file name leaks into a report, run file, card, log or stdout | Information disclosure | `patient_key`; registry profile on a JSON round-trip; `redact_error`; scan scoped as in C-07; D-35 scans `/api/slides`, `/api/models`, the result |
| Peeking at the held-out test (legacy `train_mil.py`, a stray prediction on a test institution, a test id in a bag resolver) | Tampering / repudiation | D-03 (a)-(f); `TestAccessRefused` before `run_training`; `test_ids_absent`; `train_mil.py` exit 4; D-04 dev-slide rule; Phase 16 preflight |
| Path traversal through `--run`, `--cv-run`, `--refit-run`, `--run-dir` | Tampering | `resolve_run_dir` (direct child) / `assert_run_dir_allowed`; exit 2 |
| Unsafe deserialisation of weights or YAML | Elevation of privilege | `weights_only=True`; `safe_load`; registry-only loading |
| Pre-registration bypass (edited protocol, defaults or lr after the freeze) | Tampering | `check_amendment`, `training_defaults_sha256`, shared-hparams consistency, git-clean checks, exit 2/3 |
| Stale or foreign model card shown for another checkpoint | Spoofing | `load_model_card` returns None unless `weights_sha256` matches `checkpoint.json` |
| Resource exhaustion (GPU/RAM) starving other users | Denial of service | lease per invocation, Ollama unload, headroom check, RSS guard, no CPU fallback |
| Privacy-scanner fail-open (06-REVIEW WR-02/03; open threats T-06-63..68 in `06-SECURITY.md`) | Information disclosure | JSON round-trip before scanning; strict token-based redaction; never treat "scanner clean" as the only control |

## Project Constraints (from CLAUDE.md / AGENTS.md)

`./CLAUDE.md` points to `AGENTS.md`; no `.claude/skills` or `.agents/skills` directory exists. Directives that bind this phase:

- Verify code before modifying; docs are navigation aids. If code and docs disagree, inspect code, fix the discrepancy, update docs.
- IDs, never paths, in APIs; `slide_id` is `slide_` + sha256(relative path)[:16]; MPP/magnification from metadata only.
- One implementation: algorithms in `wsi_ai`, backend orchestrates, `experiments/` imports; the FastAPI process must not import torch (tested by `test_api_process_does_not_import_torch`).
- Heavy AI work only in worker/CLI processes; **every GPU consumer holds the lease** (`gpu_session`), `gpu_busy` is exit 5, never a silent CPU fallback.
- Phase 2 manifests are read/written only via `wsi_ai/imaging/patch_manifest.py`; feature caches keyed by slide version + manifest fingerprint + encoder weights + preprocessing, written atomically, row i == manifest row i.
- Encoder `resnet50_trunc_imagenet` is an ImageNet engineering baseline, not a pathology foundation model; weights installed explicitly, never auto-downloaded.
- Models only from the trusted registry (`WSI_MODELS_DIR`), `weights_only` loading, contract-checked; no trained model -> "Model unavailable — training/checkpoint required."
- Labels explicit and validated; patient-grouped splits; test set evaluated once; synthetic fixtures never reported as performance.
- TCGA names/paths never exposed; outputs use `patient_key`; public payloads go through `wsi_ai.privacy`; acknowledgement and citation texts come from `wsi_ai.datasets.tcga_nsclc` constants.
- Paths come from `WSI_*` (absolute only) or the repo root, never CWD-relative (`python -m wsi_ai.runtime.paths --json`).
- Never commit secrets, patient data, slides, embeddings or checkpoints; update `docs/TODO.md` and only the docs affected after a milestone.
- `.env.example` is blocked for agents (STATE): Phase 7 adds no new `WSI_*` key, so no user action is needed there.

## Sources

### Primary (HIGH confidence; opened or executed this session)
- `.planning/phases/07-.../07-CONTEXT.md`, `07-REVIEWS.md`; `.planning/{REQUIREMENTS,STATE,config.json}`; `AGENTS.md`; `docs/{TODO,DEV_GUIDE,DECISIONS}.md` (anchors only)
- `src/ai/wsi_ai/tasks/{splits,labels}.py`; `evaluation/{protocol,run_manifest,test_lock,stats,calibration,uncertainty,metrics}.py`; `runtime/{paths,gpu_lease,gpu_session}.py`; `training/{runner,trainer,bag_dataset}.py`; `models/{checkpoint,factory,model_registry}.py`; `inference/{pipeline,predictor,results}.py`; `features/{extractor,feature_store}.py`; `privacy.py`; `datasets/tcga_nsclc.py`
- `experiments/{prepare_features,train_mil,register_model}.py`, `experiments/conftest.py`, `experiments/tests/{conftest,test_benchmark_json_hygiene,test_train_mil_contracts,test_experiment_scripts}.py`, `experiments/datasets/tcga_nsclc/qc_slides.py` (CLI flags), `experiments/configs/*.yaml`
- `src/ai/tests/{test_eval_protocol_template,test_training_runner,test_cv_splits,test_run_manifest}.py`, `src/ai/tests/fixtures/committed_artifact_shapes.py`, `src/backend/tests/{test_repo_hygiene,test_phase3_real_svs}.py`, `src/backend/app/{schemas/analysis.py,services/analysis_service.py,core/config.py}`, `src/frontend/src/{services/api.ts,features/analysis/AnalysisPanel.tsx}` (anchors)
- Data: label CSV and `slides_qc.csv` headers and aggregates, `qc_final_v1.json`, `data/processed` feature manifest
- Executed: venv version probe; real-cohort `make_cv_split` dry run (counts only); `CVConfig.from_protocol_cv` on the D-11 literal and on the template; privacy-scanner probes; `PHASE7_PILOT` through `spikelib.sanitize` and `assert_committed_json_clean`; OpenSlide read probe; synthetic ABMIL epoch benchmark under `gpu_session`; Python/Node percent-rounding table; full `src/ai`, `experiments` and `src/backend` suites

### Secondary (MEDIUM confidence)
- `.planning/phases/05-*/05-REVIEW.md` (WR-01/02/03/05) and `.planning/phases/06-*/06-REVIEW.md` (WR-02/03/04/08), read for scope; findings confirmed against current code where noted

### Tertiary (LOW confidence)
- Extrapolated runtime projections (flagged `[ASSUMED]` above). No web or external-library research was needed: the stack is fixed, installed and locked by CONTEXT, so the `research-plan`/Context7 seam was not used.

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH, all versions read from the live venv; no installs
- Architecture and interfaces: HIGH, each signature opened this session; five reconciliations verified, four new conflicts found with reproductions
- Pitfalls: HIGH for C-01..C-12 (reproduced or read from tests); MEDIUM for the runtime-dependent ones
- Runtime estimates: MEDIUM (one-slide probes and synthetic bags; the pilot and pilot G replace them)

**Research date:** 2026-10-15
**Valid until:** 2026-11-14 (stable contracts); re-check C-01..C-04 immediately if Phase 5 files are edited, and re-run the split dry run if the label CSV changes.
