"""Blind group-level pooling and Phase 12 qrels rows (Phase 17, D-14; 17-10).

Torch-free: standard library, Phase 12's ``wsi_ai.evaluation.gold`` models, Phase 6's committed-JSON check and
17-06's ``relevance``.

* **Group level.** Relevance is a property of the information need, so the EN, VI and paraphrase items of one
  ``group_id`` share their judgments and each ``(group_id, chunk_id)`` is judged once (D-14, a recorded deviation from
  EVALUATION section 4.1). :func:`build_group_pool` is the union, over every qid of a group and every supplied system
  run, of the top ``depth`` ``post_provenance`` chunk ids plus every span-relevant chunk of the group.
* **Blind.** A :class:`PoolEntry` is only ``(group_id, chunk_id)``: no system, rank or score survives into the pool, and
  each group is shuffled with its own generator seeded from ``f"{seed}:{group_id}"``, so the order says nothing
  about the system that retrieved a chunk.
* **Phase 12 rows.** :func:`expand_group_judgments` writes one ``QrelRow`` per qid of the group with identical values, so
  the committed ``qrels_v1.jsonl`` follows ``qrels/1.0`` unchanged. There is no Phase 17 qrels model.
* **Committed JSON.** Every row passes ``assert_committed_json_clean`` (R-43) before a file is replaced, and files are
  replaced atomically (temp file, ``os.replace``).

A gold item is read through its ``qid`` and ``group_id`` only, so any object with those attributes works (the Phase 12
``GoldItem`` view in production).
"""

from __future__ import annotations

import hashlib
import json
import os
import random
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from wsi_ai.evaluation.gold import GoldItem, QrelRow, QrelsMeta
from wsi_ai.evaluation.relevance import ChunkSpan, nugget_relevant_chunks
from wsi_ai.privacy import assert_committed_json_clean

__all__ = [
    "DEFAULT_DEPTH",
    "DEFAULT_SEED",
    "GroupJudgment",
    "PoolEntry",
    "atomic_write_text",
    "build_group_pool",
    "expand_group_judgments",
    "flatten_pool",
    "group_grades",
    "jsonl_text",
    "load_qrels",
    "pool_sha8",
    "pool_todo_name",
    "span_relevant_by_group",
    "unjudged",
    "write_pool_todo",
    "write_qrels",
]

DEFAULT_DEPTH = 10  # D-14: the top 10 of every system
DEFAULT_SEED = 1337


# --------------------------------------------------------------------------- models
@dataclass(frozen=True, order=True)
class PoolEntry:
    """One pair to judge. Ids only: never a system, a rank or a score (D-14)."""

    group_id: str
    chunk_id: str


@dataclass(frozen=True)
class GroupJudgment:
    """One human judgment of a ``(group_id, chunk_id)`` pair; expanded to one ``QrelRow`` per qid of the group."""

    group_id: str
    chunk_id: str
    grade: int
    round: int
    annotator: str
    labelled_at: str


# --------------------------------------------------------------------------- helpers
def _group_of_qid(items: Iterable[Any]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for item in items:
        previous = mapping.setdefault(item.qid, item.group_id)
        if previous != item.group_id:
            raise ValueError("a qid belongs to two groups")  # never echo ids into a message that may be logged
    return mapping


def _qids_by_group(items: Iterable[Any]) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = {}
    for qid, group_id in sorted(_group_of_qid(items).items()):
        groups.setdefault(group_id, []).append(qid)
    return groups


def _ranked_chunk_ids(row: Mapping[str, Any], depth: int) -> list[str]:
    """The top *depth* ``post_provenance`` chunk ids of one result row (ids, or ``{chunk_id, rank, ...}`` entries)."""
    raw = row.get("post_provenance")
    if raw is None:
        raise ValueError("a system row has no post_provenance")
    entries = list(raw)
    if entries and all(isinstance(e, Mapping) for e in entries):
        if all("rank" in e for e in entries):
            entries.sort(key=lambda e: e["rank"])
        ids = [str(e["chunk_id"]) for e in entries]
    else:
        ids = [str(e) for e in entries]
    return ids[:depth]


def _row_qid(row: Mapping[str, Any]) -> str:
    for name in ("qid", "item_id"):
        if name in row:
            return str(row[name])
    raise ValueError("a system row has neither qid nor item_id")


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp{os.getpid()}")
    try:
        with tmp.open("w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def jsonl_text(rows: Iterable[Mapping[str, Any]]) -> str:
    return "".join(
        json.dumps(dict(row), sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"
        for row in rows
    )


# --------------------------------------------------------------------------- pool
def span_relevant_by_group(items: Iterable[GoldItem], chunks: Iterable[ChunkSpan]) -> dict[str, frozenset[str]]:
    """``{group_id: chunk ids}``: the union, over the nuggets of every item of the group, of 17-06's span-relevant chunks."""
    pool = tuple(chunks)
    result: dict[str, set[str]] = {}
    for item in items:
        bucket = result.setdefault(item.group_id, set())
        for chunk_ids in nugget_relevant_chunks(item, pool).values():
            bucket |= chunk_ids
    return {group_id: frozenset(ids) for group_id, ids in result.items()}


def build_group_pool(
    system_rows: Mapping[str, Iterable[Mapping[str, Any]]] | Iterable[Iterable[Mapping[str, Any]]],
    items: Iterable[Any],
    span_relevant: Mapping[str, Iterable[str]] | None = None,
    *,
    depth: int = DEFAULT_DEPTH,
    seed: int = DEFAULT_SEED,
) -> dict[str, tuple[PoolEntry, ...]]:
    """The D-14 blind pool: ``{group_id: entries}``, each ``(group_id, chunk_id)`` once, shuffled per group.

    ``system_rows`` is one iterable of result rows per system run (a mapping keyed by system name, or a plain iterable
    of such iterables); a row carries ``qid`` (or ``item_id``) and ``post_provenance`` (chunk ids, or
    ``{chunk_id, rank, ...}`` entries). The system names are never read into the result. ``items`` gives the
    qid to group mapping; a row whose qid is not in ``items`` belongs to another split and is skipped.
    ``span_relevant`` is ``{group_id: chunk ids}`` (see :func:`span_relevant_by_group`) and is added to the pool whole.
    """
    if depth < 1:
        raise ValueError("depth must be at least 1")
    group_of = _group_of_qid(items)
    runs = system_rows.values() if isinstance(system_rows, Mapping) else system_rows
    chunk_ids: dict[str, set[str]] = {group_id: set() for group_id in group_of.values()}
    for rows in runs:
        for row in rows:
            group_id = group_of.get(_row_qid(row))
            if group_id is not None:
                chunk_ids[group_id].update(_ranked_chunk_ids(row, depth))
    for group_id, relevant in (span_relevant or {}).items():
        if group_id in chunk_ids:
            chunk_ids[group_id].update(str(c) for c in relevant)
    pool: dict[str, tuple[PoolEntry, ...]] = {}
    for group_id in sorted(chunk_ids):
        ordered = sorted(chunk_ids[group_id])  # canonical order first, so the shuffle depends on the seed only
        random.Random(f"{seed}:{group_id}").shuffle(ordered)
        pool[group_id] = tuple(PoolEntry(group_id, chunk_id) for chunk_id in ordered)
    return pool


def flatten_pool(pool: Mapping[str, Iterable[PoolEntry]] | Iterable[PoolEntry]) -> list[PoolEntry]:
    """Pool entries in pool order (groups sorted, each group in its blind shuffled order)."""
    if isinstance(pool, Mapping):
        return [entry for group_id in sorted(pool) for entry in pool[group_id]]
    return list(pool)


def pool_sha8(entries: Mapping[str, Iterable[PoolEntry]] | Iterable[PoolEntry]) -> str:
    """First 8 hex of the sha256 over the sorted canonical entries (order and shuffle do not matter)."""
    canonical = sorted((e.group_id, e.chunk_id) for e in flatten_pool(entries))
    payload = json.dumps(canonical, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:8]


def pool_todo_name(split: str, entries: Mapping[str, Iterable[PoolEntry]] | Iterable[PoolEntry]) -> str:
    """``pool_<split>_<poolsha8>.todo.jsonl`` (D-14)."""
    return f"pool_{split}_{pool_sha8(entries)}.todo.jsonl"


def write_pool_todo(path: Path | str, entries: Mapping[str, Iterable[PoolEntry]] | Iterable[PoolEntry]) -> Path:
    """Write the ids-only to-do file ``{group_id, chunk_id}`` per line, in the order given."""
    rows = [{"group_id": e.group_id, "chunk_id": e.chunk_id} for e in flatten_pool(entries)]
    for row in rows:
        assert_committed_json_clean(row)
    target = Path(path)
    atomic_write_text(target, jsonl_text(rows))
    return target


def _judged_pairs(qrels: Mapping[str, Mapping[str, int]] | Iterable[GroupJudgment]) -> set[tuple[str, str]]:
    if isinstance(qrels, Mapping):
        return {(group_id, chunk_id) for group_id, graded in qrels.items() for chunk_id in graded}
    return {(j.group_id, j.chunk_id) for j in qrels}


def unjudged(
    pool: Mapping[str, Iterable[PoolEntry]] | Iterable[PoolEntry],
    qrels: Mapping[str, Mapping[str, int]] | Iterable[GroupJudgment],
) -> list[PoolEntry]:
    """Pool pairs that carry no judgment yet, in pool order, so a re-pool asks only for new pairs (D-14).

    ``qrels`` is :func:`group_grades` output (``{group_id: {chunk_id: grade}}``) or an iterable of
    :class:`GroupJudgment`.
    """
    judged = _judged_pairs(qrels)
    return [entry for entry in flatten_pool(pool) if (entry.group_id, entry.chunk_id) not in judged]


# --------------------------------------------------------------------------- qrels
def expand_group_judgments(judgments: Iterable[GroupJudgment], items: Iterable[Any]) -> list[QrelRow]:
    """One Phase 12 ``QrelRow`` per qid of the judged group, all with the same grade, round, annotator and timestamp."""
    qids = _qids_by_group(items)
    rows: list[QrelRow] = []
    for judgment in judgments:
        if judgment.group_id not in qids:
            raise ValueError("a judgment names a group that has no items")
        rows.extend(
            QrelRow(
                qid=qid,
                chunk_id=judgment.chunk_id,
                grade=judgment.grade,
                round=judgment.round,
                annotator=judgment.annotator,
                labelled_at=judgment.labelled_at,
            )
            for qid in qids[judgment.group_id]
        )
    return rows


def load_qrels(path: Path | str) -> list[QrelRow]:
    """Read a ``qrels_v1.jsonl`` through Phase 12's ``QrelRow`` model; a missing file is an empty list."""
    source = Path(path)
    if not source.exists():
        return []
    rows: list[QrelRow] = []
    for number, line in enumerate(source.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            rows.append(QrelRow.model_validate_json(line))
        except ValueError:
            raise ValueError(f"line {number} of the qrels file is not a valid qrels/1.0 row") from None
    return rows


def _meta_path(path: Path) -> Path:
    return path.with_name(f"{path.stem}.meta.json")


def write_qrels(path: Path | str, rows: Iterable[QrelRow], meta: QrelsMeta) -> Path:
    """Merge *rows* into the qrels file by ``(qid, chunk_id, round)`` (new rows win) and write it with its meta file.

    Both files are checked with ``assert_committed_json_clean`` before either is replaced. An existing meta file that
    differs from *meta* is refused: judgments made against another index or chunker are not comparable.
    """
    target = Path(path)
    meta_target = _meta_path(target)
    meta_doc = meta.model_dump()
    if meta_target.exists() and json.loads(meta_target.read_text(encoding="utf-8")) != meta_doc:
        raise ValueError("qrels meta differs from the existing qrels meta file; judgments are not comparable")
    merged: dict[tuple[str, str, int], QrelRow] = {(r.qid, r.chunk_id, r.round): r for r in load_qrels(target)}
    for row in rows:
        merged[(row.qid, row.chunk_id, row.round)] = row
    ordered = [merged[key] for key in sorted(merged)]
    docs = [row.model_dump() for row in ordered]
    for doc in docs:
        assert_committed_json_clean(doc)
    assert_committed_json_clean(meta_doc)
    atomic_write_text(target, jsonl_text(docs))
    atomic_write_text(meta_target, json.dumps(meta_doc, sort_keys=True, indent=2, ensure_ascii=False) + "\n")
    return target


def group_grades(qrels: Iterable[QrelRow], items: Iterable[Any]) -> dict[str, dict[str, int]]:
    """``{group_id: {chunk_id: grade}}`` from qrels rows, refusing a group whose qids disagree (D-14).

    The scored grade of a ``(qid, chunk_id)`` is its earliest round (round 1 is the label that is scored; round 2 exists
    for intra-rater agreement). Rows of qids that are not in *items* (another split) are ignored. Every qid of a group
    must carry the same grade for a chunk, and a chunk judged for some qids of a group and not for the others is
    refused as well, so a half-expanded judgment never scores.
    """
    qids = _qids_by_group(items)
    group_of = {qid: group_id for group_id, group_qids in qids.items() for qid in group_qids}
    earliest: dict[tuple[str, str], tuple[int, int]] = {}  # (qid, chunk_id) -> (round, grade)
    for row in qrels:
        if row.qid not in group_of:
            continue
        key = (row.qid, row.chunk_id)
        if key not in earliest or row.round < earliest[key][0]:
            earliest[key] = (row.round, row.grade)
    per_chunk: dict[tuple[str, str], dict[str, int]] = {}  # (group_id, chunk_id) -> {qid: grade}
    for (qid, chunk_id), (_round, grade) in earliest.items():
        per_chunk.setdefault((group_of[qid], chunk_id), {})[qid] = grade
    result: dict[str, dict[str, int]] = {}
    for (group_id, chunk_id), by_qid in sorted(per_chunk.items()):
        if set(by_qid) != set(qids[group_id]) or len(set(by_qid.values())) != 1:
            raise ValueError("the qids of a group disagree on a chunk judgment")
        result.setdefault(group_id, {})[chunk_id] = next(iter(by_qid.values()))
    return result

