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

from dataclasses import asdict, dataclass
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


class ABMIL(nn.Module):
    architecture = "abmil"

    def __init__(self, config: ABMILConfig) -> None:
        super().__init__()
        self.config = config
        self.instance_encoder = nn.Sequential(
            nn.Linear(config.in_dim, config.hidden_dim),
            nn.ReLU(),
            nn.Dropout(config.dropout),
        )
        self.attention_v = nn.Linear(config.hidden_dim, config.attention_dim)
        self.attention_u = nn.Linear(config.hidden_dim, config.attention_dim) if config.gated else None
        self.attention_w = nn.Linear(config.attention_dim, 1)
        self.classifier = nn.Linear(config.hidden_dim, config.num_classes)

    def _attention_logits(self, h: torch.Tensor) -> torch.Tensor:
        a = torch.tanh(self.attention_v(h))
        if self.attention_u is not None:
            a = a * torch.sigmoid(self.attention_u(h))
        return self.attention_w(a).squeeze(-1)

    def forward(self, bag: torch.Tensor, instance_chunk_size: int | None = None) -> ABMILOutput:
        if bag.ndim != 2:
            raise ValueError(f"Expected a bag of shape [N, {self.config.in_dim}], got {tuple(bag.shape)}.")
        if bag.shape[0] == 0:
            raise EmptyBagError("Cannot classify an empty bag (0 patches).")
        if bag.shape[1] != self.config.in_dim:
            raise ValueError(f"Bag embedding dim {bag.shape[1]} != model in_dim {self.config.in_dim}.")

        n = bag.shape[0]
        if instance_chunk_size is None or n <= instance_chunk_size:
            h = self.instance_encoder(bag)
            attention = torch.softmax(self._attention_logits(h), dim=0)
            z = attention @ h
        else:
            if self.training:
                raise RuntimeError("Chunked evaluation is only supported in eval mode.")
            z, attention = self._chunked_pool(bag, instance_chunk_size)
        return ABMILOutput(logits=self.classifier(z), attention=attention, bag_embedding=z)

    def _chunked_pool(self, bag: torch.Tensor, chunk: int) -> tuple[torch.Tensor, torch.Tensor]:
        # Pass 1: attention logits for all instances (N floats).
        logits = torch.cat([
            self._attention_logits(self.instance_encoder(bag[i:i + chunk]))
            for i in range(0, bag.shape[0], chunk)
        ])
        attention = torch.softmax(logits, dim=0)
        # Pass 2: weighted sum of instance embeddings, chunk by chunk.
        z = torch.zeros(self.config.hidden_dim, dtype=bag.dtype, device=bag.device)
        for i in range(0, bag.shape[0], chunk):
            z = z + attention[i:i + chunk] @ self.instance_encoder(bag[i:i + chunk])
        return z, attention
