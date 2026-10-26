"""Scripted fake of the local Ollama as the Phase 17 Selene judge sees it (17-18; D-30). SYNTHETIC replies only.

Two front ends over one :class:`SeleneScript`:

* :func:`selene_transport` returns an ``httpx.MockTransport`` for in-process tests (no socket);
* :class:`FakeSeleneServer` runs a stdlib ``ThreadingHTTPServer`` on 127.0.0.1 (ephemeral port) in the shape of
  ``fake_ollama.FakeOllama`` and ``fake_gdc_server.FakeGdc``, for CLI subprocess tests (17-23, 17-33). It is importable from
  the experiments tests (``src/ai/tests`` is on their ``sys.path``).

Endpoints: ``GET /api/version``, ``/api/tags`` (the Selene tag with ``digest``), ``/api/ps`` (models loaded by a chat or a
non-zero ``keep_alive`` generate), ``POST /api/chat`` (the next scripted reply as ``message.content``) and
``POST /api/generate`` (``keep_alive: 0`` unloads a model, as Phase 5's ``unload_ollama_models`` sends). Every request is
recorded as ``(method, path, json_body_or_None)`` in ``script.requests``. A script whose replies run out answers HTTP 500, so a
test that makes one call too many fails loudly instead of silently reusing a reply.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Self

import httpx

SELENE_TAG = "hf.co/AtlaAI/Selene-1-Mini-Llama-3.1-8B-Q4_K_M-GGUF:latest"
SELENE_DIGEST = "84feae7a436463b146f593a4bf53673e95eadfd13751d5460a4ea9282cfa2d71"

__all__ = ["SELENE_DIGEST", "SELENE_TAG", "FakeSeleneServer", "SeleneScript", "selene_transport"]

Reply = str | Callable[[dict[str, Any]], str]


@dataclass
class SeleneScript:
    """What the fake Ollama says, plus a record of what it was asked."""

    replies: Sequence[Reply] = ()
    """Chat replies, consumed one per ``/api/chat`` call; a callable receives the request body and returns the text."""
    version: str = "0.32.4"
    tag: str = SELENE_TAG
    digest: str = SELENE_DIGEST
    installed: bool = True
    """False: ``/api/tags`` does not list the tag (the judge's ``evaluator_missing``)."""
    extra_models: tuple[str, ...] = ()
    """Other installed tags, listed in ``/api/tags`` (and loaded when named in ``loaded``)."""
    loaded: set[str] = field(default_factory=set)
    requests: list[tuple[str, str, dict[str, Any] | None]] = field(default_factory=list)
    _cursor: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def chat_bodies(self) -> list[dict[str, Any]]:
        """The JSON bodies of every ``POST /api/chat`` seen so far."""
        return [body for method, path, body in self.requests if method == "POST" and path == "/api/chat" and body]

    def paths(self) -> list[str]:
        """Every request path seen so far, in order."""
        return [path for _method, path, _body in self.requests]

    def _entry(self, name: str) -> dict[str, Any]:
        digest = self.digest if name == self.tag else "fake-" + name
        return {"name": name, "model": name, "digest": digest, "size": 4_920_741_522, "details": {}}

    def handle(self, method: str, path: str, body: dict[str, Any] | None) -> tuple[int, dict[str, Any]]:
        """One request to ``(status, json payload)``; recorded under the lock so threads cannot interleave."""
        with self._lock:
            self.requests.append((method, path, body))
            if method == "GET" and path == "/api/version":
                return 200, {"version": self.version}
            if method == "GET" and path == "/api/tags":
                names = ([self.tag] if self.installed else []) + list(self.extra_models)
                return 200, {"models": [self._entry(name) for name in names]}
            if method == "GET" and path == "/api/ps":
                return 200, {"models": [self._entry(name) for name in sorted(self.loaded)]}
            if method == "POST" and path == "/api/generate" and isinstance(body, dict):
                model = str(body.get("model", ""))
                if body.get("keep_alive") == 0:
                    self.loaded.discard(model)
                    return 200, {"model": model, "done": True, "done_reason": "unload"}
                self.loaded.add(model)
                return 200, {"model": model, "done": True}
            if method == "POST" and path == "/api/chat" and isinstance(body, dict):
                if self._cursor >= len(self.replies):
                    return 500, {"error": "fake selene script exhausted"}
                reply = self.replies[self._cursor]
                self._cursor += 1
                text = reply(body) if callable(reply) else reply
                self.loaded.add(str(body.get("model", self.tag)))
                return 200, {
                    "model": body.get("model", self.tag),
                    "message": {"role": "assistant", "content": text},
                    "done": True,
                    "done_reason": "stop",
                }
            return 404, {"error": "not found"}


def selene_transport(script: SeleneScript) -> httpx.MockTransport:
    """An ``httpx.MockTransport`` answering from ``script`` (requests land in ``script.requests``)."""

    def handler(request: httpx.Request) -> httpx.Response:
        body: dict[str, Any] | None = None
        if request.content:
            try:
                decoded = json.loads(request.content.decode("utf-8"))
            except ValueError:
                decoded = None
            body = decoded if isinstance(decoded, dict) else None
        status, payload = script.handle(request.method, request.url.path, body)
        return httpx.Response(status, json=payload)

    return httpx.MockTransport(handler)


class FakeSeleneServer:
    """The same script behind a real loopback socket: ``with FakeSeleneServer(script) as server: server.url``."""

    def __init__(self, script: SeleneScript) -> None:
        self.script = script
        fake = script

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args: object) -> None:
                return

            def _send(self, status: int, payload: dict[str, Any]) -> None:
                data = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:
                status, payload = fake.handle("GET", self.path, None)
                self._send(status, payload)

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                try:
                    decoded = json.loads(raw.decode("utf-8")) if raw else None
                except ValueError:
                    decoded = None
                status, payload = fake.handle("POST", self.path, decoded if isinstance(decoded, dict) else None)
                self._send(status, payload)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def requests(self) -> list[tuple[str, str, dict[str, Any] | None]]:
        return self.script.requests

    @property
    def url(self) -> str:
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    def start(self) -> Self:
        self._thread.start()
        return self

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def __enter__(self) -> Self:
        return self.start()

    def __exit__(self, *_exc: object) -> None:
        self.stop()
