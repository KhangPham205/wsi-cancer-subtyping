"""Report image assets rendered in the worker (Phase 15, D-51).

Worker-only: Pillow, OpenSlide, numpy and the Phase 10 heatmap enter here,
inside the function — never at module import, never in the API process. The
caller owns the OpenSlide handle discipline (one handle per worker, ADR-13):
this module opens its own handle and closes it before returning.

Every image leaves as a ``data:image/jpeg;base64,…`` URL, so the template
never touches the filesystem or the network (D-50).
"""

from __future__ import annotations

import base64
import io
import logging
import time
from pathlib import Path
from typing import Any

from wsi_ai.reporting.renderer import ReportAssets
from wsi_ai.reporting.snapshot import ReportSnapshot
from wsi_ai.workers.errors import ReportRenderFailedError

__all__ = ["render_report_assets", "JPEG_QUALITY", "TOP_TILE_PX"]

logger = logging.getLogger(__name__)

#: JPEG quality of every report image (D-51).
JPEG_QUALITY = 85

#: Long edge of the overview images and edge of top-k tiles (D-51).
TOP_TILE_PX = 256


def _data_url_jpeg(image: Any) -> str:
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=JPEG_QUALITY)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def render_report_assets(
    snapshot: ReportSnapshot,
    *,
    slide_path: str | Path,
    extraction_dir: str | Path,
    processed_dir: str | Path,
    overview_max_px: int = 1600,
    top_k: int = 8,
    watermark: str | None = None,
) -> ReportAssets:
    """Render the overview pair plus top-k tiles as data URLs (D-51).

    Raises :class:`ReportRenderFailedError` when the slide, manifest or
    attention cannot be read — a report with silently missing figures would
    be dishonest.
    """
    started = time.monotonic()
    import numpy as np
    import openslide

    from wsi_ai.imaging.patch_extraction import PatchExtractionConfig, read_patch
    from wsi_ai.imaging.patch_manifest import load_patch_manifest
    from wsi_ai.visualization.heatmap import (
        check_alignment,
        compose_overview,
        grid_from_manifest,
        load_inference_attention,
        render_rgba,
    )

    slide_id = snapshot.slide.slide_id
    inference_id = snapshot.inference.inference_id
    try:
        osr = openslide.OpenSlide(str(slide_path))
    except Exception as exc:
        raise ReportRenderFailedError("report slide is unreadable.") from exc
    try:
        level0_w, level0_h = osr.dimensions
        scale = min(1.0, float(overview_max_px) / max(int(level0_w), int(level0_h)))
        thumb_size = (max(1, round(level0_w * scale)), max(1, round(level0_h * scale)))
        thumbnail = osr.get_thumbnail(thumb_size).convert("RGB")
        try:
            manifest = load_patch_manifest(Path(extraction_dir))
            attention = load_inference_attention(Path(processed_dir), slide_id, inference_id)
            check_alignment(attention, manifest)
            grid = grid_from_manifest(manifest)
            cells = np.arange(len(manifest.patch_ids), dtype=np.int64)
            rgba = render_rgba(grid, cells, np.asarray(attention.attention), None, "viridis")
            composite = compose_overview(
                thumbnail,
                (int(level0_w), int(level0_h)),
                grid,
                rgba,
                alpha=0.5,
                watermark=watermark if snapshot.synthetic else None,
            )
            overview_original = _data_url_jpeg(thumbnail)
            overview_heatmap = _data_url_jpeg(composite)
            config = PatchExtractionConfig(output_width=TOP_TILE_PX, output_height=TOP_TILE_PX)
            tiles: list[str] = []
            for patch in snapshot.top_patches[:top_k]:
                record = manifest.patch_record(patch.patch_index)
                tiles.append(_data_url_jpeg(read_patch(osr, record, config)))
        except Exception as exc:
            raise ReportRenderFailedError(
                f"report assets failed: {type(exc).__name__}."
            ) from exc
    finally:
        osr.close()
    return ReportAssets(
        overview_original=overview_original,
        overview_heatmap=overview_heatmap,
        top_patches=tuple(tiles),
        image_ms=int((time.monotonic() - started) * 1000),
    )
