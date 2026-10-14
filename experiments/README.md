# Experiments — feature preparation, MIL training, evaluation

All scripts import the shared `wsi_ai` package (installed in the backend venv
with `pip install -e "src/ai[ml,dev]"`). There is no duplicated preprocessing,
encoder, or model code here.

> **Status (2026-09-23): real supervised training is BLOCKED** — the repository
> has no genuinely labeled dataset. The pipeline is implemented and tested end
> to end on clearly synthetic fixtures (`tests/`), which proves the software
> works but says nothing about classification performance.

> **TCGA-NSCLC cohort (Phase 6):** the v1.0 cohort (LUAD vs LUSC, 150 patients) is
> defined and verified, but its slides are not downloaded or quality-checked yet, so
> training on it is still blocked and no classification performance exists. The real-data
> steps below are generated for this cohort; follow the runbook
> [`docs/dataset-tcga-nsclc.md`](../docs/dataset-tcga-nsclc.md).

## Layout

| Path | Purpose |
|------|---------|
| `configs/task_template.yaml` | Template task contract (placeholders only) |
| `configs/train_abmil.yaml` | ABMIL training configuration (documents every optional key) |
| `configs/train_paper_defaults.yaml` | Paper-default training recipe merged by `training_defaults` |
| `configs/eval_protocol.yaml` | Pre-registration template (`status: template`; frozen in Phase 7), hashed into every run manifest |
| `datasets/tcga_nsclc/` | TCGA-NSCLC cohort CLIs: `build_selection.py` (freeze, frame, draw, verify), `probe_headers.py`, `download.py` (fetch, status, prune), `qc_slides.py` (run, add-failure, finalize); runbook: [`docs/dataset-tcga-nsclc.md`](../docs/dataset-tcga-nsclc.md) |
| `prepare_features.py` | Phase 2 manifests + Phase 3 feature caches for every labeled slide |
| `train_mil.py` | Leakage-free split, training (val selection), held-out test evaluation, checkpoint |
| `register_model.py` | Validate and promote a checkpoint into the trusted registry |
| `benchmarks/` | Feature-extraction and viewer-responsiveness measurements, and the RUN-01 live check (`gpu_lease_live_check.py`) |
| `benchmarks/*.json` | Spike results (`spike-result/1.0`), guarded by `tests/test_benchmark_json_hygiene.py` (no paths, IDs or host details) |
| `spikes/` | Phase 4 feasibility spikes and the torch-free `spikelib.py` (see `spikes/README.md`) |
| `runs/` | Run outputs (git-ignored) |

## Steps to complete real-data validation

**For the TCGA-NSCLC cohort, steps 1 to 4 are generated, not written by hand.** Run the cohort steps of
[`docs/dataset-tcga-nsclc.md`](../docs/dataset-tcga-nsclc.md) (freeze, probe, draw, download, QC, replacements,
finalize). They produce the label CSV under `data/raw/tcga_nsclc/labels/` and the task config
`configs/tcga_nsclc_luad_lusc.yaml` with the exact acknowledgement; then continue at step 5 with that task config.
Slide-property failures found while preparing features go back to the cohort with
`qc_slides.py add-failure` (see the runbook), never by editing the review file. The steps below stay valid for any
other genuinely labeled dataset.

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

## `train_mil.py` configuration keys and flags (Phase 5)

All new keys are optional; a Phase 3 config runs unchanged (its checkpoint is now
format 1.1, ADR-32).

| Key | Meaning |
|-----|---------|
| `training_defaults: <path>` | Merge the paper recipe (`configs/train_paper_defaults.yaml`) first. `training.learning_rate` is then required in your config (else exit 2) |
| `architecture: abmil` | A registered architecture; an unknown name exits 2 |
| `features.encoders: [{role, encoder_id, encoder_weights_dir}]` | One entry per feature part, all from one patch extraction. Replaces `features.encoder_id` / `encoder_weights_dir`; giving both styles exits 2 |
| `lease: {enabled, wait_s, ollama_host, min_free_vram_gib}` | GPU lease settings: `enabled: auto\|true\|false`, defaults `auto`, 1800, `null`, 1.0 |

| Flag | Meaning |
|------|---------|
| `--config PATH` | The training config (required) |
| `--gpu-lease auto\|on\|off` | Overrides `lease.enabled`; `off` with a non-CPU device exits 2 |
| `--lease-wait-s SECONDS` | Overrides `lease.wait_s`; a busy GPU after the wait exits 5 |
| `--ollama-host URL` | Overrides `lease.ollama_host` (loopback only) |
| `--min-free-vram-gib GIB` | Overrides `lease.min_free_vram_gib` (default 1.0) |
| `--new-test-access` | Allow a new checkpoint to use an already-accessed held-out test set; requires `--reason` |
| `--reason TEXT` | Why the new access is justified (at least 10 non-space characters) |
| `--confirm-test-access` | Confirm the first held-out access on real-trained data |

Exit codes (the one table shared by every CLI, `docs/DEV_GUIDE.md`):

| Code | Meaning |
|------|---------|
| 0 | ok, including "real test set locked, not evaluated" |
| 2 | usage or config (undocumented `label_source`, run dir outside the runs directory, `--new-test-access` without `--reason`, ...) |
| 3 | integrity (the run directory already exists, mixed encoder identities) |
| 4 | held-out test access refused |
| 5 | `gpu_busy` (stderr JSON with a reason) |
| 6 | missing features (stderr JSON with a count only) |

**Same-seed re-runs.** Training again, even with the same seed and config, writes
a new checkpoint with a new weights sha256. The test lock is keyed by the
held-out set but accepts subjects, and a new checkpoint is a new subject: once
the test set has been accessed, evaluating it again exits 4 unless you pass
`--new-test-access --reason "<why>"`. A re-evaluation of an already accepted
checkpoint is idempotent. Check the count first:

```bash
src/backend/.venv/bin/python -m wsi_ai.evaluation.test_lock status --task-id <task_id> --test-set-sha256 <64-hex>
```

Every report prints `Held-out test accessed N time(s)`, and
`experiments/runs/<run>/run_manifest.json` records the access.

**Live GPU check (RUN-01).** With an Ollama model already installed (the script
never pulls) and the GPU otherwise idle:

```bash
src/backend/.venv/bin/python experiments/benchmarks/gpu_lease_live_check.py --model <ollama-tag> --check-preconditions
src/backend/.venv/bin/python experiments/benchmarks/gpu_lease_live_check.py --model <ollama-tag> \
  --out experiments/benchmarks/gpu_lease_live.json
```

It loads the model, then runs a worker feature-extraction job and a
`train_mil.py` run on synthetic data; each must finish on `cuda:*` with the model
gone from Ollama, or stop with `gpu_busy`. The committed result
(`gpu_lease_live.json`, role labels and aggregates only) is the evidence for
RUN-01 at level R. Run nothing else on the GPU during the check.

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
