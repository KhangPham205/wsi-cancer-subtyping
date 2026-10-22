"""Ranked IR metrics with hand-computed values and R2 tie flags (Phase 17, D-18, D-19; 17-06 Task 2).

Synthetic toys only: no gold content, index or held-out item is read.
"""

from __future__ import annotations

import math
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from wsi_ai.evaluation.retrieval import (
    judged_at_k,
    kg_only_ties,
    mrr_at_k,
    ndcg_at_k,
    nugget_coverage,
    recall_at_k,
)
from wsi_ai.retrieval.fusion import RankedChunk

AI_ROOT = Path(__file__).resolve().parents[1]


def _ids(n: int) -> list[str]:
    return [f"c{i}" for i in range(1, n + 1)]


def test_recall_at_k_toy() -> None:
    ranked = _ids(10)
    grades = {"c1": 2, "c4": 2, "c8": 2, "c2": 1, "c3": 0}  # three grade-2 chunks judged
    assert recall_at_k(ranked, grades, 5) == (pytest.approx(2 / 3), None)  # c1, c4 in the top 5
    assert recall_at_k(ranked, grades, 3) == (pytest.approx(1 / 3), None)  # only c1 in ranks 1-3
    assert recall_at_k(ranked, grades, 10) == (1.0, None)
    # a grade-2 chunk that was never retrieved still counts in the denominator
    assert recall_at_k(ranked[:3], {**grades, "z": 2}, 10) == (pytest.approx(1 / 4), None)


def test_mrr_first_grade2_rank() -> None:
    ranked = _ids(10)
    value, reason = mrr_at_k(ranked, {"c3": 2, "c5": 2, "c1": 1}, 10)
    assert reason is None and value == pytest.approx(0.3333, abs=1e-4)
    # grade 2 judged but outside the top 10 -> a real zero, not an exclusion
    assert mrr_at_k(ranked, {"c11": 2, "c1": 1}, 10) == (0.0, None)
    assert mrr_at_k(ranked, {"c1": 2}, 10) == (1.0, None)
    # the cutoff counts: a grade 2 at rank 4 is invisible at k=3
    assert mrr_at_k(ranked, {"c4": 2}, 3) == (0.0, None)


def test_ndcg_hand_computed() -> None:
    ranked = ["a", "b", "c"]
    grades = {"a": 2, "b": 0, "c": 1}
    dcg = 3 / math.log2(2) + 0 / math.log2(3) + 1 / math.log2(4)  # 3.5
    ideal = 3 / math.log2(2) + 1 / math.log2(3) + 0 / math.log2(4)  # 3.6309
    value, reason = ndcg_at_k(ranked, grades, 3)
    assert reason is None
    assert value == pytest.approx(0.9639, abs=1e-4)
    assert value == pytest.approx(dcg / ideal, abs=1e-12)  # unrounded (D-19)
    # a perfect ranking scores exactly 1 even with extra judged chunks
    assert ndcg_at_k(["a", "c", "b"], grades, 3) == (pytest.approx(1.0), None)
    # the ideal ranking runs over every judged chunk of the group, not only the retrieved ones
    value, _ = ndcg_at_k(["c"], {"a": 2, "c": 1}, 3)
    assert value == pytest.approx(1.0 / (3 + 1 / math.log2(3)), abs=1e-12)


def test_ndcg_unjudged_counts_as_grade_zero() -> None:
    value, reason = ndcg_at_k(["x", "a"], {"a": 2}, 5)  # x is unjudged, so grade 0
    assert reason is None
    assert value == pytest.approx((3 / math.log2(3)) / 3.0)


def test_ndcg_no_relevant_returns_reason() -> None:
    ranked = _ids(4)
    grades = {"c1": 1, "c2": 0}  # judged, but no grade 2
    assert recall_at_k(ranked, grades, 5) == (None, "no_relevant_judged")
    assert mrr_at_k(ranked, grades, 10) == (None, "no_relevant_judged")
    assert ndcg_at_k(ranked, grades, 5) == (None, "no_relevant_judged")
    assert recall_at_k(ranked, {}, 5) == (None, "no_relevant_judged")


def test_nugget_coverage_counts_nuggets_not_chunks() -> None:
    item = SimpleNamespace(nuggets=(SimpleNamespace(nid="n1"), SimpleNamespace(nid="n2")))
    relevant = {"n1": frozenset({"c1", "c2"}), "n2": frozenset({"c9"})}
    # two relevant chunks of one nugget count once
    assert nugget_coverage(["c1", "c2"], item, relevant) == (0.5, None)
    assert nugget_coverage(["c1", "c9"], item, relevant) == (1.0, None)
    assert nugget_coverage(["c5"], item, relevant) == (0.0, None)
    assert nugget_coverage([], item, relevant) == (0.0, None)
    assert nugget_coverage(["c1"], SimpleNamespace(nuggets=()), relevant) == (None, "no_required_nuggets")


def test_judged_at_k() -> None:
    ranked = _ids(10)
    judged = set(ranked[:7]) | {"elsewhere"}
    assert judged_at_k(ranked, judged, 10) == (pytest.approx(0.7), None)
    assert judged_at_k(ranked, judged, 5) == (1.0, None)
    assert judged_at_k(ranked, set(), 10) == (0.0, None)
    assert judged_at_k([], judged, 10) == (None, "empty_ranking")
    # a short ranking is divided by what was returned, not by k
    assert judged_at_k(["c1", "zz"], {"c1"}, 10) == (0.5, None)


def test_kg_only_ties_flagged() -> None:
    def ranked(scores: list[float]) -> list[RankedChunk]:
        return [RankedChunk(f"c{i}", i, s, None, "kg") for i, s in enumerate(scores, start=1)]

    assert kg_only_ties(ranked([0.9, 0.5, 0.5, 0.1])) == (2, 3)
    assert kg_only_ties(ranked([0.9, 0.5, 0.4, 0.1])) == ()
    assert kg_only_ties(ranked([0.5, 0.5, 0.5])) == (1, 2, 3)
    assert kg_only_ties(ranked([0.9, 0.9, 0.5, 0.4, 0.4])) == (1, 2, 4, 5)
    assert kg_only_ties([]) == ()
    # input order does not matter: ranks decide the neighbours
    shuffled = list(reversed(ranked([0.9, 0.5, 0.5, 0.1])))
    assert kg_only_ties(shuffled) == (2, 3)


def test_k_must_be_positive() -> None:
    for fn in (recall_at_k, mrr_at_k, ndcg_at_k):
        with pytest.raises(ValueError):
            fn(["a"], {"a": 2}, 0)
    with pytest.raises(ValueError):
        judged_at_k(["a"], {"a"}, 0)


def test_retrieval_metrics_import_stays_light() -> None:
    code = (
        "import sys, wsi_ai.evaluation.retrieval, wsi_ai.evaluation.relevance; "
        "assert not {'torch', 'qdrant_client'} & set(sys.modules)"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=120, cwd=str(AI_ROOT), check=False
    )
    assert result.returncode == 0, result.stderr[-2000:]
