"""Per-slide post-download QC and the canonical ``slides_qc.csv`` writer (Phase 6, D-41..D-43).

One slide in, one :class:`QcRecord` out: the MD5 check against the download sidecar, the OpenSlide
open and property reads, the Aperio description through the one parser and the one magnification
classifier of :mod:`wsi_ai.datasets.tiff_header` (D-16), and a tissue estimate with exactly the
Phase 4 patch definition (D-42).  :func:`slides_qc_csv_bytes` writes the locked D-43 contract that
Phases 7 and 8 join on ``slide_id``.

Every threshold lives in :class:`QcConfig`, which has no defaults of its own: it is built from the
same :class:`~wsi_ai.datasets.tcga_nsclc.SelectionConfig` and ``PATCH_DEFINITION`` the header stage
reads, so the header stage and QC cannot disagree (D-30, D-41).  All thresholds are label-blind and
identical for both classes: ``class_label``, ``site_id``, ``split`` and ``fold`` are copied from the
input row into the record for the CSV and are never read by a decision (exclusion-bias guard).

Blinded manual review (D-44, D-46, D-48).  :func:`render_contact_sheets` shows 30 thumbnails per
page in ``slide_id`` order with captions that carry no class, barcode or site.  ``qc/manual_review.csv``
is **human-owned**: :func:`ensure_manual_review_template` creates it only when it is missing and no
function here ever writes, reorders or edits it.  A selected slide that has no row yet (a reserve
replacement shown later) is listed in the tool-owned ``qc/manual_review_missing.csv``
(:func:`manual_review_missing_bytes`), and the reviewer copies rows over by hand.  A ``fail`` decision
becomes ``X_QC_MANUAL`` (:func:`apply_manual_review`).  :func:`unreviewed` iterates the *selected*
slides, never the contact-sheet index, so a missing or stale index (a run without ``--contact-sheet``,
replacements not yet shown) can never lower the count below the number of undecided slides.

Confounders (D-45).  :func:`confounder_tables` counts class x {scanner, magnification, compression,
scan year, vendor, flags} over every QC record (failing slides included, so QC losses by class stay
visible) for all, dev and test.  The counts are descriptive only and a ``class_exclusive_level``
warning flags a level with n >= 5 that occurs in one class only.

The QC run (D-48).  :func:`run_qc` QCs every selected slide that is on disk and appends each
:class:`QcRecord` to the append-only working log ``qc/qc_records.jsonl`` the moment the slide finishes
(opened in append mode only, never truncated or rewritten), so an interrupted run loses at most the
in-flight slide and ``only_new`` resumes without re-opening finished slides.  :func:`read_records_log`
returns the whole history in log order -- the failure history ``replacement.merge_failures`` reads.
:func:`finalize_qc` is the honest completion check: ``complete`` needs every selected slide verified on
disk and QC-passed, nothing reported as failed, no unreviewed slide and no undownloaded replacement.

Out of scope here: pen-ink and marker filtering (CONTEXT backlog).

Privacy (D-57, RESEARCH C6): the record carries parsed scanner facts only.  ``qc_detail`` and the
error fields hold short codes or exception *class names* -- never a path, a file name, an exception
message or any text of the Aperio description (``Filename``, ``Title``, ``User``...).
"""

from __future__ import annotations

import csv
import dataclasses
import io
import json
import math
import os
import threading
import time
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np
import openslide
from PIL import Image, ImageDraw, ImageFont

from wsi_ai.datasets.cohort_io import canonical_json_bytes, csv_bytes, ensure_within
from wsi_ai.datasets.download import SIDECAR_NAME, read_sidecar
from wsi_ai.datasets.gdc import md5_file
from wsi_ai.datasets.replacement import ORIGIN_REPLACEMENT
from wsi_ai.datasets.tcga_nsclc import PATCH_DEFINITION, Reason, SelectionConfig
from wsi_ai.datasets.tiff_header import (
    appmag_mpp_mismatch,
    classify_magnification,
    parse_aperio_description,
)
from wsi_ai.imaging.patch_extraction import (
    ExtractionResolutionMode,
    MppOutOfToleranceError,
    PatchCountLimitError,
    PatchExtractionConfig,
)
from wsi_ai.imaging.patch_sampling import PatchGridConfig, generate_patch_grid
from wsi_ai.imaging.tissue_detection import TissueDetectionConfig, detect_tissue, read_thumbnail
from wsi_ai.slide_identity import is_valid_slide_id

#: D-43 column order of ``qc/slides_qc.csv`` (also the field order of :class:`QcRecord`).
SLIDES_QC_COLUMNS = (
    "patient_id",
    "slide_id",
    "gdc_file_id",
    "class_label",
    "site_id",
    "split",
    "fold",
    "md5_verified",
    "open_ok",
    "vendor",
    "level_count",
    "level0_width",
    "level0_height",
    "mpp_x",
    "mpp_y",
    "objective_power",
    "app_mag",
    "mag_class",
    "appmag_mpp_mismatch",
    "header_mpp_delta",
    "scanner_id",
    "scan_year",
    "compression",
    "mirax_converted",
    "tissue_fraction",
    "est_tissue_patches",
    "grid_candidates",
    "qc_status",
    "qc_reason",
    "qc_detail",
)

#: Short ``qc_detail`` codes of the checks that have no exception to name.
DETAIL_SIDECAR_MISSING = "sidecar_missing"
DETAIL_SIDECAR_MD5 = "sidecar_md5"
DETAIL_REHASH_MD5 = "rehash_md5"
DETAIL_NO_MPP = "no_mpp"
DETAIL_MPP_RANGE = "mpp_range"
DETAIL_MAG_MISMATCH = "mag_mismatch"
DETAIL_MPP_TOLERANCE = "mpp_tolerance"
DETAIL_TISSUE = "below_min_tissue_patches"


@dataclass(frozen=True)
class QcConfig:
    """Every QC threshold; deliberately without defaults (D-41).  Build it with :meth:`from_selection`."""

    mpp_40x: tuple[float, float]
    mpp_20x: tuple[float, float]
    min_tissue_patches: int
    target_mpp: float
    patch_size: int
    min_tissue_fraction: float
    mpp_tolerance: float
    max_patch_count: int
    thumbnail_max_dimension: int

    @classmethod
    def from_selection(cls, sel: SelectionConfig) -> QcConfig:
        """Ranges and the tissue minimum from *sel*, the patch definition from ``PATCH_DEFINITION`` (D-30)."""
        patch = PATCH_DEFINITION
        return cls(
            mpp_40x=sel.mpp_40x,
            mpp_20x=sel.mpp_20x,
            min_tissue_patches=sel.min_tissue_patches,
            target_mpp=patch.target_mpp,
            patch_size=patch.patch_px,
            min_tissue_fraction=patch.min_tissue_fraction,
            mpp_tolerance=patch.mpp_tolerance,
            max_patch_count=patch.max_patch_count,
            thumbnail_max_dimension=patch.thumbnail_max_dimension,
        )


@dataclass(frozen=True)
class QcRow:
    """What QC needs to know about one frozen-cohort slide (a row of the frame / ``selected_v1``)."""

    patient_id: str
    slide_id: str
    slide_ref: str
    gdc_file_id: str
    class_label: str
    site_id: str
    split: str
    fold: int | None
    md5sum: str
    file_size: int
    header_mpp: float | None
    header_mag_class: str | None
    #: ``origin`` of the selection row (``draw`` or ``reserve_replacement``); never read by a QC decision.
    origin: str = "draw"


@dataclass(frozen=True)
class QcRecord:
    """One ``slides_qc.csv`` row; the fields are exactly the D-43 columns in D-43 order."""

    patient_id: str
    slide_id: str
    gdc_file_id: str
    class_label: str
    site_id: str
    split: str
    fold: int | None
    md5_verified: bool
    open_ok: bool | None
    vendor: str | None
    level_count: int | None
    level0_width: int | None
    level0_height: int | None
    mpp_x: float | None
    mpp_y: float | None
    objective_power: int | float | None
    app_mag: int | float | None
    mag_class: str | None
    appmag_mpp_mismatch: bool | None
    header_mpp_delta: float | None
    scanner_id: str | None
    scan_year: int | None
    compression: str | None
    mirax_converted: bool | None
    tissue_fraction: float | None
    est_tissue_patches: int | None
    grid_candidates: int | None
    qc_status: str
    qc_reason: str | None
    qc_detail: str | None


#: ``(tissue_fraction, est_tissue_patches, grid_candidates)``.
TissueEstimate = tuple[float, int, int]


def qc_path_for(data_dir: Path, row: QcRow) -> Path:
    """The slide path of *row*: ``ensure_within(<data>/tcga_nsclc/slides, <data>/<slide_ref>)`` (D-13a, D-41).

    The only way QC builds a slide path; a ``..`` or symlinked component raises ``UnsafePathError``.
    """
    data_dir = Path(data_dir)
    return ensure_within(data_dir / "tcga_nsclc" / "slides", data_dir / row.slide_ref)


def estimate_tissue(
    osr: Any,
    width: int,
    height: int,
    downsamples: list[float],
    mpp_x: float,
    mpp_y: float,
    cfg: QcConfig,
) -> TissueEstimate:
    """Thumbnail -> tissue mask -> patch grid with the Phase 4 definition (D-42); every number is from *cfg*.

    May raise ``MppOutOfToleranceError`` or ``PatchCountLimitError`` (Phase 4); :func:`qc_slide` maps them.
    """
    thumb = read_thumbnail(osr, cfg.thumbnail_max_dimension)
    mask = detect_tissue(
        thumb, width, height, TissueDetectionConfig(thumbnail_max_dimension=cfg.thumbnail_max_dimension)
    )
    extraction = PatchExtractionConfig(
        output_width=cfg.patch_size,
        output_height=cfg.patch_size,
        resolution_mode=ExtractionResolutionMode.TARGET_MPP,
        target_mpp_x=cfg.target_mpp,
        target_mpp_y=cfg.target_mpp,
        min_tissue_fraction=cfg.min_tissue_fraction,
        max_patch_count=cfg.max_patch_count,
        mpp_tolerance=cfg.mpp_tolerance,
    )
    grid = generate_patch_grid(
        PatchGridConfig(extraction=extraction),
        width,
        height,
        downsamples,
        slide_mpp_x=mpp_x,
        slide_mpp_y=mpp_y,
        tissue_mask=mask,
    )
    return float(mask.tissue_fraction), int(grid.accepted_count), int(grid.total_candidates)


# --------------------------------------------------------------------------- helpers
def _number(text: object) -> int | float | None:
    """A finite number from an OpenSlide property string (``int`` when integral), else None."""
    if not isinstance(text, str):
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    if not math.isfinite(value):
        return None
    return int(value) if value == int(value) else value


def _mpp(text: object) -> float | None:
    """A finite, positive microns-per-pixel value from a property string, else None."""
    value = _number(text)
    if value is None or value <= 0:
        return None
    return float(value)


def _sidecar_vouches(sidecar: dict[str, Any] | None, row: QcRow) -> str | None:
    """None when the sidecar vouches for *row*, else the ``qc_detail`` code of the first problem."""
    if sidecar is None:
        return DETAIL_SIDECAR_MISSING
    md5 = sidecar.get("md5")
    size = sidecar.get("size")
    if (
        sidecar.get("gdc_file_id") == row.gdc_file_id
        and isinstance(md5, str)
        and md5.lower() == row.md5sum.lower()
        and isinstance(size, int)
        and not isinstance(size, bool)
        and size == row.file_size
    ):
        return None
    return DETAIL_SIDECAR_MD5


def _read_vouching_sidecar(path: Path) -> dict[str, Any] | None:
    sidecar_path = path.with_name(SIDECAR_NAME)
    if sidecar_path.is_symlink():
        return None
    return read_sidecar(sidecar_path)


class _Failure(Exception):
    """Internal control flow: the first failing check (never leaves :func:`qc_slide`)."""

    def __init__(self, reason: Reason, detail: str | None) -> None:
        super().__init__(reason.value)
        self.reason = reason
        self.detail = detail


def _record(row: QcRow, fields: dict[str, Any], failure: _Failure | None) -> QcRecord:
    values: dict[str, Any] = {
        "patient_id": row.patient_id,
        "slide_id": row.slide_id,
        "gdc_file_id": row.gdc_file_id,
        "class_label": row.class_label,
        "site_id": row.site_id,
        "split": row.split,
        "fold": row.fold,
        **fields,
        "qc_status": "pass" if failure is None else "fail",
        "qc_reason": None if failure is None else failure.reason.value,
        "qc_detail": None if failure is None else failure.detail,
    }
    return QcRecord(**{column: values.get(column) for column in SLIDES_QC_COLUMNS})


# --------------------------------------------------------------------------- the QC of one slide
def qc_slide(
    path: Path,
    row: QcRow,
    cfg: QcConfig,
    *,
    open_slide: Callable[[str], Any] = openslide.OpenSlide,
    rehash: bool = False,
    estimate: Callable[..., TissueEstimate] = estimate_tissue,
) -> QcRecord:
    """QC one downloaded slide into one :class:`QcRecord` (D-41).

    *path* must come from :func:`qc_path_for`.  The MD5 comes from the download sidecar (or from a
    fresh ``md5_file`` with ``rehash=True``); OpenSlide supplies the properties, the Aperio
    description is parsed with ``tiff_header.parse_aperio_description`` and the magnification class
    comes from ``tiff_header.classify_magnification`` with the *cfg* ranges.

    The checks run in a fixed order and the first failure sets ``qc_status="fail"`` with its D-10
    code: sidecar / rehash MD5 (``X_QC_MD5``), open error (``X_QC_OPEN``), no MPP (``X_QC_NO_MPP``),
    class other/unknown (``X_QC_MPP_RANGE``), class differing from ``row.header_mag_class``
    (``X_QC_MAG_MISMATCH``), ``MppOutOfToleranceError`` (``X_QC_MPP_RANGE``, detail ``mpp_tolerance``),
    ``PatchCountLimitError`` (``X_QC_GRID_CAP``, detail its ``limit_name``) and fewer than
    ``cfg.min_tissue_patches`` estimated tissue patches (``X_QC_TISSUE``).  Fields gathered before
    the failure stay filled; later ones are None.
    """
    path = Path(path)
    fields: dict[str, Any] = {"md5_verified": False}
    try:
        _check_md5(path, row, rehash, fields)
        osr = _open(open_slide, path, fields)
        try:
            _read_properties(osr, row, cfg, fields)
            _check_properties(row, fields)
            _estimate(osr, cfg, fields, estimate)
        except (openslide.OpenSlideError, OSError) as exc:
            fields["open_ok"] = False
            raise _Failure(Reason.X_QC_OPEN, type(exc).__name__) from exc
        finally:
            osr.close()
    except _Failure as failure:
        return _record(row, fields, failure)
    return _record(row, fields, None)


def _check_md5(path: Path, row: QcRow, rehash: bool, fields: dict[str, Any]) -> None:
    if rehash:
        try:
            actual = md5_file(path)
        except OSError as exc:
            raise _Failure(Reason.X_QC_OPEN, type(exc).__name__) from exc
        if actual.lower() != row.md5sum.lower():
            raise _Failure(Reason.X_QC_MD5, DETAIL_REHASH_MD5)
    else:
        problem = _sidecar_vouches(_read_vouching_sidecar(path), row)
        if problem is not None:
            raise _Failure(Reason.X_QC_MD5, problem)
    fields["md5_verified"] = True


def _open(open_slide: Callable[[str], Any], path: Path, fields: dict[str, Any]) -> Any:
    try:
        osr = open_slide(str(path))
    except (openslide.OpenSlideError, OSError) as exc:
        fields["open_ok"] = False
        raise _Failure(Reason.X_QC_OPEN, type(exc).__name__) from exc
    fields["open_ok"] = True
    return osr


def _read_properties(osr: Any, row: QcRow, cfg: QcConfig, fields: dict[str, Any]) -> None:
    props = osr.properties
    width, height = osr.dimensions
    mpp_x = _mpp(props.get(openslide.PROPERTY_NAME_MPP_X))
    mpp_y = _mpp(props.get(openslide.PROPERTY_NAME_MPP_Y))
    aperio = parse_aperio_description(props.get("tiff.ImageDescription"))
    app_mag = aperio.app_mag if aperio.app_mag is not None else _number(props.get("aperio.AppMag"))
    mag_class = classify_magnification(mpp_x, mpp_40x=cfg.mpp_40x, mpp_20x=cfg.mpp_20x)
    fields.update(
        vendor=props.get("openslide.vendor"),
        level_count=int(osr.level_count),
        level0_width=int(width),
        level0_height=int(height),
        mpp_x=mpp_x,
        mpp_y=mpp_y,
        objective_power=_number(props.get("openslide.objective-power")),
        app_mag=app_mag,
        mag_class=mag_class,
        appmag_mpp_mismatch=appmag_mpp_mismatch(app_mag, mag_class),
        header_mpp_delta=None if mpp_x is None or row.header_mpp is None else mpp_x - row.header_mpp,
        scanner_id=aperio.scanscope_id,
        scan_year=aperio.scan_year,
        compression=aperio.compression,
        mirax_converted=aperio.mirax_converted,
    )


def _check_properties(row: QcRow, fields: dict[str, Any]) -> None:
    """Checks 3-5 (no MPP, MPP range, magnification mismatch) on the gathered OpenSlide facts."""
    if fields["mpp_x"] is None or fields["mpp_y"] is None:
        raise _Failure(Reason.X_QC_NO_MPP, DETAIL_NO_MPP)
    if fields["mag_class"] not in ("40x", "20x"):
        raise _Failure(Reason.X_QC_MPP_RANGE, DETAIL_MPP_RANGE)
    if row.header_mag_class is not None and row.header_mag_class != fields["mag_class"]:
        raise _Failure(Reason.X_QC_MAG_MISMATCH, DETAIL_MAG_MISMATCH)


def _estimate(osr: Any, cfg: QcConfig, fields: dict[str, Any], estimate: Callable[..., TissueEstimate]) -> None:
    """Checks 6-8: the Phase 4 tolerance, the Phase 4 caps and the tissue minimum (RESEARCH C7)."""
    try:
        tissue_fraction, est_patches, candidates = estimate(
            osr,
            fields["level0_width"],
            fields["level0_height"],
            [float(d) for d in osr.level_downsamples],
            fields["mpp_x"],
            fields["mpp_y"],
            cfg,
        )
    except MppOutOfToleranceError as exc:
        raise _Failure(Reason.X_QC_MPP_RANGE, DETAIL_MPP_TOLERANCE) from exc
    except PatchCountLimitError as exc:
        raise _Failure(Reason.X_QC_GRID_CAP, exc.limit_name) from exc
    fields.update(tissue_fraction=tissue_fraction, est_tissue_patches=est_patches, grid_candidates=candidates)
    if est_patches < cfg.min_tissue_patches:
        raise _Failure(Reason.X_QC_TISSUE, DETAIL_TISSUE)


# --------------------------------------------------------------------------- slides_qc.csv
def slides_qc_csv_bytes(records: Iterable[QcRecord]) -> bytes:
    """The canonical D-43 CSV: D-43 columns, rows sorted by ``patient_id`` (then ``slide_id``), no timestamps."""
    ordered = sorted(records, key=lambda r: (r.patient_id, r.slide_id))
    return csv_bytes(SLIDES_QC_COLUMNS, [[getattr(r, column) for column in SLIDES_QC_COLUMNS] for r in ordered])


# --------------------------------------------------------------------------- contact sheet (D-44)
#: Grid of one contact-sheet page (``qc/contact_sheet_p{NN}.png``): 6 columns x 5 rows = 30 tiles.
CONTACT_SHEET_COLS = 6
CONTACT_SHEET_ROWS = 5
TILES_PER_PAGE = CONTACT_SHEET_COLS * CONTACT_SHEET_ROWS
#: Longest side of one tile in pixels (tiles are letter-boxed, never upscaled).
TILE_PX = 256
#: ``sheet_thumbnail`` refuses a pyramid level with more pixels than this (memory guard, CONTEXT discretion).
SHEET_PIXEL_BUDGET = 64_000_000

_SHEET_PAD = 8
_CAPTION_PX = 18
_SHEET_BACKGROUND = (210, 210, 210)
_CAPTION_COLOR = (0, 0, 0)
_CONTACT_SHEET_INDEX_COLUMNS = ("page", "tile", "slide_id")

#: ``qc/manual_review.csv`` columns (D-44); the file is human-owned (D-46).
MANUAL_REVIEW_COLUMNS = ("slide_id", "page", "tile", "decision", "detail")


def contact_sheet_order(slide_ids: Iterable[str]) -> list[str]:
    """Tile order of the blinded review: ``slide_id`` ascending, de-duplicated (D-44).

    ``slide_id`` is a sha256 prefix of the slide path, so the order does not follow class, site or
    patient; it must never be replaced by ``patient_id`` order (TSS code = class proxy, DATASET 3.2).
    """
    return sorted(set(slide_ids))


def caption_for(page: int, tile: int, slide_id: str) -> str:
    """The blinded caption ``p{NN}-{tile:02d} · {slide_id[6:14]}``: no class, barcode or site (D-44)."""
    return f"p{page:02d}-{tile:02d} \u00b7 {slide_id[6:14]}"


def _sheet_level(osr: Any, tile_px: int) -> int:
    """The level :func:`~wsi_ai.imaging.tissue_detection.read_thumbnail` reads for ``tile_px``: the smallest one >= tile_px."""
    width, height = osr.dimensions
    target = max(width, height) / tile_px
    best = 0
    for index, downsample in enumerate(osr.level_downsamples):
        if float(downsample) <= target:
            best = index
    return best


def sheet_thumbnail(osr: Any, tile_px: int = TILE_PX) -> np.ndarray:
    """An RGB thumbnail of at most ``tile_px`` pixels for the contact sheet, via ``read_thumbnail``.

    Memory guard: the pyramid level that would be decoded (the smallest one whose longest side is at
    least ``tile_px``, or the coarsest) must stay within :data:`SHEET_PIXEL_BUDGET` pixels, otherwise
    ``ValueError`` is raised before any pixel is read.  The message holds no path.
    """
    level = _sheet_level(osr, tile_px)
    level_w, level_h = osr.level_dimensions[level]
    if int(level_w) * int(level_h) > SHEET_PIXEL_BUDGET:
        raise ValueError("thumbnail level exceeds the contact-sheet pixel budget")
    return read_thumbnail(osr, tile_px)


@dataclass(frozen=True)
class ContactSheetPage:
    """One rendered page: its 1-based number, the PNG bytes and the ``(tile, slide_id)`` entries (1-based tiles)."""

    page: int
    png_bytes: bytes
    entries: tuple[tuple[int, str], ...]


def _tile_image(thumbnail: np.ndarray) -> Image.Image:
    array = np.asarray(thumbnail)
    if array.dtype != np.uint8 or array.ndim not in (2, 3) or array.size == 0:
        raise ValueError("a thumbnail must be a non-empty uint8 image array")
    image = Image.fromarray(array).convert("RGB")
    longest = max(image.size)
    if longest > TILE_PX:
        scale = TILE_PX / longest
        size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
        image = image.resize(size, Image.Resampling.LANCZOS)
    return image


def _render_page(page: int, tiles: Sequence[tuple[str, np.ndarray]]) -> ContactSheetPage:
    cell_w, cell_h = TILE_PX, TILE_PX + _CAPTION_PX
    canvas = Image.new(
        "RGB",
        (
            CONTACT_SHEET_COLS * (cell_w + _SHEET_PAD) + _SHEET_PAD,
            CONTACT_SHEET_ROWS * (cell_h + _SHEET_PAD) + _SHEET_PAD,
        ),
        _SHEET_BACKGROUND,
    )
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default()
    entries: list[tuple[int, str]] = []
    for index, (slide_id, thumbnail) in enumerate(tiles):
        tile = index + 1
        row, col = divmod(index, CONTACT_SHEET_COLS)
        x0 = _SHEET_PAD + col * (cell_w + _SHEET_PAD)
        y0 = _SHEET_PAD + row * (cell_h + _SHEET_PAD)
        image = _tile_image(thumbnail)
        canvas.paste(image, (x0 + (TILE_PX - image.width) // 2, y0 + (TILE_PX - image.height) // 2))
        draw.text((x0, y0 + TILE_PX + 3), caption_for(page, tile, slide_id), fill=_CAPTION_COLOR, font=font)
        entries.append((tile, slide_id))
    buffer = io.BytesIO()
    canvas.save(buffer, format="PNG", optimize=False, compress_level=6)
    return ContactSheetPage(page=page, png_bytes=buffer.getvalue(), entries=tuple(entries))


def render_contact_sheets(thumbnails: Mapping[str, np.ndarray]) -> list[ContactSheetPage]:
    """Blinded contact-sheet pages (30 tiles each, 6x5) of ``slide_id -> RGB thumbnail`` (D-44).

    The input holds nothing but the slide id and its pixels, so a caption or the order can never carry
    class, barcode or site.  Tiles are in ``slide_id`` order, letter-boxed to at most
    :data:`TILE_PX` pixels, the caption is under each tile and the PNG carries no metadata, so the
    bytes are identical across runs.  No thumbnails give no pages.
    """
    ordered = contact_sheet_order(thumbnails)
    return [
        _render_page(number, [(slide_id, thumbnails[slide_id]) for slide_id in ordered[start : start + TILES_PER_PAGE]])
        for number, start in enumerate(range(0, len(ordered), TILES_PER_PAGE), start=1)
    ]


def contact_sheet_index_bytes(pages: Iterable[ContactSheetPage]) -> bytes:
    """``qc/contact_sheet_index.csv`` (``page,tile,slide_id``), rows in page then tile order; no pages give the header only."""
    rows = [[page.page, tile, slide_id] for page in sorted(pages, key=lambda p: p.page) for tile, slide_id in page.entries]
    return csv_bytes(_CONTACT_SHEET_INDEX_COLUMNS, rows)


def ensure_manual_review_template(path: Path, pages: Iterable[ContactSheetPage]) -> bool:
    """Create ``qc/manual_review.csv`` with one empty-decision row per indexed slide, only when it is missing.

    Returns whether the file was created.  An existing file (or symlink) is never read, rewritten or
    reordered (D-44, D-46): the creation is an exclusive open, so even two racing runs cannot overwrite it.
    """
    path = Path(path)
    if path.exists() or path.is_symlink():
        return False
    rows = [
        [slide_id, page.page, tile, "", ""] for page in sorted(pages, key=lambda p: p.page) for tile, slide_id in page.entries
    ]
    data = csv_bytes(MANUAL_REVIEW_COLUMNS, rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        return False
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    return True


# --------------------------------------------------------------------------- manual review (D-44, D-46, D-48)
#: The decisions a reviewer may enter; an empty decision means "not decided yet".
MANUAL_DECISIONS = ("pass", "fail", "")
#: ``qc_detail`` of a manual failure: a short code, never the reviewer's text (D-57).
DETAIL_MANUAL = "manual_review"

#: ``slide_id -> (decision, detail)`` as read from ``qc/manual_review.csv``.
ManualReview = Mapping[str, tuple[str, str]]
#: ``slide_id -> (page, tile)`` as read from ``qc/contact_sheet_index.csv``.
ContactSheetIndex = Mapping[str, tuple[int, int]]


def _open_rows(path: Path) -> tuple[list[str], list[tuple[int, list[str]]]] | None:
    """``(header, [(line_number, cells)])`` of a CSV, or None when the file is missing.

    UTF-8 with an optional BOM (spreadsheets add one); blank lines are skipped; header names are
    stripped and lower-cased.  Errors name no content.
    """
    path = Path(path)
    if not path.is_file():
        return None
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("line 1: the file is not valid UTF-8") from exc
    reader = csv.reader(io.StringIO(text, newline=""))
    header = [cell.strip().lower() for cell in next(reader, [])]
    rows = [(reader.line_num, row) for row in reader if any(cell.strip() for cell in row)]
    return header, rows


def read_manual_review(path: Path) -> dict[str, tuple[str, str]]:
    """``slide_id -> (decision, detail)`` from ``qc/manual_review.csv``; a missing file gives ``{}``.

    Decisions are ``pass``, ``fail`` or empty (case-insensitive, whitespace stripped); a slide id must
    satisfy ``is_valid_slide_id`` and appear once.  Any bad row raises ``ValueError`` naming the line
    number only.  The file is only read, never written (D-46).
    """
    opened = _open_rows(path)
    if opened is None:
        return {}
    header, rows = opened
    if "slide_id" not in header or "decision" not in header:
        raise ValueError("line 1: the header needs slide_id and decision columns")
    col = {name: header.index(name) for name in ("slide_id", "decision", "detail") if name in header}

    def cell(row: list[str], name: str) -> str:
        position = col.get(name)
        return row[position].strip() if position is not None and position < len(row) else ""

    review: dict[str, tuple[str, str]] = {}
    for line, row in rows:
        slide_id = cell(row, "slide_id")
        decision = cell(row, "decision").lower()
        if not is_valid_slide_id(slide_id):
            raise ValueError(f"line {line}: not a valid slide_id")
        if decision not in MANUAL_DECISIONS:
            raise ValueError(f"line {line}: decision must be pass, fail or empty")
        if slide_id in review:
            raise ValueError(f"line {line}: slide_id appears more than once")
        review[slide_id] = (decision, cell(row, "detail"))
    return review


def apply_manual_review(records: Iterable[QcRecord], review: ManualReview) -> list[QcRecord]:
    """Records with every manual ``fail`` on a still-passing slide turned into ``X_QC_MANUAL`` (D-46).

    An earlier automatic failure keeps its own code; ``qc_detail`` is the short code ``manual_review``
    and the reviewer's free text stays in ``manual_review.csv`` (and later in ``qc_failures.csv``),
    never in ``slides_qc.csv``.  Input records are not mutated and the order is kept.
    """
    out: list[QcRecord] = []
    for record in records:
        decision = review.get(record.slide_id, ("", ""))[0]
        if decision == "fail" and record.qc_status == "pass":
            record = replace(record, qc_status="fail", qc_reason=Reason.X_QC_MANUAL.value, qc_detail=DETAIL_MANUAL)
        out.append(record)
    return out


def read_contact_sheet_index(path: Path) -> dict[str, tuple[int, int]]:
    """``slide_id -> (page, tile)`` from ``qc/contact_sheet_index.csv``; a missing file gives ``{}`` (D-48)."""
    opened = _open_rows(path)
    if opened is None:
        return {}
    header, rows = opened
    if not set(_CONTACT_SHEET_INDEX_COLUMNS) <= set(header):
        raise ValueError("line 1: the header needs page, tile and slide_id columns")
    position = {name: header.index(name) for name in _CONTACT_SHEET_INDEX_COLUMNS}
    index: dict[str, tuple[int, int]] = {}
    for line, row in rows:
        try:
            page, tile = (int(row[position[name]].strip()) for name in ("page", "tile"))
            slide_id = row[position["slide_id"]].strip()
        except (ValueError, IndexError) as exc:
            raise ValueError(f"line {line}: page and tile must be integers") from exc
        if not is_valid_slide_id(slide_id):
            raise ValueError(f"line {line}: not a valid slide_id")
        index[slide_id] = (page, tile)
    return index


def manual_review_missing_bytes(selected_slide_ids: Iterable[str], review: ManualReview, index: ContactSheetIndex) -> bytes:
    """Tool-owned ``qc/manual_review_missing.csv``: one empty-decision row per selected slide without a review row.

    Same columns as ``manual_review.csv``, sorted by ``slide_id``; ``page``/``tile`` come from the
    current *index* and are blank when the slide is not indexed.  A row here is never a decision (the
    reviewer copies it into ``manual_review.csv`` by hand), and ``manual_review.csv`` is not touched.
    """
    rows = []
    for slide_id in sorted(set(selected_slide_ids)):
        if slide_id in review:
            continue
        page, tile = index.get(slide_id, (None, None))
        rows.append([slide_id, page, tile, "", ""])
    return csv_bytes(MANUAL_REVIEW_COLUMNS, rows)


def unreviewed(review: ManualReview, selected_slide_ids: Iterable[str], index: ContactSheetIndex) -> int:
    """Selected slides not yet reviewed: absent from *index* or without a ``pass``/``fail`` decision (D-48).

    Iterates *selected_slide_ids*, never *index*: a missing or stale index (no ``--contact-sheet`` run,
    replacements not yet shown) therefore counts every unshown slide as unreviewed, and a decision for
    a slide that is no longer selected is ignored.
    """
    return sum(
        1
        for slide_id in set(selected_slide_ids)
        if slide_id not in index or review.get(slide_id, ("", ""))[0] not in ("pass", "fail")
    )


# --------------------------------------------------------------------------- confounders (D-45)
#: The batch attributes tabulated by class (D-45), in report order.
CONFOUNDER_ATTRIBUTES = (
    "scanner_id",
    "mag_class",
    "compression",
    "scan_year",
    "vendor",
    "appmag_mpp_mismatch",
    "mirax_converted",
)
#: A level at least this large that occurs in one class only raises ``class_exclusive_level``.
CLASS_EXCLUSIVE_MIN_N = 5
_PARTITIONS = ("all", "dev", "test")
_BASE_CLASSES = ("LUAD", "LUSC")


def _level(value: object) -> str:
    """The table label of an attribute value: ``unknown`` for None, ``true``/``false`` for flags."""
    if value is None:
        return "unknown"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _in_partition(record: QcRecord, partition: str) -> bool:
    if partition == "all":
        return True
    return (record.split == "test") == (partition == "test")


def confounder_tables(records: Iterable[QcRecord]) -> dict[str, Any]:
    """Descriptive class x attribute counts for ``all``, ``dev`` (split != test) and ``test`` (D-45).

    ``{partition: {attribute: {level: {class: n}}}, "qc_outcome": {partition: {class: {"pass": n, "fail": n}}},
    "warnings": [...]}``; levels are sorted text (``unknown`` for None) and every level lists every
    class.  There are no p-values.  A warning ``{"kind": "class_exclusive_level", "attribute", "level",
    "class", "n"}`` is raised on the ``all`` partition for each level with ``n >= 5`` occurring in one
    class only.  QC failures are counted like passes; ``qc_outcome`` shows the pass/fail split.
    """
    items = list(records)
    classes = sorted({r.class_label for r in items} | set(_BASE_CLASSES)) if items else []
    tables: dict[str, Any] = {}
    outcome: dict[str, Any] = {}
    for partition in _PARTITIONS:
        members = [r for r in items if _in_partition(r, partition)]
        attributes: dict[str, dict[str, dict[str, int]]] = {}
        for attribute in CONFOUNDER_ATTRIBUTES:
            counts: dict[str, dict[str, int]] = {}
            for record in members:
                row = counts.setdefault(_level(getattr(record, attribute)), dict.fromkeys(classes, 0))
                row[record.class_label] += 1
            attributes[attribute] = {level: counts[level] for level in sorted(counts)}
        tables[partition] = attributes
        outcome[partition] = (
            {
                label: {
                    status: sum(1 for r in members if r.class_label == label and r.qc_status == status)
                    for status in ("pass", "fail")
                }
                for label in classes
            }
            if members
            else {}
        )
    warnings = []
    for attribute in CONFOUNDER_ATTRIBUTES:
        for level, row in tables["all"][attribute].items():
            present = [label for label in classes if row[label] > 0]
            total = sum(row.values())
            if len(present) == 1 and total >= CLASS_EXCLUSIVE_MIN_N:
                warnings.append(
                    {"kind": "class_exclusive_level", "attribute": attribute, "level": level, "class": present[0], "n": total}
                )
    tables["qc_outcome"] = outcome
    tables["warnings"] = warnings
    return tables


def confounders_json_bytes(tables: Mapping[str, Any]) -> bytes:
    """``qc/confounders_v1.json``: the tables as canonical JSON bytes (sorted keys, no timestamps)."""
    return canonical_json_bytes(tables)


def _md_cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def _md_table(first: str, columns: Sequence[str], rows: Mapping[str, Mapping[str, Any]]) -> list[str]:
    if not rows:
        return ["_no records_", ""]
    lines = [
        "| " + " | ".join([first, *columns, "total"]) + " |",
        "|" + "---|" * (len(columns) + 2),
    ]
    for level, row in rows.items():
        counts = [row.get(column, 0) for column in columns]
        total = sum(c for c in counts if isinstance(c, int))
        lines.append("| " + " | ".join(_md_cell(v) for v in [level, *counts, total]) + " |")
    return [*lines, ""]


def _md_header_summary(summary: Mapping[str, Any]) -> list[str]:
    lines = ["## Header summary (frame, D-18)", ""]
    for name, table in summary.items():
        lines += [f"### {name}", ""]
        if isinstance(table, Mapping) and table and all(isinstance(v, Mapping) for v in table.values()):
            columns = sorted({str(k) for row in table.values() for k in row})
            lines += _md_table("level", columns, {str(k): v for k, v in table.items()})
        elif isinstance(table, Mapping):
            lines += ["| key | value |", "|---|---|", *(f"| {_md_cell(k)} | {_md_cell(v)} |" for k, v in table.items()), ""]
        else:
            lines += [_md_cell(table), ""]
    return lines


def confounders_markdown(tables: Mapping[str, Any], header_summary: Mapping[str, Any] | None = None) -> str:
    """``qc/confounders_v1.md``: the same tables as readable markdown, plus the D-18 header-summary tables when given."""
    lines = ["# QC confounders", "", "Descriptive counts of QC records by class; no inference is made from them.", ""]
    warnings = tables.get("warnings", [])
    lines += ["## Warnings", ""]
    if warnings:
        lines += [
            f"- `{w['kind']}`: {w['attribute']} = {w['level']} occurs in {w['class']} only (n = {w['n']})" for w in warnings
        ]
    else:
        lines += ["None."]
    lines.append("")
    for partition in _PARTITIONS:
        lines += [f"## Partition: {partition}", ""]
        for attribute in CONFOUNDER_ATTRIBUTES:
            rows = tables.get(partition, {}).get(attribute, {})
            columns = sorted({label for row in rows.values() for label in row})
            lines += [f"### {partition}: {attribute}", "", *_md_table("level", columns, rows)]
    lines += ["## QC outcome by class", ""]
    for partition in _PARTITIONS:
        rows = tables.get("qc_outcome", {}).get(partition, {})
        lines += [f"### {partition}: qc_status", "", *_md_table("class", ["pass", "fail"], rows)]
    if header_summary:
        lines += _md_header_summary(header_summary)
    return "\n".join(lines).rstrip("\n") + "\n"


# --------------------------------------------------------------------------- the QC run (D-48)
#: File names below ``<root>/qc/`` of the QC tool (``qc_slides.py``); every one is git-ignored output.
SLIDES_QC_NAME = "slides_qc.csv"
RECORDS_LOG_NAME = "qc_records.jsonl"
RUN_NAME = "qc_run_v1.json"
FINAL_NAME = "qc_final_v1.json"
MANUAL_REVIEW_NAME = "manual_review.csv"
MANUAL_REVIEW_MISSING_NAME = "manual_review_missing.csv"
CONTACT_SHEET_INDEX_NAME = "contact_sheet_index.csv"
EXTERNAL_FAILURES_NAME = "external_failures.csv"
CONFOUNDERS_JSON_NAME = "confounders_v1.json"
CONFOUNDERS_MD_NAME = "confounders_v1.md"


def contact_sheet_page_name(page: int) -> str:
    """``contact_sheet_p{NN}.png`` of the 1-based *page*."""
    return f"contact_sheet_p{page:02d}.png"


def _optional(text: object, cast: Callable[[str], Any]) -> Any:
    value = str(text if text is not None else "").strip()
    return cast(value) if value else None


def qc_rows_from_selection(
    label_rows: Iterable[Mapping[str, str]], selection_rows: Iterable[Mapping[str, str]]
) -> list[QcRow]:
    """The QC input rows of the selected cohort: label CSV rows joined to ``selection_v1.csv`` on ``gdc_file_id``.

    The label CSV (D-28) supplies ``slide_id``, ``slide_ref``, the class, site, split, fold, md5 and size; the
    selection CSV (D-27) supplies ``header_mpp``, ``mag_class`` (the header-stage class) and ``origin``.  Rows keep
    the label order.  A label row without a selection row, a repeated file id or a patient that differs between the
    two files is a ``ValueError`` (the manifests of one draw always agree); messages carry counts only.
    """
    by_file: dict[str, Mapping[str, str]] = {}
    for row in selection_rows:
        file_id = row["gdc_file_id"]
        if file_id in by_file:
            raise ValueError("selection_v1.csv repeats a gdc_file_id")
        by_file[file_id] = row
    rows: list[QcRow] = []
    seen: set[str] = set()
    for label in label_rows:
        file_id = label["gdc_file_id"]
        chosen = by_file.get(file_id)
        if chosen is None or file_id in seen:
            raise ValueError("the label CSV and selection_v1.csv do not describe the same files")
        if chosen["patient_id"] != label["patient_id"]:
            raise ValueError("the label CSV and selection_v1.csv disagree about a patient")
        seen.add(file_id)
        rows.append(
            QcRow(
                patient_id=label["patient_id"],
                slide_id=label["slide_id"],
                slide_ref=label["slide_ref"],
                gdc_file_id=file_id,
                class_label=label["class_label"],
                site_id=label["site_id"],
                split=label["split"],
                fold=_optional(label.get("fold"), int),
                md5sum=label["md5sum"],
                file_size=int(label["file_size"]),
                header_mpp=_optional(chosen.get("header_mpp"), float),
                header_mag_class=_optional(chosen.get("mag_class"), str),
                origin=(chosen.get("origin") or "draw").strip() or "draw",
            )
        )
    if len(seen) != len(by_file):
        raise ValueError("the label CSV and selection_v1.csv do not describe the same files")
    return rows


# --- the append-only working log ------------------------------------------------------------------
def _record_line(record: QcRecord) -> bytes:
    """One JSON line (sorted keys, ASCII, no NaN) ending with a newline; written with a single ``write``."""
    text = json.dumps(dataclasses.asdict(record), sort_keys=True, separators=(",", ":"), allow_nan=False)
    return (text + "\n").encode("utf-8")


def _record_from_object(obj: object, line: int) -> QcRecord:
    if not isinstance(obj, dict) or set(obj) != set(SLIDES_QC_COLUMNS):
        raise ValueError(f"line {line}: not a QC record")
    record = QcRecord(**obj)
    if record.qc_status not in ("pass", "fail") or not is_valid_slide_id(record.slide_id):
        raise ValueError(f"line {line}: not a QC record")
    return record


def read_records_log(path: Path) -> list[QcRecord]:
    """Every record of ``qc/qc_records.jsonl`` in log order, including slides that are no longer selected.

    A missing file gives ``[]``.  A line that is not valid JSON is the torn tail of an interrupted write and is
    skipped; a valid JSON line that is not a QC record raises ``ValueError`` naming the line number only.  The file
    is only read here.
    """
    path = Path(path)
    if not path.is_file():
        return []
    records: list[QcRecord] = []
    for number, raw in enumerate(path.read_bytes().split(b"\n"), start=1):
        if not raw.strip():
            continue
        try:
            obj = json.loads(raw)
        except ValueError:
            continue
        records.append(_record_from_object(obj, number))
    return records


def _terminate_torn_tail(path: Path) -> None:
    """Start a fresh line when an interrupted run left a final line without its newline (append mode only)."""
    if not path.is_file() or path.stat().st_size == 0:
        return
    with open(path, "rb") as handle:
        handle.seek(-1, os.SEEK_END)
        torn = handle.read(1) != b"\n"
    if torn:
        with open(path, "ab") as handle:
            handle.write(b"\n")
            handle.flush()
            os.fsync(handle.fileno())


def _append_record(path: Path, record: QcRecord) -> None:
    """Append one record durably; the log is opened in append mode only and is never truncated or rewritten."""
    with open(path, "ab") as handle:
        handle.write(_record_line(record))
        handle.flush()
        os.fsync(handle.fileno())


# --- what is on disk ------------------------------------------------------------------------------
def slide_present(data_dir: Path, row: QcRow) -> bool:
    """True when the slide file and its download sidecar exist: the slide is ready for QC (not pending)."""
    path = qc_path_for(data_dir, row)
    return path.is_file() and not path.is_symlink() and _read_vouching_sidecar(path) is not None


def slide_verified(data_dir: Path, row: QcRow) -> bool:
    """True when the slide is on disk and its sidecar vouches for exactly this row's id, md5 and size (D-41)."""
    path = qc_path_for(data_dir, row)
    if not path.is_file() or path.is_symlink():
        return False
    return _sidecar_vouches(_read_vouching_sidecar(path), row) is None


def pending_rows(data_dir: Path, rows: Iterable[QcRow]) -> list[QcRow]:
    """The rows whose slide is not on disk with a sidecar yet; :func:`run_qc` skips them."""
    return [row for row in rows if not slide_present(data_dir, row)]


def _refreshed(record: QcRecord, row: QcRow) -> QcRecord:
    """A logged record with the *current* identity columns of *row* (the QC facts are never recomputed)."""
    return replace(
        record,
        patient_id=row.patient_id,
        slide_id=row.slide_id,
        class_label=row.class_label,
        site_id=row.site_id,
        split=row.split,
        fold=row.fold,
    )


def run_qc(
    data_dir: Path,
    rows: Iterable[QcRow],
    cfg: QcConfig,
    *,
    records_log: Path,
    only_new: bool = False,
    rehash: bool = False,
    workers: int = 1,
    open_slide: Callable[[str], Any] = openslide.OpenSlide,
    timings: dict[str, float] | None = None,
) -> list[QcRecord]:
    """QC every row whose slide is on disk; each record is appended to *records_log* as the slide finishes (D-48).

    Rows whose slide is not on disk with its sidecar are skipped and reported by :func:`pending_rows`.  With
    ``only_new`` a row that already has a logged record keeps its latest one (identity columns refreshed from the
    row) and its slide is not opened again; otherwise every present slide is QC'd again and a further record is
    appended -- earlier lines are never changed, so the log stays the failure history.  Returns one record per
    present row in row order.  An interruption (``KeyboardInterrupt``) leaves every finished slide in the log.
    *workers* > 1 QCs slides on a thread pool (the log order is then completion order); *timings*, when given,
    receives ``gdc_file_id -> seconds`` for each slide QC'd by this call.
    """
    if workers < 1:
        raise ValueError("workers must be at least 1")
    data_dir, records_log = Path(data_dir), Path(records_log)
    rows = list(rows)
    logged: dict[str, QcRecord] = {}
    for record in read_records_log(records_log):
        logged[record.gdc_file_id] = record
    records_log.parent.mkdir(parents=True, exist_ok=True)
    _terminate_torn_tail(records_log)

    done: dict[str, QcRecord] = {}
    todo: list[tuple[QcRow, Path]] = []
    for row in rows:
        if not slide_present(data_dir, row):
            continue
        if only_new and row.gdc_file_id in logged:
            done[row.gdc_file_id] = _refreshed(logged[row.gdc_file_id], row)
        else:
            todo.append((row, qc_path_for(data_dir, row)))

    lock = threading.Lock()

    def work(item: tuple[QcRow, Path]) -> None:
        row, path = item
        started = time.monotonic()
        record = qc_slide(path, row, cfg, open_slide=open_slide, rehash=rehash)
        elapsed = time.monotonic() - started
        with lock:
            _append_record(records_log, record)
            done[row.gdc_file_id] = record
            if timings is not None:
                timings[row.gdc_file_id] = elapsed

    if workers == 1:
        for item in todo:
            work(item)
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for future in [pool.submit(work, item) for item in todo]:
                future.result()
    return [done[row.gdc_file_id] for row in rows if row.gdc_file_id in done]


def collect_thumbnails(
    data_dir: Path, rows: Iterable[QcRow], *, open_slide: Callable[[str], Any] = openslide.OpenSlide
) -> dict[str, np.ndarray]:
    """``slide_id -> thumbnail`` of every row whose slide can be opened; others are left off the contact sheet.

    A slide that is missing, unreadable or over the :data:`SHEET_PIXEL_BUDGET` simply does not appear (and so counts
    as unreviewed in :func:`finalize_qc`); nothing about the failure is recorded here.
    """
    thumbnails: dict[str, np.ndarray] = {}
    for row in rows:
        if not slide_present(data_dir, row):
            continue
        try:
            osr = open_slide(str(qc_path_for(data_dir, row)))
        except (openslide.OpenSlideError, OSError):
            continue
        try:
            thumbnails[row.slide_id] = sheet_thumbnail(osr)
        except (openslide.OpenSlideError, OSError, ValueError):
            continue
        finally:
            osr.close()
    return thumbnails


def latest_records(records: Iterable[QcRecord]) -> dict[str, QcRecord]:
    """``gdc_file_id -> its last record in log order``."""
    latest: dict[str, QcRecord] = {}
    for record in records:
        latest[record.gdc_file_id] = record
    return latest


def finalize_qc(
    *,
    selected: Sequence[QcRow],
    records: Iterable[QcRecord],
    review: ManualReview,
    index: ContactSheetIndex,
    data_dir: Path,
    reported_failures: Collection[str] = (),
) -> dict[str, Any]:
    """The D-48 completion check of the selected cohort: ``{status, selected, verified, qc_pass, pending_replacements, unreviewed}``.

    ``status`` is ``complete`` only when the selection is not empty, every selected slide is verified on disk
    (:func:`slide_verified`), every selected slide's latest record -- with the manual ``fail`` decisions applied --
    is a pass and the file is not in *reported_failures* (the ``gdc_file_id`` set of ``qc/qc_failures.csv``: a
    reported failure that ``draw --qc-failures`` has not yet replaced is never "QC-passed"), ``unreviewed == 0`` and
    no replacement is left undownloaded; otherwise ``incomplete``.  ``unreviewed`` is :func:`unreviewed` over every
    selected slide and the on-disk contact-sheet *index* (a missing index or review file counts them all, a
    replacement absent from a stale index counts, and the count never comes from the index alone).
    ``pending_replacements`` counts selected rows with origin ``reserve_replacement`` that are not verified on disk.
    """
    rows = list(selected)
    latest = latest_records(records)
    current = apply_manual_review([latest[row.gdc_file_id] for row in rows if row.gdc_file_id in latest], review)
    status_of = {record.gdc_file_id: record.qc_status for record in current}
    verified = {row.gdc_file_id for row in rows if slide_verified(data_dir, row)}
    reported = set(reported_failures)
    qc_pass = sum(
        1
        for row in rows
        if row.gdc_file_id in verified and status_of.get(row.gdc_file_id) == "pass" and row.gdc_file_id not in reported
    )
    pending = sum(1 for row in rows if row.origin == ORIGIN_REPLACEMENT and row.gdc_file_id not in verified)
    missing_review = unreviewed(review, [row.slide_id for row in rows], index)
    complete = bool(rows) and len(verified) == len(rows) and qc_pass == len(rows) and missing_review == 0 and pending == 0
    return {
        "status": "complete" if complete else "incomplete",
        "selected": len(rows),
        "verified": len(verified),
        "qc_pass": qc_pass,
        "pending_replacements": pending,
        "unreviewed": missing_review,
    }
