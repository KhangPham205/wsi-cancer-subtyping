"""Slide-level MIL bags built from cached patch embeddings.

Feature caches are selected per slide by an explicit ``FeatureSelector``
(encoder identity, preprocessing, patch definition), so a training set never
mixes embeddings from different encoders or patch configurations.

A bag may combine several encoder caches of the SAME extraction (multi-part
bags): the parts are row-aligned, kept in selector (= checkpoint contract)
order and concatenated along the feature axis. Parts of different extractions
are never combined.

Bag sampling policy:

* evaluation / inference: always the full bag, in manifest order;
* training: the full bag, or — if ``max_instances`` is set and a bag is larger
  — a random subset of ``max_instances`` patches drawn with a generator seeded
  from ``(seed, epoch, slide index)``. The subset is reproducible for a given
  seed and recorded in the experiment configuration. One keep set is shared by
  all parts of a bag.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
import torch
from torch.utils.data import Dataset

from wsi_ai.features.feature_store import (
    FEATURE_ALGORITHM,
    FEATURE_ALGORITHM_VERSION,
    FeatureCacheEntry,
    FeatureCacheError,
    features_root,
    list_feature_caches,
    open_feature_cache,
)
from wsi_ai.inference.results import bag_feature_key
from wsi_ai.models.checkpoint import PATCH_SIGNATURE_FIELDS, cross_part_problems, patch_signature
from wsi_ai.models.coords import coords_for_cache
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
class BagPart:
    """One encoder's feature cache inside a bag (one column block of the concatenated tensor)."""

    feature_id: str
    feature_dir: Path
    encoder_id: str
    embedding_dim: int
    feature_manifest: dict[str, Any]


@dataclass(frozen=True)
class BagRecord:
    """A slide bag. ``parts`` follows selector (= contract) order; ``()`` is a legacy one-part record.

    Legacy fields stay populated: ``feature_id`` is the part id (``bag_feature_key`` of the part ids for
    several parts), ``embedding_dim`` the sum of the part dims, ``feature_manifest``/``feature_dir`` those
    of part 0.
    """

    slide_id: str
    label_index: int
    feature_id: str
    feature_dir: Path
    patch_count: int
    embedding_dim: int
    feature_manifest: dict[str, Any]
    parts: tuple[BagPart, ...] = ()
    extraction_id: str | None = None


def _part_from_entry(entry: FeatureCacheEntry) -> BagPart:
    return BagPart(
        feature_id=entry.feature_id,
        feature_dir=entry.directory,
        encoder_id=str(entry.manifest.get("identity", {}).get("encoder_id")),
        embedding_dim=entry.embedding_dim,
        feature_manifest=entry.manifest,
    )


def _pick_group(per_selector: list[list[dict[str, Any]]]) -> tuple[list[dict[str, Any]], list[str]] | None:
    """Newest extraction group with a match for every selector.

    Groups are keyed by ``(extraction_id, manifest_fingerprint)``; parts are never taken from different
    groups (R-07). Candidates are newest-first, so ``slots[k][0]`` is selector k's newest match in a group.
    Returns ``(manifests in selector order, ambiguity descriptions)`` or ``None``.
    """
    groups: dict[tuple[Any, Any], list[list[dict[str, Any]]]] = {}
    for k, candidates in enumerate(per_selector):
        for m in candidates:
            ident = m.get("identity", {})
            key = (ident.get("extraction_id"), ident.get("manifest_fingerprint"))
            groups.setdefault(key, [[] for _ in per_selector])[k].append(m)
    complete = {key: slots for key, slots in groups.items() if all(slots)}
    if not complete:
        return None

    def rank(item: tuple[tuple[Any, Any], list[list[dict[str, Any]]]]) -> tuple[str, str]:
        (extraction_id, _), slots = item
        return (max(str(s[0].get("created_at", "")) for s in slots), str(extraction_id))

    _, slots = max(complete.items(), key=rank)
    ambiguous = [f"part {k}: {len(s)} matches" for k, s in enumerate(slots) if len(s) > 1]
    return [s[0] for s in slots], ambiguous


def resolve_bags(
    processed_dir: Path,
    dataset: LabeledDataset,
    slide_ids: list[str],
    selectors: FeatureSelector | Sequence[FeatureSelector],
    *,
    extraction_ids: Mapping[str, str] | None = None,
) -> tuple[list[BagRecord], list[str], list[str]]:
    """Find compatible feature caches (one per selector) for each slide.

    Returns ``(bags, missing_slide_ids, notes)``. With one selector the newest compatible cache is used
    and a note is recorded when several exist (Phase 3 behaviour). With several selectors all caches must
    come from ONE extraction (same ``extraction_id`` and ``manifest_fingerprint``): the newest such group
    with a match for every selector wins and ``BagRecord.parts`` follows selector order. A slide with no
    such group, or whose parts fail the cross-part checks, is reported missing with a note.
    ``extraction_ids`` pins a slide to one extraction (candidates of other extractions are ignored).
    """
    selector_list = [selectors] if isinstance(selectors, FeatureSelector) else list(selectors)
    if not selector_list:
        raise ValueError("resolve_bags needs at least one FeatureSelector.")
    by_id = dataset.by_slide_id()
    bags: list[BagRecord] = []
    missing: list[str] = []
    notes: list[str] = []
    for sid in slide_ids:
        if sid not in by_id:
            raise ValueError(f"resolve_bags: slide id {sid!r} is not in the dataset.")
        listed = list_feature_caches(processed_dir, sid)
        if extraction_ids is not None and sid in extraction_ids:
            pin = extraction_ids[sid]
            listed = [m for m in listed if m.get("identity", {}).get("extraction_id") == pin]
        per_selector = [[m for m in listed if sel.matches(m)] for sel in selector_list]
        if len(selector_list) == 1:
            candidates = per_selector[0]
            if not candidates:
                missing.append(sid)
                continue
            if len(candidates) > 1:
                notes.append(
                    f"{sid}: {len(candidates)} compatible feature caches; using newest {candidates[0]['feature_id']}."
                )
            chosen = [candidates[0]]
        else:
            if not all(per_selector):
                missing.append(sid)
                continue
            picked = _pick_group(per_selector)
            if picked is None:
                notes.append(
                    f"{sid}: no single extraction has a compatible feature cache for every encoder part; "
                    "parts from different extractions are never combined."
                )
                missing.append(sid)
                continue
            chosen, ambiguous = picked
            if ambiguous:
                notes.append(
                    f"{sid}: several compatible caches in the chosen extraction ({'; '.join(ambiguous)}); "
                    "using newest."
                )
            problems = cross_part_problems(chosen)
            if problems:
                notes.append(f"{sid}: feature parts cannot be combined ({'; '.join(problems)}).")
                missing.append(sid)
                continue
        try:
            entries = [open_feature_cache(features_root(processed_dir, sid) / m["feature_id"]) for m in chosen]
        except (FeatureCacheError, OSError, KeyError, TypeError, ValueError) as exc:
            notes.append(f"{sid}: feature cache failed validation ({exc}).")
            missing.append(sid)
            continue
        first = entries[0]
        bags.append(
            BagRecord(
                slide_id=sid,
                label_index=by_id[sid].label_index,
                feature_id=first.feature_id if len(entries) == 1 else bag_feature_key([e.feature_id for e in entries]),
                feature_dir=first.directory,
                patch_count=first.patch_count,
                embedding_dim=sum(e.embedding_dim for e in entries),
                feature_manifest=first.manifest,
                parts=tuple(_part_from_entry(e) for e in entries),
                extraction_id=first.manifest.get("identity", {}).get("extraction_id"),
            )
        )
    dims = {b.embedding_dim for b in bags}
    if len(dims) > 1:
        raise FeatureCacheError(f"Selected feature caches have mixed embedding dims {sorted(dims)}.")
    return bags, missing, notes


class FeatureBagDataset(Dataset):
    """One item per slide: ``(embeddings [N, D], coords [N, 2] | None, label, slide_id)``.

    Coords are integer ``(row, col)`` grid cells from
    :func:`wsi_ai.models.coords.coords_for_cache` on part 0's cache (parts are row-aligned by
    contract), computed only when constructed with ``with_coords=True``. By default
    (v1 ABMIL / dual-path, which ignore coords) coords is ``None`` and no stride is read.
    The ``max_instances`` subsample applies the same keep indices to embeddings and
    coords when coords are present.
    """

    def __init__(
        self,
        bags: list[BagRecord],
        *,
        training: bool = False,
        max_instances: int | None = None,
        seed: int = 0,
        with_coords: bool = False,
    ) -> None:
        if any(b.patch_count == 0 for b in bags):
            raise ValueError("Empty bags cannot be used for training or evaluation.")
        self.bags = bags
        self.training = training
        self.max_instances = max_instances
        self.seed = seed
        self.with_coords = with_coords
        self.epoch = 0

    def set_epoch(self, epoch: int) -> None:
        self.epoch = epoch

    def __len__(self) -> int:
        return len(self.bags)

    def labels(self) -> list[int]:
        return [b.label_index for b in self.bags]

    def __getitem__(self, i: int) -> tuple[torch.Tensor, torch.Tensor | None, int, str]:
        bag = self.bags[i]
        sources = [FeatureCacheEntry(p.feature_id, p.feature_dir, p.feature_manifest) for p in bag.parts] or [
            FeatureCacheEntry(bag.feature_id, bag.feature_dir, bag.feature_manifest)
        ]
        arrays = []
        for k, source in enumerate(sources):
            part = source.load_embeddings()
            if part.shape[0] != bag.patch_count:
                raise FeatureCacheError(
                    f"Slide {bag.slide_id}: feature part {k} ({source.feature_id}) has {part.shape[0]} rows, "
                    f"expected {bag.patch_count}."
                )
            arrays.append(part)
        emb = arrays[0] if len(arrays) == 1 else np.concatenate(arrays, axis=1)
        coords: torch.Tensor | None = None
        coords_np: np.ndarray | None = None
        if self.with_coords:
            coords_np = np.ascontiguousarray(coords_for_cache(sources[0]), dtype=np.int64)
            if coords_np.shape[0] != bag.patch_count:
                raise FeatureCacheError(
                    f"Slide {bag.slide_id}: coords have {coords_np.shape[0]} rows, "
                    f"expected {bag.patch_count}."
                )
        if self.training and self.max_instances is not None and emb.shape[0] > self.max_instances:
            rng = np.random.default_rng([self.seed, self.epoch, i])
            keep = np.sort(rng.choice(emb.shape[0], size=self.max_instances, replace=False))
            emb = emb[keep]
            if coords_np is not None:
                coords_np = coords_np[keep]
        if coords_np is not None:
            coords = torch.from_numpy(coords_np)
        return torch.from_numpy(emb), coords, bag.label_index, bag.slide_id
