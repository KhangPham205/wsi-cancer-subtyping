"""Train and evaluate the ABMIL slide classifier on cached patch embeddings.

Protocol
--------
1. Load and validate the task config and labeled dataset manifest.
2. Patient-grouped (leakage-free) train/val/test split — or the dataset's
   predefined split — persisted as ``split.json``.
3. Select one compatible feature cache per slide (encoder + preprocessing +
   patch definition must match; see ``features`` in the config).
4. Train on ``train``; select the checkpoint and early-stop on ``val`` only.
5. Evaluate the selected checkpoint once on ``test`` (held out).
6. Write ``report.json`` (dataset, split counts, configs, history, metrics
   per partition, per-slide predictions) and the checkpoint contract.

The checkpoint is written into the run directory. Promote it to the trusted
model registry explicitly with ``experiments/register_model.py``.

Example::

    python experiments/train_mil.py --config experiments/configs/train_abmil.yaml
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

import yaml
from wsi_ai.features.encoder_specs import (
    UnknownEncoderError,
    encoder_availability,
    get_encoder_spec,
)
from wsi_ai.features.feature_store import FEATURE_ALGORITHM, FEATURE_ALGORITHM_VERSION
from wsi_ai.models.abmil import ABMILConfig
from wsi_ai.models.checkpoint import (
    PROVENANCE_SYNTHETIC,
    PROVENANCE_TRAINED,
    CheckpointContract,
    patch_signature,
    save_checkpoint,
    software_versions,
)
from wsi_ai.tasks.labels import load_labeled_dataset
from wsi_ai.tasks.splits import SplitConfig, make_split
from wsi_ai.tasks.task_config import PredictionUnit, load_task_config
from wsi_ai.training.bag_dataset import FeatureBagDataset, FeatureSelector, resolve_bags
from wsi_ai.training.trainer import TrainingConfig, evaluate_bags, train_mil


def _resolve(base: Path, value: str | None) -> Path | None:
    if value is None:
        return None
    p = Path(value)
    return p if p.is_absolute() else (base / p).resolve()


def load_config(path: Path) -> dict[str, Any]:
    cfg = yaml.safe_load(path.read_text())
    if not isinstance(cfg, dict):
        raise SystemExit("Training config must be a mapping.")
    for key in ("run_name", "task_config", "processed_dir", "output_dir", "features", "model_id"):
        if key not in cfg:
            raise SystemExit(f"Training config is missing '{key}'.")
    return cfg


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True, type=Path)
    args = ap.parse_args(argv)
    cfg_path = args.config.resolve()
    base = cfg_path.parent
    cfg = load_config(cfg_path)

    provenance = cfg.get("provenance", PROVENANCE_TRAINED)
    if provenance not in (PROVENANCE_TRAINED, PROVENANCE_SYNTHETIC):
        raise SystemExit(f"provenance must be '{PROVENANCE_TRAINED}' or '{PROVENANCE_SYNTHETIC}'.")

    # ---- task + labels ---------------------------------------------------------
    task = load_task_config(_resolve(base, cfg["task_config"]))
    if task.prediction_unit != PredictionUnit.SLIDE:
        raise SystemExit("Phase 3 trains slide-level classifiers only (prediction_unit: slide).")
    if provenance == PROVENANCE_TRAINED and not (task.label_source or "").strip():
        raise SystemExit("Document where the labels come from (task.label_source) before training.")
    if task.dataset_manifest is None:
        raise SystemExit("The task config must set dataset_manifest.")
    data_dir = _resolve(base, cfg.get("data_dir"))
    dataset = load_labeled_dataset(task.dataset_manifest, task, data_dir=data_dir)
    for w in dataset.warnings:
        print(f"WARNING: {w}")

    # ---- run directory ---------------------------------------------------------
    stamp = time.strftime("%Y%m%d-%H%M%S")
    run_dir = _resolve(base, cfg["output_dir"]) / f"{cfg['run_name']}-{stamp}"
    run_dir.mkdir(parents=True, exist_ok=False)
    (run_dir / "config.yaml").write_text(cfg_path.read_text())

    # ---- split -------------------------------------------------------------------
    split_cfg = SplitConfig(**cfg.get("split", {}))
    split = make_split(dataset, split_cfg)
    split_info = split.describe(dataset)
    (run_dir / "split.json").write_text(json.dumps(split_info, indent=2))
    for w in split.warnings:
        print(f"WARNING: {w}")

    # ---- feature selection -------------------------------------------------------
    feat_cfg = cfg["features"]
    weights_sha = preprocessing_fp = None
    try:
        spec = get_encoder_spec(feat_cfg["encoder_id"])
        preprocessing_fp = spec.preprocessing.fingerprint()
        weights_dir = _resolve(base, feat_cfg.get("encoder_weights_dir"))
        if weights_dir is not None:
            avail = encoder_availability(spec, weights_dir)
            if not avail["available"]:
                raise SystemExit(f"Encoder weights unavailable: {avail['reason']}")
            weights_sha = avail["weights_sha256"]
    except UnknownEncoderError:
        if provenance == PROVENANCE_TRAINED:
            raise
    selector = FeatureSelector(
        encoder_id=feat_cfg["encoder_id"],
        encoder_weights_sha256=weights_sha,
        preprocessing_fingerprint=preprocessing_fp,
        patch_signature=feat_cfg.get("patch_extraction"),
    )
    processed_dir = _resolve(base, cfg["processed_dir"])
    bags: dict[str, list] = {}
    missing_all: dict[str, list[str]] = {}
    notes: list[str] = []
    for part in ("train", "val", "test"):
        found, missing, n = resolve_bags(processed_dir, dataset, getattr(split, part), selector)
        bags[part], missing_all[part] = found, missing
        notes.extend(n)
    n_missing = sum(len(v) for v in missing_all.values())
    if n_missing:
        msg = f"{n_missing} slide(s) have no compatible feature cache: {missing_all}"
        if cfg.get("missing_features", "error") != "skip":
            raise SystemExit(msg + "  (run experiments/prepare_features.py, or set missing_features: skip)")
        print(f"WARNING: {msg} — skipped as configured.")
    if not bags["train"] or not bags["val"]:
        raise SystemExit("Training and validation partitions need at least one slide with features.")

    all_bags = bags["train"] + bags["val"] + bags["test"]
    identities = {json.dumps({k: b.feature_manifest["identity"][k] for k in
                              ("encoder_id", "encoder_version", "encoder_weights_sha256", "preprocessing_fingerprint")},
                             sort_keys=True) for b in all_bags}
    signatures = {json.dumps(patch_signature(b.feature_manifest["source_patch_manifest"]["extraction_config"]),
                             sort_keys=True) for b in all_bags}
    if len(identities) != 1 or len(signatures) != 1:
        raise SystemExit("Selected feature caches mix encoders or patch definitions; tighten 'features' in the config.")
    encoder_identity = json.loads(identities.pop())
    patch_sig = json.loads(signatures.pop())
    embedding_dim = all_bags[0].embedding_dim

    # ---- train (validation-based selection) -------------------------------------
    train_cfg = TrainingConfig(**cfg.get("training", {}))
    model_cfg = ABMILConfig(in_dim=embedding_dim, num_classes=task.num_classes, **cfg.get("model", {}))
    train_ds = FeatureBagDataset(bags["train"], training=True, max_instances=train_cfg.max_instances_train,
                                 seed=train_cfg.seed)
    val_ds = FeatureBagDataset(bags["val"])
    print(f"Training ABMIL on {len(train_ds)} slides (val {len(val_ds)}, test {len(bags['test'])}), "
          f"embedding_dim={embedding_dim}, classes={task.class_names}")
    result = train_mil(model_cfg, train_ds, val_ds, train_cfg, task.class_names)

    # ---- evaluate: train (fit), val (selection), test (held-out, once) -----------
    device = result.model.classifier.weight.device
    metrics: dict[str, Any] = {}
    predictions: dict[str, Any] = {}
    for part in ("train", "val", "test"):
        if not bags[part]:
            metrics[part] = None
            predictions[part] = []
            continue
        m, preds, _ = evaluate_bags(result.model, FeatureBagDataset(bags[part]), device, task.class_names)
        metrics[part] = m
        predictions[part] = preds

    # ---- checkpoint contract -----------------------------------------------------
    contract = CheckpointContract(
        model_id=cfg["model_id"],
        model_version=str(cfg.get("model_version", "1.0.0")),
        architecture="abmil",
        model_config=model_cfg.to_dict(),
        task={**task.to_dict(), "dataset_manifest": task.dataset_manifest.name},
        embedding_dim=embedding_dim,
        encoder=encoder_identity,
        patch_extraction=patch_sig,
        feature_algorithm={"name": FEATURE_ALGORITHM, "version": FEATURE_ALGORITHM_VERSION},
        training={
            "run_dir": run_dir.name,
            "dataset": dataset.summary(),
            "split": {k: v for k, v in split_info.items() if k != "partitions"}
                     | {p: {kk: vv for kk, vv in d.items() if kk != "slide_ids"}
                        for p, d in split_info["partitions"].items()},
            "selection_metric": result.selection_metric,
            "best_epoch": result.best_epoch,
            "best_value": result.best_value,
            "stopped_early": result.stopped_early,
            "config": train_cfg.to_dict(),
            "class_weights": result.class_weights,
            "val_metrics": _headline(metrics["val"]),
            "test_metrics": _headline(metrics["test"]),
        },
        software=software_versions(),
        provenance=provenance,
    )
    ckpt_dir = run_dir / "checkpoint" / contract.model_id
    save_checkpoint(ckpt_dir, contract, result.model.cpu())

    report = {
        "run": run_dir.name,
        "provenance": provenance,
        "task": task.to_dict(),
        "dataset": dataset.summary(),
        "split": split_info,
        "feature_selection": {"selector": selector.to_dict(), "notes": notes, "missing": missing_all,
                              "feature_ids": {b.slide_id: b.feature_id for b in all_bags}},
        "encoder": encoder_identity,
        "patch_extraction": patch_sig,
        "model_config": model_cfg.to_dict(),
        "training_config": train_cfg.to_dict(),
        "device": result.device,
        "history": result.history,
        "best_epoch": result.best_epoch,
        "selection_metric": result.selection_metric,
        "metrics": {
            "train": metrics["train"],
            "val": metrics["val"],
            "test": metrics["test"],
            "note": "train = fit to training data (not generalization); val = model selection; "
                    "test = held-out, evaluated once after selection.",
        },
        "predictions": predictions,
        "warnings": dataset.warnings + split.warnings,
        "software": software_versions(),
        "checkpoint": f"checkpoint/{contract.model_id}",
    }
    (run_dir / "report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps({"run_dir": str(run_dir), "best_epoch": result.best_epoch,
                      "val": _headline(metrics["val"]), "test": _headline(metrics["test"])}, indent=2))
    return 0


def _headline(m: dict[str, Any] | None) -> dict[str, Any] | None:
    if m is None:
        return None
    return {k: m.get(k) for k in ("n_samples", "accuracy", "macro_f1", "macro_auroc")}


if __name__ == "__main__":
    sys.exit(main())
