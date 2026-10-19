"""The retrieval request contract (D-14, RET-01).

:class:`ConfidenceInput` and :class:`RetrievalRequest` are pydantic
``forbid``/``frozen`` models: unknown fields — including any patient, stage,
age, smoking, slide, path or inference field — are rejected, and instances
are hashable.  ``follow_up`` requires a question; the other intents reject
one.  ``output_language`` is recorded only; it never affects retrieval.

Only stdlib, pydantic and :mod:`wsi_ai.text.normalize` are imported (D-02).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

__all__ = ["ConfidenceInput", "RetrievalRequest", "TASK_ID_PATTERN", "LABEL_PATTERN"]

#: ``task_id`` shape (D-14): lowercase slug, 3-64 chars.
TASK_ID_PATTERN = r"^[a-z0-9_]{3,64}$"

#: ``predicted_label`` shape (D-14): model label token, 1-32 chars.
LABEL_PATTERN = r"^[A-Za-z0-9_-]{1,32}$"


class ConfidenceInput(BaseModel):
    """A calibrated-or-not model confidence value in ``[0, 1]`` (D-14, R-30).

    Callers starting from a ``result.json`` build this from
    ``wsi_ai.inference.results.model_confidence(result)``; no Phase 12 code
    reads or writes a ``calibrated`` key in ``result.json``.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    value: float = Field(ge=0.0, le=1.0)
    calibrated: bool


class RetrievalRequest(BaseModel):
    """One deterministic formulation request (D-14).

    ``question`` carries the raw text; :func:`wsi_ai.retrieval.linking.normalize_question`
    applies NFC and the length cap at formulation time.  There are no patient,
    stage, age, smoking, slide, path or inference fields (paper p. 13).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    task_id: str = Field(pattern=TASK_ID_PATTERN)
    predicted_label: str = Field(pattern=LABEL_PATTERN)
    intent: Literal["summary", "next_steps", "follow_up"]
    question: str | None = None
    confidence: ConfidenceInput | None = None
    output_language: Literal["en", "vi"] = "en"

    @field_validator("question")
    @classmethod
    def _question_must_be_str(cls, value: str | None) -> str | None:
        if value is not None and not isinstance(value, str):
            raise ValueError("question must be a string or null.")
        return value

    @model_validator(mode="after")
    def _intent_question_rule(self) -> RetrievalRequest:
        if self.intent == "follow_up":
            if self.question is None:
                raise ValueError("follow_up requires a question.")
        elif self.question is not None:
            raise ValueError(f"{self.intent} rejects a question.")
        return self
