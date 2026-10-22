# Phase 16: Vision held-out evaluation - Context

**Gathered:** 2026-09-28 (revised 2026-09-29) (reconciled 2026-09-29)
**Status:** Ready for planning
**Milestone:** v1.0 ClinicGraphRAG-WSI · **Requirements:** EVV-01, EVV-02, EVV-03 · **Honesty target:** EVV-01/02/03 = L. Every number carries the held-out label (D-01), which is rendered from the access count, and the run is TRAINED-ON-REAL. EVV-02 closes at L only if seed stability ran (D-08); otherwise it is recorded as partial. All new code is I+S on synthetic fixtures, and the UI display of the card is R. · **Depends on:** Phase 9 per ROADMAP: 09-03's `refit/frozen_set.json` (R-29: the Phase 7 registered V0 referenced by `(model_id, weights_sha256)` plus the refits V1–V5; V4 is registered and deployed), the fold checkpoints under `variants/<V>/cv/`, `stats/{comparisons,table5}.json` and `wording.py`. It also depends **directly** on Phase 10 (XR-17): **10-03, the XAI-06 attention-check library, is a hard code prerequisite** of 16-01 (the preflight recipe dry check) and of 16-02; 10-01/10-02 supply `ModelCardView` / `GET /api/models/{id}/card`, the ModelCard component and i18n. The Track-A order 9 → 10 → 16 is not relied on for scheduling (D-38). Transitively it consumes Phase 5 (`TestLock` keyed by `test_set_sha256`, run manifest, `wsi_ai.evaluation.stats`, factory, multi-part bags, `GpuLease` / `gpu_session`, `wsi_ai.runtime.paths`, `patient_key`, `load_cv_split`), Phase 6 (labels, QC, `wsi_ai.privacy`, the `TCGA-Z*` fixture generator), Phase 7 (frozen `data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json`, `model_card.py`, `bias.py`, `run_refit`, registered V0) and Phase 8 (test-slide ConvNeXtV2/Swin caches, `verify_cohort_features`). Plan-level `depends_on` is stated per plan (R-37). · **Cross-phase rules applied:** SUMMARY R-25 (paths), R-26 (GPU order), R-27 (`patient_key`), R-28 (`scan_public_payload`), R-29 (the tested checkpoint is the registered one), R-36 (statistics delegate to Phase 5), R-37 (waves per plan), R-40 (test isolation); **contract reconciliation** R-41 (Phase 5 `TestLock` key `test_set_sha256`; the 07 D-05 exit codes, 5 = `gpu_busy`, 6 = missing/misaligned features) and R-49 (one held-out attention path). These win over any text here; D-38..D-40 record how they apply (XR-01, XR-12, XR-15, XR-17).

<domain>
## Phase Boundary

**Delivers:**
1. **Frozen access set.** A frozen, hashed **test access set** covering every checkpoint that will ever touch a test slide: the frozen V0–V5 set of Phase 9 (R-29: V0 is the Phase 7 registered checkpoint, V1–V5 are the Phase 9 refits, V4 is the registered deployed model), the auxiliary V0/V4 fold models, two V4 seed refits and the derived randomisation recipes. Registered models are aliases of frozen members, never extra members.
2. **One unlock.** A **single unlock** of the site-disjoint test (≈30 patients, 5 institutions) through the Phase 5 lock, `TestLock(task_id, test_set_sha256)` with `test_set_sha256` = the split's `test.slide_ids_sha256` (R-41, D-07). After it, `test_access_count == 1`. Code-only fixes rerun under the same access (versioned outputs, disclosed); they are never a new access.
3. **Test-set scoring.**
   - `experiments/evaluate_test.py` and the torch-free `wsi_ai.evaluation.heldout` score every member through the same `MILPredictor` path the app uses.
   - EVV-01 outputs: accuracy, balanced accuracy, macro-F1, ROC-AUC, per-class PR-AUC, Brier/NLL/ECE before and after the checkpoint T, patient-cluster bootstrap CIs, Wilson intervals, institution/scanner/magnification/compression strata, descriptive McNemar and paired ΔAUC, and CV-vs-test.
   - Every output identifies patients only by the pseudonymous `patient_key` (R-27).
4. **EVV-02 attention checks on the test set**, run through the single Phase 10 XAI-06 library: model randomisation (Spearman), a deletion curve against random removal with CIs, fold and seed stability, and a channel-gate summary, each with the "attention is not explanation" caveat.
5. **EVV-03 report and card.**
   - A JSON-generated `REPORT.md` compares honestly with paper Tables 3–5; a committed aggregate copy goes to `docs/vision-heldout-report.md`.
   - Every registered frozen member (at least V4 and V0) gets an atomically updated `model_card.json` with a held-out block (schema `model-card/1.2`; Phase 9 already uses 1.1), only when the card's weights sha equals the evaluated checkpoint's (R-29).
   - The API and UI (AnalysisPanel line and ModelCard) show the held-out metrics.

**Explicitly NOT in this phase:**
- Any re-selection, re-tuning, re-calibration (T is never fitted on the test) or re-registration driven by test results. The deployed variant stays the pre-registered V4.
- Any new CV or ablation training. The only training is the two auxiliary V4 seed refits on the development set, for seed stability.
- Confirmatory variant comparisons. These stay the Phase 9 CV statistics; the test comparisons are descriptive.
- `INFERENCE_PIPELINE_VERSION` changes (final at 1.1.0, Phase 9, R-08), new job kinds, new routes, new `WSI_*` settings.
- Heatmap/gallery UI and the attention-check *implementations* → **Phase 10** (XAI-06, 10 D-47). Phase 16 calls that library on the test set, in-process, under its own frozen subject and access count (R-49). A missing or divergent function is fixed in that one module, never duplicated. **The Phase 10 CLI `experiments/attention_checks.py` has no test-unlock path**: it refuses `--split test` without acquiring any grant (R-49), so there is no second route to held-out attention (D-39).
- RAG, safety and systems evaluation, and the RAG gold-set test unlock → **Phase 17**. The final Vietnamese report and demo → **Phase 18** (it consumes `docs/vision-heldout-report.md`).
- CPTAC external test, a 300-patient cohort, pathology encoders → **v2** (V2-01..03).
</domain>

<decisions>
## Implementation Decisions

### A. Honesty, the single-unlock rule and test identity
- **D-01 Labels:**
  - Every Phase 16 number carries `held_out_label(n_patients, n_institutions, test_access_count)` = `"held-out estimate (site-disjoint test; {n_patients} patients, {n_institutions} institutions; test accessed {N} time(s))"`. The text is always rendered from `test_access_count`. Generated text never says "evaluated once", and the card validator rejects that phrase when the count is > 1 (D-33).
  - Re-shown CV numbers keep the Phase 9 D-01 label verbatim: `"model-selection estimate (site-preserved 5×3 CV on the development set)"`.
  - The `run_manifest.honesty_level` is `TRAINED-ON-REAL`. A synthetic run is `SYNTHETIC-TESTED`: its REPORT starts with `SYNTHETIC FIXTURE — pipeline check only, not performance` and never uses "held-out estimate".
  - The label function and constants live in the Phase 9 module `src/ai/wsi_ai/evaluation/wording.py` (09 D-33); add them there if they are absent (R-23, EVALUATION §8 honest reporting 1–3).
- **D-02 No decisions after the unlock (R-10, EVALUATION §3.3):**
  - The deployed variant = `eval_protocol.deployed_variant` (V4) = `frozen_set.json.deployed_variant`, independent of test results. There is no threshold choice, no T fit and no hyper-parameter change on the test.
  - **Model changes.** Any post-unlock model change can be evaluated only via `--new-test-access --reason "…"`. It is then reported as access #2 in every report and card, and it goes into a **new** run directory.
  - **Code fixes (reruns).** A fix that changes no model reruns with `--rerun --reason "…" --run-dir <original run>`.
    - It reuses the original access set: never a fresh freeze, and the seed-refit checkpoints are reused, never retrained. `acquire` therefore returns `is_new: false`.
    - Outputs go to `test/rerun_<n>/`; access-1 outputs are never overwritten. Without `--rerun`, a stage whose outputs exist exits 2.
    - `run_manifest.reruns[] = {n, stage, reason, code_commit, files_changed, created_at}`.
    - The REPORT renders from the latest rerun, lists every rerun with its reason and shows the access-1 deployed ROC-AUC next to the latest. The REPORT header and the card print "test accessed N time(s); recomputed R time(s)".
- **D-03 Test identity and leakage:** (preflight; exit 3 on any mismatch):
  - test slide ids = the Phase 7 frozen split `data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json` → `test.slide_ids` (07 D-13), read only through Phase 5 `load_cv_split` (05 D-16), which re-derives the test ids and checks `test.slide_ids_sha256`. Identity is by sha256, not by path;
  - **the TestLock key** `test_set_sha256` = `test.slide_ids_sha256` = `splits.test_set_sha256(test.slide_ids)` (recomputed and asserted) must equal the plan pin `test_set_sha256` (D-10) and `frozen_set.json.test_set_sha256` (09 D-36, D-42). This is the only value that reaches the lock (D-07);
  - the split file's sha256 must equal its `.sha256` sidecar, `frozen_set.json.cv_split_sha256` (09 D-36) and the plan pin `cv_split_sha256` (D-10). This is a **provenance** check that the members were trained on this split. It never feeds the lock path, so a re-serialised or re-folded split fails here (exit 3) without touching the lock or its count;
  - label CSV rows with `split == "test"` (loaded only through `load_labeled_dataset`; labels come only from GDC metadata) must equal the same set;
  - the test `site_id`s must be disjoint from every development site (re-asserted);
  - `n_patients == n_slides` (one DX slide per patient, R-09, DATASET §7.1) is a hard assert. There is no patient-mean fallback;
  - **no member was trained on a test slide.** Each member's training and inner-val ids are derived from its recorded provenance: checkpoint `training.cv{repeat, fold, cv_split_sha256}` or `training.refit`, resolved against the pinned split; the seed refits' inputs are `cv_split.refit.*`. They must not intersect the test set, and every source run must carry `run_manifest.test_ids_absent: true` (07 D-03(e), 09 D-03). A different `cv_split_sha256`, a missing flag or an intersection → exit 3. The results go to `preflight.json.leakage`.
- **D-04 Prior-peek disclosure:**
  - Preflight scans `<processed>/<test_slide_id>/inference/inf_*/result.json` via `list_inference_results` (`results.py:51`) for results with `model_provenance == "trained_on_labeled_data"`. Phase 7 D-04 forbade these until Phase 16.
  - Every hit goes to `run_manifest.prior_test_inferences = [{inference_id, model_id, created_at}]` and to a REPORT "Disclosure" section; the published copy shows counts per model only, never ids. This does not block the run: it cannot be undone, but it must be reported.

### B. Test access set and lock
- **D-05 Members:** (all must be `trained_on_labeled_data`; a synthetic member in real mode → exit 4). Each member goes through `read_contract` and then a full `load_checkpoint` (SHA verified, `checkpoint.py:263-290`) at freeze time.

  | member_id | Source | Use |
  |---|---|---|
  | `frozen:V0` … `frozen:V5` | `<ablation_run>/refit/frozen_set.json` (09 D-36). V0 = `registry:<id>`, the Phase 7 registered checkpoint (R-29; not refit). V1–V5 = `run:refit/<V>/checkpoint/<model_id>/` or `registry:<id>`; both forms are resolved | primary metrics, comparisons |
  | alias `registered:<model_id>` | every trained model in the models dir at freeze time. Each must equal a frozen member by `weights_sha256`, otherwise exit 3. Expected: `tcga_nsclc_v0_abmil_resnet50trunc_v1` = `frozen:V0` and `tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1` = `frozen:V4` (09 D-26), plus V1–V3/V5 if Phase 9 registers them | card update |
  | `fold:V0:r{r}f{k}`, `fold:V4:r{r}f{k}` (r∈0..2, k∈0..4) | exactly one `checkpoint.json` under `<ablation_run>/variants/<V>/cv/fold_{k}_rep_{r}/checkpoint/*/` (07 D-16 keeps fold checkpoints; 09 D-28 layout; ids `tcga_nsclc_ablation_<v>__r{r}f{k}`) | stability, auxiliary metrics |
  | `seed:V4:3337`, `seed:V4:3338` | D-08 | seed stability |
  | derived `rand:<parent>:<stage>:<seed>` | recipe only (D-23): 2 variants × 2 stages × 5 seeds = 20 recipes | randomisation check |

  - Each frozen member's `weights_sha256`, `contract_sha256` and checkpoint `calibration.temperature` must equal its `frozen_set.json` entry (exit 3).
  - A registered model is never a separate member (R-29). It becomes an `aliases[]` entry of the frozen member with the same `weights_sha256`.
  - The registered deployed model (`frozen_set.json.deployed_model_id`, which must equal the plan pin) **must** alias `frozen:V4` (exit 3 otherwise). `deployed_member_id = "frozen:V4"`.
- **D-06 Access set file:** `test/test_access_set.json`, schema `heldout-access-set/1.0`:
  - fields `{task_id, cv_split_sha256, test_set_sha256, eval_protocol_sha256, plan_sha256, ablation_run_id, frozen_set_sha256, deployed_member_id, members:[{member_id, role, variant_id, model_id, weights_sha256, contract_sha256, aliases, deployed}], derived:[{recipe_id, parent_member_id, stage, seed}], created_at}`;
  - `test_set_sha256` (called `test_slide_ids_sha256` in earlier drafts and in the Phase 5 coordination note) is Phase 5 `splits.test_set_sha256(test.slide_ids)`: the sha256 of the sorted ids joined with `\n`, equal to the split's `test.slide_ids_sha256` and to the lock key (D-07). `cv_split_sha256` is provenance only;
  - `subject_sha256` = sha256 of the canonical JSON (`sort_keys=True, separators=(",",":")`) without `created_at`;
  - written once; `freeze` refuses to overwrite it.
- **D-07 Lock:** (Phase 5 EVL-02, 05 D-39; R-41; XR-01).
  - The lock is constructed with Phase 5's `TestLock.from_cv_split_dict(cv_split_dict, root=eval_locks_dir())` (05 D-39), which takes `task_id` and `test.slide_ids_sha256` from the split and recomputes the sha from `test.slide_ids`. That is equivalent to `TestLock(task_id, test_set_sha256)`. The file is `<eval_locks_dir>/<task_id>/<test_set_sha256>.json`, i.e. by default `data/eval_locks/tcga_nsclc_luad_lusc/<test_set_sha256>.json`, located through `wsi_ai.runtime.paths` (R-25). `test_set_sha256` is the D-03 key and must also equal the plan pin and `frozen_set.json.test_set_sha256`. **`cv_split_sha256` is never a lock key or part of a lock path**; it is recorded only as provenance.
  - Consequence (XR-01 acceptance): changing only the dev folds or the split file's serialisation leaves the lock path and the access count unchanged, and a new checkpoint set against the same test ids meets the existing lock, so it is refused unless a new access with a reason is recorded.
  - The call is Phase 5's `acquire(subject, *, subject_kind="heldout_access_set", run_id, honesty_level, protocol_sha256=eval_protocol_sha256, new_access, reason, confirm_first_access) -> TestAccessGrant`. `subject` is the D-06 access-set mapping without `created_at`; Phase 5 `subject_sha256(subject)` equals D-06 `subject_sha256`. Mapping to Phase 5's rules:
    - before the first access the lock file must be absent or at count 0. Preflight checks this read-only (`access_count()`); otherwise exit 4 `test_lock_count_nonzero` (the test would already be spent);
    - the first real access requires `--confirm-unlock` (`confirm_first_access=True`); otherwise Phase 5 refuses with `first_access_requires_confirmation` → exit 4;
    - the same `subject_sha256` is idempotent (count unchanged, `is_new: false`, an evaluation `{run_id, at}` appended). This covers reruns and the attention stage (D-39);
    - a different subject is refused with `new_test_access_requires_reason` → exit 4, unless `--new-test-access --reason TEXT` (≥ 10 non-space characters, else `reason_too_short` → exit 4) is given, which increments the count and records the reason in the lock.
  - Phase 16 never edits or deletes the lock; only `TestLock` writes it.
  - Record: `test/test_access.json` is written by Phase 5 `write_test_access_record(run_dir, grant)`: `{access_index, test_access_count, subject_sha256, is_new, acquired_at, reason, lock_file_rel: "data/eval_locks/tcga_nsclc_luad_lusc/<test_set_sha256>.json", lock_file_sha256_after}` plus **`task_id` and `test_set_sha256`**, so every access record carries the same key as the lock. If the Phase 5 writer lacks those two keys, 16-01 adds them there as optional keyword arguments (additive, in the owner module; never a second writer). Rerun and attention records (`test/rerun_<n>/test_access.json`, `test/attention_access.json`) use the same writer and carry the same key. No record holds an absolute path.
  - **Decided 2026-10-19 (user, at plan-phase; RESEARCH A2/C5):** the rerun and attention records get one additive optional keyword on Phase 5's `write_test_access_record`: `relpath: str = "test/test_access.json"`. The default output is unchanged. The value must stay under `<run_dir>/test/`, with no `..` and no absolute path, and a test in `test_test_lock.py` pins it. There is still only one writer.
  - 2026-10-22, pointer by gap plan 16-38: the count-0 check of the three preparation stages is lifted for a reasoned new access after access 1, per the STATE.md user decision of 2026-10-21 ("gap plan later", OPEN 16-20) and the ADR-57 amendment (gap closure 16-35 and 16-36) in docs/DECISIONS.md.
- **D-08 Seed refits:** (`--stage seed-refits`, before the freeze, dev-only).
  - Trains V4 with seeds **3337 and 3338** on `split.refit` of the split loaded by `load_cv_split` (same config, shared lr, the frozen inner split, `test_policy: locked` → `TestAccessRefused` guard). The seeds lie outside the fold unit seeds `1337+100·r+k` (1337–1541, 07 D-16), the refit seed 1337 and the patient-grouped sensitivity split, which reuses seed 1337 (repeat seeds 1337–1339, unit seeds 1337–1541; 09 D-39 after R-41). Only init and subsampling vary, never the partition (EVALUATION §3.7).
  - Uses Phase 7's `runner.run_refit(ctx, split, *, model_id, learning_rate, seed=1337, calibration)` (07 D-28), which the Phase 9 refit reuses (09 D-35). `seed` already exists there; `experiments/refit_model.py` gains `--seed` only if it is absent. The default behaviour is unchanged and pinned by a test.
  - The device follows the Phase 9 run manifest. cuda runs follow R-26: `GpuLease` → Ollama unload → headroom check → CUDA init, through Phase 5 `gpu_session`; a lease or headroom failure exits 5 `gpu_busy`, never a CPU fallback (D-40).
  - Output: `<run>/aux/seed_refits/V4_seed{s}/checkpoint/tcga_nsclc_aux_v4_seed{s}/`. The calibration block is copied from `frozen:V4` with the note `"copied from V4 refit; auxiliary"`. These checkpoints are never registered.
  - Budget: if 2 × the Phase 9 V4 refit seconds exceeds `seed_refits.max_hours` (3.0), the seed refits are skipped and `deviations[]` gets "seed stability not run; fold stability only". EVV-02 is then recorded as **partial** (seed stability BLOCKED or deferred) in `docs/TODO.md` and `.planning/REQUIREMENTS.md` with the user's approval. It is never closed at L.
- **D-09 Stage order:** `preflight → seed-refits → freeze → run (unlock) → attention`. `run` refuses without a frozen set (exit 2), and `freeze` refuses on a missing or invalid member (exit 3 or 4). `attention` (16-02) refuses unless the lock already holds this run's subject (exit 4 `attention_before_unlock`; D-39).
  - Preflight runs D-03 (identity, leakage), D-04 (prior peeks), D-07 (lock state), D-10 (plan clean, plan = protocol), D-11 (coverage), D-13 (parity), D-14 (output-sanitisation dry run) and a recipe dry check: each D-23 stage is instantiated once through the Phase 10 cascade on the dev parity slide, with no test data.
  - All results go to `preflight.json`. Any failure blocks the freeze and the unlock.

### C. Frozen evaluation plan
- **D-10 `experiments/configs/heldout_eval.yaml`:**
  - The file must be git-tracked and clean (`git ls-files` + `git status --porcelain` in the repository that contains it), else exit 3. Its sha256 goes into the subject. `--allow-synthetic-fixture` does not skip this check: the tests commit their plan into a tmp git repo.
  - It is separate from `eval_protocol.yaml`, whose sha is pinned by Phases 7/9 and never edited (same pattern as Phase 17 D-09). Preflight asserts that the plan's `bootstrap{B, seed, ci}`, `ece_bins`, `wilson_alpha` (= protocol `alpha`) and `fit_on_test: false` (= protocol `calibration.never_fit_on_test`) equal the protocol (exit 3).
  - File references are relative to the plan file (`train_mil.py:55` `_resolve` convention), never to the CWD. Data directories (processed, models, encoders, eval locks, runs) are **not** in the plan. They come from `wsi_ai.runtime.paths` (R-25: `WSI_*` env, else the repo root). The ablation run is named by id and resolved under `experiments_runs_dir()`.

  ```yaml
  plan_version: 1
  kind: vision_heldout
  task_id: tcga_nsclc_luad_lusc
  task_config: tcga_nsclc_luad_lusc.yaml
  eval_protocol: eval_protocol.yaml
  eval_protocol_sha256: "<pin: protocol v3 (ADR-38), as Phase 9 pins it>"
  # Amendment 2026-10: Phase 7 froze protocol v3 (fixed-epoch refit rule, chance-level guard); see docs/DECISIONS.md ADR-38.
  cv_split: ../../data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json   # 07 D-13; read via Phase 5 load_cv_split
  cv_split_sha256: "<pin>"                                  # provenance only (members trained on this split)
  test_set_sha256: "<pin: cv_split test.slide_ids_sha256>"  # the TestLock key (R-41, D-07)
  qc_csv: tcga_nsclc/qc/slides_qc.csv                      # relative to the raw data dir (paths / WSI_DATA_DIR)
  ablation_run_id: "<phase9 ablation run_id>"              # resolved to experiments_runs_dir()/<id>
  ablation_frozen_set_sha256: "<pin>"
  members:
    frozen_variants: [V0, V1, V2, V3, V4, V5]              # refit/frozen_set.json (R-29)
    deployed_model_id: tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1   # must equal frozen_set.json (09 D-26)
    registered: must_alias_frozen
    fold_models: {variants: [V0, V4], repeats: [0, 1, 2], folds: [0, 1, 2, 3, 4]}
    seed_refits: {enabled: true, variant: V4, seeds: [3337, 3338], max_hours: 3.0}
  inference: {device: cpu, instance_chunk_size: 16384, parity_tolerance_logit: 1.0e-3}
  metrics:
    positive_class_for_auc: LUSC
    decision_rule: argmax
    bootstrap: {B: 10000, seed: 1337, ci: percentile, stratify_by: class, cluster_by: patient_key}
    wilson_alpha: 0.05
    ece_bins: {equal_mass: 5, equal_width: 10}
  calibration: {temperature_source: checkpoint, fit_on_test: false}
  strata: [site_id, scanner_id, mag_class, compression]
  comparisons:
    family: descriptive
    tests: [paired_delta_auc_bootstrap, mcnemar_exact]
    pairs:
      - {id: T-H1, a: V4, b: V3}
      - {id: T-H2, a: V3, b: from_phase9_h2_comparator}
      - {id: T-H3, a: V4, b: V0}
      - {id: T-D1, a: V1, b: V2}
      - {id: T-D2, a: V5, b: V4}
  attention:
    variants: [V0, V4]
    randomisation:
      levels: {attention_head: attention_uv, encoder_and_head: instance_encoder}   # Phase 10 cascade stage names (UNVERIFIED)
      seeds: [1337, 1338, 1339, 1340, 1341]
      flag_median_abs_rho_ge: 0.5
      flag_level: encoder_and_head
    deletion: {q_percent: [1, 5, 10, 20], random_draws: 20, seed: 1337, score: predicted_class_probability_raw}
    stability: {fold: true, seed: true, topk_fraction: 0.10}
    channel_gate_summary: true
  shortcut_review_trigger: {test_roc_auc_gt: 0.95}
  ```

  `from_phase9_h2_comparator` is resolved from `<ablation_run>/stats/comparisons.json` (`h2_comparator.variant`, equal to the H2 row's `b`, 09 D-32). It is never re-chosen on the test. The published report path is fixed (D-30) and is not configurable.

### D. Prediction path (one implementation)
- **D-11 Bags:**
  - For each (member, test slide), parts are resolved per the member contract's `encoders[]` through Phase 5's multi-part `resolve_bags`. Parts are grouped by `extraction_id` and concatenated in contract order. The `extraction_id` must equal the Phase 7 pin (`cv_split.json.extraction_ids`, 07 D-13; and `cohort_extractions_v1.json` where Phases 7/8 land it, in which case both must agree).
  - `check_features_compatibility(contract, manifests)` (CTR-04) runs, and the **full bag** is used, with no subsampling. Subsampling happens only in training (`bag_dataset.py:161-164`).
  - A missing part → exit **6** (`missing_test_features`); a part whose identity disagrees with the pin or with its sibling parts → exit 6 (`misaligned_features`); slides are never skipped. Every member is scored on the identical slide set; a mismatch → exit 6 (`slide_set_mismatch`) (D-40).
  - Preflight checks test-slide coverage for all three encoders by calling Phase 8's torch-free `verify_cohort_features(processed_dir, extraction_rows, encoder_identities)` (08 D-39) directly, restricted to the test slides. The result goes to `<run>/preflight_coverage.json`. `prepare_features.py --verify-only` is never run here, because it would overwrite Phase 8's R evidence.
- **D-12 Predictor:**
  - New torch module `src/ai/wsi_ai/inference/batch_predict.py`: `predict_member(checkpoint_dir: Path, slide_ids: list[str], *, processed_dir, dataset, extractions, device, instance_chunk_size=16384, return_attention=True) -> list[MemberPrediction]`.
  - It builds `MILPredictor(contract, model, device, instance_chunk_size)` (`predictor.py:39-50`) from `load_checkpoint` (factory after Phase 5) and calls `predict(embeddings, return_contributions=False, return_instance_stats=<True only for concat_channel_attention>)` (09 D-18). This is the same class and chunk size as the app (`pipeline.py:145-151`).
  - `trainer.evaluate_bags` (`trainer.py:190-226`) is **not** used: it runs the unchunked forward and is not the app path.
  - The default device is `cpu`, which keeps the GPU free and needs no lease (R-26 allows the lease off only with cpu). With `--device cuda` the R-26 order applies through Phase 5 `gpu_session(device="cuda", mode="on", holder_kind="cli", purpose="heldout_eval", …)`: `GpuLease` → `unload_ollama_models` → `check_cuda_headroom` → only then `resolve_device` / CUDA init. Failure → exit **5** (`GPU_BUSY_EXIT_CODE`, reason code `gpu_busy`, stderr JSON per 05 D-46), never a silent CPU fallback (R-02, D-40).
  - The run records `torch.get_num_threads()`.
- **D-13 Parity gate (preflight; it blocks the unlock):**
  - For the deployed member, compare `predict_member` logits against the stored app `result.json.class_logits` (09 D-21) on dev slides that already hold a completed result for the deployed model (from Phase 9 `verify_inference.py`).
  - If there is none, run `run_slide_inference` in-process on the first dev slide by sorted `slide_id` (the 07 D-04 rule; a dev slide only) with `extraction=FeatureExtractionConfig(device=<plan inference.device>)`. The default `"auto"` (`extractor.py:71`, resolved at `pipeline.py:105` and used for the predictor at `:145-147`) would initialise CUDA without the lease. With cuda, the R-26 order runs first.
  - `max |Δlogit| ≤ parity_tolerance_logit` (1e-3), otherwise exit 3. `parity.json` (run top level) = `{slide_id, inference_id, max_abs_logit_diff, tolerance, device_eval, device_app}`, where `device_app` is the device actually used for the stored or in-process result.
- **D-14 Outputs (R-27, R-28):**
  - `test/predictions.jsonl`, schema `heldout-prediction/1.0`, one line per (member, slide): `{member_id, variant_id, model_id, weights_sha256_prefix, slide_id, patient_key, site_id, true_index, true_label, logits:[z_LUAD,z_LUSC], probabilities:{…}, temperature|null, calibrated_probabilities|null, predicted_label, patch_count, bag_feature_key}`.
  - `patient_key = wsi_ai.tasks.labels.patient_key(task_id, patient_id)` = `"pat_" + sha256(f"{task_id}|{patient_id}")[:16]` (Phase 5, R-27). It is the only patient identifier in any Phase 16 output: predictions, `attention.h5` attrs, strata membership, aux files and REPORT appendices. It keys the cluster bootstrap and the paired indices. The TCGA barcode (`patient_id = cases.submitter_id`, `^TCGA-[A-Z0-9]{2}-[A-Z0-9]{4}$`, 06-CONTEXT §C) exists only in memory.
  - `test/attention.h5`: group `/<member_key>/<slide_id>` holding dataset `attention` float32 `[N]` (row i = manifest row i) and, for `frozen:V4` only, `channel_gate_mean` `[N, B]` (09 D-20 naming). Attrs: `patch_count`, `extraction_id`, `patient_key`. `member_key` = member_id with `:` → `__`.
  - Every output is checked with `wsi_ai.privacy.scan_public_payload` (R-28): no TCGA barcode, GDC UUID, slide_ref/file name or path-like value. Internal ids (`slide_…`, `feat_…`, `ext_…`) are allowed only in these git-ignored run files. The card, the API and the published report must pass the full scan.
  - The scan first runs in **preflight, before the lock**: the metadata part of every record (member ids, slide ids, patient keys, sites, labels) is built for the test slides without scoring any model and scanned (exit 3). It runs again on every written file. A hit after the unlock is a code bug handled by `--rerun` (D-02), never by a new access.

### E. Metrics, uncertainty, calibration (EVV-01)
- **D-15 `src/ai/wsi_ai/evaluation/heldout.py`:** (torch-free, NumPy/SciPy). It only wraps and aggregates (R-36): Phase 5 `wsi_ai.evaluation.{metrics, calibration, uncertainty, stats}` (names per 05-PLAN) and the existing `classification_metrics`/`binary_auroc` (`metrics.py:22`, `:97`).
  - `load_predictions(path) -> list[dict]`.
  - Bootstrap indices come from the Phase 5 cluster bootstrap (`wsi_ai.evaluation.stats`, generic cluster key, R-36), called with cluster key `patient_key` and class strata. If it cannot return the index matrix, it is extended **there** (for example `cluster_bootstrap_indices(cluster_keys, strata, *, B, seed) -> np.ndarray[B, n]`), never re-implemented here. The matrix is generated once from the sorted `patient_key`s and shared by every member, so comparisons are paired. Phase 7 `pooled_oof_metrics` uses the same function.
  - `heldout_metrics(preds, class_names, *, indices, wilson_alpha, ece_bins, temperature) -> dict`.
  - `calibration_on_test(preds, temperature, *, ece_bins, indices) -> dict`.
  - `paired_comparison(preds_a, preds_b, *, indices) -> dict`.
  - `cv_vs_test(cv_summary_variant, test_metrics_variant) -> dict`.
  - `held_out_card_block(member_metrics, calibration, attention_summary, access, n) -> dict`.
- **D-16 Metric set per frozen member:** (V0–V5; the registered V0/V4 are the same checkpoints, R-29):
  - `roc_auc` (LUSC positive; binary AUC is symmetric, EVALUATION §3.4), `balanced_accuracy`, `accuracy`, `macro_f1`, per-class precision/recall/F1 and the confusion matrix (from `classification_metrics`);
  - `pr_auc.{LUAD,LUSC}` (step-wise AP) with `prevalence`;
  - `brier`, `nll`, `ece_em5`, `ece_ew10`.

  Each value is `{value, ci95, ci_method: "patient-cluster stratified bootstrap, B=10000, percentile", n_patients, n_slides, undefined_resamples, reason}`. `accuracy` and each class recall add `wilson95` (Phase 5 `uncertainty`). BCa is reported for the deployed `roc_auc` only if Phase 5 `stats` provides it, labelled "secondary; unstable at n≈30"; otherwise it is omitted with the reason "not provided by wsi_ai.evaluation.stats". Undefined values → `null` + reason (the existing convention). Auxiliary (fold/seed) members get only `roc_auc`/`accuracy` in `aux_metrics.json`, labelled "auxiliary model; not an estimate of any deployed model".
- **D-17 Calibration on the test:** (EVALUATION §3.6).
  - T = the member checkpoint's `calibration.temperature`, whatever its `method` string (07 D-29 / 09 D-35), and equal to the `frozen_set.json` temperature (D-05). After-T = `softmax(logits / T)`.
  - `heldout.py` imports no fit function; a test monkeypatches `fit_temperature` to raise. A missing T → after-T `null` with the reason "no temperature in checkpoint".
  - `calibration.json`: per member, before/after `{brier, nll, ece_em5, ece_ew10}` with CIs, plus reliability bins `{count, mean_confidence, accuracy}` before/after.
  - Text: "Brier is the headline; ECE at n≈30 is noisy and biased upward".
  - Argmax is unchanged by T > 0 (asserted).
- **D-18 Selective prediction (conditional):** Only if the deployed model card defines `confidence_bands` chosen on OOF (07 D-30 sets `null`; 10 D-21 defines none for v1): report per-band coverage and accuracy-when-covered (Wilson) on the test, descriptive. Otherwise `selective_prediction: null` with the reason "no bands defined". No threshold is chosen on the test.

### F. Strata, comparisons, CV vs test
- **D-19 Strata:** (`strata.json`).
  - Uses Phase 7 `wsi_ai.evaluation.bias.load_acquisition_metadata(dataset, qc_csv)` (07 D-23; keyed by `slide_id`) and `stratified_metrics`. The columns are `site_id`, `scanner_id`, `mag_class` and `compression` (06 `slides_qc.csv`); joins are on `slide_id`, never on a barcode.
  - Strata: `site_id`, `scanner_id`, `mag_class`, `compression`, for every frozen member (REPORT shows V4 and V0).
  - Each level reports n, class counts, accuracy + Wilson, Brier, and AUC only if both classes are present (else `null` with "single-class stratum").
  - Labelled "descriptive; too small for inference". A single-level stratum (for example the 40×-only `X_MAG20` policy) is reported as such.
- **D-20 Comparisons:** (`comparisons.json`, descriptive only, `multiplicity: "none — descriptive"`).
  - Pairs as in D-10. There is a single frozen V0 (R-29), so there is no registered-vs-refit V0 pair.
  - Per pair: `delta_auc` with a paired bootstrap CI over the shared indices, `delta_accuracy`, `delta_balanced_accuracy`, and exact McNemar `{b, c, n_discordant, p_exact}` (Phase 5 `mcnemar_exact`), plus `min_discordant_one_direction_for_p05: 6` (EVALUATION §3.8).
  - `wording` comes from `wording.descriptive_comparison_wording(a, b, metric, delta, ci95, n)`, a thin wrapper over Phase 9 `comparison_wording(..., family="descriptive")` (09 D-33) that adds the test-set context: `{"code": "descriptive", "text": "Descriptive test-set difference {a} − {b}: Δ = …, 95 % CI […] (not a confirmatory test; n = …)"}`. It never returns better/worse, and the Phase 9 `BANNED_PHRASES` still apply.
  - `cv_confirmatory_wording` is copied verbatim from Phase 9 `stats/comparisons.json` for H1–H3.
- **D-21 CV vs test:** (`cv_vs_test.json`).
  - Per variant: CV AUROC mean, SD and corrected CI, plus pooled-OOF AUROC [CI], from `<ablation_run>/stats/table5.json` (09 D-32; for V0 this is the Phase 9 V0 CV, which `v0_reproducibility.json` ties to the Phase 7 run). They sit next to the test AUROC [CI] and `delta_cv_minus_test` (descriptive), each with its label. The V0 card keeps its own Phase 7 `cv_estimate`.
  - Shortcut trigger: if the deployed test `roc_auc.value > 0.95`, set `shortcut_review_required: true` (DATASET §7.3, 07 D-22). The REPORT then adds the review section, and the card update needs a note (D-34).

### G. Attention checks on the test (EVV-02)
- **D-22 Scope and the one implementation:**
  - Variants: `attention.variants` = `frozen:V0` and `frozen:V4`. These are also the registered checkpoints (R-29), so each card's attention line describes its own weights. The headline is the deployed `frozen:V4`. Inputs are `test/attention.h5` and the members' bags.
  - Implementation: the Phase 10 XAI-06 library only (10 D-47, delivered by 10-03; names per 10-PLAN, UNVERIFIED): `wsi_ai.evaluation.attention_checks` (`spearman`, `summarize_randomization`, `summarize_deletion`, `stability`) and `wsi_ai.inference.attention_probes` (`randomize_cascade`, `attention_for_bag`, `deletion_probe`). `evaluate_test.py --stage attention` imports them and calls them in-process, under the evaluation's frozen subject and access count (R-49, D-39). It never spawns `experiments/attention_checks.py`, whose `--split test` is refused without any grant.
  - The semantics of D-23..D-25 are fixed here. Where the Phase 10 module lacks one (for example `topk_jaccard`, flip rates or the per-draw RNG) or differs, 16-02 changes **that module**, with tests in `src/ai/tests/test_attention_checks.py`, and records the change in its SUMMARY. No parallel helper is added.
  - **Amended 2026-10-19 (user, at plan-phase; RESEARCH A3/C8):** RNG semantics are the one exception. The randomisation and deletion RNG stay as the Phase 10 library implements them (see the D-23 and D-24 amendments). Every other gap (for example `topk_jaccard`, flip rates, seed-averaged summaries with CIs, stability CIs) is still added to the owner module.
  - If XAI-06 has not landed, that is a Phase 10 gap and 16-02 is blocked.
- **D-23 Randomisation:** (Adebayo cascading, via `randomize_cascade`).
  - Phase 10's cascade re-initialises `classifier` → `attention_w` → `attention_u`/`attention_v` → `instance_encoder` (`abmil.py:73-81`). For dual-path, Phase 9's `DualPathInstanceEncoder`, including the aligners and fusion, sits inside `instance_encoder`.
  - The two pre-registered levels are cascade stages. `attention_head` = the stage through `attention_u`/`attention_v` (w, u and v re-initialised). `encoder_and_head` = the stage through `instance_encoder`. The classifier is also re-initialised, which does not change attention (`_attention_logits`, `abmil.py:83-87`, does not use it).
  - Only these 2 stages × 5 seeds per variant run. They are the 20 derived recipes of the access set, so no stage can be added after the freeze.
  - Re-initialisation: `copy.deepcopy`, `torch.manual_seed(seed)`, then `reset_parameters()` on every re-initialised submodule in `named_modules()` order. The parent is unchanged (asserted).
  - **Amended 2026-10-19 (user, at plan-phase; RESEARCH A3/C8):** the re-initialisation RNG follows the Phase 10 library as it stands, not the line above. Stages are cumulative, the seed for each stage is `seed + stage index`, and each stage resets its own `module.modules()`. This is deterministic per seed and leaves the parent unchanged (tested by 10-06). The `rand:<parent>:<stage>:<seed>` recipe ids describe this scheme. The plan and REPORT.md record it as a one-line deviation from the original D-23 text. The library RNG is not changed.
  - Seeds 1337–1341. Per slide: Spearman ρ (average ties) between trained and randomised attention, averaged over the seeds, plus top-10 % Jaccard.
  - Aggregate: median, mean and a patient-cluster bootstrap CI over slides (Phase 5, R-36).
  - Pre-registered flag (a flag, not a gate): `insensitive_to_parameters = median |ρ| ≥ 0.5 at encoder_and_head`.
- **D-24 Deletion:** (via `deletion_probe` and `summarize_deletion(records, qs, groups=patient_key, B=protocol B, seed=1337)`).
  - For q ∈ {1, 5, 10, 20} %, k = max(1, ⌈q·N/100⌉), keeping ≥ 1 patch.
  - The top-k are chosen by trained attention (ties by row index). The random baseline uses 20 draws with `np.random.default_rng([1337, draw, slide_index])`.
  - **Amended 2026-10-19 (user, at plan-phase; RESEARCH A3/C8):** the random baseline keeps the Phase 10 library RNG, `np.random.default_rng((seed, int(q)))`, shared across slides, with the mean taken over the `n_random` draws. This replaces the per-draw `default_rng([1337, draw, slide_index])` in the line above. The plan and REPORT.md record it as a one-line deviation. The rest of D-24 (k, score, Δ, d, CIs, flip rates, wording) is unchanged.
  - Score = the raw softmax probability of the originally predicted class (as 10 D-49). Δ = p_orig − p_reduced; per slide, d = Δ_top − mean(Δ_random).
  - Report per q: mean Δ_top, mean Δ_random, mean d with a bootstrap CI over slides, and the flip rates.
  - Wording: "a larger drop for top-attended patches is consistent with reliance on them; it does not validate localisation".
- **D-25 Stability:** (via `stability`).
  - **Fold:** per repeat, the 10 pairs among the 5 `fold:V:r{r}f*` models, Spearman per slide averaged over the 30 pairs; also frozen-vs-fold over 15 pairs.
  - **Seed:** `frozen:V4` vs `seed:V4:{3337,3338}` plus the seed pair (3 pairs); `null` with a reason if D-08 skipped them.
  - Top-10 % Jaccard is reported too. All aggregates get bootstrap CIs over slides.
- **D-26 Channel-gate summary:** (V4 only). Uses `Prediction.instance_stats["channel_gate_mean"]` `[N, B]` (09 D-18/D-20), stored by the run stage in `test/attention.h5`: per slide, the mean gate per branch and its attention-weighted mean, labelled "channel-gate summary, not importance; association only".
  - `attention_checks.json` (schema `heldout-attention-checks/1.0`; it embeds the Phase 10 summaries) ends with `caveats`:
    - attention is not explanation (Jain & Wallace 2019);
    - association, not localisation (paper wording);
    - TCGA DX slides have no region annotations, so no localisation accuracy is claimed;
    - the top-k gallery is not pathologist-reviewed.

### H. CLI, run layout, manifest
- **D-27 CLI:** (run from the repo root by convention; nothing depends on the CWD, R-25):

  ```
  src/backend/.venv/bin/python experiments/evaluate_test.py --config experiments/configs/heldout_eval.yaml \
    --stage {preflight,seed-refits,freeze,run,attention} [--run-dir RUN] [--confirm-unlock] \
    [--new-test-access --reason TEXT] [--rerun --reason TEXT] [--device cpu|cuda] [--lease-timeout 600] \
    [--allow-synthetic-fixture]
  ```

  - A relative `--config` resolves against `repo_root()`. Data directories come from `wsi_ai.runtime.paths`.
  - The run id is `YYYYMMDD-HHMM_heldout_<plan-sha8>` (EVALUATION §7). `preflight` without `--run-dir` creates the run; later stages require it.
  - `--run-dir RUN` is a run id, or a path that resolves (against the repo root, never the CWD) to a direct child of `experiments_runs_dir()`. Anything else → exit 2. The same resolver (in `wsi_ai.runtime.paths`, added there if Phase 5 lacks it) serves `heldout_report.py` and `update_model_card.py`.
  - `--allow-synthetic-fixture` is for tests only. It accepts synthetic members and forces `SYNTHETIC-TESTED`. It refuses to run unless the resolved lock dir and runs dir lie outside the real repo `data/` and `experiments/runs/` (tests point the `WSI_*` overrides at tmp, R-40). It does not skip the plan git check.
  - Exit codes follow the shared 07 D-05 table (R-41; D-40 lists the reason codes): 0 ok · 2 config/usage (run dir outside `experiments/runs/`; outputs exist without `--rerun`; `run` without a frozen set) · 3 sha/split/`test_set_sha256`/plan/frozen-set/parity/leakage/sanitisation mismatch or plan uncommitted · 4 access refused (no `--confirm-unlock`; lock count ≠ 0 before the first access; different subject; attention before the unlock) · **5 `gpu_busy`** (lease or headroom failure with `--device cuda`; never a CPU fallback) · **6 missing or misaligned test features, or a slide-set mismatch across members**.
  - stdout always ends with `test accessed N time(s)`. The summary JSON on stdout lists the absolute resolved paths (R-25); files in the run dir hold only repo-relative paths.
- **D-28 Layout:** `experiments/runs/<run_id>/`:
  - top level: `run_manifest.json`, `config.yaml`, `eval_protocol.yaml`, `preflight.json`, `preflight_coverage.json`, `parity.json`;
  - `aux/seed_refits/…`;
  - `test/{test_access_set.json, test_access.json, predictions.jsonl, attention.h5, metrics.json, calibration.json, strata.json, comparisons.json, cv_vs_test.json, aux_metrics.json, attention_checks.json}`, plus `test/rerun_<n>/…` for reruns (D-02);
  - `model_cards/<model_id>.{before,after}.json`, `REPORT.md`.

  Every JSON's top level carries `test_access_count`, `rerun_count`, `subject_sha256`, `honesty_level` and `label`.
- **D-29 `run_manifest.json`:** is written by the Phase 5 writer with:
  - `kind: heldout`, commit and dirty flag, the plan/protocol/split/frozen-set/subject sha, `plan_git_check`, and `test_lock{task_id, test_set_sha256, lock_file_rel}` (the split sha stays provenance);
  - member weight shas, software (python, torch, numpy, scipy, timm), hardware, device and threads;
  - `test_access_count`, `lock_file_sha256_after`, `reruns[]`, `deviations[]`, `prior_test_inferences[]` and per-stage seconds.

### I. Model report vs the paper (EVV-03)
- **D-30 `experiments/heldout_report.py --run-dir RUN [--paper-values experiments/configs/paper_reference_values.yaml] [--publish]`:** (torch-free; renders from JSON only; `--run-dir` resolved as in D-27, `--paper-values` against the repo root).
  - Sections:
    1. header (run id, commit, honesty, "test accessed N time(s); recomputed R time(s)", `lock_file_sha256_after`, n patients/slides/institutions, class counts);
    2. held-out table for V0–V5 (registered members marked; V4 deployed);
    3. CV vs test;
    4. descriptive comparisons, next to the Phase 9 confirmatory wording;
    5. calibration;
    6. strata;
    7. attention checks and caveats;
    8. paper Tables 3/4/5 and per-class AUC/AUPRC (D-32);
    9. the small-n statement;
    10. deviations and reruns;
    11. limitations (EVALUATION §8 honest 5);
    12. the shortcut review (if triggered);
    13. disclosure (D-04);
    14. provenance.
  - `--publish` writes only `<repo>/docs/vision-heldout-report.md` (fixed path). It holds aggregates only: no slide ids, patient keys, inference ids or per-slide rows, and it must pass the full `scan_public_payload` (R-28). It refuses a SYNTHETIC run (exit 2).
  - Banned wording (tested) is phrase-level. It applies to the REPORT body, the published copy, the card's held-out block and the new held-out UI strings only, never to whole components. One pattern list in `wording.py` extends Phase 9's `BANNED_PHRASES`:
    - "outperform", "no difference", "equivalent", "proves", "state-of-the-art", "clinically proven", "diagnostic accuracy";
    - "validated" unless preceded by "not", so "not clinically validated" and the pipeline disclaimer "not validated explanations" pass;
    - "severity" in the new held-out strings, except inside "not severity" (XAI-04 "model confidence (not severity)").
- **D-31 `experiments/configs/paper_reference_values.yaml`:** Transcribed from the local PDF `docs/s44163-026-01492-w.pdf` and verified with `pdftotext` (2026-09-29):
  - Table 3 (p. 16): all 45 rows (5 models × 9 optimiser/lr/batch settings: AdamW bs 16, AdamW bs 32, SGD at each lr), train/"test" accuracy, each with its optimiser, lr and batch size;
  - Table 4 (p. 17): CV acc ± SD, Δ, CI, Welch p, Holm p, Cohen's d;
  - Table 5 (p. 19): accuracy/F1;
  - per-class ROC-AUC/AUPRC (pp. 17–18).

  The file is committed to git (it holds public paper values only); Phase 18 consumes it as its paper-values snapshot. Every entry carries `page`, `modality: "2-D CT, 4 classes"`, `protocol_note: "5-fold CV; 'test' and validation conflated (PAPER.md P3)"` and `comparable: false`. Table 3/4 entries add `config_note: "the best Table-3 rows use different optimiser/lr/batch settings, although p. 15 claims one configuration and Table 4 a unified lr 1e-4 / batch 16"`.
- **D-32 Mapping:**
  - **Table 3** ↔ Phase 7 pilot G (`pilot_g.json`: lr {1e-4, 5e-4} on V0 repeat 0; batch → one bag per step), labelled "model-selection, not test".
  - **Table 4** rows: ResNet50 ≈ V0; ConvNeXt-Tiny ≈ V1 (ours is ConvNeXtV2-T); Swin ≈ V2; AGDPF-Net ≈ V4. ResNet50 + MobileNetV2 is "not reproduced".
    - Columns: paper CV acc ± SD | our CV AUROC/acc (Phase 9) | our test AUROC/acc [CI].
    - Statistics: paper Welch/Holm/d next to our corrected paired t + Holm (Phase 9, CV) and the descriptive test ΔAUC.
  - **Table 5**: V1, V2, V3 and V4, plus the V5 control. The paper acc/F1 sits next to our CV acc/macro-F1/AUROC and our test values.
  - Paper per-class AUC/AUPRC sits next to our binary AUC and the per-class PR-AUC.

### J. Model card, API, UI
- **D-33 `src/ai/wsi_ai/models/model_card.py` → schema `model-card/1.2`:** Phase 7 created 1.0 (07 D-30) and Phase 9 took 1.1 (09 D-37). 1.2 is additive; 1.0 and 1.1 still validate.
  - New `apply_held_out_results(card, block) -> dict` sets `metrics.held_out_test` to:
    - `status: "evaluated"`, `label` (D-01), `text` (for example "Held-out test (site-disjoint; 30 patients, 5 institutions; test accessed 1 time(s)): ROC-AUC 0.xx (95 % CI a–b)");
    - `test_access_count`, `rerun_count`, `evaluated_at`, `test_run_id`, `subject_sha256_prefix`, `lock_file_sha256_after_prefix`, `member_id`, `member_weights_sha256_prefix`. Hashes are 12-hex prefixes, so the ModelCard's "no 64-hex string" rule holds (10 D-38);
    - `n_patients`, `n_slides`, `n_institutions`, `class_counts`;
    - `metrics{roc_auc, balanced_accuracy, accuracy(+wilson95), macro_f1, pr_auc{LUAD,LUSC}, brier{before_t,after_t}, ece_em5{…}, nll{…}}`;
    - `calibration_note: "T fitted on pooled CV out-of-fold logits, never on the test"`, `comparison_note`, `small_n_note`, `shortcut_review|null`;
    - `attention_checks{randomisation_median_rho, deletion_d_q10, fold_stability_median_rho, caveat}` only when the checks ran on this card's exact `weights_sha256`; otherwise `null` with a reason.
  - It also updates `honesty_note` and appends a limitation ("held-out n≈30: wide CIs; cannot rank variants").
  - `validate_model_card` rules for `evaluated`:
    - `test_access_count ≥ 1` and `ci95` of length 2;
    - the label starts with "held-out estimate" and `n_patients ≥ 1`; no text says "evaluated once" when `test_access_count > 1`;
    - `test_run_id` matches `^\d{8}-\d{4}_heldout_[0-9a-f]{8}$`, and `member_weights_sha256_prefix` equals the card's `weights_sha256_prefix`;
    - the whole card passes `wsi_ai.privacy.scan_public_payload` (R-28: anchored `PATH_LIKE`, `TCGA_BARCODE`, `GDC_UUID`, `INTERNAL_ID`). There is no bare "no `/`" rule, and the default label and text pass (tested).
- **D-34 `experiments/update_model_card.py --run-dir RUN --model-id ID [--shortcut-review-note TEXT] [--dry-run]`:**
  - The models dir comes from `wsi_ai.runtime.paths` (R-25) and the model dir from `model_registry.resolve_dir`. `--run-dir` is resolved as in D-27 (exit 2 outside `experiments/runs/`).
  - R-29: the registered `checkpoint.json.weights_sha256` must equal the full `weights_sha256` of a frozen member (directly or as its alias), and the card's `weights_sha256_prefix` must match; otherwise exit 3.
  - It refuses a SYNTHETIC run for a trained model (exit 2) or a run with no recorded access (exit 4).
  - An invalid card → exit **7**; a shortcut trigger without a note → exit **8**. These are the 07 D-05 meanings (7 = model card invalid, 8 = shortcut review required). Earlier drafts used 6 and 7, but 6 means missing features in the shared table (R-41, D-40).
  - It writes the before/after copies into the run, then does a same-dir tmp write plus `os.replace` of `model_card.json` only. `checkpoint.json` and the weights are sha-checked unchanged, so `inference_id` is unaffected.
  - It is applied to every registered frozen member: V4 (`tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1`, deployed) and V0 (`tcga_nsclc_v0_abmil_resnet50trunc_v1`), plus V1–V3/V5 if Phase 9 registered them.
- **D-35 Backend:** (torch-free, additive, no routes or settings).
  - `ModelInfo` (`schemas/analysis.py:60-72`, plus the Phase 7 fields) gains `held_out_roc_auc: dict[str, Any] | None = None` (`{value, ci95, n_patients, n_institutions, label}`) and `held_out_test_access_count: int | None = None`.
  - Both are filled in `AnalysisService.list_models()` (`analysis_service.py:119-137`) from `load_model_card`, and `held_out_test_status` becomes `"evaluated"`.
  - Phase 10's `ModelCardView` (`app/schemas/explainability.py`, 10 D-20) gains a typed, additive `HeldOutTestView` for `metrics.held_out_test` (hash prefixes only). The screening summary's existing `held_out_test_text` (10 D-21) carries `block.text`; no new field is added.
  - API responses pass `scan_public_payload` (tested). The import guard (`test_analysis_api.py:178-196`) stays green.
  - 2026-10-22, pointer by gap plan 16-38: the dict typing of `held_out_roc_auc` is superseded by the typed five-key `HeldOutRocAuc` model (IN-06b, 16-31); see the ADR-58 amendment (gap closure 16-30 to 16-33) in docs/DECISIONS.md.
- **D-36 Frontend:**
  - `services/api.ts` `ModelInfo` and the card-view type mirror the new fields.
  - The `AnalysisPanel` line `analysis-held-out-status` (Phase 7) shows "Held-out ROC-AUC {v} (95 % CI {lo}–{hi}) · {n} patients, site-disjoint · test accessed {N} time(s)" when evaluated, and is unchanged otherwise.
  - The Phase 10 ModelCard (`src/frontend/src/features/screening/ModelCard.tsx`) renders a held-out table (metric, value, CI, method), the "held-out estimate" label, the access and rerun counts, the attention-check line and the caveat.
  - i18n keys `modelCard.heldOut.{title,label,accessCount,smallN,attentionCaveat}` go in `src/frontend/src/i18n/{en,vi}.ts` (10 D-41), with VI marked UNVERIFIED (R-21).
  - The D-30 banned wording applies to these new strings only.
  - The PDF (Phase 15, if landed) picks up the card automatically.
- **D-37 Docs and ADRs:**
  - Update:
    - `experiments/README.md` (held-out procedure; "the test is spent after access 1"; reruns);
    - `docs/DEV_GUIDE.md` §Experiments (the rule after the unlock);
    - `docs/ARCHITECTURE.md` §Data flows / §On-disk artifacts (access set, lock, card 1.2);
    - `docs/TODO.md` (EVV items at L, or EVV-02 partial per D-08), `AGENTS.md` (counts);
    - `.planning/REQUIREMENTS.md` traceability;
    - the `.planning/research/SUMMARY.md` "Key numbers" rows "Expected LUAD-vs-LUSC performance" and "Test set" (M, with CIs).
  - Two ADRs, using the next free numbers:
    - (a) "Single held-out unlock with a frozen access set (frozen V0–V5 per R-29, auxiliary fold/seed models, derived recipes), an idempotent lock, versioned reruns and CPU evaluation through the app predictor";
    - (b) "Model card 1.2 held-out block; descriptive-only test comparisons; T never fitted on the test; pseudonymous patient keys in every output".

### K. Contract reconciliation (2026-09-29; SUMMARY R-41, R-49)
XR-01 (one TestLock key) is applied in D-03, D-06, D-07, D-10 and D-29. The remaining findings are applied here.
- **D-38 Explicit prerequisites (XR-17, R-37):** Scheduling relies only on the explicit `depends_on` edges below, never on the Track-A order or on transitive assumptions. It separates code gates (synthetic development may start) from real-data gates (the unlock and every L artifact).
  - **Code gates, hard:** 10-03 (the XAI-06 attention library, 10 D-47) for 16-01 and 16-02, because the preflight recipe dry check instantiates every D-23 stage before the freeze, so a missing function would surface only after the access. Also 05-01..05-04, 06-01..06-03, 07-02/07-03, 08-02/08-03, 09-01..09-03 (per plan below), and 10-01/10-02 for 16-02.
  - **Real-data gates, hard** (`--stage freeze` and `--stage run --confirm-unlock` refuse until they hold; checked by preflight):
    - the 09-03 real sequence is complete: `refit/frozen_set.json` + `.sha256` exist (09 D-36, with `test_set_sha256`), V1–V5 are registered and V4 is `deployed`;
    - the Phase 8 test-slide caches are N/N on the pinned extraction (`verify_cohort_features`, D-11);
    - the Phase 7 frozen split and registered V0 exist (07-02/07-03 real tasks).
  - Nothing here needs a new direct edge where one is already guaranteed transitively (for example 05-xx through 09-03). ROADMAP §Phase 16 "Depends on" must name Phase 10 (10-03) explicitly; that edit belongs to the orchestrator (XR-17/XR-18).
- **D-39 One path to held-out attention (XR-15, R-49):**
  - Held-out attention exists **only** as `evaluate_test.py --stage attention`, which calls the Phase 10 library in-process on the members' test bags. The Phase 10 CLI `experiments/attention_checks.py` refuses `--split test` without acquiring any grant; its `--new-test-access` test-unlock branch does not exist (R-49; Phase 10 removes it).
  - The stage reuses the evaluation grant:
    1. read-only, it checks that `TestLock.accesses()` already holds an access with this run's `subject_sha256`; otherwise exit 4 `attention_before_unlock`. This read-only check comes first, because Phase 5 would grant a first access to a SYNTHETIC-TESTED subject without confirmation;
    2. it calls `acquire(subject, new_access=False, confirm_first_access=False, …)` with the **same** subject, which returns `is_new: false` and appends an evaluation `{run_id, at}` to that access;
    3. it writes `test/attention_access.json` with the Phase 5 writer (same `test_set_sha256` and `subject_sha256`, `is_new: false`).
  - The 20 randomisation recipes (D-23) are part of that subject, so the stage cannot add a stage or a seed. The access count stays 1.
  - The legitimate `TestLock` users stay: the Phase 5 training guard (05 D-43), Phase 16 (`run`, reruns, `attention`) and Phase 17.
- **D-40 Exit and reason codes (XR-12, R-41):** Every Phase 16 CLI (`evaluate_test.py`, `heldout_report.py`, `update_model_card.py`) uses the 07 D-05 table. Code 75 is not used anywhere. On failure, stderr carries one JSON line `{"error": <reason_code>, "reason", "message"}` (the 05 D-46 shape), and `run_manifest` records the last failure's code:

  | Exit | Reason codes |
  |---|---|
  | 2 | `config_invalid`, `run_dir_outside_runs`, `outputs_exist_without_rerun`, `frozen_set_missing`, `synthetic_run_refused` |
  | 3 | `split_sha_mismatch`, `test_set_sha_mismatch`, `plan_uncommitted`, `plan_protocol_mismatch`, `frozen_set_mismatch`, `parity_failed`, `leakage_detected`, `sanitisation_failed` |
  | 4 | `test_lock_count_nonzero`, `first_access_requires_confirmation`, `new_test_access_requires_reason`, `reason_too_short`, `attention_before_unlock`, `synthetic_member_in_real_run`, `no_recorded_access` |
  | 5 | `gpu_busy` (a lease wait timeout or a failed headroom check, `--device cuda` only) |
  | 6 | `missing_test_features`, `misaligned_features`, `slide_set_mismatch` |
  | 7 | `model_card_invalid` (`update_model_card.py`) |
  | 8 | `shortcut_review_note_required` (`update_model_card.py`) |

  - Exit 5 is contention and may be retried; exit 6 is deterministic missing or misaligned data and is never retried as contention. Neither switches to CPU silently: a cuda run that cannot get the lease exits 5, and scoring runs on CPU only when the requested device is cpu (the plan's `inference.device: cpu` default or `--device cpu`).
  - `GPU_BUSY_EXIT_CODE` is imported from Phase 5 `gpu_session`, never redefined.

### Claude's Discretion
- Internal structure and logging of `evaluate_test.py`, `heldout.py` and `batch_predict.py`, provided the public names, schemas and exit codes above are kept.
- Vectorisation of the bootstrap inside the Phase 5 function. BCa for more metrics only if Phase 5 `stats` provides it (always labelled secondary).
- Optional figures rendered from JSON: only if matplotlib is already importable, never the only record, never a new dependency.
- Whether auxiliary fold-model metrics appear in a REPORT appendix. REPORT column order, and whether CSV copies of the tables are written (patient keys only).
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
  - modify `src/ai/wsi_ai/evaluation/wording.py` (`held_out_label`, `descriptive_comparison_wording`, banned patterns), `src/ai/wsi_ai/evaluation/stats.py` (only if the shared index matrix is missing, R-36), `src/ai/wsi_ai/runtime/paths.py` (only if the run-dir resolver is missing, R-25), `experiments/refit_model.py` (`--seed` only if absent), `src/ai/tests/test_inference.py`, `experiments/README.md`, `docs/DEV_GUIDE.md`.
- **Tasks:**
  1. `wording.py` additions → wording tests.
  2. `heldout.py` (D-15..D-21), delegating statistics to Phase 5 → `test_heldout_eval.py` hand-computed tests.
  3. `batch_predict.predict_member` (D-11, D-12, D-14) → parity test vs `run_slide_inference`.
  4. `evaluate_test.py` stages preflight/seed-refits/freeze/run, including reruns, the run-dir resolver, lock-state (TestLock key `test_set_sha256`, D-07), leakage and sanitisation checks, the real-data gates (D-38) and the exit/reason codes (D-40) (D-02..D-10, D-13, D-14, D-27..D-29) → synthetic CLI tests. If the Phase 5 `write_test_access_record` lacks `task_id`/`test_set_sha256`, add them there (D-07).
  5. Seed refits through `run_refit(seed=…)` → pin test (the default is unchanged).
  6. Docs (README, DEV_GUIDE).
  7. **Real sequence** (after tasks 1–6 are merged and green and every `depends_on` plan is complete, including the Phase 9 real runs):
     - the user commits `heldout_eval.yaml` with its pins;
     - `--stage preflight` (PASS: identity, leakage, lock count 0, coverage, parity ≤ 1e-3, sanitisation, recipe dry check);
     - `--stage seed-refits`;
     - `--stage freeze`;
     - **user approval**;
     - `--stage run --confirm-unlock`.

     Verify: `test/test_access.json.test_access_count == 1` and every EVV-01 JSON exists.
- **Tests:**
  - `src/ai/tests/test_heldout_eval.py`:
    - `test_heldout_metrics_match_hand_computed_toy`;
    - `test_auc_symmetric_and_pr_auc_per_positive_class_with_prevalence`;
    - `test_cluster_bootstrap_delegates_to_stats_keeps_patients_together_and_both_classes`;
    - `test_bootstrap_indices_shared_across_members_and_seeded`;
    - `test_wilson_interval_reference_27_of_30` ([0.744, 0.965] ± 1e-3);
    - `test_calibration_applies_checkpoint_temperature_and_never_fits`;
    - `test_missing_temperature_gives_null_after_with_reason`;
    - `test_mcnemar_exact_six_discordant_one_direction` (b=6, c=0 → p=0.03125);
    - `test_paired_delta_auc_identical_models_is_zero`;
    - `test_descriptive_wording_never_claims_better`;
    - `test_strata_single_class_auc_undefined_with_reason`;
    - `test_cv_vs_test_labels_and_shortcut_trigger`;
    - `test_outputs_carry_patient_key_never_barcode_or_path`;
    - `test_held_out_label_renders_access_count_and_passes_privacy_scan`.
  - `src/ai/tests/test_inference.py::test_batch_predict_matches_run_slide_inference` (same synthetic checkpoint and caches; |Δlogit| ≤ 1e-5; attention equal).
  - `experiments/tests/test_evaluate_test.py`. Synthetic cohort from the Phase 6 fixture generator (`TCGA-Z*` barcodes, so the real pattern is exercised): 24 dev + 12 test patients over 6 balanced sites; two synthetic encoders of 8 + 8 dims; tiny checkpoints from `save_checkpoint` with `synthetic_test_fixture`. The plan and protocol are committed into a tmp git repo, and the `WSI_*` overrides point the lock, runs, processed and models dirs at tmp (R-40). An autouse guard fails if the real `data/eval_locks/` or `experiments/runs/` change.
    - `test_preflight_missing_test_features_exit_6` (reason `missing_test_features`; XR-12);
    - `test_slide_set_mismatch_exit_6` (one member's bag set differs → exit 6, reason `slide_set_mismatch`; nothing is scored);
    - `test_gpu_busy_exit_5_never_cpu_fallback` (XR-12 acceptance): with `--device cuda`, `torch.cuda.is_available` monkeypatched true and the lease held by another process (Phase 5 test helper), `--stage run` exits 5 with stderr `error: gpu_busy`, writes no `predictions.jsonl`, never runs on CPU and does **not** acquire the TestLock (count unchanged);
    - `test_lock_path_keyed_by_test_set_sha256_invariant_to_dev_folds` (XR-01 acceptance): after an unlock, a second split file with the same test ids but different dev folds, and a whitespace re-serialisation, give the same `TestLock` path and `access_count()` (still 1); preflight on either exits 3 (`split_sha_mismatch`, provenance) without writing the lock; no file named `<cv_split_sha256>.json` is created under the locks dir; `test/test_access.json` carries `test_set_sha256` equal to the split's `test.slide_ids_sha256`;
    - `test_split_sha_mismatch_exit_3`;
    - `test_plan_uncommitted_or_protocol_mismatch_exit_3` (includes the plan = protocol settings check);
    - `test_deployed_registered_must_alias_frozen_v4_exit_3`;
    - `test_member_trained_on_test_slide_exit_3`;
    - `test_run_requires_confirm_unlock_exit_4`;
    - `test_lock_nonzero_before_first_unlock_exit_4`;
    - `test_unlock_single_access_and_rerun_versioned_same_access`;
    - `test_new_member_refused_then_second_access_with_reason` (XR-01 acceptance): after access 1, a new checkpoint set frozen in a new run dir against the same test ids exits 4 (`new_test_access_requires_reason`) with the count unchanged and a refusal logged in the lock; a reason under 10 characters exits 4 (`reason_too_short`); `--new-test-access --reason "…"` then gives count 2, with the reason recorded in the lock and in `test/test_access.json`;
    - `test_all_members_scored_on_identical_test_slide_set`;
    - `test_prior_test_inference_is_disclosed`;
    - `test_synthetic_run_labelled_never_held_out_estimate`;
    - `test_seed_refit_changes_weights_default_seed_unchanged`;
    - `test_run_outputs_pseudonymous_and_scanned_before_lock`;
    - `test_run_dir_outside_experiments_runs_refused_exit_2`.
- **Verification:**
  - `(cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_heldout_eval.py tests/test_inference.py -q)`;
  - `(cd experiments && ../src/backend/.venv/bin/python -m pytest tests/test_evaluate_test.py -q)`;
  - the full suites per AGENTS.md;
  - real, from the repo root (`<run_id>` is printed by preflight):
    - `src/backend/.venv/bin/python experiments/evaluate_test.py --config experiments/configs/heldout_eval.yaml --stage preflight`;
    - `… --stage seed-refits --run-dir <run_id>`, `… --stage freeze --run-dir <run_id>`, `… --stage run --run-dir <run_id> --confirm-unlock`;
    - `src/backend/.venv/bin/python -c "import json;d=json.load(open('experiments/runs/<run_id>/test/test_access.json'));assert d['test_access_count']==1"`;
    - `src/backend/.venv/bin/python -m wsi_ai.evaluation.test_lock status --cv-split data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json` → `access_count: 1`, and `lock_file_rel` ends with `<test_set_sha256>.json`.
- **Done when:**
  - the real `test/` directory holds `test_access_set.json`, `test_access.json` (count 1), `predictions.jsonl` (members × ≈30 slides), `attention.h5`, `metrics.json`, `calibration.json`, `strata.json`, `comparisons.json`, `cv_vs_test.json` and `aux_metrics.json`;
  - `preflight.json`, `preflight_coverage.json` and `parity.json` sit at the run top level;
  - the lock file `<eval_locks_dir>/tcga_nsclc_luad_lusc/<test_set_sha256>.json` shows 1 access;
  - all suites are green.
- **Wave:** 1 (the whole plan, including the user-gated real sequence; R-37).
- **depends_on** (explicit; D-38):
  - code: 05-01, 05-02, 05-03, 05-04 (`patient_key`, `load_cv_split` / `test_set_sha256`, factory, multi-part bags, `run_training`, evaluation library, `TestLock`, run manifest, `GpuLease` / `gpu_session`, paths); 06-01, 06-02, 06-03 (labels, QC CSV, `wsi_ai.privacy`, fixture generator); 07-02, 07-03 (`cv_analysis`, `bias`, `run_refit`, `model_card.py`); 08-02, 08-03 (`verify_cohort_features`); 09-01, 09-02, 09-03 (dual-path model, 1.1.0 inference path, `wording.py`); **10-03 (hard: the XAI-06 attention library for the recipe dry check, so no recipe is found missing after the freeze)**;
  - real-data gates (task 7 only): the 09-03 real sequence complete (`refit/frozen_set.json` + sha with `test_set_sha256`; V1–V5 registered; V4 deployed), the Phase 8 test-slide caches N/N, and the Phase 7 frozen split and registered V0.

### 16-02: Attention checks on test + model REPORT.md vs paper + model-card/UI update
- **Objective:** EVV-02 on the unlocked test under the **same** subject (no new access), a JSON-generated paper comparison, and held-out metrics visible in the card, API and UI.
- **Requirements:** EVV-02, EVV-03 (I+S → L; UI R).
- **Files:**
  - create `src/ai/tests/test_heldout_attention.py`, `experiments/heldout_report.py`, `experiments/update_model_card.py`, `experiments/configs/paper_reference_values.yaml`, `experiments/tests/test_heldout_report.py`, `src/backend/tests/test_phase16_heldout_card.py`, `docs/vision-heldout-report.md` (generated);
  - modify `experiments/evaluate_test.py` (`--stage attention`); Phase 10's `src/ai/wsi_ai/evaluation/attention_checks.py`, `src/ai/wsi_ai/inference/attention_probes.py` and `src/ai/tests/test_attention_checks.py` **only** where a D-23..D-25 semantic is missing or differs (recorded); `src/ai/wsi_ai/models/model_card.py`, `src/ai/tests/test_model_card.py`, `src/backend/app/schemas/analysis.py`, `src/backend/app/services/analysis_service.py`, `src/backend/app/schemas/explainability.py`, `src/backend/app/services/screening_service.py`, `src/backend/tests/test_analysis_api.py` and the Phase 10 screening/card test module, `src/frontend/src/services/api.ts`, `src/frontend/src/features/analysis/AnalysisPanel.tsx` and `.test.tsx`, `src/frontend/src/features/screening/ModelCard.tsx` and `ModelCard.test.tsx`, `src/frontend/src/i18n/{en,vi}.ts`, and the docs of D-37.
- **Tasks:**
  1. Wire the Phase 10 attention library (D-22..D-26), extending that module only where a fixed semantic is missing → `test_heldout_attention.py`.
  2. `--stage attention`, in-process, reusing the evaluation grant (D-39: read-only subject check, then an idempotent `acquire` of the same subject) → the lock count and the subject are unchanged after the stage.
  3. `paper_reference_values.yaml` (D-31) → a schema test with page and per-row configuration fields.
  4. `heldout_report.py` (D-30, D-32) → report tests.
  5. `model_card.py` 1.2 + `update_model_card.py` (D-33, D-34) → card tests; backend (D-35) and frontend (D-36) → API tests and vitest.
  6. **Real** (16-01 is complete, so the unlock is done):
     - `--stage attention --run-dir <run_id>`;
     - `heldout_report.py --run-dir <run_id> --publish`;
     - user-approved `update_model_card.py` for every registered frozen member (at least V4 and V0);
     - `test_phase16_heldout_card.py`;
     - a manual UI check (screenshot in the SUMMARY).
  7. Docs, ADRs, traceability, test counts.
- **Tests:**
  - `src/ai/tests/test_heldout_attention.py`:
    - `test_cascade_stages_map_to_preregistered_levels`;
    - `test_randomisation_deterministic_per_seed_parent_untouched`;
    - `test_classifier_reinit_leaves_attention_unchanged`;
    - `test_deletion_count_ceil_min_one_keeps_one_patch`;
    - `test_deletion_top_drops_more_than_random_on_planted_signal` (per-draw RNG seeded as D-24);
    - `test_stability_pairs_and_topk_jaccard`;
    - `test_channel_gate_summary_only_for_channel_attention`.
  - `src/ai/tests/test_model_card.py`:
    - `test_apply_held_out_results_sets_evaluated_block_v1_2`;
    - `test_evaluated_block_requires_access_ci_and_label`;
    - `test_default_held_out_label_and_text_pass_validation_and_privacy_scan`;
    - `test_held_out_block_rejects_barcodes_uuids_paths_internal_ids`;
    - `test_evaluated_once_rejected_when_access_count_gt_1`;
    - `test_model_card_1_0_and_1_1_still_validate`.
  - `experiments/tests/test_heldout_report.py`:
    - `test_report_rendered_from_json_prints_access_and_rerun_counts`;
    - `test_report_paper_values_not_comparable_with_row_configs`;
    - `test_report_banned_phrases_absent_negations_allowed`;
    - `test_publish_refuses_synthetic_run_and_passes_privacy_scan`;
    - `test_update_model_card_atomic_with_before_copy_and_full_sha_match`;
    - `test_update_model_card_requires_shortcut_note_when_triggered` (exit 8, reason `shortcut_review_note_required`);
    - `test_update_model_card_invalid_card_exit_7` (reason `model_card_invalid`; the card file is unchanged);
    - `test_attention_stage_same_subject_no_new_access`;
    - `test_attention_stage_reuses_evaluation_grant_in_process` (XR-15 acceptance): after `--stage run --confirm-unlock`, `--stage attention` leaves `access_count()` at 1 and appends an evaluation to `accesses[0]` with the same `subject_sha256`; `test/attention_access.json` has `is_new: false` and the same `test_set_sha256`; a spy shows that `TestLock.acquire` is called only with `new_access=False, confirm_first_access=False`, that the Phase 10 library functions (`randomize_cascade`, `deletion_probe`, `stability`) run in-process, and that no subprocess runs `experiments/attention_checks.py`;
    - `test_attention_before_unlock_exit_4`: on a frozen but not yet unlocked run (both SYNTHETIC-TESTED and real honesty levels), `--stage attention` exits 4 (`attention_before_unlock`) and the lock file is not created or changed;
    - `test_report_and_card_cli_refuse_run_dir_outside_experiments_runs`.
  - Backend:
    - `test_analysis_api.py::test_models_list_exposes_held_out_metrics_when_evaluated`;
    - the Phase 10 card test module `::test_model_card_endpoint_includes_held_out_block_privacy_clean`;
    - `test_phase16_heldout_card.py::test_registered_deployed_card_evaluated_access_count_1` (skip-guarded on the registered model dir and card; asserts `held_out_test_status == "evaluated"` and access count 1 via `GET /api/models`).
  - vitest:
    - `AnalysisPanel.test.tsx` `it("shows the held-out ROC-AUC with CI, n and access count when evaluated")`;
    - `ModelCard.test.tsx` `it("renders the held-out metrics table labelled held-out estimate")`.
- **Verification:**
  - `(cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_heldout_attention.py tests/test_attention_checks.py tests/test_model_card.py -q)`;
  - `(cd experiments && ../src/backend/.venv/bin/python -m pytest tests -q)`;
  - `(cd src/backend && .venv/bin/python -m pytest -q)`;
  - `(cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test)`;
  - real, from the repo root:
    - `src/backend/.venv/bin/python experiments/evaluate_test.py --config experiments/configs/heldout_eval.yaml --stage attention --run-dir <run_id>`;
    - `src/backend/.venv/bin/python experiments/heldout_report.py --run-dir <run_id> --publish`;
    - `src/backend/.venv/bin/python experiments/update_model_card.py --run-dir <run_id> --model-id tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1`, and the same for `tcga_nsclc_v0_abmil_resnet50trunc_v1` (and any other registered frozen member);
    - `(cd src/backend && .venv/bin/python -m pytest tests/test_phase16_heldout_card.py -rs)`;
    - `src/backend/.venv/bin/python -m wsi_ai.evaluation.test_lock status --cv-split data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json` → still `access_count: 1` after the attention stage (D-39);
    - `grep -rn "INFERENCE_PIPELINE_VERSION = " src/ai/wsi_ai` → a single `"1.1.0"`.
- **Done when:**
  - `attention_checks.json` has randomisation (2 stages × 5 seeds per variant), deletion (4 q, CIs), fold stability and seed stability (or EVV-02 recorded as partial per D-08);
  - `REPORT.md` and `docs/vision-heldout-report.md` exist;
  - every registered frozen member's card (at least V4 and V0) is `model-card/1.2` and `evaluated`, with access count 1;
  - `GET /api/models` and the UI show the held-out line;
  - the lock count is still 1.
- **Wave:** 2 (the whole plan; R-37).
- **depends_on** (explicit; D-38): 16-01 (including its real sequence, i.e. the unlock done); 07-03 and 09-03 (`model_card.py` 1.0/1.1, registered cards); 10-01 (`ModelCardView`, card and screening endpoints); 10-02 (ModelCard component); **10-03 (hard: i18n and the XAI-06 attention library; R-49 removes the CLI test-unlock branch there)**.
</plan_breakdown>

<specifics>
## Specific Ideas

**Paper elements reproduced**
- The paper's "test accuracy" (Table 3) and per-class ROC-AUC/AUPRC (Figs 5–6, pp. 17–18) become a **genuinely held-out**, site-disjoint, once-accessed estimate with CIs.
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
  - Table 3 best row per model (p. 16; the configurations differ): AGDPF-Net AdamW 1e-4 bs 16 = 98.99 / 98.67; Swin AdamW 1e-4 bs 16 = 98.57 / 98.38; ConvNeXt-Tiny AdamW 1e-4 **bs 32** = 98.17 / 97.82; ResNet50 + MobileNetV2 AdamW 1e-4 **bs 32** = 95.80 / 95.43; ResNet50 AdamW **1e-5** bs 16 = 95.38 / 95.02. This contradicts the p. 15 "same configuration" claim and Table 4's unified lr 1e-4 / batch 16 (recorded as `config_note`, D-31).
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
  - 38 scored members (6 frozen + 30 fold + 2 seed) × 30 slides ≈ 1.1 k full-bag CPU predictions, plus ≈ 5 k reduced-bag deletion passes and 600 randomisation passes (2 variants × 2 stages × 5 seeds × 30 slides): under 2 h on CPU;
  - bags are ≤ 30k × 1536 fp32 ≈ 184 MB each;
  - the seed refits take ≈ 2 × the Phase 9 V4 refit time.
</specifics>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Decisions and scope
- `.planning/research/SUMMARY.md` — R-02 (lease), R-08 (no further bump), R-10 (test unlocked once, pre-registration, temperature from OOF), R-23 (honesty levels), R-24 (deviations); **Cross-phase interface decisions** R-25 (paths, run dirs only in `experiments/runs/`), R-26 (GPU order), R-27 (`patient_key`), R-28 (`scan_public_payload`), R-29 (frozen = registered checkpoints), R-36 (statistics delegate to Phase 5), R-37 (waves per plan, `depends_on`), R-40 (test isolation); **Contract reconciliation** R-41 (TestLock key `test_set_sha256`; `cv_split_sha256` provenance only; the 07 D-05 exit codes), R-49 (one held-out attention path); Key numbers (test set, expected performance).
- `.planning/reviews/2026-09-29-cross-phase/findings.json` (XR-01, XR-12, XR-15, XR-17) and `16-REVIEWS.md`.
- `.planning/ROADMAP.md` §Phase 16 (goal, success criteria, plans 16-01/16-02); §Phase 9, §Phase 10 (inputs).
- `.planning/REQUIREMENTS.md` EVV-01..03; EVL-01/02 (lock, statistics), CV-02 (`patient_key`), DATA-06 (privacy scan), BAS-04 and FUS-04 (cards), XAI-04/06 (UI, checks).
- `.planning/PROJECT.md` §Constraints (test evaluated once, no torch in the API, IDs never paths).

### Protocol, statistics, paper
- `.planning/research/EVALUATION.md` §3.3 (test once, lock), §3.4 (metrics), §3.5 (bootstrap, Wilson, McNemar, ΔAUC), §3.6 (calibration), §3.7 (H1–H3, seeds), §3.8 (small-n wording), §3.9 (attention checks, gallery), §7 (run layout), §8 (acceptance, honest reporting).
- `.planning/research/VISION.md` §5.1 (gate summary), §6 (ablation matrix, detectability).
- `.planning/research/DATASET.md` §3.4 (site-aware design, strata), §7.1–7.3 (test composition, CI widths, reference performance, shortcut trigger).
- `.planning/research/PAPER.md` §4 (Tables 3–5), §7, §8; `docs/s44163-026-01492-w.pdf` pp. 15–19 (Tables 3–5, Figs 5–7).
- `.planning/research/REPORT-UI.md` §3.2 (model-card fields: "test metrics with 95 % CI"), §3.4 (state matrix).

### Created by earlier phases (read their CONTEXT/PLAN/SUMMARY first; D-numbers are cited with names because those drafts are still being revised)
- Phase 5: `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md` (the owner contracts, R-41): D-12/D-16 (`test_set_sha256`, `load_cv_split`, `test.slide_ids_sha256`), D-31 (shared exit codes), D-39 (`TestLock`, `TestLock.from_cv_split_dict`, the key contract, `TestAccessGrant`, `acquire` rules and refusal codes, `write_test_access_record`, the read-only `status --cv-split` CLI), D-43 (training guard), D-44/D-46 (`gpu_session`, `GPU_BUSY_EXIT_CODE = 5`, stderr JSON), and its "Coordination notes for consumers"; the test-lock, run-manifest, `calibration`, `uncertainty` and `stats` modules in `src/ai/wsi_ai/evaluation/`; `src/ai/wsi_ai/runtime/{gpu_lease,gpu_session,paths}.py`; `wsi_ai.tasks.labels.patient_key`; `experiments/configs/eval_protocol.yaml`.
- Phase 6: `.planning/phases/06-tcga-nsclc-cohort-acquisition-qc/06-CONTEXT.md` (§C `patient_id` = TCGA barcode; `slides_qc.csv` columns; `src/ai/wsi_ai/privacy.py`; the `TCGA-Z*` fixture generator `src/ai/tests/gdc_fixtures.py`).
- Phase 7: `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md` (D-03 test policy, D-04 app-verification slide, D-11 protocol, D-13 frozen split, D-16 `run_cv_unit` and fold checkpoints, D-20/D-21 metrics and temperature, D-22 shortcut trigger, D-23/D-26 acquisition metadata and strata, D-28 `run_refit`, D-29 contract, D-30 card 1.0, D-33/D-34 backend and AnalysisPanel); `src/ai/wsi_ai/models/model_card.py`, `src/ai/wsi_ai/evaluation/{cv_analysis,bias}.py`, `experiments/refit_model.py`.
- Phase 8: `.planning/phases/08-dual-path-encoders-cohort-features/08-CONTEXT.md` (D-38 `prepare_features.py` flags, D-39 `verify_cohort_features`).
- Phase 9: `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md` (D-01 labels, D-18 predictor, D-20/D-21 `attention.h5`/`result.json` 1.1, D-26 variants and model ids, D-28 run layout, D-32 `comparisons.json`/`table5.json`, D-33 `wording.py`, D-35 refit, D-36 `frozen_set.json` with `test_set_sha256`, D-37 card 1.1, D-38 registration, D-39 sensitivity split seeds, D-42 lock key); `experiments/runs/<ablation>/{refit/frozen_set.json, variants/<V>/cv/, stats/}`.
- Phase 10: `.planning/phases/10-explainability-screening-output-ui/10-CONTEXT.md` (D-20 `ModelCardView`, D-21 screening summary, D-38 ModelCard, D-41 i18n files, D-47..D-49 XAI-06 library, CLI and output; per R-49 its CLI refuses `--split test` without any grant).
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
- `ABMIL` modules (`src/ai/wsi_ai/models/abmil.py`): `instance_encoder` `:73-77`, `attention_v/u/w` `:78-80`, `classifier` `:81`, `_attention_logits` `:83-87`, `forward` `:89-106`, exact `_chunked_pool` `:108-119`. The classifier does not enter the attention, so re-initialising it in the Phase 10 cascade leaves attention unchanged.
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
- **Run outputs are git-ignored** (`.gitignore:232` `experiments/runs/`; `:227`, `:230` processed and models). A run dir resolving elsewhere (for example `<repo>/runs/`) would not be ignored, hence the D-27 resolver. The committed aggregate copy is `docs/vision-heldout-report.md`.
- **Settings are CWD-relative today** (`src/backend/app/core/config.py`: `data_dir`, `processed_dir`, `models_dir` default to `../../data/...`, prefix `WSI_`). Phase 16 CLIs use `wsi_ai.runtime.paths` instead (R-25).

### Integration Points
- `AnalysisService.list_models` (`src/backend/app/services/analysis_service.py:119-137`) → `ModelInfo` (`src/backend/app/schemas/analysis.py:60-72`). The held-out fields are added there; Phase 7 already adds `held_out_test_status`.
- `run_slide_inference` (`src/ai/wsi_ai/inference/pipeline.py:75-192`; device resolved from `request.extraction.device` at `:105`, id at `:136`, reuse at `:137-142`, predictor at `:145-147`) provides the parity reference on dev slides. `FeatureExtractionConfig.device` defaults to `"auto"` (`src/ai/wsi_ai/features/extractor.py:71`), so D-13 passes the plan device explicitly. `_write_result` (`:195-217`; datasets `:204-212`) names the `attention` dataset that `test/attention.h5` mirrors.
- `evaluate_bags` (`src/ai/wsi_ai/training/trainer.py:190-226`) is unchunked (`:207`), so it is **not** reused for the test (D-12).
- `src/frontend/src/features/analysis/AnalysisPanel.tsx` (exists; the Phase 7 line `analysis-held-out-status` is added there) and `src/frontend/src/services/api.ts` (`ModelInfo` `:278-291`). The ModelCard component and `src/frontend/src/i18n/` arrive with Phase 10.
</code_context>

<risks>
## Risks

| Risk | Impact | Mitigation | How detected |
|---|---|---|---|
| A checkpoint that later touches the test is missing from the access set | A second access, reported forever | D-05 enumerates the frozen set, registered aliases, fold and seed models and all 20 recipes before the freeze; the preflight recipe dry check; `freeze` refuses missing members | `test_new_member_refused_then_second_access_with_reason`; access count |
| A bug found after the unlock | Pressure to "fix and re-look"; unreported forking paths | `--rerun --reason` on the same run dir and access set (never a fresh freeze, seed refits reused); versioned `test/rerun_<n>/`; `reruns[]` and the rerun count in the REPORT and card; any model change → `--new-test-access`, reported as #2 | `test_unlock_single_access_and_rerun_versioned_same_access`; `run_manifest.reruns` |
| Test peeked at earlier via the app | Biased "held-out" claim | D-04 scan and REPORT disclosure; the Phase 7 D-04 rule | `run_manifest.prior_test_inferences` |
| A member was trained on a test slide | Invalid held-out claim | D-03 leakage check from recorded provenance plus `test_ids_absent` | `test_member_trained_on_test_slide_exit_3`; `preflight.json.leakage` |
| The test estimate is not for the deployed or registered model | Wrong card numbers | R-29 frozen = registered; deployed must alias `frozen:V4` (exit 3); parity gate ≤ 1e-3 on a dev slide; full-sha card match (D-34) | exit 3; `parity.json` |
| Barcodes or paths leak into outputs, the card or the committed report | DATA-06 breach; a crash after the lock if caught late | `patient_key` everywhere (R-27); `scan_public_payload` (R-28) in preflight before the lock and on every write; aggregates-only publish; the `TCGA-Z*` fixture exercises the real pattern | `test_run_outputs_pseudonymous_and_scanned_before_lock`; card and publish scan tests |
| Tiny test (≈30): wide CIs, variants appear "different" | Over-claiming | Descriptive-only wording, the small-n statement, confirmatory claims only from Phase 9 | `test_descriptive_wording_never_claims_better`; banned-phrase test |
| Test AUC > 0.95 from a scanner/site shortcut | Misleading performance | Trigger (D-21), a REPORT review section, the card needs a note (exit 8 `shortcut_review_note_required`) | `cv_vs_test.json.shortcut_review_required`; `test_update_model_card_requires_shortcut_note_when_triggered` |
| Transferred T is miscalibrated on the test | Wrong confidence display | Report before/after; never refit on the test; Brier headline; wording | `calibration.json` |
| Test caches missing or misaligned for the new encoders | Crash or silently wrong fusion | `verify_cohort_features` coverage, the extraction_id match to the Phase 7 pin, `check_features_compatibility`; exit 6 (`missing_test_features` / `misaligned_features` / `slide_set_mismatch`) | preflight; `test_preflight_missing_test_features_exit_6`, `test_slide_set_mismatch_exit_6` |
| GPU contention confused with missing data (a remapped exit code) | A caller retries a deterministic failure as contention, or misses real contention | The shared 07 D-05 table: 5 = `gpu_busy`, 6 = missing/misaligned features; distinct reason codes; no code 75; never a CPU fallback (D-40) | `test_gpu_busy_exit_5_never_cpu_fallback`; stderr JSON `error` |
| The lock is keyed by the split-file sha instead of the test ids | Re-folding or re-serialising the split opens a second counter, so the test is evaluated twice without it being counted | `TestLock(task_id, test_set_sha256)` everywhere (D-07); `cv_split_sha256` is provenance only; the key is pinned in the plan and in `frozen_set.json` | `test_lock_path_keyed_by_test_set_sha256_invariant_to_dev_folds`, `test_new_member_refused_then_second_access_with_reason` |
| A second route to held-out attention (the Phase 10 CLI) | An unintended second access, or attention on unfrozen weights | R-49: the CLI refuses `--split test` without any grant; `--stage attention` reuses the evaluation grant in-process (D-39) | `test_attention_stage_reuses_evaluation_grant_in_process`, `test_attention_before_unlock_exit_4` |
| The scheduler starts 16 before its Phase 10 or real Phase 9 inputs exist | A recipe is found missing after the freeze; an unlock without a frozen set | Explicit `depends_on` with 10-03 as a hard code gate and the 09-03 frozen set as a real-data gate (D-38); preflight checks the gates | preflight; `freeze`/`run` refusals |
| CPU vs GPU numeric drift | Card vs app mismatch | Parity tolerance 1e-3 recorded with the actual value and both devices | `parity.json` |
| A run dir resolved from the CWD lands outside `experiments/runs/` | Outputs in a non-ignored folder; stages point at a missing dir | D-27 resolver (repo root, only `experiments/runs/`), shared by all three CLIs | `test_run_dir_outside_experiments_runs_refused_exit_2` and the report/card variant |
| Phase 5/10 function names or semantics differ from those assumed here | Planner friction; two implementations | Semantics fixed here; adapt the names; extend the owning module (Phase 5 `stats`, Phase 10 attention library), never a parallel helper; a missing XAI-06 is a Phase 10 gap | Planner reads the 05-/10-PLAN SUMMARYs |
| Model-id drift across phases (Phases 17/18 drafts cite `tcga_nsclc_dual_path_abmil_v4_v1`) | Card update or joins miss the deployed model | The deployed id is read from `frozen_set.json` and pinned in the plan (09 D-26 id) | exit 3 at freeze |
| Lock file deleted or edited by hand (under git-ignored `data/`) | Access count unverifiable | The lock sha is recorded in the run manifest, the card block (`lock_file_sha256_after_prefix`) and the committed report | Mismatch at the next run |
| Seed refits overrun | Delay; EVV-02 incomplete | Budget rule D-08 → fold stability only, logged, and EVV-02 recorded as partial with the user's approval | `deviations[]`; TODO/REQUIREMENTS |
| Card update breaks older consumers | UI/PDF errors | Schema 1.2 is additive; 1.0 and 1.1 still validate; optional API fields | `test_model_card_1_0_and_1_1_still_validate` |
</risks>

<user_actions>
## User Actions & Approvals
1. **Freeze the plan** (this blocks `freeze` and the unlock). Commit `experiments/configs/heldout_eval.yaml` with its pins (protocol, split, frozen set, deployed model id). *Default:* the D-10 values.
2. **Approve the seed-refit compute:** 2 V4 trainings on the development set; the time is UNVERIFIED (≈ 2 × the Phase 9 refit). *Default:* run them if the projection is ≤ 3 h; otherwise skip with a logged deviation, and approve recording EVV-02 as partial.
3. **Approve THE unlock** (irreversible). Run `--stage run --confirm-unlock` only after:
   - Phase 9's real runs are complete;
   - every 16-01 `depends_on` plan is merged, including Phase 10's 10-03 (the attention-check library);
   - the 16-01 code is merged and green;
   - preflight PASSes.

   No agent runs it without the user's explicit go. This blocks every EVV L artifact.
4. **Approve the model-card updates** for every registered frozen member (at least `tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1` and `tcga_nsclc_v0_abmil_resnet50trunc_v1`), which write into the models dir via `update_model_card.py`.
5. **Shortcut review:** if the test AUC is above 0.95, write the review note, or pause (the default is to pause and report).
6. **Approve any rerun** (`--rerun --reason`) after the unlock; it is disclosed in the REPORT and the card.
7. **Commit** the generated aggregate `docs/vision-heldout-report.md`. *Default:* yes (no identifiers).
8. Only if `--device cuda` is chosen: stop Ollama models and GPU apps. *Default:* cpu, so nothing is needed.
9. No installs, downloads, licence acceptances or `.env`/`WSI_*` changes.
</user_actions>

<exit_checklist>
## Exit Checklist
- **EVV-01 (L):**
  - `experiments/runs/<heldout_run>/test/test_access.json` shows `test_access_count: 1` and carries `test_set_sha256`, and the lock file `data/eval_locks/tcga_nsclc_luad_lusc/<test_set_sha256>.json` (`test_lock status`) shows 1 access;
  - `metrics.json` has the frozen V0–V5 (registered members marked), with `roc_auc`, `balanced_accuracy`, `accuracy` (+ `wilson95`), `macro_f1`, `pr_auc.{LUAD,LUSC}`, `brier`/`nll`/`ece_*` and bootstrap CIs (B = 10,000);
  - `calibration.json` covers before and after T; `strata.json` covers institution, scanner, magnification and compression; `comparisons.json` is descriptive; `cv_vs_test.json` exists; `parity.json` (≤ 1e-3) and `preflight.json` sit at the run top level;
  - every output uses `patient_key` and passes the privacy scan;
  - `test_heldout_eval.py::*`, `test_evaluate_test.py::*` and `test_batch_predict_matches_run_slide_inference` pass.
- **EVV-02 (L):** `test/attention_checks.json` holds randomisation (2 stages × 5 seeds per variant, median ρ with CI and the flag), the deletion curve (q 1/5/10/20, d with CIs, flip rates), fold stability, seed stability, the V4 channel-gate summary and the caveats. `test_heldout_attention.py::*` passes, and the lock count is still 1 after the stage. If D-08 skipped the seed refits, EVV-02 is recorded as **partial** (seed stability BLOCKED or deferred) in `docs/TODO.md` and `.planning/REQUIREMENTS.md` with the user's approval, not closed at L.
- **EVV-03 (L; UI R):**
  - `REPORT.md` and `docs/vision-heldout-report.md` exist, with the Tables 3/4/5 mapping, "not comparable" labels, "test accessed 1 time(s)", no banned phrases and no identifiers (full privacy scan);
  - every registered frozen member's `model_card.json` (at least V4 and V0) is `model-card/1.2` with `held_out_test.status == "evaluated"`;
  - `test_phase16_heldout_card.py` passes without skipping, and `GET /api/models` and the AnalysisPanel/ModelCard show the held-out line (screenshot in the SUMMARY);
  - `test_model_card.py`, `test_heldout_report.py`, the backend and the vitest additions pass.
- **Contract reconciliation (R-41, R-49):**
  - XR-01: `test_lock_path_keyed_by_test_set_sha256_invariant_to_dev_folds` (changing only the dev folds or the split serialisation leaves the lock path and count unchanged) and `test_new_member_refused_then_second_access_with_reason` (a new checkpoint set against the same test ids is refused without a recorded reason) pass; `test_access_set.json`, `test/test_access.json`, `run_manifest.test_lock` and the plan pin all carry the same `test_set_sha256`; no lock file named after `cv_split_sha256` exists.
  - XR-12: `test_gpu_busy_exit_5_never_cpu_fallback`, `test_preflight_missing_test_features_exit_6` and `test_slide_set_mismatch_exit_6` pass with distinct reason codes (`gpu_busy` vs `missing_test_features` / `slide_set_mismatch`); `update_model_card.py` uses 7 and 8 (`test_update_model_card_invalid_card_exit_7`, `test_update_model_card_requires_shortcut_note_when_triggered`); `grep -nE 'exit.{0,12}75|75.{0,12}gpu_busy'` over the three Phase 16 CLIs, their tests and `experiments/README.md` is empty.
  - XR-15: `test_attention_stage_reuses_evaluation_grant_in_process` and `test_attention_before_unlock_exit_4` pass; the real `test_lock status` shows count 1 after the attention stage; `experiments/attention_checks.py` was never run on the test.
  - XR-17: 16-01 and 16-02 list 10-03 in `depends_on`, and the real sequence started only after the 09-03 frozen set, registered V1–V5 and the Phase 8 test caches existed (preflight gate results in `preflight.json`).
- **Suites:** wsi_ai, backend, experiments, vitest and Playwright are all green.
  - New counts = the post-Phase-10 counts + at least 28 wsi_ai (14 + 1 + 7 + 6), 3 backend, 29 experiments (18 in `test_evaluate_test.py` + 11 in `test_heldout_report.py`; the reconciliation adds 3 + 3 to the earlier 15 + 8) and 2 vitest tests; the exact numbers go in `AGENTS.md` and `docs/TODO.md`.
  - The import guard is green, and `grep` still shows a single `INFERENCE_PIPELINE_VERSION = "1.1.0"`.
- **Docs:** `experiments/README.md`, `docs/DEV_GUIDE.md`, `docs/ARCHITECTURE.md`, `docs/TODO.md`, `AGENTS.md`, `.planning/REQUIREMENTS.md` (EVV at L, or EVV-02 partial) and the `.planning/research/SUMMARY.md` Key numbers (held-out M values with CIs).
- **ADRs:** two, per D-37 (a) and (b), using the next free numbers in `docs/DECISIONS.md`.
</exit_checklist>

<deferred>
## Deferred Ideas
- CPTAC-LUAD/LSCC external test (V2-02); a ≈300-patient cohort powered for ΔAUROC ≈ 0.05 (V2-03); a patient-level prediction unit (V2-10); pathology foundation encoders (V2-01) → **v2**.
- Paired DeLong, integrated gradients or other attribution methods, localisation metrics (they need region annotations), and pathologist review of the top-k gallery → v2 / out of scope for TCGA DX.
- The **student-reviewed top-k patch gallery on test slides** (EVALUATION §3.9) → deferred to the Phase 18 demo or v2 (it needs manual review time). The caveat states "not pathologist-reviewed", and the REPORT limitations state that no gallery review was done in this phase.
- Randomisation stages beyond the two pre-registered cascade stages → not run; they would be new derived recipes, i.e. a new subject.
- Confidence-band design and thresholds (only reported here if Phase 7/10 defined them on OOF) → Phase 10 / v2.
- More seed refits (beyond 2) or seed stability for every variant → v2, optional.
- Any second test access → never planned; it would be reported as #2.
  - 2026-10-22, pointer by gap plan 16-38: the capability to prepare one now exists (16-35), proven on synthetic worlds only; no second access of the real test is made or planned, so the idea stays deferred (STATE.md user decision of 2026-10-21, "gap plan later"; ADR-57 amendment in docs/DECISIONS.md).
- RAG gold-set and safety test unlocks → **Phase 17**. Final Vietnamese report, demo and reproducible setup → **Phase 18** (it consumes `docs/vision-heldout-report.md` and the updated cards).
</deferred>

---
*Phase: 16-vision-held-out-evaluation*
*Context gathered: 2026-09-28 (revised 2026-09-29; reconciled 2026-09-29 with the cross-phase review XR-01/12/15/17 and SUMMARY R-41, R-49)*
