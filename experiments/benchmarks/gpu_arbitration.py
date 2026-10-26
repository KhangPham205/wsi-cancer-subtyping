"""P6: GPU arbitration (Phase 17, D-45 P6, D-47, EVR-05). Measures the shipped lease-and-unload policy, and, only on
explicit user approval, the two comparison modes that are risky on the 4 GB GPU / 16 GB RAM development machine::

    --policy lease_unload   (a) the shipped R-02 policy; always runs, 3 repeats per sub-scenario
    --policy llm_cpu_only   (b) a direct ``num_gpu: 0`` Ollama call next to a GPU extraction job; opt-in, 1 repeat
    --policy none           (c) a torch encoder loaded without the lease while Qwen is resident; opt-in, 1 repeat

(a) has three sub-scenarios, each repeated ``--repeats`` times (default 3) on a fresh temporary store and a fresh in-process
application: ``insight_then_extraction`` (an insight job is running when a feature-extraction job is submitted),
``extraction_then_insight`` (the reverse order) and ``prepare_features_yield`` (a ``prepare_features.py --yield-to-jobs`` batch
over 2 development slides runs when a follow-up is submitted; the Phase 14 ``PriorityYielder`` hands the lease over at a slide
boundary). Every repeat records ``wait_ms``, ``unload_ms``, ``oom_events``, ``error_codes``, ``patches_per_s``,
``llm_tok_per_s``, ``tile_p95_ms`` and its ``outcome``. All three sub-scenarios live in ONE ``p6a`` record: each repeat row is
tagged with its ``sub_scenario`` and ``summary.by_metric`` holds ``<sub_scenario>.<metric>`` blocks (systems_summary accepts
exactly one record per P6 part).

Opt-in and guards (D-47, user actions 8 and 12; threats T-17-37-01..04):

* (b) runs only with ``--unsafe-cpu-llm`` AND a non-empty ``--user-approval-ref``; without the flag the record is
  ``"not run (risk)"``, with the flag but no reference the command exits 2. At the start MemAvailable >= 7 GiB AND SwapFree >=
  1.5 GiB are required, otherwise the record is ``"not run (insufficient RAM)"``. On EVERY 200 ms ``ResourceSampler`` sample,
  MemAvailable < 1.5 GiB OR SwapFree < 256 MiB (absolute thresholds, never a relative swap drop) sends SIGTERM to the Ollama
  runner process (the child of ``ollama serve``, found through ``/proc``), then a ``keep_alive: 0`` unload, then cancels the
  extraction job, once; the record says ``"aborted (memory)"`` and the trace is kept.
* (c) runs only with ``--unsafe-no-arbitration`` AND a non-empty ``--user-approval-ref``; otherwise ``"not run (risk)"``.
* Every repeat has a hard ``--timeout-s`` (default 1200 s = 20 minutes). A repeat that does not finish is recorded as a failure
  with the outcome ``hang``; GPU contention surfaces as the outcome ``gpu_busy`` or another error code, never as a crash.

The driver holds the ``eval_systems`` lease on the production ``gpu_lock_path()`` (``--gpu-lock`` overrides it for a dry run) for
the whole policy; the in-process application and every CLI a sub-scenario starts take their lease from the temporary store
(``<store>/jobs/gpu.lock``; a ``prepare_features.py`` child gets ``WSI_JOBS_DIR=<store>/jobs`` and ``--jobs-db``, the
``--gpu-lease`` flag of that CLI is a mode, not a path).

Output (``--run``: ``experiments/runs/<run>/systems/``; ``--systems-dir``: an absolute directory outside experiments/benchmarks)::

    gpu_arbitration.json            {schema, scenarios: {p6a_lease_unload | p6b_llm_cpu_only | p6c_none: systems-benchmark/1.0}}
    resource_trace_p6a|b|c.csv      the 200 ms trace of the policy
    p6_store/<sub_scenario>/rep<i>/ the retained temporary stores

Exit codes: 0 ok (a "not run" record is ok); 1 a repeat failed, hung or was aborted (the record is still written); 2 usage or
refused; 4 the GPU lease is busy; 5 internal error.

This script signals processes and unloads models when it runs for real: it is meant for 17-44 only, after the joint freeze.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import math
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:  # the sibling modules of experiments/benchmarks are imported by name (llm_latency.py does the same)
    sys.path.insert(0, str(HERE))

import report_e2e as e2e
import resource_sampler as rs
import viewer_responsiveness as vr
from app.main import create_app
from fastapi.testclient import TestClient
from wsi_ai.privacy import scan_public_payload
from wsi_ai.runtime import paths

FILE_SCHEMA = "gpu-arbitration/1.0"
POLICIES = ("lease_unload", "llm_cpu_only", "none")
#: Scenario names of the three P6 parts: they all start with ``p6`` and carry ``options.policy`` (systems_summary reads both).
SCENARIO_NAME = {"lease_unload": "p6a_lease_unload", "llm_cpu_only": "p6b_llm_cpu_only", "none": "p6c_none"}
TRACE_STEM = {"lease_unload": "p6a", "llm_cpu_only": "p6b", "none": "p6c"}
SUB_SCENARIOS: dict[str, tuple[str, ...]] = {
    "lease_unload": ("insight_then_extraction", "extraction_then_insight", "prepare_features_yield"),
    "llm_cpu_only": ("cpu_llm_beside_extraction",),
    "none": ("encoder_without_lease",),
}
DEFAULT_REPEATS = {"lease_unload": 3, "llm_cpu_only": 1, "none": 1}
#: ``(metric, unit)`` recorded per repeat row; the units go into the ``by_metric`` blocks of the record.
METRICS: dict[str, tuple[tuple[str, str], ...]] = {
    "lease_unload": (
        ("wait_ms", "ms"),
        ("unload_ms", "ms"),
        ("oom_events", "count"),
        ("patches_per_s", "patches/s"),
        ("llm_tok_per_s", "tok/s"),
        ("tile_p95_ms", "ms"),
    ),
    "llm_cpu_only": (
        ("llm_tok_per_s", "tok/s"),
        ("patches_per_s", "patches/s"),
        ("oom_events", "count"),
        ("tile_p95_ms", "ms"),
    ),
    "none": (("encoder_load_ms", "ms"), ("oom_events", "count")),
}
PRIMARY_METRIC = {"lease_unload": "wait_ms", "llm_cpu_only": "llm_tok_per_s", "none": "encoder_load_ms"}

GIB_MIB = 1024.0
#: Start preconditions of P6 (b) (D-47): both must hold, in MiB.
START_MIN_MEM_AVAILABLE_MIB = 7 * GIB_MIB
START_MIN_SWAP_FREE_MIB = 1.5 * GIB_MIB
#: Absolute abort thresholds of P6 (b), checked on every sample (D-47): MemAvailable or SwapFree below the floor aborts.
ABORT_MEM_AVAILABLE_MIB = 1.5 * GIB_MIB
ABORT_SWAP_FREE_MIB = 256.0
DEFAULT_TIMEOUT_S = 1200.0

NOT_RUN_RISK = "not run (risk)"
NOT_RUN_RAM = "not run (insufficient RAM)"
ABORTED_MEMORY = "aborted (memory)"
OUTCOME_COMPLETED = "completed"
OUTCOME_HANG = "hang"
OUTCOME_GPU_BUSY = "gpu_busy"
OUTCOME_FAILED = "failed"
HONESTY_REAL = vr.HONESTY_REAL
HONESTY_SYNTHETIC = vr.HONESTY_SYNTHETIC
TERMINAL = ("completed", "failed")
POLL_S = 0.05
CPU_CHAT_PROMPT = "Describe in one short sentence what a lung cell looks like under a microscope."

EXIT_OK, EXIT_FAILED, EXIT_USAGE, EXIT_BUSY, EXIT_INTERNAL = 0, 1, 2, 4, 5
UsageProblem = vr.UsageProblem


# ------------------------------------------------------------------------------------------------ policy gate (D-47)
@dataclass(frozen=True)
class Decision:
    """Whether a policy may run, and why not."""

    run: bool
    reason: str | None = None


def validate_approval_ref(ref: str | None) -> str:
    """A non-empty, short, path-free and URL-free reference to the recorded user approval (user actions 8 and 12)."""
    text = (ref or "").strip()
    if not text:
        raise UsageProblem("--user-approval-ref must name the recorded user approval (it is empty)")
    if len(text) > 120:
        raise UsageProblem("--user-approval-ref is longer than 120 characters")
    if scan_public_payload({"approval_ref": text}, forbid_internal_ids=True):
        raise UsageProblem("--user-approval-ref must not carry a path, a URL or an internal id")
    return text


def decide(args: argparse.Namespace, meminfo: Mapping[str, float | None]) -> Decision:
    """The opt-in gate of a policy. Raises ``UsageProblem`` (exit 2) for a flag without its approval reference.

    ``lease_unload`` always runs. ``llm_cpu_only`` needs ``--unsafe-cpu-llm`` and the reference, then the RAM preconditions.
    ``none`` needs ``--unsafe-no-arbitration`` and the reference. A flag that belongs to another policy is refused.
    """
    policy = args.policy
    stray = {
        "lease_unload": [flag for flag, on in (("--unsafe-cpu-llm", args.unsafe_cpu_llm), ("--unsafe-no-arbitration", args.unsafe_no_arbitration)) if on],
        "llm_cpu_only": ["--unsafe-no-arbitration"] if args.unsafe_no_arbitration else [],
        "none": ["--unsafe-cpu-llm"] if args.unsafe_cpu_llm else [],
    }[policy]
    if stray:
        raise UsageProblem(f"{stray[0]} does not belong to --policy {policy}")
    if policy == "lease_unload":
        return Decision(True)
    flag = args.unsafe_cpu_llm if policy == "llm_cpu_only" else args.unsafe_no_arbitration
    if not flag:
        return Decision(False, NOT_RUN_RISK)
    args.user_approval_ref = validate_approval_ref(args.user_approval_ref)
    if policy == "llm_cpu_only":
        available, swap = meminfo.get("mem_available_mib"), meminfo.get("swap_free_mib")
        if available is None or swap is None or available < START_MIN_MEM_AVAILABLE_MIB or swap < START_MIN_SWAP_FREE_MIB:
            return Decision(False, NOT_RUN_RAM)
    return Decision(True)


# ------------------------------------------------------------------------------------------------ the runner process (T-17-37-04)
def _ppid(proc_root: Path, pid: int) -> int | None:
    """The parent pid from ``/proc/<pid>/stat`` (the fields restart after the last ``)``)."""
    try:
        text = (proc_root / str(pid) / "stat").read_text(encoding="ascii", errors="replace")
        return int(text.rpartition(")")[2].split()[1])
    except (OSError, IndexError, ValueError):
        return None


def find_runner_pids(proc_root: str | os.PathLike[str] = "/proc") -> list[int]:
    """The Ollama runner process(es): the direct children of an ``ollama serve`` process, found through ``/proc`` links.

    Not a name match (the runner's argv is not stable, RESEARCH A3) and not the deeper descendants: only the process the server
    started is ever signalled. ``[]`` when no server runs or no model is loaded.
    """
    root = Path(proc_root)
    servers = set(rs.find_ollama_serve_pids(root))
    if not servers:
        return []
    return [pid for pid in rs.ollama_runner_pids(root) if _ppid(root, pid) in servers]


def sigterm_runner(
    proc_root: str | os.PathLike[str] = "/proc", *, sender: Callable[[int, int], None] = os.kill
) -> dict[str, Any]:
    """SIGTERM to the Ollama runner pid(s) only; never pid 1, never this process. ``sender`` is the test seam."""
    pids = [pid for pid in find_runner_pids(proc_root) if pid > 1 and pid != os.getpid()]
    if not pids:
        return {"result": "no_runner", "signalled": 0}
    signalled, errors = 0, 0
    for pid in pids:
        try:
            sender(pid, signal.SIGTERM)
            signalled += 1
        except (ProcessLookupError, PermissionError, OSError):
            errors += 1
    return {"result": "sent" if signalled else "error", "signalled": signalled, "errors": errors}


# ------------------------------------------------------------------------------------------------ the abort guard (D-47)
class CancelRegistry:
    """The cancel actions of the running sub-scenario (a job, a child process); cleared before every repeat."""

    def __init__(self) -> None:
        self._actions: list[Callable[[], Any]] = []
        self._lock = threading.Lock()

    def register(self, action: Callable[[], Any]) -> None:
        with self._lock:
            self._actions.append(action)

    def clear(self) -> None:
        with self._lock:
            self._actions = []

    def cancel_all(self) -> dict[str, Any]:
        with self._lock:
            actions = list(self._actions)
        results: list[str] = []
        for action in actions:
            try:
                outcome = action()
                results.append(str(outcome) if outcome is not None else "cancelled")
            except Exception as exc:  # noqa: BLE001 - a failing cancel must not stop the other actions
                results.append(f"error:{type(exc).__name__}")
        return {"result": "cancelled" if actions else "no_job", "actions": results}


class ArbitrationGuard:
    """The ``ResourceSampler`` ``on_sample`` hook of P6 (b): absolute memory floors, one emergency action sequence.

    MemAvailable below ``mem_floor_mib`` OR SwapFree below ``swap_floor_mib`` trips the guard (a reading that is ``None`` is not
    evidence and is counted as unreadable). The first trip runs, once and in this order, SIGTERM to the runner process, the
    ``keep_alive: 0`` unload, the cancel of the extraction job; each step is isolated, so a failing step never skips the next.
    """

    def __init__(
        self,
        *,
        terminate_runner: Callable[[], Any],
        unload: Callable[[], Any],
        cancel: Callable[[], Any],
        mem_floor_mib: float = ABORT_MEM_AVAILABLE_MIB,
        swap_floor_mib: float = ABORT_SWAP_FREE_MIB,
    ) -> None:
        self._steps = (("sigterm_runner", terminate_runner), ("unload", unload), ("cancel_job", cancel))
        self.mem_floor_mib = mem_floor_mib
        self.swap_floor_mib = swap_floor_mib
        self.samples_checked = 0
        self.samples_unreadable = 0
        self.reason: str | None = None
        self.actions: dict[str, Any] = {}
        self._fired = False
        self._lock = threading.Lock()

    def check(self, row: Mapping[str, Any]) -> str | None:
        available, swap = row.get("mem_available_mib"), row.get("swap_free_mib")
        if available is None or swap is None:
            self.samples_unreadable += 1
        else:
            self.samples_checked += 1
        if available is not None and available < self.mem_floor_mib:
            return f"MemAvailable {available} MiB below the {self.mem_floor_mib:g} MiB floor"
        if swap is not None and swap < self.swap_floor_mib:
            return f"SwapFree {swap} MiB below the {self.swap_floor_mib:g} MiB floor"
        return None

    def __call__(self, row: dict[str, Any]) -> str | None:
        reason = self.check(row)
        if reason is None:
            return None
        with self._lock:
            if self._fired:
                return reason
            self._fired = True
            self.reason = reason
        for name, step in self._steps:
            try:
                outcome = step()
                self.actions[name] = outcome if isinstance(outcome, (dict, str)) else "done"
            except Exception as exc:  # noqa: BLE001 - every step is attempted
                self.actions[name] = f"error:{type(exc).__name__}"
        return reason

    def block(self) -> dict[str, Any]:
        return {
            "mem_available_floor_mib": self.mem_floor_mib,
            "swap_free_floor_mib": self.swap_floor_mib,
            "samples_checked": self.samples_checked,
            "samples_unreadable": self.samples_unreadable,
            "tripped": self.reason is not None,
        }


# ------------------------------------------------------------------------------------------------ one repeat under a hard timeout
@dataclass
class SubContext:
    """What a sub-scenario runner receives: the arguments, the run directory and the cooperative stop signals."""

    args: argparse.Namespace
    systems_dir: Path
    sub_scenario: str
    repeat: int
    cancel_event: threading.Event
    abort_event: threading.Event
    registry: CancelRegistry
    world: Any = None


SubRunner = Callable[[SubContext], dict[str, Any]]


def _error_code_of(exc: BaseException) -> str:
    code = str(getattr(exc, "error_code", "") or "")
    return code if code else "internal_error"


def run_guarded(runner: SubRunner, ctx: SubContext, *, timeout_s: float, grace_s: float, clock: Callable[[], float] = time.monotonic) -> dict[str, Any]:
    """One repeat of a sub-scenario: a hang, an abort, GPU contention and any error each become a row, never a crash.

    The runner runs on a worker thread. After ``timeout_s`` the repeat is recorded as a ``hang`` failure, the cancel event is
    set and the registered cancel actions run; after the memory guard tripped the runner gets ``grace_s`` to return. A runner
    that ignores both is abandoned (daemon thread) and the run continues.
    """
    box: dict[str, Any] = {}

    def target() -> None:
        try:
            box["row"] = runner(ctx)
        except BaseException as exc:  # noqa: BLE001 - mapped to a row below
            box["exc"] = exc

    thread = threading.Thread(target=target, name=f"p6-{ctx.sub_scenario}", daemon=True)
    started = clock()
    thread.start()
    state = "done"
    abort_at: float | None = None
    while thread.is_alive():
        thread.join(POLL_S)
        now = clock()
        if now - started >= timeout_s:
            state = "hang"
            break
        if ctx.abort_event.is_set():
            abort_at = now if abort_at is None else abort_at
            if now - abort_at >= grace_s:
                state = "aborted"
                break
    if state == "hang":
        ctx.cancel_event.set()
        ctx.registry.cancel_all()
        thread.join(grace_s)  # let the runner close its application and stores when it honours the cancel
    duration_ms = round((clock() - started) * 1000.0, 1)
    row: dict[str, Any] = {"sub_scenario": ctx.sub_scenario, "repeat": ctx.repeat, "duration_ms": duration_ms}
    if state == "hang":
        row.update({"status": "failed", "outcome": OUTCOME_HANG, "error_codes": ["scenario_timeout"], "timeout_s": timeout_s})
    elif "exc" in box:
        code = _error_code_of(box["exc"])
        row.update(
            {"status": "failed", "outcome": OUTCOME_GPU_BUSY if code == "gpu_busy" else OUTCOME_FAILED, "error_codes": [code]}
        )
    else:
        data = dict(box.get("row") or {})
        outcome = str(data.pop("outcome", OUTCOME_COMPLETED))
        codes = [str(code) for code in data.pop("error_codes", []) or []]
        row.update(data)
        row.update({"status": "completed" if outcome == OUTCOME_COMPLETED else "failed", "outcome": outcome, "error_codes": codes})
    if ctx.abort_event.is_set():  # the guard acted: whatever the runner returned is not a measurement
        row.update({"status": "aborted", "outcome": ABORTED_MEMORY})
    return row


# ------------------------------------------------------------------------------------------------ the record
def _by_metric(policy: str, rows: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    blocks: dict[str, dict[str, Any]] = {}
    for sub in SUB_SCENARIOS[policy]:
        mine = [row for row in rows if row["sub_scenario"] == sub and row["status"] == "completed"]
        for name, unit in METRICS[policy]:
            block = rs.summarize([row.get(name) for row in mine])
            block["unit"] = unit
            blocks[f"{sub}.{name}"] = block
    return blocks


def build_record(
    policy: str,
    rows: Sequence[Mapping[str, Any]],
    *,
    run_id: str,
    commit: str,
    honesty_level: str,
    options: Mapping[str, Any],
    sampler: Any,
    guard: ArbitrationGuard | None,
    ollama: Mapping[str, Any],
    proc_root: str = "/proc",
    gpu: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """The ONE ``systems-benchmark/1.0`` record of a policy; every repeat row is tagged with its ``sub_scenario``.

    The summary is taken over the completed rows only: a hang, a failure or an aborted repeat is a recorded outcome, not a
    number. An aborted run has an empty summary and the record-level reason ``aborted (memory)``.
    """
    primary = PRIMARY_METRIC[policy]
    completed = [row for row in rows if row["status"] == "completed"]
    summary = rs.summarize([row.get(primary) for row in completed])
    summary["metric"] = primary
    summary["by_metric"] = _by_metric(policy, rows)
    extra: dict[str, Any] = {"resource_trace_rows": sampler.rows_written, "gpu_sampler_available": sampler.gpu_available}
    failed = sum(1 for row in rows if row["status"] == "failed")
    if failed:
        extra["failed_repeats"] = failed
    outcomes: dict[str, int] = {}
    for row in rows:
        outcomes[str(row["outcome"])] = outcomes.get(str(row["outcome"]), 0) + 1
    extra["outcomes"] = dict(sorted(outcomes.items()))
    if any(row["status"] == "aborted" for row in rows):
        extra.update({"status": "aborted", "reason": ABORTED_MEMORY, "abort_reason": sampler.abort_reason})
    elif not completed:
        extra["reason"] = "no repeat completed"
    if guard is not None:
        extra["guard"] = guard.block()
        extra["abort_actions"] = dict(guard.actions)
    return rs.build_systems_record(
        scenario=SCENARIO_NAME[policy],
        run_id=run_id,
        commit=commit,
        measured_at=rs.utc_now(),
        host=rs.host_block(proc_root=proc_root, gpu=gpu),
        background=rs.background_block(sampler.start_snapshot),
        ollama=ollama,
        options=options,
        repeats=rows,
        summary=summary,
        honesty_level=honesty_level,
        **extra,
    )


def not_run(policy: str, reason: str, *, run_id: str, commit: str) -> dict[str, Any]:
    """The honest placeholder of a policy that did not run: ``n = 0``, ``status not_run`` and the D-47 reason string."""
    record = rs.not_run_record(SCENARIO_NAME[policy], run_id=run_id, commit=commit, reason=reason)
    record["options"] = {"policy": policy}
    rs.validate_systems_record(record)
    return record


def merge_into_file(path: Path, record: Mapping[str, Any]) -> None:
    """Merge one policy record into ``gpu_arbitration.json`` (the other policies' records stay)."""
    scenarios: dict[str, Any] = {}
    if path.is_file():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            existing = {}
        if isinstance(existing, dict) and existing.get("schema") == FILE_SCHEMA:
            scenarios = dict(existing.get("scenarios") or {})
    scenarios[str(record["scenario"])] = dict(record)
    rs.write_systems_json(path, {"schema": FILE_SCHEMA, "scenarios": {name: scenarios[name] for name in sorted(scenarios)}})


# ------------------------------------------------------------------------------------------------ the real rig
@dataclass
class JobWatch:
    """One submitted background job and its polled stages (the stage tracker of the P4 driver)."""

    kind: str
    job: Any
    tracker: Any
    body: dict[str, Any] = field(default_factory=dict)

    @property
    def terminal(self) -> bool:
        return self.job.status in TERMINAL

    @property
    def job_id(self) -> str:
        return str(self.job.url).rstrip("/").rsplit("/", 1)[-1]

    def poll(self, client: Any) -> None:
        self.body = dict(client.get(self.job.url).json())
        self.job.stage, self.job.status = self.body.get("stage"), self.body.get("status")
        self.tracker.observe(self.job.stage, self.job.status)

    def error_code(self) -> str | None:
        if self.job.status != "failed":
            return None
        return e2e._error_code(self.body)

    def wait_ms(self) -> float | None:
        """Submit to the first stage past the waiting stages (the lease is held and work begins); ``None`` when never seen."""
        start = START_STAGES["feature_extraction" if self.kind == "feature_extraction" else "llm"]
        seen = [at for stage, at in self.tracker.events if stage in start]
        return round((min(seen) - self.tracker.started) * 1000.0, 1) if seen else None

    def stage_ms(self, stage: str) -> float | None:
        return self.tracker.durations_ms().get(stage)

    def runtime(self) -> dict[str, Any]:
        result = self.body.get("result")
        runtime = result.get("runtime") if isinstance(result, Mapping) else None
        return dict(runtime) if isinstance(runtime, Mapping) else {}


#: Stages after which a job holds the GPU lease and works: the waiting stages are ``queued``, ``starting`` and ``waiting_gpu``.
START_STAGES = {
    "feature_extraction": ("unloading_llm", "checking_vram", "loading_encoder", "feature_extraction"),
    "llm": ("retrieving", "loading_model", "generating", "validating", "persisting"),
}
#: Stages in which the LLM is resident and busy (the first job of ``insight_then_extraction`` has reached one of them).
LLM_BUSY_STAGES = ("loading_model", "generating", "validating", "persisting")


def terminate_job_worker(jobs_db: Path, job_id: str, *, sender: Callable[[int, int], None] = os.kill) -> str:
    """Cancel a job by SIGTERM to its worker process, which must be a child of this process (the application's own worker)."""
    from wsi_ai.workers.job_store import JobStore

    record = JobStore(Path(jobs_db)).get(job_id)
    pid = None if record is None else record.worker_pid
    if not pid or pid <= 1 or pid == os.getpid():
        return "no_worker"
    if _ppid(Path("/proc"), int(pid)) != os.getpid():
        return "not_a_child"
    sender(int(pid), signal.SIGTERM)
    return "sigterm_sent"


def read_llm_rate(audit_db: Path) -> float | None:
    """Decode tok/s of the newest generation attempt of the repeat's own audit database (``eval_count / eval_ms``)."""
    if not Path(audit_db).is_file():
        return None
    try:
        connection = sqlite3.connect(f"file:{Path(audit_db).as_posix()}?mode=ro", uri=True, timeout=2.0)
    except sqlite3.Error:
        return None
    try:
        row = connection.execute(
            "SELECT eval_count, eval_ms FROM generation_attempts WHERE eval_count IS NOT NULL AND eval_ms IS NOT NULL "
            "ORDER BY started_at DESC LIMIT 1"
        ).fetchone()
    except sqlite3.Error:
        return None
    finally:
        connection.close()
    if row is None or not row[1] or row[1] <= 0:
        return None
    return round(float(row[0]) / (float(row[1]) / 1000.0), 3)


@dataclass
class RealWorld:
    """The real inputs of the in-process rig: the development slides, the read-only data directories and the Ollama host."""

    args: argparse.Namespace
    systems_dir: Path
    sources: list[Any]
    ollama_host: str
    model: str
    honesty_level: str = HONESTY_REAL
    overrides: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def build(cls, args: argparse.Namespace, systems_dir: Path) -> RealWorld:
        """Resolve and check the slides before anything is copied or started; development slides or CMU-1 only (T-17-37)."""
        from wsi_ai.generation.config import DEFAULT_MODEL
        from wsi_ai.runtime.gpu_lease import resolve_ollama_host

        missing = [flag for flag, value in (("--data-dir", args.data_dir), ("--weights-dir", args.weights_dir), ("--models-dir", args.models_dir)) if value is None]
        if missing:
            raise UsageProblem("a real run needs " + ", ".join(missing))
        if not args.slide_ids:
            raise UsageProblem("a real run needs at least one --slide-id (a development slide)")
        needs_two = args.policy == "lease_unload"
        if needs_two and len(args.slide_ids) < 2:
            raise UsageProblem("--policy lease_unload needs two --slide-id values (the prepare_features batch runs over 2 dev slides)")
        if args.policy in ("lease_unload", "none") and args.task_config is None:
            raise UsageProblem(f"--policy {args.policy} needs --task-config for its prepare_features sub-scenario")
        processed = Path(args.processed_dir) if args.processed_dir is not None else paths.processed_dir()
        sources = [e2e.find_source(processed, slide_id, args.inference_ids) for slide_id in args.slide_ids]
        e2e.check_slides(sources, args.label_csv, cmu1=args.cmu1)
        return cls(args, systems_dir, sources, resolve_ollama_host(args.ollama_host), args.model or DEFAULT_MODEL)

    def store_for(self, sub: str, repeat: int, *, slides: Sequence[Any] | None = None) -> Path:
        """``systems/p6_store/<sub>/rep<i>/`` with a copy of the first slide's extraction and inference directories.

        The store is new for every repeat (an existing one is refused) and retained afterwards (D-41).
        """
        store = self.systems_dir.resolve() / "p6_store" / sub / f"rep{repeat}"
        if store.exists():
            raise UsageProblem("a P6 store of this run already exists; use a new --run")
        for source in slides if slides is not None else self.sources[:1]:
            slide_dir = store / "processed" / source.slide_id
            shutil.copytree(source.extraction_dir, slide_dir / source.extraction_id)
            shutil.copytree(source.inference_dir, slide_dir / "inference" / source.inference_id)
        return store

    def settings_for(self, store: Path) -> Any:
        return vr.inprocess_settings(
            data_dir=self.args.data_dir, store_dir=store, weights_dir=self.args.weights_dir, models_dir=self.args.models_dir,
            indexes_dir=self.args.indexes_dir, knowledge_dir=self.args.knowledge_dir, **self.overrides,
        )

    def ollama_identity(self) -> dict[str, Any]:
        """Best-effort Ollama version and the model tag (one read-only ``/api/version`` call; ``None`` when unreachable)."""
        try:
            version = str(_http_json(self.ollama_host, "/api/version", timeout=5.0).get("version"))
        except Exception:  # noqa: BLE001 - the identity is a side fact, never a reason to lose the run
            version = None
        return {"version": version, "models": [{"name": self.model, "digest": None}]}


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _http_json(host: str, path: str, payload: Mapping[str, Any] | None = None, *, timeout: float = 30.0) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        f"{host}{path}", data=data, method="POST" if data is not None else "GET",
        headers={"Content-Type": "application/json"} if data is not None else {},
    )
    with _OPENER.open(request, timeout=timeout) as response:
        body = response.read().decode("utf-8")
    parsed = json.loads(body) if body.strip() else {}
    return parsed if isinstance(parsed, dict) else {}


class JobRefused(RuntimeError):
    """The application refused a background job (HTTP status only in the message); recorded as the code ``job_refused``."""

    error_code = "job_refused"


class Arena:
    """One repeat's fresh store and application, with the job and tile helpers the sub-scenarios share."""

    def __init__(self, world: RealWorld, ctx: SubContext, client: Any, settings: Any, store: Path) -> None:
        self.world, self.ctx, self.client, self.settings, self.store = world, ctx, client, settings, store
        self.source = world.sources[0]
        self.language = world.args.language
        self.watches: list[JobWatch] = []

    def submit(self, kind: str) -> JobWatch:
        """Submit one job through the application's own endpoints (the Phase 14 insight and follow-up routes)."""
        started = time.perf_counter()
        try:
            job = vr._submit(
                self.client, kind, slide_id=self.source.slide_id, inference_id=self.source.inference_id,
                extraction_id=self.source.extraction_id, language=self.language,
            )
        except vr.LoadSubmitError as exc:  # e.g. HTTP 409 encoder_unavailable: an outcome with a code, not a crash
            raise JobRefused(str(exc)) from None
        tracker = e2e.StageTracker()
        tracker.started = started
        watch = JobWatch("feature_extraction" if kind == "feature_extraction" else "llm", job, tracker)
        self.watches.append(watch)
        if kind == "feature_extraction":
            self.ctx.registry.register(lambda: terminate_job_worker(self.settings.resolved_jobs_dir / "jobs.sqlite3", watch.job_id))
        return watch

    def wait_for(self, watch: JobWatch, stages: Sequence[str]) -> bool:
        """Poll until the job is in one of ``stages`` (or past it); ``False`` when it ended first or the repeat was cancelled."""
        while not self.ctx.cancel_event.is_set():
            watch.poll(self.client)
            if watch.job.stage in stages:
                return True
            if watch.terminal:
                return False
            time.sleep(self.ctx.args.poll_s)
        return False

    def contend(self, watches: Sequence[JobWatch]) -> dict[str, Any]:
        """Sample tiles until every watched job is terminal (the contention window); returns the tile latency block."""
        meta = self.client.get(f"/api/slides/{self.source.slide_id}").json()
        width, height = meta["width"], meta["height"]
        max_level = math.ceil(math.log2(max(width, height)))

        def done() -> bool:
            if self.ctx.cancel_event.is_set():
                return True
            for watch in watches:
                if not watch.terminal:
                    watch.poll(self.client)
            return all(watch.terminal for watch in watches)

        block = vr.sample_requests(
            self.client, self.source.slide_id, vr.busy_requests(width, height, max_level, 0), until=done, seen=set()
        )
        while not done():
            time.sleep(self.ctx.args.poll_s)
        return block


@contextlib.contextmanager
def arena(world: RealWorld, ctx: SubContext, *, slides: Sequence[Any] | None = None):
    """A fresh store and a fresh in-process application for one repeat (the application's workers lease from the store)."""
    store = world.store_for(ctx.sub_scenario, ctx.repeat, slides=slides)
    settings = world.settings_for(store)
    with TestClient(create_app(settings)) as client:
        yield Arena(world, ctx, client, settings, store)


def _oom_events(watches: Sequence[JobWatch], extra: int = 0) -> int:
    count = extra
    for watch in watches:
        runtime = watch.runtime()
        value = runtime.get("oom_events")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            count += int(value)
        if watch.error_code() == "cuda_out_of_memory":
            count += 1
    return count


def _outcome_of(watches: Sequence[JobWatch]) -> tuple[str, list[str]]:
    codes = [code for watch in watches if (code := watch.error_code())]
    if all(watch.job.status == "completed" for watch in watches):
        return OUTCOME_COMPLETED, codes
    return (OUTCOME_GPU_BUSY if "gpu_busy" in codes else OUTCOME_FAILED), codes


def _contention_row(arena_: Arena, watches: Sequence[JobWatch], waiting: JobWatch, tiles: Mapping[str, Any]) -> dict[str, Any]:
    """The metrics of a two-job contention: the wait of ``waiting``, the extraction's LLM unload, rates, tile p95 and outcome."""
    extraction = next((watch for watch in watches if watch.kind == "feature_extraction"), None)
    outcome, codes = _outcome_of(watches)
    pps = extraction.runtime().get("patches_per_second") if extraction is not None else None
    return {
        "outcome": outcome,
        "error_codes": codes,
        "wait_ms": waiting.wait_ms(),
        "unload_ms": extraction.stage_ms("unloading_llm") if extraction is not None else None,
        "oom_events": _oom_events(watches),
        "patches_per_s": float(pps) if isinstance(pps, (int, float)) and not isinstance(pps, bool) else None,
        "llm_tok_per_s": read_llm_rate(arena_.settings.resolved_audit_db),
        "tile_p95_ms": tiles.get("p95_ms"),
        "tiles_measured": tiles.get("n"),
        "failed_tiles": (tiles.get("failed_tiles") or {}).get("count"),
    }


def run_insight_then_extraction(ctx: SubContext) -> dict[str, Any]:
    """(a-1) An insight job is running (the LLM resident) when a feature-extraction job is submitted."""
    with arena(ctx.world, ctx) as rig:
        insight = rig.submit("llm_report")
        if not rig.wait_for(insight, LLM_BUSY_STAGES):
            return {"outcome": OUTCOME_FAILED, "error_codes": [insight.error_code() or "insight_not_running"]}
        extraction = rig.submit("feature_extraction")
        tiles = rig.contend([insight, extraction])
        return _contention_row(rig, [insight, extraction], extraction, tiles)


def run_extraction_then_insight(ctx: SubContext) -> dict[str, Any]:
    """(a-2) The reverse order: a feature-extraction job is running when an insight job is submitted."""
    with arena(ctx.world, ctx) as rig:
        extraction = rig.submit("feature_extraction")
        if not rig.wait_for(extraction, START_STAGES["feature_extraction"]):
            return {"outcome": OUTCOME_FAILED, "error_codes": [extraction.error_code() or "extraction_not_running"]}
        insight = rig.submit("llm_report")
        tiles = rig.contend([extraction, insight])
        return _contention_row(rig, [extraction, insight], insight, tiles)


def prepare_features_command(args: argparse.Namespace, store: Path, slide_ids_file: Path, report: Path, *, lease: str) -> list[str]:
    """The ``prepare_features.py`` command line over the temporary processed copy.

    ``--jobs-db`` points at the store's jobs database; the lock path has no flag (it is ``$WSI_JOBS_DIR/gpu.lock``, set in the
    child's environment). ``--gpu-lease`` is a mode (``on`` or ``off``), not a path.
    """
    command = [
        sys.executable, str(HERE.parent / "prepare_features.py"),
        "--task-config", str(args.task_config), "--data-dir", str(args.data_dir), "--processed-dir", str(store / "processed"),
        "--weights-dir", str(args.weights_dir), "--slide-ids", str(slide_ids_file), "--limit", "2", "--device", "cuda",
        "--report", str(report), "--gpu-lease", lease, "--lease-wait-s", "600",
    ]
    if lease == "on":
        command += ["--yield-to-jobs", "--jobs-db", str(store / "jobs" / "jobs.sqlite3")]
    return command


def prepare_features_env(store: Path, host: str) -> dict[str, str]:
    env = dict(os.environ)
    env["WSI_JOBS_DIR"] = str(store / "jobs")  # the CLI's lock is <jobs dir>/gpu.lock: the temporary store's, never production
    env["WSI_OLLAMA_HOST"] = host
    return env


def start_child(command: Sequence[str], env: Mapping[str, str], log: Path, ctx: SubContext) -> subprocess.Popen[bytes]:
    """Start a child the sub-scenario owns; its cancel (terminate) is registered so a timeout or an abort ends it."""
    handle = log.open("wb")
    try:
        proc = subprocess.Popen(list(command), env=dict(env), stdout=handle, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    finally:
        handle.close()

    def cancel() -> str:
        if proc.poll() is None:
            proc.terminate()
            return "terminated"
        return "already_exited"

    ctx.registry.register(cancel)
    return proc


def wait_child(proc: subprocess.Popen[bytes], ctx: SubContext) -> int | None:
    while proc.poll() is None:
        if ctx.cancel_event.is_set():
            with contextlib.suppress(subprocess.TimeoutExpired):
                proc.wait(timeout=10)
            if proc.poll() is None:
                proc.kill()
            return None
        time.sleep(ctx.args.poll_s)
    return proc.returncode


def read_prepare_report(report: Path) -> tuple[float | None, int, list[str]]:
    """``(patches/s of the slides that extracted, OOM-coded failures, error codes)`` of a ``prepare-report/1.0`` file."""
    try:
        data = json.loads(report.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, 0, []
    slides = data.get("slides") if isinstance(data, Mapping) else None
    rates, codes = [], []
    for row in slides if isinstance(slides, list) else []:
        if not isinstance(row, Mapping):
            continue
        rate = row.get("patches_per_second")
        if isinstance(rate, (int, float)) and not isinstance(rate, bool):
            rates.append(float(rate))
        if row.get("error_code"):
            codes.append(str(row["error_code"]))
    return (round(sum(rates) / len(rates), 2) if rates else None), sum(1 for code in codes if code == "cuda_out_of_memory"), codes


def run_prepare_features_yield(ctx: SubContext) -> dict[str, Any]:
    """(a-3) A ``prepare_features.py --yield-to-jobs`` batch over 2 dev slides runs when a follow-up is submitted (14-01 yielder)."""
    world: RealWorld = ctx.world
    with arena(world, ctx, slides=world.sources[:1]) as rig:
        slide_ids_file = rig.store / "slide_ids.txt"
        slide_ids_file.write_text("\n".join(source.slide_id for source in world.sources[:2]) + "\n", encoding="utf-8")
        report = rig.store / "prepare_report.json"
        lock = rig.settings.resolved_gpu_lock_path
        proc = start_child(
            prepare_features_command(ctx.args, rig.store, slide_ids_file, report, lease="on"),
            prepare_features_env(rig.store, world.ollama_host), rig.store / "prepare_features.log", ctx,
        )
        from wsi_ai.runtime.gpu_lease import read_holder

        deadline = time.monotonic() + ctx.args.lease_wait_s_child
        while read_holder(lock) is None and proc.poll() is None and time.monotonic() < deadline and not ctx.cancel_event.is_set():
            time.sleep(ctx.args.poll_s)
        time.sleep(ctx.args.settle_s)  # let the batch pass its first slide before the follow-up arrives
        followup = rig.submit("llm_qa")
        tiles = rig.contend([followup])
        code = wait_child(proc, ctx)
        rate, ooms, codes = read_prepare_report(report)
        outcome, job_codes = _outcome_of([followup])
        if code not in (0, None):
            outcome, codes = (OUTCOME_GPU_BUSY if code == 5 else OUTCOME_FAILED), [*codes, f"prepare_features_exit_{code}"]
        return {
            "outcome": outcome,
            "error_codes": [*job_codes, *codes],
            "wait_ms": followup.wait_ms(),
            "unload_ms": None,
            "oom_events": ooms + _oom_events([followup]),
            "patches_per_s": rate,
            "llm_tok_per_s": read_llm_rate(rig.settings.resolved_audit_db),
            "tile_p95_ms": tiles.get("p95_ms"),
            "tiles_measured": tiles.get("n"),
            "failed_tiles": (tiles.get("failed_tiles") or {}).get("count"),
        }


def direct_cpu_chat(host: str, model: str, *, timeout_s: float) -> dict[str, Any]:
    """The direct ``num_gpu: 0`` call of P6 (b); it bypasses the arbitration policy on purpose. Decode tok/s from Ollama's own ns fields."""
    reply = _http_json(
        host, "/api/chat",
        {
            "model": model, "stream": False, "keep_alive": "5m",
            "messages": [{"role": "user", "content": CPU_CHAT_PROMPT}],
            "options": {"num_gpu": 0, "num_predict": 128, "temperature": 0},
        },
        timeout=timeout_s,
    )
    count, duration = reply.get("eval_count"), reply.get("eval_duration")
    if isinstance(count, (int, float)) and isinstance(duration, (int, float)) and duration > 0:
        return {"tok_per_s": round(float(count) / (float(duration) / 1e9), 3)}
    return {"tok_per_s": None}


def run_cpu_llm_beside_extraction(ctx: SubContext) -> dict[str, Any]:
    """(b) An extraction job holds the GPU while a direct ``num_gpu: 0`` Ollama call runs on the CPU (policy bypassed)."""
    world: RealWorld = ctx.world
    with arena(world, ctx) as rig:
        extraction = rig.submit("feature_extraction")
        if not rig.wait_for(extraction, START_STAGES["feature_extraction"][-1:]):
            return {"outcome": OUTCOME_FAILED, "error_codes": [extraction.error_code() or "extraction_not_running"]}
        box: dict[str, Any] = {}

        def chat() -> None:
            try:
                box.update(direct_cpu_chat(world.ollama_host, world.model, timeout_s=ctx.args.timeout_s))
            except Exception as exc:  # noqa: BLE001 - recorded as an error code
                box["error"] = _error_code_of(exc)

        thread = threading.Thread(target=chat, name="p6b-cpu-chat", daemon=True)
        thread.start()
        tiles = rig.contend([extraction])
        thread.join(timeout=30.0)
        outcome, codes = _outcome_of([extraction])
        if "error" in box:
            outcome, codes = OUTCOME_FAILED, [*codes, box["error"]]
        row = _contention_row(rig, [extraction], extraction, tiles)
        row.update({"outcome": outcome, "error_codes": codes, "llm_tok_per_s": box.get("tok_per_s")})
        return row


def run_encoder_without_lease(ctx: SubContext) -> dict[str, Any]:
    """(c) Qwen is resident on the GPU and a torch encoder is loaded WITHOUT the lease (``prepare_features.py --gpu-lease off``)."""
    world: RealWorld = ctx.world
    store = world.store_for(ctx.sub_scenario, ctx.repeat, slides=[])
    (store / "jobs").mkdir(parents=True, exist_ok=True)
    slide_ids_file = store / "slide_ids.txt"
    slide_ids_file.write_text(world.sources[0].slide_id + "\n", encoding="utf-8")
    report = store / "prepare_report.json"
    _http_json(world.ollama_host, "/api/generate", {"model": world.model, "prompt": "", "keep_alive": "10m"}, timeout=ctx.args.timeout_s)
    command = prepare_features_command(ctx.args, store, slide_ids_file, report, lease="off")
    started = time.perf_counter()
    proc = start_child(command, prepare_features_env(store, world.ollama_host), store / "prepare_features.log", ctx)
    code = wait_child(proc, ctx)
    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 1)
    _rate, ooms, codes = read_prepare_report(report)
    outcome = OUTCOME_COMPLETED if code == 0 else OUTCOME_FAILED
    if code not in (0, None):
        codes = [*codes, f"prepare_features_exit_{code}"]
    return {"outcome": outcome, "error_codes": codes, "encoder_load_ms": elapsed_ms, "oom_events": ooms}


def real_runners(policy: str) -> dict[str, SubRunner]:
    return {
        "lease_unload": {
            "insight_then_extraction": run_insight_then_extraction,
            "extraction_then_insight": run_extraction_then_insight,
            "prepare_features_yield": run_prepare_features_yield,
        },
        "llm_cpu_only": {"cpu_llm_beside_extraction": run_cpu_llm_beside_extraction},
        "none": {"encoder_without_lease": run_encoder_without_lease},
    }[policy]


# ------------------------------------------------------------------------------------------------ the driver
@dataclass
class Hooks:
    """Injectable effects: the sub-scenario runners, the runner SIGTERM, the unload and the honesty level (smoke tests)."""

    runners: Mapping[str, SubRunner] | None = None
    terminate_runner: Callable[[], Any] | None = None
    unload: Callable[[], Any] | None = None
    honesty_level: str | None = None


def _default_unload(host: str | None) -> Callable[[], Any]:
    def unload() -> dict[str, Any]:
        from wsi_ai.runtime.gpu_lease import unload_ollama_models

        report = unload_ollama_models(host, timeout_s=10.0)
        return {"reachable": report.reachable, "still_loaded": len(report.still_loaded)}

    return unload


def run_policy(args: argparse.Namespace, hooks: Hooks, systems_dir: Path, run_id: str, commit: str) -> dict[str, Any]:
    """Run every repeat of every sub-scenario of the policy under the ``eval_systems`` lease and the 200 ms sampler."""
    policy = args.policy
    world = None
    runners = hooks.runners
    if runners is None:
        world = RealWorld.build(args, systems_dir)
        runners = real_runners(policy)
    if set(runners) != set(SUB_SCENARIOS[policy]):
        raise UsageProblem("the runners do not match the sub-scenarios of the policy")
    if hooks.runners is not None and policy == "llm_cpu_only" and (hooks.terminate_runner is None or hooks.unload is None):
        # injected runners never reach the real /proc or Ollama: the guard's SIGTERM and unload must be injected too
        raise UsageProblem("injected runners need an injected terminate_runner and unload hook")
    honesty = hooks.honesty_level or (world.honesty_level if world is not None else HONESTY_REAL)
    repeats = args.repeats if args.repeats is not None else DEFAULT_REPEATS[policy]
    systems_dir.mkdir(parents=True, exist_ok=True)
    registry = CancelRegistry()
    guard: ArbitrationGuard | None = None
    if policy == "llm_cpu_only":
        host = world.ollama_host if world is not None else None
        guard = ArbitrationGuard(
            terminate_runner=hooks.terminate_runner or (lambda: sigterm_runner(args.proc_root)),
            unload=hooks.unload or _default_unload(host),
            cancel=registry.cancel_all,
        )
    rows: list[dict[str, Any]] = []
    with rs.eval_systems_lease(args.gpu_lock, timeout_s=args.lease_wait_s):
        sampler = rs.ResourceSampler(
            systems_dir / f"resource_trace_{TRACE_STEM[policy]}.csv",
            interval_ms=args.interval_ms, proc_root=args.proc_root, nvidia_smi=args.nvidia_smi, on_sample=guard,
        )
        with sampler:
            for sub in SUB_SCENARIOS[policy]:
                for repeat in range(1, repeats + 1):
                    if sampler.abort_event.is_set():
                        break
                    registry.clear()
                    ctx = SubContext(
                        args=args, systems_dir=systems_dir, sub_scenario=sub, repeat=repeat, cancel_event=threading.Event(),
                        abort_event=sampler.abort_event, registry=registry, world=world,
                    )
                    rows.append(run_guarded(runners[sub], ctx, timeout_s=args.timeout_s, grace_s=args.abort_grace_s))
    options: dict[str, Any] = {
        "policy": policy,
        "sub_scenarios": list(SUB_SCENARIOS[policy]),
        "repeats_per_sub_scenario": repeats,
        "timeout_s": args.timeout_s,
        "poll_s": args.poll_s,
        "store_per_repeat": True,
    }
    if policy != "lease_unload":
        options["approval_ref"] = args.user_approval_ref
        options["unsafe_flag"] = "--unsafe-cpu-llm" if policy == "llm_cpu_only" else "--unsafe-no-arbitration"
    if world is not None:
        options["ollama_model"] = world.model
    record = build_record(
        policy, rows, run_id=run_id, commit=commit, honesty_level=honesty, options=options, sampler=sampler, guard=guard,
        ollama=world.ollama_identity() if world is not None else {"version": None, "models": []},
        proc_root=args.proc_root, gpu=None if world is None else rs.query_gpu_info(),
    )
    merge_into_file(systems_dir / "gpu_arbitration.json", record)
    return record


# ------------------------------------------------------------------------------------------------ command line
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="gpu_arbitration.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--policy", required=True, choices=POLICIES, help="lease_unload (a, shipped), llm_cpu_only (b, opt-in), none (c, opt-in)")
    out = ap.add_mutually_exclusive_group(required=True)
    out.add_argument("--run", help="run id: output goes to experiments/runs/<run>/systems/")
    out.add_argument("--systems-dir", type=Path, help="absolute output directory outside experiments/benchmarks (dry runs)")
    ap.add_argument("--unsafe-cpu-llm", action="store_true",
                    help="P6 (b): allow a CPU-only LLM next to a GPU extraction job (needs --user-approval-ref and RAM preconditions)")
    ap.add_argument("--unsafe-no-arbitration", action="store_true",
                    help="P6 (c): allow a torch encoder without the lease while Qwen is resident (needs --user-approval-ref)")
    ap.add_argument("--user-approval-ref", default=None, help="reference to the recorded user approval of an unsafe mode (no path or URL)")
    ap.add_argument("--timeout-s", type=float, default=DEFAULT_TIMEOUT_S, help="hard timeout of every repeat (default 1200 s = 20 minutes)")
    ap.add_argument("--repeats", type=int, default=None, help="repeats per sub-scenario (default 3 for lease_unload, 1 otherwise)")
    ap.add_argument("--slide-id", dest="slide_ids", action="append", default=[], metavar="ID",
                    help="a development slide, repeatable (lease_unload needs two; the first one serves the application)")
    ap.add_argument("--inference-id", dest="inference_ids", action="append", default=[], metavar="ID")
    ap.add_argument("--processed-dir", type=Path, default=None, help="real processed directory the slides are copied from (read-only)")
    ap.add_argument("--data-dir", type=Path, default=None, help="real raw slide directory (read-only)")
    ap.add_argument("--weights-dir", type=Path, default=None, help="real encoder weights directory (read-only)")
    ap.add_argument("--models-dir", type=Path, default=None, help="real model registry (read-only)")
    ap.add_argument("--indexes-dir", type=Path, default=None, help="real RAG indexes directory (read-only)")
    ap.add_argument("--knowledge-dir", type=Path, default=None, help="real knowledge directory (read-only)")
    ap.add_argument("--task-config", type=Path, default=None, help="task config of the prepare_features sub-scenarios")
    ap.add_argument("--label-csv", type=Path, default=None, help="label CSV: refuses a test-split slide")
    ap.add_argument("--cmu1", action="store_true", help="the slides are CMU-1 (not in the label CSV)")
    ap.add_argument("--language", choices=("en", "vi"), default="en")
    ap.add_argument("--model", default=None, help="Ollama model tag of P6 (b)/(c) (default: the shipped Qwen)")
    ap.add_argument("--ollama-host", default=None, help="loopback Ollama URL (default $WSI_OLLAMA_HOST)")
    ap.add_argument("--gpu-lock", type=Path, default=None, help="eval_systems lease path (default: the production gpu_lock_path())")
    ap.add_argument("--lease-wait-s", type=float, default=0.0)
    ap.add_argument("--interval-ms", type=int, default=rs.DEFAULT_INTERVAL_MS)
    ap.add_argument("--poll-s", type=float, default=0.05, help="job polling interval")
    ap.add_argument("--settle-s", type=float, default=5.0, help="prepare_features_yield: wait after the batch holds the lease")
    ap.add_argument("--lease-wait-s-child", type=float, default=120.0, help=argparse.SUPPRESS)
    ap.add_argument("--abort-grace-s", type=float, default=30.0, help="how long a runner may take to return after an abort or a timeout")
    # test seams: a fake /proc root and a fake nvidia-smi executable
    ap.add_argument("--proc-root", default="/proc", help=argparse.SUPPRESS)
    ap.add_argument("--nvidia-smi", default="nvidia-smi", help=argparse.SUPPRESS)
    return ap


def _error(code: str, reason: str) -> str:
    return json.dumps({"error": {"code": code, "reason": reason}}) + "\n"


def resolve_output(args: argparse.Namespace) -> tuple[Path, str]:
    """``(systems dir, run id)``; a dry-run directory must be absolute and never under the committed benchmarks."""
    if args.systems_dir is not None:
        if not args.systems_dir.is_absolute():
            raise UsageProblem("--systems-dir must be absolute")
        benchmarks = (paths.repo_root() / "experiments" / "benchmarks").resolve()
        if args.systems_dir.resolve().is_relative_to(benchmarks):
            raise UsageProblem("--systems-dir must not lie under experiments/benchmarks")
        return args.systems_dir, f"{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}_{TRACE_STEM[args.policy]}"
    if not paths.RUN_ID_PATTERN.match(args.run):
        raise UsageProblem("--run is not a valid run id")
    return paths.assert_run_dir_allowed(paths.experiments_runs_dir() / args.run / "systems"), args.run


def main(argv: Sequence[str] | None = None, *, hooks: Hooks | None = None) -> int:
    """``hooks`` carry the test seams (runners, SIGTERM, unload, honesty); the command line never reaches them."""
    args = build_parser().parse_args(argv)
    hooks = hooks or Hooks()
    for name in ("timeout_s", "abort_grace_s", "poll_s"):
        if not getattr(args, name) > 0:
            sys.stdout.write(_error("usage", f"--{name.replace('_', '-')} must be positive"))
            return EXIT_USAGE
    if args.repeats is not None and args.repeats < 1:
        sys.stdout.write(_error("usage", "--repeats must be at least 1"))
        return EXIT_USAGE
    try:
        systems_dir, run_id = resolve_output(args)
        decision = decide(args, rs.read_meminfo(args.proc_root))
    except (UsageProblem, paths.RunDirError, paths.PathConfigError) as exc:
        sys.stdout.write(_error("usage", str(exc) if isinstance(exc, UsageProblem) else type(exc).__name__))
        return EXIT_USAGE
    commit = rs.git_commit(paths.repo_root())
    try:
        if not decision.run:
            record = not_run(args.policy, str(decision.reason), run_id=run_id, commit=commit)
            merge_into_file(systems_dir / "gpu_arbitration.json", record)
            sys.stdout.write(json.dumps({"policy": args.policy, "scenario": record["scenario"], "status": "not_run", "reason": decision.reason}) + "\n")
            return EXIT_OK
        record = run_policy(args, hooks, systems_dir, run_id, commit)
    except UsageProblem as exc:
        sys.stdout.write(_error("usage", str(exc)))
        return EXIT_USAGE
    except Exception as exc:  # noqa: BLE001 - mapped to the documented exit codes
        code = _error_code_of(exc)
        if code == "gpu_busy":
            sys.stdout.write(_error(code, str(getattr(exc, "reason", "") or type(exc).__name__)))
            return EXIT_BUSY
        if isinstance(exc, (rs.PrivacyRefusal, vr.IsolationError)):
            sys.stdout.write(_error("refused", type(exc).__name__))
            return EXIT_USAGE
        sys.stdout.write(_error("internal_error", type(exc).__name__))
        return EXIT_INTERNAL
    failed = any(row["status"] != "completed" for row in record["repeats"])
    sys.stdout.write(
        json.dumps({
            "policy": args.policy, "scenario": record["scenario"], "honesty_level": record["honesty_level"],
            "n": record["summary"]["n"], "outcomes": record.get("outcomes", {}), "status": record.get("status", "ok"),
        }) + "\n"
    )
    return EXIT_FAILED if failed else EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
