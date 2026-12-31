# Phase 19 signed P1/P1-cls refit (19-05)

Kaggle notebook [`dinhtri950/wsi-phase19-baseline-refit`](https://www.kaggle.com/code/dinhtri950/wsi-phase19-baseline-refit), version 4, completed on two Tesla T4 GPUs. This is a development-only refit under the frozen 19-S3 protocol and its committed shared learning-rate binding. The dev-subset proof reported zero held-out rows; no held-out evaluation was run.

| Pin | Value |
|---|---|
| Code commit | `3e7eaa5ef16f75fc7a6337dc5593ea2a03394cc9` |
| K-04 manifest SHA-256 | `0e1c4fe141fab3ab26b1d894206cef70a06cc7faef1fbb28a02d4fe1878f5920` |
| Dev split SHA-256 | `1809edae0a98a57ab7f7f8f5c9debb3cae3c51830910fe7f1140a5b90c41689e` |
| Kaggle image digest | `fc720c15545eb096a510e1f085b17fc118387a007599424d953a4f327b71cacf` |
| Downloaded refit manifest SHA-256 | `0722dda01f95eec797cc3823b1c4dd14ee8981292e16456fb7a3c03e60437054` |

| Variant | Refit epochs | OOF temperature | Chance-level guard | Checkpoint JSON SHA-256 | Weights SHA-256 |
|---|---:|---:|---|---|---|
| P1 | 10 | 1.444049 | passed | `d2605def8f81c0137607e31a51e69586dcd9baf7fc3e3f0e1527e1b1fedae46b` | `fd270f8490f854d88bdec80768678041bee2121a6613f04c1075037d26866fe5` |
| P1-cls | 10 | 1.471853 | passed | `02590a6bed5026d060aa957c8f2ef43ea9f70d1a1097bf92b297275efc1cc499` | `be279e2110d3b378208e9dd7ae1bfa5701c4e2d1a341fe1efb8e6157bd743fbf` |

Both checkpoints, calibration files and refit-source files passed local SHA-256 checks against `refit_result.json`; both checkpoint contracts passed `CheckpointContract.validate()`. The refits used the pre-registered lower-median CV best epoch and shared learning rate `1e-4`.

Cross-fitted calibration did not improve Brier score: P1 changed from 0.119204 to 0.123360, and P1-cls from 0.124092 to 0.130436. These are development OOF diagnostics, not held-out performance. The fitted temperatures are retained because the calibration method was fixed before the refit.
