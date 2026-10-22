"""TCGA-NSCLC slide QC CLI: QC the downloaded cohort, review it blind, finalize it honestly (Phase 6, D-48).

Subcommands, each a thin call into ``wsi_ai.datasets.slide_qc`` (no algorithm code lives here):

``run``
    QC every selected slide that is verified on disk (``--only-new`` keeps the latest logged record of slides that
    already have one, ``--rehash`` re-hashes the file instead of trusting the download sidecar, ``--workers N`` QCs
    on N threads) and write ``qc/slides_qc.csv`` (the latest record of every selected slide, D-43) and the
    non-hashed ``qc/qc_run_v1.json`` (timings and library versions), the descriptive ``qc/confounders_v1.json`` and
    ``.md`` (D-45) and ``qc/qc_failures.csv``: automatic, manual, download and external failures merged over the
    *whole* record history, never only the current selection (D-46), so a replaced patient's failure stays and the
    file keeps matching the digest ``draw --qc-failures`` recorded.  Each record is appended to the append-only working log ``qc/qc_records.jsonl`` as its slide
    finishes, so an interrupted run loses at most the slide in flight and ``--only-new`` resumes (RESEARCH Pitfall
    12).  ``--contact-sheet`` also renders the blinded pages ``qc/contact_sheet_pNN.png`` and
    ``qc/contact_sheet_index.csv``, creates the human-owned ``qc/manual_review.csv`` template when it is missing
    (never overwritten) and lists every selected slide without a review row in ``qc/manual_review_missing.csv``
    (D-44).  Exit 0 when every selected slide has a QC record, 1 when some are not on disk yet.
``add-failure``
    ``(--slide-id ID | --gdc-file-id ID | --patient-key KEY) (--reason X_QC_* | --prepare-code CODE) --source
    {manual,prepare} [--detail TEXT]``: validate every identifier, resolve exactly one selected row, map the prepare
    code (engineering failures and ``slide_missing`` are refused) and append one row to ``qc/external_failures.csv``
    -- the Phase 7 feedback path (D-46, D-58).  Zero or several matches and every refusal exit 2 and write nothing.
``finalize``
    Write ``qc/qc_final_v1.json`` (``status``, ``selected``, ``qc_pass``, ``pending_replacements``,
    ``unreviewed``).  ``complete`` needs every selected slide verified on disk and QC-passed (and not reported as
    failed), no unreviewed slide (counted over every selected slide against the on-disk contact-sheet index) and no
    replacement left undownloaded; it exits 0 only then and 1 otherwise (D-48).

Paths never come from the working directory (R-25, R-42): the data directory is ``--data-dir``, else
``$WSI_DATA_DIR``, else ``<repo>/data/raw``; the cohort root is always ``<data_dir>/tcga_nsclc``.  Every path flag
and ``$WSI_DATA_DIR`` must be absolute.  Synthetic cohorts are refused in the canonical data directory (D-08).

Each command prints one JSON object on stdout carrying counts only (D-57: never a TCGA barcode, GDC UUID or slide
file name).  A failure prints one ``{"error", "message"}`` object on stderr and exits with the shared code of
``wsi_ai.datasets.errors`` (2 usage / preflight / refused input, 3 integrity); never 4-8 (D-54).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import platform
import re
import sys
import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy
import openslide
import PIL
from wsi_ai.datasets import cohort_io, errors, replacement, slide_qc
from wsi_ai.datasets.errors import SelectionError
from wsi_ai.datasets.tcga_nsclc import TASK_ID, SelectionConfig
from wsi_ai.runtime import paths as runtime_paths
from wsi_ai.runtime.paths import PathConfigError
from wsi_ai.tasks.labels import patient_key

TOOL = "qc_slides/1"
_DOWNLOAD_FAILURES_REL = Path("_logs") / "download_failures.csv"
_STALE_PAGE = re.compile(r"^contact_sheet_p\d{2,}\.png$")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]+")
#: ``--detail`` is free text from a person or from Phase 7: control characters (newlines included) become spaces
#: and it is capped, so one report is always one short CSV line.
MAX_DETAIL = 500


# --------------------------------------------------------------------------- locations (R-25, R-42)
@dataclass(frozen=True)
class Locations:
    """The resolved, absolute places a command reads and writes."""

    data_dir: Path

    @property
    def root(self) -> Path:
        """The cohort root: always ``<data_dir>/tcga_nsclc`` (D-02)."""
        return self.data_dir / cohort_io.COHORT_DIR

    @property
    def qc_dir(self) -> Path:
        return self.root / cohort_io.QC_DIR

    def qc_file(self, name: str) -> Path:
        """A file below ``<root>/qc``, confined to the cohort root (no symlinked component)."""
        return cohort_io.ensure_within(self.root, self.qc_dir / name)

    def summary(self) -> dict[str, str]:
        return runtime_paths.resolved_paths_summary(data_dir=self.data_dir, cohort_root=self.root, qc_dir=self.qc_dir)


def _absolute(flag: str, value: str) -> Path:
    """*value* as a normalised absolute path; a relative one is a :class:`PathConfigError` (exit 2)."""
    try:
        path = Path(value).expanduser()
    except RuntimeError:
        raise PathConfigError(f"{flag} could not be expanded; pass an absolute path") from None
    if not path.is_absolute():
        raise PathConfigError(f"{flag} must be an absolute path; nothing is resolved from the working directory")
    return Path(os.path.normpath(path))


def _locations(args: argparse.Namespace) -> Locations:
    data_dir = _absolute("--data-dir", args.data_dir) if args.data_dir else runtime_paths.raw_data_dir()
    return Locations(Path(os.path.normpath(data_dir)))


def _emit(summary: dict[str, Any]) -> None:
    print(json.dumps(summary, indent=2, sort_keys=True))


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------- frozen state
def _read_json(path: Path, what: str) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise PathConfigError(f"{what} is missing or unreadable; run build_selection.py draw first") from None
    if not isinstance(data, dict):
        raise PathConfigError(f"{what} is not a JSON object")
    return data


def _read_csv_rows(path: Path, what: str) -> list[dict[str, str]]:
    try:
        with open(path, newline="", encoding="utf-8") as handle:
            return list(csv.DictReader(handle))
    except OSError:
        raise PathConfigError(f"{what} does not exist; run build_selection.py draw first") from None


@dataclass(frozen=True)
class State:
    """What every command needs: the draw configuration, the synthetic flag and the selected slides as QC rows."""

    config: SelectionConfig
    synthetic: bool
    rows: list[slide_qc.QcRow]


def _load_state(loc: Locations) -> State:
    """Read the summary, apply the synthetic / canonical-layout guard, then read the selection and label CSV."""
    summary = _read_json(loc.root / cohort_io.MANIFEST_DIR / cohort_io.SUMMARY_NAME, "manifest/summary_v1.json")
    try:
        config = SelectionConfig.from_dict(summary["parameters"]["config"])
    except (KeyError, TypeError, ValueError):
        raise PathConfigError("manifest/summary_v1.json has no readable parameters.config") from None
    synthetic = summary.get("synthetic") is True
    cohort_io.check_write_targets(data_dir=loc.data_dir, config_out=None, sums_out=None, synthetic=synthetic)
    selection_rows = _read_csv_rows(
        loc.root / cohort_io.MANIFEST_DIR / cohort_io.SELECTION_NAME, "manifest/selection_v1.csv"
    )
    label_rows = _read_csv_rows(loc.root / cohort_io.LABELS_DIR / cohort_io.LABEL_NAME, "the label CSV")
    try:
        rows = slide_qc.qc_rows_from_selection(label_rows, selection_rows)
    except (KeyError, ValueError) as exc:
        raise SelectionError("E_METADATA_INCONSISTENT", f"the selection manifests are inconsistent ({exc})") from None
    return State(config, synthetic, rows)


def _read_review(loc: Locations) -> dict[str, tuple[str, str]]:
    try:
        return slide_qc.read_manual_review(loc.qc_file(slide_qc.MANUAL_REVIEW_NAME))
    except ValueError as exc:
        raise PathConfigError(f"qc/{slide_qc.MANUAL_REVIEW_NAME} is malformed ({exc})") from None


def _read_index(loc: Locations) -> dict[str, tuple[int, int]]:
    try:
        return slide_qc.read_contact_sheet_index(loc.qc_file(slide_qc.CONTACT_SHEET_INDEX_NAME))
    except ValueError as exc:
        raise PathConfigError(f"qc/{slide_qc.CONTACT_SHEET_INDEX_NAME} is malformed ({exc})") from None


def _read_records(loc: Locations) -> list[slide_qc.QcRecord]:
    try:
        return slide_qc.read_records_log(loc.qc_file(slide_qc.RECORDS_LOG_NAME))
    except ValueError as exc:
        raise SelectionError(
            "E_METADATA_INCONSISTENT", f"qc/{slide_qc.RECORDS_LOG_NAME} holds a malformed record ({exc})"
        ) from None


def _merged_failures(
    loc: Locations, records: Sequence[slide_qc.QcRecord], review: dict[str, tuple[str, str]]
) -> list[replacement.FailureRow]:
    """Every failure source merged into the rows of ``qc/qc_failures.csv`` (D-46).

    Built from the whole append-only record history (never the current selection), the manual decisions,
    ``_logs/download_failures.csv`` and ``qc/external_failures.csv``, so a replaced patient's failure survives its
    leaving the selection and the next ``draw --qc-failures`` cannot reinstate it.
    """
    download_rows: list[dict[str, str]] = []
    download_path = cohort_io.ensure_within(loc.root, loc.root / _DOWNLOAD_FAILURES_REL)
    if download_path.is_file():
        download_rows = _read_csv_rows(download_path, "_logs/download_failures.csv")
    try:
        external = replacement.read_failures_csv(loc.qc_file(slide_qc.EXTERNAL_FAILURES_NAME))
        return replacement.merge_failures(
            qc_history=records, manual_review=review, download_failures=download_rows, external=external
        )
    except ValueError as exc:
        raise PathConfigError(f"a failure source is malformed ({exc})") from None


def _write(loc: Locations, name: str, data: bytes) -> Path:
    target = loc.qc_file(name)
    cohort_io.atomic_write_bytes(target, data)
    return target


# --------------------------------------------------------------------------- run
def _write_contact_sheets(loc: Locations, state: State) -> dict[str, Any]:
    """Render the blinded pages of every selected slide that opens, write them, the index and the review template."""
    thumbnails = slide_qc.collect_thumbnails(loc.data_dir, state.rows)
    pages = slide_qc.render_contact_sheets(thumbnails)
    keep = {slide_qc.contact_sheet_page_name(page.page) for page in pages}
    for page in pages:
        _write(loc, slide_qc.contact_sheet_page_name(page.page), page.png_bytes)
    for stale in sorted(loc.qc_dir.glob("contact_sheet_p*.png")):
        if stale.name not in keep and _STALE_PAGE.match(stale.name):
            cohort_io.ensure_within(loc.root, stale).unlink()  # tool-owned page of an earlier, larger selection
    _write(loc, slide_qc.CONTACT_SHEET_INDEX_NAME, slide_qc.contact_sheet_index_bytes(pages))
    created = slide_qc.ensure_manual_review_template(loc.qc_file(slide_qc.MANUAL_REVIEW_NAME), pages)
    # every selected slide without a manual_review.csv row (a reserve replacement shown later); the reviewer copies
    # the rows over by hand, this tool never edits manual_review.csv (D-44, D-46)
    missing = slide_qc.manual_review_missing_bytes(
        [row.slide_id for row in state.rows], _read_review(loc), _read_index(loc)
    )
    _write(loc, slide_qc.MANUAL_REVIEW_MISSING_NAME, missing)
    return {
        "pages": len(pages),
        "tiles": len(thumbnails),
        "review_template_created": created,
        "review_missing": max(0, len(missing.splitlines()) - 1),
    }


def _confounders(loc: Locations, records: Sequence[slide_qc.QcRecord]) -> None:
    tables = slide_qc.confounder_tables(records)
    header_summary: dict[str, Any] | None = None
    summary_path = loc.qc_dir / "header_summary_v1.json"
    if summary_path.is_file():
        header_summary = _read_json(summary_path, "qc/header_summary_v1.json")
    _write(loc, slide_qc.CONFOUNDERS_JSON_NAME, slide_qc.confounders_json_bytes(tables))
    _write(loc, slide_qc.CONFOUNDERS_MD_NAME, slide_qc.confounders_markdown(tables, header_summary).encode("utf-8"))


def _cmd_run(args: argparse.Namespace, loc: Locations) -> int:
    state = _load_state(loc)
    started_at, started = _now(), time.monotonic()
    timings: dict[str, float] = {}
    records = slide_qc.run_qc(
        loc.data_dir,
        state.rows,
        slide_qc.QcConfig.from_selection(state.config),
        records_log=loc.qc_file(slide_qc.RECORDS_LOG_NAME),
        only_new=args.only_new,
        rehash=args.rehash,
        workers=args.workers,
        timings=timings,
    )
    pending = slide_qc.pending_rows(loc.data_dir, state.rows)
    review = _read_review(loc)
    current = slide_qc.apply_manual_review(records, review)
    _write(loc, slide_qc.SLIDES_QC_NAME, slide_qc.slides_qc_csv_bytes(current))
    failures = _merged_failures(loc, _read_records(loc), review)
    _write(loc, cohort_io.QC_FAILURES_NAME, replacement.qc_failures_csv_bytes(failures))
    sheet = _write_contact_sheets(loc, state) if args.contact_sheet else None
    _confounders(loc, current)

    seconds = list(timings.values())
    run_doc = {
        "tool": TOOL,
        "started_at": started_at,
        "finished_at": _now(),
        "duration_s": round(time.monotonic() - started, 3),
        "workers": args.workers,
        "only_new": args.only_new,
        "rehash": args.rehash,
        "contact_sheet": args.contact_sheet,
        "selected": len(state.rows),
        "qc_new": len(timings),
        "qc_reused": len(records) - len(timings),
        "pending": len(pending),
        "qc_seconds": {
            "total": round(sum(seconds), 3),
            "mean": round(sum(seconds) / len(seconds), 3) if seconds else None,
            "max": round(max(seconds), 3) if seconds else None,
        },
        "config_fingerprint": state.config.fingerprint(),
        "library_versions": {
            "python": platform.python_version(),
            "openslide_python": openslide.__version__,
            "openslide": openslide.__library_version__,
            "numpy": numpy.__version__,
            "pillow": PIL.__version__,
        },
    }
    _write(loc, slide_qc.RUN_NAME, cohort_io.canonical_json_bytes(run_doc))

    summary: dict[str, Any] = {
        "command": "run",
        "synthetic": state.synthetic,
        "selected": len(state.rows),
        "qc_new": len(timings),
        "qc_reused": len(records) - len(timings),
        "pending": len(pending),
        "qc_status": dict(sorted(Counter(record.qc_status for record in current).items())),
        "failures_by_reason": dict(sorted(Counter(r.qc_reason for r in current if r.qc_status == "fail").items())),
        "failures_reported": {
            "total": len(failures),
            "by_source": dict(sorted(Counter(row.source for row in failures).items())),
            "by_reason": dict(sorted(Counter(row.reason_code for row in failures).items())),
        },
        "paths": loc.summary(),
    }
    if sheet is not None:
        summary["contact_sheet"] = sheet
    if pending:
        summary["note"] = f"{len(pending)} selected slides are not on disk yet; run download.py fetch and rerun"
    _emit(summary)
    return 0 if not pending else 1


# --------------------------------------------------------------------------- add-failure
def _clean_detail(text: str) -> str:
    return _CONTROL_CHARS.sub(" ", text).strip()[:MAX_DETAIL].strip()


def _cmd_add_failure(args: argparse.Namespace, loc: Locations) -> int:
    """Append one reported failure to ``qc/external_failures.csv`` (the Phase 7 feedback path, D-46, D-58).

    Everything is validated before the one append: the reason (``--reason`` must be an ``X_QC_*`` code, a
    ``--prepare-code`` is mapped and engineering failures are refused), the identifier (well-formed, then exactly one
    selected row) and the file's header.  Nothing else is written; ``manual_review.csv`` is never opened.  The report
    takes effect with ``run`` (merges it into ``qc_failures.csv``) and ``draw --qc-failures`` (replaces the patient).
    """
    if args.prepare_code is not None:
        reason = replacement.map_prepare_code(args.prepare_code)
    else:
        reason = replacement.validate_reason(args.reason)
    state = _load_state(loc)
    target = replacement.resolve_failure_target(
        state.rows,  # type: ignore[arg-type]  # only slide_id, gdc_file_id and patient_id are read
        slide_id=args.slide_id,
        gdc_file_id=args.gdc_file_id,
        patient_key=args.patient_key,
    )
    row = replacement.FailureRow(
        target.gdc_file_id, target.patient_id, reason.value, args.source, _clean_detail(args.detail)
    )
    try:
        replacement.append_external_failure(loc.qc_file(slide_qc.EXTERNAL_FAILURES_NAME), row)
    except ValueError as exc:
        raise PathConfigError(f"qc/{slide_qc.EXTERNAL_FAILURES_NAME} is unusable ({exc})") from None
    _emit(
        {
            "command": "add-failure",
            "synthetic": state.synthetic,
            "patient_key": patient_key(TASK_ID, target.patient_id),
            "slide_id": target.slide_id,
            "reason_code": reason.value,
            "source": args.source,
            "appended": True,
            "note": "run qc_slides.py run --only-new to merge it into qc_failures.csv, then build_selection.py draw --qc-failures",
            "paths": loc.summary(),
        }
    )
    return 0


# --------------------------------------------------------------------------- finalize
def _cmd_finalize(_args: argparse.Namespace, loc: Locations) -> int:
    state = _load_state(loc)
    records, review = _read_records(loc), _read_review(loc)
    result = slide_qc.finalize_qc(
        selected=state.rows,
        records=records,
        review=review,
        index=_read_index(loc),
        data_dir=loc.data_dir,
        reported_failures={row.gdc_file_id for row in _merged_failures(loc, records, review)},
    )
    _write(loc, slide_qc.FINAL_NAME, cohort_io.canonical_json_bytes(result))
    _emit({"command": "finalize", "synthetic": state.synthetic, **result, "paths": loc.summary()})
    return 0 if result["status"] == "complete" else 1


# --------------------------------------------------------------------------- parser and entry point
class _Parser(argparse.ArgumentParser):
    """An argparse parser whose usage errors are one JSON object on stderr and exit 2 (the shared table)."""

    def error(self, message: str) -> Any:
        print(json.dumps({"error": "UsageError", "message": message}), file=sys.stderr)
        raise SystemExit(2)


def _workers(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("must be an integer of at least 1") from None
    if value < 1:
        raise argparse.ArgumentTypeError("must be an integer of at least 1")
    return value


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data-dir", help="raw data directory (absolute); default $WSI_DATA_DIR or <repo>/data/raw")

    parser = _Parser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)

    run = sub.add_parser("run", parents=[common], help="QC the downloaded selected slides")
    run.add_argument("--only-new", action="store_true", help="keep the latest logged record of slides that have one")
    run.add_argument("--workers", type=_workers, default=1, help="QC threads (default 1)")
    run.add_argument("--contact-sheet", action="store_true", help="render the blinded contact sheet and review template")
    run.add_argument("--rehash", action="store_true", help="re-hash each slide instead of trusting the download sidecar")

    add = sub.add_parser(
        "add-failure", parents=[common], help="report a slide failure (Phase 7 feedback path); appends to external_failures.csv"
    )
    who = add.add_mutually_exclusive_group(required=True)
    who.add_argument("--slide-id", help="slide_id of a selected slide")
    who.add_argument("--gdc-file-id", help="GDC file UUID of a selected slide")
    who.add_argument("--patient-key", help="the pat_ key (R-27) that Phase 7 outputs carry")
    why = add.add_mutually_exclusive_group(required=True)
    why.add_argument("--reason", help="an X_QC_* reason code")
    why.add_argument("--prepare-code", help="a prepare_features failure code (engineering failures are refused)")
    add.add_argument("--source", choices=replacement.EXTERNAL_SOURCES, required=True, help="who reports the failure")
    add.add_argument("--detail", default="", help=f"short free text (control characters become spaces, {MAX_DETAIL} characters at most)")

    sub.add_parser("finalize", parents=[common], help="write qc/qc_final_v1.json; exit 1 unless complete")
    return parser


_COMMANDS = {"run": _cmd_run, "add-failure": _cmd_add_failure, "finalize": _cmd_finalize}


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return errors.cli_guard(lambda: _COMMANDS[args.command](args, _locations(args)))


if __name__ == "__main__":
    sys.exit(main())
