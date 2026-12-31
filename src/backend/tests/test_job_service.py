"""Background job dispatcher: process lifecycle, concurrency, crash recovery."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest
from app.services.job_service import JobService
from wsi_ai.runtime.filelock import pid_alive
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


def test_cancel_queued_job_never_starts(service):
    job, _ = service.submit("inference", "s", "c1", {"behavior": "complete"})  # the dispatcher is not running yet
    assert service.cancel(job.job_id).error_code == "cancelled"
    service.start()
    after, _ = service.submit("inference", "s", "c1", {"behavior": "complete"})  # and the same work can be asked again
    assert after.job_id != job.job_id
    assert wait_for(lambda: service.get(after.job_id).status == "completed")
    assert service.get(job.job_id).started_at is None


def test_cancel_running_job_stops_the_worker_before_the_next_starts(service):
    service.start()
    job, _ = service.submit("inference", "s", "c2", {"behavior": "sleep"})
    waiting, _ = service.submit("inference", "s", "c3", {"behavior": "complete"})
    assert wait_for(lambda: service.get(job.job_id).worker_pid)
    pid = service.get(job.job_id).worker_pid
    assert service.cancel(job.job_id).status == "failed"
    assert wait_for(lambda: service.get(waiting.job_id).status == "completed")
    assert not pid_alive(pid)
    assert service.get(job.job_id).error_code == "cancelled"  # the reaper does not overwrite it with worker_crashed


def test_cancel_kills_a_worker_that_ignores_sigterm(service, monkeypatch):
    monkeypatch.setattr("app.services.job_service._CANCEL_GRACE_S", 0.3)
    service.start()
    job, _ = service.submit("inference", "s", "c4", {"behavior": "stubborn"})
    assert wait_for(lambda: service.get(job.job_id).stage == "ignoring_sigterm")
    pid = service.get(job.job_id).worker_pid
    service.cancel(job.job_id)
    assert wait_for(lambda: not pid_alive(pid), timeout=5)
    assert wait_for(lambda: service.active_worker_count == 0)


def test_cancel_finished_or_unknown_job_changes_nothing(service):
    service.start()
    job, _ = service.submit("inference", "s", "c5", {"behavior": "complete"})
    assert wait_for(lambda: service.get(job.job_id).status == "completed")
    done = service.cancel(job.job_id)
    assert done.status == "completed" and done.error_code is None and done.result == {"fake": True}
    assert service.cancel("job_" + "0" * 16) is None


def test_cancel_between_claim_and_launch(service):
    """The dispatcher has claimed the job but its process does not exist yet."""
    job, _ = service.submit("inference", "s", "c6", {"behavior": "sleep"})
    claimed = service.store.claim_next()
    service.cancel(job.job_id)
    service.logs_dir.mkdir(parents=True, exist_ok=True)
    service._launch(claimed, "gpu")
    pid = service._procs[job.job_id][0].pid
    service.start()
    assert wait_for(lambda: service.active_worker_count == 0, timeout=10)
    assert not pid_alive(pid)


def test_cancel_against_completion_has_one_outcome(service):
    """Whichever writes first wins, in both orders."""
    for order, expected in (("complete", "completed"), ("cancel", "failed")):
        job, _ = service.submit("inference", "s", f"c7-{order}", {})
        service.store.claim_next()
        steps = [lambda: service.store.complete(job.job_id, {"x": 1}), lambda: service.cancel(job.job_id)]
        for step in steps if order == "complete" else steps[::-1]:
            step()
        assert service.get(job.job_id).status == expected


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


# ------------------------------------------------------- 14-01 Task 3 (D-07)
def test_submit_validates_kind_and_scope(tmp_path):
    from wsi_ai.workers.errors import UnknownJobKindError
    from wsi_ai.workers.job_kinds import GLOBAL_SLIDE_ID

    svc = JobService(JobStore(tmp_path / "jobs.sqlite3"), tmp_path / "logs",
                     max_concurrent=1, worker_command=FAKE_WORKER, poll_interval=0.05)
    try:
        with pytest.raises(UnknownJobKindError):
            svc.submit("no_such_kind", "slide_a", "k0", {})
        with pytest.raises(ValueError):
            svc.submit("feature_extraction", GLOBAL_SLIDE_ID, "k0", {})
        job, created = svc.submit("feature_extraction", "slide_a", "k1", {"behavior": "complete"})
        assert created and job.priority == 0
        follow, _ = svc.submit("insight_followup", "slide_a", "k2", {})
        assert follow.priority == 20
    finally:
        svc.stop(timeout=5)


def test_start_fails_queued_unknown_kinds(tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite3")
    store.submit("no_such_kind", "slide_a", "k-unk", {})
    known, _ = store.submit("feature_extraction", "slide_a", "k-ok", {"behavior": "complete"})
    svc = JobService(store, tmp_path / "logs",
                     max_concurrent=1, worker_command=FAKE_WORKER, poll_interval=0.05)
    svc.start()
    try:
        failed = [job for job in store.list_jobs() if job.job_type == "no_such_kind"]
        assert len(failed) == 1
        assert wait_for(lambda: store.get(failed[0].job_id).status == "failed", timeout=10)
        assert store.get(failed[0].job_id).error_code == "unknown_job_kind"
        assert wait_for(lambda: store.get(known.job_id).status == "completed", timeout=20)
    finally:
        svc.stop(timeout=5)


def test_concurrent_gpu_and_cpu_lanes(tmp_path):
    """Gpu and cpu lanes each run at most 1 job, concurrently with each other."""
    svc = JobService(JobStore(tmp_path / "jobs.sqlite3"), tmp_path / "logs",
                     max_concurrent=1, cpu_max_concurrent=1,
                     worker_command=FAKE_WORKER, poll_interval=0.05)
    svc.start()
    try:
        gpu, _ = svc.submit("inference", "s", "k-gpu", {"behavior": "complete", "duration": 0.5})
        cpu, _ = svc.submit("report_pdf", "s", "k-cpu", {"behavior": "complete", "duration": 0.5})
        assert wait_for(lambda: svc.get(gpu.job_id).status == "running", timeout=10)
        assert wait_for(lambda: svc.get(cpu.job_id).status == "running", timeout=10)
        # claim_next marks a job running before _launch registers its process, so wait for the counts.
        assert wait_for(lambda: svc.active_count("gpu") == 1 and svc.active_count("cpu") == 1, timeout=10)
        assert svc.active_worker_count == 2
        assert wait_for(lambda: svc.get(gpu.job_id).status == "completed", timeout=20)
        assert wait_for(lambda: svc.get(cpu.job_id).status == "completed", timeout=20)
    finally:
        svc.stop(timeout=5)


def test_bounded_gpu_lane(tmp_path):
    """The second gpu-lane job waits while the first occupies the lane."""
    svc = JobService(JobStore(tmp_path / "jobs.sqlite3"), tmp_path / "logs",
                     max_concurrent=1, worker_command=FAKE_WORKER, poll_interval=0.05)
    svc.start()
    try:
        first, _ = svc.submit("inference", "s", "k1", {"behavior": "complete", "duration": 1.0})
        second, _ = svc.submit("inference", "s", "k2", {"behavior": "complete", "duration": 0.1})
        assert wait_for(lambda: svc.get(first.job_id).status == "running", timeout=10)
        time.sleep(0.3)
        assert svc.get(second.job_id).status == "queued"
        assert svc.active_count("gpu") == 1 and svc.active_count("cpu") == 0
        assert wait_for(lambda: svc.get(second.job_id).status == "completed", timeout=20)
    finally:
        svc.stop(timeout=5)


def test_cli_holder_holds_low_priority_jobs_queued(tmp_path):
    """While a live CLI holds the lease, priority-0 gpu jobs stay queued but a follow-up runs."""
    from wsi_ai.runtime.gpu_lease import GpuLease

    store = JobStore(tmp_path / "jobs.sqlite3")
    lock = tmp_path / "gpu.lock"
    holder = GpuLease(lock, holder_kind="cli", holder_id="batch-1", purpose="prepare_features")
    holder.acquire(timeout_s=0)
    svc = JobService(store, tmp_path / "logs",
                     max_concurrent=1, worker_command=FAKE_WORKER, poll_interval=0.05)
    svc.start()
    try:
        low, _ = svc.submit("feature_extraction", "s", "k-low", {"behavior": "complete", "duration": 0.5})
        high, _ = svc.submit("insight_followup", "s", "k-high", {"behavior": "complete", "duration": 0.5})
        assert wait_for(lambda: svc.get(high.job_id).status == "completed", timeout=20)
        assert svc.get(low.job_id).status == "queued"  # held, never inverted
        holder.release()
        assert wait_for(lambda: svc.get(low.job_id).status == "completed", timeout=20)
    finally:
        if holder.held:
            holder.release()
        svc.stop(timeout=5)


def test_orphan_lane_accounting(tmp_path):
    """Orphan workers keep their lane (gpu and cpu) across a backend restart."""
    import os

    store = JobStore(tmp_path / "jobs.sqlite3")
    store.submit("inference", "s", "k-orph-gpu", {"behavior": "sleep"})
    store.submit("report_pdf", "s", "k-orph-cpu", {"behavior": "sleep"})
    gpu_job = store.claim_next(("inference",))
    cpu_job = store.claim_next(("report_pdf",))
    store.set_worker_pid(gpu_job.job_id, os.getpid())  # live: tracked as orphans
    store.set_worker_pid(cpu_job.job_id, os.getpid())
    svc = JobService(store, tmp_path / "logs",
                     max_concurrent=1, worker_command=FAKE_WORKER, poll_interval=0.05)
    svc.start()
    try:
        assert svc.active_count("gpu") == 1
        assert svc.active_count("cpu") == 1
        assert svc.active_worker_count == 2
    finally:
        svc.stop(timeout=5)


def test_heartbeat_write_and_removal(tmp_path):
    import json
    import os

    svc = JobService(JobStore(tmp_path / "jobs.sqlite3"), tmp_path / "logs",
                     max_concurrent=1, worker_command=FAKE_WORKER, poll_interval=0.05)
    svc.start()
    try:
        path = tmp_path / "dispatcher.json"
        assert wait_for(path.exists, timeout=10)
        payload = json.loads(path.read_text(encoding="utf-8"))
        assert payload["schema"] == "job-dispatcher/1" and payload["pid"] == os.getpid()
        assert payload["started_at"] and payload["updated_at"]
    finally:
        svc.stop(timeout=5)
    assert not (tmp_path / "dispatcher.json").exists()


def test_heartbeat_removal_keeps_foreign_pid(tmp_path):
    import json
    import os

    path = tmp_path / "dispatcher.json"
    path.write_text(json.dumps({"schema": "job-dispatcher/1", "pid": os.getpid() + 999999,
                                "started_at": "x", "updated_at": "x"}), encoding="utf-8")
    svc = JobService(JobStore(tmp_path / "jobs.sqlite3"), tmp_path / "logs",
                     max_concurrent=1, worker_command=FAKE_WORKER, poll_interval=0.05)
    svc._remove_heartbeat()
    assert path.exists()  # another dispatcher's heartbeat is never deleted
    svc.stop(timeout=5)
