# Phase 9: AGDPF-WSI fusion model & Table-5 ablation - Context

**Gathered:** 2026-09-28 (revised 2026-09-29) (reconciled 2026-09-29)
**Status:** Ready for planning
**Milestone:** v1.0 ClinicGraphRAG-WSI · **Requirements:** FUS-01, FUS-02, FUS-03, FUS-04, FUS-05 · **Honesty target:** FUS-01 I+S · FUS-02 I+S (09-02), R once the registered V4 predicts on a real development slide (09-03) · FUS-03 L · FUS-04 L+R · FUS-05 L. Every L number is a CV **model-selection estimate**. The site-disjoint test stays LOCKED (0 accesses) until Phase 16. · **Depends on:** Phase 7, which provides:
- the frozen `eval_protocol.yaml` v2, with `deployed_variant: V4` and the shared lr (07 D-11/D-12), mirrored in the derived `tcga_nsclc_shared_hparams.yaml`;
- the frozen site-preserved split `data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json`, written by Phase 5 `write_cv_split` from the **one** R-41 `make_cv_split` call, and the pinned extractions `cohort_extractions_v1.json` (07 D-09/D-13);
- `run_cv_unit()` (07 D-16) and `run_refit` (07 D-28), thin wrappers over Phase 5's `run_training(ctx: TrainingContext, …)` (05 D-30), with 07's `CVContext` subclassing `TrainingContext` (R-41); `cv_analysis` / `bias` / `analyze_cv` (07 D-27), `model_card.py` (07 D-30) and `register_model` (07 D-31);
- the R-30 confidence contract: `calibration` and `calibrated_class_probabilities` in `result.json`, plus `wsi_ai.inference.results.model_confidence()`;
- the registered V0 `tcga_nsclc_v0_abmil_resnet50trunc_v1`, which Phase 9 references by `(model_id, weights_sha256)` and never refits (R-29).

Phase 8, which provides:
- the ConvNeXtV2/Swin specs and `extract_features_multi` (08 D-20);
- `encoder_ids` in the API (08 D-26/D-31), and the two predict guards that 09-02 removes (08 D-33);
- the cohort caches and the coverage registry `data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json` (08 D-39).

Transitively it also depends on Phase 5, Phase 6 (cohort, labels) and Phase 4 (MPP tolerance). Phase 5 provides contract 1.1, `build_model`, multi-part bags, the trainer, `CVConfig` / `make_cv_split` / `write_cv_split` / `load_cv_split` / `test_set_sha256` (05 D-10..D-16), `TrainingContext` / `run_training` with logits, lr history and extraction pins (05 D-30), `wsi_ai.evaluation.stats` (R-36), the `TestLock` keyed by `test_set_sha256` (05 D-39), `GpuLease` / `gpu_session` (R-26, 05 D-44), `wsi_ai.runtime.paths` (R-25) and `patient_key` (R-27). The per-plan `depends_on` lists are in D-04 and on each plan's **Wave** line (R-37).

**Contract reconciliation (2026-09-29).** SUMMARY R-41 (the Phase 5 contracts are authoritative: TestLock key, one CV split call, `CVContext(TrainingContext)`, the 07 D-05 exit-code table) and R-47 (Phase 14 gates real persistence on `pipeline_version`) win over any text here. D-42..D-45 record how this phase applies them (XR-01, XR-02, XR-03, XR-07, XR-12).

**Amendment 2026-10 (Phase 7 protocol v3, ADR-38).** The frozen protocol Phase 9 pins is **v3** (sha prefix `bc8594450a82`, from 07-31-SUMMARY.md; the committed v3 file records the v2 sha, prefix `ce45108841ca`, as its `from_sha256`). D-02(a): `check_amendment` is the v1 -> v2 -> v3 chain, verified by `cv_common.verify_amendment` over the pilot run copy and the V0 CV run copy. D-02(c) still holds: `tcga_nsclc_shared_hparams.yaml` keeps naming the v2 sha (the v3 record's `from_sha256`). D-35's early stopping on `split.refit.inner_val` is superseded for every Phase 9 refit (GAP-1: the same rule applies to the Phase 9 refits): `run_refit(..., refit_rule=<v3 cv.refit>, refit_epochs=E, epochs_source=...)` trains each variant for E = the lower median of THAT variant's own CV-unit best epochs, at the constant shared lr, with no early stopping, and keeps the final weights. `refit_rule.evaluate_refit_guard` with the canonical thresholds must pass before registration; a refused guard is exit 9 (`refit_uninformative`) and a designed stop. Registration additionally refuses any held-out access count other than 0. Phase 9 never refits V0 (ADR-36). Additions only; no other decision in this file changes.

Decision numbers of other phases (`07 D-xx`, `08 D-xx`, `10 D-xx`, `16 D-xx`) refer to those CONTEXT files as of 2026-09-29. If a later revision renumbers them, the named decision governs.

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
   - Removes both of Phase 8's multi-encoder predict guards (08 D-33: in `submit_prediction` and in `run_slide_inference`).
   - Makes the **only `INFERENCE_PIPELINE_VERSION` bump of v1.0: `1.0.0 → 1.1.0`** (R-08).
5. **The ablation runners.** `experiments/run_ablation.py` and `experiments/stats_compare.py` run V0–V5 on the **identical frozen site-preserved 5×3 folds** with the R-11 config.
   - Primary test: corrected repeated-CV paired t-test + Holm over H1–H3.
   - A labelled paper-style column.
   - A REPORT.md generated from JSON, using the small-n wording.
6. **Refits, registration and deployment (R-29).**
   - V1–V5 are refit, each with its pooled-OOF temperature, and **all five are registered**.
   - V0 is **not** refit. The refit set references the Phase 7 registered V0 by `(model_id, weights_sha256)`.
   - `refit/frozen_set.json` is the Phase 16 set: V0–V5, every member a registered checkpoint referenced by `(model_id, weights_sha256)`.
   - The pre-registered **V4** is registered as `deployed`, with an extended model card, and becomes the app's default model.
7. **FUS-05.** Patient-grouped CV of V0 and V4, compared with the primary site-preserved CV, as a descriptive site-effect sensitivity analysis.

**Not in this phase:**

| Item | Owner |
|---|---|
| Test unlock, test metrics, test calibration, strata on test, attention randomisation/deletion/stability checks, test metrics on the model card | Phase 16 |
| Heatmap/contribution rendering, heatmap/cells/overview endpoints, `GET /api/models/{id}/card`, Screening tab, ModelCard UI, i18n | Phase 10 (reads the attention.h5 1.1 schema produced here) |
| Encoder specs, weights, `extract_features_multi`, `encoder_ids` on the feature API, AnalysisPanel encoder selection, cohort caches | Phase 8 (consumed) |
| CV splitter and `cv_split.json` I/O (`write_cv_split` / `load_cv_split`), contract 1.1 base, `build_model`, multi-part bags, scheduler, the training runner (`TrainingContext` / `run_training`, logits, lr history, extraction pins), statistics library, `TestLock`, `GpuLease` | Phase 5 (consumed; R-41) |
| V0 CV, pilot G / shared lr, protocol freeze, the `run_cv_unit` / `run_refit` wrappers and `CVContext(TrainingContext)`, `model_card.py`, the R-30 confidence keys and `model_confidence()`, V0 refit and registration (V0 is referenced, never refit here; R-29) | Phase 7 (consumed) |
| GroundedInput / insights / reports that cite `inference_id` | Phases 13–15 (real persistence only after 09-02 lands; Phase 14 enforces it with `409 inference_pipeline_stale`, R-47) |
| Priority-aware lease yielding for batch and training CLIs | Phase 14 |
| V7 (Swin 2×2), fusion alternatives F-a/F-b/F-c | Deferred |
</domain>

<decisions>
## Implementation Decisions

### A. Inputs, honesty, test lock, scheduling
- **D-01: Honesty labels (R-23, EVALUATION §8).**
  - Real runs record `honesty_level: "TRAINED-ON-REAL"`. Every table carries `"model-selection estimate (site-preserved 5×3 CV on the development set)"`, n patients/slides, the CI method and the resampling unit.
  - Synthetic runs record `SYNTHETIC-TESTED`. REPORT.md starts with `SYNTHETIC FIXTURE — pipeline check only, not performance`, has no paper-comparison table, and never says "model-selection estimate".
- **D-02: Preflight.** `run_ablation.py --preflight` prints a PASS/FAIL checklist. It exits per the 07 D-05 table (D-45): 0 PASS; 2 for a config, protocol or git FAIL; 3 for a sha, amendment, split-config or integrity mismatch (07 D-12); 4 when the test lock count is not 0 (h); 6 for a dev feature-coverage gap or misalignment (e). Every real stage runs it first. It checks:
  - (a) `experiments/configs/eval_protocol.yaml`:
    - sha256 == config `eval_protocol_sha256` == the Phase 7 v2 pin, and `check_amendment` passes (07 D-12);
    - committed and clean, together with `tcga_nsclc_shared_hparams.yaml` and `ablation_table5.yaml` itself (`git ls-files --error-unmatch` succeeds and `git status --porcelain` is empty for each).
      - This check runs **only when `provenance == trained_on_labeled_data`**. Synthetic-fixture runs (tmp_path, outside any git repo) skip it and record `protocol_git_check: "skipped_synthetic"`, as 07 D-12 does.
      - There is no bypass flag, so a trained run can never skip it (both cases tested in 09-03).
    - has `deployed_variant`, `hypotheses`, `alpha`, `multiplicity`, `bootstrap`, `calibration` and `primary_metric: cv_roc_auc` (07 D-11 key names), and a non-null `shared_hparams.learning_rate` (07 D-12).
  - (b) The Phase 7 frozen split `data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json` (07 D-13; named by config `cv.split_file`): its sha == its `.sha256` file == config `cv.split_sha256`. It is read **only** through Phase 5 `load_cv_split(path, dataset)` (05 D-16; D-43), and its `config` must equal Phase 5's `SITE_CV_5X3`, the R-41 primary config (exit 3). Run dirs reference it by path and sha in `run_manifest.inputs` and never copy it (07 D-03e). `cv_split_sha256` is provenance only; it is never a lock key (D-42).
  - (c) `experiments/configs/tcga_nsclc_shared_hparams.yaml`, which pilot G derives (07 D-12), supplies `learning_rate`. Its `learning_rate` must equal protocol v2 `shared_hparams.learning_rate`, and its `eval_protocol_sha256` must equal the v2 sha; a mismatch exits 3. The lr is never retuned.
  - (d) The config `training` block, minus `learning_rate` and `device`, equals `train_paper_defaults.yaml` and the Phase 7 `tcga_nsclc_v0_cv.yaml` training block (07 D-14). The device is a run-level override (D-29), not part of this equality.
  - (e) Feature coverage:
    - every **dev** slide has resnet, ConvNeXtV2 and Swin caches on its pinned `extraction_id`. The pin comes from `data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json` (07 D-09); its sha must equal its `.sha256` file and the split's `cohort_extractions_sha256`, and it must agree with the split's `extraction_ids`;
    - Phase 8's coverage registry `data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json` (schema `cohort-features/1.0`, 08 D-39; git-ignored, resolved through `wsi_ai.runtime.paths`) is N/N, lists every dev slide as `ok` on that same `extraction_id`, and its `cohort_extractions_sha256` equals the pin file's sha. (Earlier drafts named a different registry file under `experiments/runs/`; that path is not used.)
    - A pin-file sha disagreement is integrity (exit 3). A dev slide without a cache on its pinned extraction for a required encoder (`missing_features`), or with a registry status `missing`/`misaligned` or parts whose identities disagree (`misaligned_features`), exits **6** (D-45).

    **Gap rule.** Phase 9 requires N/N on the dev set. 08 D-39 already closes Phase 8 only at N/N with an empty `failures.json`; this rule covers a gap that appears afterwards (for example, a deleted or stale cache).
    - A gap goes back to Phase 8 for re-extraction on the pinned extraction.
    - A dev slide that cannot be extracted at all needs a new split version (`cv_split_v2`), a new `protocol_version` with a DECISIONS entry, and a Phase 7 V0 CV re-run on that split; Phase 9 then pins v2. This is because reserve replacement is possible only before the freeze (07 D-07).
    - Slides are never skipped silently (`missing_features: error`), because a skip breaks pairing.
    - Only dev rows are read here; test-slide coverage is Phase 16's gate.
  - (f) All three encoders are `available`, with the sha verified and the licence accepted. This pins the `FeatureSelector` sha.
  - (g) The registered `tcga_nsclc_v0_abmil_resnet50trunc_v1` exists and loads with its sha verified. Its `(model_id, weights_sha256)` is recorded in `run_manifest.v0_reference` (R-29). The Phase 7 V0 CV run (`reference_runs.v0_cv`) used the same split sha, protocol sha and lr.
  - (h) The Phase 5 test-lock count is 0, read under the **TestLock key** (D-42): `TestLock.from_cv_split_dict(split_dict).access_count()`, i.e. `test_set_sha256` = the split's `test.slide_ids_sha256`, recomputed from `test.slide_ids` and asserted equal (a mismatch is exit 3). The lock file is `<eval_locks_dir>/<task_id>/<test_set_sha256>.json`. A count ≠ 0 exits 4 (`test_lock_count_nonzero`). The preflight JSON records `test_lock{task_id, test_set_sha256, lock_file_rel, access_count}`.
  - (i) For `--stage refit` and `--stage freeze` only: `INFERENCE_PIPELINE_VERSION == "1.1.0"`, i.e. 09-02 is merged.
  - (j) When the config has `sensitivity.patient_grouped` (the sensitivity stage is planned): the patient split's sha == its `.sha256` file == `sensitivity.patient_grouped.split_sha256`; it loads through `load_cv_split`; its `config` equals Phase 5's `PATIENT_SENSITIVITY_CV_5X3`, the R-41 sensitivity config (D-39/D-43); its dev slide set equals the primary split's; and its `test.slide_ids_sha256` equals the primary's, so both splits resolve to the **same** TestLock key (exit 3 otherwise).
  - Paths (R-25):
    - every path resolves from the config file's resolved location or from `wsi_ai.runtime.paths`, never from the CWD;
    - `output_dir` must resolve to `experiments_runs_dir()`. `--resume` accepts a run id or a path, resolved by the Phase 5 run-dir resolver (direct children of `experiments_runs_dir()` only). Anything else exits 2;
    - the preflight JSON prints the absolute resolved paths.
- **D-03: Test lock** (inherits 07 D-03).
  - Every config has `test_policy: locked`, and the dataset is filtered to `split != "test"` **before** `resolve_bags`.
  - `TestAccessRefused` → exit 4.
  - At run end, a scan asserts two things about every file under the run dir:
    - no test `slide_id` and no test `patient_key` appears (`run_manifest.test_ids_absent: true`; 07 D-03);
    - no TCGA barcode or GDC UUID appears, using the `wsi_ai.privacy` patterns (R-28).

    All run outputs (OOF rows, strata, split files, reports) identify patients only by `patient_key` (R-27), never by barcode.
  - The test-lock access count is read before and after the run, both times under the D-42 key `test_set_sha256`; it must be 0 and is printed in every report ("test accessed 0 times"). `run_manifest.test_lock` = `{task_id, test_set_sha256, lock_file_rel, access_count_before, access_count_after}`; `cv_split_sha256` stays under `run_manifest.inputs` as provenance.
  - App checks use development slides only; CMU-1 is optional and for mechanics only.
- **D-04: Scheduling and code prerequisites (R-08, R-37).** Waves are per plan, and a plan is never split across waves.
  - **09-01** (wave 1), `depends_on: [05-02, 05-03]`. Code only, with no data. It can run in parallel with Phases 6–8.
  - **09-02** (wave 2), `depends_on: [09-01, 05-02, 05-04, 08-02, 07-03]`. It is code only, but it edits and reads code that those plans create:
    - 05-02 / 05-04: contract 1.1, `check_features_compatibility`, `bag_feature_key`, `GpuLease`, `paths`;
    - 08-02: `extract_features_multi`, `encoder_ids`, the 08 D-33 guards, the synthetic multi-encoder fixture;
    - 07-03: `model_card.py` / `load_model_card`, the R-30 `calibration` / `calibrated_class_probabilities` keys and `model_confidence()`, the 07 D-33 ModelInfo card fields, `register_model`.

    07-03 also edits `pipeline.py`, `predictor.py`, `schemas/analysis.py`, `analysis_service.py`, `api.ts` and `AnalysisPanel.tsx` before 09-02 does. Phase 8 depends only on Phases 4–6, so 08-02 can land long before 07-03; 09-02 still waits for both.
  - **Ordering constraint (unchanged; R-47).** 09-02 is scheduled **as soon as 08-02 and 07-03 are merged**. It must merge before Phase 13/14 persist any `ins_`/`ans_`/`rep_` that cites an `inference_id` of a `trained_on_labeled_data` model.
    - **Phase 14 enforces this at persistence** (R-47): it refuses any production insight, answer or report — cache hits and follow-ups included — whose `result.json` `pipeline_version` ≠ the current `INFERENCE_PIPELINE_VERSION` ("1.1.0" after 09-02), with `409 inference_pipeline_stale`, which asks for a re-run. Synthetic/fixture results in test mode are exempt and watermarked.
    - Real-data integration plans that persist trained-model outputs depend on 09-02 (a ROADMAP partial-phase gate); synthetic development may start earlier.
    - **Hand-off:** 09-02 ships the shared fixture `src/ai/tests/fixtures/inference_pipeline_versions.json` (D-44), including a **1.0.0 real-provenance inference**, which Phase 14's R-47 test consumes.
  - **09-03** (wave 3), `depends_on: [09-01, 09-02, 05-01, 05-02, 05-03, 05-04, 07-01, 07-02, 07-03, 08-03]`.
    - Its code tasks extend 07-02 / 07-03 modules without forking them: per-variant contexts for `run_cv_unit` / `run_refit` (D-25; no second runner), `cv_analysis` / `bias`, `analyze_cv`, `freeze_cv_split` (sensitivity config only, D-43), `model_card.py`, and `register_model --cv-run/--refit-run`.
    - Its real task needs Phase 7 complete (protocol v2, frozen split, V0 CV, registered V0) and Phase 8 coverage N/N on the dev set (D-02(e)), plus the approvals in User Actions.

### B. Model `src/ai/wsi_ai/models/dual_path.py` (torch; worker/experiments only)
- **D-05: Module and constants.** The module is imported only lazily by the factory, never by `checkpoint.py`, `model_registry.py` or anything the API imports. The torch-free constants live in `checkpoint.py`:
  - `DUAL_PATH_ARCHITECTURE = "dual_path_abmil"`;
  - `DUAL_PATH_BRANCH_ROLES = ("cnn", "transformer")`;
  - `DUAL_PATH_FUSIONS = ("concat", "concat_channel_attention", "concat_residual_mlp", "late_channel_attention")`.

  `dual_path.py` imports them from there.
- **D-06: Config.** `@dataclass(frozen=True) class DualPathABMILConfig(ABMILConfig)`, with every new field defaulted:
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
- **D-07: Forward (V4, VISION §5.1).** For patch i:
  - `u_b = Dropout_0.35(GELU(W_b·LN_b(x_b)))`, 768→256 per branch;
  - `u = [u_cnn ‖ u_transformer]` (512);
  - fusion:
    - `concat`: `v = u`;
    - `concat_channel_attention`: `g = σ(W2·ReLU(W1·u))` with W1 512→32 and W2 32→512, then `v = u ⊙ g`;
    - `concat_residual_mlp` (V5): `v = u + W2·ReLU(W1·u)`, with no sigmoid;
  - `h = Dropout_0.35(ReLU(W_h·v))`, 512→256; then gated attention (V, U: 256→128), `z = Σ a_i h_i`, `logits = W_cls z + b`.

  Dropout goes **only** after each alignment and in the instance encoder. There is none on g, on the attention branch or on z.

  The bag input is `[N, Σd]`, concatenated in contract `encoders[]` order == `branch_roles` order. `split_branches(bag) -> list[Tensor]` slices it by `branch_dims`.
- **D-08: Classes and state-dict names.**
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
- **D-09: Exact parameter counts** (C=2; tested; recomputed from VISION §5.2 and verified by hand here):

  | Variant | Params |
  |---|---|
  | V0 `abmil` in_dim 1024 | 328,835 |
  | V1 / V2 | 330,627 |
  | V3 | 594,563 |
  | V4 | 627,875 |
  | V5 | 627,875 |
  | V6 (if ever implemented) | 694,564 |

- **D-10: V6 and V7 are not implemented in v1.0** (FUS-01 marks them optional).
  - `late_channel_attention` stays in the validator enum (R-07).
  - The factory raises `CheckpointError("fusion 'late_channel_attention' (V6) is not implemented in v1.0")`.
  - The config lists `V6: {enabled: false}`, and `docs/TODO.md` records "V6/V7: not implemented (optional)". See Discretion.

### C. ABMIL hook and class contributions (`src/ai/wsi_ai/models/abmil.py`, backward compatible)
- **D-11: ABMIL changes.**
  - Class attribute `supports_class_contribution = True`.
  - `__init__` sets `self.instance_encoder = self._build_instance_encoder(config)`. The default returns the existing `nn.Sequential(Linear, ReLU, Dropout)` (`abmil.py:73-77`), so the keys `instance_encoder.0.*` and every 1.0 checkpoint are unchanged (pinned test).
  - `_encode(x, stats)` defaults to `self.instance_encoder(x)`; `DualPathABMIL` forwards `stats`. It is used by the unchunked path and by both passes of `_chunked_pool` (`:108-119`). Stats are collected only in the unchunked path and in pass 2.
  - `forward(bag, instance_chunk_size=None, *, return_contributions: bool = False, return_instance_stats: bool = False)`.
  - `ABMILOutput` (`:60-64`) gains `class_contribution: torch.Tensor | None = None` (`[N, C]`) and `instance_stats: dict[str, torch.Tensor] = field(default_factory=dict)`.
  - Unchunked: `contrib = attention[:, None] * self.classifier(h)`. Chunked pass 2 computes `attention[i:j, None] * self.classifier(h_chunk)` and concatenates. The training path is unchanged.
- **D-12: Identity and tolerances.** `contrib.sum(0) == logits` holds exactly, because Σa_i = 1 and the head is linear including its bias (REPORT-UI F6).
  - Unit tests use atol 1e-5 (fp32, N ≤ 2000).
  - On real slides, `class_contribution_residual_max` (float64) must be ≤ 1e-3, and the actual value is recorded.

### D. Contract, factory, compatibility (torch-free `checkpoint.py`)
- **D-13: Validation.**
  - `SUPPORTED_ARCHITECTURES` (`checkpoint.py:43`) gains `"dual_path_abmil"`.
  - `_validate_dual_path(self) -> list[str]` is called from `validate()` (`:118-147`) when the architecture is dual-path. It checks:
    - `format_version == "1.1"`;
    - `len(encoders) == len(model_config.branch_roles)`, `encoders[k].role == branch_roles[k]`, roles unique;
    - `encoders[k].embedding_dim == branch_dims[k]` and `sum(branch_dims) == embedding_dim == model_config.in_dim`;
    - the D-06 fusion, scope and reduction rules;
    - legacy `encoder` equals `encoders[0]` on `encoder_id`, `encoder_version`, `encoder_weights_sha256` and `preprocessing_fingerprint`.
  - `summary()` (`:149-165`) adds `fusion` (None for `abmil`). The validator stays torch-free (subprocess test).
- **D-14: Factory.** `"dual_path_abmil"` is registered in Phase 5's `wsi_ai.models.build_model(architecture, config_dict)`, which lazily imports `DualPathABMIL` and `DualPathABMILConfig`. `load_checkpoint` already dispatches through the factory after Phase 5 (it replaces `ABMIL` at `checkpoint.py:285`); loading uses a strict `load_state_dict`.
- **D-15: Cross-branch compatibility.** This is Phase 5's `check_features_compatibility(contract, manifests)` (CTR-04).
  - Phase 9 adds dual-path tests. It adds the rule itself only if Phase 5 lacks it: every part shares `identity.extraction_id`, `identity.manifest_fingerprint` and `identity.slide_version` (all fields of `FeatureCacheIdentity`, `feature_store.py:66-105`) plus `patch_count`.
  - Part k is checked against **its own** entry `contract.encoders[k]`: the identity keys as at `checkpoint.py:198-202`, the feature algorithm, `encoders[k].embedding_dim` and patch compatibility. It is never checked against the legacy `contract.encoder` / `contract.embedding_dim`. Then `sum(part dims) == contract.embedding_dim` is asserted.
  - The single-part `check_feature_compatibility` (`:194-214`) is reached only through this function, and only for one-part contracts (D-19).
  - A violation raises `IncompatibleCheckpointError` → `incompatible_model` (`analysis_worker.py:152`). Missing branch weights or an unaccepted licence → `encoder_unavailable` (`:149`). **No new error codes.**
- **D-16: Dual-path contract content (VISION §5.3).**
  - `format_version "1.1"`, `architecture "dual_path_abmil"`, `embedding_dim = Σ branch_dims`, `encoder = encoders[0]`.
  - `encoders[]` in role order: `{role, encoder_id, encoder_version, encoder_weights_sha256, preprocessing_fingerprint, embedding_dim, license}`, plus whatever fields Phase 5 adds.
  - `model_config = DualPathABMILConfig.to_dict()`.
  - `patch_extraction` = the Phase 7 D-10 patch signature.
  - `calibration` = the 07 D-29 block verbatim (`method: "temperature"`, `temperature`, `fitted_on: "pooled_oof_logits"`, `n_predictions`, `repeats`, `log_t_bounds`, `source_run_id`, `after_crossfit`, `note`).
  - `training.cv` = the 07 D-29 block.
  - New: `training.ablation = {variant_id, table5_row, ablation_run_id, eval_protocol_sha256, cv_split_sha256, test_set_sha256, deployed_by_protocol: bool}`. `cv_split_sha256` is provenance; `test_set_sha256` is the TestLock key (D-42).

### E. Inference pipeline 1.1.0 (09-02)
- **D-17: `inference/results.py`** (torch-free; h5py imported inside functions only).
  - `INFERENCE_PIPELINE_VERSION = "1.1.0"` (`results.py:25`). This is **the only change to this constant in v1.0**.
  - `compute_inference_id` and `bag_feature_key` stay as Phase 5 defined them (CTR-03; expected `feature_ids[0]` for one part, else a contract-order join). They are not redefined here.
  - New constants: `ATTENTION_SCHEMA_VERSION = "1.1"`, `ATTN_ATTENTION = "attention"`, `ATTN_CLASS_CONTRIBUTION = "class_contribution"`, `ATTN_LOGITS = "logits"`, `ATTN_CHANNEL_GATE_MEAN = "channel_gate_mean"`.
  - **One `attention.h5` reader, never two.** Phase 10 plans the torch-free reader `wsi_ai.visualization.heatmap.load_attention(path) -> AttentionData` (10 D-05/D-06). ROADMAP track A lets Phase 10 land before Phase 9.
    - If that reader has landed when 09-02 executes, 09-02 **extends it** with the 1.1 items it lacks (`channel_gate_mean`, the `schema_version` attr) and adds no new helper.
    - Otherwise 09-02 adds `load_attention_arrays(processed_dir, slide_id, inference_id, datasets: Sequence[str] | None = None) -> dict[str, Any] | None` here. It returns the arrays plus `attrs`, or None for an invalid id or a missing file. Phase 10's `load_attention` must then wrap it rather than read the file again.
    - `verify_inference_artifacts` uses whichever reader exists.
  - Phase 7's `model_confidence(result)` (R-30) stays unchanged.
  - New `verify_inference_artifacts(processed_dir, slide_id, inference_id, *, expected_patch_count: int | None = None) -> dict`, returning `{pipeline_version, schema_version, rows, attention_sum, has_class_contribution, contribution_residual_max, logits_match_result, ok, problems[]}`.
- **D-18: Predictor** (`predictor.py:27-90`).
  - `Prediction` gains `class_contribution: np.ndarray | None = None` (`[N, C]` float32), `instance_stats: dict[str, np.ndarray]` (for example `channel_gate_mean [N, B]`) and `contribution_residual_max() -> float | None` (float64).
  - `calibrated_probabilities(temperature)` (= softmax(logits/T)) already exists from Phase 7 (07 D-32). It is reused, not redefined.
  - `MILPredictor.predict(embeddings, *, return_contributions=True, return_instance_stats=True)`. A model with `supports_class_contribution == False` gives None.
  - `MILPredictor.validate_features` (`predictor.py:64-69`, single-part) is replaced by `validate_parts(manifests)`, which calls `check_features_compatibility(contract, manifests)` (D-15, D-19).
- **D-19: `run_slide_inference`** (`pipeline.py:75-192`):
  1. Take the parts from `contract.encoders` (Phase 5 normalises 1.0 → `[encoder]`). Remove the 08 D-33 multi-encoder guard here; the API guard goes in D-23.
  2. For each part, apply the checks of `:96-103`, then `FeatureCacheIdentity.build` and `find_feature_cache` (`:106-117`).
  3. Load **only** the missing parts' encoders and run one `extract_features_multi(...)` pass (08 D-20), with `release_cuda_memory()` in `finally`.
     - With more than one part, every missing-part spec must satisfy the 08 D-20 precondition `resize_to is None or resize_backend == "torch"`. Otherwise the job fails with `encoder_unavailable`, via `UnsupportedPreprocessingError(EncoderUnavailableError)` and the existing error row (08 D-28). This case is tested.
     - Only a one-part contract with a legacy PIL-resize spec keeps `extract_features` (`:118-134`).
  4. Call `check_features_compatibility(contract, [e.manifest …])` over **all** part manifests (D-15).
     - This replaces `predictor.validate_features(entry.manifest)` at `:148`.
     - The single-part check would raise `IncompatibleCheckpointError` for a dual-path contract (`embedding_dim` 1536 in the contract vs 768 in the part-0 manifest), so the pipeline never calls it directly. A spy test checks this.
     - Then build `bag = np.concatenate([e.load_embeddings() …], axis=1)` in contract order, asserting equal row counts.
  5. `inference_id = compute_inference_id(bag_feature_key([...]), model_id, weights_sha256)` replaces `:136`. An existing result is reused as at `:137-141`.
  6. `predict(..., return_contributions=True, return_instance_stats=True)`, then Phase 7's calibrated fields (07 D-32) from `contract.calibration`.
  7. `_write_result` writes the v1.1 artifacts (D-20, D-21).
- **D-20: `attention.h5` schema 1.1.** The existing datasets at `pipeline.py:204-212` are unchanged. New:
  - `class_contribution` `[N, C]` float32, with attrs `definition = "a_i*(W_c h_i + b_c); column sums equal the logits"` and `logit_space = "raw (pre-temperature)"`;
  - `logits` `[C]` float32;
  - optionally `channel_gate_mean` `[N, B]` float32, for `concat_channel_attention` only, with attrs `branch_roles` (JSON) and `note = "channel-gate summary, not importance; association only"`;
  - file attrs `schema_version="1.1"`, `pipeline_version="1.1.0"` and `class_names` (JSON), next to the existing `inference_id` and `note`.
- **D-21: `result.json` 1.1.0.** New keys:
  - `encoder_ids: list[str]`, `feature_cache_ids: list[str]` and `feature_cache_hits: list[bool]`, all in contract order;
  - `bag_feature_key`, `model_fusion: str | None`;
  - `class_logits: dict[str, float]`, `has_class_contribution: bool`, `class_contribution_residual_max: float | None`;
  - `attention_schema_version: "1.1"`.

  Kept from Phase 7 (R-30): `calibration` and `calibrated_class_probabilities`. Phase 9 writes **no `calibrated` key**; every consumer gets confidence from `model_confidence(result) -> (value, calibrated)`. The legacy `encoder_id`, `encoder_version`, `encoder_category` and `feature_cache_id` refer to part 0, and `feature_cache_hit` = all(hits). `class_probabilities` stays the **raw** softmax. `runtime.feature_extraction` is null if every part hit, otherwise the shared pass's runtime.

  Consequences of the bump:
  - Every pre-existing `inf_…` (Phase 3 fixtures, Phase 7 V0 results) is orphaned but stays readable (`load_inference_result` does not check the version, `results.py:38-48`). Nothing is deleted. Phase 14 refuses to persist assistant artifacts that cite such a result (`409 inference_pipeline_stale`, R-47).
  - A re-predict computes the new id, cache-hits the features and costs about 1 s of MIL.

### F. Worker, backend, frontend (09-02; no new routes, error codes or `WSI_*` settings)
- **D-22: Worker.**
  - The job spec gains `feature_ids: list[str]` (contract order, informational); `feature_id` stays part 0.
  - `run_inference_job` (`analysis_worker.py:107-133`) also returns `feature_cache_ids`, `encoder_ids` and `has_class_contribution`.
  - The dedup key stays `inference_id`.
  - The lease, Ollama unload and VRAM pre-check behave as Phase 5 wired them for the inference job; 08 D-27 adds no second acquisition.
  - They apply to **every CUDA use** in the job, in the R-26 order (lease → unload → headroom → CUDA init). This includes an all-hit, MIL-only prediction on cuda, not just encoder loading.
  - The headroom threshold is 2 GiB (`MULTI_ENCODER_MIN_FREE_BYTES`, 08 D-20) when any part must be extracted, and Phase 5's default otherwise.
- **D-23: Backend** (all additions optional with defaults, so 1.0.0 results still validate).
  - `InferenceResult` (`schemas/analysis.py:134-161`) gains `encoder_ids: list[str] = []`, `feature_cache_ids: list[str] = []`, `feature_cache_hits: list[bool] = []`, `bag_feature_key: str | None = None`, `model_fusion: str | None = None`, `class_logits: dict[str, float] | None = None`, `has_class_contribution: bool = False`, `class_contribution_residual_max: float | None = None` and `attention_schema_version: str | None = None`. Phase 7's `calibration` and `calibrated_class_probabilities` are kept, and no `calibrated` field is added (R-30).
  - `InferenceStatusResponse` (`:164-171`) gains `feature_ids: list[str] = []`.
  - `ModelInfo` (`:60-72`) gains two fields:
    - `fusion: str | None = None`, from `summary()`;
    - `deployed: bool = False`, true when the card has `deployment.status == "deployed"`, read through Phase 7's `load_model_card`. If several models claim it, only the newest `created_at` is marked.

    The variant comes from 07 D-33's existing `variant` field, which is not duplicated. Phase 8 adds `encoder_ids` (08 D-31); Phase 7 adds the card summary fields (07 D-33).
  - `AnalysisService.submit_prediction` (`analysis_service.py:270-311`):
    - removes the 08 D-33 guard;
    - iterates the contract encoders with the `_encoder` / fingerprint checks of `:284-288`;
    - computes every `feature_id`, then `bag_feature_key`, then `inference_id` (replacing `:290-291`);
    - submits **one** `inference` job with `feature_ids`.
  - `get_inference` (`:313-332`) fills `feature_ids`.
- **D-24: Frontend (minimal; the Screening UI belongs to Phase 10).**
  - `services/api.ts` mirrors the new optional fields on `ModelInfo` (`:278-291`), `InferenceResult` (`:333-361`) and `InferenceStatusResponse`.
  - In `AnalysisPanel.tsx`, `:89` becomes `availableModels.find(m => m.model_id === modelId) ?? availableModels.find(m => m.deployed) ?? availableModels[0] ?? null`. The user's explicit selection still wins, so users can switch away from V4 (for example to V0); the deployed model is only the default. A vitest covers this.
  - `PredictionView` (`:322-369`) shows `encoder_ids.join(" + ")` instead of `encoder_id` (`:353`) when there is more than one, and adds a `Pipeline {pipeline_version}` meta line.
  - All strings stay English.

### G. Training runner and variant matrix (09-03)
- **D-25: Variant overrides on the one shared runner (R-41; XR-03).** Phase 9 adds **no runner and no training loop**. There is one runner: Phase 5's `run_training(ctx: TrainingContext, …)` in `src/ai/wsi_ai/training/runner.py` (05 D-30), wrapped by Phase 7's `run_cv_unit(CVUnitSpec, CVContext)` (07 D-16) and `run_refit` (07 D-28). 07's `CVContext` subclasses `TrainingContext` and adds `cfg`, `test_ids`, `test_policy` and `lease`; its `model_config` **is** `model_overrides` (R-41).
  - Phase 9 builds one base `CVContext` (task, dataset, processed dir, `training_config`, `extraction_ids` = the pin, provenance, test ids, `test_policy: locked`, the held lease). Per variant it derives `dataclasses.replace(base_ctx, architecture=…, selectors=…, encoder_roles=…, model_overrides=MappingProxyType(overrides))`. **No other field differs between variants** (tested).
  - `architecture ∈ {"abmil", "dual_path_abmil"}`; Phase 5's `train_mil(..., architecture=)` builds the model via `build_model`.
  - `selectors`: `cfg["features"]["encoders"]: [{role, encoder_id, encoder_weights_dir}]` maps to Phase 5 `FeatureSelector`s for multi-part `resolve_bags`. The legacy `features.encoder_id` is still accepted. `encoder_roles` = the variant's `branch_roles` (V0: Phase 5's default `("primary",)`).
  - `model_overrides` (the only model input Phase 9 supplies): `{**model_common}` for V0; for V1–V5 `{**model_common, **dual_path_common, fusion, branch_roles, branch_dims}`.
    - `branch_dims` comes **from the pinned caches** (the torch-free manifest `embedding_dim` of each selector's cache on one dev slide) and is never hard-coded.
    - `in_dim` and `num_classes` are **not** supplied: Phase 5 computes `{in_dim: Σ dims, num_classes, **model_overrides}`. `DualPathABMILConfig.__post_init__` then enforces `in_dim == sum(branch_dims)` (D-06), so a disagreement fails before training.
  - Consumed from Phase 5, never re-implemented: per-slide `logits` in prediction rows, the history keys `lr` / `epoch_seconds` / `load_seconds`, `resolve_bags(extraction_ids=)` pinning, contract `encoders[]` with `role` and `license` from the encoder spec, and the shared subsample index per multi-part bag (05 D-22), so every variant sees identical patch rows for the same (seed, epoch, bag) (tested).
  - `training.ablation` (D-16) reaches the contract as `training_meta`: 09-03 lets 07's `run_cv_unit` / `run_refit` merge `ctx.cfg["ablation"]` into the `training_meta` they pass to `run_training` (an additive change inside the 07 wrappers, if absent).
  - A gap found in `run_training` is fixed in Phase 5's module (with a test there), never forked into `experiments/` or `runner.py` copies.
- **D-26: Variants** (VISION §6; EVALUATION §3.10). Only the branch set and the fusion vary.

  | ID | Table 5 row | Architecture | Branches (role:encoder) | Fusion | Registered model_id (R-29) |
  |---|---|---|---|---|---|
  | V0 | baseline | `abmil` | resnet50_trunc_imagenet | — | Phase 7 `tcga_nsclc_v0_abmil_resnet50trunc_v1` (referenced, not refit) |
  | V1 | single CNN | `dual_path_abmil` | cnn:convnextv2_tiny_in22k_imagenet | concat | `tcga_nsclc_v1_dual_path_abmil_convnextv2t_v1` |
  | V2 | single transformer | `dual_path_abmil` | transformer:swin_tiny_in22k_imagenet | concat | `tcga_nsclc_v2_dual_path_abmil_swint_v1` |
  | V3 | dual concat | `dual_path_abmil` | cnn + transformer | concat | `tcga_nsclc_v3_dual_path_abmil_convnextv2t_swint_v1` |
  | **V4** | dual + CA (deployed) | `dual_path_abmil` | cnn + transformer | concat_channel_attention (r=16) | `tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1` |
  | V5 | param-matched control | `dual_path_abmil` | cnn + transformer | concat_residual_mlp (r=16) | `tcga_nsclc_v5_dual_path_abmil_convnextv2t_swint_v1` |
  | V6 | late fusion | — | — | `enabled: false` (D-10) | — |

  The ids follow the 07 D-14/D-28 convention. Fold model ids are `tcga_nsclc_ablation_<v>__r{r}f{k}`, following 07 D-16.
- **D-27: Config `experiments/configs/ablation_table5.yaml`** (schema `ablation-config/1.0`). Paths are relative to the file's resolved location (`train_mil.py:55-59` convention), never to the CWD. Unset directories default to `wsi_ai.runtime.paths` (R-25).
  - Top-level keys: `run_kind: ablation`, `task_config: tcga_nsclc_luad_lusc.yaml`, `data_dir: ../../data/raw`, `processed_dir: ../../data/processed`, `output_dir: ../runs`, `encoder_weights_dir: ../../data/models/encoders`.
  - Split and protocol pins:
    - `cv: {split_file: ../../data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json, split_sha256}`. `split_sha256` pins the file (provenance). The TestLock key is **derived** from the loaded split's `test.slide_ids_sha256` (D-42) and is never configured separately. There is no `CVConfig` block in this file: Phase 9 never builds the primary split (D-43);
    - `eval_protocol: eval_protocol.yaml` with `eval_protocol_sha256`, the v2 sha;
    - `shared_hparams: tcga_nsclc_shared_hparams.yaml` with `shared_hparams_sha256`. This is the pilot-G-derived file (07 D-12), and its `learning_rate` equals v2's.
  - Run policy: `provenance: trained_on_labeled_data`, `test_policy: locked`, `missing_features: error` (enforced; skipping breaks pairing).
  - `patch_extraction` = 07 D-10 (target_mpp 0.5, 256 px).
  - `training` = 07 D-14 values (epochs 100, wd 5e-4, `reduce_on_plateau` 0.5/2/1e-6, `val_loss`, patience 5, `inverse_frequency`, `max_instances_train` 8192, `grad_accum_bags` 1, `seed_base` 1337, deterministic). `device` is not part of the pinned block; it is the run-level override of D-29.
  - Model blocks:
    - `model_common: {hidden_dim: 256, attention_dim: 128, dropout: 0.35, gated: true}`;
    - `dual_path_common: {input_norm: layernorm, align_dim: 256, align_activation: gelu, align_dropout: 0.35, ca_reduction: 16, ca_gate: sigmoid}`;
    - `encoders: {resnet: resnet50_trunc_imagenet, cnn: convnextv2_tiny_in22k_imagenet, transformer: swin_tiny_in22k_imagenet}`.
  - `variants` as in D-26, with `V0.source: rerun`. D-40 can switch V0 to `import` only as a run-level override. Per-variant overrides are limited to `branches`, `fusion` and `enabled`.
  - Remaining blocks:
    - `sensitivity.patient_grouped: {variants: [V0, V4], split_file: ../../data/splits/tcga_nsclc_luad_lusc/cv_split_patient_v1.json, split_sha256}`. The sha is filled in after the D-39 freeze and committed **before** preflight. `variants` must equal the frozen protocol's `cv.sensitivity.variants` (05 D-37; exit 3). The split config itself is never written here: it is Phase 5's `PATIENT_SENSITIVITY_CV_5X3` (D-39);
    - `reference_runs: {v0_cv: ../runs/<phase7 cv run>}`;
    - `budget: {max_projected_hours: 36}`.

### H. `experiments/run_ablation.py`
- **D-28: CLI.** `run_ablation.py --config PATH [--preflight] [--estimate] [--stage cv|analyze|sensitivity|refit|freeze|all] [--variants V0,…] [--resume RUN_DIR] [--dry-run] [--lease-wait-s 1800]`.
  - `all` = cv → analyze → sensitivity → refit. `freeze` runs only after the user-approved registration (D-36).
  - Exit codes come from the shared 07 D-05 table, as `run_cv.py` uses it (07 D-17); the refit path reuses Phase 7 code that returns the same codes (D-45 lists the reason codes):
    - 0 ok;
    - 2 usage, config or protocol, including a dirty or missing-from-git protocol;
    - 3 integrity: split sha or split config, amendment, leakage, pin-file sha, `test_set_sha256` mismatch, or a frozen-set/registry mismatch;
    - 4 test access refused or leaked, including a non-zero lock count;
    - 5 `gpu_busy` (lease or headroom failure; never a CPU fallback);
    - 6 missing or misaligned features (a dev slide without a cache on its pinned extraction, parts whose identities disagree, or variants resolving different extraction ids for one slide).
  - The run id is `YYYYMMDD-HHMM_ablation_<config-sha8>` (EVALUATION §7).
  - `--dry-run` prints the unit plan (variant, repeat, fold, seed, n_train, n_inner, n_val) without training.
  - The run layout:

  ```
  experiments/runs/<run_id>/
    run_manifest.json  config.yaml  eval_protocol.yaml  estimate.json
                           # run_manifest: inputs{cv_split, cohort_extractions, patient_split, eval_protocol, shared_hparams: {path, sha256}},
                           #   overrides, deviations[], lease, v0_reference; the split files are never copied (07 D-03e)
    variants/<V>/          # the 07 D-17 CV run layout (accepted by analyze_cv / run_refit / register_model)
      config.yaml run_manifest.json cv/{fold_{k}_rep_{r}/{report.json, checkpoint/<id>/}, oof_predictions.jsonl, summary.json}
      calibration/{temperature.json, oof_reliability.json}  bias/{strata.json[, site_probe.json, scanner_probe.json]}
    stats/{comparisons.json, table5.json, v0_reproducibility.json}
    refit/<V1..V5>/{run_manifest.json, report.json, checkpoint/<model_id>/}   refit/frozen_set.json(.sha256)
    sensitivity/<V0|V4>/…(same layout as variants/)   sensitivity/site_effect.json
    REPORT.md
  ```

- **D-29: Unit execution.**
  - A unit is (variant, repeat, fold). The order is repeat → fold → variant, so a partial run still yields paired units.
  - Each unit calls Phase 7's `run_cv_unit` (07 D-16) with the variant's context (D-25) and:
    - the fold from the `CrossValidationSplit` returned by `load_cv_split` (`split.fold(r, k)` → `train`, `inner_val`, `val`; `unit_seed` read from the split);
    - the protocol-v2 lr (no retuning);
    - seed `1337+100·r+k`, identical across variants and asserted.
  - **Device.** `--estimate` decides the training device once: cpu if the cpu epoch time is ≤ 1.5 × the cuda epoch time, measured on V4 r0f0 for 3 epochs each.
    - The choice is fixed for the run as the run-level override `run_manifest.overrides.device`, together with both timings.
    - It is excluded from the config sha and from the D-02(d) equality.
  - **Lease: one per invocation** (review option a; R-26).
    - When the device is cuda, each `--estimate` or `--stage` invocation acquires `GpuLease` at `gpu_lock_path()` (R-25) **once**, in the R-26 order: acquire → `unload_ollama_models` → `check_cuda_headroom` → only then CUDA init.
    - It holds the lease for the whole invocation, calls `update_holder(progress=…)` after each unit, and releases it at exit.
    - Rationale (as in 07 D-06): a process that keeps its CUDA context (≈ 0.3–0.4 GiB) must keep the lease. Releasing between units would also let another job take the lease, and the next unit could then wait out `--lease-wait-s` and exit 5 overnight.
    - `run_cv_unit` receives the held lease in `CVContext.lease` and never acquires or releases it itself.
    - `run_manifest.lease` is `{mode: "per_invocation", wait_s, hold_s}`, or `{mode: "not_required"}` for cpu. R-26 allows running without the lease only on cpu.
    - A lease or headroom failure exits 5 `gpu_busy`. There is never a CPU fallback.
    - Yielding at unit boundaries belongs to Phase 14. It would need each unit in a fresh subprocess, so that the CUDA context is gone before the lease is released.
  - Each unit atomically writes `report.json`, the fold checkpoint (kept for Phase 16 stability checks) and its OOF rows. The rows use the 07 D-19 schema with logits, which identifies patients by `patient_key`, never `patient_id` (R-27).
  - `--resume` skips units whose report and checkpoint exist with a matching config sha and matching overrides, which are read back from run_manifest.
  - V0 is re-run by default. The budget rule D-40 allows the override `v0_source: import`, which copies the Phase 7 V0 units after checking sha equality of split, protocol and training block. A device difference is recorded in `deviations[]`.
- **D-30: Guards.**
  - Every variant uses the same `extraction_id` per slide (exit 6 `misaligned_features`, D-45).
  - Every unit records the same `cv_split_sha256` (provenance), the same `test_set_sha256` (D-42) and the same slide lists.
  - Every variant's per-variant `training` block is byte-equal, asserted after materialising `variants/<V>/config.yaml`.
  - The test-id scan and lock count follow D-03.
  - The V0 re-run is compared with Phase 7's V0 per unit in `stats/v0_reproducibility.json`: max |ΔAUROC| > 0.02 is flagged, not gated (EVALUATION §8 eng. 8).
- **D-31: Per-variant analysis (`--stage analyze`).**
  - For each `variants/<V>`, call the Phase 7 `experiments/analyze_cv.py --run <dir>` code path (`wsi_ai.evaluation.cv_analysis`, 07 D-20/D-21/D-26/D-27). It produces `summary.json`, a single T on all pooled OOF logits (360 = 3 × 120) with cross-fitted after-T metrics, reliability data, and `bias.stratified_metrics`.
  - Site and scanner probes run only for V0 and V4. For V4 they use the concatenated mean-pooled branch features: `bias.mean_pooled_features` is extended to take a list of encoder ids if needed, and a `--skip-probes` flag is added if absent.
  - Then `stats_compare` runs.

### I. Statistics, wording and report
- **D-32: `experiments/stats_compare.py --run-dir RUN [--render-report] [--allow-partial]`** only aggregates and delegates (R-36). The semantics are fixed here.
  - Every statistic is computed by Phase 5 `wsi_ai.evaluation.stats` under its landed name: the corrected repeated-CV t / CI (07 D-20 `corrected_cv_mean_ci`), Holm, the Welch t, the pooled-SD Cohen's d, and the patient-cluster bootstrap with `cluster_key = patient_key`.
  - A missing primitive is added **to `wsi_ai.evaluation.stats`**, with a reference-value test, never inside `experiments/`.
  - Per-unit metrics are recomputed from `oof_predictions.jsonl` with `binary_auroc` (positive class index 1 = LUSC) and cross-checked against `report.json` (|Δ| < 1e-9).
  - Primary metric: AUROC with J = 15. For each comparison, `x_j = AUROC(A) − AUROC(B)` over the paired units.
  - Test: `t = mean(x)/sqrt((1/J + n_te/n_tr)·s²)`, df = J−1.
    - `n_te/n_tr` = mean over units of |outer val| / |outer train incl. inner split|, the same definition as 07 D-20, and it is recorded.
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
  - Paper-style column: Welch t (through `stats`; reference `scipy.stats.ttest_ind(equal_var=False)`) + Holm + pooled-SD Cohen's d on repeat-0 fold scores (5 per variant), labelled "anti-conservative; assumptions violated; comparability only".
  - `stats/comparisons.json` (schema `ablation-comparisons/1.0`):
    - top-level `run_id, protocol_sha256, cv_split_sha256, honesty_level, estimate_label, test_access_count, alpha, J, n_ratio, h2_comparator{variant, rule}`, `complete: bool`;
    - `comparisons[]` of `{id, family, a, b, metric, J, mean_delta, sd_delta, ci95, t, df, p_raw, p_holm, d_z, wins, ties, losses, conclusion_code, wording, co_reported{…}, paper_style{repeat: 0, welch_t, welch_p, holm_p, cohen_d, label}}`.
  - `stats/table5.json` rows per variant: `{variant, table5_row, architecture, encoders[], licences[], fusion, params, roc_auc{mean, sd, ci95_corrected}, pooled_oof_roc_auc{rep_r: {value, ci95}}, balanced_accuracy, accuracy, macro_f1, brier, temperature, best_epoch_median, unit_seconds_median}` plus `paper_reference` (PAPER §4 Table 5, labelled "CT, 4 classes — not comparable").
  - It exits 2 on incomplete units unless `--allow-partial` is given, which writes `complete: false` and a PARTIAL banner.
- **D-33: Small-n wording** in a new torch-free `src/ai/wsi_ai/evaluation/wording.py`, reused by Phase 16.
  - Signature: `comparison_wording(*, a, b, metric, delta, ci95, p_adj, alpha, family) -> {"code", "text"}`.
  - Codes: `better | worse | no_detectable_difference | descriptive | undefined`.
  - `better`/`worse` only when `family == "confirmatory"`, `p_adj < alpha` and the CI excludes 0.
  - Otherwise, confirmatory comparisons get: "No detectable difference at this sample size between {a} and {b} (Δ = …, 95 % CI […], Holm-adjusted p = …)".
  - `family == "descriptive"` always returns the code `descriptive` with the text "Descriptive only: …" (Phase 16 relies on this code).
  - `BANNED_PHRASES = ("no difference", "equivalent", "outperform", "proves")`, which is tested.
  - Also `detectable_delta_statement(n_dev) -> str`, which gives the ≈ 0.04 AUROC statement (VISION §6).
- **D-34: REPORT.md** is generated from JSON only. Its contents:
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

  A mean CV AUROC > 0.95 for any variant adds the "shortcut review required" section (07 D-22).

### J. Refit, frozen set, model card, registration
- **D-35: Refit (`--stage refit`, V1–V5).** Refit calls the 07 D-28 core `runner.run_refit(ctx, split, *, model_id=<D-26 id>, learning_rate, seed=1337, calibration)` with each variant's context and writes into `refit/<V>/`.
  - Refit trains on the loaded split's `split.refit.train` with `split.refit.inner_val` for early stopping (Phase 5 `RefitSplit`, from the same R-41 call), seed 1337 and the protocol-v2 lr.
  - T is taken from `variants/<V>/calibration/temperature.json`. Transferring it to the refit is a documented approximation (EVALUATION §3.6).
  - V0 is **not** refit (R-29). The refit set references the Phase 7 registered V0 by `(model_id, weights_sha256)`, so there is a single frozen V0.
- **D-36: `refit/frozen_set.json`** (schema `refit-set/1.0`, plus a `.sha256`). **This is the Phase 16 input, and every member is a registered checkpoint (R-29).**
  - `--stage freeze` writes it after the user-approved registration of V1–V5 (D-38). It exits 3 if either check fails:
    - every V1–V5 registry entry exists, and its `checkpoint.json` `weights_sha256` equals the refit checkpoint's;
    - the V0 entry still matches `run_manifest.v0_reference`.
  - `--stage freeze` also re-reads the lock under the D-42 key and exits 4 if its count is not 0; it records the same `test_set_sha256` in the file.
  - Fields: `{task_id, cv_split_sha256, test_set_sha256, eval_protocol_sha256, ablation_run_id, created_at, deployed_variant, deployed_model_id, frozen: true, variants: {…}}`. `test_set_sha256` = the split's `test.slide_ids_sha256`, the key Phase 16 locks under (16 D-07); `cv_split_sha256` is provenance only. The members are:
    - V0 = `{model_id, weights_sha256, contract_sha256, temperature, source: "registered_phase7", checkpoint_ref: "registry:<id>"}`;
    - V1..V5 = `{model_id, weights_sha256, contract_sha256, temperature, source: "registered_phase9", checkpoint_ref: "registry:<id>", refit_run_ref: "run:refit/<V>"}`.
  - No absolute paths.
  - `deployed_variant` is read from `eval_protocol.deployed_variant`, never from results.
- **D-37: Model card** (`src/ai/wsi_ai/models/model_card.py`, from 07 D-30; schema `model-card/1.1`; the validator accepts 1.0 and 1.1, and readers ignore unknown keys).
  - Version chain, all additive: 1.0 (Phase 7) → 1.1 (Phase 9: encoder licences, ablation, deployment, full `weights_sha256`) → 1.2 (Phase 16: held-out block, 16 D-33).
  - `build_model_card(..., *, ablation: dict | None = None, deployment: dict | None = None)`.
  - The card adds:
    - `encoders[]` entries of `{role, encoder_id, encoder_version, display_name, license, license_id, license_requires_acceptance, category, note: "ImageNet-pretrained, not a pathology foundation model"}`;
    - `license_notice: "Non-commercial use only (ConvNeXtV2 weights CC-BY-NC-4.0)"`, required whenever any encoder requires acceptance;
    - in the 07 D-30 `model` block: `variant` (for example "V4"), `architecture: "dual_path_abmil"`, `fusion`, `architecture_description` (for V4: "ConvNeXtV2-T + Swin-T (frozen, ImageNet-22k→1k) → per-patch LN/align 256 + SE channel attention (r=16) → gated ABMIL (256/128, dropout 0.35) → linear head"), and the full `weights_sha256` next to 07's `weights_sha256_prefix` (R-29: Phase 16 matches cards by it);
    - `ablation{run_id, estimate_label, hypotheses[{id, comparison, mean_delta, ci95, p_holm, conclusion_code, wording}], detectable_delta_note}`;
    - `deployment{status: "deployed" | "ablation_member", variant_id, selected_by: "eval_protocol.deployed_variant" (deployed only), eval_protocol_sha256}`;
    - `held_out_test` exactly as in 07 D-30 (`not_yet_evaluated`, `HELD_OUT_NOT_EVALUATED`, `test_access_count: 0`);
    - `honesty_level: "TRAINED-ON-REAL"`.
  - Validation:
    - a dual-path card needs ≥ 2 encoder entries (1 for V1/V2), each with a licence and the note;
    - `deployment.status == "deployed"` requires `selected_by` as above and `variant_id == protocol deployed_variant`;
    - `ablation_member` requires `variant_id` and `ablation.run_id`.
- **D-38: `register_model.py`** keeps the 07 D-31 flags and exit codes. These are currently: 2 synthetic; 3 exists; 7 trained without `--cv-run`/`--refit-run`, or an invalid card (including a weights-sha mismatch); 8 shortcut review.
  - New flags: `--ablation-run DIR` (inside `experiments_runs_dir()`), which reads `stats/comparisons.json` into the card, and `--deployed`.
  - `--deployed` adds **no new exit code**; it reuses the 07 D-05 meanings:
    - a variant other than the protocol's `deployed_variant` exits 2 (protocol);
    - a protocol sha mismatch exits 3 (integrity).
  - **V1–V5 are all registered (R-29)**, so that the frozen set holds only registered checkpoints.
    - Only V4 gets `--deployed`. V1–V3 and V5 get `deployment.status: "ablation_member"`.
    - V0 stays registered and selectable.
    - All six appear in `GET /api/models`, and V4 is the default (D-24).

### K. Sensitivity (FUS-05)
- **D-39: Patient-grouped sensitivity.**
  - `experiments/freeze_cv_split.py` (07 D-13) gains `--grouping patient --purpose sensitivity --primary-split data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json`. It writes `data/splits/tcga_nsclc_luad_lusc/cv_split_patient_v1.json` (+ `.sha256`) from the same full dataset (dev + test rows), the same test ids and the same extraction pins. It goes through 07's `wsi_ai.tasks.cv_freeze.build_frozen_split`, so there is one implementation, and Phase 9 code never calls `make_cv_split` itself (D-43):
    - the config is the explicit R-41 sensitivity config, Phase 5's constant `PATIENT_SENSITIVITY_CV_5X3` = `dataclasses.replace(SITE_CV_5X3, grouping="patient", test_strategy="predefined", fold_columns=None)` (05 D-10), obtained through `CVConfig.from_protocol_cv(protocol["cv"], sensitivity=True)` from the frozen protocol's `cv.sensitivity` block (05 D-36/D-37). Phase 9 never spells the config out. The CLI asserts that it equals `dataclasses.replace(primary.config, grouping="patient", test_strategy="predefined", fold_columns=None)` for the **loaded** primary, so only these three fields can differ from the primary (`n_folds=5`, `n_repeats=3`, `inner_val_fraction=0.15`, `seed=1337` and the tolerances 2 / 0.25 are inherited); drift exits 3;
    - `fold_columns=None` because Phase 6's `fold` column yields site-preserved folds (05 D-11 step 3), which would make sensitivity repeat 0 site-grouped; every repeat is a seeded patient assignment with repeat seeds 1337/1338/1339;
    - one `make_cv_split(full_dataset, PATIENT_SENSITIVITY_CV_5X3)` call inside `build_frozen_split` → 15 folds and one refit split; unit seeds `1337+100·r+k` (05 D-10);
    - `test_strategy="predefined"` selects the same `split == "test"` rows, so `test.slide_ids_sha256` equals the primary's and the TestLock key is shared (D-02(j), D-42);
    - written with Phase 5 `write_cv_split(path, split, dataset, extra={"purpose": "sensitivity", "primary_split_sha256", "cohort_extractions_sha256", "extraction_ids"})` (extensions only through the owner schema's `extra`) and read back with `load_cv_split`; `--verify` byte-compares (05 D-16 canonical bytes);
    - Phase 5 D-14 checks slide/patient disjointness and class coverage; site disjointness between dev folds is deliberately **not** required;
    - the file lists `slide_id`s, and patients only as `patient_key` (R-27).
    - Seeds change from earlier drafts (`2337+r`): the sensitivity split now reuses the protocol seed 1337, so Phase 16's seed-refit seeds 3337/3338 stay outside every split seed (16 D-08).
  - Freeze it first in the real sequence (09-03 task 8). Then fill its sha into the config and commit the config, **before** preflight (D-02(j)), so that the config sha, the run id and `--resume` never change afterwards.
  - `--stage sensitivity` trains V0 and V4 under it with the identical config → `sensitivity/<V>/`.
  - `sensitivity/site_effect.json` (schema `site-effect/1.0`) holds, per variant and scheme, the unit AUROC mean ± SD and the pooled-OOF AUROC per repeat with patient-cluster bootstrap CIs (Phase 5 `stats`, `cluster_key = patient_key`; B from the protocol). It also holds `gap = patient_grouped − site_preserved` (unit mean and pooled), an `interpretation_code` (|gap| ≤ 0.02 → `no_material_gap`; > 0.02 → `patient_grouped_higher`; < −0.02 → `patient_grouped_lower`), both split shas, and the label "descriptive sensitivity analysis; partitions differ; no paired test".

### L. Budget
- **D-40: Budget.** The planned work is 90 CV units (V0–V5), 30 sensitivity units and 5 refits, about 125 trainings. The time is **UNVERIFIED**; Phase 7 pilot G gives a projection (07 D-18: ≈ 126 units × median unit s × 1.5).
  - `--estimate` trains V4 r0f0 as a real, kept unit after the device decision (D-29). It writes `estimate.json`: `{device, cpu_epoch_s, cuda_epoch_s, unit_seconds, units_total, projected_hours}`, an upper bound that costs every unit as V4.
  - If the projection exceeds `budget.max_projected_hours` (36), apply these steps **before any further unit**:
    1. `v0_source: import`;
    2. cut the sensitivity repeats from 3 to 1.

    Both are **run-level overrides**, recorded in `run_manifest.overrides` and `run_manifest.deviations[]`, never config edits.
    - They are excluded from the config sha, so the run id and `--resume` of the run that `--estimate` started stay valid.
    - They are also excluded from the D-02(d) equality.
    - `--resume` re-applies them from run_manifest.
  - If the projection still exceeds 72 h, stop and ask the user.
  - R-11 values and `max_instances_train` are never changed, and there are no cache-format changes: the page cache only. The fp16 cache format and the in-RAM bag cache stay deferred.

### M. Docs and ADRs
- **D-41: Documentation and ADRs.**
  - Update:
    - `docs/ARCHITECTURE.md` (dual-path model; attention.h5/result.json 1.1; prediction data flow; on-disk ablation artifacts);
    - `experiments/README.md` (ablation commands, dev-slide rule);
    - `docs/TODO.md` (FUS items with honesty levels; V6/V7 not implemented);
    - `AGENTS.md` (test counts, `dual_path_abmil` convention);
    - `.planning/REQUIREMENTS.md` traceability.
  - Add three ADRs to `docs/DECISIONS.md`, taking the next free numbers and never ADR-25, which ROADMAP 14-03 reserves:
    - (a) "`dual_path_abmil`: AGDPF-Net adapted to WSI MIL";
    - (b) "Inference pipeline 1.1.0: composite bag key, class contributions, stored logits — the single pipeline-version bump of v1.0";
    - (c) "Table-5 ablation protocol: identical frozen folds, corrected repeated-CV t-test + Holm, labelled paper-style column, refit set of registered checkpoints frozen for Phase 16 by (model_id, weights_sha256), deployment by pre-registration".

### N. Contract reconciliation (2026-09-29; SUMMARY R-41, R-47)
- **D-42: One TestLock key (XR-01).** Every Phase 9 lock read — preflight (D-02(h)), the run-end check (D-03) and `--stage freeze` (D-36) — constructs the lock with Phase 5's `TestLock.from_cv_split_dict(cv_split_dict, root=eval_locks_dir())` (05 D-39), which takes `task_id` and `test.slide_ids_sha256` from the split and recomputes the sha from `test.slide_ids`. That is equivalent to `TestLock(task_id, split.test_set_sha256)`. The read-only CLI is `python -m wsi_ai.evaluation.test_lock status --cv-split <path>` (or `--task-id … --test-set-sha256 …`).
  - `test_set_sha256` = `cv_split_v1.json` `test.slide_ids_sha256` = `splits.test_set_sha256(test.slide_ids)`; the path is `<eval_locks_dir>/<task_id>/<test_set_sha256>.json`.
  - `cv_split_sha256` is recorded as provenance (`run_manifest.inputs`, `training.ablation`, `frozen_set.json`, `comparisons.json`) and is **never** passed to `TestLock` or used in a lock path.
  - Phase 9 only reads the count; it never calls `acquire` (the unlock is Phase 16's).
  - Acceptance: a split whose dev folds or serialisation change while the test ids stay the same gives the same lock path and the same count (`test_lock_key_invariant_to_dev_folds_and_serialisation`).
- **D-43: One split, Phase 5 I/O (XR-02).**
  - The primary split is the output of the single R-41 call `make_cv_split(full_dataset, SITE_CV_5X3)` (Phase 5 constant = `CVConfig(grouping="site", n_folds=5, n_repeats=3, fold_columns=("fold", None, None), inner_val_fraction=0.15, seed=1337, fold_class_balance_tolerance=2, fold_size_tolerance=0.25)`, 05 D-10), made by Phase 7 (07 D-13). Phase 9 **consumes** it through `load_cv_split` and asserts `split.config == SITE_CV_5X3` (exit 3 `split_config_mismatch`).
  - Phase 9 code constructs no `CVConfig` itself (it imports Phase 5's `SITE_CV_5X3` / `PATIENT_SENSITIVITY_CV_5X3`, or maps the protocol with `CVConfig.from_protocol_cv`), never uses the non-existent fields `strategy`, `fold_column` or `inner_fraction`, and makes no `make_cv_split` call of its own. The only new split is the D-39 sensitivity split, built by 07's `build_frozen_split` from `PATIENT_SENSITIVITY_CV_5X3`.
  - All split reads and writes go through Phase 5 `write_cv_split` / `load_cv_split` (05 D-16 canonical bytes `indent=2, sort_keys=True`); no Phase 9 code serialises a split itself.
- **D-44: Pipeline-version hand-off to Phase 14 (XR-07, R-47).**
  - 09-02 keeps its ordering (D-04). Phase 14 owns the enforcement (`409 inference_pipeline_stale`).
  - 09-02 commits `src/ai/tests/fixtures/inference_pipeline_versions.json` (schema `inference-pipeline-cases/1.0`), a stdlib-readable file that both pytest trees can open (the same pattern as R-44's shared case file). Cases:
    - `real_stale_1_0_0`: a completed `result.json` with `pipeline_version: "1.0.0"` and `model_provenance: "trained_on_labeled_data"`. Its `inference_id` is the pre-bump golden id, recorded by 09-02 task 1 **before** the constant changes. Expected Phase 14 outcome: `409 inference_pipeline_stale`;
    - `real_current_1_1_0`: the same inputs after the bump (`pipeline_version: "1.1.0"`, the 1.1.0 id from `compute_inference_id`, the 1.1 keys of D-21). Expected: persisted;
    - `synthetic_1_0_0`: `model_provenance: "synthetic_test_fixture"`, `pipeline_version: "1.0.0"`. Expected: exempt in test mode and watermarked.
  - Every case holds `{case_id, slide_id, inference_id, result, expected_phase14}`. The ids are synthetic (fixed synthetic strings, never a real slide), and the file passes `scan_public_payload` with `forbid_internal_ids=False` (R-28/R-43). Consumers materialise a case under a tmp `<processed>/<slide_id>/inference/<inference_id>/result.json` (R-40).
  - Test `test_pipeline_version_fixture_cases` (09-02) pins the file.
- **D-45: Exit and reason codes (XR-12).** Every Phase 9 CLI uses the 07 D-05 table (R-41). On failure, stderr carries one JSON line `{"error": <reason_code>, "reason", "message"}` (the 05 D-46 shape):

  | Exit | Reason codes |
  |---|---|
  | 2 | `config_invalid`, `protocol_uncommitted`, `run_dir_outside_runs` |
  | 3 | `split_sha_mismatch`, `split_config_mismatch`, `test_set_sha_mismatch`, `pin_sha_mismatch`, `protocol_sha_mismatch`, `amendment_failed`, `frozen_set_mismatch` |
  | 4 | `test_access_refused`, `test_lock_count_nonzero`, `test_id_leaked` |
  | 5 | `gpu_busy` (lease wait timed out, or the headroom check failed) |
  | 6 | `missing_features`, `misaligned_features` |

  - These are the minimum reason codes for Phase 9's own checks; Phase 7 code paths reused here keep their own reason strings under the same exit numbers.
  - Exit 5 never falls back to CPU; exit 6 is deterministic and is never retried as contention. Phase 5's `GPU_BUSY_EXIT_CODE` constant is imported, never redefined.

### Claude's Discretion
- Internal helper names and layout inside `dual_path.py`, `run_ablation.py` and `stats_compare.py`, as long as the public names above are kept. Progress/log format. Whether `stats_compare` also writes CSV copies.
- Implementing V6 `LateFusionDualPathABMIL` (694,564 params; mean of the two branch attentions; `supports_class_contribution=False`; never deployed), only if 09-01 finishes early. It runs in the ablation only if D-40 leaves budget, and it is descriptive.
- An optional OOF channel-gate summary for V4 (`variants/V4/cv/gate_summary.json`, labelled "channel-gate summary, not importance").
- Test-fixture design: reuse Phase 8's synthetic multi-encoder fixture or add `synthetic_encoder_triplet` to `src/ai/tests/conftest.py`. Either way, every tiny encoder in a multi-part test uses `resize_backend="torch"` or `resize_to=None` (D-19).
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
  - `test_signal_only_in_branch_two_is_learned`. Setup:
    - branch dims 16+16, align 8, hidden 16, attention 8;
    - every variant uses the default `input_norm: layernorm`;
    - branch 1 is pure N(0, 1) noise;
    - equal bag sizes (64 instances), so parts can be swapped across bags;
    - 80 train / 40 val bags; seeded CPU training through `train_mil` via the factory, ≤ 20 s.

    **Signal direction.** In 10 % of a positive bag's instances, add **+2 to branch-2 dims 0–3 only**. LayerNorm preserves this direction: after per-instance centring the shift is (+1.5 × 4, −0.5 × 12), with norm ≈ 3.46.
    - A shift added equally to all 16 dims would be removed exactly by LN_b (D-07). LN subtracts each row's mean, and its default affine is weight 1, bias 0.
    - So a constant shift is never used as the signal.

    Assertions:
    - V4 and V3 reach val accuracy ≥ 0.9;
    - V1 on branch 1 stays ≤ 0.7;
    - permuting branch 2 across val bags drops V4 to ≤ 0.7, while permuting branch 1 keeps it ≥ 0.85.
  - `test_constant_shift_signal_is_invisible_under_layernorm`. This pins the invariance. The same fixture, with the signal changed to +2 on **all** 16 branch-2 dims:
    - V4 with `input_norm: layernorm` stays ≤ 0.7;
    - the same data with `input_norm: none` reaches ≥ 0.9, a positive control showing that the fixture itself is learnable.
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
- **Wave:** 1. `depends_on: [05-02, 05-03]` (D-04). It needs no Phase 7/8 code or data and can run in parallel with Phases 6–8.

### 09-02: Multi-encoder inference path (pipeline/worker/API/result.json) + `class_contribution` + single pipeline-version bump
- **Objective:** A dual-path checkpoint predicts end to end with the 1.1 artifacts. `INFERENCE_PIPELINE_VERSION` becomes `1.1.0` exactly once. The deployed model is the UI default.
- **Requirements:** FUS-02 (I,S; R closes in 09-03).
- **Files:**
  - modify `src/ai/wsi_ai/inference/{results,predictor,pipeline}.py`, `src/ai/wsi_ai/workers/analysis_worker.py`, `src/backend/app/schemas/analysis.py`, `src/backend/app/services/analysis_service.py`, `src/frontend/src/services/api.ts`, `src/frontend/src/features/analysis/AnalysisPanel.tsx`, and `src/ai/wsi_ai/visualization/heatmap.py` only if Phase 10's reader has landed (D-17);
  - modify tests: `src/ai/tests/{test_inference,test_worker}.py`, `src/backend/tests/{test_analysis_api,test_multi_encoder_api}.py` (the latter from Phase 8), `src/frontend/src/features/analysis/AnalysisPanel.test.tsx`;
  - create `src/ai/tests/test_inference_results_v11.py`, `experiments/verify_inference.py`, `src/backend/tests/test_phase9_real_tcga.py` (skip-guarded), `src/ai/tests/fixtures/inference_pipeline_versions.json` (D-44).
- **Tasks:**
  1. `results.py` bump, constants, the single-reader rule, `verify_inference_artifacts` (D-17). Update any Phase 5 test that pins a literal single-encoder `inf_` value, **in the same commit**. Before that commit, record the pre-bump golden id and write the `real_stale_1_0_0` and `synthetic_1_0_0` cases of the D-44 fixture; the bump commit adds `real_current_1_1_0`. Verify: golden, pin and fixture tests.
  2. Predictor contributions and stats, plus `validate_parts` replacing `validate_features` (D-18). Verify: unit tests.
  3. Pipeline work (D-19..D-21), verified by the pipeline tests:
     - the per-part loop, with the guard removed;
     - extraction of missing parts only, under the 08 D-20 precondition;
     - the multi-part compatibility check replacing `:148`;
     - the composite id and the v1.1 writes.
  4. Worker spec and return fields (D-22). Verify: worker test.
  5. Backend schema and service (D-23), including removal of the Phase 8 API guard. Its test `test_predict_refuses_multi_encoder_model` is rewritten as `test_predict_multi_encoder_model_submits_one_job`. Verify: API tests with a 1.0.0 and a 1.1.0 result.
     - Guard hand-off, in the same commits as the guard removals: the pipeline guard is Phase 5's (05 D-25); its test `test_inference.py::test_multi_encoder_contract_refused_before_extraction` is deleted or inverted in task 3, superseded by `test_dual_path_end_to_end_mechanics`. Phase 8 D-33 keeps only the API-side 422, removed in task 5.
  6. Frontend (D-24). Verify: vitest, `tsc` and build.
  7. `experiments/verify_inference.py [--processed-dir DIR] --inference-id inf_… [--slide-id slide_…]`: finds the slide dir, calls `verify_inference_artifacts`, prints JSON (absolute resolved paths plus `model_confidence(result)`) and exits 1 on failure. `--processed-dir` defaults from `wsi_ai.runtime.paths` (R-25).
  8. ARCHITECTURE artifact tables and ADR (b).
- **Tests:**
  - `test_inference.py::TestMultiEncoderPipeline`. It uses two synthetic encoders from one extraction, taken from Phase 8's synthetic multi-encoder fixture or built with `make_tiny_encoder(encoder_id=…, resize_backend="torch")` (08-01 keywords). The default `make_tiny_encoder` spec (`conftest.py:91`: PIL resize to 64, no torch backend) would make `extract_features_multi` raise `UnsupportedPreprocessingError`. Tests:
    - `test_dual_path_end_to_end_mechanics` (`encoder_ids`/`feature_cache_ids` length 2, `pipeline_version == "1.1.0"`, `has_class_contribution`, residual ≤ 1e-5);
    - `test_only_missing_parts_extracted` (spy on `extract_features_multi`);
    - `test_parts_from_different_extractions_rejected`;
    - `test_dual_path_prediction_skips_single_part_check`: for a V4 contract, a spy confirms that neither `check_feature_compatibility` nor the old `validate_features` is called directly, and part k is checked against `encoders[k]`;
    - `test_multi_part_with_legacy_pil_spec_is_encoder_unavailable` (D-19 step 3);
    - `test_single_encoder_result_backward_compatible` (`encoder_ids == [encoder_id]`, `bag_feature_key == feature_cache_id`);
    - `test_calibrated_probabilities_use_checkpoint_temperature`:
      - T = 2 → `calibrated_class_probabilities` = softmax(logits/2), with the argmax unchanged and `class_probabilities` raw;
      - `model_confidence(result)` returns `calibrated=True`;
      - the result has no `calibrated` key (R-30);
    - `test_gate_dataset_only_for_channel_attention`;
    - `test_v0_abmil_result_has_class_contribution`.
  - `test_inference_results_v11.py`:
    - `test_pipeline_version_is_final_1_1_0`;
    - `test_inference_id_golden` (a fixed literal for fixed inputs);
    - `test_attention_reader_torch_free` (subprocess; no torch), run on whichever single reader D-17 selects;
    - `test_verify_inference_artifacts_detects_bad_residual`;
    - `test_pipeline_version_fixture_cases` (XR-07 hand-off, D-44): the file has exactly the three cases; `real_stale_1_0_0` has `pipeline_version "1.0.0"`, real provenance and the pre-bump golden id; `real_current_1_1_0` has `"1.1.0"` and an id equal to `compute_inference_id(...)` for the same inputs; both are read by `load_inference_result` and validate against the backend `InferenceResult` (1.0 and 1.1); every case's `expected_phase14` is one of `409 inference_pipeline_stale` / `persist` / `persist_watermarked`; the file passes `scan_public_payload(forbid_internal_ids=False)`.
  - `test_worker.py::test_inference_job_returns_feature_cache_ids`.
  - `test_analysis_api.py`:
    - `test_inference_result_schema_accepts_v1_0_and_v1_1`;
    - `test_models_expose_fusion_variant_and_deployed` (synthetic cards; 07 D-33 `variant`; newest deployed wins);
    - `test_get_inference_fills_feature_ids`;
    - `test_status_carries_feature_ids_for_pending_dual_path_job`;
    - `test_invalid_dual_path_contract_listed_as_invalid` (in `GET /api/models`);
    - extend `test_api_process_does_not_import_torch` (`:178-196`) to list a synthetic dual-path contract and GET a seeded 1.1.0 result, asserting no `torch`/`timm`.
  - `test_multi_encoder_api.py`:
    - `test_predict_multi_encoder_model_submits_one_job` (monkeypatched availability; `feature_ids` in the spec);
    - `test_predict_dual_path_reuses_completed_result`;
    - `test_predict_dual_path_missing_branch_weights_is_encoder_unavailable`.
  - vitest: `shows all encoder ids for a multi-encoder result`, `selects the deployed model by default`, `an explicit model selection overrides the deployed default`.
  - `test_phase9_real_tcga.py::test_real_v4_prediction_on_dev_slide`. It is skipped until 09-03 registers V4, and it follows the D-03 slide rule.
    - Settings point every data directory at tmp (R-40). The read-only real inputs (the dev slide, its manifest and two pinned caches, the registered V4 dir) are linked into the tmp tree, so no file under the real `data/` is written.
    - It asserts:
      - `model_provenance == "trained_on_labeled_data"`, 2 `encoder_ids`, `pipeline_version == "1.1.0"`;
      - `has_class_contribution` and residual ≤ 1e-3;
      - `model_confidence(result)` gives `calibrated=True`; the calibrated probabilities sum to 1 ± 1e-6, with the argmax equal to raw;
      - `GET /api/models` shows V4 `deployed: true` and V1–V3/V5 `deployed: false`.
- **Verification** (from the quoted repo root):
  - `cd src/ai && ../backend/.venv/bin/python -m pytest`
  - `cd src/backend && .venv/bin/python -m pytest`
  - `cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test`
  - `grep -rn 'INFERENCE_PIPELINE_VERSION = ' src/ai/wsi_ai` → exactly one line, `"1.1.0"`
  - `git log --oneline -S 'INFERENCE_PIPELINE_VERSION = "1.1.0"' -- src/ai/wsi_ai/inference/results.py` → one commit
- **Done when:** all suites are green, the synthetic dual-path E2E writes 1.1 artifacts, and a 1.0.0 result still renders through the API.
- **Wave:** 2. `depends_on: [09-01, 05-02, 05-04, 08-02, 07-03]` (D-04). It is code only and is scheduled as soon as 08-02 and 07-03 are merged. **It must merge before Phase 13/14 persist real-model artifacts** (D-04). Phase 14 enforces this with `409 inference_pipeline_stale` and consumes the D-44 fixture (R-47); ROADMAP records 09-02 as the partial-phase gate for real persistence.

### 09-03: `run_ablation.py` + `stats_compare.py` + V0–V5 CV runs + V4 refit/calibrate/register + sensitivity
- **Objective:** Deliver the Table-5 ablation on real features with honest statistics, registered V1–V5 refits, a frozen refit set of registered checkpoints (R-29), a deployed calibrated V4, and the site-effect sensitivity analysis.
- **Requirements:** FUS-03 (L), FUS-04 (L,R), FUS-05 (L); closes FUS-02 R.
- **Files:**
  - create `experiments/run_ablation.py`, `experiments/stats_compare.py`, `experiments/configs/ablation_table5.yaml`, `src/ai/wsi_ai/evaluation/wording.py`, `src/ai/tests/test_evaluation_wording.py`, `src/ai/tests/test_runner_dual_path.py`, `experiments/tests/test_ablation.py`;
  - modify `src/ai/wsi_ai/training/runner.py`, `src/ai/wsi_ai/models/model_card.py`, `src/ai/wsi_ai/evaluation/bias.py` (only if a list of encoders is needed), `src/ai/wsi_ai/evaluation/stats.py` (only for a missing primitive, R-36), `src/ai/tests/test_model_card.py`, `experiments/{register_model,freeze_cv_split,analyze_cv}.py` (and `refit_model.py` only if `run_refit` needs a change), `experiments/README.md`, `docs/{ARCHITECTURE,DECISIONS,TODO}.md`, `AGENTS.md`, `.planning/REQUIREMENTS.md`.
- **Tasks:**
  1. Per-variant contexts over the one Phase 5 runner (D-25; no second runner), plus the `training_meta` merge in 07's wrappers if absent. Verify: runner tests, including the shared-runner test.
  2. `wording.py` (D-33). Verify: wording tests.
  3. Config loader, preflight, guards and exit/reason codes (D-02/D-27/D-28/D-30/D-45), including the (b) split-config check, the (e) gap rule, the (h) TestLock key (D-42), the (j) patient-split check and the trained-only git check. Verify: synthetic exit-code tests.
  4. `--stage cv` (D-29: `run_cv_unit`, one lease per invocation, run-level overrides), `--estimate`, `--dry-run`, resume. Verify: synthetic run.
  5. `--stage analyze` (D-31) and `stats_compare.py` (D-32/D-34). Verify: the field tests.
  6. `freeze_cv_split.py --grouping patient --purpose sensitivity --primary-split …` through 07's `build_frozen_split` and Phase 5 `write_cv_split` / `load_cv_split` (D-39, D-43), and `--stage sensitivity`. Verify: synthetic tests.
  7. `--stage refit` for V1–V5, model card 1.1, `register_model --ablation-run [--deployed]`, and `--stage freeze` → `frozen_set.json` (D-35..D-38). Verify: synthetic tests.
  8. **Real sequence** (the reordering keeps the config sha fixed from preflight on):
     1. freeze the patient split (`freeze_cv_split.py --grouping patient`);
     2. fill `sensitivity.patient_grouped.split_sha256` into `ablation_table5.yaml` and commit it;
     3. preflight;
     4. `--estimate` (device decision; D-40 reductions recorded as run-level overrides, never config edits);
     5. `--stage cv`, overnight and resumable;
     6. `--stage analyze` and `stats_compare --render-report`;
     7. `--stage sensitivity`;
     8. `--stage refit` (V1–V5; 09-02 merged);
     9. user-approved registration of V1–V5, with V4 `--deployed`;
     10. `--stage freeze` → `refit/frozen_set.json` (+ sha);
     11. app check on one dev slide plus `verify_inference.py`, and `test_phase9_real_tcga.py` passing without a skip;
     12. docs, ADRs (a)/(c), traceability.
- **Tests:**
  - `experiments/tests/test_ablation.py`. The fixture is a synthetic sited cohort: 36 patients × 6 balanced sites; three synthetic caches per slide (dims 12/8/8) on one extraction; 3 folds × 2 repeats; 3 epochs; CPU; `synthetic_test_fixture`. Tests:
    - `test_ablation_all_variants_identical_folds_and_seeds`;
    - `test_ablation_never_touches_test_slides` (no test ids and no barcode/UUID pattern in the run dir; lock count 0; OOF rows carry `patient_key`);
    - `test_ablation_resume_skips_completed_units`;
    - `test_ablation_refuses_protocol_sha_mismatch` (exit 3, per 07 D-12);
    - `test_ablation_refuses_split_sha_mismatch` (exit 3);
    - `test_ablation_refuses_patient_split_sha_mismatch` (exit 3; D-02(j));
    - `test_ablation_mixed_extraction_ids_rejected` (exit 6, reason `misaligned_features`; D-30/D-45);
    - `test_ablation_missing_branch_cache_exit_6` (reason `missing_features`);
    - `test_ablation_gpu_busy_exit_5_no_cpu_fallback` (XR-12): with `torch.cuda.is_available` monkeypatched true, `--device cuda` and the lease held by another process (Phase 5 test helper), `--stage cv` exits 5 with stderr `error: gpu_busy`, writes no unit report and never trains on CPU;
    - `test_preflight_reads_lock_by_test_set_sha256` (XR-01): a lock at `<eval_locks>/<task>/<test_set_sha256>.json` with count 1 → exit 4 `test_lock_count_nonzero`; the preflight JSON names that `lock_file_rel`; a decoy file named `<cv_split_sha256>.json` with count 1 is never read, so a zero-count real lock passes;
    - `test_lock_key_invariant_to_dev_folds_and_serialisation` (XR-01 acceptance): two splits with the same test ids but different dev folds, and a copy of one re-serialised with different whitespace, have different `cv_split_sha256` values but the same `test_set_sha256`, the same lock path and the same `access_count()`;
    - `test_freeze_records_test_set_sha256_and_rechecks_lock`: `frozen_set.json.test_set_sha256` == split `test.slide_ids_sha256`; a lock count of 1 at freeze time → exit 4;
    - `test_preflight_split_config_must_equal_r41` (XR-02): a split written by `write_cv_split` whose config differs from `SITE_CV_5X3` (for example `inner_val_fraction=0.2`) → exit 3 `split_config_mismatch`;
    - `test_sensitivity_split_single_phase5_call_and_byte_identical` (XR-02 acceptance): with `make_cv_split` spied, `freeze_cv_split.py --grouping patient --purpose sensitivity` calls it exactly once, with `PATIENT_SENSITIVITY_CV_5X3`, which equals the loaded primary's config except `grouping="patient"`, `test_strategy="predefined"` and `fold_columns=None`; the result has 15 folds (3 × 5), one refit split and unit seeds `1337+100·r+k`; its `test.slide_ids_sha256` equals the primary's; `load_cv_split` → `write_cv_split` reproduces identical bytes, and `--verify` exits 0;
    - `test_no_legacy_cvconfig_fields_or_second_runner` (XR-02/XR-03 guard): Phase 9 sources (`run_ablation.py`, `stats_compare.py`, the `freeze_cv_split.py` sensitivity path) contain no `inner_fraction`, `fold_column=` or bare `strategy=`; `run_ablation.py` imports neither `train_mil` nor `torch.optim`;
    - `test_ablation_dry_run_and_estimate_plan`;
    - `test_ablation_overrides_not_in_config_sha`: the device and D-40 overrides live in run_manifest, the config sha and run id are unchanged, and `--resume` re-applies them;
    - `test_preflight_git_check_enforced_for_trained_provenance`: a tmp git repo with a dirty protocol → FAIL, exit 2;
    - `test_preflight_git_check_skipped_for_synthetic` (records `skipped_synthetic`);
    - `test_stats_compare_required_fields_and_holm` (H1–H3, `p_holm ≥ p_raw`, `estimate_label`, labelled `paper_style`);
    - `test_refit_register_freeze_from_protocol`, with a protocol that says `deployed_variant: V3`:
      - V1–V5 are refit and registered into a tmp models dir (`--allow-synthetic`);
      - `--deployed` is accepted for V3 and refused for V4 (exit 2);
      - the frozen set says V3 and lists V0–V5 as `registry:` refs with matching `weights_sha256`;
      - the V3 contract has 2 encoders + calibration + `training.ablation`;
    - `test_freeze_refuses_unregistered_member_or_sha_mismatch` (exit 3);
    - `test_register_deployed_requires_protocol_variant` (wrong variant → exit 2; protocol sha mismatch → exit 3);
    - `test_sensitivity_site_effect_written`;
    - `test_report_synthetic_banner_and_no_paper_comparison`.
  - `src/ai/tests/test_evaluation_wording.py`: `test_better_requires_significance_and_ci`, `test_no_detectable_difference_wording`, `test_banned_phrases_absent`, `test_descriptive_family_never_better`.
  - `src/ai/tests/test_runner_dual_path.py`: `test_runner_dual_path_dims_from_caches`, `test_runner_contract_roles_and_licences`, `test_variants_share_instance_subsample`, plus:
    - `test_v0_unit_and_v4_variant_share_phase5_runner` (XR-03 acceptance): a synthetic Phase 7 V0 CV unit and a Phase 9 V4 unit both go through `run_cv_unit`, and a spy on Phase 5's `wsi_ai.training.runner.run_training` sees exactly one call each, with `isinstance(ctx, TrainingContext)`. It checks the effective model config in each written contract (`{in_dim: Σ dims, num_classes, **model_overrides}`), `resolve_bags(extraction_ids=)` receiving the pin, per-slide `logits` in the OOF rows, and a per-epoch `lr` in the history;
    - `test_variant_contexts_differ_only_in_overrides`: the per-variant contexts differ from the base only in `architecture`, `selectors`, `encoder_roles` and `model_overrides`, and `model_overrides` never carries `in_dim` or `num_classes`.
  - `test_model_card.py`: `test_dual_path_card_lists_encoders_and_license_notice`, `test_deployment_requires_protocol_variant`, `test_card_1_0_still_valid`.
- **Verification** (from the quoted repo root):
  - `cd experiments && ../src/backend/.venv/bin/python -m pytest tests`
  - `cd src/ai && ../backend/.venv/bin/python -m pytest`
  - `src/backend/.venv/bin/python experiments/freeze_cv_split.py --task-config experiments/configs/tcga_nsclc_luad_lusc.yaml --protocol experiments/configs/eval_protocol.yaml --extractions data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json --grouping patient --purpose sensitivity --primary-split data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json --out data/splits/tcga_nsclc_luad_lusc/cv_split_patient_v1.json`, then the same command with `--verify` (exit 0), then commit the config with the filled `split_sha256`
  - `src/backend/.venv/bin/python -m wsi_ai.evaluation.test_lock status --cv-split data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json` → `access_count: 0` (D-42), before and after the real sequence
  - `src/backend/.venv/bin/python experiments/run_ablation.py --config experiments/configs/ablation_table5.yaml --preflight`, then `--estimate`, then `--stage cv --resume experiments/runs/<run_id>`, then `--stage analyze`, `--stage sensitivity` and `--stage refit` with the same `--resume`
  - `src/backend/.venv/bin/python experiments/stats_compare.py --run-dir experiments/runs/<run_id> --render-report`
  - for each V in V1–V5: `src/backend/.venv/bin/python experiments/register_model.py --checkpoint experiments/runs/<run_id>/refit/<V>/checkpoint/<D-26 id> --models-dir data/models/checkpoints --cv-run experiments/runs/<run_id>/variants/<V> --refit-run experiments/runs/<run_id>/refit/<V> --ablation-run experiments/runs/<run_id>`, adding `--deployed` for V4 only
  - `src/backend/.venv/bin/python experiments/run_ablation.py --config experiments/configs/ablation_table5.yaml --stage freeze --resume experiments/runs/<run_id>`
  - `src/backend/.venv/bin/python experiments/verify_inference.py --processed-dir data/processed --inference-id <inf_id>`
  - `cd src/backend && .venv/bin/python -m pytest tests/test_phase9_real_tcga.py -rs`
- **Done when:**
  - the real run holds `stats/comparisons.json` (`complete: true`), `stats/table5.json`, `variants/V0..V5/cv/summary.json`, `refit/frozen_set.json`, `sensitivity/site_effect.json` and REPORT.md;
  - V1–V5 are registered; the frozen set lists V0–V5 by `(model_id, weights_sha256)`;
  - V4 is registered as deployed with calibration, and the app shows its prediction on a dev slide with both encoder ids;
  - `verify_inference` is ok (residual ≤ 1e-3);
  - the test-access count is still 0 under the `test_set_sha256` key, and `frozen_set.json` carries that key (D-42).
- **Wave:** 3. `depends_on: [09-01, 09-02, 05-01, 05-02, 05-03, 05-04, 07-01, 07-02, 07-03, 08-03]` (D-04). The plan is not split across waves (R-37). Code tasks 1–7 run first, on synthetic fixtures. Real task 8 follows; its steps also wait on the User Actions, and it needs Phase 8 coverage N/N on the dev set (D-02(e)).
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
- `.planning/research/SUMMARY.md`:
  - resolved decisions: R-02 (lease), R-06 (one manifest, pins), R-07 (`dual_path_abmil`, contract 1.1, cross-branch rules), R-08 (single bump), R-10 (site-preserved 5×3, pre-registration, temperature), R-11 (training config), R-23, R-24;
  - cross-phase interfaces (these win over any text here): R-25 (paths), R-26 (lease order), R-27 (`patient_key`), R-28 (leak patterns), R-29 (registered refit set), R-30 (`model_confidence`), R-36 (one statistics implementation), R-37 (per-plan waves), R-40 (test isolation);
  - contract reconciliation (these also win): R-41 (Phase 5 contracts authoritative: TestLock key `test_set_sha256`, the one `make_cv_split` call and the explicit sensitivity config, `CVContext(TrainingContext)`, the 07 D-05 exit codes), R-43 (committed JSON carries no internal ids), R-47 (Phase 14 `pipeline_version` gate). Findings: `.planning/reviews/2026-09-29-cross-phase/findings.json` XR-01, XR-02, XR-03, XR-07, XR-12, and `09-REVIEWS.md`.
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
- `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md` (the owner contracts; R-41): D-10/D-11 (`CVConfig`, `SITE_CV_5X3`, `PATIENT_SENSITIVITY_CV_5X3`, `CVConfig.from_protocol_cv`, `make_cv_split`), D-12 (`test_set_sha256`, `write_cv_split` / `load_cv_split`), D-16 (`cv_split.json` canonical bytes, `test.slide_ids_sha256`), D-22 (shared subsample index), D-30 (`TrainingContext`, `run_training`, the consumer-context rules), D-31 (exit codes), D-37 (protocol `cv.sensitivity`), D-39 (`TestLock`, `TestLock.from_cv_split_dict`, the key contract, the read-only `status` CLI), D-44/D-46 (`gpu_session`, `GPU_BUSY_EXIT_CODE = 5`, stderr JSON), and its "Coordination notes for consumers".
- `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md` (numbering as of 2026-09-29):
  - D-03 (test lock, no split copies in run dirs), D-04 (dev app slide), D-05 (shared exit-code table; 5 = gpu_busy), D-06 (lease order; held for the whole run in prepare), D-07 (reserve replacement before the freeze), D-09 (`cohort_extractions_v1.json`), D-10 (patch definition);
  - D-11/D-12 (protocol v1/v2, the derived `tcga_nsclc_shared_hparams.yaml`), D-13 (frozen split, `extraction_ids`), D-14 (training block);
  - D-15/D-16 (`run_training`, `run_cv_unit`), D-17 (run layout, exit codes), D-19 (OOF schema);
  - D-20/D-21 (metrics, temperature), D-22 (shortcut review), D-24–D-27 (bias modules);
  - D-28 (`run_refit`), D-29 (contract blocks), D-30 (model card), D-31 (register), D-32 (calibrated result keys), D-33 (ModelInfo card fields).
- `.planning/phases/08-dual-path-encoders-cohort-features/08-CONTEXT.md` (numbering as of 2026-09-29):
  - D-07 (`resize_backend`), D-20/D-21 (`extract_features_multi`, fingerprint `9762f2843cec838d`);
  - D-26–D-28 (job spec, worker, error mapping), D-31 (`ModelInfo.encoder_ids`), D-33 (the two predict guards removed here);
  - D-38/D-39 (`--extractions-in`, `verify_cohort_features`, the N/N coverage registry `data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json`); 08-01's `make_tiny_encoder` keywords.
  - Phase 8 shipped the multi-encoder pieces this phase builds on: plan 08-02 (worker, API and guards), 08-07 (`extract_features_multi`) and 08-03 (N/N coverage of the cohort).
- `.planning/phases/10-explainability-screening-output-ui/10-CONTEXT.md` D-02, D-05/D-06 (`load_attention`, the single reader of D-17); `.planning/phases/16-vision-held-out-evaluation/16-CONTEXT.md` D-05 (access-set members, consumes `frozen_set.json`), D-07 (locks under the same `test_set_sha256` that `frozen_set.json` carries).
- Consumers:
  - `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md` reads confidence through `model_confidence()` (R-30);
  - `.planning/phases/14-assistant-service-integration/14-CONTEXT.md` enforces the R-47 `pipeline_version` gate (`409 inference_pipeline_stale`) and consumes the D-44 fixture;
  - `.planning/phases/15-ai-insight-follow-up-q-a-pdf-report-ui/15-CONTEXT.md` uses `pipeline_version`, `encoder_ids` and `feature_cache_ids` for provenance;
  - `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md` uses the deployed V4.

### Project docs
- `docs/DECISIONS.md` ADR-17 (no torch in API), ADR-19 (cache identity), ADR-20 (ABMIL exact chunking), ADR-22 (registry), ADR-23 (splits), ADR-24 (deterministic ids).
- `docs/ARCHITECTURE.md` §Data flows (Phase 3 prediction), §On-disk artifacts; `docs/TODO.md`; `docs/DEV_GUIDE.md`; `experiments/README.md`; `docs/phase3-report.md`.

### Created by earlier phases (must exist before execution)
- **Phase 5:**
  - `.planning/phases/05-*/05-CONTEXT.md`;
  - `build_model`, checkpoint 1.1, `check_features_compatibility`, `bag_feature_key`, multi-part `resolve_bags`;
  - `experiments/configs/{eval_protocol.yaml, train_paper_defaults.yaml}`;
  - `src/ai/wsi_ai/runtime/{gpu_lease,gpu_session,paths}.py`, `wsi_ai.tasks.labels.patient_key`;
  - `wsi_ai.tasks.splits` (`CVConfig`, `SITE_CV_5X3`, `PATIENT_SENSITIVITY_CV_5X3`, `make_cv_split`, `write_cv_split`, `load_cv_split`, `test_set_sha256`) and `wsi_ai.training.runner` (`TrainingContext`, `run_training`);
  - `wsi_ai.evaluation` stats / calibration / uncertainty / test-lock (`TestLock` keyed by `test_set_sha256`, `TestLock.from_cv_split_dict`) / run-manifest.
- **Phase 6:** `experiments/configs/tcga_nsclc_luad_lusc.yaml`; `data/raw/tcga_nsclc/labels/tcga_nsclc_luad_lusc_v1.csv`; `data/raw/tcga_nsclc/qc/slides_qc.csv`; `src/ai/wsi_ai/privacy.py` (R-28).
- **Phase 7:**
  - `data/splits/tcga_nsclc_luad_lusc/{cv_split_v1.json, cohort_extractions_v1.json}` (each with `.sha256`);
  - `experiments/configs/{eval_protocol.yaml (v2), tcga_nsclc_shared_hparams.yaml, tcga_nsclc_v0_cv.yaml}`;
  - `src/ai/wsi_ai/training/runner.py` (`run_training`, `run_cv_unit`, `run_refit`), `src/ai/wsi_ai/evaluation/{cv_analysis,bias,protocol}.py`, `src/ai/wsi_ai/models/model_card.py`, `wsi_ai.inference.results.model_confidence`;
  - `experiments/{run_cv,analyze_cv,freeze_cv_split,refit_model}.py`;
  - `data/models/checkpoints/tcga_nsclc_v0_abmil_resnet50trunc_v1/`.
- **Phase 8:** the new `ENCODER_SPECS` entries; `extract_features_multi`; `src/backend/tests/test_multi_encoder_api.py`; the coverage registry `data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json` (N/N, 08 D-39).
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
- **Test fixtures:**
  - `make_tiny_encoder` (`src/ai/tests/conftest.py:91`, `test_tiny_cnn`) has a spec with `resize_to=64`, `interpolation="bilinear"` and no torch backend. 08-01 adds the `encoder_id=`, `resize_to=` and `resize_backend=` keywords. Multi-part tests must pass `resize_backend="torch"` or `resize_to=None` (D-19).
  - `synthetic_cache` / `synthetic_experiment` and the subprocess `run()` helper (`experiments/tests/test_experiment_scripts.py:32-85`).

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
| Branch rows misaligned (parts from different extractions) | Silently wrong fusion | D-15 cross-branch rule; per-slide identical `extraction_id` across variants (D-30); Phase 8 `--require-existing-manifest` | `test_cross_branch_*`; `run_ablation` exit 6 `misaligned_features` |
| Bump orphans ids already cited by insights or reports | Broken provenance | Bump once in 09-02, scheduled before Phase 13/14 real artifacts (D-04); old results stay readable; Phase 14 refuses stale results with `409 inference_pipeline_stale` (R-47) | Golden-id test; `git log -S` single commit; `test_pipeline_version_fixture_cases` consumed by Phase 14 |
| Lock read under a different key than Phase 16 writes (split-file sha vs test-id sha) | Preflight reads 0 from the wrong file; a re-serialised split opens a second counter | D-42: every read uses `test_set_sha256`; `cv_split_sha256` is provenance only; the key is carried into `frozen_set.json` | `test_preflight_reads_lock_by_test_set_sha256`, `test_lock_key_invariant_to_dev_folds_and_serialisation` |
| A second split construction or runner drifts from Phase 5 | `TypeError` on non-existent fields; different folds or hashes; two training loops | D-43 (consume the one R-41 split; sensitivity via the explicit config and Phase 5 I/O); D-25 (variant overrides only) | `test_sensitivity_split_single_phase5_call_and_byte_identical`, `test_v0_unit_and_v4_variant_share_phase5_runner`, `test_no_legacy_cvconfig_fields_or_second_runner` |
| A later phase bumps the version again (e.g. Phase 10) | Orphans every stored insight | ADR (b) "final for v1.0"; Phase 10 reads optional datasets | `test_pipeline_version_is_final_1_1_0` |
| Compute overrun (~125 trainings, UNVERIFIED) | Phase slips | `--estimate`, resume, D-40 reductions as run-level overrides, stop at > 72 h | `estimate.json`; `run_manifest.overrides` / `deviations[]` |
| Synthetic signal removed by LayerNorm (a constant shift) | The FUS-01 headline test fails for the wrong reason | Signal on branch-2 dims 0–3 only; invariance pinned by a second test | `test_constant_shift_signal_is_invisible_under_layernorm` |
| A frozen-set member is not the registered checkpoint | Phase 16 evaluates a model that nobody serves | R-29: V1–V5 registered; every member referenced by `(model_id, weights_sha256)`; `--stage freeze` verifies | `test_freeze_refuses_unregistered_member_or_sha_mismatch` |
| Noisy inner early stopping (~14 val slides) | Variance, premature stops | Identical for all variants; `best_epoch` and `stopped_early` logged; the corrected CI absorbs it | `summary.json` distributions |
| Protocol drift / HARKing | Invalid claims | Committed Phase 7 protocol sha checked (exit 3; a dirty file exits 2); deployment from the protocol only; H2 rule stated | `test_ablation_refuses_protocol_sha_mismatch`, `test_register_deployed_requires_protocol_variant` |
| Test leakage via the runner or app checks | Biased Phase 16 | Dev-only filtering, run-dir id scan, lock count printed; app checks on dev slides only | Exit 4; `test_ids_absent`; lock = 0 |
| V4 no better than, or worse than, V0 | "Deployed" is not the best model | Pre-registered; honest wording in the card and REPORT; V0 stays registered and selectable | `comparisons.json` H3 |
| T transferred from CV models to the refit | Miscalibration | Documented approximation; cross-fitted after-T values; test calibration in Phase 16 | `temperature.json` `transfer_note` |
| CC-BY-NC propagates to V1/V3/V4/V5 | Licence breach if reused | `license_notice` in the card, REPORT and API; Q-C | `test_dual_path_card_lists_encoders_and_license_notice` |
| Contribution residual grows at 30k patches | False identity failure | fp32 compute, float64 residual, tolerance 1e-3 with the value recorded | `verify_inference_artifacts` |
| Fused-bag I/O-bound epochs (≈ 61 MB/bag) | Slow runs | Page cache; measured by `--estimate`; no format change (deferred) | `unit_seconds` |
| Phase 5/7/8 names differ from those assumed | Planner friction | Semantics fixed here; adapt to landed names; `interfaces` list | Planner reads the 05/07/08 SUMMARY files |
| GPU contention with Ollama or the app, or a CUDA context resident without the lease | OOM, `gpu_busy`, an overnight stall | One lease per invocation, taken before CUDA init (R-26) and held until exit; unload + VRAM pre-check; exit 5 `gpu_busy`, distinct from exit 6 missing features (D-45); never a CPU fallback | `test_ablation_gpu_busy_exit_5_no_cpu_fallback`; exit code; `run_manifest.lease` |
| Two registered models claim `deployed` | Wrong UI default | Newest `created_at` wins; register refuses a non-protocol variant | `test_models_expose_fusion_variant_and_deployed` |
</risks>

<user_actions>
## User Actions & Approvals
1. **Protocol confirmation** (blocks 09-03 real runs). The Phase 7 frozen `eval_protocol.yaml` is used unchanged: `deployed_variant: V4`, H1–H3, α 0.05 with Holm, primary metric CV ROC-AUC, B = 10,000. *Default:* use it as frozen. Any change needs a new `protocol_version` and a DECISIONS entry before any V1–V5 unit.
2. **Approve the compute.**
   - Sequence: `--estimate`, then the overnight, resumable `cv` → `analyze` → `sensitivity` → `refit` runs. The total is UNVERIFIED and is projected by `--estimate`.
   - During the runs: Ollama models unloaded, no app GPU jobs, laptop on AC power.
   - *Default:* the D-40 reductions apply automatically above 36 h, as run-level overrides; above 72 h the run pauses for a decision.
3. **Approve registration** of the five refits V1–V5 (the D-26 ids) into `data/models/checkpoints`, with `--deployed` on `tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1` only (R-29).
   - This is non-overwriting and blocks FUS-04 R, FUS-02 R and `--stage freeze`.
   - All five become selectable in the app; V4 is the default.
   - If the shortcut review triggers (mean AUROC > 0.95), decide whether to register with a note.
   - *Default:* pause and report.
4. **Q-C, inherited from Phase 8:** confirm non-commercial use. V1, V3, V4 and V5 inherit CC-BY-NC-4.0. *Default:* yes (course project).
5. **App check** on one development slide (07 D-04 rule). No predictions on test-institution slides until Phase 16.
6. No installs, downloads or `.env.example` changes: timm and the weights come from Phase 8, the cohort from Phase 6, and there are no new `WSI_*` keys.
</user_actions>

<exit_checklist>
## Exit Checklist
- **FUS-01 (I,S):** `src/ai/tests/test_dual_path.py` passes, including:
  - `test_param_counts_match_spec[*]`;
  - `test_chunked_equals_unchunked[*]`;
  - `test_signal_only_in_branch_two_is_learned` (signal on a LayerNorm-preserved direction) and `test_constant_shift_signal_is_invisible_under_layernorm`;
  - `test_class_contribution_sums_to_logits[*]`;
  - `test_cross_branch_parts_from_different_extractions_rejected`;
  - `test_dual_path_validation_is_torch_free`.

  V6/V7 are marked "not implemented (optional)" in `docs/TODO.md`, or V6 is tested.
- **FUS-02 (I,S,R):**
  - `TestMultiEncoderPipeline`, `test_inference_results_v11.py`, and the backend/vitest tests above are green;
  - `grep` shows a single `INFERENCE_PIPELINE_VERSION = "1.1.0"`, and `git log -S` shows one commit;
  - R: `test_phase9_real_tcga.py::test_real_v4_prediction_on_dev_slide` passes without a skip;
  - R: `verify_inference.py` reports `has_class_contribution: true`, residual ≤ 1e-3, rows == manifest `patch_count`, and `model_confidence` calibrated;
  - the AnalysisPanel shows both encoder ids.
- **FUS-03 (L):**
  - `experiments/runs/<ablation>/stats/comparisons.json` has `complete: true` and holds H1–H3 with `mean_delta`, corrected `ci95`, `p_raw`, `p_holm`, `d_z`, W/T/L and a labelled `paper_style`;
  - `stats/table5.json` covers V0–V5 × 15 units on one `cv_split_sha256`;
  - REPORT.md uses the `wording.py` output, says "model-selection estimate" and "test accessed 0 times", and includes `v0_reproducibility`.
- **FUS-04 (L,R):**
  - V1–V5 are registered, and V0 is not refit (R-29);
  - `refit/frozen_set.json` (+ sha) lists V0–V5 as `registry:` refs by `(model_id, weights_sha256)`: V0 from Phase 7, V1–V5 from this phase. `deployed_variant` is taken from the protocol;
  - the V4 `checkpoint.json` is 1.1 with 2 `encoders[]`, `calibration` and `training.ablation`;
  - the V4 `model_card.json` lists both encoders with their licences, the label "ImageNet-pretrained, not a pathology foundation model", the non-commercial notice, "Held-out test: not yet evaluated", the ablation wording, the full `weights_sha256` and `deployment.status: deployed`;
  - `GET /api/models` shows V4 `deployed: true` and V1–V3/V5 `deployed: false`.
- **FUS-05 (L):** `sensitivity/site_effect.json` holds V0 and V4 under both schemes with gaps, CIs and the descriptive label, and it is summarised in REPORT.md. `cv_split_patient_v1.json` was written by `write_cv_split` from the explicit R-41 sensitivity config, `--verify` exits 0, and its `test.slide_ids_sha256` equals the primary's.
- **Contract reconciliation (R-41, R-47):**
  - XR-01: `test_preflight_reads_lock_by_test_set_sha256`, `test_lock_key_invariant_to_dev_folds_and_serialisation` and `test_freeze_records_test_set_sha256_and_rechecks_lock` pass; `run_manifest.test_lock` and `frozen_set.json` carry `test_set_sha256` equal to the split's `test.slide_ids_sha256`; no Phase 9 code passes `cv_split_sha256` to `TestLock` or into a lock path; the real `test_lock status` shows count 0.
  - XR-02: `test_sensitivity_split_single_phase5_call_and_byte_identical` (one call, 15 folds, one refit split, seed rule, a single test hash, byte-identical `--verify`), `test_preflight_split_config_must_equal_r41` and `test_no_legacy_cvconfig_fields_or_second_runner` pass.
  - XR-03: `test_v0_unit_and_v4_variant_share_phase5_runner` and `test_variant_contexts_differ_only_in_overrides` pass (effective model parameters, extraction pins, logits and lr history, all from the one Phase 5 runner).
  - XR-07: 09-02 merged before any real persistence; `test_pipeline_version_fixture_cases` passes, and `src/ai/tests/fixtures/inference_pipeline_versions.json` (with the 1.0.0 real-provenance case) is committed for Phase 14's R-47 test.
  - XR-12: `test_ablation_gpu_busy_exit_5_no_cpu_fallback`, `test_ablation_missing_branch_cache_exit_6` and `test_ablation_mixed_extraction_ids_rejected` pass: exit 5 `gpu_busy` and exit 6 `missing_features` / `misaligned_features`, with distinct reason codes and no CPU fallback.
- **Suites:** wsi_ai, backend, experiments, vitest and Playwright are green. New counts must be at least the post-Phase-8 counts plus ≥ 48 wsi_ai, ≥ 7 backend, ≥ 23 experiments and ≥ 3 vitest tests (the v0.3 baseline was 207 / 88 / 4 / 16 / 1). The reconciliation adds 3 wsi_ai tests (the fixture test and two runner tests) and 7 experiments tests to the earlier minimums of 45 and 16. The backend minimum is met by 8 planned net-new tests: 5 in `test_analysis_api.py`, 2 new in `test_multi_encoder_api.py` (the third there is a rewrite), and 1 real. The exact numbers go into `AGENTS.md`.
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
- **Phase 14:** priority-aware lease yielding in training CLIs at unit boundaries. This needs each unit in a fresh subprocess, because Phase 9 holds one lease per invocation (D-29).
- **Phase 18 / v2:** an fp16 feature-cache format or an in-RAM per-fold bag cache, only if measured I/O dominates.
- **v2 or optional:**
  - V6 late fusion, if not done at discretion; V7 Swin 2×2 (needs the unregistered `swin_tiny_in22k_imagenet_avg2x2` spec); F-a/F-b/F-c fusion variants;
  - extra V4 init seeds; the grad-accumulation-16 sensitivity run; paired DeLong on pooled OOF; risk–coverage;
  - pathology foundation encoders (V2-01), CPTAC (V2-02), a 300-patient cohort (V2-03), a patient-level unit (V2-10).
</deferred>

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Context gathered: 2026-09-28 (revised 2026-09-29 after the adversarial review and SUMMARY R-25..R-40; reconciled 2026-09-29 with the cross-phase review XR-01/02/03/07/12 and SUMMARY R-41, R-47)*
