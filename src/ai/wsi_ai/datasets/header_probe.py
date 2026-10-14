"""Remote TIFF-header probe for the TCGA-NSCLC frame (Phase 6, D-17, D-18).

Measures the scan facts of every candidate slide (MPP, AppMag, scanner, scan date, compression,
dimensions) with HTTP ``Range`` reads of the first few KiB of each file, so the magnification policy
(D-19) can be applied before any slide is downloaded.  No pixels are ever fetched: at most
``max_requests`` (4) Range reads and ``max_total_bytes`` (64 KiB) per file.

Layers:

``probe_remote_header``
    One file -> one D-17 record (``status`` ``ok`` or ``error`` with an ``error_code``).  Per-file
    failures never raise; the record carries a code only (no URL, file name or exception text).
``run_probe``
    Probe many files and append one canonical JSON line per file, plus ``probed_at``, to the
    non-canonical working log ``qc/headers.jsonl`` (resumable: ``ok`` files are skipped).
``finalize_headers`` / ``header_summary``
    Reduce the working log to the canonical ``qc/headers_v1.jsonl`` (last record per file, sorted,
    no timestamps) and the class tables of ``qc/header_summary_v1.json``.

Standard library plus ``httpx`` (for the transport error type) and ``wsi_ai.datasets`` only: no torch,
no OpenSlide.  Privacy (RESEARCH C6): records come from :mod:`wsi_ai.datasets.tiff_header`, which keeps
an allowlist of scanner facts; the raw ``ImageDescription`` and the ``Filename``/``Title``/``User`` values
never reach a record, the log or an error message.
"""

from __future__ import annotations

import csv
import json
import threading
import time
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from wsi_ai.datasets import cohort_io
from wsi_ai.datasets.errors import QcError
from wsi_ai.datasets.gdc import GdcClient, parse_content_range
from wsi_ai.datasets.tcga_nsclc import MPP_20X, MPP_40X
from wsi_ai.datasets.tiff_header import (
    HEADER_RECORD_KEYS,
    TiffParseError,
    error_record,
    header_record,
    parse_aperio_description,
    read_tiff_header,
)

#: ``qc/headers.jsonl``: the non-canonical working log (with ``probed_at``).
WORKING_LOG_NAME = "headers.jsonl"
#: ``qc/header_summary_v1.json``: class tables over the frame (D-18).
HEADER_SUMMARY_NAME = "header_summary_v1.json"
#: Upper bound on parallel probes (bounded load on a public service, T-06-38).
MAX_CONCURRENCY = 4

#: Table labels for rows that have no value to group by.
_LABEL_ERROR = "(error)"
_LABEL_NONE = "(none)"
_LABEL_UNPROBED = "(unprobed)"

_READ_BLOCK = 8192


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class _ProbeFailure(Exception):
    """A per-file failure with its record ``error_code``; never leaves this module."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


# --------------------------------------------------------------------------- one file (D-17)
class _Transient(Exception):
    """A 429 or 5xx answer: worth another attempt of the same read."""


def _read_once(client: GdcClient, file_id: str, offset: int, length: int) -> bytes:
    """One Range GET of ``length`` bytes at ``offset``: 206 only, never more than ``length`` bytes pulled.

    A 200 means the server ignored ``Range`` and would send the whole slide: the stream is closed without
    reading any of the body (well under the 64 KiB cap) and ``E_RANGE_UNSUPPORTED`` is raised.
    """
    with client.stream_range(file_id, start=offset, end=offset + length - 1) as response:
        status = response.status_code
        if status == 200:
            raise _ProbeFailure("E_RANGE_UNSUPPORTED")
        if status == 429 or status >= 500:
            raise _Transient
        if status != 206:
            raise _ProbeFailure(f"E_HTTP_{status}")
        try:
            served_from = parse_content_range(response.headers.get("Content-Range")).start
        except ValueError:
            served_from = offset  # the header is optional for us; the TIFF walk validates the bytes
        if served_from != offset:
            raise _ProbeFailure("E_RANGE_UNSUPPORTED")  # a Range answer for some other part of the file
        chunks: list[bytes] = []
        received = 0
        for block in response.iter_raw(_READ_BLOCK):
            chunks.append(block)
            received += len(block)
            if received >= length:
                break
        return b"".join(chunks)[:length]


def _range_reader(
    client: GdcClient,
    file_id: str,
    *,
    retries: int,
    backoff_s: Sequence[float],
    sleep: Callable[[float], None],
) -> Callable[[int, int], bytes]:
    """``read(offset, length)`` with per-request retries (RESEARCH Pitfall 7).

    The attempt counter belongs to one read, not to the file: a transport error, 429 or 5xx sleeps the
    injected backoff and repeats that same read, up to ``retries`` times, and these repeats do not count
    against the TIFF walk's request budget.  Exhausted retries raise ``E_NETWORK``.
    """
    backoff = tuple(backoff_s) or (0.0,)
    attempts = max(int(retries), 0) + 1

    def read(offset: int, length: int) -> bytes:
        for attempt in range(attempts):
            try:
                return _read_once(client, file_id, offset, length)
            except (httpx.TransportError, _Transient):
                if attempt == attempts - 1:
                    raise _ProbeFailure("E_NETWORK") from None
                sleep(backoff[min(attempt, len(backoff) - 1)])
        raise AssertionError("unreachable")  # pragma: no cover

    return read


def probe_remote_header(
    client: GdcClient,
    file_id: str,
    *,
    max_requests: int = 4,
    max_total_bytes: int = 65536,
    retries: int = 3,
    backoff_s: Sequence[float] = (5, 10, 20),
    sleep: Callable[[float], None] = time.sleep,
    mpp_40x: tuple[float, float] = MPP_40X,
    mpp_20x: tuple[float, float] = MPP_20X,
) -> dict[str, Any]:
    """The D-17 record of one remote slide, read with Range requests only.

    Returns a ``status == "ok"`` record, or a ``status == "error"`` record whose ``error_code`` is one of
    ``E_RANGE_UNSUPPORTED`` (200 answer, or a Range answer for another offset), ``E_HTTP_<status>`` (any other
    non-206 answer), ``E_TIFF_PARSE``, ``E_TIFF_BUDGET`` (the walk needs more than ``max_requests`` reads or
    ``max_total_bytes`` bytes) and ``E_NETWORK`` (retries exhausted).  Error records carry codes only: no URL,
    file name or exception text.  A malformed file id is a caller bug and raises ``GdcError("E_UNSAFE_NAME")``
    before any request is made; nothing else raises.
    """
    read = _range_reader(client, file_id, retries=retries, backoff_s=backoff_s, sleep=sleep)
    try:
        tiff = read_tiff_header(read, max_requests=max_requests, max_total_bytes=max_total_bytes)
    except _ProbeFailure as failure:
        return error_record(file_id, failure.code)
    except TiffParseError as exc:
        return error_record(file_id, "E_TIFF_BUDGET" if exc.reason == "budget" else "E_TIFF_PARSE")
    aperio = parse_aperio_description(tiff.description)
    return header_record(file_id, tiff, aperio, mpp_40x=mpp_40x, mpp_20x=mpp_20x)


# --------------------------------------------------------------------------- working log (D-18)
def read_log_records(log_path: Path) -> list[dict[str, Any]]:
    """The records of the working log in file order; a missing log is empty.

    A line that is not a JSON object with a string ``gdc_file_id`` (for example the torn last line of an
    interrupted run) is skipped: the file simply counts as not probed and is probed again.
    """
    try:
        text = Path(log_path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    records: list[dict[str, Any]] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict) and isinstance(record.get("gdc_file_id"), str):
            records.append(record)
    return records


def _last_by_id(records: Iterable[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    last: dict[str, Mapping[str, Any]] = {}
    for record in records:
        last[record["gdc_file_id"]] = record
    return last


def _open_log(log_path: Path):
    """The working log opened for appending; a torn last line is closed off so new lines start clean."""
    path = Path(log_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "ab")  # noqa: SIM115 - closed by run_probe
    if handle.tell() > 0:
        with open(path, "rb") as probe:
            probe.seek(-1, 2)
            if probe.read(1) != b"\n":
                handle.write(b"\n")
    return handle


def run_probe(
    client: GdcClient,
    file_ids: Iterable[str],
    log_path: Path,
    *,
    concurrency: int = MAX_CONCURRENCY,
    limit: int | None = None,
    retry_errors: bool = False,
    now: Callable[[], str] = _utc_now,
    **probe_kw: Any,
) -> dict[str, int]:
    """Probe *file_ids* and append one record per file to the working log; resumable.

    A file whose last log record is ``ok`` is skipped; one whose last record is ``error`` is skipped too
    unless *retry_errors* is set.  *limit* caps the number of probes this call makes (skips do not count).
    Lines are written whole under a lock, so concurrent workers never interleave (``concurrency`` is 1 to
    4).  Returns ``probed`` / ``ok`` / ``error`` (this call), ``skipped``, ``pending`` (left over by
    *limit*) and ``errors_remaining`` (ids whose last record is an error after this call).
    """
    if not 1 <= concurrency <= MAX_CONCURRENCY:
        raise ValueError(f"concurrency must be between 1 and {MAX_CONCURRENCY}")
    if limit is not None and limit < 0:
        raise ValueError("limit must be >= 0")
    ids = list(dict.fromkeys(file_ids))
    state = _last_by_id(read_log_records(log_path))
    todo: list[str] = []
    skipped = 0
    for file_id in ids:
        previous = state.get(file_id)
        if previous is None or (retry_errors and previous.get("status") != "ok"):
            todo.append(file_id)
        else:
            skipped += 1
    pending = 0
    if limit is not None and len(todo) > limit:
        pending = len(todo) - limit
        todo = todo[:limit]

    counts = {"probed": 0, "ok": 0, "error": 0}
    lock = threading.Lock()
    handle = _open_log(log_path)

    def work(file_id: str) -> dict[str, Any]:
        record = probe_remote_header(client, file_id, **probe_kw)
        line = cohort_io.canonical_json_bytes({**record, "probed_at": now()})
        with lock:
            handle.write(line)
            handle.flush()
        return record

    executor = ThreadPoolExecutor(max_workers=concurrency)
    try:
        futures = [executor.submit(work, file_id) for file_id in todo]
        for future in as_completed(futures):
            record = future.result()
            state[record["gdc_file_id"]] = record
            counts["probed"] += 1
            counts["ok" if record["status"] == "ok" else "error"] += 1
    except BaseException:
        executor.shutdown(wait=True, cancel_futures=True)
        raise
    finally:
        executor.shutdown(wait=True)
        handle.close()
    errors_remaining = sum(1 for file_id in ids if state.get(file_id, {}).get("status") == "error")
    return {**counts, "skipped": skipped, "pending": pending, "errors_remaining": errors_remaining}


# --------------------------------------------------------------------------- frame rows
def read_frame_rows(frame_path: Path) -> list[dict[str, str]]:
    """``gdc_file_id`` and ``class_label`` of every row of ``manifest/frame_v1.csv`` (frame order)."""
    with open(frame_path, newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        missing = {"gdc_file_id", "class_label"} - set(reader.fieldnames or ())
        if missing:
            raise QcError("E_HEADERS_MISSING", "the frame file lacks the gdc_file_id or class_label column")
        return [{"gdc_file_id": row["gdc_file_id"], "class_label": row["class_label"]} for row in reader]


# --------------------------------------------------------------------------- canonical output (D-18)
def _table(rows: Iterable[tuple[str, str]], classes: Sequence[str]) -> dict[str, dict[str, int]]:
    """``{label: {class: count}}`` with every class present in every row, labels and classes sorted."""
    counts: dict[str, Counter[str]] = {}
    for label, class_label in rows:
        counts.setdefault(label, Counter())[class_label] += 1
    return {label: {name: counts[label][name] for name in classes} for label in sorted(counts)}


def header_summary(
    records: Mapping[str, Mapping[str, Any]],
    frame_rows: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Class tables over the frame: mag_class, scanner and compression by class, plus status and error counts.

    *records* maps ``gdc_file_id`` to its record; a frame row without a record counts as unprobed and an
    error record is grouped under ``(error)``.  Counts and codes only; keys sorted by the canonical writer.
    """
    classes = sorted({str(row["class_label"]) for row in frame_rows})
    status: Counter[str] = Counter({"ok": 0, "error": 0, "unprobed": 0})
    error_counts: Counter[str] = Counter()
    mag: list[tuple[str, str]] = []
    scanner: list[tuple[str, str]] = []
    compression: list[tuple[str, str]] = []
    for row in frame_rows:
        class_label = str(row["class_label"])
        record = records.get(row["gdc_file_id"])
        if record is None:
            status["unprobed"] += 1
            labels = (_LABEL_UNPROBED,) * 3
        elif record.get("status") != "ok":
            status["error"] += 1
            error_counts[str(record.get("error_code") or "unknown")] += 1
            labels = (_LABEL_ERROR,) * 3
        else:
            status["ok"] += 1
            labels = (
                str(record.get("mag_class") or "unknown"),
                str(record.get("scanscope_id") or _LABEL_NONE),
                str(record.get("compression") or "unknown"),
            )
        mag.append((labels[0], class_label))
        scanner.append((labels[1], class_label))
        compression.append((labels[2], class_label))
    return {
        "frame_rows": len(frame_rows),
        "status_counts": dict(status),
        "error_counts": dict(error_counts),
        "mag_class_by_class": _table(mag, classes),
        "scanner_by_class": _table(scanner, classes),
        "compression_by_class": _table(compression, classes),
    }


def finalize_headers(log_path: Path, frame_rows: Sequence[Mapping[str, Any]]) -> tuple[bytes, dict[str, Any]]:
    """The canonical ``headers_v1.jsonl`` bytes and the summary dict for the working log and the frame.

    Only frame rows are written: the last log record of each ``gdc_file_id``, projected onto the D-17 keys
    (so nothing but allowlisted facts and no ``probed_at`` can reach the canonical file), sorted by id.
    A frame row without any record is ``QcError("E_HEADERS_MISSING")`` (with the count, never an id): the
    canonical file is complete or it is not written, so no consumer reads a partial one (T-06-40).
    """
    frame_ids = {row["gdc_file_id"] for row in frame_rows}
    log = [record for record in read_log_records(log_path) if record["gdc_file_id"] in frame_ids]
    missing = len(frame_ids - {record["gdc_file_id"] for record in log})
    if missing:
        raise QcError(
            "E_HEADERS_MISSING",
            f"{missing} of {len(frame_ids)} frame rows have no header record; run probe_headers run first",
        )
    projected = [{key: record.get(key) for key in HEADER_RECORD_KEYS} for record in log]
    data = cohort_io.headers_v1_bytes(projected)
    return data, header_summary(_last_by_id(projected), frame_rows)
