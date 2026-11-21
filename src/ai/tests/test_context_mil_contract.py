"""ADR-74 shared ContextMIL contract on synthetic bags only."""

from __future__ import annotations

import subprocess
import sys

import pytest
import torch

from wsi_ai.models.abmil import ABMIL, ABMILConfig, EmptyBagError
from wsi_ai.models.checkpoint import (
    CheckpointContract,
    LEGACY_MIL_CONTRACT,
    load_checkpoint,
    save_checkpoint,
    software_versions,
)
from wsi_ai.models.context_mil import BagTooLargeError, ContextMIL, ContextMILConfig
from wsi_ai.models.coords import CoordinateGridError, MissingCoordinatesError
from wsi_ai.models.dual_path import DualPathABMIL
from wsi_ai.models.factory import build_model
from wsi_ai.models.mixers import registered_mixers
from wsi_ai.models import mixers


CFG = ContextMILConfig(in_dim=8, num_classes=2, hidden_dim=16, attention_dim=8, dropout=0.25)
PATCH = {
    "resolution_mode": "native_level", "output_width": 256, "output_height": 256,
    "target_mpp_x": None, "target_mpp_y": None, "native_level": 0,
}
ENCODER = {
    "encoder_id": "test_tiny_cnn", "encoder_version": "0.0.1",
    "encoder_weights_sha256": "synthetic-test-weights", "preprocessing_fingerprint": "fp123",
}


def _bag_and_coords(n: int = 13) -> tuple[torch.Tensor, torch.Tensor]:
    generator = torch.Generator().manual_seed(19)
    bag = torch.randn(n, CFG.in_dim, generator=generator)
    coords = torch.stack((torch.arange(n) // 4, torch.arange(n) % 4), dim=1).long()
    return bag, coords


def _contract() -> CheckpointContract:
    return CheckpointContract(
        model_id="synthetic_context_mil", model_version="0.0.1", architecture="context_mil",
        model_config=CFG.to_dict(),
        task={"task_id": "synthetic_task", "label_mapping": {"a": 0, "b": 1},
              "num_classes": 2, "prediction_unit": "slide"},
        embedding_dim=CFG.in_dim, encoder=dict(ENCODER), patch_extraction=dict(PATCH),
        feature_algorithm={"name": "frozen_encoder_patch_features", "version": "1.0.0"},
        training={"note": "synthetic fixture"}, software=software_versions(),
        provenance="synthetic_test_fixture", format_version="1.2",
        requires_coords=False, coord_unit="grid", ordering="identity",
        supports_exact_contribution=True, permutation_invariant=True,
    )


@pytest.mark.parametrize("mixer", registered_mixers())
def test_shared_head_contribution_permutation_and_determinism(mixer):
    torch.manual_seed(19)
    config = ContextMILConfig.from_dict({**CFG.to_dict(), "mixer": mixer})
    model = build_model("context_mil", config.to_dict()).eval()
    assert isinstance(model, ContextMIL)
    bag, coords = _bag_and_coords()
    full = model(bag, coords=coords, return_contributions=True)
    assert full.logits.shape == (CFG.num_classes,)
    assert full.class_attention.shape == (len(bag), CFG.num_classes)
    assert torch.allclose(full.class_attention.sum(dim=0), torch.ones(CFG.num_classes), atol=1e-6)
    predicted = int(full.logits.argmax())
    assert torch.equal(full.attention, full.class_attention[:, predicted])
    if model.supports_exact_contribution:
        assert torch.allclose(full.class_contribution.sum(dim=0), full.logits, atol=1e-5)
    assert torch.equal(full.logits, model(bag, coords=coords).logits)
    if model.permutation_invariant:
        order = torch.randperm(len(bag), generator=torch.Generator().manual_seed(7))
        inverse = torch.argsort(order)
        shuffled = model(bag[order], coords=coords[order], return_contributions=True)
        assert torch.allclose(shuffled.logits, full.logits, atol=1e-5)
        assert torch.allclose(shuffled.class_attention[inverse], full.class_attention, atol=1e-6)
        assert torch.allclose(shuffled.class_contribution[inverse], full.class_contribution, atol=1e-5)
    assert torch.equal(model(bag, coords=coords).logits, model(bag, coords=coords).logits)
    torch.manual_seed(19)
    second = build_model("context_mil", config.to_dict()).eval()
    assert torch.equal(second(bag, coords=coords).logits, full.logits)


def test_identity_full_bag_errors_and_gradients():
    model = ContextMIL(CFG).train()
    bag, coords = _bag_and_coords(7)
    with pytest.raises(EmptyBagError):
        model(bag[:0])
    with pytest.raises(CoordinateGridError):
        model(bag, coords=coords.float())
    with pytest.raises(CoordinateGridError):
        model(bag, coords=coords[[0, 0, 2, 3, 4, 5, 6]])
    with pytest.raises(ValueError, match="full bag"):
        model(bag, instance_chunk_size=3, coords=coords)
    small = ContextMIL(ContextMILConfig.from_dict({**CFG.to_dict(), "max_full_bag": 6}))
    with pytest.raises(BagTooLargeError):
        small(bag)
    out = model(bag, coords=coords)
    torch.nn.functional.cross_entropy(out.logits[None], torch.tensor([1])).backward()
    assert all(parameter.grad is not None for parameter in model.parameters())


def test_missing_coordinates_never_falls_back_to_input_order(monkeypatch):
    class CoordinateRequiredMixer(torch.nn.Module):
        requires_coords = True
        coord_unit = "grid"
        supports_exact_contribution = True
        permutation_invariant = True
        ordering = "grid"

        def __init__(self, hidden_dim, mixer_config):
            super().__init__()

        def forward(self, tokens, coords):
            return tokens

    monkeypatch.setitem(mixers._REGISTRY, "transmil", CoordinateRequiredMixer)
    model = ContextMIL(ContextMILConfig.from_dict({**CFG.to_dict(), "mixer": "transmil"}))
    with pytest.raises(MissingCoordinatesError):
        model(_bag_and_coords()[0])


def test_checkpoint_12_round_trip_and_legacy_11(tmp_path):
    torch.manual_seed(19)
    model = ContextMIL(CFG).eval()
    contract = _contract()
    assert contract.validate() == []
    assert contract.format_version == "1.2"
    save_checkpoint(tmp_path / "context", contract, model)
    loaded_contract, loaded = load_checkpoint(tmp_path / "context", allow_synthetic=True)
    bag, coords = _bag_and_coords()
    assert loaded_contract.format_version == "1.2"
    assert torch.equal(model(bag, coords=coords).logits, loaded(bag, coords=coords).logits)
    bad = _contract()
    bad.requires_coords = True
    assert any("Identity mixer checkpoint flags" in issue for issue in bad.validate())
    legacy = ABMIL(ABMILConfig(in_dim=8, num_classes=2)).eval()
    legacy_contract = _contract()
    legacy_contract.architecture = "abmil"
    legacy_contract.model_config = legacy.config.to_dict()
    legacy_contract.format_version = "1.1"
    assert legacy_contract.validate() == []
    assert "requires_coords" not in legacy_contract.to_dict()
    assert (legacy.requires_coords, legacy.supports_exact_contribution, legacy.permutation_invariant) == LEGACY_MIL_CONTRACT
    assert (DualPathABMIL.requires_coords, DualPathABMIL.supports_exact_contribution,
            DualPathABMIL.permutation_invariant) == LEGACY_MIL_CONTRACT
    save_checkpoint(tmp_path / "legacy", legacy_contract, legacy)
    _, loaded_legacy = load_checkpoint(tmp_path / "legacy", allow_synthetic=True)
    assert torch.equal(legacy(bag).logits, loaded_legacy(bag).logits)


def test_parameter_budget_and_torch_free_factory_import():
    model = ContextMIL(ContextMILConfig(in_dim=1024, num_classes=2))
    mixer_parameters = sum(p.numel() for p in model.mixer.parameters())
    total_parameters = sum(p.numel() for p in model.parameters())
    assert mixer_parameters <= 1_000_000
    assert total_parameters <= 1_500_000
    assert mixer_parameters == 0
    assert total_parameters == 328_964  # 1024 -> 256 projection + two-class gated head
    # The API imports the factory and contract, not the model implementation.
    script = "import sys; import wsi_ai.models.factory; import wsi_ai.models.checkpoint; assert 'torch' not in sys.modules"
    subprocess.run([sys.executable, "-c", script], check=True)
