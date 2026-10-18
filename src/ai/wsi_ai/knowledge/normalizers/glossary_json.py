"""NCI glossary JSON normaliser: one ``term`` block per bundle term (KB-03, D-22).

The bundle is the canonical ``nci-glossary-bundle/1.0`` file staged by the
glossary API fetcher (``terms.json``); any other ``schema`` value raises
``unsupported_format``.  Each term becomes a block with
``section_path = ["NCI Dictionary of Cancer Terms", term_name]`` and text
``"{term}: {definition}"``; its topic and applicable labels come from the
matching ``api.terms`` registry item (:func:`term_overrides`), and a bundle term
with no registry item raises ``unknown_heading`` like any unreviewed section
(T-11-37).  Every emitted string is
:func:`~wsi_ai.text.normalize.clean_text`.

stdlib only.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence

from wsi_ai.knowledge.errors import NormalizationError
from wsi_ai.knowledge.normalizers.model import ParseResult, RawBlock
from wsi_ai.knowledge.registry import SourceEntry
from wsi_ai.text.normalize import clean_text

#: The bundle schema staged by ``fetch.fetch_glossary`` (fetch.py ``GLOSSARY_SCHEMA``).
GLOSSARY_BUNDLE_SCHEMA = "nci-glossary-bundle/1.0"

#: First element of every glossary term section path (D-22).
GLOSSARY_SECTION = "NCI Dictionary of Cancer Terms"


def term_overrides(entry: SourceEntry) -> dict[str, tuple[str, tuple[str, ...]]]:
    """Map each ``api.terms`` name to its ``(topic, applicable_labels)``.

    Keys are the :func:`~wsi_ai.text.normalize.clean_text` names, so the bundle
    lookup below compares cleaned forms on both sides (the D-23 rule).  An item
    without explicit labels falls back to the entry's
    ``default_applicable_labels``, the same fallback :mod:`sections` uses.
    """
    if entry.api is None:
        return {}
    overrides: dict[str, tuple[str, tuple[str, ...]]] = {}
    for item in entry.api.terms:
        labels: Sequence[str] | None = item.applicable_labels
        if labels is None:
            labels = entry.default_applicable_labels or ()
        overrides[clean_text(item.term)] = (item.topic, tuple(labels))
    return overrides


def parse_glossary_bundle(raw: bytes, entry: SourceEntry) -> ParseResult:
    """Parse one ``nci-glossary-bundle/1.0`` bundle into ``term`` rows."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise NormalizationError(
            "parse_error", reason="parse_error", detail="not_utf8"
        ) from None
    try:
        bundle = json.loads(text)
    except ValueError:
        raise NormalizationError(
            "parse_error", reason="parse_error", detail="not_json"
        ) from None
    if not isinstance(bundle, Mapping) or bundle.get("schema") != GLOSSARY_BUNDLE_SCHEMA:
        schema = bundle.get("schema") if isinstance(bundle, Mapping) else None
        raise NormalizationError(
            "unsupported_format", reason="unsupported_format", detail=str(schema)
        )
    terms = bundle.get("terms", [])
    if not isinstance(terms, list):
        raise NormalizationError(
            "parse_error", reason="parse_error", detail="terms_not_a_list"
        )
    overrides = term_overrides(entry)
    blocks: list[RawBlock] = []
    for term in terms:
        if not isinstance(term, Mapping):
            raise NormalizationError(
                "parse_error", reason="parse_error", detail="term_not_an_object"
            )
        raw_name = term.get("term_name", "")
        name = clean_text(str(raw_name))
        definition = clean_text(str(term.get("definition_text", "")))
        if name not in overrides:
            raise NormalizationError(
                "unknown_heading",
                reason="unknown_heading",
                detail=f"{GLOSSARY_SECTION} > {name or raw_name}",
            )
        blocks.append(
            RawBlock((GLOSSARY_SECTION, name), "term", clean_text(f"{name}: {definition}"))
        )
    return ParseResult(blocks=blocks, dropped={}, stats={})
