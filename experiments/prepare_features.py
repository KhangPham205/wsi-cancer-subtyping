"""Batch-prepare Phase 2 patch manifests and Phase 3 feature caches for a labeled dataset (Phase 7, D-05..D-10).

For every selected slide of the validated dataset manifest:

 1. per-slide pre-checks (file present, registry ``slide_id`` matches, MPP in tolerance);
 2. Phase 2 (shared ``wsi_ai.imaging`` code): tissue mask on a bounded
    thumbnail -> deterministic tissue-filtered patch grid -> persisted
    manifest (reused if an identical one already exists);
 3. Phase 3: stream patches through the frozen encoder into the persistent
    feature cache (a compatible existing cache is reused, never recomputed).

The encoder is loaded once. A slide that fails is reported with its D-07 failure code and the run
continues with the next slide; a failing slide is never silently replaced and never skipped.

Paths come from ``wsi_ai.runtime.paths`` (``WSI_*`` or the repository root), never from the working
directory: ``--data-dir``, ``--processed-dir`` and ``--weights-dir`` default to ``raw_data_dir()``,
``processed_dir()`` and ``encoder_weights_dir()``, and a relative value resolves against the repository
root. The written report holds repo-relative paths only; the absolute resolved paths are printed in the
final stdout JSON line. Nothing printed or written carries a slide file name, a slide path or a barcode.

Example (any directory)::

    python experiments/prepare_features.py --task-config experiments/configs/my_task.yaml \\
        --target-mpp 0.5 --output-size 256 --report experiments/runs/my_prepare/prepare_report.json

Phase 8 (the cohort run, ENC-05): ``--encoder-id`` is repeatable (every encoder loads once inside the single GPU
session and each slide is read once for all of them); ``--extractions-in`` pins the Phase 7 grid read-only (nothing is ever
written to a manifest directory); ``--split-file`` records the frozen split; ``--verify-only`` (which requires ``--split-file``) is a separate, torch-free
command that takes no GPU lease and proves N/N feature coverage into ``--features-out``.

Exit codes (shared D-05 / D-50 table): 0 ok (``--verify-only``: N/N), 1 at least one slide failed, 2 usage / config / missing
precondition, 3 integrity (sidecar, schema, drift, privacy finding in a Phase 8 output), 4 leak (Phase 7 paths only),
5 ``gpu_busy``, 6 missing or misaligned features (``--verify-only`` with ``n_ok < n_slides``).
"""

from __future__ import annotations

import argparse
import csv
import functools
import gc
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from typing import Any

from wsi_ai import privacy
from wsi_ai.datasets import cohort_batch
from wsi_ai.datasets.cohort_io import COHORT_DIR
from wsi_ai.datasets.tcga_nsclc import PATCH_DEFINITION
from wsi_ai.evaluation.cv_analysis import scan_run_dir
from wsi_ai.evaluation.run_manifest import RunManifestError, write_run_manifest
from wsi_ai.features.encoder_specs import (
    DEFAULT_ENCODER_ID,
    UnknownEncoderError,
    encoder_availability,
    get_encoder_spec,
)
from wsi_ai.imaging.patch_extraction import (
    ExtractionResolutionMode,
    PatchExtractionConfig,
    resolve_level0_footprint,
)
from wsi_ai.imaging.patch_manifest import (
    PatchManifestError,
    compute_extraction_id,
    load_patch_manifest,
    write_patch_manifest,
)
from wsi_ai.imaging.patch_sampling import PatchGridConfig, generate_patch_grid
from wsi_ai.imaging.tissue_detection import (
    TissueDetectionConfig,
    compute_mask_id,
    detect_tissue,
    read_thumbnail,
)
from wsi_ai.privacy import PrivacyLeakError
from wsi_ai.runtime import paths as runtime_paths
from wsi_ai.runtime.device import DeviceUnavailableError, resolve_device
from wsi_ai.runtime.gpu_lease import GpuBusyError, GpuLeaseConfigError, read_holder
from wsi_ai.runtime.gpu_session import (
    GPU_BUSY_EXIT_CODE,
    add_gpu_lease_arguments,
    gpu_session,
    validate_lease_mode,
)
from wsi_ai.runtime.memory import ProcessTreeMemorySampler
from wsi_ai.runtime.paths import (
    RUN_ID_PATTERN,
    PathConfigError,
    PathLeakError,
    encoder_weights_dir,
    experiments_runs_dir,
    gpu_lock_path,
    jobs_dir,
    raw_data_dir,
    relative_to_repo,
    repo_root,
    resolved_paths_summary,
    splits_dir,
)
from wsi_ai.slide_identity import compute_slide_id, slide_file_version
from wsi_ai.tasks.labels import LabelValidationError, load_labeled_dataset
from wsi_ai.tasks.splits import CVSplitError, load_cv_split
from wsi_ai.tasks.task_config import TaskConfigError, load_task_config

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_CONFIG = 2
EXIT_INTEGRITY = 3
EXIT_LEAK = 4  # Phase 7 leak paths only; no Phase 8 addition exits 4 (session decision 1, D-50)
EXIT_GPU_BUSY = GPU_BUSY_EXIT_CODE
EXIT_MISSING_FEATURES = 6

#: Schema of the ``--verify-only`` report (git-ignored, registry profile).
VERIFY_REPORT_SCHEMA = "cohort-verify-report/1.0"

#: ``split`` values of a development row; ``partition`` of a report row is ``dev`` / ``test`` / ``None``.
DEV_SPLITS = ("train", "val")


class CliError(Exception):
    """A tabled failure: one JSON object on stderr and ``code`` as the exit status.

    ``reason`` and ``extra`` (counts only, never a path or an exception text) join the stderr JSON when present.
    """

    def __init__(self, code: int, error: str, message: str, *, reason: str | None = None, **extra: Any) -> None:
        super().__init__(message)
        self.code = code
        self.error = error
        self.reason = reason
        self.extra = extra


# --------------------------------------------------------------------------- torch-free import seam (D-39)
# ``wsi_ai.features.encoder`` / ``wsi_ai.features.extractor`` import torch at module level. These wrappers keep the
# historic module-level names (existing tests monkeypatch ``prepare_features.load_encoder``) but import on first call,
# so ``--verify-only`` (and ``--preflight``) never load torch.
def EncoderConfig(*args: Any, **kwargs: Any) -> Any:
    from wsi_ai.features.encoder import EncoderConfig as _EncoderConfig

    return _EncoderConfig(*args, **kwargs)


def load_encoder(*args: Any, **kwargs: Any) -> Any:
    from wsi_ai.features.encoder import load_encoder as _load_encoder

    return _load_encoder(*args, **kwargs)


def FeatureExtractionConfig(*args: Any, **kwargs: Any) -> Any:
    from wsi_ai.features.extractor import (
        FeatureExtractionConfig as _FeatureExtractionConfig,
    )

    return _FeatureExtractionConfig(*args, **kwargs)


def extract_features(*args: Any, **kwargs: Any) -> Any:
    from wsi_ai.features.extractor import extract_features as _extract_features

    return _extract_features(*args, **kwargs)


def extract_features_multi(*args: Any, **kwargs: Any) -> Any:
    from wsi_ai.features.extractor import (
        extract_features_multi as _extract_features_multi,
    )

    return _extract_features_multi(*args, **kwargs)


# --------------------------------------------------------------------------- Phase 2 manifest
def resolve_extraction(
    slide_path: Path,
    slide_id: str,
    patch_cfg: PatchExtractionConfig,
    tissue_cfg: TissueDetectionConfig,
    *,
    precheck: Callable[[float | None, float | None], None] | None = None,
    slide_info: dict[str, Any] | None = None,
) -> SimpleNamespace:
    """The extraction a slide gets under ``patch_cfg``, read-only: header-only OpenSlide open, metadata-only mask id.

    This is the one implementation of the extraction-id computation: ``prepare_manifest`` calls it first and the
    ``--extractions-in`` mode compares its ``extraction_id`` with the pinned registry row, so the two cannot drift.
    ``slide_info`` (optional) receives ``mpp_x`` / ``mpp_y``; ``precheck`` (optional) is called with them right after
    the properties are read.  Nothing is created or written.
    """
    import openslide

    version = slide_file_version(slide_path)
    osr = openslide.OpenSlide(str(slide_path))
    try:
        width, height = osr.dimensions
        downsamples = [float(d) for d in osr.level_downsamples]
        mpp_x = _float(osr.properties.get(openslide.PROPERTY_NAME_MPP_X))
        mpp_y = _float(osr.properties.get(openslide.PROPERTY_NAME_MPP_Y))
        if slide_info is not None:
            slide_info.update(mpp_x=mpp_x, mpp_y=mpp_y)
        if precheck is not None:
            precheck(mpp_x, mpp_y)
    finally:
        osr.close()
    mask_id = compute_mask_id(slide_id, version, tissue_cfg.cache_key())
    # Same geometry resolution as the backend: the ID gains the tolerance only
    # when it changed the footprint, so both paths name the same extraction (D-13).
    resolution = resolve_level0_footprint(patch_cfg, mpp_x, mpp_y, downsamples)
    extraction_id = compute_extraction_id(
        slide_id, patch_cfg, None, mask_id,
        mpp_tolerance_applied=resolution.mpp_tolerance_applied,
    )
    return SimpleNamespace(
        extraction_id=extraction_id, slide_version=version, mpp_x=mpp_x, mpp_y=mpp_y, width=width, height=height,
        downsamples=downsamples, mask_id=mask_id, resolution=resolution,
    )


def prepare_manifest(
    slide_path: Path,
    slide_id: str,
    processed_dir: Path,
    patch_cfg: PatchExtractionConfig,
    tissue_cfg: TissueDetectionConfig,
    *,
    precheck: Callable[[float | None, float | None], None] | None = None,
    slide_info: dict[str, Any] | None = None,
):
    """Create (or reuse) the Phase 2 manifest for one slide.

    ``slide_info`` (optional) receives ``mpp_x`` / ``mpp_y`` from the slide properties; ``precheck`` (optional)
    is called with them right after the properties are read, before the thumbnail and the grid are built.
    """
    import openslide

    res = resolve_extraction(slide_path, slide_id, patch_cfg, tissue_cfg, precheck=precheck, slide_info=slide_info)
    out_dir = processed_dir / slide_id / res.extraction_id
    try:
        existing = load_patch_manifest(out_dir)
        if existing.slide_version == res.slide_version:
            return existing, True
    except PatchManifestError:
        pass
    osr = openslide.OpenSlide(str(slide_path))
    try:
        thumb = read_thumbnail(osr, tissue_cfg.thumbnail_max_dimension)
    finally:
        osr.close()
    mask = detect_tissue(thumb, res.width, res.height, tissue_cfg)
    grid = generate_patch_grid(PatchGridConfig(extraction=patch_cfg), res.width, res.height, res.downsamples,
                               slide_mpp_x=res.mpp_x, slide_mpp_y=res.mpp_y, tissue_mask=mask)
    write_patch_manifest(out_dir, slide_id=slide_id, slide_version=res.slide_version, slide_width=res.width,
                         slide_height=res.height, extraction_id=res.extraction_id, tissue_mask_id=res.mask_id,
                         config=patch_cfg, result=grid)
    return load_patch_manifest(out_dir), False


# --------------------------------------------------------------------------- arguments
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--task-config", required=True, type=Path)
    ap.add_argument("--data-dir", type=Path, default=None, help="default: raw_data_dir()")
    ap.add_argument("--processed-dir", type=Path, default=None, help="default: processed_dir()")
    ap.add_argument("--weights-dir", type=Path, default=None, help="default: encoder_weights_dir()")
    ap.add_argument("--encoder-id", dest="encoder_ids", action="append", default=None, metavar="ENCODER_ID",
                    help=f"repeatable; every encoder loads once and each slide is read once for all of them "
                         f"(default: {DEFAULT_ENCODER_ID}); the first one is part 0")
    # required unless --verify-only; _validate_flags enforces it (the grid is pinned by --extractions-in there)
    res = ap.add_mutually_exclusive_group(required=False)
    res.add_argument("--target-mpp", type=float, help="physical patch resolution (requires slide MPP)")
    res.add_argument("--native-level", type=int, help="native pyramid level (no MPP required)")
    ap.add_argument("--mpp-tolerance", type=float, default=0.05,
                    help="allowed downsample shortfall in target-mpp mode (default 0.05)")
    ap.add_argument("--output-size", type=int, default=256)
    ap.add_argument("--min-tissue-fraction", type=float, default=0.1)
    ap.add_argument("--max-patches", type=int, default=100_000)
    ap.add_argument("--min-patches", type=int, default=1,
                    help="a slide with fewer patches fails too_few_patches (default 1: only an empty slide fails)")
    ap.add_argument("--partition", choices=("all", "dev", "test"), default="all",
                    help="dev = split in {train, val}; test = split == test")
    ap.add_argument("--slide-ids", type=Path, default=None, help="file with one slide_id per line")
    ap.add_argument("--limit", type=int, default=None, help="process at most N of the selected slides")
    ap.add_argument("--qc-csv", type=Path, default=None,
                    help="slides_qc.csv (default for a real cohort: <raw data dir>/tcga_nsclc/qc/slides_qc.csv)")
    ap.add_argument("--pilot", type=int, default=None, metavar="N",
                    help="process the deterministic class-balanced dev pilot of N slides (implies --partition dev)")
    ap.add_argument("--benchmark-out", type=Path, default=None,
                    help="write the bench-tcga-prepare/1.0 JSON of a --pilot (or rewrite it with --worker-trial-of)")
    ap.add_argument("--worker-trial-of", type=Path, default=None, metavar="PILOT_REPORT",
                    help="re-extract the two slowest ok pilot slides with --num-workers into an explicit "
                         "--processed-dir and rewrite --benchmark-out with the trial block")
    ap.add_argument("--extractions-out", type=Path, default=None,
                    help="write cohort_extractions_v1.json (+.sha256) when every slide is ok "
                         "(needs --report and --partition all)")
    ap.add_argument("--extractions-in", type=Path, default=None,
                    help="Phase 7 cohort_extractions_v1.json: extract on its pinned grid, read-only (never writes a manifest)")
    ap.add_argument("--split-file", type=Path, default=None,
                    help="Phase 7 frozen cv_split_v1.json: verified and its sha256 recorded (read through load_cv_split)")
    ap.add_argument("--verify-only", action="store_true",
                    help="torch-free N/N coverage check of --extractions-in against the caches; takes no GPU lease; "
                         "needs --features-out; exit 6 unless every slide has every encoder")
    ap.add_argument("--features-out", type=Path, default=None,
                    help="with --verify-only: write cohort_features_v1.json (+.sha256) here, even when coverage is incomplete")
    ap.add_argument("--min-free-gb", type=float, default=20.0,
                    help="refuse to start when less disk than this is free under the processed dir (default 20)")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--precision", default="auto")
    ap.add_argument("--batch-size", type=int, default=32)
    ap.add_argument("--num-workers", type=int, default=2)
    ap.add_argument("--allow-cpu", action="store_true",
                    help="accept --device auto resolving to the CPU (otherwise exit 2); --device cpu is always allowed")
    ap.add_argument("--preflight", action="store_true",
                    help="print PASS/FAIL lines per item and exit 0 or 2; never initialises CUDA, never writes")
    ap.add_argument("--report", type=Path, default=None, help="write the prepare-report/1.0 JSON here")
    ap.add_argument("--yield-to-jobs", dest="yield_to_jobs", action=argparse.BooleanOptionalAction, default=True,
                    help="yield the lease at slide boundaries to queued jobs with priority >= --yield-min-priority "
                    "(default: on; --no-yield-to-jobs disables)")
    ap.add_argument("--jobs-db", type=Path, default=None,
                    help="jobs.sqlite3 to watch for high-priority waiters (default: <jobs_dir>/jobs.sqlite3)")
    ap.add_argument("--yield-min-priority", type=int, default=10,
                    help="minimum job priority that triggers a yield (default: 10)")
    add_gpu_lease_arguments(ap, default_min_free_gib=2.0)
    return ap


def _resolve(value: Path) -> Path:
    """A relative argument resolves against the repository root, never the working directory (R-25)."""
    path = Path(value)
    return path if path.is_absolute() else repo_root() / path


def _validate_encoder_ids(args: argparse.Namespace) -> None:
    ids = list(args.encoder_ids) if args.encoder_ids else [DEFAULT_ENCODER_ID]  # fill after parsing (append-default bug)
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise CliError(EXIT_CONFIG, "config", f"duplicate --encoder-id: {duplicates}")
    for encoder_id in ids:
        try:
            get_encoder_spec(encoder_id)
        except UnknownEncoderError:
            raise CliError(EXIT_CONFIG, "config", f"unknown --encoder-id {encoder_id!r}") from None
    args.encoder_ids = ids
    args.encoder_id = ids[0]  # part 0: the legacy single-encoder keys of the report and its rows


def _validate_phase8_flags(args: argparse.Namespace) -> None:
    if args.min_free_gb < 0:
        raise CliError(EXIT_CONFIG, "config", "--min-free-gb must not be negative")
    if args.verify_only:
        if args.features_out is None:
            raise CliError(EXIT_CONFIG, "config", "--verify-only needs --features-out (it has no default)")
        if args.extractions_in is None:
            raise CliError(EXIT_CONFIG, "config", "--verify-only needs --extractions-in (the pinned slide list)")
        if args.split_file is None:
            raise CliError(EXIT_CONFIG, "config", "--verify-only needs --split-file: the coverage registry binds the "
                           "frozen split (cv_split_sha256), it is never written unbound")
        if args.gpu_lease == "on":
            raise CliError(EXIT_CONFIG, "config", "--verify-only is not a GPU consumer: --gpu-lease on is refused")
        if (args.pilot is not None or args.worker_trial_of is not None or args.benchmark_out is not None
                or args.extractions_out is not None):
            raise CliError(EXIT_CONFIG, "config", "--verify-only takes none of --pilot, --worker-trial-of, "
                           "--benchmark-out or --extractions-out")
    else:
        if args.features_out is not None:
            raise CliError(EXIT_CONFIG, "config", "--features-out belongs to --verify-only")
        if args.target_mpp is None and args.native_level is None:
            raise CliError(EXIT_CONFIG, "config", "one of --target-mpp or --native-level is required")
    if args.extractions_in is not None and (
        args.extractions_out is not None or args.pilot is not None or args.worker_trial_of is not None
        or args.benchmark_out is not None
    ):
        raise CliError(EXIT_CONFIG, "config", "--extractions-in reads the pinned grid: no --extractions-out, "
                       "--pilot, --worker-trial-of or --benchmark-out")
    if args.extractions_out is not None and len(args.encoder_ids) > 1:
        raise CliError(EXIT_CONFIG, "extractions_out", "--extractions-out pins one feature_id per slide: "
                       "it takes a single --encoder-id")


def _validate_flags(args: argparse.Namespace) -> None:
    _validate_encoder_ids(args)
    _validate_phase8_flags(args)
    if args.min_patches < 1:
        raise CliError(EXIT_CONFIG, "config", "--min-patches must be at least 1")
    if args.limit is not None and args.limit < 1:
        raise CliError(EXIT_CONFIG, "config", "--limit must be at least 1")
    if args.mpp_tolerance < 0 or args.mpp_tolerance > 0.10:
        raise CliError(EXIT_CONFIG, "config", "--mpp-tolerance must lie in [0, 0.10]")
    if args.pilot is not None:
        if args.pilot < 2 or args.pilot % 2:
            raise CliError(EXIT_CONFIG, "pilot", "--pilot must be a positive even number")
        if args.partition == "test" or args.slide_ids is not None or args.limit is not None:
            raise CliError(EXIT_CONFIG, "pilot", "--pilot selects development slides itself: no --partition test, "
                           "--slide-ids or --limit")
        args.partition = "dev"  # --pilot implies dev
    if args.benchmark_out is not None:
        if args.pilot is None and args.worker_trial_of is None:
            raise CliError(EXIT_CONFIG, "benchmark_out", "--benchmark-out needs --pilot or --worker-trial-of")
        if args.pilot is not None and args.report is None:
            raise CliError(EXIT_CONFIG, "benchmark_out",
                           "--benchmark-out of a pilot run needs --report: the benchmark cites the written pilot report")
    if args.extractions_out is not None and (
        args.report is None or args.partition != "all" or args.pilot is not None
        or args.slide_ids is not None or args.limit is not None or args.worker_trial_of is not None
    ):
        raise CliError(EXIT_CONFIG, "extractions_out", "--extractions-out needs --report and --partition all, "
                       "without --slide-ids, --limit, --pilot or --worker-trial-of")
    if args.worker_trial_of is not None:
        if args.benchmark_out is None or args.processed_dir is None:
            raise CliError(EXIT_CONFIG, "worker_trial", "--worker-trial-of needs --benchmark-out and an explicit "
                           "--processed-dir (not the default processed dir)")
        if args.pilot is not None or args.slide_ids is not None or args.limit is not None or args.report is not None:
            raise CliError(EXIT_CONFIG, "worker_trial", "--worker-trial-of takes its slides from the pilot report: "
                           "no --pilot, --slide-ids, --limit or --report")


# --------------------------------------------------------------------------- dataset and selection
def _partition_of(sample: Any) -> str | None:
    if sample.split in DEV_SPLITS:
        return "dev"
    if sample.split == "test":
        return "test"
    return None


def _read_slide_id_file(path: Path) -> list[str]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        raise CliError(EXIT_CONFIG, "config", "the --slide-ids file cannot be read") from None
    return [line.strip() for line in lines if line.strip() and not line.strip().startswith("#")]


def _read_qc_rows(path: Path) -> list[dict[str, str]]:
    try:
        with open(path, encoding="utf-8-sig", newline="") as handle:
            return [dict(row) for row in csv.DictReader(handle)]
    except OSError:
        raise CliError(EXIT_CONFIG, "config", "the slides_qc.csv file cannot be read") from None


def _select_pilot(args: argparse.Namespace, task: Any, dataset: Any, qc_rows: list[dict[str, str]]) -> tuple[list[Any], dict[str, str]]:
    """The pilot samples in ``select_pilot`` order and the ``slide_id -> pilot_01..`` role map (kept in the report)."""
    if not qc_rows:
        raise CliError(EXIT_CONFIG, "pilot", "--pilot needs the slides_qc.csv rows (--qc-csv)")
    try:
        ids = cohort_batch.select_pilot(qc_rows, task_id=task.task_id, n=args.pilot, class_order=task.class_names)
    except ValueError as exc:
        raise CliError(EXIT_CONFIG, "pilot", str(exc)) from None
    by_id = dataset.by_slide_id()
    unknown = [i for i in ids if i not in by_id]
    if unknown:
        raise CliError(EXIT_CONFIG, "pilot", f"{len(unknown)} pilot slide(s) are not in the labeled dataset")
    samples = [by_id[i] for i in ids]
    if any(_partition_of(s) != "dev" for s in samples):
        raise CliError(EXIT_CONFIG, "pilot", "a pilot slide is not a development slide of the labeled dataset")
    return samples, {slide_id: role for role, slide_id in cohort_batch.pilot_roles(ids).items()}


def _select_samples(args: argparse.Namespace, dataset: Any) -> list[Any]:
    """The samples to process, in dataset order, after ``--slide-ids``, ``--partition`` and ``--limit``."""
    samples = list(dataset.samples)
    if args.slide_ids is not None:
        wanted = _read_slide_id_file(_resolve(args.slide_ids))
        known = {s.slide_id for s in samples}
        unknown = [i for i in wanted if i not in known]
        if unknown:
            raise CliError(EXIT_CONFIG, "config", f"{len(unknown)} slide id(s) of --slide-ids are not in the dataset")
        keep = set(wanted)
        samples = [s for s in samples if s.slide_id in keep]
    if args.partition != "all":
        samples = [s for s in samples if _partition_of(s) == args.partition]
    if args.limit is not None:
        samples = samples[: args.limit]
    if not samples:
        raise CliError(EXIT_CONFIG, "config", "no slide is selected")
    return samples


# --------------------------------------------------------------------------- one slide
_ROW_KEYS = (
    "slide_id", "partition", "patient_key", "status", "error_code", "error", "extraction_id", "feature_id",
    "patch_count", "grid_candidates", "manifest_seconds", "extract_seconds", "patches_per_second",
    "read_wait_share", "peak_gpu_memory_allocated_bytes", "process_peak_rss_bytes", "from_cache",
    "manifest_reused", "feature_cache_hit", "mpp", "mag_class", "compression",
    "feature_ids", "cache_hits", "encode_seconds",  # Phase 8 (D-38): one entry per encoder; part 0 keeps the legacy keys
)


def _acquisition(sample: Any, qc: dict[str, str] | None) -> tuple[str | None, str | None]:
    """``mag_class`` / ``compression`` from the qc row when available, else from the label CSV extras."""
    values = []
    for key in ("mag_class", "compression"):
        value = ((qc or {}).get(key) or "").strip() or (sample.extra.get(key) or "").strip()
        values.append(value or None)
    return values[0], values[1]


def _check_mpp(target_mpp: float, mpp_x: float | None, mpp_y: float | None, *, tolerance: float) -> None:
    cohort_batch.precheck_mpp(target_mpp, mpp_x, mpp_y, tolerance)


def _pinned_manifest(registry_row: dict[str, Any], resolved: SimpleNamespace, slide_id: str, processed_dir: Path):
    """The pinned manifest of a ``--extractions-in`` row, read-only (CTR-02 grid guarantee).

    A recomputed extraction id that differs from the registry row is ``manifest_mismatch``; an absent, unreadable or
    stale manifest directory is ``manifest_missing``.  Nothing is ever written.
    """
    if resolved.extraction_id != registry_row["extraction_id"]:
        raise cohort_batch.ManifestMismatchError("the recomputed extraction id differs from the registry row")
    out_dir = processed_dir / slide_id / registry_row["extraction_id"]
    try:
        manifest = load_patch_manifest(out_dir)
    except (PatchManifestError, OSError, KeyError, TypeError, ValueError):
        raise cohort_batch.ManifestMissingError("the pinned patch manifest is absent or unreadable") from None
    if manifest.slide_version != resolved.slide_version:
        raise cohort_batch.ManifestMissingError("the pinned patch manifest is stale: the slide file changed")
    if manifest.extraction_id != registry_row["extraction_id"] or manifest.patch_count != registry_row["patch_count"]:
        raise cohort_batch.ManifestMismatchError("the pinned patch manifest disagrees with its registry row")
    return manifest


def _fresh_runtime(outcomes: list[Any]) -> dict[str, Any]:
    """The runtime block row-level numbers come from: the first freshly written cache, else part 0 (legacy behaviour)."""
    fresh = [o for o in outcomes if not o.cache_hit]
    return ((fresh[0] if fresh else outcomes[0]).entry.manifest.get("runtime")) or {}


def process_slide(
    sample: Any,
    *,
    dataset: Any,
    args: argparse.Namespace,
    data_dir: Path,
    processed_dir: Path,
    patch_cfg: PatchExtractionConfig,
    tissue_cfg: TissueDetectionConfig,
    encoders: list[Any],
    extract_cfg: Any,
    qc: dict[str, str] | None,
    registry_row: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One report row (D-05). Any failure becomes ``status "failed"`` with its D-07 code; nothing is raised.

    With ``registry_row`` (``--extractions-in``) the grid is the pinned one and nothing is written to a manifest dir.
    """
    row: dict[str, Any] = dict.fromkeys(_ROW_KEYS)
    row.update(slide_id=sample.slide_id, partition=_partition_of(sample), status="failed")
    row["mag_class"], row["compression"] = _acquisition(sample, qc)
    info: dict[str, Any] = {}
    try:
        row["patient_key"] = dataset.patient_key(sample) if sample.patient_id else None
        slide_path = data_dir / sample.slide_ref
        if not slide_path.is_file():
            raise cohort_batch.SlideMissingError("the slide file is missing")
        try:
            id_matches = compute_slide_id(PurePosixPath(sample.slide_ref)) == sample.slide_id
        except ValueError:
            id_matches = False
        if not id_matches:
            raise cohort_batch.SlideIdMismatchError("slide_id does not match the registry id of the slide")
        precheck = None
        if args.target_mpp is not None:  # the MPP pre-check only exists in target-mpp mode (D-07)
            precheck = functools.partial(_check_mpp, args.target_mpp, tolerance=args.mpp_tolerance)
        started = time.perf_counter()
        try:
            if registry_row is not None:
                row["extraction_id"] = registry_row["extraction_id"]  # the pinned id, also when it fails below
                resolved = resolve_extraction(slide_path, sample.slide_id, patch_cfg, tissue_cfg,
                                              precheck=precheck, slide_info=info)
                manifest = _pinned_manifest(registry_row, resolved, sample.slide_id, processed_dir)
                manifest_reused = True
            else:
                manifest, manifest_reused = prepare_manifest(
                    slide_path, sample.slide_id, processed_dir, patch_cfg, tissue_cfg,
                    precheck=precheck, slide_info=info,
                )
        finally:
            row["mpp"] = info.get("mpp_x")
        row["manifest_seconds"] = round(time.perf_counter() - started, 3)
        row["extraction_id"] = manifest.extraction_id
        row["patch_count"] = manifest.patch_count
        row["grid_candidates"] = manifest.metadata.get("total_candidates")
        row["manifest_reused"] = manifest_reused
        cohort_batch.check_patch_count(manifest.patch_count, args.min_patches)
        # Phase 14 inserts its yield hook (maybe_yield) at this point of the per-slide loop.
        wall_start = time.perf_counter()
        outcomes = extract_features_multi(
            slide_path=slide_path, current_slide_version=slide_file_version(slide_path),
            manifest=manifest, encoders=encoders, processed_dir=processed_dir, config=extract_cfg,
        )
        runtime = _fresh_runtime(outcomes)
        encoder_ids = [e.encoder_id for e in encoders]
        row["feature_ids"] = {eid: o.entry.feature_id for eid, o in zip(encoder_ids, outcomes, strict=True)}
        row["cache_hits"] = {eid: bool(o.cache_hit) for eid, o in zip(encoder_ids, outcomes, strict=True)}
        row["encode_seconds"] = {
            eid: (o.entry.manifest.get("runtime") or {}).get("encode_seconds")
            for eid, o in zip(encoder_ids, outcomes, strict=True)
        }
        row["feature_id"] = outcomes[0].entry.feature_id
        row["feature_cache_hit"] = bool(outcomes[0].cache_hit)
        row["from_cache"] = bool(manifest_reused and all(o.cache_hit for o in outcomes))
        row["extract_seconds"] = runtime.get("runtime_seconds", round(time.perf_counter() - wall_start, 3))
        row["patches_per_second"] = runtime.get("patches_per_second")
        row["read_wait_share"] = cohort_batch.read_wait_share(runtime)
        row["peak_gpu_memory_allocated_bytes"] = runtime.get("peak_gpu_memory_allocated_bytes")
        row["process_peak_rss_bytes"] = runtime.get("process_peak_rss_bytes")
        row["status"] = "ok"
    except Exception as exc:  # report per slide, continue with the rest  # noqa: BLE001
        row["status"] = "failed"
        row["error_code"] = cohort_batch.classify_failure(exc)
        row["error"] = cohort_batch.redact_error(exc, sample.slide_ref)
    return row


# --------------------------------------------------------------------------- output helpers
def _write_json_atomic(path: Path, payload: Any) -> bytes:
    """Write ``payload`` as canonical JSON (indent 2, sorted keys) atomically; return the bytes written."""
    data = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp{os.getpid()}")
    try:
        with open(tmp, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()
    return data


def _lease_block(session: Any, hold_s: float) -> dict[str, Any]:
    lease = session.lease
    return {
        "required": session.required,
        "acquired": lease is not None,
        "lock_file_rel": relative_to_repo(gpu_lock_path()) if session.required else None,
        "wait_s": round(lease.waited_s, 3) if lease is not None else 0.0,
        "hold_s": round(hold_s, 3) if lease is not None else 0.0,
    }


# --------------------------------------------------------------------------- run
def _build_patch_config(args: argparse.Namespace) -> PatchExtractionConfig:
    if args.target_mpp is not None:
        return PatchExtractionConfig(
            output_width=args.output_size, output_height=args.output_size,
            resolution_mode=ExtractionResolutionMode.TARGET_MPP, target_mpp_x=args.target_mpp,
            target_mpp_y=args.target_mpp, min_tissue_fraction=args.min_tissue_fraction,
            max_patch_count=args.max_patches, mpp_tolerance=args.mpp_tolerance,
        )
    return PatchExtractionConfig(
        output_width=args.output_size, output_height=args.output_size,
        resolution_mode=ExtractionResolutionMode.NATIVE_LEVEL, native_level=args.native_level,
        min_tissue_fraction=args.min_tissue_fraction, max_patch_count=args.max_patches,
        mpp_tolerance=args.mpp_tolerance,
    )


def _report_patch_config(args: argparse.Namespace) -> dict[str, Any]:
    """The nine ``PHASE7_PILOT`` keys plus the resolution mode and level that identify an extraction."""
    return {
        "target_mpp": args.target_mpp,
        "output_size": args.output_size,
        "mpp_tolerance": args.mpp_tolerance,
        "min_tissue_fraction": args.min_tissue_fraction,
        "max_patches": args.max_patches,
        "min_patches": args.min_patches,
        "batch_size": args.batch_size,
        "precision": args.precision,
        "num_workers": args.num_workers,
        "resolution_mode": "target_mpp" if args.target_mpp is not None else "native_level",
        "native_level": args.native_level,
    }


def _load_context(args: argparse.Namespace, *, preflight: bool = False) -> SimpleNamespace:
    try:
        validate_lease_mode(args.gpu_lease, args.device)  # before any CUDA call (R-26)
    except GpuLeaseConfigError as exc:
        raise CliError(EXIT_CONFIG, "config", str(exc)) from None
    _validate_flags(args)
    try:
        data_dir = _resolve(args.data_dir) if args.data_dir is not None else raw_data_dir()
        processed = _resolve(args.processed_dir) if args.processed_dir is not None else runtime_paths.processed_dir()
        weights = _resolve(args.weights_dir) if args.weights_dir is not None else encoder_weights_dir()
        task_path = _resolve(args.task_config)
        report_path = _resolve(args.report) if args.report is not None else None
    except PathConfigError as exc:
        raise CliError(EXIT_CONFIG, "config", str(exc)) from None
    if not preflight and not args.verify_only:
        _check_free_disk(processed, args.min_free_gb)
    if not task_path.is_file():
        raise CliError(EXIT_CONFIG, "config", "the --task-config file does not exist")
    try:
        task = load_task_config(task_path)
        if task.dataset_manifest is None:
            raise CliError(EXIT_CONFIG, "config", "the task config must set dataset_manifest")
        # data_dir=None: a single missing file or id mismatch must be a per-slide failure, not a refused dataset (D-07).
        dataset = load_labeled_dataset(task.dataset_manifest, task, data_dir=None, require_files=False)
    except (TaskConfigError, LabelValidationError) as exc:
        raise CliError(EXIT_CONFIG, "config", str(exc)) from None
    except OSError:
        raise CliError(EXIT_CONFIG, "config", "the label table of the task config cannot be read") from None
    real = cohort_batch.is_real_cohort(task)
    outputs = _resolve_outputs(args, real=real, processed=processed) if not preflight else {}
    if real and not preflight and not args.verify_only:  # preflight reports the same mismatch as a FAIL line instead
        _assert_patch_definition(args)
    run_dir = None if preflight or report_path is None or args.verify_only else _run_dir_of(report_path)
    qc_rows: list[dict[str, str]] = []
    qc_path = _resolve(args.qc_csv) if args.qc_csv is not None else None
    if qc_path is None and real:
        qc_path = data_dir / COHORT_DIR / "qc" / "slides_qc.csv"
    if qc_path is not None and (args.qc_csv is not None or qc_path.is_file()):
        qc_rows = _read_qc_rows(qc_path)
    roles: dict[str, str] = {}
    if args.pilot is not None:
        samples, roles = _select_pilot(args, task, dataset, qc_rows)
    else:
        samples = _select_samples(args, dataset)
    if outputs.get("extractions_out") is not None and any(_partition_of(s) is None for s in samples):
        raise CliError(EXIT_CONFIG, "extractions_out", "--extractions-out needs a split column: every slide must be "
                       "a development (train/val) or test slide")
    extractions = _load_extractions_in(args, task, dataset, samples) if args.extractions_in is not None else None
    if extractions is not None and not args.verify_only:
        _check_grid_drift(args, extractions)  # before any slide: the pinned grid is not ours to change
    cv_split_sha256 = _load_split_file(args, dataset) if args.split_file is not None else None
    return SimpleNamespace(
        task=task, task_path=task_path, dataset=dataset, real=real, data_dir=data_dir, processed=processed,
        weights=weights, report_path=report_path, run_dir=run_dir, qc_rows=qc_rows,
        qc_by_id={r.get("slide_id", ""): r for r in qc_rows}, samples=samples, roles=roles,
        benchmark_out=outputs.get("benchmark_out"), extractions_out=outputs.get("extractions_out"),
        trial_of=outputs.get("trial_of"), features_out=outputs.get("features_out"), extractions=extractions, cv_split_sha256=cv_split_sha256,
    )


# --------------------------------------------------------------------------- Phase 8 upstream artefacts (D-38)
def _read_pinned_file(path: Path, what: str) -> tuple[bytes, str]:
    """The bytes and sha256 of a registry file whose ``"<sha>  <name>"`` sidecar must agree (exit 3 otherwise)."""
    try:
        data = path.read_bytes()
    except OSError:
        raise CliError(EXIT_INTEGRITY, f"{what}_unreadable", f"the {what} file cannot be read") from None
    sha = hashlib.sha256(data).hexdigest()
    sidecar = path.with_name(path.name + ".sha256")
    try:
        recorded = sidecar.read_text(encoding="utf-8").split()[0]
    except (OSError, IndexError):
        raise CliError(EXIT_INTEGRITY, f"{what}_sidecar_missing", f"the {what} file has no readable .sha256 sidecar") from None
    if recorded != sha:
        raise CliError(EXIT_INTEGRITY, f"{what}_sidecar_mismatch", f"the {what} file differs from its .sha256 sidecar")
    return data, sha


def _load_extractions_in(args: argparse.Namespace, task: Any, dataset: Any, samples: list[Any]) -> SimpleNamespace:
    """The Phase 7 pinned-extraction registry (07 D-09), verified; ``rows`` maps the selected slide ids to their pins."""
    try:
        path = _resolve(args.extractions_in)
    except PathConfigError as exc:
        raise CliError(EXIT_CONFIG, "config", str(exc)) from None
    if not path.is_file():
        raise CliError(EXIT_CONFIG, "precondition_missing",
                       "the --extractions-in registry does not exist: run 07-01 (the real prepare run that writes "
                       "cohort_extractions_v1.json) first")
    data, sha = _read_pinned_file(path, "extractions")
    try:
        payload = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise CliError(EXIT_INTEGRITY, "extractions_unreadable", "the extraction registry is not valid JSON") from None
    if not isinstance(payload, dict) or payload.get("schema") != cohort_batch.COHORT_EXTRACTIONS_SCHEMA:
        raise CliError(EXIT_INTEGRITY, "extractions_schema",
                       f"the extraction registry is not a {cohort_batch.COHORT_EXTRACTIONS_SCHEMA} file")
    slides = payload.get("slides")
    if not isinstance(slides, list) or not slides or not all(
        isinstance(r, dict) and isinstance(r.get("slide_id"), str) and isinstance(r.get("extraction_id"), str)
        and isinstance(r.get("patch_count"), int) for r in slides
    ):
        raise CliError(EXIT_INTEGRITY, "extractions_unreadable", "the extraction registry has no valid slide rows")
    by_id = {r["slide_id"]: r for r in slides}
    if len(by_id) != len(slides):
        raise CliError(EXIT_INTEGRITY, "extractions_unreadable", "the extraction registry repeats a slide id")
    if payload.get("task_id") != task.task_id or payload.get("dataset_sha256") != dataset.sha256:
        raise CliError(EXIT_INTEGRITY, "extractions_mismatch", "the extraction registry belongs to another task or dataset")
    known = dataset.by_slide_id()
    foreign = [i for i in by_id if i not in known]
    absent = [s.slide_id for s in samples if s.slide_id not in by_id]
    if foreign or absent:
        raise CliError(EXIT_INTEGRITY, "extractions_mismatch",
                       f"the extraction registry and the dataset disagree: {len(foreign)} registry slide(s) are not in "
                       f"the dataset, {len(absent)} selected slide(s) are not in the registry")
    return SimpleNamespace(path=path, sha256=sha, payload=payload, by_id=by_id)


def _check_grid_drift(args: argparse.Namespace, extractions: SimpleNamespace) -> None:
    """A patch flag or the tissue config that differs from the pinned registry is exit 3, before any slide (T-08-42)."""
    payload = extractions.payload
    pinned = payload.get("patch_config")
    if not isinstance(pinned, dict):
        raise CliError(EXIT_INTEGRITY, "extractions_unreadable", "the extraction registry has no patch_config")
    mine = {k: v for k, v in _report_patch_config(args).items() if k not in cohort_batch._RUNTIME_ONLY_PATCH_KEYS}
    differing = sorted(k for k in set(mine) | set(pinned) if mine.get(k) != pinned.get(k))
    if payload.get("tissue_config_key") != TissueDetectionConfig().cache_key():
        differing.append("tissue_config_key")
    if differing:
        raise CliError(EXIT_INTEGRITY, "extractions_drift",
                       f"the patch configuration differs from the extraction registry in: {differing}")


def _load_split_file(args: argparse.Namespace, dataset: Any) -> str:
    """Verify the frozen split (sidecar, then ``load_cv_split``) and return its sha256 (R-41, EVALUATION 3.2)."""
    try:
        path = _resolve(args.split_file)
    except PathConfigError as exc:
        raise CliError(EXIT_CONFIG, "config", str(exc)) from None
    if not path.is_file():
        raise CliError(EXIT_CONFIG, "precondition_missing",
                       "the --split-file does not exist: run the 07-02 split freeze (cv_split_v1.json) first")
    _, sha = _read_pinned_file(path, "split")
    try:
        load_cv_split(path, dataset)
    except CVSplitError as exc:
        raise CliError(EXIT_INTEGRITY, "split_integrity", f"the frozen split does not match the dataset: {exc}") from None
    return sha


def _check_free_disk(processed: Path, min_free_gb: float) -> None:
    """Refuse to start below ``--min-free-gb`` free under the processed dir (exactly equal passes; T-08-46)."""
    probe = processed
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    free = shutil.disk_usage(probe).free
    if free < min_free_gb * 1e9:
        raise CliError(EXIT_CONFIG, "disk_space",
                       f"{free / 1e9:.1f} GB are free under the processed dir, --min-free-gb is {min_free_gb:g}")


def _inside(path: Path, root: Path) -> bool:
    resolved, base = path.resolve(), root.resolve()
    return resolved != base and resolved.is_relative_to(base)


def _resolve_outputs(args: argparse.Namespace, *, real: bool, processed: Path) -> dict[str, Path | None]:
    """Resolve and vet the pilot / trial / registry output paths before any work starts (T-07-31, T-07-33, T-07-34)."""
    out: dict[str, Path | None] = {"benchmark_out": None, "extractions_out": None, "trial_of": None, "features_out": None}
    try:
        if args.features_out is not None:
            features = _resolve(args.features_out)
            if not (_inside(features, splits_dir()) or _inside(features, experiments_runs_dir())):
                raise CliError(EXIT_CONFIG, "features_out", "--features-out must lie inside the (git-ignored) splits "
                               "or experiments runs directory")
            out["features_out"] = features
        if args.benchmark_out is not None:
            bench = _resolve(args.benchmark_out)
            if not real and _inside(bench, repo_root() / "experiments" / "benchmarks"):
                raise CliError(EXIT_CONFIG, "benchmark_out",
                               "a synthetic run may not write into experiments/benchmarks (committed measurements only)")
            out["benchmark_out"] = bench
        if args.extractions_out is not None:
            registry = _resolve(args.extractions_out)
            if not _inside(registry, splits_dir()):
                raise CliError(EXIT_CONFIG, "extractions_out",
                               "--extractions-out must lie inside the (git-ignored) splits directory")
            out["extractions_out"] = registry
        if args.worker_trial_of is not None:
            default = runtime_paths.processed_dir()
            if processed.resolve() == default.resolve() or processed.resolve().is_relative_to(default.resolve()):
                raise CliError(EXIT_CONFIG, "worker_trial",
                               "--processed-dir of a worker trial must not be the default processed dir "
                               "(its caches would be hit instead of measured)")
            if processed.exists() and any(processed.iterdir()):
                raise CliError(EXIT_CONFIG, "worker_trial", "--processed-dir of a worker trial must be empty or absent")
            trial_of = _resolve(args.worker_trial_of)
            if not trial_of.is_file():
                raise CliError(EXIT_CONFIG, "worker_trial", "the --worker-trial-of pilot report does not exist")
            if out["benchmark_out"] is None or not out["benchmark_out"].is_file():
                raise CliError(EXIT_CONFIG, "worker_trial", "--benchmark-out must be the existing pilot benchmark")
            out["trial_of"] = trial_of
    except PathConfigError as exc:
        raise CliError(EXIT_CONFIG, "config", str(exc)) from None
    return out


def _run_dir_of(report_path: Path) -> Path | None:
    """The run directory of a report strictly inside ``experiments_runs_dir()`` (it gets a run manifest), else None."""
    try:
        runs = experiments_runs_dir().resolve()
    except PathConfigError as exc:
        raise CliError(EXIT_CONFIG, "config", str(exc)) from None
    parent = report_path.resolve().parent
    if parent == runs or not parent.is_relative_to(runs):
        return None
    if RUN_ID_PATTERN.fullmatch(parent.name) is None:
        raise CliError(EXIT_CONFIG, "config", "the report directory name is not a valid run id")
    return parent


def _patch_definition_matches(args: argparse.Namespace) -> bool:
    d = PATCH_DEFINITION
    return (
        args.target_mpp is not None
        and args.target_mpp == d.target_mpp
        and args.output_size == d.patch_px
        and args.mpp_tolerance == d.mpp_tolerance
        and args.min_tissue_fraction == d.min_tissue_fraction
        and args.max_patches == d.max_patch_count
    )


def _assert_patch_definition(args: argparse.Namespace) -> None:
    """For a real cohort the patch definition is the fixed Phase 6/7 one (D-10)."""
    if not _patch_definition_matches(args):
        raise CliError(EXIT_CONFIG, "patch_definition",
                       "the patch configuration of a real cohort must equal tcga_nsclc.PATCH_DEFINITION "
                       "(--target-mpp 0.5 --output-size 256 --mpp-tolerance 0.05 --min-tissue-fraction 0.1 "
                       "--max-patches 100000)")


def _writable(path: Path) -> bool:
    """True iff ``path`` (or its nearest existing ancestor) is writable; nothing is created."""
    probe = path
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    return probe.is_dir() and os.access(probe, os.W_OK | os.X_OK)


def _preflight(args: argparse.Namespace) -> int:
    """One ``PASS|FAIL <item>`` line per check (D-02). Never initialises CUDA, never writes anything."""
    lines: list[tuple[bool, str]] = []

    def item(ok: bool, text: str) -> None:
        lines.append((bool(ok), text))

    try:
        ctx = _load_context(args, preflight=True)
    except CliError as exc:
        item(False, f"task config and dataset: {exc}")
        ctx = None
    if ctx is not None:
        task, dataset = ctx.task, ctx.dataset
        item(True, f"task config: {task.task_id}")
        item(True, f"dataset load: {len(dataset.samples)} slides")
        if ctx.real:
            declared = (task.extra.get("dataset") or {}).get("label_csv_sha256")
            item(declared == dataset.sha256, "label sha matches task yaml")
            qc_final = ctx.data_dir / COHORT_DIR / "qc" / "qc_final_v1.json"
            try:
                status = json.loads(qc_final.read_text(encoding="utf-8")).get("status")
            except (OSError, ValueError, AttributeError):
                status = None
            item(status == "complete", "qc_final_v1.json status complete")
        present = sum((ctx.data_dir / s.slide_ref).is_file() for s in ctx.samples)
        item(present == len(ctx.samples), f"slides present {present}/{len(ctx.samples)} (partition {args.partition})")
        for encoder_id in args.encoder_ids:
            try:
                info = encoder_availability(get_encoder_spec(encoder_id), ctx.weights)
                item(bool(info["available"]), f"encoder weights installed ({encoder_id})")
            except (KeyError, ValueError):
                item(False, f"encoder weights installed ({encoder_id}): unknown encoder id")
        if ctx.real:
            item(_patch_definition_matches(args) and args.min_patches == 50,
                 "patch config equals PATCH_DEFINITION and --min-patches 50")
        item(_writable(ctx.processed), "processed dir writable")
    lock = gpu_lock_path()
    default_lock = repo_root() / "data" / "jobs" / "gpu.lock"
    jobs_env_set = bool(os.environ.get("WSI_JOBS_DIR"))
    item(jobs_env_set or lock == default_lock, f"gpu_lock: {lock}")
    holder = read_holder(lock)
    if holder is None:
        item(True, "holder: none")
    else:
        item(True, f"holder: {holder.holder_kind} {holder.holder_id} pid={holder.pid} purpose={holder.purpose}")
    for ok, text in lines:
        print(f"{'PASS' if ok else 'FAIL'} {text}")
    return EXIT_OK if all(ok for ok, _ in lines) else EXIT_CONFIG


def _write_prepare_manifest(ctx: SimpleNamespace, report: dict[str, Any], report_sha: str, session_summary: dict[str, Any]) -> None:
    """``run_manifest.json`` (kind ``prepare``) beside the report, then the label-free run-dir scan (D-03(e), D-09)."""
    try:
        write_run_manifest(
            ctx.run_dir,
            run_id=ctx.run_dir.name,
            kind="prepare",
            honesty_level="REAL-VERIFIED" if ctx.real else "SYNTHETIC-TESTED",
            config_path=ctx.task_path,
            config_sha256=hashlib.sha256(ctx.task_path.read_bytes()).hexdigest(),
            data={
                "task_id": report["task_id"],
                "dataset_sha256": report["dataset_sha256"],
                "label_csv_sha256": report["label_csv_sha256"],
                "cohort_id": report["cohort_id"],
                "source": "cohort",
            },
            gpu_lease=session_summary,
            extra={"prepare": {
                "report": relative_to_repo(ctx.report_path), "report_sha256": report_sha,
                "partition": report["partition"], "ok": report["ok"], "failed": report["failed"],
            }},
        )
    except (RunManifestError, PathLeakError) as exc:
        raise CliError(EXIT_INTEGRITY, "run_manifest", f"the report was written but its run manifest failed: {exc}") from None
    scan = scan_run_dir(ctx.run_dir, check_test_ids=False)  # label-free run: barcodes and UUIDs only
    if not scan["clean"]:
        raise CliError(EXIT_LEAK, "run_dir_scan",
                       f"the prepare run directory holds {len(scan['identifier_hits'])} identifier finding(s)")


# --------------------------------------------------------------------------- pilot benchmark helpers
def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _gpu_idle_snapshot() -> dict[str, int | None]:
    """One ``nvidia-smi`` reading (fixed argv, 10 s timeout) taken before the lease; nulls when unavailable."""
    snapshot: dict[str, int | None] = {"memory_used_mib": None, "memory_total_mib": None, "utilisation_percent": None}
    try:
        proc = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used,memory.total,utilization.gpu", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10, check=False,
        )
        used, total, util = (int(float(v.strip())) for v in proc.stdout.strip().splitlines()[0].split(","))
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return snapshot
    return {"memory_used_mib": used, "memory_total_mib": total, "utilisation_percent": util}


def _host_info(device: Any) -> dict[str, Any]:
    """CPU, RAM and (when the run used CUDA) GPU of the host; no hostname, no user, no path."""
    cpu_model = None
    ram_total = None
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines():
            if line.lower().startswith("model name"):
                cpu_model = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal:"):
                ram_total = int(line.split()[1]) * 1024
                break
    except (OSError, ValueError, IndexError):
        pass
    cuda = bool(device is not None and device.is_cuda)
    total_bytes = device.total_memory_bytes if cuda else None
    return {
        "cpu_model": cpu_model or platform.processor() or None,
        "gpu_name": device.name if cuda else None,
        "gpu_total_mib": int(total_bytes // (1024 * 1024)) if total_bytes else None,
        "logical_cpus": os.cpu_count(),
        "ram_total_bytes": ram_total,
    }


def _software_versions() -> dict[str, str | None]:
    import torch
    import torchvision

    return {"python": platform.python_version(), "torch": torch.__version__, "torchvision": torchvision.__version__}


def _cohort_view(report: dict[str, Any]) -> dict[str, Any]:
    """The report as ``cohort_batch`` reads it: its row list is called ``rows`` there, ``slides`` in the file."""
    return {**report, "rows": report["slides"]}


def _write_benchmark(path: Path, payload: dict[str, Any]) -> None:
    try:
        cohort_batch.assert_public_json(payload)  # again, after any late edit of the payload (R-43)
    except PrivacyLeakError as exc:
        raise CliError(EXIT_LEAK, "benchmark_leak", f"the benchmark holds an identifier and was not written: {exc}") from None
    _write_json_atomic(path, payload)


def _pilot_benchmark(ctx: SimpleNamespace, args: argparse.Namespace, report: dict[str, Any], report_sha: str,
                     device: Any, gpu_idle: dict[str, int | None]) -> dict[str, Any]:
    try:
        payload = cohort_batch.build_pilot_benchmark(
            _cohort_view(report), report_sha256=report_sha, qc_rows=ctx.qc_rows, host=_host_info(device),
            gpu_idle_snapshot=gpu_idle, software=_software_versions(), measured_at=_utc_now(),
            honesty_level="REAL-VERIFIED" if ctx.real else "SYNTHETIC-TESTED",
            adopted_num_workers=args.num_workers, num_workers_trial=None,
        )
    except PrivacyLeakError as exc:
        raise CliError(EXIT_LEAK, "benchmark_leak", f"the benchmark holds an identifier and was not written: {exc}") from None
    except ValueError as exc:
        raise CliError(EXIT_CONFIG, "benchmark_out", str(exc)) from None
    return payload


# --------------------------------------------------------------------------- one extraction pass
def _gpu_probe(device: Any) -> Callable[[], int | None] | None:
    """Used GPU memory of the whole device in MiB for the D-49 sampler (``None`` off CUDA)."""
    if not getattr(device, "is_cuda", False):
        return None

    def probe() -> int | None:
        import torch

        free, total = torch.cuda.mem_get_info()
        return int((total - free) // (1024 * 1024))

    return probe


def _load_encoders(ctx: SimpleNamespace, args: argparse.Namespace, device: Any) -> list[Any]:
    """Every requested encoder, loaded once, in ``--encoder-id`` order (part 0 first)."""
    encoders = []
    for encoder_id in args.encoder_ids:
        try:
            encoders.append(load_encoder(EncoderConfig(encoder_id, ctx.weights), device))
        except Exception as exc:
            code = cohort_batch.classify_failure(exc)
            if code in ("encoder_unavailable", "device_unavailable"):
                raise CliError(EXIT_CONFIG, code, f"encoder {encoder_id} cannot be loaded ({code})") from None
            raise
    return encoders


# ------------------------------------------------- cooperative yield (14-01 D-16)
class EncoderSlot:
    """Lazily loaded encoder list with drop/reload for cooperative yield.

    The encoders load once before the loop today; the slot keeps that shape
    (``get()`` loads on first use) and adds ``drop()`` (``del`` + gc +
    ``empty_cache``) for ``on_release`` plus an offline pinned ``reload()``
    from the local weights for ``on_reacquire``.
    """

    def __init__(self, ctx: SimpleNamespace, args: argparse.Namespace, device: Any) -> None:
        self._ctx = ctx
        self._args = args
        self._device = device
        self._encoders: list[Any] | None = None
        self.reload_s: float | None = None

    def get(self) -> list[Any]:
        if self._encoders is None:
            self._encoders = _load_encoders(self._ctx, self._args, self._device)
        return self._encoders

    def drop(self) -> None:
        if self._encoders is not None:
            del self._encoders
            self._encoders = None
            gc.collect()
            try:
                import torch
            except ImportError:
                return
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

    def reload(self) -> list[Any]:
        started = time.perf_counter()
        encoders = self.get()
        self.reload_s = time.perf_counter() - started
        return encoders


def _jobs_db_for(args: argparse.Namespace) -> Path:
    """The watched jobs DB: ``--jobs-db`` (repo-rooted) or ``<jobs_dir>/jobs.sqlite3`` (D-16, R-25)."""
    if args.jobs_db is not None:
        return _resolve(args.jobs_db)
    return jobs_dir() / "jobs.sqlite3"


def _build_yielder(args: argparse.Namespace, session: Any, slot: EncoderSlot, device: Any):
    """The slide-boundary yielder, or None with a NOTE when yielding is off or the DB is missing (D-16).

    The jobs DB is never created here: a missing file prints the missing-DB
    note and the run continues without yielding.
    """
    lock_path = getattr(session.lease, "lock_path", None)
    if lock_path is None:
        lock_path = gpu_lock_path()
    jobs_db = _jobs_db_for(args)
    print(f"NOTE: gpu lock {lock_path}; jobs DB {jobs_db}")
    if session.lease is None or not args.yield_to_jobs:
        return None
    if not jobs_db.is_file():
        print(f"NOTE: jobs DB not found at {jobs_db}; not yielding")
        return None
    from wsi_ai.runtime.lease_yield import PriorityYielder, YieldPolicy

    def on_release() -> dict[str, Any]:
        slot.drop()
        reserved: int | None = None
        used_mib: int | None = None
        try:
            import torch

            if torch.cuda.is_available():
                reserved = int(torch.cuda.memory_reserved())
        except ImportError:
            pass
        from wsi_ai.runtime.gpu_lease import query_gpu_memory

        memory = query_gpu_memory()
        if memory is not None:
            free, total = memory
            used_mib = int((total - free) // (1024 * 1024))
        return {
            "cli_reserved_bytes_after_release": reserved,
            "gpu_used_mib_after_release": used_mib,
        }

    def on_reacquire() -> float | None:
        # R-26 on the way back in: unload Ollama, then headroom, then reload.
        from wsi_ai.runtime.gpu_lease import check_cuda_headroom, unload_ollama_models

        started = time.perf_counter()
        unload_ollama_models(args.ollama_host)
        if getattr(device, "is_cuda", False):
            check_cuda_headroom(int(args.min_free_vram_gib * 1024**3))
        slot.reload()
        return time.perf_counter() - started

    return PriorityYielder(
        session.lease,
        jobs_db,
        YieldPolicy(min_priority=args.yield_min_priority),
        on_release=on_release,
        on_reacquire=on_reacquire,
    )


def _extract_rows(ctx: SimpleNamespace, args: argparse.Namespace, samples: list[Any],
                  roles: dict[str, str]) -> SimpleNamespace:
    """The single GPU session of an invocation: lease -> unload -> headroom -> device -> encoders -> per-slide loop."""
    patch_cfg = _build_patch_config(args)
    tissue_cfg = TissueDetectionConfig()
    extract_cfg = FeatureExtractionConfig(batch_size=args.batch_size, num_workers=args.num_workers,
                                          device=args.device, precision=args.precision)
    total = len(samples)
    rows: list[dict[str, Any]] = []
    started = time.perf_counter()
    pinned = ctx.extractions.by_id if ctx.extractions is not None else {}
    with gpu_session(
        device=args.device, mode=args.gpu_lease, holder_kind="cli",
        holder_id=f"prepare_features:{os.getpid()}", purpose="batch_features",
        wait_s=args.lease_wait_s, ollama_host=args.ollama_host,
        min_free_bytes=int(args.min_free_vram_gib * 1024**3),
    ) as session:
        hold_start = time.perf_counter()
        try:
            device = resolve_device(args.device)
        except DeviceUnavailableError as exc:  # a structured exit 2, not a traceback with the "a slide failed" status
            raise CliError(EXIT_CONFIG, "device_unavailable", str(exc)) from None
        if device.fallback_reason:
            if not args.allow_cpu:  # never a silent CPU fallback (D-06, T-07-32)
                raise CliError(
                    EXIT_CONFIG, "cpu_fallback_refused",
                    f"--device {args.device} resolved to the CPU ({device.fallback_reason}); "
                    "pass --allow-cpu to accept a slow CPU run or choose --device cpu explicitly",
                )
            print(f"NOTE: device={args.device} fell back to CPU ({device.fallback_reason}); extraction will be slow.")
        slot = EncoderSlot(ctx, args, device)
        yielder = _build_yielder(args, session, slot, device)
        with ProcessTreeMemorySampler(gpu_probe=_gpu_probe(device)) as sampler:
            for i, sample in enumerate(samples, start=1):
                row = process_slide(
                    sample, dataset=ctx.dataset, args=args, data_dir=ctx.data_dir, processed_dir=ctx.processed,
                    patch_cfg=patch_cfg, tissue_cfg=tissue_cfg, encoders=slot.get(), extract_cfg=extract_cfg,
                    qc=ctx.qc_by_id.get(sample.slide_id), registry_row=pinned.get(sample.slide_id),
                )
                if sample.slide_id in roles:
                    row["pilot_role"] = roles[sample.slide_id]
                rows.append(row)
                outcome = f"ok ({row['patch_count']} patches)" if row["status"] == "ok" else f"failed ({row['error_code']})"
                print(f"[{i}/{total}] {sample.slide_id}: {outcome}")
                if session.lease is not None:
                    session.lease.update_holder(progress={"done": i, "total": total})
                    if yielder is not None:
                        yielder.maybe_yield(boundary=f"slide {i}/{total}")
        hold_s = time.perf_counter() - hold_start
    lock_path = getattr(session.lease, "lock_path", None) or gpu_lock_path()
    return SimpleNamespace(
        rows=rows, device=device, session=session, hold_s=hold_s, tissue_cfg=tissue_cfg,
        seconds=round(time.perf_counter() - started, 1), memory=sampler.summary(),
        yields=[asdict(event) for event in yielder.events] if yielder is not None else [],
        gpu_lock_path=str(lock_path), jobs_db_path=str(_jobs_db_for(args)),
    )


def _error_codes(rows: list[dict[str, Any]]) -> dict[str, int]:
    codes: dict[str, int] = {}
    for r in rows:
        if r["error_code"]:
            codes[r["error_code"]] = codes.get(r["error_code"], 0) + 1
    return codes


def _final_summary(ctx: SimpleNamespace, args: argparse.Namespace, passed: SimpleNamespace, **extra: Any) -> dict[str, Any]:
    """The last stdout line: counts, codes and the absolute resolved paths (never a slide name or path)."""
    rows = passed.rows
    resolved = {"data": ctx.data_dir, "processed": ctx.processed, "weights": ctx.weights, "gpu_lock": gpu_lock_path()}
    for name in ("report_path", "benchmark_out", "extractions_out"):
        if getattr(ctx, name) is not None:
            resolved[name.removesuffix("_path")] = getattr(ctx, name)
    # D-16: the actual arbitration paths of this run (the yielder's watched DB, the held lock).
    resolved["gpu_lock"] = getattr(passed, "gpu_lock_path", None) or resolved["gpu_lock"]
    resolved["jobs_db"] = getattr(passed, "jobs_db_path", None)
    return {
        "task_id": ctx.task.task_id,
        "honesty_level": "REAL-VERIFIED" if ctx.real else "SYNTHETIC-TESTED",
        "partition": args.partition,
        "n_selected": len(rows),
        "ok": sum(r["status"] == "ok" for r in rows),
        "failed": sum(r["status"] == "failed" for r in rows),
        "error_codes": _error_codes(rows),
        "seconds": passed.seconds,
        "yields": getattr(passed, "yields", []),
        **extra,
        "resolved_paths": resolved_paths_summary(**{k: v for k, v in resolved.items() if v is not None}),
    }


# --------------------------------------------------------------------------- worker trial (D-08)
def _run_worker_trial(ctx: SimpleNamespace, args: argparse.Namespace) -> int:
    """A fresh process re-extracts the two slowest ok pilot slides with ``--num-workers``; rewrites the benchmark."""
    pilot_bytes = ctx.trial_of.read_bytes()
    try:
        pilot = json.loads(pilot_bytes)
        base_rows = cohort_batch.slowest_rows([r for r in pilot["slides"] if r.get("pilot_role")], 2)
        pilot_config = pilot["patch_config"]
    except (ValueError, KeyError, TypeError):
        raise CliError(EXIT_CONFIG, "worker_trial", "--worker-trial-of is not a pilot prepare report") from None
    if pilot.get("schema") != cohort_batch.PREPARE_REPORT_SCHEMA or len(base_rows) < 2:
        raise CliError(EXIT_CONFIG, "worker_trial", "the pilot report needs a prepare-report/1.0 schema and two ok pilot rows")
    if pilot.get("dataset_sha256") != ctx.dataset.sha256 or pilot.get("task_id") != ctx.task.task_id:
        raise CliError(EXIT_INTEGRITY, "worker_trial", "the pilot report belongs to another task or dataset")
    now = _report_patch_config(args)
    drift = [k for k in ("target_mpp", "output_size", "mpp_tolerance", "min_tissue_fraction", "max_patches",
                         "resolution_mode", "native_level") if pilot_config.get(k) != now[k]]
    if drift:
        raise CliError(EXIT_CONFIG, "worker_trial", f"the patch configuration differs from the pilot report in: {drift}")
    try:
        bench = json.loads(ctx.benchmark_out.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise CliError(EXIT_CONFIG, "worker_trial", "--benchmark-out is not readable JSON") from None
    honesty = "REAL-VERIFIED" if ctx.real else "SYNTHETIC-TESTED"
    if not isinstance(bench, dict) or bench.get("schema") != cohort_batch.PILOT_BENCHMARK_SCHEMA \
            or bench.get("honesty_level") != honesty:
        raise CliError(EXIT_CONFIG, "worker_trial", "--benchmark-out is not the pilot benchmark of this task")

    by_id = ctx.dataset.by_slide_id()
    roles = {r["slide_id"]: r["pilot_role"] for r in base_rows}
    samples = [by_id[r["slide_id"]] for r in base_rows if r["slide_id"] in by_id]
    if len(samples) != len(base_rows):
        raise CliError(EXIT_CONFIG, "worker_trial", "a pilot slide is not in the labeled dataset")
    passed = _extract_rows(ctx, args, samples, roles)
    trial_rows = passed.rows
    failed = [r for r in trial_rows if r["status"] != "ok"]
    if failed:  # a trial that did not measure must not become a measurement
        print(f"Worker trial: {len(failed)} slide(s) failed {_error_codes(trial_rows)}; the benchmark is unchanged.")
        print(json.dumps(_final_summary(ctx, args, passed, benchmark=None), sort_keys=True))
        return EXIT_FAILED
    trial = cohort_batch.adopt_num_workers(
        base_rows, trial_rows, base_workers=int(pilot_config["num_workers"]), trial_workers=args.num_workers,
    )
    trial["num_workers_tried"] = args.num_workers
    trial["note"] = "slide bytes may be in the OS page cache after the pilot; the gain is an upper bound"
    payload = cohort_batch.build_pilot_benchmark(
        _cohort_view(pilot), report_sha256=hashlib.sha256(pilot_bytes).hexdigest(), qc_rows=ctx.qc_rows,
        host=bench["host"], gpu_idle_snapshot=bench["gpu_idle_snapshot"], software=bench["software"],
        measured_at=bench["measured_at"], honesty_level=honesty, num_workers_trial=trial,
        adopted_num_workers=trial["num_workers"], replaces_estimates=bench.get("replaces_estimates") or (),
    )
    gain, median = trial["median_pps_gain"], payload["aggregate"]["patches_per_second"]["median"]
    if trial["adopted"] and gain is not None and median:  # projected hours at the adopted rate
        payload["aggregate"]["projected_cohort_hours"] = cohort_batch.project_cohort_hours(ctx.qc_rows, median * (1 + gain))
    _write_benchmark(ctx.benchmark_out, payload)
    verdict = "adopted" if trial["adopted"] else "not adopted"
    print(f"Worker trial: {args.num_workers} workers vs {pilot_config['num_workers']} on {len(samples)} slides: "
          f"median gain {gain}, {verdict}.")
    print(json.dumps(_final_summary(ctx, args, passed, benchmark=relative_to_repo(ctx.benchmark_out),
                                    num_workers_trial={k: trial[k] for k in ("num_workers", "adopted", "median_pps_gain")}),
                     sort_keys=True))
    return EXIT_OK


# --------------------------------------------------------------------------- run
# --------------------------------------------------------------------------- --verify-only (D-38, D-39, D-47)
def _encoder_identities(args: argparse.Namespace, weights: Path) -> list[dict[str, Any]]:
    """The cache identity of every requested encoder, torch-free (spec + weights checksum, never a model load)."""
    identities = []
    for encoder_id in args.encoder_ids:
        spec = get_encoder_spec(encoder_id)
        info = encoder_availability(spec, weights)
        if not info["available"]:
            raise CliError(EXIT_CONFIG, "encoder_unavailable", f"encoder {encoder_id} is not available: {info['reason']}")
        identities.append({
            "encoder_id": encoder_id,
            "encoder_version": spec.encoder_version,
            "weights_sha256": info["weights_sha256"],
            "preprocessing_fingerprint": spec.preprocessing.fingerprint(),
            "embedding_dim": spec.embedding_dim,
            "license_id": spec.license_id,
        })
    return identities


def _public_or_exit3(payload: Any, what: str) -> None:
    """The registry-profile privacy scan of a Phase 8 output; a finding is exit 3 and nothing is written (D-50)."""
    try:
        privacy.assert_public_payload_clean(json.loads(json.dumps(payload)))
    except PrivacyLeakError as exc:
        raise CliError(EXIT_INTEGRITY, "privacy_leak", f"the {what} holds an identifier and was not written: {exc}") from None


def _run_verify_only(ctx: SimpleNamespace, args: argparse.Namespace) -> int:
    """Prove N/N feature coverage without touching the GPU: no lease, no unload, no device, no encoder, no torch."""
    started = time.perf_counter()
    selected = {s.slide_id for s in ctx.samples}
    rows = [r for r in ctx.extractions.payload["slides"] if r["slide_id"] in selected]
    identities = _encoder_identities(args, ctx.weights)
    try:
        registry = cohort_batch.verify_cohort_features(
            ctx.processed, rows, identities, task_id=ctx.task.task_id, dataset_sha256=ctx.dataset.sha256,
            cohort_extractions_sha256=ctx.extractions.sha256, cv_split_sha256=ctx.cv_split_sha256,
        )
    except ValueError as exc:
        raise CliError(EXIT_INTEGRITY, "extractions_unreadable", f"the registry rows cannot be verified: {exc}") from None
    summary = registry["summary"]
    n_missing = sum(1 for s in registry["slides"] if s["status"] == "missing")
    n_misaligned = sum(1 for s in registry["slides"] if s["status"] == "misaligned")
    try:
        failures = cohort_batch.build_feature_failures(registry)
    except PrivacyLeakError as exc:
        raise CliError(EXIT_INTEGRITY, "privacy_leak", f"failures.json holds an identifier and was not written: {exc}") from None
    report = {
        "schema": VERIFY_REPORT_SCHEMA,
        "task_id": ctx.task.task_id,
        "dataset_sha256": ctx.dataset.sha256,
        "cohort_id": (ctx.task.extra.get("dataset") or {}).get("cohort_id"),
        "cohort_extractions_sha256": ctx.extractions.sha256,
        "cv_split_sha256": ctx.cv_split_sha256,
        "encoder_ids": list(args.encoder_ids),
        "partition": args.partition,
        "n_slides": summary["n_slides"],
        "n_ok": summary["n_ok"],
        "n_missing": n_missing,
        "n_misaligned": n_misaligned,
        "ok": summary["n_ok"] == summary["n_slides"],
        "seconds": round(time.perf_counter() - started, 1),
    }
    for payload, what in ((registry, "cohort features registry"), (failures, "failures.json"), (report, "verify report")):
        _public_or_exit3(payload, what)  # every scan before the first byte is written

    try:
        features_sha = cohort_batch.write_cohort_features(registry, ctx.features_out)
    except PrivacyLeakError as exc:
        raise CliError(EXIT_INTEGRITY, "privacy_leak", f"the cohort features registry holds an identifier and was not written: {exc}") from None
    failures_path = (ctx.report_path.parent if ctx.report_path is not None else ctx.features_out.parent) / "failures.json"
    _write_json_atomic(failures_path, failures)  # written even when empty
    if ctx.report_path is not None:
        report["features_sha256"] = features_sha
        _write_json_atomic(ctx.report_path, report)
    print(f"Verified: {report['n_ok']}/{report['n_slides']} slides complete for {len(args.encoder_ids)} encoder(s).")
    resolved = {"processed": ctx.processed, "weights": ctx.weights, "features_out": ctx.features_out,
                "failures": failures_path}
    if ctx.report_path is not None:
        resolved["report"] = ctx.report_path
    print(json.dumps({
        "task_id": ctx.task.task_id,
        "honesty_level": "REAL-VERIFIED" if ctx.real else "SYNTHETIC-TESTED",
        "mode": "verify_only",
        "partition": args.partition,
        "n_slides": report["n_slides"], "n_ok": report["n_ok"], "n_missing": n_missing, "n_misaligned": n_misaligned,
        "features_sha256": features_sha,
        "resolved_paths": resolved_paths_summary(**resolved),
    }, sort_keys=True))
    if report["ok"]:
        return EXIT_OK
    raise CliError(
        EXIT_MISSING_FEATURES, "missing_features",
        f"{report['n_slides'] - report['n_ok']} of {report['n_slides']} slides lack a complete, aligned cache set",
        reason="missing" if n_missing else "misaligned", n_missing=n_missing, n_misaligned=n_misaligned,
    )


# --------------------------------------------------------------------------- run
def _run(args: argparse.Namespace) -> int:
    if args.preflight:
        return _preflight(args)
    ctx = _load_context(args)
    if args.verify_only:
        return _run_verify_only(ctx, args)
    if ctx.trial_of is not None:
        return _run_worker_trial(ctx, args)
    gpu_idle = _gpu_idle_snapshot() if ctx.benchmark_out is not None else None  # before the lease (D-08)
    passed = _extract_rows(ctx, args, ctx.samples, ctx.roles)
    rows, session = passed.rows, passed.session

    summary_session = session.summary()
    report = {
        "schema": cohort_batch.PREPARE_REPORT_SCHEMA,
        "task_id": ctx.task.task_id,
        "dataset_sha256": ctx.dataset.sha256,
        "label_csv_sha256": ctx.dataset.sha256,
        "cohort_id": (ctx.task.extra.get("dataset") or {}).get("cohort_id"),
        "encoder_id": args.encoder_id,
        "encoder_ids": list(args.encoder_ids),
        "patch_config": _report_patch_config(args),
        "tissue_config_key": passed.tissue_cfg.cache_key(),
        "partition": args.partition,
        "device": passed.device.to_dict(),
        "gpu_session": summary_session,
        "paths": {
            "data": relative_to_repo(ctx.data_dir),
            "processed": relative_to_repo(ctx.processed),
            "weights": relative_to_repo(ctx.weights),
            "lock": relative_to_repo(gpu_lock_path()),
        },
        "lease": _lease_block(session, passed.hold_s),
        "ollama_unload": summary_session["unload"],
        "seconds": passed.seconds,
        "memory": passed.memory,
        "ok": sum(r["status"] == "ok" for r in rows),
        "failed": sum(r["status"] == "failed" for r in rows),
        "slides": rows,
    }
    if ctx.extractions is not None:
        report["cohort_extractions_sha256"] = ctx.extractions.sha256
    if ctx.cv_split_sha256 is not None:
        report["cv_split_sha256"] = ctx.cv_split_sha256
    try:
        cohort_batch.check_prepare_report(_cohort_view(report))
    except (PrivacyLeakError, PathLeakError) as exc:
        raise CliError(EXIT_LEAK, "report_leak", f"the prepare report holds an identifier and was not written: {exc}") from None
    report_sha = None
    if ctx.report_path is not None:
        report_sha = hashlib.sha256(_write_json_atomic(ctx.report_path, report)).hexdigest()
    if ctx.run_dir is not None and report_sha is not None:
        _write_prepare_manifest(ctx, report, report_sha, summary_session)
    extra: dict[str, Any] = {"report": relative_to_repo(ctx.report_path) if ctx.report_path is not None else None,
                             "report_sha256": report_sha}
    if ctx.extractions_out is not None and report["failed"] == 0:
        try:
            registry_sha = cohort_batch.write_cohort_extractions(
                _cohort_view(report), ctx.extractions_out, prepare_report_sha256=report_sha)
        except cohort_batch.CohortExtractionsConflict as exc:
            raise CliError(EXIT_INTEGRITY, "extractions_conflict", str(exc)) from None
        except PrivacyLeakError as exc:
            raise CliError(EXIT_LEAK, "extractions_leak", f"the registry holds an identifier and was not written: {exc}") from None
        except ValueError as exc:
            raise CliError(EXIT_CONFIG, "extractions_out", str(exc)) from None
        extra["extractions"] = relative_to_repo(ctx.extractions_out)
        extra["extractions_sha256"] = registry_sha
    if ctx.benchmark_out is not None and report_sha is not None:
        payload = _pilot_benchmark(ctx, args, report, report_sha, passed.device, gpu_idle)
        _write_benchmark(ctx.benchmark_out, payload)
        extra["benchmark"] = relative_to_repo(ctx.benchmark_out)
        extra["worker_trial_recommended"] = cohort_batch.needs_worker_trial(rows)
    print(f"Done: {report['ok']} ok, {report['failed']} failed in {passed.seconds} s.")
    print(json.dumps(_final_summary(ctx, args, passed, **extra), sort_keys=True))
    return EXIT_OK if report["failed"] == 0 else EXIT_FAILED


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return _run(args)
    except CliError as exc:
        payload = {"error": exc.error, "message": str(exc), "exit_code": exc.code}
        if exc.reason is not None:
            payload["reason"] = exc.reason
        payload.update(exc.extra)
        print(json.dumps(payload), file=sys.stderr)
        return exc.code
    except GpuBusyError as exc:  # never fall back to CPU (D-46, XR-12)
        print(json.dumps({"error": "gpu_busy", "reason": exc.reason, "message": str(exc)}), file=sys.stderr)
        return EXIT_GPU_BUSY


def _float(v):
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


if __name__ == "__main__":
    sys.exit(main())
