"""Shared context MIL projection and class-specific attention head (ADR-74).

The mixer is the only component that differs between P1-cls, TransMIL and
MambaMIL. This module runs full bags and never truncates oversized bags.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

import torch
from torch import nn

from wsi_ai.models.abmil import ABMILOutput, EmptyBagError
from wsi_ai.models.coords import CoordinateGridError, MissingCoordinatesError
from wsi_ai.models.mixers import ALLOWED_MIXERS, mixer_class


class BagTooLargeError(ValueError):
    """A full context bag exceeds its configured explicit limit."""


@dataclass(frozen=True)
class ContextMILConfig:
    in_dim: int
    num_classes: int
    hidden_dim: int = 256
    attention_dim: int = 128
    dropout: float = 0.25
    mixer: str = "identity"
    mixer_config: dict[str, Any] = field(default_factory=dict)
    max_full_bag: int = 32768

    def __post_init__(self) -> None:
        if min(self.in_dim, self.hidden_dim, self.attention_dim) < 1:
            raise ValueError("ContextMIL dimensions must be positive.")
        if self.num_classes < 2:
            raise ValueError("ContextMIL requires num_classes >= 2.")
        if not 0 <= self.dropout < 1:
            raise ValueError("dropout must be in [0, 1).")
        if not isinstance(self.max_full_bag, int) or isinstance(self.max_full_bag, bool) or self.max_full_bag < 1:
            raise ValueError("max_full_bag must be a positive integer.")
        if self.mixer not in ALLOWED_MIXERS:
            raise ValueError(f"Unsupported context mixer '{self.mixer}'.")
        if not isinstance(self.mixer_config, dict):
            raise ValueError("mixer_config must be a mapping.")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ContextMILConfig:
        return cls(**{key: data[key] for key in cls.__dataclass_fields__ if key in data})


class ClassSpecificGatedAttention(nn.Module):
    """Per-class softmax pooling with an exactly decomposable linear head."""

    def __init__(self, hidden_dim: int, attention_dim: int, num_classes: int) -> None:
        super().__init__()
        self.attention_v = nn.Linear(hidden_dim, attention_dim)
        self.attention_u = nn.Linear(hidden_dim, attention_dim)
        self.attention_w = nn.Linear(attention_dim, num_classes)
        self.classifier = nn.Linear(hidden_dim, num_classes)

    def forward(self, tokens: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        gate = torch.tanh(self.attention_v(tokens)) * torch.sigmoid(self.attention_u(tokens))
        attention = torch.softmax(self.attention_w(gate), dim=0)
        contribution = attention * self.classifier(tokens)
        logits = contribution.sum(dim=0)
        return logits, attention, contribution


class ContextMIL(nn.Module):
    architecture = "context_mil"
    supports_class_contribution = True
    #: The mixer sees every patch at once: callers must not chunk the bag (``max_full_bag`` bounds it instead).
    requires_full_bag = True

    def __init__(self, config: ContextMILConfig) -> None:
        super().__init__()
        self.config = config
        self.instance_encoder = nn.Sequential(
            nn.Linear(config.in_dim, config.hidden_dim), nn.ReLU(), nn.Dropout(config.dropout),
        )
        self.mixer = mixer_class(config.mixer)(config.hidden_dim, config.mixer_config)
        self.head = ClassSpecificGatedAttention(config.hidden_dim, config.attention_dim, config.num_classes)
        self.requires_coords = bool(self.mixer.requires_coords)
        self.coord_unit = str(self.mixer.coord_unit)
        self.supports_exact_contribution = bool(self.mixer.supports_exact_contribution)
        self.permutation_invariant = bool(self.mixer.permutation_invariant)
        self.ordering = str(self.mixer.ordering)
        self.max_full_bag = config.max_full_bag

    def forward(
        self,
        bag: torch.Tensor,
        instance_chunk_size: int | None = None,
        *,
        coords: torch.Tensor | None = None,
        return_contributions: bool = False,
        return_instance_stats: bool = False,
    ) -> ABMILOutput:
        if bag.ndim != 2 or bag.shape[1] != self.config.in_dim:
            raise ValueError(f"Expected a bag of shape [N, {self.config.in_dim}], got {tuple(bag.shape)}.")
        n = bag.shape[0]
        if n == 0:
            raise EmptyBagError("Cannot classify an empty bag (0 patches).")
        if n > self.max_full_bag:
            raise BagTooLargeError(f"Bag has {n} patches; max_full_bag is {self.max_full_bag}.")
        if instance_chunk_size is not None:
            if instance_chunk_size < 1:
                raise ValueError("instance_chunk_size must be positive.")
            if instance_chunk_size < n:
                raise ValueError("ContextMIL requires a full bag; chunked evaluation is unsupported.")
        if coords is None and self.requires_coords:
            raise MissingCoordinatesError(f"Mixer '{self.config.mixer}' requires grid coordinates.")
        if coords is not None:
            if not isinstance(coords, torch.Tensor) or coords.shape != (n, 2):
                raise CoordinateGridError(f"coords must have shape ({n}, 2).")
            if coords.dtype not in (torch.int8, torch.int16, torch.int32, torch.int64) or coords.device != bag.device:
                raise CoordinateGridError("coords must be integer grid cells on the same device as bag.")
            if torch.unique(coords, dim=0).shape[0] != n:
                raise CoordinateGridError("Two patches fall into one grid cell.")
        tokens = self.mixer(self.instance_encoder(bag), coords)
        if tokens.shape != (n, self.config.hidden_dim):
            raise ValueError(f"Mixer returned {tuple(tokens.shape)}, expected ({n}, {self.config.hidden_dim}).")
        logits, class_attention, contribution = self.head(tokens)
        predicted = int(logits.argmax().item())
        bag_embedding = class_attention[:, predicted] @ tokens
        _ = return_instance_stats
        return ABMILOutput(
            logits=logits,
            attention=class_attention[:, predicted],
            bag_embedding=bag_embedding,
            class_contribution=contribution if return_contributions else None,
            class_attention=class_attention,
        )
