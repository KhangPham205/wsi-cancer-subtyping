"""Minimal context-MIL stub with the Mamba mixer (Phase 20B; ADR-74 D5/D6/D7 stub).

Synthetic bags with grid coords only. N is kept small: the reference scan is a
Python loop. The 2-epoch training runs through the shared ``train_mil`` with an
in-memory bag dataset (mirroring ``test_dual_path.py``), which already passes
coords to the model.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import torch

from wsi_ai.models.abmil import EmptyBagError
from wsi_ai.models.checkpoint import CONTEXT_MIL_STUB_ARCHITECTURE, CheckpointContract, software_versions
from wsi_ai.models.context_mil_stub import (
    BagTooLargeError,
    ContextMILOutput,
    ContextMILStubConfig,
)
from wsi_ai.models.coords import CoordinateGridError, MissingCoordinatesError
from wsi_ai.models.factory import build_model
from wsi_ai.training.trainer import TrainingConfig, train_mil

SRC_AI = Path(__file__).resolve().parents[1]

# (name, mixer_config, mixer params, total params at in_dim 1024 / C=2)
BUDGET_CASES = [
    ("M1", {}, 876032, 1204996),
    ("M1-uni", {"direction": "uni"}, 438272, 767236),
    ("M1-pe", {"positional_encoding": True}, 884480, 1213444),
]


def _bag(n: int, in_dim: int, seed: int) -> tuple[torch.Tensor, torch.Tensor]:
    rng = np.random.default_rng(seed)
    take = rng.choice(16 * 16, size=n, replace=False)
    coords = torch.from_numpy(np.stack([take // 16, take % 16], axis=1).astype(np.int64))
    bag = torch.from_numpy(rng.normal(0, 1, (n, in_dim)).astype(np.float32))
    return bag, coords


def _model(**kw) -> torch.nn.Module:
    kw.setdefault("in_dim", 32)
    return build_model("context_mil_stub", ContextMILStubConfig(num_classes=2, **kw).to_dict())


@pytest.mark.parametrize("name,mixer_config,_,__", BUDGET_CASES)
def test_contributions_sum_to_logits(name, mixer_config, _, __):
    model = _model(mixer_config=mixer_config).eval()
    bag, coords = _bag(96, 32, seed=11)
    with torch.no_grad():
        out = model(bag, coords=coords, return_contributions=True)
    assert isinstance(out, ContextMILOutput)
    assert out.class_attention is not None and out.class_attention.shape == (96, 2)
    residual = (out.class_contribution.sum(dim=0) - out.logits).abs().max()
    assert residual < 1e-5, (name, residual.item())


@pytest.mark.parametrize("name,mixer_config,_,__", BUDGET_CASES)
def test_permutation_leaves_logits_and_permutes_maps(name, mixer_config, _, __):
    model = _model(mixer_config=mixer_config).eval()
    bag, coords = _bag(64, 32, seed=21)
    perm = torch.randperm(64, generator=torch.Generator().manual_seed(5))
    with torch.no_grad():
        out = model(bag, coords=coords, return_contributions=True)
        out_perm = model(bag[perm], coords=coords[perm], return_contributions=True)
    assert torch.allclose(out_perm.logits, out.logits, atol=1e-5), name
    assert torch.allclose(out_perm.attention, out.attention[perm], atol=1e-5), name
    assert torch.allclose(out_perm.class_contribution, out.class_contribution[perm], atol=1e-5), name
    assert torch.allclose(out_perm.class_attention, out.class_attention[perm], atol=1e-5), name


@pytest.mark.parametrize("name,mixer_config,_,__", BUDGET_CASES)
def test_fixed_seed_gives_identical_outputs(name, mixer_config, _, __):
    bag, coords = _bag(64, 32, seed=31)
    torch.manual_seed(8)
    first = _model(mixer_config=mixer_config).eval()
    torch.manual_seed(8)
    second = _model(mixer_config=mixer_config).eval()
    with torch.no_grad():
        a = first(bag, coords=coords, return_contributions=True)
        b = second(bag, coords=coords, return_contributions=True)
    assert torch.equal(a.logits, b.logits), name
    assert torch.equal(a.attention, b.attention), name


def test_factory_and_checkpoint_modules_are_torch_free():
    proc = subprocess.run(
        [sys.executable, "-c",
         "import wsi_ai.models.factory, wsi_ai.models.checkpoint, sys; "
         "assert 'torch' not in sys.modules, 'torch imported'; print('OK')"],
        capture_output=True, text=True, cwd=SRC_AI,
    )
    assert proc.returncode == 0 and "OK" in proc.stdout, proc.stderr[-2000:]


def test_factory_round_trip_and_state_dict_reload(tmp_path):
    cfg = ContextMILStubConfig(in_dim=32, num_classes=2).to_dict()
    model = build_model("context_mil_stub", cfg).eval()
    assert model.architecture == "context_mil_stub"
    clone = build_model("context_mil_stub", ContextMILStubConfig.from_dict(cfg).to_dict()).eval()
    state = model.state_dict()
    clone.load_state_dict(state, strict=True)
    path = tmp_path / "stub.pt"
    torch.save(state, path)
    fresh = build_model("context_mil_stub", cfg).eval()
    fresh.load_state_dict(torch.load(path, map_location="cpu", weights_only=True), strict=True)
    bag, coords = _bag(48, 32, seed=41)
    with torch.no_grad():
        want = model(bag, coords=coords, return_contributions=True)
        got = fresh(bag, coords=coords, return_contributions=True)
    assert torch.equal(want.logits, got.logits)
    assert torch.equal(want.attention, got.attention)


@pytest.mark.parametrize("name,mixer_config,mixer_params,total_params", BUDGET_CASES)
def test_parameter_budget_in_dim_1024(name, mixer_config, mixer_params, total_params):
    model = build_model(
        "context_mil_stub",
        ContextMILStubConfig(in_dim=1024, num_classes=2, mixer_config=mixer_config).to_dict(),
    )
    mixer_n = sum(p.numel() for p in model.mixer.parameters())
    total_n = sum(p.numel() for p in model.parameters())
    assert mixer_n == mixer_params, (name, mixer_n)
    assert total_n == total_params, (name, total_n)
    assert mixer_n <= 1_000_000, (name, mixer_n)
    assert total_n <= 1_500_000, (name, total_n)


def test_missing_coords_and_oversize_bag():
    model = _model().eval()
    bag, coords = _bag(64, 32, seed=51)
    with pytest.raises(MissingCoordinatesError):
        model(bag)
    with pytest.raises(MissingCoordinatesError):
        model(bag, coords=None)
    tiny = build_model(
        "context_mil_stub", ContextMILStubConfig(in_dim=32, num_classes=2, max_full_bag=32).to_dict()
    ).eval()
    with pytest.raises(BagTooLargeError):
        tiny(bag, coords=coords)
    # instance_chunk_size is accepted and ignored (full bag, D7).
    with torch.no_grad():
        full = model(bag, coords=coords)
        chunked = model(bag, 16, coords=coords)
    assert torch.equal(full.logits, chunked.logits)


def test_attention_is_predicted_class_attention():
    model = _model().eval()
    bag, coords = _bag(64, 32, seed=61)
    with torch.no_grad():
        out = model(bag, coords=coords, return_contributions=True)
    predicted = int(torch.argmax(out.logits.detach()).item())
    assert torch.equal(out.attention, out.class_attention[:, predicted])


def test_shape_errors():
    model = _model().eval()
    _, coords = _bag(16, 32, seed=71)
    with pytest.raises(EmptyBagError):
        model(torch.zeros(0, 32), coords=torch.zeros(0, 2, dtype=torch.int64))
    with pytest.raises(ValueError, match="in_dim"):
        model(torch.randn(16, 8), coords=coords)
    with pytest.raises(CoordinateGridError):
        model(torch.randn(16, 32), coords=torch.zeros(15, 2, dtype=torch.int64))


class _InMemoryBags:
    """Minimal bag dataset: ``(embeddings, coords, label, slide_id)`` per slide."""

    def __init__(self, bags: np.ndarray, coords: np.ndarray, labels: np.ndarray) -> None:
        self._bags = bags
        self._coords = coords
        self._labels = [int(v) for v in labels]
        self.epoch = 0

    def set_epoch(self, epoch: int) -> None:
        self.epoch = epoch

    def __len__(self) -> int:
        return len(self._labels)

    def labels(self) -> list[int]:
        return list(self._labels)

    def __getitem__(self, i: int):
        return (
            torch.from_numpy(np.ascontiguousarray(self._bags[i], dtype=np.float32)),
            torch.from_numpy(np.ascontiguousarray(self._coords[i], dtype=np.int64)),
            self._labels[i],
            f"stub{i}",
        )


def _separable(rng: np.random.Generator, n_slides: int, n: int = 48, in_dim: int = 32):
    bags = np.empty((n_slides, n, in_dim), np.float32)
    coords = np.empty((n_slides, n, 2), np.int64)
    labels = np.array([i % 2 for i in range(n_slides)])
    for i in range(n_slides):
        mu = 2.0 if labels[i] == 1 else -2.0
        bags[i] = rng.normal(mu, 0.5, (n, in_dim)).astype(np.float32)
        take = rng.choice(16 * 16, size=n, replace=False)
        coords[i] = np.stack([take // 16, take % 16], axis=1)
    return bags, coords, labels


def test_stub_checkpoint_contract_validates_format_11():
    """A stub checkpoint (format 1.1, single phikon_v2 encoder, in_dim 1024) validates."""
    assert CONTEXT_MIL_STUB_ARCHITECTURE == "context_mil_stub"
    cfg = ContextMILStubConfig(in_dim=1024, num_classes=2).to_dict()
    base = {
        "model_id": "syn_stub_mamba",
        "model_version": "0.0.1",
        "architecture": "context_mil_stub",
        "model_config": cfg,
        "task": {"task_id": "synthetic_task", "task_name": "Synthetic",
                 "label_mapping": {"a": 0, "b": 1}, "num_classes": 2, "prediction_unit": "slide"},
        "embedding_dim": 1024,
        "encoder": {"encoder_id": "phikon_v2", "encoder_version": "1.0.0",
                    "encoder_weights_sha256": "synthetic-test-weights", "preprocessing_fingerprint": "fp123"},
        "patch_extraction": {"resolution_mode": "native_level", "output_width": 256, "output_height": 256,
                             "target_mpp_x": None, "target_mpp_y": None, "native_level": 0},
        "feature_algorithm": {"name": "frozen_encoder_patch_features", "version": "1.0.0"},
        "training": {"note": "synthetic fixture"},
        "software": software_versions(),
        "provenance": "synthetic_test_fixture",
    }
    contract = CheckpointContract(**base)
    assert contract.format_version == "1.1"
    assert contract.validate() == []
    assert CheckpointContract.from_dict(contract.to_dict()).validate() == []
    bad_mixer = CheckpointContract(**{**base, "model_config": {**cfg, "mixer": "transmil"}})
    assert any("mixer" in e for e in bad_mixer.validate()), bad_mixer.validate()
    bad_mixer_config = CheckpointContract(**{**base, "model_config": {**cfg, "mixer_config": "mamba"}})
    assert any("mixer_config" in e for e in bad_mixer_config.validate())
    # abmil behaviour is unchanged: an abmil contract never mentions the mixer.
    abmil = CheckpointContract(**{**base, "architecture": "abmil",
                                  "model_config": {"in_dim": 1024, "num_classes": 2}})
    assert abmil.validate() == []


def test_two_epoch_training_through_train_mil_reduces_loss():
    rng = np.random.default_rng(0)
    train = _separable(rng, 8)
    val = _separable(np.random.default_rng(1), 4)
    result = train_mil(
        ContextMILStubConfig(in_dim=32, num_classes=2).to_dict(),
        _InMemoryBags(*train),
        _InMemoryBags(*val),
        TrainingConfig(seed=0, epochs=2, learning_rate=2e-4, weight_decay=0.0,
                       early_stopping_patience=10, device="cpu", deterministic=True),
        ["a", "b"], log=lambda _: None, architecture="context_mil_stub",
    )
    assert result.model.architecture == "context_mil_stub"
    losses = [h["train_loss"] for h in result.history]
    assert losses[-1] < losses[0], losses
