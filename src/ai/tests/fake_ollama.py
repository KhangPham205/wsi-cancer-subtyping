"""Stdlib fake Ollama server for tests (D-04). Phase 14 extends this file.

Serves ``GET /api/version``, ``/api/tags``, ``/api/ps`` and ``POST /api/generate`` on
127.0.0.1 (ephemeral port). ``keep_alive: 0`` unloads a model after ``unload_delay_s``
(never when ``ignore_unload``); any other ``keep_alive`` loads it. Every request is recorded
as ``(method, path, json_body_or_None)`` in ``requests``.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Self


class FakeOllama:
    def __init__(
        self,
        models: tuple[str, ...] | list[str] = (),
        *,
        unload_delay_s: float = 0.0,
        ignore_unload: bool = False,
    ) -> None:
        self.models = list(models)
        self.loaded: set[str] = set(models)
        self.unload_delay_s = unload_delay_s
        self.ignore_unload = ignore_unload
        self.requests: list[tuple[str, str, dict | None]] = []
        self._lock = threading.Lock()
        self._timers: list[threading.Timer] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args) -> None:
                return

            def _send(self, status: int, payload: dict) -> None:
                data = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:
                fake._record("GET", self.path, None)
                if self.path == "/api/version":
                    self._send(200, {"version": "0.0.0-fake"})
                elif self.path == "/api/tags":
                    self._send(200, {"models": [fake._entry(n) for n in fake.models]})
                elif self.path == "/api/ps":
                    with fake._lock:
                        names = sorted(fake.loaded)
                    self._send(200, {"models": [fake._entry(n) for n in names]})
                else:
                    self._send(404, {"error": "not found"})

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                try:
                    body = json.loads(raw.decode("utf-8")) if raw else None
                except ValueError:
                    body = None
                fake._record("POST", self.path, body)
                if self.path != "/api/generate" or not isinstance(body, dict):
                    self._send(404, {"error": "not found"})
                    return
                model = str(body.get("model", ""))
                if body.get("keep_alive") == 0:
                    fake._unload(model)
                    self._send(
                        200, {"model": model, "done": True, "done_reason": "unload"}
                    )
                else:
                    with fake._lock:
                        fake.loaded.add(model)
                        if model not in fake.models:
                            fake.models.append(model)
                    self._send(200, {"model": model, "done": True})

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @staticmethod
    def _entry(name: str) -> dict:
        return {
            "name": name,
            "model": name,
            "size": 4_000_000_000,
            "size_vram": 4_000_000_000,
            "digest": "fake-" + name,
            "details": {},
        }

    def _record(self, method: str, path: str, body: dict | None) -> None:
        with self._lock:
            self.requests.append((method, path, body))

    def _unload(self, model: str) -> None:
        if self.ignore_unload:
            return
        if self.unload_delay_s <= 0:
            with self._lock:
                self.loaded.discard(model)
            return

        def remove() -> None:
            with self._lock:
                self.loaded.discard(model)

        timer = threading.Timer(self.unload_delay_s, remove)
        timer.daemon = True
        self._timers.append(timer)
        timer.start()

    @property
    def url(self) -> str:
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    def start(self) -> Self:
        self._thread.start()
        return self

    def stop(self) -> None:
        for timer in self._timers:
            timer.cancel()
        self._server.shutdown()
        self._server.server_close()

    def __enter__(self) -> Self:
        return self.start()

    def __exit__(self, *_exc) -> None:
        self.stop()
