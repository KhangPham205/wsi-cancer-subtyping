"""Measure feature-extraction performance on a real slide + manifest.

Two modes:

* **legacy** (no ``--multi``): the Phase 3 single-encoder report, written to ``perf_results/``.
  Reports (all measured, nothing estimated):
    * patch read throughput (DataLoader only) per worker count
    * read + encode throughput per device / precision / batch size (subset)
    * one full cold extraction (runtime metadata, peak VRAM/RSS, cache size)
    * cache-hit lookup time
    * MIL (ABMIL) forward latency on the resulting bag (random-init model:
      latency only, the output is not a prediction)

* **--multi** (Phase 8, 08 D-40/D-41): the read-once multi-encoder benchmark of one explicit slide
  (the CMU-1 file or any ad hoc slide).  The slide is read once per pass and every requested encoder
  consumes the same raw uint8 batches through the production path (``extract_features_multi``).
  Measured: raw read throughput per worker count, each single encoder, the dual pair and the full set per
  batch size / worker count, a cold multi extraction plus its cache-hit time, precision parity (fp32 vs
  the effective precision) and the resnet identity/cosine parity.  Every read and config entry carries the
  D-49 process-tree memory summary.

  The result is written **only** through ``multi_encoder_benchmark.write_benchmark_artifacts``: role labels
  and aggregates in the committed JSON, the internal ids in a git-ignored sidecar.  A privacy finding exits
  3 and writes nothing; a synthetic-tested measurement is refused in ``experiments/benchmarks/`` (exit 2).

Example (CMU-1, run from the repository root)::

    python experiments/benchmarks/benchmark_feature_extraction.py \\
        --slide data/raw/CMU-1.svs --manifest data/processed/<slide_id>/<extraction_id> \\
        --weights-dir data/models/encoders --multi --device cuda --gpu-lease on \\
        --encoder-id resnet50_trunc_imagenet --encoder-id convnextv2_tiny_in22k_imagenet \\
        --encoder-id swin_tiny_in22k_imagenet \\
        --output experiments/benchmarks/phase8_multi_encoder_cmu1.json

The cold extraction writes into ``--processed-dir`` (a temporary directory by default) so benchmarking never
touches the application's feature cache.  Exit codes follow the shared table (08 D-50): 0 ok, 2 usage /
config / precondition, 3 integrity (privacy finding, ``feature_id_mismatch``), 5 ``gpu_busy`` (never a CPU
run), 6 missing features; 4, 7 and 8 never occur.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import torch
from torch.utils.data import DataLoader
from wsi_ai.datasets.tiff_header import classify_magnification, parse_aperio_description
from wsi_ai.features.encoder import EncoderConfig, EncoderUnavailableError, load_encoder, preprocess_uint8_batch
from wsi_ai.features.encoder_specs import (
    DEFAULT_ENCODER_ID,
    UnknownEncoderError,
    encoder_availability,
    get_encoder_spec,
)
from wsi_ai.features.extractor import (
    FeatureExtractionConfig,
    build_feature_identity,
    effective_precision,
    extract_features,
    extract_features_multi,
    software_versions,
)
from wsi_ai.features.feature_store import find_feature_cache
from wsi_ai.features.multi_encoder_benchmark import (
    BENCHMARK_SCHEMA,
    DUAL_ENCODERS,
    BenchmarkArtifactError,
    build_ids_sidecar,
    sidecar_dir,
    write_benchmark_artifacts,
)
from wsi_ai.features.patch_dataset import ManifestPatchDataset
from wsi_ai.imaging.patch_manifest import PatchManifestError, load_patch_manifest
from wsi_ai.models.abmil import ABMIL, ABMILConfig
from wsi_ai.runtime.device import (
    DeviceUnavailableError,
    PrecisionError,
    release_cuda_memory,
    resolve_device,
    resolve_precision,
)
from wsi_ai.runtime.gpu_lease import GpuBusyError, GpuLeaseConfigError
from wsi_ai.runtime.gpu_session import (
    GPU_BUSY_EXIT_CODE,
    add_gpu_lease_arguments,
    gpu_session,
    validate_lease_mode,
)
from wsi_ai.runtime.memory import ProcessTreeMemorySampler
from wsi_ai.runtime.paths import (
    PathConfigError,
    encoder_weights_dir,
    gpu_lock_path,
    repo_root,
    resolved_paths_summary,
)
from wsi_ai.slide_identity import slide_file_version

#: Exit codes of ``--multi`` (the shared 07 D-05 / 08 D-50 table; 4, 7 and 8 never occur).
EXIT_OK = 0
EXIT_USAGE = 2
EXIT_INTEGRITY = 3
EXIT_MISSING_FEATURES = 6

LEGACY_OUTPUT = repo_root() / "perf_results" / "phase3_feature_extraction.json"
MULTI_DEFAULT_OUTPUT_NAME = "phase8_multi_encoder_cmu1.json"
CMU1_ROLE = "cmu1"
SAMPLER_INTERVAL_S = 0.5
PARITY_PASS_MIN_COS = 0.999
_FEATURE_ID = re.compile(r"^feat_[0-9a-f]{16}$")

#: The VISION 7.1 research numbers, identical to the ``comparison_to_research`` block of the shape fixture.
COMPARISON_TO_RESEARCH = {
    "source": "VISION 7.1",
    "patches_per_second": {
        "resnet50_trunc_imagenet": 529,
        "convnextv2_tiny_in22k_imagenet": 256,
        "swin_tiny_in22k_imagenet": 367,
        "dual": [140, 151],
        "triple": [117, 118],
    },
}


class BenchmarkExit(Exception):
    """A designed stop of ``--multi``: a shared-table exit code and one machine-readable stderr JSON."""

    def __init__(self, code: int, error: str, message: str, *, reason: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.error = error
        self.reason = reason or error
        self.message = message


def _emit_error(exc: BenchmarkExit) -> int:
    print(json.dumps({"error": exc.error, "reason": exc.reason, "message": exc.message}), file=sys.stderr)
    return exc.code


# --------------------------------------------------------------------------- legacy measurement helpers
def read_throughput(slide, manifest, pre, n, workers, batch_size=32):
    ds = ManifestPatchDataset(slide, manifest, pre, indices=range(min(n, manifest.patch_count)))
    kw = {"batch_size": batch_size, "num_workers": workers, "shuffle": False}
    if workers:
        kw["prefetch_factor"] = 2
    t0 = time.perf_counter()
    count = sum(len(rows) for _, rows in DataLoader(ds, **kw))
    dt = time.perf_counter() - t0
    ds.close()
    return {"num_workers": workers, "patches": count, "seconds": round(dt, 3), "patches_per_second": round(count / dt, 1)}


def encode_throughput(slide, manifest, weights_dir, device, precision, batch_size, workers, n):
    resolved = resolve_device(device)
    encoder = load_encoder(EncoderConfig(DEFAULT_ENCODER_ID, weights_dir), resolved)
    autocast, label = resolve_precision(precision, resolved)
    ds = ManifestPatchDataset(slide, manifest, encoder.preprocessing, indices=range(min(n, manifest.patch_count)))
    kw = {"batch_size": batch_size, "num_workers": workers, "shuffle": False, "pin_memory": resolved.is_cuda}
    if workers:
        kw["prefetch_factor"] = 2
    if resolved.is_cuda:
        torch.cuda.reset_peak_memory_stats()
    # Warm-up batch (cuDNN autotune / lazy init) excluded from timing.
    warm = next(iter(DataLoader(ds, batch_size=batch_size)))[0]
    encoder.encode_batch(warm, autocast)
    if resolved.is_cuda:
        torch.cuda.synchronize()
    t0 = time.perf_counter()
    count = 0
    for images, rows in DataLoader(ds, **kw):
        encoder.encode_batch(images, autocast).cpu()
        count += len(rows)
    if resolved.is_cuda:
        torch.cuda.synchronize()
    dt = time.perf_counter() - t0
    out = {
        "device": resolved.device, "device_name": resolved.name, "precision": label,
        "batch_size": batch_size, "num_workers": workers, "patches": count,
        "seconds": round(dt, 3), "patches_per_second": round(count / dt, 1),
        "peak_gpu_memory_allocated_mb": round(torch.cuda.max_memory_allocated() / 2**20, 1) if resolved.is_cuda else None,
    }
    ds.close()
    del encoder
    release_cuda_memory()
    return out


# --------------------------------------------------------------------------- --multi: host, gpu and slide facts
def _rate(count: int, seconds: float) -> float:
    return round(count / max(seconds, 1e-9), 2)


def gpu_idle_snapshot() -> dict[str, int | None]:
    """One ``nvidia-smi`` reading (fixed argv, no shell, 10 s timeout): numbers only, ``None`` fields on failure."""
    snapshot: dict[str, int | None] = {
        "memory_used_mib": None, "memory_total_mib": None, "utilisation_percent": None, "temperature_c": None,
    }
    try:
        proc = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used,memory.total,utilization.gpu,temperature.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10, check=False,
        )
        used, total, util, temp = (int(float(v.strip())) for v in proc.stdout.strip().splitlines()[0].split(","))
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return snapshot
    return {"memory_used_mib": used, "memory_total_mib": total, "utilisation_percent": util, "temperature_c": temp}


def gpu_memory_used_mib() -> int | None:
    """``nvidia-smi memory.used`` of the first GPU in MiB (the D-49 sampler's ``gpu_probe``); ``None`` on failure."""
    try:
        proc = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5, check=False,
        )
        return int(float(proc.stdout.strip().splitlines()[0].strip()))
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def host_block(device: Any) -> dict[str, Any]:
    """CPU, RAM and (CUDA runs only) GPU of the host; no hostname, no user, no path."""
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


def _float_or_none(value: object) -> float | None:
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


def slide_block(slide_path: Path) -> dict[str, Any]:
    """``{mpp_x, mag_class, objective_power, compression}`` of the slide file: facts, never its name or path."""
    mpp_x = objective = None
    compression = "unknown"
    try:
        import openslide

        osr = openslide.OpenSlide(str(slide_path))
        try:
            props = osr.properties
            mpp_x = _float_or_none(props.get(openslide.PROPERTY_NAME_MPP_X))
            objective = _float_or_none(props.get(openslide.PROPERTY_NAME_OBJECTIVE_POWER))
            compression = parse_aperio_description(props.get("tiff.ImageDescription")).compression or "unknown"
        finally:
            osr.close()
    except Exception:  # noqa: BLE001 - unreadable properties are reported as unknown, never as a crash
        pass
    return {
        "mpp_x": mpp_x,
        "mag_class": classify_magnification(mpp_x),
        "objective_power": objective,
        "compression": compression,
    }


def main_process_peak_rss_mib() -> float | None:
    """Lifetime peak RSS of this process (``ru_maxrss``): it never decreases, so a later entry is a running maximum."""
    try:
        import resource

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss  # KiB on Linux
    except (ImportError, OSError, ValueError):
        return None
    return round(peak / 1024.0, 1)


# --------------------------------------------------------------------------- --multi: argument handling
def _resolve(path: Path | str) -> Path:
    """Relative paths resolve against the repository root, never the CWD (D-46)."""
    p = Path(path)
    return p if p.is_absolute() else repo_root() / p


def _int_list(text: str, flag: str, *, minimum: int) -> list[int]:
    try:
        values = [int(v) for v in text.split(",") if v.strip()]
    except ValueError:
        raise BenchmarkExit(EXIT_USAGE, "usage", f"{flag} must be a comma-separated list of integers") from None
    if not values or any(v < minimum for v in values) or len(set(values)) != len(values):
        raise BenchmarkExit(EXIT_USAGE, "usage", f"{flag} needs distinct integers >= {minimum}")
    return values


def _expect_ids(items: list[str] | None, encoder_ids: list[str]) -> dict[str, str]:
    expected: dict[str, str] = {}
    for item in items or []:
        name, sep, value = item.partition("=")
        if not sep or name not in encoder_ids or not _FEATURE_ID.fullmatch(value) or name in expected:
            raise BenchmarkExit(
                EXIT_USAGE, "usage",
                "--expect-feature-id must be ENCODER_ID=feat_<16 hex> for a requested encoder, once per encoder",
            )
        expected[name] = value
    return expected


def _check_slide_flags(args: argparse.Namespace) -> None:
    """Both mode flags or neither is an error; ``--auto-select`` arrives with plan 08-15 (exit 2 until then)."""
    if args.slide is None and args.manifest is None:
        raise BenchmarkExit(
            EXIT_USAGE, "usage", "a slide source is required: give --slide together with --manifest",
            reason="no_slide_mode",
        )
    if args.manifest is None:
        raise BenchmarkExit(EXIT_USAGE, "usage", "--slide needs --manifest: give both together",
                            reason="slide_without_manifest")
    if args.slide is None:
        raise BenchmarkExit(EXIT_USAGE, "usage", "--manifest needs --slide: give both together",
                            reason="manifest_without_slide")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--slide", type=Path, default=None)
    ap.add_argument("--manifest", type=Path, default=None, help="Phase 2 extraction directory")
    ap.add_argument("--weights-dir", type=Path, default=None, help="default: wsi_ai.runtime.paths.encoder_weights_dir()")
    ap.add_argument("--processed-dir", type=Path, default=None)
    ap.add_argument("--subset", type=int, default=768, help="patches per throughput configuration")
    ap.add_argument("--cpu-subset", type=int, default=128)
    ap.add_argument("--output", type=Path, default=LEGACY_OUTPUT,
                    help="legacy: perf_results/phase3_feature_extraction.json; --multi: "
                         "experiments/benchmarks/phase8_multi_encoder_cmu1.json")
    ap.add_argument("--skip-full", action="store_true", help="skip the full cold extraction (legacy mode)")
    ap.add_argument("--device", default="auto",
                    help="legacy: device class used for the GPU lease decision only (the benchmark measures "
                         "cuda and cpu configurations itself); --multi: the device the encoders run on")
    # --- Phase 8 (--multi)
    ap.add_argument("--multi", action="store_true", help="Phase 8 read-once multi-encoder benchmark (D-40)")
    ap.add_argument("--encoder-id", action="append", default=None,
                    help=f"repeatable; default {DEFAULT_ENCODER_ID}")
    ap.add_argument("--batch-sizes", default="32", help="--multi: comma-separated batch sizes (default 32)")
    ap.add_argument("--num-workers-list", default="2",
                    help="--multi: comma-separated DataLoader worker counts of the config runs (default 2)")
    ap.add_argument("--read-workers", default="0,2,4", help="--multi: worker counts of the raw read throughput")
    ap.add_argument("--expect-feature-id", action="append", default=None, metavar="ENC=feat_...",
                    help="--multi: assert the extracted feature id of an encoder is unchanged (repeatable)")
    ap.add_argument("--compare-cache", type=Path, default=None,
                    help="--multi: processed dir holding an existing resnet cache to compare cosines with")
    ap.add_argument("--thermal-minutes", type=float, default=0.0,
                    help="--multi: thermal loop length; only 0 is accepted until plan 08-15")
    ap.add_argument("--precision-rows", type=int, default=256, help="--multi: seeded rows of the precision parity")
    add_gpu_lease_arguments(ap, default_min_free_gib=2.0)
    ap.set_defaults(gpu_lease="on")
    return ap


def _prepare_multi(args: argparse.Namespace) -> SimpleNamespace:
    """Validate the ``--multi`` arguments, resolve paths and load the manifest (torch-free, before any GPU use)."""
    encoder_ids = list(args.encoder_id) if args.encoder_id else [DEFAULT_ENCODER_ID]
    if len(set(encoder_ids)) != len(encoder_ids):
        raise BenchmarkExit(EXIT_USAGE, "usage", "duplicate --encoder-id", reason="duplicate_encoder_id")
    for encoder_id in encoder_ids:
        try:
            get_encoder_spec(encoder_id)
        except UnknownEncoderError:
            raise BenchmarkExit(EXIT_USAGE, "usage", f"unknown encoder id: {encoder_id}", reason="unknown_encoder") from None
    if args.thermal_minutes != 0:
        raise BenchmarkExit(EXIT_USAGE, "usage", "--thermal-minutes is not available yet (plan 08-15); use 0",
                            reason="thermal_not_available")
    if args.subset < 1 or args.precision_rows < 1:
        raise BenchmarkExit(EXIT_USAGE, "usage", "--subset and --precision-rows must be >= 1")
    batch_sizes = _int_list(args.batch_sizes, "--batch-sizes", minimum=1)
    workers_list = _int_list(args.num_workers_list, "--num-workers-list", minimum=0)
    read_workers = _int_list(args.read_workers, "--read-workers", minimum=0)
    expected = _expect_ids(args.expect_feature_id, encoder_ids)
    if args.compare_cache is not None and DEFAULT_ENCODER_ID not in encoder_ids:
        raise BenchmarkExit(EXIT_USAGE, "usage", f"--compare-cache compares the {DEFAULT_ENCODER_ID} rows: "
                            "request that encoder with --encoder-id", reason="compare_cache_needs_resnet")
    try:
        weights_dir = _resolve(args.weights_dir) if args.weights_dir is not None else encoder_weights_dir()
        gpu_lock_path()  # a relative WSI_JOBS_DIR is refused here, before anything is taken (R-42)
    except PathConfigError as exc:
        raise BenchmarkExit(EXIT_USAGE, "config", str(exc)) from None
    slide = _resolve(args.slide)
    manifest_dir = _resolve(args.manifest)
    if not slide.is_file():
        raise BenchmarkExit(EXIT_USAGE, "precondition_missing", "the --slide file does not exist")
    try:
        manifest = load_patch_manifest(manifest_dir)
    except (PatchManifestError, OSError, KeyError):
        raise BenchmarkExit(EXIT_USAGE, "precondition_missing", "the --manifest directory is not a readable "
                            "Phase 2 extraction") from None
    output = _resolve(args.output) if args.output != LEGACY_OUTPUT else (
        repo_root() / "experiments" / "benchmarks" / MULTI_DEFAULT_OUTPUT_NAME
    )
    return SimpleNamespace(
        slide=slide, manifest=manifest, weights_dir=weights_dir, output=output, encoder_ids=encoder_ids,
        batch_sizes=batch_sizes, workers_list=workers_list, read_workers=read_workers, expected=expected,
        compare_cache=_resolve(args.compare_cache) if args.compare_cache is not None else None,
        processed_dir=_resolve(args.processed_dir) if args.processed_dir is not None else None,
        slide_facts=slide_block(slide),
    )


# --------------------------------------------------------------------------- --multi: measurements
def _loader_kwargs(batch_size: int, num_workers: int, pin_memory: bool) -> dict[str, Any]:
    kw: dict[str, Any] = {"batch_size": batch_size, "num_workers": num_workers, "shuffle": False,
                          "pin_memory": pin_memory, "drop_last": False}
    if num_workers:
        kw["prefetch_factor"] = 2
    return kw


def measure_read_throughput(plan: SimpleNamespace, subset: int, num_workers: int, gpu_probe) -> dict[str, Any]:
    """Raw uint8 read throughput of the first ``subset`` rows at one worker count, inside the D-49 sampler."""
    count_rows = min(subset, plan.manifest.patch_count)
    ds = ManifestPatchDataset(plan.slide, plan.manifest, raw=True, indices=range(count_rows))
    try:
        with ProcessTreeMemorySampler(SAMPLER_INTERVAL_S, gpu_probe=gpu_probe) as sampler:
            t0 = time.perf_counter()
            count = sum(len(rows) for _, rows in DataLoader(ds, **_loader_kwargs(32, num_workers, False)))
            seconds = time.perf_counter() - t0
    finally:
        ds.close()
    return {
        "num_workers": num_workers, "patches": count, "seconds": round(seconds, 3),
        "patches_per_second": _rate(count, seconds), "cold": False, "memory": sampler.summary(),
    }


def config_groups(encoder_ids: list[str]) -> list[list[str]]:
    """Each single encoder, the dual pair (both new ids requested) and the full set, without duplicates."""
    groups: list[list[str]] = [[eid] for eid in encoder_ids]
    dual = [eid for eid in encoder_ids if eid in DUAL_ENCODERS]
    if len(dual) == len(DUAL_ENCODERS):
        groups.append(dual)
    if len(encoder_ids) > 1 and encoder_ids not in groups:
        groups.append(list(encoder_ids))
    return groups


def measure_config(
    plan: SimpleNamespace, encoders: list[Any], *, batch_size: int, num_workers: int, subset: int,
    args_device: str, gpu_probe,
) -> dict[str, Any]:
    """Time one raw-loader pass of ``subset`` rows for a group of encoders, exactly as the production pass does.

    Each batch is moved to the device once, preprocessed once per preprocessing fingerprint and encoded by every
    encoder with its effective precision.  One warm-up batch is excluded from the timing.
    """
    resolved = encoders[0].resolved_device
    device = encoders[0].device
    use_cuda = resolved.is_cuda
    cfg = FeatureExtractionConfig(batch_size=batch_size, num_workers=num_workers, device=args_device)
    precisions = {i: resolve_precision(effective_precision(enc, cfg), enc.resolved_device)
                  for i, enc in enumerate(encoders)}
    groups: dict[str, list[int]] = {}
    for i, enc in enumerate(encoders):
        groups.setdefault(enc.preprocessing.fingerprint(), []).append(i)
    ds = ManifestPatchDataset(plan.slide, plan.manifest, raw=True,
                              indices=range(min(subset, plan.manifest.patch_count)))
    encode_seconds = [0.0] * len(encoders)

    def one_batch(raw: torch.Tensor, *, timed: bool) -> float:
        prep_total = 0.0
        on_device = raw.to(device, non_blocking=use_cuda)
        for group in groups.values():
            t_prep = time.perf_counter()
            x = preprocess_uint8_batch(on_device, encoders[group[0]].preprocessing)
            if use_cuda:
                torch.cuda.synchronize(device)
            prep_total += time.perf_counter() - t_prep
            for i in group:
                t_enc = time.perf_counter()
                encoders[i].encode_batch(x, precisions[i][0]).cpu()
                if timed:
                    encode_seconds[i] += time.perf_counter() - t_enc
        return prep_total

    try:
        warm = next(iter(DataLoader(ds, batch_size=batch_size)))[0]
        one_batch(warm, timed=False)
        if use_cuda:
            torch.cuda.synchronize(device)
            torch.cuda.reset_peak_memory_stats(device)
        loader = DataLoader(ds, **_loader_kwargs(batch_size, num_workers, use_cuda))
        with ProcessTreeMemorySampler(SAMPLER_INTERVAL_S, gpu_probe=gpu_probe) as sampler:
            count = 0
            read_wait = 0.0
            preprocess = 0.0
            started = time.perf_counter()
            t_wait = started
            for raw, rows in loader:
                read_wait += time.perf_counter() - t_wait
                preprocess += one_batch(raw, timed=True)
                count += int(rows.shape[0])
                t_wait = time.perf_counter()
            if use_cuda:
                torch.cuda.synchronize(device)
            seconds = time.perf_counter() - started
        del loader
    finally:
        ds.close()
    return {
        "encoders": [enc.encoder_id for enc in encoders],
        "batch_size": batch_size,
        "num_workers": num_workers,
        "precision": {enc.encoder_id: precisions[i][1] for i, enc in enumerate(encoders)},
        "patches": count,
        "seconds": round(seconds, 3),
        "patches_per_second": _rate(count, seconds),
        "read_wait_share": round(read_wait / max(seconds, 1e-9), 4),
        "per_encoder_encode_seconds": {enc.encoder_id: round(encode_seconds[i], 3) for i, enc in enumerate(encoders)},
        "preprocess_seconds": round(preprocess, 3),
        "peak_gpu_memory_allocated_mib": round(torch.cuda.max_memory_allocated(device) / 2**20, 1) if use_cuda else None,
        "peak_gpu_memory_reserved_mib": round(torch.cuda.max_memory_reserved(device) / 2**20, 1) if use_cuda else None,
        "main_process_peak_rss_mib": main_process_peak_rss_mib(),
        "memory": sampler.summary(),
        "cold": False,
    }


def _cosines(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Row-wise cosine similarity of two ``[n, d]`` float arrays (float64 accumulation)."""
    a64 = a.astype(np.float64)
    b64 = b.astype(np.float64)
    denom = np.linalg.norm(a64, axis=1) * np.linalg.norm(b64, axis=1)
    return (a64 * b64).sum(axis=1) / np.where(denom == 0.0, np.nan, denom)


def _cosine_summary(cos: np.ndarray) -> tuple[float | None, float | None]:
    """``(min, mean)`` rounded to 6 places, or ``(None, None)`` when any row is non-finite."""
    if cos.size == 0 or not np.all(np.isfinite(cos)):
        return None, None
    return round(float(cos.min()), 6), round(float(cos.mean()), 6)


def measure_precision_parity(plan: SimpleNamespace, encoder: Any, *, rows: int, batch_size: int,
                             args_device: str) -> dict[str, Any]:
    """fp32 vs the effective precision on ``min(rows, patch_count)`` seeded rows (``default_rng(0)``)."""
    count = plan.manifest.patch_count
    n = min(rows, count)
    indices = np.sort(np.random.default_rng(0).choice(count, size=n, replace=False))
    cfg = FeatureExtractionConfig(batch_size=batch_size, device=args_device)
    autocast, label = resolve_precision(effective_precision(encoder, cfg), encoder.resolved_device)
    device = encoder.device
    ds = ManifestPatchDataset(plan.slide, plan.manifest, raw=True, indices=indices)
    reference: list[np.ndarray] = []
    candidate: list[np.ndarray] = []
    try:
        for raw, _rows in DataLoader(ds, batch_size=batch_size, shuffle=False, num_workers=0):
            x = preprocess_uint8_batch(raw.to(device), encoder.preprocessing)
            reference.append(encoder.encode_batch(x, None).cpu().numpy())
            candidate.append(encoder.encode_batch(x, autocast).cpu().numpy())
    finally:
        ds.close()
    cos = _cosines(np.concatenate(reference), np.concatenate(candidate))
    min_cos, mean_cos = _cosine_summary(cos)
    return {
        "rows": int(n), "candidate": label, "min_cos": min_cos, "mean_cos": mean_cos,
        "passes": bool(min_cos is not None and min_cos >= PARITY_PASS_MIN_COS),
    }


def honesty_level(encoders: list[Any], weights_dir: Path) -> str:
    """``REAL-VERIFIED`` only for catalogue encoders whose weights sha256 matches the pin; else ``SYNTHETIC-TESTED``."""
    for encoder in encoders:
        spec = get_encoder_spec(encoder.encoder_id)
        pin = spec.weights_sha256_prefix
        if not pin or not str(encoder.weights_sha256).startswith(pin):
            return "SYNTHETIC-TESTED"
        if not encoder_availability(spec, weights_dir)["available"]:
            return "SYNTHETIC-TESTED"
    return "REAL-VERIFIED"


def _entry_size_mb(directory: Path) -> float:
    return round(sum(p.stat().st_size for p in directory.iterdir() if p.is_file()) / 2**20, 2)


def _log(message: str) -> None:
    print(message, flush=True)


def measure_multi(plan: SimpleNamespace, args: argparse.Namespace, session: Any) -> dict[str, Any]:
    """Everything measured inside the GPU session, in the D-47 order: snapshot, device, host, encoder loads."""
    hold_start = time.perf_counter()
    idle = gpu_idle_snapshot()  # nvidia-smi only: this process has no CUDA context yet
    try:
        resolved = resolve_device(args.device)
    except DeviceUnavailableError as exc:
        raise BenchmarkExit(EXIT_USAGE, "device_unavailable", str(exc)) from None
    if resolved.fallback_reason:
        raise BenchmarkExit(EXIT_USAGE, "cpu_fallback_refused",
                            f"{resolved.fallback_reason}; the benchmark never falls back to the CPU "
                            "(pass --device cpu to benchmark the CPU on purpose)")
    host = host_block(resolved)
    encoders = []
    for encoder_id in plan.encoder_ids:
        try:
            encoders.append(load_encoder(EncoderConfig(encoder_id, plan.weights_dir), resolved))
        except EncoderUnavailableError:
            reason = encoder_availability(get_encoder_spec(encoder_id), plan.weights_dir)["reason"]
            raise BenchmarkExit(EXIT_USAGE, "encoder_unavailable",
                                f"encoder {encoder_id} is not available: {reason or 'it could not be loaded'}") from None
        except PrecisionError as exc:  # pragma: no cover - defensive, loading does not resolve precision
            raise BenchmarkExit(EXIT_USAGE, "usage", str(exc)) from None
    by_id = {enc.encoder_id: enc for enc in encoders}
    probe = gpu_memory_used_mib if resolved.is_cuda else None
    reference = check_identity_expectations(plan, by_id)  # fail fast, before minutes of measurement

    _log("== raw patch read throughput")
    read_rows = [measure_read_throughput(plan, args.subset, w, probe) for w in plan.read_workers]
    for row in read_rows:
        _log(json.dumps({k: row[k] for k in ("num_workers", "patches", "seconds", "patches_per_second")}))

    _log("== read + encode configurations")
    configs = []
    for batch_size in plan.batch_sizes:
        for num_workers in plan.workers_list:
            for group in config_groups(plan.encoder_ids):
                entry = measure_config(
                    plan, [by_id[eid] for eid in group], batch_size=batch_size, num_workers=num_workers,
                    subset=args.subset, args_device=args.device, gpu_probe=probe,
                )
                configs.append(entry)
                _log(json.dumps({k: entry[k] for k in ("encoders", "batch_size", "num_workers", "patches_per_second")}))

    _log("== cold multi-encoder extraction and cache hit")
    temp = tempfile.TemporaryDirectory() if plan.processed_dir is None else None
    try:
        processed = Path(temp.name) if temp is not None else plan.processed_dir
        run_cfg = FeatureExtractionConfig(batch_size=plan.batch_sizes[0], num_workers=plan.workers_list[0],
                                          device=args.device)
        version = slide_file_version(plan.slide)
        t0 = time.perf_counter()
        cold = extract_features_multi(
            slide_path=plan.slide, current_slide_version=version, manifest=plan.manifest, encoders=encoders,
            processed_dir=processed, config=run_cfg, force=True,  # always cold, even in a user-supplied dir
        )
        cold_seconds = time.perf_counter() - t0
        t0 = time.perf_counter()
        hit = extract_features_multi(
            slide_path=plan.slide, current_slide_version=version, manifest=plan.manifest, encoders=encoders,
            processed_dir=processed, config=run_cfg,
        )
        hit_seconds = time.perf_counter() - t0
        if not all(outcome.cache_hit for outcome in hit):
            raise BenchmarkExit(EXIT_INTEGRITY, "cache_integrity", "the caches written by the cold pass were not found "
                                "by the immediate cache-hit pass")
        runtime = cold[0].entry.manifest["runtime"]
        wait = runtime.get("main_process_wait_for_data_seconds")
        total_seconds = runtime.get("runtime_seconds")
        peak_gpu = runtime.get("peak_gpu_memory_allocated_bytes")
        full_extraction = {
            "cold_wall_seconds": round(cold_seconds, 3),
            "cache_hit_seconds": round(hit_seconds, 4),
            "rows_loaded": int(runtime.get("multi_encoder_pass", {}).get("rows_loaded", plan.manifest.patch_count)),
            "cache_size_mb": {o.entry.manifest["identity"]["encoder_id"]: _entry_size_mb(o.entry.directory) for o in cold},
            "runtime": {
                "device": runtime["device"]["device"],
                "batch_size": run_cfg.batch_size,
                "num_workers": run_cfg.num_workers,
                "precision": {o.entry.manifest["identity"]["encoder_id"]: o.entry.manifest["runtime"]["precision"]
                              for o in cold},
                "patches_per_second": runtime.get("patches_per_second"),
                "read_wait_share": round(wait / total_seconds, 4) if wait is not None and total_seconds else None,
                "peak_gpu_memory_allocated_mib": round(peak_gpu / 2**20, 1) if peak_gpu is not None else None,
            },
        }
        feature_ids = {o.entry.manifest["identity"]["encoder_id"]: o.entry.feature_id for o in cold}
        extracted = {o.entry.manifest["identity"]["encoder_id"]: o.entry for o in cold}
        resnet_parity, parity_ids = measure_resnet_parity(plan, by_id, extracted, feature_ids, reference)
    finally:
        if temp is not None:
            temp.cleanup()

    _log("== precision parity")
    precision_parity = {
        enc.encoder_id: measure_precision_parity(plan, enc, rows=args.precision_rows,
                                                 batch_size=plan.batch_sizes[0], args_device=args.device)
        for enc in encoders
    }
    return {
        "hold_seconds": round(time.perf_counter() - hold_start, 3),
        "idle": idle, "host": host, "read_throughput": read_rows, "configs": configs,
        "full_extraction": full_extraction, "resnet_parity": resnet_parity, "parity_ids": parity_ids,
        "precision_parity": precision_parity, "feature_ids": feature_ids,
        "honesty": honesty_level(encoders, plan.weights_dir),
    }


def check_identity_expectations(plan: SimpleNamespace, by_id: dict[str, Any]) -> Any:
    """Exit 3 when an ``--expect-feature-id`` differs from the id the encoder's identity yields; locate the compare cache.

    The extracted feature id is the identity's id (the pass publishes under it), so the check runs before any
    measurement.  Returns the existing resnet cache entry of ``--compare-cache`` (exit 6 when it holds none), else None.
    """
    for encoder_id, expected in plan.expected.items():
        actual = build_feature_identity(plan.manifest, by_id[encoder_id]).feature_id()
        if actual != expected:  # the ids themselves stay off the terminal (R-43)
            raise BenchmarkExit(EXIT_INTEGRITY, "feature_id_mismatch",
                                f"the feature id of {encoder_id} differs from --expect-feature-id")
    if plan.compare_cache is None:
        return None
    resnet = by_id[DEFAULT_ENCODER_ID]
    entry = find_feature_cache(
        plan.compare_cache, build_feature_identity(plan.manifest, resnet),
        expected_patch_count=plan.manifest.patch_count, expected_dim=resnet.embedding_dim,
    )
    if entry is None:
        raise BenchmarkExit(EXIT_MISSING_FEATURES, "missing_features",
                            f"--compare-cache holds no valid {DEFAULT_ENCODER_ID} cache for this slide and encoder identity",
                            reason="compare_cache_missing")
    return entry


def measure_resnet_parity(plan: SimpleNamespace, by_id: dict[str, Any], extracted: dict[str, Any],
                          feature_ids: dict[str, str], reference: Any) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """``(committed block, sidecar block)``; ``(None, None)`` when the resnet encoder is not requested.

    ``feature_id_equal`` is True when ``--expect-feature-id`` was given for resnet (a mismatch already exited 3), else
    None; the cosines compare the freshly extracted rows with the ``--compare-cache`` cache (None without it).
    """
    if DEFAULT_ENCODER_ID not in by_id:
        return None, None
    expected = plan.expected.get(DEFAULT_ENCODER_ID)
    min_cos = mean_cos = None
    if reference is not None:
        min_cos, mean_cos = _cosine_summary(
            _cosines(extracted[DEFAULT_ENCODER_ID].load_embeddings(), reference.load_embeddings())
        )
    committed = {"feature_id_equal": None if expected is None else True, "min_cos": min_cos, "mean_cos": mean_cos}
    return committed, {"expected_feature_id": expected, "feature_id": feature_ids[DEFAULT_ENCODER_ID]}


# --------------------------------------------------------------------------- --multi: main
def _build_payload(plan: SimpleNamespace, measured: dict[str, Any], session: Any, software: dict[str, Any]) -> dict[str, Any]:
    summary = session.summary()
    return {
        "schema": BENCHMARK_SCHEMA,
        "honesty_level": measured["honesty"],
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "slide_role": CMU1_ROLE,
        "patch_count": plan.manifest.patch_count,
        "slide": plan.slide_facts,
        "host": measured["host"],
        "software": software,
        "gpu_idle_snapshot": measured["idle"],
        "lease": {"used": bool(summary["required"]), "wait_seconds": round(float(summary["waited_s"]), 3),
                  "hold_seconds": measured["hold_seconds"]},
        "read_throughput": measured["read_throughput"],
        "configs": measured["configs"],
        "full_extraction": measured["full_extraction"],
        "resnet_parity": measured["resnet_parity"],
        "precision_parity": measured["precision_parity"],
        "thermal": None,
        "cohort_projection": None,
        "selection": None,
        "j2k": None,
        "comparison_to_research": COMPARISON_TO_RESEARCH,
    }


def _run_multi(args: argparse.Namespace, plan: SimpleNamespace) -> int:
    with gpu_session(
        device=args.device, mode=args.gpu_lease, holder_kind="cli",
        holder_id=f"benchmark_feature_extraction:{os.getpid()}", purpose="benchmark", wait_s=args.lease_wait_s,
        ollama_host=args.ollama_host, min_free_bytes=int(args.min_free_vram_gib * 1024**3),
    ) as session:
        measured = measure_multi(plan, args, session)
        software = software_versions()
    payload = _build_payload(plan, measured, session, software)
    sidecar = build_ids_sidecar(
        slide_role=CMU1_ROLE, slide_id=plan.manifest.slide_id, extraction_id=plan.manifest.extraction_id,
        patch_count=plan.manifest.patch_count, feature_ids=measured["feature_ids"],
        resnet_parity=measured["parity_ids"], partition=None, cv_split_sha256=None, cohort_extractions_sha256=None,
    )
    try:
        digests = write_benchmark_artifacts(payload, {CMU1_ROLE: sidecar}, committed_path=plan.output)
    except BenchmarkArtifactError as exc:
        code = EXIT_INTEGRITY if exc.code == "privacy_leak" else EXIT_USAGE
        raise BenchmarkExit(code, exc.code, str(exc)) from None
    print(json.dumps({
        "gpu_session": session.summary(),
        "slide_role": CMU1_ROLE,
        "slide_id": plan.manifest.slide_id,
        "artifact_sha256": digests,
        "resolved_paths": resolved_paths_summary(
            output=plan.output, weights_dir=plan.weights_dir, gpu_lock=gpu_lock_path(), sidecar_dir=sidecar_dir()),
    }))
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        _check_slide_flags(args)
        try:
            validate_lease_mode(args.gpu_lease, args.device)  # before any CUDA call (R-26)
        except GpuLeaseConfigError as exc:
            if args.multi:
                raise BenchmarkExit(EXIT_USAGE, "gpu_lease_config", str(exc)) from None
            print(str(exc), file=sys.stderr)
            return 2
        plan = _prepare_multi(args) if args.multi else None
        try:
            if args.multi:
                return _run_multi(args, plan)
            with gpu_session(
                device=args.device, mode=args.gpu_lease, holder_kind="cli",
                holder_id=f"benchmark_feature_extraction:{os.getpid()}", purpose="benchmark", wait_s=args.lease_wait_s,
                ollama_host=args.ollama_host, min_free_bytes=int(args.min_free_vram_gib * 1024**3),
            ) as session:
                code = _run(args)
        except GpuBusyError as exc:  # never fall back to CPU (D-46, XR-12)
            print(json.dumps({"error": "gpu_busy", "reason": exc.reason, "message": str(exc)}), file=sys.stderr)
            return GPU_BUSY_EXIT_CODE
    except BenchmarkExit as exc:
        return _emit_error(exc)
    print(json.dumps({
        "gpu_session": session.summary(),
        "resolved_paths": resolved_paths_summary(output=args.output, weights_dir=args.weights_dir or encoder_weights_dir(),
                                                 gpu_lock=gpu_lock_path()),
    }, indent=2))
    return code


def _run(args: argparse.Namespace) -> int:
    weights_dir = args.weights_dir or encoder_weights_dir()
    manifest = load_patch_manifest(args.manifest)
    from wsi_ai.features.encoder_specs import get_encoder_spec

    pre = get_encoder_spec(DEFAULT_ENCODER_ID).preprocessing
    report: dict = {
        "slide": args.slide.name,
        "slide_id": manifest.slide_id,
        "extraction_id": manifest.extraction_id,
        "patch_count": manifest.patch_count,
        "patch_config": manifest.extraction_config,
        "encoder_id": DEFAULT_ENCODER_ID,
        "host": {"platform": platform.platform(), "cpu_count": __import__("os").cpu_count(),
                 "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None},
        "software": software_versions(),
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }

    print("== patch read throughput")
    report["read_throughput"] = [read_throughput(args.slide, manifest, pre, args.subset, w) for w in (0, 2, 4)]
    for r in report["read_throughput"]:
        print(r)

    print("== read + encode throughput")
    configs = []
    if torch.cuda.is_available():
        configs += [("cuda", "fp16", 32, 2), ("cuda", "fp32", 32, 2), ("cuda", "fp16", 64, 4)]
    configs += [("cpu", "fp32", 16, 4)]
    report["encode_throughput"] = []
    for device, precision, bs, workers in configs:
        n = args.cpu_subset if device == "cpu" else args.subset
        r = encode_throughput(args.slide, manifest, weights_dir, device, precision, bs, workers, n)
        print(r)
        report["encode_throughput"].append(r)

    if not args.skip_full:
        print("== full cold extraction (default config)")
        tmp = tempfile.TemporaryDirectory() if args.processed_dir is None else None
        processed = Path(tmp.name) if tmp else args.processed_dir
        cfg = FeatureExtractionConfig()  # application defaults
        encoder = load_encoder(EncoderConfig(DEFAULT_ENCODER_ID, weights_dir), resolve_device(cfg.device))
        t0 = time.perf_counter()
        outcome = extract_features(slide_path=args.slide, current_slide_version=slide_file_version(args.slide),
                                   manifest=manifest, encoder=encoder, processed_dir=processed, config=cfg)
        cold = time.perf_counter() - t0
        t0 = time.perf_counter()
        hit = extract_features(slide_path=args.slide, current_slide_version=slide_file_version(args.slide),
                               manifest=manifest, encoder=encoder, processed_dir=processed, config=cfg)
        hit_s = time.perf_counter() - t0
        assert hit.cache_hit
        size = sum(p.stat().st_size for p in outcome.entry.directory.iterdir())
        report["full_extraction"] = {
            "config": cfg.to_dict(),
            "cold_wall_seconds": round(cold, 3),
            "cache_hit_seconds": round(hit_s, 4),
            "cache_size_mb": round(size / 2**20, 2),
            "runtime": outcome.entry.manifest["runtime"],
        }
        print(json.dumps(report["full_extraction"], indent=2))

        emb = outcome.entry.load_embeddings()
        del encoder
        release_cuda_memory()
        lat = {}
        for device in (["cuda"] if torch.cuda.is_available() else []) + ["cpu"]:
            torch.manual_seed(0)
            model = ABMIL(ABMILConfig(in_dim=emb.shape[1], num_classes=2)).to(device).eval()
            x = torch.from_numpy(emb).to(device)
            with torch.inference_mode():
                model(x)  # warm-up
                if device == "cuda":
                    torch.cuda.synchronize()
                t0 = time.perf_counter()
                for _ in range(10):
                    model(x, instance_chunk_size=16384)
                if device == "cuda":
                    torch.cuda.synchronize()
            lat[device] = round((time.perf_counter() - t0) / 10 * 1000, 2)
        report["mil_forward_latency_ms"] = {"bag_size": int(emb.shape[0]), **lat,
                                            "note": "random-init ABMIL; latency only"}
        print(report["mil_forward_latency_ms"])
        if tmp:
            tmp.cleanup()

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2))
    print(f"wrote {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
