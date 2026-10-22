"""SPK-04: direct GDC download, Range resume, MD5 and OpenSlide decode (ADR-31 draft).

Operator-run measurement script (not pytest, not product code). Three subcommands:

``select``
    Metadata only: the GDC ``/status`` data release, the DATASET 1.1 DX file listing
    and 4 Range reads per probed file (TIFF header -> first IFD -> ImageDescription).
    Picks the role slides ``A_j2k`` (JPEG 2000), ``B_jpeg40x`` (Aperio JPEG, MPP < 0.30)
    and, with ``--include-20x``, ``C_20x`` (MPP in (0.5000, 0.5263]). The selection holds
    GDC IDs and file names, so it is written to the git-ignored ``data/spikes/gdc/``.
``download``
    One slide at a time into the Phase 6 D-34 layout
    ``<raw>/tcga_nsclc/slides/<gdc_file_id>/<file_name>``: streamed to ``.part``,
    deliberately closed at ``--interrupt-at-mib``, resumed with ``Range: bytes=<len>-``
    (206 + adjacent Content-Range required), MD5 checked against the metadata and
    ``Content-MD5``, then ``os.replace`` and the ``.verified.json`` sidecar.
``report``
    OpenSlide open and decode, the tolerance-aware ``prepare_manifest`` (04-02) into
    ``data/spikes/gdc/processed`` (never ``data/processed``), ManifestPatchDataset and raw
    ``read_region`` rates, and the committed role-labelled JSON.

    src/backend/.venv/bin/python experiments/spikes/spike_gdc_download.py select --out data/spikes/gdc/selection.json
    src/backend/.venv/bin/python experiments/spikes/spike_gdc_download.py download --selection data/spikes/gdc/selection.json
    src/backend/.venv/bin/python experiments/spikes/spike_gdc_download.py report --selection data/spikes/gdc/selection.json \\
        --out experiments/benchmarks/gdc_download.json

``select`` and ``download`` touch the network and need the user's approval (04-04 Task 6);
``--help`` and the offline logic tests do not. The module is torch-free except inside the
``report`` dataset read-rate step. The committed JSON carries role labels only: no GDC
ID, file name, barcode, path or URL (D-04, R-27, R-43). Exit codes: 0 done, 1 a download
or probe failed, 2 bad argument, path or refused guard (nothing downloaded).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import statistics
import struct
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Iterable, Iterator, Mapping, Sequence

import httpx

_HERE = Path(__file__).resolve().parent
for _path in (_HERE, _HERE.parent):  # spikelib, and experiments/ for prepare_features (04-02)
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import spikelib  # noqa: E402

SPIKE_ID = "SPK-04"
ADR = "ADR-31"
RESULT_NAME = "gdc_download"
GDC_API = "https://api.gdc.cancer.gov"  # code only; never written to JSON
USER_AGENT = "wsi-cancer-subtyping-spike/1 (SPK-04 feasibility spike; course project)"
ROLE_LABELS = ("A_j2k", "B_jpeg40x", "C_20x")
CONTENT_RANGE_RE = re.compile(r"^(?:bytes\s+)?(\d+)-(\d+)/(\d+|\*)$")  # Phase 6 D-36
C_MPP_MIN_EXCL = 0.5000
C_MPP_MAX_INCL = 0.5263
B_MPP_MAX_EXCL = 0.30
CHUNK = 8 * 2**20
GIB = 2**30
DISK_MARGIN_NUM, DISK_MARGIN_DEN = 11, 10  # free space >= size x 1.1, in integer arithmetic
DOWNLOADER = "spike/1"
SELECTION_SCHEMA = "spike-selection/1"
LOCAL_RESULTS_SCHEMA = "spike-gdc-local/1"
WINDOW_S = 10.0
DEFAULT_INTERRUPT_MIB = 64
DEFAULT_MAX_TOTAL_GIB = 2.5
DEFAULT_MAX_SLIDE_GIB = 1.5
DEFAULT_MAX_PROBES = 20
MAX_IFD_ENTRIES = 4096
MAX_DESCRIPTION_BYTES = 1 << 20
READ_RATE_PATCHES = 512
READ_RATE_WORKERS = (0, 2, 4)
RAW_REGION_COUNT = 64
RAW_REGION_SIZE = 512

UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
FILE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*\.svs$", re.IGNORECASE)

# DATASET 1.1: the DX filter (files endpoint). Code only.
DX_FILTER: dict[str, Any] = {
    "op": "and",
    "content": [
        {"op": "in", "content": {"field": "cases.project.project_id", "value": ["TCGA-LUAD", "TCGA-LUSC"]}},
        {"op": "in", "content": {"field": "data_type", "value": ["Slide Image"]}},
        {"op": "in", "content": {"field": "experimental_strategy", "value": ["Diagnostic Slide"]}},
        {"op": "in", "content": {"field": "data_format", "value": ["SVS"]}},
        {"op": "in", "content": {"field": "access", "value": ["open"]}},
    ],
}
LISTING_FIELDS = "file_id,file_name,md5sum,file_size,cases.submitter_id"


class DownloadError(RuntimeError):
    """A download step failed in a way that must not publish a slide (the .part may remain)."""


class ProbeError(RuntimeError):
    """A header probe could not read the requested byte range."""


def error_code(exc: BaseException) -> str:
    """Exception class name only: messages can carry paths and file names (R-27)."""
    return type(exc).__name__


# --------------------------------------------------------------------------- pure helpers
def parse_content_range(value: str | None) -> tuple[int, int, int | None]:
    """Parse ``[bytes ]start-end/total`` (GDC omits the unit); ``*`` total -> None."""
    if not isinstance(value, str):
        raise ValueError("Content-Range is missing")
    match = CONTENT_RANGE_RE.match(value.strip())
    if match is None:
        raise ValueError("Content-Range is malformed")
    start, end = int(match.group(1)), int(match.group(2))
    if end < start:
        raise ValueError("Content-Range end precedes start")
    total = None if match.group(3) == "*" else int(match.group(3))
    return start, end, total


_COMPRESSION_RE = re.compile(r"\b(J2K|JP2K|JPEG)\b", re.IGNORECASE)
_MPP_RE = re.compile(r"\bMPP\s*=\s*([0-9]*\.?[0-9]+)")
_APPMAG_RE = re.compile(r"\bAppMag\s*=\s*([0-9]*\.?[0-9]+)")


def parse_aperio_description(description: str | None) -> dict[str, Any]:
    """Compression, MPP and AppMag from an Aperio ``ImageDescription`` (None when absent)."""
    text = description or ""
    compression = None
    found = _COMPRESSION_RE.search(text)
    if found:
        compression = "J2K" if found.group(1).upper() in ("J2K", "JP2K") else "JPEG"
    mpp = _MPP_RE.search(text)
    mag = _APPMAG_RE.search(text)
    app_mag: int | float | None = None
    if mag:
        value = float(mag.group(1))
        app_mag = int(value) if value == int(value) else value
    return {
        "vendor": "aperio" if text.lstrip().lower().startswith("aperio") else "unknown",
        "compression": compression,
        "mpp": float(mpp.group(1)) if mpp else None,
        "app_mag": app_mag,
    }


def _tiff_layout(head: bytes) -> tuple[str, bool, int] | None:
    """(struct byte order, is_bigtiff, first IFD offset) from the first 8 or 16 bytes."""
    if len(head) < 8:
        return None
    order = {b"II": "<", b"MM": ">"}.get(head[:2])
    if order is None:
        return None
    magic = struct.unpack(order + "H", head[2:4])[0]
    if magic == 42:
        return order, False, struct.unpack(order + "I", head[4:8])[0]
    if magic == 43 and len(head) >= 16:
        bytesize, _zero = struct.unpack(order + "HH", head[4:8])
        if bytesize != 8:
            return None
        return order, True, struct.unpack(order + "Q", head[8:16])[0]
    return None


def _describe(read: Callable[[int, int], bytes]) -> str | None:
    """Walk header -> IFD count -> IFD entries -> tag 270 value with ``read(start, length)``.

    Four reads for a classic TIFF whose description is stored out of line (the SVS case).
    Short reads, a missing tag or an implausible size give None (never an exception).
    """
    layout = _tiff_layout(read(0, 16))
    if layout is None:
        return None
    order, big, ifd_offset = layout
    count_size, entry_size = (8, 20) if big else (2, 12)
    raw = read(ifd_offset, count_size)
    if len(raw) != count_size:
        return None
    entries_n = struct.unpack(order + ("Q" if big else "H"), raw)[0]
    if not 0 < entries_n <= MAX_IFD_ENTRIES:
        return None
    entries = read(ifd_offset + count_size, entries_n * entry_size)
    if len(entries) != entries_n * entry_size:
        return None
    entry_fmt = order + ("HHQ8s" if big else "HHI4s")
    inline_cap = 8 if big else 4
    for index in range(entries_n):
        tag, kind, count, field = struct.unpack(entry_fmt, entries[index * entry_size : (index + 1) * entry_size])
        if tag != 270:
            continue
        if kind != 2 or not 0 < count <= MAX_DESCRIPTION_BYTES:
            return None
        if count <= inline_cap:
            value = field[:count]
        else:
            offset = struct.unpack(order + ("Q" if big else "I"), field[: 8 if big else 4])[0]
            value = read(offset, count)
            if len(value) != count:
                return None
        return value.rstrip(b"\x00").decode("utf-8", errors="replace")
    return None


def read_tiff_image_description(data: bytes) -> str | None:
    """ImageDescription (tag 270) of the first IFD from the leading bytes of a TIFF."""
    if not isinstance(data, (bytes, bytearray)):
        return None
    return _describe(lambda start, length: bytes(data[start : start + length]))


def probe_image_description(read_range: Callable[[int, int], bytes]) -> str | None:
    """Same walk over HTTP: ``read_range(start, end_inclusive)`` is one Range request each."""
    return _describe(lambda start, length: read_range(start, start + length - 1))


def c_role_mpp_ok(mpp: float | None) -> bool:
    """Role C window (0.5000, 0.5263], compared on the raw float: lower bound excluded."""
    return mpp is not None and C_MPP_MIN_EXCL < mpp <= C_MPP_MAX_INCL


def _role_matches(entry: Mapping[str, Any], role: str) -> bool:
    mpp = entry.get("mpp")
    if role == "A_j2k":
        return entry.get("compression") == "J2K"
    if role == "B_jpeg40x":
        return entry.get("compression") == "JPEG" and mpp is not None and mpp < B_MPP_MAX_EXCL
    return c_role_mpp_ok(mpp)


def select_candidates(files: Iterable[Mapping[str, Any]], role: str) -> list[Mapping[str, Any]]:
    """Probed files that fit ``role``, smallest first, ties broken by gdc_file_id ascending."""
    if role not in ROLE_LABELS:
        raise ValueError(f"unknown role: {role!r}")
    matching = [entry for entry in files if _role_matches(entry, role)]
    return sorted(matching, key=lambda entry: (int(entry["size"]), str(entry["gdc_file_id"])))


def choose_role_a(
    probed: Sequence[Mapping[str, Any]], *, prefer_id: str | None, max_slide_bytes: int
) -> Mapping[str, Any] | None:
    """The preferred case if J2K and small enough, else the smallest probed J2K within the limit."""
    if prefer_id:
        for entry in probed:
            if (
                entry.get("gdc_file_id") == prefer_id
                and entry.get("compression") == "J2K"
                and int(entry["size"]) <= max_slide_bytes
            ):
                return entry
    for entry in select_candidates(probed, "A_j2k"):
        if int(entry["size"]) <= max_slide_bytes:
            return entry
    return None


def choose_role(probed: Sequence[Mapping[str, Any]], role: str, *, max_slide_bytes: int) -> Mapping[str, Any] | None:
    for entry in select_candidates(probed, role):
        if int(entry["size"]) <= max_slide_bytes:
            return entry
    return None


def evaluate_selection(roles: Mapping[str, Any], *, include_20x: bool) -> dict[str, Any]:
    """BLOCKED reason of a selection (None when A and B exist); C is optional."""
    reason: str | None = None
    if not roles:
        reason = "empty_selection"
    elif "A_j2k" not in roles:
        reason = "no_j2k_candidate"
    elif "B_jpeg40x" not in roles:
        reason = "no_jpeg40x_candidate"
    return {"blocked_reason": reason, "missing_optional": ["C_20x"] if include_20x and "C_20x" not in roles else []}


@dataclass(frozen=True)
class BudgetVerdict:
    ok: bool
    reason: str | None
    total_bytes: int
    max_total_bytes: int
    required_free_bytes: int


def gib_to_bytes(value: float) -> int:
    return int(Fraction(str(value)) * GIB)


def gib(nbytes: int) -> float:
    return nbytes / GIB


def budget_ok(sizes: Sequence[int], max_total_gib: float, free_bytes: int) -> BudgetVerdict:
    """Inclusive guards: total <= max, free >= total x 1.1 (integer arithmetic, no float rounding)."""
    total = sum(int(size) for size in sizes)
    limit = gib_to_bytes(max_total_gib)
    required = -(-total * DISK_MARGIN_NUM // DISK_MARGIN_DEN)
    reason: str | None = None
    if not sizes:
        reason = "empty_selection"
    elif total > limit:
        reason = "total_exceeds_budget"
    elif free_bytes < required:
        reason = "insufficient_free_disk"
    return BudgetVerdict(reason is None, reason, total, limit, required)


def max_slide_ok(size: int, max_slide_gib: float) -> bool:
    return int(size) <= gib_to_bytes(max_slide_gib)


def resume_offset_ok(start: int | None, part_len: int) -> bool:
    """A resume is accepted only when the Content-Range start equals the partial-file length exactly."""
    return start is not None and start == part_len


def md5_equal(a: str | None, b: str | None) -> bool:
    if not a or not b:
        return False
    return a.strip().lower() == b.strip().lower()


def mb_per_s(nbytes: int, seconds: float) -> float | None:
    """Decimal MB/s (bytes / 1e6 / seconds); None when no time elapsed."""
    if seconds is None or seconds <= 0:
        return None
    return round(nbytes / 1e6 / seconds, 3)


def window_rates(events: Sequence[tuple[float, int]], total_seconds: float, window_s: float = WINDOW_S) -> list[float]:
    """MB/s of every COMPLETE ``window_s`` window; ``events`` are (seconds since start, bytes)."""
    complete = int(total_seconds // window_s)
    sums = [0] * complete
    for moment, nbytes in events:
        index = int(moment // window_s)
        if index < complete:
            sums[index] += nbytes
    return [round(total / window_s / 1e6, 3) for total in sums]


def median_rate(rates: Sequence[float]) -> float | None:
    return round(statistics.median(rates), 3) if rates else None


def md5_file(path: Path, chunk: int = CHUNK) -> str:
    digest = hashlib.md5()  # noqa: S324 - integrity check against the GDC-published MD5, not security
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(chunk), b""):
            digest.update(block)
    return digest.hexdigest()


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sidecar_payload(
    *, gdc_file_id: str, file_name: str, md5: str, size: int, gdc_data_release: str, verified_at: str
) -> dict[str, Any]:
    """Phase 6 D-34 sidecar; ``downloader`` marks it as a Phase 4 spike (accepted by Phase 6 D-35)."""
    return {
        "gdc_file_id": gdc_file_id,
        "file_name": file_name,
        "md5": md5,
        "size": int(size),
        "gdc_data_release": gdc_data_release,
        "verified_at": verified_at,
        "downloader": DOWNLOADER,
    }


def slides_root(raw_root: Path) -> Path:
    return Path(raw_root) / "tcga_nsclc" / "slides"


def sidecar_path(raw_root: Path, gdc_file_id: str) -> Path:
    return slides_root(raw_root) / gdc_file_id / ".verified.json"


def slide_paths(raw_root: Path, gdc_file_id: str, file_name: str) -> tuple[Path, Path]:
    """(final, part) in the Phase 6 D-34 layout; unsafe identities raise ValueError (D-13a)."""
    if not isinstance(gdc_file_id, str) or not UUID_RE.match(gdc_file_id):
        raise ValueError("gdc_file_id is not a GDC UUID")
    if not isinstance(file_name, str) or not FILE_NAME_RE.match(file_name):
        raise ValueError("file_name is not a plain .svs file name")
    root = slides_root(raw_root)
    final = root / gdc_file_id / file_name
    resolved_root = root.resolve()
    if not final.resolve().is_relative_to(resolved_root):
        raise ValueError("slide path escapes the slides root")
    return final, final.with_name(final.name + ".part")


def slide_ref_for(gdc_file_id: str, file_name: str) -> str:
    """Registry-relative slide reference (hashed into the internal slide ID, never written out)."""
    return str(PurePosixPath("tcga_nsclc") / "slides" / gdc_file_id / file_name)


# --------------------------------------------------------------------------- download
@dataclass(frozen=True)
class DownloadTask:
    gdc_file_id: str
    file_name: str
    md5: str
    size: int


def write_stream(
    chunks: Iterable[bytes],
    part: Path,
    *,
    limit_bytes: int | None,
    append: bool = False,
    on_chunk: Callable[[int], None] | None = None,
) -> tuple[int, bool]:
    """Write ``chunks`` to ``part``; stop at exactly ``limit_bytes`` (even mid-chunk).

    Returns (bytes written by this call, whether the limit stopped the stream).
    """
    written = 0
    interrupted = False
    with open(part, "ab" if append else "wb") as handle:
        for chunk in chunks:
            if limit_bytes is not None and written + len(chunk) >= limit_bytes:
                chunk = chunk[: limit_bytes - written]
                interrupted = True
            handle.write(chunk)
            written += len(chunk)
            if on_chunk is not None and chunk:
                on_chunk(len(chunk))
            if interrupted:
                break
        handle.flush()
        os.fsync(handle.fileno())
    return written, interrupted


def effective_interrupt(requested: int, size: int) -> tuple[int, bool]:
    """The deliberate interrupt byte; a slide not larger than it is interrupted at half its size."""
    if requested <= 0:
        raise ValueError("interrupt must be positive")
    if requested < size:
        return requested, False
    return size // 2, True


def _write_sidecar(raw_root: Path, task: DownloadTask, release: str) -> None:
    path = sidecar_path(raw_root, task.gdc_file_id)
    payload = sidecar_payload(
        gdc_file_id=task.gdc_file_id,
        file_name=task.file_name,
        md5=task.md5.lower(),
        size=task.size,
        gdc_data_release=release,
        verified_at=_utc_now(),
    )
    tmp = path.with_name(path.name + f".tmp-{uuid.uuid4().hex[:8]}")
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def download_role(
    client: httpx.Client,
    task: DownloadTask,
    raw_root: Path,
    *,
    release: str,
    interrupt_at_bytes: int,
    chunk_bytes: int = CHUNK,
    api_base: str = GDC_API,
) -> dict[str, Any]:
    """Stream, deliberately interrupt, resume, verify and publish one slide; returns its network record.

    The final name only ever appears through ``os.replace`` after the MD5 checks. A resume
    that is not a 206 with an adjacent Content-Range is recorded and the file restarts
    from byte 0. Any other resume status raises DownloadError and leaves just the .part.
    """
    final, part = slide_paths(raw_root, task.gdc_file_id, task.file_name)
    final.parent.mkdir(parents=True, exist_ok=True)
    part.unlink(missing_ok=True)
    url = f"{api_base}/data/{task.gdc_file_id}"
    interrupt, clamped = effective_interrupt(interrupt_at_bytes, task.size)

    events: list[tuple[float, int]] = []
    timeline = 0.0
    network_bytes = 0
    net: dict[str, Any] = {"size_bytes": task.size, "size_gib": round(gib(task.size), 3)}

    def open_stream(request: httpx.Request) -> tuple[httpx.Response, float, float]:
        """Send ``request`` with a streamed body; returns (response, request start, TTFB seconds)."""
        started = time.perf_counter()
        response = client.send(request, stream=True)
        return response, started, time.perf_counter() - started

    # ---- stage 1: plain GET, interrupted on purpose
    response, started, ttfb = open_stream(client.build_request("GET", url))
    try:
        if response.status_code != 200:
            raise DownloadError(f"initial GET answered HTTP {response.status_code}")
        net["ttfb_s"] = round(ttfb, 3)
        offset = timeline
        written, interrupted = write_stream(
            response.iter_raw(chunk_bytes),
            part,
            limit_bytes=interrupt,
            on_chunk=lambda n: events.append((offset + time.perf_counter() - started, n)),
        )
    finally:
        response.close()  # the deliberate close at the interrupt byte
    timeline += time.perf_counter() - started
    network_bytes += written
    net.update({"interrupt_at_bytes": interrupt, "interrupt_clamped": clamped})
    if not interrupted:
        raise DownloadError("the body ended before the interrupt byte")

    # ---- stage 2: resume
    part_len = part.stat().st_size
    request = client.build_request("GET", url, headers={"Range": f"bytes={part_len}-"})
    response, started, ttfb2 = open_stream(request)
    net["ttfb_resume_s"] = round(ttfb2, 3)
    net["resume_http_status"] = response.status_code
    net["content_range_raw"] = None
    net["resume_offset_ok"] = False
    net["content_range_total_ok"] = None
    net["restarted_from_zero"] = False
    content_md5 = response.headers.get("Content-MD5")
    try:
        if response.status_code == 206:
            raw_range = response.headers.get("Content-Range")
            net["content_range_raw"] = raw_range
            try:
                start, _end, total = parse_content_range(raw_range)
            except ValueError:
                start, total = None, None
            net["resume_offset_ok"] = resume_offset_ok(start, part_len)
            net["content_range_total_ok"] = None if total is None else total == task.size
            if net["resume_offset_ok"] and net["content_range_total_ok"] is not False:
                offset = timeline
                written, _ = write_stream(
                    response.iter_raw(chunk_bytes),
                    part,
                    limit_bytes=None,
                    append=True,
                    on_chunk=lambda n: events.append((offset + time.perf_counter() - started, n)),
                )
                timeline += time.perf_counter() - started
                network_bytes += written
                response.close()
            else:
                response.close()
                timeline += time.perf_counter() - started
                net["restarted_from_zero"] = True
                response, started, _ = open_stream(client.build_request("GET", url))
                content_md5 = response.headers.get("Content-MD5")
                if response.status_code != 200:
                    raise DownloadError(f"restart GET answered HTTP {response.status_code}")
                part.unlink(missing_ok=True)
                offset = timeline
                written, _ = write_stream(
                    response.iter_raw(chunk_bytes),
                    part,
                    limit_bytes=None,
                    on_chunk=lambda n: events.append((offset + time.perf_counter() - started, n)),
                )
                timeline += time.perf_counter() - started
                network_bytes += written
        elif response.status_code == 200:  # the server ignored Range: truncate and take the whole body
            net["restarted_from_zero"] = True
            part.unlink(missing_ok=True)
            offset = timeline
            written, _ = write_stream(
                response.iter_raw(chunk_bytes),
                part,
                limit_bytes=None,
                on_chunk=lambda n: events.append((offset + time.perf_counter() - started, n)),
            )
            timeline += time.perf_counter() - started
            network_bytes += written
        else:
            raise DownloadError(f"resume GET answered HTTP {response.status_code}")
    finally:
        response.close()

    # ---- verify, then publish
    actual_size = part.stat().st_size
    md5_ok = md5_equal(md5_file(part), task.md5)
    content_md5_matches = None if content_md5 is None else md5_equal(content_md5, task.md5)
    size_ok = actual_size == task.size
    rates = window_rates(events, timeline)
    net.update(
        {
            "bytes_transferred": network_bytes,
            "stream_seconds": round(timeline, 3),
            "mb_s_overall": mb_per_s(network_bytes, timeline),
            "mb_s_p50_10s": median_rate(rates),
            "windows_10s": len(rates),
            "md5_ok": md5_ok,
            "size_ok": size_ok,
            "content_md5_matches": content_md5_matches,
        }
    )
    if md5_ok and size_ok and content_md5_matches is not False:
        os.replace(part, final)
        _write_sidecar(raw_root, task, release)
        net["published"] = True
    else:
        part.unlink(missing_ok=True)
        net["published"] = False
    return net


# --------------------------------------------------------------------------- GDC access (network)
def _client() -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"},
        timeout=httpx.Timeout(30.0, read=120.0),
        follow_redirects=True,
    )


def make_range_reader(client: httpx.Client, url: str) -> Callable[[int, int], bytes]:
    """Range reader that refuses a non-206 answer before reading any body (never a full download)."""

    def read_range(start: int, end: int) -> bytes:
        want = end - start + 1
        with client.stream("GET", url, headers={"Range": f"bytes={start}-{end}"}) as response:
            if response.status_code != 206:
                raise ProbeError(f"probe answered HTTP {response.status_code}")
            data = b""
            for block in response.iter_raw(8192):
                data += block
                if len(data) >= want:
                    break
            return data[:want]

    return read_range


def list_dx_files(client: httpx.Client) -> tuple[list[dict[str, Any]], int | None]:
    """The DATASET 1.1 DX listing as plain dicts (id, name, md5, size, case) and the reported total."""
    body = {"filters": DX_FILTER, "fields": LISTING_FIELDS, "size": 2000}
    response = client.post(f"{GDC_API}/files", json=body)
    response.raise_for_status()
    payload = response.json().get("data", {})
    files = []
    for hit in payload.get("hits", []):
        cases = hit.get("cases") or [{}]
        files.append(
            {
                "gdc_file_id": hit["file_id"],
                "file_name": hit["file_name"],
                "md5sum": hit["md5sum"],
                "size": int(hit["file_size"]),
                "case": (cases[0] or {}).get("submitter_id"),
            }
        )
    total = (payload.get("pagination") or {}).get("total")
    return files, total


def _entry_public(entry: Mapping[str, Any]) -> dict[str, Any]:
    return {key: entry.get(key) for key in ("gdc_file_id", "file_name", "md5sum", "size", "compression", "mpp", "app_mag")}


def _write_json_atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp-{uuid.uuid4().hex[:8]}")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _resolve(value: str | os.PathLike[str], kind: str) -> Path | None:
    try:
        return spikelib.resolve_cli_path(value, kind=kind)
    except spikelib.SpikePathError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return None


def cmd_select(args: argparse.Namespace) -> int:
    out = _resolve(args.out, "local_artifact")
    if out is None:
        return 2
    if args.max_probes < 1 or args.max_slide_gib <= 0 or args.min_slide_mib < 0:
        print("error: --max-probes must be >= 1, --max-slide-gib > 0 and --min-slide-mib >= 0", file=sys.stderr)
        return 2
    max_slide_bytes = gib_to_bytes(args.max_slide_gib)
    min_slide_bytes = args.min_slide_mib * 2**20
    notes: list[str] = []
    probed: list[dict[str, Any]] = []
    with _client() as client:
        status = client.get(f"{GDC_API}/status")
        status.raise_for_status()
        release = str(status.json().get("data_release"))
        files, total = list_dx_files(client)
        if total is not None and total > len(files):
            notes.append("the listing was truncated by the page size")
        pool = sorted(
            (f for f in files if min_slide_bytes <= f["size"] <= max_slide_bytes),
            key=lambda f: (f["size"], f["gdc_file_id"]),
        )
        to_probe = pool[: args.max_probes]
        prefer_id = None
        if args.prefer_case:
            wanted = args.prefer_case.strip().lower()
            matches = [f for f in pool if (f.get("case") or "").lower() == wanted]
            if matches:
                prefer_id = matches[0]["gdc_file_id"]
                if matches[0] not in to_probe:
                    to_probe = [matches[0], *to_probe]  # the preferred case is probed in addition
            else:
                notes.append("the preferred case has no file within the size limits")
        failures = 0
        for entry in to_probe:
            url = f"{GDC_API}/data/{entry['gdc_file_id']}"
            record = {**entry}
            try:
                description = probe_image_description(make_range_reader(client, url))
                record.update(parse_aperio_description(description))
            except (ProbeError, httpx.HTTPError) as exc:
                failures += 1
                record["probe_error"] = error_code(exc)
            probed.append(record)
    usable = [p for p in probed if "probe_error" not in p]
    roles: dict[str, Any] = {}
    chosen = choose_role_a(usable, prefer_id=prefer_id, max_slide_bytes=max_slide_bytes)
    if chosen is not None:
        roles["A_j2k"] = _entry_public(chosen)
    chosen = choose_role(usable, "B_jpeg40x", max_slide_bytes=max_slide_bytes)
    if chosen is not None:
        roles["B_jpeg40x"] = _entry_public(chosen)
    if args.include_20x:
        chosen = choose_role(usable, "C_20x", max_slide_bytes=max_slide_bytes)
        if chosen is not None:
            roles["C_20x"] = _entry_public(chosen)
    verdict = evaluate_selection(roles, include_20x=args.include_20x)
    selection = {
        "schema": SELECTION_SCHEMA,
        "data_release": release,
        "roles": roles,
        "blocked_reason": verdict["blocked_reason"],
        "missing_optional": verdict["missing_optional"],
        "limits": {
            "max_probes": args.max_probes,
            "max_slide_gib": args.max_slide_gib,
            "min_slide_mib": args.min_slide_mib,
        },
        "probed": [
            {k: p.get(k) for k in ("gdc_file_id", "size", "compression", "mpp", "app_mag", "probe_error")} for p in probed
        ],
        "notes": notes,
    }
    _write_json_atomic(out, selection)
    print(f"data release: {release}")
    print(f"probed {len(probed)} files ({failures} probe failures)")
    for label in ROLE_LABELS:
        entry = roles.get(label)
        if entry:
            print(f"  {label}: {entry['size']} bytes ({gib(entry['size']):.3f} GiB), {entry['compression']}, MPP {entry['mpp']}")
        elif label != "C_20x" or args.include_20x:
            print(f"  {label}: none")
    if verdict["blocked_reason"]:
        print(f"BLOCKED: {verdict['blocked_reason']}")
    print(out)
    return 0


def load_selection(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    data = _read_json(path)
    if not isinstance(data, dict) or data.get("schema") != SELECTION_SCHEMA:
        raise ValueError("the selection file is not a spike-selection/1 document")
    return data


def _free_bytes(path: Path) -> int:
    probe = path
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    return shutil.disk_usage(probe).free


def _local_results_path() -> Path:
    return spikelib.spike_local_dir("gdc") / "download_results.json"


def cmd_download(args: argparse.Namespace) -> int:
    selection_path = _resolve(args.selection, "local_artifact")
    dest = _resolve(args.dest or spikelib.raw_dir(), "local_artifact")
    if selection_path is None or dest is None:
        return 2
    try:
        selection = load_selection(selection_path)
    except (OSError, ValueError) as exc:
        print(f"error: {error_code(exc)} while reading the selection", file=sys.stderr)
        return 2
    if selection is None or selection.get("blocked_reason") or not selection.get("roles"):
        print("error: no usable selection (missing, empty or BLOCKED): nothing to download", file=sys.stderr)
        return 2
    tasks: dict[str, DownloadTask] = {}
    try:
        for label in ROLE_LABELS:
            entry = selection["roles"].get(label)
            if entry is None:
                continue
            slide_paths(dest, entry["gdc_file_id"], entry["file_name"])  # D-13a identity check
            tasks[label] = DownloadTask(entry["gdc_file_id"], entry["file_name"], str(entry["md5sum"]), int(entry["size"]))
    except (KeyError, TypeError, ValueError) as exc:
        print(f"error: unsafe or malformed selection entry ({error_code(exc)})", file=sys.stderr)
        return 2
    too_big = [label for label, task in tasks.items() if not max_slide_ok(task.size, args.max_slide_gib)]
    if too_big:
        print(f"error: refused: {', '.join(too_big)} exceed(s) --max-slide-gib {args.max_slide_gib}", file=sys.stderr)
        return 2
    verdict = budget_ok([t.size for t in tasks.values()], args.max_total_gib, _free_bytes(dest))
    if not verdict.ok:
        print(
            f"error: refused ({verdict.reason}): selection {verdict.total_bytes} B, limit {verdict.max_total_bytes} B, "
            f"free space needed {verdict.required_free_bytes} B",
            file=sys.stderr,
        )
        return 2
    release = str(selection.get("data_release"))
    results_path = _local_results_path()
    try:
        results = _read_json(results_path) if results_path.is_file() else {}
    except (OSError, ValueError):
        results = {}
    results.update({"schema": LOCAL_RESULTS_SCHEMA, "data_release": release})
    results.setdefault("roles", {})
    status = 0
    with _client() as client:
        if results.get("head_status") is None:
            first = next(iter(tasks.values()))
            try:  # HEAD is probed once, for the record (expected 400)
                results["head_status"] = client.head(f"{GDC_API}/data/{first.gdc_file_id}").status_code
            except httpx.HTTPError as exc:
                results["head_status"] = None
                results["head_error"] = error_code(exc)
        for label, task in tasks.items():
            final, _part = slide_paths(dest, task.gdc_file_id, task.file_name)
            side = sidecar_path(dest, task.gdc_file_id)
            if final.is_file() and final.stat().st_size == task.size and side.is_file():
                try:
                    if md5_equal(_read_json(side).get("md5"), task.md5):
                        print(f"{label}: already verified, kept the earlier record")
                        results["roles"].setdefault(label, {"skipped": "already_verified"})
                        continue
                except (OSError, ValueError):
                    pass
            print(f"{label}: downloading {task.size} bytes ({gib(task.size):.3f} GiB), one stream")
            interrupt = args.interrupt_at_mib * 2**20
            try:
                net = download_role(client, task, dest, release=release, interrupt_at_bytes=interrupt)
            except (DownloadError, httpx.HTTPError, OSError) as exc:
                status = 1
                net = {"published": False, "error_code": error_code(exc)}
                print(f"{label}: FAILED ({error_code(exc)}); a .part file may remain", file=sys.stderr)
            results["roles"][label] = net
            _write_json_atomic(results_path, results)
            if net.get("published"):
                print(
                    f"{label}: verified  {net['mb_s_overall']} MB/s overall, resume HTTP {net['resume_http_status']} "
                    f"(offset ok: {net['resume_offset_ok']}), md5 ok: {net['md5_ok']}"
                )
    _write_json_atomic(results_path, results)
    print(results_path)
    return status


# --------------------------------------------------------------------------- report
def _walk_levels(node: Any) -> list[str]:
    found: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "honesty_level" and isinstance(value, str):
                found.append(value)
            else:
                found.extend(_walk_levels(value))
    elif isinstance(node, (list, tuple)):
        for value in node:
            found.extend(_walk_levels(value))
    return found


def _walk_blocked(node: Any) -> list[str]:
    found: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "blocked_reason" and isinstance(value, str):
                found.append(value)
            else:
                found.extend(_walk_blocked(value))
    elif isinstance(node, (list, tuple)):
        for value in node:
            found.extend(_walk_blocked(value))
    return found


def role_report(
    label: str,
    *,
    network: dict[str, Any],
    openslide_info: dict[str, Any],
    prepare: dict[str, Any],
    read_rates: dict[str, Any],
    raw_read_region_512: dict[str, Any],
) -> dict[str, Any]:
    if label not in ROLE_LABELS:
        raise ValueError(f"unknown role: {label!r}")
    item = {
        "network": network,
        "openslide": openslide_info,
        "manifest": prepare,
        "read_rate": read_rates,
        "raw_read_region_512": raw_read_region_512,
    }
    item["honesty_level"] = spikelib.weakest_honesty(_walk_levels(item))
    return item


def _network_ok(role: Mapping[str, Any]) -> bool:
    net = role.get("network") or {}
    return (
        net.get("resume_http_status") == 206
        and net.get("resume_offset_ok") is True
        and net.get("md5_ok") is True
        and net.get("content_md5_matches") is True
    )


def _j2k_usable(role: Mapping[str, Any] | None) -> bool | None:
    if role is None:
        return None
    opened = (role.get("openslide") or {}).get("open_ok") is True
    decoded = isinstance((role.get("raw_read_region_512") or {}).get("patches_per_second"), (int, float))
    return bool(opened and decoded)


def build_report_envelope(
    *,
    selection: Mapping[str, Any] | None,
    role_results: Mapping[str, Mapping[str, Any]],
    head_status: int | None,
    start_snapshot: Mapping[str, Any] | None = None,
    notes: Iterable[str] = (),
    unverified: Iterable[str] = (),
) -> dict[str, Any]:
    """The committed ``gdc_download`` envelope: role labels only, never the selection's identities."""
    unknown = [label for label in role_results if label not in ROLE_LABELS]
    if unknown:
        raise ValueError(f"unknown role labels: {unknown!r}")
    packages = ("httpx", "openslide-python", "numpy")
    decision_base: dict[str, Any] = {"adr": ADR}

    def blocked(reason: str, release: str | None) -> dict[str, Any]:
        return spikelib.make_envelope(
            spike_id=SPIKE_ID,
            name=RESULT_NAME,
            results={"data_release": release, "head_status": head_status, "roles": {}},
            decision={"verdict": "blocked", "reasons": [reason], "recommended": {}, **decision_base},
            honesty_level="BLOCKED",
            blocked_reason=reason,
            start_snapshot=dict(start_snapshot or {}),
            packages=packages,
            notes=list(notes),
        )

    if selection is None:
        return blocked("user_declined_download", None)
    release = selection.get("data_release")
    if selection.get("blocked_reason"):
        return blocked(str(selection["blocked_reason"]), release)

    roles = {label: dict(role_results[label]) for label in ROLE_LABELS if label in role_results}
    reasons = sorted(set(_walk_blocked(roles)))
    if "A_j2k" not in roles or len(roles) < 2:
        reasons.append("insufficient_roles")
    level = "BLOCKED" if reasons else "REAL-VERIFIED"
    direct_ok = bool(roles) and all(_network_ok(role) for role in roles.values())
    j2k = _j2k_usable(roles.get("A_j2k"))
    if level == "BLOCKED":
        decision = {"verdict": "blocked", "reasons": reasons, "recommended": {}, **decision_base}
    elif direct_ok:
        decision = {
            "verdict": "direct_api",
            "reasons": ["every role resumed with 206, an adjacent Content-Range and matching MD5 / Content-MD5"],
            "recommended": {"downloader": "direct_gdc_api", "j2k_usable": j2k},
            **decision_base,
        }
    else:
        decision = {
            "verdict": "gdc_client_fallback",
            "reasons": ["at least one role did not resume with a 206 + adjacent Content-Range and verified MD5"],
            "recommended": {"downloader": "gdc_client_fallback", "j2k_usable": j2k},
            **decision_base,
        }
    results = {
        "data_release": release,
        "head_status": head_status,
        "roles": roles,
        "definitions": {
            "mb_s": "decimal MB/s = bytes / 1e6 / seconds; mb_s_overall spans both streams including each TTFB, excluding the MD5 pass",
            "mb_s_p50_10s": "median MB/s over complete 10-second windows of the combined stream timeline (null: no complete window)",
            "resume_offset_ok": "Content-Range start equals the partial-file length exactly (no gap, no overlap)",
        },
    }
    return spikelib.make_envelope(
        spike_id=SPIKE_ID,
        name=RESULT_NAME,
        results=results,
        decision=decision,
        honesty_level=level,
        blocked_reason=", ".join(reasons) if reasons else None,
        start_snapshot=dict(start_snapshot or {}),
        packages=packages,
        unverified=list(unverified),
        notes=list(notes),
    )


def openslide_info(path: Path) -> dict[str, Any]:
    """OpenSlide open, vendor, levels, MPP, objective power, compression and thumbnail time."""
    try:
        import openslide

        osr = openslide.OpenSlide(str(path))
    except Exception as exc:  # noqa: BLE001 - recorded as a failed open, never fabricated
        return {"open_ok": False, "error_code": error_code(exc)}
    try:
        props = osr.properties

        def number(key: str) -> float | None:
            try:
                return float(props[key])
            except (KeyError, TypeError, ValueError):
                return None

        parsed = parse_aperio_description(props.get("tiff.ImageDescription"))
        info: dict[str, Any] = {
            "open_ok": True,
            "vendor": props.get("openslide.vendor"),
            "level_count": int(osr.level_count),
            "level_downsamples": [round(float(d), 4) for d in osr.level_downsamples],
            "level0_width": int(osr.dimensions[0]),
            "level0_height": int(osr.dimensions[1]),
            "mpp_x": number("openslide.mpp-x"),
            "mpp_y": number("openslide.mpp-y"),
            "objective_power": number("openslide.objective-power"),
            "compression": parsed["compression"],
            "app_mag": parsed["app_mag"],
        }
        try:
            from wsi_ai.imaging.tissue_detection import TissueDetectionConfig, read_thumbnail

            started = time.perf_counter()
            read_thumbnail(osr, TissueDetectionConfig().thumbnail_max_dimension)
            info["thumbnail_s"] = round(time.perf_counter() - started, 3)
        except Exception as exc:  # noqa: BLE001
            info["thumbnail_s"] = None
            info["thumbnail_error_code"] = error_code(exc)
        return info
    finally:
        osr.close()


def measure_manifest(slide: Path, slide_ref: str, processed: Path) -> tuple[dict[str, Any], Any]:
    """Tolerance-aware prepare_manifest (04-02) into the spike's own processed dir."""
    from prepare_features import prepare_manifest
    from wsi_ai.imaging.patch_extraction import (
        ExtractionResolutionMode,
        MppOutOfToleranceError,
        PatchCountLimitError,
        PatchExtractionConfig,
    )
    from wsi_ai.imaging.tissue_detection import TissueDetectionConfig
    from wsi_ai.slide_identity import compute_slide_id

    cfg = PatchExtractionConfig(256, 256, ExtractionResolutionMode.TARGET_MPP, 0.5, 0.5, min_tissue_fraction=0.1)
    started = time.perf_counter()
    try:
        manifest, reused = prepare_manifest(slide, compute_slide_id(slide_ref), processed, cfg, TissueDetectionConfig())
    except MppOutOfToleranceError as exc:
        return {"honesty_level": "REAL-VERIFIED", "error_code": "mpp_out_of_tolerance", "slide_mpp_x": exc.slide_mpp_x,
                "slide_mpp_y": exc.slide_mpp_y, "mpp_tolerance": exc.mpp_tolerance}, None
    except PatchCountLimitError as exc:
        return {"honesty_level": "REAL-VERIFIED", "error_code": "candidate_cap_reached", "limit_name": exc.limit_name,
                "limit": exc.limit}, None
    except Exception as exc:  # noqa: BLE001
        return {"honesty_level": "BLOCKED", "blocked_reason": f"prepare_manifest_failed:{error_code(exc)}"}, None
    resolution = manifest.metadata.get("resolution") or {}
    return {
        "prepare_seconds": round(time.perf_counter() - started, 3),
        "manifest_reused": bool(reused),
        "grid_candidates": manifest.metadata.get("total_candidates"),
        "tissue_patches": int(manifest.patch_count),
        "footprint": manifest.metadata.get("footprint"),
        "mpp_tolerance_applied": resolution.get("mpp_tolerance_applied"),
        "effective_mpp_x": resolution.get("effective_mpp_x"),
        "effective_mpp_y": resolution.get("effective_mpp_y"),
        "relative_mpp_error_x": resolution.get("relative_mpp_error_x"),
    }, manifest


def measure_read_rates(slide: Path, manifest: Any) -> dict[str, Any]:
    """ManifestPatchDataset read rate (Phase 3 path incl. the footprint -> 256 LANCZOS resize), workers 0/2/4."""
    if manifest is None:
        return {"honesty_level": "BLOCKED", "blocked_reason": "no_manifest"}
    try:
        from torch.utils.data import DataLoader
        from wsi_ai.features.encoder_specs import DEFAULT_ENCODER_ID, get_encoder_spec
        from wsi_ai.features.patch_dataset import ManifestPatchDataset

        pre = get_encoder_spec(DEFAULT_ENCODER_ID).preprocessing
        count = min(READ_RATE_PATCHES, int(manifest.patch_count))
        out: dict[str, Any] = {"patches": count, "page_cache_warmed": True}

        def run(workers: int) -> dict[str, Any]:
            dataset = ManifestPatchDataset(slide, manifest, pre, indices=range(count))
            kwargs: dict[str, Any] = {"batch_size": 32, "num_workers": workers, "shuffle": False}
            if workers:
                kwargs["prefetch_factor"] = 2
            started = time.perf_counter()
            seen = sum(len(rows) for _, rows in DataLoader(dataset, **kwargs))
            seconds = time.perf_counter() - started
            dataset.close()
            return {"patches": seen, "seconds": round(seconds, 3), "patches_per_second": round(seen / seconds, 1)}

        run(2)  # untimed warm-up pass: later runs read from a warm page cache
        for workers in READ_RATE_WORKERS:
            out[f"num_workers_{workers}"] = run(workers)
        return out
    except Exception as exc:  # noqa: BLE001
        return {"honesty_level": "BLOCKED", "blocked_reason": f"read_rate_failed:{error_code(exc)}"}


def measure_raw_region(slide: Path, manifest: Any) -> dict[str, Any]:
    """Raw ``read_region`` 512x512 level-0 decode rate over evenly spaced tissue (else lattice) positions."""
    try:
        import numpy as np
        import openslide

        osr = openslide.OpenSlide(str(slide))
    except Exception as exc:  # noqa: BLE001
        return {"honesty_level": "BLOCKED", "blocked_reason": f"open_failed:{error_code(exc)}"}
    try:
        width, height = osr.dimensions
        if manifest is not None and int(manifest.patch_count) > 0:
            rows = np.linspace(0, int(manifest.patch_count) - 1, num=min(RAW_REGION_COUNT, int(manifest.patch_count))).astype(int)
            positions = [(int(manifest.patch_record(int(r)).x_level0), int(manifest.patch_record(int(r)).y_level0)) for r in rows]
            source = "evenly_spaced_manifest_tissue_patches"
        else:
            side = 8
            xs = np.linspace(0, max(0, width - RAW_REGION_SIZE), num=side).astype(int)
            ys = np.linspace(0, max(0, height - RAW_REGION_SIZE), num=side).astype(int)
            positions = [(int(x), int(y)) for y in ys for x in xs]
            source = "lattice_without_tissue_filter"
        osr.read_region(positions[0], 0, (RAW_REGION_SIZE, RAW_REGION_SIZE))  # untimed first decode
        started = time.perf_counter()
        for position in positions:
            osr.read_region(position, 0, (RAW_REGION_SIZE, RAW_REGION_SIZE))
        seconds = time.perf_counter() - started
        return {
            "regions": len(positions),
            "region_pixels": RAW_REGION_SIZE,
            "positions": source,
            "seconds": round(seconds, 3),
            "patches_per_second": round(len(positions) / seconds, 1),
            "ms_per_region": round(1000 * seconds / len(positions), 2),
        }
    except Exception as exc:  # noqa: BLE001
        return {"honesty_level": "BLOCKED", "blocked_reason": f"raw_read_failed:{error_code(exc)}"}
    finally:
        osr.close()


def measure_role(label: str, entry: Mapping[str, Any], local: Mapping[str, Any] | None, raw_root: Path, processed: Path) -> dict[str, Any]:
    """Report one downloaded role; nothing identifying leaves this function."""
    network: dict[str, Any] = dict(local or {})
    if not network or network.get("published") is not True:
        network.setdefault("published", False)
        network.update({"honesty_level": "BLOCKED", "blocked_reason": "download_not_verified"})
        slide = None
    else:
        slide, _part = slide_paths(raw_root, entry["gdc_file_id"], entry["file_name"])
        if not slide.is_file():
            network.update({"honesty_level": "BLOCKED", "blocked_reason": "slide_file_missing"})
            slide = None
    if slide is None:
        blocked = {"honesty_level": "BLOCKED", "blocked_reason": "slide_not_downloaded"}
        return role_report(label, network=network, openslide_info=blocked, prepare=blocked, read_rates=blocked,
                           raw_read_region_512=blocked)
    for key in ("error_code",):
        network.pop(key, None)
    info = openslide_info(slide)
    prepare, manifest = measure_manifest(slide, slide_ref_for(entry["gdc_file_id"], entry["file_name"]), processed)
    return role_report(
        label,
        network=network,
        openslide_info=info,
        prepare=prepare,
        read_rates=measure_read_rates(slide, manifest),
        raw_read_region_512=measure_raw_region(slide, manifest),
    )


def cmd_report(args: argparse.Namespace) -> int:
    out = _resolve(args.out, "benchmark_out")
    selection_path = _resolve(args.selection, "local_artifact")
    dest = _resolve(args.dest or spikelib.raw_dir(), "local_artifact")
    if out is None or selection_path is None or dest is None:
        return 2
    start = spikelib.conditions_snapshot()  # at the start of the run, before anything is measured
    try:
        selection = load_selection(selection_path)
    except (OSError, ValueError) as exc:
        print(f"error: {error_code(exc)} while reading the selection", file=sys.stderr)
        return 2
    notes: list[str] = []
    role_results: dict[str, dict[str, Any]] = {}
    head_status = None
    if selection is not None and not selection.get("blocked_reason"):
        results_path = _local_results_path()
        try:
            local = _read_json(results_path) if results_path.is_file() else {}
        except (OSError, ValueError):
            local = {}
        head_status = local.get("head_status")
        processed = spikelib.spike_local_dir("gdc") / "processed"
        for label in ROLE_LABELS:
            entry = (selection.get("roles") or {}).get(label)
            if entry:
                print(f"measuring {label} ...")
                role_results[label] = measure_role(label, entry, (local.get("roles") or {}).get(label), dest, processed)
        notes.append("page cache warmed by an untimed read pass before the read-rate runs")
    env = build_report_envelope(
        selection=selection,
        role_results=role_results,
        head_status=head_status,
        start_snapshot=start,
        notes=notes,
        unverified=[
            "one run on one network path at one time of day: rates vary with GDC load",
            "decode rates cover the sampled regions only, not a whole-slide pass",
            "download rates depend on the slide sizes chosen by the smallest-first selection",
        ],
    )
    path = spikelib.write_result(out, env)
    print(path)
    return 0


# --------------------------------------------------------------------------- CLI
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    select = sub.add_parser("select", help="header-probe GDC slides and pick the A/B/C role slides (network, approval needed)")
    select.add_argument("--prefer-case", default=None, help="case to try first for role A (supplied at run time, never hard-coded)")
    select.add_argument("--include-20x", action="store_true", help="also pick the optional 20x role C")
    select.add_argument("--max-probes", type=int, default=DEFAULT_MAX_PROBES)
    select.add_argument("--max-slide-gib", type=float, default=DEFAULT_MAX_SLIDE_GIB)
    select.add_argument("--min-slide-mib", type=int, default=0, help="ignore slides smaller than this (default 0: smallest-first)")
    select.add_argument("--out", required=True, help="selection JSON inside data/ (git-ignored)")
    download = sub.add_parser("download", help="download the selected slides with a deliberate interrupt and resume (network, approval needed)")
    download.add_argument("--selection", required=True)
    download.add_argument("--interrupt-at-mib", type=int, default=DEFAULT_INTERRUPT_MIB)
    download.add_argument("--max-total-gib", type=float, default=DEFAULT_MAX_TOTAL_GIB)
    download.add_argument("--max-slide-gib", type=float, default=DEFAULT_MAX_SLIDE_GIB)
    download.add_argument("--dest", default=None, help="raw data root (default: the raw data directory)")
    report = sub.add_parser("report", help="OpenSlide, manifest and decode measurements -> committed JSON")
    report.add_argument("--selection", required=True)
    report.add_argument("--out", required=True, help="result JSON inside experiments/benchmarks")
    report.add_argument("--dest", default=None, help="raw data root (default: the raw data directory)")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "select":
        return cmd_select(args)
    if args.command == "download":
        return cmd_download(args)
    return cmd_report(args)


if __name__ == "__main__":
    sys.exit(main())
