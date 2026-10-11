"""One advisory file lock and one process-liveness rule (D-40).

Shared by the feature-cache writer, the GPU lease (05-09), the test lock (05-15) and
Phase 11/14. Standard library only: importing this module must not pull in numpy or
torch (R-42, XR-08).

``FileLock`` uses ``fcntl.flock(LOCK_EX | LOCK_NB)`` where available: the kernel drops the
lock when the holder dies, so a crash never leaves a stale lock. Without ``fcntl``
(Windows) it falls back to an ``O_EXCL`` marker file that is unlinked on ``release``;
that fallback does **not** self-heal after a crash (a stale file stays until removed), so
crash-safety claims only hold on POSIX (RESEARCH P5).
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from types import TracebackType
from typing import Self

_STILL_ACTIVE = 259
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
# /proc/<pid>/stat: after the closing ")" of comm the fields restart at field 3 (state),
# so field 22 (starttime) is index 19 of the remainder.
_START_TICKS_INDEX = 19


class LockBusyError(RuntimeError):
    """The lock is held by someone else (message names only the lock file's basename)."""


def _fcntl_module():
    try:
        import fcntl
    except ImportError:  # pragma: no cover - non-POSIX fallback
        return None
    return fcntl


class FileLock:
    """Exclusive advisory lock on ``path`` (created, with parents, on first use)."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._fd: int | None = None
        self._exclusive_file = False

    @property
    def held(self) -> bool:
        return self._fd is not None

    @staticmethod
    def uses_flock() -> bool:
        """True when the kernel-backed ``flock`` is used, False for the O_EXCL fallback."""
        return _fcntl_module() is not None

    def try_acquire(self) -> bool:
        """Take the lock without waiting; True when held afterwards."""
        if self._fd is not None:
            return True
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fcntl = _fcntl_module()
        if fcntl is None:  # pragma: no cover - non-POSIX fallback
            try:
                self._fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                return False
            self._exclusive_file = True
            return True
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            return False
        self._fd = fd
        return True

    def acquire(self, timeout_s: float = 0.0, poll_s: float = 0.1) -> FileLock:
        """Poll ``try_acquire`` for up to ``timeout_s`` seconds, then raise ``LockBusyError``."""
        deadline = time.monotonic() + max(0.0, timeout_s)
        while not self.try_acquire():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise LockBusyError(f"Lock busy: {self.path.name}")
            time.sleep(min(max(poll_s, 0.001), remaining))
        return self

    def release(self) -> None:
        if self._fd is None:
            return
        try:
            os.close(self._fd)  # closing the fd releases the flock
        finally:
            self._fd = None
            if self._exclusive_file:
                self._exclusive_file = False
                self.path.unlink(missing_ok=True)

    def __enter__(self) -> Self:
        return self.acquire()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.release()


def _parse_stat_start_ticks(stat_line: str) -> int | None:
    """Field 22 (``starttime``) of a ``/proc/<pid>/stat`` line.

    ``comm`` (field 2) may contain spaces and ``)``, so split after the LAST ``)``.
    """
    close = stat_line.rfind(")")
    if close < 0:
        return None
    fields = stat_line[close + 1 :].split()
    try:
        return int(fields[_START_TICKS_INDEX])
    except (IndexError, ValueError):
        return None


def proc_start_ticks(pid: int) -> int | None:
    """Clock ticks since boot at which ``pid`` started (Linux); None elsewhere or on error."""
    if not sys.platform.startswith("linux"):
        return None
    try:
        raw = Path(f"/proc/{int(pid)}/stat").read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return None
    return _parse_stat_start_ticks(raw)


_proc_start_ticks = proc_start_ticks  # pid_alive's parameter of the same name shadows the function


def _windows_pid_alive(pid: int) -> bool:  # pragma: no cover - exercised on Windows only
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return False
    try:
        code = wintypes.DWORD()
        ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        return bool(ok) and code.value == _STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def pid_alive(pid: int | None, proc_start_ticks: int | None = None) -> bool:
    """Whether ``pid`` names a live process (the one liveness rule; Phase 14 adopts it).

    ``os.kill(pid, 0)`` is not a probe on Windows (``0 == CTRL_C_EVENT``), so Windows uses
    ``OpenProcess``/``GetExitCodeProcess``. On Linux an optional ``proc_start_ticks`` guards
    against PID reuse: a live pid whose start time differs is a different process.
    """
    if not pid or pid < 0:
        return False
    if sys.platform == "win32":
        return _windows_pid_alive(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    if proc_start_ticks is not None:
        ticks = _proc_start_ticks(pid)
        if ticks is not None and ticks != proc_start_ticks:
            return False
    return True
