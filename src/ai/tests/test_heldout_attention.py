"""Phase 16 (16-04) attention semantics on top of the Phase 10 XAI-06 library (D-22..D-26, EVV-02).

Everything is synthetic: tiny ABMIL and tiny dual-path (V4-shaped) models on random bags, no data, no lock.
"""

from __future__ import annotations

import numpy as np
import pytest
import torch
from wsi_ai.evaluation import attention_checks as ac
from wsi_ai.inference import attention_probes as probes
from wsi_ai.models.abmil import ABMIL, ABMILConfig
from wsi_ai.models.factory import build_model

SEED = 1337
IN_DIM = 16
N_PATCHES = 40
N_PLANTED = 5
CFG = ABMILConfig(in_dim=IN_DIM, num_classes=2, hidden_dim=16, attention_dim=8, dropout=0.0, gated=True)
V4_CONFIG = {
    "in_dim": 12, "num_classes": 2, "hidden_dim": 8, "attention_dim": 4, "dropout": 0.0,
    "branch_roles": ["cnn", "transformer"], "branch_dims": [6, 6], "input_norm": "layernorm",
    "align_dim": 8, "align_dropout": 0.0, "fusion": "concat_channel_attention", "fusion_scope": "instance",
    "ca_reduction": 4,
}
PREREGISTERED_LEVELS = {"attention_head": "attention_uv", "encoder_and_head": "instance_encoder"}


def _make_bag(rng: np.random.Generator, label: int, n: int = N_PATCHES) -> torch.Tensor:
    x = rng.normal(size=(n, IN_DIM)).astype(np.float32)
    if label == 1:
        planted = rng.choice(n, size=min(N_PLANTED, n), replace=False)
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
    return [_make_bag(rng, 1) for _ in range(6)]


@pytest.fixture(scope="module")
def v4_model() -> torch.nn.Module:
    """A tiny dual-path V4 (channel attention) whose parameters are perturbed away from the init values."""
    torch.manual_seed(SEED)
    model = build_model("dual_path_abmil", V4_CONFIG)
    with torch.no_grad():
        for param in model.parameters():
            param.add_(0.5 * torch.randn_like(param))  # LayerNorm weights/biases must differ from the reset values
    model.eval()
    return model


# --------------------------------------------------------------------------------------
# Task 1: randomisation levels, determinism, dual-path coverage, seeded summary
# --------------------------------------------------------------------------------------


def test_cascade_stages_map_to_preregistered_levels() -> None:
    assert set(PREREGISTERED_LEVELS.values()) <= set(ac.CASCADE_STAGES)
    assert ac.CASCADE_STAGES.index("attention_uv") < ac.CASCADE_STAGES.index("instance_encoder")


def test_randomisation_deterministic_per_seed_parent_untouched(
    trained_model: ABMIL, class1_bags: list[torch.Tensor],
) -> None:
    bag = class1_bags[0]
    before = {name: tensor.detach().clone() for name, tensor in trained_model.state_dict().items()}
    original = probes.attention_for_bag(trained_model, bag, None)
    first = probes.attention_for_bag(probes.randomize_cascade(trained_model, "instance_encoder", 1337), bag, None)
    again = probes.attention_for_bag(probes.randomize_cascade(trained_model, "instance_encoder", 1337), bag, None)
    other = probes.attention_for_bag(probes.randomize_cascade(trained_model, "instance_encoder", 1338), bag, None)

    assert np.array_equal(first, again)
    assert not np.allclose(first, other)
    assert not np.allclose(first, original)
    after = trained_model.state_dict()
    assert set(after) == set(before)
    assert all(torch.equal(before[name], after[name]) for name in before)
    assert np.array_equal(probes.attention_for_bag(trained_model, bag, None), original)


def test_classifier_reinit_leaves_attention_unchanged(trained_model: ABMIL, class1_bags: list[torch.Tensor]) -> None:
    randomised = probes.randomize_cascade(trained_model, "classifier", SEED)
    assert not torch.equal(randomised.classifier.weight, trained_model.classifier.weight)
    for bag in class1_bags:
        original = probes.attention_for_bag(trained_model, bag, None)
        after = probes.attention_for_bag(randomised, bag, None)
        assert np.allclose(original, after, atol=1e-7)


def test_dual_path_instance_encoder_fully_reinitialised(v4_model: torch.nn.Module) -> None:
    randomised = probes.randomize_cascade(v4_model, "instance_encoder", 1337)
    parent = dict(v4_model.instance_encoder.named_parameters())
    child = dict(randomised.instance_encoder.named_parameters())
    assert set(parent) == set(child)
    names = sorted(parent)
    # The aligners (LayerNorm and Linear), the channel-attention fusion and the projection are all inside.
    for prefix in ("aligners.0.norm", "aligners.0.proj", "aligners.1.norm", "aligners.1.proj", "fusion.fc1", "fusion.fc2", "project"):
        assert any(name.startswith(prefix) for name in names), prefix
    unchanged = [name for name in names if torch.equal(parent[name], child[name])]
    assert unchanged == []
    # The parent was not touched.
    assert not any(torch.equal(parent[name], child[name]) for name in names)


def _randomisation_rows(model: torch.nn.Module, bags: list[torch.Tensor], stages: tuple[str, ...], seeds: range) -> list[dict]:
    rows: list[dict] = []
    for index, bag in enumerate(bags):
        original = probes.attention_for_bag(model, bag, None)
        for stage in stages:
            for seed in seeds:
                randomised = probes.attention_for_bag(probes.randomize_cascade(model, stage, seed), bag, None)
                rho, reason = ac.spearman(original, randomised)
                jaccard, _ = ac.topk_jaccard(original, randomised)
                rows.append({
                    "patient_key": f"p{index // 2}", "slide_id": f"s{index}", "stage": stage, "seed": seed,
                    "rho": rho, "jaccard": jaccard, "reason": reason,
                })
    return rows


def test_seeded_randomisation_summary_end_to_end(trained_model: ABMIL, class1_bags: list[torch.Tensor]) -> None:
    """Tracer: cascade -> attention -> rho and Jaccard -> cluster-bootstrap summary and the pre-registered flag."""
    stages = tuple(PREREGISTERED_LEVELS.values())
    rows = _randomisation_rows(trained_model, class1_bags, stages, range(1337, 1342))
    assert len(rows) == 2 * 5 * 6
    groups = [row["patient_key"] for row in rows]

    summary = ac.summarize_randomization_seeded(rows, groups=groups, B=300, seed=7)

    assert [entry["stage"] for entry in summary["stages"]] == ["attention_uv", "instance_encoder"]
    assert summary["seeds"] == [1337, 1338, 1339, 1340, 1341]
    for entry in summary["stages"]:
        assert entry["n_slides"] == 6 and entry["n_clusters"] == 3 and entry["n_rows"] == 30
        assert entry["n_undefined"] == 0 and entry["n_slides_undefined"] == 0
        assert entry["median"] is not None and entry["mean"] is not None
        low, high = entry["ci95"]
        assert low <= entry["mean"] <= high
        assert entry["ci_method"] == "cluster_bootstrap_percentile" and entry["B"] == 300
        assert 0.0 <= entry["mean_jaccard"] <= 1.0
        assert [s["n_seeds"] for s in entry["per_slide"]] == [5] * 6
    flag = summary["flag"]
    assert flag["stage"] == "instance_encoder" and flag["threshold"] == 0.5
    encoder = summary["stages"][1]
    assert flag["insensitive_to_parameters"] is bool(encoder["median_abs_rho"] >= 0.5)
    assert summary["caveat"] == ac.CAVEAT

    # Any row order gives the identical dict (the groups travel with their rows).
    order = np.random.default_rng(3).permutation(len(rows))
    shuffled = ac.summarize_randomization_seeded(
        [rows[i] for i in order], groups=[groups[i] for i in order], B=300, seed=7,
    )
    assert shuffled == summary


def _row(patient: str, stage: str, seed: int, rho: float | None, jaccard: float | None = 0.5) -> dict:
    return {"patient_key": patient, "stage": stage, "seed": seed, "rho": rho, "jaccard": jaccard,
            "reason": None if rho is not None else "constant_input"}


def test_seeded_summary_averages_seeds_counts_undefined_and_flags() -> None:
    rows = [
        _row("a", "instance_encoder", 1, 0.8), _row("a", "instance_encoder", 2, 0.6),
        _row("b", "instance_encoder", 1, -0.9), _row("b", "instance_encoder", 2, None),
        _row("c", "instance_encoder", 1, None), _row("c", "instance_encoder", 2, None),
        _row("a", "attention_uv", 1, 0.1), _row("a", "attention_uv", 2, 0.1),
        _row("b", "attention_uv", 1, 0.2), _row("b", "attention_uv", 2, 0.2),
    ]
    groups = [r["patient_key"] for r in rows]
    summary = ac.summarize_randomization_seeded(rows, groups=groups, B=100, seed=1)

    uv, enc = summary["stages"]
    assert (uv["stage"], enc["stage"]) == ("attention_uv", "instance_encoder")
    # a: mean(0.8, 0.6) = 0.7; b: only seed 1 is defined (-0.9); c: undefined, left out and never 0.
    assert [s["rho"] for s in enc["per_slide"]] == [pytest.approx(0.7), pytest.approx(-0.9), None]
    assert enc["n_rows"] == 6 and enc["n_undefined"] == 3 and enc["n_slides"] == 3 and enc["n_slides_undefined"] == 1
    assert enc["median"] == pytest.approx(-0.1) and enc["mean"] == pytest.approx(-0.1)
    assert enc["median_abs_rho"] == pytest.approx(0.8)
    assert summary["flag"]["insensitive_to_parameters"] is True  # median |rho| 0.8 >= 0.5 at the flag stage
    assert uv["median_abs_rho"] == pytest.approx(0.15)

    # A different flag stage and threshold change only the flag.
    other = ac.summarize_randomization_seeded(rows, groups=groups, B=100, seed=1, flag_abs_rho=0.9, flag_stage="attention_uv")
    assert other["flag"]["insensitive_to_parameters"] is False
    assert other["flag"]["rule"] == "median |rho| >= 0.9 at attention_uv"


def test_seeded_summary_undefined_everywhere_is_none_not_zero() -> None:
    rows = [_row("a", "instance_encoder", 1, None), _row("b", "instance_encoder", 1, None)]
    summary = ac.summarize_randomization_seeded(rows, groups=["a", "b"], B=50, seed=1)
    (entry,) = summary["stages"]
    assert entry["median"] is None and entry["mean"] is None and entry["ci95"] is None
    assert entry["reason"] == "no_defined_rho" and entry["n_undefined"] == 2
    assert summary["flag"]["insensitive_to_parameters"] is None
    assert summary["flag"]["reason"] == "no_defined_rho"

    missing = ac.summarize_randomization_seeded([_row("a", "attention_uv", 1, 0.3)], groups=["a"], B=50, seed=1)
    assert missing["flag"]["insensitive_to_parameters"] is None
    assert missing["flag"]["reason"] == "flag_stage_not_run"


def test_seeded_summary_validates_inputs() -> None:
    rows = [_row("a", "instance_encoder", 1, 0.3)]
    with pytest.raises(ValueError):
        ac.summarize_randomization_seeded(rows, groups=[], B=10, seed=1)
    with pytest.raises(ValueError):
        ac.summarize_randomization_seeded([_row("a", "bogus", 1, 0.3)], groups=["a"], B=10, seed=1)
    with pytest.raises(ValueError):
        ac.summarize_randomization_seeded(rows, groups=["a"], B=10, seed=1, flag_stage="bogus")
    with pytest.raises(ValueError):  # one slide split over two clusters
        ac.summarize_randomization_seeded(
            [_row("a", "instance_encoder", 1, 0.3), _row("a", "instance_encoder", 2, 0.4)],
            groups=["g1", "g2"], B=10, seed=1,
        )
