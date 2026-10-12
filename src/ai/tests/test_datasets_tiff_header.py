"""TIFF / Aperio header parser, magnification classifier and D-17 record shape (Phase 6, 06-09).

Everything here is SYNTHETIC (``aperio_fixtures``, ``gdc_fixtures``): the tests verify the bounded
IFD walk, the description parser and the single magnification classifier, and say nothing about
the real cohort.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from aperio_fixtures import (
    APERIO_DESC_JPEG_40X,
    file_reader,
    make_aperio_tiff,
    make_generic_tiff,
)
from gdc_fixtures import make_cohort
from wsi_ai.datasets import tcga_nsclc
from wsi_ai.datasets.tiff_header import (
    HEADER_RECORD_KEYS,
    header_record,
    parse_aperio_description,
    read_tiff_header,
)

D17_KEYS = (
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
FILE_ID = "00000000-0000-4000-8000-0000000000aa"


# ------------------------------------------------------------------ tracer (Task 1)
def test_local_aperio_tiff_to_header_record(tmp_path: Path) -> None:
    path = make_aperio_tiff(tmp_path / "slide.tif", description=APERIO_DESC_JPEG_40X, base=1024)
    reader = file_reader(path)
    tiff = read_tiff_header(reader)
    record = header_record(
        FILE_ID,
        tiff,
        parse_aperio_description(tiff.description),
        mpp_40x=tcga_nsclc.MPP_40X,
        mpp_20x=tcga_nsclc.MPP_20X,
    )
    assert tuple(record) == HEADER_RECORD_KEYS
    assert record["status"] == "ok" and record["error_code"] is None
    assert record["mpp"] == 0.252
    assert record["app_mag"] == 40
    assert record["mag_class"] == "40x"
    assert record["compression"] == "JPEG"
    assert record["appmag_mpp_mismatch"] is False
    assert (record["width"], record["height"]) == (1024, 1024)
    assert (record["tile_width"], record["tile_height"]) == (256, 256)
    assert record["tiff_compression_tag"] == 1  # the fixture is uncompressed whatever the text says


def test_header_record_keys_match_d17_and_fixture() -> None:
    fixture_record = next(iter(make_cohort().headers.values()))
    assert HEADER_RECORD_KEYS == D17_KEYS
    assert HEADER_RECORD_KEYS == tuple(fixture_record.keys())


def test_synthetic_aperio_fixture_properties(tmp_path: Path) -> None:
    openslide = pytest.importorskip("openslide")
    aperio = make_aperio_tiff(tmp_path / "aperio.tif", description=APERIO_DESC_JPEG_40X)
    generic = make_generic_tiff(tmp_path / "generic.tif")
    with openslide.OpenSlide(str(aperio)) as osr:
        assert osr.properties["openslide.vendor"] == "aperio"
        assert osr.properties["openslide.mpp-x"] == "0.252"
        assert osr.properties["openslide.objective-power"] == "40"
    with openslide.OpenSlide(str(generic)) as osr:
        assert osr.properties.get("openslide.mpp-x") is None
