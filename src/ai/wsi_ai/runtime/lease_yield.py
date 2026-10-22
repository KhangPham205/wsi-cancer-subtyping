"""Cooperative GPU yield for batch CLIs at slide boundaries (D-16).

A batch CLI (``experiments/prepare_features.py``) holds the GPU lease across
many slides.  :class:`PriorityYielder` lets it hand the GPU to a queued
higher-priority job (priority >= ``min_priority``, default 10) and take the
lease back afterwards, in the ``on_release`` / release / poll / reacquire /
``on_reacquire`` order.  Stale queue rows — a ``running`` row without a live
worker pid, or a ``queued`` row without a fresh live dispatcher heartbeat —
never trigger a yield, so a follow-up left queued by a stopped backend
cannot stall a 150-slide batch.

Torch-free and stdlib-only: importing this module must not import torch.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from wsi_ai.runtime.filelock import pid_alive
from wsi_ai.workers.job_kinds import kinds_for_lane
from wsi_ai.workers.job_store import STATUS_QUEUED, STATUS_RUNNING, JobRecord, JobStore

#: Outcomes of :meth:`PriorityYielder.maybe_yield`.
OUTCOME_YIELDED = "yielded"
OUTCOME_SKIPPED = "skipped"

#: Skip reasons (the only three).
REASON_ALREADY_YIELDED = "already_yielded"
REASON_NO_LIVE_DISPATCHER = "no_live_dispatcher"
REASON_DEAD_WORKER = "dead_worker"

#: The dispatcher heartbeat schema written by the backend (D-07).
DISPATCHER_SCHEMA = "job-dispatcher/1"


@dataclass(frozen=True)
class YieldPolicy:
    """Yield thresholds (defaults per D-16)."""

    min_priority: int = 10
    poll_s: float = 1.0
    max_yield_s: float = 3600.0
    reacquire_timeout_s: float = 3600.0
    dispatcher_fresh_s: float = 10.0


@dataclass
class YieldEvent:
    """One slide-boundary outcome (``yields`` entries of the CLI summary)."""

    boundary: str
    outcome: str  # "yielded" | "skipped"
    reason: str | None  # None when yielded; one of the three skip reasons
    waited_job_ids: list[str] = field(default_factory=list)
    released_at: str | None = None
    reacquired_at: str | None = None
    timed_out: bool = False
    cli_reserved_bytes_after_release: int | None = None
    gpu_used_mib_after_release: int | None = None
    encoder_reload_s: float | None = None


def _now() -> str:
    # Second resolution: C strftime has no %f (it would emit a literal),
    # and the dispatcher freshness window (10 s) never needs microseconds.
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _parse_utc(value: Any) -> float | None:
    """Epoch seconds for a UTC ``...Z`` stamp, or None when unparsable."""
    import calendar
    import datetime

    if not isinstance(value, str):
        return None
    for parse in (
        lambda s: calendar.timegm(time.strptime(s, "%Y-%m-%dT%H:%M:%SZ")),
        lambda s: calendar.timegm(datetime.datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ").timetuple()),
    ):
        try:
            return float(parse(value))
        except ValueError:
            continue
    return None


def _dispatcher_live(jobs_db: Path, fresh_s: float, is_alive: Callable[..., bool]) -> bool:
    """A live dispatcher heartbeat: schema match, live pid, fresh timestamp."""
    try:
        raw = json.loads((jobs_db.parent / "dispatcher.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(raw, dict) or raw.get("schema") != DISPATCHER_SCHEMA:
        return False
    pid = raw.get("pid")
    if not isinstance(pid, int) or not is_alive(pid):
        return False
    updated = _parse_utc(raw.get("updated_at"))
    if updated is None:
        return False
    return abs(time.time() - updated) <= fresh_s


class PriorityYielder:
    """Yield a held lease to live high-priority gpu-lane jobs (D-16)."""

    def __init__(
        self,
        lease,
        jobs_db: Path | str | None,
        policy: YieldPolicy = YieldPolicy(),  # noqa: B008 - frozen dataclass default
        *,
        on_release: Callable[[], Mapping[str, Any] | None] | None = None,
        on_reacquire: Callable[[], float | None] | None = None,
        is_alive: Callable[..., bool] = pid_alive,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._lease = lease
        self._jobs_db = Path(jobs_db) if jobs_db is not None else None
        self._policy = policy
        self._on_release = on_release
        self._on_reacquire = on_reacquire
        self._is_alive = is_alive
        self._sleep = sleep
        self._clock = clock
        self.events: list[YieldEvent] = []
        self._yielded_to: set[str] = set()
        self._skip_logged: set[tuple[str, str]] = set()

    # ------------------------------------------------------------------ query
    def _store(self) -> JobStore | None:
        """The jobs DB, opened only if the file exists (never created here)."""
        if self._jobs_db is None or not self._jobs_db.is_file():
            return None
        return JobStore(self._jobs_db)

    def _live_dispatcher(self) -> bool:
        if self._jobs_db is None:
            return False
        return _dispatcher_live(self._jobs_db, self._policy.dispatcher_fresh_s, self._is_alive)

    def _classify(self) -> tuple[list[JobRecord], list[tuple[JobRecord, str]], list[JobRecord]]:
        """``(fresh, stale, live)``: unyielded live jobs, stale rows, all live jobs.

        ``fresh`` holds live jobs not yet yielded to; ``stale`` holds active
        rows filtered by the liveness rules with their skip reason; ``live``
        holds every live high-priority job including already-yielded ones.
        """
        store = self._store()
        if store is None:
            return [], [], []
        actives = store.active_jobs(kinds_for_lane("gpu"), min_priority=self._policy.min_priority)
        dispatcher_live = self._live_dispatcher()
        live: list[JobRecord] = []
        stale: list[tuple[JobRecord, str]] = []
        for job in actives:
            if job.status == STATUS_RUNNING:
                if job.worker_pid is not None:
                    if self._is_alive(job.worker_pid):
                        live.append(job)
                    else:
                        stale.append((job, REASON_DEAD_WORKER))
                elif dispatcher_live:
                    live.append(job)  # transient claim-to-launch window
                else:
                    stale.append((job, REASON_NO_LIVE_DISPATCHER))
            elif job.status == STATUS_QUEUED:
                if dispatcher_live:
                    live.append(job)
                else:
                    stale.append((job, REASON_NO_LIVE_DISPATCHER))
        fresh = [job for job in live if job.job_id not in self._yielded_to]
        return fresh, stale, live

    def pending(self) -> list[JobRecord]:
        """Live gpu-lane jobs at or above the threshold, not yet yielded to."""
        fresh, _, _ = self._classify()
        return fresh

    # ------------------------------------------------------------------ yield
    def maybe_yield(self, *, boundary: str) -> YieldEvent | None:
        """Release at a slide boundary when a fresh high-priority job waits.

        Returns the recorded event, or None when nothing is pending and no
        newly-stale row needs one recording (idle slides stay quiet).
        """
        fresh, stale, live = self._classify()
        if fresh:
            return self._do_yield(boundary, fresh)
        for job, reason in stale:
            if (job.job_id, reason) not in self._skip_logged:
                self._skip_logged.add((job.job_id, reason))
                event = YieldEvent(
                    boundary=boundary,
                    outcome=OUTCOME_SKIPPED,
                    reason=reason,
                    waited_job_ids=[job.job_id],
                )
                self.events.append(event)
                return event
        if live:
            # Live jobs remain but every one was already yielded to: record
            # the at-most-once skip at this boundary.
            event = YieldEvent(
                boundary=boundary,
                outcome=OUTCOME_SKIPPED,
                reason=REASON_ALREADY_YIELDED,
                waited_job_ids=[job.job_id for job in live],
            )
            self.events.append(event)
            return event
        return None

    def _do_yield(self, boundary: str, fresh: list[JobRecord]) -> YieldEvent:
        waited = [job.job_id for job in fresh]
        for job_id in waited:
            self._yielded_to.add(job_id)
        release_info: Mapping[str, Any] | None = None
        if self._on_release is not None:
            release_info = self._on_release()
        released_at = _now()
        self._lease.release()  # sidecar cleared first, inside the owner (D-02)
        info = dict(release_info) if release_info else {}
        start = self._clock()
        timed_out = False
        while True:
            # Wait until the waited jobs finish or vanish (a claimed waiter
            # is still live while it runs); brand-new arrivals yield at the
            # next slide boundary, never inside this wait.
            store = self._store()
            remaining = (
                [
                    job
                    for job in store.active_jobs(
                        kinds_for_lane("gpu"),
                        min_priority=self._policy.min_priority,
                    )
                    if job.job_id in self._yielded_to and job.is_active
                ]
                if store is not None
                else []
            )
            if not remaining:
                break
            if self._clock() - start >= self._policy.max_yield_s:
                timed_out = True
                break
            self._sleep(max(self._policy.poll_s, 0.0))
        self._lease.acquire(timeout_s=self._policy.reacquire_timeout_s)
        reacquired_at = _now()
        reload_s: float | None = None
        if self._on_reacquire is not None:
            reload_s = self._on_reacquire()
        event = YieldEvent(
            boundary=boundary,
            outcome=OUTCOME_YIELDED,
            reason=None,
            waited_job_ids=waited,
            released_at=released_at,
            reacquired_at=reacquired_at,
            timed_out=timed_out,
            cli_reserved_bytes_after_release=info.get("cli_reserved_bytes_after_release"),
            gpu_used_mib_after_release=info.get("gpu_used_mib_after_release"),
            encoder_reload_s=reload_s,
        )
        self.events.append(event)
        return event
