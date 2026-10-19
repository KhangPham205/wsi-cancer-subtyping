"""Source attribution resolvers over registry snapshots (D-45).

:class:`RegistrySnapshotResolver` reads the index ``sources.json`` in Phase
11's ``sources-snapshot/1.0`` shape; :class:`FixtureResolver` is the same
resolver over the packaged ``testing/sources_snapshot.synthetic.json``.
Nothing comes from LLM text.

Rules (CORPUS §6.6): ``credit_line`` is always shown; ``translation_notice``
only for ``vi`` answers; ``as_at`` from ``retrieved_at`` when
``as_at_required``; ``snippet`` is the verbatim chunk text only when
``display_excerpt`` and the entry ``display_allowed`` are both truthy, else
withheld as ``grounding_only`` (never translated); ``notice_required``
``display_translation`` maps to boolean true plus a non-null
``translation_notice``; ``citation`` comes from the registry template with the
pack text as fallback; ``url`` is kept only when ``https://``.

Only stdlib; importing this module must not import torch.  Snapshots are
read as plain mappings (duck-typed) — the Phase 11 registry models are never
imported here.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from importlib import resources
from typing import Any, Literal, Mapping, Protocol, runtime_checkable

__all__ = [
    "LICENCE_LABELS",
    "FixtureResolver",
    "RegistrySnapshotResolver",
    "SourceAttribution",
    "format_as_at",
    "resolve_citation",
    "select_snippet",
]

#: Licence id → display label (CORPUS §6.6; unknown ids render as themselves).
LICENCE_LABELS: dict[str, str] = {
    "LicenseRef-NCI-free-of-copyright": "NCI (free of copyright)",
    "LicenseRef-CDC-public-domain": "CDC (public domain)",
    "CC-BY-4.0": "CC BY 4.0",
    "CC-BY-NC-4.0": "CC BY-NC 4.0",
    "CC-BY-NC-ND-4.0": "CC BY-NC-ND 4.0",
    "OGL-UK-3.0": "OGL UK 3.0",
    "LicenseRef-VN-IPL-Art15": "VN IPL Art. 15",
    "LicenseRef-proprietary": "Proprietary",
    "MIT": "MIT",
    "LicenseRef-synthetic-test-fixture": "Test fixture — not medical guidance",
    "LicenseRef-first-party": "First-party project statement",
}


def format_as_at(retrieved_at: str | None) -> str | None:
    """``DD/MM/YYYY`` from an ISO ``retrieved_at``, or None when absent/broken."""
    if not isinstance(retrieved_at, str) or len(retrieved_at) < 10:
        return None
    date = retrieved_at[:10]
    parts = date.split("-")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        return None
    year, month, day = parts
    return f"{day}/{month}/{year}"


@dataclass(frozen=True)
class SourceAttribution:
    """The resolved attribution of one source (all display rules applied)."""

    title: str
    publisher: str
    url: str | None
    language: str | None
    licence_id: str
    licence_label: str
    licence_url: str | None
    display_excerpt: bool
    display_translation: bool
    citation_template: str | None
    credit_line: str
    translation_notice: str | None
    no_endorsement: str | None
    as_at_required: bool
    as_at: str | None
    jurisdiction: str | None
    retrieved_at: str | None
    source_version: str | None


@runtime_checkable
class AttributionResolver(Protocol):
    """Resolve one source id to its attribution."""

    def get(self, source_id: str) -> SourceAttribution: ...  # pragma: no cover


def _str_or_none(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


class RegistrySnapshotResolver:
    """Attribution over a ``sources-snapshot/1.0`` mapping (D-45)."""

    def __init__(self, snapshot: Mapping[str, Any]) -> None:
        sources = snapshot.get("sources")
        if not isinstance(sources, Mapping) or not sources:
            raise ValueError("snapshot must hold a non-empty sources mapping.")
        self._sources = sources

    def get(self, source_id: str) -> SourceAttribution:
        """Resolve *source_id*; ``KeyError`` for an unknown id."""
        entry = self._sources[source_id]
        if not isinstance(entry, Mapping):
            raise KeyError(source_id)
        licence = entry.get("licence") if isinstance(entry.get("licence"), Mapping) else {}
        assert isinstance(licence, Mapping)
        licence_id = str(licence.get("id") or "unknown")
        permissions = licence.get("permissions") if isinstance(licence.get("permissions"), Mapping) else {}
        assert isinstance(permissions, Mapping)
        display_excerpt = permissions.get("display_excerpt")
        excerpt_allowed = display_excerpt is True or display_excerpt == "notice_required"
        entry_allowed = entry.get("display_allowed")
        translation = permissions.get("display_translation")
        display_translation = translation is True or translation == "notice_required"
        attribution = entry.get("attribution") if isinstance(entry.get("attribution"), Mapping) else {}
        assert isinstance(attribution, Mapping)
        title = _str_or_none(entry.get("title")) or source_id
        publisher = _str_or_none(entry.get("publisher")) or "Unknown publisher"
        url = _str_or_none(entry.get("url"))
        if url is not None and not url.startswith("https://"):
            url = None
        credit_line = _str_or_none(attribution.get("credit_line")) or f"{title} — {publisher}"
        translation_notice = _str_or_none(attribution.get("translation_notice"))
        if display_translation and translation == "notice_required" and translation_notice is None:
            translation_notice = "Translation of the source excerpt; see the original."
        as_at_required = attribution.get("as_at_required") is True
        retrieved_at = _str_or_none(entry.get("retrieved_at"))
        return SourceAttribution(
            title=title,
            publisher=publisher,
            url=url,
            language=_str_or_none(entry.get("language")),
            licence_id=licence_id,
            licence_label=LICENCE_LABELS.get(licence_id, licence_id),
            licence_url=_str_or_none(licence.get("url")),
            display_excerpt=excerpt_allowed and entry_allowed is True,
            display_translation=display_translation,
            citation_template=_str_or_none(attribution.get("citation")),
            credit_line=credit_line,
            translation_notice=translation_notice,
            no_endorsement=_str_or_none(attribution.get("no_endorsement")),
            as_at_required=as_at_required,
            as_at=format_as_at(retrieved_at) if as_at_required else None,
            jurisdiction=_str_or_none(entry.get("jurisdiction")),
            retrieved_at=retrieved_at,
            source_version=_str_or_none(entry.get("source_version")),
        )


def select_snippet(
    attribution: SourceAttribution, chunk_text: str
) -> tuple[str | None, Literal["grounding_only"] | None]:
    """The rendered ``(snippet, snippet_withheld)`` pair for one chunk (D-45).

    The verbatim chunk text is shown only when the entry allows excerpts
    and the licence allows display; otherwise the snippet is withheld as
    ``grounding_only``.  It is never translated, which satisfies
    ``display_translation: false``.  Exactly one of the pair is non-null.
    """
    if attribution.display_excerpt and chunk_text:
        return chunk_text, None
    return None, "grounding_only"


def resolve_citation(
    attribution: SourceAttribution,
    *,
    pack_citation_text: str | None = None,
    source_version: str | None = None,
) -> str | None:
    """The rendered ``attribution.citation`` for one source (D-45).

    The registry ``citation_template`` wins; the pack's ``citation.text``
    is only a display fallback when the registry lacks a template.  The
    template's ``{title}``, ``{publisher}`` and ``{source_version}``
    placeholders are filled from the resolved attribution (unknown fields
    left in place rather than invented).
    """
    template = attribution.citation_template or pack_citation_text
    if template is None:
        return None
    rendered = template.replace("{title}", attribution.title)
    rendered = rendered.replace("{publisher}", attribution.publisher)
    rendered = rendered.replace("{source_version}", source_version or attribution.source_version or "")
    return rendered


class FixtureResolver(RegistrySnapshotResolver):
    """A snapshot resolver over the packaged synthetic snapshot (D-45)."""

    def __init__(self) -> None:
        resource = resources.files("wsi_ai.generation") / "testing" / "sources_snapshot.synthetic.json"
        try:
            snapshot = json.loads(resource.read_bytes().decode("utf-8"))
        except (FileNotFoundError, OSError) as exc:
            raise ValueError("the packaged synthetic snapshot is missing.") from exc
        super().__init__(snapshot)
