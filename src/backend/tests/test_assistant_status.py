"""Assistant status: ten states, single-flight cache, GET-only probe, preflight (14-03 Task 1, D-36..D-38).

The LLM states run against :class:`FakeOllamaServer` (real HTTP on a loopback
ephemeral port, never port 11434); the index states run against a synthetic
index built once per module plus manifest mutations. Nothing touches the real
data trees (R-40): every directory resolves under tmp.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.assistant_status import LLMStatusService
from tests.assistant_fixtures import seed_assistant_settings, seed_synthetic_inference
from tests.settings_factory import make_test_settings
from wsi_ai.generation.llm_specs import LLM_SPECS
from wsi_ai.inference.results import INFERENCE_PIPELINE_VERSION
from wsi_ai.knowledge import index_files
from wsi_ai.privacy import scan_public_payload
from wsi_ai.runtime.gpu_lease import GpuLease
from wsi_ai.testing.fake_ollama import DEAD_PORT_HOST, FakeOllamaServer
from wsi_ai.workers.job_store import JobStore

MODEL_TAG = "qwen2.5:7b-instruct-q4_K_M"
PINNED_DIGEST = LLM_SPECS[MODEL_TAG].digest
REASON_ORDER = [
    "assistant_disabled",
    "llm_unavailable",
    "llm_unsupported_version",
    "llm_model_missing",
    "llm_digest_mismatch",
    "index_unavailable",
    "index_incompatible",
]
MESSAGE_KEYS = {
    "assistant.status.server_unreachable",
    "assistant.status.unsupported_version",
    "assistant.status.model_missing",
    "assistant.status.digest_mismatch",
    "assistant.status.busy_gpu",
    "assistant.status.ready_cold",
    "assistant.status.ready_warm",
    "assistant.status.index_missing",
    "assistant.status.index_incompatible",
    "assistant.status.assistant_disabled",
}


def _settings(tmp_path: Path, data_dir: Path, ollama_host: str, **overrides):
    params = {"llm_provider": "ollama", "ollama_host": ollama_host}
    params.update(overrides)
    return make_test_settings(tmp_path, data_dir, **params)


def _service(settings) -> LLMStatusService:
    return LLMStatusService(settings, JobStore(settings.resolved_jobs_dir / "jobs.sqlite3"))


def _tags_ok() -> list[dict]:
    return [
        {"name": MODEL_TAG, "digest": "sha256:" + PINNED_DIGEST, "size": 4683070272},
        {"name": "bge-m3:567m", "digest": "sha256:" + "b" * 64, "size": 1200000000},
    ]


@pytest.fixture(scope="module")
def built_index():
    """One synthetic index (activated) shared by the index-state tests."""
    root = Path(tempfile.mkdtemp(prefix="status-idx-"))
    from wsi_ai.knowledge.testing.synthetic import build_synthetic_index

    built = build_synthetic_index(root / "kb", activate=True)
    yield built
    shutil.rmtree(root, ignore_errors=True)


def _index_settings(tmp_path: Path, data_dir: Path, host: str, built, **overrides):
    params = {"indexes_dir": built.indexes_dir, "knowledge_dir": built.knowledge_dir}
    params.update(overrides)
    return _settings(tmp_path, data_dir, host, **params)


def _manifest_embedder_tag(built) -> dict:
    manifest = index_files.read_index_manifest(built.indexes_dir, built.index_id)
    return {
        "name": manifest.embedder["model"],
        "digest": "sha256:" + manifest.embedder["digest"],
        "size": 1,
    }


# ------------------------------------------------------------ LLM states

def test_state_server_unreachable(tmp_path, data_dir):
    settings = _settings(tmp_path, data_dir, DEAD_PORT_HOST)
    snap = _service(settings).snapshot("en")
    assert snap["llm"]["state"] == "server_unreachable"
    assert snap["message"]["key"] == "assistant.status.server_unreachable"
    assert snap["reasons"] == ["llm_unavailable", "index_unavailable"]
    assert snap["can_generate"] is False
    assert snap["message"]["admin_hint"] is None
    assert snap["message"]["unverified"] is False


def test_state_unsupported_version(tmp_path, data_dir):
    with FakeOllamaServer(version="0.1.0") as fake:
        settings = _settings(tmp_path, data_dir, fake.url)
        snap = _service(settings).snapshot("en")
    assert snap["llm"]["state"] == "unsupported_version"
    assert snap["message"]["key"] == "assistant.status.unsupported_version"
    assert snap["reasons"] == ["llm_unsupported_version", "index_unavailable"]
    assert snap["can_generate"] is False


def test_state_model_missing(tmp_path, data_dir):
    with FakeOllamaServer() as fake:
        fake.set_tags([{"name": "bge-m3:567m", "digest": "sha256:" + "b" * 64}])
        settings = _settings(tmp_path, data_dir, fake.url)
        snap = _service(settings).snapshot("en")
    assert snap["llm"]["state"] == "model_missing"
    assert snap["message"]["key"] == "assistant.status.model_missing"
    assert snap["message"]["admin_hint"] == f"ollama pull {MODEL_TAG}"
    assert snap["reasons"] == ["llm_model_missing", "index_unavailable"]


def test_state_digest_mismatch(tmp_path, data_dir):
    with FakeOllamaServer() as fake:  # default tags carry a wrong qwen digest
        settings = _settings(tmp_path, data_dir, fake.url)
        snap = _service(settings).snapshot("en")
    assert snap["llm"]["state"] == "digest_mismatch"
    assert snap["message"]["key"] == "assistant.status.digest_mismatch"
    assert snap["llm"]["digest_installed"] == "aaaaaaaa…aaaa"
    assert snap["llm"]["digest_pinned"] == "845dbda0…697e"
    assert snap["reasons"] == ["llm_digest_mismatch", "index_unavailable"]


def test_state_ready_cold(tmp_path, data_dir, built_index):
    with FakeOllamaServer() as fake:
        fake.set_tags([*_tags_ok(), _manifest_embedder_tag(built_index)])
        settings = _index_settings(
            tmp_path, data_dir, fake.url, built_index,
            allow_fake_llm=True, allow_synthetic_corpus=True,
        )
        snap = _service(settings).snapshot("en")
    assert snap["llm"]["state"] == "ready_cold"
    assert snap["llm"]["loaded"] is False
    assert snap["message"]["key"] == "assistant.status.ready_cold"
    # Cold is not a failure: with a ready index nothing blocks generation.
    assert snap["reasons"] == []
    assert snap["can_generate"] is True


def test_state_ready_warm_index_ready(tmp_path, data_dir, built_index):
    with FakeOllamaServer() as fake:
        fake.set_tags([* _tags_ok(), _manifest_embedder_tag(built_index)])
        fake.set_loaded([MODEL_TAG])
        settings = _index_settings(
            tmp_path, data_dir, fake.url, built_index,
            allow_fake_llm=True, allow_synthetic_corpus=True,
        )
        snap = _service(settings).snapshot("en")
    assert snap["llm"]["state"] == "ready_warm"
    assert snap["llm"]["loaded"] is True
    assert snap["llm"]["other_models_loaded"] == 0
    assert snap["embedder"] == {"model": "fake-hash-v1", "state": "ready"}
    assert snap["index"]["state"] == "ready"
    assert snap["index"]["reason_code"] is None
    assert snap["index"]["index_id"] == built_index.index_id
    manifest = index_files.read_index_manifest(built_index.indexes_dir, built_index.index_id)
    assert snap["index"]["chunk_count"] == manifest.counts["n_chunks"]
    assert snap["index"]["evidence_languages"] == sorted(manifest.counts["by_language"].keys())
    assert snap["reasons"] == []
    assert snap["can_generate"] is True
    assert snap["message"]["key"] == "assistant.status.ready_warm"


def test_state_busy_gpu_cli(tmp_path, data_dir, built_index):
    with FakeOllamaServer() as fake:
        fake.set_tags([*_tags_ok(), _manifest_embedder_tag(built_index)])
        settings = _index_settings(
            tmp_path, data_dir, fake.url, built_index,
            allow_fake_llm=True, allow_synthetic_corpus=True,
        )
        lock = settings.resolved_jobs_dir / "gpu.lock"
        lease = GpuLease(lock, holder_kind="cli", holder_id="batch-1", purpose="batch_features")
        lease.acquire(timeout_s=0)
        try:
            lease.update_holder(progress={"done": 12, "total": 150})
            snap = _service(settings).snapshot("en")
        finally:
            lease.release()
    assert snap["llm"]["state"] == "busy_gpu"
    assert snap["gpu"]["state"] == "busy_cli"
    assert snap["gpu"]["holder"]["purpose"] == "batch_features"
    assert snap["gpu"]["holder"]["progress_done"] == 12
    assert snap["gpu"]["holder"]["progress_total"] == 150
    assert snap["llm"]["busy"]["purpose"] == "batch_features"
    assert snap["llm"]["busy"]["progress_pct"] == pytest.approx(8.0)
    # Busy is not a failure: the request queues.
    assert snap["reasons"] == []
    assert snap["can_generate"] is True
    assert snap["message"]["key"] == "assistant.status.busy_gpu"


def test_state_busy_gpu_torch_job(tmp_path, data_dir, built_index):
    with FakeOllamaServer() as fake:
        fake.set_tags([*_tags_ok(), _manifest_embedder_tag(built_index)])
        settings = _index_settings(
            tmp_path, data_dir, fake.url, built_index,
            allow_fake_llm=True, allow_synthetic_corpus=True,
        )
        lock = settings.resolved_jobs_dir / "gpu.lock"
        lease = GpuLease(
            lock, holder_kind="job", holder_id="job_aaa", purpose="inference",
            job_type="inference",
        )
        lease.acquire(timeout_s=0)
        try:
            snap = _service(settings).snapshot("en")
        finally:
            lease.release()
    assert snap["llm"]["state"] == "busy_gpu"
    assert snap["gpu"]["state"] == "busy_torch_job"
    assert snap["llm"]["busy"]["job_type"] == "inference"
    assert snap["message"]["key"] == "assistant.status.busy_gpu"


def test_state_llm_job_holder_keeps_ready(tmp_path, data_dir, built_index):
    with FakeOllamaServer() as fake:
        fake.set_tags([*_tags_ok(), _manifest_embedder_tag(built_index)])
        settings = _index_settings(
            tmp_path, data_dir, fake.url, built_index,
            allow_fake_llm=True, allow_synthetic_corpus=True,
        )
        lock = settings.resolved_jobs_dir / "gpu.lock"
        lease = GpuLease(
            lock, holder_kind="job", holder_id="job_bbb", purpose="insight_report",
            job_type="insight_report",
        )
        lease.acquire(timeout_s=0)
        try:
            snap = _service(settings).snapshot("en")
        finally:
            lease.release()
    assert snap["llm"]["state"] == "ready_cold"
    assert snap["gpu"]["state"] == "busy_llm_job"
    assert snap["llm"]["busy"] is None
    assert snap["message"]["key"] == "assistant.status.ready_cold"


# ------------------------------------------------------------ index states

def test_state_index_missing(tmp_path, data_dir):
    with FakeOllamaServer() as fake:
        fake.set_tags(_tags_ok())
        fake.set_loaded([MODEL_TAG])
        settings = _settings(tmp_path, data_dir, fake.url)
        snap = _service(settings).snapshot("en")
    assert snap["index"] == {
        "state": "missing", "reason_code": "no_active_index", "index_id": None,
        "kg_version": None, "chunk_count": None, "doc_count": None,
        "evidence_languages": [], "built_at": None,
    }
    assert snap["message"]["key"] == "assistant.status.index_missing"
    assert snap["reasons"] == ["index_unavailable"]


def test_state_index_empty(tmp_path, data_dir, built_index):
    root = tmp_path / "empty-idx"
    shutil.copytree(built_index.indexes_dir, root / "indexes")
    manifest_path = root / "indexes" / built_index.index_id / "index_manifest.json"
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    data["counts"]["n_chunks"] = 0
    manifest_path.write_text(json.dumps(data), encoding="utf-8")
    with FakeOllamaServer() as fake:
        fake.set_tags(_tags_ok())
        fake.set_loaded([MODEL_TAG])
        settings = _settings(
            tmp_path, data_dir, fake.url, indexes_dir=root / "indexes",
            knowledge_dir=built_index.knowledge_dir,
        )
        snap = _service(settings).snapshot("en")
    assert snap["index"]["state"] == "empty"
    assert snap["index"]["reason_code"] == "zero_chunks"
    assert snap["message"]["key"] == "assistant.status.index_missing"
    assert snap["reasons"] == ["index_unavailable"]


def test_state_index_corrupt(tmp_path, data_dir, built_index):
    from wsi_ai.knowledge.testing.index_corruptions import apply_index_corruption

    setup = apply_index_corruption(built_index, "status_verifying", tmp_root=tmp_path / "corrupt")
    with FakeOllamaServer() as fake:
        fake.set_tags(_tags_ok())
        fake.set_loaded([MODEL_TAG])
        settings = _settings(
            tmp_path, data_dir, fake.url, indexes_dir=setup.indexes_dir,
            knowledge_dir=setup.knowledge_dir, rag_index_id=setup.index_id,
        )
        snap = _service(settings).snapshot("en")
    assert snap["index"]["state"] == "corrupt"
    assert snap["index"]["reason_code"] == "manifest_incomplete"
    assert snap["message"]["key"] == "assistant.status.index_incompatible"
    assert snap["reasons"] == ["index_incompatible"]


def test_state_index_incompatible_synthetic_refused(tmp_path, data_dir, built_index):
    with FakeOllamaServer() as fake:
        fake.set_tags(_tags_ok())
        fake.set_loaded([MODEL_TAG])
        settings = _index_settings(tmp_path, data_dir, fake.url, built_index)
        snap = _service(settings).snapshot("en")
    assert snap["index"]["state"] == "incompatible"
    assert snap["index"]["reason_code"] == "synthetic_corpus_refused"
    assert snap["message"]["key"] == "assistant.status.index_incompatible"
    assert snap["reasons"] == ["index_incompatible"]


def test_state_assistant_disabled(tmp_path, data_dir):
    settings = _settings(tmp_path, data_dir, DEAD_PORT_HOST, assistant_enabled=False)
    snap = _service(settings).snapshot("en")
    assert snap["enabled"] is False
    assert snap["message"]["key"] == "assistant.status.assistant_disabled"
    assert snap["reasons"] == ["assistant_disabled"]
    assert snap["can_generate"] is False


# ------------------------------------------------------------ fake scenarios

@pytest.mark.parametrize(
    ("scenario", "state", "reasons"),
    [
        ("offline", "server_unreachable", ["llm_unavailable", "index_unavailable"]),
        ("model_missing", "model_missing", ["llm_model_missing", "index_unavailable"]),
        ("digest_mismatch", "digest_mismatch", ["llm_digest_mismatch", "index_unavailable"]),
        ("normal", "ready_warm", ["index_unavailable"]),
    ],
)
def test_fake_provider_scenarios(tmp_path, data_dir, scenario, state, reasons):
    settings = make_test_settings(
        tmp_path, data_dir,
        llm_provider="fake", llm_fake_scenario=scenario, allow_fake_llm=True,
        ollama_host=DEAD_PORT_HOST,
    )
    snap = _service(settings).snapshot("en")
    assert snap["llm"]["provider"] == "fake"
    assert snap["llm"]["state"] == state
    assert snap["reasons"] == reasons
    assert snap["test_mode"]["fake_provider"] is True


def test_fixture_retriever_reports_ready_fixture(tmp_path, data_dir):
    """Fixture mode has no manifest by design: index ready/fixture, jobs unblocked."""
    settings = make_test_settings(
        tmp_path, data_dir,
        llm_provider="fake", llm_fake_scenario="normal", allow_fake_llm=True,
        allow_synthetic_corpus=True, retriever="fixture",
        assistant_query_embedder="fake", ollama_host=DEAD_PORT_HOST,
    )
    snap = _service(settings).snapshot("en")
    assert snap["llm"]["state"] == "ready_warm"
    assert snap["index"]["state"] == "ready"
    assert snap["index"]["reason_code"] == "fixture"
    assert snap["index"]["index_id"] == "idx_synthetic_fixture"
    assert snap["embedder"] == {"model": "synthetic-fixture-embedder", "state": "ready"}
    assert snap["reasons"] == []
    assert snap["can_generate"] is True
    assert snap["test_mode"]["fixture_retriever"] is True


# ------------------------------------------------------------ mechanics

def test_probe_single_flight(tmp_path, data_dir):
    """20 concurrent snapshots within one TTL cause exactly one probe set."""
    with FakeOllamaServer() as fake:
        fake.set_tags(_tags_ok())
        settings = _settings(tmp_path, data_dir, fake.url)
        service = _service(settings)
        barrier = threading.Barrier(20)
        results = []

        def worker():
            barrier.wait()
            results.append(service.snapshot("en"))

        threads = [threading.Thread(target=worker) for _ in range(20)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        records = fake.requests()
    assert len(results) == 20
    assert {json.dumps(item, sort_keys=True) for item in results} == {
        json.dumps(results[0], sort_keys=True)
    }
    assert len(records) == 3, records
    assert sorted(record["path"] for record in records) == [
        "/api/ps", "/api/tags", "/api/version",
    ]


def test_probe_get_only(tmp_path, data_dir):
    with FakeOllamaServer() as fake:
        fake.set_tags(_tags_ok())
        settings = _settings(tmp_path, data_dir, fake.url)
        _service(settings).snapshot("en")
        records = fake.requests()
    assert records, "the probe must contact the server"
    assert {record["method"] for record in records} == {"GET"}
    assert {record["path"] for record in records} <= {"/api/version", "/api/tags", "/api/ps"}


def test_snapshot_has_no_host_path_or_pid(tmp_path, data_dir):
    with FakeOllamaServer() as fake:
        fake.set_tags(_tags_ok())
        settings = _settings(tmp_path, data_dir, fake.url)
        snap = _service(settings).snapshot("en")
    raw = json.dumps(snap)
    assert "127.0.0.1" not in raw
    assert str(fake.port) not in raw
    assert str(tmp_path) not in raw
    assert "pid" not in raw.lower()
    failures = scan_public_payload(snap, url_fields=frozenset())
    assert failures == [], failures


def test_localisation_vi_unverified(tmp_path, data_dir):
    settings = _settings(tmp_path, data_dir, DEAD_PORT_HOST)
    service = _service(settings)
    en_snap = service.snapshot("en")
    vi_snap = service.snapshot("vi")
    assert vi_snap["lang"] == "vi"
    assert vi_snap["message"]["key"] == en_snap["message"]["key"]
    assert vi_snap["message"]["text"] != en_snap["message"]["text"]
    assert vi_snap["message"]["text"].startswith("AI Insight không khả dụng")
    assert vi_snap["message"]["unverified"] is True
    assert en_snap["message"]["unverified"] is False


def test_reasons_vocabulary_and_order(tmp_path, data_dir):
    settings = _settings(tmp_path, data_dir, DEAD_PORT_HOST)
    snap = _service(settings).snapshot("en")
    assert set(snap["reasons"]) <= set(REASON_ORDER)
    assert snap["reasons"] == sorted(snap["reasons"], key=REASON_ORDER.index)


def test_versions_include_inference_pipeline(tmp_path, data_dir):
    """The pipeline version is informational: never a reason, ignored by can_generate."""
    settings = _settings(tmp_path, data_dir, DEAD_PORT_HOST)
    snap = _service(settings).snapshot("en")
    assert snap["versions"]["inference_pipeline"] == INFERENCE_PIPELINE_VERSION == "1.1.0"
    assert snap["versions"]["router"] == "router-1.0.0"
    assert snap["versions"]["generation"] == "gen-1.0.1"  # bumped from gen-1.0.0 by Phase 17 (17-02, e181811)
    assert "inference_pipeline" not in " ".join(snap["reasons"])
    assert snap["can_generate"] == (snap["reasons"] == [])


def test_status_route_answers(tmp_path, data_dir):
    settings = _settings(tmp_path, data_dir, DEAD_PORT_HOST)
    with TestClient(create_app(settings)) as client:
        resp = client.get("/api/assistant/status", params={"lang": "vi"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["schema_version"] == "assistant-status/1"
    assert body["lang"] == "vi"
    assert body["message"]["key"] in MESSAGE_KEYS


def test_status_route_answers_while_disabled(tmp_path, data_dir):
    settings = _settings(tmp_path, data_dir, DEAD_PORT_HOST, assistant_enabled=False)
    with TestClient(create_app(settings)) as client:
        resp = client.get("/api/assistant/status")
    assert resp.status_code == 200, resp.text
    assert resp.json()["enabled"] is False
    assert resp.json()["reasons"] == ["assistant_disabled"]


# ------------------------------------------------------------ preflight

def _seeded_client(tmp_path, data_dir, wsi_path, slide_id, host, **overrides):
    params = {
        "ai_worker_enabled": False,
        "allow_synthetic_models": True,
        "allow_fake_llm": True,
        "allow_synthetic_corpus": True,
        "llm_provider": "ollama",
        "ollama_host": host,
        "retriever": "fixture",
        "assistant_query_embedder": "fake",
    }
    params.update(overrides)
    settings = seed_assistant_settings(tmp_path, data_dir, **params)
    settings.resolved_processed_dir.mkdir(parents=True, exist_ok=True)
    settings.resolved_models_dir.mkdir(parents=True, exist_ok=True)
    fixture = seed_synthetic_inference(
        slide_path=wsi_path,
        data_dir=data_dir,
        processed_dir=settings.resolved_processed_dir,
        models_dir=settings.resolved_models_dir,
    )
    return settings, TestClient(create_app(settings)), fixture.inference_id


def test_preflight_503_creates_no_job(tmp_path, data_dir, wsi_path, slide_id):
    settings, client, inf_id = _seeded_client(tmp_path, data_dir, wsi_path, slide_id, DEAD_PORT_HOST)
    with client:
        resp = client.post(f"/api/inference/{inf_id}/insight", json={"language": "en"})
        assert resp.status_code == 503, resp.text
        assert resp.json()["error"]["code"] == "llm_unavailable"
        store = JobStore(settings.resolved_jobs_dir / "jobs.sqlite3")
        assert store.count_by_status() == {"queued": 0, "running": 0}


def test_preflight_cold_queues_202(tmp_path, data_dir, wsi_path, slide_id, built_index):
    with FakeOllamaServer() as fake:
        # Pinned digest, nothing loaded (ready_cold), plus a ready synthetic
        # index: preflight passes and the insight queues.
        fake.set_tags([*_tags_ok(), _manifest_embedder_tag(built_index)])
        settings, client, inf_id = _seeded_client(
            tmp_path, data_dir, wsi_path, slide_id, fake.url,
            indexes_dir=built_index.indexes_dir, knowledge_dir=built_index.knowledge_dir,
        )
        with client:
            resp = client.post(f"/api/inference/{inf_id}/insight", json={"language": "en"})
            assert resp.status_code == 202, resp.text
            assert resp.json()["job"] is not None
