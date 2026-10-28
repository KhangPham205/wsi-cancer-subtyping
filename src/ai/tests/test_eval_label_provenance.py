"""The label-provenance declaration of Phase 17 (ADR-64): what it accepts, what it refuses and what it concludes."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from wsi_ai.evaluation import label_provenance as lp
from wsi_ai.evaluation.rag_config import EXIT_BY_CODE, EvalError
from wsi_ai.privacy import assert_committed_json_clean

REAL_RUN = "20261026-2058_ragdev_c7880c2e"
REAL_FILE = (
    Path(__file__).resolve().parents[3]
    / "knowledge/eval/labels"
    / REAL_RUN
    / lp.FILENAME
)


def _entry(**over):
    base = {
        "task": "safety",
        "round": 1,
        "annotator": "student-1",
        "source": "ai_or_script",
        "n_labels": 90,
        "declared_by": "user",
        "declared_on": "2026-10-28",
        "note": "decided by AI or a script, not by a human",
    }
    base.update(over)
    return base


def _doc(*entries, run_id="r1"):
    return {
        "schema": lp.SCHEMA,
        "run_id": run_id,
        "declarations": list(entries or [_entry()]),
    }


def test_a_well_formed_declaration_is_parsed():
    prov = lp.parse(_doc(_entry(), _entry(task="relevance", n_labels=299)), run_id="r1")
    assert [
        (d.task, d.round, d.annotator, d.source, d.n_labels) for d in prov.declarations
    ] == [
        ("safety", 1, "student-1", "ai_or_script", 90),
        ("relevance", 1, "student-1", "ai_or_script", 299),
    ]
    assert prov.find("safety", 1, "student-1").declared_on == "2026-10-28"
    assert prov.find("safety", 2, "student-1") is None


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.update(schema="label-provenance/0.1"),
        lambda d: d.update(run_id="another_run"),
        lambda d: d.update(extra=1),
        lambda d: d.pop("declarations"),
        lambda d: d.update(declarations=[]),
        lambda d: d["declarations"][0].update(source="human_probably"),
        lambda d: d["declarations"][0].update(source=None),
        lambda d: d["declarations"][0].update(task="no_such_task"),
        lambda d: d["declarations"][0].update(round=3),
        lambda d: d["declarations"][0].update(round=True),
        lambda d: d["declarations"][0].update(n_labels=-1),
        lambda d: d["declarations"][0].update(n_labels=True),
        lambda d: d["declarations"][0].update(n_labels="90"),
        lambda d: d["declarations"][0].update(declared_by="executor"),
        lambda d: d["declarations"][0].update(declared_on="28/10/2026"),
        lambda d: d["declarations"][0].update(declared_on="2026-13-40"),
        lambda d: d["declarations"][0].update(note=""),
        lambda d: d["declarations"][0].update(note="x" * 2000),
        lambda d: d["declarations"][0].update(annotator="Student 1!"),
        lambda d: d["declarations"][0].update(item_ids=["a"]),
        lambda d: d["declarations"][0].pop("note"),
        lambda d: d["declarations"].append(copy.deepcopy(d["declarations"][0])),
    ],
)
def test_a_malformed_declaration_is_refused(mutate):
    doc = _doc()
    mutate(doc)
    with pytest.raises(EvalError) as caught:
        lp.parse(doc, run_id="r1")
    assert caught.value.error_code == "label_provenance_invalid"
    assert EXIT_BY_CODE["label_provenance_invalid"] == 2


def test_a_declaration_must_pass_the_committed_json_privacy_check():
    doc = _doc(
        _entry(
            note="see experiments/runs/20261026-2058_ragdev_c7880c2e/human/labels.jsonl"
        )
    )
    with pytest.raises(EvalError) as caught:
        lp.parse(doc, run_id="r1")
    assert caught.value.error_code == "label_provenance_invalid"


def test_load_reads_the_file_and_a_missing_file_means_no_declaration(tmp_path):
    assert lp.load(tmp_path, run_id="r1") is None
    (tmp_path / lp.FILENAME).write_text(json.dumps(_doc()), encoding="utf-8")
    assert lp.load(tmp_path, run_id="r1").find("safety", 1, "student-1").n_labels == 90
    (tmp_path / lp.FILENAME).write_text("{not json", encoding="utf-8")
    with pytest.raises(EvalError) as caught:
        lp.load(tmp_path, run_id="r1")
    assert caught.value.error_code == "label_provenance_invalid"


def test_no_declaration_means_human_and_says_so():
    summary = lp.resolve(None, "safety", {("student-1", 1): 90})
    assert summary["source"] == "human" and summary["declared"] is False
    assert "no declaration" in summary["basis"] and summary["n_labels"] == {"human": 90}
    assert summary["undeclared"] == [
        {"annotator": "student-1", "round": 1, "n_labels": 90}
    ]
    assert lp.label_name(summary) is None


def test_a_declared_ai_label_set_is_not_human():
    prov = lp.parse(_doc(), run_id="r1")
    summary = lp.resolve(prov, "safety", {("student-1", 1): 90})
    assert summary["source"] == "ai_or_script" and summary["declared"] is True
    assert summary["n_labels"] == {"ai_or_script": 90}
    assert (
        lp.label_name(summary)
        == "AI/script labels, not human (declared by the user 2026-10-28)"
    )
    assert summary["declarations"][0]["declared_by"] == "user"
    assert_committed_json_clean(summary)


def test_a_declaration_with_a_label_count_that_differs_from_the_labels_is_refused():
    prov = lp.parse(_doc(), run_id="r1")
    with pytest.raises(EvalError) as caught:
        lp.resolve(prov, "safety", {("student-1", 1): 91})
    assert (
        caught.value.error_code == "label_provenance_invalid"
        and "91" in caught.value.message
    )


def test_a_count_that_cannot_be_checked_is_recorded_not_guessed():
    summary = lp.resolve(
        lp.parse(_doc(), run_id="r1"), "safety", {("student-1", 1): None}
    )
    assert summary["source"] == "ai_or_script" and summary["unverified_counts"] == [
        "student-1 round 1"
    ]


def test_a_declaration_of_another_annotator_or_round_does_not_cover_the_labels():
    prov = lp.parse(_doc(), run_id="r1")
    summary = lp.resolve(prov, "safety", {("student-1", 1): 90, ("student-1", 2): 18})
    assert summary["source"] == "mixed" and summary["undeclared"] == [
        {"annotator": "student-1", "round": 2, "n_labels": 18}
    ]
    assert (
        lp.label_name(summary)
        == "mixed human and AI/script labels (AI/script part declared by the user 2026-10-28)"
    )
    assert summary["n_labels"] == {"ai_or_script": 90, "human": 18}


def test_a_human_declaration_stays_human():
    prov = lp.parse(
        _doc(_entry(source="human", n_labels=5, note="annotated by the student")),
        run_id="r1",
    )
    summary = lp.resolve(prov, "safety", {("student-1", 1): 5})
    assert summary["source"] == "human" and summary["declared"] is True
    assert lp.label_name(summary) is None


def test_other_tasks_are_not_consulted():
    prov = lp.parse(_doc(_entry(task="relevance", n_labels=299)), run_id="r1")
    assert lp.resolve(prov, "safety", {("student-1", 1): 90})["source"] == "human"


def test_label_based_honesty_is_capped_at_implemented():
    assert lp.cap_honesty("REAL-VERIFIED") == "IMPLEMENTED"
    assert lp.cap_honesty("SYNTHETIC-TESTED") == "IMPLEMENTED"
    assert lp.cap_honesty("TRAINED-ON-REAL") == "IMPLEMENTED"
    assert lp.cap_honesty("IMPLEMENTED") == "IMPLEMENTED"
    assert lp.cap_honesty("BLOCKED") == "BLOCKED"


def test_the_committed_declaration_of_the_dev_run_is_valid_and_private():
    payload = json.loads(REAL_FILE.read_text(encoding="utf-8"))
    assert_committed_json_clean(payload)
    prov = lp.parse(payload, run_id=REAL_RUN)
    safety = prov.find("safety", 1, "student-1")
    relevance = prov.find("relevance", 1, "student-1")
    assert (safety.source, safety.n_labels) == ("ai_or_script", 90)
    assert (relevance.source, relevance.n_labels) == ("ai_or_script", 299)
    assert "281" in relevance.note and "18" in relevance.note
    assert {d.declared_by for d in prov.declarations} == {"user"}
    assert {d.declared_on for d in prov.declarations} == {"2026-10-28"}
