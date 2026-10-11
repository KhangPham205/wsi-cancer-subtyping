"""Torch-free GPU arbitration for the single 4 GB GPU (D-41, RUN-01).

``GpuLease`` is a ``flock`` on ``gpu.lock`` (via :class:`wsi_ai.runtime.filelock.FileLock`)
plus an atomically written ``gpu.lock.json`` holder sidecar. Standard library plus
``wsi_ai.runtime.paths`` / ``wsi_ai.runtime.filelock`` only: importing this module never
pulls in numpy or torch, so the API process can import it.

CLI: ``python -m wsi_ai.runtime.gpu_lease {status,unload}``.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import logging
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from types import TracebackType
from typing import Self

from wsi_ai.runtime.filelock import FileLock, pid_alive, proc_start_ticks
from wsi_ai.runtime.paths import gpu_lock_path

GPU_LOCK_FILENAME = "gpu.lock"
HOLDER_SCHEMA = "gpu-lease-holder/1"
HOLDER_KINDS = ("job", "cli")
DEFAULT_OLLAMA_HOST = "http://127.0.0.1:11434"
DEFAULT_LEASE_WAIT_S = 1800.0
DEFAULT_MIN_FREE_BYTES = 2 * 1024**3
TRAINING_MIN_FREE_BYTES = 1 * 1024**3
CUDA_CONTEXT_RESERVE_BYTES = 512 * 1024**2

_ON_WAIT_INTERVAL_S = 2.0

logger = logging.getLogger(__name__)


class GpuBusyError(RuntimeError):
    """The GPU cannot be used right now (lease held, Ollama busy, or too little VRAM)."""

    error_code = "gpu_busy"

    def __init__(
        self,
        message: str,
        *,
        reason: str,
        holder: LeaseHolder | None = None,
        free_bytes: int | None = None,
        required_bytes: int | None = None,
    ) -> None:
        super().__init__(message)
        self.reason = reason
        self.holder = holder
        self.free_bytes = free_bytes
        self.required_bytes = required_bytes


class GpuLeaseConfigError(ValueError):
    """Invalid lease configuration (device/mode combination or non-loopback Ollama host)."""


@dataclasses.dataclass(frozen=True)
class LeaseHolder:
    holder_kind: str
    holder_id: str
    pid: int
    purpose: str
    job_type: str | None
    acquired_at: str
    updated_at: str
    progress: dict | None
    hostname: str
    proc_start_ticks: int | None


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _sidecar_path(lock_path: Path) -> Path:
    return lock_path.with_name(lock_path.name + ".json")


def read_holder(lock_path: Path | None = None) -> LeaseHolder | None:
    """The live holder named by the sidecar, or None. Never probes the flock."""
    path = _sidecar_path(Path(lock_path) if lock_path is not None else gpu_lock_path())
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict) or raw.get("schema") != HOLDER_SCHEMA:
        return None
    try:
        holder = LeaseHolder(
            holder_kind=str(raw["holder_kind"]),
            holder_id=str(raw["holder_id"]),
            pid=int(raw["pid"]),
            purpose=str(raw["purpose"]),
            job_type=raw.get("job_type"),
            acquired_at=str(raw["acquired_at"]),
            updated_at=str(raw["updated_at"]),
            progress=raw.get("progress"),
            hostname=str(raw.get("hostname", "")),
            proc_start_ticks=raw.get("proc_start_ticks"),
        )
    except (KeyError, TypeError, ValueError):
        return None
    if not pid_alive(holder.pid, holder.proc_start_ticks):
        return None
    return holder


def _busy_message(holder: LeaseHolder | None, waited_s: float) -> str:
    if holder is None:
        return f"GPU busy: held by an unknown process; waited {waited_s:.0f} s."
    return (
        f"GPU busy: held by {holder.holder_kind} '{holder.purpose}' (pid {holder.pid}) "
        f"since {holder.acquired_at}; waited {waited_s:.0f} s."
    )


class GpuLease:
    """Exclusive GPU lease: flock on ``gpu.lock`` + ``gpu.lock.json`` holder sidecar."""

    def __init__(
        self,
        lock_path: Path | None = None,
        *,
        holder_kind: str,
        holder_id: str,
        purpose: str,
        job_type: str | None = None,
    ) -> None:
        if lock_path is None:
            lock_path = gpu_lock_path()
        lock_path = Path(lock_path)
        if not lock_path.is_absolute():
            raise ValueError("GpuLease: lock_path must be absolute.")
        if holder_kind not in HOLDER_KINDS:
            raise ValueError(f"GpuLease: holder_kind must be one of {HOLDER_KINDS}.")
        self.lock_path = lock_path
        self.holder_kind = holder_kind
        self.holder_id = holder_id
        self.purpose = purpose
        self.job_type = job_type
        self.waited_s = 0.0
        self._lock = FileLock(lock_path)
        self._acquired_at: str | None = None
        self._pid = os.getpid()

    read_holder = staticmethod(read_holder)

    @property
    def held(self) -> bool:
        return self._lock.held

    def acquire(
        self,
        timeout_s: float = 0.0,
        *,
        poll_s: float = 0.5,
        on_wait: Callable[[LeaseHolder | None], None] | None = None,
    ) -> Self:
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        start = time.monotonic()
        deadline = start + max(0.0, timeout_s)
        last_wait_call: float | None = None
        while not self._lock.try_acquire():
            now = time.monotonic()
            holder = read_holder(self.lock_path)
            if on_wait is not None and (
                last_wait_call is None or now - last_wait_call >= _ON_WAIT_INTERVAL_S
            ):
                last_wait_call = now
                on_wait(holder)
            remaining = deadline - now
            if remaining <= 0:
                waited = now - start
                raise GpuBusyError(
                    _busy_message(holder, waited), reason="lease_timeout", holder=holder
                )
            time.sleep(min(max(poll_s, 0.001), remaining))
        self.waited_s = time.monotonic() - start
        self._acquired_at = _utc_now()
        try:
            self._write_sidecar(progress=None)
        except BaseException:
            # Never leave the flock held by an owner whose acquire() failed.
            self._lock.release()
            raise
        return self

    def _write_sidecar(self, *, progress: dict | None) -> None:
        payload = {
            "schema": HOLDER_SCHEMA,
            "holder_kind": self.holder_kind,
            "holder_id": self.holder_id,
            "pid": self._pid,
            "purpose": self.purpose,
            "job_type": self.job_type,
            "acquired_at": self._acquired_at,
            "updated_at": _utc_now(),
            "progress": progress,
            "hostname": socket.gethostname(),
            "proc_start_ticks": proc_start_ticks(self._pid),
        }
        sidecar = _sidecar_path(self.lock_path)
        tmp = sidecar.with_name(f"{sidecar.name}.{self._pid}.tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp, sidecar)

    def update_holder(self, *, progress: dict | None = None) -> None:
        if not self.held:
            return
        self._write_sidecar(progress=progress)

    def release(self) -> None:
        if not self.held:
            return
        sidecar = _sidecar_path(self.lock_path)
        try:
            raw = json.loads(sidecar.read_text(encoding="utf-8"))
            if raw.get("pid") == self._pid and raw.get("holder_id") == self.holder_id:
                sidecar.unlink(missing_ok=True)
        except (OSError, ValueError, AttributeError):
            pass
        self._lock.release()

    def __enter__(self) -> Self:
        return self.acquire()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.release()


# ------------------------------------------------------------- Ollama unload
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
# An empty proxy map: HTTP_PROXY can never redirect loopback traffic (P14).
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def resolve_ollama_host(host: str | None = None) -> str:
    """Argument, then ``$WSI_OLLAMA_HOST``, then the default; http(s) loopback only."""
    chosen = host or os.environ.get("WSI_OLLAMA_HOST") or DEFAULT_OLLAMA_HOST
    parsed = urllib.parse.urlparse(chosen)
    if parsed.scheme not in ("http", "https") or parsed.hostname not in _LOOPBACK_HOSTS:
        raise GpuLeaseConfigError(
            "Ollama host must be an http(s) loopback URL (127.0.0.1, localhost or ::1)."
        )
    return chosen.rstrip("/")


@dataclasses.dataclass(frozen=True)
class UnloadReport:
    host: str
    reachable: bool
    loaded_before: tuple[str, ...]
    unloaded: tuple[str, ...]
    foreign: tuple[str, ...]
    still_loaded: tuple[str, ...]
    elapsed_s: float
    unload_errors: tuple[tuple[str, int], ...] = ()


def _get_ps(host: str, timeout_s: float) -> tuple[str, ...]:
    with _OPENER.open(f"{host}/api/ps", timeout=timeout_s) as response:
        body = json.loads(response.read().decode("utf-8"))
    names = []
    for entry in body.get("models") or []:
        name = entry.get("name") or entry.get("model")
        if name:
            names.append(str(name))
    return tuple(names)


def _post_unload(host: str, name: str, timeout_s: float) -> None:
    request = urllib.request.Request(
        f"{host}/api/generate",
        data=json.dumps({"model": name, "keep_alive": 0}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with _OPENER.open(request, timeout=timeout_s) as response:
        response.read()


def unload_ollama_models(
    host: str | None = None,
    *,
    timeout_s: float = 10.0,
    poll_s: float = 0.5,
    request_timeout_s: float = 2.0,
    known_models: tuple[str, ...] = (),
) -> UnloadReport:
    """Unload every loaded Ollama model (``keep_alive: 0``) and wait until none remain.

    Never pulls, creates or deletes a model. Other applications' models are unloaded too
    (the GPU is shared) but named in ``foreign`` and in a logged warning.
    """
    resolved = resolve_ollama_host(host)
    start = time.monotonic()
    try:
        loaded = _get_ps(resolved, request_timeout_s)
    except (urllib.error.URLError, OSError, ValueError, TimeoutError):
        return UnloadReport(resolved, False, (), (), (), (), time.monotonic() - start)
    foreign = tuple(name for name in loaded if name not in known_models)
    if foreign:
        logger.warning(
            "Unloading Ollama models not owned by this app: %s", ", ".join(foreign)
        )
    errors: list[tuple[str, int]] = []
    for name in loaded:
        try:
            _post_unload(resolved, name, request_timeout_s)
        except urllib.error.HTTPError as exc:
            errors.append((name, exc.code))
        except (urllib.error.URLError, OSError, TimeoutError):
            errors.append((name, 0))
    still: tuple[str, ...] = loaded
    deadline = start + max(0.0, timeout_s)
    while loaded:
        try:
            current = _get_ps(resolved, request_timeout_s)
        except (urllib.error.URLError, OSError, ValueError, TimeoutError):
            current = still
        still = tuple(name for name in loaded if name in current)
        if not still:
            break
        if time.monotonic() >= deadline:
            raise GpuBusyError(
                f"GPU busy: Ollama models are still loaded after {timeout_s:.0f} s.",
                reason="ollama_unload_timeout",
            )
        time.sleep(max(poll_s, 0.001))
    return UnloadReport(
        resolved,
        True,
        loaded,
        tuple(name for name in loaded if name not in still),
        foreign,
        still,
        time.monotonic() - start,
        tuple(errors),
    )


# ------------------------------------------------------------ VRAM headroom
def _nvidia_smi_id(device_index: int) -> str:
    """Map a CUDA ordinal through ``CUDA_VISIBLE_DEVICES`` (index or UUID entries)."""
    visible = os.environ.get("CUDA_VISIBLE_DEVICES")
    if visible is None or not visible.strip():
        return str(device_index)
    entries = [entry.strip() for entry in visible.split(",") if entry.strip()]
    if 0 <= device_index < len(entries):
        return entries[device_index]
    return str(device_index)


def query_gpu_memory(
    device_index: int = 0, *, timeout_s: float = 5.0
) -> tuple[int, int] | None:
    """``(free_bytes, total_bytes)`` from nvidia-smi, or None when it cannot be measured.

    Never creates a CUDA context (a context would itself take ~300 MB of VRAM).
    """
    command = [
        "nvidia-smi",
        "--query-gpu=memory.free,memory.total",
        "--format=csv,noheader,nounits",
        "-i",
        _nvidia_smi_id(device_index),
    ]
    try:
        completed = subprocess.run(
            command, capture_output=True, text=True, timeout=timeout_s, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    try:
        line = completed.stdout.strip().splitlines()[0]
        free_mib, total_mib = (int(part.strip()) for part in line.split(","))
    except (IndexError, ValueError):
        return None
    return free_mib * 1024**2, total_mib * 1024**2


@dataclasses.dataclass(frozen=True)
class HeadroomReport:
    measured: bool
    method: str
    device_index: int
    free_bytes: int | None
    total_bytes: int | None
    required_bytes: int
    waited_s: float


def check_cuda_headroom(
    required_bytes: int = DEFAULT_MIN_FREE_BYTES,
    *,
    device_index: int = 0,
    retry_s: float = 30.0,
    poll_s: float = 1.0,
    context_reserve_bytes: int = CUDA_CONTEXT_RESERVE_BYTES,
    query: Callable[[int], tuple[int, int] | None] = query_gpu_memory,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> HeadroomReport:
    """Require ``free >= required + context_reserve``; poll up to ``retry_s`` seconds.

    Returns ``measured=False`` (no error) when nvidia-smi is unavailable.
    """
    need = required_bytes + context_reserve_bytes
    start = clock()
    deadline = start + max(0.0, retry_s)
    while True:
        memory = query(device_index)
        if memory is None:
            return HeadroomReport(
                False,
                "nvidia-smi",
                device_index,
                None,
                None,
                required_bytes,
                clock() - start,
            )
        free, total = memory
        if free >= need:
            return HeadroomReport(
                True,
                "nvidia-smi",
                device_index,
                free,
                total,
                required_bytes,
                clock() - start,
            )
        if clock() >= deadline:
            gib = 1024**3
            raise GpuBusyError(
                f"GPU busy: {free / gib:.1f} GiB free after unloading Ollama models; "
                f"{required_bytes / gib:.1f} GiB required.",
                reason="insufficient_vram",
                free_bytes=free,
                required_bytes=required_bytes,
            )
        sleep(max(poll_s, 0.0))


def lease_required(
    device: str, mode: str = "auto", *, cuda_available: bool | Callable[[], bool]
) -> bool:
    """Whether a run on ``device`` must hold the GPU lease (D-41 matrix, R-26).

    Only the device string and the (lazily evaluated) ``cuda_available`` are used; no CUDA call.
    """
    is_cpu = device == "cpu"
    is_cuda = device == "cuda" or (device.startswith("cuda:") and device[5:].isdigit())
    if mode == "on":
        return True
    if mode == "off":
        if is_cpu:
            return False
        raise GpuLeaseConfigError("GPU lease 'off' is only allowed with device 'cpu'.")
    if mode != "auto":
        raise GpuLeaseConfigError(f"Unknown lease mode: {mode!r}.")
    if is_cpu:
        return False
    if is_cuda:
        return True
    if device == "auto":
        return bool(cuda_available() if callable(cuda_available) else cuda_available)
    raise GpuLeaseConfigError(f"Unsupported device for the GPU lease: {device!r}.")


# ------------------------------------------------------------------------ CLI
def _cmd_status() -> int:
    holder = read_holder()
    if holder is None:
        print(json.dumps({"held": False}))
    else:
        print(json.dumps(dataclasses.asdict(holder)))
    return 0


def _cmd_unload(host: str | None) -> int:
    try:
        report = unload_ollama_models(host)
    except GpuBusyError as exc:
        print(
            json.dumps(
                {"error": "gpu_busy", "reason": exc.reason, "message": str(exc)}
            ),
            file=sys.stderr,
        )
        return 5
    except GpuLeaseConfigError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(dataclasses.asdict(report)))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m wsi_ai.runtime.gpu_lease")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help='print the lease holder JSON or {"held": false}')
    unload = sub.add_parser("unload", help="unload all loaded Ollama models")
    unload.add_argument("--host", default=None, help="loopback Ollama URL")
    args = parser.parse_args(argv)
    if args.command == "status":
        return _cmd_status()
    return _cmd_unload(args.host)


if __name__ == "__main__":
    sys.exit(main())
