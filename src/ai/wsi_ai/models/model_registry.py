"""Trusted local model registry.

Checkpoints are only ever loaded from one configured directory::

    <models_dir>/<model_id>/checkpoint.json
    <models_dir>/<model_id>/model_weights.pt

Callers address models by ``model_id`` (validated against a strict pattern and
confined to the registry root); arbitrary filesystem paths are never accepted.
Checkpoints are placed here deliberately (see ``experiments/register_model.py``),
not uploaded through the API.

Synthetic test-fixture checkpoints are hidden and refused unless the registry
is created with ``allow_synthetic=True`` (automated tests only).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from wsi_ai.models.checkpoint import (
    CHECKPOINT_JSON,
    MODEL_ID_PATTERN,
    CheckpointContract,
    CheckpointError,
    load_checkpoint,
    read_contract,
)

MODEL_UNAVAILABLE_MESSAGE = "Model unavailable — training/checkpoint required."


class ModelNotFoundError(CheckpointError):
    """No usable checkpoint with this model_id exists in the registry."""


@dataclass
class ModelEntry:
    model_id: str
    status: str  # "available" | "invalid"
    reason: str | None
    summary: dict[str, Any] | None

    def to_dict(self) -> dict[str, Any]:
        return {"model_id": self.model_id, "status": self.status, "reason": self.reason, "summary": self.summary}


class ModelRegistry:
    def __init__(self, root: Path, *, allow_synthetic: bool = False) -> None:
        self.root = Path(root).resolve()
        self.allow_synthetic = allow_synthetic

    def list_models(self) -> list[ModelEntry]:
        if not self.root.is_dir():
            return []
        entries: list[ModelEntry] = []
        for child in sorted(self.root.iterdir()):
            if not child.is_dir() or child.name.startswith(".") or not (child / CHECKPOINT_JSON).is_file():
                continue
            if not MODEL_ID_PATTERN.match(child.name):
                continue
            try:
                contract = read_contract(child)
            except CheckpointError as exc:
                entries.append(ModelEntry(child.name, "invalid", str(exc), None))
                continue
            if contract.is_synthetic and not self.allow_synthetic:
                continue
            if contract.model_id != child.name:
                entries.append(ModelEntry(child.name, "invalid", "model_id does not match directory name", None))
                continue
            entries.append(ModelEntry(child.name, "available", None, contract.summary()))
        return entries

    def available_models(self) -> list[ModelEntry]:
        return [e for e in self.list_models() if e.status == "available"]

    def resolve_dir(self, model_id: str) -> Path:
        if not MODEL_ID_PATTERN.match(model_id or ""):
            raise ModelNotFoundError(f"Invalid model_id '{model_id}'.")
        directory = (self.root / model_id).resolve()
        if directory.parent != self.root or not (directory / CHECKPOINT_JSON).is_file():
            raise ModelNotFoundError(f"Model '{model_id}' not found. {MODEL_UNAVAILABLE_MESSAGE}")
        return directory

    def load_contract(self, model_id: str) -> CheckpointContract:
        contract = read_contract(self.resolve_dir(model_id))
        if contract.model_id != model_id:
            raise CheckpointError("model_id does not match the registry directory name.")
        if contract.is_synthetic and not self.allow_synthetic:
            raise ModelNotFoundError(f"Model '{model_id}' not found. {MODEL_UNAVAILABLE_MESSAGE}")
        return contract

    def load(self, model_id: str, device: str = "cpu"):
        """Return ``(contract, model)``; the model is in eval mode on ``device``."""
        self.load_contract(model_id)  # id / provenance checks first
        return load_checkpoint(
            self.resolve_dir(model_id), device=device, allow_synthetic=self.allow_synthetic
        )
