"""Glossary schema glossary/1.0: NFC, uniques, 300-char rule, round trip."""

from __future__ import annotations

import unicodedata
from pathlib import Path

import pytest
import yaml
from wsi_ai.knowledge import glossary
from wsi_ai.knowledge.glossary import GLOSSARY_KINDS, load_glossary_file


def _valid_doc(**overrides) -> dict:
    doc = {
        "schema": "glossary/1.0",
        "glossary_version": "gloss_v1",
        "review": {"status": "UNVERIFIED", "reviewer": None, "reviewed_at": None},
        "terms": [
            {
                "id": "nsclc",
                "en": "non-small cell lung cancer",
                "vi": "ung thư phổi không tế bào nhỏ",
                "en_variants": ["NSCLC"],
                "vi_variants": [],
                "kind": "subtype",
            },
            {
                "id": "ihc",
                "en": "immunohistochemistry",
                "vi": "hóa mô miễn dịch",
                "en_variants": ["IHC"],
                "vi_variants": [],
                "kind": "procedure",
            },
        ],
    }
    doc.update(overrides)
    return doc


def _write(path: Path, doc: dict) -> Path:
    path.write_text(yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")
    return path


def test_glossary_kinds_complete():
    assert set(GLOSSARY_KINDS) == {
        "subtype",
        "histology",
        "marker",
        "molecular_test",
        "procedure",
        "specialist",
        "care_step",
        "general",
    }


def test_glossary_round_trip(tmp_path):
    path = _write(tmp_path / "gloss.yaml", _valid_doc())
    loaded = load_glossary_file(path)
    assert loaded.glossary_version == "gloss_v1"
    assert len(loaded.terms) == 2
    assert loaded.terms[0].id == "nsclc"


def test_glossary_schema_and_uniques(tmp_path):
    # Duplicate id rejected.
    doc = _valid_doc()
    doc["terms"][1]["id"] = "nsclc"
    with pytest.raises(Exception):
        load_glossary_file(_write(tmp_path / "a.yaml", doc))
    # Duplicate vi rejected.
    doc = _valid_doc()
    doc["terms"][1]["vi"] = doc["terms"][0]["vi"]
    with pytest.raises(Exception):
        load_glossary_file(_write(tmp_path / "b.yaml", doc))
    # NFD value rejected (not NFC).
    doc = _valid_doc()
    doc["terms"][0]["vi"] = unicodedata.normalize("NFD", doc["terms"][0]["vi"])
    with pytest.raises(Exception):
        load_glossary_file(_write(tmp_path / "c.yaml", doc))
    # 301-character value rejected.
    doc = _valid_doc()
    doc["terms"][0]["en"] = "e" * 301
    with pytest.raises(Exception):
        load_glossary_file(_write(tmp_path / "d.yaml", doc))
    # Unknown kind rejected.
    doc = _valid_doc()
    doc["terms"][0]["kind"] = "no_such_kind"
    with pytest.raises(Exception):
        load_glossary_file(_write(tmp_path / "e.yaml", doc))


def test_glossary_version_pattern(tmp_path):
    doc = _valid_doc(glossary_version="v1")
    with pytest.raises(Exception):
        load_glossary_file(_write(tmp_path / "v.yaml", doc))


def test_glossary_300_ok_301_rejected(tmp_path):
    doc = _valid_doc()
    doc["terms"][0]["en"] = "e" * 300
    load_glossary_file(_write(tmp_path / "ok.yaml", doc))
    doc["terms"][0]["en"] = "e" * 301
    with pytest.raises(Exception):
        load_glossary_file(_write(tmp_path / "over.yaml", doc))
