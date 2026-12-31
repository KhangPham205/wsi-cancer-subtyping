"""Hilbert-ordered bidirectional Mamba mixer (Phase 20B-02/03, MambaMIL; owner HungPham-VNU).

The bag's tokens are put in Hilbert order over their grid cells (``wsi_ai.models.hilbert``), mixed by a selective
state-space model scanned forward and (for ``direction="bi"``) backward, added back as a residual, and returned in the
input order, so the mixer is permutation-equivariant: shuffling ``(tokens, coords)`` rows together shuffles the output
rows the same way (19-S1 D12 (2)).

``MambaBlock`` reproduces ``mamba_ssm.Mamba`` (Gu & Dao, 2023) with the same parameter names and initialisation
(``in_proj``, ``conv1d``, ``x_proj``, ``dt_proj``, ``A_log``, ``D``, ``out_proj``), so one state dict serves both scan
paths:

- ``kernel``: ``mamba_ssm``'s CUDA ``selective_scan_fn`` (built for sm_75 on Kaggle, K-03a), used for every real run;
- ``reference``: the same recurrence in plain PyTorch (``selective_scan_ref``), for hosts without ``nvcc`` and for the
  kernel-equivalence test. It loops over the sequence, so it is slow on full-size bags.

``scan_backend="auto"`` picks the kernel when ``mamba_ssm`` imports and the tokens are on CUDA, else the reference.
The causal depthwise convolution is ``torch.nn.functional.conv1d`` on both paths.

Pre-registered variants (19-S3 draft, plan 20B-03): **M1** ``direction="bi"``, no positional encoding; **M1-uni**
``direction="uni"``; **M1-pe** ``positional_encoding=True`` (fixed 2D Fourier features of the grid cell, ``pe_bands``
frequencies per axis, through one learned linear map).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Any

import torch
import torch.nn.functional as F
from torch import nn

from wsi_ai.models.coords import CoordinateGridError, MissingCoordinatesError
from wsi_ai.models.hilbert import hilbert_order, inverse_permutation
from wsi_ai.models.mixers import register_mixer

MAMBA_DIRECTIONS = ("bi", "uni")
MAMBA_ORDERINGS = ("hilbert",)
SCAN_BACKENDS = ("auto", "kernel", "reference")


def kernel_selective_scan():
    """``mamba_ssm``'s CUDA ``selective_scan_fn``, or ``None`` when the package or its extension is unavailable."""
    try:
        from mamba_ssm.ops.selective_scan_interface import selective_scan_fn
    except Exception:  # noqa: BLE001 - ImportError or a broken CUDA extension: both mean "no kernel"
        return None
    return selective_scan_fn


def selective_scan_ref(
    u: torch.Tensor,
    delta: torch.Tensor,
    A: torch.Tensor,
    B: torch.Tensor,
    C: torch.Tensor,
    D: torch.Tensor,
    z: torch.Tensor,
    delta_bias: torch.Tensor,
) -> torch.Tensor:
    """The selective scan in plain PyTorch, float32 accumulation (``mamba_ssm`` ``selective_scan_ref`` semantics).

    Shapes: ``u, delta, z`` ``[b, d, L]``; ``A`` ``[d, n]``; ``B, C`` ``[b, n, L]``; ``D, delta_bias`` ``[d]``.
    ``delta`` goes through ``softplus(delta + delta_bias)``; the output is gated by ``silu(z)``.
    """
    dtype_in = u.dtype
    u = u.float()
    delta = F.softplus(delta.float() + delta_bias.float()[None, :, None])
    batch, d_inner, length = u.shape
    delta_a = torch.exp(torch.einsum("bdl,dn->bdln", delta, A.float()))
    delta_b_u = torch.einsum("bdl,bnl,bdl->bdln", delta, B.float(), u)
    Cf = C.float()
    state = u.new_zeros(batch, d_inner, A.shape[1])
    ys = []
    for i in range(length):
        state = delta_a[:, :, i] * state + delta_b_u[:, :, i]
        ys.append(torch.einsum("bdn,bn->bd", state, Cf[:, :, i]))
    y = torch.stack(ys, dim=2) if ys else u.new_zeros(batch, d_inner, 0)
    out = (y + u * D.float()[None, :, None]) * F.silu(z.float())
    return out.to(dtype_in)


class MambaBlock(nn.Module):
    """One Mamba (S6) block, ``[b, L, d_model] -> [b, L, d_model]``, parameter-compatible with ``mamba_ssm.Mamba``."""

    def __init__(
        self,
        d_model: int,
        d_state: int = 16,
        d_conv: int = 4,
        expand: int = 2,
        *,
        dt_min: float = 0.001,
        dt_max: float = 0.1,
        dt_init_floor: float = 1e-4,
        scan_backend: str = "auto",
    ) -> None:
        super().__init__()
        if scan_backend not in SCAN_BACKENDS:
            raise ValueError(f"scan_backend must be one of {SCAN_BACKENDS}, got {scan_backend!r}")
        self.d_model, self.d_state, self.d_conv = d_model, d_state, d_conv
        self.d_inner = expand * d_model
        self.dt_rank = math.ceil(d_model / 16)
        self.scan_backend = scan_backend
        self.in_proj = nn.Linear(d_model, 2 * self.d_inner, bias=False)
        self.conv1d = nn.Conv1d(self.d_inner, self.d_inner, d_conv, groups=self.d_inner, padding=d_conv - 1, bias=True)
        self.x_proj = nn.Linear(self.d_inner, self.dt_rank + 2 * d_state, bias=False)
        self.dt_proj = nn.Linear(self.dt_rank, self.d_inner, bias=True)
        # mamba_ssm initialisation: dt in [dt_min, dt_max] log-uniform through an inverse-softplus bias, S4D-real A.
        std = self.dt_rank ** -0.5
        nn.init.uniform_(self.dt_proj.weight, -std, std)
        dt = torch.exp(torch.rand(self.d_inner) * (math.log(dt_max) - math.log(dt_min)) + math.log(dt_min))
        dt = dt.clamp(min=dt_init_floor)
        with torch.no_grad():
            self.dt_proj.bias.copy_(dt + torch.log(-torch.expm1(-dt)))
        a = torch.arange(1, d_state + 1, dtype=torch.float32).repeat(self.d_inner, 1)
        self.A_log = nn.Parameter(torch.log(a))
        self.D = nn.Parameter(torch.ones(self.d_inner))
        self.out_proj = nn.Linear(self.d_inner, d_model, bias=False)
        self.last_backend: str | None = None

    def _scan(self) -> tuple[str, Any]:
        kernel = kernel_selective_scan() if self.scan_backend in ("auto", "kernel") else None
        if self.scan_backend == "kernel" and kernel is None:
            raise RuntimeError("scan_backend='kernel' but mamba_ssm's selective_scan_fn is unavailable")
        return ("kernel", kernel) if kernel is not None else ("reference", None)

    def forward(self, hidden: torch.Tensor) -> torch.Tensor:
        length = hidden.shape[1]
        xz = self.in_proj(hidden).transpose(1, 2)  # [b, 2*d_inner, L]
        x, z = xz.chunk(2, dim=1)
        x = F.silu(self.conv1d(x)[..., :length])
        x_dbl = self.x_proj(x.transpose(1, 2))  # [b, L, r + 2n]
        dt, B, C = torch.split(x_dbl, [self.dt_rank, self.d_state, self.d_state], dim=-1)
        dt = (dt @ self.dt_proj.weight.t()).transpose(1, 2)  # [b, d_inner, L]; the bias goes in as delta_bias
        B = B.transpose(1, 2).contiguous()
        C = C.transpose(1, 2).contiguous()
        A = -torch.exp(self.A_log.float())
        backend, kernel = self._scan()
        if backend == "kernel" and not x.is_cuda:
            if self.scan_backend == "kernel":
                raise RuntimeError("scan_backend='kernel' needs CUDA tensors")
            backend = "reference"
        if backend == "kernel":
            y = kernel(x.contiguous(), dt.contiguous(), A, B, C, self.D.float(), z.contiguous(),
                       delta_bias=self.dt_proj.bias.float(), delta_softplus=True)
        else:
            y = selective_scan_ref(x, dt, A, B, C, self.D, z, self.dt_proj.bias)
        self.last_backend = backend
        return self.out_proj(y.transpose(1, 2))


@dataclass(frozen=True)
class MambaMixerConfig:
    d_model: int = 256
    d_state: int = 16
    d_conv: int = 4
    expand: int = 2
    direction: str = "bi"
    ordering: str = "hilbert"
    positional_encoding: bool = False
    pe_bands: int = 8
    scan_backend: str = "auto"

    def __post_init__(self) -> None:
        if self.direction not in MAMBA_DIRECTIONS:
            raise ValueError(f"direction must be one of {MAMBA_DIRECTIONS}, got {self.direction!r}")
        if self.ordering not in MAMBA_ORDERINGS:
            raise ValueError(f"ordering must be one of {MAMBA_ORDERINGS}, got {self.ordering!r}")
        if self.scan_backend not in SCAN_BACKENDS:
            raise ValueError(f"scan_backend must be one of {SCAN_BACKENDS}, got {self.scan_backend!r}")
        if min(self.d_model, self.d_state, self.d_conv, self.expand) < 1 or self.pe_bands < 1:
            raise ValueError("Mamba mixer dimensions must be positive")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MambaMixerConfig:
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


def grid_fourier_features(coords: torch.Tensor, bands: int) -> torch.Tensor:
    """Fixed 2D Fourier features ``[N, 4*bands]`` of integer grid cells: periods 4, 8, ..., 4*2**(bands-1) cells."""
    cells = coords.to(torch.float32)
    freqs = 2.0 * math.pi / (4.0 * (2.0 ** torch.arange(bands, dtype=torch.float32, device=coords.device)))
    angles = cells[:, :, None] * freqs[None, None, :]  # [N, 2, bands]
    return torch.cat([torch.sin(angles), torch.cos(angles)], dim=-1).reshape(cells.shape[0], 4 * bands)


class MambaMixer(nn.Module):
    """``[N, d] tokens + [N, 2] grid cells -> [N, d]``: Hilbert order, (bi)directional Mamba, pre-norm residual."""

    name = "mamba"
    requires_coords = True
    coord_unit = "grid"   # ContextMIL records the mixer's coord unit in the 1.2 checkpoint (19-05, 118fd07)
    supports_exact_contribution = True  # the shared head stays exact about the mixed tokens (19-S1 D6)
    permutation_invariant = True

    def __init__(self, config: MambaMixerConfig) -> None:
        super().__init__()
        self.config = config
        self.norm = nn.LayerNorm(config.d_model)
        kw = dict(d_state=config.d_state, d_conv=config.d_conv, expand=config.expand, scan_backend=config.scan_backend)
        self.forward_block = MambaBlock(config.d_model, **kw)
        self.backward_block = MambaBlock(config.d_model, **kw) if config.direction == "bi" else None
        self.position = nn.Linear(4 * config.pe_bands, config.d_model) if config.positional_encoding else None

    @property
    def ordering(self) -> str:
        return self.config.ordering

    def forward(self, tokens: torch.Tensor, coords: torch.Tensor | None) -> torch.Tensor:
        if coords is None:
            raise MissingCoordinatesError("the Mamba mixer orders patches by their grid cells: pass coords")
        if coords.ndim != 2 or coords.shape[1] != 2 or coords.shape[0] != tokens.shape[0]:
            raise CoordinateGridError(f"coords must be [N, 2] for N={tokens.shape[0]}, got {tuple(coords.shape)}")
        perm_np = hilbert_order(coords.detach().cpu().numpy())
        perm = torch.as_tensor(perm_np, device=tokens.device)
        inv = torch.as_tensor(inverse_permutation(perm_np), device=tokens.device)
        x = tokens.index_select(0, perm)
        if self.position is not None:
            x = x + self.position(grid_fourier_features(coords.index_select(0, perm.to(coords.device)), self.config.pe_bands))
        u = self.norm(x).unsqueeze(0)  # [1, N, d]
        y = self.forward_block(u)
        if self.backward_block is not None:
            y = y + self.backward_block(u.flip(1)).flip(1)
        out = x + y.squeeze(0)
        return out.index_select(0, inv)

    @property
    def last_backend(self) -> str | None:
        return self.forward_block.last_backend


class ContextMambaMixer(MambaMixer):
    """The Mamba mixer behind the shared ``context_mil`` registry (ADR-74): built as ``cls(hidden_dim, mixer_config)``.

    ``d_model`` is the shared head's ``hidden_dim``; ``mixer_config`` holds the other :class:`MambaMixerConfig` fields
    and may repeat ``d_model`` only with the same value. Unknown keys are refused so a checkpoint cannot drop a setting.
    """

    def __init__(self, hidden_dim: int, mixer_config: Mapping[str, Any]) -> None:
        options = dict(mixer_config)
        unknown = sorted(set(options) - set(MambaMixerConfig.__dataclass_fields__))
        if unknown:
            raise ValueError(f"Unknown Mamba mixer_config options: {unknown}")
        if options.setdefault("d_model", hidden_dim) != hidden_dim:
            raise ValueError(f"mixer_config.d_model={options['d_model']} must equal hidden_dim={hidden_dim}")
        super().__init__(MambaMixerConfig(**options))


register_mixer("mamba", ContextMambaMixer)
