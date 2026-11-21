"""Synthetic checks for the supplementary square-grid T1-orig mixer."""

from __future__ import annotations

import torch

from wsi_ai.models.context_mil import ContextMIL, ContextMILConfig
from wsi_ai.models.mixers.transmil_orig import TransMILOrigMixer


def test_t1_orig_shared_head_flags_and_checkpoint_shape():
    torch.manual_seed(201)
    config = ContextMILConfig(in_dim=8, num_classes=2, hidden_dim=16,
                              attention_dim=8, mixer="transmil_orig")
    model = ContextMIL(config).eval()
    assert isinstance(model.mixer, TransMILOrigMixer)
    assert not model.requires_coords
    assert not model.supports_exact_contribution
    assert not model.permutation_invariant
    assert model.ordering == "input_order_square"
    bag = torch.randn(5, 8)
    output = model(bag, return_contributions=True)
    assert output.logits.shape == (2,)
    assert output.class_attention.shape == (5, 2)
    assert output.attention.shape == (5,)
    assert torch.isfinite(output.logits).all()
    assert torch.allclose(output.class_contribution.sum(0), output.logits, atol=1e-5)
    model.load_state_dict(model.state_dict(), strict=True)
    output.logits.sum().backward()
    assert model.mixer.cls_token.grad is not None
    assert torch.isfinite(model.mixer.cls_token.grad).all()


def test_t1_orig_square_padding_keeps_original_rows():
    torch.manual_seed(202)
    mixer = TransMILOrigMixer(16, {}).eval()
    for size in (1, 2, 3, 4, 5, 9):
        bag = torch.randn(size, 16)
        mixed = mixer(bag, None)
        assert mixed.shape == bag.shape
        assert torch.isfinite(mixed).all()
