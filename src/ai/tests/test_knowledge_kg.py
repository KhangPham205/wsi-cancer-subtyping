"""The ``kg-schema/1.0`` models and the D-31 validator (KG-01).

Task 1 tracer: a minimal curated graph loads, validates its structure and
resolves its evidence; the id/prefix/format/domain-range rules reject their
violations.  Tasks 2-3 extend this file with the remaining D-31 rules, the
alias-collision fixtures and the ``validate_kg_tree`` hook.
"""

from __future__ import annotations

import copy
import shutil
from pathlib import Path

import pytest
import yaml
from wsi_ai.knowledge import kg
from wsi_ai.knowledge.kg import (
    KnowledgeGraphFile,
    KgIssue,
    load_kg_file,
    validate_kg,
)
from wsi_ai.knowledge.registry import load_registry

VALID_TREE = Path(__file__).parent / "fixtures" / "knowledge" / "registries" / "valid"

QUOTE = (
    "Adenocarcinoma of the lung shows glandular patterns "
    "and mucin production in tissue samples."
)


@pytest.fixture
def registry(tmp_path: Path):
    root = tmp_path / "knowledge"
    shutil.copytree(VALID_TREE, root)
    return load_registry(root)


def _evidence(**over):
    item = {"source_id": "test_nci_page", "quote": QUOTE}
    item.update(over)
    return item


def _edge(edge_id, source, relation, target, **over):
    edge = {
        "id": edge_id,
        "source": source,
        "relation": relation,
        "target": target,
        "evidence": [_evidence()],
        "curated_by": "Test Curator",
        "reviewed_by": "Test Curator",
        "reviewed_at": "2026-10-01",
        "status": "active",
    }
    edge.update(over)
    return edge


def _subtype(node_id, label, en, vi, **over):
    node = {
        "id": node_id,
        "type": "Subtype",
        "name": {"en": en, "vi": vi},
        "aliases": {"en": [], "vi": []},
        "task_labels": {"tcga_nsclc_luad_lusc": label},
    }
    node.update(over)
    return node


def base_kg_dict() -> dict:
    return {
        "kg_schema_version": "1.0",
        "kg_id": "test_corpus",
        "kg_label": "Test graph",
        "ncit_version": "26.08e",
        "vi_review": {
            "status": "STUDENT_REVIEWED",
            "reviewer": "Test Curator",
            "reviewed_at": "2026-10-02",
        },
        "nodes": [
            _subtype(
                "subtype:luad",
                "LUAD",
                "Lung adenocarcinoma",
                "Ung thư biểu mô tuyến phổi",
                aliases={"en": ["Adenocarcinoma of lung"], "vi": []},
            ),
            _subtype(
                "subtype:lusc",
                "LUSC",
                "Lung squamous cell carcinoma",
                "Ung thư biểu mô vảy phổi",
                aliases={"en": ["Squamous carcinoma of lung"], "vi": []},
            ),
            {
                "id": "feature:glandular_growth",
                "type": "HistologicFeature",
                "name": {"en": "Glandular growth pattern", "vi": "Kiểu tăng sinh tuyến"},
                "aliases": {"en": [], "vi": []},
            },
        ],
        "edges": [
            _edge(
                "e:luad.has_feature.glandular_growth",
                "subtype:luad",
                "has_feature",
                "feature:glandular_growth",
            ),
            _edge(
                "e:lusc.has_feature.glandular_growth",
                "subtype:lusc",
                "has_feature",
                "feature:glandular_growth",
            ),
        ],
    }


def _codes(issues) -> set[str]:
    return {issue.code for issue in issues}


def test_minimal_kg_valid(registry):
    graph = KnowledgeGraphFile.model_validate(base_kg_dict())
    assert validate_kg(graph, registry) == []


def test_load_kg_file_roundtrip(registry, tmp_path: Path):
    path = tmp_path / "test.kg.yaml"
    path.write_text(yaml.safe_dump(base_kg_dict(), allow_unicode=True), encoding="utf-8")
    graph = load_kg_file(path)
    assert isinstance(graph, KnowledgeGraphFile)
    assert validate_kg(graph, registry) == []


def test_rule_domain_range(registry):
    data = base_kg_dict()
    data["edges"][0] = _edge(
        "e:glandular_growth.has_feature.luad",
        "feature:glandular_growth",
        "has_feature",
        "subtype:luad",
    )
    graph = KnowledgeGraphFile.model_validate(data)
    assert "domain_range" in _codes(validate_kg(graph, registry))


def test_rule_duplicate_node_id(registry):
    data = base_kg_dict()
    data["nodes"].append(copy.deepcopy(data["nodes"][0]))
    graph = KnowledgeGraphFile.model_validate(data)
    assert "duplicate_node_id" in _codes(validate_kg(graph, registry))


def test_rule_edge_id_format(registry):
    data = base_kg_dict()
    data["edges"][0]["id"] = "not-a-valid-edge-id"
    graph = KnowledgeGraphFile.model_validate(data)
    assert "edge_id_format" in _codes(validate_kg(graph, registry))


def test_rule_node_id_prefix(registry):
    data = base_kg_dict()
    data["nodes"][0]["id"] = "luad"
    data["edges"][0]["source"] = "luad"
    graph = KnowledgeGraphFile.model_validate(data)
    assert "node_id_prefix" in _codes(validate_kg(graph, registry))


def test_kg_issue_ref_aliases_source_id():
    issue = KgIssue("alias_collision", "subtype:a subtype:b", "same_language:pdl1")
    assert issue.ref == "subtype:a subtype:b"
    assert issue.source_id == "subtype:a subtype:b"
    assert tuple(issue) == ("alias_collision", "subtype:a subtype:b", "same_language:pdl1")
    assert kg.ID_PREFIXES["Subtype"] == "subtype:"
    assert kg.RELATIONS["is_a"] == (("Subtype",), ("Subtype",), 1)
