"""Background AI job dispatcher.

Feature extraction and inference never run in the FastAPI process. This
service persists jobs in the ``wsi_ai`` SQLite job store and runs each one in
a separate worker process (``python -m wsi_ai.workers.analysis_worker``) that
owns its own OpenSlide handles, model, and CUDA context.

* A daemon thread claims queued jobs FIFO while fewer than
  ``max_concurrent`` workers are alive (default 1: one GPU job at a time).
* A worker that exits without recording a result is marked failed.
* On startup, ``running`` jobs whose worker process is gone (backend restart,
  crash) are marked ``failed/interrupted``; still-alive orphan workers are
  tracked until they exit.
* On shutdown, running workers are terminated and their jobs marked failed.
"""

from __future__ import annotations

import json
import logging
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import IO, Any, Mapping

from wsi_ai.runtime.filelock import pid_alive
from wsi_ai.runtime.gpu_lease import read_holder
from wsi_ai.workers.errors import PUBLIC_MESSAGES
from wsi_ai.workers.job_kinds import (
    LANES,
    YIELD_MIN_PRIORITY,
    get_job_kind,
    kinds_for_lane,
    lane_of,
    validate_scope,
)
from wsi_ai.workers.job_store import STATUS_RUNNING, JobRecord, JobStore

logger = logging.getLogger(__name__)

DEFAULT_WORKER_COMMAND = [sys.executable, "-m", "wsi_ai.workers.analysis_worker"]

#: The dispatcher heartbeat schema plus file name (D-07; read by the yielder).
DISPATCHER_SCHEMA = "job-dispatcher/1"
DISPATCHER_FILENAME = "dispatcher.json"
_HEARTBEAT_INTERVAL_S = 2.0

#: Seconds a cancelled worker has to clean up after SIGTERM before its process group is killed.
_CANCEL_GRACE_S = 10.0

#: The only env switch that lets a worker open a synthetic-corpus index
#: (R-32/R-46, D-18). It travels only through the worker process
#: environment: set to ``"1"`` exactly when the backend's env-sourced
#: ``allow_synthetic_corpus`` is on, and any inherited value is removed
#: otherwise. It is never a job-spec field or a function keyword.
SYNTHETIC_CORPUS_ENV_VAR = "WSI_ALLOW_SYNTHETIC_CORPUS"


def _utc_now() -> str:
    import time as _time

    # Second resolution (C strftime has no %f); the heartbeat window is seconds.
    return _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime())


def _signal(pid: int, signum: int, *, group: bool = False) -> None:
    try:
        (os.killpg if group else os.kill)(pid, signum)
    except ProcessLookupError:
        pass


class JobService:
    def __init__(
        self,
        store: JobStore,
        logs_dir: Path,
        *,
        max_concurrent: int = 1,
        cpu_max_concurrent: int = 1,
        worker_command: list[str] | None = None,
        poll_interval: float = 0.5,
        gpu_lock_path: Path | None = None,
        yield_min_priority: int = YIELD_MIN_PRIORITY,
        worker_env: Mapping[str, str] | None = None,
    ) -> None:
        self.store = store
        self.logs_dir = Path(logs_dir)
        self.max_concurrent = max(1, max_concurrent)
        self.worker_command = list(worker_command or DEFAULT_WORKER_COMMAND)
        self.poll_interval = poll_interval
        self._lane_limits = {"gpu": max(1, max_concurrent), "cpu": max(1, cpu_max_concurrent)}
        self.gpu_lock_path = Path(gpu_lock_path) if gpu_lock_path is not None else (
            self.store.db_path.parent / "gpu.lock"
        )
        self.yield_min_priority = yield_min_priority
        # Extra environment for worker child processes (D-18). The
        # synthetic-corpus switch travels only here, never in a job spec.
        self.worker_env = dict(worker_env or {})
        self._procs: dict[str, tuple[subprocess.Popen, IO[bytes], str]] = {}
        self._orphans: dict[str, tuple[int, str]] = {}
        self._kill_at: dict[str, float] = {}  # cancelled workers: when to stop waiting for a clean exit
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._started_at: str | None = None
        self._last_heartbeat = 0.0

    # ------------------------------------------------------------------ lifecycle
    def _dispatcher_path(self) -> Path:
        return self.store.db_path.parent / DISPATCHER_FILENAME

    def _write_heartbeat(self, *, force: bool = False) -> None:
        import time as _time

        now = _time.monotonic()
        if not force and now - self._last_heartbeat < _HEARTBEAT_INTERVAL_S:
            return
        if self._started_at is None:
            self._started_at = _utc_now()
        payload = {
            "schema": DISPATCHER_SCHEMA,
            "pid": os.getpid(),
            "started_at": self._started_at,
            "updated_at": _utc_now(),
        }
        path = self._dispatcher_path()
        tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        try:
            tmp.write_text(json.dumps(payload), encoding="utf-8")
            os.replace(tmp, path)
            self._last_heartbeat = now
        except OSError:
            logger.warning("Dispatcher heartbeat write failed.", exc_info=True)
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass

    def _remove_heartbeat(self) -> None:
        path = self._dispatcher_path()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(raw, dict) and raw.get("pid") == os.getpid():
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass

    def _fail_unknown_kinds(self) -> None:
        """Fail queued jobs whose kind is not registered (D-07)."""
        for job in self.store.list_jobs(limit=10000):
            if job.status != "queued":
                continue
            try:
                get_job_kind(job.job_type)
            except ValueError:
                logger.warning("Failing queued job %s with unknown kind '%s'.", job.job_id, job.job_type)
                self.store.fail(job.job_id, "unknown_job_kind", PUBLIC_MESSAGES["unknown_job_kind"])

    def start(self) -> None:
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        recovered = self.store.recover_interrupted(pid_alive)
        if recovered:
            logger.warning("Marked %d interrupted AI job(s) as failed: %s", len(recovered), recovered)
        for job in self.store.running_jobs():  # workers from a previous backend still alive
            if job.worker_pid:
                self._orphans[job.job_id] = (job.worker_pid, self._lane_of(job.job_type))
        self._fail_unknown_kinds()
        self._stop.clear()
        self._write_heartbeat(force=True)
        self._thread = threading.Thread(target=self._loop, name="ai-job-dispatcher", daemon=True)
        self._thread.start()
        logger.info(
            "AI job dispatcher started (gpu=%d, cpu=%d).",
            self._lane_limits["gpu"], self._lane_limits["cpu"],
        )

    def stop(self, timeout: float = 10.0) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout)
            self._thread = None
        with self._lock:
            for job_id, (proc, log, _lane) in list(self._procs.items()):
                if proc.poll() is None:
                    proc.send_signal(signal.SIGTERM)
                    try:
                        proc.wait(timeout)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
                log.close()
                self.store.fail(job_id, "interrupted", "The job was interrupted because the backend shut down.")
            self._procs.clear()
        self._remove_heartbeat()  # only when the heartbeat pid is our own

    # ------------------------------------------------------------------ public API
    @staticmethod
    def _lane_of(job_type: str) -> str:
        return lane_of(job_type)

    def submit(self, job_type: str, slide_id: str, dedup_key: str, spec: dict[str, Any]) -> tuple[JobRecord, bool]:
        kind = get_job_kind(job_type)
        validate_scope(kind, slide_id)
        record, created = self.store.submit(job_type, slide_id, dedup_key, spec, priority=kind.priority)
        if created:
            self._wake.set()
        return record, created

    def cancel(self, job_id: str) -> JobRecord | None:
        """Cancel a queued or running job; a finished job is returned unchanged.

        The store decides first, so a job that completed in the meantime stays completed. A worker still using the lane
        keeps it until its process is gone (``_reap``), so the next job never competes with it for the GPU.
        """
        record, cancelled = self.store.cancel(job_id)
        if cancelled:
            self._terminate(job_id)
            self._wake.set()
        return record

    def slide_in_use(self, slide_id: str) -> bool:
        """An active job, or a worker still running for one: a cancelled worker can write until its process is gone."""
        if any(job.slide_id == slide_id for job in self.store.active_jobs()):
            return True
        with self._lock:
            tracked = [*self._procs, *self._orphans]
        return any((job := self.store.get(job_id)) is not None and job.slide_id == slide_id for job_id in tracked)

    def _terminate(self, job_id: str) -> None:
        with self._lock:
            tracked = self._procs.get(job_id)
            if tracked is not None:
                pid: int | None = tracked[0].pid if tracked[0].poll() is None else None
            else:
                pid = self._orphans[job_id][0] if job_id in self._orphans else None
            if pid is None or job_id in self._kill_at:
                return
            self._kill_at[job_id] = time.monotonic() + _CANCEL_GRACE_S
        _signal(pid, signal.SIGTERM)

    def _kill_overdue(self) -> None:
        now = time.monotonic()
        for job_id, deadline in list(self._kill_at.items()):
            tracked, orphan = self._procs.get(job_id), self._orphans.get(job_id)
            if tracked is None and orphan is None:
                del self._kill_at[job_id]
            elif now >= deadline:
                # Workers start their own session, so the group holds the data-loader processes too.
                _signal(tracked[0].pid if tracked is not None else orphan[0], signal.SIGKILL, group=True)

    def get(self, job_id: str) -> JobRecord | None:
        return self.store.get(job_id)

    def find_active(self, dedup_key: str) -> JobRecord | None:
        return self.store.find_active(dedup_key)

    def latest(self, dedup_key: str) -> JobRecord | None:
        return self.store.latest(dedup_key)

    def latest_for_feature(self, feature_id: str) -> JobRecord | None:
        """Newest feature-extraction job whose (possibly composite) dedup key contains ``feature_id`` (D-32).

        The caller validates ``feature_id`` against ``FEATURE_ID_PATTERN`` first.
        """
        return self.store.latest_containing(feature_id, job_type="feature_extraction")

    def list_jobs(self, slide_id: str | None = None, limit: int = 50) -> list[JobRecord]:
        return self.store.list_jobs(slide_id, limit)

    def active_count(self, lane: str) -> int:
        """Running workers plus tracked orphans on ``lane`` (D-07)."""
        with self._lock:
            return sum(1 for (_proc, _log, job_lane) in self._procs.values() if job_lane == lane) + sum(
                1 for (_pid, job_lane) in self._orphans.values() if job_lane == lane
            )

    @property
    def active_worker_count(self) -> int:
        with self._lock:
            return len(self._procs) + len(self._orphans)

    def _lane_running(self, lane: str) -> int:
        with self._lock:
            return sum(1 for (_proc, _log, job_lane) in self._procs.values() if job_lane == lane) + sum(
                1 for (_pid, job_lane) in self._orphans.values() if job_lane == lane
            )

    # ------------------------------------------------------------------ dispatcher
    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._reap()
                self._dispatch()
                self._write_heartbeat()
            except Exception:  # keep the dispatcher alive; failures are per job
                logger.exception("AI job dispatcher iteration failed.")
            self._wake.wait(self.poll_interval)
            self._wake.clear()

    def _reap(self) -> None:
        with self._lock:
            for job_id, (proc, log, _lane) in list(self._procs.items()):
                code = proc.poll()
                if code is None:
                    continue
                log.close()
                del self._procs[job_id]
                self._fail_if_still_running(job_id, f"The worker process exited unexpectedly (exit code {code}).")
            for job_id, (pid, _lane) in list(self._orphans.items()):
                if not pid_alive(pid):
                    del self._orphans[job_id]
                    self._fail_if_still_running(job_id, "The worker process ended without reporting a result.")
            self._kill_overdue()

    def _fail_if_still_running(self, job_id: str, message: str) -> None:
        record = self.store.get(job_id)
        if record is not None and record.status == STATUS_RUNNING:
            self.store.fail(job_id, "worker_crashed", message)

    def _dispatch(self) -> None:
        """Claim per lane (D-07): each lane runs at most its limit.

        No priority inversion: while a live ``cli`` holder owns the lease,
        the gpu lane claims only jobs at or above the yield threshold, so
        batch jobs stay queued and a follow-up can take the yielded lease.
        """
        for lane in LANES:
            while not self._stop.is_set():
                if self._lane_running(lane) >= self._lane_limits[lane]:
                    break
                min_priority = 0
                if lane == "gpu":
                    holder = read_holder(self.gpu_lock_path)
                    if holder is not None and holder.holder_kind == "cli":
                        min_priority = self.yield_min_priority
                job = self.store.claim_next(kinds_for_lane(lane), min_priority=min_priority)
                if job is None:
                    break
                self._launch(job, lane)

    def _child_env(self) -> dict[str, str]:
        """Worker process environment (D-18, R-46).

        The configured ``worker_env`` overrides the inherited environment,
        except the synthetic-corpus switch is set to ``"1"`` only when it is
        explicitly present in ``worker_env`` — any inherited value is removed
        otherwise, so a spec can never open a synthetic index.
        """
        env = dict(os.environ)
        env.update(self.worker_env)
        if SYNTHETIC_CORPUS_ENV_VAR not in self.worker_env:
            env.pop(SYNTHETIC_CORPUS_ENV_VAR, None)
        return env

    def _launch(self, job: JobRecord, lane: str) -> None:
        log_path = self.logs_dir / f"{job.job_id}.log"
        cmd = [*self.worker_command, "--db", str(self.store.db_path), "--job-id", job.job_id]
        log = open(log_path, "ab")
        try:
            proc = subprocess.Popen(
                cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
                env=self._child_env(),
            )
        except OSError as exc:
            log.close()
            logger.error("Failed to launch worker for %s: %s", job.job_id, exc)
            self.store.fail(job.job_id, "worker_launch_failed", "The AI worker process could not be started.")
            return
        self.store.set_worker_pid(job.job_id, proc.pid)
        with self._lock:
            self._procs[job.job_id] = (proc, log, lane)
        current = self.store.get(job.job_id)
        if current is not None and current.error_code == "cancelled":  # cancelled between the claim and the launch
            self._terminate(job.job_id)
        logger.info("Launched worker pid=%d for %s job %s on lane %s.", proc.pid, job.job_type, job.job_id, lane)
