"""Resource sampler and the ``systems-benchmark/1.0`` record (Phase 17, D-44, EVR-05).

Standard library plus ``wsi_ai`` only: no psutil, no torch. Used by ``llm_latency.py`` and ``retrieval_latency.py``
(the later P4-P7 scripts reuse it) and importable by path or by name once ``experiments/benchmarks`` is on ``sys.path``.

:class:`ResourceSampler` ticks every ``interval_ms`` (200 by default) and writes one trace CSV row per tick with exactly
the D-44 columns ``t_ms,gpu_mem_mib,gpu_util_pct,mem_available_mib,swap_free_mib,rss_ollama_mib,rss_worker_mib``. It
combines

* an ``nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader,nounits -lms <interval>`` subprocess
  (an argument list, never a shell; its stdout is read on a thread and the latest line is used at each tick),
* ``/proc/meminfo`` (``MemAvailable``, ``SwapFree``) and
* ``/proc/<pid>/status`` ``VmRSS`` of the Ollama runner and of the worker (this process unless told otherwise).

The runner is not found by a command-line name (the runner's argv is UNVERIFIED, RESEARCH A3): the ``ollama serve``
process is located by its own argv and the runner RSS is the sum over *its descendants*, walked through the ppid links
of ``/proc/*/stat``. With no runner (no model loaded) the cell is empty, never ``0``.

A start snapshot (MemAvailable, SwapFree, the top-5 RSS) and ``background_load`` (``"high"`` when MemAvailable is below
4 GiB, an absolute threshold, never a relative drop) go into every record. ``on_sample`` is the hook for abort guards:
it receives the sampled row and returns a reason string to request an abort (or ``None``).

The record percentiles use the convention of the other benchmarks, ``sorted(values)[int(q * (n - 1))]`` on a sorted
copy; with no value the summary is null with the reason ``"n = 0"``. Records are written to the git-ignored run dir
through :func:`write_systems_json`, which refuses a payload that carries a path, a URL or an internal id.

Measurements are never made by importing this module; the P1-P9 runs belong to Phase 17 after the joint freeze (17-44).
"""

from __future__ import annotations

import contextlib
import csv
import datetime as _dt
import json
import math
import os
import platform
import subprocess
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from types import TracebackType
from typing import Any, Self

from wsi_ai.evaluation.run_manifest import HONESTY_LEVELS
from wsi_ai.privacy import scan_public_payload

SYSTEMS_SCHEMA = "systems-benchmark/1.0"
#: The D-44 trace CSV header, in this exact order.
TRACE_COLUMNS = (
    "t_ms",
    "gpu_mem_mib",
    "gpu_util_pct",
    "mem_available_mib",
    "swap_free_mib",
    "rss_ollama_mib",
    "rss_worker_mib",
)
#: The D-44 top-level keys of a ``systems-benchmark/1.0`` record.
RECORD_KEYS = (
    "scenario",
    "run_id",
    "commit",
    "measured_at",
    "host",
    "background",
    "ollama",
    "options",
    "repeats",
    "summary",
    "honesty_level",
)
DEFAULT_INTERVAL_MS = 200
#: ``background_load`` is ``"high"`` below this MemAvailable (absolute, D-44).
HIGH_LOAD_MEM_AVAILABLE_MIB = 4096.0
TOP_RSS_COUNT = 5
EMPTY_REASON = "n = 0"
EVAL_SYSTEMS_PURPOSE = "eval_systems"

_PROC = "/proc"
#: Reading a pid that exited or is not ours: the pid is simply skipped.
_VANISHED = (FileNotFoundError, ProcessLookupError, PermissionError)


class PrivacyRefusal(ValueError):
    """The payload carries a path, a URL or an internal id; nothing was written."""


class SystemsRecordError(ValueError):
    """A ``systems-benchmark/1.0`` record that does not meet the D-44 shape."""


# ------------------------------------------------------------------------------------------------ parsers
def _kib_field(text: str, field: str) -> float | None:
    """The ``<field>:  <n> kB`` value of a meminfo-style text in KiB; ``None`` when the line is absent."""
    for line in text.splitlines():
        if line.startswith(field + ":"):
            parts = line.split()
            if len(parts) >= 2:
                return float(parts[1])
    return None


def _mib(kib: float | None) -> float | None:
    return None if kib is None else round(kib / 1024.0, 1)


def parse_meminfo(text: str) -> dict[str, float | None]:
    """``MemAvailable``, ``SwapFree`` and ``MemTotal`` of a ``/proc/meminfo`` text in MiB (``None`` when absent)."""
    return {
        "mem_available_mib": _mib(_kib_field(text, "MemAvailable")),
        "swap_free_mib": _mib(_kib_field(text, "SwapFree")),
        "mem_total_mib": _mib(_kib_field(text, "MemTotal")),
    }


_NOT_AVAILABLE = ("[n/a]", "[not supported]", "n/a", "")


def _gpu_field(raw: str) -> int | None:
    text = raw.strip()
    if text.lower() in _NOT_AVAILABLE:
        return None
    return int(float(text))


def parse_nvidia_smi_line(line: str) -> tuple[int | None, int | None]:
    """``(memory.used MiB, utilization.gpu %)`` of one ``csv,noheader,nounits`` line such as ``"426, 35"``.

    A field the driver cannot report (``[N/A]``) is ``None``; a line that is not exactly two fields raises ``ValueError``.
    """
    fields = line.strip().split(",")
    if len(fields) != 2:
        raise ValueError("an nvidia-smi sample line has exactly two comma-separated fields")
    return _gpu_field(fields[0]), _gpu_field(fields[1])


# ------------------------------------------------------------------------------------------------ /proc
def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="ascii", errors="replace")
    except _VANISHED:
        return None


def read_meminfo(proc_root: str | os.PathLike[str] = _PROC) -> dict[str, float | None]:
    text = _read_text(Path(proc_root) / "meminfo")
    if text is None:
        return {"mem_available_mib": None, "swap_free_mib": None, "mem_total_mib": None}
    return parse_meminfo(text)


def read_rss_mib(pid: int, proc_root: str | os.PathLike[str] = _PROC) -> float | None:
    """``VmRSS`` of one pid in MiB; ``None`` when the pid is gone or has no such line (a kernel thread)."""
    text = _read_text(Path(proc_root) / str(pid) / "status")
    if text is None:
        return None
    return _mib(_kib_field(text, "VmRSS"))


def _list_pids(proc_root: Path) -> list[int]:
    try:
        return sorted(int(name) for name in os.listdir(proc_root) if name.isdigit())
    except OSError:
        return []


def _parent_of(proc_root: Path, pid: int) -> int | None:
    """The ppid from ``/proc/<pid>/stat``: the fields restart after the *last* ``)`` (comm may contain one)."""
    text = _read_text(proc_root / str(pid) / "stat")
    if text is None:
        return None
    try:
        return int(text.rpartition(")")[2].split()[1])
    except (IndexError, ValueError):
        return None


def _argv_of(proc_root: Path, pid: int) -> list[str]:
    try:
        raw = (proc_root / str(pid) / "cmdline").read_bytes()
    except _VANISHED:
        return []
    return [part.decode("utf-8", "replace") for part in raw.split(b"\0") if part]


def find_ollama_serve_pids(proc_root: str | os.PathLike[str] = _PROC) -> list[int]:
    """Pids whose argv is ``<...>/ollama serve`` (the server, not the runner)."""
    root = Path(proc_root)
    found: list[int] = []
    for pid in _list_pids(root):
        argv = _argv_of(root, pid)
        if len(argv) >= 2 and os.path.basename(argv[0]) == "ollama" and argv[1] == "serve":
            found.append(pid)
    return found


def ollama_runner_pids(proc_root: str | os.PathLike[str] = _PROC) -> list[int]:
    """Every transitive child of an ``ollama serve`` process (RESEARCH A3: the runner is a descendant, not a name).

    The walk uses the ppid links of ``/proc/*/stat`` and never matches a runner command line. ``[]`` when no server is
    running or no model is loaded (no runner exists then).
    """
    root = Path(proc_root)
    roots = find_ollama_serve_pids(root)
    if not roots:
        return []
    children: dict[int, list[int]] = {}
    for pid in _list_pids(root):
        parent = _parent_of(root, pid)
        if parent is not None:
            children.setdefault(parent, []).append(pid)
    found: list[int] = []
    stack = list(roots)
    while stack:
        for child in children.get(stack.pop(), ()):
            found.append(child)
            stack.append(child)
    return sorted(found)


def sum_rss_mib(pids: Sequence[int], proc_root: str | os.PathLike[str] = _PROC) -> float | None:
    """Summed ``VmRSS`` of the pids that could be read; ``None`` when none could (never a fake ``0``)."""
    total = 0.0
    seen = False
    for pid in pids:
        value = read_rss_mib(pid, proc_root)
        if value is not None:
            total += value
            seen = True
    return round(total, 1) if seen else None


def start_snapshot(proc_root: str | os.PathLike[str] = _PROC, *, top_n: int = TOP_RSS_COUNT) -> dict[str, Any]:
    """MemAvailable, SwapFree, the top-N RSS processes (name and MiB, no pid) and ``background_load`` (D-44)."""
    root = Path(proc_root)
    mem = read_meminfo(root)
    rows: list[tuple[float, str]] = []
    for pid in _list_pids(root):
        text = _read_text(root / str(pid) / "status")
        if text is None:
            continue
        rss = _kib_field(text, "VmRSS")
        if rss is None:
            continue
        name = "unknown"
        for line in text.splitlines():
            if line.startswith("Name:"):
                name = line.partition(":")[2].strip() or "unknown"
                break
        rows.append((rss, name))
    rows.sort(key=lambda item: (-item[0], item[1]))
    available = mem["mem_available_mib"]
    return {
        "mem_available_mib": available,
        "swap_free_mib": mem["swap_free_mib"],
        "top_rss": [{"name": name, "rss_mib": _mib(rss)} for rss, name in rows[:top_n]],
        "background_load": "high" if available is not None and available < HIGH_LOAD_MEM_AVAILABLE_MIB else "normal",
        "high_load_threshold_mib": HIGH_LOAD_MEM_AVAILABLE_MIB,
    }


# ------------------------------------------------------------------------------------------------ sampler
def nvidia_smi_argv(interval_ms: int, executable: str = "nvidia-smi") -> list[str]:
    """The fixed D-44 command line as an argument list (no shell)."""
    return [
        executable,
        "--query-gpu=memory.used,utilization.gpu",
        "--format=csv,noheader,nounits",
        "-lms",
        str(int(interval_ms)),
    ]


class ResourceSampler:
    """Context manager sampling GPU, system memory and the runner and worker RSS every ``interval_ms`` ms.

    One row is written on enter and one on exit, so a block shorter than one tick still yields a trace. ``on_sample(row)``
    may return a reason string to request an abort: the reason lands in :attr:`abort_reason` and :attr:`abort_event` is
    set (the driver decides what to do); an exception in the hook is itself treated as an abort request.
    """

    def __init__(
        self,
        trace_path: str | os.PathLike[str],
        *,
        interval_ms: int = DEFAULT_INTERVAL_MS,
        proc_root: str | os.PathLike[str] = _PROC,
        worker_pid: int | None = None,
        nvidia_smi: str = "nvidia-smi",
        on_sample: Callable[[dict[str, Any]], str | None] | None = None,
        runner_refresh_ticks: int = 5,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if interval_ms < 1:
            raise ValueError("interval_ms must be positive")
        self.trace_path = Path(trace_path)
        self.interval_ms = int(interval_ms)
        self.proc_root = Path(proc_root)
        self.worker_pid = os.getpid() if worker_pid is None else int(worker_pid)
        self._nvidia_smi = nvidia_smi
        self._on_sample = on_sample
        self._refresh_ticks = max(1, int(runner_refresh_ticks))
        self._clock = clock
        self.start_snapshot: dict[str, Any] = {}
        self.gpu_available = False
        self.gpu_parse_errors = 0
        self.rows_written = 0
        self.abort_reason: str | None = None
        self.abort_event = threading.Event()
        self._stop = threading.Event()
        self._gpu_ready = threading.Event()
        self._lock = threading.Lock()
        self._gpu: tuple[int | None, int | None] = (None, None)
        self._thread: threading.Thread | None = None
        self._gpu_thread: threading.Thread | None = None
        self._proc: subprocess.Popen[str] | None = None
        self._handle: Any = None
        self._writer: Any = None
        self._t0 = 0.0
        self._ticks = 0
        self._runner_pids: list[int] = []

    # ---------------------------------------------------------------------- lifecycle
    def __enter__(self) -> Self:
        self.trace_path.parent.mkdir(parents=True, exist_ok=True)
        self._handle = self.trace_path.open("w", encoding="utf-8", newline="")
        self._writer = csv.writer(self._handle)
        self._writer.writerow(TRACE_COLUMNS)
        self._handle.flush()
        self.start_snapshot = start_snapshot(self.proc_root)
        self._start_gpu_reader()
        self._t0 = self._clock()
        self._sample()
        self._thread = threading.Thread(target=self._run, name="resource-sampler", daemon=True)
        self._thread.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5.0)
        self._sample()
        self._stop_gpu_reader()
        if self._handle is not None:
            self._handle.close()
            self._handle = None

    def _run(self) -> None:
        interval_s = self.interval_ms / 1000.0
        next_tick = self._clock() + interval_s
        while not self._stop.wait(max(0.0, next_tick - self._clock())):
            self._sample()
            next_tick += interval_s

    # ---------------------------------------------------------------------- gpu
    def _start_gpu_reader(self) -> None:
        try:
            self._proc = subprocess.Popen(
                nvidia_smi_argv(self.interval_ms, self._nvidia_smi),
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                text=True,
            )
        except (FileNotFoundError, PermissionError, OSError):
            self._proc = None
            return
        self.gpu_available = True
        self._gpu_thread = threading.Thread(target=self._read_gpu, name="resource-sampler-gpu", daemon=True)
        self._gpu_thread.start()
        # The first line normally arrives within one interval; the first row waits for it (bounded).
        self._gpu_ready.wait(timeout=max(1.0, 2 * self.interval_ms / 1000.0))

    def _read_gpu(self) -> None:
        proc = self._proc
        assert proc is not None and proc.stdout is not None
        for line in proc.stdout:
            try:
                value = parse_nvidia_smi_line(line)
            except ValueError:
                self.gpu_parse_errors += 1
                continue
            with self._lock:
                self._gpu = value
            self._gpu_ready.set()

    def _stop_gpu_reader(self) -> None:
        proc = self._proc
        if proc is None:
            return
        with contextlib.suppress(OSError):
            proc.terminate()
        try:
            proc.wait(timeout=3.0)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(OSError):
                proc.kill()
            proc.wait(timeout=3.0)
        if proc.stdout is not None:
            with contextlib.suppress(OSError):
                proc.stdout.close()
        if self._gpu_thread is not None:
            self._gpu_thread.join(timeout=2.0)
        self._proc = None

    # ---------------------------------------------------------------------- one tick
    def _sample(self) -> dict[str, Any]:
        mem = read_meminfo(self.proc_root)
        if self._ticks % self._refresh_ticks == 0:
            self._runner_pids = ollama_runner_pids(self.proc_root)
        self._ticks += 1
        with self._lock:
            gpu_mem, gpu_util = self._gpu
        row: dict[str, Any] = {
            "t_ms": round((self._clock() - self._t0) * 1000.0),
            "gpu_mem_mib": gpu_mem,
            "gpu_util_pct": gpu_util,
            "mem_available_mib": mem["mem_available_mib"],
            "swap_free_mib": mem["swap_free_mib"],
            "rss_ollama_mib": sum_rss_mib(self._runner_pids, self.proc_root),
            "rss_worker_mib": read_rss_mib(self.worker_pid, self.proc_root),
        }
        if self._writer is not None and self._handle is not None:
            self._writer.writerow(["" if row[name] is None else row[name] for name in TRACE_COLUMNS])
            self._handle.flush()
            self.rows_written += 1
        self._call_hook(row)
        return row

    def _call_hook(self, row: dict[str, Any]) -> None:
        if self._on_sample is None or self.abort_event.is_set():
            return
        try:
            reason = self._on_sample(dict(row))
        except Exception as exc:  # noqa: BLE001 - a crashing guard must not be silent: it requests the abort itself
            reason = f"on_sample hook raised {type(exc).__name__}"
        if reason:
            self.abort_reason = str(reason)
            self.abort_event.set()


# ------------------------------------------------------------------------------------------------ records
def _clean(values: Sequence[float | None]) -> list[float]:
    cleaned: list[float] = []
    for value in values:
        if value is None:
            continue
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("summary values must be finite")
        cleaned.append(number)
    return cleaned


def percentile(sorted_values: Sequence[float], q: float) -> float:
    """``sorted_values[int(q * (n - 1))]``: the convention of every benchmark in this repo (no interpolation)."""
    return sorted_values[int(q * (len(sorted_values) - 1))]


def summarize(values: Sequence[float | None]) -> dict[str, Any]:
    """``{n, p50, p95, max}`` over the values (``None`` entries are not measurements and are dropped).

    The percentiles are taken on a sorted copy, so the caller's list (the repeats, in measurement order) is untouched.
    With no value the statistics are ``None`` and ``reason`` says ``"n = 0"`` (EVR-05 empty edge).
    """
    cleaned = _clean(values)
    if not cleaned:
        return {"n": 0, "p50": None, "p95": None, "max": None, "reason": EMPTY_REASON}
    ordered = sorted(cleaned)
    return {
        "n": len(ordered),
        "p50": round(percentile(ordered, 0.5), 3),
        "p95": round(percentile(ordered, 0.95), 3),
        "max": round(ordered[-1], 3),
    }


def utc_now() -> str:
    return _dt.datetime.now(_dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def git_commit(repo: str | os.PathLike[str] | None = None) -> str:
    """Short HEAD hash (best effort; ``"unknown"`` when git cannot answer)."""
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
            cwd=None if repo is None else str(repo),
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return proc.stdout.strip() if proc.returncode == 0 and proc.stdout.strip() else "unknown"


def query_gpu_info(*, executable: str = "nvidia-smi") -> dict[str, Any] | None:
    """GPU name, driver and total memory through one read-only nvidia-smi query; ``None`` when unavailable."""
    try:
        proc = subprocess.run(
            [executable, "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    first = proc.stdout.strip().splitlines()[0] if proc.stdout.strip() else ""
    fields = [part.strip() for part in first.split(",")]
    if len(fields) != 3:
        return None
    try:
        total = int(float(fields[2]))
    except ValueError:
        total = None
    return {"name": fields[0], "driver": fields[1], "vram_total_mib": total}


def host_block(*, proc_root: str | os.PathLike[str] = _PROC, gpu: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Platform, CPU count, total memory and (when given) the GPU; no host name."""
    return {
        "platform": platform.system(),
        "kernel": platform.release(),
        "python": platform.python_version(),
        "cpu_count": os.cpu_count(),
        "mem_total_mib": read_meminfo(proc_root)["mem_total_mib"],
        "gpu": dict(gpu) if gpu is not None else None,
    }


def background_block(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    """The record's ``background`` entry: the start snapshot of the sampler."""
    return {
        "background_load": snapshot.get("background_load"),
        "mem_available_mib": snapshot.get("mem_available_mib"),
        "swap_free_mib": snapshot.get("swap_free_mib"),
        "top_rss": list(snapshot.get("top_rss") or []),
        "high_load_threshold_mib": snapshot.get("high_load_threshold_mib", HIGH_LOAD_MEM_AVAILABLE_MIB),
    }


def validate_systems_record(record: Mapping[str, Any]) -> None:
    """Raise :class:`SystemsRecordError` unless the record has the D-44 keys, an honesty level and a valid summary."""
    missing = [key for key in RECORD_KEYS if key not in record]
    if missing:
        raise SystemsRecordError("missing record keys: " + ", ".join(missing))
    if record["honesty_level"] not in HONESTY_LEVELS:
        raise SystemsRecordError("honesty_level must be one of " + ", ".join(HONESTY_LEVELS))
    if not isinstance(record["repeats"], list):
        raise SystemsRecordError("repeats must be a list (in measurement order)")
    ollama = record["ollama"]
    if not isinstance(ollama, Mapping) or "version" not in ollama or "models" not in ollama:
        raise SystemsRecordError("ollama must carry version and models")
    summary = record["summary"]
    if not isinstance(summary, Mapping) or not {"n", "p50", "p95", "max"} <= set(summary):
        raise SystemsRecordError("summary must carry n, p50, p95 and max")
    if summary["n"] == 0 and (
        any(summary[key] is not None for key in ("p50", "p95", "max")) or summary.get("reason") != EMPTY_REASON
    ):
        raise SystemsRecordError("an empty summary has null statistics and the reason 'n = 0'")


def build_systems_record(
    *,
    scenario: str,
    run_id: str,
    commit: str,
    measured_at: str,
    host: Mapping[str, Any],
    background: Mapping[str, Any],
    ollama: Mapping[str, Any],
    options: Mapping[str, Any],
    repeats: Sequence[Mapping[str, Any]],
    summary: Mapping[str, Any],
    honesty_level: str,
    **extra: Any,
) -> dict[str, Any]:
    """One ``systems-benchmark/1.0`` record (D-44). ``extra`` keys (``status``, ``notes``) are kept after the schema.

    ``repeats`` stay in measurement order; ``summary`` comes from :func:`summarize` of the chosen metric (``summary``
    may carry a ``metric`` name and a ``by_metric`` block of further summaries).
    """
    record: dict[str, Any] = {
        "schema": SYSTEMS_SCHEMA,
        "scenario": scenario,
        "run_id": run_id,
        "commit": commit,
        "measured_at": measured_at,
        "host": dict(host),
        "background": dict(background),
        "ollama": {"version": ollama.get("version"), "models": list(ollama.get("models") or [])},
        "options": dict(options),
        "repeats": [dict(item) for item in repeats],
        "summary": dict(summary),
        "honesty_level": honesty_level,
    }
    record.update(extra)
    validate_systems_record(record)
    return record


def not_run_record(scenario: str, *, run_id: str, commit: str, reason: str) -> dict[str, Any]:
    """The placeholder of a scenario that was skipped (for example the optional P9): honest ``n = 0``."""
    return build_systems_record(
        scenario=scenario,
        run_id=run_id,
        commit=commit,
        measured_at=utc_now(),
        host={},
        background={},
        ollama={"version": None, "models": []},
        options={},
        repeats=[],
        summary=summarize([]),
        honesty_level="IMPLEMENTED",
        status="not_run",
        reason=reason,
    )


def write_systems_json(path: str | os.PathLike[str], payload: Mapping[str, Any]) -> Path:
    """Write the payload atomically after the privacy scan (no path, URL or internal id may reach the file)."""
    findings = scan_public_payload(dict(payload), forbid_internal_ids=True)
    if findings:
        raise PrivacyRefusal(
            "refusing to write: " + ", ".join(f"{finding.kind} at {finding.pointer or '/'}" for finding in findings)
        )
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temporary, target)
    return target


@contextlib.contextmanager
def eval_systems_lease(lock_path: str | os.PathLike[str] | None, *, timeout_s: float = 0.0) -> Iterator[Any]:
    """Hold the GPU lease with purpose ``eval_systems`` for a whole scenario (T-17-35-04).

    ``lock_path`` is the production ``gpu_lock_path()`` for a real run; a dry run passes a tmp path. The driver itself
    creates no CUDA context. ``GpuBusyError`` (``error_code == "gpu_busy"``) propagates to the caller.
    """
    from wsi_ai.runtime.gpu_lease import (
        GpuLease,
    )
    from wsi_ai.runtime.paths import gpu_lock_path

    path = Path(lock_path) if lock_path is not None else gpu_lock_path()
    lease = GpuLease(path, holder_kind="cli", holder_id=f"eval_systems_{os.getpid()}", purpose=EVAL_SYSTEMS_PURPOSE)
    lease.acquire(timeout_s=timeout_s)
    try:
        yield lease
    finally:
        lease.release()


__all__ = [
    "EVAL_SYSTEMS_PURPOSE",
    "RECORD_KEYS",
    "SYSTEMS_SCHEMA",
    "TRACE_COLUMNS",
    "PrivacyRefusal",
    "ResourceSampler",
    "SystemsRecordError",
    "background_block",
    "build_systems_record",
    "eval_systems_lease",
    "find_ollama_serve_pids",
    "git_commit",
    "host_block",
    "not_run_record",
    "nvidia_smi_argv",
    "ollama_runner_pids",
    "parse_meminfo",
    "parse_nvidia_smi_line",
    "percentile",
    "query_gpu_info",
    "read_meminfo",
    "read_rss_mib",
    "start_snapshot",
    "sum_rss_mib",
    "summarize",
    "utc_now",
    "validate_systems_record",
    "write_systems_json",
]
