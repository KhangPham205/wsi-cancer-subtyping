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

The full pilot/CV run uses `experiments/run_context_cv.py`, `experiments/configs/train_phase19_defaults.yaml`, and `experiments/kaggle/k20a_transmil_cv/k20a_transmil_cv.ipynb`. Its labelled pilot and 5×3 CV have not started. The two-fold resource preflight below is excluded from every model-performance table.

## Two-fold real-data resource preflight, 2026-11-21

[Private Kaggle notebook `wsi-k20a-transmil-probe` version 1](https://www.kaggle.com/code/dinhtri950/wsi-k20a-transmil-probe) completed on two Tesla T4s, one frozen development fold per GPU (`r0f0`, `r0f1`) at a fixed `1e-4` learning rate for resource measurement only. It used `dinhtri950/wsi-code-t1-contract` version 4 (bundle HEAD `fa25a024e05a3da5565379e055dcb60f74cccc3a`, SHA-256 `8770bba1d7df11bb077e5c99c34a4d577a50c70e604a6e6f0a620b681708135a`), `honolulu0630/wsi-feat-phikon2-dev` version 1, and the K-04 manifest SHA-256 `0e1c4fe141fab3ab26b1d894206cef70a06cc7faef1fbb28a02d4fe1878f5920`. The TV2 dev-subset proof ran and K-04 reported 120/120. No held-out row was mounted. The environment reported PyTorch `2.11.0+cu130` and Kaggle image `gcr.io/kaggle-gpu-images/python@sha256:fc720c15545eb096a510e1f085b17fc118387a007599424d953a4f327b71cacf`.

| Fold | Epochs completed | Median epoch time | Full unit time | CUDA peak allocated | CUDA peak reserved |
|---|---:|---:|---:|---:|---:|
| `r0f0` | 7 | 14.112 s | 117.817 s | 1,334.0 MiB | 3,382.0 MiB |
| `r0f1` | 7 | 13.869 s | 115.246 s | 1,334.2 MiB | 5,392.0 MiB |

The total GPU memory per card was 14,911.7 MiB. The larger reserved peak left at least 9,519.7 MiB unreserved on its card; CUDA allocated memory is lower because the caching allocator retains blocks. The notebook output contains only `t1-real-fold-probe/t1_real_fold_resource.json` (SHA-256 `18344cf58c9bda099932d2e9a3ff5cba8d0cd60690f89ebdbfa8286bef9fca65`) and the Kaggle execution log. Both files passed a barcode/UUID scan, and the JSON contains no AUC or predictions. The run is a recorded unsigned-19-S3 development-only deviation, not a confirmatory fold result.

**K-06 quota proposal for Hung to review:** a T1 pilot plus CV uses 20 fold runs (10 pilot, then 10 remaining folds because the selected repeat-0 folds resume). At 1.5× the slower measured unit, this is about **0.98 T4 GPU-hours**, or **0.49 wall hours on two T4s**, plus setup, installation, cache copy and any failed/repeated runs. Reserve at least **1.5 T4 GPU-hours for T1** until the pilot confirms actual timing. This estimate is for T1 only; Hung must combine it with M1, baselines and each account's remaining quota before adopting a joint budget. It is not a model-performance estimate.
