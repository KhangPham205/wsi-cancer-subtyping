"""SYNTHETIC Aperio-style TIFF builders shared by the header-parser and slide-QC tests.

Everything here is SYNTHETIC: the pixels are seeded noise, the descriptions are made up
(``SYNTH-0001`` file names, an all-zero user UUID) and no real TCGA identifier appears.  The
files verify software behaviour (IFD walk, description parser, OpenSlide property reads);
they say nothing about the real cohort.

RESEARCH Pattern 7: with tifffile, ``description=`` is overwritten by a JSON shape string
unless ``metadata=None``.  With ``metadata=None`` an *uncompressed* tiled TIFF whose
first-IFD description starts with ``Aperio Image Library ...|AppMag = 40|MPP = 0.2520|...``
opens in OpenSlide 3.4.1 as vendor ``aperio`` with ``openslide.mpp-x = 0.252`` and
``openslide.objective-power = 40``.  tifffile is installed without ``imagecodecs``, so tiles
are always written uncompressed (TIFF tag 259 == 1 whatever the description says).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import numpy as np

#: A JPEG 40x slide.  Carries the identifying keys (Filename, Title, User) on purpose: tests
#: prove the parser drops them.
APERIO_DESC_JPEG_40X = (
    "Aperio Image Library v12.0.11 \r\n1024x1024 [0,0 1024x1024] (256x256) JPEG/RGB Q=30"
    "|AppMag = 40|StripeWidth = 2032|ScanScope ID = SSZ001|Filename = SYNTH-0001"
    "|Title = SYNTH-0001|Date = 12/11/13|Time = 10:11:12"
    "|User = 00000000-0000-4000-8000-000000000000|MPP = 0.2520"
)
#: A MIRAX-converted J2K slide: AppMag 20 at MPP ~0.23 (the appmag/mpp mismatch case).
APERIO_DESC_J2K_MIRAX = (
    "Aperio Image Library v11.0.37\r\n1024x1024 (256x256) J2K/KDU Q=70;Mirax Digital Slide"
    "|AppMag = 20|MPP = 0.23250"
)
#: A genuine 20x scan (MPP 0.5005).
APERIO_DESC_20X = (
    "Aperio Image Library v12.0.11 \r\n1024x1024 [0,0 1024x1024] (256x256) JPEG/RGB Q=70"
    "|AppMag = 20|ScanScope ID = SSZ002|Date = 03/04/12|MPP = 0.5005"
)

Reader = Callable[[int, int], bytes]


def _pixels(base: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.integers(0, 256, size=(base, base, 3), dtype=np.uint8)


def _sublevel_description(width: int, height: int) -> str:
    return f"Aperio Image Library v12.0.11 \r\n{width}x{height} -> {width}x{height} - |SYNTHETIC level"


def make_aperio_tiff(
    path: Path,
    *,
    description: str = APERIO_DESC_JPEG_40X,
    base: int = 1024,
    levels: int = 2,
    tile: int = 256,
    bigtiff: bool = False,
    byteorder: str = "<",
    seed: int = 0,
) -> Path:
    """Write an uncompressed tiled pyramid whose first IFD carries ``description``.

    ``levels`` IFDs are written: level 0 is ``base`` x ``base`` and each further level halves
    it (``subfiletype=1``) with its own short description.  ``bigtiff`` and ``byteorder``
    (``"<"`` little, ``">"`` big endian) select the container layout.
    """
    import tifffile

    arr = _pixels(base, seed)
    with tifffile.TiffWriter(str(path), bigtiff=bigtiff, byteorder=byteorder) as tif:
        tif.write(arr, photometric="rgb", tile=(tile, tile), description=description, metadata=None)
        for level in range(1, levels):
            factor = 2**level
            sub = arr[::factor, ::factor, :]
            tif.write(
                sub,
                photometric="rgb",
                tile=(tile, tile),
                subfiletype=1,
                description=_sublevel_description(sub.shape[1], sub.shape[0]),
                metadata=None,
            )
    return path


def make_generic_tiff(path: Path, *, base: int = 512, tile: int = 256, seed: int = 0) -> Path:
    """A plain tiled TIFF without any description: OpenSlide reports no ``openslide.mpp-x``."""
    import tifffile

    arr = _pixels(base, seed)
    with tifffile.TiffWriter(str(path)) as tif:
        tif.write(arr, photometric="rgb", tile=(tile, tile), metadata=None)
    return path


class RecordingReader:
    """A ``read(offset, length) -> bytes`` callable that records every call it serves."""

    def __init__(self, data: bytes) -> None:
        self._data = data
        self.calls: list[tuple[int, int]] = []

    def __call__(self, offset: int, length: int) -> bytes:
        self.calls.append((offset, length))
        return self._data[offset : offset + length]

    @property
    def requests(self) -> int:
        return len(self.calls)

    @property
    def total_bytes(self) -> int:
        """Bytes handed back to the caller (what a remote probe would have downloaded)."""
        return sum(min(length, max(0, len(self._data) - offset)) for offset, length in self.calls)


def file_reader(path: Path) -> RecordingReader:
    """A recording range reader over the bytes of ``path``."""
    return RecordingReader(Path(path).read_bytes())


def bytes_reader(data: bytes) -> RecordingReader:
    """A recording range reader over in-memory bytes."""
    return RecordingReader(data)
