"""PDF normaliser over per-page pypdf text (KB-03, D-22).

``parse_pdf(raw, entry)`` extracts text page by page (``pypdf`` is imported
lazily inside the function, never at module top level, so the API process
never pays for it — D-01).  Lines repeated on at least half the pages
(headers/footers) and page-number lines are dropped; remaining lines join
into paragraphs with de-hyphenation only for lower-case
letter–hyphen–line-break–lower-case letter breaks.  A paragraph ends at a
line ending with ``.`` ``!`` ``?`` ``:`` or at a heading, and headings come
only from ``entry.heading_rules`` (see :func:`model.match_heading_rule`).
Every emitted string is :func:`~wsi_ai.text.normalize.clean_text`, and the
running ``pypdf`` version is recorded in ``ParseResult.stats`` (RESEARCH
Pitfall 10: extraction drifts across pypdf versions, so the version is data).
"""

from __future__ import annotations

import io
import re

from wsi_ai.knowledge.errors import NormalizationError
from wsi_ai.knowledge.normalizers.model import (
    PREAMBLE_SECTION,
    ParseResult,
    RawBlock,
    match_heading_rule,
)
from wsi_ai.knowledge.registry import SourceEntry
from wsi_ai.text.normalize import clean_text

#: Page-number lines: ``7``, ``Page 7``, ``7/12``, ``7 of 12`` (plan literal, D-22).
PAGE_NUMBER_LINE = re.compile(r"^\s*(?:page\s+)?\d+(?:\s*(?:/|of)\s*\d+)?\s*$", re.I)

#: A paragraph ends at a line ending with one of these (D-22).
_SENTENCE_END = re.compile(r"[.!?:]\s*$")

#: Fraction of pages a line must appear on to count as a header/footer (D-22).
_REPEATED_LINE_FRACTION = 0.5


def _dehyphenated(current: str, following: str) -> str:
    """Join *following* onto *current*, undoing one end-of-line hyphen break.

    Only a lower-case letter–hyphen–line-break–lower-case letter break loses
    its hyphen (``treat-`` + ``ment``); any other hyphen-ending line keeps the
    hyphen (``PD-`` + ``L1``), since a mid-word break is still the likely
    cause.  Other lines join with one space.
    """
    if current.endswith("-") and len(current) >= 2:
        if current[-2].islower() and following[:1].islower():
            return current[:-1] + following
        return current + following
    return current + " " + following


def parse_pdf(raw: bytes, entry: SourceEntry) -> ParseResult:
    """Parse a PDF into heading/paragraph rows with header/footer removal."""
    import pypdf

    try:
        reader = pypdf.PdfReader(io.BytesIO(raw))
    except Exception:
        raise NormalizationError(
            "parse_error", reason="parse_error", detail="not_a_pdf"
        ) from None
    pages: list[list[str]] = []
    for page in reader.pages:
        try:
            text = page.extract_text() or ""
        except Exception:
            raise NormalizationError(
                "parse_error", reason="parse_error", detail="page_extract_failed"
            ) from None
        pages.append([line.strip() for line in text.splitlines()])
    page_count = len(pages)
    occurrences: dict[str, int] = {}
    for lines in pages:
        for line in set(lines):
            if line:
                occurrences[line] = occurrences.get(line, 0) + 1
    repeated = {
        line
        for line, count in occurrences.items()
        if page_count >= 2
        and count >= 2
        and count / page_count >= _REPEATED_LINE_FRACTION
    }

    dropped = {"repeated_line": 0, "page_number": 0}
    cleaned_pages: list[list[str]] = []
    for lines in pages:
        kept: list[str] = []
        for line in lines:
            if not line:
                kept.append(line)
                continue
            if line in repeated:
                dropped["repeated_line"] += 1
                continue
            if PAGE_NUMBER_LINE.match(line):
                dropped["page_number"] += 1
                continue
            kept.append(line)
        cleaned_pages.append(kept)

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

    def emit_paragraph(buffer: list[str]) -> None:
        if not buffer:
            return
        joined = buffer[0]
        for following in buffer[1:]:
            joined = _dehyphenated(joined, following)
        cleaned = clean_text(joined)
        buffer.clear()
        if cleaned:
            blocks.append(RawBlock(path(), "paragraph", cleaned))

    paragraph: list[str] = []
    for lines in cleaned_pages:
        for line in lines:
            if not line:
                emit_paragraph(paragraph)
                continue
            level = match_heading_rule(line, entry)
            if level is not None:
                emit_paragraph(paragraph)
                emit_heading(line, level)
                continue
            paragraph.append(line)
            if _SENTENCE_END.search(line):
                emit_paragraph(paragraph)
        emit_paragraph(paragraph)

    return ParseResult(
        blocks=blocks, dropped=dropped, stats={"pypdf": pypdf.__version__}
    )
