# Phase 24: ABMIL on Phikon-v2 (P1) as the default model

On 2026-12-30 the application's default model changed from V4 to **P1**, `tcga_nsclc_p1_abmil_phikonv2_v1`: frozen Phikon-v2
features and gated ABMIL. V4, V0 and M1 stay registered and can still be chosen on the Analyze tab.

## Why this model

| Evidence | P1 | V4 | Bi-Mamba (M1) |
|---|---|---|---|
| Cross-validation, 120 development slides, 5 folds × 3 repeats, ROC-AUC (95 % CI) | 0.921 (0.848–0.994) | 0.824 (0.759–0.889) | 0.842 (0.766–0.917) |
| Fixed split, 80 test slides from 2 unseen institutions, ROC-AUC (95 % CI) | 0.984 (0.960–1.000) | not run | 0.901 (0.820–0.966) |

- P1 scored higher than V4 in the signed cross-validation comparison: Δ = +0.098 (0.025–0.170), Holm-adjusted p = 0.047, close to 0.05.
- The no-mixer control scored the same as P1 in both studies (0.921 and 0.982). P1 is used because the signed rule selected it.
- The registered checkpoint is the ABMIL of the fixed-split comparison (protocol SHA-256 `2844b2f4…`), one training run on 117 slides.
- V4's held-out 0.827 comes from another test set (30 slides) and cannot be compared with 0.984.

## Accesses to the 80-slide test part

1. Bi-Mamba, Kaggle run `se374-m1-v5`.
2. ABMIL and the no-mixer control, one scoring each, 2026-12-27 (UTC). ABMIL and the control were added after the Bi-Mamba result was known.

The registration read the stored predictions of access 2 and scored nothing. The project's own Phase 16 test lock was not touched.

## Does it work on patches cut by this application?

The checkpoint was trained on TRIDENT/GrandQC patches; the application uses its own tissue detection and grid.
`experiments/fixed_split_app_check.py` measured the difference (record: `experiments/results/fixed_split_app_check.json`).

- **Same slide, both pipelines (22 slides):** the probability differs by 0.0007 at the median and 0.029 at most; the class is the same on all 22.
- **93 development slides not matched to its training or validation slides, application patches:** ROC-AUC 0.930 (0.874–0.975), accuracy 0.828.

The fixed-split dataset is anonymised, so shared slides were found by comparing features, not names. The match is a heuristic; stricter
and looser limits gave 0.921 (75 slides) and 0.935 (98 slides). Matches to the test part were not looked for.

The displayed confidence uses a temperature of 1.44 fitted on those 93 slides. It never changes the predicted class.

## Limits

- One training run, two test institutions, and an encoder whose pretraining data includes TCGA: 0.984 may be optimistic.
- No scanner review and no attention checks were done for this checkpoint.
- Phikon-v2 allows non-commercial use only, and the checkpoint inherits that.
- The "seen in training" label in the library follows the 120-slide development set of V4, not P1's own training slides.
- `experiments/configs/release_v1.yaml` still names V4: the v1.0 release and its smoke test are unchanged.
- Code without the fixed-split card rules (any branch before `phase24-abmil-p1`) rejects the card and falls back to V4 as default.

## Decision (draft, not numbered yet)

A model card may be `deployed` with `selected_by: fixed_split_comparison`. It then needs a `protocol.fixed_split` block equal to the
checkpoint's, and an evaluated held-out block bound to its weights, in place of the cross-validation refit block. This keeps V4's rules
unchanged and avoids describing P1 as a refit.

## Commands

```bash
python experiments/fixed_split_app_check.py --help     # score the development slides, find overlaps
python experiments/register_fixed_split.py --help      # check, calibrate, register; --dry-run writes nothing
```

To go back to V4, delete the directory of `tcga_nsclc_p1_abmil_phikonv2_v1` in the model registry.
