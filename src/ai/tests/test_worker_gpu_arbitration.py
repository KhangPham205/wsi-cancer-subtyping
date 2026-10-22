"""Worker GPU arbitration: lease, Ollama unload, D-49 jobs-dir guard, gpu_busy (05-10)."""

from __future__ import annotations

import pytest
from fake_ollama import FakeOllama

from wsi_ai.runtime import gpu_lease
from wsi_ai.runtime.gpu_lease import GpuBusyError, GpuLease, read_holder
from wsi_ai.runtime.paths import PathConfigError
from wsi_ai.workers import analysis_worker
from wsi_ai.workers.analysis_worker import classify_error
from wsi_ai.workers.job_store import JobStore


@pytest.fixture
def store(tmp_path):
    return JobStore(tmp_path / "jobs" / "jobs.sqlite3")


def _claim(store, device="cpu", **extra):
    spec = {"extraction": {"device": device}, **extra}
    job, _ = store.submit("feature_extraction", "slide_x", "key", spec)
    store.claim_next()
    return job


def _run(store, job):
    return analysis_worker.main(["--db", str(store.db_path), "--job-id", job.job_id])


def test_worker_holds_lease_during_runner(store, monkeypatch):
    job = _claim(store)
    lock = store.db_path.parent / "gpu.lock"
    seen = {}

    def runner(j, progress):
        holder = read_holder(lock)
        seen["kind"], seen["id"] = holder.holder_kind, holder.holder_id
        return {"ok": True}

    monkeypatch.setattr(analysis_worker, "run_job", runner)
    assert _run(store, job) == 0
    assert seen == {"kind": "job", "id": job.job_id}
    assert read_holder(lock) is None
    assert not (store.db_path.parent / "gpu.lock.json").exists()


def test_worker_unloads_ollama_before_runner(store, monkeypatch):
    job = _claim(store)
    with FakeOllama(["llm:1"]) as fake:
        monkeypatch.setenv("WSI_OLLAMA_HOST", fake.url)
        seen = {}

        def runner(j, progress):
            seen["posts"] = [r for r in fake.requests if r[0] == "POST"]
            return {}

        monkeypatch.setattr(analysis_worker, "run_job", runner)
        assert _run(store, job) == 0
    assert seen["posts"] and seen["posts"][0][2]["model"] == "llm:1"
    assert seen["posts"][0][2]["keep_alive"] == 0


def test_worker_jobs_dir_guard(store, monkeypatch, tmp_path):
    called = []
    monkeypatch.setattr(analysis_worker, "run_job", lambda j, p: called.append(1) or {})
    sidecar_dir = store.db_path.parent

    # (a) unset, DB outside the default jobs dir
    monkeypatch.delenv("WSI_JOBS_DIR")
    job = _claim(store)
    assert _run(store, job) == 1
    rec = store.get(job.job_id)
    assert rec.status == "failed" and rec.error_code == "path_config"
    assert "/" not in (rec.error_message or "").replace("src/backend", "")
    assert not called and not (sidecar_dir / "gpu.lock.json").exists()

    # (b) relative
    monkeypatch.setenv("WSI_JOBS_DIR", "rel/jobs")
    store2 = JobStore(tmp_path / "other" / "jobs.sqlite3")
    job2 = _claim(store2)
    assert _run(store2, job2) == 1
    assert store2.get(job2.job_id).error_code == "path_config"

    # (c) absolute -> runs
    monkeypatch.setenv("WSI_JOBS_DIR", str(store.db_path.parent))
    store3 = JobStore(store.db_path.parent / "second.sqlite3")
    job3 = _claim(store3)
    assert _run(store3, job3) == 0
    assert store3.get(job3.job_id).status == "completed" and called


def test_worker_gpu_busy_when_lease_held(store, monkeypatch):
    job = _claim(store, gpu_lease_wait_s=0.2)
    called = []
    monkeypatch.setattr(analysis_worker, "run_job", lambda j, p: called.append(1) or {})
    holder = GpuLease(
        store.db_path.parent / "gpu.lock", holder_kind="cli", holder_id="other", purpose="other"
    ).acquire(0)
    try:
        assert _run(store, job) == 1
    finally:
        holder.release()
    rec = store.get(job.job_id)
    assert rec.status == "failed" and rec.error_code == "gpu_busy" and not called


def test_worker_headroom_failure_never_runs_on_cpu(store, monkeypatch):
    job = _claim(store, device="cuda")
    called = []
    monkeypatch.setattr(analysis_worker, "run_job", lambda j, p: called.append(j) or {})

    def busy(required, device_index=0):
        raise GpuBusyError("GPU busy: low", reason="insufficient_vram")

    # 14-01: the central order in main() calls the canonical Phase 5
    # primitive (wsi_ai.runtime.gpu_lease), not the gpu_session alias.
    monkeypatch.setattr(gpu_lease, "check_cuda_headroom", busy)
    assert _run(store, job) == 1
    rec = store.get(job.job_id)
    assert rec.error_code == "gpu_busy" and not called
    assert read_holder(store.db_path.parent / "gpu.lock") is None


def test_classify_error_gpu_busy():
    code, msg = classify_error(GpuBusyError("GPU busy: held", reason="lease_timeout"))
    assert (code, msg) == ("gpu_busy", "GPU busy: held")
    code, msg = classify_error(PathConfigError("/secret/path is bad"))
    assert code == "path_config" and "/secret" not in msg
