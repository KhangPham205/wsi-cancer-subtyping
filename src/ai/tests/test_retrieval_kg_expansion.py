"""KG expansion: multi-source BFS, hop limits, order and evidence (D-24).

Small graphs are built from plain namespaces (``load_kg`` only reads
``.id`` / ``.type`` / ``.status`` / ``.source`` / ``.relation`` /
``.target`` / ``.priority``), so no compiled-KG machinery is needed.
"""

from __future__ import annotations

from types import SimpleNamespace

from wsi_ai.retrieval.kg_runtime import expand, load_kg


def _node(node_id: str, node_type: str = "Thing") -> SimpleNamespace:
    return SimpleNamespace(id=node_id, type=node_type)


def _edge(
    edge_id: str,
    source: str,
    relation: str,
    target: str,
    *,
    status: str = "active",
    priority: int | None = None,
    chunks: tuple[str, ...] = (),
) -> SimpleNamespace:
    return SimpleNamespace(
        id=edge_id,
        source=source,
        relation=relation,
        target=target,
        status=status,
        priority=priority,
        evidence_chunk_ids=list(chunks),
    )


def _graph(nodes: list[SimpleNamespace], edges: list[SimpleNamespace]) -> SimpleNamespace:
    return SimpleNamespace(nodes=nodes, edges=edges)


def _seeds(*pairs: tuple[str, int]) -> list[SimpleNamespace]:
    return [SimpleNamespace(node_id=node_id, seed_rank=rank) for node_id, rank in pairs]


def _run(nodes, edges, seeds, relations, **kwargs):
    kg = load_kg(_graph(nodes, edges))
    return expand(kg, _seeds(*seeds), relations, **kwargs)


def _chain(length: int, relation: str = "r") -> tuple[list, list]:
    nodes = [_node(f"n{i}") for i in range(length + 1)]
    edges = [
        _edge(f"e{i}", f"n{i}", relation, f"n{i + 1}", chunks=(f"chk_{i}",))
        for i in range(length)
    ]
    return nodes, edges


def test_relation_max_hops_respected() -> None:
    nodes, edges = _chain(3)
    one = _run(nodes, edges, [("n0", 0)], {"r": 1}, relation_priority={"r": 1})
    assert [edge.edge_id for edge in one.edges] == ["e0"]
    two = _run(nodes, edges, [("n0", 0)], {"r": 2}, relation_priority={"r": 1})
    assert [edge.edge_id for edge in two.edges] == ["e0", "e1"]
    three = _run(nodes, edges, [("n0", 0)], {"r": 3}, relation_priority={"r": 1})
    assert [edge.edge_id for edge in three.edges] == ["e0", "e1", "e2"]
    assert [chunk.chunk_id for chunk in three.chunks] == ["chk_0", "chk_1", "chk_2"]


def test_star_matches_every_relation() -> None:
    nodes = [_node("s"), _node("a"), _node("b")]
    edges = [
        _edge("e:is_a", "s", "is_a", "a", chunks=("chk_a",)),
        _edge("e:has_feature", "s", "has_feature", "b", chunks=("chk_b",)),
    ]
    out = _run(nodes, edges, [("s", 0)], {"*": 1}, relation_priority={"is_a": 1, "has_feature": 2})
    assert [edge.edge_id for edge in out.edges] == ["e:is_a", "e:has_feature"]
    assert [chunk.chunk_id for chunk in out.chunks] == ["chk_a", "chk_b"]


def test_explicit_relation_beats_star() -> None:
    nodes = [_node("s"), _node("a"), _node("b"), _node("c")]
    edges = [
        _edge("e:r1", "s", "r", "a", chunks=("chk_a",)),
        _edge("e:r2", "a", "r", "b", chunks=("chk_b",)),
        _edge("e:q1", "s", "q", "c", chunks=("chk_c",)),
    ]
    out = _run(
        nodes,
        edges,
        [("s", 0)],
        {"r": 2, "*": 1},
        relation_priority={"r": 1, "q": 1},
    )
    assert [edge.edge_id for edge in out.edges] == ["e:q1", "e:r1", "e:r2"]


def test_direction_matters() -> None:
    nodes = [_node("a"), _node("b")]
    edges = [_edge("e:rev", "b", "r", "a", chunks=("chk_x",))]
    out = _run(nodes, edges, [("a", 0)], {"r": 3, "*": 3}, relation_priority={"r": 1})
    assert out.edges == ()
    assert out.chunks == ()


def test_seed_choice_prefers_nearer_seed_over_rank() -> None:
    # v is 1 hop from s1 (rank 5) and 2 hops from s2 (rank 0): depth wins.
    nodes = [_node("s1"), _node("s2"), _node("m"), _node("v"), _node("w")]
    edges = [
        _edge("e:s1v", "s1", "r", "v", chunks=("chk_v",)),
        _edge("e:s2m", "s2", "r", "m", chunks=("chk_m",)),
        _edge("e:mv", "m", "r", "v", chunks=("chk_v",)),
        _edge("e:vw", "v", "r", "w", chunks=("chk_w",)),
    ]
    out = _run(
        nodes, edges, [("s1", 5), ("s2", 0)], {"r": 3}, relation_priority={"r": 1}
    )
    by_id = {edge.edge_id: edge for edge in out.edges}
    assert by_id["e:vw"].seed == "s1"
    assert by_id["e:vw"].seed_rank == 5


def test_seed_choice_tie_breaks_by_rank_then_id() -> None:
    # v is 1 hop from both seeds: the lower rank wins; equal ranks: smaller id.
    nodes = [_node("s1"), _node("s2"), _node("v"), _node("w")]
    edges = [
        _edge("e:s1v", "s1", "r", "v", chunks=("chk_v",)),
        _edge("e:s2v", "s2", "r", "v", chunks=("chk_v",)),
        _edge("e:vw", "v", "r", "w", chunks=("chk_w",)),
    ]
    out = _run(
        nodes, edges, [("s1", 1), ("s2", 0)], {"r": 3}, relation_priority={"r": 1}
    )
    by_id = {edge.edge_id: edge for edge in out.edges}
    assert by_id["e:vw"].seed == "s2"
    tied = _run(
        nodes, edges, [("s2", 0), ("s1", 0)], {"r": 3}, relation_priority={"r": 1}
    )
    by_id = {edge.edge_id: edge for edge in tied.edges}
    assert by_id["e:vw"].seed == "s1"


def test_traversal_order_key() -> None:
    # hop first, then seed_rank, then relation_priority, then edge_id.
    nodes = [_node("a"), _node("b"), _node("x"), _node("y"), _node("z"), _node("w")]
    edges = [
        _edge("e:b2", "b", "r2", "y", chunks=("chk_y",)),
        _edge("e:b1", "b", "r1", "x", chunks=("chk_x",)),
        _edge("e:a1", "a", "r2", "z", chunks=("chk_z",)),
        _edge("e:a2", "a", "r2", "w", chunks=("chk_w",)),
        _edge("e:xw", "x", "r1", "w", chunks=("chk_w2",)),
    ]
    out = _run(
        nodes,
        edges,
        [("a", 1), ("b", 0)],
        {"r1": 3, "r2": 3},
        relation_priority={"r1": 1, "r2": 2},
    )
    # Exact expectation: hop 1 group ordered by (rank, priority, id):
    #   b/r1 (0,1), b/r2 (0,2), a/r1 (1,1), a/r2 (1,2); then hop 2.
    assert [edge.edge_id for edge in out.edges] == ["e:b1", "e:b2", "e:a1", "e:a2", "e:xw"]


def test_evidence_first_occurrence_wins_with_records() -> None:
    nodes = [_node("s"), _node("a"), _node("b")]
    edges = [
        _edge("e:first", "s", "r", "a", chunks=("chk_shared", "chk_first")),
        _edge("e:second", "s", "r", "b", chunks=("chk_shared", "chk_second")),
    ]
    out = _run(nodes, edges, [("s", 0)], {"r": 1}, relation_priority={"r": 1})
    assert [(c.chunk_id, c.edge_id) for c in out.chunks] == [
        ("chk_shared", "e:first"),
        ("chk_first", "e:first"),
        ("chk_second", "e:second"),
    ]
    first = out.chunks[0]
    assert (first.hop, first.seed, first.path) == (1, "s", ("s", "a"))
    assert out.chunks[2].path == ("s", "b")


def test_pathway_roots_seed_next_steps() -> None:
    nodes = [_node("step:intake"), _node("step:review"), _node("step:plan")]
    edges = [
        _edge("e:1", "step:intake", "next_step", "step:review", chunks=("chk_1",)),
        _edge("e:2", "step:review", "next_step", "step:plan", chunks=("chk_2",)),
    ]
    out = _run(
        nodes,
        edges,
        [("step:intake", 2)],
        {"next_step": 3},
        relation_priority={"next_step": 3},
    )
    assert [edge.edge_id for edge in out.edges] == ["e:1", "e:2"]
    assert [c.chunk_id for c in out.chunks] == ["chk_1", "chk_2"]
    assert out.chunks[1].path == ("step:intake", "step:review", "step:plan")


def test_retired_and_proposed_edges_ignored() -> None:
    nodes = [_node("s"), _node("a"), _node("b")]
    edges = [
        _edge("e:old", "s", "r", "a", status="retired", chunks=("chk_old",)),
        _edge("e:draft", "s", "r", "b", status="proposed", chunks=("chk_draft",)),
    ]
    kg = load_kg(_graph(nodes, edges))
    assert kg.graph.number_of_edges() == 0
    out = expand(kg, _seeds(("s", 0)), {"r": 2}, relation_priority={"r": 1})
    assert out.edges == ()
    assert out.chunks == ()


def test_followup_one_hop_per_seed() -> None:
    nodes = [_node("q"), _node("label"), _node("a"), _node("b"), _node("c")]
    edges = [
        _edge("e:qa", "q", "has_feature", "a", chunks=("chk_a",)),
        _edge("e:lb", "label", "marker_positive", "b", chunks=("chk_b",)),
        _edge("e:ac", "a", "is_a", "c", chunks=("chk_c",)),
    ]
    out = _run(
        nodes,
        edges,
        [("q", 0), ("label", 1)],
        {"*": 1},
        relation_priority={"has_feature": 2, "marker_positive": 2, "is_a": 1},
    )
    assert [edge.edge_id for edge in out.edges] == ["e:qa", "e:lb"]
    assert {c.chunk_id for c in out.chunks} == {"chk_a", "chk_b"}


def test_absent_seed_node_contributes_nothing() -> None:
    nodes = [_node("a"), _node("b")]
    edges = [_edge("e:ab", "a", "r", "b", chunks=("chk_b",))]
    out = _run(nodes, edges, [("missing", 0)], {"r": 2}, relation_priority={"r": 1})
    assert out.edges == ()
    assert out.chunks == ()


def test_default_relation_priority_uses_phase11_table() -> None:
    nodes = [_node("s"), _node("a"), _node("b")]
    edges = [
        _edge("e:feat", "s", "has_feature", "a", chunks=("chk_a",)),
        _edge("e:conf", "s", "confirmed_by", "b", chunks=("chk_b",)),
    ]
    out = _run(nodes, edges, [("s", 0)], {"*": 1})
    # Phase 11 RELATIONS priorities: confirmed_by 1 before has_feature 2.
    assert [edge.edge_id for edge in out.edges] == ["e:conf", "e:feat"]
