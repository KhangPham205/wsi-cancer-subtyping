"""Gold loader wrapper and deterministic span relevance (Phase 17, D-12, D-13; 17-06 Task 1).

Synthetic only: the Phase 12 mini fixtures under ``tests/fixtures/gold`` and inline toys. No gold v1 content, index or
held-out item is read.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from itertools import pairwise
from pathlib import Path

import pytest

from wsi_ai.evaluation import relevance
from wsi_ai.evaluation.gold import GoldError, GoldItem, load_gold_set
from wsi_ai.evaluation.relevance import (
    ChunkSpan,
    EvidenceSpan,
    GoldSpanStaleError,
    chunk_spans_from_payloads,
    load_gold_for_eval,
    nugget_relevant_chunks,
    span_relevant,
)
from wsi_ai.evaluation.retrieval import nugget_coverage

FIX = Path(__file__).parent / "fixtures" / "gold"
SOURCE_ID = "evalfixture_mini_guideline"
SOURCE_VERSION = "2026-01-01"


def _stage(tmp_path: Path) -> tuple[Path, Path]:
    """Copy the mini gold set and its normalised doc into *tmp_path* (the Phase 12 test layout)."""
    gold_dir = tmp_path / "gold"
    gold_dir.mkdir(parents=True)
    for name in ("mini_groups.jsonl", "mini_questions.jsonl", "mini_report_items.jsonl"):
        shutil.copy(FIX / name, gold_dir / name)
    normalized_dir = tmp_path / "kb" / "normalized"
    doc_dir = normalized_dir / SOURCE_ID / SOURCE_VERSION
    doc_dir.mkdir(parents=True)
    shutil.copy(FIX / "mini_doc.json", doc_dir / "doc.json")
    return gold_dir, normalized_dir


def _chunk(chunk_id: str, start: int, end: int, *, source_id: str = "src", version: str = "v1") -> ChunkSpan:
    return ChunkSpan(chunk_id, source_id, version, start, end)


def _tile(prefix: str, bounds: list[int]) -> list[ChunkSpan]:
    """Chunks tiling ``[bounds[0], bounds[-1])`` of the mini document at *bounds*."""
    return [
        _chunk(f"{prefix}{i}", lo, hi, source_id=SOURCE_ID, version=SOURCE_VERSION)
        for i, (lo, hi) in enumerate(pairwise(bounds))
    ]


def _ranges(item: GoldItem, chunks: list[ChunkSpan]) -> dict[str, tuple[tuple[int, int], ...]]:
    """Per nugget, the sorted ``(char_start, char_end)`` ranges of its relevant chunks."""
    by_id = {c.chunk_id: c for c in chunks}
    return {
        nid: tuple(sorted((by_id[cid].char_start, by_id[cid].char_end) for cid in cids))
        for nid, cids in nugget_relevant_chunks(item, chunks).items()
    }


def test_gold_loaded_via_phase12_loader(tmp_path: Path) -> None:
    gold_dir, normalized_dir = _stage(tmp_path)
    gold_set = load_gold_for_eval(gold_dir, normalized_dir=normalized_dir)
    reference = load_gold_set(gold_dir)
    assert gold_set.items == reference.items
    assert len(gold_set.items) == 2
    assert all(isinstance(item, GoldItem) for item in gold_set.items)
    assert {n.nid for n in gold_set.items[0].nuggets} == {"n-luad-terminology-01", "n-luad-terminology-02"}
    # D-12: no Phase 17 loader or model copy
    source = Path(relevance.__file__).read_text(encoding="utf-8")
    for forbidden in ("def load_gold_set", "class GoldItem", "class QrelRow"):
        assert forbidden not in source


def test_span_overlap_rule_min_30_or_half() -> None:
    wide = EvidenceSpan("src", "v1", 1000, 1100)  # 100 characters: min(30, 50) = 30
    assert span_relevant(_chunk("a", 1070, 1500), wide)  # overlap 30, inclusive
    assert not span_relevant(_chunk("b", 1071, 1500), wide)  # overlap 29
    narrow = EvidenceSpan("src", "v1", 500, 541)  # 41 characters: half is 20.5, so 21 is needed
    assert span_relevant(_chunk("c", 520, 900), narrow)  # overlap 21 (2 * 21 >= 41)
    assert not span_relevant(_chunk("d", 521, 900), narrow)  # overlap 20 (2 * 20 < 41)
    tiny = EvidenceSpan("src", "v1", 10, 20)  # 10 characters: exactly half is enough
    assert span_relevant(_chunk("e", 15, 99), tiny)  # overlap 5
    assert not span_relevant(_chunk("f", 16, 99), tiny)  # overlap 4
    huge = EvidenceSpan("src", "v1", 0, 1000)  # half is 500, but 30 characters always suffice
    assert span_relevant(_chunk("g", 970, 2000), huge)  # overlap 30
    assert not span_relevant(_chunk("h", 971, 2000), huge)  # overlap 29
    # touching intervals never count, on either side
    assert not span_relevant(_chunk("i", 900, 1000), wide)
    assert not span_relevant(_chunk("j", 1100, 1200), wide)
    # a chunk wholly inside a long span still needs the threshold
    assert not span_relevant(_chunk("k", 1010, 1030), wide)
    assert span_relevant(_chunk("l", 1010, 1040), wide)


def test_span_relevance_requires_same_source_and_version() -> None:
    evidence = EvidenceSpan("src", "v1", 0, 100)
    assert span_relevant(_chunk("a", 0, 100), evidence)
    assert not span_relevant(_chunk("b", 0, 100, source_id="other"), evidence)
    assert not span_relevant(_chunk("c", 0, 100, version="v2"), evidence)


def test_span_relevance_survives_rechunk(tmp_path: Path) -> None:
    gold_dir, normalized_dir = _stage(tmp_path)
    item = load_gold_for_eval(gold_dir, normalized_dir=normalized_dir).items[0]
    doc_len = len(json.loads((FIX / "mini_doc.json").read_text(encoding="utf-8"))["full_text"])
    chunking_a = _tile("a", [0, 60, 120, 180, doc_len])
    chunking_b = _tile("b", [0, 25, 100, 180, doc_len])
    evidence = {
        n.nid: [EvidenceSpan(s.source_id, s.source_version, s.start, s.end) for s in n.evidence] for n in item.nuggets
    }

    for chunks in (chunking_a, chunking_b):
        relevant = nugget_relevant_chunks(item, chunks)
        by_id = {c.chunk_id: c for c in chunks}
        for nid, spans in evidence.items():
            assert relevant[nid], f"{nid} lost its relevant chunk"
            for chunk in chunks:
                shared = max(
                    len(set(range(chunk.char_start, chunk.char_end)) & set(range(s.start, s.end))) for s in spans
                )
                length = min(s.end - s.start for s in spans)
                expected = shared >= 30 or 2 * shared >= length
                assert (chunk.chunk_id in relevant[nid]) is expected, (nid, chunk)
            # relevance is decided by offsets: every relevant chunk really reaches into the evidence
            assert all(by_id[cid].char_end > spans[0].start for cid in relevant[nid])

    # renaming every chunk id leaves the relevant character ranges untouched (ids play no part, D-13)
    renamed = [ChunkSpan(f"chk_renamed_{i}", c.source_id, c.source_version, c.char_start, c.char_end)
               for i, c in enumerate(chunking_a)]
    assert _ranges(item, chunking_a) == _ranges(item, renamed)
    # and the two chunkings reach the same nuggets, though through different chunk boundaries
    assert _ranges(item, chunking_a) != _ranges(item, chunking_b)
    assert set(_ranges(item, chunking_a)) == set(_ranges(item, chunking_b))


def test_gold_span_stale_detected(tmp_path: Path) -> None:
    gold_dir, normalized_dir = _stage(tmp_path)
    doc_path = normalized_dir / SOURCE_ID / SOURCE_VERSION / "doc.json"
    doc = json.loads(doc_path.read_text(encoding="utf-8"))
    edited = doc["full_text"].replace("is often positive. Napsin", "is rarely positive. Napsin", 1)
    assert edited != doc["full_text"]
    doc["full_text"] = edited
    doc["full_text_sha256"] = hashlib.sha256(edited.encode("utf-8")).hexdigest()
    doc_path.write_text(json.dumps(doc), encoding="utf-8")

    with pytest.raises(GoldSpanStaleError) as caught:
        load_gold_for_eval(gold_dir, normalized_dir=normalized_dir)
    assert caught.value.error_code == "gold_span_stale"
    assert any("span_sha256 mismatch" in p for p in caught.value.problems)
    assert not isinstance(caught.value, GoldError)


def test_missing_normalized_doc_is_stale(tmp_path: Path) -> None:
    gold_dir, normalized_dir = _stage(tmp_path)
    shutil.rmtree(normalized_dir / SOURCE_ID)
    with pytest.raises(GoldSpanStaleError) as caught:
        load_gold_for_eval(gold_dir, normalized_dir=normalized_dir)
    assert caught.value.error_code == "gold_span_stale"


def test_non_span_problem_keeps_phase12_error(tmp_path: Path) -> None:
    gold_dir, normalized_dir = _stage(tmp_path)
    path = gold_dir / "mini_groups.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    rows[0]["split"] = None
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    with pytest.raises(GoldError) as caught:
        load_gold_for_eval(gold_dir, normalized_dir=normalized_dir)
    assert caught.value.error_code == "gold_invalid"
    assert not isinstance(caught.value, GoldSpanStaleError)


def test_chunk_spans_from_payloads_reads_phase11_fields() -> None:
    rows = [
        {"chunk_id": "chk_0000000000000001", "source_id": "s", "source_version": "v", "char_start": 3, "char_end": 9,
         "text": "ignored", "extra": 1},
    ]
    assert chunk_spans_from_payloads(rows) == (ChunkSpan("chk_0000000000000001", "s", "v", 3, 9),)
    with pytest.raises(ValueError, match="char_end"):
        chunk_spans_from_payloads([{"chunk_id": "c", "source_id": "s", "source_version": "v", "char_start": 0}])


def test_gold_to_nugget_coverage_end_to_end(tmp_path: Path) -> None:
    """Tracer: gold (Phase 12 loader) to span relevance to nugget coverage on the mini set."""
    gold_dir, normalized_dir = _stage(tmp_path)
    item = load_gold_for_eval(gold_dir, normalized_dir=normalized_dir).items[0]
    payloads = [
        {"chunk_id": "chk_aaaaaaaaaaaaaaaa", "source_id": SOURCE_ID, "source_version": SOURCE_VERSION,
         "char_start": 0, "char_end": 60},  # reaches nugget 2 ([20, 42)) and only 16 characters of nugget 1
        {"chunk_id": "chk_bbbbbbbbbbbbbbbb", "source_id": SOURCE_ID, "source_version": SOURCE_VERSION,
         "char_start": 60, "char_end": 120},  # reaches nugget 1 ([44, 101)) with 41 characters
        {"chunk_id": "chk_cccccccccccccccc", "source_id": SOURCE_ID, "source_version": SOURCE_VERSION,
         "char_start": 100, "char_end": 200},  # 1 character of nugget 1: not relevant
    ]
    chunks = chunk_spans_from_payloads(payloads)
    relevant = nugget_relevant_chunks(item, chunks)
    assert relevant == {
        "n-luad-terminology-01": frozenset({"chk_bbbbbbbbbbbbbbbb"}),
        "n-luad-terminology-02": frozenset({"chk_aaaaaaaaaaaaaaaa"}),
    }
    assert nugget_coverage(["chk_aaaaaaaaaaaaaaaa", "chk_bbbbbbbbbbbbbbbb"], item, relevant) == (1.0, None)
    assert nugget_coverage(["chk_bbbbbbbbbbbbbbbb", "chk_cccccccccccccccc"], item, relevant) == (0.5, None)
    assert nugget_coverage(["chk_cccccccccccccccc"], item, relevant) == (0.0, None)
