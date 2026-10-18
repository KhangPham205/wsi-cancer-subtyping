"""The ``normalized-doc/1.0`` model: blocks with exact offsets, assembly and storage (KB-03).

Every chunk span, KG quote and gold span resolves against
:attr:`NormalizedDoc.full_text`, so offsets are exact by construction:
:data:`assemble_doc` joins the kept blocks' :func:`~wsi_ai.text.normalize.clean_text`
with ``"\\n\\n"`` (headings included) and records each block's ``char_start`` /
``char_end`` into that string.  A document whose blocks are all headings (or that
has no blocks at all) is refused with ``empty_document``: an empty document must
never produce a silent artifact.

Storage is ``<normalized_root>/<source_id>/<source_version>/{doc.json,
exclusions.json}``, written atomically through
:mod:`wsi_ai.knowledge._fsio`.  :func:`load_normalized_doc` re-verifies
``full_text_sha256`` on every load and fails with ``parse_error`` /
``full_text_sha256_mismatch`` on a corrupted ``doc.json`` (T-11-38).

stdlib, pydantic and the Phase 11 foundation only; API-safe.  Heavy parsers
(bs4, lxml, pypdf) are imported lazily inside the parser functions, never here.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Literal, NamedTuple, TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field, model_validator

from wsi_ai.knowledge._fsio import atomic_write_bytes, ensure_within
from wsi_ai.knowledge.canonical import canonical_json_line, sha256_hex
from wsi_ai.knowledge.errors import NormalizationError
from wsi_ai.knowledge.ids import compute_doc_id
from wsi_ai.text.normalize import TEXTNORM_VERSION, clean_text

if TYPE_CHECKING:
    from wsi_ai.knowledge.registry import SourceEntry

#: This normaliser generation (D-21); part of the reuse key and the rules fingerprint.
NORMALIZER_VERSION = "norm-1.0.0"
#: Schema tag stored on every document (D-21).
NORMALIZED_DOC_SCHEMA = "normalized-doc/1.0"

#: Block types a parser may emit (D-21).
BLOCK_TYPES: tuple[str, ...] = ("heading", "paragraph", "list_item", "table", "term")

#: Section path of text before the first heading (D-22, D-28).
#:
#: Markdown before the first heading has no heading to name it, but every block
#: needs a non-empty ``section_path``.  Curators rule ``"_preamble"`` like any
#: heading: an include keeps the leading text, an exclude drops it, and no rule
#: fails with ``unknown_heading``.
PREAMBLE_SECTION = "_preamble"

BlockType = Literal["heading", "paragraph", "list_item", "table", "term"]

#: Separator between blocks in :attr:`NormalizedDoc.full_text`.
BLOCK_SEPARATOR = "\n\n"


class RawBlock(NamedTuple):
    """One parser output row: the heading path, the block type and cleaned text."""

    section_path: tuple[str, ...]
    block_type: str
    text: str


class ParseResult(NamedTuple):
    """The return type of every format parser.

    *dropped* counts rows excluded by block type (``figure``, ``caption``,
    ``navigation``, ``reference_list``, ...); *stats* carries parser versions and
    is empty for stdlib parsers such as Markdown and glossary JSON.
    """

    blocks: list[RawBlock]
    dropped: dict[str, int]
    stats: dict[str, str]


def match_heading_rule(text: str, entry: SourceEntry) -> int | None:
    """The level of the first ``heading_rules`` item matching *text*, if any.

    Both sides compare after :func:`~wsi_ai.text.normalize.clean_text`
    (case-sensitive): an ``exact`` item matches when one of its cleaned entries
    equals the cleaned text, a ``pattern`` item when ``re.search`` finds it in
    the cleaned text.  Rules apply in registry order; the PDF and DOCX
    normalisers (which carry no style information beyond DOCX ``Heading1–4``)
    use this for every heading decision (D-22).
    """
    cleaned = clean_text(text)
    for rule in entry.heading_rules or ():
        if rule.exact is not None:
            if any(cleaned == clean_text(candidate) for candidate in rule.exact):
                return rule.level
        elif rule.pattern is not None:
            if re.search(rule.pattern, cleaned):
                return rule.level
    return None


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Block(_Model):
    """One kept block with its exact span in :attr:`NormalizedDoc.full_text`."""

    ordinal: int = Field(ge=0)
    section_path: list[str] = Field(min_length=1)
    block_type: BlockType
    text: str = Field(min_length=1)
    char_start: int = Field(ge=0)
    char_end: int = Field(gt=0)
    topic: str = Field(min_length=1)
    applicable_labels: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_span(self) -> Block:
        if not self.char_start < self.char_end:
            raise ValueError("char_start must be below char_end")
        return self


class NormalizedDoc(_Model):
    """One normalised source version (D-21, ``normalized-doc/1.0``).

    *headings* lists the ``section_path`` of every heading block in document
    order.  *stats* carries parser versions (empty for stdlib parsers).
    """

    schema_version: Literal["normalized-doc/1.0"] = NORMALIZED_DOC_SCHEMA
    source_id: str
    source_version: str
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    doc_id: str = Field(pattern=r"^doc_[0-9a-f]{16}$")
    normalizer_version: Literal["norm-1.0.0"] = NORMALIZER_VERSION
    textnorm_version: str = TEXTNORM_VERSION
    format: str
    profile: str | None = None
    rules_fingerprint: str = Field(min_length=1)
    language: str
    title: str
    blocks: list[Block] = Field(min_length=1)
    full_text: str = Field(min_length=1)
    full_text_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    headings: list[list[str]] = Field(default_factory=list)
    stats: dict[str, str] = Field(default_factory=dict)


def assemble_doc(
    *,
    source_id: str,
    source_version: str,
    source_sha256: str,
    format: str,
    profile: str | None,
    rules_fingerprint: str,
    language: str,
    title: str,
    kept: Sequence[tuple[RawBlock, str, Sequence[str]]],
    stats: Mapping[str, str] | None = None,
) -> NormalizedDoc:
    """Build a :class:`NormalizedDoc` from the kept ``(block, topic, labels)`` rows.

    *kept* holds the parser rows the section rules included, each paired with the
    deciding rule's topic and applicable labels (Task 2's ``decide`` provides
    them; excluded rows never reach this function).  The text of every row is
    :func:`~wsi_ai.text.normalize.clean_text` again, so ``full_text`` is exactly
    the joined block texts and every ``full_text[char_start:char_end] == text``.
    Rows that clean to nothing are skipped.  No non-heading row kept raises
    ``empty_document`` (D-21, D-22).
    """
    texts: list[str] = []
    rows: list[tuple[RawBlock, str, list[str]]] = []
    for raw, topic, labels in kept:
        text = clean_text(raw.text)
        if not text:
            continue
        texts.append(text)
        rows.append((raw, topic, list(labels)))
    if not any(raw.block_type != "heading" for raw, _, _ in rows):
        raise NormalizationError("empty_document", reason="empty_document")
    full_text = BLOCK_SEPARATOR.join(texts)
    blocks: list[Block] = []
    offset = 0
    for ordinal, (raw, topic, labels) in enumerate(rows):
        text = texts[ordinal]
        start = offset
        end = start + len(text)
        assert full_text[start:end] == text
        blocks.append(
            Block(
                ordinal=ordinal,
                section_path=list(raw.section_path),
                block_type=raw.block_type,  # type: ignore[arg-type]
                text=text,
                char_start=start,
                char_end=end,
                topic=topic,
                applicable_labels=labels,
            )
        )
        offset = end + len(BLOCK_SEPARATOR)
    return NormalizedDoc(
        source_id=source_id,
        source_version=source_version,
        source_sha256=source_sha256,
        doc_id=compute_doc_id(source_id, source_sha256),
        format=format,
        profile=profile,
        rules_fingerprint=rules_fingerprint,
        language=language,
        title=title,
        blocks=blocks,
        full_text=full_text,
        full_text_sha256=sha256_hex(full_text.encode("utf-8")),
        headings=[list(raw.section_path) for raw, _, _ in rows if raw.block_type == "heading"],
        stats=dict(stats or {}),
    )


def write_normalized_doc(
    normalized_root: Path | str,
    doc: NormalizedDoc,
    exclusions: Mapping[str, Any],
) -> Path:
    """Write ``doc.json`` and ``exclusions.json`` atomically; return the version dir.

    Both files go through :func:`~wsi_ai.knowledge._fsio.ensure_within`, so a
    hostile ``source_id`` / ``source_version`` can never escape *normalized_root*.
    """
    root = Path(normalized_root)
    version_dir = root / doc.source_id / doc.source_version
    doc_path = ensure_within(root, version_dir / "doc.json")
    exclusions_path = ensure_within(root, version_dir / "exclusions.json")
    atomic_write_bytes(doc_path, canonical_json_line(doc.model_dump(mode="json")))
    atomic_write_bytes(exclusions_path, canonical_json_line(dict(exclusions)))
    return doc_path.parent


def load_normalized_doc(
    knowledge_data_dir: Path | str, source_id: str, source_version: str
) -> NormalizedDoc:
    """Load and re-verify the normalised document (T-11-38).

    Raises ``parse_error`` / ``full_text_sha256_mismatch`` when the stored text
    no longer hashes to the stored sha, and ``parse_error`` for an unreadable or
    invalid ``doc.json``: a corrupted document is never returned partially.
    """
    data_root = Path(knowledge_data_dir)
    doc_path = ensure_within(
        data_root, data_root / "normalized" / source_id / source_version / "doc.json"
    )
    try:
        payload = doc_path.read_bytes()
    except OSError:
        raise NormalizationError(
            "parse_error", reason="parse_error", detail="doc_json_unreadable"
        ) from None
    try:
        doc = NormalizedDoc.model_validate(json.loads(payload.decode("utf-8")))
    except (ValueError, UnicodeDecodeError):
        raise NormalizationError(
            "parse_error", reason="parse_error", detail="doc_json_invalid"
        ) from None
    if doc.full_text_sha256 != sha256_hex(doc.full_text.encode("utf-8")):
        raise NormalizationError(
            "parse_error", reason="parse_error", detail="full_text_sha256_mismatch"
        )
    return doc
