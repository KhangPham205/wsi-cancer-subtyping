"""Who decided the reference labels: the committed label-provenance declaration of Phase 17 (ADR-64).

Torch-free: the standard library, the closed annotation task list and the committed-JSON privacy check.

Every row of a ``human-label/1.0`` file carries an ``annotator`` id, and the id says nothing about whether a person or an
AI/script decided the label. The user declared on 2026-10-28 that three dev label sets were AI/script-made although every row
says ``student-1``. A scorer must therefore never infer the origin of a label from the row (timestamps included): it reads one
committed declaration, ``knowledge/eval/labels/<run_id>/provenance.json``, with one entry per ``(task, round, annotator)``::

    {"schema": "label-provenance/1.0", "run_id": "...",
     "declarations": [{"task", "round", "annotator", "source", "n_labels", "declared_by", "declared_on", "note"}]}

* ``source`` is ``human`` or ``ai_or_script``. ``declared_by`` is always ``user``: only the user declares a provenance.
* The file carries counts and a note, never an item id or an item text (it passes ``assert_committed_json_clean``).
* **No declaration means ``human``** (today's behaviour), and every record then says so: ``declared: false``. A label set
  that a declaration does not cover is likewise read as ``human`` and listed under ``undeclared``; a run that mixes both is
  ``mixed`` and is treated as not human.
* **A declared count must match the labels the scorer can see** (``label_provenance_invalid``), so labels added later under
  the same annotator id and round cannot silently inherit the declaration.
* Label-based numbers resting on a not-human set are capped at ``IMPLEMENTED`` (:func:`cap_honesty`); the honesty vocabulary
  is the Phase 5 one (``run_manifest.HONESTY_LEVELS``), nothing new is defined here.
"""

from __future__ import annotations

import datetime as _dt
import json
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from wsi_ai.evaluation.annotation import TASKS
from wsi_ai.evaluation.rag_config import EvalError
from wsi_ai.privacy import PrivacyLeakError, assert_committed_json_clean

__all__ = [
    "FILENAME",
    "SCHEMA",
    "SOURCES",
    "Declaration",
    "Provenance",
    "cap_honesty",
    "label_name",
    "load",
    "n_labels_by_source",
    "parse",
    "resolve",
]

SCHEMA = "label-provenance/1.0"
FILENAME = "provenance.json"
HUMAN = "human"
AI_OR_SCRIPT = "ai_or_script"
MIXED = "mixed"
SOURCES = (HUMAN, AI_OR_SCRIPT)
DECLARED_BY = "user"
#: What an undeclared label set is read as, said out loud wherever the reading is used.
NO_DECLARATION_BASIS = "no declaration; treated as human"
#: The honesty level of a number that rests on labels no human decided.
LABEL_HONESTY_CAP = "IMPLEMENTED"

_ANNOTATOR = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ROOT_KEYS = frozenset({"schema", "run_id", "declarations"})
_ENTRY_KEYS = frozenset(
    {
        "task",
        "round",
        "annotator",
        "source",
        "n_labels",
        "declared_by",
        "declared_on",
        "note",
    }
)
_NOTE_MAX = 1200
_HONESTY_ORDER = ("IMPLEMENTED", "SYNTHETIC-TESTED", "REAL-VERIFIED", "TRAINED-ON-REAL")


def _invalid(message: str) -> EvalError:
    return EvalError(
        "label_provenance_invalid", f"the label provenance declaration {message}"
    )


@dataclass(frozen=True)
class Declaration:
    """One ``(task, round, annotator)`` entry: who decided those labels, and the count the declaration covers."""

    task: str
    round: int
    annotator: str
    source: str
    n_labels: int
    declared_by: str
    declared_on: str
    note: str


@dataclass(frozen=True)
class Provenance:
    """A parsed declaration file of one run."""

    run_id: str
    declarations: tuple[Declaration, ...]

    def find(self, task: str, round_number: int, annotator: str) -> Declaration | None:
        for declaration in self.declarations:
            if (declaration.task, declaration.round, declaration.annotator) == (
                task,
                round_number,
                annotator,
            ):
                return declaration
        return None


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _entry(index: int, raw: object) -> Declaration:
    where = f"declarations[{index}]"
    if not isinstance(raw, Mapping):
        raise _invalid(f"entry {where} is not an object")
    keys = set(raw)
    if keys != _ENTRY_KEYS:
        fields = sorted(keys ^ _ENTRY_KEYS)
        raise _invalid(
            f"entry {where} must have exactly the fields {sorted(_ENTRY_KEYS)}; check {fields}"
        )
    if raw["task"] not in TASKS:
        raise _invalid(f"{where}.task must be one of {list(TASKS)}")
    if not _is_int(raw["round"]) or raw["round"] not in (1, 2):
        raise _invalid(f"{where}.round must be 1 or 2")
    if not isinstance(raw["annotator"], str) or not _ANNOTATOR.fullmatch(
        raw["annotator"]
    ):
        raise _invalid(f"{where}.annotator must match {_ANNOTATOR.pattern}")
    if raw["source"] not in SOURCES:
        raise _invalid(f"{where}.source must be one of {list(SOURCES)}")
    if not _is_int(raw["n_labels"]) or raw["n_labels"] < 0:
        raise _invalid(f"{where}.n_labels must be a non-negative integer")
    if raw["declared_by"] != DECLARED_BY:
        raise _invalid(f"{where}.declared_by must be {DECLARED_BY!r}")
    declared_on = raw["declared_on"]
    if not isinstance(declared_on, str) or not _DATE.fullmatch(declared_on):
        raise _invalid(f"{where}.declared_on must be a YYYY-MM-DD date")
    try:
        _dt.date.fromisoformat(declared_on)
    except ValueError:
        raise _invalid(f"{where}.declared_on is not a calendar date") from None
    note = raw["note"]
    if not isinstance(note, str) or not note.strip() or len(note) > _NOTE_MAX:
        raise _invalid(
            f"{where}.note must be a non-empty text of at most {_NOTE_MAX} characters"
        )
    return Declaration(
        task=raw["task"],
        round=raw["round"],
        annotator=raw["annotator"],
        source=raw["source"],
        n_labels=raw["n_labels"],
        declared_by=raw["declared_by"],
        declared_on=declared_on,
        note=note.strip(),
    )


def parse(payload: object, *, run_id: str) -> Provenance:
    """Validate a declaration document for *run_id*; every refusal is ``label_provenance_invalid`` and names fields, not values."""
    if not isinstance(payload, Mapping) or set(payload) != _ROOT_KEYS:
        raise _invalid(
            f"must be an object with exactly the fields {sorted(_ROOT_KEYS)}"
        )
    if payload["schema"] != SCHEMA:
        raise _invalid(f"has schema other than {SCHEMA!r}")
    if payload["run_id"] != run_id:
        raise _invalid("was written for another run (run_id differs)")
    entries = payload["declarations"]
    if not isinstance(entries, list) or not entries:
        raise _invalid("needs a non-empty declarations list")
    parsed = tuple(_entry(index, raw) for index, raw in enumerate(entries))
    keys = [(d.task, d.round, d.annotator) for d in parsed]
    if len(set(keys)) != len(keys):
        raise _invalid("declares one (task, round, annotator) twice")
    try:
        assert_committed_json_clean(payload)
    except PrivacyLeakError:
        raise _invalid(
            "is not clean committed JSON (it holds an id, a path or a text it may not)"
        ) from None
    return Provenance(run_id=run_id, declarations=parsed)


def load(labels_dir: Path | str, *, run_id: str) -> Provenance | None:
    """The declaration of *run_id* in *labels_dir*, or ``None`` when the file does not exist (no declaration: labels read as human)."""
    path = Path(labels_dir) / FILENAME
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise _invalid("cannot be read as JSON") from None
    return parse(payload, run_id=run_id)


def _key_text(annotator: str, round_number: int) -> str:
    return f"{annotator} round {round_number}"


def resolve(
    provenance: Provenance | None,
    task: str,
    found: Mapping[tuple[str, int], int | None],
) -> dict[str, Any]:
    """What the *task* labels in use rest on.

    *found* maps ``(annotator, round)`` to the number of labels the scorer actually holds (``None`` when it cannot count them,
    for example a qrels file whose label files are not in the run). Returns ``{task, declared, source, basis, n_labels,
    declarations, undeclared, unverified_counts, file}``; ``source`` is ``human``, ``ai_or_script`` or ``mixed``.
    A declared count that differs from a counted label set raises ``label_provenance_invalid``.
    """
    used: list[Declaration] = []
    undeclared: list[dict[str, Any]] = []
    unverified: list[str] = []
    counts: dict[str, int] = {}
    for (annotator, round_number), count in sorted(
        found.items(), key=lambda item: (item[0][1], item[0][0])
    ):
        if count == 0:
            continue
        declaration = (
            provenance.find(task, round_number, annotator) if provenance else None
        )
        if declaration is None:
            undeclared.append(
                {"annotator": annotator, "round": round_number, "n_labels": count}
            )
            if count is not None:
                counts[HUMAN] = counts.get(HUMAN, 0) + count
            continue
        if count is None:
            unverified.append(_key_text(annotator, round_number))
        elif count != declaration.n_labels:
            raise _invalid(
                f"covers {declaration.n_labels} {task} labels of {_key_text(annotator, round_number)} "
                f"but the run holds {count}; update the declaration before scoring"
            )
        used.append(declaration)
        counts[declaration.source] = (
            counts.get(declaration.source, 0) + declaration.n_labels
        )
    sources = {d.source for d in used} | ({HUMAN} if undeclared else set())
    if not sources:
        source = HUMAN
    elif sources == {AI_OR_SCRIPT}:
        source = AI_OR_SCRIPT
    elif AI_OR_SCRIPT in sources:
        source = MIXED
    else:
        source = HUMAN
    if not used:
        basis = NO_DECLARATION_BASIS
    elif undeclared:
        basis = "declared labels as declared; labels the declaration does not cover are treated as human"
    else:
        basis = "as declared by the user"
    return {
        "task": task,
        "declared": bool(used),
        "source": source,
        "basis": basis,
        "n_labels": counts,
        "declarations": [asdict(d) for d in used],
        "undeclared": undeclared,
        "unverified_counts": unverified,
        "file": f"knowledge/eval/labels/{provenance.run_id}/{FILENAME}"
        if provenance
        else None,
    }


def label_name(summary: Mapping[str, Any]) -> str | None:
    """The name a not-human label set must carry wherever a rate says what it rests on; ``None`` for a human set.

    ``"AI/script labels, not human (declared by the user 2026-10-28)"``; a mixed set is named as such.
    """
    source = summary["source"]
    if source == HUMAN:
        return None
    ai = [d for d in summary["declarations"] if d["source"] == AI_OR_SCRIPT]
    who = ", ".join(sorted({d["declared_by"] for d in ai})) or DECLARED_BY
    dates = ", ".join(sorted({d["declared_on"] for d in ai}))
    if source == AI_OR_SCRIPT:
        return f"AI/script labels, not human (declared by the {who} {dates})"
    return f"mixed human and AI/script labels (AI/script part declared by the {who} {dates})"


def cap_honesty(level: str) -> str:
    """A label-based number that rests on not-human labels is at most ``IMPLEMENTED``; ``BLOCKED`` stays blocked."""
    if level == "BLOCKED":
        return level
    if level not in _HONESTY_ORDER:
        raise ValueError(f"unknown honesty level {level!r}")
    return min(level, LABEL_HONESTY_CAP, key=_HONESTY_ORDER.index)


def n_labels_by_source(summary: Mapping[str, Any]) -> dict[str, int]:
    """The counts by source of a resolved summary, in a fixed key order."""
    counts = summary["n_labels"]
    return {source: counts[source] for source in SOURCES if counts.get(source)}
