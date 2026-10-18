"""DOCX normaliser over ``word/document.xml`` (KB-03, D-22).

``parse_docx(raw, entry)`` opens the package with stdlib :mod:`zipfile` and
parses ``word/document.xml`` with :mod:`xml.etree` — no third-party import, so
this module is API-safe.  Paragraph styles ``Heading1``–``Heading4`` map to
heading levels 1–4; any other paragraph whose text matches
``entry.heading_rules`` (see :func:`model.match_heading_rule`) becomes a
heading at the rule's level.  Runs (``w:r``/``w:t``) join with no separator,
tables (``w:tbl``) render through
:func:`~wsi_ai.knowledge.normalizers.html.render_table_rows` with the first
row as the header, and numbered paragraphs (``w:numPr``) become ``list_item``
blocks.  Every emitted string is :func:`~wsi_ai.text.normalize.clean_text`,
so NFD input and zero-width characters come out NFC and clean.

Refusals (T-11-42, D-03 item 13): bytes starting with the OLE2 signature are a
legacy binary ``.doc`` — the user converts it to ``.docx`` or ``.pdf`` — and
raise ``unsupported_format``; any zip member declaring more than 50 MiB raises
``parse_error`` before it is read.
"""

from __future__ import annotations

import io
import zipfile
import xml.etree.ElementTree as ET

from wsi_ai.knowledge.errors import NormalizationError
from wsi_ai.knowledge.normalizers.html import render_table_rows
from wsi_ai.knowledge.normalizers.model import (
    PREAMBLE_SECTION,
    ParseResult,
    RawBlock,
    match_heading_rule,
)
from wsi_ai.knowledge.registry import SourceEntry
from wsi_ai.text.normalize import clean_text

#: WordprocessingML namespace: qualified names are matched by URI, never by prefix.
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

#: Legacy binary ``.doc`` (OLE2 compound document) magic (D-03 item 13).
_OLE2_SIGNATURE = b"\xD0\xCF\x11\xE0"

#: A zip member declaring more than this is refused before reading (T-11-42).
_MAX_MEMBER_BYTES = 50 * 1024 * 1024

#: ``Heading1``–``Heading4`` paragraph styles map to heading levels 1–4 (D-22).
_STYLE_LEVEL = {
    "Heading1": 1,
    "Heading2": 2,
    "Heading3": 3,
    "Heading4": 4,
}


def _q(tag: str) -> str:
    """The Clark-notation name of *tag* in the WordprocessingML namespace."""
    return f"{{{W_NS}}}{tag}"


def _cell_text(cell: ET.Element) -> str:
    """The joined run texts of one table cell."""
    return clean_text("".join(cell.itertext()))


def parse_docx(raw: bytes, entry: SourceEntry) -> ParseResult:
    """Parse a DOCX package into heading/paragraph/list_item/table rows."""
    if raw[:4] == _OLE2_SIGNATURE:
        raise NormalizationError(
            "unsupported_format",
            reason="unsupported_format",
            detail="legacy_doc_convert_to_docx",
        )
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise NormalizationError(
            "parse_error", reason="parse_error", detail="not_a_zip"
        ) from None
    with archive:
        for info in archive.infolist():
            if info.file_size > _MAX_MEMBER_BYTES:
                raise NormalizationError(
                    "parse_error", reason="parse_error", detail="member_too_large"
                )
        try:
            document_xml = archive.read("word/document.xml")
        except KeyError:
            raise NormalizationError(
                "parse_error", reason="parse_error", detail="document_xml_missing"
            ) from None
    try:
        root = ET.fromstring(document_xml)
    except ET.ParseError:
        raise NormalizationError(
            "parse_error", reason="parse_error", detail="document_xml_invalid"
        ) from None
    body = root.find(_q("body"))
    if body is None:
        raise NormalizationError(
            "parse_error", reason="parse_error", detail="document_body_missing"
        )

    blocks: list[RawBlock] = []
    stack: list[str] = []

    def path() -> tuple[str, ...]:
        return tuple(stack) if stack else (PREAMBLE_SECTION,)

    def emit_heading(title: str, level: int) -> None:
        cleaned = clean_text(title)
        if not cleaned:
            return
        stack[:] = stack[: level - 1] + [cleaned]
        blocks.append(RawBlock(tuple(stack), "heading", cleaned))

    def emit(block_type: str, content: str) -> None:
        cleaned = clean_text(content)
        if cleaned:
            blocks.append(RawBlock(path(), block_type, cleaned))

    def paragraph_text(paragraph: ET.Element) -> str:
        return "".join(node.text or "" for node in paragraph.iter(_q("t")))

    def paragraph_style(paragraph: ET.Element) -> str | None:
        properties = paragraph.find(_q("pPr"))
        if properties is None:
            return None
        style = properties.find(_q("pStyle"))
        if style is None:
            return None
        return style.get(_q("val"))

    def is_numbered(paragraph: ET.Element) -> bool:
        return paragraph.find(f".//{_q('numPr')}") is not None

    def walk_paragraph(paragraph: ET.Element) -> None:
        text = paragraph_text(paragraph)
        if not clean_text(text):
            return
        style = paragraph_style(paragraph)
        if style is not None and style in _STYLE_LEVEL:
            emit_heading(text, _STYLE_LEVEL[style])
            return
        level = match_heading_rule(text, entry)
        if level is not None:
            emit_heading(text, level)
            return
        if is_numbered(paragraph):
            emit("list_item", text)
            return
        emit("paragraph", text)

    def walk_table(table: ET.Element) -> None:
        rows: list[list[str]] = []
        for row in table.findall(_q("tr")):
            cells = [_cell_text(cell) for cell in row.findall(_q("tc"))]
            cells = [cell for cell in cells if cell]
            if cells:
                rows.append(cells)
        if len(rows) >= 2:
            for text in render_table_rows(rows[0], rows[1:]):
                emit("table", text)

    for child in body:
        if child.tag == _q("p"):
            walk_paragraph(child)
        elif child.tag == _q("tbl"):
            walk_table(child)
        elif child.tag == _q("sectPr"):
            continue
        else:
            for paragraph in child.iter(_q("p")):
                walk_paragraph(paragraph)

    return ParseResult(blocks=blocks, dropped={}, stats={})


#: Re-exported for the threat-model assertion that the 50 MiB cap is wired here.
MAX_MEMBER_BYTES = _MAX_MEMBER_BYTES
