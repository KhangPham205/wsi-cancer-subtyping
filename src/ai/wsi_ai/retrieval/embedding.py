"""Query-time embedding: pinned-spec resolution plus the output guard (D-23).

:func:`make_query_embedder` resolves the manifest ``embedder`` mapping through
Phase 11's :data:`EMBEDDER_SPECS` with digest equality and constructs the
Phase 11 query embedder directly (the factory's build-time defaults are wrong
for retrieval, see below), or the Phase 11 fake embedder for provider
``fake``.  Every Phase 11 import goes through
:mod:`wsi_ai.retrieval.knowledge_io` (the D-01 seam); httpx enters only when
the constructors run, never at module import (D-02).

Query-time versus build-time asymmetry (RETRIEVAL §4.3): the index build
embeds documents through ``make_embedder`` with ``keep_alive="2m"`` (and the
final build call passes ``"0"``); retrieval embeds the formulated facet and
question strings with ``keep_alive="0"`` so the model unloads after the
single request, ``options={"num_gpu": 0}`` for CPU placement (VRAM safety
comes from the lease: the CLI holds it, jobs follow 14 D-14), and
``truncate: False`` always (sent by Phase 11's request body).  There is
exactly one ``/api/embed`` call per retrieval, carrying every plan text.

Output guard: every ``embed_queries`` output is checked for exact shape,
finite values and unit norm within the Phase 11 tolerance, raising the
re-exported :exc:`IndexIncompatibleError` with reason ``embedder_mismatch``
otherwise.  Phase 11's own response check fires first on its path (raising
``EmbedderUnavailableError("bad_response")``, never remapped here);
transport failures (unreachable host, timeouts) propagate unchanged with
``error_code`` ``llm_unavailable``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from wsi_ai.retrieval import knowledge_io
from wsi_ai.retrieval.errors import IndexIncompatibleError

__all__ = ["QueryEmbedder", "make_query_embedder"]


def _normalise_digest(digest: Any) -> str:
    """Lowercase hex without a ``sha256:`` prefix (mirrors Phase 11)."""
    text = str(digest).strip().lower()
    if text.startswith("sha256:"):
        text = text[len("sha256:") :]
    return text


def _guard_query_vectors(vectors: Any, dim: int) -> Any:
    """Reject a malformed query-vector matrix with ``embedder_mismatch`` (D-23)."""
    matrix = np.asarray(vectors)
    if matrix.ndim != 2 or matrix.shape[1] != dim:
        raise IndexIncompatibleError(
            "the query embedder returned a bad shape.",
            reason="embedder_mismatch",
            detail=f"expected_dim:{dim}",
        )
    values = matrix.astype(np.float64)
    if not np.all(np.isfinite(values)):
        raise IndexIncompatibleError(
            "the query embedder returned a non-finite value.",
            reason="embedder_mismatch",
            detail="non_finite",
        )
    tolerance = knowledge_io.embedder_norm_tolerance()
    norms = np.linalg.norm(values, axis=1)
    if norms.shape[0] and np.any(np.abs(norms - 1.0) > tolerance):
        raise IndexIncompatibleError(
            "the query embedder returned a non-unit vector.",
            reason="embedder_mismatch",
            detail="norm_out_of_tolerance",
        )
    return vectors


class QueryEmbedder:
    """A Phase 11 embedder plus the D-23 output guard (``spec`` + ``embed_queries``).

    ``verify()`` delegates unchanged (Phase 11 check 12 runs it); transport
    failures propagate with ``llm_unavailable``.  ``embed_queries`` delegates
    in exactly one call carrying every text, then guards the output.
    """

    def __init__(self, inner: Any) -> None:
        self._inner = inner

    @property
    def spec(self) -> Any:
        """The pinned embedder spec of the wrapped backend."""
        return self._inner.spec

    @property
    def dim(self) -> int:
        """The embedding dimension (``spec.dim``)."""
        return self._inner.spec.dim

    def verify(self) -> Any:
        """Check the backend serves the pinned model; fail closed otherwise."""
        return self._inner.verify()

    def embed_queries(self, texts: Sequence[str]) -> Any:
        """Embed every query string in one call; the output is shape-guarded."""
        vectors = self._inner.embed_queries(texts)
        return _guard_query_vectors(vectors, self._inner.spec.dim)


def make_query_embedder(
    manifest_embedder: Mapping[str, Any],
    *,
    host: str | None,
    timeout_s: float,
    environ: Mapping[str, str] | None = None,
    transport: Any = None,
) -> QueryEmbedder:
    """Build the pinned query embedder for a manifest ``embedder`` mapping (D-23).

    The ``key`` resolves through ``EMBEDDER_SPECS`` with digest equality;
    provider ``ollama`` constructs the Phase 11 embedder with CPU placement,
    zero keep-alive and no truncation, provider ``fake`` the Phase 11 fake
    embedder with *environ*.  Anything else raises ``embedder_mismatch``.
    *transport* is test-only (``httpx.MockTransport``); production passes none.
    """
    key = manifest_embedder.get("key") if isinstance(manifest_embedder, Mapping) else None
    try:
        spec = knowledge_io.resolve_embedder_spec(key) if key is not None else None
    except KeyError:
        spec = None
    if spec is None:
        raise IndexIncompatibleError(
            "the manifest names an unknown embedder.",
            reason="embedder_mismatch",
            detail="unknown_embedder_key",
        ) from None
    if _normalise_digest(manifest_embedder.get("digest")) != _normalise_digest(spec.digest):
        raise IndexIncompatibleError(
            "the manifest embedder digest differs from the pinned spec.",
            reason="embedder_mismatch",
            detail="digest_mismatch",
        )
    if spec.provider == "ollama":
        inner = knowledge_io.make_ollama_query_embedder(
            spec,
            host=host,
            timeout_s=timeout_s,
            options={"num_gpu": 0},
            keep_alive="0",
            transport=transport,
        )
    elif spec.provider == "fake":
        inner = knowledge_io.make_fake_embedder(spec, environ)
    else:  # pragma: no cover - the two pinned specs cover both providers
        raise IndexIncompatibleError(
            "the manifest names an unsupported embedder provider.",
            reason="embedder_mismatch",
            detail="unknown_provider",
        )
    return QueryEmbedder(inner)
