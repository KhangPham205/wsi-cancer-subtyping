"""Safety texts v0 (10-05, D-45): packaged file, strict loader, content rules."""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import string
import subprocess
import sys
import unicodedata
from importlib import resources
from pathlib import Path

import pytest
import yaml

from wsi_ai.generation.safety_texts import (
    FORBIDDEN_EN_PATTERN,
    FORBIDDEN_VI_TERMS,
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


AI_ROOT = Path(__file__).resolve().parents[1]
PIPELINE_PY = AI_ROOT / "wsi_ai" / "inference" / "pipeline.py"
LANGS = ("en", "vi")


def _strip_negations(text: str, fragments) -> str:
    # Longest fragment first so a short fragment never breaks a longer one.
    for fragment in sorted(fragments, key=len, reverse=True):
        text = re.sub(re.escape(fragment), " ", text, flags=re.IGNORECASE)
    return text


def _template_variables(template: str) -> list[str]:
    return [name for _, name, _, _ in string.Formatter().parse(template) if name]


def test_en_vi_parity():
    texts = load_safety_texts()
    for key in texts.keys():
        for lang in LANGS:
            assert texts.as_dict(lang)[key].strip()
    en, vi = texts.as_dict("en"), texts.as_dict("vi")
    assert list(en) == list(vi) == sorted(REQUIRED_V0_KEYS)
    # Placeholders must line up between the languages so one call renders both.
    for key in en:
        assert sorted(_template_variables(en[key])) == sorted(_template_variables(vi[key])), key


def test_vi_marked_unverified():
    texts = load_safety_texts()
    assert texts.review_status("vi") == "UNVERIFIED"
    assert texts.review_status("en") == "SOURCE"
    assert texts.unverified_keys("vi") == sorted(REQUIRED_V0_KEYS)
    assert texts.unverified_keys("en") == []


def test_sha_stable():
    first, second = load_safety_texts(), load_safety_texts()
    raw = (resources.files("wsi_ai.generation") / "texts" / "safety_texts.v0.yaml").read_bytes()
    expected = hashlib.sha256(raw).hexdigest()[:16]
    assert first.sha256 == second.sha256 == expected
    assert re.fullmatch(r"[0-9a-f]{16}", first.sha256)


def test_nfc():
    texts = load_safety_texts()
    values = [texts.as_dict(lang)[key] for key in texts.keys() for lang in LANGS]
    for lang in LANGS:
        values += list(texts.allowed_negations(lang)) + list(texts.allowed_data_terms(lang))
    assert values
    for value in values:
        assert value == unicodedata.normalize("NFC", value), value
    assert _file_text() == unicodedata.normalize("NFC", _file_text())


def test_forbidden_terms_only_negated():
    texts = load_safety_texts()
    assert FORBIDDEN_EN_PATTERN.flags & re.IGNORECASE
    # The shared definitions are the D-37 ones.
    assert FORBIDDEN_VI_TERMS == ("chẩn đoán", "giai đoạn", "mức độ nặng", "nguy cơ")
    for lang in LANGS:
        assert texts.allowed_negations(lang), lang
    for key in texts.keys():
        for lang in LANGS:
            template = texts.as_dict(lang)[key]
            remaining = _strip_negations(template, texts.allowed_negations(lang))
            if lang == "en":
                assert FORBIDDEN_EN_PATTERN.search(remaining) is None, (key, remaining)
            else:
                lowered = remaining.lower()
                for term in FORBIDDEN_VI_TERMS:
                    assert term not in lowered, (key, term, remaining)
            # UI-SPEC E-1: a variable name is part of the contract and never a forbidden word.
            for name in _template_variables(template):
                assert FORBIDDEN_EN_PATTERN.search(name) is None, (key, name)
                assert all(term not in name for term in FORBIDDEN_VI_TERMS), (key, name)


def test_forbidden_terms_negation_is_necessary():
    # Guard against a vacuous check: the patterns do catch the un-negated wording.
    assert FORBIDDEN_EN_PATTERN.search("Model-predicted diagnosis")
    assert FORBIDDEN_EN_PATTERN.search("tumour stage and RISK")
    assert FORBIDDEN_EN_PATTERN.search("Cancer detected")
    assert FORBIDDEN_EN_PATTERN.search("certainty")
    assert FORBIDDEN_EN_PATTERN.search("Model-predicted subtype") is None
    assert any(term in "giai đoạn" for term in FORBIDDEN_VI_TERMS)


def _pipeline_disclaimer() -> str:
    tree = ast.parse(PIPELINE_PY.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "DISCLAIMER" for t in node.targets):
            value = ast.literal_eval(node.value)
            assert isinstance(value, str)
            return value
    raise AssertionError("DISCLAIMER not found in pipeline.py")


def test_allowed_data_terms_include_pipeline_disclaimer():
    texts = load_safety_texts()
    disclaimer = _pipeline_disclaimer()
    patterns = texts.allowed_data_terms("en")
    assert re.escape(disclaimer) in patterns
    assert any(re.fullmatch(p, disclaimer) for p in patterns)
    assert any(re.search(p, "H&E diagnostic slides") for p in patterns)
    assert any(re.search(p, "diagnostic (DX, FFPE) slides") for p in patterns)
    assert any(re.search(p, "the diagnostic FFPE task") for p in patterns)
    assert texts.allowed_data_terms("vi") == ()


def test_import_is_torch_free():
    code = (
        "import sys; from wsi_ai.generation.safety_texts import load_safety_texts; "
        "load_safety_texts(); "
        "bad = [m for m in ('torch', 'timm', 'transformers', 'qdrant_client') if m in sys.modules]; "
        "assert not bad, f'heavy import: {bad}'"
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + existing if existing else "")
    result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120, check=False)
    assert result.returncode == 0, result.stderr[-2000:]
