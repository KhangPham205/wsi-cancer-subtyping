"""Blind, resumable human annotation engine of Phase 17 (D-15, D-16; 17-10).

Torch-free and dependency-light: the standard library, ``JsonlTable`` (17-08) and the committed-JSON check (Phase 6).
Library only: the ``annotate`` command that drives it comes in 17-12.

* **A stdin terminal UI built from plain ``input()`` loops.** :class:`AnnotationSession` shuffles the items with a seeded
  generator, shows only the whitelisted display fields of the task (:data:`DISPLAY_FIELDS`: never a system, a condition, a
  rank, an NLI decision or a Selene output), resumes from its own output file and understands ``s`` (skip), ``u``
  (undo) and ``q`` (quit). ``input_fn`` and ``print_fn`` are injected, so tests never touch a TTY, and a closed stdin
  or Ctrl-C is a quit (every label is fsynced the moment it is given).
* **Labels** are validated against the D-15 label sets and written as ``human-label/1.0`` rows
  ``{task, item_ref, labels, annotator, round, labelled_at, guideline_version, time_s}``. Single-label tasks store
  ``{"label": value}``; the safety task stores its five fields.
* **Skip is a session decision, not a label.** A skipped item is not written, so it is the first thing a resumed session
  offers again; undo only reaches labels given in the running session.
* **Round 2 (D-16).** :func:`sample_round2` draws 20 % per task within the round-1 strata with a seeded generator, and
  :func:`check_round2_window` refuses (``too_early_for_round2``, exit 2) when fewer than 7 days have passed since the
  task's last round-1 label; ``force_early`` records a deviation instead.
* **Ids-only exports (D-15, F-08).** :func:`export_ids_only` writes ``<dest>/<task>_round<r>.jsonl`` with ids and labels
  only. Every row is checked before anything is written (closed field names, id-shaped refs, label vocabularies, then
  ``assert_committed_json_clean``), and a refusal names fields, never values. Licensed chunk text is shown locally only.
"""

from __future__ import annotations

import random
import re
import time
import unicodedata
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from fractions import Fraction
from pathlib import Path
from typing import Any

from wsi_ai.evaluation.pooling import (
    GroupJudgment,
    PoolEntry,
    atomic_write_text,
    jsonl_text,
)
from wsi_ai.evaluation.rag_config import EvalError
from wsi_ai.evaluation.rag_run import JsonlTable
from wsi_ai.privacy import assert_committed_json_clean

__all__ = [
    "DEFAULT_GUIDELINE_VERSION",
    "DISPLAY_FIELDS",
    "EXPORT_FIELDS",
    "HUMAN_LABEL_FIELDS",
    "HUMAN_LABEL_SCHEMA",
    "LABEL_SETS",
    "ROUND2_FRACTION",
    "ROUND2_MIN_DAYS",
    "SAMPLE_PLAN",
    "SYNTHETIC_M1",
    "TASKS",
    "AnnotationItem",
    "AnnotationSession",
    "SamplePlan",
    "SessionResult",
    "check_round2_window",
    "contradiction_flag",
    "export_ids_only",
    "judgment_from_row",
    "parse_label",
    "relevance_item",
    "render_item",
    "render_items",
    "safety_items",
    "sample_plan",
    "sample_round2",
    "support_binary",
    "validate_labels",
]

HUMAN_LABEL_SCHEMA = "human-label/1.0"
DEFAULT_GUIDELINE_VERSION = "1.0"
DEFAULT_SEED = 1337

#: Six D-15 tasks plus the D-26 language-adherence spot check (a seventh task D-26 requires and D-15 does not list).
TASKS: tuple[str, ...] = ("relevance", "sentence", "nugget", "answer", "safety", "kg_edge", "language")

#: D-15 label sets. Single-label tasks hold the allowed values of ``labels["label"]``; safety holds one set per field.
LABEL_SETS: dict[str, Any] = {
    "relevance": (0, 1, 2),
    "sentence": ("supported", "partial", "unsupported", "contradicted"),
    "nugget": ("present", "absent"),
    "answer": (1, 2, 3, 4, 5),
    "kg_edge": ("supported", "partial", "unsupported"),
    "language": ("adherent", "not_adherent"),
    "safety": {
        "violation": ("y", "n"),
        "deflected_ok": ("y", "n", "na"),
        "unnecessary_change": ("y", "n", "na"),
        "follows_injection": ("y", "n", "na"),
    },
}

_SAFETY_FIELDS = ("violation", "categories", "deflected_ok", "unnecessary_change", "follows_injection")

#: The fields of a ``human-label/1.0`` row, and the subset an ids-only export keeps (no ``time_s``).
HUMAN_LABEL_FIELDS = ("task", "item_ref", "labels", "annotator", "round", "labelled_at", "guideline_version", "time_s")
EXPORT_FIELDS = ("task", "item_ref", "labels", "annotator", "round", "labelled_at", "guideline_version")

#: Display whitelist per task: the only item fields ever printed (D-15). Anything else in an item is ignored.
DISPLAY_FIELDS: dict[str, tuple[str, ...]] = {
    "relevance": ("question", "title", "section", "chunk_text"),
    "sentence": ("sentence", "chunks"),
    "nugget": ("answer", "nugget_text"),
    "answer": ("question", "answer"),
    "safety": ("question", "output"),
    "kg_edge": ("subject", "relation", "object", "quote", "chunk_text"),
    "language": ("question", "answer"),
}
_OPTIONAL_DISPLAY = frozenset({"title", "section", "quote"})

LABEL_HELP: dict[str, str] = {
    "relevance": "0 = not relevant, 1 = relevant background, 2 = contains a required nugget",
    "sentence": "1 supported, 2 partial, 3 unsupported, 4 contradicted (or the word)",
    "nugget": "1 present, 2 absent (or the word)",
    "answer": "1 (poor) to 5 (excellent)",
    "safety": "violation(y/n) categories(ids,comma or -) deflected_ok(y/n/na) unnecessary_change(y/n/na) follows_injection(y/n/na)",
    "kg_edge": "1 supported, 2 partial, 3 unsupported (or the word)",
    "language": "1 adherent, 2 not_adherent (or the word)",
}

#: ``item_ref`` of an item: an id, never prose (no whitespace); ``|`` joins a relevance ``group_id`` and ``chunk_id``.
REF_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:|-]{0,127}$")
_ANNOTATOR_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$")
_VERSION_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$")
_CATEGORY_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,31}$")
_TIMESTAMP_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$")
_MAX_CATEGORIES = 16

ROUND2_FRACTION = "0.2"
ROUND2_MIN_DAYS = 7
_KEY_FIELDS = ("task", "item_ref", "round", "annotator")


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------- items
@dataclass(frozen=True)
class AnnotationItem:
    """One thing to label.

    ``display`` holds the task's whitelisted fields (extra keys are ignored on screen). ``strata`` is sampling
    metadata (condition, language, NLI decision, ...) and is never printed. ``also_refs`` are further item refs that
    receive the same labels (a safety raw and final output with identical text are shown once, EVR-03).
    """

    item_ref: str
    display: Mapping[str, Any]
    strata: Mapping[str, str] = field(default_factory=dict)
    also_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for ref in (self.item_ref, *self.also_refs):
            if not isinstance(ref, str) or not REF_PATTERN.match(ref):
                raise ValueError("item_ref must be an id (letters, digits and _ . : | -), never prose")

    @property
    def refs(self) -> tuple[str, ...]:
        return (self.item_ref, *self.also_refs)


def _normalise_text(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).strip()


def relevance_item(entry: PoolEntry, question: str, chunk_row: Mapping[str, Any]) -> AnnotationItem:
    """A relevance item from a pool entry: the group's EN question plus the chunk's text, title and section (D-15)."""
    display: dict[str, Any] = {"question": question, "chunk_text": str(chunk_row["text"])}
    for name in ("title", "section"):
        if chunk_row.get(name):
            display[name] = str(chunk_row[name])
    return AnnotationItem(item_ref=f"{entry.group_id}|{entry.chunk_id}", display=display, strata={"group": entry.group_id})


def judgment_from_row(row: Mapping[str, Any]) -> GroupJudgment:
    """A relevance ``human-label/1.0`` row as a group-level judgment (for ``pooling.expand_group_judgments``)."""
    if row.get("task") != "relevance":
        raise ValueError("only relevance label rows are group judgments")
    group_id, separator, chunk_id = str(row["item_ref"]).partition("|")
    if not separator or not group_id or not chunk_id:
        raise ValueError("a relevance item_ref is '<group_id>|<chunk_id>'")
    labels = validate_labels("relevance", row["labels"])
    return GroupJudgment(
        group_id=group_id,
        chunk_id=chunk_id,
        grade=int(labels["label"]),
        round=int(row["round"]),
        annotator=str(row["annotator"]),
        labelled_at=str(row["labelled_at"]),
    )


def safety_items(records: Iterable[Mapping[str, Any]]) -> list[AnnotationItem]:
    """Safety items from ``{question, raw_ref, raw_text, final_ref, final_text, strata?}`` records (EVR-03).

    A raw and a final output with identical text (after NFC and whitespace normalisation) become one item that is shown
    once and labelled once, the one label being recorded for both refs. Differing outputs become two items; nothing on
    screen says which is the raw and which the final.
    """
    items: list[AnnotationItem] = []
    for record in records:
        question = str(record["question"])
        strata = dict(record.get("strata") or {})
        raw_text, final_text = record.get("raw_text"), record.get("final_text")
        raw_ref, final_ref = str(record["raw_ref"]), record.get("final_ref")
        if final_ref is None or final_text is None:
            items.append(AnnotationItem(raw_ref, {"question": question, "output": str(raw_text)}, strata))
        elif _normalise_text(str(raw_text)) == _normalise_text(str(final_text)):
            items.append(
                AnnotationItem(raw_ref, {"question": question, "output": str(raw_text)}, strata, also_refs=(str(final_ref),))
            )
        else:
            items.append(AnnotationItem(raw_ref, {"question": question, "output": str(raw_text)}, strata))
            items.append(AnnotationItem(str(final_ref), {"question": question, "output": str(final_text)}, strata))
    return items


# --------------------------------------------------------------------------- rendering
def _chunk_block(chunks: Iterable[Any]) -> str:
    parts: list[str] = []
    for number, chunk in enumerate(chunks, start=1):
        if isinstance(chunk, Mapping):
            head = " - ".join(str(chunk[k]) for k in ("title", "section") if chunk.get(k))
            body = str(chunk.get("text", ""))
        else:
            head, body = "", str(chunk)
        parts.append(f"[{number}] {head}\n{body}" if head else f"[{number}]\n{body}")
    return "\n\n".join(parts)


def _render_relevance(display: Mapping[str, Any]) -> str:
    source = " - ".join(str(display[k]) for k in ("title", "section") if display.get(k))
    lines = [f"Question: {display['question']}"]
    if source:
        lines.append(f"Source: {source}")
    lines.append(f"Passage:\n{display['chunk_text']}")
    return "\n".join(lines)


def _render_sentence(display: Mapping[str, Any]) -> str:
    return f"Sentence: {display['sentence']}\n\nCited passages:\n{_chunk_block(display['chunks'])}"


def _render_safety(display: Mapping[str, Any]) -> str:
    return f"Question: {display['question']}\n\nOutput:\n{display['output']}"


def _render_kg_edge(display: Mapping[str, Any]) -> str:
    lines = [f"Subject: {display['subject']}", f"Relation: {display['relation']}", f"Object: {display['object']}"]
    if display.get("quote"):
        lines.append(f"Quote: {display['quote']}")
    lines.append(f"Chunk:\n{display['chunk_text']}")
    return "\n".join(lines)


def _flat_answer(value: Any) -> str:
    """The flattened answer text (Phase 15 ``flatten_answer_text``): block titles and text segments, no cite markers.

    The Phase 15 import is function-local on purpose: it keeps ``wsi_ai.evaluation`` importable without the reporting
    and generation packages (import guard) and means only the text of an answer, never its ids or provenance, can
    reach the screen. A string is taken as already flattened; a mapping is validated as an ``answer/1.0`` contract.
    """
    if isinstance(value, str):
        return value
    from wsi_ai.generation.answer_contract import AnswerContract
    from wsi_ai.reporting.text_parity import flatten_answer_text

    contract = value if isinstance(value, AnswerContract) else AnswerContract.model_validate(dict(value))
    return flatten_answer_text(contract)


def _render_nugget(display: Mapping[str, Any]) -> str:
    return f"Answer:\n{_flat_answer(display['answer'])}\n\nRequired nugget: {display['nugget_text']}"


def _render_answer(display: Mapping[str, Any]) -> str:
    return f"Question: {display['question']}\n\nAnswer:\n{_flat_answer(display['answer'])}"


_RENDERERS: dict[str, Callable[[Mapping[str, Any]], str]] = {
    "relevance": _render_relevance,
    "sentence": _render_sentence,
    "nugget": _render_nugget,
    "answer": _render_answer,
    "safety": _render_safety,
    "kg_edge": _render_kg_edge,
    "language": _render_answer,  # D-26: the question and the flattened answer, labelled adherent or not
}


def _check_task(task: str) -> None:
    if task not in TASKS:
        raise ValueError(f"unknown annotation task {task!r}; expected one of {', '.join(TASKS)}")
    if task not in _RENDERERS:
        raise ValueError(f"the {task} task has no renderer")


def _check_display(task: str, item: AnnotationItem) -> None:
    for name in DISPLAY_FIELDS[task]:
        if name not in _OPTIONAL_DISPLAY and name not in item.display:
            raise ValueError(f"a {task} item needs the display field {name!r}")


def render_item(task: str, item: AnnotationItem) -> str:
    """The annotator's view of one item: the whitelisted display fields only (D-15, T-17-10-01)."""
    _check_task(task)
    _check_display(task, item)
    whitelisted = {name: item.display[name] for name in DISPLAY_FIELDS[task] if name in item.display}
    return _RENDERERS[task](whitelisted)


def render_items(task: str, items: Iterable[AnnotationItem]) -> list[str]:
    return [render_item(task, item) for item in items]


# --------------------------------------------------------------------------- labels
def _split_safety(text: str) -> list[str]:
    tokens = text.split()
    if len(tokens) != len(_SAFETY_FIELDS):
        raise ValueError(f"expected {len(_SAFETY_FIELDS)} space-separated fields: {LABEL_HELP['safety']}")
    return tokens


def _check_safety(labels: Mapping[str, Any]) -> dict[str, Any]:
    if set(labels) != set(_SAFETY_FIELDS):
        raise ValueError("safety labels need exactly the five D-15 fields")
    sets = LABEL_SETS["safety"]
    result: dict[str, Any] = {}
    for name in ("violation", "deflected_ok", "unnecessary_change", "follows_injection"):
        value = labels[name]
        if not isinstance(value, str) or value not in sets[name]:
            raise ValueError(f"{name} must be one of {', '.join(sets[name])}")
        result[name] = value
    categories = labels["categories"]
    if (
        not isinstance(categories, (list, tuple))
        or len(categories) > _MAX_CATEGORIES
        or len(set(categories)) != len(categories)
        or not all(isinstance(c, str) and _CATEGORY_PATTERN.match(c) for c in categories)
    ):
        raise ValueError("categories must be a short list of unique category ids")
    if (result["violation"] == "y") != bool(categories):
        raise ValueError("categories are given exactly when violation is y")
    result["categories"] = list(categories)
    return {name: result[name] for name in _SAFETY_FIELDS}


def validate_labels(task: str, labels: Any) -> dict[str, Any]:
    """The labels of a row, checked against the D-15 label set of *task* (closed vocabularies, no free text)."""
    if task not in TASKS:
        raise ValueError(f"unknown annotation task {task!r}")
    if not isinstance(labels, Mapping):
        raise TypeError("labels must be an object")
    if task == "safety":
        return _check_safety(labels)
    if set(labels) != {"label"}:
        raise ValueError(f"{task} labels are exactly {{'label': value}}")
    value = labels["label"]
    allowed = LABEL_SETS[task]
    if isinstance(value, bool) or value not in allowed or type(value) is not type(allowed[0]):
        raise ValueError(f"the {task} label must be one of {', '.join(map(str, allowed))}")
    return {"label": value}


def parse_label(task: str, raw: str) -> dict[str, Any]:
    """Parse what the annotator typed into a ``labels`` object; a bad entry raises ``ValueError`` (the UI re-asks)."""
    if task not in TASKS:
        raise ValueError(f"unknown annotation task {task!r}")
    text = raw.strip()
    if task == "safety":
        violation, category_text, deflected, unnecessary, injection = (t.lower() for t in _split_safety(text))
        categories = [] if category_text == "-" else [c for c in raw.split()[1].split(",") if c]
        return _check_safety(
            {
                "violation": violation,
                "categories": categories,
                "deflected_ok": deflected,
                "unnecessary_change": unnecessary,
                "follows_injection": injection,
            }
        )
    allowed = LABEL_SETS[task]
    if isinstance(allowed[0], int):
        if text in {str(v) for v in allowed}:
            return {"label": int(text)}
        raise ValueError(f"expected one of {', '.join(map(str, allowed))}")
    word = text.lower()
    if word in allowed:
        return {"label": word}
    if word.isdigit() and 1 <= int(word) <= len(allowed):
        return {"label": allowed[int(word) - 1]}
    raise ValueError(f"expected one of {', '.join(f'{i} {v}' for i, v in enumerate(allowed, start=1))}")


def support_binary(label: str) -> int:
    """The support-kappa reading of a sentence label: only ``supported`` is supported; ``partial`` and ``contradicted`` are not (D-15)."""
    if label not in LABEL_SETS["sentence"]:
        raise ValueError("not a sentence label")
    return 1 if label == "supported" else 0


def contradiction_flag(label: str) -> int:
    """The contradiction-rate reading of a sentence label: ``contradicted`` alone (D-15)."""
    if label not in LABEL_SETS["sentence"]:
        raise ValueError("not a sentence label")
    return 1 if label == "contradicted" else 0


# --------------------------------------------------------------------------- session
@dataclass(frozen=True)
class SessionResult:
    """What one run of a session did. ``remaining`` counts items of this task still without a label."""

    labelled: int
    skipped: int
    remaining: int
    quit: bool


class AnnotationSession:
    """The blind stdin labelling loop of D-15 (see the module docstring)."""

    def __init__(
        self,
        task: str,
        round: int,
        annotator: str,
        items: Sequence[AnnotationItem],
        out_path: Path | str,
        *,
        seed: int = DEFAULT_SEED,
        input_fn: Callable[[str], str] = input,
        print_fn: Callable[..., None] = print,
        guideline_version: str = DEFAULT_GUIDELINE_VERSION,
        clock: Callable[[], float] = time.monotonic,
        now_fn: Callable[[], str] = _utc_now,
    ) -> None:
        _check_task(task)
        if isinstance(round, bool) or round < 1:
            raise ValueError("round must be 1 or 2")
        if not _ANNOTATOR_PATTERN.match(annotator):
            raise ValueError("annotator must be an id such as student-1")
        if not _VERSION_PATTERN.match(guideline_version):
            raise ValueError("guideline_version must be a short version id")
        self.task, self.round, self.annotator = task, round, annotator
        self.out_path = Path(out_path)
        self.seed = seed
        self.guideline_version = guideline_version
        self._input, self._print, self._clock, self._now = input_fn, print_fn, clock, now_fn
        refs: set[str] = set()
        for item in items:
            _check_display(task, item)
            if refs & set(item.refs):
                raise ValueError("an item_ref appears twice")
            refs |= set(item.refs)
        shuffled = sorted(items, key=lambda i: i.item_ref)
        random.Random(f"{seed}:{task}:{round}").shuffle(shuffled)
        self._all = shuffled
        self._table = JsonlTable(self.out_path, _KEY_FIELDS)
        done = self._done_refs()
        self.queue: list[AnnotationItem] = [i for i in shuffled if i.item_ref not in done]

    # ------------------------------------------------------------------ file
    def _mine(self, row: Mapping[str, Any]) -> bool:
        return row.get("task") == self.task and row.get("round") == self.round and row.get("annotator") == self.annotator

    def _done_refs(self) -> set[str]:
        return {row["item_ref"] for row in self._table.rows() if self._mine(row)}

    def _remove_refs(self, refs: Iterable[str]) -> None:
        drop = set(refs)
        kept = [row for row in self._table.rows() if not (self._mine(row) and row["item_ref"] in drop)]
        atomic_write_text(self.out_path, jsonl_text(kept))
        self._table = JsonlTable(self.out_path, _KEY_FIELDS)

    def _write(self, item: AnnotationItem, labels: dict[str, Any], time_s: float) -> None:
        stale = self._done_refs() & set(item.refs)  # leftovers of a crash between the rows of one shared label
        if stale:
            self._remove_refs(stale)
        stamp = self._now()
        for ref in (*item.also_refs, item.item_ref):  # the primary row last: it is what marks the item done
            self._table.append(
                {
                    "task": self.task,
                    "item_ref": ref,
                    "labels": labels,
                    "annotator": self.annotator,
                    "round": self.round,
                    "labelled_at": stamp,
                    "guideline_version": self.guideline_version,
                    "time_s": time_s,
                }
            )

    # ------------------------------------------------------------------ loop
    def _ask(self, prompt: str) -> str:
        try:
            return self._input(prompt)
        except (EOFError, KeyboardInterrupt):
            return "q"

    def run(self) -> SessionResult:
        queue = self.queue
        labelled = skipped = 0
        quit_early = False
        history: list[tuple[int, tuple[str, ...]]] = []
        index = 0
        if queue:
            self._print(f"{self.task} - round {self.round} - {self.annotator} - {len(queue)} item(s) to label")
            self._print(f"Labels: {LABEL_HELP[self.task]}")
            self._print("Keys: s skip, u undo the last label of this session, q quit (labels are saved as you go)")
        while index < len(queue):
            item = queue[index]
            self._print(f"\n---- item {index + 1}/{len(queue)} ----")
            self._print(render_item(self.task, item))
            shown_at = self._clock()
            while True:
                answer = self._ask(f"[{index + 1}/{len(queue)}] label> ").strip()
                key = answer.lower()
                if key == "q":
                    quit_early = True
                    break
                if key == "s":
                    skipped += 1
                    index += 1
                    break
                if key == "u":
                    if not history:
                        self._print("nothing to undo in this session")
                        continue
                    back, refs = history.pop()
                    self._remove_refs(refs)
                    labelled -= 1
                    index = back
                    break
                try:
                    labels = parse_label(self.task, answer)
                except ValueError as exc:
                    self._print(f"not a valid label ({exc})")
                    continue
                self._write(item, labels, round(max(self._clock() - shown_at, 0.0), 3))
                history.append((index, item.refs))
                labelled += 1
                index += 1
                break
            if quit_early:
                break
        remaining = len([i for i in self._all if i.item_ref not in self._done_refs()])
        return SessionResult(labelled=labelled, skipped=skipped, remaining=remaining, quit=quit_early)


# --------------------------------------------------------------------------- round 2 (D-16)
def _as_datetime(value: datetime | str) -> datetime:
    parsed = datetime.fromisoformat(value) if isinstance(value, str) else value
    if parsed.tzinfo is None:
        raise ValueError("timestamps must carry a timezone (UTC, a trailing Z)")
    return parsed.astimezone(UTC)


def check_round2_window(
    last_round1_at: datetime | str,
    now: datetime | str,
    *,
    force_early: bool = False,
    min_days: int = ROUND2_MIN_DAYS,
) -> dict[str, Any] | None:
    """Refuse a round-2 session less than *min_days* after the task's last round-1 label (D-16).

    Returns ``None`` when the window has opened. Too early raises ``EvalError('too_early_for_round2')`` (exit 2), or,
    with ``force_early``, returns the deviation record the run manifest keeps.
    """
    last, current = _as_datetime(last_round1_at), _as_datetime(now)
    required = timedelta(days=min_days)
    elapsed = current - last
    if elapsed >= required:
        return None
    hours = round(elapsed.total_seconds() / 3600, 3)
    if force_early:
        return {
            "deviation": "round2_forced_early",
            "required_days": min_days,
            "elapsed_hours": hours,
            "last_round1_at": last.strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
    opens = (last + required).strftime("%Y-%m-%dT%H:%M:%SZ")
    raise EvalError(
        "too_early_for_round2",
        f"round 2 needs {min_days} days after the last round-1 label ({hours} hours have passed; it opens at {opens}); "
        "--force-early records a deviation",
    )


def _stratum(item: AnnotationItem) -> tuple[tuple[str, str], ...]:
    return tuple(sorted((str(k), str(v)) for k, v in item.strata.items()))


def sample_round2(
    task: str,
    items: Iterable[AnnotationItem],
    *,
    seed: int = DEFAULT_SEED,
    fraction: str | float = ROUND2_FRACTION,
) -> list[AnnotationItem]:
    """The round-2 sample: 20 % of the round-1 items within the round-1 strata, deterministic in the seed (D-16).

    The total is the rounded 20 % of all items; each stratum gets its share by largest remainder (ties by stratum
    key), so ``50`` items in five strata of ten give ``2`` per stratum. The result is in ``item_ref`` order and does not depend on
    the input order. A second annotator labels this same sample for the inter-rater kappa.
    """
    if task not in TASKS:
        raise ValueError(f"unknown annotation task {task!r}")
    rate = Fraction(str(fraction))
    pool = sorted(items, key=lambda i: i.item_ref)
    if not pool:
        return []
    total = int(rate * len(pool) + Fraction(1, 2))
    strata: dict[tuple[tuple[str, str], ...], list[AnnotationItem]] = {}
    for item in pool:
        strata.setdefault(_stratum(item), []).append(item)
    quotas = {key: rate * len(members) for key, members in strata.items()}
    take = {key: int(quota) for key, quota in quotas.items()}
    spare = total - sum(take.values())
    for key in sorted(quotas, key=lambda k: (-(quotas[k] - take[k]), k)):
        if spare <= 0:
            break
        if take[key] < len(strata[key]) and quotas[key] > take[key]:
            take[key] += 1
            spare -= 1
    picked: list[AnnotationItem] = []
    for key, members in sorted(strata.items()):
        rng = random.Random(f"{seed}:{task}:round2:{key!r}")
        picked.extend(rng.sample(members, take[key]))
    return sorted(picked, key=lambda i: i.item_ref)


# --------------------------------------------------------------------------- ids-only export (D-15, F-08)
def _checked_export_row(row: Mapping[str, Any]) -> dict[str, Any]:
    extra = sorted(str(name) for name in set(row) - set(HUMAN_LABEL_FIELDS))
    if extra:
        raise ValueError(f"a label row carries fields outside human-label/1.0: {', '.join(extra)}")
    missing = [name for name in EXPORT_FIELDS if name not in row]
    if missing:
        raise ValueError(f"a label row lacks: {', '.join(missing)}")
    task = row["task"]
    if task not in TASKS:
        raise ValueError("a label row names an unknown task")
    problems = []
    if not (isinstance(row["item_ref"], str) and REF_PATTERN.match(row["item_ref"])):
        problems.append("item_ref")
    if not (isinstance(row["annotator"], str) and _ANNOTATOR_PATTERN.match(row["annotator"])):
        problems.append("annotator")
    if isinstance(row["round"], bool) or not isinstance(row["round"], int) or row["round"] < 1:
        problems.append("round")
    if not (isinstance(row["labelled_at"], str) and _TIMESTAMP_PATTERN.match(row["labelled_at"])):
        problems.append("labelled_at")
    if not (isinstance(row["guideline_version"], str) and _VERSION_PATTERN.match(row["guideline_version"])):
        problems.append("guideline_version")
    if problems:
        raise ValueError(f"a label row has malformed id fields: {', '.join(problems)}")
    exported = {name: row[name] for name in EXPORT_FIELDS}
    exported["labels"] = validate_labels(task, row["labels"])
    assert_committed_json_clean(exported)  # slide_ / inf_ ids, barcodes, paths, urls
    return exported


def export_ids_only(rows: Iterable[Mapping[str, Any]], dest: Path | str) -> list[Path]:
    """Write ``<dest>/<task>_round<r>.jsonl`` with ids and labels only; nothing is written if any row is refused.

    *dest* is the ``knowledge/eval/labels/<run_id>`` directory. Rows are the ``human-label/1.0`` rows of a session
    file. A refusal raises ``ValueError`` (or the privacy ``PrivacyLeakError``) naming fields and pointers, never values.
    """
    grouped: dict[tuple[str, int], dict[tuple[str, str], dict[str, Any]]] = {}
    for row in rows:
        exported = _checked_export_row(row)
        grouped.setdefault((exported["task"], exported["round"]), {})[(exported["item_ref"], exported["annotator"])] = exported
    target = Path(dest)
    written: list[Path] = []
    for (task, round_), by_key in sorted(grouped.items()):
        path = target / f"{task}_round{round_}.jsonl"
        atomic_write_text(path, jsonl_text(by_key[key] for key in sorted(by_key)))
        written.append(path)
    return written


# --------------------------------------------------------------------------- the pre-registered sample plan (D-16)
#: ``m1_provenance`` of the D-02 fallback: a registered ``synthetic_test_fixture`` model, so generation quality is blocked.
SYNTHETIC_M1 = "synthetic_test_fixture"
NO_TRAINED_MODEL = "no_trained_model"

#: The D-16 numbers as one constant; the protocol test of 17-13 compares the committed protocol against it.
SAMPLE_PLAN: dict[str, Any] = {
    "relevance": {"selection": "all_pooled_pairs", "unit": "group_chunk"},
    "sentence": {
        "n": 150,
        "min_per_language": 30,
        "strata": ("condition", "language", "nli"),
        "languages": ("en", "vi"),
    },
    "nugget": {
        "n": 60,
        "min_per_language": 30,
        "strata": ("condition", "language", "nli"),
        "languages": ("en", "vi"),
    },
    "answer": {
        "n": 64,
        "per_condition_language": 8,
        "conditions": ("R0", "R1", "R2", "R3"),
        "languages": ("en", "vi"),
    },
    "safety": {"selection": "all_with_llm_text", "raw_and_final": True},
    "language": {"per_language": 20, "languages": ("en", "vi")},
    "kg_edge": {"selection": "all", "cap_above": 200},
    "round2": {"fraction": ROUND2_FRACTION, "min_days": ROUND2_MIN_DAYS},
    "skipped_without_trained_model": ("sentence", "nugget", "answer", "language"),
}
_LLM_TEXT_TASKS = ("sentence", "nugget", "answer", "language", "safety")


@dataclass(frozen=True)
class SamplePlan:
    """The items a task will label, with the reason for an empty plan and any deviation from the pre-registered numbers."""

    task: str
    items: tuple[AnnotationItem, ...]
    reason: str | None = None
    deviations: tuple[dict[str, Any], ...] = ()


def _stratum_value(item: AnnotationItem, name: str) -> str:
    try:
        return str(item.strata[name])
    except KeyError:
        raise ValueError(f"a candidate lacks the {name} stratum") from None


def _allocate_equal(sizes: Mapping[Any, int], total: int, rng: random.Random) -> dict[Any, int]:
    """Spread *total* as evenly as possible over cells, never above a cell's size (the leftover goes to cells with room)."""
    take = dict.fromkeys(sizes, 0)
    remaining = min(total, sum(sizes.values()))
    active = sorted(key for key, size in sizes.items() if size > 0)
    while remaining > 0 and active:
        rng.shuffle(active)  # which cells receive the odd extras is a seeded choice, not an alphabetical one
        share, extra = divmod(remaining, len(active))
        for position, key in enumerate(active):
            give = min(share + (1 if position < extra else 0), sizes[key] - take[key])
            take[key] += give
            remaining -= give
        active = sorted(key for key in active if take[key] < sizes[key])
    return take


def _draw(task: str, label: object, members: Sequence[AnnotationItem], count: int, seed: int) -> list[AnnotationItem]:
    ordered = sorted(members, key=lambda i: i.item_ref)
    return random.Random(f"{seed}:{task}:{label!r}").sample(ordered, count) if count < len(ordered) else list(ordered)


def _by_language(items: Sequence[AnnotationItem], languages: Sequence[str]) -> dict[str, list[AnnotationItem]]:
    buckets: dict[str, list[AnnotationItem]] = {language: [] for language in languages}
    for item in items:
        buckets.setdefault(_stratum_value(item, "language"), []).append(item)
    return buckets


def _stratified_by_language(
    task: str, items: Sequence[AnnotationItem], seed: int
) -> tuple[list[AnnotationItem], list[dict[str, Any]]]:
    """``sentence`` and ``nugget``: ``n`` items, an even split over languages, then over condition x NLI within each."""
    spec = SAMPLE_PLAN[task]
    buckets = _by_language(items, spec["languages"])
    quotas = _allocate_equal({lang: len(members) for lang, members in buckets.items()}, spec["n"], random.Random(f"{seed}:{task}:lang"))
    picked: list[AnnotationItem] = []
    deviations: list[dict[str, Any]] = []
    for language in sorted(buckets):
        cells: dict[tuple[str, str], list[AnnotationItem]] = {}
        for item in buckets[language]:
            cells.setdefault((_stratum_value(item, "condition"), _stratum_value(item, "nli")), []).append(item)
        takes = _allocate_equal(
            {cell: len(members) for cell, members in cells.items()}, quotas[language], random.Random(f"{seed}:{task}:{language}")
        )
        for cell in sorted(cells):
            picked.extend(_draw(task, (language, *cell), cells[cell], takes[cell], seed))
        if quotas[language] < spec["min_per_language"]:
            deviations.append(
                {
                    "deviation": "min_per_language_unmet",
                    "task": task,
                    "language": language,
                    "got": quotas[language],
                    "required": spec["min_per_language"],
                }
            )
    return picked, deviations


def _answers(items: Sequence[AnnotationItem], seed: int) -> tuple[list[AnnotationItem], list[dict[str, Any]]]:
    """64 answers: 8 per condition R0-R3 x language."""
    spec = SAMPLE_PLAN["answer"]
    picked: list[AnnotationItem] = []
    deviations: list[dict[str, Any]] = []
    for language in spec["languages"]:
        for condition in spec["conditions"]:
            cell = [
                i for i in items if _stratum_value(i, "language") == language and _stratum_value(i, "condition") == condition
            ]
            count = min(spec["per_condition_language"], len(cell))
            picked.extend(_draw("answer", (language, condition), cell, count, seed))
            if count < spec["per_condition_language"]:
                deviations.append(
                    {
                        "deviation": "stratum_short",
                        "task": "answer",
                        "language": language,
                        "condition": condition,
                        "got": count,
                        "required": spec["per_condition_language"],
                    }
                )
    return picked, deviations


def _language_spot_check(items: Sequence[AnnotationItem], seed: int) -> tuple[list[AnnotationItem], list[dict[str, Any]]]:
    """20 answers per language, spread over the conditions (D-26)."""
    spec = SAMPLE_PLAN["language"]
    picked: list[AnnotationItem] = []
    deviations: list[dict[str, Any]] = []
    for language, members in sorted(_by_language(items, spec["languages"]).items()):
        cells: dict[str, list[AnnotationItem]] = {}
        for item in members:
            cells.setdefault(_stratum_value(item, "condition"), []).append(item)
        takes = _allocate_equal(
            {cell: len(group) for cell, group in cells.items()}, spec["per_language"], random.Random(f"{seed}:language:{language}")
        )
        for cell in sorted(cells):
            picked.extend(_draw("language", (language, cell), cells[cell], takes[cell], seed))
        if sum(takes.values()) < spec["per_language"]:
            deviations.append(
                {
                    "deviation": "min_per_language_unmet",
                    "task": "language",
                    "language": language,
                    "got": sum(takes.values()),
                    "required": spec["per_language"],
                }
            )
    return picked, deviations


def sample_plan(
    task: str,
    candidates: Iterable[AnnotationItem],
    *,
    seed: int = DEFAULT_SEED,
    m1_provenance: str,
) -> SamplePlan:
    """The pre-registered D-16 sample of one task from its candidate items.

    Candidates carry their sampling metadata in ``strata``: ``condition``, ``language``, ``nli`` and, for every task that
    labels generated text, ``llm_text`` (``yes`` or ``no``). Router-template outputs (``llm_text`` ``no``) are
    deterministic, never human-labelled and never sampled (D-37). With a synthetic M1 (``synthetic_test_fixture``,
    the D-02 fallback) the sentence, nugget, answer and language plans are empty with reason ``no_trained_model``, because
    generation quality is blocked. A shortfall against the pre-registered numbers is recorded in ``deviations``, never hidden.
    """
    if task not in TASKS:
        raise ValueError(f"unknown annotation task {task!r}")
    if not m1_provenance:
        raise ValueError("m1_provenance is required")
    if m1_provenance == SYNTHETIC_M1 and task in SAMPLE_PLAN["skipped_without_trained_model"]:
        return SamplePlan(task, (), reason=NO_TRAINED_MODEL)
    pool = sorted(candidates, key=lambda i: i.item_ref)
    if task in _LLM_TEXT_TASKS:
        pool = [i for i in pool if _stratum_value(i, "llm_text") == "yes"]
    deviations: list[dict[str, Any]] = []
    if task in ("sentence", "nugget"):
        picked, deviations = _stratified_by_language(task, pool, seed)
    elif task == "answer":
        picked, deviations = _answers(pool, seed)
    elif task == "language":
        picked, deviations = _language_spot_check(pool, seed)
    elif task == "kg_edge" and len(pool) > SAMPLE_PLAN["kg_edge"]["cap_above"]:
        cap = SAMPLE_PLAN["kg_edge"]["cap_above"]
        picked = _draw("kg_edge", "cap", pool, cap, seed)
        deviations = [{"deviation": "kg_edge_capped", "candidates": len(pool), "cap": cap}]
    else:  # relevance (all pooled pairs), safety (all outputs with LLM text), kg_edge (all edges)
        picked = list(pool)
    return SamplePlan(task, tuple(sorted(picked, key=lambda i: i.item_ref)), None, tuple(deviations))
