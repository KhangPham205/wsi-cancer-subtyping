"""Golden-pack regeneration for the retrieval synthetic suite (D-33, D-34).

The four D-34 golden packs (``summary_luad``, ``next_steps_luad_low``,
``follow_up_vi``, ``insufficient``) are built end to end through the real
retrieval path — :func:`~wsi_ai.retrieval.testing.synthetic.make_index`
plus :class:`~wsi_ai.retrieval.testing.synthetic.ScriptedQueryEmbedder` —
over an in-memory rig with valid ``ChunkPayload`` rows, a hand-built LUAD /
LUSC graph and the **repo** ``knowledge/queries/templates.yaml``.  Every
pack is synthetic-flagged and carries no real corpus text (D-34, D-45).

Timings are zeroed before serialisation (the content hash excludes them by
construction), so regeneration is byte-identical across processes and
machines.  :func:`pack_bytes` is the single writer: the committed fixtures
are exactly ``canonical_json_bytes(dump_pack(pack))`` with no trailing
newline.  Golden content regenerates only — hand edits are refused by the
byte test in ``tests/test_retrieval_golden_packs.py`` (D-07 regen-only rule).

Run: ``python -m wsi_ai.retrieval.testing.regen_golden [--out DIR]`` rewrites
the four packs plus the schema snapshot.  Any byte change needs the matching
``RETRIEVER_VERSION``/``qf_version`` bump plus an ADR in the same commit.
"""

from __future__ import annotations

import argparse
import dataclasses
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import yaml

from wsi_ai.evidence_io import canonical_json_bytes
from wsi_ai.retrieval import knowledge_io
from wsi_ai.retrieval.config import RetrieverConfig
from wsi_ai.retrieval.evidence_pack import EvidencePack, dump_pack
from wsi_ai.retrieval.kg_runtime import KnowledgeGraph
from wsi_ai.retrieval.linking import AliasIndex
from wsi_ai.retrieval.query_formulation import formulate
from wsi_ai.retrieval.request import RetrievalRequest
from wsi_ai.retrieval.retriever import GraphRAGRetriever
from wsi_ai.retrieval.templates import QueryTemplates
from wsi_ai.retrieval.testing.synthetic import (
    SYNTHETIC_TEXT_PREFIX,
    ScriptedQueryEmbedder,
    make_index,
)
from wsi_ai.retrieval.vector_store import NumpyVectorStore

__all__ = [
    "GOLDEN_CORPUS_VERSION",
    "GOLDEN_INDEX_ID",
    "GOLDEN_KG_VERSION",
    "GOLDEN_VECTORS_ID",
    "PACK_NAMES",
    "TASK_ID",
    "build_pack",
    "main",
    "pack_bytes",
    "regen_all",
    "repo_templates",
    "schema_snapshot_bytes",
]

#: The four golden packs, in canonical intent order (D-34).
PACK_NAMES: tuple[str, ...] = (
    "summary_luad",
    "next_steps_luad_low",
    "follow_up_vi",
    "insufficient",
)

#: Fixed golden index identity (all four packs share one golden index).
GOLDEN_INDEX_ID = "idx_" + "0" * 16
GOLDEN_VECTORS_ID = "vec_" + "0" * 16
GOLDEN_KG_VERSION = "kg_" + "0" * 16
GOLDEN_CORPUS_VERSION = "2026.01.0"

#: The canonical retrieval task id (Phase 6).
TASK_ID = "tcga_nsclc_luad_lusc"

#: The embedder spec behind every golden pack (real fake spec, dim 256).
_SPEC_KEY = "fake:hash-v1"

#: Nonsense question behind the insufficient pack (links nothing).
INSUFFICIENT_QUESTION = "How do I plant zinnias in spring?"

#: Vietnamese follow-up question (links the EN alias inside VI text).
FOLLOW_UP_VI_QUESTION = "Gland formation là gì?"


def _dim() -> int:
    from wsi_ai.knowledge.embedders import EMBEDDER_SPECS

    return int(EMBEDDER_SPECS[_SPEC_KEY].dim)


def _spec() -> Any:
    from wsi_ai.knowledge.embedders import EMBEDDER_SPECS

    return EMBEDDER_SPECS[_SPEC_KEY]


def repo_templates() -> QueryTemplates:
    """The repo ``knowledge/queries/templates.yaml`` through strict validation."""
    from wsi_ai.runtime import paths as paths_mod

    path = Path(paths_mod.repo_root()) / "knowledge" / "queries" / "templates.yaml"
    mapping = yaml.safe_load(path.read_text(encoding="utf-8"))
    return QueryTemplates.from_mapping(
        mapping,
        topics=list(knowledge_io.payload_topics()),
        relation_names=knowledge_io.kg_relation_names(),
    )


# ------------------------------------------------------------------ rig text

TEXTS = {
    "c1": f"{SYNTHETIC_TEXT_PREFIX}: lung tumours with gland formation read as adenocarcinoma in this clinic.",
    "c2": f"{SYNTHETIC_TEXT_PREFIX}: immunohistochemistry with TTF-1 supports the adenocarcinoma diagnosis here.",
    "c3": f"{SYNTHETIC_TEXT_PREFIX}: the care team refers confirmed cases to a pulmonologist for staging workup.",
    "c4": f"{SYNTHETIC_TEXT_PREFIX}: squamous tumours with keratinisation read as carcinoma in this clinic.",
}
QUOTE_1 = "gland formation read as adenocarcinoma"
QUOTE_2 = "TTF-1 supports the adenocarcinoma diagnosis"

SOURCE_SHA = "ab" * 32

# Same-source chunks need disjoint spans: identical spans are genuine D-27
# duplicates (copied from the retriever unit rig).
SPANS = {"c1": (0, 500), "c2": (600, 1100), "c3": (0, 500), "c4": (600, 1100)}


def _row(dim: int, position: int) -> list[float]:
    row = [0.0] * dim
    row[position] = 1.0
    return row


def _node(
    node_id: str,
    node_type: str,
    en: str,
    vi: str,
    aliases_en: list[str],
    task_labels: dict[str, str],
) -> SimpleNamespace:
    return SimpleNamespace(
        id=node_id,
        type=node_type,
        name=SimpleNamespace(en=en, vi=vi),
        aliases=SimpleNamespace(en=list(aliases_en), vi=[]),
        task_labels=dict(task_labels),
    )


def _graph(c1: str, c2: str) -> tuple[KnowledgeGraph, list[SimpleNamespace]]:
    """The golden graph: LUAD/LUSC subtypes plus two evidenced edges."""
    import networkx

    luad = _node(
        "subtype:luad", "Subtype", "Lung adenocarcinoma", "Ung thư biểu mô tuyến phổi",
        ["LUAD"], {TASK_ID: "LUAD"},
    )
    lusc = _node(
        "subtype:lusc", "Subtype", "Ung thư biểu mô vảy phổi", "Ung thư biểu mô vảy phổi",
        ["LUSC"], {TASK_ID: "LUSC"},
    )
    f1 = _node("feature:gland", "HistologicFeature", "Gland formation", "Hình thành tuyến", [], {})
    p1 = _node(
        "proc:ihc", "DiagnosticProcedure", "Immunohistochemistry", "Hóa mô miễn dịch", ["IHC"], {},
    )
    graph = networkx.MultiDiGraph()
    for model in (luad, lusc, f1, p1):
        graph.add_node(model.id, type=model.type, node=model)

    def edge(
        edge_id: str, source: str, target: str, relation: str, chunk_id: str, quote: str, text: str
    ) -> None:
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


def _payload(
    chunk_id: str,
    source_id: str,
    section: list[str],
    text: str,
    topic: str,
    labels: list[str],
    span: tuple[int, int],
) -> Any:
    from wsi_ai.knowledge.canonical import sha256_hex
    from wsi_ai.knowledge.ids import compute_doc_id
    from wsi_ai.knowledge.payload import ChunkPayload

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
        licence={
            "id": "CC-BY-4.0",
            "display_allowed": True,
            "display_translation": True,
            "attribution": "Synthetic Publisher",
        },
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


def _snapshot(source_id: str, title: str) -> Any:
    from wsi_ai.knowledge.registry import Licence, Permissions, Pin, SnapshotEntry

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


def _build_index(templates: QueryTemplates) -> tuple[Any, KnowledgeGraph, dict[str, str]]:
    """The golden in-memory index: valid rows, the golden graph, numpy store."""
    from wsi_ai.knowledge.ids import compute_chunk_id
    from wsi_ai.runtime import paths as paths_mod

    raw_mapping = yaml.safe_load(
        (Path(paths_mod.repo_root()) / "knowledge" / "queries" / "templates.yaml").read_text(
            encoding="utf-8"
        )
    )

    chunk_ids = {
        key: compute_chunk_id(
            "synthetic_guideline_a" if key in ("c1", "c2") else "synthetic_review_b",
            ["Overview"] if key in ("c1", "c4") else (["Testing", "IHC"] if key == "c2" else ["Care"]),
            TEXTS[key],
            1,
        )
        for key in ("c1", "c2", "c3", "c4")
    }
    graph, models = _graph(chunk_ids["c1"], chunk_ids["c2"])
    payloads = [
        _payload(chunk_ids["c1"], "synthetic_guideline_a", ["Overview"], TEXTS["c1"], "overview", ["LUAD"], SPANS["c1"]),
        _payload(chunk_ids["c2"], "synthetic_guideline_a", ["Testing", "IHC"], TEXTS["c2"], "ihc", ["LUAD"], SPANS["c2"]),
        _payload(chunk_ids["c3"], "synthetic_review_b", ["Care"], TEXTS["c3"], "care_pathway", ["LUAD", "LUSC"], SPANS["c3"]),
        _payload(chunk_ids["c4"], "synthetic_review_b", ["Overview"], TEXTS["c4"], "overview", ["LUSC"], SPANS["c4"]),
    ]
    dim = _dim()
    matrix = np.ascontiguousarray(
        np.asarray([_row(dim, 0), _row(dim, 1), _row(dim, 2), _row(dim, 3)], dtype="<f4"),
        dtype="<f4",
    )
    store = NumpyVectorStore(dim)
    # make_index hydrates only the store it creates itself; a caller-owned
    # store is upserted here, exactly like production hydration (D-22).
    store.upsert_many(
        [chunk.chunk_id for chunk in payloads],
        matrix,
        [chunk.model_dump(mode="json") for chunk in payloads],
    )
    rag = make_index(
        chunks=payloads,
        vectors=matrix,
        kg=None,
        spec=_spec(),
        templates=raw_mapping,
        index_id=GOLDEN_INDEX_ID,
        vectors_id=GOLDEN_VECTORS_ID,
        kg_version=GOLDEN_KG_VERSION,
        corpus_version=GOLDEN_CORPUS_VERSION,
        store=store,
    )
    index = dataclasses.replace(
        rag,
        kg=graph,
        templates=templates,
        alias_index=AliasIndex.build(SimpleNamespace(nodes=models)),
        registry_snapshot={
            "synthetic_guideline_a": _snapshot("synthetic_guideline_a", "Synthetic Guide A"),
            "synthetic_review_b": _snapshot("synthetic_review_b", "Synthetic Guide B"),
        },
        live_registry=SimpleNamespace(get=lambda sid: SimpleNamespace(status="active")),
        manifest=SimpleNamespace(
            sources={
                "synthetic_guideline_a": {
                    "sections": [["Overview"], ["Testing", "IHC"]],
                    "doc_length": 100000,
                },
                "synthetic_review_b": {
                    "sections": [["Care"], ["Overview"]],
                    "doc_length": 100000,
                },
            },
            topics=[
                "overview", "histopathology", "ihc", "care_pathway", "molecular_testing",
                "pdl1", "staging_workup", "referral_mdt",
            ],
            payload_schema_version="chunk-payload/1.0",
            kg_schema_version="1.0",
        ),
    )
    return index, graph, chunk_ids


# ------------------------------------------------------------------ requests

def _requests() -> dict[str, RetrievalRequest]:
    from wsi_ai.retrieval.request import ConfidenceInput

    return {
        "summary_luad": RetrievalRequest(task_id=TASK_ID, predicted_label="LUAD", intent="summary"),
        "next_steps_luad_low": RetrievalRequest(
            task_id=TASK_ID,
            predicted_label="LUAD",
            intent="next_steps",
            confidence=ConfidenceInput(value=0.5, calibrated=True),
        ),
        "follow_up_vi": RetrievalRequest(
            task_id=TASK_ID,
            predicted_label="LUAD",
            intent="follow_up",
            question=FOLLOW_UP_VI_QUESTION,
            output_language="vi",
        ),
        "insufficient": RetrievalRequest(
            task_id=TASK_ID,
            predicted_label="LUAD",
            intent="follow_up",
            question=INSUFFICIENT_QUESTION,
        ),
    }


def _script_for(
    req: RetrievalRequest,
    index: Any,
    graph: KnowledgeGraph,
    templates: QueryTemplates,
) -> ScriptedQueryEmbedder:
    """A scripted embedder answering each planned facet with a one-hot row."""
    from wsi_ai.knowledge.ids import compute_chunk_id  # noqa: F401  (kept for symmetry)

    dim = _dim()
    ortho = _row(dim, dim - 1)
    plan = formulate(req, graph, index.alias_index, templates, RetrieverConfig())
    rows = {"c1": _row(dim, 0), "c2": _row(dim, 1), "c3": _row(dim, 2)}
    # Per-intent facet scripts: every planned query hits a one-hot chunk row
    # at cosine 1.0 (above the floor), so the golden selection is stable.
    # next_steps spreads over c2 (ihc) and c3 (care_pathway); both topics are
    # allowed there, while c1 (overview) is topic-filtered by design.
    facet_rows = {
        "definition": "c1",
        "morphology": "c1",
        "confirmation": "c2",
        "biomarkers": "c3",
        "staging": "c3",
        "referral": "c3",
        "differential": "c1",
    }
    script: dict[str, list[float]] = {}
    for query in plan.queries:
        if req.intent == "follow_up" and req.question == INSUFFICIENT_QUESTION:
            script[query.text] = ortho
        elif query.origin in ("question", "anchor"):
            script[query.text] = rows["c1"]
        else:
            script[query.text] = rows[facet_rows.get(query.facet_id, "c2")]
    return ScriptedQueryEmbedder(dim, script, spec=_spec())


def build_pack(name: str) -> EvidencePack:
    """Build one golden pack end to end with zeroed timings (D-34)."""
    from wsi_ai.retrieval.evidence_pack import PackTimings

    if name not in _requests():
        raise ValueError(f"unknown golden pack {name!r}.")
    templates = repo_templates()
    index, graph, _ = _build_index(templates)
    req = _requests()[name]
    embedder = _script_for(req, index, graph, templates)
    pack = GraphRAGRetriever(index, embedder).retrieve_pack(req)
    zero = PackTimings(
        hydrate=0.0, embed=0.0, search=0.0, kg=0.0,
        fuse=0.0, provenance=0.0, select=0.0, total=0.0,
    )
    # The content hash excludes timings, so zeroing keeps it valid.
    return pack.model_copy(update={"timings_ms": zero})


def pack_bytes(name: str) -> bytes:
    """The exact committed bytes of one golden pack (no trailing newline)."""
    return canonical_json_bytes(dump_pack(build_pack(name)))


def regen_all() -> dict[str, bytes]:
    """Regenerate every golden pack: name to exact file bytes."""
    return {name: pack_bytes(name) for name in PACK_NAMES}


def schema_snapshot_bytes() -> bytes:
    """The exact committed schema-snapshot bytes (no trailing newline)."""
    return canonical_json_bytes(EvidencePack.model_json_schema())


def default_dirs() -> tuple[Path, Path]:
    """The (packs dir, schema path) under the AI test fixtures."""
    from wsi_ai.runtime import paths as paths_mod

    fixtures = Path(paths_mod.repo_root()) / "src" / "ai" / "tests" / "fixtures" / "retrieval"
    return fixtures / "packs", fixtures / "evidence_pack.schema.json"


def main(argv: list[str] | None = None) -> int:
    """Rewrite the golden packs plus the schema snapshot (regen only)."""
    parser = argparse.ArgumentParser(description="Regenerate the retrieval golden packs.")
    parser.add_argument(
        "--out",
        default=None,
        help="fixtures/retrieval dir to write (default: the repo fixtures dir).",
    )
    args = parser.parse_args(argv)
    if args.out is None:
        packs_dir, schema_path = default_dirs()
    else:
        root = Path(args.out)
        packs_dir, schema_path = root / "packs", root / "evidence_pack.schema.json"
    packs_dir.mkdir(parents=True, exist_ok=True)
    for name, data in regen_all().items():
        (packs_dir / f"{name}.json").write_bytes(data)
    schema_path.write_bytes(schema_snapshot_bytes())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
