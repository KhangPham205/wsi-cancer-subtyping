"""Tests for ``wsi_ai.runtime.filelock`` (D-40): FileLock, pid_alive, proc_start_ticks.

fcntl- and /proc-dependent cases are skipped on hosts without them (RESEARCH P5).
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest
from wsi_ai.runtime import filelock
from wsi_ai.runtime.filelock import FileLock, LockBusyError, pid_alive, proc_start_ticks

AI_ROOT = Path(__file__).resolve().parents[1]

try:
    import fcntl  # noqa: F401

    HAS_FCNTL = True
except ImportError:
    HAS_FCNTL = False


def test_try_acquire_and_release(tmp_path):
    path = tmp_path / "sub" / "x.lock"
    first = FileLock(path)
    second = FileLock(path)
    assert not first.held
    assert first.try_acquire() is True
    assert first.held
    assert second.try_acquire() is False
    assert not second.held
    first.release()
    assert not first.held
    assert second.try_acquire() is True
    second.release()


def test_context_manager_releases(tmp_path):
    path = tmp_path / "x.lock"
    with FileLock(path) as lock:
        assert lock.held
        assert FileLock(path).try_acquire() is False
    probe = FileLock(path)
    assert probe.try_acquire() is True
    probe.release()


def test_acquire_timeout_raises_lock_busy(tmp_path):
    path = tmp_path / "x.lock"
    holder = FileLock(path)
    assert holder.try_acquire()
    try:
        started = time.monotonic()
        with pytest.raises(LockBusyError) as info:
            FileLock(path).acquire(timeout_s=0.3, poll_s=0.05)
        assert time.monotonic() - started >= 0.25
        assert "x.lock" in str(info.value)
        assert str(tmp_path) not in str(info.value)
    finally:
        holder.release()


@pytest.mark.skipif(not HAS_FCNTL, reason="kernel-released flock needs fcntl")
def test_lock_released_when_holder_process_dies(tmp_path):
    path = tmp_path / "x.lock"
    script = textwrap.dedent(
        """
        import sys, time
        from pathlib import Path
        from wsi_ai.runtime.filelock import FileLock
        lock = FileLock(Path(sys.argv[1]))
        assert lock.try_acquire()
        print("held", flush=True)
        time.sleep(60)
        """
    )
    env = {**os.environ, "PYTHONPATH": str(AI_ROOT) + os.pathsep + os.environ.get("PYTHONPATH", "")}
    child = subprocess.Popen(
        [sys.executable, "-c", script, str(path)],
        stdout=subprocess.PIPE,
        text=True,
        env=env,
    )
    try:
        assert child.stdout.readline().strip() == "held"
        assert FileLock(path).try_acquire() is False
        child.kill()
        child.wait(timeout=30)
        parent = FileLock(path)
        assert parent.acquire(timeout_s=5.0, poll_s=0.05).held
        parent.release()
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=30)
        child.stdout.close()


def test_pid_alive_cross_platform():
    assert pid_alive(os.getpid()) is True
    assert pid_alive(None) is False
    assert pid_alive(0) is False
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait(timeout=60)
    assert pid_alive(child.pid) is False


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="/proc is Linux-only")
def test_proc_start_ticks_parses_comm_with_parens():
    fields_after_comm = ["S", "1"] + ["0"] * 17 + ["987654"] + ["0"] * 10
    line = "123 (a) b)) " + " ".join(fields_after_comm)
    # fields 3.. restart after the LAST ")": field 22 is the 20th remaining token
    assert filelock._parse_stat_start_ticks(line) == 987654
    ticks = proc_start_ticks(os.getpid())
    assert isinstance(ticks, int)
    assert pid_alive(os.getpid(), proc_start_ticks=ticks) is True
    assert pid_alive(os.getpid(), proc_start_ticks=ticks + 1) is False


def test_parse_stat_start_ticks_rejects_garbage():
    assert filelock._parse_stat_start_ticks("no parenthesis here") is None
    assert filelock._parse_stat_start_ticks("1 (a) S 1") is None


def test_proc_start_ticks_is_none_off_linux():
    if sys.platform.startswith("linux"):
        pytest.skip("Linux reads /proc")
    assert proc_start_ticks(os.getpid()) is None


def test_filelock_module_stdlib_only():
    code = (
        "import sys, wsi_ai.runtime.filelock; "
        "assert 'numpy' not in sys.modules and 'torch' not in sys.modules"
    )
    env = {**os.environ, "PYTHONPATH": str(AI_ROOT) + os.pathsep + os.environ.get("PYTHONPATH", "")}
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
