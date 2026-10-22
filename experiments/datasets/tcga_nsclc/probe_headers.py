"""TCGA-NSCLC remote header probe CLI: measure every frame slide's scan facts without downloading pixels (Phase 6).

Two subcommands, each a thin call into ``wsi_ai.datasets.header_probe`` (no algorithm code lives here):

``run``
    Probe the slides of ``manifest/frame_v1.csv`` with HTTP Range reads (at most 4 requests and 64 KiB per file,
    transient failures retried per request) and append one record per slide to the working log
    ``<cohort root>/qc/headers.jsonl``.  Resumable: slides already probed ``ok`` are skipped; slides that ended in
    an error are probed again only with ``--retry-errors`` (D-17, D-18).
``finalize``
    Reduce the working log to the canonical ``qc/headers_v1.jsonl`` (last record per slide, sorted, no
    timestamps) and ``qc/header_summary_v1.json`` (frame mag_class, scanner and compression by class and error
    counts).  It refuses with ``E_HEADERS_MISSING`` while a frame row has no record, so every consumer (``draw``,
    ``verify``) reads complete headers only (D-18, D-22).

Paths never come from the working directory (R-25, R-42): the data directory is ``--data-dir``, else
``$WSI_DATA_DIR``, else ``<repo>/data/raw``; the cohort root is always ``<data_dir>/tcga_nsclc``.  Every path flag
and ``$WSI_DATA_DIR`` must be absolute.  Synthetic metadata is refused in the canonical data directory (D-08).

Each command prints one JSON summary on stdout (counts, error codes and resolved absolute paths, never a TCGA
barcode, GDC UUID or slide file name, D-57).  Exit codes follow the shared table of ``wsi_ai.datasets.errors``:
``0`` ok, ``1`` the run left error records or the GDC was unavailable, ``2`` usage, preflight or
``E_HEADERS_MISSING``; never 4-8 (D-54).  A failure prints one ``{"error", "message"}`` object on stderr.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from wsi_ai.datasets import cohort_io, errors, gdc, header_probe
from wsi_ai.datasets.tcga_nsclc import SelectionConfig
from wsi_ai.runtime import paths as runtime_paths
from wsi_ai.runtime.paths import PathConfigError


class UsageError(Exception):
    """A bad flag value; reported as one JSON object on stderr with exit code 2."""


# --------------------------------------------------------------------------- locations (R-25, R-42)
@dataclass(frozen=True)
class Locations:
    """The resolved, absolute places a command reads and writes."""

    data_dir: Path
    frame: Path | None

    @property
    def root(self) -> Path:
        """The cohort root: always ``<data_dir>/tcga_nsclc`` (D-02)."""
        return self.data_dir / cohort_io.COHORT_DIR

    @property
    def frame_path(self) -> Path:
        return self.frame or self.root / cohort_io.MANIFEST_DIR / cohort_io.FRAME_NAME

    @property
    def log_path(self) -> Path:
        return self.root / cohort_io.QC_DIR / header_probe.WORKING_LOG_NAME

    @property
    def headers_path(self) -> Path:
        return self.root / cohort_io.QC_DIR / cohort_io.HEADERS_NAME

    @property
    def summary_path(self) -> Path:
        return self.root / cohort_io.QC_DIR / header_probe.HEADER_SUMMARY_NAME

    def summary(self) -> dict[str, str]:
        return runtime_paths.resolved_paths_summary(
            data_dir=self.data_dir,
            cohort_root=self.root,
            frame=self.frame_path,
            working_log=self.log_path,
            headers=self.headers_path,
            header_summary=self.summary_path,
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
    frame = _absolute("--frame", args.frame) if getattr(args, "frame", None) else None
    return Locations(Path(os.path.normpath(data_dir)), frame)


def _emit(summary: dict[str, Any]) -> None:
    print(json.dumps(summary, indent=2, sort_keys=True))


def _frame_rows(loc: Locations) -> list[dict[str, str]]:
    """The frame rows, after the synthetic-data guard (D-08): synthetic metadata never lands in the real data dir."""
    meta = cohort_io.load_frozen_metadata(loc.root)
    cohort_io.check_write_targets(data_dir=loc.data_dir, config_out=None, sums_out=None, synthetic=meta.synthetic)
    if not loc.frame_path.is_file():
        raise PathConfigError("the frame file does not exist; run build_selection.py frame first")
    return header_probe.read_frame_rows(loc.frame_path)


# --------------------------------------------------------------------------- run
def _cmd_run(args: argparse.Namespace, loc: Locations) -> int:
    if not 1 <= args.concurrency <= header_probe.MAX_CONCURRENCY:
        raise UsageError(f"--concurrency must be between 1 and {header_probe.MAX_CONCURRENCY}")
    if args.limit is not None and args.limit < 0:
        raise UsageError("--limit must be >= 0")
    if args.retries < 0:
        raise UsageError("--retries must be >= 0")
    rows = _frame_rows(loc)
    cohort_io.ensure_within(loc.root, loc.log_path)
    cfg = SelectionConfig()
    with gdc.GdcClient(args.gdc_url) as client:
        counts = header_probe.run_probe(
            client,
            [row["gdc_file_id"] for row in rows],
            loc.log_path,
            concurrency=args.concurrency,
            limit=args.limit,
            retry_errors=args.retry_errors,
            retries=args.retries,
            mpp_40x=cfg.mpp_40x,
            mpp_20x=cfg.mpp_20x,
        )
    _emit({"command": "run", "frame_rows": len(rows), **counts, "paths": loc.summary()})
    return 1 if counts["errors_remaining"] else 0


# --------------------------------------------------------------------------- finalize
def _cmd_finalize(_args: argparse.Namespace, loc: Locations) -> int:
    rows = _frame_rows(loc)
    cohort_io.ensure_within(loc.root, loc.headers_path)
    cohort_io.ensure_within(loc.root, loc.summary_path)
    data, summary = header_probe.finalize_headers(loc.log_path, rows)
    cohort_io.atomic_write_bytes(loc.headers_path, data)
    cohort_io.atomic_write_bytes(loc.summary_path, cohort_io.canonical_json_bytes(summary))
    _emit(
        {
            "command": "finalize",
            "frame_rows": summary["frame_rows"],
            "status_counts": summary["status_counts"],
            "error_counts": summary["error_counts"],
            "paths": loc.summary(),
        }
    )
    return 0


# --------------------------------------------------------------------------- parser and entry point
def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data-dir", help="raw data directory (absolute); default $WSI_DATA_DIR or <repo>/data/raw")
    common.add_argument(
        "--frame", help="frame CSV (absolute); default <data dir>/tcga_nsclc/manifest/frame_v1.csv"
    )

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", parents=[common], help="probe frame slides and append to qc/headers.jsonl")
    run.add_argument("--concurrency", type=int, default=header_probe.MAX_CONCURRENCY, help="parallel probes, 1-4")
    run.add_argument("--limit", type=int, default=None, help="probe at most N slides in this run")
    run.add_argument("--retry-errors", action="store_true", help="probe slides whose last record is an error again")
    run.add_argument("--gdc-url", default=None, help="GDC API base URL (default $WSI_GDC_API_URL, else the public GDC)")
    run.add_argument("--retries", type=int, default=3, help="retries per Range request on transient failures")

    sub.add_parser("finalize", parents=[common], help="write qc/headers_v1.jsonl and qc/header_summary_v1.json")
    return parser


_COMMANDS = {"run": _cmd_run, "finalize": _cmd_finalize}


def _dispatch(args: argparse.Namespace) -> int:
    try:
        return _COMMANDS[args.command](args, _locations(args))
    except UsageError as exc:
        print(json.dumps({"error": "UsageError", "message": str(exc)}), file=sys.stderr)
        return 2


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return errors.cli_guard(lambda: _dispatch(args))


if __name__ == "__main__":
    sys.exit(main())
