"""Runtime behaviour of the index builder: lease, reuse, crash and offline (KB-05, 11-25).

Task 1 (tracer): an Ollama-embedder build over ``httpx.MockTransport`` (embed)
with ``FakeOllama`` on loopback as the unload target takes the GPU lease via
``gpu_session(device="cpu", purpose="kb_index_build")``, unloads before the
first embed, sends ``keep_alive "2m"`` with the last request ``keep_alive 0``,
uses CPU options, and publishes without importing torch (subprocess check).
"""

from __future__ import annotations

import dataclasses
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import httpx
import numpy as np
import pytest
from fake_ollama import FakeOllama

from wsi_ai.knowledge import index_build as build_mod
from wsi_ai.knowledge.embedders import EMBEDDER_SPECS, OllamaEmbedder
from wsi_ai.knowledge.errors import ConfigError, error_payload, exit_code_for, run_cli
from wsi_ai.knowledge.index_build import BUILD_LEASE_WAIT_S, BuildRequest, build_index
from wsi_ai.knowledge.settings import KnowledgeSettings
from wsi_ai.runtime.gpu_lease import GpuBusyError, GpuLease

AI_ROOT = Path(__file__).resolve().parents[1]
BGE_KEY = "ollama:bge-m3:567m"
BGE_DIGEST = EMBEDDER_SPECS[BGE_KEY].digest
BGE_DIM = EMBEDDER_SPECS[BGE_KEY].dim
UNIT_VEC = (np.full(BGE_DIM, 1.0 / float(np.sqrt(BGE_DIM)))).tolist()
LOOPBACK_HOST = "http://127.0.0.1:11434"


def _synthetic_environ() -> dict[str, str]:
    return {**os.environ, "WSI_ALLOW_SYNTHETIC_CORPUS": "1"}


def _prepare_tree(root: Path, environ: dict[str, str]):
    from wsi_ai.knowledge.testing.synthetic import prepare_synthetic_knowledge

    prepped = prepare_synthetic_knowledge(root / "kb")
    settings = KnowledgeSettings.from_env(environ)
    settings = dataclasses.replace(
        settings,
        knowledge_dir=prepped.knowledge_dir,
        knowledge_data_dir=prepped.knowledge_data_dir,
        indexes_dir=prepped.knowledge_dir.parent / "indexes",
    )
    return prepped, settings


class _Recorder:
    def __init__(self, handler) -> None:
        self.requests: list[httpx.Request] = []
        self._handler = handler

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self._handler(request)


def _mock_ollama_embedder(recorder: _Recorder, *, options=None) -> OllamaEmbedder:
    def responder(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {"name": "bge-m3:567m", "model": "bge-m3:567m", "digest": BGE_DIGEST}
                    ]
                },
            )
        if request.url.path == "/api/embed":
            try:
                body = json.loads(request.content.decode("utf-8"))
            except ValueError:
                body = {}
            n = len(body.get("input", []))
            return httpx.Response(
                200, json={"embeddings": [UNIT_VEC] * n, "prompt_eval_count": 7}
            )
        return httpx.Response(404, json={"error": "not found"})

    recorder._handler = responder
    return OllamaEmbedder(
        EMBEDDER_SPECS[BGE_KEY],
        host=LOOPBACK_HOST,
        timeout_s=30.0,
        options=dict(options) if options is not None else {"num_gpu": 0},
        keep_alive="2m",
        batch_size=1,
        transport=httpx.MockTransport(recorder),
    )


def _bodies(recorder: _Recorder) -> list[dict]:
    out = []
    for r in recorder.requests:
        if r.url.path != "/api/embed":
            continue
        out.append(json.loads(r.content.decode("utf-8")))
    return out


# ------------------------------------------------------------------ Task 1 tracer


def test_ollama_build_takes_lease_and_unloads(tmp_path: Path, monkeypatch) -> None:
    """Lease holder kb_index_build, unload before first embed, keep_alive 0 last."""
    environ = _synthetic_environ()
    prepped, settings = _prepare_tree(tmp_path, environ)
    events: list[tuple[float, str]] = []
    import time as _time

    real_unload = build_mod.gpu_session.__wrapped__ if hasattr(build_mod.gpu_session, "__wrapped__") else None
    # Capture gpu_session kwargs while calling through to the real implementation.
    real_session = build_mod.gpu_session
    captured: dict = {}

    from contextlib import contextmanager

    @contextmanager
    def _spy_session(**kwargs):
        captured.update(kwargs)
        with real_session(**kwargs) as session:
            yield session

    monkeypatch.setattr(build_mod, "gpu_session", _spy_session)

    # Order proof: wrap the unload entry and the embed call with timestamps.
    import wsi_ai.runtime.gpu_session as session_mod

    real_unload_fn = session_mod.unload_ollama_models
    real_embed = OllamaEmbedder.embed_documents

    def _timed_unload(*args, **kwargs):
        events.append((_time.monotonic(), "unload"))
        return real_unload_fn(*args, **kwargs)

    def _timed_embed(self, texts, **kwargs):
        events.append((_time.monotonic(), "embed"))
        return real_embed(self, texts, **kwargs)

    monkeypatch.setattr(session_mod, "unload_ollama_models", _timed_unload)
    monkeypatch.setattr(OllamaEmbedder, "embed_documents", _timed_embed)

    recorder = _Recorder(lambda request: httpx.Response(500, json={}))
    embedder = _mock_ollama_embedder(recorder)
    with FakeOllama(models=["qwen2.5:7b-instruct-q4_K_M"]) as fake:
        settings = dataclasses.replace(settings, ollama_host=fake.url)
        request = BuildRequest(
            settings=settings,
            embedder=embedder,
            device="cpu",
            batch_size=1,
            raw_dirs=(prepped.raw_root,),
            normalized_dir=prepped.knowledge_data_dir / "normalized",
            indexes_dir=prepped.knowledge_dir.parent / "indexes",
            gpu_lease=True,
            environ=environ,
        )
        result = build_index(request)
        assert result.status == "built"
        # The unload target saw a keep_alive:0 generate call and is now empty.
        generate_calls = [
            body for method, path, body in fake.requests
            if method == "POST" and path == "/api/generate"
        ]
        assert any(call is not None and call.get("keep_alive") == 0 for call in generate_calls)
        assert sorted(fake.loaded) == []

    assert captured.get("device") == "cpu"
    assert captured.get("mode") == "on"
    assert captured.get("holder_kind") == "cli"
    assert str(captured.get("holder_id", "")).startswith("kb_index_build:idx_")
    assert captured.get("purpose") == "kb_index_build"
    assert captured.get("ollama_host") == settings.ollama_host
    assert captured.get("wait_s") == BUILD_LEASE_WAIT_S == 60.0

    kinds = [kind for _, kind in sorted(events)]
    assert "unload" in kinds and "embed" in kinds
    assert kinds.index("unload") < kinds.index("embed")

    bodies = _bodies(recorder)
    assert bodies, "expected embed requests"
    assert all(body.get("options") == {"num_gpu": 0} for body in bodies)
    manifest = json.loads(
        (request.indexes_dir / result.index_id / "index_manifest.json").read_bytes()
    )
    n_chunks = manifest["counts"]["n_chunks"]
    main = bodies[:n_chunks]
    assert len(main) == n_chunks and n_chunks > 0
    assert main[0].get("keep_alive") == "2m"
    assert main[-1].get("keep_alive") == 0
    assert isinstance(main[-1].get("keep_alive"), int)

    assert manifest["status"] == "completed"
    assert manifest["runtime"]["embed_calls"] == 1
    assert manifest["runtime"]["vectors_reused_from"] is None
    assert result.summary["embed_calls"] == 1


def test_ollama_build_no_torch_in_subprocess(tmp_path: Path) -> None:
    """The lease/embed path never initialises CUDA: no torch in a fresh interpreter."""
    out_root = tmp_path / "sub"
    driver = textwrap.dedent(
        """
        import dataclasses, json, os, sys
        import httpx, numpy as np
        sys.path.insert(0, "src/ai")
        from wsi_ai.knowledge.embedders import EMBEDDER_SPECS, OllamaEmbedder
        from wsi_ai.knowledge.index_build import BuildRequest, build_index
        from wsi_ai.knowledge.settings import KnowledgeSettings
        from wsi_ai.knowledge.testing.synthetic import prepare_synthetic_knowledge
        from fake_ollama import FakeOllama
        from pathlib import Path
        out_root = Path(sys.argv[1])
        environ = {**os.environ, "WSI_ALLOW_SYNTHETIC_CORPUS": "1"}
        prepped = prepare_synthetic_knowledge(out_root / "kb")
        dim = EMBEDDER_SPECS["ollama:bge-m3:567m"].dim
        unit = (np.full(dim, 1.0 / float(np.sqrt(dim)))).tolist()
        digest = EMBEDDER_SPECS["ollama:bge-m3:567m"].digest
        seen = []
        def responder(request):
            if request.url.path == "/api/tags":
                return httpx.Response(200, json={"models": [{"name": "bge-m3:567m", "model": "bge-m3:567m", "digest": digest}]})
            body = json.loads(request.content.decode("utf-8"))
            n = len(body.get("input", []))
            seen.append(body)
            return httpx.Response(200, json={"embeddings": [unit] * n, "prompt_eval_count": 7})
        embedder = OllamaEmbedder(EMBEDDER_SPECS["ollama:bge-m3:567m"], host="http://127.0.0.1:11434", timeout_s=30.0, options={"num_gpu": 0}, keep_alive="2m", batch_size=1, transport=httpx.MockTransport(responder))
        with FakeOllama(models=["qwen2.5:7b-instruct-q4_K_M"]) as fake:
            settings = KnowledgeSettings.from_env(environ)
            settings = dataclasses.replace(settings, knowledge_dir=prepped.knowledge_dir, knowledge_data_dir=prepped.knowledge_data_dir, indexes_dir=prepped.knowledge_dir.parent / "indexes", ollama_host=fake.url)
            result = build_index(BuildRequest(settings=settings, embedder=embedder, device="cpu", batch_size=1, raw_dirs=(prepped.raw_root,), normalized_dir=prepped.knowledge_data_dir / "normalized", indexes_dir=prepped.knowledge_dir.parent / "indexes", gpu_lease=True, environ=environ))
            assert result.status == "built"
            n_main = result.summary["n_chunks"]
            assert seen and len(seen) >= n_main
            assert seen[0].get("keep_alive") == "2m"
            assert seen[n_main - 1].get("keep_alive") == 0
        print("torch_absent:" + str("torch" not in sys.modules))
        print("idx:" + result.index_id)
        """
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = str(AI_ROOT) + os.pathsep + str(AI_ROOT / "tests")
    env["WSI_ALLOW_SYNTHETIC_CORPUS"] = "1"
    proc = subprocess.run(
        [sys.executable, "-c", driver, str(out_root)],
        capture_output=True,
        text=True,
        timeout=300,
        cwd=str(Path(__file__).resolve().parents[3]),
        env=env,
    )
    assert proc.returncode == 0, proc.stderr[-3000:]
    assert "torch_absent:True" in proc.stdout


def test_gpu_lease_off_requires_cpu(tmp_path: Path) -> None:
    """gpu_lease off with device gpu refuses before any write (exit 2)."""
    environ = _synthetic_environ()
    prepped, settings = _prepare_tree(tmp_path, environ)
    request = BuildRequest(
        settings=settings,
        embedder_key="fake:hash-v1",
        device="gpu",
        batch_size=1,
        raw_dirs=(prepped.raw_root,),
        normalized_dir=prepped.knowledge_data_dir / "normalized",
        indexes_dir=prepped.knowledge_dir.parent / "indexes",
        gpu_lease=False,
        environ=environ,
    )
    with pytest.raises(ConfigError) as exc_info:
        build_index(request)
    assert exc_info.value.reason == "gpu_lease_off_requires_cpu"
    assert exc_info.value.exit_code == 2
    assert list(request.indexes_dir.glob(".tmp-*")) == []
    assert list(request.indexes_dir.glob("idx_*")) == []
    assert list(request.indexes_dir.glob(".lock-*")) == []


def test_gpu_busy_exit_4(tmp_path: Path, monkeypatch, capsys) -> None:
    """A held GPU lock surfaces as stdout code gpu_busy, exit 4 (11-01 row Q3)."""
    from wsi_ai.runtime.paths import gpu_lock_path

    environ = _synthetic_environ()
    prepped, settings = _prepare_tree(tmp_path, environ)
    recorder = _Recorder(lambda request: httpx.Response(500, json={}))
    embedder = _mock_ollama_embedder(recorder)
    request = BuildRequest(
        settings=settings,
        embedder=embedder,
        device="cpu",
        batch_size=1,
        raw_dirs=(prepped.raw_root,),
        normalized_dir=prepped.knowledge_data_dir / "normalized",
        indexes_dir=prepped.knowledge_dir.parent / "indexes",
        gpu_lease=True,
        environ=environ,
    )
    monkeypatch.setattr(build_mod, "BUILD_LEASE_WAIT_S", 0.0)
    holder = GpuLease(gpu_lock_path(), holder_kind="cli", holder_id="blocker", purpose="blocker")
    holder.acquire()
    try:
        with pytest.raises(GpuBusyError) as exc_info:
            build_index(request)
    finally:
        holder.release()
    assert exc_info.value.error_code == "gpu_busy"
    assert exit_code_for(exc_info.value) == 4
    assert error_payload(exc_info.value)["code"] == "gpu_busy"

    holder.acquire()
    try:
        code = run_cli("index build", lambda: build_index(request))
    finally:
        holder.release()
    assert code == 4
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["ok"] is False
    assert payload["error"]["code"] == "gpu_busy"


def test_reembed_audit_uses_cpu_options(tmp_path: Path) -> None:
    """Recorded audit embed bodies carry options num_gpu 0, even for --device gpu."""
    environ = _synthetic_environ()
    prepped, settings = _prepare_tree(tmp_path, environ)
    recorder = _Recorder(lambda request: httpx.Response(500, json={}))
    embedder = OllamaEmbedder(
        EMBEDDER_SPECS[BGE_KEY],
        host=LOOPBACK_HOST,
        timeout_s=30.0,
        options=None,
        keep_alive="2m",
        batch_size=1,
        transport=httpx.MockTransport(recorder),
    )

    def responder(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {"name": "bge-m3:567m", "model": "bge-m3:567m", "digest": BGE_DIGEST}
                    ]
                },
            )
        body = json.loads(request.content.decode("utf-8"))
        n = len(body.get("input", []))
        return httpx.Response(
            200, json={"embeddings": [UNIT_VEC] * n, "prompt_eval_count": 7}
        )

    recorder._handler = responder
    request = BuildRequest(
        settings=settings,
        embedder=embedder,
        device="gpu",
        batch_size=1,
        raw_dirs=(prepped.raw_root,),
        normalized_dir=prepped.knowledge_data_dir / "normalized",
        indexes_dir=prepped.knowledge_dir.parent / "indexes",
        gpu_lease=True,
        environ=environ,
    )
    result = build_index(request)
    assert result.status == "built"
    manifest = json.loads(
        (request.indexes_dir / result.index_id / "index_manifest.json").read_bytes()
    )
    n_chunks = manifest["counts"]["n_chunks"]
    bodies = _bodies(recorder)
    assert len(bodies) > n_chunks, "expected main embeds plus the re-embed sample"
    main, audit = bodies[:n_chunks], bodies[n_chunks:]
    assert all("options" not in body for body in main)
    assert audit, "expected at least one audit re-embed"
    assert all(body.get("options") == {"num_gpu": 0} for body in audit)
    assert manifest["audits"]["reembed"]["passed"] is True
    assert manifest["audits"]["reembed"].get("skipped_reason") is None
