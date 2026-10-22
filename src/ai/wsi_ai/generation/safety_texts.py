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


#: The D-42 v1 file header (``texts/1.0``; one file per language).
TEXTS_SCHEMA = "texts/1.0"

#: The v1 set name and version (Phase 15's ``report_ui`` joins as a second set).
TEXT_SET_NAME = "safety_texts"
TEXT_SET_VERSION = "safety_texts.v1"


def _flatten_texts(node: Any, prefix: str, out: dict[str, str]) -> None:
    """Flatten nested ``texts`` into dotted keys; leaves must be NFC strings."""
    if isinstance(node, dict):
        if not node:
            raise SafetyTextsError(f"texts.{prefix or '<root>'} must be a non-empty mapping")
        for key, value in node.items():
            if not isinstance(key, str) or not key or "." in key:
                raise SafetyTextsError(f"texts key {key!r} must be a non-empty dotted segment")
            _flatten_texts(value, f"{prefix}.{key}" if prefix else key, out)
        return
    if not isinstance(node, str) or not node.strip():
        raise SafetyTextsError(f"texts.{prefix} must be a non-empty string")
    if not _is_nfc(node):
        raise SafetyTextsError(f"texts.{prefix} is not NFC-normalised")
    out[prefix] = node


class TextSet:
    """A validated, immutable view of one versioned text set (all languages).

    Files are ``texts/<name>.<short-version>.<lang>.yaml`` in the D-42
    ``texts/1.0`` shape (nested texts addressed by dotted keys).  ``sha256``
    covers both language files.  Only ``safety_texts`` enters the identity;
    Phase 15 adds ``report_ui`` as a second set.
    """

    def __init__(self, name: str, version: str, per_lang: dict[str, tuple[dict[str, Any], bytes]]) -> None:
        if set(per_lang) != set(LANGUAGES):
            raise SafetyTextsError(f"text set {name!r} must hold exactly {list(LANGUAGES)}")
        self._name = name
        self._version = version
        self._texts: dict[str, dict[str, str]] = {}
        self._negations: dict[str, tuple[str, ...]] = {}
        self._data_terms: dict[str, tuple[str, ...]] = {}
        self._review: dict[str, str] = {}
        raws: list[bytes] = []
        for lang in LANGUAGES:
            data, raw = per_lang[lang]
            raws.append(raw)
            self._check_file(name, version, lang, data)
            flat: dict[str, str] = {}
            _flatten_texts(data["texts"], "", flat)
            self._texts[lang] = flat
            self._negations[lang] = _string_list(data.get("allowed_negations", []), f"{name}.{lang}.allowed_negations")
            self._data_terms[lang] = _string_list(data.get("allowed_data_terms", []), f"{name}.{lang}.allowed_data_terms")
            for pattern in self._data_terms[lang]:
                try:
                    re.compile(pattern)
                except re.error as exc:
                    raise SafetyTextsError(f"{name}.{lang}.allowed_data_terms holds an invalid regex: {exc}") from exc
            status = data.get("review_status")
            if status not in ("unverified", "reviewed"):
                raise SafetyTextsError(f"{name}.{lang}.review_status must be 'unverified' or 'reviewed'")
            self._review[lang] = str(status)
        en_keys = set(self._texts["en"])
        vi_keys = set(self._texts["vi"])
        if en_keys != vi_keys:
            missing = sorted(en_keys - vi_keys)
            extra = sorted(vi_keys - en_keys)
            raise SafetyTextsError(f"{name!r} en/vi key parity failed; missing={missing} extra={extra}")
        self._sha256 = hashlib.sha256(b"".join(raws)).hexdigest()

    @staticmethod
    def _check_file(name: str, version: str, lang: str, data: Any) -> None:
        if not isinstance(data, dict):
            raise SafetyTextsError(f"{name}.{lang} must hold a mapping at the top level")
        if data.get("schema") != TEXTS_SCHEMA:
            raise SafetyTextsError(f"{name}.{lang}.schema must be {TEXTS_SCHEMA!r}")
        if data.get("set") != name:
            raise SafetyTextsError(f"{name}.{lang}.set must be {name!r}")
        if data.get("version") != version:
            raise SafetyTextsError(f"{name}.{lang}.version must be {version!r}")
        if data.get("language") != lang:
            raise SafetyTextsError(f"{name}.{lang}.language must be {lang!r}")
        if not isinstance(data.get("texts"), dict) or not data["texts"]:
            raise SafetyTextsError(f"{name}.{lang}.texts must be a non-empty mapping")

    @property
    def name(self) -> str:
        return self._name

    @property
    def version(self) -> str:
        return self._version

    @property
    def sha256(self) -> str:
        """sha256 over both language file bytes (identity input, D-51)."""
        return self._sha256

    @property
    def languages(self) -> tuple[str, ...]:
        return LANGUAGES

    def keys(self) -> tuple[str, ...]:
        return tuple(sorted(self._texts["en"]))

    def get(self, key: str, lang: str, **variables: Any) -> str:
        """Return the text, interpolating ``{name}`` variables; strict about every input."""
        self._check_lang(lang)
        try:
            template = self._texts[lang][key]
        except KeyError:
            raise SafetyTextsError(f"unknown text key {key!r}") from None
        try:
            return template.format_map(_StrictVars(key, variables))
        except SafetyTextsError:
            raise
        except (IndexError, ValueError, AttributeError, KeyError) as exc:
            raise SafetyTextsError(f"text {key!r} could not be formatted: {exc}") from exc

    def as_dict(self, lang: str) -> dict[str, str]:
        """``{dotted key: template}`` for one language, placeholders uninterpolated."""
        self._check_lang(lang)
        return dict(self._texts[lang])

    def review_status(self, lang: str) -> str:
        """EN is the source language (``SOURCE``); VI carries the file status."""
        self._check_lang(lang)
        return "SOURCE" if lang == "en" else self._review[lang]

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

    @property
    def task_ids(self) -> tuple[str, ...]:
        """Task ids with a ``tasks.<id>.scope`` entry, sorted (D-08 task check)."""
        ids = {key.split(".")[1] for key in self.keys() if key.startswith("tasks.") and key.count(".") >= 2}
        return tuple(sorted(ids))

    @staticmethod
    def _check_lang(lang: str) -> str:
        if lang not in LANGUAGES:
            raise SafetyTextsError(f"lang must be one of {list(LANGUAGES)}, got {lang!r}")
        return lang


class TextSetConflictError(SafetyTextsError):
    """A dotted key is defined in two text sets (14-02 D-32: startup error)."""


#: Text sets loadable by :func:`load_text_set` (14-02 D-32: Phase 14's
#: ``assistant_ui`` joins Phase 13's ``safety_texts``; Phase 15 appends its
#: report set here). Files are ``texts/<name>.v1.<lang>.yaml``.
TEXT_SET_NAMES: tuple[str, ...] = (TEXT_SET_NAME, "assistant_ui", "report_ui")


def load_text_set(name: str = TEXT_SET_NAME, version: str = "v1") -> TextSet:
    """Load both language files of one versioned text set and validate them."""
    if name not in TEXT_SET_NAMES:
        raise SafetyTextsError(f"unknown text set {name!r}")
    if not isinstance(version, str) or not _VERSION_RE.match(version):
        raise SafetyTextsError(f"version must look like 'v1', got {version!r}")
    per_lang: dict[str, tuple[dict[str, Any], bytes]] = {}
    for lang in LANGUAGES:
        resource = resources.files("wsi_ai.generation") / "texts" / f"{name}.{version}.{lang}.yaml"
        try:
            raw = resource.read_bytes()
        except (FileNotFoundError, OSError) as exc:
            raise SafetyTextsError(f"texts {name!r} {version!r} are not packaged") from exc
        try:
            data = yaml.safe_load(raw.decode("utf-8"))
        except (UnicodeDecodeError, yaml.YAMLError) as exc:
            raise SafetyTextsError(f"texts {name!r} {version!r} could not be parsed: {exc}") from exc
        per_lang[lang] = (data, raw)
    return TextSet(name, f"{name}.{version}", per_lang)


def check_text_sets_disjoint(*names: str) -> tuple[TextSet, ...]:
    """Load *names* and refuse when a dotted key is defined twice (D-32).

    Returns the loaded sets in order. Raises :class:`TextSetConflictError`
    naming the first duplicated key and both set names.
    """
    loaded = tuple(load_text_set(name) for name in names)
    seen: dict[str, str] = {}
    for text_set in loaded:
        for key in text_set.keys():
            if key in seen:
                raise TextSetConflictError(
                    f"text key {key!r} is defined in both {seen[key]!r} and {text_set.name!r}."
                )
            seen[key] = text_set.name
    return loaded


def load_texts(lang: str, sets: tuple[str, ...] = (TEXT_SET_NAME,)) -> dict[str, str]:
    """Flat ``{dotted key: template}`` for Phase 14's route (later sets win)."""
    if lang not in LANGUAGES:
        raise SafetyTextsError(f"lang must be one of {list(LANGUAGES)}, got {lang!r}")
    merged: dict[str, str] = {}
    for name in sets:
        merged.update(load_text_set(name).as_dict(lang))
    return merged


def load_v0_read_through() -> SafetyTexts:
    """Thin v0 read-through over the v1 set (D-42).

    v0 call sites (the Phase 10 route) keep working while reading
    ``safety_texts.v1``: the returned :class:`SafetyTexts` holds exactly
    the 12 v0 dotted keys with the v1 wording, the v1 per-language
    negation/data-term lists, and the v1 VI review status.  Its sha is the
    v1 both-file sha (truncated to 16 hex, like :class:`SafetyTexts`),
    so it never collides with the v0 file's sha.  No FastAPI or backend
    file changes here; Phase 14 D-32 re-sources the route.
    """
    text_set = load_text_set()
    per_lang_raw: dict[str, bytes] = {}
    per_lang_data: dict[str, dict[str, Any]] = {}
    for lang in LANGUAGES:
        resource = (
            resources.files("wsi_ai.generation")
            / "texts"
            / f"{TEXT_SET_NAME}.v1.{lang}.yaml"
        )
        try:
            raw = resource.read_bytes()
        except (FileNotFoundError, OSError) as exc:
            raise SafetyTextsError("texts 'safety_texts' 'v1' are not packaged") from exc
        try:
            data = yaml.safe_load(raw.decode("utf-8"))
        except (UnicodeDecodeError, yaml.YAMLError) as exc:
            raise SafetyTextsError(f"texts 'safety_texts' 'v1' could not be parsed: {exc}") from exc
        per_lang_raw[lang] = raw
        if not isinstance(data, dict):
            raise SafetyTextsError(f"safety_texts.{lang} must hold a mapping at the top level")
        per_lang_data[lang] = data
    flat = {lang: text_set.as_dict(lang) for lang in LANGUAGES}
    missing = [key for key in REQUIRED_V0_KEYS if key not in flat["en"]]
    if missing:
        raise SafetyTextsError(f"v1 set is missing v0 keys: {missing}")
    v0_data: dict[str, Any] = {
        "schema_version": SAFETY_TEXTS_SCHEMA,
        "texts_version": text_set.version,
        "review": {
            "vi": per_lang_data["vi"].get("review_status"),
            "reviewer": None,
            "reviewed_at": per_lang_data["vi"].get("review_record"),
        },
        "texts": {
            key: {"en": flat["en"][key], "vi": flat["vi"][key]} for key in REQUIRED_V0_KEYS
        },
        "allowed_negations": {
            lang: list(text_set.allowed_negations(lang)) for lang in LANGUAGES
        },
        "allowed_data_terms": {
            lang: list(text_set.allowed_data_terms(lang)) for lang in LANGUAGES
        },
    }
    return SafetyTexts(
        v0_data,
        per_lang_raw["en"] + per_lang_raw["vi"],
        expect_v0_keys=True,
    )


#: The suggested-questions file schema plus set/version (D-29).
SUGGESTED_QUESTIONS_SCHEMA = "suggested-questions/1.0"
SUGGESTED_QUESTIONS_SET = "suggested_questions"
SUGGESTED_QUESTIONS_VERSION = "suggested_questions.v1"

#: Suggested-question keys in order (REPORT-UI 5.3; paper examples first).
SUGGESTED_QUESTION_KEYS: tuple[str, ...] = (
    "next_steps",
    "tests",
    "subtype_meaning",
    "heatmap_meaning",
    "reliability",
    "specialist",
)


def load_suggested_questions(lang: str) -> list[dict[str, object]]:
    """Ordered ``[{key, text, unverified}]`` for Phase 14's route (D-29).

    Reads ``texts/suggested_questions.v1.yaml`` (schema
    ``suggested-questions/1.0``). Every VI string stays UNVERIFIED (Q-F).
    """
    if lang not in LANGUAGES:
        raise SafetyTextsError(f"lang must be one of {list(LANGUAGES)}, got {lang!r}")
    resource = (
        resources.files("wsi_ai.generation") / "texts" / "suggested_questions.v1.yaml"
    )
    try:
        raw = resource.read_bytes()
    except (FileNotFoundError, OSError) as exc:
        raise SafetyTextsError("suggested questions are not packaged") from exc
    try:
        data = yaml.safe_load(raw.decode("utf-8"))
    except (UnicodeDecodeError, yaml.YAMLError) as exc:
        raise SafetyTextsError(f"suggested questions could not be parsed: {exc}") from exc
    if not isinstance(data, dict):
        raise SafetyTextsError("suggested questions must hold a mapping at the top level")
    if data.get("schema") != SUGGESTED_QUESTIONS_SCHEMA:
        raise SafetyTextsError(f"suggested questions schema must be {SUGGESTED_QUESTIONS_SCHEMA!r}")
    if data.get("version") != SUGGESTED_QUESTIONS_VERSION:
        raise SafetyTextsError(f"suggested questions version must be {SUGGESTED_QUESTIONS_VERSION!r}")
    questions = data.get("questions")
    if not isinstance(questions, list) or not questions:
        raise SafetyTextsError("suggested questions.questions must be a non-empty list")
    out: list[dict[str, object]] = []
    for index, entry in enumerate(questions):
        where = f"suggested questions.questions[{index}]"
        if not isinstance(entry, dict):
            raise SafetyTextsError(f"{where} must be a mapping")
        key = entry.get("key")
        text = entry.get(lang)
        if not isinstance(key, str) or not key:
            raise SafetyTextsError(f"{where}.key must be a non-empty string")
        if not isinstance(text, str) or not text.strip():
            raise SafetyTextsError(f"{where}.{lang} must be a non-empty string")
        if not _is_nfc(text):
            raise SafetyTextsError(f"{where}.{lang} is not NFC-normalised")
        out.append({"key": key, "text": text, "unverified": lang == "vi"})
    keys = [entry["key"] for entry in out]
    if tuple(keys) != SUGGESTED_QUESTION_KEYS:
        raise SafetyTextsError(f"suggested question keys must be {list(SUGGESTED_QUESTION_KEYS)}, got {keys}")
    return out
