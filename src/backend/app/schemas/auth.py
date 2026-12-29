"""Sign-in bodies (Phase 23)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    # repr=False: a validation error or log line never shows it.
    password: str = Field(min_length=1, max_length=1024, repr=False)


class SessionResponse(BaseModel):
    #: False: this deployment has no accounts and everything is open (the local demo).
    auth_required: bool
    username: str | None = None
