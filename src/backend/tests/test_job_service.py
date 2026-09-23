"""Background job dispatcher: process lifecycle, concurrency, crash recovery."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest
from app.services.job_service import JobService, pid_alive
from wsi_ai.workers.job_store import JobStore

FAKE_WORKER = [sys.executable, str(Path(__file__).with_name("fake_worker.py"))]


def wait_for(predicate, timeout=20.0, interval=0.05):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return False


@pytest.fixture
def service(tmp_path):
    svc = JobService(JobStore(tmp_path / "jobs.sqlite3"), tmp_path / "logs",
                     max_concurrent=1, worker_command=FAKE_WORKER, poll_interval=0.05)
    yield svc
    svc.stop(timeout=5)


def test_queued_to_completed(service):
    service.start()
    job, created = service.submit("feature_extraction", "slide_a", "k1", {"behavior": "complete"})
    assert created and job.status == "queued"
    assert wait_for(lambda: service.get(job.job_id).status == "completed")
    rec = service.get(job.job_id)
    assert rec.result == {"fake": True} and rec.worker_pid and rec.started_at and rec.finished_at
    assert (service.logs_dir / f"{job.job_id}.log").exists()


def test_crashed_worker_marks_job_failed(service):
    service.start()
    job, _ = service.submit("inference", "slide_a", "k2", {"behavior": "crash"})
    assert wait_for(lambda: service.get(job.job_id).status == "failed")
    rec = service.get(job.job_id)
    assert rec.error_code == "worker_crashed" and "exit code 3" in rec.error_message


def test_concurrency_is_bounded(service):
    service.start()
    first, _ = service.submit("inference", "s", "k3", {"behavior": "complete", "duration": 1.0})
    second, _ = service.submit("inference", "s", "k4", {"behavior": "complete", "duration": 0.1})
    assert wait_for(lambda: service.get(first.job_id).status == "running")
    time.sleep(0.3)
    assert service.get(second.job_id).status == "queued"  # waits for the single slot
    assert service.active_worker_count == 1
    assert wait_for(lambda: service.get(second.job_id).status == "completed")
    assert service.get(first.job_id).finished_at <= service.get(second.job_id).started_at


def test_duplicate_submission_returns_active_job(service):
    job, created = service.submit("inference", "s", "same", {"behavior": "sleep"})
    dup, created2 = service.submit("inference", "s", "same", {"behavior": "sleep"})
    assert created and not created2 and dup.job_id == job.job_id


def test_shutdown_terminates_and_fails_running_jobs(service):
    service.start()
    job, _ = service.submit("inference", "s", "k5", {"behavior": "sleep"})
    assert wait_for(lambda: service.get(job.job_id).status == "running" and service.get(job.job_id).worker_pid)
    pid = service.get(job.job_id).worker_pid
    service.stop(timeout=5)
    assert service.get(job.job_id).status == "failed"
    assert service.get(job.job_id).error_code == "interrupted"
    assert wait_for(lambda: not pid_alive(pid), timeout=5)


def test_restart_recovers_interrupted_jobs(tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite3")
    job, _ = store.submit("inference", "s", "k6", {})
    store.claim_next()
    store.set_worker_pid(job.job_id, 999_999_999)  # a process that no longer exists
    svc = JobService(store, tmp_path / "logs", worker_command=FAKE_WORKER, poll_interval=0.05)
    svc.start()
    try:
        rec = store.get(job.job_id)
        assert rec.status == "failed" and rec.error_code == "interrupted"
    finally:
        svc.stop()


def test_launch_failure_is_recorded(tmp_path):
    svc = JobService(JobStore(tmp_path / "j.sqlite3"), tmp_path / "logs",
                     worker_command=["/nonexistent/python"], poll_interval=0.05)
    svc.start()
    try:
        job, _ = svc.submit("inference", "s", "k7", {})
        assert wait_for(lambda: svc.get(job.job_id).status == "failed")
        assert svc.get(job.job_id).error_code == "worker_launch_failed"
    finally:
        svc.stop()
