"""The D-32 KG compile step (KG-01).

Task 1 tracer: the fixture KG compiles on the prepared synthetic corpus with
resolution rate 1.0, overlapping spans map to ``chunk_ids``/``chunk_ids_full``
and the header carries the compiler versions.  Task 2 adds the retired,
proposed, alias, version-identity and re-verification cases; Task 3 the CLI.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

AI_ROOT = Path(__file__).resolve().parents[1]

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


# --------------------------------------------------------------------------- Task 2


def test_retired_edges_kept_without_evidence(compiled) -> None:
    """Retired edges compile with their status and empty evidence chunk ids."""
    result, _docs, _chunks, _registry, _graph = compiled
    retired = [edge for edge in result.edges if edge.status == "retired"]
    assert len(retired) == 1
    edge = retired[0]
    assert edge.id == "e:synthetic_squamous.marker_positive.synthetic_ttf1"
    assert edge.evidence == []
    assert edge.evidence_chunk_ids == []
    assert result.counts.edges_retired == 1
    assert result.counts.edges_active == 12


def test_proposed_edges_never_compiled(compiled) -> None:
    """Proposed edges are absent from kg.json; the warning counts them."""
    result, _docs, _chunks, _registry, graph = compiled
    assert len(graph.edges) == 14
    assert {edge.status for edge in graph.edges} == {"active", "retired", "proposed"}
    assert all(edge.status != "proposed" for edge in result.edges)
    assert "kg_unreviewed_edges:1" in result.warnings
    assert result.counts.edges_active + result.counts.edges_retired == len(result.edges)


def test_alias_index_one_node_per_key(compiled) -> None:
    """Every alias key resolves to exactly one node with a shaped entry."""
    result, _docs, _chunks, _registry, _graph = compiled
    node_ids = {node.id for node in result.nodes}
    assert result.alias_index, "alias index must not be empty"
    for key in sorted(result.alias_index):
        entry = result.alias_index[key]
        assert entry.node_id in node_ids, key
        assert entry.langs == sorted(entry.langs) and entry.langs
        assert set(entry.langs) <= {"en", "vi"}, key
        assert entry.kind in ("exact", "stripped"), key
    owners = [entry.node_id for entry in result.alias_index.values()]
    assert len(set(owners)) == len(result.nodes)


def test_alias_keys_in_kg_json_equal_alias_key(compiled) -> None:
    """Stored per-node keys equal a fresh ``alias_keys`` computation."""
    from wsi_ai.knowledge.kg import Node, node_alias_keys
    from wsi_ai.text.normalize import alias_key

    result, _docs, _chunks, _registry, _graph = compiled
    for node in result.nodes:
        fresh = node_alias_keys(
            Node.model_validate(
                {k: v for k, v in node.model_dump().items() if k != "alias_keys"}
            )
        )
        assert node.alias_keys.en == fresh["en"], node.id
        assert node.alias_keys.vi == fresh["vi"], node.id
        assert node.alias_keys.vi_stripped == fresh["vi_stripped"], node.id
    assert alias_key("TTF-1") == "ttf1"
    assert alias_key("mẫu hoá tuyến") == alias_key("mẫu hóa tuyến")


def _fixture_dict() -> dict:
    return yaml.safe_load(FIXTURE_KG.read_text(encoding="utf-8"))


def test_kg_version_ignores_yaml_formatting() -> None:
    """Comments, key order and indentation keep the version; content changes it."""
    from wsi_ai.knowledge import kg as kg_mod

    first = kg_mod.load_kg_file(FIXTURE_KG)
    assert kg_mod.compute_kg_version(first) == kg_mod.compute_kg_version(first)

    data = _fixture_dict()
    reordered = {"edges": data["edges"], "nodes": data["nodes"]}
    reordered.update({k: v for k, v in data.items() if k not in ("edges", "nodes")})
    reformatted = "# a curator comment\n" + yaml.safe_dump(
        reordered, sort_keys=True, allow_unicode=True, indent=4
    )
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "reformatted.kg.yaml"
        path.write_text(reformatted, encoding="utf-8")
        second = kg_mod.load_kg_file(path)
    assert kg_mod.compute_kg_version(second) == kg_mod.compute_kg_version(first)

    changed = _fixture_dict()
    changed["edges"][0]["qualifier"] = {"en": "a synthetic qualifier"}
    qualified = kg_mod.KnowledgeGraphFile.model_validate(changed)
    assert kg_mod.compute_kg_version(qualified) != kg_mod.compute_kg_version(first)


def test_compile_byte_identical_twice(compiled) -> None:
    """Two compiles of the same inputs give byte-identical kg.json bytes."""
    from wsi_ai.knowledge import kg as kg_mod

    result, docs, chunks, registry, graph = compiled
    again = kg_mod.compile_kg(graph, registry, docs, chunks)
    assert kg_mod.compiled_kg_bytes(again) == kg_mod.compiled_kg_bytes(result)


def _subprocess_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    env["PYTHONPATH"] = str(AI_ROOT) + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
    )
    return env


_COMPILE_PROBE = (
    "import hashlib, tempfile;"
    "from pathlib import Path;"
    "from wsi_ai.knowledge import kg as kg_mod;"
    "from wsi_ai.knowledge.normalizers import run as normalize_run;"
    "from wsi_ai.knowledge.registry import load_registry;"
    "from wsi_ai.knowledge.testing.synthetic import prepare_synthetic_knowledge;"
    "from tests.test_knowledge_kg_compile import _compile_inputs, FIXTURE_KG;"
    "tmp = Path(tempfile.mkdtemp());"
    "prepared = prepare_synthetic_knowledge(tmp / 'kb');"
    "registry = load_registry(prepared.knowledge_dir, allow_fixtures=True);"
    "normalize_run.normalize_all_active(registry, raw_dirs=[prepared.raw_root],"
    " normalized_dir=prepared.knowledge_data_dir / 'normalized');"
    "docs, chunks = _compile_inputs(prepared, registry);"
    "graph = kg_mod.load_kg_file(FIXTURE_KG);"
    "print(hashlib.sha256(kg_mod.compiled_kg_bytes("
    "kg_mod.compile_kg(graph, registry, docs, chunks))).hexdigest())"
)


def test_compile_identical_across_processes(tmp_path: Path) -> None:
    """Three fresh processes hash to one sha256 (canonical ordering)."""
    digests = set()
    for _ in range(3):
        proc = subprocess.run(
            [sys.executable, "-c", _COMPILE_PROBE],
            cwd=AI_ROOT,
            env=_subprocess_env(),
            capture_output=True,
            text=True,
            timeout=300,
        )
        assert proc.returncode == 0, proc.stderr[-2000:]
        digests.add(proc.stdout.strip())
    assert len(digests) == 1


def _mini_registry():
    entry = SimpleNamespace(
        source_id="test_mini",
        status="active",
        first_party=False,
        display_allowed=True,
        licence=SimpleNamespace(permissions=SimpleNamespace(quote_in_repo=True)),
    )
    return SimpleNamespace(labels=("LUAD", "LUSC"), entries=(), get=lambda _sid: entry)


def _mini_doc(text: str):
    from wsi_ai.knowledge.canonical import sha256_hex
    from wsi_ai.knowledge.normalizers.model import NormalizedDoc
    from wsi_ai.text.normalize import TEXTNORM_VERSION

    return NormalizedDoc.model_validate(
        {
            "source_id": "test_mini",
            "source_version": "2026-01-01",
            "source_sha256": "0" * 64,
            "doc_id": "doc_" + "0" * 16,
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
                    "text": text,
                    "char_start": 0,
                    "char_end": len(text),
                    "topic": "overview",
                    "applicable_labels": ["LUAD"],
                }
            ],
            "full_text": text,
            "full_text_sha256": sha256_hex(text.encode("utf-8")),
            "headings": [],
            "stats": {},
        }
    )


def _mini_graph(quote: str):
    from wsi_ai.knowledge import kg as kg_mod

    def _node(node_id: str, node_type: str, en: str, vi: str, **over):
        node = {
            "id": node_id,
            "type": node_type,
            "name": {"en": en, "vi": vi},
            "aliases": {"en": [], "vi": []},
        }
        node.update(over)
        return node

    return kg_mod.KnowledgeGraphFile.model_validate(
        {
            "kg_schema_version": "1.0",
            "kg_id": "test_mini",
            "kg_label": "Mini failure graph",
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
            ],
            "edges": [
                {
                    "id": "e:mini_a.has_feature.mini_x",
                    "source": "subtype:mini_a",
                    "relation": "has_feature",
                    "target": "feature:mini_x",
                    "evidence": [{"source_id": "test_mini", "quote": quote}],
                    "curated_by": "Test Curator",
                    "reviewed_by": "Test Curator",
                    "reviewed_at": "2026-10-01",
                    "status": "active",
                }
            ],
        }
    )


def _mini_chunks(doc, prefix_end: int):
    from wsi_ai.knowledge.canonical import sha256_hex
    from wsi_ai.knowledge.ids import compute_chunk_id
    from wsi_ai.knowledge.payload import ChunkPayload

    def _payload(ordinal: int, start: int, end: int) -> ChunkPayload:
        text = doc.full_text[start:end]
        return ChunkPayload.model_validate(
            {
                "chunk_id": compute_chunk_id("test_mini", ["Overview"], text),
                "chunk_ordinal": ordinal,
                "doc_id": doc.doc_id,
                "source_id": "test_mini",
                "source_version": "2026-01-01",
                "source_sha256": "0" * 64,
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

    return [_payload(0, 0, prefix_end), _payload(1, prefix_end, len(doc.full_text))]


def test_compile_unresolved_and_ambiguous_fail() -> None:
    """Missing quotes fail unresolved, doubled quotes fail ambiguous (exit 3)."""
    import pytest

    from wsi_ai.knowledge import kg as kg_mod
    from wsi_ai.knowledge.errors import KgValidationError, exit_code_for
    from wsi_ai.knowledge.quotes import QuoteAmbiguousError, QuoteUnresolvedError

    registry = _mini_registry()
    present = "Alpha bravo charlie delta echo foxtrot."
    doc = _mini_doc(f"{present} Golf hotel india juliet kilo.")
    chunks = _mini_chunks(doc, len(present) + 1)

    missing = "Quasar xenon violet ultraviolet tango sierra."
    with pytest.raises(QuoteUnresolvedError) as exc_info:
        kg_mod.compile_kg(_mini_graph(missing), registry, {"test_mini": doc}, chunks)
    assert isinstance(exc_info.value, KgValidationError)
    assert exit_code_for(exc_info.value) == 3
    assert {issue.code for issue in exc_info.value.issues} == {"unresolved_evidence"}

    doubled = _mini_doc(f"{present} {present}")
    with pytest.raises(QuoteAmbiguousError) as exc_info:
        kg_mod.compile_kg(
            _mini_graph(present), registry, {"test_mini": doubled}, chunks
        )
    assert isinstance(exc_info.value, KgValidationError)
    assert exit_code_for(exc_info.value) == 3
    assert {issue.code for issue in exc_info.value.issues} == {"ambiguous_evidence"}


def test_span_without_chunk_fails() -> None:
    """A resolved span overlapping no chunk fails with unresolved evidence."""
    import pytest

    from wsi_ai.knowledge import kg as kg_mod
    from wsi_ai.knowledge.quotes import QuoteUnresolvedError

    registry = _mini_registry()
    quote = "Alpha bravo charlie delta echo foxtrot."
    doc = _mini_doc(f"{quote} Golf hotel india juliet kilo.")
    with pytest.raises(QuoteUnresolvedError) as exc_info:
        kg_mod.compile_kg(_mini_graph(quote), registry, {"test_mini": doc}, [])
    assert {issue.code for issue in exc_info.value.issues} == {"unresolved_evidence"}


def test_validate_compiled_kg_detects_missing_chunk_and_collision(compiled) -> None:
    """Open-time re-checks: dangling chunk ids and injected alias collisions."""
    from wsi_ai.knowledge import kg as kg_mod

    result, _docs, chunks, _registry, _graph = compiled
    known = {chunk.chunk_id for chunk in chunks}
    assert kg_mod.validate_compiled_kg(result, known) == []

    dropped = set(known)
    referenced = {
        chunk_id
        for edge in result.edges
        for item in edge.evidence
        for chunk_id in item.chunk_ids
    }
    assert referenced, "fixture evidence must reference chunks"
    dropped.remove(next(iter(sorted(referenced))))
    issues = kg_mod.validate_compiled_kg(result, dropped)
    assert {issue.code for issue in issues} == {"unresolved_evidence"}

    tampered = kg_mod.CompiledKG.model_validate(
        json.loads(kg_mod.compiled_kg_bytes(result).decode("utf-8"))
    )
    ttf1 = next(node for node in tampered.nodes if node.id == "marker:synthetic_ttf1")
    other = next(node for node in tampered.nodes if node.id == "test:synthetic_egfr")
    other.aliases.en.append("TTF-1")
    assert ttf1.id != other.id
    collided = kg_mod.validate_compiled_kg(tampered, known)
    assert "alias_collision" in {issue.code for issue in collided}

    misversioned = tampered.model_copy(update={"kg_version": "bogus"})
    assert "kg_version_mismatch" in {
        issue.code for issue in kg_mod.validate_compiled_kg(misversioned, known)
    }
