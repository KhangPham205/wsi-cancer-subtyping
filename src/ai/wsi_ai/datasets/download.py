"""Resumable, idempotent, MD5-verified slide downloader engine (Phase 6, D-34..D-39).

Torch-free: standard library plus ``httpx`` (through :class:`wsi_ai.datasets.gdc.GdcClient`).
The engine downloads the frozen cohort's slides from the GDC ``/data`` endpoint into the final
layout ``<data>/tcga_nsclc/slides/<gdc_file_id>/<file_name>``.  It is ported from the real-verified
Phase 4 spike (``experiments/spikes/spike_gdc_download.py::download_role``) and completed with the
skip / adopt / 416 branches, MD5 restarts, retry backoff, the disk guard, the JSONL event log and
bounded concurrency that the spike lacks.

Safety properties:

* every remote identifier is validated (D-13a) and every target path is confined to the slides
  root (``ensure_within``: no ``..``, no symlinked component) **before** anything is opened,
  written, renamed or replaced (D-35 step 0);
* a slide becomes visible under its final name only through ``os.replace`` of a ``.part`` file whose
  size and MD5 equal the frozen manifest (and whose ``Content-MD5`` / ``Content-Range`` total agree);
  drift is a failure, never an accepted substitute;
* the JSONL event log identifies files by ``gdc_file_id`` only: no file name, no barcode (D-39,
  D-57).  Library messages and log details carry codes and counts, never identifiers.
"""

from __future__ import annotations

import csv
import errno
import json
import math
import os
import re
import shutil
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path
from typing import Any

import httpx

from wsi_ai import privacy
from wsi_ai.datasets.cohort_io import (
    atomic_write_bytes,
    canonical_json_bytes,
    csv_bytes,
    ensure_within,
)
from wsi_ai.datasets.errors import DownloadError, SelectionError, UnsafePathError
from wsi_ai.datasets.gdc import GdcClient, md5_file, parse_content_range
from wsi_ai.datasets.tcga_nsclc import slide_ref_for, validate_file_identity

#: ``downloader`` value written into the sidecar by this engine (D-34).
DOWNLOADER = "download/1"
#: Sidecar writers whose sidecars are trusted for a skip: this engine and the Phase 4 spike (D-35).
ACCEPTED_SIDECAR_DOWNLOADERS = ("download/1", "spike/1")
SIDECAR_NAME = ".verified.json"
PART_SUFFIX = ".part"
#: Keys of one JSONL event line, in the D-39 order (the file is written with sorted keys).
EVENT_KEYS = (
    "ts",
    "event",
    "gdc_file_id",
    "attempt",
    "offset",
    "bytes",
    "elapsed_s",
    "mb_s",
    "http_status",
    "error_code",
    "detail",
)
#: ``run_start`` is written by the CLI (not by the engine) once per ``fetch`` run, with no file id: it is the
#: boundary :func:`download_status` uses to find the latest run (06-17).
EVENTS = (
    "start",
    "verified_skip",
    "adopted",
    "resume",
    "retry",
    "md5_mismatch",
    "verified",
    "failed",
    "disk_guard",
    "dry_run",
    "run_start",
)
#: Columns of ``_logs/download_failures.csv`` (D-37).
FAILURES_COLUMNS = ("gdc_file_id", "patient_id", "reason_code", "error_code", "detail")
#: The GDC allows 250 connections per IP; the CLI allows 1-4 streams (D-39).
MAX_CONCURRENCY = 4
DEFAULT_CHUNK_BYTES = 8 * 2**20
DEFAULT_BACKOFF_S = (5, 10, 20, 40, 80)

_MD5_RE = re.compile(r"^[0-9a-f]{32}$", re.IGNORECASE)
_SLIDES_TAIL = ("tcga_nsclc", "slides")
#: Longest error message copied from a 4xx JSON body into a log detail.
_MAX_DETAIL = 200


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# ----------------------------------------------------------------------------- records
@dataclass(frozen=True)
class DownloadTask:
    """One frozen manifest row to fetch: its GDC identity, MD5 and size, and the owning patient."""

    gdc_file_id: str
    file_name: str
    md5: str
    size: int
    patient_id: str

    def __post_init__(self) -> None:
        if not isinstance(self.md5, str) or _MD5_RE.fullmatch(self.md5) is None:
            raise ValueError("md5 must be 32 hexadecimal characters")
        if isinstance(self.size, bool) or not isinstance(self.size, int) or self.size < 0:
            raise ValueError("size must be a non-negative integer")


@dataclass(frozen=True)
class DownloadOutcome:
    """The result of one file.

    ``status`` is ``verified`` | ``verified_skip`` | ``adopted`` | ``failed`` | ``dry_run``.  A failure
    carries ``reason_code`` (a D-10 ``X_QC_*`` code, when the file is to leave the cohort) and/or
    ``error_code`` (a D-54 ``E_*`` code); ``bytes`` are the network bytes of this call and ``attempts``
    the number of ``/data`` requests sent.  ``detail`` is a short identifier-free note (HTTP status,
    exception class name or a 4xx ``message``).
    """

    gdc_file_id: str
    status: str
    reason_code: str | None
    error_code: str | None
    bytes: int
    elapsed_s: float
    attempts: int
    detail: str | None = None


@dataclass(frozen=True)
class DiskCheck:
    """``required`` bytes (with margin) against ``free`` bytes; ``ok`` iff ``free >= required``."""

    required: int
    free: int
    ok: bool


# ----------------------------------------------------------------------------- paths and sidecar
def target_paths(slides_root: Path, task: DownloadTask) -> tuple[Path, Path, Path]:
    """``(final, part, sidecar)`` of *task*, every one confined to *slides_root* (D-34, D-35 step 0).

    The identity is validated by ``slide_ref_for`` (``SelectionError`` ``E_UNSAFE_NAME``) and each path is
    checked by ``ensure_within`` (``UnsafePathError`` ``E_UNSAFE_PATH``, also for a symlinked slide
    directory); nothing is created or opened.  *slides_root* must be ``<data>/tcga_nsclc/slides``.
    """
    root = Path(slides_root)
    if root.parts[-2:] != _SLIDES_TAIL:
        raise UnsafePathError("the slides root must be <data>/tcga_nsclc/slides")
    ref = slide_ref_for(task.gdc_file_id, task.file_name)
    final = ensure_within(root, root.parents[1] / ref)
    part = ensure_within(root, final.with_name(final.name + PART_SUFFIX))
    sidecar = ensure_within(root, final.with_name(SIDECAR_NAME))
    return final, part, sidecar


def read_sidecar(path: Path) -> dict[str, Any] | None:
    """The parsed ``.verified.json`` object, or ``None`` when absent, unreadable or not a JSON object."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _sidecar_payload(task: DownloadTask, release: str, verified_at: str) -> dict[str, Any]:
    return {
        "gdc_file_id": task.gdc_file_id,
        "file_name": task.file_name,
        "md5": task.md5.lower(),
        "size": task.size,
        "gdc_data_release": release,
        "verified_at": verified_at,
        "downloader": DOWNLOADER,
    }


def _sidecar_matches(sidecar: dict[str, Any] | None, task: DownloadTask) -> bool:
    """True when *sidecar* vouches for *task*: same identity, md5 and size, written by an accepted downloader."""
    if sidecar is None:
        return False
    size = sidecar.get("size")
    return (
        sidecar.get("gdc_file_id") == task.gdc_file_id
        and sidecar.get("file_name") == task.file_name
        and isinstance(sidecar.get("md5"), str)
        and sidecar["md5"].lower() == task.md5.lower()
        and isinstance(size, int)
        and not isinstance(size, bool)
        and size == task.size
        and sidecar.get("downloader") in ACCEPTED_SIDECAR_DOWNLOADERS
    )


# ----------------------------------------------------------------------------- event log
def mb_per_s(nbytes: int | None, elapsed_s: float | None) -> float | None:
    """Decimal MB/s (``bytes / 1e6 / elapsed_s``, 3 decimals); ``None`` without bytes or elapsed time."""
    if nbytes is None or elapsed_s is None or elapsed_s <= 0:
        return None
    return round(nbytes / 1e6 / elapsed_s, 3)


class DownloadLog:
    """Append-only JSONL event log (D-39): one canonical JSON line per event, written whole under a lock.

    Every line has exactly the :data:`EVENT_KEYS`; fields that do not apply are ``null``.  The log never
    receives a file name or barcode: callers pass codes and counts only.  *clock* returns the ``ts`` text.
    """

    def __init__(self, path: Path, *, clock: Callable[[], str] = _utc_now) -> None:
        self.path = Path(path)
        self._clock = clock
        self._lock = threading.Lock()

    def write(
        self,
        event: str,
        gdc_file_id: str | None,
        *,
        attempt: int | None = None,
        offset: int | None = None,
        bytes: int | None = None,
        elapsed_s: float | None = None,
        http_status: int | None = None,
        error_code: str | None = None,
        detail: str | None = None,
    ) -> None:
        if event not in EVENTS:
            raise ValueError(f"unknown download event: {event!r}")
        record = {
            "ts": self._clock(),
            "event": event,
            "gdc_file_id": gdc_file_id,
            "attempt": attempt,
            "offset": offset,
            "bytes": bytes,
            "elapsed_s": None if elapsed_s is None else round(elapsed_s, 3),
            "mb_s": mb_per_s(bytes, elapsed_s),
            "http_status": http_status,
            "error_code": error_code,
            "detail": detail,
        }
        line = canonical_json_bytes(record)
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "ab") as handle:
                handle.write(line)
                handle.flush()


# ----------------------------------------------------------------------------- file helpers
def _regular_size(path: Path) -> int | None:
    """Size of the regular file at *path*, ``None`` when there is none."""
    try:
        return path.stat().st_size if path.is_file() else None
    except OSError:
        return None


def _truncate(path: Path) -> None:
    with open(path, "wb"):
        pass


def _unlink(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def _scrub(text: str, task: DownloadTask) -> str:
    """Remove the file name, barcodes and UUIDs from a remote message before it can be logged (D-57)."""
    text = text.replace(task.file_name, "[file]")
    text = privacy.TCGA_BARCODE.sub("[id]", text)
    text = privacy.GDC_UUID.sub("[id]", text)
    return " ".join(text.split())[:_MAX_DETAIL]


def _error_message(response: httpx.Response, task: DownloadTask) -> str | None:
    """The ``message`` of a 4xx JSON error body, scrubbed; ``None`` when there is none (D-36)."""
    try:
        response.read()
        body = response.json()
    except (httpx.HTTPError, ValueError):
        return None
    message = body.get("message") if isinstance(body, dict) else None
    return _scrub(message, task) if isinstance(message, str) and message else None


@dataclass
class _Step:
    """The result of one ``/data`` request: what the download loop does next."""

    kind: str  # complete | retry | restart | unavailable | drift | refused
    written: int = 0
    http_status: int | None = None
    detail: str | None = None


def _write_body(response: httpx.Response, part: Path, *, append: bool, chunk_bytes: int, progress: list[int]) -> None:
    """Stream the body into *part* (append or truncate), fsync, and count bytes in ``progress[0]``."""
    with open(part, "ab" if append else "wb") as handle:
        try:
            for chunk in response.iter_raw(chunk_bytes):
                handle.write(chunk)
                progress[0] += len(chunk)
        finally:
            handle.flush()
            try:
                os.fsync(handle.fileno())
            except OSError:
                pass


def _stream_once(client: GdcClient, task: DownloadTask, part: Path, part_len: int, chunk_bytes: int) -> _Step:
    """One ``GET /data/<id>`` (``Range: bytes=<part_len>-`` only when *part_len* > 0) streamed into *part*.

    Decides what the download loop does next (D-35 step 3, D-36): a 206 must carry a Content-Range
    whose start equals *part_len* and whose total equals the manifest size; a 200 truncates and takes the
    whole body; a 416 with a full-size part goes to verification; an offset mismatch truncates and
    restarts.  Nothing in a returned detail is an identifier.
    """
    md5 = task.md5.lower()
    progress = [0]
    status: int | None = None
    try:
        with client.stream_range(task.gdc_file_id, start=part_len) as response:
            status = response.status_code
            if status == 416:
                if part_len == task.size:
                    return _Step("complete", http_status=status)
                _truncate(part)
                return _Step("restart", http_status=status, detail="HTTP 416 for a partial file")
            if status in (404, 410):
                message = _error_message(response, task)
                return _Step("unavailable", http_status=status, detail=message or f"HTTP {status}")
            if status == 429 or status >= 500:
                return _Step("retry", http_status=status, detail=f"HTTP {status}")
            if status not in (200, 206):
                message = _error_message(response, task)
                return _Step("refused", http_status=status, detail=message or f"HTTP {status}")
            content_md5 = response.headers.get("Content-MD5")
            if content_md5 is not None and content_md5.strip().lower() != md5:
                return _Step("drift", http_status=status, detail="Content-MD5 differs from the manifest")
            append = False
            if status == 206:
                try:
                    crange = parse_content_range(response.headers.get("Content-Range"))
                except ValueError:
                    _truncate(part)
                    return _Step("restart", http_status=status, detail="Content-Range unusable")
                if crange.total is not None and crange.total != task.size:
                    return _Step("drift", http_status=status, detail="Content-Range total differs from the manifest")
                if crange.start != part_len:
                    _truncate(part)
                    return _Step("restart", http_status=status, detail="Content-Range start differs from the part")
                append = part_len > 0
            _write_body(response, part, append=append, chunk_bytes=chunk_bytes, progress=progress)
    except httpx.TransportError as exc:
        return _Step("retry", written=progress[0], http_status=status, detail=type(exc).__name__)
    return _Step("complete", written=progress[0], http_status=status)


# ----------------------------------------------------------------------------- one file
def download_one(
    client: GdcClient,
    task: DownloadTask,
    slides_root: Path,
    *,
    log: DownloadLog,
    release: str,
    reverify: bool = False,
    max_retries: int = 5,
    max_md5_restarts: int = 3,
    backoff_s: Sequence[float] = DEFAULT_BACKOFF_S,
    chunk_bytes: int = DEFAULT_CHUNK_BYTES,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    now: Callable[[], str] = _utc_now,
) -> DownloadOutcome:
    """Download, verify and publish one slide; every failure but a step-0 guard is an outcome (D-35).

    Step 0 (guard) raises ``SelectionError`` ``E_UNSAFE_NAME`` or ``UnsafePathError`` ``E_UNSAFE_PATH``
    before anything is touched.  The final name appears only through ``os.replace`` after size and MD5
    match the manifest; the sidecar follows through ``atomic_write_bytes``.
    """
    final, part, sidecar = target_paths(slides_root, task)
    file_id = task.gdc_file_id
    started = clock()

    def emit(event: str, **fields: Any) -> None:
        log.write(event, file_id, **fields)

    def fail(
        requests: int, net_bytes: int, reason: str | None, error: str | None, status: int | None, detail: str | None
    ) -> DownloadOutcome:
        elapsed = clock() - started
        emit(
            "failed",
            attempt=requests,
            bytes=net_bytes,
            elapsed_s=elapsed,
            http_status=status,
            error_code=error or reason,
            detail=detail,
        )
        return DownloadOutcome(file_id, "failed", reason, error, net_bytes, elapsed, requests, detail)

    # Steps 1-2: skip a verified file, adopt a right-size file that has no sidecar, discard anything else.
    existing = _regular_size(final)
    if existing is not None:
        sidecar_ok = existing == task.size and _sidecar_matches(read_sidecar(sidecar), task)
        if sidecar_ok and not reverify:
            emit("verified_skip", attempt=0, elapsed_s=clock() - started)
            return DownloadOutcome(file_id, "verified_skip", None, None, 0, clock() - started, 0)
        if existing == task.size:
            if md5_file(final, chunk_bytes).lower() == task.md5.lower():
                if sidecar_ok:  # --reverify: the bytes are intact
                    emit("verified_skip", attempt=0, elapsed_s=clock() - started)
                    return DownloadOutcome(file_id, "verified_skip", None, None, 0, clock() - started, 0)
                atomic_write_bytes(sidecar, canonical_json_bytes(_sidecar_payload(task, release, now())))
                emit("adopted", attempt=0, bytes=existing, elapsed_s=clock() - started)
                return DownloadOutcome(file_id, "adopted", None, None, 0, clock() - started, 0)
            emit("md5_mismatch", attempt=0, bytes=existing, detail="existing file")
        _unlink(sidecar)  # unusable: back to the part, truncated, and download again
        os.replace(final, part)
        _truncate(part)

    final.parent.mkdir(parents=True, exist_ok=True)
    emit("start", attempt=0, offset=_regular_size(part) or 0)
    delays = tuple(backoff_s) or (0.0,)
    requests = net_bytes = retries = restarts = md5_restarts = 0

    while True:
        part_len = _regular_size(part) or 0
        if part_len > task.size:  # longer than the manifest size cannot be a prefix of the file
            _truncate(part)
            part_len = 0
        requests += 1
        if part_len:
            emit("resume", attempt=requests, offset=part_len)
        try:
            step = _stream_once(client, task, part, part_len, chunk_bytes)
        except OSError as exc:
            if exc.errno == errno.ENOSPC:
                raise DownloadError("E_DISK_SPACE", "the disk is full") from None
            raise
        net_bytes += step.written
        kind, detail = step.kind, step.detail

        if kind == "complete":
            actual = _regular_size(part) or 0
            if actual < task.size:  # the body ended early without a transport error
                kind, detail = "retry", "body ended before the manifest size"
            elif actual == task.size and md5_file(part, chunk_bytes).lower() == task.md5.lower():
                break
            else:
                md5_restarts += 1
                _unlink(part)
                emit("md5_mismatch", attempt=requests, bytes=actual, detail=f"mismatch {md5_restarts}")
                if md5_restarts > max_md5_restarts:
                    return fail(
                        requests, net_bytes, "X_QC_MD5", "E_MD5_MISMATCH", None, "size or md5 differs from the manifest"
                    )
                continue

        if kind == "retry":
            if retries >= max_retries:
                return fail(requests, net_bytes, None, "E_NETWORK", step.http_status, detail)
            emit("retry", attempt=requests, offset=_regular_size(part) or 0, http_status=step.http_status, detail=detail)
            sleep(delays[min(retries, len(delays) - 1)])
            retries += 1
        elif kind == "restart":  # the part was truncated: start again from byte 0, without backoff
            restarts += 1
            if restarts > max_retries:
                return fail(requests, net_bytes, None, "E_NETWORK", step.http_status, detail)
            emit("retry", attempt=requests, offset=0, http_status=step.http_status, detail=detail)
        elif kind == "unavailable":
            return fail(requests, net_bytes, "X_QC_UNAVAILABLE", None, step.http_status, detail)
        elif kind == "drift":  # never accepted, never retried; the stale bytes go too
            _unlink(part)
            return fail(requests, net_bytes, None, "E_METADATA_DRIFT", step.http_status, detail)
        else:  # refused: a status that retrying cannot change
            return fail(requests, net_bytes, None, "E_NETWORK", step.http_status, detail)

    # Publish: the final name appears only now; atomic_write_bytes also fsyncs the directory (best effort).
    final, part, sidecar = target_paths(slides_root, task)
    os.replace(part, final)
    atomic_write_bytes(sidecar, canonical_json_bytes(_sidecar_payload(task, release, now())))
    elapsed = clock() - started
    emit("verified", attempt=requests, bytes=net_bytes, elapsed_s=elapsed)
    return DownloadOutcome(file_id, "verified", None, None, net_bytes, elapsed, requests)


# ----------------------------------------------------------------------------- disk guard (D-38)
def _bytes_needed(task: DownloadTask, final: Path, part: Path) -> int:
    """Bytes still to fetch for *task*: nothing for a right-size final, the rest of a usable part, else all."""
    if _regular_size(final) == task.size:
        return 0
    held = _regular_size(part) or 0
    return task.size - held if 0 <= held <= task.size else task.size


def _nearest_existing(path: Path) -> Path:
    candidate = Path(os.path.abspath(path))
    while not candidate.exists():
        candidate = candidate.parent
    return candidate


def check_free_space(
    slides_root: Path,
    tasks: Iterable[DownloadTask],
    margin: float = 0.10,
    *,
    disk_usage: Callable[[Path], Any] = shutil.disk_usage,
) -> DiskCheck:
    """``required = ceil(sum(size - len(part)) * (1 + margin))`` over the tasks that still need bytes.

    A task whose final file has the manifest size needs nothing (it is verified or adoptable); a part longer
    than the size counts in full because it restarts.  The margin is applied in exact arithmetic, so
    ``required`` never rounds up through float error.  ``free`` is measured on the nearest existing ancestor of
    *slides_root* (nothing is created).  ``ok`` iff ``free >= required``.
    """
    factor = 1 + Fraction(str(margin))
    if factor < 1:
        raise ValueError("margin must not be negative")
    remaining = 0
    for task in tasks:
        final, part, _sidecar = target_paths(slides_root, task)
        remaining += _bytes_needed(task, final, part)
    required = math.ceil(remaining * factor)
    free = int(disk_usage(_nearest_existing(Path(slides_root))).free)
    return DiskCheck(required, free, free >= required)


# ----------------------------------------------------------------------------- the runner (D-39)
class _RunAborted(Exception):
    """Raised inside workers that start after the run was aborted; never surfaces to the caller."""


def _append_failure(path: Path, task: DownloadTask, outcome: DownloadOutcome) -> None:
    """Append one row to the failures CSV (header only when the file is new or empty); caller holds a lock."""
    data = csv_bytes(
        FAILURES_COLUMNS,
        [(task.gdc_file_id, task.patient_id, outcome.reason_code, outcome.error_code, outcome.detail)],
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.stat().st_size > 0:
        data = data.split(b"\n", 1)[1]
    with open(path, "ab") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def run_downloads(
    client: GdcClient,
    tasks: Iterable[DownloadTask],
    slides_root: Path,
    *,
    log: DownloadLog,
    release: str,
    failures_csv: Path,
    concurrency: int = 2,
    limit: int | None = None,
    dry_run: bool = False,
    reverify: bool = False,
    free_margin: float = 0.10,
    disk_usage: Callable[[Path], Any] = shutil.disk_usage,
    **download_kw: Any,
) -> list[DownloadOutcome]:
    """Download *tasks* with 1-4 concurrent streams and return one outcome per processed task, in task order.

    ``ValueError`` unless ``1 <= concurrency <= 4``.  Every identity and target path is guarded before any
    work starts (an unsafe task raises ``SelectionError`` / ``UnsafePathError`` and nothing is fetched).
    *limit* caps the **unverified** tasks taken, in input order; already verified tasks are still passed
    through (a cheap ``verified_skip``, no network) unless *reverify* is set.  *dry_run* logs one ``dry_run``
    event per task and touches nothing under *slides_root*.  The disk is checked before the run and before
    each file (``DownloadError`` ``E_DISK_SPACE`` after a ``disk_guard`` event).  Terminal failures are
    appended to *failures_csv* as they happen.  ``**download_kw`` goes to :func:`download_one`.
    """
    if isinstance(concurrency, bool) or not isinstance(concurrency, int) or not 1 <= concurrency <= MAX_CONCURRENCY:
        raise ValueError(f"concurrency must be an integer from 1 to {MAX_CONCURRENCY}")
    if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int) or limit < 0):
        raise ValueError("limit must be a non-negative integer")
    task_list = list(tasks)
    if not task_list:
        return []
    slides_root = Path(slides_root)
    ids = [task.gdc_file_id for task in task_list]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate gdc_file_id in the task list")
    paths = {task.gdc_file_id: target_paths(slides_root, task) for task in task_list}  # guards, nothing touched

    selected: list[DownloadTask] = []
    unverified: list[DownloadTask] = []
    for task in task_list:
        final, _part, sidecar = paths[task.gdc_file_id]
        verified = (
            not reverify
            and _regular_size(final) == task.size
            and _sidecar_matches(read_sidecar(sidecar), task)
        )
        if verified:
            selected.append(task)
        elif limit is None or len(unverified) < limit:
            selected.append(task)
            unverified.append(task)

    def refuse(file_id: str | None, check: DiskCheck) -> DownloadError:
        detail = f"required={check.required} free={check.free}"
        log.write("disk_guard", file_id, error_code="E_DISK_SPACE", detail=detail)
        return DownloadError("E_DISK_SPACE", f"{check.free} bytes free, {check.required} bytes required")

    check = check_free_space(slides_root, unverified, free_margin, disk_usage=disk_usage)
    if not check.ok:
        raise refuse(None, check)

    if dry_run:
        outcomes = []
        for task in selected:
            final, part, _sidecar = paths[task.gdc_file_id]
            need = _bytes_needed(task, final, part)
            log.write("dry_run", task.gdc_file_id, offset=_regular_size(part) or 0, bytes=need)
            outcomes.append(DownloadOutcome(task.gdc_file_id, "dry_run", None, None, need, 0.0, 0))
        return outcomes

    state_lock = threading.Lock()
    csv_lock = threading.Lock()
    pending = {task.gdc_file_id for task in unverified}
    abort = threading.Event()

    def work(task: DownloadTask) -> DownloadOutcome:
        if abort.is_set():
            raise _RunAborted
        try:
            if task.gdc_file_id in pending:
                with state_lock:
                    remaining = [t for t in unverified if t.gdc_file_id in pending]
                check = check_free_space(slides_root, remaining, free_margin, disk_usage=disk_usage)
                if not check.ok:
                    raise refuse(task.gdc_file_id, check)
            outcome = download_one(
                client, task, slides_root, log=log, release=release, reverify=reverify, **download_kw
            )
            with state_lock:
                pending.discard(task.gdc_file_id)
            if outcome.status == "failed":
                with csv_lock:
                    _append_failure(Path(failures_csv), task, outcome)
            return outcome
        except BaseException:
            abort.set()
            raise

    outcomes = []
    with ThreadPoolExecutor(max_workers=concurrency, thread_name_prefix="gdc-download") as pool:
        futures = [pool.submit(work, task) for task in selected]
        try:
            for future in futures:
                try:
                    outcomes.append(future.result())
                except _RunAborted:
                    continue
        except BaseException:
            abort.set()
            for future in futures:
                future.cancel()
            raise
    return outcomes


# ----------------------------------------------------------------------------- selection -> tasks (06-17)
def tasks_from_selection(rows: Iterable[Mapping[str, Any]]) -> list[DownloadTask]:
    """One :class:`DownloadTask` per ``selection_v1.csv`` row, in row order (D-27, D-40).

    Every ``(gdc_file_id, file_name)`` pair goes through ``validate_file_identity`` first
    (``SelectionError`` ``E_UNSAFE_NAME``); a row without a usable ``md5sum``, ``file_size`` or ``patient_id``,
    or a repeated ``gdc_file_id``, is ``SelectionError`` ``E_METADATA_INCONSISTENT``.  Messages carry no values.
    """
    tasks: list[DownloadTask] = []
    seen: set[str] = set()
    for row in rows:
        file_id, file_name = row.get("gdc_file_id"), row.get("file_name")
        validate_file_identity(file_id, file_name)  # type: ignore[arg-type]
        try:
            patient = row["patient_id"]
            if not isinstance(patient, str) or not patient:
                raise ValueError("patient_id")
            task = DownloadTask(file_id, file_name, row["md5sum"], int(row["file_size"]), patient)  # type: ignore[arg-type]
        except (KeyError, TypeError, ValueError):
            raise SelectionError(
                "E_METADATA_INCONSISTENT", "a selection row has no valid md5sum, file_size or patient_id"
            ) from None
        if file_id in seen:
            raise SelectionError("E_METADATA_INCONSISTENT", "a gdc_file_id is repeated in the selection")
        seen.add(file_id)  # type: ignore[arg-type]
        tasks.append(task)
    return tasks


# ----------------------------------------------------------------------------- status (06-17, D-40)
_TS_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def _read_events(log_path: Path) -> list[dict[str, Any]]:
    """The JSON objects of the event log; a missing file is empty and a damaged line is skipped."""
    try:
        text = Path(log_path).read_text(encoding="utf-8")
    except OSError:
        return []
    events: list[dict[str, Any]] = []
    for line in text.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            events.append(event)
    return events


def _event_time(event: Mapping[str, Any]) -> float | None:
    try:
        return datetime.strptime(str(event["ts"]), _TS_FORMAT).replace(tzinfo=UTC).timestamp()
    except (KeyError, ValueError):
        return None


def _failed_ids(failures_csv: Path) -> set[str]:
    try:
        with open(failures_csv, newline="", encoding="utf-8") as handle:
            return {row["gdc_file_id"] for row in csv.DictReader(handle) if row.get("gdc_file_id")}
    except OSError:
        return set()


def download_status(
    slides_root: Path, tasks: Iterable[DownloadTask], *, log_path: Path, failures_csv: Path
) -> dict[str, Any]:
    """Counts, bytes, rates and ETA of the download of *tasks* (D-40); identifier-free by construction.

    * ``verified``: the final file has the manifest size and its sidecar vouches for it (no re-hash);
      ``partial``: not verified and a ``.part`` exists; ``missing``: neither (``verified + partial + missing ==
      selected``).  ``failed`` counts the tasks with a row in *failures_csv* that are not verified now (a task can
      be both ``partial`` and ``failed``).
    * ``bytes_remaining`` is what ``run_downloads`` would still fetch (the rest of a usable part, else the whole
      file; nothing for a right-size final file waiting for adoption).
    * ``mean_mb_s`` is the mean ``mb_s`` of every ``verified`` event of the log (per-stream rate);
      ``aggregate_mb_s`` is the network bytes of the ``verified`` events of the latest run divided by the wall time
      from its first ``start`` to its last ``verified`` event (per-stream means mislead under concurrency, RESEARCH
      Pitfall 6).  A run begins at a ``run_start`` event (written by the CLI) and the latest run is the last one that
      verified something; a log without ``run_start`` is one run.  MB are decimal (10^6 bytes).
    * ``eta_h = bytes_remaining / (rate * 1e6) / 3600`` to 2 decimals with ``rate`` = ``aggregate_mb_s`` when it is
      positive, else ``mean_mb_s``; ``None`` when neither is positive.
    """
    task_list = list(tasks)
    verified = partial = missing = bytes_verified = bytes_remaining = 0
    unverified: set[str] = set()
    for task in task_list:
        final, part, sidecar = target_paths(slides_root, task)
        if _regular_size(final) == task.size and _sidecar_matches(read_sidecar(sidecar), task):
            verified += 1
            bytes_verified += task.size
            continue
        unverified.add(task.gdc_file_id)
        bytes_remaining += _bytes_needed(task, final, part)
        if _regular_size(part) is not None:
            partial += 1
        else:
            missing += 1
    failed = len(_failed_ids(failures_csv) & unverified)

    events = _read_events(log_path)
    rates = [
        float(e["mb_s"])
        for e in events
        if e.get("event") == "verified" and isinstance(e.get("mb_s"), (int, float)) and not isinstance(e["mb_s"], bool)
    ]
    mean_mb_s = round(sum(rates) / len(rates), 3) if rates else None

    # The latest run that verified something: a run refused by the disk guard or one that only failed has no rate.
    boundaries = [i for i, e in enumerate(events) if e.get("event") == "run_start"] or [0]
    window = events[boundaries[-1] :]
    for begin in reversed(boundaries):
        if any(e.get("event") == "verified" for e in events[begin:]):
            window = events[begin:]
            break
    starts = [t for e in window if e.get("event") == "start" and (t := _event_time(e)) is not None]
    done = [(t, e) for e in window if e.get("event") == "verified" and (t := _event_time(e)) is not None]
    aggregate_mb_s = None
    if starts and done:
        wall = max(t for t, _e in done) - min(starts)
        net = sum(e["bytes"] for _t, e in done if isinstance(e.get("bytes"), int) and not isinstance(e["bytes"], bool))
        aggregate_mb_s = round(net / 1e6 / wall, 3) if wall > 0 and net > 0 else None

    rate = next((r for r in (aggregate_mb_s, mean_mb_s) if r is not None and r > 0), None)
    eta_h = round(bytes_remaining / (rate * 1e6) / 3600, 2) if rate is not None else None
    return {
        "selected": len(task_list),
        "verified": verified,
        "partial": partial,
        "missing": missing,
        "failed": failed,
        "bytes_verified": bytes_verified,
        "bytes_remaining": bytes_remaining,
        "mean_mb_s": mean_mb_s,
        "aggregate_mb_s": aggregate_mb_s,
        "eta_h": eta_h,
    }


# ----------------------------------------------------------------------------- prune: move, never delete (06-17, D-40)
#: Suffix that takes a quarantined slide out of every slide registry (they list only ``.svs``/``.tif``/``.tiff``).
QUARANTINE_SUFFIX = ".quarantined"
QUARANTINE_RECORD = "quarantine.json"
PRUNE_REASON = "not_in_selection"
_SLIDE_SUFFIXES = (".svs", ".tif", ".tiff")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class PruneMove:
    """One slide directory to quarantine: its GDC file id and the two absolute paths."""

    gdc_file_id: str
    source: Path
    destination: Path


@dataclass(frozen=True)
class PruneSkip:
    """A ``slides/`` entry prune leaves alone: ``reason`` is ``not_a_uuid`` | ``symlink`` | ``not_a_directory``."""

    name: str
    reason: str


@dataclass(frozen=True)
class PrunePlan:
    """What a prune would do: the ordered *moves*, the *skipped* entries and the two roots they live below."""

    moves: tuple[PruneMove, ...]
    skipped: tuple[PruneSkip, ...]
    slides_root: Path
    quarantine_root: Path


def _is_gdc_uuid_name(name: str) -> bool:
    return name.isascii() and name == name.lower() and privacy.GDC_UUID.fullmatch(name) is not None


def plan_prune(slides_root: Path, quarantine_root: Path, selected_ids: Iterable[str]) -> PrunePlan:
    """The moves that quarantine every slide directory outside the current selection; nothing is touched.

    A ``slides/`` entry is moved only when its name fully matches a lowercase GDC UUID, it is a real directory (not a
    symlink) and its id is not in *selected_ids*.  Anything else is reported in ``skipped`` (a selected slide is simply
    kept).  Source and destination are checked with ``ensure_within`` (``UnsafePathError``); a quarantine root inside
    the slides root is refused.  Entries are visited in name order, so the plan is deterministic.
    """
    slides_root, quarantine_root = Path(slides_root), Path(quarantine_root)
    resolved_slides = slides_root.resolve()
    resolved_quarantine = quarantine_root.resolve()
    if resolved_quarantine == resolved_slides or resolved_slides in resolved_quarantine.parents:
        raise UnsafePathError("the quarantine root must not lie inside the slides root")
    selected = set(selected_ids)
    moves: list[PruneMove] = []
    skipped: list[PruneSkip] = []
    try:
        entries = sorted(slides_root.iterdir(), key=lambda entry: entry.name)
    except FileNotFoundError:
        entries = []
    for entry in entries:
        name = entry.name
        if not _is_gdc_uuid_name(name):
            skipped.append(PruneSkip(name, "not_a_uuid"))
        elif entry.is_symlink():
            skipped.append(PruneSkip(name, "symlink"))
        elif not entry.is_dir():
            skipped.append(PruneSkip(name, "not_a_directory"))
        elif name not in selected:
            moves.append(
                PruneMove(
                    name,
                    ensure_within(slides_root, entry),
                    ensure_within(quarantine_root, quarantine_root / name),
                )
            )
    return PrunePlan(tuple(moves), tuple(skipped), slides_root, quarantine_root)


def apply_prune(plan: PrunePlan, *, source_selection_sha256: str) -> list[str]:
    """Quarantine every move of *plan*; returns the moved GDC file ids.  Nothing is ever deleted.

    Every move is checked first (source and destination through ``ensure_within``, the source a real directory, the
    destination absent, so an existing quarantine is never overwritten) and only then performed, so a refusal moves
    nothing.  A move is an ``os.replace`` of the whole directory into ``<quarantine_root>/<gdc_file_id>/``; each slide
    file in it (``.svs``/``.tif``/``.tiff``) is renamed ``<file_name>.quarantined``; the ``.verified.json`` sidecar and
    any ``.part`` travel along unchanged; ``quarantine.json`` (``gdc_file_id``, ``reason``, ``source_selection_sha256``,
    no timestamp) is written through ``atomic_write_bytes``.  Restoring is a manual rename.
    """
    if _SHA256_RE.fullmatch(source_selection_sha256) is None:
        raise ValueError("source_selection_sha256 must be 64 lowercase hexadecimal characters")
    checked: list[tuple[str, Path, Path]] = []
    for move in plan.moves:
        source = ensure_within(plan.slides_root, move.source)
        if source.is_symlink() or not source.is_dir():
            raise UnsafePathError("a slide directory to quarantine is not a plain directory")
        destination = ensure_within(plan.quarantine_root, move.destination)
        if os.path.lexists(destination):
            raise UnsafePathError("a quarantine directory for this slide already exists")
        checked.append((move.gdc_file_id, source, destination))

    moved: list[str] = []
    for file_id, source, destination in checked:
        destination.parent.mkdir(parents=True, exist_ok=True)
        os.replace(source, destination)
        for directory, _subdirs, names in os.walk(destination, followlinks=False):
            for name in sorted(names):
                if name.lower().endswith(_SLIDE_SUFFIXES):
                    os.replace(Path(directory) / name, Path(directory) / (name + QUARANTINE_SUFFIX))
        record = {"gdc_file_id": file_id, "reason": PRUNE_REASON, "source_selection_sha256": source_selection_sha256}
        atomic_write_bytes(destination / QUARANTINE_RECORD, canonical_json_bytes(record))
        moved.append(file_id)
    return moved
