"""Tests of the torch-free process-tree memory sampler (Phase 8 plan 08-11, D-49).

Everything is measured on this host's ``/proc``; no value is a performance claim.
"""

from __future__ import annotations

import multiprocessing
import subprocess
import sys
import time

import pytest

from wsi_ai.runtime import memory
from wsi_ai.runtime.memory import ProcessTreeMemorySampler

LINUX = sys.platform.startswith("linux")
SUMMARY_KEYS = {
    "sampler_interval_s",
    "system_mem_available_min_mib",
    "process_tree_peak_rss_mib",
    "process_tree_peak_pss_mib",
    "swap_used_delta_mib",
    "gpu_used_peak_mib",
}
ALLOC_MIB = 64


def _child_allocate(ready, release) -> None:
    """Allocate and touch ~64 MiB, announce it, then wait to be released (spawn target: stdlib only)."""
    block = bytearray(b"\x01") * (ALLOC_MIB * 1024 * 1024)
    ready.set()
    release.wait(30)
    del block


def _kib(path: str, field: str) -> int:
    with open(path) as handle:
        for line in handle:
            if line.startswith(field):
                return int(line.split()[1])
    raise AssertionError(f"{field} not found in {path}")


@pytest.mark.skipif(not LINUX, reason="/proc sampling is Linux only")
def test_process_tree_sampler_counts_children():
    context = multiprocessing.get_context("spawn")
    ready, release = context.Event(), context.Event()
    child = context.Process(target=_child_allocate, args=(ready, release))
    with ProcessTreeMemorySampler(interval_s=0.05) as sampler:
        child.start()
        try:
            assert ready.wait(60), "the child never finished allocating"
            time.sleep(0.3)  # at least a few sampler ticks with the child resident
            main_rss_mib = _kib("/proc/self/status", "VmRSS:") / 1024
            main_pss_mib = _kib("/proc/self/smaps_rollup", "Pss:") / 1024
        finally:
            release.set()
            child.join(30)
    summary = sampler.summary()
    assert summary["process_tree_peak_rss_mib"] >= main_rss_mib + 48
    assert summary["process_tree_peak_pss_mib"] >= main_pss_mib + 48
    assert summary["system_mem_available_min_mib"] > 0
    assert isinstance(summary["swap_used_delta_mib"], float)


def test_summary_keys_and_gpu_probe():
    with ProcessTreeMemorySampler(interval_s=0.05) as plain:
        pass
    assert set(plain.summary()) == SUMMARY_KEYS
    assert plain.summary()["sampler_interval_s"] == 0.05
    assert plain.summary()["gpu_used_peak_mib"] is None

    readings = iter([100, None, 4096, 512])
    with ProcessTreeMemorySampler(interval_s=0.01, gpu_probe=lambda: next(readings, 512)) as probed:
        time.sleep(0.1)
    assert set(probed.summary()) == SUMMARY_KEYS
    assert probed.summary()["gpu_used_peak_mib"] == 4096

    # a failing probe never breaks the sampler
    def broken() -> int:
        raise RuntimeError("no gpu")

    with ProcessTreeMemorySampler(interval_s=0.01, gpu_probe=broken) as safe:
        time.sleep(0.05)
    assert safe.summary()["gpu_used_peak_mib"] is None

    # before it is entered every measurement is None, never a stale or invented number
    fresh = ProcessTreeMemorySampler(interval_s=0.5).summary()
    assert set(fresh) == SUMMARY_KEYS and fresh["sampler_interval_s"] == 0.5
    assert all(v is None for k, v in fresh.items() if k != "sampler_interval_s")


def test_off_linux_returns_none(monkeypatch):
    monkeypatch.setattr(memory, "_is_linux", lambda: False)
    probe_calls: list[int] = []
    with ProcessTreeMemorySampler(interval_s=0.01, gpu_probe=lambda: probe_calls.append(1) or 1) as sampler:
        pass
    summary = sampler.summary()
    assert set(summary) == SUMMARY_KEYS
    assert summary["sampler_interval_s"] == 0.01
    assert all(v is None for k, v in summary.items() if k != "sampler_interval_s")
    assert sampler._thread is None, "no thread may start off Linux"
    assert probe_calls == []


@pytest.mark.skipif(not LINUX, reason="/proc sampling is Linux only")
def test_vanished_pid_is_skipped(monkeypatch):
    # a pid that never existed and one that vanishes between listing and reading
    gone = 2**22 + 12345
    monkeypatch.setattr(memory, "_descendants", lambda root: [gone])
    real_rss = memory._rss_kib

    def flaky_rss(pid: int) -> int:
        if pid == gone:
            raise ProcessLookupError(pid)
        return real_rss(pid)

    monkeypatch.setattr(memory, "_rss_kib", flaky_rss)
    with ProcessTreeMemorySampler(interval_s=0.01) as sampler:
        time.sleep(0.05)
    assert sampler.summary()["process_tree_peak_rss_mib"] > 0
    for exc in (FileNotFoundError, PermissionError, ProcessLookupError):
        monkeypatch.setattr(memory, "_pss_kib", lambda pid, exc=exc: (_ for _ in ()).throw(exc(pid)))
        with ProcessTreeMemorySampler(interval_s=0.01) as other:
            pass
        # WR-03: nothing readable is "not measured" (None), never a fake 0.0 that would pass the D-43 memory limits
        assert other.summary()["process_tree_peak_pss_mib"] is None
        assert other.summary()["process_tree_peak_rss_mib"] > 0  # RSS was still readable

    # a negative swap delta is reported as negative
    values = iter([5000, 3000])
    monkeypatch.setattr(memory, "_swap_used_kib", lambda: next(values))
    with ProcessTreeMemorySampler(interval_s=10) as swap:
        pass
    assert swap.summary()["swap_used_delta_mib"] < 0


def test_sum_kib_is_none_when_no_pid_could_be_read():
    """WR-03: an all-unreadable tree is 'not measured', so the D-43 memory rule fails closed (cohort_parameters)."""
    def unreadable(pid: int) -> int:
        raise FileNotFoundError(pid)

    assert memory._sum_kib(unreadable, [1, 2, 3]) is None
    assert memory._sum_kib(unreadable, []) is None
    assert memory._sum_kib(lambda pid: 0, [1]) == 0  # a genuinely read zero (a kernel thread) is still a measurement
    assert memory._sum_kib(lambda pid: 5 if pid == 2 else (_ for _ in ()).throw(PermissionError(pid)), [1, 2]) == 5


def test_memory_module_imports_without_torch():
    code = (
        "import sys, wsi_ai.runtime.memory;"
        "assert 'torch' not in sys.modules, 'torch imported';"
        "assert 'timm' not in sys.modules, 'timm imported'"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
