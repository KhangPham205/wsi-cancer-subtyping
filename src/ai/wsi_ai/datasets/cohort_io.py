"""Guarded paths and canonical byte writers for the TCGA-NSCLC cohort (Phase 6, D-13a, D-33).

Standard library only at import time (D-01); PyYAML is imported lazily by :func:`task_yaml_bytes`, the one
function that emits YAML.  ``ensure_within`` is the single root-confinement check that every
download, prune, QC and ``add-failure`` step calls before it opens, writes, moves or renames
anything; ``atomic_write_bytes`` is the one way an output file is replaced.  The canonical
writers (JSON, CSV, JSONL, floats, digests) are added alongside in the same module so that every
hashed artifact has exactly one byte-level definition.

The second half of the module (06-11) is the frozen-metadata store (D-06/D-07), the in-memory rendering of
every cohort artifact (:func:`render_outputs`, D-27..D-33), the generated task YAML (D-31), the checksum
files and the relative-path rule (D-33), the synthetic / canonical-layout guards (D-02, D-08) and the
byte-for-byte :func:`verify_outputs`.  Nothing here imports ``gdc`` / ``httpx`` or the imaging stack; messages
carry counts and role names, never barcodes, GDC ids or slide file names (D-57).
"""

from __future__ import annotations

import copy
import csv
import hashlib
import io
import json
import math
import os
import re
import secrets
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from wsi_ai.datasets import selection, tcga_nsclc
from wsi_ai.datasets.errors import SelectionError, UnsafePathError
from wsi_ai.datasets.selection import FrozenMetadata, SelectionResult
from wsi_ai.runtime import paths as runtime_paths
from wsi_ai.runtime.paths import PathConfigError


def _prefix_parts(root: Path, candidate: Path) -> tuple[str, ...] | None:
    """Parts of *candidate* below *root* compared lexically, or ``None`` when it is not below it."""
    cand_parts = _absolute_parts(candidate)
    for root_form in (Path(os.path.abspath(root)), root.resolve()):
        root_parts = root_form.parts
        if cand_parts[: len(root_parts)] == root_parts:
            return cand_parts[len(root_parts) :]
    return None


def _absolute_parts(path: Path) -> tuple[str, ...]:
    """Parts of *path* made absolute without normalising ``..`` or following symlinks."""
    return (path if path.is_absolute() else Path.cwd() / path).parts


def ensure_within(root: Path, candidate: Path) -> Path:
    """Return the resolved *candidate* if it lies inside *root* with no symlinked component below it.

    Both paths are resolved; the candidate must equal ``root.resolve()`` or sit inside it.  Every
    existing component between the root and the candidate is then walked (``..`` is applied
    physically) and a symlink anywhere below the root -- including a dangling one or the final
    file -- is refused.  Raises :class:`UnsafePathError` (``E_UNSAFE_PATH``) before anything is
    opened; the message carries no path text (D-57).
    """
    root_resolved = Path(root).resolve()
    candidate = Path(candidate)
    resolved = candidate.resolve()
    if resolved != root_resolved and root_resolved not in resolved.parents:
        raise UnsafePathError("path escapes its root")
    parts = _prefix_parts(Path(root), candidate)
    if parts is None:
        raise UnsafePathError("path does not lie below its root without a symlinked ancestor")
    current = root_resolved
    for part in parts:
        if part == "..":
            current = current.parent
            if current != root_resolved and root_resolved not in current.parents:
                raise UnsafePathError("path escapes its root")
            continue
        current = current / part
        if current.is_symlink():
            raise UnsafePathError("path has a symlinked component")
    if current != resolved:
        raise UnsafePathError("path changed while it was being checked")
    return resolved


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write *data* to *path* through a sibling temp file and ``os.replace`` (D-33).

    The temp file is ``<name>.tmp-<pid>-<hex>``, flushed and fsynced before the replace; the
    directory fsync is best effort and ignores ``OSError`` (ntfs3, RESEARCH Pitfall 14).  A failure
    removes the temp file and leaves any previous *path* untouched.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}-{secrets.token_hex(4)}")
    try:
        with open(tmp, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    try:
        fd = os.open(path.parent, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


# --------------------------------------------------------------------------- canonical byte writers (D-33)
def canonical_json_bytes(obj: Any) -> bytes:
    """``json.dumps(sort_keys=True, ensure_ascii=False, separators=(",", ":"))`` + ``"\\n"`` in UTF-8.

    NaN and infinity are refused (``ValueError``): they have no canonical JSON form.
    """
    text = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return (text + "\n").encode("utf-8")


def fmt_float(x: float) -> str:
    """``repr(round(x, 6) + 0.0)``: six decimals at most and never ``-0.0`` (RESEARCH Pitfall 13)."""
    value = float(x)
    if not math.isfinite(value):
        raise ValueError("non-finite floats have no canonical text form")
    return repr(round(value, 6) + 0.0)


def _csv_cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return fmt_float(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return value
    raise TypeError(f"unsupported CSV cell type: {type(value).__name__}")


def csv_bytes(header: Sequence[str], rows: Iterable[Sequence[object]]) -> bytes:
    """UTF-8 CSV (no BOM) with ``\\n`` line ends and minimal quoting.

    ``None`` becomes an empty cell, booleans ``true``/``false``, floats go through :func:`fmt_float`, ints
    through ``str``; any other non-string cell is a ``TypeError`` and a ragged row a ``ValueError``.
    """
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(list(header))
    for row in rows:
        if len(row) != len(header):
            raise ValueError("CSV row length differs from the header")
        writer.writerow([_csv_cell(cell) for cell in row])
    return buffer.getvalue().encode("utf-8")


def jsonl_bytes(records: Iterable[Mapping[str, Any]]) -> bytes:
    """One canonical JSON object per line (see :func:`canonical_json_bytes`); no records give ``b""``."""
    return b"".join(canonical_json_bytes(record) for record in records)


def sha256_hex(data: bytes) -> str:
    """Lowercase hex sha256 of *data*."""
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path, chunk_bytes: int = 8 * 2**20) -> str:
    """Lowercase hex sha256 of the file at *path*, read in *chunk_bytes* chunks."""
    if chunk_bytes < 1:
        raise ValueError("chunk_bytes must be positive")
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(chunk_bytes):
            digest.update(chunk)
    return digest.hexdigest()


# =========================================================================== frozen metadata (D-06, D-07)
#: Directory of the frozen GDC snapshot below the cohort root (``<data_dir>/tcga_nsclc``).
METADATA_DIR = "metadata"
#: The freeze record; written last, so a snapshot without it is an interrupted freeze (D-06).
FREEZE_NAME = "freeze_v1.json"
#: ``freeze_v1.json["tool"]``.
FREEZE_TOOL = "build_selection/1"
_STATUS_NAME = "gdc_status.json"
_RELEASE_TEXT = re.compile(r"Data Release (\d+(?:\.\d+)?)")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
#: The file name of each snapshot part; ``dr{R}`` carries the major data release.
_METADATA_NAME = {
    "status": re.compile(r"^gdc_status\.json$"),
    "projects": re.compile(r"^gdc_projects_dr\d+\.json$"),
    "files": re.compile(r"^gdc_files_dr\d+\.json$"),
    "cases": re.compile(r"^gdc_cases_dr\d+\.json$"),
    "annotations": re.compile(r"^gdc_annotations_dr\d+\.json$"),
    "manifest": re.compile(r"^gdc_manifest_dr\d+\.tsv$"),
}


def _tampered(message: str) -> SelectionError:
    return SelectionError("E_METADATA_TAMPERED", message)


def _release_of(status: Mapping[str, Any]) -> tuple[str, str | None, str | None]:
    """``(release "M.m", api tag, release date)`` of a ``/status`` payload (mirrors ``gdc.parse_release``).

    The structured ``data_release_version {major, minor, release_date}`` is preferred; the
    ``Data Release N[.m]`` text of ``data_release`` is the fallback (a bare major gets ``.0``).
    """
    release: str | None = None
    release_date: str | None = None
    version = status.get("data_release_version")
    if isinstance(version, Mapping):
        major, minor = version.get("major"), version.get("minor")
        if all(isinstance(part, int) and not isinstance(part, bool) for part in (major, minor)):
            release = f"{major}.{minor}"
        date = version.get("release_date")
        if isinstance(date, str) and date:
            release_date = date
    if release is None:
        text = status.get("data_release")
        match = _RELEASE_TEXT.search(text) if isinstance(text, str) else None
        if match is None:
            raise SelectionError("E_RELEASE_MISMATCH", "the GDC status does not report a data release")
        release = match.group(1)
        if "." not in release:
            release = f"{release}.0"
    tag = status.get("tag")
    return release, tag if isinstance(tag, str) and tag else None, release_date


def _dbgap_of(projects: Sequence[Mapping[str, Any]]) -> str:
    """The one dbGaP accession of the project hits (``program.dbgap_accession_number``)."""
    values: set[str] = set()
    for hit in projects:
        program = hit.get("program") if isinstance(hit, Mapping) else None
        value = program.get("dbgap_accession_number") if isinstance(program, Mapping) else None
        if isinstance(value, str) and value:
            values.add(value)
    if len(values) != 1:
        raise SelectionError("E_METADATA_INCONSISTENT", "the project hits do not name exactly one dbGaP accession")
    return next(iter(values))


def _annotation_key(hit: Mapping[str, Any]) -> tuple[str, ...]:
    return tuple(
        str(hit.get(key) or "")
        for key in ("case_submitter_id", "entity_submitter_id", "category", "classification", "id")
    )


def write_frozen_metadata(
    root: Path,
    *,
    status: Mapping[str, Any],
    projects: Sequence[Mapping[str, Any]],
    files: Sequence[Mapping[str, Any]],
    cases: Sequence[Mapping[str, Any]],
    annotations: Sequence[Mapping[str, Any]],
    manifest_tsv: bytes,
    gdc_api_url: str,
    filters: Mapping[str, Any],
    fields: Mapping[str, Any],
    retrieved_at: str,
    force: bool = False,
) -> dict[str, Any]:
    """Write the frozen GDC snapshot below ``<root>/metadata`` and return the freeze record (D-06).

    ``root`` is the cohort root (``<data_dir>/tcga_nsclc``).  Every JSON part is canonical bytes (sorted keys,
    hit lists sorted by file id / case id / case-entity-category / project id) and the manifest TSV is written
    as given; ``freeze_v1.json`` is written **last** and records the sha256 of every other file, so a snapshot
    interrupted before it, or edited after it, is refused by :func:`load_frozen_metadata`.  A ``metadata``
    directory that already holds anything raises :class:`FileExistsError` unless *force* is true; a forced
    rewrite removes the old freeze record first, so an interruption never leaves a stale record vouching for
    new files.  Parts of an older release (other ``dr{R}`` names) are left in place and ignored.
    """
    root = Path(root)
    meta_dir = root / METADATA_DIR
    if meta_dir.exists() and any(meta_dir.iterdir()) and not force:
        raise FileExistsError("metadata/ already holds files; pass force=True to overwrite the frozen snapshot")
    release, tag, release_date = _release_of(status)
    major = int(release.split(".", 1)[0])
    dbgap = _dbgap_of(projects)
    payloads: dict[str, bytes] = {
        _STATUS_NAME: canonical_json_bytes(dict(status)),
        f"gdc_projects_dr{major}.json": canonical_json_bytes(
            sorted(map(dict, projects), key=lambda hit: str(hit.get("project_id") or ""))
        ),
        f"gdc_files_dr{major}.json": canonical_json_bytes(
            sorted(map(dict, files), key=lambda hit: str(hit.get("file_id") or ""))
        ),
        f"gdc_cases_dr{major}.json": canonical_json_bytes(
            sorted(map(dict, cases), key=lambda hit: str(hit.get("case_id") or ""))
        ),
        f"gdc_annotations_dr{major}.json": canonical_json_bytes(sorted(map(dict, annotations), key=_annotation_key)),
        f"gdc_manifest_dr{major}.tsv": bytes(manifest_tsv),
    }
    manifest_lines = [line for line in bytes(manifest_tsv).decode("utf-8").splitlines() if line.strip()]
    freeze: dict[str, Any] = {
        "gdc_api_url": gdc_api_url,
        "data_release": release,
        "api_tag": tag,
        "release_date": release_date,
        "retrieved_at": retrieved_at,
        "dbgap_accession": dbgap,
        "filters": dict(filters),
        "fields": dict(fields),
        "counts": {
            "files": len(files),
            "cases": len(cases),
            "annotations": len(annotations),
            "projects": len(projects),
            "manifest_rows": max(0, len(manifest_lines) - 1),
        },
        "sha256": {name: sha256_hex(data) for name, data in sorted(payloads.items())},
        "tool": FREEZE_TOOL,
    }
    freeze_bytes = canonical_json_bytes(freeze)  # refuses NaN before anything is written
    meta_dir.mkdir(parents=True, exist_ok=True)
    stale = ensure_within(root, meta_dir / FREEZE_NAME)
    if stale.exists():
        stale.unlink()
    for name, data in sorted(payloads.items()):
        atomic_write_bytes(ensure_within(root, meta_dir / name), data)
    atomic_write_bytes(ensure_within(root, meta_dir / FREEZE_NAME), freeze_bytes)
    return freeze


def _frozen_name(sha256: Mapping[str, str], kind: str) -> str:
    """The one file name of snapshot part *kind* in a freeze record's ``sha256`` map."""
    found = [name for name in sha256 if _METADATA_NAME[kind].fullmatch(name)]
    if len(found) != 1:
        raise _tampered(f"freeze_v1.json does not list exactly one {kind} file")
    return found[0]


def _json_list(data: bytes, kind: str) -> tuple[dict[str, Any], ...]:
    try:
        value = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise _tampered(f"the {kind} snapshot is not valid JSON") from None
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise _tampered(f"the {kind} snapshot is not a list of records")
    return tuple(value)


def load_frozen_metadata(root: Path) -> FrozenMetadata:
    """Load the frozen snapshot of ``<root>/metadata`` and re-hash every file against ``freeze_v1.json`` (D-07).

    Raises ``SelectionError("E_METADATA_TAMPERED")`` for a missing ``freeze_v1.json`` (never frozen, or a freeze
    interrupted before its last write), a freeze record that is not in its canonical form, a listed file that is
    missing or whose sha256 differs, and unreadable parts.  Messages name the part, never a record.
    """
    root = Path(root)
    meta_dir = root / METADATA_DIR
    try:
        raw = ensure_within(root, meta_dir / FREEZE_NAME).read_bytes()
    except OSError:
        raise _tampered("freeze_v1.json is missing: the metadata was never frozen or the freeze was interrupted") from None
    try:
        freeze = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise _tampered("freeze_v1.json is not valid JSON") from None
    if not isinstance(freeze, dict) or not isinstance(freeze.get("sha256"), dict) or not isinstance(
        freeze.get("data_release"), str
    ):
        raise _tampered("freeze_v1.json lacks data_release or sha256")
    if raw != canonical_json_bytes(freeze):
        raise _tampered("freeze_v1.json is not in its canonical form")
    sha256: dict[str, Any] = freeze["sha256"]
    for kind in _METADATA_NAME:  # exactly one file per snapshot part
        _frozen_name(sha256, kind)
    parts: dict[str, bytes] = {}
    for name, digest in sorted(sha256.items()):
        kind = next((k for k, pattern in _METADATA_NAME.items() if pattern.fullmatch(name)), None)
        if kind is None or not isinstance(digest, str) or _HEX64.fullmatch(digest) is None:
            raise _tampered("freeze_v1.json lists an unexpected metadata entry")
        try:
            data = ensure_within(root, meta_dir / name).read_bytes()
        except OSError:
            raise _tampered(f"{name} is missing") from None
        if sha256_hex(data) != digest:
            raise _tampered(f"{name} differs from its frozen sha256")
        parts[kind] = data
    try:
        status = json.loads(parts["status"].decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise _tampered("the status snapshot is not valid JSON") from None
    if not isinstance(status, dict):
        raise _tampered("the status snapshot is not a mapping")
    return FrozenMetadata(
        files=_json_list(parts["files"], "files"),
        cases=_json_list(parts["cases"], "cases"),
        annotations=_json_list(parts["annotations"], "annotations"),
        projects=_json_list(parts["projects"], "projects"),
        status=status,
        freeze=freeze,
    )


# =========================================================================== qc/headers_v1.jsonl (D-18, D-22)
#: ``qc/headers_v1.jsonl``: the canonical TIFF-header records, one per frame row.
HEADERS_NAME = "headers_v1.jsonl"
#: Working-log timestamp; never part of the canonical file (hashed outputs carry no timestamps, D-33).
_HEADER_TRANSIENT_KEYS = ("probed_at",)


def headers_v1_bytes(records: Iterable[Mapping[str, Any]]) -> bytes:
    """Canonical ``headers_v1.jsonl``: the last record of every ``gdc_file_id``, sorted by it, keys sorted.

    A record without a string ``gdc_file_id`` is a ``ValueError``; the working-log field ``probed_at`` is dropped.
    """
    last: dict[str, dict[str, Any]] = {}
    for record in records:
        file_id = record.get("gdc_file_id") if isinstance(record, Mapping) else None
        if not isinstance(file_id, str) or not file_id:
            raise ValueError("a header record has no gdc_file_id")
        last[file_id] = {k: v for k, v in record.items() if k not in _HEADER_TRANSIENT_KEYS}
    return jsonl_bytes(last[file_id] for file_id in sorted(last))


def read_headers_v1(path: Path) -> dict[str, dict[str, Any]]:
    """The records of ``headers_v1.jsonl`` by ``gdc_file_id`` (what ``draw_selection`` takes).

    A missing file is ``SelectionError("E_HEADERS_MISSING")``: the draw never runs without probed headers (D-22).
    """
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        raise SelectionError("E_HEADERS_MISSING", "qc/headers_v1.jsonl is missing; run probe_headers first") from None
    records: dict[str, dict[str, Any]] = {}
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError:
            raise SelectionError("E_HEADERS_MISSING", f"qc/headers_v1.jsonl line {number} is not valid JSON") from None
        file_id = record.get("gdc_file_id") if isinstance(record, dict) else None
        if not isinstance(file_id, str):
            raise SelectionError("E_HEADERS_MISSING", f"qc/headers_v1.jsonl line {number} has no gdc_file_id")
        records[file_id] = record
    return records


# =========================================================================== rendering (D-27..D-33)
CANONICAL_CONFIG_REL = "experiments/configs/tcga_nsclc_luad_lusc.yaml"
CANONICAL_SUMS_REL = "experiments/datasets/tcga_nsclc/SHA256SUMS.v1"

COHORT_DIR = "tcga_nsclc"
MANIFEST_DIR = "manifest"
LABELS_DIR = "labels"
QC_DIR = "qc"
FRAME_NAME = "frame_v1.csv"
EXCLUSIONS_NAME = "exclusions_v1.csv"
SELECTION_NAME = "selection_v1.csv"
RESERVE_NAME = "reserve_v1.csv"
REPLACEMENTS_NAME = "replacements_v1.csv"
SUMMARY_NAME = "summary_v1.json"
SELECTION_SHA_NAME = "selection_v1.sha256"
QC_FAILURES_NAME = "qc_failures.csv"
LABEL_NAME = f"{tcga_nsclc.DATASET_NAME}.csv"

#: Label CSV columns (D-28): DATASET section 8.1 order, then the three extras.
LABEL_COLUMNS = (
    "slide_id",
    "slide_ref",
    "patient_id",
    "class_label",
    "split",
    "fold",
    "site_id",
    "tss_code",
    "gdc_file_id",
    "gdc_case_id",
    "md5sum",
    "file_size",
    "sample_submitter_id",
    "slide_submitter_id",
    "project_id",
    "primary_diagnosis",
    "morphology_icdo3",
    "gdc_data_release",
    "selection_version",
    "mag_class",
    "compression",
    "annotation_flags",
)
#: ``manifest/replacements_v1.csv`` columns (D-29); header only until QC failures are applied (``replacement.py``, D-47).
REPLACEMENT_COLUMNS = (
    "failed_patient_id",
    "failed_gdc_file_id",
    "reason_code",
    "source",
    "replacement_patient_id",
    "replacement_gdc_file_id",
    "site_id",
    "unit_mag",
    "class_label",
    "split",
    "fold",
)

_TASK_NAME = "NSCLC histological subtype: LUAD vs LUSC (TCGA diagnostic FFPE H&E WSIs)"
_TASK_DESCRIPTION = (
    "Slide-level binary classification of primary lung adenocarcinoma (LUAD) vs lung squamous cell "
    "carcinoma (LUSC) on TCGA diagnostic (DX, FFPE) H&E whole-slide images, one slide per patient. "
    "Research / screening-support use only; not a diagnostic device."
)
YAML_HEADER = "# GENERATED by build_selection.py - do not edit\n"


@dataclass(frozen=True)
class RenderContext:
    """Everything :func:`render_outputs` reads besides the draw result (D-22, D-33).

    ``data_dir`` is the *logical* data directory (``slide_ref`` is relative to it; the cohort lives in
    ``<data_dir>/tcga_nsclc``), ``config_out`` / ``sums_out`` the logical YAML and ``SHA256SUMS.v1`` locations; all
    relative paths written into artifacts derive from them.  ``freeze`` is the tamper-checked
    :class:`FrozenMetadata` (``freeze.freeze`` is the record, ``freeze.synthetic`` the D-08 flag),
    ``headers_bytes`` the canonical ``qc/headers_v1.jsonl`` and ``qc_failures_bytes`` the bytes of
    ``qc/qc_failures.csv`` (``None`` when the draw had no failures).
    """

    data_dir: Path
    config_out: Path
    sums_out: Path
    freeze: FrozenMetadata
    headers_bytes: bytes
    qc_failures_bytes: bytes | None = None


class RenderedOutputs(dict[Path, bytes]):
    """``{absolute logical path: bytes}`` as returned by :func:`render_outputs`, remembering its context.

    The context lets :func:`write_outputs` apply the synthetic / canonical-layout guards and
    :func:`verify_outputs` name mismatches; a plain ``dict`` can be passed together with ``ctx=``.
    """

    ctx: RenderContext

    def __init__(self, data: Mapping[Path, bytes], ctx: RenderContext) -> None:
        super().__init__(data)
        self.ctx = ctx

    def copy(self) -> RenderedOutputs:
        return RenderedOutputs(self, self.ctx)


def _logical(path: Path | str) -> Path:
    """The absolute form of *path* without resolving symlinks (artifacts hold logical, machine-free paths)."""
    return Path(os.path.abspath(path))


def _relpath(target: Path, start: Path) -> str:
    """``os.path.relpath(target, start)`` as POSIX text: the one relative-path rule of D-33."""
    rel = os.path.relpath(target, start).replace(os.sep, "/")
    if "\n" in rel:
        raise ValueError("artifact paths must not contain a newline")
    return rel


def _cohort_root(ctx: RenderContext) -> Path:
    return _logical(ctx.data_dir) / COHORT_DIR


def _rows_csv(rows: Iterable[Any], columns: Sequence[str]) -> bytes:
    """CSV of dataclass rows: the cells of *columns* from ``row.to_dict()`` (booleans, ``None`` and floats canonical)."""
    table = []
    for row in rows:
        values = row.to_dict()
        table.append([values[name] for name in columns])
    return csv_bytes(columns, table)


def frame_csv_bytes(frame: selection.Frame) -> bytes:
    """``manifest/frame_v1.csv``: the frame rows in :data:`selection.FRAME_COLUMNS`, sorted by patient id."""
    rows = sorted(frame.rows, key=lambda row: (row.patient_id, row.dx_index, row.file_name))
    return _rows_csv(rows, selection.FRAME_COLUMNS)


def exclusions_csv_bytes(exclusions: Iterable[selection.Exclusion]) -> bytes:
    """``manifest/exclusions_v1.csv`` in the order given (the draw sorts by stage, code, patient, file id)."""
    return _rows_csv(exclusions, selection.EXCLUSION_COLUMNS)


def selection_csv_bytes(rows: Iterable[selection.SelectionRow]) -> bytes:
    """``manifest/selection_v1.csv`` (D-27), sorted by patient id."""
    return _rows_csv(sorted(rows, key=lambda row: row.patient_id), selection.SELECTION_COLUMNS)


def reserve_csv_bytes(rows: Iterable[selection.ReserveRow]) -> bytes:
    """``manifest/reserve_v1.csv`` (D-29), sorted by patient id."""
    return _rows_csv(sorted(rows, key=lambda row: row.patient_id), selection.RESERVE_COLUMNS)


def replacements_csv_bytes(rows: Iterable[Any]) -> bytes:
    """``manifest/replacements_v1.csv`` (D-29): the replacement log in the order given; header only without failures.

    *rows* are :class:`wsi_ai.datasets.replacement.ReplacementRow` objects (anything with ``to_dict()``); the draw
    result carries them sorted by failed patient.
    """
    return _rows_csv(rows, REPLACEMENT_COLUMNS)


def label_csv_bytes(rows: Iterable[selection.SelectionRow], *, data_release: str, selection_version: str) -> bytes:
    """The label CSV (D-28): :data:`LABEL_COLUMNS`, sorted by patient id; ``slide_ref`` / ``slide_id`` are derived here."""
    table = []
    for row in sorted(rows, key=lambda r: r.patient_id):
        table.append(
            [
                row.slide_id,
                row.slide_ref,
                row.patient_id,
                row.class_label,
                row.split,
                row.fold,
                row.site_id,
                row.tss_code,
                row.gdc_file_id,
                row.gdc_case_id,
                row.md5sum,
                row.file_size,
                row.sample_submitter_id,
                row.slide_submitter_id,
                row.project_id,
                row.primary_diagnosis,
                row.morphology_icdo3,
                data_release,
                selection_version,
                row.mag_class,
                row.compression,
                row.annotation_flags,
            ]
        )
    return csv_bytes(LABEL_COLUMNS, table)


def compute_cohort_id(label_csv: bytes) -> str:
    """``"coh_" + sha256(label CSV bytes)[:16]`` (D-28, D-33)."""
    return "coh_" + sha256_hex(label_csv)[:16]


def task_yaml_bytes(doc: Mapping[str, Any]) -> bytes:
    """The task YAML: the ASCII header comment, then ``yaml.safe_dump`` of *doc* in insertion order (RESEARCH Pattern 3).

    ``allow_unicode=False`` escapes every non-ASCII character, so the file loads identically under any locale
    codec (``load_task_config`` reads with ``Path.read_text()``); PyYAML quotes release strings such as ``'46.0'``
    and timestamps that would otherwise load as numbers or dates.  PyYAML is imported here, not at module import.
    """
    import yaml

    text = yaml.safe_dump(dict(doc), sort_keys=False, allow_unicode=False, default_flow_style=False, width=10**6)
    return (YAML_HEADER + text).encode("ascii")


def _policy_record(result: SelectionResult, headers_sha: str) -> dict[str, Any]:
    """The draw's ``magnification_policy`` plus the sha256 of the headers it was drawn from (D-19)."""
    return {**result.magnification_policy, "headers_sha256": headers_sha}


def _per_fold_text(per_fold: Mapping[int, Any]) -> dict[str, Any]:
    """JSON / YAML need string keys: ``{0: ...}`` becomes ``{"0": ...}``."""
    return {str(fold): dict(info) for fold, info in sorted(per_fold.items())}


#: DR46 expectations a summary pairs with the actual counts (D-29, RESEARCH "Verified DR46 expectations").  A synthetic
#: or another-release freeze is not expected to match; the pairs are recorded, never enforced.
_DR46_NOTE = (
    "expected: DATASET / CONTEXT figures (pre-mimic) and RESEARCH figures simulated on live Data Release 46.0 "
    "(post-mimic); recorded for review only, a different release or a synthetic cohort need not match"
)


def _annotation_patients(exclusions: Iterable[selection.Exclusion]) -> int:
    """Distinct patients with a file excluded by ``X_ANNOT`` (the code may follow other failing codes in ``detail``)."""
    return len(
        {
            e.patient_id
            for e in exclusions
            if e.patient_id and tcga_nsclc.Reason.X_ANNOT.value in e.detail.split(";")
        }
    )


def _expected_vs_actual(result: SelectionResult) -> dict[str, Any]:
    counts = result.frame.counts
    eligible = counts["eligible_patients"]
    frame_rows = counts["frame_rows"]
    institutions = counts["institutions"]
    return {
        "note": _DR46_NOTE,
        "pool_files": {"expected": 1053, "actual": counts["pool"]["files"]},
        "pool_patients": {"expected": 956, "actual": counts["pool"]["patients"]},
        "annotation_excluded_patients": {
            "expected": 47,
            "actual": _annotation_patients(result.frame.exclusions),
        },
        "eligible_patients": {
            "expected": {"context": 909, "research_post_mimic": 906},
            "actual": sum(eligible.values()),
        },
        "frame_rows": {
            "expected": {
                "context": {"total": 794, "LUAD": 427, "LUSC": 367},
                "research_post_mimic": {"total": 792, "LUAD": 425, "LUSC": 367},
            },
            "actual": {"total": sum(frame_rows.values()), **frame_rows},
        },
        "institutions": {
            "expected": {"total": 39, "dual_class_before_exclusions": 29, "dual_class_after_exclusions": 28},
            "actual": {
                "total": institutions["total"],
                "dual_class_before_exclusions": None,  # the frame does not recount sites before its exclusions
                "dual_class_after_exclusions": institutions["dual_class"],
            },
        },
    }


def _summary_doc(result: SelectionResult, ctx: RenderContext, headers_sha: str, qc_sha: str | None) -> dict[str, Any]:
    freeze = ctx.freeze.freeze
    input_sha256: dict[str, str | None] = {f"{METADATA_DIR}/{FREEZE_NAME}": sha256_hex(canonical_json_bytes(freeze))}
    for name, digest in sorted(freeze["sha256"].items()):
        input_sha256[f"{METADATA_DIR}/{name}"] = digest
    input_sha256[f"{QC_DIR}/{HEADERS_NAME}"] = headers_sha
    input_sha256[f"{QC_DIR}/{QC_FAILURES_NAME}"] = qc_sha
    per_fold = _per_fold_text(result.per_fold)
    return {
        "synthetic": ctx.freeze.synthetic,
        "parameters": {
            "config": result.config.to_dict(),
            "requested_policy": result.config.mag_policy,
            "applied_policy": result.magnification_policy["applied"],
            "input_sha256": input_sha256,
        },
        "counts": {**result.counts, "per_fold": per_fold},
        "institutions": [dict(row) for row in result.frame.institutions],
        "per_site": result.per_site,
        "per_partition": result.per_partition,
        "per_fold": per_fold,
        "bytes_selected": sum(row.file_size for row in result.selected),
        "magnification_policy": _policy_record(result, headers_sha),
        "expected_vs_actual": _expected_vs_actual(result),
        "warnings": list(result.warnings),
    }


def _yaml_doc(
    result: SelectionResult,
    ctx: RenderContext,
    *,
    cohort_id: str,
    label_sha: str,
    selection_sha: str,
    dataset_manifest: str,
    headers_sha: str,
    qc_sha: str | None,
) -> dict[str, Any]:
    freeze = ctx.freeze.freeze
    sha256 = freeze["sha256"]
    cfg = result.config
    release = freeze["data_release"]
    release_date = freeze.get("release_date")
    label_source = (
        f"NCI Genomic Data Commons open-access metadata, Data Release {release}"
        + (f" ({release_date})" if release_date else "")
        + ". class = cases.project.project_id (TCGA-LUAD -> LUAD, TCGA-LUSC -> LUSC), cross-checked against "
        "diagnoses.primary_diagnosis and diagnoses.morphology (ICD-O-3) of the diagnosis with "
        "diagnosis_is_primary_disease = true (allowlist: wsi_ai.datasets.tcga_nsclc.MORPHOLOGY_ALLOWLIST). "
        "Never derived from filenames, folder names or image content."
    )
    if ctx.freeze.synthetic:
        label_source = "SYNTHETIC TEST METADATA, not the real cohort. " + label_source
    return {
        "task_id": tcga_nsclc.TASK_ID,
        "task_name": _TASK_NAME,
        "description": _TASK_DESCRIPTION,
        "label_source": label_source,
        "label_mapping": {"LUAD": 0, "LUSC": 1},
        "prediction_unit": "slide",
        "grouping": "patient",
        "dataset_manifest": dataset_manifest,
        "dataset": {
            "name": tcga_nsclc.DATASET_NAME,
            "cohort_id": cohort_id,
            "source": "NCI GDC, projects " + " + ".join(tcga_nsclc.PROJECTS),
            "gdc_data_release": release,
            "gdc_api_tag": freeze.get("api_tag"),
            "dbgap_accession": freeze["dbgap_accession"],
            "gdc_filters": freeze["filters"],
            "one_slide_per_patient": "lowest_dx_index",
            "selection_seed": cfg.seed,
            "per_site_per_class_cap": cfg.per_site_cap,
            "target_per_class": cfg.target_per_class,
            "reserve_per_stratum": cfg.reserve_per_stratum,
            "magnification_policy": _policy_record(result, headers_sha),
            "site_column": "site_id",
            "fold_column": "fold",
            "test_split": "site_disjoint",
            "n_folds": cfg.n_folds,
            "counts": {
                "patients": len(result.selected),
                "per_class": dict(result.counts["selected"]),
                "institutions": dict(result.counts["sites"]),
                "test": dict(result.per_partition["test"]),
                "dev": dict(result.per_partition["dev"]),
                "per_fold": _per_fold_text(result.per_fold),
            },
            "selection_manifest_sha256": selection_sha,
            "label_csv_sha256": label_sha,
            "selection_config_fingerprint": cfg.fingerprint(),
            "exclusions": [reason.value for reason in tcga_nsclc.Reason],
            "excluded_classes_note": (
                "Solid Tissue Normal excluded: all TCGA lung normal slides are frozen sections "
                "(see DATASET section 9)."
            ),
            "synthetic": ctx.freeze.synthetic,
        },
        "label_provenance": {
            "gdc_api": freeze["gdc_api_url"],
            "retrieved_at": freeze["retrieved_at"],
            "files_sha256": sha256[_frozen_name(sha256, "files")],
            "cases_sha256": sha256[_frozen_name(sha256, "cases")],
            "annotations_sha256": sha256[_frozen_name(sha256, "annotations")],
            "projects_sha256": sha256[_frozen_name(sha256, "projects")],
            "status_sha256": sha256[_frozen_name(sha256, "status")],
            "manifest_sha256": sha256[_frozen_name(sha256, "manifest")],
            "headers_sha256": headers_sha,
            "qc_failures_sha256": qc_sha,
        },
        "acknowledgement": tcga_nsclc.TCGA_ACKNOWLEDGEMENT,
        "attribution": tcga_nsclc.attribution_text(release, freeze["dbgap_accession"]),
        "gdc_citation": tcga_nsclc.GDC_CITATION,
        "class_display_names": copy.deepcopy(tcga_nsclc.CLASS_DISPLAY_NAMES),
    }


def _sums_text(entries: Mapping[Path, str], start: Path) -> bytes:
    """``sha256sum`` format lines ``"<64 hex>  <path relative to start>"`` sorted by path (D-33)."""
    lines = sorted((_relpath(path, start), digest) for path, digest in entries.items())
    return "".join(f"{digest}  {rel}\n" for rel, digest in lines).encode("utf-8")


def render_outputs(result: SelectionResult, ctx: RenderContext) -> RenderedOutputs:
    """Render every cohort artifact in memory: ``{absolute logical path: bytes}`` (D-22, D-27..D-33).

    Reads only the draw *result*, ``ctx.freeze`` (tamper-checked :class:`FrozenMetadata`), the canonical headers and
    qc-failures bytes and the config inside *result*: never ``frame_v1.csv``, ``exclusions_v1.csv`` or
    ``selection_v1.csv`` from disk.  Outputs: the five manifest CSVs, ``summary_v1.json``, the label CSV, the task
    YAML (*config_out*), ``manifest/selection_v1.sha256`` and ``SHA256SUMS.v1`` (*sums_out*).  No timestamps other than
    the frozen ``retrieved_at``, hostnames or absolute paths are written.
    """
    root = _cohort_root(ctx)
    manifest_dir = root / MANIFEST_DIR
    config_out = _logical(ctx.config_out)
    sums_out = _logical(ctx.sums_out)
    freeze = ctx.freeze.freeze
    headers_sha = sha256_hex(ctx.headers_bytes)
    qc_sha = sha256_hex(ctx.qc_failures_bytes) if ctx.qc_failures_bytes is not None else None

    csvs: dict[Path, bytes] = {
        manifest_dir / FRAME_NAME: frame_csv_bytes(result.frame),
        manifest_dir / EXCLUSIONS_NAME: exclusions_csv_bytes(result.exclusions),
        manifest_dir / SELECTION_NAME: selection_csv_bytes(result.selected),
        manifest_dir / RESERVE_NAME: reserve_csv_bytes(result.reserve),
        manifest_dir / REPLACEMENTS_NAME: replacements_csv_bytes(result.replacements),
    }
    label_path = root / LABELS_DIR / LABEL_NAME
    label_bytes = label_csv_bytes(
        result.selected, data_release=freeze["data_release"], selection_version=result.config.selection_version
    )
    summary_path = manifest_dir / SUMMARY_NAME
    summary_bytes = canonical_json_bytes(_summary_doc(result, ctx, headers_sha, qc_sha))

    yaml_doc = _yaml_doc(
        result,
        ctx,
        cohort_id=compute_cohort_id(label_bytes),
        label_sha=sha256_hex(label_bytes),
        selection_sha=sha256_hex(csvs[manifest_dir / SELECTION_NAME]),
        dataset_manifest=_relpath(label_path, config_out.parent),
        headers_sha=headers_sha,
        qc_sha=qc_sha,
    )
    yaml_bytes = task_yaml_bytes(yaml_doc)

    # one entry list for selection_v1.sha256 (relative to manifest/) and SHA256SUMS.v1 (relative to its directory)
    entries: dict[Path, str] = {root / METADATA_DIR / FREEZE_NAME: sha256_hex(canonical_json_bytes(freeze))}
    for name, digest in freeze["sha256"].items():
        entries[root / METADATA_DIR / name] = digest
    entries[root / QC_DIR / HEADERS_NAME] = headers_sha
    if qc_sha is not None:
        entries[root / QC_DIR / QC_FAILURES_NAME] = qc_sha
    for path, data in csvs.items():
        entries[path] = sha256_hex(data)
    entries[summary_path] = sha256_hex(summary_bytes)
    entries[label_path] = sha256_hex(label_bytes)
    entries[config_out] = sha256_hex(yaml_bytes)

    outputs: dict[Path, bytes] = {
        **csvs,
        summary_path: summary_bytes,
        label_path: label_bytes,
        config_out: yaml_bytes,
        manifest_dir / SELECTION_SHA_NAME: _sums_text(entries, manifest_dir),
        sums_out: _sums_text(entries, sums_out.parent),
    }
    return RenderedOutputs(outputs, ctx)


def _resolved_within(path: Path, base: Path) -> bool:
    """True when *path* is *base* or lies below it, after resolving symlinks (so a link cannot smuggle a write)."""
    resolved, root = Path(path).resolve(), Path(base).resolve()
    return resolved == root or root in resolved.parents


def check_write_targets(
    *,
    data_dir: Path,
    config_out: Path | None,
    sums_out: Path | None,
    synthetic: bool,
) -> None:
    """Refuse writes that would put synthetic data beside the real cohort or real data into a non-canonical layout (D-02, D-08).

    The canonical targets are ``<repo>/data/raw`` (the real cohort), :data:`CANONICAL_CONFIG_REL` and
    :data:`CANONICAL_SUMS_REL`, with ``<repo>`` from :func:`wsi_ai.runtime.paths.repo_root` (which honours
    ``$WSI_REPO_ROOT``, so tests use a tmp skeleton).  *synthetic* metadata may not target the canonical config or
    sums file, nor the canonical data directory or anything below it: ``SelectionError("E_SYNTHETIC_GUARD")``.
    Real metadata may target the canonical config or sums file only when *data_dir* is exactly ``<repo>/data/raw``:
    ``SelectionError("E_NONCANONICAL_LAYOUT")``.  *config_out* and *sums_out* are ``None`` for commands that write
    only below the data directory (probe, download, QC); then only the data-directory rule applies.  Messages carry
    no paths (D-57); a missing repository root raises :class:`wsi_ai.runtime.paths.PathConfigError`.
    """
    repo = runtime_paths.repo_root()
    canonical_data = repo / "data" / "raw"

    def is_canonical(target: Path | None, relative: str) -> bool:
        return target is not None and Path(target).resolve() == (repo / relative).resolve()

    wants_canonical = is_canonical(config_out, CANONICAL_CONFIG_REL) or is_canonical(sums_out, CANONICAL_SUMS_REL)
    if synthetic:
        if _resolved_within(data_dir, canonical_data):
            raise SelectionError("E_SYNTHETIC_GUARD", "synthetic data may not be written into the canonical data directory")
        if wants_canonical:
            raise SelectionError(
                "E_SYNTHETIC_GUARD", "synthetic data may not be written to the canonical task config or checksum file"
            )
    elif wants_canonical and Path(data_dir).resolve() != canonical_data.resolve():
        raise SelectionError(
            "E_NONCANONICAL_LAYOUT",
            "the canonical task config and checksum file are written only for the canonical data directory",
        )


def _ctx_of(outputs: Mapping[Path, bytes], ctx: RenderContext | None) -> RenderContext:
    resolved = ctx if ctx is not None else getattr(outputs, "ctx", None)
    if resolved is None:
        raise TypeError("pass the RenderContext (ctx=) for outputs that are not a RenderedOutputs")
    return resolved


def write_outputs(outputs: Mapping[Path, bytes], ctx: RenderContext | None = None) -> list[Path]:
    """Write every rendered output through ``atomic_write_bytes``; the two checksum files go last.

    :func:`check_write_targets` runs first, so a refused layout writes nothing.  Cohort files are confined to the
    cohort root with :func:`ensure_within` (no symlinked component).  Returns the written paths, sorted.
    """
    ctx = _ctx_of(outputs, ctx)
    check_write_targets(
        data_dir=ctx.data_dir, config_out=ctx.config_out, sums_out=ctx.sums_out, synthetic=ctx.freeze.synthetic
    )
    root = _cohort_root(ctx)
    last = [root / MANIFEST_DIR / SELECTION_SHA_NAME, _logical(ctx.sums_out)]
    order = [p for p in sorted(outputs) if p not in last] + [p for p in last if p in outputs]
    for path in order:
        target = Path(path)
        try:
            target.relative_to(root)
        except ValueError:
            pass
        else:
            target = ensure_within(root, target)
        atomic_write_bytes(target, outputs[path])
    return sorted(Path(p) for p in outputs)


def _repo_or_none() -> Path | None:
    try:
        return _logical(runtime_paths.repo_root())
    except PathConfigError:
        return None


def _display_name(path: Path, root: Path, repo: Path | None) -> str:
    """The name a mismatch is reported under: root-relative for cohort files, repo-relative for the YAML and the sums.

    Anything else (a layout outside the repository) is reported by its file name; never a barcode or a record.
    """
    for base in (root, repo):
        if base is None:
            continue
        try:
            return path.relative_to(base).as_posix()
        except ValueError:
            continue
    return path.name


_SUMS_LINE = re.compile(r"^([0-9a-f]{64})  (.+)$")


def verify_outputs(outputs: Mapping[Path, bytes], ctx: RenderContext | None = None) -> list[str]:
    """Names of the files that differ from their re-rendered bytes or from the sha256 a checksum file records (D-33).

    Every rendered output is byte-compared with the file on disk (a missing file is a mismatch); every file listed
    in the on-disk ``selection_v1.sha256`` and ``SHA256SUMS.v1`` is re-hashed against the recorded digest.  A listed
    path outside the cohort root, the repository and the YAML / sums directories is never opened
    (``"<checksum file>: entry outside the cohort layout"``), and a line that is not ``sha256sum`` format is reported
    as malformed.  The result is a sorted list of unique names (see :func:`_display_name`), empty when everything
    matches; it never contains a barcode or a record.
    """
    ctx = _ctx_of(outputs, ctx)
    root = _cohort_root(ctx)
    repo = _repo_or_none()
    allowed = [root, _logical(ctx.config_out).parent, _logical(ctx.sums_out).parent]
    if repo is not None:
        allowed.append(repo)

    def name_of(path: Path) -> str:
        return _display_name(path, root, repo)

    bad: set[str] = set()
    for path, expected in outputs.items():
        try:
            on_disk = Path(path).read_bytes()
        except OSError:
            bad.add(name_of(Path(path)))
            continue
        if on_disk != expected:
            bad.add(name_of(Path(path)))
    for sums_path in (root / MANIFEST_DIR / SELECTION_SHA_NAME, _logical(ctx.sums_out)):
        try:
            text = sums_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            bad.add(name_of(sums_path))
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            match = _SUMS_LINE.match(line)
            if match is None:
                bad.add(f"{name_of(sums_path)}: malformed line {number}")
                continue
            target = Path(os.path.normpath(sums_path.parent / match.group(2)))
            if not any(_lexically_within(target, base) for base in allowed):
                bad.add(f"{name_of(sums_path)}: entry outside the cohort layout")
                continue
            try:
                if _lexically_within(target, root):
                    ensure_within(root, target)  # no symlinked component below the cohort root
                digest = sha256_file(target)
            except (OSError, UnsafePathError):
                bad.add(name_of(target))
                continue
            if digest != match.group(1):
                bad.add(name_of(target))
    return sorted(bad)


def _lexically_within(path: Path, base: Path) -> bool:
    try:
        path.relative_to(base)
    except ValueError:
        return False
    return True
