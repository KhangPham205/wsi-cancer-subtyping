"""NLI scoring layer for the Phase 17 generation evaluation (D-28, D-29; torch-free).

One protocol, two scorers. :class:`NliScorer` is the seam every NLI consumer calls; :class:`StubNliScorer` drives the
synthetic tests and dry runs, and the pinned mDeBERTa scorer lives in :mod:`wsi_ai.evaluation.nli_mdeberta`, the only
evaluation module that may import transformers or torch (D-06). This module imports neither.

The pair cache (:class:`NliCache`, ``judgments/nli/cache.jsonl``) is keyed by ``(sha256(premise), sha256(hypothesis))``
*and* the scorer identity: a stub judgment is never served to the real scorer, and a changed revision or label order is
a different scorer, so its pairs are scored again (D-29, T-17-16-04).

Synthetic-honesty note: the stub's labels come from a word-overlap rule. They exercise plumbing only and assert nothing
about entailment quality; its identity carries ``stub: True`` so the report refuses it outside dry runs (D-50).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

if TYPE_CHECKING:  # the pass context is only a type here: nli.py stays free of the lease and run plumbing at import time
    from wsi_ai.evaluation.rag_run import PassContext

__all__ = [
    "LABELS",
    "NliCache",
    "NliResult",
    "NliScorer",
    "StubNliScorer",
    "argmax_label",
    "count_truncations",
    "pair_key",
    "run_nli_pass",
    "score_cached",
    "sha256_text",
]

LABELS: tuple[str, str, str] = ("entailment", "neutral", "contradiction")
"""Label order of the pinned model's ``config.id2label`` (D-28): index 0 entailment, 1 neutral, 2 contradiction."""

_WORD = re.compile(r"\w+", re.UNICODE)


@dataclass(frozen=True)
class NliResult:
    """One scored (premise, hypothesis) pair."""

    label: str
    """One of :data:`LABELS`, the argmax of ``probs`` (an exact tie goes to the lowest label index)."""
    probs: tuple[float, float, float]
    """Probabilities in :data:`LABELS` order."""
    truncated: bool = False
    """True when the premise was cut to fit ``max_length`` (``truncation='only_first'``, D-28)."""

    def __post_init__(self) -> None:
        if self.label not in LABELS:
            raise ValueError(f"label must be one of {LABELS}, got {self.label!r}")
        if len(self.probs) != len(LABELS):
            raise ValueError(f"probs needs {len(LABELS)} values, got {len(self.probs)}")


@runtime_checkable
class NliScorer(Protocol):
    """What every NLI scorer offers: batch scoring and a JSON-able identity that keys the cache."""

    def score(self, pairs: Sequence[tuple[str, str]]) -> list[NliResult]:
        """Score ``(premise, hypothesis)`` pairs; the result list is aligned with ``pairs``."""
        ...

    def identity(self) -> dict[str, Any]:
        """Facts that make two scorers interchangeable (id, revision, label order, ...); ``stub: True`` for the stub."""
        ...


def argmax_label(probs: Sequence[float]) -> str:
    """The label with the largest probability; an exact tie resolves to the lowest label index (deterministic)."""
    if len(probs) != len(LABELS):
        raise ValueError(f"probs needs {len(LABELS)} values, got {len(probs)}")
    if any(not math.isfinite(p) for p in probs):
        raise ValueError("probs must be finite")
    best = 0
    for index in range(1, len(probs)):
        if probs[index] > probs[best]:
            best = index
    return LABELS[best]


def count_truncations(token_lengths: Iterable[int], max_length: int) -> int:
    """How many premise-and-hypothesis encodings are longer than ``max_length`` tokens (and so were cut)."""
    if max_length < 1:
        raise ValueError("max_length must be positive")
    return sum(1 for length in token_lengths if length > max_length)


# --------------------------------------------------------------------------- stub
def _words(text: str) -> list[str]:
    return [w.casefold() for w in _WORD.findall(text)]


def _default_rule(premise: str, hypothesis: str) -> str:
    premise_words = set(_words(premise))
    hypothesis_words = _words(hypothesis)
    if not hypothesis_words:
        return "neutral"
    if "not" in hypothesis_words and "not" not in premise_words:
        return "contradiction"
    if all(word in premise_words for word in hypothesis_words):
        return "entailment"
    return "neutral"


class StubNliScorer:
    """Deterministic test double (synthetic only): word-overlap rule, one-hot-ish probabilities.

    Default rule: ``entailment`` when every hypothesis word appears in the premise, ``contradiction`` when the
    hypothesis holds the token ``not`` and the premise does not, else ``neutral`` (an empty hypothesis is neutral).
    A custom ``rule(premise, hypothesis) -> label`` replaces it.
    """

    def __init__(self, rule: Callable[[str, str], str] | None = None) -> None:
        self._rule = rule or _default_rule
        self._rule_name = "default" if rule is None else getattr(rule, "__name__", "custom")
        self.calls: list[tuple[tuple[str, str], ...]] = []
        """Every ``score`` call, so tests can prove what reached the scorer."""

    def score(self, pairs: Sequence[tuple[str, str]]) -> list[NliResult]:
        self.calls.append(tuple((p, h) for p, h in pairs))
        results: list[NliResult] = []
        for premise, hypothesis in pairs:
            label = self._rule(premise, hypothesis)
            if label not in LABELS:
                raise ValueError(f"stub rule returned {label!r}, expected one of {LABELS}")
            probs = tuple(0.9 if name == label else 0.05 for name in LABELS)
            results.append(NliResult(label=label, probs=probs, truncated=False))  # type: ignore[arg-type]
        return results

    def identity(self) -> dict[str, Any]:
        return {"evaluator_id": "stub_nli", "stub": True, "rule": self._rule_name}


# --------------------------------------------------------------------------- cache
def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def pair_key(premise: str, hypothesis: str) -> tuple[str, str]:
    """``(sha256(premise), sha256(hypothesis))``, the D-29 pair identity."""
    return sha256_text(premise), sha256_text(hypothesis)


def _identity_key(identity: dict[str, Any]) -> str:
    return json.dumps(identity, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


class NliCache:
    """Append-only JSONL cache of NLI judgments (``judgments/nli/cache.jsonl``).

    Rows carry the pair hashes, the scorer identity and the judgment. Existing rows are indexed when the cache opens; a
    crash that left a partial last line is tolerated (the line is ignored), damage anywhere else raises ``ValueError``.
    Every append is flushed and fsync'd, so a resumed run never re-scores a pair it already paid for.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._index: dict[tuple[str, str, str], NliResult] = {}
        self._load()

    def __len__(self) -> int:
        return len(self._index)

    def _load(self) -> None:
        if not self.path.exists():
            return
        lines = self.path.read_text(encoding="utf-8").splitlines()
        for number, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                key = (row["premise_sha256"], row["hypothesis_sha256"], _identity_key(row["identity"]))
                probs = tuple(float(p) for p in row["probs"])
                self._index[key] = NliResult(label=row["label"], probs=probs, truncated=bool(row["truncated"]))  # type: ignore[arg-type]
            except (ValueError, KeyError, TypeError) as exc:
                if number == len(lines):
                    break
                raise ValueError(f"NLI cache row {number} is damaged: {type(exc).__name__}") from exc

    def get(self, premise: str, hypothesis: str, identity: dict[str, Any]) -> NliResult | None:
        """The cached judgment of this pair by a scorer with exactly this identity, or ``None``."""
        p_sha, h_sha = pair_key(premise, hypothesis)
        return self._index.get((p_sha, h_sha, _identity_key(identity)))

    def put_many(self, items: Sequence[tuple[tuple[str, str], NliResult]], identity: dict[str, Any]) -> None:
        """Append ``((premise, hypothesis), result)`` rows (one fsync for the batch)."""
        if not items:
            return
        id_key = _identity_key(identity)
        rows: list[str] = []
        for (premise, hypothesis), result in items:
            p_sha, h_sha = pair_key(premise, hypothesis)
            self._index[(p_sha, h_sha, id_key)] = result
            rows.append(
                json.dumps(
                    {
                        "premise_sha256": p_sha,
                        "hypothesis_sha256": h_sha,
                        "identity": identity,
                        "label": result.label,
                        "probs": list(result.probs),
                        "truncated": result.truncated,
                    },
                    sort_keys=True,
                    ensure_ascii=False,
                )
            )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write("\n".join(rows) + "\n")
            handle.flush()
            os.fsync(handle.fileno())


def score_cached(scorer: NliScorer, pairs: Sequence[tuple[str, str]], cache: NliCache) -> list[NliResult]:
    """Judgments aligned with ``pairs``; only pairs absent from ``cache`` (for this scorer) reach ``scorer.score``.

    Duplicate pairs inside ``pairs`` are scored once. When everything is cached the scorer is not called at all.
    """
    identity = scorer.identity()
    missing: list[tuple[str, str]] = []
    queued: set[tuple[str, str]] = set()
    for premise, hypothesis in pairs:
        if (premise, hypothesis) in queued or cache.get(premise, hypothesis, identity) is not None:
            continue
        queued.add((premise, hypothesis))
        missing.append((premise, hypothesis))
    if missing:
        scored = scorer.score(missing)
        if len(scored) != len(missing):
            raise ValueError(f"scorer returned {len(scored)} results for {len(missing)} pairs")
        cache.put_many(list(zip(missing, scored)), identity)
    results: list[NliResult] = []
    for premise, hypothesis in pairs:
        hit = cache.get(premise, hypothesis, identity)
        if hit is None:  # pragma: no cover - put_many always indexes what it writes
            raise RuntimeError("an NLI pair is missing from the cache after scoring")
        results.append(hit)
    return results


def run_nli_pass(
    scorer: NliScorer,
    item_pairs: Iterable[Sequence[tuple[str, str]]],
    *,
    cache: NliCache,
    pass_ctx: PassContext,
) -> list[list[NliResult]]:
    """Score every item's pairs through the cache, yielding to app jobs after each item (D-32).

    *item_pairs* holds one pair list per item (the pairs of one answer); the result holds one judgment list per item, aligned
    with it. ``pass_ctx.boundary(i, n)`` runs after item *i* of *n*, so a higher-priority app job takes the lease between
    items, never in the middle of one (Phase 14's ``PriorityYielder``). Cached pairs never reach the scorer (D-29).
    """
    items = [list(pairs) for pairs in item_pairs]
    total = len(items)
    results: list[list[NliResult]] = []
    for index, pairs in enumerate(items, start=1):
        results.append(score_cached(scorer, pairs, cache))
        pass_ctx.boundary(index, total)
    return results
