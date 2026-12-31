"""Register the ABMIL of the fixed-split comparison (P1) as the application's default model.

The comparison trained ABMIL, a no-mixer control and Bi-Mamba once each on one fixed split (117 training, 40 validation
and 80 test slides), locked the checkpoints, then scored the test part. ABMIL had already been selected by the
Phase 19 cross-validation. This script reads those downloaded outputs, checks that they belong together by SHA-256,
renames the weights to the ``abmil`` architecture (the network is the same function: one gated attention map and one
linear head), fits a temperature on development slides the checkpoint has not seen, and writes checkpoint plus card.

It never scores a test slide: the held-out numbers come from the stored predictions of the one recorded scoring run.
Undo: delete the model's directory in the registry; the previous default is used again.

Exit codes: 0 registered (or a dry run passed), 3 the model exists, 7 an input or the card was refused.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import torch

from wsi_ai.datasets.tcga_nsclc import GDC_CITATION, TCGA_ACKNOWLEDGEMENT
from wsi_ai.evaluation import wording
from wsi_ai.evaluation.calibration import apply_temperature, calibration_summary, fit_temperature
from wsi_ai.evaluation.metrics import binary_auroc
from wsi_ai.evaluation.stats import cluster_bootstrap
from wsi_ai.evaluation.uncertainty import wilson_interval
from wsi_ai.features.encoder_specs import get_encoder_spec
from wsi_ai.models import model_card as mc
from wsi_ai.models.abmil import ABMIL, ABMILConfig
from wsi_ai.models.checkpoint import (
    CHECKPOINT_JSON,
    PROVENANCE_TRAINED,
    CheckpointContract,
    load_checkpoint,
    save_checkpoint,
    software_versions,
)
from wsi_ai.runtime.paths import models_dir
from wsi_ai.tasks.task_config import load_task_config

MODEL_ID = "tcga_nsclc_p1_abmil_phikonv2_v1"
CLASSES = ["LUAD", "LUSC"]
HIDDEN, ATTENTION, DROPOUT = 256, 128, 0.25
CV_UNITS = 15
#: The Bi-Mamba run scored the same 80 slides before the run that scored ABMIL: the test part was opened twice.
TEST_ACCESS_COUNT = 2
BOOTSTRAP_METHOD = "patient-cluster stratified bootstrap, B=10000, percentile"
TASK_CONFIG = Path(__file__).resolve().parent / "configs" / "tcga_nsclc_luad_lusc.yaml"
RENAMES = (("head.v.", "attention_v."), ("head.u.", "attention_u."), ("head.att.", "attention_w."),
           ("head.classifier.", "classifier."))


class Refused(Exception):
    """An input that does not support the registration."""


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise Refused(message)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _rows(path: Path) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def load_fixed_split_model(path: Path) -> ABMIL:
    """The trained network as the application's ``abmil`` (same weights, other names), in eval mode."""
    saved = torch.load(path, map_location="cpu", weights_only=True)
    config = saved["config"]
    _require(saved["classes"] == CLASSES, "the checkpoint has other classes.")
    _require(
        (config["input_dim"], config["num_classes"], config["d_model"], config["attention_dim"], config["dropout"])
        == (1024, 2, HIDDEN, ATTENTION, DROPOUT),
        "the checkpoint has another network size.",
    )
    state = {}
    for name, tensor in saved["model"].items():
        for old, new in RENAMES:
            name = name.replace(old, new)
        state[name] = tensor
    model = ABMIL(ABMILConfig(1024, 2, HIDDEN, ATTENTION, DROPOUT, gated=True))
    model.load_state_dict(state, strict=True)
    return model.eval()


def _held_out(test_run: Path, weights_sha256: str, n_institutions: int) -> dict[str, Any]:
    """The evaluated block from the stored test predictions; the ROC-AUC must equal the recorded result."""
    result = _json(test_run / "comparison.json")["models"]["abmil"]
    rows = _rows(test_run / "test_predictions.csv")
    y = np.array([int(r["y"]) for r in rows])
    p = np.array([float(r["p_abmil"]) for r in rows])
    _require(abs(binary_auroc(y, p)[0] - result["roc_auc"]) < 1e-9, "the test predictions do not give the recorded ROC-AUC.")
    right = (p >= 0.5).astype(int) == y

    def entry(statistic: Any) -> dict[str, Any]:
        b = cluster_bootstrap(statistic, [r["key"] for r in rows], strata=[int(v) for v in y])
        return {"value": round(b.value, 4), "ci95": [round(b.ci_low, 4), round(b.ci_high, 4)],
                "ci_method": BOOTSTRAP_METHOD, "reason": None}

    metrics = {
        "roc_auc": {"value": result["roc_auc"], "ci95": [round(v, 4) for v in result["roc_auc_ci95"]],
                    "ci_method": BOOTSTRAP_METHOD, "reason": None},
        "balanced_accuracy": entry(lambda i: float(np.mean([right[i][y[i] == c].mean() for c in (0, 1)]))),
        "accuracy": entry(lambda i: float(right[i].mean())),
        "brier": {"before_t": entry(lambda i: float(((p[i] - y[i]) ** 2).mean()))},
    }
    metrics["accuracy"]["wilson95"] = [round(v, 4) for v in wilson_interval(int(right.sum()), len(rows))[0]]
    metrics["roc_auc"]["value"] = round(result["roc_auc"], 4)
    lo, hi = metrics["roc_auc"]["ci95"]
    by_hospital = ", ".join(f"{v['roc_auc']:.2f} (n = {v['n']})" for v in result["by_hospital"].values())
    digest = _sha(test_run / "comparison.json")
    label = wording.held_out_label(len(rows), n_institutions, TEST_ACCESS_COUNT)
    return {
        "status": mc.HELD_OUT_EVALUATED_STATUS,
        "label": label,
        "text": f"Held-out test (site-disjoint; {len(rows)} patients, {n_institutions} institutions; test accessed "
                f"{TEST_ACCESS_COUNT} time(s)): ROC-AUC {metrics['roc_auc']['value']:.2f} (95 % CI {lo:.2f}–{hi:.2f})",
        "test_access_count": TEST_ACCESS_COUNT,
        "rerun_count": 0,
        "evaluated_at": "2026-12-27T23:23:12Z",
        "test_run_id": f"20261227-2323_heldout_{digest[:8]}",
        "member_weights_sha256_prefix": weights_sha256[:12],
        "n_patients": len(rows),
        "n_slides": len(rows),
        "n_institutions": n_institutions,
        "class_counts": {name: int((y == i).sum()) for i, name in enumerate(CLASSES)},
        "metrics": metrics,
        "comparison_note": "The first access scored another model (Bi-Mamba) on the same slides. ABMIL was scored once.",
        "small_n_note": "Not the test set of the V0 and V4 models, so the held-out numbers cannot be compared with theirs.",
        "shortcut_review": {"note": (
            "No scanner or magnification review was done for this test set. Known risks: the encoder was pretrained on data "
            f"that includes TCGA, and only {n_institutions} institutions are represented (ROC-AUC {by_hospital})."
        )},
        "attention_checks": None,
        "attention_checks_reason": "The fixed-split comparison did not include them.",
    }


def _calibration(app_check: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Temperature fitted on unseen development slides cut by this application, and the check's own result."""
    unseen = [s for s in app_check["slides"] if not s["possibly_seen"]]
    logits = np.array([s["logits"] for s in unseen])
    y = np.array([s["y"] for s in unseen])
    fit = fit_temperature(logits, y)
    _require(not fit.at_bound and fit.temperature is not None, "the temperature is at its fitting bound.")
    order = np.random.default_rng(1337).permutation(len(y))
    crossfit = np.zeros((len(y), 2))
    for k in range(5):
        held = order[k::5]
        rest = np.setdiff1d(order, held)
        crossfit[held] = apply_temperature(logits[held], fit_temperature(logits[rest], y[rest]).temperature)
    raw = apply_temperature(logits, 1.0)
    before, after = calibration_summary(y, raw), calibration_summary(y, crossfit)
    keys = ("brier", "ece_em5", "nll")
    auc = cluster_bootstrap(lambda i: binary_auroc(y[i], raw[i, 1])[0], range(len(unseen)), strata=[int(v) for v in y])
    check = {
        "n_slides": len(unseen),
        "roc_auc": round(auc.value, 4),
        "roc_auc_ci95": [round(auc.ci_low, 4), round(auc.ci_high, 4)],
        "accuracy": round(float((raw.argmax(1) == y).mean()), 4),
    }
    changed = ", ".join(f"{name} {before[k]:.3f} before and {after[k]:.3f} after"
                        for name, k in (("Brier", "brier"), ("ECE (5 equal-mass bins)", "ece_em5"), ("NLL", "nll")))
    return {
        "method": "temperature",
        "temperature": fit.temperature,
        "fitted_on": "development_slides_unseen_by_checkpoint",
        "n_predictions": len(unseen),
        "log_t_bounds": [-3.0, 3.0],
        "at_bound": False,
        "before": {k: before[k] for k in keys},
        "after_crossfit": {k: after[k] for k in keys},
        "qualification": (
            f"Temperature scaling was fitted on {len(unseen)} development slides this model was not trained or selected on, "
            f"with patches cut by this application. Cross-fitted (5 folds) it changed {changed} (lower is better)."
        ),
        "note": mc.BRIER_NOTE,
    }, check


def build(args: argparse.Namespace, workdir: Path) -> tuple[CheckpointContract, dict[str, Any], Path]:
    best = args.train_run / "abmil" / "model" / "best.pt"
    locked = _json(args.train_run / "locked_models.json")
    result = _json(args.test_run / "comparison.json")
    cv = _json(args.cv_summary)
    app_check = _json(args.app_check)
    _require(locked["models"]["abmil"]["checkpoint_sha256"] == _sha(best), "best.pt is not the locked ABMIL checkpoint.")
    _require(locked["protocol_sha256"] == result["protocol_sha256"], "the training and test runs have different protocols.")
    _require(cv.get("variant") == "P1" and cv.get("n_units_completed") == CV_UNITS and cv.get("test_access_count") == 0,
             "the CV summary is not the complete P1 run without test access.")
    _require(app_check.get("schema") == "fixed-split-app-check/1", "the application check has another schema.")

    slides = [r for r in _rows(args.slides) if r["usable"] == "True"]
    part = {s: [r for r in slides if r["split"] == s] for s in ("train", "validation", "test")}
    hospitals = {s: {r["hospital"] for r in rows} for s, rows in part.items()}
    _require(not hospitals["test"] & (hospitals["train"] | hospitals["validation"]), "the test part shares an institution.")
    counts = {s: {c: sum(r["label"] == c for r in rows) for c in CLASSES} for s, rows in part.items()}

    model = load_fixed_split_model(best)
    calibration, check = _calibration(app_check)
    spec = get_encoder_spec("phikon_v2")
    encoder = {
        "encoder_id": spec.encoder_id, "encoder_version": spec.encoder_version,
        "encoder_weights_sha256": spec.weights_sha256_prefix, "preprocessing_fingerprint": spec.preprocessing.fingerprint(),
    }
    task = load_task_config(TASK_CONFIG).to_dict()
    label_source = "Class labels of the anonymised SE374 course dataset (TCGA lung slides); not re-checked against GDC."
    task.update(dataset_manifest="se374_fixed_split", label_source=label_source, extra={})
    trained = locked["models"]["abmil"]
    fixed_split = {
        "comparison_protocol_sha256": locked["protocol_sha256"],
        "source_checkpoint_sha256": trained["checkpoint_sha256"],
        "train_slides": len(part["train"]), "validation_slides": len(part["validation"]), "test_slides": len(part["test"]),
        "seed": 42, "learning_rate": 1e-4, "weight_decay": 1e-4, "best_epoch": trained["best_epoch"],
        "epoch_rule": "lowest validation loss", "training_runs": 1,
        "training_patches": "TRIDENT, GrandQC tissue mask, 256 px at 20x",
    }
    contract = CheckpointContract(
        model_id=MODEL_ID, model_version="1.0.0", architecture="abmil", model_config=model.config.to_dict(), task=task,
        embedding_dim=1024, encoder=encoder,
        patch_extraction={"resolution_mode": "target_mpp", "output_width": 256, "output_height": 256,
                          "target_mpp_x": 0.5, "target_mpp_y": 0.5, "native_level": None},
        feature_algorithm={"name": "frozen_encoder_patch_features", "version": "1.0.0"},
        training={"dataset": {"source": "se374_fixed_split", "num_slides": len(part["train"]), "class_counts": counts["train"]},
                  "selection_metric": "val_loss", "best_epoch": trained["best_epoch"], "fixed_split": fixed_split},
        software={**software_versions(), "trained_with_torch": locked["torch"]},
        provenance=PROVENANCE_TRAINED, created_at="2026-12-27T10:03:00Z", calibration=calibration,
    )
    directory = workdir / MODEL_ID
    save_checkpoint(directory, contract, model)
    contract, _ = load_checkpoint(directory)

    encoders = mc._encoders_block(contract, v11=True)
    skip = (mc._LR_REPEAT0_LIMITATION, mc._TEMPERATURE_TRANSFER_LIMITATION)
    roc = cv["metrics"]["roc_auc"]
    card = {
        "schema": mc.MODEL_CARD_SCHEMA_1_2,
        "model": mc._model_block(contract, _sha(directory / CHECKPOINT_JSON), None, None, v11=True),
        "encoders": encoders,
        "task": {
            "task_id": task["task_id"], "task_name": task["task_name"], "class_names": contract.class_names,
            "class_display_names": None, "vi_status": "UNVERIFIED",
            "scope_statement": {"en": mc.SCOPE_STATEMENT_EN, "vi": None},
        },
        "training_data": {
            "dataset": "SE374 fixed split (anonymised)", "source": "TCGA-LUAD + TCGA-LUSC", "gdc_data_release": None,
            "label_source": label_source, "n_patients": counts["train"], "n_slides": len(part["train"]),
            "n_institutions": len(hospitals["train"]),
            "acknowledgement": TCGA_ACKNOWLEDGEMENT, "gdc_citation": GDC_CITATION,
        },
        "protocol": {"fixed_split": fixed_split, "application_check": check},
        "cv_estimate": {
            "metric": "roc_auc", "mean": roc["mean"], "sd": roc["sd"], "ci95": roc["ci95"], "ci_method": roc["ci_method"],
            "J": CV_UNITS,
            "label": "model-selection estimate of this architecture and encoder on 120 development slides, not of this checkpoint",
        },
        "metrics": {"cv": cv["metrics"]},
        "calibration": calibration,
        "confidence_bands": None,
        "honesty_level": mc.HONESTY_TRAINED,
        "honesty_note": f"CV model-selection estimate; {mc.HELD_OUT_HONESTY_CLAUSE}",
        "limitations": [item for item in mc._limitations(contract, encoders) if item not in skip] + [
            "This checkpoint comes from one training run on one split; the cross-validation estimate describes the same "
            "architecture and encoder trained on other slides.",
            "It was trained on patches cut by another tool. On {n_slides} development slides it had not seen, with patches cut by "
            "this application, ROC-AUC was {roc_auc:.3f} (95 % CI {lo:.3f}–{hi:.3f}).".format(
                lo=check["roc_auc_ci95"][0], hi=check["roc_auc_ci95"][1], **check),
            "The Phikon-v2 encoder was pretrained on data that includes TCGA, so results on TCGA slides may be optimistic.",
        ],
        "provenance": {
            "cv_run_id": "phase19_p1_cv", "refit_run_id": "se374_fixed_compare_train_v1",
            # "refit" is the run that produced the registered weights; here that is the fixed-split training run.
            "run_honesty_levels": {"cv": mc.HONESTY_TRAINED, "refit": mc.HONESTY_TRAINED},
        },
        "license_notice": mc.LICENSE_NOTICE_OWKIN_NC,
        "ablation": None,
        "deployment": {
            "status": mc.DEPLOYMENT_DEPLOYED, "variant_id": mc.FIXED_SPLIT_VARIANT,
            "selected_by": mc.DEPLOYED_SELECTED_BY_FIXED_SPLIT, "eval_protocol_sha256": locked["protocol_sha256"],
        },
        "held_out_test": _held_out(args.test_run, contract.weights_sha256, len(hospitals["test"])),
    }
    errors = mc.validate_model_card(card, contract=contract)
    _require(not errors, "invalid card: " + "; ".join(errors))
    (directory / mc.MODEL_CARD_FILE).write_text(json.dumps(card, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    _require(mc.load_model_card(directory) is not None, "the written card does not load next to its checkpoint.")
    return contract, card, directory


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--train-run", type=Path, required=True, help="<train output>/se374_fixed")
    parser.add_argument("--test-run", type=Path, required=True, help="<test output>/se374_fixed (stored predictions)")
    parser.add_argument("--slides", type=Path, required=True, help="slides.csv of the fixed split")
    parser.add_argument("--cv-summary", type=Path, required=True, help="summary.json of the P1 cross-validation")
    parser.add_argument("--app-check", type=Path, required=True, help="output of fixed_split_app_check.py")
    parser.add_argument("--models-dir", type=Path, default=None)
    parser.add_argument("--dry-run", action="store_true", help="run every check and print the card, write nothing")
    args = parser.parse_args(argv)
    root = args.models_dir or models_dir()
    target = root / MODEL_ID
    if target.exists():
        print(f"Refusing to overwrite existing model '{MODEL_ID}'.", file=sys.stderr)
        return 3
    try:
        with tempfile.TemporaryDirectory() as scratch:
            contract, card, directory = build(args, Path(scratch))
            if args.dry_run:
                print(json.dumps(card, indent=2, ensure_ascii=False))
                return 0
            root.mkdir(parents=True, exist_ok=True)
            staging = root / f".{MODEL_ID}.tmp"
            shutil.rmtree(staging, ignore_errors=True)
            shutil.copytree(directory, staging)
            staging.rename(target)
    except (Refused, OSError, KeyError, ValueError) as exc:
        print(f"Refusing to register: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 7
    print(f"Registered {MODEL_ID}, weights {contract.weights_sha256[:12]}")
    print(card["held_out_test"]["text"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
