"""Backend-owned report_ui.v1 text set with the identity scoping gate (15-01).

Synthetic-honesty note: every string asserted here is hand-authored UI copy
evaluated through the deterministic ``rules_v1`` tables with pinned expected
hits (hand-authored copy is never model output). The allowlist pins rule
mechanics only and must never be cited as performance evidence. Every VI
string stays UNVERIFIED (Q-F) until a native clinical review.
"""

from __future__ import annotations

import string
import sys
import unicodedata
from importlib import resources
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).parent / "fixtures" / "generation"))

import rule_cases  # noqa: E402
from wsi_ai.generation.identity import (  # noqa: E402
    components_for,
)
from wsi_ai.generation.safety.engine import SafetyEngine  # noqa: E402
from wsi_ai.generation.safety_texts import (  # noqa: E402
    TEXT_SET_NAMES,
    TEXT_SET_VERSION,
    check_text_sets_disjoint,
    load_text_set,
    load_texts,
)

ENGINE = SafetyEngine()

#: Pinned rules_v1 hits over the report_ui texts (measured 2026-10-28, ruleset
#: d4dd2290...): dates trip R-CITE-03 (the designed number-grounding mechanic,
#: same as attribution.as_at). The six Vietnamese hits the first measurement
#: (2026-10-22) also pinned were diacritic collisions of the old stripped
#: matching ("tài liệu" / "dữ liệu" -> "liều" for R-DOSE-01, "văn bản bị" ->
#: "bạn bị" for R-DX-01); the mark-tolerant twins of rules_v1 r2 no longer fire
#: on them, so the Vietnamese texts now match the English ones. Any wording or
#: rule change that alters rule behaviour fails.
EXPECTED_HITS: dict[str, dict[str, list[str]]] = {
    "en": {
        "about.ogl_statement": ["R-CITE-03"],
        "report.generated_at": ["R-CITE-03"],
    },
    "vi": {
        "about.ogl_statement": ["R-CITE-03"],
        "report.generated_at": ["R-CITE-03"],
    },
}

FILLS = {
    "generated_at": "2026-10-22 00:00 UTC",
    "language_name": "English",
    "n": "1",
    "title": "T",
    "year": "2026",
    "language": "English",
    "model": "test-model",
    "count": "2",
    "at": "2026-10-22 00:00 UTC",
    "cited": "2",
    "total": "3",
    "standard": "Standard response.",
    "done": "1",
    "purpose": "insight",
}


def _placeholders(template: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(template) if name}


def test_report_ui_header_and_key_parity() -> None:
    texts = load_text_set("report_ui")
    assert texts.name == "report_ui"
    assert texts.version == "report_ui.v1"
    assert "report_ui" in TEXT_SET_NAMES
    for lang in ("en", "vi"):
        raw = (resources.files("wsi_ai.generation") / "texts" / f"report_ui.v1.{lang}.yaml").read_bytes()
        data = yaml.safe_load(raw.decode("utf-8"))
        assert data["schema"] == "texts/1.0"
        assert data["set"] == "report_ui"
        assert data["version"] == "report_ui.v1"
        assert data["language"] == lang
        assert data["review_record"] is None
    assert set(texts.as_dict("en")) == set(texts.as_dict("vi"))
    assert len(texts.keys()) > 0


def test_report_ui_vi_nfc_and_unverified() -> None:
    texts = load_text_set("report_ui")
    assert texts.review_status("vi") == "unverified"
    assert texts.unverified_keys("vi") == list(texts.keys())
    assert texts.unverified_keys("en") == []
    en = texts.as_dict("en")
    vi = texts.as_dict("vi")
    for key in texts.keys():
        assert _placeholders(en[key]) == _placeholders(vi[key]), key
        for value in (en[key], vi[key]):
            assert unicodedata.is_normalized("NFC", value), key


def test_report_ui_rules_v1_pinned() -> None:
    texts = load_text_set("report_ui")
    for lang in ("en", "vi"):
        expected = EXPECTED_HITS[lang]
        assert set(expected) <= set(texts.keys())
        for key in texts.keys():
            filled = texts.get(key, lang, **FILLS)
            grounded = rule_cases.build_grounded(rule_cases.GENERIC_EVIDENCE, lang=lang)
            verdicts = ENGINE.check_sentence(filled, ["E1"], grounded, section="screening_summary", lang=lang)
            assert sorted({verdict.rule_id for verdict in verdicts}) == expected.get(key, []), key


def test_report_ui_no_duplicate_keys_across_sets() -> None:
    sets = check_text_sets_disjoint("safety_texts", "assistant_ui", "report_ui")
    assert [text_set.name for text_set in sets] == ["safety_texts", "assistant_ui", "report_ui"]
    merged = load_texts("en", ("safety_texts", "assistant_ui", "report_ui"))
    assert "report.title" in merged
    assert merged["report.title"] == "AI Screening Support Report"


def test_identity_ignores_report_ui() -> None:
    """Only safety_texts enters ins_/ans_ identities (D-05a)."""
    assert TEXT_SET_VERSION == "safety_texts.v1"
    safety = load_text_set()
    report = load_text_set("report_ui")
    assert report.version == "report_ui.v1"
    assert report.sha256 != safety.sha256
    before = components_for(
        "followup",
        inference_id="inf_0123456789abcdef",
        language="en",
        synthetic=False,
        texts=safety,
        router_terminal=True,
        question_id_text="q",
    )
    assert before.texts == f"safety_texts.v1@{safety.sha256}"
    assert "report_ui" not in before.texts
    # Loading report_ui changes nothing about the safety-built identity.
    after = components_for(
        "followup",
        inference_id="inf_0123456789abcdef",
        language="en",
        synthetic=False,
        texts=load_text_set(),
        router_terminal=True,
        question_id_text="q",
    )
    assert after.texts == before.texts
