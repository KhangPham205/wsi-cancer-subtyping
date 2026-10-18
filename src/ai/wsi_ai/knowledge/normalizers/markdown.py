"""First-party Markdown normaliser: headings, paragraphs and lists (KB-03, D-22).

``#``-``####`` headings build the ``section_path`` (levels 1-4), paragraphs
become ``paragraph`` blocks and ``-`` / ``*`` / ``1.`` lines become ``list_item``
blocks.  The G4 first-party marker line is dropped, never a block.  Text before
the first heading carries the ``_preamble`` path (Task 3 promotes the literal to
``model.PREAMBLE_SECTION`` and rules it like any heading).  Every emitted string
is :func:`~wsi_ai.text.normalize.clean_text`; empty rows are skipped.

stdlib only.
"""

from __future__ import annotations

import re

from wsi_ai.knowledge.errors import NormalizationError
from wsi_ai.knowledge.normalizers.model import ParseResult, RawBlock
from wsi_ai.text.normalize import clean_text

#: G4 first line of every project-authored first-party file (guards.py); dropped here.
FIRSTPARTY_MARKER = "<!-- first-party: project-authored (MIT) -->"

#: Section path of text before the first heading (Task 3: ``model.PREAMBLE_SECTION``).
_PREAMBLE = "_preamble"

_HEADING = re.compile(r"^(#{1,4})\s+(.*?)\s*$")
_LIST_BULLET = re.compile(r"^[-*]\s+(.*)$")
_LIST_ORDERED = re.compile(r"^\d+\.\s+(.*)$")


def parse_markdown(raw: bytes) -> ParseResult:
    """Parse first-party Markdown into heading/paragraph/list_item rows."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise NormalizationError(
            "parse_error", reason="parse_error", detail="not_utf8"
        ) from None
    blocks: list[RawBlock] = []
    stack: list[str] = []

    def path() -> tuple[str, ...]:
        return tuple(stack) if stack else (_PREAMBLE,)

    def emit(block_type: str, content: str) -> None:
        cleaned = clean_text(content)
        if cleaned:
            blocks.append(RawBlock(path(), block_type, cleaned))

    paragraph: list[str] = []

    def flush() -> None:
        if paragraph:
            emit("paragraph", " ".join(paragraph))
            paragraph.clear()

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            flush()
            continue
        if stripped == FIRSTPARTY_MARKER:
            continue
        heading = _HEADING.match(line.lstrip())
        if heading is not None:
            flush()
            title = clean_text(heading.group(2))
            if not title:
                continue
            level = len(heading.group(1))
            stack = stack[: level - 1] + [title]
            blocks.append(RawBlock(tuple(stack), "heading", title))
            continue
        bullet = _LIST_BULLET.match(stripped)
        ordered = _LIST_ORDERED.match(stripped) if bullet is None else None
        item = bullet.group(1) if bullet is not None else ordered.group(1) if ordered else None
        if item is not None:
            flush()
            emit("list_item", item)
            continue
        paragraph.append(stripped)
    flush()
    return ParseResult(blocks=blocks, dropped={}, stats={})
