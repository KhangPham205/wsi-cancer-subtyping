"""Tests for ``wsi_ai.runtime.gpu_lease`` (D-41): lease, Ollama unload, VRAM headroom.

Every lock path is a tmp path; Ollama is always ``FakeOllama``; ``nvidia-smi`` is faked.
Process-kill and /proc start-tick cases are skipped on Windows (RESEARCH P5).
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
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
