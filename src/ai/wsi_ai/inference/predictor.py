"""Slide-level MIL prediction from a trusted checkpoint.

The predictor always evaluates the full bag (every patch in the feature
cache, in manifest order) in ``eval()`` + ``inference_mode``. Large bags are
processed with ABMIL's exact chunked pooling, so results are deterministic
and never depend on a random patch subset.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import torch

from wsi_ai.models.abmil import ABMIL, EmptyBagError
from wsi_ai.models.checkpoint import (
    CheckpointContract,
    IncompatibleCheckpointError,
    check_feature_compatibility,
)
from wsi_ai.models.model_registry import ModelRegistry
from wsi_ai.runtime.device import ResolvedDevice, resolve_device


@dataclass
class Prediction:
    probabilities: np.ndarray  # [C]
    predicted_index: int
    predicted_class: str
    logits: np.ndarray  # [C]
    attention: np.ndarray  # [N]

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

    def validate_features(self, feature_manifest: dict[str, Any]) -> None:
        problems = check_feature_compatibility(self.contract, feature_manifest)
        if problems:
            raise IncompatibleCheckpointError(
                f"Model '{self.contract.model_id}' is incompatible with these features: " + "; ".join(problems)
            )

    @torch.inference_mode()
    def predict(self, embeddings: np.ndarray) -> Prediction:
        if embeddings.ndim != 2 or embeddings.shape[0] == 0:
            raise EmptyBagError("Cannot predict from an empty bag.")
        if embeddings.shape[1] != self.contract.embedding_dim:
            raise IncompatibleCheckpointError(
                f"Embedding dim {embeddings.shape[1]} != model embedding_dim {self.contract.embedding_dim}."
            )
        x = torch.from_numpy(np.ascontiguousarray(embeddings, dtype=np.float32)).to(self.model.classifier.weight.device)
        out = self.model(x, instance_chunk_size=self.instance_chunk_size)
        logits = out.logits.float()
        probs = torch.softmax(logits, dim=0).cpu().numpy()
        idx = int(probs.argmax())
        return Prediction(
            probabilities=probs,
            predicted_index=idx,
            predicted_class=self.contract.class_names[idx],
            logits=logits.cpu().numpy(),
            attention=out.attention.float().cpu().numpy(),
        )
