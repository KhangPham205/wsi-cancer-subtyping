"""Content-addressed Phase 11 ids (D-27, KB-04, KB-05).

The golden literals below were measured on 2026-10-18 with an independent ``hashlib``
recomputation of the D-27 formula. Never edit a literal except in the commit that
deliberately bumps the chunk-id formula: a re-key orphans every stored chunk, vector row
and citation that refers to it.
"""

from __future__ import annotations

import hashlib
import unicodedata

import pytest
from wsi_ai.knowledge.ids import (
    CHUNK_ID_PATTERN,
    DOC_ID_PATTERN,
    INDEX_ID_PATTERN,
    KG_VERSION_PATTERN,
    VECTORS_ID_PATTERN,
    compute_chunk_id,
    compute_doc_id,
)

GOLDEN_SOURCE = "who_thoracic_5e"
GOLDEN_PATH = ["Adenocarcinoma", "Immunohistochemistry"]
GOLDEN_TEXT = "TTF-1 and napsin A favour adenocarcinoma; p40 favours squamous (hóa mô miễn dịch)."
GOLDEN_CHUNK_ID = "chk_e608bb916ffa795d"
GOLDEN_CHUNK_ID_DUP2 = "chk_25b257f3c67cdb44"

SHA_A = "a" * 64


def test_chunk_id_golden() -> None:
    assert compute_chunk_id(GOLDEN_SOURCE, GOLDEN_PATH, GOLDEN_TEXT) == GOLDEN_CHUNK_ID
    assert compute_chunk_id(GOLDEN_SOURCE, GOLDEN_PATH, GOLDEN_TEXT, dup_index=2) == GOLDEN_CHUNK_ID_DUP2


def test_chunk_id_matches_formula() -> None:
    parts = [GOLDEN_SOURCE, "\x1e".join(GOLDEN_PATH), unicodedata.normalize("NFC", GOLDEN_TEXT), "#3"]
    expected = "chk_" + hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:16]
    assert compute_chunk_id(GOLDEN_SOURCE, GOLDEN_PATH, GOLDEN_TEXT, dup_index=3) == expected


def test_chunk_id_separator_no_collision() -> None:
    assert compute_chunk_id("s", ["A/B"], "t") != compute_chunk_id("s", ["A", "B"], "t")
    assert compute_chunk_id("s", ["A B"], "t") != compute_chunk_id("s", ["A", "B"], "t")


def test_dup_index_changes_id() -> None:
    first = compute_chunk_id("s", ["A"], "t")
    assert compute_chunk_id("s", ["A"], "t", dup_index=1) == first
    assert compute_chunk_id("s", ["A"], "t", dup_index=2) != first
    assert compute_chunk_id("s", ["A"], "t", dup_index=2) != compute_chunk_id("s", ["A"], "t", dup_index=3)


@pytest.mark.parametrize("dup_index", [0, -1])
def test_dup_index_below_one_refused(dup_index: int) -> None:
    with pytest.raises(ValueError):
        compute_chunk_id("s", ["A"], "t", dup_index=dup_index)


def test_chunk_id_nfc_nfd_same() -> None:
    nfd = unicodedata.normalize("NFD", GOLDEN_TEXT)
    assert nfd != GOLDEN_TEXT
    assert compute_chunk_id(GOLDEN_SOURCE, GOLDEN_PATH, nfd) == GOLDEN_CHUNK_ID


def test_doc_id_matches_corpus_formula() -> None:
    expected = "doc_" + hashlib.sha256((GOLDEN_SOURCE + SHA_A).encode("utf-8")).hexdigest()[:16]
    assert compute_doc_id(GOLDEN_SOURCE, SHA_A) == expected
    assert DOC_ID_PATTERN.match(expected)


@pytest.mark.parametrize("sha", ["A" * 64, "a" * 63, "a" * 65, "g" * 64, "a" * 64 + "\n", ""])
def test_doc_id_requires_lowercase_hex_sha(sha: str) -> None:
    with pytest.raises(ValueError):
        compute_doc_id(GOLDEN_SOURCE, sha)


@pytest.mark.parametrize(
    ("pattern", "prefix"),
    [
        (CHUNK_ID_PATTERN, "chk"),
        (DOC_ID_PATTERN, "doc"),
        (VECTORS_ID_PATTERN, "vec"),
        (INDEX_ID_PATTERN, "idx"),
        (KG_VERSION_PATTERN, "kg"),
    ],
)
def test_id_patterns(pattern, prefix: str) -> None:
    assert pattern.match(f"{prefix}_0123456789abcdef")
    assert not pattern.match(f"{prefix}_0123456789ABCDEF")
    assert not pattern.match(f"{prefix}_0123456789abcde")
    assert not pattern.match(f"{prefix}_0123456789abcdef0")
    assert not pattern.match("xyz_0123456789abcdef")
