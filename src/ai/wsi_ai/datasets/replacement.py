"""QC-failure intake and deterministic reserve replacement of the TCGA-NSCLC cohort (Phase 6, D-46, D-47).

Two halves:

* **Intake (D-46).**  :func:`merge_failures` turns every failure source (the append-only QC record history, the
  reviewer's manual decisions, ``_logs/download_failures.csv`` and ``qc/external_failures.csv``) into one sorted list
  of :class:`FailureRow` (``qc/qc_failures.csv``).  It never looks at the current selection, so a replaced patient's
  failure survives its leaving the selection and the next ``draw --qc-failures`` cannot reinstate it.
  :func:`resolve_failure_target`, :func:`map_prepare_code`, :func:`validate_reason` and
  :func:`append_external_failure` are the building blocks of ``qc_slides.py add-failure`` (Phase 7's feedback path).
* **Replacement (D-47).**  :func:`apply_qc_replacements` works on a draw recomputed on the *full* frame: within each
  (unit, class) the final selection is the first ``a_u`` candidates of ``[selected by draw_rank, reserve by
  reserve_rank]`` that did not fail, replacements inherit ``split`` and ``fold``, and when a unit and class run out of
  candidates the lowest-ranked selected patients of the other class in that unit get ``X_BALANCE_DROP`` so the
  partition stays balanced.  The outcome is a pure function of (draw result, failure rows); no input order matters.

Engineering failures (``cuda_out_of_memory``, ``slide_id_mismatch`` ...) and a missing download are never replacement
triggers: they are fixed and rerun so bugs cannot reshape the cohort (D-46).  Standard library plus
:mod:`wsi_ai.datasets.cohort_io`, :mod:`wsi_ai.datasets.selection`, :mod:`wsi_ai.datasets.tcga_nsclc`,
:mod:`wsi_ai.datasets.errors`, :mod:`wsi_ai.privacy`, :mod:`wsi_ai.slide_identity` and
:func:`wsi_ai.tasks.labels.patient_key`.  Messages carry codes and counts, never barcodes, GDC ids or file names (D-57).
"""

from __future__ import annotations

import csv
import dataclasses
import io
import os
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from wsi_ai import privacy
from wsi_ai.datasets import cohort_io, selection, tcga_nsclc
from wsi_ai.datasets.cohort_io import REPLACEMENT_COLUMNS
from wsi_ai.datasets.errors import SelectionError
from wsi_ai.datasets.selection import Exclusion, ReserveRow, SelectionResult, SelectionRow
from wsi_ai.datasets.tcga_nsclc import Reason
from wsi_ai.slide_identity import is_valid_slide_id
from wsi_ai.tasks.labels import PATIENT_KEY_PATTERN
from wsi_ai.tasks.labels import patient_key as _patient_key

#: ``qc/qc_failures.csv`` columns (D-46).
QC_FAILURES_COLUMNS = ("gdc_file_id", "patient_id", "reason_code", "source", "detail")

#: The values of ``source`` (D-46): the QC record history, the reviewer, the downloader and the prepare / manual feedback path.
FAILURE_SOURCES = ("auto", "manual", "download", "prepare")
#: The sources ``qc/external_failures.csv`` may carry (``add-failure --source``).
EXTERNAL_SOURCES = ("manual", "prepare")

_PATIENT_ID = re.compile(r"^TCGA-[A-Z0-9]{2}-[A-Z0-9]{4}$")
_REASON_VALUES = frozenset(reason.value for reason in Reason)
#: ``origin`` of a selection row that took the place of a failed patient (D-27).
ORIGIN_REPLACEMENT = "reserve_replacement"


# --------------------------------------------------------------------------- rows
@dataclass(frozen=True)
class FailureRow:
    """One row of ``qc/qc_failures.csv``: a file that must leave the cohort and why.

    Identifiers are validated on construction (a GDC UUID, a TCGA patient barcode, a known ``X_`` reason code and a
    known source); ``detail`` is short free text.  A bad value raises ``ValueError`` without echoing it.
    """

    gdc_file_id: str
    patient_id: str
    reason_code: str
    source: str
    detail: str = ""

    def __post_init__(self) -> None:
        if not (isinstance(self.gdc_file_id, str) and privacy.GDC_UUID.fullmatch(self.gdc_file_id)):
            raise ValueError("gdc_file_id is not a GDC file UUID")
        if not (isinstance(self.patient_id, str) and _PATIENT_ID.fullmatch(self.patient_id)):
            raise ValueError("patient_id is not a TCGA patient barcode")
        if not (isinstance(self.reason_code, str) and self.reason_code in _REASON_VALUES and self.reason_code.startswith("X_")):
            raise ValueError("reason_code is not a known X_ reason code")
        if self.source not in FAILURE_SOURCES:
            raise ValueError("source must be auto, manual, download or prepare")
        if not isinstance(self.detail, str):
            raise ValueError("detail must be text")

    def sort_key(self) -> tuple[str, str, str, str, str]:
        return (self.patient_id, self.gdc_file_id, self.reason_code, self.source, self.detail)

    def cells(self) -> list[str]:
        return [self.gdc_file_id, self.patient_id, self.reason_code, self.source, self.detail]


@dataclass(frozen=True)
class ReplacementRow:
    """One row of ``manifest/replacements_v1.csv`` (columns: :data:`REPLACEMENT_COLUMNS`).

    ``replacement_*`` are empty when the failed patient could not be replaced (the reserve of its unit and class was
    exhausted, D-47); ``fold`` is ``None`` for test rows.
    """

    failed_patient_id: str
    failed_gdc_file_id: str
    reason_code: str
    source: str
    replacement_patient_id: str
    replacement_gdc_file_id: str
    site_id: str
    unit_mag: str
    class_label: str
    split: str
    fold: int | None

    def to_dict(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in REPLACEMENT_COLUMNS}


# --------------------------------------------------------------------------- qc_failures.csv
def qc_failures_csv_bytes(rows: Iterable[FailureRow]) -> bytes:
    """The canonical ``qc/qc_failures.csv``: rows de-duplicated and sorted by (patient, file, reason, source, detail)."""
    ordered = sorted(set(rows), key=FailureRow.sort_key)
    return cohort_io.csv_bytes(QC_FAILURES_COLUMNS, [row.cells() for row in ordered])


def parse_failures_csv(data: bytes) -> list[FailureRow]:
    """The rows of a ``qc_failures.csv`` / ``external_failures.csv`` payload, in file order.

    UTF-8 (a BOM is tolerated), the header must be exactly :data:`QC_FAILURES_COLUMNS`, blank lines are skipped.  Any bad
    row raises ``ValueError`` naming the line number only (never the content).
    """
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("line 1: the file is not valid UTF-8") from None
    reader = csv.reader(io.StringIO(text, newline=""))
    header = [cell.strip() for cell in next(reader, [])]
    if tuple(header) != QC_FAILURES_COLUMNS:
        raise ValueError("line 1: the header must be " + ",".join(QC_FAILURES_COLUMNS))
    rows: list[FailureRow] = []
    for cells in reader:
        if not any(cell.strip() for cell in cells):
            continue
        if len(cells) != len(QC_FAILURES_COLUMNS):
            raise ValueError(f"line {reader.line_num}: expected {len(QC_FAILURES_COLUMNS)} columns")
        try:
            rows.append(FailureRow(*(cell.strip() for cell in cells[:4]), detail=cells[4].strip()))
        except ValueError as exc:
            raise ValueError(f"line {reader.line_num}: {exc}") from None
    return rows


def read_failures_csv(path: Path) -> list[FailureRow]:
    """:func:`parse_failures_csv` of the file at *path*; a missing file gives ``[]`` (no failures reported yet)."""
    path = Path(path)
    if not path.is_file():
        return []
    return parse_failures_csv(path.read_bytes())


# --------------------------------------------------------------------------- intake (D-46)
def merge_failures(
    *,
    qc_history: Iterable[Any],
    manual_review: Mapping[str, tuple[str, str]],
    download_failures: Iterable[Mapping[str, Any]],
    external: Iterable[FailureRow],
) -> list[FailureRow]:
    """Every failure source merged into the sorted rows of ``qc/qc_failures.csv`` (D-46).

    Built only from append-only histories and never from the current selection, so a replaced patient's failure
    survives its leaving the selection and ``draw --qc-failures`` cannot reinstate it:

    * ``auto``: one row per ``gdc_file_id`` with any ``qc_status == "fail"`` record in *qc_history* (every raw automatic
      :class:`wsi_ai.datasets.slide_qc.QcRecord` of ``qc/qc_records.jsonl`` in log order, before the manual review is
      applied); ``reason_code`` and ``detail`` come from its earliest failing record and a later passing record never
      removes the row;
    * ``manual``: the ``fail`` decisions of *manual_review* (``slide_id -> (decision, detail)``), resolved to
      ``(gdc_file_id, patient_id)`` through the same history (a slide the history never saw is skipped, never guessed),
      reason ``X_QC_MANUAL`` with the reviewer's text as detail;
    * ``download``: rows of ``_logs/download_failures.csv`` whose ``reason_code`` starts with ``X_`` (``X_QC_UNAVAILABLE``,
      ``X_QC_MD5``); transient failures without an ``X_`` reason are not replacement triggers (rerun ``fetch``);
    * the rows of ``qc/external_failures.csv`` (*external*, sources ``manual`` / ``prepare``) as they are.

    Rows are de-duplicated and sorted by (patient, file, reason, source, detail).  There is no selection argument.
    """
    rows: set[FailureRow] = set()
    seen: dict[str, tuple[str, str]] = {}  # slide_id -> (gdc_file_id, patient_id), first record wins
    failed: set[str] = set()
    for record in qc_history:
        seen.setdefault(record.slide_id, (record.gdc_file_id, record.patient_id))
        if record.qc_status != "fail" or record.gdc_file_id in failed:
            continue
        if not record.qc_reason:
            raise ValueError("a failing QC record carries no reason code")
        failed.add(record.gdc_file_id)  # the earliest failing record decides reason and detail
        rows.add(FailureRow(record.gdc_file_id, record.patient_id, record.qc_reason, "auto", record.qc_detail or ""))
    for slide_id, (decision, detail) in manual_review.items():
        if decision == "fail" and slide_id in seen:
            file_id, patient = seen[slide_id]
            rows.add(FailureRow(file_id, patient, Reason.X_QC_MANUAL.value, "manual", detail))
    for entry in download_failures:
        reason = str(entry.get("reason_code") or "")
        if reason.startswith("X_"):
            rows.add(
                FailureRow(
                    str(entry.get("gdc_file_id") or ""),
                    str(entry.get("patient_id") or ""),
                    reason,
                    "download",
                    str(entry.get("detail") or ""),
                )
            )
    rows.update(external)
    return sorted(rows, key=FailureRow.sort_key)


def resolve_failure_target(
    selected_rows: Iterable[SelectionRow],
    *,
    slide_id: str | None = None,
    gdc_file_id: str | None = None,
    patient_key: str | None = None,
    task_id: str = tcga_nsclc.TASK_ID,
) -> SelectionRow:
    """The one selected row an ``add-failure`` identifier names (D-46).

    Exactly one of *slide_id*, *gdc_file_id* and *patient_key* (the R-27 key ``pat_`` + 16 hex that Phase 7 outputs
    carry, computed by :func:`wsi_ai.tasks.labels.patient_key` over the selected rows) is accepted; passing none or
    several is a ``ValueError``.  A malformed identifier raises ``E_UNSAFE_NAME`` before any lookup, and zero or several
    matching rows raise ``E_NOT_REPLACEABLE`` (exit 2).  Messages carry counts, never the identifier.
    """
    given = {kind: value for kind, value in (("slide_id", slide_id), ("gdc_file_id", gdc_file_id), ("patient_key", patient_key)) if value is not None}
    if len(given) != 1:
        raise ValueError("pass exactly one of slide_id, gdc_file_id and patient_key")
    ((kind, value),) = given.items()
    if kind == "slide_id":
        valid = is_valid_slide_id(value)
    elif kind == "gdc_file_id":
        valid = privacy.GDC_UUID.fullmatch(value) is not None
    else:
        valid = PATIENT_KEY_PATTERN.fullmatch(value) is not None
    if not valid:
        raise SelectionError("E_UNSAFE_NAME", f"the {kind} is not a well-formed identifier")
    wanted = value.lower() if kind == "gdc_file_id" else value
    matches = [
        row
        for row in selected_rows
        if (row.slide_id if kind == "slide_id" else row.gdc_file_id if kind == "gdc_file_id" else _patient_key(task_id, row.patient_id))
        == wanted
    ]
    if len(matches) != 1:
        raise SelectionError("E_NOT_REPLACEABLE", f"the {kind} matches {len(matches)} selected rows, exactly one is required")
    return matches[0]


def map_prepare_code(code: str) -> Reason:
    """The QC reason of a ``prepare_features`` failure code (D-46); engineering failures are never replaced.

    ``slide_unreadable``, ``no_mpp``, ``mpp_out_of_tolerance``, ``candidate_cap_reached`` and ``too_few_patches`` map to
    their ``X_QC_*`` reason (:data:`wsi_ai.datasets.tcga_nsclc.PREPARE_FAILURE_REASONS`).  ``slide_id_mismatch``,
    ``cuda_out_of_memory``, ``feature_cache_error``, ``internal_error``, ``manifest_error``, ``slide_missing`` and any unknown
    code raise ``E_NOT_REPLACEABLE``: fix the cause and rerun (``slide_missing`` means run ``download.py fetch``), so bugs
    cannot reshape the cohort.
    """
    reason = tcga_nsclc.PREPARE_FAILURE_REASONS.get(code) if isinstance(code, str) else None
    if reason is None:
        known = code in tcga_nsclc.NOT_REPLACEABLE_PREPARE_CODES if isinstance(code, str) else False
        raise SelectionError(
            "E_NOT_REPLACEABLE",
            (f"prepare code {code!r} is an engineering or availability failure" if known else "unknown prepare code")
            + ": fix the cause and rerun instead of replacing the slide",
        )
    return reason


def validate_reason(code: str) -> Reason:
    """``add-failure --reason``: only the ``X_QC_*`` members of :class:`Reason` are accepted, else ``E_NOT_REPLACEABLE``."""
    if isinstance(code, str) and code.startswith("X_QC_") and code in _REASON_VALUES:
        return Reason(code)
    raise SelectionError("E_NOT_REPLACEABLE", "the reason must be one of the X_QC_* codes")


def append_external_failure(path: Path, row: FailureRow) -> None:
    """Append *row* to ``qc/external_failures.csv`` (header only when the file is new or empty); nothing else is touched.

    The one writer of that file (``add-failure``, the Phase 7 feedback path, D-46, D-58): it never opens
    ``manual_review.csv``, never rewrites earlier rows and records no timestamps.  Only the sources ``manual`` and
    ``prepare`` are external; an existing file must carry the :data:`QC_FAILURES_COLUMNS` header.  The caller confines
    *path* to the cohort root (``cohort_io.ensure_within``).
    """
    if row.source not in EXTERNAL_SOURCES:
        raise ValueError("the source of an external failure must be manual or prepare")
    path = Path(path)
    data = cohort_io.csv_bytes(QC_FAILURES_COLUMNS, [row.cells()])
    prefix = b""
    if path.exists() and path.stat().st_size > 0:
        with open(path, "rb") as handle:
            existing = handle.read()
        if existing.split(b"\n", 1)[0].decode("utf-8-sig").strip() != ",".join(QC_FAILURES_COLUMNS):
            raise ValueError("external_failures.csv has an unexpected header")
        data = data.split(b"\n", 1)[1]
        prefix = b"" if existing.endswith(b"\n") else b"\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "ab") as handle:
        handle.write(prefix + data)
        handle.flush()
        os.fsync(handle.fileno())


# --------------------------------------------------------------------------- replacement (D-47)
def _failure_index(failures: Iterable[FailureRow]) -> dict[str, FailureRow]:
    """The reported failure of each file: the first of its rows in (reason, source, detail) order."""
    index: dict[str, FailureRow] = {}
    for row in sorted(set(failures), key=lambda r: (r.gdc_file_id, r.reason_code, r.source, r.detail, r.patient_id)):
        index.setdefault(row.gdc_file_id, row)
    return index


def _unit_key(row: SelectionRow) -> tuple[str, str]:
    return (row.site_id, row.unit_mag)


def _as_selection_row(reserve: ReserveRow, *, replaces: str) -> SelectionRow:
    """A reserve patient promoted into the selection; split, fold, unit and draw rank are inherited unchanged."""
    values = {field.name: getattr(reserve, field.name) for field in dataclasses.fields(SelectionRow)}
    values["origin"] = ORIGIN_REPLACEMENT
    values["replaces_patient_id"] = replaces
    return SelectionRow(**values)


def _class_counts(rows: Iterable[SelectionRow]) -> dict[str, int]:
    counter = Counter(row.class_label for row in rows)
    return {cls: counter.get(cls, 0) for cls in tcga_nsclc.CLASSES}


def _restat(
    result: SelectionResult,
    *,
    selected: Sequence[SelectionRow],
    reserve: Sequence[ReserveRow],
    exclusions: Sequence[Exclusion],
    eligible: Sequence[Any],
    replacements: Sequence[ReplacementRow],
    warnings: list[str],
    summary: dict[str, int],
) -> SelectionResult:
    """*result* with every derived table recomputed from the post-replacement rows (counts, per-site/partition/fold)."""
    cfg = result.config
    per_site: dict[str, Any] = {}
    for site in sorted({row.site_id for row in selected}):
        rows = [row for row in selected if row.site_id == site]
        units: dict[str, int] = {}
        for mag in sorted({row.unit_mag for row in rows}):
            n = min(_class_counts(r for r in rows if r.unit_mag == mag).values())
            if n > 0:
                units[mag] = n
        first = rows[0]
        per_site[site] = {
            **_class_counts(rows),
            "pairs": min(_class_counts(rows).values()),
            "partition": "test" if first.split == "test" else "dev",
            "fold": first.fold,
            "units": units,
        }
    per_partition: dict[str, Any] = {
        name: _class_counts(row for row in selected if row.split == name) for name in ("train", "val", "test")
    }
    per_partition["dev"] = _class_counts(row for row in selected if row.split != "test")
    per_fold: dict[int, Any] = {}
    for fold in range(cfg.n_folds):
        members = [row for row in selected if row.fold == fold]
        per_fold[fold] = {
            **_class_counts(members),
            "patients": len(members),
            "sites": len({row.site_id for row in members}),
        }

    by_stage_code: dict[str, dict[str, int]] = {}
    for exclusion in exclusions:
        codes = by_stage_code.setdefault(exclusion.stage, {})
        codes[exclusion.reason_code] = codes.get(exclusion.reason_code, 0) + 1
    test_sites = {row.site_id for row in selected if row.split == "test"}
    counts: dict[str, Any] = {
        **result.counts,
        "eligible": {cls: sum(h.row.class_label == cls for h in eligible) for cls in tcga_nsclc.CLASSES},
        "selected": _class_counts(selected),
        "reserve": _class_counts(row for row in reserve if row.status == "unused"),
        "pairs": sum(info["pairs"] for info in per_site.values()),
        "sites": {
            "selected": len(per_site),
            "test": len(test_sites),
            "dev": len(per_site) - len(test_sites),
        },
        "exclusions_by_stage_code": {
            stage: dict(sorted(by_stage_code[stage].items()))
            for stage in tcga_nsclc.STAGE_ORDER
            if stage in by_stage_code
        },
        "replacements": dict(summary),
    }
    policy = dict(result.magnification_policy)
    policy["pairs_20x"] = min(_class_counts(row for row in selected if row.mag_class == "20x").values())
    return dataclasses.replace(
        result,
        selected=tuple(selected),
        reserve=tuple(reserve),
        exclusions=selection._sort_exclusions(exclusions),
        counts=counts,
        per_site=per_site,
        per_partition=per_partition,
        per_fold=per_fold,
        warnings=warnings,
        magnification_policy=policy,
        eligible=tuple(eligible),
        replacements=tuple(replacements),
    )


def apply_qc_replacements(result: SelectionResult, failures: Iterable[FailureRow]) -> SelectionResult:
    """Replace every failed selected patient from the reserve of its own unit and class (D-47).

    *result* is the draw on the full frame.  For each (site, unit magnification, class) the final selection is the
    first ``a_u`` candidates of ``[selected by draw_rank, reserve by reserve_rank]`` whose file did not fail: a failed
    patient is replaced by the next unused reserve of its unit and class, a failed reserve is skipped (status
    ``failed``), and a replacement inherits ``split``, ``fold`` and ``unit_mag``.  Failed selected patients get an
    exclusion row (stage ``qc``, the failure's reason code); the replacement log records every failed selected patient.
    Failures naming a file that is neither selected nor reserve are ignored with a warning count.  ``assert_selection_invariants``
    holds on the returned result; no failures returns *result* unchanged.
    """
    reported = _failure_index(failures)
    if not reported:
        return result

    failed_files = set(reported)
    in_play = {row.gdc_file_id for row in (*result.selected, *result.reserve)}
    ignored = len(failed_files - in_play)

    selected_by_group: dict[tuple[str, str, str], list[SelectionRow]] = {}
    for row in result.selected:
        selected_by_group.setdefault((*_unit_key(row), row.class_label), []).append(row)
    reserve_by_group: dict[tuple[str, str, str], list[ReserveRow]] = {}
    for reserve_row in result.reserve:
        reserve_by_group.setdefault((*_unit_key(reserve_row), reserve_row.class_label), []).append(reserve_row)

    new_selected: list[SelectionRow] = []
    exclusions: list[Exclusion] = list(result.exclusions)
    replacements: list[ReplacementRow] = []
    used_for: dict[str, str] = {}
    removed_files: set[str] = set()
    for site, mag in sorted({_unit_key(row) for row in result.selected}):
        available: dict[str, list[tuple[bool, SelectionRow]]] = {}
        target: dict[str, int] = {}
        failed_selected: dict[str, list[SelectionRow]] = {}
        for cls in tcga_nsclc.CLASSES:
            chosen = sorted(selected_by_group.get((site, mag, cls), []), key=lambda r: r.draw_rank)
            spare = sorted(reserve_by_group.get((site, mag, cls), []), key=lambda r: r.reserve_rank)
            target[cls] = len(chosen)
            failed_selected[cls] = [row for row in chosen if row.gdc_file_id in failed_files]
            candidates = [(False, row) for row in chosen] + [(True, row) for row in spare]
            available[cls] = [(is_reserve, row) for is_reserve, row in candidates if row.gdc_file_id not in failed_files]
        keep = min(min(target.values()), min(len(rows) for rows in available.values()))
        for cls in tcga_nsclc.CLASSES:
            final = available[cls][:keep]
            promoted = [row for is_reserve, row in final if is_reserve]
            for is_reserve, row in final:
                if not is_reserve:
                    new_selected.append(row)
            dropped = [row for is_reserve, row in available[cls][keep:] if not is_reserve]
            short = [other for other in tcga_nsclc.CLASSES if len(available[other]) == keep and other != cls]
            for row in dropped:
                removed_files.add(row.gdc_file_id)
                exclusions.append(
                    Exclusion(
                        gdc_file_id=row.gdc_file_id,
                        patient_id=row.patient_id,
                        project_id=row.project_id,
                        site_id=row.site_id,
                        stage="balance",
                        reason_code=Reason.X_BALANCE_DROP.value,
                        detail=f"{Reason.X_BALANCE_DROP.value};short_class={short[0] if short else ''}",
                    )
                )
            for position, failed in enumerate(failed_selected[cls]):
                failure = reported[failed.gdc_file_id]
                removed_files.add(failed.gdc_file_id)
                exclusions.append(
                    Exclusion(
                        gdc_file_id=failed.gdc_file_id,
                        patient_id=failed.patient_id,
                        project_id=failed.project_id,
                        site_id=failed.site_id,
                        stage="qc",
                        reason_code=failure.reason_code,
                        detail=failure.reason_code,
                    )
                )
                taker = promoted[position] if position < len(promoted) else None
                if taker is not None:
                    new_selected.append(_as_selection_row(taker, replaces=failed.patient_id))  # type: ignore[arg-type]
                    used_for[taker.patient_id] = failed.patient_id
                replacements.append(
                    ReplacementRow(
                        failed_patient_id=failed.patient_id,
                        failed_gdc_file_id=failed.gdc_file_id,
                        reason_code=failure.reason_code,
                        source=failure.source,
                        replacement_patient_id=taker.patient_id if taker is not None else "",
                        replacement_gdc_file_id=taker.gdc_file_id if taker is not None else "",
                        site_id=failed.site_id,
                        unit_mag=failed.unit_mag,
                        class_label=failed.class_label,
                        split=failed.split,
                        fold=failed.fold,
                    )
                )

    new_reserve: list[ReserveRow] = []
    for row in result.reserve:
        if row.patient_id in used_for:
            row = dataclasses.replace(row, status="used", used_for_patient_id=used_for[row.patient_id])
        elif row.gdc_file_id in failed_files:
            row = dataclasses.replace(row, status="failed")
        new_reserve.append(row)
    new_reserve.sort(key=lambda r: r.patient_id)
    new_selected.sort(key=lambda r: r.patient_id)
    replacements.sort(key=lambda r: (r.failed_patient_id, r.failed_gdc_file_id))

    eligible = [h for h in result.eligible if h.row.gdc_file_id not in removed_files]
    exhausted = sum(1 for r in replacements if not r.replacement_patient_id)
    dropped_total = sum(1 for e in exclusions if e.stage == "balance") - sum(
        1 for e in result.exclusions if e.stage == "balance"
    )
    warnings = list(result.warnings)
    if ignored:
        warnings.append(f"{ignored} qc failures name no selected or reserve file and were ignored")
    if exhausted or dropped_total:
        warnings.append(
            f"reserve exhausted: {exhausted} failed patients without a replacement, "
            f"{dropped_total} patients dropped (X_BALANCE_DROP) to keep the classes balanced"
        )
    if any(n != result.config.target_per_class for n in _class_counts(new_selected).values()):
        warnings.append("selected totals differ from the target because of X_BALANCE_DROP rows")
    summary = {
        "failures_reported": len(reported),
        "failures_ignored": ignored,
        "failed_selected": len(replacements),
        "replaced": len(replacements) - exhausted,
        "balance_dropped": dropped_total,
        "reserve_used": len(used_for),
        "reserve_failed": sum(1 for row in new_reserve if row.status == "failed"),
    }
    updated = _restat(
        result,
        selected=new_selected,
        reserve=new_reserve,
        exclusions=exclusions,
        eligible=eligible,
        replacements=replacements,
        warnings=warnings,
        summary=summary,
    )
    selection.assert_selection_invariants(updated)
    return updated


__all__ = [
    "EXTERNAL_SOURCES",
    "FAILURE_SOURCES",
    "ORIGIN_REPLACEMENT",
    "QC_FAILURES_COLUMNS",
    "REPLACEMENT_COLUMNS",
    "FailureRow",
    "ReplacementRow",
    "append_external_failure",
    "apply_qc_replacements",
    "map_prepare_code",
    "merge_failures",
    "parse_failures_csv",
    "qc_failures_csv_bytes",
    "read_failures_csv",
    "resolve_failure_target",
    "validate_reason",
]
