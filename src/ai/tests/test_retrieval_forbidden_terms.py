"""Confidence band rule and the EN/VI forbidden-term grid (D-17, D-18, RET-01).

Covers the full confidence grid (value × calibrated × label × intent), the
positive detector controls in EN/VI/stripped forms, the fixed-facet staging
exception, and clean label display strings.
"""

from __future__ import annotations

import pytest

from test_retrieval_query_formulation import TASK_ID, _context, _formulate, _request

LABELS = [
    (TASK_ID, "LUAD"),
    (TASK_ID, "LUSC"),
    ("synthetic_task", "synthetic_a"),
    ("synthetic_task", "synthetic_b"),
]
VALUES = [0.50, 0.65, 0.69, 0.70, 0.90, 0.99]
QUESTION = "What does TTF-1 staining show?"


def _grid_request(task_id, label, intent, value, calibrated):
    fields = {"task_id": task_id, "predicted_label": label, "intent": intent}
    if intent == "follow_up":
        fields["question"] = QUESTION
    if value is not None:
        fields["confidence"] = {"value": value, "calibrated": calibrated}
    return _request(**fields)


@pytest.mark.parametrize("value", VALUES)
@pytest.mark.parametrize("calibrated", [True, False])
@pytest.mark.parametrize("task_label", LABELS)
@pytest.mark.parametrize("intent", ["summary", "next_steps", "follow_up"])
def test_confidence_derived_text_has_no_forbidden_terms_en_vi(
    value: float, calibrated: bool, task_label: tuple[str, str], intent: str
) -> None:
    from wsi_ai.retrieval.forbidden_terms import find_forbidden_term

    task_id, label = task_label
    plan = _formulate(_grid_request(task_id, label, intent, value, calibrated))
    if calibrated and value is not None:
        assert plan.band == ("low" if value < 0.70 else "high")
    else:
        assert plan.band is None
    for query in plan.queries:
        if query.origin == "confidence":
            assert find_forbidden_term(query.text) is None


def test_detector_positive_controls_en_vi_stripped() -> None:
    from wsi_ai.retrieval.forbidden_terms import (
        FORBIDDEN_EN,
        FORBIDDEN_VI,
        FORBIDDEN_VI_STRIPPED,
        check_clean,
        find_forbidden_term,
    )
    from wsi_ai.retrieval.errors import QueryFormulationError

    for term in FORBIDDEN_EN:
        assert find_forbidden_term(f"contains {term} here") == term
        assert find_forbidden_term(f"CONTAINS {term.upper()} HERE") == term
    for term in FORBIDDEN_VI:
        assert find_forbidden_term(f"liên quan {term} ở đây") is not None
    for stripped in FORBIDDEN_VI_STRIPPED:
        # Any hit counts: "giai doan cuoi" also contains "giai doan".
        assert find_forbidden_term(f"lien quan {stripped} o day") is not None
    assert find_forbidden_term("distinguishing LUAD from LUSC: immunohistochemistry panel") is None
    assert find_forbidden_term("TTF-1 positive nuclei on routine review") is None
    with pytest.raises(QueryFormulationError):
        check_clean("advanced disease wording", scope="confidence")
    # Word boundaries: "staging" must not fire inside "upstaging".
    assert find_forbidden_term("tumour upstaging noted") is None


def test_staging_allowed_only_in_fixed_facets() -> None:
    from wsi_ai.retrieval.errors import QueryFormulationError
    from wsi_ai.retrieval.forbidden_terms import check_clean, find_forbidden_term

    plan = _formulate(_request(intent="next_steps"))
    staging = next(q for q in plan.queries if q.facet_id == "staging")
    assert "staging evaluation" in staging.text
    assert staging.origin == "template"
    # The matcher flags the word itself: only the scope keeps the facet legal.
    assert find_forbidden_term(staging.text) == "staging"
    with pytest.raises(QueryFormulationError):
        check_clean(staging.text, scope="confidence")


def test_label_display_strings_clean() -> None:
    from wsi_ai.retrieval.forbidden_terms import find_forbidden_term
    from wsi_ai.retrieval.knowledge_io import load_kg_file
    from test_retrieval_query_formulation import FIXTURE

    kg_file = load_kg_file(FIXTURE)
    for node in kg_file.nodes:
        if node.type != "Subtype":
            continue
        for text in [node.name.en, node.name.vi, *node.aliases.en, *node.aliases.vi]:
            assert find_forbidden_term(text) is None, text


def test_tainted_label_raises() -> None:
    from wsi_ai.knowledge.kg import Edge, KnowledgeGraphFile, Node
    from wsi_ai.retrieval.errors import QueryFormulationError
    from wsi_ai.retrieval.kg_runtime import load_kg

    quote = "SYNTHETIC TEST TEXT — not medical guidance. Tainted probe label quote here now."
    kg_file = KnowledgeGraphFile(
        kg_schema_version="1.0",
        kg_id="synthetic_tainted",
        kg_label="tainted",
        ncit_version="26.08e",
        vi_review={"status": "STUDENT_REVIEWED", "reviewer": "T", "reviewed_at": "2026-10-19"},
        nodes=[
            Node(
                id="subtype:tainted",
                type="Subtype",
                name={"en": "Advanced probe subtype", "vi": "Phân nhóm thăm dò"},
                task_labels={TASK_ID: "TAINTED"},
            ),
            Node(
                id="feature:glandular",
                type="HistologicFeature",
                name={"en": "Gland formation", "vi": "Cấu trúc tuyến"},
            ),
        ],
        edges=[
            Edge(
                id="e:tainted.has_feature.glandular",
                source="subtype:tainted",
                relation="has_feature",
                target="feature:glandular",
                evidence=[{"source_id": "synthetic_guideline_a", "quote": quote}],
                curated_by="Test Curator",
                status="active",
            ),
        ],
    )
    templates, _, alias_index, config = _context()
    with pytest.raises(QueryFormulationError):
        _formulate(
            _request(predicted_label="TAINTED"), templates, load_kg(kg_file), alias_index, config
        )


def test_band_change_only_changes_facet_set() -> None:
    low = _formulate(_request(confidence={"value": 0.69, "calibrated": True}))
    high = _formulate(_request(confidence={"value": 0.70, "calibrated": True}))
    assert low.plan_sha256 != high.plan_sha256
    low_rest = [q.to_dict() for q in low.queries if q.facet_id != "differential"]
    high_rest = [q.to_dict() for q in high.queries]
    assert low_rest == high_rest
