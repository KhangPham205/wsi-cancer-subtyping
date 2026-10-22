"""Stdlib fake GDC server for tests (Phase 6). Serves a SYNTHETIC cohort only.

``FakeGdc(cohort)`` runs a ``ThreadingHTTPServer`` on 127.0.0.1 (ephemeral port, started and
stopped per test through the context manager) in the test process, in the shape of
``fake_ollama.FakeOllama``. It serves the payloads of a ``gdc_fixtures.SyntheticGdc``:

* ``GET /status``;
* ``POST /projects``, ``/files``, ``/cases``, ``/annotations`` with ``from``/``size``
  pagination and ``pagination.total`` (the request ``filters`` are ignored: the whole
  synthetic cohort is the answer);
* ``POST /manifest`` with ``{"ids": [...]}``: the TSV ``id filename md5 size state`` of the
  requested ids in a deliberately non-sorted order, with no trailing newline, state
  ``validated`` (RESEARCH Pitfall 4);
* ``GET /data/{id}`` with the verified GDC behaviour (RESEARCH Pitfall 5): ``Range: bytes=N-``
  or ``bytes=a-b`` answers 206 with ``Content-Range: <start>-<end>/<size>`` (NO ``bytes ``
  prefix), the whole-file ``Content-MD5`` and ``Content-Length``; a start at or past the end is a
  416 JSON ``{"message": "unsatisfiable range"}`` without ``Content-Range``; no (or an
  unparseable, e.g. suffix) Range is a 200 with ``Content-MD5``; ``HEAD /data/{id}`` is a 400;
  an unknown id is a 404 JSON;
* ``faults={file_id: [...]}``: a queue consumed one entry per ``GET /data/{id}`` request, after
  which the file behaves normally. Entries: ``"404"``, ``"410"``, ``"429"``, ``"503"``,
  ``"reset:<n>"`` (headers and ``n`` body bytes, then the socket is shut down),
  ``"ignore_range"`` (200 with the whole body), ``"wrong_offset"`` (206 one byte later than
  asked), ``"drift_total"`` (Content-Range total + 1), ``"drift_md5"`` (wrong Content-MD5),
  ``"corrupt:<offset>"`` (one flipped byte in the served body, honest Content-MD5);
* ``unavailable=True`` answers 503 everywhere; ``short_pagination={"files"}`` makes an
  endpoint report a ``total`` larger than the hits it serves.

Every request is recorded in ``requests`` (``/data`` requests with their Range and
Accept-Encoding headers, the file id and the fault applied in ``extra``). ``streaming_response``
is the in-process alternative for ``httpx.MockTransport`` tests. Nothing here is real GDC data.
"""

from __future__ import annotations

import hashlib
import json
import re
import socket
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Self

from gdc_fixtures import SyntheticGdc, manifest_order, manifest_tsv_bytes

LIST_ENDPOINTS = ("projects", "files", "cases", "annotations")
_RECORDED_HEADERS = ("range", "accept-encoding", "content-type", "user-agent")
_RANGE_RE = re.compile(r"^\s*bytes=(\d+)-(\d*)\s*$")
_FAULT_STATUS = {
    "404": (404, "not found"),
    "410": (410, "gone"),
    "429": (429, "too many requests"),
    "503": (503, "service unavailable"),
}


def _md5(data: bytes) -> str:
    return hashlib.md5(data, usedforsecurity=False).hexdigest()


def _parse_range(value: str | None) -> tuple[int, int | None] | None:
    """``bytes=N-`` / ``bytes=a-b`` -> (start, end or None); anything else -> None (no Range)."""
    match = _RANGE_RE.match(value or "")
    if match is None:
        return None
    return int(match.group(1)), (int(match.group(2)) if match.group(2) else None)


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
                *,
                send_body: bool = True,
            ) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                for key, value in (extra_headers or {}).items():
                    self.send_header(key, value)
                self.end_headers()
                if send_body:
                    self.wfile.write(data)
                    record.bytes_sent += len(data)
                record.status = status

            def _serve_data(self, file_id: str, record: RecordedRequest) -> None:
                data = fake.cohort.file_bytes.get(file_id)
                fault = fake._next_fault(file_id) if data is not None else None
                record.extra.update({"file_id": file_id, "fault": fault})
                if data is None:
                    self._send(404, {"message": "not found"}, record)
                    return
                if fault in _FAULT_STATUS:
                    status, message = _FAULT_STATUS[fault]
                    self._send(status, {"message": message}, record)
                    return
                size = len(data)
                digest = _md5(data)
                headers = {"Content-MD5": digest, "Accept-Ranges": "bytes"}
                status, start, end = 200, 0, size - 1
                requested = (
                    None if fault == "ignore_range" else _parse_range(self.headers.get("Range"))
                )
                if requested is not None:
                    first, last = requested
                    if first >= size or (last is not None and last < first):
                        self._send(416, {"message": "unsatisfiable range"}, record)
                        return
                    start = first
                    end = size - 1 if last is None else min(last, size - 1)
                    if fault == "wrong_offset":
                        start = min(start + 1, size - 1)
                        end = max(end, start)
                    total = size + 1 if fault == "drift_total" else size
                    status = 206
                    headers["Content-Range"] = f"{start}-{end}/{total}"
                body = data[start : end + 1]
                if fault == "drift_md5":
                    headers["Content-MD5"] = ("0" if digest[0] != "0" else "1") + digest[1:]
                elif fault is not None and fault.startswith("corrupt:"):
                    offset = int(fault.split(":", 1)[1])
                    if 0 <= offset < len(body):
                        body = body[:offset] + bytes([body[offset] ^ 0xFF]) + body[offset + 1 :]
                if fault is not None and fault.startswith("reset:"):
                    sent = body[: int(fault.split(":", 1)[1])]
                    self.send_response(status)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Length", str(len(body)))
                    for key, value in headers.items():
                        self.send_header(key, value)
                    self.end_headers()
                    self.wfile.write(sent)
                    self.wfile.flush()
                    record.status = status
                    record.bytes_sent += len(sent)
                    self.close_connection = True
                    try:
                        self.connection.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    return
                self._send_bytes(status, body, "application/octet-stream", record, headers)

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
                    return
                path = self.path.split("?", 1)[0]
                if path == "/status":
                    self._send(200, fake.cohort.status, record)
                elif path.startswith("/data/") and len(path) > len("/data/"):
                    self._serve_data(path[len("/data/") :], record)
                else:
                    self._send(404, {"message": "not found"}, record)

            def do_HEAD(self) -> None:
                # The live GDC answers HEAD /data/{id} with 400 (RESEARCH Pitfall 5).
                record = self._record(None)
                if fake.unavailable:
                    status = 503
                elif self.path.split("?", 1)[0].startswith("/data/"):
                    status = 400
                else:
                    status = 404
                self._send_bytes(
                    status,
                    b'{"message": "unsupported method"}',
                    "application/json",
                    record,
                    send_body=False,
                )

            def do_POST(self) -> None:
                body = self._read_json()
                record = self._record(body)
                if fake.unavailable:
                    self._send(503, {"message": "service unavailable"}, record)
                    return
                endpoint = self.path.split("?", 1)[0].strip("/")
                if endpoint in LIST_ENDPOINTS:
                    self._send(200, fake._page(endpoint, body), record)
                elif endpoint == "manifest":
                    self._send_bytes(200, fake._manifest(body), "text/tab-separated-values", record)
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

    def _manifest(self, body: Any) -> bytes:
        ids = body.get("ids") if isinstance(body, dict) else None
        known = {row["id"]: row for row in self.cohort.manifest_rows}
        wanted = [i for i in dict.fromkeys(ids or []) if isinstance(i, str) and i in known]
        return manifest_tsv_bytes([known[i] for i in manifest_order(wanted)])

    def _next_fault(self, file_id: str) -> str | None:
        with self._lock:
            queue = self.faults.get(file_id)
            return queue.pop(0) if queue else None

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


# ----------------------------------------------------------------------------- MockTransport
def streaming_response(
    status: int,
    body: bytes,
    *,
    headers: dict[str, str] | None = None,
    chunk: int = 8192,
    fail_after: int | None = None,
):
    """An ``httpx.Response`` whose body streams (for ``httpx.MockTransport`` handlers).

    ``httpx.Response(content=bytes)`` is already consumed, so ``iter_raw()`` raises
    ``StreamConsumed`` (RESEARCH Pitfall 8); this one serves ``body`` in ``chunk``-byte pieces.
    ``fail_after=N`` delivers exactly ``min(N, len(body))`` bytes and then raises
    ``httpx.ReadError`` (a dropped connection; ``httpx.TransportError``). httpx is imported here
    so that the module itself imports with the standard library only.
    """
    import httpx

    class _Stream(httpx.SyncByteStream):
        def __iter__(self) -> Iterator[bytes]:
            limit = len(body) if fail_after is None else min(max(fail_after, 0), len(body))
            for offset in range(0, limit, chunk):
                yield body[offset : min(offset + chunk, limit)]
            if fail_after is not None:
                raise httpx.ReadError("simulated connection drop")

        def close(self) -> None:
            return None

    return httpx.Response(status, headers=headers or {}, stream=_Stream())
