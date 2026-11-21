"""Identity context mixer: the P1-cls baseline shares the T/M head."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import torch
from torch import nn

from wsi_ai.models.mixers import register_mixer


class IdentityMixer(nn.Module):
    requires_coords = False
    coord_unit = "grid"
    supports_exact_contribution = True
    permutation_invariant = True
    ordering = "identity"

    def __init__(self, hidden_dim: int, mixer_config: Mapping[str, Any]) -> None:
        super().__init__()
        if mixer_config:
            raise ValueError("Identity mixer accepts no mixer_config options.")
        self.hidden_dim = hidden_dim

    def forward(self, tokens: torch.Tensor, coords: torch.Tensor | None = None) -> torch.Tensor:
        _ = coords
        return tokens


register_mixer("identity", IdentityMixer)
