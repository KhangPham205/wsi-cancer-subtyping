"""AGDPF-WSI dual-path model (Phase 9, FUS-01): factory build, exact class contributions, sizes."""

from __future__ import annotations

import contextlib
import json
import re
import time

import numpy as np
import pytest
import torch
from wsi_ai.models.abmil import ABMIL, ABMILConfig
from wsi_ai.models.checkpoint import CheckpointError
from wsi_ai.models.dual_path import DualPathABMIL, DualPathABMILConfig, count_parameters
from wsi_ai.models.factory import build_model
from wsi_ai.training.trainer import TrainingConfig, bag_loss, evaluate_bags, train_mil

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


# --------------------------------------------------------------------------- exact chunking, stats (D-08, D-11)
def _tiny(fusion: str, *, roles=("cnn", "transformer"), dims=(16, 16), seed: int = 0) -> DualPathABMIL:
    torch.manual_seed(seed)
    cfg = DualPathABMILConfig(
        in_dim=sum(dims), num_classes=2, hidden_dim=16, attention_dim=8, align_dim=8, ca_reduction=4,
        branch_roles=roles, branch_dims=dims, fusion=fusion,
    )
    return DualPathABMIL(cfg).eval()


@pytest.mark.parametrize("fusion", ["concat", "concat_channel_attention", "concat_residual_mlp"])
def test_chunked_equals_unchunked(fusion):
    model = _tiny(fusion)
    bag = _bag(1000, 32, seed=3)
    with torch.no_grad():
        full = model(bag, return_contributions=True, return_instance_stats=True)
        chunked = model(bag, instance_chunk_size=128, return_contributions=True, return_instance_stats=True)
    assert torch.allclose(full.logits, chunked.logits, atol=1e-5)
    assert torch.allclose(full.attention, chunked.attention, atol=1e-5)
    assert torch.allclose(full.class_contribution, chunked.class_contribution, atol=1e-5)
    assert full.instance_stats.keys() == chunked.instance_stats.keys()
    if fusion == "concat_channel_attention":
        assert chunked.instance_stats["channel_gate_mean"].shape == (1000, 2)
        assert torch.allclose(
            full.instance_stats["channel_gate_mean"], chunked.instance_stats["channel_gate_mean"], atol=1e-5,
        )
    else:
        assert chunked.instance_stats == {}


@pytest.mark.parametrize("name", ["abmil", "dual_path_v1", "dual_path_v4"])
def test_class_contribution_sums_to_logits(name):
    torch.manual_seed(2)
    if name == "abmil":
        model = ABMIL(ABMILConfig(in_dim=32, num_classes=2, hidden_dim=16, attention_dim=8)).eval()
    elif name == "dual_path_v1":
        model = _tiny("concat", roles=("cnn",), dims=(32,), seed=2)
    else:
        model = _tiny("concat_channel_attention", seed=2)
    bag = _bag(700, 32, seed=2)
    with torch.no_grad():
        for chunk in (None, 100):
            out = model(bag, instance_chunk_size=chunk, return_contributions=True)
            assert out.class_contribution.shape == (700, 2)
            assert torch.allclose(out.class_contribution.sum(0), out.logits, atol=1e-5)


def test_channel_gates_only_for_channel_attention():
    bag = _bag(60, 32, seed=4)
    with torch.no_grad():
        for model in (
            _tiny("concat", roles=("cnn",), dims=(32,)),  # V1
            _tiny("concat"),  # V3
            _tiny("concat_residual_mlp"),  # V5
        ):
            assert model(bag, return_instance_stats=True).instance_stats == {}
        v4 = _tiny("concat_channel_attention")
        gates = v4(bag, return_instance_stats=True).instance_stats["channel_gate_mean"]
        assert gates.shape == (60, 2)
        assert bool(((gates > 0) & (gates < 1)).all())
        assert v4(bag, return_instance_stats=False).instance_stats == {}
        assert v4(bag).instance_stats == {}


def test_split_branches_follows_contract_order():
    model = _tiny("concat", dims=(10, 6))
    bag = _bag(5, 16, seed=5)
    blocks = model.instance_encoder.split_branches(bag)
    assert model.instance_encoder.branch_roles == ("cnn", "transformer")
    assert torch.equal(blocks[0], bag[:, :10]) and torch.equal(blocks[1], bag[:, 10:])

    model = _tiny("concat_channel_attention", dims=(16, 16))
    bag = _bag(40, 32, seed=6)
    swapped = torch.cat([bag[:, 16:], bag[:, :16]], dim=1)
    with torch.no_grad():
        assert not torch.allclose(model(bag).logits, model(swapped).logits, atol=1e-6)


def test_chunked_refused_in_train_mode():
    model = _tiny("concat_channel_attention").train()
    with pytest.raises(RuntimeError, match="eval mode"):
        model(_bag(10, 32), instance_chunk_size=4)


def test_channel_gate_mean_is_per_branch_block_mean():
    fusion = _tiny("concat_channel_attention").instance_encoder.fusion
    u = _bag(9, 16, seed=7)  # B = 2 branches x align_dim 8
    stats: dict[str, torch.Tensor] = {}
    with torch.no_grad():
        gate = torch.sigmoid(fusion.fc2(torch.relu(fusion.fc1(u))))
        fused = fusion(u, stats)
    assert torch.allclose(fused, u * gate)
    expected = torch.stack([gate[:, :8].mean(1), gate[:, 8:].mean(1)], dim=1)
    assert torch.allclose(stats["channel_gate_mean"], expected, atol=1e-6)


# --------------------------------------------------------------------------- learning behaviour (FUS-01, SC1)
# Synthetic-fixture accuracies below are test thresholds only (09-05 prohibition, T-09-09): they are never
# reported or reused as model performance outside this suite.
BAG_SIZE = 64
BRANCH_DIM = 16
N_TRAIN, N_VAL = 80, 40
TIME_BUDGET_S = 20.0
CLASS_NAMES = ["neg", "pos"]
EPOCHS = 16
LEARNING_RATE = 5e-3


def make_branch_signal_bags(
    rng: np.random.Generator,
    n_bags: int,
    *,
    shift_dims: tuple[int, ...] = (0, 1, 2, 3),
    shift: float = 2.0,
    signal_fraction: float = 0.10,
) -> tuple[np.ndarray, np.ndarray]:
    """Balanced bags ``[n_bags, 64, 32]``: branch 1 (cols 0-15) pure N(0,1) noise, branch 2 (cols 16-31) N(0,1).

    Positive bags add ``shift`` to branch-2 columns ``16 + d`` (``d`` in ``shift_dims``) on
    ``round(signal_fraction * 64)`` of their instances. Equal bag sizes let branches be swapped between bags.
    Labels alternate (``i % 2``), so the class balance is exact.
    """
    bags = rng.standard_normal((n_bags, BAG_SIZE, 2 * BRANCH_DIM)).astype(np.float32)
    labels = (np.arange(n_bags) % 2).astype(np.int64)
    n_signal = round(signal_fraction * BAG_SIZE)
    for i in np.flatnonzero(labels == 1):
        rows = rng.choice(BAG_SIZE, size=n_signal, replace=False)
        for d in shift_dims:
            bags[i, rows, BRANCH_DIM + d] += shift
    return bags, labels


class InMemoryBagDataset:
    """The ``train_mil`` dataset protocol (``set_epoch``, ``__len__``, ``labels``, ``__getitem__``) over arrays."""

    def __init__(self, bags: np.ndarray, labels: np.ndarray, *, columns: slice | None = None) -> None:
        self._bags = bags if columns is None else bags[:, :, columns]
        self._labels = [int(v) for v in labels]
        self.epoch = 0

    def set_epoch(self, epoch: int) -> None:
        self.epoch = epoch

    def __len__(self) -> int:
        return len(self._labels)

    def labels(self) -> list[int]:
        return list(self._labels)

    def __getitem__(self, i: int) -> tuple[torch.Tensor, torch.Tensor, int, str]:
        n = int(self._bags.shape[1])
        idx = np.arange(n, dtype=np.int64)
        coords = torch.from_numpy(np.stack([idx // 8, idx % 8], axis=1))
        return torch.from_numpy(np.ascontiguousarray(self._bags[i], dtype=np.float32)), coords, self._labels[i], f"bag{i}"


def _dual_cfg(*, input_norm: str = "layernorm", fusion: str = "concat_channel_attention",
              dims: tuple[int, ...] = (BRANCH_DIM, BRANCH_DIM)) -> dict:
    roles = ("cnn", "transformer")[: len(dims)]
    return DualPathABMILConfig(
        in_dim=sum(dims), num_classes=2, hidden_dim=16, attention_dim=8, align_dim=8, ca_reduction=2,
        branch_roles=roles, branch_dims=dims, fusion=fusion, input_norm=input_norm,
    ).to_dict()


def _train_cfg() -> TrainingConfig:
    # restore_best=False reports the final epoch, so no best-of-N-epochs selection on the 40 val bags
    # inflates the chance-level controls.
    return TrainingConfig(
        seed=3, epochs=EPOCHS, learning_rate=LEARNING_RATE, weight_decay=0.0, early_stopping_patience=EPOCHS,
        device="cpu", deterministic=True, restore_best=False,
    )


@contextlib.contextmanager
def _within_budget():
    """Each learning-behaviour test asserts its own wall time (T-09-10)."""
    start = time.perf_counter()
    yield
    elapsed = time.perf_counter() - start
    assert elapsed <= TIME_BUDGET_S, f"test took {elapsed:.1f} s > {TIME_BUDGET_S:.0f} s"


def _fit(model_cfg: dict, bags: np.ndarray, labels: np.ndarray, val_bags: np.ndarray, val_labels: np.ndarray, *,
         columns: slice | None = None):
    return train_mil(
        model_cfg,
        InMemoryBagDataset(bags, labels, columns=columns),
        InMemoryBagDataset(val_bags, val_labels, columns=columns),
        _train_cfg(), CLASS_NAMES, log=lambda _: None, architecture="dual_path_abmil",
    )


def _accuracy(model: torch.nn.Module, bags: np.ndarray, labels: np.ndarray) -> float:
    metrics, _, _ = evaluate_bags(model, InMemoryBagDataset(bags, labels), torch.device("cpu"), CLASS_NAMES)
    return float(metrics["accuracy"])


def _fixture(seed: int, **kw) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    train_bags, train_y = make_branch_signal_bags(np.random.default_rng(seed), N_TRAIN, **kw)
    val_bags, val_y = make_branch_signal_bags(np.random.default_rng(seed + 1), N_VAL, **kw)
    return train_bags, train_y, val_bags, val_y


def _permute_branch(bags: np.ndarray, branch: int, perm: np.ndarray) -> np.ndarray:
    """Give every bag the branch block of bag ``perm[i]``; the other branch stays in place."""
    block = slice(branch * BRANCH_DIM, (branch + 1) * BRANCH_DIM)
    out = bags.copy()
    out[:, :, block] = bags[perm][:, :, block]
    return out


def test_v4_learns_branch_two_signal_tracer():
    """Tracer: one seeded V4 run through the shared trainer learns a signal that exists only in branch 2."""
    with _within_budget():
        train_bags, train_y, val_bags, val_y = _fixture(11)
        result = _fit(_dual_cfg(), train_bags, train_y, val_bags, val_y)
        assert result.model.architecture == "dual_path_abmil"
        assert result.val_metrics["accuracy"] >= 0.9


def test_signal_only_in_branch_two_is_learned():
    """FUS-01 / SC1: the decision follows the branch that carries the signal (V4, V3), not the noise branch (V1)."""
    with _within_budget():
        train_bags, train_y, val_bags, val_y = _fixture(11)
        v4 = _fit(_dual_cfg(), train_bags, train_y, val_bags, val_y)
        v3 = _fit(_dual_cfg(fusion="concat"), train_bags, train_y, val_bags, val_y)
        # V1 sees branch 1 (columns 0-15) only, which is pure noise.
        v1 = _fit(_dual_cfg(fusion="concat", dims=(BRANCH_DIM,)), train_bags, train_y, val_bags, val_y,
                  columns=slice(0, BRANCH_DIM))
        assert v4.val_metrics["accuracy"] >= 0.9
        assert v3.val_metrics["accuracy"] >= 0.9
        assert v1.val_metrics["accuracy"] <= 0.7

        perm = np.random.default_rng(99).permutation(N_VAL)
        assert not np.array_equal(perm, np.arange(N_VAL))
        assert _accuracy(v4.model, _permute_branch(val_bags, 1, perm), val_y) <= 0.7  # signal branch scrambled
        assert _accuracy(v4.model, _permute_branch(val_bags, 0, perm), val_y) >= 0.85  # noise branch scrambled


def test_constant_shift_signal_is_invisible_under_layernorm():
    """Pins RESEARCH Pitfall 1: LN_b removes a shift added to all 16 dims; input_norm 'none' is the control."""
    with _within_budget():
        train_bags, train_y, val_bags, val_y = _fixture(21, shift_dims=tuple(range(BRANCH_DIM)))
        with_ln = _fit(_dual_cfg(input_norm="layernorm"), train_bags, train_y, val_bags, val_y)
        without_ln = _fit(_dual_cfg(input_norm="none"), train_bags, train_y, val_bags, val_y)
        assert with_ln.val_metrics["accuracy"] <= 0.7
        assert without_ln.val_metrics["accuracy"] >= 0.9  # positive control: the fixture is learnable


def test_gradients_reach_both_branches():
    with _within_budget():
        torch.manual_seed(0)
        model = build_model("dual_path_abmil", _dual_cfg()).train()
        train_bags, train_y, _, _ = _fixture(31)
        positive = int(np.flatnonzero(train_y == 1)[0])
        bag = torch.from_numpy(train_bags[positive])
        loss = bag_loss(model(bag).logits, 1, None)
        model.zero_grad(set_to_none=True)
        loss.backward()
        for index in (0, 1):
            grad = model.instance_encoder.aligners[index].proj.weight.grad
            assert grad is not None and bool((grad != 0).any()), f"no gradient on aligners.{index}.proj.weight"


def test_eval_deterministic():
    with _within_budget():
        torch.manual_seed(0)
        model = build_model("dual_path_abmil", _dual_cfg()).eval()
        train_bags, _, _, _ = _fixture(41)
        bag = torch.from_numpy(train_bags[1])
        with torch.no_grad():
            first = model(bag, return_contributions=True, return_instance_stats=True)
            second = model(bag, return_contributions=True, return_instance_stats=True)
        assert torch.equal(first.logits, second.logits)
        assert torch.equal(first.attention, second.attention)
        assert torch.equal(first.class_contribution, second.class_contribution)
        assert torch.equal(first.instance_stats["channel_gate_mean"], second.instance_stats["channel_gate_mean"])
