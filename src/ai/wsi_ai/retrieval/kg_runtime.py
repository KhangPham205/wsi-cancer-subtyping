"""KG runtime primitives: load, neighbours and pathway roots (D-24).

``networkx`` is imported only inside :func:`load_kg` (D-02), so importing
this module loads no graph library.  This module never imports the Phase 11
knowledge package directly — not even for typing (the absence test pins
that); authored files load through :mod:`wsi_ai.retrieval.knowledge_io`, the
sole Phase 11 seam.  The ``expand`` traversal stays for 12-06.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from wsi_ai.retrieval.knowledge_io import load_kg_file

__all__ = ["KnowledgeGraph", "load_kg"]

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
