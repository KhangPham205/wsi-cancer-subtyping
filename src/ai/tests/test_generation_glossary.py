"""Glossary ``gloss_v1`` wrapper over the Phase 11 file (D-24, D-25).

Synthetic-honesty note: regression-guard tests over the committed glossary
file (term count, NFC, uniqueness, UNVERIFIED status, version-constant
equality). They assert nothing about translation quality; every VI string
stays UNVERIFIED.
"""

from __future__ import annotations

import unicodedata
from pathlib import Path

import pytest

from wsi_ai.generation.contracts import Glossary
from wsi_ai.generation.glossary import (
    GLOSSARY_RELATIVE_PATH,
    GLOSSARY_VERSION,
    MIN_TERMS,
    GlossaryError,
    glossary_block,
    load_glossary,
)
from wsi_ai.runtime.paths import repo_root

KNOWLEDGE_DIR = repo_root() / "knowledge"


def _glossary() -> Glossary:
    return load_glossary(KNOWLEDGE_DIR)


def test_version_constant_equals_file_version() -> None:
    assert GLOSSARY_VERSION == "gloss_v1"
    assert _glossary().version == GLOSSARY_VERSION


def test_minimum_term_count() -> None:
    glossary = _glossary()
    assert MIN_TERMS == 40
    assert len(glossary.terms) >= MIN_TERMS


def test_terms_nfc_unique_and_short() -> None:
    glossary = _glossary()
    ids = [term.id for term in glossary.terms]
    assert len(set(ids)) == len(ids)
    vi_values = [term.vi for term in glossary.terms]
    assert len(set(vi_values)) == len(vi_values)
    for term in glossary.terms:
        for value in (term.id, term.en, term.vi, *term.en_variants, *term.vi_variants):
            assert unicodedata.is_normalized("NFC", value)
            assert len(value) <= 300


def test_review_status_unverified() -> None:
    assert _glossary().review_status == "UNVERIFIED"


def test_sha256_covers_file_bytes() -> None:
    import hashlib

    raw = (Path(KNOWLEDGE_DIR) / GLOSSARY_RELATIVE_PATH).read_bytes()
    assert _glossary().sha256 == hashlib.sha256(raw).hexdigest()


def test_glossary_block_vi_sorted_en_empty() -> None:
    glossary = _glossary()
    block = glossary_block(glossary, "vi")
    lines = block.split("\n")
    assert len(lines) == len(glossary.terms)
    assert lines == sorted(lines, key=str.casefold)
    assert any(line.startswith("Adenocarcinoma → ") for line in lines)
    assert glossary_block(glossary, "en") == ""
    with pytest.raises(GlossaryError):
        glossary_block(glossary, "de")


def test_no_second_glossary_model_or_file() -> None:
    import wsi_ai.generation.glossary as generation_glossary
    import wsi_ai.knowledge.glossary as knowledge_glossary

    assert generation_glossary.load_glossary.__module__ == "wsi_ai.generation.glossary"
    assert knowledge_glossary.GlossaryFile is not generation_glossary.Glossary
    assert issubclass(generation_glossary.Glossary, Glossary)
    assert "gloss_v1" in (Path(KNOWLEDGE_DIR) / GLOSSARY_RELATIVE_PATH).read_text("utf-8")


def test_load_glossary_rejects_bad_directory(tmp_path: Path) -> None:
    with pytest.raises(GlossaryError):
        load_glossary(tmp_path)
