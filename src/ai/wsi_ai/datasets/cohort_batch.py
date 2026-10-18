"""Torch-free decisions of the TCGA-NSCLC batch preparation (Phase 7, D-05..D-09, BAS-01).

``experiments/prepare_features.py`` is thin glue over this module; every decision that can be taken
without a slide lives here and is unit-tested at its boundaries: pilot selection, the D-07 failure
taxonomy and routing, error redaction, runtime aggregates, the worker-trial rule, the committed pilot
benchmark builder, the registry checks and the pinned-extraction writer.

Imports the standard library plus ``wsi_ai.privacy``, ``wsi_ai.datasets.tcga_nsclc``,
``wsi_ai.runtime.paths`` and ``wsi_ai.tasks.labels`` only: no torch, no openslide, no imaging module.
The Phase 8 coverage verifier imports ``wsi_ai.features.feature_store`` and
``wsi_ai.imaging.patch_manifest`` lazily inside its functions (both are torch-free).
Exceptions raised by the heavy modules are recognised by class name over ``type(exc).__mro__``, never
by importing them and never by message text.

Privacy: the committed pilot benchmark carries role labels (``pilot_01``..), aggregates and one
:func:`wsi_ai.privacy.artifact_ref` only.  The role -> ``slide_id`` map stays in the git-ignored prepare
report (R-43, XR-09).
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import random
import re
import statistics
from collections.abc import Iterable, Iterator, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from wsi_ai import privacy
from wsi_ai.datasets.tcga_nsclc import (
    NOT_REPLACEABLE_PREPARE_CODES,
    PREPARE_FAILURE_REASONS,
)
from wsi_ai.runtime.paths import assert_no_absolute_paths

# --------------------------------------------------------------------------- constants
PREPARE_REPORT_SCHEMA = "prepare-report/1.0"
COHORT_EXTRACTIONS_SCHEMA = "cohort-extractions/1.0"
COHORT_FEATURES_SCHEMA = "cohort-features/1.0"
#: File name of the coverage registry under ``splits_dir()/<task_id>/`` (08 D-39).
COHORT_FEATURES_FILE = "cohort_features_v1.json"
#: Per-slide coverage status of the cohort-features registry (D-39).
VERIFY_STATUSES = ("ok", "missing", "misaligned")
PILOT_BENCHMARK_SCHEMA = "bench-tcga-prepare/1.0"
#: Logical name (file stem of the git-ignored pilot report) the committed benchmark cites.
PILOT_REPORT_ARTIFACT = "tcga_nsclc_prepare_resnet_pilot_v1_prepare_report"
#: ``estimates_ledger.json`` entry ids the measured pilot replaces (pointer approach, RESEARCH Q6).
REPLACED_ESTIMATES = ("patches_per_slide", "j2k_decode_patches_per_s")

HONESTY_LEVELS = ("REAL-VERIFIED", "SYNTHETIC-TESTED")
DEV_SPLITS = frozenset({"train", "val"})

#: Keys of ``PHASE7_PILOT["patch_config"]`` (committed shape, XR-09).
PILOT_PATCH_CONFIG_KEYS = (
    "target_mpp",
    "output_size",
    "mpp_tolerance",
    "min_tissue_fraction",
    "max_patches",
    "min_patches",
    "batch_size",
    "precision",
    "num_workers",
)
#: Keys of one committed pilot row (D-08): numbers and acquisition kind, no id, key, name or path.
PILOT_ROW_KEYS = (
    "role",
    "patch_count",
    "grid_candidates",
    "manifest_seconds",
    "extract_seconds",
    "patches_per_second",
    "read_wait_share",
    "peak_gpu_memory_allocated_bytes",
    "process_peak_rss_bytes",
    "from_cache",
    "error_code",
    "mpp",
    "mag_class",
    "compression",
)


# --------------------------------------------------------------------------- small helpers
def _text(row: Mapping[str, Any], key: str) -> str:
    value = row.get(key)
    return "" if value is None else str(value).strip()


def _number(value: Any) -> float | None:
    """A finite float from a number or a numeric string; None for blank, bool or unparsable input."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _is_ok(row: Mapping[str, Any]) -> bool:
    """A prepare-report row (``status``) or a committed pilot row (``error_code``) that succeeded."""
    if "status" in row:
        return row.get("status") == "ok"
    return row.get("error_code") is None


def _nearest_rank(values: Sequence[float], fraction: float) -> float:
    ordered = sorted(values)
    rank = max(1, math.ceil(fraction * len(ordered) - 1e-12))
    return ordered[rank - 1]


# --------------------------------------------------------------------------- privacy delegate
def assert_public_json(obj: object) -> None:
    """Committed-JSON check (R-28, R-43): a pure delegate to ``privacy.assert_committed_json_clean``.

    The object is first round-tripped through JSON, so a non-serialisable value fails loudly and
    tuples are scanned as the lists they become on disk.  No flag and no pattern of its own: every
    leak rule is Phase 6's (06 WR-03).
    """
    privacy.assert_committed_json_clean(json.loads(json.dumps(obj)))


# --------------------------------------------------------------------------- pilot selection (D-08)
def _has_kind(row: Mapping[str, Any], kind: str) -> bool:
    """The rare acquisition kinds the pilot covers first: ``20x`` magnification class, ``J2K`` compression."""
    if kind == "20x":
        return _text(row, "mag_class").casefold() == "20x"
    return _text(row, "compression").casefold() == "j2k"


def select_pilot(
    qc_rows: Iterable[Mapping[str, Any]],
    *,
    task_id: str,
    n: int = 10,
    seed: int = 1337,
    class_order: Sequence[str] | None = None,
) -> list[str]:
    """The deterministic, class-balanced pilot: ``n // 2`` dev slides per class, classes in order.

    Eligible rows are dev rows (``split`` in train/val) that passed QC.  Per class the candidates are
    the sorted slide ids shuffled by ``random.Random(f"{seed}|pilot|{class}")``; then

    1. at most one ``mag_class == "20x"`` and one ``compression == "J2K"`` slide are taken first
       (skipped when a slide already picked has that kind),
    2. the rest is filled with at most one slide per ``site_id`` while possible,
    3. then in shuffle order without the site rule.

    Raises ``ValueError`` naming the class and its eligible count when a class cannot supply
    ``n // 2``.  ``task_id`` only names the task the pilot belongs to (it must be non-empty); the
    patient pseudonym lives in the prepare report, never here.
    """
    if not isinstance(task_id, str) or not task_id.strip():
        raise ValueError("task_id must be a non-empty string")
    if isinstance(n, bool) or not isinstance(n, int) or n <= 0 or n % 2:
        raise ValueError("n must be a positive even integer")
    rows = [dict(r) for r in qc_rows]
    classes = list(class_order) if class_order is not None else sorted({_text(r, "class_label") for r in rows} - {""})
    per_class = n // 2
    picked: list[str] = []
    for cls in classes:
        by_id = {
            _text(r, "slide_id"): r
            for r in rows
            if _text(r, "class_label") == cls and _text(r, "split") in DEV_SPLITS and _text(r, "qc_status") == "pass"
        }
        if len(by_id) < per_class:
            raise ValueError(f"class {cls} has {len(by_id)} eligible dev rows, needs {per_class}")
        order = sorted(by_id)
        random.Random(f"{seed}|pilot|{cls}").shuffle(order)
        chosen: list[str] = []

        for kind in ("20x", "J2K"):
            if any(_has_kind(by_id[s], kind) for s in chosen):
                continue
            first = next((s for s in order if s not in chosen and _has_kind(by_id[s], kind)), None)
            if first is not None and len(chosen) < per_class:
                chosen.append(first)
        used_sites = {_text(by_id[s], "site_id") for s in chosen}
        for slide_id in order:
            if len(chosen) >= per_class:
                break
            site = _text(by_id[slide_id], "site_id")
            if slide_id not in chosen and site not in used_sites:
                chosen.append(slide_id)
                used_sites.add(site)
        for slide_id in order:
            if len(chosen) >= per_class:
                break
            if slide_id not in chosen:
                chosen.append(slide_id)
        picked.extend(chosen)
    return picked


#: Phase 6 ``slides_qc.csv`` vocabulary the benchmark picker validates (D-42).
_QC_STATUSES = frozenset({"pass", "fail"})
_MAG_CLASSES = frozenset({"40x", "20x", "other", "unknown"})
_COMPRESSIONS = frozenset({"JPEG", "J2K", "other", "unknown"})
_QC_SPLITS = frozenset({"train", "val", "test"})
_REGISTRY_PARTITIONS = frozenset({"dev", "test"})


def _check_vocabulary(value: str, allowed: frozenset[str], column: str) -> str:
    if value not in allowed:
        raise ValueError(f"unknown {column} {value!r}; expected one of {sorted(allowed)}")
    return value


def select_benchmark_slide(
    qc_rows: Iterable[Mapping[str, Any]],
    extraction_rows: Iterable[Mapping[str, Any]],
    *,
    mag_class: str = "40x",
    compression: str = "JPEG",
    allow_relax: bool = True,
) -> tuple[str, dict[str, Any]]:
    """The D-42 benchmark slide: the median-sized dev slide of one acquisition kind.

    ``qc_rows`` are Phase 6 ``slides_qc.csv`` rows, ``extraction_rows`` the pinned Phase 7 registry
    (``slide_id``, ``partition``, ``patch_count``); they are joined on ``slide_id`` and the partition
    comes from the registry.  Candidates are registry partition ``dev``, ``qc_status`` ``pass``, ``split``
    ``train``/``val`` and the asked ``mag_class``/``compression``.  The pick minimises
    ``(abs(patch_count - statistics.median(candidate counts)), slide_id)`` so ties go to the smallest id.

    With no candidate and ``allow_relax`` the compression filter is dropped and ``compression_relaxed`` is
    true; with ``allow_relax=False`` (the required J2K slide: ``compression="J2K"``) nothing is ever
    substituted.  No candidate at all raises ``LookupError``.  Unknown Phase 6 vocabulary in a joined qc row
    or in the arguments, or a qc split that disagrees with the registry partition, raises ``ValueError``.

    Returns ``(slide_id, {rule, mag_class, compression, compression_relaxed, n_candidates})``; barcodes
    and GDC ids of the qc rows never leave this function (T-08-10).
    """
    _check_vocabulary(mag_class, _MAG_CLASSES, "mag_class")
    _check_vocabulary(compression, _COMPRESSIONS, "compression")
    registry: dict[str, Mapping[str, Any]] = {}
    for row in extraction_rows:
        slide_id = _text(row, "slide_id")
        if slide_id in registry:
            raise ValueError("duplicate slide_id in the extraction registry")
        _check_vocabulary(_text(row, "partition"), _REGISTRY_PARTITIONS, "partition")
        registry[slide_id] = row
    seen: set[str] = set()
    pool: list[tuple[str, int, str, str]] = []  # (slide_id, patch_count, mag_class, compression) of dev, pass
    for row in qc_rows:
        slide_id = _text(row, "slide_id")
        if slide_id in seen:
            raise ValueError("duplicate slide_id in the qc rows")
        seen.add(slide_id)
        reg = registry.get(slide_id)
        if reg is None:
            continue
        qc_status = _check_vocabulary(_text(row, "qc_status"), _QC_STATUSES, "qc_status")
        mag = _check_vocabulary(_text(row, "mag_class"), _MAG_CLASSES, "mag_class")
        comp = _check_vocabulary(_text(row, "compression"), _COMPRESSIONS, "compression")
        split = _check_vocabulary(_text(row, "split"), _QC_SPLITS, "split")
        partition = _text(reg, "partition")
        if (split in DEV_SPLITS) != (partition == "dev"):
            raise ValueError("a qc split and the registry partition disagree for a slide")
        count = _number(reg.get("patch_count"))
        if partition != "dev" or qc_status != "pass" or mag != mag_class:
            continue
        if count is None or count < 0 or count != int(count):
            raise ValueError("patch_count must be a non-negative integer")
        pool.append((slide_id, int(count), mag, comp))

    candidates = [c for c in pool if c[3] == compression]
    relaxed = False
    if not candidates and allow_relax:
        candidates, relaxed = list(pool), True
    if not candidates:
        raise LookupError(f"no dev slide with mag_class {mag_class} and compression {compression}")
    median = statistics.median(c[1] for c in candidates)
    slide_id = min(candidates, key=lambda c: (abs(c[1] - median), c[0]))[0]
    return slide_id, {
        "rule": "D-42",
        "mag_class": mag_class,
        "compression": compression,
        "compression_relaxed": relaxed,
        "n_candidates": len(candidates),
    }


def pilot_roles(slide_ids: Sequence[str]) -> dict[str, str]:
    """``{"pilot_01": slide_id, ...}`` in list order (the git-ignored role -> id map)."""
    return {f"pilot_{index:02d}": slide_id for index, slide_id in enumerate(slide_ids, start=1)}


# --------------------------------------------------------------------------- failure taxonomy (D-07)
class PrepareCheckError(Exception):
    """A per-slide pre-check of the batch prepare failed; ``code`` is its D-07 failure code."""

    code = "internal_error"


class SlideMissingError(PrepareCheckError):
    code = "slide_missing"


class SlideIdMismatchError(PrepareCheckError):
    code = "slide_id_mismatch"


class NoMppError(PrepareCheckError):
    code = "no_mpp"


class MppPrecheckError(PrepareCheckError):
    code = "mpp_out_of_tolerance"


class TooFewPatchesError(PrepareCheckError):
    code = "too_few_patches"


class ManifestMissingError(PrepareCheckError):
    """The patch manifest a feature job needs is absent or unreadable (Phase 8)."""

    code = "manifest_missing"


class ManifestMismatchError(PrepareCheckError):
    """The patch manifest disagrees with the registry row it was resolved from (Phase 8)."""

    code = "manifest_mismatch"


#: The eleven D-07 codes.
FAILURE_CODES = (
    "slide_missing",
    "slide_unreadable",
    "slide_id_mismatch",
    "no_mpp",
    "mpp_out_of_tolerance",
    "candidate_cap_reached",
    "too_few_patches",
    "cuda_out_of_memory",
    "feature_cache_error",
    "manifest_error",
    "internal_error",
)
#: The Phase 8 codes (F-03): kept apart from the eleven above so ``FAILURE_CODES`` stays Phase 7's contract.
#: Every one is an engineering failure routed to ``fix_and_rerun``, never ``replace``.
FEATURE_FAILURE_CODES = (
    "manifest_missing",
    "manifest_mismatch",
    "encoder_unavailable",
    "device_unavailable",
    "gpu_busy",
)
#: Codes a replacement slide is drawn for: exactly the Phase 6 intake map (06 D-46).
REPLACEABLE_CODES = frozenset(PREPARE_FAILURE_REASONS)

#: Exception class name -> code, matched over ``type(exc).__mro__`` (never the message, never an import).
_FOREIGN_CLASS_CODES = {
    "MppOutOfToleranceError": "mpp_out_of_tolerance",
    "PatchCountLimitError": "candidate_cap_reached",
    "OpenSlideError": "slide_unreadable",
    "OpenSlideUnsupportedFormatError": "slide_unreadable",
    "ExtractionOOMError": "cuda_out_of_memory",
    "OutOfMemoryError": "cuda_out_of_memory",
    "FeatureCacheError": "feature_cache_error",
    "PatchManifestError": "manifest_error",
    "EncoderUnavailableError": "encoder_unavailable",
    "DeviceUnavailableError": "device_unavailable",
    "GpuBusyError": "gpu_busy",
}


def precheck_mpp(target_mpp: float, slide_mpp_x: float | None, slide_mpp_y: float | None, tolerance: float) -> None:
    """The D-07 MPP pre-check: a missing MPP is ``no_mpp``; ``target / slide < 1 - tol`` (either axis) fails."""
    for slide_mpp in (slide_mpp_x, slide_mpp_y):
        value = _number(slide_mpp)
        if value is None or value <= 0:
            raise NoMppError("the slide has no usable MPP")
        if target_mpp / value < 1.0 - tolerance - 1e-12:
            raise MppPrecheckError("the slide resolution is outside the MPP tolerance")


def check_patch_count(n: int, min_patches: int) -> None:
    """Fewer than ``min_patches`` patches is ``too_few_patches``; exactly ``min_patches`` passes."""
    if n < min_patches:
        raise TooFewPatchesError(f"{n} patches, minimum {min_patches}")


def classify_failure(exc: BaseException) -> str:
    """The D-07 code of an exception, by type or class name only (the message is never read)."""
    if isinstance(exc, PrepareCheckError):
        return exc.code
    for cls in type(exc).__mro__:
        code = _FOREIGN_CLASS_CODES.get(cls.__name__)
        if code is not None:
            return code
    return "internal_error"


def route_failure(code: str) -> str:
    """``replace`` (Phase 6 add-failure loop), ``refetch`` (``slide_missing``) or ``fix_and_rerun``."""
    if code in REPLACEABLE_CODES:
        return "replace"
    if code == "slide_missing":
        return "refetch"
    if code in NOT_REPLACEABLE_PREPARE_CODES or code in FEATURE_FAILURE_CODES:
        return "fix_and_rerun"
    raise ValueError(f"unknown failure code {code!r}")


_FILE_NAME = re.compile(r"\.(?:svs|tiff?|csv|h5|pt|safetensors)(?![A-Za-z0-9])", re.IGNORECASE)
ERROR_MAX_CHARS = 300


def redact_error(exc: BaseException, slide_ref: str) -> str:
    """``"<ExceptionClass>: <message>"`` with every identity and path replaced by a placeholder (R-27, R-28).

    Token based by design (06-REVIEW WR-02), independent of the scanner: the slide ref and its file name
    become ``<slide>``; a whitespace-delimited token containing ``/`` or a backslash becomes ``<path>``;
    TCGA barcodes and GDC UUIDs become ``<barcode>`` / ``<uuid>``; a token naming a slide, table or
    tensor file becomes ``<file>``.  The result is cut to :data:`ERROR_MAX_CHARS` characters.
    """
    try:
        message = str(exc)
    except Exception:  # noqa: BLE001 - a hostile __str__ must not break the report
        message = ""
    text = f"{type(exc).__name__}: {message}"
    ref = str(slide_ref or "")
    for needle in sorted({ref, ref.replace("\\", "/").rsplit("/", 1)[-1]}, key=len, reverse=True):
        if needle:
            text = text.replace(needle, "<slide>")
    tokens = []
    for token in text.split():
        if "/" in token or "\\" in token:
            token = "<path>"
        else:
            token = privacy.TCGA_BARCODE.sub("<barcode>", token)
            token = privacy.GDC_UUID.sub("<uuid>", token)
            if _FILE_NAME.search(token):
                token = "<file>"
        tokens.append(token)
    return " ".join(tokens)[:ERROR_MAX_CHARS]


# --------------------------------------------------------------------------- runtime aggregates (D-08)
def read_wait_share(runtime: Mapping[str, Any] | None) -> float | None:
    """``main_process_wait_for_data_seconds / runtime_seconds`` of a cache-manifest runtime block."""
    if not runtime:
        return None
    wait = _number(runtime.get("main_process_wait_for_data_seconds"))
    total = _number(runtime.get("runtime_seconds"))
    if wait is None or total is None or total <= 0:
        return None
    return round(wait / total, 6)


def _values(rows: Iterable[Mapping[str, Any]], key: str) -> list[float]:
    return [v for v in (_number(r.get(key)) for r in rows) if v is not None]


def _int_if_whole(value: float | None) -> float | int | None:
    return int(value) if value is not None and float(value).is_integer() else value


def summarize_runtime(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """The D-08 ``aggregate`` (without the projection) over the ok rows only.

    No ok row: every value is ``None`` and ``"reason": "no ok rows"`` explains it.
    """
    ok = [r for r in rows if _is_ok(r)]
    patches = _values(ok, "patch_count")
    pps = _values(ok, "patches_per_second")
    wait = _values(ok, "read_wait_share")
    vram = _values(ok, "peak_gpu_memory_allocated_bytes")
    rss = _values(ok, "process_peak_rss_bytes")
    summary: dict[str, Any] = {
        "patches_per_slide": {
            "mean": round(statistics.fmean(patches), 4) if patches else None,
            "median": round(statistics.median(patches), 4) if patches else None,
            "p90": _int_if_whole(_nearest_rank(patches, 0.9)) if patches else None,
            "max": _int_if_whole(max(patches)) if patches else None,
        },
        "patches_per_second": {
            "median": round(statistics.median(pps), 4) if pps else None,
            "min": min(pps) if pps else None,
        },
        "read_wait_share": {
            "median": round(statistics.median(wait), 6) if wait else None,
            "max": max(wait) if wait else None,
        },
        "peak_vram_bytes_max": _int_if_whole(max(vram)) if vram else None,
        "peak_rss_bytes_max": _int_if_whole(max(rss)) if rss else None,
    }
    if not ok:
        summary["reason"] = "no ok rows"
    return summary


def project_cohort_hours(qc_rows: Iterable[Mapping[str, Any]], median_pps: float | None) -> float | None:
    """Hours to extract the whole cohort: ``sum(est_tissue_patches) / median_pps / 3600``."""
    rate = _number(median_pps)
    if rate is None or rate <= 0:
        return None
    estimates = [v for v in (_number(r.get("est_tissue_patches")) for r in qc_rows) if v is not None]
    if not estimates:
        return None
    return round(sum(estimates) / rate / 3600.0, 2)


# --------------------------------------------------------------------------- committed pilot benchmark (D-08)
def build_pilot_benchmark(
    report: Mapping[str, Any],
    *,
    report_sha256: str,
    qc_rows: Iterable[Mapping[str, Any]],
    host: Mapping[str, Any],
    gpu_idle_snapshot: Mapping[str, Any],
    software: Mapping[str, Any],
    measured_at: str,
    honesty_level: str,
    num_workers_trial: Mapping[str, Any] | None = None,
    adopted_num_workers: int,
    replaces_estimates: Sequence[str] = REPLACED_ESTIMATES,
) -> dict[str, Any]:
    """The committed ``bench-tcga-prepare/1.0`` payload from a pilot prepare report.

    ``report["rows"]`` is a list of rows (or a mapping slide_id -> row), each carrying ``slide_id`` and
    ``pilot_role``; ``report["patch_config"]`` must hold the :data:`PILOT_PATCH_CONFIG_KEYS`.  The
    output is keyed by role label only and carries one ``artifact_ref`` to the git-ignored report; it
    passes :func:`assert_public_json` before it is returned.  ``honesty_level`` is required: it is
    ``REAL-VERIFIED`` for the real cohort and ``SYNTHETIC-TESTED`` for fixtures, never defaulted.
    """
    if honesty_level not in HONESTY_LEVELS:
        raise ValueError(f"honesty_level must be one of {HONESTY_LEVELS}")
    if isinstance(adopted_num_workers, bool) or not isinstance(adopted_num_workers, int) or adopted_num_workers < 0:
        raise ValueError("adopted_num_workers must be a non-negative integer")
    config = report.get("patch_config") or {}
    missing = [k for k in PILOT_PATCH_CONFIG_KEYS if k not in config]
    if missing:
        raise ValueError(f"report patch_config lacks keys: {missing}")
    raw_rows = report.get("rows") or []
    source_rows = list(raw_rows.values()) if isinstance(raw_rows, Mapping) else list(raw_rows)
    qc_by_id = {_text(r, "slide_id"): r for r in qc_rows}
    rows: dict[str, dict[str, Any]] = {}
    for src in source_rows:
        role = _text(src, "pilot_role")
        if not role.startswith("pilot_"):
            raise ValueError("every pilot report row needs a pilot_role")
        if role in rows:
            raise ValueError("duplicate pilot_role in the report")
        qc = qc_by_id.get(_text(src, "slide_id"), {})
        rows[role] = {
            "role": role,
            "patch_count": src.get("patch_count"),
            "grid_candidates": src.get("grid_candidates"),
            "manifest_seconds": src.get("manifest_seconds"),
            "extract_seconds": src.get("extract_seconds"),
            "patches_per_second": src.get("patches_per_second"),
            "read_wait_share": src.get("read_wait_share"),
            "peak_gpu_memory_allocated_bytes": src.get("peak_gpu_memory_allocated_bytes"),
            "process_peak_rss_bytes": src.get("process_peak_rss_bytes"),
            "from_cache": bool(src.get("from_cache", False)),
            "error_code": src.get("error_code"),
            "mpp": _number(qc.get("mpp_x")),
            "mag_class": _text(qc, "mag_class") or None,
            "compression": _text(qc, "compression") or None,
        }
    ordered_rows = {role: rows[role] for role in sorted(rows)}
    aggregate = summarize_runtime(ordered_rows.values())
    aggregate["projected_cohort_hours"] = project_cohort_hours(
        list(qc_by_id.values()), aggregate["patches_per_second"]["median"]
    )
    payload: dict[str, Any] = {
        "schema": PILOT_BENCHMARK_SCHEMA,
        "honesty_level": honesty_level,
        "measured_at": measured_at,
        "host": copy.deepcopy(dict(host)),
        "gpu_idle_snapshot": copy.deepcopy(dict(gpu_idle_snapshot)),
        "software": copy.deepcopy(dict(software)),
        "patch_config": {k: config[k] for k in PILOT_PATCH_CONFIG_KEYS},
        "rows": ordered_rows,
        "aggregate": aggregate,
        "num_workers_trial": copy.deepcopy(dict(num_workers_trial)) if num_workers_trial is not None else None,
        "adopted_num_workers": adopted_num_workers,
        "replaces_estimates": list(replaces_estimates),
        "sources": [privacy.artifact_ref(PILOT_REPORT_ARTIFACT, report_sha256)],
    }
    assert_public_json(payload)
    return payload


# --------------------------------------------------------------------------- worker trial (D-08)
def needs_worker_trial(rows: Iterable[Mapping[str, Any]], threshold: float = 0.10) -> bool:
    """True iff the median ``read_wait_share`` of the ok rows is strictly above ``threshold`` (VISION 7.2)."""
    shares = _values([r for r in rows if _is_ok(r)], "read_wait_share")
    return bool(shares) and statistics.median(shares) > threshold


def slowest_rows(rows: Iterable[Mapping[str, Any]], k: int = 2) -> list[Mapping[str, Any]]:
    """The ``k`` ok rows with the lowest ``patches_per_second``; ties broken by ``slide_id``."""
    ok = [r for r in rows if _is_ok(r) and _number(r.get("patches_per_second")) is not None]
    return sorted(ok, key=lambda r: (_number(r.get("patches_per_second")), _text(r, "slide_id")))[:k]


def adopt_num_workers(
    base_rows: Iterable[Mapping[str, Any]],
    trial_rows: Iterable[Mapping[str, Any]],
    *,
    base_workers: int,
    trial_workers: int = 4,
    min_gain: float = 0.15,
    rss_limit_bytes: int = 3 * 1024**3,
) -> dict[str, Any]:
    """Adopt ``trial_workers`` iff the median patches/s gain is ``>= min_gain`` and peak RSS ``< limit``.

    The result is the committed ``num_workers_trial`` block: roles and numbers only.  Without a
    measurable gain or a measured peak RSS nothing is adopted.
    """
    base = [r for r in base_rows if _is_ok(r)]
    trial = [r for r in trial_rows if _is_ok(r)]
    base_pps = _values(base, "patches_per_second")
    trial_pps = _values(trial, "patches_per_second")
    rss = _values(trial, "process_peak_rss_bytes")
    median_base = statistics.median(base_pps) if base_pps else None
    median_trial = statistics.median(trial_pps) if trial_pps else None
    gain = None
    if median_base is not None and median_trial is not None and median_base > 0:
        gain = (median_trial - median_base) / median_base
    peak_rss = max(rss) if rss else None
    adopted = gain is not None and gain >= min_gain - 1e-12 and peak_rss is not None and peak_rss < rss_limit_bytes
    return {
        "num_workers": trial_workers if adopted else base_workers,
        "roles": [_text(r, "pilot_role") for r in base_rows if _text(r, "pilot_role")],
        "median_pps_base": round(median_base, 4) if median_base is not None else None,
        "median_pps_trial": round(median_trial, 4) if median_trial is not None else None,
        "median_pps_gain": round(gain, 6) if gain is not None else None,
        "peak_rss_bytes_max": _int_if_whole(peak_rss),
        "adopted": bool(adopted),
    }


def is_real_cohort(task: Any) -> bool:
    """True iff the task's ``extra["dataset"]`` declares a ``cohort_id`` and ``synthetic`` is explicitly false.

    Decides ``REAL-VERIFIED`` vs ``SYNTHETIC-TESTED`` and whether the real ``PATCH_DEFINITION`` is asserted.
    An absent ``synthetic`` key is not "false": undeclared provenance is never treated as real.
    """
    extra = getattr(task, "extra", None)
    dataset = extra.get("dataset") if isinstance(extra, Mapping) else None
    if not isinstance(dataset, Mapping):
        return False
    cohort_id = dataset.get("cohort_id")
    return isinstance(cohort_id, str) and bool(cohort_id.strip()) and dataset.get("synthetic") is False


# --------------------------------------------------------------------------- prepare report (D-05, finding P-1)
def _walk_strings(obj: object, pointer: str = "") -> Iterator[tuple[str, str]]:
    if isinstance(obj, str):
        yield pointer, obj
    elif isinstance(obj, Mapping):
        for key, value in obj.items():
            yield from _walk_strings(value, f"{pointer}/{key}")
    elif isinstance(obj, (list, tuple)):
        for index, value in enumerate(obj):
            yield from _walk_strings(value, f"{pointer}/{index}")


def _assert_repo_relative(value: object, pointer: str) -> None:
    """A repo-relative path block: no absolute path, barcode, UUID or slide/table/tensor file name.

    ``PATH_LIKE`` cannot be applied here (``data/`` is one of its anchors, C-07), so the absolute-path
    rule is :func:`assert_no_absolute_paths` and the identity rules are the scanner's two identity kinds
    plus this module's file-name pattern.
    """
    assert_no_absolute_paths(value, where=f"prepare_report{pointer}")
    findings = [
        privacy.PrivacyFinding(f"{pointer}{f.pointer}", f.kind)
        for f in privacy.scan_public_payload(value)
        if f.kind in ("TCGA_BARCODE", "GDC_UUID")
    ]
    findings += [privacy.PrivacyFinding(f"{pointer}{p}", "PATH_LIKE") for p, text in _walk_strings(value) if _FILE_NAME.search(text)]
    if findings:
        raise privacy.PrivacyLeakError(sorted(set(findings), key=lambda f: (f.pointer, f.kind)))


def check_prepare_report(report: Mapping[str, Any]) -> None:
    """Registry-profile check of a prepare report (R-43), reconciled with the repo-relative ``paths{}`` block.

    ``slide_``/``ext_``/``feat_`` ids, ``patient_key`` and ``pilot_role`` are registry-legal.  The
    ``paths`` block and ``lease.lock_file_rel`` hold repo-relative paths that ``PATH_LIKE`` would flag, so
    they are excluded from that scan and checked by :func:`_assert_repo_relative` instead; everything
    else gets the full registry profile.  Raises ``PrivacyLeakError`` or ``PathLeakError``.
    """
    doc = json.loads(json.dumps(report))
    paths_block = doc.pop("paths", None)
    lease = doc.get("lease")
    lock_rel = lease.pop("lock_file_rel", None) if isinstance(lease, dict) else None
    privacy.assert_public_payload_clean(doc)
    assert_no_absolute_paths(doc, where="prepare_report")
    _assert_repo_relative(paths_block, "/paths")
    _assert_repo_relative(lock_rel, "/lease/lock_file_rel")


# --------------------------------------------------------------------------- pinned extractions (D-09)
class CohortExtractionsConflict(RuntimeError):
    """An existing ``cohort_extractions_v1.json`` has different pins than the run being written (exit 3)."""


#: Runtime-only knobs of the patch config: changing them never changes an extraction, so they are not pins.
_RUNTIME_ONLY_PATCH_KEYS = frozenset({"batch_size", "precision", "num_workers", "prefetch_factor"})
_EXTRACTION_HEADER_KEYS = (
    "task_id",
    "cohort_id",
    "dataset_sha256",
    "label_csv_sha256",
    "encoder_id",
    "tissue_config_key",
)
_EXTRACTION_SLIDE_KEYS = ("slide_id", "partition", "extraction_id", "patch_count", "feature_id")


def _atomic_write(path: Path, data: bytes) -> None:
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


def _pins(payload: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in payload.items() if k != "prepare_report_sha256"}


def _conflict_counts(existing: Mapping[str, Any], new: Mapping[str, Any]) -> str:
    header = sum(1 for k in set(existing) | set(new) if k != "slides" and existing.get(k) != new.get(k))
    old = {s.get("slide_id"): s for s in existing.get("slides") or [] if isinstance(s, Mapping)}
    fresh = {s.get("slide_id"): s for s in new.get("slides") or []}
    slides = sum(1 for sid in set(old) | set(fresh) if old.get(sid) != fresh.get(sid))
    return f"{header} header fields and {slides} slides differ"


def write_cohort_extractions(report: Mapping[str, Any], out: Path | str, *, prepare_report_sha256: str) -> str | None:
    """Write the canonical ``cohort-extractions/1.0`` pin of a fully successful prepare run (D-09).

    Returns the sha256 of the file, or ``None`` (nothing written) when there are no rows or any row is not
    ``ok``.  The payload holds ids and counts only, sorted by ``slide_id``, and passes the registry profile
    before it is written.  An existing file with the same pins (``prepare_report_sha256`` ignored, it changes
    on every rerun) is kept; different pins raise :class:`CohortExtractionsConflict` (counts only).  Bytes are
    ``json.dumps(indent=2, sort_keys, ensure_ascii) + "\\n"`` plus a ``"<sha>  <name>"`` sidecar.
    """
    if not isinstance(prepare_report_sha256, str) or not privacy.ARTIFACT_SHA256.fullmatch(prepare_report_sha256):
        raise ValueError("prepare_report_sha256 must be 64 lowercase hex characters")
    raw_rows = report.get("rows") or []
    rows = list(raw_rows.values()) if isinstance(raw_rows, Mapping) else list(raw_rows)
    if not rows or any(r.get("status") != "ok" for r in rows):
        return None
    missing = [k for k in _EXTRACTION_HEADER_KEYS + ("patch_config",) if k not in report]
    if missing:
        raise ValueError(f"report lacks keys: {missing}")
    slides = [{k: r.get(k) for k in _EXTRACTION_SLIDE_KEYS} for r in rows]
    if any(v is None for slide in slides for v in slide.values()):
        raise ValueError("every ok row needs slide_id, partition, extraction_id, patch_count and feature_id")
    slides.sort(key=lambda slide: slide["slide_id"])
    if len({slide["slide_id"] for slide in slides}) != len(slides):
        raise ValueError("duplicate slide_id in the prepare report")
    payload: dict[str, Any] = {
        "schema": COHORT_EXTRACTIONS_SCHEMA,
        **{k: report[k] for k in _EXTRACTION_HEADER_KEYS},
        "patch_config": {k: v for k, v in report["patch_config"].items() if k not in _RUNTIME_ONLY_PATCH_KEYS},
        "prepare_report_sha256": prepare_report_sha256,
        "slides": slides,
    }
    payload = json.loads(json.dumps(payload))
    privacy.assert_public_payload_clean(payload)
    data = (json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")
    target = Path(out)
    if target.exists():
        existing_bytes = target.read_bytes()
        try:
            existing = json.loads(existing_bytes)
        except ValueError as exc:
            raise CohortExtractionsConflict("existing cohort extractions are not valid JSON") from exc
        if not isinstance(existing, dict) or _pins(existing) != _pins(payload):
            raise CohortExtractionsConflict(
                "existing cohort extractions have different pins: "
                + _conflict_counts(existing if isinstance(existing, dict) else {}, payload)
            )
        return hashlib.sha256(existing_bytes).hexdigest()
    sha = hashlib.sha256(data).hexdigest()
    target.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(target, data)
    _atomic_write(target.with_name(target.name + ".sha256"), f"{sha}  {target.name}\n".encode("ascii"))
    return sha


# --------------------------------------------------------------------------- cohort feature coverage (D-39)
_ENCODER_IDENTITY_KEYS = (
    "encoder_id",
    "encoder_version",
    "weights_sha256",
    "preprocessing_fingerprint",
    "embedding_dim",
    "license_id",
)
_FEATURES_HEADER_KEYS = ("task_id", "dataset_sha256", "cohort_extractions_sha256", "cv_split_sha256")
#: Corruptions of an on-disk manifest or cache that make it "unreadable" rather than a programming error.
_UNREADABLE = (OSError, KeyError, TypeError, ValueError, AttributeError)


def _path_component(value: Any, what: str) -> str:
    """A registry id used as a directory name: a non-empty single path component, never ``..``."""
    if not isinstance(value, str) or not value or value in {".", ".."} or "/" in value or "\\" in value or "\0" in value:
        raise ValueError(f"{what} must be a plain identifier, not a path")
    return value


def _tree_bytes(directory: Path) -> int:
    return sum(p.stat().st_size for p in directory.rglob("*") if p.is_file())


def _verify_slide(
    processed_dir: Path, row: Mapping[str, Any], encoders: Sequence[Mapping[str, Any]]
) -> tuple[dict[str, Any], dict[str, int]]:
    """One registry slide entry plus the cache bytes of the encoders that are ``ok`` (lazy heavy imports)."""
    from wsi_ai.features.feature_store import (
        FeatureCacheError,
        FeatureCacheIdentity,
        features_root,
        open_feature_cache,
    )
    from wsi_ai.imaging.patch_manifest import PatchManifestError, load_patch_manifest

    slide_id = _path_component(row.get("slide_id"), "slide_id")
    extraction_id = _path_component(row.get("extraction_id"), "extraction_id")
    entry: dict[str, Any] = {
        "slide_id": slide_id,
        "partition": row.get("partition"),
        "extraction_id": extraction_id,
        "patch_count": row.get("patch_count"),
        "feature_ids": {},
        "status": "ok",
        "error_code": None,
    }
    sizes: dict[str, int] = {}
    try:
        manifest = load_patch_manifest(processed_dir / slide_id / extraction_id)
    except (PatchManifestError, *_UNREADABLE):
        entry["status"], entry["error_code"] = "missing", "manifest_missing"
        return entry, sizes
    if (manifest.slide_id, manifest.extraction_id, manifest.patch_count) != (
        slide_id,
        extraction_id,
        row.get("patch_count"),
    ):
        entry["status"], entry["error_code"] = "misaligned", "manifest_mismatch"
        return entry, sizes

    outcomes: list[str] = []
    for encoder in encoders:
        encoder_id = encoder["encoder_id"]
        identity = FeatureCacheIdentity.build(
            manifest,
            encoder_id=encoder_id,
            encoder_version=encoder["encoder_version"],
            encoder_weights_sha256=encoder["weights_sha256"],
            preprocessing_fingerprint=encoder["preprocessing_fingerprint"],
        )
        directory = features_root(processed_dir, slide_id) / identity.feature_id()
        if not directory.is_dir():
            outcomes.append("missing")
            continue
        try:
            open_feature_cache(
                directory,
                expected_identity=identity,
                expected_patch_count=manifest.patch_count,
                expected_dim=int(encoder["embedding_dim"]),
            )
            size = _tree_bytes(directory)
        except (FeatureCacheError, *_UNREADABLE):
            outcomes.append("misaligned")
            continue
        entry["feature_ids"][encoder_id] = identity.feature_id()
        sizes[encoder_id] = size
    if "misaligned" in outcomes:
        entry["status"], entry["error_code"] = "misaligned", "misaligned_features"
    elif "missing" in outcomes:
        entry["status"], entry["error_code"] = "missing", "missing_features"
    return entry, sizes


def verify_cohort_features(
    processed_dir: Path | str,
    extraction_rows: Sequence[Mapping[str, Any]],
    encoder_identities: Sequence[Mapping[str, Any]],
    *,
    task_id: str,
    dataset_sha256: str,
    cohort_extractions_sha256: str,
    cv_split_sha256: str,
    created_at: str | None = None,
) -> dict[str, Any]:
    """The N/N coverage registry of schema ``COHORT_FEATURES_SCHEMA`` (D-39, ENC-05, ENC-02).

    ``extraction_rows`` are the pinned Phase 7 registry slides (``slide_id``, ``partition``,
    ``extraction_id``, ``patch_count``); they are kept in input order.  ``encoder_identities`` is an
    ordered list of ``{encoder_id, encoder_version, weights_sha256, preprocessing_fingerprint,
    embedding_dim, license_id}``.  For each slide the patch manifest under
    ``processed_dir/<slide_id>/<extraction_id>`` must agree with the row, and every encoder needs one
    completed cache whose identity (slide version, extraction id, manifest fingerprint, weights,
    preprocessing), patch count and embedding dim match.  The slide status is

    * ``ok`` (``error_code`` None): every encoder validated,
    * ``missing``: no manifest (``manifest_missing``) or no cache for some encoder (``missing_features``),
    * ``misaligned``: the manifest disagrees with the row (``manifest_mismatch``) or a cache exists but
      fails validation (``misaligned_features``, which wins over ``missing_features``).

    Misalignment is never reported as ``ok``; an empty registry or a duplicate slide id raises
    ``ValueError`` (never a vacuous 0/0).  ``feature_ids`` maps ``encoder_id`` -> ``feat_`` id for the
    encoders found ``ok``.
    """
    rows = [dict(r) for r in extraction_rows]
    if not rows:
        raise ValueError("the extraction registry has no slides; refusing a vacuous coverage claim")
    slide_ids = [r.get("slide_id") for r in rows]
    if len(set(slide_ids)) != len(slide_ids):
        raise ValueError("duplicate slide_id in the extraction registry")
    encoders = [dict(e) for e in encoder_identities]
    if not encoders:
        raise ValueError("at least one encoder identity is required")
    for encoder in encoders:
        missing = [k for k in _ENCODER_IDENTITY_KEYS if k not in encoder]
        if missing:
            raise ValueError(f"encoder identity lacks keys: {missing}")
    if len({e["encoder_id"] for e in encoders}) != len(encoders):
        raise ValueError("duplicate encoder_id in the encoder identities")
    base = Path(processed_dir)

    slides: list[dict[str, Any]] = []
    bytes_by_encoder = {e["encoder_id"]: 0 for e in encoders}
    for row in rows:
        entry, sizes = _verify_slide(base, row, encoders)
        slides.append(entry)
        for encoder_id, size in sizes.items():
            bytes_by_encoder[encoder_id] += size
    n_ok = sum(1 for s in slides if s["status"] == "ok")
    return {
        "schema": COHORT_FEATURES_SCHEMA,
        "task_id": task_id,
        "dataset_sha256": dataset_sha256,
        "cohort_extractions_sha256": cohort_extractions_sha256,
        "cv_split_sha256": cv_split_sha256,
        "created_at": created_at or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "encoders": encoders,
        "slides": slides,
        "summary": {
            "n_slides": len(slides),
            "n_ok": n_ok,
            "n_failed": len(slides) - n_ok,
            "bytes_by_encoder": bytes_by_encoder,
        },
    }


def _clean_registry(registry: Mapping[str, Any]) -> dict[str, Any]:
    """Round-trip through JSON and pass the registry profile (ids allowed; barcodes, UUIDs, paths refused)."""
    payload = json.loads(json.dumps(registry))
    privacy.assert_public_payload_clean(payload)
    return payload


def write_cohort_features(registry: Mapping[str, Any], out: Path | str) -> str:
    """Write ``cohort_features_v1.json`` atomically with a ``"<sha>  <name>"`` sidecar; return the sha256.

    The registry profile scan runs before any byte is written, so a finding leaves nothing behind (R-43,
    T-08-09).  Bytes are ``json.dumps(indent=2, sort_keys, ensure_ascii) + "\\n"`` so a rerun differs only in
    ``created_at``.  An existing file is overwritten: whether that is allowed is the CLI's decision.
    """
    if registry.get("schema") != COHORT_FEATURES_SCHEMA:
        raise ValueError(f"registry schema must be {COHORT_FEATURES_SCHEMA!r}")
    payload = _clean_registry(registry)
    data = (json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")
    sha = hashlib.sha256(data).hexdigest()
    target = Path(out)
    target.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(target, data)
    _atomic_write(target.with_name(target.name + ".sha256"), f"{sha}  {target.name}\n".encode("ascii"))
    return sha


def load_cohort_features(path: Path | str) -> tuple[dict[str, Any], str]:
    """Read the coverage registry and return ``(registry, sha256 of the file bytes)``.

    The ``"<sha>  <name>"`` sidecar written by :func:`write_cohort_features` must exist and name the sha of
    the bytes read, and the schema must be ``COHORT_FEATURES_SCHEMA``; anything else raises ``ValueError``
    (a missing registry raises ``FileNotFoundError``). Torch-free: JSON and hashlib only.
    """
    target = Path(path)
    data = target.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    sidecar = target.with_name(target.name + ".sha256")
    try:
        recorded = sidecar.read_text(encoding="ascii").split()
    except (OSError, UnicodeDecodeError):
        raise ValueError("the cohort features registry has no readable .sha256 sidecar") from None
    if not recorded or recorded[0] != sha:
        raise ValueError("the cohort features registry differs from its .sha256 sidecar")
    try:
        registry = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ValueError("the cohort features registry is not valid JSON") from None
    if not isinstance(registry, dict) or registry.get("schema") != COHORT_FEATURES_SCHEMA:
        raise ValueError(f"registry schema must be {COHORT_FEATURES_SCHEMA!r}")
    return registry, sha


def build_feature_failures(registry: Mapping[str, Any]) -> list[dict[str, Any]]:
    """``failures.json`` rows ``{slide_id, partition, error_code, missing_encoder_ids}`` of every non-ok slide.

    ``missing_encoder_ids`` are the registry encoders with no validated cache for the slide, in registry
    order.  No exception text is carried (R-27); the rows pass the same registry profile as the registry.
    """
    encoder_ids = [e["encoder_id"] for e in registry.get("encoders") or []]
    rows = [
        {
            "slide_id": slide["slide_id"],
            "partition": slide["partition"],
            "error_code": slide["error_code"],
            "missing_encoder_ids": [e for e in encoder_ids if e not in (slide.get("feature_ids") or {})],
        }
        for slide in registry.get("slides") or []
        if slide.get("status") != "ok"
    ]
    return _clean_registry({"rows": rows})["rows"]
