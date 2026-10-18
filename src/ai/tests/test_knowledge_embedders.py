"""Embedder specs, the fake hash embedder and the Ollama client (KB-05, D-34)."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from wsi_ai.knowledge.embedders import (
    EMBEDDER_SPECS,
    FAKE_EMBEDDER_DIGEST,
    EmbedderSpec,
    EmbedResult,
    FakeHashEmbedder,
    fake_hash_vector,
    make_embedder,
)
from wsi_ai.knowledge.errors import IndexIncompatibleError

REPO = Path(__file__).resolve().parents[3]
RUNTIME_JSON = REPO / "experiments" / "benchmarks" / "embedder_runtime.json"

BGE_KEY = "ollama:bge-m3:567m"
FAKE_KEY = "fake:hash-v1"
FULL_DIGEST = "7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab"

SYNTHETIC_ENV = {"WSI_ALLOW_SYNTHETIC_CORPUS": "1"}


# ------------------------------------------------------------------ Task 1 tracer
def test_embedder_specs_full_digest() -> None:
    results = json.loads(RUNTIME_JSON.read_text())["results"]
    spec = EMBEDDER_SPECS[BGE_KEY]
    assert spec.provider == "ollama"
    assert spec.model == "bge-m3:567m"
    assert spec.digest == FULL_DIGEST
    assert spec.digest == results["digest"]
    assert len(spec.digest) == 64 and spec.digest == spec.digest.lower()
    assert all(char in "0123456789abcdef" for char in spec.digest)
    assert spec.digest.startswith("790764642607")
    assert spec.dim == results["dim"] == 1024
    assert spec.max_tokens == 8192
    assert spec.document_template == "{title} — {section_path}\n\n{text}"
    assert spec.query_template == "{query}"
    assert spec.licence == "MIT"
    fake = EMBEDDER_SPECS[FAKE_KEY]
    assert fake.provider == "fake"
    assert fake.dim == 256
    assert fake.digest == FAKE_EMBEDDER_DIGEST
    assert fake.digest == hashlib.sha256(
        b"fake-hash-v1|dim=256|fold-word-unigram+bigram|blake2b-8|wsi-fake-emb-v1"
    ).hexdigest()
    assert isinstance(EMBEDDER_SPECS, dict)


def test_fake_deterministic_and_normalised() -> None:
    embedder = FakeHashEmbedder(EMBEDDER_SPECS[FAKE_KEY], SYNTHETIC_ENV)
    first = embedder.embed_documents(["TTF-1 and napsin A", ""])
    second = embedder.embed_documents(["TTF-1 and napsin A", ""])
    assert isinstance(first, EmbedResult)
    assert first.vectors.dtype == np.dtype("<f4")
    assert first.vectors.flags["C_CONTIGUOUS"]
    assert first.vectors.shape == (2, 256)
    assert first.token_counts is None
    np.testing.assert_array_equal(first.vectors, second.vectors)
    norms = np.linalg.norm(first.vectors.astype(np.float64), axis=1)
    np.testing.assert_allclose(norms, np.ones(2), atol=1e-6)
    assert not np.array_equal(first.vectors[0], first.vectors[1])
    # The empty text falls back to the whole-text hash: still unit norm, deterministic.
    assert float(np.linalg.norm(first.vectors[1].astype(np.float64))) == pytest.approx(1.0, abs=1e-6)
    assert fake_hash_vector("", 256).tobytes() == first.vectors[1].tobytes()


def test_fake_deterministic_across_processes() -> None:
    code = (
        "import sys; sys.path.insert(0, 'src/ai');"
        "from wsi_ai.knowledge.embedders import EMBEDDER_SPECS, fake_hash_vector;"
        "import hashlib;"
        "print(hashlib.sha256(fake_hash_vector('p40 favours squamous', 256).tobytes()).hexdigest())"
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    digests = set()
    for _ in range(3):
        proc = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=120,
            cwd=REPO,
            env=env,
        )
        assert proc.returncode == 0, proc.stderr[-2000:]
        digests.add(proc.stdout.strip())
    assert len(digests) == 1


def test_fake_verify_requires_switch() -> None:
    embedder = FakeHashEmbedder(EMBEDDER_SPECS[FAKE_KEY], {})
    with pytest.raises(IndexIncompatibleError) as exc_info:
        embedder.verify()
    assert exc_info.value.reason == "synthetic_refused"
    assert exc_info.value.error_code == "index_incompatible"
    allowed = FakeHashEmbedder(EMBEDDER_SPECS[FAKE_KEY], SYNTHETIC_ENV)
    status = allowed.verify()
    assert status.reachable is True
    assert status.model == "fake-hash-v1"
    assert status.digest == FAKE_EMBEDDER_DIGEST
    built = make_embedder(FAKE_KEY, host=None, timeout_s=5.0, environ=SYNTHETIC_ENV)
    assert isinstance(built, FakeHashEmbedder)
    assert built.verify().reachable is True
