"""AGDPF-WSI dual-path model (Phase 9, FUS-01): factory build, exact class contributions, sizes."""

from __future__ import annotations

import torch

from wsi_ai.models.abmil import ABMIL, ABMILConfig
from wsi_ai.models.factory import build_model

TINY = {
    "in_dim": 32, "num_classes": 2, "hidden_dim": 16, "attention_dim": 8,
    "branch_roles": ["cnn", "transformer"], "branch_dims": [16, 16], "align_dim": 8,
    "fusion": "concat_channel_attention", "ca_reduction": 4,
}


def _bag(n: int, dim: int, seed: int = 0) -> torch.Tensor:
    generator = torch.Generator().manual_seed(seed)
    return torch.randn(n, dim, generator=generator)


def test_v4_forward_through_factory_contributions_sum_to_logits():
    torch.manual_seed(0)
    model = build_model("dual_path_abmil", TINY).eval()
    assert model.architecture == "dual_path_abmil"
    assert model.supports_class_contribution is True
    bag = _bag(200, 32)
    with torch.no_grad():
        out = model(bag, return_contributions=True, return_instance_stats=True)
    assert out.logits.shape == (2,)
    assert out.attention.shape == (200,)
    assert out.class_contribution is not None and out.class_contribution.shape == (200, 2)
    assert torch.allclose(out.class_contribution.sum(0), out.logits, atol=1e-5)
    assert out.instance_stats["channel_gate_mean"].shape == (200, 2)


def test_abmil_class_contribution_sums_to_logits_unchunked_and_chunked():
    torch.manual_seed(1)
    model = ABMIL(ABMILConfig(in_dim=32, num_classes=3, hidden_dim=16, attention_dim=8)).eval()
    bag = _bag(500, 32, seed=1)
    with torch.no_grad():
        full = model(bag, return_contributions=True)
        chunked = model(bag, instance_chunk_size=64, return_contributions=True)
    for out in (full, chunked):
        assert out.class_contribution is not None and out.class_contribution.shape == (500, 3)
        assert torch.allclose(out.class_contribution.sum(0), out.logits, atol=1e-5)
    assert torch.allclose(full.class_contribution, chunked.class_contribution, atol=1e-5)
    assert full.instance_stats == {}
