# Phase 16: Vision held-out evaluation - Context

**Gathered:** 2026-09-28
**Status:** Ready for planning
**Milestone:** v1.0 ClinicGraphRAG-WSI · **Requirements:** EVV-01, EVV-02, EVV-03 · **Honesty target:** EVV-01/02/03 = L. Every number is labelled "held-out estimate (site-disjoint test, evaluated once)" and the run is TRAINED-ON-REAL. All new code is I+S on synthetic fixtures, and the UI display of the card is R. · **Depends on:** Phase 9 per ROADMAP: `refit/frozen_set.json`, fold checkpoints, `cv/summary.json`, `stats/comparisons.json`, registered V4, `wording.py`. Via the Track-A order 9 → 10 → 16 it also consumes Phase 10: the XAI-06 attention-check code, the ModelCard UI, `GET /api/models/{id}/card` and i18n. Transitively it consumes Phase 5 (test lock, run manifest, statistics, factory, multi-part bags, `GpuLease`), Phase 6 (labels, QC), Phase 7 (`cv_split_v1.json`, `model_card.py`, `bias.py`, registered V0, cohort extractions) and Phase 8 (test-slide ConvNeXtV2/Swin caches).

<domain>
## Phase Boundary

**Delivers:**
1. **Frozen access set.** A frozen, hashed **test access set** covering every checkpoint that will ever touch a test slide: the V0–V5 refits, the registered models (deployed V4 and the Phase 7 V0), the auxiliary V0/V4 fold models, two V4 seed refits and the derived randomisation recipes.
2. **One unlock.** A **single unlock** of the site-disjoint test (≈30 patients, 5 institutions) through the Phase 5 lock. After it, `test_access_count == 1`.
3. **Test-set scoring.**
   - `experiments/evaluate_test.py` and the torch-free `wsi_ai.evaluation.heldout` score every member through the same `MILPredictor` path the app uses.
   - EVV-01 outputs: accuracy, balanced accuracy, macro-F1, ROC-AUC, per-class PR-AUC, Brier/NLL/ECE before and after the checkpoint T, patient-cluster bootstrap CIs, Wilson intervals, institution/scanner/magnification/compression strata, descriptive McNemar and paired ΔAUC, and CV-vs-test.
4. **EVV-02 attention checks on the test set:** model randomisation (Spearman), a deletion curve against random removal with CIs, fold and seed stability, and a channel-gate summary, each with the "attention is not explanation" caveat.
5. **EVV-03 report and card.**
   - A JSON-generated `REPORT.md` compares honestly with paper Tables 3–5; a committed aggregate copy goes to `docs/vision-heldout-report.md`.
   - The registered models get an atomically updated `model_card.json` with a held-out block (schema `model-card/1.1`).
   - The API and UI (AnalysisPanel line and ModelCard) show the held-out metrics.

**Explicitly NOT in this phase:**
- Any re-selection, re-tuning, re-calibration (T is never fitted on the test) or re-registration driven by test results. The deployed variant stays the pre-registered V4.
- Any new CV or ablation training. The only training is the two auxiliary V4 seed refits on the development set, for seed stability.
- Confirmatory variant comparisons. These stay the Phase 9 CV statistics; the test comparisons are descriptive.
- `INFERENCE_PIPELINE_VERSION` changes (final at 1.1.0, Phase 9, R-08), new job kinds, new routes, new `WSI_*` settings.
- Heatmap/gallery UI and the attention-check *implementations* at I+S → **Phase 10** (XAI-06). Phase 16 runs them on the test set, and only adds them if they are missing.
- RAG, safety and systems evaluation, and the RAG gold-set test unlock → **Phase 17**. The final Vietnamese report and demo → **Phase 18** (it consumes `docs/vision-heldout-report.md`).
- CPTAC external test, a 300-patient cohort, pathology encoders → **v2** (V2-01..03).
</domain>

<decisions>
## Implementation Decisions

### A. Honesty, the single-unlock rule and test identity
- **D-01 Labels.**
  - Every Phase 16 number carries `LABEL_HELD_OUT = "held-out estimate (site-disjoint test, n = {n_patients} patients / {n_institutions} institutions, evaluated once)"`.
  - Re-shown CV numbers keep `"model-selection estimate (site-preserved 5×3 CV)"`.
  - The `run_manifest.honesty_level` is `TRAINED-ON-REAL`. A synthetic run is `SYNTHETIC-TESTED`: its REPORT starts with `SYNTHETIC FIXTURE — pipeline check only, not performance` and never uses "held-out estimate".
  - The constants live in the Phase 9 module `src/ai/wsi_ai/evaluation/wording.py`; add them there if they are absent (R-23, EVALUATION §8 honest reporting 1–3).
- **D-02 No decisions after the unlock (R-10, EVALUATION §3.3).**
  - The deployed variant = `eval_protocol.deployed_variant` (V4), independent of test results. There is no threshold choice, no T fit and no hyper-parameter change on the test.
  - Any post-unlock model change can be evaluated only via `--new-test-access --reason "…"`. It is then reported as access #2 in every report and card, and it goes into a **new** run directory. Access-1 outputs are never overwritten.
- **D-03 Test identity** (exit 3 on any mismatch):
  - test slide ids = `data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json` → `test.slide_ids` (Phase 7 D-12);
  - that file's sha256 must equal its `.sha256` sidecar, `frozen_set.json.cv_split_sha256` (Phase 9 D-24) and the plan pin (D-10);
  - label CSV rows with `split == "test"` (loaded only through `load_labeled_dataset`; labels come only from GDC metadata) must equal the same set;
  - the test `site_id`s must be disjoint from every development site (re-asserted);
  - `n_patients == n_slides` (one DX slide per patient, DATASET §7.1) is asserted. If that ever fails, the metrics use the patient-mean of slide probabilities, labelled secondary.
- **D-04 Prior-peek disclosure.**
  - Preflight scans `data/processed/<test_slide_id>/inference/inf_*/result.json` via `list_inference_results` (`results.py:51`) for results with `model_provenance == "trained_on_labeled_data"`. Phase 7 D-04 forbade these until Phase 16.
  - Every hit goes to `run_manifest.prior_test_inferences = [{inference_id, model_id, created_at}]` and to a REPORT "Disclosure" section. This does not block the run: it cannot be undone, but it must be reported.

### B. Test access set and lock
- **D-05 Members** (all must be `trained_on_labeled_data`; a synthetic member in real mode → exit 4). Each member goes through `read_contract` and then a full `load_checkpoint` (SHA verified, `checkpoint.py:263-290`) at freeze time.

  | member_id | Source | Use |
  |---|---|---|
  | `refit:V0` … `refit:V5` | `<ablation_run>/refit/<V>/checkpoint/<model_id>/` listed in `refit/frozen_set.json` (Phase 9 D-24) | primary metrics, comparisons |
  | `registered:<model_id>` | every trained model in `data/models/checkpoints` at freeze time (expected: `tcga_nsclc_dual_path_abmil_v4_v1`, `tcga_nsclc_v0_abmil_resnet50trunc_v1`) | card update |
  | `fold:V0:r{r}f{k}`, `fold:V4:r{r}f{k}` (r∈0..2, k∈0..4) | exactly one `checkpoint.json` under `<ablation_run>/cv/<V>/fold_{k}_rep_{r}/checkpoint/*/` (Phase 7 D-14 keeps fold checkpoints) | stability, auxiliary metrics |
  | `seed:V4:1338`, `seed:V4:1339` | D-08 | seed stability |
  | derived `rand:<parent>:<level>:<seed>` | recipe only (D-22) | randomisation check |

  - A registered model whose `weights_sha256` equals a refit member becomes an `aliases[]` entry of that member, not a new member.
  - The deployed `tcga_nsclc_dual_path_abmil_v4_v1` **must** alias `refit:V4` (exit 3 otherwise).
  - `deployed_member_id = "refit:V4"`.
- **D-06 Access set file** `test/test_access_set.json`, schema `heldout-access-set/1.0`:
  - fields `{task_id, cv_split_sha256, test_slide_ids_sha256, eval_protocol_sha256, plan_sha256, ablation_run_id, frozen_set_sha256, deployed_member_id, members:[{member_id, role, variant_id, model_id, weights_sha256, contract_sha256, aliases, deployed}], derived:[{recipe_id, parent_member_id, level, seed}], created_at}`;
  - `test_slide_ids_sha256` is the sha256 of the sorted ids joined with `\n`;
  - `subject_sha256` = sha256 of the canonical JSON (`sort_keys=True, separators=(",",":")`) without `created_at`;
  - written once; `freeze` refuses to overwrite it.
- **D-07 Lock** (Phase 5 EVL-02; function names per 05-PLAN, UNVERIFIED; the semantics are fixed here).
  - Lock file: `data/eval_locks/tcga_nsclc_luad_lusc/<cv_split_sha256>.json` (EVALUATION §3.3).
  - `acquire(subject)`:
    - the first real access requires `--confirm-unlock`, else exit 4;
    - the same `subject_sha256` is idempotent (count unchanged, `is_new: false`);
    - a different subject is refused (exit 4) unless `--new-test-access --reason TEXT` is given, which increments the count and records the reason.
  - If the Phase 5 API only takes `(checkpoint_shas, protocol_sha)`, pass the sorted member shas plus the recipe ids, and `sha256(eval_protocol_sha256 ‖ plan_sha256)`.
  - Phase 16 never edits or deletes the lock.
  - Record: `test/test_access.json = {access_index, test_access_count, subject_sha256, is_new, acquired_at, reason, lock_file_rel: "data/eval_locks/…", lock_file_sha256_after}`. It never holds an absolute path.
- **D-08 Seed refits** (`--stage seed-refits`, before the freeze, dev-only).
  - Trains V4 with seeds 1338 and 1339 on `cv_split_v1.json.refit` (same config, shared lr, inner split, `test_policy: locked` → `TestAccessRefused` guard).
  - Uses the Phase 9 refit unit function behind `run_ablation.py --stage refit`. It gains a `seed: int = 1337` parameter if absent; the default behaviour is unchanged and pinned by a test.
  - The device follows the Phase 9 run manifest; cuda runs hold `GpuLease`.
  - Output: `<run>/aux/seed_refits/V4_seed{s}/checkpoint/tcga_nsclc_ablation_V4_seed{s}/`. The calibration block is copied from `refit:V4` with the note `"copied from V4 refit; auxiliary"`. These checkpoints are never registered.
  - Budget: if 2 × the Phase 9 V4 refit seconds exceeds `seed_refits.max_hours` (3.0), skip the seed refits and log `deviations[]: "seed stability not run; fold stability only"`.
- **D-09 Stage order:** `preflight → seed-refits → freeze → run (unlock) → attention`. `run` refuses without a frozen set (exit 2), and `freeze` refuses on a missing or invalid member (exit 3 or 4).

### C. Frozen evaluation plan
- **D-10 `experiments/configs/heldout_eval.yaml`.**
  - The file must be git-tracked and clean (`git ls-files` + `git status --porcelain`), else exit 3. Its sha256 goes into the subject.
  - It is separate from `eval_protocol.yaml`, whose sha is pinned by Phases 7/9 and never edited (same pattern as Phase 17 D-09).
  - Paths are relative to the file (`train_mil.py:55` `_resolve` convention).

  ```yaml
  plan_version: 1
  kind: vision_heldout
  task_id: tcga_nsclc_luad_lusc
  task_config: tcga_nsclc_luad_lusc.yaml
  eval_protocol: eval_protocol.yaml
  eval_protocol_sha256: "<pin>"
  cv_split: ../../data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json
  cv_split_sha256: "<pin>"
  cohort_extractions: ../../data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json
  qc_csv: ../../data/raw/tcga_nsclc/qc/slides_qc.csv
  data_dir: ../../data/raw
  processed_dir: ../../data/processed
  models_dir: ../../data/models/checkpoints
  encoder_weights_dir: ../../data/models/encoders
  lock_dir: ../../data/eval_locks
  output_dir: ../runs
  ablation_run: ../runs/<phase9 ablation run_id>
  ablation_frozen_set_sha256: "<pin>"
  members:
    refit_variants: [V0, V1, V2, V3, V4, V5]
    deployed_model_id: tcga_nsclc_dual_path_abmil_v4_v1
    registered: auto
    fold_models: {variants: [V0, V4], repeats: [0, 1, 2], folds: [0, 1, 2, 3, 4]}
    seed_refits: {enabled: true, variant: V4, seeds: [1338, 1339], max_hours: 3.0}
  inference: {device: cpu, instance_chunk_size: 16384, parity_tolerance_logit: 1.0e-3}
  metrics:
    positive_class_for_auc: LUSC
    decision_rule: argmax
    bootstrap: {B: 10000, seed: 1337, ci: percentile, stratify_by: class, cluster_by: patient_id, bca_secondary: [roc_auc]}
    wilson_alpha: 0.05
    ece_bins: {equal_mass: 5, equal_width: 10}
  calibration: {temperature_source: checkpoint, fit_on_test: false}
  strata: [site_id, scanner_id, magnification_class, compression]
  comparisons:
    family: descriptive
    tests: [paired_delta_auc_bootstrap, mcnemar_exact]
    pairs:
      - {id: T-H1, a: V4, b: V3}
      - {id: T-H2, a: V3, b: from_phase9_H2}
      - {id: T-H3, a: V4, b: V0}
      - {id: T-D1, a: V1, b: V2}
      - {id: T-D2, a: V5, b: V4}
  attention:
    variants: [V0, V4]
    randomisation: {levels: [attention_head, encoder_and_head], seeds: [1337, 1338, 1339, 1340, 1341], flag_median_abs_rho_ge: 0.5, flag_level: encoder_and_head}
    deletion: {q_percent: [1, 5, 10, 20], random_draws: 20, seed: 1337, score: predicted_class_probability_raw}
    stability: {fold: true, seed: true, topk_fraction: 0.10}
    channel_gate_summary: true
  shortcut_review_trigger: {test_roc_auc_gt: 0.95}
  report: {publish_path: ../../docs/vision-heldout-report.md}
  ```

  `from_phase9_H2` is resolved from `<ablation_run>/stats/comparisons.json` (id H2, field `b`). It is never re-chosen on the test.

### D. Prediction path (one implementation)
- **D-11 Bags.**
  - For each (member, test slide), parts are resolved per the member contract's `encoders[]` through Phase 5's multi-part `resolve_bags`. Parts are grouped by `extraction_id` and concatenated in contract order. The `extraction_id` must equal the slide's entry in `cohort_extractions_v1.json` (Phase 7 D-09).
  - `check_features_compatibility(contract, manifests)` (CTR-04) runs, and the **full bag** is used, with no subsampling. Subsampling happens only in training (`bag_dataset.py:161-164`).
  - A missing part → exit 5; slides are never skipped. Every member is scored on the identical slide set (asserted).
  - Preflight also runs the Phase 8 coverage check (`prepare_features.py --verify-only`, restricted to test slides) for all three encoders.
- **D-12 Predictor.**
  - New torch module `src/ai/wsi_ai/inference/batch_predict.py`: `predict_member(checkpoint_dir: Path, slide_ids: list[str], *, processed_dir, dataset, extractions, device, instance_chunk_size=16384, return_attention=True) -> list[MemberPrediction]`.
  - It builds `MILPredictor(contract, model, device, instance_chunk_size)` (`predictor.py:39-50`) from `load_checkpoint` (factory after Phase 5) and calls `predict` (`:71-90`, Phase 9 `return_contributions=False`). This is the same class and chunk size as the app (`pipeline.py:145-151`).
  - `trainer.evaluate_bags` (`trainer.py:190-226`) is **not** used: it runs the unchunked forward and is not the app path.
  - The default device is `cpu`, which keeps the GPU free and needs no lease. With `--device cuda` the order is `GpuLease` → Ollama unload → `mem_get_info` check, and failure → exit 75 `gpu_busy`, never a silent CPU fallback (R-02).
  - The run records `torch.get_num_threads()`.
- **D-13 Parity gate (preflight; it blocks the unlock).**
  - For the deployed member, compare `predict_member` against the stored app `result.json.class_logits` (Phase 9 D-15) on dev slides that already hold a completed result for `tcga_nsclc_dual_path_abmil_v4_v1` (from Phase 9 `verify_inference.py`).
  - If there is none, run `run_slide_inference` in-process on the first dev slide by sorted `slide_id` (the Phase 7 D-04 rule; a dev slide only).
  - `max |Δlogit| ≤ parity_tolerance_logit` (1e-3), otherwise exit 3. `parity.json = {slide_id, inference_id, max_abs_logit_diff, tolerance, device_eval, device_app}`.
- **D-14 Outputs.**
  - `test/predictions.jsonl`, schema `heldout-prediction/1.0`, one line per (member, slide): `{member_id, variant_id, model_id, weights_sha256_prefix, slide_id, patient_id, site_id, true_index, true_label, logits:[z_LUAD,z_LUSC], probabilities:{…}, temperature|null, calibrated_probabilities|null, predicted_label, patch_count, bag_feature_key}`.
  - `test/attention.h5`: dataset `/<member_key>/<slide_id>` float32 `[N]` (row i = manifest row i), attrs `patch_count` and `extraction_id`; `member_key` = member_id with `:` → `__`.
  - Neither file holds a slide_ref, barcode, file name or absolute path (asserted).

### E. Metrics, uncertainty, calibration (EVV-01)
- **D-15 `src/ai/wsi_ai/evaluation/heldout.py`** (torch-free, NumPy/SciPy). It wraps Phase 5 `wsi_ai.evaluation.{metrics, calibration, uncertainty, stats}` (names per 05-PLAN) and the existing `classification_metrics`/`binary_auroc` (`metrics.py:22`, `:97`).
  - `load_predictions(path) -> list[dict]`.
  - `bootstrap_indices(patient_ids, labels, *, B, seed) -> np.ndarray[B, n]`: patient-cluster, class-stratified. It is generated once from sorted patient ids and shared by every member, so comparisons are paired.
  - `heldout_metrics(preds, class_names, *, indices, wilson_alpha, ece_bins, temperature) -> dict`.
  - `calibration_on_test(preds, temperature, *, ece_bins, indices) -> dict`.
  - `paired_comparison(preds_a, preds_b, *, indices) -> dict`.
  - `cv_vs_test(cv_summary_variant, test_metrics_variant) -> dict`.
  - `held_out_card_block(member_metrics, calibration, attention_summary, access, n) -> dict`.
- **D-16 Metric set per primary member** (refits plus distinct registered members):
  - `roc_auc` (LUSC positive; binary AUC is symmetric, EVALUATION §3.4), `balanced_accuracy`, `accuracy`, `macro_f1`, per-class precision/recall/F1 and the confusion matrix (from `classification_metrics`);
  - `pr_auc.{LUAD,LUSC}` (step-wise AP) with `prevalence`;
  - `brier`, `nll`, `ece_em5`, `ece_ew10`.

  Each value is `{value, ci95, ci_method: "patient-cluster stratified bootstrap, B=10000, percentile", n_patients, n_slides, undefined_resamples, reason}`. `accuracy` and each class recall add `wilson95`. BCa (`scipy.stats.bootstrap`) is reported for the deployed `roc_auc` only, labelled "secondary; unstable at n≈30". Undefined values → `null` + reason (the existing convention). Auxiliary (fold/seed) members get only `roc_auc`/`accuracy` in `aux_metrics.json`, labelled "auxiliary model; not an estimate of any deployed model".
- **D-17 Calibration on the test** (EVALUATION §3.6).
  - T = the member checkpoint's `calibration.temperature`, whatever its `method` string (Phase 7 D-27 / Phase 9 D-10). After-T = `softmax(logits / T)`.
  - `heldout.py` imports no fit function; a test monkeypatches `fit_temperature` to raise. A missing T → after-T `null` with the reason "no temperature in checkpoint".
  - `calibration.json`: per member, before/after `{brier, nll, ece_em5, ece_ew10}` with CIs, plus reliability bins `{count, mean_confidence, accuracy}` before/after.
  - Text: "Brier is the headline; ECE at n≈30 is noisy and biased upward".
  - Argmax is unchanged by T > 0 (asserted).
- **D-18 Selective prediction (conditional).** Only if the deployed model card defines `confidence_bands` chosen on OOF (Phase 7/10): report per-band coverage and accuracy-when-covered (Wilson) on the test, descriptive. Otherwise `selective_prediction: null` with the reason "no bands defined". No threshold is chosen on the test.

### F. Strata, comparisons, CV vs test
- **D-19 Strata** (`strata.json`).
  - Uses Phase 7 `wsi_ai.evaluation.bias.load_acquisition_metadata(qc_csv, dataset)` and `stratified_metrics`. The Phase 6 column names are UNVERIFIED; the adapter owns the mapping.
  - Strata: `site_id`, `scanner_id`, `magnification_class`, `compression`, for every primary member (REPORT shows V4 and V0).
  - Each level reports n, class counts, accuracy + Wilson, Brier, and AUC only if both classes are present (else `null` with "single-class stratum").
  - Labelled "descriptive; too small for inference". A single-level stratum (for example the 40×-only `X_MAG20` policy) is reported as such.
- **D-20 Comparisons** (`comparisons.json`, descriptive only, `multiplicity: "none — descriptive"`).
  - Pairs as in D-10; `T-R1` (registered V0 vs `refit:V0`) is added when the two are distinct members.
  - Per pair: `delta_auc` with a paired bootstrap CI over the shared indices, `delta_accuracy`, `delta_balanced_accuracy`, and exact McNemar `{b, c, n_discordant, p_exact}` (Phase 5 `mcnemar_exact`), plus `min_discordant_one_direction_for_p05: 6` (EVALUATION §3.8).
  - `wording` comes from a new `wording.descriptive_comparison_wording(a, b, metric, delta, ci95) -> {"code": "descriptive", "text": "Descriptive test-set difference {a} − {b}: Δ = …, 95 % CI […] (not a confirmatory test; n = …)"}`. It never returns better/worse; the Phase 9 banned phrases still apply.
  - `cv_confirmatory_wording` is copied verbatim from Phase 9 `comparisons.json` for H1–H3.
- **D-21 CV vs test** (`cv_vs_test.json`).
  - Per variant: CV AUROC mean, SD and corrected CI, plus pooled-OOF AUROC [CI] (Phase 9 `cv/summary.json`), next to the test AUROC [CI] and `delta_cv_minus_test` (descriptive), each with its label.
  - Shortcut trigger: if the deployed test `roc_auc.value > 0.95`, set `shortcut_review_required: true` (DATASET §7.3, Phase 7 D-21). The REPORT then adds the review section, and the card update needs a note (D-34).

### G. Attention checks on the test (EVV-02)
- **D-22 Scope and reuse.**
  - Variants: `attention.variants` (default V0, V4). The headline is the deployed `refit:V4`. Inputs are `test/attention.h5` and the members' bags.
  - Implementations: Phase 10 XAI-06 (names per 10-PLAN, UNVERIFIED). Whatever is missing is added by 16-02 as:
    - torch `src/ai/wsi_ai/inference/attention_probe.py`: `randomised_copy(model, level, seed) -> nn.Module` and `predict_reduced(predictor, embeddings, keep_mask) -> Prediction`;
    - torch-free `src/ai/wsi_ai/evaluation/attention_checks.py`: `spearman(a, b)`, `topk_jaccard(a, b, frac)`, `deletion_indices(attention, q, rng)`, `aggregate_over_slides(values, indices)`.

    The semantics below are fixed here.
- **D-23 Randomisation** (Adebayo cascading).
  - Level `attention_head` = `attention_v`, `attention_u`, `attention_w` (`abmil.py:78-80`). Level `encoder_and_head` = the head plus `instance_encoder` (`abmil.py:73-77`; for dual-path this is Phase 9's `DualPathInstanceEncoder`, including the aligners and fusion). `classifier` is untouched, because it does not affect attention.
  - `randomised_copy`: `copy.deepcopy`, `torch.manual_seed(seed)`, then `reset_parameters()` on every submodule of the level in `named_modules()` order. The parent is unchanged (asserted).
  - Seeds 1337–1341. Per slide: Spearman ρ (average ties) between trained and randomised attention, averaged over the seeds, plus top-10 % Jaccard.
  - Aggregate: median, mean and bootstrap CI over slides.
  - Pre-registered flag (a flag, not a gate): `insensitive_to_parameters = median |ρ| ≥ 0.5 at encoder_and_head`.
- **D-24 Deletion.**
  - For q ∈ {1, 5, 10, 20} %, k = max(1, ⌈q·N/100⌉), keeping ≥ 1 patch.
  - The top-k are chosen by trained attention (ties by row index). The random baseline uses 20 draws with `np.random.default_rng([1337, draw, slide_index])`.
  - Score = the raw softmax probability of the originally predicted class. Δ = p_orig − p_reduced; per slide, d = Δ_top − mean(Δ_random).
  - Report per q: mean Δ_top, mean Δ_random, mean d with bootstrap CI over slides, and the flip rates.
  - Wording: "a larger drop for top-attended patches is consistent with reliance on them; it does not validate localisation".
- **D-25 Stability.**
  - **Fold:** per repeat, the 10 pairs among the 5 `fold:V:r{r}f*` models, Spearman per slide averaged over the 30 pairs; also refit-vs-fold over 15 pairs.
  - **Seed:** `refit:V4` vs `seed:V4:{1338,1339}` (3 pairs); `null` with a reason if D-08 skipped them.
  - Top-10 % Jaccard is reported too. All aggregates get bootstrap CIs over slides.
- **D-26 Channel-gate summary** (V4 only). Uses `DualPathABMIL.channel_gate_means` (Phase 9 D-04): the per-slide mean gate per branch and its attention-weighted mean, labelled "channel-gate summary, not importance; association only".
  - `attention_checks.json` (schema `heldout-attention-checks/1.0`) ends with `caveats`:
    - attention is not explanation (Jain & Wallace 2019);
    - association, not localisation (paper wording);
    - TCGA DX slides have no region annotations, so no localisation accuracy is claimed;
    - the top-k gallery is not pathologist-reviewed.

### H. CLI, run layout, manifest
- **D-27 CLI:**

  ```
  python experiments/evaluate_test.py --config configs/heldout_eval.yaml --stage {preflight,seed-refits,freeze,run,attention,all} [--run-dir RUN] [--confirm-unlock] [--new-test-access --reason TEXT] [--device cpu|cuda] [--lease-timeout 600] [--allow-synthetic-fixture]
  ```

  - The run id is `YYYYMMDD-HHMM_heldout_<plan-sha8>` (EVALUATION §7); `--run-dir` continues an existing run.
  - `all` still needs `--confirm-unlock`. `--allow-synthetic-fixture` is for tests only: it accepts synthetic members, forces `SYNTHETIC-TESTED` and requires a tmp `lock_dir`.
  - Exit codes: 0 ok · 2 config · 3 sha/split/plan/frozen-set/parity mismatch or plan uncommitted · 4 access refused · 5 missing test features or slide-set mismatch · 75 `gpu_busy`.
  - stdout always ends with `test accessed N time(s)`.
- **D-28 Layout** `experiments/runs/<run_id>/`:
  - top level: `run_manifest.json`, `config.yaml`, `eval_protocol.yaml`, `preflight.json`, `parity.json`;
  - `aux/seed_refits/…`;
  - `test/{test_access_set.json, test_access.json, predictions.jsonl, attention.h5, metrics.json, calibration.json, strata.json, comparisons.json, cv_vs_test.json, aux_metrics.json, attention_checks.json}`;
  - `model_cards/<model_id>.{before,after}.json`, `REPORT.md`.

  Every JSON's top level carries `test_access_count`, `subject_sha256`, `honesty_level` and `label`.
- **D-29 `run_manifest.json`** is written by the Phase 5 writer with:
  - `kind: heldout`, commit and dirty flag, the plan/protocol/split/frozen-set/subject sha;
  - member weight shas, software (python, torch, numpy, scipy, timm), hardware, device and threads;
  - `test_access_count`, `deviations[]`, `prior_test_inferences[]` and per-stage seconds.

### I. Model report vs the paper (EVV-03)
- **D-30 `experiments/heldout_report.py --run-dir RUN [--paper-values configs/paper_reference_values.yaml] [--publish ../docs/vision-heldout-report.md]`** (torch-free; renders from JSON only).
  - Sections:
    1. header (run id, commit, honesty, "test accessed N time(s)", n patients/slides/institutions, class counts);
    2. held-out table for V0–V5 and the registered models;
    3. CV vs test;
    4. descriptive comparisons, next to the Phase 9 confirmatory wording;
    5. calibration;
    6. strata;
    7. attention checks and caveats;
    8. paper Tables 3/4/5 and per-class AUC/AUPRC (D-32);
    9. the small-n statement;
    10. deviations;
    11. limitations (EVALUATION §8 honest 5);
    12. the shortcut review (if triggered);
    13. disclosure (D-04);
    14. provenance.
  - `--publish` writes aggregates only: no slide ids, patient ids or per-slide rows. It refuses a SYNTHETIC run (exit 2).
  - Banned phrases (tested): "outperform", "no difference", "equivalent", "validated", "diagnostic accuracy", "state-of-the-art", "clinically proven".
- **D-31 `experiments/configs/paper_reference_values.yaml`.** Transcribed from the local PDF `docs/s44163-026-01492-w.pdf` and verified today with `pdftotext`:
  - Table 3 (p. 16): all 45 optimiser × lr × batch rows, train/"test" accuracy;
  - Table 4 (p. 17): CV acc ± SD, Δ, CI, Welch p, Holm p, Cohen's d;
  - Table 5 (p. 19): accuracy/F1;
  - per-class ROC-AUC/AUPRC (pp. 17–18).

  Every entry carries `page`, `modality: "2-D CT, 4 classes"`, `protocol_note: "5-fold CV; 'test' and validation conflated (PAPER.md P3)"` and `comparable: false`.
- **D-32 Mapping.**
  - **Table 3** ↔ Phase 7 pilot G (`pilot_g.json`: lr {1e-4, 5e-4} on V0 repeat 0; batch → one bag per step), labelled "model-selection, not test".
  - **Table 4** rows: ResNet50 ≈ V0; ConvNeXt-Tiny ≈ V1 (ours is ConvNeXtV2-T); Swin ≈ V2; AGDPF-Net ≈ V4. ResNet50 + MobileNetV2 is "not reproduced".
    - Columns: paper CV acc ± SD | our CV AUROC/acc (Phase 9) | our test AUROC/acc [CI].
    - Statistics: paper Welch/Holm/d next to our corrected paired t + Holm (Phase 9, CV) and the descriptive test ΔAUC.
  - **Table 5**: V1, V2, V3 and V4, plus the V5 control. The paper acc/F1 sits next to our CV acc/macro-F1/AUROC and our test values.
  - Paper per-class AUC/AUPRC sits next to our binary AUC and the per-class PR-AUC.

### J. Model card, API, UI
- **D-33 `src/ai/wsi_ai/models/model_card.py` (Phase 7) → schema `model-card/1.1`.** It is additive; 1.0 still validates.
  - New `apply_held_out_results(card, block) -> dict` sets `metrics.held_out_test` to:
    - `status: "evaluated"`, `label` (D-01), `text` (for example "Held-out test (site-disjoint, 30 patients / 5 institutions, evaluated once): ROC-AUC 0.xx (95 % CI a–b)");
    - `test_access_count`, `evaluated_at`, `test_run_id`, `subject_sha256`, `member_id`, `member_weights_sha256_prefix`;
    - `n_patients`, `n_slides`, `n_institutions`, `class_counts`;
    - `metrics{roc_auc, balanced_accuracy, accuracy(+wilson95), macro_f1, pr_auc{LUAD,LUSC}, brier{before_t,after_t}, ece_em5{…}, nll{…}}`;
    - `calibration_note: "T fitted on pooled CV out-of-fold logits, never on the test"`, `comparison_note`, `attention_checks{randomisation_median_rho, deletion_d_q10, fold_stability_median_rho, caveat}`, `small_n_note`, `shortcut_review|null`.
  - It also updates `honesty_note` and appends a limitation ("held-out n≈30: wide CIs; cannot rank variants").
  - `validate_model_card` rules for `evaluated`:
    - `test_access_count ≥ 1` and `ci95` of length 2;
    - the label starts with "held-out estimate" and `n_patients ≥ 1`;
    - `test_run_id` matches `^\d{8}-\d{4}_heldout_[0-9a-f]{8}$`, and the member sha prefix equals the card's `weights_sha256_prefix`;
    - the block contains no `TCGA-`, `slide_`, `.svs`, `/` or `\` values.
- **D-34 `experiments/update_model_card.py --run-dir RUN --models-dir ../data/models/checkpoints --model-id ID [--shortcut-review-note TEXT] [--dry-run]`.**
  - It matches the registered `checkpoint.json.weights_sha256` to a member or alias (else exit 3) and refuses a SYNTHETIC run for a trained model (exit 2) or a run with no recorded access (exit 4).
  - A shortcut trigger without a note → exit 7; an invalid card → exit 6.
  - It writes the before/after copies into the run, then does a same-dir tmp write plus `os.replace` of `model_card.json` only. `checkpoint.json` and the weights are sha-checked unchanged, so `inference_id` is unaffected.
  - It is applied to V4 (deployed) and to the Phase 7 V0.
- **D-35 Backend** (torch-free, additive, no routes or settings).
  - `ModelInfo` (`schemas/analysis.py:60-72`, plus the Phase 7 fields) gains `held_out_roc_auc: dict[str, Any] | None = None` (`{value, ci95, n_patients, n_institutions, label}`) and `held_out_test_access_count: int | None = None`.
  - Both are filled in `AnalysisService.list_models()` (`analysis_service.py:119-137`) from `load_model_card`, and `held_out_test_status` becomes `"evaluated"`.
  - The Phase 10 `GET /api/models/{id}/card` returns the sanitised `metrics.held_out_test` block, and the screening `model_card_summary` carries `held_out_line = block.text`.
  - The import guard (`test_analysis_api.py:178-196`) stays green.
- **D-36 Frontend.**
  - `services/api.ts` `ModelInfo` mirrors the new fields.
  - The `AnalysisPanel` line `analysis-held-out-status` (Phase 7 D-32) shows "Held-out ROC-AUC {v} (95 % CI {lo}–{hi}) · n = {n} patients, site-disjoint · evaluated once" when evaluated, and is unchanged otherwise.
  - The Phase 10 ModelCard renders a held-out table (metric, value, CI, method), the "held-out estimate" label, the access count, the attention-check line and the caveat.
  - i18n keys `modelCard.heldOut.{title,label,accessCount,smallN,attentionCaveat}` go in `en.ts`/`vi.ts`, with VI marked UNVERIFIED (R-21).
  - No "validated", "diagnostic" or "severity" wording.
  - The PDF (Phase 15, if landed) picks up the card automatically.
- **D-37 Docs and ADRs.**
  - Update:
    - `experiments/README.md` (held-out procedure; "the test is spent after access 1");
    - `docs/DEV_GUIDE.md` §Experiments (the rule after the unlock);
    - `docs/ARCHITECTURE.md` §Data flows / §On-disk artifacts (access set, lock, card 1.1);
    - `docs/TODO.md` (EVV items at L), `AGENTS.md` (counts);
    - `.planning/REQUIREMENTS.md` traceability;
    - the `.planning/research/SUMMARY.md` "Key numbers" rows "Expected LUAD-vs-LUSC performance" and "Test set" (M, with CIs).
  - Two ADRs, using the next free numbers:
    - (a) "Single held-out unlock with a frozen access set (refits, registered models, auxiliary fold/seed models, derived recipes), an idempotent lock and CPU evaluation through the app predictor";
    - (b) "Model card 1.1 held-out block; descriptive-only test comparisons; T never fitted on the test".

### Claude's Discretion
- Internal structure and logging of `evaluate_test.py`, `heldout.py` and `attention_probe.py`, provided the public names, schemas and exit codes above are kept.
- Vectorisation of the bootstrap. Whether BCa is added for more metrics (always labelled secondary).
- Optional figures rendered from JSON: only if matplotlib is already importable, never the only record, never a new dependency.
- Whether auxiliary fold-model metrics appear in a REPORT appendix. REPORT column order, and whether CSV copies of the tables are written.
- The exact wording of the UI strings within D-36's constraints.
- Parallelising member predictions across CPU threads, provided the results equal the serial ones.
</decisions>

<plan_breakdown>
## Plan Breakdown

### 16-01: `evaluate_test.py` (lock, refit set, bootstrap, calibration, strata) + one-time run
- **Objective:** A preflighted, frozen access set, then **one** unlock that yields every EVV-01 artifact with CIs and access count 1.
- **Requirements:** EVV-01 (I+S → L).
- **Files:**
  - create `src/ai/wsi_ai/evaluation/heldout.py`, `src/ai/wsi_ai/inference/batch_predict.py`, `src/ai/tests/test_heldout_eval.py`, `experiments/evaluate_test.py`, `experiments/configs/heldout_eval.yaml`, `experiments/tests/test_evaluate_test.py`;
  - modify `src/ai/wsi_ai/evaluation/wording.py` (labels, `descriptive_comparison_wording`), the Phase 9 refit unit function (`seed` parameter), `src/ai/tests/test_inference.py`, `experiments/README.md`, `docs/DEV_GUIDE.md`.
- **Tasks:**
  1. `wording.py` additions → wording tests.
  2. `heldout.py` (D-15..D-21) → `test_heldout_eval.py` hand-computed tests.
  3. `batch_predict.predict_member` (D-11, D-12, D-14) → parity test vs `run_slide_inference`.
  4. `evaluate_test.py` stages preflight/seed-refits/freeze/run (D-03..D-10, D-13, D-27..D-29) → synthetic CLI tests with a tmp lock.
  5. `seed` parameter in the refit unit function → pin test (the default sha is unchanged).
  6. Docs (README, DEV_GUIDE).
  7. **Real sequence** (after 16-02 tasks 1–5 are merged and green, see Wave):
     - the user commits `heldout_eval.yaml` with its pins;
     - `--stage preflight` (PASS, parity ≤ 1e-3);
     - `--stage seed-refits`;
     - `--stage freeze`;
     - **user approval**;
     - `--stage run --confirm-unlock`.

     Verify: `test/test_access.json.test_access_count == 1` and every EVV-01 JSON exists.
- **Tests:**
  - `src/ai/tests/test_heldout_eval.py`:
    - `test_heldout_metrics_match_hand_computed_toy`;
    - `test_auc_symmetric_and_pr_auc_per_positive_class_with_prevalence`;
    - `test_cluster_bootstrap_keeps_patients_together_and_both_classes`;
    - `test_bootstrap_indices_shared_across_members_and_seeded`;
    - `test_wilson_interval_reference_27_of_30` ([0.744, 0.965] ± 1e-3);
    - `test_calibration_applies_checkpoint_temperature_and_never_fits`;
    - `test_missing_temperature_gives_null_after_with_reason`;
    - `test_mcnemar_exact_six_discordant_one_direction` (b=6, c=0 → p=0.03125);
    - `test_paired_delta_auc_identical_models_is_zero`;
    - `test_descriptive_wording_never_claims_better`;
    - `test_strata_single_class_auc_undefined_with_reason`;
    - `test_cv_vs_test_labels_and_shortcut_trigger`;
    - `test_outputs_have_no_paths_or_barcodes`.
  - `src/ai/tests/test_inference.py::test_batch_predict_matches_run_slide_inference` (same synthetic checkpoint and caches; |Δlogit| ≤ 1e-5; attention equal).
  - `experiments/tests/test_evaluate_test.py`. Synthetic cohort: 24 dev + 12 test patients over 6 balanced sites; two synthetic encoders of 8 + 8 dims; tiny checkpoints from `save_checkpoint` with `synthetic_test_fixture`; `lock_dir` in tmp.
    - `test_preflight_missing_test_features_exit_5`;
    - `test_split_sha_mismatch_exit_3`;
    - `test_plan_uncommitted_or_protocol_mismatch_exit_3`;
    - `test_deployed_registered_must_alias_refit_v4_exit_3`;
    - `test_run_requires_confirm_unlock_exit_4`;
    - `test_unlock_single_access_and_idempotent_rerun`;
    - `test_new_member_refused_then_second_access_with_reason`;
    - `test_all_members_scored_on_identical_test_slide_set`;
    - `test_prior_test_inference_is_disclosed`;
    - `test_synthetic_run_labelled_never_held_out_estimate`;
    - `test_seed_refit_changes_weights_default_seed_unchanged`;
    - `test_run_outputs_contain_no_paths_or_barcodes`.
- **Verification:**
  - `(cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_heldout_eval.py tests/test_inference.py -q)`;
  - `(cd experiments && ../src/backend/.venv/bin/python -m pytest tests/test_evaluate_test.py -q)`;
  - the full suites per AGENTS.md;
  - real:
    - `(cd experiments && ../src/backend/.venv/bin/python evaluate_test.py --config configs/heldout_eval.yaml --stage preflight)`;
    - `… --stage seed-refits --run-dir ../runs/<run_id>`, `… --stage freeze --run-dir …`, `… --stage run --run-dir … --confirm-unlock`;
    - `src/backend/.venv/bin/python -c "import json;d=json.load(open('experiments/runs/<run_id>/test/test_access.json'));assert d['test_access_count']==1"`.
- **Done when:**
  - the real `test/` directory holds `test_access_set.json`, `test_access.json` (count 1), `predictions.jsonl` (members × ≈30 slides), `metrics.json`, `calibration.json`, `strata.json`, `comparisons.json`, `cv_vs_test.json`, `aux_metrics.json` and `parity.json`;
  - the lock file shows 1 access;
  - all suites are green.
- **Wave:** Wave 1 = tasks 1–6, in parallel with the 16-02 code tasks; this needs Phase 9 code merged (wording, dual_path, frozen_set schema) and Phases 5 and 7 merged. Wave 2 = task 7, which needs Phase 9 real runs complete, Phase 10 merged and **16-02 tasks 1–5 merged**, so that the whole campaign runs under one frozen subject.

### 16-02: Attention checks on test + model REPORT.md vs paper + model-card/UI update
- **Objective:** EVV-02 on the unlocked test under the **same** subject (no new access), a JSON-generated paper comparison, and held-out metrics visible in the card, API and UI.
- **Requirements:** EVV-02, EVV-03 (I+S → L; UI R).
- **Files:**
  - create `src/ai/wsi_ai/inference/attention_probe.py` and `src/ai/wsi_ai/evaluation/attention_checks.py` (only what Phase 10 lacks), `src/ai/tests/test_attention_probe.py`, `experiments/heldout_report.py`, `experiments/update_model_card.py`, `experiments/configs/paper_reference_values.yaml`, `experiments/tests/test_heldout_report.py`, `src/backend/tests/test_phase16_heldout_card.py`, `docs/vision-heldout-report.md` (generated);
  - modify `experiments/evaluate_test.py` (`--stage attention`), `src/ai/wsi_ai/models/model_card.py`, `src/ai/tests/test_model_card.py`, `src/backend/app/schemas/analysis.py`, `src/backend/app/services/analysis_service.py`, the Phase 10 card-endpoint module, `src/backend/tests/test_analysis_api.py`, `src/frontend/src/services/api.ts`, `src/frontend/src/features/analysis/AnalysisPanel.tsx` and `.test.tsx`, the Phase 10 ModelCard component and its test (path per 10-PLAN, UNVERIFIED), the Phase 10 `en.ts`/`vi.ts`, and the docs of D-37.
- **Tasks:**
  1. Attention probe and check helpers (D-22..D-26) → `test_attention_probe.py`.
  2. `--stage attention` → the synthetic lock count is unchanged after the stage.
  3. `paper_reference_values.yaml` (D-31) → a schema test and page fields.
  4. `heldout_report.py` (D-30, D-32) → report tests.
  5. `model_card.py` 1.1 + `update_model_card.py` (D-33, D-34) → card tests; backend (D-35) and frontend (D-36) → API tests and vitest.
  6. **Real** (after 16-01 task 7):
     - `--stage attention`;
     - `heldout_report.py --publish`;
     - user-approved `update_model_card.py` for V4 and V0;
     - `test_phase16_heldout_card.py`;
     - a manual UI check (screenshot in the SUMMARY).
  7. Docs, ADRs, traceability, test counts.
- **Tests:**
  - `src/ai/tests/test_attention_probe.py`:
    - `test_randomised_copy_reinitialises_only_level_modules`;
    - `test_randomised_copy_deterministic_per_seed_parent_untouched`;
    - `test_spearman_identity_one_and_random_near_zero`;
    - `test_deletion_top_drops_more_than_random_on_planted_signal`;
    - `test_deletion_count_ceil_min_one_keeps_one_patch`;
    - `test_stability_pairs_and_topk_jaccard`;
    - `test_channel_gate_summary_only_for_channel_attention`.
  - `src/ai/tests/test_model_card.py`:
    - `test_apply_held_out_results_sets_evaluated_block_v1_1`;
    - `test_evaluated_block_requires_access_ci_and_label`;
    - `test_held_out_block_rejects_slide_ids_paths_barcodes`;
    - `test_model_card_1_0_still_validates`.
  - `experiments/tests/test_heldout_report.py`:
    - `test_report_rendered_from_json_prints_access_count_and_labels`;
    - `test_report_paper_values_marked_not_comparable`;
    - `test_report_banned_phrases_absent`;
    - `test_publish_refuses_synthetic_run`;
    - `test_update_model_card_atomic_with_before_copy_and_sha_match`;
    - `test_update_model_card_requires_shortcut_note_when_triggered`;
    - `test_attention_stage_same_subject_no_new_access`.
  - `src/backend/tests/test_analysis_api.py`:
    - `test_models_list_exposes_held_out_metrics_when_evaluated`;
    - `test_model_card_endpoint_includes_held_out_block`.
  - `src/backend/tests/test_phase16_heldout_card.py::test_registered_v4_card_evaluated_once` (skip-guarded on the registered model dir and card; asserts `held_out_test_status == "evaluated"` and access count 1 via `GET /api/models`).
  - vitest:
    - `AnalysisPanel.test.tsx` `it("shows the held-out ROC-AUC with CI, n and access count when evaluated")`;
    - the ModelCard test `it("renders the held-out metrics table labelled held-out estimate")`.
- **Verification:**
  - `(cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_attention_probe.py tests/test_model_card.py -q)`;
  - `(cd experiments && ../src/backend/.venv/bin/python -m pytest tests -q)`;
  - `(cd src/backend && .venv/bin/python -m pytest -q)`;
  - `(cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test)`;
  - real:
    - `(cd experiments && ../src/backend/.venv/bin/python evaluate_test.py --config configs/heldout_eval.yaml --stage attention --run-dir ../runs/<run_id>)`;
    - `(cd experiments && ../src/backend/.venv/bin/python heldout_report.py --run-dir ../runs/<run_id> --publish ../docs/vision-heldout-report.md)`;
    - `(cd experiments && ../src/backend/.venv/bin/python update_model_card.py --run-dir ../runs/<run_id> --models-dir ../data/models/checkpoints --model-id tcga_nsclc_dual_path_abmil_v4_v1)` and the same for `tcga_nsclc_v0_abmil_resnet50trunc_v1`;
    - `(cd src/backend && .venv/bin/python -m pytest tests/test_phase16_heldout_card.py -rs)`;
    - `grep -rn "INFERENCE_PIPELINE_VERSION = " src/ai/wsi_ai` → a single `"1.1.0"`.
- **Done when:**
  - `attention_checks.json` has randomisation (2 levels × 5 seeds), deletion (4 q, CIs), fold stability and seed stability (or a logged deviation);
  - `REPORT.md` and `docs/vision-heldout-report.md` exist;
  - both registered cards are 1.1 and `evaluated`, with access count 1;
  - `GET /api/models` and the UI show the held-out line;
  - the lock count is still 1.
- **Wave:** tasks 1–5 run in Wave 1, in parallel with 16-01 tasks 1–6 (the UI parts need Phase 10 merged). Tasks 6–7 run in Wave 3, after 16-01 task 7.
</plan_breakdown>

<specifics>
## Specific Ideas

**Paper elements reproduced**
- The paper's "test accuracy" (Table 3) and per-class ROC-AUC/AUPRC (Figs 5–6, pp. 17–18) become a **genuinely held-out**, site-disjoint, once-evaluated estimate with CIs.
- Tables 4–5 (baselines and ablation) are re-shown with CV plus test columns next to the paper values, labelled "not comparable".
- Grad-CAM (Fig. 7) becomes ABMIL attention with sanity checks; the paper's own wording "association … not causal localization" (p. 18) is kept.
- The paper admits it did no calibration or uncertainty analysis (PAPER.md §7). We add both on the test.

**Deviations (PAPER.md §8, R-24)**
- P3: a real held-out test, unlocked once, instead of "test" = validation.
- P4: site-disjoint institutions.
- P6: attention checks instead of Grad-CAM.
- P1: WSI MIL.
- P2: lr from pilot G, not Table 3's grid.
- P5: no augmentation.
- R-24: test comparisons are descriptive (paired bootstrap / McNemar), and claims stay with the Phase 9 corrected CV test. There is no paired DeLong (DATASET §7.2 suggested it; the paired cluster bootstrap is used instead, documented).

**Reference values**
- Paper (CT, 4 classes; not comparable):
  - Table 3 best rows: AGDPF-Net AdamW 1e-4 bs 16 = 98.99 / 98.67; Swin 98.57 / 98.38; ConvNeXt-Tiny 98.17 / 97.82; ResNet50 + MobileNetV2 95.80 / 95.43; ResNet50 95.38 / 95.02 (p. 16).
  - Table 4 CV: 98.74 ± 0.19 vs Swin 98.32 ± 0.24 (d 1.94), ConvNeXt-Tiny 97.36 ± 0.27, ResNet50 + MNv2 94.20 ± 0.32, ResNet50 94.01 ± 0.34 (p. 17).
  - Table 5: 96.85 / 96.40, 97.42 / 96.98, 97.88 / 97.45, 98.67 / 98.21 (p. 19).
  - AUC: 1.0000 / 0.9999 / 0.9993 / 0.9989; AUPRC: 1.0000 / 0.9959 / 0.9993 / 0.9953.
- Expected LUAD-vs-LUSC at this n: AUC ≈ 0.85–0.93, accuracy ≈ 0.78–0.88 (E, DATASET §7.3). A test AUC above 0.95 triggers the shortcut review.
- Small n at 30 test patients (15/class):
  - Wilson accuracy CI ±11–13 pp (27/30 → [0.744, 0.965]);
  - AUC half-width ±0.117 at AUC 0.90 (Hanley–McNeil);
  - minimum detectable paired ΔAUC ≈ 0.149;
  - McNemar needs ≥ 6 one-directional discordant slides for p < 0.05 (DATASET §7.2, EVALUATION §3.8).

  **The test cannot rank variants.**
- Runtime (E, UNVERIFIED):
  - ≈ 39 members × 30 slides ≈ 1.2 k full-bag CPU predictions, plus ≈ 5 k reduced-bag deletion passes and 600 randomisation passes: under 2 h on CPU;
  - bags are ≤ 30k × 1536 fp32 ≈ 184 MB each;
  - the seed refits take ≈ 2 × the Phase 9 V4 refit time.
</specifics>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Decisions and scope
- `.planning/research/SUMMARY.md` — R-02 (lease), R-08 (no further bump), R-10 (test unlocked once, pre-registration, temperature from OOF), R-23 (honesty levels), R-24 (deviations), Key numbers (test set, expected performance).
- `.planning/ROADMAP.md` §Phase 16 (goal, success criteria, plans 16-01/16-02); §Phase 9, §Phase 10 (inputs).
- `.planning/REQUIREMENTS.md` EVV-01..03; EVL-01/02 (lock, statistics), BAS-04 and FUS-04 (cards), XAI-04/06 (UI, checks).
- `.planning/PROJECT.md` §Constraints (test evaluated once, no torch in the API, IDs never paths).

### Protocol, statistics, paper
- `.planning/research/EVALUATION.md` §3.3 (test once, lock), §3.4 (metrics), §3.5 (bootstrap, Wilson, McNemar, ΔAUC), §3.6 (calibration), §3.7 (H1–H3), §3.8 (small-n wording), §3.9 (attention checks), §7 (run layout), §8 (acceptance, honest reporting).
- `.planning/research/VISION.md` §5.1 (gate summary), §6 (ablation matrix, detectability).
- `.planning/research/DATASET.md` §3.4 (site-aware design, strata), §7.1–7.3 (test composition, CI widths, reference performance, shortcut trigger).
- `.planning/research/PAPER.md` §4 (Tables 3–5), §7, §8; `docs/s44163-026-01492-w.pdf` pp. 15–19 (Tables 3–5, Figs 5–7).
- `.planning/research/REPORT-UI.md` §3.2 (model-card fields: "test metrics with 95 % CI"), §3.4 (state matrix).

### Created by earlier phases (read their CONTEXT/PLAN/SUMMARY first)
- Phase 5: `.planning/phases/05-*/05-CONTEXT.md` (not yet written); the test-lock, run-manifest, `calibration`, `uncertainty` and `stats` modules in `src/ai/wsi_ai/evaluation/`; `src/ai/wsi_ai/runtime/gpu_lease.py`; `experiments/configs/eval_protocol.yaml`.
- Phase 7: `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md` (D-03, D-09, D-11, D-12, D-14, D-24, D-28, D-31, D-32); `src/ai/wsi_ai/models/model_card.py`, `src/ai/wsi_ai/evaluation/bias.py`, `experiments/refit_model.py`, `data/splits/tcga_nsclc_luad_lusc/{cv_split_v1.json,cohort_extractions_v1.json}`.
- Phase 8: `.planning/phases/08-dual-path-encoders-cohort-features/08-CONTEXT.md` (D-41 `--verify-only`, `coverage.json`).
- Phase 9: `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md` (D-04, D-10, D-15, D-22..D-29); `experiments/runs/<ablation>/{refit/frozen_set.json, cv/summary.json, stats/comparisons.json}`; `src/ai/wsi_ai/evaluation/wording.py`.
- Phase 10: `.planning/phases/10-*/10-CONTEXT.md` (not yet written); the XAI-06 check implementations, the ModelCard component, `GET /api/models/{id}/card`, i18n.
- Phase 17: `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md` D-09/D-10 (a separate protocol file and the lock pattern; consistency only).

### Code and docs
- `docs/DECISIONS.md` ADR-22 (registry), ADR-23 (splits/test once), ADR-24 (deterministic IDs); `docs/ARCHITECTURE.md` §Data flows, §On-disk artifacts; `docs/DEV_GUIDE.md` §Experiments; `experiments/README.md`; `AGENTS.md`.
</canonical_refs>

<code_context>
## Existing Code Insights
Line numbers were verified at commit `8b2dd35`; the code in the working tree is unmodified. Phases 5, 7, 9 and 10 change several of these files, so re-locate by symbol.

### Reusable Assets
- `classification_metrics` (`src/ai/wsi_ai/evaluation/metrics.py:22-88`) gives accuracy, macro-F1, per-class P/R/F1 and the confusion matrix. `binary_auroc` (`:97-110`) is Mann-Whitney with average ranks (`:113-124`) and returns `None` + reason for a single class (`:103-106`).
- `MILPredictor` (`src/ai/wsi_ai/inference/predictor.py:39-90`): default `instance_chunk_size=16384` (`:45`); `predict` does full-bag chunked `inference_mode` (`:71-90`) and returns logits and attention (`Prediction` `:27-36`). This is the app's exact path (`pipeline.py:145-151`).
- `load_checkpoint` (`src/ai/wsi_ai/models/checkpoint.py:263-290`): SHA check `:279-280`, `weights_only` `:282`, synthetic refusal `:271-275`. `read_contract` (`:220-232`) is torch-free. The `ABMIL` hard-coded at `:285` moves to the Phase 5 factory.
- `ABMIL` modules (`src/ai/wsi_ai/models/abmil.py`): `instance_encoder` `:73-77`, `attention_v/u/w` `:78-80`, `classifier` `:81`, `_attention_logits` `:83-87`, `forward` `:89-106`, exact `_chunked_pool` `:108-119`. The classifier does not enter the attention, which is why the randomisation levels exclude it.
- `list_inference_results` (`src/ai/wsi_ai/inference/results.py:51`) and `load_inference_result` (`:38-48`, completed only) serve the prior-peek scan. `INFERENCE_PIPELINE_VERSION` is at `:25`, and Phase 16 must not touch it.
- `FeatureCacheEntry.load_embeddings` (`src/ai/wsi_ai/features/feature_store.py:133`), `list_feature_caches` (`:237`), `open_feature_cache` (`:169`). These are the torch-free reads used for the bags.
- `register_model.py` (`experiments/register_model.py:34-48`) holds the patterns to copy: synthetic refusal (exit 2), never overwrite (exit 3), tmp + rename.
- `experiments/tests/test_experiment_scripts.py`: `run()` (`:32-34`, the subprocess CLI pattern) and `synthetic_cache()` (`:37-58`, the synthetic cache template).

### Established Patterns
- **Torch-free analysis modules** (`metrics.py` is NumPy-only; Phase 7 `cv_analysis`/`bias`). Torch lives only in `inference/` / `models/` helpers called by experiments. The API import guard is `src/backend/tests/test_analysis_api.py:178-196`.
- **Evaluation never subsamples:** `FeatureBagDataset.__getitem__` subsamples only when `training` (`src/ai/wsi_ai/training/bag_dataset.py:161-164`).
- **Registry hides synthetic models** (`src/ai/wsi_ai/models/model_registry.py:69`, `:92-93`). `resolve_dir` (`:80-86`) confines paths, and card updates go through it.
- **Leakage assertions** (`src/ai/wsi_ai/tasks/splits.py:104-120`) are the style for the D-03 re-assertions.
- **The legacy test path must not be used:** `experiments/train_mil.py:175` evaluates `test` inside training. Phase 7 D-03 guards it, and Phase 16 never calls it.
- **Run outputs are git-ignored** (`.gitignore:232` `experiments/runs/`; `:227`, `:230` processed and models). Hence the committed aggregate copy `docs/vision-heldout-report.md`.

### Integration Points
- `AnalysisService.list_models` (`src/backend/app/services/analysis_service.py:119-137`) → `ModelInfo` (`src/backend/app/schemas/analysis.py:60-72`). The held-out fields are added there; Phase 7 already adds `held_out_test_status`.
- `run_slide_inference` (`src/ai/wsi_ai/inference/pipeline.py:75-192`; id at `:136`, reuse at `:137-142`) provides the parity reference on dev slides. `_write_result` (`:195-212`) names the `attention` dataset that `test/attention.h5` mirrors.
- `evaluate_bags` (`src/ai/wsi_ai/training/trainer.py:190-226`) is unchunked (`:207`), so it is **not** reused for the test (D-12).
- `src/frontend/src/features/analysis/AnalysisPanel.tsx` (exists; the Phase 7 line `analysis-held-out-status` is added there) and `src/frontend/src/services/api.ts` (`ModelInfo`).
</code_context>

<risks>
## Risks

| Risk | Impact | Mitigation | How detected |
|---|---|---|---|
| A checkpoint that later touches the test is missing from the access set | A second access, reported forever | D-05 enumerates refits, registered, fold and seed models and recipes before the freeze; `freeze` refuses missing members | `test_new_member_refused_then_second_access_with_reason`; access count |
| A bug found after the unlock | Pressure to "fix and re-look" | Code fixes rerun on the **same** subject, which is idempotent; any model change → `--new-test-access --reason`, reported as #2 in the REPORT and card | `test_access.json`, lock history |
| Test peeked at earlier via the app | Biased "held-out" claim | D-04 scan and REPORT disclosure; the Phase 7 D-04 rule | `run_manifest.prior_test_inferences` |
| The test estimate is not for the deployed model | Wrong card numbers | Deployed must alias `refit:V4` (exit 3); parity gate ≤ 1e-3 on a dev slide; card sha match (D-34) | exit 3; `parity.json` |
| Tiny test (≈30): wide CIs, variants appear "different" | Over-claiming | Descriptive-only wording, the small-n statement, confirmatory claims only from Phase 9 | `test_descriptive_wording_never_claims_better`; banned-phrase test |
| Test AUC > 0.95 from a scanner/site shortcut | Misleading performance | Trigger (D-21), a REPORT review section, the card needs a note (exit 7) | `cv_vs_test.json.shortcut_review_required` |
| Transferred T is miscalibrated on the test | Wrong confidence display | Report before/after; never refit on the test; Brier headline; wording | `calibration.json` |
| Test caches missing or misaligned for the new encoders | Crash or silently wrong fusion | Coverage check, the extraction_id match to `cohort_extractions_v1.json`, `check_features_compatibility`; exit 5 | preflight |
| CPU vs GPU numeric drift | Card vs app mismatch | Parity tolerance 1e-3 recorded with the actual value | `parity.json` |
| Phase 5/10 function names differ from those assumed here | Planner friction | Semantics fixed here; adapt the names; add missing helpers in 16-02 | Planner reads the 05-/10-PLAN SUMMARYs |
| Lock file deleted or edited by hand (under git-ignored `data/`) | Access count unverifiable | The lock sha is recorded in the run manifest, the card and the committed report | Mismatch at the next run |
| Seed refits overrun | Delay | Budget rule D-08 → fold stability only, as a logged deviation | `deviations[]` |
| Card update breaks older consumers | UI/PDF errors | Schema 1.1 is additive; 1.0 still validates; optional API fields | `test_model_card_1_0_still_validates` |
| Barcodes or paths leak into outputs or the committed report | DATA-06 breach | Output scans in tests; aggregates-only publish | `test_run_outputs_contain_no_paths_or_barcodes` |
</risks>

<user_actions>
## User Actions & Approvals
1. **Freeze the plan** (this blocks `freeze` and the unlock). Commit `experiments/configs/heldout_eval.yaml` with its pins (protocol, split, frozen set). *Default:* the D-10 values.
2. **Approve the seed-refit compute:** 2 V4 trainings on the development set; the time is UNVERIFIED (≈ 2 × the Phase 9 refit). *Default:* run them if the projection is ≤ 3 h, otherwise skip with a logged deviation.
3. **Approve THE unlock** (irreversible). Run `--stage run --confirm-unlock` only after:
   - Phase 9's real runs are complete;
   - Phase 10 is merged;
   - the 16-01 and 16-02 code is merged and green;
   - preflight PASSes.

   No agent runs it without the user's explicit go. This blocks every EVV L artifact.
4. **Approve the model-card updates** for `tcga_nsclc_dual_path_abmil_v4_v1` and `tcga_nsclc_v0_abmil_resnet50trunc_v1`, which write into `data/models/checkpoints/` via `update_model_card.py`.
5. **Shortcut review:** if the test AUC is above 0.95, write the review note, or pause (the default is to pause and report).
6. **Commit** the generated aggregate `docs/vision-heldout-report.md`. *Default:* yes (no identifiers).
7. Only if `--device cuda` is chosen: stop Ollama models and GPU apps. *Default:* cpu, so nothing is needed.
8. No installs, downloads, licence acceptances or `.env`/`WSI_*` changes.
</user_actions>

<exit_checklist>
## Exit Checklist
- **EVV-01 (L):**
  - `experiments/runs/<heldout_run>/test/test_access.json` shows `test_access_count: 1`, and the lock file `data/eval_locks/tcga_nsclc_luad_lusc/<cv_split_sha256>.json` shows 1 access;
  - `metrics.json` has V0–V5 plus the registered models, with `roc_auc`, `balanced_accuracy`, `accuracy` (+ `wilson95`), `macro_f1`, `pr_auc.{LUAD,LUSC}`, `brier`/`nll`/`ece_*` and bootstrap CIs (B = 10,000);
  - `calibration.json` covers before and after T; `strata.json` covers institution, scanner, magnification and compression; `comparisons.json` is descriptive; `cv_vs_test.json` and `parity.json` (≤ 1e-3) exist;
  - `test_heldout_eval.py::*`, `test_evaluate_test.py::*` and `test_batch_predict_matches_run_slide_inference` pass.
- **EVV-02 (L):** `test/attention_checks.json` holds randomisation (2 levels × 5 seeds, median ρ with CI and the flag), the deletion curve (q 1/5/10/20, d with CIs, flip rates), fold stability, seed stability (or the deviation), the V4 channel-gate summary and the caveats. `test_attention_probe.py::*` passes, and the lock count is still 1 after the stage.
- **EVV-03 (L; UI R):**
  - `REPORT.md` and `docs/vision-heldout-report.md` exist, with the Tables 3/4/5 mapping, "not comparable" labels, "test accessed 1 time(s)", no banned phrases and no identifiers;
  - both registered `model_card.json` files are `model-card/1.1` with `held_out_test.status == "evaluated"`;
  - `test_phase16_heldout_card.py` passes without skipping, and `GET /api/models` and the AnalysisPanel/ModelCard show the held-out line (screenshot in the SUMMARY);
  - `test_model_card.py`, `test_heldout_report.py`, the backend and the vitest additions pass.
- **Suites:** wsi_ai, backend, experiments, vitest and Playwright are all green.
  - New counts = the post-Phase-10 counts + at least 25 wsi_ai, 3 backend, 19 experiments and 2 vitest tests; the exact numbers go in `AGENTS.md` and `docs/TODO.md`.
  - The import guard is green, and `grep` still shows a single `INFERENCE_PIPELINE_VERSION = "1.1.0"`.
- **Docs:** `experiments/README.md`, `docs/DEV_GUIDE.md`, `docs/ARCHITECTURE.md`, `docs/TODO.md`, `AGENTS.md`, `.planning/REQUIREMENTS.md` (EVV at L) and the `.planning/research/SUMMARY.md` Key numbers (held-out M values with CIs).
- **ADRs:** two, per D-37 (a) and (b), using the next free numbers in `docs/DECISIONS.md`.
</exit_checklist>

<deferred>
## Deferred Ideas
- CPTAC-LUAD/LSCC external test (V2-02); a ≈300-patient cohort powered for ΔAUROC ≈ 0.05 (V2-03); a patient-level prediction unit (V2-10); pathology foundation encoders (V2-01) → **v2**.
- Paired DeLong, integrated gradients or other attribution methods, localisation metrics (they need region annotations), and pathologist review of the top-k gallery → v2 / out of scope for TCGA DX.
- Confidence-band design and thresholds (only reported here if Phase 7/10 defined them on OOF) → Phase 10 / v2.
- More seed refits (beyond 2) or seed stability for every variant → v2, optional.
- Any second test access → never planned; it would be reported as #2.
- RAG gold-set and safety test unlocks → **Phase 17**. Final Vietnamese report, demo and reproducible setup → **Phase 18** (it consumes `docs/vision-heldout-report.md` and the updated cards).
</deferred>

---
*Phase: 16-vision-held-out-evaluation*
*Context gathered: 2026-09-28*
