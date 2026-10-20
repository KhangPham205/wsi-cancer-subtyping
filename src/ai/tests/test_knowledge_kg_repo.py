"""Repo KG gates for KG-02 (11-30 Task 3): the reviewed production graph.

- ``test_repo_kg_schema_valid`` needs no data: the file loads and no edge is
  proposed, evidence-free, or missing a bilingual node name.
- ``test_repo_kg_label_and_reviewers`` pins the D-33 label and requires every
  active edge reviewed by a non-AI name (the V11 denylist).
- ``test_repo_kg_resolves_on_real_corpus`` skips with a reason when the
  git-ignored normalised corpus is absent; otherwise every active evidence
  quote must resolve exactly once (100% quote resolution, KG-02 at R).
"""

from __future__ import annotations

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
KNOWLEDGE_DIR = REPO_ROOT / "knowledge"
KG_PATH = KNOWLEDGE_DIR / "kg" / "nsclc_luad_lusc.kg.yaml"

KG_LABEL = (
    "Drafted with AI assistance from the pinned corpus; every edge reviewed "
    "by the student; quotes verified by the compiler; not clinician-validated."
)


def _load_graph():
    from wsi_ai.knowledge.kg import load_kg_file

    return load_kg_file(KG_PATH)


def test_repo_kg_schema_valid():
    """The committed KG loads, carries the corpus id, and has no proposed edge."""
    graph = _load_graph()
    assert graph.kg_schema_version == "1.0"
    assert graph.kg_id == "nsclc_luad_lusc"
    assert graph.nodes, "KG has no nodes"
    assert graph.edges, "KG has no edges"
    for edge in graph.edges:
        assert edge.status in ("active", "retired"), edge.id
        assert len(edge.evidence) >= 1, edge.id
    for node in graph.nodes:
        assert node.name.en.strip(), node.id
        assert node.name.vi.strip(), node.id


def test_repo_kg_label_and_reviewers():
    """Exact D-33 label; every active edge reviewed by a non-AI name."""
    from wsi_ai.knowledge.registry import AI_APPROVER_DENYLIST

    graph = _load_graph()
    assert graph.kg_label == KG_LABEL
    active = [edge for edge in graph.edges if edge.status == "active"]
    assert active, "KG has no active edge"
    for edge in active:
        assert edge.reviewed_by, edge.id
        normalized = "-".join(edge.reviewed_by.strip().casefold().split())
        assert normalized not in AI_APPROVER_DENYLIST, edge.id
        assert edge.reviewed_at, edge.id


def test_repo_kg_resolves_on_real_corpus():
    """Every active quote resolves exactly once in the real normalised corpus."""
    from wsi_ai.knowledge.normalizers.model import load_normalized_doc
    from wsi_ai.knowledge.quotes import resolve_quote
    from wsi_ai.knowledge.registry import load_registry

    # Repo-anchored on purpose: conftest points WSI_KNOWLEDGE_DATA_DIR at a tmp
    # dir, while WSI_KNOWLEDGE_DIR is deliberately left unset so real-tree
    # tests read this checkout (same pattern as test_knowledge_repo_content).
    knowledge_data_dir = REPO_ROOT / "data" / "knowledge"
    if not knowledge_data_dir.joinpath("normalized").is_dir():
        pytest.skip("real normalised corpus absent (data/knowledge/normalized)")
    graph = _load_graph()
    registry = load_registry(KNOWLEDGE_DIR)
    docs = {}
    for entry in registry.active():
        try:
            docs[entry.source_id] = load_normalized_doc(
                knowledge_data_dir, entry.source_id, entry.source_version
            )
        except Exception:
            continue
    if not docs:
        pytest.skip("no normalised docs loadable under data/knowledge/normalized")
    unresolved = []
    for edge in graph.edges:
        if edge.status != "active":
            continue
        for item in edge.evidence:
            doc = docs.get(item.source_id)
            if doc is None:
                unresolved.append((edge.id, item.source_id, "doc-missing"))
                continue
            try:
                resolve_quote(doc, item.quote)
            except Exception as exc:
                unresolved.append((edge.id, item.source_id, type(exc).__name__))
    assert unresolved == []
