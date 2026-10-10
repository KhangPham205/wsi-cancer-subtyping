"""Train and evaluate a MIL slide classifier on cached patch embeddings.

Thin CLI over :func:`wsi_ai.training.runner.run_training` (TRN-01).

Protocol
--------
1. Load and validate the task config and labeled dataset manifest.
2. Patient-grouped (leakage-free) train/val/test split — or the dataset's
   predefined split — persisted as ``split.json``.
3. Select compatible feature caches (encoder + preprocessing + patch
   definition must match; see ``features`` in the config).
4. Train on ``train``; select the checkpoint and early-stop on ``val`` only.
5. Held-out test gate (D-43): the content-keyed ``TestLock`` decides whether
   the test set may be evaluated; it is evaluated at most once per checkpoint.
6. Write ``report.json`` (``train-report/1.1``), ``run_manifest.json`` and the
   checkpoint contract.

The checkpoint is written into the run directory. Promote it to the trusted
model registry explicitly with ``experiments/register_model.py``.

Example::

    python experiments/train_mil.py --config experiments/configs/train_abmil.yaml
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any

import yaml
from wsi_ai.evaluation.protocol import protocol_file_sha256
from wsi_ai.evaluation.run_manifest import honesty_level_for, make_run_id, write_run_manifest
from wsi_ai.evaluation.test_lock import (
    TestAccessGrant,
    TestAccessRefused,
    TestLock,
    access_count_line,
    write_test_access_record,
)
from wsi_ai.features.encoder_specs import (
    UnknownEncoderError,
    encoder_availability,
    get_encoder_spec,
)
from wsi_ai.models.checkpoint import PROVENANCE_SYNTHETIC, PROVENANCE_TRAINED, software_versions
from wsi_ai.runtime.paths import assert_run_dir_allowed, gpu_lock_path, resolved_paths_summary
from wsi_ai.tasks.labels import load_labeled_dataset
from wsi_ai.tasks.splits import SplitConfig, make_split, test_set_sha256
from wsi_ai.tasks.task_config import PredictionUnit, load_task_config, public_task_dict
from wsi_ai.training.bag_dataset import FeatureSelector
from wsi_ai.training.runner import TrainingContext, evaluate_ids, run_training
from wsi_ai.training.trainer import TrainingConfig

REPORT_SCHEMA = "train-report/1.1"
EXIT_OK = 0
EXIT_CONFIG = 2
EXIT_TEST_REFUSED = 4


class CliError(Exception):
    """A tabled failure: print ``message`` (or the JSON ``payload``) to stderr and return ``code``."""

    def __init__(self, code: int, message: str, payload: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.payload = payload


def _resolve(base: Path, value: str | None) -> Path | None:
    if value is None:
        return None
    p = Path(value)
    return p if p.is_absolute() else (base / p).resolve()


def load_config(path: Path) -> dict[str, Any]:
    cfg = yaml.safe_load(path.read_text())
    if not isinstance(cfg, dict):
        raise CliError(EXIT_CONFIG, "Training config must be a mapping.")
    for key in ("run_name", "task_config", "processed_dir", "output_dir", "features", "model_id"):
        if key not in cfg:
            raise CliError(EXIT_CONFIG, f"Training config is missing '{key}'.")
    return cfg


def _headline(m: dict[str, Any] | None) -> dict[str, Any] | None:
    if m is None:
        return None
    return {k: m.get(k) for k in ("n_samples", "accuracy", "macro_f1", "macro_auroc")}


def _build_selector(feat_cfg: dict[str, Any], base: Path, provenance: str) -> FeatureSelector:
    weights_sha = preprocessing_fp = None
    try:
        spec = get_encoder_spec(feat_cfg["encoder_id"])
        preprocessing_fp = spec.preprocessing.fingerprint()
        weights_dir = _resolve(base, feat_cfg.get("encoder_weights_dir"))
        if weights_dir is not None:
            avail = encoder_availability(spec, weights_dir)
            if not avail["available"]:
                raise CliError(EXIT_CONFIG, f"Encoder weights unavailable: {avail['reason']}")
            weights_sha = avail["weights_sha256"]
    except UnknownEncoderError:
        if provenance == PROVENANCE_TRAINED:
            raise CliError(EXIT_CONFIG, f"Unknown encoder '{feat_cfg['encoder_id']}'.") from None
    return FeatureSelector(
        encoder_id=feat_cfg["encoder_id"],
        encoder_weights_sha256=weights_sha,
        preprocessing_fingerprint=preprocessing_fp,
        patch_signature=feat_cfg.get("patch_extraction"),
    )


def _test_gate(
    task_id: str, test_ids: list[str], *, weights_sha256: str, run_id: str, provenance: str
) -> tuple[str, dict[str, Any], TestAccessGrant | None, TestAccessRefused | None]:
    """D-43: ``(status, access dict, grant, refusal)``; status is granted | refused | locked_not_evaluated."""
    lock = TestLock(task_id, test_set_sha256(test_ids))
    try:
        grant = lock.acquire(
            subject={"checkpoint_sha256s": [weights_sha256]},
            subject_kind="checkpoint_set",
            run_id=run_id,
            honesty_level=honesty_level_for(provenance),
            protocol_sha256=protocol_file_sha256(),
        )
    except TestAccessRefused as exc:
        status = "locked_not_evaluated" if exc.reason_code == "first_access_requires_confirmation" else "refused"
        access = {
            "status": status,
            "count": exc.access_count,
            "access_index": None,
            "is_new": False,
            "test_set_sha256": lock.test_set_sha256,
            "lock_file_rel": None,
            "reason_code": exc.reason_code,
        }
        return status, access, None, exc
    access = {
        "status": "granted",
        "count": grant.test_access_count,
        "access_index": grant.access_index,
        "is_new": grant.is_new,
        "test_set_sha256": grant.test_set_sha256,
        "lock_file_rel": grant.lock_file_rel,
        "reason_code": None,
    }
    return "granted", access, grant, None


def _run(args: argparse.Namespace) -> int:
    cfg_path = args.config.resolve()
    base = cfg_path.parent
    cfg = load_config(cfg_path)
    cfg_bytes = cfg_path.read_bytes()

    provenance = cfg.get("provenance", PROVENANCE_TRAINED)
    if provenance not in (PROVENANCE_TRAINED, PROVENANCE_SYNTHETIC):
        raise CliError(EXIT_CONFIG, f"provenance must be '{PROVENANCE_TRAINED}' or '{PROVENANCE_SYNTHETIC}'.")

    # ---- task + labels ---------------------------------------------------------
    task = load_task_config(_resolve(base, cfg["task_config"]))
    if task.prediction_unit != PredictionUnit.SLIDE:
        raise CliError(EXIT_CONFIG, "Phase 3 trains slide-level classifiers only (prediction_unit: slide).")
    if provenance == PROVENANCE_TRAINED and not (task.label_source or "").strip():
        raise CliError(EXIT_CONFIG, "Document where the labels come from (task.label_source) before training.")
    if task.dataset_manifest is None:
        raise CliError(EXIT_CONFIG, "The task config must set dataset_manifest.")
    data_dir = _resolve(base, cfg.get("data_dir"))
    dataset = load_labeled_dataset(task.dataset_manifest, task, data_dir=data_dir)
    for w in dataset.warnings:
        print(f"WARNING: {w}")

    # ---- run directory ---------------------------------------------------------
    stamp = time.strftime("%Y%m%d-%H%M%S")
    run_dir = assert_run_dir_allowed(_resolve(base, cfg["output_dir"]) / f"{cfg['run_name']}-{stamp}")
    run_dir.mkdir(parents=True, exist_ok=False)
    (run_dir / "config.yaml").write_bytes(cfg_bytes)

    # ---- split -------------------------------------------------------------------
    split = make_split(dataset, SplitConfig(**cfg.get("split", {})))
    split_info = split.describe(dataset)
    split_bytes = json.dumps(split_info, indent=2).encode("utf-8")
    (run_dir / "split.json").write_bytes(split_bytes)
    for w in split.warnings:
        print(f"WARNING: {w}")

    # ---- selectors + context -----------------------------------------------------
    selector = _build_selector(cfg["features"], base, provenance)
    training_config = TrainingConfig(**cfg.get("training", {}))
    ctx = TrainingContext(
        task=task,
        dataset=dataset,
        processed_dir=_resolve(base, cfg["processed_dir"]),
        selectors=(selector,),
        training_config=training_config,
        architecture="abmil",
        model_overrides=cfg.get("model", {}),
        provenance=provenance,
        model_version=str(cfg.get("model_version", "1.0.0")),
        missing_features=cfg.get("missing_features", "error"),
    )

    config_sha = hashlib.sha256(cfg_bytes).hexdigest()
    run_id = make_run_id("train", config_sha)
    split_meta = {k: v for k, v in split_info.items() if k != "partitions"} | {
        p: {kk: vv for kk, vv in d.items() if kk != "slide_ids"} for p, d in split_info["partitions"].items()
    }

    output = run_training(
        ctx,
        train_ids=split.train,
        val_ids=split.val,
        eval_sets={"train": split.train, "val": split.val},
        out_dir=run_dir,
        model_id=cfg["model_id"],
        training_meta={"run_dir": run_dir.name, "split": split_meta},
    )
    contract = output.contract
    device = output.report["device"]["device"]

    # ---- held-out test gate (D-43) -----------------------------------------------
    test_metrics: dict[str, Any] | None = None
    test_preds: list[dict[str, Any]] = []
    refusal: TestAccessRefused | None = None
    if split.test:
        status, access, grant, refusal = _test_gate(
            task.task_id, list(split.test), weights_sha256=contract.weights_sha256, run_id=run_id,
            provenance=provenance,
        )
        if grant is not None:
            test_metrics, test_preds = evaluate_ids(ctx, output.model, split.test, device=device)
            write_test_access_record(run_dir, grant)
    else:
        status, access = "no_test_set", {
            "status": "no_test_set", "count": 0, "access_index": None, "is_new": False,
            "test_set_sha256": None, "lock_file_rel": None, "reason_code": None,
        }
    if status == "locked_not_evaluated":
        print("NOTE: the held-out test set was not evaluated (real data, first access needs --confirm-test-access).")
    print(access_count_line(access["count"]))

    metrics = {
        "train": output.metrics["train"],
        "val": output.metrics["val"],
        "test": test_metrics,
        "note": "train = fit to training data (not generalization); val = model selection; "
                "test = held-out, evaluated once after selection.",
    }
    predictions = {"train": output.predictions["train"], "val": output.predictions["val"], "test": test_preds}
    report = {
        "schema": REPORT_SCHEMA,
        "run": run_dir.name,
        "provenance": provenance,
        "task": public_task_dict(task),
        "dataset": dataset.summary(),
        "split": split_info,
        "feature_selection": output.report["feature_selection"],
        "encoder": contract.encoder,
        "encoders": output.report["encoders"],
        "architecture": output.report["architecture"],
        "patch_extraction": contract.patch_extraction,
        "model_config": output.report["model_config"],
        "training_config": output.report["training_config"],
        "device": output.report["device"],
        "history": output.history,
        "best_epoch": output.best_epoch,
        "selection_metric": output.report["selection_metric"],
        "class_weights_note": output.report["class_weights_note"],
        "metrics": metrics,
        "predictions": predictions,
        "test_access": {k: v for k, v in access.items() if k != "reason_code"} | {"status": status},
        "warnings": dataset.warnings + split.warnings,
        "software": software_versions(),
        "checkpoint": f"checkpoint/{contract.model_id}",
    }
    (run_dir / "report.json").write_text(json.dumps(report, indent=2))

    write_run_manifest(
        run_dir,
        run_id=run_id,
        kind="train",
        honesty_level=honesty_level_for(provenance),
        config_path=cfg_path,
        config_sha256=config_sha,
        data={"task_id": task.task_id, "dataset_sha256": dataset.sha256, "source": task.dataset_manifest.name},
        split={
            "kind": "single",
            "sha256": hashlib.sha256(split_bytes).hexdigest(),
            "test_set_sha256": access["test_set_sha256"],
        },
        models=[{"model_id": contract.model_id, "role": "trained", "weights_sha256": contract.weights_sha256}],
        encoders=output.report["encoders"],
        seeds={"split": split.seed, "training": training_config.seed},
        gpu_lease=None,
        test_access={"status": status, "test_access_count": access["count"],
                     "test_set_sha256": access["test_set_sha256"]},
    )

    print(json.dumps({
        "run_dir": str(run_dir),
        "best_epoch": output.best_epoch,
        "val": _headline(metrics["val"]),
        "test": _headline(test_metrics),
        "test_access": report["test_access"],
        "resolved_paths": resolved_paths_summary(run_dir=run_dir, gpu_lock=gpu_lock_path()),
    }, indent=2))
    if refusal is not None and status == "refused":
        print(json.dumps({"error": "test_access_refused", "reason": access["reason_code"],
                          "message": str(refusal)}), file=sys.stderr)
        return EXIT_TEST_REFUSED
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True, type=Path)
    args = ap.parse_args(argv)
    try:
        return _run(args)
    except CliError as exc:
        print(json.dumps(exc.payload) if exc.payload is not None else str(exc), file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    sys.exit(main())
