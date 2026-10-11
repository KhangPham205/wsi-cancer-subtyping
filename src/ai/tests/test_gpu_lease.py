"""Tests for ``wsi_ai.runtime.gpu_lease`` (D-41): lease, Ollama unload, VRAM headroom.

Every lock path is a tmp path; Ollama is always ``FakeOllama``; ``nvidia-smi`` is faked.
Process-kill and /proc start-tick cases are skipped on Windows (RESEARCH P5).
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest
from fake_ollama import FakeOllama

from wsi_ai.runtime import filelock, gpu_lease
from wsi_ai.runtime.gpu_lease import (
    HOLDER_SCHEMA,
    GpuBusyError,
    GpuLease,
    GpuLeaseConfigError,
    LeaseHolder,
    check_cuda_headroom,
    lease_required,
    query_gpu_memory,
    read_holder,
    resolve_ollama_host,
    unload_ollama_models,
)

AI_ROOT = Path(__file__).resolve().parents[1]
POSIX_ONLY = pytest.mark.skipif(
    sys.platform == "win32", reason="POSIX flock / signals (P5)"
)


def _lease(
    path: Path, purpose: str = "test", kind: str = "cli", hid: str = "h1"
) -> GpuLease:
    return GpuLease(path, holder_kind=kind, holder_id=hid, purpose=purpose)


def _child_env(jobs_dir: Path) -> dict[str, str]:
    env = dict(os.environ)
    env["WSI_JOBS_DIR"] = str(jobs_dir)
    env["PYTHONPATH"] = str(AI_ROOT)
    return env


# ------------------------------------------------------------------ Task 1
def test_acquire_release_sidecar_schema(tmp_path):
    lock = tmp_path / "gpu.lock"
    lease = _lease(lock, purpose="encode")
    assert not lease.held
    lease.acquire()
    assert lease.held
    sidecar = tmp_path / "gpu.lock.json"
    raw = json.loads(sidecar.read_text())
    assert raw["schema"] == HOLDER_SCHEMA == "gpu-lease-holder/1"
    for field in dataclasses.fields(LeaseHolder):
        assert field.name in raw
    assert raw["pid"] == os.getpid()
    assert raw["acquired_at"].endswith("Z") and raw["updated_at"].endswith("Z")
    assert raw["purpose"] == "encode"
    holder = read_holder(lock)
    assert holder is not None and holder.pid == os.getpid()
    lease.release()
    assert not lease.held
    assert not sidecar.exists()


def test_second_lease_same_process_times_out_with_holder(tmp_path):
    lock = tmp_path / "gpu.lock"
    first = _lease(lock, purpose="first-purpose").acquire()
    try:
        second = _lease(lock, purpose="other", hid="h2")
        with pytest.raises(GpuBusyError) as err:
            second.acquire(timeout_s=0.3, poll_s=0.05)
        assert err.value.reason == "lease_timeout"
        assert err.value.error_code == "gpu_busy"
        assert err.value.holder is not None
        assert err.value.holder.purpose == "first-purpose"
        message = str(err.value)
        assert re.match(
            r"GPU busy: held by cli 'first-purpose' \(pid \d+\) since .+; waited \d+ s\.",
            message,
        )
        assert "/" not in message
        start = time.monotonic()
        with pytest.raises(GpuBusyError):
            second.acquire(timeout_s=0.0)
        assert time.monotonic() - start < 0.5
    finally:
        first.release()


def test_relative_lock_path_rejected(tmp_path):
    with pytest.raises(ValueError):
        GpuLease(Path("rel/gpu.lock"), holder_kind="cli", holder_id="x", purpose="p")
    with pytest.raises(ValueError):
        GpuLease(
            tmp_path / "gpu.lock", holder_kind="daemon", holder_id="x", purpose="p"
        )


def test_read_holder_ignores_dead_pid(tmp_path):
    lock = tmp_path / "gpu.lock"
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    sidecar = tmp_path / "gpu.lock.json"
    sidecar.write_text(
        json.dumps(
            {
                "schema": HOLDER_SCHEMA,
                "holder_kind": "job",
                "holder_id": "dead",
                "pid": proc.pid,
                "purpose": "ghost",
                "job_type": None,
                "acquired_at": "2026-01-01T00:00:00.000000Z",
                "updated_at": "2026-01-01T00:00:00.000000Z",
                "progress": None,
                "hostname": "h",
                "proc_start_ticks": None,
            }
        )
    )
    assert read_holder(lock) is None
    # own pid but wrong start ticks (PID reuse) is stale on Linux
    if filelock.proc_start_ticks(os.getpid()) is not None:
        raw = json.loads(sidecar.read_text())
        raw["pid"] = os.getpid()
        raw["proc_start_ticks"] = filelock.proc_start_ticks(os.getpid()) + 1
        sidecar.write_text(json.dumps(raw))
        assert read_holder(lock) is None
    sidecar.write_text("not json")
    assert read_holder(lock) is None


def test_read_holder_never_probes_flock(tmp_path, monkeypatch):
    lock = tmp_path / "gpu.lock"
    lease = _lease(lock, purpose="held").acquire()
    try:

        def boom(*_a, **_k):
            raise AssertionError("read_holder must not probe the flock")

        monkeypatch.setattr(filelock.FileLock, "try_acquire", boom)
        try:
            import fcntl

            monkeypatch.setattr(fcntl, "flock", boom)
        except ImportError:
            pass
        holder = read_holder(lock)
        assert holder is not None and holder.purpose == "held"
        assert GpuLease.read_holder(lock) is not None
    finally:
        monkeypatch.undo()
        lease.release()


def test_gpu_lease_status_cli(tmp_path):
    jobs = tmp_path / "jobs"
    jobs.mkdir()
    env = _child_env(jobs)
    out = subprocess.run(
        [sys.executable, "-m", "wsi_ai.runtime.gpu_lease", "status"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
        cwd=AI_ROOT,
    )
    assert json.loads(out.stdout) == {"held": False}

    holder_code = textwrap.dedent(
        """
        import sys, time
        from pathlib import Path
        from wsi_ai.runtime.gpu_lease import GpuLease
        lease = GpuLease(Path(sys.argv[1]), holder_kind="job", holder_id="child", purpose="child-job")
        lease.acquire()
        print("ready", flush=True)
        time.sleep(30)
        """
    )
    child = subprocess.Popen(
        [sys.executable, "-c", holder_code, str(jobs / "gpu.lock")],
        env=env,
        stdout=subprocess.PIPE,
        text=True,
        cwd=AI_ROOT,
    )
    try:
        assert child.stdout.readline().strip() == "ready"
        out = subprocess.run(
            [sys.executable, "-m", "wsi_ai.runtime.gpu_lease", "status"],
            env=env,
            capture_output=True,
            text=True,
            check=True,
            cwd=AI_ROOT,
        )
        data = json.loads(out.stdout)
        assert data["pid"] == child.pid and data["purpose"] == "child-job"
    finally:
        child.kill()
        child.wait()


# ------------------------------------------------------------------ Task 2
def _paths(fake: FakeOllama) -> list[tuple[str, str]]:
    return [(m, p) for m, p, _ in fake.requests]


def test_unload_unloads_all_and_polls(caplog):
    own = "qwen2.5:7b-instruct-q4_K_M"
    with FakeOllama([own, "other:1b"], unload_delay_s=0.3) as fake:
        with caplog.at_level("WARNING", logger="wsi_ai.runtime.gpu_lease"):
            report = unload_ollama_models(
                fake.url, timeout_s=5.0, poll_s=0.05, known_models=(own,)
            )
        assert report.reachable is True
        assert set(report.loaded_before) == {own, "other:1b"}
        assert set(report.unloaded) == {own, "other:1b"}
        assert report.still_loaded == ()
        assert report.foreign == ("other:1b",)
        assert any("other:1b" in r.getMessage() for r in caplog.records)
        sequence = _paths(fake)
        assert sequence[0] == ("GET", "/api/ps")
        posts = [r for r in fake.requests if r[0] == "POST"]
        assert len(posts) == 2
        assert all(p == "/api/generate" and b["keep_alive"] == 0 for _, p, b in posts)
        assert sequence[3:] and all(s == ("GET", "/api/ps") for s in sequence[3:])
        assert not fake.loaded
        assert all(path != "/api/pull" for _, path in sequence)


def test_unload_unreachable_no_error():
    start = time.monotonic()
    report = unload_ollama_models("http://127.0.0.1:9", timeout_s=1.0)
    assert report.reachable is False
    assert report.loaded_before == ()
    assert time.monotonic() - start < 5.0


def test_unload_timeout_raises_gpu_busy():
    with (
        FakeOllama(["m:1b"], ignore_unload=True) as fake,
        pytest.raises(GpuBusyError) as err,
    ):
        unload_ollama_models(fake.url, timeout_s=0.5, poll_s=0.05)
    assert err.value.reason == "ollama_unload_timeout"


def test_unload_nothing_loaded_no_requests():
    with FakeOllama([]) as fake:
        report = unload_ollama_models(fake.url, timeout_s=1.0)
        assert report.reachable is True and report.loaded_before == ()
        assert [r for r in fake.requests if r[0] == "POST"] == []


def test_unload_never_calls_pull():
    for kwargs in ({}, {"ignore_unload": True}):
        with FakeOllama(["a:1b"], **kwargs) as fake:
            try:
                unload_ollama_models(fake.url, timeout_s=0.3, poll_s=0.05)
            except GpuBusyError:
                pass
            assert all(path != "/api/pull" for _, path in _paths(fake))
    assert "api/pull" not in Path(gpu_lease.__file__).read_text()


def test_resolve_ollama_host_loopback_only(monkeypatch):
    for ok in ("http://localhost:11434", "http://127.0.0.1:1", "http://[::1]:11434"):
        assert resolve_ollama_host(ok) == ok
    for bad in ("http://10.0.0.5:11434", "http://example.com", "ftp://127.0.0.1"):
        with pytest.raises(GpuLeaseConfigError):
            resolve_ollama_host(bad)
    monkeypatch.setenv("WSI_OLLAMA_HOST", "http://localhost:5")
    assert resolve_ollama_host() == "http://localhost:5"
    assert resolve_ollama_host("http://127.0.0.1:6") == "http://127.0.0.1:6"
    monkeypatch.delenv("WSI_OLLAMA_HOST")
    assert resolve_ollama_host() == gpu_lease.DEFAULT_OLLAMA_HOST


def test_unload_ignores_proxy_env(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    with FakeOllama(["a:1b"]) as fake:
        report = unload_ollama_models(fake.url, timeout_s=2.0, poll_s=0.05)
        assert report.reachable is True and report.unloaded == ("a:1b",)


# ------------------------------------------------------------------ Task 3
RESERVE = gpu_lease.CUDA_CONTEXT_RESERVE_BYTES
GIB = 1024**3


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def test_headroom_ok_retry_and_fail():
    required = 2 * GIB
    clock = _Clock()
    report = check_cuda_headroom(
        required,
        query=lambda _i: (required + RESERVE, 4 * GIB),
        clock=clock,
        sleep=clock.sleep,
    )
    assert report.measured is True and report.free_bytes == required + RESERVE

    with pytest.raises(GpuBusyError) as err:
        check_cuda_headroom(
            required,
            retry_s=0.0,
            query=lambda _i: (required + RESERVE - 1, 4 * GIB),
            clock=clock,
            sleep=clock.sleep,
        )
    assert err.value.reason == "insufficient_vram"
    assert err.value.free_bytes == required + RESERVE - 1
    assert err.value.required_bytes == required
    assert "GiB free after unloading Ollama models" in str(err.value)
    assert "2.0 GiB required." in str(err.value)

    calls = []

    def flaky(_i):
        calls.append(1)
        free = required + RESERVE if len(calls) >= 3 else RESERVE
        return free, 4 * GIB

    clock = _Clock()
    report = check_cuda_headroom(
        required, retry_s=30.0, poll_s=1.0, query=flaky, clock=clock, sleep=clock.sleep
    )
    assert len(calls) == 3 and report.waited_s > 0


def test_headroom_unmeasured_no_error(monkeypatch):
    report = check_cuda_headroom(query=lambda _i: None)
    assert report.measured is False
    monkeypatch.setenv("PATH", "")
    assert query_gpu_memory(0) is None


def test_cuda_visible_devices_mapping(monkeypatch):
    seen = []

    class Done:
        returncode = 0
        stdout = "1024, 4096\n"

    def fake_run(command, **_kw):
        seen.append(command)
        return Done()

    monkeypatch.setattr(gpu_lease.subprocess, "run", fake_run)
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "2,0")
    assert query_gpu_memory(1) == (1024 * 1024**2, 4096 * 1024**2)
    assert seen[-1][-2:] == ["-i", "0"]
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "GPU-abc-123")
    query_gpu_memory(0)
    assert seen[-1][-2:] == ["-i", "GPU-abc-123"]
    monkeypatch.delenv("CUDA_VISIBLE_DEVICES")
    query_gpu_memory(0)
    assert seen[-1][-2:] == ["-i", "0"]


def test_lease_required_matrix():
    for device in ("cpu", "cuda", "cuda:1"):
        assert lease_required(device, "on", cuda_available=False) is True
    assert lease_required("cpu", "off", cuda_available=True) is False
    with pytest.raises(GpuLeaseConfigError):
        lease_required("cuda", "off", cuda_available=True)
    assert lease_required("cpu", "auto", cuda_available=True) is False
    assert lease_required("cuda", "auto", cuda_available=False) is True
    assert lease_required("cuda:1", "auto", cuda_available=False) is True
    calls = []

    def probe() -> bool:
        calls.append(1)
        return True

    assert lease_required("cpu", "auto", cuda_available=probe) is False
    assert lease_required("cuda", "auto", cuda_available=probe) is True
    assert calls == []
    assert lease_required("auto", "auto", cuda_available=probe) is True
    assert calls == [1]
    assert lease_required("auto", "auto", cuda_available=False) is False
    with pytest.raises(GpuLeaseConfigError):
        lease_required("mps", "auto", cuda_available=True)


@POSIX_ONLY
def test_lock_released_on_process_kill(tmp_path):
    lock = tmp_path / "gpu.lock"
    code = textwrap.dedent(
        """
        import sys, time
        from pathlib import Path
        from wsi_ai.runtime.gpu_lease import GpuLease
        GpuLease(Path(sys.argv[1]), holder_kind="job", holder_id="k", purpose="doomed").acquire()
        print("ready", flush=True)
        time.sleep(60)
        """
    )
    env = _child_env(tmp_path)
    child = subprocess.Popen(
        [sys.executable, "-c", code, str(lock)],
        env=env,
        stdout=subprocess.PIPE,
        text=True,
        cwd=AI_ROOT,
    )
    try:
        assert child.stdout.readline().strip() == "ready"
        assert read_holder(lock) is not None
        child.send_signal(signal.SIGKILL)
        child.wait()
        lease = _lease(lock, purpose="after").acquire(timeout_s=2.0, poll_s=0.05)
        assert lease.held
        lease.release()
        assert read_holder(lock) is None
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()


def test_on_wait_called_while_waiting(tmp_path):
    lock = tmp_path / "gpu.lock"
    first = _lease(lock, purpose="busy").acquire()
    calls = []
    try:
        with pytest.raises(GpuBusyError):
            _lease(lock, hid="w").acquire(
                timeout_s=2.5, poll_s=0.1, on_wait=calls.append
            )
    finally:
        first.release()
    assert 1 <= len(calls) <= 3  # ceil(2.5 / 2) + 1
    assert calls[0] is not None and calls[0].purpose == "busy"


def test_update_holder_progress(tmp_path):
    lock = tmp_path / "gpu.lock"
    lease = _lease(lock).acquire()
    try:
        before = read_holder(lock)
        time.sleep(0.01)
        lease.update_holder(progress={"done": 3, "total": 10})
        after = read_holder(lock)
        assert after.progress == {"done": 3, "total": 10}
        assert after.updated_at > before.updated_at
        assert after.acquired_at == before.acquired_at
    finally:
        lease.release()


def test_gpu_lease_module_stdlib_only():
    out = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, wsi_ai.runtime.gpu_lease; "
            + "print('numpy' in sys.modules, 'torch' in sys.modules)",
        ],
        env=_child_env(Path(os.environ["WSI_JOBS_DIR"])),
        capture_output=True,
        text=True,
        check=True,
        cwd=AI_ROOT,
    )
    assert out.stdout.strip() == "False False"


def test_acquire_releases_lock_when_sidecar_write_fails(tmp_path, monkeypatch):
    lock = tmp_path / "gpu.lock"
    failing = _lease(lock)

    def boom(*_a, **_k):
        raise OSError("disk full")

    monkeypatch.setattr(failing, "_write_sidecar", boom)
    with pytest.raises(OSError):
        failing.acquire()
    assert not failing.held
    monkeypatch.undo()
    other = _lease(lock, hid="h2").acquire()
    other.release()
