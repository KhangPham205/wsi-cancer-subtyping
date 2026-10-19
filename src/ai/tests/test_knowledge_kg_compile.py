"""The D-32 KG compile step (KG-01).

Task 1 tracer: the fixture KG compiles on the prepared synthetic corpus with
resolution rate 1.0, overlapping spans map to ``chunk_ids``/``chunk_ids_full``
and the header carries the compiler versions.  Task 2 adds the retired,
proposed, alias, version-identity and re-verification cases; Task 3 the CLI.
"""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace

import pytest

FIXTURE_KG = (
    Path(__file__).resolve().parents[1]
    / "wsi_ai"
    / "knowledge"
    / "testing"
    / "corpus"
    / "knowledge"
    / "kg"
    / "synthetic_kb.kg.yaml"
)


def _prepare(tmp_path: Path):
    from wsi_ai.knowledge.testing.synthetic import prepare_synthetic_knowledge

    return prepare_synthetic_knowledge(tmp_path / "kb")


def _normalize_all(prepared):
    from wsi_ai.knowledge.normalizers import run as normalize_run
    from wsi_ai.knowledge.registry import load_registry

    registry = load_registry(prepared.knowledge_dir, allow_fixtures=True)
    normalize_run.normalize_all_active(
        registry,
        raw_dirs=[prepared.raw_root],
        normalized_dir=prepared.knowledge_data_dir / "normalized",
    )
    return registry


def _compile_inputs(prepared, registry):
    from wsi_ai.knowledge.chunking import ChunkerConfig, build_payloads, chunk_document
    from wsi_ai.knowledge.embedders import EMBEDDER_SPECS
    from wsi_ai.knowledge.normalizers.model import load_normalized_doc

    template = EMBEDDER_SPECS["ollama:bge-m3:567m"].document_template
    docs = {}
    chunks = []
    for entry in sorted(registry.active(), key=lambda item: item.source_id):
        doc = load_normalized_doc(
            prepared.knowledge_data_dir, entry.source_id, entry.source_version
        )
        docs[entry.source_id] = doc
        spans = chunk_document(doc, config=ChunkerConfig())
        chunks.extend(
            build_payloads(
                doc,
                spans,
                snapshot=registry.snapshot_entry(entry.source_id),
                registry_file=registry.file,
                document_template=template,
            )
        )
    return docs, chunks


@pytest.fixture
def compiled(tmp_path: Path):
    from wsi_ai.knowledge import kg as kg_mod

    prepared = _prepare(tmp_path)
    registry = _normalize_all(prepared)
    docs, chunks = _compile_inputs(prepared, registry)
    graph = kg_mod.load_kg_file(FIXTURE_KG)
    result = kg_mod.compile_kg(graph, registry, docs, chunks)
    return result, docs, chunks, registry, graph


def test_compile_synthetic_resolution_rate_1(compiled) -> None:
    """Every active fixture edge resolves; every evidence chunk id exists."""
    result, _docs, chunks, _registry, _graph = compiled
    assert result.counts.quotes == result.counts.resolved
    assert result.counts.quotes > 0
    assert result.counts.resolved / result.counts.quotes == 1.0
    known = {chunk.chunk_id for chunk in chunks}
    for edge in result.edges:
        if edge.status != "active":
            continue
        assert edge.evidence, edge.id
        for item in edge.evidence:
            assert item.chunk_ids, item.quote
            assert set(item.chunk_ids) <= known
            assert set(item.chunk_ids_full) <= set(item.chunk_ids)
        assert set(edge.evidence_chunk_ids) <= known


def test_compile_maps_chunk_ids_full_and_partial() -> None:
    """Overlap regions list two chunks; whole-span chunks land in ``chunk_ids_full``."""
    from wsi_ai.knowledge import kg as kg_mod
    from wsi_ai.knowledge.canonical import sha256_hex
    from wsi_ai.knowledge.ids import compute_chunk_id

    words = "alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima mike november".split()
    full_text = " ".join(words)
    source_id = "test_mini"
    source_version = "2026-01-01"
    source_sha256 = "0" * 64
    doc_id = "doc_" + "0" * 16

    from wsi_ai.knowledge.normalizers.model import NormalizedDoc
    from wsi_ai.knowledge.payload import ChunkPayload
    from wsi_ai.text.normalize import TEXTNORM_VERSION

    doc = NormalizedDoc.model_validate(
        {
            "source_id": source_id,
            "source_version": source_version,
            "source_sha256": source_sha256,
            "doc_id": doc_id,
            "textnorm_version": TEXTNORM_VERSION,
            "format": "markdown",
            "profile": None,
            "rules_fingerprint": "test-fingerprint",
            "language": "en",
            "title": "Mini doc",
            "blocks": [
                {
                    "ordinal": 0,
                    "section_path": ["Overview"],
                    "block_type": "paragraph",
                    "text": full_text,
                    "char_start": 0,
                    "char_end": len(full_text),
                    "topic": "overview",
                    "applicable_labels": ["LUAD"],
                }
            ],
            "full_text": full_text,
            "full_text_sha256": sha256_hex(full_text.encode("utf-8")),
            "headings": [],
            "stats": {},
        }
    )

    def _payload(ordinal: int, start: int, end: int) -> ChunkPayload:
        text = full_text[start:end]
        return ChunkPayload.model_validate(
            {
                "chunk_id": compute_chunk_id(source_id, ["Overview"], text),
                "chunk_ordinal": ordinal,
                "doc_id": doc_id,
                "source_id": source_id,
                "source_version": source_version,
                "source_sha256": source_sha256,
                "publication_year": 2026,
                "section": "Overview",
                "guideline_context": "Mini context",
                "citation": {"text": "Mini citation.", "locator": "Overview"},
                "title": "Mini doc",
                "publisher": "Mini publisher",
                "url": "https://example.org/mini",
                "section_path": ["Overview"],
                "merged_sections": [],
                "licence": {
                    "id": "LicenseRef-synthetic-test-fixture",
                    "display_allowed": True,
                    "display_translation": True,
                    "attribution": "Mini",
                },
                "retrieved_at": "2026-01-01T00:00:00Z",
                "language": "en",
                "jurisdiction": "INTL",
                "audience": "health_professional",
                "evidence_type": "guideline_recommendation",
                "classification_edition": None,
                "topic": "overview",
                "applicable_labels": ["LUAD"],
                "block_types": ["paragraph"],
                "text": text,
                "text_sha256": sha256_hex(text.encode("utf-8")),
                "embed_text_sha256": "0" * 64,
                "char_start": start,
                "char_end": end,
                "token_count_est": 0,
                "token_count_embedder": None,
                "chunker_version": "sectioned",
                "normalizer_version": "norm-1.0.0",
                "flags": {
                    "synthetic": False,
                    "contains_dosage": False,
                    "first_party": False,
                    "undersized": False,
                },
                "dup_index": 1,
            }
        )

    first_end = full_text.index("juliet") - 1
    overlap_start = full_text.index("golf")
    chunk_a = _payload(0, 0, first_end)
    chunk_b = _payload(1, overlap_start, len(full_text))

    quote_cross = " ".join(words[4:9])
    quote_tail = " ".join(words[10:14])
    quote_head = " ".join(words[0:4])
    for quote in (quote_cross, quote_tail, quote_head):
        assert full_text.count(quote) == 1, quote

    entry = SimpleNamespace(
        source_id=source_id,
        status="active",
        first_party=False,
        display_allowed=True,
        licence=SimpleNamespace(permissions=SimpleNamespace(quote_in_repo=True)),
    )
    registry = SimpleNamespace(
        labels=("LUAD", "LUSC"),
        entries=(),
        get=lambda _sid: entry,
    )

    def _node(node_id: str, node_type: str, en: str, vi: str, **over):
        node = {
            "id": node_id,
            "type": node_type,
            "name": {"en": en, "vi": vi},
            "aliases": {"en": [], "vi": []},
        }
        node.update(over)
        return node

    def _edge(edge_id: str, source: str, relation: str, target: str, quote: str):
        return {
            "id": edge_id,
            "source": source,
            "relation": relation,
            "target": target,
            "evidence": [{"source_id": source_id, "quote": quote}],
            "curated_by": "Test Curator",
            "reviewed_by": "Test Curator",
            "reviewed_at": "2026-10-01",
            "status": "active",
        }

    graph = kg_mod.KnowledgeGraphFile.model_validate(
        {
            "kg_schema_version": "1.0",
            "kg_id": "test_mini",
            "kg_label": "Mini mapping graph",
            "ncit_version": "26.08e",
            "vi_review": {
                "status": "STUDENT_REVIEWED",
                "reviewer": "Test Curator",
                "reviewed_at": "2026-10-02",
            },
            "nodes": [
                _node(
                    "subtype:mini_a",
                    "Subtype",
                    "Mini A subtype",
                    "Phân nhóm nhỏ A",
                    task_labels={"tcga_nsclc_luad_lusc": "LUAD"},
                ),
                _node(
                    "subtype:mini_b",
                    "Subtype",
                    "Mini B subtype",
                    "Phân nhóm nhỏ B",
                    task_labels={"tcga_nsclc_luad_lusc": "LUSC"},
                ),
                _node("feature:mini_x", "HistologicFeature", "Mini feature", "Đặc điểm nhỏ"),
                _node("marker:mini_y", "IHCMarker", "Mini marker", "Dấu ấn nhỏ"),
                _node("procedure:mini_z", "DiagnosticProcedure", "Mini procedure", "Thủ thuật nhỏ"),
            ],
            "edges": [
                _edge("e:mini_a.has_feature.mini_x", "subtype:mini_a", "has_feature", "feature:mini_x", quote_cross),
                _edge("e:mini_a.marker_positive.mini_y", "subtype:mini_a", "marker_positive", "marker:mini_y", quote_tail),
                _edge("e:mini_a.confirmed_by.mini_z", "subtype:mini_a", "confirmed_by", "procedure:mini_z", quote_head),
            ],
        }
    )
    result = kg_mod.compile_kg(graph, registry, {source_id: doc}, [chunk_a, chunk_b])
    by_id = {edge.id: edge for edge in result.edges}

    cross = by_id["e:mini_a.has_feature.mini_x"].evidence[0]
    assert cross.chunk_ids == [chunk_a.chunk_id, chunk_b.chunk_id]
    assert cross.chunk_ids_full == [chunk_a.chunk_id]

    tail = by_id["e:mini_a.marker_positive.mini_y"].evidence[0]
    assert tail.chunk_ids == [chunk_b.chunk_id]
    assert tail.chunk_ids_full == [chunk_b.chunk_id]

    head = by_id["e:mini_a.confirmed_by.mini_z"].evidence[0]
    assert head.chunk_ids == [chunk_a.chunk_id]
    assert head.chunk_ids_full == [chunk_a.chunk_id]


def test_kg_json_header_fields(compiled) -> None:
    """Schema, compiler and version header fields of the tracer compile."""
    from wsi_ai.text.normalize import TEXTNORM_VERSION

    result, _docs, _chunks, _registry, graph = compiled
    assert result.schema_version == "kg-compiled/1.0"
    assert result.kg_schema_version == "1.0"
    assert result.kg_compiler_version == "kgc-1.0.0"
    assert result.textnorm_version == TEXTNORM_VERSION
    assert result.kg_id == graph.kg_id
    assert re.fullmatch(r"kg_[0-9a-f]{16}", result.kg_version) is not None
    assert re.fullmatch(r"[0-9a-f]{64}", result.source_yaml_sha256) is not None
