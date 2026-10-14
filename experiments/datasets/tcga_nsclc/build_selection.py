"""TCGA-NSCLC cohort builder CLI: freeze GDC metadata, build the frame, draw the cohort, verify it (Phase 6).

Four subcommands, each a thin call into ``wsi_ai.datasets`` (no algorithm code lives here):

``freeze``
    Fetch the GDC status, projects, files, cases, annotations and ``/manifest`` once and write the frozen
    snapshot below ``<data_dir>/tcga_nsclc/metadata`` (D-05, D-06).  The data release must be the expected one
    (``--expect-release``) unless a different one is accepted explicitly (``--accept-release``).
``frame``
    Rebuild the eligible-patient frame from the frozen metadata (never from the network), write
    ``manifest/frame_v1.csv`` and print the institution and annotation-category tables (D-13).
``draw``
    Draw the cohort from the frame and ``qc/headers_v1.jsonl`` and write every output (manifest CSVs, summary,
    label CSV, task YAML and the checksum files) in one pass; ``--dry-run`` prints the outcome of both
    magnification policies and of ``auto`` and writes nothing (D-19, D-30).
``verify``
    Re-render everything in memory from the frozen metadata, the headers and the configuration recorded in
    ``summary_v1.json`` and byte-compare it with the files on disk and with the checksum files; exit 3 with
    ``E_NOT_REPRODUCIBLE`` when anything differs (D-33).

Paths never come from the working directory (R-25, R-42): the data directory is ``--data-dir``, else
``$WSI_DATA_DIR``, else ``<repo>/data/raw``; the cohort root is always ``<data_dir>/tcga_nsclc`` (there is no
``--root``); the task YAML and ``SHA256SUMS.v1`` default to their canonical places in the repository.  Every
path flag and ``$WSI_DATA_DIR`` must be absolute.

Each command prints one JSON summary on stdout (counts and resolved absolute paths, never a TCGA barcode, GDC
UUID or slide file name, D-57).  A failure prints one ``{"error", "message"}`` object on stderr and exits with the
shared code of ``wsi_ai.datasets.errors`` (1 GDC unavailable, 2 usage / preflight, 3 integrity).
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from wsi_ai.datasets import cohort_io, errors, gdc, selection, tcga_nsclc
from wsi_ai.datasets.errors import SelectionError
from wsi_ai.datasets.tcga_nsclc import SelectionConfig
from wsi_ai.runtime import paths as runtime_paths
from wsi_ai.runtime.paths import PathConfigError

_EXPECTED_RELEASE = "46.0"
_METADATA_EXISTS = "metadata/ already holds files; pass --force to overwrite the frozen snapshot"


# --------------------------------------------------------------------------- locations (R-25, R-42)
@dataclass(frozen=True)
class Locations:
    """The resolved, absolute places a command reads and writes."""

    data_dir: Path
    config_out: Path
    sums_out: Path

    @property
    def root(self) -> Path:
        """The cohort root: always ``<data_dir>/tcga_nsclc`` (D-02)."""
        return self.data_dir / cohort_io.COHORT_DIR

    def summary(self) -> dict[str, str]:
        return runtime_paths.resolved_paths_summary(
            data_dir=self.data_dir, cohort_root=self.root, config_out=self.config_out, sums_out=self.sums_out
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
    """Resolve the three path flags lazily, so a bad ``$WSI_DATA_DIR`` only matters when it is used."""
    data_dir = _absolute("--data-dir", args.data_dir) if args.data_dir else runtime_paths.raw_data_dir()
    if args.config_out:
        config_out = _absolute("--config-out", args.config_out)
    else:
        config_out = runtime_paths.repo_root() / cohort_io.CANONICAL_CONFIG_REL
    if args.sums_out:
        sums_out = _absolute("--sums-out", args.sums_out)
    else:
        sums_out = runtime_paths.repo_root() / cohort_io.CANONICAL_SUMS_REL
    return Locations(Path(os.path.normpath(data_dir)), config_out, sums_out)


def _emit(summary: dict[str, Any]) -> None:
    print(json.dumps(summary, indent=2, sort_keys=True))


# --------------------------------------------------------------------------- freeze
def _cmd_freeze(args: argparse.Namespace, loc: Locations) -> int:
    root = loc.root
    meta_dir = root / cohort_io.METADATA_DIR
    if not args.force and meta_dir.is_dir() and any(meta_dir.iterdir()):
        raise FileExistsError(_METADATA_EXISTS)
    projects = tcga_nsclc.PROJECTS
    with gdc.GdcClient(args.gdc_url, timeout=args.timeout, retries=args.retries) as client:
        snapshot = gdc.fetch_metadata_snapshot(client, projects)
        api_url = client.base_url
    synthetic = snapshot.status.get("synthetic") is True
    cohort_io.check_write_targets(data_dir=loc.data_dir, config_out=None, sums_out=None, synthetic=synthetic)
    release = gdc.check_release(snapshot.status, expect=args.expect_release, accept=args.accept_release)
    filters = {
        "files": gdc.dx_files_filter(projects),
        "cases": gdc.cases_filter(projects),
        "annotations": gdc.annotations_filter(projects),
        "projects": gdc.projects_filter(projects),
    }
    fields = {
        "files": list(gdc.FILE_FIELDS),
        "cases": list(gdc.CASE_FIELDS),
        "annotations": list(gdc.ANNOTATION_FIELDS),
        "projects": list(gdc.PROJECT_FIELDS),
    }
    freeze = cohort_io.write_frozen_metadata(
        root,
        status=snapshot.status,
        projects=snapshot.projects,
        files=snapshot.files,
        cases=snapshot.cases,
        annotations=snapshot.annotations,
        manifest_tsv=gdc.manifest_tsv_bytes(snapshot.manifest_rows),
        gdc_api_url=api_url,
        filters=filters,
        fields=fields,
        retrieved_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        force=args.force,
    )
    _emit(
        {
            "command": "freeze",
            "data_release": release,
            "synthetic": synthetic,
            "retrieved_at": freeze["retrieved_at"],
            "counts": freeze["counts"],
            "paths": loc.summary(),
        }
    )
    return 0


# --------------------------------------------------------------------------- frame
def _frame_config(keep_metastasis_mimic: bool) -> SelectionConfig:
    return SelectionConfig(exclude_metastasis_mimic=not keep_metastasis_mimic)


def _cmd_frame(args: argparse.Namespace, loc: Locations) -> int:
    meta = cohort_io.load_frozen_metadata(loc.root)
    frame = selection.build_frame(meta, _frame_config(args.keep_metastasis_mimic))
    cohort_io.check_write_targets(data_dir=loc.data_dir, config_out=None, sums_out=None, synthetic=meta.synthetic)
    target = cohort_io.ensure_within(loc.root, loc.root / cohort_io.MANIFEST_DIR / cohort_io.FRAME_NAME)
    cohort_io.atomic_write_bytes(target, cohort_io.frame_csv_bytes(frame))
    _emit(
        {
            "command": "frame",
            "data_release": meta.data_release,
            "synthetic": meta.synthetic,
            "rows": len(frame.rows),
            "exclusions": len(frame.exclusions),
            "counts": frame.counts,
            "institutions": [dict(row) for row in frame.institutions],
            "annotation_categories": [dict(row) for row in frame.annotation_categories],
            "paths": loc.summary(),
        }
    )
    return 0


# --------------------------------------------------------------------------- draw
def _draw_config(args: argparse.Namespace) -> SelectionConfig:
    return SelectionConfig.for_cohort_size(
        args.cohort_size,
        mag_policy=args.mag_policy,
        exclude_metastasis_mimic=not args.keep_metastasis_mimic,
    )


def _render_context(
    loc: Locations, meta: selection.FrozenMetadata, headers: dict[str, dict[str, Any]]
) -> cohort_io.RenderContext:
    return cohort_io.RenderContext(
        data_dir=loc.data_dir,
        config_out=loc.config_out,
        sums_out=loc.sums_out,
        freeze=meta,
        headers_bytes=cohort_io.headers_v1_bytes(headers.values()),
    )


def _auto_outcome(
    frame: selection.Frame, headers: dict[str, dict[str, Any]], cfg: SelectionConfig
) -> dict[str, Any]:
    """What ``--mag-policy auto`` would do: the applied policy and its pair counts, or the error that stops the draw."""
    try:
        result = selection.draw_selection(frame, headers, dataclasses.replace(cfg, mag_policy="auto"))
    except SelectionError as exc:
        if exc.code == "E_HEADERS_MISSING":
            raise
        return {"error": exc.code}
    policy = result.magnification_policy
    return {
        "applied": policy["applied"],
        "balance_feasible": policy["balance_feasible"],
        "fallback_reason": policy["fallback_reason"],
        "pairs": result.counts["pairs"],
        "pairs_20x": policy["pairs_20x"],
    }


def _cmd_draw(args: argparse.Namespace, loc: Locations) -> int:
    cfg = _draw_config(args)
    meta = cohort_io.load_frozen_metadata(loc.root)
    frame = selection.build_frame(meta, cfg)
    headers = cohort_io.read_headers_v1(loc.root / cohort_io.QC_DIR / cohort_io.HEADERS_NAME)
    if args.dry_run:  # the read-only input of the D-19 magnification-policy checkpoint: nothing is written
        _emit(
            {
                "command": "draw",
                "dry_run": True,
                "data_release": meta.data_release,
                "synthetic": meta.synthetic,
                **selection.simulate_policies(frame, headers, cfg),
                "auto": _auto_outcome(frame, headers, cfg),
                "paths": loc.summary(),
            }
        )
        return 0
    result = selection.draw_selection(frame, headers, cfg)
    ctx = _render_context(loc, meta, headers)
    outputs = cohort_io.render_outputs(result, ctx)
    written = cohort_io.write_outputs(outputs)
    label_path = loc.root / cohort_io.LABELS_DIR / cohort_io.LABEL_NAME
    policy = result.magnification_policy
    _emit(
        {
            "command": "draw",
            "cohort_id": cohort_io.compute_cohort_id(outputs[label_path]),
            "data_release": meta.data_release,
            "synthetic": meta.synthetic,
            "counts": result.counts,
            "magnification_policy": {
                "requested": policy["requested"],
                "applied": policy["applied"],
                "balance_feasible": policy["balance_feasible"],
                "fallback_reason": policy["fallback_reason"],
                "pairs_20x": policy["pairs_20x"],
            },
            "warnings": list(result.warnings),
            "files_written": len(written),
            "paths": loc.summary(),
        }
    )
    return 0


# --------------------------------------------------------------------------- verify
def _recorded_config(root: Path) -> SelectionConfig:
    """The SelectionConfig recorded in ``summary_v1.json`` ``parameters.config`` (the only thing verify reads from it)."""
    path = root / cohort_io.MANIFEST_DIR / cohort_io.SUMMARY_NAME
    try:
        summary = json.loads(path.read_text(encoding="utf-8"))
        return SelectionConfig.from_dict(summary["parameters"]["config"])
    except (OSError, ValueError, KeyError, TypeError):
        raise SelectionError(
            "E_NOT_REPRODUCIBLE",
            f"{cohort_io.MANIFEST_DIR}/{cohort_io.SUMMARY_NAME} is missing or has no readable parameters.config",
        ) from None


def _cmd_verify(_args: argparse.Namespace, loc: Locations) -> int:
    cfg = _recorded_config(loc.root)
    meta = cohort_io.load_frozen_metadata(loc.root)
    frame = selection.build_frame(meta, cfg)
    headers = cohort_io.read_headers_v1(loc.root / cohort_io.QC_DIR / cohort_io.HEADERS_NAME)
    result = selection.draw_selection(frame, headers, cfg)
    outputs = cohort_io.render_outputs(result, _render_context(loc, meta, headers))
    differing = cohort_io.verify_outputs(outputs)
    if differing:
        raise SelectionError("E_NOT_REPRODUCIBLE", "; ".join(differing))
    label_path = loc.root / cohort_io.LABELS_DIR / cohort_io.LABEL_NAME
    _emit(
        {
            "command": "verify",
            "reproducible": True,
            "cohort_id": cohort_io.compute_cohort_id(outputs[label_path]),
            "files_checked": len(outputs),
            "paths": loc.summary(),
        }
    )
    return 0


# --------------------------------------------------------------------------- parser and entry point
def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data-dir", help="raw data directory (absolute); default $WSI_DATA_DIR or <repo>/data/raw")
    common.add_argument("--config-out", help="task YAML to write (absolute); default the canonical task config")
    common.add_argument("--sums-out", help="SHA256SUMS.v1 to write (absolute); default the canonical checksum file")

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    freeze = sub.add_parser("freeze", parents=[common], help="fetch and freeze the GDC metadata")
    freeze.add_argument("--expect-release", default=_EXPECTED_RELEASE)
    freeze.add_argument("--accept-release", default=None, help="accept this data release instead of the expected one")
    freeze.add_argument("--force", action="store_true", help="overwrite an existing frozen snapshot")
    freeze.add_argument("--gdc-url", default=None, help="GDC API base URL (default $WSI_GDC_API_URL, else the public GDC)")
    freeze.add_argument("--timeout", type=float, default=60.0)
    freeze.add_argument("--retries", type=int, default=3)

    frame = sub.add_parser("frame", parents=[common], help="build manifest/frame_v1.csv from the frozen metadata")
    frame.add_argument("--keep-metastasis-mimic", action="store_true")

    draw = sub.add_parser("draw", parents=[common], help="draw the cohort and write every output")
    draw.add_argument("--cohort-size", type=int, choices=(150, 100), default=150)
    draw.add_argument("--mag-policy", choices=("auto", "balance", "40x_only"), default="auto")
    draw.add_argument("--keep-metastasis-mimic", action="store_true")
    draw.add_argument("--dry-run", action="store_true", help="print the outcome of both policies and of auto; write nothing")

    sub.add_parser("verify", parents=[common], help="re-render in memory and byte-compare every output")
    return parser


_COMMANDS = {"freeze": _cmd_freeze, "frame": _cmd_frame, "draw": _cmd_draw, "verify": _cmd_verify}


def _dispatch(args: argparse.Namespace) -> int:
    try:
        return _COMMANDS[args.command](args, _locations(args))
    except FileExistsError as exc:
        print(json.dumps({"error": "FileExistsError", "message": str(exc)}), file=sys.stderr)
        return 2


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return errors.cli_guard(lambda: _dispatch(args))


if __name__ == "__main__":
    sys.exit(main())
