# Experiments — feature preparation, MIL training, evaluation

All scripts import the shared `wsi_ai` package (installed in the backend venv
with `pip install -e "src/ai[ml,dev]"`). There is no duplicated preprocessing,
encoder, or model code here.

> **Status (2026-09-23): real supervised training is BLOCKED** — the repository
> has no genuinely labeled dataset. The pipeline is implemented and tested end
> to end on clearly synthetic fixtures (`tests/`), which proves the software
> works but says nothing about classification performance.

## Layout

| Path | Purpose |
|------|---------|
| `configs/task_template.yaml` | Template task contract (placeholders only) |
| `configs/train_abmil.yaml` | ABMIL training configuration |
| `prepare_features.py` | Phase 2 manifests + Phase 3 feature caches for every labeled slide |
| `train_mil.py` | Leakage-free split, training (val selection), held-out test evaluation, checkpoint |
| `register_model.py` | Validate and promote a checkpoint into the trusted registry |
| `benchmarks/` | Feature-extraction and viewer-responsiveness measurements |
| `benchmarks/*.json` | Spike results (`spike-result/1.0`), guarded by `tests/test_benchmark_json_hygiene.py` (no paths, IDs or host details) |
| `spikes/` | Phase 4 feasibility spikes and the torch-free `spikelib.py` (see `spikes/README.md`) |
| `runs/` | Run outputs (git-ignored) |

## Steps to complete real-data validation

1. **Choose a task and a genuinely labeled dataset.** Labels must come from a
   documented source (e.g. pathology reports, study metadata). Never infer
   labels from slide appearance, folder names, or filenames; do not mix
   histological and molecular subtype definitions.
2. **Place slides** under `data/raw/` (any sub-folders).
3. **Write the label CSV** with columns `slide_id,slide_ref,patient_id,class_label`
   (optional `split` for an official split). `slide_ref` is the path relative to
   `data/raw`; `slide_id` must equal the app's ID for that file:
   ```bash
   src/backend/.venv/bin/python -c "from wsi_ai.slide_identity import compute_slide_id; print(compute_slide_id('cohort/case1.svs'))"
   ```
4. **Copy `configs/task_template.yaml`**, fill in `task_id`, `task_name`,
   `label_mapping`, `label_source`, `dataset_manifest`.
5. **Prepare features** (GPU recommended):
   ```bash
   src/backend/.venv/bin/python experiments/prepare_features.py \
     --task-config experiments/configs/my_task.yaml --data-dir data/raw \
     --processed-dir data/processed --weights-dir data/models/encoders \
     --target-mpp 0.5 --output-size 256 --report experiments/runs/prepare_my_task.json
   ```
   Slides without MPP metadata fail in `--target-mpp` mode (reported, not
   silently converted); use `--native-level` only if the cohort's levels are
   physically comparable.
6. **Train and evaluate**: copy `configs/train_abmil.yaml`, point `task_config`
   at your task, set `model_id`, and match `features.patch_extraction` to step 5:
   ```bash
   src/backend/.venv/bin/python experiments/train_mil.py --config experiments/configs/my_train.yaml
   ```
   Output: `experiments/runs/<run>/report.json` (dataset/split counts, configs,
   history, train/val/test metrics, per-slide predictions), `split.json`, and
   `checkpoint/<model_id>/`.
7. **Review** class balance, per-class metrics, undefined AUROCs, and the
   small-sample warnings. Training metrics are not evidence of generalization;
   only the held-out test partition is.
8. **Register** the checkpoint for the app:
   ```bash
   src/backend/.venv/bin/python experiments/register_model.py \
     --checkpoint experiments/runs/<run>/checkpoint/<model_id> --models-dir data/models/checkpoints
   ```
   It then appears in `GET /api/models` and the AI Analysis panel.

## Protocol guarantees

- Patient-level grouping: all slides of a patient stay in one partition.
- Validation selects the checkpoint and early-stops; the test set is evaluated
  once after selection and never used for tuning.
- The checkpoint records the task, label mapping, encoder identity (weights
  SHA-256, preprocessing), patch definition, split/dataset hashes, and software
  versions; inference refuses incompatible features.
- Training bags may be subsampled (`max_instances_train`, seeded); evaluation
  and inference always use the full bag.

## Tests

```bash
cd experiments && ../src/backend/.venv/bin/python -m pytest tests
```
