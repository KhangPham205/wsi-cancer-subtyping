"""Process-tree and system memory sampler (Phase 8, D-49). Standard library only, ``/proc`` only.

Importing this module must not pull in torch, timm, numpy or psutil: it is used by the benchmark
and the batch feature CLI, which also run in environments without the ``[ml]`` extra.

:class:`ProcessTreeMemorySampler` is a context manager that samples, on a daemon thread, the
quantities the D-43 worker rule needs:

``system_mem_available_min_mib``
    minimum of ``MemAvailable`` in ``/proc/meminfo``;
``process_tree_peak_rss_mib``
    peak of the summed ``VmRSS`` of the root pid and all its descendants (DataLoader workers);
``process_tree_peak_pss_mib``
    the same sum from ``/proc/<pid>/smaps_rollup`` ``Pss``;
``swap_used_delta_mib``
    ``SwapTotal - SwapFree`` at exit minus at enter (negative when swap was released);
``gpu_used_peak_mib``
    peak of the optional ``gpu_probe()`` (an integer MiB value, or ``None`` to skip a tick).

RSS is an upper bound for a process tree: forked workers share copy-on-write pages, so the sum
counts them more than once; PSS divides shared pages fairly and is the better estimate.  The
extractor's ``process_peak_rss_bytes`` is main-process only and misses worker memory entirely
(D-24); this sampler is what covers the tree (D-49).

Off Linux every measurement is ``None`` and no thread is started.  Pids that vanish between being
listed and being read (``FileNotFoundError``, ``ProcessLookupError``, ``PermissionError``) are
skipped silently; when *no* pid of a sample could be read (a kernel without ``smaps_rollup``, a
restricted ``/proc``) the RSS / PSS value stays ``None``, so the D-43 rule fails closed instead of
treating a missing measurement as ``0``.
"""

from __future__ import annotations

import os
import sys
import threading
from collections.abc import Callable
from types import TracebackType
from typing import Self

_PROC = "/proc"
#: Reading a pid that exited or is not ours: the pid is simply skipped.
_VANISHED = (FileNotFoundError, ProcessLookupError, PermissionError)


def _is_linux() -> bool:
    return sys.platform.startswith("linux")


def _field_kib(path: str, field: str) -> int | None:
    """The ``<field>:  <n> kB`` value of a ``/proc`` file in KiB; ``None`` when the line is absent."""
    with open(path, encoding="ascii", errors="replace") as handle:
        for line in handle:
            if line.startswith(field):
                return int(line.split()[1])
    return None


def _rss_kib(pid: int) -> int:
    """``VmRSS`` of one pid (0 for kernel threads, which have no such line)."""
    return _field_kib(f"{_PROC}/{pid}/status", "VmRSS:") or 0


def _pss_kib(pid: int) -> int:
    return _field_kib(f"{_PROC}/{pid}/smaps_rollup", "Pss:") or 0


def _mem_available_kib() -> int | None:
    return _field_kib(f"{_PROC}/meminfo", "MemAvailable:")


def _swap_used_kib() -> int | None:
    total = _field_kib(f"{_PROC}/meminfo", "SwapTotal:")
    free = _field_kib(f"{_PROC}/meminfo", "SwapFree:")
    return None if total is None or free is None else total - free


def _parent_of(pid: int) -> int | None:
    """The ppid from ``/proc/<pid>/stat``: fields restart after the *last* ``)`` (comm may contain one)."""
    try:
        with open(f"{_PROC}/{pid}/stat", encoding="ascii", errors="replace") as handle:
            rest = handle.read().rpartition(")")[2].split()
        return int(rest[1])
    except (*_VANISHED, IndexError, ValueError):
        return None


def _descendants(root: int) -> list[int]:
    """Every transitive child of ``root`` found by walking the ppid links of ``/proc/*/stat``."""
    children: dict[int, list[int]] = {}
    try:
        names = os.listdir(_PROC)
    except OSError:
        return []
    for name in names:
        if not name.isdigit():
            continue
        parent = _parent_of(int(name))
        if parent is not None:
            children.setdefault(parent, []).append(int(name))
    found: list[int] = []
    stack = [root]
    while stack:
        for child in children.get(stack.pop(), ()):
            found.append(child)
            stack.append(child)
    return found


def _sum_kib(reader: Callable[[int], int], pids: list[int]) -> int | None:
    """The summed value over the pids that could be read; ``None`` when none could (never a fake ``0``)."""
    total = 0
    seen = False
    for pid in pids:
        try:
            total += reader(pid)
            seen = True
        except _VANISHED:
            continue
    return total if seen else None


def _mib(kib: float | None) -> float | None:
    return None if kib is None else round(kib / 1024.0, 1)


class ProcessTreeMemorySampler:
    """Context manager sampling system and process-tree memory every ``interval_s`` seconds.

    ``root_pid`` defaults to the current process.  One sample is taken on enter (before the thread
    starts) and one on exit (after it stopped), so even a block shorter than ``interval_s`` yields a
    measurement.  ``summary()`` may be called at any time; before the sampler was entered every
    measurement is ``None``.
    """

    def __init__(
        self,
        interval_s: float = 0.5,
        *,
        root_pid: int | None = None,
        gpu_probe: Callable[[], int | None] | None = None,
    ) -> None:
        if not interval_s > 0:
            raise ValueError("interval_s must be positive")
        self.interval_s = float(interval_s)
        self.root_pid = os.getpid() if root_pid is None else int(root_pid)
        self._gpu_probe = gpu_probe
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._available_min_kib: int | None = None
        self._rss_peak_kib: int | None = None
        self._pss_peak_kib: int | None = None
        self._gpu_peak: int | None = None
        self._swap_start_kib: int | None = None
        self._swap_end_kib: int | None = None

    # -- sampling -------------------------------------------------------------
    def _sample(self) -> None:
        pids = [self.root_pid, *_descendants(self.root_pid)]
        rss = _sum_kib(_rss_kib, pids)
        pss = _sum_kib(_pss_kib, pids)
        try:
            available = _mem_available_kib()
        except OSError:
            available = None
        gpu: int | None = None
        if self._gpu_probe is not None:
            try:
                value = self._gpu_probe()
            except Exception:  # noqa: BLE001 - a broken probe must never take the measurement down
                value = None
            gpu = None if value is None else int(value)
        with self._lock:
            if rss is not None:
                self._rss_peak_kib = rss if self._rss_peak_kib is None else max(self._rss_peak_kib, rss)
            if pss is not None:
                self._pss_peak_kib = pss if self._pss_peak_kib is None else max(self._pss_peak_kib, pss)
            if available is not None:
                self._available_min_kib = (
                    available if self._available_min_kib is None else min(self._available_min_kib, available)
                )
            if gpu is not None:
                self._gpu_peak = gpu if self._gpu_peak is None else max(self._gpu_peak, gpu)

    def _loop(self) -> None:
        while not self._stop.wait(self.interval_s):
            self._sample()

    # -- lifecycle ------------------------------------------------------------
    def __enter__(self) -> Self:
        if not _is_linux():
            return self
        try:
            self._swap_start_kib = _swap_used_kib()
        except OSError:
            self._swap_start_kib = None
        self._sample()
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="process-tree-memory-sampler", daemon=True)
        self._thread.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if self._thread is None:
            return
        self._stop.set()
        self._thread.join()
        self._sample()
        try:
            self._swap_end_kib = _swap_used_kib()
        except OSError:
            self._swap_end_kib = None

    # -- result ---------------------------------------------------------------
    def summary(self) -> dict[str, float | int | None]:
        """The six D-49 keys; memory values in MiB rounded to one decimal, ``None`` when not measured."""
        with self._lock:
            swap_delta = (
                None
                if self._swap_start_kib is None or self._swap_end_kib is None
                else self._swap_end_kib - self._swap_start_kib
            )
            return {
                "sampler_interval_s": self.interval_s,
                "system_mem_available_min_mib": _mib(self._available_min_kib),
                "process_tree_peak_rss_mib": _mib(self._rss_peak_kib),
                "process_tree_peak_pss_mib": _mib(self._pss_peak_kib),
                "swap_used_delta_mib": _mib(swap_delta),
                "gpu_used_peak_mib": self._gpu_peak,
            }
