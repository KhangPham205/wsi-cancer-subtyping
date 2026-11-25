# 20A — TransMIL T1 run record (TV3)

## Synthetic training path, 2026-11-20

- The shared `context_mil` model uses the `transmil` mixer on real grid coordinates. `run_training` now constructs coordinate-bearing train, validation and evaluation bags only when the model requires them; V0/V4 stay coordinate-free.
- [Kaggle contract notebook version 3](https://www.kaggle.com/code/dinhtri950/wsi-t1-contextmil-contract) completed the shared ContextMIL tests, T1 mixer tests and a one-epoch synthetic T1 training run through the common runner (`pytest_exit_code: 0`). The training smoke saved a valid checkpoint 1.2. Code bundle HEAD `a07ceee86cea75704540d7cd56e7c0dea6cfbc01`; bundle SHA-256 `a697bcef2aa722f74ab3ac24d3ffa27b6f5a5cf9536220e7436b9df4830643b1`. This is an engineering test, not a classification result.

## T4 full-model resource probe, 2026-11-20

[Kaggle resource notebook version 1](https://www.kaggle.com/code/dinhtri950/wsi-t1-resource) used synthetic 1024-dimensional embeddings, unique grid cells and synthetic labels only. The measured model has 877,332 parameters, within the plan's 1.5 million total limit. The host was Tesla T4, PyTorch 2.11.0+cu130, Kaggle image `gcr.io/kaggle-gpu-images/python@sha256:fc720c15545eb096a510e1f085b17fc118387a007599424d953a4f327b71cacf`; a GPU lease was held. The notebook output contains `t1-resource/t1_resource.json`.

| Synthetic operation | Peak reserved | Time | Result |
|---|---:|---:|---|
| Train step, N=8192 | 1066 MiB | 2.792 s | pass; 13,846 MiB remained |
| Train step, N=4096 | 664 MiB | 0.140 s | pass |
| Train step, N=2048 | 424 MiB | 0.081 s | pass |
| Full-bag inference, N=28,345 | 1374 MiB | 0.088 s | pass |

The first train step includes CUDA warm-up, so the times are neither stable epoch times nor a model comparison. The synthetic grid is wider and denser than some real slides; the real-fold probe must still measure data loading and full-epoch VRAM/time. By the predeclared first-passing-N ladder and Hung's K-20B probe for P1/P1-cls/M1, N=8192 is the proposed shared training limit.

## Dev-only CV protocol state

TV3 authorized "Chạy ngay, ghi sai lệch như M1" on 2026-11-20. The 19-S3 draft remains unsigned by TV3. The T1 notebook records this as a protocol deviation, selects a T1-specific learning rate from repeat 0, and re-pins the TV2 dev-only split through the P1–P4 proof. These results are descriptive CV model-selection estimates only; they cannot enter the four confirmatory 19-S3 comparisons. A later confirmatory run requires the signed shared protocol and the common P1-cls learning rate. The notebook does not contain held-out rows or access a test lock.

The dev-only pilot/CV run uses `experiments/run_context_cv.py`, `experiments/configs/train_phase19_defaults.yaml`, and `experiments/kaggle/k20a_transmil_cv/k20a_transmil_cv.ipynb`. Run 1 is recorded below as a protocol deviation. The two-fold resource preflight is excluded from every model-performance table.

## Two-fold real-data resource preflight, 2026-11-21

[Private Kaggle notebook `wsi-k20a-transmil-probe` version 1](https://www.kaggle.com/code/dinhtri950/wsi-k20a-transmil-probe) completed on two Tesla T4s, one frozen development fold per GPU (`r0f0`, `r0f1`) at a fixed `1e-4` learning rate for resource measurement only. It used `dinhtri950/wsi-code-t1-contract` version 4 (bundle HEAD `fa25a024e05a3da5565379e055dcb60f74cccc3a`, SHA-256 `8770bba1d7df11bb077e5c99c34a4d577a50c70e604a6e6f0a620b681708135a`), `honolulu0630/wsi-feat-phikon2-dev` version 1, and the K-04 manifest SHA-256 `0e1c4fe141fab3ab26b1d894206cef70a06cc7faef1fbb28a02d4fe1878f5920`. The TV2 dev-subset proof ran and K-04 reported 120/120. No held-out row was mounted. The environment reported PyTorch `2.11.0+cu130` and Kaggle image `gcr.io/kaggle-gpu-images/python@sha256:fc720c15545eb096a510e1f085b17fc118387a007599424d953a4f327b71cacf`.

| Fold | Epochs completed | Median epoch time | Full unit time | CUDA peak allocated | CUDA peak reserved |
|---|---:|---:|---:|---:|---:|
| `r0f0` | 7 | 14.112 s | 117.817 s | 1,334.0 MiB | 3,382.0 MiB |
| `r0f1` | 7 | 13.869 s | 115.246 s | 1,334.2 MiB | 5,392.0 MiB |

The total GPU memory per card was 14,911.7 MiB. The larger reserved peak left at least 9,519.7 MiB unreserved on its card; CUDA allocated memory is lower because the caching allocator retains blocks. The notebook output contains only `t1-real-fold-probe/t1_real_fold_resource.json` (SHA-256 `18344cf58c9bda099932d2e9a3ff5cba8d0cd60690f89ebdbfa8286bef9fca65`) and the Kaggle execution log. Both files passed a barcode/UUID scan, and the JSON contains no AUC or predictions. The run is a recorded unsigned-19-S3 development-only deviation, not a confirmatory fold result.

**K-06 quota proposal for Hung to review:** a T1 pilot plus CV uses 20 fold runs (10 pilot, then 10 remaining folds because the selected repeat-0 folds resume). At 1.5× the slower measured unit, this is about **0.98 T4 GPU-hours**, or **0.49 wall hours on two T4s**, plus setup, installation, cache copy and any failed/repeated runs. Reserve at least **1.5 T4 GPU-hours for T1** until the pilot confirms actual timing. This estimate is for T1 only; Hung must combine it with M1, baselines and each account's remaining quota before adopting a joint budget. It is not a model-performance estimate.

## T1 dev-only pilot and 5×3 CV, run 1, 2026-11-21

[Private Kaggle notebook `wsi-k20a-transmil-cv` version 1](https://www.kaggle.com/code/dinhtri950/wsi-k20a-transmil-cv) completed with code bundle HEAD `fa25a024e05a3da5565379e055dcb60f74cccc3a` from `dinhtri950/wsi-code-t1-contract` version 4, two Tesla T4 GPUs, PyTorch `2.11.0+cu130`, and Kaggle image `gcr.io/kaggle-gpu-images/python@sha256:fc720c15545eb096a510e1f085b17fc118387a007599424d953a4f327b71cacf`. Its ContextMIL/TransMIL test cell exited successfully. The mounted K-04 cache had 120/120 slides; manifest SHA-256 `0e1c4fe141fab3ab26b1d894206cef70a06cc7faef1fbb28a02d4fe1878f5920`. The TV2 dev-subset proof ran before training. Split SHA-256 `1809edae0a98a57ab7f7f8f5c9debb3cae3c51830910fe7f1140a5b90c41689e`; training-defaults SHA-256 `a226adc6da710f00aab30e209308cd3568beb8c1f09695ce37fb0c4f5dcfa212`; draft-protocol SHA-256 `fab7e07692031b568d0183882365264292e7dfe5064a9c0a4782c4c995424c36`; selected-run config SHA-256 `6693cf592281e66b746142f69ab83bf43eb05720541899856d46af9715f8641b`.

| Step | Observed result |
|---|---|
| T1-specific repeat-0 learning-rate pilot | Mean fold ROC-AUC `0.8250` at `1e-4` and `0.8597` at `5e-4`; the fixed 0.005 tie rule selected **`5e-4`**. This model-specific choice is a recorded 19-S3 deviation. |
| T1 5×3 CV at `5e-4` | **15/15 units** completed on 120 development slides and 120 patients from 23 institutions; all 15 units stopped early. The CV model-selection ROC-AUC estimate was **0.8398**, corrected repeated-CV 95% CI **[0.7247, 0.9549]**. This is descriptive only. |
| Time | Pilot 627 s; selected-rate CV stage 572 s (five pilot units were reused); whole notebook 0.38 h wall on two T4s. Median fold epoch time 13.73 s; median best epoch 2. |
| Held-out and privacy | `test_access_count: 0`. The notebook's identifier check passed, and a local scan of all 97 downloaded JSON/log files found no TCGA barcode or GDC UUID. |

The downloaded artefacts remain under git-ignored `data/kaggle-kernels/t1-cv-output-v1/`, including all unit reports, out-of-fold rows and checkpoints. `k20a/k20a_results.json` SHA-256 `1725e6c2424bac966fbe32320ded1e1e25276cd48ef39f13600a33ced9550d70`; selected-rate `runs/T1/lr5e-4/summary.json` SHA-256 `b4f3fcc9440215c59a4e04273009a9207a65d1eec138f6f5886893bdd01f728e`. These results are **not** eligible for the four confirmatory comparisons or deployment selection: 19-S3 remains unsigned, the T1 pilot chose its own learning rate instead of the proposed shared P1-cls rate, and the TV2 dev-only split was re-pinned through P1–P4. A signed-protocol rerun is required for that use.

The observed 0.38 h wall on two provisioned T4s is about 0.76 T4-hours of allocated time, below the earlier 1.5 T4-hour T1 planning reserve; Kaggle's quota accounting and the remaining quota on each account still need Hung/TV3 review under K-06. No cross-model conclusion is drawn from this run.

## T1 signed-protocol CV, Kaggle version 3, 2026-11-22

[Private Kaggle notebook `wsi-phase20a-signed-t1-cv` version 3](https://www.kaggle.com/code/dinhtri950/wsi-phase20a-signed-t1-cv) completed all 15 development units (3 repeats × 5 folds). The run used code bundle HEAD `497ef5e9c015d09cc569daefb3d2a05437f1aaba`, bundle SHA-256 `ac6a74a4a3327a5c1c81829d62c452f262cc50cb4775dc4ba715ee06dc8b6c92`, the signed protocol SHA-256 `7f6d4242f1ba6e09d4c6ba3040990312f94801004727810262df6183ec3d7799`, and binding SHA-256 `373ccf14eae2ccfbadc6f5854841882d68a72172c8dfde1a7ba1ae582dd3c996`. The split SHA-256 was `1809edae0a98a57ab7f7f8f5c9debb3cae3c51830910fe7f1140a5b90c41689e`; the Phikon-v2 K-04 cache manifest SHA-256 was `0e1c4fe141fab3ab26b1d894206cef70a06cc7faef1fbb28a02d4fe1878f5920`.

`run_config.json` records `protocol_status: signed`, no deviations, shared learning rate `1e-4`, dropout `0.25`, training cap 8192 patches, `transmil` mixer with tile size 128, and full-bag cap 32768. The two GPUs were Tesla T4; PyTorch was `2.11.0+cu130`; the Kaggle image digest was `fc720c15545eb096a510e1f085b17fc118387a007599424d953a4f327b71cacf`. The notebook recorded `test_access_count: 0`.

The 120-slide, 120-patient development CV model-selection estimate was mean ROC-AUC **0.8421** with corrected repeated-CV 95% CI **[0.7571, 0.9272]**. All 15 unit reports, OOF files, resource files and checkpoints were downloaded and checked for presence. The largest fold CUDA peak reserved was 5392 MiB; median unit time was 99.30 s. Notebook wall time was 1052.5 s on two T4s (about 0.585 allocated T4-hours), including setup and analysis. A local scan of the downloaded JSON/log files found no patient barcode or GDC UUID. The held-out split was not used. This run can enter the pre-registered comparisons after its peers have matching signed-run evidence; the earlier T1 run at model-selected `5e-4` remains descriptive only.

The downloaded files are git-ignored under `data/kaggle-output-phase20a-signed-t1-cv-v3/`. SHA-256: `phase20a-signed-t1-cv/run_manifest.json` = `8aa6129c4536efbf860e6169b404a6733e021aff93a002baf63eb9e8d2d8d381`; `runs/T1/lr1e-4/run_config.json` = `cd266195dd5750a7085fd775fc65c0e90992546f94fe103410aae0f84f447265`; `runs/T1/lr1e-4/summary.json` = `d8af9e8ba0e34aa9b245b3fac76575c53b089ccfd5bb8192e253cc91e2ec8d48`.

## T1-orig supplementary resource probe, Kaggle version 1

[Private Kaggle notebook `wsi-phase20a-t1-orig-resource` version 1](https://www.kaggle.com/code/dinhtri950/wsi-phase20a-t1-orig-resource) completed two real development-fold resource measurements, `r0f0` and `r0f1`, on separate Tesla T4s. Code bundle HEAD was `e639c96b4d71bf90c118b3a668026a205eaf7359`, bundle SHA-256 `9951eec8cabd3644f60e59337f0d7a5861dceb0a54be5f3d0c43984738ff8f98`. Signed protocol, LR binding, split and K-04 cache manifest SHA-256 match the signed T1 run above. Kaggle image digest was `fc720c15545eb096a510e1f085b17fc118387a007599424d953a4f327b71cacf`; PyTorch was `2.11.0+cu130`. The output declares `comparison_scope: supplementary_descriptive` and `test_access_count: 0`.

| Unit | Completed epochs | Seconds/epoch | Unit seconds | Peak allocated MiB | Peak reserved MiB |
|---|---:|---:|---:|---:|---:|
| `r0f0` | 7 | 10.67 | 93.65 | 1434.3 | 3388 |
| `r0f1` | 7 | 10.34 | 88.27 | 1434.2 | 5472 |

Each T4 reported 14911.7 MiB total; the larger reserved peak left 9439.7 MiB unreserved on that card. Notebook wall time was 97.1 s. The published output contains resource figures only, with no AUC, OOF rows or checkpoints. The downloaded `phase20a-t1-orig-resource/resource.json` under git-ignored `data/kaggle-output-phase20a-t1-orig-resource-v1/` has SHA-256 `2a1247ea6169d19d2d82041d58e1dbe80a10498f782e34697a1627e4581d2c7a`.

## T1-orig supplementary signed-protocol CV, Kaggle version 1

[Private Kaggle notebook `wsi-phase20a-t1-orig-cv` version 1](https://www.kaggle.com/code/dinhtri950/wsi-phase20a-t1-orig-cv) completed all 15 development units (3 repeats × 5 folds). It used code SHA `e639c96b4d71bf90c118b3a668026a205eaf7359`, bundle SHA-256 `9951eec8cabd3644f60e59337f0d7a5861dceb0a54be5f3d0c43984738ff8f98`, the signed protocol SHA-256 `7f6d4242f1ba6e09d4c6ba3040990312f94801004727810262df6183ec3d7799` and binding SHA-256 `373ccf14eae2ccfbadc6f5854841882d68a72172c8dfde1a7ba1ae582dd3c996`. Its split SHA-256 `1809edae0a98a57ab7f7f8f5c9debb3cae3c51830910fe7f1140a5b90c41689e`, K-04 cache manifest SHA-256 `0e1c4fe141fab3ab26b1d894206cef70a06cc7faef1fbb28a02d4fe1878f5920` and Kaggle image digest `fc720c15545eb096a510e1f085b17fc118387a007599424d953a4f327b71cacf` match T1. Both GPUs were Tesla T4; PyTorch was `2.11.0+cu130`.

The run config records `protocol_status: signed`, no deviations, learning rate `1e-4`, dropout `0.25`, training cap 8192 patches and `comparison_scope: supplementary_descriptive`. The 15 checkpoints carry `requires_coords=False`, `ordering=input_order_square`, `supports_exact_contribution=False` and `permutation_invariant=False`; their patch maps are approximate. The notebook records `test_access_count: 0`.

On 120 development slides from 120 patients, the mean ROC-AUC CV model-selection estimate was **0.8208**, corrected repeated-CV 95% CI **[0.7423, 0.8994]**, with no excluded folds. The median fold epoch was 10.63 s, median best epoch 2, maximum CUDA peak reserved 5472 MiB, and notebook wall time 873.5 s on two T4s (about 0.485 allocated T4-hours). All 15 fold reports, OOF files, resource files and checkpoints were downloaded and checked for presence; manifest and summary agree on the ROC-AUC. A scan of downloaded JSON/log files found no patient barcode or GDC UUID. This is a supplementary descriptive run, outside the four primary Holm comparisons; no conclusion about T1 versus T1-orig follows from their means alone.

The downloaded files are git-ignored under `data/kaggle-output-phase20a-t1-orig-cv-v1/`. SHA-256: `phase20a-t1-orig-cv/run_manifest.json` = `894318fee9c15abf43e8e98b9af65e047c0f4e728a317cff746a68cc15a65419`; `runs/T1-orig/lr1e-4/run_config.json` = `64fdf1314da5c6f1d5202f23a0bb1303fd71c3e5eb29df87a21d1da8cd0c06be`; `runs/T1-orig/lr1e-4/summary.json` = `e903f89139ca4a55734eb4bca4086fbd1aee5452e770f4153cae5c1049b430f7`.
