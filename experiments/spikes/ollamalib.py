"""Allowlisted, pull-free HTTP client for the local Ollama server (Phase 4 spikes).

Not product code (D-17): nothing under ``src/`` imports this module. It is
torch-free and uses only the installed ``httpx``.

Policy (ADR-28, D-23): the spikes never download models. ``ALLOWED_PATHS`` is an
allowlist; the single private request method refuses every other path with
:class:`OllamaPolicyError` before a request object is built, so there is no way
to reach ``/api/pull`` through this client, and there is no pull method.
Pulling a model is always a user action.

Error texts never carry the server URL, so they are safe to print.
"""

from __future__ import annotations

import contextlib
import json
import time
from typing import Any, Iterator, Mapping, Sequence

import httpx

ALLOWED_PATHS = frozenset(
    {
        "/api/version",
        "/api/tags",
        "/api/ps",
        "/api/show",
        "/api/chat",
        "/api/generate",
        "/api/embed",
    }
)

DEFAULT_BASE_URL = "http://127.0.0.1:11434"
ERROR_HEAD_CHARS = 200


class OllamaPolicyError(RuntimeError):
    """A request path outside ``ALLOWED_PATHS`` was refused (never sent)."""


class OllamaUnavailable(RuntimeError):
    """The server is unreachable, timed out or answered with something unusable."""


class OllamaHTTPError(OllamaUnavailable):
    """The server answered with an error status or an in-stream error chunk.

    ``status`` is the HTTP status; ``body_head`` the first 200 characters of the
    error text (callers must run it through a sanitizer before committing it).
    """

    def __init__(self, status: int, body_head: str) -> None:
        self.status = status
        self.body_head = body_head
        super().__init__(f"Ollama answered HTTP {status}")


def normalise_digest(digest: str | None) -> str | None:
    """Strip a ``sha256:`` prefix and lowercase; ``None`` stays ``None``."""
    if digest is None:
        return None
    text = str(digest).strip().lower()
    if text.startswith("sha256:"):
        text = text[len("sha256:") :]
    return text


def parse_ps(ps_json: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """Normalise a ``/api/ps`` answer.

    ``/api/ps`` has no ``gpu_fraction`` field (RESEARCH): it is computed here as
    ``size_vram / size`` and is ``None`` when either value is missing or ``size``
    is 0.
    """
    entries: list[dict[str, Any]] = []
    for model in (ps_json or {}).get("models") or []:
        size = model.get("size")
        size_vram = model.get("size_vram")
        fraction = None
        if isinstance(size, (int, float)) and size > 0 and isinstance(size_vram, (int, float)):
            fraction = size_vram / size
        entries.append(
            {
                "name": model.get("name") or model.get("model"),
                "digest": normalise_digest(model.get("digest")),
                "size": size,
                "size_vram": size_vram,
                "gpu_fraction": fraction,
                "expires_at": model.get("expires_at"),
                "context_length": model.get("context_length"),
            }
        )
    return entries


def _head(text: str) -> str:
    return text[:ERROR_HEAD_CHARS]


_SANITIZE_LABELS = {"path": "PATH_LIKE", "tcga_barcode": "TCGA_BARCODE", "gdc_uuid": "GDC_UUID", "url": "URL"}


def safe_error_head(text: str | None) -> str | None:
    """First 200 characters of an error body, or ``"redacted: <kind>"`` when unsafe.

    Error bodies can echo paths or URLs. ``spikelib.sanitize`` decides what is
    unsafe for committed JSON; the matched text itself is never kept.
    """
    if text is None:
        return None
    import spikelib  # local import: ollamalib stays usable without the spike helpers

    head = _head(text)
    try:
        spikelib.sanitize(head)
    except spikelib.SanitizeError as exc:
        kind = exc.kind.split(":")[0]
        return f"redacted: {_SANITIZE_LABELS.get(kind, kind.upper())}"
    return head


class OllamaClient:
    """Minimal synchronous client over ``httpx`` (``transport`` is for offline tests)."""

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        *,
        timeout_s: float = 600.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout_s = timeout_s
        self._transport = transport

    # ------------------------------------------------------------------ request core
    @contextlib.contextmanager
    def _request(self, method: str, path: str, body: Mapping[str, Any] | None = None) -> Iterator[httpx.Response]:
        """The only place a request is built: allowlist check first, then a streamed response."""
        if path not in ALLOWED_PATHS:
            raise OllamaPolicyError(f"path is not allowlisted: {path!r}")
        try:
            with httpx.Client(
                base_url=self._base_url, timeout=self._timeout_s, transport=self._transport
            ) as client:
                with client.stream(method, path, json=None if body is None else dict(body)) as response:
                    yield response
        except httpx.TransportError as exc:
            raise OllamaUnavailable(type(exc).__name__) from exc

    def _json(self, method: str, path: str, body: Mapping[str, Any] | None = None) -> Any:
        with self._request(method, path, body) as response:
            response.read()
            if response.status_code >= 400:
                raise OllamaHTTPError(response.status_code, _head(response.text))
            try:
                return response.json()
            except ValueError as exc:
                raise OllamaUnavailable("response was not JSON") from exc

    # ------------------------------------------------------------------ read-only endpoints
    def version(self) -> str | None:
        return self._json("GET", "/api/version").get("version")

    def tags(self) -> dict[str, Any]:
        return self._json("GET", "/api/tags")

    def ps(self) -> dict[str, Any]:
        return self._json("GET", "/api/ps")

    # ------------------------------------------------------------------ chat
    def chat_stream(
        self,
        model: str,
        messages: Sequence[Mapping[str, Any]],
        *,
        options: Mapping[str, Any],
        format: Any = None,  # noqa: A002 - the Ollama field name
        keep_alive: str | int = "10m",
    ) -> dict[str, Any]:
        """Stream ``/api/chat`` and return content, the final chunk and client timings.

        ``first_chunk_s`` is the client wall time to the first chunk, ``ttft_s``
        the wall time to the first chunk with non-empty ``message.content``
        (D-25), both measured from just before the request is sent.
        """
        body: dict[str, Any] = {
            "model": model,
            "messages": [dict(m) for m in messages],
            "stream": True,
            "keep_alive": keep_alive,
            "options": dict(options),
        }
        if format is not None:
            body["format"] = format
        started = time.perf_counter()
        first_chunk_s: float | None = None
        ttft_s: float | None = None
        chunks_count = 0
        parts: list[str] = []
        final: dict[str, Any] | None = None
        with self._request("POST", "/api/chat", body) as response:
            if response.status_code >= 400:
                response.read()
                raise OllamaHTTPError(response.status_code, _head(response.text))
            for line in response.iter_lines():
                if not line.strip():
                    continue
                try:
                    chunk = json.loads(line)
                except ValueError as exc:
                    raise OllamaUnavailable("stream chunk was not JSON") from exc
                elapsed = time.perf_counter() - started
                if "error" in chunk:
                    raise OllamaHTTPError(response.status_code, _head(str(chunk["error"])))
                chunks_count += 1
                if first_chunk_s is None:
                    first_chunk_s = elapsed
                text = (chunk.get("message") or {}).get("content") or ""
                if text and ttft_s is None:
                    ttft_s = elapsed
                parts.append(text)
                if chunk.get("done"):
                    final = chunk
        if final is None:
            raise OllamaUnavailable("stream ended without a final chunk")
        return {
            "content": "".join(parts),
            "final": final,
            "chunks_count": chunks_count,
            "first_chunk_s": first_chunk_s,
            "ttft_s": ttft_s,
            "wall_s": time.perf_counter() - started,
        }

    # ------------------------------------------------------------------ embeddings
    def embed(
        self,
        model: str,
        inputs: Sequence[str] | str,
        *,
        truncate: bool = False,
        keep_alive: str | int = "5m",
        options: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """``POST /api/embed``; never raises on an HTTP error status.

        Returns ``http_status``, the parsed ``json`` (``None`` when the body is not
        JSON) and ``error_head`` (first 200 characters of the body when the status
        is >= 400, else ``None``). Transport failures raise ``OllamaUnavailable``.
        """
        body: dict[str, Any] = {
            "model": model,
            "input": inputs if isinstance(inputs, str) else list(inputs),
            "truncate": truncate,
            "keep_alive": keep_alive,
        }
        if options is not None:
            body["options"] = dict(options)
        with self._request("POST", "/api/embed", body) as response:
            response.read()
            status = response.status_code
            try:
                parsed = response.json()
            except ValueError:
                parsed = None
            return {
                "http_status": status,
                "json": parsed,
                "error_head": _head(response.text) if status >= 400 else None,
            }

    # ------------------------------------------------------------------ unload
    def unload(self, model: str) -> Any:
        """Unload ``model`` now (``POST /api/generate`` with ``keep_alive: 0``)."""
        return self._json("POST", "/api/generate", {"model": model, "keep_alive": 0})

    def wait_ps_empty(self, timeout_s: float = 30.0, poll_s: float = 0.25) -> float | None:
        """Seconds until ``/api/ps`` lists no model, or ``None`` after ``timeout_s``."""
        started = time.perf_counter()
        while True:
            if not self.ps().get("models"):
                return time.perf_counter() - started
            if time.perf_counter() - started >= timeout_s:
                return None
            time.sleep(poll_s)

    def unload_all(self) -> list[str]:
        """Unload every resident model; returns the tags it unloaded (for notes)."""
        unloaded: list[str] = []
        for entry in parse_ps(self.ps()):
            name = entry["name"]
            if name:
                self.unload(name)
                unloaded.append(name)
        return unloaded
