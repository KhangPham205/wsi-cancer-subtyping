# Phase 5: Training & evaluation contracts - Research

**Researched:** 2026-10-06
**Domain:** Python library contracts (`wsi_ai`): leakage-safe grouped CV, checkpoint 1.1 + factory, multi-part bags, PyTorch training recipe, NumPy/SciPy statistics, file-lock GPU arbitration (stdlib), Ollama HTTP unload
**Confidence:** HIGH for codebase state and every numeric reference value (all re-computed this session); MEDIUM for library-semantics claims (Context7 docs + scratch-venv runs); LOW only where tagged `[ASSUMED]` (Linux-only runtime behaviour that could not be exercised on this Windows host).

> **How to read this file.** `05-CONTEXT.md` is the authority on every locked decision (D-01..D-49). This file does **not** re-decide any of them. It adds (1) the verified current code state each plan touches, (2) library/API facts, (3) **specification defects and ambiguities found by prototyping** the CONTEXT text (section "Spec Findings" - the planner must resolve these before writing tasks), (4) pitfalls, and (5) a `## Validation Architecture` that maps every requirement ID and every review finding to a runnable command.
>
> **Evidence base.** Code references were checked against `HEAD 11d442b` by reading the files this session. **Phase 4 has not been executed** (only its PLAN files exist), so the tree is still the Phase 3 state: line numbers below will shift where Phase 4 edits `patch_manifest.py`, `.gitignore`, `experiments/tests/`. Numeric claims tagged `[VERIFIED: scratch venv]` were run in a throw-away venv (numpy 2.5.3, scipy 1.18.1, scikit-learn 1.9.1, torch 2.14.1+cpu, Python 3.13.13) in the session scratchpad - nothing was installed into the project.

<user_constraints>
## User Constraints (from CONTEXT.md)

> Condensed index, not a verbatim copy: the verbatim text of D-01..D-49 is `05-CONTEXT.md` lines 56-1091 and must be read in full by the planner. Discretion and Deferred sections below ARE verbatim.

### Locked Decisions (index; text authoritative in 05-CONTEXT.md `<decisions>`)

| Group | IDs | One-line content |
|---|---|---|
| A. Paths & test isolation (R-25/R-42) | D-01, D-02, D-03, D-04, D-49 | `wsi_ai/runtime/paths.py` created ONLY by 05-04; absolute-only `WSI_*` env policy; parity matrix; autouse `_isolate_wsi_env` in 3 suites; `FakeOllama`; worker jobs-dir guard (`path_config`) |
| B. Labels/sites/patient key (CV-02/R-27) | D-05..D-09 | `site_id`/`fold` first-class; `GroupingStrategy.SITE`; `patient_key` pin `pat_bcd9635319a29fa3`; `TaskConfig.to_dict()` emits `extra`; `public_task_dict` |
| C. CV (CV-01/CV-03) | D-10..D-16 | `CVConfig`, `SITE_CV_5X3`, `PATIENT_SENSITIVITY_CV_5X3`, `make_cv_split` (one call, 15 folds + refit + test), `site_preserved_kfold`, leakage + coverage asserts, `cv-split/1.0` canonical bytes, only reader/writer = `write_cv_split`/`load_cv_split` |
| D. Checkpoint 1.1 + factory (CTR-01/R-07) | D-17..D-19 | 1.1 writer, 1.0 still readable/serialised byte-for-byte, `encoders[]`, `calibration`, `build_model` factory |
| E. Multi-part bags (CTR-02..04/R-06/R-08) | D-20..D-26 | `BagPart`/`BagRecord.parts`, extraction-grouped `resolve_bags`, shared `keep` subsample, `check_features_compatibility`, `bag_feature_key`, pipeline guard (>=2 encoders refused), regression pins |
| F. Trainer + seam (TRN-01/R-11) | D-27..D-31 | `LRSchedulerConfig`, `grad_accum_bags`, logits in predictions, `train_paper_defaults.yaml`, `runner.py` (`TrainingContext` base of consumer contexts), thin `train_mil.py`, shared exit-code table (2/3/4/5/6) |
| G. Evaluation library (EVL-01/R-36) | D-32..D-35 | metrics additions, calibration (ECE, temperature), `stats.py` (corrected t, permutation, McNemar, Holm, cluster bootstrap, ...), uncertainty (Wilson, patient-cluster bootstrap) |
| H. Pre-registration/manifest/lock (EVL-02/03) | D-36..D-39 | `protocol.py` + `eval_protocol.yaml` template, `run_manifest.py`, `test_lock.py` keyed by `test_set_sha256` |
| I. GPU arbitration (RUN-01/R-02/R-26) | D-40..D-47 | `filelock.py`, `gpu_lease.py`, post-init headroom in `device.py`, `gpu_session.py`, worker + 3 CLIs wiring, live check `gpu_lease_live_check.py` (closed-schema JSON, R-43) |
| J. Docs | D-48 | 3 ADRs at the next free numbers; ARCHITECTURE/DEV_GUIDE/TODO/AGENTS/experiments README |

Plan breakdown (locked): 05-01 (wave 1, `tasks/*`), 05-02 (wave 1, `models/*`, `bag_dataset.py`, `inference/{results,pipeline}.py`), 05-04 (wave 1, `runtime/*`, `evaluation/*`, workers, 2 CLIs, conftests), 05-03 (wave 2: `trainer.py`, `runner.py`, `train_mil.py`, docs). 05-03 depends_on 05-01, 05-02, 05-04.

### Claude's Discretion (verbatim)

- Helper decomposition inside `splits.py` (for example a shared `_stratified_holdout`), as long as the pinned single-split assignments do not change.
- Greedy tie-break details for site assignment, as long as they are seeded, deterministic and documented.
- Poll intervals, log wording, `FakeOllama` internals, and the vectorisation of the exact permutation enumeration.
- Whether `hardware_snapshot` records `torch.version.cuda` when torch is already imported. It never imports torch.
- The wording of NOTE and stderr messages, which never contain paths or raw patient ids.

### Deferred Ideas (OUT OF SCOPE) (verbatim)

| Item | Owner |
|---|---|
| Job lanes, `priority` column, `PriorityYielder`, lease acquisition generalised via `JobKind`, torch-free error classification | Phase 14 |
| `dual_path_abmil` validation rules, multi-encoder inference, pipeline version bump, `load_attention_arrays` | Phase 9 |
| `check_amendment`, `record_pilot_g`, `cv_analysis`, `bias`, `model_card.py`, `run_cv.py`, `freeze_cv_split.py`, `refit_model.py` | Phase 7 |
| `wsi_ai.privacy.scan_public_payload` (it should reuse `paths.is_absolute_path_string` for absolute roots) | Phase 6 |
| BCa bootstrap (secondary, deployed ROC-AUC only), `evaluate_test.py`, `heldout.py` | Phase 16 |
| `rag_stats` group aggregation, `eval_protocol_rag.yaml`, RAG locks | Phase 17 |
| fp16 feature caches, an in-RAM bag cache, sorted-row HDF5 reads (only if pilot G shows I/O dominating) | Phase 7 discretion / v2 |

Also out of scope per `<domain>`: cohort/CSV/`wsi_ai.privacy` (Phase 6); `run_cv.py`/freeze/pilot G/`model_card.py` (Phase 7); timm/`extract_features_multi` (Phase 8); `dual_path_abmil` (Phase 9); job lanes/`PriorityYielder` (Phase 14); `evaluate_test.py` and the single real test unlock (Phase 16). **DeLong's test and scikit-learn are NOT part of this phase** (CV is NumPy-only per D-10; AUROC CIs come from the patient-cluster bootstrap) - do not add them.
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| CV-01 | `make_cv_split`: held-out test + 5x3 repeated patient/site-grouped CV, inner split, leakage asserts, class-miss warn, canonical `cv_split.json` | Spec Findings SF-1/SF-2 (greedy objective, tolerance boundary); Pitfalls P1,P2,P3,P11; Pattern 2 (canonical bytes); verified fixture arithmetic; D-10..D-16 anchors in `tasks/splits.py:104-196` |
| CV-02 | First-class `site_id`/`fold`, `GroupingStrategy.SITE`, `patient_key`, `TaskConfig.extra` emission | `labels.py:128,183,195`, `task_config.py:41-46,79-92,120-137` verified; `pat_bcd9635319a29fa3` re-computed |
| CV-03 | `site_preserved_kfold` reading predefined folds, site/patient disjointness | D-13; fixture shape in SF-2 |
| CTR-01 | Checkpoint 1.1 (`encoders[]`, `calibration`, `training.cv`), factory, 1.0 still loads | `checkpoint.py` symbol map; Pitfall P12 (`__post_init__` tolerance, existing `make_contract` tests default to the writer version) |
| CTR-02 | Multi-part bags of ONE extraction, shared subsample | `bag_dataset.py:70-165`; Pitfall P13 (identical `extraction_id` in synthetic fixtures) |
| CTR-03 | Old IDs unchanged (`527fffca099d25b1`, `feat_4f087f39734f8c14`, `inf_ec4db68eb1718257`) | all three re-computed from current source this session; SF-5 (Phase 8 field-pin conflict) |
| CTR-04 | `check_features_compatibility` multi-part + cross-part | D-23; wrapper message preservation |
| TRN-01 | ReduceLROnPlateau + val-loss early stop + accumulation, paper defaults, runner seam | scheduler semantics verified against torch 2.14.1; Pitfalls P8,P9,P10; Code Example 1 |
| EVL-01 | Full statistics/calibration/uncertainty library | every `<specifics>` hand value re-computed (all match); Code Examples 3-5; Pitfalls P6,P7 |
| EVL-02 | Run manifest + content-keyed test lock | `torch.save` byte non-determinism (P4); lock-key facts; SF-4 |
| EVL-03 | `eval_protocol.yaml` template hashed into every manifest | D-36/D-37; SF-3 (template -> `CVConfig` mapping) |
| RUN-01 | `GpuLease`, Ollama unload, two-stage headroom, wired + live-verified | flock/proc/Ollama/nvidia-smi facts; Pitfalls P5,P14,P15,P18; live-check prerequisites in Environment Availability |
</phase_requirements>

## Summary

Phase 5 is a contract-and-library phase: no new runtime dependency, no real data, no new service. Everything in `05-CONTEXT.md` is implementable on the existing stack (NumPy, SciPy already installed, PyTorch 2.14, PyYAML, h5py, stdlib `fcntl`/`urllib`/`http.server`). The current tree is exactly the Phase 3 state the context describes; every file/line anchor the context cites was re-read and is accurate (symbol map below). All four literal pins in the context (`527fffca099d25b1`, `feat_4f087f39734f8c14`, `inf_ec4db68eb1718257`, `pat_bcd9635319a29fa3`) and every hand-computed value in `<specifics>` were re-derived independently and match.

Prototyping the context's own text, however, surfaced **five specification defects the planner must settle before writing tasks** (section "Spec Findings"): the site-assignment objective as literally written produces empty folds; the R-41 fixture sits exactly on the `fold_size_tolerance=0.25` boundary; the parity test's "exactly one lock path" is wrong for the relative-value case; Phase 8 D-07 will violate Phase 5's own field-name pin; and the exit-6 "no slide ids" rule collides with "message strings unchanged". There are also environment/library traps (frozen-dataclass `MappingProxyType` default on Python 3.11 [cited, verified OK on 3.12/3.13], non-deterministic `torch.save` bytes [verified], `os.kill(pid, 0)` semantics on Windows [verified], HTTP proxy env vars with loopback `urllib` [cited], same-second run-dir collisions [read from code]).

**Primary recommendation:** Plan exactly as 05-01 / 05-02 / 05-04 (wave 1) and 05-03 (wave 2) per CONTEXT; write the three "pin before you edit" tests first in each plan; resolve SF-1..SF-5 in the plan text (each has a concrete recommended resolution below); and bind each plan's `<verify>` to the commands in `## Validation Architecture`.

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| Label/site/fold validation, `patient_key`, CV split, `cv_split.json` | `wsi_ai` library, torch-free (`tasks/*`) | experiments CLIs (consumers) | Pure NumPy/stdlib; imported by Phases 6/7/9/16; API never needs it |
| Checkpoint contract 1.1, compatibility checks, `bag_feature_key` | `wsi_ai` library, torch-free (`models/checkpoint.py`, `inference/results.py`) | backend API (reads via registry), worker | API validates contracts without torch (invariant 4) |
| Architecture factory `build_model` | `wsi_ai` torch tier (import inside the function) | `load_checkpoint`, `train_mil` | Keeps `wsi_ai.models` importable without torch |
| Multi-part bags, trainer, `run_training` seam | `wsi_ai` torch tier (`training/*`) | experiments CLI `train_mil.py` | One implementation; consumers subclass `TrainingContext` |
| Statistics, calibration, uncertainty, manifest, test lock, protocol | `wsi_ai.evaluation`, torch-free (SciPy imported inside functions) | Phases 7/9/16/17 delegate | R-36: single implementation |
| Path resolution policy | `wsi_ai.runtime.paths` (stdlib) | backend `Settings` (unchanged, CWD-relative), worker guard (D-49) | One env policy; backend compatibility explicit |
| GPU lease, Ollama unload, headroom pre-check | `wsi_ai.runtime` stdlib (`gpu_lease`, `filelock`, `gpu_session`) | worker process, 3 experiments CLIs | Must run before any CUDA init; importable by API (Phase 14) |
| Post-init CUDA headroom gate | `wsi_ai.runtime.device` (torch inside functions) | `resolve_device` call sites | Second line of defence when nvidia-smi is unavailable |
| Persisted state: lock files, run manifests, splits | Filesystem under git-ignored `data/` and `experiments/runs/` | none | Atomic write + flock; never in git |

## Standard Stack

### Core (no new runtime dependency)

| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| NumPy | 2.5.3 [VERIFIED: scratch venv; same as CONTEXT measurement] | Seeded RNG (`default_rng`), vectorised permutation/bootstrap | Already a core dep; D-10 forbids scikit-learn |
| SciPy | 1.18.1 installed; declare `scipy>=1.11` in `src/ai/pyproject.toml` | `scipy.stats.t` (sf/ppf), `scipy.stats.norm.ppf`, `scipy.stats.binom`/`binomtest`, `scipy.optimize.minimize_scalar(method="bounded")`, `scipy.special.log_softmax` | Distribution tails and a bounded 1-D optimiser are not hand-rolled; imported INSIDE functions only |
| PyTorch | 2.14.x (`ml` extra) | `ReduceLROnPlateau`, AdamW, `torch.cuda.mem_get_info` | Existing; `torch.optim.lr_scheduler.ReduceLROnPlateau` is the scheduler the paper maps to |
| PyYAML | >=6.0 (core) | `eval_protocol.yaml`, `train_paper_defaults.yaml` (`safe_load`) | Existing |
| Python stdlib | 3.11-3.14 | `fcntl.flock`, `urllib.request`, `http.server.ThreadingHTTPServer` (FakeOllama), `hashlib`, `json`, `subprocess`, `dataclasses` | Spec: stdlib-only modules importable by the API |

### Supporting / test-only

| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| pytest | 9.1.1 (per Phase 4 research on the Linux venv; not re-checked on this host) | All suites | `addopts = "-ra -q"` in `src/ai/pyproject.toml` |
| scikit-learn | NOT a dependency; 1.9.1 used only in the scratch venv to cross-check AP | none in repo | Do not add; see Don't Hand-Roll |

### Alternatives Considered

| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| own `site_preserved` greedy | `sklearn.model_selection.StratifiedGroupKFold` | Docs: greedy, "suboptimal ... might produce imbalanced splits even if perfect stratification is possible", shuffle only reorders groups with equal class-distribution std, no repeats, no test carve-out, no class-coverage policy `[CITED: scikit-learn.org/stable/modules/cross_validation.html]`. D-10 locks NumPy-only |
| own cluster bootstrap | `scipy.stats.bootstrap` | No cluster/strata support; D-34 needs stratified cluster resampling |
| `urllib` | `httpx` (installed 0.28.1 per CONTEXT) | `gpu_lease.py` must stay stdlib (API-importable) |

**Installation:** none. Only `src/ai/pyproject.toml` gains `"scipy>=1.11"` in core dependencies.

**Version verification:** `numpy 2.5.3`, `scipy 1.18.1`, `scikit-learn 1.9.1`, `torch 2.14.1+cpu` were installed and imported in the scratch venv this session (`pip list`). The project venv itself is absent on this Windows host (see Environment Availability).

## Package Legitimacy Audit

Ran `gsd-tools query package-legitimacy check --ecosystem pypi scipy numpy` this session.

| Package | Registry | Age | Downloads | Source Repo | Verdict | Disposition |
|---------|----------|-----|-----------|-------------|---------|-------------|
| scipy | PyPI | multi-year project (tool saw only the 1.18.1 point release, 2026-08-21) | tool returned `null` | tool returned none (official repo `github.com/scipy/scipy`) | SUS (`unknown-downloads`, `no-repository`) | Approved - **no install happens**: the package is already installed (CONTEXT measured 1.18.1) and only gets declared in `pyproject.toml`; the SUS signals are tool-lookup artifacts (same pattern recorded in 04-RESEARCH). Satisfied by CONTEXT `<user_actions>` item 2 |
| numpy | PyPI | multi-year project | tool returned `null` | tool returned none | SUS (`too-new` on the 2.5.3 point release, `unknown-downloads`, `no-repository`) | Existing core dependency (`pyproject.toml`); unchanged |

**Packages removed due to [SLOP] verdict:** none.
**Packages flagged [SUS]:** scipy, numpy (tool artifacts; no new install, so no `checkpoint:human-verify` install gate is needed; the planner should still record the scipy declaration in the 05-04 task text).
No other external package is introduced by this phase (`[VERIFIED: 05-CONTEXT.md D-10, D-40, D-41: stdlib/NumPy/SciPy only]`).

## Current Codebase State (verified against HEAD 11d442b, Phase-3 tree)

Every anchor below was read this session. "Plan" = the owning plan.

| Plan | File (repo-relative) | Verified symbols / lines | What changes |
|------|---|---|---|
| 05-01 | `src/ai/wsi_ai/tasks/task_config.py` | `TASK_ID_PATTERN` `:29`; `GroupingStrategy` `:41-46` (PATIENT, SLIDE); `to_dict` `:79-92` (drops `extra`, emits `str(dataset_manifest)`); `from_dict` `:94-137` (unknown keys -> `extra` `:120-137`); `load_task_config` `:174-186` (`path.read_text()`, no encoding) | add SITE, emit `extra`, `public_task_dict` |
| 05-01 | `src/ai/wsi_ai/tasks/labels.py` | `REQUIRED_COLUMNS` `:34`; `LabeledSample` `:48-56`; `group_id` `:67-72`; `summary` `:82-91`; `known_cols` `:128`; `extra=` `:183`; conflict warning lists raw ids `:193-199`; required cols per grouping `:118-123` | `site_id`, `fold`, `patient_group_id`, `patient_key`, key-only warnings |
| 05-01 | `src/ai/wsi_ai/tasks/splits.py` | `SplitConfig` `:34-47`; `DatasetSplit.describe` `:67-86`; `make_split` `:89-101`; `assert_no_group_leakage` `:104-120`; `_stratified_group_split` `:140-196` (per-class permutation via `rng.permutation`, majority label, `n>=3` rule) | add CV layer; keep `make_split` assignments unchanged (pin first) |
| 05-02 | `src/ai/wsi_ai/models/checkpoint.py` | `CHECKPOINT_FORMAT_VERSION="1.0"` `:39`; `SUPPORTED_ARCHITECTURES=("abmil",)` `:43`; `CheckpointContract` `:64-83` (plain `@dataclass`, **no `__post_init__`**); `to_dict=asdict` `:102`; `from_dict` `:105-116` (ignores unknown keys); `validate` `:118-147`; `summary` `:149-165`; `check_patch_compatibility` `:175-191`; `check_feature_compatibility` `:194-214`; `read_contract` `:220-232`; `save_checkpoint` `:235-260`; `load_checkpoint` `:263-290` (`ABMIL(...)` at `:285`, strict-load message `:286-289`); `software_versions` `:293-311` (imports torch) | 1.1 fields, factory dispatch, multi-part checks |
| 05-02 | `src/ai/wsi_ai/models/abmil.py` | `ABMILConfig` `:35-57` (`from_dict` keeps only known keys); `ABMIL` `:67-119`; `ABMILOutput` | none (factory registers it) |
| 05-02 | `src/ai/wsi_ai/training/bag_dataset.py` | `FeatureSelector` `:38-67`; `BagRecord` `:70-78` (7 fields); `resolve_bags` `:81-125` (newest-first candidate `:98-104`, mixed dims `:122-124`); `FeatureBagDataset.__getitem__` `:156-165` (`default_rng([seed, epoch, i])` `:162`); module imports torch at top | parts, extraction grouping, shared `keep` |
| 05-02 | `src/ai/wsi_ai/inference/results.py` | `INFERENCE_PIPELINE_VERSION="1.0.0"` `:25`; `compute_inference_id` `:28-31`; no torch | add `bag_feature_key` |
| 05-02 | `src/ai/wsi_ai/inference/pipeline.py` | `load_contract` `:87`; encoder checks `:96-103`; `resolve_device` `:105`; `compute_inference_id` `:136` | guard after `:87` |
| 05-02 | `src/ai/wsi_ai/inference/predictor.py` | `validate_features` `:64-69` (uses one-part `check_feature_compatibility`) | unchanged (wrapper must keep strings) |
| 05-02 | `src/ai/wsi_ai/features/encoder_specs.py` | `PreprocessingConfig` `:37-57` (`fingerprint` = sha256 of `json.dumps(to_dict, sort_keys)[:16]`); `EncoderSpec.license` `:74`; `ENCODER_SPECS` `:85`; torch-free | read-only (license lookup) |
| 05-02 | `src/ai/wsi_ai/features/feature_store.py` | `FeatureCacheIdentity` `:66-105` (10 fields); `feature_id` `:82-84`; `list_feature_caches` `:237-253` (newest-first by `created_at`); `_FileLock` `:259-296` (fcntl + `O_EXCL` fallback) | 05-04 turns `_FileLock` into a subclass |
| 05-04 | `src/ai/wsi_ai/runtime/device.py` | `resolve_device` `:54-89` (`get_device_properties` `:71` = CUDA init); explicit-cuda never falls back `:84-85`; `release_cuda_memory` `:121-128`; `runtime/__init__.py` is a 1-line docstring | post-init policy |
| 05-04 | `src/ai/wsi_ai/workers/analysis_worker.py` | top-level imports only `job_store` `:25`; `classify_error` `:136-176`; `main` `:179-209` (`set_worker_pid` `:191` BEFORE the `try` `:193`; `finally: release_cuda_memory` `:200-206`) | `gpu_session` + D-49 guard inside the `try` |
| 05-04 | `src/ai/wsi_ai/evaluation/metrics.py` | `classification_metrics` `:22-88`; `confusion_matrix` `:91`; `binary_auroc` `:97-110` (Python-loop `_average_ranks` `:113-124`: 72 us/call at n=120, so 10,000 resamples ~ 0.7 s [VERIFIED: scratch venv]); `evaluation/__init__.py` 1 line | additive keys only |
| 05-03 | `src/ai/wsi_ai/training/trainer.py` | `SELECTION_METRICS` `:29-33`; `TrainingConfig` `:36-58` (`to_dict=asdict`); `TrainingResult` `:61-72`; `compute_class_weights` `:86-94` (formula = N/(K n_c); docstring `:87` wrongly says "mean 1 over present classes" - sample-weighted mean is 1); `train_mil` `:97-187` (ABMIL `:111`, AdamW `:114`, per-bag step `:131-140`, `evaluate_bags` `:142`, record `:143-151`, restore-best `:156-160,173-174`, early stop `:168-171`); `evaluate_bags` `:190-226` (preds dict `:214-222`) | scheduler, accumulation, logits, factory |
| 05-03 | `experiments/train_mil.py` | all failures are `raise SystemExit("msg")` (exit code **1**, not 2) at `:67-69,82,87,89,91,121,144,147,156`; `mkdir(exist_ok=False)` `:100` (uncaught `FileExistsError`); run dir stamp `%Y%m%d-%H%M%S` `:98`; `task.to_dict()` with absolute manifest in report `:219`; `test_metrics` in contract `:208`; stdout `:245-246` | thin CLI over `run_training` |
| 05-04 | `experiments/prepare_features.py` | args `:86-104`; `resolve_device` `:127`, `load_encoder` `:130`; slide loop `:134-154`; failure returns 1 `:182`; config errors `raise SystemExit` `:106` | session + progress hook |
| 05-04 | `experiments/benchmarks/benchmark_feature_extraction.py` | imports torch at module top; `main()` takes **no `argv`** (`parse_args()` `:99-...`); `--output` default CWD-relative `:99` | `repo_root()`-based default; add `argv` param for testability |
| tests | `src/ai/tests/conftest.py` (185 lines), `src/backend/tests/conftest.py` (99), `experiments/tests/test_experiment_scripts.py` (173) | fixtures: `make_tiny_encoder`, `REAL_ENCODER_WEIGHTS_DIR`, `requires_real_encoder`, `requires_cuda`; backend `settings` passes tmp dirs explicitly; experiments `synthetic_experiment` (`output_dir: runs` under `tmp_path`) | autouse `_isolate_wsi_env` x3 |
| backend | `src/backend/app/core/config.py` | `env_prefix="WSI_"` `:22-27`; relative defaults `../../data/...` `:30,33,53-57`; `resolved_*` `:93-95` | NOT modified |
| backend | `src/backend/app/main.py:63-70`, `services/job_service.py:35-44,166-171` | jobs store from `resolved_jobs_dir`; `pid_alive` = `os.kill(pid, 0)`; worker launched `--db <absolute>` with `start_new_session=True` | `pid_alive` moves to `runtime/filelock.py` in Phase 14 |
| backend | `src/backend/app/services/analysis_service.py:284-288,119-137` | reads `contract.encoder[...]` (legacy single-encoder); `list_models` maps summary keys **explicitly** -> extra summary keys (`format_version`, `encoder_ids`, `calibrated`) are safe | none |
| frontend | `src/frontend/tests/browser/global.setup.ts:47-54` | tmp `WSI_*` dirs; no `WSI_OLLAMA_HOST` yet | one env line |

**Regression pins re-computed this session [VERIFIED: scratch venv, source loaded from the repo files]:** `ENCODER_SPECS["resnet50_trunc_imagenet"].preprocessing.fingerprint() == "527fffca099d25b1"`; `"feat_" + sha256(json.dumps(<CMU1 identity>, sort_keys=True))[:16] == "feat_4f087f39734f8c14"`; `compute_inference_id`-formula with `feat_4f087f39734f8c14|pin_abmil_v1|0*64|1.0.0` -> `inf_ec4db68eb1718257`; `patient_key("tcga_nsclc_luad_lusc","TCGA-91-A4BD") == "pat_bcd9635319a29fa3"`.

**Existing test baselines (collected counts per CONTEXT/AGENTS; not re-run here):** wsi_ai 207, backend 88, experiments 4, vitest 16, Playwright 1.

## Spec Findings (resolve in the plans - found by prototyping the CONTEXT text)

### SF-1 (HIGH) The site-assignment objective, read literally, creates empty folds

D-11.3 says each site goes to the fold that minimises `Sigma_c (n_fc + s_c - N_c/K)^2`. As a **per-fold** quantity this is not comparable across folds: an empty fold scores `(s - N/K)^2` (large) while a half-full fold scores smaller, so the greedy keeps filling already-loaded folds up to the target. Prototype with 12/15/23 equal sites, K=5 [VERIFIED: scratch venv]: fold sizes `[30,30,30,30,0]`, `[40,40,40,30,0]`, `[80,80,70,0,0]` - empty folds, which D-13/D-14 forbid.

**Recommended resolution (also seeded, deterministic, tie-break exactly as D-11):** score each candidate fold by the **total** squared deviation over **all** folds after the tentative placement (equivalently the marginal increase `Sigma_c s_c (s_c + 2 (n_fc - N_c/K))`), ties -> smaller fold, then lower index. Order sites by (-size, seeded rank). Results [VERIFIED: scratch venv]: 12 equal sites -> `[30,30,20,20,20]`; 15 -> `[30]*5`; 23 equal -> `[50,50,50,40,40]`; 23 random-size sites -> `[46,42,44,44,44]`; class difference within every fold 0. This is also what `StratifiedGroupKFold` does conceptually (minimise variance across folds) `[CITED: scikit-learn.org/stable/modules/cross_validation.html]`. Add a test `test_site_assignment_never_empty_and_balanced` so the defect cannot return.

### SF-2 (HIGH) The R-41 fixture lies exactly on `fold_size_tolerance = 0.25`

The XR-02 fixture ("12 dev sites ... 5 patients per class per site") with K=5 cannot do better than fold sizes `[30,30,20,20,20]` -> mean 24 -> max deviation `|30-24|/24 = 0.25` **exactly** [VERIFIED: scratch venv]. `SITE_CV_5X3` sets `fold_size_tolerance=0.25`. A check written as `dev >= tol` raises on the very fixture D-10/XR-02 mandate; `dev > tol` passes. **Resolution:** the violation rule is strict (`deviation > tolerance + 1e-12`), size unit = slides (== patients in Phase 6, one DX slide per patient), and add `test_size_tolerance_boundary_inclusive` (0.25 passes on the 12-site fixture; 0.24 raises). Use a 15-site fixture for the "perfectly balanced" cases.

### SF-3 (MEDIUM) Template -> `CVConfig` mapping test location

D-36 says "The 05-03 test `test_template_cv_block_equals_r41_configs`" while `<plan_breakdown>` lists it in `test_training_runner.py` (05-03) and `CVConfig.from_protocol_cv` lives in 05-01. Keep it in 05-03 (05-03 depends on 05-01 and 05-04), plus the unit `test_from_protocol_cv_maps_template_keys` in 05-01. The YAML contains `inner_split`, `unit_seed_rule`, `refit`, `sensitivity.variants` keys that `CVConfig` does not carry: `from_protocol_cv` must **ignore documentation-only keys explicitly** (allow-list the keys it reads) and still fail on a changed value.

### SF-4 (MEDIUM) Parity matrix "exactly one lock path" is wrong for the relative cell

D-03's final assertion says "for each value kind, the set of `gpu.lock` paths that any *accepted* cell can acquire has exactly one element". For `relative`, every `wsi_ai` consumer refuses and the backend's launched jobs are refused by D-49, so the accepted set is **empty**. **Resolution:** assert `len(accepted) <= 1` and, when non-empty, equality with the expected path (`<repo>/data/jobs/gpu.lock` for unset, `<tmp>/gpu.lock` for absolute); for `relative` assert emptiness. Likewise "unset, backend from the tmp CWD" is refused (D-49), so the unset accepted set is exactly `{<repo>/data/jobs/gpu.lock}`.

### SF-5 (MEDIUM) Phase 5's field-name pin conflicts with Phase 8 D-07

D-26 pins "the field-name tuples of `PreprocessingConfig` and `FeatureCacheIdentity`, so no field can be added", but `08-CONTEXT.md` D-07 (line 105) **adds** `antialias` and `resize_backend` to `PreprocessingConfig` (serialised only when non-None, so the resnet fingerprint is unchanged). The pin as worded fails the moment Phase 8 lands. **Resolution:** pin `FeatureCacheIdentity` field names strictly; for `PreprocessingConfig` pin (a) the resnet fingerprint, (b) `to_dict()` key set **for the resnet spec**, and (c) the field-name tuple in a clearly named constant with a comment "Phase 8 D-07 extends this deliberately (omit-when-None rule)". Do not make Phase 8 fight an unexplained red test.

### SF-6 (MEDIUM) Exit-6 payload: "no slide ids" vs "message strings unchanged"

D-31: exit 6 carries `{"error":"missing_features","n_missing":N,"message"}` with **no slide ids or paths**, but the existing message embeds `{missing_all}` (a dict of slide ids, `train_mil.py:142`), and `test_missing_features_fail_loudly` asserts the substring `no compatible feature cache` in `stderr+stdout`. **Resolution:** message = `f"{n} slide(s) have no compatible feature cache"` + the existing hint text; the per-slide listing is dropped from stderr (or written only to the git-ignored run dir). Substring and `returncode != 0` assertions stay green.

### SF-7 (LOW) Ownership of `experiments/tests/conftest.py`

D-04 says 05-04 "creates" it ("modified if Phase 4 created one"); `04-VALIDATION.md` Wave 0 shows **04-01 creates it**, and 05-04 depends_on 04-01. Plan 05-04 must `Read` the existing file and **extend** `_isolate_wsi_env` in place; it must not re-create it.

### SF-8 (LOW) Process: decision-coverage gate and ADR numbers

- `STATE.md` records that the plan-phase decision-coverage gate could not parse `- **D-NN** ...` bullets in 04-CONTEXT and they were normalised to `- **D-NN:** ...`. 05-CONTEXT uses `- **D-NN \`...\`**` / `- **D-NN Title.**` forms (lines 60-1075, and D-49 sits between D-04 and D-05). The orchestrator should normalise before the gate or it will under-count (content unchanged).
- D-48 says ADRs start "after Phase 4's ADR-26..30"; 04-CONTEXT lines 23/27/245 plan **ADR-26..31** (ADR-25 reserved for Phase 14). `docs/DECISIONS.md` currently ends at ADR-24. Take the next free numbers **at landing** (expected ADR-32..34).

## Architecture Patterns

### System Architecture Diagram

```
                       (synthetic) label CSV + task.yaml
                                   |
                 load_labeled_dataset  (site_id/fold/patient_id validated, patient_key)
                                   |
                  make_cv_split(full_dataset, SITE_CV_5X3)          <-- ONE call (R-41)
          test set (split==test) | 5x3 outer folds (col `fold` for r=0, seeded for r=1,2)
                                 | inner patient-grouped holdout per fold | refit split
                                   |
                  assert_cv_leakage_free  ->  write_cv_split (canonical bytes + .sha256)
                                   |                                |
                       cv_split.json  --------------------->  TestLock.from_cv_split_dict
                       (test.slide_ids_sha256 = lock key)         data/eval_locks/<task>/<sha>.json
                                   |
   selectors[]  -> resolve_bags (group by extraction_id + manifest_fingerprint; pins) -> BagRecord.parts
                                   |
 run_training(ctx, train_ids, val_ids, eval_sets, ...)   <- consumer ctx subclasses TrainingContext
      build_model(architecture, {in_dim=sum dims, ...})  -> train_mil (AdamW, ReduceLROnPlateau,
      val_loss selection, restore-best, grad accumulation) -> evaluate_ids (logits + probs)
                                   |
        save_checkpoint (format 1.1: encoders[], task=public_task_dict, training.cv)
                                   |
   train_mil.py: gpu_session(lease -> unload Ollama -> headroom -> policy) around run_training
                 test gate: TestLock.acquire(subject={checkpoint_sha256s}) -> exit 4 on refusal
                 write report.json + run_manifest.json (hashes eval_protocol.yaml, git state)

   Worker path (analysis_worker.main): claim job -> [D-49 jobs-dir guard -> path_config]
        -> gpu_session(mode="on", lock next to --db) -> run_job -> classify_error (gpu_busy first)
   Live check: Ollama model loaded -> worker/CLI job -> unload via /api/generate keep_alive=0
        -> /api/ps empty -> job ran on cuda  OR  failed gpu_busy (never CPU)
```

### Recommended file layout (all paths from CONTEXT; nothing new invented)

```
src/ai/wsi_ai/
  runtime/{paths,filelock,gpu_lease,gpu_session}.py      # stdlib only (05-04)
  runtime/device.py                                       # + post-init headroom policy (05-04)
  evaluation/{calibration,uncertainty,stats,protocol,run_manifest,test_lock}.py  # torch-free (05-04)
  tasks/{task_config,labels,splits}.py                    # 05-01
  models/{checkpoint,factory}.py                          # 05-02
  training/{bag_dataset,trainer,runner}.py                # 05-02 / 05-03
experiments/configs/{eval_protocol,train_paper_defaults}.yaml
experiments/benchmarks/{gpu_lease_live_check.py,gpu_lease_live.json}
src/ai/tests/fake_ollama.py
```

### Pattern 1: scheduler step discipline (TRN-01)

**What:** step `ReduceLROnPlateau` once per epoch on the finite validation loss; log lr changes; record the lr **used** in the epoch.
**Why:** `step(metrics)` increments `num_bad_epochs` whenever the metric is not better, **including NaN** (NaN comparisons are false), and reduces when `num_bad_epochs > patience`. `[CITED: pytorch/pytorch lr_scheduler.py via Context7]`; behaviour re-run on torch 2.14.1 [VERIFIED: scratch venv] - scripted losses `1.0, 0.9, 0.95, 0.96, 0.97, 0.98` give lr used per epoch `[1e-3, 1e-3, 1e-3, 1e-3, 1e-3, 5e-4]` (so "epoch 6 lr = lr0/2" in the CONTEXT test is correct); NaN losses `[1.0, nan, nan, nan, 0.5]` reduce at the 4th step (NaN counted as bad) - hence the context's "finite val loss only" rule is load-bearing; `min_lr` floor holds; relative threshold `1e-4` means `0.99995` after `1.0` is **not** an improvement.
**Do not** pass `verbose` (removed from the signature in torch 2.14: `(optimizer, mode, factor, patience, threshold, threshold_mode, cooldown, min_lr, eps)`).

### Pattern 2: canonical JSON bytes (D-16, D-39)

Write `cv_split.json`, test-lock files and manifests as **bytes** (`path.write_bytes(data)` or `open(..., "wb")`), `json.dumps(..., sort_keys=True, ensure_ascii=True)` + `"\n"`. Text-mode writes translate `"\n"` to `"\r\n"` on Windows and would change the sha256 the freeze/verify step compares `[ASSUMED: standard Python text-mode behaviour; project executes on Linux]`.

### Pattern 3: dataclass defaults for mapping fields (Python >= 3.11)

`requires-python = ">=3.11,<3.15"`. CONTEXT D-12/D-30 write `extra: Mapping[str, Any] = MappingProxyType({})`. On 3.11 `dataclasses` raises `ValueError: mutable default <class 'mappingproxy'> for field ... use default_factory`; mappingproxy only became hashable in 3.12 `[CITED: github.com/python/cpython/issues/87995 ; github.com/WASasquatch/was-node-suite-comfyui/issues/594]`. It works on 3.12.13 and 3.13.13 [VERIFIED: ran on both]. **Use `field(default_factory=lambda: MappingProxyType({}))`.** Also: a subclass of a `frozen=True` dataclass must itself be frozen (`TypeError: cannot inherit non-frozen dataclass from a frozen one`) [VERIFIED: 3.12/3.13] - `CVContext` (Phase 7) must be `@dataclass(frozen=True)`; state this in the 05-03 docstring for `TrainingContext`.

### Anti-Patterns to Avoid

- **Importing `wsi_ai.imaging.*` (even `patch_manifest`) from stdlib modules.** `wsi_ai/imaging/__init__.py` eagerly imports tissue detection, patch extraction and sampling (`cv2`, NumPy, Pillow `[VERIFIED: grep of imaging/*.py imports]`), so `gpu_lease.py`, `filelock.py`, `paths.py`, `test_lock.py` must import nothing from `wsi_ai.imaging` or `wsi_ai.features.feature_store`. Test with a subprocess asserting `numpy` and `torch` are absent from `sys.modules`.
- **Re-implementing JSON serialisation of splits in consumers.** Only `cv_split_canonical_bytes` (D-12/D-16).
- **Keying the lock by a file sha.** Only `test_set_sha256` (D-39).
- **A second runner / own `CVContext` fields** that bypass `model_overrides` (XR-03).

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Student-t tail/quantile for the corrected t-test and CIs | series/continued-fraction CDF | `scipy.stats.t.sf` / `.ppf` | Reproduced `p = 0.141159`, CI `[-0.007236, 0.035236]` with scipy [VERIFIED: scratch venv] |
| Exact binomial for McNemar | own combinatorics | `scipy.stats.binom.cdf` (or `binomtest`) | `min(1, 2*cdf(min(b,c)))` matches `binomtest` for (6,0),(5,0),(3,2),(10,2) [VERIFIED] |
| Bounded 1-D minimiser for temperature | grid search | `scipy.optimize.minimize_scalar(fn, bounds=(-3, 3), method="bounded", options={"xatol": 1e-6})` | Converges to the bound within `xatol` when the optimum is at infinity [VERIFIED] |
| Normal quantile for Wilson | hard-coded 1.96 | `scipy.stats.norm.ppf` | `confidence` is a parameter |
| Advisory locking | sleep-loop around `os.path.exists` | stdlib `fcntl.flock(LOCK_EX\|LOCK_NB)` (move `feature_store._FileLock` verbatim) | Kernel releases on process death; separate `open()` descriptors in one process exclude each other `[CITED: man7.org flock(2)]` |
| Atomic publish | write-in-place | write tmp + `os.replace` | Existing pattern (`atomic_publish_dir` is numpy-importing; use `os.replace` directly in stdlib modules) |
| Ollama HTTP client | `requests`/`httpx` dependency | stdlib `urllib.request` (+ `ProxyHandler({})`, Pitfall P15) | `gpu_lease.py` must be API-importable and stdlib-only |
| Stratified group k-fold | `sklearn.model_selection.StratifiedGroupKFold` | the D-11 seeded implementation | sklearn is not a dependency; its greedy is documented as possibly suboptimal; no class-coverage/size-tolerance policy |

**Deliberately hand-rolled (no library provides it):** stratified **cluster** bootstrap (D-34), exact sign-flip permutation (65,536 sign vectors at n=16 take 13 ms vectorised [VERIFIED]), Holm step-down with `None` pass-through, Wilson interval (closed form), the ECE binning rule. Cross-check them in tests against scipy/sklearn **inside the test** only (e.g. `average_precision_score` equals the hand AP values: 0.833333, 0.5, 0.805556 [VERIFIED]).

**Key insight:** correctness risk in this phase is in *numerical conventions* (tie handling, bin edges, one- vs two-sided, strict vs inclusive boundaries) rather than in missing algorithms - hence every test below is pinned to a hand value or a property.

## Common Pitfalls

### P1 Site greedy degenerates (see SF-1) - **[VERIFIED: scratch prototype]**
**Warning sign:** a fold of size 0 or `CVSplitError: no fold may be empty` on a plain fixture.

### P2 Tolerance equality (see SF-2) - **[VERIFIED: scratch prototype]**

### P3 `MappingProxyType` default on Python 3.11 - **[CITED + VERIFIED on 3.12/3.13]**
Applies to `CrossValidationSplit.extra`, `TrainingContext.model_overrides`, and any other frozen-dataclass mapping default. Use `default_factory`. Add `test_no_mappingproxy_class_level_defaults` iterating `dataclasses.fields(...)` of the new dataclasses (`field.default is MISSING and field.default_factory is not MISSING` for mapping fields).

### P4 `weights_sha256` is not reproducible across re-saves - **[VERIFIED: torch 2.14.1 on Windows]**
`torch.save` of the **identical** state dict three times (1.2 s apart) gave three different file sha256 values (`d76973..`, `ba47c7..`, `aa09fb..`); re-training with the same seed produced bitwise-equal tensors. `contract.weights_sha256` is the sha of the `.pt` **file** (`checkpoint.py:_sha256`), so: (a) never assert equal `weights_sha256` across two training runs; (b) in `train_mil.py` a re-run with the same seed is a **new** test-lock subject (refused with exit 4 unless `--new-test-access --reason`) - this errs on the safe side and is acceptable, but document it in `experiments/README.md`; (c) idempotent-grant tests (`test_same_subject_idempotent`) must use a **hand-built subject dict**, not two trainings; (d) a registered checkpoint copied with `shutil.copytree` keeps its bytes, so Phase 16's subject (registered file sha) is stable.

### P5 Windows/Linux portability of the lease primitives - **[VERIFIED on Windows, execution host expected Linux]**
- `fcntl` is absent on Windows (`ImportError`); `_FileLock` falls back to `O_EXCL`, which **never self-heals** after a crash (stale lock file). The lease's crash-safety claim ("kernel drops the flock") only holds with `fcntl`.
- `os.kill(pid, 0)` is **not** a liveness probe on Windows: `0 == signal.CTRL_C_EVENT`; for a pid that had just exited it returned silently (would report ALIVE), for a nonsense pid it raised `OSError [WinError 87]`. A Windows-safe `pid_alive` needs `ctypes` `OpenProcess` + `GetExitCodeProcess == 259`. `[VERIFIED: Python 3.13.13 on Windows 11]`
- `/proc/<pid>/stat` field 22 (`starttime`, clock ticks since boot) is Linux-only `[CITED: man7.org proc_pid_stat(5)]`. The man page does not say how `comm` (field 2) with spaces/`)` is handled; parse from the **last** `)` `[ASSUMED]` and add `test_proc_start_ticks_parses_comm_with_parens`.
- Refused loopback `connect()` costs **~2.07 s** on this Windows host (`127.0.0.1`), ~4.1 s for `localhost` [VERIFIED: 3 probes]; Linux is immediate `[ASSUMED]`. With the default `request_timeout_s=2.0` an "unreachable" probe becomes slow on Windows. AGENTS.md and all prior verification target Linux (`.venv/bin/python`), so: mark `fcntl`/`/proc`-dependent tests `skipif(sys.platform == "win32")`, and consider pointing `_isolate_wsi_env` at a session-scoped `FakeOllama` instead of a closed port if the suite is ever run on Windows.

### P6 ECE bin edges are float-fragile; the hand test sits ON the edges - **[VERIFIED]**
`confidence` values `0.6, 0.7, 0.8, 0.9` coincide with bin edges (and `np.linspace` edge `0.6000000000000001`). Right-closed bins via `idx = clip(ceil(conf*n) - 1, 0, n-1)` and via `np.digitize(conf, linspace, right=True) - 1` both give 0.28125; a `floor(conf*n)` implementation gives **0.19375** (wrong). Use `ceil(conf*n) - 1` and put a boundary test (`test_ece_boundary_confidences_right_closed`). Equal-mass: `np.array_split` of the **stable** argsort of confidence (0.11875 for 2 bins, 0.28125 for 4) [VERIFIED].

### P7 Temperature at-bound flag - **[VERIFIED]**
Noise labels (independent of logits) and anti-correlated logits drive `T` to the upper bound (`log T = 3.0` within `1e-6`, `T = 20.086`). **Perfectly separable** data does *not* hit the lower bound (NLL underflows to a plateau; converged at `log T = -1.58`). Write `test_temperature_bounds_flag` with noise labels; define `at_bound = min(|log_t - lo|, |hi - log_t|) <= 10 * xatol`. Planted-T recovery `T=2.5` (logits ~ N(0, 2.5*2)^2, labels ~ softmax(z/2.5), n=4000) gave `2.546, 2.554, 2.379, 2.548` (C=2, seeds 7-10) and `2.426-2.537` (C=3) -> the `+-0.2` tolerance holds; seed 9 (C=2) is the worst at `-0.12`.

### P8 Scheduler/early-stop interplay - **[VERIFIED scheduler; design note]**
With `early_stopping_patience=5` on val_loss and the scripted losses above, early stopping never fires before epoch 6 (bad epochs 3..6 = 4 < 5), so `test_reduce_on_plateau_halves_lr_after_patience` must run >= 6 epochs and use patience >= 5 (or monkeypatch `evaluate_bags` to return the scripted loss).

### P9 `SystemExit("message")` exits with code 1 - **[VERIFIED: read `train_mil.py`]**
The D-31 table (2 config / 3 integrity / 4 test refused / 5 gpu_busy / 6 missing features) needs explicit `return N` / `sys.exit(N)` after printing; every existing `raise SystemExit("...")` in `train_mil.py` (and `prepare_features.py:106`) currently yields **1**. Existing tests assert only `!= 0` + message substring, so the change is safe, but each branch needs a deliberate code.

### P10 Same-second run-dir collision - **[VERIFIED: `train_mil.py:98-100`]**
Run dir = `<run_name>-%Y%m%d-%H%M%S`; a second invocation within one second raises `FileExistsError` (to become exit 3). `test_second_test_access_refused_exit_4` and `test_new_test_access_with_reason_counts_two` run train_mil twice: **vary `run_name`** (and `model_id`) between runs or the test sees exit 3, not 4.

### P11 Pins tied to the NumPy `Generator` stream
`test_make_split_assignments_pinned` hashes `rng.permutation` output (`default_rng(seed)`, `splits.py:156-162`). NumPy documents that only legacy `RandomState` is stream-frozen; `Generator` streams may change across versions `[CITED: numpy.org/doc/stable/reference/random/compatibility.html]`. Record `numpy.__version__` in the pin test's failure message; do not pin bootstrap/permutation **CI endpoints** as literals - assert properties (determinism, order independence, clusters move together) and analytic hand values only.

### P12 Checkpoint 1.1 default breaks tolerant construction paths
If `CHECKPOINT_FORMAT_VERSION` becomes `"1.1"`, the dataclass default `format_version` flips and `test_abmil_and_checkpoint.make_contract(...)` (builds `CheckpointContract(**base)` with no `format_version`) now builds **1.1** contracts. `__post_init__` normalisation must therefore (a) tolerate malformed `encoder` dicts (`test_invalid_contracts` passes `{"encoder": {"encoder_id": "x"}}` and expects `CheckpointError` from `validate()`, not `KeyError` from the constructor), (b) tolerate unknown encoder ids (`test_tiny_cnn` has no `ENCODER_SPECS` entry -> `license=None`), (c) not run the "1.0 must not contain `encoders`" rejection on objects built in code (that check belongs in `from_dict` on the **raw dict** before construction). `to_dict()` for 1.0 must drop the three new keys (plain `asdict` would emit them).

### P13 Synthetic multi-part fixtures share one `extraction_id`
`write_synthetic_cache` / `synthetic_cache` use a constant `extraction_id` (`"ext_" + "0"*16` / `"1"*16`) and a constant `manifest_fingerprint` per slide, so two encoders on one slide trivially group together. `test_incomplete_newer_extraction_skipped_for_complete_older` and `test_parts_from_different_extractions_never_combined` need **explicit** distinct `extraction_id`/`manifest_fingerprint` and controlled `created_at` ordering (`list_feature_caches` sorts by `created_at` string, 1-second resolution - set `created_at` explicitly in the fixture, do not rely on wall clock).

### P14 Ollama over `urllib` honours proxy environment variables
`urllib.request.urlopen` uses `HTTP_PROXY`/`http_proxy` unless `NO_PROXY` covers the host; a proxied developer machine (this host has a VPN client installed) would route `127.0.0.1` through the proxy, breaking both real unloads and `FakeOllama` tests. Build the opener with `urllib.request.build_opener(urllib.request.ProxyHandler({}))` `[CITED: docs.python.org urllib.request.ProxyHandler - empty dict disables proxies]` and add `test_unload_ignores_proxy_env` (set `HTTP_PROXY` to a closed port; FakeOllama still reached).

### P15 Unloading a non-generative (embedding-only) model via `/api/generate`
Documented unload is `POST /api/generate {"model": name, "keep_alive": 0}` -> `done_reason: "unload"` `[CITED: github.com/ollama/ollama docs/api.md via Context7]`, `GET /api/ps` fields `name, model, size, digest, details, expires_at, size_vram`. Whether `/api/generate` unloads an **embedding-only** model (Phase 12 loads `bge-m3`) is not documented in what I could read `[ASSUMED]`. Phase 5's live check uses a chat model, so it is unaffected; implement `unload_ollama_models` to treat "still in `/api/ps` after the timeout" as `ollama_unload_timeout` (already D-41) and record the HTTP status of a failed unload in `UnloadReport`, so Phase 12 can add an `/api/embed` + `keep_alive: 0` fallback without changing the contract.

### P16 `torch` placement of lease release
`analysis_worker.main` runs `release_cuda_memory()` in a trailing `finally` (`:200-206`). With `gpu_session` wrapping `run_job`, the lease is released **before** that `finally`. In a short-lived worker this is harmless (process exit frees the context), but keep `release_cuda_memory()` *inside* the session (call it in the session's `finally` order or just before leaving the `with`) so the "lease held while a CUDA context exists" rule of D-44 is literally true.

### P17 `set_worker_pid` precedes the `try`
`main()` calls `store.set_worker_pid` (`:191`) before the `try` (`:193`). D-49/D-45 insert the guard and the session **inside** the `try` so `PathConfigError`/`GpuBusyError` are recorded via `store.fail(...)`; do not move them above `set_worker_pid`.

### P18 flock on the repository's data volume
CONTEXT records the repo at `/media/Data/...` (an automounted data volume; filesystem type unknown to me) `[ASSUMED]`. pytest `tmp_path` lives under `/tmp`, so **only** live-check scenario B (production `gpu_lock_path()`) exercises `flock` on that volume. Add to task 13's pre-flight a one-line probe (`stat -f -c %T "$REPO/data/jobs"` plus a two-process `flock` attempt); flock is a VFS-level advisory lock and "NFS clients ... emulate flock() as fcntl byte-range locks" `[CITED: man7.org flock(2)]`, but FUSE/NTFS behaviour was not verified.

## Code Examples

Verified patterns (all behaviours run in the scratch venv unless noted).

### 1. Scheduler step per epoch (finite loss only)
```python
# Source: PyTorch ReduceLROnPlateau semantics (Context7 /pytorch/pytorch, torch 2.14.1 run)
scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(
    optimizer, mode="min", factor=cfg.factor, patience=cfg.patience,
    threshold=cfg.threshold, threshold_mode="rel", cooldown=cfg.cooldown, min_lr=cfg.min_lr)
lr_used = optimizer.param_groups[0]["lr"]            # recorded in the epoch's history row
...
if math.isfinite(val_loss):                          # NaN would count as a bad epoch
    scheduler.step(val_loss)
    new_lr = optimizer.param_groups[0]["lr"]
    if new_lr < lr_used: log(f"lr {lr_used:.2e} -> {new_lr:.2e}")
```

### 2. Site assignment: total-deviation greedy (SF-1)
```python
# Prototype that produced [30,30,20,20,20] for 12 equal sites and never an empty fold
def assign_sites(site_counts, K, seed):            # site_counts: {site: np.ndarray[C]}
    sites = sorted(site_counts)
    perm = np.random.default_rng(seed).permutation(len(sites))
    rank = {s: int(perm[i]) for i, s in enumerate(sites)}
    order = sorted(sites, key=lambda s: (-site_counts[s].sum(), rank[s]))
    N = sum(site_counts.values()); folds = [np.zeros_like(N, dtype=float) for _ in range(K)]
    sizes = [0] * K; out = {}
    for s in order:
        sc = site_counts[s]
        def total(f):                                # deviation over ALL folds after placing s in f
            return sum(float(np.sum(((folds[g] + (sc if g == f else 0)) - N / K) ** 2)) for g in range(K))
        f = min(range(K), key=lambda f: (round(total(f), 9), sizes[f], f))
        folds[f] += sc; sizes[f] += int(sc.sum()); out[s] = f
    return out
```

### 3. ECE bins (right-closed) and temperature fit
```python
idx = np.clip(np.ceil(conf * n_bins).astype(int) - 1, 0, n_bins - 1)     # (lo, hi], first bin [0, 1/n]
# equal-mass: parts = np.array_split(np.argsort(conf, kind="stable"), k)
from scipy.optimize import minimize_scalar
r = minimize_scalar(lambda lt: nll_from_logits(y, logits, np.exp(lt)), bounds=(-3.0, 3.0),
                    method="bounded", options={"xatol": 1e-6})
T = float(np.exp(r.x)); at_bound = min(abs(r.x + 3.0), abs(3.0 - r.x)) <= 1e-5
```

### 4. Corrected repeated-CV t-test and Holm
```python
# t = mean(d) / sqrt((1/J + n_test/n_train) * var(d, ddof=1)),  df = J - 1,  two-sided p = 2*t.sf(|t|, df)
# d=[.01,.02,0,.03,.01], ratio .25 -> t=1.830417 p=0.141159 CI[-0.007236, 0.035236]; J=15 -> factor 0.316667
# Holm: sort asc, adj_i = max_{j<=i} min(1, (m-j) * p_(j)); [0.01,0.04,0.03,0.005] -> [0.03,0.06,0.06,0.02]
```

### 5. Stdlib Ollama unload without proxies (P14)
```python
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
def _get(url, t): return json.load(opener.open(url, timeout=t))
def _post(url, body, t):
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    return json.load(opener.open(req, timeout=t))
loaded = [m["name"] for m in _get(f"{host}/api/ps", 2.0).get("models", [])]
for name in loaded: _post(f"{host}/api/generate", {"model": name, "keep_alive": 0}, 2.0)
# then poll /api/ps until empty or timeout_s -> GpuBusyError(reason="ollama_unload_timeout")
```

### 6. Cross-platform `pid_alive`
```python
def pid_alive(pid, proc_start_ticks=None):
    if sys.platform == "win32":   # os.kill(pid, 0) is CTRL_C_EVENT on Windows -> not a probe
        import ctypes; k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
        if not h: return False
        code = ctypes.c_ulong(); ok = k.GetExitCodeProcess(h, ctypes.byref(code)); k.CloseHandle(h)
        return bool(ok) and code.value == 259          # STILL_ACTIVE
    try: os.kill(pid, 0)
    except ProcessLookupError: return False
    except PermissionError: pass
    if proc_start_ticks is not None:                    # Linux PID-reuse guard
        ticks = _proc_start_ticks(pid)                  # parse after the LAST ')' ; field 22
        if ticks is not None and ticks != proc_start_ticks: return False
    return True
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| `ReduceLROnPlateau(verbose=True)` | no `verbose` parameter; log lr changes yourself | torch >= 2.2 deprecation, gone by 2.14 [VERIFIED: signature inspected] | do not pass it |
| `MappingProxyType` unhashable | hashable if the mapping is hashable | Python 3.12 (gh-87995) | class-level default fails on 3.11 |
| DeLong/analytic AUC CIs | patient-cluster stratified bootstrap + Wilson (D-35) | project decision R-10 | do not add DeLong |
| Welch + Cohen's d (paper) | Nadeau-Bengio corrected repeated-CV t (primary), Welch kept as labelled column | R-10 | `paper_style_comparison` label fixed in D-34 |

**Deprecated/outdated in this repo:** the `compute_class_weights` docstring (`trainer.py:87`) - the formula is right, the claim "mean 1 over present classes" is wrong (sample-weighted mean is 1); D-28 already orders the fix.

## Runtime State Inventory

Omitted: this is not a rename/refactor/migration phase. For awareness only: existing checkpoints under `data/models/checkpoints/` are format 1.0 and stay readable; no stored data, service config, OS registration or secret is renamed. Phase 5 introduces new git-ignored state (`data/eval_locks/`, `data/jobs/gpu.lock{,.json}`, `data/splits/`, `experiments/runs/<run>/run_manifest.json`), covered by Phase 4's `data/*` ignore rule and the 05-04 hygiene cases.

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | The project's execution host is Linux (venv at `src/backend/.venv/bin/python`), as in AGENTS.md and the Phase 4 research; this research host is a Windows checkout without the venv | Environment, P5 | If tests must run on Windows: `fcntl`/`/proc`/pid tests need skips and a Windows lease implementation |
| A2 | `flock` works on the repository's data volume (`/media/Data/...`, filesystem type unknown) | P18 | The lease would not exclude; only live scenario B would reveal it |
| A3 | Python 3.11 is a supported interpreter for the venv (pyproject allows it); the 3.11 dataclass failure was confirmed from third-party reports + the 3.12 changelog, not run (no 3.11 here) | P3 | If the venv is 3.12+, `MappingProxyType` defaults would work, but `default_factory` is still safe |
| A4 | `/api/generate` + `keep_alive:0` unloads an embedding-only Ollama model | P15 | Phase 12 may need an `/api/embed` fallback |
| A5 | Refused loopback connect is immediate on Linux (measured 2.07 s only on Windows) | P5 | `_isolate_wsi_env` closed-port strategy would slow every GPU-session test |
| A6 | `/proc/<pid>/stat` `comm` with `)` is handled by parsing after the last `)` | P5 | Wrong start-ticks -> a live holder reported dead |
| A7 | Text-mode newline translation would alter canonical bytes on Windows | Pattern 2 | Only matters if run on Windows |
| A8 | pytest 9.1.1 is the venv's version (from 04-RESEARCH, not re-run) | Validation | none functional |
| A9 | NumPy `Generator` stream for seeds 1337.. is unchanged between the authoring and execution venvs (numpy 2.5.3) | P11 | `test_make_split_assignments_pinned` fails for a non-code reason |
| A10 | Linux `nvidia-smi --query-gpu=memory.free,memory.total --format=csv,noheader,nounits -i N` prints `"free, total"` like on Windows (verified there: `3550, 4096`; invalid index -> `No devices were found`, exit 6) | Environment | Parser must split on `,` and `strip()`; treat non-zero exit as `measured=False` |

## Open Questions

1. **Which tie/size unit for `fold_size_tolerance` (slides vs patients)?**
   - Known: Phase 6 draws one DX slide per patient, so they coincide. Unknown: behaviour for multi-slide patients.
   - Recommendation: count **slides** (consistent with the slide-id tuples in `OuterFold`); document in `CVConfig` docstring.
2. **Should `unload_ollama_models` try `/api/embed` when `/api/generate` fails for a loaded model?**
   - Recommendation: record the failure in `UnloadReport` now; defer the fallback to Phase 12 (P15).
3. **Does the live check run on the Linux dual-boot side?** The GPU on this host is the same class the context measured (RTX 3050 Ti Laptop, 4096 MiB; free 3550 MiB, driver 560.70 on Windows), Ollama is **not running here** (connection refused on :11434), no venv. Task 13 needs the Linux environment with Ollama up and a pulled model (`qwen2.5:7b-instruct-q4_K_M` or any tag via `--model`); if unavailable, report RUN-01 as I+S with the reason (CONTEXT done-criteria already allow this).

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Project venv `src/backend/.venv` (Linux layout `bin/python`) | every verify command | on this host: no (Windows checkout; no venv) | Linux venv per Phase 4: torch 2.14.0+cu130, numpy 2.5.3, scipy 1.18.1 | run on the Linux side; research used a scratch venv |
| System Python (this host) | n/a | yes | 3.13.13 (`py -3`), 3.12.13 (uv) | - |
| Scratch venv (research only) | verification of reference values | yes | numpy 2.5.3, scipy 1.18.1, scikit-learn 1.9.1, torch 2.14.1+cpu | - |
| `fcntl` | `FileLock`, `GpuLease` | no on Windows (`ImportError`), yes on Linux | - | tests `skipif win32` (A1) |
| `nvidia-smi` | headroom pre-check, live check | yes | driver 560.70, RTX 3050 Ti Laptop 4096 MiB (3550 free at probe) | `measured=False` -> post-init gate |
| Ollama server | live check (task 13), `gpu_lease status` | not running on this host (refused :11434, 2.06 s) | CONTEXT: 0.32.4 on Linux, `/api/ps` empty, tags Selene-1-Mini + qwen3:30b | FakeOllama for all automated tests; live check may stay unrun |
| `qwen2.5:7b-instruct-q4_K_M` | live check | no (user pull, Phase 4 action) | - | `--model <any installed tag>` |
| resnet50 encoder weights / CMU-1 real cache | worker live check; `test_cmu1_feature_id_real_cache` | per CONTEXT yes on Linux; `data/processed` absent on this host | - | skip-guarded test |
| `git` | `git_state()`, hygiene `check-ignore` | yes | - | `null` + `reason` (D-38) |
| Internet / package installs | none | not needed | - | - |

**Missing with no fallback:** the Linux project venv for executing the plans (an execution-host matter, not a design blocker).
**Missing with fallback:** Ollama + pulled model (live check I+S-only fallback).

## Validation Architecture

> `workflow.nyquist_validation` is true in `.planning/config.json` (verified) - section required. Test **file names and test names are the ones fixed in `05-CONTEXT.md` `<plan_breakdown>`**; items marked **(R+)** are research-recommended additions (not in CONTEXT) that guard a verified pitfall or spec finding.

### Test Framework

| Property | Value |
|----------|-------|
| Framework | pytest (9.1.1 per Phase 4 research) in three suites: wsi_ai (`src/ai`), backend (`src/backend`), experiments (`experiments/`); vitest/Playwright/tsc/vite only as no-regression gates |
| Config file | `src/ai/pyproject.toml` (`testpaths=["tests"]`, `addopts="-ra -q"`); `src/backend/pyproject.toml:41-47`; `experiments/` has none (Phase 4's 04-01 creates `experiments/tests/conftest.py`; 05-04 **extends** it, SF-7) |
| Quick run command | the plan's own files, e.g. `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_cv_splits.py` |
| Full suite command | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q` · `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q` · `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests -q` · `cd "$REPO/src/frontend" && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test` |
| Estimated runtime | not measured (no suite run on this host). Component timings measured: exact permutation n=16 13 ms; `binary_auroc` n=120 72 us (10,000 bootstrap resamples ~0.7 s - tests use `n_boot` 500-2000) |

`$REPO` = quoted repo root; `$PY` in prose = `../backend/.venv/bin/python` from `src/ai`, `.venv/bin/python` from `src/backend`, `../src/backend/.venv/bin/python` from `experiments`.

### Phase Requirements -> Test Map

| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| CV-01 | 5x3 grouped CV + test set, zero patient/site leakage, class-miss warn/fail, inner split, deterministic, canonical `cv_split.json` | unit | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_cv_splits.py` | Wave 0 (05-01) |
| CV-01 pin | single-split assignments unchanged by the refactor | unit (pass on UNCHANGED code first) | `... pytest -q tests/test_cv_splits.py::test_make_split_assignments_pinned tests/test_tasks_and_splits.py tests/test_training.py` | Wave 0 (05-01 task 1) |
| CV-01 (R+) | `test_site_assignment_never_empty_and_balanced` (SF-1: 12 sites -> sorted sizes `[20,20,20,30,30]`; 15 -> `[30]*5`); `test_size_tolerance_boundary_inclusive` (SF-2); `test_cv_split_bytes_have_no_crlf_and_end_with_newline`; `test_no_mappingproxy_class_level_defaults` (P3) | unit | same file | Wave 0 (05-01) |
| CV-02 | `site_id`/`fold` first-class + validated; `patient_key` pin; `to_dict` emits `extra`; `public_task_dict`; key-only warnings | unit | `... pytest -q tests/test_labels_sites_folds.py tests/test_tasks_and_splits.py` | Wave 0 (05-01) |
| CV-02 wiring | task `extra` reaches `checkpoint.json` / `report.json` path-free, no raw patient ids | integration | `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest -q tests/test_train_mil_contracts.py::test_report_task_extra_sanitised_and_no_raw_patient_ids` | Wave 0 (05-03) |
| CV-03 | `site_preserved_kfold` reads `fold`/`extra[fold_r1]`, site- and patient-disjoint, errors name site/patient key | unit | `... pytest -q tests/test_cv_splits.py -k "site_preserved_kfold or mixed_fold_columns"` | Wave 0 (05-01) |
| CTR-01 | 1.0 literal loads and serialises without new keys; 1.1 single/two-part round-trip; validation rules; calibration; `training.cv`; unknown version; factory register/unknown | unit | `... pytest -q tests/test_checkpoint_v11.py tests/test_abmil_and_checkpoint.py` | Wave 0 (05-02) |
| CTR-01 (R+) | `test_contract_tolerates_malformed_encoder_in_post_init` (P12); `test_to_dict_v10_exact_key_set` | unit | same | Wave 0 (05-02) |
| CTR-02 | single-selector unchanged; single-part byte identity; two-part concat order + shared `keep`; extraction grouping; pins | unit | `... pytest -q tests/test_multipart_bags.py tests/test_training.py` | Wave 0 (05-02) |
| CTR-03 | `527fffca099d25b1`, `feat_4f087f39734f8c14`, `inf_ec4db68eb1718257`, versions unbumped, field pins, `bag_feature_key` order/validation, real-cache pin (skip-guarded) | unit | `... pytest -q tests/test_contract_regression_pins.py tests/test_inference.py` | Wave 0 (05-02 task 1; green on unmodified code) |
| CTR-03 (R+) | `PreprocessingConfig` pin split per SF-5 (fingerprint + resnet `to_dict` keys strict; field-name tuple in a documented constant) | unit | same file | Wave 0 (05-02) |
| CTR-04 | multi-part + cross-part compatibility errors; one-part wrapper strings unchanged; pipeline guard before extraction | unit | `... pytest -q tests/test_multipart_bags.py::test_check_features_compatibility_multi_part_and_cross_part_errors tests/test_multipart_bags.py::test_single_part_wrapper_messages_unchanged tests/test_inference.py::test_multi_encoder_contract_refused_before_extraction` | Wave 0 (05-02) |
| TRN-01 | scheduler/early stop/restore-best/accumulation/logits/history keys; default-config history unchanged; two-part bag training (SC-3); paper defaults YAML | unit/integration | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_trainer_scheduler.py tests/test_training_runner.py tests/test_training.py` | Wave 0 (05-03; history literals recorded on UNMODIFIED trainer, compare with `pytest.approx(rel=1e-5)`) |
| TRN-01 (R+) | `test_scheduler_skips_nonfinite_val_loss` (P8/Pattern 1); `test_scheduler_no_verbose_kwarg` | unit | same | Wave 0 (05-03) |
| EVL-01 | hand-value tests for metrics ext., calibration, uncertainty, stats; undefined -> `None` + reason; torch-free import | unit | `... pytest -q tests/test_eval_metrics_ext.py tests/test_calibration.py tests/test_uncertainty.py tests/test_stats.py` | Wave 0 (05-04) |
| EVL-01 (R+) | `test_ece_boundary_confidences_right_closed` (P6); `test_temperature_bounds_flag` uses noise labels (P7); `test_permutation_exact_max_n_capped` (<=20) | unit | same | Wave 0 (05-04) |
| EVL-02 | run manifest fields/protocol sha/honesty/abs-path refusal; test lock rules, refusals logged, concurrency (2 processes), key validation, status CLI, grant+record fields | unit/integration | `... pytest -q tests/test_run_manifest.py tests/test_test_lock.py` and `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest -q tests/test_train_mil_contracts.py` | Wave 0 (05-04, 05-03) |
| EVL-03 | template validates (`require_frozen=False`), default load refuses it, values match R-10/R-11, sha = file bytes, sha present in every manifest | unit | `... pytest -q tests/test_eval_protocol_template.py` and `...test_train_mil_contracts.py::test_run_manifest_written_with_protocol_sha_and_access_count` | Wave 0 (05-04, 05-03) |
| RUN-01 (I,S) | lease acquire/release/sidecar/kill/dead-pid/on_wait; unload (FakeOllama); headroom; `lease_required` matrix; `gpu_session` order/off/cpu; post-init policy; worker arbitration; CLI exits | unit/integration | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_gpu_lease.py tests/test_gpu_session.py tests/test_device_headroom.py tests/test_worker_gpu_arbitration.py tests/test_worker.py tests/test_metrics_and_device.py` and `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest -q tests/test_gpu_lease_cli.py` | Wave 0 (05-04) |
| RUN-01 (R+) | `test_unload_ignores_proxy_env` (P14); `test_pid_alive_cross_platform`; `test_proc_start_ticks_parses_comm_with_parens` (Linux skip-guard) | unit | `... pytest -q tests/test_gpu_lease.py -k "proxy or pid_alive or proc_start"` | Wave 0 (05-04) |
| RUN-01 (R) | live: Ollama model loaded -> worker job + CLI run -> unloaded & ran on cuda, or `gpu_busy`; never CPU | manual-only (needs user approval, Ollama, CUDA, pulled model) | `cd "$REPO" && src/backend/.venv/bin/python experiments/benchmarks/gpu_lease_live_check.py --model qwen2.5:7b-instruct-q4_K_M --out experiments/benchmarks/gpu_lease_live.json` then `jq -e '.passed == true and .honesty_level == "REAL-VERIFIED"' experiments/benchmarks/gpu_lease_live.json` | generated by task 13 |
| R-43 | committed live JSON closed schema, no internal ids | unit | `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest -q tests/test_gpu_lease_cli.py -k "live"` (`..._json_public` skips until Phase 6 `wsi_ai.privacy`) | Wave 0 (05-04) |
| Torch-free invariant | new stdlib/eval modules import without torch (and stdlib ones without numpy) | smoke | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -c "import sys, wsi_ai.runtime.gpu_lease, wsi_ai.runtime.paths, wsi_ai.evaluation.stats, wsi_ai.evaluation.test_lock, wsi_ai.evaluation.run_manifest, wsi_ai.evaluation.protocol, wsi_ai.workers.analysis_worker; assert 'torch' not in sys.modules"` and `... -c "import sys, wsi_ai.tasks.splits, wsi_ai.tasks.labels; assert 'torch' not in sys.modules"` and `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q tests/test_analysis_api.py -k does_not_import_torch` | exists (extended by 05-02/05-04) |

### Cross-Phase Review Findings -> Acceptance Tests

| Finding | Acceptance (REVIEWS.md) | Test(s) | Command |
|---------|--------------------------|---------|---------|
| XR-01 (HIGH) lock key | changing only dev folds / serialisation leaves lock path and count unchanged; new checkpoint set on same test ids refused without a recorded reason | `test_lock_key_invariant_to_dev_folds_and_serialisation`, `test_new_checkpoint_set_same_test_ids_refused_without_reason`, `test_from_cv_split_dict_rejects_mismatched_or_foreign_schema`, `test_grant_and_access_record_carry_task_id_and_test_set_sha256`, `test_lock_path_and_key_validation` | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_test_lock.py` (+ end-to-end `experiments/tests/test_train_mil_contracts.py::test_second_test_access_refused_exit_4`) |
| XR-02 (HIGH) one CV call | exact R-41 literal -> 15 outer folds, one refit, seed rules, single test hash, byte-identical freeze/verify; sensitivity config explicit | `test_r41_call_shape_15_outer_folds_one_refit_one_test_hash`, `test_patient_sensitivity_config_explicit_same_test_ids`, `test_freeze_verify_byte_identical` (two subprocesses, different `PYTHONHASHSEED`), `test_extra_roundtrip_through_owner_schema`, `test_legacy_cvconfig_field_names_rejected`, `test_from_protocol_cv_maps_template_keys`, plus (05-03) `test_template_cv_block_equals_r41_configs` | `... pytest -q tests/test_cv_splits.py -k "r41 or patient_sensitivity or freeze_verify or extra_roundtrip or legacy_cvconfig or from_protocol_cv"` and `... pytest -q tests/test_training_runner.py::test_template_cv_block_equals_r41_configs` |
| XR-03 (HIGH) runner base | a Phase-7-shaped context and a Phase-9-shaped variant run through the ONE runner; effective params, pins, logits, lr history | `test_consumer_context_subclass_runs_through_run_training`, `test_variant_overrides_only` | `... pytest -q tests/test_training_runner.py -k "consumer_context or variant_overrides"` |
| XR-08 (MED) paths | parity over backend x CLI x worker x {unset, absolute, relative} x 2 CWDs; one `gpu.lock`; `paths.py` created by 05-04 | `test_paths_parity.py` (18 cells + `test_single_gpu_lock_per_value_kind`, **assert `<= 1` accepted path, SF-4**), `test_runtime_paths.py`, `test_worker_jobs_dir_guard` | `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q tests/test_paths_parity.py` · `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_runtime_paths.py tests/test_worker_gpu_arbitration.py -k "paths or jobs_dir_guard or runtime_paths"` · `cd "$REPO" && git log --diff-filter=A --oneline -- src/ai/wsi_ai/runtime/paths.py` (must show exactly one commit, the 05-04 one) |
| XR-12 (MED) exit codes | held lease -> exit 5; missing cache -> exit 6; distinct reason codes; never CPU | `test_gpu_busy_exit_5`, `test_missing_features_exit_6`, `test_prepare_features_gpu_busy_exit_5`, `test_prepare_features_lease_off_with_cuda_exit_2`; (R+) `test_missing_features_stderr_has_no_slide_ids` (SF-6) | `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest -q tests/test_train_mil_contracts.py tests/test_gpu_lease_cli.py -k "exit"`; docs check `grep -nE 'exit.{0,12}75|75.{0,12}gpu_busy' .planning/phases/16-*/16-CONTEXT.md` returns only the "not used" sentence (verified at 16-CONTEXT:379,722) |
| XR-19 (LOW) stale status | authoritative inventory matches disk; historical status not consumed | no code test | `test ! -e "$REPO/.planning/phases/_context_status.json"` (verified absent this session); `grep -n "_context_status" "$REPO/.planning/STATE.md"` shows only the "historical" note; optional `gsd-tools query validate health` |

### Sampling Rate

- **Per task commit:** the plan's targeted test files (table above); never an unfiltered full suite mid-plan except the plan's final "Full suites" task.
- **Pin-first rule (hard):** each plan's first task writes its pins/literals and runs them **green on unmodified code** - 05-01 `test_make_split_assignments_pinned`; 05-02 `test_contract_regression_pins.py` (fingerprint/feature-id/inference-id pins); 05-03 `test_default_config_history_unchanged`.
- **Per plan (wave) merge:** the plan's `Verify` block verbatim from CONTEXT (4 suites + torch-free import check).
- **Before `/gsd-verify-work`:** all five suites green, `test_api_process_does_not_import_torch` green, `git check-ignore -q data/eval_locks/t/x.json && git check-ignore -q data/jobs/gpu.lock.json`, and either `gpu_lease_live.json` with `passed: true` or RUN-01 recorded as I+S with the reason.
- **Never during the live check (task 13):** no suite, no CUDA test (`test_cuda_*`), no other GPU app - the 4 GB GPU is the thing being measured.
- **Max feedback latency:** targeted single-file runs; not measured.

### Wave 0 Gaps

- [ ] `src/ai/tests/test_labels_sites_folds.py`, `test_cv_splits.py` (05-01)
- [ ] `src/ai/tests/test_checkpoint_v11.py`, `test_multipart_bags.py`, `test_contract_regression_pins.py`; one added test in `test_inference.py` (05-02)
- [ ] `src/ai/tests/test_eval_metrics_ext.py`, `test_calibration.py`, `test_uncertainty.py`, `test_stats.py`, `test_eval_protocol_template.py`, `test_run_manifest.py`, `test_test_lock.py`, `test_runtime_paths.py`, `test_gpu_lease.py`, `test_gpu_session.py`, `test_device_headroom.py`, `test_worker_gpu_arbitration.py`, `fake_ollama.py` (05-04)
- [ ] `src/backend/tests/test_paths_parity.py` (05-04); `experiments/tests/test_gpu_lease_cli.py` (05-04)
- [ ] `src/ai/tests/test_trainer_scheduler.py`, `test_training_runner.py`; `experiments/tests/test_train_mil_contracts.py` (05-03)
- [ ] `_isolate_wsi_env` autouse in `src/ai/tests/conftest.py`, `src/backend/tests/conftest.py`, and **extension** of Phase 4's `experiments/tests/conftest.py` (05-04; SF-7)
- [ ] Framework install: none (pytest/vitest/Playwright exist; scipy only needs the `pyproject.toml` declaration)

*Manual-only (justified):* the RUN-01 live check (real GPU + Ollama + user approval); review of `eval_protocol.yaml` by the user (CONTEXT `<user_actions>` 4).

## Security Domain

> `security_enforcement` is enabled (absent/`true`), ASVS level 1, block on `high` (config verified).

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | no | no auth surface in this phase |
| V3 Session Management | no | - |
| V4 Access Control | yes (integrity control, advisory) | `TestLock` refusal rules (`new_test_access_requires_reason`, `reason_too_short`, `first_access_requires_confirmation`); lock files are advisory, not a tamper-proof boundary - document |
| V5 Input Validation | yes | regexes: `TASK_ID_PATTERN`, 64-hex `test_set_sha256`, `SITE_ID_PATTERN`, run-id pattern, `^pat_[0-9a-f]{16}$`; `CVConfig`/`TrainingConfig`/protocol validation; `exact_max_n` cap (<= 20) so `2^n` enumeration cannot be requested; `n_boot` upper bound |
| V6 Cryptography | yes (hashing only) | `hashlib.sha256` (never hand-rolled); no secrets handled |
| V8 Data Protection | yes | no raw patient ids in `cv_split.json`/reports/errors (`patient_key`); `assert_no_absolute_paths` on manifests; closed-schema committed JSON (R-43) |
| V12 Files/Resources | yes | atomic write (tmp + `os.replace`); `assert_run_dir_allowed` (resolved, symlink-following, strictly inside `experiments_runs_dir()`); `resolve_run_dir` direct-child rule; lock paths built only from validated components |
| V14 Configuration | yes | absolute-only `WSI_*` directories (`PathConfigError`); `resolve_ollama_host` loopback http(s) only |

### Known Threat Patterns for this stack

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Path traversal via `task_id`, `test_set_sha256`, run id, `model_id` | Tampering | regex-validate before building any path (D-39, D-01) |
| Symlink / `..` escape of run dir | Tampering | `Path.resolve()` then containment check (`test_assert_run_dir_allowed_inside_outside_symlink`) |
| SSRF / host injection through `WSI_OLLAMA_HOST` or `--ollama-host` | Spoofing/Info disclosure | loopback-only allow-list (`127.0.0.1`, `localhost`, `::1`), scheme http/https, no redirects followed to other hosts; bypass proxy env (P14) |
| Unsafe deserialisation of weights | Tampering/EoP | existing `torch.load(weights_only=True)` + sha256 check retained by the factory path; YAML only via `yaml.safe_load` |
| Information disclosure through error text/JSON (paths, raw ids, internal ids) | Info disclosure | `PathLeakError`, `patient_key`, user-safe `classify_error` messages, closed-schema live JSON (R-43) |
| Lost update / race on lock file | Tampering/Repudiation | `FileLock(<path>.lock)` around every read-modify-write + atomic replace; `test_concurrent_acquirers_no_lost_update` |
| Resource exhaustion (long lease wait, 2^n enumeration, huge bootstrap) | DoS | `wait_s` default 1800 with `on_wait` progress; `exact_max_n` cap; bounded `n_boot` |
| Test-set double use (integrity) | Repudiation | content-keyed lock + counted access + reason (EVL-02) |
| Absolute path in committed artifacts | Info disclosure | `assert_no_absolute_paths`; hygiene tests |

## Sources

### Primary (HIGH confidence)
- Repository source read this session: `src/ai/wsi_ai/{tasks,models,training,inference,features,runtime,evaluation,workers}/*`, `experiments/{train_mil,prepare_features,register_model}.py`, `experiments/benchmarks/benchmark_feature_extraction.py`, `experiments/tests/test_experiment_scripts.py`, `src/ai/tests/{conftest,test_training,test_worker,test_abmil_and_checkpoint,test_metrics_and_device,test_tasks_and_splits}.py`, `src/backend/app/{core/config,main}.py`, `src/backend/app/services/{job_service,analysis_service}.py`, `src/backend/tests/conftest.py`, `src/frontend/tests/browser/global.setup.ts`, `.planning/{config.json,STATE.md,REQUIREMENTS.md,ROADMAP.md,research/SUMMARY.md}`, `05-CONTEXT.md`, `05-REVIEWS.md`, `04-VALIDATION.md`, `04-RESEARCH.md`, cross-phase contexts 07/08/16 (grep).
- Scratch-venv executions (numpy 2.5.3, scipy 1.18.1, scikit-learn 1.9.1, torch 2.14.1+cpu): every `<specifics>` reference value; the four pins; ReduceLROnPlateau scenarios; site-greedy prototypes; ECE edge cases; temperature-fit recovery and bounds; `torch.save` byte non-determinism; exact-permutation timing.
- Windows probes: `os.kill(pid, 0)`, loopback refused-connect timing, `nvidia-smi` output format.

### Secondary (MEDIUM confidence)
- Context7 `/pytorch/pytorch` (ReduceLROnPlateau constructor + `step`), `/websites/scikit-learn_stable` (StratifiedGroupKFold notes), `/ollama/ollama` (`/api/ps`, unload with `keep_alive: 0`), `/websites/numpy_doc_stable` (Generator vs RandomState compatibility), `/scipy/scipy` (`minimize_scalar` bounded).
- man7.org flock(2) (independent descriptors in one process; release on close/exit; NFS emulation) and proc_pid_stat(5) (field 22 starttime in clock ticks).
- github.com/python/cpython/issues/87995 and github.com/WASasquatch/was-node-suite-comfyui/issues/594 (mappingproxy default on 3.11).

### Tertiary (LOW confidence - flagged `[ASSUMED]` in the Assumptions Log)
- Embedding-model unload through `/api/generate`; flock on the data volume; Linux loopback refusal latency; `comm` parsing in `/proc`.

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH - no new runtime dependency; versions run in the scratch venv; CONTEXT measurements agree.
- Architecture / codebase state: HIGH - every anchor re-read at HEAD; Phase 4 not executed so lines may shift.
- Reference values: HIGH - all re-computed independently.
- Library semantics: MEDIUM-HIGH - torch/scipy/numpy behaviours executed; Ollama and Linux-only primitives from docs.
- Pitfalls: HIGH for the VERIFIED items; LOW for the five `[ASSUMED]` ones.

**Research date:** 2026-10-06
**Valid until:** 2026-11-05 (stable stack; re-check line anchors immediately after Phase 4 executes and re-run the four pin computations)
