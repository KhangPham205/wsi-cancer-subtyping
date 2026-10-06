"""Checkpoint contract 1.1 (ordered encoders, calibration, training.cv) and the model factory.

Synthetic fixtures only: these tests verify the contract and loading software,
not any classification result.
"""

from __future__ import annotations

import json

import pytest
import torch

from wsi_ai.models import factory
from wsi_ai.models.abmil import ABMIL, ABMILConfig
from wsi_ai.models.checkpoint import (
    CHECKPOINT_JSON,
    SUPPORTED_ARCHITECTURES,
    CheckpointContract,
    CheckpointError,
    load_checkpoint,
    save_checkpoint,
    software_versions,
)

CFG = ABMILConfig(in_dim=32, num_classes=3, hidden_dim=16, attention_dim=8, dropout=0.25)
PATCH = {
    "resolution_mode": "native_level", "output_width": 256, "output_height": 256,
    "target_mpp_x": None, "target_mpp_y": None, "native_level": 0,
}
ENCODER = {
    "encoder_id": "test_tiny_cnn", "encoder_version": "0.0.1",
    "encoder_weights_sha256": "synthetic-test-weights", "preprocessing_fingerprint": "fp123",
}


def make_contract(**kw) -> CheckpointContract:
    base = {
        "model_id": "synthetic_model",
        "model_version": "0.0.1",
        "architecture": "abmil",
        "model_config": CFG.to_dict(),
        "task": {"task_id": "synthetic_task", "task_name": "Synthetic",
                 "label_mapping": {"a": 0, "b": 1, "c": 2}, "num_classes": 3, "prediction_unit": "slide"},
        "embedding_dim": 32,
        "encoder": {**ENCODER},
        "patch_extraction": {**PATCH},
        "feature_algorithm": {"name": "frozen_encoder_patch_features", "version": "1.0.0"},
        "training": {"note": "synthetic fixture"},
        "software": software_versions(),
        "provenance": "synthetic_test_fixture",
    }
    base.update(kw)
    return CheckpointContract(**base)


# --------------------------------------------------------------------------- factory
def test_build_model_abmil_and_unknown_architecture_error():
    model = factory.build_model("abmil", CFG.to_dict())
    assert isinstance(model, ABMIL)
    assert model.config == CFG
    with pytest.raises(CheckpointError, match="Unsupported architecture 'clam_sb'."):
        factory.build_model("clam_sb", CFG.to_dict())


def test_register_architecture_lazy_and_conflict(monkeypatch):
    monkeypatch.setattr(factory, "ARCHITECTURES", dict(factory.ARCHITECTURES))
    # Registering a dotted target must not import it (the module does not exist).
    factory.register_architecture("future_arch", "no_such_pkg.mod:Model", "no_such_pkg.mod:Config")
    assert "future_arch" in factory.supported_architectures()
    # The same targets again are a no-op; different targets are a conflict.
    factory.register_architecture("future_arch", "no_such_pkg.mod:Model", "no_such_pkg.mod:Config")
    with pytest.raises(ValueError):
        factory.register_architecture("future_arch", "other.mod:Model", "other.mod:Config")
    assert factory.ARCHITECTURES["future_arch"] == ("no_such_pkg.mod:Model", "no_such_pkg.mod:Config")


def test_supported_architectures_all_registered():
    registered = factory.supported_architectures()
    assert set(SUPPORTED_ARCHITECTURES) <= set(registered)
    assert "abmil" in registered


def test_load_checkpoint_keeps_architecture_mismatch_message(tmp_path):
    save_checkpoint(tmp_path / "m", make_contract(), ABMIL(CFG))
    meta = json.loads((tmp_path / "m" / CHECKPOINT_JSON).read_text())
    meta["model_config"]["hidden_dim"] = 99
    (tmp_path / "m" / CHECKPOINT_JSON).write_text(json.dumps(meta))
    with pytest.raises(CheckpointError, match="Weights do not match the declared architecture"):
        load_checkpoint(tmp_path / "m", allow_synthetic=True)


def test_load_checkpoint_builds_through_factory(tmp_path, monkeypatch):
    torch.manual_seed(0)
    save_checkpoint(tmp_path / "m", make_contract(), ABMIL(CFG))
    calls: list[str] = []
    real = factory.build_model

    def spy(architecture, model_config):
        calls.append(architecture)
        return real(architecture, model_config)

    monkeypatch.setattr(factory, "build_model", spy)
    _, model = load_checkpoint(tmp_path / "m", allow_synthetic=True)
    assert calls == ["abmil"]
    assert isinstance(model, ABMIL)
