"""B0 lexical baseline: Okapi BM25 over normalised word tokens (Phase 17, D-17; 17-07 Task 3).

Synthetic toys only. The expected score is written out from the textbook formula, not read from the code.
"""

from __future__ import annotations

import math
import unicodedata

import pytest

from wsi_ai.evaluation.bm25 import BM25Index, tokenize

DOCS = {
    "d1": "ung thư phổi",
    "d2": "ung thư vú ung thư",
    "d3": "viêm phổi cấp",
}


def test_bm25_hand_computed_toy() -> None:
    # N = 3, document frequency of "ung" and of "thư" is 2: idf = ln((3 - 2 + 0.5) / (2 + 0.5) + 1) = ln 1.6
    # lengths 3, 5, 3; average length 11 / 3; k1 = 1.2, b = 0.75
    idf = math.log((3 - 2 + 0.5) / (2 + 0.5) + 1)
    avgdl = 11 / 3

    def term(tf: int, dl: int) -> float:
        return idf * tf * (1.2 + 1) / (tf + 1.2 * (1 - 0.75 + 0.75 * dl / avgdl))

    expected_d2 = term(2, 5) + term(2, 5)  # both query terms occur twice in d2
    expected_d1 = term(1, 3) + term(1, 3)
    index = BM25Index(DOCS)
    hits = index.search("ung thư", k=10)
    assert [chunk_id for chunk_id, _ in hits] == ["d2", "d1"]  # d3 matches no query term
    assert hits[0][1] == pytest.approx(expected_d2, abs=1e-9)
    assert hits[1][1] == pytest.approx(expected_d1, abs=1e-9)
    assert index.search("ung thư", k=1) == hits[:1]
    assert index.search("xyz") == []  # unseen term


def test_bm25_vi_tokens_folded() -> None:
    composed = "UNG THƯ"
    decomposed = unicodedata.normalize("NFD", "ung thư")
    assert composed != decomposed
    assert tokenize(composed) == tokenize(decomposed) == ["ung", "thư"]
    assert tokenize("Hoá-chất, 5-FU!") == ["hóa", "chất", "5", "fu"]  # tone canonicalised, punctuation split
    index = BM25Index({"c1": decomposed})
    assert index.search("UNG THƯ")[0][0] == "c1"


def test_bm25_ties_ordered_by_chunk_id() -> None:
    index = BM25Index({"b": "ung thư", "a": "ung thư", "c": "ung thư", "z": "phổi"})
    hits = index.search("ung thư")
    assert [chunk_id for chunk_id, _ in hits] == ["a", "b", "c"]
    assert hits[0][1] == hits[1][1] == hits[2][1]


def test_bm25_edge_cases() -> None:
    assert BM25Index({}).search("ung") == []
    with pytest.raises(ValueError):
        BM25Index(DOCS).search("ung", k=0)
    # a repeated query term counts once
    index = BM25Index(DOCS)
    assert index.search("ung ung thư") == index.search("ung thư")
