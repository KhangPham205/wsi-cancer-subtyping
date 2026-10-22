"""Two-level RAG index identity: ``vec_`` for embeddings, ``idx_`` for the index (KB-05, D-35).

``RagVectorsIdentity`` hashes everything that determines the embedding values:
the corpus sources (via :func:`content_fingerprint`), the normaliser and text
versions, the screening (dosage + quarantine) rules, the chunker id/version and
config, and the embedder provider/model/digest/dim/document template.  Any
change produces a different ``vec_`` so vectors are never reused across
incompatible chunk text or embedders.

``RagIndexIdentity`` adds everything else that determines the published index:
the ``vec_`` it was built from, the payload fingerprint (the canonical
``sources.json`` bytes, which covers ``corpus_version``, labels and every
snapshot field), the KG version and compiler, the payload schema and the
embedder query template.  A KG-only, attribution-only or query-template change
therefore gives a new ``idx_`` with the same ``vec_`` (SC-3).

Runtime details (device, batch size, Ollama version, durations) are recorded in
the manifest but are kept out of both identities (ADR-19): rebuilding the same
inputs on another machine yields the same ``vec_``/``idx_``.

Q1 amendment (11-01 row ``q1-fulltext``): :func:`content_fingerprint` includes
each source's ``full_text_sha256``, so the same ``idx_`` implies the same
normalised text (never a stale parse under a reused id).

stdlib plus the Phase 11 foundation only.  This module is NOT API-safe: it
imports :mod:`wsi_ai.knowledge.embedders` (httpx, numpy) for
:class:`EmbedderSpec`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any, NamedTuple

from wsi_ai.knowledge.canonical import canonical_json_bytes, sha256_hex
from wsi_ai.knowledge.chunking import CHUNKER_ID, CHUNKER_VERSION, ChunkerConfig
from wsi_ai.knowledge.dosage import DOSAGE_RULES_VERSION
from wsi_ai.knowledge.embedders import EmbedderSpec
from wsi_ai.knowledge.normalizers.model import NORMALIZER_VERSION
from wsi_ai.knowledge.payload import PAYLOAD_SCHEMA
from wsi_ai.knowledge.quarantine import QUARANTINE_RULES_VERSION
from wsi_ai.text.normalize import TEXTNORM_VERSION

#: The vectors-level algorithm tag stored on every vectors identity (D-35).
VECTORS_ALGORITHM = "rag_vectors"
#: Version of the vectors-level algorithm.
VECTORS_ALGORITHM_VERSION = "1.0.0"
#: The index-level algorithm tag stored on every index identity (D-35).
INDEX_ALGORITHM = "rag_index"
#: Version of the index-level algorithm.
INDEX_ALGORITHM_VERSION = "1.0.0"
#: Distance baked into every vectors identity (only cosine is supported).
VECTORS_DISTANCE = "cosine"
#: Normalisation baked into every vectors identity (rows are L2-normalised).
VECTORS_NORMALIZATION = "l2"


class IdentitySource(NamedTuple):
    """One included source as seen by the vectors identity (D-35, Q1 amendment)."""

    source_id: str
    source_sha256: str
    rules_fingerprint: str
    title: str
    language: str
    #: sha256 of the normalised ``full_text`` (Q1: ``q1-fulltext``).
    full_text_sha256: str


def content_fingerprint(sources: Sequence[IdentitySource]) -> str:
    """sha256 over the canonical JSON of the sorted source rows (D-35, Q1).

    Each row is ``[source_id, source_sha256, rules_fingerprint, title,
    language, full_text_sha256]``; rows are sorted so input order never
    changes the fingerprint.  Text is hashed as UTF-8, never ``\\\\u``-escaped
    (:func:`wsi_ai.knowledge.canonical.canonical_json_bytes`).
    """
    rows = sorted(
        [
            [
                source.source_id,
                source.source_sha256,
                source.rules_fingerprint,
                source.title,
                source.language,
                source.full_text_sha256,
            ]
            for source in sources
        ]
    )
    return sha256_hex(canonical_json_bytes(rows))


def payload_fingerprint(sources_json_bytes: bytes) -> str:
    """sha256 of the canonical ``sources.json`` bytes (D-35).

    Covers ``corpus_version``, labels and every snapshot field, so an
    attribution-only edit changes the index id without touching the vectors.
    """
    return sha256_hex(sources_json_bytes)


@dataclass(frozen=True)
class RagVectorsIdentity:
    """Everything that determines the embedding values (D-35)."""

    corpus_id: str
    content_fingerprint: str
    normalizer_version: str
    textnorm_version: str
    screening_version: str
    chunker_id: str
    chunker_version: str
    chunker_config_fingerprint: str
    embedder_provider: str
    embedder_model: str
    embedder_digest: str
    embedder_dim: int
    embedder_document_template: str
    distance: str = VECTORS_DISTANCE
    normalization: str = VECTORS_NORMALIZATION
    vectors_algorithm: str = VECTORS_ALGORITHM
    vectors_algorithm_version: str = VECTORS_ALGORITHM_VERSION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def vectors_id(self) -> str:
        """``vec_`` + sha256(canonical JSON of this identity)[:16]."""
        return "vec_" + sha256_hex(canonical_json_bytes(self.to_dict()))[:16]

    @classmethod
    def build(
        cls,
        *,
        corpus_id: str,
        sources: Sequence[IdentitySource],
        chunker_config: ChunkerConfig,
        embedder: EmbedderSpec,
        normalizer_version: str = NORMALIZER_VERSION,
        textnorm_version: str = TEXTNORM_VERSION,
        screening_version: str = f"{DOSAGE_RULES_VERSION}+{QUARANTINE_RULES_VERSION}",
    ) -> RagVectorsIdentity:
        """Build the vectors identity from the version constants (D-35).

        *sources* are the included sources; *chunker_config* contributes its
        fingerprint; *embedder* contributes provider, model, digest, dim and
        the document template (the query template belongs to the index level).
        """
        return cls(
            corpus_id=corpus_id,
            content_fingerprint=content_fingerprint(sources),
            normalizer_version=normalizer_version,
            textnorm_version=textnorm_version,
            screening_version=screening_version,
            chunker_id=CHUNKER_ID,
            chunker_version=CHUNKER_VERSION,
            chunker_config_fingerprint=chunker_config.config_fingerprint(),
            embedder_provider=embedder.provider,
            embedder_model=embedder.model,
            embedder_digest=embedder.digest,
            embedder_dim=embedder.dim,
            embedder_document_template=embedder.document_template,
        )


@dataclass(frozen=True)
class RagIndexIdentity:
    """Everything else that determines the published index (D-35)."""

    vectors_id: str
    payload_fingerprint: str
    kg_version: str
    kg_schema_version: str
    kg_compiler_version: str
    payload_schema_version: str
    embedder_query_template: str
    index_algorithm: str = INDEX_ALGORITHM
    index_algorithm_version: str = INDEX_ALGORITHM_VERSION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def index_id(self) -> str:
        """``idx_`` + sha256(canonical JSON of this identity)[:16]."""
        return "idx_" + sha256_hex(canonical_json_bytes(self.to_dict()))[:16]

    @classmethod
    def build(
        cls,
        *,
        vectors_id: str,
        sources_json_bytes: bytes,
        kg_version: str,
        kg_schema_version: str,
        kg_compiler_version: str,
        embedder: EmbedderSpec,
        payload_schema_version: str = PAYLOAD_SCHEMA,
    ) -> RagIndexIdentity:
        """Build the index identity (D-35).

        *sources_json_bytes* are the canonical ``sources.json`` bytes;
        *embedder* contributes only the query template (the document template
        already feeds the vectors level).
        """
        return cls(
            vectors_id=vectors_id,
            payload_fingerprint=payload_fingerprint(sources_json_bytes),
            kg_version=kg_version,
            kg_schema_version=kg_schema_version,
            kg_compiler_version=kg_compiler_version,
            payload_schema_version=payload_schema_version,
            embedder_query_template=embedder.query_template,
        )
