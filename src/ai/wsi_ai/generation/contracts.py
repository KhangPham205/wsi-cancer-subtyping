"""Grounded-input contract plus shared request types (D-14, GEN-02 slice).

Every model is ``extra="forbid", frozen=True`` and round-trips through
``model_dump(mode="json")`` / ``model_validate``, because Phase 14 persists
:class:`SanitizedQuestion` and rebuilds it in the worker (R-35).

Deliberately excluded: model ids, URLs, licences, training summaries and
citation text (a minimisation of GENERATION §5.1).

Only stdlib plus pydantic; importing this module must not import torch.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

__all__ = [
    "CITE_ID_RE",
    "ClassEntry",
    "EvidenceItem",
    "EvidenceSource",
    "Glossary",
    "GlossaryTerm",
    "GroundedInput",
    "KGFact",
    "ModelOutputBlock",
    "QuestionBlock",
    "RouteDecision",
    "SanitizedQuestion",
    "TaskBlock",
]

#: ``E1``–``E8`` (D-14: 1–8 contiguous evidence items).
CITE_ID_RE = r"^E[1-8]$"

_HEX64_RE = r"^[0-9a-f]{64}$"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ClassEntry(_Model):
    """One task class with its EN/VI display names."""

    label: str = Field(min_length=1, max_length=32)
    name_en: str = Field(min_length=1)
    name_vi: str = Field(min_length=1)


class TaskBlock(_Model):
    """The task slice of the grounded input."""

    task_id: str = Field(pattern=r"^[a-z0-9_]{3,64}$")
    class_list: list[ClassEntry] = Field(min_length=2, max_length=8)
    scope: str = Field(min_length=1)


class ModelOutputBlock(_Model):
    """The whitelisted model-output slice (calibrated-ness from the helper only)."""

    cite_id: Literal["M1"] = "M1"
    predicted_label: str = Field(min_length=1, max_length=32)
    model_confidence: float = Field(ge=0.0, le=1.0)
    model_confidence_meaning: str = Field(min_length=1)
    calibrated: bool
    model_provenance: str = Field(min_length=1)
    honesty_level: Literal["TRAINED-ON-REAL", "SYNTHETIC-TESTED"]
    encoder_note: str = Field(min_length=1)
    heatmap_note: str = Field(min_length=1)


class EvidenceSource(_Model):
    """The citable source slice (paper payload fields plus title/publisher/language)."""

    source_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    publisher: str = Field(min_length=1)
    publication_year: int = Field(ge=1900, le=2100)
    section: str = Field(min_length=1)
    guideline_context: str = Field(min_length=1)
    doc_id: str = Field(pattern=r"^doc_[0-9a-f]{16}$")
    language: Literal["en", "vi"]


class EvidenceItem(_Model):
    """One E-citable evidence item (text ≤ 2400 chars)."""

    cite_id: str = Field(pattern=CITE_ID_RE)
    text: str = Field(min_length=1, max_length=2400)
    source: EvidenceSource


class KGFact(_Model):
    """One backed KG fact: non-empty evidence ⊆ item keys."""

    subject: str = Field(min_length=1)
    relation: str = Field(min_length=1)
    object: str = Field(min_length=1)
    qualifier: str | None = None
    evidence: list[str] = Field(min_length=1)


class QuestionBlock(_Model):
    """The follow-up question slice (1–500 chars)."""

    text: str = Field(min_length=1, max_length=500)
    category: str = Field(min_length=1)


class GroundedInput(_Model):
    """The ``grounded_input/1`` contract: the only text the LLM ever sees."""

    schema_version: Literal["grounded_input/1"] = "grounded_input/1"
    request_kind: Literal["insight", "followup"]
    output_language: Literal["en", "vi"]
    task: TaskBlock
    model_output: ModelOutputBlock
    evidence: list[EvidenceItem] = Field(min_length=1, max_length=8)
    kg_facts: list[KGFact] = Field(default_factory=list, max_length=16)
    question: QuestionBlock | None = None
    glossary_version: str = Field(min_length=1)

    @model_validator(mode="after")
    def _check_keys_contiguous(self) -> GroundedInput:
        expected = [f"E{position}" for position in range(1, len(self.evidence) + 1)]
        actual = [item.cite_id for item in self.evidence]
        if actual != expected:
            raise ValueError(f"evidence keys must be contiguous E1..Ek, got {actual!r}")
        return self

    @model_validator(mode="after")
    def _check_facts_backed(self) -> GroundedInput:
        keys = {item.cite_id for item in self.evidence}
        for fact in self.kg_facts:
            missing = [key for key in fact.evidence if key not in keys]
            if missing:
                raise ValueError(f"KG fact evidence {missing!r} is not an item key")
        return self

    @model_validator(mode="after")
    def _check_question_iff_followup(self) -> GroundedInput:
        if self.request_kind == "followup" and self.question is None:
            raise ValueError("followup requires a question block")
        if self.request_kind != "followup" and self.question is not None:
            raise ValueError("insight rejects a question block")
        return self


class SanitizedQuestion(_Model):
    """The sanitised follow-up question, persisted by Phase 14 (D-27, R-35)."""

    text: str = Field(min_length=1, max_length=500)
    id_text: str = Field(min_length=1)
    raw_sha256: str = Field(pattern=_HEX64_RE)
    original_length: int = Field(ge=0)
    truncated: bool
    redactions: int = Field(ge=0)
    redaction_kinds: tuple[str, ...] = ()
    removed_special_tokens: tuple[str, ...] = ()
    injection_flags: tuple[str, ...] = ()


class RouteDecision(_Model):
    """The deterministic router verdict (D-28, R-35)."""

    category: str = Field(min_length=1)
    secondary: str | None = None
    terminal: bool
    urgent_first: bool
    template_key: str | None = None
    matched_rules: tuple[str, ...] = ()
    router_version: str = Field(min_length=1)


class GlossaryTerm(_Model):
    """One EN↔VI glossary term (13-01 type wrapping Phase 11's file)."""

    id: str = Field(min_length=1)
    en: str = Field(min_length=1, max_length=300)
    vi: str = Field(min_length=1, max_length=300)
    en_variants: tuple[str, ...] = ()
    vi_variants: tuple[str, ...] = ()
    kind: str = Field(min_length=1)


class Glossary(_Model):
    """The loaded glossary with its version identity (D-24)."""

    version: str = Field(min_length=1)
    sha256: str = Field(pattern=_HEX64_RE)
    terms: tuple[GlossaryTerm, ...] = ()
    review_status: str = Field(min_length=1)

    @field_validator("terms")
    @classmethod
    def _terms_unique(cls, terms: tuple[GlossaryTerm, ...]) -> tuple[GlossaryTerm, ...]:
        ids = [term.id for term in terms]
        if len(set(ids)) != len(ids):
            raise ValueError("glossary term ids must be unique")
        return terms
