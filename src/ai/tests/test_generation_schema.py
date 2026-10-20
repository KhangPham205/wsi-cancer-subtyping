"""Dynamic cite-enum schemas plus output models (D-23) and v1 texts (D-42 partial).

Synthetic-honesty note: structural tests over fixed schemas and packaged
texts.  They assert nothing about model quality, runtime speed, or any
performance claim.  Every Vietnamese string stays UNVERIFIED (Q-F).
"""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from wsi_ai.generation import safety_texts
from wsi_ai.generation.safety_texts import REQUIRED_V0_KEYS, load_safety_texts, load_text_set, load_texts
from wsi_ai.generation.schema_builder import (
    SPECIALIST_DEFAULTS,
    SPECIALIST_ENUM,
    FollowupOutput,
    InsightOutput,
    Sentence,
    build_output_schema,
    schema_sha256,
)


def _cite_enums(schema: dict) -> list[list[str]]:
    found: list[list[str]] = []

    def walk(node: object) -> None:
        if isinstance(node, dict):
            cites = node.get("cites")
            if isinstance(cites, dict) and isinstance(cites.get("items"), dict):
                enum = cites["items"].get("enum")
                if isinstance(enum, list):
                    found.append(list(enum))
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(schema)
    return found


def test_cite_enum_equals_evidence_keys() -> None:
    for kind in ("insight", "followup"):
        schema = build_output_schema(kind, "en", ["E1", "E2", "E3"])
        enums = _cite_enums(schema)
        assert enums
        assert all(enum == ["M1", "E1", "E2", "E3"] for enum in enums)


def test_schema_inlined_no_ref() -> None:
    raw = json.dumps(build_output_schema("insight", "en", ["E1"]))
    assert "$ref" not in raw and "$defs" not in raw and "definitions" not in raw


def test_language_enum_fixed() -> None:
    assert build_output_schema("insight", "vi", ["E1"])["properties"]["language"] == {"enum": ["vi"]}
    assert build_output_schema("followup", "en", ["E1"])["properties"]["language"] == {"enum": ["en"]}


def test_specialists_enum() -> None:
    schema = build_output_schema("insight", "en", ["E1"])
    specialists = schema["properties"]["suggested_specialists"]
    assert specialists["items"] == {"type": "string", "enum": list(SPECIALIST_ENUM)}
    assert specialists["default"] == list(SPECIALIST_DEFAULTS)
    assert set(SPECIALIST_DEFAULTS) <= set(SPECIALIST_ENUM)
    assert len(SPECIALIST_ENUM) == 6


def test_output_models_forbid_extra() -> None:
    sentence = Sentence(text="Plain note.", cites=["M1", "E1"])
    assert sentence.cites == ["M1", "E1"]
    with pytest.raises(ValidationError):
        Sentence(text="x" * 401, cites=["M1"])
    with pytest.raises(ValidationError):
        InsightOutput(
            language="en",
            screening_summary=[sentence],
            what_typically_happens_next=[sentence],
            suggested_specialists=[],
            specialist_rationale=[],
            limitations=[sentence],
            extra="nope",
        )
    with pytest.raises(ValidationError):
        FollowupOutput(language="en", answerable_from_evidence=True, answer=[sentence], suggested_specialists=[], extra=1)
    assert schema_sha256(build_output_schema("insight", "en", ["E1"])) != schema_sha256(
        build_output_schema("insight", "en", ["E1", "E2"])
    )


def test_v0_keys_preserved() -> None:
    """Every v0 key keeps its meaning through the extended loader (D-42).

    13-06 mandates the v1 ``synthetic_watermark`` wording
    ("SYNTHETIC MODEL — NOT A REAL PREDICTION", same meaning as v0);
    the other 11 keys stay byte-identical.
    """
    v0 = load_safety_texts("v0")
    v1 = load_text_set()
    assert v1.version == "safety_texts.v1"
    assert v1.languages == ("en", "vi")
    assert v1.sha256 and len(v1.sha256) == 64
    for key in REQUIRED_V0_KEYS:
        if key == "synthetic_watermark":
            assert v1.as_dict("en")[key] == "SYNTHETIC MODEL — NOT A REAL PREDICTION."
            assert v1.as_dict("vi")[key] == "MÔ HÌNH TỔNG HỢP — KHÔNG PHẢI DỰ ĐOÁN THẬT."
            continue
        assert v1.as_dict("en")[key] == v0.as_dict("en")[key]
        assert v1.as_dict("vi")[key] == v0.as_dict("vi")[key]
    assert set(v1.task_ids) == {"synthetic_task", "tcga_nsclc_luad_lusc"}
    assert v1.get("tasks.tcga_nsclc_luad_lusc.class_display.LUAD", "en") == "Lung adenocarcinoma (LUAD)"
    assert v1.get("tasks.synthetic_task.class_display.synthetic_b", "en") == "Synthetic class B"
    assert "encoder_note_generic" in v1.keys()
    assert v1.review_status("en") == "SOURCE"
    assert v1.review_status("vi") == "unverified"
    assert set(v1.unverified_keys("vi")) == set(v1.keys())
    assert v1.unverified_keys("en") == []
    flat = load_texts("en")
    assert flat["banner"] == v1.get("banner", "en")
    assert "LUAD" in v1.get("scope_note", "en", class_list="LUAD, LUSC")
    with pytest.raises(safety_texts.SafetyTextsError):
        v1.get("scope_note", "en")
    with pytest.raises(safety_texts.SafetyTextsError):
        v1.get("no.such.key", "en")
