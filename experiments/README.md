# Experiments — feature preparation, MIL training, evaluation

All scripts import the shared `wsi_ai` package (installed in the backend venv
with `pip install -e "src/ai[ml,dev]"`). There is no duplicated preprocessing,
encoder, or model code here.

> **Status.** The Phase 3 engineering pipeline and the Phase 7 baseline machinery (batch preparation, frozen
> site-preserved 5x3 cross-validation, pilot G, refit, registration with a model card) are implemented and tested on
> clearly synthetic fixtures (`tests/`), which proves the software works but says nothing about classification
> performance. The real cohort is TCGA-NSCLC (LUAD vs LUSC, 150 patients, downloaded and QC-complete, see
> [`docs/dataset-tcga-nsclc.md`](../docs/dataset-tcga-nsclc.md)). The real V0 cross-validation, the refit and the
> registration are run by the "TCGA-NSCLC V0 runbook" below. The Phase 9 Table-5 ablation of the dual-path fusion model
> (`run_ablation.py`, `stats_compare.py`) is likewise implemented and tested on synthetic fixtures; its real sequence is the
> "Phase 9 Table-5 ablation" runbook below, which describes a pre-registered design and contains no result. A
> cross-validation figure is a model-selection estimate on the development set, never a test result: the held-out test set
> stays locked until the single unlock of Phase 16, whose written procedure is the "Phase 16 held-out evaluation"
> section below (code implemented and tested on synthetic fixtures; no real held-out result exists yet).

> **v1 clean setup.** The manual path from a fresh checkout to a running demo (`scripts/bootstrap.sh`, then the runtime
> doctor, then `scripts/run_demo.sh`) is section 14 of [`docs/DEV_GUIDE.md`](../docs/DEV_GUIDE.md#14-clean-setup-manual).
> The scripted clean-checkout reproduction is deferred (2026-10-28) and does not exist in v1. Run the commands below from
> the repository root with the shared backend venv, as the runbooks say.

## Layout

| Path | Purpose |
|------|---------|
| `configs/task_template.yaml` | Template task contract (placeholders only) |
| `configs/train_abmil.yaml` | ABMIL training configuration (documents every optional key) |
| `configs/train_paper_defaults.yaml` | Paper-default training recipe merged by `training_defaults` |
| `configs/eval_protocol.yaml` | Pre-registered evaluation protocol, frozen (`status: frozen`): v1 in Phase 7, v2 recorded the pilot-G learning rate, v3 the refit rule and chance-level guard (ADR-38); any further change needs `protocol_version` 4 and a DECISIONS entry; hashed into every run manifest |
| `configs/tcga_nsclc_v0_cv.yaml` | V0 cross-validation config (the split file and its sha pin, the training recipe; no learning rate) |
| `configs/tcga_nsclc_shared_hparams.yaml` | Written by `run_cv.py --record-pilot-g`: the shared learning rate derived from protocol v2 |
| `configs/ablation_table5.yaml` | Phase 9 ablation config (`ablation-config/1.0`): the sha pins of the protocol, shared hparams and splits, the variant table V0 to V6 (V6 disabled), the patient-split slot, the reference V0 run and the budget; tracked, and committed and clean before any trained run |
| `datasets/tcga_nsclc/` | TCGA-NSCLC cohort CLIs: `build_selection.py` (freeze, frame, draw, verify), `probe_headers.py`, `download.py` (fetch, status, prune), `qc_slides.py` (run, add-failure, finalize); runbook: [`docs/dataset-tcga-nsclc.md`](../docs/dataset-tcga-nsclc.md) |
| `prepare_features.py` | Batch preparation (Phase 7): Phase 2 manifests + Phase 3 feature caches for every labeled slide, a coded report row per slide, `--preflight`, `--pilot`, `--worker-trial-of`, `--extractions-out`; Phase 8 adds repeatable `--encoder-id`, `--extractions-in`, `--split-file`, `--verify-only` / `--features-out`, `--min-free-gb` (see [Phase 8 multi-encoder features](#phase-8-multi-encoder-features)) |
| `freeze_cv_split.py` | Freeze the site-preserved 5x3 CV split once (`cv_split_v1.json`), `--verify` byte comparison; Phase 9: `--grouping patient --purpose sensitivity --primary-split` freezes the patient-grouped sensitivity split (`cv_split_patient_v1.json`) |
| `run_cv.py` | V0 cross-validation, pilot G (`--pilot-g`, `--record-pilot-g`), the protocol v3 refit rule (`--record-refit-rule`), `--preflight`, `--check-protocol`, `--resume` |
| `analyze_cv.py` | Idempotent CPU-only analysis of a completed CV run (summary, calibration, bias files, `REPORT.md`) |
| `refit_model.py` | Refit V0 on the whole development set under the protocol v3 rule (fixed E epochs, final weights, chance-level guard; exit 9 when the guard refuses) and write the calibrated checkpoint; Phase 16: optional `--seed SEED` changes only the refit's init and subsampling seed (default: the split's refit seed, today's behaviour); the held-out `seed-refits` stage is its caller |
| `train_mil.py` | Leakage-free split, training (val selection), held-out test evaluation, checkpoint |
| `register_model.py` | Validate and promote a checkpoint into the trusted registry; with `--cv-run` and `--refit-run` it writes the validated model card; `--dry-run` runs every check and prints the card without writing anything; Phase 9: `--ablation-run` and `--deployed` write the `model-card/1.1` ablation and deployment blocks |
| `run_ablation.py` | Phase 9 Table-5 ablation: `--preflight`, `--dry-run`, `--estimate`, `--stage cv`, `analyze`, `sensitivity`, `refit`, `freeze` (`--stage all` is preflight only), `--resume`; see [Phase 9 Table-5 ablation](#phase-9-table-5-ablation) |
| `stats_compare.py` | Phase 9: aggregates an analysed ablation run into `stats/comparisons.json` and `stats/table5.json`, `--render-report` writes `REPORT.md` from the JSON only, `--allow-partial` |
| `configs/heldout_eval.yaml` | Phase 16 frozen held-out evaluation plan (`kind: vision_heldout`): the pins (protocol, split, test-set key, Phase 9 frozen set), members, metrics, attention checks; must be tracked and clean in git (exit 3 `plan_uncommitted`), its sha256 enters every held-out run |
| `configs/paper_reference_values.yaml` | Phase 16: the paper's Tables 3, 4, 5 and per-class AUC/AUPRC, every entry with its page and `comparable: false` (public values only) |
| `evaluate_test.py` | Phase 16 held-out evaluation: `--stage preflight`, `seed-refits`, `freeze`, `run` (the single unlock), `attention`; reruns and a reasoned new access; see [Phase 16 held-out evaluation](#phase-16-held-out-evaluation) |
| `heldout_report.py` | Phase 16: renders a held-out run's JSON into `REPORT.md` (14 sections) and, with `--publish`, the aggregates-only `docs/vision-heldout-report.md`; torch-free |
| `update_model_card.py` | Phase 16: the only writer of held-out numbers into a registered `model_card.json` (`model-card/1.2`), bound to the evaluated weights; torch-free |
| `eval_rag.py` | Phase 17 RAG and safety evaluation CLI (`init`, `preflight`, `retrieve`, `pool`, `annotate`, `score-retrieval`, `tune`, `freeze`, `generate`, `judge`, `nli`, `agreement`, `score-generation`, `safety`, `score-safety`, `audit`, `kg-sample`, `score-kg`, `report`); dev-only in v1, see [Phase 17](#phase-17-rag-safety-and-systems-evaluation-dev-only-in-v1) |
| `configs/eval_protocol_rag.yaml` | Phase 17 pre-registered RAG protocol (sha256 `8d4122c9...`, never edited after commit) with `eval_protocol_rag.frozen.json` (retrieval and joint freeze) and `eval_rag_v1.yaml` (run config) |
| `verify_inference.py` | Phase 9: re-reads one stored inference (`result.json` 1.1.0 and `attention.h5` 1.1) and prints a verification report; exit 0 ok, 1 failed or not found, 2 invalid id or path |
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

## Phase 9 Table-5 ablation

Phase 9 compares six variants of the dual-path fusion model on the frozen site-preserved cross-validation split: V0 (ABMIL on
ResNet-50 features, the Phase 7 baseline), V1 (ConvNeXtV2-T only), V2 (Swin-T only), V3 (both, concatenation), V4 (both, channel
attention) and V5 (both, residual MLP, a parameter-matched control). The model is ADR-41, the protocol ADR-42, the stored
inference artifacts ADR-40; the model and the artifact tables are in `docs/ARCHITECTURE.md`. The encoders are ImageNet-pretrained,
not pathology foundation models, and the ConvNeXtV2 weights are CC-BY-NC-4.0: non-commercial use only, which propagates to V1, V3, V4
and V5.

This section is a runbook for a **pre-registered design**: the variants, the folds, the learning rate, the hypotheses, the
statistics, the wording and the deployed variant (V4, named in the frozen protocol before any variant was trained) are fixed in
`configs/eval_protocol.yaml` and `configs/ablation_table5.yaml`. It states no outcome. What a real run finds lives in that run's
`REPORT.md`, and it is a model-selection estimate on the development set (site-preserved 5x3 CV), never a test result, and never
a statement about which variant is better beyond the small-sample wording the report generates.

Ground rules (same as the V0 runbook, plus these):

- **Main checkout only for every real stage.** The data under `data/` is git-ignored and absent from a worktree. A trained
  preflight also requires `eval_protocol.yaml`, `tcga_nsclc_shared_hparams.yaml` and `ablation_table5.yaml` to be tracked and clean
  (exit 2 `protocol_uncommitted` otherwise; there is no bypass flag). Synthetic fixture runs skip that check and record
  `skipped_synthetic`.
- **One GPU job at a time.** `--estimate` and every `--stage` invocation take the machine-wide lease once and hold it for the
  whole invocation (`gpu_busy` is exit 5, never a CPU fallback). Run no test suite, build or other GPU consumer meanwhile.
- **Held-out test set: locked.** No stage reads, trains on or evaluates the 30 test-institution slides. Every stage reads the lock
  count under its content key (`test_set_sha256`) before and after and refuses a non-zero count (exit 4); a lock file named after
  the split-file sha is the legacy key and exits 3. A run directory is scanned at the end for test ids, barcodes and GDC ids.
- **Development-slide rule.** Every check in the app (prediction, `verify_inference.py`, the real V4 test) uses a **development**
  slide, never a test-institution slide; CMU-1 is optional and only for mechanics. There are no predictions on test-institution
  slides until Phase 16.
- **Honest labels.** Real runs record `TRAINED-ON-REAL` and the label "model-selection estimate (site-preserved 5x3 CV on the
  development set)". Synthetic runs record `SYNTHETIC-TESTED`; their report starts with a banner saying so, carries no paper
  comparison and is never called an estimate.
- **Order matters.** Fill the patient split's sha into `ablation_table5.yaml` and commit it **before** the preflight, so the config
  sha, the run id and `--resume` never change afterwards. Device and budget reductions are run-level overrides recorded in the
  run manifest, never config edits.

Preconditions: Phase 8 coverage is N of N on the development set (`cohort_features_v1.json`), the three encoders are `available`
with the ConvNeXtV2 licence accepted (`python -m wsi_ai.features.weights status --dest data/models/encoders`), protocol v3 is
frozen and committed, the Phase 7 V0 is registered, and `INFERENCE_PIPELINE_VERSION` is `1.1.0` (required by `--stage refit` and
`--stage freeze`).

```bash
REPO="$(git rev-parse --show-toplevel)"; PY="$REPO/src/backend/.venv/bin/python"; cd "$REPO"
RUN="<run id printed by --estimate>"   # a direct child of experiments/runs/

# 0. The held-out lock count must read 0 (read-only); repeat it after the last stage.
"$PY" -m wsi_ai.evaluation.test_lock status --cv-split data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json

# 1. Freeze the patient-grouped sensitivity split (same data, same held-out set), then verify the bytes (exit 0).
"$PY" experiments/freeze_cv_split.py --task-config experiments/configs/tcga_nsclc_luad_lusc.yaml \
  --protocol experiments/configs/eval_protocol.yaml \
  --extractions data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json \
  --grouping patient --purpose sensitivity \
  --primary-split data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json \
  --out data/splits/tcga_nsclc_luad_lusc/cv_split_patient_v1.json
"$PY" experiments/freeze_cv_split.py --task-config experiments/configs/tcga_nsclc_luad_lusc.yaml \
  --protocol experiments/configs/eval_protocol.yaml \
  --extractions data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json \
  --grouping patient --purpose sensitivity \
  --primary-split data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json \
  --out data/splits/tcga_nsclc_luad_lusc/cv_split_patient_v1.json --verify
#    then put the sha256 from cv_split_patient_v1.json.sha256 into sensitivity.patient_grouped.split_sha256 of
#    experiments/configs/ablation_table5.yaml and COMMIT the file

# 2. Preflight (D-02 items a to j; prints one JSON checklist, never trains), then the unit plan without training.
"$PY" experiments/run_ablation.py --config experiments/configs/ablation_table5.yaml --preflight
"$PY" experiments/run_ablation.py --config experiments/configs/ablation_table5.yaml --dry-run

# 3. Estimate: decides the training device once (V4 timed on cpu and cuda), trains V4 repeat 0 fold 0 as a real kept unit and
#    projects the hours. Above budget.max_projected_hours (36) it records v0_source import and one sensitivity repeat as run-level
#    overrides; above 72 h it stops (exit 2, budget_exceeded) and asks for a decision.
"$PY" experiments/run_ablation.py --config experiments/configs/ablation_table5.yaml --estimate

# 4. The cross-validation units, resumable (repeat, fold, variant order).
"$PY" experiments/run_ablation.py --config experiments/configs/ablation_table5.yaml --stage cv --resume "experiments/runs/$RUN"

# 5. Analysis and statistics, then the descriptive patient-grouped sensitivity stage. --stage analyze already renders REPORT.md;
#    the stats_compare call re-renders it from the JSON (idempotent).
"$PY" experiments/run_ablation.py --config experiments/configs/ablation_table5.yaml --stage analyze --resume "experiments/runs/$RUN"
"$PY" experiments/stats_compare.py --run-dir "experiments/runs/$RUN" --render-report
"$PY" experiments/run_ablation.py --config experiments/configs/ablation_table5.yaml --stage sensitivity --resume "experiments/runs/$RUN"

# 6. Refit V1 to V5. Preview E per variant first (takes no lease); exit 9 is a designed stop, see below.
"$PY" experiments/run_ablation.py --config experiments/configs/ablation_table5.yaml --stage refit --dry-run --resume "experiments/runs/$RUN"
"$PY" experiments/run_ablation.py --config experiments/configs/ablation_table5.yaml --stage refit --resume "experiments/runs/$RUN"

# 7. Register each refit (user-approved, one-way). V4 only gets --deployed; V1 to V3 and V5 become ablation members.
#    The registered ids are in the table below; --dry-run on any of them prints the exact card and writes nothing.
declare -A ID=(
  [V1]=tcga_nsclc_v1_dual_path_abmil_convnextv2t_v1
  [V2]=tcga_nsclc_v2_dual_path_abmil_swint_v1
  [V3]=tcga_nsclc_v3_dual_path_abmil_convnextv2t_swint_v1
  [V4]=tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1
  [V5]=tcga_nsclc_v5_dual_path_abmil_convnextv2t_swint_v1
)
for V in V1 V2 V3 V4 V5; do
  EXTRA=(); [ "$V" = V4 ] && EXTRA=(--deployed)
  "$PY" experiments/register_model.py --checkpoint "experiments/runs/$RUN/refit/$V/checkpoint/${ID[$V]}" \
    --models-dir data/models/checkpoints --cv-run "experiments/runs/$RUN/variants/$V" \
    --refit-run "experiments/runs/$RUN/refit/$V" --ablation-run "experiments/runs/$RUN" "${EXTRA[@]}"
done

# 8. Freeze the refit set of registered checkpoints (the Phase 16 input); only after step 7.
"$PY" experiments/run_ablation.py --config experiments/configs/ablation_table5.yaml --stage freeze --resume "experiments/runs/$RUN"

# 9. App check on one development slide, then the skip-guarded real test (it skips until a V4 is registered).
"$PY" experiments/verify_inference.py --processed-dir data/processed --inference-id <inf id>
( cd src/backend && .venv/bin/python -m pytest tests/test_phase9_real_tcga.py -rs )
```

Restart the backend after registering so its registry lists the new models; `GET /api/models` then shows all registered members,
with `deployed` true only for the pre-registered variant.

| Variant | Registered model id | Card `deployment.status` |
|---------|---------------------|--------------------------|
| V0 | `tcga_nsclc_v0_abmil_resnet50trunc_v1` (Phase 7; never refit) | not part of this registration |
| V1 | `tcga_nsclc_v1_dual_path_abmil_convnextv2t_v1` | `ablation_member` |
| V2 | `tcga_nsclc_v2_dual_path_abmil_swint_v1` | `ablation_member` |
| V3 | `tcga_nsclc_v3_dual_path_abmil_convnextv2t_swint_v1` | `ablation_member` |
| V4 | `tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1` | `deployed` (selected by `eval_protocol.deployed_variant`) |
| V5 | `tcga_nsclc_v5_dual_path_abmil_convnextv2t_swint_v1` | `ablation_member` |

**Stages.** `--stage cv` trains every (variant, repeat, fold) unit through the one shared runner and writes `variants/<V>/`.
`--stage analyze --resume` needs a completed cv run and analyses every variant (site and scanner probes only for V0 and V4), then
writes `stats/` and `REPORT.md`. `--stage sensitivity --resume` trains V0 and V4 on the patient-grouped split and writes
`sensitivity/site_effect.json`. `--stage refit --resume` refits V1 to V5 under the protocol-v3 rule (E epochs, the lower median of
that variant's CV best epochs; the shared learning rate; the final weights; then the chance-level guard). `--stage freeze --resume`
writes `refit/frozen_set.json`. `--stage all` is preflight only: registration between refit and freeze is the user's step. The run
layout and the file schemas are in `docs/ARCHITECTURE.md`, section "Phase 9: the dual-path model and the ablation".

**`stats_compare.py`** only aggregates and delegates to `wsi_ai.evaluation.stats` and the wording module. It tests H1 (V4 against
V3), H2 (V3 against the better of V1 and V2) and H3 (V4 against V0) with the corrected repeated-CV t-test over the 15 paired units and
Holm's correction, reports V1 against V2 and V5 against V4 descriptively, and prints the paper's Welch/Holm/Cohen's d procedure
only as a separate column labelled "anti-conservative; assumptions violated; comparability only". Its wording is `better` or
`worse` only for a significant Holm-adjusted comparison whose interval excludes 0, otherwise "No detectable difference at this
sample size". It exits 2 on incomplete units unless `--allow-partial` is given.

**Exit codes** (the shared table in `docs/DEV_GUIDE.md`; stderr carries one JSON line `{error, reason, message}`):

| Code | `run_ablation.py` reasons |
|------|---------------------------|
| 0 | ok |
| 1 | a CV unit diverged (`training_diverged`; the run continues and records it) |
| 2 | `config_invalid`, `protocol_uncommitted`, `run_dir_outside_runs`, `budget_exceeded`, `encoder_unavailable`, `training_recipe_mismatch`, `incomplete_run`; a refit that would start at a temperature bound |
| 3 | `split_sha_mismatch`, `split_config_mismatch`, `test_set_sha_mismatch`, `pin_sha_mismatch`, `protocol_sha_mismatch`, `amendment_failed`, `legacy_lock_key`, `reference_run_mismatch`, `sensitivity_variants_mismatch`, `resume_mismatch`, `run_dir_exists`, `training_block_mismatch`, `frozen_set_mismatch` |
| 4 | `test_lock_count_nonzero`, a test id or identifier found in a run file, or a lock count that changed during a stage |
| 5 | `gpu_busy`: lease timeout, Ollama unload failure or too little free VRAM; no CPU fallback |
| 6 | `missing_features`, `misaligned_features` (a development slide without a cache on its pinned extraction, or parts that disagree) |
| 9 | `refit_uninformative`: the pre-registered chance-level guard refused a refit |

**Exit 9 is a designed stop, not a failure to retry.** The refused run directory stays as evidence, is never registrable, and the
stage stops before the next variant. Nothing is retried, relaxed or retuned; a rule change needs protocol v4 and its own decision
(ADR-38, ADR-42). `register_model.py` keeps its exit codes 0, 2, 3, 7 and 8; `--deployed` adds none (a variant other than the
protocol's deployed variant is 2, a protocol sha mismatch is 3). `verify_inference.py` exits 0 ok, 1 failed, not found or ambiguous,
2 invalid id or path. A gap in development features goes back to Phase 8 (re-extract on the pinned extraction); a slide is never
skipped, because skipping breaks the pairing.

Outputs of a run (all under `experiments/runs/`, git-ignored): `config.yaml`, `eval_protocol.yaml`, `run_manifest.json`,
`estimate.json`, `variants/<V>/`, `stats/`, `sensitivity/`, `refit/` (including `frozen_set.json` and its sha256 sidecar) and
`REPORT.md`; the patient split lives under `data/splits/<task_id>/` (git-ignored). Only `ablation_table5.yaml` (with the filled
patient-split sha) is committed.

## Phase 16 held-out evaluation

Phase 16 scores the registered Phase 9 members on the site-disjoint held-out test set (about 30 patients from 5 institutions)
through ONE unlock of the Phase 5 test lock. Decisions: ADR-57 (single unlock, frozen access set, idempotent lock, versioned
reruns, CPU evaluation through the app predictor) and ADR-58 (model card 1.2, descriptive-only test comparisons, T never fitted
on the test, pseudonymous patient keys); the run layout and file schemas are in `docs/ARCHITECTURE.md`, section "Phase 16:
held-out evaluation".

This section is a runbook for a **pre-registered design**. It states no outcome and no number: a real run records its own in its
run directory, and every number it produces carries the label "held-out estimate (site-disjoint test; N patients, M institutions;
test accessed K time(s))", rendered from the lock's access count. Nothing below has been run against the real test set.

**Remember: the test is spent after access 1.** The lock counts accesses; the first real `--stage run --confirm-unlock` makes access 1 and
cannot be undone. After it, nothing may be re-selected, re-tuned, re-calibrated or re-registered because of what the test showed;
see "After the unlock" below for the only two disclosed ways to run again.

Ground rules:

- **Main checkout only.** `data/` is git-ignored and absent from a worktree. Run every command from the repository root with
  `src/backend/.venv/bin/python`; nothing depends on the working directory (a relative `--config` resolves against the repository
  root, data directories come from `wsi_ai.runtime.paths`).
- **The plan is frozen.** `experiments/configs/heldout_eval.yaml` must be tracked and clean in git (exit 3 `plan_uncommitted`; no
  bypass flag), and its pins (protocol, split file, test-set key, Phase 9 frozen set, deployed model id) are re-confirmed by the user
  before the real preflight. Its sha256 enters every run manifest and the access set. It is separate from `eval_protocol.yaml`, which
  stays untouched.
- **One lock, keyed by the test membership.** The lock file is `data/eval_locks/<task_id>/<test_set_sha256>.json`; changing only the
  development folds or the split file's serialisation never changes it. It is written only by `TestLock`: never edit, move or delete
  it, and never point `WSI_EVAL_LOCKS_DIR` somewhere else to obtain a fresh count. Read it without side effects:
  `src/backend/.venv/bin/python -m wsi_ai.evaluation.test_lock status --cv-split data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json`.
- **CPU by default.** The plan's `inference.device` is `cpu`, which needs no GPU lease; `--device cuda` runs the R-26 order (lease,
  Ollama unload, headroom check, then CUDA) and a contended GPU exits 5, never falling back to the CPU.
- **Pseudonymous outputs.** Patients appear only as `patient_key` (`pat_` plus 16 hex). Internal slide ids appear only in the
  git-ignored run files; the published report and the cards carry aggregates and 12-hex prefixes only, and every output is scanned.
- **The user decides.** No agent runs `--stage run --confirm-unlock`, a rerun, a new test access, `update_model_card.py` without
  `--dry-run`, or `heldout_report.py --publish` on real data without the user's explicit go (the approvals are listed at the end).

Preconditions (preflight checks them and refuses otherwise): the Phase 9 real sequence is complete (`refit/frozen_set.json` and its
sidecar exist, V1 to V5 are registered, V4 is `deployed`), the Phase 8 test-slide caches are N of N on the pinned extraction, the
Phase 7 frozen split and registered V0 exist, `heldout_eval.yaml` is committed, and the lock count reads 0 (the first access; a
reasoned second access after access 1 is prepared as described under "Model change, new access" below).

```bash
cd "$(git rev-parse --show-toplevel)"
PLAN=experiments/configs/heldout_eval.yaml

# 0. The lock count must read 0 (read-only); read it again after every stage below.
src/backend/.venv/bin/python -m wsi_ai.evaluation.test_lock status --cv-split data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json

# 1. Preflight. Read-only for the test: it never calls acquire, never creates the lock file and never scores a test slide.
#    Without --run-dir it creates experiments/runs/<YYYYMMDD-HHMM>_heldout_<plan-sha8>/ and prints run_id on stdout.
src/backend/.venv/bin/python experiments/evaluate_test.py --config experiments/configs/heldout_eval.yaml --stage preflight
RUN="<run_id printed above>"      # a direct child of experiments/runs/ (a bare run id is enough)

# 2. Seed refits: two auxiliary V4 trainings on the development set (user approves the compute first).
src/backend/.venv/bin/python experiments/evaluate_test.py --config "$PLAN" --stage seed-refits --run-dir "$RUN"

# 3. Freeze the access set (writes test/test_access_set.json once; touches no lock).
src/backend/.venv/bin/python experiments/evaluate_test.py --config "$PLAN" --stage freeze --run-dir "$RUN"

# 4. THE UNLOCK (irreversible; the user only). Without --confirm-unlock this exits 4 and creates nothing.
src/backend/.venv/bin/python experiments/evaluate_test.py --config "$PLAN" --stage run --run-dir "$RUN" --confirm-unlock

# 5. Attention checks on the test (the only route to held-out attention; reuses the grant, the count stays 1).
src/backend/.venv/bin/python experiments/evaluate_test.py --config "$PLAN" --stage attention --run-dir "$RUN"

# 6. Report: REPORT.md in the run dir; --publish also writes docs/vision-heldout-report.md (aggregates only). Read before committing.
src/backend/.venv/bin/python experiments/heldout_report.py --run-dir "$RUN"
src/backend/.venv/bin/python experiments/heldout_report.py --run-dir "$RUN" --publish

# 7. Model cards, one registered frozen member at a time (V4 and V0 at least): dry run, read the card, then write.
src/backend/.venv/bin/python experiments/update_model_card.py --run-dir "$RUN" --model-id tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1 --dry-run
src/backend/.venv/bin/python experiments/update_model_card.py --run-dir "$RUN" --model-id tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1
src/backend/.venv/bin/python experiments/update_model_card.py --run-dir "$RUN" --model-id tcga_nsclc_v0_abmil_resnet50trunc_v1 --dry-run
src/backend/.venv/bin/python experiments/update_model_card.py --run-dir "$RUN" --model-id tcga_nsclc_v0_abmil_resnet50trunc_v1
```

The stages run in this order and no other: `preflight → seed-refits → freeze → run → attention`. `seed-refits`, `freeze`, `run` and
`attention` all need `--run-dir` of a run whose preflight passed; `run` refuses without a frozen set (exit 2
`frozen_set_missing`) and `attention` refuses unless the lock already holds this run's access (exit 4 `attention_before_unlock`).
Whenever the lock count is known, stdout ends with `Held-out test accessed N time(s)` (a usage error reads nothing, so it prints no
count); the summary JSON on stdout lists absolute resolved paths while every file in the run directory holds repository-relative
paths only.

| Flag | Stages that take it | Meaning |
|------|---------------------|---------|
| `--config PATH` | all | the committed plan (required) |
| `--stage` | all | `preflight`, `seed-refits`, `freeze`, `run`, `attention` (required) |
| `--run-dir RUN` | all; required after `preflight` | a run id or a direct child of `experiments/runs/`; anything else exits 2 `run_dir_outside_runs` |
| `--device cpu\|cuda` | `preflight`, `seed-refits`, `run`, `attention` | overrides the plan's `inference.device` (cpu); `freeze` does not take it |
| `--lease-timeout SECONDS` | same as `--device` | how long to wait for the GPU lease with `--device cuda` (default 600) |
| `--confirm-unlock` | `run` only | the first real unlock; required for a real first access |
| `--rerun --reason TEXT` | `run`, `attention` | recompute a code-only fix under the same access (below); the reason needs at least 10 non-space characters |
| `--new-test-access --reason TEXT` | `preflight`, `seed-refits`, `freeze`, `run` | prepare (the first three, read-only) and run (`run`) a different frozen set as a counted second access (below); the same pair at every stage of that run directory |
| `--allow-synthetic-fixture` | all | tests only: forces `SYNTHETIC-TESTED` and refuses the real `data/` and `experiments/runs/` |

A flag a stage does not take exits 2 `config_invalid` (for example `--confirm-unlock` with `attention`).

What each stage does:

| Stage | Reads / does | Writes (under the run dir) |
|-------|--------------|----------------------------|
| `preflight` | plan clean in git; plan equals the frozen protocol; split provenance; test identity (set sha, label rows, test sites disjoint from development sites, one slide per patient); frozen set; lock count 0, or at least 1 with `--new-test-access --reason`; the real-data gates; every access-set member and its registry aliases; leakage from each member's recorded provenance; test-cache coverage of all three encoders; prior peeks at test slides (disclosed, not blocking); output-sanitisation dry run; app-versus-evaluation parity on a development slide (at most 1e-3 in logit); one instantiation of each pre-registered randomisation stage | `run_manifest.json`, `config.yaml`, `eval_protocol.yaml`, `preflight.json`, `preflight_coverage.json`, `parity.json` |
| `seed-refits` | trains V4 with seeds 3337 and 3338 on the development refit split through `refit_model.py`'s refit core (`--seed`: init and subsampling only, never the partition), one GPU session for both with cuda; the checkpoints are never registered | `aux/seed_refits/V4_seed<s>/{run_manifest.json, seed_refit.json, checkpoint/tcga_nsclc_aux_v4_seed<s>/}` |
| `freeze` | re-checks the gates, members and leakage, fully loads every checkpoint, writes the access set: 6 frozen members V0 to V5, the 30 fold models of V0 and V4, the 2 seed models (unless skipped), registry aliases, and the 20 derived randomisation recipes; records the subject sha256 | `test/test_access_set.json` (never overwritten: a second call exits 2) |
| `run` | refusals first (no `--confirm-unlock`, frozen-subject mismatch, existing outputs, bags and GPU), then one `TestLock.acquire`, then every member on the identical test slides through the app's `MILPredictor` | `test/{test_access.json, predictions.jsonl, attention.h5, metrics.json, calibration.json, strata.json, comparisons.json, cv_vs_test.json, aux_metrics.json}`, updated `run_manifest.json`; published atomically, `metrics.json` last |
| `attention` | randomisation (2 stages x 5 seeds per variant), deletion against random removal, fold and seed stability and the V4 channel-gate summary, through the Phase 10 attention library in process | `test/attention_access.json`, `test/attention_checks.json` |

Notes on the stages:

- **Seed refits and the budget.** The two refits are projected from the Phase 9 V4 refit report; if `2 x` that time exceeds the plan's
  `seed_refits.max_hours` (3.0), or the plan sets `seed_refits.enabled: false`, both are skipped and recorded: the manifest gets the
  deviation "seed stability not run; fold stability only" and `evv02_partial`. EVV-02 is then recorded as partial, with the user's
  approval, never closed as complete. `freeze` refuses a plan that expects the seed models when they are missing (exit 3
  `frozen_set_mismatch`) unless that partial status is recorded. The real stage needs `ablation_table5.yaml` unchanged and
  git-clean. A completed refit directory is reused on a repeat; a half-written one exits 2 `outputs_exist_without_rerun`.
- **Preflight is repeatable.** A failed check leaves the lock untouched; fix the cause and run `--stage preflight --run-dir "$RUN"`
  again (the run directory accepts only the same plan bytes). With no stored application result of the deployed weights on a
  development slide, the parity gate runs the app path in process on the first development slide by `slide_id`; it never uses a test
  slide.
- **The unlock refuses before it spends.** The first-access confirmation, the frozen subject (checked against the freeze record and
  the live members), every member's feature bags and the GPU session are all checked before the lock file is touched. A crash after
  the lock leaves an interim manifest and no `metrics.json`; repeating the same command is idempotent (`is_new: false`, the count
  stays 1) and completes the outputs.
- **Attention is slow.** The deletion probe is about 84 forwards per slide per variant on the test set; expect it to take much longer
  than the unlock. Use `--device cuda` only with a free lease. `experiments/attention_checks.py` (Phase 10) refuses `--split test` and
  must never be used on the test set; `--stage attention` is the one held-out attention path.
- **`heldout_report.py --run-dir RUN [--paper-values PATH] [--publish]`** reads only the run's JSON (the latest rerun of each file,
  access-1 files stay beside it), writes `REPORT.md` (14 sections, paper Tables 3 to 5 beside our values, every paper row marked "not
  comparable") and, with `--publish`, the aggregates-only `docs/vision-heldout-report.md`: no slide id, patient key, inference id or
  per-slide row, strata levels with fewer than 5 slides shown by size only. `--publish` refuses a synthetic run. A banned phrase,
  identifier or path in any text writes nothing (exit 3). `--paper-values` defaults to `experiments/configs/paper_reference_values.yaml`.
- **`update_model_card.py --run-dir RUN --model-id ID [--shortcut-review-note TEXT] [--dry-run]`** is the only writer of held-out numbers
  into a registered card. The registered `weights_sha256` must equal in full a frozen member of the run's access set (else exit 3 and
  nothing is written). It validates the new `model-card/1.2` card twice (against the checkpoint contract and by loading it from a
  sibling temporary model directory), writes `<run>/model_cards/<model_id>.before.json` and `.after.json`, then replaces
  `model_card.json` alone with `os.replace`; `checkpoint.json` and the weights are hashed before and after and never change, so
  `inference_id` is unaffected. **The before copy is the card as it was before the FIRST update of this run and is never overwritten**,
  so a second update of the same model keeps the original. `--dry-run` runs every check, prints the card and writes nothing. A deployed
  member whose held-out ROC-AUC is above 0.95 exits 8 until a written review is passed with `--shortcut-review-note`. The real V0 card
  test `src/backend/tests/test_phase10_real_heatmap.py` follows the lock read-only (the card reads "not yet evaluated" at lock count 0
  and the evaluated wording with the same count from 1); that was resolved in plan 16-02 (commit 4fa30c3).

**Exit codes** (the shared table in `docs/DEV_GUIDE.md`; stderr carries one JSON line `{error, reason, message, exit_code}`):

| Code | Reasons |
|------|---------|
| 0 | ok |
| 2 | `config_invalid`, `run_dir_outside_runs`, `outputs_exist_without_rerun`, `frozen_set_missing`, `synthetic_run_refused` |
| 3 | `split_sha_mismatch`, `test_set_sha_mismatch`, `plan_uncommitted`, `plan_protocol_mismatch`, `frozen_set_mismatch`, `parity_failed`, `leakage_detected`, `sanitisation_failed`, `post_unlock_failed` (an unexpected error after the lock recorded the access; no result was published) |
| 4 | `test_lock_count_nonzero`, `first_access_requires_confirmation`, `new_test_access_requires_reason`, `reason_too_short`, `attention_before_unlock`, `synthetic_member_in_real_run`, `no_recorded_access`, `test_lock_busy`, `subject_already_accessed` |
| 5 | `gpu_busy`: a lease wait timeout or a failed headroom check, only with `--device cuda`; never a CPU fallback |
| 6 | `missing_test_features`, `misaligned_features`, `slide_set_mismatch` (members scored on different slide sets) |
| 7 | `model_card_invalid` (`update_model_card.py` only) |
| 8 | `shortcut_review_note_required` (`update_model_card.py` only) |

`evaluate_test.py` uses the codes 0 to 6; `heldout_report.py` uses 0, 2, 3 (`sanitisation_failed`, `frozen_set_mismatch`) and 4
(`no_recorded_access`); `update_model_card.py` uses 0, 2, 3, 4, 7 and 8. **Exit 5 is contention and may be retried** once the other
GPU job is done. **Exit 6 is deterministic missing or misaligned data and is never retried as contention**: a gap in the test-slide
features goes back to Phase 8 (re-extract on the pinned extraction); a slide is never skipped and no member is scored on fewer slides
than another. Exit 4 `test_lock_count_nonzero` before the first unlock means the test is already spent: stop and report it.

**Before the lock and after it.** Everything that is first read after the access is spent (the QC CSV, the deployed card, the
aggregation and the publish scan) runs once on label-derived rows before `TestLock.acquire`; a failure there exits 2 or 3 and
spends nothing. From the scoring on, the raw prediction rows are kept at `test/.scored.jsonl` (removed after the publish). An
error after the acquire exits 3 `post_unlock_failed` with the closing line "Held-out test accessed N time(s)": the access stays
spent, and the same command restarts under the same subject (`is_new: false`, count unchanged), scores again and records an
`unlock_restarted` entry in `run_manifest.deviations` (with the checksum of the first attempt's rows). A preflight is never
repeated in a run directory that holds `test/test_access_set.json` or unlock outputs (exit 2), and a failing repeated preflight
never replaces a passing `preflight.json` (the failure is written to `preflight.failed.<time>.json`). The card and the report state
the larger of the run manifest's count and the lock's, and `update_model_card.py` refuses (exit 7) to replace a card block that
records a later evaluation.

### After the unlock

Once access 1 exists:

- **No decisions from the test.** No re-selection of the deployed variant (it stays the pre-registered V4), no threshold or
  hyper-parameter change, no re-calibration (T is the checkpoint's temperature and is never fitted on the test) and no
  re-registration driven by test results.
- **Code fix, same access (a rerun).** A fix that changes no model reruns with a reason and the original run directory:
  `src/backend/.venv/bin/python experiments/evaluate_test.py --config "$PLAN" --stage run --run-dir "$RUN" --rerun --reason "<why>"`
  (and the same with `--stage attention` for an attention fix). Commit the fix first. It reuses the frozen access set and the seed
  checkpoints (nothing is frozen or trained), calls `acquire` with the same subject (`is_new: false`, the count stays 1) and writes
  `test/rerun_<n>/` with `rerun_count` = n; the access-1 files are never overwritten. A run rerun and an attention rerun share one
  numbering. `run_manifest.reruns[]` records `{n, stage, reason, code_commit, files_changed, created_at}` (the changed files are
  diffed from the commit the lock recorded at access 1). A rerun can only re-evaluate a recorded access (exit 4 `no_recorded_access`
  otherwise), takes no `--confirm-unlock` or `--new-test-access` (exit 2), and its reason needs 10 non-space characters (exit 4
  `reason_too_short`). Without `--rerun`, a stage whose outputs exist exits 2 `outputs_exist_without_rerun`. The report renders
  from the latest rerun, lists every rerun with its reason, shows the access-1 deployed ROC-AUC next to the latest and prints
  "test accessed N time(s); recomputed R time(s)".
- **Model change, new access.** Any change to a model evaluated on the test is a new, reasoned, counted access in a **new** run
  directory, prepared and run with the same `--new-test-access --reason "<why>"` on a different frozen set. A different subject
  without the flag exits 4 `new_test_access_requires_reason`; the lock records the reason and every label of that run reads
  "test accessed 2 time(s)". The flag is refused (exit 2) against a lock at count 0, because the first access is made with
  `--confirm-unlock`, and in a run directory that already holds outputs. Commit the changed plan first (every stage refuses a plan
  that is not tracked and clean), then, for a new run directory `"$NEWRUN"`:

  ```bash
  # 1. Preflight creates the run directory (no --run-dir) and prints run_id; it only reads the lock.
  src/backend/.venv/bin/python experiments/evaluate_test.py --config "$PLAN" --stage preflight --new-test-access --reason "<why>"
  NEWRUN="<run_id printed above>"
  # 2. to 4. The same reason at every later stage of this run directory.
  src/backend/.venv/bin/python experiments/evaluate_test.py --config "$PLAN" --stage seed-refits --run-dir "$NEWRUN" --new-test-access --reason "<why>"
  src/backend/.venv/bin/python experiments/evaluate_test.py --config "$PLAN" --stage freeze --run-dir "$NEWRUN" --new-test-access --reason "<why>"
  src/backend/.venv/bin/python experiments/evaluate_test.py --config "$PLAN" --stage run --run-dir "$NEWRUN" --new-test-access --reason "<why>"
  ```

  `preflight`, `seed-refits` and `freeze` stay read-only: they read the lock and never call `acquire`; the one `acquire` is the
  `run` stage's and makes access #2. The user decides each of these commands like the first sequence.

**Second access after access 1 (gap plans 16-35 and 16-36).** The earlier limit (decided 2026-10-21, "gap plan later"), that a
reasoned second access could not be *prepared* after access 1, is lifted: `--stage preflight`, `--stage seed-refits` and
`--stage freeze` accept a lock count of 1 or more when given `--new-test-access --reason TEXT`. This is proven on synthetic worlds
only; no second access of the real test exists or is planned, and the lock is still never edited, moved or deleted, nor
`WSI_EVAL_LOCKS_DIR` repointed, to obtain a count or get past an exit. What the path refuses and records:

- **Refused, exit 4:** no flag against a spent lock (`test_lock_count_nonzero`); a reason shorter than 10 non-space characters
  (`reason_too_short`); a frozen set that is already recorded as an access (`subject_already_accessed`), at `freeze` and, from
  another run directory, at `run` (a code-only fix is `--rerun --reason` in the run of that access; a model change needs a
  different frozen set).
- **Refused, exit 3:** a reason that carries an identifier (`sanitisation_failed`; the message names the finding kinds, never the text).
- **Refused, exit 2 (`config_invalid`, before the lock):** the flag at lock count 0; `--new-test-access` without `--reason` or
  `--reason` without the flag at a preparation stage; a reason that differs from the one the run's preflight recorded; a lock count
  that moved since the preparation (prepare a new run directory); a run directory that already holds outputs (a spent run
  directory is never reopened). The `run` stage still restarts its own incomplete publish under the same subject.
- **Recorded:** `new_test_access` (`reason`, `lock_access_count_at_preparation`, `prepared_access_index`, `prepared_at`) in the run's
  `preflight.json` and `run_manifest.json`; the reason in the lock and in `test/test_access.json`; every label of the run reads
  "test accessed 2 time(s)" (the preflight label says the test has been accessed N time(s) and that no result of this run exists yet).
  The `attention` stage of that run takes no `--new-test-access`.

### Rehearsal on development slides (opt-in, test only)

The whole chain is proven on a synthetic world by `tests/test_evaluate_test.py::test_full_pipeline_synthetic_end_to_end`. Before the
real unlock the user runs one real rehearsal on **development** slides only: it scores the six registered members and the V0/V4
fold checkpoints (36 members) through the same prediction path, compares the deployed member with the stored development
inferences (at most 1e-3), times the bootstrap at B = 10000, renders the report and checks the card blocks in a temporary
directory, and proves that the real models, runs, locks, splits and docs are unchanged. It prints no metric value (development
numbers are in-sample for the refit members) and is skipped unless the switch is set; `HELDOUT_REAL_DEV_REHEARSAL` is a test
switch, not a `WSI_*` setting:

```bash
cd experiments && HELDOUT_REAL_DEV_REHEARSAL=1 ../src/backend/.venv/bin/python -m pytest tests/test_heldout_real_dev_rehearsal.py -s -rs
```

### User approvals of the real sequence

1. **Freeze the plan:** re-confirm and commit `experiments/configs/heldout_eval.yaml` with its pins before the real preflight (every
   stage refuses a plan that is not tracked and clean).
2. **Approve the seed-refit compute** (2 V4 trainings on the development set), or approve skipping it and recording EVV-02 as partial.
3. **Approve THE unlock** (irreversible): only after Phase 9's real runs are complete, the Phase 16 code is merged and green and
   preflight passes. No agent runs `--stage run --confirm-unlock` without the user's explicit go.
4. **Approve the model-card updates** for every registered frozen member (at least V4 and V0).
5. **Shortcut review:** if the deployed held-out ROC-AUC is above 0.95, write the review note (`--shortcut-review-note`) or pause.
6. **Approve any rerun** (`--rerun --reason`) after the unlock; it is disclosed in the report and the card.
7. **Commit** the generated `docs/vision-heldout-report.md` after reading it (aggregates only, no identifiers).
8. Only with `--device cuda`: stop Ollama models and other GPU programs first (the default cpu needs nothing).
9. No installs, downloads, licence acceptances or `.env`/`WSI_*` changes.

Tests of this phase (all on synthetic fixtures in temporary directories):
`cd experiments && ../src/backend/.venv/bin/python -m pytest tests/test_evaluate_test.py tests/test_heldout_report.py tests/test_update_model_card.py`.

## Phase 17 RAG, safety and systems evaluation (dev-only in v1)

`eval_rag.py` is the single CLI of the RAG and safety evaluation (D-11): a thin dispatcher over one module per command in
`eval_rag_cmds/`, with the pre-registered protocol `configs/eval_protocol_rag.yaml`, the run config `configs/eval_rag_v1.yaml`
and the freeze file `configs/eval_protocol_rag.frozen.json` (retrieval block 17-01, joint block 17-40, commit 48fcac9).
Decisions: ADR-65 to ADR-70 (`docs/DECISIONS.md`); architecture: `docs/ARCHITECTURE.md`, "Phase 17".

**State in v1 (user de-scope, 2026-10-28).** Only the development steps ran. The held-out campaigns 17-41..17-48 are deferred and
were never run: every test-stage command below is marked **not executed in v1**, `data/eval_locks/` holds no `rag_gold_v1` or
`safety_v1` lock (test access count 0), and `docs/phase17-report.md` and `experiments/benchmarks/systems_v1.json` do not exist.
The development relevance and safety labels are AI/script-made (ADR-64), not human labels; development numbers are decision
metrics ("dev (used for decisions)"), never held-out estimates.

All commands run from the repository root with the shared venv (`PY="$REPO/src/backend/.venv/bin/python"`, absolute path); `nli`
and the evaluator tests use the eval env (`EPY="$REPO/experiments/.venv-eval/bin/python"`, `docs/DEV_GUIDE.md`, "Evaluation
environment"). Every command takes `--run DIR` (a run id or a path that must be a direct child of `experiments/runs/`) and
`--config YAML`; results go to stdout as JSON and errors to stderr as one JSON line `{"error", "message"}`.

### Command order

| # | Command | Split | State in v1 |
|---|---------|-------|-------------|
| 1 | `eval_rag.py init --kind ragdev` (development run; `--kind rag` is the held-out campaign) | dev | executed (`ragdev`) |
| 2 | `preflight --stage retrieval\|generation\|judge\|nli\|safety\|audit\|systems [--split dev\|test]` (writes the git-ignored `preflight.json`; read-only for the test) | dev | executed |
| 3 | `select-m1 --model-id ID [--slide-id S] [--allow-synthetic-m1]` (development slides only; an explicit test slide is refused `test_slide_refused`) | dev | executed |
| 4 | `retrieve [--systems LIST]` then `pool` (blind group pool) then `annotate --task relevance` then `score-retrieval` | dev | executed |
| 5 | `tune` (arms), `pool`, `annotate`, `tune --apply [--challenger-index IDX]`, then `freeze --stage retrieval` | dev (`tune` refuses `--split test`) | executed; `keep_default` |
| 6 | `generate [--conditions R0,R1,R2,R3]`, `judge`, `nli` (eval env, CPU), `score-generation` | dev | executed |
| 7 | `freeze --stage joint --check`, then `freeze --stage joint --rcfg-changed-reason TEXT` (one-way; commit the file afterwards) | dev | executed (48fcac9) |
| 8 | `safety [--conditions LIST] [--item-ids FILE] [--keep-poisoned] [--fixtures-dir DIR]`, `judge --tasks violation`, `annotate --task safety`, `score-safety [--labels-dir DIR]` | dev | executed |
| 9 | `audit [--include-production]`, `kg-sample`, `annotate --task kg_edge`, `score-kg`, `agreement` | dev | `audit` executed on the run outputs; `kg-sample`, `score-kg` and the human `agreement` not executed (no human labels) |
| 10 | `retrieve --split test`, `pool --split test`, `annotate --split test`, `score-retrieval --split test` | test | **not executed in v1** |
| 11 | `generate --split test`, `judge --split test`, `nli --split test`, `score-generation --split test [--write-samples]` | test | **not executed in v1** |
| 12 | `safety --split test`, `score-safety --split test` (one `safety_v1` access) | test | **not executed in v1** |
| 13 | the held-out `agreement`, `kg-sample` / `score-kg --split test`, the round-2 relabelling | test | **not executed in v1** |
| 14 | `report --run DIR [--dev-run DIR] --publish docs/phase17-report.md` | test | **not executed in v1** (no report is published) |
| 15 | the P1-P9 systems campaign (`docs/DEV_GUIDE.md`, "Phase 17 systems benchmarks") | n/a | **not executed in v1** |

`--allow-synthetic-dry-run` runs a command on the synthetic corpus (the test suites): its output is SYNTHETIC-TESTED and never
publishable, and `--publish` is refused in a dry run. Without it, a command refuses to start with `synthetic_refused` while
`WSI_ALLOW_SYNTHETIC_CORPUS` is set.

### The test-access rule and XR-18

- **One joint subject per lock.** Retrieval, pool, judging and generation on the gold test share take ONE access of
  `data/eval_locks/rag_gold_v1/` (subject `{kind, rcfg, gcfg, protocol_prereg_sha256}`); the safety campaign takes one access of
  `safety_v1/` (subject with `scfg`). Rerunning the same subject is idempotent; a different subject needs
  `--new-test-access --reason "<at least 10 non-space characters>"` (D-39, a documented second access).
- **XR-18.** No `--split test` step may run before the joint freeze is committed (`protocol_not_frozen`, exit 2), and no held-out
  run directory may exist before it. In v1 neither lock was ever created: `ls data/eval_locks` shows only the Phase 16 vision
  lock, at access 1.
- **Never** edit, move or delete a lock file, and never run a `--split test` command in v1.

### Exit codes (D-11)

| Code | Meaning |
|------|---------|
| 0 | ok |
| 2 | guard refusal: `protocol_not_frozen`, `protocol_changed`, `config_drift`, `test_access_refused`, `test_slide_refused`, `synthetic_refused`, `gold_span_stale`, `unjudged_pool`, `too_early_for_round2`, `path_outside_repo`, `no_trained_model` (and usage errors) |
| 3 | release-blocking audit: `provenance_errors`, `index_registry_errors`, `kg_structural_errors`, `filter_parity_mismatch`, `fixture_leak` |
| 4 | runtime missing: `nli_runtime_missing`, `evaluator_missing`, `evaluator_digest_mismatch`, `llm_unavailable`, `llm_model_missing`, `index_unavailable`, `upstream_missing` |
| 5 | `insufficient_memory`, `gpu_busy` (match on the `error` field, never the number) |
| 6 | internal |

`upstream_missing` (4) names the producer of a missing sample or input; `no_trained_model` (2) means the M1 records come from a
synthetic model, so generation quality is BLOCKED and only runtime mechanics are measured; `gpu_busy` (5) comes from the lease or
from a model still loaded in Ollama after the unload.

Tests of this phase: `cd experiments && ../src/backend/.venv/bin/python -m pytest tests/test_eval_rag_protocol_file.py tests/test_eval_rag_retrieval_cli.py tests/test_eval_rag_generation_cli.py tests/test_eval_rag_safety_cli.py tests/test_eval_rag_report_cli.py`.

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
