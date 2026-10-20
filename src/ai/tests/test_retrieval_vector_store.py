"""VectorStore protocol, QdrantMemoryStore and the numpy parity double (D-22).

Qdrant tests skip via ``importorskip`` when ``qdrant_client`` is absent, so a
deferred 12-04 Task 1 never fails the suite; the numpy double covers the
algorithm work either way.  The lazy-import test runs in a clean subprocess
because ``tests/conftest.py`` imports the imaging modules.
"""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from pathlib import Path

import numpy as np
import pytest

AI_ROOT = Path(__file__).resolve().parents[1]
RETRIEVAL_ROOT = AI_ROOT / "wsi_ai" / "retrieval"

from wsi_ai.retrieval.vector_store import (  # noqa: E402
    FILTER_KEYS,
    POINT_NS,
    UPLOAD_BATCH_SIZE,
    NumpyVectorStore,
    SearchFilter,
    VectorHit,
    VectorStore,
    point_id_for_chunk,
)

DIM = 8


def _unit_vectors(n: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    matrix = rng.standard_normal((n, DIM)).astype(np.float32)
    matrix /= np.linalg.norm(matrix, axis=1, keepdims=True)
    return matrix


def _payloads(n: int) -> list[dict]:
    sources = ["src_a", "src_b", "src_c"]
    labels = [["LUAD"], ["LUSC"], ["LUAD", "LUSC"]]
    topics = ["ihc", "staging_workup", "overview"]
    return [
        {"source_id": sources[i % 3], "applicable_labels": labels[i % 3], "topic": topics[i % 3]}
        for i in range(n)
    ]


def _chunk_ids(n: int, prefix: str = "chk") -> list[str]:
    return [f"{prefix}_{i:04d}" for i in range(n)]


def _require_qdrant():
    pytest.importorskip("qdrant_client")
    from wsi_ai.retrieval.vector_store import QdrantMemoryStore

    return QdrantMemoryStore


# ---------------------------------------------------------------- point IDs


def test_point_namespace_is_pinned() -> None:
    assert POINT_NS == uuid.UUID("40cea543-ad5b-5751-9b68-71752de1174d")
    assert POINT_NS == uuid.uuid5(
        uuid.NAMESPACE_URL, "https://wsi-cancer-subtyping.local/rag/chunk-point/1"
    )


def test_point_ids_deterministic_uuid_strings() -> None:
    first = point_id_for_chunk("chk_0001")
    assert first == point_id_for_chunk("chk_0001")
    assert first == str(uuid.uuid5(POINT_NS, "chk_0001"))
    assert point_id_for_chunk("chk_0002") != first


# ---------------------------------------------------------------- lazy import


def test_import_leaves_qdrant_client_out_of_sys_modules() -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    code = (
        "import sys; import wsi_ai.retrieval.vector_store as v; "
        "assert 'qdrant_client' not in sys.modules, 'qdrant imported at module load'; "
        "assert hasattr(v, 'QdrantMemoryStore'); assert hasattr(v, 'NumpyVectorStore')"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr[-2000:]


def test_only_init_imports_qdrant_client() -> None:
    source = (RETRIEVAL_ROOT / "vector_store.py").read_text(encoding="utf-8")
    assert source.count("from qdrant_client import") == 2
    assert "import qdrant_client" not in source.replace("from qdrant_client", "")
    assert "from qdrant_client import QdrantClient" in source
    assert "from qdrant_client import models" in source


def test_only_measured_write_query_calls() -> None:
    """Only ``upload_points``/``query_points`` touch points (D-22, T-12-08)."""
    import re

    source = (RETRIEVAL_ROOT / "vector_store.py").read_text(encoding="utf-8")
    assert "upload_points" in source
    assert "query_points" in source
    assert UPLOAD_BATCH_SIZE == 256
    assert "batch_size=UPLOAD_BATCH_SIZE" in source
    assert "with_payload=True" in source
    assert "MatchAny" in source
    for call in ("search(", ".upsert(", ".scroll(", ".retrieve(", ".delete("):
        assert f"self._client.{call}" not in source, f"unmeasured client call: {call}"
    for key in FILTER_KEYS:
        assert f'key="{key}"' in source, f"filter key missing: {key}"
    found = set(re.findall(r"self\._client\.(\w+)\(", source))
    assert found <= {"create_collection", "upload_points", "query_points", "close"}, found


def test_numpy_double_never_imported_by_production() -> None:
    offenders = [
        path.name
        for path in RETRIEVAL_ROOT.glob("*.py")
        if path.name != "vector_store.py"
        and "NumpyVectorStore" in path.read_text(encoding="utf-8")
    ]
    assert offenders == []


# ---------------------------------------------------------------- numpy store


def test_numpy_satisfies_protocol() -> None:
    assert isinstance(NumpyVectorStore(DIM), VectorStore)


def test_numpy_hydrate_and_count() -> None:
    store = NumpyVectorStore(DIM)
    ids = _chunk_ids(12)
    store.upsert_many(ids, _unit_vectors(12, seed=0), _payloads(12))
    assert store.count() == 12
    # Upserting known ids overwrites without double-counting.
    store.upsert_many(ids[:4], _unit_vectors(4, seed=1), _payloads(4))
    assert store.count() == 12
    store.close()
    with pytest.raises(RuntimeError):
        store.count()


def test_numpy_upsert_validates_shapes() -> None:
    store = NumpyVectorStore(DIM)
    with pytest.raises(ValueError):
        store.upsert_many(["a", "b"], _unit_vectors(1, seed=0), _payloads(1))
    with pytest.raises(ValueError):
        store.upsert_many(["a"], np.zeros((1, DIM + 1), dtype=np.float32), _payloads(1))
    with pytest.raises(ValueError):
        NumpyVectorStore(0)
    with pytest.raises(ValueError):
        store.search(np.zeros(DIM, dtype=np.float32), limit=-1)
    assert store.search(np.zeros(DIM, dtype=np.float32), limit=0) == []


def test_numpy_filters_each_key_and_combined() -> None:
    store = NumpyVectorStore(DIM)
    ids = _chunk_ids(9)
    vectors = _unit_vectors(9, seed=3)
    store.upsert_many(ids, vectors, _payloads(9))
    query = vectors[0]
    assert {h.chunk_id for h in store.search(query, limit=9)} == set(ids)
    by_source = store.search(query, limit=9, search_filter=SearchFilter(source_ids=("src_a",)))
    assert {h.chunk_id for h in by_source} == {ids[0], ids[3], ids[6]}
    by_label = store.search(query, limit=9, search_filter=SearchFilter(labels=("LUSC",)))
    assert {h.chunk_id for h in by_label} == {ids[1], ids[2], ids[4], ids[5], ids[7], ids[8]}
    by_topic = store.search(query, limit=9, search_filter=SearchFilter(topics=("ihc",)))
    assert {h.chunk_id for h in by_topic} == {ids[0], ids[3], ids[6]}
    combined = store.search(
        query,
        limit=9,
        search_filter=SearchFilter(source_ids=("src_a", "src_b"), labels=("LUAD",), topics=("ihc",)),
    )
    assert [h.chunk_id for h in combined] == [ids[0], ids[3], ids[6]]
    empty = store.search(
        query, limit=9, search_filter=SearchFilter(source_ids=("no-such-source",))
    )
    assert empty == []


def test_numpy_sparse_payloads_carry_all_filtered_keys() -> None:
    store = NumpyVectorStore(DIM)
    store.upsert_many(["sparse"], _unit_vectors(1, seed=4), [{}])
    (hit,) = store.search(_unit_vectors(1, seed=4)[0], limit=1)
    assert hit.payload["source_id"] == ""
    assert hit.payload["applicable_labels"] == []
    assert hit.payload["topic"] == ""
    # The neutral defaults match nothing once a real constraint is set.
    assert store.search(np.zeros(DIM), limit=1, search_filter=SearchFilter(topics=("ihc",))) == []


def test_numpy_tie_orders_by_chunk_id() -> None:
    store = NumpyVectorStore(DIM)
    tied = np.array([[1.0] + [0.0] * (DIM - 1)] * 2, dtype=np.float32)
    store.upsert_many(["b", "a"], tied, _payloads(2))
    hits = store.search(tied[0], limit=1, overfetch=1)
    assert [(h.chunk_id, h.score) for h in hits] == [("a", 1.0)]
    both = store.search(tied[0], limit=2)
    assert [h.chunk_id for h in both] == ["a", "b"]
    assert all(isinstance(h, VectorHit) for h in both)


# ---------------------------------------------------------------- qdrant store


def test_qdrant_hydrate_and_count() -> None:
    QdrantMemoryStore = _require_qdrant()
    store = QdrantMemoryStore("test_counts", DIM)
    assert isinstance(store, VectorStore)
    ids = _chunk_ids(12)
    store.upsert_many(ids, _unit_vectors(12, seed=0), _payloads(12))
    assert store.count() == 12
    store.upsert_many(ids[:4], _unit_vectors(4, seed=1), _payloads(4))
    assert store.count() == 12
    store.close()
    with pytest.raises(RuntimeError):
        store.search(np.zeros(DIM), limit=1)


def test_qdrant_filters_each_key_and_combined() -> None:
    QdrantMemoryStore = _require_qdrant()
    store = QdrantMemoryStore("test_filters", DIM)
    ids = _chunk_ids(9)
    vectors = _unit_vectors(9, seed=3)
    store.upsert_many(ids, vectors, _payloads(9))
    query = vectors[0]
    assert {h.chunk_id for h in store.search(query, limit=9)} == set(ids)
    by_source = store.search(query, limit=9, search_filter=SearchFilter(source_ids=("src_a",)))
    assert {h.chunk_id for h in by_source} == {ids[0], ids[3], ids[6]}
    by_label = store.search(query, limit=9, search_filter=SearchFilter(labels=("LUSC",)))
    assert {h.chunk_id for h in by_label} == {ids[1], ids[2], ids[4], ids[5], ids[7], ids[8]}
    combined = store.search(
        query,
        limit=9,
        search_filter=SearchFilter(source_ids=("src_a", "src_b"), labels=("LUAD",), topics=("ihc",)),
    )
    assert [h.chunk_id for h in combined] == [ids[0], ids[3], ids[6]]
    assert (
        store.search(query, limit=9, search_filter=SearchFilter(source_ids=("no-such-source",)))
        == []
    )
    store.close()


def test_qdrant_tie_orders_by_chunk_id() -> None:
    QdrantMemoryStore = _require_qdrant()
    store = QdrantMemoryStore("test_ties", DIM)
    tied = np.array([[1.0] + [0.0] * (DIM - 1)] * 2, dtype=np.float32)
    store.upsert_many(["b", "a"], tied, _payloads(2))
    hits = store.search(tied[0], limit=1, overfetch=1)
    assert [(h.chunk_id, h.score) for h in hits] == [("a", 1.0)]
    both = store.search(tied[0], limit=2)
    assert [h.chunk_id for h in both] == ["a", "b"]
    store.close()


def test_parity_with_numpy_store() -> None:
    QdrantMemoryStore = _require_qdrant()
    n = 40
    ids = _chunk_ids(n)
    vectors = _unit_vectors(n, seed=11)
    payloads = _payloads(n)
    qdrant = QdrantMemoryStore("test_parity", DIM)
    numpy_store = NumpyVectorStore(DIM)
    qdrant.upsert_many(ids, vectors, payloads)
    numpy_store.upsert_many(ids, vectors, payloads)
    assert qdrant.count() == numpy_store.count() == n
    queries = _unit_vectors(6, seed=12)
    filters = [
        None,
        SearchFilter(source_ids=("src_a", "src_c")),
        SearchFilter(labels=("LUAD",)),
        SearchFilter(topics=("overview",)),
        SearchFilter(source_ids=("src_b",), labels=("LUSC",), topics=("staging_workup",)),
    ]
    for query in queries:
        for search_filter in filters:
            q_hits = qdrant.search(query, limit=20, overfetch=5, search_filter=search_filter)
            n_hits = numpy_store.search(query, limit=20, overfetch=5, search_filter=search_filter)
            assert [h.chunk_id for h in q_hits] == [h.chunk_id for h in n_hits]
            for q_hit, n_hit in zip(q_hits, n_hits):
                assert abs(q_hit.score - n_hit.score) <= 1e-5, (q_hit, n_hit)
    qdrant.close()
    numpy_store.close()


def test_parity_with_sparse_payloads() -> None:
    QdrantMemoryStore = _require_qdrant()
    ids = ["full_0", "sparse_1", "full_2", "sparse_3"]
    vectors = _unit_vectors(4, seed=13)
    payloads = [_payloads(4)[0], {}, _payloads(4)[2], {"topic": "ihc"}]
    qdrant = QdrantMemoryStore("test_sparse", DIM)
    numpy_store = NumpyVectorStore(DIM)
    qdrant.upsert_many(ids, vectors, payloads)
    numpy_store.upsert_many(ids, vectors, payloads)
    for search_filter in (None, SearchFilter(topics=("ihc",)), SearchFilter(labels=("LUAD",))):
        q_hits = qdrant.search(vectors[0], limit=4, overfetch=2, search_filter=search_filter)
        n_hits = numpy_store.search(vectors[0], limit=4, overfetch=2, search_filter=search_filter)
        assert [h.chunk_id for h in q_hits] == [h.chunk_id for h in n_hits]
        for q_hit, n_hit in zip(q_hits, n_hits):
            assert abs(q_hit.score - n_hit.score) <= 1e-5, (q_hit, n_hit)
    qdrant.close()
    numpy_store.close()
