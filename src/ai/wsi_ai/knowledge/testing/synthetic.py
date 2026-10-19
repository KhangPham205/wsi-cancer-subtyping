"""Packaged synthetic corpus: tiny raw specs for normaliser tests (KB-03, D-42).

Every text starts with :data:`SYNTHETIC_TEXT_PREFIX`, so synthetic fixtures can
never be mistaken for medical guidance or quoted as evidence.  Raw specs live
under ``testing/corpus/raw_specs/<source_id>/`` — never under the corpus's
``knowledge/`` dir (RESEARCH Pitfall 17).  Licensed text must only ever live
under git-ignored ``data/``; this corpus is project-authored.

Grown in 11-14, 11-15 and 11-23 (builders, PDF/DOCX generators, failure
matrix); this plan ships only the directory pointer and the prefix, plus
:func:`prepare_synthetic_knowledge`, which materialises a pinned synthetic
knowledge tree in a tmp root through the same :func:`pin_file` code the
operator uses.

stdlib only, except the single :func:`pin_file` import from
:mod:`wsi_ai.knowledge.fetch` (the AST import boundary allows exactly that).
"""

from __future__ import annotations

import io
import os
import re
import shutil
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

from wsi_ai.knowledge._yaml import load_strict
from wsi_ai.knowledge.errors import ConfigError
from wsi_ai.knowledge.fetch import pin_file
from wsi_ai.runtime import paths as paths_mod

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


#: Fixed trailer document ID: no timestamps exist anywhere, so builds repeat (D-42).
_PDF_FIXED_ID = "00112233445566778899AABBCCDDEEFF"


def _pdf_escape(text: str) -> str:
    """Escape a line for a PDF literal string (backslash, parentheses)."""
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _pdf_encode_line(line: str, where: str) -> bytes:
    """Encode one line for a WinAnsi (Helvetica) content stream.

    The generator accepts the Windows-1252 range (which covers the synthetic
    prefix's em dash as byte ``0x97``); anything else is a spec authoring
    error, never silently replaced.
    """
    try:
        return _pdf_escape(line).encode("cp1252")
    except (UnicodeEncodeError, ValueError):
        raise ValueError(f"{where} is not WinAnsi-encodable") from None


def make_minimal_pdf(spec: Mapping[str, Any]) -> bytes:
    """Build a deterministic multi-page PDF from a text spec (D-42).

    Objects are hand-written: Helvetica (``/WinAnsiEncoding``), one content
    stream per page, ``spec["header"]`` repeated on every page and an automatic
    ``"Page N"`` footer.  The trailer carries a fixed ``/ID`` and no
    timestamps, and xref offsets are computed, so two calls return identical
    bytes.  ``spec["pages"]`` is a list of ``{"lines": [...]}`` mappings.
    """
    if not isinstance(spec, Mapping):
        raise ValueError("pdf spec must be a mapping")
    header = spec.get("header", "")
    pages = spec.get("pages", [])
    if not isinstance(header, str):
        raise ValueError("pdf spec header must be a string")
    if not isinstance(pages, list) or not all(
        isinstance(page, Mapping) for page in pages
    ):
        raise ValueError("pdf spec pages must be a list of mappings")
    page_lines: list[list[str]] = []
    for number, page in enumerate(pages, start=1):
        lines = page.get("lines", [])
        if not isinstance(lines, list) or not all(
            isinstance(line, str) for line in lines
        ):
            raise ValueError(f"pages/{number} lines must be a list of strings")
        page_lines.append([header, *lines, f"Page {number}"])

    objects: list[bytes] = [b"<< /Type /Catalog /Pages 2 0 R >>"]
    kids = " ".join(
        f"{number} 0 R" for number in range(4, 4 + 2 * len(page_lines), 2)
    )
    objects.append(
        f"<< /Type /Pages /Kids [{kids}] /Count {len(page_lines)} >>".encode("ascii")
    )
    objects.append(
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica"
        b" /Encoding /WinAnsiEncoding >>"
    )
    for index, lines in enumerate(page_lines):
        content = [b"BT /F1 12 Tf 72 720 Td 14 TL"]
        for position, line in enumerate(lines):
            if position:
                content.append(b"T*")
            content.append(
                b"(" + _pdf_encode_line(line, f"pages/{index + 1}") + b") Tj"
            )
        content.append(b"ET")
        stream = b"\n".join(content)
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792]"
            f" /Resources << /Font << /F1 3 0 R >> >>"
            f" /Contents {len(objects) + 2} 0 R >>".encode("ascii")
        )
        objects.append(
            b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"\nendstream"
        )

    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = [0]
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{number} 0 obj\n".encode("ascii") + body + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.write(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        out.write(f"{offset:010d} 00000 n \n".encode("ascii"))
    out.write(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R"
        f" /ID [<{_PDF_FIXED_ID}> <{_PDF_FIXED_ID}>] >>"
        f"\nstartxref\n{xref}\n%%EOF".encode("ascii")
    )
    return out.getvalue()


#: Who/what pinned the synthetic raws (fixed, so locks are byte-reproducible).
_SYNTHETIC_PINNED_BY = "synthetic-fixture"

#: The fixed acquisition moment of every synthetic pin (D-42).
_SYNTHETIC_RETRIEVED_AT = "2026-01-01T00:00:00Z"

#: The fixed pin moment of every synthetic pin (naive means UTC, like pin_file).
_SYNTHETIC_PINNED_AT = datetime(2026, 1, 1, tzinfo=timezone.utc)

#: Raw file name per synthetic source: text specs are copied, PDF/DOCX generated.
_SYNTHETIC_RAW_FILES = {
    "synthetic_html_guideline_a": "page.html",
    "synthetic_jats_review_b": "article.xml",
    "synthetic_glossary_c": "terms.json",
    "synthetic_md_f": "note.md",
    "synthetic_pdf_note_d": "note.pdf",
    "synthetic_docx_vi_e": "note.docx",
}


@dataclass(frozen=True)
class SyntheticKnowledge:
    """A materialised synthetic knowledge tree (D-42).

    ``knowledge_dir`` holds the copied fixture registry, ``knowledge_data_dir``
    the ``raw/`` roots below it, and ``raw_root`` the pinned raws
    (``raw/<source_id>/<source_version>/<raw_file>``).
    """

    knowledge_dir: Path
    knowledge_data_dir: Path
    raw_root: Path


def _refuse_production_root(root: Path) -> None:
    """Refuse an *out_root* inside the real data tree or on a production dir (T-11-44)."""
    data_root = Path(os.path.normpath(str(paths_mod.data_root())))
    if root == data_root or data_root in root.parents:
        raise ConfigError(
            "synthetic out_root must not be inside the data tree", reason="unsafe_path"
        )
    for default in (
        paths_mod.knowledge_dir(),
        paths_mod.knowledge_data_dir(),
        paths_mod.rag_indexes_dir(),
    ):
        if root == Path(os.path.normpath(str(default))):
            raise ConfigError(
                "synthetic out_root must not be a production directory",
                reason="unsafe_path",
            )


def _materialise_raw(source_id: str, specs_dir: Path, inputs_dir: Path) -> Path:
    """Write one synthetic raw into ``inputs/<source_id>/`` and return its path."""
    try:
        raw_name = _SYNTHETIC_RAW_FILES[source_id]
    except KeyError:
        raise ConfigError(
            f"no synthetic raw for {source_id!r}", reason="invalid_value"
        ) from None
    target_dir = inputs_dir / source_id
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / raw_name
    if source_id == "synthetic_pdf_note_d":
        target.write_bytes(make_minimal_pdf(load_raw_spec(source_id)))
    elif source_id == "synthetic_docx_vi_e":
        target.write_bytes(make_docx(load_raw_spec(source_id)))
    else:
        shutil.copyfile(specs_dir / source_id / raw_name, target)
    return target


def prepare_synthetic_knowledge(    out_root: Path | str, *, corpus_dir: Path = SYNTHETIC_CORPUS_DIR
) -> SyntheticKnowledge:
    """Materialise a pinned synthetic knowledge tree under *out_root* (D-42).

    Copies ``corpus_dir/"knowledge"`` to ``out_root/"knowledge"``, writes every
    raw into ``out_root/"inputs"/<source_id>/<file>`` (copied HTML/XML/JSON/MD,
    generated PDF/DOCX) and pins each in ``source_id`` order through
    :func:`~wsi_ai.knowledge.fetch.pin_file` — the same code as ``sources pin``
    — with ``method="repo"``, a fixed retrieved/pinned moment and
    ``allow_fixtures=True``.  Fixed moments and deterministic generators make
    two runs byte-identical.  An *out_root* inside the real ``data/`` tree or
    equal to a production default directory raises
    :class:`~wsi_ai.knowledge.errors.ConfigError` (``unsafe_path``) before
    anything is written, so synthetic fixtures can never land in the
    production store (T-11-44).
    """
    root = Path(out_root).expanduser()
    if not root.is_absolute():
        root = paths_mod.repo_root() / root
    root = Path(os.path.normpath(str(root)))
    _refuse_production_root(root)
    corpus = Path(corpus_dir)
    knowledge_dir = root / "knowledge"
    knowledge_data_dir = root / "knowledge_data"
    raw_root = knowledge_data_dir / "raw"
    inputs_dir = root / "inputs"
    shutil.copytree(corpus / "knowledge", knowledge_dir)
    raw_root.mkdir(parents=True, exist_ok=True)
    specs_dir = corpus / "raw_specs"
    payloads = {
        source_id: _materialise_raw(source_id, specs_dir, inputs_dir)
        for source_id in sorted(_SYNTHETIC_RAW_FILES)
    }
    for source_id, payload in payloads.items():
        pin_file(
            knowledge_dir,
            source_id,
            payload,
            method="repo",
            pinned_by=_SYNTHETIC_PINNED_BY,
            retrieved_at=_SYNTHETIC_RETRIEVED_AT,
            raw_root=raw_root,
            allow_fixtures=True,
            pinned_at=_SYNTHETIC_PINNED_AT,
        )
    return SyntheticKnowledge(
        knowledge_dir=knowledge_dir,
        knowledge_data_dir=knowledge_data_dir,
        raw_root=raw_root,
    )


@dataclass(frozen=True)
class SyntheticIndex:
    """A built synthetic index: the one synthetic builder every test wraps (D-42)."""

    index_id: str
    indexes_dir: Path
    knowledge_dir: Path
    knowledge_data_dir: Path
    build: Any


def build_synthetic_index(
    out_root: Path | str,
    *,
    corpus_dir: Path = SYNTHETIC_CORPUS_DIR,
    embedder_key: str = "fake:hash-v1",
    activate: bool = False,
) -> SyntheticIndex:
    """Prepare the corpus and build a synthetic index under *out_root* (D-42).

    The corpus is materialised through :func:`prepare_synthetic_knowledge`
    (which refuses production roots), then built with
    ``environ={**os.environ, "WSI_ALLOW_SYNTHETIC_CORPUS": "1"}`` into
    *out_root* dirs.  A production *indexes_dir* is refused, the manifest is
    marked synthetic, and with ``activate=True`` the built index is activated
    inside its own tmp indexes dir through :func:`activate_index
    <wsi_ai.knowledge.index_store.activate_index>` with the synthetic switch
    (11-26; the dir differs from the production default, so the fixture
    refusal does not fire).
    """
    # Lazy: index_build pulls numpy/httpx; this module stays stdlib-light.
    from wsi_ai.knowledge.errors import ConfigError as _ConfigError
    from wsi_ai.knowledge.index_build import BuildRequest, build_index
    from wsi_ai.knowledge.settings import KnowledgeSettings

    prepared = prepare_synthetic_knowledge(out_root, corpus_dir=corpus_dir)
    root = Path(prepared.knowledge_dir).parent
    indexes_dir = root / "indexes"
    production_indexes = Path(os.path.normpath(str(paths_mod.rag_indexes_dir())))
    if Path(os.path.normpath(str(indexes_dir))) == production_indexes:
        raise _ConfigError(
            "synthetic indexes must not target the production indexes dir",
            reason="unsafe_path",
        ) from None
    synthetic_environ = {**os.environ, "WSI_ALLOW_SYNTHETIC_CORPUS": "1"}
    settings = KnowledgeSettings.from_env(synthetic_environ)
    settings = replace(
        settings,
        knowledge_dir=prepared.knowledge_dir,
        knowledge_data_dir=prepared.knowledge_data_dir,
        indexes_dir=indexes_dir,
    )
    build = build_index(
        BuildRequest(
            settings=settings,
            embedder_key=embedder_key,
            device="cpu",
            batch_size=1,
            raw_dirs=(prepared.raw_root,),
            normalized_dir=prepared.knowledge_data_dir / "normalized",
            indexes_dir=indexes_dir,
            gpu_lease=False,
            environ=synthetic_environ,
        )
    )
    if activate:
        # Lazy: index_store pulls numpy; kept out of the module top level.
        from wsi_ai.knowledge.index_store import activate_index

        activate_index(
            indexes_dir,
            build.index_id,
            knowledge_dir=prepared.knowledge_dir,
            environ=synthetic_environ,
        )
    return SyntheticIndex(
        index_id=build.index_id,
        indexes_dir=indexes_dir,
        knowledge_dir=prepared.knowledge_dir,
        knowledge_data_dir=prepared.knowledge_data_dir,
        build=build,
    )
