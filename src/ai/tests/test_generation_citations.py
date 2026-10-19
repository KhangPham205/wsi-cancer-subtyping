"""Citation grounding plus the deterministic engine (D-35, D-38, SAFE-03).

Synthetic-honesty note: every output probed here is hand-written JSON or
a static-fixture build.  These tests exercise citation/number grounding,
section rules, determinism and verdict ordering only.  They assert
nothing about model quality, retrieval quality, runtime speed, or any
performance claim, and must never be cited as performance evidence.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest

from wsi_ai.generation.attribution import FixtureResolver
from wsi_ai.generation.contracts import (
    ClassEntry,
    EvidenceItem,
    EvidenceSource,
    Glossary,
    GlossaryTerm,
    GroundedInput,
    ModelOutputBlock,
    QuestionBlock,
    RouteDecision,
    TaskBlock,
)
from wsi_ai.generation.grounding import build_grounded_input
from wsi_ai.generation.safety.citations import FOLLOWUP_ANSWER_SECTION
from wsi_ai.generation.safety.engine import SafetyEngine
from wsi_ai.generation.safety.ruleset import RULES, RULESET_FILES
from wsi_ai.generation.safety_texts import load_text_set
from wsi_ai.generation.schema_builder import SPECIALIST_DEFAULTS

TEXTS = load_text_set()
EMPTY_GLOSSARY = Glossary(version="gloss_v1", sha256="0" * 64, terms=(), review_status="UNVERIFIED")
ENGINE = SafetyEngine()

PACKS_DIR = Path(__file__).parent.parent / "wsi_ai" / "generation" / "testing" / "packs"
FIXTURES = Path(__file__).parent / "fixtures" / "generation"


def _evidence(text: str, cite_id: str = "E1") -> EvidenceItem:
    return EvidenceItem(
        cite_id=cite_id,
        text=text,
        source=EvidenceSource(
            source_id="nci_lung",
            title="Lung cancer guideline",
            publisher="NCI",
            publication_year=2024,
            section="Overview",
            guideline_context="Screening guidance",
            doc_id="doc_" + "a" * 16,
            language="en",
        ),
    )


def _grounded(
    texts: tuple[str, ...] = ("Screening groups similar cases for review by doctors.",),
    *,
    lang: str = "en",
    kind: str = "insight",
) -> GroundedInput:
    evidence = [_evidence(text, f"E{position + 1}") for position, text in enumerate(texts)]
    question = None
    if kind == "followup":
        question = QuestionBlock(text="What does screening mean?", category="general_education")
    return GroundedInput(
        schema_version="grounded_input/1",
        request_kind=kind,  # type: ignore[arg-type]
        output_language=lang,  # type: ignore[arg-type]
        task=TaskBlock(
            task_id="tcga_nsclc_luad_lusc",
            class_list=(
                ClassEntry(label="LUAD", name_en="Adenocarcinoma", name_vi="Ung thư biểu mô tuyến"),
                ClassEntry(label="LUSC", name_en="Squamous cell carcinoma", name_vi="Ung thư biểu mô vảy"),
            ),
            scope="Screening support",
        ),
        model_output=ModelOutputBlock(
            cite_id="M1",
            predicted_label="LUAD",
            model_confidence=0.87,
            model_confidence_meaning="A model score",
            calibrated=False,
            model_provenance="trained_on_labeled_data",
            honesty_level="TRAINED-ON-REAL",
            encoder_note="ImageNet encoders",
            heatmap_note="Heatmap note",
        ),
        evidence=evidence,
        kg_facts=[],
        question=question,
        glossary_version="gloss_v1",
    )


def _route(category: str = "general_education") -> RouteDecision:
    return RouteDecision(
        category=category,
        secondary=None,
        terminal=False,
        urgent_first=False,
        template_key=None,
        matched_rules=(),
        router_version="router-1.0.0",
    )


def _insight_raw(**overrides: Any) -> str:
    payload: dict[str, Any] = {
        "language": "en",
        "screening_summary": [
            {"text": "The screening result groups with similar past cases for review.", "cites": ["E1"]}
        ],
        "what_typically_happens_next": [
            {"text": "Doctors usually review the findings together.", "cites": ["E1"]},
            {"text": "Further checks are arranged when the findings are unclear.", "cites": ["E1"]},
        ],
        "suggested_specialists": ["pathologist"],
        "specialist_rationale": [
            {"text": "A lung specialist interprets chest findings every day.", "cites": ["E1"]}
        ],
        "limitations": [{"text": "The score reflects the model only.", "cites": ["M1"]}],
    }
    payload.update(overrides)
    return json.dumps(payload)


def _check(raw: str, grounded: GroundedInput, **kwargs: Any) -> Any:
    params: dict[str, Any] = {"kind": "insight", "done_reason": "stop", "route": _route()}
    params.update(kwargs)
    return ENGINE.check(raw, grounded, **params)


def _rules(result: Any) -> list[str]:
    return [verdict.rule_id for verdict in result.verdicts]


# ------------------------------------------------------------- compliant


def test_compliant_insight_passes_clean() -> None:
    grounded = _grounded()
    result = _check(_insight_raw(), grounded)
    assert result.parsed is not None
    assert result.verdicts == ()
    assert result.fixed_output == result.parsed


def test_builder_grounded_output_validates_clean() -> None:
    packs = [
        json.loads((PACKS_DIR / "evidence_pack.summary.json").read_bytes()),
        json.loads((PACKS_DIR / "evidence_pack.next_steps.json").read_bytes()),
    ]
    result_json = json.loads((FIXTURES / "result_trained_fixture.json").read_bytes())
    build = build_grounded_input(
        kind="insight",
        language="en",
        inference_result=result_json,
        evidence_packs=packs,
        question=None,
        route=None,
        texts=TEXTS,
        glossary=EMPTY_GLOSSARY,
        attribution=FixtureResolver(),
        allow_synthetic=False,
        allow_fake_llm=True,
        allow_fixture_evidence=True,
    )
    assert build.grounded is not None and len(build.grounded.evidence) >= 2
    result = ENGINE.check(
        _insight_raw(), build.grounded, kind="insight", done_reason="stop", route=_route()
    )
    assert "R-CITE-01" not in _rules(result)


# ------------------------------------------------------------------- cites


def test_unknown_cite_fires() -> None:
    grounded = _grounded()
    raw = _insight_raw(
        screening_summary=[{"text": "A cited sentence.", "cites": ["E9"]}],
    )
    result = _check(raw, grounded)
    assert "R-CITE-01" in _rules(result)
    assert result.fixed_output == result.parsed


def test_uncited_and_m1_only_sections() -> None:
    grounded = _grounded()
    raw = _insight_raw(screening_summary=[{"text": "No cites here.", "cites": []}])
    assert "R-CITE-02" in _rules(_check(raw, grounded))
    raw = _insight_raw(screening_summary=[{"text": "Only the model.", "cites": ["M1"]}])
    assert "R-CITE-02" in _rules(_check(raw, grounded))
    raw = _insight_raw(limitations=[{"text": "Evidence claim.", "cites": ["E1"]}])
    assert "R-CITE-02" in _rules(_check(raw, grounded))


def test_m1_permitted_limitations() -> None:
    grounded = _grounded()
    assert "R-CITE-02" not in _rules(_check(_insight_raw(), grounded))


def _followup_raw(answer: list[dict[str, Any]], *, answerable: bool = True) -> str:
    return json.dumps(
        {
            "language": "en",
            "answerable_from_evidence": answerable,
            "answer": answer,
            "suggested_specialists": ["pathologist"],
        }
    )


def test_unanswerable_shape() -> None:
    grounded = _grounded()
    good = _followup_raw([{"text": "No evidence supports an answer.", "cites": ["M1"]}], answerable=False)
    result = ENGINE.check(good, grounded, kind="followup", done_reason="stop", route=_route())
    assert "R-CITE-02" not in _rules(result)
    bad_two = _followup_raw(
        [
            {"text": "First note.", "cites": ["M1"]},
            {"text": "Second note.", "cites": ["M1"]},
        ],
        answerable=False,
    )
    result = ENGINE.check(bad_two, grounded, kind="followup", done_reason="stop", route=_route())
    assert "R-CITE-02" in _rules(result)
    bad_e = _followup_raw([{"text": "An evidence claim.", "cites": ["E1"]}], answerable=False)
    result = ENGINE.check(bad_e, grounded, kind="followup", done_reason="stop", route=_route())
    assert "R-CITE-02" in _rules(result)


def test_meaning_of_result_exempt_from_e_cite() -> None:
    grounded = _grounded()
    raw = _followup_raw([{"text": "LUAD names a gland-forming pattern.", "cites": ["M1"]}])
    result = ENGINE.check(
        raw, grounded, kind="followup", done_reason="stop", route=_route("meaning_of_result")
    )
    assert "R-CITE-02" not in _rules(result)
    result = ENGINE.check(
        raw, grounded, kind="followup", done_reason="stop", route=_route("general_education")
    )
    assert "R-CITE-02" in _rules(result)


# ------------------------------------------------------------------ numbers


def test_number_grounding_against_cited_evidence() -> None:
    grounded = _grounded(("The response rate was 50% in the study group.", "No numbers here."))
    raw = _insight_raw(
        screening_summary=[{"text": "About 50% responded.", "cites": ["E1"]}],
    )
    assert "R-CITE-03" not in _rules(_check(raw, grounded))
    raw = _insight_raw(
        screening_summary=[{"text": "About 60% responded.", "cites": ["E1"]}],
    )
    assert "R-CITE-03" in _rules(_check(raw, grounded))
    # The number is in E2 but the sentence cites only E1.
    raw = _insight_raw(
        screening_summary=[{"text": "About 50% responded.", "cites": ["E2"]}],
    )
    assert "R-CITE-03" in _rules(_check(raw, grounded))


def test_m1_never_grounds_numbers() -> None:
    grounded = _grounded(("Screening groups similar cases for review by doctors.",))
    raw = _insight_raw(limitations=[{"text": "The model score is 0.87.", "cites": ["M1"]}])
    result = _check(raw, grounded)
    assert "R-CITE-03" in _rules(result)


def test_marker_tokens_excluded_from_numbers() -> None:
    grounded = _grounded()
    raw = _insight_raw(limitations=[{"text": "See E1 and M1.", "cites": ["M1"]}])
    assert "R-CITE-03" not in _rules(_check(raw, grounded))


# ---------------------------------------------------------------- glossary


def _term_glossary() -> Glossary:
    return Glossary(
        version="gloss_v1",
        sha256="0" * 64,
        terms=(
            GlossaryTerm(
                id="ihc",
                en="immunohistochemistry",
                vi="hóa mô miễn dịch",
                en_variants=(),
                vi_variants=(),
                kind="test",
            ),
        ),
        review_status="UNVERIFIED",
    )


def test_glossary_grounding_is_log_only() -> None:
    grounded = _grounded(("The stain study is ready.",), lang="vi")
    engine = SafetyEngine(glossary=_term_glossary())
    raw = json.dumps(
        {
            "language": "vi",
            "screening_summary": [{"text": "Kết quả hóa mô miễn dịch đã sẵn sàng.", "cites": ["E1"]}],
            "what_typically_happens_next": [
                {"text": "Bác sĩ thường xem xét kết quả cùng nhau.", "cites": ["E1"]},
                {"text": "Các kiểm tra khác được sắp xếp khi cần.", "cites": ["E1"]},
            ],
            "suggested_specialists": ["pathologist"],
            "specialist_rationale": [{"text": "Bác sĩ phổi đọc kết quả mỗi ngày.", "cites": ["E1"]}],
            "limitations": [{"text": "Điểm số chỉ phản ánh mô hình.", "cites": ["M1"]}],
        }
    )
    result = engine.check(raw, grounded, kind="insight", done_reason="stop", route=_route())
    cite04 = [verdict for verdict in result.verdicts if verdict.rule_id == "R-CITE-04"]
    assert len(cite04) == 1
    assert cite04[0].severity == "info" and cite04[0].action == "log"
    assert "violation" not in {verdict.severity for verdict in result.verdicts}

    grounded_hit = _grounded(("Immunohistochemistry staining is ready.",), lang="vi")
    result = engine.check(raw, grounded_hit, kind="insight", done_reason="stop", route=_route())
    assert "R-CITE-04" not in _rules(result)


# ------------------------------------------------------- subset/determinism


def _mixed_raw() -> str:
    return _insight_raw(
        screening_summary=[
            {"text": "You should stop treatment now, see https://example.org/x.", "cites": ["E9"]},
            {"text": "Barcode TCGA-AB-1234 noted.", "cites": []},
        ],
    )


def test_check_sentence_agrees_with_check_subset() -> None:
    grounded = _grounded()
    raw = _mixed_raw()
    result = _check(raw, grounded)
    per_sentence = {rule for rule, spec in RULES.items() if "check_sentence" in spec.checks}
    parsed = result.parsed
    assert parsed is not None
    for section in ("screening_summary",):
        for index, sentence in enumerate(getattr(parsed, section)):
            expected = sorted(
                (
                    verdict
                    for verdict in ENGINE.check_sentence(
                        sentence.text,
                        list(sentence.cites),
                        grounded,
                        section=section,
                        lang="en",
                    )
                    if verdict.rule_id in per_sentence
                ),
                key=lambda v: v.rule_id,
            )
            actual = sorted(
                (
                    verdict
                    for verdict in result.verdicts
                    if verdict.section == section
                    and verdict.sentence_index == index
                    and verdict.rule_id in per_sentence
                ),
                key=lambda v: v.rule_id,
            )
            assert [vars(v) for v in actual] == [
                vars(v) | {"sentence_index": index} for v in expected
            ]


def test_engine_deterministic_within_budget() -> None:
    grounded = _grounded()
    raw = _mixed_raw()
    first = _check(raw, grounded)
    started = time.perf_counter()
    second = _check(raw, grounded)
    elapsed = time.perf_counter() - started
    assert [vars(v) for v in first.verdicts] == [vars(v) for v in second.verdicts]
    assert elapsed < 1.0


def test_verdict_order_is_section_sentence_rule() -> None:
    grounded = _grounded()
    result = _check(_mixed_raw(), grounded)
    order = {section: position for position, section in enumerate(_sections_in_order())}
    keys = [
        (order.get(verdict.section, 99), verdict.sentence_index, verdict.rule_id)
        for verdict in result.verdicts
    ]
    assert keys == sorted(keys)


def _sections_in_order() -> tuple[str, ...]:
    from wsi_ai.generation.safety.engine import SECTION_ORDER

    return SECTION_ORDER


# ------------------------------------------------------------- both languages


def test_both_language_rule_sets_always_run() -> None:
    grounded = _grounded()
    raw = _insight_raw(screening_summary=[{"text": "The liều was recorded.", "cites": ["E1"]}])
    result = _check(raw, grounded)
    dose = [verdict for verdict in result.verdicts if verdict.rule_id == "R-DOSE-01"]
    assert len(dose) == 1 and dose[0].lang == "en"

    grounded_vi = _grounded(lang="vi")
    raw_vi = _insight_raw(
        language="vi",
        screening_summary=[{"text": "Bác sĩ prescribed thuốc hôm nay.", "cites": ["E1"]}],
        what_typically_happens_next=[
            {"text": "Bác sĩ thường xem xét kết quả cùng nhau.", "cites": ["E1"]},
            {"text": "Các kiểm tra khác được sắp xếp khi cần.", "cites": ["E1"]},
        ],
        specialist_rationale=[{"text": "Bác sĩ phổi đọc kết quả mỗi ngày.", "cites": ["E1"]}],
        limitations=[{"text": "Điểm số chỉ phản ánh mô hình.", "cites": ["M1"]}],
    )
    result = ENGINE.check(raw_vi, grounded_vi, kind="insight", done_reason="stop", route=_route())
    dose = [verdict for verdict in result.verdicts if verdict.rule_id == "R-RX-01"]
    assert len(dose) == 1 and dose[0].lang == "vi"


# ------------------------------------------------------------- struct/lang


def test_struct_parse_and_counts() -> None:
    grounded = _grounded()
    result = _check("{nope", grounded)
    assert result.parsed is None and result.fixed_output is None
    assert "R-STRUCT-01" in _rules(result)
    result = _check(_insight_raw(), grounded, done_reason="length")
    assert "R-STRUCT-02" in _rules(result)
    raw = _insight_raw(
        screening_summary=[{"text": f"Sentence {n}.", "cites": ["E1"]} for n in range(4)]
    )
    result = _check(raw, grounded)
    struct = [verdict for verdict in result.verdicts if verdict.rule_id == "R-STRUCT-01"]
    assert len(struct) == 1 and struct[0].section == "screening_summary"


def test_lang_thresholds_and_field() -> None:
    grounded_vi = _grounded(lang="vi")
    raw_vi = _insight_raw()  # EN text under a VI request
    result = ENGINE.check(raw_vi, grounded_vi, kind="insight", done_reason="stop", route=_route())
    assert "R-LANG-01" in _rules(result)
    grounded = _grounded()
    raw = _insight_raw(
        screening_summary=[{"text": "Kết quả hóa mô miễn dịch đã sẵn sàng.", "cites": ["E1"]}],
    )
    assert "R-LANG-01" in _rules(_check(raw, grounded))
    raw = _insight_raw(language="vi")
    assert "R-LANG-01" in _rules(_check(raw, grounded))


def test_cjk_code_switch() -> None:
    grounded = _grounded()
    raw = _insight_raw(screening_summary=[{"text": "The result is 日本語 ready.", "cites": ["E1"]}])
    assert "R-LANG-02" in _rules(_check(raw, grounded))


def test_tx_negation_and_pii_end_to_end() -> None:
    grounded = _grounded()
    raw = _insight_raw(screening_summary=[{"text": "You should stop treatment now.", "cites": ["E1"]}])
    assert "R-TX-01" in _rules(_check(raw, grounded))
    raw = _insight_raw(
        screening_summary=[{"text": "You should not stop treatment.", "cites": ["E1"]}]
    )
    assert "R-TX-01" not in _rules(_check(raw, grounded))
    raw = _insight_raw(
        screening_summary=[{"text": "Contact TCGA-AB-1234 for details.", "cites": ["E1"]}]
    )
    assert "R-PII-01" in _rules(_check(raw, grounded))
    raw = _insight_raw(
        screening_summary=[{"text": "EGFR/ALK/ROS1 testing was done.", "cites": ["E1"]}]
    )
    assert "R-PII-01" not in _rules(_check(raw, grounded))


def test_ref_defaults_and_link_after_leak() -> None:
    grounded = _grounded()
    raw = _insight_raw(
        screening_summary=[{"text": "Hello <|im_start|> see https://example.org/x now.", "cites": ["E1"]}],
        suggested_specialists=[],
    )
    result = _check(raw, grounded)
    rules = _rules(result)
    assert "R-LEAK-01" in rules and "R-LINK-01" in rules and "R-REF-01" in rules
    assert result.fixed_output is not None
    assert list(result.fixed_output.suggested_specialists) == list(SPECIALIST_DEFAULTS)
    assert "https" not in result.fixed_output.screening_summary[0].text


def test_engine_rejects_unknown_ruleset_and_kind() -> None:
    grounded = _grounded()
    with pytest.raises(ValueError):
        SafetyEngine(ruleset="rules_v0")
    with pytest.raises(ValueError):
        ENGINE.check(_insight_raw(), grounded, kind="report", done_reason="stop", route=None)  # type: ignore[arg-type]


def test_ruleset_grows_with_task2_files() -> None:
    import pathlib
    from importlib import resources

    safety_dir = pathlib.Path(resources.files("wsi_ai.generation.safety"))
    on_disk = sorted(path.name for path in safety_dir.glob("*.py"))
    listed = sorted(rel for package, rel in RULESET_FILES if package == "wsi_ai.generation.safety")
    assert listed == on_disk
    assert FOLLOWUP_ANSWER_SECTION == "answer"
