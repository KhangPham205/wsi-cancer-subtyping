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
import torch

from wsi_ai.features.feature_store import (
    FeatureCacheEntry,
    FeatureCacheError,
    list_feature_caches,
)
from wsi_ai.inference.predictor import MILPredictor
from wsi_ai.inference.results import ATTN_CHANNEL_GATE_MEAN
from wsi_ai.models.coords import CoordinateGridError, coords_for_cache
from wsi_ai.models.checkpoint import (
    CheckpointContract,
    check_features_compatibility,
    load_checkpoint,
    read_contract,
)
from wsi_ai.runtime.device import ResolvedDevice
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


def _slide_bag(
    contract: CheckpointContract,
    selectors: Sequence[FeatureSelector],
    slide_id: str,
    pin: str | None,
    *,
    processed_dir: Path,
    dataset: LabeledDataset,
) -> tuple[BagRecord | None, str | None, str | None]:
    """``(bag, reason_code, detail)`` of one slide; exactly one of ``bag`` and ``reason_code`` is set."""
    if pin is None:
        return None, REASON_MISALIGNED_FEATURES, "no extraction pin for this slide"
    listed = list_feature_caches(processed_dir, slide_id)
    candidates = [[m for m in listed if selector.matches(m)] for selector in selectors]
    if not all(candidates):
        return None, REASON_MISSING_FEATURES, "an encoder part has no feature cache"
    if not all(any(m.get("identity", {}).get("extraction_id") == pin for m in part) for part in candidates):
        return None, REASON_MISALIGNED_FEATURES, "an encoder part is not of the pinned extraction"
    bags, missing, notes = resolve_bags(
        processed_dir, dataset, [slide_id], selectors, extraction_ids={slide_id: pin}
    )
    if missing:
        if any("failed validation" in note for note in notes):
            return None, REASON_MISSING_FEATURES, "a feature cache is incomplete or invalid"
        return None, REASON_MISALIGNED_FEATURES, "the parts do not come from one extraction and patch table"
    [bag] = bags
    problems = check_features_compatibility(contract, [part.feature_manifest for part in bag.parts])
    if problems:
        return None, REASON_MISALIGNED_FEATURES, f"the parts do not fit the model ({len(problems)} problem(s))"
    return bag, None, None


def resolve_member_bags(
    contract: CheckpointContract,
    slide_ids: Sequence[str],
    *,
    processed_dir: Path,
    dataset: LabeledDataset,
    extractions: Mapping[str, str],
) -> list[BagRecord]:
    """Resolve every slide's bag per the contract's encoders and the pinned extraction ids (manifests only).

    ``extractions`` maps ``slide_id`` to the pinned ``extraction_id``; a slide without a pin is refused. Raises
    :class:`BagResolutionError` ``missing_test_features`` (a part has no usable cache) or ``misaligned_features``
    (not the pinned extraction, parts of different extractions or patch tables, or a failed
    ``check_features_compatibility``); slides are never skipped.
    """
    ids = list(slide_ids)
    if len(set(ids)) != len(ids):
        raise ValueError("predict_member: duplicate slide ids.")
    known = dataset.by_slide_id()
    unknown = [sid for sid in ids if sid not in known]
    if unknown:
        raise ValueError(f"predict_member: {len(unknown)} slide id(s) are not in the dataset.")
    selectors = _selectors(contract)
    bags: list[BagRecord] = []
    problems: dict[str, list[str]] = {REASON_MISSING_FEATURES: [], REASON_MISALIGNED_FEATURES: []}
    details: dict[str, str] = {}
    for sid in ids:
        bag, reason, detail = _slide_bag(
            contract, selectors, sid, extractions.get(sid), processed_dir=processed_dir, dataset=dataset
        )
        if bag is not None:
            bags.append(bag)
        else:
            problems[str(reason)].append(sid)
            details.setdefault(str(reason), str(detail))
    for reason, other in ((REASON_MISSING_FEATURES, REASON_MISALIGNED_FEATURES),
                          (REASON_MISALIGNED_FEATURES, REASON_MISSING_FEATURES)):
        if problems[reason]:
            tail = f"; {len(problems[other])} more slide(s) have the other kind of problem." if problems[other] else "."
            raise BagResolutionError(
                reason, f"{len(problems[reason])} slide(s) cannot be scored ({details[reason]})" + tail,
                problems[reason],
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


def _coords_for_bag(bag: BagRecord) -> np.ndarray:
    """Grid cells for one resolved bag from part 0's cache (19-03, D2/D4).

    Same rows as the embeddings, full bag in manifest order, no resampling.
    Called only when the loaded model needs coords (``requires_coords``);
    v1 ABMIL/dual-path never reach here, so v1 inference never reads a stride.
    A missing stride or row mismatch raises loudly, never a silent fallback.
    """
    if bag.parts:
        part = bag.parts[0]
        entry = FeatureCacheEntry(part.feature_id, part.feature_dir, part.feature_manifest)
    else:  # legacy one-part record without parts
        entry = FeatureCacheEntry(bag.feature_id, bag.feature_dir, bag.feature_manifest)
    try:
        coords = coords_for_cache(entry)
    except CoordinateGridError:
        raise
    if coords.shape[0] != bag.patch_count:
        raise FeatureCacheError(
            f"Slide {bag.slide_id}: coords have {coords.shape[0]} rows, expected {bag.patch_count}."
        )
    return coords


def _checked_device(device: ResolvedDevice | str) -> ResolvedDevice:
    """An already-resolved CPU or CUDA device; this module never opens a GPU session and never resolves "auto".

    A caller that wants CUDA holds ``gpu_session`` (R-26) and passes the ResolvedDevice it obtained under the lease.
    """
    if isinstance(device, ResolvedDevice):
        if device.requested == "auto":
            raise ValueError("device was resolved from 'auto'; hand in an explicitly resolved cpu or cuda device.")
        if device.device != "cpu" and not device.is_cuda:
            raise ValueError(f"device {device.device!r} is not a cpu or cuda device.")
        return device
    if isinstance(device, str):
        if device == "cpu":
            return ResolvedDevice(requested="cpu", device="cpu", name="cpu", total_memory_bytes=None)
        raise ValueError(
            f"device {device!r} is refused: pass 'cpu' or a ResolvedDevice obtained under gpu_session; "
            "'auto' and bare 'cuda' are never resolved here."
        )
    raise ValueError("device must be 'cpu' or a ResolvedDevice.")


def torch_threads() -> int:
    """The intra-op thread count recorded with a held-out run (D-12)."""
    return int(torch.get_num_threads())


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
    resolved = _checked_device(device)
    contract = read_contract(checkpoint_dir)
    bags = resolve_member_bags(
        contract, slide_ids, processed_dir=processed_dir, dataset=dataset, extractions=extractions
    )
    _, model = load_checkpoint(checkpoint_dir, device=resolved.device, allow_synthetic=allow_synthetic)
    predictor = MILPredictor(contract, model, resolved, instance_chunk_size)
    needs_coords = bool(getattr(model, "requires_coords", False))
    channel = (contract.model_config or {}).get("fusion") == CHANNEL_ATTENTION_FUSION
    out: list[MemberPrediction] = []
    for bag in bags:
        embeddings = _load_bag(bag)
        coords = _coords_for_bag(bag) if needs_coords else None
        prediction = predictor.predict(embeddings, coords=coords, return_contributions=False, return_instance_stats=channel)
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
