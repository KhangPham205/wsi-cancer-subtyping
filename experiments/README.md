# Experiments — feature preparation, MIL training, evaluation

All scripts import the shared `wsi_ai` package (installed in the backend venv
with `pip install -e "src/ai[ml,dev]"`). There is no duplicated preprocessing,
encoder, or model code here.

> **Status.** The Phase 3 engineering pipeline and the Phase 7 baseline machinery (batch preparation, frozen
> site-preserved 5x3 cross-validation, pilot G, refit, registration with a model card) are implemented and tested on
> clearly synthetic fixtures (`tests/`), which proves the software works but says nothing about classification
> performance. The real cohort is TCGA-NSCLC (LUAD vs LUSC, 150 patients, downloaded and QC-complete, see
> [`docs/dataset-tcga-nsclc.md`](../docs/dataset-tcga-nsclc.md)). The real V0 cross-validation, the refit and the
> registration are run by the "TCGA-NSCLC V0 runbook" below. A cross-validation figure is a model-selection estimate
> on the development set, never a test result: the held-out test set stays locked until Phase 16.

## Layout

| Path | Purpose |
|------|---------|
| `configs/task_template.yaml` | Template task contract (placeholders only) |
| `configs/train_abmil.yaml` | ABMIL training configuration (documents every optional key) |
| `configs/train_paper_defaults.yaml` | Paper-default training recipe merged by `training_defaults` |
| `configs/eval_protocol.yaml` | Pre-registered evaluation protocol: frozen v1 in Phase 7 (`status: frozen`); the pilot-G amendment (v2) is the only permitted change; hashed into every run manifest |
| `configs/tcga_nsclc_v0_cv.yaml` | V0 cross-validation config (the split file and its sha pin, the training recipe; no learning rate) |
| `configs/tcga_nsclc_shared_hparams.yaml` | Written by `run_cv.py --record-pilot-g`: the shared learning rate derived from protocol v2 |
| `datasets/tcga_nsclc/` | TCGA-NSCLC cohort CLIs: `build_selection.py` (freeze, frame, draw, verify), `probe_headers.py`, `download.py` (fetch, status, prune), `qc_slides.py` (run, add-failure, finalize); runbook: [`docs/dataset-tcga-nsclc.md`](../docs/dataset-tcga-nsclc.md) |
| `prepare_features.py` | Batch preparation (Phase 7): Phase 2 manifests + Phase 3 feature caches for every labeled slide, a coded report row per slide, `--preflight`, `--pilot`, `--worker-trial-of`, `--extractions-out`; Phase 8 adds repeatable `--encoder-id`, `--extractions-in`, `--split-file`, `--verify-only` / `--features-out`, `--min-free-gb` (see [Phase 8 multi-encoder features](#phase-8-multi-encoder-features)) |
| `freeze_cv_split.py` | Freeze the site-preserved 5x3 CV split once (`cv_split_v1.json`), `--verify` byte comparison |
| `run_cv.py` | V0 cross-validation, pilot G (`--pilot-g`, `--record-pilot-g`), the protocol v3 refit rule (`--record-refit-rule`), `--preflight`, `--check-protocol`, `--resume` |
| `analyze_cv.py` | Idempotent CPU-only analysis of a completed CV run (summary, calibration, bias files, `REPORT.md`) |
| `refit_model.py` | Refit V0 on the whole development set under the protocol v3 rule (fixed E epochs, final weights, chance-level guard; exit 9 when the guard refuses) and write the calibrated checkpoint |
| `train_mil.py` | Leakage-free split, training (val selection), held-out test evaluation, checkpoint |
| `register_model.py` | Validate and promote a checkpoint into the trusted registry; with `--cv-run` and `--refit-run` it writes the validated model card; `--dry-run` runs every check and prints the card without writing anything |
| `benchmarks/` | Feature-extraction and viewer-responsiveness measurements, the Phase 8 multi-encoder benchmark (`benchmark_feature_extraction.py --multi` / `--auto-select 40x`; commands in `docs/DEV_GUIDE.md` section Benchmarks) and the RUN-01 live check (`gpu_lease_live_check.py`) |
| `benchmarks/*.json` | Spike results (`spike-result/1.0`) and the real 10-slide preparation measurement (`tcga_resnet_pilot.json`, `bench-tcga-prepare/1.0`, role labels `pilot_01` to `pilot_10` only), guarded by `tests/test_benchmark_json_hygiene.py` (no paths, IDs or host details) |
| `spikes/` | Phase 4 feasibility spikes and the torch-free `spikelib.py` (see `spikes/README.md`) |
| `runs/` | Run outputs (git-ignored) |

## Steps to complete real-data validation

**For the TCGA-NSCLC cohort, steps 1 to 4 are generated, not written by hand.** Run the cohort steps of
[`docs/dataset-tcga-nsclc.md`](../docs/dataset-tcga-nsclc.md) (freeze, probe, draw, download, QC, replacements,
finalize). They produce the label CSV under `data/raw/tcga_nsclc/labels/` and the task config
`configs/tcga_nsclc_luad_lusc.yaml` with the exact acknowledgement; then follow the
[TCGA-NSCLC V0 runbook](#tcga-nsclc-v0-runbook-phase-7) below instead of steps 5 to 8.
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

## TCGA-NSCLC V0 runbook (Phase 7)

The V0 baseline is ABMIL on `resnet50_trunc_imagenet` features (an ImageNet engineering encoder, not a pathology
foundation model) for LUAD vs LUSC on the TCGA-NSCLC cohort. The steps below run in this order; each one
needs the output of the one before it. Set the shell variables once and run every command **from the repository
root**:

```bash
REPO="$(git rev-parse --show-toplevel)"; PY="$REPO/src/backend/.venv/bin/python"; cd "$REPO"
```

Ground rules:

- **Main checkout only.** The real data under `data/` is git-ignored and therefore absent from a worktree.
- **One GPU job at a time.** Every GPU step holds the machine-wide lease (`gpu_busy` is exit 5, never a CPU
  fallback). Run no test suite, build or other GPU consumer while a GPU step is running.
- **Paths.** Every CLI takes its directories from `WSI_*` (absolute only) or the repository root
  (`python -m wsi_ai.runtime.paths --json` prints them); the working directory never matters, and a relative
  command-line argument resolves against the repository root.
- **Exit codes** are the one shared table in [`docs/DEV_GUIDE.md`](../docs/DEV_GUIDE.md) (0 to 8). Stdout carries
  counts, `slide_id` and `patient_key` only, never a barcode, a GDC id or a slide file name.
- **Held-out test set: locked.** No script in this runbook reads, trains on or evaluates the 30 test-institution
  slides. **There are no predictions on test-institution slides until Phase 16 (D-04, D-36).** The app check at the
  end uses the first development slide of the pinned registry.
- **Honest labels.** A cross-validation number is a "model-selection estimate (site-preserved 5x3 CV on the
  development set)". It is not a test result and not a statement about diagnosis.

**A. Prepare the features** (`prepare_features.py`; flags shared by all three runs: `--target-mpp 0.5
--mpp-tolerance 0.05 --output-size 256 --min-patches 50 --device cuda`; the report must stay inside
`experiments/runs/`):

```bash
# 1. Read-only preflight: task config, label sha, QC status, slides present, weights, patch definition, GPU lock
"$PY" experiments/prepare_features.py --task-config experiments/configs/tcga_nsclc_luad_lusc.yaml \
  --target-mpp 0.5 --mpp-tolerance 0.05 --output-size 256 --min-patches 50 --partition all --device cuda --preflight

# 2. Pilot: 5 + 5 development slides, class balanced and spread over magnifications, compressions and sites;
#    writes the committed role-labelled measurement JSON (pilot_01 to pilot_10, no slide ids)
"$PY" experiments/prepare_features.py --task-config experiments/configs/tcga_nsclc_luad_lusc.yaml \
  --target-mpp 0.5 --mpp-tolerance 0.05 --output-size 256 --min-patches 50 --device cuda --pilot 10 \
  --num-workers 2 --batch-size 32 --precision auto \
  --report experiments/runs/tcga_nsclc_prepare_resnet_pilot_v1/prepare_report.json \
  --benchmark-out experiments/benchmarks/tcga_resnet_pilot.json

# 3. Worker trial, only when the pilot says worker_trial_recommended (median read-wait share above 0.10):
#    the two slowest pilot slides again with 4 workers in an EMPTY processed dir. Do NOT pass --report, --pilot,
#    --slide-ids or --limit (exit 2). It rewrites the pilot benchmark with the adopted worker count. Delete the
#    trial directory afterwards.
"$PY" experiments/prepare_features.py --task-config experiments/configs/tcga_nsclc_luad_lusc.yaml \
  --target-mpp 0.5 --mpp-tolerance 0.05 --output-size 256 --min-patches 50 --device cuda \
  --num-workers 4 --batch-size 32 --precision auto --processed-dir data/cache/pilot_workers_trial \
  --worker-trial-of experiments/runs/tcga_nsclc_prepare_resnet_pilot_v1/prepare_report.json \
  --benchmark-out experiments/benchmarks/tcga_resnet_pilot.json
rm -r data/cache/pilot_workers_trial

# 4. Full cohort (150 slides, one lease): --num-workers is the adopted value from step 3 (else 2)
"$PY" experiments/prepare_features.py --task-config experiments/configs/tcga_nsclc_luad_lusc.yaml \
  --target-mpp 0.5 --mpp-tolerance 0.05 --output-size 256 --min-patches 50 --partition all --device cuda \
  --num-workers 4 --report experiments/runs/tcga_nsclc_prepare_resnet_v1/prepare_report.json \
  --extractions-out data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json
```

The full run exits 0 only when every slide is ok; only then is `cohort_extractions_v1.json` (the per-slide
extraction pins, git-ignored under the splits directory) written. Exit 1 means at least one slide failed: the
report lists a failure code per slide (`slide_unreadable`, `no_mpp`, `mpp_out_of_tolerance`, `too_few_patches`,
`candidate_cap_reached`, `slide_missing`, `slide_id_mismatch`, `cuda_out_of_memory`, `feature_cache_error`,
`manifest_error`, `internal_error`). Slide-property failures go back to the cohort with `qc_slides.py add-failure`
(runbook: `docs/dataset-tcga-nsclc.md`), engineering failures are fixed and rerun; never edit
`manual_review.csv`. The output of an identical rerun is idempotent (existing caches are reused).

**B. Pre-register the protocol (user commits, one-way).** Three commits are made by the user (or by the executor
after an explicit approval); the CV run refuses a real cohort unless these files are tracked and git-clean:

```bash
# 5. Freeze the protocol in place (v1). Refuses anything that is not the shipped template. Review the diff, commit.
"$PY" -c 'from wsi_ai.evaluation.protocol import write_frozen_v1; from wsi_ai.tasks.task_config import load_task_config; print(write_frozen_v1("experiments/configs/eval_protocol.yaml", task=load_task_config("experiments/configs/tcga_nsclc_luad_lusc.yaml"), training_defaults_path="experiments/configs/train_paper_defaults.yaml"))'
git add experiments/configs/eval_protocol.yaml && git commit -m "pre-register(07): freeze eval_protocol v1"     # commit 1

# 6. Freeze the split ONCE (refuses to overwrite: exit 3), then byte-verify it
"$PY" experiments/freeze_cv_split.py --task-config experiments/configs/tcga_nsclc_luad_lusc.yaml \
  --protocol experiments/configs/eval_protocol.yaml \
  --extractions data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json \
  --out data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json
"$PY" experiments/freeze_cv_split.py --task-config experiments/configs/tcga_nsclc_luad_lusc.yaml \
  --protocol experiments/configs/eval_protocol.yaml \
  --extractions data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json \
  --out data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json --verify

# 7. Pin the split file sha (first 64 hex of data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json.sha256) as
#    cv.split_sha256 in experiments/configs/tcga_nsclc_v0_cv.yaml (only that value changes), then commit.
git add experiments/configs/tcga_nsclc_v0_cv.yaml && git commit -m "pre-register(07): pin cv_split_v1 sha in the V0 config"   # commit 2

# 8. Checks (read-only, no CUDA): every line must PASS; test_lock prints access_count=0
"$PY" experiments/run_cv.py --config experiments/configs/tcga_nsclc_v0_cv.yaml --check-protocol
"$PY" experiments/run_cv.py --config experiments/configs/tcga_nsclc_v0_cv.yaml --preflight --pilot-g
```

The split file is `cv-split/1.0`: the 120 development slides in 15 outer folds (5 folds x 3 repeats; repeat 0 from
the CSV `fold` column, repeats 1 and 2 generated with seeds 1338 and 1339), inner early-stopping splits, one refit
split, the 30 test-institution slides, and one pinned extraction per slide. The held-out lock is keyed by the
content hash of the test slide ids, not by the split file.

**C. Pilot G and amendment v2 (the learning rate).**

```bash
# 9. Pilot G: V0 x lr grid {1e-4, 5e-4} x repeat 0 x every fold, in one GPU session (10 fits). The CLI prints the
#    run id (run_id) on stdout; the run kind is pilot_g_v0, never a performance estimate.
"$PY" experiments/run_cv.py --config experiments/configs/tcga_nsclc_v0_cv.yaml --pilot-g

# 10. Record the pre-registered choice as protocol v2 plus the derived shared-hparams file. It prints
#     check_amendment == [] and both shas. Review, then commit BOTH files together.
"$PY" experiments/run_cv.py --config experiments/configs/tcga_nsclc_v0_cv.yaml --record-pilot-g experiments/runs/<pilot run id>
git add experiments/configs/eval_protocol.yaml experiments/configs/tcga_nsclc_shared_hparams.yaml \
  && git commit -m "pre-register(07): amendment v2 - pilot-G learning rate + shared hparams"   # commit 3
```

The learning rate is chosen only by the pre-registered rule (`protocol.select_learning_rate`: highest mean fold
ROC-AUC, a tie within 0.005 goes to the lower rate). The CV score of V0 is then slightly optimistic because the
rate was chosen on repeat 0 of the same development folds; `REPORT.md` of a v2 run says so.

**D. Cross-validation, analysis, refit, registration.**

```bash
# 11. CV mode preflight, then the run (15 units in one GPU session; a complete run calls analyze_cv in process).
"$PY" experiments/run_cv.py --config experiments/configs/tcga_nsclc_v0_cv.yaml --preflight
"$PY" experiments/run_cv.py --config experiments/configs/tcga_nsclc_v0_cv.yaml
#     An interrupted run continues with: ... --resume experiments/runs/<cv run id>

# 12. Analysis (idempotent, CPU only; rerun after a failed analysis or to change nothing but the report)
"$PY" experiments/analyze_cv.py --run experiments/runs/<cv run id> --qc-csv data/raw/tcga_nsclc/qc/slides_qc.csv

# 13. Record the refit rule as protocol v3 (reads the complete CV run; prints the E preview, the chain check and
#     the sha of the v3 file). Review the v2 -> v3 diff, then make ONE user commit of the protocol together with the
#     ADR-38 entry of docs/DECISIONS.md, before any refit.
"$PY" experiments/run_cv.py --config experiments/configs/tcga_nsclc_v0_cv.yaml --record-refit-rule experiments/runs/<cv run id>
git add experiments/configs/eval_protocol.yaml docs/DECISIONS.md \
  && git commit -m "pre-register(07): amendment v3 - fixed-epoch refit rule and chance-level guard (ADR-38)"

# 14. Refit on the whole development set with the CV temperature (calibrated checkpoint contract 1.1). A protocol
#     without the v3 rule is refused (exit 2). The refit trains E epochs (the lower median of this variant's CV-unit
#     best epochs) at the constant shared learning rate, with no early stopping, and keeps the FINAL weights; the
#     chance-level guard then judges those final weights. Exit 9 (stderr JSON refit_uninformative) is a DESIGNED
#     STOP: the run directory is kept as evidence (manifest status refused_uninformative), nothing is registered,
#     and no new rule is tried without protocol v4.
"$PY" experiments/refit_model.py --config experiments/configs/tcga_nsclc_v0_cv.yaml --cv-run experiments/runs/<cv run id>

# 15. Dry run of the registration: runs every check (guard verdict recomputed, protocol v3 rule, zero held-out
#     accesses, converged temperature), builds the card and prints it as JSON. It writes nothing. Read the card.
"$PY" experiments/register_model.py --dry-run \
  --checkpoint experiments/runs/<refit run id>/checkpoint/tcga_nsclc_v0_abmil_resnet50trunc_v1 \
  --cv-run experiments/runs/<cv run id> --refit-run experiments/runs/<refit run id>

# 16. Register with the model card bound to the weights sha (one-way: a registered model is never overwritten). A CV
#     mean ROC-AUC above 0.95 exits 8 until a written shortcut review is passed with --shortcut-review-note "<text>".
"$PY" experiments/register_model.py \
  --checkpoint experiments/runs/<refit run id>/checkpoint/tcga_nsclc_v0_abmil_resnet50trunc_v1 \
  --cv-run experiments/runs/<cv run id> --refit-run experiments/runs/<refit run id>

# 17. Real-data check of the app path: the first development slide, cached features, the registered model
cd src/backend && "$PY" -m pytest tests/test_phase7_real_tcga.py -rs
```

What a completed CV run contains (all git-ignored under `experiments/runs/<cv run id>/`): per-unit reports,
checkpoints and out-of-fold rows (`patient_key` only), `cv/summary.json` (mean, SD and the corrected repeated-CV 95 %
interval per metric, pooled out-of-fold values with a patient-cluster bootstrap), `cv/reproducibility.json` (repeat 0
against the pilot's chosen-rate arm), `calibration/` (the pooled temperature, cross-fitted reliability),
`bias/` (site and scanner probes, confounder-only baselines, strata), `REPORT.md` and `run_manifest.json` (kind
`cv_v0`). The run directory is scanned at the end: a test-slide id or a barcode anywhere in it is exit 4.
Registration refuses (exit 7, every problem listed, nothing written) fold checkpoints, a checkpoint that was not refitted
from this CV run, a refit without a passing guard verdict that its own `report.json` metrics reproduce (a real cohort
also needs the canonical v3 guard thresholds), a refit made before protocol v3, a run that recorded a held-out test
access, and a temperature at its fitting bound.

After registering, restart the backend so its registry lists the model; `GET /api/models` then shows the model card
summary (honesty level, CV estimate, "Held-out test: not yet evaluated").

## Phase 8 multi-encoder features

Phase 8 caches two more frozen encoders, ConvNeXtV2-T (`convnextv2_tiny_in22k_imagenet`, CC-BY-NC-4.0) and Swin-T
(`swin_tiny_in22k_imagenet`, MIT), next to ResNet-50 (`resnet50_trunc_imagenet`) for every cohort slide, on the same pinned
Phase 7 patch grid. Each slide is read once for all encoders; the ResNet-50 caches are reused unchanged (cache hits), so only
the two new encoders are computed. The result is evidence about coverage and speed, never about classification: no feature is
evaluated here. The decision is ADR-39 in `docs/DECISIONS.md`; the measurements are in `docs/phase8-report.md`.

Same ground rules as the V0 runbook above (main checkout only, one GPU job at a time, `WSI_*` paths absolute, relative
command-line paths resolve against the repository root), plus these preconditions: the three encoders are `available`
(`python -m wsi_ai.features.weights status --dest data/models/encoders`, the ConvNeXtV2-T licence acceptance recorded; see
`docs/DEV_GUIDE.md`), `cohort_extractions_v1.json` and `cv_split_v1.json` exist with matching `.sha256` sidecars, the TCGA 40x
benchmark has been run (it fixes `--num-workers`, see `docs/DEV_GUIDE.md` section Benchmarks), the laptop is on AC power in the
`performance` profile, and at least 20 GB of disk is free under the processed directory (the default of `--min-free-gb`;
about 9.8 GB were written for the 150-slide cohort).

```bash
REPO="$(git rev-parse --show-toplevel)"; PY="$REPO/src/backend/.venv/bin/python"; cd "$REPO"

# 5a. Extract the two new encoders for the whole cohort under one GPU lease (ResNet-50 is a cache hit).
#     --num-workers is the value the benchmark's worker rule chose (4 for the real cohort, else 2). The patch flags must
#     repeat the Phase 7 values exactly: a difference exits 3 (extractions_drift) before any slide is read.
"$PY" experiments/prepare_features.py --task-config experiments/configs/tcga_nsclc_luad_lusc.yaml \
  --data-dir data/raw --processed-dir data/processed --weights-dir data/models/encoders \
  --encoder-id resnet50_trunc_imagenet --encoder-id convnextv2_tiny_in22k_imagenet --encoder-id swin_tiny_in22k_imagenet \
  --target-mpp 0.5 --mpp-tolerance 0.05 --output-size 256 --min-tissue-fraction 0.1 --max-patches 100000 --min-patches 50 \
  --partition all --extractions-in data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json \
  --split-file data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json \
  --device cuda --precision auto --batch-size 32 --num-workers 4 --gpu-lease on \
  --report experiments/runs/features_tcga_nsclc_v1/prepare_report.json

# 5b. Verify N/N coverage: a separate command (no lease, no device, no torch). It writes the cohort registry and failures.json.
"$PY" experiments/prepare_features.py --task-config experiments/configs/tcga_nsclc_luad_lusc.yaml \
  --data-dir data/raw --processed-dir data/processed --weights-dir data/models/encoders \
  --encoder-id resnet50_trunc_imagenet --encoder-id convnextv2_tiny_in22k_imagenet --encoder-id swin_tiny_in22k_imagenet \
  --partition all --extractions-in data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json \
  --split-file data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json \
  --verify-only --features-out data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json \
  --report experiments/runs/features_tcga_nsclc_v1/verify_report.json
```

A smoke run first is cheap: command 5a with `--limit 2` and a throw-away `--report` directory, then 5b against a throw-away
`--features-out`; 5b is expected to exit 6 with exactly the two smoke slides ok and the rest missing. To resume an
interrupted or partly failed 5a, rerun the identical command: encoders whose cache already exists are skipped.

**New and extended flags** (`prepare_features.py`):

| Flag | Meaning |
|------|---------|
| `--encoder-id ID` | Repeatable. Every encoder is loaded once inside the single GPU session and each slide is read once for all of them. The default is `resnet50_trunc_imagenet`; the first one given is part 0 of the report rows. A duplicate or unknown id exits 2 |
| `--extractions-in PATH` | The Phase 7 `cohort_extractions_v1.json`: extract on its pinned grid, read-only (a manifest directory is never written). A sidecar or schema mismatch exits 3; it cannot be combined with `--extractions-out`, `--pilot`, `--worker-trial-of` or `--benchmark-out` |
| `--split-file PATH` | The frozen `cv_split_v1.json`: verified against its sidecar and the dataset, and its sha256 recorded |
| `--verify-only` | Separate, torch-free coverage check of `--extractions-in` against the caches. Needs `--features-out` and `--extractions-in`; takes no lease (`--gpu-lease on` exits 2), and needs no patch flags, `--device` or `--num-workers`; it refuses `--pilot`, `--worker-trial-of`, `--benchmark-out` and `--extractions-out` (exit 2). Exit 0 only when every slide has every encoder, aligned; otherwise exit 6 |
| `--features-out PATH` | With `--verify-only` only (otherwise exit 2): write `cohort_features_v1.json` (`cohort-features/1.0`) and its `.sha256` sidecar, even when coverage is incomplete. `failures.json` is written next to `--report` (or next to `--features-out`) and is empty when coverage is complete |
| `--min-free-gb N` | Refuse to start (exit 2) when less than N GB is free under the processed directory; default 20. It applies to every non-preflight, non-verify run, including Phase 7 style runs |

`--extractions-out` (Phase 7) still pins one feature id per slide, so it accepts a single `--encoder-id` only.

**Benchmark flags** (`benchmarks/benchmark_feature_extraction.py`; full commands, the lock rule, the headroom and the memory
fields are in `docs/DEV_GUIDE.md` section Benchmarks): `--multi` (read-once multi-encoder benchmark of one explicit
`--slide` + `--manifest`), `--auto-select 40x` (implies `--multi`; picks a development 40x JPEG slide and the required
strict 40x J2K slide; needs `--task-config`, `--extractions-in`, `--split-file`, `--qc-csv`), `--manifests-root` and
`--data-dir` (read-only roots for `--auto-select`; defaults from `wsi_ai.runtime.paths`), `--encoder-id` (repeatable),
`--num-workers-list` (`2,4` for `--auto-select`), `--thermal-minutes` / `--thermal-interval-s`, `--precision-rows`,
`--batch-sizes`, `--read-workers`, `--expect-feature-id ENC=<id>`, `--compare-cache DIR`.

**Outputs.**

| Output | Where | Committed? |
|--------|-------|------------|
| Feature caches of the new encoders | the processed directory (`data/processed`) | no (git-ignored) |
| Prepare report, verify report, `failures.json` | `experiments/runs/features_tcga_nsclc_v1/` | no (git-ignored; slide ids only inside) |
| `cohort_features_v1.json` + `.sha256` | `data/splits/tcga_nsclc_luad_lusc/` | no (git-ignored; the Phase 9 pairing input) |
| Benchmark id sidecars | `experiments/runs/phase8_benchmarks/phase8_bench_ids_<role>.json` | no (git-ignored) |
| `phase8_multi_encoder_cmu1.json`, `phase8_multi_encoder_tcga40x.json` | `experiments/benchmarks/` | yes (role labels and aggregates only; guarded by `tests/test_benchmark_json_hygiene.py`) |

**Closure rule.** The cohort run is complete only when command 5b exits 0: `cohort_features_v1.json` reports
`n_ok == n_slides` (N of N, development and test slides) and `failures.json` is an empty list. Failures during the run
(`gpu_busy`, a transient out-of-memory, low disk) are resolved by rerunning and are listed with their resolution in
`docs/phase8-report.md`; a failure that survives reruns keeps the cohort run blocked and goes to the user (the cohort is never
skipped silently). Test-institution features are extracted label-free: nothing is trained, evaluated or predicted on them.

**Exit codes for the Phase 8 additions** (the one shared table in `docs/DEV_GUIDE.md`):

| Code | `prepare_features.py` | `benchmark_feature_extraction.py` |
|------|-----------------------|-----------------------------------|
| 0 | ok (`--verify-only`: N of N) | ok |
| 1 | at least one slide failed (rows carry an `error_code`, for example `manifest_missing`, `manifest_mismatch`, `cuda_out_of_memory`); a rerun resumes | not used |
| 2 | usage, configuration or missing precondition (duplicate `--encoder-id`, `--gpu-lease off` without `--device cpu`, `--gpu-lease on` with `--verify-only`, `--verify-only` without `--features-out`, free disk below `--min-free-gb`, an absent registry, split or QC file, a relative `WSI_*` value) | usage, configuration or precondition, no development candidate (BLOCKED), a refused synthetic measurement, `--device auto` resolving to the CPU |
| 3 | integrity: an `--extractions-in` or `--split-file` sidecar or schema mismatch, `extractions_drift`, an identifier or privacy finding in a Phase 8 output (nothing written) | integrity: sidecar or manifest mismatch, `feature_id_mismatch`, a privacy finding (nothing written) |
| 4 | **Phase 7's existing identifier-leak paths keep exit 4 unchanged** (`run_dir_scan`, `benchmark_leak`, `report_leak`, `extractions_leak`); no Phase 8 addition uses 4 | never |
| 5 | `gpu_busy`: lease timeout, Ollama unload failure or too little free VRAM; no encoder loaded, no CPU fallback | `gpu_busy`, same rule |
| 6 | missing or misaligned features: `--verify-only` with `n_ok < n_slides` (the registry is still written) | missing features: the registry row's manifest directory or ResNet-50 cache is absent |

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
| 1 | training diverged (non-finite probabilities; stderr JSON `training_diverged` with the stage) |
| 2 | usage or config (undocumented `label_source`, run dir outside the runs directory, `--new-test-access` without `--reason`, ...) |
| 3 | integrity (the run directory already exists, mixed encoder identities) |
| 4 | held-out test access refused (a cohort dataset with a test split is refused by default; use `run_cv.py`, D-03(d)) |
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
