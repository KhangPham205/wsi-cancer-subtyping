"""KG runtime primitives: load, neighbours and pathway roots (D-24).

``networkx`` is imported only inside :func:`load_kg` (D-02), so importing
this module loads no graph library.  This module never imports the Phase 11
knowledge package directly — not even for typing (the absence test pins
that); authored files load through :mod:`wsi_ai.retrieval.knowledge_io`, the
sole Phase 11 seam.  The ``expand`` traversal stays for 12-06.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from collections.abc import Mapping, Sequence

from wsi_ai.retrieval.knowledge_io import kg_relation_names, load_kg_file

__all__ = [
    "KnowledgeGraph",
    "KgEvidence",
    "KgExpansion",
    "TraversedEdge",
    "expand",
    "load_kg",
]

#: Node type whose roots seed the next_steps intent (D-15, D-24).
CARE_PATHWAY_STEP = "CarePathwayStep"

#: The relation chaining pathway steps (D-24).
NEXT_STEP = "next_step"


class KnowledgeGraph:
    """A networkx ``MultiDiGraph`` over the active edges, with KG helpers.

    Node attributes: ``type`` plus the source ``node`` model.  Edge
    attributes (keyed by edge id): ``relation``, ``priority`` plus the source
    ``edge`` model (whose ``evidence_chunk_ids`` 12-06 routes on).
    """

    def __init__(self, graph: Any) -> None:
        self.graph = graph

    def __len__(self) -> int:
        return self.graph.number_of_nodes()

    @property
    def node_ids(self) -> list[str]:
        """Every node id, sorted."""
        return sorted(self.graph.nodes)

    def node_type(self, node_id: str) -> str | None:
        """The type of *node_id*, or ``None`` when absent."""
        data = self.graph.nodes.get(node_id)
        return data.get("type") if data else None

    def neighbours(self, node_id: str, relation: str) -> list[str]:
        """Out-neighbours of *node_id* over the one *relation*, sorted (D-24)."""
        if node_id not in self.graph:
            return []
        return sorted(
            target
            for _, target, data in self.graph.out_edges(node_id, data=True)
            if data.get("relation") == relation
        )

    def pathway_roots(self) -> list[str]:
        """``CarePathwayStep`` nodes with no incoming active ``next_step`` edge (D-24)."""
        roots = [
            node_id
            for node_id, data in self.graph.nodes(data=True)
            if data.get("type") == CARE_PATHWAY_STEP
            and not any(
                edge_data.get("relation") == NEXT_STEP
                for _, _, edge_data in self.graph.in_edges(node_id, data=True)
            )
        ]
        return sorted(roots)


def load_kg(source: Path | str | Any) -> KnowledgeGraph:
    """Build the active-edge graph from a ``*.kg.yaml`` path or a KG model (D-24).

    *source* is a ``*.kg.yaml`` path, a :class:`KnowledgeGraphFile`, or a
    compiled ``kg.json`` model (both models expose ``.nodes`` with ``id`` /
    ``type`` and ``.edges`` with ``id`` / ``source`` / ``relation`` /
    ``target`` / ``status``).  Only edges with ``status == "active"`` enter
    the graph; proposed and retired edges are ignored.
    """
    import networkx

    if isinstance(source, (str, Path, bytes)):
        graph_file = load_kg_file(source)
    else:
        graph_file = source
    graph = networkx.MultiDiGraph()
    for node in graph_file.nodes:
        graph.add_node(node.id, type=node.type, node=node)
    for edge in graph_file.edges:
        if edge.status != "active":
            continue
        graph.add_edge(
            edge.source,
            edge.target,
            key=edge.id,
            relation=edge.relation,
            priority=edge.priority,
            edge=edge,
        )
    return KnowledgeGraph(graph)


@dataclass(frozen=True)
class TraversedEdge:
    """One traversed active edge, in D-24 traversal order.

    *hop* is ``depth(source) + 1`` (the layer at which the edge was
    traversed); *seed* / *seed_rank* are the source node's attributed seed;
    *path* runs from that seed to *target* inclusive.
    """

    edge_id: str
    source: str
    relation: str
    target: str
    hop: int
    seed: str
    seed_rank: int
    path: tuple[str, ...] = ()


@dataclass(frozen=True)
class KgEvidence:
    """One KG evidence chunk, first-occurrence-wins in traversal order (D-24).

    *edge_id* / *hop* / *seed* / *path* are taken from the first traversed
    edge that listed the chunk.
    """

    chunk_id: str
    edge_id: str
    hop: int
    seed: str
    path: tuple[str, ...] = ()


@dataclass(frozen=True)
class KgExpansion:
    """The D-24 expansion output: traversed edges plus the KG chunk list."""

    edges: tuple[TraversedEdge, ...] = ()
    chunks: tuple[KgEvidence, ...] = ()


def _default_relation_priority() -> dict[str, int]:
    """``{relation: priority}`` from the Phase 11 relation table (D-24)."""
    table = kg_relation_names()
    out: dict[str, int] = {}
    for name, spec in dict(table).items():
        try:
            out[str(name)] = int(spec[2])
        except (IndexError, TypeError, ValueError):
            continue
    return out


def expand(
    kg: KnowledgeGraph,
    seeds: Sequence[Any],
    relations: Mapping[str, int],
    *,
    relation_priority: Mapping[str, int] | None = None,
) -> KgExpansion:
    """Run the multi-source outgoing BFS and list the KG evidence (D-24).

    *seeds* are objects with ``node_id`` and ``seed_rank`` (the plan's
    :class:`Seed` satisfies this; only those two attributes are read).
    *relations* maps a relation to its max hop; the ``"*"`` key matches every
    relation not listed explicitly.  An edge ``u -r-> v`` is traversed when
    ``depth(u) + 1 <= max_hop[r]``, where ``depth`` is the minimum distance
    over all seeds and a node's seed is the minimum of
    ``(depth, seed_rank, seed_id)``.  Seeds naming absent nodes contribute
    nothing.  Only active edges can traverse: the graph holds no others.

    Traversed edges are ordered by ``(hop, seed_rank, relation_priority,
    edge_id)``.  The chunk list holds every traversed edge's
    ``evidence_chunk_ids`` in that order, first occurrence wins.  Pure:
    no I/O, no randomness.
    """
    seed_list = [(str(seed.node_id), int(seed.seed_rank)) for seed in seeds]
    priorities = (
        dict(relation_priority) if relation_priority is not None else _default_relation_priority()
    )

    def max_hop(relation: str) -> int:
        if relation in relations:
            return int(relations[relation])
        return int(relations.get("*", 0))

    graph = kg.graph
    # Per-seed BFS distances plus parents, over outgoing edges only.
    dist: dict[str, dict[str, int]] = {}
    parent: dict[str, dict[str, str | None]] = {}
    for node_id, _rank in seed_list:
        seen: dict[str, int] = {}
        prev: dict[str, str | None] = {}
        if node_id in graph:
            seen[node_id] = 0
            prev[node_id] = None
            queue: deque[str] = deque([node_id])
            while queue:
                current = queue.popleft()
                for _, target in graph.out_edges(current):
                    if target not in seen:
                        seen[target] = seen[current] + 1
                        prev[target] = current
                        queue.append(target)
        dist[node_id] = seen
        parent[node_id] = prev

    # Node attribution: min of (distance, seed_rank, seed_id) over seeds
    # that reach the node.  A node's depth is the winning distance.
    depth: dict[str, int] = {}
    seed_of: dict[str, str] = {}
    rank_of: dict[str, int] = {}
    for node_id, rank in seed_list:
        for node, distance in dist[node_id].items():
            key = (distance, rank, node_id)
            if node not in depth or key < (depth[node], rank_of[node], seed_of[node]):
                depth[node] = distance
                rank_of[node] = rank
                seed_of[node] = node_id

    def path_to(node: str) -> tuple[str, ...]:
        seed_id = seed_of[node]
        prev = parent[seed_id]
        path = [node]
        while prev[path[-1]] is not None:
            nxt = prev[path[-1]]
            assert nxt is not None
            path.append(nxt)
        path.reverse()
        return tuple(path)

    traversed: list[TraversedEdge] = []
    for source, target, edge_id, data in graph.out_edges(keys=True, data=True):
        if source not in depth:
            continue
        relation = str(data.get("relation"))
        hop = depth[source] + 1
        if hop > max_hop(relation):
            continue
        traversed.append(
            TraversedEdge(
                edge_id=str(edge_id),
                source=source,
                relation=relation,
                target=target,
                hop=hop,
                seed=seed_of[source],
                seed_rank=rank_of[source],
                path=path_to(source) + (target,),
            )
        )
    traversed.sort(
        key=lambda edge: (
            edge.hop,
            edge.seed_rank,
            priorities.get(edge.relation, 0),
            edge.edge_id,
        )
    )

    chunks: list[KgEvidence] = []
    seen_chunks: set[str] = set()
    for edge in traversed:
        data = graph.get_edge_data(edge.source, edge.target, edge.edge_id)
        model = data.get("edge") if isinstance(data, dict) else None
        chunk_ids = list(getattr(model, "evidence_chunk_ids", None) or [])
        for chunk_id in chunk_ids:
            chunk_id = str(chunk_id)
            if chunk_id in seen_chunks:
                continue
            seen_chunks.add(chunk_id)
            chunks.append(
                KgEvidence(
                    chunk_id=chunk_id,
                    edge_id=edge.edge_id,
                    hop=edge.hop,
                    seed=edge.seed,
                    path=edge.path,
                )
            )
    return KgExpansion(edges=tuple(traversed), chunks=tuple(chunks))
