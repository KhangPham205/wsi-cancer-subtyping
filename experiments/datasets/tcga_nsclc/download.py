"""TCGA-NSCLC slide downloader CLI: fetch the selected slides, report progress, quarantine strays (Phase 6).

Three subcommands, each a thin call into ``wsi_ai.datasets.download`` (no algorithm code lives here):

``fetch``
    Download the slides of ``manifest/selection_v1.csv`` into ``<data_dir>/tcga_nsclc/slides/<gdc_file_id>/`` with the
    resumable, MD5-verified engine (D-35..D-39).  Interrupt it whenever you like: the next run resumes the ``.part``
    files, a finished slide is never fetched again, and a third run sends no ``/data`` request at all.  ``--limit N``
    takes the first N unverified slides, ``--only ID...`` restricts the run to those GDC file ids, ``--dry-run`` writes
    nothing and reports how many slides (and the ``slide_id`` of each) a run would fetch, ``--reverify`` re-hashes
    slides that look verified.  This is a command line tool only: it never runs inside FastAPI or at application start (D-40, DATA-04).
``status``
    Count verified / partial / missing / failed slides, the bytes done and left, the measured rates and the ETA
    (``eta_h``) and write them to ``<root>/_logs/download_status.json`` (D-40).
``prune``
    Move slide directories that are not in the current selection into ``<root>/quarantine/<gdc_file_id>/`` (a dry run
    unless ``--apply``).  Nothing is ever deleted: restoring a slide is a manual rename of its ``<file_name>.quarantined``
    back to ``<file_name>`` and a move of its directory back below ``slides/``.  Restart the backend afterwards so its
    slide registry drops the pruned slides.

Paths never come from the working directory (R-25, R-42): the data directory is ``--data-dir``, else ``$WSI_DATA_DIR``,
else ``<repo>/data/raw``; the cohort root is always ``<data_dir>/tcga_nsclc``.  Every path flag and ``$WSI_DATA_DIR``
must be absolute.

Each command prints one JSON object on stdout carrying counts and ``slide_id`` values only: never a GDC file UUID, a
slide file name or a TCGA barcode (D-39, D-57; 06-REVIEW WR-04).  ``fetch --dry-run`` lists ``planned_slide_ids``;
``prune`` reports ``planned`` / ``moved`` as counts (the per-directory record stays in the git-ignored
``quarantine.json``).  A failure prints one ``{"error", "message"}`` object on stderr and exits with the shared code of
``wsi_ai.datasets.errors``: 0 ok, 1 some downloads failed (rerun resumes), 2 usage / preflight / disk guard, 3 integrity
(metadata drift, unsafe path); never 4-8.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from wsi_ai import privacy
from wsi_ai.datasets import cohort_io, download, errors, gdc, tcga_nsclc
from wsi_ai.datasets.errors import SelectionError
from wsi_ai.runtime import paths as runtime_paths
from wsi_ai.runtime.paths import PathConfigError
from wsi_ai.slide_identity import compute_slide_id

#: Read timeout of D-37: GDC streams stall for minutes on a busy day, so a socket read waits up to two minutes.
_READ_TIMEOUT_S = 120.0
LOGS_DIR = "_logs"
LOG_NAME = "download.jsonl"
FAILURES_NAME = "download_failures.csv"
STATUS_NAME = "download_status.json"
SLIDES_DIR = "slides"
QUARANTINE_DIR = "quarantine"
#: Outcome error codes that are integrity failures (exit 3) rather than transient ones (exit 1).
_INTEGRITY_CODES = ("E_METADATA_DRIFT", "E_UNSAFE_PATH")
_SELECTION_REQUIRED = ("patient_id", "gdc_file_id", "file_name", "md5sum", "file_size")
_RESTART_NOTE = "restart the backend so the registry drops pruned slides"


# --------------------------------------------------------------------------- locations (R-25, R-42)
@dataclass(frozen=True)
class Locations:
    """The resolved, absolute places a command reads and writes."""

    data_dir: Path
    selection: Path | None  # None: the default <root>/manifest/selection_v1.csv

    @property
    def root(self) -> Path:
        """The cohort root: always ``<data_dir>/tcga_nsclc`` (D-02)."""
        return self.data_dir / cohort_io.COHORT_DIR

    @property
    def slides_root(self) -> Path:
        return self.root / SLIDES_DIR

    @property
    def quarantine_root(self) -> Path:
        return self.root / QUARANTINE_DIR

    @property
    def log_path(self) -> Path:
        return self.root / LOGS_DIR / LOG_NAME

    @property
    def failures_csv(self) -> Path:
        return self.root / LOGS_DIR / FAILURES_NAME

    @property
    def status_path(self) -> Path:
        return self.root / LOGS_DIR / STATUS_NAME

    @property
    def selection_path(self) -> Path:
        return self.selection or self.root / cohort_io.MANIFEST_DIR / cohort_io.SELECTION_NAME

    def summary(self) -> dict[str, str]:
        return runtime_paths.resolved_paths_summary(
            data_dir=self.data_dir, cohort_root=self.root, slides_root=self.slides_root, selection=self.selection_path
        )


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
    selection = _absolute("--selection", args.selection) if args.selection else None
    return Locations(Path(os.path.normpath(data_dir)), selection)


def _emit(summary: dict[str, Any]) -> None:
    print(json.dumps(summary, indent=2, sort_keys=True))


# --------------------------------------------------------------------------- frozen state
def _read_json(path: Path, what: str) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise PathConfigError(f"{what} is missing or unreadable; run build_selection.py first") from None
    if not isinstance(data, dict):
        raise PathConfigError(f"{what} is not a JSON object")
    return data


@dataclass(frozen=True)
class State:
    """What every command needs: the data release, the synthetic flag and the selection as download tasks."""

    release: str
    synthetic: bool
    tasks: list[download.DownloadTask]


def _read_selection(path: Path) -> list[dict[str, str]]:
    try:
        with open(path, newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            columns = reader.fieldnames or []
            rows = list(reader)
    except OSError:
        raise PathConfigError("the selection file does not exist; run build_selection.py draw first") from None
    if any(column not in columns for column in _SELECTION_REQUIRED):
        raise SelectionError("E_METADATA_INCONSISTENT", "the selection file lacks required columns")
    return rows


def _load_state(loc: Locations) -> State:
    """Read the freeze record and summary, apply the synthetic / canonical-layout guard, then read the selection."""
    freeze = _read_json(loc.root / cohort_io.METADATA_DIR / cohort_io.FREEZE_NAME, "metadata/freeze_v1.json")
    summary = _read_json(loc.root / cohort_io.MANIFEST_DIR / cohort_io.SUMMARY_NAME, "manifest/summary_v1.json")
    release = freeze.get("data_release")
    if not isinstance(release, str) or not release:
        raise SelectionError("E_METADATA_INCONSISTENT", "metadata/freeze_v1.json has no data_release")
    synthetic = summary.get("synthetic") is True
    cohort_io.check_write_targets(data_dir=loc.data_dir, config_out=None, sums_out=None, synthetic=synthetic)
    tasks = download.tasks_from_selection(_read_selection(loc.selection_path))
    return State(release, synthetic, tasks)


# --------------------------------------------------------------------------- fetch
class _NullLog(download.DownloadLog):
    """A log that keeps nothing: ``--dry-run`` writes nothing at all."""

    def write(self, event: str, gdc_file_id: str | None, **_fields: Any) -> None:
        if event not in download.EVENTS:
            raise ValueError(f"unknown download event: {event!r}")


def _checked_only(values: Sequence[str] | None) -> list[str] | None:
    """The ``--only`` ids, each a lowercase GDC UUID (``E_UNSAFE_NAME``, exit 2) before anything else happens."""
    if values is None:
        return None
    for value in values:
        if not value.isascii() or value != value.lower() or privacy.GDC_UUID.fullmatch(value) is None:
            raise SelectionError("E_UNSAFE_NAME", "--only takes lowercase GDC file ids")
    return list(values)


def _cmd_fetch(args: argparse.Namespace, loc: Locations) -> int:
    only = _checked_only(args.only)
    state = _load_state(loc)
    tasks = state.tasks
    if only is not None:
        wanted = set(only)
        if not wanted <= {task.gdc_file_id for task in tasks}:
            raise PathConfigError("--only names a file that is not in the selection")
        tasks = [task for task in tasks if task.gdc_file_id in wanted]

    log: download.DownloadLog = _NullLog(loc.log_path) if args.dry_run else download.DownloadLog(loc.log_path)
    with gdc.GdcClient(args.gdc_url, timeout=_READ_TIMEOUT_S) as client:
        log.write("run_start", None, detail=f"concurrency={args.concurrency} limit={args.limit}")
        outcomes = download.run_downloads(
            client,
            tasks,
            loc.slides_root,
            log=log,
            release=state.release,
            failures_csv=loc.failures_csv,
            concurrency=args.concurrency,
            limit=args.limit,
            dry_run=args.dry_run,
            reverify=args.reverify,
            free_margin=args.free_margin,
            max_retries=args.max_retries,
        )

    failed = [outcome for outcome in outcomes if outcome.status == "failed"]
    codes = Counter(outcome.error_code or outcome.reason_code or "E_NETWORK" for outcome in failed)
    summary: dict[str, Any] = {
        "command": "fetch",
        "dry_run": args.dry_run,
        "data_release": state.release,
        "synthetic": state.synthetic,
        "selected": len(tasks),
        "counts": dict(sorted(Counter(outcome.status for outcome in outcomes).items())),
        "failed": dict(sorted(codes.items())),
        "bytes_downloaded": sum(outcome.bytes for outcome in outcomes if outcome.status != "dry_run"),
        "paths": loc.summary(),
    }
    if args.dry_run:
        planned = [outcome for outcome in outcomes if outcome.status == "dry_run" and outcome.bytes > 0]
        summary["planned"] = len(planned)
        names = {task.gdc_file_id: task.file_name for task in tasks}
        summary["planned_slide_ids"] = sorted(
            compute_slide_id(tcga_nsclc.slide_ref_for(outcome.gdc_file_id, names[outcome.gdc_file_id]))
            for outcome in planned
        )
        summary["planned_bytes"] = sum(outcome.bytes for outcome in planned)
    _emit(summary)

    if not failed:
        return 0
    integrity = [code for code in codes if code in _INTEGRITY_CODES]
    code = integrity[0] if integrity else codes.most_common(1)[0][0]
    message = f"{len(failed)} of {len(outcomes)} downloads failed; see {LOGS_DIR}/{FAILURES_NAME} and rerun to resume"
    print(json.dumps({"error": code, "message": message}), file=sys.stderr)
    return 3 if integrity else 1


# --------------------------------------------------------------------------- status
def _cmd_status(_args: argparse.Namespace, loc: Locations) -> int:
    state = _load_state(loc)
    status = download.download_status(
        loc.slides_root, state.tasks, log_path=loc.log_path, failures_csv=loc.failures_csv
    )
    text = json.dumps(status, indent=2, sort_keys=True)
    target = cohort_io.ensure_within(loc.root, loc.status_path)
    cohort_io.atomic_write_bytes(target, (text + "\n").encode("utf-8"))
    print(text)
    return 0


# --------------------------------------------------------------------------- prune
def _cmd_prune(args: argparse.Namespace, loc: Locations) -> int:
    state = _load_state(loc)
    plan = download.plan_prune(
        loc.slides_root, loc.quarantine_root, {task.gdc_file_id for task in state.tasks}
    )
    planned = len(plan.moves)
    summary: dict[str, Any] = {
        "command": "prune",
        "dry_run": not args.apply,
        "planned": planned,
        "moved": 0,
        "skipped": dict(sorted(Counter(skip.reason for skip in plan.skipped).items())),
        "paths": {**loc.summary(), "quarantine_root": str(loc.quarantine_root.resolve())},
    }
    if not args.apply:
        summary["note"] = f"dry run: nothing was moved; pass --apply to quarantine {planned} slide directories"
    elif not planned:
        summary["note"] = "nothing to prune"
    else:
        sha256 = cohort_io.sha256_file(loc.selection_path)
        summary["moved"] = len(download.apply_prune(plan, source_selection_sha256=sha256))
        summary["note"] = _RESTART_NOTE
    _emit(summary)
    return 0


# --------------------------------------------------------------------------- parser and entry point
class _Parser(argparse.ArgumentParser):
    """An argparse parser whose usage errors are one JSON object on stderr and exit 2 (the shared table)."""

    def error(self, message: str) -> Any:
        print(json.dumps({"error": "UsageError", "message": message}), file=sys.stderr)
        raise SystemExit(2)


def _concurrency(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("must be an integer from 1 to 4") from None
    if not 1 <= value <= download.MAX_CONCURRENCY:
        raise argparse.ArgumentTypeError(f"must be an integer from 1 to {download.MAX_CONCURRENCY}")
    return value


def _non_negative_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a non-negative integer") from None
    if value < 0:
        raise argparse.ArgumentTypeError("must be a non-negative integer")
    return value


def _margin(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a non-negative number") from None
    if not math.isfinite(value) or value < 0:
        raise argparse.ArgumentTypeError("must be a non-negative number")
    return value


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data-dir", help="raw data directory (absolute); default $WSI_DATA_DIR or <repo>/data/raw")
    common.add_argument(
        "--selection", help="selection CSV (absolute); default <data-dir>/tcga_nsclc/manifest/selection_v1.csv"
    )

    parser = _Parser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    fetch = sub.add_parser("fetch", parents=[common], help="download (and resume) the selected slides")
    fetch.add_argument("--concurrency", type=_concurrency, default=2, help="parallel streams, 1-4 (default 2)")
    fetch.add_argument("--limit", type=_non_negative_int, default=None, help="take at most N unverified slides")
    fetch.add_argument("--only", nargs="+", metavar="ID", default=None, help="only these GDC file ids")
    fetch.add_argument("--dry-run", action="store_true", help="report what would be fetched (counts and slide_ids); write nothing")
    fetch.add_argument("--reverify", action="store_true", help="re-hash slides that look verified")
    fetch.add_argument("--max-retries", type=_non_negative_int, default=5, help="transient failures per file (default 5)")
    fetch.add_argument("--free-margin", type=_margin, default=0.10, help="free-space margin over the bytes needed (0.10)")
    fetch.add_argument("--gdc-url", default=None, help="GDC API base URL (default $WSI_GDC_API_URL, else the public GDC)")

    sub.add_parser("status", parents=[common], help="write and print _logs/download_status.json")

    prune = sub.add_parser(
        "prune", parents=[common], help="quarantine slide directories outside the selection (never deletes)"
    )
    prune.add_argument("--apply", action="store_true", help="really move them (default: a dry run)")
    return parser


_COMMANDS = {"fetch": _cmd_fetch, "status": _cmd_status, "prune": _cmd_prune}


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return errors.cli_guard(lambda: _COMMANDS[args.command](args, _locations(args)))


if __name__ == "__main__":
    sys.exit(main())
