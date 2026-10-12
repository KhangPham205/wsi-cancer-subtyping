"""Stdlib TIFF / Aperio header parser and the one magnification classifier (D-16, D-17).

A bounded walk over any range-reader (``read(offset, length) -> bytes``): TIFF prefix, IFD
entry count, IFD entries, then the ``ImageDescription`` (tag 270) value.  Classic TIFF and
BigTIFF, little and big endian.  ``struct`` only (D-01): no tifffile, no httpx, no OpenSlide,
so the FastAPI process and the remote header probe can import it.

Dimensions, tile size and the TIFF compression tag come from the first IFD (tags 256, 257,
322, 323, 259), never from the first ``WxH`` of the description (RESEARCH C5, which is the
size of the whole scan area and not of level 0).

Privacy (RESEARCH C6): the Aperio description carries local identifiers (``Filename``,
``Title``) and a user UUID.  The parser keeps only an allowlist of scanner facts; neither
:class:`AperioHeader` nor the header record has a field for the rest, and the raw description
is never returned in a record or placed in an error message.
"""

from __future__ import annotations

import math
import re
import struct
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from wsi_ai.datasets.tcga_nsclc import MPP_20X, MPP_40X

#: IFDs larger than this are treated as hostile (the spike's cap).
MAX_IFD_ENTRIES = 4096
#: Descriptions larger than this are treated as hostile (1 MiB).
MAX_DESCRIPTION_BYTES = 1 << 20

TAG_IMAGE_WIDTH = 256
TAG_IMAGE_LENGTH = 257
TAG_COMPRESSION = 259
TAG_IMAGE_DESCRIPTION = 270
TAG_TILE_WIDTH = 322
TAG_TILE_LENGTH = 323

TYPE_ASCII = 2
TYPE_SHORT = 3
TYPE_LONG = 4
TYPE_LONG8 = 16

Reader = Callable[[int, int], bytes]


class TiffParseError(ValueError):
    """The TIFF structure is unusable.  ``reason`` is a short code, never file bytes."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class TiffPrefix:
    byte_order: str  # struct prefix: "<" little endian, ">" big endian
    bigtiff: bool
    first_ifd_offset: int


@dataclass(frozen=True)
class IfdEntry:
    """One IFD entry.  ``value`` is the decoded scalar of a count-1 SHORT/LONG/LONG8, or the
    inline payload bytes when the data fits in the entry; ``offset`` is set when it does not."""

    tag: int
    type: int
    count: int
    value: int | bytes | None
    offset: int | None = None


@dataclass(frozen=True)
class TiffHeader:
    """First-IFD facts read from the file structure (no description-derived values)."""

    width: int | None
    height: int | None
    tile_width: int | None
    tile_height: int | None
    tiff_compression_tag: int | None
    description: str | None


# type id -> byte size per value (TIFF 6.0 and BigTIFF additions)
_TYPE_SIZE = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4, 16: 8, 17: 8, 18: 8}
_SCALAR_FMT = {TYPE_SHORT: "H", TYPE_LONG: "I", TYPE_LONG8: "Q"}


def parse_tiff_prefix(head: bytes) -> TiffPrefix:
    """Byte order, container kind and first IFD offset from the first 8 (classic) or 16 bytes."""
    if len(head) < 8:
        raise TiffParseError("prefix")
    order = {b"II": "<", b"MM": ">"}.get(bytes(head[:2]))
    if order is None:
        raise TiffParseError("prefix")
    magic = struct.unpack(order + "H", head[2:4])[0]
    if magic == 42:
        return TiffPrefix(order, False, struct.unpack(order + "I", head[4:8])[0])
    if magic == 43:
        if len(head) < 16:
            raise TiffParseError("prefix")
        offset_size, zero = struct.unpack(order + "HH", head[4:8])
        if offset_size != 8 or zero != 0:
            raise TiffParseError("prefix")
        return TiffPrefix(order, True, struct.unpack(order + "Q", head[8:16])[0])
    raise TiffParseError("prefix")


def _count_size(prefix: TiffPrefix) -> int:
    return 8 if prefix.bigtiff else 2


def _entry_size(prefix: TiffPrefix) -> int:
    return 20 if prefix.bigtiff else 12


def parse_ifd(block: bytes, prefix: TiffPrefix) -> list[IfdEntry]:
    """Entries of an IFD ``block`` (the entry-count field followed by the 12 / 20-byte entries)."""
    order, big = prefix.byte_order, prefix.bigtiff
    count_size, entry_size = _count_size(prefix), _entry_size(prefix)
    if len(block) < count_size:
        raise TiffParseError("truncated")
    n_entries = struct.unpack(order + ("Q" if big else "H"), block[:count_size])[0]
    if not 0 < n_entries <= MAX_IFD_ENTRIES:
        raise TiffParseError("ifd")
    if len(block) < count_size + n_entries * entry_size:
        raise TiffParseError("truncated")
    entry_fmt = order + ("HHQ8s" if big else "HHI4s")
    inline_cap = 8 if big else 4
    entries = []
    for index in range(n_entries):
        start = count_size + index * entry_size
        tag, kind, count, field = struct.unpack(entry_fmt, block[start : start + entry_size])
        size = count * _TYPE_SIZE.get(kind, 1)
        value: int | bytes | None = None
        offset: int | None = None
        if size <= inline_cap:
            if count == 1 and kind in _SCALAR_FMT:
                fmt = _SCALAR_FMT[kind]
                value = struct.unpack(order + fmt, field[: struct.calcsize(fmt)])[0]
            else:
                value = bytes(field[:size])
        else:
            offset = struct.unpack(order + ("Q" if big else "I"), field[: 8 if big else 4])[0]
        entries.append(IfdEntry(tag, kind, count, value, offset))
    return entries


def _scalar(entries: dict[int, IfdEntry], tag: int) -> int | None:
    entry = entries.get(tag)
    if entry is None or not isinstance(entry.value, int):
        return None
    return entry.value


class _BudgetedReader:
    """Wraps a range reader and refuses, before issuing it, any read over the request or byte budget."""

    def __init__(self, read: Reader, max_requests: int, max_total_bytes: int) -> None:
        self._read = read
        self._max_requests = max_requests
        self._max_total_bytes = max_total_bytes
        self._requests = 0
        self._bytes = 0

    def __call__(self, offset: int, length: int) -> bytes:
        if offset < 0 or length <= 0:
            raise TiffParseError("ifd")
        if self._requests + 1 > self._max_requests or self._bytes + length > self._max_total_bytes:
            raise TiffParseError("budget")
        self._requests += 1
        self._bytes += length
        data = bytes(self._read(offset, length))
        return data[:length]  # a reader that over-delivers cannot exceed the budget we charged


def read_tiff_header(read: Reader, *, max_requests: int = 4, max_total_bytes: int = 65536) -> TiffHeader:
    """Walk prefix -> IFD count -> IFD entries -> ImageDescription with ``read(offset, length)``.

    At most ``max_requests`` reads and ``max_total_bytes`` bytes are ever requested; a read that
    would exceed either raises ``TiffParseError("budget")`` instead of being issued (T-06-18).
    Four reads cover the usual SVS layout (description stored out of line); a description that
    fits inline in its IFD entry needs three.
    """
    budgeted = _BudgetedReader(read, max_requests, max_total_bytes)
    prefix = parse_tiff_prefix(budgeted(0, 16))
    count_size, entry_size = _count_size(prefix), _entry_size(prefix)
    if prefix.first_ifd_offset < 8:
        raise TiffParseError("ifd")
    count_block = budgeted(prefix.first_ifd_offset, count_size)
    if len(count_block) != count_size:
        raise TiffParseError("truncated")
    n_entries = struct.unpack(prefix.byte_order + ("Q" if prefix.bigtiff else "H"), count_block)[0]
    if not 0 < n_entries <= MAX_IFD_ENTRIES:
        raise TiffParseError("ifd")
    body = budgeted(prefix.first_ifd_offset + count_size, n_entries * entry_size)
    entries = {entry.tag: entry for entry in parse_ifd(count_block + body, prefix)}
    return TiffHeader(
        width=_scalar(entries, TAG_IMAGE_WIDTH),
        height=_scalar(entries, TAG_IMAGE_LENGTH),
        tile_width=_scalar(entries, TAG_TILE_WIDTH),
        tile_height=_scalar(entries, TAG_TILE_LENGTH),
        tiff_compression_tag=_scalar(entries, TAG_COMPRESSION),
        description=_read_description(entries.get(TAG_IMAGE_DESCRIPTION), budgeted),
    )


def _read_description(entry: IfdEntry | None, read: Reader) -> str | None:
    """The ASCII value of tag 270, or None when the tag is absent or not ASCII."""
    if entry is None or entry.type != TYPE_ASCII:
        return None
    if entry.count == 0:
        return None
    if entry.count > MAX_DESCRIPTION_BYTES:
        raise TiffParseError("ifd")
    if entry.offset is None:
        raw = entry.value if isinstance(entry.value, bytes) else b""
    else:
        raw = read(entry.offset, entry.count)
        if len(raw) != entry.count:
            raise TiffParseError("truncated")
    return raw.rstrip(b"\x00").decode("utf-8", errors="replace")


# --------------------------------------------------------------------------- Aperio description
@dataclass(frozen=True)
class AperioHeader:
    """Scanner facts parsed from an Aperio description (allowlisted keys only, C6)."""

    desc_width: int | None = None
    desc_height: int | None = None
    desc_tile_width: int | None = None
    desc_tile_height: int | None = None
    compression: str = "unknown"  # JPEG | J2K | other | unknown
    quality: int | None = None
    app_mag: int | float | None = None
    mpp: float | None = None
    scanscope_id: str | None = None
    scan_date: str | None = None
    scan_year: int | None = None
    mirax_converted: bool = False


_DIMS_RE = re.compile(r"(\d+)x(\d+)")
_TILE_RE = re.compile(r"\((\d+)x(\d+)\)")
_COMPRESSION_RE = re.compile(r"\b([A-Za-z0-9]+)/[A-Za-z0-9]+")
_QUALITY_RE = re.compile(r"\bQ=(\d+)")
_DATE_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})$")
#: Scanner ids look like ``SS1764CNTLR``; anything else is free text and is not kept.
_SCANSCOPE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$")
_COMPRESSION_NAMES = {"JPEG": "JPEG", "J2K": "J2K"}


def _number(text: str) -> float | None:
    try:
        value = float(text.strip())
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def _scan_date(text: str) -> str | None:
    """``mm/dd/yy`` (US order, ``20yy``) or ``mm/dd/yyyy`` to ISO ``yyyy-mm-dd``; None if invalid."""
    match = _DATE_RE.match(text.strip())
    if match is None:
        return None
    month, day, year = int(match.group(1)), int(match.group(2)), match.group(3)
    try:
        return date(int(year) if len(year) == 4 else 2000 + int(year), month, day).isoformat()
    except ValueError:
        return None


def parse_aperio_description(text: str | None) -> AperioHeader:
    """Parse an Aperio ``ImageDescription`` into scanner facts (allowlisted keys only).

    The first ``|`` segment carries the library line, the description ``WxH`` and ``(TWxTH)`` tile
    size, the ``JPEG/..`` / ``J2K/..`` compression token, ``Q=`` and, after ``;``, ``Mirax``.  The
    remaining segments are ``key = value`` pairs of which only AppMag, MPP, ScanScope ID and Date are
    read; every other key (Filename, Title, User, ImageID, Parmset, ...) is dropped without being
    stored (RESEARCH C6).  Malformed values parse to None, never raise.
    """
    if not text or not text.strip():
        return AperioHeader()
    segments = text.split("|")
    first = segments[0]
    dims = _DIMS_RE.search(first)
    tile = _TILE_RE.search(first)
    token = _COMPRESSION_RE.search(first)
    quality = _QUALITY_RE.search(first)
    compression = "unknown" if token is None else _COMPRESSION_NAMES.get(token.group(1).upper(), "other")
    mirax = ";" in first and "mirax" in first.partition(";")[2].casefold()
    app_mag: int | float | None = None
    mpp: float | None = None
    scanscope_id: str | None = None
    scan_date: str | None = None
    for segment in segments[1:]:
        key, sep, value = segment.partition("=")
        if not sep:
            continue
        key = key.strip().casefold()
        if key == "appmag":
            number = _number(value)
            if number is not None:
                app_mag = int(number) if number == int(number) else number
        elif key == "mpp":
            mpp = _number(value)
        elif key == "scanscope id":
            candidate = value.strip()
            scanscope_id = candidate if _SCANSCOPE_RE.match(candidate) else None
        elif key == "date":
            scan_date = _scan_date(value)
    return AperioHeader(
        desc_width=int(dims.group(1)) if dims else None,
        desc_height=int(dims.group(2)) if dims else None,
        desc_tile_width=int(tile.group(1)) if tile else None,
        desc_tile_height=int(tile.group(2)) if tile else None,
        compression=compression,
        quality=int(quality.group(1)) if quality else None,
        app_mag=app_mag,
        mpp=mpp,
        scanscope_id=scanscope_id,
        scan_date=scan_date,
        scan_year=int(scan_date[:4]) if scan_date else None,
        mirax_converted=mirax,
    )


# --------------------------------------------------------------------------- magnification
def classify_magnification(
    mpp: float | None,
    *,
    mpp_40x: tuple[float, float] = MPP_40X,
    mpp_20x: tuple[float, float] = MPP_20X,
) -> str:
    """``"40x"`` / ``"20x"`` / ``"other"`` / ``"unknown"`` (None) with closed intervals.

    The only classifier (D-16): the header stage and slide QC both call it with the ranges of
    one ``SelectionConfig``.
    """
    if mpp is None:
        return "unknown"
    if mpp_40x[0] <= mpp <= mpp_40x[1]:
        return "40x"
    if mpp_20x[0] <= mpp <= mpp_20x[1]:
        return "20x"
    return "other"


def appmag_mpp_mismatch(app_mag: float | None, mag_class: str) -> bool:
    """``(app_mag == 40) != (mag_class == "40x")``: a flag, never an exclusion (D-16)."""
    return (app_mag == 40) != (mag_class == "40x")


# --------------------------------------------------------------------------- D-17 record
#: The canonical D-17 key order (also the key order of ``gdc_fixtures.HEADER_KEYS``).
HEADER_RECORD_KEYS = (
    "gdc_file_id",
    "status",
    "error_code",
    "width",
    "height",
    "tile_width",
    "tile_height",
    "tiff_compression_tag",
    "compression",
    "quality",
    "app_mag",
    "mpp",
    "mag_class",
    "appmag_mpp_mismatch",
    "mirax_converted",
    "scanscope_id",
    "scan_date",
    "scan_year",
)


def header_record(
    gdc_file_id: str,
    tiff: TiffHeader,
    aperio: AperioHeader,
    *,
    mpp_40x: tuple[float, float],
    mpp_20x: tuple[float, float],
) -> dict[str, Any]:
    """A D-17 ``status == "ok"`` record: IFD dimensions plus the parsed scanner facts."""
    mag_class = classify_magnification(aperio.mpp, mpp_40x=mpp_40x, mpp_20x=mpp_20x)
    record: dict[str, Any] = {
        "gdc_file_id": gdc_file_id,
        "status": "ok",
        "error_code": None,
        "width": tiff.width,
        "height": tiff.height,
        "tile_width": tiff.tile_width,
        "tile_height": tiff.tile_height,
        "tiff_compression_tag": tiff.tiff_compression_tag,
        "compression": aperio.compression,
        "quality": aperio.quality,
        "app_mag": aperio.app_mag,
        "mpp": aperio.mpp,
        "mag_class": mag_class,
        "appmag_mpp_mismatch": appmag_mpp_mismatch(aperio.app_mag, mag_class),
        "mirax_converted": aperio.mirax_converted,
        "scanscope_id": aperio.scanscope_id,
        "scan_date": aperio.scan_date,
        "scan_year": aperio.scan_year,
    }
    return {key: record[key] for key in HEADER_RECORD_KEYS}


def error_record(gdc_file_id: str, error_code: str) -> dict[str, Any]:
    """A D-17 ``status == "error"`` record: every value field None, the code only."""
    record: dict[str, Any] = dict.fromkeys(HEADER_RECORD_KEYS)
    record["gdc_file_id"] = gdc_file_id
    record["status"] = "error"
    record["error_code"] = error_code
    return record

