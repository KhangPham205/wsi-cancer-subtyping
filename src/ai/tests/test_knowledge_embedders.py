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

import httpx

from wsi_ai.knowledge.embedders import (
    EMBEDDER_SPECS,
    FAKE_EMBEDDER_DIGEST,
    EmbedderSpec,
    EmbedResult,
    FakeHashEmbedder,
    OllamaEmbedder,
    fake_hash_vector,
    make_embedder,
)
from wsi_ai.knowledge.errors import (
    ConfigError,
    EmbedderUnavailableError,
    IndexIncompatibleError,
)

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


# ------------------------------------------------------------------ Task 2: Ollama
HOST = "http://127.0.0.1:11434"
UNIT_VEC = (np.full(1024, 1.0 / 32.0)).tolist()


def _tags_response(digest: str, *, name: str = "bge-m3:567m") -> httpx.Response:
    return httpx.Response(
        200, json={"models": [{"name": name, "model": name, "digest": digest}]}
    )


def _embed_response(
    vectors: list[list[float]], *, count: int | None = 7
) -> httpx.Response:
    payload: dict = {"embeddings": vectors}
    if count is not None:
        payload["prompt_eval_count"] = count
    return httpx.Response(200, json=payload)


class _Recorder:
    """An httpx transport handler that logs every request before answering."""

    def __init__(self, handler) -> None:
        self.requests: list[httpx.Request] = []
        self._handler = handler

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self._handler(request)


def _ollama(responder, **kwargs) -> tuple[OllamaEmbedder, _Recorder]:
    recorder = _Recorder(responder)
    embedder = OllamaEmbedder(
        EMBEDDER_SPECS[BGE_KEY],
        host=HOST,
        timeout_s=5.0,
        transport=httpx.MockTransport(recorder),
        **kwargs,
    )
    return embedder, recorder


def _request_bodies(recorder: _Recorder) -> list[dict]:
    return [json.loads(request.content.decode("utf-8")) for request in recorder.requests]


def test_embed_body_truncate_false_and_options() -> None:
    def responder(request: httpx.Request) -> httpx.Response:
        return _embed_response([UNIT_VEC], count=11)

    embedder, recorder = _ollama(
        responder, options={"num_gpu": 0}, keep_alive="2m"
    )
    result = embedder.embed_documents(["alpha", "beta"], final_keep_alive=0)
    assert len(recorder.requests) == 2
    assert all(request.url.path == "/api/embed" for request in recorder.requests)
    bodies = _request_bodies(recorder)
    assert bodies[0]["model"] == "bge-m3:567m"
    assert bodies[0]["input"] == ["alpha"]
    assert bodies[0]["truncate"] is False
    assert bodies[0]["options"] == {"num_gpu": 0}
    assert bodies[0]["keep_alive"] == "2m"
    assert bodies[1]["keep_alive"] == 0
    assert result.vectors.shape == (2, 1024)
    assert result.vectors.dtype == np.dtype("<f4")

    plain, plain_recorder = _ollama(responder)
    plain.embed_documents(["alpha"])
    plain_body = _request_bodies(plain_recorder)[0]
    assert "options" not in plain_body
    assert "keep_alive" not in plain_body


def test_verify_digest_prefix_stripped() -> None:
    embedder, recorder = _ollama(
        lambda request: _tags_response("sha256:" + FULL_DIGEST)
    )
    status = embedder.verify()
    assert status == status  # frozen dataclass value
    assert status.reachable is True
    assert status.model == "bge-m3:567m"
    assert status.digest == FULL_DIGEST
    assert recorder.requests[0].url.path == "/api/tags"
    assert recorder.requests[0].method == "GET"

    # Matching by the "model" field alone also verifies.
    by_model, _ = _ollama(
        lambda request: httpx.Response(
            200, json={"models": [{"model": "bge-m3:567m", "digest": FULL_DIGEST}]}
        )
    )
    assert by_model.verify().reachable is True


def test_digest_mismatch_and_missing() -> None:
    mismatch, _ = _ollama(lambda request: _tags_response("0" * 64))
    with pytest.raises(IndexIncompatibleError) as exc_info:
        mismatch.verify()
    assert exc_info.value.reason == "embedder_mismatch"
    assert exc_info.value.error_code == "index_incompatible"

    missing, _ = _ollama(lambda request: httpx.Response(200, json={"models": []}))
    with pytest.raises(IndexIncompatibleError) as exc_info:
        missing.verify()
    assert exc_info.value.reason == "embedder_missing"


def test_unreachable_llm_unavailable() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    embedder, _ = _ollama(refuse)
    with pytest.raises(EmbedderUnavailableError) as exc_info:
        embedder.verify()
    assert exc_info.value.reason == "unreachable"
    assert exc_info.value.error_code == "llm_unavailable"
    assert "127.0.0.1" not in str(exc_info.value)

    def stall(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timed out")

    slow, _ = _ollama(stall)
    with pytest.raises(EmbedderUnavailableError) as exc_info:
        slow.embed_documents(["alpha"])
    assert exc_info.value.reason == "timeout"
    assert "127.0.0.1" not in str(exc_info.value)


def test_http_error_status() -> None:
    failing, _ = _ollama(lambda request: httpx.Response(500, json={"error": "boom"}))
    with pytest.raises(EmbedderUnavailableError) as exc_info:
        failing.verify()
    assert exc_info.value.reason == "http_error"


def test_queries_single_request() -> None:
    embedder, recorder = _ollama(
        lambda request: _embed_response([UNIT_VEC] * 3, count=5)
    )
    vectors = embedder.embed_queries(["q1", "q2", "q3"])
    assert len(recorder.requests) == 1
    assert recorder.requests[0].url.path == "/api/embed"
    body = _request_bodies(recorder)[0]
    assert body["input"] == ["q1", "q2", "q3"]
    assert vectors.shape == (3, 1024)
    assert vectors.dtype == np.dtype("<f4")


def test_bad_dim_nonfinite_norm_rejected() -> None:
    short, _ = _ollama(lambda request: _embed_response([[0.5] * 1023], count=1))
    with pytest.raises(EmbedderUnavailableError) as exc_info:
        short.embed_documents(["alpha"])
    assert exc_info.value.reason == "bad_response"

    bad_vec = UNIT_VEC[:]
    bad_vec[0] = "NaN"  # raw JSON token; httpx refuses to *encode* NaN, so hand-build it
    nan_payload = (
        '{"embeddings": [['
        + ", ".join("NaN" if value == "NaN" else repr(value) for value in bad_vec)
        + "]], \"prompt_eval_count\": 1}"
    )
    nan_case, _ = _ollama(
        lambda request: httpx.Response(200, content=nan_payload.encode("utf-8"))
    )
    with pytest.raises(EmbedderUnavailableError) as exc_info:
        nan_case.embed_documents(["alpha"])
    assert exc_info.value.reason == "bad_response"

    flat = (np.full(1024, 0.9 / 32.0)).tolist()  # norm 0.9, outside 1 ± 1e-3
    skew, _ = _ollama(lambda request: _embed_response([flat], count=1))
    with pytest.raises(EmbedderUnavailableError) as exc_info:
        skew.embed_documents(["alpha"])
    assert exc_info.value.reason == "bad_response"

    wrong_count, _ = _ollama(
        lambda request: _embed_response([UNIT_VEC, UNIT_VEC], count=2)
    )
    with pytest.raises(EmbedderUnavailableError) as exc_info:
        wrong_count.embed_documents(["alpha"])
    assert exc_info.value.reason == "bad_response"


def test_input_too_long_400() -> None:
    def overflow(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400, json={"error": "the input length exceeds the context length"}
        )

    embedder, _ = _ollama(overflow)
    with pytest.raises(EmbedderUnavailableError) as exc_info:
        embedder.embed_documents(["alpha" * 100000])
    assert exc_info.value.reason == "input_too_long"


def test_batch_size_1_token_counts() -> None:
    counts = iter([10, 20, 30])

    def responder(request: httpx.Request) -> httpx.Response:
        return _embed_response([UNIT_VEC], count=next(counts))

    embedder, recorder = _ollama(responder)
    result = embedder.embed_documents(["a", "b", "c"])
    assert len(recorder.requests) == 3
    assert result.token_counts == (10, 20, 30)
    assert len(result.raw_norms or ()) == 3

    batched, batched_recorder = _ollama(
        lambda request: _embed_response(
            [UNIT_VEC] * len(json.loads(request.content.decode("utf-8"))["input"]),
            count=99,
        ),
        batch_size=2,
    )
    batched_result = batched.embed_documents(["a", "b", "c"])
    assert len(batched_recorder.requests) == 2
    assert batched_result.token_counts is None
    assert batched_result.vectors.shape == (3, 1024)


def test_never_calls_pull_chat_generate() -> None:
    def responder(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return _tags_response(FULL_DIGEST)
        return _embed_response([UNIT_VEC], count=4)

    embedder, recorder = _ollama(responder)
    embedder.verify()
    embedder.embed_documents(["alpha"])
    embedder.embed_queries(["beta"])
    assert {request.url.path for request in recorder.requests} == {
        "/api/tags",
        "/api/embed",
    }

    def explode(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("transport must not be reached")

    guarded, _ = _ollama(explode)
    with pytest.raises(ConfigError):
        guarded._request("GET", "/api/pull")


def test_non_loopback_host_rejected() -> None:
    with pytest.raises(ConfigError) as exc_info:
        OllamaEmbedder(EMBEDDER_SPECS[BGE_KEY], host="http://10.0.0.5:11434")
    assert exc_info.value.reason == "non_loopback_host"
    assert exc_info.value.error_code == "config_invalid"
    assert "10.0.0.5" not in str(exc_info.value)


# ------------------------------------------------------------------ Task 3: builder
GOLDEN_FINGERPRINTS = {
    BGE_KEY: "d04b25a9e68154640157940384e5c92ce808420a2284ea14388f26fb63240dc6",
    FAKE_KEY: "69a6d525ced229d19123b93269be70679a5bdcd682c104369db5a9bac9119114",
    "ollama:qwen3-embedding:0.6b": "37f178a6b75a4d0508c71a60e8fa060e58affc688a5deffc69ed06465cc3bab4",
}
"""Pinned ``spec_fingerprint()`` values, measured 2026-10-18.

Golden-literal rule: never edit a literal except in the commit that deliberately
changes the spec fields — a fingerprint change re-keys every stored index that
records the embedder spec.
"""


def test_make_embedder_cpu_gpu_options() -> None:
    cpu = make_embedder(BGE_KEY, host=HOST, timeout_s=5.0, device="cpu")
    assert isinstance(cpu, OllamaEmbedder)
    assert cpu._options == {"num_gpu": 0}
    assert cpu._keep_alive == "2m"
    gpu = make_embedder(BGE_KEY, host=HOST, timeout_s=5.0, device="gpu")
    assert isinstance(gpu, OllamaEmbedder)
    assert gpu._options is None
    assert gpu._keep_alive == "2m"
    with pytest.raises(ConfigError) as exc_info:
        make_embedder(BGE_KEY, host=HOST, timeout_s=5.0, device="cuda")
    assert exc_info.value.reason == "invalid_value"
    with pytest.raises(ConfigError) as exc_info:
        make_embedder("ollama:missing:1b", host=HOST, timeout_s=5.0)
    assert exc_info.value.reason == "invalid_value"
    assert str(sorted(EMBEDDER_SPECS)) in str(exc_info.value)


def test_spec_fingerprint_stable() -> None:
    for key, golden in GOLDEN_FINGERPRINTS.items():
        assert EMBEDDER_SPECS[key].spec_fingerprint() == golden
    assert set(GOLDEN_FINGERPRINTS) == set(EMBEDDER_SPECS)


def test_specs_open_for_challenger(monkeypatch: pytest.MonkeyPatch) -> None:
    challenger = EmbedderSpec(
        key="ollama:challenger:1b",
        provider="fake",
        model="challenger-1b",
        digest="1" * 64,
        dim=256,
        max_tokens=512,
        document_template="{text}",
        query_template="{query}",
        licence="MIT",
    )
    extended = dict(EMBEDDER_SPECS)
    extended[challenger.key] = challenger
    monkeypatch.setattr(
        "wsi_ai.knowledge.embedders.EMBEDDER_SPECS", extended
    )
    built = make_embedder(
        challenger.key, host=None, timeout_s=5.0, environ=SYNTHETIC_ENV
    )
    assert isinstance(built, FakeHashEmbedder)
    assert built.spec.key == challenger.key
