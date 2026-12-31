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


# --------------------------------------------------------------------------- contract 1.1 validation
CFG24 = ABMILConfig(in_dim=24, num_classes=3, hidden_dim=16, attention_dim=8, dropout=0.25)


def part(role: str, dim: int, suffix: str, license_: str | None = None) -> dict:
    return {
        "role": role,
        "encoder_id": f"test_tiny_cnn_{suffix}",
        "encoder_version": "0.0.1",
        "encoder_weights_sha256": f"synthetic-weights-{suffix}",
        "preprocessing_fingerprint": f"fp-{suffix}",
        "embedding_dim": dim,
        "license": license_,
    }


def identity_of(entry: dict) -> dict:
    return {k: entry[k] for k in IDENTITY_KEYS}


def two_part_contract(parts=None, embedding_dim=24, in_dim=24, **kw) -> CheckpointContract:
    parts = parts if parts is not None else [part("part0", 16, "a"), part("part1", 8, "b", "MIT")]
    cfg = ABMILConfig(in_dim=in_dim, num_classes=3, hidden_dim=16, attention_dim=8, dropout=0.25)
    base = {
        "encoders": parts,
        "encoder": identity_of(parts[0]) if parts else {**ENCODER},
        "embedding_dim": embedding_dim,
        "model_config": cfg.to_dict(),
    }
    base.update(kw)
    return make_contract(**base)


def test_v11_two_part_abmil_loads_through_factory(tmp_path):
    torch.manual_seed(0)
    contract = two_part_contract()
    assert contract.validate() == []
    save_checkpoint(tmp_path / "m", contract, ABMIL(CFG24))
    on_disk = json.loads((tmp_path / "m" / CHECKPOINT_JSON).read_text())
    assert [e["role"] for e in on_disk["encoders"]] == ["part0", "part1"]  # contract order, never sorted
    loaded_contract, model = load_checkpoint(tmp_path / "m", allow_synthetic=True)
    assert [e["role"] for e in loaded_contract.encoders] == ["part0", "part1"]
    assert model.config.in_dim == 24
    assert model(torch.randn(5, 24)).logits.shape == (3,)
    assert loaded_contract.to_dict() == contract.to_dict()


def test_v11_encoder_must_equal_encoders0():
    a, b = part("part0", 16, "a"), part("part1", 8, "b")
    assert two_part_contract([a, b]).validate() == []
    for key in IDENTITY_KEYS:
        contract = two_part_contract([a, b])
        contract.encoder = {**identity_of(a), key: "something-else"}
        assert any("encoders[0]" in p for p in contract.validate()), key
    swapped = two_part_contract([b, a])
    swapped.encoder = identity_of(a)  # the legacy mirror still names the old first part
    assert any("encoders[0]" in p for p in swapped.validate())


@pytest.mark.parametrize(
    ("embedding_dim", "in_dim", "valid"),
    [(24, 24, True), (23, 23, False), (25, 25, False), (24, 32, False), (32, 24, False)],
)
def test_v11_dims_must_sum_to_embedding_dim(embedding_dim, in_dim, valid):
    contract = two_part_contract(embedding_dim=embedding_dim, in_dim=in_dim)
    assert (contract.validate() == []) is valid


def test_v11_roles_unique_and_patterned():
    a, b = part("part0", 16, "a"), part("part1", 8, "b")
    assert two_part_contract([a, b]).validate() == []
    assert two_part_contract([a, {**b, "role": "part0"}]).validate()  # duplicate role
    assert two_part_contract([{**a, "role": "Primary"}, b]).validate()  # upper case
    assert two_part_contract([{**a, "role": ""}, b]).validate()  # empty
    assert two_part_contract([{**a, "role": "x" * 33}, b]).validate()  # too long
    assert two_part_contract([{**a, "role": "1part"}, b]).validate()  # must start with a letter
    assert two_part_contract([{**a, "license": 7}, b]).validate()  # str or None only
    assert two_part_contract([{**a, "encoder_version": ""}, b]).validate()  # empty identity string
    assert two_part_contract([{**a, "embedding_dim": 0}, {**b, "embedding_dim": 24}]).validate()
    assert two_part_contract([{k: v for k, v in a.items() if k != "license"}, b]).validate()  # missing key
    with_encoders_empty = make_contract(encoders=[])
    assert with_encoders_empty.validate()  # explicit empty list is invalid, never re-normalised
    assert with_encoders_empty.encoders == []
    assert make_contract(encoders="primary").validate()  # not a list
    assert make_contract(encoders=["primary"]).validate()  # entry not a mapping


@pytest.mark.parametrize("temperature", [0.5, 1, 1000, 1000.0])
def test_calibration_block_accepts_valid_temperatures(temperature):
    calibration = {"method": "temperature", "temperature": temperature, "fitted_on": "val", "notes": "free key"}
    assert make_contract(calibration=calibration).validate() == []
    assert make_contract(calibration=None).validate() == []


@pytest.mark.parametrize(
    "calibration",
    [
        {"method": "temperature", "temperature": 0, "fitted_on": "val"},
        {"method": "temperature", "temperature": -1, "fitted_on": "val"},
        {"method": "temperature", "temperature": 1000.0001, "fitted_on": "val"},
        {"method": "temperature", "temperature": float("nan"), "fitted_on": "val"},
        {"method": "temperature", "temperature": float("inf"), "fitted_on": "val"},
        {"method": "temperature", "temperature": True, "fitted_on": "val"},
        {"method": "temperature", "temperature": 10**400, "fitted_on": "val"},
        {"method": "temperature", "temperature": "1.0", "fitted_on": "val"},
        {"method": "temperature", "fitted_on": "val"},
        {"method": "platt", "temperature": 1.0, "fitted_on": "val"},
        {"method": "temperature", "temperature": 1.0},
        {"method": "temperature", "temperature": 1.0, "fitted_on": ""},
        {"method": "temperature", "temperature": 1.0, "fitted_on": 3},
        "temperature",
    ],
)
def test_calibration_block_validated(calibration):
    assert make_contract(calibration=calibration).validate()


def test_training_cv_requires_split_sha():
    def with_cv(cv):
        return make_contract(training={"note": "x", "cv": cv})

    assert with_cv({"cv_split_sha256": "ab"}).validate()
    assert with_cv({"cv_split_sha256": "A" * 64}).validate()  # lower-case hex only
    assert with_cv({"cv_split_sha256": "g" * 64}).validate()
    assert with_cv({"folds": 5}).validate()  # present but without the sha
    assert with_cv("not a mapping").validate()
    assert with_cv({"cv_split_sha256": "ab" * 32, "folds": 5}).validate() == []
    assert make_contract().validate() == []  # an absent training.cv is valid


def test_unknown_format_version_rejected():
    problems = make_contract(format_version="1.3").validate()
    assert "Unsupported checkpoint format_version '1.3'." in problems


def test_v10_validation_does_not_apply_11_rules():
    # A 1.0 contract has no encoders to check; the Phase 3 rules alone apply.
    contract = CheckpointContract.from_dict(phase3_checkpoint_json())
    contract.embedding_dim = 32
    assert contract.validate() == []


def test_contract_and_factory_import_without_torch():
    import subprocess
    import sys

    code = (
        "import sys, wsi_ai.models, wsi_ai.models.checkpoint, wsi_ai.models.factory;"
        "sys.exit(1 if 'torch' in sys.modules else 0)"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr


def test_validate_returns_errors_for_malformed_json_values(tmp_path):
    literal = phase3_checkpoint_json()
    literal["task"]["num_classes"] = "not-a-number"
    errors = CheckpointContract.from_dict(json.loads(json.dumps(literal))).validate()
    assert errors

    literal = phase3_checkpoint_json()
    literal["encoder"] = ["not", "a", "dict"]
    errors = CheckpointContract.from_dict(json.loads(json.dumps(literal))).validate()
    assert any("encoder must be a mapping" in e for e in errors)

    from wsi_ai.models.checkpoint import CHECKPOINT_JSON, CheckpointError, read_contract

    (tmp_path / CHECKPOINT_JSON).write_text(json.dumps(literal))
    with pytest.raises(CheckpointError):
        read_contract(tmp_path)


@pytest.mark.parametrize("fitted_on", ["test", "Test_Set", "heldout_test"])
def test_calibration_fitted_on_test_rejected(fitted_on):
    contract = make_contract()
    contract.calibration = {"method": "temperature", "temperature": 1.0, "fitted_on": fitted_on}
    assert any("fitted_on" in e for e in contract.validate())
    contract.calibration = {"method": "temperature", "temperature": 1.0, "fitted_on": "pooled_oof_logits"}
    assert contract.validate() == []
