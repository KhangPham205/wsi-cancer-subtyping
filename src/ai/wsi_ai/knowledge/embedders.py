"""Embedding layer for the Phase 11 knowledge index (KB-05, D-34).

httpx and numpy are allowed only here among the API-unsafe knowledge modules:
this module is NOT API-safe and Phase 14 must never import it into FastAPI.

This module never pulls models.  The Ollama client only ever requests
``GET /api/tags`` (verify) and ``POST /api/embed`` (embed) on a loopback host;
the path allowlist is checked before any request is built, so there is no way
to reach ``/api/pull``, ``/api/chat`` or ``/api/generate`` through it.  Pulling
a model is always a user action.  Error texts never carry the server URL.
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
    """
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
