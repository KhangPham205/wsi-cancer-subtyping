# Phase 9: AGDPF-WSI fusion model & Table-5 ablation - Pattern Map

**Mapped:** 2026-10-17 (static read only; no tests run, no GPU/`data/` access)
**Files analyzed:** 47 (create + modify, grouped by plan 09-01/02/03)
**Analogs found:** 45 / 47 (2 partial: see "No Analog Found")
**Line numbers are as read today (HEAD 581c34e); re-locate by symbol, Phases 5/7/8 are still editing.**

## Reality check versus CONTEXT (drift the planner must know)

| Item | CONTEXT assumption | What the tree has now |
|------|--------------------|-----------------------|
| `bag_feature_key`, `check_features_compatibility`, `cross_part_problems`, `CROSS_PART_IDENTITY_KEYS`, contract 1.1 (`encoders`, `calibration`, `feature_composition`) | to be built | Already exist (`inference/results.py:67`, `models/checkpoint.py:308-358`). 09-01/02 only add the dual-path validator and wire them in. |
| `extract_features_multi`, `FeatureCacheIdentity` | Phase 8 | Exists (`features/extractor.py:258`); `analysis_worker.run_feature_extraction_job` already uses it (the exact pattern for pipeline D-19). |
| Phase 5 factory | "wherever `build_model` lives" | `src/ai/wsi_ai/models/factory.py` (`ARCHITECTURES` dict of `"module:Class"` strings, `register_architecture`, `build_model`); `trainer.py:190` calls it. `checkpoint.SUPPORTED_ARCHITECTURES = ("abmil",)` at `:45` is a SEPARATE tuple to extend. |
| `INFERENCE_PIPELINE_VERSION` | bump once | `results.py:28 = "1.0.0"`; `compute_inference_id(feature_id, model_id, weights_sha256)` at `:85` takes ONE feature id; pass `bag_feature_key(ids)` as `feature_id`. |
| `run_cv_unit` already writes `training.ablation` | DR-06 says only `run_refit` lacks it | Confirmed: `runner.py:564-566` has it; `run_refit` `training_meta` (`:696-712`) does not. |
| Pipeline/API multi-encoder guards | to remove | `pipeline.py:88-90` and `analysis_service.py:340-342` (both still present). |
| `src/ai/wsi_ai/visualization/` | `heatmap.py` "only if Phase 10 landed" | Directory does not exist: skip that file. |
| Tests dir for experiments | `experiments/tests/` | Exists with `conftest.py` that puts `experiments/`, `experiments/spikes`, `src/ai/tests` on `sys.path`; test modules `import cv_common`/`run_cv` directly. |

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match |
|-------------------|------|-----------|----------------|-------|
| `src/ai/wsi_ai/models/dual_path.py` (new) | model | transform (tensor) | `src/ai/wsi_ai/models/abmil.py` | exact |
| `src/ai/wsi_ai/models/abmil.py` (mod: hook `_encode`, `return_contributions`) | model | transform | itself | exact |
| `src/ai/wsi_ai/models/checkpoint.py` (mod: `_validate_dual_path`, `SUPPORTED_ARCHITECTURES`, `summary()["fusion"]`) | model/contract | request-response (validate) | `CheckpointContract._validate_v11` + `_validate_calibration` | exact |
| `src/ai/wsi_ai/models/factory.py` (mod: register `dual_path_abmil`) | config/registry | lookup | itself (`ARCHITECTURES`, `register_architecture`) | exact |
| `src/ai/tests/test_dual_path.py` (new) | test | transform | `src/ai/tests/test_abmil_and_checkpoint.py`, `test_training_runner.py` | role-match |
| `src/ai/tests/test_abmil_and_checkpoint.py` (mod) | test | request-response | itself (`make_contract`) | exact |
| `src/ai/wsi_ai/inference/results.py` (mod: bump, `verify_inference_artifacts`, single attention reader) | utility | file-I/O | itself | exact |
| `src/ai/wsi_ai/inference/predictor.py` (mod: contributions/stats, `validate_parts`) | service | request-response | itself (`MILPredictor.predict`, `validate_features`) | exact |
| `src/ai/wsi_ai/inference/pipeline.py` (mod: per-part loop, composite id, v1.1 writes) | service | batch/file-I/O | itself + `analysis_worker.run_feature_extraction_job` | exact |
| `src/ai/wsi_ai/workers/analysis_worker.py` (mod: return fields) | worker | event-driven | itself (`run_inference_job`, `run_feature_extraction_job`) | exact |
| `src/backend/app/schemas/analysis.py` (mod) | model (pydantic) | request-response | itself (`ModelInfo`, `InferenceResult`, Phase-8 optional fields) | exact |
| `src/backend/app/services/analysis_service.py` (mod) | service | request-response | itself (`submit_feature_extraction` for multi parts) | exact |
| `src/frontend/src/services/api.ts` (mod) | service (client) | request-response | itself (`ModelInfo` Phase-8 optional fields) | exact |
| `src/frontend/src/features/analysis/AnalysisPanel.tsx` (+ test) | component | request-response | itself (`requiredEncoderIds`, `availableModels`) | exact |
| `src/ai/tests/test_inference.py`, `test_worker.py` (mod) / `test_inference_results_v11.py` (new) | test | request-response | `test_inference.py`, `test_worker.py` | exact |
| `src/ai/tests/fixtures/inference_pipeline_versions.json` (new) | fixture | file-I/O | `src/ai/tests/fixtures/`, `src/ai/tests/data/` (check existing JSON there) | partial |
| `src/backend/tests/test_analysis_api.py`, `test_multi_encoder_api.py` (mod) | test | request-response | themselves | exact |
| `src/backend/tests/test_phase9_real_tcga.py` (new) | test (skip-guarded real) | request-response | `src/backend/tests/test_phase7_real_tcga.py` | exact |
| `experiments/verify_inference.py` (new) | utility (CLI) | file-I/O | `experiments/freeze_cv_split.py` (verify) + `register_model.py` (CliError/JSON) | role-match |
| `src/ai/wsi_ai/training/runner.py` (mod: per-variant contexts, `run_refit` `ablation`) | service | batch | itself (`CVContext`, `run_cv_unit`, `run_refit`) | exact |
| `experiments/run_ablation.py` (new) | controller (CLI orchestrator) | batch, resumable | `experiments/run_cv.py` (`_run`) + `cv_common.py` | exact (role+flow) |
| `experiments/stats_compare.py` (new) | utility (CLI) | transform | `experiments/analyze_cv.py` + `wsi_ai.evaluation.stats` | role-match |
| `experiments/configs/ablation_table5.yaml` (new) | config | n/a | `experiments/configs/tcga_nsclc_v0_cv.yaml` | exact |
| `src/ai/wsi_ai/evaluation/wording.py` (new) + `test_evaluation_wording.py` | utility | transform | `evaluation/calibration.py`/`model_card.calibration_qualification` (string builders) | partial |
| `src/ai/wsi_ai/models/model_card.py` (mod, card 1.1) + `test_model_card.py` | model/utility | transform | itself (`_encoders_block`, `describe_architecture`, `build_model_card`) | exact |
| `experiments/register_model.py` (mod: `--ablation-run`, `--deployed`, `resolve_run_ref`) | CLI | file-I/O | itself | exact |
| `experiments/refit_model.py` (mod only if `run_refit` signature changes; `resolve_run_ref`) | CLI | batch | itself | exact |
| `experiments/analyze_cv.py` (mod: `resolve_run_ref`, `--skip-probes`, multi-id pooling, split role) | CLI | transform | itself | exact |
| `experiments/freeze_cv_split.py` (mod: `--grouping patient --purpose sensitivity --primary-split`) | CLI | file-I/O | itself | exact |
| `src/ai/wsi_ai/tasks/cv_freeze.py` (mod: additive `extra_fields`) | service | transform | itself (`build_frozen_split`, `verify_frozen_split`) | exact |
| `experiments/cv_common.py` (mod: promote private `run_cv.py` helpers, split-role in `check_preregistration`/`verify_cv_mapping`) | utility | batch | `run_cv.py` helpers `_open_session`, `_unit_complete`, `_reset_unit_dir`, `_aggregate_oof`, `_final_scan`, `_runtime_errors`, `_write_failure` | exact |
| `src/ai/wsi_ai/evaluation/bias.py` (mod: `mean_pooled_features` list of ids; `confounder_baselines` keyword) | utility | transform | itself | exact |
| `src/ai/wsi_ai/evaluation/stats.py` (only a missing primitive) | utility | transform | itself | exact |
| `experiments/tests/test_ablation.py`, `src/ai/tests/test_runner_dual_path.py` (new) | test | batch | `experiments/tests/test_run_cv.py`, `src/ai/tests/test_cv_runner.py` | exact |
| `experiments/tests/test_run_cv.py`, `test_refit_register.py`, `test_analyze_cv.py` (extend for DR-03/04/05) | test | batch | themselves | exact |
| `experiments/README.md`, `docs/{ARCHITECTURE,DECISIONS,TODO}.md`, `AGENTS.md`, `.planning/REQUIREMENTS.md` | docs | n/a | existing sections (ADR-38 for ADR format) | exact |

---

## Pattern Assignments

### `src/ai/wsi_ai/models/dual_path.py` (model, tensor transform)

**Analog:** `src/ai/wsi_ai/models/abmil.py` (whole file, 119 lines)

**Module shell / config dataclass** (`abmil.py:22-57`): `from __future__ import annotations`, a frozen `@dataclass` config with `__post_init__` validation raising `ValueError`, `to_dict()` via `asdict`, and a tolerant `from_dict` that ignores unknown keys (so a config dict from `checkpoint.json` round-trips through `factory.build_model`):
```python
@dataclass(frozen=True)
class ABMILConfig:
    in_dim: int
    num_classes: int
    ...
    def __post_init__(self) -> None:
        if self.in_dim < 1 or ...: raise ValueError("ABMIL dimensions must be positive.")
    def to_dict(self): return asdict(self)
    @classmethod
    def from_dict(cls, data): return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})
```
`DualPathABMILConfig` must follow this (D-06). Tuples/lists in JSON come back as lists, so coerce in `from_dict`/`__post_init__` (frozen: use `object.__setattr__`) and keep `to_dict` JSON-safe.

**Model class and output** (`abmil.py:60-106`): `ABMILOutput` is a plain `@dataclass` with tensor fields; `architecture = "abmil"` class attr; `forward(bag, instance_chunk_size=None)` with the three guard raises (ndim, `EmptyBagError`, dim mismatch), the `if instance_chunk_size is None or n <= chunk` branch, and `if self.training: raise RuntimeError("Chunked evaluation is only supported in eval mode.")` (test `test_chunked_refused_in_train_mode` pins this string family). Gated attention helper to reuse unchanged:
```python
def _attention_logits(self, h):
    a = torch.tanh(self.attention_v(h))
    if self.attention_u is not None:
        a = a * torch.sigmoid(self.attention_u(h))
    return self.attention_w(a).squeeze(-1)
```
**Chunked pooling** (`abmil.py:108-119`): two-pass exact softmax (pass 1 all attention logits, pass 2 weighted sum). Dual-path reuses this by overriding the `_encode` hook (D-11) rather than copying it. The 09-01 plan subclasses/extends `ABMIL` with `instance_encoder` replaced by `DualPathInstanceEncoder`; state-dict keys of V0 `ABMIL` must stay byte-identical (`test_abmil_state_dict_keys_unchanged`).

**Torch-free rule:** `dual_path.py` imports torch (like `abmil.py:27-28`); it must be imported only lazily through `factory._resolve` (string target `"wsi_ai.models.dual_path:DualPathABMIL"`), never from `checkpoint.py`, `model_registry.py` or `wsi_ai/models/__init__.py` (check `__init__.py` stays import-light).

---

### `src/ai/wsi_ai/models/factory.py` (registry)

**Analog:** itself, lines 22-25:
```python
ARCHITECTURES: dict[str, tuple[str, str]] = {
    "abmil": ("wsi_ai.models.abmil:ABMIL", "wsi_ai.models.abmil:ABMILConfig"),
}
```
Add `"dual_path_abmil": ("wsi_ai.models.dual_path:DualPathABMIL", "wsi_ai.models.dual_path:DualPathABMILConfig")` here and add `"dual_path_abmil"` to `checkpoint.SUPPORTED_ARCHITECTURES` (`checkpoint.py:45`). `build_model` raises `CheckpointError("Unsupported architecture ...")` for late fusion, which is what `test_factory_rejects_unimplemented_late_fusion` needs (config-level rejection of `late` before reaching here). `load_checkpoint` already goes through `build_model(contract.architecture, contract.model_config)` (`checkpoint.py:~305`), so no loader change.

---

### `src/ai/wsi_ai/models/checkpoint.py` (contract validator)

**Analog:** `CheckpointContract._validate_core` / `_validate_v11` / `_validate_calibration`.

**Error-accumulating, never-raising validator** (`checkpoint.py:205-258`): returns `list[str]`; malformed shapes become messages; the outer `validate()` (`:158-170`) catches `TypeError/ValueError/AttributeError`. Add `_validate_dual_path` and call it from `_validate_core` after `_validate_v11` only when `self.architecture == "dual_path_abmil"`:
```python
if self.format_version == "1.1":
    errors.extend(self._validate_v11())
# new: if self.architecture == "dual_path_abmil": errors.extend(self._validate_dual_path())
```
Rules to port (D-13): format must be 1.1 (a 1.0 dual-path contract is rejected: `format_1_0` case), `len(encoders) >= 1` roles in contract order, `model_config.branch_dims` equals `[e["embedding_dim"] ...]`, `in_dim == sum(dims) == embedding_dim` (existing check at `:193-194` already does `in_dim == embedding_dim`; sum check mirrors `:239-242`), fusion in the known set, `encoder_dim` consistency, legacy `encoder` mirror equals `encoders[0]` (`:243-247`, already enforced). Message style: `f"{where}.{key} ..."`, one string per problem.

**`summary()`** (`:260-279`): add a `"fusion"` key (only for dual-path) next to `encoder_ids`/`calibrated`; keep every existing key. `ModelRegistry` uses `summary()` for listing (the API process never imports torch: `test_dual_path_validation_is_torch_free`).

**Cross-part checks already exist** - reuse, do not rewrite: `check_features_compatibility(contract, manifests)` (`:308`) and `cross_part_problems(manifests)` (`:353`). The predictor `validate_parts` (D-18) should call `check_features_compatibility(self.contract, manifests)` and raise `IncompatibleCheckpointError` exactly as `MILPredictor.validate_features` does (`predictor.py:80-85`).

---

### `src/ai/wsi_ai/inference/predictor.py` (service)

**Analog:** itself.

**Imports** (`:11-25`) and **eval/no-grad pattern** (`:87-106`): `@torch.inference_mode()`, `np.ascontiguousarray(embeddings, dtype=np.float32)`, `out = self.model(x, instance_chunk_size=...)`, `Prediction` dataclass with `logits`, `attention`. Extend `Prediction` with optional `class_contribution` (`[N, C]` or per-class sums) and `gate_stats`, default `None`, so existing constructors still work. Note `predict` uses `self.model.classifier.weight.device` (`:95`): the dual-path model must expose `classifier` (it does by D-08 design) or this line must become `next(self.model.parameters()).device`.

`calibrated_probabilities(temperature)` (`:39-52`) already exists and is the D-32 pattern; `pipeline._calibrated_outputs` (`pipeline.py:201-212`) consumes it. `class_probabilities` stays RAW.

`validate_parts(manifests)` replaces `validate_features` (keep the old name as a one-part wrapper if Phase 5/other callers use it; grep shows only `pipeline.py:151`).

---

### `src/ai/wsi_ai/inference/pipeline.py` (service)

**Analog (self + worker).** Current single-encoder flow to generalise, with line refs:
- guard to DELETE: `pipeline.py:88-90` (`if len(contract.encoders or []) >= 2: raise IncompatibleCheckpointError("Multi-encoder inference is not available in this version.")`).
- per-encoder spec/availability/identity: `:99-115` -> loop over `contract.encoders` using `get_encoder_spec`, `encoder_availability`, `FeatureCacheIdentity.build`, `find_feature_cache` (identical call shapes).
- extract-on-miss `:121-137` -> copy the multi-extraction block from `analysis_worker.run_feature_extraction_job` (`analysis_worker.py:~150-190`): resolve all parts first, `missing = [i for i, hit in enumerate(cache_hits) if not hit]`, load ONLY missing encoders, one `extract_features_multi(slide_path=, current_slide_version=, manifest=, encoders=, processed_dir=, config=, progress=)` call, `finally: del encoders; release_cuda_memory()`, then `entries[i] = outcome.entry`.
- id: `:139` `compute_inference_id(entry.feature_id, ...)` -> `compute_inference_id(bag_feature_key([e.feature_id for e in entries]), ...)`. One id returns itself, so single-encoder ids do not change (but the version bump changes ALL ids; update pinned literals in the same commit, per D-17).
- result dict `:160-194`: keep every key; add `encoder_ids`, `feature_cache_ids`, `has_class_contribution`, `pipeline_version` (single constant). `encoder_id`/`feature_cache_id` stay as part-0 mirrors for backward compat (`test_single_encoder_result_backward_compatible`).
- `_write_result` `:215-237`: atomic tmp dir + `atomic_publish_dir`, h5py datasets from `entry.load_patch_table()`; extend with `class_contribution`/`channel_gate` datasets (only for channel-attention) in the same `with h5py.File(...)`; keep `except BaseException: shutil.rmtree(tmp, ignore_errors=True); raise`.

**Prediction call per part:** `entry.load_embeddings()` for each part, concatenate in contract order (`np.concatenate(..., axis=1)`) before `predictor.predict`, then `release_cuda_memory()` as at `:156-157`.

---

### `src/ai/wsi_ai/inference/results.py` (utility, file-I/O, torch-free)

**Analog:** itself.
- Constant to bump: `INFERENCE_PIPELINE_VERSION = "1.0.0"` (`:28`) -> `"1.1.0"` in exactly one commit (grep/`git log -S` checks in 09-02 verification).
- Reader style (`:95-120`): `INFERENCE_ID_PATTERN.fullmatch` guard first, `Path.read_text`, `except (OSError, json.JSONDecodeError): return None`, `status == "completed"`. `verify_inference_artifacts` and the single attention reader (D-17) follow the same defensive style and must not import torch/numpy-heavy deps beyond h5py inside the function (import h5py lazily like `pipeline._write_result:216`).
- Strict validation style for ids/keys: `bag_feature_key` (`:67-82`, raises `ValueError` with the offending value).

---

### `src/ai/wsi_ai/workers/analysis_worker.py` (worker)

**Analog:** itself. `run_inference_job` (`:~112-133`) builds `SlideInferenceRequest` from `spec` and returns a small dict; extend the return dict with `feature_cache_ids` (`result.get("feature_cache_ids", [result["feature_cache_id"]])`) keeping all current keys (see `test_inference_job_returns_feature_cache_ids`). Error mapping table in `classify_error` (`encoder_unavailable`, `incompatible_model`) already covers dual-path failures; reuse, add nothing unless a new exception appears.

---

### `src/backend/app/schemas/analysis.py` and `services/analysis_service.py`

**Analog:** the Phase 8 additive-field pattern in `EncoderInfo` / `ModelInfo` (`schemas/analysis.py:~48-80`): new fields are optional with defaults (`encoder_ids: list[str] = ...`, `library: str = "torchvision"`), never breaking older clients. Do the same for `ModelInfo.fusion`, `ModelInfo.deployed: bool = False`, `InferenceResult.encoder_ids`, `feature_cache_ids`, `has_class_contribution`, `InferenceStatusResponse.feature_ids`.

**Service multi-part pattern to copy:** `submit_feature_extraction` (`analysis_service.py:261-303`): `ids = list(...)`, `specs_and_shas = [self._encoder(eid) for eid in ids]`, build `parts` as `(spec, feature_id, entry)` using `self._identity(manifest, spec, sha).feature_id()`, then spec dict keys `encoder_ids`/`feature_ids`. In `submit_prediction` (`:331-376`):
- delete the guard at `:340-342` (and rewrite `test_predict_refuses_multi_encoder_model`);
- replace the single `_encoder(contract.encoder[...])` block (`:349-353`) with a loop over `contract.encoders` comparing `encoder_weights_sha256` and `preprocessing_fingerprint` per part (same `IncompatibleModelError` messages, prefixed with the part role);
- `feature_ids = [...]`; `inference_id = compute_inference_id(bag_feature_key(feature_ids), contract.model_id, contract.weights_sha256 or "")`; keep `feature_id=feature_ids[0]` in `base` for backward compat and put `feature_ids` in both `base` and the job spec;
- `get_inference` (`:378-397`) must fill `feature_ids` from `result.get("feature_cache_ids")` or `[result["feature_cache_id"]]`, and from `job.spec.get("feature_ids")` for pending jobs.
- `_result_fields` (`:500`) already drops unknown keys; add new keys to `InferenceResult` rather than widening that.
- `list_models` (`:131-152`) already surfaces `encoder_ids`; add `fusion` (from `summary()["fusion"]`) and `deployed` (from the model card `deployment` block; 07 D-33 `variant` already flows through `_card_summary`/`_card_public_fields`). Torch-free: use only `read_contract`/`summary` (guard test `test_api_process_does_not_import_torch`, `test_analysis_api.py:~178-196`).

---

### `src/frontend/src/services/api.ts` and `AnalysisPanel.tsx`

**Analog:** itself.
- `api.ts` `ModelInfo` (`:~278-300`): Phase 8 added `encoder_ids?: string[]` with a comment; mirror this style for `fusion?: ...`, `deployed?: boolean`. `InferenceResult` gets `encoder_ids?: string[]`, `feature_cache_ids?: string[]`, `has_class_contribution?: boolean` (all optional so 1.0.0 results still type-check).
- `AnalysisPanel.tsx`: default model is computed at `:105-110`: `availableModels.find(m => m.model_id === modelId) ?? availableModels[0] ?? null`. Change the fallback to `availableModels.find(m => m.deployed) ?? availableModels[0]`; explicit selection still wins (test: `an explicit model selection overrides the deployed default`). `requiredEncoderIds` (`:112-117`) and the `encoders` request shape (`:147-152`) are already multi-encoder aware; result encoder line (`PredictionView`, `~:353`) must list all `encoder_ids`. Text nodes only (comment at `:354-355`, T-08-35).
- Vitest pattern: look at existing `AnalysisPanel.test.tsx` cases for the Phase 8 multi-encoder model; add the three D-24 tests the same way.

---

### `src/ai/wsi_ai/training/runner.py` (service, batch)

**Analog:** itself. Per-variant contexts (D-25) are `dataclasses.replace(base_ctx, architecture=..., selectors=..., encoder_roles=..., model_overrides=MappingProxyType({...}))`; `CVContext` fields are `cfg`, `test_ids`, `test_policy`, `lease` (`:419-437`), `TrainingContext` defaults at `:96-112`. `model_config` is a read-only alias of `model_overrides`; `in_dim`/`num_classes` are derived inside `run_training`, so overrides must never carry them (`test_variant_contexts_differ_only_in_overrides`). Use `ctx.cfg["variant"]` and `ctx.cfg["ablation"]` (read by `run_cv_unit`, `:565-566, :589`).

**DR-06 fix, `run_refit` `training_meta` (`:696-712`)** - mirror `run_cv_unit`:
```python
training_meta: dict[str, Any] = {"cv": cv_meta}
if ctx.cfg.get("ablation"):
    training_meta["ablation"] = ctx.cfg["ablation"]
```
i.e. in `run_refit` build `training_meta = {"cv": dict(training_cv), "refit": {...}}` then `if ctx.cfg.get("ablation"): training_meta["ablation"] = copy.deepcopy(dict(ctx.cfg["ablation"]))`. Test goes next to `test_cv_runner.py`/`test_runner_dual_path.py`.

Test fixture analog for runner tests: `src/ai/tests/test_cv_runner.py` imports `build_world, make_ctx, quick_cfg, selector, write_cache, EXT_A, EXT_B` from `test_training_runner`; `_cv_ctx(...)` (`:48-53`) shows how to build a `CVContext` with `cfg={"cv_provenance": {...}, "config_sha256": ..., "variant": "V0"}` and `model_overrides={"hidden_dim": 8, "attention_dim": 4}`; `PROVENANCE`/`SHA_A..C` constants at `:36-38`. For the XR-03 spy test, monkeypatch `wsi_ai.training.runner.run_training` (module attribute `runner`, imported `from wsi_ai.training import runner`).

---

### `experiments/run_ablation.py` (CLI orchestrator, batch, resumable)

**Analog:** `experiments/run_cv.py` (`_run`, `:879-1011`) with its helpers, plus `cv_common.py`.

**Header/exit-code doc style** (`run_cv.py:1-48`): module docstring with Run examples, run-dir layout and exit codes (0 ok, 1 unit diverged, 2 usage/config/protocol/preflight, 3 integrity, 4 test access, 5 `gpu_busy`, 6 missing/non-pinned features; Phase 9 adds 9 for refit guard per ADR-38). Errors: one JSON object on stderr via `CliError.stderr_payload()`, stdout is one JSON summary. `main()` catches `CliError` and `PathConfigError`:
```python
def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return _run(args)
    except CliError as exc:
        print(json.dumps(exc.stderr_payload()), file=sys.stderr)
        return exc.code
    except PathConfigError as exc:  # RunDirError is a subclass
        print(json.dumps({"error": "config", "message": str(exc), "exit_code": EXIT_CONFIG}), file=sys.stderr)
        return EXIT_CONFIG
```
**Load/preflight sequence** (`run_cv.py:_run`): `cfg_path = cv_common.resolve_arg_path(args.config)` -> `cv_common.load_cv_config` -> `cv_common.lease_settings(args, cfg)` + `validate_lease_mode(...)` -> resume dir via `resolve_run_dir(args.resume)` and config-sha check (`:892-902`) -> `inputs = cv_common.load_cv_inputs(cfg, cfg_path)` -> `cv_common.check_preregistration("cv", inputs, cfg, cfg_path)` -> `lock_before = cv_common.lock_status(inputs)` -> `ctx = cv_common.build_cv_context(inputs, cfg, learning_rate=lr)` -> `specs = cv_common.unit_specs(inputs.split, repeats=, folds=, lr=, prefix=, base_dir=, variant=)` -> `_check_no_test_ids` -> `_preflight_features` inside `with _runtime_errors():` (exit 6 before the lease).

**For Phase 9 per DR-01/DR-02:** call these loaders with `cfg_path` = tracked `experiments/configs/ablation_table5.yaml` and `cfg_bytes=<materialised variant bytes>` (signature `load_cv_inputs(cfg, cfg_path, *, cfg_bytes=None)`, convention from `analyze_cv.load_run_inputs`, `analyze_cv.py:205`). `cfg["model"]` must stay equal to `train_paper_defaults.yaml` `model` (else `recipe_problems` exits 2); dual-path knobs live under a separate top-level key and become `model_overrides` via `dataclasses.replace`.

**One lease per invocation, units never acquire** (`run_cv.py:944-969`):
```python
with _runtime_errors(), _open_session(ctx, (lease_mode, lease_wait_s, ollama_host, min_free_gib)) as session:
    unit_ctx = dataclasses.replace(ctx, lease=session.lease)
    for index, spec in enumerate(specs, 1):
        if _unit_complete(spec, inputs.config_sha256):   # resume
            ...
        else:
            _reset_unit_dir(spec, run_dir / "cv")
            try:
                result = run_cv_unit(spec, unit_ctx, log=_unit_log)
            except TrainingDivergedError as exc:
                _write_failure(spec, exc); failed.append({... "status": "diverged", "stage": exc.stage})
            else:
                _write_jsonl_atomic(Path(spec.unit_dir) / "oof.jsonl", result.oof_rows)
        if session.lease is not None:
            session.lease.update_holder(progress={"done": index, "total": len(specs)})
```
Phase 9's loop order is repeat -> fold -> variant (D-29) with a per-variant `dataclasses.replace(unit_ctx, ...)`; reuse the same helpers (promote to `cv_common`, DR-12/B17, with `test_run_cv.py` as the safety net, or `import run_cv` as scripts already import scripts). Must not import `train_mil` or `torch.optim` (`test_no_legacy_cvconfig_fields_or_second_runner`).

**Post-loop integrity** (`:972-1011`): re-hash the split (`cv_common.sha256_file(inputs.split_path) != inputs.split_sha256` -> `EXIT_INTEGRITY`), `_aggregate_oof`, `lock_after = cv_common.read_lock(inputs)`, decide `refused_test_lock` BEFORE writing the completed manifest, `cv_common.write_cv_manifest(run_dir, run_id=, inputs=, lease=, lock=, units_completed=, units_failed=, n_units_total=, units_resumed=, reports=, learning_rate=, status=)` per variant (default kind keeps `load_completed_cv_run` happy, DR-11), `_final_scan(run_dir, inputs)`.

**Manifest (DR-10):** `run_manifest._CORE_KEYS` are immutable; `update_run_manifest` only changes `status`/`finished_at` (`_UPDATABLE_CORE_KEYS`). Write the top-level ablation manifest at the end of each invocation with accumulated `deviations`; store D-40 overrides as an extra key (config sha unchanged, `test_ablation_overrides_not_in_config_sha`). Use `make_run_id(kind, config_sha256)` and `resolve_run_dir(run_id, must_exist=False)` for the top-level dir; variant dirs live under `variants/V*` and are resolved with `cv_common.resolve_run_ref` (allows nested).

**Refit/register/freeze stages:** delegate to `run_refit` + `refit_model` helpers (`check_cv_run_matches`, `build_calibration_block`, `build_training_cv_block`, `cv_common.cv_best_epochs`, `refit_epochs`, `evaluate_refit_guard`; `refit_model._run:399-` is the sequence to mirror: `load_completed_cv_run` -> `check_preregistration("refit", ...)` -> E from lower median -> `at_bound` refusal -> `run_refit`). Never implement a second refit rule.

---

### `experiments/configs/ablation_table5.yaml` (config)

**Analog:** `experiments/configs/tcga_nsclc_v0_cv.yaml` (keys `run_kind`, `variant`, `architecture`, `provenance`, `test_policy`, `task_config`, `eval_protocol`, `training_defaults`, `shared_hparams`, `cohort_extractions`, `cv.{split_file,split_sha256}`, `model_id_prefix`, `refit_model_id`, `features.{...}`; file refs relative to the YAML, `:1-40`). Reuse the shared top blocks; add per-variant (V0-V5) tables, `deployed_variant: V4`, `sensitivity.patient_grouped.split_sha256`, protocol sha. Header comment style (pre-registration, exit codes) copied from the V0 file. Keep `training`/`model` equal to `train_paper_defaults.yaml` (DR-01).

---

### `experiments/stats_compare.py` and `src/ai/wsi_ai/evaluation/wording.py`

**Analog (stats):** `experiments/analyze_cv.py` for CLI shape (`_run(args)`, `_load_manifest`, `_check_complete`, `_write_json`, `_atomic_write_text`, `_checked_report` privacy gate at `:130`) and `wsi_ai.evaluation.stats` primitives (all exist; names for D-32):
```python
corrected_repeated_cv_ttest(differences, test_train_ratio, *, confidence=0.95, alternative="two-sided") -> TTestResult
corrected_cv_mean_ci(values, test_train_ratio, *, confidence=0.95) -> MeanCI
holm_adjust(p_values: Mapping|Sequence)   # None passes through, same shape out
dz_effect_size(differences) -> (float|None, reason|None)
win_tie_loss(differences, *, tie_tolerance=0.0) -> {"win","tie","loss"}   # DR-09: read protocol["stats"]["tie_tolerance"] (0.0), not 1e-12
paper_style_comparison(a, b)          # label output "paper_style"
```
Undefined results follow the `None` + reason convention (`stats.py`, `metrics.py`). Protocol keys: `alpha`, multiplicity `holm` over H1-H3, `comparator_rule`, `bootstrap {B, seed, method}` from `eval_protocol.yaml` (read via `cv_common.load_frozen_protocol`), never hard-coded.

**Analog (wording):** string-builder helpers with banned-phrase guards in `model_card.py` (`calibration_qualification` `:238`, `LIMITATIONS`, `HELD_OUT_NOT_EVALUATED` constants `:43-57`) and `analyze_cv`'s `MODEL_SELECTION_LABEL`/`SYNTHETIC_BANNER` labelling. Constants at module top, pure functions, no I/O (torch-free, testable by `test_banned_phrases_absent`).

---

### `src/ai/wsi_ai/models/model_card.py` (card 1.1, `test_model_card.py`)

**Analog:** itself. Extension points by symbol (DR-07):
- `_encoders_block(contract)` (`:108-125`) already emits `role/encoder_id/encoder_version/display_name/license` from `ENCODER_SPECS`; add the licence-notice for NC encoders there.
- `describe_architecture(contract)` (`:128-151`): currently `if contract.architecture != "abmil": return f"{encoders} (frozen) → {contract.architecture}"`; add a `dual_path_abmil` branch derived from `contract.model_config` (fusion, branch dims, SE/residual flags), and `validate_model_card` (`:476`) already checks `architecture_description == describe_architecture(contract)`, so card and validator stay consistent for free.
- `build_model_card(contract, *, cv_summary, calibration, bias, cv_manifest, refit_manifest, task, shortcut_note=None, contract_sha256, created_at=None)` (`:282-294`): add keyword-only `ablation=None, deployment=None`; keep `MODEL_CARD_SCHEMA = "model-card/1.0"` valid (`test_card_1_0_still_valid`) and introduce `model-card/1.1` only when those blocks are present. `_VARIANT = re.compile(r"V[0-9]+")` (`:88`) already admits V1-V5.
- 07-REVIEW CR-01/WR-05: honesty derived from runs (`_test_access_problems`, `_held_out_block`), plus bindings `cv_run.temperature == contract.calibration.temperature` and `manifest.analysis.n_boot == protocol bootstrap.B` before the one-way registration.

---

### `experiments/register_model.py` (CLI)

**Analog:** itself.
- DR-03 one-liner at `_load_runs`: `cv_dir = cv_common.resolve_run_dir(args.cv_run)` -> `cv_common.resolve_run_ref(args.cv_run)` (the refit line already uses `resolve_run_ref`, `register_model.py:~186`).
- New args follow the existing `ap.add_argument("--cv-run", default=None, metavar="RUN", help=...)` style (`build_parser`); add `--ablation-run` and `--deployed` (store_true).
- Exit semantics to extend, not invent: 2 (`EXIT_SYNTHETIC`: also usage, outside runs dir; spec says `--deployed` for a non-protocol variant exits 2), 3 (`EXIT_EXISTS`; spec says protocol sha mismatch exits 3), 7 (`EXIT_INVALID`, problems listed), `_refuse(contract, problems)` and `RegisterError(code, text)` helpers. All checks run before anything is written; card goes into the temp copy BEFORE the rename (`:~340-352`), preserving `shutil.copytree(...); write card; load_model_card(tmp); tmp.rename(target)`.
- Reuse `_access_problems`, `_guard_problems`, `_refit_rule_problems` for V1-V5 unchanged; add `_ablation_problems(...)` in the same `list[str]` style.

---

### `experiments/refit_model.py`, `experiments/analyze_cv.py` (DR-03/04/08)

- `refit_model.py:408` `cv_dir = resolve_run_dir(args.cv_run)` -> `cv_common.resolve_run_ref(args.cv_run)` (+ import adjust); keep the test that a path outside the runs dir still exits 2 and that nested `variants/V4` is accepted (extend `experiments/tests/test_refit_register.py`).
- `analyze_cv.py:357` `run_dir = resolve_run_dir(args.run)` -> `cv_common.resolve_run_ref(args.run)`. Parser (`:447-456`) uses `ap.add_argument(..., action="store_true")`; add `--skip-probes` the same way (only V0/V4 probe, per protocol `cv.sensitivity.variants: [V0, V4]`).
- `_feature_ids(inputs)` (`analyze_cv.py:279-293`) pins one `feature_id` per slide from the registry; for V4 probes take the Phase 8 `cohort_features_v1.json` `slides[].feature_ids{encoder_id: feat_id}` and extend `bias.mean_pooled_features(processed_dir, feature_ids: Mapping[str, str])` (`bias.py:147`) to accept a list/mapping per slide (mean-pool each, concatenate). Keep the single-id call byte-identical.
- `bias.confounder_baselines(folds, metadata, labels_by_slide, *, factors=..., positive_index=1, flag_threshold=0.60)` (`:515`): ends with `if site_ok is False: raise ValueError("site baseline is not 0.5 in a site-preserved fold")` (`:584-585`). Add a keyword (e.g. `require_site_preserved: bool = True`) guarding that raise and still returning `per_fold_site_auc_ok` in the result.

---

### `experiments/freeze_cv_split.py` and `wsi_ai/tasks/cv_freeze.py` (DR-05)

**Analog:** itself. CLI (`freeze_cv_split.py:287-291`): `ap.add_argument("--task-config", required=True, type=Path)` etc.; module constants `SPLIT_NAME = "cv_split_v1.json"`, `RUN_ID = "tcga_nsclc_cv_split_v1"`, `RUN_KIND = "freeze_split"` (`:71-74`) are shared by `_freeze` and `_verify`: derive per-mode values (`RUN_ID = "tcga_nsclc_cv_split_patient_v1"` for sensitivity) instead of mutating globals. `_freeze` flow to copy: refuse existing out/sidecar -> `build_frozen_split(inputs.dataset, inputs.protocol, inputs.registry, protocol_sha256=, extractions_sha256=)` (add `sensitivity=True` plus the additive `extra_fields={"purpose": "sensitivity", "primary_split_sha256": ...}`) -> `write_cv_split(out, split, dataset, extra=extra)` -> re-load + `assert_frozen_split(...)` and `_remove_written(out)` on failure -> `write_run_manifest(... kind=RUN_KIND ...)` -> `scan_run_dir(inputs.run_dir, check_test_ids=False)`. `_verify` must rebuild with the same extra fields and byte-compare (`verify_frozen_split(..., sensitivity=, extra_fields=)`). New CLI args: `--grouping {site,patient}` (default site, unchanged behaviour), `--purpose {primary,sensitivity}`, `--primary-split PATH`. The single Phase 5 call `make_cv_split` with `PATIENT_SENSITIVITY_CV_5X3` is asserted by a spy in `test_sensitivity_split_single_phase5_call_and_byte_identical`.

Preregistration split-role (DR-04): `cv_common.check_preregistration(mode, inputs, cfg, cfg_path)` (`cv_common.py:807-877`) and `verify_cv_mapping` (`:684`) get an additive parameter; primary path stays byte-identical.

---

### Test files

- **`src/ai/tests/test_dual_path.py`:** model/trainer tests: follow `test_abmil_and_checkpoint.py` (imports at `:1-31`, `CFG = ABMILConfig(...)`, `make_contract(**kw)` building a `CheckpointContract` at `:45-60` with `PATCH`/`ENCODER` constants). For the seeded `train_mil`-through-factory test use helpers in `test_training.py` / `test_training_runner.py` (`quick_cfg`, `build_world`, `write_cache`). Synthetic only; seeds fixed; CPU.
- **Torch-free subprocess test** (`test_dual_path_validation_is_torch_free`, `test_attention_reader_torch_free`): copy the pattern of `test_features_import_guard.py` / `test_datasets_torch_free.py` (subprocess `sys.executable -c` importing the module and asserting `"torch" not in sys.modules`).
- **`experiments/tests/test_ablation.py`:** copy `experiments/tests/test_run_cv.py` structure: `from site_cohort_fixtures import (TEMPLATE_PROTOCOL, TRAIN_DEFAULTS, make_v2_protocol, make_v3_protocol, run_cv_world, run_freeze_cli, synthetic_refit_block, write_frozen_protocol, write_v0_config)`; `frozen_world_v1`, `frozen_cv_world`, `cv_run_dirs`, `run_main(args, capsys)` helpers (`:50-70`); `import cv_common, run_cv` (works via `experiments/tests/conftest.py` sys.path); `SMALL = ["--n-boot","100","--probe-permutations","10"]`. Extend `site_cohort_fixtures.py` (`src/ai/tests/`) for a three-cache (12/8/8) world rather than a new fixture module. GPU-busy test uses the Phase 5 lease helper (see `src/ai/tests/test_gpu_lease.py`, `experiments/tests/test_gpu_lease_cli.py`).
- **`test_inference.py::TestMultiEncoderPipeline`:** use `make_tiny_encoder(encoder_id=..., resize_backend="torch")` (`conftest.py:98-106`, keywords exist) - the default spec uses PIL resize and would raise `UnsupportedPreprocessingError` in `extract_features_multi`.
- **`test_multi_encoder_api.py`:** `_synthetic_spec` / `install_synthetic_encoder(monkeypatch, weights_dir, encoder_id, ...)` (`:26-50`) with `monkeypatch.setitem(ENCODER_SPECS, ...)`, worker disabled.
- **`test_phase9_real_tcga.py`:** clone `src/backend/tests/test_phase7_real_tcga.py`: module docstring declaring R-40 (never write into real `data/`), `_real_locations()` built from `data_root()`, `_missing_prerequisite()` returning a reason string -> `pytest.skip(reason)`, link/copy read-only inputs into `tmp_path`, `Settings` + `create_app` + `TestClient`, `privacy.scan_public_payload` with `FORBIDDEN_FINDINGS = {"TCGA_BARCODE","GDC_UUID","PATH_LIKE"}`, `model_confidence(result)`.

---

## Shared Patterns

### Torch-free contract/API layer
**Source:** `src/ai/wsi_ai/models/checkpoint.py` (torch imported only inside `save_checkpoint`/`load_checkpoint`), `inference/results.py`, `models/model_registry.py`, `models/factory.py` (string targets).
**Apply to:** `checkpoint.py` edits, `results.py` edits, `model_card.py`, `wording.py`, backend service/schemas. Enforced by `test_api_process_does_not_import_torch` (extend at `test_analysis_api.py:~178-196`).

### Validate before load; never raise from `validate()`
**Source:** `checkpoint.py:158-170, 205-258, 436-` (`read_contract`: parse -> `from_dict` -> `validate()` -> `CheckpointError("Invalid checkpoint contract: " + "; ".join(errors))`).
**Apply to:** `_validate_dual_path`, `validate_model_card`, any new `*_problems(...) -> list[str]` helper in `register_model.py` and `run_ablation.py` preflight.

### Additive schemas (older readers/clients keep working)
**Source:** `CheckpointContract.from_dict` ignores unknown keys (`:141-156`), `ABMILConfig.from_dict` (`abmil.py:55-57`), pydantic optional defaults (`schemas/analysis.py`), `_result_fields` drops unknown keys, TS optional fields (`api.ts`).
**Apply to:** every new contract/result/API/TS field.

### Atomic publish of artifacts
**Source:** `save_checkpoint` tmp dir + `atomic_publish_dir` (`checkpoint.py:~237-262`), `pipeline._write_result` (`:215-237`), `runner._write_json_atomic` (`:472-480`: tmp with pid suffix + `os.replace`), `register_model` copytree-then-rename.
**Apply to:** `run_ablation` manifests/summaries, `verify_inference` (read-only), frozen_set.json, `stats_compare` outputs.

### Privacy gate on every written/printed payload
**Source:** `assert_public_payload_clean(report)` before `_write_json_atomic` (`runner.py:615-616`, `refit_model._write_json_atomic`), `scan_public_payload` / `scan_run_dir(..., check_test_ids=...)`, `analyze_cv._checked_report`.
**Apply to:** all JSON/Markdown the new CLIs write (REPORT.md, `comparisons.json`, `table5.json`, `frozen_set.json`, `site_effect.json`, the D-44 fixture file with `forbid_internal_ids=False`).

### CLI error and exit-code convention
**Source:** `cv_common.CliError(code, message[, payload])` + `EXIT_*` constants; `run_cv.main`; `register_model.RegisterError`/`_refuse`; `freeze_cv_split.CliError(code, error, message)`.
**Apply to:** `run_ablation.py`, `stats_compare.py`, `verify_inference.py` (exit 1 on failure; prints JSON). Never fall back to CPU on 5/6.

### Held-out test lock (never touched)
**Source:** `cv_common.lock_status/read_lock/held_out_lock`, `wsi_ai.evaluation.test_lock.TestLock` (keyed by `test_set_sha256`, D-42), `runner._refuse_locked_ids` (`:518`), `_check_no_test_ids`, `_final_scan`.
**Apply to:** every stage of `run_ablation` (before and after), freeze stage re-check, registration.

### Run-dir/path helpers
**Source:** `wsi_ai.runtime.paths` (`experiments_runs_dir`, `eval_locks_dir`, `splits_dir`, `models_dir`, `processed_dir`, `gpu_lock_path`, `assert_run_dir_allowed`, `resolve_run_dir` direct child only), `cv_common.resolve_run_ref` (`cv_common.py:1097`, nested ok).
**Apply to:** all three CV-run consumers (DR-03) and the nested `variants/<V>` and `refit/<V>` layout. Tests tmp-isolate every data dir (autouse fixture points `WSI_*` at tmp); real runs only under `experiments/runs/` (git-ignored).

### GPU lease (one per invocation, never inside units)
**Source:** `run_cv._open_session` and `runner._require_caller_lease`; `session.lease.update_holder(progress=...)`.
**Apply to:** `run_ablation --stage cv/refit/sensitivity`. This plan's running Phase 8 job holds the lease: do not run any GPU path during planning verification.

---

## No Analog Found

| File | Role | Data Flow | Reason / fallback |
|------|------|-----------|-------------------|
| `src/ai/wsi_ai/models/dual_path.py` internals (aligners, SE channel attention, residual MLP, channel-gate stats) | model | transform | No SE/channel-attention or per-branch alignment code exists. Use `abmil.py` for shell/chunking/config; take the module math from RESEARCH.md/CONTEXT D-07/D-08 (exact param counts D-09). |
| `src/ai/tests/fixtures/inference_pipeline_versions.json` (D-44) | fixture | file-I/O | Existing JSON fixtures live in `src/ai/tests/fixtures/` and `tests/data/`; none is a versioned multi-case inference-result fixture. Build from a real pre-bump `result.json` (record before the bump commit) and validate with `load_inference_result` + backend `InferenceResult`. |
| `src/ai/wsi_ai/evaluation/wording.py` | utility | transform | Closest is `model_card.calibration_qualification`; no existing "significance-gated wording" helper. Follow its pure-function + module-constants style. |

## Metadata

**Analog search scope:** `src/ai/wsi_ai/{models,inference,training,evaluation,workers,tasks}`, `src/ai/tests`, `src/backend/app/{schemas,services}`, `src/backend/tests`, `src/frontend/src/{services,features/analysis}`, `experiments/*.py`, `experiments/configs`, `experiments/tests`.
**Files read directly:** abmil.py, factory.py, checkpoint.py, results.py, predictor.py, pipeline.py, runner.py (core sections), cv_common.py (selected), run_cv.py (header+`_run`), register_model.py, freeze_cv_split.py, refit_model.py (head+`_run` start), analysis_worker.py (selected), analysis_service.py (selected), schemas/analysis.py (selected), api.ts/AnalysisPanel.tsx (selected), stats.py (primitives), bias.py (selected), model_card.py (selected), test_cv_runner.py, test_run_cv.py, test_phase7_real_tcga.py, test_multi_encoder_api.py, tcga_nsclc_v0_cv.yaml.
**Pattern extraction date:** 2026-10-17
