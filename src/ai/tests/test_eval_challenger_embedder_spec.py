"""Phase 17's installed challenger is pinned without changing the shipped embedder."""

from __future__ import annotations

import json

import httpx
import numpy as np
from wsi_ai.knowledge.embedders import EMBEDDER_SPECS, OllamaEmbedder

KEY = "ollama:qwen3-embedding:0.6b"
DIGEST = "ac6da0dfba84a81fdbfbaf330198c33cd77c4cdfc53e8bc50eb581914a15621d"
INSTRUCTION = (
    "Instruct: Given a question or topic about lung cancer pathology and care pathways, "
    "retrieve guideline passages that address it\nQuery:"
)


def test_challenger_embedder_spec_pinned() -> None:
    spec = EMBEDDER_SPECS[KEY]
    assert (spec.key, spec.provider, spec.model) == (KEY, "ollama", "qwen3-embedding:0.6b")
    assert spec.digest == DIGEST
    assert (spec.dim, spec.max_tokens, spec.licence) == (1024, 32768, "Apache-2.0")
    assert spec.document_template == "{title} — {section_path}\n\n{text}"
    assert spec.query_template == INSTRUCTION + "{query}"
    # The challenger registers a separate identity; the shipped spec remains pinned.
    default = EMBEDDER_SPECS["ollama:bge-m3:567m"]
    assert default.digest == "7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab"
    assert default.query_template == "{query}"
    assert spec.spec_fingerprint() != default.spec_fingerprint()


def test_challenger_query_instruction_reaches_embed_request() -> None:
    captured = []

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/embed"
        captured.append(json.loads(request.content))
        return httpx.Response(200, json={"embeddings": [[1.0] + [0.0] * 1023]})

    embedder = OllamaEmbedder(
        EMBEDDER_SPECS[KEY], host="http://127.0.0.1:11434", timeout_s=1.0,
        options={"num_gpu": 0}, keep_alive="0", transport=httpx.MockTransport(respond),
    )
    vectors = embedder.embed_queries(["synthetic query"])
    assert vectors.shape == (1, 1024)
    np.testing.assert_allclose(np.linalg.norm(vectors, axis=1), [1.0])
    assert captured == [{
        "model": "qwen3-embedding:0.6b", "input": [INSTRUCTION + "synthetic query"],
        "truncate": False, "options": {"num_gpu": 0}, "keep_alive": "0",
    }]
