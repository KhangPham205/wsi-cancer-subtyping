"""Score one checkpoint on a list of slides through the app prediction path (Phase 16, D-11, D-12).

Held-out numbers must come from the predictor the app uses, on full bags of the pinned extraction:

* the predictor is :class:`~wsi_ai.inference.predictor.MILPredictor` with the app's default chunk size, never the
  trainer's unchunked evaluation loop;
* bags are resolved through :func:`wsi_ai.training.bag_dataset.resolve_bags` per the checkpoint contract's
  ``encoders[]`` (parts in contract order, one extraction), the whole bag is used and nothing is subsampled;
* a slide is never skipped: a missing or misaligned part raises :class:`BagResolutionError` before any model weight
  is loaded or any slide is scored.

This is a torch module for workers and CLIs only; the API process never imports it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from wsi_ai.features.feature_store import FeatureCacheEntry, FeatureCacheError
from wsi_ai.inference.predictor import MILPredictor
from wsi_ai.inference.results import ATTN_CHANNEL_GATE_MEAN
from wsi_ai.models.checkpoint import CheckpointContract, load_checkpoint, read_contract
from wsi_ai.runtime.device import ResolvedDevice, resolve_device
from wsi_ai.tasks.labels import LabeledDataset
from wsi_ai.training.bag_dataset import BagRecord, FeatureSelector, resolve_bags

REASON_MISSING_FEATURES = "missing_test_features"
REASON_MISALIGNED_FEATURES = "misaligned_features"

CHANNEL_ATTENTION_FUSION = "concat_channel_attention"


class BagResolutionError(RuntimeError):
    """A slide has no usable bag. ``reason_code`` maps to the held-out CLI exit 6; ``slide_ids`` are the slides."""

    def __init__(self, reason_code: str, message: str, slide_ids: Sequence[str] = ()) -> None:
        super().__init__(message)
        self.reason_code = reason_code
        self.message = message
        self.slide_ids = tuple(slide_ids)


@dataclass(frozen=True, eq=False)
class MemberPrediction:
    """One member's prediction on one slide. Arrays are the predictor's own outputs, never re-derived."""

    slide_id: str
    logits: np.ndarray  # [C] float32
    probabilities: np.ndarray  # [C] float32
    predicted_index: int
    attention: np.ndarray | None  # [N] float32, row i == manifest row i; None when return_attention is False
    channel_gate_mean: np.ndarray | None  # [N, B]; only for concat_channel_attention
    patch_count: int
    bag_feature_key: str
    extraction_id: str | None


def _selectors(contract: CheckpointContract) -> list[FeatureSelector]:
    """One selector per ``contract.encoders`` entry, in contract order."""
    parts = list(contract.encoders or [])
    if not parts:
        raise BagResolutionError(REASON_MISALIGNED_FEATURES, f"Model '{contract.model_id}' declares no encoder.")
    return [
        FeatureSelector(
            encoder_id=part["encoder_id"],
            encoder_weights_sha256=part["encoder_weights_sha256"],
            preprocessing_fingerprint=part["preprocessing_fingerprint"],
            patch_signature=contract.patch_extraction,
        )
        for part in parts
    ]


def resolve_member_bags(
    contract: CheckpointContract,
    slide_ids: Sequence[str],
    *,
    processed_dir: Path,
    dataset: LabeledDataset,
    extractions: Mapping[str, str],
) -> list[BagRecord]:
    """Resolve every slide's bag per the contract's encoders and the pinned extraction ids (manifests only)."""
    selectors = _selectors(contract)
    bags, missing, _notes = resolve_bags(
        processed_dir, dataset, list(slide_ids), selectors, extraction_ids=dict(extractions)
    )
    if missing:
        raise BagResolutionError(
            REASON_MISSING_FEATURES, f"{len(missing)} slide(s) have no usable feature bag.", missing
        )
    return bags


def _load_bag(bag: BagRecord) -> np.ndarray:
    """The full bag [N, D]: every part loaded, row count checked, concatenated in contract order."""
    sources = [FeatureCacheEntry(p.feature_id, p.feature_dir, p.feature_manifest) for p in bag.parts]
    arrays = []
    for k, source in enumerate(sources):
        part = source.load_embeddings()
        if part.shape[0] != bag.patch_count:
            raise FeatureCacheError(
                f"Slide {bag.slide_id}: feature part {k} ({source.feature_id}) has {part.shape[0]} rows, "
                f"expected {bag.patch_count}."
            )
        arrays.append(part)
    return arrays[0] if len(arrays) == 1 else np.concatenate(arrays, axis=1)


def predict_member(
    checkpoint_dir: Path,
    slide_ids: Sequence[str],
    *,
    processed_dir: Path,
    dataset: LabeledDataset,
    extractions: Mapping[str, str],
    device: ResolvedDevice | str,
    instance_chunk_size: int = 16384,
    return_attention: bool = True,
    allow_synthetic: bool = False,
) -> list[MemberPrediction]:
    """Predictions of one checkpoint on ``slide_ids`` through the app's predictor, in ``slide_ids`` order."""
    resolved = device if isinstance(device, ResolvedDevice) else resolve_device(device)
    contract = read_contract(checkpoint_dir)
    bags = resolve_member_bags(
        contract, slide_ids, processed_dir=processed_dir, dataset=dataset, extractions=extractions
    )
    _, model = load_checkpoint(checkpoint_dir, device=resolved.device, allow_synthetic=allow_synthetic)
    predictor = MILPredictor(contract, model, resolved, instance_chunk_size)
    channel = (contract.model_config or {}).get("fusion") == CHANNEL_ATTENTION_FUSION
    out: list[MemberPrediction] = []
    for bag in bags:
        prediction = predictor.predict(_load_bag(bag), return_contributions=False, return_instance_stats=channel)
        gate = prediction.instance_stats.get(ATTN_CHANNEL_GATE_MEAN) if channel and return_attention else None
        out.append(
            MemberPrediction(
                slide_id=bag.slide_id,
                logits=prediction.logits,
                probabilities=prediction.probabilities,
                predicted_index=prediction.predicted_index,
                attention=prediction.attention.astype(np.float32) if return_attention else None,
                channel_gate_mean=None if gate is None else np.asarray(gate, dtype=np.float32),
                patch_count=bag.patch_count,
                bag_feature_key=bag.feature_id,
                extraction_id=bag.extraction_id,
            )
        )
    return out
