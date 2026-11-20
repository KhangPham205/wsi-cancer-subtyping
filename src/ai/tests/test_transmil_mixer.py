"""Synthetic T1 mixer checks; no slide labels or performance claims."""

from __future__ import annotations

import torch

from wsi_ai.models.context_mil import ContextMIL, ContextMILConfig
from wsi_ai.models.mixers.transmil import _NystromAttention, _RealGridPPEG, TransMILMixer


def test_real_grid_ppeg_tiles_match_one_dense_grid_and_gradients():
    torch.manual_seed(20)
    ppeg = _RealGridPPEG(dim=8, tile_size=8)
    coords = torch.tensor([
        [0, 0], [0, 7], [0, 8], [4, 4], [7, 7], [8, 0], [9, 9], [17, 17],
    ], dtype=torch.int64)
    tokens = torch.randn(len(coords), 8, requires_grad=True)
    tiled = ppeg(tokens, coords)

    height, width = (int(coords[:, axis].max()) + 1 for axis in (0, 1))
    dense = tokens.new_zeros((1, 8, height, width))
    dense[0, :, coords[:, 0], coords[:, 1]] = tokens.T
    full = ppeg.conv7(dense) + ppeg.conv5(dense) + ppeg.conv3(dense)
    reference = tokens + full[0, :, coords[:, 0], coords[:, 1]].T
    assert torch.allclose(tiled, reference, atol=1e-6)

    params = (tokens, *ppeg.parameters())
    tiled_grads = torch.autograd.grad(tiled.square().sum(), params, retain_graph=True)
    reference_grads = torch.autograd.grad(reference.square().sum(), params)
    for actual, expected in zip(tiled_grads, reference_grads):
        assert torch.allclose(actual, expected, atol=1e-5)


def test_nystrom_landmark_path_has_finite_gradients():
    torch.manual_seed(20)
    attention = _NystromAttention(dim=16, heads=8, landmarks=8)
    tokens = torch.randn(13, 16, requires_grad=True)
    output = attention(tokens)
    assert output.shape == tokens.shape
    assert torch.isfinite(output).all()
    output.square().mean().backward()
    assert torch.isfinite(tokens.grad).all()
    assert all(parameter.grad is not None and torch.isfinite(parameter.grad).all()
               for parameter in attention.parameters())


def test_t1_keeps_the_shared_context_head_and_parameter_budget():
    torch.manual_seed(20)
    model = ContextMIL(ContextMILConfig(in_dim=8, num_classes=2, hidden_dim=16,
                                       attention_dim=8, mixer="transmil")).eval()
    coords = torch.tensor([[0, 0], [0, 2], [1, 0], [2, 2], [5, 3]], dtype=torch.int64)
    tokens = torch.randn(len(coords), 8)
    output = model(tokens, coords=coords, return_contributions=True)
    assert output.class_attention.shape == (len(coords), 2)
    assert torch.allclose(output.class_contribution.sum(0), output.logits, atol=1e-5)
    order = torch.tensor([3, 0, 4, 1, 2])
    shuffled = model(tokens[order], coords=coords[order], return_contributions=True)
    assert torch.allclose(output.logits, shuffled.logits, atol=1e-5)
    assert torch.allclose(output.class_attention[order], shuffled.class_attention, atol=1e-5)
    assert model.requires_coords and model.supports_exact_contribution
    assert isinstance(model.mixer, TransMILMixer)

    full = ContextMIL(ContextMILConfig(in_dim=1024, num_classes=2, mixer="transmil"))
    assert sum(p.numel() for p in full.mixer.parameters()) <= 1_000_000
    assert sum(p.numel() for p in full.parameters()) <= 1_500_000
