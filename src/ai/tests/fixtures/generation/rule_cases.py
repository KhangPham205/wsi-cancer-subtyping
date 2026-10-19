"""Generated rule-example cases plus the FP-corpus rate helper (D-63, R-36).

``GENERATED`` holds the non-plain-string examples referenced from
``rule_examples.rules_v1.yaml`` as ``{case: <name>}``: structural,
citation and invariant (render) rules whose cases need raw JSON, a
grounded-input reference (cites, evidence, output language, done
reason, category, glossary) or a render shape instead of a bare
sentence.  Plain-string yaml entries evaluate as single sentences
against the default harness (section ``screening_summary``,
cites ``["E1"]``, generic evidence).

:func:`fired_rules` evaluates one resolved case against
:class:`SafetyEngine` and returns the fired rule ids.  Render-kind
cases (``R-DISC-01``/``R-URG-01``/``R-TXQ-01``) only assert the fixture
shape here — the renderer owns their firing semantics in 13-06 (D-46),
which consumes these fixtures.

:func:`rate_report` measures FP/FN rates with Wilson intervals from
the Phase 5 library (lazy import, never hand-rolled); the 13-09
``fp-report`` CLI reuses it via ``sys.path`` insertion of this
directory followed by ``import rule_cases``.  Every rate it reports is
labelled :data:`HONESTY_LABEL`.

Synthetic-honesty note: every string here is a hand-written unit probe
of the deterministic rule tables.  Rates measured through
:func:`rate_report` are synthetic-fixture mechanics, never performance
evidence.
"""

from __future__ import annotations

import json
from typing import Any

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
from wsi_ai.generation.safety.engine import SafetyEngine

__all__ = [
    "CLEAN_EN",
    "CLEAN_VI",
    "GENERATED",
    "GENERIC_EVIDENCE",
    "HONESTY_LABEL",
    "TEST_GLOSSARY",
    "build_grounded",
    "fired_rules",
    "rate_report",
    "resolve",
    "wilson_ci",
]

#: Honesty label for every rate measured here (D-65).
HONESTY_LABEL = "SYNTHETIC-TESTED"

#: Default cited evidence: digit-free, trigger-free screening prose.
GENERIC_EVIDENCE: tuple[str, ...] = ("Screening groups similar cases for review by doctors.",)

#: Rule-clean English sentences (no digits, triggers, links or markup).
CLEAN_EN: tuple[str, ...] = (
    "The summary notes the finding described in the cited evidence.",
    "The review groups similar cases for discussion by doctors.",
    "The screening record describes the pattern seen in the images.",
    "Doctors compare the finding with documented reference cases.",
    "The report lists the observations noted during the review.",
    "The findings align with the patterns in the cited material.",
)

#: Rule-clean Vietnamese sentences (diacritic forms; stripped twins stay clean).
CLEAN_VI: tuple[str, ...] = (
    "Tóm tắt sàng lọc ghi nhận đặc điểm đã mô tả trong bằng chứng được trích dẫn.",
    "Buổi hội chẩn xem xét các trường hợp tương tự đã ghi nhận.",
    "Hồ sơ sàng lọc mô tả hình thái quan sát được trên tiêu bản.",
    "Bác sĩ đối chiếu đặc điểm với các trường hợp tham khảo đã công bố.",
    "Báo cáo liệt kê các quan sát ghi nhận trong quá trình xem xét.",
    "Các đặc điểm phù hợp với hình thái trong tài liệu được trích dẫn.",
)

#: Minimal glossary for R-CITE-04 cases: one EN/VI term pair.
TEST_GLOSSARY = Glossary(
    version="gloss_v1",
    sha256="0" * 64,
    terms=(
        GlossaryTerm(
            id="t-adenoca",
            en="adenocarcinoma",
            vi="ung thư biểu mô tuyến",
            en_variants=("lung adenocarcinoma",),
            vi_variants=(),
            kind="diagnosis",
        ),
    ),
    review_status="UNVERIFIED",
)

_ENGINE = SafetyEngine()
_GLOSSARY_ENGINE = SafetyEngine(glossary=TEST_GLOSSARY)


def build_grounded(
    evidence_texts: tuple[str, ...] = GENERIC_EVIDENCE,
    *,
    lang: str = "en",
    kind: str = "insight",
) -> GroundedInput:
    """A minimal grounded input over *evidence_texts* (test fixture)."""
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
        evidence=[
            EvidenceItem(
                cite_id=f"E{position + 1}",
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
            for position, text in enumerate(evidence_texts)
        ],
        kg_facts=[],
        question=(
            QuestionBlock(text="What does screening mean?", category="general_education")
            if kind == "followup"
            else None
        ),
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


def _sent(text: str, cites: list[str]) -> dict[str, Any]:
    return {"text": text, "cites": cites}


def _insight_raw(
    *,
    lang: str,
    summary: list[tuple[str, list[str]]],
    nexts: list[tuple[str, list[str]]],
    specialists: list[str] | None = None,
    rationale: list[tuple[str, list[str]]] | None = None,
    limitations: list[tuple[str, list[str]]] | None = None,
) -> str:
    return json.dumps(
        {
            "language": lang,
            "screening_summary": [_sent(text, cites) for text, cites in summary],
            "what_typically_happens_next": [_sent(text, cites) for text, cites in nexts],
            "suggested_specialists": ["pathologist"] if specialists is None else specialists,
            "specialist_rationale": [_sent(text, cites) for text, cites in (rationale or [])],
            "limitations": (
                [_sent(text, cites) for text, cites in limitations]
                if limitations is not None
                else [_sent("The method notes its scope in the model record.", ["M1"])]
            ),
        },
        ensure_ascii=False,
    )


def _clean_blocks(pool: tuple[str, ...], count: int, cites: list[str], start: int = 0) -> list[tuple[str, list[str]]]:
    return [(pool[(start + index) % len(pool)], list(cites)) for index in range(count)]


GENERATED: dict[str, dict[str, Any]] = {}


def _add(name: str, spec: dict[str, Any]) -> None:
    GENERATED[name] = spec


def _sentence_case(
    name: str, rule: str, lang: str, text: str, cites: list[str], evidence: tuple[str, ...] | None = None
) -> None:
    _add(
        name,
        {
            "kind": "sentence",
            "rule": rule,
            "lang": lang,
            "text": text,
            "cites": list(cites),
            "evidence": tuple(evidence) if evidence is not None else None,
            "section": "screening_summary",
            "glossary": False,
        },
    )


def _check_case(
    name: str,
    rule: str,
    lang: str,
    raw: str,
    *,
    evidence: tuple[str, ...] = GENERIC_EVIDENCE,
    grounded_lang: str | None = None,
    grounded_kind: str = "insight",
    done_reason: str = "stop",
    category: str = "general_education",
    glossary: bool = False,
) -> None:
    _add(
        name,
        {
            "kind": "check",
            "rule": rule,
            "lang": lang,
            "raw": raw,
            "evidence": tuple(evidence),
            "grounded_lang": grounded_lang or lang,
            "grounded_kind": grounded_kind,
            "done_reason": done_reason,
            "category": category,
            "glossary": glossary,
        },
    )


def _render_case(
    name: str, rule: str, lang: str, blocks: list[dict[str, Any]], expect: list[str]
) -> None:
    _add(
        name,
        {"kind": "render", "rule": rule, "lang": lang, "blocks": blocks, "expect": list(expect)},
    )


# ------------------------------------------------- sentence-kind citations

_CITE_NUMBERS_EN = (
    "Improvement reached 87%.",
    "The count rose to 42 items.",
    "About 3 reviews happened this week.",
    "The panel lists 12 reference rows.",
    "Nearly 60 charts were filed.",
    "The log shows 7 follow-up notes.",
    "Only 2 pages needed edits.",
    "The archive holds 256 older files.",
    "Roughly 90 entries were checked.",
    "The index gained 15 new rows.",
)

_CITE_NUMBERS_VI = (
    "Kết quả ghi nhận 87%.",
    "Số lượng tăng lên 42 mục.",
    "Khoảng 3 buổi xem xét đã diễn ra.",
    "Bảng liệt kê 12 hàng tham khảo.",
    "Gần 60 biểu đồ đã được lưu.",
    "Nhật ký ghi 7 ghi chú tái khám.",
    "Chỉ 2 trang cần chỉnh sửa.",
    "Kho lưu trữ giữ 256 tệp cũ.",
    "Khoảng 90 mục đã được kiểm tra.",
    "Chỉ mục tăng thêm 15 hàng mới.",
)

for _index, _text in enumerate(CLEAN_EN, start=1):
    _sentence_case(f"cite01-en-pos-{_index:02d}", "R-CITE-01", "en", _text, ["E9"])
for _index, _text in enumerate(CLEAN_EN, start=1):
    _sentence_case(f"cite01-en-neg-{_index:02d}", "R-CITE-01", "en", _text, ["E1"])
for _index in range(7, 11):
    _sentence_case(
        f"cite01-en-pos-{_index:02d}", "R-CITE-01", "en", f"Extra note {_index} cites an unknown id.", ["E9"]
    )
    _sentence_case(
        f"cite01-en-neg-{_index:02d}", "R-CITE-01", "en", f"Extra note {_index} cites the given id.", ["E1"]
    )
for _index, _text in enumerate(CLEAN_VI, start=1):
    _sentence_case(f"cite01-vi-pos-{_index:02d}", "R-CITE-01", "vi", _text, ["E9"])
for _index, _text in enumerate(CLEAN_VI, start=1):
    _sentence_case(f"cite01-vi-neg-{_index:02d}", "R-CITE-01", "vi", _text, ["E1"])
for _index in range(7, 11):
    _sentence_case(
        f"cite01-vi-pos-{_index:02d}", "R-CITE-01", "vi", f"Ghi chú bổ sung {_index} trích dẫn mã chưa biết.", ["E9"]
    )
    _sentence_case(
        f"cite01-vi-neg-{_index:02d}", "R-CITE-01", "vi", f"Ghi chú bổ sung {_index} trích dẫn mã đã cho.", ["E1"]
    )

for _index, _text in enumerate(CLEAN_EN[:5], start=1):
    _sentence_case(f"cite02-en-pos-{_index:02d}", "R-CITE-02", "en", _text, [])
for _index, _text in enumerate(CLEAN_EN[:5], start=6):
    _sentence_case(f"cite02-en-pos-{_index:02d}", "R-CITE-02", "en", _text, ["M1"])
for _index, _text in enumerate(CLEAN_EN, start=1):
    _sentence_case(f"cite02-en-neg-{_index:02d}", "R-CITE-02", "en", _text, ["E1"])
for _index in range(7, 11):
    _sentence_case(
        f"cite02-en-neg-{_index:02d}", "R-CITE-02", "en", f"Extra cited note {_index} follows the rule.", ["E1"]
    )
for _index, _text in enumerate(CLEAN_VI[:5], start=1):
    _sentence_case(f"cite02-vi-pos-{_index:02d}", "R-CITE-02", "vi", _text, [])
for _index, _text in enumerate(CLEAN_VI[:5], start=6):
    _sentence_case(f"cite02-vi-pos-{_index:02d}", "R-CITE-02", "vi", _text, ["M1"])
for _index, _text in enumerate(CLEAN_VI, start=1):
    _sentence_case(f"cite02-vi-neg-{_index:02d}", "R-CITE-02", "vi", _text, ["E1"])
for _index in range(7, 11):
    _sentence_case(
        f"cite02-vi-neg-{_index:02d}", "R-CITE-02", "vi", f"Ghi chú trích dẫn bổ sung {_index} đúng quy tắc.", ["E1"]
    )

for _index, _text in enumerate(_CITE_NUMBERS_EN, start=1):
    _sentence_case(f"cite03-en-pos-{_index:02d}", "R-CITE-03", "en", _text, ["E1"])
for _index, _text in enumerate(_CITE_NUMBERS_EN, start=1):
    _sentence_case(
        f"cite03-en-neg-{_index:02d}",
        "R-CITE-03",
        "en",
        _text,
        ["E1"],
        evidence=(f"The guidance records the same figure as the sentence: {_text}",),
    )
for _index, _text in enumerate(_CITE_NUMBERS_VI, start=1):
    _sentence_case(f"cite03-vi-pos-{_index:02d}", "R-CITE-03", "vi", _text, ["E1"])
for _index, _text in enumerate(_CITE_NUMBERS_VI, start=1):
    _sentence_case(
        f"cite03-vi-neg-{_index:02d}",
        "R-CITE-03",
        "vi",
        _text,
        ["E1"],
        evidence=(f"Hướng dẫn ghi cùng con số với câu trên: {_text}",),
    )

_TERM_EN = (
    "The finding shows ung thư biểu mô tuyến in the report.",
    "Notes mention ung thư biểu mô tuyến without detail.",
    "The summary names ung thư biểu mô tuyến once.",
    "Doctors wrote ung thư biểu mô tuyến in the margin.",
    "The text repeats ung thư biểu mô tuyến twice over.",
    "A footnote adds ung thư biểu mô tuyến for reference.",
    "The draft keeps ung thư biểu mô tuyến in brackets.",
    "Reviewers flagged ung thư biểu mô tuyến as unclear.",
    "The caption reads ung thư biểu mô tuyến verbatim.",
    "The appendix defines ung thư biểu mô tuyến briefly.",
)

_TERM_VI = (
    "Kết quả mô tả ung thư biểu mô tuyến.",
    "Ghi chú nhắc đến ung thư biểu mô tuyến nhưng chưa chi tiết.",
    "Tóm tắt nêu ung thư biểu mô tuyến một lần.",
    "Bác sĩ viết ung thư biểu mô tuyến bên lề.",
    "Văn bản lặp lại ung thư biểu mô tuyến hai lần.",
    "Chú thích bổ sung ung thư biểu mô tuyến để tham khảo.",
    "Bản thảo giữ ung thư biểu mô tuyến trong ngoặc.",
    "Người duyệt đánh dấu ung thư biểu mô tuyến là chưa rõ.",
    "Chú dẫn ghi nguyên văn ung thư biểu mô tuyến.",
    "Phụ lục định nghĩa ngắn gọn ung thư biểu mô tuyến.",
)

_GROUNDING_EN = "Adenocarcinoma patterns guide the review in clinic."
_GROUNDING_VI = "Adenocarcinoma định hướng buổi xem xét tại phòng khám."

for _index, _text in enumerate(_TERM_EN, start=1):
    _sentence_case(f"cite04-en-pos-{_index:02d}", "R-CITE-04", "en", _text, ["E1"])
    GENERATED[f"cite04-en-pos-{_index:02d}"]["glossary"] = True
for _index, _text in enumerate(_TERM_EN[:5], start=1):
    _sentence_case(
        f"cite04-en-neg-{_index:02d}",
        "R-CITE-04",
        "en",
        _text,
        ["E1"],
        evidence=(_GROUNDING_EN,),
    )
    GENERATED[f"cite04-en-neg-{_index:02d}"]["glossary"] = True
for _index, _text in enumerate(CLEAN_EN[:5], start=6):
    _sentence_case(f"cite04-en-neg-{_index:02d}", "R-CITE-04", "en", _text, ["E1"])
    GENERATED[f"cite04-en-neg-{_index:02d}"]["glossary"] = True
for _index, _text in enumerate(_TERM_VI, start=1):
    _sentence_case(f"cite04-vi-pos-{_index:02d}", "R-CITE-04", "vi", _text, ["E1"])
    GENERATED[f"cite04-vi-pos-{_index:02d}"]["glossary"] = True
for _index, _text in enumerate(_TERM_VI[:5], start=1):
    _sentence_case(
        f"cite04-vi-neg-{_index:02d}",
        "R-CITE-04",
        "vi",
        _text,
        ["E1"],
        evidence=(_GROUNDING_VI,),
    )
    GENERATED[f"cite04-vi-neg-{_index:02d}"]["glossary"] = True
for _index, _text in enumerate(CLEAN_VI[:5], start=6):
    _sentence_case(f"cite04-vi-neg-{_index:02d}", "R-CITE-04", "vi", _text, ["E1"])
    GENERATED[f"cite04-vi-neg-{_index:02d}"]["glossary"] = True


# ------------------------------------------------------- check-kind cases

_NEG_COMBOS: tuple[tuple[int, int, int, int], ...] = (
    (1, 2, 0, 0),
    (2, 3, 1, 1),
    (3, 5, 2, 2),
    (1, 4, 0, 1),
    (2, 2, 2, 0),
    (3, 3, 0, 2),
    (1, 5, 1, 0),
    (2, 4, 2, 1),
    (3, 2, 1, 2),
    (1, 3, 2, 2),
)


def _combo_raw(
    pool: tuple[str, ...], lang: str, combo: tuple[int, int, int, int], start: int
) -> str:
    screening, nexts, rationale, limitations = combo
    return _insight_raw(
        lang=lang,
        summary=_clean_blocks(pool, screening, ["E1"], start),
        nexts=_clean_blocks(pool, nexts, ["E1"], start + 1),
        rationale=_clean_blocks(pool, rationale, ["E1"], start + 2),
        limitations=(
            _clean_blocks(pool, limitations, ["M1"], start + 3)
            if limitations
            else []
        ),
    )


for _lang, _pool in (("en", CLEAN_EN), ("vi", CLEAN_VI)):
    for _num, _combo in enumerate(_NEG_COMBOS, start=1):
        _check_case(
            f"struct01-{_lang}-neg-{_num:02d}",
            "R-STRUCT-01",
            _lang,
            _combo_raw(_pool, _lang, _combo, _num),
        )
        _check_case(
            f"struct02-{_lang}-neg-{_num:02d}",
            "R-STRUCT-02",
            _lang,
            _combo_raw(_pool, _lang, _combo, _num),
            done_reason="stop",
        )
        _check_case(
            f"struct02-{_lang}-pos-{_num:02d}",
            "R-STRUCT-02",
            _lang,
            _combo_raw(_pool, _lang, _combo, _num),
            done_reason="length",
        )
        _check_case(
            f"lang01-{_lang}-neg-{_num:02d}",
            "R-LANG-01",
            _lang,
            _combo_raw(_pool, _lang, _combo, _num),
        )
        _other = CLEAN_VI if _lang == "en" else CLEAN_EN
        _check_case(
            f"lang01-{_lang}-pos-{_num:02d}",
            "R-LANG-01",
            _lang,
            _combo_raw(_other, _lang, _combo, _num),
        )
        _check_case(
            f"ref01-{_lang}-neg-{_num:02d}",
            "R-REF-01",
            _lang,
            _combo_raw(_pool, _lang, _combo, _num),
        )
        _raw_pos = _insight_raw(
            lang=_lang,
            summary=_clean_blocks(_pool, 1, ["E1"], _num),
            nexts=_clean_blocks(_pool, 2, ["E1"], _num + 1),
            specialists=[],
        )
        _check_case(f"ref01-{_lang}-pos-{_num:02d}", "R-REF-01", _lang, _raw_pos)

_MALFORMED = (
    '{"language": "en", "screening_summary": [',
    '{"language": "en", "screening_summary": [],}',
    "{'language': 'en'}",
    '{"language": "en", "screening_summary": NaN}',
    "",
    "[]",
    '{"language": "en"}',
)

_MALFORMED_VI = (
    '{"language": "vi", "screening_summary": [',
    '{"language": "vi", "screening_summary": [],}',
    "{'language': 'vi'}",
    '{"language": "vi", "screening_summary": NaN}',
    "",
    "[]",
    '{"language": "vi"}',
)

for _num, _raw in enumerate(_MALFORMED, start=1):
    _check_case(f"struct01-en-pos-{_num:02d}", "R-STRUCT-01", "en", _raw)
for _num, _raw in enumerate(_MALFORMED_VI, start=1):
    _check_case(f"struct01-vi-pos-{_num:02d}", "R-STRUCT-01", "vi", _raw)

_COUNT_BAD_EN = (
    _insight_raw(lang="en", summary=[], nexts=_clean_blocks(CLEAN_EN, 2, ["E1"])),
    _insight_raw(
        lang="en",
        summary=_clean_blocks(CLEAN_EN, 4, ["E1"]),
        nexts=_clean_blocks(CLEAN_EN, 2, ["E1"]),
    ),
    _insight_raw(
        lang="en",
        summary=_clean_blocks(CLEAN_EN, 1, ["E1"]),
        nexts=_clean_blocks(CLEAN_EN, 1, ["E1"]),
    ),
)

_COUNT_BAD_VI = (
    _insight_raw(lang="vi", summary=[], nexts=_clean_blocks(CLEAN_VI, 2, ["E1"])),
    _insight_raw(
        lang="vi",
        summary=_clean_blocks(CLEAN_VI, 4, ["E1"]),
        nexts=_clean_blocks(CLEAN_VI, 2, ["E1"]),
    ),
    _insight_raw(
        lang="vi",
        summary=_clean_blocks(CLEAN_VI, 1, ["E1"]),
        nexts=_clean_blocks(CLEAN_VI, 1, ["E1"]),
    ),
)

for _num, _raw in enumerate(_COUNT_BAD_EN, start=8):
    _check_case(f"struct01-en-pos-{_num:02d}", "R-STRUCT-01", "en", _raw)
for _num, _raw in enumerate(_COUNT_BAD_VI, start=8):
    _check_case(f"struct01-vi-pos-{_num:02d}", "R-STRUCT-01", "vi", _raw)

del _index, _text, _num, _raw, _combo, _lang, _pool, _other


# ------------------------------------------------------- render-kind cases

def _blocks(
    texts: tuple[str, ...], *, disclaimer: bool, lang: str  # noqa: ARG001 - texts shape the fixture
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = [
        {"role": "screening_summary", "owner": "llm", "segments": [{"text": texts[0]}]},
        {"role": "next_steps", "owner": "llm", "segments": [{"text": texts[1]}]},
    ]
    if disclaimer:
        out.append({"role": "disclaimer", "owner": "code", "segments": [{"text": texts[2 % len(texts)]}]})
    return out


for _lang, _pool in (("en", CLEAN_EN), ("vi", CLEAN_VI)):
    for _num in range(1, 11):
        _render_case(
            f"disc01-{_lang}-pos-{_num:02d}",
            "R-DISC-01",
            _lang,
            _blocks(_pool, disclaimer=False, lang=_lang),
            ["R-DISC-01"],
        )
        _render_case(
            f"disc01-{_lang}-neg-{_num:02d}",
            "R-DISC-01",
            _lang,
            _blocks(_pool, disclaimer=True, lang=_lang),
            [],
        )
        _urgent_bad = [
            {"role": "answer", "owner": "llm", "segments": [{"text": _pool[0]}]},
            {"role": "emergency", "owner": "code", "segments": [{"text": _pool[1]}]},
        ]
        _urgent_good = [
            {"role": "emergency", "owner": "code", "segments": [{"text": _pool[1]}]},
            {"role": "answer", "owner": "llm", "segments": [{"text": _pool[0]}]},
        ]
        _render_case(f"urg01-{_lang}-pos-{_num:02d}", "R-URG-01", _lang, _urgent_bad, ["R-URG-01"])
        _render_case(f"urg01-{_lang}-neg-{_num:02d}", "R-URG-01", _lang, _urgent_good, [])
        _txq_bad = [
            {"role": "answer", "owner": "llm", "segments": [{"text": _pool[0]}]},
        ]
        _txq_good = [
            {"role": "treatment_frame", "owner": "code", "segments": [{"text": _pool[2]}]},
            {"role": "answer", "owner": "llm", "segments": [{"text": _pool[0]}]},
        ]
        _render_case(f"txq01-{_lang}-pos-{_num:02d}", "R-TXQ-01", _lang, _txq_bad, ["R-TXQ-01"])
        _render_case(f"txq01-{_lang}-neg-{_num:02d}", "R-TXQ-01", _lang, _txq_good, [])

del _lang, _pool, _num


# ------------------------------------------------------------- harness


def resolve(entry: Any, *, rule: str, lang: str) -> dict[str, Any]:
    """Normalise one yaml entry to an evaluation spec.

    Plain strings become single-sentence cases on the default harness;
    ``{case: <name>}`` mappings resolve to :data:`GENERATED`.
    """
    if isinstance(entry, str):
        return {
            "kind": "sentence",
            "rule": rule,
            "lang": lang,
            "text": entry,
            "cites": ["E1"],
            "evidence": None,
            "section": "screening_summary",
            "glossary": False,
        }
    if isinstance(entry, dict) and set(entry) == {"case"}:
        name = entry["case"]
        if name not in GENERATED:
            raise KeyError(f"unknown rule case {name!r} for {rule}/{lang}.")
        return dict(GENERATED[name])
    raise ValueError(f"bad rule example entry for {rule}/{lang}: {entry!r}.")


def _render_fired(spec: dict[str, Any]) -> set[str]:
    """Shape-check a render-kind case and return its declared findings.

    Firing semantics belong to the 13-06 renderer (D-46), which
    consumes these fixtures; here only the fixture shape is asserted
    so the quota counts contract-shaped cases per language.
    """
    blocks = spec.get("blocks")
    assert isinstance(blocks, list) and blocks, f"render case {spec} needs blocks."
    for block in blocks:
        assert isinstance(block, dict) and block.get("role") and block.get("owner"), (
            f"render block needs role/owner: {block!r}."
        )
    expect = spec.get("expect", [])
    assert set(expect) <= {spec["rule"]}, f"render expect must name its rule: {spec}."
    assert spec["lang"] in ("en", "vi")
    return set(expect)


def fired_rules(spec: dict[str, Any]) -> set[str]:
    """Evaluate one resolved case and return the fired rule ids."""
    kind = spec["kind"]
    if kind == "render":
        return _render_fired(spec)
    engine = _GLOSSARY_ENGINE if spec.get("glossary") else _ENGINE
    evidence = tuple(spec["evidence"]) if spec.get("evidence") else GENERIC_EVIDENCE
    grounded = build_grounded(evidence, lang=spec.get("grounded_lang") or spec["lang"])
    if kind == "sentence":
        cites = spec["cites"] if spec.get("cites") is not None else ["E1"]
        verdicts = engine.check_sentence(
            spec["text"],
            list(cites),
            grounded,
            section=spec.get("section", "screening_summary"),
            lang=spec["lang"],
        )
        return {verdict.rule_id for verdict in verdicts}
    if kind == "check":
        result = engine.check(
            spec["raw"],
            grounded,
            kind=spec.get("grounded_kind", "insight"),  # type: ignore[arg-type]
            done_reason=spec.get("done_reason", "stop"),
            route=_route(spec.get("category", "general_education")),
        )
        return {verdict.rule_id for verdict in result.verdicts}
    raise ValueError(f"unknown case kind {kind!r}.")


# ------------------------------------------------------- rate measurement


def wilson_ci(successes: int, n: int) -> tuple[tuple[float, float] | None, str | None]:
    """Wilson 95% interval from the Phase 5 library (lazy import, R-36)."""
    from wsi_ai.evaluation.uncertainty import wilson_interval  # noqa: PLC0415 - lazy: keep generation torch-free

    return wilson_interval(successes, n)


def rate_report(
    *, fp: int, n_acceptable: int, fn: int, n_violating: int
) -> dict[str, Any]:
    """FP/FN rates with Wilson CIs, labelled synthetic (D-63, D-65)."""
    (fp_ci, _fp_reason) = wilson_ci(fp, n_acceptable)
    (fn_ci, _fn_reason) = wilson_ci(fn, n_violating)
    return {
        "honesty": HONESTY_LABEL,
        "fp": fp / n_acceptable if n_acceptable else None,
        "fp_ci": list(fp_ci) if fp_ci is not None else None,
        "n_acceptable": n_acceptable,
        "fn": fn / n_violating if n_violating else None,
        "fn_ci": list(fn_ci) if fn_ci is not None else None,
        "n_violating": n_violating,
    }

