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

Exit codes (shared D-05 table): 0 ok, 1 at least one slide failed, 2 usage / config, 5 ``gpu_busy``.
"""

from __future__ import annotations

import argparse
import csv
import functools
import hashlib
import json
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from typing import Any

from wsi_ai.datasets import cohort_batch
from wsi_ai.datasets.cohort_io import COHORT_DIR
from wsi_ai.datasets.tcga_nsclc import PATCH_DEFINITION
from wsi_ai.evaluation.cv_analysis import scan_run_dir
from wsi_ai.evaluation.run_manifest import RunManifestError, write_run_manifest
from wsi_ai.features.encoder import EncoderConfig, load_encoder
from wsi_ai.features.encoder_specs import (
    DEFAULT_ENCODER_ID,
    encoder_availability,
    get_encoder_spec,
)
from wsi_ai.features.extractor import FeatureExtractionConfig, extract_features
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
from wsi_ai.runtime.device import resolve_device
from wsi_ai.runtime.gpu_lease import GpuBusyError, GpuLeaseConfigError, read_holder
from wsi_ai.runtime.gpu_session import (
    GPU_BUSY_EXIT_CODE,
    add_gpu_lease_arguments,
    gpu_session,
    validate_lease_mode,
)
from wsi_ai.runtime.paths import (
    RUN_ID_PATTERN,
    PathConfigError,
    PathLeakError,
    encoder_weights_dir,
    experiments_runs_dir,
    gpu_lock_path,
    raw_data_dir,
    relative_to_repo,
    repo_root,
    resolved_paths_summary,
)
from wsi_ai.slide_identity import compute_slide_id, slide_file_version
from wsi_ai.tasks.labels import LabelValidationError, load_labeled_dataset
from wsi_ai.tasks.task_config import TaskConfigError, load_task_config

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_CONFIG = 2
EXIT_INTEGRITY = 3
EXIT_LEAK = 4
EXIT_GPU_BUSY = GPU_BUSY_EXIT_CODE

#: ``split`` values of a development row; ``partition`` of a report row is ``dev`` / ``test`` / ``None``.
DEV_SPLITS = ("train", "val")


class CliError(Exception):
    """A tabled failure: one JSON object on stderr and ``code`` as the exit status."""

    def __init__(self, code: int, error: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.error = error


# --------------------------------------------------------------------------- Phase 2 manifest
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
        thumb = read_thumbnail(osr, tissue_cfg.thumbnail_max_dimension)
    finally:
        osr.close()
    mask = detect_tissue(thumb, width, height, tissue_cfg)
    mask_id = compute_mask_id(slide_id, version, tissue_cfg.cache_key())
    # Same geometry resolution as the backend: the ID gains the tolerance only
    # when it changed the footprint, so both paths name the same extraction (D-13).
    resolution = resolve_level0_footprint(patch_cfg, mpp_x, mpp_y, downsamples)
    extraction_id = compute_extraction_id(
        slide_id, patch_cfg, None, mask_id,
        mpp_tolerance_applied=resolution.mpp_tolerance_applied,
    )
    out_dir = processed_dir / slide_id / extraction_id
    try:
        existing = load_patch_manifest(out_dir)
        if existing.slide_version == version:
            return existing, True
    except PatchManifestError:
        pass
    grid = generate_patch_grid(PatchGridConfig(extraction=patch_cfg), width, height, downsamples,
                               slide_mpp_x=mpp_x, slide_mpp_y=mpp_y, tissue_mask=mask)
    write_patch_manifest(out_dir, slide_id=slide_id, slide_version=version, slide_width=width,
                         slide_height=height, extraction_id=extraction_id, tissue_mask_id=mask_id,
                         config=patch_cfg, result=grid)
    return load_patch_manifest(out_dir), False


# --------------------------------------------------------------------------- arguments
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--task-config", required=True, type=Path)
    ap.add_argument("--data-dir", type=Path, default=None, help="default: raw_data_dir()")
    ap.add_argument("--processed-dir", type=Path, default=None, help="default: processed_dir()")
    ap.add_argument("--weights-dir", type=Path, default=None, help="default: encoder_weights_dir()")
    ap.add_argument("--encoder-id", default=DEFAULT_ENCODER_ID)
    res = ap.add_mutually_exclusive_group(required=True)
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
    ap.add_argument("--device", default="auto")
    ap.add_argument("--precision", default="auto")
    ap.add_argument("--batch-size", type=int, default=32)
    ap.add_argument("--num-workers", type=int, default=2)
    ap.add_argument("--allow-cpu", action="store_true",
                    help="accept --device auto resolving to the CPU (otherwise exit 2); --device cpu is always allowed")
    ap.add_argument("--preflight", action="store_true",
                    help="print PASS/FAIL lines per item and exit 0 or 2; never initialises CUDA, never writes")
    ap.add_argument("--report", type=Path, default=None, help="write the prepare-report/1.0 JSON here")
    add_gpu_lease_arguments(ap, default_min_free_gib=2.0)
    return ap


def _resolve(value: Path) -> Path:
    """A relative argument resolves against the repository root, never the working directory (R-25)."""
    path = Path(value)
    return path if path.is_absolute() else repo_root() / path


def _validate_flags(args: argparse.Namespace) -> None:
    if args.min_patches < 1:
        raise CliError(EXIT_CONFIG, "config", "--min-patches must be at least 1")
    if args.limit is not None and args.limit < 1:
        raise CliError(EXIT_CONFIG, "config", "--limit must be at least 1")
    if args.mpp_tolerance < 0 or args.mpp_tolerance > 0.10:
        raise CliError(EXIT_CONFIG, "config", "--mpp-tolerance must lie in [0, 0.10]")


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


def process_slide(
    sample: Any,
    *,
    dataset: Any,
    args: argparse.Namespace,
    data_dir: Path,
    processed_dir: Path,
    patch_cfg: PatchExtractionConfig,
    tissue_cfg: TissueDetectionConfig,
    encoder: Any,
    extract_cfg: FeatureExtractionConfig,
    qc: dict[str, str] | None,
) -> dict[str, Any]:
    """One report row (D-05). Any failure becomes ``status "failed"`` with its D-07 code; nothing is raised."""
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
        outcome = extract_features(slide_path=slide_path, current_slide_version=slide_file_version(slide_path),
                                   manifest=manifest, encoder=encoder, processed_dir=processed_dir,
                                   config=extract_cfg)
        runtime = outcome.entry.manifest.get("runtime") or {}
        row["feature_id"] = outcome.entry.feature_id
        row["feature_cache_hit"] = outcome.cache_hit
        row["from_cache"] = bool(manifest_reused and outcome.cache_hit)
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
    if real and not preflight:  # preflight reports the same mismatch as a FAIL line instead
        _assert_patch_definition(args)
    run_dir = None if preflight or report_path is None else _run_dir_of(report_path)
    qc_rows: list[dict[str, str]] = []
    qc_path = _resolve(args.qc_csv) if args.qc_csv is not None else None
    if qc_path is None and real:
        qc_path = data_dir / COHORT_DIR / "qc" / "slides_qc.csv"
    if qc_path is not None and (args.qc_csv is not None or qc_path.is_file()):
        qc_rows = _read_qc_rows(qc_path)
    samples = _select_samples(args, dataset)
    return SimpleNamespace(
        task=task, task_path=task_path, dataset=dataset, real=real, data_dir=data_dir, processed=processed,
        weights=weights, report_path=report_path, run_dir=run_dir, qc_rows=qc_rows, qc_by_id={r.get("slide_id", ""): r for r in qc_rows},
        samples=samples,
    )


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
        try:
            info = encoder_availability(get_encoder_spec(args.encoder_id), ctx.weights)
            item(bool(info["available"]), f"encoder weights installed ({args.encoder_id})")
        except (KeyError, ValueError):
            item(False, f"encoder weights installed ({args.encoder_id}): unknown encoder id")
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


def _run(args: argparse.Namespace) -> int:
    if args.preflight:
        return _preflight(args)
    ctx = _load_context(args)
    patch_cfg = _build_patch_config(args)
    tissue_cfg = TissueDetectionConfig()
    extract_cfg = FeatureExtractionConfig(batch_size=args.batch_size, num_workers=args.num_workers,
                                          device=args.device, precision=args.precision)
    total = len(ctx.samples)
    rows: list[dict[str, Any]] = []
    started = time.perf_counter()
    hold_start = started
    with gpu_session(
        device=args.device, mode=args.gpu_lease, holder_kind="cli",
        holder_id=f"prepare_features:{os.getpid()}", purpose="batch_features",
        wait_s=args.lease_wait_s, ollama_host=args.ollama_host,
        min_free_bytes=int(args.min_free_vram_gib * 1024**3),
    ) as session:
        hold_start = time.perf_counter()
        device = resolve_device(args.device)
        if device.fallback_reason:
            if not args.allow_cpu:  # never a silent CPU fallback (D-06, T-07-32)
                raise CliError(
                    EXIT_CONFIG, "cpu_fallback_refused",
                    f"--device {args.device} resolved to the CPU ({device.fallback_reason}); "
                    "pass --allow-cpu to accept a slow CPU run or choose --device cpu explicitly",
                )
            print(f"NOTE: device={args.device} fell back to CPU ({device.fallback_reason}); extraction will be slow.")
        encoder = load_encoder(EncoderConfig(args.encoder_id, ctx.weights), device)
        for i, sample in enumerate(ctx.samples, start=1):
            row = process_slide(
                sample, dataset=ctx.dataset, args=args, data_dir=ctx.data_dir, processed_dir=ctx.processed,
                patch_cfg=patch_cfg, tissue_cfg=tissue_cfg, encoder=encoder, extract_cfg=extract_cfg,
                qc=ctx.qc_by_id.get(sample.slide_id),
            )
            rows.append(row)
            outcome = f"ok ({row['patch_count']} patches)" if row["status"] == "ok" else f"failed ({row['error_code']})"
            print(f"[{i}/{total}] {sample.slide_id}: {outcome}")
            if session.lease is not None:
                session.lease.update_holder(progress={"done": i, "total": total})
        hold_s = time.perf_counter() - hold_start
    seconds = round(time.perf_counter() - started, 1)

    summary_session = session.summary()
    report = {
        "schema": cohort_batch.PREPARE_REPORT_SCHEMA,
        "task_id": ctx.task.task_id,
        "dataset_sha256": ctx.dataset.sha256,
        "label_csv_sha256": ctx.dataset.sha256,
        "cohort_id": (ctx.task.extra.get("dataset") or {}).get("cohort_id"),
        "encoder_id": args.encoder_id,
        "patch_config": _report_patch_config(args),
        "tissue_config_key": tissue_cfg.cache_key(),
        "partition": args.partition,
        "device": device.to_dict(),
        "gpu_session": summary_session,
        "paths": {
            "data": relative_to_repo(ctx.data_dir),
            "processed": relative_to_repo(ctx.processed),
            "weights": relative_to_repo(ctx.weights),
            "lock": relative_to_repo(gpu_lock_path()),
        },
        "lease": _lease_block(session, hold_s),
        "ollama_unload": summary_session["unload"],
        "seconds": seconds,
        "ok": sum(r["status"] == "ok" for r in rows),
        "failed": sum(r["status"] == "failed" for r in rows),
        "slides": rows,
    }
    try:
        cohort_batch.check_prepare_report({**report, "rows": rows})
    except (PrivacyLeakError, PathLeakError) as exc:
        raise CliError(EXIT_LEAK, "report_leak", f"the prepare report holds an identifier and was not written: {exc}") from None
    report_sha = None
    if ctx.report_path is not None:
        report_sha = hashlib.sha256(_write_json_atomic(ctx.report_path, report)).hexdigest()
    if ctx.run_dir is not None and report_sha is not None:
        _write_prepare_manifest(ctx, report, report_sha, summary_session)
    print(f"Done: {report['ok']} ok, {report['failed']} failed in {seconds} s.")
    codes: dict[str, int] = {}
    for r in rows:
        if r["error_code"]:
            codes[r["error_code"]] = codes.get(r["error_code"], 0) + 1
    final = {
        "task_id": ctx.task.task_id,
        "honesty_level": "REAL-VERIFIED" if ctx.real else "SYNTHETIC-TESTED",
        "partition": args.partition,
        "n_selected": total,
        "ok": report["ok"],
        "failed": report["failed"],
        "error_codes": codes,
        "seconds": seconds,
        "report": relative_to_repo(ctx.report_path) if ctx.report_path is not None else None,
        "report_sha256": report_sha,
        "resolved_paths": resolved_paths_summary(
            data=ctx.data_dir, processed=ctx.processed, weights=ctx.weights, gpu_lock=gpu_lock_path(),
            **({"report": ctx.report_path} if ctx.report_path is not None else {}),
        ),
    }
    print(json.dumps(final, sort_keys=True))
    return EXIT_OK if report["failed"] == 0 else EXIT_FAILED


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return _run(args)
    except CliError as exc:
        print(json.dumps({"error": exc.error, "message": str(exc), "exit_code": exc.code}), file=sys.stderr)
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
