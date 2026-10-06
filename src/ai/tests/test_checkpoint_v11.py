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


# --------------------------------------------------------------------------- contract 1.1 fields
PHASE3_KEYS = {
    "model_id", "model_version", "architecture", "model_config", "task", "embedding_dim", "encoder",
    "patch_extraction", "feature_algorithm", "training", "software", "provenance", "weights_file",
    "weights_sha256", "created_at", "format_version", "notes", "extra",
}
NEW_11_KEYS = {"encoders", "feature_composition", "calibration"}
IDENTITY_KEYS = ("encoder_id", "encoder_version", "encoder_weights_sha256", "preprocessing_fingerprint")


def phase3_checkpoint_json() -> dict:
    """A literal Phase 3 (format 1.0) checkpoint.json, exactly as Phase 3 wrote it."""
    return {
        "model_id": "phase3_model",
        "model_version": "1.0.0",
        "architecture": "abmil",
        "model_config": {"in_dim": 32, "num_classes": 3, "hidden_dim": 16, "attention_dim": 8,
                         "dropout": 0.25, "gated": True},
        "task": {"task_id": "synthetic_task", "task_name": "Synthetic",
                 "label_mapping": {"a": 0, "b": 1, "c": 2}, "num_classes": 3, "prediction_unit": "slide"},
        "embedding_dim": 32,
        "encoder": {"encoder_id": "test_tiny_cnn", "encoder_version": "0.0.1",
                    "encoder_weights_sha256": "synthetic-test-weights", "preprocessing_fingerprint": "fp123"},
        "patch_extraction": {"resolution_mode": "native_level", "output_width": 256, "output_height": 256,
                             "target_mpp_x": None, "target_mpp_y": None, "native_level": 0},
        "feature_algorithm": {"name": "frozen_encoder_patch_features", "version": "1.0.0"},
        "training": {"selection_metric": "val_macro_f1"},
        "software": {"python": "3.12.0", "torch": "2.0.0", "numpy": "2.0.0", "wsi_ai": "0.1.0"},
        "provenance": "trained_on_labeled_data",
        "weights_file": "model_weights.pt",
        "weights_sha256": "0" * 64,
        "created_at": "2026-09-01T00:00:00Z",
        "format_version": "1.0",
        "notes": None,
        "extra": {},
    }


def test_v10_literal_fixture_loads_validates_and_serialises_without_new_keys():
    literal = phase3_checkpoint_json()
    contract = CheckpointContract.from_dict(json.loads(json.dumps(literal)))
    assert contract.format_version == "1.0"
    assert contract.validate() == []
    assert contract.to_dict() == literal
    assert set(contract.to_dict()) == PHASE3_KEYS
    # In memory a normalised primary entry is still available to consumers.
    assert [e["role"] for e in contract.encoders] == ["primary"]
    assert contract.encoders[0]["encoder_id"] == "test_tiny_cnn"


def test_v11_single_part_roundtrip_normalised_encoders():
    contract = make_contract()
    assert contract.format_version == "1.1"
    data = contract.to_dict()
    assert data["encoders"] == [{
        "role": "primary", **ENCODER, "embedding_dim": 32, "license": None,
    }]
    assert data["feature_composition"] == "concat_in_encoder_order"
    assert data["calibration"] is None
    assert contract.validate() == []
    again = CheckpointContract.from_dict(json.loads(json.dumps(data)))
    assert again.to_dict() == data


def test_v11_known_encoder_gets_its_licence_from_specs():
    from wsi_ai.features.encoder_specs import ENCODER_SPECS

    spec = ENCODER_SPECS["resnet50_trunc_imagenet"]
    encoder = {
        "encoder_id": spec.encoder_id, "encoder_version": spec.encoder_version,
        "encoder_weights_sha256": "a" * 64, "preprocessing_fingerprint": spec.preprocessing.fingerprint(),
    }
    contract = make_contract(encoder=encoder)
    assert contract.encoders[0]["license"] == spec.license


@pytest.mark.parametrize("key", ["encoders", "calibration"])
def test_calibration_or_encoders_rejected_in_v10(key):
    raw = phase3_checkpoint_json()
    raw[key] = [] if key == "encoders" else {"method": "temperature", "temperature": 1.0, "fitted_on": "val"}
    with pytest.raises(CheckpointError, match="1.0"):
        CheckpointContract.from_dict(raw)


def test_summary_encoder_ids_format_calibrated():
    plain = make_contract().summary()
    assert plain["format_version"] == "1.1"
    assert plain["encoder_ids"] == ["test_tiny_cnn"]
    assert plain["calibrated"] is False
    calibration = {"method": "temperature", "temperature": 1.5, "fitted_on": "val"}
    assert make_contract(calibration=calibration).summary()["calibrated"] is True
    assert CheckpointContract.from_dict(phase3_checkpoint_json()).summary()["format_version"] == "1.0"


def test_contract_tolerates_malformed_encoder_in_post_init():
    contract = make_contract(encoder={"encoder_id": "x"})
    assert contract.encoders is not None and contract.encoders[0]["encoder_id"] == "x"
    assert contract.encoders[0]["license"] is None  # unknown encoder id
    problems = contract.validate()
    assert any("encoder.encoder_version" in p for p in problems)


def test_to_dict_v10_exact_key_set():
    contract = make_contract(format_version="1.0")
    assert set(contract.to_dict()) == PHASE3_KEYS
    # Even when the 1.1 fields were populated in code, a 1.0 file never carries them.
    contract.calibration = {"method": "temperature", "temperature": 1.0, "fitted_on": "val"}
    assert not NEW_11_KEYS & set(contract.to_dict())
    assert NEW_11_KEYS <= set(make_contract().to_dict())


def test_writer_default_is_valid_11_primary_role():
    """A contract built the way experiments/train_mil.py builds it (no format_version, no encoders)."""
    contract = CheckpointContract(
        model_id="trained_model",
        model_version="1.0.0",
        architecture="abmil",
        model_config=CFG.to_dict(),
        task={"task_id": "t", "task_name": "T", "label_mapping": {"a": 0, "b": 1, "c": 2},
              "num_classes": 3, "prediction_unit": "slide"},
        embedding_dim=32,
        encoder={**ENCODER},
        patch_extraction={**PATCH},
        feature_algorithm={"name": "frozen_encoder_patch_features", "version": "1.0.0"},
        training={"selection_metric": "val_macro_f1"},
        software=software_versions(),
        provenance="trained_on_labeled_data",
    )
    assert contract.format_version == "1.1"
    assert contract.validate() == []
    assert contract.to_dict()["encoders"][0]["role"] == "primary"
