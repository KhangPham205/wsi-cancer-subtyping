"""The single structured answer contract ``answer/1.0`` (D-47, D-48, D-49).

Every answer the renderer produces is one :class:`AnswerContract`: code-owned
fixed blocks plus validated LLM segments with stable block ids, full evidence
fields (including the Phase 15 field set and the fixture flag), safety
actions, grounding counts, and provenance.  Phase 15 consumes the pydantic
model plus its JSON-schema snapshot
(``tests/fixtures/generation/answer_contract.schema.json``); Phase 17 scores
LLM blocks via ``owner``; 13-07 stores the contract in the audit.

Raw LLM output, removed sentences, and rewritten text never appear here: they
live only in the gated audit attempt row (D-49).  Provider or precondition
errors produce no contract at all — the error is raised and audited, and
nothing is invented (D-48).

Only stdlib + pydantic; importing this module must not import torch.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

__all__ = [
    "ANSWER_SCHEMA_VERSION",
    "OUTCOME_DETAILS",
    "AnswerContract",
    "Block",
    "ContractEvidenceItem",
    "EvidenceAttribution",
    "EvidenceLicence",
    "GroundingCounts",
    "Provenance",
    "QuestionEcho",
    "RetrievalInfo",
    "RuleApplied",
    "SafetyBlock",
    "Segment",
]

#: The contract schema version (D-51 ``answer_schema``).
ANSWER_SCHEMA_VERSION = "answer/1.0"

#: The locked outcome/detail table (D-48).  Phase 15 shows the emergency
#: badge rather than "Out of scope" for ``urgent_template``/``crisis_template``.
OUTCOME_DETAILS: dict[str, tuple[str, ...]] = {
    "generated": ("clean", "unanswerable"),
    "repaired": ("auto_fixed", "repaired", "redacted"),
    "fallback": (
        "validation_failed",
        "insufficient_evidence",
        "evidence_all_dropped",
        "render_invariant_failed",
    ),
    "refused": ("router_template", "urgent_template", "crisis_template"),
}

#: Rule actions visible in ``safety.rules_applied`` (D-47).
RULE_ACTIONS: tuple[str, ...] = ("removed", "replaced", "appended")


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Segment(_Model):
    """One render segment: ``{text}``, ``{cite: [n]}``, or ``{cite_model}`` (D-47).

    Exactly one of the three shapes is set.  ``cite`` holds 1-based evidence
    ordinals (E1 → 1); ``cite_model`` marks the code-owned result statement.
    """

    text: str | None = None
    cite: list[int] | None = None
    cite_model: bool | None = None

    @model_validator(mode="after")
    def _check_exactly_one(self) -> Segment:
        shapes = (
            self.text is not None,
            self.cite is not None,
            self.cite_model is not None,
        )
        if sum(shapes) != 1:
            raise ValueError("a segment holds exactly one of text/cite/cite_model")
        if self.text is not None and not self.text:
            raise ValueError("a text segment must be non-empty")
        if self.cite is not None and (
            not self.cite or any(not isinstance(n, int) or n < 1 for n in self.cite)
        ):
            raise ValueError("a cite segment holds 1-based evidence ordinals")
        if self.cite_model is not None and self.cite_model is not True:
            raise ValueError("cite_model must be true when present")
        return self


class Block(_Model):
    """One answer block with a stable id and exactly one content shape (D-47)."""

    block_id: str = Field(pattern=r"^b\d{2}-.+$")
    type: Literal["paragraph", "bullets", "callout"]
    role: str = Field(min_length=1)
    owner: Literal["code", "llm"]
    variant: Literal["emergency", "safety", "synthetic", "info"] | None = None
    title: str | None = None
    segments: list[Segment] | None = None
    items: list[list[Segment]] | None = None

    @model_validator(mode="after")
    def _check_exactly_one(self) -> Block:
        if (self.segments is None) == (self.items is None):
            raise ValueError("a block holds exactly one of segments/items")
        if self.segments is not None and not self.segments:
            raise ValueError("segments must be non-empty")
        if self.items is not None and (
            not self.items or any(not row for row in self.items)
        ):
            raise ValueError("items must hold at least one non-empty row")
        return self


class EvidenceLicence(_Model):
    """The evidence licence triple (D-47)."""

    id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    url: str | None = None


class EvidenceAttribution(_Model):
    """The rendered attribution of one evidence item (D-45)."""

    citation: str | None = None
    credit_line: str = Field(min_length=1)
    translation_notice: str | None = None
    no_endorsement: str | None = None
    as_at: str | None = None


class RetrievalInfo(_Model):
    """How one evidence item was retrieved (D-47)."""

    rank: int = Field(ge=0)
    score: float
    method: Literal["dense", "kg_expansion"]
    facet_id: str | None = None


class ContractEvidenceItem(_Model):
    """One rendered source: the full Phase 15 field set (D-47).

    ``project_statement`` chunks never appear here (D-16).  ``fixture`` is
    ``is_fixture_source(source_id, flags)`` (R-32); ``display_translation``
    is boolean with ``notice_required`` mapped to true (D-45).
    """

    n: int = Field(ge=1)
    cite_key: str = Field(pattern=r"^E[1-8]$")
    cited: bool
    chunk_id: str = Field(min_length=1)
    doc_id: str | None = None
    source_id: str = Field(min_length=1)
    source_version: str | None = None
    title: str = Field(min_length=1)
    publisher: str = Field(min_length=1)
    year: int | None = None
    section: str | None = None
    guideline_context: str | None = None
    url: str | None = None
    language: str | None = None
    snippet: str | None = None
    snippet_withheld: Literal["grounding_only"] | None = None
    retrieved_at: str | None = None
    licence: EvidenceLicence
    display_allowed: bool
    display_translation: bool
    attribution: EvidenceAttribution
    retrieval: RetrievalInfo
    kg_path: list[str] = Field(default_factory=list)
    fixture: bool = False

    @model_validator(mode="after")
    def _check_snippet_discipline(self) -> ContractEvidenceItem:
        if (self.snippet is None) == (self.snippet_withheld is None):
            raise ValueError("evidence carries a snippet or a withholding reason, never both/neither")
        return self


class RuleApplied(_Model):
    """One user-visible safety edit (D-47).

    Only visible changes are listed: repairs (``replaced``), last-attempt
    drops (``removed``), R-LINK-01 strips of visible text (``removed``), and
    R-REF-01 default specialists (``appended``).  Logged-only verdicts and
    the lone-``<`` glyph mapping stay in the audit.  Phase 15's
    "Safety-edited" expander reads these ``rule_messages.*`` keys.
    """

    rule_id: str = Field(min_length=1)
    action: Literal["removed", "replaced", "appended"]
    section: str = Field(min_length=1)
    message_key: str = Field(min_length=1)


class SafetyBlock(_Model):
    """The safety slice of the contract (D-47)."""

    filter_version: Literal["rules_v1"] = "rules_v1"
    router_version: str | None = None
    route: dict[str, Any] | None = None
    rules_applied: list[RuleApplied] = Field(default_factory=list)
    fallback_reason: str | None = None
    attempts: int = Field(default=0, ge=0)
    repairs: int = Field(default=0, ge=0)
    input_flags: list[str] = Field(default_factory=list)


class GroundingCounts(_Model):
    """Citation/number/glossary grounding counts (D-47)."""

    sentences_total: int = Field(ge=0)
    sentences_cited: int = Field(ge=0)
    sentences_dropped: int = Field(ge=0)
    citation_validation: Literal["passed", "not_applicable"]
    numbers_checked: int = Field(ge=0)
    numbers_grounded: int = Field(ge=0)
    glossary_terms_checked: int = Field(ge=0)
    glossary_terms_grounded: int = Field(ge=0)


class QuestionEcho(_Model):
    """The follow-up question echo (D-47)."""

    text: str = Field(min_length=1, max_length=500)
    category: str = Field(min_length=1)
    redactions: int = Field(ge=0)
    truncated: bool


class Provenance(_Model):
    """Request, model, LLM/prompts, retrieval, versions, and timing (D-47)."""

    generation_request_id: str | None = None
    inference_id: str | None = None
    model_provenance: str | None = None
    honesty_level: Literal["TRAINED-ON-REAL", "SYNTHETIC-TESTED"] | None = None
    llm_provider: str | None = None
    llm_model: str | None = None
    llm_model_digest: str | None = None
    ollama_version: str | None = None
    prompt_template: str | None = None
    prompt_templates: dict[str, str] = Field(default_factory=dict)
    prompt_set_version: str | None = None
    schema_sha256: str | None = None
    grounded_input_sha256: str | None = None
    embedding_model: str | None = None
    index_version: str | None = None
    kg_version: str | None = None
    qf_version: str | None = None
    retriever_version: str | None = None
    retrieval_signature: str | None = None
    ruleset_version: str | None = None
    router_version: str | None = None
    glossary_version: str | None = None
    texts_version: str | None = None
    generation_version: str | None = None
    generated_at: str | None = None
    latency_ms: float | None = None
    latency_breakdown_ms: dict[str, float] = Field(default_factory=dict)
    tokens_out: int | None = None


class AnswerContract(_Model):
    """One rendered answer (D-47, D-48, D-49)."""

    schema_version: Literal["answer/1.0"] = "answer/1.0"
    answer_id: str = Field(pattern=r"^(ins|ans)_[0-9a-f]{16}$")
    kind: Literal["insight", "followup"]
    language: Literal["en", "vi"]
    language_review: Literal["unverified", "reviewed"] | None = None
    outcome: Literal["generated", "repaired", "fallback", "refused"]
    outcome_detail: str = Field(min_length=1)
    synthetic: bool
    question: QuestionEcho | None = None
    blocks: list[Block] = Field(min_length=1)
    evidence: list[ContractEvidenceItem] = Field(default_factory=list)
    safety: SafetyBlock
    grounding: GroundingCounts
    provenance: Provenance = Field(default_factory=Provenance)

    @field_validator("language_review")
    @classmethod
    def _review_matches_language(cls, value: str | None, info: Any) -> str | None:
        language = (info.data or {}).get("language")
        if language == "en":
            if value is not None:
                raise ValueError("language_review is null for en")
            return None
        if value is None:
            raise ValueError("language_review carries the VI review status (unverified until UI-05)")
        return value

    @model_validator(mode="after")
    def _check_outcome_detail(self) -> AnswerContract:
        allowed = OUTCOME_DETAILS[self.outcome]
        if self.outcome_detail not in allowed:
            raise ValueError(f"outcome_detail {self.outcome_detail!r} is not in the {self.outcome} row")
        return AnswerContract._check_block_ids(self)

    @staticmethod
    def _check_block_ids(contract: AnswerContract) -> AnswerContract:
        """Block ids are stable within one answer: ``b{index:02d}-{role}``."""
        for index, block in enumerate(contract.blocks):
            if block.block_id != f"b{index:02d}-{block.role}":
                raise ValueError(f"block {index} id {block.block_id!r} is not stable")
        return contract
