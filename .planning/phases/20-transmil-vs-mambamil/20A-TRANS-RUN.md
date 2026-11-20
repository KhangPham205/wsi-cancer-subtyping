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

The proposed run uses `experiments/run_context_cv.py`, `experiments/configs/train_phase19_defaults.yaml`, and `experiments/kaggle/k20a_transmil_cv/k20a_transmil_cv.ipynb`. It has not started on real development labels. The private code dataset must first contain a bundle with these files.
