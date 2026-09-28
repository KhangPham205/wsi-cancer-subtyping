# Phase 9: AGDPF-WSI fusion model & Table-5 ablation - Context

**Gathered:** 2026-09-28
**Status:** Ready for planning
**Milestone:** v1.0 ClinicGraphRAG-WSI · **Requirements:** FUS-01, FUS-02, FUS-03, FUS-04, FUS-05 · **Honesty target:** FUS-01 I+S · FUS-02 I+S (09-02), R once the registered V4 predicts on a real development slide (09-03) · FUS-03 L · FUS-04 L+R · FUS-05 L. Every L number is a CV **model-selection estimate**. The site-disjoint test stays LOCKED (0 accesses) until Phase 16. · **Depends on:** Phase 7, which provides:
- the frozen `eval_protocol.yaml` with `deployed_variant: V4`;
- `cv_split_v1.json` and the shared lr;
- `run_training()`, `analyze_cv`, `refit_model`, `model_card` and `register_model`;
- the registered V0.

Phase 8, which provides:
- the ConvNeXtV2/Swin specs and `extract_features_multi`;
- `encoder_ids` in the API;
- the cohort caches.

Transitively it also depends on Phase 5 (contract 1.1, `build_model`, multi-part bags, trainer, statistics, test lock, `GpuLease`), Phase 6 (cohort, labels) and Phase 4 (MPP tolerance).

<domain>
## Phase Boundary

**Delivers.** The paper's vision contribution (AGDPF-Net, PAPER §3 / Fig. 1 / Table 5), adapted to WSI MIL under D1, in seven parts:
1. **`wsi_ai.models.dual_path`**, architecture id `dual_path_abmil` (R-07).
   - Each branch: LN → align 768→256.
   - The branches are fused per instance *inside* the ABMIL instance encoder.
   - Then the existing gated ABMIL and a linear head.
   - One class expresses V1–V5.
2. **Contract support.** Architecture-specific checkpoint-1.1 validation, registration in the Phase 5 factory, and dual-path cross-branch compatibility tests.
3. **Per-patch class contributions.** The exact contribution `a_i·(W_c h_i + b_c)` for **every** linear-head ABMIL model, V0 included, stored in `attention.h5` (REPORT-UI F6/U4).
4. **Multi-encoder inference end to end** (pipeline → worker → API → minimal AnalysisPanel text).
   - Result/attention schema 1.1.
   - Removes Phase 8's multi-encoder predict guard (08 D-32).
   - Makes the **only `INFERENCE_PIPELINE_VERSION` bump of v1.0: `1.0.0 → 1.1.0`** (R-08).
5. **The ablation runners.** `experiments/run_ablation.py` and `experiments/stats_compare.py` run V0–V5 on the **identical frozen site-preserved 5×3 folds** with the R-11 config.
   - Primary test: corrected repeated-CV paired t-test + Holm over H1–H3.
   - A labelled paper-style column.
   - A REPORT.md generated from JSON, using the small-n wording.
6. **Refits and deployment.**
   - V1–V5 are refit, each with a pooled-OOF temperature. V0 in the refit set is the Phase 7 registered refit.
   - `refit/frozen_set.json` is the Phase 16 refit set.
   - The pre-registered **V4** is registered as `deployed`, with an extended model card, and becomes the app's default model.
7. **FUS-05.** Patient-grouped CV of V0 and V4, compared with the primary site-preserved CV, as a descriptive site-effect sensitivity analysis.

**Not in this phase:**

| Item | Owner |
|---|---|
| Test unlock, test metrics, test calibration, strata on test, attention randomisation/deletion/stability checks, test metrics on the model card | Phase 16 |
| Heatmap/contribution rendering, heatmap/cells/overview endpoints, `GET /api/models/{id}/card`, Screening tab, ModelCard UI, i18n | Phase 10 (reads the attention.h5 1.1 schema produced here) |
| Encoder specs, weights, `extract_features_multi`, `encoder_ids` on the feature API, AnalysisPanel encoder selection, cohort caches | Phase 8 (consumed) |
| CV splitter, contract 1.1 base, `build_model`, multi-part bags, scheduler, statistics library, test lock, `GpuLease` | Phase 5 (consumed) |
| V0 CV, pilot G / shared lr, protocol freeze, `run_training` runner, `model_card.py`, V0 registration | Phase 7 (consumed) |
| GroundedInput / insights / reports that cite `inference_id` | Phases 13–15 (created only after 09-02 lands) |
| Priority-aware lease yielding for batch CLIs | Phase 14 |
| V7 (Swin 2×2), fusion alternatives F-a/F-b/F-c | Deferred |
</domain>

<decisions>
## Implementation Decisions

### A. Inputs, honesty, test lock, scheduling
- **D-01 Honesty labels (R-23, EVALUATION §8).**
  - Real runs record `honesty_level: "TRAINED-ON-REAL"`. Every table carries `"model-selection estimate (site-preserved 5×3 CV on the development set)"`, n patients/slides, the CI method and the resampling unit.
  - Synthetic runs record `SYNTHETIC-TESTED`. REPORT.md starts with `SYNTHETIC FIXTURE — pipeline check only, not performance`, has no paper-comparison table, and never says "model-selection estimate".
- **D-02 Preflight.** `run_ablation.py --preflight` prints a PASS/FAIL checklist and exits 0 or 2. Every real stage runs it first. It checks:
  - (a) `experiments/configs/eval_protocol.yaml`:
    - sha256 == config `eval_protocol_sha256` == the Phase 7 pin;
    - committed and clean (`git status --porcelain` empty for the file);
    - has `deployed_variant`, `hypotheses`, `alpha`, `holm_family`, `bootstrap`, `temperature_rule` and `primary_metric: cv_roc_auc`.
  - (b) `data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json` sha == its `.sha256` file == config `cv.split_sha256`.
  - (c) `experiments/configs/tcga_nsclc_shared_hparams.yaml` is present; it supplies `learning_rate`.
  - (d) The config `training` block (minus lr) equals `train_paper_defaults.yaml` and the Phase 7 `tcga_nsclc_v0_cv.yaml` training block.
  - (e) Every dev slide has resnet, ConvNeXtV2 and Swin caches on the `extraction_id` listed in `data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json`, and Phase 8's `experiments/runs/features_tcga_nsclc_v1/coverage.json` is N/N.
  - (f) All three encoders are `available`, with the sha verified and the licence accepted. This pins the `FeatureSelector` sha.
  - (g) The registered `tcga_nsclc_v0_abmil_resnet50trunc_v1` exists.
  - (h) The Phase 5 test-lock count is 0.
  - (i) For `--stage refit` only: `INFERENCE_PIPELINE_VERSION == "1.1.0"`, i.e. 09-02 is merged.
- **D-03 Test lock** (inherits 07 D-03).
  - Every config has `test_policy: locked`, and the dataset is filtered to `split != "test"` **before** `resolve_bags`.
  - `TestAccessRefused` → exit 4.
  - At run end, a scan asserts that no test `slide_id` appears in any file under the run dir (`run_manifest.test_ids_absent: true`).
  - The test-lock access count is read before and after the run; it must be 0 and is printed in every report ("test accessed 0 times").
  - App checks use development slides only; CMU-1 is optional and for mechanics only.
- **D-04 Scheduling (R-08).**
  - 09-01 and 09-02 are data-independent. They need Phase 5 and Phase 8 plan 08-02 **code**, not the cohort.
  - 09-02 must merge before Phase 13/14 persist any `ins_`/`ans_`/`rep_` that cites an `inference_id` of a `trained_on_labeled_data` model. Schedule it immediately after 08-02.
  - 09-03 real runs need Phase 7 to be complete and Phase 8 coverage N/N.

### B. Model `src/ai/wsi_ai/models/dual_path.py` (torch; worker/experiments only)
- **D-05 Module and constants.** The module is imported only lazily by the factory, never by `checkpoint.py`, `model_registry.py` or anything the API imports. The torch-free constants live in `checkpoint.py`:
  - `DUAL_PATH_ARCHITECTURE = "dual_path_abmil"`;
  - `DUAL_PATH_BRANCH_ROLES = ("cnn", "transformer")`;
  - `DUAL_PATH_FUSIONS = ("concat", "concat_channel_attention", "concat_residual_mlp", "late_channel_attention")`.

  `dual_path.py` imports them from there.
- **D-06 Config.** `@dataclass(frozen=True) class DualPathABMILConfig(ABMILConfig)`, with every new field defaulted:
  - `dropout: float = 0.35` (overrides the ABMIL default of 0.25; R-07);
  - `branch_roles: tuple[str, ...] = ("cnn", "transformer")`, `branch_dims: tuple[int, ...] = (768, 768)`;
  - `input_norm: str = "layernorm"` (`"layernorm" | "none"`);
  - `align_dim: int = 256`, `align_activation: str = "gelu"` (only value in v1.0), `align_dropout: float = 0.35`;
  - `fusion: str = "concat_channel_attention"`, `fusion_scope: str = "instance"` (`"bag"` only with `late_channel_attention`);
  - `ca_reduction: int = 16`, `ca_gate: str = "sigmoid"` (only value).

  Inherited fields: `in_dim` (**must equal `sum(branch_dims)`**, so the existing `model_config.in_dim == embedding_dim` rule at `checkpoint.py:139-140` holds), `num_classes`, `hidden_dim=256`, `attention_dim=128`, `gated=True`.

  `__post_init__` calls `super().__post_init__()` and then enforces:
  - roles unique and ⊂ `DUAL_PATH_BRANCH_ROLES`;
  - `len(branch_roles) == len(branch_dims) ∈ {1, 2}`;
  - fusion in `DUAL_PATH_FUSIONS`; one branch ⇒ `fusion == "concat"`;
  - `fusion_scope == "bag"` ⇔ `late_channel_attention`;
  - `(align_dim·B) % ca_reduction == 0` for the gated and MLP fusions;
  - `0 ≤ align_dropout < 1`.

  `to_dict()` emits lists (JSON). `from_dict()` turns lists back into tuples and ignores unknown keys.
- **D-07 Forward (V4, VISION §5.1).** For patch i:
  - `u_b = Dropout_0.35(GELU(W_b·LN_b(x_b)))`, 768→256 per branch;
  - `u = [u_cnn ‖ u_transformer]` (512);
  - fusion:
    - `concat`: `v = u`;
    - `concat_channel_attention`: `g = σ(W2·ReLU(W1·u))` with W1 512→32 and W2 32→512, then `v = u ⊙ g`;
    - `concat_residual_mlp` (V5): `v = u + W2·ReLU(W1·u)`, with no sigmoid;
  - `h = Dropout_0.35(ReLU(W_h·v))`, 512→256; then gated attention (V, U: 256→128), `z = Σ a_i h_i`, `logits = W_cls z + b`.

  Dropout goes **only** after each alignment and in the instance encoder. There is none on g, on the attention branch or on z.

  The bag input is `[N, Σd]`, concatenated in contract `encoders[]` order == `branch_roles` order. `split_branches(bag) -> list[Tensor]` slices it by `branch_dims`.
- **D-08 Classes and state-dict names.**
  - `class DualPathABMIL(ABMIL)`: `architecture = "dual_path_abmil"`, `supports_class_contribution = True`. It overrides `_build_instance_encoder(config)` (D-11) to return `DualPathInstanceEncoder`.
  - `DualPathInstanceEncoder(nn.Module)`:
    - `aligners: nn.ModuleList[BranchAligner]`, where each aligner has `norm` (LayerNorm or Identity), `proj: Linear(d_b, align_dim)`, GELU and `drop`;
    - `fusion: ChannelAttentionFusion | ResidualMLPFusion | None`, each with `fc1: Linear(F, F//r)` and `fc2: Linear(F//r, F)`;
    - `project: Linear(align_dim·B, hidden_dim)`, then ReLU and `drop: Dropout(dropout)`;
    - `forward(x, stats: dict | None = None) -> Tensor[n, hidden]`.
  - `ChannelAttentionFusion` writes `stats["channel_gate_mean"]`, a `[n, B]` tensor holding the mean of g over each branch's `align_dim` channels, when `stats` is not None.
  - `count_parameters(model) -> int`.
  - PyTorch default init, seeded; no zero-init.
  - Pinned keys (test): `instance_encoder.aligners.{b}.norm.*`, `instance_encoder.aligners.{b}.proj.*`, `instance_encoder.fusion.fc1.*`, `instance_encoder.fusion.fc2.*`, `instance_encoder.project.*`, `attention_v.*`, `attention_u.*`, `attention_w.*`, `classifier.*`.
- **D-09 Exact parameter counts** (C=2; tested; recomputed from VISION §5.2 and verified by hand here):

  | Variant | Params |
  |---|---|
  | V0 `abmil` in_dim 1024 | 328,835 |
  | V1 / V2 | 330,627 |
  | V3 | 594,563 |
  | V4 | 627,875 |
  | V5 | 627,875 |
  | V6 (if ever implemented) | 694,564 |

- **D-10 V6 and V7 are not implemented in v1.0** (FUS-01 marks them optional).
  - `late_channel_attention` stays in the validator enum (R-07).
  - The factory raises `CheckpointError("fusion 'late_channel_attention' (V6) is not implemented in v1.0")`.
  - The config lists `V6: {enabled: false}`, and `docs/TODO.md` records "V6/V7: not implemented (optional)". See Discretion.

### C. ABMIL hook and class contributions (`src/ai/wsi_ai/models/abmil.py`, backward compatible)
- **D-11 ABMIL changes.**
  - Class attribute `supports_class_contribution = True`.
  - `__init__` sets `self.instance_encoder = self._build_instance_encoder(config)`. The default returns the existing `nn.Sequential(Linear, ReLU, Dropout)` (`abmil.py:73-77`), so the keys `instance_encoder.0.*` and every 1.0 checkpoint are unchanged (pinned test).
  - `_encode(x, stats)` defaults to `self.instance_encoder(x)`; `DualPathABMIL` forwards `stats`. It is used by the unchunked path and by both passes of `_chunked_pool` (`:108-119`). Stats are collected only in the unchunked path and in pass 2.
  - `forward(bag, instance_chunk_size=None, *, return_contributions: bool = False, return_instance_stats: bool = False)`.
  - `ABMILOutput` (`:60-64`) gains `class_contribution: torch.Tensor | None = None` (`[N, C]`) and `instance_stats: dict[str, torch.Tensor] = field(default_factory=dict)`.
  - Unchunked: `contrib = attention[:, None] * self.classifier(h)`. Chunked pass 2 computes `attention[i:j, None] * self.classifier(h_chunk)` and concatenates. The training path is unchanged.
- **D-12 Identity and tolerances.** `contrib.sum(0) == logits` holds exactly, because Σa_i = 1 and the head is linear including its bias (REPORT-UI F6).
  - Unit tests use atol 1e-5 (fp32, N ≤ 2000).
  - On real slides, `class_contribution_residual_max` (float64) must be ≤ 1e-3, and the actual value is recorded.

### D. Contract, factory, compatibility (torch-free `checkpoint.py`)
- **D-13 Validation.**
  - `SUPPORTED_ARCHITECTURES` (`checkpoint.py:43`) gains `"dual_path_abmil"`.
  - `_validate_dual_path(self) -> list[str]` is called from `validate()` (`:118-147`) when the architecture is dual-path. It checks:
    - `format_version == "1.1"`;
    - `len(encoders) == len(model_config.branch_roles)`, `encoders[k].role == branch_roles[k]`, roles unique;
    - `encoders[k].embedding_dim == branch_dims[k]` and `sum(branch_dims) == embedding_dim == model_config.in_dim`;
    - the D-06 fusion, scope and reduction rules;
    - legacy `encoder` equals `encoders[0]` on `encoder_id`, `encoder_version`, `encoder_weights_sha256` and `preprocessing_fingerprint`.
  - `summary()` (`:149-165`) adds `fusion` (None for `abmil`). The validator stays torch-free (subprocess test).
- **D-14 Factory.** `"dual_path_abmil"` is registered in Phase 5's `wsi_ai.models.build_model(architecture, config_dict)`, which lazily imports `DualPathABMIL` and `DualPathABMILConfig`. `load_checkpoint` already dispatches through the factory after Phase 5 (it replaces `ABMIL` at `checkpoint.py:285`); loading uses a strict `load_state_dict`.
- **D-15 Cross-branch compatibility.** This is Phase 5's `check_features_compatibility(contract, manifests)` (CTR-04).
  - Phase 9 adds dual-path tests. It adds the rule itself only if Phase 5 lacks it: every part shares `identity.extraction_id`, `identity.manifest_fingerprint` and `identity.slide_version` (all fields of `FeatureCacheIdentity`, `feature_store.py:66-105`) plus `patch_count`.
  - The per-part identity checks work as at `checkpoint.py:198-202`.
  - A violation raises `IncompatibleCheckpointError` → `incompatible_model` (`analysis_worker.py:152`). Missing branch weights or an unaccepted licence → `encoder_unavailable` (`:149`). **No new error codes.**
- **D-16 Dual-path contract content (VISION §5.3).**
  - `format_version "1.1"`, `architecture "dual_path_abmil"`, `embedding_dim = Σ branch_dims`, `encoder = encoders[0]`.
  - `encoders[]` in role order: `{role, encoder_id, encoder_version, encoder_weights_sha256, preprocessing_fingerprint, embedding_dim, license}`, plus whatever fields Phase 5 adds.
  - `model_config = DualPathABMILConfig.to_dict()`.
  - `patch_extraction` = the Phase 7 D-10 patch signature.
  - `calibration` = the Phase 7 D-27 block (`method: "temperature_scaling"`, `temperature`, `fitted_on`, `n_predictions`, `source_run_id`, `after_crossfit`, `note`).
  - `training.cv` = the Phase 7 block.
  - New: `training.ablation = {variant_id, table5_row, ablation_run_id, eval_protocol_sha256, cv_split_sha256, deployed_by_protocol: bool}`.

### E. Inference pipeline 1.1.0 (09-02)
- **D-17 `inference/results.py`** (torch-free; h5py imported inside functions only).
  - `INFERENCE_PIPELINE_VERSION = "1.1.0"` (`results.py:25`). This is **the only change to this constant in v1.0**.
  - `compute_inference_id` and `bag_feature_key` stay as Phase 5 defined them (CTR-03; expected `feature_ids[0]` for one part, else a contract-order join). They are not redefined here.
  - New constants: `ATTENTION_SCHEMA_VERSION = "1.1"`, `ATTN_ATTENTION = "attention"`, `ATTN_CLASS_CONTRIBUTION = "class_contribution"`, `ATTN_LOGITS = "logits"`, `ATTN_CHANNEL_GATE_MEAN = "channel_gate_mean"`.
  - New `load_attention_arrays(processed_dir, slide_id, inference_id, datasets: Sequence[str] | None = None) -> dict[str, Any] | None`. It returns the arrays plus `attrs`, or None for an invalid id or a missing file. It is for Phase 10.
  - New `verify_inference_artifacts(processed_dir, slide_id, inference_id, *, expected_patch_count: int | None = None) -> dict`, returning `{pipeline_version, schema_version, rows, attention_sum, has_class_contribution, contribution_residual_max, logits_match_result, ok, problems[]}`.
- **D-18 Predictor** (`predictor.py:27-90`).
  - `Prediction` gains `class_contribution: np.ndarray | None = None` (`[N, C]` float32), `instance_stats: dict[str, np.ndarray]` (for example `channel_gate_mean [N, B]`), `calibrated_probabilities(temperature: float) -> np.ndarray` (= softmax(logits/T)), and `contribution_residual_max() -> float | None` (float64).
  - `MILPredictor.predict(embeddings, *, return_contributions=True, return_instance_stats=True)`. A model with `supports_class_contribution == False` gives None.
  - Phase 7's calibrated-probability code (07 D-30) switches to `calibrated_probabilities`.
- **D-19 `run_slide_inference`** (`pipeline.py:75-192`):
  1. Take the parts from `contract.encoders` (Phase 5 normalises 1.0 → `[encoder]`).
  2. For each part, apply the checks of `:96-103`, then `FeatureCacheIdentity.build` and `find_feature_cache` (`:106-117`).
  3. Load **only** the missing parts' encoders and run one `extract_features_multi(...)` pass (08 D-19), with `release_cuda_memory()` in `finally`. A legacy single PIL-resize spec keeps `extract_features` (`:118-134`).
  4. Call `check_features_compatibility(contract, [e.manifest …])`, then build `bag = np.concatenate([e.load_embeddings() …], axis=1)` in contract order, asserting equal row counts.
  5. `inference_id = compute_inference_id(bag_feature_key([...]), model_id, weights_sha256)` replaces `:136`. An existing result is reused as at `:137-141`.
  6. `predict(..., return_contributions=True, return_instance_stats=True)`.
  7. `_write_result` writes the v1.1 artifacts (D-20, D-21).
- **D-20 `attention.h5` schema 1.1.** The existing datasets at `pipeline.py:204-212` are unchanged. New:
  - `class_contribution` `[N, C]` float32, with attrs `definition = "a_i*(W_c h_i + b_c); column sums equal the logits"` and `logit_space = "raw (pre-temperature)"`;
  - `logits` `[C]` float32;
  - optionally `channel_gate_mean` `[N, B]` float32, for `concat_channel_attention` only, with attrs `branch_roles` (JSON) and `note = "channel-gate summary, not importance; association only"`;
  - file attrs `schema_version="1.1"`, `pipeline_version="1.1.0"` and `class_names` (JSON), next to the existing `inference_id` and `note`.
- **D-21 `result.json` 1.1.0.** New keys:
  - `encoder_ids: list[str]`, `feature_cache_ids: list[str]` and `feature_cache_hits: list[bool]`, all in contract order;
  - `bag_feature_key`, `model_fusion: str | None`;
  - `class_logits: dict[str, float]`, `has_class_contribution: bool`, `class_contribution_residual_max: float | None`;
  - `calibrated: bool`, which is true iff `calibration` is present;
  - `attention_schema_version: "1.1"`.

  Kept from Phase 7: `calibration` and `calibrated_class_probabilities`. The legacy `encoder_id`, `encoder_version`, `encoder_category` and `feature_cache_id` refer to part 0, and `feature_cache_hit` = all(hits). `class_probabilities` stays the **raw** softmax. `runtime.feature_extraction` is null if every part hit, otherwise the shared pass's runtime.

  Consequences of the bump:
  - Every pre-existing `inf_…` (Phase 3 fixtures, Phase 7 V0 results) is orphaned but stays readable (`load_inference_result` does not check the version, `results.py:38-48`). Nothing is deleted.
  - A re-predict computes the new id, cache-hits the features and costs about 1 s of MIL.

### F. Worker, backend, frontend (09-02; no new routes, error codes or `WSI_*` settings)
- **D-22 Worker.**
  - The job spec gains `feature_ids: list[str]` (contract order, informational); `feature_id` stays part 0.
  - `run_inference_job` (`analysis_worker.py:107-133`) also returns `feature_cache_ids`, `encoder_ids` and `has_class_contribution`.
  - The dedup key stays `inference_id`. The lease, Ollama unload and ≥ 2 GiB VRAM pre-check behave as in Phase 5 and 08 D-26, and apply before loading encoders for missing parts.
- **D-23 Backend** (all additions optional with defaults, so 1.0.0 results still validate).
  - `InferenceResult` (`schemas/analysis.py:134-161`) gains `encoder_ids: list[str] = []`, `feature_cache_ids: list[str] = []`, `feature_cache_hits: list[bool] = []`, `bag_feature_key: str | None = None`, `model_fusion: str | None = None`, `class_logits: dict[str, float] | None = None`, `has_class_contribution: bool = False`, `class_contribution_residual_max: float | None = None`, `calibrated: bool | None = None` and `attention_schema_version: str | None = None`. Phase 7's `calibration` and `calibrated_class_probabilities` are kept.
  - `InferenceStatusResponse` (`:164-171`) gains `feature_ids: list[str] = []`.
  - `ModelInfo` (`:60-72`) gains `fusion: str | None = None` (from `summary()`), `variant_id: str | None = None` (card `variant`) and `deployed: bool = False` (card `deployment.status == "deployed"`; if several models claim it, only the newest `created_at` is marked). Phase 8 adds `encoder_ids`; Phase 7 adds the card summary fields.
  - `AnalysisService.submit_prediction` (`analysis_service.py:270-311`):
    - removes the 08 D-32 guard;
    - iterates the contract encoders with the `_encoder` / fingerprint checks of `:284-288`;
    - computes every `feature_id`, then `bag_feature_key`, then `inference_id` (replacing `:290-291`);
    - submits **one** `inference` job with `feature_ids`.
  - `get_inference` (`:313-332`) fills `feature_ids`.
- **D-24 Frontend (minimal; the Screening UI belongs to Phase 10).**
  - `services/api.ts` mirrors the new optional fields on `ModelInfo` (`:278-291`), `InferenceResult` (`:333-361`) and `InferenceStatusResponse`.
  - In `AnalysisPanel.tsx`, the default model becomes `availableModels.find(m => m.deployed) ?? availableModels[0]`, replacing `:89`.
  - `PredictionView` (`:322-369`) shows `encoder_ids.join(" + ")` instead of `encoder_id` (`:353`) when there is more than one, and adds a `Pipeline {pipeline_version}` meta line.
  - All strings stay English.

### G. Training runner and variant matrix (09-03)
- **D-25 Generalise Phase 7's runner** `src/ai/wsi_ai/training/runner.py` (`run_training(spec: TrainingRunSpec) -> TrainingRunOutput`, 07 D-14). If Phase 5/7 already made it generic, only the tests are added.
  - `cfg["architecture"] ∈ {"abmil", "dual_path_abmil"}` builds the model via `build_model`.
  - `cfg["features"]["encoders"]: [{role, encoder_id, encoder_weights_dir}]` maps to Phase 5 multi-part `resolve_bags(..., selectors=[FeatureSelector…])`, grouped by extraction. The legacy `features.encoder_id` is still accepted.
  - The dual-path config is `DualPathABMILConfig(in_dim=Σd, num_classes, branch_roles, branch_dims=<resolved part dims>, **cfg["model"])`. The dims come **from the caches** and are never hard-coded.
  - Contract `encoders[]` carries the role and `get_encoder_spec(id).license` (torch-free). `training.ablation` is added when `cfg["ablation"]` exists.
  - Seeded subsampling uses one shared index per multi-part bag (Phase 5), so every variant sees identical patch rows for the same (seed, epoch, bag). This is tested.
- **D-26 Variants** (VISION §6; EVALUATION §3.10). Only the branch set and the fusion vary.

  | ID | Table 5 row | Architecture | Branches (role:encoder) | Fusion | Refit model_id |
  |---|---|---|---|---|---|
  | V0 | baseline | `abmil` | resnet50_trunc_imagenet | — | Phase 7 `tcga_nsclc_v0_abmil_resnet50trunc_v1` |
  | V1 | single CNN | `dual_path_abmil` | cnn:convnextv2_tiny_in22k_imagenet | concat | `tcga_nsclc_v1_dual_path_abmil_convnextv2t_v1` |
  | V2 | single transformer | `dual_path_abmil` | transformer:swin_tiny_in22k_imagenet | concat | `tcga_nsclc_v2_dual_path_abmil_swint_v1` |
  | V3 | dual concat | `dual_path_abmil` | cnn + transformer | concat | `tcga_nsclc_v3_dual_path_abmil_convnextv2t_swint_v1` |
  | **V4** | dual + CA (deployed) | `dual_path_abmil` | cnn + transformer | concat_channel_attention (r=16) | `tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1` |
  | V5 | param-matched control | `dual_path_abmil` | cnn + transformer | concat_residual_mlp (r=16) | `tcga_nsclc_v5_dual_path_abmil_convnextv2t_swint_v1` |
  | V6 | late fusion | — | — | `enabled: false` (D-10) | — |

  The ids follow 07 D-26. Fold model ids are `tcga_nsclc_ablation_<v>__r{r}f{k}`, following 07 D-14.
- **D-27 Config `experiments/configs/ablation_table5.yaml`** (schema `ablation-config/1.0`; paths relative to the file, `train_mil.py:55-59` convention).
  - Top-level keys: `run_kind: ablation`, `task_config: tcga_nsclc_luad_lusc.yaml`, `data_dir: ../../data/raw`, `processed_dir: ../../data/processed`, `output_dir: ../runs`, `encoder_weights_dir: ../../data/models/encoders`.
  - Split and protocol pins:
    - `cv: {split_file: ../../data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json, split_sha256}`;
    - `eval_protocol: eval_protocol.yaml` with `eval_protocol_sha256`;
    - `shared_hparams: tcga_nsclc_shared_hparams.yaml` with `shared_hparams_sha256`.
  - Run policy: `provenance: trained_on_labeled_data`, `test_policy: locked`, `missing_features: error` (enforced; skipping breaks pairing).
  - `patch_extraction` = 07 D-10 (target_mpp 0.5, 256 px).
  - `training` = 07 D-13 values (epochs 100, wd 5e-4, `reduce_on_plateau` 0.5/2/1e-6, `val_loss`, patience 5, `inverse_frequency`, `max_instances_train` 8192, `grad_accum_bags` 1, `seed_base` 1337, deterministic).
  - Model blocks:
    - `model_common: {hidden_dim: 256, attention_dim: 128, dropout: 0.35, gated: true}`;
    - `dual_path_common: {input_norm: layernorm, align_dim: 256, align_activation: gelu, align_dropout: 0.35, ca_reduction: 16, ca_gate: sigmoid}`;
    - `encoders: {resnet: resnet50_trunc_imagenet, cnn: convnextv2_tiny_in22k_imagenet, transformer: swin_tiny_in22k_imagenet}`.
  - `variants` as in D-26, with `V0.source: rerun | import`. Per-variant overrides are limited to `branches`, `fusion` and `enabled`.
  - Remaining blocks:
    - `sensitivity.patient_grouped: {variants: [V0, V4], split_file: ../../data/splits/tcga_nsclc_luad_lusc/cv_split_patient_v1.json, split_sha256}`;
    - `reference_runs: {v0_cv: ../runs/<phase7 cv run>}`;
    - `budget: {max_projected_hours: 36}`.

### H. `experiments/run_ablation.py`
- **D-28 CLI:** `run_ablation.py --config PATH [--preflight] [--estimate] [--stage cv|analyze|sensitivity|refit|all] [--variants V0,…] [--resume RUN_DIR] [--dry-run] [--lease-timeout 600]`.
  - Exit codes follow 07 D-15: 0 ok · 2 config/protocol (including a dirty or mismatched protocol) · 3 split/leakage/extraction mismatch · 4 test access refused · 5 missing features · 75 `gpu_busy`.
  - The run id is `YYYYMMDD-HHMM_ablation_<config-sha8>` (EVALUATION §7).
  - `--dry-run` prints the unit plan (variant, repeat, fold, seed, n_train, n_inner, n_val) without training.
  - The run layout:

  ```
  experiments/runs/<run_id>/
    run_manifest.json  config.yaml  eval_protocol.yaml  shared_hparams.yaml  estimate.json
    variants/<V>/          # Phase-7-compatible CV run dir (accepted by analyze_cv / refit_model / register_model)
      config.yaml run_manifest.json cv/{folds.json, fold_{k}_rep_{r}/{report.json, checkpoint/<id>/}, oof_predictions.jsonl, summary.json}
      calibration/{temperature.json, oof_reliability.json}  bias/{strata.json[, site_probe.json, scanner_probe.json]}
    stats/{comparisons.json, table5.json, v0_reproducibility.json}
    refit/<V1..V5>/{run_manifest.json, report.json, checkpoint/<model_id>/}   refit/frozen_set.json(.sha256)
    sensitivity/<V0|V4>/…(same layout as variants/)   sensitivity/site_effect.json
    REPORT.md
  ```

- **D-29 Unit execution.**
  - A unit is (variant, repeat, fold). The order is repeat → fold → variant, so a partial run still yields paired units.
  - Each unit calls `run_training` with:
    - the frozen `cv_split_v1.json` folds and inner splits;
    - the shared lr (no retuning);
    - seed `1337+100·r+k`, identical across variants and asserted.
  - When the device is cuda, the unit acquires `GpuLease` (Ollama unload → `mem_get_info` check) **per unit** and releases it between units. There is never a CPU fallback: failure means exit 75.
  - The training device is decided once in `--estimate` by the 07 D-17 rule (cpu if the cpu epoch time ≤ 1.5 × cuda, on V4 r0f0, 3 epochs each) and fixed for the run.
  - Each unit atomically writes `report.json`, the fold checkpoint (kept for Phase 16 stability checks) and its OOF rows, using the 07 D-18 schema with logits.
  - `--resume` skips units whose report and checkpoint exist with a matching config sha.
  - V0 is re-run by default; the budget rule D-40 allows `source: import`, which copies the Phase 7 V0 units after checking sha equality of split, protocol and training block.
- **D-30 Guards.**
  - Every variant uses the same `extraction_id` per slide (exit 3).
  - Every unit records the same `cv_split_sha256` and slide lists.
  - Every variant's per-variant `training` block is byte-equal, asserted after materialising `variants/<V>/config.yaml`.
  - The test-id scan and lock count follow D-03.
  - The V0 re-run is compared with Phase 7's V0 per unit in `stats/v0_reproducibility.json`: max |ΔAUROC| > 0.02 is flagged, not gated (EVALUATION §8 eng. 8).
- **D-31 Per-variant analysis (`--stage analyze`).**
  - For each `variants/<V>`, call the Phase 7 `experiments/analyze_cv.py --run <dir>` code path (`wsi_ai.evaluation.cv_analysis`): `summary.json`, a single T on all pooled OOF logits (360 = 3 × 120) with cross-fitted after-T metrics, reliability data, and `bias.stratified_metrics`.
  - Site and scanner probes run only for V0 and V4. For V4 they use the concatenated mean-pooled branch features: `bias.mean_pooled_features` is extended to take a list of encoder ids if needed, and a `--skip-probes` flag is added if absent.
  - Then `stats_compare` runs.

### I. Statistics, wording and report
- **D-32 `experiments/stats_compare.py --run-dir RUN [--render-report] [--allow-partial]`** uses the Phase 5 `wsi_ai.evaluation.stats` functions under their landed names; the semantics are fixed here.
  - Per-unit metrics are recomputed from `oof_predictions.jsonl` with `binary_auroc` (positive class index 1 = LUSC) and cross-checked against `report.json` (|Δ| < 1e-9).
  - Primary metric: AUROC with J = 15. For each comparison, `x_j = AUROC(A) − AUROC(B)` over the paired units.
  - Test: `t = mean(x)/sqrt((1/J + n_te/n_tr)·s²)`, df = J−1.
    - `n_te/n_tr` = mean over units of |outer val| / |outer train incl. inner split|, the same definition as 07 D-19, and it is recorded.
    - CI: mean ± t₀.₉₇₅,₁₄ · √(…).
    - `d_z = mean/sd`.
    - W/T/L: win Δ > 0, tie |Δ| ≤ 1e-12, loss Δ < 0.
    - s² = 0 gives `null` plus a reason.
  - Hypotheses:
    - **H1** = V4 vs V3.
    - **H2** = V3 vs the better of V1/V2 by mean unit AUROC (tie → V1; the comparator is stated; a protocol-specified rule wins if present).
    - **H3** = V4 vs V0. The H3 wording notes the V0 256-native vs 224-resize confound (R-24).
  - Holm is applied over H1–H3 at the protocol `alpha` (0.05).
  - Descriptive, outside the family: X1 = V1 vs V2 and X2 = V5 vs V4.
  - Co-reported, descriptive only: Δ with corrected CI for balanced accuracy, accuracy and Brier.
  - Paper-style column: Welch t (`scipy.stats.ttest_ind(equal_var=False)`) + Holm + pooled-SD Cohen's d on repeat-0 fold scores (5 per variant), labelled "anti-conservative; assumptions violated; comparability only".
  - `stats/comparisons.json` (schema `ablation-comparisons/1.0`):
    - top-level `run_id, protocol_sha256, cv_split_sha256, honesty_level, estimate_label, test_access_count, alpha, J, n_ratio, h2_comparator{variant, rule}`, `complete: bool`;
    - `comparisons[]` of `{id, family, a, b, metric, J, mean_delta, sd_delta, ci95, t, df, p_raw, p_holm, d_z, wins, ties, losses, conclusion_code, wording, co_reported{…}, paper_style{repeat: 0, welch_t, welch_p, holm_p, cohen_d, label}}`.
  - `stats/table5.json` rows per variant: `{variant, table5_row, architecture, encoders[], licences[], fusion, params, roc_auc{mean, sd, ci95_corrected}, pooled_oof_roc_auc{rep_r: {value, ci95}}, balanced_accuracy, accuracy, macro_f1, brier, temperature, best_epoch_median, unit_seconds_median}` plus `paper_reference` (PAPER §4 Table 5, labelled "CT, 4 classes — not comparable").
  - It exits 2 on incomplete units unless `--allow-partial` is given, which writes `complete: false` and a PARTIAL banner.
- **D-33 Small-n wording** in a new torch-free `src/ai/wsi_ai/evaluation/wording.py`, reused by Phase 16.
  - Signature: `comparison_wording(*, a, b, metric, delta, ci95, p_adj, alpha, family) -> {"code", "text"}`.
  - Codes: `better | worse | no_detectable_difference | undefined`.
  - `better`/`worse` only when `family == "confirmatory"`, `p_adj < alpha` and the CI excludes 0.
  - Otherwise: "No detectable difference at this sample size between {a} and {b} (Δ = …, 95 % CI […], Holm-adjusted p = …)". Descriptive comparisons get "Descriptive only: …".
  - `BANNED_PHRASES = ("no difference", "equivalent", "outperform", "proves")`, which is tested.
  - Also `detectable_delta_statement(n_dev) -> str`, which gives the ≈ 0.04 AUROC statement (VISION §6).
- **D-34 REPORT.md** is generated from JSON only. Its contents:
  - the Table-5-style table;
  - the H1–H3 table with the wording;
  - the labelled paper-style column;
  - the reproducibility check;
  - calibration per variant (T; Brier/ECE before and cross-fitted after);
  - the sensitivity section;
  - the detectable-Δ statement;
  - licences (CC-BY-NC for V1/V3/V4/V5);
  - deviations P1–P6 and R-24;
  - the mandatory limitations (EVALUATION §8 honest reporting item 5);
  - "test accessed 0 times".

  A mean CV AUROC > 0.95 for any variant adds the "shortcut review required" section (07 D-21).

### J. Refit, frozen set, model card, registration
- **D-35 Refit (`--stage refit`, V1–V5).** Refit reuses the Phase 7 `experiments/refit_model.py` code path, called as `main([...])` with `--config variants/<V>/config.yaml --cv-run variants/<V> --model-id <D-26 id> --run-dir refit/<V>`. Add `--run-dir` if absent.
  - Refit trains on `refit.train_slide_ids` with `refit.inner_val_slide_ids` for early stopping, seed 1337 and the shared lr.
  - T is taken from `variants/<V>/calibration/temperature.json`. Transferring it to the refit is a documented approximation (EVALUATION §3.6).
  - V0 is **not** refit again: the refit set uses the Phase 7 registered V0, a single frozen V0.
- **D-36 `refit/frozen_set.json`** (schema `refit-set/1.0`, plus a `.sha256`). **This is the Phase 16 input.**
  - Fields: `{task_id, cv_split_sha256, eval_protocol_sha256, ablation_run_id, created_at, deployed_variant, deployed_model_id, frozen: true, variants: {V0: {model_id, source: "registered_phase7", checkpoint_ref: "registry:<id>", weights_sha256, contract_sha256, temperature}, V1..V5: {…, source: "refit", checkpoint_ref: "run:refit/<V>/checkpoint/<id>"}}}`.
  - No absolute paths.
  - `deployed_variant` is read from `eval_protocol.deployed_variant`, never from results.
- **D-37 Model card** (`src/ai/wsi_ai/models/model_card.py`, from 07 D-28; schema `model-card/1.1`; the validator accepts 1.0 and 1.1, and readers ignore unknown keys).
  - `build_model_card(..., *, ablation: dict | None = None, deployment: dict | None = None)`.
  - The card adds:
    - `encoders[]` entries of `{role, encoder_id, encoder_version, display_name, license, license_id, license_requires_acceptance, category, note: "ImageNet-pretrained, not a pathology foundation model"}`;
    - `license_notice: "Non-commercial use only (ConvNeXtV2 weights CC-BY-NC-4.0)"`, required whenever any encoder requires acceptance;
    - `variant: "V4"`, `architecture{name: "dual_path_abmil", fusion, description: "ConvNeXtV2-T + Swin-T (frozen, ImageNet-22k→1k) → per-patch LN/align 256 + SE channel attention (r=16) → gated ABMIL (256/128, dropout 0.35) → linear head"}`;
    - `ablation{run_id, estimate_label, hypotheses[{id, comparison, mean_delta, ci95, p_holm, conclusion_code, wording}], detectable_delta_note}`;
    - `deployment{status: "deployed", variant_id, selected_by: "eval_protocol.deployed_variant", eval_protocol_sha256}`;
    - `metrics.held_out_test = {status: "not_yet_evaluated", text: HELD_OUT_NOT_EVALUATED, test_access_count: 0}`;
    - `honesty_level: "TRAINED-ON-REAL"`.
  - Validation: a dual-path card needs ≥ 2 encoder entries (1 for V1/V2), each with a licence and the note; `deployment.status == "deployed"` requires `selected_by` as above and `variant_id == protocol deployed_variant`.
- **D-38 `register_model.py`** keeps the Phase 7 flags and exits (2 synthetic · 3 exists · 5 no `--cv-run` · 6 card invalid · 7 shortcut review).
  - New flags: `--ablation-run DIR`, which reads `stats/comparisons.json` into the card, and `--deployed`.
  - New exit 8: `--deployed` when the variant ≠ protocol `deployed_variant` or the protocol sha mismatches.
  - Only V4 is registered; V1–V3 and V5 stay in the run dir as part of the refit set. V0 stays registered and selectable.

### K. Sensitivity (FUS-05)
- **D-39 Patient-grouped sensitivity.**
  - `experiments/freeze_cv_split.py` (Phase 7 D-12) gains `--grouping patient --purpose sensitivity`. It writes `data/splits/tcga_nsclc_luad_lusc/cv_split_patient_v1.json` (+ `.sha256`) from the same dev set and the same test exclusion:
    - `make_cv_split(dev, CVConfig(grouping="patient", n_folds=5, test_strategy="predefined", seed=2337+r))` for r = 0..2;
    - inner seeds `1337+100·r+k`;
    - patient-disjointness and both-classes assertions; site disjointness is deliberately **not** required.
  - Freeze it at 09-03 start, before any real unit.
  - `--stage sensitivity` trains V0 and V4 under it with the identical config → `sensitivity/<V>/`.
  - `sensitivity/site_effect.json` (schema `site-effect/1.0`) holds, per variant and scheme, the unit AUROC mean ± SD and the pooled-OOF AUROC per repeat with patient-cluster bootstrap CIs (B from the protocol). It also holds `gap = patient_grouped − site_preserved` (unit mean and pooled), an `interpretation_code` (|gap| ≤ 0.02 → `no_material_gap`; > 0.02 → `patient_grouped_higher`; < −0.02 → `patient_grouped_lower`), both split shas, and the label "descriptive sensitivity analysis; partitions differ; no paired test".

### L. Budget
- **D-40 Budget.** The planned work is 90 CV units (V0–V5), 30 sensitivity units and 5 refits, about 125 trainings. The time is **UNVERIFIED**; Phase 7 pilot G measured the V0 epoch time.
  - `--estimate` trains V4 r0f0 as a real, kept unit after the device decision and writes `estimate.json`: `{device, unit_seconds, units_total, projected_hours}`, an upper bound that costs every unit as V4.
  - If the projection exceeds `budget.max_projected_hours` (36), apply these steps **before any V1–V5 unit**, each recorded in `run_manifest.deviations[]`:
    1. set `V0.source: import`;
    2. cut the sensitivity repeats from 3 to 1.
  - If the projection still exceeds 72 h, stop and ask the user.
  - R-11 values and `max_instances_train` are never changed, and there are no cache-format changes: the page cache only. The fp16 cache format and the in-RAM bag cache stay deferred.

### M. Docs and ADRs
- **D-41 Documentation and ADRs.**
  - Update:
    - `docs/ARCHITECTURE.md` (dual-path model; attention.h5/result.json 1.1; prediction data flow; on-disk ablation artifacts);
    - `experiments/README.md` (ablation commands, dev-slide rule);
    - `docs/TODO.md` (FUS items with honesty levels; V6/V7 not implemented);
    - `AGENTS.md` (test counts, `dual_path_abmil` convention);
    - `.planning/REQUIREMENTS.md` traceability.
  - Add three ADRs to `docs/DECISIONS.md`, taking the next free numbers and never ADR-25, which ROADMAP 14-03 reserves:
    - (a) "`dual_path_abmil`: AGDPF-Net adapted to WSI MIL";
    - (b) "Inference pipeline 1.1.0: composite bag key, class contributions, stored logits — the single pipeline-version bump of v1.0";
    - (c) "Table-5 ablation protocol: identical frozen folds, corrected repeated-CV t-test + Holm, labelled paper-style column, refit set frozen for Phase 16, deployment by pre-registration".

### Claude's Discretion
- Internal helper names and layout inside `dual_path.py`, `run_ablation.py` and `stats_compare.py`, as long as the public names above are kept. Progress/log format. Whether `stats_compare` also writes CSV copies.
- Implementing V6 `LateFusionDualPathABMIL` (694,564 params; mean of the two branch attentions; `supports_class_contribution=False`; never deployed), only if 09-01 finishes early. It runs in the ablation only if D-40 leaves budget, and it is descriptive.
- An optional OOF channel-gate summary for V4 (`variants/V4/cv/gate_summary.json`, labelled "channel-gate summary, not importance").
- Test-fixture design: reuse Phase 8's synthetic multi-encoder fixture or add `synthetic_encoder_triplet` to `src/ai/tests/conftest.py`.
- REPORT.md layout and column order.
</decisions>

<plan_breakdown>
## Plan Breakdown

### 09-01: `wsi_ai.models.dual_path` (V1–V5, optional V6) + contract 1.1 validation + synthetic tests
- **Objective:** A tested `dual_path_abmil` model; a torch-free contract validator; exact class contributions for every ABMIL model.
- **Requirements:** FUS-01 (I,S); groundwork for FUS-02.
- **Files:**
  - create `src/ai/wsi_ai/models/dual_path.py` and `src/ai/tests/test_dual_path.py`;
  - modify `src/ai/wsi_ai/models/abmil.py`, `src/ai/wsi_ai/models/checkpoint.py`, the Phase 5 factory module (wherever `build_model` lives in `src/ai/wsi_ai/models/`), and `src/ai/tests/test_abmil_and_checkpoint.py`.
- **Tasks:**
  1. ABMIL hook, `_encode`, `return_contributions` / `return_instance_stats` and the new `ABMILOutput` fields (D-11). Verify: the existing `TestABMIL`/`TestCheckpoint` tests pass unchanged, and the key-pin test passes.
  2. `DualPathABMILConfig` with validation (D-06). Verify: the config tests.
  3. Aligners, SE, residual MLP, `DualPathInstanceEncoder`, `DualPathABMIL`, `count_parameters` (D-07/D-08). Verify: the exact param-count tests (D-09).
  4. Channel-gate stats (D-08). Verify: shape and availability tests.
  5. `_validate_dual_path`, `SUPPORTED_ARCHITECTURES`, `summary()["fusion"]` and factory registration (D-13/D-14). Verify: round-trip and torch-free subprocess tests.
  6. Behavioural synthetic tests (below).
- **Tests** (`src/ai/tests/test_dual_path.py` unless noted):
  - `test_param_counts_match_spec[V0|V1|V2|V3|V4|V5]` — the exact D-09 counts at full dims.
  - `test_chunked_equals_unchunked[concat|concat_channel_attention|concat_residual_mlp]` — logits, attention, contributions and gates agree (atol 1e-5), N = 1000, chunk = 128.
  - `test_class_contribution_sums_to_logits[abmil|dual_path_v1|dual_path_v4]` — chunked and unchunked.
  - `test_signal_only_in_branch_two_is_learned`. Branch dims 16+16, align 8, hidden 16, attention 8. Positive bags carry a +2 shift in 10 % of their branch-2 instances; branch 1 is pure noise; 80 train / 40 val bags; seeded CPU training through `train_mil` via the factory, ≤ 20 s. Assertions:
    - V4 and V3 reach val accuracy ≥ 0.9;
    - V1 on branch 1 stays ≤ 0.7;
    - permuting branch 2 across bags drops V4 to ≤ 0.7, while permuting branch 1 keeps it ≥ 0.85.
  - `test_split_branches_follows_contract_order`, `test_gradients_reach_both_branches`, `test_eval_deterministic`, `test_chunked_refused_in_train_mode`, `test_channel_gates_only_for_channel_attention`, `test_dual_path_state_dict_keys_pinned`.
  - `test_config_validation[single_branch_needs_concat|unknown_fusion|dup_roles|unknown_role|dims_len|in_dim_sum|bad_reduction|scope_mismatch]`.
  - `test_factory_rejects_unimplemented_late_fusion`.
  - In `test_abmil_and_checkpoint.py`:
    - `test_abmil_state_dict_keys_unchanged`;
    - `test_dual_path_contract_validates`;
    - `test_dual_path_contract_rejected[role_order|dim_sum|encoder_dim|fusion|legacy_encoder_mismatch|format_1_0]`;
    - `test_dual_path_checkpoint_roundtrip_via_factory` (strict load → `DualPathABMIL`);
    - `test_cross_branch_parts_from_different_extractions_rejected`, `test_cross_branch_patch_count_mismatch_rejected`;
    - `test_dual_path_validation_is_torch_free` (a subprocess imports `checkpoint` and `model_registry`, lists a dual-path contract, and asserts `"torch" not in sys.modules`).
- **Verification:**
  - `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_dual_path.py tests/test_abmil_and_checkpoint.py -q`
  - `cd src/ai && ../backend/.venv/bin/python -m pytest`
- **Done when:** all of the above pass, the wsi_ai suite is green, and `build_model("dual_path_abmil", cfg)` round-trips strictly through `save_checkpoint` / `load_checkpoint`.
- **Wave:** 1. Needs Phase 5 merged. It needs no Phase 7/8 data and can run in parallel with Phase 8.

### 09-02: Multi-encoder inference path (pipeline/worker/API/result.json) + `class_contribution` + single pipeline-version bump
- **Objective:** A dual-path checkpoint predicts end to end with the 1.1 artifacts. `INFERENCE_PIPELINE_VERSION` becomes `1.1.0` exactly once. The deployed model is the UI default.
- **Requirements:** FUS-02 (I,S; R closes in 09-03).
- **Files:**
  - modify `src/ai/wsi_ai/inference/{results,predictor,pipeline}.py`, `src/ai/wsi_ai/workers/analysis_worker.py`, `src/backend/app/schemas/analysis.py`, `src/backend/app/services/analysis_service.py`, `src/frontend/src/services/api.ts`, `src/frontend/src/features/analysis/AnalysisPanel.tsx`;
  - modify tests: `src/ai/tests/{test_inference,test_worker}.py`, `src/backend/tests/{test_analysis_api,test_multi_encoder_api}.py` (the latter from Phase 8), `src/frontend/src/features/analysis/AnalysisPanel.test.tsx`;
  - create `src/ai/tests/test_inference_results_v11.py`, `experiments/verify_inference.py`, `src/backend/tests/test_phase9_real_tcga.py` (skip-guarded).
- **Tasks:**
  1. `results.py` bump, constants, `load_attention_arrays`, `verify_inference_artifacts` (D-17). Update any Phase 5 test that pins a literal single-encoder `inf_` value, **in the same commit**. Verify: golden and pin tests.
  2. Predictor contributions, stats and `calibrated_probabilities` (D-18). Verify: unit tests.
  3. Pipeline per-part loop, extraction of missing parts only, compatibility, composite id, v1.1 writes (D-19..D-21). Verify: pipeline tests.
  4. Worker spec and return fields (D-22). Verify: worker test.
  5. Backend schema and service (D-23), including removal of the Phase 8 guard: its test `test_predict_refuses_multi_encoder_model` is rewritten as `test_predict_multi_encoder_model_submits_one_job`. Verify: API tests with a 1.0.0 and a 1.1.0 result.
  6. Frontend (D-24). Verify: vitest, `tsc` and build.
  7. `experiments/verify_inference.py --processed-dir DIR --inference-id inf_… [--slide-id slide_…]`: finds the slide dir, calls `verify_inference_artifacts`, prints JSON and exits 1 on failure.
  8. ARCHITECTURE artifact tables and ADR (b).
- **Tests:**
  - `test_inference.py::TestMultiEncoderPipeline` (two synthetic encoders from one extraction, via the `make_tiny_encoder` pattern):
    - `test_dual_path_end_to_end_mechanics` (`encoder_ids`/`feature_cache_ids` length 2, `pipeline_version == "1.1.0"`, `has_class_contribution`, residual ≤ 1e-5);
    - `test_only_missing_parts_extracted` (spy on `extract_features_multi`);
    - `test_parts_from_different_extractions_rejected`;
    - `test_single_encoder_result_backward_compatible` (`encoder_ids == [encoder_id]`, `bag_feature_key == feature_cache_id`);
    - `test_calibrated_probabilities_use_checkpoint_temperature` (T = 2 → softmax(logits/2); argmax unchanged; `class_probabilities` raw);
    - `test_gate_dataset_only_for_channel_attention`;
    - `test_v0_abmil_result_has_class_contribution`.
  - `test_inference_results_v11.py`:
    - `test_pipeline_version_is_final_1_1_0`;
    - `test_inference_id_golden` (a fixed literal for fixed inputs);
    - `test_load_attention_arrays_torch_free` (subprocess; no torch);
    - `test_verify_inference_artifacts_detects_bad_residual`.
  - `test_worker.py::test_inference_job_returns_feature_cache_ids`.
  - `test_analysis_api.py`:
    - `test_inference_result_schema_accepts_v1_0_and_v1_1`;
    - `test_models_expose_fusion_variant_and_deployed` (synthetic cards; newest deployed wins);
    - extend `test_api_process_does_not_import_torch` (`:178-196`) to list a synthetic dual-path contract and GET a seeded 1.1.0 result, asserting no `torch`/`timm`.
  - `test_multi_encoder_api.py`:
    - `test_predict_multi_encoder_model_submits_one_job` (monkeypatched availability; `feature_ids` in the spec);
    - `test_predict_dual_path_reuses_completed_result`;
    - `test_predict_dual_path_missing_branch_weights_is_encoder_unavailable`.
  - vitest: `shows all encoder ids for a multi-encoder result`, `selects the deployed model by default`.
  - `test_phase9_real_tcga.py::test_real_v4_prediction_on_dev_slide` (skipped until 09-03 registers V4; D-03 slide rule). Asserts:
    - `model_provenance == "trained_on_labeled_data"`, 2 `encoder_ids`, `pipeline_version == "1.1.0"`;
    - `has_class_contribution` and residual ≤ 1e-3;
    - calibrated probabilities sum to 1 ± 1e-6, with the argmax equal to raw;
    - `GET /api/models` shows V4 `deployed: true`.
- **Verification** (from the quoted repo root):
  - `cd src/ai && ../backend/.venv/bin/python -m pytest`
  - `cd src/backend && .venv/bin/python -m pytest`
  - `cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test`
  - `grep -rn 'INFERENCE_PIPELINE_VERSION = ' src/ai/wsi_ai` → exactly one line, `"1.1.0"`
  - `git log --oneline -S 'INFERENCE_PIPELINE_VERSION = "1.1.0"' -- src/ai/wsi_ai/inference/results.py` → one commit
- **Done when:** all suites are green, the synthetic dual-path E2E writes 1.1 artifacts, and a 1.0.0 result still renders through the API.
- **Wave:** 2. Needs 09-01 and Phase 8 plan 08-02 code. It runs in parallel with the 09-03 code tasks. **It must merge before Phase 13/14 persist real-model artifacts** (D-04).

### 09-03: `run_ablation.py` + `stats_compare.py` + V0–V5 CV runs + V4 refit/calibrate/register + sensitivity
- **Objective:** Deliver the Table-5 ablation on real features with honest statistics, a frozen refit set, a deployed calibrated V4, and the site-effect sensitivity analysis.
- **Requirements:** FUS-03 (L), FUS-04 (L,R), FUS-05 (L); closes FUS-02 R.
- **Files:**
  - create `experiments/run_ablation.py`, `experiments/stats_compare.py`, `experiments/configs/ablation_table5.yaml`, `src/ai/wsi_ai/evaluation/wording.py`, `src/ai/tests/test_evaluation_wording.py`, `src/ai/tests/test_runner_dual_path.py`, `experiments/tests/test_ablation.py`;
  - modify `src/ai/wsi_ai/training/runner.py`, `src/ai/wsi_ai/models/model_card.py`, `src/ai/wsi_ai/evaluation/bias.py` (only if a list of encoders is needed), `src/ai/tests/test_model_card.py`, `experiments/{refit_model,register_model,freeze_cv_split,analyze_cv}.py`, `experiments/README.md`, `docs/{ARCHITECTURE,DECISIONS,TODO}.md`, `AGENTS.md`, `.planning/REQUIREMENTS.md`.
- **Tasks:**
  1. Runner generalisation (D-25). Verify: runner tests.
  2. `wording.py` (D-33). Verify: wording tests.
  3. Config loader, preflight, guards and exit codes (D-02/D-27/D-28/D-30). Verify: synthetic exit-code tests.
  4. `--stage cv` (D-29), `--estimate`, `--dry-run`, resume. Verify: synthetic run.
  5. `--stage analyze` (D-31) and `stats_compare.py` (D-32/D-34). Verify: the field tests.
  6. `freeze_cv_split.py --grouping patient` and `--stage sensitivity` (D-39). Verify: synthetic test.
  7. `--stage refit`, `frozen_set.json`, model card 1.1, `register_model --deployed` (D-35..D-38). Verify: synthetic tests.
  8. **Real sequence:**
     1. preflight;
     2. freeze the patient split;
     3. `--estimate` (apply D-40);
     4. `--stage cv`, overnight and resumable;
     5. `--stage analyze` and `stats_compare --render-report`;
     6. `--stage sensitivity`;
     7. `--stage refit` (needs 09-02 merged);
     8. user-approved registration;
     9. app check on one dev slide plus `verify_inference.py`, and `test_phase9_real_tcga.py` passing without a skip;
     10. docs, ADRs (a)/(c), traceability.
- **Tests:**
  - `experiments/tests/test_ablation.py`. The fixture is a synthetic sited cohort: 36 patients × 6 balanced sites; three synthetic caches per slide (dims 12/8/8) on one extraction; 3 folds × 2 repeats; 3 epochs; CPU; `synthetic_test_fixture`. Tests:
    - `test_ablation_all_variants_identical_folds_and_seeds`;
    - `test_ablation_never_touches_test_slides` (scan and lock count 0);
    - `test_ablation_resume_skips_completed_units`;
    - `test_ablation_refuses_protocol_sha_mismatch` (exit 2);
    - `test_ablation_refuses_split_sha_mismatch` (exit 3);
    - `test_ablation_mixed_extraction_ids_rejected` (exit 3);
    - `test_ablation_missing_branch_cache_exit_5`;
    - `test_ablation_dry_run_and_estimate_plan`;
    - `test_stats_compare_required_fields_and_holm` (H1–H3, `p_holm ≥ p_raw`, `estimate_label`, labelled `paper_style`);
    - `test_refit_frozen_set_and_deployed_from_protocol` (a protocol with `deployed_variant: V3` → frozen set says V3; V1–V5 refit; V0 `registry:` ref; the V4 contract has 2 encoders + calibration + `training.ablation`);
    - `test_register_deployed_requires_protocol_variant` (exit 8);
    - `test_sensitivity_site_effect_written`;
    - `test_report_synthetic_banner_and_no_paper_comparison`.
  - `src/ai/tests/test_evaluation_wording.py`: `test_better_requires_significance_and_ci`, `test_no_detectable_difference_wording`, `test_banned_phrases_absent`, `test_descriptive_family_never_better`.
  - `src/ai/tests/test_runner_dual_path.py`: `test_runner_dual_path_dims_from_caches`, `test_runner_contract_roles_and_licences`, `test_variants_share_instance_subsample`.
  - `test_model_card.py`: `test_dual_path_card_lists_encoders_and_license_notice`, `test_deployment_requires_protocol_variant`, `test_card_1_0_still_valid`.
- **Verification** (from the quoted repo root):
  - `cd experiments && ../src/backend/.venv/bin/python -m pytest tests`
  - `cd src/ai && ../backend/.venv/bin/python -m pytest`
  - `src/backend/.venv/bin/python experiments/freeze_cv_split.py --task-config experiments/configs/tcga_nsclc_luad_lusc.yaml --protocol experiments/configs/eval_protocol.yaml --grouping patient --purpose sensitivity --out data/splits/tcga_nsclc_luad_lusc/cv_split_patient_v1.json`
  - `src/backend/.venv/bin/python experiments/run_ablation.py --config experiments/configs/ablation_table5.yaml --preflight`, then `--estimate`, then `--stage cv --resume experiments/runs/<run_id>`, then `--stage analyze`, `--stage sensitivity` and `--stage refit` with the same `--resume`
  - `src/backend/.venv/bin/python experiments/stats_compare.py --run-dir experiments/runs/<run_id> --render-report`
  - `src/backend/.venv/bin/python experiments/register_model.py --checkpoint experiments/runs/<run_id>/refit/V4/checkpoint/tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1 --models-dir data/models/checkpoints --cv-run experiments/runs/<run_id>/variants/V4 --refit-run experiments/runs/<run_id>/refit/V4 --ablation-run experiments/runs/<run_id> --deployed`
  - `src/backend/.venv/bin/python experiments/verify_inference.py --processed-dir data/processed --inference-id <inf_id>`
  - `cd src/backend && .venv/bin/python -m pytest tests/test_phase9_real_tcga.py -rs`
- **Done when:**
  - the real run holds `stats/comparisons.json` (`complete: true`), `stats/table5.json`, `variants/V0..V5/cv/summary.json`, `refit/frozen_set.json`, `sensitivity/site_effect.json` and REPORT.md;
  - V4 is registered as deployed with calibration, and the app shows its prediction on a dev slide with both encoder ids;
  - `verify_inference` is ok (residual ≤ 1e-3);
  - the test-access count is still 0.
- **Wave:** 3. Code tasks 1–7 can start in wave 2, in parallel with 09-02. Real task 8 needs Phase 7 complete, Phase 8 coverage N/N, and 09-02 merged before its refit and registration steps.
</plan_breakdown>

<specifics>
## Specific Ideas

**Paper elements reproduced:**
- AGDPF-Net's frozen ConvNeXtV2 ‖ Swin dual path → channel-attention block → fusion → FC (PAPER §3, Fig. 1).
- Table 5, mapped as: single CNN = V1, single transformer = V2, concatenation only = V3, dual + channel attention = V4.
- The Table 2 recipe through R-11.
- The Table 4/5 statistics (Welch + Holm + Cohen's d), kept only as a labelled comparability column.
- Grad-CAM replaced by ABMIL attention plus the exact class-contribution decomposition, with the caveat "association, not localisation" (P6).

**Deviations (PAPER §8; R-24):**

| ID | Deviation and reason |
|---|---|
| P1 | CT image classifier → WSI MIL. Fusion is per patch, inside the ABMIL instance encoder, so chunked inference stays exact. |
| P2 | The lr inconsistency is resolved by Phase 7 pilot G on V0 and shared by all variants. EVALUATION §3.10 planned the pilot on V0 + V4, but V4 did not exist yet; this is documented. |
| P3 | Model selection uses site-preserved CV; the test is evaluated once in Phase 16. |
| P4 | Institution-grouped folds are primary; patient-grouped folds are the FUS-05 sensitivity analysis (R-10 reverses EVALUATION §3.2 item 5). |
| P5 | No image augmentation; seeded 8192-instance subsampling plus class weights. |
| P6 | Attention and contributions instead of Grad-CAM. |
| R-24 | Symmetric alignment of both branches (the paper aligns only the CNN branch). |
| R-24 | GAP 768-d instead of the flattened Swin map (37,632-d; 113 GB; 9.6 M first-layer params; VISION §4). |
| R-24 | 256→224 bicubic GPU resize for the new encoders. V0 stays at 256 native, a documented V0-vs-V1..V5 confound that is stated in the H3 wording. |
| R-24 | One bag per step, and paired corrected statistics. |

- The SE reduction ratio (r = 16) and the sigmoid gate are our choices; the paper does not state them (VISION §1).
- R-07 overrides CODEBASE §2.3's `fusion_abmil` / `wsi_ai/models/fusion.py` and VISION §11's `wsi_ai.models.fusion`.

**Reference values:**
- Paper Table 5 accuracy / F1 (CT, 4 classes; **not comparable**): 96.85 / 96.40, 97.42 / 96.98, 97.88 / 97.45, 98.67 / 98.21.
- Expected LUAD-vs-LUSC AUROC at this n: ≈ 0.85–0.93 (E; DATASET §7.3). Wong 2024 reports ResNet-50 0.899 vs ConvNeXt-B 0.930 on about 1,046 slides.
- Detectable ΔAUROC at n ≈ 120 is ≈ 0.04 (paired SE ≈ 0.02). The paper's 0.5–1.4 pp gaps are therefore undetectable, so "no detectable difference" is the expected and publishable outcome (VISION §6).
- The corrected-variance factor for 5-fold CV is 0.317 vs a naive 0.067, an SE about 2.2× larger (EVALUATION §3.7).
- A mean CV AUROC > 0.95 triggers the shortcut review.
- Throughput for dual extraction: 140–154 patches/s (M, VISION §7.1). Training time is UNVERIFIED.
</specifics>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Decisions and scope
- `.planning/research/SUMMARY.md` — R-02 (lease), R-06 (one manifest, pins), R-07 (`dual_path_abmil`, contract 1.1, cross-branch rules), R-08 (single bump), R-10 (site-preserved 5×3, pre-registration, temperature), R-11 (training config), R-23, R-24.
- `.planning/ROADMAP.md` §Phase 9 (goal, success criteria, 09-01..03) and §Phase 16 (consumes the refit set).
- `.planning/REQUIREMENTS.md` — FUS-01..05. Consumed: CTR-01..04, TRN-01, EVL-01..03, RUN-01, BAS-02..04, ENC-02/03. Downstream: XAI-01/04, EVV-01..03.
- `.planning/PROJECT.md` §Constraints; `AGENTS.md`; `CLAUDE.md`.

### Paper and design
- `.planning/research/PAPER.md` §3, §4 (Table 5), §8 (P1–P11).
- `.planning/research/VISION.md`:
  - §1 (ambiguities);
  - §5 (fusion design, parameter table, contract JSON);
  - §6 (ablation matrix, detectability);
  - §8 (paper config → trainer).
- `.planning/research/EVALUATION.md`:
  - §3.2–3.3 (splits, refit, test lock);
  - §3.6 (temperature);
  - §3.7 (corrected t-test, H1–H3, paper-style column);
  - §3.8 (small-n wording);
  - §3.9 (attention caveats);
  - §3.10 (matrix);
  - §7 (run layout);
  - §8 (acceptance).
- `.planning/research/DATASET.md` §3.4 (site-aware design), §7.1–7.3 (120 dev / 30 test, reference performance).
- `.planning/research/CODEBASE-INTEGRATION.md` §2.2, §2.3 (fusion inside `instance_encoder`, contract 1.1), §2.5 (`result.json`/`attention.h5` fields, bump rule), §5 (compatibility risks).
- `.planning/research/REPORT-UI.md` F6, §2.3 (contribution layer, `has_class_contribution`), §3.2 (model-card fields), §3.4 (state matrix).
- `docs/s44163-026-01492-w.pdf` (the paper).

### Neighbouring phases (existing context files)
- `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md`: D-03 (test lock), D-10 (patch definition), D-11 (protocol), D-12 (split schema), D-14 (runner), D-15–D-18 (run layout, OOF schema), D-20 (temperature), D-26–D-31 (refit, contract blocks, model card, register, calibrated result keys).
- `.planning/phases/08-dual-path-encoders-cohort-features/08-CONTEXT.md`: D-01, D-06 (fingerprint `9762f2843cec838d`), D-19–D-26 (`extract_features_multi`, job spec), D-30 (`ModelInfo.encoder_ids`), D-32 (the predict guard removed here), D-40–D-41 (coverage).
- Consumers: `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md` (reads `calibrated` / `calibrated_class_probabilities`), `.planning/phases/15-ai-insight-follow-up-q-a-pdf-report-ui/15-CONTEXT.md` (provenance uses `pipeline_version`, `encoder_ids`, `feature_cache_ids`), `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md` (the deployed V4).

### Project docs
- `docs/DECISIONS.md` ADR-17 (no torch in API), ADR-19 (cache identity), ADR-20 (ABMIL exact chunking), ADR-22 (registry), ADR-23 (splits), ADR-24 (deterministic ids).
- `docs/ARCHITECTURE.md` §Data flows (Phase 3 prediction), §On-disk artifacts; `docs/TODO.md`; `docs/DEV_GUIDE.md`; `experiments/README.md`; `docs/phase3-report.md`.

### Created by earlier phases (must exist before execution)
- **Phase 5:** `.planning/phases/05-*/05-CONTEXT.md`; `build_model`; checkpoint 1.1; `check_features_compatibility`; `bag_feature_key`; multi-part `resolve_bags`; `experiments/configs/{eval_protocol.yaml, train_paper_defaults.yaml}`; `src/ai/wsi_ai/runtime/gpu_lease.py`; `wsi_ai.evaluation` stats/calibration/uncertainty/test-lock/run-manifest.
- **Phase 6:** `experiments/configs/tcga_nsclc_luad_lusc.yaml`; `data/raw/tcga_nsclc/labels/tcga_nsclc_luad_lusc_v1.csv`; `data/raw/tcga_nsclc/qc/slides_qc.csv`.
- **Phase 7:** `data/splits/tcga_nsclc_luad_lusc/{cv_split_v1.json(.sha256), cohort_extractions_v1.json}`; `experiments/configs/{tcga_nsclc_shared_hparams.yaml, tcga_nsclc_v0_cv.yaml}`; `src/ai/wsi_ai/training/runner.py`; `src/ai/wsi_ai/evaluation/{cv_analysis,bias}.py`; `src/ai/wsi_ai/models/model_card.py`; `experiments/{run_cv,analyze_cv,freeze_cv_split,refit_model}.py`; `data/models/checkpoints/tcga_nsclc_v0_abmil_resnet50trunc_v1/`.
- **Phase 8:** the new `ENCODER_SPECS` entries; `extract_features_multi`; `src/backend/tests/test_multi_encoder_api.py`; `experiments/runs/features_tcga_nsclc_v1/coverage.json`.
</canonical_refs>

<code_context>
## Existing Code Insights
The file:line references below were verified by reading the tree at `8b2dd35`; `src/` is unmodified in the working tree. Phases 5, 7 and 8 edit several of these files first, so re-locate by symbol.

### Reusable Assets
- **`ABMIL`, `ABMILConfig`, `ABMILOutput`** (`src/ai/wsi_ai/models/abmil.py:35-119`):
  - gated attention with a linear head: `classifier` at `:81`, `z = attention @ h` at `:101`;
  - exact two-pass chunking `_chunked_pool` (`:108-119`), refused in train mode (`:103-104`);
  - `ABMILConfig.from_dict` ignores unknown keys (`:55-57`).
- **`MILPredictor.predict`** (`inference/predictor.py:71-90`) runs the full bag in `inference_mode` and needs `model.classifier` (`:79`). `Prediction` is at `:27-36`, and `logits` is already kept (`:32`, `:88`).
- **Training helpers:** `evaluate_bags` (`training/trainer.py:190-226`) is model-agnostic. `compute_class_weights` (`:86-94`) already equals N/(K·n_c).
- **Seeded subsampling:** `np.random.default_rng([seed, epoch, i])` (`training/bag_dataset.py:161-164`).
- **Atomic writes:** `atomic_publish_dir` (`imaging/patch_manifest.py:149`); `save_checkpoint` tmp + publish (`models/checkpoint.py:235-260`); `register_model.py` copytree to tmp + rename (`:46-48`).
- **Feature caches:** `FeatureCacheIdentity` (`features/feature_store.py:66-105`) carries `slide_version`, `extraction_id` and `manifest_fingerprint`, which is everything the cross-branch rule needs. `FeatureCacheEntry.load_embeddings` / `load_patch_table` (`:133-150`).
- **Metrics:** `classification_metrics` / `binary_auroc` (`evaluation/metrics.py:22`, `:97`) follow the `None` + reason convention.
- **Test fixtures:** `make_tiny_encoder` (`src/ai/tests/conftest.py:91`, `test_tiny_cnn`, PIL resize 64); `synthetic_cache` / `synthetic_experiment` and the subprocess `run()` helper (`experiments/tests/test_experiment_scripts.py:32-85`).

### Established Patterns
- **Torch-free contract layer.** `checkpoint.py` imports torch only in `save_checkpoint` / `load_checkpoint` (`:237`, `:265`). The API guard `test_api_process_does_not_import_torch` is at `src/backend/tests/test_analysis_api.py:178-196`, with the assert at `:191`.
- **Validate before load.** `read_contract` → `validate()` (`checkpoint.py:220-232`), then SHA-256 + `weights_only=True` (`:279-284`). Synthetic checkpoints are refused without the flag (`:271-275`).
- **Deterministic ids.** `compute_inference_id` hashes `feature|model|sha|INFERENCE_PIPELINE_VERSION` (`results.py:28-31`; version at `:25`). The API computes the id before submitting (`analysis_service.py:290-291`) and reuses completed results (`:294-296`).
- **Additive schemas.** `_result_fields` drops unknown keys (`analysis_service.py:386-387`); `CheckpointContract.from_dict` ignores unknown keys (`checkpoint.py:105-116`).
- **Registry.** Models are listed in sorted directory order (`model_registry.py:59`), so `tcga_nsclc_v0_…` sorts before `v4`. This is why D-23/D-24 add `deployed`. The UI default is `availableModels[0]` (`AnalysisPanel.tsx:89`).
- **Experiments.** Config paths resolve relative to the YAML (`train_mil.py:55-59`); tests run scripts as subprocesses; `experiments/runs/` is git-ignored (`.gitignore:232`).

### Integration Points
- **`run_slide_inference`** (`inference/pipeline.py:75-192`):
  - single-encoder checks at `:96-103`, identity and lookup at `:106-117`, extract-on-miss at `:118-134`;
  - id at `:136`, reuse at `:137-141`, predictor at `:145-151`;
  - result dict at `:156-188`;
  - `_write_result` datasets at `:204-212`, attrs at `:211-212`.
- **`ABMIL`:** `__init__` builds `instance_encoder` at `:73-77` (this becomes the hook); `forward` is at `:89-106`.
- **`CheckpointContract`** (`checkpoint.py:64-83`):
  - `validate` `:118-147` (format check `:120-121`, architecture `:124-125`, in_dim rule `:139-140`, encoder keys `:141-143`);
  - `SUPPORTED_ARCHITECTURES` `:43`, `summary` `:149-165`;
  - `check_feature_compatibility` `:194-214`;
  - hard-coded `ABMIL` in `load_checkpoint` `:285`.
- **Trainer:** `train_mil` builds `ABMIL(model_config)` at `trainer.py:111` (Phase 5 moves this to the factory). The one-bag-per-step loop is `:131-140`.
- **Bags:** `resolve_bags` picks the newest cache (`bag_dataset.py:102-104`) and rejects mixed dims (`:122-124`). `BagRecord` is at `:70-78`.
- **Worker** (`analysis_worker.py`): job constants `:29-31`, `run_inference_job` `:107-133`, error table `:148-163` (`encoder_unavailable` `:149`, `incompatible_model` `:152`), CUDA release `:200-206`.
- **Backend:**
  - schemas: `ModelInfo` `schemas/analysis.py:60-72`, `InferenceResult` `:134-161`, `InferenceStatusResponse.feature_id` `:168`;
  - `AnalysisService`: `list_models` `analysis_service.py:119-137`, `_encoder` `:191-199`, `_identity` `:201-209`, `submit_prediction` `:270-311` (encoder checks `:284-288`, spec `:298-310`), `get_inference` `:313-332`, status results `:357-359`;
  - routes: `POST /api/slides/{slide_id}/predict` and `GET /api/inference/{inference_id}` (`routes/analysis.py:80`, `:93`).
- **Frontend:**
  - `api.ts`: `ModelInfo` `:278-291`, `InferenceResult` `:333-361`;
  - `AnalysisPanel.tsx`: `:83` (`encoders[0]`, replaced by Phase 8), `:89` (default model), `:99-102` (result match by model and extraction), `PredictionView` `:322-369`, encoder line `:353`.
- **Experiments:** `train_mil.py` rejects mixed encoders (`:149-156`) and builds contract 1.0 with `architecture="abmil"` (`:185-212`); the Phase 7 runner replaces this path. `register_model.py` never overwrites (`:41-44`, exit 3).
</code_context>

<risks>
## Risks

| Risk | Impact | Mitigation | How detected |
|---|---|---|---|
| Branch rows misaligned (parts from different extractions) | Silently wrong fusion | D-15 cross-branch rule; per-slide identical `extraction_id` across variants (D-30); Phase 8 `--require-existing-manifest` | `test_cross_branch_*`; `run_ablation` exit 3 |
| Bump orphans ids already cited by insights or reports | Broken provenance | Bump once in 09-02, scheduled before Phase 13/14 real artifacts (D-04); old results stay readable | Golden-id test; `git log -S` single commit |
| A later phase bumps the version again (e.g. Phase 10) | Orphans every stored insight | ADR (b) "final for v1.0"; Phase 10 reads optional datasets | `test_pipeline_version_is_final_1_1_0` |
| Compute overrun (~125 trainings, UNVERIFIED) | Phase slips | `--estimate`, resume, lease per unit, D-40 pre-run reductions, stop at > 72 h | `estimate.json`; `run_manifest.deviations[]` |
| Noisy inner early stopping (~14 val slides) | Variance, premature stops | Identical for all variants; `best_epoch` and `stopped_early` logged; the corrected CI absorbs it | `summary.json` distributions |
| Protocol drift / HARKing | Invalid claims | Committed Phase 7 protocol sha checked (exit 2); deployment from the protocol only; H2 rule stated | `test_ablation_refuses_protocol_sha_mismatch`, `test_register_deployed_requires_protocol_variant` |
| Test leakage via the runner or app checks | Biased Phase 16 | Dev-only filtering, run-dir id scan, lock count printed; app checks on dev slides only | Exit 4; `test_ids_absent`; lock = 0 |
| V4 no better than, or worse than, V0 | "Deployed" is not the best model | Pre-registered; honest wording in the card and REPORT; V0 stays registered and selectable | `comparisons.json` H3 |
| T transferred from CV models to the refit | Miscalibration | Documented approximation; cross-fitted after-T values; test calibration in Phase 16 | `temperature.json` `transfer_note` |
| CC-BY-NC propagates to V1/V3/V4/V5 | Licence breach if reused | `license_notice` in the card, REPORT and API; Q-C | `test_dual_path_card_lists_encoders_and_license_notice` |
| Contribution residual grows at 30k patches | False identity failure | fp32 compute, float64 residual, tolerance 1e-3 with the value recorded | `verify_inference_artifacts` |
| Fused-bag I/O-bound epochs (≈ 61 MB/bag) | Slow runs | Page cache; measured by `--estimate`; no format change (deferred) | `unit_seconds` |
| Phase 5/7/8 names differ from those assumed | Planner friction | Semantics fixed here; adapt to landed names; `interfaces` list | Planner reads the 05/07/08 SUMMARY files |
| GPU contention with Ollama or the app | OOM, `gpu_busy` | Lease + unload + VRAM pre-check; exit 75; never a CPU fallback | Exit code; lease log in `run_manifest` |
| Two registered models claim `deployed` | Wrong UI default | Newest `created_at` wins; register refuses a non-protocol variant | `test_models_expose_fusion_variant_and_deployed` |
</risks>

<user_actions>
## User Actions & Approvals
1. **Protocol confirmation** (blocks 09-03 real runs). The Phase 7 frozen `eval_protocol.yaml` is used unchanged: `deployed_variant: V4`, H1–H3, α 0.05 with Holm, primary metric CV ROC-AUC, B = 10,000. *Default:* use it as frozen. Any change needs a new `protocol_version` and a DECISIONS entry before any V1–V5 unit.
2. **Approve the compute.**
   - Sequence: `--estimate`, then the overnight, resumable `cv` → `analyze` → `sensitivity` → `refit` runs. The total is UNVERIFIED and is projected by `--estimate`.
   - During the runs: Ollama models unloaded, no app GPU jobs, laptop on AC power.
   - *Default:* the D-40 reductions apply automatically above 36 h; above 72 h the run pauses for a decision.
3. **Approve registration** of `tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1` into `data/models/checkpoints` with `--deployed`. This is non-overwriting and blocks FUS-04 R and FUS-02 R. If the shortcut review triggers (mean AUROC > 0.95), decide whether to register with a note. *Default:* pause and report.
4. **Q-C, inherited from Phase 8:** confirm non-commercial use. V1, V3, V4 and V5 inherit CC-BY-NC-4.0. *Default:* yes (course project).
5. **App check** on one development slide (07 D-04 rule). No predictions on test-institution slides until Phase 16.
6. No installs, downloads or `.env.example` changes: timm and the weights come from Phase 8, the cohort from Phase 6, and there are no new `WSI_*` keys.
</user_actions>

<exit_checklist>
## Exit Checklist
- **FUS-01 (I,S):** `src/ai/tests/test_dual_path.py` passes, including:
  - `test_param_counts_match_spec[*]`;
  - `test_chunked_equals_unchunked[*]`;
  - `test_signal_only_in_branch_two_is_learned`;
  - `test_class_contribution_sums_to_logits[*]`;
  - `test_cross_branch_parts_from_different_extractions_rejected`;
  - `test_dual_path_validation_is_torch_free`.

  V6/V7 are marked "not implemented (optional)" in `docs/TODO.md`, or V6 is tested.
- **FUS-02 (I,S,R):**
  - `TestMultiEncoderPipeline`, `test_inference_results_v11.py`, and the backend/vitest tests above are green;
  - `grep` shows a single `INFERENCE_PIPELINE_VERSION = "1.1.0"`, and `git log -S` shows one commit;
  - R: `test_phase9_real_tcga.py::test_real_v4_prediction_on_dev_slide` passes without a skip;
  - R: `verify_inference.py` reports `has_class_contribution: true`, residual ≤ 1e-3 and rows == manifest `patch_count`;
  - the AnalysisPanel shows both encoder ids.
- **FUS-03 (L):**
  - `experiments/runs/<ablation>/stats/comparisons.json` has `complete: true` and holds H1–H3 with `mean_delta`, corrected `ci95`, `p_raw`, `p_holm`, `d_z`, W/T/L and a labelled `paper_style`;
  - `stats/table5.json` covers V0–V5 × 15 units on one `cv_split_sha256`;
  - REPORT.md uses the `wording.py` output, says "model-selection estimate" and "test accessed 0 times", and includes `v0_reproducibility`.
- **FUS-04 (L,R):**
  - `refit/frozen_set.json` (+ sha) lists V0 (registry) and V1–V5 (refit), with `deployed_variant` taken from the protocol;
  - the V4 `checkpoint.json` is 1.1 with 2 `encoders[]`, `calibration` and `training.ablation`;
  - `model_card.json` lists both encoders with their licences, the label "ImageNet-pretrained, not a pathology foundation model", the non-commercial notice, "Held-out test: not yet evaluated", the ablation wording and `deployment.status: deployed`;
  - `GET /api/models` shows V4 `deployed: true`.
- **FUS-05 (L):** `sensitivity/site_effect.json` holds V0 and V4 under both schemes with gaps, CIs and the descriptive label, and it is summarised in REPORT.md.
- **Suites:** wsi_ai, backend, experiments, vitest and Playwright are green. New counts must be at least the post-Phase-8 counts plus ≥ 45 wsi_ai, ≥ 7 backend, ≥ 13 experiments and ≥ 2 vitest tests (the v0.3 baseline was 207 / 88 / 4 / 16 / 1). The exact numbers go into `AGENTS.md`.
- **Docs:** `docs/ARCHITECTURE.md`, `experiments/README.md`, `docs/TODO.md`, `AGENTS.md`, `.planning/REQUIREMENTS.md` traceability.
- **ADRs:** three ADRs in `docs/DECISIONS.md` per D-41 (a)–(c), using the next free numbers, not ADR-25.
</exit_checklist>

<deferred>
## Deferred Ideas
- **Phase 16:**
  - test-set evaluation of the refit set;
  - McNemar and the ΔAUC bootstrap;
  - test calibration and strata;
  - attention randomisation, deletion and stability checks;
  - the channel-gate branch-share summary on test;
  - the model-card test metrics.
- **Phase 10:** heatmap and contribution-layer rendering, the "most LUAD/LUSC-supporting" gallery tabs, `GET /api/models/{id}/card`, the Screening tab and ModelCard UI, and an optional channel-gate overlay.
- **Phase 14:** priority-aware lease yielding in training CLIs at unit boundaries.
- **Phase 18 / v2:** an fp16 feature-cache format or an in-RAM per-fold bag cache, only if measured I/O dominates.
- **v2 or optional:**
  - V6 late fusion, if not done at discretion; V7 Swin 2×2 (needs the unregistered `swin_tiny_in22k_imagenet_avg2x2` spec); F-a/F-b/F-c fusion variants;
  - extra V4 init seeds; the grad-accumulation-16 sensitivity run; paired DeLong on pooled OOF; risk–coverage;
  - pathology foundation encoders (V2-01), CPTAC (V2-02), a 300-patient cohort (V2-03), a patient-level unit (V2-10).
</deferred>

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Context gathered: 2026-09-28*
