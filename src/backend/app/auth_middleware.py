"""The one gate in front of every route (Phase 23).

Written as plain ASGI so tiles, PDFs and uploads stream through untouched. Everything needs a session except the few paths
the sign-in page uses; a route added later is protected without doing anything.
"""

from __future__ import annotations

from http.cookies import CookieError, SimpleCookie

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.services.auth_service import AuthService

#: ``__Host-``: browsers accept it only over HTTPS (or localhost), for this exact host and the whole site.
SESSION_COOKIE = "__Host-wsi_session"
PUBLIC_PATHS = frozenset({"/api/auth/session", "/api/auth/login", "/api/auth/logout"})
#: Set by the HTTPS front door (deploy/Caddyfile) on every request it forwards.
FRONT_DOOR_HEADER = "x-wsi-front-door"
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def session_token(headers: Headers) -> str | None:
    try:
        morsel = SimpleCookie(headers.get("cookie", "")).get(SESSION_COOKIE)
    except CookieError:
        return None
    return morsel.value if morsel else None


class AccessMiddleware:
    """Refuses changes requested by another website and, when *auth* is set, anything without a session."""

    def __init__(self, app: ASGIApp, auth: AuthService | None) -> None:
        self.app = app
        self.auth = auth

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        refusal: tuple[int, str, str] | None = None
        if scope["type"] != "http":
            refusal = (403, "cross_site_request", "This request is not allowed.")  # the app has no websockets
        elif scope["method"] not in _SAFE_METHODS and headers.get("sec-fetch-site") == "cross-site":
            refusal = (403, "cross_site_request", "Changes can only be made from this app's own pages.")
        elif self.auth is None and FRONT_DOOR_HEADER in headers:
            refusal = (503, "sign_in_not_configured", "This server is shared but its sign-in is off. Set WSI_AUTH_ENABLED=true.")
        elif self.auth is not None and scope["path"] not in PUBLIC_PATHS:
            if await run_in_threadpool(self.auth.user_for, session_token(headers)) is None:
                refusal = (401, "not_signed_in", "Sign in to continue.")
        if refusal is None:
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        status, code, detail = refusal
        response = JSONResponse({"error": {"code": code, "detail": detail}}, status, {"Cache-Control": "no-store"})
        await response(scope, receive, send)
