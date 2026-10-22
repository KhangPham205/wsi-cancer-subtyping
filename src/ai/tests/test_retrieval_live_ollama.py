"""Opt-in live retrieval checks on the real index (R-33; D-44, 12-11).

Marked ``ollama``: deselected by default, run with ``-m ollama``. Every test
skips with a stated reason when the pinned bge-m3 digest is not installed,
when no non-synthetic active index exists, or when the gold manifest has no
``frozen_at`` (no system outputs before the freeze). No test here asserts a
retrieval-quality claim: statuses are recorded and provenance, backed facts
and determinism are asserted (mechanics only, D-44).
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.ollama

LIVE_HOST_ENV = "WSI_LIVE_OLLAMA_HOST"
DEFAULT_LIVE_HOST = "http://127.0.0.1:11434"

TASK_ID = "tcga_nsclc_luad_lusc"


def _live_host() -> str:
    return os.environ.get(LIVE_HOST_ENV, DEFAULT_LIVE_HOST)


def _skip_reason() -> str | None:
    """The first unmet live precondition, or ``None`` when the rig is live."""
    import httpx

    from wsi_ai.knowledge.embedders import BGE_M3_567M_DIGEST

    try:
        response = httpx.get(f"{_live_host()}/api/tags", timeout=5.0)
    except Exception as exc:  # noqa: BLE001 — any transport failure is a skip
        return f"no live Ollama at {_live_host()}: {type(exc).__name__}"
    if response.status_code != 200:
        return f"live Ollama tags check failed with HTTP {response.status_code}"
    try:
        models = response.json().get("models", [])
    except ValueError:
        return "live Ollama tags response is not JSON"
    digests = set()
    names = set()
    for entry in models:
        names.add(entry.get("model", ""))
        names.add(entry.get("name", ""))
        if entry.get("digest"):
            digests.add(str(entry["digest"]))
    if "bge-m3:567m" not in names:
        return "pinned bge-m3:567m is not installed on the live Ollama"
    if not any(str(digest).replace("sha256:", "") == BGE_M3_567M_DIGEST for digest in digests):
        return "live bge-m3:567m digest does not match the ADR-30 pin"
    return None


def _repo_root() -> Path:
    from wsi_ai.runtime.paths import repo_root

    return repo_root()


def _require_rig(monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path, dict]:
    """Skip unless the rig is live; else point the settings at production dirs."""
    reason = _skip_reason()
    if reason is not None:
        pytest.skip(reason)
    monkeypatch.setenv("WSI_OLLAMA_HOST", _live_host())
    monkeypatch.delenv("WSI_INDEXES_DIR", raising=False)
    monkeypatch.delenv("WSI_KNOWLEDGE_DIR", raising=False)
    root = _repo_root()
    manifest_path = root / "knowledge" / "eval" / "gold_v1" / "manifest.json"
    if not manifest_path.is_file():
        pytest.skip("gold manifest is absent (12-11)")
    manifest = json.loads(manifest_path.read_bytes().decode("utf-8"))
    if not manifest.get("frozen_at"):
        pytest.skip("gold manifest has no frozen_at (no system outputs before the freeze)")
    active_path = root / "data" / "indexes" / "rag" / "active.json"
    if not active_path.is_file():
        pytest.skip("no active RAG index pointer")
    active = json.loads(active_path.read_bytes().decode("utf-8"))
    return root, manifest_path, active


def _open_real(monkeypatch: pytest.MonkeyPatch):
    """Open the active non-synthetic index (skips when it is synthetic)."""
    from wsi_ai.retrieval.config import RetrievalSettings
    from wsi_ai.retrieval.index import open_rag_index

    root, _, active = _require_rig(monkeypatch)
    settings = RetrievalSettings.from_env(os.environ)
    index = open_rag_index(settings, active.get("index_id"))
    if getattr(index, "synthetic", False):
        pytest.skip("active index is synthetic (live tests need the real index)")
    assert index.index_id == active.get("index_id")
    assert root is not None
    return index, settings


def _query_embedder(index, settings):
    from wsi_ai.retrieval.embedding import make_query_embedder

    mapping = getattr(getattr(index, "manifest", None), "embedder", None)
    assert isinstance(mapping, dict)
    return make_query_embedder(
        dict(mapping),
        host=settings.ollama_host,
        timeout_s=settings.embed_timeout_s,
        environ=settings.opener_environ(),
    )


def test_real_index_opens_with_pinned_embedder(monkeypatch: pytest.MonkeyPatch) -> None:
    """The real index opens behind the digest-pinned bge-m3 (D-44)."""
    from wsi_ai.knowledge.embedders import BGE_M3_567M_DIGEST

    index, _ = _open_real(monkeypatch)
    assert index.verified is True
    assert len(index.chunks) > 0
    spec = getattr(index, "embedder_spec", None)
    assert getattr(spec, "model", None) == "bge-m3:567m"
    assert getattr(spec, "digest", None) == BGE_M3_567M_DIGEST


def test_real_dev_runs_provenance_clean(monkeypatch: pytest.MonkeyPatch) -> None:
    """Dev follow-ups re-verify 100% provenance with backed facts, deterministically."""
    from wsi_ai.evaluation.gold import load_gold_set
    from wsi_ai.retrieval import knowledge_io
    from wsi_ai.retrieval.config import RetrieverConfig
    from wsi_ai.retrieval.evidence_pack import assert_backed_facts, dump_pack, load_pack
    from wsi_ai.retrieval.request import RetrievalRequest
    from wsi_ai.retrieval.retriever import GraphRAGRetriever

    index, settings = _open_real(monkeypatch)
    root = _repo_root()
    gold = load_gold_set(root / "knowledge" / "eval" / "gold_v1")
    dev = sorted(
        (item for item in gold.items if item.split == "dev" and "follow_up" in item.retrieval_intents),
        key=lambda item: item.qid,
    )
    assert len(dev) == 36
    picks = [item for item in dev if item.lang == "en"][:1] + [item for item in dev if item.lang == "vi"][:1]
    retriever = GraphRAGRetriever(index, _query_embedder(index, settings), config=RetrieverConfig())
    for item in picks:
        req = RetrievalRequest(
            task_id=TASK_ID, predicted_label=item.label, intent="follow_up",
            question=item.question, output_language=item.lang,  # type: ignore[arg-type]
        )
        pack, _ = retriever.retrieve_with_trace(req)
        dumped = dump_pack(pack)
        load_pack(dumped)
        assert_backed_facts(dumped)
        checked = passed = 0
        for delivered in dumped["items"]:
            checked += 1
            row = index.chunks[index.by_chunk_id[delivered["chunk_id"]]]
            row_dump = row.model_dump(mode="json")
            text = delivered["text"]
            assert hashlib.sha256(text.encode("utf-8")).hexdigest() == delivered["metadata"]["text_sha256"]
            expected = knowledge_io.compute_chunk_id(
                row_dump["source_id"], row_dump["section_path"], row_dump["text"], int(row_dump.get("dup_index", 1))
            )
            assert expected == delivered["chunk_id"]
            passed += 1
        assert checked > 0 or dumped["status"] == "insufficient_evidence"
        assert passed == checked
        # Determinism: the same request packs identical content twice.
        pack2, _ = retriever.retrieve_with_trace(req)
        dumped2 = dump_pack(pack2)
        assert dumped2["plan_sha256"] == dumped["plan_sha256"]
        assert dumped2["content_sha256"] == dumped["content_sha256"]


def test_real_vi_dev_question_links_and_packs(monkeypatch: pytest.MonkeyPatch) -> None:
    """A VI dev question links to the KG and packs with its question hash."""
    import hashlib as _hashlib

    from wsi_ai.evaluation.gold import load_gold_set
    from wsi_ai.retrieval.config import RetrieverConfig
    from wsi_ai.retrieval.evidence_pack import dump_pack
    from wsi_ai.retrieval.linking import link_entities
    from wsi_ai.retrieval.request import RetrievalRequest
    from wsi_ai.retrieval.retriever import GraphRAGRetriever
    from wsi_ai.text.normalize import nfc

    index, settings = _open_real(monkeypatch)
    root = _repo_root()
    gold = load_gold_set(root / "knowledge" / "eval" / "gold_v1")
    question = sorted(
        (item for item in gold.items if item.split == "dev" and item.lang == "vi"),
        key=lambda item: item.qid,
    )[0]
    entities = link_entities(question.question, index.alias_index)
    assert isinstance(entities, list)
    retriever = GraphRAGRetriever(index, _query_embedder(index, settings), config=RetrieverConfig())
    req = RetrievalRequest(
        task_id=TASK_ID, predicted_label=question.label, intent="follow_up",
        question=question.question, output_language="vi",
    )
    pack, _ = retriever.retrieve_with_trace(req)
    dumped = dump_pack(pack)
    assert dumped["input"]["question_sha256"] == _hashlib.sha256(nfc(question.question).encode("utf-8")).hexdigest()
    assert {query["facet_id"] for query in dumped["queries"]} >= {"question"}
    assert dumped["status"] in ("ok", "insufficient_evidence")
