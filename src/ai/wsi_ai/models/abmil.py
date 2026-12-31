"""Attention-based Multiple Instance Learning (ABMIL) slide classifier.

Implements the gated attention pooling of Ilse, Tomczak & Welling,
"Attention-based Deep Multiple Instance Learning", ICML 2018, applied to
frozen patch embeddings, followed by a linear multi-class head:

    h_i = Dropout(ReLU(W_1 x_i))                       instance embedding
    s_i = w^T (tanh(V h_i) * sigmoid(U h_i))           attention logit (gated)
    a_i = softmax_i(s_i)                               attention weight
    z   = sum_i a_i h_i                                slide embedding
    logits = W_c z                                     C-class logits

Input is one variable-size bag ``[N, in_dim]`` (N >= 1). Empty bags raise
``EmptyBagError``. This is ABMIL only — not CLAM (no instance-level
clustering loss, no per-class attention branches).

For inference on very large bags, ``instance_chunk_size`` evaluates the same
function in chunks with an exact two-pass softmax, so no patch is dropped and
the result equals the unchunked computation up to floating-point rounding.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

import torch
from torch import nn


class EmptyBagError(ValueError):
    """A slide bag contains no patch embeddings."""


@dataclass(frozen=True)
class ABMILConfig:
    in_dim: int
    num_classes: int
    hidden_dim: int = 256
    attention_dim: int = 128
    dropout: float = 0.25
    gated: bool = True

    def __post_init__(self) -> None:
        if self.in_dim < 1 or self.hidden_dim < 1 or self.attention_dim < 1:
            raise ValueError("ABMIL dimensions must be positive.")
        if self.num_classes < 2:
            raise ValueError("ABMIL requires num_classes >= 2.")
        if not 0.0 <= self.dropout < 1.0:
            raise ValueError("dropout must be in [0, 1).")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ABMILConfig:
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


@dataclass
class ABMILOutput:
    logits: torch.Tensor  # [C]
    attention: torch.Tensor  # [N], softmax weights summing to 1
    bag_embedding: torch.Tensor  # [hidden_dim]
    # Per-patch contribution to each class logit, a_i * (W_c h_i + b_c): its column sums are the logits
    # exactly (sum a_i = 1, the head is linear incl. bias). Only filled when ``return_contributions``.
    class_contribution: torch.Tensor | None = None  # [N, C]
    # Encoder-specific per-patch statistics (e.g. dual-path ``channel_gate_mean`` [N, B]); only filled
    # when ``return_instance_stats`` and the instance encoder reports any.
    instance_stats: dict[str, torch.Tensor] = field(default_factory=dict)
    # ContextMIL adds per-class maps; legacy models leave this unset.
    class_attention: torch.Tensor | None = None  # [N, C]


class ABMIL(nn.Module):
    architecture = "abmil"
    supports_class_contribution = True
    requires_coords = False
    supports_exact_contribution = True
    permutation_invariant = True

    def __init__(self, config: ABMILConfig) -> None:
        super().__init__()
        self.config = config
        self.instance_encoder = self._build_instance_encoder(config)
        self.attention_v = nn.Linear(config.hidden_dim, config.attention_dim)
        self.attention_u = nn.Linear(config.hidden_dim, config.attention_dim) if config.gated else None
        self.attention_w = nn.Linear(config.attention_dim, 1)
        self.classifier = nn.Linear(config.hidden_dim, config.num_classes)

    def _build_instance_encoder(self, config: ABMILConfig) -> nn.Module:
        """Hook: the per-patch encoder ``[n, in_dim] -> [n, hidden_dim]``.

        The default is the original ``Sequential(Linear, ReLU, Dropout)`` so its state-dict keys
        (``instance_encoder.0.*``) and every existing checkpoint are unchanged.
        """
        return nn.Sequential(
            nn.Linear(config.in_dim, config.hidden_dim),
            nn.ReLU(),
            nn.Dropout(config.dropout),
        )

    def _encode(self, x: torch.Tensor, stats: dict[str, torch.Tensor] | None = None) -> torch.Tensor:
        """Run the instance encoder; ``stats`` is an optional sink for encoder statistics (ignored here)."""
        return self.instance_encoder(x)

    def _attention_logits(self, h: torch.Tensor) -> torch.Tensor:
        a = torch.tanh(self.attention_v(h))
        if self.attention_u is not None:
            a = a * torch.sigmoid(self.attention_u(h))
        return self.attention_w(a).squeeze(-1)

    def forward(
        self,
        bag: torch.Tensor,
        instance_chunk_size: int | None = None,
        *,
        coords: torch.Tensor | None = None,
        return_contributions: bool = False,
        return_instance_stats: bool = False,
    ) -> ABMILOutput:
        # ``coords`` is part of the shared context-MIL contract (19-S1 D2): ABMIL
        # ignores it everywhere (including the chunked path), so outputs are
        # byte-identical with and without it. It stays keyword-only so existing
        # positional calls ``model(bag, chunk)`` keep working (Q1).
        _ = coords
        if bag.ndim != 2:
            raise ValueError(f"Expected a bag of shape [N, {self.config.in_dim}], got {tuple(bag.shape)}.")
        if bag.shape[0] == 0:
            raise EmptyBagError("Cannot classify an empty bag (0 patches).")
        if bag.shape[1] != self.config.in_dim:
            raise ValueError(f"Bag embedding dim {bag.shape[1]} != model in_dim {self.config.in_dim}.")

        n = bag.shape[0]
        contribution: torch.Tensor | None = None
        stats: dict[str, torch.Tensor] = {}
        if instance_chunk_size is None or n <= instance_chunk_size:
            h = self._encode(bag, stats if return_instance_stats else None)
            attention = torch.softmax(self._attention_logits(h), dim=0)
            z = attention @ h
            if return_contributions:
                contribution = attention[:, None] * self.classifier(h)
        else:
            if self.training:
                raise RuntimeError("Chunked evaluation is only supported in eval mode.")
            z, attention, contribution, stats = self._chunked_pool(
                bag, instance_chunk_size, return_contributions, return_instance_stats,
            )
        return ABMILOutput(
            logits=self.classifier(z), attention=attention, bag_embedding=z,
            class_contribution=contribution, instance_stats=stats,
        )

    def _chunked_pool(
        self,
        bag: torch.Tensor,
        chunk: int,
        return_contributions: bool = False,
        return_instance_stats: bool = False,
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor | None, dict[str, torch.Tensor]]:
        # Pass 1: attention logits for all instances (N floats).
        logits = torch.cat([
            self._attention_logits(self._encode(bag[i:i + chunk], None))
            for i in range(0, bag.shape[0], chunk)
        ])
        attention = torch.softmax(logits, dim=0)
        # Pass 2: weighted sum of instance embeddings (plus contributions/stats), chunk by chunk.
        z = torch.zeros(self.config.hidden_dim, dtype=bag.dtype, device=bag.device)
        contributions: list[torch.Tensor] = []
        stat_chunks: dict[str, list[torch.Tensor]] = {}
        for i in range(0, bag.shape[0], chunk):
            chunk_stats: dict[str, torch.Tensor] | None = {} if return_instance_stats else None
            h = self._encode(bag[i:i + chunk], chunk_stats)
            z = z + attention[i:i + chunk] @ h
            if return_contributions:
                contributions.append(attention[i:i + chunk, None] * self.classifier(h))
            for key, value in (chunk_stats or {}).items():
                stat_chunks.setdefault(key, []).append(value)
        contribution = torch.cat(contributions) if return_contributions else None
        stats = {key: torch.cat(values) for key, values in stat_chunks.items()}
        return z, attention, contribution, stats
