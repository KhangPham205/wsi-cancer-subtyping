"""Glossary schema ``glossary/1.0``: the only glossary model (D-16, 13 D-24).

File ``knowledge/glossary/nsclc_terms.en-vi.yaml``::

    schema: glossary/1.0
    glossary_version: gloss_v1
    review: {status: UNVERIFIED, reviewer: null, reviewed_at: null}
    terms: [{id, en, vi, en_variants: [], vi_variants: [], kind}]

``kind`` is one of :data:`GLOSSARY_KINDS`. Every string is NFC, ids and ``vi``
values are unique, and every string is at most 300 characters (the KB-01 rule).
Phase 13's ``load_glossary`` wraps :func:`load_glossary_file`; the glossary is not
indexed in v1.

Pydantic ``extra="forbid", frozen=True``; stdlib plus pydantic, PyYAML and
:mod:`wsi_ai.text.normalize` only; API-safe.
"""

from __future__ import annotations

import unicodedata
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from wsi_ai.knowledge._yaml import load_strict
from wsi_ai.knowledge.errors import RegistryError, RegistryIssue
from wsi_ai.text.normalize import nfc

#: Term kinds (D-16).
GLOSSARY_KINDS = (
    "subtype",
    "histology",
    "marker",
    "molecular_test",
    "procedure",
    "specialist",
    "care_step",
    "general",
)

GlossaryKind = Literal[
    "subtype",
    "histology",
    "marker",
    "molecular_test",
    "procedure",
    "specialist",
    "care_step",
    "general",
]

ReviewStatus = Literal["UNVERIFIED", "STUDENT_REVIEWED", "CLINICIAN_REVIEWED"]

_MAX_CHARS = 300


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class GlossaryReview(_Model):
    """Review state of the glossary file."""

    status: ReviewStatus
    reviewer: str | None = None
    reviewed_at: str | None = None


class GlossaryTerm(_Model):
    """One EN↔VI term."""

    id: Annotated[str, Field(min_length=1)]
    en: Annotated[str, Field(min_length=1)]
    vi: Annotated[str, Field(min_length=1)]
    en_variants: tuple[str, ...] = ()
    vi_variants: tuple[str, ...] = ()
    kind: GlossaryKind


class GlossaryFile(_Model):
    """Schema ``glossary/1.0``."""

    schema: Literal["glossary/1.0"]
    glossary_version: Annotated[str, Field(pattern=r"^gloss_v\d+$")]
    review: GlossaryReview
    terms: tuple[GlossaryTerm, ...]


def _issue(code: str, detail: str) -> RegistryIssue:
    return RegistryIssue(code, None, detail)


def _collect_strings_list(node: Any) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []

    def walk(value: Any) -> None:
        if isinstance(value, str):
            found.append(("", value))
        elif isinstance(value, dict):
            for v in value.values():
                walk(v)
        elif isinstance(value, (list, tuple)):
            for v in value:
                walk(v)

    walk(node)
    return found


def load_glossary_file(path: Path | str) -> GlossaryFile:
    """Load and validate the glossary file at *path*.

    Raises :class:`RegistryError` (exit 2) for unreadable files, schema
    violations, non-NFC strings, duplicate ids or ``vi`` values, and strings
    longer than 300 NFC code points.
    """
    target = Path(path)
    label = target.name or "glossary"
    try:
        raw = target.read_bytes()
    except OSError:
        raise RegistryError([_issue("glossary_unreadable", label)]) from None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise RegistryError([_issue("glossary_unreadable", label)]) from None
    try:
        data = load_strict(text, origin=label)
    except RegistryError as exc:
        raise RegistryError(
            [_issue("glossary_invalid", i.detail) for i in exc.issues]
        ) from None
    try:
        loaded = GlossaryFile.model_validate(data)
    except ValidationError as exc:
        raise RegistryError(
            [_issue("glossary_invalid", f"{label}:/{str(err['loc'][0])}") for err in exc.errors()]
            or [_issue("glossary_invalid", label)]
        ) from None
    problems: list[RegistryIssue] = []
    strings = _collect_strings_list(loaded.model_dump(mode="python"))
    for _, text_value in strings:
        if unicodedata.normalize("NFC", text_value) != text_value:
            problems.append(_issue("glossary_not_nfc", f"{label}:/terms"))
            break
    for _, text_value in strings:
        if len(nfc(text_value)) > _MAX_CHARS:
            problems.append(_issue("glossary_too_long", f"{label}:/terms"))
            break
    seen_ids: set[str] = set()
    for term in loaded.terms:
        if term.id in seen_ids:
            problems.append(_issue("glossary_duplicate_id", f"{label}:/terms/{term.id}"))
            break
        seen_ids.add(term.id)
    seen_vi: set[str] = set()
    for term in loaded.terms:
        if term.vi in seen_vi:
            problems.append(_issue("glossary_duplicate_vi", f"{label}:/terms"))
            break
        seen_vi.add(term.vi)
    if problems:
        raise RegistryError(problems)
    return loaded
