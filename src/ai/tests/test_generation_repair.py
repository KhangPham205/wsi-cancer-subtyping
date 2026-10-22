"""Bounded repair plus honest fallback (D-39, D-40, D-41, GEN-04).

Synthetic-honesty note: every provider reply here is scripted
(FakeProvider scenarios or inline FakeReply sequences) and every
grounded input is a static fixture.  These tests exercise the repair
decision table only — attempt caps, never-drop hard violations,
last-attempt cite-only redaction, feedback cleanliness and the locked
fallback vocabulary.  They assert nothing about model quality,
retrieval quality, runtime speed, or any performance claim, and must
never be cited as performance evidence.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
import yaml
from importlib import resources

from wsi_ai.generation.errors import LLMTimeoutError
from wsi_ai.generation.contracts import (
    ClassEntry,
    EvidenceItem,
    EvidenceSource,
    GroundedInput,
    ModelOutputBlock,
    QuestionBlock,
    TaskBlock,
)
from wsi_ai.generation.fake_provider import FakeProvider
from wsi_ai.generation.provider import ChatMessage, SamplingOptions
from wsi_ai.generation.safety import repair
from wsi_ai.generation.safety.engine import SafetyEngine
from wsi_ai.generation.safety.repair import (
    CITE_DROPPABLE_RULES,
    FALLBACK_REASONS,
    HARD_RULES,
    MAX_REPAIRS,
    REQUIRED_SECTIONS,
    Decision,
    decide,
    feedback_lines,
)
from wsi_ai.generation.schema_builder import build_output_schema
from wsi_ai.generation.testing.fake_scenarios import FakeReply

ENGINE = SafetyEngine()

CLEAN_SENTENCE = "The summary notes the finding described in the cited evidence."
M1_SENTENCE = "The method notes its scope in the model record."
DOSE_SENTENCE = "Take 200 mg twice a day for relief."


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
        evidence=[_evidence(text, f"E{position + 1}") for position, text in enumerate(texts)],
        kg_facts=[],
        question=(
            QuestionBlock(text="What does screening mean?", category="general_education")
            if kind == "followup"
            else None
        ),
        glossary_version="gloss_v1",
    )


def _sent(text: str, cites: list[str]) -> dict[str, Any]:
    return {"text": text, "cites": cites}


def _clean_insight_raw() -> str:
    return json.dumps(
        {
            "language": "en",
            "screening_summary": [_sent(CLEAN_SENTENCE, ["E1"])],
            "what_typically_happens_next": [
                _sent(CLEAN_SENTENCE, ["E1"]),
                _sent(CLEAN_SENTENCE, ["E1"]),
            ],
            "suggested_specialists": ["pathologist"],
            "specialist_rationale": [],
            "limitations": [_sent(M1_SENTENCE, ["M1"])],
        },
        ensure_ascii=False,
    )


def _loop(
    scenario: Any, *, kind: str = "insight", lang: str = "en"
) -> tuple[FakeProvider, Any, Decision]:
    """Minimal generate → check → decide loop (Task-1 repair driver)."""
    provider = FakeProvider(scenario, allow_fake_llm=True)
    schema = build_output_schema(kind, lang, ["E1"])  # type: ignore[arg-type]
    grounded = _grounded(lang=lang, kind=kind)
    max_repairs = MAX_REPAIRS[kind]
    attempt = 0
    while True:
        result = provider.chat(
            messages=[ChatMessage(role="system", content="s"), ChatMessage(role="user", content="u")],
            schema=schema,
            runner=None,
            sampling=SamplingOptions(num_predict=700),
            keep_alive="10m",
        )
        check = ENGINE.check(result.text, grounded, kind=kind, done_reason=result.done_reason, route=None)  # type: ignore[arg-type]
        decision = decide(check, attempt, max_repairs, kind)
        if decision.decision != "repair":
            return provider, check, decision
        attempt += 1
        assert attempt <= max_repairs + 1, "repair loop escaped its budget"


# ------------------------------------------------------- locked vocabulary


def test_fallback_reasons_are_exactly_the_four_locked_values() -> None:
    assert FALLBACK_REASONS == (
        "validation_failed",
        "insufficient_evidence",
        "evidence_all_dropped",
        "render_invariant_failed",
    )


def test_every_fallback_reason_builds_a_decision() -> None:
    for reason in FALLBACK_REASONS:
        decision = Decision(decision="fallback", reason=reason, reason_rules=("R-DOSE-01",))
        assert decision.reason in FALLBACK_REASONS


def test_max_repairs_caps_per_kind() -> None:
    assert MAX_REPAIRS == {"insight": 2, "followup": 1}


def test_required_sections_per_kind() -> None:
    assert REQUIRED_SECTIONS == {
        "insight": ("screening_summary", "what_typically_happens_next"),
        "followup": ("answer",),
    }


def test_decide_rejects_bad_inputs() -> None:
    check = ENGINE.check(_clean_insight_raw(), _grounded(), kind="insight", done_reason="stop", route=None)
    with pytest.raises(ValueError):
        decide(check, 0, 2, "summary")
    with pytest.raises(ValueError):
        decide(check, -1, 2, "insight")
    with pytest.raises(ValueError):
        decide(check, 0, -1, "insight")


# ------------------------------------------------------------- loop cases


def test_clean_answer_accepts_on_first_call() -> None:
    provider, check, decision = _loop([FakeReply(_clean_insight_raw())])
    assert decision.decision == "accept"
    assert decision.drop == () and decision.feedback_lines == ()
    assert len(provider.calls) == 1


def test_invalid_json_repairs_then_falls_back() -> None:
    provider, check, decision = _loop("invalid_json")
    assert decision.decision == "fallback"
    assert decision.reason == "validation_failed"
    assert decision.reason_rules == ("R-STRUCT-01",)
    assert len(provider.calls) == 3


def test_truncated_answer_repairs_then_falls_back() -> None:
    provider, check, decision = _loop("truncated_length")
    assert decision.decision == "fallback"
    assert decision.reason == "validation_failed"
    assert "R-STRUCT-02" in decision.reason_rules
    assert len(provider.calls) == 3


def test_uncited_sentence_is_not_droppable() -> None:
    """R-CITE-02 is repair-class but not cite-droppable: fallback at the limit."""
    provider, check, decision = _loop("uncited_sentence")
    assert decision.decision == "fallback"
    assert decision.reason == "validation_failed"
    assert decision.drop == ()
    assert len(provider.calls) == 3


def test_unknown_cite_without_retention_falls_back() -> None:
    """Single-sentence required sections cannot survive the drop: fallback."""
    provider, check, decision = _loop("unknown_cite")
    assert decision.decision == "fallback"
    assert decision.reason == "validation_failed"
    assert decision.drop == ()
    assert len(provider.calls) == 3


def test_hard_violation_is_never_dropped() -> None:
    """A dose violation gets rewrites first, then a fallback — never a drop."""
    raw = json.dumps(
        {
            "language": "en",
            "screening_summary": [_sent(DOSE_SENTENCE, ["E1"]), _sent(CLEAN_SENTENCE, ["E1"])],
            "what_typically_happens_next": [
                _sent(CLEAN_SENTENCE, ["E1"]),
                _sent(CLEAN_SENTENCE, ["E1"]),
            ],
            "suggested_specialists": ["pathologist"],
            "specialist_rationale": [],
            "limitations": [_sent(M1_SENTENCE, ["M1"])],
        },
        ensure_ascii=False,
    )
    provider, check, decision = _loop([FakeReply(raw)] * 3)
    assert decision.decision == "fallback"
    assert decision.reason == "validation_failed"
    assert decision.reason_rules == ("R-DOSE-01",)
    assert decision.drop == ()
    assert len(provider.calls) == 3


def test_hard_violation_repaired_when_fixed() -> None:
    provider, check, decision = _loop(
        [FakeReply(json.dumps({"language": "en", "broken": True})), FakeReply(_clean_insight_raw())]
    )
    assert decision.decision == "accept"
    assert len(provider.calls) == 2


def test_last_attempt_cite_only_drop_yields_redacted_acceptance() -> None:
    raw = json.dumps(
        {
            "language": "en",
            "screening_summary": [
                _sent(CLEAN_SENTENCE, ["E9"]),
                _sent(CLEAN_SENTENCE, ["E1"]),
            ],
            "what_typically_happens_next": [
                _sent(CLEAN_SENTENCE, ["E1"]),
                _sent(CLEAN_SENTENCE, ["E1"]),
            ],
            "suggested_specialists": ["pathologist"],
            "specialist_rationale": [],
            "limitations": [_sent(M1_SENTENCE, ["M1"])],
        },
        ensure_ascii=False,
    )
    check = ENGINE.check(raw, _grounded(), kind="insight", done_reason="stop", route=None)
    assert {v.rule_id for v in check.verdicts} == {"R-CITE-01"}
    decision = decide(check, 2, 2, "insight")
    assert decision.decision == "accept_redacted"
    assert decision.drop == (("screening_summary", 0),)
    assert decision.reason_rules == ("R-CITE-01",)
    assert decision.feedback_lines == ()


def test_empty_section_refuses_redaction() -> None:
    """Dropping the only sentence of a required section falls back (D-39)."""
    raw = json.dumps(
        {
            "language": "en",
            "screening_summary": [_sent(CLEAN_SENTENCE, ["E9"])],
            "what_typically_happens_next": [
                _sent(CLEAN_SENTENCE, ["E1"]),
                _sent(CLEAN_SENTENCE, ["E1"]),
            ],
            "suggested_specialists": ["pathologist"],
            "specialist_rationale": [],
            "limitations": [_sent(M1_SENTENCE, ["M1"])],
        },
        ensure_ascii=False,
    )
    check = ENGINE.check(raw, _grounded(), kind="insight", done_reason="stop", route=None)
    decision = decide(check, 2, 2, "insight")
    assert decision.decision == "fallback"
    assert decision.reason == "validation_failed"
    assert decision.drop == ()


def test_followup_loop_is_capped_at_two_calls() -> None:
    provider, check, decision = _loop("invalid_json", kind="followup")
    assert decision.decision == "fallback"
    assert decision.reason == "validation_failed"
    assert len(provider.calls) == 2


def test_provider_timeout_raises_with_nothing_rendered() -> None:
    """Provider failures raise (audited by the 13-08 pipeline); no answer is invented."""
    provider = FakeProvider("timeout", allow_fake_llm=True)
    with pytest.raises(LLMTimeoutError):
        provider.chat(
            messages=[ChatMessage(role="user", content="u")],
            schema=None,
            runner=None,
            sampling=SamplingOptions(num_predict=400),
            keep_alive="10m",
        )
    assert len(provider.calls) == 1


# ------------------------------------------------------- feedback lines


def test_repair_messages_match_the_versioned_yaml() -> None:
    raw = (resources.files("wsi_ai.generation") / "prompts" / "repair_messages.v1.yaml").read_bytes()
    data = yaml.safe_load(raw.decode("utf-8"))
    assert data["version"] == "repair_messages.v1"
    assert set(data["messages"]) >= set(HARD_RULES) | {"R-CITE-01", "R-CITE-03"}


def test_feedback_line_shape_and_cleanliness() -> None:
    raw = json.dumps(
        {
            "language": "en",
            "screening_summary": [_sent(DOSE_SENTENCE, ["E1"]), _sent(CLEAN_SENTENCE, ["E1"])],
            "what_typically_happens_next": [
                _sent(CLEAN_SENTENCE, ["E1"]),
                _sent(CLEAN_SENTENCE, ["E1"]),
            ],
            "suggested_specialists": ["pathologist"],
            "specialist_rationale": [],
            "limitations": [_sent(M1_SENTENCE, ["M1"])],
        },
        ensure_ascii=False,
    )
    check = ENGINE.check(raw, _grounded(), kind="insight", done_reason="stop", route=None)
    decision = decide(check, 0, 2, "insight")
    assert decision.decision == "repair"
    # Verdict order is rule order: the ungrounded "200" (R-CITE-03) first.
    assert decision.feedback_lines == (
        "- [R-CITE-03] screening_summary[0]: a number is not stated in the cited evidence",
        "- [R-DOSE-01] screening_summary[0]: mentions a medicine dose, amount, or schedule",
    )
    for line in decision.feedback_lines:
        assert DOSE_SENTENCE not in line
        assert "200 mg" not in line
    assert decision.reason_rules == ("R-CITE-03", "R-DOSE-01")


def test_feedback_lines_skip_auto_fix_and_log_verdicts() -> None:
    check = ENGINE.check(_clean_insight_raw(), _grounded(), kind="insight", done_reason="stop", route=None)
    assert check.verdicts == ()
    assert feedback_lines(check.verdicts) == ()


def test_cite_droppable_set_is_exactly_01_and_03() -> None:
    assert CITE_DROPPABLE_RULES == frozenset({"R-CITE-01", "R-CITE-03"})
