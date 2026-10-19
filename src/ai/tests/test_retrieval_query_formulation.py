"""Deterministic formulation qf-1.0.0 (D-14, D-16, D-17, D-19, RET-01).

Covers cross-process plan-hash equality, kg term sort/cap, empty-expansion
trim, unmapped labels, follow-up question rules, the anchor drop, language
invariance, question NFC/cap and the no-patient-fields rejection.
"""

from __future__ import annotations

import subprocess
import sys
import unicodedata
from pathlib import Path

import pytest

AI_ROOT = Path(__file__).resolve().parents[1]
FIXTURE = (
    AI_ROOT / "wsi_ai" / "retrieval" / "testing" / "corpus" / "kg" / "synthetic.kg.yaml"
)
TASK_ID = "tcga_nsclc_luad_lusc"


def _context():
    from wsi_ai.knowledge.payload import TOPICS
    from wsi_ai.retrieval.config import RetrieverConfig
    from wsi_ai.retrieval.kg_runtime import load_kg
    from wsi_ai.retrieval.knowledge_io import kg_relation_names, load_kg_file
    from wsi_ai.retrieval.linking import AliasIndex
    from wsi_ai.retrieval.templates import QueryTemplates

    templates = QueryTemplates.load(
        AI_ROOT.parents[1] / "knowledge" / "queries" / "templates.yaml",
        topics=TOPICS,
        relation_names=kg_relation_names(),
    )
    kg = load_kg(FIXTURE)
    alias_index = AliasIndex.build(load_kg_file(FIXTURE))
    return templates, kg, alias_index, RetrieverConfig()


def _request(**overrides):
    from wsi_ai.retrieval.request import RetrievalRequest

    fields = {"task_id": TASK_ID, "predicted_label": "LUAD", "intent": "summary"}
    fields.update(overrides)
    return RetrievalRequest(**fields)


def _formulate(req, templates=None, kg=None, alias_index=None, config=None):
    from wsi_ai.retrieval.query_formulation import formulate

    ctx = _context()
    return formulate(
        req,
        kg if kg is not None else ctx[1],
        alias_index if alias_index is not None else ctx[2],
        templates if templates is not None else ctx[0],
        config if config is not None else ctx[3],
    )


def test_plan_hash_deterministic_across_processes() -> None:
    code = (
        "import sys; sys.path.insert(0, %r); "
        "from test_retrieval_query_formulation import _context, _request, _formulate; "
        "templates, kg, alias_index, config = _context(); "
        "plan = _formulate(_request(), templates, kg, alias_index, config); "
        "print(plan.plan_sha256)"
    ) % str(AI_ROOT / "tests")
    env = {"PATH": "/usr/bin:/bin", "PYTHONPATH": str(AI_ROOT)}
    first = subprocess.run(
        [sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120
    )
    assert first.returncode == 0, first.stderr[-2000:]
    second = subprocess.run(
        [sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120
    )
    assert second.returncode == 0, second.stderr[-2000:]
    assert first.stdout.strip() == second.stdout.strip()
    assert len(first.stdout.strip()) == 64


def test_kg_terms_sorted_capped_8() -> None:
    from wsi_ai.knowledge.kg import Edge, KnowledgeGraphFile, Node
    from wsi_ai.retrieval.kg_runtime import load_kg

    quote = "SYNTHETIC TEST TEXT — not medical guidance. Probe feature number zero here."
    nodes = [
        Node(
            id="subtype:probe",
            type="Subtype",
            name={"en": "Probe subtype", "vi": "Phân nhóm thăm dò"},
            task_labels={TASK_ID: "PROBE"},
        )
    ]
    edges = []
    for pos in range(10):
        nodes.append(
            Node(
                id=f"feature:f{pos:02d}",
                type="HistologicFeature",
                name={"en": f"Probe feature {pos:02d}", "vi": f"Đặc điểm thăm dò {pos:02d}"},
            )
        )
        edges.append(
            Edge(
                id=f"e:probe.has_feature.f{pos:02d}",
                source="subtype:probe",
                relation="has_feature",
                target=f"feature:f{pos:02d}",
                priority=1 if pos % 2 else 3,
                evidence=[{"source_id": "synthetic_guideline_a", "quote": quote}],
                curated_by="Test Curator",
                status="active",
            )
        )
    kg_file = KnowledgeGraphFile(
        kg_schema_version="1.0",
        kg_id="synthetic_probe",
        kg_label="probe",
        ncit_version="26.08e",
        vi_review={"status": "STUDENT_REVIEWED", "reviewer": "T", "reviewed_at": "2026-10-19"},
        nodes=nodes,
        edges=edges,
    )
    kg = load_kg(kg_file)
    templates, _, alias_index, config = _context()
    plan = _formulate(
        _request(predicted_label="PROBE"), templates, kg, alias_index, config
    )
    morphology = next(q for q in plan.queries if q.facet_id == "morphology")
    assert len(morphology.kg_terms) == 8
    expected = [f"Probe feature {pos:02d}" for pos in (1, 3, 5, 7, 9, 0, 2, 4)]
    assert list(morphology.kg_terms) == expected


def test_empty_kg_placeholder_trimmed() -> None:
    plan = _formulate(_request(task_id="synthetic_task", predicted_label="synthetic_b"))
    confirmation = next(q for q in plan.queries if q.facet_id == "confirmation")
    assert list(confirmation.kg_terms) == []
    assert not confirmation.text.endswith(": ")
    assert not confirmation.text.endswith("; ")
    assert ": ;" not in confirmation.text
    assert "  " not in confirmation.text
    assert confirmation.text == (
        "how a pathologist confirms Synthetic squamous subtype"
        "; immunohistochemistry"
    )


def test_label_unmapped_task_unsupported() -> None:
    from wsi_ai.retrieval.errors import TaskUnsupportedError

    with pytest.raises(TaskUnsupportedError):
        _formulate(_request(predicted_label="NOPE"))
    with pytest.raises(TaskUnsupportedError):
        _formulate(_request(task_id="unknown_task_xyz"))


def test_uncalibrated_adds_no_facet() -> None:
    plan = _formulate(_request())
    assert plan.band is None
    assert [q.facet_id for q in plan.queries] == ["definition", "morphology", "confirmation"]
    plan = _formulate(
        _request(confidence={"value": 0.55, "calibrated": False}),
    )
    assert plan.band is None
    assert "differential" not in [q.facet_id for q in plan.queries]


def test_calibrated_low_adds_differential_only() -> None:
    plan = _formulate(_request(confidence={"value": 0.60, "calibrated": True}))
    assert plan.band == "low"
    assert [q.facet_id for q in plan.queries] == [
        "definition",
        "morphology",
        "confirmation",
        "differential",
    ]
    assert plan.queries[3].origin == "confidence"
    high = _formulate(_request(confidence={"value": 0.90, "calibrated": True}))
    assert high.band == "high"
    assert "differential" not in [q.facet_id for q in high.queries]


def test_value_only_changes_band() -> None:
    low = _formulate(_request(confidence={"value": 0.69, "calibrated": True}))
    high = _formulate(_request(confidence={"value": 0.71, "calibrated": True}))
    assert low.band == "low"
    assert high.band == "high"
    assert low.plan_sha256 != high.plan_sha256
    low_ids = [q.facet_id for q in low.queries]
    high_ids = [q.facet_id for q in high.queries]
    assert [fid for fid in low_ids if fid != "differential"] == high_ids


def test_followup_requires_question() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        _request(intent="follow_up")


def test_summary_rejects_question() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        _request(question="Is this LUAD?")


def test_followup_question_plus_anchor() -> None:
    plan = _formulate(_request(intent="follow_up", question="Is TTF-1 positive here?"))
    assert plan.band is None
    assert [(q.facet_id, q.origin) for q in plan.queries] == [
        ("question", "question"),
        ("anchor", "anchor"),
    ]
    assert plan.linked_entities
    assert all(entity.node_id == "marker:ttf1" for entity in plan.linked_entities)
    assert [seed.node_id for seed in plan.seeds] == ["marker:ttf1", "subtype:luad"]
    assert [seed.seed_rank for seed in plan.seeds] == [0, 1]
    assert plan.filter["topics"] is None


def test_followup_no_link_no_anchor() -> None:
    plan = _formulate(_request(intent="follow_up", question="What day is surgery scheduled?"))
    assert plan.linked_entities == ()
    assert [(q.facet_id, q.origin) for q in plan.queries] == [("question", "question")]
    assert [seed.node_id for seed in plan.seeds] == ["subtype:luad"]


def test_output_language_does_not_change_plan() -> None:
    en = _formulate(_request(output_language="en"))
    vi = _formulate(_request(output_language="vi"))
    assert en.plan_sha256 == vi.plan_sha256
    assert en.to_dict() == vi.to_dict()


def test_question_nfc_and_capped() -> None:
    from wsi_ai.retrieval.linking import normalize_question

    raw = unicodedata.normalize("NFD", "Đánh giá TTF-1 và PD-L1?")
    plan = _formulate(_request(intent="follow_up", question=raw))
    question = next(q for q in plan.queries if q.origin == "question")
    assert question.text == unicodedata.normalize("NFC", raw.strip())
    assert question.text == normalize_question(raw).text
    long_plan = _formulate(_request(intent="follow_up", question="word " * 500))
    long_question = next(q for q in long_plan.queries if q.origin == "question")
    assert len(long_question.text) == 1000


def test_no_patient_fields_accepted() -> None:
    from pydantic import ValidationError

    for extra in (
        {"patient_id": "TCGA-01"},
        {"stage": "III"},
        {"path": "/data/x.svs"},
        {"slide_id": "slide_0123456789abcdef"},
        {"inference_id": "inf_0123456789abcdef"},
    ):
        with pytest.raises(ValidationError):
            _request(**extra)
