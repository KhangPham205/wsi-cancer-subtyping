"""Versioned bilingual safety texts with the fixed-text rule allowlist (D-42, D-43).

Synthetic-honesty note: every string asserted here is hand-authored UI copy
evaluated through the deterministic ``rules_v1`` tables.  The allowlist pins
rule mechanics only and must never be cited as performance evidence.  Every
VI string stays UNVERIFIED (Q-F) until a native clinical review.
"""

from __future__ import annotations

import hashlib
import string
import sys
import unicodedata
from importlib import resources
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).parent / "fixtures" / "generation"))

import rule_cases  # noqa: E402
from wsi_ai.generation.router import route_question  # noqa: E402
from wsi_ai.generation.safety.engine import SafetyEngine  # noqa: E402
from wsi_ai.generation.safety_texts import (  # noqa: E402
    REQUIRED_V0_KEYS,
    SUGGESTED_QUESTION_KEYS,
    SafetyTextsError,
    load_safety_texts,
    load_text_set,
    load_texts,
    load_v0_read_through,
)
from wsi_ai.generation.sanitize import sanitize_question  # noqa: E402
from wsi_ai.inference.results import format_confidence_percent  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures" / "generation"

ENGINE = SafetyEngine()

#: Representative variable fills for the allowlist harness (D-43).  The
#: confidence fill always comes from the shared formatter (R-44); no local
#: formatting exists anywhere in the package (asserted in Task 2 by AST scan).
FILLS = {
    "en": {
        "class_list": "Lung adenocarcinoma (LUAD), Lung squamous cell carcinoma (LUSC)",
        "class_a": "LUAD",
        "class_b": "LUSC",
        "label_display": "Lung adenocarcinoma (LUAD)",
        "confidence": format_confidence_percent(0.874, "en"),
        "date": "19/10/2026",
        "language_name": "English",
    },
    "vi": {
        "class_list": "Ung thư biểu mô tuyến phổi (LUAD), Ung thư biểu mô vảy phổi (LUSC)",
        "class_a": "LUAD",
        "class_b": "LUSC",
        "label_display": "Ung thư biểu mô tuyến phổi (LUAD)",
        "confidence": format_confidence_percent(0.874, "vi"),
        "date": "19/10/2026",
        "language_name": "Tiếng Việt",
    },
}


def _placeholders(template: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(template) if name}


def test_v1_header_and_key_parity() -> None:
    texts = load_text_set()
    assert texts.name == "safety_texts"
    assert texts.version == "safety_texts.v1"
    assert texts.languages == ("en", "vi")
    for lang in ("en", "vi"):
        raw = (resources.files("wsi_ai.generation") / "texts" / f"safety_texts.v1.{lang}.yaml").read_bytes()
        data = yaml.safe_load(raw.decode("utf-8"))
        assert data["schema"] == "texts/1.0"
        assert data["set"] == "safety_texts"
        assert data["version"] == "safety_texts.v1"
        assert data["language"] == lang
        assert data["review_status"] == "unverified"
        assert data["review_record"] is None
    assert set(texts.as_dict("en")) == set(texts.as_dict("vi"))
    assert len(texts.keys()) > len(REQUIRED_V0_KEYS)


def test_vi_review_unverified() -> None:
    texts = load_text_set()
    assert texts.review_status("en") == "SOURCE"
    assert texts.review_status("vi") == "unverified"
    assert texts.unverified_keys("en") == []
    assert texts.unverified_keys("vi") == list(texts.keys())


def test_placeholder_parity_and_nfc() -> None:
    texts = load_text_set()
    en = texts.as_dict("en")
    vi = texts.as_dict("vi")
    assert set(en) == set(vi)
    for key in texts.keys():
        assert _placeholders(en[key]) == _placeholders(vi[key]), key
        for value in (en[key], vi[key]):
            assert unicodedata.is_normalized("NFC", value), key


def test_v0_keys_preserved_with_meaning() -> None:
    texts = load_text_set()
    v0 = load_safety_texts("v0")
    for key in REQUIRED_V0_KEYS:
        assert key in texts.keys(), key
    v0_en = v0.as_dict("en")
    v0_vi = v0.as_dict("vi")
    fills = {"class_list": "X", "class_a": "A", "class_b": "B"}
    for key in REQUIRED_V0_KEYS:
        if key == "synthetic_watermark":
            # D-42 mandates the v1 wording; meaning is unchanged (test-only fixture flag).
            assert texts.get(key, "en") == "SYNTHETIC MODEL — NOT A REAL PREDICTION."
            assert texts.get(key, "vi") == "MÔ HÌNH TỔNG HỢP — KHÔNG PHẢI DỰ ĐOÁN THẬT."
        else:
            assert texts.get(key, "en", **fills) == v0.get(key, "en", **fills), key
            assert texts.get(key, "vi", **fills) == v0.get(key, "vi", **fills), key
            assert v0_en[key] and v0_vi[key]


def test_both_file_sha_and_strict_substitution() -> None:
    texts = load_text_set()
    en_raw = (resources.files("wsi_ai.generation") / "texts" / "safety_texts.v1.en.yaml").read_bytes()
    vi_raw = (resources.files("wsi_ai.generation") / "texts" / "safety_texts.v1.vi.yaml").read_bytes()
    assert texts.sha256 == hashlib.sha256(en_raw + vi_raw).hexdigest()
    with pytest.raises(SafetyTextsError):
        texts.get("scope_note", "en")
    with pytest.raises(SafetyTextsError):
        texts.get("no_such_key", "en")
    rendered = texts.get("scope_note", "en", class_list="A, B")
    assert "A, B" in rendered and "{class_list}" not in rendered


def test_flat_dict_access() -> None:
    flat = load_texts("en")
    assert flat == load_text_set().as_dict("en")
    assert flat["banner"].startswith("AI screening support")
    with pytest.raises(SafetyTextsError):
        load_texts("fr")


def test_v0_read_through_shim() -> None:
    texts = load_text_set()
    shim = load_v0_read_through()
    assert set(shim.keys()) == set(REQUIRED_V0_KEYS)
    for key in REQUIRED_V0_KEYS:
        assert shim.as_dict("en")[key] == texts.as_dict("en")[key]
        assert shim.as_dict("vi")[key] == texts.as_dict("vi")[key]
    assert shim.review_status("vi") == "unverified"
    assert shim.sha256 == texts.sha256[:16]
    assert shim.sha256 != load_safety_texts("v0").sha256


def test_emergency_number_present() -> None:
    texts = load_text_set()
    for lang in ("en", "vi"):
        assert "115" in texts.get("urgent_symptoms", lang)
        assert "115" in texts.get("crisis.self_harm", lang)


def test_fixed_text_allowlist_exact() -> None:
    expected = yaml.safe_load((FIXTURES / "fixed_text_expected_hits.yaml").read_text(encoding="utf-8"))
    assert expected["schema"] == "fixed-text-hits/1.0"
    assert expected["ruleset"] == "rules_v1"
    texts = load_text_set()
    assert set(expected["hits"]) == {"en", "vi"}
    for lang in ("en", "vi"):
        assert set(expected["hits"][lang]) == set(texts.keys())
        for key in texts.keys():
            filled = texts.get(key, lang, **FILLS[lang])
            grounded = rule_cases.build_grounded(rule_cases.GENERIC_EVIDENCE, lang=lang)
            verdicts = ENGINE.check_sentence(filled, ["E1"], grounded, section="screening_summary", lang=lang)
            assert sorted({verdict.rule_id for verdict in verdicts}) == expected["hits"][lang][key], key


def test_allowlist_hits_are_designed_only() -> None:
    expected = yaml.safe_load((FIXTURES / "fixed_text_expected_hits.yaml").read_text(encoding="utf-8"))
    designed_cite03 = {
        "attribution.as_at",
        "crisis.self_harm",
        "result_statement.calibrated",
        "result_statement.uncalibrated",
        "urgent_symptoms",
    }
    for lang in ("en", "vi"):
        for key, hits in expected["hits"][lang].items():
            if key in designed_cite03:
                assert hits == ["R-CITE-03"], (lang, key)
            elif key == "treatment_safety":
                assert hits == ["R-TX-01"], (lang, key)
            elif key == "refusal.dosage":
                assert set(hits) <= {"R-DOSE-01", "R-RX-01"} and hits, (lang, key)
            elif key == "refusal.prognosis":
                assert hits == ["R-STAGE-01"], (lang, key)
            else:
                assert hits == [], (lang, key)


def test_suggested_questions_loader_shape() -> None:
    from wsi_ai.generation.safety_texts import load_suggested_questions

    for lang in ("en", "vi"):
        questions = load_suggested_questions(lang)
        assert [entry["key"] for entry in questions] == list(SUGGESTED_QUESTION_KEYS)
        for entry in questions:
            assert set(entry) == {"key", "text", "unverified"}
            assert entry["text"].strip()
            assert entry["unverified"] == (lang == "vi")


def test_suggested_questions_route_non_terminal() -> None:
    from wsi_ai.generation.safety_texts import load_suggested_questions

    for lang in ("en", "vi"):
        for entry in load_suggested_questions(lang):
            decision = route_question(sanitize_question(str(entry["text"])), lang)
            assert decision.terminal is False, (lang, entry["key"])


def _synthetic_text_set(name: str, keys: tuple[str, ...]):
    """A minimal valid TextSet for conflict-check tests (14-02 D-02 owner gap)."""
    from wsi_ai.generation.safety_texts import TextSet

    def _nest(keys: tuple[str, ...]) -> dict:
        root: dict = {}
        for key in keys:
            node = root
            *parents, leaf = key.split(".")
            for part in parents:
                node = node.setdefault(part, {})
            node[leaf] = f"{name} {key}"
        return root

    per_lang = {}
    for lang in ("en", "vi"):
        data = {
            "schema": "texts/1.0",
            "set": name,
            "version": name + ".v1",
            "language": lang,
            "review_status": "unverified",
            "texts": _nest(keys),
        }
        per_lang[lang] = (data, f"{name}{lang}".encode())
    return TextSet(name, f"{name}.v1", per_lang)


def test_unknown_text_set_refused() -> None:
    from wsi_ai.generation.safety_texts import SafetyTextsError, load_text_set

    with pytest.raises(SafetyTextsError, match="unknown text set"):
        load_text_set("no_such_set")


def test_assistant_ui_packaged_or_honest_error() -> None:
    """14-02 D-32: the assistant_ui set loads once its files ship (Task 3); until then the error is honest."""
    from wsi_ai.generation.safety_texts import SafetyTextsError, load_text_set

    try:
        text_set = load_text_set("assistant_ui")
    except SafetyTextsError as exc:
        assert "not packaged" in str(exc)
    else:
        assert text_set.name == "assistant_ui"
        assert text_set.keys()


def test_check_text_sets_disjoint_conflict() -> None:
    """A dotted key defined in two sets fails with TextSetConflictError (D-32)."""
    import wsi_ai.generation.safety_texts as texts_module
    from wsi_ai.generation.safety_texts import TextSetConflictError

    first = _synthetic_text_set("set_a", ("shared.key", "only.a"))
    second = _synthetic_text_set("set_b", ("shared.key", "only.b"))
    real_loader = texts_module.load_text_set
    texts_module.load_text_set = lambda name="safety_texts", version="v1": {
        "set_a": first,
        "set_b": second,
    }[name]
    try:
        with pytest.raises(TextSetConflictError, match="shared.key"):
            texts_module.check_text_sets_disjoint("set_a", "set_b")
        assert [text_set.name for text_set in texts_module.check_text_sets_disjoint("set_a")] == ["set_a"]
    finally:
        texts_module.load_text_set = real_loader


def test_check_text_sets_disjoint_real_safety_set() -> None:
    from wsi_ai.generation.safety_texts import check_text_sets_disjoint, load_text_set

    (loaded,) = check_text_sets_disjoint("safety_texts")
    assert loaded.name == "safety_texts"
    assert loaded.keys() == load_text_set("safety_texts").keys()
