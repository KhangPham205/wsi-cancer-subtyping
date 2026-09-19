"""Deep Zoom tile generation and JPEG encoding.

This service is stateless with respect to slides: it builds a
``DeepZoomGenerator`` for an opened ``OpenSlide`` and encodes individual tiles
on demand. It never holds a full-resolution image of the slide.

Coordinate systems
------------------
* ``level`` is a **Deep Zoom level** (0 = smallest overview, ``level_count-1``
  = full resolution). This is distinct from OpenSlide's native pyramid levels.
* ``(column, row)`` are tile coordinates at that Deep Zoom level.
* Native level-0 WSI pixels are the canonical image coordinate system used by
  the API and the frontend readout (origin top-left, y down).
"""

from __future__ import annotations

import io
import logging
from collections import OrderedDict

from PIL import Image
from openslide import OpenSlide
from openslide.deepzoom import DeepZoomGenerator

from app.errors import TileOutOfBoundsError

logger = logging.getLogger(__name__)


class TileService:
    def __init__(
        self,
        tile_size: int = 254,
        overlap: int = 1,
        limit_bounds: bool = False,
        jpeg_quality: int = 85,
    ) -> None:
        self.tile_size = tile_size
        self.overlap = overlap
        self.limit_bounds = limit_bounds
        self.jpeg_quality = jpeg_quality
        # Bounded cache of ICC->sRGB transforms keyed by profile hash.
        self._icc_cache: OrderedDict[int, object] = OrderedDict()

    # --------------------------------------------------------------- DZ build
    def build_dzg(self, osr: OpenSlide) -> DeepZoomGenerator:
        return DeepZoomGenerator(
            osr,
            tile_size=self.tile_size,
            overlap=self.overlap,
            limit_bounds=self.limit_bounds,
        )

    def dzi_xml(self, dzg: DeepZoomGenerator) -> str:
        return dzg.get_dzi("jpeg")

    # --------------------------------------------------------------- tile gen
    def tile_bytes(self, dzg: DeepZoomGenerator, level: int, column: int, row: int) -> bytes:
        self._validate(dzg, level, column, row)
        img = dzg.get_tile(level, (column, row))
        rgb = self._to_srgb(img)
        buf = io.BytesIO()
        rgb.save(buf, format="JPEG", quality=self.jpeg_quality, optimize=False)
        return buf.getvalue()

    def tile_bounds(self, dzg: DeepZoomGenerator, level: int) -> tuple[int, int]:
        """Return (columns, rows) at a Deep Zoom level."""
        return dzg.level_tiles[level]

    # --------------------------------------------------------------- validation
    def _validate(self, dzg: DeepZoomGenerator, level: int, column: int, row: int) -> None:
        if level < 0 or level >= dzg.level_count:
            raise TileOutOfBoundsError(
                f"Deep Zoom level {level} is out of range [0, {dzg.level_count})."
            )
        cols, rows = dzg.level_tiles[level]
        if column < 0 or column >= cols or row < 0 or row >= rows:
            raise TileOutOfBoundsError(
                f"Tile ({column}, {row}) is out of range at level {level} "
                f"(grid is {cols} x {rows})."
            )

    # --------------------------------------------------------------- color
    def _to_srgb(self, img: Image.Image) -> Image.Image:
        """Best-effort conversion to a JPEG-safe sRGB image.

        Strategy (documented):
        1. If an ICC profile is embedded, convert to sRGB via ImageCms using a
           cached transform. Any failure falls back to step 2.
        2. Convert to ``RGB``: RGBA/LA are composited onto a white background
           (the conventional WSI background); palettes are flattened.

        Diagnostic color accuracy is not claimed.
        """
        icc = img.info.get("icc_profile")
        if icc:
            try:
                return self._apply_icc(img, icc)
            except Exception:
                logger.debug("ICC->sRGB transform failed; using RGB fallback.", exc_info=True)
        return self._fallback_rgb(img)

    def _apply_icc(self, img: Image.Image, icc_bytes: bytes) -> Image.Image:
        from PIL import ImageCms

        key = hash(icc_bytes)
        transform = self._icc_cache.get(key)
        if transform is None:
            src = ImageCms.ImageCmsProfile(io.BytesIO(icc_bytes))
            dst = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
            transform = ImageCms.buildTransform(src, dst, "RGB", "RGB")
            self._icc_cache[key] = transform
            if len(self._icc_cache) > 8:
                self._icc_cache.pop(next(iter(self._icc_cache)))
        base = img if img.mode == "RGB" else img.convert("RGB")
        return ImageCms.applyTransform(base, transform, inPlace=False)

    def _fallback_rgb(self, img: Image.Image) -> Image.Image:
        mode = img.mode
        if mode == "RGB":
            return img
        if mode == "RGBA":
            bg = Image.new("RGB", img.size, (255, 255, 255))
            bg.paste(img, mask=img.getchannel("A"))
            return bg
        if mode == "LA":
            bg = Image.new("L", img.size, 255)
            bg.paste(img, mask=img.getchannel("A"))
            return bg.convert("RGB")
        if mode == "P":
            if "transparency" in img.info:
                return self._fallback_rgb(img.convert("RGBA"))
            return img.convert("RGB")
        return img.convert("RGB")
