"""The ``chunk-payload/1.0`` schema: self-verifying chunk payloads (KB-04, D-28).

Every chunk is one :class:`ChunkPayload`: the paper's metadata fields (source
identifier, publication year, document section, guideline context, citation
trace, document id), the exact ``full_text`` span, and flags the safety layers
trust.  Validators recompute ``text_sha256`` and ``chunk_id`` from the stored
fields, so a tampered payload is refused at parse time (T-11-51); the schema
itself forbids dosage content via ``contains_dosage: Literal[False]`` (T-11-52,
D-24 layer 3).

``TOPICS`` is payload-owned but pinned equal to
:data:`wsi_ai.knowledge.registry.SECTION_TOPICS`; ``EVIDENCE_TYPES`` is the
registry tuple itself (the same object, never a copy).

``schema_projection`` snapshots a pydantic-upgrade-stable projection of the
JSON schema (field names, types, required, enum/const values) instead of the
raw ``model_json_schema()`` output (RESEARCH Pitfall 11).

stdlib, pydantic and the Phase 11 foundation only; API-safe.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from wsi_ai.knowledge.canonical import sha256_hex
from wsi_ai.knowledge.ids import compute_chunk_id
from wsi_ai.knowledge.registry import EVIDENCE_TYPES, SECTION_TOPICS
from wsi_ai.text.normalize import nfc

#: Schema tag stored on every payload (D-28).
PAYLOAD_SCHEMA = "chunk-payload/1.0"

#: Topic vocabulary (D-28); covers every topic in 12 D-15.  Payload owns this
#: tuple; 11-18 pins it equal to ``registry.SECTION_TOPICS``.
TOPICS: tuple[str, ...] = tuple(SECTION_TOPICS)

_HTTPS_URL_RE = re.compile(r"^https://[^\s/]+(?:/\S*)?$")
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
_CHUNK_ID_RE = r"^chk_[0-9a-f]{16}$"
_DOC_ID_RE = r"^doc_[0-9a-f]{16}$"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PayloadLicence(_Model):
    """Licence slice carried on every chunk (D-28)."""

    id: str = Field(min_length=1)
    display_allowed: StrictBool
    display_translation: StrictBool
    #: The credit line, or else the licence label.
    attribution: str = Field(min_length=1)


class Citation(_Model):
    """Rendered citation trace plus the locator it cites (D-29)."""

    text: str = Field(min_length=1)
    locator: str = Field(min_length=1)


class ChunkFlags(_Model):
    """Per-chunk safety and size flags (D-28)."""

    synthetic: StrictBool
    #: Always false: the schema itself forbids dosage content (T-11-52).
    contains_dosage: Literal[False]
    first_party: StrictBool
    undersized: StrictBool


class ChunkPayload(_Model):
    """One chunk with the paper's metadata fields (D-28, ``chunk-payload/1.0``).

    ``dup_index`` is a stored field (not derived) so that ``chunk_id``
    recomputes: it counts identical ``(section_path, text)`` pairs within one
    source in chunk-ordinal order (D-27; a D-28 completion recorded here).
    """

    schema_version: str = Field(default=PAYLOAD_SCHEMA, frozen=True)
    chunk_id: str = Field(pattern=_CHUNK_ID_RE)
    chunk_ordinal: int = Field(ge=0)
    doc_id: str = Field(pattern=_DOC_ID_RE)
    source_id: str = Field(min_length=1)
    source_version: str = Field(min_length=1)
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    publication_year: int = Field(ge=1900, le=2100)
    section: str = Field(min_length=1)
    guideline_context: str = Field(min_length=1)
    citation: Citation
    title: str = Field(min_length=1)
    publisher: str = Field(min_length=1)
    #: https URL; null for first-party sources only.
    url: str | None = Field(default=None)
    section_path: list[str] = Field(min_length=1)
    merged_sections: list[str] = Field(default_factory=list)
    licence: PayloadLicence
    retrieved_at: str = Field(min_length=1)
    language: str = Field(min_length=1)
    jurisdiction: str = Field(min_length=1)
    audience: str = Field(min_length=1)
    evidence_type: str = Field(min_length=1)
    classification_edition: str | None = Field(default=None)
    topic: str = Field(min_length=1)
    applicable_labels: list[str] = Field(min_length=1)
    block_types: list[str] = Field(min_length=1)
    text: str = Field(min_length=1)
    text_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    embed_text_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    char_start: int = Field(ge=0)
    char_end: int = Field(gt=0)
    token_count_est: int = Field(ge=0)
    token_count_embedder: int | None = Field(default=None, ge=0)
    chunker_version: str = Field(min_length=1)
    normalizer_version: str = Field(min_length=1)
    flags: ChunkFlags
    dup_index: int = Field(default=1, ge=1)

    @model_validator(mode="after")
    def _check_text_nfc(self) -> ChunkPayload:
        if self.text != nfc(self.text):
            raise ValueError("text is not NFC-normalised")
        return self

    @model_validator(mode="after")
    def _check_hashes_and_id(self) -> ChunkPayload:
        if self.text_sha256 != sha256_hex(self.text.encode("utf-8")):
            raise ValueError("text_sha256 does not recompute from text")
        expected = compute_chunk_id(
            self.source_id, self.section_path, self.text, self.dup_index
        )
        if self.chunk_id != expected:
            raise ValueError("chunk_id does not recompute from source, path and text")
        return self

    @model_validator(mode="after")
    def _check_span(self) -> ChunkPayload:
        if not self.char_start < self.char_end:
            raise ValueError("char_start must be below char_end")
        return self

    @model_validator(mode="after")
    def _check_vocabularies(self) -> ChunkPayload:
        if self.topic not in TOPICS:
            raise ValueError("topic outside TOPICS")
        if self.evidence_type not in EVIDENCE_TYPES:
            raise ValueError("evidence_type outside EVIDENCE_TYPES")
        return self

    @model_validator(mode="after")
    def _check_first_party(self) -> ChunkPayload:
        if self.flags.first_party != (self.evidence_type == "project_statement"):
            raise ValueError("first_party must equal evidence_type == project_statement")
        return self

    @model_validator(mode="after")
    def _check_synthetic(self) -> ChunkPayload:
        # A fixture source id forces the synthetic flag (D-28); the snapshot
        # side (registry flags.synthetic) is set by build_payloads.
        if self.source_id.casefold().startswith(("synthetic_", "evalfixture_")) and (
            self.flags.synthetic is not True
        ):
            raise ValueError("fixture source_id requires flags.synthetic")
        return self

    @model_validator(mode="after")
    def _check_url(self) -> ChunkPayload:
        if self.url is None:
            if not self.flags.first_party:
                raise ValueError("null url is allowed for first-party sources only")
        elif _HTTPS_URL_RE.match(self.url) is None:
            raise ValueError("url must be https")
        return self


def _branch_type(branch: dict[str, Any]) -> str:
    if "$ref" in branch:
        return "object"
    if "const" in branch:
        value = branch["const"]
        return "null" if value is None else ("boolean" if isinstance(value, bool) else "string")
    return str(branch.get("type", "object"))


def _property_projection(prop: dict[str, Any]) -> dict[str, Any]:
    """One field's ``{type}`` plus ``enum``/``const`` when present."""
    if "const" in prop:
        out: dict[str, Any] = {"type": _branch_type(prop), "const": prop["const"]}
        return out
    if "anyOf" in prop:
        types = sorted({_branch_type(branch) for branch in prop["anyOf"]})
        out = {"type": " | ".join(types)}
        return out
    if "allOf" in prop and all("$ref" in branch for branch in prop["allOf"]):
        return {"type": "object"}
    prop_type = str(prop.get("type", "object"))
    if prop_type == "array":
        items = prop.get("items", {})
        return {"type": f"array[{_branch_type(items)}]"}
    out = {"type": prop_type}
    if "enum" in prop:
        out["enum"] = sorted(prop["enum"])
    return out


def schema_projection(model: type[BaseModel]) -> dict[str, Any]:
    """A pydantic-upgrade-stable projection of ``model.model_json_schema()``.

    Only sorted field names, JSON types, the sorted required list and
    enum/const values are kept; titles, descriptions, ``$defs`` names and
    every other version-sensitive decoration are dropped (Pitfall 11), so a
    pydantic minor upgrade cannot churn the golden snapshot unless the schema
    genuinely changed.
    """
    schema = model.model_json_schema()
    properties = schema.get("properties", {})
    return {
        "fields": {
            name: _property_projection(properties[name]) for name in sorted(properties)
        },
        "required": sorted(schema.get("required", [])),
    }
