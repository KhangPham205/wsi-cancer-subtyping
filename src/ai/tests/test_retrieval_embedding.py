"""Query-embedder construction with the output guard (D-23).

All transport goes through ``httpx.MockTransport``: no test performs a live
network call.  The one live-embedder test is ``pytest.mark.ollama`` opt-in
and skips with a reason when Ollama is absent.
"""

from __future__ import annotations

import os
from typing import Any

import httpx
import numpy as np
import pytest

from wsi_ai.knowledge.embedders import EMBEDDER_SPECS
from wsi_ai.knowledge.errors import EmbedderUnavailableError, IndexIncompatibleError
from wsi_ai.retrieval.embedding import QueryEmbedder, make_query_embedder

HOST = "http://127.0.0.1:11434"
OLLAMA_KEY = "ollama:bge-m3:567m"
FAKE_KEY = "fake:hash-v1"
OLLAMA_DIM = EMBEDDER_SPECS[OLLAMA_KEY].dim


def _manifest_embedder(which: str = FAKE_KEY, **overrides: Any) -> dict[str, Any]:
    spec = EMBEDDER_SPECS[which]
    mapping = {
        "key": spec.key,
        "provider": spec.provider,
        "model": spec.model,
        "digest": spec.digest,
        "dim": spec.dim,
        "max_tokens": spec.max_tokens,
        "query_template": spec.query_template,
        "document_template": spec.document_template,
    }
    mapping.update(overrides)
    return mapping


def _unit_rows(n: int, dim: int, seed: int = 7) -> list[list[float]]:
    rng = np.random.default_rng(seed)
    matrix = rng.standard_normal((n, dim))
    matrix /= np.linalg.norm(matrix, axis=1, keepdims=True)
    return matrix.tolist()


class _StubInner:
    """A scripted inner backend to exercise the guard layer only."""

    def __init__(self, dim: int, rows: Any) -> None:
        self.spec = EMBEDDER_SPECS[FAKE_KEY]
        self._dim_holder = dim
        self._rows = rows

    def verify(self) -> Any:
        raise AssertionError("not exercised here")

    def embed_queries(self, texts: Any) -> Any:
        return self._rows


def test_ollama_construction_sends_single_batched_request() -> None:
    """One ``/api/embed`` call carries every text with the query-time options."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"embeddings": _unit_rows(3, OLLAMA_DIM)})

    transport = httpx.MockTransport(handler)
    embedder = make_query_embedder(
        _manifest_embedder(OLLAMA_KEY),
        host=HOST,
        timeout_s=60,
        environ={},
        transport=transport,
    )
    assert isinstance(embedder, QueryEmbedder)
    assert embedder.spec is EMBEDDER_SPECS[OLLAMA_KEY]
    vectors = embedder.embed_queries(["first", "second", "third"])
    assert vectors.shape == (3, OLLAMA_DIM)
    assert vectors.dtype == np.dtype("<f4")
    assert len(seen) == 1
    import json as _json

    payload = _json.loads(seen[0].content.decode("utf-8"))
    assert seen[0].url.path == "/api/embed"
    assert payload["model"] == "bge-m3:567m"
    assert payload["input"] == ["first", "second", "third"]
    assert payload["truncate"] is False
    assert payload["options"] == {"num_gpu": 0}
    assert payload["keep_alive"] == "0"


def test_unknown_embedder_key_rejected() -> None:
    """An unregistered key raises ``embedder_mismatch`` before any transport."""
    with pytest.raises(IndexIncompatibleError) as caught:
        make_query_embedder(
            _manifest_embedder(OLLAMA_KEY, key="ollama:no-such-model"),
            host=HOST,
            timeout_s=60,
            environ={},
        )
    assert caught.value.reason == "embedder_mismatch"


def test_digest_mismatch_rejected() -> None:
    """A swapped digest raises ``embedder_mismatch`` before any transport."""
    with pytest.raises(IndexIncompatibleError) as caught:
        make_query_embedder(
            _manifest_embedder(OLLAMA_KEY, digest="0" * 64),
            host=HOST,
            timeout_s=60,
            environ={},
        )
    assert caught.value.reason == "embedder_mismatch"


def test_guard_rejects_bad_shape() -> None:
    """A wrong-dim matrix raises ``embedder_mismatch`` at the guard."""
    embedder = QueryEmbedder(_StubInner(EMBEDDER_SPECS[FAKE_KEY].dim, np.zeros((2, 8), dtype="<f4")))
    with pytest.raises(IndexIncompatibleError) as caught:
        embedder.embed_queries(["a", "b"])
    assert caught.value.reason == "embedder_mismatch"


def test_guard_rejects_non_finite() -> None:
    """A NaN entry raises ``embedder_mismatch`` at the guard."""
    rows = np.zeros((1, EMBEDDER_SPECS[FAKE_KEY].dim), dtype=np.float64)
    rows[0, 0] = np.nan
    embedder = QueryEmbedder(_StubInner(EMBEDDER_SPECS[FAKE_KEY].dim, rows))
    with pytest.raises(IndexIncompatibleError) as caught:
        embedder.embed_queries(["a"])
    assert caught.value.reason == "embedder_mismatch"


def test_guard_rejects_bad_norm() -> None:
    """A norm outside 1 ± 1e-3 raises ``embedder_mismatch`` at the guard."""
    rows = np.zeros((1, EMBEDDER_SPECS[FAKE_KEY].dim), dtype=np.float64)
    rows[0, 0] = 2.0
    embedder = QueryEmbedder(_StubInner(EMBEDDER_SPECS[FAKE_KEY].dim, rows))
    with pytest.raises(IndexIncompatibleError) as caught:
        embedder.embed_queries(["a"])
    assert caught.value.reason == "embedder_mismatch"


def test_fake_provider_embeds_with_switch() -> None:
    """The fake query embedder answers unit vectors when the switch is set."""
    environ = {**os.environ, "WSI_ALLOW_SYNTHETIC_CORPUS": "1"}
    embedder = make_query_embedder(
        _manifest_embedder(), host=HOST, timeout_s=60, environ=environ
    )
    assert embedder.spec is EMBEDDER_SPECS[FAKE_KEY]
    status = embedder.verify()
    assert status.reachable is True
    vectors = embedder.embed_queries(["ttf-1", "egfr"])
    assert vectors.shape == (2, EMBEDDER_SPECS[FAKE_KEY].dim)


def test_fake_verify_refuses_without_switch() -> None:
    """Without the switch the fake ``verify()`` refuses (``synthetic_refused``)."""
    environ = {
        key: value for key, value in os.environ.items() if key != "WSI_ALLOW_SYNTHETIC_CORPUS"
    }
    embedder = make_query_embedder(
        _manifest_embedder(), host=HOST, timeout_s=60, environ=environ
    )
    with pytest.raises(IndexIncompatibleError) as caught:
        embedder.verify()
    assert caught.value.reason == "synthetic_refused"


def test_unreachable_host_maps_llm_unavailable() -> None:
    """A dead transport propagates ``EmbedderUnavailableError`` (never remapped)."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("the embedder is unreachable", request=request)

    transport = httpx.MockTransport(handler)
    embedder = make_query_embedder(
        _manifest_embedder(OLLAMA_KEY),
        host=HOST,
        timeout_s=60,
        environ={},
        transport=transport,
    )
    with pytest.raises(EmbedderUnavailableError) as caught:
        embedder.embed_queries(["ttf-1"])
    assert caught.value.error_code == "llm_unavailable"
    assert caught.value.reason == "unreachable"
    assert HOST not in str(caught.value)


def test_ollama_bad_payload_propagates_unmapped() -> None:
    """Phase 11's fail-closed ``bad_response`` is never remapped by the guard."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"embeddings": [[0.0, 1.0]]})

    transport = httpx.MockTransport(handler)
    embedder = make_query_embedder(
        _manifest_embedder(OLLAMA_KEY),
        host=HOST,
        timeout_s=60,
        environ={},
        transport=transport,
    )
    with pytest.raises(EmbedderUnavailableError) as caught:
        embedder.embed_queries(["ttf-1"])
    assert caught.value.reason == "bad_response"


@pytest.mark.ollama
def test_live_ollama_query_embedder_verify() -> None:
    """Opt-in live check: the pinned bge-m3 answers ``verify()`` (D-23).

    Skips with a reason when Ollama is unreachable, the model is absent, or
    the digest differs — this host has no Ollama (11-31 lands it later).
    """
    embedder = make_query_embedder(
        _manifest_embedder(OLLAMA_KEY), host=HOST, timeout_s=10, environ=dict(os.environ)
    )
    try:
        status = embedder.verify()
    except EmbedderUnavailableError as exc:
        pytest.skip(f"live Ollama unavailable: {exc.reason}")
    except IndexIncompatibleError as exc:
        pytest.skip(f"live Ollama is not the pinned model: {exc.reason}")
    assert status.reachable is True
    assert status.digest == EMBEDDER_SPECS[OLLAMA_KEY].digest
