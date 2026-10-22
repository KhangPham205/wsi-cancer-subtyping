"""Offline logic tests for SPK-02 (``spike_embedder_runtime`` and ``spike_qdrant_memory``).

No Ollama server is contacted (an ``httpx.MockTransport`` stands in) and the
qdrant round trip runs only when ``qdrant_client`` is installed. The live
measurements are operator-run (D-20), never pytest.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import uuid

import httpx
import numpy as np
import ollamalib
import pytest
import spike_embedder_runtime as e
import spike_llm_runtime as llm
import spike_qdrant_memory as q
import spikelib

GIB = 1024**3
BGE_DIGEST = "790764642607" + "a" * 52
QWEN_DIGEST = llm.PINNED_DIGEST
QWEN = llm.PINNED_MODEL


# --------------------------------------------------------------------------- pure embedder logic
def test_embed_body_has_truncate_false_and_cpu_options():
    body = e.build_embed_body("m", ["a", "b"], keep_alive="5m")
    assert body == {"model": "m", "input": ["a", "b"], "truncate": False, "keep_alive": "5m", "options": {"num_gpu": 0}}
    default_placement = e.build_embed_body("m", ["a"], keep_alive="5m", num_gpu=None)
    assert "options" not in default_placement and default_placement["truncate"] is False


def test_embed_request_sends_the_same_body_as_build_embed_body():
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"embeddings": [[0.0]]})

    client = ollamalib.OllamaClient(transport=httpx.MockTransport(handler))
    e.embed_call(client, "m", ["a"], keep_alive="0")
    e.embed_call(client, "m", ["a"], keep_alive="5m", num_gpu=None)
    assert seen[0] == e.build_embed_body("m", ["a"], keep_alive="0")
    assert seen[1] == e.build_embed_body("m", ["a"], keep_alive="5m", num_gpu=None)


def _ps(*entries):
    return {"models": [{"name": n, "model": n, "size": 100, "size_vram": v} for n, v in entries]}


def test_ps_parser_detects_eviction():
    before = ollamalib.parse_ps(_ps((QWEN, 80)))
    after_gone = ollamalib.parse_ps(_ps(("bge-m3:567m", 0)))
    out = e.detect_eviction(before, after_gone, QWEN)
    assert out == {"qwen_evicted": True, "qwen_size_vram_before": 80, "qwen_size_vram_after": None}
    after_kept = ollamalib.parse_ps(_ps((QWEN, 70), ("bge-m3:567m", 0)))
    kept = e.detect_eviction(before, after_kept, QWEN)
    assert kept["qwen_evicted"] is False and kept["qwen_size_vram_after"] == 70
    unknown = e.detect_eviction([], after_kept, QWEN)
    assert unknown["qwen_evicted"] is None


def test_num_gpu0_honoured_requires_zero_vram():
    assert e.num_gpu0_honoured(ollamalib.parse_ps(_ps(("bge-m3:567m", 0))), "bge-m3:567m") is True
    assert e.num_gpu0_honoured(ollamalib.parse_ps(_ps(("bge-m3:567m", 1))), "bge-m3:567m") is False
    assert e.num_gpu0_honoured(ollamalib.parse_ps(_ps((QWEN, 5))), "bge-m3:567m") is None


def test_cosine_target_is_inclusive():
    assert e.meets_cosine_target({"min": 0.999}) is True
    assert e.meets_cosine_target({"min": 0.99899}) is False
    assert e.meets_cosine_target({"min": 0.9999}, min_cos=0.99999) is False


def test_error_head_sanitized():
    assert e.safe_error_head("cannot load /home/someone/models/x") == "redacted: PATH_LIKE"
    assert e.safe_error_head("input is too long") == "input is too long"
    assert len(e.safe_error_head("y" * 900)) == 200


def test_embedder_decision_rules():
    ok = dict(dim=1024, batched_ok=True, gpu_ok=True, co_residency_measured=True)
    assert e.decide_embedder(**ok)["verdict"] == "go"
    assert e.decide_embedder(**{**ok, "dim": 768})["verdict"] == "blocked"
    low = e.decide_embedder(**{**ok, "gpu_ok": False})
    assert low["verdict"] == "go" and any("cosine" in r for r in low["reasons"])
    unmeasured = e.decide_embedder(**{**ok, "co_residency_measured": False})
    assert unmeasured["verdict"] == "blocked" and unmeasured["reasons"] == ["co_residency_not_measured"]
    assert e.decide_embedder(**ok)["adr"] == "ADR-30"


def test_embed_texts_fixture_is_synthetic_and_sized():
    fixture = e.load_fixture()
    assert fixture["synthetic"] is True and fixture["content"] == llm.CONTENT_NOTE
    assert len(fixture["queries"]) == 20 and len(fixture["passages"]) == 16
    assert all(len(text) / 4 <= 64 for text in fixture["queries"])
    assert all(1000 <= len(text) <= 1700 for text in fixture["passages"])  # about 320 tokens each
    assert len(set(fixture["passages"])) == 16


# --------------------------------------------------------------------------- fake server
def _unit(text: str, dim: int = 1024) -> list[float]:
    seed = int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "big")
    vec = np.random.default_rng(seed).standard_normal(dim)
    return (vec / np.linalg.norm(vec)).astype(np.float32).tolist()


class EmbedFake:
    def __init__(self, *, models=None, gpu_ignored=False, dim=1024):
        self.models = models if models is not None else {e.MODEL: f"sha256:{BGE_DIGEST}", QWEN: f"sha256:{QWEN_DIGEST}"}
        self.gpu_ignored = gpu_ignored
        self.dim = dim
        self.loaded: dict[str, int] = {}
        self.paths: list[str] = []
        self.embed_bodies: list[dict] = []

    def transport(self):
        return httpx.MockTransport(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.paths.append(path)
        body = json.loads(request.content) if request.content else {}
        if path == "/api/version":
            return httpx.Response(200, json={"version": "0.32.4"})
        if path == "/api/tags":
            return httpx.Response(
                200, json={"models": [{"name": t, "model": t, "digest": d, "size": 1} for t, d in self.models.items()]}
            )
        if path == "/api/ps":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {"name": n, "model": n, "size": 1_000_000_000, "size_vram": v, "digest": "sha256:" + "1" * 64}
                        for n, v in self.loaded.items()
                    ]
                },
            )
        if path == "/api/generate":
            if body.get("keep_alive") == 0:
                self.loaded.pop(body["model"], None)
            return httpx.Response(200, json={"done": True, "done_reason": "unload"})
        if path == "/api/chat":
            self.loaded[body["model"]] = 3_000_000_000
            lines = [
                json.dumps({"message": {"role": "assistant", "content": "ok"}, "done": False}),
                json.dumps({"done": True, "load_duration": 1, "prompt_eval_count": 4, "prompt_eval_duration": 1, "eval_count": 1, "eval_duration": 1}),
            ]
            return httpx.Response(200, content=("\n".join(lines) + "\n").encode())
        if path == "/api/embed":
            self.embed_bodies.append(body)
            inputs = body["input"] if isinstance(body["input"], list) else [body["input"]]
            if not body.get("truncate", True) and sum(len(t) for t in inputs) > 40_000:
                return httpx.Response(400, json={"error": "input exceeds context; see /home/runner/model.gguf"})
            was_loaded = body["model"] in self.loaded
            cpu_only = (body.get("options") or {}).get("num_gpu") == 0 and not self.gpu_ignored
            self.loaded[body["model"]] = 0 if cpu_only else 1_200_000_000
            payload = {
                "model": body["model"],
                "embeddings": [_unit(t, self.dim) for t in inputs],
                "load_duration": 0 if was_loaded else 1_500_000_000,
                "total_duration": 2_000_000,
                "prompt_eval_count": 5,
            }
            if body.get("keep_alive") in ("0", 0):
                self.loaded.pop(body["model"], None)
            return httpx.Response(200, json=payload)
        return httpx.Response(404, json={"error": "not served by the fake"})


class FakeSampler:
    swap = 0

    def __init__(self):
        self.mem_available_min_bytes = 6 * GIB
        self.gpu_used_mib_peak = 3200
        self.pswpout_delta = type(self).swap
        self.ollama_rss_peak = {"vm": 5 * GIB, "anon": 2 * GIB, "file": 3 * GIB}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _probes(*, gpu=300, mem=8 * GIB, swap=0):
    FakeSampler.swap = swap
    return llm.Probes(
        gpu_used_mib=lambda: gpu,
        meminfo=lambda: {"MemAvailable": mem, "SwapTotal": 8 * GIB, "SwapFree": 8 * GIB},
        systemctl_environment=lambda: None,
        journal_since=lambda since: None,
        sampler=FakeSampler,
        sleep=lambda seconds: None,
    )


def _args(out, **over):
    values = dict(
        model=e.MODEL,
        expect_digest_prefix=e.DIGEST_PREFIX,
        llm_model=QWEN,
        ollama_url="http://127.0.0.1:11434",
        out=out,
    )
    values.update(over)
    return argparse.Namespace(**values)


def _run(fake, out, tmp_path, **over):
    return e.run(
        ollamalib.OllamaClient(transport=fake.transport()),
        _args(out, **over),
        allowed_root=tmp_path,
        probes=_probes(),
    )


def test_embedder_offline_pipeline_layout(tmp_path):
    fake = EmbedFake()
    out = tmp_path / "embedder_runtime.json"
    _run(fake, out, tmp_path)

    env = json.loads(out.read_text(encoding="utf-8"))
    assert env["schema"] == "spike-result/1.0" and env["spike_id"] == "SPK-02"
    assert env["honesty_level"] == "REAL-VERIFIED"
    assert env["decision"]["adr"] == "ADR-30" and env["decision"]["verdict"] == "go"
    r = env["results"]
    assert r["dim"] == 1024
    assert len(r["cold_cpu"]["runs"]) == 3 and r["cold_cpu"]["runs"][0]["load_ms"] == pytest.approx(1500.0)
    assert r["warm_cpu"]["n"] == 20 and r["warm_cpu"]["p50_ms"] <= r["warm_cpu"]["p95_ms"]
    assert r["batch"]["n_texts"] == 16 and r["batch"]["per_item_ms"] == pytest.approx(r["batch"]["batch_ms"] / 16)
    for name in ("batched_vs_single", "cpu_vs_gpu"):
        stats = r["cosine"][name]
        assert stats["n"] == 16 and stats["min"] == pytest.approx(1.0, abs=1e-6) and stats["meets_min_0999"] is True
    assert r["l2_norm"]["min"] == pytest.approx(1.0, abs=1e-5)
    co = r["co_residency"]
    assert co["num_gpu0_honoured"] is True and co["qwen_evicted"] is False
    assert co["qwen_size_vram_before"] == 3_000_000_000 and "mem_available_min_bytes" in co
    assert r["overflow"]["http_status"] == 400 and r["overflow"]["error_head"] == "redacted: PATH_LIKE"
    assert r["digest"] == BGE_DIGEST
    assert env["decision"]["recommended"] == {"num_gpu": 0, "keep_alive": "5m", "digest": BGE_DIGEST}
    # every embed request keeps truncate:false; CPU requests carry num_gpu 0, the GPU run has no options
    assert all(b["truncate"] is False for b in fake.embed_bodies)
    assert any("options" not in b for b in fake.embed_bodies)
    assert any(b.get("options") == {"num_gpu": 0} for b in fake.embed_bodies)
    assert "/api/pull" not in fake.paths and set(fake.paths) <= ollamalib.ALLOWED_PATHS
    assert fake.loaded == {}  # everything unloaded at the end
    spikelib.sanitize(env, forbid_internal_ids=True)


def test_embedder_conditions_before_come_from_the_start_snapshot(tmp_path):
    """Regression (04-03 Rule 1): conditions.*_before must be the pre-run values."""
    import dataclasses

    calls = {"gpu": 0, "mem": 0}

    def gpu():
        calls["gpu"] += 1
        return 111 if calls["gpu"] == 1 else 999

    def mem():
        calls["mem"] += 1
        available = 7 * GIB if calls["mem"] == 1 else 5 * GIB
        swap_free = 8 * GIB if calls["mem"] == 1 else 2 * GIB
        return {"MemAvailable": available, "SwapTotal": 8 * GIB, "SwapFree": swap_free}

    probes = dataclasses.replace(_probes(), gpu_used_mib=gpu, meminfo=mem)
    out = tmp_path / "embedder_runtime.json"
    e.run(ollamalib.OllamaClient(transport=EmbedFake().transport()), _args(out), allowed_root=tmp_path, probes=probes)
    cond = json.loads(out.read_text(encoding="utf-8"))["conditions"]
    assert cond["gpu_used_mib_before"] == 111
    assert cond["mem_available_bytes_before"] == 7 * GIB
    assert cond["swap_used_bytes_before"] == 0


def test_embedder_records_num_gpu_ignored_without_failing(tmp_path):
    fake = EmbedFake(gpu_ignored=True)
    out = tmp_path / "embedder_runtime.json"
    _run(fake, out, tmp_path)
    env = json.loads(out.read_text(encoding="utf-8"))
    assert env["results"]["co_residency"]["num_gpu0_honoured"] is False
    assert env["decision"]["verdict"] == "go"  # a finding for Phase 12, not a blocker


def test_embedder_blocked_on_digest_prefix_mismatch(tmp_path):
    fake = EmbedFake(models={e.MODEL: "sha256:" + "0" * 64, QWEN: f"sha256:{QWEN_DIGEST}"})
    out = tmp_path / "embedder_runtime.json"
    _run(fake, out, tmp_path)
    env = json.loads(out.read_text(encoding="utf-8"))
    assert env["honesty_level"] == "BLOCKED" and env["blocked_reason"] == "digest_prefix_mismatch"
    assert env["decision"]["verdict"] == "blocked"
    assert "/api/embed" not in fake.paths


def test_embedder_missing_model_is_blocked_and_never_pulled(tmp_path):
    fake = EmbedFake(models={QWEN: f"sha256:{QWEN_DIGEST}"})
    out = tmp_path / "embedder_runtime.json"
    _run(fake, out, tmp_path)
    env = json.loads(out.read_text(encoding="utf-8"))
    assert env["blocked_reason"] == "model_missing"
    assert "/api/embed" not in fake.paths and "/api/pull" not in fake.paths


def test_embedder_unreachable_is_blocked(tmp_path):
    def refuse(request):
        raise httpx.ConnectError("refused")

    out = tmp_path / "embedder_runtime.json"
    e.run(
        ollamalib.OllamaClient(transport=httpx.MockTransport(refuse)),
        _args(out),
        allowed_root=tmp_path,
        probes=_probes(),
    )
    assert json.loads(out.read_text(encoding="utf-8"))["blocked_reason"] == "ollama_unreachable"


def test_embedder_without_the_llm_marks_co_residency_blocked(tmp_path):
    fake = EmbedFake(models={e.MODEL: f"sha256:{BGE_DIGEST}"})
    out = tmp_path / "embedder_runtime.json"
    _run(fake, out, tmp_path)
    env = json.loads(out.read_text(encoding="utf-8"))
    assert env["honesty_level"] == "BLOCKED"
    assert env["results"]["co_residency"]["honesty_level"] == "BLOCKED"
    assert env["results"]["warm_cpu"]["p50_ms"] > 0  # the measured items stay
    assert env["decision"]["reasons"] == ["co_residency_not_measured"]


def test_embedder_window_refused_when_gpu_is_busy(tmp_path):
    fake = EmbedFake()
    out = tmp_path / "embedder_runtime.json"
    with pytest.raises(llm.WindowRefused):
        e.run(
            ollamalib.OllamaClient(transport=fake.transport()),
            _args(out),
            allowed_root=tmp_path,
            probes=_probes(gpu=2048),
        )
    assert not out.exists() and "/api/embed" not in fake.paths


# --------------------------------------------------------------------------- qdrant
def test_qdrant_payload_schema_and_uuid5_ids():
    vectors, payloads = q.make_points(2000, 16, 0)
    assert vectors.shape == (2000, 16) and vectors.dtype == np.float32
    assert np.allclose(np.linalg.norm(vectors, axis=1), 1.0, atol=1e-5)
    assert all(set(p) == {"chunk_id", "source_id", "applicable_labels", "topic", "section", "language"} for p in payloads)
    assert len({p["source_id"] for p in payloads}) == 20 and len({p["topic"] for p in payloads}) == 8
    assert all(isinstance(p["applicable_labels"], list) for p in payloads)
    ids = [q.point_id(p["chunk_id"]) for p in payloads]
    assert len(set(ids)) == 2000
    assert ids[0] == str(uuid.uuid5(uuid.NAMESPACE_OID, payloads[0]["chunk_id"]))
    again, again_payloads = q.make_points(2000, 16, 0)
    assert np.array_equal(vectors, again) and again_payloads == payloads


def test_top1_agreement_helper():
    vectors, _ = q.make_points(50, 8, 3)
    queries = vectors[:10]
    expected = q.brute_force_top1(vectors, queries)
    assert list(expected) == list(range(10))  # a unit vector is its own nearest neighbour
    ids = [f"id{i}" for i in range(50)]
    assert q.top1_agreement(expected, [ids[i] for i in expected], ids) == 1.0
    wrong = [ids[(i + 1) % 50] for i in expected]
    assert q.top1_agreement(expected, wrong, ids) == 0.0


def test_qdrant_blocked_when_client_is_not_installed(tmp_path, monkeypatch):
    def missing():
        raise ModuleNotFoundError("No module named 'qdrant_client'")

    monkeypatch.setattr(q, "_import_qdrant", missing)
    out = tmp_path / "qdrant_memory.json"
    args = argparse.Namespace(points=100, points_extra=None, dim=16, queries=5, seed=0, out=out)
    q.run(args, allowed_root=tmp_path, workdir=tmp_path)
    env = json.loads(out.read_text(encoding="utf-8"))
    assert env["honesty_level"] == "BLOCKED" and env["blocked_reason"] == "qdrant_client_not_installed"
    assert env["decision"]["verdict"] == "blocked" and env["decision"]["adr"] == "ADR-30"


def test_qdrant_conditions_before_come_from_the_start_snapshot(tmp_path, monkeypatch):
    """Regression (04-03 Rule 1): the qdrant spike snapshots before measuring, not at write time."""
    state = {"measuring_started": False}

    def gpu():
        return 999 if state["measuring_started"] else 111

    def mem():
        after = state["measuring_started"]
        return {
            "MemAvailable": (5 if after else 7) * GIB,
            "SwapTotal": 8 * GIB,
            "SwapFree": (2 if after else 8) * GIB,
        }

    def missing():
        state["measuring_started"] = True  # everything the spike reads from here on is a "later" value
        raise ModuleNotFoundError("No module named 'qdrant_client'")

    monkeypatch.setattr(q, "_import_qdrant", missing)
    monkeypatch.setattr(spikelib, "gpu_used_mib", gpu)
    monkeypatch.setattr(spikelib, "meminfo", mem)
    out = tmp_path / "qdrant_memory.json"
    args = argparse.Namespace(points=100, points_extra=None, dim=16, queries=5, seed=0, out=out)
    q.run(args, allowed_root=tmp_path, workdir=tmp_path)
    cond = json.loads(out.read_text(encoding="utf-8"))["conditions"]
    assert cond["gpu_used_mib_before"] == 111
    assert cond["mem_available_bytes_before"] == 7 * GIB
    assert cond["swap_used_bytes_before"] == 0


def test_qdrant_memory_small_roundtrip(tmp_path):
    pytest.importorskip("qdrant_client")
    out = tmp_path / "qdrant_memory.json"
    args = argparse.Namespace(points=100, points_extra=None, dim=32, queries=10, seed=0, out=out)
    q.run(args, allowed_root=tmp_path, workdir=tmp_path)
    env = json.loads(out.read_text(encoding="utf-8"))
    r = env["results"]
    assert r["exact_top1_agreement"] == 1.0
    if not r["torch_in_sys_modules_before_import"]:  # inside a pytest run torch may already be imported
        assert r["torch_in_sys_modules_after_import"] is False
    assert set(r["hydrate_from_files_s"]) >= {"load", "client", "create_collection", "upload_points", "total"}
    assert r["unfiltered"]["n"] == 10 and r["filtered"]["source_id"]["p95_ms"] >= r["filtered"]["source_id"]["p50_ms"]
    assert env["decision"]["verdict"] == "go"
    spikelib.sanitize(env, forbid_internal_ids=True)
