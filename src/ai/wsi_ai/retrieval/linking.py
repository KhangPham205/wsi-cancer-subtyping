"""EN/VI question normalisation and KG alias linking (D-10..D-13, RET-02).

Every text primitive is imported from Phase 11's :mod:`wsi_ai.text.normalize`
(R-31, D-10); this module defines no normaliser, tone table or alias-key
function of its own (an absence test pins that).  The one re-export,
:func:`alias_key`, is the same function object Phase 11's KG compile uses, so
linking can never drift from the build-time collision check.

Matching runs on token spans of the normalised question.  Each candidate span
is keyed with the imported :func:`alias_key` (exact pass) or
:func:`stripped_alias_key` (stripped pass), which reuses the normaliser's
marker joining, edge stripping and syllable rule instead of re-implementing
them.  Spans are claimed longest-first, then leftmost; the stripped pass only
touches tokens no exact match covers; both language tables always run (there
is no language detection); and the output holds one entry per node ordered by
``(start, node_id)``.

``start``/``end`` are character offsets into the normalised question text.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any, Literal

from wsi_ai.retrieval.config import RetrieverConfig
from wsi_ai.retrieval.errors import IndexIncompatibleError, RequestValidationError
from wsi_ai.text.normalize import (
    alias_key,
    alias_keys,
    collapse_ws,
    nfc,
    stripped_alias_key,
    strip_invisible,
)

__all__ = [
    "alias_key",
    "NormalizedQuestion",
    "AliasEntry",
    "AliasIndex",
    "LinkedEntity",
    "normalize_question",
    "link_entities",
]

#: Non-whitespace runs: token spans for candidate matching.
_TOKEN = re.compile(r"\S+")


@dataclass(frozen=True)
class NormalizedQuestion:
    """A question after the D-11 pipeline plus its content hash."""

    text: str
    question_sha256: str


@dataclass(frozen=True)
class AliasEntry:
    """One alias-index row: the owning node and the source language."""

    node_id: str
    lang: Literal["en", "vi"]


@dataclass(frozen=True)
class LinkedEntity:
    """One linked node (D-13): the span, the key and how it matched."""

    node_id: str
    matched_key: str
    lang: Literal["en", "vi"]
    start: int
    end: int
    via: Literal["exact", "stripped"]


def normalize_question(
    question: str, *, max_chars: int = RetrieverConfig.question_max_chars
) -> NormalizedQuestion:
    """Run the D-11 pipeline on *question*.

    Steps: NFC, invisible-strip, whitespace-collapse and strip, each through
    the imported Phase 11 primitive; then cap at *max_chars*; then reject an
    empty result with :exc:`RequestValidationError`.  ``question_sha256`` is
    the sha256 of the capped normalised text, so equal inputs hash equally
    across processes.
    """
    if not isinstance(question, str):
        raise RequestValidationError(
            "question must be a string.", reason="not_a_string", detail="question"
        )
    text = collapse_ws(strip_invisible(nfc(question))).strip()
    text = text[:max_chars]
    if not text:
        raise RequestValidationError(
            "question is empty after normalisation.",
            reason="empty_question",
            detail="question",
        )
    return NormalizedQuestion(
        text=text, question_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest()
    )


class AliasIndex:
    """The ``key -> exactly one node`` map over both languages (D-12).

    Built at load time from the node ``name`` and ``aliases`` of both
    languages; a precomputed index is never trusted.  A key reaching a second
    node raises the re-exported :exc:`IndexIncompatibleError` with reason
    ``alias_collision`` instead of choosing — unreachable for a Phase 11-opened
    index, kept so linking can never pick silently.
    """

    def __init__(
        self,
        exact: dict[str, AliasEntry] | None = None,
        stripped: dict[str, AliasEntry] | None = None,
    ) -> None:
        self.exact: dict[str, AliasEntry] = dict(exact) if exact else {}
        self.stripped: dict[str, AliasEntry] = dict(stripped) if stripped else {}

    def __len__(self) -> int:
        return len(self.exact) + len(self.stripped)

    @staticmethod
    def _add(
        table: dict[str, AliasEntry],
        key: str,
        node_id: str,
        lang: Literal["en", "vi"],
        kind: Literal["exact", "stripped"],
    ) -> None:
        if not key:
            return
        seen = table.get(key)
        if seen is None:
            table[key] = AliasEntry(node_id=node_id, lang=lang)
        elif seen.node_id != node_id:
            category = (
                "stripped"
                if kind == "stripped"
                else ("same_language" if seen.lang == lang else "cross_language")
            )
            raise IndexIncompatibleError(
                f"alias key {key!r} is shared by two nodes.",
                reason="alias_collision",
                detail=f"{category}:{key}",
            )

    @classmethod
    def build(cls, kg: Any) -> AliasIndex:
        """Build the index from a KG file or compiled model (D-12).

        *kg* is any object with ``.nodes`` of node models carrying ``id``,
        ``name.en/vi`` and ``aliases.en/vi``.  EN names and aliases key the
        exact table; VI names and aliases key the exact table plus, for inputs
        of at least 2 syllables, the stripped table.  A stripped key is also
        checked against the exact table, mirroring Phase 11's collision
        category (c).
        """
        exact: dict[str, AliasEntry] = {}
        stripped: dict[str, AliasEntry] = {}
        for node in kg.nodes:
            node_id = node.id
            for text in [node.name.en, *node.aliases.en]:
                cls._add(exact, alias_key(text), node_id, "en", "exact")
            for text in [node.name.vi, *node.aliases.vi]:
                keys = alias_keys(text, "vi")
                cls._add(exact, keys.exact, node_id, "vi", "exact")
                if keys.stripped is not None:
                    if (
                        keys.stripped in exact
                        and exact[keys.stripped].node_id != node_id
                    ):
                        raise IndexIncompatibleError(
                            f"alias key {keys.stripped!r} is shared by two nodes.",
                            reason="alias_collision",
                            detail=f"stripped:{keys.stripped}",
                        )
                    cls._add(stripped, keys.stripped, node_id, "vi", "stripped")
        return cls(exact, stripped)


def _token_spans(text: str) -> list[tuple[int, int]]:
    return [(match.start(), match.end()) for match in _TOKEN.finditer(text)]


def _max_width(table: dict[str, AliasEntry]) -> int:
    width = 1
    for key in table:
        width = max(width, len(key.split(" ")))
    return width


def link_entities(
    question: str,
    alias_index: AliasIndex,
    *,
    max_chars: int = RetrieverConfig.question_max_chars,
) -> list[LinkedEntity]:
    """Link *question* to KG nodes through *alias_index* (D-13).

    The exact pass enumerates token spans (up to the widest exact key), keys
    each with the imported :func:`alias_key`, and claims spans longest-first,
    then leftmost.  The stripped pass keys the still-uncovered spans with the
    imported :func:`stripped_alias_key` — which already encodes the
    multisyllable rule — against the VI stripped table only.  Both language
    tables always run.  The output holds one entry per node (the earliest
    span wins) ordered by ``(start, node_id)``.
    """
    normalised = normalize_question(question, max_chars=max_chars).text
    tokens = _token_spans(normalised)
    claimed = [False] * len(tokens)
    matches: list[LinkedEntity] = []

    def _claim(width_max: int, table: dict[str, AliasEntry], via: str) -> None:
        candidates: list[tuple[int, int, int, str]] = []
        for start in range(len(tokens)):
            for end in range(start + 1, min(len(tokens), start + width_max) + 1):
                span_text = normalised[tokens[start][0] : tokens[end - 1][1]]
                if via == "exact":
                    key = alias_key(span_text)
                else:
                    key = stripped_alias_key(span_text)  # type: ignore[assignment]
                    if key is None:
                        continue
                if not key:
                    continue
                entry = table.get(key)
                if entry is not None:
                    candidates.append((end - start, start, end, key))
        candidates.sort(key=lambda item: (-item[0], item[1]))
        for _, start, end, key in candidates:
            if any(claimed[pos] for pos in range(start, end)):
                continue
            for pos in range(start, end):
                claimed[pos] = True
            entry = table[key]
            matches.append(
                LinkedEntity(
                    node_id=entry.node_id,
                    matched_key=key,
                    lang=entry.lang,
                    start=tokens[start][0],
                    end=tokens[end - 1][1],
                    via=via,  # type: ignore[arg-type]
                )
            )

    _claim(_max_width(alias_index.exact), alias_index.exact, "exact")
    _claim(_max_width(alias_index.stripped), alias_index.stripped, "stripped")

    best: dict[str, LinkedEntity] = {}
    for match in matches:
        seen = best.get(match.node_id)
        if seen is None or (match.start, -(match.end - match.start)) < (
            seen.start,
            -(seen.end - seen.start),
        ):
            best[match.node_id] = match
    return sorted(best.values(), key=lambda item: (item.start, item.node_id))
