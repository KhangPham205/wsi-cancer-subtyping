"""Slide-level MIL prediction from a trusted checkpoint.

The predictor always evaluates the full bag (every patch in the feature
cache, in manifest order) in ``eval()`` + ``inference_mode``. Large bags are
processed with ABMIL's exact chunked pooling, so results are deterministic
and never depend on a random patch subset.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import torch

from wsi_ai.models.abmil import ABMIL, EmptyBagError
from wsi_ai.models.checkpoint import (
    CheckpointContract,
    IncompatibleCheckpointError,
    check_features_compatibility,
)
from wsi_ai.models.coords import MissingCoordinatesError
from wsi_ai.models.model_registry import ModelRegistry
from wsi_ai.runtime.device import ResolvedDevice, resolve_device


@dataclass
class Prediction:
    probabilities: np.ndarray  # [C]
    predicted_index: int
    predicted_class: str
    logits: np.ndarray  # [C]
    attention: np.ndarray  # [N]
    # Exact per-patch class contribution a_i * (W_c h_i + b_c) [N, C] float32; its column sums are the logits.
    # None for a model that does not support it (association with the model output, not localisation).
    class_contribution: np.ndarray | None = None
    # Encoder-specific per-patch statistics, e.g. ``channel_gate_mean`` [N, B] (empty when the model reports none).
    instance_stats: dict[str, np.ndarray] = field(default_factory=dict)
    # Effective scan backend of the mixer that produced this prediction (e.g. ``"reference"`` when the card
    # records the D2-option-(a) override); ``None`` for a model without a scan backend. Read-only metadata:
    # setting it never changes the logits path.
    scan_backend: str | None = None

    def contribution_residual_max(self) -> float | None:
        """float64 ``max_c |sum_i class_contribution[i, c] - logits[c]|``, or None without contributions."""
        if self.class_contribution is None:
            return None
        sums = np.asarray(self.class_contribution, dtype=np.float64).sum(axis=0)
        return float(np.max(np.abs(sums - np.asarray(self.logits, dtype=np.float64))))

    def class_probabilities(self, class_names: list[str]) -> dict[str, float]:
        return {name: float(self.probabilities[i]) for i, name in enumerate(class_names)}

    def calibrated_probabilities(self, temperature: float) -> np.ndarray:
        """Temperature-scaled softmax of the logits (D-32); ``class_probabilities`` stays the raw softmax.

        Pure NumPy, float64, max-subtracted for stability. ``temperature`` must be a finite number > 0.
        """
        if isinstance(temperature, bool) or not isinstance(temperature, (int, float)):
            raise ValueError(f"temperature must be a finite number > 0, got {temperature!r}.")
        t = float(temperature)
        if not math.isfinite(t) or t <= 0.0:
            raise ValueError(f"temperature must be a finite number > 0, got {temperature!r}.")
        z = np.asarray(self.logits, dtype=np.float64) / t
        z = z - z.max()
        e = np.exp(z)
        return e / e.sum()


class MILPredictor:
    def __init__(
        self,
        contract: CheckpointContract,
        model: ABMIL,
        device: ResolvedDevice,
        instance_chunk_size: int = 16384,
    ) -> None:
        self.contract = contract
        self.device = device
        self.model = model.to(torch.device(device.device)).eval()
        self.instance_chunk_size = instance_chunk_size

    @classmethod
    def from_registry(
        cls,
        registry: ModelRegistry,
        model_id: str,
        device: ResolvedDevice | str = "auto",
        instance_chunk_size: int = 16384,
    ) -> MILPredictor:
        resolved = device if isinstance(device, ResolvedDevice) else resolve_device(device)
        contract, model = registry.load(model_id, device=resolved.device)
        return cls(contract, model, resolved, instance_chunk_size)

    def validate_parts(self, manifests: Sequence[Mapping[str, Any]]) -> None:
        """Check every feature part against its ``contract.encoders`` entry (09 D-15, D-18)."""
        problems = check_features_compatibility(self.contract, manifests)
        if problems:
            raise IncompatibleCheckpointError(
                f"Model '{self.contract.model_id}' is incompatible with these features: " + "; ".join(problems)
            )

    def validate_features(self, feature_manifest: dict[str, Any]) -> None:
        """One-part wrapper of :meth:`validate_parts` (kept for the Phase 3 callers)."""
        self.validate_parts([feature_manifest])

    @torch.inference_mode()
    def predict(
        self,
        embeddings: np.ndarray,
        *,
        coords: np.ndarray | torch.Tensor | None = None,
        return_contributions: bool = True,
        return_instance_stats: bool = True,
    ) -> Prediction:
        """Score the full bag in manifest order, forwarding grid coords when given (19-03, D2).

        ``coords`` is keyword-only ``[N, 2]`` int64 grid cells from
        :func:`wsi_ai.models.coords.coords_for_cache` (same rows as ``embeddings``,
        full bag, no resampling). ABMIL/dual-path ignore it (19-02 identity);
        a model with ``requires_coords=True`` without coords raises
        :class:`MissingCoordinatesError` (never a silent fallback).
        """
        if embeddings.ndim != 2 or embeddings.shape[0] == 0:
            raise EmptyBagError("Cannot predict from an empty bag.")
        if embeddings.shape[1] != self.contract.embedding_dim:
            raise IncompatibleCheckpointError(
                f"Embedding dim {embeddings.shape[1]} != model embedding_dim {self.contract.embedding_dim}."
            )
        x = torch.from_numpy(np.ascontiguousarray(embeddings, dtype=np.float32)).to(
            next(self.model.parameters()).device
        )
        coords_tensor: torch.Tensor | None = None
        if coords is not None:
            if isinstance(coords, torch.Tensor):
                if coords.shape[0] != embeddings.shape[0]:
                    raise ValueError(
                        f"coords has {int(coords.shape[0])} rows, embeddings has {embeddings.shape[0]}."
                    )
                coords_tensor = coords.to(x.device)
            else:
                try:
                    coords_np = np.ascontiguousarray(np.asarray(coords), dtype=np.int64)
                except Exception as exc:
                    raise ValueError(f"coords must be an [N, 2] int64 array: {exc}.") from exc
                if coords_np.ndim != 2 or coords_np.shape[1] != 2:
                    raise ValueError(f"coords must have shape [N, 2], got {tuple(coords_np.shape)}.")
                if coords_np.shape[0] != embeddings.shape[0]:
                    raise ValueError(
                        f"coords has {coords_np.shape[0]} rows, embeddings has {embeddings.shape[0]}."
                    )
                coords_tensor = torch.from_numpy(coords_np).to(x.device)
        elif bool(getattr(self.model, "requires_coords", False)):
            raise MissingCoordinatesError("Model requires coords but none were provided.")
        flags: dict[str, bool] = {}
        if getattr(self.model, "supports_class_contribution", False):
            flags = {"return_contributions": return_contributions, "return_instance_stats": return_instance_stats}
        # A full-bag model (context MIL) scores every patch in one pass and bounds the bag with its own
        # max_full_bag (BagTooLargeError above it); the chunked two-pass pooling is an ABMIL/dual-path path only.
        chunk = None if getattr(self.model, "requires_full_bag", False) else self.instance_chunk_size
        out = self.model(x, instance_chunk_size=chunk, coords=coords_tensor, **flags)
        logits = out.logits.float()
        probs = torch.softmax(logits, dim=0).cpu().numpy()
        idx = int(probs.argmax())
        mixer = getattr(self.model, "mixer", None)
        scan_backend = getattr(mixer, "last_backend", None)
        return Prediction(
            probabilities=probs,
            predicted_index=idx,
            predicted_class=self.contract.class_names[idx],
            logits=logits.cpu().numpy(),
            attention=out.attention.float().cpu().numpy(),
            class_contribution=(
                None if out.class_contribution is None else out.class_contribution.float().cpu().numpy()
            ),
            instance_stats={k: v.float().cpu().numpy() for k, v in (out.instance_stats or {}).items()},
            scan_backend=scan_backend if isinstance(scan_backend, str) else None,
        )
