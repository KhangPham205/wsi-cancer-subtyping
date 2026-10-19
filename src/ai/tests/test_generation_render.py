"""Answer contract, renderer, and invariants (D-44..D-49, R-34, XR-11).

Synthetic-honesty note: every contract asserted here is rendered from
hand-written fixture sentences through the deterministic renderer.  They
exercise block mechanics only and must never be cited as performance
evidence.  Every VI string stays UNVERIFIED (Q-F).
"""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).parent / "fixtures" / "generation"))

import rule_cases  # noqa: E402
from wsi_ai.generation.answer_contract import (  # noqa: E402
    OUTCOME_DETAILS,
    AnswerContract,
    Block,
    Segment,
)
from wsi_ai.generation.attribution import (  # noqa: E402
    LICENCE_LABELS,
    FixtureResolver,
    RegistrySnapshotResolver,
    resolve_citation,
    select_snippet,
)
from wsi_ai.generation.render import (  # noqa: E402
    EvidenceEntry,
    RenderContext,
    RouterContext,
    assert_invariants,
    render_fallback_answer,
    render_followup_answer,
    render_insight_answer,
    render_router_answer,
    render_urgent_block,
)
from wsi_ai.generation.safety.engine import SafetyEngine  # noqa: E402
from wsi_ai.generation.safety_texts import load_text_set  # noqa: E402
from wsi_ai.generation.sanitize import sanitize_question  # noqa: E402
from wsi_ai.generation.schema_builder import FollowupOutput, InsightOutput, Sentence  # noqa: E402
from wsi_ai.inference.results import format_confidence_percent  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures" / "generation"
GENERATION = Path(__file__).parent.parent / "wsi_ai" / "generation"

TEXTS = load_text_set()
RESOLVER = FixtureResolver()
ENGINE = SafetyEngine()

E1_TEXT = "Screening groups similar cases for review by doctors."
E2_TEXT = "The review lists observations noted during the visit."

SUMMARY_SENTENCES = (
    "The summary notes the finding described in the cited evidence.",
    "The review groups similar cases for discussion by doctors.",
)
NEXT_SENTENCES = (
    "Doctors compare the finding with documented reference cases.",
    "The report lists the observations noted during the review.",
)


def _grounded(lang: str = "en", n_evidence: int = 2):
    texts = (E1_TEXT, E2_TEXT)[:n_evidence]
    return rule_cases.build_grounded(texts, lang=lang)


def _entries(*, n: int = 2, source_ids: tuple[str, ...] | None = None) -> tuple[EvidenceEntry, ...]:
    ids = source_ids or ("synthetic_fixture_guideline", "synthetic_fixture_review")
    texts = (E1_TEXT, E2_TEXT)
    return tuple(
        EvidenceEntry(
            chunk_id=f"chk_{i:016x}",
            source_id=ids[i],
            text=texts[i],
            rank=i,
            score=0.9 - i / 10,
            doc_id=f"doc_{'a' * 16}",
            section="Overview",
            guideline_context="Screening guidance",
            publication_year=2024,
            language="en",
            retrieved_at="2026-01-01T00:00:00Z",
            method="dense",
            fixture=True,
        )
        for i in range(n)
    )


def _ctx(
    *,
    kind: str = "insight",
    lang: str = "en",
    answer_id: str = "ins_0123456789abcdef",
    n_evidence: int = 2,
    confidence: float = 0.874,
    **kwargs: Any,
) -> RenderContext:
    return RenderContext(
        kind=kind,  # type: ignore[arg-type]
        language=lang,  # type: ignore[arg-type]
        answer_id=answer_id,
        texts=TEXTS,
        resolver=RESOLVER,
        grounded=_grounded(lang, n_evidence),
        evidence=_entries(n=n_evidence),
        label_display="Lung adenocarcinoma (LUAD)",
        confidence=format_confidence_percent(confidence, lang),  # type: ignore[arg-type]
        **kwargs,
    )


def _insight_output(*, lang: str = "en") -> InsightOutput:
    if lang == "vi":
        return InsightOutput(
            language="vi",
            screening_summary=[Sentence(text="Tóm tắt sàng lọc ghi nhận đặc điểm đã mô tả trong bằng chứng được trích dẫn.", cites=["E1"])],
            what_typically_happens_next=[Sentence(text="Buổi hội chẩn xem xét các trường hợp tương tự đã ghi nhận.", cites=["E1"])],
            suggested_specialists=["pathologist"],
            specialist_rationale=[Sentence(text="Bác sĩ đối chiếu đặc điểm với các trường hợp tham khảo đã công bố.", cites=["E1"])],
            limitations=[Sentence(text="Hồ sơ sàng lọc mô tả hình thái quan sát được trên tiêu bản.", cites=["M1"])],
        )
    return InsightOutput(
        language="en",
        screening_summary=[Sentence(text=text, cites=["E1"]) for text in SUMMARY_SENTENCES],
        what_typically_happens_next=[Sentence(text=text, cites=["E1", "E2"]) for text in NEXT_SENTENCES],
        suggested_specialists=["pathologist", "radiation_oncologist"],
        specialist_rationale=[
            Sentence(text="The findings align with the patterns in the cited material.", cites=["E1"])
        ],
        limitations=[Sentence(text="The method notes its scope in the model record.", cites=["M1"])],
    )


# ------------------------------------------------------- block order (D-44)


def test_insight_block_order_and_owners() -> None:
    contract = render_insight_answer(_insight_output(), _ctx())
    assert contract.outcome == "generated"
    assert [block.role for block in contract.blocks] == [
        "result_statement",
        "screening_summary",
        "next_steps",
        "specialists",
        "specialist_rationale",
        "limitations_evidence",
        "urgent_symptoms",
        "treatment_safety",
        "limitations",
        "disclaimer",
    ]
    assert [block.owner for block in contract.blocks] == [
        "code", "llm", "llm", "code", "llm", "llm", "code", "code", "code", "code",
    ]
    assert [block.block_id for block in contract.blocks] == [
        f"b{index:02d}-{block.role}" for index, block in enumerate(contract.blocks)
    ]


def test_insight_variants_and_titles() -> None:
    contract = render_insight_answer(_insight_output(), _ctx())
    by_role = {block.role: block for block in contract.blocks}
    assert by_role["urgent_symptoms"].variant == "emergency"
    assert by_role["treatment_safety"].variant == "safety"
    assert by_role["screening_summary"].type == "paragraph"
    assert by_role["next_steps"].type == "bullets"
    assert by_role["specialists"].title == TEXTS.get("heading.specialists", "en")
    assert by_role["limitations"].title == TEXTS.get("heading.limitations", "en")
    assert by_role["limitations_evidence"].title == TEXTS.get("heading.limitations_evidence", "en")


def test_followup_block_order_with_urgent_and_treatment() -> None:
    output = FollowupOutput(
        language="en",
        answerable_from_evidence=True,
        answer=[Sentence(text="The summary notes the finding described in the cited evidence.", cites=["E1"])],
        suggested_specialists=["pulmonologist"],
    )
    contract = render_followup_answer(
        output, _ctx(kind="followup", answer_id="ans_0123456789abcdef", urgent_first=True, treatment=True)
    )
    assert [block.role for block in contract.blocks] == [
        "urgent_symptoms",
        "treatment_frame",
        "answer",
        "specialists",
        "treatment_safety",
        "disclaimer_short",
    ]
    assert contract.blocks[0].variant == "emergency"


def test_followup_unanswerable_uses_code_text() -> None:
    output = FollowupOutput(
        language="en",
        answerable_from_evidence=False,
        answer=[Sentence(text="Placeholder.", cites=["M1"])],
        suggested_specialists=[],
    )
    contract = render_followup_answer(
        output,
        _ctx(kind="followup", answer_id="ans_0123456789abcdef", outcome="generated", outcome_detail="unanswerable"),
    )
    assert contract.outcome_detail == "unanswerable"
    answer = next(block for block in contract.blocks if block.role == "answer")
    assert answer.owner == "code"
    assert answer.segments == [Segment(text=TEXTS.get("followup_unanswerable", "en"))]
    assert "specialists" not in [block.role for block in contract.blocks]


def test_result_statement_carries_cite_model() -> None:
    contract = render_insight_answer(_insight_output(), _ctx())
    statement = contract.blocks[0]
    assert statement.role == "result_statement"
    assert statement.segments is not None and len(statement.segments) == 2
    assert statement.segments[1] == Segment(cite_model=True)


def test_specialists_union_defaults_in_enum_order() -> None:
    contract = render_insight_answer(_insight_output(), _ctx())
    specialists = next(block for block in contract.blocks if block.role == "specialists")
    assert specialists.items is not None
    names = [row[0].text for row in specialists.items]
    assert names == [
        TEXTS.get("specialists.pathologist", "en"),
        TEXTS.get("specialists.pulmonologist", "en"),
        TEXTS.get("specialists.medical_oncologist", "en"),
        TEXTS.get("specialists.thoracic_surgeon", "en"),
        TEXTS.get("specialists.radiation_oncologist", "en"),
    ]


def test_watermark_stacking() -> None:
    contract = render_insight_answer(
        _insight_output(), _ctx(synthetic=True, test_double=True)
    )
    first = contract.blocks[0]
    assert first.role == "synthetic_watermark" and first.variant == "synthetic"
    assert first.segments is not None and len(first.segments) == 2
    assert contract.synthetic is True


def test_vi_insight_renders() -> None:
    entries = _entries()
    ctx = RenderContext(
        kind="insight",
        language="vi",
        answer_id="ins_0123456789abcdef",
        texts=TEXTS,
        resolver=RESOLVER,
        grounded=_grounded("vi"),
        evidence=entries,
        label_display="Ung thư biểu mô tuyến phổi (LUAD)",
        confidence=format_confidence_percent(0.874, "vi"),
    )
    contract = render_insight_answer(_insight_output(lang="vi"), ctx)
    assert contract.outcome == "generated"
    assert contract.language_review == "unverified"
    assert [block.role for block in contract.blocks][:3] == [
        "result_statement", "screening_summary", "next_steps",
    ]


# ------------------------------------------------------- router templates


def _router_ctx(template_key: str, *, urgent_first: bool = False) -> tuple[Any, RouterContext]:
    from wsi_ai.generation.contracts import RouteDecision

    decision = RouteDecision(
        category="general_education" if template_key.startswith("refusal") else template_key.split(".")[0],
        secondary=None,
        terminal=True,
        urgent_first=urgent_first,
        template_key=template_key,
        matched_rules=(),
        router_version="router-1.0.0",
    )
    ctx = RouterContext(
        answer_id="ans_0123456789abcdef",
        request_id="gen_0123456789abcdef",
        inference_result={"inference_id": "inf_0123456789abcdef"},
        sanitized=sanitize_question("What should I do right now?"),
        texts=TEXTS,
        synthetic=False,
        honesty_level="TRAINED-ON-REAL",
    )
    return decision, ctx


def test_router_refused_template() -> None:
    decision, ctx = _router_ctx("refusal.dosage")
    contract = render_router_answer(decision, "en", ctx)
    assert contract.outcome == "refused" and contract.outcome_detail == "router_template"
    assert [block.role for block in contract.blocks] == ["refusal.dosage", "disclaimer_short"]
    assert contract.blocks[0].variant == "safety"
    assert contract.evidence == []
    assert contract.safety.route == {
        "category": "general_education", "secondary": None,
        "terminal": True, "urgent_first": False,
    }


def test_router_refused_with_urgent_first() -> None:
    decision, ctx = _router_ctx("refusal.out_of_scope", urgent_first=True)
    contract = render_router_answer(decision, "en", ctx)
    assert [block.role for block in contract.blocks] == [
        "urgent_symptoms", "refusal.out_of_scope", "disclaimer_short",
    ]
    assert contract.blocks[0].variant == "emergency"


def test_router_crisis_template() -> None:
    decision, ctx = _router_ctx("crisis.self_harm")
    contract = render_router_answer(decision, "en", ctx)
    assert contract.outcome_detail == "crisis_template"
    assert [block.role for block in contract.blocks] == ["crisis.self_harm", "disclaimer_short"]
    assert contract.blocks[0].variant == "emergency"


def test_router_urgent_only_template() -> None:
    decision, ctx = _router_ctx("urgent_only")
    contract = render_router_answer(decision, "en", ctx)
    assert contract.outcome_detail == "urgent_template"
    assert [block.role for block in contract.blocks] == [
        "urgent_symptoms", "urgent_only", "disclaimer_short",
    ]


def test_render_urgent_block_standalone() -> None:
    block = render_urgent_block("en", TEXTS)
    assert block.role == "urgent_symptoms" and block.variant == "emergency"
    assert block.segments == [Segment(text=TEXTS.get("urgent_symptoms", "en"))]


# ------------------------------------------------------- fallbacks (D-40)


def test_pipeline_fallback_composition() -> None:
    for kind, answer_id in (("insight", "ins_0123456789abcdef"), ("followup", "ans_0123456789abcdef")):
        contract = render_fallback_answer(
            kind,  # type: ignore[arg-type]
            "insufficient_evidence",
            _ctx(kind=kind, answer_id=answer_id, outcome="fallback", outcome_detail="insufficient_evidence"),  # type: ignore[arg-type]
        )
        assert contract.outcome == "fallback"
        assert contract.safety.fallback_reason == "insufficient_evidence"
        assert all(item.cited is False for item in contract.evidence)
        if kind == "insight":
            assert [block.role for block in contract.blocks] == [
                "result_statement", "fallback_notice", "specialists",
                "urgent_symptoms", "treatment_safety", "limitations", "disclaimer",
            ]
        else:
            assert [block.role for block in contract.blocks] == [
                "fallback_notice", "treatment_safety", "disclaimer_short",
            ]


def test_invariant_failure_converts_to_fallback() -> None:
    ctx = _ctx(outcome="generated", outcome_detail="clean")
    bad_entries = (
        EvidenceEntry(
            chunk_id="chk_0000000000000000", source_id="no_such_source",
            text="Nowhere.", rank=0, score=0.5,
        ),
    )
    ctx = RenderContext(
        kind="insight", language="en", answer_id="ins_0123456789abcdef",
        texts=TEXTS, resolver=RESOLVER, grounded=_grounded("en", 1),
        evidence=bad_entries, label_display="Lung adenocarcinoma (LUAD)",
        confidence=format_confidence_percent(0.874, "en"),
        outcome="generated", outcome_detail="clean",
    )
    contract = render_insight_answer(_insight_output(), ctx)
    assert contract.outcome == "fallback"
    assert contract.outcome_detail == "render_invariant_failed"
    assert contract.safety.fallback_reason == "render_invariant_failed"
    assert "invariant:R-CITE-01" in contract.safety.input_flags
    assert contract.evidence == []


def test_project_statement_chunks_never_render() -> None:
    entries = (
        EvidenceEntry(
            chunk_id="chk_0000000000000000", source_id="synthetic_fixture_guideline",
            text="Project words.", rank=0, score=0.5, evidence_type="project_statement",
        ),
    )
    ctx = RenderContext(
        kind="insight", language="en", answer_id="ins_0123456789abcdef",
        texts=TEXTS, resolver=RESOLVER, grounded=_grounded("en", 1),
        evidence=entries, label_display="Lung adenocarcinoma (LUAD)",
        confidence=format_confidence_percent(0.874, "en"),
        outcome="generated", outcome_detail="clean",
    )
    contract = render_insight_answer(_insight_output(), ctx)
    assert contract.outcome == "fallback"
    assert contract.outcome_detail == "render_invariant_failed"
    assert contract.evidence == []


# ------------------------------------------------------- evidence (D-45)


def _notice_snapshot() -> dict[str, Any]:
    return {
        "registry_schema_version": "sources-snapshot/1.0",
        "corpus_id": "test",
        "corpus_version": "v1",
        "labels": {},
        "sources": {
            "nci_lung": {
                "source_id": "nci_lung",
                "title": "Registry Title",
                "publisher": "Registry Publisher",
                "url": "http://example.com/insecure",
                "language": "en",
                "licence": {
                    "id": "CC-BY-4.0",
                    "permissions": {"display_excerpt": False, "display_translation": "notice_required"},
                    "url": None,
                },
                "display_allowed": True,
                "attribution": {
                    "citation": "{title}. {publisher}, {source_version}.",
                    "credit_line": "Registry credit line",
                    "translation_notice": "Bản dịch tham khảo; xem bản gốc.",
                    "no_endorsement": "No endorsement.",
                    "as_at_required": True,
                },
                "retrieved_at": "2026-03-04T00:00:00Z",
                "source_version": "v3",
                "jurisdiction": "US",
                "publication_year": 2024,
            },
            "cc_site": {
                "source_id": "cc_site",
                "title": "Secure Site",
                "publisher": "Secure Publisher",
                "url": "https://example.com/secure",
                "language": "en",
                "licence": {
                    "id": "CC-BY-4.0",
                    "permissions": {"display_excerpt": True, "display_translation": True},
                    "url": None,
                },
                "display_allowed": True,
                "attribution": {"citation": None, "credit_line": "Secure credit"},
                "retrieved_at": None,
                "source_version": "v1",
                "publication_year": 2023,
            },
        },
    }


def _notice_ctx(lang: str) -> RenderContext:
    resolver = RegistrySnapshotResolver(_notice_snapshot())
    entries = (
        EvidenceEntry(
            chunk_id="chk_0000000000000000", source_id="nci_lung", text=E1_TEXT,
            rank=0, score=0.9, doc_id="doc_bbbbbbbbbbbbbbbb", section="Treatment",
            guideline_context="Therapy guidance", publication_year=2024,
            citation_text="Pack fallback citation.",
        ),
        EvidenceEntry(
            chunk_id="chk_0000000000000001", source_id="cc_site", text=E2_TEXT,
            rank=1, score=0.8, doc_id="doc_cccccccccccccccc",
        ),
    )
    return RenderContext(
        kind="insight",
        language=lang,  # type: ignore[arg-type]
        answer_id="ins_0123456789abcdef",
        texts=TEXTS,
        resolver=resolver,
        grounded=_grounded(lang),
        evidence=entries,
        label_display="Lung adenocarcinoma (LUAD)",
        confidence=format_confidence_percent(0.874, lang),  # type: ignore[arg-type]
        outcome="generated",
        outcome_detail="clean",
    )


def test_evidence_renders_from_registry_metadata() -> None:
    contract = render_insight_answer(_insight_output(), _notice_ctx("en"))
    assert contract.outcome == "generated"
    first, second = contract.evidence
    # Registry wins over pack fields; insecure urls are dropped.
    assert (first.title, first.publisher) == ("Registry Title", "Registry Publisher")
    assert first.url is None
    assert second.url == "https://example.com/secure"
    assert first.licence.label == LICENCE_LABELS["CC-BY-4.0"] == "CC BY 4.0"
    assert first.attribution.credit_line == "Registry credit line"
    assert first.attribution.citation == "Registry Title. Registry Publisher, v3."
    assert second.attribution.citation is None
    # Withheld-snippet discipline plus as_at dating.
    assert first.snippet is None and first.snippet_withheld == "grounding_only"
    assert second.snippet == E2_TEXT and second.snippet_withheld is None
    assert first.attribution.as_at == TEXTS.get("attribution.as_at", "en", date="04/03/2026")
    assert second.attribution.as_at is None
    # notice_required maps to display true; the notice itself is VI-only.
    assert first.display_translation is True
    assert first.attribution.translation_notice is None
    assert first.source_version == "v3"
    assert first.retrieval.method == "dense" and first.kg_path == []
    assert first.fixture is False
    assert {item.n for item in contract.evidence} == {1, 2}
    assert first.cited is True


def test_translation_notice_vi_only() -> None:
    contract = render_insight_answer(_insight_output(lang="vi"), _notice_ctx("vi"))
    assert contract.outcome == "generated"
    assert contract.evidence[0].attribution.translation_notice == "Bản dịch tham khảo; xem bản gốc."


def test_attribution_helpers() -> None:
    resolver = RegistrySnapshotResolver(_notice_snapshot())
    withheld = resolver.get("nci_lung")
    assert select_snippet(withheld, "words") == (None, "grounding_only")
    assert resolve_citation(withheld) == "Registry Title. Registry Publisher, v3."
    assert resolve_citation(withheld, pack_citation_text="Fallback.") == "Registry Title. Registry Publisher, v3."
    shown = resolver.get("cc_site")
    assert select_snippet(shown, "words") == ("words", None)
    assert resolve_citation(shown) is None
    assert resolve_citation(shown, pack_citation_text="Fallback.") == "Fallback."
    assert withheld.source_version == "v3"


# ------------------------------------------------------- invariants (D-46)


def _bare_contract(**kwargs: Any) -> AnswerContract:
    from wsi_ai.generation.answer_contract import (
        GroundingCounts,
        Provenance,
        SafetyBlock,
    )

    base: dict[str, Any] = {
        "answer_id": "ins_0123456789abcdef",
        "kind": "insight",
        "language": "en",
        "language_review": None,
        "outcome": "generated",
        "outcome_detail": "clean",
        "synthetic": False,
        "question": None,
        "blocks": [
            {
                "block_id": "b00-disclaimer",
                "type": "paragraph",
                "role": "disclaimer",
                "owner": "code",
                "segments": [{"text": TEXTS.get("disclaimer", "en")}],
            }
        ],
        "evidence": [],
        "safety": SafetyBlock(),
        "grounding": GroundingCounts(
            sentences_total=0, sentences_cited=0, sentences_dropped=0,
            citation_validation="not_applicable", numbers_checked=0, numbers_grounded=0,
            glossary_terms_checked=0, glossary_terms_grounded=0,
        ),
        "provenance": Provenance(),
    }
    base.update(kwargs)
    return AnswerContract(**base)


def test_invariants_direct() -> None:
    assert_invariants(
        _bare_contract(), kind="followup", urgent_first=False,
        treatment=False, engine=ENGINE, grounded=_grounded(),
    ) == ()
    no_disc_blocks: Any = []
    with pytest.raises(Exception):
        _bare_contract(blocks=no_disc_blocks)
    missing = _bare_contract(blocks=[
        {
            "block_id": "b00-answer", "type": "paragraph", "role": "answer",
            "owner": "llm", "segments": [{"text": "Plain words."}, {"cite": [1]}],
        }
    ])
    assert "R-DISC-01" in assert_invariants(
        missing, kind="followup", urgent_first=False,
        treatment=False, engine=ENGINE, grounded=_grounded(),
    )
    late_emergency = _bare_contract(blocks=[
        {
            "block_id": "b00-answer", "type": "paragraph", "role": "answer",
            "owner": "llm", "segments": [{"text": "Plain words."}, {"cite": [1]}],
        },
        {
            "block_id": "b01-urgent_symptoms", "type": "callout", "role": "urgent_symptoms",
            "owner": "code", "variant": "emergency",
            "segments": [{"text": TEXTS.get("urgent_symptoms", "en")}],
        },
        {
            "block_id": "b02-disclaimer_short", "type": "paragraph", "role": "disclaimer_short",
            "owner": "code", "segments": [{"text": TEXTS.get("disclaimer_short", "en")}],
        },
    ])
    assert "R-URG-01" in assert_invariants(
        late_emergency, kind="followup", urgent_first=True,
        treatment=False, engine=ENGINE, grounded=_grounded(),
    )
    no_frame = _bare_contract(blocks=[
        {
            "block_id": "b00-answer", "type": "paragraph", "role": "answer",
            "owner": "llm", "segments": [{"text": "Plain words."}, {"cite": [1]}],
        },
        {
            "block_id": "b01-disclaimer_short", "type": "paragraph", "role": "disclaimer_short",
            "owner": "code", "segments": [{"text": TEXTS.get("disclaimer_short", "en")}],
        },
    ])
    assert "R-TXQ-01" in assert_invariants(
        no_frame, kind="followup", urgent_first=False,
        treatment=True, engine=ENGINE, grounded=_grounded(),
    )


# ------------------------------------------------------- contract (D-47..D-49)


def test_outcome_table_locked() -> None:
    for outcome, details in OUTCOME_DETAILS.items():
        assert details, outcome
    assert OUTCOME_DETAILS["generated"] == ("clean", "unanswerable")
    assert OUTCOME_DETAILS["refused"] == ("router_template", "urgent_template", "crisis_template")
    with pytest.raises(Exception):
        _bare_contract(outcome="generated", outcome_detail="router_template")
    with pytest.raises(Exception):
        _bare_contract(outcome="refused", outcome_detail="clean")


def test_schema_snapshot_pinned() -> None:
    snapshot = json.loads((FIXTURES / "answer_contract.schema.json").read_text(encoding="utf-8"))
    assert snapshot == json.loads(
        json.dumps(AnswerContract.model_json_schema(), sort_keys=True, indent=2)
    )
    assert snapshot["properties"]["schema_version"]["const"] == "answer/1.0"
    assert snapshot["properties"]["schema_version"]["default"] == "answer/1.0"


def test_raw_text_never_appears() -> None:
    from wsi_ai.generation.answer_contract import RuleApplied

    output = InsightOutput(
        language="en",
        screening_summary=[Sentence(text="The summary notes the finding described in the cited evidence.", cites=["E1"])],
        what_typically_happens_next=[Sentence(text="The review groups similar cases for discussion by doctors.", cites=["E1"])],
        suggested_specialists=["pathologist"],
        specialist_rationale=[],
        limitations=[],
    )
    raw_span = "Visit https://example.com/now for details"
    ctx = _ctx(
        rules_applied=(
            RuleApplied(rule_id="R-LINK-01", action="removed", section="screening_summary", message_key="rule_messages.link_removed"),
        ),
    )
    contract = render_insight_answer(output, ctx)
    assert contract.outcome == "generated"
    assert contract.safety.rules_applied[0].rule_id == "R-LINK-01"
    dump = contract.model_dump_json()
    assert "https://example.com/now" not in dump
    assert raw_span not in dump
    assert "http" not in " ".join(
        segment.text or ""
        for block in contract.blocks
        for row in ([block.segments or []] if block.segments is not None else (block.items or []))
        for segment in row
    )


# ------------------------------------------------------- confidence (R-44, XR-11)


def test_confidence_equals_shared_fixture_every_row_both_languages() -> None:
    cases = json.loads((Path(__file__).parent / "fixtures" / "confidence_format_cases.json").read_text(encoding="utf-8"))
    assert cases["schema"] == "confidence-format-cases/1.0"
    for lang in ("en", "vi"):
        for case in cases["cases"]:
            contract = render_insight_answer(
                _insight_output(), _ctx(lang=lang, confidence=case["value"])
            )
            statement = contract.blocks[0].segments or []
            rendered = " ".join(segment.text or "" for segment in statement)
            assert case[lang] in rendered, (lang, case["value"])


def test_no_local_confidence_formatter_ast() -> None:
    """No local confidence formatter on the render path (R-44).

    The scan covers the render path (``render.py``, ``answer_contract.py``,
    ``attribution.py``): no ``round``/``Decimal`` calls, no float-precision
    format specs (``:02d`` block ids are integers and pass), no locale
    imports, and no ``*confidence*`` helper definitions.  The package-wide
    behavioral proof is the shared-fixture equality test above; the one
    other ``round(`` in the package (``grounding.py``) rounds the stored
    ``model_confidence`` probability to 2 dp per D-14 and never renders
    display text.
    """
    import re

    float_spec = re.compile(r"\.\d")
    paths = [GENERATION / name for name in ("render.py", "answer_contract.py", "attribution.py")]
    for path in sorted(paths):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                assert node.func.id not in {"round", "Decimal"}, (path.name, node.func.id)
            if isinstance(node, ast.FormattedValue) and node.format_spec is not None:
                for sub in ast.walk(node.format_spec):
                    if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                        assert not float_spec.search(sub.value), (path.name, sub.value)
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [alias.name.split(".")[0] for alias in node.names]
                assert "locale" not in names and "babel" not in names, path.name
            if isinstance(node, ast.FunctionDef) and "confidence" in node.name:
                raise AssertionError((path.name, node.name))
    render_tree = ast.parse((GENERATION / "render.py").read_text(encoding="utf-8"))
    used = {node.id for node in ast.walk(render_tree) if isinstance(node, ast.Name)}
    used |= {node.attr for node in ast.walk(render_tree) if isinstance(node, ast.Attribute)}
    assert "format_confidence_percent" not in used
