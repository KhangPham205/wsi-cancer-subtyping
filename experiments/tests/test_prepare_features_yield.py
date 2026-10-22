"""Cooperative yield of the batch CLI at slide boundaries (14-01 D-16).

Priority-0 UI jobs never trigger a yield; a yield hands the GPU to the
higher-priority waiter (never a priority-0 waiter); stale rows without a
live pid or fresh dispatcher heartbeat never trigger one; the jobs DB is
never created by the yielder; CLI defaults never depend on the CWD.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

prepare_features = pytest.importorskip("prepare_features")
from wsi_ai.runtime.lease_yield import PriorityYielder, YieldPolicy  # noqa: E402

EXPERIMENTS = Path(__file__).resolve().parents[1]


def _write_dispatcher(jobs_db: Path, *, pid: int | None = None, updated_at: str | None = None) -> None:
    if pid is None:
        pid = os.getpid()
    if updated_at is None:
        updated_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    payload = {"schema": "job-dispatcher/1", "pid": pid, "started_at": updated_at, "updated_at": updated_at}
    (jobs_db.parent / "dispatcher.json").write_text(json.dumps(payload), encoding="utf-8")


def _store_with(db: Path, jobs: list[tuple[str, int]]) -> object:
    from wsi_ai.workers.job_store import JobStore

    store = JobStore(db)
    for index, (kind, priority) in enumerate(jobs):
        store.submit(kind, "s", f"k-{index}", {}, priority=priority)
    return store


def test_cli_default_lock_path_independent_of_cwd(tmp_path, monkeypatch):
    """The watched DB and lock defaults resolve identically from any CWD (R-25)."""
    from wsi_ai.runtime.paths import gpu_lock_path

    args = SimpleNamespace(jobs_db=None)
    expected_db = prepare_features._jobs_db_for(args)
    expected_lock = gpu_lock_path()
    assert expected_db.is_absolute() and expected_lock.is_absolute()
    for cwd in (EXPERIMENTS, EXPERIMENTS.parent, tmp_path):
        monkeypatch.chdir(cwd)
        assert prepare_features._jobs_db_for(args) == expected_db
        assert gpu_lock_path() == expected_lock


def test_missing_jobs_db_notes_and_continues(tmp_path, capsys):
    """No DB file: the missing-DB note prints and the DB is never created (D-16)."""
    from wsi_ai.runtime.gpu_lease import GpuLease

    lock = tmp_path / "gpu.lock"
    lease = GpuLease(lock, holder_kind="cli", holder_id="batch-test", purpose="prepare_features")
    lease.acquire(timeout_s=0)
    try:
        missing = tmp_path / "nope" / "jobs.sqlite3"
        args = SimpleNamespace(
            yield_to_jobs=True, jobs_db=missing, yield_min_priority=10,
            ollama_host="http://127.0.0.1:9", min_free_vram_gib=2.0,
        )
        session = SimpleNamespace(lease=lease)
        yielder = prepare_features._build_yielder(args, session, SimpleNamespace(), SimpleNamespace())
        assert yielder is None
        assert "jobs DB not found" in capsys.readouterr().out
        assert not missing.exists()  # never created
    finally:
        lease.release()


def test_priority_zero_never_triggers_yield(tmp_path):
    """A queued priority-0 job alone yields nothing (no event, no release)."""
    from wsi_ai.runtime.gpu_lease import GpuLease

    lock = tmp_path / "gpu.lock"
    db = tmp_path / "jobs.sqlite3"
    _store_with(db, [("feature_extraction", 0)])
    _write_dispatcher(db)
    lease = GpuLease(lock, holder_kind="cli", holder_id="batch-test", purpose="prepare_features")
    lease.acquire(timeout_s=0)
    try:
        yielder = PriorityYielder(lease, db, YieldPolicy(poll_s=0.01))
        assert yielder.pending() == []
        assert yielder.maybe_yield(boundary="slide 1/2") is None
        assert yielder.events == []
        assert lease.held  # never released
    finally:
        lease.release()


def test_yield_goes_to_high_priority_job_not_low_priority_waiter(tmp_path):
    """Pending holds only the high-priority waiter; the yield waits for it."""
    from wsi_ai.runtime.gpu_lease import GpuLease

    lock = tmp_path / "gpu.lock"
    db = tmp_path / "jobs.sqlite3"
    store = _store_with(db, [("feature_extraction", 0), ("insight_followup", 20)])
    _write_dispatcher(db)
    order: list[str] = []
    lease = GpuLease(lock, holder_kind="cli", holder_id="batch-test", purpose="prepare_features")
    lease.acquire(timeout_s=0)

    original_release = lease.release
    original_acquire = lease.acquire

    def tracked_release() -> None:
        order.append("release")
        original_release()

    def tracked_acquire(timeout_s: float = 0.0, **kwargs) -> object:
        order.append("acquire")
        return original_acquire(timeout_s, **kwargs)

    lease.release = tracked_release  # type: ignore[method-assign]
    lease.acquire = tracked_acquire  # type: ignore[method-assign]
    try:
        yielder = PriorityYielder(
            lease, db, YieldPolicy(poll_s=0.01, max_yield_s=5.0),
            on_release=lambda: order.append("on_release") or {},
            on_reacquire=lambda: order.append("on_reacquire") or 0.0,
        )
        pending = yielder.pending()
        assert [job.priority for job in pending] == [20]  # only the follow-up
        event = yielder.maybe_yield(boundary="slide 1/2")
        assert event is not None and event.outcome == "yielded"
        assert event.timed_out is True  # the waiter never finished in this test
        assert event.waited_job_ids != [] and yielder.pending() == []  # at-most-once per job
        assert order[:3] == ["on_release", "release", "acquire"]
        assert order[3] == "on_reacquire"
        assert event.boundary == "slide 1/2" and event.reason is None
    finally:
        if lease.held:
            lease.release()


def test_stale_rows_never_trigger_yield(tmp_path):
    """Queued rows without a live dispatcher record one skip, then silence (D-16)."""
    from wsi_ai.runtime.gpu_lease import GpuLease

    lock = tmp_path / "gpu.lock"
    db = tmp_path / "jobs.sqlite3"
    _store_with(db, [("insight_followup", 20)])  # no dispatcher heartbeat: stale
    lease = GpuLease(lock, holder_kind="cli", holder_id="batch-test", purpose="prepare_features")
    lease.acquire(timeout_s=0)
    try:
        yielder = PriorityYielder(lease, db, YieldPolicy(poll_s=0.01))
        assert yielder.pending() == []
        first = yielder.maybe_yield(boundary="slide 1/2")
        assert first is not None and first.outcome == "skipped"
        assert first.reason == "no_live_dispatcher"
        assert yielder.maybe_yield(boundary="slide 2/2") is None  # recorded once
        assert len(yielder.events) == 1
        assert lease.held
    finally:
        lease.release()


def test_priority_yielder_never_creates_jobs_db(tmp_path):
    """Pending on a missing DB is empty and creates nothing (SVC-02/empty)."""
    from wsi_ai.runtime.gpu_lease import GpuLease

    lock = tmp_path / "gpu.lock"
    missing = tmp_path / "jobs.sqlite3"
    lease = GpuLease(lock, holder_kind="cli", holder_id="batch-test", purpose="prepare_features")
    lease.acquire(timeout_s=0)
    try:
        yielder = PriorityYielder(lease, missing, YieldPolicy(poll_s=0.01))
        assert yielder.pending() == []
        assert yielder.maybe_yield(boundary="slide 1/1") is None
        assert not missing.exists()
    finally:
        lease.release()


def test_cli_yield_drop_reload_order(tmp_path):
    """The CLI hook order: drop, release, poll, reacquire, unload-headroom-reload (D-16)."""
    order: list[str] = []

    class FakeLease:
        def release(self) -> None:
            order.append("release")

        def acquire(self, timeout_s: float = 0.0, **kwargs) -> None:
            order.append("acquire")

    class FakeSlot:
        def drop(self) -> None:
            order.append("drop")

        def reload(self) -> list:
            order.append("reload")
            return []

    db = tmp_path / "jobs.sqlite3"
    _store_with(db, [("insight_report", 10)])
    _write_dispatcher(db)
    args = SimpleNamespace(
        yield_to_jobs=True, jobs_db=db, yield_min_priority=10,
        ollama_host="http://127.0.0.1:9", min_free_vram_gib=2.0,
    )
    session = SimpleNamespace(lease=FakeLease())
    device = SimpleNamespace(is_cuda=False)
    yielder = prepare_features._build_yielder(args, session, FakeSlot(), device)
    assert yielder is not None
    # The stub waiter never finishes on its own: complete it once the CLI
    # released, so the poll loop ends without the 3600 s production window.
    import threading

    from wsi_ai.workers.job_store import JobStore

    stop: list[bool] = []

    def finisher() -> None:
        while "release" not in order and not stop:
            time.sleep(0.01)
        if stop:
            return
        helper = JobStore(db)
        claimed = helper.claim_next()
        if claimed is not None:
            helper.complete(claimed.job_id, {})

    thread = threading.Thread(target=finisher)
    thread.start()
    try:
        event = yielder.maybe_yield(boundary="slide 1/1")
    finally:
        stop.append(True)
        thread.join(timeout=60)
    assert event is not None and event.outcome == "yielded"
    assert event.timed_out is False
    assert order[0] == "drop"
    assert order[1] == "release"
    assert order[2] == "acquire"
    assert "reload" in order and order.index("reload") > order.index("acquire")
    assert "cli_reserved_bytes_after_release" in event.__dict__
    assert "gpu_used_mib_after_release" in event.__dict__
    assert isinstance(event.encoder_reload_s, float)
