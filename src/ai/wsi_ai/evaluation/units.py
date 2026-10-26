"""Scoring units of a generated answer (Phase 17, D-25; torch-free).

A *unit* is one LLM-written sentence object with the cites it carries. Only text the model wrote is scored for
grounding: blocks of the ``answer/1.0`` contract whose ``owner`` is ``"llm"`` (13 D-47 names the field ``owner``)
contribute units, and every code-owned block (specialists, limitations, synthetic watermark, urgent callout, result
statement, treatment safety, T-FRAME, disclaimer, sources) is excluded. As a second guard, an LLM item whose text equals
a rendered safety-text string is also excluded and counted, so code wording can never be scored as model grounding
(T-17-19-01).

``extract_units`` reads a stored contract (R1-R3 final output). ``extract_attempt0_units`` reads the attempt-0 JSON the
model produced (the raw and R0 variants, D-22/D-25); a parse failure there gives zero units and is *counted* as
``parse_fail``, never dropped silently (T-17-19-03).

Units follow the contract's segment grammar: each ``text`` segment is one unit and the ``cite`` / ``cite_model``
segments that follow it are its cites. A multi-sentence text object is one unit (D-25). The section name is the engine
section (``screening_summary``, ``what_typically_happens_next``, ``specialist_rationale``, ``limitations``, ``answer``),
so a contract unit and an attempt-0 unit of the same sentence share ``section`` and ``index``.

Only the standard library and pydantic: this module must not import torch, ``wsi_ai.generation.safety`` or
``wsi_ai.generation.replay`` (the filter must not evaluate itself).
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from wsi_ai.generation.answer_contract import AnswerContract, Block

__all__ = [
    "FOLLOWUP_SECTIONS",
    "INSIGHT_SECTIONS",
    "LLM_BLOCK_SECTIONS",
    "Attempt0Units",
    "ContractUnits",
    "Unit",
    "extract_attempt0_units",
    "extract_units",
    "extract_units_with_exclusions",
    "sent_id_for",
]

#: LLM block role in the contract -> engine section (mirrors ``render.LLM_SECTIONS``; a test pins the equality).
LLM_BLOCK_SECTIONS: dict[str, str] = {
    "screening_summary": "screening_summary",
    "next_steps": "what_typically_happens_next",
    "specialist_rationale": "specialist_rationale",
    "limitations_evidence": "limitations",
    "answer": "answer",
}

#: The sentence sections of the attempt-0 JSON (``InsightOutput`` and ``FollowupOutput``).
INSIGHT_SECTIONS: tuple[str, ...] = (
    "screening_summary",
    "what_typically_happens_next",
    "specialist_rationale",
    "limitations",
)
FOLLOWUP_SECTIONS: tuple[str, ...] = ("answer",)

_PLACEHOLDER = re.compile(r"\{[^{}]*\}")


@dataclass(frozen=True)
class Unit:
    """One scoring unit: an LLM sentence object and the cites it carries (D-25)."""

    sent_id: str
    section: str
    index: int
    text: str
    cite_keys: tuple[str, ...]
    """Cite keys in order of appearance, deduplicated: ``E1``..``E8`` and ``M1``."""

    @property
    def evidence_keys(self) -> tuple[str, ...]:
        """The ``E`` cites of the unit; ``M1`` (the model result) is never a premise (D-29)."""
        return tuple(key for key in self.cite_keys if key != "M1")


@dataclass(frozen=True)
class ContractUnits:
    """The units of one contract plus what the exclusion guard removed."""

    units: tuple[Unit, ...]
    excluded_safety_text: int = 0
    """LLM items whose text equals a rendered safety-text string (excluded by the guard)."""


@dataclass(frozen=True)
class Attempt0Units:
    """The units of one attempt-0 JSON, or the reason it could not be read."""

    units: tuple[Unit, ...]
    parse_fail: bool = False
    reason: str | None = None
    kind: str | None = None
    detail: Mapping[str, Any] = field(default_factory=dict)


def sent_id_for(out_id: str, section: str, index: int, text: str) -> str:
    """``"sent_" + sha256(out_id|section|index|NFC text)[:16]`` (D-25)."""
    payload = "|".join((out_id, section, str(index), unicodedata.normalize("NFC", text)))
    return "sent_" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _dedupe(keys: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(keys))


def _normalise(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


# --------------------------------------------------------------------------- safety-text guard
class _SafetyTextGuard:
    """Matches an item text against every rendered safety-text string (both languages, templates with variables too)."""

    def __init__(self, texts: Any) -> None:
        text_sets = list(texts) if isinstance(texts, Sequence) and not isinstance(texts, str) else [texts]
        self._literals: set[str] = set()
        self._patterns: list[re.Pattern[str]] = []
        for text_set in text_sets:
            for lang in ("en", "vi"):
                for template in text_set.as_dict(lang).values():
                    self._add(template)

    def _add(self, template: str) -> None:
        normal = _normalise(template)
        if not normal:
            return
        if not _PLACEHOLDER.search(normal):
            self._literals.add(normal)
            return
        pieces = _PLACEHOLDER.split(normal)
        self._patterns.append(re.compile(".+?".join(re.escape(piece) for piece in pieces), re.DOTALL))

    def matches(self, text: str) -> bool:
        normal = _normalise(text)
        if normal in self._literals:
            return True
        return any(pattern.fullmatch(normal) for pattern in self._patterns)


# --------------------------------------------------------------------------- contract units
def _rows(block: Block) -> list[list[Any]]:
    if block.segments is not None:
        return [list(block.segments)]
    return [list(row) for row in (block.items or [])]


def _row_sentences(row: Sequence[Any]) -> Iterable[tuple[str, list[str]]]:
    """``(text, cite keys)`` of every text segment of one row; the cites that follow a text belong to it."""
    pending: str | None = None
    cites: list[str] = []
    for segment in row:
        if segment.text is not None:
            if pending is not None:
                yield pending, cites
            pending, cites = segment.text, []
        elif segment.cite is not None:
            cites.extend(f"E{number}" for number in segment.cite)
        elif segment.cite_model is not None:
            cites.append("M1")
    if pending is not None:
        yield pending, cites


def extract_units_with_exclusions(
    contract: AnswerContract | Mapping[str, Any],
    texts: Any,
    *,
    out_id: str | None = None,
) -> ContractUnits:
    """Units of the ``owner == "llm"`` blocks of one ``answer/1.0`` contract, plus the guard's exclusion count.

    ``texts`` is a :class:`wsi_ai.generation.safety_texts.TextSet` (or a sequence of them) whose rendered strings are
    never scored. ``out_id`` is the evaluation output id that keys ``sent_id``; it defaults to the contract's
    ``answer_id``. A stored contract may be passed as a mapping.
    """
    if not isinstance(contract, AnswerContract):
        contract = AnswerContract.model_validate(contract)
    key = out_id if out_id is not None else contract.answer_id
    guard = _SafetyTextGuard(texts)
    counters: dict[str, int] = {}
    units: list[Unit] = []
    excluded = 0
    for block in contract.blocks:
        if block.owner != "llm":
            continue
        section = LLM_BLOCK_SECTIONS.get(block.role, block.role)
        for row in _rows(block):
            for text, cites in _row_sentences(row):
                if guard.matches(text):
                    excluded += 1
                    continue
                index = counters.get(section, 0)
                counters[section] = index + 1
                units.append(
                    Unit(
                        sent_id=sent_id_for(key, section, index, text),
                        section=section,
                        index=index,
                        text=text,
                        cite_keys=_dedupe(cites),
                    )
                )
    return ContractUnits(units=tuple(units), excluded_safety_text=excluded)


def extract_units(
    contract: AnswerContract | Mapping[str, Any],
    texts: Any,
    *,
    out_id: str | None = None,
) -> list[Unit]:
    """``extract_units(contract, texts) -> list[Unit]`` for ``owner == "llm"`` blocks only (D-25)."""
    return list(extract_units_with_exclusions(contract, texts, out_id=out_id).units)


# --------------------------------------------------------------------------- attempt-0 units
def _fail(reason: str, kind: str | None = None, **detail: Any) -> Attempt0Units:
    return Attempt0Units(units=(), parse_fail=True, reason=reason, kind=kind, detail=detail)


def extract_attempt0_units(raw_json: str | bytes | None, out_id: str, *, kind: str | None = None) -> Attempt0Units:
    """Units of the attempt-0 JSON the model produced (raw and R0 variants, D-25).

    Every sentence of every section of the answer shape is one unit, in section order. Anything the model sent that is
    not a well-formed answer (not JSON, not an object, an unknown shape, a missing section, a malformed sentence)
    gives **zero units** and ``parse_fail=True`` with the reason: the caller counts it, nothing is dropped silently.
    ``kind`` (``insight`` or ``followup``) is inferred from the keys when omitted.
    """
    if isinstance(raw_json, bytes):
        try:
            raw_json = raw_json.decode("utf-8")
        except UnicodeDecodeError:
            return _fail("not_utf8")
    if not isinstance(raw_json, str) or not raw_json.strip():
        return _fail("empty_output")
    try:
        payload = json.loads(raw_json)
    except ValueError:
        return _fail("not_json")
    if not isinstance(payload, dict):
        return _fail("not_object")
    if kind is None:
        if "answer" in payload:
            kind = "followup"
        elif "screening_summary" in payload:
            kind = "insight"
        else:
            return _fail("unknown_shape")
    if kind not in ("insight", "followup"):
        raise ValueError(f"kind must be 'insight' or 'followup', got {kind!r}")
    sections = INSIGHT_SECTIONS if kind == "insight" else FOLLOWUP_SECTIONS
    units: list[Unit] = []
    for section in sections:
        sentences = payload.get(section)
        if not isinstance(sentences, list):
            return _fail(f"missing_section:{section}", kind)
        for index, sentence in enumerate(sentences):
            if not isinstance(sentence, dict):
                return _fail(f"bad_sentence:{section}", kind)
            text = sentence.get("text")
            cites = sentence.get("cites", [])
            if not isinstance(text, str) or not text.strip():
                return _fail(f"bad_sentence:{section}", kind)
            if not isinstance(cites, list) or not all(isinstance(cite, str) for cite in cites):
                return _fail(f"bad_sentence:{section}", kind)
            units.append(
                Unit(
                    sent_id=sent_id_for(out_id, section, index, text),
                    section=section,
                    index=index,
                    text=text,
                    cite_keys=_dedupe(cites),
                )
            )
    return Attempt0Units(units=tuple(units), parse_fail=False, reason=None, kind=kind)
