"""gpu_session ordering and lease/mode matrix (D-44, R-26). Lease, Ollama, nvidia-smi are faked."""

from __future__ import annotations

import argparse

import pytest

from wsi_ai.runtime import device
from wsi_ai.runtime import gpu_session as gs
from wsi_ai.runtime.gpu_lease import GpuLeaseConfigError, HeadroomReport, UnloadReport


class RecordingLease:
    events: list[str] = []

    def __init__(self, lock_path, **kwargs):
        self.waited_s = 0.0

    def acquire(self, wait_s, on_wait=None):
        self.events.append("lease_acquired")
        return self

    def release(self):
        self.events.append("lease_released")


@pytest.fixture
def events(monkeypatch):
    log: list[str] = []
    RecordingLease.events = log

    def unload(host=None):
        log.append("unload")
        return UnloadReport("http://127.0.0.1:9", True, ("m",), ("m",), (), (), 0.0)

    def headroom(required, device_index=0):
        log.append("headroom_checked")
        return HeadroomReport(
            True, "nvidia-smi", device_index, 4 * 1024**3, 4 * 1024**3, required, 0.0
        )

    real_set = device.set_cuda_headroom_policy

    def set_policy(value):
        log.append("policy_set" if value is not None else "policy_restored")
        real_set(value)

    monkeypatch.setattr(gs, "GpuLease", RecordingLease)
    monkeypatch.setattr(gs, "unload_ollama_models", unload)
    monkeypatch.setattr(gs, "check_cuda_headroom", headroom)
    monkeypatch.setattr(gs, "set_cuda_headroom_policy", set_policy)
    monkeypatch.setattr(gs, "release_cuda_memory", lambda: None)
    monkeypatch.setattr(gs, "_torch_cuda_available", lambda: False)
    yield log
    real_set(None)


def _session(**kwargs):
    base = dict(device="cuda", holder_kind="cli", holder_id="x", purpose="t", min_free_bytes=1)
    base.update(kwargs)
    return gs.gpu_session(**base)


def test_order_lease_unload_headroom_policy(events):
    with _session(on_stage=events.append) as session:
        events.append("body")
        assert session.required and session.headroom.measured
    assert events == [
        "lease_acquired",
        "unloading_llm",
        "unload",
        "headroom_checked",
        "policy_set",
        "body",
        "policy_restored",
        "lease_released",
    ]
    assert "/" not in str(session.summary())


def test_policy_restored_and_lease_released_on_error(events):
    device.set_cuda_headroom_policy(None)
    with pytest.raises(RuntimeError, match="boom"):
        with _session():
            raise RuntimeError("boom")
    assert device.get_cuda_headroom_policy() is None
    assert events[-2:] == ["policy_restored", "lease_released"]


def test_off_with_cuda_rejected(events):
    with pytest.raises(GpuLeaseConfigError):
        with _session(mode="off"):
            pass
    with pytest.raises(GpuLeaseConfigError):
        gs.validate_lease_mode("off", "cuda")
    assert events == []


def test_off_with_cpu_no_lease(events):
    with _session(device="cpu", mode="off") as session:
        assert session.required is False and session.lease is None and session.unload is None
    assert events == []


def test_auto_cpu_no_lease(events):
    with _session(device="cpu", mode="auto") as session:
        assert not session.required
    assert events == []


def test_on_cpu_leases_and_unloads_without_headroom(events):
    device.set_cuda_headroom_policy(None)
    with _session(device="cpu", mode="on") as session:
        assert session.lease is not None and session.unload is not None
        assert session.headroom is None
        assert device.get_cuda_headroom_policy() is None
    assert events == ["lease_acquired", "unload", "lease_released"]


def test_cli_arguments():
    parser = argparse.ArgumentParser()
    gs.add_gpu_lease_arguments(parser)
    ns = parser.parse_args([])
    assert (ns.gpu_lease, ns.lease_wait_s, ns.ollama_host, ns.min_free_vram_gib) == (
        "auto",
        1800.0,
        None,
        2.0,
    )
    parser2 = argparse.ArgumentParser()
    gs.add_gpu_lease_arguments(parser2, default_min_free_gib=1.0)
    assert parser2.parse_args([]).min_free_vram_gib == 1.0
    with pytest.raises(SystemExit) as info:
        parser.parse_args(["--gpu-lease", "maybe"])
    assert info.value.code == 2
