"""TIFF / Aperio header parser, magnification classifier and D-17 record shape (Phase 6, 06-09).

Everything here is SYNTHETIC (``aperio_fixtures``, ``gdc_fixtures``): the tests verify the bounded
IFD walk, the description parser and the single magnification classifier, and say nothing about
the real cohort.
"""

from __future__ import annotations

import dataclasses
import struct
from pathlib import Path

import pytest
from aperio_fixtures import (
    APERIO_DESC_20X,
    APERIO_DESC_J2K_MIRAX,
    APERIO_DESC_JPEG_40X,
    bytes_reader,
    file_reader,
    make_aperio_tiff,
    make_generic_tiff,
)
from gdc_fixtures import header_record as fixture_header_record
from gdc_fixtures import make_cohort
from wsi_ai.datasets import tcga_nsclc
from wsi_ai.datasets.tiff_header import (
    HEADER_RECORD_KEYS,
    MAX_DESCRIPTION_BYTES,
    MAX_IFD_ENTRIES,
    AperioHeader,
    TiffHeader,
    TiffParseError,
    TiffPrefix,
    appmag_mpp_mismatch,
    classify_magnification,
    error_record,
    header_record,
    parse_aperio_description,
    parse_ifd,
    parse_tiff_prefix,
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


# ------------------------------------------------------------------ TIFF structure rigour (Task 2)
LAYOUTS = [
    pytest.param(False, "<", id="classic-LE"),
    pytest.param(False, ">", id="classic-BE"),
    pytest.param(True, "<", id="bigtiff-LE"),
    pytest.param(True, ">", id="bigtiff-BE"),
]
REASONS = {"prefix", "ifd", "budget", "truncated"}


def test_parse_prefix_le_be() -> None:
    little = parse_tiff_prefix(b"II*\x00" + struct.pack("<I", 8))
    big = parse_tiff_prefix(b"MM\x00*" + struct.pack(">I", 1234))
    assert little == TiffPrefix("<", False, 8)
    assert big == TiffPrefix(">", False, 1234)


def test_parse_bigtiff_prefix() -> None:
    little = parse_tiff_prefix(b"II+\x00" + struct.pack("<HH", 8, 0) + struct.pack("<Q", 16))
    big = parse_tiff_prefix(b"MM\x00+" + struct.pack(">HH", 8, 0) + struct.pack(">Q", 2**40))
    assert little == TiffPrefix("<", True, 16)
    assert big == TiffPrefix(">", True, 2**40)
    with pytest.raises(TiffParseError) as excinfo:  # offset size must be 8
        parse_tiff_prefix(b"II+\x00" + struct.pack("<HH", 4, 0) + struct.pack("<Q", 16))
    assert excinfo.value.reason == "prefix"


@pytest.mark.parametrize(("bigtiff", "order"), LAYOUTS)
def test_ifd_finds_tag_270_and_259(tmp_path: Path, bigtiff: bool, order: str) -> None:
    path = make_aperio_tiff(tmp_path / "s.tif", bigtiff=bigtiff, byteorder=order)
    data = path.read_bytes()
    prefix = parse_tiff_prefix(data[:16])
    assert (prefix.byte_order, prefix.bigtiff) == (order, bigtiff)
    count_size = 8 if bigtiff else 2
    n_entries = struct.unpack(order + ("Q" if bigtiff else "H"), data[prefix.first_ifd_offset :][:count_size])[0]
    entry_size = 20 if bigtiff else 12
    block = data[prefix.first_ifd_offset : prefix.first_ifd_offset + count_size + n_entries * entry_size]
    entries = {entry.tag: entry for entry in parse_ifd(block, prefix)}
    assert entries[259].value == 1  # uncompressed
    assert entries[270].type == 2 and entries[270].count > 8
    assert entries[256].value == 1024 and entries[322].value == 256


@pytest.mark.parametrize(("bigtiff", "order"), LAYOUTS)
def test_header_dims_come_from_ifd(tmp_path: Path, bigtiff: bool, order: str) -> None:
    description = APERIO_DESC_JPEG_40X.replace("1024x1024 [0,0 1024x1024]", "42672x28012 [0,100 41831x27912]")
    path = make_aperio_tiff(tmp_path / "s.tif", description=description, bigtiff=bigtiff, byteorder=order)
    tiff = read_tiff_header(file_reader(path))
    aperio = parse_aperio_description(tiff.description)
    assert (tiff.width, tiff.height) == (1024, 1024)
    assert (tiff.tile_width, tiff.tile_height) == (256, 256)
    assert (aperio.desc_width, aperio.desc_height) == (42672, 28012)
    record = header_record(
        FILE_ID, tiff, aperio, mpp_40x=tcga_nsclc.MPP_40X, mpp_20x=tcga_nsclc.MPP_20X
    )
    assert (record["width"], record["height"]) == (1024, 1024)


@pytest.mark.parametrize(("bigtiff", "order"), LAYOUTS)
def test_read_tiff_header_bounded_reads(tmp_path: Path, bigtiff: bool, order: str) -> None:
    reader = file_reader(make_aperio_tiff(tmp_path / "s.tif", bigtiff=bigtiff, byteorder=order))
    tiff = read_tiff_header(reader)
    assert tiff.description == APERIO_DESC_JPEG_40X
    assert reader.requests <= 4
    assert reader.total_bytes <= 65536


def test_read_tiff_header_budget_is_enforced_before_reading(tmp_path: Path) -> None:
    data = make_aperio_tiff(tmp_path / "s.tif").read_bytes()
    tight = bytes_reader(data)
    with pytest.raises(TiffParseError) as excinfo:
        read_tiff_header(tight, max_total_bytes=100)
    assert excinfo.value.reason == "budget"
    assert sum(length for _, length in tight.calls) <= 100  # the over-budget read was never issued
    few = bytes_reader(data)
    with pytest.raises(TiffParseError) as excinfo:
        read_tiff_header(few, max_requests=3)
    assert excinfo.value.reason == "budget"
    assert few.requests == 3
    assert read_tiff_header(bytes_reader(data), max_requests=4).description == APERIO_DESC_JPEG_40X


def _classic_ifd(n_entries: int, entries: bytes = b"") -> bytes:
    return b"II*\x00" + struct.pack("<I", 8) + struct.pack("<H", n_entries) + entries


def test_tiff_parse_errors_are_typed(tmp_path: Path) -> None:
    good = make_aperio_tiff(tmp_path / "s.tif").read_bytes()
    description_entry = struct.pack("<HHII", 270, 2, MAX_DESCRIPTION_BYTES + 1, 4000)
    cases = {
        "prefix": b"GARBAGE-NOT-A-TIFF-AT-ALL-0123456789",
        "ifd": _classic_ifd(MAX_IFD_ENTRIES + 1),
        "ifd-description": _classic_ifd(1, description_entry),
        "truncated": good[:100],
    }
    for name, blob in cases.items():
        with pytest.raises(TiffParseError) as excinfo:
            read_tiff_header(bytes_reader(blob))
        reason = excinfo.value.reason
        assert reason in REASONS, name
        assert str(excinfo.value) == reason
        assert "GARBAGE" not in str(excinfo.value) and "II*" not in str(excinfo.value)


# ------------------------------------------------------------------ Aperio parser and classifier (Task 3)
DATASET_4_1_STRING = (
    "Aperio Image Library v11.0.37\r\n68608x35072 (256x256) J2K/KDU Q=70;Mirax Digital Slide|AppMag = 20|MPP = 0.23250"
)
JPEG_DESC_240 = (
    "Aperio Image Library v12.0.11 \r\n42672x28012 [0,100 41831x27912] (240x240) JPEG/RGB Q=30"
    "|AppMag = 40|StripeWidth = 2032|ScanScope ID = SSZ001|Filename = SYNTH-0001|Title = SYNTH-0001"
    "|Date = 12/11/13|Time = 10:11:12|User = 00000000-0000-4000-8000-000000000000"
    "|Parmset = SYNTH-PARMSET|MPP = 0.2527|ImageID = 987654"
)
IDENTIFYING_VALUES = ("SYNTH-0001", "00000000-0000-4000-8000-000000000000", "SYNTH-PARMSET", "987654")


def test_parse_aperio_jpeg_description() -> None:
    aperio = parse_aperio_description(JPEG_DESC_240)
    assert (aperio.desc_width, aperio.desc_height) == (42672, 28012)
    assert (aperio.desc_tile_width, aperio.desc_tile_height) == (240, 240)
    assert aperio.compression == "JPEG"
    assert aperio.quality == 30
    assert aperio.app_mag == 40 and isinstance(aperio.app_mag, int)
    assert aperio.mpp == 0.2527
    assert aperio.scanscope_id == "SSZ001"
    assert aperio.scan_date == "2013-12-11"
    assert aperio.scan_year == 2013
    assert aperio.mirax_converted is False


def test_parse_aperio_j2k_mirax_description() -> None:
    aperio = parse_aperio_description(APERIO_DESC_J2K_MIRAX)
    assert aperio.compression == "J2K"
    assert aperio.quality == 70
    assert aperio.mirax_converted is True
    assert aperio.app_mag == 20
    assert aperio.mpp == 0.2325
    assert (aperio.scanscope_id, aperio.scan_date, aperio.scan_year) == (None, None, None)


def test_dataset_4_1_example_string() -> None:
    aperio = parse_aperio_description(DATASET_4_1_STRING)
    assert (aperio.desc_width, aperio.desc_height) == (68608, 35072)
    assert (aperio.desc_tile_width, aperio.desc_tile_height) == (256, 256)
    assert (aperio.compression, aperio.quality, aperio.mirax_converted) == ("J2K", 70, True)
    assert (aperio.app_mag, aperio.mpp) == (20, 0.2325)


def test_parse_aperio_20x_description_keeps_fractional_values() -> None:
    aperio = parse_aperio_description(APERIO_DESC_20X)
    assert aperio.mpp == 0.5005 and aperio.app_mag == 20
    assert aperio.scan_date == "2012-03-04" and aperio.scan_year == 2012
    fractional = parse_aperio_description("Aperio Image Library v1\r\n10x10 (5x5) JPEG/RGB Q=1|AppMag = 22.5|MPP = 0.4")
    assert fractional.app_mag == 22.5


@pytest.mark.parametrize(
    ("mpp", "expected"),
    [
        (0.20, "40x"),
        (0.30, "40x"),
        (0.45, "20x"),
        (0.55, "20x"),
        (0.252, "40x"),
        (0.5005, "20x"),
        (0.19999, "other"),
        (0.30001, "other"),
        (0.44999, "other"),
        (0.55001, "other"),
        (0.35, "other"),
        (None, "unknown"),
    ],
)
def test_classify_magnification_ranges(mpp: float | None, expected: str) -> None:
    assert classify_magnification(mpp) == expected


def test_classify_magnification_uses_the_ranges_passed_in() -> None:
    assert classify_magnification(0.28, mpp_40x=(0.20, 0.24)) == "other"
    assert classify_magnification(0.22, mpp_40x=(0.20, 0.24)) == "40x"
    assert classify_magnification(0.60, mpp_20x=(0.55, 0.65)) == "20x"
    assert tcga_nsclc.MPP_40X == (0.20, 0.30) and tcga_nsclc.MPP_20X == (0.45, 0.55)


def test_appmag_mpp_mismatch_flag() -> None:
    mirax = parse_aperio_description(APERIO_DESC_J2K_MIRAX)
    assert appmag_mpp_mismatch(mirax.app_mag, classify_magnification(mirax.mpp)) is True  # AppMag 20 at 0.2325
    assert appmag_mpp_mismatch(40, "40x") is False
    assert appmag_mpp_mismatch(20, "20x") is False
    assert appmag_mpp_mismatch(40, "20x") is True
    assert appmag_mpp_mismatch(None, "unknown") is False
    record = header_record(
        FILE_ID,
        TiffHeader(1024, 1024, 256, 256, 1, APERIO_DESC_J2K_MIRAX),
        mirax,
        mpp_40x=tcga_nsclc.MPP_40X,
        mpp_20x=tcga_nsclc.MPP_20X,
    )
    assert record["appmag_mpp_mismatch"] is True and record["mag_class"] == "40x"


def test_parsed_header_drops_identifying_keys(tmp_path: Path) -> None:
    aperio = parse_aperio_description(APERIO_DESC_JPEG_40X)
    field_names = {f.name for f in dataclasses.fields(AperioHeader)}
    assert not field_names & {"filename", "title", "user", "image_id", "parmset", "description"}
    assert "SYNTH-0001" not in repr(dataclasses.asdict(aperio))
    full = parse_aperio_description(JPEG_DESC_240)
    for value in IDENTIFYING_VALUES:
        assert value not in repr(dataclasses.asdict(full))
    reader = file_reader(make_aperio_tiff(tmp_path / "s.tif", description=JPEG_DESC_240))
    tiff = read_tiff_header(reader)
    record = header_record(
        FILE_ID, tiff, parse_aperio_description(tiff.description), mpp_40x=tcga_nsclc.MPP_40X, mpp_20x=tcga_nsclc.MPP_20X
    )
    for value in IDENTIFYING_VALUES:
        assert value not in repr(record)
    assert "Aperio" not in repr(record) and "description" not in record


def test_empty_or_missing_description(tmp_path: Path) -> None:
    for blank in (None, "", "   "):
        aperio = parse_aperio_description(blank)
        assert all(getattr(aperio, f.name) is None for f in dataclasses.fields(AperioHeader) if f.name not in {"compression", "mirax_converted"})
        assert aperio.compression == "unknown" and aperio.mirax_converted is False
    tiff = read_tiff_header(file_reader(make_generic_tiff(tmp_path / "generic.tif")))
    assert tiff.description is None  # reported, not raised
    assert (tiff.width, tiff.height, tiff.tile_width) == (512, 512, 256)
    record = header_record(
        FILE_ID, tiff, parse_aperio_description(tiff.description), mpp_40x=tcga_nsclc.MPP_40X, mpp_20x=tcga_nsclc.MPP_20X
    )
    assert record["mpp"] is None and record["mag_class"] == "unknown"
    assert record["compression"] == "unknown" and record["appmag_mpp_mismatch"] is False


def test_unknown_compression_token() -> None:
    lzw = parse_aperio_description("Aperio Image Library v1\r\n10x10 (5x5) LZW/RGB Q=9|AppMag = 40|MPP = 0.25")
    assert lzw.compression == "other"
    none = parse_aperio_description("Aperio Image Library v1\r\n10x10 (5x5)|AppMag = 40|MPP = 0.25")
    assert none.compression == "unknown"
    assert parse_aperio_description("Aperio Image Library v1\r\n10x10 (5x5) JP2K/KDU Q=1").compression == "other"


def test_malformed_numbers_parse_to_none() -> None:
    aperio = parse_aperio_description(
        "Aperio Image Library v1\r\n10x10 (5x5) JPEG/RGB Q=30|AppMag = forty|MPP = nan|Date = 13/45/99|ScanScope ID = bad id!"
    )
    assert (aperio.app_mag, aperio.mpp, aperio.scan_date, aperio.scan_year, aperio.scanscope_id) == (None,) * 5
    assert parse_aperio_description("x|MPP = inf").mpp is None
    assert parse_aperio_description("x|MPP = ").mpp is None


def test_error_record_has_only_codes() -> None:
    record = error_record(FILE_ID, "E_RANGE_UNSUPPORTED")
    assert tuple(record) == HEADER_RECORD_KEYS
    assert record["status"] == "error" and record["error_code"] == "E_RANGE_UNSUPPORTED"
    assert all(v is None for k, v in record.items() if k not in {"gdc_file_id", "status", "error_code"})
    assert record == fixture_header_record(FILE_ID, "error")
