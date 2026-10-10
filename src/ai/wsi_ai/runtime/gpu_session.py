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
"""

from __future__ import annotations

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

GPU_BUSY_EXIT_CODE = 5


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
    try:
        if on_stage is not None:
            on_stage("unloading_llm")
        session.unload = unload_ollama_models(ollama_host)
        yield session
    finally:
        try:
            if "torch" in sys.modules:
                from wsi_ai.runtime.device import release_cuda_memory

                release_cuda_memory()
        finally:
            lease.release()


__all__ = ["GPU_BUSY_EXIT_CODE", "GpuBusyError", "GpuLeaseConfigError", "GpuSession", "gpu_session"]
