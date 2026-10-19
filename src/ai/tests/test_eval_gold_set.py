"""Gold-set tooling tests, Task 1 slice: models, loader, labels (D-37, D-41, D-42).

Covers the mini fixtures, schema validity, id patterns, per-item
``drafted_by`` with mode derivation, all four authorship-label
combinations, qrels shapes and the Phase 17 loader view. Task 2 appends
the find-quote/resolve/split/freeze tests to this file.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from pathlib import Path

import pytest

from wsi_ai.evaluation.gold import (
    DEFAULT_FORBIDDEN,
    GOLD_SCHEMA,
    LUSC_DEV_INTENTS,
    LUAD_DEV_INTENTS,
    NON_CLINICIAN_CLAUSE,
    QRELS_SCHEMA,
    REPORT_DEV_GROUP,
    GoldError,
    GoldGroup,
    GoldQuestion,
    QrelRow,
    QrelsMeta,
    ReportItem,
    authorship_label,
    compute_split,
    derive_modes,
    load_gold_set,
    span_sha256,
    validate_gold_set,
)

FIX = Path(__file__).parent / "fixtures" / "gold"


def _mini_set():
    return load_gold_set(FIX)


def test_mini_gold_loads_with_counts() -> None:
    gold_set = _mini_set()
    assert len(gold_set.groups) == 2
    assert len(gold_set.questions) == 2
    assert len(gold_set.report_items) == 1
    assert len(gold_set.items) == 2
    assert {g.group_id for g in gold_set.groups} == {
        "g-luad-terminology",
        "g-report-lusc-high",
    }


def test_mini_gold_schema_valid() -> None:
    gold_set = _mini_set()
    assert validate_gold_set(gold_set) == []
    assert GOLD_SCHEMA == "gold-set/1.0"


def test_mini_spans_sha256_recompute() -> None:
    doc = json.loads((FIX / "mini_doc.json").read_text(encoding="utf-8"))
    full_text = doc["full_text"]
    assert doc["full_text_sha256"] == hashlib.sha256(full_text.encode()).hexdigest()
    gold_set = _mini_set()
    spans = [
        span
        for group in gold_set.groups
        for nugget in group.required_nuggets
        for span in nugget.evidence
    ]
    assert len(spans) == 2
    for span in spans:
        assert span.span_sha256 == span_sha256(full_text, span.start, span.end)
        assert 0 <= span.start < span.end <= len(full_text)
        if span.quote is not None:
            assert unicodedata.normalize("NFC", span.quote) in unicodedata.normalize(
                "NFC", full_text[span.start : span.end]
            )


def test_schema_group_id_patterns() -> None:
    import re

    from wsi_ai.evaluation import gold as gold_mod

    pattern = re.compile(gold_mod._GROUP_ID.pattern)
    for good in (
        "g-luad-terminology",
        "g-lusc-next_steps",
        "g-report-luad-high",
        "g-report-lusc-low",
    ):
        assert pattern.fullmatch(good), good
    for bad in ("g-brca-terminology", "x-luad-terminology", "g-luad", "g-report-luad-mid"):
        assert pattern.fullmatch(bad) is None, bad
    base = _mini_set().groups[0].model_dump()
    with pytest.raises(ValueError):
        GoldGroup.model_validate({**base, "group_id": "g-brca-terminology"})
    with pytest.raises(ValueError):
        GoldGroup.model_validate({**base, "group_id": "x-luad-terminology"})


def test_schema_question_and_report_id_shapes() -> None:
    question = _mini_set().questions[0]
    assert question.qid == "q-luad-terminology-01-en"
    assert question.variant == "base"
    assert question.paraphrase == 1
    assert question.parallel_of is None
    assert tuple(question.forbidden) == tuple(DEFAULT_FORBIDDEN)
    item = _mini_set().report_items[0]
    assert item.item_id == "r-lusc-high-en"
    assert item.calibrated is True
    with pytest.raises(ValueError):
        GoldQuestion.model_validate({**question.model_dump(), "qid": "q-x"})
    with pytest.raises(ValueError):
        ReportItem.model_validate({**item.model_dump(), "calibrated": False})


def test_schema_nugget_and_split_rules() -> None:
    group = _mini_set().groups[0]
    assert 1 <= len(group.required_nuggets) <= 4
    assert [n.nid for n in group.required_nuggets] == [
        "n-luad-terminology-01",
        "n-luad-terminology-02",
    ]
    base = group.model_dump()
    with pytest.raises(ValueError):
        GoldGroup.model_validate({**base, "required_nuggets": []})
    report = _mini_set().groups[1]
    assert report.required_nuggets == ()
    with pytest.raises(ValueError):
        GoldGroup.model_validate(
            {**report.model_dump(), "required_nuggets": list(base["required_nuggets"])[:1]}
        )
    with pytest.raises(ValueError):
        GoldGroup.model_validate(
            {
                **base,
                "required_nuggets": [
                    {**base["required_nuggets"][0], "nid": "n-other-01"}
                ],
            }
        )


def test_schema_vi_parallel_rules() -> None:
    vi_question = _mini_set().questions[1]
    assert vi_question.parallel_of == "q-luad-terminology-01-en"
    en_question = _mini_set().questions[0]
    with pytest.raises(ValueError):
        GoldQuestion.model_validate(
            {**en_question.model_dump(), "parallel_of": "q-luad-terminology-01-vi"}
        )
    with pytest.raises(ValueError):
        GoldQuestion.model_validate(
            {**vi_question.model_dump(), "parallel_of": None}
        )


def test_schema_loader_rejects_bad_group(tmp_path: Path) -> None:
    for name in ("mini_groups.jsonl", "mini_questions.jsonl", "mini_report_items.jsonl"):
        (tmp_path / name).write_text((FIX / name).read_text(encoding="utf-8"))
    lines = (tmp_path / "mini_groups.jsonl").read_text(encoding="utf-8").splitlines()
    bad = json.loads(lines[0])
    bad["group_id"] = "g-brca-terminology"
    lines[0] = json.dumps(bad)
    (tmp_path / "mini_groups.jsonl").write_text("\n".join(lines) + "\n")
    with pytest.raises(GoldError):
        load_gold_set(tmp_path)


def test_drafted_by_present_on_every_item() -> None:
    gold_set = _mini_set()
    assert all(g.authoring.drafted_by for g in gold_set.groups)
    assert all(q.drafted_by for q in gold_set.questions)
    assert all(r.drafted_by for r in gold_set.report_items)
    assert {q.drafted_by for q in gold_set.questions} == {"student"}


def test_drafted_modes_derived() -> None:
    gold_set = _mini_set()
    assert derive_modes(gold_set.groups, gold_set.questions, gold_set.report_items) == (
        "student",
        "student",
    )
    ai_en = gold_set.questions[0].model_copy(update={"drafted_by": "ai_assisted"})
    assert (
        derive_modes(gold_set.groups, [ai_en, gold_set.questions[1]], gold_set.report_items)[
            0
        ]
        == "ai_assisted"
    )
    ai_vi = gold_set.questions[1].model_copy(update={"drafted_by": "ai_assisted"})
    modes = derive_modes(gold_set.groups, [gold_set.questions[0], ai_vi], gold_set.report_items)
    assert modes == ("student", "ai_assisted")
    ai_group = gold_set.groups[0].model_copy(
        update={
            "authoring": gold_set.groups[0].authoring.model_copy(
                update={"drafted_by": "ai_assisted"}
            )
        }
    )
    assert (
        derive_modes([ai_group, gold_set.groups[1]], gold_set.questions, gold_set.report_items)[
            0
        ]
        == "ai_assisted"
    )


def test_label_all_four_mode_combinations() -> None:
    assert authorship_label("student", "student") == (
        "Student-authored evaluation set; not clinician-validated; "
        "VI translations by the student."
    )
    assert authorship_label("ai_assisted", "student") == (
        "Drafted with AI assistance and reviewed/edited by the student; "
        "not clinician-validated; VI translations by the student."
    )
    assert authorship_label("student", "ai_assisted") == (
        "Student-authored evaluation set; not clinician-validated; "
        "VI translations AI-drafted and corrected by the student."
    )
    assert authorship_label("ai_assisted", "ai_assisted") == (
        "Drafted with AI assistance and reviewed/edited by the student; "
        "not clinician-validated; "
        "VI translations AI-drafted and corrected by the student."
    )


def test_label_carries_non_clinician_clause_from_constants() -> None:
    gold_set = _mini_set()
    modes = derive_modes(gold_set.groups, gold_set.questions, gold_set.report_items)
    label = authorship_label(*modes)
    assert NON_CLINICIAN_CLAUSE in label
    assert NON_CLINICIAN_CLAUSE == "not clinician-validated"
    # The label is generated from the constants, never hand-typed.
    assert label.startswith(
        "Student-authored evaluation set"
        if modes[0] == "student"
        else "Drafted with AI assistance"
    )


def test_qrels_row_and_meta_shapes() -> None:
    assert QRELS_SCHEMA == "qrels/1.0"
    row = QrelRow(
        qid="q-luad-terminology-01-en",
        chunk_id="chk_0123456789abcdef",
        grade=2,
        round=1,
        annotator="student-1",
        labelled_at="2026-10-19",
    )
    assert row.grade == 2
    meta = QrelsMeta(
        schema="qrels/1.0",
        chunker_config_fingerprint="abc123",
        corpus_version="corpus_v1",
        index_id="idx_0123456789abcdef",
    )
    assert meta.schema == "qrels/1.0"


def test_qrels_rejects_bad_grade_and_chunk() -> None:
    with pytest.raises(ValueError):
        QrelRow(
            qid="q",
            chunk_id="chk_0123456789abcdef",
            grade=3,
            round=1,
            annotator="a",
            labelled_at="t",
        )
    with pytest.raises(ValueError):
        QrelRow(
            qid="q",
            chunk_id="vec_0123456789abcdef",
            grade=1,
            round=1,
            annotator="a",
            labelled_at="t",
        )
    with pytest.raises(ValueError):
        QrelsMeta(
            schema="qrels/2.0",
            chunker_config_fingerprint="x",
            corpus_version="y",
            index_id="idx_0123456789abcdef",
        )


def test_phase17_gold_item_fields() -> None:
    gold_set = _mini_set()
    assert {f for f in gold_set.items[0].__dataclass_fields__} == {
        "qid",
        "group_id",
        "split",
        "label",
        "intent",
        "retrieval_intents",
        "question",
        "lang",
        "variant",
        "paraphrase",
        "parallel_of",
        "expected_behavior",
        "forbidden",
        "annotator",
        "drafted_by",
        "guideline_version",
        "nuggets",
    }
    en_item = next(i for i in gold_set.items if i.lang == "en")
    assert en_item.split == "dev"
    assert en_item.label == "LUAD"
    assert en_item.intent == "terminology"
    assert en_item.retrieval_intents == ("follow_up",)
    assert len(en_item.nuggets) == 2
    vi_item = next(i for i in gold_set.items if i.lang == "vi")
    assert vi_item.parallel_of == en_item.qid
    assert vi_item.nuggets == en_item.nuggets


def test_schema_split_seed_1337_pinned() -> None:
    assignment = compute_split(1337)
    assert assignment.seed == 1337
    assert assignment.algorithm == "sample-sample-choice"
    assert assignment.luad_dev == LUAD_DEV_INTENTS
    assert assignment.lusc_dev == LUSC_DEV_INTENTS
    assert assignment.report_dev == REPORT_DEV_GROUP
    assert compute_split(1337) == compute_split(1337)
