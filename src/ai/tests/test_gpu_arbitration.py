"""GPU arbitration: migration, claim order, lease races, unload order (14-01 D-05..D-14).

D-05/D-06 truth: a v0 jobs DB migrates idempotently to ``user_version`` 1
with a ``priority`` column defaulting 0 and rows intact; ``claim_next``
orders by priority DESC then created_at/rowid FIFO; ``requeue`` keeps the
FIFO position.  D-07 truth: gpu and cpu lanes each run at most 1 job (lane
dispatch itself is Task 3; here the store-level ordering plus the lease
races); the dispatcher heartbeat is Task 3.  D-13/D-14 truth: the lease is
held centrally with ``waiting_gpu`` progress; unload runs before the CUDA
headroom check which runs before any runner CUDA init; R-26 order.
"""

from __future__ import annotations

import logging
import sqlite3
import sys
import threading
import time
from pathlib import Path

import pytest
from wsi_ai.runtime.gpu_lease import GpuBusyError, GpuLease, UnloadReport, read_holder
from wsi_ai.workers import analysis_worker
from wsi_ai.workers.analysis_worker import _JobDeferred, classify_error
from wsi_ai.workers.errors import KNOWN_ERROR_CODES, LEGACY_ERROR_CODES, PUBLIC_MESSAGES
from wsi_ai.workers.job_kinds import YIELD_MIN_PRIORITY, get_job_kind, kinds_for_lane
from wsi_ai.workers.job_store import (
    STATUS_QUEUED,
    STATUS_RUNNING,
    JobStore,
    JobStoreVersionError,
)


@pytest.fixture
def store(tmp_path):
    return JobStore(tmp_path / "jobs" / "jobs.sqlite3")


def _write_v0_db(path: Path) -> str:
    """A pre-migration jobs DB: v0 schema verbatim, one row, user_version 0."""
    import wsi_ai.workers.job_store as job_store_module

    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    try:
        conn.executescript(job_store_module._SCHEMA)
        conn.execute(
            "INSERT INTO jobs (job_id, job_type, slide_id, dedup_key, status, stage,"
            " spec_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "job_" + "a" * 16, "inference", "slide_v0", "dedup_v0", "queued",
                "queued", '{"a": 1}', "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z",
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return "job_" + "a" * 16


# ------------------------------------------------------------- migration (D-05)
def test_migration_v0_to_v1_idempotent(tmp_path):
    db = tmp_path / "jobs.sqlite3"
    job_id = _write_v0_db(db)
    first = JobStore(db)
    row = first.get(job_id)
    assert row is not None and row.status == "queued"
    assert row.priority == 0  # defaulted, row intact
    assert row.spec == {"a": 1}
    assert first.db_path == db
    with sqlite3.connect(str(db)) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
        columns = {info[1] for info in conn.execute("PRAGMA table_info(jobs)").fetchall()}
        assert "priority" in columns
    second = JobStore(db)  # reopen is idempotent
    assert second.get(job_id).priority == 0
    with sqlite3.connect(str(db)) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 1


def test_migration_refuses_newer_version(tmp_path):
    db = tmp_path / "jobs.sqlite3"
    _write_v0_db(db)
    with sqlite3.connect(str(db)) as conn:
        conn.execute("PRAGMA user_version = 5")
        conn.commit()
    with pytest.raises(JobStoreVersionError):
        JobStore(db)


def test_concurrent_migration_two_processes(tmp_path):
    """Two simultaneous first-opens serialize on BEGIN IMMEDIATE (file-level race).

    Separate connections (as separate processes would hold) contend for the
    write lock behind a barrier; the busy timeout retries the loser past the
    winner's commit, so both openers land on user_version 1 exactly once.
    """
    from concurrent.futures import ThreadPoolExecutor

    db = tmp_path / "jobs.sqlite3"
    _write_v0_db(db)
    barrier = threading.Barrier(2)
    errors: list[BaseException] = []

    def opener() -> None:
        try:
            barrier.wait(timeout=30)
            JobStore(db)
        except BaseException as exc:  # noqa: BLE001 - collected and re-raised below
            errors.append(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: opener(), range(2)))
    assert not errors
    with sqlite3.connect(str(db)) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
    assert JobStore(db).get("job_" + "a" * 16) is not None


# ---------------------------------------------------------- claim order (D-06)
def test_claim_next_orders_by_priority_then_fifo(store):
    store.submit("feature_extraction", "s", "k-low1", {}, priority=0)
    store.submit("inference", "s", "k-high", {}, priority=10)
    store.submit("feature_extraction", "s", "k-low2", {}, priority=0)
    store.submit("insight_followup", "s", "k-high2", {}, priority=20)
    assert [job.dedup_key for job in (store.claim_next() for _ in range(4))] == [
        "k-high2",
        "k-high",
        "k-low1",
        "k-low2",
    ]
    assert store.claim_next() is None


def test_equal_priority_claim_stays_fifo(store):
    first, _ = store.submit("inference", "s", "k-a", {})
    second, _ = store.submit("inference", "s", "k-b", {})
    assert store.claim_next().job_id == first.job_id
    assert store.claim_next().job_id == second.job_id


def test_claim_next_min_priority_filters(store):
    store.submit("feature_extraction", "s", "k-low", {}, priority=0)
    high, _ = store.submit("insight_report", "s", "k-high", {}, priority=10)
    assert store.claim_next(min_priority=YIELD_MIN_PRIORITY).job_id == high.job_id
    assert store.claim_next(min_priority=YIELD_MIN_PRIORITY) is None
    # The low-priority job is still queued and claimable without the floor.
    assert store.claim_next().dedup_key == "k-low"


def test_claim_next_job_types_filter(store):
    store.submit("feature_extraction", "s", "k-fe", {}, priority=0)
    pdf, _ = store.submit("report_pdf", "s", "k-pdf", {}, priority=10)
    assert store.claim_next(("report_pdf",)).job_id == pdf.job_id
    assert store.claim_next(("report_pdf",)) is None
    assert store.claim_next(("feature_extraction",)).dedup_key == "k-fe"
    assert store.claim_next(()) is None


def test_requeue_keeps_fifo_position(store):
    store.submit("feature_extraction", "s", "k-low1", {}, priority=0)
    store.submit("insight_report", "s", "k-high", {}, priority=10)
    store.submit("feature_extraction", "s", "k-low2", {}, priority=0)
    low1 = store.claim_next()
    assert low1.dedup_key == "k-high"  # priority 10 first
    running = store.claim_next()
    assert running.dedup_key == "k-low1"
    before = store.get(running.job_id)
    assert store.requeue(running.job_id, "deferred to a higher-priority job") is True
    after = store.get(running.job_id)
    assert after.status == STATUS_QUEUED and after.stage == "queued"
    assert after.worker_pid is None and after.started_at is None
    assert after.created_at == before.created_at  # FIFO position kept
    assert after.message == "deferred to a higher-priority job"
    assert store.requeue(running.job_id, "again") is False  # no longer running
    # k-high is still running; the requeued job kept its FIFO slot ahead of k-low2.
    assert [job.dedup_key for job in (store.claim_next() for _ in range(2))] == [
        "k-low1",
        "k-low2",
    ]
    assert store.claim_next() is None


def test_active_jobs_and_count_by_status(store):
    store.submit("feature_extraction", "s", "k-a", {}, priority=0)
    store.submit("insight_followup", "s", "k-b", {}, priority=20)
    store.submit("report_pdf", "s", "k-c", {}, priority=10)
    store.claim_next()  # k-b runs (priority 20)
    assert store.count_by_status() == {"queued": 2, "running": 1}
    assert store.count_by_status(("report_pdf",)) == {"queued": 1, "running": 0}
    assert store.count_by_status(()) == {"queued": 0, "running": 0}
    gpu = store.active_jobs(kinds_for_lane("gpu"), min_priority=YIELD_MIN_PRIORITY)
    assert [job.dedup_key for job in gpu] == ["k-b"]
    queued_only = store.active_jobs(statuses=(STATUS_QUEUED,))
    assert {job.dedup_key for job in queued_only} == {"k-a", "k-c"}
    assert store.active_jobs(()) == []


def test_public_dict_carries_priority(store):
    job, _ = store.submit("insight_followup", "s", "k-p", {}, priority=20)
    assert job.priority == 20
    assert store.get(job.job_id).priority == 20
    assert job.public_dict()["priority"] == 20
    assert "spec" not in job.public_dict() and "worker_pid" not in job.public_dict()


# --------------------------------------------------------------- lease races
def _write_sidecar(lock: Path, *, holder_id: str, pid: int) -> None:
    import json
    import os

    payload = {
        "schema": "gpu-lease-holder/1",
        "holder_kind": "job",
        "holder_id": holder_id,
        "pid": pid,
        "purpose": "stale-test",
        "job_type": "inference",
        "acquired_at": "2026-01-01T00:00:00.000000Z",
        "updated_at": "2026-01-01T00:00:00.000000Z",
        "progress": None,
        "hostname": "test",
        "proc_start_ticks": None,
    }
    sidecar = lock.with_name(lock.name + ".json")
    tmp = sidecar.with_name(f"{sidecar.name}.tmp")
    tmp.write_text(json.dumps(payload), encoding="utf-8")
    os.replace(tmp, sidecar)


def test_stale_sidecar_never_blocks_takeover(tmp_path):
    """A dead-pid sidecar reads as no holder; a new holder overwrites it."""
    lock = tmp_path / "gpu.lock"
    _write_sidecar(lock, holder_id="dead-job", pid=2**30)
    assert read_holder(lock) is None
    lease = GpuLease(lock, holder_kind="job", holder_id="new-job", purpose="inference")
    lease.acquire(timeout_s=0)
    try:
        holder = read_holder(lock)
        assert holder is not None and holder.holder_id == "new-job"
    finally:
        lease.release()
    assert read_holder(lock) is None


def test_sidecar_cleared_before_flock_release_race(tmp_path):
    """A's release never deletes B's sidecar (cleared while holding the flock, own pid+id only)."""
    lock = tmp_path / "gpu.lock"
    lease_a = GpuLease(lock, holder_kind="job", holder_id="job-a", purpose="inference")
    lease_a.acquire(timeout_s=0)
    try:
        _write_sidecar(lock, holder_id="job-b", pid=2**30 + 7)
        lease_a.release()
        # B's sidecar survived A's release; the flock itself was released.
        assert read_holder(lock) is None  # B's pid is dead, so no *live* holder
        assert (lock.with_name(lock.name + ".json")).exists()
        lease_b = GpuLease(lock, holder_kind="job", holder_id="job-b-live", purpose="inference")
        lease_b.acquire(timeout_s=5)
        try:
            assert read_holder(lock).holder_id == "job-b-live"
        finally:
            lease_b.release()
    finally:
        if lease_a.held:
            lease_a.release()


def test_lease_handoff_to_waiter(tmp_path):
    """A live handoff: B waits, A releases, B's sidecar is B's own."""
    lock = tmp_path / "gpu.lock"
    lease_a = GpuLease(lock, holder_kind="job", holder_id="job-a", purpose="inference")
    lease_a.acquire(timeout_s=0)
    acquired: list[str] = []

    def waiter() -> None:
        lease_b = GpuLease(lock, holder_kind="job", holder_id="job-b", purpose="inference")
        lease_b.acquire(timeout_s=30)
        try:
            acquired.append(read_holder(lock).holder_id)
            time.sleep(0.05)
        finally:
            lease_b.release()

    thread = threading.Thread(target=waiter)
    thread.start()
    time.sleep(0.3)
    lease_a.release()
    thread.join(timeout=30)
    assert acquired == ["job-b"]
    assert read_holder(lock) is None


def test_lease_race_single_winner(tmp_path):
    """Four contenders, one occupant at a time (mutual exclusion)."""
    lock = tmp_path / "gpu.lock"
    current = 0
    peak = 0
    guard = threading.Lock()
    total = 0
    errors: list[BaseException] = []

    def contender(index: int) -> None:
        nonlocal current, peak, total
        try:
            lease = GpuLease(lock, holder_kind="job", holder_id=f"job-{index}", purpose="race")
            lease.acquire(timeout_s=60)
            try:
                with guard:
                    current += 1
                    peak = max(peak, current)
                time.sleep(0.02)
                with guard:
                    current -= 1
                    total += 1
            finally:
                lease.release()
        except BaseException as exc:  # noqa: BLE001 - collected below
            errors.append(exc)

    threads = [threading.Thread(target=contender, args=(i,)) for i in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=120)
    assert not errors
    assert total == 4 and peak == 1


def test_lease_wait_timeout_fails_gpu_busy(tmp_path):
    """Lease timeout expiry maps to gpu_busy (SVC-02/boundary)."""
    lock = tmp_path / "gpu.lock"
    holder = GpuLease(lock, holder_kind="cli", holder_id="batch-1", purpose="prepare_features")
    holder.acquire(timeout_s=0)
    try:
        waiter = GpuLease(lock, holder_kind="job", holder_id="job-x", purpose="inference")
        started = time.monotonic()
        with pytest.raises(GpuBusyError) as exc_info:
            waiter.acquire(timeout_s=0.5)
        assert time.monotonic() - started >= 0.5
        assert exc_info.value.reason == "lease_timeout"
        assert classify_error(exc_info.value) == ("gpu_busy", str(exc_info.value))
    finally:
        holder.release()


# ------------------------------------------------------- R-26 unload order (D-14)
def _submit_claimed_feature_job(store: JobStore, **spec_extra):
    spec = {"slide_id": "s", "extraction": {"device": "cuda"}, **spec_extra}
    store.submit("feature_extraction", "s", "k-fe", spec)
    return store.claim_next()


def test_cuda_kind_order_unload_headroom_runner(monkeypatch, tmp_path):
    """Unload, then headroom, then the runner (R-26)."""
    from wsi_ai.runtime import gpu_lease as lease_module

    calls: list[str] = []

    def fake_unload(host, **kwargs):
        calls.append("unload")
        return UnloadReport(host or "http://127.0.0.1:9", True, (), (), (), (), 0.0)

    def fake_headroom(required_bytes=0, **kwargs):
        calls.append("headroom")
        return None

    def fake_runner(spec, progress):
        calls.append("runner")
        return {"ok": True}

    monkeypatch.setattr(lease_module, "unload_ollama_models", fake_unload)
    monkeypatch.setattr(lease_module, "check_cuda_headroom", fake_headroom)
    monkeypatch.setattr(analysis_worker, "run_job", fake_runner)
    store = JobStore(tmp_path / "jobs.sqlite3")
    job = _submit_claimed_feature_job(store)
    kind = get_job_kind("feature_extraction")
    result = analysis_worker._run_with_lease(store, job, kind, lambda *a: None, tmp_path / "gpu.lock")
    assert result == {"ok": True}
    assert calls == ["unload", "headroom", "runner"]
    assert read_holder(tmp_path / "gpu.lock") is None  # lease released


def test_headroom_failure_skips_runner_and_fails_gpu_busy(monkeypatch, tmp_path):
    """Short headroom raises gpu_busy before any runner CUDA init."""
    from wsi_ai.runtime import gpu_lease as lease_module

    calls: list[str] = []

    def fake_unload(host, **kwargs):
        calls.append("unload")
        return UnloadReport(host or "http://127.0.0.1:9", True, (), (), (), (), 0.0)

    def fake_headroom(required_bytes=0, **kwargs):
        calls.append("headroom")
        raise GpuBusyError("GPU busy: test shortfall.", reason="insufficient_vram")

    def fake_runner(spec, progress):
        calls.append("runner")
        return {"ok": True}

    monkeypatch.setattr(lease_module, "unload_ollama_models", fake_unload)
    monkeypatch.setattr(lease_module, "check_cuda_headroom", fake_headroom)
    monkeypatch.setattr(analysis_worker, "run_job", fake_runner)
    store = JobStore(tmp_path / "jobs.sqlite3")
    job = _submit_claimed_feature_job(store)
    kind = get_job_kind("feature_extraction")
    with pytest.raises(GpuBusyError):
        analysis_worker._run_with_lease(store, job, kind, lambda *a: None, tmp_path / "gpu.lock")
    assert calls == ["unload", "headroom"]  # the runner never ran


def test_headroom_failure_leaves_cuda_uninitialised(tmp_path):
    """Fresh-process proof: after a headroom refusal no CUDA context exists.

    Runs in a subprocess so ``torch.cuda.is_initialized()`` starts False (the
    session suite may initialise CUDA elsewhere).
    """
    import subprocess
    import sys
    import textwrap

    script = textwrap.dedent(
        """
        from pathlib import Path
        from wsi_ai.runtime import gpu_lease as lease_module
        from wsi_ai.runtime.gpu_lease import GpuBusyError, UnloadReport
        from wsi_ai.workers import analysis_worker
        from wsi_ai.workers.job_store import JobStore
        from wsi_ai.workers.job_kinds import get_job_kind

        tmp = Path(r"@@TMP@@")
        store = JobStore(tmp / "jobs.sqlite3")
        store.submit("feature_extraction", "s", "k-fe", {"extraction": {"device": "cuda"}})
        job = store.claim_next()
        calls = []
        lease_module.unload_ollama_models = lambda host, **kw: (
            calls.append("unload"),
            UnloadReport(host, True, (), (), (), (), 0.0),
        )[1]
        def raiser(required_bytes=0, **kw):
            calls.append("headroom")
            raise GpuBusyError("GPU busy: test shortfall.", reason="insufficient_vram")
        lease_module.check_cuda_headroom = raiser
        analysis_worker.run_job = lambda spec, progress: calls.append("runner") or {}
        try:
            analysis_worker._run_with_lease(
                store, job, get_job_kind("feature_extraction"), lambda *a: None, tmp / "gpu.lock")
        except GpuBusyError:
            pass
        else:
            raise AssertionError("expected GpuBusyError")
        assert calls == ["unload", "headroom"], calls
        import torch
        assert not torch.cuda.is_initialized(), "a CUDA context was created before the refusal"
        print("OK")
        """
    ).replace("@@TMP@@", str(tmp_path))
    proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=180)
    assert proc.returncode == 0 and "OK" in proc.stdout, proc.stderr[-2000:]


def test_headroom_skipped_for_cpu_device(monkeypatch, tmp_path):
    """A CPU request still unloads Ollama but skips the VRAM check."""
    from wsi_ai.runtime import gpu_lease as lease_module

    calls: list[str] = []

    def fake_unload(host, **kwargs):
        calls.append("unload")
        return UnloadReport(host or "http://127.0.0.1:9", True, (), (), (), (), 0.0)

    def fake_headroom(required_bytes=0, **kwargs):
        calls.append("headroom")
        return None

    monkeypatch.setattr(lease_module, "unload_ollama_models", fake_unload)
    monkeypatch.setattr(lease_module, "check_cuda_headroom", fake_headroom)
    monkeypatch.setattr(analysis_worker, "run_job", lambda spec, progress: {"ok": True})
    store = JobStore(tmp_path / "jobs.sqlite3")
    store.submit("feature_extraction", "s", "k-fe", {"extraction": {"device": "cpu"}})
    job = store.claim_next()
    analysis_worker._run_with_lease(
        store, job, get_job_kind("feature_extraction"), lambda *a: None, tmp_path / "gpu.lock"
    )
    assert calls == ["unload"]


def test_unreachable_ollama_continues_without_unload(monkeypatch, tmp_path, caplog):
    """Nothing loaded means nothing to unload: log and continue (D-14)."""
    from wsi_ai.runtime import gpu_lease as lease_module

    def fake_unload(host, **kwargs):
        return UnloadReport(host or "http://127.0.0.1:9", False, (), (), (), (), 0.0)

    monkeypatch.setattr(lease_module, "unload_ollama_models", fake_unload)
    monkeypatch.setattr(analysis_worker, "run_job", lambda spec, progress: {"ok": True})
    store = JobStore(tmp_path / "jobs.sqlite3")
    store.submit("feature_extraction", "s", "k-fe", {"extraction": {"device": "cpu"}})
    job = store.claim_next()
    with caplog.at_level(logging.INFO, logger="wsi_ai.worker"):
        result = analysis_worker._run_with_lease(
            store, job, get_job_kind("feature_extraction"), lambda *a: None, tmp_path / "gpu.lock"
        )
    assert result == {"ok": True}
    assert "ollama_unreachable_skip_unload" in caplog.text


# ------------------------------------------------- low-priority deferral (D-13)
def test_low_priority_defers_to_high_priority_waiter(tmp_path, caplog):
    """A batch job waiting behind a live CLI holder requeues when a follow-up waits."""
    from wsi_ai.runtime.gpu_lease import GpuLease

    jobs_dir = tmp_path / "jobs"
    jobs_dir.mkdir()
    db = jobs_dir / "jobs.sqlite3"
    lock = jobs_dir / "gpu.lock"
    store = JobStore(db)
    # Note: the store is lane-agnostic; production passes kind.priority at
    # submit time (JobService, Task 3), so tests pass it explicitly here.
    store.submit("feature_extraction", "s", "k-low", {"extraction": {"device": "cpu"}}, priority=0)
    low = store.claim_next()
    created_at = store.get(low.job_id).created_at
    store.submit("insight_followup", "s", "k-high", {}, priority=20)
    holder = GpuLease(lock, holder_kind="cli", holder_id="batch-1", purpose="prepare_features")
    holder.acquire(timeout_s=0)
    try:
        with caplog.at_level(logging.INFO, logger="wsi_ai.worker"):
            rc = analysis_worker.main(["--db", str(db), "--job-id", low.job_id])
    finally:
        holder.release()
    assert rc == 0
    row = store.get(low.job_id)
    assert row.status == STATUS_QUEUED  # requeued, kept its FIFO position
    assert row.created_at == created_at
    assert "job_deferred" in caplog.text


def test_high_priority_job_does_not_defer(monkeypatch, tmp_path):
    """A follow-up behind a live CLI holder waits out the lease (never requeues)."""
    from wsi_ai.runtime.gpu_lease import GpuLease

    jobs_dir = tmp_path / "jobs"
    jobs_dir.mkdir()
    db = jobs_dir / "jobs.sqlite3"
    lock = jobs_dir / "gpu.lock"
    store = JobStore(db)
    store.submit(
        "insight_followup", "s", "k-high",
        {"extraction": {"device": "cpu"}, "ollama_host": "http://127.0.0.1:9"},
        priority=20,
    )
    high = store.claim_next()
    store.submit("insight_report", "s", "k-other", {}, priority=10)
    monkeypatch.setattr(analysis_worker, "run_job", lambda spec, progress: {"ok": True})
    holder = GpuLease(lock, holder_kind="cli", holder_id="batch-2", purpose="prepare_features")
    holder.acquire(timeout_s=0)
    outcome: list = []

    def waiter() -> None:
        try:
            outcome.append(
                analysis_worker.main(["--db", str(db), "--job-id", high.job_id])
            )
        except BaseException as exc:  # noqa: BLE001 - surfaced below
            outcome.append(exc)

    thread = threading.Thread(target=waiter)
    thread.start()
    time.sleep(0.6)  # on_wait fired repeatedly; a deferral would have requeued by now
    mid = store.get(high.job_id)
    holder.release()
    thread.join(timeout=60)
    assert outcome == [0]
    assert mid.status == STATUS_RUNNING  # never requeued while waiting
    assert store.get(high.job_id).status == "completed"


def test_waiting_gpu_progress_with_null_holder_progress():
    """Null holder progress renders the bare line and never compares (D-12)."""
    from wsi_ai.runtime.gpu_lease import LeaseHolder

    assert (
        analysis_worker._waiting_gpu_message(None) == "GPU in use: unknown holder"
    )
    null_progress = LeaseHolder(
        holder_kind="cli", holder_id="b", pid=1, purpose="prepare_features",
        job_type=None, acquired_at="", updated_at="", progress=None,
        hostname="", proc_start_ticks=None,
    )
    assert (
        analysis_worker._waiting_gpu_message(null_progress) == "GPU in use: prepare_features"
    )
    with_progress = LeaseHolder(
        holder_kind="cli", holder_id="b", pid=1, purpose="prepare_features",
        job_type=None, acquired_at="", updated_at="",
        progress={"done": 3, "total": 150}, hostname="", proc_start_ticks=None,
    )
    assert (
        analysis_worker._waiting_gpu_message(with_progress)
        == "GPU in use: prepare_features (3/150)"
    )


# ------------------------------------------------- classification (D-10, D-11)
def test_error_code_attribute_mapping():
    """An error_code in KNOWN_ERROR_CODES maps with its reason (D-10 step 1)."""
    err = RuntimeError("some detail")
    err.error_code = "index_unavailable"  # noqa: B018 - attribute protocol, not comparison
    err.reason = "index_missing"
    assert classify_error(err) == ("index_unavailable", "index_missing")
    assert classify_error(err, torch_free=True) == (
        "index_unavailable",
        PUBLIC_MESSAGES["index_unavailable"],
    )


def test_unknown_error_code_attr_falls_through():
    err = RuntimeError("detail")
    err.error_code = "not_a_real_code"  # noqa: B018
    assert classify_error(err)[0] == "internal_error"


def test_generation_mapper_only_when_imported(monkeypatch):
    """The generation mapper never imports: absent module stays absent (D-10 step 2)."""
    from wsi_ai.generation.errors import LLMTimeoutError

    err = LLMTimeoutError("too slow")
    assert classify_error(err)[0] == "llm_timeout"
    assert classify_error(err, torch_free=True)[1] == PUBLIC_MESSAGES["llm_timeout"]
    monkeypatch.delitem(sys.modules, "wsi_ai.generation.errors")
    assert classify_error(ValueError("plain"))[0] == "internal_error"
    assert "wsi_ai.generation.errors" not in sys.modules


def test_legacy_table_uses_imported_modules_only(monkeypatch):
    from wsi_ai.features.encoder import EncoderUnavailableError

    err = EncoderUnavailableError("weights missing")
    assert classify_error(err) == ("encoder_unavailable", "weights missing")
    monkeypatch.delitem(sys.modules, "wsi_ai.features.encoder")
    assert classify_error(err)[0] == "internal_error"


def test_legacy_codes_frozen():
    """The 16 legacy codes map exactly as before (code and message)."""
    import openslide
    from wsi_ai.features.encoder import EncoderUnavailableError
    from wsi_ai.features.encoder_specs import UnknownEncoderError
    from wsi_ai.features.extractor import EmptyManifestError, ExtractionOOMError, StaleManifestError
    from wsi_ai.features.feature_store import FeatureCacheBusyError, FeatureCacheError
    from wsi_ai.imaging.patch_manifest import PatchManifestError
    from wsi_ai.models.abmil import EmptyBagError
    from wsi_ai.models.checkpoint import CheckpointError, IncompatibleCheckpointError
    from wsi_ai.models.model_registry import ModelNotFoundError
    from wsi_ai.runtime.device import DeviceUnavailableError, PrecisionError

    cases = [
        (EncoderUnavailableError("w1"), "encoder_unavailable"),
        (UnknownEncoderError("w2"), "encoder_unavailable"),
        (ModelNotFoundError("m1"), "model_unavailable"),
        (IncompatibleCheckpointError("m2"), "incompatible_model"),
        (CheckpointError("m3"), "invalid_checkpoint"),
        (StaleManifestError("p1"), "stale_patch_manifest"),
        (EmptyManifestError("p2"), "empty_patch_manifest"),
        (PatchManifestError("p3"), "invalid_patch_manifest"),
        (ExtractionOOMError("o1"), "cuda_out_of_memory"),
        (DeviceUnavailableError("d1"), "device_unavailable"),
        (PrecisionError("d2"), "invalid_precision"),
        (FeatureCacheBusyError("f1"), "feature_cache_busy"),
        (FeatureCacheError("f2"), "feature_cache_error"),
        (EmptyBagError("b1"), "empty_bag"),
        (openslide.OpenSlideError("s1"), "slide_unavailable_placeholder"),
        (FileNotFoundError("gone"), "file_unavailable"),
    ]
    for exc, code in cases:
        if code == "slide_unavailable_placeholder":
            # The openslide message is fixed (never the raw binding text).
            assert classify_error(exc) == (
                "slide_unreadable",
                "The slide file could not be read by OpenSlide.",
            )
        elif isinstance(exc, (FileNotFoundError, PermissionError)):
            # The file message is fixed (never the missing path).
            assert classify_error(exc) == (
                "file_unavailable",
                "A required file is missing or unreadable.",
            )
        else:
            # Legacy contract: the code plus the exception's own text, verbatim.
            assert classify_error(exc) == (code, str(exc)), exc
    assert classify_error(RuntimeError("zzz")) == (
        "internal_error",
        "Unexpected worker error (RuntimeError); see the worker log.",
    )
    assert LEGACY_ERROR_CODES <= KNOWN_ERROR_CODES
    assert set(KNOWN_ERROR_CODES) <= set(PUBLIC_MESSAGES)


def test_classify_unknown_error_hides_details_torch_free():
    """Torch-free kinds serve the fixed message even for unknown errors."""
    code, message = classify_error(RuntimeError("raw LLM text must not leak"), torch_free=True)
    assert (code, message) == ("internal_error", PUBLIC_MESSAGES["internal_error"])


def test_none_safe_progress(store):
    """ThrottledProgress accepts None done/total plus a message (D-12)."""
    job, _ = store.submit("inference", "s", "k-n", {})
    claimed = store.claim_next()
    progress = analysis_worker.ThrottledProgress(store, claimed.job_id)
    progress("waiting_gpu", None, None, "GPU in use: prepare_features")
    progress("loading_model", None, None)
    progress("generating", 12, None, "attempt 1/2")
    row = store.get(claimed.job_id)
    assert row.stage == "generating" and row.progress_done == 12 and row.progress_total is None


# ------------------------------------------------- dispatch and torch-free (D-09)
def test_run_job_injects_job_id_and_keeps_spec(monkeypatch, store):
    """Registry dispatch injects _job_id; the stored spec_json is unchanged."""
    from wsi_ai.workers.job_kinds import JOB_KINDS, JobKind

    seen: dict = {}

    def fake_runner(spec, progress):
        seen.update(spec)
        return {"ok": True}

    monkeypatch.setitem(
        JOB_KINDS,
        "insight_report",
        JobKind(
            name="insight_report", lane="gpu", priority=10, scope="slide",
            holds_gpu_lease=True, unloads_ollama=False, torch_free=True,
            runner="fake_arbitration_module:run_fake",
        ),
    )
    monkeypatch.setitem(sys.modules, "fake_arbitration_module", type("M", (), {"run_fake": staticmethod(fake_runner)})())
    store.submit("insight_report", "s", "k-inject", {"question": "q"})
    job = store.claim_next()
    assert "_job_id" not in job.spec  # stored spec unchanged
    assert analysis_worker.run_job(job, lambda *a: None) == {"ok": True}
    assert seen["_job_id"] == job.job_id and seen["question"] == "q"


def test_run_job_unknown_kind_fails_with_code(store):
    from wsi_ai.workers.errors import UnknownJobKindError

    store.submit("no_such_kind", "s", "k-unk", {})
    job = store.claim_next()
    with pytest.raises(UnknownJobKindError):
        analysis_worker.run_job(job, lambda *a: None)


def test_report_pdf_honest_refusal(store):
    """The Phase 15 runner is absent: an honest refusal, never an import crash."""
    from wsi_ai.workers.errors import ReportRendererUnavailableError

    store.submit("report_pdf", "s", "k-pdf", {})
    job = store.claim_next()
    with pytest.raises(ReportRendererUnavailableError) as exc_info:
        analysis_worker.run_job(job, lambda *a: None)
    assert exc_info.value.error_code == "report_renderer_unavailable"
    assert classify_error(exc_info.value, torch_free=True) == (
        "report_renderer_unavailable",
        PUBLIC_MESSAGES["report_renderer_unavailable"],
    )


def test_torch_free_kinds_finish_without_torch():
    """Torch-free dispatch plus classification in a clean subprocess (D-10)."""
    import subprocess
    import sys
    import textwrap

    script = textwrap.dedent(
        """
        import sys
        from types import SimpleNamespace
        from wsi_ai.workers import analysis_worker
        from wsi_ai.workers.errors import ReportRendererUnavailableError, UnknownJobKindError

        record = SimpleNamespace(job_type="report_pdf", job_id="job_1234567890abcd", spec={})
        try:
            analysis_worker.run_job(record, lambda *a: None)
        except ReportRendererUnavailableError as exc:
            assert exc.error_code == "report_renderer_unavailable"
        else:
            raise AssertionError("expected ReportRendererUnavailableError")
        record2 = SimpleNamespace(job_type="nope", job_id="job_1234567890abcd", spec={})
        try:
            analysis_worker.run_job(record2, lambda *a: None)
        except UnknownJobKindError as exc:
            code, message = analysis_worker.classify_error(exc, torch_free=True)
            assert code == "unknown_job_kind", code
        else:
            raise AssertionError("expected UnknownJobKindError")
        heavy = [m for m in ("torch", "torchvision", "timm", "qdrant_client",
                             "weasyprint", "transformers", "safetensors.torch")
                 if m in sys.modules]
        assert not heavy, heavy
        print("OK")
        """
    )
    proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=180)
    assert proc.returncode == 0 and "OK" in proc.stdout, proc.stderr[-2000:]
