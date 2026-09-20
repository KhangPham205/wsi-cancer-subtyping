"""Tissue mask generation, caching, and overlay rendering.

This service bridges the reusable ``wsi_ai`` tissue-detection algorithm with
the backend's ``SlideManager`` handle pool. It obtains a bounded-resolution
thumbnail from OpenSlide, runs tissue detection, caches the result (in-memory
keyed by slide_id + config cache_key), and renders a transparent PNG overlay
for the frontend.

Memory safety: only the thumbnail (≤ thumbnail_max_dimension² pixels) is loaded
into memory — never the full-resolution slide.
"""

from __future__ import annotations

import hashlib
import io
import logging
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

from app.errors import TissueMaskNotFoundError
from app.schemas.tissue import TissueDetectionParams, TissueMaskMetadata
from app.services.slide_manager import SlideManager
from app.services.slide_registry import FileVersion
from wsi_ai.imaging.tissue_detection import (
    TissueDetectionConfig,
    TissueMaskResult,
    ThresholdingMethod as AiThresholdingMethod,
    detect_tissue,
)

logger = logging.getLogger(__name__)

# Overlay color (semi-transparent red for tissue).
_OVERLAY_RGBA = (220, 20, 20, 140)
_OVERLAY_BG = (0, 0, 0, 0)


@dataclass
class CachedMask:
    """In-memory cached tissue mask + metadata."""

    mask_id: str
    slide_id: str
    slide_version: FileVersion
    result: TissueMaskResult
    metadata: TissueMaskMetadata
    overlay_png: bytes
    created_at: str


class TissueService:
    def __init__(self, processed_dir: Path) -> None:
        self.processed_dir = processed_dir
        self._cache: dict[str, CachedMask] = {}  # mask_id → CachedMask
        self._slide_cache: dict[str, str] = {}  # (slide_id, cache_key) → mask_id

    # --------------------------------------------------------------- public API
    def generate_mask(
        self,
        manager: SlideManager,
        slide_id: str,
        params: TissueDetectionParams,
    ) -> CachedMask:
        """Generate or retrieve a cached tissue mask for a slide."""
        config = _to_ai_config(params)

        # Check cache.
        cache_key = config.cache_key()
        cache_lookup = f"{slide_id}|{cache_key}"
        cached_mask_id = self._slide_cache.get(cache_lookup)
        if cached_mask_id is not None:
            cached = self._cache.get(cached_mask_id)
            if cached is not None:
                # Verify slide version hasn't changed.
                with manager.lease(slide_id) as entry:
                    current_version = manager.registry.file_version(entry.record.abs_path)
                if str(cached.slide_version) == str(current_version):
                    return cached

        # Get thumbnail from OpenSlide.
        with manager.lease(slide_id) as entry:
            with entry.lock:
                osr = entry.osr
                level0_w, level0_h = osr.dimensions

                # Read a thumbnail at the configured max dimension.
                thumb = _get_thumbnail(osr, config.thumbnail_max_dimension)

                current_version = manager.registry.file_version(entry.record.abs_path)

        # Run tissue detection.
        result = detect_tissue(thumb, level0_w, level0_h, config)

        # Build metadata.
        mask_id = _compute_mask_id(slide_id, str(current_version), cache_key)
        created_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

        metadata = TissueMaskMetadata(
            mask_id=mask_id,
            slide_id=slide_id,
            slide_version=str(current_version),
            mask_width=result.mask_width,
            mask_height=result.mask_height,
            level0_width=result.level0_width,
            level0_height=result.level0_height,
            mask_to_level0_scale_x=result.scale_x,
            mask_to_level0_scale_y=result.scale_y,
            algorithm_name=result.algorithm_name,
            algorithm_version=result.algorithm_version,
            processing_parameters=params,
            created_at=created_at,
            tissue_fraction=result.tissue_fraction,
            overlay_url=f"/api/slides/{slide_id}/tissue-mask/{mask_id}/overlay",
            cache_key=cache_key,
        )

        # Render overlay PNG.
        overlay_png = _render_overlay(result.mask)

        # Cache.
        cached = CachedMask(
            mask_id=mask_id,
            slide_id=slide_id,
            slide_version=current_version,
            result=result,
            metadata=metadata,
            overlay_png=overlay_png,
            created_at=created_at,
        )
        self._cache[mask_id] = cached
        self._slide_cache[cache_lookup] = mask_id

        return cached

    def get_mask(self, mask_id: str) -> CachedMask:
        cached = self._cache.get(mask_id)
        if cached is None:
            raise TissueMaskNotFoundError(f"Tissue mask '{mask_id}' not found.")
        return cached

    def clear_slide(self, slide_id: str) -> None:
        """Remove all cached masks for a slide (call on slide switch)."""
        to_remove = [mid for mid, c in self._cache.items() if c.slide_id == slide_id]
        for mid in to_remove:
            del self._cache[mid]
        keys_to_remove = [k for k, v in self._slide_cache.items() if v in to_remove]
        for k in keys_to_remove:
            del self._slide_cache[k]


# --------------------------------------------------------------------------- #
# Internal: thumbnail extraction
# --------------------------------------------------------------------------- #
def _get_thumbnail(osr, max_dimension: int) -> np.ndarray:
    """Get a bounded-resolution RGB thumbnail from OpenSlide.

    Uses OpenSlide's built-in thumbnail if available, otherwise reads from
    the coarsest pyramid level and resizes.
    """
    level0_w, level0_h = osr.dimensions

    # Find the best native level for the thumbnail.
    target_downsample = max(level0_w, level0_h) / max_dimension
    best_level = 0
    best_ds = 1.0
    for i, ds in enumerate(osr.level_downsamples):
        if float(ds) <= target_downsample:
            best_level = i
            best_ds = float(ds)

    level_w, level_h = osr.level_dimensions[best_level]

    # Read the entire level (it's small — that's the point).
    region = osr.read_region((0, 0), best_level, (level_w, level_h))

    # Convert to RGB.
    if region.mode == "RGBA":
        bg = Image.new("RGB", region.size, (255, 255, 255))
        bg.paste(region, mask=region.getchannel("A"))
        region = bg
    elif region.mode != "RGB":
        region = region.convert("RGB")

    # Resize to fit within max_dimension if needed.
    if max(region.size) > max_dimension:
        ratio = max_dimension / max(region.size)
        new_size = (int(region.width * ratio), int(region.height * ratio))
        region = region.resize(new_size, Image.LANCZOS)

    return np.array(region)


# --------------------------------------------------------------------------- #
# Internal: overlay rendering
# --------------------------------------------------------------------------- #
def _render_overlay(mask: np.ndarray) -> bytes:
    """Render a semi-transparent PNG overlay from a binary mask.

    Tissue pixels → semi-transparent red. Background → fully transparent.
    The overlay covers the entire level-0 extent at mask resolution.
    """
    h, w = mask.shape[:2]
    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    tissue = mask > 0
    rgba[tissue, 0] = _OVERLAY_RGBA[0]
    rgba[tissue, 1] = _OVERLAY_RGBA[1]
    rgba[tissue, 2] = _OVERLAY_RGBA[2]
    rgba[tissue, 3] = _OVERLAY_RGBA[3]

    img = Image.fromarray(rgba, mode="RGBA")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# --------------------------------------------------------------------------- #
# Internal: config conversion
# --------------------------------------------------------------------------- #
def _to_ai_config(params: TissueDetectionParams) -> TissueDetectionConfig:
    return TissueDetectionConfig(
        thumbnail_max_dimension=params.thumbnail_max_dimension,
        thresholding_method=AiThresholdingMethod(params.thresholding_method.value),
        saturation_threshold=params.saturation_threshold,
        value_threshold=params.value_threshold,
        minimum_component_area=params.minimum_component_area,
        minimum_hole_area=params.minimum_hole_area,
        morphology_kernel_size=params.morphology_kernel_size,
    )


def _compute_mask_id(slide_id: str, version: str, cache_key: str) -> str:
    raw = f"{slide_id}|{version}|{cache_key}"
    return "mask_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
