"""Minimal context-MIL stub wiring the Mamba mixer (Phase 20B; owner HungPham-VNU).

STUB — not the shared 19-S2b base. The shared base (``models/context_mil.py``, the
mixer registry with ``identity``/``transmil``/``mamba``, checkpoint 1.2) belongs to
TV3 and does not exist yet; this module implements ADR-74 D5/D6/D7 minimally so the
Mamba mixer can be trained before 19-S2b lands:

* D5: shared 256-d projection, class-specific gated attention head
  (``a_c = softmax_i(w_c . (tanh(V h_i) * sigmoid(U h_i)))``, ``logit_c = W_c z_c + b_c``),
  exact per-patch class contributions;
* D6: ``attention [N]`` is the attention of the predicted class (argmax of the
  logits); ``class_attention [N, C]`` is always returned;
* D7: full bag, never truncated; bags larger than ``max_full_bag`` raise
  :class:`BagTooLargeError`; ``instance_chunk_size`` is accepted and ignored.

Results trained on this stub are a recorded protocol deviation: same head maths as
the planned shared base, but the projection/head code is a copy, not the shared
implementation. To be replaced by / reconciled with ``models/context_mil.py`` when
19-S2b lands (then this module is deleted and its checkpoints re-validated).

Update 2026-11-17 (rebase onto ``phase19-shared``): 19-S2b has landed. The Mamba mixer is now
also registered as ``mamba`` in the shared registry (``mixers.mamba.ContextMambaMixer``), so
``build_model("context_mil", {..., "mixer": "mamba"})`` works and passes the ADR-74 contract
test. Moving the 20B runner off this stub and deleting it is still open (20B integration).
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np
import torch
from torch import nn

from wsi_ai.models.abmil import ABMILOutput, EmptyBagError
from wsi_ai.models.coords import CoordinateGridError, MissingCoordinatesError
from wsi_ai.models.mixers.mamba import MambaMixer, MambaMixerConfig


@dataclass(frozen=True)
class ContextMILStubConfig:
    in_dim: int
    num_classes: int
    hidden_dim: int = 256
    attention_dim: int = 128
    dropout: float = 0.25
    mixer: str = "mamba"
    mixer_config: dict[str, Any] = field(default_factory=dict)
    max_full_bag: int = 32768

    def __post_init__(self) -> None:
        for name in ("in_dim", "hidden_dim", "attention_dim"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"ContextMILStub {name} must be an integer >= 1, got {value!r}.")
        if isinstance(self.num_classes, bool) or not isinstance(self.num_classes, int) or self.num_classes < 2:
            raise ValueError(f"ContextMILStub requires num_classes >= 2, got {self.num_classes!r}.")
        if not isinstance(self.dropout, (int, float)) or isinstance(self.dropout, bool):
            raise ValueError(f"dropout must be a number in [0, 1), got {self.dropout!r}.")
        if not 0.0 <= float(self.dropout) < 1.0:
            raise ValueError(f"dropout must be in [0, 1), got {self.dropout!r}.")
        if self.mixer != "mamba":
            raise ValueError(f"ContextMILStub only supports mixer 'mamba', got {self.mixer!r}.")
        if not isinstance(self.mixer_config, dict):
            raise ValueError(f"mixer_config must be a mapping, got {self.mixer_config!r}.")
        d_model = self.mixer_config.get("d_model")
        if d_model is not None and d_model != self.hidden_dim:
            raise ValueError(
                f"mixer_config d_model {d_model!r} must equal hidden_dim {self.hidden_dim}."
            )
        if isinstance(self.max_full_bag, bool) or not isinstance(self.max_full_bag, int) or self.max_full_bag < 1:
            raise ValueError(f"max_full_bag must be an integer >= 1, got {self.max_full_bag!r}.")

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["mixer_config"] = dict(self.mixer_config)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ContextMILStubConfig:
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


@dataclass
class ContextMILOutput(ABMILOutput):
    class_attention: torch.Tensor | None = None  # [N, C], per-class attention weights


class BagTooLargeError(ValueError):
    """A bag exceeds the mixer's ``max_full_bag`` (19-S1 D7: never truncate)."""


class ContextMILStub(nn.Module):
    architecture = "context_mil_stub"
    supports_class_contribution = True
    requires_coords = True
    supports_exact_contribution = True
    permutation_invariant = True
    coord_unit = "grid"

    def __init__(self, config: ContextMILStubConfig) -> None:
        super().__init__()
        if config.mixer != "mamba":
            raise ValueError(f"ContextMILStub only supports mixer 'mamba', got {config.mixer!r}.")
        mixer_params = dict(config.mixer_config or {})
        if mixer_params.get("d_model", config.hidden_dim) != config.hidden_dim:
            raise ValueError(
                f"mixer_config d_model {mixer_params.get('d_model')!r} must equal hidden_dim {config.hidden_dim}."
            )
        mixer_params["d_model"] = config.hidden_dim
        self.config = config
        self.projection = nn.Sequential(
            nn.Linear(config.in_dim, config.hidden_dim),
            nn.ReLU(),
            nn.Dropout(config.dropout),
        )
        self.mixer = MambaMixer(MambaMixerConfig.from_dict(mixer_params))
        self.attention_v = nn.Linear(config.hidden_dim, config.attention_dim)
        self.attention_u = nn.Linear(config.hidden_dim, config.attention_dim)
        self.attention_w = nn.Linear(config.attention_dim, config.num_classes)
        self.classifier_weight = nn.Parameter(torch.empty(config.num_classes, config.hidden_dim))
        self.classifier_bias = nn.Parameter(torch.empty(config.num_classes))
        bound = 1.0 / math.sqrt(config.hidden_dim)
        nn.init.uniform_(self.classifier_weight, -bound, bound)
        nn.init.uniform_(self.classifier_bias, -bound, bound)

    def forward(
        self,
        bag: torch.Tensor,
        instance_chunk_size: int | None = None,
        *,
        coords: torch.Tensor | np.ndarray | None = None,
        return_contributions: bool = False,
        return_instance_stats: bool = False,
    ) -> ContextMILOutput:
        # ``instance_chunk_size`` is accepted for signature compatibility (19-S1 D2)
        # and ignored: context mixers always run on the full bag (D7).
        _ = instance_chunk_size
        _ = return_instance_stats
        if bag.ndim != 2:
            raise ValueError(f"Expected a bag of shape [N, {self.config.in_dim}], got {tuple(bag.shape)}.")
        if bag.shape[0] == 0:
            raise EmptyBagError("Cannot classify an empty bag (0 patches).")
        if bag.shape[1] != self.config.in_dim:
            raise ValueError(f"Bag embedding dim {bag.shape[1]} != model in_dim {self.config.in_dim}.")
        if coords is None:
            raise MissingCoordinatesError("ContextMILStub requires grid coords (19-S1 D3): pass coords.")
        coords_t = self._as_coords(coords, bag)
        n = bag.shape[0]
        if n > self.config.max_full_bag:
            raise BagTooLargeError(
                f"Bag has {n} patches, exceeding max_full_bag {self.config.max_full_bag}; refusing to truncate."
            )
        h = self.mixer(self.projection(bag), coords_t)
        gate = torch.tanh(self.attention_v(h)) * torch.sigmoid(self.attention_u(h))
        scores = self.attention_w(gate)  # [N, C]
        class_attention = torch.softmax(scores, dim=0)  # [N, C]
        pooled = class_attention.transpose(0, 1) @ h  # [C, hidden]
        logits = (pooled * self.classifier_weight).sum(dim=-1) + self.classifier_bias  # [C]
        predicted = int(torch.argmax(logits.detach()).item())
        contribution = None
        if return_contributions:
            per_patch_logits = h @ self.classifier_weight.t() + self.classifier_bias  # [N, C]
            contribution = class_attention * per_patch_logits
        return ContextMILOutput(
            logits=logits,
            attention=class_attention[:, predicted],
            bag_embedding=pooled[predicted],
            class_contribution=contribution,
            instance_stats={},
            class_attention=class_attention,
        )

    @staticmethod
    def _as_coords(coords: torch.Tensor | np.ndarray, bag: torch.Tensor) -> torch.Tensor:
        if isinstance(coords, torch.Tensor):
            coords_t = coords.to(bag.device)
        else:
            try:
                coords_t = torch.as_tensor(np.ascontiguousarray(coords)).to(bag.device)
            except (TypeError, ValueError) as exc:
                raise CoordinateGridError(f"coords must be an [N, 2] integer array, got {type(coords).__name__}.") from exc
        if coords_t.is_floating_point() or coords_t.dtype == torch.bool:
            pass  # the mixer reports the dtype error; never silently round here
        else:
            coords_t = coords_t.to(torch.int64)
        n = bag.shape[0]
        if coords_t.ndim != 2 or coords_t.shape[1] != 2 or coords_t.shape[0] != n:
            raise CoordinateGridError(f"coords must be [N, 2] for N={n}, got {tuple(coords_t.shape)}.")
        return coords_t
