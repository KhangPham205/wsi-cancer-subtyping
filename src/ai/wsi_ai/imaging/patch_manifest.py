"""Persistent Phase 2 patch manifests: HDF5 coordinates + JSON metadata.

This is the single reader/writer for the on-disk patch-manifest format used by
the backend (interactive extraction), experiment scripts (batch preparation),
and the Phase 3 feature extractor. The format is unchanged from Phase 2:

    <processed_dir>/<slide_id>/<extraction_id>/
        patches.h5            per-patch rows (patch_id, level-0 geometry, ...)
        patch_manifest.json   slide identity + extraction configuration

Row order in ``patches.h5`` is the deterministic grid order and is the
authoritative patch ordering for every downstream artifact (feature rows,
attention values).

Writes are published atomically: files are written into a temporary sibling
directory and renamed into place, so a crash never leaves a half-written
manifest that looks valid.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from wsi_ai.imaging.coordinate_transform import ROI
from wsi_ai.imaging.patch_extraction import (
    ALGORITHM_NAME as EXTRACTION_ALGORITHM_NAME,
)
from wsi_ai.imaging.patch_extraction import (
    ALGORITHM_VERSION as EXTRACTION_ALGORITHM_VERSION,
)
from wsi_ai.imaging.patch_extraction import (
    DEFAULT_MPP_TOLERANCE,
    BoundaryPolicy,
    ExtractionResolutionMode,
    PatchExtractionConfig,
    PatchRecord,
)

MANIFEST_FILENAME = "patch_manifest.json"
PATCHES_H5_FILENAME = "patches.h5"
COORDINATE_SYSTEM = "level0_wsi_pixels"
MANIFEST_FORMAT_VERSION = "1.1"
EXTRACTION_ID_PATTERN = re.compile(r"^ext_[0-9a-f]{16}$")


class PatchManifestError(ValueError):
    """The manifest is missing, incomplete, or internally inconsistent."""


# --------------------------------------------------------------------------- #
# Identity
# --------------------------------------------------------------------------- #
def compute_extraction_id(
    slide_id: str,
    config: PatchExtractionConfig,
    roi: ROI | None,
    tissue_mask_id: str | None,
    *,
    mpp_tolerance_applied: bool = False,
) -> str:
    """Deterministic extraction ID (same formula as the Phase 2 backend).

    ``mpp_tolerance_applied`` is True only when the MPP tolerance changed the
    footprint (``PatchGridResult.mpp_tolerance_applied``); the ID of every
    extraction that did not need the tolerance is unchanged.
    """
    key = config.cache_key(mpp_tolerance_applied=mpp_tolerance_applied)
    raw = f"{slide_id}|{key}|{roi}|{tissue_mask_id}"
    return "ext_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


# --------------------------------------------------------------------------- #
# Writing
# --------------------------------------------------------------------------- #
def write_patch_manifest(
    extraction_dir: Path,
    *,
    slide_id: str,
    slide_version: str,
    slide_width: int,
    slide_height: int,
    extraction_id: str,
    tissue_mask_id: str | None,
    config: PatchExtractionConfig,
    result,  # PatchGridResult (imported lazily to avoid a cycle)
) -> Path:
    """Write ``patches.h5`` + ``patch_manifest.json`` and publish atomically."""
    import h5py

    extraction_dir = Path(extraction_dir)
    extraction_dir.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = extraction_dir.parent / f".{extraction_dir.name}.tmp-{uuid.uuid4().hex[:8]}"
    tmp_dir.mkdir()
    try:
        n = len(result.patches)
        with h5py.File(str(tmp_dir / PATCHES_H5_FILENAME), "w") as f:
            f.create_dataset(
                "patch_id", data=np.array([p.patch_id for p in result.patches], dtype=object).reshape(n),
                dtype=h5py.string_dtype(),
            )
            f.create_dataset("x_level0", data=np.array([p.x_level0 for p in result.patches], dtype=np.int64).reshape(n))
            f.create_dataset("y_level0", data=np.array([p.y_level0 for p in result.patches], dtype=np.int64).reshape(n))
            f.create_dataset("width_level0", data=np.array([p.width_level0 for p in result.patches], dtype=np.int64).reshape(n))
            f.create_dataset("height_level0", data=np.array([p.height_level0 for p in result.patches], dtype=np.int64).reshape(n))
            f.create_dataset("output_width", data=np.array([p.output_width for p in result.patches], dtype=np.int32).reshape(n))
            f.create_dataset("output_height", data=np.array([p.output_height for p in result.patches], dtype=np.int32).reshape(n))
            f.create_dataset(
                "tissue_fraction",
                data=np.array([p.estimated_tissue_fraction for p in result.patches], dtype=np.float32).reshape(n),
            )
            f.create_dataset("accepted", data=np.array([p.accepted for p in result.patches], dtype=bool).reshape(n))

        manifest = {
            "slide_id": slide_id,
            "slide_version": slide_version,
            "extraction_id": extraction_id,
            "original_dimensions": {"width": int(slide_width), "height": int(slide_height)},
            "tissue_mask_id": tissue_mask_id,
            "extraction_config": _config_to_dict(
                config, mpp_tolerance_applied=bool(result.mpp_tolerance_applied)
            ),
            "resolution": _resolution_block(config, result),
            "footprint": {"width": result.footprint_w, "height": result.footprint_h},
            "stride": {"x": result.stride_x, "y": result.stride_y},
            "native_level": result.native_level,
            "native_level_downsample": result.native_level_downsample,
            "roi": {
                "x": result.roi.x, "y": result.roi.y,
                "width": result.roi.width, "height": result.roi.height,
            } if result.roi else None,
            "coordinate_system": COORDINATE_SYSTEM,
            "extraction_algorithm": EXTRACTION_ALGORITHM_NAME,
            "algorithm_version": EXTRACTION_ALGORITHM_VERSION,
            "manifest_format_version": MANIFEST_FORMAT_VERSION,
            "patch_count": n,
            "total_candidates": result.total_candidates,
            "accepted_count": result.accepted_count,
            "rejected_count": result.rejected_count,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "files": {"patches_h5": PATCHES_H5_FILENAME, "manifest": MANIFEST_FILENAME},
        }
        (tmp_dir / MANIFEST_FILENAME).write_text(json.dumps(manifest, indent=2))
        atomic_publish_dir(tmp_dir, extraction_dir)
    except BaseException:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise
    return extraction_dir


def atomic_publish_dir(tmp_dir: Path, final_dir: Path) -> None:
    """Move a fully written ``tmp_dir`` into ``final_dir`` (replacing it)."""
    if final_dir.exists():
        old = final_dir.parent / f".{final_dir.name}.old-{uuid.uuid4().hex[:8]}"
        os.replace(final_dir, old)
        os.replace(tmp_dir, final_dir)
        shutil.rmtree(old, ignore_errors=True)
    else:
        os.replace(tmp_dir, final_dir)


def _config_to_dict(
    config: PatchExtractionConfig, *, mpp_tolerance_applied: bool = False
) -> dict[str, Any]:
    """Identity-relevant extraction config (feeds the manifest fingerprint).

    The dict is byte-identical to the pre-tolerance form unless the tolerance
    changed the geometry; only then does it gain ``mpp_tolerance``.
    """
    out = {
        "output_width": config.output_width,
        "output_height": config.output_height,
        "resolution_mode": config.resolution_mode.value,
        "target_mpp_x": config.target_mpp_x,
        "target_mpp_y": config.target_mpp_y,
        "native_level": config.native_level,
        "stride_x": config.stride_x,
        "stride_y": config.stride_y,
        "min_tissue_fraction": config.min_tissue_fraction,
        "boundary_policy": config.boundary_policy.value,
        "max_patch_count": config.max_patch_count,
    }
    if mpp_tolerance_applied:
        out["mpp_tolerance"] = config.mpp_tolerance
    return out


def _relative_error(effective: float | None, target: float | None) -> float | None:
    if effective is None or target is None or target <= 0:
        return None
    return round((effective - target) / target, 6)


def _resolution_block(config: PatchExtractionConfig, result) -> dict[str, Any]:
    """Delivered-resolution record (D-10). Informational: not fingerprinted."""
    target_mode = config.resolution_mode == ExtractionResolutionMode.TARGET_MPP
    target_x = config.target_mpp_x if target_mode else None
    target_y = config.target_mpp_y if target_mode else None
    return {
        "resolution_mode": config.resolution_mode.value,
        "slide_mpp_x": result.slide_mpp_x,
        "slide_mpp_y": result.slide_mpp_y,
        "target_mpp_x": target_x,
        "target_mpp_y": target_y,
        "effective_mpp_x": result.effective_mpp_x,
        "effective_mpp_y": result.effective_mpp_y,
        "relative_mpp_error_x": _relative_error(result.effective_mpp_x, target_x),
        "relative_mpp_error_y": _relative_error(result.effective_mpp_y, target_y),
        "mpp_tolerance": result.mpp_tolerance if target_mode else None,
        "mpp_tolerance_applied": bool(result.mpp_tolerance_applied),
    }


# --------------------------------------------------------------------------- #
# Reading
# --------------------------------------------------------------------------- #
@dataclass
class PatchManifest:
    """A loaded, validated patch manifest (coordinates only, no pixels)."""

    directory: Path
    metadata: dict[str, Any]
    patch_ids: list[str]
    x_level0: np.ndarray
    y_level0: np.ndarray
    width_level0: np.ndarray
    height_level0: np.ndarray
    output_width: int
    output_height: int
    tissue_fraction: np.ndarray
    _fingerprint: str | None = field(default=None, repr=False)

    # -- identity -------------------------------------------------------------
    @property
    def slide_id(self) -> str:
        return self.metadata["slide_id"]

    @property
    def slide_version(self) -> str:
        return self.metadata["slide_version"]

    @property
    def extraction_id(self) -> str:
        return self.metadata["extraction_id"]

    @property
    def patch_count(self) -> int:
        return len(self.patch_ids)

    @property
    def native_level(self) -> int:
        return int(self.metadata["native_level"])

    @property
    def native_level_downsample(self) -> float:
        return float(self.metadata["native_level_downsample"])

    @property
    def extraction_config(self) -> dict[str, Any]:
        return dict(self.metadata["extraction_config"])

    @property
    def fingerprint(self) -> str:
        """Content hash of the patch geometry and extraction configuration.

        Two manifests with the same fingerprint describe exactly the same
        patches in the same order, so embeddings computed for one are valid
        for the other.
        """
        if self._fingerprint is None:
            h = hashlib.sha256()
            h.update(json.dumps(self.geometry_config(), sort_keys=True).encode("utf-8"))
            h.update("\n".join(self.patch_ids).encode("utf-8"))
            for arr in (self.x_level0, self.y_level0, self.width_level0, self.height_level0):
                h.update(np.ascontiguousarray(arr, dtype="<i8").tobytes())
            self._fingerprint = h.hexdigest()
        return self._fingerprint

    def geometry_config(self) -> dict[str, Any]:
        """The configuration fields that determine patch pixels and geometry."""
        return {
            "slide_id": self.slide_id,
            "extraction_config": self.extraction_config,
            "native_level": self.native_level,
            "native_level_downsample": self.native_level_downsample,
            "footprint": self.metadata.get("footprint"),
            "coordinate_system": self.metadata.get("coordinate_system"),
            "extraction_algorithm": self.metadata.get("extraction_algorithm"),
            "algorithm_version": self.metadata.get("algorithm_version"),
        }

    # -- patch access ---------------------------------------------------------
    def read_config(self) -> PatchExtractionConfig:
        """Extraction config for ``read_patch`` (reconstructed from metadata)."""
        cfg = self.extraction_config
        return PatchExtractionConfig(
            output_width=int(cfg["output_width"]),
            output_height=int(cfg["output_height"]),
            resolution_mode=ExtractionResolutionMode(cfg["resolution_mode"]),
            target_mpp_x=cfg.get("target_mpp_x"),
            target_mpp_y=cfg.get("target_mpp_y"),
            native_level=cfg.get("native_level"),
            stride_x=cfg.get("stride_x"),
            stride_y=cfg.get("stride_y"),
            min_tissue_fraction=float(cfg.get("min_tissue_fraction", 0.0)),
            boundary_policy=BoundaryPolicy(cfg.get("boundary_policy", "skip")),
            max_patch_count=int(cfg.get("max_patch_count", 100_000)),
            mpp_tolerance=float(cfg.get("mpp_tolerance", DEFAULT_MPP_TOLERANCE)),
        )

    def patch_record(self, index: int) -> PatchRecord:
        cfg = self.extraction_config
        target_mode = cfg.get("resolution_mode") == ExtractionResolutionMode.TARGET_MPP.value
        return PatchRecord(
            patch_id=self.patch_ids[index],
            x_level0=int(self.x_level0[index]),
            y_level0=int(self.y_level0[index]),
            width_level0=int(self.width_level0[index]),
            height_level0=int(self.height_level0[index]),
            output_width=self.output_width,
            output_height=self.output_height,
            native_level=self.native_level,
            native_level_downsample=self.native_level_downsample,
            estimated_tissue_fraction=float(self.tissue_fraction[index]),
            accepted=True,
            target_mpp_x=cfg.get("target_mpp_x") if target_mode else None,
            target_mpp_y=cfg.get("target_mpp_y") if target_mode else None,
        )

    def summary(self) -> dict[str, Any]:
        return manifest_summary(self.metadata)


_REQUIRED_KEYS = (
    "slide_id", "slide_version", "extraction_id", "extraction_config",
    "native_level", "native_level_downsample", "coordinate_system", "patch_count",
)
_REQUIRED_DATASETS = (
    "patch_id", "x_level0", "y_level0", "width_level0", "height_level0",
    "output_width", "output_height", "tissue_fraction",
)


def load_patch_manifest(extraction_dir: Path) -> PatchManifest:
    """Load and validate a persisted patch manifest directory."""
    import h5py

    extraction_dir = Path(extraction_dir)
    manifest_path = extraction_dir / MANIFEST_FILENAME
    h5_path = extraction_dir / PATCHES_H5_FILENAME
    if not manifest_path.is_file() or not h5_path.is_file():
        raise PatchManifestError(
            f"Patch manifest '{extraction_dir.name}' is missing {MANIFEST_FILENAME} or {PATCHES_H5_FILENAME}."
        )
    try:
        metadata = json.loads(manifest_path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise PatchManifestError(f"Patch manifest '{extraction_dir.name}' is unreadable.") from exc

    missing = [k for k in _REQUIRED_KEYS if k not in metadata]
    if missing:
        raise PatchManifestError(f"Patch manifest is missing keys: {missing}.")
    if metadata["coordinate_system"] != COORDINATE_SYSTEM:
        raise PatchManifestError(
            f"Unsupported coordinate system '{metadata['coordinate_system']}' (expected {COORDINATE_SYSTEM})."
        )
    if float(metadata["native_level_downsample"]) <= 0:
        raise PatchManifestError("native_level_downsample must be positive.")

    with h5py.File(str(h5_path), "r") as f:
        absent = [d for d in _REQUIRED_DATASETS if d not in f]
        if absent:
            raise PatchManifestError(f"patches.h5 is missing datasets: {absent}.")
        patch_ids = [p.decode("utf-8") if isinstance(p, bytes) else str(p) for p in f["patch_id"][()]]
        x = np.asarray(f["x_level0"][()], dtype=np.int64)
        y = np.asarray(f["y_level0"][()], dtype=np.int64)
        w = np.asarray(f["width_level0"][()], dtype=np.int64)
        h = np.asarray(f["height_level0"][()], dtype=np.int64)
        ow = np.asarray(f["output_width"][()], dtype=np.int64)
        oh = np.asarray(f["output_height"][()], dtype=np.int64)
        tf = np.asarray(f["tissue_fraction"][()], dtype=np.float32)

    n = len(patch_ids)
    if any(len(a) != n for a in (x, y, w, h, ow, oh, tf)):
        raise PatchManifestError("patches.h5 datasets have inconsistent lengths.")
    if n != int(metadata["patch_count"]):
        raise PatchManifestError(
            f"patches.h5 has {n} rows but the manifest declares {metadata['patch_count']}."
        )
    if len(set(patch_ids)) != n:
        raise PatchManifestError("patch_id values are not unique.")

    cfg = metadata["extraction_config"]
    out_w, out_h = int(cfg["output_width"]), int(cfg["output_height"])
    if n and (np.any(ow != out_w) or np.any(oh != out_h)):
        raise PatchManifestError("Patch output sizes are not uniform with the extraction config.")

    return PatchManifest(
        directory=extraction_dir,
        metadata=metadata,
        patch_ids=patch_ids,
        x_level0=x,
        y_level0=y,
        width_level0=w,
        height_level0=h,
        output_width=out_w,
        output_height=out_h,
        tissue_fraction=tf,
    )


def manifest_summary(metadata: dict[str, Any]) -> dict[str, Any]:
    """JSON-safe summary of a manifest (no filesystem paths)."""
    return {
        "extraction_id": metadata.get("extraction_id"),
        "slide_id": metadata.get("slide_id"),
        "slide_version": metadata.get("slide_version"),
        "patch_count": metadata.get("patch_count"),
        "tissue_mask_id": metadata.get("tissue_mask_id"),
        "extraction_config": metadata.get("extraction_config"),
        "footprint": metadata.get("footprint"),
        "native_level": metadata.get("native_level"),
        "native_level_downsample": metadata.get("native_level_downsample"),
        "roi": metadata.get("roi"),
        "resolution": metadata.get("resolution"),
        "created_at": metadata.get("created_at"),
    }


def list_patch_manifests(processed_dir: Path, slide_id: str) -> list[dict[str, Any]]:
    """Read the JSON metadata of every persisted manifest for a slide.

    Returns raw metadata dicts sorted by ``created_at`` (newest first). Only
    directories named like an extraction ID are considered; temporary or
    unrelated directories are ignored.
    """
    slide_dir = Path(processed_dir) / slide_id
    if not slide_dir.is_dir():
        return []
    found: list[dict[str, Any]] = []
    for child in slide_dir.iterdir():
        if not child.is_dir() or not EXTRACTION_ID_PATTERN.match(child.name):
            continue
        manifest_path = child / MANIFEST_FILENAME
        if not manifest_path.is_file() or not (child / PATCHES_H5_FILENAME).is_file():
            continue
        try:
            meta = json.loads(manifest_path.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if meta.get("slide_id") != slide_id or meta.get("extraction_id") != child.name:
            continue
        found.append(meta)
    found.sort(key=lambda m: m.get("created_at", ""), reverse=True)
    return found
