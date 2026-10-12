"""Slide QC and the canonical ``slides_qc.csv`` (Phase 6, 06-03, D-41..D-43).

Everything here is SYNTHETIC: the slides are seeded-noise Aperio-style TIFFs written under a
tmp ``data_dir`` with a matching ``.verified.json`` sidecar, read by the real OpenSlide.  The tests
verify software behaviour; they say nothing about the real cohort.  Nothing touches GDC or the real
``data/raw`` directory.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
from aperio_fixtures import APERIO_DESC_JPEG_40X
from wsi_ai.datasets import tcga_nsclc
from wsi_ai.datasets.download import SIDECAR_NAME
from wsi_ai.datasets.slide_qc import (
    SLIDES_QC_COLUMNS,
    QcConfig,
    QcRecord,
    QcRow,
    qc_path_for,
    qc_slide,
    slides_qc_csv_bytes,
)
from wsi_ai.datasets.tcga_nsclc import SelectionConfig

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


def _place_slide(data_dir: Path, **tiff_kwargs: object) -> tuple[Path, QcRow]:
    """A synthetic Aperio slide at its final path with a matching sidecar; returns (path, row)."""
    path = data_dir / SLIDE_REF
    write_aperio_tiff(path, **tiff_kwargs)  # type: ignore[arg-type]
    row = _row(path)
    _write_sidecar(path, row)
    return path, row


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
