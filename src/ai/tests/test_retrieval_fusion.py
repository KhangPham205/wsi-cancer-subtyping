"""Weighted RRF fusion, floor drops, modes and the short-circuit (D-25).

The hand-computed oracles come straight from CONTEXT D-25; the suite pins
the exact scores, the tie order and list-order independence.
"""

from __future__ import annotations

from types import SimpleNamespace

from wsi_ai.retrieval import fusion
from wsi_ai.retrieval.config import RetrieverConfig
from wsi_ai.retrieval.fusion import (
    KG_LIST_ID,
    RankedChunk,
    build_kg_list,
    build_lists,
    build_vector_list,
    fuse,
    fusion_weights,
    plan_list_order,
    should_short_circuit_followup,
)


def _ranked(chunk_id: str, rank: int, list_id: str, cosine: float | None = None) -> RankedChunk:
    return RankedChunk(chunk_id=chunk_id, rank=rank, score=cosine or 0.0, cosine=cosine, list_id=list_id)


def _lists() -> dict[str, list[RankedChunk]]:
    return {
        "definition": [_ranked("c1", 1, "definition", 0.9), _ranked("c2", 2, "definition", 0.8), _ranked("c3", 3, "definition", 0.7)],
        "morphology": [_ranked("c2", 1, "morphology", 0.85), _ranked("c4", 2, "morphology", 0.75)],
        KG_LIST_ID: [_ranked("c3", 1, KG_LIST_ID), _ranked("c2", 2, KG_LIST_ID)],
    }


def _weights() -> dict[str, float]:
    return {"definition": 1.0, "morphology": 0.8, KG_LIST_ID: 0.7}


def _plan(*facets: tuple[str, float], intent: str = "summary") -> SimpleNamespace:
    return SimpleNamespace(
        intent=intent,
        queries=[SimpleNamespace(facet_id=facet_id, weight=weight) for facet_id, weight in facets],
        linked_entities=(),
    )


def _hit(chunk_id: str, score: float) -> SimpleNamespace:
    return SimpleNamespace(chunk_id=chunk_id, score=score)


def test_rrf_hand_computed() -> None:
    fused = fuse(_lists(), _weights(), rrf_k=60)
    assert [(c.chunk_id, c.fused_score) for c in fused] == [
        ("c2", 0.040534),
        ("c3", 0.027348),
        ("c1", 0.016393),
        ("c4", 0.012903),
    ]
    assert [c.fused_rank for c in fused] == [1, 2, 3, 4]


def test_rrf_tie_breaks_by_chunk_id() -> None:
    lists = {
        "f1": [_ranked("a", 1, "f1", 0.9), _ranked("b", 2, "f1", 0.8)],
        "f2": [_ranked("b", 1, "f2", 0.9), _ranked("a", 2, "f2", 0.8)],
    }
    fused = fuse(lists, {"f1": 1.0, "f2": 1.0}, rrf_k=60)
    assert [(c.chunk_id, c.fused_score) for c in fused] == [("a", 0.032522), ("b", 0.032522)]


def test_rrf_list_order_independent() -> None:
    forward = fuse(_lists(), _weights(), rrf_k=60)
    reversed_lists = {key: _lists()[key] for key in reversed(list(_lists()))}
    backward = fuse(reversed_lists, _weights(), rrf_k=60)
    assert [(c.chunk_id, c.fused_score) for c in forward] == [
        (c.chunk_id, c.fused_score) for c in backward
    ]


def test_vector_list_floor_drops_and_ranks() -> None:
    ranked, dropped = build_vector_list(
        "morphology",
        [_hit("keep_hi", 0.9), _hit("keep_lo", 0.4), _hit("drop", 0.399999), _hit("drop2", 0.1)],
        similarity_floor=0.4,
    )
    assert [(entry.chunk_id, entry.rank) for entry in ranked] == [("keep_hi", 1), ("keep_lo", 2)]
    assert all(entry.cosine == round(entry.cosine, 6) for entry in ranked)
    assert [(entry.chunk_id, entry.stage, entry.reason, entry.list_id) for entry in dropped] == [
        ("drop", "floor", "below_similarity_floor", "morphology"),
        ("drop2", "floor", "below_similarity_floor", "morphology"),
    ]


def test_vector_list_orders_by_score_then_chunk_id() -> None:
    ranked, _ = build_vector_list(
        "f",
        [_hit("b", 0.8), _hit("a", 0.8), _hit("c", 0.9)],
        similarity_floor=0.0,
    )
    assert [entry.chunk_id for entry in ranked] == ["c", "a", "b"]
    assert [entry.rank for entry in ranked] == [1, 2, 3]


def test_kg_list_resolves_through_by_chunk_id() -> None:
    evidence = [
        SimpleNamespace(chunk_id="present_a", edge_id="e:1", hop=1, seed="s", path=("s", "a")),
        SimpleNamespace(chunk_id="missing", edge_id="e:1", hop=1, seed="s", path=("s", "a")),
        SimpleNamespace(chunk_id="present_b", edge_id="e:2", hop=2, seed="s", path=("s", "a", "b")),
    ]
    ranked, dropped = build_kg_list(evidence, {"present_a": 0, "present_b": 1})
    assert [(entry.chunk_id, entry.rank) for entry in ranked] == [("present_a", 1), ("present_b", 2)]
    assert [(entry.chunk_id, entry.stage, entry.reason) for entry in dropped] == [
        ("missing", "floor", "kg_evidence_invalid")
    ]


def test_modes_vector_only_and_kg_only() -> None:
    plan = _plan(("definition", 1.0), ("morphology", 0.8))
    by_chunk_id = {"c1": 0, "c2": 1}
    hits = {"definition": [_hit("c1", 0.9)], "morphology": [_hit("c2", 0.8)]}
    expansion = [SimpleNamespace(chunk_id="c1", edge_id="e:1", hop=1, seed="s", path=("s",))]

    hybrid = build_lists(
        plan=plan, vector_hits=hits, expansion_chunks=expansion,
        by_chunk_id=by_chunk_id, config=RetrieverConfig(),
    )
    assert set(hybrid.lists) == {"definition", "morphology", KG_LIST_ID}

    vector_only = build_lists(
        plan=plan, vector_hits=hits, expansion_chunks=expansion,
        by_chunk_id=by_chunk_id, config=RetrieverConfig(mode="vector_only"),
    )
    assert set(vector_only.lists) == {"definition", "morphology"}

    kg_only = build_lists(
        plan=plan, vector_hits=hits, expansion_chunks=expansion,
        by_chunk_id=by_chunk_id, config=RetrieverConfig(mode="kg_only"),
    )
    assert set(kg_only.lists) == {KG_LIST_ID}
    assert kg_only.dropped == ()


def test_build_lists_unknown_facet_rejected() -> None:
    plan = _plan(("definition", 1.0))
    try:
        build_lists(
            plan=plan, vector_hits={"nope": [_hit("c1", 0.9)]},
            expansion_chunks=(), by_chunk_id={}, config=RetrieverConfig(),
        )
    except ValueError as exc:
        assert "unknown facets" in str(exc)
    else:  # pragma: no cover — fail-closed, must raise
        raise AssertionError("unknown facet hits were accepted")


def test_fuse_missing_weight_rejected() -> None:
    try:
        fuse({"f1": [_ranked("a", 1, "f1", 0.9)]}, {}, rrf_k=60)
    except ValueError as exc:
        assert "without weights" in str(exc)
    else:  # pragma: no cover — fail-closed, must raise
        raise AssertionError("unweighted fusion list was accepted")


def test_short_circuit_predicate() -> None:
    assert should_short_circuit_followup(intent="follow_up", linked_entities=[], question_kept=0) is True
    assert should_short_circuit_followup(intent="follow_up", linked_entities=["n"], question_kept=0) is False
    assert should_short_circuit_followup(intent="follow_up", linked_entities=[], question_kept=2) is False
    assert should_short_circuit_followup(intent="summary", linked_entities=[], question_kept=0) is False


def test_fuse_attaches_vector_cosines_and_kg_signals() -> None:
    signal = fusion.KgSignal(edge_id="e:1", hop=1, seed="s", path=("s", "a"))
    fused = fuse(_lists(), _weights(), rrf_k=60, kg_signals={"c2": signal, "c3": signal})
    by_id = {c.chunk_id: c for c in fused}
    assert by_id["c2"].kg == (signal,)
    assert by_id["c2"].vector == {"definition": 0.8, "morphology": 0.85}
    assert by_id["c1"].kg == ()
    assert by_id["c1"].vector == {"definition": 0.9}


def test_plan_list_order_and_weights() -> None:
    plan = _plan(("definition", 1.0), ("morphology", 0.8))
    assert plan_list_order(plan) == ["definition", "morphology", KG_LIST_ID]
    assert plan_list_order(plan, with_kg=False) == ["definition", "morphology"]
    config = RetrieverConfig()
    assert fusion_weights(plan, config) == {"definition": 1.0, "morphology": 0.8, KG_LIST_ID: 0.7}
