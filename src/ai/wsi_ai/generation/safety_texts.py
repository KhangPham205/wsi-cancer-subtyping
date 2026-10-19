"""Backend-owned, versioned safety texts (D-45, XAI-05, R-21).

One source for the scope statement, confidence label, heatmap caption and banner shown by the
Screening tab, the Insight and the PDF.  The texts live in a packaged data file,
``wsi_ai/generation/texts/safety_texts.<version>.yaml``, written in JSON-compatible YAML so the
frontend tests can read the very same file with ``JSON.parse``.

stdlib + PyYAML only (``yaml.safe_load``; never ``yaml.load``): importing this module must not
import torch.  Phase 13 extends this loader and keeps every v0 key, name and meaning.

Authoring rules (D-37): after removing the file's ``allowed_negations[lang]`` fragments no authored
text may contain diagnostic, detection, severity, stage, risk or certainty wording.  The VI texts
are drafts and stay ``UNVERIFIED`` until a native clinical review (D-44).
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from importlib import resources
from typing import Any, Mapping

import yaml

SAFETY_TEXTS_SCHEMA = "safety-texts/0"
LANGUAGES = ("en", "vi")

#: The 12 v0 keys in Phase 13's v1 dotted spelling, so v0 -> v1 needs no rename (D-45).
REQUIRED_V0_KEYS: tuple[str, ...] = (
    "banner",
    "scope_note",
    "confidence_label",
    "confidence_note",
    "model_confidence_meaning.uncalibrated",
    "model_confidence_meaning.calibrated",
    "heatmap_note",
    "heatmap_caption",
    "contribution_note",
    "gallery_note",
    "encoder_note_imagenet",
    "synthetic_watermark",
)

#: D-37 forbidden-term definitions, shared by the content tests and later API tests.  After the file's
#: ``allowed_negations[lang]`` fragments are removed, no authored text may match them.
FORBIDDEN_EN_PATTERN = re.compile(
    r"\b(diagnos\w*|detected|severity|severe|stag(e|ing)|risk|certain\w*)\b", re.IGNORECASE
)
#: The VI list is itself UNVERIFIED (D-44); compare against lower-cased NFC text.
FORBIDDEN_VI_TERMS: tuple[str, ...] = ("chẩn đoán", "giai đoạn", "mức độ nặng", "nguy cơ")

_VERSION_RE = re.compile(r"^v[0-9]+$")


class SafetyTextsError(ValueError):
    """The safety texts file is missing/invalid, or a lookup/interpolation failed."""


class _StrictVars(dict):
    """``str.format_map`` mapping that raises :class:`SafetyTextsError` for a missing variable."""

    def __init__(self, key: str, values: Mapping[str, Any]) -> None:
        super().__init__(values)
        self._key = key

    def __missing__(self, name: str) -> Any:
        raise SafetyTextsError(f"safety text {self._key!r} needs the variable {name!r}")


def _is_nfc(value: str) -> bool:
    return unicodedata.is_normalized("NFC", value)


def _nonempty_str(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SafetyTextsError(f"{where} must be a non-empty string")
    if not _is_nfc(value):
        raise SafetyTextsError(f"{where} is not NFC-normalised")
    return value


def _string_list(value: Any, where: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise SafetyTextsError(f"{where} must be a list of strings")
    return tuple(_nonempty_str(item, f"{where}[{i}]") for i, item in enumerate(value))


class SafetyTexts:
    """A validated, immutable view of one packaged safety-texts file."""

    def __init__(self, data: Mapping[str, Any], raw: bytes, *, expect_v0_keys: bool) -> None:
        if not isinstance(data, Mapping):
            raise SafetyTextsError("safety texts file must hold a mapping at the top level")
        if data.get("schema_version") != SAFETY_TEXTS_SCHEMA:
            raise SafetyTextsError(f"schema_version must be {SAFETY_TEXTS_SCHEMA!r}")
        self._version = _nonempty_str(data.get("texts_version"), "texts_version")

        review = data.get("review")
        if not isinstance(review, Mapping) or not isinstance(review.get("vi"), str):
            raise SafetyTextsError("review.vi must be a status string")
        self._review: dict[str, Any] = {
            "status": review["vi"],
            "reviewer": review.get("reviewer"),
            "reviewed_at": review.get("reviewed_at"),
        }

        texts = data.get("texts")
        if not isinstance(texts, Mapping) or not texts:
            raise SafetyTextsError("texts must be a non-empty mapping")
        if expect_v0_keys and set(texts) != set(REQUIRED_V0_KEYS):
            missing = sorted(set(REQUIRED_V0_KEYS) - set(texts))
            extra = sorted(set(texts) - set(REQUIRED_V0_KEYS))
            raise SafetyTextsError(f"v0 texts must hold exactly the 12 keys; missing={missing} extra={extra}")
        parsed: dict[str, dict[str, str]] = {}
        for key, entry in texts.items():
            if not isinstance(key, str) or not isinstance(entry, Mapping):
                raise SafetyTextsError(f"texts entry {key!r} must map a key to {{en, vi}}")
            if set(entry) != set(LANGUAGES):
                raise SafetyTextsError(f"texts.{key} must hold exactly {list(LANGUAGES)}")
            parsed[key] = {lang: _nonempty_str(entry[lang], f"texts.{key}.{lang}") for lang in LANGUAGES}
        self._texts = parsed

        self._negations = self._lang_lists(data, "allowed_negations")
        self._data_terms = self._lang_lists(data, "allowed_data_terms")
        for pattern in self._data_terms["en"] + self._data_terms["vi"]:
            try:
                re.compile(pattern)
            except re.error as exc:
                raise SafetyTextsError(f"allowed_data_terms holds an invalid regex: {exc}") from exc
        self._sha256 = hashlib.sha256(raw).hexdigest()[:16]

    @staticmethod
    def _lang_lists(data: Mapping[str, Any], name: str) -> dict[str, tuple[str, ...]]:
        block = data.get(name)
        if not isinstance(block, Mapping) or set(block) != set(LANGUAGES):
            raise SafetyTextsError(f"{name} must hold exactly {list(LANGUAGES)}")
        return {lang: _string_list(block[lang], f"{name}.{lang}") for lang in LANGUAGES}

    @staticmethod
    def _check_lang(lang: str) -> str:
        if lang not in LANGUAGES:
            raise SafetyTextsError(f"lang must be one of {list(LANGUAGES)}, got {lang!r}")
        return lang

    @property
    def version(self) -> str:
        return self._version

    @property
    def sha256(self) -> str:
        """First 16 hex characters of the sha256 of the file bytes (ETag / audit, D-12, D-46)."""
        return self._sha256

    def keys(self) -> tuple[str, ...]:
        return tuple(sorted(self._texts))

    def get(self, key: str, lang: str, **variables: Any) -> str:
        """Return the text, interpolating ``{name}`` variables; strict about every input."""
        self._check_lang(lang)
        if key not in self._texts:
            raise SafetyTextsError(f"unknown safety text key {key!r}")
        template = self._texts[key][lang]
        try:
            return template.format_map(_StrictVars(key, variables))
        except SafetyTextsError:
            raise
        except (IndexError, ValueError, AttributeError, KeyError) as exc:
            raise SafetyTextsError(f"safety text {key!r} could not be formatted: {exc}") from exc

    def as_dict(self, lang: str) -> dict[str, str]:
        """``{key: template}`` for one language, keys sorted, placeholders left uninterpolated."""
        self._check_lang(lang)
        return {key: self._texts[key][lang] for key in self.keys()}

    def review_status(self, lang: str) -> str:
        """EN is the source language (``SOURCE``); VI carries ``review.vi`` from the file."""
        self._check_lang(lang)
        return "SOURCE" if lang == "en" else str(self._review["status"])

    def review(self) -> dict[str, Any]:
        """The VI review record ``{status, reviewer, reviewed_at}`` (a copy)."""
        return dict(self._review)

    def unverified_keys(self, lang: str) -> list[str]:
        """Sorted keys whose ``lang`` text is not reviewed; only VI can be unverified."""
        self._check_lang(lang)
        if lang == "vi" and self.review_status("vi") != "REVIEWED":
            return list(self.keys())
        return []

    def allowed_negations(self, lang: str) -> tuple[str, ...]:
        """Negation fragments removed before the D-37 forbidden-term check."""
        return self._negations[self._check_lang(lang)]

    def allowed_data_terms(self, lang: str) -> tuple[str, ...]:
        """Regexes for data the phase does not author (card fields, disclaimer), D-37."""
        return self._data_terms[self._check_lang(lang)]


def load_safety_texts(version: str = "v0") -> SafetyTexts:
    """Load ``safety_texts.<version>.yaml`` from the installed package and validate it."""
    if not isinstance(version, str) or not _VERSION_RE.match(version):
        raise SafetyTextsError(f"version must look like 'v0', got {version!r}")
    resource = resources.files("wsi_ai.generation") / "texts" / f"safety_texts.{version}.yaml"
    try:
        raw = resource.read_bytes()
    except (FileNotFoundError, OSError) as exc:
        raise SafetyTextsError(f"safety texts {version!r} are not packaged") from exc
    try:
        data = yaml.safe_load(raw.decode("utf-8"))
    except (UnicodeDecodeError, yaml.YAMLError) as exc:
        raise SafetyTextsError(f"safety texts {version!r} could not be parsed: {exc}") from exc
    return SafetyTexts(data, raw, expect_v0_keys=(version == "v0"))
