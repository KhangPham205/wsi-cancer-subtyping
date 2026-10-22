"""Per-request inlined output schemas with a dynamic cite enum (D-23, GEN-03).

:func:`build_output_schema` emits the fully inlined (no ``$ref``)
insight/followup schemas: fixed language, cite enum built from the actual
``E`` keys in order, and the six-specialist enum with the locked D-26
defaults.  Counts stay engine-checked, not pydantic-checked, so they produce
verdicts instead of parse errors.

Only stdlib plus pydantic; importing this module must not import torch.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from wsi_ai.evidence_io import canonical_json_bytes, sha256_hex

__all__ = [
    "FollowupOutput",
    "InsightOutput",
    "Sentence",
    "SPECIALIST_DEFAULTS",
    "SPECIALIST_ENUM",
    "build_output_schema",
    "schema_sha256",
]

#: The six-specialist enum (GENERATION §6.5, enum order).
SPECIALIST_ENUM: tuple[str, ...] = (
    "pathologist",
    "pulmonologist",
    "medical_oncologist",
    "thoracic_surgeon",
    "radiation_oncologist",
    "multidisciplinary_team",
)

#: The locked D-26 defaults, in enum order.
SPECIALIST_DEFAULTS: tuple[str, ...] = (
    "pathologist",
    "pulmonologist",
    "medical_oncologist",
    "thoracic_surgeon",
)


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Sentence(_Model):
    """One cited sentence (1–400 chars).

    ``cites`` may be empty: an empty list parses and produces an
    R-CITE-02 verdict (repair), matching the server-side schema (which
    sets no ``minItems``) and keeping the empty-cite path reachable.
    """

    text: str = Field(min_length=1, max_length=400)
    cites: list[str] = Field(default_factory=list)


class InsightOutput(_Model):
    """The insight answer shape (counts checked by R-STRUCT-01, not here)."""

    language: str
    screening_summary: list[Sentence]
    what_typically_happens_next: list[Sentence]
    suggested_specialists: list[str]
    specialist_rationale: list[Sentence]
    limitations: list[Sentence]


class FollowupOutput(_Model):
    """The follow-up answer shape (counts checked by R-STRUCT-01, not here)."""

    language: str
    answerable_from_evidence: bool
    answer: list[Sentence]
    suggested_specialists: list[str]


def build_output_schema(
    kind: Literal["insight", "followup"],
    language: Literal["en", "vi"],
    cite_ids: list[str],
) -> dict[str, Any]:
    """The fully inlined JSON schema for one request (D-23)."""
    if kind not in ("insight", "followup"):
        raise ValueError(f"kind must be 'insight' or 'followup', got {kind!r}.")
    if language not in ("en", "vi"):
        raise ValueError(f"language must be 'en' or 'vi', got {language!r}.")
    cites = ["M1", *[cite for cite in cite_ids if cite != "M1"]]
    sentence = {
        "type": "object",
        "properties": {
            "text": {"type": "string", "minLength": 1, "maxLength": 400},
            "cites": {"type": "array", "items": {"type": "string", "enum": cites}},
        },
        "required": ["text", "cites"],
        "additionalProperties": False,
    }
    specialists = {
        "type": "array",
        "items": {"type": "string", "enum": list(SPECIALIST_ENUM)},
        "default": list(SPECIALIST_DEFAULTS),
    }
    if kind == "insight":
        properties: dict[str, Any] = {
            "language": {"enum": [language]},
            "screening_summary": {"type": "array", "items": sentence},
            "what_typically_happens_next": {"type": "array", "items": sentence},
            "suggested_specialists": specialists,
            "specialist_rationale": {"type": "array", "items": sentence},
            "limitations": {"type": "array", "items": sentence},
        }
        required = [
            "language",
            "screening_summary",
            "what_typically_happens_next",
            "suggested_specialists",
            "specialist_rationale",
            "limitations",
        ]
    else:
        properties = {
            "language": {"enum": [language]},
            "answerable_from_evidence": {"type": "boolean"},
            "answer": {"type": "array", "items": sentence},
            "suggested_specialists": specialists,
        }
        required = ["language", "answerable_from_evidence", "answer", "suggested_specialists"]
    return {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }


def schema_sha256(schema: dict[str, Any]) -> str:
    """The recorded schema sha: sha256 over the canonical schema bytes."""
    return sha256_hex(canonical_json_bytes(schema))
