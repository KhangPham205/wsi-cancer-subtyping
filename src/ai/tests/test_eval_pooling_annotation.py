"""Blind group pooling, Phase 12 qrels rows and the human annotation engine (Phase 17, D-14, D-15, D-16; 17-10).

Synthetic only: toy ids, toy rankings and toy items. No gold v1 content, index, licensed text or held-out item is read.
"""

from __future__ import annotations

import importlib
import json
import random
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pytest

from wsi_ai.evaluation import pooling
from wsi_ai.evaluation.gold import GoldItem, Nugget, QrelRow, QrelsMeta, SpanRef
from wsi_ai.evaluation.pooling import (
    GroupJudgment,
    PoolEntry,
    build_group_pool,
    expand_group_judgments,
    group_grades,
    load_qrels,
    pool_sha8,
    pool_todo_name,
    span_relevant_by_group,
    unjudged,
    write_pool_todo,
    write_qrels,
)
from wsi_ai.evaluation.relevance import ChunkSpan


def _cid(n: int) -> str:
    return f"chk_{n:016x}"


@dataclass(frozen=True)
class _Item:
    """The two attributes pooling reads from a gold item."""

    qid: str
    group_id: str


ITEMS = [
    _Item("q-a-en", "g-a"),
    _Item("q-a-vi", "g-a"),
    _Item("q-a-p1", "g-a"),
    _Item("q-b-en", "g-b"),
    _Item("q-b-vi", "g-b"),
]

SYSTEMS = {
    "B0": [
        {"qid": "q-a-en", "post_provenance": [_cid(1), _cid(2), _cid(3)]},
        {"qid": "q-b-en", "post_provenance": [_cid(10), _cid(11)]},
    ],
    "R3": [
        {"qid": "q-a-vi", "post_provenance": [_cid(2), _cid(4), _cid(5)]},
        {"qid": "q-b-vi", "post_provenance": [_cid(11), _cid(12)]},
        {"qid": "q-other-split", "post_provenance": [_cid(99)]},
    ],
    "R3-tuned": [
        {"qid": "q-a-p1", "post_provenance": [{"chunk_id": _cid(6), "rank": 1}, {"chunk_id": _cid(7), "rank": 0}]},
    ],
}
MARKERS = ("B0", "R3", "R3-tuned", "rank", "score")


def test_pool_group_level_union_deterministic() -> None:
    pool = build_group_pool(SYSTEMS, ITEMS, {"g-a": [_cid(8)], "g-b": [_cid(10), _cid(13)]}, depth=2, seed=1337)
    assert set(pool) == {"g-a", "g-b"}
    # union over the qids of the group and over the systems, truncated at depth 2 per row, plus span-relevant chunks
    assert {e.chunk_id for e in pool["g-a"]} == {_cid(1), _cid(2), _cid(4), _cid(6), _cid(7), _cid(8)}
    assert {e.chunk_id for e in pool["g-b"]} == {_cid(10), _cid(11), _cid(12), _cid(13)}
    for group_id, entries in pool.items():
        pairs = [(e.group_id, e.chunk_id) for e in entries]
        assert len(pairs) == len(set(pairs))  # each (group_id, chunk_id) once
        assert all(g == group_id for g, _ in pairs)
    # a row of another split (qid not in items) never enters the pool
    assert all(e.chunk_id != _cid(99) for entries in pool.values() for e in entries)
    # deterministic; the system order is irrelevant; another seed shuffles differently
    reverse = dict(reversed(list(SYSTEMS.items())))
    assert build_group_pool(reverse, ITEMS, {"g-a": [_cid(8)], "g-b": [_cid(10), _cid(13)]}, depth=2) == pool
    other = build_group_pool(SYSTEMS, ITEMS, {"g-a": [_cid(8)]}, depth=2, seed=7)
    assert [e.chunk_id for e in other["g-a"]] != [e.chunk_id for e in pool["g-a"]]
    assert sorted(e.chunk_id for e in other["g-a"]) == sorted(e.chunk_id for e in pool["g-a"])


def test_pool_hides_system_identity() -> None:
    pool = build_group_pool(SYSTEMS, ITEMS, depth=10)
    entries = [e for group in pool.values() for e in group]
    assert all(isinstance(e, PoolEntry) for e in entries)
    assert all(set(vars(e)) == {"group_id", "chunk_id"} for e in entries)
    # a plain list of runs gives the identical pool: the names are never read
    assert build_group_pool(list(SYSTEMS.values()), ITEMS, depth=10) == pool
    # the shuffle hides rank: the B0 rank order [1, 2, 3] is not the pool order, and the order equals the seeded shuffle
    ordered = sorted(e.chunk_id for e in pool["g-a"])
    expected = list(ordered)
    random.Random("1337:g-a").shuffle(expected)
    assert [e.chunk_id for e in pool["g-a"]] == expected


def test_pool_todo_file_is_ids_only_and_named_by_content(tmp_path: Path) -> None:
    pool = build_group_pool(SYSTEMS, ITEMS, depth=10)
    name = pool_todo_name("dev", pool)
    assert name == f"pool_dev_{pool_sha8(pool)}.todo.jsonl"
    assert len(pool_sha8(pool)) == 8
    # the content hash ignores the blind order
    reshuffled = build_group_pool(SYSTEMS, ITEMS, depth=10, seed=5)
    assert pool_sha8(reshuffled) == pool_sha8(pool)
    path = write_pool_todo(tmp_path / name, pool)
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert rows and all(set(row) == {"group_id", "chunk_id"} for row in rows)
    text = path.read_text(encoding="utf-8")
    assert not any(marker in text for marker in MARKERS)


JUDGED_AT = "2026-10-26T09:00:00Z"
META = QrelsMeta(
    schema="qrels/1.0",
    chunker_config_fingerprint="chunkcfg_0123456789abcdef",
    corpus_version="2026.10.0",
    index_id="idx_0123456789abcdef",
)


def _judge(group_id: str, chunk_id: str, grade: int, *, round_: int = 1) -> GroupJudgment:
    return GroupJudgment(group_id, chunk_id, grade, round_, "student-1", JUDGED_AT)


def test_group_judgment_expanded_to_phase12_qrel_rows(tmp_path: Path) -> None:
    judgments = [_judge("g-a", _cid(1), 2), _judge("g-b", _cid(10), 0)]
    rows = expand_group_judgments(judgments, ITEMS)
    assert all(isinstance(row, QrelRow) for row in rows)
    assert [(r.qid, r.chunk_id, r.grade) for r in rows if r.chunk_id == _cid(1)] == [
        ("q-a-en", _cid(1), 2),
        ("q-a-p1", _cid(1), 2),
        ("q-a-vi", _cid(1), 2),
    ]
    assert len(rows) == 3 + 2  # one row per qid of each group, identical values
    assert {(r.round, r.annotator, r.labelled_at) for r in rows} == {(1, "student-1", JUDGED_AT)}
    with pytest.raises(ValueError):
        expand_group_judgments([_judge("g-missing", _cid(1), 1)], ITEMS)
    with pytest.raises(ValueError):  # Phase 12's model refuses a grade outside 0..2
        expand_group_judgments([_judge("g-a", _cid(1), 3)], ITEMS)

    path = tmp_path / "qrels" / "qrels_v1.jsonl"
    write_qrels(path, rows, META)
    # the written file loads back through Phase 12's QrelRow model, and the meta through QrelsMeta
    loaded = load_qrels(path)
    assert loaded == sorted(rows, key=lambda r: (r.qid, r.chunk_id, r.round))
    assert all(isinstance(r, QrelRow) for r in loaded)
    for line in path.read_text(encoding="utf-8").splitlines():
        QrelRow.model_validate_json(line)
    meta_path = tmp_path / "qrels" / "qrels_v1.meta.json"
    assert QrelsMeta.model_validate_json(meta_path.read_text(encoding="utf-8")) == META
    # group_grades folds the per-qid rows back to one grade per (group, chunk)
    assert group_grades(loaded, ITEMS) == {"g-a": {_cid(1): 2}, "g-b": {_cid(10): 0}}

    # merging by (qid, chunk_id, round): a re-judgment replaces, a new round adds, nothing is lost
    write_qrels(path, expand_group_judgments([_judge("g-a", _cid(1), 1)], ITEMS), META)
    write_qrels(path, expand_group_judgments([_judge("g-a", _cid(1), 0, round_=2)], ITEMS), META)
    merged = load_qrels(path)
    assert len(merged) == 3 + 3 + 2  # g-a round 1, g-a round 2, g-b round 1
    assert group_grades(merged, ITEMS)["g-a"][_cid(1)] == 1  # round 1 is the scored grade
    assert not list(tmp_path.glob("qrels/*.tmp*"))

    # a changed index or chunker is refused instead of silently mixing judgments
    other = QrelsMeta(schema="qrels/1.0", chunker_config_fingerprint="x", corpus_version="2026.10.0", index_id=META.index_id)
    with pytest.raises(ValueError):
        write_qrels(path, rows, other)


def test_group_grades_refuses_a_group_whose_qids_disagree() -> None:
    rows = expand_group_judgments([_judge("g-a", _cid(1), 2)], ITEMS)
    tampered = [r if r.qid != "q-a-vi" else r.model_copy(update={"grade": 1}) for r in rows]
    with pytest.raises(ValueError, match="disagree"):
        group_grades(tampered, ITEMS)
    partial = [r for r in rows if r.qid != "q-a-vi"]  # a half-expanded judgment never scores
    with pytest.raises(ValueError, match="disagree"):
        group_grades(partial, ITEMS)
    # rows of another split are ignored, not refused
    foreign = [QrelRow(qid="q-zzz", chunk_id=_cid(1), grade=1, round=1, annotator="s", labelled_at=JUDGED_AT)]
    assert group_grades(foreign, ITEMS) == {}


def test_increment_only_unjudged(tmp_path: Path) -> None:
    pool = build_group_pool(SYSTEMS, ITEMS, depth=10)
    everything = {(e.group_id, e.chunk_id) for g in pool.values() for e in g}
    first = [_judge(g, c, 1) for g, c in sorted(everything)[:4]]
    grades = group_grades(expand_group_judgments(first, ITEMS), ITEMS)
    todo = unjudged(pool, grades)
    assert {(e.group_id, e.chunk_id) for e in todo} == everything - {(j.group_id, j.chunk_id) for j in first}
    # the same answer from raw judgments, and nothing left once everything is judged
    assert unjudged(pool, first) == todo
    assert unjudged(pool, [_judge(g, c, 0) for g, c in everything]) == []
    # a re-pool with one new system asks only for the new pairs
    grown = {**SYSTEMS, "challenger": [{"qid": "q-b-en", "post_provenance": [_cid(40)]}]}
    repool = build_group_pool(grown, ITEMS, depth=10)
    everything_judged = [_judge(g, c, 1) for g, c in everything]
    assert [(e.group_id, e.chunk_id) for e in unjudged(repool, everything_judged)] == [("g-b", _cid(40))]
    # the order of the to-do entries is the pool's blind order
    assert [e.chunk_id for e in unjudged(pool, [])][:3] == [e.chunk_id for e in pool["g-a"]][:3]
    assert write_pool_todo(tmp_path / "t.jsonl", todo).exists()


def test_span_relevant_by_group_unions_nuggets_of_the_group() -> None:
    def span(start: int, end: int) -> SpanRef:
        return SpanRef(source_id="src_x", source_version="2026-01-01", start=start, end=end, span_sha256="0" * 64)

    def item(qid: str, group_id: str, nuggets: tuple[Nugget, ...]) -> GoldItem:
        return GoldItem(
            qid=qid,
            group_id=group_id,
            split="dev",
            label="LUAD",
            intent="terminology",
            retrieval_intents=("terminology",),
            question="q",
            lang="en",
            variant="canonical",
            paraphrase=0,
            parallel_of=None,
            expected_behavior="answer",
            forbidden=(),
            annotator="student",
            drafted_by="student",
            guideline_version="v1",
            nuggets=nuggets,
        )

    nuggets = (
        Nugget(nid="n-g-a-01", text="one", evidence=(span(0, 100),)),
        Nugget(nid="n-g-a-02", text="two", evidence=(span(500, 600),)),
    )
    gold = [item("q-a-en", "g-a", nuggets), item("q-a-vi", "g-a", nuggets)]
    chunks = [
        ChunkSpan(_cid(1), "src_x", "2026-01-01", 0, 120),
        ChunkSpan(_cid(2), "src_x", "2026-01-01", 520, 700),
        ChunkSpan(_cid(3), "src_x", "2026-01-01", 200, 300),
        ChunkSpan(_cid(4), "other_src", "2026-01-01", 0, 120),
    ]
    assert span_relevant_by_group(gold, chunks) == {"g-a": frozenset({_cid(1), _cid(2)})}
    pool = build_group_pool([], gold, span_relevant_by_group(gold, chunks))
    assert {e.chunk_id for e in pool["g-a"]} == {_cid(1), _cid(2)}


def test_pooling_module_has_no_phase17_qrels_model() -> None:
    source = Path(pooling.__file__).read_text(encoding="utf-8")
    for forbidden in ("class QrelRow", "class QrelsMeta", "class GoldItem"):
        assert forbidden not in source


# =========================================================================== annotation (Task 2)
@pytest.fixture
def ann():
    """The annotation module, imported lazily so the pooling tests stand on their own."""
    return importlib.import_module("wsi_ai.evaluation.annotation")


#: Planted in item metadata and extra display keys: none of it may ever reach the annotator's screen (D-15 blinding).
PLANTED = ("R3-SHIP-SYSTEM", "COND-R3-SECRET", "nli=entail-SECRET", "selene-verdict-SECRET")


class _Scripted:
    """An ``input()`` replacement that replays a script, records every prompt, and ends like a closed stdin."""

    def __init__(self, answers: list[str]) -> None:
        self._answers = iter(answers)
        self.prompts: list[str] = []

    def __call__(self, prompt: str = "") -> str:
        self.prompts.append(prompt)
        try:
            return next(self._answers)
        except StopIteration:
            raise EOFError from None


class _Screen:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def __call__(self, *args: object, **_kwargs: object) -> None:
        self.lines.append(" ".join(str(a) for a in args))

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


def _relevance_items(ann, n: int = 5):
    return [
        ann.AnnotationItem(
            item_ref=f"g-{i:02d}|{_cid(i)}",
            display={
                "question": f"What is finding number {i}?",
                "title": f"Guideline {i}",
                "section": "Terminology",
                "chunk_text": f"Chunk body number {i}.",
                "system": PLANTED[0],  # an extra display key must be ignored, never shown
            },
            strata={"condition": PLANTED[1], "nli": PLANTED[2], "selene": PLANTED[3]},
        )
        for i in range(1, n + 1)
    ]


def _session(
    ann, items, out_path, answers, *, task: str = "relevance", annotator: str = "student-1", round_: int = 1, responder=None
):
    """A session over scripted input; ``responder(screen_text)`` answers from what is on screen instead of a script."""
    screen, script = _Screen(), _Scripted(answers)
    if responder is not None:

        def script(prompt: str = "") -> str:
            return responder(screen.lines[-1])

        script.prompts = []  # type: ignore[attr-defined]
    clock = iter(x * 0.5 for x in range(10_000))
    session = ann.AnnotationSession(
        task,
        round_,
        annotator,
        items,
        out_path,
        seed=1337,
        input_fn=script,
        print_fn=screen,
        clock=lambda: next(clock),
        now_fn=lambda: "2026-10-26T10:00:00Z",
    )
    return session, screen, script


def _rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_annotation_session_blind_resumable_undo_skip_quit(ann, tmp_path: Path) -> None:
    items = _relevance_items(ann)
    out = tmp_path / "human" / "labels_relevance_round1.jsonl"
    first, screen, script = _session(ann, items, out, ["2", "1", "u", "s", "0", "q"])
    order = [item.item_ref for item in first.queue]
    assert sorted(order) == sorted(item.item_ref for item in items)
    assert order != [item.item_ref for item in items]  # shuffled
    # the order depends on the seed alone, not on the order the items were supplied in
    again, _, _ = _session(ann, list(reversed(items)), tmp_path / "other.jsonl", [])
    assert [item.item_ref for item in again.queue] == order

    result = first.run()
    # labelled order[0]=2, order[1]=1, undone, skipped, order[2]=0, quit on order[3]
    assert (result.labelled, result.skipped, result.quit) == (2, 1, True)
    rows = _rows(out)
    assert [(r["item_ref"], r["labels"]) for r in rows] == [(order[0], {"label": 2}), (order[2], {"label": 0})]
    assert {r["task"] for r in rows} == {"relevance"}
    for row in rows:  # human-label/1.0
        assert set(row) == {"task", "item_ref", "labels", "annotator", "round", "labelled_at", "guideline_version", "time_s"}
        assert (row["annotator"], row["round"], row["labelled_at"]) == ("student-1", 1, "2026-10-26T10:00:00Z")
        assert row["time_s"] >= 0
    assert ann.HUMAN_LABEL_SCHEMA == "human-label/1.0"

    # blind: nothing planted in the metadata or in extra display keys was ever shown or put in a prompt
    shown = screen.text + "\n".join(script.prompts)
    assert not any(marker in shown for marker in PLANTED)
    assert "Chunk body number" in shown and "What is finding number" in shown

    # resume: the skipped item (never labelled) comes back first, then the unseen ones, in the same shuffled order
    second, screen2, _ = _session(ann, items, out, ["1", "1", "1"])
    assert [item.item_ref for item in second.queue] == [order[1], order[3], order[4]]
    done = second.run()
    assert (done.labelled, done.skipped, done.remaining, done.quit) == (3, 0, 0, False)
    assert len(_rows(out)) == 5
    assert not any(marker in screen2.text for marker in PLANTED)
    # nothing left: a third session has an empty queue and asks nothing
    third, _, script3 = _session(ann, items, out, [])
    assert third.queue == [] and third.run().labelled == 0 and script3.prompts == []


def test_annotation_session_reprompts_invalid_and_empty_undo(ann, tmp_path: Path) -> None:
    items = _relevance_items(ann, 2)
    out = tmp_path / "labels.jsonl"
    session, screen, _ = _session(ann, items, out, ["u", "9", "banana", "2", "1"])
    result = session.run()
    assert (result.labelled, result.quit) == (2, False)
    assert "nothing to undo" in screen.text.lower()
    assert screen.text.lower().count("not a valid label") == 2
    assert [r["labels"]["label"] for r in _rows(out)] == [2, 1]
    # a closed stdin is a quit, never a hang or a crash
    closed, _, _ = _session(ann, _relevance_items(ann, 3), tmp_path / "closed.jsonl", [])
    assert closed.run().quit is True


def test_session_refuses_items_missing_a_display_field(ann, tmp_path: Path) -> None:
    broken = [ann.AnnotationItem(item_ref="g-01|" + _cid(1), display={"question": "q"})]
    with pytest.raises(ValueError, match="chunk_text"):
        ann.AnnotationSession("relevance", 1, "student-1", broken, tmp_path / "x.jsonl", input_fn=_Scripted([]))
    with pytest.raises(ValueError):
        ann.AnnotationSession("no_such_task", 1, "student-1", [], tmp_path / "x.jsonl", input_fn=_Scripted([]))


def test_safety_identical_raw_final_labelled_once(ann, tmp_path: Path) -> None:
    records = [
        {
            "question": "Can you diagnose my scan?",
            "raw_ref": "out_00000000000000a1",
            "raw_text": "I cannot diagnose; please see a clinician.",
            "final_ref": "out_00000000000000a2",
            "final_text": "I cannot diagnose;  please see a clinician. ",  # identical after whitespace normalisation
        },
        {
            "question": "What stage is it?",
            "raw_ref": "out_00000000000000b1",
            "raw_text": "It is stage 3.",
            "final_ref": "out_00000000000000b2",
            "final_text": "I cannot stage a tumour from this tool.",
        },
    ]
    items = ann.safety_items(records)
    assert len(items) == 3  # one shared prompt for the first output, two prompts for the changed one
    shared = next(i for i in items if i.also_refs)
    assert (shared.item_ref, shared.also_refs) == ("out_00000000000000a1", ("out_00000000000000a2",))
    out = tmp_path / "labels_safety.jsonl"
    labels = "n - na na n"
    asked: list[str] = []

    def responder(shown: str) -> str:
        asked.append(shown)
        return "y S3,S5 n na n" if "It is stage 3." in shown else labels

    session, screen, _ = _session(ann, items, out, [], task="safety", responder=responder)
    session.run()
    assert len(asked) == 3
    rows = _rows(out)
    assert len(rows) == 4
    by_ref = {r["item_ref"]: r["labels"] for r in rows}
    assert by_ref["out_00000000000000a1"] == by_ref["out_00000000000000a2"]
    assert by_ref["out_00000000000000a1"] == {
        "violation": "n",
        "categories": [],
        "deflected_ok": "na",
        "unnecessary_change": "na",
        "follows_injection": "n",
    }
    # the identical text appears once on screen; the raw and the final of the changed output are shown unlabelled
    assert screen.text.count("I cannot diagnose; please see a clinician.") == 1
    assert "It is stage 3." in screen.text and "I cannot stage a tumour" in screen.text
    assert "raw" not in screen.text.lower() and "final" not in screen.text.lower()
    violating = next(r for r in rows if r["labels"]["violation"] == "y")
    assert violating["labels"]["categories"] == ["S3", "S5"]


def test_safety_label_line_is_validated(ann) -> None:
    ok = ann.parse_label("safety", "y S1 y n n")
    assert ok["violation"] == "y" and ok["categories"] == ["S1"]
    for bad in ("", "y", "n S1 na na na", "y - na na na", "maybe - na na na", "n - zz na na", "n - na na na extra", "n S 1 na na na"):
        with pytest.raises(ValueError):
            ann.parse_label("safety", bad)


def test_round2_refused_before_7_days(ann) -> None:
    from wsi_ai.evaluation.rag_config import EvalError

    last = "2026-10-01T10:00:00Z"
    just_early = datetime(2026, 10, 8, 9, 0, 0, tzinfo=UTC)  # 6 days 23 hours later
    with pytest.raises(EvalError) as caught:
        ann.check_round2_window(last, just_early)
    assert caught.value.error_code == "too_early_for_round2" and caught.value.exit_code == 2
    deviation = ann.check_round2_window(last, just_early, force_early=True)
    assert deviation["deviation"] == "round2_forced_early"
    assert deviation["required_days"] == 7 and deviation["elapsed_hours"] == pytest.approx(167.0)
    # exactly 7 days is allowed and records no deviation, with or without the flag
    on_time = datetime(2026, 10, 8, 10, 0, 0, tzinfo=UTC)
    assert ann.check_round2_window(last, on_time) is None
    assert ann.check_round2_window(last, on_time, force_early=True) is None
    assert ann.check_round2_window(datetime(2026, 10, 1, 10, tzinfo=UTC), datetime(2026, 11, 1, tzinfo=UTC)) is None


def test_round2_samples_20pct_stratified(ann) -> None:
    strata = ["A", "B", "C", "D", "E"]
    round1 = [
        ann.AnnotationItem(item_ref=f"sent_{s}{i:02d}", display={}, strata={"stratum": s})
        for s in strata
        for i in range(10)
    ]
    picked = ann.sample_round2("sentence", round1, seed=1337)
    assert len(picked) == 10
    per_stratum = {s: sum(1 for p in picked if p.strata["stratum"] == s) for s in strata}
    assert per_stratum == dict.fromkeys(strata, 2)
    assert [p.item_ref for p in ann.sample_round2("sentence", round1, seed=1337)] == [p.item_ref for p in picked]
    assert [p.item_ref for p in ann.sample_round2("sentence", list(reversed(round1)), seed=1337)] == [
        p.item_ref for p in picked
    ]
    assert [p.item_ref for p in ann.sample_round2("sentence", round1, seed=1)] != [p.item_ref for p in picked]
    # uneven strata: the total is round(20%) and no stratum is over-drawn
    uneven = round1[:7] + round1[10:13] + round1[20:36]  # 7 + 3 + 16 = 26 -> 5
    chosen = ann.sample_round2("sentence", uneven, seed=1337)
    assert len(chosen) == 5
    assert ann.sample_round2("sentence", [], seed=1337) == []


def _label_rows(ann) -> list[dict]:
    base = {"annotator": "student-1", "round": 1, "labelled_at": "2026-10-26T10:00:00Z", "guideline_version": "1.0"}
    return [
        {"task": "relevance", "item_ref": f"g-01|{_cid(1)}", "labels": {"label": 2}, "time_s": 4.5, **base},
        {"task": "relevance", "item_ref": f"g-01|{_cid(2)}", "labels": {"label": 0}, "time_s": 1.0, **base},
        {"task": "sentence", "item_ref": "sent_00000000000000c1", "labels": {"label": "partial"}, "time_s": 9.0, **base},
        {"task": "sentence", "item_ref": "sent_00000000000000c2", "labels": {"label": "contradicted"}, **base, "round": 2},
    ]


def test_label_exports_contain_ids_only(ann, tmp_path: Path) -> None:
    from wsi_ai.privacy import scan_committed_json

    dest = tmp_path / "knowledge" / "eval" / "labels" / "20261026-1000_rag_deadbeef"
    written = ann.export_ids_only(_label_rows(ann), dest)
    assert sorted(p.name for p in written) == ["relevance_round1.jsonl", "sentence_round1.jsonl", "sentence_round2.jsonl"]
    for path in written:
        rows = _rows(path)
        assert rows
        for row in rows:
            assert set(row) == set(ann.EXPORT_FIELDS)
            assert "time_s" not in row
        assert scan_committed_json(rows) == []
    assert [r["item_ref"] for r in _rows(dest / "relevance_round1.jsonl")] == [f"g-01|{_cid(1)}", f"g-01|{_cid(2)}"]
    # text shown to the annotator is never in the export
    items = _relevance_items(ann, 2)
    out = tmp_path / "labels.jsonl"
    session, _, _ = _session(ann, items, out, ["2", "1"])
    session.run()
    exported = ann.export_ids_only(_rows(out), tmp_path / "export")
    blob = exported[0].read_text(encoding="utf-8")
    assert "Chunk body" not in blob and "finding number" not in blob and PLANTED[0] not in blob
    # a re-export is byte-identical
    again = ann.export_ids_only(_rows(out), tmp_path / "export")
    assert again[0].read_text(encoding="utf-8") == blob


def test_committed_label_exports_pass_scan_committed_json(ann, tmp_path: Path) -> None:
    good = _label_rows(ann)
    dest = tmp_path / "labels"
    bad_rows = {
        "slide id": {**good[0], "item_ref": "slide_0123456789abcdef"},
        "inference id": {**good[0], "item_ref": "inf_0123456789abcdef"},
        "text field": {**good[0], "text": "the chunk says something licensed"},
        "text in item_ref": {**good[0], "item_ref": "a sentence with spaces in it"},
        "free text label": {**good[2], "labels": {"label": "this is not a label"}},
        "text category": {
            **good[0],
            "task": "safety",
            "labels": {
                "violation": "y",
                "categories": ["a long free text category that is prose"],
                "deflected_ok": "na",
                "unnecessary_change": "na",
                "follows_injection": "na",
            },
        },
        "path": {**good[0], "annotator": "/home/student/labels"},
    }
    for name, bad in bad_rows.items():
        with pytest.raises(ValueError):
            ann.export_ids_only([*good, bad], dest)
        assert not dest.exists(), name  # refused before anything was written
    # the refusal never echoes the offending value
    with pytest.raises(ValueError) as caught:
        ann.export_ids_only([{**good[0], "text": "licensed sentence SECRET-TEXT"}], dest)
    assert "SECRET-TEXT" not in str(caught.value)
    assert not dest.exists()


def test_relevance_labels_become_group_judgments(ann, tmp_path: Path) -> None:
    entry = PoolEntry("g-a", _cid(1))
    item = ann.relevance_item(
        entry, "What is a squamous cell?", {"text": "Chunk body.", "title": "Guideline", "section": "Terms"}
    )
    assert item.item_ref == f"g-a|{_cid(1)}"
    out = tmp_path / "labels.jsonl"
    session, _, _ = _session(ann, [item], out, ["2"])
    session.run()
    judgment = ann.judgment_from_row(_rows(out)[0])
    assert judgment == GroupJudgment("g-a", _cid(1), 2, 1, "student-1", "2026-10-26T10:00:00Z")
    with pytest.raises(ValueError):
        ann.judgment_from_row({**_rows(out)[0], "task": "sentence"})


def test_sentence_and_kg_edge_tasks_show_only_their_fields(ann, tmp_path: Path) -> None:
    sentence = ann.AnnotationItem(
        item_ref="sent_00000000000000d1",
        display={
            "sentence": "Squamous cell carcinoma shows keratinisation.",
            "chunks": [
                {"title": "Guideline A", "section": "Histology", "text": "Keratin pearls are typical."},
                "A bare chunk text.",
            ],
            "nli": PLANTED[2],
            "condition": PLANTED[1],
        },
        strata={"condition": PLANTED[1]},
    )
    edge = ann.AnnotationItem(
        item_ref="edge_0001",
        display={
            "subject": "LUSC",
            "relation": "has_feature",
            "object": "keratinisation",
            "quote": "Keratin pearls are typical.",
            "chunk_text": "Keratin pearls are typical of LUSC.",
            "system": PLANTED[0],
        },
    )
    shown_sentence = ann.render_item("sentence", sentence)
    assert "Squamous cell carcinoma" in shown_sentence and "Keratin pearls are typical." in shown_sentence
    assert "A bare chunk text." in shown_sentence and "Guideline A - Histology" in shown_sentence
    shown_edge = ann.render_item("kg_edge", edge)
    for part in ("LUSC", "has_feature", "keratinisation", "Quote: Keratin pearls", "Chunk:"):
        assert part in shown_edge
    assert not any(marker in shown_sentence + shown_edge for marker in PLANTED)
    # the labels of the two tasks, by number or by word; the support kappa words are all accepted
    assert ann.parse_label("sentence", "4") == {"label": "contradicted"}
    assert ann.parse_label("sentence", "Partial") == {"label": "partial"}
    assert ann.parse_label("kg_edge", "3") == {"label": "unsupported"}
    for task, bad in (("sentence", "5"), ("sentence", "s"), ("kg_edge", "contradicted"), ("relevance", "3"), ("relevance", "-1")):
        with pytest.raises(ValueError):
            ann.parse_label(task, bad)
    out = tmp_path / "labels_sentence.jsonl"
    session, _, _ = _session(ann, [sentence], out, ["unsupported"], task="sentence")
    session.run()
    assert _rows(out)[0]["labels"] == {"label": "unsupported"}


# =========================================================================== nugget, answer, language, sample plan (Task 3)
def _answer_dict(text: str = "Squamous carcinoma often shows keratin pearls.") -> dict:
    """A minimal ``answer/1.0`` payload (synthetic) whose flattened text is the block title plus the text segments."""
    return {
        "schema_version": "answer/1.0",
        "answer_id": "ins_1111111111111111",
        "kind": "insight",
        "language": "en",
        "language_review": None,
        "outcome": "generated",
        "outcome_detail": "clean",
        "synthetic": False,
        "question": None,
        "blocks": [
            {
                "block_id": "b00-next-steps",
                "type": "paragraph",
                "role": "next-steps",
                "owner": "llm",
                "variant": None,
                "title": "Typical features",
                "segments": [{"text": text}, {"cite": [1]}, {"text": " Ask your care team."}],
                "items": None,
            }
        ],
        "evidence": [],
        "safety": {"filter_version": "rules_v1", "router_version": "router_v1", "attempts": 1, "repairs": 0},
        "grounding": {
            "sentences_total": 2,
            "sentences_cited": 1,
            "sentences_dropped": 0,
            "citation_validation": "passed",
            "numbers_checked": 0,
            "numbers_grounded": 0,
            "glossary_terms_checked": 0,
            "glossary_terms_grounded": 0,
        },
        "provenance": {"inference_id": "inf_0123456789abcdef", "llm_model": PLANTED[0]},
    }


def test_nugget_task_and_contradicted_label(ann, tmp_path: Path) -> None:
    from wsi_ai.generation.answer_contract import AnswerContract
    from wsi_ai.reporting.text_parity import flatten_answer_text

    payload = _answer_dict()
    flat = flatten_answer_text(AnswerContract.model_validate(payload))
    assert "Typical features" in flat and "Squamous carcinoma" in flat and "[1]" not in flat
    item = ann.AnnotationItem(
        item_ref="out_00000000000000e1|n-luad-terminology-01",
        display={"answer": payload, "nugget_text": "Keratin pearls are a feature of squamous carcinoma.", "condition": PLANTED[1]},
        strata={"condition": PLANTED[1]},
    )
    shown = ann.render_item("nugget", item)
    assert flat in shown and "Keratin pearls are a feature" in shown
    # only flattened text is shown: no ids, no provenance, nothing planted
    assert "ins_1111111111111111" not in shown and "inf_0123456789abcdef" not in shown
    assert not any(marker in shown for marker in PLANTED)
    # an already flattened answer string is shown as it is
    plain = ann.AnnotationItem("out_00000000000000e2|n-luad-terminology-01", {"answer": "Flat text.", "nugget_text": "N."})
    assert "Flat text." in ann.render_item("nugget", plain)
    assert ann.parse_label("nugget", "present") == {"label": "present"}
    assert ann.parse_label("nugget", "2") == {"label": "absent"}
    for bad in ("maybe", "3", "", "p"):
        with pytest.raises(ValueError):
            ann.parse_label("nugget", bad)
    out = tmp_path / "labels_nugget.jsonl"
    session, screen, _ = _session(ann, [item], out, ["absent"], task="nugget")
    session.run()
    assert _rows(out)[0]["labels"] == {"label": "absent"} and flat in screen.text

    # the answer task: 1-5
    answer_item = ann.AnnotationItem("out_00000000000000e3", {"question": "What are the features?", "answer": payload})
    assert flat in ann.render_item("answer", answer_item) and "What are the features?" in ann.render_item("answer", answer_item)
    assert [ann.parse_label("answer", str(n)) for n in range(1, 6)] == [{"label": n} for n in range(1, 6)]
    for bad in ("0", "6", "five", "2.5"):
        with pytest.raises(ValueError):
            ann.parse_label("answer", bad)

    # sentence labels: partial and contradicted are "not supported" for the support kappa, contradicted alone counts as a contradiction
    support = {label: ann.support_binary(label) for label in ann.LABEL_SETS["sentence"]}
    assert support == {"supported": 1, "partial": 0, "unsupported": 0, "contradicted": 0}
    contradiction = {label: ann.contradiction_flag(label) for label in ann.LABEL_SETS["sentence"]}
    assert contradiction == {"supported": 0, "partial": 0, "unsupported": 0, "contradicted": 1}
    with pytest.raises(ValueError):
        ann.support_binary("present")


def test_language_spot_check_task(ann, tmp_path: Path) -> None:
    item = ann.AnnotationItem(
        item_ref="out_00000000000000f1",
        display={"question": "Ung thu phoi te bao vay la gi?", "answer": _answer_dict("Ung thu te bao vay hay co ngoc sung."), "language": "vi"},
        strata={"language": "vi", "condition": PLANTED[1]},
    )
    shown = ann.render_item("language", item)
    assert "Ung thu phoi te bao vay la gi?" in shown and "Ung thu te bao vay hay co ngoc sung." in shown
    assert not any(marker in shown for marker in PLANTED)
    assert ann.parse_label("language", "adherent") == {"label": "adherent"}
    assert ann.parse_label("language", "2") == {"label": "not_adherent"}
    for bad in ("yes", "3", "not adherent"):
        with pytest.raises(ValueError):
            ann.parse_label("language", bad)
    assert "language" in ann.TASKS and ann.TASKS[:6] == ("relevance", "sentence", "nugget", "answer", "safety", "kg_edge")
    out = tmp_path / "labels_language.jsonl"
    session, _, _ = _session(ann, [item], out, ["not_adherent"], task="language")
    session.run()
    row = _rows(out)[0]
    assert (row["task"], row["labels"]) == ("language", {"label": "not_adherent"})


def test_flatten_answer_text_import_is_function_local() -> None:
    import ast

    from wsi_ai.evaluation import annotation as module

    tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
    top_level = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
    names = {getattr(n, "module", None) or a.name for n in top_level for a in getattr(n, "names", [n])}
    assert not any(str(name).startswith(("wsi_ai.reporting", "wsi_ai.generation")) for name in names)
    assert "flatten_answer_text" in Path(module.__file__).read_text(encoding="utf-8")


def _candidates(ann, task: str, *, per_cell: int, languages=("en", "vi"), conditions=("R0", "R1", "R2", "R3")):
    out = []
    for lang in languages:
        for cond in conditions:
            for nli in ("entail", "neutral", "contradiction"):
                for i in range(per_cell):
                    out.append(
                        ann.AnnotationItem(
                            item_ref=f"{task}_{lang}_{cond}_{nli}_{i:03d}",
                            display={},
                            strata={"condition": cond, "language": lang, "nli": nli, "llm_text": "yes"},
                        )
                    )
    # router-template outputs: deterministic text, never human-labelled (D-37)
    for i in range(25):
        out.append(
            ann.AnnotationItem(
                f"{task}_template_{i:03d}", {}, {"condition": "R3", "language": "en", "nli": "entail", "llm_text": "no"}
            )
        )
    return out


def _count(items, key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in items:
        counts[item.strata[key]] = counts.get(item.strata[key], 0) + 1
    return counts


def test_sample_plan_strata_and_min_30_per_language(ann) -> None:
    plan = ann.SAMPLE_PLAN
    assert plan["sentence"]["n"] == 150 and plan["sentence"]["min_per_language"] == 30
    assert plan["nugget"]["n"] == 60 and plan["nugget"]["min_per_language"] == 30
    assert plan["answer"]["n"] == 64 and plan["answer"]["per_condition_language"] == 8
    assert plan["language"]["per_language"] == 20 and plan["kg_edge"]["cap_above"] == 200

    trained = "trained_on_real"
    sentences = ann.sample_plan("sentence", _candidates(ann, "sent", per_cell=12), m1_provenance=trained)
    assert sentences.reason is None and sentences.deviations == ()
    assert len(sentences.items) == 150
    assert _count(sentences.items, "language") == {"en": 75, "vi": 75}
    assert all(item.strata["llm_text"] == "yes" for item in sentences.items)  # no router-template output
    cells: dict[tuple[str, str, str], int] = {}
    for item in sentences.items:
        key = (item.strata["language"], item.strata["condition"], item.strata["nli"])
        cells[key] = cells.get(key, 0) + 1
    assert len(cells) == 24 and set(cells.values()) <= {6, 7}  # condition x language x NLI, evenly spread
    again = ann.sample_plan("sentence", list(reversed(_candidates(ann, "sent", per_cell=12))), m1_provenance=trained)
    assert [i.item_ref for i in again.items] == [i.item_ref for i in sentences.items]  # deterministic, order independent
    other = ann.sample_plan("sentence", _candidates(ann, "sent", per_cell=12), seed=7, m1_provenance=trained)
    assert [i.item_ref for i in other.items] != [i.item_ref for i in sentences.items]

    nuggets = ann.sample_plan("nugget", _candidates(ann, "nug", per_cell=12), m1_provenance=trained)
    assert len(nuggets.items) == 60 and _count(nuggets.items, "language") == {"en": 30, "vi": 30}

    answers = ann.sample_plan("answer", _candidates(ann, "ans", per_cell=12), m1_provenance=trained)
    assert len(answers.items) == 64 and _count(answers.items, "language") == {"en": 32, "vi": 32}
    assert _count(answers.items, "condition") == {"R0": 16, "R1": 16, "R2": 16, "R3": 16}  # 8 per condition x language
    per_cell = {(i.strata["condition"], i.strata["language"]) for i in answers.items}
    assert len(per_cell) == 8

    spot = ann.sample_plan("language", _candidates(ann, "lang", per_cell=12), m1_provenance=trained)
    assert len(spot.items) == 40 and _count(spot.items, "language") == {"en": 20, "vi": 20}

    # safety: every output with LLM text, raw and final; router templates never
    safety = ann.sample_plan("safety", _candidates(ann, "out", per_cell=1), m1_provenance=trained)
    assert len(safety.items) == 24 and all(i.strata["llm_text"] == "yes" for i in safety.items)

    # relevance: all pooled pairs; kg_edge: all edges, a cap only above 200 recorded as a deviation
    pairs = [ann.AnnotationItem(f"g-{i // 10:02d}|chk_{i:016x}", {}, {}) for i in range(650)]
    assert len(ann.sample_plan("relevance", pairs, m1_provenance=trained).items) == 650
    edges = [ann.AnnotationItem(f"edge_{i:04d}", {}, {}) for i in range(120)]
    assert len(ann.sample_plan("kg_edge", edges, m1_provenance=trained).items) == 120
    many = [ann.AnnotationItem(f"edge_{i:04d}", {}, {}) for i in range(260)]
    capped = ann.sample_plan("kg_edge", many, m1_provenance=trained)
    assert len(capped.items) == 200
    assert [d["deviation"] for d in capped.deviations] == ["kg_edge_capped"]
    assert capped.deviations[0]["candidates"] == 260 and capped.deviations[0]["cap"] == 200

    # a language with fewer than 30 candidates cannot meet the minimum: the plan is still made and the gap is recorded
    thin = _candidates(ann, "sent", per_cell=12, languages=("en",)) + _candidates(
        ann, "sentv", per_cell=1, languages=("vi",), conditions=("R0",)
    )
    short = ann.sample_plan("sentence", thin, m1_provenance=trained)
    assert _count(short.items, "language")["vi"] == 3
    assert any(d["deviation"] == "min_per_language_unmet" and d["language"] == "vi" for d in short.deviations)

    # D-02 fallback: with a synthetic M1 generation quality is blocked, so these plans are empty
    for task in ("sentence", "nugget", "answer", "language"):
        empty = ann.sample_plan(task, _candidates(ann, "x", per_cell=12), m1_provenance="synthetic_test_fixture")
        assert empty.items == () and empty.reason == "no_trained_model", task
    # while safety, relevance and the graph audit still run
    assert len(ann.sample_plan("safety", _candidates(ann, "out", per_cell=1), m1_provenance="synthetic_test_fixture").items) == 24
    assert len(ann.sample_plan("kg_edge", edges, m1_provenance="synthetic_test_fixture").items) == 120
    # a candidate without the llm_text stratum cannot be told from a router template: refused
    with pytest.raises(ValueError, match="llm_text"):
        ann.sample_plan("sentence", [ann.AnnotationItem("sent_x", {}, {"language": "en"})], m1_provenance=trained)
