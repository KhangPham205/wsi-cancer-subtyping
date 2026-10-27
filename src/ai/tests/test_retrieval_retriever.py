"""GraphRAGRetriever end to end: trace, modes, one-call rule, statuses (D-29..D-32).

Unit tests run on an in-memory rig (``make_index`` with a hand-built graph,
valid ``ChunkPayload`` rows and a ``ScriptedQueryEmbedder``); integration
tests run the three intents on the built synthetic index with the real fake
query embedder.  No test touches a live Ollama or the real corpus: real-index
and live paths stay gated for 12-11.
"""

from __future__ import annotations

import dataclasses
import os
import shutil
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
import yaml

pytest.importorskip("qdrant_client")

from wsi_ai.knowledge.ids import compute_chunk_id, compute_doc_id
from wsi_ai.knowledge.payload import ChunkPayload
from wsi_ai.knowledge.registry import Licence, Permissions, Pin, SnapshotEntry
from wsi_ai.retrieval import RETRIEVER_VERSION, knowledge_io
from wsi_ai.retrieval.config import RetrieverConfig, RetrievalSettings
from wsi_ai.retrieval.embedding import make_query_embedder
from wsi_ai.retrieval.errors import RequestValidationError
from wsi_ai.retrieval.evidence_pack import assert_backed_facts, dump_pack
from wsi_ai.retrieval.index import open_rag_index
from wsi_ai.retrieval.kg_runtime import KnowledgeGraph
from wsi_ai.retrieval.linking import AliasIndex
from wsi_ai.retrieval.query_formulation import formulate
from wsi_ai.retrieval.request import RetrievalRequest
from wsi_ai.retrieval.retriever import GraphRAGRetriever, RetrievalTrace
from wsi_ai.retrieval.templates import QueryTemplates
from wsi_ai.retrieval.testing.synthetic import build_synthetic_index, make_index

TASK_ID = "tcga_nsclc_luad_lusc"
DIM = 8
V1 = [1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
V2 = [0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
V3 = [0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0]
V4 = [0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0]
ORTHO = [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0]

TEMPLATES_YAML = """\
schema_version: "query-templates/1.0"
qf_version: "qf-1.0.0"
relation_priority: {is_a: 1, confirmed_by: 1, has_feature: 2, marker_positive: 2, typically_tested_for: 2, referred_to: 3, next_step: 3, marker_negative: 4}
intents:
  summary:
    topics: [overview, histopathology, ihc, care_pathway]
    relations: {is_a: 1, has_feature: 1, marker_positive: 1, confirmed_by: 1}
    pathway_roots: false
    facets:
      - {id: definition, w: 1.0, t: "{label_en}: definition and place among subtypes"}
      - {id: morphology, w: 1.0, t: "{label_en} features seen on microscopy: {kg.has_feature}"}
  next_steps:
    topics: [care_pathway, ihc, molecular_testing, referral_mdt]
    relations: {confirmed_by: 1, typically_tested_for: 1, referred_to: 2, next_step: 3}
    pathway_roots: true
    facets:
      - {id: confirmation, w: 1.0, t: "after finding {label_en}: review and confirmation, {kg.confirmed_by}"}
      - {id: referral, w: 0.8, t: "{label_en}: specialists involved in care: {kg.referred_to}"}
  follow_up:
    topics: "*"
    relations: {"*": 1}
    pathway_roots: false
    facets:
      - {id: anchor, w: 0.7, t: "{label_en}: {linked_entities_en}", requires: linked_entities}
label_overrides: {}
confidence:
  use: only_if_calibrated
  low_band_max: 0.70
  low_band_facet: {id: differential, w: 0.8, intents: [summary, next_steps], t: "distinguishing {label_en} from {other_labels_en} when findings are ambiguous"}
"""

TEXTS = {
    "c1": "SYNTHETIC TEST TEXT — not medical guidance: lung tumours with gland formation read as adenocarcinoma in this clinic.",
    "c2": "SYNTHETIC TEST TEXT — not medical guidance: immunohistochemistry with TTF-1 supports the adenocarcinoma diagnosis here.",
    "c3": "SYNTHETIC TEST TEXT — not medical guidance: the care team refers confirmed cases to a pulmonologist for staging workup.",
    "c4": "SYNTHETIC TEST TEXT — not medical guidance: squamous tumours with keratinisation read as carcinoma in this clinic.",
}
QUOTE_1 = "gland formation read as adenocarcinoma"
QUOTE_2 = "TTF-1 supports the adenocarcinoma diagnosis"


def _templates() -> QueryTemplates:
    import yaml

    return QueryTemplates.from_mapping(
        yaml.safe_load(TEMPLATES_YAML),
        topics=list(knowledge_io.payload_topics()),
        relation_names=knowledge_io.kg_relation_names(),
    )


def _node(node_id: str, node_type: str, en: str, vi: str, aliases_en: list[str], task_labels: dict) -> SimpleNamespace:
    return SimpleNamespace(
        id=node_id,
        type=node_type,
        name=SimpleNamespace(en=en, vi=vi),
        aliases=SimpleNamespace(en=list(aliases_en), vi=[]),
        task_labels=dict(task_labels),
    )


def _unit_graph(c1: str, c2: str) -> tuple[KnowledgeGraph, list[SimpleNamespace]]:
    """A hand-built graph: LUAD/LUSC subtypes plus two evidenced edges."""
    import networkx

    luad = _node("subtype:luad", "Subtype", "Lung adenocarcinoma", "Ung thư biểu mô tuyến phổi", ["LUAD"], {TASK_ID: "LUAD"})
    lusc = _node("subtype:lusc", "Subtype", "Lung squamous cell carcinoma", "Ung thư biểu mô vảy phổi", ["LUSC"], {TASK_ID: "LUSC"})
    f1 = _node("feature:gland", "HistologicFeature", "Gland formation", "Hình thành tuyến", [], {})
    p1 = _node("proc:ihc", "DiagnosticProcedure", "Immunohistochemistry", "Hóa mô miễn dịch", ["IHC"], {})
    graph = networkx.MultiDiGraph()
    for model in (luad, lusc, f1, p1):
        graph.add_node(model.id, type=model.type, node=model)

    def edge(edge_id: str, source: str, target: str, relation: str, chunk_id: str, quote: str, text: str) -> None:
        start = text.index(quote)
        graph.add_edge(
            source,
            target,
            key=edge_id,
            relation=relation,
            priority=None,
            edge=SimpleNamespace(
                id=edge_id,
                source=source,
                target=target,
                relation=relation,
                qualifier=None,
                evidence_chunk_ids=[chunk_id],
                evidence=[
                    SimpleNamespace(
                        chunk_ids=[chunk_id],
                        quote=quote,
                        span=SimpleNamespace(start=start, end=start + len(quote)),
                    )
                ],
            ),
        )

    edge("e1", "subtype:luad", "feature:gland", "has_feature", c1, QUOTE_1, TEXTS["c1"])
    edge("e2", "subtype:luad", "proc:ihc", "confirmed_by", c2, QUOTE_2, TEXTS["c2"])
    return KnowledgeGraph(graph), [luad, lusc, f1, p1]


SOURCE_SHA = "ab" * 32

# Same-source chunks need disjoint spans: identical (0, len) spans are genuine
# D-27 duplicates (overlap ÷ shorter == 1.0).  Edge evidence still validates
# through the quote-in-text rule.
SPANS = {"c1": (0, 500), "c2": (600, 1100), "c3": (0, 500), "c4": (600, 1100)}


def _payload(chunk_id: str, source_id: str, section: list[str], text: str, topic: str, labels: list[str], span: tuple[int, int]) -> ChunkPayload:
    from wsi_ai.knowledge.canonical import sha256_hex

    return ChunkPayload(
        schema_version="chunk-payload/1.0",
        chunk_id=chunk_id,
        chunk_ordinal=0,
        doc_id=compute_doc_id(source_id, SOURCE_SHA),
        source_id=source_id,
        source_version="v1",
        source_sha256=SOURCE_SHA,
        publication_year=2024,
        section=section[-1],
        guideline_context="Synthetic test guideline",
        citation={"text": "Synthetic Guide > Section (v1).", "locator": " > ".join(section)},
        title=f"Synthetic Guide {source_id[-1].upper()}",
        publisher="Synthetic Publisher",
        url="https://example.org/synthetic",
        section_path=list(section),
        merged_sections=[],
        licence={"id": "CC-BY-4.0", "display_allowed": True, "display_translation": True, "attribution": "Synthetic Publisher"},
        retrieved_at="2026-01-01T00:00:00Z",
        language="en",
        jurisdiction="US",
        audience="patient",
        evidence_type="guideline_recommendation",
        classification_edition=None,
        topic=topic,
        applicable_labels=list(labels),
        block_types=["paragraph"],
        text=text,
        text_sha256=sha256_hex(text.encode("utf-8")),
        embed_text_sha256="cd" * 32,
        char_start=span[0],
        char_end=span[1],
        token_count_est=11,
        token_count_embedder=None,
        chunker_version="test-1.0",
        normalizer_version="test-1.0",
        flags={"synthetic": True, "contains_dosage": False, "first_party": False, "undersized": False},
        dup_index=1,
    )


def _snapshot(source_id: str, title: str) -> SnapshotEntry:
    def permissions() -> Permissions:
        return Permissions(
            store=True, index=True, display_excerpt=True, display_translation=True,
            ground_llm=True, quote_in_repo=True, commercial=True,
        )

    return SnapshotEntry(
        source_id=source_id,
        status="active",
        title=title,
        publisher="Synthetic Publisher",
        url="https://example.org/synthetic",
        format="markdown",
        acquisition="http",
        language="en",
        audience="patient",
        jurisdiction="US",
        publication_year=2024,
        source_version="v1",
        evidence_type="guideline_recommendation",
        guideline_context="Synthetic test guideline",
        licence=Licence(id="CC-BY-4.0", permissions=permissions()),
        display_allowed=True,
        source_sha256=SOURCE_SHA,
        retrieved_at="2026-01-01T00:00:00Z",
        fetch=Pin(
            source_version="v1", method="http", url="https://example.org/synthetic",
            raw_file="guide.md", sha256=SOURCE_SHA, bytes=128,
            retrieved_at="2026-01-01T00:00:00Z", pinned_by="student", pinned_at="2026-01-01T00:00:00Z",
        ),
    )


def _fake_spec() -> SimpleNamespace:
    return SimpleNamespace(provider="fake", model="hash-v1", digest="ab" * 32, dim=DIM)


class _Rig:
    """An in-memory retrieval rig with valid provenance fixtures."""

    def __init__(self) -> None:
        from wsi_ai.retrieval.testing.synthetic import ScriptedQueryEmbedder

        self.templates = _templates()
        self.chunk_ids = {
            key: compute_chunk_id(
                "synthetic_guideline_a" if key in ("c1", "c2") else "synthetic_review_b",
                ["Overview"] if key in ("c1", "c4") else (["Testing", "IHC"] if key == "c2" else ["Care"]),
                TEXTS[key],
                1,
            )
            for key in ("c1", "c2", "c3", "c4")
        }
        self.graph, self.models = _unit_graph(self.chunk_ids["c1"], self.chunk_ids["c2"])
        self.payloads = [
            _payload(self.chunk_ids["c1"], "synthetic_guideline_a", ["Overview"], TEXTS["c1"], "overview", ["LUAD"], SPANS["c1"]),
            _payload(self.chunk_ids["c2"], "synthetic_guideline_a", ["Testing", "IHC"], TEXTS["c2"], "ihc", ["LUAD"], SPANS["c2"]),
            _payload(self.chunk_ids["c3"], "synthetic_review_b", ["Care"], TEXTS["c3"], "care_pathway", ["LUAD", "LUSC"], SPANS["c3"]),
            _payload(self.chunk_ids["c4"], "synthetic_review_b", ["Overview"], TEXTS["c4"], "overview", ["LUSC"], SPANS["c4"]),
        ]
        matrix = np.ascontiguousarray(np.asarray([V1, V2, V3, V4], dtype="<f4"), dtype="<f4")
        rag = make_index(
            chunks=self.payloads,
            vectors=matrix,
            kg=None,
            spec=_fake_spec(),
            templates=yaml.safe_load(TEMPLATES_YAML),
            kg_version="kg_" + "0" * 16,
        )
        self.index = dataclasses.replace(
            rag,
            kg=self.graph,
            alias_index=AliasIndex.build(SimpleNamespace(nodes=self.models)),
            registry_snapshot={
                "synthetic_guideline_a": _snapshot("synthetic_guideline_a", "Synthetic Guide A"),
                "synthetic_review_b": _snapshot("synthetic_review_b", "Synthetic Guide B"),
            },
            live_registry=SimpleNamespace(get=lambda sid: SimpleNamespace(status="active")),
            manifest=SimpleNamespace(
                sources={
                    "synthetic_guideline_a": {"sections": [["Overview"], ["Testing", "IHC"]], "doc_length": 100000},
                    "synthetic_review_b": {"sections": [["Care"], ["Overview"]], "doc_length": 100000},
                },
                topics=["overview", "histopathology", "ihc", "care_pathway", "molecular_testing", "referral_mdt", "terminology"],
                payload_schema_version="chunk-payload/1.0",
                kg_schema_version="1.0",
            ),
        )
        self.ScriptedQueryEmbedder = ScriptedQueryEmbedder

    def script_for(self, req: RetrievalRequest, mapping: dict[str, list[float]]) -> Any:
        """A scripted embedder answering each planned facet from *mapping* (facet id to row)."""
        plan = formulate(req, self.graph, self.index.alias_index, self.templates, RetrieverConfig())
        script = {query.text: mapping.get(query.facet_id, ORTHO) for query in plan.queries}
        return self.ScriptedQueryEmbedder(DIM, script, spec=_fake_spec())

    def retriever(self, req: RetrievalRequest, mapping: dict[str, list[float]], **config_kwargs: Any) -> GraphRAGRetriever:
        config = RetrieverConfig(**config_kwargs)
        embedder = self.script_for(req, mapping)
        # The script was built under default thresholds; configs only change floors and budgets.
        return GraphRAGRetriever(self.index, embedder, config=config)


@pytest.fixture(scope="module")
def rig() -> _Rig:
    return _Rig()


def _summary_req(**overrides: Any) -> RetrievalRequest:
    values: dict[str, Any] = {"task_id": TASK_ID, "predicted_label": "LUAD", "intent": "summary"}
    values.update(overrides)
    return RetrievalRequest(**values)


# ------------------------------------------------------------------ unit path


def test_three_intents_ok_on_unit_rig(rig: _Rig) -> None:
    summary = _summary_req()
    pack = rig.retriever(summary, {"definition": V1, "morphology": V2}).retrieve_pack(summary)
    assert pack.status == "ok"
    assert [item.chunk_id for item in pack.items] == [rig.chunk_ids["c1"], rig.chunk_ids["c2"]]
    assert_backed_facts(pack)

    next_steps = _summary_req(intent="next_steps")
    pack = rig.retriever(next_steps, {"confirmation": V2, "referral": V3}).retrieve_pack(next_steps)
    assert pack.status == "ok"
    assert pack.items

    follow_up = _summary_req(intent="follow_up", question="What is Gland formation?")
    pack = rig.retriever(follow_up, {"question": V1, "anchor": V1}).retrieve_pack(follow_up)
    assert pack.status == "ok"
    assert pack.items
    assert pack.input.question_sha256 is not None


def test_backed_facts_invariant(rig: _Rig) -> None:
    req = _summary_req()
    pack = rig.retriever(req, {"definition": V1, "morphology": V2}).retrieve_pack(req)
    assert len(pack.kg.facts) == 2
    # Traversal order: confirmed_by (priority 1) before has_feature (priority 2).
    assert [fact.edge_id for fact in pack.kg.facts] == ["e2", "e1"]
    keys = {item.key for item in pack.items}
    for fact in pack.kg.facts:
        assert fact.evidence
        assert set(fact.evidence) <= keys
    assert_backed_facts(pack)
    capped = rig.retriever(req, {"definition": V1, "morphology": V2}, max_facts=1).retrieve_pack(req)
    assert [fact.edge_id for fact in capped.kg.facts] == ["e2"]


def test_insufficient_no_question_match(rig: _Rig) -> None:
    req = _summary_req(intent="follow_up", question="How do I plant zinnias in spring?")
    pack = rig.retriever(req, {}).retrieve_pack(req)
    assert pack.status == "insufficient_evidence"
    assert pack.status_reason == "no_question_match"
    assert pack.items == []
    assert pack.kg.facts == []


def test_insufficient_all_dropped(rig: _Rig) -> None:
    req = _summary_req()
    pack = rig.retriever(req, {"definition": V1, "morphology": V2}, max_items=0).retrieve_pack(req)
    assert pack.status == "insufficient_evidence"
    assert pack.status_reason == "all_dropped"


def test_determinism_same_content_sha(rig: _Rig) -> None:
    req = _summary_req()
    first = rig.retriever(req, {"definition": V1, "morphology": V2}).retrieve_pack(req)
    second = rig.retriever(req, {"definition": V1, "morphology": V2}).retrieve_pack(req)
    assert first.content_sha256 == second.content_sha256
    assert dump_pack(first.with_hash())["items"] == dump_pack(second.with_hash())["items"]


def test_one_embed_call_per_request(rig: _Rig) -> None:
    req = _summary_req()
    calls: list[list[str]] = []
    inner = rig.script_for(req, {"definition": V1, "morphology": V2})

    class _Counting:
        spec = inner.spec
        dim = inner.dim

        def verify(self) -> Any:
            return inner.verify()

        def embed_queries(self, texts: Any) -> Any:
            calls.append(list(texts))
            return inner.embed_queries(texts)

    pack = GraphRAGRetriever(rig.index, _Counting()).retrieve_pack(req)
    assert pack.status == "ok"
    assert len(calls) == 1
    assert len(calls[0]) == len(pack.queries)


def test_only_tags_and_embed_endpoints_called(rig: _Rig) -> None:
    import httpx

    from wsi_ai.knowledge.embedders import EMBEDDER_SPECS

    seen: list[str] = []
    dim = EMBEDDER_SPECS["ollama:bge-m3:567m"].dim

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        count = len(__import__("json").loads(request.content.decode("utf-8"))["input"])
        rng = np.random.default_rng(11)
        matrix = rng.standard_normal((count, dim))
        matrix /= np.linalg.norm(matrix, axis=1, keepdims=True)
        return httpx.Response(200, json={"embeddings": matrix.tolist()})

    transport = httpx.MockTransport(handler)
    manifest_embedder = {
        "key": "ollama:bge-m3:567m",
        "provider": "ollama",
        "model": "bge-m3:567m",
        "digest": EMBEDDER_SPECS["ollama:bge-m3:567m"].digest,
        "dim": dim,
        "max_tokens": 8192,
        "query_template": "{query}",
        "document_template": "{text}",
    }
    embedder = make_query_embedder(
        manifest_embedder, host="http://127.0.0.1:11434", timeout_s=30, environ={}, transport=transport
    )
    # Chunk rows match the mock embedder dim so the store accepts the queries.
    rng = np.random.default_rng(23)
    wide = rng.standard_normal((len(rig.payloads), dim))
    wide /= np.linalg.norm(wide, axis=1, keepdims=True)
    matrix = np.ascontiguousarray(wide.astype("<f4"), dtype="<f4")
    rag = make_index(chunks=rig.payloads, vectors=matrix, kg=None, spec=_fake_spec(),
                     templates=yaml.safe_load(TEMPLATES_YAML))
    rag = dataclasses.replace(rag, kg=rig.graph, alias_index=AliasIndex(),
                              registry_snapshot=rig.index.registry_snapshot,
                              live_registry=rig.index.live_registry, manifest=rig.index.manifest)
    req = _summary_req()
    GraphRAGRetriever(rag, embedder).retrieve_pack(req)
    assert seen
    assert set(seen) <= {"/api/tags", "/api/embed"}
    assert seen.count("/api/embed") == 1


def test_modes_vector_only_kg_only(rig: _Rig) -> None:
    req = _summary_req()
    vector_only = rig.retriever(req, {"definition": V1, "morphology": V2}, mode="vector_only").retrieve_pack(req)
    assert vector_only.status == "ok"
    assert vector_only.kg.facts == []
    assert all(not item.signals.kg for item in vector_only.items)
    assert dump_pack(vector_only)["retriever"]["mode"] == "vector_only"

    kg_only = rig.retriever(req, {}, mode="kg_only").retrieve_pack(req)
    assert kg_only.status == "ok"
    assert {item.chunk_id for item in kg_only.items} <= {rig.chunk_ids["c1"], rig.chunk_ids["c2"]}
    assert all(item.facet_id is None for item in kg_only.items)
    assert dump_pack(kg_only)["retriever"]["mode"] == "kg_only"


def test_compiled_index_kg_evidence_survives_provenance(rig: _Rig) -> None:
    """Real opened indexes carry a compiled KG, not the traversal wrapper."""
    import copy

    edges = []
    for _, _, _, data in rig.graph.graph.out_edges(keys=True, data=True):
        edge = copy.copy(data["edge"])
        edge.status = "active"
        edge.priority = None
        edges.append(edge)
    compiled = SimpleNamespace(nodes=rig.models, edges=edges)
    index = dataclasses.replace(rig.index, kg=compiled)
    req = _summary_req()
    retriever = GraphRAGRetriever(index, rig.script_for(req, {}), config=RetrieverConfig(mode="kg_only"))
    pack = retriever.retrieve_pack(req)
    assert pack.status == "ok"
    assert pack.items and all(item.signals.kg for item in pack.items)
    assert not any(row.reason == "kg_evidence_invalid" for row in pack.dropped)


def test_hybrid_bytes_unchanged_by_mode_field(rig: _Rig) -> None:
    req = _summary_req()
    default = rig.retriever(req, {"definition": V1, "morphology": V2}).retrieve_pack(req)
    explicit = rig.retriever(req, {"definition": V1, "morphology": V2}, mode="hybrid").retrieve_pack(req)
    assert "mode" not in dump_pack(default)["retriever"]
    assert "mode" not in dump_pack(explicit)["retriever"]
    assert default.content_sha256 == explicit.content_sha256


def test_trace_consistent_with_pack(rig: _Rig) -> None:
    req = _summary_req()
    pack, trace = rig.retriever(req, {"definition": V1, "morphology": V2}).retrieve_with_trace(req)
    assert isinstance(trace, RetrievalTrace)
    assert trace.selected == tuple(item.chunk_id for item in pack.items)
    assert set(trace.selected) <= set(trace.post_provenance)
    fused_ranks = {entry.chunk_id: entry.fused_rank for entry in trace.fused}
    for item in pack.items:
        assert fused_ranks[item.chunk_id] == item.fused_rank
    listed = {chunk_id for entries in trace.per_list.values() for chunk_id in [entry.chunk_id for entry in entries]}
    assert set(trace.selected) <= listed
    assert set(trace.per_list) >= {"definition", "morphology", "kg"}


def test_language_does_not_change_items(rig: _Rig) -> None:
    english = _summary_req(output_language="en")
    vietnamese = _summary_req(output_language="vi")
    mapping = {"definition": V1, "morphology": V2}
    first = rig.retriever(english, mapping).retrieve_pack(english)
    second = rig.retriever(vietnamese, mapping).retrieve_pack(vietnamese)
    assert [item.chunk_id for item in first.items] == [item.chunk_id for item in second.items]
    assert second.input.output_language == "vi"


def test_retrieve_mapping_matches_phase13_protocol(rig: _Rig) -> None:
    retriever = rig.retriever(_summary_req(), {"definition": V1, "morphology": V2})
    mapping = retriever.retrieve(
        task_id=TASK_ID, predicted_label="LUAD",
        confidence={"value": 0.5, "calibrated": True}, intent="summary",
    )
    assert mapping["status"] == "ok"
    assert mapping["pack"]["input"]["confidence"] == {"value": 0.5, "calibrated": True, "band": "low"}
    assert any(query["origin"] == "confidence" for query in mapping["pack"]["queries"])
    uncalibrated = retriever.retrieve(task_id=TASK_ID, predicted_label="LUAD", intent="summary")
    assert uncalibrated["pack"]["input"]["confidence"] is None
    assert uncalibrated["pack"]["input"]["output_language"] == "en"
    vietnamese = retriever.retrieve(
        task_id=TASK_ID, predicted_label="LUAD", intent="summary", language="vi",
    )
    assert vietnamese["pack"]["input"]["output_language"] == "vi"
    assert [item["chunk_id"] for item in vietnamese["pack"]["items"]] == [
        item["chunk_id"] for item in uncalibrated["pack"]["items"]
    ]
    with pytest.raises(RequestValidationError):
        retriever.retrieve(task_id=TASK_ID, predicted_label="LUAD", confidence={"value": 2.0}, intent="summary")


def test_index_identity(rig: _Rig) -> None:
    retriever = rig.retriever(_summary_req(), {"definition": V1})
    identity = retriever.index_identity()
    assert set(identity) == {
        "index_id", "kg_version", "qf_version", "retriever_version", "embedding_model_id",
        "corpus_version", "templates_sha256", "retriever_config_sha256", "retrieval_signature",
    }
    assert identity["qf_version"] == "qf-1.0.0"
    assert identity["retriever_version"] == RETRIEVER_VERSION
    assert identity["retrieval_signature"].startswith("qf-1.0.0|")
    assert identity["retriever_config_sha256"] == RetrieverConfig().config_sha256


# ------------------------------------------------------- synthetic-index path


@pytest.fixture(scope="module")
def opened_index(tmp_path_factory: pytest.TempPathFactory):
    """The built synthetic index opened through the wrapper with fixture templates."""
    built = build_synthetic_index(tmp_path_factory.mktemp("retrieval-synth"), activate=True)
    knowledge_dir = tmp_path_factory.mktemp("retrieval-knowledge")
    shutil.copytree(built.knowledge_dir, knowledge_dir, dirs_exist_ok=True)
    queries_dir = knowledge_dir / "queries"
    queries_dir.mkdir(parents=True, exist_ok=True)
    (queries_dir / "templates.yaml").write_text(TEMPLATES_YAML, encoding="utf-8")
    settings = RetrievalSettings.from_env(
        {"WSI_ALLOW_SYNTHETIC_CORPUS": "1"},
        indexes_dir=built.indexes_dir,
        knowledge_dir=knowledge_dir,
    )
    return open_rag_index(settings, built.index_id)


def test_three_intents_ok_on_synthetic_index(opened_index) -> None:
    config = RetrieverConfig(similarity_floor=0.0)
    from wsi_ai.retrieval.embedding import make_query_embedder as _make

    manifest = opened_index.manifest
    embedder = _make(
        dict(manifest.embedder), host="http://127.0.0.1:11434", timeout_s=30,
        environ={"WSI_ALLOW_SYNTHETIC_CORPUS": "1"},
    )
    retriever = GraphRAGRetriever(opened_index, embedder, config=config)
    summary = retriever.retrieve_pack(RetrievalRequest(task_id=TASK_ID, predicted_label="LUAD", intent="summary"))
    assert summary.status == "ok", summary.status_reason
    assert summary.items
    assert_backed_facts(summary)
    assert all(item.flags.synthetic for item in summary.items)
    assert summary.synthetic is True
    next_steps = retriever.retrieve_pack(RetrievalRequest(task_id=TASK_ID, predicted_label="LUAD", intent="next_steps"))
    assert next_steps.status == "ok", next_steps.status_reason
    follow_up = retriever.retrieve_pack(
        RetrievalRequest(task_id=TASK_ID, predicted_label="LUAD", intent="follow_up", question="What is TTF-1?")
    )
    assert follow_up.status == "ok", follow_up.status_reason


def test_default_vector_floor_refuses_synthetic_index(opened_index) -> None:
    from wsi_ai.retrieval.embedding import make_query_embedder as _make

    manifest = opened_index.manifest
    embedder = _make(
        dict(manifest.embedder), host="http://127.0.0.1:11434", timeout_s=30,
        environ={"WSI_ALLOW_SYNTHETIC_CORPUS": "1"},
    )
    retriever = GraphRAGRetriever(opened_index, embedder, config=RetrieverConfig(mode="vector_only"))
    pack = retriever.retrieve_pack(RetrievalRequest(task_id=TASK_ID, predicted_label="LUAD", intent="summary"))
    # τ = 0.40 is an UNVERIFIED placeholder: token-bucket similarities on the
    # synthetic corpus sit near 0.11, so the default floor drops every vector.
    assert pack.status == "insufficient_evidence"
    assert pack.status_reason == "no_candidates"
