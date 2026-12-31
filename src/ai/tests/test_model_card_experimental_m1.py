"""Experimental M1 card status + recorded scan_backend override (20D-D4, Task 2).

Only synthetic contracts, random weights and synthetic bags are used: nothing here is performance.
"""

from __future__ import annotations

import copy
import json

import numpy as np
import pytest

from wsi_ai.features.encoder_specs import ENCODER_SPECS
from wsi_ai.inference.predictor import MILPredictor
from wsi_ai.models import model_card as model_card_module
from wsi_ai.models.checkpoint import (
    PROVENANCE_SYNTHETIC,
    PROVENANCE_TRAINED,
    CheckpointContract,
    CheckpointError,
    save_checkpoint,
    software_versions,
)
from wsi_ai.models.context_mil import ContextMILConfig
from wsi_ai.models.coords import grid_coords
from wsi_ai.models.factory import build_model
from wsi_ai.models.model_card import (
    DEPLOYMENT_EXPERIMENTAL,
    HELD_OUT_NOT_EVALUATED,
    HELD_OUT_NOT_EVALUATED_STATUS,
    LICENSE_NOTICE_NC,
    LICENSE_NOTICE_OWKIN_NC,
    SCOPE_STATEMENT_EN,
    validate_model_card,
)
from wsi_ai.models.model_registry import ModelRegistry
from wsi_ai.runtime.device import resolve_device

WEIGHTS_SHA = "a" * 64
PROTOCOL_SHA = "f" * 64

PHIKON_ENCODER = {
    "role": "primary",
    "encoder_id": "phikon_v2",
    "encoder_version": "1.0.0",
    "encoder_weights_sha256": "0" * 64,
    "preprocessing_fingerprint": "9762f2843cec828d",
    "embedding_dim": 1024,
    "license": ENCODER_SPECS["phikon_v2"].license,
}

PATCH = {
    "resolution_mode": "native_level", "output_width": 256, "output_height": 256,
    "target_mpp_x": None, "target_mpp_y": None, "native_level": 0,
}


def _mamba_contract(provenance: str = PROVENANCE_TRAINED, **kw) -> CheckpointContract:
    config = ContextMILConfig(
        in_dim=1024, num_classes=2, hidden_dim=16, attention_dim=8, dropout=0.0,
        mixer="mamba",
        mixer_config={"direction": "bi", "positional_encoding": False, "scan_backend": "kernel"},
        max_full_bag=4096,
    )
    base = dict(
        model_id="exp_m1_test",
        model_version="0.0.1",
        architecture="context_mil",
        model_config=config.to_dict(),
        task={"task_id": "synthetic_task", "task_name": "Synthetic",
              "label_mapping": {"LUAD": 0, "LUSC": 1}, "num_classes": 2, "prediction_unit": "slide"},
        embedding_dim=1024,
        encoder={k: PHIKON_ENCODER[k] for k in (
            "encoder_id", "encoder_version", "encoder_weights_sha256", "preprocessing_fingerprint")},
        encoders=[dict(PHIKON_ENCODER)],
        patch_extraction=dict(PATCH),
        feature_algorithm={"name": "frozen_encoder_patch_features", "version": "1.0.0"},
        training={"refit": {"rule": "fixed_epochs", "weights": "final", "epochs": 2}},
        software=software_versions(),
        provenance=provenance,
        format_version="1.2",
        requires_coords=True,
        coord_unit="grid",
        ordering="hilbert",
        supports_exact_contribution=True,
        permutation_invariant=True,
        calibration={"method": "temperature", "temperature": 1.3, "fitted_on": "pooled_oof_logits"},
        weights_sha256=WEIGHTS_SHA,
    )
    base.update(kw)
    return CheckpointContract(**base)


def _experimental_card(contract: CheckpointContract, **card_kw) -> dict:
    """A trained card for ``contract`` with the experimental deployment block (assembled, not built)."""
    encoders = model_card_module._encoders_block(contract, v11=True)
    required = model_card_module._required_license_notice(encoders, None)
    card = {
        "schema": "model-card/1.1",
        "model": {
            "model_id": contract.model_id,
            "model_version": contract.model_version,
            "created_at": "2026-12-13T00:00:00Z",
            "weights_sha256": contract.weights_sha256,
            "weights_sha256_prefix": contract.weights_sha256[:12],
            "contract_sha256": "b" * 64,
            "variant": None,
            "architecture": contract.architecture,
            "architecture_description": model_card_module.describe_architecture(contract),
            "fusion": None,
        },
        "encoders": encoders,
        "task": {
            "task_id": contract.task.get("task_id"),
            "task_name": contract.task.get("task_name"),
            "class_names": contract.class_names,
            "class_display_names": None,
            "vi_status": "UNVERIFIED",
            "scope_statement": {"en": SCOPE_STATEMENT_EN, "vi": None},
        },
        "training_data": {"dataset": "synthetic"},
        "protocol": {
            "cv": {"note": "synthetic"},
            "refit": {"rule": "fixed_epochs", "weights": "final", "epochs": 2},
        },
        "cv_estimate": {"metric": "roc_auc", "mean": 0.84, "ci95": [0.76, 0.91], "label": "model-selection estimate"},
        "metrics": {},
        "held_out_test": {
            "status": HELD_OUT_NOT_EVALUATED_STATUS,
            "text": HELD_OUT_NOT_EVALUATED,
            "test_access_count": 0,
        },
        "calibration": {"method": "temperature", "temperature": 1.3, "at_bound": False},
        "confidence_bands": None,
        "bias_checks": {},
        "shortcut_review": None,
        "honesty_level": "TRAINED-ON-REAL",
        "honesty_note": "synthetic test assembly",
        "limitations": ["Synthetic test assembly; carries no diagnostic meaning."],
        "provenance": {"run_honesty_levels": {"cv": "TRAINED-ON-REAL", "refit": "TRAINED-ON-REAL"}},
        "ablation": None,
        "deployment": {"status": DEPLOYMENT_EXPERIMENTAL, "eval_protocol_sha256": PROTOCOL_SHA},
        "inference_overrides": {"mixer_config.scan_backend": "reference"},
    }
    if required is not None:
        card["license_notice"] = required
    card.update(card_kw)
    return card


# --------------------------------------------------------------------------- validation

def test_experimental_card_validates_with_override_owkin_notice_and_null_variant():
    contract = _mamba_contract()
    assert contract.validate() == []
    card = _experimental_card(contract)
    assert card["license_notice"] == LICENSE_NOTICE_OWKIN_NC
    assert card["model"]["variant"] is None
    assert validate_model_card(card, contract=contract) == []


def test_owkin_notice_comes_from_the_encoder_spec():
    assert LICENSE_NOTICE_OWKIN_NC == ENCODER_SPECS["phikon_v2"].license


def test_convnext_notice_never_appears_on_the_m1_card():
    contract = _mamba_contract()
    card = _experimental_card(contract)
    forbidden = "Non-commercial use only (ConvNeXtV2 weights " + "CC-BY-NC-4.0)"
    assert forbidden not in json.dumps(card)
    assert card["license_notice"] != LICENSE_NOTICE_NC


@pytest.mark.parametrize("overrides", [
    {"mixer_config.scan_backend": "kernel"},  # any other value
    {"mixer_config.scan_backend": "auto"},  # any other value
    {"mixer_config.direction": "uni"},  # any other path
    {"other.path": "reference"},  # any other path
    {"mixer_config.scan_backend": "reference", "extra.path": "x"},  # not the single entry
    ["mixer_config.scan_backend"],  # not a mapping
])
def test_non_allowlisted_overrides_are_refused(overrides):
    contract = _mamba_contract()
    card = _experimental_card(contract, inference_overrides=overrides)
    errors = validate_model_card(card, contract=contract)
    assert any("inference override" in error or "inference_overrides" in error for error in errors)


def test_missing_overrides_mapping_is_refused():
    contract = _mamba_contract()
    card = _experimental_card(contract)
    del card["inference_overrides"]
    errors = validate_model_card(card, contract=contract)
    assert any("inference_overrides" in error for error in errors)


def test_experimental_card_for_a_non_mamba_mixer_is_refused():
    from test_abmil_and_checkpoint import make_contract

    contract = make_contract(
        provenance=PROVENANCE_TRAINED,
        training={"refit": {"rule": "fixed_epochs", "weights": "final", "epochs": 2}},
        calibration={"method": "temperature", "temperature": 1.3, "fitted_on": "pooled_oof_logits"},
        weights_sha256=WEIGHTS_SHA,
    )
    card = _experimental_card(contract)
    errors = validate_model_card(card, contract=contract)
    assert any("mamba" in error for error in errors)


def test_experimental_card_with_an_evaluated_held_out_block_is_refused():
    contract = _mamba_contract()
    card = _experimental_card(
        contract,
        held_out_test={"status": "evaluated", "test_access_count": 1, "text": "x", "metrics": {}},
    )
    errors = validate_model_card(card, contract=contract)
    assert any("held_out_test" in error for error in errors)


# --------------------------------------------------------------------------- registry

def _registered_tmp_model(tmp_path, *, overrides) -> str:
    """A tiny context_mil/mamba checkpoint with random weights plus a card, in a tmp registry."""
    from pathlib import Path

    contract = _mamba_contract(provenance=PROVENANCE_SYNTHETIC, weights_sha256=None)
    model = build_model("context_mil", contract.model_config)
    directory = tmp_path / contract.model_id
    save_checkpoint(directory, contract, model)
    card = _experimental_card(contract)
    card["honesty_level"] = "SYNTHETIC-TESTED"
    card["honesty_note"] = "Synthetic test fixture with random weights; its outputs carry no diagnostic meaning."
    card["provenance"] = {"run_honesty_levels": {"cv": "SYNTHETIC-TESTED", "refit": "SYNTHETIC-TESTED"}}
    card["inference_overrides"] = copy.deepcopy(overrides)
    if overrides == {"mixer_config.scan_backend": "reference"}:
        assert validate_model_card(card, contract=contract) == []
    (Path(directory) / "model_card.json").write_text(json.dumps(card, indent=1) + "\n", encoding="utf-8")
    return contract.model_id


def test_registry_applies_the_override_and_predicts_on_reference(tmp_path):
    model_id = _registered_tmp_model(tmp_path, overrides={"mixer_config.scan_backend": "reference"})
    registry = ModelRegistry(tmp_path, allow_synthetic=True)
    contract, model = registry.load(model_id, device="cpu")
    assert model.mixer.forward_block.scan_backend == "reference"
    assert model.mixer.backward_block.scan_backend == "reference"

    rng = np.random.default_rng(20_04)
    n = 64
    bag = rng.standard_normal((n, 1024)).astype(np.float32)
    coords = grid_coords(256 * (np.arange(n) % 8), 256 * (np.arange(n) // 8), 256, 256)
    predictor = MILPredictor(contract, model, resolve_device("cpu"))
    prediction = predictor.predict(bag, coords=coords)
    assert prediction.scan_backend == "reference"
    assert model.mixer.last_backend == "reference"
    assert prediction.contribution_residual_max() is not None
    assert prediction.contribution_residual_max() < 1e-3


def test_registry_refuses_a_non_allowlisted_override(tmp_path):
    model_id = _registered_tmp_model(tmp_path, overrides={"mixer_config.scan_backend": "kernel"})
    registry = ModelRegistry(tmp_path, allow_synthetic=True)
    with pytest.raises(CheckpointError):
        registry.load(model_id, device="cpu")
