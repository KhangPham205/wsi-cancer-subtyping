"""Real-grid TransMIL mixer (T1, Phase 20A).

The shared ``ContextMIL`` owns the 1024-to-256 projection and class-specific
attention head. This module only mixes its projected patch tokens: Nyström
attention, real-grid PPEG, then a second Nyström attention layer. Tokens are
ordered by grid cell before attention and restored to input order afterwards.

PPEG evaluates depthwise 7/5/3 convolutions on small grid tiles with a 3-cell
halo. Empty grid cells are zero; tiling gives the same patch outputs as placing
every token on one dense slide-wide grid, without allocating that whole grid.
The Nyström dimensions and residual value convolution match the K-03b resource
spike. T1 resource use must still be measured on the complete model (20A-02).

References: Shao et al., TransMIL (NeurIPS 2021); Xiong et al., Nyströmformer
(AAAI 2021). The implementation here is local to the project.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import torch
import torch.nn.functional as F
from torch import nn

from wsi_ai.models.coords import CoordinateGridError, MissingCoordinatesError
from wsi_ai.models.mixers import register_mixer


def _iterative_pinv(matrix: torch.Tensor, iterations: int = 6) -> torch.Tensor:
    """Moore-Penrose inverse approximation for a batch of square matrices.

    The attention matrices are float32 here even under mixed precision. The
    sixth-order iteration avoids a costly differentiable SVD per slide.
    """
    size = matrix.shape[-1]
    identity = torch.eye(size, dtype=matrix.dtype, device=matrix.device)
    absolute = matrix.abs()
    row_max = absolute.sum(dim=-1).amax(dim=-1)
    col_max = absolute.sum(dim=-2).amax(dim=-1)
    scale = (row_max * col_max).clamp_min(torch.finfo(matrix.dtype).eps)
    inverse = matrix.transpose(-1, -2) / scale[..., None, None]
    for _ in range(iterations):
        product = matrix @ inverse
        inverse = 0.25 * (inverse @ (13 * identity - product @ (
            15 * identity - product @ (7 * identity - product)
        )))
    return inverse


class _NystromAttention(nn.Module):
    """One full-bag attention block with 256 landmarks and a value residual."""

    def __init__(self, dim: int, *, heads: int = 8, landmarks: int = 256) -> None:
        super().__init__()
        if dim % heads:
            raise ValueError("TransMIL hidden_dim must be divisible by 8 heads.")
        self.heads = heads
        self.head_dim = dim // heads
        self.landmarks = landmarks
        self.scale = self.head_dim ** -0.5
        self.qkv = nn.Linear(dim, dim * 3, bias=False)
        self.output = nn.Linear(dim, dim)
        # K-03b used the 33-token per-head value residual of nystrom-attention.
        self.value_residual = nn.Conv2d(heads, heads, (33, 1), padding=(16, 0), groups=heads, bias=False)

    def forward(self, tokens: torch.Tensor) -> torch.Tensor:
        count, dim = tokens.shape
        heads, width = self.heads, self.head_dim
        q, k, v = self.qkv(tokens).reshape(count, 3, heads, width).permute(1, 2, 0, 3).unbind(0)
        q = q * self.scale

        # The factorization and inverse must remain float32 under CUDA AMP.
        with torch.autocast(device_type=tokens.device.type, enabled=False):
            # With at most one token per landmark, ordinary attention is the
            # exact limit and avoids a mostly empty 256-by-256 inverse.
            if count <= self.landmarks:
                probabilities = (q.float() @ k.float().transpose(-1, -2)).softmax(dim=-1)
                mixed = probabilities @ v.float()
            else:
                groups = (count + self.landmarks - 1) // self.landmarks
                padding = groups * self.landmarks - count
                q_pad = F.pad(q, (0, 0, 0, padding))
                k_pad = F.pad(k, (0, 0, 0, padding))
                v_pad = F.pad(v, (0, 0, 0, padding))
                q_landmarks = q_pad.reshape(heads, self.landmarks, groups, width).float().sum(dim=2)
                k_landmarks = k_pad.reshape(heads, self.landmarks, groups, width).float().sum(dim=2)
                valid = torch.full((self.landmarks,), groups, device=tokens.device, dtype=torch.float32)
                if padding:
                    valid[-1] -= padding
                q_landmarks = q_landmarks / valid[None, :, None]
                k_landmarks = k_landmarks / valid[None, :, None]

                # A(Q,K~) A(Q~,K~)^+ A(Q~,K) V. Padded keys are masked;
                # padded query outputs are removed before the value residual.
                first = (q_pad.float() @ k_landmarks.transpose(-1, -2)).softmax(dim=-1)
                middle = (q_landmarks @ k_landmarks.transpose(-1, -2)).softmax(dim=-1)
                last_scores = q_landmarks @ k_pad.float().transpose(-1, -2)
                if padding:
                    last_scores[..., -padding:] = torch.finfo(last_scores.dtype).min
                last = last_scores.softmax(dim=-1)
                inverse = _iterative_pinv(middle)
                mixed = (first @ inverse) @ (last @ v_pad.float())
                mixed = mixed[..., :count, :]

        residual = self.value_residual(v.unsqueeze(0)).squeeze(0)
        mixed = mixed.to(v.dtype) + residual
        return self.output(mixed.transpose(0, 1).reshape(count, dim))


class _RealGridPPEG(nn.Module):
    """Exact patch-site depthwise PPEG on real grid cells, with bounded tiles."""

    def __init__(self, dim: int, tile_size: int = 128) -> None:
        super().__init__()
        self.tile_size = tile_size
        self.conv7 = nn.Conv2d(dim, dim, 7, padding=3, groups=dim)
        self.conv5 = nn.Conv2d(dim, dim, 5, padding=2, groups=dim)
        self.conv3 = nn.Conv2d(dim, dim, 3, padding=1, groups=dim)

    def forward(self, tokens: torch.Tensor, coords: torch.Tensor) -> torch.Tensor:
        cells = coords.to(torch.int64) - coords.to(torch.int64).amin(dim=0)
        rows, cols = cells.unbind(dim=1)
        tile_size = self.tile_size
        tile_cols = int(cols.max().item()) // tile_size + 1
        tile_ids = (rows // tile_size) * tile_cols + cols // tile_size
        side = tile_size + 6  # 3-cell halo for the largest PPEG kernel
        output = torch.zeros_like(tokens)

        for tile_id in torch.unique(tile_ids, sorted=True).tolist():
            tile_row, tile_col = divmod(tile_id, tile_cols)
            row0, col0 = tile_row * tile_size, tile_col * tile_size
            center = torch.nonzero(tile_ids == tile_id, as_tuple=True)[0]
            halo = torch.nonzero(
                (rows >= row0 - 3) & (rows < row0 + tile_size + 3)
                & (cols >= col0 - 3) & (cols < col0 + tile_size + 3),
                as_tuple=True,
            )[0]
            halo_cells = cells.index_select(0, halo)
            positions = (halo_cells[:, 0] - row0 + 3) * side + halo_cells[:, 1] - col0 + 3
            flat = tokens.new_zeros((tokens.shape[1], side * side))
            flat = flat.index_copy(1, positions, tokens.index_select(0, halo).transpose(0, 1))
            grid = flat.reshape(1, tokens.shape[1], side, side)
            convolved = self.conv7(grid) + self.conv5(grid) + self.conv3(grid)
            center_cells = cells.index_select(0, center)
            row = center_cells[:, 0] - row0 + 3
            col = center_cells[:, 1] - col0 + 3
            selected = convolved[0, :, row, col].transpose(0, 1)
            output = output.index_copy(0, center, selected)
        return tokens + output


class TransMILMixer(nn.Module):
    """T1 mixer for the shared ContextMIL model: ``[N,D], [N,2] -> [N,D]``."""

    requires_coords = True
    coord_unit = "grid"
    supports_exact_contribution = True
    permutation_invariant = True
    ordering = "row_major_grid"

    def __init__(self, hidden_dim: int, mixer_config: Mapping[str, Any]) -> None:
        super().__init__()
        options = dict(mixer_config)
        unknown = sorted(set(options) - {"d_model", "tile_size"})
        if unknown:
            raise ValueError(f"Unknown TransMIL mixer_config options: {unknown}")
        if options.get("d_model", hidden_dim) != hidden_dim:
            raise ValueError("TransMIL mixer_config.d_model must equal hidden_dim.")
        if hidden_dim < 8 or hidden_dim % 8:
            raise ValueError("TransMIL hidden_dim must be positive and divisible by 8.")
        tile_size = options.get("tile_size", 128)
        if not isinstance(tile_size, int) or isinstance(tile_size, bool) or tile_size < 8:
            raise ValueError("TransMIL tile_size must be an integer >= 8.")
        self.first_norm = nn.LayerNorm(hidden_dim)
        self.first_attention = _NystromAttention(hidden_dim)
        self.ppeg = _RealGridPPEG(hidden_dim, tile_size)
        self.second_norm = nn.LayerNorm(hidden_dim)
        self.second_attention = _NystromAttention(hidden_dim)

    def forward(self, tokens: torch.Tensor, coords: torch.Tensor | None) -> torch.Tensor:
        if coords is None:
            raise MissingCoordinatesError("TransMIL T1 needs real-grid patch coordinates.")
        if tokens.shape[0] == 0:
            raise ValueError("TransMIL T1 cannot mix an empty bag.")
        if coords.ndim != 2 or coords.shape != (tokens.shape[0], 2):
            raise CoordinateGridError(f"coords must be [N, 2] for N={tokens.shape[0]}.")
        if coords.device != tokens.device or coords.dtype not in (torch.int8, torch.int16, torch.int32, torch.int64):
            raise CoordinateGridError("coords must be integer grid cells on the token device.")
        if torch.unique(coords, dim=0).shape[0] != tokens.shape[0]:
            raise CoordinateGridError("Two patches fall into one grid cell.")
        cells = coords.to(torch.int64) - coords.to(torch.int64).amin(dim=0)
        width = cells[:, 1].max() + 1
        order = torch.argsort(cells[:, 0] * width + cells[:, 1])
        inverse = torch.argsort(order)
        ordered = tokens.index_select(0, order)
        ordered_cells = cells.index_select(0, order)
        ordered = ordered + self.first_attention(self.first_norm(ordered))
        ordered = self.ppeg(ordered, ordered_cells)
        ordered = ordered + self.second_attention(self.second_norm(ordered))
        return ordered.index_select(0, inverse)


register_mixer("transmil", TransMILMixer)
