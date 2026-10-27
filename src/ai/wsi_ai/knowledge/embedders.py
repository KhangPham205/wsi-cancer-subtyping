"""Embedding layer for the Phase 11 knowledge index (KB-05, D-34).

httpx and numpy are allowed only here among the API-unsafe knowledge modules:
this module is NOT API-safe and Phase 14 must never import it into FastAPI.

This module never pulls models.  The Ollama client only ever requests
``GET /api/tags`` (verify) and ``POST /api/embed`` (embed) on a loopback host;
the path allowlist is checked before any request is built, so there is no way
to reach a pull, chat or generate endpoint through it.  Pulling
a model is always a user action.  Error texts never carry the server URL.

``make_embedder(device="gpu")`` only changes Ollama's model placement:
SPK-02 measured no speed gain for bge-m3 on the reference host, so ``cpu``
stays the default.
"""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass
from hashlib import blake2b
from typing import Any, Mapping, Protocol, Sequence

import httpx
import numpy as np

from wsi_ai.knowledge.canonical import canonical_json_bytes, sha256_hex
from wsi_ai.knowledge.errors import (
    ConfigError,
    EmbedderUnavailableError,
    IndexIncompatibleError,
)
from wsi_ai.knowledge.registry import synthetic_corpus_allowed
from wsi_ai.runtime.gpu_lease import GpuLeaseConfigError, resolve_ollama_host
from wsi_ai.text.normalize import fold

#: Digest of the digest-pinned bge-m3 model (ADR-30, full ``results.digest`` of
#: ``experiments/benchmarks/embedder_runtime.json``).  A re-pulled or swapped
#: model surfaces as ``embedder_mismatch``, never passes silently.
BGE_M3_567M_DIGEST = "7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab"

#: Phase 17's explicitly installed challenger; never the production default.
QWEN3_EMBEDDING_06B_DIGEST = "ac6da0dfba84a81fdbfbaf330198c33cd77c4cdfc53e8bc50eb581914a15621d"

#: Digest seed of the deterministic fake embedder (D-34).
FAKE_EMBEDDER_DIGEST = sha256_hex(
    b"fake-hash-v1|dim=256|fold-word-unigram+bigram|blake2b-8|wsi-fake-emb-v1"
)

#: Personalisation of the fake-embedder token hash (part of the digest seed).
_FAKE_HASH_PERSON = b"wsi-fake-emb-v1"

#: Bigram separator inside one fake-embedder token (never collides with fold output).
_FAKE_BIGRAM_SEP = "\x1f"


@dataclass(frozen=True)
class EmbedderSpec:
    """One pinned embedding model (D-34)."""

    key: str
    provider: str
    """``ollama`` or ``fake``."""
    model: str
    digest: str
    """64 lowercase hex, no ``sha256:`` prefix."""
    dim: int
    max_tokens: int
    document_template: str
    query_template: str
    licence: str

    def spec_fingerprint(self) -> str:
        """sha256 over the canonical JSON of this spec (identity input, D-35)."""
        return sha256_hex(canonical_json_bytes(asdict(self)))


EMBEDDER_SPECS: dict[str, EmbedderSpec] = {
    "ollama:bge-m3:567m": EmbedderSpec(
        key="ollama:bge-m3:567m",
        provider="ollama",
        model="bge-m3:567m",
        digest=BGE_M3_567M_DIGEST,
        dim=1024,
        max_tokens=8192,
        document_template="{title} — {section_path}\n\n{text}",
        query_template="{query}",
        licence="MIT",
    ),
    "fake:hash-v1": EmbedderSpec(
        key="fake:hash-v1",
        provider="fake",
        model="fake-hash-v1",
        digest=FAKE_EMBEDDER_DIGEST,
        dim=256,
        max_tokens=8192,
        document_template="{title} — {section_path}\n\n{text}",
        query_template="{query}",
        licence="MIT",
    ),
    "ollama:qwen3-embedding:0.6b": EmbedderSpec(
        key="ollama:qwen3-embedding:0.6b",
        provider="ollama",
        model="qwen3-embedding:0.6b",
        digest=QWEN3_EMBEDDING_06B_DIGEST,
        dim=1024,
        max_tokens=32768,
        document_template="{title} — {section_path}\n\n{text}",
        query_template=(
            "Instruct: Given a question or topic about lung cancer pathology and care pathways, "
            "retrieve guideline passages that address it\nQuery:{query}"
        ),
        licence="Apache-2.0",
    ),
}
"""Plain dict (not a MappingProxy) so Phase 17 can add a challenger key (D-02)."""


@dataclass(frozen=True)
class EmbedderStatus:
    """Result of :meth:`Embedder.verify`."""

    model: str
    digest: str
    reachable: bool


@dataclass(frozen=True)
class EmbedResult:
    """Result of :meth:`Embedder.embed_documents`."""

    vectors: np.ndarray
    """``float32`` C-order ``[n, dim]``, L2-normalised rows."""
    token_counts: tuple[int, ...] | None
    """Per-text ``prompt_eval_count``; only exact when each text had its own request."""
    raw_norms: tuple[float, ...] | None
    """Pre-normalisation L2 norms of the raw response vectors."""


class Embedder(Protocol):
    """One embedding backend behind a pinned :class:`EmbedderSpec`."""

    spec: EmbedderSpec

    def verify(self) -> EmbedderStatus:
        """Check the backend serves the pinned model; fail closed otherwise."""
        ...  # pragma: no cover

    def embed_documents(
        self, texts: Sequence[str], *, final_keep_alive: int | str | None = None
    ) -> EmbedResult:
        """Embed ready-to-index document strings."""
        ...  # pragma: no cover

    def embed_queries(self, texts: Sequence[str]) -> np.ndarray:
        """Embed query strings in exactly one request; ``float32`` ``[n, dim]``."""
        ...  # pragma: no cover


def _fake_token_vector(token: str, dim: int, acc: np.ndarray) -> None:
    """Add the signed one-hot of *token* into the float64 accumulator *acc*."""
    value = int.from_bytes(
        blake2b(token.encode("utf-8"), digest_size=8, person=_FAKE_HASH_PERSON).digest(),
        "big",
    )
    index = value % dim
    acc[index] += 1.0 if (value >> 63) & 1 else -1.0


def fake_hash_vector(text: str, dim: int) -> np.ndarray:
    """Deterministic L2-normalised ``float32`` vector for *text* (D-34).

    Word unigrams and bigrams of ``fold(text)`` are hashed with
    ``blake2b(digest_size=8, person=b'wsi-fake-emb-v1')`` into ``index % dim``
    plus a sign bit; an empty token list falls back to the whole-text hash.
    Pure Python plus numpy: identical bytes in every process.
    """
    folded = fold(text)
    words = [word for word in folded.split() if word]
    tokens = list(words)
    tokens.extend(
        _FAKE_BIGRAM_SEP.join((first, second)) for first, second in zip(words, words[1:])
    )
    if not tokens:
        tokens = [folded]
    acc = np.zeros(dim, dtype=np.float64)
    for token in tokens:
        _fake_token_vector(token, dim, acc)
    norm = float(np.linalg.norm(acc))
    if not norm > 0.0:  # pragma: no cover - unreachable: >= 1 token always lands
        acc[0] = 1.0
        norm = 1.0
    return np.ascontiguousarray(acc / norm, dtype="<f4")


class FakeHashEmbedder:
    """Deterministic hash embedder for synthetic builds (no Ollama needed).

    ``verify()`` requires the ``WSI_ALLOW_SYNTHETIC_CORPUS=1`` switch (D-13);
    without it the embedder refuses with ``synthetic_refused``.
    """

    def __init__(self, spec: EmbedderSpec, environ: Mapping[str, str] | None = None) -> None:
        self.spec = spec
        self._environ = environ

    def verify(self) -> EmbedderStatus:
        """Refuse unless the synthetic-corpus switch is set, else report reachable."""
        if not synthetic_corpus_allowed(self._environ):
            raise IndexIncompatibleError(
                "synthetic builds require WSI_ALLOW_SYNTHETIC_CORPUS=1",
                reason="synthetic_refused",
            )
        return EmbedderStatus(model=self.spec.model, digest=self.spec.digest, reachable=True)

    def embed_documents(
        self, texts: Sequence[str], *, final_keep_alive: int | str | None = None
    ) -> EmbedResult:
        """Hash every text; ``token_counts`` are always None (no tokeniser)."""
        rows = [fake_hash_vector(text, self.spec.dim) for text in texts]
        vectors = (
            np.ascontiguousarray(np.stack(rows).astype("<f4"), dtype="<f4")
            if rows
            else np.zeros((0, self.spec.dim), dtype="<f4")
        )
        norms = tuple(float(np.linalg.norm(row.astype(np.float64))) for row in rows)
        return EmbedResult(vectors=vectors, token_counts=None, raw_norms=norms)

    def embed_queries(self, texts: Sequence[str]) -> np.ndarray:
        """Hash every query string; one call, no requests (there is no server)."""
        rows = [fake_hash_vector(text, self.spec.dim) for text in texts]
        if not rows:
            return np.zeros((0, self.spec.dim), dtype="<f4")
        return np.ascontiguousarray(np.stack(rows).astype("<f4"), dtype="<f4")


def _normalise_digest(digest: str | None) -> str | None:
    """Strip a ``sha256:`` prefix and lowercase; ``None`` stays ``None``."""
    if digest is None:
        return None
    text = str(digest).strip().lower()
    if text.startswith("sha256:"):
        text = text[len("sha256:") :]
    return text


#: The only Ollama paths this module may request.  Checked before any
#: request is built, so a pull, chat or generate endpoint is unreachable.
_ALLOWED_PATHS = frozenset({"/api/tags", "/api/embed"})

#: Substring of the Ollama 400 body when the input exceeds the context length
#: with ``truncate: false``.
_CONTEXT_LENGTH_MARKER = "exceeds the context length"

#: Tolerance of the raw response-vector L2 norm around 1 (bge-m3 is normalised).
_NORM_TOLERANCE = 1e-3


class OllamaEmbedder:
    """Digest-pinned Ollama embedder (loopback only, allowlisted paths).

    ``verify()`` uses a 1 s connect / 5 s read timeout on ``GET /api/tags``.
    ``embed_documents`` loops in ``batch_size`` chunks over ``POST /api/embed``
    with ``truncate: false``; every chunk carries ``keep_alive`` (the instance
    value, except the last request uses ``final_keep_alive`` when given, sent
    as int 0 for an unload).  Bad answers fail closed with
    :class:`EmbedderUnavailableError`.
    """

    def __init__(
        self,
        spec: EmbedderSpec,
        *,
        host: str | None,
        timeout_s: float = 120,
        options: dict[str, Any] | None = None,
        keep_alive: int | str | None = None,
        batch_size: int = 1,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        try:
            self._host = resolve_ollama_host(host)
        except GpuLeaseConfigError as exc:
            raise ConfigError(str(exc), reason="non_loopback_host") from None
        self.spec = spec
        self._timeout_s = timeout_s
        self._options = dict(options) if options is not None else None
        self._keep_alive = keep_alive
        self._batch_size = batch_size
        self._transport = transport

    # ------------------------------------------------------------------ request core
    def _request(
        self,
        method: str,
        path: str,
        body: Mapping[str, Any] | None = None,
        *,
        timeout: float | httpx.Timeout | None = None,
    ) -> httpx.Response:
        """The only place a request is built: allowlist check first, then send."""
        if path not in _ALLOWED_PATHS:
            raise ConfigError(
                f"path is not allowlisted: {path!r}", reason="invalid_value"
            )
        try:
            with httpx.Client(
                timeout=self._timeout_s if timeout is None else timeout,
                transport=self._transport,
            ) as client:
                return client.request(
                    method, self._host + path, json=None if body is None else dict(body)
                )
        except httpx.TimeoutException as exc:
            raise EmbedderUnavailableError(
                "the embedder did not answer in time", reason="timeout"
            ) from exc
        except httpx.TransportError as exc:
            raise EmbedderUnavailableError(
                "the embedder is unreachable", reason="unreachable"
            ) from exc

    def verify(self) -> EmbedderStatus:
        """Match the spec model by ``name`` or ``model`` in ``/api/tags``.

        A ``sha256:`` digest prefix is stripped before comparing.  Raises
        ``IndexIncompatibleError("embedder_missing")`` when the model is absent
        and ``"embedder_mismatch"`` on a digest difference.
        """
        response = self._request(
            "GET", "/api/tags", timeout=httpx.Timeout(5.0, connect=1.0)
        )
        if response.status_code >= 400:
            raise EmbedderUnavailableError(
                "the embedder answered with an error", reason="http_error"
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise EmbedderUnavailableError(
                "the embedder answered with a bad response", reason="bad_response"
            ) from exc
        models = payload.get("models", []) if isinstance(payload, dict) else []
        for entry in models:
            if not isinstance(entry, dict):
                continue
            if entry.get("name") != self.spec.model and entry.get("model") != self.spec.model:
                continue
            digest = _normalise_digest(entry.get("digest")) or ""
            if digest != self.spec.digest:
                raise IndexIncompatibleError(
                    "the embedder serves a different model build",
                    reason="embedder_mismatch",
                )
            return EmbedderStatus(
                model=self.spec.model, digest=self.spec.digest, reachable=True
            )
        raise IndexIncompatibleError(
            "the pinned embedder model is not served", reason="embedder_missing"
        )

    # ------------------------------------------------------------------ embed
    def _embed_body(
        self, inputs: Sequence[str], keep_alive: int | str | None
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": self.spec.model,
            "input": list(inputs),
            "truncate": False,
        }
        if self._options is not None:
            body["options"] = dict(self._options)
        if keep_alive is not None:
            body["keep_alive"] = keep_alive
        return body

    def _checked_vectors(
        self, response: httpx.Response, expected_n: int
    ) -> tuple[np.ndarray, Any, tuple[float, ...]]:
        """Fail-closed parse of one ``/api/embed`` response.

        Returns the re-normalised ``float32`` C-order ``[n, dim]`` array, the
        raw ``prompt_eval_count`` value and the pre-normalisation L2 norms.
        HTTP 400 carrying the context-length marker maps to ``input_too_long``;
        every other bad answer maps to ``bad_response`` (or ``http_error`` for
        non-400 statuses).
        """
        if response.status_code == 400:
            try:
                error_text = str(response.json().get("error", ""))
            except ValueError:
                error_text = response.text
            if _CONTEXT_LENGTH_MARKER in error_text:
                raise EmbedderUnavailableError(
                    "the input is too long for the embedder", reason="input_too_long"
                )
            raise EmbedderUnavailableError(
                "the embedder answered with an error", reason="http_error"
            )
        if response.status_code >= 400:
            raise EmbedderUnavailableError(
                "the embedder answered with an error", reason="http_error"
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise EmbedderUnavailableError(
                "the embedder answered with a bad response", reason="bad_response"
            ) from exc
        embeddings = payload.get("embeddings") if isinstance(payload, dict) else None
        if not isinstance(embeddings, list) or len(embeddings) != expected_n:
            raise EmbedderUnavailableError(
                "the embedder answered with a bad response", reason="bad_response"
            )
        try:
            raw = np.asarray(embeddings, dtype=np.float64)
        except (TypeError, ValueError) as exc:
            raise EmbedderUnavailableError(
                "the embedder answered with a bad response", reason="bad_response"
            ) from exc
        if raw.shape != (expected_n, self.spec.dim):
            raise EmbedderUnavailableError(
                "the embedder answered with a bad response", reason="bad_response"
            )
        if not np.all(np.isfinite(raw)):
            raise EmbedderUnavailableError(
                "the embedder answered with a bad response", reason="bad_response"
            )
        norms = np.linalg.norm(raw, axis=1)
        if np.any(np.abs(norms - 1.0) > _NORM_TOLERANCE):
            raise EmbedderUnavailableError(
                "the embedder answered with a bad response", reason="bad_response"
            )
        vectors = np.ascontiguousarray((raw / norms[:, None]).astype("<f4"), dtype="<f4")
        count = payload.get("prompt_eval_count") if isinstance(payload, dict) else None
        return vectors, count, tuple(float(value) for value in norms)

    def embed_documents(
        self, texts: Sequence[str], *, final_keep_alive: int | str | None = None
    ) -> EmbedResult:
        """Embed document strings in ``batch_size`` chunks.

        ``token_counts`` come from ``prompt_eval_count`` only when
        ``batch_size == 1`` (one request per text); otherwise they are None.
        """
        pending = list(texts)
        if not pending:
            return EmbedResult(
                vectors=np.zeros((0, self.spec.dim), dtype="<f4"),
                token_counts=(),
                raw_norms=(),
            )
        size = max(1, self._batch_size)
        chunks = [pending[i : i + size] for i in range(0, len(pending), size)]
        parts: list[np.ndarray] = []
        token_counts: list[int] = []
        raw_norms: list[float] = []
        for position, chunk in enumerate(chunks):
            last = position == len(chunks) - 1
            if last and final_keep_alive is not None:
                keep_alive = final_keep_alive
            else:
                keep_alive = self._keep_alive
            response = self._request(
                "POST", "/api/embed", self._embed_body(chunk, keep_alive)
            )
            vectors, count, norms = self._checked_vectors(response, len(chunk))
            parts.append(vectors)
            raw_norms.extend(norms)
            if size == 1:
                if not isinstance(count, int) or isinstance(count, bool) or count < 0:
                    raise EmbedderUnavailableError(
                        "the embedder answered with a bad response",
                        reason="bad_response",
                    )
                token_counts.append(count)
        return EmbedResult(
            vectors=np.ascontiguousarray(np.vstack(parts), dtype="<f4"),
            token_counts=tuple(token_counts) if size == 1 else None,
            raw_norms=tuple(raw_norms),
        )

    def embed_queries(self, texts: Sequence[str]) -> np.ndarray:
        """Format ``spec.query_template`` and embed in exactly one request."""
        pending = list(texts)
        if not pending:
            return np.zeros((0, self.spec.dim), dtype="<f4")
        formatted = [self.spec.query_template.format(query=text) for text in pending]
        response = self._request(
            "POST", "/api/embed", self._embed_body(formatted, self._keep_alive)
        )
        vectors, _, _ = self._checked_vectors(response, len(formatted))
        return vectors


def make_embedder(
    key: str,
    *,
    host: str | None,
    timeout_s: float,
    device: str = "cpu",
    environ: Mapping[str, str] | None = None,
    transport: httpx.BaseTransport | None = None,
) -> Embedder:
    """Build the embedder registered as *key*.

    ``cpu`` maps to Ollama ``options {"num_gpu": 0}``; ``gpu`` keeps the default
    placement.  ``keep_alive`` is ``"2m"`` during a build; the final call of a
    build passes ``"0"``.  Unknown keys raise ``ConfigError("invalid_value")``
    listing the registered keys.

    ``device`` only changes Ollama's model placement: SPK-02 measured no speed
    gain for bge-m3 on the reference host with ``--device gpu`` (11-RESEARCH
    Pitfall 16), so ``cpu`` is the default.
    """
    if device not in ("cpu", "gpu"):
        raise ConfigError(
            f"Unknown device {device!r}; expected 'cpu' or 'gpu'.",
            reason="invalid_value",
        )
    try:
        spec = EMBEDDER_SPECS[key]
    except KeyError:
        raise ConfigError(
            f"Unknown embedder. Registered: {sorted(EMBEDDER_SPECS)}.",
            reason="invalid_value",
        ) from None
    if spec.provider == "fake":
        return FakeHashEmbedder(spec, environ)
    if device == "cpu":
        options: dict[str, Any] | None = {"num_gpu": 0}
    else:
        options = None
    return OllamaEmbedder(
        spec,
        host=host,
        timeout_s=timeout_s,
        options=options,
        keep_alive="2m",
        transport=transport,
    )
