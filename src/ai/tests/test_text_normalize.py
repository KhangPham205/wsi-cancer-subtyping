"""D-07: ``wsi_ai.text.normalize`` -- shared EN/VI text normalisation and alias keys (R-31).

Invisible and look-alike characters are written as ``\\u`` escapes so the cases stay
readable and survive editors that strip them.
"""

from __future__ import annotations

import os
import subprocess
import sys
import unicodedata
from pathlib import Path

import pytest

from wsi_ai.text import normalize
from wsi_ai.text.normalize import alias_key, clean_text, unify_hyphens

AI_ROOT = Path(__file__).resolve().parents[1]


# --------------------------------------------------------------------------- tracer (Task 1)
@pytest.mark.parametrize("raw", ["TTF-1", "TTF1", "TTF 1", "(TTF-1)", "TTF‑1"])
def test_alias_key_ttf1_pd_l1_subset(raw: str) -> None:
    assert alias_key(raw) == "ttf1"
    assert alias_key("PD-L1") == alias_key("PDL1") == "pdl1"


@pytest.mark.parametrize("char", ["\u200b", "\u202e", "\u2066", "\ufeff", "\u00ad", "\u0085", "\u0001"])
def test_strip_invisible_bidi_controls(char: str) -> None:
    assert normalize.strip_invisible(f"PD{char}L1") == "PDL1"
    assert normalize.strip_invisible("a\nb\tc\rd") == "a b c d"


def test_unify_hyphens_keeps_em_dash() -> None:
    assert unify_hyphens("a‐b‑c‒d–e−f") == "a-b-c-d-e-f"
    assert unify_hyphens("a—b") == "a—b"


def test_clean_text_preserves_case() -> None:
    assert clean_text("  PD‑L1\u200b  TPS ") == "PD-L1 TPS"
    assert clean_text("a\u00a0\u3000b") == "a b"


def test_module_is_stdlib_only() -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + existing if existing else "")
    code = (
        "import sys; before = set(sys.modules); "
        "import wsi_ai.text.normalize; "
        "new = {m.split('.')[0] for m in set(sys.modules) - before}; "
        "extra = sorted(n for n in new if n not in sys.stdlib_module_names and n != 'wsi_ai'); "
        "assert not extra, f'non-stdlib imports: {extra}'"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120, check=False
    )
    assert result.returncode == 0, result.stderr[-2000:]


# --------------------------------------------------------------------------- D-07 contract (Task 2)
_HOA_NFC = "hoá mô miễn dịch"  # "hoá mô miễn dịch", old-style tone on "oá"

#: Every D-07 contract pair: (input, exact alias key).
CONTRACT_PAIRS = [
    ("TTF-1", "ttf1"),
    ("TTF1", "ttf1"),
    ("TTF 1", "ttf1"),
    ("(TTF-1)", "ttf1"),
    ("TTF‑1", "ttf1"),
    ("PD-L1", "pdl1"),
    ("PDL1", "pdl1"),
    ("CK5/6", "ck56"),
    ("CK 5/6", "ck56"),
    ("p40", "p40"),
    ("p400", "p400"),
    ("Napsin A", "napsin a"),
    ("EGFR/ALK/ROS1", "egfr/alk/ros1"),
    ("Ki-67", "ki67"),
    ("NKX2-1", "nkx21"),
    ("MET exon 14", "met exon14"),
    ("thyroid transcription factor-1", "thyroid transcription factor1"),
    ("thyroid transcription factor 1", "thyroid transcription factor1"),
    (_HOA_NFC, "hóa mô miễn dịch"),
    (unicodedata.normalize("NFD", _HOA_NFC), "hóa mô miễn dịch"),
    ("Hoá Mô Miễn Dịch", "hóa mô miễn dịch"),
    ("thuỷ", "thủy"),  # thuỷ → thủy
    ("khoẻ", "khỏe"),  # khoẻ → khỏe
    ("quý", "quý"),  # quý unchanged
    ("hoàng", "hoàng"),  # hoàng unchanged
    ("ngoài", "ngoài"),  # ngoài unchanged
]


@pytest.mark.parametrize(("raw", "expected"), CONTRACT_PAIRS)
def test_alias_key_contract_pairs(raw: str, expected: str) -> None:
    assert alias_key(raw) == expected


def test_p40_p400_not_merged() -> None:
    assert alias_key("p40") != alias_key("p400")


def test_egfr_alk_ros1_not_merged() -> None:
    keys = {alias_key(name) for name in ("EGFR", "ALK", "ROS1", "EGFR/ALK/ROS1")}
    assert keys == {"egfr", "alk", "ros1", "egfr/alk/ros1"}


def test_tone_table_has_45_entries() -> None:
    table = normalize.VI_TONE_TABLE
    assert len(table) == 45
    assert sum(1 for key in table if key.islower()) == 15
    assert sum(1 for key in table if key.isupper()) == 15
    assert sum(1 for key in table if key[0].isupper() and key[1].islower()) == 15
    assert table["oá"] == "óa"  # oá → óa
    assert table["OÈ"] == "ÒE"  # OÈ → ÒE
    assert table["Uý"] == "Úy"  # Uý → Úy


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("hoá", "hóa"),  # hoá → hóa
        ("hoè", "hòe"),  # hoè → hòe
        ("tuý", "túy"),  # tuý → túy
        ("thuỷ", "thủy"),  # thuỷ → thủy
        ("khoẻ", "khỏe"),  # khoẻ → khỏe
        ("HOÁ", "HÓA"),  # HOÁ → HÓA
        ("THUỶ", "THỦY"),  # THUỶ → THỦY
        ("Hoá", "Hóa"),  # Hoá → Hóa (pair is lower case after H)
        ("Oá", "Óa"),  # Oá → Óa (capitalised pair)
        ("hoá học", "hóa học"),  # word-final before a space
        ("hoá,", "hóa,"),  # word-final before punctuation
        ("hoàng", "hoàng"),  # hoàng: pair followed by a letter
        ("ngoài", "ngoài"),  # ngoài
        ("quý", "quý"),  # quý: uy after q
        ("QUÝ", "QUÝ"),  # QUÝ
        ("huỳnh", "huỳnh"),  # huỳnh
    ],
)
def test_tone_table_word_final_only(raw: str, expected: str) -> None:
    assert normalize.canonical_vi_tones(raw) == expected


def test_nfd_equals_nfc_after_fold() -> None:
    expected = "hóa mô miễn dịch"
    assert normalize.fold(unicodedata.normalize("NFD", _HOA_NFC)) == expected
    assert normalize.fold("Hoá Mô Miễn Dịch") == expected


def test_strip_vi_diacritics() -> None:
    assert normalize.strip_vi_diacritics("hóa mô miễn dịch") == "hoa mo mien dich"
    assert normalize.strip_vi_diacritics("Đường") == "Duong"  # Đường


def test_syllable_count() -> None:
    assert normalize.syllable_count("hóa") == 1
    assert normalize.syllable_count(" hóa  mô ") == 2
    assert normalize.syllable_count("PD-L1 1") == 1  # a digit-only token has no letter


def test_stripped_key_only_vi_multisyllable() -> None:
    assert normalize.stripped_alias_key("hóa") is None
    assert normalize.stripped_alias_key("hóa mô") == "hoa mo"
    assert normalize.stripped_alias_key(_HOA_NFC) == "hoa mo mien dich"
    assert normalize.alias_keys("PD-L1", "en") == normalize.AliasKeys(exact="pdl1", stripped=None)
    assert normalize.alias_keys("hoá mô", "vi").stripped == "hoa mo"
    assert normalize.alias_keys("hoá mô", "vi").exact == "hóa mô"
    assert normalize.alias_keys("hoá mô", "en").stripped is None


def test_alias_keys_rejects_unknown_language() -> None:
    with pytest.raises(ValueError):
        normalize.alias_keys("PD-L1", "VI")
