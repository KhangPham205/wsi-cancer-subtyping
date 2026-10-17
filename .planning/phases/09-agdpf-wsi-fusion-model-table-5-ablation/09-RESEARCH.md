# Phase 9: AGDPF-WSI fusion model & Table-5 ablation - Research

**Researched:** 2026-10-17
**Domain:** Dual-branch frozen-feature MIL (PyTorch) + multi-encoder inference path + repeated-CV ablation protocol with paired statistics, registry/deployment, and site-effect sensitivity. Almost entirely in-repo work on top of Phases 5-8; no new external packages.
**Confidence:** HIGH for every consumed-interface finding (each symbol below was opened with Read/grep/execution this session); MEDIUM for runtime estimates (derived from measured Phase 7/8 numbers, not from Phase 9 runs).

## User Constraints (from CONTEXT.md)

> `09-CONTEXT.md` is 1049 lines (about 56k tokens). It is NOT copied in full here; the planner reads it directly and it stays authoritative. What follows is (a) an index of the locked decisions with their numbers, (b) the "Claude's Discretion" and "Deferred Ideas" sections verbatim, and (c) the places where this research found the CONTEXT text to be stale or incomplete (see "Drift Register"). Where a drift item conflicts with a locked decision, the locked decision's *intent* wins and the drift item says how to realise it against the code as it exists.

### Locked Decisions (index; verbatim text in 09-CONTEXT.md `<decisions>`)

| Group | Decisions |
|---|---|
| A. Inputs, honesty, test lock, scheduling | D-01 honesty labels (`TRAINED-ON-REAL` / `SYNTHETIC-TESTED`); D-02 preflight checklist (a)-(j) and exit mapping; D-03 test lock + run-end scan; D-04 per-plan waves and `depends_on` (09-01 wave 1, 09-02 wave 2, 09-03 wave 3) |
| B. Model | D-05 module/constants (`DUAL_PATH_ARCHITECTURE`, `DUAL_PATH_BRANCH_ROLES`, `DUAL_PATH_FUSIONS` in torch-free `checkpoint.py`); D-06 `DualPathABMILConfig(ABMILConfig)`; D-07 forward (LN -> align 768->256 -> concat -> SE gate / residual MLP -> project 512->256 -> gated ABMIL -> linear head); D-08 class and state-dict names; D-09 exact parameter counts; D-10 V6/V7 not implemented |
| C. ABMIL hook | D-11 `_build_instance_encoder`, `_encode`, `forward(..., return_contributions, return_instance_stats)`, `ABMILOutput` fields; D-12 contribution identity and tolerances |
| D. Contract/factory | D-13 `_validate_dual_path`; D-14 factory registration; D-15 cross-branch compatibility via `check_features_compatibility`; D-16 contract content incl. `training.ablation` |
| E. Inference 1.1.0 | D-17 `results.py` bump + single attention reader + `verify_inference_artifacts`; D-18 predictor; D-19 `run_slide_inference`; D-20 `attention.h5` 1.1; D-21 `result.json` 1.1.0 keys |
| F. Worker/backend/frontend | D-22 worker; D-23 backend schema/service (`fusion`, `deployed`); D-24 minimal frontend (deployed model is the default, explicit selection wins) |
| G. Runner/variants | D-25 variant overrides on the one shared runner (no second runner); D-26 variant table V0-V6; D-27 `ablation_table5.yaml` |
| H. `run_ablation.py` | D-28 CLI, layout, exit codes; D-29 unit execution (repeat -> fold -> variant, one lease per invocation, device decided once); D-30 guards |
| I. Statistics | D-32 `stats_compare.py` semantics (H1-H3 corrected repeated-CV t + Holm; X1/X2 descriptive; paper-style column); D-33 `wording.py`; D-34 REPORT.md |
| J. Refit/registry | D-35 refit V1-V5 (v3 amendment supersedes early stopping); D-36 `refit/frozen_set.json`; D-37 model card 1.1; D-38 `register_model.py --ablation-run --deployed` |
| K. Sensitivity | D-39 patient-grouped split via `build_frozen_split` + `PATIENT_SENSITIVITY_CV_5X3`, `--stage sensitivity`, `site_effect.json` |
| L. Budget | D-40 `--estimate`, 36 h threshold, reductions as run-level overrides only |
| M. Docs/ADRs | D-41 docs + three ADRs (never ADR-25) |
| N. Reconciliation | D-42 one TestLock key (`test_set_sha256`); D-43 one split, Phase 5 I/O; D-44 pipeline-version hand-off fixture; D-45 exit/reason codes |

Amendment 2026-10 (protocol v3, ADR-38) is part of the locked text: protocol sha prefix `bc8594450a82`, D-35's early stopping on `split.refit.inner_val` is replaced by the fixed-epoch refit rule for every Phase 9 refit, `refit_rule.evaluate_refit_guard` must pass before registration (exit 9 otherwise), registration refuses a held-out access count other than 0, V0 is never refit.

### Claude's Discretion (verbatim from CONTEXT.md)

- Internal helper names and layout inside `dual_path.py`, `run_ablation.py` and `stats_compare.py`, as long as the public names above are kept. Progress/log format. Whether `stats_compare` also writes CSV copies.
- Implementing V6 `LateFusionDualPathABMIL` (694,564 params; mean of the two branch attentions; `supports_class_contribution=False`; never deployed), only if 09-01 finishes early. It runs in the ablation only if D-40 leaves budget, and it is descriptive.
- An optional OOF channel-gate summary for V4 (`variants/V4/cv/gate_summary.json`, labelled "channel-gate summary, not importance").
- Test-fixture design: reuse Phase 8's synthetic multi-encoder fixture or add `synthetic_encoder_triplet` to `src/ai/tests/conftest.py`. Either way, every tiny encoder in a multi-part test uses `resize_backend="torch"` or `resize_to=None` (D-19).
- REPORT.md layout and column order.

### Deferred Ideas (OUT OF SCOPE; verbatim from CONTEXT.md)

- **Phase 16:**
  - test-set evaluation of the refit set;
  - McNemar and the ΔAUC bootstrap;
  - test calibration and strata;
  - attention randomisation, deletion and stability checks;
  - the channel-gate branch-share summary on test;
  - the model-card test metrics.
- **Phase 10:** heatmap and contribution-layer rendering, the "most LUAD/LUSC-supporting" gallery tabs, `GET /api/models/{id}/card`, the Screening tab and ModelCard UI, and an optional channel-gate overlay.
- **Phase 14:** priority-aware lease yielding in training CLIs at unit boundaries. This needs each unit in a fresh subprocess, because Phase 9 holds one lease per invocation (D-29).
- **Phase 18 / v2:** an fp16 feature-cache format or an in-RAM per-fold bag cache, only if measured I/O dominates.
- **v2 or optional:**
  - V6 late fusion, if not done at discretion; V7 Swin 2×2 (needs the unregistered `swin_tiny_in22k_imagenet_avg2x2` spec); F-a/F-b/F-c fusion variants;
  - extra V4 init seeds; the grad-accumulation-16 sensitivity run; paired DeLong on pooled OOF; risk–coverage;
  - pathology foundation encoders (V2-01), CPTAC (V2-02), a 300-patient cohort (V2-03), a patient-level unit (V2-10).

<phase_requirements>
## Phase Requirements

| ID | Description (REQUIREMENTS.md) | Research Support |
|----|-------------|------------------|
| FUS-01 (I,S) | `dual_path_abmil` implements V1-V5 (V6 optional) with chunked = unchunked and "signal only in branch 2" tests; contract validation rejects branches from different extractions | Parameter counts D-09 re-derived and matched (V0 328,835; V1/V2 330,627; V3 594,563; V4/V5 627,875). `cross_part_problems` already exists and already checks the right keys, so D-15 needs only dual-path tests. LayerNorm invariance and the "signal on dims 0-3 survives" claim were reproduced by execution. Gaps: `SUPPORTED_ARCHITECTURES` is still `("abmil",)`, `abmil.py` has no hook yet |
| FUS-02 (I,S,R) | Multi-encoder inference end to end with `class_contribution` rows summing to logits, single `INFERENCE_PIPELINE_VERSION` bump | Pipeline guard, API guard, single-part `validate_features` and the `"1.0.0"` pins are all located (see Interface Table B/C). Post-bump golden id for the Phase 5 pin inputs computed: `inf_0709addf0dadecc1` (pre-bump `inf_ec4db68eb1718257` reproduced). Real closure needs V4 registered (09-03) |
| FUS-03 (L) | `run_ablation.py` runs V0-V5 on identical frozen folds with R-11 config; stats with corrected CI, Holm, d_z, W/T/L, labelled paper-style column | All statistic primitives already exist in `wsi_ai.evaluation.stats` under names listed in Interface Table A. Phase 7 CLIs are single-variant and need nested-run support (Drift DR-03). Protocol v3 pins `tie_tolerance: 0.0` (not 1e-12) |
| FUS-04 (L,R) | Pre-registered V4 refit, calibrated, registered `deployed`; V1-V5 all registered; frozen set of registered checkpoints | `refit_model.py` is already generic by config and enforces the v3 rule, guard and exit 9. Gaps: `run_refit` does not carry `training.ablation`, `register_model.py` has no `--ablation-run/--deployed`, card builder lacks `ablation`/`deployment`, and 07-REVIEW CR-01 must be fixed before registering five more models |
| FUS-05 (L) | Institution-grouped vs patient-grouped CV for V0/V4, descriptive | Library hook `build_frozen_split(..., sensitivity=True)` exists; CLI flags do not. `analyze_cv`/`confounder_baselines`/`check_preregistration` all assume a site-preserved split and will refuse a patient-grouped run (Drift DR-04, DR-05) |
</phase_requirements>

## Summary

Phase 9 is a consumer phase. Everything it builds sits on Phase 5 contracts, Phase 7 CLIs/modules and Phase 8 extraction, all of which are executed, committed and (Phases 5-7) verified. The reconciled contract text in CONTEXT (R-41/R-47, D-42..D-45) matches the implemented Phase 5/7 contracts on every point the cross-AI review raised: the TestLock key is `test_set_sha256`, one `make_cv_split` call with `SITE_CV_5X3`, `CVContext(TrainingContext)` with `model_config` as a read-only alias of `model_overrides`, and the 07 D-05 exit table. The CONTEXT's symbol names are largely accurate, but its line numbers are stale (re-locate by symbol, as CONTEXT itself warns) and, more importantly, its *integration assumptions about the Phase 7 CLIs* are wrong in 13 concrete ways (Drift Register). Seven of them are execution-blocking for a literal reading of 09-03 (nested `variants/<V>` runs are refused by three CLIs; `recipe_problems` rejects dual-path knobs placed in `cfg["model"]`; `check_preregistration`, `confounder_baselines` and `verify_cv_mapping` all reject a patient-grouped sensitivity run; `freeze_cv_split.py` has none of the sensitivity flags; `run_refit` drops `training.ablation`; the run manifest's core keys are immutable after write).

Phase 8 state: all code Phase 9 consumes is in the tree (ENCODER_SPECS entries, `extract_features_multi`, `encoder_ids` in the API, the two guards to be removed, `verify_cohort_features`/`write_cohort_features`, `make_tiny_encoder` keywords, weights installed with the ConvNeXtV2 licence accepted). The only pending dependency is data: plan 08-03 (the cohort extraction) was observed *running* on this host (started 20:44 local, 27/150 slides done at 21:08, no `cohort_features_v1.json` yet). 09-01/09-02-style work (code, synthetic fixtures) can proceed now; every real-data Phase 9 stage is gated on `cohort_features_v1.json` reaching N/N. Runtime is not a risk: Phase 7's own committed projection for the whole Phase 9 compute is 9.0 h (126 units x 171.6 s x 1.5) against a 36 h budget, and the measured warm V0 median is 99.8 s per unit (5.2 h on the same formula). Analysis (bootstrap + probes) is the less certain cost: V0's analysis took about 50 minutes.

**Primary recommendation:** Plan Phase 9 as roughly 20-24 fine-grained plans in five waves (synthetic code first; real-data last), insert a small "Phase 7 module extensions" group (nested run refs, sensitivity-aware preregistration/bias, `--skip-probes` + two-encoder pooling, `training.ablation` in `run_refit`, freeze-CLI sensitivity flags, register/card extensions and the 07-REVIEW CR-01/WR-02/WR-05 fixes) *before* `run_ablation.py` is written, keep dual-path model knobs out of `cfg["model"]`, and drive the existing Phase 7 library functions from `run_ablation.py` with `cfg_path` = the tracked `ablation_table5.yaml` and `cfg_bytes` = the materialised per-variant config.

## Project Constraints (from CLAUDE.md / AGENTS.md)

CLAUDE.md only redirects to AGENTS.md, `docs/TODO.md` and the key docs. No `.claude/skills` or `.agents/skills` directory exists. Actionable directives from AGENTS.md (read this session) that bind this phase:

- Verify code before modifying; docs are navigation aids, not proof. If code and docs disagree, inspect code, fix the discrepancy, update docs.
- One implementation: algorithms/models live in `wsi_ai`; backend orchestrates, `experiments/` imports. The FastAPI process must not import torch (tested: `test_api_process_does_not_import_torch`, now at `src/backend/tests/test_analysis_api.py:454`).
- Heavy AI work runs only in worker processes; max 1 concurrent by default.
- IDs, never paths, in APIs (`slide_id`, `extraction_id`, `feature_id`, `model_id`, `inference_id`, `job_id`).
- Feature caches are keyed by slide version + manifest fingerprint + encoder weights + preprocessing; row i == manifest row i.
- Models only from the trusted registry (`WSI_MODELS_DIR`), `weights_only` loading, contract-checked. No trained model -> "Model unavailable - training/checkpoint required."
- Labels: explicit task config + validated CSV; patient-grouped splits; test set evaluated once. Synthetic fixtures must never be reported as performance.
- TCGA names/paths never exposed; outputs use `patient_key`; public payloads go through `wsi_ai.privacy`. Barcodes, GDC UUIDs and slide file names live only under `data/raw/tcga_nsclc/**` and in memory.
- Paths come from `WSI_*` (absolute only) or the repo root (`wsi_ai.runtime.paths`); never CWD-relative.
- Every GPU consumer holds the lease (`gpu_session`: lease, unload Ollama, headroom, CUDA init); `gpu_busy` (exit 5), never a silent CPU fallback.
- Never commit secrets, patient data, slides, embeddings or checkpoints. After a milestone update `docs/TODO.md` and only the docs affected; one source of truth per topic.
- Test commands: see Validation Architecture.

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| Dual-branch fusion model, class contributions | AI package `wsi_ai.models` (worker/experiments process, torch) | - | Algorithms live in `wsi_ai`; the API must stay torch-free |
| Contract 1.1 validation for `dual_path_abmil` | AI package, torch-free (`checkpoint.py`) | Backend (lists models) | Validator runs inside the API process, so it may only read dicts |
| Multi-encoder feature reuse/extraction at predict time | Worker process (`run_slide_inference`) | Backend (computes ids, submits one job) | Heavy work and CUDA stay in workers; API only hashes ids |
| `attention.h5` / `result.json` 1.1 artifacts | Worker (writer) | Backend/API (reader of `result.json`; `attention.h5` reader is torch-free `results.py`) | One torch-free reader, never two (D-17) |
| Deployed-model default | Backend (`ModelInfo.deployed` from the card) | Frontend (default selection, user choice wins) | Registry order is alphabetical, so the backend must say which model is deployed |
| Ablation orchestration, one lease per invocation | `experiments/run_ablation.py` (CLI process) | `wsi_ai.training.runner` (unit training) | Orchestration is a CLI; training is the single Phase 5 runner |
| Statistics, wording | `wsi_ai.evaluation` (torch-free library) | `experiments/stats_compare.py` (aggregation only) | R-36: one statistics implementation |
| Test lock / split integrity | `wsi_ai.evaluation.test_lock` + `wsi_ai.tasks.splits` | `experiments/cv_common.py` | Phase 5 owns the key; Phase 9 only reads |
| Registration, model card, frozen set | `experiments/register_model.py` + `wsi_ai.models.model_card` | Registry directory | One-way, sha-bound (R-29) |
| Sensitivity split | `wsi_ai.tasks.cv_freeze` via `experiments/freeze_cv_split.py` | Phase 5 `write_cv_split` | Phase 9 never calls `make_cv_split` itself |

## Standard Stack

No new packages are installed in this phase (CONTEXT user action 6; confirmed: nothing in `src/ai/pyproject.toml` needs to change). Versions below were read from the project venv this session.

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| PyTorch | 2.14.0+cu130 [VERIFIED: `import torch` in `src/backend/.venv`] | Model, training, inference | Already the project stack; `[ml]` extra |
| NumPy | 2.5.3 [VERIFIED: venv] | OOF rows, stats arrays | Existing |
| SciPy | 1.18.1 [VERIFIED: venv] | `t` distribution inside `wsi_ai.evaluation.stats` | Existing; stats library owns it |
| h5py | 3.16.0 [VERIFIED: venv] | `attention.h5`, feature caches | Existing; imported inside functions only in torch-free modules |
| PyYAML | 6.0.3 [VERIFIED: venv] | `ablation_table5.yaml`, protocol | Existing |
| timm | 1.0.30 [VERIFIED: venv] | Only for Phase 8 extraction; Phase 9 does not import it | Already pinned `[ml]` `timm>=1.0.30,<1.1` |

### Supporting
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| pytest | 9.1.1 [VERIFIED: venv] | All three Python suites | Always |
| FastAPI / Pydantic | 0.141.1 / 2.13.5 [VERIFIED: venv] | New optional response fields | D-23 additive fields |
| vitest / Playwright / tsc / vite | repo `package.json` | Frontend tests | D-24 |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| A new `fusion.py` / `fusion_abmil` architecture | `dual_path.py` + `dual_path_abmil` | Locked (R-07). Do not revisit |
| A second training loop for variants | Per-variant `dataclasses.replace(base_ctx, ...)` over Phase 5 `run_training` | Locked (D-25/XR-03) |
| New statistics code | `wsi_ai.evaluation.stats` | Locked (R-36); a missing primitive is added there with a reference test |

**Installation:** none. Use the project venv: `src/backend/.venv/bin/python` (Python 3.12.3). The system `python3` is 3.14.6 and lacks the stack; never use it for repo code. [VERIFIED: `python3 --version`, `.venv/bin/python --version`]

**Version verification:** versions above are from the installed environment, not from a registry lookup, because no package is added.

## Package Legitimacy Audit

No external packages are installed or recommended in this phase, so the registry legitimacy gate does not apply (CONTEXT user action 6 forbids installs; every library above is already pinned in `src/ai/pyproject.toml`).

**Packages removed due to [SLOP] verdict:** none
**Packages flagged as suspicious [SUS]:** none

## Consumed-Interface Verification Table

Legend: MATCH = exists as CONTEXT describes; MOVED = exists, line numbers differ (re-locate by symbol); DRIFT = exists but differently from CONTEXT (action needed); GAP = CONTEXT assumes it, it does not exist (or Phase 9 must create it as planned); PENDING = produced by work still in flight. All paths are repo-relative. Quotes are verbatim.

### A. Phase 5 contracts and libraries

| # | CONTEXT claim | Evidence in code | Verdict | Planner action |
|---|---|---|---|---|
| A1 | `SITE_CV_5X3` is the R-41 primary config | `src/ai/wsi_ai/tasks/splits.py:397-406`: `SITE_CV_5X3 = CVConfig(grouping="site", n_folds=5, n_repeats=3, fold_columns=("fold", None, None), inner_val_fraction=0.15, seed=1337, fold_class_balance_tolerance=2, fold_size_tolerance=0.25,)` | MATCH | Assert `split.config == SITE_CV_5X3` in preflight (D-02(b)) |
| A2 | `PATIENT_SENSITIVITY_CV_5X3` | `splits.py:407-409`: `dataclasses.replace(SITE_CV_5X3, grouping="patient", test_strategy="predefined", fold_columns=None)` | MATCH | Import it; never spell the config |
| A3 | No `strategy` / `fold_column` / `inner_fraction` on `CVConfig` | `splits.py:241-243` docstring: "There is deliberately no ``strategy``, ``fold_column`` or ``inner_fraction`` field." | MATCH | Keep the D-43 source-grep test |
| A4 | `CVConfig.from_protocol_cv(cv_block, sensitivity=)` | `splits.py:318`: `def from_protocol_cv(cls, cv_block: Mapping[str, Any], *, sensitivity: bool = False) -> CVConfig:` | MATCH | - |
| A5 | `write_cv_split` / `load_cv_split` / `test_set_sha256` | `splits.py:1229`, `:1257`, `:437`; `write_cv_split(path, split, dataset, *, extra=None, overwrite=False, sha256_sidecar=True)` | MATCH | `extra` is the only extension point; `load_cv_split` loads `extra` as `split.extra` |
| A6 | `CrossValidationSplit.fold(r,k)` -> train, inner_val, val, `unit_seed`; `refit` split | `splits.py:446-` `CVFold(repeat, fold, unit_seed, fold_source, train, inner_val, val)`; `RefitSplit(seed, train, inner_val)` | MATCH | - |
| A7 | TestLock keyed by `test_set_sha256` via `from_cv_split_dict` | `src/ai/wsi_ai/evaluation/test_lock.py:1-8` docstring: "The lock file is ``<eval_locks_dir()>/<task_id>/<test_set_sha256>.json`` where ``test_set_sha256`` is the cv-split ``test.slide_ids_sha256``"; `:114` `def from_cv_split_dict(cls, cv_split: Mapping, *, root: Path | None = None) -> TestLock:`; `:134` `access_count()`; CLI `main` `status --cv-split` at `:254` | MATCH | Read-only use. A missing lock file yields count 0 (`_read` returns None); `data/eval_locks/` does not exist on this host today [VERIFIED: `ls data/eval_locks`] |
| A8 | `TrainingContext` fields | `src/ai/wsi_ai/training/runner.py:96-113`: `architecture: str = "abmil"`, `model_overrides: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))`, `extraction_ids: Mapping[str, str] \| None = None`, `missing_features: str = "error"`, `encoder_roles: tuple[str, ...] \| None = None` | MATCH | - |
| A9 | `run_training` builds `{in_dim, num_classes, **model_overrides}` | `runner.py:302`: `model_config: dict[str, Any] = {"in_dim": embedding_dim, "num_classes": task.num_classes, **dict(ctx.model_overrides)}` | MATCH | Phase 9 must not supply `in_dim`/`num_classes` (D-25) |
| A10 | `training_meta` is merged into the contract `training` block | `runner.py:344-345`: `if training_meta:` / `training.update(dict(training_meta))` | MATCH | Mechanism for `training.ablation` exists |
| A11 | Multi-part bags, one keep set across parts, pins | `src/ai/wsi_ai/training/bag_dataset.py` `resolve_bags(..., *, extraction_ids=None)`, `_pick_group` (one `(extraction_id, manifest_fingerprint)` group), `FeatureBagDataset.__getitem__` ("One keep set is shared by all parts of a bag.") | MATCH | Note the epoch cost: `__getitem__` loads the full `[N, D]` of every part before sub-sampling (see Pitfall 11) |
| A12 | `check_features_compatibility(contract, manifests)` and the cross-part rule | `src/ai/wsi_ai/models/checkpoint.py:308`; `:353` `CROSS_PART_IDENTITY_KEYS = ("slide_id", "slide_version", "extraction_id", "manifest_fingerprint")`; `:356` `cross_part_problems` also compares `patch_count` | MATCH (better than CONTEXT) | D-15's "add the rule only if Phase 5 lacks it" resolves to: do not add it; add dual-path tests only |
| A13 | Contract 1.1: `encoders[]` with `role`/`license`, legacy `encoder` mirrors `encoders[0]`, `calibration` block | `checkpoint.py:205-258` `_validate_v11`; `:52` `ENCODER_ENTRY_KEYS = ("role", *ENCODER_IDENTITY_KEYS, "embedding_dim", "license")` | MATCH | - |
| A14 | `SUPPORTED_ARCHITECTURES` gains `dual_path_abmil` | `checkpoint.py:45`: `SUPPORTED_ARCHITECTURES = ("abmil",)` | GAP (planned) | Update together with factory registration (`test_supported_architectures_all_registered` in `src/ai/tests/test_checkpoint_v11.py:77`) |
| A15 | Factory `build_model` + `register_architecture` | `src/ai/wsi_ai/models/factory.py:23-25` `ARCHITECTURES` holds only `"abmil"`; `:52` `build_model`; registration is a lazy `"module:Class"` string | MATCH | Register `("wsi_ai.models.dual_path:DualPathABMIL", "wsi_ai.models.dual_path:DualPathABMILConfig")` |
| A16 | `load_checkpoint` dispatches through the factory, strict load | `checkpoint.py:445` `model = build_model(contract.architecture, contract.model_config)`; `:442` `torch.load(..., weights_only=True)` | MATCH | - |
| A17 | `wsi_ai.evaluation.stats` primitives | `src/ai/wsi_ai/evaluation/stats.py`: `corrected_repeated_cv_ttest(differences, test_train_ratio, *, confidence, alternative) -> TTestResult(statistic, df, p_value, mean, variance, correction_factor, n, alternative, reason)`; `corrected_cv_mean_ci(values, test_train_ratio, *, confidence) -> MeanCI`; `holm_adjust` (None passes through, excluded from m); `dz_effect_size(differences) -> (value, reason)`; `win_tie_loss(differences, *, tie_tolerance=0.0) -> {"win","tie","loss"}`; `welch_ttest`; `cohens_d_pooled`; `paper_style_comparison(a, b)`; `PAPER_STYLE_LABEL`; `cluster_bootstrap` | MATCH | D-32 field names differ from return keys (statistic/p_value vs t/p_raw; win/tie/loss vs wins/ties/losses): map in `stats_compare.py` |
| A18 | `GpuLease`, `gpu_session`, `GPU_BUSY_EXIT_CODE` | `src/ai/wsi_ai/runtime/gpu_session.py:49` `GPU_BUSY_EXIT_CODE = 5`; `gpu_lease.py:133` `class GpuLease`, `:223` `update_holder(self, *, progress: dict \| None = None)`; `gpu_session.py:102` `gpu_session(...)`, `:157` `validate_lease_mode`, `:162` `add_gpu_lease_arguments` | MATCH | - |
| A19 | `wsi_ai.runtime.paths` helpers | `src/ai/wsi_ai/runtime/paths.py`: `experiments_runs_dir`, `eval_locks_dir`, `splits_dir`, `models_dir`, `processed_dir`, `gpu_lock_path`, `assert_run_dir_allowed` (nested OK), `resolve_run_dir` (DIRECT child only) | MATCH | See DR-03 |
| A20 | `patient_key`, `wsi_ai.privacy` | `wsi_ai/tasks/labels.py` `patient_key`; `LabeledDataset.patient_key(sample)` used by `runner._oof_rows`; `wsi_ai.privacy.assert_public_payload_clean` used by runner/CLIs | MATCH | - |
| A21 | Phase 5 `ABMIL` hook state | `src/ai/wsi_ai/models/abmil.py` (119 lines) is unchanged: `instance_encoder = nn.Sequential(...)` built inline, `ABMILOutput(logits, attention, bag_embedding)`, `forward(bag, instance_chunk_size=None)` | GAP (planned) | 09-01 Task 1; keep key names `instance_encoder.0.*` |

### B. Phase 7 modules and CLIs (the highest-risk consumed surface)

| # | CONTEXT claim | Evidence in code | Verdict | Planner action |
|---|---|---|---|---|
| B1 | `CVContext(TrainingContext)` with `cfg`, `test_ids`, `test_policy`, `lease`; `model_config` is `model_overrides` | `runner.py:419-436`: fields `cfg`, `test_ids: frozenset[str]`, `test_policy: str = "locked"`, `lease`; `@property def model_config(self) -> Mapping[str, Any]: return self.model_overrides` | MATCH | `dataclasses.replace(base_ctx, architecture=..., selectors=..., encoder_roles=..., model_overrides=...)` is valid on this frozen dataclass |
| B2 | `run_cv_unit(CVUnitSpec, CVContext)`; merges `ctx.cfg["ablation"]` into `training_meta` | `runner.py:541` `run_cv_unit(spec, ctx, *, log=print)`; `:564-566`: `training_meta: dict[str, Any] = {"cv": cv_meta}` / `if ctx.cfg.get("ablation"):` / `training_meta["ablation"] = ctx.cfg["ablation"]`; `CVUnitSpec(variant, repeat, fold, train_ids, inner_val_ids, outer_val_ids, seed, learning_rate, model_id, unit_dir)` at `:441`; `cfg` must carry `cv_provenance` with `cv_split_sha256`, `test_set_sha256`, `eval_protocol_sha256` (`:483-487`) | MATCH | The "additive change if absent" in D-25 is already done for CV units |
| B3 | `run_refit` merges the same `ablation` block | `runner.py:631` signature `run_refit(ctx, split, *, model_id, learning_rate, seed=CV_UNIT_SEED_BASE, calibration, out_dir, training_cv, refit_rule, refit_epochs, epochs_source, log=print)`; `training_meta` at `:696` holds only `cv` and `refit` | GAP (DR-06) | Add `ablation` (from `ctx.cfg`) to `run_refit`'s `training_meta` with a test; this is the V1-V5 `training.ablation` path |
| B4 | D-35 refit on `split.refit.inner_val` with early stopping | Superseded by CONTEXT's own v3 amendment. Code: `run_refit` trains exactly `refit_epochs` epochs, `restore_best=False`, raises `RefitRuleError` if history length != E or stopped early (`runner.py:713-718`) | MATCH (amended) | Plans must follow the amendment, not D-35's text |
| B5 | `run_cv_unit` / `run_refit` read the lock only and refuse test ids | `runner.py:518-529` `_refuse_locked_ids`: `if ctx.test_policy != "locked" or not ctx.test_ids:` / `return` (default-open, 07-REVIEW WR-02) | DRIFT | `run_ablation` must assert `ctx.test_ids` is non-empty and `test_policy == "locked"` for every variant context (or fix the guard first) |
| B6 | Exit table 0/1/2/3/4/5/6 (+9) | `experiments/cv_common.py:89-96`: `EXIT_OK = 0`, `EXIT_ITEMS_FAILED = 1`, `EXIT_CONFIG = 2`, `EXIT_INTEGRITY = 3`, `EXIT_TEST_REFUSED = 4`, `EXIT_GPU_BUSY = GPU_BUSY_EXIT_CODE`, `EXIT_MISSING_FEATURES = 6`, `EXIT_REFIT_UNINFORMATIVE = 9` | MATCH | Import these; never redefine |
| B7 | Variant run dirs "accepted by `analyze_cv` / `run_refit` / `register_model`" | `cv_common.py:103` `CV_MANIFEST_KIND = "cv_v0"`; `load_completed_cv_run` (`:1146`) refuses any other `kind`, a non-complete status, `test_ids_absent is not True`, a non-integer-0 access count; `analyze_cv.py:357` `run_dir = resolve_run_dir(args.run)`; `refit_model.py:408` `cv_dir = resolve_run_dir(args.cv_run)  # a direct child of the runs dir, else exit 2`; `register_model.py:185` `cv_dir = cv_common.resolve_run_dir(args.cv_run)` while `:186` uses `cv_common.resolve_run_ref(args.refit_run)` | DRIFT (DR-03) | Switch the three CV-run resolvers to `cv_common.resolve_run_ref` (exists at `cv_common.py:1097`, docstring: "a deeper path (Phase 9 ``refit/<V>``) via :func:`assert_run_dir_allowed`") |
| B8 | Per-variant config goes through Phase 7 loaders | `cv_common.load_cv_config` requires `run_kind == "cv"` and the key set `_REQUIRED_KEYS` (`:114-118`), refuses `training.learning_rate`, refuses `missing_features: skip` for trained provenance, requires `architecture in supported_architectures()` | DRIFT | D-27's `run_kind: ablation` file cannot be passed to it; `run_ablation` must materialise a `run_kind: cv` dict per variant (this is also what `variants/<V>/config.yaml` must be so that `analyze_cv`/`load_run_task` can reload it) |
| B9 | Multi-encoder `features.encoders` list with roles | `cv_common.py:185` `encoder_entries`: supports `features.encoders: [{role, encoder_id, encoder_weights_dir}]` or the legacy style, refusing both; `build_selectors` (`:485`) returns `(selectors, roles)`; synthetic provenance matches on encoder id + patch signature only (`:454-482`) | MATCH | Reuse for V1-V5 selectors |
| B10 | `load_cv_inputs(cfg, cfg_path, *, cfg_bytes=None)` verifies split, registry, pins | `cv_common.py:347-433`; `cfg_bytes` replaces the bytes read from `cfg_path` so file refs resolve against the original location while the sha is that of the copy (used by `analyze_cv.load_run_inputs`, `analyze_cv.py:205`) | MATCH | Call with `cfg_path` = tracked `ablation_table5.yaml`, `cfg_bytes` = materialised variant bytes (resolves DR-01/DR-02) |
| B11 | Preflight (a): protocol sha, amendment chain, git-clean | `cv_common.py:807-877` `check_preregistration(mode, inputs, cfg, cfg_path)` ("cv"/"refit"/"pilot_g"): v2 or v3 + `verify_amendment` + `check_shared_hparams` + `verify_cv_mapping`; for real cohorts `recipe_problems` (`:791-804`) compares `cfg["training"]` (device excluded) and `cfg["model"]` with `train_paper_defaults.yaml` and `git_tracked_and_clean` over protocol, config (`cfg_path`) and shared hparams (`:866-871`) | DRIFT (DR-01, DR-02) | Dual-path keys must not live in `cfg["model"]` (would appear as `model.<key>` problems, exit 2); `cfg_path` must be a git-tracked file |
| B12 | Sensitivity run reuses the same preregistration | `check_preregistration` calls `verify_amendment(protocol, split_sha256=inputs.split_sha256, ...)` (`:847`, amendment records the PRIMARY split sha) and requires `extra.get("eval_protocol_sha256") == record.get("from_sha256")` (`:849`, the primary split was frozen under protocol v1; a patient split frozen today records the v3 sha); `verify_cv_mapping(..., split_config=inputs.split.config)` (`:684-699`) requires the protocol's SITE mapping to equal the split's config | DRIFT (DR-04) | Add a split-role parameter (`primary` / `sensitivity`) that checks the sensitivity split against `primary_split_sha256`, `from_protocol_cv(..., sensitivity=True)` and the current protocol sha |
| B13 | `analyze_cv` runs for every variant, probes only for V0/V4, V4 probes on concatenated branch features | `experiments/analyze_cv.py:447-456` parser has `--run --qc-csv --summary-md --n-boot --probe-permutations` only (no `--skip-probes`); `:279-293` `_feature_ids(inputs)` pins `str(entry["feature_id"])` from the `cohort-extractions/1.0` registry (the resnet cache); `src/ai/wsi_ai/evaluation/bias.py:147` `mean_pooled_features(processed_dir, feature_ids: Mapping[str, str])` takes one id per slide | GAP (DR-08) | Add `--skip-probes`; extend pooling to a list of ids per slide taking the encoder `feature_ids` from the Phase 8 `cohort_features_v1.json` registry (`slides[].feature_ids{encoder_id: feat_id}`) |
| B14 | `confounder_baselines` is safe on any split | `bias.py:584-585`: `if site_ok is False:` / `raise ValueError("site baseline is not 0.5 in a site-preserved fold")`; `analyze_cv.compute_bias` converts it to exit 3 "(a site leak)" | DRIFT (DR-04) | A patient-grouped split shares sites across folds, so per-fold site-only AUC is not 0.5; add a keyword (default True) so the sensitivity analysis can report the site-only baseline instead of refusing |
| B15 | Freeze CLI sensitivity flags | `experiments/freeze_cv_split.py:287-291`: only `--task-config --protocol --extractions --out --verify`; `:73` `RUN_ID = "tcga_nsclc_cv_split_v1"` and `:74` `RUN_KIND = "freeze_split"` are module constants shared by freeze and verify. Library: `src/ai/wsi_ai/tasks/cv_freeze.py:180` `build_frozen_split(full_dataset, protocol, extractions, *, protocol_sha256, extractions_sha256, sensitivity: bool = False)` returns `(split, extra)` where `extra` has `cohort_id, label_csv_sha256, eval_protocol_sha256, cohort_extractions_sha256, repeat_index_base, extraction_ids` (no `purpose` / `primary_split_sha256`); `verify_frozen_split(..., sensitivity=)` rebuilds `extra` the same way and byte-compares | GAP (DR-05) | Extend the library (additive `extra_fields` argument threaded through freeze/verify) and the CLI (`--grouping patient --purpose sensitivity --primary-split`, separate run-manifest id); `assert_frozen_split` already branches on `cfg.grouping == "site"` (`cv_freeze.py:270`) so it accepts a patient split |
| B16 | Run manifest holds `overrides`, `deviations[]`, lease | `src/ai/wsi_ai/evaluation/run_manifest.py:56-62` `_CORE_KEYS` includes `"deviations"`, `"gpu_lease"`, `"test_access"`, `"test_access_count"`; `:389` `_UPDATABLE_CORE_KEYS = frozenset({"status", "finished_at"})`; `write_run_manifest(...)` rewrites the file atomically | DRIFT (DR-10) | Write the top-level ablation manifest at the end of each invocation with accumulated `deviations`; keep mutable state (`overrides`) as an extra key or file; the existing Phase 7 CLIs already follow "manifest written once at the end" |
| B17 | `run_cv.py` is reusable for the unit loop | `experiments/run_cv.py` has the loop inline in `_run` (`:879-1011`) for ONE variant; helpers `_open_session` (`:329`), `_unit_complete` (`:168`), `_reset_unit_dir` (`:185`), `_aggregate_oof` (`:223`), `_final_scan` (`:377`), `_runtime_errors` (`:142`), `_write_failure` (`:194`) are private to it; scripts import scripts (`run_cv` imports `analyze_cv`, `cv_common`); constants `PHASE9_UNITS = 126`, `DUAL_CACHE_FACTOR = 1.5` at `:252-253` | DRIFT (DR-12) | Promote the helpers to `cv_common` (preferred) or `import run_cv`; D-29's repeat -> fold -> variant order and per-variant contexts mean `run_ablation` owns its own loop around `run_cv_unit` |
| B18 | `refit_model.py` is generic by config | `experiments/refit_model.py:6-9` docstring ("It is generic by config, so Phase 9 reuses it for V1-V5"); `--run-dir` accepts a nested `<runs>/refit/<V>`; `RECIPE_KEYS` (`:191`) includes `"model"`; `check_cv_run_config` compares the refit config with the CV run's config copy; builds its context with `cv_common.build_cv_context(inputs, cfg, ...)` (`:447`), i.e. from `cfg["model"]` only | DRIFT | The CLI cannot be pointed at a git-ignored materialised variant config (git check) and cannot inject dual-path `model_overrides`. Factor its `_run` core into a callable that takes the variant context (see Open Question 1) |
| B19 | `register_model.py` keeps 0/2/3/7/8 and gains `--ablation-run`, `--deployed` | `experiments/register_model.py:106-110` exit constants; parser (`:362` onward) has `--checkpoint --models-dir --allow-synthetic --cv-run --refit-run --dry-run --shortcut-review-note`; `_guard_problems`, `_refit_rule_problems`, `_access_problems` already enforce the v3 rules | GAP (planned) | Add flags; keep no new exit code (D-38) |
| B20 | `model_card.py` extension to 1.1 | `src/ai/wsi_ai/models/model_card.py:41` `MODEL_CARD_SCHEMA = "model-card/1.0"`; `validate_model_card` accepts any `schema` starting `"model-card/1."`; `build_model_card(contract, *, cv_summary, calibration, bias, cv_manifest, refit_manifest, task, shortcut_note=None, contract_sha256, created_at=None)` has no `ablation`/`deployment`; `_encoders_block` emits `role, encoder_id, encoder_version, display_name, license, category, note` (no `license_id`, `license_requires_acceptance`); `validate_model_card` enforces `model.architecture_description == describe_architecture(contract)` and `describe_architecture` returns a generic `"<encoders> (frozen) → <architecture>"` for non-`abmil` | GAP (planned) + DRIFT | Extend `describe_architecture` for `dual_path_abmil` first (build and validate must agree); `load_model_card` silently returns `None` when validation fails, so a malformed 1.1 card makes `ModelInfo` card fields null rather than failing loudly - test `load_model_card(dir) is not None` |
| B21 | `ModelInfo` card summary fields exist (07 D-33) | `src/backend/app/schemas/analysis.py:71` `class ModelInfo` has `variant`, `honesty_level`, `held_out_test_status`, `cv_estimate`, `calibration_method`, `scope_statement`; no `fusion` / `deployed` | MATCH + GAP (planned) | Add `fusion`, `deployed` |
| B22 | R-30 keys and `model_confidence` | `src/ai/wsi_ai/inference/results.py:31` `def model_confidence(result) -> tuple[float, bool]`; `pipeline.py:201-212` `_calibrated_outputs`: block `{"method": "temperature", "temperature": temperature, "source": "checkpoint"}`; `predictor.py:39` `Prediction.calibrated_probabilities` | MATCH | Reuse; add no `calibrated` key |
| B23 | Protocol keys Phase 9 needs | `experiments/configs/eval_protocol.yaml`: `:3` `protocol_version: 3`; `:130` `deployed_variant: V4`; `:131` `baseline_variant: V0`; `:91` `alpha: 0.05`; multiplicity `holm` over `H1,H2,H3`; `:80` `comparator_rule: V1 or V2 with higher CV mean ROC-AUC`; `:102` `tie_tolerance: 0.0`; `:52-54` `cv.sensitivity.variants: [V0, V4]`; `:135` `lock_key: test_set_sha256`; `bootstrap: {B: 10000, seed: 1337, method: percentile}`; `calibration.log_t_bounds: [-3.0, 3.0]`; file sha256 `bc8594450a82f727339fe51c6ee2e53008e8b1edbb8d11b5f616f279e4e4ea17` (prefix matches the amendment note) | MATCH + DRIFT | `stats.tie_tolerance` is 0.0 in the frozen protocol while D-32 says 1e-12 (DR-09): read it from the protocol |
| B24 | Shared hparams file names the v2 sha | `experiments/configs/tcga_nsclc_shared_hparams.yaml`: `learning_rate: 0.0001`, `eval_protocol_sha256: ce45108841caa17bcee920792795062762b521f534b5aef9c0dd076a4b8636e2` | MATCH | - |
| B25 | Frozen split / extraction pins / registered V0 | `data/splits/tcga_nsclc_luad_lusc/{cv_split_v1.json, cohort_extractions_v1.json}` (+ `.sha256`) exist; `data/models/checkpoints/tcga_nsclc_v0_abmil_resnet50trunc_v1/{checkpoint.json, model_card.json, model_weights.pt}` exists, card schema `model-card/1.0`, weights prefix `dd5681a1820a`; reference CV run `experiments/runs/20261015-2325_cv_v0_1d848a6d` (kind `cv_v0`, completed, 15 units, lock count 0) | MATCH | `reference_runs.v0_cv` = that run id |
| B26 | V0 `unit_values` / OOF layout for pairing | `cv/summary.json` `metrics.roc_auc.unit_values` is a 15-element list in sorted (repeat, fold) order; `unit_metrics(rows, class_names)` in `wsi_ai/evaluation/cv_analysis.py:231`; `cv_test_train_ratio(split)` `:244` (0.25 for this split; correction factor 0.3167) | MATCH | Pair on (repeat, fold) keys, not list position |

### C. Phase 8 deliverables (consumed) and the pending part

| # | Deliverable | Evidence | Status |
|---|---|---|---|
| C1 | ConvNeXtV2 / Swin specs | `src/ai/wsi_ai/features/encoder_specs.py:164` `"convnextv2_tiny_in22k_imagenet"` (embedding 768, `license_id="cc-by-nc-4.0"`, `license_requires_acceptance=True`), `:191` `"swin_tiny_in22k_imagenet"` (768, `license_id="mit"`, no acceptance); both `preprocessing=DUAL_PATH_PREPROCESSING`; fingerprint `9762f2843cec838d` for both [VERIFIED: committed smoke registry `encoders[]`] | MATCH. Note: only ConvNeXtV2 is CC-BY-NC, so V2 (Swin only) carries no non-commercial notice; V1/V3/V4/V5 do |
| C2 | `extract_features_multi` and its precondition | `features/extractor.py:258`; `:294-298` raises `UnsupportedPreprocessingError` when `prep.resize_to is not None and prep.resize_backend != "torch"`; `:58` `MULTI_ENCODER_MIN_FREE_BYTES = DEFAULT_MIN_FREE_BYTES` (`gpu_lease.py:39` = 2 GiB) | MATCH |
| C3 | Worker already accepts composite features and wraps jobs in `gpu_session` | `workers/analysis_worker.py:60` `run_feature_extraction_job` (multi-id, `feature_ids` guard), `:181` `run_inference_job`; `:286` `with gpu_session(... purpose=job.job_type ...)` wraps `JOB_FEATURE_EXTRACTION` and `JOB_INFERENCE` alike | MATCH. The D-22 lease/unload/headroom order for MIL-only predictions on CUDA is therefore already inherited; D-22's remaining work is the spec/return fields |
| C4 | The two multi-encoder predict guards to remove | `src/ai/wsi_ai/inference/pipeline.py:86-90`: `if len(contract.encoders or []) >= 2:` / `# D-25: ...` / `raise IncompatibleCheckpointError("Multi-encoder inference is not available in this version.")`; `src/backend/app/services/analysis_service.py:340-342` same message via `IncompatibleModelError`; tests: `src/ai/tests/test_inference.py:232` `test_multi_encoder_contract_refused_before_extraction`, `src/backend/tests/test_multi_encoder_api.py:308` `test_predict_refuses_multi_encoder_model` | MATCH (to be removed/inverted in the same commits) |
| C5 | `ModelInfo.encoder_ids`, `FeatureStatusResponse.encoder_ids/feature_ids` | `schemas/analysis.py:81` (`ModelInfo.encoder_ids`), `:153` `FeatureStatusResponse` | MATCH |
| C6 | `make_tiny_encoder` keywords | `src/ai/tests/conftest.py:98-106`: `encoder_id`, `resize_to`, `resize_backend`, `weights_sha256` | MATCH |
| C7 | Weights installed and accepted | `encoder_availability` for all three encoders returns `available: True`; ConvNeXtV2 `license_accepted: True` (sha `6652fd90fc9c`), Swin sha `ccf222293c0b`, resnet sha `0676ba61b679` [VERIFIED: executed against `data/models/encoders`] | MATCH (D-02(f) passes today) |
| C8 | Coverage registry code | `src/ai/wsi_ai/datasets/cohort_batch.py:45` `COHORT_FEATURES_SCHEMA = "cohort-features/1.0"`; `:900` `verify_cohort_features`; `:980` `write_cohort_features`; registry shape (from the committed smoke file): top level `cohort_extractions_sha256, cv_split_sha256, dataset_sha256, task_id, encoders[], slides[], summary{n_slides, n_ok, n_failed, bytes_by_encoder}`; each slide `{slide_id, partition, extraction_id, patch_count, feature_ids{encoder_id: feat_id}, status, error_code}` with `status` in ok / missing / misaligned | MATCH |
| C9 | `data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json` (N/N) | Absent today. 08-03 is executing: `experiments/runs/features_tcga_nsclc_v1/run_start.txt` = `2026-10-17T13:44:06Z`; `run_attempt1.log` showed `[27/150] ... ok` at 21:08 local; processes `prepare_features` alive | PENDING (in flight). `failures.json` empty and 08-17/08-18 (report, ADR-39, closure) are also pending |
| C10 | ADR numbers | `docs/DECISIONS.md` highest is ADR-38 (Phase 7); 08-17 plans ADR-39; ADR-25 reserved for Phase 14 | Phase 9's three ADRs take the next free numbers at landing (expected ADR-40..42) |

### D. Pre-bump pins and moved line numbers

| # | Item | Evidence | Note |
|---|---|---|---|
| D1 | `INFERENCE_PIPELINE_VERSION` | `results.py:28`: `INFERENCE_PIPELINE_VERSION = "1.0.0"`; `compute_inference_id` `:85-88` hashes `f"{feature_id}|{model_id}|{model_weights_sha256}|{INFERENCE_PIPELINE_VERSION}"` | Single definition (grep over `src/ai/wsi_ai` finds only this assignment) |
| D2 | Tests that pin `"1.0.0"` or the golden id | `src/ai/tests/test_contract_regression_pins.py:37` `CMU1_INFERENCE_ID = "inf_ec4db68eb1718257"`, `:151` `assert INFERENCE_PIPELINE_VERSION == "1.0.0"`, the `compute_inference_id(bag_feature_key([CMU1_FEATURE_ID]), "pin_abmil_v1", "0" * 64) == CMU1_INFERENCE_ID` assertion; `src/ai/tests/test_inference.py:189` `assert INFERENCE_PIPELINE_VERSION == "1.0.0" and stored["pipeline_version"] == "1.0.0"` | Update in the bump commit. Recomputed [VERIFIED: executed the formula]: pre-bump `inf_ec4db68eb1718257` (matches the pin), post-bump for the same inputs `inf_0709addf0dadecc1`. Backend/vitest fixtures with `"1.0.0"` literals (`test_analysis_api.py:331,366`, `AnalysisPanel.test.tsx:79,255`) are plain fixture data and need no change |
| D3 | Moved line numbers (CONTEXT -> now) | `checkpoint.validate` 118-147 -> `_validate_core` 172, `_validate_v11` 205; `summary()` 149-165 -> 260; `check_feature_compatibility` 194-214 -> `check_features_compatibility` 308; pipeline checks 96-103 -> 86-103 region; `submit_prediction` 270-311 -> 331; `get_inference` 313-332 -> 378; `AnalysisPanel` default model `:89` -> `:110` (`const selectedModel = availableModels.find((m) => m.model_id === modelId) ?? availableModels[0] ?? null;`); `ModelInfo` TS 278-291 -> `api.ts:292`; `InferenceResult` TS 333-361 -> `:360`; API-no-torch test 178-196 -> `test_analysis_api.py:454` | Re-locate by symbol |
| D4 | The panel already gates Predict on features being cached | `AnalysisPanel.tsx:114-118` `requiredEncoderIds` from `selectedModel.encoder_ids`; button `disabled={submitting \|\| !extractionReady \|\| !encodersReady \|\| !selectedModel}` | UI-driven predictions always find caches; the pipeline's "extract only missing parts" path is exercised by worker/API/pipeline tests, not by the UI |

## Cross-AI Review Verification (09-REVIEWS.md, verdict NEEDS_REVISION on CONTEXT only)

| Finding | Reconciled text says | Implemented contract (checked) | Result |
|---|---|---|---|
| XR-01 lock namespace | Every read under `test_set_sha256`; `cv_split_sha256` is provenance | `test_lock.py` docstring and `from_cv_split_dict` (A7); `cv_common.held_out_lock/read_lock/lock_status` (`:603-650`) already use it and `check_no_legacy_lock` exits 3 on a lock named after the split-file sha | MATCH. Reuse `cv_common.lock_status` rather than re-implementing; D-02(h)'s JSON `{task_id, test_set_sha256, lock_file_rel, access_count}` is exactly `cv_common.read_lock` |
| XR-02 split call | One `make_cv_split(full_dataset, CVConfig(..., n_repeats=3, fold_columns=("fold", None, None), inner_val_fraction=0.15))` and Phase 5 I/O | A1, A2, A4, A5; `cv_freeze.build_frozen_split` makes the single call | MATCH. The sensitivity split needs the extensions in B15 |
| XR-03 context | `CVContext(TrainingContext)` with `model_overrides` | B1 | MATCH |
| XR-07 pipeline gate | 09-02 ships the three-case fixture; Phase 14 gates on `pipeline_version` | `INFERENCE_PIPELINE_VERSION` still `"1.0.0"`; no `inference_pipeline_versions.json` yet; `src/ai/tests/fixtures/` exists with `eval_protocol_template.yaml` | PENDING (this phase). Golden ids available (D2) |
| XR-12 exit codes | 5 gpu_busy, 6 missing/misaligned features | B6, A18 | MATCH |

Also relevant, from `07-REVIEW.md` (cited by STATE.md as "fix before Phase 9 registers more models"): CR-01 (`--allow-synthetic` can write a `TRAINED-ON-REAL` card for a synthetic-cohort run), WR-02 (guard default-open, B5), WR-04 (API/UI omit the refit and temperature-transfer qualifiers; "fix before Phase 10 or any demo" - a deployed V4 in the UI is a demo), WR-05 (card numbers assembled from mutable run files; `analyze_cv` can be re-run in place), WR-11 (trainer's strict `<` selection with no minimum improvement; the review asks the Phase 9 plan to state that the noisy best-epoch rule is retained on purpose or record a decision).

## Drift Register (planner action list, highest severity first)

| ID | Sev | Drift | Realisation guidance |
|---|---|---|---|
| DR-01 | HIGH | `recipe_problems` (`cv_common.py:791-804`) treats any `cfg["model"]` key that differs from `train_paper_defaults.yaml` `model` as a recipe violation (exit 2, real cohorts). D-27 puts `dual_path_common` / `branch_*` knobs per variant | Keep `cfg["model"] == model_common` (`{hidden_dim: 256, attention_dim: 128, dropout: 0.35, gated: true}`, equal to the defaults file). Put dual-path knobs in a new key consumed by the ablation context builder, and apply them with `dataclasses.replace(base_ctx, ..., model_overrides=MappingProxyType(...))` exactly as D-25 says |
| DR-02 | HIGH | `check_preregistration` requires the config path to be tracked and clean (`cv_common.py:866-871`); per-variant configs live in git-ignored `experiments/runs/**` | Call Phase 7 loaders with `cfg_path` = tracked `experiments/configs/ablation_table5.yaml` and `cfg_bytes` = materialised variant bytes (the `analyze_cv.load_run_inputs` convention); relative refs inside the dict stay relative to `experiments/configs/` |
| DR-03 | HIGH | Three CLIs resolve the CV run with the direct-child-only resolver (B7) | One-line change each to `cv_common.resolve_run_ref`; add tests that a nested `variants/V4` is accepted and a path outside the runs dir still exits 2 |
| DR-04 | HIGH | Sensitivity runs fail `confounder_baselines`, `verify_cv_mapping` and `check_preregistration` (B12, B14) | Add a split-role parameter and a keyword on `confounder_baselines`; keep the primary behaviour byte-identical (existing Phase 7 tests must pass unchanged) |
| DR-05 | HIGH | Freeze CLI has no sensitivity mode; `build_frozen_split`'s `extra` lacks `purpose` / `primary_split_sha256`; `RUN_ID` is a module constant (B15) | Extend library + CLI additively; `--verify` must reproduce the bytes including the extra fields; the sensitivity freeze needs its own run-manifest id (e.g. `tcga_nsclc_cv_split_patient_v1`) |
| DR-06 | HIGH | `run_refit` does not write `training.ablation` (B3) | Add it (from `ctx.cfg["ablation"]`) with a test next to the existing runner tests; without it V1-V5 contracts lack the D-16 block and `register_model` cannot cite the ablation |
| DR-07 | HIGH | Card/registry gaps (B19, B20) and 07-REVIEW CR-01/WR-05 | Fix CR-01 first (derive the card honesty from the runs), then extend `describe_architecture`, `build_model_card(ablation=, deployment=)`, `_encoders_block`, `register_model --ablation-run/--deployed`; add the WR-05 bindings (`cv_run.temperature == contract.calibration.temperature`, `manifest.analysis.n_boot == protocol bootstrap.B`) because five registrations are one-way |
| DR-08 | MED | `analyze_cv` lacks `--skip-probes`; probes use the resnet pin only (B13) | Add the flag; take V4 probe features from the `cohort_features_v1.json` `feature_ids` of both encoders (mean-pool each, concatenate); never hard-code a feature id |
| DR-09 | MED | Protocol `stats.tie_tolerance: 0.0` vs D-32 `1e-12` (B23) | The frozen protocol is the pre-registration: read `protocol["stats"]["tie_tolerance"]` and pass it to `win_tie_loss`. Record the 1e-12 text as superseded in ADR (c) |
| DR-10 | MED | Core manifest keys immutable (B16) | See B16 |
| DR-11 | MED | `load_completed_cv_run` demands `kind == "cv_v0"` etc. (B7) | Write each variant's manifest with `cv_common.write_cv_manifest` (default kind) |
| DR-12 | MED | Phase 7 unit-loop helpers are private to `run_cv.py` (B17) | Promote to `cv_common` in a behaviour-preserving plan with the existing `test_run_cv.py` as the safety net |
| DR-13 | LOW | Line numbers stale (D3); ADR numbering (C10); 09-REVIEWS "re-review pending" | Re-locate by symbol; take ADR numbers at landing |
| DR-14 | LOW | CONTEXT D-33's "detectable difference about 0.04" is a VISION estimate | Compute it from the observed paired SD (see Pitfall 8); see Assumption A3 |

## Phase 8 Status and What It Implies for Ordering

| Dependency Phase 9 has on Phase 8 | State | Consequence |
|---|---|---|
| Specs, `extract_features_multi`, `encoder_ids`, guards, fixtures, weights + licence | In code, tested | 09-01-style and 09-02-style code and synthetic work can start immediately |
| `cohort_features_v1.json` N/N + `failures.json` empty (08-03) | Running; ETA about 2.3-3.2 h from 20:44 local (27/150 after 24 min; Phase 8 projected 3.23 h) | Every real Phase 9 stage (preflight (e), `--estimate`, `--stage cv`, probes for V4) waits for it. Real preflight (e) reads dev rows only |
| 08-17 (report, ADR-39, DEV_GUIDE, README) and 08-18 (closure, test counts in AGENTS.md) | Pending, documentation only | Not a data gate. They fix the test-count baseline (AGENTS.md currently says 1427/1 skipped, 177, 426, 24, 1) and the ADR-39 number; Phase 9 should record its own baselines at plan start |
| Concurrent run constraint | 08-03 holds the GPU lease for its whole duration, and its plan says "no test suites in parallel with the run" | Schedule executor test runs for Phase 9 waves after the extraction finishes, or restrict to small per-file synthetic runs; never start a GPU/CPU-heavy suite while the lease is held. Real Phase 9 plans wait for the lease anyway (`--lease-wait-s`, exit 5) |

## Architecture Patterns

### System Architecture Diagram

```
                     OFFLINE (experiments, one GPU lease per invocation)
 eval_protocol.yaml (v3, frozen) ──┐
 ablation_table5.yaml (tracked) ───┼─> preflight (D-02): shas, amendment chain, git-clean,
 cv_split_v1.json (+patient split) │   TestLock key = test_set_sha256 (count must be 0),
 cohort_extractions_v1.json ───────┤   cohort_features_v1.json N/N (dev rows), encoders available
 cohort_features_v1.json ──────────┘            │ exit 2/3/4/6 on failure
                                                v
        per-variant CVContext = replace(base_ctx, architecture, selectors, encoder_roles, model_overrides)
                                                │
   --stage cv:  for repeat -> for fold -> for variant V0..V5:  run_cv_unit(spec, ctx)   [Phase 5 run_training]
                                                │  report.json + oof.jsonl + fold checkpoint per unit
                                                v
        variants/<V>/  (kind cv_v0 manifest, config.yaml copy, cv/oof_predictions.jsonl)
                                                │
   --stage analyze: analyze_cv per variant (summary.json, temperature.json, probes for V0/V4 only)
                                                │
              stats_compare: per-unit AUROC (15 paired units) ─> H1-H3 corrected t + Holm,
                              X1/X2 descriptive, paper-style column ─> comparisons.json, table5.json, REPORT.md
                                                │
   --stage sensitivity: V0, V4 on cv_split_patient_v1.json ─> sensitivity/<V>/ ─> site_effect.json
   --stage refit: V1..V5 (E = lower median of that variant's best epochs, fixed epochs, guard) ─> refit/<V>/
   register_model (user-approved, V4 --deployed) ─> data/models/checkpoints/<id>/{checkpoint.json,model_card.json}
   --stage freeze ─> refit/frozen_set.json (V0..V6 by (model_id, weights_sha256), test_set_sha256)

                     ONLINE (app)
 UI -> POST /api/slides/{id}/predict {extraction_id, model_id}
     -> backend: contract.encoders -> one feature_id per part -> bag_feature_key -> inference_id (1.1.0)
     -> reuse completed result, else ONE inference job {feature_ids[]}
     -> worker (gpu_session): per-part cache lookup, extract_features_multi for missing parts only,
        check_features_compatibility over ALL parts, concat in contract order, DualPathABMIL forward
        (chunked, exact) -> class_contribution, logits, channel_gate_mean
     -> result.json 1.1 + attention.h5 1.1 (torch-free reader) -> API InferenceResult (optional new fields)
     -> UI: encoder_ids joined, deployed model is the default, user choice wins
```

### Recommended Project Structure

```
src/ai/wsi_ai/models/abmil.py        # hook: _build_instance_encoder, _encode, contributions (backward compatible)
src/ai/wsi_ai/models/dual_path.py    # NEW: DualPathABMILConfig, BranchAligner, fusions, DualPathInstanceEncoder, DualPathABMIL
src/ai/wsi_ai/models/checkpoint.py   # torch-free constants + _validate_dual_path + summary()["fusion"]
src/ai/wsi_ai/models/factory.py      # register dual_path_abmil
src/ai/wsi_ai/models/model_card.py   # 1.1: ablation, deployment, encoder licence fields, describe_architecture
src/ai/wsi_ai/evaluation/wording.py  # NEW torch-free (reused by Phase 16)
src/ai/wsi_ai/evaluation/bias.py     # list-aware pooling; site-baseline assertion made optional
src/ai/wsi_ai/tasks/cv_freeze.py     # additive extra-fields hook
src/ai/wsi_ai/inference/{results,predictor,pipeline}.py
src/ai/wsi_ai/workers/analysis_worker.py
src/backend/app/{schemas/analysis.py, services/analysis_service.py}
src/frontend/src/{services/api.ts, features/analysis/AnalysisPanel.tsx}
experiments/cv_common.py             # promoted unit-loop helpers, split-role preregistration, nested refs
experiments/{run_ablation.py, stats_compare.py, verify_inference.py}   # NEW
experiments/{analyze_cv.py, refit_model.py, register_model.py, freeze_cv_split.py}   # extended additively
experiments/configs/ablation_table5.yaml   # NEW (tracked, pins the shas)
src/ai/tests/fixtures/inference_pipeline_versions.json   # NEW (D-44), synthetic ids only
```

### Pattern 1: Per-variant context over the one runner
**What:** Build one base `CVContext` from the Phase 7 loaders and derive each variant with `dataclasses.replace`.
**When to use:** Always (D-25).
**Example:**
```python
# Source: src/ai/wsi_ai/training/runner.py:419-436 (frozen CVContext) and experiments/cv_common.py:509-540
import dataclasses
from types import MappingProxyType

inputs = cv_common.load_cv_inputs(variant_cfg, cfg_path=ABLATION_YAML, cfg_bytes=variant_bytes)
base = cv_common.build_cv_context(inputs, variant_cfg, learning_rate=lr)       # cfg["model"] == model_common only
ctx = dataclasses.replace(
    base,
    architecture="dual_path_abmil",
    selectors=selectors_for(variant),            # one FeatureSelector per branch, contract order
    encoder_roles=("cnn", "transformer"),
    model_overrides=MappingProxyType({**model_common, **dual_path_common,
                                       "fusion": "concat_channel_attention",
                                       "branch_roles": ("cnn", "transformer"),
                                       "branch_dims": dims_from_caches}),   # never in_dim / num_classes
    cfg=MappingProxyType({**base.cfg, "variant": "V4", "ablation": ablation_block}),
)
```

### Pattern 2: Exact class contribution (V0 included)
**What:** `contrib_i = a_i * (W_c h_i + b_c)`; column sums equal the logits because `sum(a)=1` and the head is linear with bias.
**Example:**
```python
# Source: CONTEXT D-11/D-12 (identity), abmil.py:102-106 (current forward) - reproduced here as the intended hook
h = self._encode(bag, stats)                                  # [N, hidden]
attention = torch.softmax(self._attention_logits(h), dim=0)   # [N]
z = attention @ h
logits = self.classifier(z)
contrib = attention[:, None] * self.classifier(h)             # [N, C]; contrib.sum(0) == logits (atol 1e-5 fp32)
```

### Pattern 3: Pair statistics on (repeat, fold) keys
```python
# Source: src/ai/wsi_ai/evaluation/stats.py (corrected_repeated_cv_ttest, corrected_cv_mean_ci, holm_adjust,
#         dz_effect_size, win_tie_loss) and cv_analysis.cv_test_train_ratio / unit_metrics
ratio = cv_analysis.cv_test_train_ratio(split)                       # 0.25 -> correction factor 1/15 + 0.25 = 0.3167
delta = [auc_a[k] - auc_b[k] for k in sorted(common_units)]          # 15 paired units
tt = stats.corrected_repeated_cv_ttest(delta, ratio)                 # statistic, df=14, p_value
ci = stats.corrected_cv_mean_ci(delta, ratio)                        # mean, [lo, hi]
dz, dz_reason = stats.dz_effect_size(delta)
wtl = stats.win_tie_loss(delta, tie_tolerance=protocol["stats"]["tie_tolerance"])   # 0.0 in protocol v3
p_holm = stats.holm_adjust({"H1": p1, "H2": p2, "H3": p3})
```

### Anti-Patterns to Avoid
- **A second runner / training loop / `train_mil` import in `run_ablation.py`:** forbidden (D-25, source-grep test).
- **Putting dual-path knobs in `cfg["model"]`:** trips `recipe_problems` (DR-01).
- **Re-implementing the lock key, split I/O or exit table:** use `cv_common.read_lock/lock_status`, `load_cv_split`, `cv_common.EXIT_*`.
- **Hard-coding `in_dim`, `branch_dims` or encoder ids:** dims come from the pinned caches' manifests.
- **Reading `check_feature_compatibility` for a multi-part contract:** it is the one-part wrapper and would reject a 1536-d contract against a 768-d part (D-19 step 4; spy test).
- **A constant shift as the synthetic "branch 2" signal:** removed exactly by LayerNorm (reproduced, Pitfall 1).
- **Adding any key named `calibrated` to `result.json`:** R-30 forbids it.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Corrected repeated-CV t, CI, Holm, d_z, W/T/L, Welch, paper-style, cluster bootstrap | New formulas in `experiments/` | `wsi_ai.evaluation.stats` (A17) | R-36; reference tests exist (`src/ai/tests/test_stats.py`) |
| Per-unit metrics, test/train ratio, summary, temperature, reliability | Custom OOF aggregation | `wsi_ai.evaluation.cv_analysis` (`unit_metrics`, `cv_test_train_ratio`, `summarize_cv`, `fit_and_crossfit_temperature`, `scan_run_dir`) | Already pinned and privacy-scanned |
| Held-out lock reads | A new lock reader or path | `TestLock.from_cv_split_dict`, `cv_common.lock_status` | XR-01; keys differ by file sha otherwise |
| Split building/serialising | Own `CVConfig`, own JSON | `build_frozen_split`, `write_cv_split`, `load_cv_split` | Byte-identical `--verify` depends on Phase 5 canonical bytes |
| Cross-part feature compatibility | New rule | `check_features_compatibility` / `cross_part_problems` | Already checks `slide_id`, `slide_version`, `extraction_id`, `manifest_fingerprint`, `patch_count` |
| Refit rule, guard, calibration block | New refit logic | `refit_model.py` core + `refit_rule` | Pre-registered (ADR-38); exit 9 semantics |
| GPU arbitration | Own flock/Ollama code | `gpu_session` once per invocation | R-26 order; exit 5 |
| Result/attention readers | A second HDF5 reader | One torch-free `load_attention_arrays` in `results.py` (Phase 10 must wrap it) | D-17 "one reader, never two" |
| Privacy scanning of committed JSON | Regexes | `wsi_ai.privacy.scan_public_payload` / `assert_public_payload_clean` | Pattern names are a stability contract |

**Key insight:** every piece of statistics, splitting, locking, refit and registration logic Phase 9 needs exists and is pinned by Phase 5/7 tests. The work is wiring (plus the additive extensions in the Drift Register), not new science. The risk is forking a Phase 7 behaviour while "reusing" it.

## Common Pitfalls

### Pitfall 1: LayerNorm erases a constant shift (the headline synthetic test fails for the wrong reason)
**What goes wrong:** A "signal only in branch 2" fixture that adds +c to all dims of branch 2 is invisible after `LN_b`.
**Why:** LN subtracts the per-row mean. Reproduced: `ln(x)` equals `ln(x + 2.0)` (`allclose` True). A shift of +2 on dims 0-3 only survives (mean delta +1.12 on the first four dims, -0.37 on the rest).
**How to avoid:** Use the CONTEXT fixture (dims 0-3 only) plus the invariance-pinning second test with `input_norm: none` as the positive control. Note that Phase 5's `write_cache` adds the class signal as `+3.0` on embedding column index `label` (one dim), which LN preserves, so existing synthetic caches are safe for dual-path training tests.
**Warning signs:** V4 and V1 both stay near chance on the fixture.

### Pitfall 2: Registering five models with a false honesty label
**What goes wrong:** 07-REVIEW CR-01: `--allow-synthetic` produces a `TRAINED-ON-REAL` card for a synthetic-cohort run; the tests lock this in (`test_refit_register.py`).
**How to avoid:** Fix before 09-03's synthetic registration tests (they register into a tmp models dir with `--allow-synthetic`); derive the honesty level from the runs.

### Pitfall 3: Dual-path knobs rejected as a recipe violation / config not tracked
See DR-01/DR-02. **Warning signs:** `check_preregistration` exits 2 with `model.<key>` or "Not tracked by git or modified since the last commit: ['config']" on a real run.

### Pitfall 4: Sensitivity analysis refused as "a site leak"
`confounder_baselines` raises on any non-0.5 per-fold site AUC. On a patient-grouped split that is expected, not a leak. **Avoid** by the DR-04 keyword; the pooled site-only baseline AUC under patient-grouped folds is itself informative FUS-05 evidence.

### Pitfall 5: Manifest immutability
`deviations`, `gpu_lease`, `test_access` cannot be updated after `write_run_manifest` (only `status`, `finished_at` and non-core extras). D-40's run-level overrides recorded "before any further unit" must therefore live in an extra key or be re-written with the manifest at the end of each invocation. Resume must read them back.

### Pitfall 6: The test-id guard is default-open
`_refuse_locked_ids` returns silently for an empty `ctx.test_ids`. A variant context built by hand (or a `dataclasses.replace` that drops fields) would train with no protection. **Avoid:** build every variant from `build_cv_context` (it sets both correctly) and assert non-empty `test_ids` and `test_policy == "locked"` in a test; consider the 07-REVIEW WR-02 fix.

### Pitfall 7: A refit refused by the pre-registered guard
The protocol v3 guard (`train_balanced_accuracy_min: 0.6`, `inner_val_auroc_required`, chance-level refusal) applies to each of V1-V5. E is the lower median of that variant's own best epochs; one real V0 unit had best epoch 1 (07-REVIEW WR-11 noise). A refused guard exits 9, keeps evidence, and is not registrable; any change of rule needs protocol v4 and a DECISIONS entry. **Avoid surprises:** compute E and show the preview before the lease (as `run_cv.py --record-refit-rule` does for V0); get the user's decision path agreed up front (Open Question 2).

### Pitfall 8: Over-claiming detectability
CONTEXT quotes "detectable delta about 0.04 (paired SE about 0.02)". The V0 CV run measured a unit-level AUROC SD of 0.096 over 15 units. The corrected CI half-width on a paired difference is `t_{0.975,14} * sqrt(0.3167) * sd_diff`, i.e. `1.207 * sd_diff`; 0.04 needs `sd_diff <= 0.033`. If V3/V4 unit AUCs correlate at about 0.8, `sd_diff` is about 0.06 and the half-width about 0.07. With Holm over three tests the bar is higher. **Avoid:** compute and print the observed paired SD and the resulting minimum detectable difference in REPORT.md; keep `detectable_delta_statement` conditional on data, not a constant. "No detectable difference at this sample size" is the likely honest outcome.

### Pitfall 9: Mixed-up exit codes
Exit 5 is gpu_busy and never retried as a missing-feature failure; exit 6 is deterministic. `resolve_bags` reports a part set it cannot combine as *missing* with a note; to emit `misaligned_features` the preflight must read the `cohort_features_v1.json` slide `status` (`misaligned` / `missing`) and the cross-part notes.

### Pitfall 10: Orphaned ids after the bump
Every existing `inf_...` changes id (the formula includes the version); old results stay readable because `load_inference_result` does not check the version. Do not delete them. Record the pre-bump golden id in its own commit **before** the constant changes (D-44 task order).

### Pitfall 11: Dual-feature I/O is the epoch cost
`FeatureBagDataset.__getitem__` reads every part's full `[N, D]` array from HDF5 (float32) before sub-sampling to 8192. Dual bags are about 6 KB/patch (1536 floats) versus 4 KB for V0, so about 1.5x more bytes per epoch; the dev set's dual caches total about 7.5 GB against 16 GB RAM (about 4-5 GB available while 08-03 runs). The V0 pilot measured `load_share` 0.69. Interleaving variants per (repeat, fold) (D-29) keeps the same slides hot in the page cache across variants. No cache-format change is allowed in this phase (D-40).

### Pitfall 12: Card validation failures are silent
`load_model_card` returns `None` when `validate_model_card` fails and `analysis_service._card_summary` then yields an all-null summary. Every card test must assert the card loads, not only that registration exited 0.

## Code Examples

### Read the held-out lock exactly as Phase 7 does
```python
# Source: src/ai/wsi_ai/evaluation/test_lock.py:114 and experiments/cv_common.py:603-650
lock_status = cv_common.lock_status(inputs)       # exits 3 on a legacy split-sha lock, 4 on a non-zero count
# -> {"task_id", "test_set_sha256", "lock_file_rel", "access_count"}; the unit loop never calls acquire()
```

### Per-part feature ids and the composite inference id (API side, torch-free)
```python
# Source: src/ai/wsi_ai/inference/results.py:67-92, analysis_service.py:331-376 (single-part version to generalise)
feature_ids = [identity_for(contract_encoder_k).feature_id() for contract_encoder_k in contract.encoders]
key = bag_feature_key(feature_ids)                 # one id -> itself; several -> "+"-join in contract order
inference_id = compute_inference_id(key, contract.model_id, contract.weights_sha256 or "")
```

### Contract validation of a dual-path checkpoint (torch-free, dict-level)
```python
# Source: D-13; checkpoint.py:205-258 (_validate_v11) is the pattern to extend
cfg = self.model_config
roles, dims = cfg["branch_roles"], cfg["branch_dims"]
errors += [] if [e["role"] for e in self.encoders] == list(roles) else ["encoders roles must follow model_config.branch_roles"]
errors += [] if [e["embedding_dim"] for e in self.encoders] == list(dims) else ["encoder dims must equal branch_dims"]
errors += [] if sum(dims) == self.embedding_dim == cfg["in_dim"] else ["sum(branch_dims) must equal embedding_dim and in_dim"]
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| Paper (AGDPF-Net): flatten Swin map (37,632-d), align CNN branch only, Welch + Holm + Cohen's d on 5 fold scores | GAP-768 per branch, symmetric LN + 768->256 alignment, fusion per instance inside the ABMIL encoder, corrected repeated-CV t over 15 paired units; paper-style column kept as a labelled comparability column | Planning (R-07, R-24) | Chunked inference stays exact; statistics respect fold dependence |
| Early-stopped refit on `inner_val` (D-35 text) | Fixed E epochs = lower median of the variant's CV best epochs, constant lr, final weights, chance-level guard | Protocol v3 / ADR-38, 2026-10-17 | Refit and registration paths are already implemented in `refit_model.py` / `register_model.py` |
| Fixed SE reduction/gate (not in the AGDPF paper) | r = 16, sigmoid (Hu et al. 2018: r = 16 balances accuracy and complexity) | Project choice (VISION §1) | Stated as our choice in the model card, not as the paper's |

**Deprecated/outdated:** CONTEXT's earlier path `experiments/runs/features_tcga_nsclc_v1/coverage.json` (replaced by `data/splits/.../cohort_features_v1.json`; CONTEXT already updated); Phase 8's former test name `test_pipeline_refuses_multi_encoder_contract` (replaced by `test_inference.py::test_multi_encoder_contract_refused_before_extraction`; CONTEXT already updated).

## Runtime State Inventory

Not a rename/refactor phase. One state-bearing item deserves an explicit answer because it is a migration-like side effect of the single version bump:

| Category | Items Found | Action Required |
|----------|-------------|------------------|
| Stored data | Existing `inference/<inf_...>/` results under `data/processed/*` (Phase 3 fixtures, Phase 7 V0 app-check result, 152 slide dirs exist) carry `pipeline_version 1.0.0` and ids computed with the old version | None to the files (they stay readable); a re-predict computes the new id and cache-hits the features. Phase 14 refuses to persist assistant artifacts that cite them |
| Live service config | None - verified: no new `WSI_*` keys (CONTEXT user action 6); model registry gains five directories | Registration is a user-approved one-way step |
| OS-registered state | None - verified: no daemons/tasks reference model ids | None |
| Secrets/env vars | None - verified: no new keys | None |
| Build artifacts | None expected (no new package); `src/backend` venv already editable-installs `../ai` | None |

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | V1/V2 units take about 75-110 s and V3-V5 about 150-250 s on this host (derived: V0 warm median 99.8 s x byte ratio 0.75 / 1.5, plus compute); total CV about 3.4 h, sensitivity about 1.2 h, refits about 0.3 h | Runtime / Budget | Schedule only; the pre-registered `--estimate` measures the real value. Even the pilot-G cold projection (9.0 h) is far below 36 h |
| A2 | Analysis wall time for the 8 variant analyses is dominated by bootstrap + probes; worst case about 8 x 50 min if probes cost the same everywhere | Runtime / Budget | Could add up to about 6.7 h; `--skip-probes` for V1-V3/V5 reduces it |
| A3 | The corrected-CI minimum detectable paired difference will be about 0.05-0.09 AUROC, not 0.04 (assumes paired-unit correlation 0.7-0.9 and V0-like unit SD) | Pitfall 8 | Wording/limitations text; report observed numbers instead of a constant |
| A4 | Refit E for single-branch variants may be small and could trip the v3 guard | Pitfall 7 | A halted refit (exit 9) needs a user decision / protocol v4 |
| A5 | 08-03 finishes at about 23:15-00:00 local on 2026-10-17 (extrapolated from 27/150 at 24 min plus Phase 8's 3.23 h projection) | Phase 8 Status | Real Phase 9 start slips accordingly |
| A6 | Running Phase 9 synthetic suites in executor worktrees while 08-03 runs would perturb its throughput (08-03's plan forbids parallel suites) | Phase 8 Status | Treat as a scheduling constraint |
| A7 | SE reduction r = 16 and the sigmoid gate remain project choices that the AGDPF paper does not state (carried from VISION §1 in CONTEXT; Hu et al. confirm r = 16 as the SE default) | State of the Art | Model-card wording only |
| A8 | The suggested 20-24 plan decomposition and wave graph below is advisory | Plan Structure | Planner decides |

## Open Questions (RESOLVED)

1. **How do per-variant model knobs reach the Phase 7 CLIs that rebuild contexts from a config?**
   - What we know: `run_ablation` can build each variant's context itself (D-25). `refit_model.py`, `analyze_cv.py` and `register_model.py` re-derive the context or task from a config file; `refit_model` builds its context from `cfg["model"]` only and checks git tracking of its config.
   - What's unclear: whether to (a) factor `refit_model._run`'s core into a callable that accepts a prepared context + `cfg_path/cfg_bytes`, or (b) add a validated `variant_model` key to the CV-config schema that `build_cv_context` merges into `model_overrides`.
   - Recommendation: (a) for refit (smallest surface, keeps all guard/manifest logic in one place), and keep `analyze_cv`/`register_model` config-driven (they never train). Record the choice in ADR (c).
   - RESOLVED: option (a). 09-22 Task 1 factors `refit_model._run` into `refit_model.refit_from_cv_run(...)` (with `context_hook` and `held_lease`), and `run_ablation --stage refit` calls it once per variant. `analyze_cv` stays config-driven: 09-20 Task 1 runs `analyze_cv.main(["--run", variant_dir, ...])` over the per-variant configs that 09-18 materialises. `register_model` stays config-driven too, using 09-17's nested run refs. 09-27 Task 2 records the choice in ADR (c).

2. **What happens if a V1-V5 refit fails the pre-registered chance-level guard (exit 9)?**
   - What we know: exit 9 keeps evidence and blocks registration; a rule change needs protocol v4 + DECISIONS entry.
   - What's unclear: the user's preferred path (stop and report vs re-plan with a v4 amendment).
   - Recommendation: default "pause and report" (as for the shortcut review); surface the E preview and the CV best-epoch list before any refit lease.
   - RESOLVED: pause and report. In 09-22 a refused guard exits 9 (`refit_uninformative`), keeps the run dir and stops the stage before the next variant; Task 3 adds `--stage refit --dry-run`, which prints the E preview and takes no lease. 09-25 Task 1 is a user checkpoint that shows the E preview and the exit-9 policy before any refit lease. On exit 9, 09-25 Task 3 stops the plan and reports the variant and `failed_checks`, with no retry. Any rule change needs a protocol v4 amendment. 09-27 Task 2 records this in ADR (c).

3. **Tie tolerance and the H2 comparator rule.** Protocol v3 says `tie_tolerance: 0.0` and `comparator_rule: V1 or V2 with higher CV mean ROC-AUC` (no tie-break). Recommendation: implement the protocol values; apply "tie -> V1" only as an explicitly labelled fallback for exactly equal means; mark D-32's 1e-12 as superseded in ADR (c).
   - RESOLVED: the protocol values are used. 09-20 reads `tie_tolerance` from protocol `stats.tie_tolerance` (0.0) and selects the H2 comparator by `comparator_rule`. An exact tie falls back to V1 with a label (`test_stats_compare_tie_tolerance_from_protocol` and `test_h2_tie_uses_v1_labelled_fallback`, 09-20 Task 2). 09-27 Task 2 records in ADR (c) that D-32's 1e-12 is superseded (DR-09), together with the labelled tie fallback.

4. **Where to record the WR-11 decision** (noisy strict-`<` best-epoch rule retained on purpose). Recommendation: one sentence in ADR (c) and in REPORT.md limitations; no trainer change (it would change `training_defaults_sha256`, i.e. protocol v4).
   - RESOLVED: 09-27 Task 2 adds one sentence to ADR (c). The REPORT.md limitations carry the retained noisy best-epoch rule: this is a 09-20 must-have, tested in 09-20 Task 3 by `test_report_trained_labels_and_sections`. No plan changes the trainer.

5. **Plan-ID consumer map.** Phases 10, 13-16 cite "09-02" (pipeline bump, fixture) and "09-03" (frozen set, registered V1-V5, V4 deployed). Recommendation: add a "Consumer plan-ID map" line to ROADMAP Phase 9 (as Phases 5 and 8 did) naming which final plan IDs those two references mean.
   - RESOLVED: the ROADMAP Phase 9 section now has a "Consumer plan-ID map" line. "09-02" means 09-02 merged, which implies 09-06, 09-07, 09-08 and 09-09. "09-03" means 09-03 merged. The V4 app evidence is 09-26, and `wsi_ai.evaluation.wording` (reused by Phase 16) is 09-10.

6. **Real-stage start condition.** Recommendation: gate on `cohort_features_v1.json` present with a matching sidecar, `n_ok == n_slides`, empty `failures.json` (08-03 task 3), not on 08-17/08-18.
   - RESOLVED: real stages are gated on the coverage registry, not on 08-17/08-18. The 09-23 Task 1 checkpoint prints the `cohort_features_v1.json` summary (n_ok == n_slides, matching sidecar, `failures.json` == []). The 09-23 Task 2 `<precondition>` requires the same facts. The real preflight then rechecks N/N coverage on the pinned extractions (09-18 D-02(e); 09-23 must-have).

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Project venv Python | All repo code and tests | yes | 3.12.3 (`src/backend/.venv`) | - |
| PyTorch + CUDA | Training, inference | yes | 2.14.0+cu130; RTX 3050 Laptop 4096 MiB (about 1.7 GiB in use by the running 08-03) | CPU training allowed only with lease off (`--estimate` decides; never a silent fallback) |
| timm | Only Phase 8 extraction | yes | 1.0.30 | - |
| Encoder weights (resnet, ConvNeXtV2, Swin) | Preflight (f), inference extraction | yes, licence accepted for ConvNeXtV2 | sha prefixes `0676ba61b679`, `6652fd90fc9c`, `ccf222293c0b` | - |
| Frozen split, extraction registry, protocol v3, shared hparams, registered V0 | Preflight | yes | split `f3f3b5dd...`, protocol `bc8594450a82...` | - |
| `cohort_features_v1.json` (N/N) | Real stages | no (08-03 running) | - | Wait; synthetic work meanwhile |
| `data/processed` | Real stages | yes, 7.2 GB, 152 slide dirs (resnet + partial dual caches) | - | - |
| Ollama | Must be idle/unloaded during runs | installed | 0.32.4 | `gpu_session` unloads models; user keeps app GPU jobs off |
| Node / npm | Frontend suites | yes | v24.18.0 / 11.16.0 | - |
| Disk / RAM | Dual caches, page cache | 363 GB free; 16 GB RAM, about 4-5 GB available during the extraction | - | Close other apps for the overnight run |
| `data/eval_locks/` | Test-lock reads | absent (count 0) | - | Phase 9 only reads; a missing file means 0 |

**Missing dependencies with no fallback:** none for code/synthetic work. Real stages are blocked until 08-03 completes.
**Missing dependencies with fallback:** none.

## Runtime and Budget Realism (CONTEXT section L against measured numbers)

| Quantity | Value | Provenance |
|---|---|---|
| Phase 7 committed projection for all Phase 9 CV units | `phase9_hours` = 9.0085 (126 units x median 171.59 s x 1.5) | [VERIFIED: `experiments/runs/20261015-1902_pilot_g_v0_1d848a6d/pilot_g.json` `projection`; constants `PHASE9_UNITS = 126`, `DUAL_CACHE_FACTOR = 1.5` at `experiments/run_cv.py:252-253`] |
| V0 CV run, 15 units, warm cache | median unit 99.8 s (min 15.5, max 172.0); lease hold 1448.7 s; median epoch 2.16 s; best epochs median 39 | [VERIFIED: `.../20261015-2325_cv_v0_1d848a6d` `cv/*/report.json`, `run_manifest.json`] |
| Same formula with the warm median | 126 x 99.8 x 1.5 = 5.2 h | derived |
| V0 analysis wall time | about 50 min (manifest `finished_at` 06:50 local vs `REPORT.md` 07:40) incl. B = 10000 bootstrap and 200-permutation probes | [VERIFIED: file mtimes]; split unmeasured |
| Cold epoch (pilot) | 3.7 s with `load_share` 0.69 | [VERIFIED: `pilot_g.json`] |
| Phase 8 dual extraction | 142 (JPEG) / 123 (J2K) patches/s at 4 workers; cohort 1,534,322 patches; projected 3.23 h | [VERIFIED: `08-16-SUMMARY.md`] |
| Cache sizes | resnet 4.2 KB/patch (6.49 GB for the cohort); dual about 6 KB/patch (about 9.4 GB for 150 slides, about 7.5 GB dev) | [VERIFIED: committed smoke registry `bytes_by_encoder`; Phase 8 plan] |
| Budget | `budget.max_projected_hours: 36`; 72 h stop | CONTEXT D-40 |

Conclusion: D-40's reductions (`v0_source: import`, sensitivity repeats 3 -> 1) are not expected to trigger; training is likely 5-10 h, analysis a further 1-7 h, refits under 1 h. All of it needs the machine idle with the lease held for hours per invocation; plan the real stages as resumable overnight invocations and keep each invocation's lease scope per D-29.

## Plan Structure Recommendations (granularity `fine`)

Natural split points (advisory; assign final IDs and add a Consumer plan-ID map). Marker: **[S]** pure code + synthetic tests (executor worktree is fine; `data/` is git-ignored, tests isolate to tmp via autouse `_isolate_wsi_env`), **[M]** real data/GPU, must run in the main checkout, **[U]** user checkpoint.

| Wave | Group | Scope | Depends on | Kind |
|---|---|---|---|---|
| 1 | W1a ABMIL hook | `abmil.py` hook, `ABMILOutput` fields, contributions (CONTEXT 09-01 task 1) | - | S |
| 1 | W1b wording | `evaluation/wording.py` + tests (09-03 task 2) | - | S |
| 1 | W1c Phase 7 hardening | 07-REVIEW CR-01 (card honesty from runs), WR-02 guard, WR-05 bindings; add a tested place to note WR-11 | - | S |
| 1 | W1d fixtures | Multi-encoder sited synthetic world (3 caches, dims 12/8/8, one extraction) in `site_cohort_fixtures`; synthetic encoder triplet with `resize_backend="torch"` | - | S |
| 2 | W2a model | `dual_path.py`: config, aligners, fusions, instance encoder, `DualPathABMIL`, param counts, state-dict pins, factory registration | W1a | S |
| 2 | W2b contract | Torch-free constants, `_validate_dual_path`, `SUPPORTED_ARCHITECTURES`, `summary()["fusion"]`, cross-branch/torch-free tests | W2a | S |
| 2 | W2c behaviour | chunked = unchunked, contribution identity, signal-only-branch-2, LN invariance, gates, gradients | W2a | S |
| 2 | W2d results | Record golden ids (own commit), then bump + `ATTN_*` constants + `load_attention_arrays` + `verify_inference_artifacts` + D-44 fixture + pin updates | - (can precede W2a) | S |
| 3 | W3a predictor | `Prediction` fields, `validate_parts`, `return_*` flags | W1a, W2a, W2d | S |
| 3 | W3b pipeline | multi-part loop, missing-part extraction (08 D-20 precondition), `check_features_compatibility` over all parts, composite id, 1.1 writes; remove the pipeline guard + its test | W3a, W2b | S |
| 3 | W3c worker + backend | spec/return fields, schemas, `submit_prediction`, `deployed`/`fusion`, remove API guard + invert its test, no-torch test | W3b | S |
| 3 | W3d frontend | `api.ts`, default-model rule, encoder line, vitest/tsc/build/Playwright | W3c | S |
| 3 | W3e verify tooling | `verify_inference.py`, skip-guarded `test_phase9_real_tcga.py` | W3b | S |
| 3 | W3f Phase 7 module extensions | nested run refs (analyze/refit/register), split-role preregistration + bias keyword, `--skip-probes` + list-aware pooling, `run_refit` ablation block, freeze-CLI sensitivity + library hook, promote unit-loop helpers to `cv_common` | W1c | S (split into 2-3 plans) |
| 4 | W4a config + preflight | `ablation_table5.yaml` loader, D-02 preflight, guards, exit/reason codes | W3f | S |
| 4 | W4b cv stage | unit loop, `--estimate`, `--dry-run`, resume, overrides | W4a, W2a | S |
| 4 | W4c analyze + stats | `--stage analyze`, `stats_compare.py`, REPORT.md | W4b, W1b | S |
| 4 | W4d sensitivity | `--stage sensitivity`, `site_effect.json` | W4b, W3f | S |
| 4 | W4e refit/register/freeze | refit stage, card 1.1, `register_model` flags, `frozen_set.json` | W4b, W3f, W3c | S |
| 5 | R1 | [U] confirm protocol/compute; freeze patient split + commit config sha; preflight; `--estimate` | W4*, `cohort_features_v1.json` N/N | M, U |
| 5 | R2 | `--stage cv` (resumable, overnight, lease held for the invocation) | R1 | M |
| 5 | R3 | `--stage analyze` + `stats_compare --render-report` | R2 | M (CPU) |
| 5 | R4 | `--stage sensitivity` | R2/R3 | M |
| 5 | R5 | `--stage refit` V1-V5 (E preview first; exit-9 policy) | R3 | M |
| 5 | R6 | [U] register V1-V5 (V4 `--deployed`), `--stage freeze` | R5, W3c merged (D-02(i)) | M, U |
| 5 | R7 | App check on one dev slide, `verify_inference.py`, real test without skip | R6 | M |
| 5 | R8 | Docs, ADRs (a)(b)(c), TODO, AGENTS test counts, REQUIREMENTS traceability | R7 | S |

Ordering constraints worth stating in plans: W2d's bump must merge before any plan that persists real-model artifacts (R-47; Phase 13-15 gate on it); R5/R6/freeze need W3c merged because preflight (i) requires `INFERENCE_PIPELINE_VERSION == "1.1.0"`; register depends on the Phase 7 CR-01 fix; all real runs must precede the Phase 16 unlock and never read test slides (dev rows only).

## Validation Architecture

(`workflow.nyquist_validation` is `true` in `.planning/config.json`.)

### Test Framework
| Property | Value |
|----------|-------|
| Framework | pytest 9.1.1 (three Python suites); vitest + Playwright + tsc + vite (frontend) |
| Config file | `src/ai/pyproject.toml` `[tool.pytest.ini_options]` (`testpaths = ["tests"]`, `addopts = "-ra -q"`); `experiments/pytest.ini` (makes `experiments/` the rootdir so `experiments/conftest.py` isolation loads); `src/backend/pyproject.toml`; `src/frontend/package.json` |
| Quick run command | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest tests/<file>.py -q`; `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests/<file>.py -q`; `cd "$REPO/src/backend" && .venv/bin/python -m pytest tests/<file>.py -q` |
| Full suite command | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest` ; `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests` ; `cd "$REPO/src/backend" && .venv/bin/python -m pytest` ; `cd "$REPO/src/frontend" && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test` |
| Baselines | AGENTS.md: src/ai 1427 passed / 1 skipped, backend 177, experiments 426, vitest 24, Playwright 1 [CITED: AGENTS.md]; Phase 8 will move these - record the post-Phase-8 numbers at plan start. CONTEXT exit checklist minimum increments: >= 48 wsi_ai, >= 7 backend, >= 23 experiments, >= 3 vitest |

`REPO` is the repository root (the path contains spaces: always quote). Synthetic tests set every `WSI_*` directory to tmp through the autouse fixtures; they never read or write real `data/`. Do not run suites while 08-03 holds the lease (A6).

### Phase Requirements -> Test Map
| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| FUS-01 | Param counts V0-V5 exact (328,835 / 330,627 / 330,627 / 594,563 / 627,875 / 627,875) | unit | `src/ai` `pytest tests/test_dual_path.py -q -k param_counts` | Wave 0 (file new) |
| FUS-01 | Chunked = unchunked (logits, attention, contributions, gates; atol 1e-5, N=1000, chunk=128) for concat / SE / residual | unit | `... tests/test_dual_path.py -q -k chunked` | Wave 0 |
| FUS-01 | Contribution columns sum to logits for abmil, V1, V4 | unit | `... -k class_contribution_sums` | Wave 0 |
| FUS-01 | Signal only in branch 2 is learned (dims 0-3 shift; V4/V3 val acc >= 0.9, V1-on-branch-1 <= 0.7, permute branch 2 -> <= 0.7); LN invariance + `input_norm: none` positive control | unit (seeded CPU, <= 20 s each) | `... -k "signal_only or constant_shift"` | Wave 0 |
| FUS-01 | Contract validator accepts/rejects (role order, dim sum, encoder dim, fusion, legacy encoder, format 1.0), strict factory round-trip, torch-free subprocess import | unit | `src/ai` `pytest tests/test_abmil_and_checkpoint.py tests/test_checkpoint_v11.py -q` | Exists; extend |
| FUS-01 | Cross-branch parts from different extractions / patch counts rejected | unit | `... tests/test_abmil_and_checkpoint.py -q -k cross_branch` | Extend |
| FUS-02 | Multi-part pipeline: id composition, only missing parts extracted, different extractions rejected, single-part check never called for a dual-path contract, legacy PIL spec -> `encoder_unavailable`, temperature calibration, gate dataset only for SE, V0 has class_contribution | integration (CPU, tiny encoders) | `src/ai` `pytest tests/test_inference.py -q -k MultiEncoderPipeline` | Extend |
| FUS-02 | `INFERENCE_PIPELINE_VERSION == "1.1.0"` once; golden id; torch-free `attention.h5` reader; `verify_inference_artifacts` bad residual; three-case fixture | unit | `src/ai` `pytest tests/test_inference_results_v11.py tests/test_contract_regression_pins.py -q`; `git log --oneline -S 'INFERENCE_PIPELINE_VERSION = "1.1.0"' -- src/ai/wsi_ai/inference/results.py` shows one commit | Wave 0 |
| FUS-02 | Worker returns feature ids; backend schema accepts 1.0.0 and 1.1.0; `fusion`/`deployed` on models; one job per multi-encoder predict; API process imports no torch | integration | `src/ai` `pytest tests/test_worker.py -q`; `src/backend` `pytest tests/test_analysis_api.py tests/test_multi_encoder_api.py -q` | Extend |
| FUS-02 | Panel shows all encoder ids; deployed model default; explicit selection wins | frontend unit | `cd "$REPO/src/frontend" && npx vitest run src/features/analysis` | Extend |
| FUS-02 | Real V4 prediction on a dev slide, residual <= 1e-3, calibrated | real (skip-guarded) | `cd "$REPO/src/backend" && .venv/bin/python -m pytest tests/test_phase9_real_tcga.py -rs` ; `src/backend/.venv/bin/python experiments/verify_inference.py --processed-dir data/processed --inference-id <inf_id>` | Wave 0 / needs registered V4 |
| FUS-03 | Identical folds/seeds across variants, no test ids in run dir, resume, preflight refusals (exit 2/3/4/5/6), device/overrides not in config sha, dry-run, estimate | integration (synthetic sited cohort, CPU, 3 epochs) | `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests/test_ablation.py -q` | Wave 0 |
| FUS-03 | `comparisons.json` required fields, `p_holm >= p_raw`, labelled `paper_style`, incomplete -> exit 2 unless `--allow-partial`, wording rules | unit/integration | `... tests/test_ablation.py -q -k stats_compare`; `src/ai` `pytest tests/test_evaluation_wording.py -q` | Wave 0 |
| FUS-03 | Real run: `complete: true`, H1-H3 present, honesty label, "test accessed 0 times" | real check | `src/backend/.venv/bin/python -c "import json,sys;d=json.load(open('experiments/runs/<run>/stats/comparisons.json'));assert d['complete'] and d['test_access_count']==0 and {c['id'] for c in d['comparisons']}>={'H1','H2','H3'}"` | After R3 |
| FUS-04 | Refit/register/freeze from the protocol's `deployed_variant`; `--deployed` accepted for the protocol variant only; frozen set refuses unregistered/sha-mismatched member; card 1.1 lists encoders with licences and notice, loads via `load_model_card`; `GET /api/models` marks V4 deployed | integration | `... tests/test_ablation.py -q -k "refit_register_freeze or freeze_refuses or deployed"`; `src/ai` `pytest tests/test_model_card.py -q`; `experiments` `pytest tests/test_refit_register.py -q` | Extend / Wave 0 |
| FUS-05 | Sensitivity split built by one Phase 5 call with `PATIENT_SENSITIVITY_CV_5X3`, 15 folds, same test hash, byte-identical `--verify`; site-only baseline reported (not refused) for patient-grouped; `site_effect.json` fields | integration | `... tests/test_ablation.py -q -k "sensitivity"`; `experiments` `pytest tests/test_cv_freeze*.py tests/test_run_cv.py -q` (unchanged primary behaviour) | Wave 0 / extend |
| Cross-cutting | Test lock keyed by `test_set_sha256`, invariant to dev folds and serialisation; no legacy `CVConfig` fields; no second runner; shared runner for V0 and V4 | integration | `... tests/test_ablation.py -q -k "lock or legacy or shared_phase5_runner"`; `src/ai` `pytest tests/test_runner_dual_path.py -q` | Wave 0 |
| Real gate | Lock count 0 before/after | CLI | `src/backend/.venv/bin/python -m wsi_ai.evaluation.test_lock status --cv-split data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json` -> `access_count: 0` | exists |

### Sampling Rate
- **Per task commit:** the new/edited test file for that task (quick commands, <= 30 s; the synthetic ablation file about 60-120 s). Keep the synthetic CV tiny (3 folds x 2 repeats, 3 epochs).
- **Per wave merge:** the three Python full suites (src/ai, experiments, backend); frontend suites in the waves that touch it.
- **Phase gate:** all Python suites, vitest, `tsc --noEmit`, `vite build` and Playwright green; real gates evidenced by run directories and the commands above.
- Max feedback latency target: 60 s for the per-task loop (Phase 7 convention).

### Synthetic vs real
- Synthetic, CPU, no GPU: everything in waves 1-4 (including the dual-path training tests: <= 20 s each).
- Needs real data and the GPU lease: R1-R7 (preflight with real shas, `--estimate`, CV, analysis probes read real caches, refit, registration, app check, `test_phase9_real_tcga.py`).
- Needs only the real V0 (already present): `src/backend/tests/test_phase7_real_tcga.py` must still pass after the bump (single-encoder prediction, new ids).

### Wave 0 Gaps
- [ ] `src/ai/tests/test_dual_path.py`, `test_inference_results_v11.py`, `test_evaluation_wording.py`, `test_runner_dual_path.py`
- [ ] `src/ai/tests/fixtures/inference_pipeline_versions.json` (synthetic ids only; passes `scan_public_payload(forbid_internal_ids=False)`)
- [ ] `experiments/tests/test_ablation.py`; multi-encoder sited world helpers in `src/ai/tests/site_cohort_fixtures.py` (the existing `run_cv_world` builds one resnet-style cache per slide; `write_cache(..., encoder_id=, dim=)` in `test_training_runner.py:65` already supports more encoders)
- [ ] `src/backend/tests/test_phase9_real_tcga.py` (skip-guarded); vitest additions in `AnalysisPanel.test.tsx`
- [ ] Framework install: none

## Security Domain

`security_enforcement` is enabled (ASVS level 1 per `.planning/config.json`).

### Applicable ASVS Categories
| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | no (local single-user app, no auth in this phase) | - |
| V3 Session Management | no | - |
| V4 Access Control | yes (held-out test set; trusted registry) | `TestLock` keyed by `test_set_sha256` (read-only here); registry only via `register_model.py`; dev rows only |
| V5 Input Validation | yes | Pydantic v2 optional fields with defaults; `MODEL_ID_PATTERN`, `INFERENCE_ID_PATTERN`, `FEATURE_ID_PATTERN` regexes; `_check_inputs` / `load_cv_config` key validation; run dirs through `assert_run_dir_allowed` / `resolve_run_ref` |
| V6 Cryptography | yes (integrity only) | SHA-256 of weights, splits, protocol; never hand-rolled beyond `hashlib` |
| V8 Data Protection | yes | `patient_key` only; `wsi_ai.privacy` scans for TCGA barcodes, GDC UUIDs, paths in every committed/public payload; run-end `scan_run_dir` |
| V12 Files | yes | Atomic writes (tmp + rename), no overwrite of registered models, `weights_only=True` loading, no symlink following in scans |

### Known Threat Patterns for this stack
| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Held-out leakage (test slide in training/eval, second lock namespace, post-hoc variant choice) | Information disclosure / Tampering | Dev-only filtering before `resolve_bags`, `_refuse_locked_ids` with non-empty `test_ids`, lock read before/after (exit 4), run-dir scan, `deployed_variant` read from the frozen protocol only |
| Pickle/arbitrary-code via checkpoint | Elevation of privilege | `torch.load(..., weights_only=True)` and sha check (`checkpoint.py:442`); registry only |
| Path traversal / out-of-tree writes via `--resume`, `--run-dir`, `--cv-run`, `--ablation-run`, `--out` | Tampering | `assert_run_dir_allowed`, `resolve_run_ref`, splits dir containment (`freeze_cv_split` already enforces) |
| Identifier leakage into committed JSON, cards, reports, API (barcodes, UUIDs, `slide_`/`feat_`/`inf_` ids in committed files) | Information disclosure | `wsi_ai.privacy` profiles; D-44 fixture uses fixed synthetic ids; model card scanned with `forbid_internal_ids=True` |
| False honesty claims (synthetic reported as trained; V4 presented as the best model) | Repudiation / integrity | CR-01 fix, `honesty_level` derived from runs, wording rules with banned phrases, pre-registered deployment |
| Licence breach (CC-BY-NC propagating to V1/V3/V4/V5) | Compliance | Card `license_notice`, REPORT, API fields; Q-C confirmed by the user 2026-10-17 |
| Trusting a tampered card/run file at registration | Tampering | WR-05 bindings (temperature, summary, `n_boot`), refit guard recomputed from `report.json` (already in `register_model`) |
| Resource exhaustion (huge `attention.h5`, long overnight lease) | Denial of service | Chunked exact inference; lease `update_holder(progress=...)`; `gpu_busy` exit 5 instead of waiting forever (`--lease-wait-s`) |

## Sources

### Primary (HIGH confidence; read or executed this session)
- `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md` and `09-REVIEWS.md`; `.planning/REQUIREMENTS.md` (FUS rows), `.planning/STATE.md`, `.planning/ROADMAP.md` (Phase 9, consumer references), `.planning/config.json`
- Repo code (symbols and lines in the tables above): `src/ai/wsi_ai/{models,inference,training,evaluation,tasks,runtime,features,workers,datasets}/`, `src/backend/app/{schemas,services}/analysis*.py`, `src/frontend/src/{services/api.ts,features/analysis/AnalysisPanel.tsx}`, `experiments/{cv_common,run_cv,analyze_cv,refit_model,register_model,freeze_cv_split}.py`, `experiments/configs/{eval_protocol,tcga_nsclc_shared_hparams,train_paper_defaults,tcga_nsclc_v0_cv}.yaml`
- Run evidence: `experiments/runs/20261015-2325_cv_v0_1d848a6d`, `.../20261015-1902_pilot_g_v0_1d848a6d/pilot_g.json`, `.../features_tcga_nsclc_v1{,_smoke}/`, `.planning/phases/08-*/08-16-SUMMARY.md`, `08-03-PLAN.md`, `08-18-PLAN.md`, `.planning/phases/07-*/07-REVIEW.md`, `07-VALIDATION.md`
- Executed checks: parameter counts (existing `ABMIL` plus hand formulas), LayerNorm invariance and dims-0-3 survival, pre/post-bump inference-id computation, encoder availability, installed versions

### Secondary (MEDIUM confidence)
- Nadeau and Bengio (2003), "Inference for the Generalization Error", Machine Learning 52, via secondary descriptions: correction factor (1/J + n_test/n_train), df = J-1 - [correctR vignette](https://cran.hafro.is/web/packages/correctR/vignettes/correctR.html), [scikit-learn grid-search statistics example](https://scikit-learn.org/1.5/auto_examples/model_selection/plot_grid_search_stats.html); consistent with `stats.py` and with the V0 REPORT (ratio 0.250, factor 0.317)
- Hu, Shen, Sun (2018), "Squeeze-and-Excitation Networks": SE excitation `sigmoid(W2 ReLU(W1 z))`, r = 16 as the accuracy/complexity trade-off - [arXiv 1709.01507](https://arxiv.org/pdf/1709.01507), [CVPR 2018 PDF](https://openaccess.thecvf.com/content_cvpr_2018/papers/Hu_Squeeze-and-Excitation_Networks_CVPR_2018_paper.pdf)

### Tertiary (LOW confidence)
- None used for any recommendation.

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH - no new packages; versions read from the venv.
- Consumed interfaces and drift: HIGH - every item opened with Read/grep this session; line numbers valid at commit `d7d8658` plus the dirty `.planning/milestone.lock` (not code).
- Architecture/patterns: HIGH for what exists, MEDIUM for the Open Question 1 recommendation (a design choice).
- Pitfalls: HIGH for 1-7, 9-12 (reproduced or read in code); MEDIUM for 8 (statistical reasoning with an assumed correlation).
- Runtime: MEDIUM - anchored on measured Phase 7/8 numbers; Phase 9's own timing is unverified until `--estimate`.

**Research date:** 2026-10-17
**Valid until:** about 2026-10-24 for the Phase 8 status rows (08-03 is mid-run and 08-17/08-18 will change docs and ADR numbers); the Phase 5/7 interface findings stay valid until those modules are edited again (re-check by symbol before planning each wave).
