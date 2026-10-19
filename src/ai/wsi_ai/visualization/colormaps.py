"""Heatmap colour lookup tables (D-07): viridis for attention, PuOr for signed class contribution.

Only these two maps exist. Both are 256-entry ``uint8`` RGB tables built once at import time.

* ``VIRIDIS_RGB`` is OpenCV's viridis map applied to ``arange(256)`` and converted from BGR to RGB.
  The endpoints ``(68, 1, 84)`` and ``(253, 231, 37)`` are checked by the tests; equality of the interior
  entries with the matplotlib data is an assumption (research A1).
* ``PUOR_RGB`` is a per-channel linear interpolation of the eleven ColorBrewer PuOr-11 stops, listed
  brown first. Sign convention (UI-SPEC, fixed once): index 0 is ``#7f3b08`` (brown, supports the other
  class), the centre is ``#f7f7f7`` and index 255 is ``#2d004b`` (purple, supports the chosen class).

The module imports numpy and cv2 only (cv2 for the viridis table, never for rendering).
"""

from __future__ import annotations

from typing import Literal

import cv2
import numpy as np

#: ColorBrewer PuOr-11 in D-07 order: brown (negative) first, purple (positive) last.
PUOR_STOPS: tuple[str, ...] = (
    "#7f3b08",
    "#b35806",
    "#e08214",
    "#fdb863",
    "#fee0b6",
    "#f7f7f7",
    "#d8daeb",
    "#b2abd2",
    "#8073ac",
    "#542788",
    "#2d004b",
)


def _hex_to_rgb(color: str) -> tuple[int, int, int]:
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)


def _build_viridis() -> np.ndarray:
    ramp = np.arange(256, dtype=np.uint8).reshape(256, 1)
    bgr = cv2.applyColorMap(ramp, cv2.COLORMAP_VIRIDIS).reshape(256, 3)
    return np.ascontiguousarray(bgr[:, ::-1], dtype=np.uint8)


def _build_puor() -> np.ndarray:
    stops = np.array([_hex_to_rgb(c) for c in PUOR_STOPS], dtype=np.float64)
    positions = np.arange(len(PUOR_STOPS), dtype=np.float64)
    sample_at = np.arange(256, dtype=np.float64) * (len(PUOR_STOPS) - 1) / 255.0
    channels = [np.interp(sample_at, positions, stops[:, c]) for c in range(3)]
    return np.rint(np.stack(channels, axis=1)).astype(np.uint8)


VIRIDIS_RGB: np.ndarray = _build_viridis()
PUOR_RGB: np.ndarray = _build_puor()
VIRIDIS_RGB.setflags(write=False)
PUOR_RGB.setflags(write=False)

_LUTS = {"viridis": VIRIDIS_RGB, "puor": PUOR_RGB}


def lut(name: Literal["viridis", "puor"]) -> np.ndarray:
    """Return the 256 x 3 uint8 RGB table for ``name``; any other name raises ``ValueError``."""
    try:
        return _LUTS[name]
    except (KeyError, TypeError):
        raise ValueError(f"Unknown colour map {name!r}; expected 'viridis' or 'puor'.") from None
