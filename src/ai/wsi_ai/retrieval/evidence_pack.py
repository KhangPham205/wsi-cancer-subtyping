"""EvidencePack 1.0: the only retrieval → generation contract (D-33).

:class:`EvidencePack` is a pydantic ``forbid``/``frozen`` model over the full
D-33 shape: top level, index, retriever, input, plan queries, KG (seeds,
linked entities, referenced-only nodes, backed facts), items, dropped,
budget, content hash and timings.  Structural invariants are enforced at
parse time:

* item keys are contiguous ``E1..Ek`` in selection order;
* every fact carries non-empty evidence and every evidence key references a
  selected item key;
* ``dropped`` is sorted by stage order (floor, provenance, dedup, budget)
  then chunk id;
* ``nodes`` holds exactly the referenced nodes (seeds, linked entities and
  fact endpoints);
* ``ok`` packs carry items with reason ``complete``; ``insufficient_evidence``
  packs carry no items and no facts with an exact ``status_reason``;
* ``question`` and ``question_sha256`` agree, and the ``url`` metadata key is
  always present (null when the registry has no https URL).

:func:`dump_pack` / :func:`load_pack` are the dict helpers (the pack
serialises ``retriever.mode`` only when it is not hybrid, so hybrid pack
bytes stay stable — D-31); :func:`assert_backed_facts` runs before a pack is
returned and raises :exc:`BackedFactsInvariantError` on violation (D-29).
The content hash itself is computed through :mod:`wsi_ai.evidence_io`, the
single owner of ``evidence.json`` bytes (D-34) — this module never touches a
file.

Only stdlib, pydantic and the light :mod:`wsi_ai.retrieval.errors` (which is
stdlib-only through :mod:`wsi_ai.knowledge.errors`) are imported — never
``wsi_ai.knowledge``, torch or the synthetic testing support package (D-02, D-21).
"""

from __future__ import annotations

import re
from typing import Any, Literal
from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from wsi_ai.evidence_io import pack_content_sha256
from wsi_ai.retrieval import EVIDENCE_PACK_SCHEMA, RETRIEVER_VERSION, SUPPORTED_QF_VERSIONS
from wsi_ai.retrieval.errors import BackedFactsInvariantError

__all__ = [
    "EVIDENCE_PACK_SCHEMA_VALUE",
    "STATUS_REASONS",
    "STAGE_ORDER",
    "EvidencePack",
    "assert_backed_facts",
    "dump_pack",
    "load_pack",
]

#: The schema tag stored on every pack (D-33).
EVIDENCE_PACK_SCHEMA_VALUE = EVIDENCE_PACK_SCHEMA

#: The retriever version stamped on every pack (D-07: changing a default bumps this).
RETRIEVER_VERSION_VALUE = RETRIEVER_VERSION

#: Exact status reasons: ok packs are complete, empty selections are insufficient (D-30).
STATUS_REASONS: tuple[str, ...] = (
    "complete",
    "no_question_match",
    "no_candidates",
    "all_dropped",
)

#: D-33 dropped-stage order used by the contiguity sort.
STAGE_ORDER: tuple[str, ...] = ("floor", "provenance", "dedup", "budget")

_KEY_RE = r"^E[1-9][0-9]?$"
_CHUNK_ID_RE = r"^chk_[0-9a-f]{16}$"
_DOC_ID_RE = r"^doc_[0-9a-f]{16}$"
_SHA256_RE = r"^[0-9a-f]{64}$"
_INDEX_ID_RE = r"^idx_[0-9a-f]{16}$"
_KG_VERSION_RE = r"^kg_[0-9a-f]{16}$"
_HTTPS_URL_RE = re.compile(r"^https://[^\s/]+(?:/\S*)?$")


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PackIndex(_Model):
    """The index identity slice of a pack (D-33)."""

    vectors_id: str = Field(min_length=1)
    corpus_version: str = Field(min_length=1)
    payload_schema_version: str = Field(min_length=1)
    kg_schema_version: str = Field(min_length=1)
    embedding_model_id: str = Field(min_length=1)


class PackRetriever(_Model):
    """The retriever identity slice of a pack (D-31, D-33)."""

    config_sha256: str = Field(pattern=_SHA256_RE)
    templates_sha256: str = Field(pattern=_SHA256_RE)
    retrieval_signature: str = Field(min_length=1)
    mode: Literal["hybrid", "vector_only", "kg_only"] | None = None
    overrides: dict[str, Any] | None = None


class PackConfidence(_Model):
    """The confidence slice of a pack input (D-33; value rounded to 4 dp)."""

    value: float = Field(ge=0.0, le=1.0)
    calibrated: StrictBool
    band: Literal["low", "high"]


class PackInput(_Model):
    """The request slice of a pack (D-33)."""

    task_id: str = Field(pattern=r"^[a-z0-9_]{3,64}$")
    predicted_label: str = Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")
    label_node_id: str = Field(min_length=1)
    intent: Literal["summary", "next_steps", "follow_up"]
    question: str | None = None
    question_sha256: str | None = Field(default=None, pattern=_SHA256_RE)
    confidence: PackConfidence | None = None
    output_language: Literal["en", "vi"] = "en"

    @model_validator(mode="after")
    def _check_question_sha(self) -> PackInput:
        import hashlib

        if self.question is None:
            if self.question_sha256 is not None:
                raise ValueError("question_sha256 must be null without a question")
        else:
            expected = hashlib.sha256(self.question.encode("utf-8")).hexdigest()
            if self.question_sha256 != expected:
                raise ValueError("question_sha256 does not match the question")
        return self


class PackQuery(_Model):
    """One planned query recorded on a pack (D-33)."""

    facet_id: str = Field(min_length=1)
    origin: Literal["template", "confidence", "question", "anchor"]
    text: str = Field(min_length=1)
    sha256: str = Field(pattern=_SHA256_RE)
    weight: float
    kg_terms: list[str] = Field(default_factory=list)


class PackSeed(_Model):
    """One KG seed recorded on a pack (D-33)."""

    node_id: str = Field(min_length=1)
    weight: float
    origin: Literal["label", "question", "pathway_root"]


class PackLinked(_Model):
    """One linked entity recorded on a pack (D-33)."""

    node_id: str = Field(min_length=1)
    matched_key: str = Field(min_length=1)
    lang: Literal["en", "vi"]
    start: int = Field(ge=0)
    end: int = Field(ge=0)
    via: Literal["exact", "stripped"]

    @model_validator(mode="after")
    def _check_span(self) -> PackLinked:
        if not self.start < self.end:
            raise ValueError("start must be below end")
        return self


class PackNode(_Model):
    """One referenced KG node: the breadcrumb slice for Phase 15 (D-33)."""

    type: str = Field(min_length=1)
    name_en: str = Field(min_length=1)
    name_vi: str = Field(min_length=1)


class PackFact(_Model):
    """One backed KG fact: a traversed edge with non-empty E-key evidence (D-29)."""

    edge_id: str = Field(min_length=1)
    subject: str = Field(min_length=1)
    subject_name_en: str = Field(min_length=1)
    relation: str = Field(min_length=1)
    object: str = Field(min_length=1)
    object_name_en: str = Field(min_length=1)
    qualifier_en: str | None = None
    evidence: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def _check_evidence_keys(self) -> PackFact:
        for key in self.evidence:
            if not re.fullmatch(r"E[1-9][0-9]?", key):
                raise ValueError(f"fact evidence key {key!r} is not an E-key")
        return self


class PackVectorSignal(_Model):
    """One vector route behind an item (D-33)."""

    facet_id: str = Field(min_length=1)
    rank: int = Field(ge=1)
    cosine: float


class PackKgSignal(_Model):
    """One KG route behind an item (D-33)."""

    edge_id: str = Field(min_length=1)
    hop: int = Field(ge=1)
    seed: str = Field(min_length=1)
    path: list[str] = Field(default_factory=list)


class PackSignals(_Model):
    """The retrieval signals of one item (D-33)."""

    vector: list[PackVectorSignal] = Field(default_factory=list)
    kg: list[PackKgSignal] = Field(default_factory=list)


class PackCitation(_Model):
    """The rendered citation trace plus its locator (D-33)."""

    text: str = Field(min_length=1)
    locator: str = Field(min_length=1)


class PackLicence(_Model):
    """The licence slice carried on every item (D-33)."""

    id: str = Field(min_length=1)
    display_allowed: StrictBool
    attribution: str = Field(min_length=1)


class PackMetadata(_Model):
    """The chunk metadata of one item (D-33).

    ``url`` is always present and null when the registry has no https URL;
    ``jurisdiction`` is always present and nullable.
    """

    source_id: str = Field(min_length=1)
    doc_id: str = Field(pattern=_DOC_ID_RE)
    source_version: str = Field(min_length=1)
    source_sha256: str = Field(pattern=_SHA256_RE)
    title: str = Field(min_length=1)
    publisher: str = Field(min_length=1)
    url: str | None = None
    publication_year: int = Field(ge=1900, le=2100)
    section: str = Field(min_length=1)
    section_path: list[str] = Field(min_length=1)
    guideline_context: str = Field(min_length=1)
    citation: PackCitation
    licence: PackLicence
    language: str = Field(min_length=1)
    retrieved_at: str = Field(min_length=1)
    jurisdiction: str | None = None
    evidence_type: str = Field(min_length=1)
    topic: str = Field(min_length=1)
    applicable_labels: list[str] = Field(min_length=1)
    char_start: int = Field(ge=0)
    char_end: int = Field(gt=0)
    token_count_est: int = Field(ge=0)
    text_sha256: str = Field(pattern=_SHA256_RE)

    @model_validator(mode="after")
    def _check_url_and_span(self) -> PackMetadata:
        if self.url is not None and _HTTPS_URL_RE.match(self.url) is None:
            raise ValueError("url must be https")
        if not self.char_start < self.char_end:
            raise ValueError("char_start must be below char_end")
        return self


class PackFlags(_Model):
    """The per-item flags: ``synthetic`` comes from ``is_fixture_source`` (R-32)."""

    synthetic: StrictBool


class PackItem(_Model):
    """One selected chunk with its key, signals and display text (D-33)."""

    key: str = Field(pattern=_KEY_RE)
    chunk_id: str = Field(pattern=_CHUNK_ID_RE)
    fused_rank: int = Field(ge=1)
    fused_score: float
    selected_by: Literal["facet_first", "score_fill"]
    facet_id: str | None = None
    signals: PackSignals = Field(default_factory=PackSignals)
    text: str = Field(min_length=1)
    metadata: PackMetadata
    flags: PackFlags


class PackDropped(_Model):
    """One dropped chunk with its stage, reason and originating list (D-33)."""

    chunk_id: str = Field(min_length=1)
    stage: Literal["floor", "provenance", "dedup", "budget"]
    reason: str = Field(min_length=1)
    list_id: str | None = None


class PackBudget(_Model):
    """The budget slice of a pack (D-33)."""

    max_items: int = Field(ge=0)
    max_tokens_est: int = Field(ge=0)
    per_source_cap: int = Field(ge=0)
    used_items: int = Field(ge=0)
    used_tokens_est: int = Field(ge=0)


class PackTimings(_Model):
    """The per-stage timings of a pack: never part of the content hash (D-33)."""

    hydrate: float = Field(ge=0.0)
    embed: float = Field(ge=0.0)
    search: float = Field(ge=0.0)
    kg: float = Field(ge=0.0)
    fuse: float = Field(ge=0.0)
    provenance: float = Field(ge=0.0)
    select: float = Field(ge=0.0)
    total: float = Field(ge=0.0)


class EvidencePack(_Model):
    """One retrieval EvidencePack 1.0 (D-33)."""

    schema_version: Literal["evidence-pack/1.0"] = "evidence-pack/1.0"
    status: Literal["ok", "insufficient_evidence"]
    status_reason: str
    synthetic: StrictBool
    index_id: str = Field(pattern=_INDEX_ID_RE)
    kg_version: str = Field(pattern=_KG_VERSION_RE)
    qf_version: Literal["qf-1.0.0"] = "qf-1.0.0"
    retriever_version: Literal["graphrag-rrf-1.0.0", "graphrag-rrf-1.0.1"] = "graphrag-rrf-1.0.1"
    index: PackIndex
    retriever: PackRetriever
    input: PackInput
    plan_sha256: str = Field(pattern=_SHA256_RE)
    queries: list[PackQuery] = Field(default_factory=list)
    kg: PackKg
    items: list[PackItem] = Field(default_factory=list)
    dropped: list[PackDropped] = Field(default_factory=list)
    budget: PackBudget
    content_sha256: str = Field(pattern=_SHA256_RE)
    timings_ms: PackTimings = Field(default_factory=lambda: PackTimings(
        hydrate=0.0, embed=0.0, search=0.0, kg=0.0,
        fuse=0.0, provenance=0.0, select=0.0, total=0.0,
    ))

    @model_validator(mode="after")
    def _check_keys_contiguous(self) -> EvidencePack:
        expected = [f"E{position}" for position in range(1, len(self.items) + 1)]
        actual = [item.key for item in self.items]
        if actual != expected:
            raise ValueError(f"item keys must be contiguous E1..Ek, got {actual!r}")
        return self

    @model_validator(mode="after")
    def _check_dropped_order(self) -> EvidencePack:
        order = {stage: position for position, stage in enumerate(STAGE_ORDER)}
        keys = [(order[drop.stage], drop.chunk_id) for drop in self.dropped]
        if keys != sorted(keys):
            raise ValueError("dropped must be sorted by stage then chunk_id")
        return self

    @model_validator(mode="after")
    def _check_status(self) -> EvidencePack:
        if self.status_reason not in STATUS_REASONS:
            raise ValueError(f"status_reason must be one of {STATUS_REASONS!r}")
        if self.status == "ok":
            if self.status_reason != "complete":
                raise ValueError("ok packs carry status_reason complete")
            if not self.items:
                raise ValueError("ok packs carry at least one item")
        else:
            if self.status_reason == "complete":
                raise ValueError("insufficient_evidence packs never carry complete")
            if self.items:
                raise ValueError("insufficient_evidence packs carry no items")
            if self.kg.facts:
                raise ValueError("insufficient_evidence packs carry no facts")
        return self

    @model_validator(mode="after")
    def _check_kg_references(self) -> EvidencePack:
        keys = {item.key for item in self.items}
        for fact in self.kg.facts:
            missing = [key for key in fact.evidence if key not in keys]
            if missing:
                raise ValueError(f"fact {fact.edge_id!r} references unselected keys {missing!r}")
        referenced = (
            {seed.node_id for seed in self.kg.seeds}
            | {entity.node_id for entity in self.kg.linked_entities}
            | {node for fact in self.kg.facts for node in (fact.subject, fact.object)}
        )
        if set(self.kg.nodes) != referenced:
            raise ValueError("nodes must hold exactly the referenced nodes")
        return self

    def with_hash(self) -> EvidencePack:
        """Return a copy with ``content_sha256`` computed over the pack (D-33).

        The hash excludes ``timings_ms`` and ``content_sha256`` itself, so two
        packs that differ only in timings hash identically.
        """
        data = dump_pack(self)
        data.pop("content_sha256", None)
        data.pop("timings_ms", None)
        return self.model_copy(update={"content_sha256": pack_content_sha256(data)})


class PackKg(_Model):
    """The KG slice of a pack: seeds, links, referenced-only nodes, backed facts (D-29)."""

    seeds: list[PackSeed] = Field(default_factory=list)
    linked_entities: list[PackLinked] = Field(default_factory=list)
    nodes: dict[str, PackNode] = Field(default_factory=dict)
    facts: list[PackFact] = Field(default_factory=list)


EvidencePack.model_rebuild()


def dump_pack(pack: EvidencePack) -> dict[str, Any]:
    """Serialise *pack* to a JSON-safe mapping (D-31, D-33).

    ``retriever.mode`` is emitted only when it is not hybrid (a hybrid or
    unset mode is dropped, so hybrid pack bytes stay stable); a null
    ``retriever.overrides`` is dropped the same way.  Every other null —
    ``question``, ``url``, ``qualifier_en``, ``jurisdiction``, ``facet_id`` —
    stays present.
    """
    data = pack.model_dump(mode="json")
    retriever = data.get("retriever")
    if isinstance(retriever, dict):
        if retriever.get("mode") in (None, "hybrid"):
            retriever.pop("mode", None)
        if retriever.get("overrides") is None:
            retriever.pop("overrides", None)
    return data


def load_pack(data: Mapping[str, Any]) -> EvidencePack:
    """Parse and content-verify one pack mapping (D-33, D-34).

    Raises :exc:`pydantic.ValidationError` on a shape violation and
    :exc:`ValueError` when ``content_sha256`` does not recompute through
    :mod:`wsi_ai.evidence_io`.
    """
    pack = EvidencePack.model_validate(dict(data))
    if pack.with_hash().content_sha256 != pack.content_sha256:
        raise ValueError("content_sha256 does not match the pack content")
    return pack


def assert_backed_facts(pack: EvidencePack | Mapping[str, Any]) -> None:
    """Assert every fact is backed by a selected item (D-29).

    Accepts a parsed pack or a raw mapping (so invariant tests can probe
    unparsable shapes too).  Raises :exc:`BackedFactsInvariantError` when a
    fact carries empty evidence or references a key no selected item holds.
    """
    if isinstance(pack, EvidencePack):
        data = dump_pack(pack)
    elif isinstance(pack, Mapping):
        data = dict(pack)
    else:
        raise BackedFactsInvariantError(
            "a pack mapping is required to check backed facts.",
            reason="grounding_failed",
            detail=type(pack).__name__,
        )
    items = data.get("items")
    facts = data.get("kg", {}).get("facts") if isinstance(data.get("kg"), Mapping) else None
    keys = set()
    if isinstance(items, list):
        for item in items:
            if isinstance(item, Mapping) and isinstance(item.get("key"), str):
                keys.add(item["key"])
    if not isinstance(facts, list):
        raise BackedFactsInvariantError(
            "a pack fact list is required to check backed facts.",
            reason="grounding_failed",
            detail="missing_facts",
        )
    for fact in facts:
        evidence = fact.get("evidence") if isinstance(fact, Mapping) else None
        edge = fact.get("edge_id") if isinstance(fact, Mapping) else None
        if not isinstance(evidence, list) or not evidence:
            raise BackedFactsInvariantError(
                f"fact {edge!r} carries no evidence.",
                reason="grounding_failed",
                detail="empty_evidence",
            )
        missing = [key for key in evidence if key not in keys]
        if missing:
            raise BackedFactsInvariantError(
                f"fact {edge!r} references unselected keys.",
                reason="grounding_failed",
                detail=",".join(sorted(str(key) for key in missing)),
            )


assert EVIDENCE_PACK_SCHEMA_VALUE == "evidence-pack/1.0"
assert RETRIEVER_VERSION_VALUE == "graphrag-rrf-1.0.1"
assert "qf-1.0.0" in SUPPORTED_QF_VERSIONS
