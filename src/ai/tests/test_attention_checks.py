"""XAI-06 attention sanity checks: torch-free numerics and torch probes (D-47..D-49, R-49).

Everything here is synthetic: a tiny gated ABMIL is trained on bags whose class-1 instances carry a
planted feature, so attention and deletion behaviour have a known ground truth.
"""

from __future__ import annotations

import numpy as np
import pytest
import torch

from wsi_ai.evaluation import attention_checks as ac
from wsi_ai.inference import attention_probes as probes
from wsi_ai.models.abmil import ABMIL, ABMILConfig

SEED = 1337
IN_DIM = 16
N_PATCHES = 40
N_PLANTED = 5
CFG = ABMILConfig(in_dim=IN_DIM, num_classes=2, hidden_dim=16, attention_dim=8, dropout=0.0, gated=True)


def _make_bag(rng: np.random.Generator, label: int) -> torch.Tensor:
    x = rng.normal(size=(N_PATCHES, IN_DIM)).astype(np.float32)
    if label == 1:
        planted = rng.choice(N_PATCHES, size=N_PLANTED, replace=False)
        x[planted, 0] += 3.0
        x[planted, 1] -= 3.0
    return torch.from_numpy(x)


@pytest.fixture(scope="module")
def trained_model() -> ABMIL:
    """A tiny gated ABMIL trained ~200 Adam steps on CPU with a planted class-1 signal."""
    torch.manual_seed(SEED)
    rng = np.random.default_rng(SEED)
    model = ABMIL(CFG)
    optimiser = torch.optim.Adam(model.parameters(), lr=1e-2)
    model.train()
    for step in range(200):
        label = step % 2
        bag = _make_bag(rng, label)
        loss = torch.nn.functional.cross_entropy(model(bag).logits[None], torch.tensor([label]))
        optimiser.zero_grad()
        loss.backward()
        optimiser.step()
    model.eval()
    return model


@pytest.fixture(scope="module")
def class1_bags() -> list[torch.Tensor]:
    rng = np.random.default_rng(SEED + 1)
    return [_make_bag(rng, 1) for _ in range(10)]


def _params(module: torch.nn.Module) -> list[torch.Tensor]:
    return [p.detach().clone() for p in module.parameters()]


def _same(a: torch.nn.Module, b: torch.nn.Module) -> bool:
    return all(torch.equal(x, y) for x, y in zip(_params(a), _params(b), strict=True))


# --------------------------------------------------------------------------------------
# Task 1: spearman, randomisation cascade
# --------------------------------------------------------------------------------------


def test_spearman_basic_and_constant_none() -> None:
    x = np.arange(10, dtype=float)
    assert ac.spearman(x, x * 3 + 1) == (pytest.approx(1.0), None)
    assert ac.spearman(x, -x) == (pytest.approx(-1.0), None)
    # Ties are averaged: [1, 2, 2, 3] against itself is a perfect rank correlation.
    tied = np.array([1.0, 2.0, 2.0, 3.0])
    assert ac.spearman(tied, tied)[0] == pytest.approx(1.0)
    # Known value with a tie: ranks (1, 2.5, 2.5, 4) vs (1, 2, 3, 4).
    rho, reason = ac.spearman(tied, np.array([1.0, 2.0, 3.0, 4.0]))
    assert reason is None
    assert rho == pytest.approx(0.9486832980505138)
    assert ac.spearman(np.ones(5), x[:5]) == (None, "constant_input")
    assert ac.spearman(x[:5], np.full(5, 2.0)) == (None, "constant_input")
    assert ac.spearman(np.array([1.0]), np.array([2.0])) == (None, "too_few_values")
    with pytest.raises(ValueError):
        ac.spearman(x, x[:5])


def test_randomize_cascade_changes_only_target_layers(trained_model: ABMIL) -> None:
    before = {name: p.detach().clone() for name, p in trained_model.named_parameters()}
    randomised = probes.randomize_cascade(trained_model, "attention_w", seed=SEED)

    assert randomised is not trained_model
    assert not _same(randomised.classifier, trained_model.classifier)
    assert not _same(randomised.attention_w, trained_model.attention_w)
    assert _same(randomised.instance_encoder, trained_model.instance_encoder)
    assert _same(randomised.attention_v, trained_model.attention_v)
    assert _same(randomised.attention_u, trained_model.attention_u)
    for name, p in trained_model.named_parameters():
        assert torch.equal(before[name], p), f"source model parameter {name} changed"

    # Cumulative: the attention_uv stage also re-initialises attention_u and attention_v.
    uv = probes.randomize_cascade(trained_model, "attention_uv", seed=SEED)
    assert not _same(uv.attention_u, trained_model.attention_u)
    assert not _same(uv.attention_v, trained_model.attention_v)
    assert _same(uv.instance_encoder, trained_model.instance_encoder)
    # Deterministic for a fixed seed.
    again = probes.randomize_cascade(trained_model, "attention_uv", seed=SEED)
    assert _same(uv.attention_v, again.attention_v)
    with pytest.raises(ValueError):
        probes.randomize_cascade(trained_model, "not_a_stage", seed=SEED)


def test_randomized_attention_decorrelates(trained_model: ABMIL, class1_bags: list[torch.Tensor]) -> None:
    fully = probes.randomize_cascade(trained_model, "instance_encoder", seed=SEED)
    identical = probes.randomize_cascade(trained_model, "classifier", seed=SEED)  # attention untouched
    rho_random: list[float] = []
    rho_same: list[float] = []
    for bag in class1_bags:
        original = probes.attention_for_bag(trained_model, bag, None)
        assert original.dtype == np.float64 and original.shape == (N_PATCHES,)
        rho, reason = ac.spearman(original, probes.attention_for_bag(fully, bag, None))
        assert reason is None and rho is not None
        rho_random.append(rho)
        rho_same.append(ac.spearman(original, probes.attention_for_bag(identical, bag, None))[0])

    assert float(np.median(rho_random)) < 0.5
    assert all(r == pytest.approx(1.0) for r in rho_same)
