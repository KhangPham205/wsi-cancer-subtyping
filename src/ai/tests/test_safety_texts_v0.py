"""Safety texts v0 (10-05, D-45): packaged file, strict loader, content rules."""

from __future__ import annotations

import json
from importlib import resources

import pytest
import yaml

from wsi_ai.generation.safety_texts import (
    REQUIRED_V0_KEYS,
    SAFETY_TEXTS_SCHEMA,
    SafetyTextsError,
    load_safety_texts,
)


def _file_text() -> str:
    path = resources.files("wsi_ai.generation") / "texts" / "safety_texts.v0.yaml"
    return path.read_text(encoding="utf-8")


def test_schema_and_required_keys():
    texts = load_safety_texts("v0")
    assert SAFETY_TEXTS_SCHEMA == "safety-texts/0"
    assert texts.version == "texts-0.1.0"
    assert len(REQUIRED_V0_KEYS) == 12
    assert texts.keys() == tuple(sorted(REQUIRED_V0_KEYS))
    assert "model_confidence_meaning.uncalibrated" in texts.keys()
    assert "model_confidence_meaning.calibrated" in texts.keys()
    assert "encoder_note_imagenet" in texts.keys()


def test_get_interpolation_and_missing_var_error():
    texts = load_safety_texts()
    rendered = texts.get("scope_note", "en", class_list="LUAD and LUSC")
    assert rendered.startswith("This model only distinguishes LUAD and LUSC.")
    assert "{" not in rendered
    assert "LUAD và LUSC" in texts.get("scope_note", "vi", class_list="LUAD và LUSC")
    with pytest.raises(SafetyTextsError):
        texts.get("scope_note", "en")
    with pytest.raises(SafetyTextsError):
        texts.get("no_such_key", "en")
    with pytest.raises(SafetyTextsError):
        texts.get("banner", "fr")
    with pytest.raises(SafetyTextsError):
        load_safety_texts("../v0")
    with pytest.raises(SafetyTextsError):
        load_safety_texts("v99")


def test_v0_file_is_json_compatible_yaml():
    text = _file_text()
    assert json.loads(text) == yaml.safe_load(text)
