"""Stdlib fake Ollama chat server for the R3-P worker tests (17-32; D-35). SYNTHETIC replies only.

``FakeOllamaChatServer`` runs a ``ThreadingHTTPServer`` on ``127.0.0.1`` (ephemeral port, passed explicitly by the
caller; no test ever uses a default host) in the shape of ``fake_ollama.FakeOllama`` and ``fake_selene.FakeSeleneServer``.
It is what Phase 13's real :class:`~wsi_ai.generation.ollama_provider.OllamaProvider` talks to, so a worker test exercises
the real provider code (version floor, pinned digest, streaming NDJSON) without a model and without the live server.

Endpoints:

* ``GET /api/version`` (``0.32.4`` by default, above the pinned 0.5.0 floor);
* ``GET /api/tags`` listing the pinned tag of ``llm_specs.LLM_SPECS`` with its pinned digest (``installed=False`` lists
  nothing; ``digest`` overrides it, for the digest-mismatch refusal);
* ``GET /api/ps`` (models loaded by a chat);
* ``POST /api/chat``: a streaming NDJSON reply (two content chunks, then a final ``done`` chunk with token counts).
  The text is the next scripted reply (a string, or a callable taking the request body), and by default the schema-valid
  compliant answer ``fake_scenarios.normal_reply`` builds from the request's own ``format`` schema (it cites the first
  evidence ids), so the real pipeline validates and renders it.

Every request is recorded as ``(method, path, json_body_or_None)`` in :attr:`requests`; :meth:`chat_bodies` returns the
``/api/chat`` bodies. A test that expects "no chat call" asserts ``chat_bodies() == []``.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Sequence
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Self

from wsi_ai.generation.llm_specs import LLM_SPECS
from wsi_ai.generation.testing.fake_scenarios import normal_reply

__all__ = ["PINNED_DIGEST", "PINNED_TAG", "FakeOllamaChatServer"]

PINNED_TAG = next(iter(LLM_SPECS))
PINNED_DIGEST = LLM_SPECS[PINNED_TAG].digest

Reply = str | Callable[[dict[str, Any]], str]


class FakeOllamaChatServer:
    """``with FakeOllamaChatServer() as server: server.url`` (an ``http://127.0.0.1:<port>`` loopback URL)."""

    def __init__(
        self,
        replies: Sequence[Reply] = (),
        *,
        version: str = "0.32.4",
        tag: str = PINNED_TAG,
        digest: str = PINNED_DIGEST,
        installed: bool = True,
    ) -> None:
        self.replies = list(replies)
        self.version = version
        self.tag = tag
        self.digest = digest
        self.installed = installed
        self.requests: list[tuple[str, str, dict[str, Any] | None]] = []
        self.loaded: set[str] = set()
        self._cursor = 0
        self._lock = threading.Lock()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args: object) -> None:
                return

            def _send_json(self, status: int, payload: dict[str, Any]) -> None:
                data = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:
                status, payload = fake._get(self.path)
                self._send_json(status, payload)

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                try:
                    decoded = json.loads(raw.decode("utf-8")) if raw else None
                except ValueError:
                    decoded = None
                body = decoded if isinstance(decoded, dict) else None
                if self.path != "/api/chat" or body is None:
                    fake._record("POST", self.path, body)
                    self._send_json(404, {"error": "not found"})
                    return
                lines = fake._chat(body)
                if lines is None:
                    self._send_json(500, {"error": "fake chat script exhausted"})
                    return
                # HTTP/1.0 close-delimited body: the provider reads NDJSON lines until the final done chunk.
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.end_headers()
                for line in lines:
                    self.wfile.write((json.dumps(line) + "\n").encode("utf-8"))
                    self.wfile.flush()

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    # ------------------------------------------------------------------ recorded traffic
    def chat_bodies(self) -> list[dict[str, Any]]:
        """The JSON bodies of every ``POST /api/chat`` seen so far."""
        with self._lock:
            return [body for method, path, body in self.requests if method == "POST" and path == "/api/chat" and body]

    def paths(self) -> list[str]:
        """Every request path seen so far, in order."""
        with self._lock:
            return [path for _method, path, _body in self.requests]

    def _record(self, method: str, path: str, body: dict[str, Any] | None) -> None:
        with self._lock:
            self.requests.append((method, path, body))

    # ------------------------------------------------------------------ handlers
    def _entry(self, name: str) -> dict[str, Any]:
        digest = self.digest if name == self.tag else "fake-" + name
        return {"name": name, "model": name, "digest": digest, "size": 4_683_073_952, "details": {}}

    def _get(self, path: str) -> tuple[int, dict[str, Any]]:
        self._record("GET", path, None)
        if path == "/api/version":
            return 200, {"version": self.version}
        if path == "/api/tags":
            names = [self.tag] if self.installed else []
            return 200, {"models": [self._entry(name) for name in names]}
        if path == "/api/ps":
            with self._lock:
                names = sorted(self.loaded)
            return 200, {"models": [self._entry(name) for name in names]}
        return 404, {"error": "not found"}

    def _chat(self, body: dict[str, Any]) -> list[dict[str, Any]] | None:
        self._record("POST", "/api/chat", body)
        model = str(body.get("model", self.tag))
        with self._lock:
            self.loaded.add(model)
            scripted = self._cursor < len(self.replies)
            reply = self.replies[self._cursor] if scripted else None
            if scripted:
                self._cursor += 1
        if reply is None:
            messages = body.get("messages") or []
            text = normal_reply(messages, body.get("format")).text
        else:
            text = reply(body) if callable(reply) else reply
        middle = max(1, len(text) // 2)
        parts = [text[:middle], text[middle:]]
        lines: list[dict[str, Any]] = [
            {"model": model, "message": {"role": "assistant", "content": part}, "done": False} for part in parts if part
        ]
        lines.append(
            {
                "model": model,
                "message": {"role": "assistant", "content": ""},
                "done": True,
                "done_reason": "stop",
                "prompt_eval_count": 64,
                "eval_count": 32,
                "total_duration": 1_000_000,
                "load_duration": 100_000,
                "prompt_eval_duration": 200_000,
                "eval_duration": 300_000,
            }
        )
        return lines

    # ------------------------------------------------------------------ lifecycle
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
