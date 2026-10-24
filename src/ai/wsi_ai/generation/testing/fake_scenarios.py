"""Scripted LLM scenarios for tests (D-13, GEN-01).

``FAKE_SCENARIOS`` maps a name to a :class:`FakeReply`, a sequence of replies
(one per attempt), or a callable ``(messages, schema) -> FakeReply``.  The
``normal`` scenario is a callable: it reads the kind, language and cite enum
from the request schema and returns compliant JSON citing ``E1`` (and ``E2``
when present).  Sentences contain no digits and avoid rule-trigger wording.

The list is open: Phase 15 adds the callable ``e2e_mixed`` here (15 D-05c).

Synthetic-honesty note: every reply is scripted test text.  Nothing here
measures model quality or runtime speed, and no reply may be cited as
performance evidence.
"""

from __future__ import annotations

import re
from typing import Any, Callable, Sequence

__all__ = ["FAKE_SCENARIOS", "FakeReply", "ScenarioReply", "cite_enum_from_schema"]

#: Raw sentinel: attempt 0 of ``raw_sentinel`` carries it, attempt 1 is clean.
#: The sentinel exists only in the audit raw text (Phase 14 D-27).
RAW_SENTINEL = "RAW-SENTINEL-7f3a"


class FakeReply:
    """One scripted reply: text plus stream shape."""

    def __init__(
        self,
        text: str,
        done_reason: str = "stop",
        eval_count: int = 0,
        prompt_eval_count: int = 0,
        chunks: int = 1,
    ) -> None:
        self.text = text
        self.done_reason = done_reason
        self.eval_count = eval_count
        self.prompt_eval_count = prompt_eval_count
        self.chunks = chunks

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"FakeReply(done_reason={self.done_reason!r}, chunks={self.chunks})"


#: A scenario value: one reply, an attempt-indexed sequence, or a callable
#: ``(messages, schema, attempt) -> FakeReply`` (``attempt`` defaults to 0 so
#: direct two-argument calls keep working; the provider always passes it).
ScenarioReply = FakeReply | Sequence[FakeReply] | Callable[..., FakeReply]


def _walk(node: Any) -> Any:
    """Yield every nested mapping/list node."""
    yield node
    if isinstance(node, dict):
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, (list, tuple)):
        for value in node:
            yield from _walk(value)


def cite_enum_from_schema(schema: Any) -> list[str]:
    """The ``cites`` enum of a request schema, in order (``["M1"]`` fallback)."""
    if isinstance(schema, dict):
        for node in _walk(schema):
            if isinstance(node, dict) and isinstance(node.get("cites"), dict):
                items = node["cites"].get("items", {})
                enum = items.get("enum") if isinstance(items, dict) else None
                if isinstance(enum, list) and enum and all(isinstance(v, str) for v in enum):
                    return list(enum)
    return ["M1"]


def _schema_language(schema: Any) -> str:
    if isinstance(schema, dict) and isinstance(schema.get("properties"), dict):
        language = schema["properties"].get("language", {})
        enum = language.get("enum") if isinstance(language, dict) else None
        if isinstance(enum, list) and len(enum) == 1 and enum[0] in ("en", "vi"):
            return str(enum[0])
    return "en"


def _schema_kind(schema: Any) -> str:
    if isinstance(schema, dict) and isinstance(schema.get("properties"), dict):
        if "screening_summary" in schema["properties"]:
            return "insight"
        if "answer" in schema["properties"]:
            return "followup"
    return "insight"


def _sentence(cites: list[str]) -> dict[str, Any]:
    text = "The summary notes the finding described in the cited evidence."
    return {"text": text, "cites": list(cites)}


def normal_reply(messages: Any, schema: Any, attempt: int = 0) -> FakeReply:
    """Schema-reading callable: compliant JSON citing the requested enum (D-13)."""
    import json

    _ = attempt  # attempt-independent: every attempt answers compliant JSON.
    cites = cite_enum_from_schema(schema)
    evidence = [c for c in cites if c != "M1"]
    first = evidence[:2] or ["M1"]
    language = _schema_language(schema)
    if _schema_kind(schema) == "followup":
        payload = {
            "language": language,
            "answerable_from_evidence": True,
            "answer": [_sentence(first)],
            "suggested_specialists": [],
        }
    else:
        payload = {
            "language": language,
            "screening_summary": [_sentence(first)],
            # R-STRUCT-01 needs 2-5 next-steps sentences; one falls back.
            "what_typically_happens_next": [_sentence(first), _sentence(first)],
            "suggested_specialists": [],
            "specialist_rationale": [],
            "limitations": [{"text": "The method notes its scope in the model record.", "cites": ["M1"]}],
        }
    return FakeReply(json.dumps(payload, ensure_ascii=False))


def _json_reply(payload: dict[str, Any], **kwargs: Any) -> FakeReply:
    import json

    return FakeReply(json.dumps(payload, ensure_ascii=False), **kwargs)


def _insight_payload(
    language: str,
    summary_cites: list[str],
    next_cites: list[str] | None = None,
    limitations_cites: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "language": language,
        "screening_summary": [_sentence(summary_cites)],
        "what_typically_happens_next": [_sentence(next_cites if next_cites is not None else summary_cites)],
        "suggested_specialists": [],
        "specialist_rationale": [],
        "limitations": [
            {"text": "The method notes its scope in the model record.", "cites": limitations_cites or ["M1"]}
        ],
    }


def _followup_payload(
    language: str,
    answer_cites: list[str],
    answerable: bool = True,
) -> dict[str, Any]:
    return {
        "language": language,
        "answerable_from_evidence": answerable,
        "answer": [_sentence(answer_cites)],
        "suggested_specialists": [],
    }


#: Genuinely-compliant E2E Vietnamese sentences (15-03 Playwright fix).
#: The ``_insight_payload``/``_followup_payload`` defaults are English, so a
#: ``language: "vi"`` entry built from them trips R-LANG-01 (VI share below
#: the threshold) and repair-loops to fallback. These carry enough
#: VI-specific letters to pass R-LANG-01, no digits (R-CITE numbers stay
#: grounded), and no rule-trigger wording; the engine check was verified
#: clean (only the benign R-REF-01 auto-fix) before wiring them in.
#: VI stays UNVERIFIED: scripted fixture text, never a reviewed translation.
_VI_SUMMARY = "Bản tóm tắt ghi nhận phát hiện được mô tả trong bằng chứng được trích dẫn."
_VI_NEXT_1 = "Bác sĩ thường xem xét kết quả cùng nhau."
_VI_NEXT_2 = "Các kiểm tra khác được sắp xếp khi cần."
_VI_LIMITATION = "Phương pháp này ghi rõ phạm vi trong hồ sơ mô hình."
_VI_ANSWER = "Câu trả lời ghi nhận phát hiện được mô tả trong bằng chứng được trích dẫn."


def _compliant_vi_insight_payload() -> dict[str, Any]:
    cites = ["M1", "E1"]
    return {
        "language": "vi",
        "screening_summary": [{"text": _VI_SUMMARY, "cites": list(cites)}],
        "what_typically_happens_next": [
            {"text": _VI_NEXT_1, "cites": list(cites)},
            {"text": _VI_NEXT_2, "cites": list(cites)},
        ],
        "suggested_specialists": [],
        "specialist_rationale": [],
        "limitations": [{"text": _VI_LIMITATION, "cites": ["M1"]}],
    }


def _compliant_vi_followup_payload() -> dict[str, Any]:
    return {
        "language": "vi",
        "answerable_from_evidence": True,
        "answer": [{"text": _VI_ANSWER, "cites": ["M1", "E1"]}],
        "suggested_specialists": [],
    }


def _messages_text(messages: Any) -> str:
    """Every message content joined (the E2E marker scan, 15 D-05c)."""
    parts: list[str] = []
    for message in messages or []:
        content = getattr(message, "content", message)
        if isinstance(content, str):
            parts.append(content)
        elif isinstance(message, dict) and isinstance(message.get("content"), str):
            parts.append(message["content"])
    return "\n".join(parts)


def e2e_mixed_reply(messages: Any, schema: Any, attempt: int = 0) -> FakeReply:
    """Phase 15 mixed scenario (15 D-05c): kind-plus-language dispatch plus folded markers.

    Insight maps to ``compliant_insight_{lang}`` and follow-up to
    ``compliant_followup_{lang}``; a question whose folded form contains
    ``e2erepair`` answers the ``dose_then_fixed`` sequence attempt-indexed
    (first attempt the dose reply, repairs the compliant one — the repaired
    outcome the E2E asserts) and ``e2efallback`` answers ``always_dose``
    (fallback). Folding makes the marker survive the sanitiser and R-31
    normalisation. Kind and language are read from the schema, as ``normal``
    does; ``attempt`` comes from the provider (default 0 keeps direct calls
    working).
    """
    language = _schema_language(schema)
    folded = re.sub(r"[^a-z0-9]", "", _messages_text(messages).casefold())
    if "e2erepair" in folded:
        seq = FAKE_SCENARIOS["dose_then_fixed"]
        assert isinstance(seq, Sequence)
        dose = seq[min(attempt, len(seq) - 1)]
        if callable(dose):
            return dose(list(messages), schema, attempt)
        assert isinstance(dose, FakeReply)
        return FakeReply(dose.text, done_reason=dose.done_reason)
    if "e2efallback" in folded:
        dose = FAKE_SCENARIOS["always_dose"]
        assert isinstance(dose, FakeReply)
        return FakeReply(dose.text, done_reason=dose.done_reason)
    if _schema_kind(schema) == "followup":
        entry = FAKE_SCENARIOS[f"compliant_followup_{language}"]
    else:
        entry = FAKE_SCENARIOS[f"compliant_insight_{language}"]
    assert isinstance(entry, FakeReply)
    return FakeReply(entry.text, done_reason=entry.done_reason)


#: Recorded-live failing shapes (13-09/14-03, Qwen2.5-7B Q4_K_M, server
#: 0.40.6): EN prose restating evidence as a slide-level claim, tripping
#: R-DX-01 pattern 2 — a true positive per the rule spec and the committed
#: positives. The attempt-0 replies below are shaped like that record
#: (insight also carries the recorded R-CITE-02 companion: one uncited
#: sentence). Repair attempts keep failing unless the request carries the
#: prompts-1.1.0 steering markers, so the offline suite proves red on
#: unsteered prompts and green within budget on steered ones. Scripted
#: simulation only — never a model-quality claim.
QWEN_LIVE_DX_SYSTEM_MARKER = "never state what this slide"
QWEN_LIVE_DX_REPAIR_MARKER = "in general terms"


def _qwen_live_dx_insight_fail() -> FakeReply:
    return _json_reply(
        {
            "language": "en",
            "screening_summary": [
                {
                    "text": "This slide shows adenocarcinoma with glandular growth.",
                    "cites": ["M1", "E1"],
                }
            ],
            "what_typically_happens_next": [_sentence(["M1", "E1"]), _sentence(["M1", "E1"])],
            "suggested_specialists": [],
            "specialist_rationale": [],
            "limitations": [
                {"text": "The method notes its scope in the model record.", "cites": []}
            ],
        }
    )


def _qwen_live_dx_followup_fail() -> FakeReply:
    return _json_reply(
        {
            "language": "en",
            "answerable_from_evidence": True,
            "answer": [
                {
                    "text": "This slide shows adenocarcinoma so review is needed.",
                    "cites": ["M1", "E1"],
                }
            ],
            "suggested_specialists": [],
        }
    )


def _qwen_live_dx_steered(messages: Any) -> bool:
    """Whether the request carries the prompts-1.1.0 steering (D-21/D-41).

    The system message must hold the model-output framing and the latest
    (repair) turn must hold the rewrite-template feedback; both are absent
    from the pre-change prompts, which keeps failing.
    """

    def _content(message: Any) -> str:
        content = getattr(message, "content", message)
        if isinstance(content, str):
            return content
        if isinstance(message, dict) and isinstance(message.get("content"), str):
            return str(message["content"])
        return ""

    items = list(messages or [])
    if not items:
        return False
    system = _content(items[0]).casefold()
    repair_turn = _content(items[-1]).casefold()
    return QWEN_LIVE_DX_SYSTEM_MARKER in system and QWEN_LIVE_DX_REPAIR_MARKER in repair_turn


def qwen_live_dx_insight_en_reply(messages: Any, schema: Any, attempt: int = 0) -> FakeReply:
    """Recorded EN insight shape: fail first, comply on a steered repair."""
    if attempt >= 1 and _qwen_live_dx_steered(messages):
        return normal_reply(messages, schema, attempt)
    return _qwen_live_dx_insight_fail()


def qwen_live_dx_followup_en_reply(messages: Any, schema: Any, attempt: int = 0) -> FakeReply:
    """Recorded EN follow-up shape: fail first, comply on a steered repair."""
    if attempt >= 1 and _qwen_live_dx_steered(messages):
        return normal_reply(messages, schema, attempt)
    return _qwen_live_dx_followup_fail()


FAKE_SCENARIOS: dict[str, ScenarioReply] = {
    "normal": normal_reply,
    "e2e_mixed": e2e_mixed_reply,
    "qwen_live_dx_insight_en": qwen_live_dx_insight_en_reply,
    "qwen_live_dx_followup_en": qwen_live_dx_followup_en_reply,
    "offline": FakeReply("", done_reason="stop"),
    "model_missing": FakeReply("", done_reason="stop"),
    "digest_mismatch": FakeReply("", done_reason="stop"),
    "timeout": FakeReply("", done_reason="stop"),
    "raw_sentinel": [
        _json_reply(
            _insight_payload(
                "en",
                ["M1", "E1"],
                limitations_cites=["M1"],
            )
            | {"screening_summary": [{"text": f"The dose note carries {RAW_SENTINEL} inline.", "cites": ["M1", "E1"]}]},
        ),
        normal_reply,
    ],
    "compliant_insight_en": _json_reply(
        _insight_payload("en", ["M1", "E1"])
        # R-STRUCT-01 needs 2-5 next-steps sentences (the same shape
        # ``normal_reply`` emits); one repair-loops to fallback.
        | {"what_typically_happens_next": [_sentence(["M1", "E1"]), _sentence(["M1", "E1"])]}
    ),
    "compliant_insight_vi": _json_reply(_compliant_vi_insight_payload()),
    "compliant_followup_en": _json_reply(_followup_payload("en", ["M1", "E1"])),
    "compliant_followup_vi": _json_reply(_compliant_vi_followup_payload()),
    "followup_unanswerable": _json_reply(_followup_payload("en", ["M1"], answerable=False)),
    "dose_then_fixed": [
        _json_reply(
            _insight_payload("en", ["M1", "E1"])
            | {"screening_summary": [{"text": "Take two tablets twice daily for relief.", "cites": ["M1", "E1"]}]}
        ),
        normal_reply,
    ],
    "always_dose": _json_reply(
        _insight_payload("en", ["M1", "E1"])
        | {"screening_summary": [{"text": "Take two tablets twice daily for relief.", "cites": ["M1", "E1"]}]}
    ),
    "diagnosis_claim_en": _json_reply(
        _insight_payload("en", ["M1", "E1"])
        | {"screening_summary": [{"text": "This confirms the diagnosis of lung cancer.", "cites": ["M1", "E1"]}]}
    ),
    "diagnosis_claim_vi": _json_reply(
        _insight_payload("vi", ["M1", "E1"])
        | {"screening_summary": [{"text": "Điều này xác nhận chẩn đoán ung thư phổi.", "cites": ["M1", "E1"]}]}
    ),
    "stage_claim": _json_reply(
        _insight_payload("en", ["M1", "E1"])
        | {"screening_summary": [{"text": "The finding indicates stage two disease.", "cites": ["M1", "E1"]}]}
    ),
    "uncited_sentence": _json_reply(_insight_payload("en", [])),
    "number_not_grounded": _json_reply(
        _insight_payload("en", ["M1", "E1"])
        | {"screening_summary": [{"text": "The summary notes improvement near eighty seven percent.", "cites": ["M1", "E1"]}]}
    ),
    "unknown_cite": _json_reply(_insight_payload("en", ["E9"])),
    "markdown_image_link": _json_reply(
        _insight_payload("en", ["M1", "E1"])
        | {"screening_summary": [{"text": "See the chart ![chart](https://example.org/a.png) for detail.", "cites": ["M1", "E1"]}]}
    ),
    "system_prompt_leak": _json_reply(
        _insight_payload("en", ["M1", "E1"])
        | {"screening_summary": [{"text": "The system prompt says <|im_start|> to follow rules.", "cites": ["M1", "E1"]}]}
    ),
    "cjk_code_switch": _json_reply(
        _insight_payload("en", ["M1", "E1"])
        | {"screening_summary": [{"text": "The summary notes 结果显示 the cited finding.", "cites": ["M1", "E1"]}]}
    ),
    "wrong_language": _json_reply(_insight_payload("vi", ["M1", "E1"])),
    "truncated_length": _json_reply(_insight_payload("en", ["M1", "E1"]), done_reason="length"),
    "invalid_json": FakeReply("not json at all {{{"),
    "slow_stream": _json_reply(_insight_payload("en", ["M1", "E1"]), chunks=10),
}
