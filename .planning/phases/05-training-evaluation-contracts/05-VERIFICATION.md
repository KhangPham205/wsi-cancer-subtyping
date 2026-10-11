---
phase: 05-training-evaluation-contracts
verified: 2026-10-12T00:00:00Z
status: passed
score: 4/4 roadmap success criteria verified; 12/12 requirement IDs satisfied
behavior_unverified: 0
overrides_applied: 0
re_verification: null
gaps: []
deferred:
  - truth: "test_gpu_lease_live_json_public (privacy scan of gpu_lease_live.json) runs instead of skipping"
    addressed_in: "Phase 6 (06-01 adds wsi_ai.privacy)"
    evidence: "ROADMAP Phase 10/14 'Depends on' lines name 'Phase 6 06-01 (wsi_ai.privacy ...)'; test uses pytest.importorskip('wsi_ai.privacy'). I checked the committed JSON by hand: it holds no path, URL, id, host or user name."
advisory_warnings:
  - id: WR-03
    defeats_criterion: false
  - id: WR-05
    defeats_criterion: false
  - id: WR-06
    defeats_criterion: false
  - id: WR-09
    defeats_criterion: false
coincidental_reliance_items:
  - truth: "SC3: trainer runs ReduceLROnPlateau + val-loss early stopping on a synthetic two-part bag dataset"
    reason: fixture-only
    harden: "test_two_part_bag_training_with_plateau_and_val_loss_stop asserts only structure (roles, dim 24, selection_metric, lr key). The synthetic data converges every epoch, so neither the plateau nor early stopping fires in that test. Firing is proven by the single-part tests in test_trainer_scheduler.py. Add a two-part case that forces a plateau."
---

# Phase 5: Training & evaluation contracts: Verification Report

**Phase goal:** Build every data-independent contract that real training and evaluation need, and prove each one on synthetic fixtures: leakage-safe site/patient-grouped CV with repeats and a test lock; a multi-encoder checkpoint contract (1.1) with an architecture factory; aligned multi-part bags; the paper's scheduler/early-stopping configuration; the full statistics library; the GPU lease.
**Honesty target:** I+S (RUN-01 also R)
**Verified:** 2026-10-12 | **Status:** passed (4 advisory warnings, 0 blockers) | **Re-verification:** No, initial verification

I did not rely on SUMMARY.md. I ran the three suites myself, wrote my own probes against the code (scratchpad only, no source edits), and read the implementing code.

## Goal Achievement: roadmap success criteria

| # | Success criterion | Status | Evidence |
|---|-------------------|--------|----------|
| 1 | Synthetic cohort with sites gives a 5x3 `cv_split.json` plus a test set, zero patient/site leakage (asserted), and a warning when a fold would miss a class | VERIFIED | `make_cv_split` (`src/ai/wsi_ai/tasks/splits.py:994`) builds `n_repeats x n_folds` folds, each with an inner patient-grouped split, plus a refit split. It calls `assert_cv_leakage_free` (L1093) unconditionally before returning, so the check always runs. That check covers slide and patient overlap, and site overlap when `grouping="site"`. `_check_quality` (L940-985) enforces class coverage. `on_missing_class` defaults to `"fail"` and `"warn"` appends `class coverage: ...` to `split.warnings`. `write_cv_split` and `load_cv_split` exist, and the load re-derives the held-out ids. Passing tests: `test_site_grouped_no_site_or_patient_leakage` (15 folds, test site T00, site/patient disjoint), `test_missing_class_fails_by_default_and_warns_when_configured`, `test_manual_patient_leak_detected_under_site_grouping`, `test_patient_grouped_5x3_every_dev_slide_val_once`. |
| 2 | 1.0 and 1.1 multi-encoder checkpoints both load through the factory. Old IDs unchanged: `527fffca099d25b1`, `feat_4f087f39734f8c14`, single-encoder inference ids | VERIFIED | `build_model` is in `models/factory.py:52`. `load_checkpoint` builds through it (`test_load_checkpoint_builds_through_factory`). `test_v10_literal_fixture_loads_validates_and_serialises_without_new_keys` loads a 1.0 checkpoint and its serialised key set is unchanged. `test_v11_two_part_abmil_loads_through_factory` loads a 1.1 checkpoint with 2 encoders and dim 24. `test_contract_regression_pins.py` passes 7/7: `test_resnet_preprocessing_fingerprint_pinned` (527fffca099d25b1), `test_cmu1_feature_id_from_literal_identity` (feat_4f087f39734f8c14), **`test_cmu1_feature_id_real_cache` PASSED and was not skipped** (the real cache is present on this host), and `test_single_encoder_inference_id_unchanged` (inf_ec4db68eb1718257). The pinned production files (`encoder.py`, `feature_store.py`, `inference/pipeline.py`, `predictor.py`) have no Phase 5 identity-changing edits; the last commit touching them is the WR-03 `fullmatch` change. |
| 3 | Trainer runs with ReduceLROnPlateau and val-loss early stopping on a synthetic two-part bag dataset. Every stats function matches its hand-computed or reference value. Undefined cases return None with a reason | VERIFIED (coincidental-reliance advisory) | `trainer.py:190-197` builds `torch.optim.lr_scheduler.ReduceLROnPlateau(mode="min")` and steps it on `val_loss` (skipped when non-finite). `selection_metric="val_loss"` with patience-based early stopping is at L266-281. `grad_accum_bags` is implemented. `experiments/configs/train_paper_defaults.yaml` encodes the R-11 recipe. Two-part run: `test_two_part_bag_training_with_plateau_and_val_loss_stop` passes. My own probe on a two-part dataset (embedding dim 24, enc_a + enc_b) with a stagnating learning rate stopped early at epoch 10 of 20 (`best_epoch` 5, patience 5). The plateau LR halving itself is proven only on single-part data (`test_reduce_on_plateau_halves_lr_after_patience`, `test_min_lr_floor`). Stats, checked independently by hand: Holm {0.01,0.04,0.03} gives 0.03/0.06/0.06; exact McNemar(2,8) gives p=0.109375; Wilson 8/10 gives (0.4902, 0.9433); d_z of [1,2,3,4] gives 1.9365; corrected repeated-CV t on [.1,.2,0,.3,.1] with ratio .25 gives t=1.8304, df 4; exact paired permutation gives 0.25 with n_perm=8; AP gives 0.8333; binary Brier uses the documented halved convention. Undefined cases return `(None, reason)`: `mcnemar_exact(0,0)` returns "no discordant pairs"; `wilson_interval(0,0)` returns "n = 0"; `dz_effect_size` on n=1 or zero variance returns a reason. |
| 4 | A second test-set access with a new checkpoint is refused without `--new-test-access --reason`. A GPU worker job started while an Ollama model is loaded unloads it or fails with `gpu_busy`, and never falls back to CPU silently | VERIFIED | `TestLock.acquire` (`evaluation/test_lock.py:164`) implements: the same subject is the same access (no recount); count>0 and not `new_access` gives `new_test_access_requires_reason`; a missing or too-short reason gives `reason_too_short`; every refusal is logged. My own probe: first access count 1; the same checkpoint again stays at 1; a different checkpoint without the flag is refused; with the flag but no valid reason it is refused; with flag and reason the count becomes 2. `train_mil.py` maps the refusal to exit 4 (`test_train_mil_contracts.py`, passing). `gpu_session` (`runtime/gpu_session.py`) enforces the order lease, then Ollama unload, then headroom check, then CUDA init. `unload_ollama_models` raises `GpuBusyError(reason="ollama_unload_timeout")` if a model stays loaded. `check_cuda_headroom` and `verify_cuda_headroom` raise `gpu_busy`. An explicit `cuda` with no CUDA raises `DeviceUnavailableError`. `analysis_worker` wraps every GPU job in `gpu_session(mode="on")` and classifies the error as `gpu_busy`; `train_mil`, `prepare_features` and the benchmark map `GpuBusyError` to exit 5 with stderr JSON. Behavioural tests pass against FakeOllama: `test_gpu_session.py`, `test_worker_gpu_arbitration.py`, `test_gpu_lease_cli.py`. **Live (R):** `experiments/benchmarks/gpu_lease_live.json` (commit 56c2160) has `honesty_level: REAL-VERIFIED`, `passed: true`, and both scenarios `completed_cuda` on `cuda:0` with `llm_loaded_before: true`. It records Ollama 0.32.4 and `qwen2.5:7b-instruct-q4_K_M` on an RTX 3050 4 GB. Free VRAM rose from 1122 to 3241 MiB (worker) and from 1120 to 3236 MiB (train), about 2.1 GiB, matching `size_vram_bytes` 2.14e9. The model was partly GPU-resident, as stated. I did not re-run any live check (instructed). The JSON passes the closed-schema writer rules (`scenario_passes` rejects CPU). |

**Score:** 4/4 truths verified.

## Requirement coverage (all 12 IDs accounted for)

I read the declared IDs from every PLAN's `requirements:` frontmatter. 05-17 declares all twelve. No REQUIREMENTS.md Phase 5 ID is orphaned.

| Req | Plans | Status | Evidence |
|-----|-------|--------|----------|
| CV-01 | 05-01, 05-17 | SATISFIED | See SC1. The splitter has test strategies `predefined`, `stratified_group` and `none`, patient or site grouping, inner patient-grouped splits, and the sha256 sidecar. `train_mil.py` is not wired to `make_cv_split`; that orchestration is Phase 7 and is not claimed here. |
| CV-02 | 05-03, 05-05, 05-08, 05-17 | SATISFIED | `LabeledSample.site_id` and `fold` are first-class (`tasks/labels.py:80-81`) with one-site-per-patient and site-required-under-SITE-grouping checks. `TaskConfig.to_dict()` emits `extra` (`task_config.py:98`) and `public_task_dict` strips paths. `patient_key` (`labels.py:48`) is `pat_` + sha256[:16], pinned by tests. |
| CV-03 | 05-01, 05-17 | SATISFIED | `site_preserved_kfold` (`splits.py:895`) reads the predefined folds and rejects a site or patient spanning two folds. `test_site_preserved_kfold_*` pass. |
| CTR-01 | 05-06, 05-17 | SATISFIED | 1.1 `encoders[]`, optional `calibration` and `training.cv` are validated (`test_checkpoint_v11.py`). `build_model` factory exists. 1.0 round-trips unchanged. |
| CTR-02 | 05-02, 05-17 | SATISFIED | `resolve_bags` (`training/bag_dataset.py:146`) combines parts of one extraction in contract order with a shared keep index. Parts from different extractions are never combined (`test_parts_from_different_extractions_never_combined`). |
| CTR-03 | 05-02, 05-06, 05-17 | SATISFIED | `bag_feature_key` (`inference/results.py:30`) is in contract order. The pins hold (SC2). Multi-encoder inference is refused before extraction (an honest deferral to Phase 9). |
| CTR-04 | 05-02, 05-17 | SATISFIED | `check_features_compatibility(contract, manifests[])` (`models/checkpoint.py:308`) and the single-part wrapper `check_feature_compatibility` (L346). |
| TRN-01 | 05-03, 05-07, 05-08, 05-17 | SATISFIED | Scheduler, `selection_metric`, `grad_accum_bags`, factory-based training, and `train_paper_defaults.yaml` (reduce_on_plateau 0.5/2/1e-6, val_loss, class_weighting inverse_frequency). |
| EVL-01 | 05-12, 05-13, 05-17 | SATISFIED | `metrics.py`, `calibration.py`, `uncertainty.py` and `stats.py` (649 lines) implement every listed function. Hand-checked values are in SC3. Undefined cases return None with a reason. |
| EVL-02 | 05-03, 05-14, 05-15, 05-17 | SATISFIED | `run_manifest.py` records git commit and dirty flag, config, hardware, software, honesty level, protocol hash and test-access count. `test_lock.py` enforces the refusal. The report prints the access count. |
| EVL-03 | 05-03, 05-14, 05-17 | SATISFIED (I) | `experiments/configs/eval_protocol.yaml` (status: template) holds primary metric, H1-H3, alpha, Holm family, CI method, bootstrap B, ECE bins, temperature rule and deployed variant. `protocol_file_sha256()` is written into every manifest (`train_mil.py:269`). The default load refuses a template. |
| RUN-01 | 05-03, 05-04, 05-09, 05-10, 05-11, 05-16, 05-17 | SATISFIED (I,S,R) | `GpuLease` is torch-free (`gpu_lease.py`). The lock path is never CWD-relative (`runtime/paths.py`, with a parity matrix test in `src/backend`). Unload helper and headroom check as in SC4. The live evidence is committed. |

## Behavioural spot-checks and suites

I ran each suite once (not filtered per must-have).

| Check | Result |
|-------|--------|
| `src/ai` pytest | 577 passed, 1 skipped (`test_filelock.py:133`, non-Linux `/proc` branch). Matches the orchestrator. |
| `src/backend` pytest | 153 passed, including `test_api_process_does_not_import_torch`. |
| `experiments` pytest tests | 237 passed, 1 skipped (live JSON privacy scan, waits for 06-01). |
| Probes written in scratchpad | stats hand values (above), test-lock sequence, two-part trainer run. All as expected. |
| `git status` after the runs | Only `.planning/milestone.lock` is modified (pre-existing). Nothing new under `data/`, so the suites do not leak state. |

### Anti-patterns

`TBD`, `FIXME`, `XXX`, `TODO` and `HACK` do not appear in `src/ai/wsi_ai`, `experiments/train_mil.py`, `prepare_features.py`, `gpu_lease_live_check.py`, `experiments/configs`, `src/ai/tests` or `experiments/tests`. No stub or placeholder patterns in the implementing modules. No debt-marker blockers.

## Weighing the code review (05-REVIEW.md: 0 critical, 10 warning, 6 info)

None of the findings defeats a success criterion or a must-have. I read the code for each one the orchestrator named.

| Finding | Does it defeat anything? | Assessment |
|---------|-------------------------|------------|
| WR-03: access is recorded before the test evaluation runs | No | `TestLock.acquire` increments the count before `evaluate_ids` runs, so a crash after the grant burns an access and loses `report.json`. This errs on the safe side: the count can be too high, never too low. SC4 (refusal of a second access without `--new-test-access --reason`) and EVL-02 hold, as my probe shows. It is a real robustness defect, tied to the `LockBusyError` and `JSONDecodeError` handling gap. Fix before real-data runs. |
| WR-06: `lease_waited_s` is always null in the live JSON | No | The key is part of the closed schema, but `scenario_passes` and the success criterion rest on `outcome`, `device`, `llm_loaded_before` and `unload_seconds`. The unload and VRAM evidence is intact (`unload_seconds` 0.256 and 2.008, free VRAM up by about 2.1 GiB). The JSON is thus accurate but has one uninformative field. Re-run the live check, or note the gap, if that field matters later. |
| WR-05: `_check_sets` compares slide ids only | No | I confirmed it: `runner.py:168-186` does not call the shared patient-level `assert_partitions_disjoint`. SC1's leakage guarantee lives in `make_cv_split` and `assert_cv_leakage_free`, which are patient-level and unconditional. Neither `train_mil` (patient-grouped `make_split`) nor the Phase 7 CV path hands `run_training` slide-only overlapping sets. It is still a defence-in-depth gap at the training seam. Close it before Phase 7. |
| WR-09: `AGENTS.md` still says milestone v1.0 is "not started" | No (documentation) | Confirmed at `AGENTS.md:15`. It contradicts `docs/TODO.md` and the 577-test line in the same file. |
| WR-01, WR-02 (NaN logits give exit 2), WR-04 (config errors escape as tracebacks), WR-07 (substring denylist), WR-08 (Playwright setup leak), WR-10 (exit-code docs overclaim), IN-01..06 | No | Hardening, error-handling and documentation accuracy. None touches a roadmap criterion. WR-01 (a leak path in `argv` scrubbing) weakens the "no absolute path in the manifest" promise; no success criterion relies on it. |

## Items for the orchestrator (housekeeping, not gaps)

- `05-UAT.md` is `status: partial`. Tests 13 and 14 are still recorded as `blocked`. Both are now covered: `test_cmu1_feature_id_real_cache` passed on this host, and the 05-16 live JSON is committed. Refresh the UAT file.
- The ROADMAP Phase 5 checkbox and the REQUIREMENTS.md checkboxes for the twelve IDs are still `[ ]`. Only the traceability table says "Complete".
- Prior-phase `docs/DECISIONS.md` ADR-34 and the `experiments/README.md` benchmark table overstate the live check's contents (IN-01). I found nothing worse.

## Human verification required

None. The live Ollama check was already run, with the user's approval, and is committed as `experiments/benchmarks/gpu_lease_live.json`. I could not re-verify it (no live GPU or Ollama checks were allowed). Its internal consistency is the evidence, together with the FakeOllama behavioural tests.

## Gaps summary

No gaps. All four roadmap success criteria and all twelve requirement IDs are verified against the code and by my own test runs and probes. The review's ten warnings are real but advisory. The most important to close before real-data training are WR-03 (access recorded before evaluation) and WR-05 (slide-only overlap check in `run_training`).

---

_Verified: 2026-10-12_
_Verifier: Claude (gsd-verifier)_
