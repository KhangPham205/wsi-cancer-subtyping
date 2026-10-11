"""CPU / CUDA device and precision policy.

* ``cpu``  — always CPU.
* ``cuda`` — CUDA is required; if it is unavailable a ``DeviceUnavailableError``
  is raised instead of silently falling back to CPU.
* ``auto`` — CUDA if available, otherwise CPU; the fallback reason is recorded
  so it can be reported in extraction/inference metadata.

Precision: ``fp32`` everywhere; ``fp16``/``bf16`` autocast only on CUDA (bf16
only when the GPU supports it). ``auto`` means fp16 autocast on CUDA and fp32
on CPU.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class DeviceUnavailableError(RuntimeError):
    """The explicitly requested device cannot be used."""


class PrecisionError(ValueError):
    """The requested precision is not supported on the resolved device."""


VALID_DEVICES = ("auto", "cpu", "cuda")
VALID_PRECISIONS = ("auto", "fp32", "fp16", "bf16")


@dataclass(frozen=True)
class ResolvedDevice:
    requested: str
    device: str  # "cpu" or "cuda:<index>"
    name: str
    total_memory_bytes: int | None
    fallback_reason: str | None = None

    @property
    def is_cuda(self) -> bool:
        return self.device.startswith("cuda")

    def to_dict(self) -> dict[str, Any]:
        return {
            "requested": self.requested,
            "device": self.device,
            "name": self.name,
            "total_memory_bytes": self.total_memory_bytes,
            "fallback_reason": self.fallback_reason,
        }


_HEADROOM_POLICY: int | None = None


def set_cuda_headroom_policy(min_free_bytes: int | None) -> None:
    """Set (or clear with None) the post-init free-VRAM requirement (D-42, set by gpu_session)."""
    global _HEADROOM_POLICY
    _HEADROOM_POLICY = min_free_bytes


def get_cuda_headroom_policy() -> int | None:
    return _HEADROOM_POLICY


def verify_cuda_headroom(device: ResolvedDevice, required_bytes: int) -> int:
    """Require ``required_bytes`` free right after CUDA init; return the free bytes."""
    import torch

    from wsi_ai.runtime.gpu_lease import GpuBusyError

    index = int(device.device.split(":", 1)[1]) if ":" in device.device else 0
    free, _total = torch.cuda.mem_get_info(index)
    if free < required_bytes:
        gib = 1024**3
        raise GpuBusyError(
            f"GPU busy: {free / gib:.1f} GiB free after CUDA init; "
            f"{required_bytes / gib:.1f} GiB required.",
            reason="insufficient_vram_post_init",
            free_bytes=int(free),
            required_bytes=int(required_bytes),
        )
    return int(free)


def resolve_device(preference: str = "auto") -> ResolvedDevice:
    import torch

    pref = (preference or "auto").lower()
    if pref.startswith("cuda:"):
        index = int(pref.split(":", 1)[1])
        pref_base = "cuda"
    else:
        index = 0
        pref_base = pref
    if pref_base not in VALID_DEVICES:
        raise DeviceUnavailableError(f"Unknown device '{preference}'. Use one of {VALID_DEVICES}.")

    if pref_base == "cpu":
        return ResolvedDevice(requested=preference, device="cpu", name="cpu", total_memory_bytes=None)

    if torch.cuda.is_available() and index < torch.cuda.device_count():
        first_touch = _HEADROOM_POLICY is not None and torch.cuda.memory_reserved(index) == 0
        props = torch.cuda.get_device_properties(index)
        resolved = ResolvedDevice(
            requested=preference,
            device=f"cuda:{index}",
            name=props.name,
            total_memory_bytes=int(props.total_memory),
        )
        if first_touch:
            verify_cuda_headroom(resolved, _HEADROOM_POLICY)
        return resolved

    reason = (
        "CUDA is not available in this PyTorch build/driver"
        if not torch.cuda.is_available()
        else f"CUDA device index {index} does not exist"
    )
    if pref_base == "cuda":
        raise DeviceUnavailableError(f"CUDA was explicitly requested but {reason}.")
    return ResolvedDevice(
        requested=preference, device="cpu", name="cpu", total_memory_bytes=None,
        fallback_reason=reason,
    )


def resolve_precision(precision: str, device: ResolvedDevice):
    """Return ``(autocast_dtype or None, label)`` for the device."""
    import torch

    p = (precision or "auto").lower()
    if p not in VALID_PRECISIONS:
        raise PrecisionError(f"Unknown precision '{precision}'. Use one of {VALID_PRECISIONS}.")
    if not device.is_cuda:
        if p in ("auto", "fp32"):
            return None, "fp32"
        raise PrecisionError(f"Precision '{p}' is only supported on CUDA in this pipeline.")
    if p == "fp32":
        return None, "fp32"
    if p in ("auto", "fp16"):
        return torch.float16, "fp16-autocast"
    if not torch.cuda.is_bf16_supported():
        raise PrecisionError("bf16 was requested but this GPU does not support bfloat16.")
    return torch.bfloat16, "bf16-autocast"


def is_cuda_oom(exc: BaseException) -> bool:
    import torch

    oom_type = getattr(torch.cuda, "OutOfMemoryError", None)
    if oom_type is not None and isinstance(exc, oom_type):
        return True
    return isinstance(exc, RuntimeError) and "out of memory" in str(exc).lower()


def release_cuda_memory() -> None:
    import gc

    import torch

    gc.collect()
    if torch.cuda.is_available() and torch.cuda.is_initialized():
        torch.cuda.empty_cache()
