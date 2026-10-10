"""GPU session: the one order every GPU consumer follows (D-44, R-26).

1. decide whether the run needs the lease (``auto``: ``lease_required``; ``on``:
   always; ``off``: only with device ``cpu``);
2. acquire the lease;
3. whenever the lease is held (even for a CPU job) unload Ollama models;
4. before CUDA is initialised, check free VRAM via nvidia-smi (CUDA devices only);
5. set the post-init headroom policy that ``resolve_device`` enforces;
6. yield; in ``finally`` release CUDA memory, restore the policy, release the lease.

A GPU that cannot be used raises :class:`GpuBusyError`; nothing here ever falls back
to the CPU. Torch is imported only inside :func:`_torch_cuda_available`.

CLI contract: a CLI maps :class:`GpuBusyError` to stderr JSON
``{"error": "gpu_busy", "reason", "message"}`` and exit ``GPU_BUSY_EXIT_CODE`` (5);
``off`` with a non-cpu device (GpuLeaseConfigError) is exit 2 (shared 07 D-05 table).
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from wsi_ai.runtime.gpu_lease import (
    DEFAULT_LEASE_WAIT_S,
    DEFAULT_MIN_FREE_BYTES,
    GpuBusyError,
    GpuLease,
    GpuLeaseConfigError,
    HeadroomReport,
    LeaseHolder,
    UnloadReport,
    check_cuda_headroom,
    lease_required,
    unload_ollama_models,
)

from wsi_ai.runtime.device import (
    get_cuda_headroom_policy,
    release_cuda_memory,
    set_cuda_headroom_policy,
)

GPU_BUSY_EXIT_CODE = 5


def _targets_cuda(device: str) -> bool:
    if device == "cuda" or (device.startswith("cuda:") and device[5:].isdigit()):
        return True
    return device == "auto" and _torch_cuda_available()


def _device_index(device: str) -> int:
    return int(device[5:]) if device.startswith("cuda:") else 0


def _torch_cuda_available() -> bool:
    import torch

    return bool(torch.cuda.is_available())


@dataclass
class GpuSession:
    required: bool
    mode: str
    lease: GpuLease | None = None
    unload: UnloadReport | None = None
    headroom: HeadroomReport | None = None

    def summary(self) -> dict[str, Any]:
        unload = None
        if self.unload is not None:
            unload = {
                "reachable": self.unload.reachable,
                "loaded_before": list(self.unload.loaded_before),
                "unloaded": list(self.unload.unloaded),
                "foreign": list(self.unload.foreign),
            }
        headroom = None
        if self.headroom is not None:
            headroom = {
                "measured": self.headroom.measured,
                "free_bytes": self.headroom.free_bytes,
                "required_bytes": self.headroom.required_bytes,
            }
        return {
            "required": self.required,
            "mode": self.mode,
            "waited_s": self.lease.waited_s if self.lease is not None else 0.0,
            "unload": unload,
            "headroom": headroom,
        }


@contextmanager
def gpu_session(
    *,
    device: str,
    mode: str = "auto",
    holder_kind: str,
    holder_id: str,
    purpose: str,
    wait_s: float = DEFAULT_LEASE_WAIT_S,
    ollama_host: str | None = None,
    min_free_bytes: int = DEFAULT_MIN_FREE_BYTES,
    lock_path: Path | None = None,
    job_type: str | None = None,
    on_wait: Callable[[LeaseHolder | None], None] | None = None,
    on_stage: Callable[[str], None] | None = None,
) -> Iterator[GpuSession]:
    required = lease_required(device, mode, cuda_available=_torch_cuda_available)
    session = GpuSession(required=required, mode=mode)
    if not required:
        yield session
        return
    lease = GpuLease(
        lock_path,
        holder_kind=holder_kind,
        holder_id=holder_id,
        purpose=purpose,
        job_type=job_type,
    )
    lease.acquire(wait_s, on_wait=on_wait)
    session.lease = lease
    policy_set = False
    previous: int | None = None
    try:
        if on_stage is not None:
            on_stage("unloading_llm")
        session.unload = unload_ollama_models(ollama_host)
        if _targets_cuda(device):
            session.headroom = check_cuda_headroom(
                min_free_bytes, device_index=_device_index(device)
            )
            previous = get_cuda_headroom_policy()
            set_cuda_headroom_policy(min_free_bytes)
            policy_set = True
        yield session
    finally:
        try:
            if policy_set:
                set_cuda_headroom_policy(previous)
        finally:
            try:
                if "torch" in sys.modules:
                    release_cuda_memory()
            finally:
                lease.release()


def validate_lease_mode(mode: str, device: str) -> None:
    """Raise GpuLeaseConfigError for an invalid mode/device pair, before any CUDA call (R-26)."""
    lease_required(device, mode, cuda_available=False)


def add_gpu_lease_arguments(
    parser: argparse.ArgumentParser, *, default_min_free_gib: float = 2.0
) -> None:
    """Register the shared CLI flags (D-46)."""
    parser.add_argument("--gpu-lease", choices=("auto", "on", "off"), default="auto")
    parser.add_argument("--lease-wait-s", type=float, default=1800.0)
    parser.add_argument("--ollama-host", default=None)
    parser.add_argument("--min-free-vram-gib", type=float, default=default_min_free_gib)


__all__ = [
    "GPU_BUSY_EXIT_CODE",
    "GpuBusyError",
    "GpuLeaseConfigError",
    "GpuSession",
    "add_gpu_lease_arguments",
    "gpu_session",
    "validate_lease_mode",
]
