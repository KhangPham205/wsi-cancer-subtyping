# Phase 20A → 20C handoff (TV3)

This record supplies the TransMIL inputs for the joint comparison. It does not select a model or claim that T1 differs from M1. The primary comparisons must use only runs bound to the signed 19-S3 protocol and the same frozen development split, Phikon-v2 cache, Kaggle image and shared learning rate.

## Primary T1

- Kaggle notebook: [`dinhtri950/wsi-phase20a-signed-t1-cv`, version 3](https://www.kaggle.com/code/dinhtri950/wsi-phase20a-signed-t1-cv).
- Run manifest SHA-256: `8aa6129c4536efbf860e6169b404a6733e021aff93a002baf63eb9e8d2d8d381`; run config SHA-256: `cd266195dd5750a7085fd775fc65c0e90992546f94fe103410aae0f84f447265`; CV summary SHA-256: `d8af9e8ba0e34aa9b245b3fac76575c53b089ccfd5bb8192e253cc91e2ec8d48`.
- Protocol SHA-256 `7f6d4242f1ba6e09d4c6ba3040990312f94801004727810262df6183ec3d7799`; binding SHA-256 `373ccf14eae2ccfbadc6f5854841882d68a72172c8dfde1a7ba1ae582dd3c996`; split SHA-256 `1809edae0a98a57ab7f7f8f5c9debb3cae3c51830910fe7f1140a5b90c41689e`; cache manifest SHA-256 `0e1c4fe141fab3ab26b1d894206cef70a06cc7faef1fbb28a02d4fe1878f5920`.
- Development CV: 15/15 folds, 120 slides and 120 patients. Mean ROC-AUC 0.8421, corrected repeated-CV 95% CI [0.7571, 0.9272]. Held-out access count 0. This is a CV model-selection estimate, not a held-out estimate.
- Resource: 1052.5 s notebook wall time on two Tesla T4s; maximum fold peak reserved 5392 MiB; median unit time 99.30 s. Inference seconds per slide and final full-model parameter count still need to be supplied to the 20C table from their owning measurement/code paths.
- Downloaded local, git-ignored artefacts: `data/kaggle-output-phase20a-signed-t1-cv-v3/`, with 15 unit reports, 15 OOF files, 15 resource files and 15 checkpoints. The Kaggle notebook and this hash record identify the source; the raw patient-level OOF files must remain uncommitted.

## Supplementary T1-orig

Square-grid T1-orig is descriptive, outside the four primary Holm comparisons. Its synthetic contract passed on Kaggle with code SHA `e639c96b4d71bf90c118b3a668026a205eaf7359` and bundle SHA-256 `9951eec8cabd3644f60e59337f0d7a5861dceb0a54be5f3d0c43984738ff8f98`. The two-fold resource probe completed on T4×2: maximum peak reserved 5472 MiB, 10.34–10.67 s/epoch; resource JSON SHA-256 `2a1247ea6169d19d2d82041d58e1dbe80a10498f782e34697a1627e4581d2c7a`.

The [signed T1-orig CV notebook, version 1](https://www.kaggle.com/code/dinhtri950/wsi-phase20a-t1-orig-cv) completed 15/15 development folds with the same signed protocol, binding, split, cache and image pins as T1. Mean ROC-AUC was 0.8208, corrected repeated-CV 95% CI [0.7423, 0.8994], held-out access 0. The checkpoint marks patch contribution approximate (`supports_exact_contribution=False`). Its run manifest SHA-256 is `894318fee9c15abf43e8e98b9af65e047c0f4e728a317cff746a68cc15a65419`; run config SHA-256 `64fdf1314da5c6f1d5202f23a0bb1303fd71c3e5eb29df87a21d1da8cd0c06be`; summary SHA-256 `e903f89139ca4a55734eb4bca4086fbd1aee5452e770f4153cae5c1049b430f7`. Its patient-level OOF rows stay under git-ignored `data/kaggle-output-phase20a-t1-orig-cv-v1/`.

## Integration checks for 20C

1. Compare the actual `run_config.json` and manifests of P1, P1-cls, T1 and the new signed M1 by their protocol, binding, split, cache and image digests before computing paired statistics. `phase20b-mamba` commit `be17b30e` records a signed M1 run with mean CV ROC-AUC 0.8417, but its private raw output has not been independently checked here. The older T1 and M1 runs that selected model-specific learning rates are descriptive protocol deviations.
2. Preserve `transmil_orig` registration and checkpoint flag checks when reconciling `phase20a-transmil` with `phase20b-mamba`; the 20B variant list does not yet include T1-orig.
3. Use the shared `wsi_ai.evaluation.wording` and the four pre-registered Holm comparisons. Keep the supplementary T1-orig row separate. Do not spend the held-out lock as part of this handoff.
4. ADR-77 and the final `docs/phase20-report.md` need the joint 20C integration; ADR-76 is still a draft, so do not consume ADR-77's contiguous number on the 20A branch alone.
