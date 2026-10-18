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
  (the CMU-1 file, or any ad hoc slide, which is
  always labelled SYNTHETIC-TESTED, role ``adhoc_slide`` and needs an explicit ``--output`` outside
  ``experiments/benchmarks``; so is any CPU run).  The slide is read once per pass and every requested encoder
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

* **--auto-select 40x** (Phase 8, 08 D-40/D-42, implies ``--multi``): the real-cohort benchmark.  The upstream
  artefacts are gated first (QC table, pinned extraction registry, frozen split: absent -> exit 2 naming 06-03 /
  07-01 / the 07-02 split freeze; a ``.sha256`` sidecar mismatch -> exit 3), then one development 40x JPEG
  slide (``select_benchmark_slide``, relaxable) and the required development 40x J2K slide (strict) are picked.
  The JPEG slide gets the full CMU-1 measurement set (cold and warm reads, configs at 2 and 4 workers, cold
  extraction, parity); the J2K slide gets read throughput and the dual configs at 2 and 4 workers; the optional
  ``--thermal-minutes`` loop attributes throttling; ``cohort_projection`` is completed with
  ``cohort_parameters`` (the D-43 worker rule).  The file carries role labels only; both id sidecars hold the
  ids; no slide path or file name is ever printed or written.

Example (TCGA 40x, run from the repository root)::

    python experiments/benchmarks/benchmark_feature_extraction.py \\
        --auto-select 40x --task-config experiments/configs/tcga_nsclc_luad_lusc.yaml \\
        --extractions-in data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json \\
        --split-file data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json \\
        --qc-csv data/raw/tcga_nsclc/qc/slides_qc.csv --multi --num-workers-list 2,4 \\
        --encoder-id resnet50_trunc_imagenet --encoder-id convnextv2_tiny_in22k_imagenet \\
        --encoder-id swin_tiny_in22k_imagenet --device cuda --gpu-lease on --thermal-minutes 30 \\
        --output experiments/benchmarks/phase8_multi_encoder_tcga40x.json

The cold extraction writes into ``--processed-dir`` (a temporary directory by default) so benchmarking never
touches the application's feature cache.  Exit codes follow the shared table (08 D-50): 0 ok, 2 usage /
config / precondition (also ``BLOCKED``: no development candidate), 3 integrity (privacy finding,
``feature_id_mismatch``, sidecar or manifest mismatch), 5 ``gpu_busy`` (never a CPU run), 6 missing features;
4, 7 and 8 never occur.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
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
from wsi_ai.datasets import cohort_batch
from wsi_ai.datasets.tiff_header import classify_magnification, parse_aperio_description
from wsi_ai.features.encoder import (
    EncoderConfig,
    EncoderUnavailableError,
    load_encoder,
    preprocess_uint8_batch,
)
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
from wsi_ai.features.feature_store import (
    FEATURE_MANIFEST,
    features_root,
    find_feature_cache,
)
from wsi_ai.features.multi_encoder_benchmark import (
    ADHOC_ROLE,
    BENCHMARK_SCHEMA,
    COMPRESSIONS,
    DUAL_ENCODERS,
    J2K_ROLE,
    BenchmarkArtifactError,
    build_ids_sidecar,
    cohort_parameters,
    sidecar_dir,
    write_benchmark_artifacts,
)
from wsi_ai.features.patch_dataset import ManifestPatchDataset
from wsi_ai.imaging.patch_manifest import PatchManifestError, load_patch_manifest
from wsi_ai.models.abmil import ABMIL, ABMILConfig
from wsi_ai.privacy import artifact_ref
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
    raw_data_dir,
    repo_root,
    resolved_paths_summary,
)
from wsi_ai.runtime.paths import processed_dir as default_processed_dir
from wsi_ai.slide_identity import compute_slide_id, slide_file_version
from wsi_ai.tasks.labels import LabelValidationError, load_labeled_dataset
from wsi_ai.tasks.splits import CVSplitError, load_cv_split
from wsi_ai.tasks.task_config import TaskConfigError, load_task_config

#: Exit codes of ``--multi`` (the shared 07 D-05 / 08 D-50 table; 4, 7 and 8 never occur).
EXIT_OK = 0
EXIT_USAGE = 2
EXIT_INTEGRITY = 3
EXIT_MISSING_FEATURES = 6

LEGACY_OUTPUT = repo_root() / "perf_results" / "phase3_feature_extraction.json"
MULTI_DEFAULT_OUTPUT_NAME = "phase8_multi_encoder_cmu1.json"
CMU1_ROLE = "cmu1"
#: Path of the pinned CMU-1 reference slide relative to the raw data root; its ``compute_slide_id`` is the identity
#: that makes a ``--multi`` slide the CMU-1 reference (the opaque id itself is never written into a committed file).
CMU1_RELATIVE_PATH = "CMU-1.svs"
TCGA_ROLE = "tcga_40x_bench_a"
TCGA_DEFAULT_OUTPUT_NAME = "phase8_multi_encoder_tcga40x.json"
#: The D-43 worker rule compares the dual config at these two worker counts (both are required in TCGA mode).
RULE_WORKERS = (2, 4)
#: Worker count of the thermal loop (the overnight baseline; the D-43 rule may raise it to 4 afterwards).
THERMAL_WORKERS = 2
THERMAL_SPAN_S = 300.0  # first / last window span of the drift: min(5 min, minutes / 3)
MAX_THERMAL_INTERVAL_S = 60.0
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
    """Used memory of the CUDA device in MiB for the D-49 sampler's ``gpu_probe``; ``None`` on failure.

    ``torch.cuda.mem_get_info()`` (as ``prepare_features._gpu_probe``): an in-process driver call, so the sampler
    thread spawns no ``nvidia-smi`` process every 0.5 s inside the timed region (WR-06). It reads the whole device,
    like ``nvidia-smi memory.used``, so ``gpu_used_peak_mib`` keeps its meaning.
    """
    try:
        free, total = torch.cuda.mem_get_info()
        return int((total - free) // (1024 * 1024))
    except Exception:  # noqa: BLE001 - a missing or broken driver is "not measured", never a crash of the measurement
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


# --------------------------------------------------------------------------- --auto-select: thermal sampling
THERMAL_QUERY_FIELDS = (
    "temperature.gpu", "clocks.sm", "power.draw", "utilization.gpu", "memory.used",
    "clocks_event_reasons.active", "clocks_event_reasons.hw_thermal_slowdown",
    "clocks_event_reasons.sw_thermal_slowdown", "clocks_event_reasons.sw_power_cap",
)
_THERMAL_EMPTY: dict[str, Any] = {
    "temperature_c": None, "clocks_sm_mhz": None, "power_draw_w": None, "utilization_gpu_percent": None,
    "memory_used_mib": None, "clocks_event_reasons_active": None, "hw_thermal_slowdown": None,
    "sw_thermal_slowdown": None, "sw_power_cap": None,
}
_HEX_MASK = re.compile(r"^0x[0-9a-fA-F]{1,16}$")


def _smi_int(text: str) -> int | None:
    try:
        return int(float(text))
    except ValueError:  # "[N/A]", "[Not Supported]", ""
        return None


def _smi_float(text: str) -> float | None:
    try:
        value = float(text)
    except ValueError:
        return None
    return round(value, 2) if math.isfinite(value) else None


def _smi_flag(text: str) -> bool | None:
    return {"active": True, "not active": False}.get(text.strip().lower())


def parse_thermal_sample(text: str) -> dict[str, Any]:
    """One ``nvidia-smi`` CSV line (``THERMAL_QUERY_FIELDS``, ``nounits``) as the committed per-sample fields.

    ``[N/A]`` and any malformed line give ``None`` fields; nothing is raised (a laptop without the query, a
    driver that renames a field or an absent binary must not stop a 30-minute measurement).
    """
    parts = [part.strip() for part in text.strip().split(",")]
    if len(parts) != len(THERMAL_QUERY_FIELDS):
        return dict(_THERMAL_EMPTY)
    temperature, clock, power, util, memory, mask, hw, sw, cap = parts
    return {
        "temperature_c": _smi_int(temperature),
        "clocks_sm_mhz": _smi_int(clock),
        "power_draw_w": _smi_float(power),
        "utilization_gpu_percent": _smi_int(util),
        "memory_used_mib": _smi_int(memory),
        "clocks_event_reasons_active": mask if _HEX_MASK.fullmatch(mask) else None,
        "hw_thermal_slowdown": _smi_flag(hw),
        "sw_thermal_slowdown": _smi_flag(sw),
        "sw_power_cap": _smi_flag(cap),
    }


def query_thermal_sample() -> dict[str, Any]:
    """One GPU reading (fixed argv, 10 s timeout, no shell); all-``None`` fields when ``nvidia-smi`` is unusable."""
    try:
        proc = subprocess.run(
            ["nvidia-smi", "--query-gpu=" + ",".join(THERMAL_QUERY_FIELDS), "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return dict(_THERMAL_EMPTY)
    lines = proc.stdout.strip().splitlines()
    return parse_thermal_sample(lines[0] if lines else "")


_POWER_SUPPLY_ROOT = Path("/sys/class/power_supply")
_POWER_PROFILE = re.compile(r"^[a-z][a-z-]{0,31}$")


def _ac_online(root: Path) -> bool | None:
    """True when a mains supply reports ``online`` 1 (any supply with an ``online`` file when none is typed ``Mains``)."""
    try:
        entries = sorted(root.iterdir())
    except OSError:
        return None
    readings: list[tuple[str, bool]] = []
    for entry in entries:
        try:
            online = (entry / "online").read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if online not in ("0", "1"):
            continue
        try:
            kind = (entry / "type").read_text(encoding="utf-8").strip()
        except OSError:
            kind = ""
        readings.append((kind, online == "1"))
    mains = [on for kind, on in readings if kind == "Mains"]
    chosen = mains or [on for _, on in readings]
    return any(chosen) if chosen else None


def power_state(*, root: Path = _POWER_SUPPLY_ROOT) -> dict[str, Any]:
    """``{ac_online, power_profile}``: ``/sys/class/power_supply/*/online`` and ``powerprofilesctl get`` (fixed argv).

    Either value is ``None`` when its source is absent, fails or prints anything but a plain profile name; a
    laptop that throttles on battery or in a power-saver profile is then visible next to the thermal samples.
    """
    profile = None
    try:
        proc = subprocess.run(["powerprofilesctl", "get"], capture_output=True, text=True, timeout=5, check=False)
        text = proc.stdout.strip().splitlines()[0].strip() if proc.stdout.strip() else ""
        profile = text if _POWER_PROFILE.fullmatch(text) else None
    except (OSError, subprocess.SubprocessError, IndexError):
        pass
    return {"ac_online": _ac_online(root), "power_profile": profile}


def drop_page_cache(path: Path | str) -> bool:
    """Ask the kernel to drop the cached pages of one file (``posix_fadvise``); ``False`` when that is not possible.

    Used before every *cold* measurement (Pitfall 5): the overnight cohort run reads slides cold from disk, a repeated
    pass over one slide would not.  Only clean pages are dropped, no privilege needed.  The caller labels a
    measurement ``cold: true`` only when this returned ``True``.
    """
    advise = getattr(os, "posix_fadvise", None)
    if advise is None:
        return False
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return False
    try:
        advise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
    except (OSError, AttributeError):
        return False
    finally:
        os.close(fd)
    return True


def drift_pct(rate_first: float | None, rate_last: float | None) -> float | None:
    """``round((first - last) / first * 100, 2)``; ``None`` when the first rate is missing or not positive."""
    if rate_first is None or rate_last is None or not rate_first > 0:
        return None
    return round((rate_first - rate_last) / rate_first * 100, 2)


def _window_rate(windows: list[tuple[float, float, int]]) -> float | None:
    seconds = sum(w[1] for w in windows)
    return round(sum(w[2] for w in windows) / seconds, 2) if seconds > 0 else None


def thermal_loop(
    step, *, minutes: float, interval_s: float, query=query_thermal_sample, power=power_state,
    clock=time.monotonic,
) -> dict[str, Any]:
    """Repeat ``step() -> (patches, wait_seconds)`` for ``minutes`` and record one sample per ``interval_s`` window.

    A window closes at the first batch boundary at or after ``interval_s``; the GPU query runs at the close and is
    not counted in the next window.  The trailing partial window is kept when it spans at least half an interval
    (or when it is the only one).  ``rate_first_5min`` / ``rate_last_5min`` are patches per second over the windows that start inside the
    first, or end inside the last, ``min(300 s, minutes * 60 / 3)`` and ``drift_pct`` is computed from those two
    recorded rates.  ``clock`` and ``query`` are injectable for tests.
    """
    total_s = minutes * 60.0
    span_s = min(THERMAL_SPAN_S, total_s / 3.0)
    started = window_start = clock()
    patches = 0
    wait = 0.0
    windows: list[tuple[float, float, int]] = []  # (start_s, duration_s, patches) relative to the loop start
    samples: list[dict[str, Any]] = []

    def close_window(now: float, *, final: bool) -> None:
        nonlocal window_start, patches, wait
        duration = now - window_start
        if patches <= 0 or duration <= 0 or (final and samples and duration < interval_s / 2.0):
            return
        sample = {
            "t_s": round(now - started, 1),
            "patches_per_second": round(patches / duration, 2),
            "read_wait_share": round(min(wait / duration, 1.0), 4),
            **query(),
        }
        samples.append(sample)
        windows.append((window_start - started, duration, patches))
        window_start, patches, wait = clock(), 0, 0.0  # the query time is not part of the next window

    while True:
        step_patches, step_wait = step()
        patches += step_patches
        wait += step_wait
        now = clock()
        if now - started >= total_s:
            close_window(now, final=True)
            break
        if now - window_start >= interval_s:
            close_window(now, final=False)

    first = [w for w in windows if w[0] < span_s]
    last_end = windows[-1][0] + windows[-1][1] if windows else 0.0
    last = [w for w in windows if w[0] + w[1] > last_end - span_s]
    rate_first, rate_last = _window_rate(first), _window_rate(last)
    return {
        "minutes": int(minutes) if float(minutes).is_integer() else minutes,
        "sample_interval_s": interval_s,
        "samples": samples,
        "rate_first_5min": rate_first,
        "rate_last_5min": rate_last,
        "drift_pct": drift_pct(rate_first, rate_last),
        "power": power(),
    }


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


_AUTO_INPUT_FLAGS = (
    ("task_config", "--task-config"), ("extractions_in", "--extractions-in"), ("split_file", "--split-file"),
    ("qc_csv", "--qc-csv"),
)
_AUTO_ONLY_FLAGS = (*_AUTO_INPUT_FLAGS, ("data_dir", "--data-dir"), ("manifests_root", "--manifests-root"))


def _check_slide_flags(args: argparse.Namespace) -> None:
    """Exactly one slide source: ``--slide`` with ``--manifest`` (both) or ``--auto-select`` (neither of them)."""
    if args.auto_select is not None:
        if args.slide is not None or args.manifest is not None:
            raise BenchmarkExit(EXIT_USAGE, "usage", "--auto-select and --slide/--manifest are mutually exclusive",
                                reason="auto_select_with_slide")
        return
    stray = [flag for dest, flag in _AUTO_ONLY_FLAGS if getattr(args, dest) is not None]
    if stray:
        raise BenchmarkExit(EXIT_USAGE, "usage", f"{', '.join(stray)} only apply together with --auto-select 40x",
                            reason="auto_flags_without_auto_select")
    if args.slide is None and args.manifest is None:
        raise BenchmarkExit(
            EXIT_USAGE, "usage", "a slide source is required: give --slide together with --manifest "
            "or --auto-select 40x", reason="no_slide_mode",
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
                         "experiments/benchmarks/phase8_multi_encoder_cmu1.json (the CMU-1 reference only; any other "
                         "slide needs an explicit --output elsewhere); --auto-select: "
                         f"experiments/benchmarks/{TCGA_DEFAULT_OUTPUT_NAME}")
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
                    help="--multi: comma-separated DataLoader worker counts of the config runs (default 2); "
                         "--auto-select needs both 2 and 4 (the D-43 worker rule)")
    ap.add_argument("--read-workers", default="0,2,4", help="--multi: worker counts of the raw read throughput")
    ap.add_argument("--expect-feature-id", action="append", default=None, metavar="ENC=feat_...",
                    help="--multi: assert the extracted feature id of an encoder is unchanged (repeatable)")
    ap.add_argument("--compare-cache", type=Path, default=None,
                    help="--multi: processed dir holding an existing resnet cache to compare cosines with "
                         "(--auto-select: defaults to --manifests-root)")
    ap.add_argument("--thermal-minutes", type=float, default=0.0,
                    help="--auto-select: thermal loop length over the JPEG slide (default 0 = none)")
    ap.add_argument("--thermal-interval-s", type=float, default=30.0,
                    help="--auto-select: seconds per thermal window, in (0, 60] (default 30)")
    ap.add_argument("--precision-rows", type=int, default=256, help="--multi: seeded rows of the precision parity")
    # --- Phase 8 (--auto-select, 08-15)
    ap.add_argument("--auto-select", choices=["40x"], default=None,
                    help="pick the D-42 development 40x JPEG slide and the required J2K slide from the cohort "
                         "(needs --task-config, --extractions-in, --split-file and --qc-csv; implies --multi)")
    ap.add_argument("--task-config", type=Path, default=None, help="--auto-select: the cohort task config")
    ap.add_argument("--extractions-in", type=Path, default=None,
                    help="--auto-select: the pinned Phase 7 extraction registry (cohort_extractions_v1.json)")
    ap.add_argument("--split-file", type=Path, default=None,
                    help="--auto-select: the frozen cv split (cv_split_v1.json); its sha256 is recorded")
    ap.add_argument("--qc-csv", type=Path, default=None, help="--auto-select: the Phase 6 slides_qc.csv")
    ap.add_argument("--data-dir", type=Path, default=None,
                    help="--auto-select: raw slide root (default wsi_ai.runtime.paths.raw_data_dir())")
    ap.add_argument("--manifests-root", type=Path, default=None,
                    help="--auto-select: read-only root of the Phase 2 manifests and existing caches "
                         "(default wsi_ai.runtime.paths.processed_dir())")
    add_gpu_lease_arguments(ap, default_min_free_gib=2.0)
    ap.set_defaults(gpu_lease="on")
    return ap


def _validated_options(args: argparse.Namespace) -> SimpleNamespace:
    """The ``--multi`` / ``--auto-select`` arguments shared by both slide sources (torch-free, before any GPU use)."""
    auto = args.auto_select is not None
    encoder_ids = list(args.encoder_id) if args.encoder_id else [DEFAULT_ENCODER_ID]
    if len(set(encoder_ids)) != len(encoder_ids):
        raise BenchmarkExit(EXIT_USAGE, "usage", "duplicate --encoder-id", reason="duplicate_encoder_id")
    for encoder_id in encoder_ids:
        try:
            get_encoder_spec(encoder_id)
        except UnknownEncoderError:
            raise BenchmarkExit(EXIT_USAGE, "usage", f"unknown encoder id: {encoder_id}", reason="unknown_encoder") from None
    if args.thermal_minutes < 0 or not math.isfinite(args.thermal_minutes):
        raise BenchmarkExit(EXIT_USAGE, "usage", "--thermal-minutes must be >= 0")
    if args.thermal_minutes > 0 and not auto:
        raise BenchmarkExit(EXIT_USAGE, "usage", "--thermal-minutes needs --auto-select 40x (the CMU-1 file carries no "
                            "thermal block); use 0", reason="thermal_not_available")
    if not 0 < args.thermal_interval_s <= MAX_THERMAL_INTERVAL_S:
        raise BenchmarkExit(EXIT_USAGE, "usage", f"--thermal-interval-s must be in (0, {MAX_THERMAL_INTERVAL_S:g}]",
                            reason="thermal_interval")
    if args.subset < 1 or args.precision_rows < 1:
        raise BenchmarkExit(EXIT_USAGE, "usage", "--subset and --precision-rows must be >= 1")
    batch_sizes = _int_list(args.batch_sizes, "--batch-sizes", minimum=1)
    workers_list = _int_list(args.num_workers_list, "--num-workers-list", minimum=0)
    read_workers = _int_list(args.read_workers, "--read-workers", minimum=0)
    if auto:
        if not DUAL_ENCODERS <= set(encoder_ids):
            raise BenchmarkExit(EXIT_USAGE, "usage", "--auto-select measures the dual pair: request both "
                                f"{' and '.join(sorted(DUAL_ENCODERS))} with --encoder-id", reason="dual_encoders_required")
        if not set(RULE_WORKERS) <= set(workers_list):
            raise BenchmarkExit(EXIT_USAGE, "usage", "--auto-select needs --num-workers-list 2,4 (the D-43 worker rule "
                                "compares the dual config at both)", reason="workers_2_and_4_required")
        if len(batch_sizes) != 1:
            raise BenchmarkExit(EXIT_USAGE, "usage", "--auto-select needs exactly one --batch-sizes value (the D-43 "
                                "rule reads one dual config per worker count)", reason="single_batch_size_required")
        if args.expect_feature_id:
            raise BenchmarkExit(EXIT_USAGE, "usage", "--expect-feature-id does not apply to --auto-select: the "
                                "expected resnet id is the registry row's feature_id",
                                reason="expect_feature_id_with_auto_select")
        missing = [flag for dest, flag in _AUTO_INPUT_FLAGS if getattr(args, dest) is None]
        if missing:
            raise BenchmarkExit(EXIT_USAGE, "usage", f"--auto-select 40x needs {', '.join(missing)}",
                                reason="auto_select_inputs")
    expected = _expect_ids(args.expect_feature_id, encoder_ids)
    if args.compare_cache is not None and DEFAULT_ENCODER_ID not in encoder_ids:
        raise BenchmarkExit(EXIT_USAGE, "usage", f"--compare-cache compares the {DEFAULT_ENCODER_ID} rows: "
                            "request that encoder with --encoder-id", reason="compare_cache_needs_resnet")
    try:
        weights_dir = _resolve(args.weights_dir) if args.weights_dir is not None else encoder_weights_dir()
        gpu_lock_path()  # a relative WSI_JOBS_DIR is refused here, before anything is taken (R-42)
    except PathConfigError as exc:
        raise BenchmarkExit(EXIT_USAGE, "config", str(exc)) from None
    default_name = TCGA_DEFAULT_OUTPUT_NAME if auto else MULTI_DEFAULT_OUTPUT_NAME
    output = _resolve(args.output) if args.output != LEGACY_OUTPUT else repo_root() / "experiments" / "benchmarks" / default_name
    return SimpleNamespace(
        weights_dir=weights_dir, output=output, encoder_ids=encoder_ids, batch_sizes=batch_sizes,
        workers_list=workers_list, read_workers=read_workers, expected=expected,
        compare_cache=_resolve(args.compare_cache) if args.compare_cache is not None else None,
        processed_dir=_resolve(args.processed_dir) if args.processed_dir is not None else None,
        auto=None,
    )


def is_cmu1_reference(slide: Path) -> bool:
    """True iff *slide* is the pinned CMU-1 reference: ``compute_slide_id`` of its raw-root-relative path equals CMU-1's."""
    try:
        relative = slide.resolve().relative_to(raw_data_dir().resolve())
    except (ValueError, OSError, PathConfigError):
        return False
    return compute_slide_id(relative) == compute_slide_id(CMU1_RELATIVE_PATH)


def _prepare_multi(args: argparse.Namespace) -> SimpleNamespace:
    """Validate the ``--multi`` arguments, resolve paths and load the manifest (torch-free, before any GPU use).

    Only the pinned CMU-1 reference slide gets role ``cmu1`` and can become ``REAL-VERIFIED``; any other slide is an
    ``adhoc_slide`` run that may not be written into (or default its ``--output`` to) ``experiments/benchmarks``.
    """
    options = _validated_options(args)
    slide = _resolve(args.slide)
    slide_is_real = is_cmu1_reference(slide)
    committed_dir = (repo_root() / "experiments" / "benchmarks").resolve()
    if not slide_is_real and options.output.resolve().is_relative_to(committed_dir):
        raise BenchmarkExit(
            EXIT_USAGE, "config", "this --slide is not the pinned CMU-1 reference: give an explicit --output outside "
            "experiments/benchmarks (the committed evidence files are written only by the reference runs)",
            reason="unrecognised_slide_output",
        )
    manifest_dir = _resolve(args.manifest)
    if not slide.is_file():
        raise BenchmarkExit(EXIT_USAGE, "precondition_missing", "the --slide file does not exist")
    try:
        manifest = load_patch_manifest(manifest_dir)
    except (PatchManifestError, OSError, KeyError):
        raise BenchmarkExit(EXIT_USAGE, "precondition_missing", "the --manifest directory is not a readable "
                            "Phase 2 extraction") from None
    return SimpleNamespace(
        **vars(options), slide=slide, manifest=manifest, slide_facts=slide_block(slide),
        role=CMU1_ROLE if slide_is_real else ADHOC_ROLE, slide_is_real=slide_is_real,
    )


# --------------------------------------------------------------------------- --auto-select: upstream artefacts and picks
def _read_qc_rows(path: Path) -> list[dict[str, str]]:
    try:
        with open(path, encoding="utf-8-sig", newline="") as handle:
            return [dict(row) for row in csv.DictReader(handle)]
    except (OSError, UnicodeDecodeError, csv.Error):
        raise BenchmarkExit(EXIT_USAGE, "config", "the --qc-csv file cannot be read") from None


def _read_pinned_file(path: Path, what: str) -> tuple[bytes, str]:
    """The bytes and sha256 of a pinned file whose ``"<sha>  <name>"`` sidecar must agree (exit 3 otherwise)."""
    try:
        data = path.read_bytes()
    except OSError:
        raise BenchmarkExit(EXIT_INTEGRITY, f"{what}_unreadable", f"the {what} file cannot be read") from None
    sha = hashlib.sha256(data).hexdigest()
    try:
        recorded = path.with_name(path.name + ".sha256").read_text(encoding="utf-8").split()[0]
    except (OSError, IndexError):
        raise BenchmarkExit(EXIT_INTEGRITY, f"{what}_sidecar_missing",
                            f"the {what} file has no readable .sha256 sidecar") from None
    if recorded != sha:
        raise BenchmarkExit(EXIT_INTEGRITY, f"{what}_sidecar_mismatch", f"the {what} file differs from its .sha256 sidecar")
    return data, sha


def _load_registry(path: Path, task: Any, dataset: Any) -> SimpleNamespace:
    """The pinned Phase 7 extraction registry (07 D-09), verified against the task and dataset; rows keyed by slide id."""
    data, sha = _read_pinned_file(path, "extractions")
    try:
        payload = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise BenchmarkExit(EXIT_INTEGRITY, "extractions_unreadable", "the extraction registry is not valid JSON") from None
    if not isinstance(payload, dict) or payload.get("schema") != cohort_batch.COHORT_EXTRACTIONS_SCHEMA:
        raise BenchmarkExit(EXIT_INTEGRITY, "extractions_schema",
                            f"the extraction registry is not a {cohort_batch.COHORT_EXTRACTIONS_SCHEMA} file")
    rows = payload.get("slides")
    if not isinstance(rows, list) or not rows or not all(
        isinstance(r, dict) and all(isinstance(r.get(k), str) for k in ("slide_id", "partition", "extraction_id"))
        and isinstance(r.get("patch_count"), int) and not isinstance(r.get("patch_count"), bool)
        and isinstance(r.get("feature_id"), str) and _FEATURE_ID.fullmatch(r["feature_id"]) for r in rows
    ):
        raise BenchmarkExit(EXIT_INTEGRITY, "extractions_unreadable", "the extraction registry has no valid slide rows")
    by_id = {r["slide_id"]: r for r in rows}
    if len(by_id) != len(rows):
        raise BenchmarkExit(EXIT_INTEGRITY, "extractions_unreadable", "the extraction registry repeats a slide id")
    if payload.get("task_id") != task.task_id or payload.get("dataset_sha256") != dataset.sha256:
        raise BenchmarkExit(EXIT_INTEGRITY, "extractions_mismatch", "the extraction registry belongs to another task or dataset")
    known = dataset.by_slide_id()
    foreign = [slide_id for slide_id in by_id if slide_id not in known]
    if foreign:
        raise BenchmarkExit(EXIT_INTEGRITY, "extractions_mismatch",
                            f"{len(foreign)} registry slide(s) are not in the labeled dataset")
    return SimpleNamespace(sha256=sha, rows=rows, by_id=by_id)


def _verify_split(path: Path, dataset: Any) -> str:
    """The sha256 of the frozen split once its sidecar and its content agree with the dataset (EVALUATION 3.2)."""
    _, sha = _read_pinned_file(path, "split")
    try:
        load_cv_split(path, dataset)
    except CVSplitError:
        raise BenchmarkExit(EXIT_INTEGRITY, "split_integrity", "the frozen split does not match the dataset") from None
    return sha


def _cohort_counts(qc_rows: list[dict[str, str]], registry_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """``total_patches`` and the per-compression patch sums of the whole registry joined to the QC compression."""
    compression_of = {row.get("slide_id", ""): (row.get("compression") or "").strip() for row in qc_rows}
    by_compression = dict.fromkeys(COMPRESSIONS, 0)
    for row in registry_rows:
        compression = compression_of.get(row["slide_id"])
        if compression not in by_compression:
            raise BenchmarkExit(EXIT_INTEGRITY, "projection_compression",
                                "a registry slide is missing from the QC table or is neither JPEG nor J2K: the "
                                "per-compression cohort projection would be incomplete")
        by_compression[compression] += row["patch_count"]
    return {"total_patches": sum(by_compression.values()),
            "by_compression": {c: {"patches": n} for c, n in by_compression.items()}}


def _pick(qc_rows: list[dict[str, str]], registry_rows: list[dict[str, Any]], *, compression: str,
          allow_relax: bool, label: str) -> tuple[str, dict[str, Any]]:
    """One D-42 pick; no candidate prints ``BLOCKED`` and exits 2, a vocabulary drift exits 3 (never a test slide)."""
    try:
        return cohort_batch.select_benchmark_slide(
            qc_rows, registry_rows, mag_class="40x", compression=compression, allow_relax=allow_relax,
        )
    except LookupError as exc:
        print(f"BLOCKED: {label}: {exc}", flush=True)
        raise BenchmarkExit(EXIT_USAGE, "blocked", f"{label}: {exc}") from None
    except ValueError as exc:
        raise BenchmarkExit(EXIT_INTEGRITY, "qc_inconsistent", f"the QC table and the registry disagree: {exc}") from None


def _resolve_cohort_slide(
    label: str, slide_id: str, selection: dict[str, Any], *, dataset: Any, registry: SimpleNamespace,
    qc_by_id: dict[str, dict[str, str]], data_dir: Path, manifests_root: Path, need_resnet_cache: bool,
) -> SimpleNamespace:
    """The slide path (in memory only), the verified Phase 2 manifest and the QC facts of one picked slide."""
    row = registry.by_id[slide_id]
    sample = dataset.by_slide_id()[slide_id]
    slide = data_dir / sample.slide_ref
    if not slide.is_file():
        raise BenchmarkExit(EXIT_USAGE, "precondition_missing", f"the {label} development slide file is missing "
                            "under --data-dir", reason="slide_missing")
    manifest_dir = manifests_root / slide_id / row["extraction_id"]
    if not manifest_dir.is_dir():
        raise BenchmarkExit(EXIT_MISSING_FEATURES, "missing_features",
                            f"the Phase 2 manifest of the {label} development slide is absent under --manifests-root",
                            reason="manifest_missing")
    try:
        manifest = load_patch_manifest(manifest_dir)
    except (PatchManifestError, OSError, KeyError):
        raise BenchmarkExit(EXIT_MISSING_FEATURES, "missing_features",
                            f"the Phase 2 manifest of the {label} development slide is unreadable",
                            reason="manifest_unreadable") from None
    if (manifest.slide_id, manifest.extraction_id, manifest.patch_count) != (
        slide_id, row["extraction_id"], row["patch_count"]
    ):
        raise BenchmarkExit(EXIT_INTEGRITY, "manifest_mismatch",
                            f"the manifest of the {label} development slide disagrees with the extraction registry")
    if need_resnet_cache and not (
        features_root(manifests_root, slide_id) / row["feature_id"] / FEATURE_MANIFEST
    ).is_file():
        raise BenchmarkExit(EXIT_MISSING_FEATURES, "missing_features",
                            f"the {DEFAULT_ENCODER_ID} cache of the {label} development slide is absent under "
                            "--manifests-root", reason="resnet_cache_missing")
    qc = qc_by_id[slide_id]
    return SimpleNamespace(
        label=label, slide_id=slide_id, slide=slide, manifest=manifest, selection=selection, feature_id=row["feature_id"],
        slide_facts={
            "mpp_x": _float_or_none(qc.get("mpp_x")), "mag_class": (qc.get("mag_class") or "").strip(),
            "objective_power": _float_or_none(qc.get("objective_power")),
            "compression": (qc.get("compression") or "").strip(),
        },
    )


def _prepare_auto(args: argparse.Namespace) -> SimpleNamespace:
    """Gate the upstream artefacts, pick the JPEG and J2K development slides and resolve them (all torch-free, no lease).

    The slide paths exist only in memory (R-27); every message names a role, never a slide.
    """
    options = _validated_options(args)
    try:
        task_path = _resolve(args.task_config)
        qc_path = _resolve(args.qc_csv)
        registry_path = _resolve(args.extractions_in)
        split_path = _resolve(args.split_file)
        data_dir = _resolve(args.data_dir) if args.data_dir is not None else raw_data_dir()
        manifests_root = _resolve(args.manifests_root) if args.manifests_root is not None else default_processed_dir()
    except PathConfigError as exc:
        raise BenchmarkExit(EXIT_USAGE, "config", str(exc)) from None
    # upstream first: 06-03 QC, then the 07-01 registry, then the 07-02 split freeze (existence before content)
    if not qc_path.is_file():
        raise BenchmarkExit(EXIT_USAGE, "precondition_missing",
                            "the --qc-csv file does not exist: finish 06-03 (the slide QC that writes slides_qc.csv) first")
    if not registry_path.is_file():
        raise BenchmarkExit(EXIT_USAGE, "precondition_missing",
                            "the --extractions-in registry does not exist: run 07-01 (the real prepare run that writes "
                            "cohort_extractions_v1.json) first")
    if not split_path.is_file():
        raise BenchmarkExit(EXIT_USAGE, "precondition_missing",
                            "the --split-file does not exist: run the 07-02 split freeze (cv_split_v1.json) first")
    if not task_path.is_file():
        raise BenchmarkExit(EXIT_USAGE, "config", "the --task-config file does not exist")
    try:
        task = load_task_config(task_path)
        if task.dataset_manifest is None:
            raise BenchmarkExit(EXIT_USAGE, "config", "the task config must set dataset_manifest")
        dataset = load_labeled_dataset(task.dataset_manifest, task, data_dir=data_dir)
    except (TaskConfigError, LabelValidationError) as exc:
        raise BenchmarkExit(EXIT_USAGE, "config", str(exc)) from None
    except OSError:
        raise BenchmarkExit(EXIT_USAGE, "config", "the label table of the task config cannot be read") from None
    qc_rows = _read_qc_rows(qc_path)
    registry = _load_registry(registry_path, task, dataset)
    split_sha = _verify_split(split_path, dataset)

    jpeg_id, jpeg_selection = _pick(qc_rows, registry.rows, compression="JPEG", allow_relax=True, label="JPEG")
    j2k_id, j2k_selection = _pick(qc_rows, registry.rows, compression="J2K", allow_relax=False, label="J2K")
    qc_by_id = {row.get("slide_id", ""): row for row in qc_rows}
    resnet_requested = DEFAULT_ENCODER_ID in options.encoder_ids
    common = {"dataset": dataset, "registry": registry, "qc_by_id": qc_by_id, "data_dir": data_dir,
              "manifests_root": manifests_root}
    jpeg = _resolve_cohort_slide("JPEG", jpeg_id, jpeg_selection, need_resnet_cache=resnet_requested, **common)
    j2k = _resolve_cohort_slide("J2K", j2k_id, j2k_selection, need_resnet_cache=False, **common)

    options.compare_cache = options.compare_cache or (manifests_root if resnet_requested else None)
    options.expected = {DEFAULT_ENCODER_ID: jpeg.feature_id} if resnet_requested else {}
    options.auto = SimpleNamespace(
        j2k=j2k, registry_sha=registry.sha256, split_sha=split_sha, counts=_cohort_counts(qc_rows, registry.rows),
        thermal_minutes=args.thermal_minutes, thermal_interval_s=args.thermal_interval_s,
        partitions={jpeg.slide_id: registry.by_id[jpeg.slide_id]["partition"],
                    j2k.slide_id: registry.by_id[j2k.slide_id]["partition"]},
    )
    return SimpleNamespace(
        **vars(options), slide=jpeg.slide, manifest=jpeg.manifest, slide_facts=jpeg.slide_facts, role=TCGA_ROLE,
        selection=jpeg.selection, slide_is_real=True,  # an --auto-select cohort pick is a real slide
    )


# --------------------------------------------------------------------------- --multi: measurements
def _loader_kwargs(batch_size: int, num_workers: int, pin_memory: bool) -> dict[str, Any]:
    kw: dict[str, Any] = {"batch_size": batch_size, "num_workers": num_workers, "shuffle": False,
                          "pin_memory": pin_memory, "drop_last": False}
    if num_workers:
        kw["prefetch_factor"] = 2
    return kw


def measure_read_throughput(plan: SimpleNamespace, subset: int, num_workers: int, gpu_probe, *,
                            cold: bool = False) -> dict[str, Any]:
    """Raw uint8 read throughput of the first ``subset`` rows at one worker count, inside the D-49 sampler.

    ``cold`` drops the slide's page cache first and labels the row ``cold: true`` only if that worked.
    """
    count_rows = min(subset, plan.manifest.patch_count)
    ds = ManifestPatchDataset(plan.slide, plan.manifest, raw=True, indices=range(count_rows))
    cold_label = drop_page_cache(plan.slide) if cold else False
    try:
        with ProcessTreeMemorySampler(SAMPLER_INTERVAL_S, gpu_probe=gpu_probe) as sampler:
            t0 = time.perf_counter()
            count = sum(len(rows) for _, rows in DataLoader(ds, **_loader_kwargs(32, num_workers, False)))
            seconds = time.perf_counter() - t0
    finally:
        ds.close()
    return {
        "num_workers": num_workers, "patches": count, "seconds": round(seconds, 3),
        "patches_per_second": _rate(count, seconds), "cold": cold_label, "memory": sampler.summary(),
    }


def measure_reads(view: SimpleNamespace, subset: int, workers_list, probe, *, cold_then_warm: bool) -> list[dict[str, Any]]:
    """One read pass per worker count, or (TCGA mode) a cold pass followed by a warm repeat for each."""
    rows = []
    for workers in workers_list:
        if cold_then_warm:
            rows.append(measure_read_throughput(view, subset, workers, probe, cold=True))
        rows.append(measure_read_throughput(view, subset, workers, probe))
    for row in rows:
        _log(json.dumps({k: row[k] for k in ("num_workers", "cold", "patches", "seconds", "patches_per_second")}))
    return rows


def config_groups(encoder_ids: list[str]) -> list[list[str]]:
    """Each single encoder, the dual pair (both new ids requested) and the full set, without duplicates."""
    groups: list[list[str]] = [[eid] for eid in encoder_ids]
    dual = [eid for eid in encoder_ids if eid in DUAL_ENCODERS]
    if len(dual) == len(DUAL_ENCODERS):
        groups.append(dual)
    if len(encoder_ids) > 1 and encoder_ids not in groups:
        groups.append(list(encoder_ids))
    return groups


class _EncodePass:
    """The production batch step for a group of encoders: one device move, one preprocess per fingerprint, every encode."""

    def __init__(self, encoders: list[Any], *, batch_size: int, num_workers: int, args_device: str) -> None:
        self.encoders = encoders
        self.resolved = encoders[0].resolved_device
        self.device = encoders[0].device
        self.use_cuda = self.resolved.is_cuda
        cfg = FeatureExtractionConfig(batch_size=batch_size, num_workers=num_workers, device=args_device)
        self.precisions = {i: resolve_precision(effective_precision(enc, cfg), enc.resolved_device)
                           for i, enc in enumerate(encoders)}
        self.groups: dict[str, list[int]] = {}
        for i, enc in enumerate(encoders):
            self.groups.setdefault(enc.preprocessing.fingerprint(), []).append(i)
        self.encode_seconds = [0.0] * len(encoders)

    def one_batch(self, raw: torch.Tensor, *, timed: bool) -> float:
        """Encode one raw uint8 batch with every encoder; returns the preprocessing seconds."""
        prep_total = 0.0
        on_device = raw.to(self.device, non_blocking=self.use_cuda)
        for group in self.groups.values():
            t_prep = time.perf_counter()
            x = preprocess_uint8_batch(on_device, self.encoders[group[0]].preprocessing)
            if self.use_cuda:
                torch.cuda.synchronize(self.device)
            prep_total += time.perf_counter() - t_prep
            for i in group:
                t_enc = time.perf_counter()
                self.encoders[i].encode_batch(x, self.precisions[i][0]).cpu()
                if timed:
                    self.encode_seconds[i] += time.perf_counter() - t_enc
        return prep_total


def measure_config(
    plan: SimpleNamespace, encoders: list[Any], *, batch_size: int, num_workers: int, subset: int,
    args_device: str, gpu_probe, cold: bool = False,
) -> dict[str, Any]:
    """Time one raw-loader pass of ``subset`` rows for a group of encoders, exactly as the production pass does.

    Each batch is moved to the device once, preprocessed once per preprocessing fingerprint and encoded by every
    encoder with its effective precision.  One warm-up batch is excluded from the timing.  ``cold`` drops the slide's
    page cache after the warm-up batch and labels the entry ``cold: true`` only if that worked.
    """
    runner = _EncodePass(encoders, batch_size=batch_size, num_workers=num_workers, args_device=args_device)
    device, use_cuda = runner.device, runner.use_cuda
    ds = ManifestPatchDataset(plan.slide, plan.manifest, raw=True,
                              indices=range(min(subset, plan.manifest.patch_count)))
    try:
        warm = next(iter(DataLoader(ds, batch_size=batch_size)))[0]
        runner.one_batch(warm, timed=False)
        if use_cuda:
            torch.cuda.synchronize(device)
            torch.cuda.reset_peak_memory_stats(device)
        cold_label = drop_page_cache(plan.slide) if cold else False
        loader = DataLoader(ds, **_loader_kwargs(batch_size, num_workers, use_cuda))
        with ProcessTreeMemorySampler(SAMPLER_INTERVAL_S, gpu_probe=gpu_probe) as sampler:
            count = 0
            read_wait = 0.0
            preprocess = 0.0
            started = time.perf_counter()
            t_wait = started
            for raw, rows in loader:
                read_wait += time.perf_counter() - t_wait
                preprocess += runner.one_batch(raw, timed=True)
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
        "precision": {enc.encoder_id: runner.precisions[i][1] for i, enc in enumerate(encoders)},
        "patches": count,
        "seconds": round(seconds, 3),
        "patches_per_second": _rate(count, seconds),
        "read_wait_share": round(read_wait / max(seconds, 1e-9), 4),
        "per_encoder_encode_seconds": {enc.encoder_id: round(runner.encode_seconds[i], 3) for i, enc in enumerate(encoders)},
        "preprocess_seconds": round(preprocess, 3),
        "peak_gpu_memory_allocated_mib": round(torch.cuda.max_memory_allocated(device) / 2**20, 1) if use_cuda else None,
        "peak_gpu_memory_reserved_mib": round(torch.cuda.max_memory_reserved(device) / 2**20, 1) if use_cuda else None,
        "main_process_peak_rss_mib": main_process_peak_rss_mib(),
        "memory": sampler.summary(),
        "cold": cold_label,
    }


def measure_thermal(plan: SimpleNamespace, encoders: list[Any], args: argparse.Namespace, gpu_probe) -> dict[str, Any]:
    """Loop the dual config over every row of the JPEG slide for ``--thermal-minutes`` (warm: the cache fills on purpose).

    ``read_wait_share`` is recorded per window so a rate that rises because the page cache warms up is not mistaken for
    the absence of thermal drift (Pitfall 5).  The D-49 sampler runs around the loop; the committed thermal shape has
    no memory slot, so its summary is not stored.
    """
    batch_size = plan.batch_sizes[0]
    runner = _EncodePass(encoders, batch_size=batch_size, num_workers=THERMAL_WORKERS, args_device=args.device)
    ds = ManifestPatchDataset(plan.slide, plan.manifest, raw=True, indices=range(plan.manifest.patch_count))

    def batches():
        while True:  # one DataLoader per epoch over every manifest row
            loader = DataLoader(ds, **_loader_kwargs(batch_size, THERMAL_WORKERS, runner.use_cuda))
            t_wait = time.monotonic()
            for raw, rows in loader:
                wait = time.monotonic() - t_wait
                runner.one_batch(raw, timed=False)
                yield int(rows.shape[0]), wait
                t_wait = time.monotonic()

    try:
        runner.one_batch(next(iter(DataLoader(ds, batch_size=batch_size)))[0], timed=False)  # warm-up, not recorded
        stream = batches()
        with ProcessTreeMemorySampler(SAMPLER_INTERVAL_S, gpu_probe=gpu_probe):
            result = thermal_loop(lambda: next(stream), minutes=args.thermal_minutes, interval_s=args.thermal_interval_s)
        stream.close()
    finally:
        ds.close()
    return result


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


def honesty_level(encoders: list[Any], weights_dir: Path, *, slide_is_real: bool, device_is_cuda: bool) -> str:
    """``REAL-VERIFIED`` only for a real slide on CUDA with catalogue encoders whose weights sha256 matches the pin.

    A slide other than the CMU-1 reference / an ``--auto-select`` pick, or a CPU run, is ``SYNTHETIC-TESTED`` whatever
    the weights are (the committed numbers are CUDA measurements of real slides; nothing else may carry the label).
    """
    if not (slide_is_real and device_is_cuda):
        return "SYNTHETIC-TESTED"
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

    tcga = plan.auto is not None
    _log("== raw patch read throughput")
    read_rows = measure_reads(plan, args.subset, plan.read_workers, probe, cold_then_warm=tcga)

    _log("== read + encode configurations")
    configs = measure_config_grid(plan, plan, args, by_id, plan.workers_list, probe, cold=tcga)

    _log("== cold multi-encoder extraction and cache hit")
    temp = tempfile.TemporaryDirectory() if plan.processed_dir is None else None
    try:
        processed = Path(temp.name) if temp is not None else plan.processed_dir
        run_cfg = FeatureExtractionConfig(batch_size=plan.batch_sizes[0], num_workers=plan.workers_list[0],
                                          device=args.device)
        version = slide_file_version(plan.slide)
        drop_page_cache(plan.slide)  # the extraction is named and measured cold: its slide reads start from disk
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
    measured = {
        "idle": idle, "host": host, "read_throughput": read_rows, "configs": configs,
        "full_extraction": full_extraction, "resnet_parity": resnet_parity, "parity_ids": parity_ids,
        "precision_parity": precision_parity, "feature_ids": feature_ids,
        "honesty": honesty_level(encoders, plan.weights_dir, slide_is_real=plan.slide_is_real,
                                 device_is_cuda=bool(resolved.is_cuda)),
        "j2k": None, "j2k_feature_ids": None, "thermal": None,
    }
    if plan.auto is not None:
        _log("== J2K development slide")
        measured["j2k"] = measure_j2k(plan, args, by_id, probe)
        measured["j2k_feature_ids"] = {
            enc.encoder_id: build_feature_identity(plan.auto.j2k.manifest, enc).feature_id() for enc in encoders
        }
        if args.thermal_minutes > 0:
            _log(f"== thermal loop ({args.thermal_minutes:g} min, dual config over the JPEG slide)")
            dual = [by_id[eid] for eid in plan.encoder_ids if eid in DUAL_ENCODERS]
            measured["thermal"] = measure_thermal(plan, dual, args, probe)
    measured["hold_seconds"] = round(time.perf_counter() - hold_start, 3)
    return measured


def measure_config_grid(
    view: SimpleNamespace, plan: SimpleNamespace, args: argparse.Namespace, by_id: dict[str, Any],
    workers_list: list[int] | tuple[int, ...], probe, *, cold: bool = False,
) -> list[dict[str, Any]]:
    """Every config group (singles, dual pair, full set) per batch size and worker count over ``view``'s slide.

    ``cold`` (TCGA mode) makes every entry a cold pass: the overnight cohort run reads cold, so the read-wait share the
    D-43 worker rule looks at must not come from a warm page cache.
    """
    configs = []
    for batch_size in plan.batch_sizes:
        for num_workers in workers_list:
            for group in config_groups(plan.encoder_ids):
                entry = measure_config(
                    view, [by_id[eid] for eid in group], batch_size=batch_size, num_workers=num_workers,
                    subset=args.subset, args_device=args.device, gpu_probe=probe, cold=cold,
                )
                configs.append(entry)
                _log(json.dumps({k: entry[k] for k in ("encoders", "batch_size", "num_workers", "patches_per_second")}))
    return configs


def measure_j2k(plan: SimpleNamespace, args: argparse.Namespace, by_id: dict[str, Any], probe) -> dict[str, Any]:
    """The required J2K development slide (session decision 2): raw reads and every config at 2 and 4 workers.

    The dual configs at both worker counts are what ``cohort_parameters`` reads; the singles and the full set are
    measured with them so the block has the same shape as the JPEG slide's ``configs``.
    """
    j2k = plan.auto.j2k
    view = SimpleNamespace(slide=j2k.slide, manifest=j2k.manifest)
    return {
        "slide_role": J2K_ROLE, "patch_count": j2k.manifest.patch_count, "slide": j2k.slide_facts,
        "selection": j2k.selection,
        "read_throughput": measure_reads(view, args.subset, RULE_WORKERS, probe, cold_then_warm=True),
        "configs": measure_config_grid(view, plan, args, by_id, RULE_WORKERS, probe, cold=True),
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
        "slide_role": plan.role,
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
        "thermal": measured["thermal"],
        "cohort_projection": None,
        "selection": plan.selection if plan.auto is not None else None,
        "j2k": measured["j2k"],
        "comparison_to_research": COMPARISON_TO_RESEARCH,
    }


def _project_cohort(payload: dict[str, Any], plan: SimpleNamespace) -> dict[str, Any]:
    """Fill ``cohort_projection`` through ``cohort_parameters`` (D-43 rule); returns the rule's full result."""
    counts = plan.auto.counts
    payload["cohort_projection"] = {"total_patches": counts["total_patches"],
                                    "by_compression": {c: dict(v) for c, v in counts["by_compression"].items()}}
    try:
        params = cohort_parameters(payload)
    except ValueError as exc:
        raise BenchmarkExit(EXIT_USAGE, "cohort_projection", f"the cohort projection cannot be computed: {exc}") from None
    payload["cohort_projection"] = {
        "total_patches": counts["total_patches"],
        "by_compression": {
            c: {"patches": counts["by_compression"][c]["patches"], "dual_patches_per_second": params["dual_patches_per_second"][c]}
            for c in COMPRESSIONS
        },
        "num_workers": params["num_workers"],
        "projected_hours_dual": params["projected_hours_dual"],
        "split_across_nights": params["split_across_nights"],
    }
    return params


def _sidecars(plan: SimpleNamespace, measured: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """One id sidecar per role: the payload's own role first, then the J2K role in TCGA mode."""
    auto = plan.auto
    pins = {"cv_split_sha256": auto.split_sha, "cohort_extractions_sha256": auto.registry_sha} if auto else {
        "cv_split_sha256": None, "cohort_extractions_sha256": None}
    sidecars = {plan.role: build_ids_sidecar(
        slide_role=plan.role, slide_id=plan.manifest.slide_id, extraction_id=plan.manifest.extraction_id,
        patch_count=plan.manifest.patch_count, feature_ids=measured["feature_ids"], resnet_parity=measured["parity_ids"],
        partition=auto.partitions[plan.manifest.slide_id] if auto else None, **pins,
    )}
    if auto:
        j2k = auto.j2k
        sidecars[J2K_ROLE] = build_ids_sidecar(
            slide_role=J2K_ROLE, slide_id=j2k.slide_id, extraction_id=j2k.manifest.extraction_id,
            patch_count=j2k.manifest.patch_count, feature_ids=measured["j2k_feature_ids"], resnet_parity=None,
            partition=auto.partitions[j2k.slide_id], **pins,
        )
    return sidecars


def _run_multi(args: argparse.Namespace, plan: SimpleNamespace) -> int:
    with gpu_session(
        device=args.device, mode=args.gpu_lease, holder_kind="cli",
        holder_id=f"benchmark_feature_extraction:{os.getpid()}", purpose="benchmark", wait_s=args.lease_wait_s,
        ollama_host=args.ollama_host, min_free_bytes=int(args.min_free_vram_gib * 1024**3),
    ) as session:
        measured = measure_multi(plan, args, session)
        software = software_versions()
    payload = _build_payload(plan, measured, session, software)
    rule = _project_cohort(payload, plan) if plan.auto is not None else None
    extra_inputs = ([artifact_ref("cv_split_v1", plan.auto.split_sha),
                     artifact_ref("cohort_extractions_v1", plan.auto.registry_sha)] if plan.auto is not None else [])
    try:
        digests = write_benchmark_artifacts(payload, _sidecars(plan, measured), committed_path=plan.output,
                                            extra_inputs=extra_inputs)
    except BenchmarkArtifactError as exc:
        code = EXIT_INTEGRITY if exc.code == "privacy_leak" else EXIT_USAGE
        raise BenchmarkExit(code, exc.code, str(exc)) from None
    summary: dict[str, Any] = {
        "gpu_session": session.summary(),
        "slide_role": plan.role,
        "slide_id": plan.manifest.slide_id,
        "artifact_sha256": digests,
        "resolved_paths": resolved_paths_summary(
            output=plan.output, weights_dir=plan.weights_dir, gpu_lock=gpu_lock_path(), sidecar_dir=sidecar_dir()),
    }
    if plan.auto is not None:
        summary["j2k"] = {"slide_role": J2K_ROLE, "slide_id": plan.auto.j2k.slide_id}
        summary["cohort_rule"] = {k: rule[k] for k in ("num_workers", "rule", "read_wait_share_w2", "memory_ok_w4")}
    print(json.dumps(summary))
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.auto_select is not None:
        args.multi = True  # the TCGA benchmark is a --multi benchmark
    try:
        _check_slide_flags(args)
        try:
            validate_lease_mode(args.gpu_lease, args.device)  # before any CUDA call (R-26)
        except GpuLeaseConfigError as exc:
            if args.multi:
                raise BenchmarkExit(EXIT_USAGE, "gpu_lease_config", str(exc)) from None
            print(str(exc), file=sys.stderr)
            return 2
        plan = (_prepare_auto(args) if args.auto_select is not None else _prepare_multi(args)) if args.multi else None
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
