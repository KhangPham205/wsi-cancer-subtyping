"""Import guards for the retrieval foundation (D-01, D-02).

Every test runs in a clean subprocess because ``tests/conftest.py`` imports
the imaging modules.  ``qdrant_client`` and ``networkx`` are installed only in
12-04, so these tests assert *absence from* ``sys.modules`` after import
(which holds whether or not the distributions exist).
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

AI_ROOT = Path(__file__).resolve().parents[1]

#: Foundation modules that must stay light (D-02).
FOUNDATION_MODULES = [
    "wsi_ai.evidence_io",
    "wsi_ai.retrieval",
    "wsi_ai.retrieval.errors",
    "wsi_ai.retrieval.canonical",
    "wsi_ai.retrieval.config",
    "wsi_ai.retrieval.request",
    "wsi_ai.retrieval.templates",
    "wsi_ai.retrieval.forbidden_terms",
    "wsi_ai.retrieval.linking",
    "wsi_ai.retrieval.kg_runtime",
    "wsi_ai.retrieval.query_formulation",
    "wsi_ai.retrieval.embedding",
    "wsi_ai.retrieval.vector_store",
    "wsi_ai.retrieval.index",
    "wsi_ai.retrieval.fusion",
    "wsi_ai.retrieval.provenance",
    "wsi_ai.retrieval.selection",
    "wsi_ai.retrieval.evidence_pack",
    "wsi_ai.retrieval.retriever",
    "wsi_ai.retrieval.cli",
    "wsi_ai.retrieval.knowledge_io",
]

#: Nothing under wsi_ai.retrieval/evidence_io imports these (D-01, D-02).
FORBIDDEN = ("torch", "qdrant_client", "networkx", "httpx", "wsi_ai.generation")


def _env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    return env


@pytest.mark.parametrize("module", FOUNDATION_MODULES)
def test_foundation_modules_import_no_heavy(module: str) -> None:
    code = (
        f"import sys; import {module}; "
        f"bad = [m for m in {FORBIDDEN!r} if m in sys.modules]; "
        "assert not bad, f'heavy import: {bad}'"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], env=_env(), capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr[-2000:]


def test_package_import_is_lazy() -> None:
    code = (
        "import sys; import wsi_ai.retrieval; "
        "loaded = sorted(m for m in sys.modules if m.startswith('wsi_ai.retrieval.')); "
        "assert loaded == [], f'eager submodule imports: {loaded}'; "
        "from wsi_ai.retrieval import open_rag_index, GraphRAGRetriever; "
        "assert callable(open_rag_index); assert isinstance(GraphRAGRetriever, type); "
        "import wsi_ai.retrieval.index as idx; import wsi_ai.retrieval.retriever as ret; "
        "assert open_rag_index is idx.open_rag_index; "
        "assert GraphRAGRetriever is ret.GraphRAGRetriever"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], env=_env(), capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr[-2000:]


def test_errors_reexport_phase11_classes() -> None:
    code = (
        "import sys; "
        "import wsi_ai.retrieval.errors as e; import wsi_ai.knowledge.errors as k; "
        "assert e.IndexUnavailableError is k.IndexUnavailableError; "
        "assert e.IndexIncompatibleError is k.IndexIncompatibleError; "
        "assert e.EmbedderUnavailableError is k.EmbedderUnavailableError; "
        "assert e.IndexUnavailableError.error_code == 'index_unavailable'; "
        "assert e.IndexIncompatibleError.error_code == 'index_incompatible'; "
        "assert e.EmbedderUnavailableError.error_code == 'llm_unavailable'; "
        "assert 'qdrant_client' not in sys.modules"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], env=_env(), capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr[-2000:]


def test_canonical_bytes_match_phase11() -> None:
    code = (
        "import wsi_ai.retrieval.canonical as c; "
        "import wsi_ai.knowledge.canonical as k; "
        "import wsi_ai.evidence_io as e; "
        "obj = {'b': [1, 2.5, 'x'], 'a': 'äü', 'n': None, 'z': {'k': 1}}; "
        "assert c.canonical_json_bytes(obj) == k.canonical_json_bytes(obj); "
        "assert c.canonical_json_bytes is e.canonical_json_bytes; "
        "assert c.round_score_6dp(0.123456789) == 0.123457; "
        "assert c.round_confidence_4dp(0.12344) == 0.1234; "
        "assert c.embedding_model_id('ollama', 'bge-m3:567m', 'abc') == 'ollama:bge-m3:567m@sha256:abc'; "
        "sig = c.retrieval_signature('qf-1.0.0', 'graphrag-rrf-1.0.0', 't' * 64, 'c' * 64); "
        "assert sig == 'qf-1.0.0|graphrag-rrf-1.0.0|tpl:' + 't' * 12 + '|cfg:' + 'c' * 12, sig"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], env=_env(), capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr[-2000:]


def test_retrieval_modules_import_no_torch() -> None:
    """No retrieval, evidence_io or gold module imports torch (D-02)."""
    code = (
        "import sys; "
        "import wsi_ai.retrieval.cli, wsi_ai.retrieval.retriever, wsi_ai.retrieval.evidence_pack; "
        "import wsi_ai.retrieval.fusion, wsi_ai.retrieval.provenance, wsi_ai.retrieval.selection; "
        "import wsi_ai.evidence_io; "
        "assert 'torch' not in sys.modules, 'torch was imported'"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], env=_env(), capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr[-2000:]


def test_qdrant_only_after_store_construction() -> None:
    """qdrant_client appears only after QdrantMemoryStore construction (D-02, D-22)."""
    code = (
        "import sys; "
        "import wsi_ai.retrieval.vector_store as vs; "
        "assert 'qdrant_client' not in sys.modules, 'qdrant imported at module import'; "
        "store = vs.QdrantMemoryStore(collection_name='guard_probe', dim=4); "
        "assert 'qdrant_client' in sys.modules, 'qdrant missing after construction'; "
        "store.close()"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], env=_env(), capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr[-2000:]


def test_production_modules_never_import_testing() -> None:
    """Production modules never import the synthetic testing support (D-21)."""
    offenders = [
        path.name
        for path in sorted((AI_ROOT / "wsi_ai" / "retrieval").rglob("*.py"))
        if path.parent.name != "testing" and "retrieval.testing" in path.read_text(encoding="utf-8")
    ]
    assert offenders == [], f"production module imports testing: {offenders}"
