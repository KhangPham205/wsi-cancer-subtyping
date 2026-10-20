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


# --------------------------------------------------------------------------------------
# Task 2: deletion counts and flip rates, stability CIs, channel-gate summary
# --------------------------------------------------------------------------------------


class _Out:
    def __init__(self, logits: torch.Tensor) -> None:
        self.logits = logits


class _SumModel(torch.nn.Module):
    """Stub with known behaviour: 2-class logits ``[sum(bag[:, 0]) - 5, 0]`` (class 0 wins while the sum is > 5)."""

    def forward(self, bag: torch.Tensor, instance_chunk_size: int | None = None) -> _Out:
        return _Out(torch.stack([bag[:, 0].sum() - 5.0, torch.zeros(())]))


def _signal_bag(n: int = 10) -> tuple[torch.Tensor, np.ndarray]:
    """Row 0 carries almost all the class-0 signal (10.0 against 0.1 per other row); attention ranks row 0 first."""
    bag = torch.zeros(n, 4)
    bag[:, 0] = 0.1
    bag[0, 0] = 10.0
    attention = np.full(n, 0.1 / (n - 1))
    attention[0] = 0.9
    return bag, attention


def test_deletion_count_ceil_min_one_keeps_one_patch(trained_model: ABMIL, monkeypatch: pytest.MonkeyPatch) -> None:
    sizes: list[int] = []
    real = probes._score

    def spy(model: torch.nn.Module, bag: torch.Tensor, target_index: int, chunk: int | None) -> tuple[float, int]:
        sizes.append(int(bag.shape[0]))
        return real(model, bag, target_index, chunk)

    monkeypatch.setattr(probes, "_score", spy)
    rng = np.random.default_rng(5)

    def probe(n: int, qs: tuple[int, ...]) -> probes.DeletionRecord:
        sizes.clear()
        bag = torch.from_numpy(rng.normal(size=(n, IN_DIM)).astype(np.float32))
        attention = probes.attention_for_bag(trained_model, bag, None)
        return probes.deletion_probe(trained_model, bag, attention, 0, qs=qs, n_random=2, seed=SEED)

    # N=7, q=1: k = max(1, ceil(0.07)) = 1, so the reduced bag keeps 6 rows (calls: base, top, 2 random).
    record = probe(7, (1,))
    assert sizes == [7, 6, 6, 6] and record.drop_top[0] is not None
    # N=50, q=10: k = 5, reduced bag 45.
    probe(50, (10,))
    assert sizes == [50, 45, 45, 45]
    # N=7, q=20: k = ceil(1.4) = 2, reduced bag 5.
    probe(7, (20,))
    assert sizes == [7, 5, 5, 5]
    # N=1: k >= N for every q, so nothing is removed and every entry is None (never 0).
    single = probe(1, (1, 5, 10, 20, 100))
    assert sizes == [1]
    assert single.drop_top == (None,) * 5 and single.drop_random == (None,) * 5
    assert single.flip_top == (None,) * 5 and single.flip_random_rate == (None,) * 5


def test_deletion_top_drops_more_than_random_on_planted_signal(
    trained_model: ABMIL, class1_bags: list[torch.Tensor], monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[object] = []
    real = np.random.default_rng

    def spy(seed: object = None) -> np.random.Generator:
        calls.append(seed)
        return real(seed)

    monkeypatch.setattr(np.random, "default_rng", spy)
    diffs: list[float] = []
    records = []
    for bag in class1_bags:
        with torch.inference_mode():
            target = int(torch.argmax(trained_model(bag).logits))
        attention = probes.attention_for_bag(trained_model, bag, None)
        record = probes.deletion_probe(trained_model, bag, attention, target, qs=(10,), n_random=20, seed=SEED)
        again = probes.deletion_probe(trained_model, bag, attention, target, qs=(10,), n_random=20, seed=SEED)
        assert again == record  # repeating the call gives identical records
        assert record.drop_top[0] is not None and record.drop_random[0] is not None
        diffs.append(record.drop_top[0] - record.drop_random[0])
        records.append(record)
    assert float(np.mean(diffs)) > 0.0
    # The random baseline comes from default_rng((seed, int(q))) as the library does (D-24 amendment).
    assert calls and all(c == (SEED, 10) for c in calls)
    summary = ac.summarize_deletion(records, (10,), groups=[f"p{i // 2}" for i in range(len(records))], B=100, seed=7)
    assert summary["per_q"][0]["mean_diff"] > 0.0


def test_deletion_flip_rates_reported_per_q() -> None:
    model = _SumModel()
    bag, attention = _signal_bag(10)
    record = probes.deletion_probe(model, bag, attention, 0, qs=(10, 20, 100), n_random=20, seed=SEED)

    # Removing row 0 (the top-attended patch) drops the sum below 5, so the argmax flips to class 1.
    assert record.flip_top == (True, True, None)
    assert record.drop_top[0] is not None and record.drop_top[0] > 0.5
    # Random k=1 removals flip only when they pick row 0; the draws are reproducible from the library RNG.
    rng = np.random.default_rng((SEED, 10))
    hits = sum(int(rng.choice(10, size=1, replace=False)[0] == 0) for _ in range(20))
    assert record.flip_random_rate[0] == pytest.approx(hits / 20)
    assert 0.0 <= record.flip_random_rate[1] <= 1.0 and record.flip_random_rate[2] is None
    assert record == probes.deletion_probe(model, bag, attention, 0, qs=(10, 20, 100), n_random=20, seed=SEED)

    records = [record, record]
    summary = ac.summarize_deletion(records, (10, 20, 100), groups=["a", "b"], B=50, seed=1)
    first, second, third = summary["per_q"]
    assert first["flip_rate_top"] == pytest.approx(1.0) and second["flip_rate_top"] == pytest.approx(1.0)
    assert first["flip_rate_random"] == pytest.approx(hits / 20)
    assert third["flip_rate_top"] is None and third["flip_rate_random"] is None  # not evaluated, never 0

    # Legacy mappings without flip fields keep working and report no flip rate (None, never 0).
    legacy = ac.summarize_deletion(
        [{"qs": (10,), "drop_top": (0.4,), "drop_random": (0.2,)}] * 2, (10,), groups=["a", "b"], B=50,
    )
    assert legacy["per_q"][0]["flip_rate_top"] is None and legacy["per_q"][0]["flip_rate_random"] is None


def test_stability_pairs_and_topk_jaccard() -> None:
    rng = np.random.default_rng(11)
    per_slide = []
    for index in range(8):
        by_model = {name: rng.random(30) for name in ("m3", "m1", "m2")}
        per_slide.append({"patient_key": f"p{index // 2}", "stability": ac.stability(by_model, jaccard_fraction=0.10)})
    pairs = per_slide[0]["stability"]["pairs"]
    assert [(p["a"], p["b"]) for p in pairs] == [("m1", "m2"), ("m1", "m3"), ("m2", "m3")]  # 3 sorted pairs
    assert all(0.0 <= p["jaccard"] <= 1.0 and p["jaccard_reason"] is None for p in pairs)
    # Without the option the Phase 10 pair records are unchanged.
    assert set(ac.stability({"a": rng.random(5), "b": rng.random(5)})["pairs"][0]) == {"a", "b", "rho", "reason"}

    groups = [row["patient_key"] for row in per_slide]
    summary = ac.summarize_stability_ci(per_slide, groups=groups, B=200, seed=7)
    for name in ("rho", "jaccard"):
        entry = summary[name]
        assert entry["n_slides"] == 8 and entry["n_clusters"] == 4 and entry["n_pairs"] == 24
        assert entry["n_undefined_pairs"] == 0 and entry["n_slides_undefined"] == 0
        assert entry["median"] is not None and entry["mean"] is not None
        low, high = entry["ci95"]
        assert low <= entry["mean"] <= high
        assert entry["ci_method"] == "cluster_bootstrap_percentile" and entry["B"] == 200
    assert summary["models"] == ["m1", "m2", "m3"]
    expected = np.mean([np.mean([p["rho"] for p in row["stability"]["pairs"]]) for row in per_slide])
    assert summary["rho"]["mean"] == pytest.approx(float(expected))
    assert summary["caveat"] == ac.CAVEAT

    # A constant vector is undefined for Spearman, counted as undefined and never averaged as 0.
    constant = {"m1": np.ones(30), "m2": rng.random(30), "m3": rng.random(30)}
    flat = {"m1": np.ones(30), "m2": np.ones(30)}
    rows = [
        {"patient_key": "pa", "stability": ac.stability(constant, jaccard_fraction=0.10)},
        {"patient_key": "pb", "stability": ac.stability(flat, jaccard_fraction=0.10)},
        {"patient_key": "pc", "stability": per_slide[0]["stability"]},
    ]
    assert ac.spearman(np.ones(30), constant["m2"]) == (None, "constant_input")
    undefined = ac.summarize_stability_ci(rows, groups=["pa", "pb", "pc"], B=50, seed=1)
    rho = undefined["rho"]
    assert rho["n_undefined_pairs"] == 3 and rho["n_slides_undefined"] == 1 and rho["n_pairs"] == 7
    only_defined = [
        constant_pair["rho"] for constant_pair in rows[0]["stability"]["pairs"] if constant_pair["rho"] is not None
    ]
    assert len(only_defined) == 1
    slide_rhos = [only_defined[0], float(np.mean([p["rho"] for p in per_slide[0]["stability"]["pairs"]]))]
    assert rho["mean"] == pytest.approx(float(np.mean(slide_rhos)))
    assert [s["rho"] for s in undefined["per_slide"]][1] is None
    with pytest.raises(ValueError):
        ac.summarize_stability_ci(rows, groups=["pa"], B=50, seed=1)


def test_channel_gate_summary_only_for_channel_attention() -> None:
    gate = np.array([[0.2, 0.8], [0.4, 0.6], [0.6, 0.4], [0.8, 0.2]])
    attention = np.array([0.7, 0.1, 0.1, 0.1])
    summary, reason = ac.channel_gate_summary(gate, attention)
    assert reason is None and summary is not None
    assert summary["n_patches"] == 4 and summary["n_branches"] == 2
    assert summary["mean_gate"] == pytest.approx([0.5, 0.5])
    assert summary["attention_weighted_gate"] == pytest.approx([0.32, 0.68])
    assert summary["label"] == "channel-gate summary, not importance; association only"
    # Attention that does not sum to one is renormalised, not trusted.
    scaled, _ = ac.channel_gate_summary(gate, attention * 3.0)
    assert scaled["attention_weighted_gate"] == pytest.approx([0.32, 0.68])
    # Models without a channel gate (V0-V3, V5) have no summary: None plus a reason, never zeros.
    assert ac.channel_gate_summary(None, attention) == (None, "no_channel_gate")
    assert ac.channel_gate_summary(np.zeros((0, 2)), np.zeros(0)) == (None, "empty_input")
    assert ac.channel_gate_summary(gate, np.zeros(4)) == (None, "attention_sum_not_positive")
    with pytest.raises(ValueError):
        ac.channel_gate_summary(gate, attention[:-1])
    with pytest.raises(ValueError):
        ac.channel_gate_summary(gate[:, 0], attention)  # must be [N, B]
