"""Slide QC and the canonical ``slides_qc.csv`` (Phase 6, 06-03, D-41..D-43).

Everything here is SYNTHETIC: the slides are seeded-noise Aperio-style TIFFs written under a
tmp ``data_dir`` with a matching ``.verified.json`` sidecar, read by the real OpenSlide.  The tests
verify software behaviour; they say nothing about the real cohort.  Nothing touches GDC or the real
``data/raw`` directory.
"""

from __future__ import annotations

import dataclasses
import hashlib
import io
import json
import re
import shutil
from collections.abc import Callable
from pathlib import Path

import numpy as np
import openslide
import pytest
from aperio_fixtures import APERIO_DESC_20X, APERIO_DESC_JPEG_40X, file_reader, make_generic_tiff
from PIL import Image
from wsi_ai.datasets import tcga_nsclc
from wsi_ai.datasets.download import SIDECAR_NAME
from wsi_ai.datasets.slide_qc import (
    CONFOUNDER_ATTRIBUTES,
    MANUAL_REVIEW_COLUMNS,
    SLIDES_QC_COLUMNS,
    TILE_PX,
    TILES_PER_PAGE,
    QcConfig,
    QcRecord,
    QcRow,
    apply_manual_review,
    caption_for,
    confounder_tables,
    confounders_json_bytes,
    confounders_markdown,
    contact_sheet_index_bytes,
    contact_sheet_order,
    ensure_manual_review_template,
    finalize_qc,
    manual_review_missing_bytes,
    pending_rows,
    qc_path_for,
    qc_rows_from_selection,
    qc_slide,
    read_contact_sheet_index,
    read_manual_review,
    read_records_log,
    render_contact_sheets,
    run_qc,
    sheet_thumbnail,
    slides_qc_csv_bytes,
    unreviewed,
)
from wsi_ai.datasets.tcga_nsclc import Reason, SelectionConfig
from wsi_ai.datasets.tiff_header import header_record, parse_aperio_description, read_tiff_header
from wsi_ai.imaging.patch_extraction import MppOutOfToleranceError, PatchCountLimitError
from wsi_ai.slide_identity import compute_slide_id

GDC_FILE_ID = "11111111-2222-4333-8444-555555555555"
FILE_NAME = "SYNTH-QC-0001.svs"
SLIDE_REF = f"{tcga_nsclc.SLIDES_REF_PREFIX}/{GDC_FILE_ID}/{FILE_NAME}"


def _row(path: Path | None = None, **overrides: object) -> QcRow:
    """A QcRow whose md5/size are those of ``path`` (when given)."""
    md5, size = ("0" * 32, 0)
    if path is not None:
        data = path.read_bytes()
        md5, size = hashlib.md5(data, usedforsecurity=False).hexdigest(), len(data)
    values: dict[str, object] = {
        "patient_id": "TCGA-XX-0001",
        "slide_id": "slide_" + "a" * 16,
        "slide_ref": SLIDE_REF,
        "gdc_file_id": GDC_FILE_ID,
        "class_label": "LUAD",
        "site_id": "synth_site",
        "split": "dev",
        "fold": 1,
        "md5sum": md5,
        "file_size": size,
        "header_mpp": 0.252,
        "header_mag_class": "40x",
    }
    values.update(overrides)
    return QcRow(**values)  # type: ignore[arg-type]


def _write_sidecar(path: Path, row: QcRow, **overrides: object) -> None:
    payload = {
        "gdc_file_id": row.gdc_file_id,
        "file_name": path.name,
        "md5": row.md5sum,
        "size": row.file_size,
        "gdc_data_release": "46.0",
        "verified_at": "2026-10-12T00:00:00Z",
        "downloader": "download/1",
    }
    payload.update(overrides)
    path.with_name(SIDECAR_NAME).write_text(json.dumps(payload), encoding="utf-8")


@pytest.fixture
def slide_dir(tmp_path: Path) -> Path:
    """``<data_dir>/tcga_nsclc/slides/<uuid>``; returns the data dir."""
    data_dir = tmp_path / "raw"
    (data_dir / "tcga_nsclc" / "slides" / GDC_FILE_ID).mkdir(parents=True)
    return data_dir


def write_aperio_tiff(
    path: Path, *, description: str = APERIO_DESC_JPEG_40X, base: int = 1024, white: bool = False, seed: int = 0
) -> Path:
    """An uncompressed tiled two-level TIFF with an Aperio first-IFD description (RESEARCH Pattern 7).

    ``aperio_fixtures.make_aperio_tiff`` writes unstructured noise, which averages to gray in the
    thumbnail and reads as background; QC needs saturated, blocky "tissue" (as in
    ``conftest.make_textured_tiff``) or, with ``white=True``, an empty slide.
    """
    import tifffile

    if white:
        arr = np.full((base, base, 3), 255, dtype=np.uint8)
    else:
        rng = np.random.default_rng(seed)
        blocks = rng.integers(0, 256, size=(base // 32, base // 32, 3), dtype=np.uint8)
        arr = np.kron(blocks, np.ones((32, 32, 1), dtype=np.uint8))
        noise = rng.integers(0, 24, size=arr.shape, dtype=np.uint8)
        arr = np.clip(arr.astype(np.int16) + noise, 0, 255).astype(np.uint8)
    with tifffile.TiffWriter(str(path)) as tif:
        tif.write(arr, photometric="rgb", tile=(256, 256), description=description, metadata=None)
        tif.write(
            arr[::2, ::2, :],
            photometric="rgb",
            tile=(256, 256),
            subfiletype=1,
            description="Aperio Image Library v12.0.11 \r\nSYNTHETIC level",
            metadata=None,
        )
    return path


def _place_file(data_dir: Path, make: Callable[[Path], object], **row_overrides: object) -> tuple[Path, QcRow]:
    """``make(path)`` writes the file at its final path; a matching sidecar is written; returns (path, row)."""
    path = data_dir / SLIDE_REF
    make(path)
    row = _row(path, **row_overrides)
    _write_sidecar(path, row)
    return path, row


def _place_slide(data_dir: Path, **tiff_kwargs: object) -> tuple[Path, QcRow]:
    """A synthetic Aperio slide at its final path with a matching sidecar; returns (path, row)."""
    return _place_file(data_dir, lambda path: write_aperio_tiff(path, **tiff_kwargs))  # type: ignore[arg-type]


def _cfg(**selection: object) -> QcConfig:
    return QcConfig.from_selection(SelectionConfig(min_tissue_patches=1, **selection))  # type: ignore[arg-type]


# --------------------------------------------------------------------------- tracer (Task 1)
def test_qc_pass_from_properties(slide_dir: Path) -> None:
    _, row = _place_slide(slide_dir, description=APERIO_DESC_JPEG_40X)
    path = qc_path_for(slide_dir, row)

    record = qc_slide(path, row, _cfg())

    assert record.qc_status == "pass"
    assert record.qc_reason is None and record.qc_detail is None
    assert record.vendor == "aperio"
    assert record.mpp_x == pytest.approx(0.252)
    assert record.mag_class == "40x"
    assert record.compression == "JPEG"
    assert record.md5_verified is True and record.open_ok is True
    assert record.est_tissue_patches is not None and record.est_tissue_patches >= 1
    assert record.level0_width == 1024 and record.level0_height == 1024
    assert record.level_count == 2
    assert record.appmag_mpp_mismatch is False
    assert record.header_mpp_delta == pytest.approx(0.0)
    assert record.scanner_id == "SSZ001"
    assert record.scan_year == 2013


def test_qc_path_for_stays_inside_the_slides_root(slide_dir: Path) -> None:
    from wsi_ai.datasets.errors import UnsafePathError

    _, row = _place_slide(slide_dir)
    assert qc_path_for(slide_dir, row) == (slide_dir / SLIDE_REF).resolve()
    with pytest.raises(UnsafePathError):
        qc_path_for(slide_dir, dataclasses.replace(row, slide_ref="tcga_nsclc/slides/../../escape.svs"))


def test_qc_config_from_selection_has_no_own_defaults() -> None:
    for field in dataclasses.fields(QcConfig):
        assert field.default is dataclasses.MISSING, field.name
        assert field.default_factory is dataclasses.MISSING, field.name

    sel = SelectionConfig()
    cfg = QcConfig.from_selection(sel)
    patch = tcga_nsclc.PATCH_DEFINITION
    assert (cfg.mpp_40x, cfg.mpp_20x, cfg.min_tissue_patches) == (sel.mpp_40x, sel.mpp_20x, sel.min_tissue_patches)
    assert cfg.target_mpp == patch.target_mpp
    assert cfg.patch_size == patch.patch_px
    assert cfg.min_tissue_fraction == patch.min_tissue_fraction
    assert cfg.mpp_tolerance == patch.mpp_tolerance
    assert cfg.max_patch_count == patch.max_patch_count
    assert cfg.thumbnail_max_dimension == patch.thumbnail_max_dimension

    custom = QcConfig.from_selection(SelectionConfig(mpp_40x=(0.2, 0.24), min_tissue_patches=7))
    assert custom.mpp_40x == (0.2, 0.24) and custom.min_tissue_patches == 7


def _synthetic_record(patient_id: str, slide_id: str, **overrides: object) -> QcRecord:
    values: dict[str, object] = {name: None for name in SLIDES_QC_COLUMNS}
    values.update(
        patient_id=patient_id,
        slide_id=slide_id,
        gdc_file_id=GDC_FILE_ID,
        class_label="LUSC",
        site_id="synth_site",
        split="dev",
        fold=2,
        md5_verified=True,
        open_ok=True,
        mpp_x=0.252,
        qc_status="pass",
    )
    values.update(overrides)
    return QcRecord(**values)  # type: ignore[arg-type]


def test_slides_qc_csv_columns_canonical_no_timestamps(slide_dir: Path) -> None:
    _, row = _place_slide(slide_dir)
    real = qc_slide(qc_path_for(slide_dir, row), row, _cfg())
    records = [
        _synthetic_record("TCGA-ZZ-0003", "slide_c"),
        real,
        _synthetic_record("TCGA-AA-0002", "slide_b"),
    ]

    first = slides_qc_csv_bytes(records)
    second = slides_qc_csv_bytes(list(reversed(records)))

    assert first == second
    assert tuple(f.name for f in dataclasses.fields(QcRecord)) == SLIDES_QC_COLUMNS
    text = first.decode("utf-8")
    assert "\r" not in text and text.endswith("\n")
    lines = text.splitlines()
    assert lines[0].split(",") == list(SLIDES_QC_COLUMNS)
    assert [line.split(",")[0] for line in lines[1:]] == ["TCGA-AA-0002", "TCGA-XX-0001", "TCGA-ZZ-0003"]
    assert "verified_at" not in text and "T00:00" not in text


# --------------------------------------------------------------------------- failure checks (Task 2)
def _qc(slide_dir: Path, row: QcRow, cfg: QcConfig | None = None, **kwargs: object) -> QcRecord:
    return qc_slide(qc_path_for(slide_dir, row), row, cfg or _cfg(), **kwargs)  # type: ignore[arg-type]


def test_qc_no_mpp(slide_dir: Path) -> None:
    path, row = _place_file(slide_dir, make_generic_tiff, header_mpp=None, header_mag_class=None)

    record = _qc(slide_dir, row)

    assert record.qc_status == "fail" and record.qc_reason == Reason.X_QC_NO_MPP.value
    assert record.open_ok is True and record.mpp_x is None
    assert record.mag_class == "unknown"
    assert record.est_tissue_patches is None and record.tissue_fraction is None and record.grid_candidates is None


def test_qc_mpp_out_of_range(slide_dir: Path) -> None:
    description = APERIO_DESC_JPEG_40X.replace("MPP = 0.2520", "MPP = 0.3500")
    path, row = _place_slide(slide_dir, description=description)

    record = _qc(slide_dir, row)

    assert record.qc_status == "fail" and record.qc_reason == Reason.X_QC_MPP_RANGE.value
    assert record.mpp_x == pytest.approx(0.35)
    assert record.mag_class == "other"
    assert record.est_tissue_patches is None


def test_qc_mag_mismatch(slide_dir: Path) -> None:
    path, row = _place_file(
        slide_dir, lambda p: write_aperio_tiff(p, description=APERIO_DESC_JPEG_40X), header_mag_class="20x"
    )

    record = _qc(slide_dir, row)

    assert record.qc_status == "fail" and record.qc_reason == Reason.X_QC_MAG_MISMATCH.value
    assert record.mag_class == "40x"
    assert record.est_tissue_patches is None


def test_qc_unopenable_corrupt_file(slide_dir: Path) -> None:
    path, row = _place_file(slide_dir, lambda p: p.write_bytes(b"NOT A VALID SVS FILE - CORRUPT CONTENT FOR TESTING"))

    record = _qc(slide_dir, row)

    assert record.qc_status == "fail" and record.qc_reason == Reason.X_QC_OPEN.value
    assert record.open_ok is False and record.md5_verified is True
    assert record.qc_detail is not None and record.qc_detail.isidentifier()
    assert record.qc_detail.startswith("OpenSlide")
    assert record.vendor is None and record.mpp_x is None


def test_qc_low_tissue(slide_dir: Path) -> None:
    path, row = _place_slide(slide_dir, white=True)

    record = qc_slide(path, row, QcConfig.from_selection(SelectionConfig()))  # default min_tissue_patches == 50

    assert record.qc_status == "fail" and record.qc_reason == Reason.X_QC_TISSUE.value
    assert record.est_tissue_patches == 0
    assert record.grid_candidates is not None and record.grid_candidates >= 1
    assert record.tissue_fraction == pytest.approx(0.0)


def test_qc_grid_cap_flag(slide_dir: Path) -> None:
    path, row = _place_slide(slide_dir)
    cfg = dataclasses.replace(_cfg(), max_patch_count=1)

    record = qc_slide(path, row, cfg)

    assert record.qc_status == "fail" and record.qc_reason == Reason.X_QC_GRID_CAP.value
    assert record.qc_detail == "max_patch_count"


def test_qc_maps_mpp_tolerance_and_patch_count_errors(slide_dir: Path) -> None:
    path, row = _place_slide(slide_dir)

    def mpp_error(*_args: object) -> tuple[float, int, int]:
        raise MppOutOfToleranceError(
            "SECRET-TEXT-FROM-EXCEPTION",
            slide_mpp_x=0.54,
            slide_mpp_y=0.54,
            target_mpp_x=0.5,
            target_mpp_y=0.5,
            mpp_tolerance=0.05,
        )

    def cap_error(*_args: object) -> tuple[float, int, int]:
        raise PatchCountLimitError("max_grid_patches", 200000)

    tolerance = qc_slide(path, row, _cfg(), estimate=mpp_error)
    assert tolerance.qc_status == "fail" and tolerance.qc_reason == Reason.X_QC_MPP_RANGE.value
    assert tolerance.qc_detail == "mpp_tolerance"

    cap = qc_slide(path, row, _cfg(), estimate=cap_error)
    assert cap.qc_status == "fail" and cap.qc_reason == Reason.X_QC_GRID_CAP.value
    assert cap.qc_detail == "max_grid_patches"
    assert "SECRET" not in repr(tolerance)


def test_qc_mpp_gap_slide_fails_with_the_tolerance_detail(slide_dir: Path) -> None:
    """RESEARCH MPP note: 0.54 passes the 20x range and then exceeds the Phase 4 tolerance."""
    description = APERIO_DESC_20X.replace("MPP = 0.5005", "MPP = 0.5400")
    path, row = _place_slide(slide_dir, description=description)
    row = dataclasses.replace(row, header_mag_class="20x")

    record = qc_slide(path, row, _cfg())

    assert record.mag_class == "20x"
    assert record.qc_status == "fail" and record.qc_reason == Reason.X_QC_MPP_RANGE.value
    assert record.qc_detail == "mpp_tolerance"


def test_qc_md5_from_sidecar_and_rehash(slide_dir: Path) -> None:
    path, row = _place_slide(slide_dir)
    sidecar = path.with_name(SIDECAR_NAME)

    sidecar.unlink()
    missing = qc_slide(path, row, _cfg())
    assert (missing.qc_status, missing.qc_reason, missing.qc_detail) == ("fail", "X_QC_MD5", "sidecar_missing")
    assert missing.md5_verified is False and missing.open_ok is None

    _write_sidecar(path, row, md5="f" * 32)
    wrong_md5 = qc_slide(path, row, _cfg())
    assert (wrong_md5.qc_reason, wrong_md5.qc_detail) == ("X_QC_MD5", "sidecar_md5")

    _write_sidecar(path, row, size=row.file_size + 1)
    wrong_size = qc_slide(path, row, _cfg())
    assert (wrong_size.qc_reason, wrong_size.qc_detail) == ("X_QC_MD5", "sidecar_md5")

    sidecar.unlink()  # rehash needs no sidecar: the file is hashed again
    rehashed = qc_slide(path, row, _cfg(), rehash=True)
    assert rehashed.qc_status == "pass" and rehashed.md5_verified is True

    bad_row = dataclasses.replace(row, md5sum="0" * 32)
    mismatch = qc_slide(path, bad_row, _cfg(), rehash=True)
    assert (mismatch.qc_reason, mismatch.qc_detail) == ("X_QC_MD5", "rehash_md5")


def test_tissue_threshold_boundary(slide_dir: Path) -> None:
    path, row = _place_slide(slide_dir)
    cfg = dataclasses.replace(_cfg(), min_tissue_patches=5)

    def estimate_returning(count: int) -> Callable[..., tuple[float, int, int]]:
        return lambda *_args: (0.5, count, 12)

    at_minimum = qc_slide(path, row, cfg, estimate=estimate_returning(5))
    assert at_minimum.qc_status == "pass" and at_minimum.est_tissue_patches == 5

    below = qc_slide(path, row, cfg, estimate=estimate_returning(4))
    assert below.qc_status == "fail" and below.qc_reason == Reason.X_QC_TISSUE.value
    assert below.est_tissue_patches == 4 and below.grid_candidates == 12


# --------------------------------------------------------------------------- one classifier, generic TIFF, no identifiers (Task 3)
def test_header_and_qc_share_mag_ranges(slide_dir: Path) -> None:
    path, row = _place_slide(slide_dir, description=APERIO_DESC_JPEG_40X)
    narrow = SelectionConfig(mpp_40x=(0.20, 0.24), min_tissue_patches=1)

    def header_class(sel: SelectionConfig) -> str:
        tiff = read_tiff_header(file_reader(path))
        record = header_record(
            GDC_FILE_ID,
            tiff,
            parse_aperio_description(tiff.description),
            mpp_40x=sel.mpp_40x,
            mpp_20x=sel.mpp_20x,
        )
        return str(record["mag_class"])

    assert header_class(narrow) == "other"
    qc = qc_slide(path, row, QcConfig.from_selection(narrow))
    assert qc.mag_class == "other"
    assert qc.qc_status == "fail" and qc.qc_reason == Reason.X_QC_MPP_RANGE.value

    default = SelectionConfig(min_tissue_patches=1)
    assert header_class(default) == "40x"
    assert qc_slide(path, row, QcConfig.from_selection(default)).mag_class == "40x"


def test_qc_real_tiff_open_path(slide_dir: Path) -> None:
    from conftest import make_textured_tiff

    path, row = _place_file(slide_dir, make_textured_tiff, header_mpp=None, header_mag_class=None)

    record = _qc(slide_dir, row)

    assert record.open_ok is True and record.md5_verified is True
    assert record.vendor == "generic-tiff"
    assert record.level_count == 2
    assert (record.level0_width, record.level0_height) == (1024, 1024)
    assert record.qc_status == "fail" and record.qc_reason == Reason.X_QC_NO_MPP.value
    assert record.mpp_x is None and record.objective_power is None
    assert record.compression == "unknown" and record.scanner_id is None


def test_no_raw_description_fields_in_slides_qc(slide_dir: Path) -> None:
    _, row = _place_slide(slide_dir, description=APERIO_DESC_JPEG_40X)
    record = _qc(slide_dir, row)
    assert record.qc_status == "pass"

    text = slides_qc_csv_bytes([record]).decode("utf-8")
    for forbidden in ("SYNTH-0001", "00000000-0000-4000-8000-000000000000", "Filename", "Title", "User", "Aperio Image Library"):
        assert forbidden not in text, forbidden
    str_values = [v for v in dataclasses.astuple(record) if isinstance(v, str)]
    assert all("SYNTH" not in v and "|" not in v for v in str_values)

    corrupt_dir = slide_dir / "tcga_nsclc" / "slides" / GDC_FILE_ID
    corrupt, corrupt_row = _place_file(slide_dir, lambda p: p.write_bytes(b"NOT A VALID SVS"))
    failed = _qc(slide_dir, corrupt_row)
    assert failed.qc_reason == Reason.X_QC_OPEN.value
    failed_text = slides_qc_csv_bytes([failed]).decode("utf-8")
    assert FILE_NAME not in failed_text and str(corrupt) not in failed_text and str(corrupt_dir) not in failed_text


@pytest.mark.parametrize("white", [False, True])
def test_qc_does_not_read_label_or_site(slide_dir: Path, white: bool) -> None:
    path, row = _place_slide(slide_dir, white=white)
    cfg = _cfg()
    other = dataclasses.replace(row, class_label="LUSC", site_id="another_site", split="test", fold=None)

    first = qc_slide(path, row, cfg)
    second = qc_slide(path, other, cfg)

    assert first.qc_status == ("fail" if white else "pass")
    assert dataclasses.replace(first, class_label="LUSC", site_id="another_site", split="test", fold=None) == second


# --------------------------------------------------------------------------- contact sheet (06-12 Task 1)
def _sid(n: int) -> str:
    """A syntactically valid slide id (``slide_`` + 16 hex digits) for synthetic tile ``n``."""
    return f"slide_{n:016x}"


def _thumbs(count: int) -> dict[str, np.ndarray]:
    """Seeded synthetic RGB thumbnails of varying size, keyed by slide id (insertion order scrambled)."""
    rng = np.random.default_rng(7)
    thumbs = {}
    for n in range(count):
        height, width = (int(v) for v in rng.integers(60, 400, size=2))
        thumbs[_sid(n * 7919 % 100003)] = rng.integers(0, 256, size=(height, width, 3), dtype=np.uint8)
    return thumbs


def test_contact_sheet_pages_and_blinded_captions() -> None:
    pages = render_contact_sheets(_thumbs(31))
    assert [p.page for p in pages] == [1, 2]
    assert [len(p.entries) for p in pages] == [TILES_PER_PAGE, 1]
    for page in pages:
        for tile, slide_id in page.entries:
            caption = caption_for(page.page, tile, slide_id)
            assert re.fullmatch(r"p\d{2}-\d{2} \u00b7 [0-9a-f]{8}", caption)
            assert caption.endswith(slide_id[6:14])
            for forbidden in ("LUAD", "LUSC", "TCGA-", "synth_site"):
                assert forbidden not in caption
    assert caption_for(2, 1, _sid(0xABCDEF0123456789)) == "p02-01 \u00b7 abcdef01"
    index = contact_sheet_index_bytes(pages).decode("utf-8").splitlines()
    assert index[0] == "page,tile,slide_id"
    assert len(index) == 1 + 31
    assert index[1].startswith("1,1,slide_") and index[-1].startswith("2,1,slide_")


def test_contact_sheet_png_deterministic() -> None:
    thumbs = _thumbs(31)
    first, second = render_contact_sheets(thumbs), render_contact_sheets(dict(reversed(list(thumbs.items()))))
    assert [p.png_bytes for p in first] == [p.png_bytes for p in second]
    sizes = set()
    for page in first:
        assert page.png_bytes.startswith(b"\x89PNG\r\n\x1a\n")
        with Image.open(io.BytesIO(page.png_bytes)) as image:
            image.load()
            assert image.format == "PNG" and image.mode == "RGB"
            sizes.add(image.size)
    assert len(sizes) == 1  # every page has the full 6x5 canvas
    width, height = sizes.pop()
    assert width >= 6 * TILE_PX and height >= 5 * TILE_PX


def test_contact_sheet_order_independent_of_patient_and_class() -> None:
    """edge DATA-05 ordering: slide_id ascending and stable under any permutation of the input."""
    thumbs = _thumbs(12)
    records = [
        _synthetic_record(f"TCGA-XX-{i:04d}", slide_id, class_label="LUAD" if i % 2 else "LUSC", site_id=f"site{i % 3}")
        for i, slide_id in enumerate(thumbs)
    ]
    permuted = [
        dataclasses.replace(
            r,
            patient_id=f"TCGA-ZZ-{len(records) - i:04d}",
            class_label="LUSC" if r.class_label == "LUAD" else "LUAD",
            site_id="other",
        )
        for i, r in enumerate(records)
    ]
    assert contact_sheet_order(r.slide_id for r in records) == sorted(thumbs)
    assert contact_sheet_order(r.slide_id for r in reversed(permuted)) == sorted(thumbs)
    base = render_contact_sheets({r.slide_id: thumbs[r.slide_id] for r in records})
    other = render_contact_sheets({r.slide_id: thumbs[r.slide_id] for r in reversed(permuted)})
    assert [p.png_bytes for p in base] == [p.png_bytes for p in other]
    assert [p.entries for p in base] == [p.entries for p in other]
    assert [slide_id for _, slide_id in base[0].entries] == sorted(thumbs)


def test_manual_review_template_not_overwritten(tmp_path: Path) -> None:
    pages = render_contact_sheets(_thumbs(5))
    path = tmp_path / "qc" / "manual_review.csv"
    assert ensure_manual_review_template(path, pages) is True
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0] == ",".join(MANUAL_REVIEW_COLUMNS)
    assert len(lines) == 1 + 5
    first_slide = pages[0].entries[0][1]
    assert lines[1] == f"{first_slide},1,1,,"
    edited = f"{first_slide},1,1,fail,blurred\n".encode()
    path.write_bytes(edited)
    assert ensure_manual_review_template(path, pages) is False
    assert path.read_bytes() == edited


def test_empty_inputs_produce_header_only_outputs(tmp_path: Path) -> None:
    """edge DATA-05 empty: no thumbnail gives no page and a header-only index."""
    assert render_contact_sheets({}) == []
    assert contact_sheet_index_bytes([]) == b"page,tile,slide_id\n"
    assert contact_sheet_order([]) == []
    path = tmp_path / "manual_review.csv"
    assert ensure_manual_review_template(path, []) is True
    assert path.read_bytes() == (",".join(MANUAL_REVIEW_COLUMNS) + "\n").encode()


def test_sheet_thumbnail_real_tiff_and_pixel_budget(slide_dir: Path) -> None:
    path, _ = _place_slide(slide_dir, base=2048)
    with openslide.OpenSlide(str(path)) as osr:
        thumb = sheet_thumbnail(osr)
    assert thumb.dtype == np.uint8 and thumb.ndim == 3 and thumb.shape[2] == 3
    assert max(thumb.shape[:2]) <= 2 * TILE_PX

    class _Huge:
        dimensions = (200_000, 200_000)
        level_downsamples = (1.0,)
        level_dimensions = ((200_000, 200_000),)

        def read_region(self, *args: object) -> object:  # pragma: no cover - must not be reached
            raise AssertionError("the guard must refuse before reading pixels")

    with pytest.raises(ValueError, match="pixel budget"):
        sheet_thumbnail(_Huge())


# --------------------------------------------------------------------------- manual review (06-12 Task 2)
_A, _B, _C, _D = _sid(0xA), _sid(0xB), _sid(0xC), _sid(0xD)


def _review_file(tmp_path: Path, *rows: str, header: str = "slide_id,page,tile,decision,detail") -> Path:
    path = tmp_path / "manual_review.csv"
    path.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")
    return path


def test_read_manual_review_validates_decisions(tmp_path: Path) -> None:
    path = _review_file(tmp_path, f" {_A} ,1,1, pass ,  ok ", f"{_B},1,2,fail,blurry", f"{_C},1,3,,")
    assert read_manual_review(path) == {_A: ("pass", "ok"), _B: ("fail", "blurry"), _C: ("", "")}
    # a spreadsheet may add a UTF-8 BOM
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
    assert read_manual_review(path)[_B] == ("fail", "blurry")
    with pytest.raises(ValueError, match="line 3"):
        read_manual_review(_review_file(tmp_path, f"{_A},1,1,pass,", f"{_B},1,2,maybe,"))
    with pytest.raises(ValueError, match="line 2"):
        read_manual_review(_review_file(tmp_path, "slide_not_valid,1,1,pass,"))
    with pytest.raises(ValueError, match="line 3"):  # a slide decided twice is ambiguous
        read_manual_review(_review_file(tmp_path, f"{_A},1,1,pass,", f"{_A},1,2,fail,"))


def test_apply_manual_review_fail_sets_X_QC_MANUAL() -> None:
    passing = _synthetic_record("TCGA-XX-0001", _A)
    failed_auto = _synthetic_record(
        "TCGA-XX-0002", _B, qc_status="fail", qc_reason=Reason.X_QC_TISSUE.value, qc_detail="below_min_tissue_patches"
    )
    kept = _synthetic_record("TCGA-XX-0003", _C)
    review = {_A: ("fail", "pen ink"), _B: ("fail", "x"), _C: ("pass", "")}
    out = apply_manual_review([passing, failed_auto, kept], review)
    assert (out[0].qc_status, out[0].qc_reason, out[0].qc_detail) == ("fail", "X_QC_MANUAL", "manual_review")
    assert (out[1].qc_reason, out[1].qc_detail) == ("X_QC_TISSUE", "below_min_tissue_patches")
    assert out[2] == kept
    assert passing.qc_status == "pass"  # the input records are not mutated
    assert "pen ink" not in repr(out)  # reviewer free text never enters the QC record


def test_manual_review_missing_rows_for_new_slides(tmp_path: Path) -> None:
    review_path = _review_file(tmp_path, f"{_A},1,1,pass,", f"{_B},1,2,fail,")
    before = review_path.read_bytes()
    review = read_manual_review(review_path)
    index = {_A: (1, 1), _B: (1, 2), _C: (1, 3)}
    data = manual_review_missing_bytes({_D, _C, _B, _A}, review, index)
    assert data.decode("utf-8").splitlines() == ["slide_id,page,tile,decision,detail", f"{_C},1,3,,", f"{_D},,,,"]
    assert review_path.read_bytes() == before


def test_unreviewed_counts_all_selected_slides() -> None:
    selected = [_A, _B, _C, _D]
    index = {s: (1, i + 1) for i, s in enumerate(selected)}
    review = {_A: ("pass", ""), _B: ("fail", ""), _C: ("", ""), _sid(0xE): ("pass", "")}
    assert unreviewed(review, selected, index) == 2  # C undecided, D without a row; E is not selected


def test_unreviewed_missing_or_stale_index(tmp_path: Path) -> None:
    """edge DATA-05 missing/stale index: it can never lower the unreviewed count."""
    assert read_contact_sheet_index(tmp_path / "qc" / "contact_sheet_index.csv") == {}
    selected = [_A, _B, _C]
    review = {s: ("pass", "") for s in selected}
    assert unreviewed(review, selected, {}) == len(selected)
    stale = {_A: (1, 1), _B: (1, 2)}  # replacement C is not shown yet
    assert unreviewed(review, selected, stale) == 1
    assert unreviewed(review, selected, {s: (1, i + 1) for i, s in enumerate(selected)}) == 0
    assert unreviewed({}, selected, {s: (1, i + 1) for i, s in enumerate(selected)}) == 3
    assert unreviewed(review, [], {}) == 0
    # the reader of an existing index
    pages = render_contact_sheets(_thumbs(3))
    path = tmp_path / "contact_sheet_index.csv"
    path.write_bytes(contact_sheet_index_bytes(pages))
    assert read_contact_sheet_index(path) == {sid: (1, tile) for tile, sid in pages[0].entries}


# --------------------------------------------------------------------------- confounders (06-12 Task 3)
def _confounder_records(n_exclusive: int = 6) -> list[QcRecord]:
    """``n_exclusive`` LUSC-only 20x records plus mixed 40x records over two scanners, dev and test."""
    records: list[QcRecord] = []
    counter = 0

    def add(label: str, mag: str, split: str, scanner: str = "SS1", **extra: object) -> None:
        nonlocal counter
        counter += 1
        records.append(
            _synthetic_record(
                f"TCGA-XX-{counter:04d}",
                _sid(counter),
                class_label=label,
                mag_class=mag,
                split=split,
                scanner_id=scanner,
                compression="JPEG",
                scan_year=2012,
                vendor="aperio",
                appmag_mpp_mismatch=False,
                mirax_converted=False,
                **extra,
            )
        )

    for _ in range(n_exclusive):
        add("LUSC", "20x", "train")
    for i in range(4):
        add("LUAD", "40x", "train" if i < 3 else "test")
        add("LUSC", "40x", "val" if i < 3 else "test", scanner="SS2")
    add("LUAD", "40x", "test", qc_status="fail", qc_reason="X_QC_TISSUE", qc_detail="below_min_tissue_patches")
    return records


def test_confounder_tables_and_class_exclusive_warning() -> None:
    tables = confounder_tables(_confounder_records())
    assert set(tables) >= {"all", "dev", "test", "warnings"}
    assert set(tables["all"]) == set(CONFOUNDER_ATTRIBUTES)
    assert tables["all"]["mag_class"] == {"20x": {"LUAD": 0, "LUSC": 6}, "40x": {"LUAD": 5, "LUSC": 4}}
    assert tables["dev"]["mag_class"] == {"20x": {"LUAD": 0, "LUSC": 6}, "40x": {"LUAD": 3, "LUSC": 3}}
    assert tables["test"]["mag_class"] == {"40x": {"LUAD": 2, "LUSC": 1}}
    assert tables["all"]["scanner_id"] == {"SS1": {"LUAD": 5, "LUSC": 6}, "SS2": {"LUAD": 0, "LUSC": 4}}
    assert tables["all"]["appmag_mpp_mismatch"] == {"false": {"LUAD": 5, "LUSC": 10}}
    assert {"kind": "class_exclusive_level", "attribute": "mag_class", "level": "20x", "class": "LUSC", "n": 6} in (
        tables["warnings"]
    )
    # SS2 (n = 4, one class) is below the threshold; nothing else is class-exclusive here
    assert [w for w in tables["warnings"] if w["attribute"] == "scanner_id"] == []
    assert all(w["kind"] == "class_exclusive_level" for w in tables["warnings"])
    # a 4-record exclusive level gives no warning
    small = confounder_tables(_confounder_records(n_exclusive=4))
    assert [w for w in small["warnings"] if w["attribute"] == "mag_class"] == []
    # QC failures are counted too, flagged by their qc_status
    assert tables["qc_outcome"]["all"]["LUAD"] == {"pass": 4, "fail": 1}


def test_confounder_levels_sorted_and_unknown_rendered() -> None:
    records = [
        _synthetic_record(f"TCGA-XX-{i:04d}", _sid(i), class_label="LUAD", scan_year=year, scanner_id=None)
        for i, year in enumerate((2014, None, 2009))
    ]
    tables = confounder_tables(records)
    assert list(tables["all"]["scan_year"]) == ["2009", "2014", "unknown"]
    assert tables["all"]["scanner_id"] == {"unknown": {"LUAD": 3, "LUSC": 0}}


def test_confounders_markdown_and_json() -> None:
    tables = confounder_tables(_confounder_records())
    data = confounders_json_bytes(tables)
    assert data.endswith(b"\n") and json.loads(data) == tables
    assert data == confounders_json_bytes(json.loads(data))  # canonical: key order does not matter
    summary = {"mag_class_by_class": {"20x": {"LUAD": 3, "LUSC": 9}, "40x": {"LUAD": 30, "LUSC": 20}}, "errors": {"timeout": 2}}
    text = confounders_markdown(tables, header_summary=summary)
    for partition in ("all", "dev", "test"):
        for attribute in CONFOUNDER_ATTRIBUTES:
            assert f"### {partition}: {attribute}" in text
    assert "mag_class_by_class" in text and "timeout" in text
    assert "class_exclusive_level" in text
    assert "p-value" not in text.lower() and "p value" not in text.lower()
    assert "TCGA-" not in text
    assert "mag_class_by_class" not in confounders_markdown(tables)


def test_confounders_are_empty_for_no_records() -> None:
    """edge DATA-05 empty: zero records give zero-count tables and no warnings."""
    tables = confounder_tables([])
    assert tables["warnings"] == []
    for partition in ("all", "dev", "test"):
        assert tables[partition] == {attribute: {} for attribute in CONFOUNDER_ATTRIBUTES}
    assert json.loads(confounders_json_bytes(tables))["warnings"] == []
    assert "class_exclusive_level" not in confounders_markdown(tables)


# --------------------------------------------------------------------------- 06-19: the QC run, its log and finalize
def _place_many(data_dir: Path, count: int) -> list[QcRow]:
    """``count`` distinct synthetic slides (one rendered payload copied) with sidecars; returns their rows."""
    data_dir.mkdir(parents=True, exist_ok=True)
    master = write_aperio_tiff(data_dir / "master.tif", base=512)
    rows = []
    for number in range(count):
        file_id = f"11111111-2222-4333-8444-{number:012d}"
        ref = f"{tcga_nsclc.SLIDES_REF_PREFIX}/{file_id}/SYNTH-QC-{number:04d}.svs"
        target = data_dir / ref
        target.parent.mkdir(parents=True)
        shutil.copyfile(master, target)
        row = _row(
            target,
            gdc_file_id=file_id,
            slide_ref=ref,
            slide_id=compute_slide_id(ref),
            patient_id=f"TCGA-XX-{number:04d}",
        )
        _write_sidecar(target, row)
        rows.append(row)
    return rows


def _records_log(data_dir: Path) -> Path:
    return data_dir / "tcga_nsclc" / "qc" / "qc_records.jsonl"


def test_qc_run_interrupt_resumes_only_new(tmp_path: Path) -> None:
    """Edge DATA-05 concurrency: a crash on the third slide keeps two records; --only-new opens only the rest."""
    data_dir = tmp_path / "raw"
    rows = _place_many(data_dir, 5)
    log = _records_log(data_dir)
    opened: list[str] = []

    def interrupting(path: str) -> openslide.OpenSlide:
        if len(opened) == 2:
            raise KeyboardInterrupt
        opened.append(path)
        return openslide.OpenSlide(path)

    with pytest.raises(KeyboardInterrupt):
        run_qc(data_dir, rows, _cfg(), records_log=log, open_slide=interrupting)
    assert [record.gdc_file_id for record in read_records_log(log)] == [rows[0].gdc_file_id, rows[1].gdc_file_id]
    interrupted = log.read_bytes()
    assert interrupted.count(b"\n") == 2

    reopened: list[str] = []

    def counting(path: str) -> openslide.OpenSlide:
        reopened.append(path)
        return openslide.OpenSlide(path)

    records = run_qc(data_dir, rows, _cfg(), records_log=log, only_new=True, open_slide=counting)
    assert reopened == [str(qc_path_for(data_dir, row)) for row in rows[2:]]
    assert [record.gdc_file_id for record in records] == [row.gdc_file_id for row in rows]
    assert {record.qc_status for record in records} == {"pass"}
    assert log.read_bytes().startswith(interrupted) and len(read_records_log(log)) == 5  # earlier lines untouched


def test_qc_run_appends_and_never_rewrites_the_log(tmp_path: Path) -> None:
    data_dir = tmp_path / "raw"
    rows = _place_many(data_dir, 2)
    log = _records_log(data_dir)
    run_qc(data_dir, rows, _cfg(), records_log=log)
    first = log.read_bytes()
    run_qc(data_dir, rows, _cfg(), records_log=log)  # a full rerun appends, it does not replace
    assert log.read_bytes().startswith(first) and len(read_records_log(log)) == 4
    run_qc(data_dir, rows, _cfg(), records_log=log, rehash=True)
    assert len(read_records_log(log)) == 6


def test_qc_run_skips_slides_that_are_not_on_disk(tmp_path: Path) -> None:
    data_dir = tmp_path / "raw"
    rows = _place_many(data_dir, 3)
    qc_path_for(data_dir, rows[1]).unlink()
    records = run_qc(data_dir, rows, _cfg(), records_log=_records_log(data_dir), workers=2)
    assert [record.gdc_file_id for record in records] == [rows[0].gdc_file_id, rows[2].gdc_file_id]
    assert pending_rows(data_dir, rows) == [rows[1]]
    with pytest.raises(ValueError):
        run_qc(data_dir, rows, _cfg(), records_log=_records_log(data_dir), workers=0)


def test_read_records_log_skips_a_torn_tail_and_resumes_on_a_fresh_line(tmp_path: Path) -> None:
    data_dir = tmp_path / "raw"
    rows = _place_many(data_dir, 3)
    log = _records_log(data_dir)
    run_qc(data_dir, rows[:2], _cfg(), records_log=log)
    with open(log, "ab") as handle:
        handle.write(b'{"slide_id":"slide_')  # a crash in the middle of a write
    assert len(read_records_log(log)) == 2
    records = run_qc(data_dir, rows, _cfg(), records_log=log, only_new=True)
    assert len(records) == 3 and len(read_records_log(log)) == 3
    log.write_bytes(b'{"unexpected": 1}\n')
    with pytest.raises(ValueError, match="line 1"):
        read_records_log(log)
    assert read_records_log(tmp_path / "missing.jsonl") == []


def test_qc_rows_from_selection_joins_label_and_selection_rows() -> None:
    label = [
        {
            "patient_id": "TCGA-XX-0001",
            "slide_id": "slide_" + "a" * 16,
            "slide_ref": SLIDE_REF,
            "gdc_file_id": GDC_FILE_ID,
            "class_label": "LUAD",
            "site_id": "synth_site",
            "split": "test",
            "fold": "",
            "md5sum": "0" * 32,
            "file_size": "10",
        }
    ]
    chosen = [{"patient_id": "TCGA-XX-0001", "gdc_file_id": GDC_FILE_ID, "header_mpp": "0.252", "mag_class": "40x", "origin": "reserve_replacement"}]
    (row,) = qc_rows_from_selection(label, chosen)
    assert (row.fold, row.file_size, row.header_mpp, row.header_mag_class, row.origin) == (
        None,
        10,
        0.252,
        "40x",
        "reserve_replacement",
    )
    assert qc_rows_from_selection(label, [{**chosen[0], "header_mpp": "", "mag_class": "", "origin": ""}])[0].origin == "draw"
    with pytest.raises(ValueError):
        qc_rows_from_selection(label, [])
    with pytest.raises(ValueError):
        qc_rows_from_selection(label, [{**chosen[0], "patient_id": "TCGA-XX-0002"}])
    with pytest.raises(ValueError):
        qc_rows_from_selection([*label, *label], chosen)


def test_finalize_qc_never_rounds_up(tmp_path: Path) -> None:
    data_dir = tmp_path / "raw"
    rows = _place_many(data_dir, 3)
    records = run_qc(data_dir, rows, _cfg(), records_log=_records_log(data_dir))
    index = {row.slide_id: (1, number) for number, row in enumerate(rows, start=1)}
    review = {row.slide_id: ("pass", "") for row in rows}

    def finalize(**overrides: object) -> dict:
        arguments = {"selected": rows, "records": records, "review": review, "index": index, "data_dir": data_dir}
        arguments.update(overrides)
        return finalize_qc(**arguments)  # type: ignore[arg-type]

    done = finalize()
    assert done == {
        "status": "complete",
        "selected": 3,
        "verified": 3,
        "qc_pass": 3,
        "pending_replacements": 0,
        "unreviewed": 0,
    }
    assert finalize(selected=[])["status"] == "incomplete"
    assert finalize(index={})["unreviewed"] == 3 and finalize(index={})["status"] == "incomplete"
    assert finalize(review={})["unreviewed"] == 3
    stale = {rows[0].slide_id: (1, 1), rows[1].slide_id: (1, 2)}
    assert finalize(index=stale)["unreviewed"] == 1  # a slide that is not on the sheets counts
    manual_fail = {**review, rows[0].slide_id: ("fail", "blurry")}
    assert (finalize(review=manual_fail)["qc_pass"], finalize(review=manual_fail)["status"]) == (2, "incomplete")
    assert finalize(reported_failures={rows[2].gdc_file_id})["qc_pass"] == 2
    assert finalize(records=records[:2])["qc_pass"] == 2  # no record, no pass

    replacement_row = dataclasses.replace(rows[2], origin="reserve_replacement")
    swapped = [rows[0], rows[1], replacement_row]
    assert finalize(selected=swapped)["pending_replacements"] == 0
    qc_path_for(data_dir, rows[2]).unlink()
    gone = finalize(selected=swapped)
    assert (gone["pending_replacements"], gone["verified"], gone["status"]) == (1, 2, "incomplete")
    assert finalize()["pending_replacements"] == 0 and finalize()["verified"] == 2  # an ordinary row is not a replacement
