"""Packaged synthetic corpus: tiny raw specs for normaliser tests (KB-03, D-42).

Every text starts with :data:`SYNTHETIC_TEXT_PREFIX`, so synthetic fixtures can
never be mistaken for medical guidance or quoted as evidence.  Raw specs live
under ``testing/corpus/raw_specs/<source_id>/`` — never under the corpus's
``knowledge/`` dir (RESEARCH Pitfall 17).  Licensed text must only ever live
under git-ignored ``data/``; this corpus is project-authored.

Grown in 11-14, 11-15 and 11-23 (builders, PDF/DOCX generators, failure
matrix); this plan ships only the directory pointer and the prefix.

stdlib only.
"""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

from wsi_ai.knowledge._yaml import load_strict

#: Package-data directory of the synthetic corpus specs.
SYNTHETIC_CORPUS_DIR = Path(__file__).parent / "corpus"

#: Required start of every synthetic text: never real guidance, never quotable.
SYNTHETIC_TEXT_PREFIX = "SYNTHETIC TEST TEXT — not medical guidance"

#: A ``source_id`` names one ``raw_specs/<source_id>/`` directory (D-42).
_SOURCE_ID_PATTERN = re.compile(r"^[a-z0-9_]+$")

#: Fixed member timestamp, so generators are byte-identical across calls (D-42).
_FIXED_ZIP_DATE = (1980, 1, 1, 0, 0, 0)

#: Minimal ``[Content_Types].xml`` for a document-only DOCX (D-42).
_CONTENT_TYPES_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    "</Types>"
)

#: Minimal ``_rels/.rels`` pointing at the main document part (D-42).
_RELS_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" '
    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
    'Target="word/document.xml"/>'
    "</Relationships>"
)

#: WordprocessingML namespace of the generated ``word/document.xml`` (D-22).
_DOCX_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def load_raw_spec(source_id: str) -> dict[str, Any]:
    """Load the strict YAML text spec for one synthetic raw (D-42).

    Reads ``raw_specs/<source_id>/spec.yaml`` under
    :data:`SYNTHETIC_CORPUS_DIR` with the strict loader (duplicate keys and
    non-UTF-8 bytes fail).  Returns the mapping as a plain ``dict``.
    """
    if not _SOURCE_ID_PATTERN.fullmatch(source_id):
        raise ValueError(f"invalid raw spec id: {source_id!r}")
    path = SYNTHETIC_CORPUS_DIR / "raw_specs" / source_id / "spec.yaml"
    parsed = load_strict(path.read_bytes(), origin=f"raw_spec:{source_id}")
    if not isinstance(parsed, Mapping):
        raise ValueError(f"raw spec {source_id!r} is not a mapping")
    return dict(parsed)


def _docx_runs(item: Mapping[str, Any], where: str) -> list[str]:
    """The runs of one spec paragraph: explicit ``runs`` or a split ``text``."""
    if "runs" in item:
        runs = item["runs"]
        if not isinstance(runs, list) or not all(isinstance(run, str) for run in runs):
            raise ValueError(f"{where} runs must be a list of strings")
        return list(runs)
    text = item.get("text", "")
    if not isinstance(text, str):
        raise ValueError(f"{where} text must be a string")
    middle = len(text) // 2
    cut = text.find(" ", middle)
    if cut < 0:
        cut = text.rfind(" ", 0, middle)
    if cut < 0:
        return [text]
    return [text[:cut], text[cut:]]


def _docx_paragraph_xml(item: Mapping[str, Any], where: str) -> str:
    """One ``<w:p>`` element: style, optional numbering, joined runs."""
    style = item.get("style", "Normal")
    if not isinstance(style, str) or not style:
        raise ValueError(f"{where} style must be a non-empty string")
    numbered = item.get("numbered", False)
    if not isinstance(numbered, bool):
        raise ValueError(f"{where} numbered must be a boolean")
    runs = "".join(
        f"<w:r><w:t xml:space=\"preserve\">{_xml_escape(run)}</w:t></w:r>"
        for run in _docx_runs(item, where)
    )
    num_pr = "<w:numPr/>" if numbered else ""
    return (
        f"<w:p><w:pPr><w:pStyle w:val=\"{_xml_escape(style)}\"/>{num_pr}</w:pPr>"
        f"{runs}</w:p>"
    )


def _docx_table_xml(table: Mapping[str, Any], where: str) -> str:
    """One ``<w:tbl>`` element: a header row plus data rows of plain cells."""
    header = table.get("header", [])
    rows = table.get("rows", [])
    if (
        not isinstance(header, list)
        or not header
        or not all(isinstance(cell, str) for cell in header)
        or not isinstance(rows, list)
        or not all(
            isinstance(row, list) and all(isinstance(cell, str) for cell in row)
            for row in rows
        )
    ):
        raise ValueError(f"{where} tables need a header list and rows of string lists")

    def row_xml(cells: list[str]) -> str:
        joined = "".join(
            "<w:tc><w:p><w:r><w:t xml:space=\"preserve\">"
            f"{_xml_escape(cell)}</w:t></w:r></w:p></w:tc>"
            for cell in cells
        )
        return f"<w:tr>{joined}</w:tr>"

    return f"<w:tbl>{row_xml(list(header))}{''.join(row_xml(list(row)) for row in rows)}</w:tbl>"


def make_docx(spec: Mapping[str, Any]) -> bytes:
    """Build a minimal deterministic DOCX from a text spec (D-42).

    Members (``[Content_Types].xml``, ``_rels/.rels``, ``word/document.xml``)
    are written in sorted order with fixed 1980-01-01 timestamps and stored
    (uncompressed) bytes, so two calls return identical bytes.  Paragraphs come
    from ``spec["paragraphs"]`` (``style``, ``text`` or ``runs``, ``numbered``)
    and tables from ``spec["tables"]`` (``header`` plus ``rows``).
    """
    if not isinstance(spec, Mapping):
        raise ValueError("docx spec must be a mapping")
    paragraphs = spec.get("paragraphs", [])
    tables = spec.get("tables", [])
    if not isinstance(paragraphs, list) or not all(
        isinstance(item, Mapping) for item in paragraphs
    ):
        raise ValueError("docx spec paragraphs must be a list of mappings")
    if not isinstance(tables, list) or not all(
        isinstance(table, Mapping) for table in tables
    ):
        raise ValueError("docx spec tables must be a list of mappings")
    body = "".join(
        _docx_paragraph_xml(item, f"paragraphs/{index}")
        for index, item in enumerate(paragraphs)
    ) + "".join(
        _docx_table_xml(table, f"tables/{index}") for index, table in enumerate(tables)
    )
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f"<w:document xmlns:w=\"{_DOCX_W_NS}\"><w:body>{body}</w:body></w:document>"
    )
    members = {
        "[Content_Types].xml": _CONTENT_TYPES_XML.encode("utf-8"),
        "_rels/.rels": _RELS_XML.encode("utf-8"),
        "word/document.xml": document.encode("utf-8"),
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_STORED) as archive:
        for name in sorted(members):
            info = zipfile.ZipInfo(name, date_time=_FIXED_ZIP_DATE)
            info.compress_type = zipfile.ZIP_STORED
            info.create_system = 0
            info.external_attr = 0
            archive.writestr(info, members[name])
    return buffer.getvalue()
