"""Dedup plus facet-first budget selection (D-27, D-28, D-30 part)."""

from __future__ import annotations

from wsi_ai.retrieval.config import RetrieverConfig
from wsi_ai.retrieval.fusion import FusedCandidate
from wsi_ai.retrieval.provenance import NON_PROVENANCE_REASONS
from wsi_ai.retrieval.selection import SelectionResult, select


def _cand(chunk_id: str, rank: int, score: float, ranks: dict, vector: dict | None = None) -> FusedCandidate:
    return FusedCandidate(
        chunk_id=chunk_id,
        fused_rank=rank,
        fused_score=score,
        ranks=dict(ranks),
        vector=dict(vector or {}),
        kg=(),
    )


def _payload(source: str, tokens: int, span: tuple[int, int] = (0, 10)) -> dict:
    return {
        "source_id": source,
        "token_count_est": tokens,
        "char_start": span[0],
        "char_end": span[1],
    }


def _base(
    fused: list[FusedCandidate],
    lists: dict[str, list[str]],
    order: list[str],
    payloads: dict[str, dict],
    vectors: dict[str, list[float]],
    **config_kwargs,
) -> SelectionResult:
    overrides: dict = {
        "max_items": 6,
        "max_tokens_est": 1800,
        "per_source_cap": 3,
        "dedup_span_overlap": 0.5,
        "dedup_cosine": 0.95,
    }
    overrides.update(config_kwargs)
    config = RetrieverConfig(**overrides)
    return select(
        fused=fused, lists=lists, plan_order=order,
        payloads=payloads, vectors=vectors, config=config,
    )


V_A = [1.0, 0.0, 0.0]
V_B = [0.0, 1.0, 0.0]
V_C = [0.0, 0.0, 1.0]
V_D = [1.0, 1.0, 0.0]


def test_facet_first_then_score_fill() -> None:
    fused = [
        _cand("y", 1, 0.05, {"definition": 2}, {"definition": 0.8}),
        _cand("x", 2, 0.04, {"definition": 1}, {"definition": 0.9}),
        _cand("z", 3, 0.03, {"morphology": 1}, {"morphology": 0.85}),
    ]
    result = _base(
        fused,
        {"definition": ["x", "y"], "morphology": ["z"], "kg": []},
        ["definition", "morphology", "kg"],
        {"x": _payload("s1", 5), "y": _payload("s2", 5), "z": _payload("s3", 5)},
        {"x": V_A, "y": V_B, "z": V_C},
    )
    assert [(item.key, item.chunk_id, item.selected_by, item.facet_id) for item in result.selected] == [
        ("E1", "x", "facet_first", "definition"),
        ("E2", "z", "facet_first", "morphology"),
        ("E3", "y", "score_fill", "definition"),
    ]
    assert result.empty_reason is None


def test_never_truncates_skips() -> None:
    fused = [
        _cand("big", 1, 0.05, {"definition": 1}, {"definition": 0.9}),
        _cand("small", 2, 0.04, {"definition": 2}, {"definition": 0.8}),
    ]
    result = _base(
        fused,
        {"definition": ["big", "small"]},
        ["definition"],
        {"big": _payload("s1", 20), "small": _payload("s2", 5)},
        {"big": V_A, "small": V_B},
        max_tokens_est=10,
    )
    assert [item.chunk_id for item in result.selected] == ["small"]
    assert [(entry.chunk_id, entry.stage, entry.reason) for entry in result.dropped] == [
        ("big", "budget", "budget_tokens")
    ]
    assert result.used_tokens_est == 5


def test_per_source_cap() -> None:
    fused = [
        _cand("a", 1, 0.05, {"definition": 1}, {"definition": 0.9}),
        _cand("b", 2, 0.04, {"definition": 2}, {"definition": 0.8}),
    ]
    result = _base(
        fused,
        {"definition": ["a", "b"]},
        ["definition"],
        {"a": _payload("s1", 5, (0, 10)), "b": _payload("s1", 5, (20, 30))},
        {"a": V_A, "b": V_B},
        per_source_cap=1,
    )
    assert [item.chunk_id for item in result.selected] == ["a"]
    assert [(entry.chunk_id, entry.reason) for entry in result.dropped] == [("b", "per_source_cap")]


def test_max_items_cap() -> None:
    fused = [
        _cand("a", 1, 0.05, {"definition": 1}, {"definition": 0.9}),
        _cand("b", 2, 0.04, {"morphology": 1}, {"morphology": 0.8}),
    ]
    result = _base(
        fused,
        {"definition": ["a"], "morphology": ["b"]},
        ["definition", "morphology"],
        {"a": _payload("s1", 5), "b": _payload("s2", 5)},
        {"a": V_A, "b": V_B},
        max_items=1,
    )
    assert [item.chunk_id for item in result.selected] == ["a"]
    assert [(entry.chunk_id, entry.reason) for entry in result.dropped] == [("b", "budget_items")]


def test_refusal_precedence_source_then_items_then_tokens() -> None:
    fused = [
        _cand("a", 1, 0.05, {"definition": 1}, {"definition": 0.9}),
        _cand("b", 2, 0.04, {"definition": 2}, {"definition": 0.8}),
        _cand("c", 3, 0.03, {"morphology": 1}, {"morphology": 0.7}),
    ]
    result = _base(
        fused,
        {"definition": ["a", "b"], "morphology": ["c"]},
        ["definition", "morphology"],
        {"a": _payload("s1", 5, (0, 10)), "b": _payload("s1", 5, (20, 30)), "c": _payload("s2", 5, (40, 50))},
        {"a": V_A, "b": V_B, "c": V_C},
        max_items=1,
        per_source_cap=1,
    )
    assert [item.chunk_id for item in result.selected] == ["a"]
    assert {entry.chunk_id: entry.reason for entry in result.dropped} == {
        "b": "per_source_cap",
        "c": "budget_items",
    }


def test_dedup_span_overlap() -> None:
    fused = [
        _cand("a", 1, 0.05, {"definition": 1}, {"definition": 0.9}),
        _cand("b", 2, 0.04, {"definition": 2}, {"definition": 0.8}),
        _cand("c", 3, 0.03, {"definition": 3}, {"definition": 0.7}),
    ]
    result = _base(
        fused,
        {"definition": ["a", "b", "c"]},
        ["definition"],
        {
            "a": _payload("s1", 5, (0, 10)),
            "b": _payload("s1", 5, (5, 15)),  # 5/10 of the shorter span
            "c": _payload("s1", 5, (6, 16)),  # overlaps dropped b, not kept a (4/10)
        },
        {"a": V_A, "b": V_B, "c": V_C},
    )
    assert [item.chunk_id for item in result.selected] == ["a", "c"]
    assert [(entry.chunk_id, entry.stage, entry.reason) for entry in result.dropped] == [
        ("b", "dedup", "duplicate_span_overlap")
    ]


def test_dedup_span_overlap_ignores_other_sources() -> None:
    fused = [
        _cand("a", 1, 0.05, {"definition": 1}, {"definition": 0.9}),
        _cand("b", 2, 0.04, {"definition": 2}, {"definition": 0.8}),
    ]
    result = _base(
        fused,
        {"definition": ["a", "b"]},
        ["definition"],
        {"a": _payload("s1", 5, (0, 10)), "b": _payload("s2", 5, (0, 10))},
        {"a": V_A, "b": V_B},
    )
    assert [item.chunk_id for item in result.selected] == ["a", "b"]
    assert result.dropped == ()


def test_dedup_near_vector() -> None:
    fused = [
        _cand("a", 1, 0.05, {"definition": 1}, {"definition": 0.9}),
        _cand("b", 2, 0.04, {"definition": 2}, {"definition": 0.8}),
        _cand("c", 3, 0.03, {"definition": 3}, {"definition": 0.7}),
    ]
    result = _base(
        fused,
        {"definition": ["a", "b", "c"]},
        ["definition"],
        {"a": _payload("s1", 5, (0, 10)), "b": _payload("s2", 5, (20, 30)), "c": _payload("s3", 5, (40, 50))},
        {"a": V_A, "b": list(V_A), "c": V_C},
    )
    assert [item.chunk_id for item in result.selected] == ["a", "c"]
    assert [(entry.chunk_id, entry.stage, entry.reason) for entry in result.dropped] == [
        ("b", "dedup", "duplicate_near_vector")
    ]


def test_budget_accounting_and_contiguous_keys() -> None:
    fused = [
        _cand("a", 1, 0.05, {"definition": 1}, {"definition": 0.9}),
        _cand("b", 2, 0.04, {"morphology": 1}, {"morphology": 0.8}),
        _cand("c", 3, 0.03, {"morphology": 2}, {"morphology": 0.7}),
    ]
    result = _base(
        fused,
        {"definition": ["a"], "morphology": ["b", "c"]},
        ["definition", "morphology"],
        {"a": _payload("s1", 7), "b": _payload("s2", 9), "c": _payload("s3", 4)},
        {"a": V_A, "b": V_B, "c": V_C},
    )
    assert [item.key for item in result.selected] == ["E1", "E2", "E3"]
    assert result.used_items == 3
    assert result.used_tokens_est == 20
    assert [(item.chunk_id, item.fused_rank, item.fused_score) for item in result.selected] == [
        ("a", 1, 0.05),
        ("b", 2, 0.04),
        ("c", 3, 0.03),
    ]


def test_kg_pick_facet_mapping() -> None:
    fused = [
        _cand("k", 1, 0.05, {"kg": 1}),
        _cand("m", 2, 0.04, {"other": 3, "kg": 2}, {"other": 0.7}),
    ]
    result = _base(
        fused,
        {"kg": ["k", "m"]},
        ["kg"],
        {"k": _payload("s1", 5), "m": _payload("s2", 5)},
        {"k": V_A, "m": V_B},
    )
    assert [(item.chunk_id, item.selected_by, item.facet_id) for item in result.selected] == [
        ("k", "facet_first", None),
        ("m", "score_fill", "other"),
    ]


def test_empty_selection_mapping_no_retry() -> None:
    empty = _base([], {}, [], {}, {})
    assert empty.selected == ()
    assert empty.empty_reason == "no_candidates"

    fused = [_cand("a", 1, 0.05, {"definition": 1}, {"definition": 0.9})]
    refused = _base(
        fused,
        {"definition": ["a"]},
        ["definition"],
        {"a": _payload("s1", 5)},
        {"a": V_A},
        max_items=0,
    )
    assert refused.selected == ()
    assert refused.empty_reason == "all_dropped"
    assert [(entry.chunk_id, entry.reason) for entry in refused.dropped] == [("a", "budget_items")]


def test_selection_reasons_use_provenance_vocabulary() -> None:
    assert {
        "duplicate_span_overlap",
        "duplicate_near_vector",
        "budget_items",
        "budget_tokens",
        "per_source_cap",
    } <= set(NON_PROVENANCE_REASONS)


def test_fusion_provenance_selection_chain() -> None:
    """Floor drops, provenance drops and selection drops compose end to end."""
    from wsi_ai.retrieval.fusion import build_vector_list, fuse
    from wsi_ai.retrieval.provenance import ProvenanceContext, apply_provenance

    ranked, floor_dropped = build_vector_list(
        "definition",
        [type("Hit", (), {"chunk_id": "a", "score": 0.9})(), type("Hit", (), {"chunk_id": "b", "score": 0.1})()],
        similarity_floor=0.4,
    )
    assert [entry.chunk_id for entry in ranked] == ["a"]
    assert [entry.reason for entry in floor_dropped] == ["below_similarity_floor"]

    fused = fuse({"definition": ranked}, {"definition": 1.0}, rrf_k=60)
    ctx = ProvenanceContext(
        snapshot={},
        live_registry=None,
        manifest_sources={},
        predicted_label="LUAD",
        allowed_topics={"overview"},
        payloads={},
        rows={},
    )
    survivors, provenance_dropped = apply_provenance(fused, ctx)
    assert survivors == []
    assert [(entry.chunk_id, entry.stage, entry.reason) for entry in provenance_dropped] == [
        ("a", "provenance", "missing_metadata")
    ]

    result = _base([], {}, [], {}, {})
    assert result.empty_reason == "no_candidates"
