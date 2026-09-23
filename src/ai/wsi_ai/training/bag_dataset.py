"""Slide-level MIL bags built from cached patch embeddings.

Feature caches are selected per slide by an explicit ``FeatureSelector``
(encoder identity, preprocessing, patch definition), so a training set never
mixes embeddings from different encoders or patch configurations.

Bag sampling policy:

* evaluation / inference: always the full bag, in manifest order;
* training: the full bag, or — if ``max_instances`` is set and a bag is larger
  — a random subset of ``max_instances`` patches drawn with a generator seeded
  from ``(seed, epoch, slide index)``. The subset is reproducible for a given
  seed and recorded in the experiment configuration.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
import torch
from torch.utils.data import Dataset

from wsi_ai.features.feature_store import (
    FEATURE_ALGORITHM,
    FEATURE_ALGORITHM_VERSION,
    FeatureCacheError,
    features_root,
    list_feature_caches,
    open_feature_cache,
)
from wsi_ai.models.checkpoint import PATCH_SIGNATURE_FIELDS, patch_signature
from wsi_ai.tasks.labels import LabeledDataset


@dataclass(frozen=True)
class FeatureSelector:
    encoder_id: str
    encoder_weights_sha256: str | None = None
    preprocessing_fingerprint: str | None = None
    patch_signature: dict[str, Any] | None = None
    feature_algorithm: str = FEATURE_ALGORITHM
    feature_algorithm_version: str = FEATURE_ALGORITHM_VERSION

    def matches(self, manifest: dict[str, Any]) -> bool:
        ident = manifest.get("identity", {})
        if ident.get("encoder_id") != self.encoder_id:
            return False
        if self.encoder_weights_sha256 and ident.get("encoder_weights_sha256") != self.encoder_weights_sha256:
            return False
        if self.preprocessing_fingerprint and ident.get("preprocessing_fingerprint") != self.preprocessing_fingerprint:
            return False
        if ident.get("feature_algorithm") != self.feature_algorithm:
            return False
        if ident.get("feature_algorithm_version") != self.feature_algorithm_version:
            return False
        if self.patch_signature is not None:
            actual = patch_signature(manifest.get("source_patch_manifest", {}).get("extraction_config", {}))
            wanted = {k: self.patch_signature.get(k) for k in PATCH_SIGNATURE_FIELDS}
            if actual != wanted:
                return False
        return True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class BagRecord:
    slide_id: str
    label_index: int
    feature_id: str
    feature_dir: Path
    patch_count: int
    embedding_dim: int
    feature_manifest: dict[str, Any]


def resolve_bags(
    processed_dir: Path,
    dataset: LabeledDataset,
    slide_ids: list[str],
    selector: FeatureSelector,
) -> tuple[list[BagRecord], list[str], list[str]]:
    """Find one compatible feature cache per slide.

    Returns ``(bags, missing_slide_ids, notes)``. When several compatible
    caches exist for a slide (e.g. different Phase 2 extractions), the newest
    is used and a note is recorded.
    """
    by_id = dataset.by_slide_id()
    bags: list[BagRecord] = []
    missing: list[str] = []
    notes: list[str] = []
    for sid in slide_ids:
        candidates = [m for m in list_feature_caches(processed_dir, sid) if selector.matches(m)]
        if not candidates:
            missing.append(sid)
            continue
        if len(candidates) > 1:
            notes.append(f"{sid}: {len(candidates)} compatible feature caches; using newest {candidates[0]['feature_id']}.")
        chosen = candidates[0]
        try:
            entry = open_feature_cache(features_root(processed_dir, sid) / chosen["feature_id"])
        except FeatureCacheError as exc:
            notes.append(f"{sid}: feature cache {chosen['feature_id']} failed validation ({exc}).")
            missing.append(sid)
            continue
        bags.append(
            BagRecord(
                slide_id=sid,
                label_index=by_id[sid].label_index,
                feature_id=entry.feature_id,
                feature_dir=entry.directory,
                patch_count=entry.patch_count,
                embedding_dim=entry.embedding_dim,
                feature_manifest=entry.manifest,
            )
        )
    dims = {b.embedding_dim for b in bags}
    if len(dims) > 1:
        raise FeatureCacheError(f"Selected feature caches have mixed embedding dims {sorted(dims)}.")
    return bags, missing, notes


class FeatureBagDataset(Dataset):
    """One item per slide: ``(embeddings [N, D], label, slide_id)``."""

    def __init__(
        self,
        bags: list[BagRecord],
        *,
        training: bool = False,
        max_instances: int | None = None,
        seed: int = 0,
    ) -> None:
        if any(b.patch_count == 0 for b in bags):
            raise ValueError("Empty bags cannot be used for training or evaluation.")
        self.bags = bags
        self.training = training
        self.max_instances = max_instances
        self.seed = seed
        self.epoch = 0

    def set_epoch(self, epoch: int) -> None:
        self.epoch = epoch

    def __len__(self) -> int:
        return len(self.bags)

    def labels(self) -> list[int]:
        return [b.label_index for b in self.bags]

    def __getitem__(self, i: int) -> tuple[torch.Tensor, int, str]:
        bag = self.bags[i]
        from wsi_ai.features.feature_store import FeatureCacheEntry

        emb = FeatureCacheEntry(bag.feature_id, bag.feature_dir, bag.feature_manifest).load_embeddings()
        if self.training and self.max_instances is not None and emb.shape[0] > self.max_instances:
            rng = np.random.default_rng([self.seed, self.epoch, i])
            keep = np.sort(rng.choice(emb.shape[0], size=self.max_instances, replace=False))
            emb = emb[keep]
        return torch.from_numpy(emb), bag.label_index, bag.slide_id
