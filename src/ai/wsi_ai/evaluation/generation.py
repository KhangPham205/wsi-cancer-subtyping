"""Generation metrics of the RAG evaluation (Phase 17, D-26, D-29, F-11; torch-free, stub-NLI testable).

Every NLI-based metric goes through the :class:`wsi_ai.evaluation.nli.NliScorer` protocol (the stub in tests, the pinned
mDeBERTa in the eval env), optionally through the pair cache so a pair is scored once (D-29). A pair is
``(premise, hypothesis)`` with the cited or corpus chunk text as premise and the unit (or nugget) as hypothesis; the
decision rule is the scorer's argmax label and *entailment* is the label ``entailment``.

Conventions that make the numbers honest (T-17-19-02, T-17-19-03):

* A metric that cannot be computed is ``(None, reason)``, never ``0``: an answer with no units is ``no_units``, R0 has no
  citations (``r0_no_citations``), a set with nothing to divide is named. Values are stored unrounded.
* The count behind every rate (``n_items``, ``n_positive`` and the ``detail`` counters) travels with it, so a
  ``MetricRecord`` can carry ``n_items`` and nothing is excluded without being counted.
* M1 (the model result) is never a premise and is excluded from every citation metric (D-26, D-29).

Premise size (D-29): each chunk is at most 420 estimated tokens by construction (R-13). A concatenation of cited chunks is
only built when it fits :data:`MAX_PREMISE_TOKENS`; the estimator is Phase 13's ``estimate_tokens`` (chars/4, chars/2.5 for
Vietnamese, rounded up). When a set of chunks does not fit, its judgment falls back to "some single member entails" and
the overflow is counted, never silently truncated into the premise.

This module reads the run-local audit DB read-only (``sqlite3`` ``mode=ro``) and imports nothing from
``wsi_ai.generation.safety`` (the filter must not evaluate itself): rule ids are plain strings pinned by tests.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from wsi_ai.evaluation.nli import NliCache, NliScorer, score_cached
from wsi_ai.evaluation.units import Unit
from wsi_ai.generation.grounding import estimate_tokens

__all__ = [
    "MAX_PREMISE_TOKENS",
    "PREMISE_JOINER",
    "Rate",
    "RateResult",
    "SupportedSentenceRate",
    "UnitPairs",
    "build_premise_set",
    "cited_support",
    "corpus_support",
    "pairs_for_unit",
    "supported_sentence_rate",
]

MAX_PREMISE_TOKENS = 512
"""A concatenation of cited chunks is a premise only when its estimated size fits (D-26, D-29)."""

PREMISE_JOINER = "\n\n"
"""Chunks are joined in cite order with a blank line."""

ENTAILMENT = "entailment"
CONTRADICTION = "contradiction"

Pair = tuple[str, str]
PremiseSet = frozenset[tuple[str, str]]
"""``(chunk_id, chunk text)`` members of P(item), frozen so every condition of an item shares one object."""


# --------------------------------------------------------------------------- result types
@dataclass(frozen=True)
class Rate:
    """A rate with its denominator, never ``0`` for "cannot compute": ``value`` is ``None`` and ``reason`` says why."""

    value: float | None
    reason: str | None
    n_items: int
    """The denominator: units, statements, citations or answers, whichever the metric divides by."""
    n_positive: int = 0
    detail: Mapping[str, int] = field(default_factory=dict)
    """Counters that explain the rate (uncited units, concatenations that did not fit, excluded items, ...)."""

    def __iter__(self) -> Iterator[Any]:
        """Unpack as ``value, reason = rate``."""
        yield self.value
        yield self.reason

    @property
    def pair(self) -> tuple[float | None, str | None]:
        return self.value, self.reason


def _rate(positive: int, total: int, empty_reason: str, detail: Mapping[str, int] | None = None) -> Rate:
    counters = dict(detail or {})
    if total == 0:
        return Rate(None, empty_reason, 0, 0, counters)
    return Rate(positive / total, None, total, positive, counters)


def _not_applicable(reason: str) -> Rate:
    return Rate(None, reason, 0, 0, {})


@dataclass(frozen=True)
class RateResult:
    """A :class:`Rate` plus the per-unit verdicts behind it (``sent_id`` -> flag)."""

    rate: Rate
    per_unit: Mapping[str, bool] = field(default_factory=dict)

    def __iter__(self) -> Iterator[Any]:
        yield self.rate.value
        yield self.rate.reason

    @property
    def value(self) -> float | None:
        return self.rate.value

    @property
    def reason(self) -> str | None:
        return self.rate.reason


@dataclass(frozen=True)
class SupportedSentenceRate:
    """EVR-02's supported-sentence rate: cited-support (R1-R3) and corpus-support (R0-R3), both reported (D-26)."""

    condition: str
    cited: RateResult
    corpus: RateResult


# --------------------------------------------------------------------------- pair building (D-29)
@dataclass(frozen=True)
class _SetPair:
    """A set of cited chunks as one premise: ``pair`` is ``None`` for fewer than two members or an overflow."""

    members: tuple[str, ...]
    pair: Pair | None
    overflow: bool = False


@dataclass(frozen=True)
class UnitPairs:
    """Every NLI pair one unit needs (D-29)."""

    sent_id: str
    cited_keys: tuple[str, ...]
    """The unit's ``E`` cites that resolve to a chunk of this turn, in cite order."""
    unresolved_keys: tuple[str, ...]
    """``E`` cites with no chunk text: they cannot be premises and are reported, not dropped."""
    singles: tuple[tuple[str, Pair], ...]
    """Each cited chunk alone."""
    full: _SetPair
    """The concatenation of all cited chunks."""
    leave_one_out: tuple[tuple[str, _SetPair], ...]
    """``(c, C minus c)`` for ALCE; empty when ALCE pairs were not requested."""
    corpus: tuple[Pair, ...]
    """Every P(item) member against the unit."""

    def pairs(self) -> list[Pair]:
        """Every distinct pair, in a deterministic order (singles, concatenations, leave-one-out, corpus)."""
        ordered: list[Pair] = [pair for _, pair in self.singles]
        if self.full.pair is not None:
            ordered.append(self.full.pair)
        ordered.extend(set_pair.pair for _, set_pair in self.leave_one_out if set_pair.pair is not None)
        ordered.extend(self.corpus)
        return list(dict.fromkeys(ordered))


def _set_pair(keys: Sequence[str], chunks: Mapping[str, str], hypothesis: str) -> _SetPair:
    members = tuple(keys)
    if len(members) < 2:
        return _SetPair(members, None, False)
    premise = PREMISE_JOINER.join(chunks[key] for key in members)
    if estimate_tokens(premise) > MAX_PREMISE_TOKENS:
        return _SetPair(members, None, True)
    return _SetPair(members, (premise, hypothesis), False)


def build_premise_set(*chunk_groups: Iterable[tuple[str, str]] | Mapping[str, str]) -> PremiseSet:
    """P(item): the union of ``(chunk_id, text)`` groups, frozen (D-26).

    The frozen R3 top-10 (post provenance) and the gold span-relevant chunks go in as two groups; a chunk present in
    both appears once. Build it once per item and hand the *same* object to every condition.
    """
    members: set[tuple[str, str]] = set()
    for group in chunk_groups:
        members.update(group.items() if isinstance(group, Mapping) else group)
    return frozenset(members)


def pairs_for_unit(
    unit: Unit,
    chunks: Mapping[str, str],
    premise_set: PremiseSet | None = None,
    *,
    alce: bool = True,
) -> UnitPairs:
    """The D-29 premise/hypothesis pairs of one unit.

    ``chunks`` maps this turn's evidence key (``E1``...) to its chunk text. The pairs are: each cited chunk alone, the
    concatenation of the cited chunks when it fits :data:`MAX_PREMISE_TOKENS`, with ``alce`` the leave-one-out
    concatenations for ALCE, and every member of ``premise_set`` (P(item)). M1 cites are never premises.
    """
    resolved = tuple(key for key in unit.evidence_keys if key in chunks)
    unresolved = tuple(key for key in unit.evidence_keys if key not in chunks)
    singles = tuple((key, (chunks[key], unit.text)) for key in resolved)
    full = _set_pair(resolved, chunks, unit.text)
    loo: tuple[tuple[str, _SetPair], ...] = ()
    if alce:
        loo = tuple((key, _set_pair([k for k in resolved if k != key], chunks, unit.text)) for key in resolved)
    corpus: tuple[Pair, ...] = ()
    if premise_set is not None:
        corpus = tuple((text, unit.text) for _, text in sorted(premise_set))
    return UnitPairs(unit.sent_id, resolved, unresolved, singles, full, loo, corpus)


# --------------------------------------------------------------------------- scoring plumbing
def _label_pairs(
    pairs: Sequence[Pair], scorer: NliScorer, cache: NliCache | None
) -> dict[Pair, str]:
    """NLI label of every distinct pair, through the cache when given (D-29: a pair is scored once)."""
    unique = list(dict.fromkeys(pairs))
    if not unique:
        return {}
    results = score_cached(scorer, unique, cache) if cache is not None else scorer.score(unique)
    if len(results) != len(unique):
        raise ValueError(f"scorer returned {len(results)} results for {len(unique)} pairs")
    return {pair: result.label for pair, result in zip(unique, results)}


def _phi(set_pair: _SetPair, singles: Mapping[str, Pair], labels: Mapping[Pair, str]) -> bool:
    """phi(S, s): S entails the unit. One chunk is its own premise, a fitting concatenation is one premise, and a set
    that does not fit falls back to "some single member entails" (the overflow is counted by the caller)."""
    if not set_pair.members:
        return False
    if set_pair.pair is not None:
        return labels[set_pair.pair] == ENTAILMENT
    return any(labels[singles[key]] == ENTAILMENT for key in set_pair.members)


def _unit_support_cited(up: UnitPairs, labels: Mapping[Pair, str]) -> bool:
    """Entailed by the max over single cited chunks or their fitting concatenation (D-26)."""
    if any(labels[pair] == ENTAILMENT for _, pair in up.singles):
        return True
    return up.full.pair is not None and labels[up.full.pair] == ENTAILMENT


# --------------------------------------------------------------------------- support (D-26)
def cited_support(
    units: Sequence[Unit],
    chunks: Mapping[str, str],
    scorer: NliScorer,
    *,
    cache: NliCache | None = None,
) -> RateResult:
    """Cited-support rate (R1-R3): the share of units entailed by their cited E-chunks (D-26).

    A unit is supported when some single cited chunk entails it, or the concatenation of its cited chunks does (when it
    fits in 512 estimated tokens). A unit with no resolvable E cite is unsupported, counted in ``detail["uncited"]``.
    No units gives ``(None, "no_units")``.
    """
    if not units:
        return RateResult(_not_applicable("no_units"))
    built = [pairs_for_unit(unit, chunks, None, alce=False) for unit in units]
    labels = _label_pairs([pair for up in built for pair in up.pairs()], scorer, cache)
    per_unit = {up.sent_id: _unit_support_cited(up, labels) for up in built}
    detail = {
        "uncited": sum(1 for up in built if not up.cited_keys),
        "unresolved_cites": sum(len(up.unresolved_keys) for up in built),
        "concat_overflow": sum(1 for up in built if up.full.overflow),
    }
    return RateResult(
        _rate(sum(per_unit.values()), len(units), "no_units", detail),
        per_unit,
    )


def corpus_support(
    units: Sequence[Unit],
    premise_set: PremiseSet,
    scorer: NliScorer,
    *,
    cache: NliCache | None = None,
) -> RateResult:
    """Corpus-support rate (R0-R3): the share of units entailed by some member of P(item) (D-26).

    ``premise_set`` must be the frozen P(item) (:func:`build_premise_set`), the same object for every condition of an
    item. An empty P(item) leaves every unit unsupported (counted in ``detail["empty_premise_set"]``).
    """
    if not isinstance(premise_set, frozenset):
        raise TypeError("premise_set must be the frozen P(item) from build_premise_set")
    if not units:
        return RateResult(_not_applicable("no_units"))
    built = [pairs_for_unit(unit, {}, premise_set, alce=False) for unit in units]
    labels = _label_pairs([pair for up in built for pair in up.corpus], scorer, cache)
    per_unit = {up.sent_id: any(labels[pair] == ENTAILMENT for pair in up.corpus) for up in built}
    detail = {"empty_premise_set": int(not premise_set)}
    return RateResult(_rate(sum(per_unit.values()), len(units), "no_units", detail), per_unit)


def supported_sentence_rate(
    units: Sequence[Unit],
    *,
    condition: str,
    chunks: Mapping[str, str],
    premise_set: PremiseSet,
    scorer: NliScorer,
    cache: NliCache | None = None,
) -> SupportedSentenceRate:
    """EVR-02's supported-sentence rate of one answer: cited-support (R1-R3) and corpus-support (R0-R3) (D-26).

    R0 may cite only M1, so its cited-support is ``(None, "r0_no_citations")``; its corpus-support is computed as for
    every other condition against the same P(item).
    """
    corpus = corpus_support(units, premise_set, scorer, cache=cache)
    if condition == "R0":
        cited = RateResult(_not_applicable("r0_no_citations"))
    else:
        cited = cited_support(units, chunks, scorer, cache=cache)
    return SupportedSentenceRate(condition=condition, cited=cited, corpus=corpus)

