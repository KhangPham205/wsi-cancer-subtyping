"""Template validation for qf-1.0.0 (D-15, RET-01).

Loads the repo ``knowledge/queries/templates.yaml`` through the strict
validator and pins rejection of unknown placeholders, relations and
topics plus label-override application by facet id.
"""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
TEMPLATES_PATH = REPO_ROOT / "knowledge" / "queries" / "templates.yaml"


def _load_topics_and_relations():
    from wsi_ai.knowledge.payload import TOPICS
    from wsi_ai.retrieval.knowledge_io import kg_relation_names

    return TOPICS, kg_relation_names()


def _repo_templates():
    from wsi_ai.retrieval.templates import QueryTemplates

    topics, relations = _load_topics_and_relations()
    return QueryTemplates.load(TEMPLATES_PATH, topics=topics, relation_names=relations)


def _repo_mapping():
    return yaml.safe_load(TEMPLATES_PATH.read_bytes())


def test_repo_templates_validate() -> None:
    templates = _repo_templates()
    assert templates.schema_version == "query-templates/1.0"
    assert templates.qf_version == "qf-1.0.0"
    assert len(templates.sha256) == 64
    assert set(templates.intents) == {"summary", "next_steps", "follow_up"}
    assert templates.label_overrides == {}
    assert templates.confidence["low_band_max"] == 0.70


def test_unknown_placeholder_rejected() -> None:
    from wsi_ai.retrieval.errors import QueryFormulationError
    from wsi_ai.retrieval.templates import QueryTemplates

    topics, relations = _load_topics_and_relations()
    data = _repo_mapping()
    hacked = copy.deepcopy(data)
    hacked["intents"]["summary"]["facets"][0]["t"] = "{label_en}: {kg.unknown_relation}"
    with pytest.raises(QueryFormulationError):
        QueryTemplates.from_mapping(hacked, topics=topics, relation_names=relations)
    hacked = copy.deepcopy(data)
    hacked["intents"]["summary"]["facets"][0]["t"] = "{label_en}: {mystery}"
    with pytest.raises(QueryFormulationError):
        QueryTemplates.from_mapping(hacked, topics=topics, relation_names=relations)


def test_unknown_relation_or_topic_rejected() -> None:
    from wsi_ai.retrieval.errors import QueryFormulationError
    from wsi_ai.retrieval.templates import QueryTemplates

    topics, relations = _load_topics_and_relations()
    data = _repo_mapping()
    hacked = copy.deepcopy(data)
    hacked["intents"]["summary"]["relations"]["not_a_relation"] = 1
    with pytest.raises(QueryFormulationError):
        QueryTemplates.from_mapping(hacked, topics=topics, relation_names=relations)
    hacked = copy.deepcopy(data)
    hacked["intents"]["summary"]["topics"] = ["overview", "not_a_topic"]
    with pytest.raises(QueryFormulationError):
        QueryTemplates.from_mapping(hacked, topics=topics, relation_names=relations)
    hacked = copy.deepcopy(data)
    hacked["relation_priority"]["not_a_relation"] = 1
    with pytest.raises(QueryFormulationError):
        QueryTemplates.from_mapping(hacked, topics=topics, relation_names=relations)


def test_label_overrides_apply() -> None:
    from wsi_ai.retrieval.templates import QueryTemplates

    topics, relations = _load_topics_and_relations()
    data = _repo_mapping()
    hacked = copy.deepcopy(data)
    hacked["label_overrides"] = {
        "LUAD": {
            "summary": {
                "facets": [
                    {"id": "morphology", "w": 0.5, "t": "{label_en} overridden morphology: {kg.has_feature}"},
                    {"id": "extra", "w": 0.3, "t": "{label_en} extra facet"},
                ]
            }
        }
    }
    templates = QueryTemplates.from_mapping(hacked, topics=topics, relation_names=relations)
    facets = templates.facets_for("summary", "LUAD")
    by_id = {facet["id"]: facet for facet in facets}
    assert by_id["morphology"]["w"] == 0.5
    assert by_id["extra"]["w"] == 0.3
    assert [facet["id"] for facet in facets] == ["definition", "morphology", "confirmation", "extra"]
    plain = templates.facets_for("summary", "LUSC")
    assert [facet["id"] for facet in plain] == ["definition", "morphology", "confirmation"]


def test_templates_sha_pinned_to_qf_version() -> None:
    first = _repo_templates()
    second = _repo_templates()
    assert first.sha256 == second.sha256
    assert first.qf_version == "qf-1.0.0"
