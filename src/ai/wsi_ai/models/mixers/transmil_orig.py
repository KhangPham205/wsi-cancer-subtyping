"""Supplementary TransMIL square-grid mixer (T1-orig).

The input row order determines the square grid. A learned CLS token participates
in both Nyström blocks; its final representation is broadcast into the patch
tokens so the shared ContextMIL class head can remain unchanged. This adaptation
of the original CLS classifier makes patch maps approximate, never exact patch
attributions. The variant is descriptive and outside the primary Holm family.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import torch
from torch import nn

from wsi_ai.models.mixers import register_mixer
from wsi_ai.models.mixers.transmil import _NystromAttention


class TransMILOrigMixer(nn.Module):
    requires_coords = False
    coord_unit = "grid"
    supports_exact_contribution = False
    permutation_invariant = False
    ordering = "input_order_square"

    def __init__(self, hidden_dim: int, mixer_config: Mapping[str, Any]) -> None:
        super().__init__()
        options = dict(mixer_config)
        if set(options) - {"d_model"}:
            raise ValueError("Unknown T1-orig mixer_config options.")
        if options.get("d_model", hidden_dim) != hidden_dim:
            raise ValueError("T1-orig d_model must equal hidden_dim.")
        if hidden_dim < 8 or hidden_dim % 8:
            raise ValueError("T1-orig hidden_dim must be divisible by eight.")
        self.cls_token = nn.Parameter(torch.zeros(1, hidden_dim))
        nn.init.normal_(self.cls_token, std=0.02)
        self.first_norm = nn.LayerNorm(hidden_dim)
        self.first_attention = _NystromAttention(hidden_dim)
        self.conv7 = nn.Conv2d(hidden_dim, hidden_dim, 7, padding=3, groups=hidden_dim)
        self.conv5 = nn.Conv2d(hidden_dim, hidden_dim, 5, padding=2, groups=hidden_dim)
        self.conv3 = nn.Conv2d(hidden_dim, hidden_dim, 3, padding=1, groups=hidden_dim)
        self.second_norm = nn.LayerNorm(hidden_dim)
        self.second_attention = _NystromAttention(hidden_dim)

    def forward(self, tokens: torch.Tensor, coords: torch.Tensor | None) -> torch.Tensor:
        if tokens.ndim != 2 or not tokens.shape[0]:
            raise ValueError("T1-orig requires a non-empty [N,D] bag.")
        count, dim = tokens.shape
        side = math.isqrt(count)
        if side * side < count:
            side += 1
        pad = side * side - count
        # The original TransMIL square padding repeats existing tokens.
        square = torch.cat((tokens, tokens[:pad]), dim=0) if pad else tokens
        sequence = torch.cat((self.cls_token.to(tokens.dtype), square), dim=0)
        sequence = sequence + self.first_attention(self.first_norm(sequence))
        grid = sequence[1:].transpose(0, 1).reshape(1, dim, side, side)
        positioned = grid + self.conv7(grid) + self.conv5(grid) + self.conv3(grid)
        sequence = torch.cat((sequence[:1], positioned.flatten(2).squeeze(0).transpose(0, 1)), dim=0)
        sequence = sequence + self.second_attention(self.second_norm(sequence))
        # Preserve ContextMIL's [N,D] mixer seam. CLS carries global context;
        # the common class-specific head still produces N attention rows.
        return sequence[1:count + 1] + sequence[:1]


register_mixer("transmil_orig", TransMILOrigMixer)
