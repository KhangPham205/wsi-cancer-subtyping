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
        """Return ``(contract, model)``; the model is in eval mode on ``device``.

        When the validated card carries a recorded ``inference_overrides`` mapping, the single
        allow-listed override (D2 option (a): ``mixer_config.scan_backend -> reference`` for a
        ``mamba`` mixer) is applied to the built model before returning. Anything else in the
        mapping raises :class:`CheckpointError` — never a silent fallback. Checkpoint bytes and
        ``weights_sha256`` are untouched (no save path is touched here).
        """
        self.load_contract(model_id)  # id / provenance checks first
        contract, model = load_checkpoint(
            self.resolve_dir(model_id), device=device, allow_synthetic=self.allow_synthetic
        )
        self._apply_inference_overrides(model_id, model)
        return contract, model

    def _apply_inference_overrides(self, model_id: str, model: Any) -> None:
        """Apply the validated card's recorded inference overrides to the built ``model`` (no-op without any).

        Only ``mixer_config.scan_backend -> reference`` on a ``mamba`` mixer is allow-listed, and only
        from a pre-value of ``kernel`` or ``auto``; every other mapping, path, value or mixer raises
        :class:`CheckpointError`. The check is fail-closed on the raw card bytes: a card file that
        records overrides must both be allow-listed and validate, otherwise loading refuses. Torch stays
        out of this module: the card loader is imported locally and never touches the weights.
        """
        import json

        from wsi_ai.models.model_card import (
            EXPERIMENTAL_OVERRIDE_MIXER,
            EXPERIMENTAL_OVERRIDE_PATH,
            EXPERIMENTAL_OVERRIDE_VALUE,
            MODEL_CARD_FILE,
            load_model_card,
        )

        directory = self.resolve_dir(model_id)
        raw: Any = None
        try:
            raw = json.loads((directory / MODEL_CARD_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = None
        overrides = raw.get("inference_overrides") if isinstance(raw, dict) else None
        if not overrides:
            return
        if (
            not isinstance(overrides, dict)
            or set(overrides) != {EXPERIMENTAL_OVERRIDE_PATH}
            or overrides.get(EXPERIMENTAL_OVERRIDE_PATH) != EXPERIMENTAL_OVERRIDE_VALUE
        ):
            raise CheckpointError(
                f"Model '{model_id}' carries an inference override that is not allow-listed; refusing to run."
            )
        card = load_model_card(directory)
        if not isinstance(card, dict) or card.get("inference_overrides") != overrides:
            raise CheckpointError(
                f"Model '{model_id}' carries recorded inference overrides but its card does not validate; "
                "refusing to run."
            )
        mixer = getattr(model, "mixer", None)
        if mixer is None or getattr(mixer, "name", None) != EXPERIMENTAL_OVERRIDE_MIXER:
            raise CheckpointError(
                f"Model '{model_id}' carries an inference override for a "
                f"{EXPERIMENTAL_OVERRIDE_MIXER} mixer but has none; refusing to run."
            )
        blocks = [getattr(mixer, name, None) for name in ("forward_block", "backward_block")]
        blocks = [block for block in blocks if block is not None]
        if not blocks:
            raise CheckpointError(f"Model '{model_id}' has no mixer blocks to apply the override to; refusing to run.")
        for block in blocks:
            if getattr(block, "scan_backend", None) not in ("kernel", "auto"):
                raise CheckpointError(
                    f"Model '{model_id}' cannot take the recorded scan override from "
                    f"{getattr(block, 'scan_backend', None)!r}; refusing to run."
                )
            block.scan_backend = EXPERIMENTAL_OVERRIDE_VALUE
