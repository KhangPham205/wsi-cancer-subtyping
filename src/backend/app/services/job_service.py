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

import logging
import os
import signal
import subprocess
import sys
import threading
from pathlib import Path
from typing import IO, Any

from wsi_ai.workers.analysis_worker import JOB_FEATURE_EXTRACTION
from wsi_ai.workers.job_store import STATUS_RUNNING, JobRecord, JobStore

logger = logging.getLogger(__name__)

DEFAULT_WORKER_COMMAND = [sys.executable, "-m", "wsi_ai.workers.analysis_worker"]


def pid_alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class JobService:
    def __init__(
        self,
        store: JobStore,
        logs_dir: Path,
        *,
        max_concurrent: int = 1,
        worker_command: list[str] | None = None,
        poll_interval: float = 0.5,
    ) -> None:
        self.store = store
        self.logs_dir = Path(logs_dir)
        self.max_concurrent = max(1, max_concurrent)
        self.worker_command = list(worker_command or DEFAULT_WORKER_COMMAND)
        self.poll_interval = poll_interval
        self._procs: dict[str, tuple[subprocess.Popen, IO[bytes]]] = {}
        self._orphans: dict[str, int] = {}
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        recovered = self.store.recover_interrupted(pid_alive)
        if recovered:
            logger.warning("Marked %d interrupted AI job(s) as failed: %s", len(recovered), recovered)
        for job in self.store.running_jobs():  # workers from a previous backend still alive
            if job.worker_pid:
                self._orphans[job.job_id] = job.worker_pid
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="ai-job-dispatcher", daemon=True)
        self._thread.start()
        logger.info("AI job dispatcher started (max_concurrent=%d).", self.max_concurrent)

    def stop(self, timeout: float = 10.0) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout)
            self._thread = None
        with self._lock:
            for job_id, (proc, log) in list(self._procs.items()):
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

    # ------------------------------------------------------------------ public API
    def submit(self, job_type: str, slide_id: str, dedup_key: str, spec: dict[str, Any]) -> tuple[JobRecord, bool]:
        record, created = self.store.submit(job_type, slide_id, dedup_key, spec)
        if created:
            self._wake.set()
        return record, created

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
        return self.store.latest_containing(feature_id, job_type=JOB_FEATURE_EXTRACTION)

    def list_jobs(self, slide_id: str | None = None, limit: int = 50) -> list[JobRecord]:
        return self.store.list_jobs(slide_id, limit)

    @property
    def active_worker_count(self) -> int:
        with self._lock:
            return len(self._procs) + len(self._orphans)

    # ------------------------------------------------------------------ dispatcher
    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._reap()
                self._dispatch()
            except Exception:  # keep the dispatcher alive; failures are per job
                logger.exception("AI job dispatcher iteration failed.")
            self._wake.wait(self.poll_interval)
            self._wake.clear()

    def _reap(self) -> None:
        with self._lock:
            for job_id, (proc, log) in list(self._procs.items()):
                code = proc.poll()
                if code is None:
                    continue
                log.close()
                del self._procs[job_id]
                self._fail_if_still_running(job_id, f"The worker process exited unexpectedly (exit code {code}).")
            for job_id, pid in list(self._orphans.items()):
                if not pid_alive(pid):
                    del self._orphans[job_id]
                    self._fail_if_still_running(job_id, "The worker process ended without reporting a result.")

    def _fail_if_still_running(self, job_id: str, message: str) -> None:
        record = self.store.get(job_id)
        if record is not None and record.status == STATUS_RUNNING:
            self.store.fail(job_id, "worker_crashed", message)

    def _dispatch(self) -> None:
        while not self._stop.is_set():
            with self._lock:
                if len(self._procs) + len(self._orphans) >= self.max_concurrent:
                    return
            job = self.store.claim_next()
            if job is None:
                return
            self._launch(job)

    def _launch(self, job: JobRecord) -> None:
        log_path = self.logs_dir / f"{job.job_id}.log"
        cmd = [*self.worker_command, "--db", str(self.store.db_path), "--job-id", job.job_id]
        log = open(log_path, "ab")
        try:
            proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        except OSError as exc:
            log.close()
            logger.error("Failed to launch worker for %s: %s", job.job_id, exc)
            self.store.fail(job.job_id, "worker_launch_failed", "The AI worker process could not be started.")
            return
        self.store.set_worker_pid(job.job_id, proc.pid)
        with self._lock:
            self._procs[job.job_id] = (proc, log)
        logger.info("Launched worker pid=%d for %s job %s.", proc.pid, job.job_type, job.job_id)
