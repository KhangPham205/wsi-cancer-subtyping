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


# ------------------------------------------------------------------ Task 2: reuse (TDD RED)


class _CountingFakeEmbedder:
    """Placeholder to satisfy the type checker; real counting class defined below."""

    pass


from wsi_ai.knowledge.embedders import FakeHashEmbedder  # noqa: E402


class _CountingEmbedder(FakeHashEmbedder):
    def __init__(self, spec, environ) -> None:
        super().__init__(spec, environ)
        self.calls = 0

    def embed_documents(self, texts, *, final_keep_alive=None):
        self.calls += 1
        return super().embed_documents(texts, final_keep_alive=final_keep_alive)


def _fake_request_for(built, *, environ, embedder=None) -> BuildRequest:
    from wsi_ai.knowledge.embedders import EMBEDDER_SPECS, FakeHashEmbedder

    settings = KnowledgeSettings.from_env(environ)
    settings = dataclasses.replace(
        settings,
        knowledge_dir=built.knowledge_dir,
        knowledge_data_dir=built.knowledge_data_dir,
        indexes_dir=built.indexes_dir,
    )
    if embedder is None:
        embedder = FakeHashEmbedder(EMBEDDER_SPECS["fake:hash-v1"], environ)
    return BuildRequest(
        settings=settings,
        embedder=embedder,
        device="cpu",
        batch_size=1,
        raw_dirs=(built.knowledge_data_dir / "raw",),
        normalized_dir=built.knowledge_data_dir / "normalized",
        indexes_dir=built.indexes_dir,
        gpu_lease=False,
        environ=environ,
    )


def _set_first_edge_qualifier(kg_path: Path, text: str) -> None:
    import yaml

    data = yaml.safe_load(kg_path.read_text(encoding="utf-8"))
    assert isinstance(data, dict) and isinstance(data.get("edges"), list)
    target = next(e for e in data["edges"] if e.get("status") == "active")
    target["qualifier"] = {"en": text}
    with open(kg_path, "w", encoding="utf-8") as handle:
        yaml.safe_dump(data, handle, sort_keys=False, allow_unicode=True)


def _edit_first_citation(sources_path: Path, suffix: str) -> None:
    import yaml

    data = yaml.safe_load(sources_path.read_text(encoding="utf-8"))
    assert isinstance(data, dict) and isinstance(data.get("sources"), list)
    first = data["sources"][0]
    assert isinstance(first.get("attribution"), dict)
    first["attribution"]["citation"] = str(first["attribution"].get("citation", "")) + suffix
    with open(sources_path, "w", encoding="utf-8") as handle:
        yaml.safe_dump(data, handle, sort_keys=False, allow_unicode=True)


def _manifest_of(indexes_dir: Path, index_id: str) -> dict:
    return json.loads((indexes_dir / index_id / "index_manifest.json").read_bytes())


def test_kg_only_change_reuses_vectors_zero_embed_calls(tmp_path: Path) -> None:
    """SC-3: one KG qualifier change gives a new idx_, same vec_, 0 embed calls."""
    from wsi_ai.knowledge.testing.synthetic import build_synthetic_index

    built = build_synthetic_index(tmp_path / "kb")
    first = built.build
    assert first.status == "built"
    kg_path = built.knowledge_dir / "kg" / "synthetic_kb.kg.yaml"
    _set_first_edge_qualifier(kg_path, "typically observed in synthetic cases")
    environ = _synthetic_environ()
    counting = _CountingEmbedder(EMBEDDER_SPECS["fake:hash-v1"], environ)
    second = build_index(_fake_request_for(built, environ=environ, embedder=counting))
    assert second.status == "built"
    assert second.index_id != first.index_id
    assert second.vectors_id == first.vectors_id
    assert counting.calls == 0
    assert second.summary["embed_calls"] == 0
    assert second.summary["vectors_reused_from"] == first.index_id
    manifest = _manifest_of(built.indexes_dir, second.index_id)
    assert manifest["runtime"]["vectors_reused_from"] == first.index_id
    assert manifest["runtime"]["embed_calls"] == 0
    assert manifest["vectors_id"] == first.vectors_id
    first_vec = (built.indexes_dir / first.index_id / "vectors.npy").read_bytes()
    second_vec = (built.indexes_dir / second.index_id / "vectors.npy").read_bytes()
    assert first_vec == second_vec
    # An unchanged rebuild now no-ops with the same (second) idx_.
    counting2 = _CountingEmbedder(EMBEDDER_SPECS["fake:hash-v1"], environ)
    third = build_index(_fake_request_for(built, environ=environ, embedder=counting2))
    assert third.status == "already_built"
    assert third.index_id == second.index_id
    assert counting2.calls == 0


def test_metadata_change_reuses_vectors(tmp_path: Path) -> None:
    """A citation-only registry edit reuses vectors (synthetic has no credit_line)."""
    from wsi_ai.knowledge.testing.synthetic import build_synthetic_index

    built = build_synthetic_index(tmp_path / "kb")
    first = built.build
    _edit_first_citation(built.knowledge_dir / "sources.yaml", " (reused-vectors probe)")
    environ = _synthetic_environ()
    counting = _CountingEmbedder(EMBEDDER_SPECS["fake:hash-v1"], environ)
    second = build_index(_fake_request_for(built, environ=environ, embedder=counting))
    assert second.status == "built"
    assert second.index_id != first.index_id
    assert second.vectors_id == first.vectors_id
    assert counting.calls == 0
    assert second.summary["vectors_reused_from"] == first.index_id
    assert second.summary["embed_calls"] == 0


@pytest.mark.parametrize("tamper", ["vectors_sha", "chunk_list_sha"])
def test_reused_vectors_verified_first(tmp_path: Path, tamper: str) -> None:
    """A corrupt reuse candidate is not reused: fresh embed, and the build says why."""
    from wsi_ai.knowledge.testing.synthetic import build_synthetic_index

    built = build_synthetic_index(tmp_path / "kb")
    first = built.build
    kg_path = built.knowledge_dir / "kg" / "synthetic_kb.kg.yaml"
    _set_first_edge_qualifier(kg_path, "reuse-verification probe qualifier")
    candidate_dir = built.indexes_dir / first.index_id
    if tamper == "vectors_sha":
        target = candidate_dir / "vectors.npy"
        with open(target, "r+b") as handle:
            handle.seek(0, 2)
            handle.write(b"\x00")
    else:
        manifest_path = candidate_dir / "index_manifest.json"
        manifest = json.loads(manifest_path.read_bytes())
        manifest["chunk_id_list_sha256"] = "0" * 64
        manifest_path.write_bytes(
            (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
        )
    environ = _synthetic_environ()
    counting = _CountingEmbedder(EMBEDDER_SPECS["fake:hash-v1"], environ)
    second = build_index(_fake_request_for(built, environ=environ, embedder=counting))
    assert second.status == "built"
    assert second.vectors_id == first.vectors_id
    assert second.index_id != first.index_id
    assert counting.calls >= 1
    assert second.summary["embed_calls"] == 1
    assert second.summary["vectors_reused_from"] is None
    reason = str(second.summary.get("reuse_skipped_reason") or "")
    assert ("vectors_sha" in reason or "chunk_id_list" in reason), reason


def test_reembed_copied_with_skipped_reason(tmp_path: Path) -> None:
    """Reused vectors copy the source re-embed result with the skipped reason."""
    from wsi_ai.knowledge.testing.synthetic import build_synthetic_index

    built = build_synthetic_index(tmp_path / "kb")
    first = built.build
    _set_first_edge_qualifier(kg_path := built.knowledge_dir / "kg" / "synthetic_kb.kg.yaml", "reembed-copy probe")
    environ = _synthetic_environ()
    second = build_index(_fake_request_for(built, environ=environ))
    assert second.summary["vectors_reused_from"] == first.index_id
    first_manifest = _manifest_of(built.indexes_dir, first.index_id)
    second_manifest = _manifest_of(built.indexes_dir, second.index_id)
    first_reembed = first_manifest["audits"]["reembed"]
    second_reembed = second_manifest["audits"]["reembed"]
    assert second_reembed.get("skipped_reason") == f"vectors_reused_from:{first.index_id}"
    for key in ("n", "min_cosine", "passed", "sampled_chunk_ids", "mismatches"):
        assert second_reembed.get(key) == first_reembed.get(key), key


def test_reembed_flag_forces_audit(tmp_path: Path) -> None:
    """--reembed on a reuse build re-runs the audit instead of copying."""
    from wsi_ai.knowledge.testing.synthetic import build_synthetic_index

    built = build_synthetic_index(tmp_path / "kb")
    first = built.build
    _set_first_edge_qualifier(built.knowledge_dir / "kg" / "synthetic_kb.kg.yaml", "reembed-forced probe")
    environ = _synthetic_environ()
    base = _fake_request_for(built, environ=environ)
    forced = dataclasses.replace(base, reembed=True)
    second = build_index(forced)
    assert second.summary["vectors_reused_from"] == first.index_id
    assert second.summary["embed_calls"] == 0
    manifest = _manifest_of(built.indexes_dir, second.index_id)
    reembed = manifest["audits"]["reembed"]
    assert reembed.get("skipped_reason") is None
    assert reembed["n"] > 0
    assert reembed["passed"] is True


def test_reuse_takes_no_lease_with_ollama(tmp_path: Path) -> None:
    """A KG-only reuse with an Ollama embedder succeeds while the GPU is held."""
    from wsi_ai.runtime.paths import gpu_lock_path
    from wsi_ai.knowledge.testing.synthetic import prepare_synthetic_knowledge

    environ = _synthetic_environ()
    prepped, settings = _prepare_tree(tmp_path, environ)

    def _ollama_request(settings, *, recorder_holder: dict):
        recorder = _Recorder(lambda request: httpx.Response(500, json={}))

        def responder(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/api/tags":
                return httpx.Response(
                    200,
                    json={"models": [{"name": "bge-m3:567m", "model": "bge-m3:567m", "digest": BGE_DIGEST}]},
                )
            body = json.loads(request.content.decode("utf-8"))
            return httpx.Response(
                200, json={"embeddings": [UNIT_VEC] * len(body.get("input", [])), "prompt_eval_count": 7}
            )

        recorder._handler = responder
        recorder_holder["recorder"] = recorder
        embedder = OllamaEmbedder(
            EMBEDDER_SPECS[BGE_KEY],
            host=LOOPBACK_HOST,
            timeout_s=30.0,
            options={"num_gpu": 0},
            keep_alive="2m",
            batch_size=1,
            transport=httpx.MockTransport(recorder),
        )
        return BuildRequest(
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

    holder_box: dict = {}
    first_result = build_index(_ollama_request(settings, recorder_holder=holder_box))
    assert first_result.status == "built"
    _set_first_edge_qualifier(prepped.knowledge_dir / "kg" / "synthetic_kb.kg.yaml", "no-lease reuse probe")
    blocker = GpuLease(gpu_lock_path(), holder_kind="cli", holder_id="blocker", purpose="blocker")
    blocker.acquire()
    try:
        second_result = build_index(_ollama_request(settings, recorder_holder=holder_box))
    finally:
        blocker.release()
    assert second_result.status == "built"
    assert second_result.vectors_id == first_result.vectors_id
    assert second_result.index_id != first_result.index_id
    assert second_result.summary["vectors_reused_from"] == first_result.index_id
    assert second_result.summary["embed_calls"] == 0


# ------------------------------------------------------------------ Task 3: crash, kill, offline (TDD RED)

import signal as _signal

POSIX_ONLY = pytest.mark.skipif(
    sys.platform == "win32", reason="POSIX SIGKILL / flock (Pattern 7)"
)

_CRASH_STAGES = ("files_written", "staged_verified", "audits_passed", "completed_written")


def _crash_driver(stage: str, out_root: str) -> str:
    return textwrap.dedent(
        f"""
        import os, signal, sys
        sys.path.insert(0, "src/ai")
        os.environ["WSI_ALLOW_SYNTHETIC_CORPUS"] = "1"
        import wsi_ai.knowledge.index_build as m
        from wsi_ai.knowledge.testing.synthetic import build_synthetic_index
        _stage = {stage!r}
        def _hook(s):
            if s == _stage:
                os.kill(os.getpid(), signal.SIGKILL)
        m._publish_checkpoint = _hook
        build_synthetic_index({out_root!r})
        """
    )


def _request_at_root(out_root: Path, environ: dict) -> BuildRequest:
    knowledge_dir = out_root / "knowledge"
    knowledge_data_dir = out_root / "knowledge_data"
    settings = KnowledgeSettings.from_env(environ)
    settings = dataclasses.replace(
        settings,
        knowledge_dir=knowledge_dir,
        knowledge_data_dir=knowledge_data_dir,
        indexes_dir=knowledge_dir.parent / "indexes",
    )
    from wsi_ai.knowledge.embedders import EMBEDDER_SPECS, FakeHashEmbedder

    return BuildRequest(
        settings=settings,
        embedder=FakeHashEmbedder(EMBEDDER_SPECS["fake:hash-v1"], environ),
        device="cpu",
        batch_size=1,
        raw_dirs=(knowledge_data_dir / "raw",),
        normalized_dir=knowledge_data_dir / "normalized",
        indexes_dir=knowledge_dir.parent / "indexes",
        gpu_lease=False,
        environ=environ,
    )


@POSIX_ONLY
@pytest.mark.parametrize("stage", _CRASH_STAGES)
def test_crash_before_publish_never_exposes_completed_index(tmp_path: Path, stage: str) -> None:
    """SIGKILL at any publish stage leaves only .tmp-*/.lock-*; rebuild gives same idx_."""
    from wsi_ai.knowledge.index_build import plan_build
    from wsi_ai.knowledge.index_files import list_indexes, read_active_index
    from wsi_ai.knowledge.index_store import open_verified_index, verify_index
    from wsi_ai.knowledge.errors import IndexUnavailableError

    out_root = tmp_path / "crash"
    env = dict(os.environ)
    env["WSI_ALLOW_SYNTHETIC_CORPUS"] = "1"
    env["WSI_JOBS_DIR"] = str(tmp_path / "jobs")
    env["PYTHONPATH"] = str(AI_ROOT)
    repo = Path(__file__).resolve().parents[3]
    child = subprocess.run(
        [sys.executable, "-c", _crash_driver(stage, str(out_root))],
        capture_output=True,
        text=True,
        timeout=300,
        cwd=str(repo),
        env=env,
    )
    assert child.returncode == -_signal.SIGKILL, (child.returncode, child.stderr[-2000:])
    indexes_dir = out_root / "indexes"
    knowledge_dir = out_root / "knowledge"
    names = sorted(p.name for p in indexes_dir.iterdir())
    assert names, "expected leftover staging entries"
    assert all(n.startswith(".tmp-idx_") or n.startswith(".lock-idx_") for n in names), names
    assert [n for n in names if n.startswith(".tmp-idx_")]
    assert list_indexes(indexes_dir) == []
    tmp_dirs = sorted(indexes_dir.glob(".tmp-idx_*"))
    assert len(tmp_dirs) == 1
    expected_idx = tmp_dirs[0].name.split("-")[1]
    assert expected_idx.startswith("idx_")
    with pytest.raises(IndexUnavailableError) as exc_info:
        open_verified_index(indexes_dir, expected_idx, knowledge_dir=knowledge_dir, environ=env)
    assert exc_info.value.reason == "index_missing"
    staged_report = verify_index(tmp_dirs[0], environ=env)
    assert staged_report.ok is False
    assert staged_report.errors and staged_report.errors[0].check == 1
    assert staged_report.errors[0].reason == "index_missing"
    if stage == "completed_written":
        staged_manifest = json.loads((tmp_dirs[0] / "index_manifest.json").read_bytes())
        assert staged_manifest["status"] == "completed"
    assert read_active_index(indexes_dir) is None
    assert not (indexes_dir / "active.json").exists()
    # A rebuild publishes the same idx_.
    rebuilt = build_index(_request_at_root(out_root, env))
    assert rebuilt.status == "built"
    assert rebuilt.index_id == expected_idx
    assert (indexes_dir / expected_idx / "index_manifest.json").is_file()


@POSIX_ONLY
def test_kill_mid_embed_leaves_only_tmp(tmp_path: Path) -> None:
    """SIGKILL during embedding leaves only .tmp-*/.lock-*, the flock free, rebuild ok."""
    import time as _time

    from wsi_ai.runtime.filelock import FileLock

    out_root = tmp_path / "kill"
    env = dict(os.environ)
    env["WSI_ALLOW_SYNTHETIC_CORPUS"] = "1"
    env["WSI_JOBS_DIR"] = str(tmp_path / "jobs")
    env["PYTHONPATH"] = str(AI_ROOT)
    repo = Path(__file__).resolve().parents[3]
    driver = textwrap.dedent(
        f"""
        import sys, time
        sys.path.insert(0, "src/ai")
        import os
        os.environ["WSI_ALLOW_SYNTHETIC_CORPUS"] = "1"
        from wsi_ai.knowledge.embedders import FakeHashEmbedder
        _orig = FakeHashEmbedder.embed_documents
        def _slow(self, texts, **kw):
            time.sleep(15)
            return _orig(self, texts, **kw)
        FakeHashEmbedder.embed_documents = _slow
        from wsi_ai.knowledge.testing.synthetic import build_synthetic_index
        print("starting", flush=True)
        build_synthetic_index({str(out_root)!r})
        """
    )
    child = subprocess.Popen(
        [sys.executable, "-c", driver],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=str(repo),
        env=env,
    )
    try:
        assert child.stdout.readline().strip() == "starting"
        indexes_dir = out_root / "indexes"
        deadline = _time.monotonic() + 120.0
        tmp_dirs: list[Path] = []
        while _time.monotonic() < deadline:
            if indexes_dir.is_dir():
                tmp_dirs = sorted(indexes_dir.glob(".tmp-idx_*"))
                if tmp_dirs:
                    break
            if child.poll() is not None:
                break
            _time.sleep(0.05)
        assert tmp_dirs, "the child never created a .tmp-idx_* dir"
        assert child.poll() is None, "the child finished before the kill"
        child.send_signal(_signal.SIGKILL)
        child.wait(timeout=60)
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()
    assert child.returncode == -_signal.SIGKILL
    names = sorted(p.name for p in indexes_dir.iterdir())
    assert names
    assert all(n.startswith(".tmp-idx_") or n.startswith(".lock-idx_") for n in names), names
    from wsi_ai.knowledge.index_files import list_indexes

    assert list_indexes(indexes_dir) == []
    # The kernel released the flock: the per-index lock re-acquires.
    tmp_idx = tmp_dirs[0].name.split("-")[1]
    probe = FileLock(indexes_dir / f".lock-{tmp_idx}")
    probe.acquire(timeout_s=5.0, poll_s=0.05)
    try:
        assert probe.held
    finally:
        probe.release()
    rebuilt = build_index(_request_at_root(out_root, env))
    assert rebuilt.status == "built"
    assert rebuilt.index_id == tmp_idx


def test_offline_clean_clone_rebuild_readonly_raw(tmp_path: Path, monkeypatch) -> None:
    """R-51/XR-13: read-only clone+raw rebuild gives the reference idx_, writes only temp."""
    import shutil
    import socket as _socket

    from wsi_ai.knowledge.index_files import list_indexes, read_active_index
    from wsi_ai.knowledge.testing.synthetic import build_synthetic_index

    ref = build_synthetic_index(tmp_path / "ref")
    ref_idx = ref.build.index_id
    clone_knowledge = tmp_path / "clone" / "knowledge"
    shutil.copytree(ref.knowledge_dir, clone_knowledge)
    ro_raw = tmp_path / "ro_raw"
    shutil.copytree(ref.knowledge_data_dir / "raw", ro_raw)

    def _snapshot(root: Path) -> dict[str, tuple[int, int, int]]:
        out: dict[str, tuple[int, int, int]] = {}
        for path in sorted(root.rglob("*")):
            if path.is_file() or path.is_symlink():
                stat = path.lstat()
                out[str(path.relative_to(root))] = (stat.st_size, stat.st_mtime_ns, stat.st_mode)
        return out

    before_raw = _snapshot(ro_raw)
    before_clone = _snapshot(clone_knowledge)

    def _readonly(root: Path) -> None:
        for path in sorted(root.rglob("*")):
            if path.is_symlink():
                continue
            if path.is_dir():
                path.chmod(0o555)
            else:
                path.chmod(0o444)

    _readonly(ro_raw)
    _readonly(clone_knowledge)
    # Baselines are taken after the chmod: modes differ by design, while
    # sizes and mtimes must be untouched by the rebuild.
    before_raw = _snapshot(ro_raw)
    before_clone = _snapshot(clone_knowledge)

    attempts: list[tuple[str, int]] = []
    real_connect = _socket.socket.connect

    def _guarded_connect(self, address, *args, **kwargs):
        host = address[0] if isinstance(address, tuple) else str(address)
        if isinstance(address, tuple) and len(address) >= 2:
            try:
                port = int(address[1])
            except (TypeError, ValueError):
                port = 0
            attempts.append((str(host), port))
            if str(host) not in ("127.0.0.1", "::1", "localhost"):
                raise AssertionError(f"non-loopback connect during offline rebuild: {host}")
        return real_connect(self, address, *args, **kwargs)

    monkeypatch.setattr(_socket.socket, "connect", _guarded_connect)

    work = tmp_path / "work"
    settings = KnowledgeSettings.from_env(_synthetic_environ())
    settings = dataclasses.replace(
        settings,
        knowledge_dir=clone_knowledge,
        knowledge_data_dir=work / "kd",
        indexes_dir=work / "indexes",
    )
    from wsi_ai.knowledge.embedders import EMBEDDER_SPECS, FakeHashEmbedder

    environ = _synthetic_environ()
    result = build_index(
        BuildRequest(
            settings=settings,
            embedder=FakeHashEmbedder(EMBEDDER_SPECS["fake:hash-v1"], environ),
            device="cpu",
            batch_size=1,
            raw_dirs=(ro_raw,),
            normalized_dir=work / "normalized",
            indexes_dir=work / "indexes",
            gpu_lease=False,
            environ=environ,
        )
    )
    assert result.status == "built"
    assert result.index_id == ref_idx
    assert result.vectors_id == ref.build.vectors_id
    assert not (work / "indexes" / "active.json").exists()
    assert read_active_index(work / "indexes") is None
    assert _snapshot(ro_raw) == before_raw
    assert _snapshot(clone_knowledge) == before_clone
    assert all(host in ("127.0.0.1", "::1", "localhost") for host, _ in attempts)
    # Nothing written outside the two temp dirs.
    assert (work / "indexes" / ref_idx / "index_manifest.json").is_file()
    assert (work / "normalized").is_dir()
    assert list_indexes(work / "indexes")[0].index_id == ref_idx
    # active.json appears only after an explicit activation write.
    active_payload = {
        "schema_version": "rag-active/1.0",
        "index_id": ref_idx,
        "activated_at": "2026-01-01T00:00:00Z",
        "activated_by": "offline-probe",
        "note": None,
        "previous_index_id": None,
    }
    (work / "indexes" / "active.json").write_bytes(
        (json.dumps(active_payload, sort_keys=True) + "\n").encode("utf-8")
    )
    assert read_active_index(work / "indexes") == ref_idx


def test_build_never_imports_fetch(tmp_path: Path) -> None:
    """The builder itself never imports wsi_ai.knowledge.fetch (R-51).

    The synthetic helper imports ``fetch.pin_file`` by design (AST boundary);
    the driver drops it from ``sys.modules`` after materialising the tree, so
    a re-import would prove ``index_build`` depends on it.
    """
    out_root = tmp_path / "fetchprobe"
    driver = textwrap.dedent(
        """
        import dataclasses, os, sys
        sys.path.insert(0, "src/ai")
        os.environ["WSI_ALLOW_SYNTHETIC_CORPUS"] = "1"
        from wsi_ai.knowledge.testing.synthetic import prepare_synthetic_knowledge
        from pathlib import Path
        prepped = prepare_synthetic_knowledge(Path(sys.argv[1]))
        for name in [m for m in sys.modules if m == "wsi_ai.knowledge.fetch" or m.startswith("wsi_ai.knowledge.fetch.")]:
            del sys.modules[name]
        from wsi_ai.knowledge.embedders import EMBEDDER_SPECS, FakeHashEmbedder
        from wsi_ai.knowledge.index_build import BuildRequest, build_index
        from wsi_ai.knowledge.settings import KnowledgeSettings
        environ = {**os.environ, "WSI_ALLOW_SYNTHETIC_CORPUS": "1"}
        settings = KnowledgeSettings.from_env(environ)
        settings = dataclasses.replace(settings, knowledge_dir=prepped.knowledge_dir, knowledge_data_dir=prepped.knowledge_data_dir, indexes_dir=prepped.knowledge_dir.parent / "indexes")
        result = build_index(BuildRequest(settings=settings, embedder=FakeHashEmbedder(EMBEDDER_SPECS["fake:hash-v1"], environ), device="cpu", batch_size=1, raw_dirs=(prepped.raw_root,), normalized_dir=prepped.knowledge_data_dir / "normalized", indexes_dir=prepped.knowledge_dir.parent / "indexes", gpu_lease=False, environ=environ))
        assert result.status == "built"
        print("fetch_absent:" + str("wsi_ai.knowledge.fetch" not in sys.modules))
        """
    )
    env = dict(os.environ)
    env["WSI_ALLOW_SYNTHETIC_CORPUS"] = "1"
    env["WSI_JOBS_DIR"] = str(tmp_path / "jobs")
    env["PYTHONPATH"] = str(AI_ROOT)
    proc = subprocess.run(
        [sys.executable, "-c", driver, str(out_root)],
        capture_output=True,
        text=True,
        timeout=300,
        cwd=str(Path(__file__).resolve().parents[3]),
        env=env,
    )
    assert proc.returncode == 0, proc.stderr[-3000:]
    assert "fetch_absent:True" in proc.stdout
