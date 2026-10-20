"""Digest-pinned Ollama provider over raw httpx (D-10, D-11, GEN-01).

Request-body and digest-normalisation shapes are copied from
``experiments/spikes/ollamalib.py`` (never imported — spike code is not
product code).  ``httpx`` is imported only in this module (D-02).  No
``num_gpu``/``use_mmap`` option is ever sent, and ``/api/pull`` is never
called.

The chat stream runs a reader thread pushing NDJSON lines into a queue while
the calling thread enforces the first-chunk/idle/total deadlines, polling
``cancel`` on every slice.  Clock and sleep are injectable for tests.
"""

from __future__ import annotations

import json
import queue
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Sequence

import httpx

from wsi_ai.generation import llm_specs
from wsi_ai.generation.errors import (
    GenerationCancelledError,
    GenerationError,
    LLMContextOverflowError,
    LLMModelMissingError,
    LLMDigestMismatchError,
    LLMProtocolError,
    LLMTimeoutError,
    LLMUnavailableError,
    LLMUnsupportedVersionError,
)
from wsi_ai.generation.provider import (
    CancelToken,
    ChatMessage,
    ChatProgress,
    ChatResult,
    ProviderIdentity,
    ProviderStatus,
    RunnerOptions,
    SamplingOptions,
)

__all__ = [
    "OllamaProbe",
    "OllamaProvider",
    "verify_ollama_model",
]

#: The chat keep-alive (GENERATION §2.2): the model stays resident 10 minutes.
KEEP_ALIVE = "10m"

#: Cancel/deadline poll slice in seconds (D-10 polls cancel every 0.5 s; this
#: implementation polls at least that often).
_POLL_SLICE_S = 0.05

#: httpx write/pool timeouts (connect/read are per-call, D-10).
_WRITE_TIMEOUT_S = 10.0
_POOL_TIMEOUT_S = 2.0


@dataclass(frozen=True)
class OllamaProbe:
    """One snapshot of the server: exactly one GET per endpoint (D-11)."""

    version: str | None
    tags: list[dict[str, Any]]
    ps: list[dict[str, Any]]


def _parse_version(text: str | None) -> tuple[int, ...] | None:
    """Numeric prefix of a dotted version, or None when unparseable."""
    if not isinstance(text, str) or not text.strip():
        return None
    parts: list[int] = []
    for piece in text.strip().split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        if not digits and not parts:
            return None
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts) or None


def verify_ollama_model(
    host: str,
    tag: str,
    digest: str,
    *,
    min_version: str,
    timeout_s: float = 1.0,
    transport: httpx.BaseTransport | None = None,
) -> ProviderIdentity:
    """Check the server floor then the tag digest; one implementation (D-11).

    Works for tags outside ``LLM_SPECS`` (Phase 17's judge).  Raises
    :class:`LLMUnavailableError` when unreachable,
    :class:`LLMUnsupportedVersionError` below the floor,
    :class:`LLMModelMissingError` for an unlisted tag and
    :class:`LLMDigestMismatchError` on a digest difference.
    """
    try:
        with httpx.Client(trust_env=False, transport=transport) as client:
            version_text = _get_version(client, host, timeout_s)
            floor = _parse_version(min_version)
            server = _parse_version(version_text)
            if floor is None or server is None:
                raise LLMProtocolError("The language model server gave an unreadable version.")
            if server < floor:
                raise LLMUnsupportedVersionError(
                    f"Ollama server {version_text} is below the {min_version} floor."
                )
            installed = _find_tag_digest(client, host, tag, timeout_s)
    except (LLMUnavailableError, LLMProtocolError):
        raise
    except httpx.TimeoutException as exc:
        raise LLMUnavailableError("The language model did not answer in time.") from exc
    except httpx.TransportError as exc:
        raise LLMUnavailableError("The language model is currently unreachable.") from exc
    if installed is None:
        raise LLMModelMissingError(f"The language model {tag} is not installed.")
    if not llm_specs.digest_matches(installed, digest):
        raise LLMDigestMismatchError("The installed language model does not match the approved version.")
    return ProviderIdentity(
        provider="ollama",
        model_name=tag,
        model_digest=llm_specs.normalise_digest(digest) or "",
        server_version=version_text,
    )


def _get_version(client: httpx.Client, host: str, timeout_s: float) -> str | None:
    response = client.get(
        host + "/api/version",
        timeout=httpx.Timeout(timeout_s, connect=min(timeout_s, 2.0)),
    )
    if response.status_code >= 400:
        raise LLMProtocolError("The language model server gave an unreadable answer.")
    try:
        return response.json().get("version")
    except ValueError as exc:
        raise LLMProtocolError("The language model server gave an unreadable answer.") from exc


def _tag_entries(client: httpx.Client, host: str, timeout_s: float) -> list[dict[str, Any]]:
    response = client.get(
        host + "/api/tags",
        timeout=httpx.Timeout(timeout_s, connect=min(timeout_s, 2.0)),
    )
    if response.status_code >= 400:
        raise LLMProtocolError("The language model server gave an unreadable answer.")
    try:
        payload = response.json()
    except ValueError as exc:
        raise LLMProtocolError("The language model server gave an unreadable answer.") from exc
    models = payload.get("models", []) if isinstance(payload, dict) else []
    return [entry for entry in models if isinstance(entry, dict)]


def _find_tag_digest(
    client: httpx.Client, host: str, tag: str, timeout_s: float
) -> str | None:
    for entry in _tag_entries(client, host, timeout_s):
        if entry.get("name") == tag or entry.get("model") == tag:
            return entry.get("digest")
    return None


class OllamaProvider:
    """``POST /api/chat`` with stream plus keep-alive plus frozen options (D-10)."""

    def __init__(
        self,
        *,
        host: str,
        model: str,
        digest: str,
        min_version: str,
        runner: RunnerOptions,
        first_chunk_s: float = 180.0,
        idle_s: float = 60.0,
        total_s: float = 300.0,
        probe_timeout_s: float = 1.0,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        self._host = host.rstrip("/")
        self._model = model
        self._digest = digest
        self._min_version = min_version
        self._runner = runner
        self._first_chunk_s = first_chunk_s
        self._idle_s = idle_s
        self._total_s = total_s
        self._probe_timeout_s = probe_timeout_s
        self._transport = transport
        self._clock = clock if clock is not None else time.monotonic
        self._sleep = sleep if sleep is not None else time.sleep
        self._verified: ProviderIdentity | None = None

    # ------------------------------------------------------------------ options
    def _options_body(self, runner: RunnerOptions, sampling: SamplingOptions) -> dict[str, Any]:
        options: dict[str, Any] = {
            "num_ctx": runner.num_ctx,
            "num_batch": runner.num_batch,
            "temperature": sampling.temperature,
            "seed": sampling.seed,
            "top_k": sampling.top_k,
            "top_p": sampling.top_p,
            "repeat_penalty": sampling.repeat_penalty,
            "num_predict": sampling.num_predict,
        }
        if runner.num_thread is not None:
            options["num_thread"] = runner.num_thread
        return options

    def _chat_body(
        self,
        messages: Sequence[ChatMessage],
        schema: dict[str, Any] | None,
        runner: RunnerOptions,
        sampling: SamplingOptions,
        keep_alive: str | int,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": self._model,
            "messages": [{"role": message.role, "content": message.content} for message in messages],
            "stream": True,
            "keep_alive": keep_alive,
            "options": self._options_body(runner, sampling),
        }
        if schema is not None:
            body["format"] = schema
        return body

    # ------------------------------------------------------------------ chat
    def chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        schema: dict[str, Any] | None,
        runner: RunnerOptions | None,
        sampling: SamplingOptions,
        keep_alive: str | int = KEEP_ALIVE,
        on_progress: Callable[[ChatProgress], None] | None = None,
        cancel: CancelToken | None = None,
    ) -> ChatResult:
        """Stream one chat call; schema None omits the format key (GEN-01/empty)."""
        active_runner = runner if runner is not None else self._runner
        body = self._chat_body(messages, schema, active_runner, sampling, keep_alive)
        timeout = httpx.Timeout(connect=2.0, read=self._total_s, write=_WRITE_TIMEOUT_S, pool=_POOL_TIMEOUT_S)
        try:
            client = httpx.Client(trust_env=False, timeout=timeout, transport=self._transport)
        except httpx.TransportError as exc:
            raise LLMUnavailableError("The language model is currently unreachable.") from exc
        with client:
            cell: dict[str, Any] = {}
            events: queue.Queue[tuple[str, Any]] = queue.Queue()
            stop = threading.Event()

            def _open_and_read() -> None:
                try:
                    stream = client.stream("POST", self._host + "/api/chat", json=body)
                    response = stream.__enter__()
                except Exception as exc:  # noqa: BLE001 - connection failures surface below
                    events.put(("open_error", exc))
                    return
                cell["response"] = response
                cell["stream"] = stream
                if stop.is_set():
                    return
                events.put(("status", response.status_code))
                if stop.is_set():
                    return
                try:
                    for line in response.iter_lines():
                        if stop.is_set():
                            return
                        if line.strip():
                            events.put(("line", line))
                    if not stop.is_set():
                        events.put(("eof", None))
                except Exception as exc:  # noqa: BLE001 - transport errors surface as protocol errors
                    if not stop.is_set():
                        events.put(("error", exc))

            reader = threading.Thread(target=_open_and_read, daemon=True)
            start = self._clock()
            first_at: float | None = None
            last_at = start
            chunks = 0
            parts: list[str] = []
            opened = False
            reader.start()
            try:
                while True:
                    try:
                        kind, payload = events.get_nowait()
                    except queue.Empty:
                        kind, payload = None, None
                    now = self._clock()
                    if cancel is not None and cancel.is_cancelled():
                        raise GenerationCancelledError("The generation was cancelled.")
                    if first_at is None and now - start >= self._first_chunk_s:
                        raise LLMTimeoutError(
                            "The language model took too long to answer.", phase="first_chunk"
                        )
                    if opened and now - last_at >= self._idle_s:
                        raise LLMTimeoutError(
                            "The language model took too long to answer.", phase="idle"
                        )
                    if now - start >= self._total_s:
                        raise LLMTimeoutError(
                            "The language model took too long to answer.", phase="total"
                        )
                    if kind is None:
                        self._sleep(_POLL_SLICE_S)
                        continue
                    if kind == "open_error":
                        raise self._map_open_error(payload)
                    if kind == "status":
                        opened = True
                        last_at = self._clock()
                        if payload == 404:
                            raise LLMModelMissingError(
                                f"The language model {self._model} is not installed."
                            )
                        if payload >= 400:
                            raise LLMProtocolError(
                                "The language model gave an unreadable answer."
                            )
                        continue
                    if kind == "error":
                        raise LLMProtocolError("The language model gave an unreadable answer.")
                    if kind == "eof":
                        raise LLMProtocolError("The language model gave an unreadable answer.")
                    chunk = self._parse_line(payload)
                    chunks += 1
                    if first_at is None:
                        first_at = now
                    last_at = now
                    parts.append((chunk.get("message") or {}).get("content") or "")
                    if on_progress is not None:
                        on_progress(ChatProgress(chunks=chunks, first_chunk_received=True))
                    if chunk.get("done"):
                        return self._finish(chunk, "".join(parts), chunks, start, first_at, active_runner)
            finally:
                stop.set()
                response = cell.get("response")
                if response is not None:
                    try:
                        response.close()
                    except Exception:  # noqa: BLE001, S110 - close is best-effort after a breach
                        pass
                stream_ctx = cell.get("stream")
                if stream_ctx is not None:
                    try:
                        stream_ctx.__exit__(None, None, None)
                    except Exception:  # noqa: BLE001, S110 - close is best-effort after a breach
                        pass
                reader.join(timeout=1.0)

    @staticmethod
    def _map_open_error(exc: BaseException) -> GenerationError:
        if isinstance(exc, GenerationError):
            return exc
        if isinstance(exc, httpx.TimeoutException):
            return LLMTimeoutError("The language model took too long to answer.", phase="total")
        if isinstance(exc, httpx.TransportError):
            return LLMUnavailableError("The language model is currently unreachable.")
        return LLMProtocolError("The language model gave an unreadable answer.")

    @staticmethod
    def _parse_line(line: str) -> dict[str, Any]:
        try:
            chunk = json.loads(line)
        except ValueError as exc:
            raise LLMProtocolError("The language model gave an unreadable answer.") from exc
        if not isinstance(chunk, dict):
            raise LLMProtocolError("The language model gave an unreadable answer.")
        if "error" in chunk:
            raise LLMProtocolError("The language model gave an unreadable answer.")
        return chunk

    def _finish(
        self,
        final: dict[str, Any],
        text: str,
        chunks: int,
        start: float,
        first_at: float,
        runner: RunnerOptions,
    ) -> ChatResult:
        prompt_eval_count = int(final.get("prompt_eval_count") or 0)
        eval_count = int(final.get("eval_count") or 0)
        if prompt_eval_count + eval_count >= runner.num_ctx:
            raise LLMContextOverflowError("The available evidence is too large for the language model.")
        now = self._clock()
        return ChatResult(
            text=text,
            done_reason=str(final.get("done_reason") or "stop"),
            prompt_eval_count=prompt_eval_count,
            eval_count=eval_count,
            first_chunk_ms=(first_at - start) * 1000.0,
            load_ms=float(final.get("load_duration") or 0) / 1e6,
            prompt_eval_ms=float(final.get("prompt_eval_duration") or 0) / 1e6,
            eval_ms=float(final.get("eval_duration") or 0) / 1e6,
            total_ms=float(final.get("total_duration") or (now - start) * 1e9) / 1e6,
        )

    # ------------------------------------------------------------------ verify/status
    def verify_model(self) -> ProviderIdentity:
        """Floor check then tag digest; cached per instance (D-11)."""
        if self._verified is None:
            self._verified = verify_ollama_model(
                self._host,
                self._model,
                self._digest,
                min_version=self._min_version,
                timeout_s=self._probe_timeout_s,
                transport=self._transport,
            )
        return self._verified

    def probe(self) -> OllamaProbe:
        """Exactly one GET per version/tags/ps endpoint, never a POST (D-11)."""
        try:
            with httpx.Client(trust_env=False, transport=self._transport) as client:
                version_text: str | None = None
                try:
                    version_response = client.get(
                        self._host + "/api/version",
                        timeout=httpx.Timeout(self._probe_timeout_s, connect=min(self._probe_timeout_s, 2.0)),
                    )
                    if version_response.status_code < 400:
                        try:
                            payload = version_response.json()
                            version_text = payload.get("version") if isinstance(payload, dict) else None
                        except ValueError:
                            version_text = None
                except (httpx.TimeoutException, httpx.TransportError):
                    version_text = None
                try:
                    tags = _tag_entries(client, self._host, self._probe_timeout_s)
                except (LLMUnavailableError, LLMProtocolError, httpx.TimeoutException, httpx.TransportError):
                    tags = []
                ps_entries: list[dict[str, Any]] = []
                try:
                    ps_response = client.get(
                        self._host + "/api/ps",
                        timeout=httpx.Timeout(self._probe_timeout_s, connect=min(self._probe_timeout_s, 2.0)),
                    )
                    if ps_response.status_code < 400:
                        try:
                            payload = ps_response.json()
                            models = payload.get("models", []) if isinstance(payload, dict) else []
                            for entry in models:
                                if not isinstance(entry, dict):
                                    continue
                                ps_entries.append(
                                    {
                                        "name": entry.get("name") or entry.get("model"),
                                        "digest": llm_specs.normalise_digest(entry.get("digest")),
                                        "size": entry.get("size"),
                                        "size_vram": entry.get("size_vram"),
                                        "context_length": entry.get("context_length"),
                                    }
                                )
                        except ValueError:
                            ps_entries = []
                except (httpx.TimeoutException, httpx.TransportError):
                    ps_entries = []
        except httpx.TransportError as exc:
            raise LLMUnavailableError("The language model is currently unreachable.") from exc
        return OllamaProbe(version=version_text, tags=tags, ps=ps_entries)

    def status(self) -> ProviderStatus:
        """Derive the six states from one probe; never loads a model (D-11)."""
        probe = self.probe()
        if probe.version is None and not probe.tags and not probe.ps:
            return ProviderStatus(
                state="server_unreachable",
                detail="The Ollama server is unreachable.",
                server_version=None,
                digest_installed=None,
                loaded=False,
                size_vram=None,
            )
        floor = _parse_version(self._min_version)
        server = _parse_version(probe.version)
        if floor is None or server is None or server < floor:
            return ProviderStatus(
                state="unsupported_version",
                detail=f"Ollama server {probe.version} is below the {self._min_version} floor.",
                server_version=probe.version,
                digest_installed=None,
                loaded=False,
                size_vram=None,
            )
        installed: str | None = None
        for entry in probe.tags:
            if entry.get("name") == self._model or entry.get("model") == self._model:
                installed = llm_specs.normalise_digest(entry.get("digest"))
                break
        if installed is None:
            return ProviderStatus(
                state="model_missing",
                detail=f"The language model {self._model} is not installed.",
                server_version=probe.version,
                digest_installed=None,
                loaded=False,
                size_vram=None,
            )
        if not llm_specs.digest_matches(installed, self._digest):
            return ProviderStatus(
                state="digest_mismatch",
                detail="The installed language model does not match the approved version.",
                server_version=probe.version,
                digest_installed=installed,
                loaded=False,
                size_vram=None,
            )
        size_vram: int | None = None
        loaded = False
        for entry in probe.ps:
            if entry.get("name") == self._model:
                loaded = True
                raw = entry.get("size_vram")
                size_vram = raw if isinstance(raw, int) else None
                break
        return ProviderStatus(
            state="ready_warm" if loaded else "ready_cold",
            detail="The language model is ready.",
            server_version=probe.version,
            digest_installed=installed,
            loaded=loaded,
            size_vram=size_vram,
        )

    def placement(self) -> dict[str, Any]:
        """``/api/ps`` row for the model: name, size, size_vram, context_length if present."""
        probe = self.probe()
        for entry in probe.ps:
            if entry.get("name") == self._model:
                row: dict[str, Any] = {"name": entry.get("name")}
                for key in ("size", "size_vram", "context_length"):
                    if entry.get(key) is not None:
                        row[key] = entry.get(key)
                return row
        return {"name": self._model}

    def unload(self) -> None:
        """Delegate to Phase 5's helper (D-12); adapted, never copied."""
        from wsi_ai.runtime.gpu_lease import unload_ollama_models  # noqa: PLC0415 - lazy: keep import light

        unload_ollama_models(self._host, timeout_s=10.0)
