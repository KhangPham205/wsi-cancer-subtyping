"""The deterministic GraphRAG retriever (D-29..D-32, RET-02/RET-03).

:class:`GraphRAGRetriever` orchestrates one batched embed of all plan texts,
per-facet vector search plus KG expansion, weighted RRF, provenance, dedup
and facet-first budget, backed-fact assembly with the invariant assertion,
and :class:`~wsi_ai.retrieval.evidence_pack.EvidencePack` building with
timings.

* :meth:`GraphRAGRetriever.retrieve_pack` returns the pack.
* :meth:`GraphRAGRetriever.retrieve_with_trace` additionally returns the
  :class:`RetrievalTrace` (per-list ranked chunks, fused candidates,
  post-provenance ids and selected ids, consistent with the pack).
* :meth:`GraphRAGRetriever.retrieve` is the Phase 13-protocol mapping
  (``confidence`` as a ``{value, calibrated}`` mapping, ``language``
  recorded only).
* :meth:`GraphRAGRetriever.index_identity` returns the full identity set.

The retriever never acquires the GPU lease (Phase 14 holds it centrally) and
never writes files (D-32).  Phase 11 is reached only through
:mod:`wsi_ai.retrieval.knowledge_io` (the D-01 seam).
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from wsi_ai.retrieval import RETRIEVER_VERSION, SUPPORTED_QF_VERSIONS
from wsi_ai.retrieval import knowledge_io
from wsi_ai.retrieval.canonical import (
    embedding_model_id,
    retrieval_signature,
    round_confidence_4dp,
)
from wsi_ai.retrieval.config import RetrieverConfig
from wsi_ai.retrieval.errors import RequestValidationError, RetrievalError
from wsi_ai.retrieval.evidence_pack import EvidencePack, assert_backed_facts, dump_pack
from wsi_ai.retrieval.fusion import (
    Dropped,
    FusedCandidate,
    RankedChunk,
    build_lists,
    fuse,
    plan_list_order,
    should_short_circuit_followup,
)
from wsi_ai.retrieval.kg_runtime import KnowledgeGraph, expand, load_kg
from wsi_ai.retrieval.provenance import ProvenanceContext, apply_provenance
from wsi_ai.retrieval.query_formulation import formulate
from wsi_ai.retrieval.request import ConfidenceInput, RetrievalRequest
from wsi_ai.retrieval.selection import select
from wsi_ai.retrieval.templates import QueryTemplates
from wsi_ai.retrieval.vector_store import SearchFilter

__all__ = ["GraphRAGRetriever", "RetrievalTrace"]


@dataclass(frozen=True)
class RetrievalTrace:
    """The observable retrieval path behind one pack (D-31).

    ``per_list`` holds the ranked chunks of every list (facet ids plus
    ``kg``); ``fused`` the fused candidates in fused order;
    ``post_provenance`` the chunk ids surviving provenance and dedup, before
    the budget, in fused order; ``selected`` the selected chunk ids in
    selection order.  All four are consistent with the pack's items, signals
    and drops.
    """

    per_list: Mapping[str, tuple[RankedChunk, ...]] = field(default_factory=dict)
    fused: tuple[FusedCandidate, ...] = ()
    post_provenance: tuple[str, ...] = ()
    selected: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """JSON-safe mapping (the CLI ``trace.json`` writer uses this)."""

        def _ranked(entry: RankedChunk) -> dict[str, Any]:
            return {
                "chunk_id": entry.chunk_id,
                "rank": entry.rank,
                "score": entry.score,
                "cosine": entry.cosine,
                "list_id": entry.list_id,
            }

        def _fused(entry: FusedCandidate) -> dict[str, Any]:
            return {
                "chunk_id": entry.chunk_id,
                "fused_rank": entry.fused_rank,
                "fused_score": entry.fused_score,
                "ranks": dict(entry.ranks),
                "vector": dict(entry.vector),
                "kg": [
                    {"edge_id": signal.edge_id, "hop": signal.hop, "seed": signal.seed, "path": list(signal.path)}
                    for signal in entry.kg
                ],
            }

        return {
            "per_list": {list_id: [_ranked(entry) for entry in entries] for list_id, entries in self.per_list.items()},
            "fused": [_fused(entry) for entry in self.fused],
            "post_provenance": list(self.post_provenance),
            "selected": list(self.selected),
        }


def _parse_templates(index: Any) -> QueryTemplates:
    """Validate the index templates mapping (D-15; the wrapper checked it at open)."""
    data = index.templates
    if isinstance(data, QueryTemplates):
        return data
    manifest = getattr(index, "manifest", None)
    topics = getattr(manifest, "topics", None)
    if topics is None:
        topics = knowledge_io.payload_topics()
    return QueryTemplates.from_mapping(
        dict(data),
        topics=list(topics),
        relation_names=knowledge_io.kg_relation_names(),
        supported_qf_versions=SUPPORTED_QF_VERSIONS,
    )


def _model_id_of(spec: Any) -> str:
    """``provider:model@sha256:digest`` for an embedder spec, else an honest unknown."""
    provider = getattr(spec, "provider", None)
    model = getattr(spec, "model", None)
    digest = getattr(spec, "digest", None)
    if isinstance(provider, str) and isinstance(model, str) and isinstance(digest, str):
        return embedding_model_id(provider, model, digest)
    return embedding_model_id("unknown", "unknown", "0" * 64)


def _schema_tags(index: Any) -> tuple[str, str]:
    """``(payload_schema_version, kg_schema_version)``: manifest first, seam fallback."""
    manifest = getattr(index, "manifest", None)
    payload_schema = getattr(manifest, "payload_schema_version", None)
    kg_schema = getattr(manifest, "kg_schema_version", None)
    return (
        str(payload_schema) if payload_schema is not None else knowledge_io.payload_schema_version(),
        str(kg_schema) if kg_schema is not None else knowledge_io.kg_schema_version(),
    )


def _graph_of(kg: Any) -> KnowledgeGraph | None:
    """The traversal wrapper for an index KG (D-21, D-24).

    The opened index carries the compiled model (which :class:`AliasIndex`
    reads); formulation and expansion traverse the networkx wrapper built
    from it here, so ``index.py`` stays untouched.  A wrapper passes
    through, which keeps in-memory test graphs working.
    """
    if kg is None:
        return None
    if isinstance(kg, KnowledgeGraph):
        return kg
    return load_kg(kg)


def _node_names(kg: Any, node_id: str) -> tuple[str, str, str]:
    """``(type, name_en, name_vi)`` for *node_id*, falling back to the id."""
    data = kg.graph.nodes.get(node_id)
    node = data.get("node") if isinstance(data, dict) else None
    node_type = getattr(node, "type", None)
    name = getattr(node, "name", None)
    name_en = getattr(name, "en", None)
    name_vi = getattr(name, "vi", None)
    return (
        str(node_type) if node_type is not None else "Unknown",
        str(name_en) if name_en is not None else str(node_id),
        str(name_vi) if name_vi is not None else str(node_id),
    )


def _edge_model(kg: Any, edge_id: str) -> Any | None:
    """The edge model behind *edge_id*, or ``None`` when it cannot be found."""
    for _, _, key, data in kg.graph.out_edges(keys=True, data=True):
        if str(key) == str(edge_id):
            edge = data.get("edge") if isinstance(data, dict) else None
            return edge
    return None


class GraphRAGRetriever:
    """Deterministic hybrid GraphRAG retrieval over one opened index (D-32)."""

    def __init__(self, index: Any, embedder: Any, *, config: RetrieverConfig | None = None) -> None:
        self._index = index
        self._embedder = embedder
        self._config = config if config is not None else RetrieverConfig()
        self._templates = _parse_templates(index)
        graph = _graph_of(getattr(index, "kg", None))
        if graph is None:
            raise RetrievalError(
                "retrieval needs a knowledge graph.",
                reason="internal_error",
                detail="index carries no kg",
            )
        self._graph = graph
        payload_schema, kg_schema = _schema_tags(index)
        self._payload_schema = payload_schema
        self._kg_schema = kg_schema
        self._model_id = _model_id_of(getattr(index, "embedder_spec", None))
        self._signature = retrieval_signature(
            self._templates.qf_version,
            RETRIEVER_VERSION,
            self._templates.sha256,
            self._config.config_sha256,
        )

    @property
    def config(self) -> RetrieverConfig:
        """The frozen algorithm configuration this retriever runs."""
        return self._config

    def index_identity(self) -> dict[str, Any]:
        """The full identity set of this retriever over its index (D-32)."""
        return {
            "index_id": self._index.index_id,
            "kg_version": self._index.kg_version,
            "qf_version": self._templates.qf_version,
            "retriever_version": RETRIEVER_VERSION,
            "embedding_model_id": self._model_id,
            "corpus_version": self._index.corpus_version,
            "templates_sha256": self._templates.sha256,
            "retriever_config_sha256": self._config.config_sha256,
            "retrieval_signature": self._signature,
        }

    def retrieve_pack(self, req: RetrievalRequest | Mapping[str, Any]) -> EvidencePack:
        """Run one request end to end and return its evidence pack (D-32)."""
        pack, _ = self.retrieve_with_trace(req)
        return pack

    def retrieve_with_trace(
        self, req: RetrievalRequest | Mapping[str, Any]
    ) -> tuple[EvidencePack, RetrievalTrace]:
        """Run one request and return its pack plus the retrieval trace (D-31)."""
        request = req if isinstance(req, RetrievalRequest) else RetrievalRequest.model_validate(req)
        config = self._config
        index = self._index
        total_started = time.perf_counter()
        plan = formulate(request, self._graph, index.alias_index, self._templates, config)

        embed_started = time.perf_counter()
        vectors = self._embedder.embed_queries([query.text for query in plan.queries])
        embed_ms = (time.perf_counter() - embed_started) * 1000.0

        search_started = time.perf_counter()
        plan_filter = plan.filter
        source_ids = tuple(plan_filter.get("source_ids") or ())
        labels = tuple(plan_filter.get("labels") or ())
        topics = plan_filter.get("topics")
        search_filter = SearchFilter(
            source_ids=source_ids or None,
            labels=labels or None,
            topics=None if topics is None else tuple(topics),
        )
        vector_hits: dict[str, Any] = {}
        for position, query in enumerate(plan.queries):
            vector_hits[str(query.facet_id)] = index.store.search(
                vectors[position],
                limit=int(config.k_vec),
                overfetch=int(config.k_vec_overfetch),
                search_filter=search_filter,
            )
        search_ms = (time.perf_counter() - search_started) * 1000.0

        kg_started = time.perf_counter()
        probe = build_lists(
            plan=plan,
            vector_hits=vector_hits,
            expansion_chunks=(),
            by_chunk_id=index.by_chunk_id,
            config=config,
        )
        question_kept = len(probe.lists.get("question", ()))
        short_circuited = should_short_circuit_followup(
            intent=request.intent,
            linked_entities=plan.linked_entities,
            question_kept=question_kept,
        )
        edges: Sequence[Any] = ()
        if short_circuited:
            assembled = probe
        else:
            expansion = expand(
                self._graph,
                plan.seeds,
                plan.relations,
                relation_priority=self._templates.relation_priority,
            )
            edges = expansion.edges
            assembled = build_lists(
                plan=plan,
                vector_hits=vector_hits,
                expansion_chunks=expansion.chunks,
                by_chunk_id=index.by_chunk_id,
                config=config,
            )
        kg_ms = (time.perf_counter() - kg_started) * 1000.0

        fuse_started = time.perf_counter()
        fused = fuse(assembled.lists, assembled.weights, rrf_k=int(config.rrf_k), kg_signals=assembled.kg_signals)
        fuse_ms = (time.perf_counter() - fuse_started) * 1000.0

        provenance_started = time.perf_counter()
        survivors, provenance_drops = apply_provenance(fused, self._provenance_context(request, plan))
        provenance_ms = (time.perf_counter() - provenance_started) * 1000.0

        select_started = time.perf_counter()
        payloads = self._payload_map()
        selection = select(
            fused=survivors,
            lists={list_id: [entry.chunk_id for entry in entries] for list_id, entries in assembled.lists.items()},
            plan_order=plan_list_order(plan),
            payloads=payloads,
            vectors=self._vector_map(),
            config=config,
        )
        select_ms = (time.perf_counter() - select_started) * 1000.0
        total_ms = (time.perf_counter() - total_started) * 1000.0

        dropped: list[Dropped] = list(assembled.dropped) + list(provenance_drops) + list(selection.dropped)
        trace = self._trace(assembled, fused, provenance_drops, selection)
        pack = self._build_pack(
            request=request,
            plan=plan,
            edges=edges,
            survivors=survivors,
            selection=selection,
            dropped=dropped,
            short_circuited=short_circuited,
            timings={
                "hydrate": float(getattr(index, "hydrate_ms", 0.0)),
                "embed": embed_ms,
                "search": search_ms,
                "kg": kg_ms,
                "fuse": fuse_ms,
                "provenance": provenance_ms,
                "select": select_ms,
                "total": total_ms,
            },
        )
        assert_backed_facts(pack)
        return pack, trace

    def retrieve(
        self,
        *,
        task_id: str,
        predicted_label: str,
        confidence: Mapping[str, Any] | None = None,
        intent: str,
        question: str | None = None,
        language: str = "en",
    ) -> dict[str, Any]:
        """The Phase 13-protocol mapping over :meth:`retrieve_pack` (D-32).

        ``confidence`` is a ``{value, calibrated}`` mapping (taken from
        ``model_confidence(result)`` at the call site); ``language`` sets
        ``output_language`` only and never affects retrieval.
        """
        try:
            confidence_input = (
                ConfidenceInput(value=float(confidence["value"]), calibrated=bool(confidence["calibrated"]))
                if confidence is not None
                else None
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise RequestValidationError(
                "confidence must be a {value, calibrated} mapping.",
                reason="invalid_confidence",
                detail=type(exc).__name__,
            ) from exc
        try:
            request = RetrievalRequest(
                task_id=task_id,
                predicted_label=predicted_label,
                intent=intent,  # type: ignore[arg-type]
                question=question,
                confidence=confidence_input,
                output_language=language,  # type: ignore[arg-type]
            )
        except Exception as exc:
            raise RequestValidationError(
                "the retrieval request is invalid.",
                reason="invalid_request",
                detail=type(exc).__name__,
            ) from exc
        pack = self.retrieve_pack(request)
        return {
            "status": pack.status,
            "status_reason": pack.status_reason,
            "index_id": pack.index_id,
            "content_sha256": pack.content_sha256,
            "pack": dump_pack(pack),
        }

    # ------------------------------------------------------------ internals

    def _payload_map(self) -> dict[str, dict[str, Any]]:
        """Chunk id to store payload mapping (JSON dicts)."""
        payloads: dict[str, dict[str, Any]] = {}
        for chunk in self._index.chunks:
            dump = chunk.model_dump(mode="json") if hasattr(chunk, "model_dump") else dict(chunk)
            payloads[str(dump.get("chunk_id", getattr(chunk, "chunk_id", "")))] = dict(dump)
        return payloads

    def _row_map(self) -> dict[str, Any]:
        """Chunk id to chunks-row mapping (models when available)."""
        return {str(chunk.chunk_id): chunk for chunk in self._index.chunks}

    def _vector_map(self) -> dict[str, Any]:
        """Chunk id to index vector row (for dedup cosine)."""
        by_chunk_id = self._index.by_chunk_id
        vectors = self._index.vectors
        return {chunk_id: vectors[position] for chunk_id, position in dict(by_chunk_id).items()}

    def _provenance_context(self, request: RetrievalRequest, plan: Any) -> ProvenanceContext:
        """The D-26 context read from the opened index (D-21: taken, never re-read)."""
        snapshot = getattr(self._index, "registry_snapshot", None)
        snapshot_map = getattr(snapshot, "sources", None)
        if snapshot_map is None:
            snapshot_map = snapshot if isinstance(snapshot, Mapping) else {}
        manifest = getattr(self._index, "manifest", None)
        manifest_sources = getattr(manifest, "sources", None)
        if manifest_sources is None:
            manifest_sources = {}
        topics = plan.filter.get("topics")
        return ProvenanceContext(
            snapshot=dict(snapshot_map),
            live_registry=getattr(self._index, "live_registry", None),
            manifest_sources=dict(manifest_sources),
            predicted_label=request.predicted_label,
            allowed_topics=None if topics is None else set(topics),
            question_linked_seeds={seed.node_id for seed in plan.seeds if seed.origin == "question"},
            kg_edges=self._kg_edge_map(),
            payloads=self._payload_map(),
            rows=self._row_map(),
        )

    def _kg_edge_map(self) -> dict[str, Any]:
        """Edge id to edge model over the loaded graph (check-10 evidence)."""
        edges: dict[str, Any] = {}
        kg = getattr(self._index, "kg", None)
        graph = getattr(kg, "graph", None)
        if graph is None:
            return edges
        for _, _, key, data in graph.out_edges(keys=True, data=True):
            model = data.get("edge") if isinstance(data, dict) else None
            if model is not None:
                edges.setdefault(str(key), model)
        return edges

    def _trace(
        self,
        assembled: Any,
        fused: Sequence[FusedCandidate],
        provenance_drops: Sequence[Dropped],
        selection: Any,
    ) -> RetrievalTrace:
        """Assemble the D-31 trace, consistent with the pack by construction."""
        dropped_ids = {drop.chunk_id for drop in provenance_drops}
        dropped_ids |= {drop.chunk_id for drop in selection.dropped if drop.stage == "dedup"}
        post = tuple(entry.chunk_id for entry in fused if entry.chunk_id not in dropped_ids)
        selected = tuple(item.chunk_id for item in selection.selected)
        return RetrievalTrace(
            per_list={list_id: tuple(entries) for list_id, entries in assembled.lists.items()},
            fused=tuple(fused),
            post_provenance=post,
            selected=selected,
        )

    def _build_pack(
        self,
        *,
        request: RetrievalRequest,
        plan: Any,
        edges: Sequence[Any],
        survivors: Sequence[FusedCandidate],
        selection: Any,
        dropped: Sequence[Dropped],
        short_circuited: bool,
        timings: Mapping[str, float],
    ) -> EvidencePack:
        """Assemble, hash and return the evidence pack (D-29, D-30, D-33)."""
        index = self._index
        config = self._config
        by_key = {item.chunk_id: item.key for item in selection.selected}
        selected_ids = [item.chunk_id for item in selection.selected]
        payloads = self._payload_map()
        survivor_by_id = {entry.chunk_id: entry for entry in survivors}

        facts = self._assemble_facts(edges, survivor_by_id, by_key, selected_ids)
        items = [
            self._assemble_item(item, payloads[item.chunk_id], survivor_by_id[item.chunk_id])
            for item in selection.selected
        ]
        ordered_drops = sorted(
            (
                {
                    "chunk_id": drop.chunk_id,
                    "stage": drop.stage,
                    "reason": drop.reason,
                    "list_id": drop.list_id,
                }
                for drop in dropped
            ),
            key=lambda entry: ({"floor": 0, "provenance": 1, "dedup": 2, "budget": 3}[str(entry["stage"])], str(entry["chunk_id"])),
        )
        if selection.selected:
            status, reason = "ok", "complete"
        elif short_circuited:
            status, reason = "insufficient_evidence", "no_question_match"
        else:
            status, reason = "insufficient_evidence", str(selection.empty_reason or "all_dropped")
        question_query = next((query for query in plan.queries if query.origin == "question"), None)
        if request.confidence is not None and plan.band is not None:
            confidence: dict[str, Any] | None = {
                "value": round_confidence_4dp(float(request.confidence.value)),
                "calibrated": bool(request.confidence.calibrated),
                "band": plan.band,
            }
        else:
            confidence = None
        referenced = (
            {seed.node_id for seed in plan.seeds}
            | {entity.node_id for entity in plan.linked_entities}
            | {node for fact in facts for node in (fact["subject"], fact["object"])}
        )
        nodes = {node_id: self._pack_node(node_id) for node_id in sorted(referenced)}
        raw: dict[str, Any] = {
            "schema_version": "evidence-pack/1.0",
            "status": status,
            "status_reason": reason,
            "synthetic": bool(index.synthetic),
            "index_id": index.index_id,
            "kg_version": index.kg_version,
            "qf_version": self._templates.qf_version,
            "retriever_version": RETRIEVER_VERSION,
            "index": {
                "vectors_id": index.vectors_id,
                "corpus_version": index.corpus_version,
                "payload_schema_version": self._payload_schema,
                "kg_schema_version": self._kg_schema,
                "embedding_model_id": self._model_id,
            },
            "retriever": {
                "config_sha256": config.config_sha256,
                "templates_sha256": self._templates.sha256,
                "retrieval_signature": self._signature,
                **({} if config.mode == "hybrid" else {"mode": config.mode}),
            },
            "input": {
                "task_id": request.task_id,
                "predicted_label": request.predicted_label,
                "label_node_id": plan.label_node_id,
                "intent": request.intent,
                "question": question_query.text if question_query is not None else None,
                "question_sha256": question_query.sha256 if question_query is not None else None,
                "confidence": confidence,
                "output_language": request.output_language,
            },
            "plan_sha256": plan.plan_sha256,
            "queries": [
                {
                    "facet_id": query.facet_id,
                    "origin": query.origin,
                    "text": query.text,
                    "sha256": query.sha256,
                    "weight": query.weight,
                    "kg_terms": list(query.kg_terms),
                }
                for query in plan.queries
            ],
            "kg": {
                "seeds": [
                    {"node_id": seed.node_id, "weight": seed.weight, "origin": seed.origin}
                    for seed in plan.seeds
                ],
                "linked_entities": [
                    {
                        "node_id": entity.node_id,
                        "matched_key": entity.matched_key,
                        "lang": entity.lang,
                        "start": entity.start,
                        "end": entity.end,
                        "via": entity.via,
                    }
                    for entity in plan.linked_entities
                ],
                "nodes": nodes,
                "facts": facts,
            },
            "items": items,
            "dropped": ordered_drops,
            "budget": {
                "max_items": int(config.max_items),
                "max_tokens_est": int(config.max_tokens_est),
                "per_source_cap": int(config.per_source_cap),
                "used_items": int(selection.used_items),
                "used_tokens_est": int(selection.used_tokens_est),
            },
            "content_sha256": "0" * 64,
            "timings_ms": {key: float(value) for key, value in dict(timings).items()},
        }
        pack = EvidencePack.model_validate(raw)
        return pack.with_hash()

    def _assemble_facts(
        self,
        edges: Sequence[Any],
        survivor_by_id: Mapping[str, FusedCandidate],
        by_key: Mapping[str, str],
        selected_ids: Sequence[str],
    ) -> list[dict[str, Any]]:
        """Traversal-order facts whose valid evidence intersects the selection (D-29)."""
        selected = set(selected_ids)
        valid: dict[str, set[str]] = {}
        for chunk_id, candidate in survivor_by_id.items():
            if chunk_id not in selected:
                continue
            for signal in candidate.kg:
                valid.setdefault(str(signal.edge_id), set()).add(chunk_id)
        facts: list[dict[str, Any]] = []
        for edge in edges:
            chunks = valid.get(str(edge.edge_id))
            if not chunks:
                continue
            model = _edge_model(self._graph, str(edge.edge_id))
            subject = str(edge.source) if model is None else str(model.source)
            target = str(edge.target) if model is None else str(model.target)
            relation = str(edge.relation) if model is None else str(model.relation)
            _, subject_en, _ = _node_names(self._graph, subject)
            _, object_en, _ = _node_names(self._graph, target)
            qualifier = getattr(model, "qualifier", None) if model is not None else None
            qualifier_en = getattr(qualifier, "en", None)
            evidence = [by_key[chunk_id] for chunk_id in selected_ids if chunk_id in chunks]
            if not evidence:
                continue
            facts.append(
                {
                    "edge_id": str(edge.edge_id),
                    "subject": subject,
                    "subject_name_en": subject_en,
                    "relation": relation,
                    "object": target,
                    "object_name_en": object_en,
                    "qualifier_en": str(qualifier_en) if qualifier_en is not None else None,
                    "evidence": evidence,
                }
            )
            if len(facts) >= int(self._config.max_facts):
                break
        return facts

    def _pack_node(self, node_id: str) -> dict[str, Any]:
        """The breadcrumb slice for one referenced node (D-33)."""
        node_type, name_en, name_vi = _node_names(self._graph, node_id)
        return {"type": node_type, "name_en": name_en, "name_vi": name_vi}

    def _assemble_item(
        self, item: Any, payload: Mapping[str, Any], candidate: FusedCandidate
    ) -> dict[str, Any]:
        """One selected item with signals, metadata and the fixture flag (D-33)."""
        licence = payload.get("licence") if isinstance(payload.get("licence"), Mapping) else {}
        citation = payload.get("citation") if isinstance(payload.get("citation"), Mapping) else {}
        vector_signals = [
            {"facet_id": list_id, "rank": rank, "cosine": float(candidate.vector[list_id])}
            for list_id, rank in sorted(candidate.ranks.items())
            if list_id != "kg" and list_id in candidate.vector
        ]
        kg_signals = [
            {"edge_id": signal.edge_id, "hop": signal.hop, "seed": signal.seed, "path": list(signal.path)}
            for signal in candidate.kg
        ]
        return {
            "key": item.key,
            "chunk_id": item.chunk_id,
            "fused_rank": item.fused_rank,
            "fused_score": item.fused_score,
            "selected_by": item.selected_by,
            "facet_id": item.facet_id,
            "signals": {"vector": vector_signals, "kg": kg_signals},
            "text": str(payload.get("text", "")),
            "metadata": {
                "source_id": str(payload.get("source_id", "")),
                "doc_id": str(payload.get("doc_id", "")),
                "source_version": str(payload.get("source_version", "")),
                "source_sha256": str(payload.get("source_sha256", "")),
                "title": str(payload.get("title", "")),
                "publisher": str(payload.get("publisher", "")),
                "url": payload.get("url"),
                "publication_year": int(payload.get("publication_year", 1900)),
                "section": str(payload.get("section", "")),
                "section_path": list(payload.get("section_path") or []),
                "guideline_context": str(payload.get("guideline_context", "")),
                "citation": {"text": str(citation.get("text", "")), "locator": str(citation.get("locator", ""))},
                "licence": {
                    "id": str(licence.get("id", "")),
                    "display_allowed": bool(licence.get("display_allowed", False)),
                    "attribution": str(licence.get("attribution", "")),
                },
                "language": str(payload.get("language", "")),
                "retrieved_at": str(payload.get("retrieved_at", "")),
                "jurisdiction": payload.get("jurisdiction"),
                "evidence_type": str(payload.get("evidence_type", "")),
                "topic": str(payload.get("topic", "")),
                "applicable_labels": list(payload.get("applicable_labels") or []),
                "char_start": int(payload.get("char_start", 0)),
                "char_end": int(payload.get("char_end", 1)),
                "token_count_est": int(payload.get("token_count_est", 0)),
                "text_sha256": str(payload.get("text_sha256", "")),
            },
            "flags": {"synthetic": bool(knowledge_io.is_fixture_source(str(payload.get("source_id", "")), payload.get("flags")))},
        }
