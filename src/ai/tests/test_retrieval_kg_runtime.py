"""KG loader primitives on the synthetic fixture plus the seam guards (D-01, D-05).

The absence tests pin the D-01 seam rule (only ``knowledge_io.py`` touches
``wsi_ai.knowledge``) and the D-10 single-normaliser rule (no second tone
table or alias-key implementation under ``wsi_ai.retrieval``).
"""

from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

AI_ROOT = Path(__file__).resolve().parents[1]
RETRIEVAL_ROOT = AI_ROOT / "wsi_ai" / "retrieval"
FIXTURE = RETRIEVAL_ROOT / "testing" / "corpus" / "kg" / "synthetic.kg.yaml"

ALL_RELATIONS = {
    "is_a",
    "has_feature",
    "marker_positive",
    "marker_negative",
    "confirmed_by",
    "typically_tested_for",
    "referred_to",
    "next_step",
}


def _load():
    from wsi_ai.retrieval.kg_runtime import load_kg

    return load_kg(FIXTURE)


def test_load_synthetic_kg_counts() -> None:
    graph = _load()
    assert len(graph) == 15
    assert graph.graph.number_of_edges() == 18
    relations = {data["relation"] for _, _, data in graph.graph.edges(data=True)}
    assert relations == ALL_RELATIONS


def test_only_active_edges_load() -> None:
    from wsi_ai.knowledge.kg import Edge, KnowledgeGraphFile, Node
    from wsi_ai.retrieval.kg_runtime import load_kg

    quote = "SYNTHETIC TEST TEXT — not medical guidance. Retired edge evidence quote here."
    retired_edge = Edge(
        id="e:luad.marker_positive.ttf1",
        source="subtype:luad",
        relation="marker_positive",
        target="marker:ttf1",
        evidence=[{"source_id": "synthetic_guideline_a", "quote": quote}],
        curated_by="Test Curator",
        status="retired",
    )
    proposed_edge = Edge(
        id="e:luad.marker_positive.ttf1",
        source="subtype:luad",
        relation="marker_positive",
        target="marker:ttf1",
        evidence=[{"source_id": "synthetic_guideline_a", "quote": quote}],
        curated_by="Test Curator",
        status="proposed",
    )
    kg = KnowledgeGraphFile(
        kg_schema_version="1.0",
        kg_id="synthetic_probe",
        kg_label="probe",
        ncit_version="26.08e",
        vi_review={"status": "STUDENT_REVIEWED", "reviewer": "T", "reviewed_at": "2026-10-19"},
        nodes=[
            Node(
                id="subtype:luad",
                type="Subtype",
                name={"en": "Lung adenocarcinoma", "vi": "Ung thư biểu mô tuyến phổi"},
            ),
            Node(
                id="marker:ttf1",
                type="IHCMarker",
                name={"en": "Thyroid transcription factor 1", "vi": "Dấu ấn TTF-1"},
            ),
        ],
        edges=[retired_edge, proposed_edge],
    )
    graph = load_kg(kg)
    assert graph.graph.number_of_edges() == 0
    assert len(graph) == 2


def test_pathway_roots_single_intake() -> None:
    assert _load().pathway_roots() == ["step:intake"]


def test_neighbours_single_relation_sorted() -> None:
    graph = _load()
    assert graph.neighbours("subtype:luad", "marker_positive") == ["marker:pdl1", "marker:ttf1"]
    assert graph.neighbours("subtype:luad", "next_step") == []
    assert graph.neighbours("missing:node", "marker_positive") == []


def test_networkx_import_is_lazy() -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    code = (
        "import sys; import wsi_ai.retrieval.kg_runtime; "
        "assert 'networkx' not in sys.modules, 'networkx must load inside load_kg'; "
        "from wsi_ai.retrieval.kg_runtime import load_kg; "
        f"g = load_kg({str(FIXTURE)!r}); "
        "assert 'networkx' in sys.modules; "
        "assert g.pathway_roots() == ['step:intake']"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr[-2000:]


def _retrieval_sources() -> list[Path]:
    return sorted(p for p in RETRIEVAL_ROOT.rglob("*.py") if p.name != "__pycache__")


def test_only_seam_imports_knowledge() -> None:
    """Only the seam plus two declared exceptions import the Phase 11 package.

    The plan's literal grep ("no ``wsi_ai.knowledge`` outside
    ``knowledge_io.py``") is unsatisfiable as written: Task 1/D-08 mandates
    the same-object trio re-export in ``errors.py``, and ``config.py`` takes
    the index-id pattern from its single source.  Both are pinned by
    dedicated tests (trio identity; pinned-id agreement with
    ``KnowledgeSettings``), so this test enforces the rule that matters: no
    other module holds a runtime import of the Phase 11 package.
    """
    import_line = re.compile(r"^\s*(from|import)\s+wsi_ai\.knowledge\b", flags=re.MULTILINE)
    allowed = {
        "errors.py": {"EmbedderUnavailableError", "IndexIncompatibleError", "IndexUnavailableError"},
        "config.py": {"INDEX_ID_PATTERN"},
    }
    offenders = []
    for path in _retrieval_sources():
        if path.name == "knowledge_io.py":
            continue
        text = path.read_text(encoding="utf-8")
        if not import_line.search(text):
            continue
        imported: set[str] = set()
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith(
                "wsi_ai.knowledge"
            ):
                imported.update(alias.name for alias in node.names)
            elif isinstance(node, ast.Import):
                imported.update(
                    alias.name for alias in node.names if alias.name.startswith("wsi_ai.knowledge")
                )
        if imported <= allowed.get(path.name, set()):
            continue
        offenders.append(f"{path.name}: {sorted(imported)}")
    assert offenders == [], f"Phase 11 import outside the seam: {offenders}"


def test_no_second_normaliser() -> None:
    assert not (AI_ROOT / "wsi_ai" / "text" / "vi.py").exists()
    offenders = []
    for path in _retrieval_sources():
        text = path.read_text(encoding="utf-8")
        if "TONE" in text:
            offenders.append(f"{path.name}: tone-table identifier")
        for name in ("alias_key", "alias_keys", "stripped_alias_key", "canonical_vi_tones",
                     "strip_vi_diacritics", "syllable_count"):
            if re.search(rf"^def {name}\b", text, flags=re.MULTILINE):
                offenders.append(f"{path.name}: def {name}")
    assert offenders == [], f"second normaliser under wsi_ai.retrieval: {offenders}"


def test_production_modules_never_import_testing() -> None:
    offenders = [
        path
        for path in _retrieval_sources()
        if path.parent.name != "testing"
        and "retrieval.testing" in path.read_text(encoding="utf-8")
    ]
    assert offenders == [], f"production module imports testing: {offenders}"
