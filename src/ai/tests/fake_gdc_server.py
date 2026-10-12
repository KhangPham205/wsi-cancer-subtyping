"""Stdlib fake GDC server for tests (Phase 6). Serves a SYNTHETIC cohort only.

``FakeGdc(cohort)`` runs a ``ThreadingHTTPServer`` on 127.0.0.1 (ephemeral port, started and
stopped per test through the context manager) in the test process, in the shape of
``fake_ollama.FakeOllama``. It serves the payloads of a ``gdc_fixtures.SyntheticGdc``:

* ``GET /status``;
* ``POST /projects``, ``/files``, ``/cases``, ``/annotations`` with ``from``/``size``
  pagination and ``pagination.total`` (the request ``filters`` are ignored: the whole
  synthetic cohort is the answer);
* ``unavailable=True`` answers 503 everywhere; ``short_pagination={"files"}`` makes an
  endpoint report a ``total`` larger than the hits it serves.

Every request is recorded in ``requests``. Nothing here is real GDC data.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Self

from gdc_fixtures import SyntheticGdc

LIST_ENDPOINTS = ("projects", "files", "cases", "annotations")
_RECORDED_HEADERS = ("range", "accept-encoding", "content-type", "user-agent")


@dataclass
class RecordedRequest:
    """One request seen by the server: method, path, selected headers and the JSON body."""

    method: str
    path: str
    headers: dict[str, str]
    body: Any
    status: int = 0
    bytes_sent: int = 0
    extra: dict[str, Any] = field(default_factory=dict)


class FakeGdc:
    def __init__(
        self,
        cohort: SyntheticGdc,
        *,
        faults: dict[str, list[str]] | None = None,
        short_pagination: frozenset[str] | set[str] = frozenset(),
        unavailable: bool = False,
    ) -> None:
        self.cohort = cohort
        self.faults: dict[str, list[str]] = {k: list(v) for k, v in (faults or {}).items()}
        self.short_pagination = frozenset(short_pagination)
        self.unavailable = unavailable
        self.requests: list[RecordedRequest] = []
        self._lock = threading.Lock()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args) -> None:
                return

            # ---- helpers
            def _send(self, status: int, payload: Any, record: RecordedRequest) -> None:
                data = json.dumps(payload).encode("utf-8")
                self._send_bytes(status, data, "application/json", record)

            def _send_bytes(
                self,
                status: int,
                data: bytes,
                content_type: str,
                record: RecordedRequest,
                extra_headers: dict[str, str] | None = None,
            ) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                for key, value in (extra_headers or {}).items():
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(data)
                record.status = status
                record.bytes_sent += len(data)

            def _record(self, body: Any) -> RecordedRequest:
                headers = {
                    name: self.headers[name] for name in _RECORDED_HEADERS if name in self.headers
                }
                record = RecordedRequest(self.command, self.path, headers, body)
                with fake._lock:
                    fake.requests.append(record)
                return record

            def _read_json(self) -> Any:
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                try:
                    return json.loads(raw.decode("utf-8")) if raw else None
                except ValueError:
                    return None

            # ---- verbs
            def do_GET(self) -> None:
                record = self._record(None)
                if fake.unavailable:
                    self._send(503, {"message": "service unavailable"}, record)
                elif self.path == "/status":
                    self._send(200, fake.cohort.status, record)
                else:
                    self._send(404, {"message": "not found"}, record)

            def do_POST(self) -> None:
                body = self._read_json()
                record = self._record(body)
                if fake.unavailable:
                    self._send(503, {"message": "service unavailable"}, record)
                    return
                endpoint = self.path.split("?", 1)[0].strip("/")
                if endpoint in LIST_ENDPOINTS:
                    self._send(200, fake._page(endpoint, body), record)
                else:
                    self._send(404, {"message": "not found"}, record)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    # ------------------------------------------------------------------ payloads
    def _hits(self, endpoint: str) -> list[dict[str, Any]]:
        cohort = self.cohort
        if endpoint == "projects":
            return list(cohort.projects)
        if endpoint == "files":
            # The live /files hits carry both "id" and "file_id" (RESEARCH Pitfall 3).
            return [{"id": hit["file_id"], **hit} for hit in cohort.files]
        if endpoint == "cases":
            return list(cohort.cases)
        return list(cohort.annotations)

    def _page(self, endpoint: str, body: Any) -> dict[str, Any]:
        body = body if isinstance(body, dict) else {}
        start = max(int(body.get("from") or 0), 0)
        size = max(int(body.get("size") if body.get("size") is not None else 10), 0)
        hits = self._hits(endpoint)
        total = len(hits) + (1 if endpoint in self.short_pagination else 0)
        page = hits[start : start + size]
        return {
            "data": {
                "hits": page,
                "pagination": {
                    "count": len(page),
                    "total": total,
                    "size": size,
                    "from": start,
                    "sort": "None",
                    "page": start // size + 1 if size else 1,
                    "pages": -(-total // size) if size else 0,
                },
            },
            "warnings": {},
        }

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

    def __exit__(self, *_exc) -> None:
        self.stop()
