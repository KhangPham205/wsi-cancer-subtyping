"""Offline logic tests for SPK-04 (``spike_gdc_download``).

No test here makes a GDC request: an autouse fixture makes every socket entry
point raise, and the HTTP behaviour is exercised against ``httpx.MockTransport``
(an in-process fake of the GDC data endpoint). The real header probes and
downloads are operator-run after the user's approval (04-04 Task 6/7), never pytest.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import socket
import struct
from pathlib import Path

import httpx
import pytest
import spike_gdc_download as g
import spikelib

MIB = 2**20
GIB = 2**30

# Synthetic identities (never real TCGA data): used to prove they never reach a report.
FAKE_UUID_A = "11111111-2222-3333-4444-555555555555"
FAKE_UUID_B = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
FAKE_NAME_A = "TCGA-AA-AAAA-01Z-00-DX1.11111111-2222-3333-4444-555555555555.svs"
FAKE_NAME_B = "TCGA-BB-BBBB-01Z-00-DX1.aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee.svs"

J2K_DESC = (
    "Aperio Image Library v11.0.37 \r\n68608x35072 (256x256) J2K/KDU Q=70;"
    "Mirax Digital Slide|AppMag = 20|MPP = 0.23250"
)
JPEG_DESC = (
    "Aperio Image Library v11.2.1 \r\n86000x32893 (256x256) JPEG/RGB Q=70|"
    "AppMag = 40|StripeWidth = 2040|ScanScope ID = SS1302|MPP = 0.2520"
)


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """Any real internet socket or name lookup fails the test; MockTransport needs none.

    AF_UNIX sockets stay allowed: torch DataLoader workers pass tensors over them
    (a blanket ``socket.socket`` patch would hang the report read-rate test).
    """
    real_socket = socket.socket

    class _NoInet(real_socket):  # type: ignore[misc,valid-type]
        def __init__(self, family=-1, *args, **kwargs):
            if family in (-1, socket.AF_INET, socket.AF_INET6):
                raise AssertionError("a real network socket was opened from a pytest test")
            super().__init__(family, *args, **kwargs)

    def boom(*args, **kwargs):
        raise AssertionError("a real network call was attempted from a pytest test")

    monkeypatch.setattr(socket, "socket", _NoInet)
    monkeypatch.setattr(socket, "create_connection", boom)
    monkeypatch.setattr(socket, "getaddrinfo", boom)


# --------------------------------------------------------------------------- Content-Range
def test_parse_content_range_without_bytes_prefix():
    assert g.parse_content_range("0-15/230713723") == (0, 15, 230713723)


def test_parse_content_range_with_bytes_prefix():
    assert g.parse_content_range("bytes 64-99/100") == (64, 99, 100)


@pytest.mark.parametrize("value", ["", None, "bytes x-y/z", "5-3/10", "bytes 1-2", "garbage", "0-15/", " "])
def test_parse_content_range_rejects_garbage(value):
    with pytest.raises(ValueError):
        g.parse_content_range(value)


def test_parse_content_range_star_total():
    assert g.parse_content_range("0-15/*") == (0, 15, None)


def test_content_range_regex_is_the_phase6_pattern():
    assert g.CONTENT_RANGE_RE.pattern == r"^(?:bytes\s+)?(\d+)-(\d+)/(\d+|\*)$"


# --------------------------------------------------------------------------- TIFF / Aperio header
def test_parse_aperio_description_j2k_mirax():
    info = g.parse_aperio_description(J2K_DESC)
    assert info["compression"] == "J2K"
    assert info["mpp"] == pytest.approx(0.2325)
    assert info["app_mag"] == 20
    assert info["vendor"] == "aperio"


def test_parse_aperio_description_jpeg_40x():
    info = g.parse_aperio_description(JPEG_DESC)
    assert info["compression"] == "JPEG"
    assert info["mpp"] == pytest.approx(0.2520)
    assert info["app_mag"] == 40


def test_parse_aperio_description_missing_fields_are_none():
    info = g.parse_aperio_description("Hamamatsu something")
    assert info["compression"] is None and info["mpp"] is None and info["app_mag"] is None
    assert info["vendor"] != "aperio"


def _tiff_bytes(description: str, byteorder: str) -> bytes:
    tifffile = pytest.importorskip("tifffile")
    import numpy as np

    buf = io.BytesIO()
    tifffile.imwrite(
        buf,
        np.zeros((8, 8), dtype=np.uint8),
        description=description,
        metadata=None,
        byteorder=byteorder,
    )
    return buf.getvalue()


@pytest.mark.parametrize("byteorder", ["<", ">"])
def test_read_tiff_image_description_from_bytes(byteorder):
    data = _tiff_bytes(JPEG_DESC, byteorder)
    assert g.read_tiff_image_description(data) == JPEG_DESC
    # a truncated prefix cannot yield a description and must not raise
    assert g.read_tiff_image_description(data[:6]) is None


def test_read_tiff_image_description_rejects_non_tiff():
    assert g.read_tiff_image_description(b"not a tiff at all") is None
    assert g.read_tiff_image_description(b"") is None


def _classic_tiff(description: bytes) -> bytes:
    """Hand-built little-endian classic TIFF: header, one IFD (one tag), value after the IFD."""
    value_offset = 8 + 2 + 12 + 4
    ifd = struct.pack("<H", 1) + struct.pack("<HHII", 270, 2, len(description), value_offset) + struct.pack("<I", 0)
    return b"II" + struct.pack("<HI", 42, 8) + ifd + description


def test_probe_image_description_uses_exactly_four_range_reads():
    desc = (J2K_DESC + "\x00").encode("ascii")
    blob = _classic_tiff(desc)
    reads: list[tuple[int, int]] = []

    def read_range(start: int, end: int) -> bytes:
        reads.append((start, end))
        return blob[start : end + 1]

    assert g.probe_image_description(read_range) == J2K_DESC
    assert len(reads) == 4
    assert reads[0] == (0, 15)  # the header read (16 bytes, so BigTIFF headers fit)


def test_probe_image_description_returns_none_for_non_tiff():
    def read_range(start: int, end: int) -> bytes:
        return b"X" * (end - start + 1)

    assert g.probe_image_description(read_range) is None


# --------------------------------------------------------------------------- selection
def _file(fid: str, size: int, **extra):
    return {"gdc_file_id": fid, "file_name": f"{fid}.svs", "md5sum": "0" * 32, "size": size, **extra}


def test_select_candidates_deterministic_order():
    files = [
        _file("b", 100, compression="JPEG", mpp=0.25),
        _file("a", 100, compression="JPEG", mpp=0.25),
        _file("c", 50, compression="JPEG", mpp=0.25),
        _file("d", 10, compression="J2K", mpp=0.2325),
    ]
    first = [f["gdc_file_id"] for f in g.select_candidates(files, "B_jpeg40x")]
    assert first == ["c", "a", "b"]  # size ascending, tie broken by gdc_file_id ascending
    second = [f["gdc_file_id"] for f in g.select_candidates(list(reversed(files)), "B_jpeg40x")]
    assert second == first
    assert [f["gdc_file_id"] for f in g.select_candidates(files, "A_j2k")] == ["d"]


def test_select_candidates_role_b_requires_mpp_below_030():
    files = [_file("x", 1, compression="JPEG", mpp=0.30), _file("y", 2, compression="JPEG", mpp=0.2999), _file("z", 3, compression="JPEG", mpp=None)]
    assert [f["gdc_file_id"] for f in g.select_candidates(files, "B_jpeg40x")] == ["y"]


def test_c_role_mpp_window_bounds():
    assert g.c_role_mpp_ok(0.5000) is False  # excluded
    assert g.c_role_mpp_ok(0.5001) is True
    assert g.c_role_mpp_ok(0.5263) is True  # included
    assert g.c_role_mpp_ok(0.5264) is False
    assert g.c_role_mpp_ok(None) is False
    assert (g.C_MPP_MIN_EXCL, g.C_MPP_MAX_INCL) == (0.5000, 0.5263)


def test_select_candidates_role_c_uses_the_window():
    files = [_file("p", 1, compression="JPEG", mpp=0.5000), _file("q", 2, compression="JPEG", mpp=0.5005), _file("r", 3, compression="JPEG", mpp=0.5264)]
    assert [f["gdc_file_id"] for f in g.select_candidates(files, "C_20x")] == ["q"]


def test_select_candidates_rejects_unknown_role():
    with pytest.raises(ValueError):
        g.select_candidates([], "D_other")


def test_evaluate_selection_no_j2k_is_blocked():
    roles = {"B_jpeg40x": _file("b", 1)}
    verdict = g.evaluate_selection(roles, include_20x=False)
    assert verdict["blocked_reason"] == "no_j2k_candidate"


def test_evaluate_selection_empty_is_blocked_not_empty_result():
    verdict = g.evaluate_selection({}, include_20x=False)
    assert verdict["blocked_reason"]  # a reason, never an empty OK


def test_evaluate_selection_a_and_b_is_ok_and_c_is_optional():
    roles = {"A_j2k": _file("a", 1), "B_jpeg40x": _file("b", 2)}
    assert g.evaluate_selection(roles, include_20x=False)["blocked_reason"] is None
    with_c_missing = g.evaluate_selection(roles, include_20x=True)
    assert with_c_missing["blocked_reason"] is None
    assert with_c_missing["missing_optional"] == ["C_20x"]


def test_choose_role_a_prefers_the_named_case_when_j2k_and_small_enough():
    prefer = _file("pref", 900, compression="J2K", mpp=0.2325)
    other = _file("other", 100, compression="J2K", mpp=0.2325)
    assert g.choose_role_a([prefer, other], prefer_id="pref", max_slide_bytes=1000)["gdc_file_id"] == "pref"
    # too large -> the smallest probed J2K instead
    assert g.choose_role_a([prefer, other], prefer_id="pref", max_slide_bytes=899)["gdc_file_id"] == "other"
    # not J2K -> the smallest probed J2K
    not_j2k = {**prefer, "compression": "JPEG"}
    assert g.choose_role_a([not_j2k, other], prefer_id="pref", max_slide_bytes=1000)["gdc_file_id"] == "other"
    assert g.choose_role_a([not_j2k], prefer_id="pref", max_slide_bytes=1000) is None
    assert g.choose_role_a([prefer], prefer_id=None, max_slide_bytes=1000)["gdc_file_id"] == "pref"


# --------------------------------------------------------------------------- budget / units / resume
def test_budget_guard_exact_limit_allowed():
    limit = int(2.5 * GIB)
    free = 10 * limit
    assert g.budget_ok([limit], 2.5, free).ok is True  # exactly 2.5 GiB
    refused = g.budget_ok([limit + 1], 2.5, free)
    assert refused.ok is False and refused.reason == "total_exceeds_budget"
    assert g.budget_ok([limit // 2, limit - limit // 2], 2.5, free).ok is True


def test_budget_guard_free_disk_is_inclusive_at_size_times_1_1():
    size = 10_000_000_000
    assert g.budget_ok([size], 100.0, 11_000_000_000).ok is True  # exactly size x 1.1
    low = g.budget_ok([size], 100.0, 11_000_000_000 - 1)
    assert low.ok is False and low.reason == "insufficient_free_disk"


def test_budget_guard_empty_selection_is_not_ok():
    assert g.budget_ok([], 2.5, 10**12).ok is False


def test_max_slide_guard_is_inclusive():
    assert g.max_slide_ok(int(1.5 * GIB), 1.5) is True
    assert g.max_slide_ok(int(1.5 * GIB) + 1, 1.5) is False


def test_resume_offset_must_equal_part_length():
    assert g.resume_offset_ok(64 * MIB, 64 * MIB) is True
    assert g.resume_offset_ok(64 * MIB + 1, 64 * MIB) is False  # gap
    assert g.resume_offset_ok(64 * MIB - 1, 64 * MIB) is False  # overlap
    assert g.resume_offset_ok(0, 0) is True


def test_md5_compare_case_insensitive():
    assert g.md5_equal("02AD15C5E1FCB45175F9B9E3CF4B7D31", "02ad15c5e1fcb45175f9b9e3cf4b7d31") is True
    assert g.md5_equal("02ad15c5e1fcb45175f9b9e3cf4b7d31", "12ad15c5e1fcb45175f9b9e3cf4b7d31") is False
    assert g.md5_equal(None, "02ad15c5e1fcb45175f9b9e3cf4b7d31") is False
    assert g.md5_equal("", "") is False


def test_throughput_units():
    assert g.mb_per_s(10_000_000, 2.0) == 5.0  # decimal MB/s
    assert g.mb_per_s(10_000_000, 0.0) is None
    assert g.gib(2**30) == 1.0


def test_window_rates_median_of_complete_windows():
    # 10 s windows: bytes 20e6 in window 0, 40e6 in window 1, 60e6 in the incomplete tail
    events = [(1.0, 10_000_000), (9.0, 10_000_000), (11.0, 40_000_000), (21.0, 60_000_000)]
    rates = g.window_rates(events, total_seconds=22.0, window_s=10.0)
    assert rates == [2.0, 4.0]
    assert g.median_rate(rates) == 3.0
    assert g.window_rates(events, total_seconds=9.99, window_s=10.0) == []
    assert g.median_rate([]) is None


# --------------------------------------------------------------------------- sidecar / paths
def test_sidecar_matches_phase6_schema(tmp_path):
    payload = g.sidecar_payload(
        gdc_file_id=FAKE_UUID_A,
        file_name="slide.svs",
        md5="0" * 32,
        size=123,
        gdc_data_release="Data Release 46.0 - August 10, 2026",
        verified_at="2026-10-11T00:00:00Z",
    )
    assert list(payload) == ["gdc_file_id", "file_name", "md5", "size", "gdc_data_release", "verified_at", "downloader"]
    assert payload["downloader"] == "spike/1"
    path = g.sidecar_path(tmp_path, FAKE_UUID_A)
    assert path == tmp_path / "tcga_nsclc" / "slides" / FAKE_UUID_A / ".verified.json"


def test_slide_paths_reject_traversal_and_odd_names(tmp_path):
    for bad_name in ("../x.svs", "a/b.svs", ".hidden.svs", "x.exe", ""):
        with pytest.raises(ValueError):
            g.slide_paths(tmp_path, FAKE_UUID_A, bad_name)
    for bad_id in ("..", "not-a-uuid", "../" + FAKE_UUID_A):
        with pytest.raises(ValueError):
            g.slide_paths(tmp_path, bad_id, "ok.svs")
    final, part = g.slide_paths(tmp_path, FAKE_UUID_A, "ok.svs")
    assert part.name == "ok.svs.part" and part.parent == final.parent


# --------------------------------------------------------------------------- download against a fake GDC endpoint
class FakeGdc:
    """In-process fake of GET /data/<id>: 200 without Range, 206 with it (GDC omits ``bytes``).

    Bodies are given as ``stream=`` so ``client.send(stream=True)`` sees an unread stream,
    like a real network response (``content=`` would be read eagerly).
    """

    def __init__(self, body: bytes, *, resume: str = "ok", md5_header: str | None = None) -> None:
        self.body = body
        self.md5 = hashlib.md5(body).hexdigest()
        self.md5_header = self.md5 if md5_header is None else md5_header
        self.resume = resume
        self.requests: list[tuple[str, str | None]] = []

    @staticmethod
    def _body(data: bytes) -> httpx.ByteStream:
        return httpx.ByteStream(data)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        rng = request.headers.get("range")
        self.requests.append((request.method, rng))
        if request.method == "HEAD":
            return httpx.Response(400)
        headers = {"Content-MD5": self.md5_header, "Accept-Ranges": "bytes"}
        if rng is None:
            return httpx.Response(200, stream=self._body(self.body), headers=headers)
        start = int(re.match(r"bytes=(\d+)-$", rng).group(1))
        if self.resume == "ignore_range":
            return httpx.Response(200, stream=self._body(self.body), headers=headers)
        if self.resume == "server_error":
            return httpx.Response(503, stream=self._body(b"unavailable"))
        if self.resume == "wrong_offset":
            return httpx.Response(
                206,
                stream=self._body(self.body),
                headers={**headers, "Content-Range": f"0-{len(self.body) - 1}/{len(self.body)}"},
            )
        return httpx.Response(
            206,
            stream=self._body(self.body[start:]),
            headers={**headers, "Content-Range": f"{start}-{len(self.body) - 1}/{len(self.body)}"},
        )


def _task(body: bytes, *, md5: str | None = None):
    return g.DownloadTask(
        gdc_file_id=FAKE_UUID_A,
        file_name="slide.svs",
        md5=hashlib.md5(body).hexdigest() if md5 is None else md5,
        size=len(body),
    )


def _client(fake: FakeGdc) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(fake))


BODY = bytes(range(256)) * 4  # 1024 bytes


def test_download_role_interrupts_resumes_verifies_and_publishes(tmp_path):
    fake = FakeGdc(BODY)
    with _client(fake) as client:
        net = g.download_role(
            client, _task(BODY), tmp_path, release="Data Release 46.0 - August 10, 2026",
            interrupt_at_bytes=300, chunk_bytes=64,
        )
    final, part = g.slide_paths(tmp_path, FAKE_UUID_A, "slide.svs")
    assert final.read_bytes() == BODY
    assert not part.exists()
    assert net["resume_http_status"] == 206
    assert net["resume_offset_ok"] is True
    assert net["content_range_raw"] == f"300-{len(BODY) - 1}/{len(BODY)}"
    assert net["md5_ok"] is True and net["content_md5_matches"] is True
    assert net["interrupt_at_bytes"] == 300 and net["interrupt_clamped"] is False
    assert net["published"] is True
    assert isinstance(net["mb_s_overall"], float) and net["ttfb_s"] >= 0
    # the Range request carried the exact .part length (adjacency)
    assert fake.requests[-1] == ("GET", "bytes=300-")
    sidecar = json.loads(g.sidecar_path(tmp_path, FAKE_UUID_A).read_text())
    assert sidecar["md5"] == hashlib.md5(BODY).hexdigest() and sidecar["size"] == len(BODY)
    assert sidecar["downloader"] == "spike/1"


def test_download_role_md5_mismatch_publishes_nothing(tmp_path):
    fake = FakeGdc(BODY)
    with _client(fake) as client:
        net = g.download_role(
            client, _task(BODY, md5="f" * 32), tmp_path, release="r", interrupt_at_bytes=300, chunk_bytes=64
        )
    final, part = g.slide_paths(tmp_path, FAKE_UUID_A, "slide.svs")
    assert net["md5_ok"] is False
    assert net["published"] is False
    assert not final.exists() and not part.exists()
    assert not g.sidecar_path(tmp_path, FAKE_UUID_A).exists()


def test_download_role_content_md5_header_mismatch_is_recorded_and_not_published(tmp_path):
    fake = FakeGdc(BODY, md5_header="0" * 32)
    with _client(fake) as client:
        net = g.download_role(client, _task(BODY), tmp_path, release="r", interrupt_at_bytes=300, chunk_bytes=64)
    final, _ = g.slide_paths(tmp_path, FAKE_UUID_A, "slide.svs")
    assert net["md5_ok"] is True and net["content_md5_matches"] is False
    assert net["published"] is False and not final.exists()


@pytest.mark.parametrize("mode", ["ignore_range", "wrong_offset"])
def test_download_role_bad_resume_restarts_from_zero_and_records_it(tmp_path, mode):
    fake = FakeGdc(BODY, resume=mode)
    with _client(fake) as client:
        net = g.download_role(client, _task(BODY), tmp_path, release="r", interrupt_at_bytes=300, chunk_bytes=64)
    final, part = g.slide_paths(tmp_path, FAKE_UUID_A, "slide.svs")
    assert net["resume_offset_ok"] is False
    assert net["resume_http_status"] == (200 if mode == "ignore_range" else 206)
    assert final.read_bytes() == BODY and not part.exists()  # restarted, still verified
    assert net["md5_ok"] is True and net["published"] is True


def test_interrupted_download_leaves_only_a_part_file(tmp_path):
    fake = FakeGdc(BODY, resume="server_error")
    with _client(fake) as client:
        with pytest.raises(g.DownloadError):
            g.download_role(client, _task(BODY), tmp_path, release="r", interrupt_at_bytes=300, chunk_bytes=64)
    final, part = g.slide_paths(tmp_path, FAKE_UUID_A, "slide.svs")
    assert part.stat().st_size == 300  # the deliberate interrupt happened at exactly the requested byte
    assert not final.exists()
    assert not g.sidecar_path(tmp_path, FAKE_UUID_A).exists()
    # only the .part file exists in the slide directory (never discoverable as a slide)
    assert [p.name for p in final.parent.iterdir()] == ["slide.svs.part"]


def test_interrupt_is_clamped_to_half_the_size_for_small_slides(tmp_path):
    fake = FakeGdc(BODY)
    with _client(fake) as client:
        net = g.download_role(
            client, _task(BODY), tmp_path, release="r", interrupt_at_bytes=64 * MIB, chunk_bytes=64
        )
    assert net["interrupt_at_bytes"] == len(BODY) // 2
    assert net["interrupt_clamped"] is True
    assert net["resume_offset_ok"] is True and net["published"] is True


def test_interrupt_at_exactly_the_requested_byte_even_off_a_chunk_boundary(tmp_path):
    part = tmp_path / "x.part"
    chunks = iter([b"a" * 16, b"b" * 16, b"c" * 16])
    written, interrupted = g.write_stream(chunks, part, limit_bytes=20)
    assert (written, interrupted) == (20, True)
    assert part.stat().st_size == 20
    written, interrupted = g.write_stream(iter([b"z" * 5]), tmp_path / "y.part", limit_bytes=None)
    assert (written, interrupted) == (5, False)


# --------------------------------------------------------------------------- download CLI guards
def _write_selection(path: Path, sizes: dict[str, int]) -> None:
    roles = {
        label: {
            "gdc_file_id": uid,
            "file_name": name,
            "md5sum": "0" * 32,
            "size": size,
        }
        for (label, size), (uid, name) in zip(sizes.items(), ((FAKE_UUID_A, "a.svs"), (FAKE_UUID_B, "b.svs")))
    }
    path.write_text(json.dumps({"schema": "spike-selection/1", "data_release": "r", "roles": roles, "blocked_reason": None}))


def test_download_refuses_an_over_budget_selection_before_any_request(tmp_path, monkeypatch):
    monkeypatch.setenv("WSI_DATA_DIR", str(tmp_path))
    selection = tmp_path / "selection.json"
    _write_selection(selection, {"A_j2k": int(2.5 * GIB), "B_jpeg40x": 1})  # exactly one byte over
    calls: list[str] = []

    def no_client(*args, **kwargs):
        calls.append("httpx.Client")
        raise AssertionError("no HTTP client may be built for a refused selection")

    monkeypatch.setattr(httpx, "Client", no_client)
    rc = g.main(["download", "--selection", str(selection), "--interrupt-at-mib", "64", "--max-total-gib", "2.5"])
    assert rc == 2
    assert calls == []
    assert not list(tmp_path.rglob("*.part"))


def test_download_refuses_a_blocked_selection(tmp_path, monkeypatch):
    monkeypatch.setenv("WSI_DATA_DIR", str(tmp_path))
    selection = tmp_path / "selection.json"
    selection.write_text(json.dumps({"schema": "spike-selection/1", "data_release": "r", "roles": {}, "blocked_reason": "no_j2k_candidate"}))
    monkeypatch.setattr(httpx, "Client", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no client")))
    assert g.main(["download", "--selection", str(selection)]) == 2


def test_cli_rejects_paths_outside_data_and_benchmarks(tmp_path):
    assert g.main(["select", "--out", str(tmp_path / "selection.json")]) == 2
    assert g.main(["report", "--selection", str(tmp_path / "s.json"), "--out", str(tmp_path / "out.json")]) == 2


# --------------------------------------------------------------------------- report envelope
def _role_result(label: str):
    return g.role_report(
        label,
        network={
            "ttfb_s": 1.5, "mb_s_overall": 20.0, "mb_s_p50_10s": 19.5, "resume_http_status": 206,
            "content_range_raw": "64-99/100", "resume_offset_ok": True, "md5_ok": True, "content_md5_matches": True,
        },
        openslide_info={"open_ok": True, "vendor": "aperio", "level_count": 3, "mpp_x": 0.2325, "mpp_y": 0.2325},
        prepare={"grid_candidates": 10, "tissue_patches": 5, "footprint": {"width": 551, "height": 551}},
        read_rates={"num_workers_0": {"patches_per_second": 50.0}},
        raw_read_region_512={"patches_per_second": 40.0},
    )


def test_report_json_has_roles_not_uuids():
    selection = {
        "schema": "spike-selection/1",
        "data_release": "Data Release 46.0 - August 10, 2026",
        "roles": {
            "A_j2k": {"gdc_file_id": FAKE_UUID_A, "file_name": FAKE_NAME_A, "md5sum": "0" * 32, "size": 100},
            "B_jpeg40x": {"gdc_file_id": FAKE_UUID_B, "file_name": FAKE_NAME_B, "md5sum": "1" * 32, "size": 200},
        },
        "blocked_reason": None,
    }
    env = g.build_report_envelope(
        selection=selection,
        role_results={label: _role_result(label) for label in ("A_j2k", "B_jpeg40x")},
        head_status=400,
    )
    text = json.dumps(env)
    for identity in (FAKE_UUID_A, FAKE_UUID_B, FAKE_NAME_A, FAKE_NAME_B, "TCGA-"):
        assert identity not in text
    spikelib.sanitize(env, forbid_internal_ids=True)
    assert sorted(env["results"]["roles"]) == ["A_j2k", "B_jpeg40x"]
    assert env["results"]["data_release"] == "Data Release 46.0 - August 10, 2026"
    assert env["spike_id"] == "SPK-04" and env["decision"]["adr"] == "ADR-31"
    assert env["honesty_level"] == "REAL-VERIFIED"
    assert env["decision"]["recommended"]["downloader"] == "direct_gdc_api"
    assert env["decision"]["recommended"]["j2k_usable"] is True


def test_report_with_a_single_role_is_blocked_not_verified():
    selection = {"schema": "spike-selection/1", "data_release": "r", "roles": {"A_j2k": {}}, "blocked_reason": None}
    env = g.build_report_envelope(selection=selection, role_results={"A_j2k": _role_result("A_j2k")}, head_status=400)
    assert env["honesty_level"] == "BLOCKED"
    assert "insufficient_roles" in env["blocked_reason"]


def test_report_without_a_selection_records_user_declined():
    env = g.build_report_envelope(selection=None, role_results={}, head_status=None)
    assert env["honesty_level"] == "BLOCKED"
    assert env["blocked_reason"] == "user_declined_download"
    assert env["results"]["roles"] == {}
    spikelib.sanitize(env, forbid_internal_ids=True)


def test_report_with_a_blocked_selection_carries_its_reason():
    selection = {"schema": "spike-selection/1", "data_release": "r", "roles": {}, "blocked_reason": "no_j2k_candidate"}
    env = g.build_report_envelope(selection=selection, role_results={}, head_status=None)
    assert env["honesty_level"] == "BLOCKED" and env["blocked_reason"] == "no_j2k_candidate"


def test_report_failed_md5_role_downgrades_the_decision():
    bad = _role_result("A_j2k")
    bad["network"]["md5_ok"] = False
    selection = {"schema": "spike-selection/1", "data_release": "r", "roles": {"A_j2k": {}, "B_jpeg40x": {}}, "blocked_reason": None}
    env = g.build_report_envelope(
        selection=selection, role_results={"A_j2k": bad, "B_jpeg40x": _role_result("B_jpeg40x")}, head_status=400
    )
    assert env["decision"]["recommended"]["downloader"] == "gdc_client_fallback"


def test_report_rejects_unknown_role_labels():
    with pytest.raises(ValueError):
        g.build_report_envelope(selection={"roles": {}, "blocked_reason": None}, role_results={"D_x": {}}, head_status=None)


def test_openslide_info_on_a_missing_file_is_a_recorded_failure(tmp_path):
    info = g.openslide_info(tmp_path / "does-not-exist.svs")
    assert info["open_ok"] is False
    assert isinstance(info["error_code"], str) and str(tmp_path) not in json.dumps(info)


def test_error_codes_never_carry_exception_text():
    code = g.error_code(ValueError("path /home/someone/x.svs failed"))
    assert code == "ValueError"


# --------------------------------------------------------------------------- source hygiene
def test_spike_source_has_no_hardcoded_barcode_uuid_or_case():
    source = Path(g.__file__).read_text(encoding="utf-8")
    assert not re.search(r"TCGA-[0-9A-Z]{2}-[0-9A-Z]{4}", source)
    assert not re.search(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", source)


def test_role_labels_and_constants():
    assert g.ROLE_LABELS == ("A_j2k", "B_jpeg40x", "C_20x")
    assert g.SPIKE_ID == "SPK-04" and g.ADR == "ADR-31"
    assert g.CHUNK == 8 * MIB


# --------------------------------------------------------------------------- report measurements on the local CMU-1 (no network)
def test_report_measurements_run_end_to_end_on_the_local_cmu1(tmp_path, monkeypatch):
    """The OpenSlide / manifest / read-rate / raw-decode steps of ``report`` on a real local slide.

    CMU-1 stands in for a downloaded TCGA slide; the network part of ``report`` is just a read of
    the local results file. Skipped (visibly, with ``-rs``) when CMU-1 or the AI stack is absent.
    """
    pytest.importorskip("torch")
    pytest.importorskip("openslide")
    slide = spikelib.raw_dir() / "CMU-1.svs"
    if not slide.is_file():
        pytest.skip("CMU-1.svs is not present under the raw data directory")
    monkeypatch.setattr(g, "slide_paths", lambda root, fid, name: (slide, slide.with_name(slide.name + ".part")))
    entry = {"gdc_file_id": FAKE_UUID_A, "file_name": "slide.svs"}
    net = {
        "published": True, "ttfb_s": 1.0, "mb_s_overall": 10.0, "mb_s_p50_10s": 10.0, "resume_http_status": 206,
        "content_range_raw": "1-2/3", "resume_offset_ok": True, "md5_ok": True, "content_md5_matches": True,
    }
    monkeypatch.setattr(g, "READ_RATE_PATCHES", 64)
    monkeypatch.setattr(g, "READ_RATE_WORKERS", (0, 2))
    monkeypatch.setattr(g, "RAW_REGION_COUNT", 8)
    role = g.measure_role("A_j2k", entry, net, tmp_path, tmp_path / "processed")
    assert role["openslide"]["open_ok"] is True and role["openslide"]["level_count"] >= 1
    assert isinstance(role["openslide"]["thumbnail_s"], float)
    manifest = role["manifest"]
    assert manifest["tissue_patches"] > 0 and manifest["grid_candidates"] >= manifest["tissue_patches"]
    assert manifest["mpp_tolerance_applied"] is False  # CMU-1 (MPP 0.499) is finer than the 0.5 target: no clamp needed
    assert isinstance(manifest["effective_mpp_x"], float)
    assert role["read_rate"]["num_workers_0"]["patches_per_second"] > 0
    assert role["read_rate"]["num_workers_2"]["patches"] == 64
    assert role["raw_read_region_512"]["patches_per_second"] > 0
    assert role["honesty_level"] == "REAL-VERIFIED"
    env = g.build_report_envelope(
        selection={"data_release": "r", "roles": {"A_j2k": {}, "B_jpeg40x": {}}, "blocked_reason": None},
        role_results={"A_j2k": role, "B_jpeg40x": role},
        head_status=400,
    )
    spikelib.sanitize(env, forbid_internal_ids=True)
    assert env["decision"]["recommended"]["j2k_usable"] is True
    # nothing was written into the real processed directory
    assert (tmp_path / "processed").is_dir()


def test_measure_role_without_a_verified_download_is_blocked(tmp_path):
    entry = {"gdc_file_id": FAKE_UUID_A, "file_name": "slide.svs"}
    role = g.measure_role("A_j2k", entry, None, tmp_path, tmp_path / "processed")
    assert role["honesty_level"] == "BLOCKED"
    assert role["network"]["blocked_reason"] == "download_not_verified"
    failed = g.measure_role("B_jpeg40x", entry, {"published": False, "error_code": "ReadTimeout"}, tmp_path, tmp_path / "processed")
    assert failed["honesty_level"] == "BLOCKED"
