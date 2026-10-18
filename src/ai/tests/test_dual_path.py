"""AGDPF-WSI dual-path model (Phase 9, FUS-01): factory build, exact class contributions, sizes."""

from __future__ import annotations

import json
import re

import pytest
import torch

from wsi_ai.models.abmil import ABMIL, ABMILConfig
from wsi_ai.models.checkpoint import CheckpointError
from wsi_ai.models.dual_path import DualPathABMIL, DualPathABMILConfig, count_parameters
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


# --------------------------------------------------------------------------- sizes (D-09)
def _variant(fusion: str, roles: tuple[str, ...], dims: tuple[int, ...]) -> DualPathABMIL:
    cfg = DualPathABMILConfig(in_dim=sum(dims), num_classes=2, branch_roles=roles, branch_dims=dims, fusion=fusion)
    return DualPathABMIL(cfg)


VARIANT_BUILDERS = {
    "V0": (lambda: ABMIL(ABMILConfig(in_dim=1024, num_classes=2)), 328_835),
    "V1": (lambda: _variant("concat", ("cnn",), (768,)), 330_627),
    "V2": (lambda: _variant("concat", ("transformer",), (768,)), 330_627),
    "V3": (lambda: _variant("concat", ("cnn", "transformer"), (768, 768)), 594_563),
    "V4": (lambda: _variant("concat_channel_attention", ("cnn", "transformer"), (768, 768)), 627_875),
    "V5": (lambda: _variant("concat_residual_mlp", ("cnn", "transformer"), (768, 768)), 627_875),
}


@pytest.mark.parametrize("variant", list(VARIANT_BUILDERS))
def test_param_counts_match_spec(variant):
    """Exact D-09 sizes at C=2, hidden 256, attention 128.

    Per branch: LayerNorm 2*768 = 1,536 + align Linear 768*256+256 = 196,864. Fusion (F = 512, r = 16):
    fc1 512*32+32 + fc2 32*512+512 = 33,312. Project 512*256+256 = 131,328 (one branch: 256*256+256 = 65,792).
    Attention V,U 2*(256*128+128) + w (128+1) plus classifier 256*2+2 = 66,435.
    V0 = 1024*256+256 + 66,435 = 328,835; V1 = V2 = 1,536+196,864+65,792+66,435 = 330,627;
    V3 = 2*198,400 + 131,328 + 66,435 = 594,563; V4 = V5 = V3 + 33,312 = 627,875.
    """
    build, expected = VARIANT_BUILDERS[variant]
    assert count_parameters(build()) == expected


# --------------------------------------------------------------------------- config validation (D-06)
VALID = {"in_dim": 1536, "num_classes": 2}
INVALID_CONFIGS = {
    "single_branch_needs_concat": {"in_dim": 768, "branch_roles": ("cnn",), "branch_dims": (768,)},
    "unknown_fusion": {"fusion": "bogus"},
    "dup_roles": {"branch_roles": ("cnn", "cnn")},
    "unknown_role": {"branch_roles": ("cnn", "mystery")},
    "dims_len": {"in_dim": 768, "branch_dims": (768,)},
    "in_dim_sum": {"in_dim": 1000},
    "bad_reduction": {"ca_reduction": 7},
    "scope_mismatch": {"fusion_scope": "bag"},
}


@pytest.mark.parametrize("case", list(INVALID_CONFIGS))
def test_config_validation(case):
    with pytest.raises(ValueError):
        DualPathABMILConfig(**{**VALID, **INVALID_CONFIGS[case]})


def test_config_validation_rejects_other_unsupported_values():
    for override in ({"align_dropout": 1.0}, {"input_norm": "batchnorm"},
                     {"align_activation": "relu"}, {"ca_gate": "softmax"},
                     {"fusion": "concat", "fusion_scope": "bag"}):
        with pytest.raises(ValueError):
            DualPathABMILConfig(**{**VALID, **override})


def test_config_validation_message_names_the_field():
    with pytest.raises(ValueError, match="ca_reduction"):
        DualPathABMILConfig(**VALID, ca_reduction=7)
    with pytest.raises(ValueError, match="fusion_scope"):
        DualPathABMILConfig(**VALID, fusion_scope="bag")


# --------------------------------------------------------------------------- pinned keys (D-08)
def _key_families(model: torch.nn.Module) -> set[str]:
    return {re.sub(r"\.(weight|bias)$", ".*", key) for key in model.state_dict()}


def test_dual_path_state_dict_keys_pinned():
    v4 = _key_families(VARIANT_BUILDERS["V4"][0]())
    assert v4 == {
        "instance_encoder.aligners.0.norm.*", "instance_encoder.aligners.1.norm.*",
        "instance_encoder.aligners.0.proj.*", "instance_encoder.aligners.1.proj.*",
        "instance_encoder.fusion.fc1.*", "instance_encoder.fusion.fc2.*",
        "instance_encoder.project.*",
        "attention_v.*", "attention_u.*", "attention_w.*", "classifier.*",
    }
    v3 = _key_families(VARIANT_BUILDERS["V3"][0]())
    assert not any(key.startswith("instance_encoder.fusion.") for key in v3)
    assert v3 == {key for key in v4 if not key.startswith("instance_encoder.fusion.")}


# --------------------------------------------------------------------------- V6 refusal (D-10)
def test_factory_rejects_unimplemented_late_fusion():
    cfg = DualPathABMILConfig(in_dim=1536, num_classes=2, fusion="late_channel_attention", fusion_scope="bag")
    assert cfg.fusion_scope == "bag"
    with pytest.raises(CheckpointError) as excinfo:
        build_model("dual_path_abmil", cfg.to_dict())
    assert str(excinfo.value) == "fusion 'late_channel_attention' (V6) is not implemented in v1.0"


# --------------------------------------------------------------------------- config round trip
def test_config_dict_roundtrip():
    cfg = DualPathABMILConfig(in_dim=1536, num_classes=3, fusion="concat_residual_mlp", align_dim=128)
    data = cfg.to_dict()
    assert data["branch_roles"] == ["cnn", "transformer"] and data["branch_dims"] == [768, 768]
    restored = json.loads(json.dumps(data))
    restored["not_a_field"] = 1
    again = DualPathABMILConfig.from_dict(restored)
    assert again == cfg
    assert isinstance(again.branch_roles, tuple) and isinstance(again.branch_dims, tuple)
