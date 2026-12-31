"""D2/D12-Hung: keyword-only ``coords`` is ignored byte-identically (Phase 19, 19-S2a).

ABMIL and ``dual_path_abmil`` accept ``coords`` and ignore it everywhere (including the chunked
path); outputs with ``coords=None`` vs ``coords=<grid from grid_coords>`` are byte-identical.
Synthetic 1.1 checkpoints of each architecture save and load through the unchanged factory and
give identical outputs with ``coords=None``.

Synthetic data only; software-behaviour checks, not performance evidence.
"""

from __future__ import annotations

import numpy as np
import torch
from wsi_ai.models.abmil import ABMIL, ABMILConfig
from wsi_ai.models.checkpoint import (
    PROVENANCE_SYNTHETIC,
    CheckpointContract,
    load_checkpoint,
    save_checkpoint,
    software_versions,
)
from wsi_ai.models.coords import grid_coords
from wsi_ai.models.dual_path import DualPathABMIL, DualPathABMILConfig

ABMIL_CFG = ABMILConfig(in_dim=16, num_classes=2, hidden_dim=8, attention_dim=4, dropout=0.0)
DUAL_CFG = DualPathABMILConfig(
    in_dim=16, num_classes=2, hidden_dim=8, attention_dim=4, dropout=0.0,
    branch_roles=("cnn", "transformer"), branch_dims=(8, 8), align_dim=4,
    fusion="concat_channel_attention", ca_reduction=2,
)
PATCH = {
    "resolution_mode": "native_level", "output_width": 256, "output_height": 256,
    "target_mpp_x": None, "target_mpp_y": None, "native_level": 0,
}
ENCODER = {
    "encoder_id": "test_tiny_cnn", "encoder_version": "0.0.1",
    "encoder_weights_sha256": "synthetic-test-weights", "preprocessing_fingerprint": "fp123",
}
TASK = {
    "task_id": "synthetic_task", "task_name": "Synthetic",
    "label_mapping": {"neg": 0, "pos": 1}, "num_classes": 2, "prediction_unit": "slide",
}
N = 24


def _bag() -> torch.Tensor:
    torch.manual_seed(20261112)
    return torch.randn(N, 16)


def _grid() -> torch.Tensor:
    idx = np.arange(N, dtype=np.int64)
    cells = grid_coords(idx % 6 * 256, idx // 6 * 256, 256, 256)
    return torch.from_numpy(np.ascontiguousarray(cells))


def _assert_byte_identical(first, second) -> None:
    assert torch.equal(first.logits, second.logits)
    assert torch.equal(first.attention, second.attention)
    assert first.class_contribution is not None and second.class_contribution is not None
    assert torch.equal(first.class_contribution, second.class_contribution)


def _assert_close(first, second, atol: float = 1e-5) -> None:
    # The chunked path is exact up to floating-point rounding (abmil docstring).
    assert torch.allclose(first.logits, second.logits, atol=atol)
    assert torch.allclose(first.attention, second.attention, atol=atol)
    assert first.class_contribution is not None and second.class_contribution is not None
    assert torch.allclose(first.class_contribution, second.class_contribution, atol=atol)


def test_dual_path_inherits_abmil_forward() -> None:
    assert DualPathABMIL.forward is ABMIL.forward


def test_abmil_ignores_coords_byte_identically() -> None:
    model = ABMIL(ABMIL_CFG).eval()
    bag, coords = _bag(), _grid()
    assert coords.dtype == torch.int64 and tuple(coords.shape) == (N, 2)
    with torch.no_grad():
        plain = model(bag, return_contributions=True)
        with_coords = model(bag, coords=coords, return_contributions=True)
        plain_chunked = model(bag, 8, return_contributions=True)
        coords_chunked = model(bag, 8, coords=coords, return_contributions=True)
    _assert_byte_identical(plain, with_coords)
    _assert_byte_identical(plain_chunked, coords_chunked)
    _assert_close(plain, plain_chunked)


def test_dual_path_ignores_coords_byte_identically() -> None:
    model = DualPathABMIL(DUAL_CFG).eval()
    bag, coords = _bag(), _grid()
    with torch.no_grad():
        plain = model(bag, return_contributions=True)
        with_coords = model(bag, coords=coords, return_contributions=True)
        plain_chunked = model(bag, 8, return_contributions=True)
        coords_chunked = model(bag, 8, coords=coords, return_contributions=True)
    _assert_byte_identical(plain, with_coords)
    _assert_byte_identical(plain_chunked, coords_chunked)
    _assert_close(plain, plain_chunked)


def _contract(
    model_id: str,
    architecture: str,
    model_config: dict,
    embedding_dim: int,
    encoder: dict | None = None,
    **kw,
) -> CheckpointContract:
    return CheckpointContract(
        model_id=model_id, model_version="0.0.1", architecture=architecture,
        model_config=model_config, task=dict(TASK), embedding_dim=embedding_dim,
        encoder=dict(encoder) if encoder is not None else dict(ENCODER),
        patch_extraction=dict(PATCH),
        feature_algorithm={"name": "frozen_encoder_patch_features", "version": "1.0.0"},
        training={"note": "synthetic fixture"}, software=software_versions(),
        provenance=PROVENANCE_SYNTHETIC, format_version="1.1", **kw,
    )


def _dual_encoders() -> tuple[list[dict], dict]:
    encoders = [
        {
            "role": "cnn", "encoder_id": "enc_cnn", "encoder_version": "0.0.1",
            "encoder_weights_sha256": "synthetic-weights-cnn", "preprocessing_fingerprint": "fp-cnn",
            "embedding_dim": 8, "license": None,
        },
        {
            "role": "transformer", "encoder_id": "enc_tr", "encoder_version": "0.0.1",
            "encoder_weights_sha256": "synthetic-weights-tr", "preprocessing_fingerprint": "fp-tr",
            "embedding_dim": 8, "license": None,
        },
    ]
    legacy = {k: encoders[0][k] for k in (
        "encoder_id", "encoder_version", "encoder_weights_sha256", "preprocessing_fingerprint")}
    return encoders, legacy


def test_abmil_checkpoint_roundtrip_ignores_coords(tmp_path) -> None:
    torch.manual_seed(7)
    model = ABMIL(ABMIL_CFG).eval()
    contract = _contract("synthetic_abmil_coords", "abmil", ABMIL_CFG.to_dict(), 16)
    assert contract.validate() == []
    save_checkpoint(tmp_path / "m", contract, model)
    _, loaded = load_checkpoint(tmp_path / "m", allow_synthetic=True)
    assert isinstance(loaded, ABMIL) and type(loaded) is ABMIL
    assert not loaded.training
    bag = _bag()
    with torch.no_grad():
        before = model(bag, coords=None, return_contributions=True)
        after = loaded(bag, coords=None, return_contributions=True)
    _assert_byte_identical(before, after)


def test_dual_path_checkpoint_roundtrip_ignores_coords(tmp_path) -> None:
    torch.manual_seed(11)
    model = DualPathABMIL(DUAL_CFG).eval()
    encoders, legacy = _dual_encoders()
    contract = _contract(
        "synthetic_dual_coords", "dual_path_abmil", DUAL_CFG.to_dict(), 16,
        encoders=encoders, encoder=legacy,
    )
    assert contract.validate() == []
    save_checkpoint(tmp_path / "m", contract, model)
    _, loaded = load_checkpoint(tmp_path / "m", allow_synthetic=True)
    assert isinstance(loaded, DualPathABMIL)
    assert not loaded.training
    bag = _bag()
    with torch.no_grad():
        before = model(bag, coords=None, return_contributions=True)
        after = loaded(bag, coords=None, return_contributions=True)
    _assert_byte_identical(before, after)
