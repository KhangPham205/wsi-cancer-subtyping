"""XAI-06 attention sanity checks: torch-free numerics and torch probes (D-47..D-49, R-49).

Everything here is synthetic: a tiny gated ABMIL is trained on bags whose class-1 instances carry a
planted feature, so attention and deletion behaviour have a known ground truth.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import torch

from wsi_ai.evaluation import attention_checks as ac
from wsi_ai.inference import attention_probes as probes
from wsi_ai.models.abmil import ABMIL, ABMILConfig

AI_ROOT = Path(__file__).resolve().parents[1]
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


def test_topk_jaccard_identity_ties_and_mismatch() -> None:
    x = np.random.default_rng(SEED).random(50)
    assert ac.topk_jaccard(x, x.copy()) == (1.0, None)  # identical vectors
    # N = 50 -> k = 5; disjoint top sets give 0.0 (defined, not None).
    ascending = np.arange(50, dtype=float)
    assert ac.topk_jaccard(ascending, -ascending) == (0.0, None)
    # Partial overlap: top-5 of a = rows 45..49, top-5 of b = rows 47..49 plus 0 and 1 -> 3 / 7.
    b = ascending.copy()
    b[[0, 1]] = [100.0, 101.0]
    b[[45, 46]] = -1.0
    jac, reason = ac.topk_jaccard(ascending, b)
    assert reason is None and jac == pytest.approx(3 / 7)
    # Equal-valued attention picks the lowest indices: the tie rule of deletion_probe.
    flat = np.ones(20)
    descending = np.arange(20, 0, -1, dtype=float)  # top-2 = rows 0 and 1
    assert ac.topk_jaccard(flat, descending) == (1.0, None)  # k = 2 -> {0, 1} on both sides
    assert ac.topk_jaccard(flat, descending[::-1].copy()) == (0.0, None)
    # k = max(1, ceil(fraction * N)): 0.10 * 30 must give k = 3, not 4 (floating point), and N = 7 gives k = 1.
    thirty = np.arange(30, dtype=float)
    assert ac.topk_jaccard(thirty, thirty + 0.0, fraction=0.10) == (1.0, None)
    almost = thirty.copy()
    almost[26] = 100.0  # b's top-3 becomes {26, 29, 28}; with the k = 4 float bug both sets would be equal
    jac3, _ = ac.topk_jaccard(thirty, almost)
    assert jac3 == pytest.approx(2 / 4)  # a top-3 {29, 28, 27}, b top-3 {26, 29, 28}: 2 shared / 4 distinct
    seven = np.arange(7, dtype=float)
    swapped = seven.copy()
    swapped[[0, 6]] = swapped[[6, 0]]
    assert ac.topk_jaccard(seven, swapped) == (0.0, None)  # k = 1: {6} vs {0}
    # Length mismatch and empty input are undefined with a reason, never 0.
    assert ac.topk_jaccard(x, x[:-1]) == (None, "length_mismatch")
    assert ac.topk_jaccard(np.array([]), np.array([])) == (None, "empty_input")
    with pytest.raises(ValueError):
        ac.topk_jaccard(x, x, fraction=0.0)
    with pytest.raises(ValueError):
        ac.topk_jaccard(x, x, fraction=1.5)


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


# --------------------------------------------------------------------------------------
# Task 2: deletion probe, stability, summaries, split-agnostic import guard
# --------------------------------------------------------------------------------------


def test_deletion_top_beats_random_on_planted_signal(trained_model: ABMIL, class1_bags: list[torch.Tensor]) -> None:
    wins = 0
    for bag in class1_bags:
        with torch.inference_mode():
            probs = torch.softmax(trained_model(bag).logits, dim=0)
        target = int(torch.argmax(probs))
        attention = probes.attention_for_bag(trained_model, bag, None)
        record = probes.deletion_probe(trained_model, bag, attention, target, qs=(10,), n_random=20, seed=SEED)

        assert record.qs == (10,) and record.n_patches == N_PATCHES
        assert record.base_prob == pytest.approx(float(probs[target]), abs=1e-6)  # raw softmax probability
        assert record.drop_top[0] is not None and record.drop_random[0] is not None
        if record.drop_top[0] > record.drop_random[0]:
            wins += 1
    assert wins >= 8


def test_deletion_probe_edge_cases(trained_model: ABMIL, class1_bags: list[torch.Tensor]) -> None:
    bag = class1_bags[0]
    attention = probes.attention_for_bag(trained_model, bag, None)
    record = probes.deletion_probe(trained_model, bag, attention, 1, qs=(1, 5, 10, 20, 100), n_random=3, seed=SEED)
    assert record.qs == (1, 5, 10, 20, 100)
    assert record.drop_top[-1] is None and record.drop_random[-1] is None  # k_q >= N is not evaluated
    assert all(d is not None for d in record.drop_top[:-1])
    again = probes.deletion_probe(trained_model, bag, attention, 1, qs=(1, 5, 10, 20, 100), n_random=3, seed=SEED)
    assert again == record  # deterministic
    with pytest.raises(ValueError):
        probes.deletion_probe(trained_model, bag, attention[:-1], 1)
    with pytest.raises(ValueError):
        probes.deletion_probe(trained_model, bag, attention, 5)


def test_stability_identical_models_rho_one() -> None:
    x = np.random.default_rng(SEED).random(30)
    result = ac.stability({"a": x, "b": x.copy()})
    assert result["pairs"] == [{"a": "a", "b": "b", "rho": pytest.approx(1.0), "reason": None}]
    assert result["median_rho"] == pytest.approx(1.0)

    three = ac.stability({"m1": x, "m2": x.copy(), "m3": x.copy()})
    assert len(three["pairs"]) == 3
    assert ac.stability({"only": x}) == {"pairs": [], "median_rho": None}

    per_slide = [
        {"patient_key": f"p{i}", "inference_id": f"inf_{i}", "stability": ac.stability({"a": x, "b": x.copy()})}
        for i in range(3)
    ]
    summary = ac.summarize_stability(per_slide)
    assert summary["pairwise_median_rho"] == pytest.approx(1.0)
    assert summary["models"] == ["a", "b"]
    assert [row["patient_key"] for row in summary["per_slide"]] == ["p0", "p1", "p2"]


def test_summaries_have_ci_and_method(monkeypatch: pytest.MonkeyPatch) -> None:
    qs = (5, 10)
    records = [
        {"qs": qs, "drop_top": (0.30, 0.50), "drop_random": (0.10, 0.20)},
        {"qs": qs, "drop_top": (0.20, 0.40), "drop_random": (0.10, 0.10)},
        {"qs": qs, "drop_top": (0.40, 0.60), "drop_random": (0.20, 0.30)},
        {"qs": qs, "drop_top": (0.10, 0.30), "drop_random": (0.10, 0.20)},
        {"qs": qs, "drop_top": (0.50, 0.70), "drop_random": (0.20, 0.30)},
        {"qs": qs, "drop_top": (0.30, 0.50), "drop_random": (0.10, 0.20)},
    ]
    groups = ["p1", "p1", "p2", "p2", "p3", "p3"]

    calls: list[dict] = []
    real = ac.stats.cluster_bootstrap

    def spy(statistic, clusters, **kwargs):
        calls.append({"clusters": list(clusters), **kwargs})
        return real(statistic, clusters, **kwargs)

    monkeypatch.setattr(ac.stats, "cluster_bootstrap", spy)
    summary = ac.summarize_deletion(records, qs, groups=groups, B=200, seed=7)

    assert [c["clusters"] for c in calls] == [groups, groups]
    assert all(c["n_boot"] == 200 and c["seed"] == 7 for c in calls)
    assert summary["qs"] == [5, 10]
    assert [entry["q"] for entry in summary["per_q"]] == [5, 10]
    first = summary["per_q"][0]
    assert set(first) >= {"q", "mean_drop_top", "mean_drop_random", "mean_diff", "ci95", "ci_method", "B"}
    assert first["ci_method"] == "cluster_bootstrap_percentile"
    assert first["B"] == 200
    assert first["mean_drop_top"] == pytest.approx(0.30)
    assert first["mean_drop_random"] == pytest.approx(0.1333333333)
    assert first["mean_diff"] == pytest.approx(first["mean_drop_top"] - first["mean_drop_random"])
    low, high = first["ci95"]
    assert isinstance(low, float) and isinstance(high, float) and low <= first["mean_diff"] <= high

    default = ac.summarize_deletion(records, qs, groups=groups)
    assert all(entry["B"] == 2000 for entry in default["per_q"])
    with pytest.raises(ValueError):
        ac.summarize_deletion(records, qs, groups=groups[:-1])
    with pytest.raises(ValueError):
        ac.summarize_deletion(records, (7,), groups=groups)


def test_summarize_deletion_skips_unevaluated_q() -> None:
    records = [
        {"qs": (10, 100), "drop_top": (0.4, None), "drop_random": (0.2, None)},
        {"qs": (10, 100), "drop_top": (0.5, None), "drop_random": (0.1, None)},
    ]
    summary = ac.summarize_deletion(records, (10, 100), groups=["a", "b"], B=50)
    evaluated, skipped = summary["per_q"]
    assert evaluated["n"] == 2 and evaluated["mean_diff"] == pytest.approx(0.3)
    assert skipped["n"] == 0 and skipped["mean_diff"] is None and skipped["ci95"] is None
    assert skipped["reason"] == "no_evaluated_records"


def test_summarize_randomization_orders_stages_and_reports_undefined() -> None:
    rows = [
        {"patient_key": "p1", "inference_id": "i1", "stage": "instance_encoder", "rho": 0.1, "reason": None},
        {"patient_key": "p2", "inference_id": "i2", "stage": "instance_encoder", "rho": None, "reason": "constant_input"},
        {"patient_key": "p1", "inference_id": "i1", "stage": "classifier", "rho": 0.9, "reason": None},
        {"patient_key": "p2", "inference_id": "i2", "stage": "classifier", "rho": 0.8, "reason": None},
    ]
    summary = ac.summarize_randomization(rows)
    assert [c["stage"] for c in summary["cascade"]] == ["classifier", "instance_encoder"]
    last = summary["cascade"][1]
    assert last["n"] == 2 and last["n_undefined"] == 1 and last["median_rho"] == pytest.approx(0.1)
    assert summary["differs_heuristic"]["rule"] == "median_rho < 0.5"
    assert summary["differs_heuristic"]["by_stage"] == {"classifier": False, "instance_encoder": True}
    assert ac.CAVEAT == "attention is not explanation (Jain & Wallace 2019); association, not localisation"
    with pytest.raises(ValueError):
        ac.summarize_randomization([{"patient_key": "p", "inference_id": "i", "stage": "bogus", "rho": 0.0}])


def test_attention_library_split_agnostic_no_lock_import() -> None:
    code = (
        "import inspect, sys\n"
        "import wsi_ai.evaluation.attention_checks as ac\n"
        "import wsi_ai.inference.attention_probes as probes\n"
        "lock = 'test' + '_lock'\n"
        "assert not [m for m in sys.modules if m.endswith(lock)], [m for m in sys.modules if m.endswith(lock)]\n"
        "forbidden = {'split', 'label_csv', 'slide_ids'}\n"
        "for mod in (ac, probes):\n"
        "    for name, fn in inspect.getmembers(mod, inspect.isfunction):\n"
        "        if fn.__module__ != mod.__name__:\n"
        "            continue\n"
        "        bad = forbidden & set(inspect.signature(fn).parameters)\n"
        "        assert not bad, (mod.__name__, name, bad)\n"
        "print('ok')\n"
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + existing if existing else "")
    proc = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120, check=False)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "ok"
