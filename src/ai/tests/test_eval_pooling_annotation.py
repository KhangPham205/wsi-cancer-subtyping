"""Blind group pooling, Phase 12 qrels rows and the human annotation engine (Phase 17, D-14, D-15, D-16; 17-10).

Synthetic only: toy ids, toy rankings and toy items. No gold v1 content, index, licensed text or held-out item is read.
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass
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
