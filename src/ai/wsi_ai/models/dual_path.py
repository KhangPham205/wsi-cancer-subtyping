"""AGDPF-WSI dual-path fusion ABMIL (Phase 9, FUS-01; variants V1-V5 in one class).

Per patch ``i`` the bag row is the concatenation of one embedding per branch, in
``branch_roles`` order (CNN first, transformer second, matching the checkpoint contract's
``encoders[]`` order)::

    u_b = Dropout(GELU(W_b LN_b(x_b)))        768 -> align_dim, per branch
    u   = [u_cnn || u_transformer]            align_dim * B
    v   = u                                   concat                    (V1/V2 with one branch, V3)
    v   = u * sigmoid(W2 ReLU(W1 u))          concat_channel_attention  (V4)
    v   = u + W2 ReLU(W1 u)                   concat_residual_mlp       (V5)
    h   = Dropout(ReLU(W_h v))                -> hidden_dim

then the unchanged gated attention pooling and linear head of :class:`ABMIL`. The fusion is the
*instance encoder* hook of ABMIL, so chunked inference and exact per-patch class contributions
come from the base class unchanged.

This module imports torch. It is reached only through the model factory's lazy string target,
never from ``checkpoint.py`` / ``model_registry.py`` or anything the API process imports.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import torch
from torch import nn

from wsi_ai.models.abmil import ABMIL, ABMILConfig
from wsi_ai.models.checkpoint import (
    DUAL_PATH_ARCHITECTURE,
    DUAL_PATH_BRANCH_ROLES,
    DUAL_PATH_FUSIONS,
    CheckpointError,
)


@dataclass(frozen=True)
class DualPathABMILConfig(ABMILConfig):
    dropout: float = 0.35
    branch_roles: tuple[str, ...] = ("cnn", "transformer")
    branch_dims: tuple[int, ...] = (768, 768)
    input_norm: str = "layernorm"
    align_dim: int = 256
    align_activation: str = "gelu"
    align_dropout: float = 0.35
    fusion: str = "concat_channel_attention"
    fusion_scope: str = "instance"
    ca_reduction: int = 16
    ca_gate: str = "sigmoid"

    def __post_init__(self) -> None:
        # JSON round trips give lists; the dataclass is frozen, so coerce in place.
        object.__setattr__(self, "branch_roles", tuple(self.branch_roles))
        object.__setattr__(self, "branch_dims", tuple(self.branch_dims))
        super().__post_init__()
        if self.in_dim != sum(self.branch_dims):
            raise ValueError(f"in_dim {self.in_dim} must equal sum(branch_dims) {sum(self.branch_dims)}.")

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["branch_roles"] = list(self.branch_roles)
        data["branch_dims"] = list(self.branch_dims)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DualPathABMILConfig:
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


class BranchAligner(nn.Module):
    """``Dropout(GELU(Linear(LN(x_b))))``: one branch embedding -> the shared alignment space."""

    def __init__(self, in_dim: int, align_dim: int, align_dropout: float, input_norm: str) -> None:
        super().__init__()
        self.norm: nn.Module = nn.LayerNorm(in_dim) if input_norm == "layernorm" else nn.Identity()
        self.proj = nn.Linear(in_dim, align_dim)
        self.act = nn.GELU()
        self.drop = nn.Dropout(align_dropout)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.drop(self.act(self.proj(self.norm(x))))


class ChannelAttentionFusion(nn.Module):
    """Squeeze-excitation style channel gate over the concatenated branches: ``v = u * sigmoid(.)``."""

    def __init__(self, features: int, reduction: int, num_branches: int) -> None:
        super().__init__()
        self.num_branches = num_branches
        self.fc1 = nn.Linear(features, features // reduction)
        self.fc2 = nn.Linear(features // reduction, features)

    def forward(self, u: torch.Tensor, stats: dict[str, torch.Tensor] | None = None) -> torch.Tensor:
        g = torch.sigmoid(self.fc2(torch.relu(self.fc1(u))))
        if stats is not None:
            # Mean gate per branch over that branch's contiguous align_dim channel block -> [n, B].
            stats["channel_gate_mean"] = g.reshape(g.shape[0], self.num_branches, -1).mean(dim=-1)
        return u * g


class ResidualMLPFusion(nn.Module):
    """Same bottleneck MLP as the channel gate but residual and ungated (V5 control): ``v = u + MLP(u)``."""

    def __init__(self, features: int, reduction: int) -> None:
        super().__init__()
        self.fc1 = nn.Linear(features, features // reduction)
        self.fc2 = nn.Linear(features // reduction, features)

    def forward(self, u: torch.Tensor, stats: dict[str, torch.Tensor] | None = None) -> torch.Tensor:
        return u + self.fc2(torch.relu(self.fc1(u)))


class DualPathInstanceEncoder(nn.Module):
    """Per-patch encoder ``[n, sum(branch_dims)] -> [n, hidden_dim]`` (aligners, fusion, projection)."""

    def __init__(self, config: DualPathABMILConfig) -> None:
        super().__init__()
        self.branch_dims = tuple(config.branch_dims)
        self.branch_roles = tuple(config.branch_roles)
        self.aligners = nn.ModuleList(
            BranchAligner(d, config.align_dim, config.align_dropout, config.input_norm)
            for d in config.branch_dims
        )
        features = config.align_dim * len(config.branch_dims)
        self.fusion: nn.Module | None
        if config.fusion == "concat":
            self.fusion = None
        elif config.fusion == "concat_channel_attention":
            self.fusion = ChannelAttentionFusion(features, config.ca_reduction, len(config.branch_dims))
        elif config.fusion == "concat_residual_mlp":
            self.fusion = ResidualMLPFusion(features, config.ca_reduction)
        else:
            raise CheckpointError(f"Unsupported dual-path fusion '{config.fusion}'.")
        self.project = nn.Linear(features, config.hidden_dim)
        self.act = nn.ReLU()
        self.drop = nn.Dropout(config.dropout)

    def split_branches(self, bag: torch.Tensor) -> list[torch.Tensor]:
        """Slice ``[N, sum(d_b)]`` into one ``[N, d_b]`` block per branch, in ``branch_roles`` order."""
        return list(torch.split(bag, list(self.branch_dims), dim=1))

    def forward(self, x: torch.Tensor, stats: dict[str, torch.Tensor] | None = None) -> torch.Tensor:
        u = torch.cat([aligner(b) for aligner, b in zip(self.aligners, self.split_branches(x))], dim=1)
        if self.fusion is not None:
            u = self.fusion(u, stats)
        return self.drop(self.act(self.project(u)))


class DualPathABMIL(ABMIL):
    architecture = DUAL_PATH_ARCHITECTURE
    supports_class_contribution = True

    def _build_instance_encoder(self, config: ABMILConfig) -> nn.Module:
        assert isinstance(config, DualPathABMILConfig)
        return DualPathInstanceEncoder(config)

    def _encode(self, x: torch.Tensor, stats: dict[str, torch.Tensor] | None = None) -> torch.Tensor:
        return self.instance_encoder(x, stats)


def count_parameters(model: nn.Module) -> int:
    return sum(p.numel() for p in model.parameters())


__all__ = [
    "DUAL_PATH_BRANCH_ROLES",
    "DUAL_PATH_FUSIONS",
    "BranchAligner",
    "ChannelAttentionFusion",
    "DualPathABMIL",
    "DualPathABMILConfig",
    "DualPathInstanceEncoder",
    "ResidualMLPFusion",
    "count_parameters",
]
