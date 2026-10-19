---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
verified: 2026-10-19T00:00:00Z
status: passed
score: 4/4 roadmap success criteria verified (plus all plan-level truths)
behavior_unverified: 0
overrides_applied: 0
re_verification: none (initial verification)
---

# Phase 9: AGDPF WSI fusion model + Table-5 ablation Verification Report

**Phase Goal:** Reproduce the paper's contribution on WSIs: dual-path channel-attention fusion MIL (`dual_path_abmil`), a Table-5 ablation V0-V5 on identical frozen folds with pairing-aware statistics, pre-registered V4 deployed calibrated and served end to end with per-class attention contributions.
**Honesty target:** I+S for model code; L for ablation and deployed model (CV estimates; test locked until Phase 16).
**Status:** passed. **Re-verification:** No.

## Observable Truths (ROADMAP success criteria)

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | `dual_path_abmil` passes chunked = unchunked and "signal only in branch 2"; contract validation rejects branches from different extractions | VERIFIED | `tests/test_dual_path.py` 36 passed. `test_chunked_equals_unchunked[concat, concat_channel_attention, concat_residual_mlp]` checks logits, attention, class_contribution and channel_gate_mean at atol 1e-5 on 1000 instances with chunk 128. `test_signal_only_in_branch_two_is_learned` trains V4 and V3 through the real `train_mil` and asserts val acc >= 0.9 for both. V1 (noise branch only) gets <= 0.7. Scrambling the signal branch drops V4 to <= 0.7. Scrambling the noise branch leaves it >= 0.85. A LayerNorm negative control and a positive control exist. `TestCrossBranchCompatibility::test_cross_branch_parts_from_different_extractions_rejected` passes (`checkpoint.py` `cross_part_problems` checks slide_id, slide_version, extraction_id, manifest_fingerprint and patch_count; there are also torch-free validation tests). Combined run with `test_abmil_and_checkpoint`, `test_multipart_bags`, `test_inference`, `test_inference_results_v11`, `test_evaluation_wording`: 136 passed. |
| 2 | `comparisons.json` reports for H1-H3 mean delta with corrected CI, raw and Holm p, d_z, W/T/L, a labelled paper-style column, and small-n wording | VERIFIED | `experiments/runs/20261018-1435_ablation_6369376e/stats/comparisons.json` has `complete: true`, J=15, family [H1,H2,H3], schema `ablation-comparisons/1.0`, `test_access_count` 0. Each H has mean_delta, ci95, p_raw, p_holm, d_z, wins/ties/losses and a `paper_style` block labelled "paper-style (Welch + pooled-SD Cohen's d; anti-conservative, assumptions violated; comparability only)". I **independently recomputed H3 (V4 vs V0)** from the 15 per-unit `outer_val` macro AUROCs in the fold reports. Mean delta 0.08657, sd 0.08472, d_z 1.0219, corrected t 1.8159 (n_te/n_tr = 0.25), CI [-0.01568, 0.18883], p_raw 0.09086, W/T/L 12/2/1. This matches the file exactly. Holm of p_raw (0.7148, 0.8213, 0.0909) over 3 tests gives p_holm 1.0/1.0/0.2726, which also matches. Wording is "No detectable difference at this sample size ..." for all three. The R-24 input-size confound is attached to H3. Descriptive X1/X2 say "no significance claim". REPORT.md contains no "better/outperform/significant" claim (grep-checked). `wording.py` has `BANNED_PHRASES` plus a final raise. The protocol sha in comparisons.json equals the run's `eval_protocol.yaml` sha (bc859445...). |
| 3 | Deployed V4 checkpoint (1.1, two encoders, calibration) produces a prediction in the app; `attention.h5` has `class_contribution` rows summing to logits; `INFERENCE_PIPELINE_VERSION` bumped exactly once | VERIFIED | Registry V4 `checkpoint.json`: format_version 1.1, architecture `dual_path_abmil`, encoders cnn=convnextv2 and transformer=swin, `concat_channel_attention`, temperature calibration T=1.7577 (matches REPORT V4 T), weights sha 1d7b92f4... equals `refit/frozen_set.json`. The frozen_set sha256 file matches `sha256sum`. `model_card.json` has `deployment.status: deployed`, `selected_by: eval_protocol.deployed_variant` with the protocol sha, and `held_out_test: not yet evaluated` (access count 0). It carries "ImageNet-pretrained, not a pathology foundation model" per encoder, plus CC-BY-NC-4.0 and MIT licences. I **re-ran `verify_inference.py --inference-id inf_a6b52878b22eddaf`**, which exits 0: ok true, schema 1.1, pipeline 1.1.0, rows 19462 equal to patch_count, residual 1.46e-07, calibrated confidence 0.870. I **independently opened `attention.h5` with h5py**. It holds `class_contribution` (19462, 2), `channel_gate_mean` (19462, 2) and `logits`. The column sums are [1.87186, -1.46922] against logits [1.87187, -1.46922]. `result.json` carries `encoder_ids` (2) and `feature_cache_ids` (2). `git log -G` on the assignment shows only 8b2dd35 (initial, 1.0.0) and acd4954 (09-02, to 1.1.0), so there is exactly one bump. Backend `test_phase9_real_tcga.py` plus `test_multi_encoder_api.py`: 24 passed, 0 skipped, so the real V4 test runs unskipped. Screenshot `experiments/runs/09-26-app-check/panel_v4_prediction.png` shows the panel on the V4 model, both encoder caches, "TRAINED-ON-REAL - CV ROC-AUC 0.824 ... model-selection estimate - Held-out test: not yet evaluated", LUAD 87.0 % temperature-calibrated, and the non-commercial licence chip. |
| 4 | Site-effect sensitivity (institution-grouped vs patient-grouped CV for V0/V4) reported | VERIFIED | `sensitivity/site_effect.json` (schema `site-effect/1.0`) has V0 and V4, 15 units per scheme, pooled OOF AUROC per repeat with patient-cluster bootstrap CIs, and the label "descriptive sensitivity analysis; partitions differ; no paired test". Gap (patient minus site-preserved): V0 -0.029 `patient_grouped_lower`, V4 +0.011 `no_material_gap`. Both are summarised in REPORT.md with explicit "not a test, says nothing about generalisation to another institution". `cv_split_v1.json` has grouping site and `cv_split_patient_v1.json` has grouping patient. Their `test.slide_ids_sha256` is identical (809bb4c7...), and the file shas equal the `split_sha256s` recorded in site_effect.json. Note: the primary "institution-grouped" scheme is named "site-preserved" (grouping=site) throughout, which is consistent with CONTEXT P4/R-41. |

**Score:** 4/4. No truth is behavior-unverified. The behavior-dependent truths (chunk equivalence, contributions summing to logits, branch-2 signal) all have passing behavioural tests.

### Requirements Coverage (PLAN frontmatter vs REQUIREMENTS.md)

All 28 PLAN `requirements:` fields were scanned. Every ID FUS-01..05 is claimed by at least one plan, and no ORPHANED requirement exists.

| Req | Plans | Level claimed | Status | Evidence |
|-----|-------|---------------|--------|----------|
| FUS-01 (I,S) | 09-01, 04, 05, 27, 28 | I,S | SATISFIED | `test_dual_path.py` (param counts, chunking, branch-2, contributions) and the cross-branch contract tests. V6/V7 are optional and honestly recorded as not implemented. |
| FUS-02 (I,S,R) | 09-02, 06, 07, 08, 09, 26, 27, 28 | I,S,R | SATISFIED | Pipeline 1.1.0 bumped once, `attention.h5` 1.1, `result.json` `encoder_ids` and `feature_cache_ids`, real V4 test unskipped, verify_inference passes. R rests on a user-confirmed app display (screenshots corroborate it). |
| FUS-03 (L) | 09-10, 11, 14, 18..20, 23, 24, 27, 28 | L | SATISFIED | Run 20261018-1435: V0-V5 on one `cv_split_sha256`, comparisons.json complete, recomputed H3 matches, no held-out access. |
| FUS-04 (L,R) | 09-03, 08, 09, 10, 11, 12, 16, 17, 22, 25, 26, 27, 28 | L,R | SATISFIED | Six registry checkpoints (V0-V5), V4 deployed by pre-registration (`deployed_variant: V4` in the frozen protocol), frozen_set with sha, card lists both encoders and licences, wording is small-n. |
| FUS-05 (L) | 09-13, 15, 21, 23, 25, 27, 28 | L | SATISFIED | See SC4. The report is descriptive and makes no significance claim. |

### Honesty / lock checks
- `python -m wsi_ai.evaluation.test_lock status` for task `tcga_nsclc_luad_lusc` and test sha 809bb4c7... gives `access_count: 0`. Run manifest `test_access_count` 0, `test_ids_absent` true, and the lock count is the same before and after.
- All results are labelled model-selection or CV estimates on 120 development slides (TRAINED-ON-REAL). No held-out claim is made anywhere checked (REPORT, card, panel, AGENTS.md).
- The deployed prediction slide is in the refit training set. The summaries label it pipeline evidence, not performance, and the label is correct.
- The V0 re-run reproducibility check is flagged (max |dAUROC| 0.0208 against threshold 0.02). It is disclosed in REPORT.md as "a flag, not a gate" (Phase 7 reference 0.739 against re-run 0.737). Not a gap.
- ADR-40, ADR-41 and ADR-42 exist in `docs/DECISIONS.md`.

### Behavioral spot-checks / tests run (read-only, targeted)
| Check | Result |
|-------|--------|
| `src/ai` `test_dual_path.py` | 36 passed |
| `src/ai` abmil_and_checkpoint + multipart_bags + inference + results_v11 + wording | 136 passed |
| `src/backend` `test_phase9_real_tcga.py` + `test_multi_encoder_api.py` | 24 passed, no skips |
| `experiments` verify_inference, sensitivity_prereg, freeze_sensitivity | 25 passed |
| `experiments` `test_ablation.py` + `test_refit_register.py` | 112 passed |
| `verify_inference.py` on `inf_a6b52878b22eddaf` | exit 0, residual 1.46e-07 |
| Independent h5py contribution-sum check | matches logits to 1e-6 |
| Independent recompute of H3 stats | exact match |

The full suites were not re-run. 09-28 reported them green with no code change since, and `git status` shows only `.planning/milestone.lock` modified.

### Anti-patterns
- No TBD/FIXME/XXX/TODO/HACK markers in any Phase 9 changed source file, and none added in the `2f18fa8..HEAD` diff.
- Code-review warnings WR-01 to WR-04 are real but non-blocking, and none is triggered by this run's data:
  - WR-01: Holm drops undefined p-values, which could be anti-conservative. All H1-H3 p-values are defined here, and the recomputed Holm matches.
  - WR-02: wrong D-45 reason code for three sensitivity-split refusals. Exit code is unaffected.
  - WR-03: `register_model` accepts missing fields in a trained registration. `stats_compare` always writes them, and the present values are correct.
  - WR-04: GPU session opened with nothing to do, and an orphan run dir on a busy GPU.
- Info items IN-01 to IN-07 are cosmetic or robustness only. IN-07 (the panel shows only part 0 of the feature cache id in the prediction row) is cosmetic; the screenshot shows both caches in the Features section.
- Minor observation: `stats/table5.json` has `banner: null`. The honesty banner is present in REPORT.md and comparisons.json (`estimate_label`). Cosmetic.
- Advisory (coincidental-reliance): none recorded. The branch-2 test is fixture-based by design, and it uses a positive control and a wall-time budget assertion (small flakiness risk on slow machines).

### Human verification
None outstanding. The app display was user-confirmed in 09-26 and I corroborated it with the screenshot and the independent read-back.

### Gaps Summary
No gaps. The phase goal is achieved at the claimed honesty levels: I+S for the model code, L for the ablation and deployed V4, R for the app path. The H1-H3 outcome is "no detectable difference at this sample size" (V4 vs V0 delta +0.087, Holm p 0.273), and the deployed V4 follows the pre-registration rather than the results. Recommended non-blocking follow-ups: fix WR-01 and WR-03 before Phase 16 reuses the stats and registration code.

_Verified: 2026-10-19 - Verifier: Claude (gsd-verifier)_
