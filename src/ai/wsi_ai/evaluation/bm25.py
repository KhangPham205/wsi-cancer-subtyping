"""B0 lexical baseline: Okapi BM25 over normalised word tokens (Phase 17, D-17). No new dependency.

Text is normalised with ``wsi_ai.text.normalize.fold`` (NFC, invisible-character and hyphen cleaning,
casefold, canonical Vietnamese tones) and split into word tokens (``\\w+``). The score of a document for
a query is the sum, over the distinct query terms, of

    idf(t) * tf * (k1 + 1) / (tf + k1 * (1 - b + b * dl / avgdl)),   idf(t) = ln((N - n_t + 0.5) / (n_t + 0.5) + 1)

with k1 = 1.2 and b = 0.75. Only documents with a positive score are returned, ordered by score
descending and then ``chunk_id`` ascending, so the order is deterministic.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Mapping

from wsi_ai.text.normalize import fold

__all__ = ["BM25Index", "tokenize"]

K1 = 1.2
B = 0.75

_WORD = re.compile(r"\w+", re.UNICODE)


def tokenize(text: str) -> list[str]:
    """Word tokens of ``fold(text)``."""
    return _WORD.findall(fold(text))


class BM25Index:
    """In-memory Okapi BM25 index over ``{chunk_id: text}``."""

    def __init__(self, docs: Mapping[str, str], *, k1: float = K1, b: float = B) -> None:
        self.k1 = float(k1)
        self.b = float(b)
        self._tf: dict[str, Counter[str]] = {}
        self._length: dict[str, int] = {}
        document_frequency: Counter[str] = Counter()
        for chunk_id, text in docs.items():
            tokens = tokenize(text)
            counts = Counter(tokens)
            self._tf[chunk_id] = counts
            self._length[chunk_id] = len(tokens)
            document_frequency.update(counts.keys())
        self._n_docs = len(self._tf)
        self._avgdl = sum(self._length.values()) / self._n_docs if self._n_docs else 0.0
        self._idf = {
            term: math.log((self._n_docs - n_t + 0.5) / (n_t + 0.5) + 1.0)
            for term, n_t in document_frequency.items()
        }

    def search(self, query: str, k: int = 10) -> list[tuple[str, float]]:
        """Top ``k`` ``(chunk_id, score)`` pairs with a positive score; ties ordered by ``chunk_id``."""
        if k < 1:
            raise ValueError(f"k must be >= 1, got {k}.")
        terms = [t for t in dict.fromkeys(tokenize(query)) if t in self._idf]
        if not terms or self._avgdl == 0.0:
            return []
        scored: list[tuple[str, float]] = []
        for chunk_id, counts in self._tf.items():
            norm = 1.0 - self.b + self.b * self._length[chunk_id] / self._avgdl
            score = 0.0
            for term in terms:
                tf = counts.get(term, 0)
                if tf:
                    score += self._idf[term] * tf * (self.k1 + 1.0) / (tf + self.k1 * norm)
            if score > 0.0:
                scored.append((chunk_id, score))
        scored.sort(key=lambda item: (-item[1], item[0]))
        return scored[:k]
