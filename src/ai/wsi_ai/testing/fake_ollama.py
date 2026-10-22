"""Stdlib-only fake Ollama server shared by both test suites (D-17, R-40).

A :class:`FakeOllamaServer` is a :class:`ThreadingHTTPServer` bound to
``127.0.0.1`` on port 0 (an ephemeral port, never 11434) that records every
request and serves the four Ollama endpoints the app touches:

* ``GET /api/version`` -> ``{"version": ...}``
* ``GET /api/tags`` -> ``{"models": [{"name", "digest", ...}]}``
* ``GET /api/ps`` -> ``{"models": [{"name", ...}]}`` (the loaded set)
* ``POST /api/generate`` -> a canned completion; ``keep_alive: 0`` evicts the
  model from the loaded set, mirroring the real unload call.

Configurable states: the constructor takes the server version, the tag list
and the initially loaded models; :meth:`set_loaded` / :meth:`set_tags`
re-arm them mid-test.  Unknown models answer 404 on ``/api/generate``.
The request log (:meth:`requests`) holds ``{method, path, port, body}`` per
call so tests can prove no call ever went to the real port 11434.

Stdlib only: no httpx, no torch, no numpy.
"""

from __future__ import annotations

import copy
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

#: The dead-port host every test suite points Ollama at (R-40); the fake
#: server never binds it either — it binds an ephemeral port instead.
DEAD_PORT_HOST = "http://127.0.0.1:9"

#: The real Ollama port.  Tests assert the recorder never observes it.
REAL_OLLAMA_PORT = 11434


def _default_tags() -> list[dict[str, Any]]:
    return [
        {
            "name": "qwen2.5:7b-instruct-q4_K_M",
            "digest": "sha256:" + "a" * 64,
            "size": 4683070272,
        },
        {
            "name": "bge-m3:567m",
            "digest": "sha256:" + "b" * 64,
            "size": 1200000000,
        },
    ]


class _Handler(BaseHTTPRequestHandler):
    server_version = "1.0-fake-ollama"

    def log_message(self, *args: Any) -> None:  # silence stderr per request
        pass

    def _state(self) -> dict[str, Any]:
        return self.server.state  # type: ignore[attr-defined]

    def _record(self, body: Any) -> None:
        with self.server.records_lock:  # type: ignore[attr-defined]
            self.server.records.append(  # type: ignore[attr-defined]
                {
                    "method": self.command,
                    "path": self.path,
                    "port": self.server.server_address[1],  # type: ignore[attr-defined]
                    "body": body,
                }
            )

    def _send_json(self, payload: Any, status: int = 200) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802 - http.server convention
        path = self.path.split("?", 1)[0]
        state = self._state()
        if path == "/api/version":
            self._record(None)
            self._send_json({"version": state["version"]})
        elif path == "/api/tags":
            self._record(None)
            self._send_json({"models": state["tags"]})
        elif path == "/api/ps":
            self._record(None)
            self._send_json({"models": [{"name": name} for name in state["loaded"]]})
        else:
            self._record(None)
            self._send_json({"error": f"unknown path {path}"}, status=404)

    def do_POST(self) -> None:  # noqa: N802 - http.server convention
        path = self.path.split("?", 1)[0]
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            body = json.loads(raw.decode("utf-8")) if raw else {}
        except ValueError:
            body = {"_raw": raw.decode("utf-8", errors="replace")}
        self._record(body)
        state = self._state()
        if path != "/api/generate":
            self._send_json({"error": f"unknown path {path}"}, status=404)
            return
        name = body.get("model") if isinstance(body, dict) else None
        known = {tag["name"] for tag in state["tags"]}
        if not isinstance(name, str) or name not in known:
            self._send_json({"error": f"model {name!r} not found"}, status=404)
            return
        if isinstance(body, dict) and body.get("keep_alive") == 0:
            # Unload: the model leaves the loaded set, like the real server.
            state["loaded"] = [entry for entry in state["loaded"] if entry != name]
        self._send_json(
            {
                "model": name,
                "response": state.get("generate_text", "fake response"),
                "done": True,
                "done_reason": "stop",
                "eval_count": 3,
            }
        )


class FakeOllamaServer:
    """A fake Ollama on an ephemeral loopback port (context manager)."""

    def __init__(
        self,
        *,
        version: str = "0.40.6",
        tags: list[dict[str, Any]] | None = None,
        loaded: list[str] | None = None,
        generate_text: str = "fake response",
    ) -> None:
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self._server.daemon_threads = True
        self._server.state = {  # type: ignore[attr-defined]
            "version": version,
            "tags": copy.deepcopy(tags if tags is not None else _default_tags()),
            "loaded": list(loaded if loaded is not None else []),
            "generate_text": generate_text,
        }
        self._server.records = []  # type: ignore[attr-defined]
        self._server.records_lock = threading.Lock()  # type: ignore[attr-defined]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def port(self) -> int:
        return self._server.server_address[1]

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> FakeOllamaServer:
        self._thread.start()
        return self

    def stop(self) -> None:
        self._server.shutdown()
        self._thread.join(timeout=10.0)
        self._server.server_close()

    def __enter__(self) -> FakeOllamaServer:
        return self.start()

    def __exit__(self, *args: Any) -> None:
        self.stop()

    def requests(self) -> list[dict[str, Any]]:
        """A copy of the recorded ``{method, path, port, body}`` entries."""
        with self._server.records_lock:  # type: ignore[attr-defined]
            return copy.deepcopy(self._server.records)  # type: ignore[attr-defined]

    def set_loaded(self, loaded: list[str]) -> None:
        self._server.state["loaded"] = list(loaded)  # type: ignore[attr-defined]

    def set_tags(self, tags: list[dict[str, Any]]) -> None:
        self._server.state["tags"] = copy.deepcopy(tags)  # type: ignore[attr-defined]
