"""Two-level index identity: ``vec_``/``idx_`` golden ids and the Q1 drift guard (KB-05, D-35)."""

from __future__ import annotations

import unicodedata
from dataclasses import fields, replace

from wsi_ai.knowledge.canonical import canonical_json_bytes
from wsi_ai.knowledge.chunking import ChunkerConfig
from wsi_ai.knowledge.embedders import EMBEDDER_SPECS
from wsi_ai.knowledge.identity import (
    IdentitySource,
    RagIndexIdentity,
    RagVectorsIdentity,
    content_fingerprint,
)

FAKE_SPEC = EMBEDDER_SPECS["fake:hash-v1"]

SOURCES = [
    IdentitySource(
        "synthetic_html_guideline_a", "aa" * 32, "rules-fp-1", "Guideline A", "en", "11" * 32
    ),
    IdentitySource(
        "synthetic_jats_review_b", "bb" * 32, "rules-fp-1", "Review B", "en", "22" * 32
    ),
]

VECTORS_ID_GOLDEN = "vec_729b0854a7d9c580"
INDEX_ID_GOLDEN = "idx_b8ba4b9520a31926"


def _vectors() -> RagVectorsIdentity:
    return RagVectorsIdentity.build(
        corpus_id="synthetic_kb",
        sources=SOURCES,
        chunker_config=ChunkerConfig(),
        embedder=FAKE_SPEC,
    )


def test_vectors_id_golden() -> None:
    assert _vectors().vectors_id() == VECTORS_ID_GOLDEN


def test_index_id_golden() -> None:
    vectors = _vectors()
    index = RagIndexIdentity.build(
        vectors_id=vectors.vectors_id(),
        sources_json_bytes=canonical_json_bytes({"corpus_id": "synthetic_kb", "sources": {}}),
        kg_version="kg_" + "0" * 16,
        kg_schema_version="1.0",
        kg_compiler_version="kgc-1.0.0",
        embedder=FAKE_SPEC,
    )
    assert index.index_id() == INDEX_ID_GOLDEN


def test_full_text_sha_changes_vectors_id() -> None:
    """The Q1 guard: a new parse (same raw sha, new full_text_sha256) → new vec_ and idx_."""
    drifted = [
        IdentitySource(
            "synthetic_html_guideline_a", "aa" * 32, "rules-fp-1", "Guideline A", "en", "99" * 32
        ),
        SOURCES[1],
    ]
    base_vectors = _vectors()
    drifted_vectors = RagVectorsIdentity.build(
        corpus_id="synthetic_kb",
        sources=drifted,
        chunker_config=ChunkerConfig(),
        embedder=FAKE_SPEC,
    )
    assert drifted_vectors.vectors_id() != base_vectors.vectors_id()
    snapshot = canonical_json_bytes({"corpus_id": "synthetic_kb", "sources": {}})
    base_index = RagIndexIdentity.build(
        vectors_id=base_vectors.vectors_id(),
        sources_json_bytes=snapshot,
        kg_version="kg_" + "0" * 16,
        kg_schema_version="1.0",
        kg_compiler_version="kgc-1.0.0",
        embedder=FAKE_SPEC,
    )
    drifted_index = RagIndexIdentity.build(
        vectors_id=drifted_vectors.vectors_id(),
        sources_json_bytes=snapshot,
        kg_version="kg_" + "0" * 16,
        kg_schema_version="1.0",
        kg_compiler_version="kgc-1.0.0",
        embedder=FAKE_SPEC,
    )
    assert drifted_index.index_id() != base_index.index_id()


def test_identity_fields_pinned() -> None:
    """The dataclass field tuples equal the D-35 lists (+ full_text in the fingerprint input)."""
    assert tuple(f.name for f in fields(RagVectorsIdentity)) == (
        "corpus_id",
        "content_fingerprint",
        "normalizer_version",
        "textnorm_version",
        "screening_version",
        "chunker_id",
        "chunker_version",
        "chunker_config_fingerprint",
        "embedder_provider",
        "embedder_model",
        "embedder_digest",
        "embedder_dim",
        "embedder_document_template",
        "distance",
        "normalization",
        "vectors_algorithm",
        "vectors_algorithm_version",
    )
    assert tuple(f.name for f in fields(RagIndexIdentity)) == (
        "vectors_id",
        "payload_fingerprint",
        "kg_version",
        "kg_schema_version",
        "kg_compiler_version",
        "payload_schema_version",
        "embedder_query_template",
        "index_algorithm",
        "index_algorithm_version",
    )
    assert IdentitySource._fields == (
        "source_id",
        "source_sha256",
        "rules_fingerprint",
        "title",
        "language",
        "full_text_sha256",
    )
    vectors = _vectors()
    assert vectors.distance == "cosine"
    assert vectors.normalization == "l2"
    assert vectors.vectors_algorithm == "rag_vectors"
    assert vectors.vectors_algorithm_version == "1.0.0"
    assert vectors.screening_version == "dose-1.0.0+inj-1.0.0"
    assert content_fingerprint(SOURCES) == vectors.content_fingerprint


def _index_id(
    vectors_id: str,
    *,
    kg_version: str = "kg_" + "0" * 16,
    sources_json: bytes | None = None,
    embedder=FAKE_SPEC,
) -> str:
    if sources_json is None:
        sources_json = canonical_json_bytes({"corpus_id": "synthetic_kb", "sources": {}})
    return RagIndexIdentity.build(
        vectors_id=vectors_id,
        sources_json_bytes=sources_json,
        kg_version=kg_version,
        kg_schema_version="1.0",
        kg_compiler_version="kgc-1.0.0",
        embedder=embedder,
    ).index_id()


def test_kg_change_new_index_same_vectors() -> None:
    """SC-3: a KG-only change gives a new idx_ with the same vec_."""
    vectors = _vectors()
    assert _index_id(vectors.vectors_id(), kg_version="kg_" + "1" * 16) != _index_id(
        vectors.vectors_id()
    )


def test_metadata_change_same_vectors() -> None:
    """An attribution credit_line edit changes sources.json → new idx_, same vec_."""
    vectors = _vectors()
    before = canonical_json_bytes(
        {"corpus_id": "synthetic_kb", "sources": {"a": {"credit_line": "CC BY 4.0"}}}
    )
    after = canonical_json_bytes(
        {"corpus_id": "synthetic_kb", "sources": {"a": {"credit_line": "CC BY 4.0, adapted"}}}
    )
    assert _index_id(vectors.vectors_id(), sources_json=before) != _index_id(
        vectors.vectors_id(), sources_json=after
    )


def test_query_template_change_same_vectors_new_index() -> None:
    """A query-template change feeds only the index level: same vec_, new idx_."""
    vectors = _vectors()
    other = replace(FAKE_SPEC, query_template="Q: {query}")
    rebuilt = RagVectorsIdentity.build(
        corpus_id="synthetic_kb",
        sources=SOURCES,
        chunker_config=ChunkerConfig(),
        embedder=other,
    )
    assert rebuilt.vectors_id() == vectors.vectors_id()
    assert _index_id(vectors.vectors_id(), embedder=other) != _index_id(vectors.vectors_id())


def test_document_template_change_new_vectors() -> None:
    """A document-template change feeds the vectors level: new vec_ (and idx_)."""
    vectors = _vectors()
    other = replace(FAKE_SPEC, document_template="{title}\n\n{text}")
    rebuilt = RagVectorsIdentity.build(
        corpus_id="synthetic_kb",
        sources=SOURCES,
        chunker_config=ChunkerConfig(),
        embedder=other,
    )
    assert rebuilt.vectors_id() != vectors.vectors_id()
    assert _index_id(rebuilt.vectors_id()) != _index_id(vectors.vectors_id())


def test_runtime_fields_not_in_identity() -> None:
    """ADR-19: device, batch size, Ollama version, durations are never identity fields."""
    runtime_names = {"device", "batch_size", "ollama_version", "build_seconds", "created_at"}
    assert runtime_names.isdisjoint(f.name for f in fields(RagVectorsIdentity))
    assert runtime_names.isdisjoint(f.name for f in fields(RagIndexIdentity))


def test_identity_canonical_utf8() -> None:
    """A VI title hashes identically from NFC input on two runs; stripped differs; UTF-8, never \\u."""
    title_nfc = unicodedata.normalize("NFC", "hóa mô miễn dịch")
    assert title_nfc == "hóa mô miễn dịch"
    first = content_fingerprint(
        [IdentitySource("s", "aa" * 32, "rules-fp-1", title_nfc, "vi", "11" * 32)]
    )
    second = content_fingerprint(
        [IdentitySource("s", "aa" * 32, "rules-fp-1", title_nfc, "vi", "11" * 32)]
    )
    assert first == second
    stripped = content_fingerprint(
        [IdentitySource("s", "aa" * 32, "rules-fp-1", "hoa mo mien dich", "vi", "11" * 32)]
    )
    assert stripped != first
    raw = canonical_json_bytes({"title": title_nfc})
    assert title_nfc.encode("utf-8") in raw
    assert b"\\u" not in raw
