"""Resolution-aware patch extraction from whole-slide images.

Two extraction modes
--------------------
TARGET_MPP:
    Extract patches at a requested physical resolution (microns/pixel).
    Requires valid MPP metadata from the slide. The level-0 footprint is:
        level0_footprint_w = output_w * target_mpp_x / slide_mpp_x
        level0_footprint_h = output_h * target_mpp_y / slide_mpp_y

NATIVE_LEVEL:
    Extract at a selected native pyramid level. Uses the actual downsample
    factor for that level. Physical resolution is reported as unknown if MPP
    is unavailable.

Key rules
---------
- Never assume 40× or equate pyramid level with magnification.
- Reject requests for finer-than-native resolution (no upsampling) by default,
  except for a small, explicit ``mpp_tolerance`` (HYG-02): a slide whose MPP is
  at most ``target / (1 - tol)`` is read at level 0 with a clamped footprint.
- Use OpenSlide.read_region() correctly: location in level-0 coords, size in
  selected-level pixels.
- Each patch record preserves both its level-0 footprint AND output dimensions.
- Coordinates are deterministic for identical inputs.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Literal

import numpy as np
from PIL import Image

ALGORITHM_NAME = "patch_extraction_v1"
ALGORITHM_VERSION = "1.0.0"

DEFAULT_MPP_TOLERANCE = 0.05
"""Default allowed downsample shortfall for target_mpp extraction (HYG-02)."""
MAX_MPP_TOLERANCE = 0.10
"""Upper bound of the accepted ``mpp_tolerance`` range (inclusive)."""
_STRICT_EPS = 1e-9
"""Float slack of the historical strict check (``ds < finest - 1e-9``)."""


class ExtractionResolutionMode(str, Enum):
    TARGET_MPP = "target_mpp"
    NATIVE_LEVEL = "native_level"


class BoundaryPolicy(str, Enum):
    SKIP = "skip"  # Skip patches crossing the slide boundary.
    PAD = "pad"  # Include boundary patches with padding.


@dataclass(frozen=True)
class PatchExtractionConfig:
    """Configuration for patch extraction."""

    output_width: int = 256
    """Output patch width in pixels."""
    output_height: int = 256
    """Output patch height in pixels."""

    resolution_mode: ExtractionResolutionMode = ExtractionResolutionMode.TARGET_MPP
    """How to determine the extraction resolution."""

    target_mpp_x: float | None = None
    """Target microns-per-pixel (X). Required for target_mpp mode."""
    target_mpp_y: float | None = None
    """Target microns-per-pixel (Y). Required for target_mpp mode."""

    native_level: int | None = None
    """Native pyramid level. Required for native_level mode."""

    stride_x: int | None = None
    """Stride in level-0 pixels (X). None → non-overlapping (footprint)."""
    stride_y: int | None = None
    """Stride in level-0 pixels (Y). None → non-overlapping (footprint)."""

    min_tissue_fraction: float = 0.0
    """Minimum tissue fraction for a patch to be accepted (0–1)."""

    boundary_policy: BoundaryPolicy = BoundaryPolicy.SKIP
    """How to handle patches crossing the slide boundary."""

    max_patch_count: int = 100_000
    """Safety limit on accepted patches; exceeding it raises PatchCountLimitError."""

    allow_upsampling: bool = False
    """If True, allow requests for finer-than-native resolution."""

    mpp_tolerance: float = DEFAULT_MPP_TOLERANCE
    """Allowed downsample shortfall in target_mpp mode, in [0, 0.10].

    A slide with ``slide_mpp <= target / (1 - mpp_tolerance)`` is accepted and
    read at level 0 with the footprint clamped to the output size. 0 reproduces
    the strict check. Ignored in native_level mode and with allow_upsampling.
    """

    def __post_init__(self) -> None:
        if not (0.0 <= self.mpp_tolerance <= MAX_MPP_TOLERANCE):
            raise ValueError(
                f"mpp_tolerance must be within [0.0, {MAX_MPP_TOLERANCE}], "
                f"got {self.mpp_tolerance}."
            )

    def cache_key(self, *, mpp_tolerance_applied: bool = False) -> str:
        """Identity string of the geometry-relevant configuration.

        The tolerance enters the key only when it changed the geometry, so every
        identity created before the tolerance existed stays byte-identical.
        """
        key = (
            f"{ALGORITHM_NAME}:{ALGORITHM_VERSION}"
            f"|ow={self.output_width}|oh={self.output_height}"
            f"|rm={self.resolution_mode.value}"
            f"|tmx={self.target_mpp_x}|tmy={self.target_mpp_y}"
            f"|nl={self.native_level}"
            f"|sx={self.stride_x}|sy={self.stride_y}"
            f"|mtf={self.min_tissue_fraction}"
            f"|bp={self.boundary_policy.value}"
            f"|mc={self.max_patch_count}"
        )
        if mpp_tolerance_applied:
            key += f"|mpt={self.mpp_tolerance}"
        return key


@dataclass
class PatchRecord:
    """A single patch's metadata (no image data).

    Preserves both the level-0 spatial footprint and the output pixel
    dimensions, so the patch can be unambiguously reconstructed from the
    source WSI. ``actual_mpp_*`` is the slide's level-0 MPP (not the effective
    resolution of the output pixels, which the manifest ``resolution`` block holds).
    """

    patch_id: str
    x_level0: int
    y_level0: int
    width_level0: int
    height_level0: int
    output_width: int
    output_height: int
    native_level: int
    native_level_downsample: float
    estimated_tissue_fraction: float = 0.0
    accepted: bool = True
    target_mpp_x: float | None = None
    target_mpp_y: float | None = None
    actual_mpp_x: float | None = None
    actual_mpp_y: float | None = None


# --------------------------------------------------------------------------- #
# Level-0 footprint computation
# --------------------------------------------------------------------------- #
class MppOutOfToleranceError(ValueError):
    """Requested MPP is finer than the slide supports, even within the tolerance."""

    def __init__(
        self,
        message: str,
        *,
        slide_mpp_x: float,
        slide_mpp_y: float,
        target_mpp_x: float,
        target_mpp_y: float,
        mpp_tolerance: float,
    ) -> None:
        super().__init__(message)
        self.slide_mpp_x = slide_mpp_x
        self.slide_mpp_y = slide_mpp_y
        self.target_mpp_x = target_mpp_x
        self.target_mpp_y = target_mpp_y
        self.mpp_tolerance = mpp_tolerance


class PatchCountLimitError(ValueError):
    """A grid exceeded ``max_grid_patches`` or ``max_patch_count`` (never truncated)."""

    def __init__(
        self,
        limit_name: Literal["max_grid_patches", "max_patch_count"],
        limit: int,
        required: int | None = None,
    ) -> None:
        what = (
            "candidate patches" if limit_name == "max_grid_patches" else "accepted patches"
        )
        needs = f" (needs {required})" if required is not None else ""
        super().__init__(
            f"The extraction would produce more than {limit_name}={limit} {what}{needs}. "
            f"Restrict the region of interest, use a larger stride or footprint, "
            f"or raise {limit_name}."
        )
        self.limit_name = limit_name
        self.limit = limit
        self.required = required


@dataclass(frozen=True)
class FootprintResolution:
    """Resolved level-0 footprint and the resolution it actually delivers."""

    footprint_w: int
    footprint_h: int
    native_level: int
    native_downsample: float
    mpp_tolerance_applied: bool = False
    slide_mpp_x: float | None = None
    slide_mpp_y: float | None = None
    effective_mpp_x: float | None = None
    effective_mpp_y: float | None = None

    def as_tuple(self) -> tuple[int, int, int, float]:
        return self.footprint_w, self.footprint_h, self.native_level, self.native_downsample


def compute_level0_footprint(
    config: PatchExtractionConfig,
    slide_mpp_x: float | None,
    slide_mpp_y: float | None,
    level_downsamples: list[float],
) -> tuple[int, int, int, float]:
    """Compute the level-0 footprint for one patch and select the native level.

    Returns
    -------
    (footprint_w, footprint_h, native_level, native_downsample)

    Raises
    ------
    ValueError
        If the configuration is invalid or requests impossible resolution.
    """
    return resolve_level0_footprint(
        config, slide_mpp_x, slide_mpp_y, level_downsamples
    ).as_tuple()


def resolve_level0_footprint(
    config: PatchExtractionConfig,
    slide_mpp_x: float | None,
    slide_mpp_y: float | None,
    level_downsamples: list[float],
) -> FootprintResolution:
    """Resolve footprint, native level and the delivered MPP (HYG-02, D-06).

    native_level mode ignores the tolerance. In target_mpp mode the tolerance
    bounds the downsample shortfall ``1 - target / slide_mpp`` per axis: an axis
    inside it is clamped to a level-0 read of the output size (the slide is a
    little coarser than requested and is not upsampled); an axis outside it
    raises :class:`MppOutOfToleranceError`. ``mpp_tolerance == 0`` is the strict
    check. ``allow_upsampling=True`` keeps the legacy geometry.
    """
    if config.resolution_mode == ExtractionResolutionMode.TARGET_MPP:
        return _resolve_target_mpp(config, slide_mpp_x, slide_mpp_y, level_downsamples)
    fp_w, fp_h, nl, ds = _footprint_native_level(config, level_downsamples)
    return _with_effective_mpp(
        config, fp_w, fp_h, nl, ds, slide_mpp_x, slide_mpp_y, applied=False
    )


def _valid_mpp(value: float | None) -> float | None:
    return float(value) if value is not None and value > 0 else None


def _with_effective_mpp(
    config: PatchExtractionConfig,
    fp_w: int,
    fp_h: int,
    native_level: int,
    native_ds: float,
    slide_mpp_x: float | None,
    slide_mpp_y: float | None,
    *,
    applied: bool,
) -> FootprintResolution:
    smx = _valid_mpp(slide_mpp_x)
    smy = _valid_mpp(slide_mpp_y)
    return FootprintResolution(
        footprint_w=fp_w,
        footprint_h=fp_h,
        native_level=native_level,
        native_downsample=native_ds,
        mpp_tolerance_applied=applied,
        slide_mpp_x=smx,
        slide_mpp_y=smy,
        effective_mpp_x=smx * fp_w / config.output_width if smx is not None else None,
        effective_mpp_y=smy * fp_h / config.output_height if smy is not None else None,
    )


def _resolve_target_mpp(
    config: PatchExtractionConfig,
    slide_mpp_x: float | None,
    slide_mpp_y: float | None,
    level_downsamples: list[float],
) -> FootprintResolution:
    if slide_mpp_x is None or slide_mpp_x <= 0:
        raise ValueError(
            "Target-MPP extraction requires valid slide MPP metadata, "
            "but slide_mpp_x is missing or invalid."
        )
    if slide_mpp_y is None or slide_mpp_y <= 0:
        raise ValueError(
            "Target-MPP extraction requires valid slide MPP metadata, "
            "but slide_mpp_y is missing or invalid."
        )
    if config.target_mpp_x is None or config.target_mpp_x <= 0:
        raise ValueError("target_mpp_x must be set and positive for target_mpp mode.")
    if config.target_mpp_y is None or config.target_mpp_y <= 0:
        raise ValueError("target_mpp_y must be set and positive for target_mpp mode.")

    # Level-0 footprint: how many level-0 pixels does one output patch cover?
    fp_w = config.output_width * config.target_mpp_x / slide_mpp_x
    fp_h = config.output_height * config.target_mpp_y / slide_mpp_y

    # The effective downsample from level-0 to output resolution.
    eff_ds_x = fp_w / config.output_width
    eff_ds_y = fp_h / config.output_height

    clamped_x = clamped_y = False
    if not config.allow_upsampling:
        tol = config.mpp_tolerance
        floor = min(1.0 - tol, 1.0 - _STRICT_EPS)
        for eff in (eff_ds_x, eff_ds_y):
            if eff < floor:
                raise MppOutOfToleranceError(
                    f"Requested resolution is finer than the slide supports within "
                    f"mpp_tolerance={tol}: slide MPP ({slide_mpp_x:.4f}, {slide_mpp_y:.4f}), "
                    f"target MPP ({config.target_mpp_x}, {config.target_mpp_y}), "
                    f"downsample {eff:.4f} < minimum {floor:.4f}. "
                    f"Raise mpp_tolerance (max {MAX_MPP_TOLERANCE}) or set "
                    f"allow_upsampling=True to override.",
                    slide_mpp_x=float(slide_mpp_x),
                    slide_mpp_y=float(slide_mpp_y),
                    target_mpp_x=float(config.target_mpp_x),
                    target_mpp_y=float(config.target_mpp_y),
                    mpp_tolerance=tol,
                )
        # In tolerance but slightly finer than native: read level 0 as-is.
        if eff_ds_x < 1.0 - _STRICT_EPS:
            fp_w, eff_ds_x, clamped_x = float(config.output_width), 1.0, True
        if eff_ds_y < 1.0 - _STRICT_EPS:
            fp_h, eff_ds_y, clamped_y = float(config.output_height), 1.0, True

    # Select the native level whose downsample is <= effective downsample
    # (we read at a level that is at least as fine as needed, then resize down).
    # For anisotropic MPP, use the finer (smaller) downsample to avoid losing detail.
    eff_ds = min(eff_ds_x, eff_ds_y)
    native_level, native_ds = select_native_level(eff_ds, level_downsamples, config.allow_upsampling)

    return _with_effective_mpp(
        config,
        int(round(fp_w)),
        int(round(fp_h)),
        native_level,
        native_ds,
        slide_mpp_x,
        slide_mpp_y,
        applied=clamped_x or clamped_y,
    )


def _footprint_native_level(
    config: PatchExtractionConfig,
    level_downsamples: list[float],
) -> tuple[int, int, int, float]:
    if config.native_level is None:
        raise ValueError("native_level must be set for native_level mode.")
    nl = config.native_level
    if nl < 0 or nl >= len(level_downsamples):
        raise ValueError(
            f"Native level {nl} out of range [0, {len(level_downsamples)})."
        )
    ds = float(level_downsamples[nl])

    # At native level N, each output pixel corresponds to `ds` level-0 pixels.
    fp_w = int(round(config.output_width * ds))
    fp_h = int(round(config.output_height * ds))
    return fp_w, fp_h, nl, ds


def select_native_level(
    effective_downsample: float,
    level_downsamples: list[float],
    allow_upsampling: bool = False,
) -> tuple[int, float]:
    """Select the native pyramid level closest to (but not coarser than) the target.

    We want the finest native level that is >= the effective downsample
    (i.e., we read at a resolution at least as fine as needed, then resize).

    If no such level exists (all levels are finer than needed), we use level 0
    (finest). If upsampling is not allowed and the effective downsample is
    finer than level 0, we raise.
    """
    if effective_downsample <= 0:
        raise ValueError(f"Effective downsample must be positive, got {effective_downsample}.")
    if not level_downsamples:
        raise ValueError("Slide has no pyramid levels.")

    # Find the largest level whose downsample is <= effective_downsample.
    # This gives the finest level that is still at least as coarse as needed.
    best_level = 0
    best_ds = float(level_downsamples[0])

    for i, ds in enumerate(level_downsamples):
        ds_f = float(ds)
        if ds_f <= effective_downsample + 1e-9:
            best_level = i
            best_ds = ds_f

    # If effective_downsample is finer than level 0 (ds < 1.0), we'd need upsampling.
    if effective_downsample < float(level_downsamples[0]) - 1e-9 and not allow_upsampling:
        raise ValueError(
            f"Requested resolution (downsample={effective_downsample:.4f}) is finer "
            f"than the finest native level (downsample={float(level_downsamples[0]):.4f}). "
            f"Set allow_upsampling=True to override."
        )

    return best_level, best_ds


# --------------------------------------------------------------------------- #
# Patch reading
# --------------------------------------------------------------------------- #
def read_patch(
    osr,
    patch: PatchRecord,
    config: PatchExtractionConfig,
) -> Image.Image:
    """Read a single patch from an OpenSlide handle.

    Uses ``read_region`` with level-0 location and native-level size.
    Resizes to the output dimensions if needed.
    """
    # read_region(location, level, size)
    # location: level-0 coordinates (top-left of the region)
    # level: native pyramid level
    # size: (width, height) in pixels at that level
    native_w = max(1, int(round(patch.width_level0 / patch.native_level_downsample)))
    native_h = max(1, int(round(patch.height_level0 / patch.native_level_downsample)))

    region = osr.read_region(
        (patch.x_level0, patch.y_level0),
        patch.native_level,
        (native_w, native_h),
    )

    # Convert to RGB (read_region returns RGBA).
    if region.mode == "RGBA":
        bg = Image.new("RGB", region.size, (255, 255, 255))
        bg.paste(region, mask=region.getchannel("A"))
        region = bg
    elif region.mode != "RGB":
        region = region.convert("RGB")

    # Resize to output dimensions if needed.
    target_size = (config.output_width, config.output_height)
    if region.size != target_size:
        region = region.resize(target_size, Image.LANCZOS)

    return region


# --------------------------------------------------------------------------- #
# Stride computation
# --------------------------------------------------------------------------- #
def compute_stride(
    config: PatchExtractionConfig,
    footprint_w: int,
    footprint_h: int,
) -> tuple[int, int]:
    """Compute the effective stride in level-0 pixels."""
    sx = config.stride_x if config.stride_x is not None else footprint_w
    sy = config.stride_y if config.stride_y is not None else footprint_h
    if sx <= 0 or sy <= 0:
        raise ValueError(f"Stride must be positive, got ({sx}, {sy}).")
    return sx, sy
