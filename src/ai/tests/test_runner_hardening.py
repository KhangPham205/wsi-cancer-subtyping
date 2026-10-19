"""Hardening of the shared training seam (07-16): 05-REVIEW WR-05 and WR-02, RESEARCH C-04.

Everything runs on SYNTHETIC feature caches; passing these tests shows refusals and error mapping,
not classification performance.
"""

from __future__ import annotations

import json

import numpy as np
import pytest
from test_training_runner import (
    TEST,
    TRAIN,
    VAL,
    build_world,
    make_ctx,
    selector,
)

from wsi_ai.evaluation.metrics import (
    NonFiniteProbabilitiesError,
    classification_metrics,
)
from wsi_ai.models.checkpoint import CheckpointError, load_checkpoint, read_contract
from wsi_ai.tasks.labels import load_labeled_dataset
from wsi_ai.tasks.splits import PatientLeakageError
from wsi_ai.training.runner import TrainingDivergedError, run_training

CALIBRATION = {
    "method": "temperature",
    "temperature": 1.7,
    "fitted_on": "pooled_oof_logits",
    "n_predictions": 12,
    "repeats": 3,
    "log_t_bounds": [-3.0, 3.0],
    "source_run_id": "synthetic",
    "after_crossfit": {"brier": 0.1, "ece_em5": 0.05, "nll": 0.3},
    "note": "T from CV fold models applied to the refit model (approximation)",
}


def _share_patient(tmp_path, task, ids, a: int, b: int):
    """Re-label slide ``b`` so it belongs to the same patient as slide ``a`` and reload the dataset."""
    csv = tmp_path / "labels.csv"
    text = csv.read_text().replace(f",P{b},", f",P{a},")
    csv.write_text(text)
    return load_labeled_dataset(csv, task)


def _run(ctx, ids, tmp_path, *, eval_sets, **kw):
    return run_training(
        ctx, train_ids=ids[TRAIN], val_ids=ids[VAL], eval_sets=eval_sets,
        out_dir=tmp_path / "run", model_id="seam_model", log=lambda s: None, **kw,
    )


# --------------------------------------------------------------------------- #
# WR-05: patient-level leakage across train / val / evaluation sets
# --------------------------------------------------------------------------- #
def test_run_training_refuses_patient_overlap(tmp_path):
    task, _, processed, ids = build_world(tmp_path)
    # slide 20 (val) now belongs to patient P0, whose other slide (0) is in train
    ds = _share_patient(tmp_path, task, ids, 0, 20)
    ctx = make_ctx(task, ds, processed, [selector("enc_a")])
    with pytest.raises(PatientLeakageError) as ei:
        _run(ctx, ids, tmp_path, eval_sets={"val": ids[VAL]})
    msg = str(ei.value)
    assert "pat_" in msg
    assert not any(sid in msg for sid in ids)
    assert "P0" not in msg.replace("pat_", "")
    assert not (tmp_path / "run").exists()


def test_run_training_refuses_patient_overlap_with_eval_set(tmp_path):
    task, _, processed, ids = build_world(tmp_path)
    # slide 26 (distinct eval set) now belongs to patient P0, whose other slide (0) is in train
    ds = _share_patient(tmp_path, task, ids, 0, 26)
    ctx = make_ctx(task, ds, processed, [selector("enc_a")])
    with pytest.raises(PatientLeakageError) as ei:
        _run(ctx, ids, tmp_path, eval_sets={"outer_val": ids[TEST]})
    assert not any(sid in str(ei.value) for sid in ids)
    assert not (tmp_path / "run").exists()

    # the same ids passed as an exact copy of val are a copy, not a distinct partition: accepted
    task2, ds2, processed2, ids2 = build_world(tmp_path / "ok")
    out = _run(
        make_ctx(task2, ds2, processed2, [selector("enc_a")]),
        ids2, tmp_path / "ok", eval_sets={"train": ids2[TRAIN], "inner_val": ids2[VAL]},
    )
    assert set(out.metrics) == {"train", "inner_val"}


# --------------------------------------------------------------------------- #
# C-04: calibration carried end to end through the one checkpoint write
# --------------------------------------------------------------------------- #
def test_run_training_saves_calibration_block(tmp_path):
    task, ds, processed, ids = build_world(tmp_path)
    ctx = make_ctx(task, ds, processed, [selector("enc_a")])
    out = _run(ctx, ids, tmp_path, eval_sets={"val": ids[VAL]}, calibration=CALIBRATION)
    saved = json.loads((out.checkpoint_dir / "checkpoint.json").read_text())
    assert saved["calibration"] == CALIBRATION
    assert saved["format_version"] == "1.1"
    assert read_contract(out.checkpoint_dir).calibration == CALIBRATION
    loaded = load_checkpoint(out.checkpoint_dir, allow_synthetic=True)
    assert loaded is not None  # weights sha verified on load


def test_run_training_refuses_test_fitted_calibration(tmp_path):
    task, ds, processed, ids = build_world(tmp_path)
    ctx = make_ctx(task, ds, processed, [selector("enc_a")])
    bad = {**CALIBRATION, "fitted_on": "held_out_test_logits"}
    with pytest.raises(CheckpointError):
        _run(ctx, ids, tmp_path, eval_sets={"val": ids[VAL]}, calibration=bad)
    assert not (tmp_path / "run" / "checkpoint").exists()


def test_run_training_without_calibration_unchanged(tmp_path):
    task, ds, processed, ids = build_world(tmp_path)
    ctx = make_ctx(task, ds, processed, [selector("enc_a")])
    out = _run(ctx, ids, tmp_path, eval_sets={"val": ids[VAL]})
    saved = json.loads((out.checkpoint_dir / "checkpoint.json").read_text())
    # contract 1.1 has always written the key as null when uncalibrated (test_checkpoint_v11); that
    # shape must not change when the kwarg is omitted
    assert "calibration" in saved and saved["calibration"] is None
    assert saved["format_version"] == "1.1"
    assert out.contract.calibration is None
    assert read_contract(out.checkpoint_dir).calibration is None


# --------------------------------------------------------------------------- #
# WR-02: divergence is a named failure
# --------------------------------------------------------------------------- #
def test_non_finite_probabilities_error_is_value_error():
    probs = np.array([[0.5, 0.5], [float("nan"), 0.2]])
    with pytest.raises(NonFiniteProbabilitiesError) as ei:
        classification_metrics([0, 1], probs, ["a", "b"])
    assert isinstance(ei.value, ValueError)
    assert "non-finite" in str(ei.value)


def test_run_training_maps_divergence(tmp_path, monkeypatch):
    from wsi_ai.training import trainer

    def boom(*args, **kwargs):
        raise NonFiniteProbabilitiesError("y_prob contains non-finite values (NaN/inf); refusing to compute metrics.")

    monkeypatch.setattr(trainer, "classification_metrics", boom)
    task, ds, processed, ids = build_world(tmp_path)
    ctx = make_ctx(task, ds, processed, [selector("enc_a")])
    with pytest.raises(TrainingDivergedError) as ei:
        _run(ctx, ids, tmp_path, eval_sets={"val": ids[VAL]})
    assert isinstance(ei.value, RuntimeError) and not isinstance(ei.value, ValueError)
    assert ei.value.stage == "training"
    assert not any(sid in str(ei.value) for sid in ids)
    assert not (tmp_path / "run" / "checkpoint").exists()
