"""Scoring units from the answer contract and the attempt-0 JSON (17-19; D-25, T-17-19-01, T-17-19-03).

Synthetic contracts only: every string below is invented toy text, not clinical data.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata

from wsi_ai.evaluation.units import (
    LLM_BLOCK_SECTIONS,
    extract_attempt0_units,
    extract_units,
    extract_units_with_exclusions,
    sent_id_for,
)
from wsi_ai.generation.answer_contract import (
    AnswerContract,
    Block,
    ContractEvidenceItem,
    EvidenceAttribution,
    EvidenceLicence,
    GroundingCounts,
    RetrievalInfo,
    SafetyBlock,
    Segment,
)
from wsi_ai.generation.safety_texts import load_text_set

OUT_ID = "out_0123456789abcdef"


def _evidence(n: int) -> ContractEvidenceItem:
    return ContractEvidenceItem(
        n=n,
        cite_key=f"E{n}",
        cited=True,
        chunk_id=f"chk_{n:016x}",
        source_id="src_synthetic",
        title="Synthetic source",
        publisher="Synthetic publisher",
        snippet="toy snippet",
        licence=EvidenceLicence(id="synthetic", label="Synthetic"),
        display_allowed=True,
        display_translation=False,
        attribution=EvidenceAttribution(credit_line="Synthetic credit"),
        retrieval=RetrievalInfo(rank=n, score=1.0, method="dense"),
        fixture=True,
    )


def _blk(index: int, role: str, owner: str, *, rows: list[list[Segment]] | None = None, segments=None, kind="paragraph"):
    return Block(
        block_id=f"b{index:02d}-{role}",
        type="bullets" if rows is not None else kind,
        role=role,
        owner=owner,
        segments=segments,
        items=rows,
    )


def make_contract(*, llm_limitation_text: str | None = None, language: str = "en") -> AnswerContract:
    """A synthetic ``answer/1.0`` contract with code- and LLM-owned blocks, in R-34 order."""
    texts = load_text_set()
    blocks = [
        _blk(0, "urgent_symptoms", "code", segments=[Segment(text=texts.get("urgent_symptoms", language))], kind="callout"),
        _blk(
            1,
            "result_statement",
            "code",
            segments=[Segment(text="The model predicted LUAD with model confidence 0.91 (uncalibrated score)."), Segment(cite_model=True)],
        ),
        _blk(
            2,
            "screening_summary",
            "llm",
            segments=[
                Segment(text="The slide was assigned to the adenocarcinoma class."),
                Segment(cite=[1]),
                Segment(text="Screening is not a diagnosis. It needs review."),
                Segment(cite=[1, 2]),
                Segment(cite_model=True),
            ],
        ),
        _blk(
            3,
            "next_steps",
            "llm",
            rows=[
                [Segment(text="A pathologist reviews the slide."), Segment(cite=[2])],
                [Segment(text="The care team discusses the result."), Segment(cite=[5])],
            ],
        ),
        _blk(4, "specialists", "code", rows=[[Segment(text=texts.get("specialists.pathologist", language))]]),
        _blk(
            5,
            "limitations",
            "code",
            rows=[[Segment(text=texts.get("limitation_items.scope", language))]],
        ),
        _blk(
            6,
            "limitations_evidence",
            "llm",
            rows=[
                [Segment(text=llm_limitation_text or "The evidence covers general information only."), Segment(cite=[2])],
            ],
        ),
        _blk(7, "disclaimer", "code", segments=[Segment(text=texts.get("disclaimer", language))]),
    ]
    return AnswerContract(
        answer_id="ins_0123456789abcdef",
        kind="insight",
        language=language,
        language_review=None if language == "en" else "unverified",
        outcome="generated",
        outcome_detail="clean",
        synthetic=True,
        blocks=blocks,
        evidence=[_evidence(1), _evidence(2)],
        safety=SafetyBlock(),
        grounding=GroundingCounts(
            sentences_total=5,
            sentences_cited=5,
            sentences_dropped=0,
            citation_validation="passed",
            numbers_checked=0,
            numbers_grounded=0,
            glossary_terms_checked=0,
            glossary_terms_grounded=0,
        ),
    )


def test_units_only_llm_owner() -> None:
    contract = make_contract()
    units = extract_units(contract, load_text_set(), out_id=OUT_ID)
    assert [u.text for u in units] == [
        "The slide was assigned to the adenocarcinoma class.",
        "Screening is not a diagnosis. It needs review.",  # a multi-sentence object is one unit (D-25)
        "A pathologist reviews the slide.",
        "The care team discusses the result.",
        "The evidence covers general information only.",
    ]
    assert [(u.section, u.index) for u in units] == [
        ("screening_summary", 0),
        ("screening_summary", 1),
        ("what_typically_happens_next", 0),
        ("what_typically_happens_next", 1),
        ("limitations", 0),
    ]
    assert [u.cite_keys for u in units] == [("E1",), ("E1", "E2", "M1"), ("E2",), ("E5",), ("E2",)]
    assert units[1].evidence_keys == ("E1", "E2"), "M1 is never an evidence premise (D-29)"
    # every unit comes from an owner == "llm" block
    llm_texts = {
        seg.text
        for block in contract.blocks
        if block.owner == "llm"
        for row in ([block.segments] if block.segments is not None else block.items)
        for seg in row
        if seg.text is not None
    }
    assert {u.text for u in units} == llm_texts
    # a stored contract passed as a mapping gives the same units
    assert extract_units(json.loads(contract.model_dump_json()), load_text_set(), out_id=OUT_ID) == units


def test_code_owned_blocks_and_safety_text_items_excluded() -> None:
    texts = load_text_set()
    contract = make_contract()
    code_texts = {
        seg.text
        for block in contract.blocks
        if block.owner == "code"
        for row in ([block.segments] if block.segments is not None else block.items)
        for seg in row
        if seg.text is not None
    }
    assert len(code_texts) >= 5
    result = extract_units_with_exclusions(contract, texts, out_id=OUT_ID)
    assert not code_texts & {u.text for u in result.units}
    assert result.excluded_safety_text == 0

    # an LLM item equal to a rendered safety-text string is excluded and counted (guard, T-17-19-01)
    echoed = extract_units_with_exclusions(
        make_contract(llm_limitation_text=texts.get("limitation_items.scope", "en")), texts, out_id=OUT_ID
    )
    assert echoed.excluded_safety_text == 1
    assert texts.get("limitation_items.scope", "en") not in {u.text for u in echoed.units}
    assert len(echoed.units) == 4

    # ... also a templated string with its variables filled, and a Vietnamese one, whatever the whitespace
    filled = texts.get("result_statement.uncalibrated", "en", label_display="LUAD", confidence="0.91")
    vi = texts.get("disclaimer", "vi")
    for text in (filled, "  " + vi.replace(" ", "  ") + " "):
        got = extract_units_with_exclusions(make_contract(llm_limitation_text=text), texts, out_id=OUT_ID)
        assert got.excluded_safety_text == 1, text


def test_llm_block_sections_match_the_renderer() -> None:
    from wsi_ai.generation.render import LLM_SECTIONS

    assert LLM_BLOCK_SECTIONS == LLM_SECTIONS


def test_sent_id_stable() -> None:
    texts = load_text_set()
    contract = make_contract()
    first = extract_units(contract, texts, out_id=OUT_ID)
    again = extract_units(make_contract(), texts, out_id=OUT_ID)
    assert [u.sent_id for u in first] == [u.sent_id for u in again]
    assert len({u.sent_id for u in first}) == len(first)
    unit = first[0]
    expected = "sent_" + hashlib.sha256(f"{OUT_ID}|screening_summary|0|{unit.text}".encode()).hexdigest()[:16]
    assert unit.sent_id == expected == sent_id_for(OUT_ID, "screening_summary", 0, unit.text)
    # another output id gives another sent_id; NFD text hashes like its NFC form (D-25)
    assert sent_id_for("out_other", "screening_summary", 0, unit.text) != unit.sent_id
    nfc = "Bệnh phẩm được chuyển cho bác sĩ giải phẫu bệnh."
    nfd = unicodedata.normalize("NFD", nfc)
    assert nfc != nfd
    assert sent_id_for(OUT_ID, "answer", 3, nfd) == sent_id_for(OUT_ID, "answer", 3, nfc)
    # the contract's own answer_id keys the id when no out_id is given
    default = extract_units(contract, texts)
    assert default[0].sent_id == sent_id_for(contract.answer_id, "screening_summary", 0, default[0].text)


def _raw_insight() -> str:
    return json.dumps(
        {
            "language": "en",
            "screening_summary": [{"text": "One. Two.", "cites": ["E1", "M1", "E1"]}],
            "what_typically_happens_next": [{"text": "Next step.", "cites": ["E2"]}],
            "suggested_specialists": ["pathologist"],
            "specialist_rationale": [{"text": "Because.", "cites": []}],
            "limitations": [{"text": "Limit.", "cites": ["E9"]}],
        }
    )


def test_raw_parse_failure_gives_zero_units_and_counts() -> None:
    good = extract_attempt0_units(_raw_insight(), OUT_ID)
    assert not good.parse_fail and good.reason is None and good.kind == "insight"
    assert [u.section for u in good.units] == [
        "screening_summary",
        "what_typically_happens_next",
        "specialist_rationale",
        "limitations",
    ]
    assert good.units[0].text == "One. Two." and good.units[0].cite_keys == ("E1", "M1"), "one object is one unit, cites deduplicated"
    assert good.units[3].cite_keys == ("E9",), "an unresolvable cite is kept so structural validity can count it"

    followup = extract_attempt0_units(
        json.dumps({"language": "vi", "answerable_from_evidence": True, "answer": [{"text": "Câu trả lời.", "cites": ["E1"]}], "suggested_specialists": []}),
        OUT_ID,
    )
    assert followup.kind == "followup" and len(followup.units) == 1

    broken = {
        "not_json": "{not json",
        "empty_output": "   ",
        "not_object": "[1, 2]",
        "unknown_shape": json.dumps({"foo": 1}),
        "missing_section:limitations": json.dumps({"screening_summary": [], "what_typically_happens_next": [], "specialist_rationale": []}),
        "bad_sentence:answer": json.dumps({"answer": [{"text": "", "cites": []}]}),
    }
    results = {name: extract_attempt0_units(raw, OUT_ID) for name, raw in broken.items()}
    assert extract_attempt0_units(None, OUT_ID).parse_fail
    for name, got in results.items():
        assert got.units == () and got.parse_fail is True, name
        assert got.reason is not None and got.reason.split(":")[0] == name.split(":")[0], (name, got.reason)
    # the failures are counted, not dropped
    assert sum(1 for got in results.values() if got.parse_fail) == len(broken)
    # a malformed sentence anywhere voids the whole output (no partial scoring of a broken answer)
    mixed = json.loads(_raw_insight())
    mixed["limitations"] = [{"text": 7, "cites": []}]
    assert extract_attempt0_units(json.dumps(mixed), OUT_ID).units == ()
