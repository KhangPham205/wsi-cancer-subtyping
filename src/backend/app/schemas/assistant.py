"""Pydantic schemas for the assistant API (Phase 10 safety texts; Phase 14 extends this module)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict


class SafetyTextsReview(BaseModel):
    """Review record of the VI texts; ``status`` is ``SOURCE`` for EN (D-44, D-46)."""

    model_config = ConfigDict(extra="forbid")

    status: str
    reviewer: str | None = None
    reviewed_at: str | None = None


class SafetyTextsResponse(BaseModel):
    """``safety-texts/0`` payload served by ``GET /api/assistant/safety-texts`` (D-46)."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["safety-texts/0"]
    version: str
    sha256: str
    lang: Literal["en", "vi"]
    texts: dict[str, str]
    unverified_keys: list[str]
    review: SafetyTextsReview
