"""Post-init VRAM headroom policy in resolve_device (D-42). torch.cuda is monkeypatched."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
import torch

from wsi_ai.runtime import device
from wsi_ai.runtime.gpu_lease import GpuBusyError

GIB = 1024**3


@pytest.fixture(autouse=True)
def _clear_policy():
    previous = device.get_cuda_headroom_policy()
    yield
    device.set_cuda_headroom_policy(previous)


def _fake_cuda(monkeypatch, *, free, reserved=0, available=True):
    calls = {"mem_get_info": 0}

    def mem_get_info(_index=0):
        calls["mem_get_info"] += 1
        return free, 4 * GIB

    monkeypatch.setattr(torch.cuda, "is_available", lambda: available)
    monkeypatch.setattr(torch.cuda, "device_count", lambda: 1 if available else 0)
    monkeypatch.setattr(
        torch.cuda,
        "get_device_properties",
        lambda _i: SimpleNamespace(name="Fake", total_memory=4 * GIB),
    )
    monkeypatch.setattr(torch.cuda, "memory_reserved", lambda _i=0: reserved)
    monkeypatch.setattr(torch.cuda, "mem_get_info", mem_get_info)
    return calls


def test_verify_cuda_headroom_raises(monkeypatch):
    _fake_cuda(monkeypatch, free=1 * GIB)
    resolved = device.ResolvedDevice("cuda", "cuda:0", "Fake", 4 * GIB)
    with pytest.raises(GpuBusyError) as info:
        device.verify_cuda_headroom(resolved, 2 * GIB)
    assert info.value.reason == "insufficient_vram_post_init"
    _fake_cuda(monkeypatch, free=3 * GIB)
    assert device.verify_cuda_headroom(resolved, 2 * GIB) == 3 * GIB


def test_policy_applies_only_before_first_allocation(monkeypatch):
    device.set_cuda_headroom_policy(2 * GIB)
    calls = _fake_cuda(monkeypatch, free=3 * GIB, reserved=0)
    assert device.resolve_device("cuda").device == "cuda:0"
    assert calls["mem_get_info"] == 1
    # After this process allocated, its own memory must never trip the policy.
    calls = _fake_cuda(monkeypatch, free=0, reserved=512 * 1024**2)
    assert device.resolve_device("cuda").device == "cuda:0"
    assert calls["mem_get_info"] == 0
    _fake_cuda(monkeypatch, free=1 * GIB, reserved=0)
    with pytest.raises(GpuBusyError):
        device.resolve_device("cuda")


def test_no_policy_no_check(monkeypatch):
    calls = _fake_cuda(monkeypatch, free=0)
    assert device.resolve_device("cuda").is_cuda
    assert calls["mem_get_info"] == 0


def test_cpu_unaffected(monkeypatch):
    device.set_cuda_headroom_policy(2 * GIB)
    calls = _fake_cuda(monkeypatch, free=0)
    assert device.resolve_device("cpu").device == "cpu"
    assert calls["mem_get_info"] == 0


def test_auto_without_cuda_keeps_fallback_reason(monkeypatch):
    device.set_cuda_headroom_policy(2 * GIB)
    calls = _fake_cuda(monkeypatch, free=0, available=False)
    resolved = device.resolve_device("auto")
    assert resolved.device == "cpu" and resolved.fallback_reason
    assert calls["mem_get_info"] == 0
