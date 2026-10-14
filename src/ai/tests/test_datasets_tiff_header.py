"""TIFF / Aperio header parser, magnification classifier and D-17 record shape (Phase 6, 06-09).

Everything here is SYNTHETIC (``aperio_fixtures``, ``gdc_fixtures``): the tests verify the bounded
IFD walk, the description parser and the single magnification classifier, and say nothing about
the real cohort.
"""

from __future__ import annotations

import dataclasses
import json
import struct
from pathlib import Path

import httpx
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
from fake_gdc_server import FakeGdc
from gdc_fixtures import PRESET_SMALL, SyntheticGdc, make_cohort
from gdc_fixtures import header_record as fixture_header_record

from wsi_ai import privacy
from wsi_ai.datasets import tcga_nsclc
from wsi_ai.datasets.errors import QcError
from wsi_ai.datasets.gdc import GdcClient
from wsi_ai.datasets.header_probe import (
    finalize_headers,
    header_summary,
    probe_remote_header,
    read_log_records,
    run_probe,
)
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


# ------------------------------------------------------------------ remote probe (06-14, Task 2)
BACKOFF = (5, 10, 20)
USER_UUID = "00000000-0000-4000-8000-000000000000"  # the User value of APERIO_DESC_JPEG_40X


def _safe_ids(cohort: SyntheticGdc) -> list[str]:
    """Served file ids that are lowercase GDC UUIDs (the cohort also serves unsafe-name trap ids)."""
    return [i for i in sorted(cohort.file_bytes) if privacy.GDC_UUID.fullmatch(i) and i == i.lower()]


def _served(tmp_path: Path, *, description: str = APERIO_DESC_JPEG_40X, base: int = 256, count: int = 1) -> tuple[SyntheticGdc, list[str]]:
    """A synthetic cohort whose first ``count`` files serve a synthetic Aperio TIFF; returns it and those ids."""
    cohort = make_cohort(PRESET_SMALL)
    tiff = make_aperio_tiff(tmp_path / "served.tif", description=description, base=base, tile=256).read_bytes()
    ids = _safe_ids(cohort)[:count]
    return cohort.with_file_bytes({file_id: tiff for file_id in ids}), ids


def _probe(server: FakeGdc, file_id: str, sleeps: list[float] | None = None, **kwargs):
    """Probe one file through a real ``GdcClient`` against the fake server, with sleeping replaced by a recorder."""
    sleeps = [] if sleeps is None else sleeps
    with GdcClient(server.url) as client:
        return probe_remote_header(client, file_id, backoff_s=BACKOFF, sleep=sleeps.append, **kwargs)


def _data_requests(server: FakeGdc, file_id: str):
    return [r for r in server.requests if r.path == f"/data/{file_id}"]


def test_probe_uses_range_and_bounded_bytes(tmp_path: Path) -> None:
    cohort, (file_id,) = _served(tmp_path)
    with FakeGdc(cohort) as server:
        record = _probe(server, file_id)
        requests = _data_requests(server, file_id)
    assert record["status"] == "ok" and record["error_code"] is None
    assert (record["mag_class"], record["mpp"], record["app_mag"]) == ("40x", 0.252, 40)
    assert 1 <= len(requests) <= 4
    assert all(r.method == "GET" and r.headers["range"].startswith("bytes=") for r in requests)
    assert sum(r.bytes_sent for r in requests) <= 65536
    assert not [r for r in server.requests if r.method == "HEAD"]


def test_probe_aborts_on_200_full_body(tmp_path: Path) -> None:
    cohort, (file_id,) = _served(tmp_path, base=1024)  # a served file of several MiB
    with FakeGdc(cohort, faults={file_id: ["ignore_range"]}) as server:
        record = _probe(server, file_id)
        requests = _data_requests(server, file_id)
    assert record["status"] == "error" and record["error_code"] == "E_RANGE_UNSUPPORTED"
    assert len(requests) == 1  # a 200 is not transient: no retry, no second request


class _CountingStream(httpx.SyncByteStream):
    """A response body that counts the bytes the client actually pulled from it."""

    def __init__(self, body: bytes, counter: list[int], chunk: int = 8192) -> None:
        self._body, self._counter, self._chunk = body, counter, chunk

    def __iter__(self):
        for offset in range(0, len(self._body), self._chunk):
            block = self._body[offset : offset + self._chunk]
            self._counter[0] += len(block)
            yield block

    def close(self) -> None:
        return None


def _mock_client(handler) -> GdcClient:
    return GdcClient("http://127.0.0.1:1", transport=httpx.MockTransport(handler))


def test_probe_pulls_under_64kib_from_a_200_answer() -> None:
    consumed = [0]
    full = bytes(range(256)) * 4096  # 1 MiB answer to a Range request

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, stream=_CountingStream(full, consumed))

    with _mock_client(handler) as client:
        record = probe_remote_header(client, FILE_ID, sleep=lambda _s: None)
    assert (record["status"], record["error_code"]) == ("error", "E_RANGE_UNSUPPORTED")
    assert consumed[0] < 65536


def test_probe_clamps_an_over_delivering_206() -> None:
    consumed: list[list[int]] = []
    data = bytes(200_000)

    def handler(request: httpx.Request) -> httpx.Response:
        start = int(request.headers["range"].removeprefix("bytes=").split("-")[0])
        counter = [0]
        consumed.append(counter)
        # a server that ignores the end of the range and keeps sending
        return httpx.Response(
            206, headers={"Content-Range": f"{start}-{len(data) - 1}/{len(data)}"}, stream=_CountingStream(data[start:], counter)
        )

    with _mock_client(handler) as client:
        record = probe_remote_header(client, FILE_ID, sleep=lambda _s: None)
    assert record["status"] == "error"  # zero bytes are not a TIFF; the point is the bound below
    assert sum(c[0] for c in consumed) <= 65536
    assert max(c[0] for c in consumed) <= 8192


def test_probe_retries_then_error_record(tmp_path: Path) -> None:
    cohort, (file_id,) = _served(tmp_path)
    sleeps: list[float] = []
    with FakeGdc(cohort, faults={file_id: ["503"] * 10}) as server:
        record = _probe(server, file_id, sleeps)
        requests = _data_requests(server, file_id)
    assert record["status"] == "error" and record["error_code"] == "E_NETWORK"
    assert len(requests) == 4  # the first attempt and retries=3
    assert sleeps == [5, 10, 20]
    assert set(record) == set(HEADER_RECORD_KEYS)


def test_probe_retries_each_request_on_transport_error(tmp_path: Path) -> None:
    cohort, (file_id,) = _served(tmp_path)
    sleeps: list[float] = []
    # one connection reset before each of the four reads: retries are per request, not per file
    with FakeGdc(cohort, faults={file_id: ["reset:0", "ok"] * 4}) as server:
        record = _probe(server, file_id, sleeps)
        requests = _data_requests(server, file_id)
    assert record["status"] == "ok", record
    assert len(requests) == 8  # 4 successful reads + 4 retries
    assert sleeps == [5, 5, 5, 5]


def test_probe_429_is_transient_and_other_statuses_are_not(tmp_path: Path) -> None:
    cohort, (file_id,) = _served(tmp_path)
    with FakeGdc(cohort, faults={file_id: ["429", "ok"]}) as server:
        sleeps: list[float] = []
        assert _probe(server, file_id, sleeps)["status"] == "ok"
        assert sleeps == [5]
    with FakeGdc(cohort, faults={file_id: ["410"]}) as server:
        sleeps = []
        record = _probe(server, file_id, sleeps)
        assert (record["status"], record["error_code"]) == ("error", "E_HTTP_410")
        assert sleeps == [] and len(_data_requests(server, file_id)) == 1


def test_no_raw_description_fields_in_outputs(tmp_path: Path) -> None:
    cohort, (file_id,) = _served(tmp_path, description=APERIO_DESC_JPEG_40X)
    with FakeGdc(cohort) as server:
        record = _probe(server, file_id)
    assert record["status"] == "ok"
    text = json.dumps(record)
    for leaked in ("SYNTH-0001", USER_UUID, "Filename", "Title", "Aperio Image Library"):
        assert leaked not in text
    assert not {"description", "filename", "title", "user"} & {key.lower() for key in record}
    # the record legitimately carries the GDC file id (a git-ignored working file); nothing else may match
    findings = privacy.scan_public_payload(record)
    assert [(f.pointer, f.kind) for f in findings] == [("/gdc_file_id", "GDC_UUID")]
    assert privacy.scan_public_payload({k: v for k, v in record.items() if k != "gdc_file_id"}) == []


def test_probe_404_and_parse_errors(tmp_path: Path) -> None:
    cohort, (file_id,) = _served(tmp_path)
    unknown = "00000000-0000-4000-8000-0000000000bb"
    junk_id = _safe_ids(cohort)[1]
    cohort = cohort.with_file_bytes({junk_id: b"this is not a tiff file at all " * 40})
    with FakeGdc(cohort) as server:
        missing = _probe(server, unknown)
        junk = _probe(server, junk_id)
        too_small = _probe(server, file_id, max_requests=2)
    assert (missing["status"], missing["error_code"]) == ("error", "E_HTTP_404")
    assert (junk["status"], junk["error_code"]) == ("error", "E_TIFF_PARSE")
    assert (too_small["status"], too_small["error_code"]) == ("error", "E_TIFF_BUDGET")


def test_probe_rejects_a_range_answer_for_another_offset(tmp_path: Path) -> None:
    cohort, (file_id,) = _served(tmp_path)
    with FakeGdc(cohort, faults={file_id: ["wrong_offset"]}) as server:
        record = _probe(server, file_id)
    assert (record["status"], record["error_code"]) == ("error", "E_RANGE_UNSUPPORTED")


# ------------------------------------------------------------------ run / finalize semantics (06-14, Task 3)
def _write_log(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")


def _ok_record(file_id: str, **fields) -> dict:
    record = fixture_header_record(file_id, "40x")
    record.update(fields)
    return record


def _frame(*pairs: tuple[str, str]) -> list[dict[str, str]]:
    return [{"gdc_file_id": file_id, "class_label": class_label} for file_id, class_label in pairs]


def _ids(n: int) -> list[str]:
    return [f"00000000-0000-4000-8000-{i:012x}" for i in range(1, n + 1)]


def _run(server: FakeGdc, ids: list[str], log: Path, **kwargs) -> dict:
    with GdcClient(server.url) as client:
        return run_probe(client, ids, log, backoff_s=BACKOFF, sleep=lambda _s: None, **kwargs)


def test_run_probe_skips_ok_and_retries_errors_only_when_asked(tmp_path: Path) -> None:
    cohort, ids = _served(tmp_path, count=4)
    log = tmp_path / "qc" / "headers.jsonl"
    stamps = iter(f"2026-10-14T00:00:{i:02d}Z" for i in range(60))
    with FakeGdc(cohort, faults={ids[1]: ["404"]}) as server:
        first = _run(server, ids, log, concurrency=1, now=lambda: next(stamps))
        assert first == {"probed": 4, "ok": 3, "error": 1, "skipped": 0, "pending": 0, "errors_remaining": 1}
        records = read_log_records(log)
        assert [r["gdc_file_id"] for r in records] == ids  # concurrency 1 keeps the order
        assert all(r["probed_at"].startswith("2026-10-14T00:00:") for r in records)

        again = _run(server, ids, log)  # nothing to do: ok ids and the error id are all skipped
        assert again == {"probed": 0, "ok": 0, "error": 0, "skipped": 4, "pending": 0, "errors_remaining": 1}
        assert len(read_log_records(log)) == 4

        retried = _run(server, ids, log, retry_errors=True)  # the 404 fault was consumed: the file now answers
        assert retried == {"probed": 1, "ok": 1, "error": 0, "skipped": 3, "pending": 0, "errors_remaining": 0}
    records = read_log_records(log)
    assert len(records) == 5 and records[-1]["gdc_file_id"] == ids[1] and records[-1]["status"] == "ok"


def test_run_probe_limit_counts_probes_not_skips(tmp_path: Path) -> None:
    cohort, ids = _served(tmp_path, count=5)
    log = tmp_path / "headers.jsonl"
    _write_log(log, [_ok_record(ids[0]), _ok_record(ids[1])])
    with FakeGdc(cohort) as server:
        first = _run(server, ids, log, limit=2)
        assert (first["probed"], first["skipped"], first["pending"]) == (2, 2, 1)
        none = _run(server, ids, log, limit=0)
        assert (none["probed"], none["pending"]) == (0, 1)
        rest = _run(server, ids, log)
    assert (rest["probed"], rest["skipped"], rest["pending"]) == (1, 4, 0)
    assert {r["gdc_file_id"] for r in read_log_records(log)} == set(ids)


def test_run_probe_concurrent_workers_write_whole_lines(tmp_path: Path) -> None:
    cohort, ids = _served(tmp_path, count=12)
    log = tmp_path / "headers.jsonl"
    with FakeGdc(cohort) as server:
        counts = _run(server, ids, log, concurrency=4)
    lines = log.read_text(encoding="utf-8").splitlines()
    assert counts["probed"] == 12 and len(lines) == 12
    assert sorted(json.loads(line)["gdc_file_id"] for line in lines) == sorted(ids)  # every line parses whole
    for bad in (0, 5):
        with pytest.raises(ValueError, match="concurrency"):
            run_probe(None, ids, log, concurrency=bad)  # type: ignore[arg-type]


def test_run_probe_closes_off_a_torn_last_line(tmp_path: Path) -> None:
    cohort, ids = _served(tmp_path, count=2)
    log = tmp_path / "headers.jsonl"
    log.write_text(json.dumps(_ok_record(ids[0])) + "\n" + '{"gdc_file_id": "' + ids[1][:8], encoding="utf-8")
    with FakeGdc(cohort) as server:
        counts = _run(server, ids, log)
    assert (counts["skipped"], counts["probed"]) == (1, 1)  # the torn line is not a record: ids[1] is probed again
    assert [r["gdc_file_id"] for r in read_log_records(log)] == ids


def test_finalize_last_record_wins_sorted_no_timestamps(tmp_path: Path) -> None:
    a, b, c, stray = _ids(4)
    log = tmp_path / "headers.jsonl"
    _write_log(
        log,
        [
            {**fixture_header_record(c, "40x"), "probed_at": "2026-10-14T00:00:01Z"},
            {**fixture_header_record(b, "error"), "probed_at": "2026-10-14T00:00:02Z"},
            {**fixture_header_record(a, "20x"), "probed_at": "2026-10-14T00:00:03Z", "description": "Filename = SYNTH-0001"},
            {**fixture_header_record(b, "40x"), "probed_at": "2026-10-14T00:00:04Z"},  # b: error, then ok
            {**fixture_header_record(stray, "40x"), "probed_at": "2026-10-14T00:00:05Z"},  # not a frame row
        ],
    )
    frame = _frame((c, "LUSC"), (a, "LUAD"), (b, "LUAD"))
    data, summary = finalize_headers(log, frame)
    assert data == finalize_headers(log, frame)[0]  # deterministic
    lines = data.decode("utf-8").splitlines()
    parsed = [json.loads(line) for line in lines]
    assert [r["gdc_file_id"] for r in parsed] == [a, b, c]  # sorted by id, stray id dropped
    assert parsed[1]["status"] == "ok"  # last record wins
    assert all(list(r) == sorted(r) for r in parsed)  # keys sorted
    assert all(set(r) == set(HEADER_RECORD_KEYS) for r in parsed)  # no probed_at, nothing outside the D-17 keys
    assert b"probed_at" not in data and b"SYNTH-0001" not in data
    assert summary["status_counts"] == {"ok": 3, "error": 0, "unprobed": 0}


def test_finalize_empty_frame(tmp_path: Path) -> None:
    log = tmp_path / "headers.jsonl"  # no log at all
    data, summary = finalize_headers(log, [])
    assert data == b""
    assert summary == {
        "frame_rows": 0,
        "status_counts": {"ok": 0, "error": 0, "unprobed": 0},
        "error_counts": {},
        "mag_class_by_class": {},
        "scanner_by_class": {},
        "compression_by_class": {},
    }


def test_finalize_refuses_missing_rows_E_HEADERS_MISSING(tmp_path: Path) -> None:
    a, b, c = _ids(3)
    log = tmp_path / "headers.jsonl"
    _write_log(log, [_ok_record(a)])
    with pytest.raises(QcError) as caught:
        finalize_headers(log, _frame((a, "LUAD"), (b, "LUSC"), (c, "LUSC")))
    assert caught.value.code == "E_HEADERS_MISSING"
    assert "2" in caught.value.message and b not in caught.value.message and c not in caught.value.message
    with pytest.raises(QcError):
        finalize_headers(tmp_path / "absent.jsonl", _frame((a, "LUAD")))  # no log at all: every row is missing


def test_header_summary_tables() -> None:
    ids = _ids(6)
    records = {
        ids[0]: _ok_record(ids[0], mag_class="40x", scanscope_id="SS1", compression="JPEG"),
        ids[1]: _ok_record(ids[1], mag_class="40x", scanscope_id="SS1", compression="JPEG"),
        ids[2]: _ok_record(ids[2], mag_class="20x", scanscope_id="SS2", compression="J2K"),
        ids[3]: _ok_record(ids[3], mag_class="unknown", scanscope_id=None, compression="unknown"),
        ids[4]: fixture_header_record(ids[4], "error"),
    }
    records[ids[4]]["error_code"] = "E_HTTP_404"
    frame = _frame(
        (ids[0], "LUAD"), (ids[1], "LUSC"), (ids[2], "LUAD"), (ids[3], "LUSC"), (ids[4], "LUAD"), (ids[5], "LUSC")
    )
    summary = header_summary(records, frame)
    assert summary["frame_rows"] == 6
    assert summary["status_counts"] == {"ok": 4, "error": 1, "unprobed": 1}
    assert summary["error_counts"] == {"E_HTTP_404": 1}
    assert summary["mag_class_by_class"] == {
        "(error)": {"LUAD": 1, "LUSC": 0},
        "(unprobed)": {"LUAD": 0, "LUSC": 1},
        "20x": {"LUAD": 1, "LUSC": 0},
        "40x": {"LUAD": 1, "LUSC": 1},
        "unknown": {"LUAD": 0, "LUSC": 1},
    }
    assert summary["scanner_by_class"]["SS1"] == {"LUAD": 1, "LUSC": 1}
    assert summary["scanner_by_class"]["(none)"] == {"LUAD": 0, "LUSC": 1}
    assert summary["compression_by_class"]["J2K"] == {"LUAD": 1, "LUSC": 0}
    for table in ("mag_class_by_class", "scanner_by_class", "compression_by_class"):
        assert sum(sum(row.values()) for row in summary[table].values()) == 6  # every frame row lands in one cell
    assert privacy.scan_public_payload(summary) == []
