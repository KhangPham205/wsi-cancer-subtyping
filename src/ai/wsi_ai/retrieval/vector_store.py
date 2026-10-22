"""Deterministic vector search: protocol, Qdrant store and numpy double (D-22).

Every vector search in 12-05..12-07 hydrates through :class:`VectorStore`.
:class:`QdrantMemoryStore` is the production implementation: it creates
``QdrantClient(location=":memory:")`` with a ``COSINE`` collection sized to
the embedding dim, loads points with ``upload_points`` (batch 256) and
searches with ``query_points`` (``with_payload=True``) plus ``MatchAny``
filters on ``source_id`` / ``applicable_labels`` / ``topic``.  Those are the
only two write/query calls used — the shapes measured in SPK-02
(``experiments/benchmarks/qdrant_memory.json``).

:class:`NumpyVectorStore` is the exact brute-force double used by the parity
tests only; production modules never import it (an import-guard test pins
that).

Determinism rule (D-22): each search requests ``limit + overfetch`` hits,
rounds scores to 6 dp, sorts by ``(-score, chunk_id)`` and cuts to ``limit``,
so tie-heavy inputs order deterministically and content hashes stay stable.

``qdrant_client`` is imported only inside :meth:`QdrantMemoryStore.__init__`
(D-02): importing this module leaves it out of ``sys.modules``.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

import numpy as np

from wsi_ai.retrieval.canonical import round_score_6dp

__all__ = [
    "POINT_NS",
    "FILTER_KEYS",
    "UPLOAD_BATCH_SIZE",
    "SearchFilter",
    "VectorHit",
    "VectorStore",
    "QdrantMemoryStore",
    "NumpyVectorStore",
    "point_id_for_chunk",
]

#: Point-ID namespace (D-22): ``uuid5(NAMESPACE_URL, "https://…/chunk-point/1")``.
POINT_NS = uuid.uuid5(uuid.NAMESPACE_URL, "https://wsi-cancer-subtyping.local/rag/chunk-point/1")

#: Payload keys every point carries and the only filterable keys (T-12-09).
FILTER_KEYS = ("source_id", "applicable_labels", "topic")

#: Upload batch size measured in SPK-02 (``qdrant_memory.json``).
UPLOAD_BATCH_SIZE = 256


def point_id_for_chunk(chunk_id: str) -> str:
    """Deterministic point id: ``str(uuid5(POINT_NS, chunk_id))`` (D-22)."""
    return str(uuid.uuid5(POINT_NS, chunk_id))


@dataclass(frozen=True)
class SearchFilter:
    """Conjunctive filter over the three filterable payload keys (D-22).

    Each non-empty field becomes one ``MatchAny`` condition; unset/empty
    fields impose no constraint.  ``labels`` maps to the payload key
    ``applicable_labels`` and matches when either list shares a value.
    """

    source_ids: tuple[str, ...] | None = None
    labels: tuple[str, ...] | None = None
    topics: tuple[str, ...] | None = None

    def is_empty(self) -> bool:
        """True when no constraint is set (no ``query_filter`` is sent)."""
        return not self.source_ids and not self.labels and not self.topics


@dataclass(frozen=True)
class VectorHit:
    """One ranked hit: the chunk id, the 6-dp cosine score and its payload."""

    chunk_id: str
    score: float
    payload: Mapping[str, Any] = field(default_factory=dict)


def _normalize_payload(payload: Mapping[str, Any], chunk_id: str) -> dict[str, Any]:
    """Copy *payload* with all three filtered keys set (T-12-09).

    Missing keys get neutral defaults so sparse payloads filter identically
    in both stores: ``source_id``/``topic`` default to ``""`` and
    ``applicable_labels`` to ``[]``.  ``chunk_id`` is always (over)written —
    the point id is a uuid, so the payload is the way back.
    """
    data = dict(payload)
    data["chunk_id"] = chunk_id
    source_id = data.get("source_id", "")
    data["source_id"] = "" if source_id is None else str(source_id)
    labels = data.get("applicable_labels", [])
    if labels is None:
        labels = []
    elif isinstance(labels, str):
        labels = [labels]
    data["applicable_labels"] = [str(value) for value in labels]
    topic = data.get("topic", "")
    data["topic"] = "" if topic is None else str(topic)
    return data


def _payload_matches(payload: Mapping[str, Any], search_filter: SearchFilter | None) -> bool:
    """Python mirror of the Qdrant ``Filter(must=[MatchAny…])`` semantics."""
    if search_filter is None or search_filter.is_empty():
        return True
    if search_filter.source_ids and payload.get("source_id") not in search_filter.source_ids:
        return False
    if search_filter.labels and not set(payload.get("applicable_labels", ())) & set(search_filter.labels):
        return False
    if search_filter.topics and payload.get("topic") not in search_filter.topics:
        return False
    return True


def _order_and_cut(scored: list[tuple[str, float]], limit: int) -> list[tuple[str, float]]:
    """Round to 6 dp, sort by ``(-score, chunk_id)`` and cut to *limit* (D-22)."""
    rounded = [(chunk_id, round_score_6dp(score)) for chunk_id, score in scored]
    rounded.sort(key=lambda item: (-item[1], item[0]))
    return rounded[:limit]


@runtime_checkable
class VectorStore(Protocol):
    """The vector-search surface 12-05..12-07 hydrate through (D-22)."""

    def upsert_many(
        self,
        chunk_ids: Sequence[str],
        vectors: np.ndarray,
        payloads: Sequence[Mapping[str, Any]],
    ) -> None:
        """Load (or overwrite) one point per chunk id."""
        ...

    def search(
        self,
        query: np.ndarray | Sequence[float],
        *,
        limit: int,
        overfetch: int = 0,
        search_filter: SearchFilter | None = None,
    ) -> list[VectorHit]:
        """Top-*limit* hits over ``limit + overfetch`` candidates (D-22)."""
        ...

    def count(self) -> int:
        """Number of stored points."""
        ...

    def close(self) -> None:
        """Release client resources; searching afterwards raises."""
        ...


class QdrantMemoryStore:
    """In-memory Qdrant vector store (D-22).

    The only ``qdrant_client`` import in the phase lives in ``__init__``
    (D-02); the model references are kept on the instance so no method
    imports anything.
    """

    def __init__(self, collection_name: str, dim: int) -> None:
        from qdrant_client import QdrantClient  # noqa: PLC0415 — D-02: inside __init__ only
        from qdrant_client import models  # noqa: PLC0415 — D-02: inside __init__ only

        if dim < 1:
            raise ValueError("dim must be positive.")
        self._collection_name = collection_name
        self._dim = dim
        self._models = models
        self._client = QdrantClient(location=":memory:")
        self._client.create_collection(
            collection_name=collection_name,
            vectors_config=models.VectorParams(size=dim, distance=models.Distance.COSINE),
        )
        self._chunk_ids: set[str] = set()
        self._closed = False

    @property
    def collection_name(self) -> str:
        """The collection this store reads and writes."""
        return self._collection_name

    @property
    def dim(self) -> int:
        """The embedding dimension the collection was sized to."""
        return self._dim

    def _require_open(self) -> None:
        if self._closed:
            raise RuntimeError("QdrantMemoryStore is closed.")

    def upsert_many(
        self,
        chunk_ids: Sequence[str],
        vectors: np.ndarray,
        payloads: Sequence[Mapping[str, Any]],
    ) -> None:
        """Load points with ``upload_points(batch_size=256)`` (D-22)."""
        self._require_open()
        ids = list(chunk_ids)
        matrix = np.asarray(vectors, dtype=np.float32)
        payload_list = list(payloads)
        if not (len(ids) == matrix.shape[0] == len(payload_list)):
            raise ValueError("chunk_ids, vectors and payloads must have equal length.")
        if matrix.ndim != 2 or matrix.shape[1] != self._dim:
            raise ValueError(f"vectors must be [n, {self._dim}].")
        models = self._models
        points = [
            models.PointStruct(
                id=point_id_for_chunk(chunk_id),
                vector=matrix[index].tolist(),
                payload=_normalize_payload(payload_list[index], chunk_id),
            )
            for index, chunk_id in enumerate(ids)
        ]
        self._client.upload_points(
            collection_name=self._collection_name, points=points, batch_size=UPLOAD_BATCH_SIZE
        )
        self._chunk_ids.update(ids)

    def _query_filter(self, search_filter: SearchFilter | None) -> Any | None:
        if search_filter is None or search_filter.is_empty():
            return None
        models = self._models
        must = []
        if search_filter.source_ids:
            must.append(
                models.FieldCondition(
                    key="source_id", match=models.MatchAny(any=list(search_filter.source_ids))
                )
            )
        if search_filter.labels:
            must.append(
                models.FieldCondition(
                    key="applicable_labels",
                    match=models.MatchAny(any=list(search_filter.labels)),
                )
            )
        if search_filter.topics:
            must.append(
                models.FieldCondition(
                    key="topic", match=models.MatchAny(any=list(search_filter.topics))
                )
            )
        return models.Filter(must=must)

    def search(
        self,
        query: np.ndarray | Sequence[float],
        *,
        limit: int,
        overfetch: int = 0,
        search_filter: SearchFilter | None = None,
    ) -> list[VectorHit]:
        """Search via ``query_points`` with ``MatchAny`` filters (D-22)."""
        self._require_open()
        if limit < 0 or overfetch < 0:
            raise ValueError("limit and overfetch must be non-negative.")
        if limit == 0:
            return []
        vector = np.asarray(query, dtype=np.float32).ravel()
        if vector.shape != (self._dim,):
            raise ValueError(f"query must have dim {self._dim}.")
        response = self._client.query_points(
            collection_name=self._collection_name,
            query=vector.tolist(),
            query_filter=self._query_filter(search_filter),
            limit=limit + overfetch,
            with_payload=True,
        )
        scored = [
            (str(point.payload.get("chunk_id", point.id)), float(point.score))
            for point in response.points
            if isinstance(point.payload, dict)
        ]
        ordered = _order_and_cut(scored, limit)
        by_chunk = {
            str(point.payload.get("chunk_id", point.id)): point.payload
            for point in response.points
            if isinstance(point.payload, dict)
        }
        return [
            VectorHit(chunk_id=chunk_id, score=score, payload=by_chunk.get(chunk_id, {}))
            for chunk_id, score in ordered
        ]

    def count(self) -> int:
        """Number of stored points (upserts of known ids do not double-count)."""
        self._require_open()
        return len(self._chunk_ids)

    def close(self) -> None:
        """Close the in-memory client."""
        if not self._closed:
            self._closed = True
            self._client.close()


class NumpyVectorStore:
    """Exact brute-force double of :class:`QdrantMemoryStore`, parity tests only.

    Production modules must never import this class (pinned by test).
    Cosine uses float64 accumulation; scores round to 6 dp before the shared
    ``(-score, chunk_id)`` ordering, so results agree with Qdrant within 1e-5.
    """

    def __init__(self, dim: int) -> None:
        if dim < 1:
            raise ValueError("dim must be positive.")
        self._dim = dim
        self._vectors: dict[str, np.ndarray] = {}
        self._payloads: dict[str, dict[str, Any]] = {}
        self._closed = False

    @property
    def dim(self) -> int:
        """The embedding dimension this store accepts."""
        return self._dim

    def _require_open(self) -> None:
        if self._closed:
            raise RuntimeError("NumpyVectorStore is closed.")

    def upsert_many(
        self,
        chunk_ids: Sequence[str],
        vectors: np.ndarray,
        payloads: Sequence[Mapping[str, Any]],
    ) -> None:
        """Store float32 vectors with normalized payloads (same defaults as Qdrant)."""
        self._require_open()
        ids = list(chunk_ids)
        matrix = np.asarray(vectors, dtype=np.float32)
        payload_list = list(payloads)
        if not (len(ids) == matrix.shape[0] == len(payload_list)):
            raise ValueError("chunk_ids, vectors and payloads must have equal length.")
        if matrix.ndim != 2 or matrix.shape[1] != self._dim:
            raise ValueError(f"vectors must be [n, {self._dim}].")
        for index, chunk_id in enumerate(ids):
            self._vectors[chunk_id] = matrix[index].astype(np.float32)
            self._payloads[chunk_id] = _normalize_payload(payload_list[index], chunk_id)

    def search(
        self,
        query: np.ndarray | Sequence[float],
        *,
        limit: int,
        overfetch: int = 0,
        search_filter: SearchFilter | None = None,
    ) -> list[VectorHit]:
        """Brute-force cosine over the filtered rows, then order and cut (D-22)."""
        self._require_open()
        if limit < 0 or overfetch < 0:
            raise ValueError("limit and overfetch must be non-negative.")
        if limit == 0:
            return []
        vector = np.asarray(query, dtype=np.float32).ravel()
        if vector.shape != (self._dim,):
            raise ValueError(f"query must have dim {self._dim}.")
        query_norm = float(np.linalg.norm(vector.astype(np.float64)))
        scored: list[tuple[str, float]] = []
        for chunk_id in sorted(self._vectors):
            payload = self._payloads[chunk_id]
            if not _payload_matches(payload, search_filter):
                continue
            row = self._vectors[chunk_id].astype(np.float64)
            row_norm = float(np.linalg.norm(row))
            if query_norm == 0.0 or row_norm == 0.0:
                score = 0.0
            else:
                score = float(row @ vector.astype(np.float64)) / (row_norm * query_norm)
            scored.append((chunk_id, score))
        # The over-fetch/cut shape mirrors Qdrant: order all candidates, cut.
        ordered = _order_and_cut(scored, limit)
        return [
            VectorHit(chunk_id=chunk_id, score=score, payload=dict(self._payloads[chunk_id]))
            for chunk_id, score in ordered
        ]

    def count(self) -> int:
        """Number of stored points."""
        self._require_open()
        return len(self._vectors)

    def close(self) -> None:
        """Release the stored rows; searching afterwards raises."""
        self._closed = True
        self._vectors.clear()
        self._payloads.clear()
