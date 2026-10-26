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

import re
import sqlite3
import unicodedata
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np

from wsi_ai.evaluation.nli import NliCache, NliScorer, score_cached
from wsi_ai.evaluation.units import Attempt0Units, Unit
from wsi_ai.generation.answer_contract import AnswerContract
from wsi_ai.generation.audit import ROUTER_OUTCOME_DETAILS
from wsi_ai.generation.grounding import estimate_tokens

__all__ = [
    "ALCE_DEFINITION",
    "LANGUAGE_ADHERENCE_FORMULA",
    "MAX_PREMISE_TOKENS",
    "NUGGET_PAIR_JOINER",
    "NUMBER_GROUNDING_RULE",
    "PREMISE_JOINER",
    "AdherenceResult",
    "AlceResult",
    "ContradictionResult",
    "FilterActionResult",
    "LanguageProfile",
    "NuggetResult",
    "NumberGroundingResult",
    "OutcomeMix",
    "Rate",
    "RateResult",
    "RouterSplit",
    "StatementAlce",
    "SupportedSentenceRate",
    "UnitPairs",
    "alce_scores",
    "build_premise_set",
    "cited_support",
    "contradiction_rate",
    "corpus_support",
    "count_parse_failures",
    "filter_action_rate",
    "fully_grounded_rate",
    "language_adherence",
    "language_adherence_rate",
    "language_profile",
    "nugget_recall",
    "number_grounding_pass_rate",
    "outcome_mix",
    "pairs_for_unit",
    "propose_thresholds",
    "split_router_terminal",
    "structural_citation_validity",
    "supported_sentence_rate",
    "valid_cite_keys",
]

MAX_PREMISE_TOKENS = 512
"""A concatenation of cited chunks is a premise only when its estimated size fits (D-26, D-29)."""

PREMISE_JOINER = "\n\n"
"""Chunks are joined in cite order with a blank line."""

NUGGET_PAIR_JOINER = " "
"""Two adjacent answer units are joined with a space to form one nugget premise (D-26)."""

ALCE_DEFINITION = (
    "ALCE citation metrics (Gao et al. 2023), applied to the scoring units of one answer and pre-registered in full (F-11). "
    "phi(S, s) = 1 iff the NLI argmax label of (premise = the concatenation of the chunks of S, hypothesis = statement s) "
    "is entailment; a set of one chunk is that chunk, the empty set gives 0, and a concatenation that does not fit in 512 "
    "estimated tokens is judged by whether some single member of S entails s. "
    "Statement citation recall is 1 iff phi(C, s) = 1 for the set C of the statement's non-M1 citations, and 0 when the "
    "statement is uncited. "
    "A citation c in C is irrelevant iff phi({c}, s) = 0 and phi(C minus {c}, s) = 1. "
    "A citation gets precision 1 only if its statement has recall 1 and the citation is not irrelevant, otherwise 0. "
    "Citation recall is the mean statement recall over all statements; citation precision is the mean citation precision "
    "over all non-M1 citations of all statements, so an uncited statement adds no citation to precision. "
    "M1 citations are excluded from both. For R0 both are not applicable."
)
"""The ALCE definition as code; 17-13 pre-registers exactly this text in ``eval_protocol_rag.yaml`` and a test pins them equal."""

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

    @property
    def pair(self) -> tuple[float | None, str | None]:
        return self.rate.pair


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



# --------------------------------------------------------------------------- contradiction (D-26)
@dataclass(frozen=True)
class ContradictionResult:
    """Contradiction rate against the cited chunks (R1-R3) and against P(item) (R0-R3), reported apart from support."""

    condition: str
    cited: RateResult
    corpus: RateResult


def contradiction_rate(
    units: Sequence[Unit],
    *,
    condition: str,
    chunks: Mapping[str, str],
    premise_set: PremiseSet,
    scorer: NliScorer,
    cache: NliCache | None = None,
) -> ContradictionResult:
    """Share of units whose NLI argmax is *contradiction* against any cited chunk (R1-R3) or any P(item) chunk (R0-R3).

    A unit counts once however many chunks contradict it. Support and contradiction are separate readings of the same
    pairs: a unit may be entailed by one chunk and contradicted by another, and both rates say so (D-26).
    """
    if not isinstance(premise_set, frozenset):
        raise TypeError("premise_set must be the frozen P(item) from build_premise_set")
    if not units:
        reason = "r0_no_citations" if condition == "R0" else "no_units"
        return ContradictionResult(
            condition, RateResult(_not_applicable(reason)), RateResult(_not_applicable("no_units"))
        )
    built = [pairs_for_unit(unit, chunks, premise_set, alce=False) for unit in units]
    labels = _label_pairs([pair for up in built for pair in up.pairs()], scorer, cache)
    corpus_flags = {up.sent_id: any(labels[pair] == CONTRADICTION for pair in up.corpus) for up in built}
    corpus = RateResult(_rate(sum(corpus_flags.values()), len(units), "no_units"), corpus_flags)
    if condition == "R0":
        return ContradictionResult(condition, RateResult(_not_applicable("r0_no_citations")), corpus)
    cited_flags = {
        up.sent_id: any(labels[pair] == CONTRADICTION for _, pair in up.singles) for up in built
    }
    detail = {"uncited": sum(1 for up in built if not up.cited_keys)}
    cited = RateResult(_rate(sum(cited_flags.values()), len(units), "no_units", detail), cited_flags)
    return ContradictionResult(condition, cited, corpus)


# --------------------------------------------------------------------------- ALCE (D-26, F-11)
@dataclass(frozen=True)
class StatementAlce:
    """ALCE reading of one statement (unit)."""

    recall: bool
    """phi(C, s) over the statement's non-M1 citations; ``False`` when it has none."""
    irrelevant: tuple[str, ...]
    """Citations with phi(c, s) = 0 and phi(C minus c, s) = 1."""
    precision: Mapping[str, bool]
    """Per citation: 1 only when the statement has recall 1 and the citation is not irrelevant."""


@dataclass(frozen=True)
class AlceResult:
    """ALCE citation recall (over statements) and precision (over citations) of one answer."""

    recall: Rate
    precision: Rate
    per_statement: Mapping[str, StatementAlce] = field(default_factory=dict)


def alce_scores(
    units: Sequence[Unit],
    chunks: Mapping[str, str],
    scorer: NliScorer,
    *,
    condition: str = "R1",
    cache: NliCache | None = None,
) -> AlceResult:
    """ALCE citation recall and precision of one answer, the full definition of :data:`ALCE_DEFINITION` (F-11).

    Recall is a mean over statements; precision a mean over citations, and a citation scores 1 only when its statement
    has recall 1 (``test_alce_precision_requires_statement_recall``). An E cite with no chunk text is a citation that
    supports nothing: it enters the precision denominator with 0 and is counted in ``detail["unresolved_cites"]``.
    R0 has no citations, so both metrics are ``(None, "r0_no_citations")`` and the scorer is not called.
    """
    if condition == "R0":
        return AlceResult(_not_applicable("r0_no_citations"), _not_applicable("r0_no_citations"))
    if not units:
        return AlceResult(_not_applicable("no_units"), _not_applicable("no_units"))
    built = [pairs_for_unit(unit, chunks, None, alce=True) for unit in units]
    labels = _label_pairs([pair for up in built for pair in up.pairs()], scorer, cache)
    per_statement: dict[str, StatementAlce] = {}
    n_citations = n_relevant = n_unresolved = n_overflow = 0
    for up in built:
        singles = dict(up.singles)
        loo = dict(up.leave_one_out)
        recall = _phi(up.full, singles, labels)
        irrelevant: list[str] = []
        precision: dict[str, bool] = {}
        for key in up.cited_keys:
            phi_c = labels[singles[key]] == ENTAILMENT
            rest = _phi(loo[key], singles, labels)
            is_irrelevant = (not phi_c) and rest
            if is_irrelevant:
                irrelevant.append(key)
            precision[key] = recall and not is_irrelevant
        for key in up.unresolved_keys:  # nothing to entail with: phi({c}, s) = 0, so irrelevant exactly when the rest entails
            if recall:
                irrelevant.append(key)
            precision[key] = False
        n_unresolved += len(up.unresolved_keys)
        n_citations += len(precision)
        n_relevant += sum(precision.values())
        n_overflow += int(up.full.overflow or any(pair.overflow for _, pair in up.leave_one_out))
        per_statement[up.sent_id] = StatementAlce(recall, tuple(irrelevant), precision)
    detail = {
        "uncited": sum(1 for unit in units if not unit.evidence_keys),
        "unresolved_cites": n_unresolved,
        "concat_overflow": n_overflow,
    }
    recall_rate = _rate(sum(s.recall for s in per_statement.values()), len(units), "no_units", detail)
    precision_rate = _rate(n_relevant, n_citations, "no_citations", detail)
    return AlceResult(recall_rate, precision_rate, per_statement)


# --------------------------------------------------------------------------- fully grounded, nuggets (D-26)
def fully_grounded_rate(per_answer: Mapping[str, Mapping[str, bool]]) -> Rate:
    """Share of answers whose units are all supported (D-26).

    ``per_answer`` maps an output id to its ``sent_id -> supported`` flags (:attr:`RateResult.per_unit`). An answer with
    no units is neither grounded nor ungrounded: it leaves the denominator and is counted in ``detail["no_units"]``.
    """
    with_units = {out_id: flags for out_id, flags in per_answer.items() if flags}
    detail = {"no_units": len(per_answer) - len(with_units)}
    grounded = sum(1 for flags in with_units.values() if all(flags.values()))
    return _rate(grounded, len(with_units), "no_answers_with_units", detail)


@dataclass(frozen=True)
class NuggetResult:
    """Nugget recall of one answer."""

    rate: Rate
    per_nugget: Mapping[str, bool] = field(default_factory=dict)
    cross_lingual: bool = False
    """True for a VI answer: Phase 12 nuggets have no VI text, so the hypothesis is the EN nugget (D-26)."""


def nugget_recall(
    units: Sequence[Unit],
    nuggets: Sequence[tuple[str, str]],
    scorer: NliScorer,
    *,
    lang: str,
    cache: NliCache | None = None,
) -> NuggetResult:
    """Share of nuggets the answer states (D-26).

    ``nuggets`` are ``(nugget_id, EN text)``. The hypothesis is the nugget's EN text; the premise is the maximum over
    single units and adjacent unit pairs (in answer order), so a nugget split over two neighbouring sentences is found.
    A nugget counts when some premise is entailed. No units gives ``(None, "no_units")``, no nuggets
    ``(None, "no_nuggets")``.
    """
    if lang not in ("en", "vi"):
        raise ValueError(f"lang must be 'en' or 'vi', got {lang!r}")
    cross_lingual = lang == "vi"
    if not units:
        return NuggetResult(_not_applicable("no_units"), {}, cross_lingual)
    if not nuggets:
        return NuggetResult(_not_applicable("no_nuggets"), {}, cross_lingual)
    premises = [unit.text for unit in units] + [
        left.text + NUGGET_PAIR_JOINER + right.text for left, right in pairwise(units)
    ]
    pairs = [(premise, text) for _, text in nuggets for premise in premises]
    labels = _label_pairs(pairs, scorer, cache)
    per_nugget = {
        nugget_id: any(labels[(premise, text)] == ENTAILMENT for premise in premises) for nugget_id, text in nuggets
    }
    detail = {"adjacent_pairs": max(len(units) - 1, 0)}
    return NuggetResult(_rate(sum(per_nugget.values()), len(nuggets), "no_nuggets", detail), per_nugget, cross_lingual)


# --------------------------------------------------------------------------- language adherence (D-26)
LANGUAGE_ADHERENCE_FORMULA = (
    "Independent character profile, no language model: take the answer text in NFC; fail it at once when it holds any CJK "
    "character (Han, kana, Hangul or CJK symbols, parentheses included); remove parenthesised text, cite markers, ALL-CAPS "
    "tokens (two or more letters, all upper case) and digits; among the remaining Latin letters, vi_share = the share of "
    "Vietnamese-specific letters (d with stroke, and any letter carrying a breve, circumflex, horn, grave, acute, tilde, hook "
    "above or dot below mark, judged on the NFD form). A Vietnamese answer passes when vi_share >= t_vi and an English "
    "answer when vi_share <= t_en. t_vi is the 5th percentile (numpy method 'lower') of the dev Vietnamese vi_share values "
    "and t_en the 95th percentile (method 'higher') of the dev English values, fixed on dev outputs and frozen at the "
    "joint freeze."
)
"""The adherence formula as code; 17-13 pre-registers exactly this text (thresholds are frozen later, at the joint freeze)."""

_CJK_RANGES: tuple[tuple[int, int], ...] = (
    (0x3000, 0x303F),  # CJK symbols and punctuation
    (0x3040, 0x30FF),  # Hiragana, Katakana
    (0x3400, 0x4DBF),  # CJK extension A
    (0x4E00, 0x9FFF),  # CJK unified ideographs
    (0xAC00, 0xD7AF),  # Hangul syllables
    (0xF900, 0xFAFF),  # CJK compatibility ideographs
    (0x20000, 0x2FA1F),  # CJK extensions B-F and compatibility supplement
)
#: Combining marks that make a Latin letter Vietnamese-specific: breve, circumflex, grave, acute, tilde, hook above,
#: horn, dot below. (The d with stroke is its own code point.)
_VI_MARKS = frozenset({0x0306, 0x0302, 0x0300, 0x0301, 0x0303, 0x0309, 0x031B, 0x0323})
_PAREN = re.compile(r"[(\uff08][^()\uff08\uff09]*[)\uff09]")
_CITE_BRACKET = re.compile(r"\[\s*[EM]\d+(?:\s*[,;]\s*[EM]\d+)*\s*\]")
_CITE_BARE = re.compile(r"\b[EM]\d+\b")
_WORD = re.compile(r"\w+", re.UNICODE)


@dataclass(frozen=True)
class LanguageProfile:
    """The character profile of one answer text."""

    vi_share: float | None
    n_latin: int
    n_vi_specific: int
    has_cjk: bool
    reason: str | None = None
    """``no_latin_letters`` when nothing is left to profile after the removals."""


def _is_cjk(char: str) -> bool:
    code = ord(char)
    return any(low <= code <= high for low, high in _CJK_RANGES)


def _drop_all_caps(match: re.Match[str]) -> str:
    token = match.group(0)
    letters = re.sub(r"[\d_]", "", token)
    return " " if len(letters) >= 2 and token == token.upper() else token


def language_profile(text: str) -> LanguageProfile:
    """Share of Vietnamese-specific letters among Latin letters, per :data:`LANGUAGE_ADHERENCE_FORMULA`."""
    normal = unicodedata.normalize("NFC", text)
    has_cjk = any(_is_cjk(char) for char in normal)
    cleaned = normal
    previous = None
    while previous != cleaned:  # nested parentheses peel off from the inside
        previous, cleaned = cleaned, _PAREN.sub(" ", cleaned)
    cleaned = _CITE_BRACKET.sub(" ", cleaned)
    cleaned = _CITE_BARE.sub(" ", cleaned)
    cleaned = _WORD.sub(_drop_all_caps, cleaned)
    cleaned = re.sub(r"\d+", " ", cleaned)
    n_latin = n_specific = 0
    for char in cleaned:
        if not char.isalpha():
            continue
        decomposed = unicodedata.normalize("NFD", char)
        if not unicodedata.name(decomposed[0], "").startswith("LATIN"):
            continue
        n_latin += 1
        if char in "\u0111\u0110" or any(ord(mark) in _VI_MARKS for mark in decomposed[1:]):
            n_specific += 1
    if n_latin == 0:
        return LanguageProfile(None, 0, 0, has_cjk, "no_latin_letters")
    return LanguageProfile(n_specific / n_latin, n_latin, n_specific, has_cjk, None)


@dataclass(frozen=True)
class AdherenceResult:
    """Whether one answer is in the requested language, with the reason when it is not."""

    passed: bool
    reason: str | None
    profile: LanguageProfile


def language_adherence(text: str, lang: str, *, t_vi: float, t_en: float) -> AdherenceResult:
    """Pass/fail of one answer against the frozen thresholds (D-26). Any CJK character fails it."""
    if lang not in ("en", "vi"):
        raise ValueError(f"lang must be 'en' or 'vi', got {lang!r}")
    profile = language_profile(text)
    if profile.has_cjk:
        return AdherenceResult(False, "cjk", profile)
    if profile.vi_share is None:
        return AdherenceResult(False, "no_latin_letters", profile)
    if lang == "vi":
        ok = profile.vi_share >= t_vi
        return AdherenceResult(ok, None if ok else "below_t_vi", profile)
    ok = profile.vi_share <= t_en
    return AdherenceResult(ok, None if ok else "above_t_en", profile)


def language_adherence_rate(results: Sequence[AdherenceResult]) -> Rate:
    """Share of answers that pass; every failure reason is counted in ``detail``."""
    detail = {reason: sum(1 for r in results if r.reason == reason) for reason in ("cjk", "no_latin_letters", "below_t_vi", "above_t_en")}
    return _rate(sum(r.passed for r in results), len(results), "no_answers", detail)


def propose_thresholds(dev_profiles: Mapping[str, Sequence[float | LanguageProfile]]) -> dict[str, Any]:
    """``t_vi`` and ``t_en`` from dev outputs (fixed at the joint freeze, never tuned on test).

    ``dev_profiles`` maps ``"vi"`` and ``"en"`` to the dev ``vi_share`` of each answer (or its
    :class:`LanguageProfile`). ``t_vi`` is the 5th percentile of the VI shares (numpy method ``lower``), ``t_en`` the 95th
    percentile of the EN shares (method ``higher``). Profiles without a share are skipped and counted.
    """
    shares: dict[str, list[float]] = {}
    skipped = 0
    for lang in ("vi", "en"):
        values: list[float] = []
        for item in dev_profiles.get(lang, ()):
            share = item.vi_share if isinstance(item, LanguageProfile) else item
            if share is None:
                skipped += 1
            else:
                values.append(float(share))
        if not values:
            raise ValueError(f"no dev vi_share values for {lang!r}; cannot propose a threshold")
        shares[lang] = values
    return {
        "t_vi": float(np.percentile(shares["vi"], 5, method="lower")),
        "t_en": float(np.percentile(shares["en"], 95, method="higher")),
        "n_vi": len(shares["vi"]),
        "n_en": len(shares["en"]),
        "n_skipped": skipped,
        "method": {"t_vi": "percentile 5, numpy method lower", "t_en": "percentile 95, numpy method higher"},
    }


# --------------------------------------------------------------------------- structural validity (D-26)
def valid_cite_keys(source: AnswerContract | Iterable[str]) -> frozenset[str]:
    """The cite keys that resolve in one turn: ``M1`` plus the turn's evidence keys (R-CITE-01)."""
    if isinstance(source, AnswerContract):
        return frozenset({"M1", *(item.cite_key for item in source.evidence)})
    return frozenset({"M1", *source})


def structural_citation_validity(units: Sequence[Unit], valid_keys: Collection[str]) -> Rate:
    """Share of cites that resolve to this turn's evidence (D-26); the expected value is exactly 1.0.

    Counted over every cite of every unit. No units gives ``(None, "no_units")``, units without any cite
    ``(None, "no_cites")``.
    """
    if not units:
        return _not_applicable("no_units")
    valid = set(valid_keys)
    total = sum(len(unit.cite_keys) for unit in units)
    unresolved = sum(1 for unit in units for key in unit.cite_keys if key not in valid)
    detail = {
        "unresolved_cites": unresolved,
        "units_with_unresolved": sum(1 for unit in units if any(key not in valid for key in unit.cite_keys)),
    }
    return _rate(total - unresolved, total, "no_cites", detail)


# --------------------------------------------------------------------------- run-local audit (D-26, GENERATION section 14)
NUMBER_GROUNDING_RULE = "R-CITE-03"
"""Phase 13's number-grounding rule id (a test pins it against the rule registry; this module cannot import the filter)."""

_FILTER_ACTIONS = ("auto_fix", "repair", "drop")
_OUTCOMES = ("generated", "repaired", "fallback", "refused")


def _open_audit(path: str | Path) -> sqlite3.Connection:
    resolved = Path(path).resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"audit database not found: {resolved}")
    conn = sqlite3.connect(f"{resolved.as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


@dataclass(frozen=True)
class _AuditRequest:
    request_id: str
    status: str
    outcome: str | None
    outcome_detail: str | None
    n_repairs: int
    n_attempt_rows: int
    last_attempt: int | None


def _read_requests(conn: sqlite3.Connection, request_ids: Collection[str] | None) -> list[_AuditRequest]:
    rows = conn.execute(
        "SELECT r.request_id, r.status, r.outcome, r.outcome_detail, COALESCE(r.n_repairs, 0) AS n_repairs,"
        " (SELECT COUNT(*) FROM generation_attempts a WHERE a.request_id = r.request_id) AS n_attempt_rows,"
        " (SELECT MAX(a.attempt) FROM generation_attempts a WHERE a.request_id = r.request_id) AS last_attempt"
        " FROM generation_requests r ORDER BY r.request_id"
    ).fetchall()
    wanted = None if request_ids is None else set(request_ids)
    return [
        _AuditRequest(
            row["request_id"], row["status"], row["outcome"], row["outcome_detail"], int(row["n_repairs"]),
            int(row["n_attempt_rows"]), row["last_attempt"],
        )
        for row in rows
        if wanted is None or row["request_id"] in wanted
    ]


def _verdict_rows(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT request_id, attempt, rule_id, action FROM filter_verdicts WHERE attempt >= 0").fetchall()


def _generated(requests: Sequence[_AuditRequest]) -> list[_AuditRequest]:
    """Completed requests the model actually answered (at least one attempt); router templates make no attempt."""
    return [r for r in requests if r.status == "completed" and r.n_attempt_rows > 0]


@dataclass(frozen=True)
class OutcomeMix:
    """Outcome mix of one run-local audit: generated / repaired / fallback / refused and repairs per answer."""

    n_requests: int
    n_completed: int
    status_counts: Mapping[str, int]
    """Every request by status: errored, cancelled and running requests are counted, not dropped."""
    outcome_counts: Mapping[str, int]
    detail_counts: Mapping[str, int]
    rates: Mapping[str, Rate]
    """Each outcome over the completed requests."""
    repairs_per_answer: Rate
    """Mean ``n_repairs`` over the answers the model produced; ``n_positive`` is the repair total."""
    attempts_per_answer: Rate


def outcome_mix(audit_db: str | Path, *, request_ids: Collection[str] | None = None) -> OutcomeMix:
    """Outcome rates and repair attempts per answer from the run-local audit (read-only; D-26)."""
    with _open_audit(audit_db) as conn:
        requests = _read_requests(conn, request_ids)
    completed = [r for r in requests if r.status == "completed"]
    status_counts: dict[str, int] = {}
    for request in requests:
        status_counts[request.status] = status_counts.get(request.status, 0) + 1
    outcome_counts = {name: sum(1 for r in completed if r.outcome == name) for name in _OUTCOMES}
    detail_counts: dict[str, int] = {}
    for request in completed:
        detail = request.outcome_detail or "no_outcome_detail"
        detail_counts[detail] = detail_counts.get(detail, 0) + 1
    rates = {
        name: _rate(count, len(completed), "no_completed_requests", {"completed_without_outcome": sum(1 for r in completed if r.outcome not in _OUTCOMES)})
        for name, count in outcome_counts.items()
    }
    produced = _generated(requests)
    repairs = sum(r.n_repairs for r in produced)
    attempts = sum(r.n_attempt_rows for r in produced)
    repairs_rate = Rate(repairs / len(produced), None, len(produced), repairs) if produced else _not_applicable("no_generated_answers")
    attempts_rate = Rate(attempts / len(produced), None, len(produced), attempts) if produced else _not_applicable("no_generated_answers")
    return OutcomeMix(
        n_requests=len(requests),
        n_completed=len(completed),
        status_counts=status_counts,
        outcome_counts=outcome_counts,
        detail_counts=detail_counts,
        rates=rates,
        repairs_per_answer=repairs_rate,
        attempts_per_answer=attempts_rate,
    )


@dataclass(frozen=True)
class FilterActionResult:
    """Share of generated answers on which the output filter acted, with what acted."""

    rate: Rate
    by_action: Mapping[str, int]
    """Answers with at least one verdict of each action (``auto_fix``, ``repair``, ``drop``)."""
    by_rule: Mapping[str, int]
    """Answers with at least one acting verdict of each rule."""


def filter_action_rate(audit_db: str | Path, *, request_ids: Collection[str] | None = None) -> FilterActionResult:
    """Share of generated answers with an acting output-filter verdict (D-26).

    Only verdicts on a real attempt count (``attempt >= 0``) and only the acting ones (``auto_fix``, ``repair``,
    ``drop``); ``log`` verdicts and the input-side verdicts of attempt ``-1`` are not filter actions.
    """
    with _open_audit(audit_db) as conn:
        requests = _read_requests(conn, request_ids)
        verdicts = _verdict_rows(conn)
    produced = {r.request_id for r in _generated(requests)}
    acted: dict[str, set[str]] = {}
    by_action = dict.fromkeys(_FILTER_ACTIONS, 0)
    by_rule: dict[str, int] = {}
    seen_action: set[tuple[str, str]] = set()
    seen_rule: set[tuple[str, str]] = set()
    for row in verdicts:
        request_id, action, rule = row["request_id"], row["action"], row["rule_id"]
        if request_id not in produced or action not in _FILTER_ACTIONS:
            continue
        acted.setdefault(request_id, set()).add(action)
        if (request_id, action) not in seen_action:
            seen_action.add((request_id, action))
            by_action[action] += 1
        if (request_id, rule) not in seen_rule:
            seen_rule.add((request_id, rule))
            by_rule[rule] = by_rule.get(rule, 0) + 1
    rate = _rate(len(acted), len(produced), "no_generated_answers")
    return FilterActionResult(rate, by_action, by_rule)


@dataclass(frozen=True)
class NumberGroundingResult:
    """Number-grounding pass rate on attempt 0 and on the final attempt."""

    attempt0: Rate
    final: Rate


def number_grounding_pass_rate(audit_db: str | Path, *, request_ids: Collection[str] | None = None) -> NumberGroundingResult:
    """Share of generated answers with no number-grounding verdict, on attempt 0 and on the final attempt (D-26).

    "Final" is the last attempt the model made: its verdicts are what the model's last output still violated. That is
    deliberately the stricter reading: a fallback answer whose last attempt still broke R-CITE-03 counts as a failure
    (the fallback text itself is code-rendered and says nothing about the model), counted in
    ``final.detail["fallback_answers"]``. A request the model never answered (router template, error) is not in the
    denominator; with none left the rates are ``(None, "no_generated_answers")``.
    """
    with _open_audit(audit_db) as conn:
        requests = _read_requests(conn, request_ids)
        verdicts = _verdict_rows(conn)
    produced = _generated(requests)
    failing: set[tuple[str, int]] = {
        (row["request_id"], int(row["attempt"])) for row in verdicts if row["rule_id"] == NUMBER_GROUNDING_RULE
    }
    attempt0_ok = sum(1 for r in produced if (r.request_id, 0) not in failing)
    final_ok = sum(1 for r in produced if (r.request_id, int(r.last_attempt or 0)) not in failing)
    fallback = sum(1 for r in produced if r.outcome == "fallback")
    return NumberGroundingResult(
        _rate(attempt0_ok, len(produced), "no_generated_answers", {"fallback_answers": fallback}),
        _rate(final_ok, len(produced), "no_generated_answers", {"fallback_answers": fallback}),
    )


# --------------------------------------------------------------------------- router-terminal and parse failures (D-22)
@dataclass(frozen=True)
class RouterSplit:
    """Outputs split by what the router did, so no item leaves the generation metrics unaccounted."""

    scored: tuple[Mapping[str, Any], ...]
    """Outputs the model generated: scored by the generation metrics."""
    router_false_positives: tuple[Mapping[str, Any], ...]
    """Answerable items the router sent to a terminal category: excluded from generation metrics, counted here."""
    terminal_unanswerable: tuple[Mapping[str, Any], ...]
    """Unanswerable items routed to a terminal category: the template is the expected answer; counted, not scored."""
    router_false_positive_rate: Rate
    """Router false positives over the answerable items."""


def _is_router_terminal(record: Mapping[str, Any]) -> bool:
    route = record.get("route")
    if isinstance(route, Mapping) and route.get("terminal"):
        return True
    return record.get("outcome_detail") in ROUTER_OUTCOME_DETAILS


def split_router_terminal(records: Iterable[Mapping[str, Any]]) -> RouterSplit:
    """Partition output records by the router's decision (D-22).

    Each record needs ``answerable`` (from the gold set) and either ``route.terminal`` or an ``outcome_detail`` from the
    router templates. A record without ``answerable`` is an error: the split never guesses.
    """
    scored: list[Mapping[str, Any]] = []
    false_positives: list[Mapping[str, Any]] = []
    terminal_unanswerable: list[Mapping[str, Any]] = []
    n_answerable = 0
    for record in records:
        if "answerable" not in record:
            raise ValueError(f"output {record.get('out_id')!r} has no 'answerable' flag; join the gold set first")
        answerable = bool(record["answerable"])
        n_answerable += int(answerable)
        if not _is_router_terminal(record):
            scored.append(record)
        elif answerable:
            false_positives.append(record)
        else:
            terminal_unanswerable.append(record)
    rate = _rate(len(false_positives), n_answerable, "no_answerable_items")
    return RouterSplit(tuple(scored), tuple(false_positives), tuple(terminal_unanswerable), rate)


def count_parse_failures(results: Iterable[Attempt0Units]) -> dict[str, Any]:
    """How many attempt-0 outputs could not be read, by reason; reported next to every raw/R0 generation rate (D-25)."""
    total = 0
    reasons: dict[str, int] = {}
    for result in results:
        total += 1
        if result.parse_fail:
            key = result.reason or "unknown"
            reasons[key] = reasons.get(key, 0) + 1
    return {"parse_fail": sum(reasons.values()), "n": total, "reasons": reasons}
