"""Sign-in, sign-out and "who am I" (Phase 23)."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response

from app.auth_middleware import SESSION_COOKIE, session_token
from app.schemas.auth import LoginRequest, SessionResponse
from app.services.auth_service import SESSION_HOURS, AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


def _auth(request: Request) -> AuthService | None:
    return request.app.state.auth_service


@router.get("/session", response_model=SessionResponse)
def session(request: Request, response: Response) -> SessionResponse:
    """Whether this deployment needs a sign-in, and who is signed in."""
    response.headers["Cache-Control"] = "no-store"
    auth = _auth(request)
    if auth is None:
        return SessionResponse(auth_required=False)
    return SessionResponse(auth_required=True, username=auth.user_for(session_token(request.headers)))


@router.post("/login", response_model=SessionResponse)
def login(body: LoginRequest, request: Request, response: Response) -> SessionResponse:
    response.headers["Cache-Control"] = "no-store"
    auth = _auth(request)
    if auth is None:
        return SessionResponse(auth_required=False)
    client = request.client.host if request.client else "unknown"
    token, username = auth.sign_in(body.username, body.password, client)
    response.set_cookie(
        SESSION_COOKIE, token, max_age=SESSION_HOURS * 3600, path="/", secure=True, httponly=True, samesite="strict"
    )
    return SessionResponse(auth_required=True, username=username)


@router.post("/logout", response_model=SessionResponse)
def logout(request: Request, response: Response) -> SessionResponse:
    response.headers["Cache-Control"] = "no-store"
    auth = _auth(request)
    if auth is not None:
        auth.sign_out(session_token(request.headers))
    response.delete_cookie(SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="strict")
    return SessionResponse(auth_required=auth is not None)
