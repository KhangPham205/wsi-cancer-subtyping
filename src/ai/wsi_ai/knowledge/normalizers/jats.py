"""JATS normaliser with the licence re-check (KB-03, D-22).

``parse_jats(raw, entry)`` parses through
:func:`wsi_ai.knowledge._jats.parse_jats_article` (XXE-safe per RESEARCH
Pattern 4 and Pitfall 7, T-11-39), re-checks the embedded licence against the
reviewed registry licence, then walks ``<body>`` ``<sec>`` recursively: nested
sections extend ``section_path`` with heading ``"{label} {title}"`` when a
``<label>`` exists, ``<p>`` and ``<list-item>`` become paragraph/list_item
blocks, and ``<table-wrap>`` rows render through
:func:`~wsi_ai.knowledge.normalizers.html.render_table_rows` (caption dropped).
``<fig>``, ``<xref ref-type="bibr">`` text and ``<back>`` are dropped and
counted in ``ParseResult.dropped``.

Licence compliance is fail-closed (T-11-40): anything but the single reviewed
licence URL — a missing registry URL, an article licence set that does not
contain it, or an extra Creative Commons licence URL beside it — raises
``NormalizationError("licence_mismatch")`` and normalises nothing.

lxml is reached only through :mod:`wsi_ai.knowledge._jats`, whose imports are
lazy; this module itself is stdlib plus the Phase 11 foundation (API-safe).
"""

from __future__ import annotations

from typing import Any

from wsi_ai.knowledge._jats import jats_licence_urls, parse_jats_article
from wsi_ai.knowledge.errors import FetchError, NormalizationError
from wsi_ai.knowledge.normalizers.html import render_table_rows
from wsi_ai.knowledge.normalizers.model import PREAMBLE_SECTION, ParseResult, RawBlock
from wsi_ai.knowledge.registry import SourceEntry
from wsi_ai.text.normalize import clean_text


def _normalise_licence_url(url: str) -> str:
    """Normalise a licence URL exactly like :func:`jats_licence_urls`."""
    return url.rstrip("/").replace("http://", "https://")


def _drop_element(element: Any) -> None:
    """Remove *element*, keeping its tail text with the preceding sibling."""
    tail = element.tail or ""
    parent = element.getparent()
    previous = element.getprevious()
    if previous is not None:
        previous.tail = (previous.tail or "") + tail
    else:
        parent.text = (parent.text or "") + tail
    parent.remove(element)


def parse_jats(raw: bytes, entry: SourceEntry) -> ParseResult:
    """Parse a JATS article into section-pathed rows with a licence re-check."""
    try:
        article = parse_jats_article(raw)
    except FetchError:
        raise NormalizationError(
            "parse_error", reason="parse_error", detail="not_jats"
        ) from None
    embedded = set(jats_licence_urls(article))
    reviewed = (
        _normalise_licence_url(str(entry.licence.url))
        if entry.licence.url is not None
        else None
    )
    if (
        reviewed is None
        or reviewed not in embedded
        or any(
            url != reviewed for url in embedded if "creativecommons.org" in url
        )
    ):
        raise NormalizationError(
            "licence_mismatch",
            reason="licence_mismatch",
            detail="embedded_licence_differs",
        )
    back = article.find("back")
    dropped: dict[str, int] = {}

    def count(key: str, amount: int = 1) -> None:
        dropped[key] = dropped.get(key, 0) + amount

    if back is not None:
        count("back")
        _drop_element(back)
    body = article.find("body")
    if body is None:
        raise NormalizationError(
            "parse_error", reason="parse_error", detail="no_body"
        )
    for figure in list(body.iter("fig")):
        count("fig")
        _drop_element(figure)
    for xref in list(body.iter("xref")):
        if xref.get("ref-type") == "bibr":
            _drop_element(xref)

    blocks: list[RawBlock] = []
    stack: list[str] = []

    def path() -> tuple[str, ...]:
        return tuple(stack) if stack else (PREAMBLE_SECTION,)

    def emit(block_type: str, content: str) -> None:
        cleaned = clean_text(content)
        if cleaned:
            blocks.append(RawBlock(path(), block_type, cleaned))

    def heading_of(section: Any) -> str | None:
        label_element = section.find("label")
        title_element = section.find("title")
        label = (
            clean_text("".join(label_element.itertext()))
            if label_element is not None
            else ""
        )
        title = (
            clean_text("".join(title_element.itertext()))
            if title_element is not None
            else ""
        )
        if label and title:
            return f"{label} {title}"
        return label or title or None

    def walk_table(wrap: Any) -> None:
        for caption in list(wrap.findall("label")) + list(wrap.findall("caption")):
            count("caption")
            _drop_element(caption)
        header: list[str] = []
        rows: list[list[str]] = []
        for row in wrap.iter("tr"):
            heads = [
                clean_text("".join(cell.itertext())) for cell in row.findall("th")
            ]
            cells = [
                clean_text("".join(cell.itertext())) for cell in row.findall("td")
            ]
            if heads and not header:
                header = [cell for cell in heads if cell]
                continue
            values = [cell for cell in (cells or heads) if cell]
            if values:
                rows.append(values)
        if header and rows:
            for text in render_table_rows(header, rows):
                emit("table", text)

    def walk_children(parent: Any) -> None:
        for child in list(parent):
            tag = child.tag
            if tag == "sec":
                heading = heading_of(child)
                if heading is None:
                    walk_children(child)
                else:
                    stack.append(heading)
                    blocks.append(RawBlock(tuple(stack), "heading", heading))
                    walk_children(child)
                    stack.pop()
            elif tag == "p":
                emit("paragraph", "".join(child.itertext()))
            elif tag == "list-item":
                emit("list_item", "".join(child.itertext()))
            elif tag == "list":
                walk_children(child)
            elif tag == "table-wrap":
                walk_table(child)
            elif tag == "fig":
                count("fig")
                _drop_element(child)
            elif tag in ("label", "title", "caption"):
                continue
            else:
                walk_children(child)

    walk_children(body)
    return ParseResult(blocks=blocks, dropped=dropped, stats={"parser": "lxml"})
