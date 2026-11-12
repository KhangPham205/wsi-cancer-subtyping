"""Inference-result identity and storage (no PyTorch import).

Used by the inference pipeline (writer) and by the API process (reader), so
the backend can report results without loading any model code.

Layout::

    <processed_dir>/<slide_id>/inference/<inference_id>/
        result.json    prediction, probabilities, model/encoder/feature metadata
        attention.h5   ABMIL attention per patch row (aligned with the manifest); schema 1.1 adds the
                       exact per-patch class contribution ``class_contribution [N, C]`` and the stored
                       ``logits [C]`` (association with the model output, not localisation or a clinical
                       explanation)
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any, Literal

FEATURE_ID_PATTERN = re.compile(r"^feat_[0-9a-f]{16}$")
INFERENCE_DIRNAME = "inference"
INFERENCE_RESULT = "result.json"
INFERENCE_ATTENTION = "attention.h5"
INFERENCE_ID_PATTERN = re.compile(r"^inf_[0-9a-f]{16}$")
INFERENCE_PIPELINE_VERSION = "1.1.0"

# attention.h5 schema 1.1 (09 D-17): dataset names, written by the pipeline and read back by the one reader below.
ATTENTION_SCHEMA_VERSION = "1.1"
# D9 (19-03): the validator accepts 1.1 and 1.2; the writer keeps 1.1 for models
# without class_attention (the 1.2 writer is TV3's 19-S2b). INFERENCE_PIPELINE_VERSION stays 1.1.0.
ATTENTION_SCHEMA_VERSIONS = ("1.1", "1.2")
ATTN_ATTENTION = "attention"
ATTN_CLASS_CONTRIBUTION = "class_contribution"
ATTN_CLASS_ATTENTION = "class_attention"
ATTN_LOGITS = "logits"
ATTN_CHANNEL_GATE_MEAN = "channel_gate_mean"
# 1.2 attribute names (D9/Q6): stored on attention.h5 by context_mil results.
ATTN_REQUIRES_COORDS = "requires_coords"
ATTN_COORD_UNIT = "coord_unit"
ATTN_ORDERING = "ordering"
ATTN_SUPPORTS_EXACT_CONTRIBUTION = "supports_exact_contribution"

# Verifier tolerances (D-12 real tolerance): softmax weights sum to 1, contribution columns sum to the logits.
_ATTENTION_SUM_TOLERANCE = 1e-4
_CONTRIBUTION_RESIDUAL_TOLERANCE = 1e-3
_LOGITS_MATCH_TOLERANCE = 1e-5
# D9/contract D6 (19-03 notebook): each class_attention column sums to 1; attention is the predicted-class column.
_CLASS_ATTENTION_COLUMN_SUM_TOLERANCE = 1e-4
_CLASS_ATTENTION_PREDICTED_COLUMN_TOLERANCE = 1e-6


def model_confidence(result: Mapping[str, Any]) -> tuple[float, bool]:
    """Model confidence of the predicted class and whether it is temperature-calibrated (D-32, R-30).

    Returns ``(calibrated_class_probabilities[predicted_class], True)`` when that map is present and non-null,
    otherwise ``(class_probabilities[predicted_class], False)`` - which also covers legacy results without the
    calibration keys. This is the only rule any consumer uses to decide calibrated-ness.
    """
    predicted = result["predicted_class"]
    calibrated = result.get("calibrated_class_probabilities")
    if calibrated is not None:
        return float(calibrated[predicted]), True
    return float(result["class_probabilities"][predicted]), False


def format_confidence_percent(value: float, lang: Literal["en", "vi"]) -> str:
    """Display string of a model-confidence probability, one decimal always (D-37, R-44, XR-11).

    Exact-binary ``ROUND_HALF_UP``: ``Decimal(value) * 100`` quantized to 0.1 (never ``Decimal(str(value))``,
    never float multiplication). EN ``"87.4%"``, VI ``"87,4%"``; ``-0.0`` renders as ``"0.0%"``. ``value``
    must be a finite real in ``[0, 1]`` and not a ``bool``; ``lang`` must be ``"en"`` or ``"vi"``, else
    ``ValueError``. Stored contracts keep numeric probabilities; this produces display text only.
    """
    if lang not in ("en", "vi"):
        raise ValueError(f"lang must be 'en' or 'vi', got {lang!r}.")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"value must be a real number, got {type(value).__name__}.")  # noqa: TRY004 - spec: ValueError
    d = Decimal(value)
    if not d.is_finite() or d < 0 or d > 1:
        raise ValueError(f"value must be a finite number in [0, 1], got {value!r}.")
    q = (d * 100).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    if q == 0:
        q = Decimal("0.0")
    text = f"{q:.1f}%"
    return text.replace(".", ",") if lang == "vi" else text


def bag_feature_key(feature_ids: Sequence[str]) -> str:
    """The feature key of one inference/bag: the id itself, or the ids joined by ``+`` in contract order.

    One id returns itself, so single-encoder inference ids never change. Several ids are joined in the
    order given (the checkpoint contract's encoder order) and never sorted: part order is part of the
    meaning of a concatenated bag. Empty input, duplicates or a malformed id raise ``ValueError``.
    """
    ids = list(feature_ids)
    if not ids:
        raise ValueError("bag_feature_key needs at least one feature id.")
    for fid in ids:
        if not isinstance(fid, str) or not FEATURE_ID_PATTERN.fullmatch(fid):
            raise ValueError(f"Invalid feature id {fid!r}; expected {FEATURE_ID_PATTERN.pattern}.")
    if len(set(ids)) != len(ids):
        raise ValueError("bag_feature_key does not accept duplicate feature ids.")
    return "+".join(ids)


def compute_inference_id(feature_id: str, model_id: str, model_weights_sha256: str) -> str:
    """Deterministic ID: same features + same model weights -> same result."""
    raw = f"{feature_id}|{model_id}|{model_weights_sha256}|{INFERENCE_PIPELINE_VERSION}"
    return "inf_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def inference_dir(processed_dir: Path, slide_id: str, inference_id: str) -> Path:
    return Path(processed_dir) / slide_id / INFERENCE_DIRNAME / inference_id


def load_inference_result(processed_dir: Path, slide_id: str, inference_id: str) -> dict[str, Any] | None:
    if not INFERENCE_ID_PATTERN.fullmatch(inference_id):
        return None
    path = inference_dir(processed_dir, slide_id, inference_id) / INFERENCE_RESULT
    if not path.is_file():
        return None
    try:
        result = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    return result if result.get("status") == "completed" else None


def list_inference_results(processed_dir: Path, slide_id: str) -> list[dict[str, Any]]:
    """Completed results for a slide, newest first."""
    root = Path(processed_dir) / slide_id / INFERENCE_DIRNAME
    if not root.is_dir():
        return []
    results = []
    for child in root.iterdir():
        if child.is_dir() and INFERENCE_ID_PATTERN.fullmatch(child.name):
            result = load_inference_result(processed_dir, slide_id, child.name)
            if result is not None:
                results.append(result)
    results.sort(key=lambda r: r.get("created_at", ""), reverse=True)
    return results


def _decode_attr(value: Any) -> Any:
    """An HDF5 attribute as plain Python: bytes -> str, NumPy scalar -> Python scalar, array -> list."""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if hasattr(value, "tolist"):
        return value.tolist()
    return value


def load_attention_arrays(
    processed_dir: Path,
    slide_id: str,
    inference_id: str,
    datasets: Sequence[str] | None = None,
) -> dict[str, Any] | None:
    """The one reader of a stored ``attention.h5`` (09 D-17); torch-free, ``h5py`` is imported here only.

    Returns ``{dataset_name: numpy array, ..., "attrs": {file attrs, decoded}}`` for the requested datasets
    (all top-level datasets when ``datasets`` is None; names the file lacks are simply absent), or None for an
    invalid inference id, an unsafe slide id, or a missing/unreadable file. Phase 10's visualisation reader
    must wrap this function rather than open the file a second time.
    """
    if not isinstance(inference_id, str) or not INFERENCE_ID_PATTERN.fullmatch(inference_id):
        return None
    if not isinstance(slide_id, str) or slide_id in ("", ".", "..") or Path(slide_id).name != slide_id:
        return None
    path = inference_dir(processed_dir, slide_id, inference_id) / INFERENCE_ATTENTION
    if not path.is_file():
        return None
    import h5py

    try:
        with h5py.File(str(path), "r") as f:
            names = [n for n in f if isinstance(f[n], h5py.Dataset)] if datasets is None else list(datasets)
            out: dict[str, Any] = {name: f[name][()] for name in names if name in f}
            out["attrs"] = {key: _decode_attr(value) for key, value in f.attrs.items()}
    except (OSError, KeyError, ValueError):
        return None
    return out


def verify_inference_artifacts(
    processed_dir: Path,
    slide_id: str,
    inference_id: str,
    *,
    expected_patch_count: int | None = None,
) -> dict[str, Any]:
    """Recompute the invariants of a stored inference from its ``attention.h5`` and ``result.json`` (09 D-17).

    Never raises for a bad artifact: every defect becomes an entry of ``problems`` and ``ok`` is False.
    ``contribution_residual_max`` is the float64 maximum over classes of ``|sum_i class_contribution[i, c] -
    logits[c]|`` (None without contributions). The result is a statement about the files, not about the model.
    """
    import numpy as np

    problems: list[str] = []
    result = load_inference_result(processed_dir, slide_id, inference_id)
    arrays = load_attention_arrays(processed_dir, slide_id, inference_id)
    report: dict[str, Any] = {
        "pipeline_version": None,
        "schema_version": None,
        "rows": None,
        "attention_sum": None,
        "has_class_contribution": False,
        "contribution_residual_max": None,
        "logits_match_result": None,
        "ok": False,
        "problems": problems,
    }
    if result is None:
        problems.append("result.json is missing, unreadable or not completed")
    else:
        report["pipeline_version"] = result.get("pipeline_version")
    if arrays is None:
        problems.append("attention.h5 is missing or unreadable")
        return report

    attrs = arrays.get("attrs", {})
    report["schema_version"] = attrs.get("schema_version")
    if attrs.get("pipeline_version") is not None:
        report["pipeline_version"] = attrs["pipeline_version"]
    if attrs.get("schema_version") not in ATTENTION_SCHEMA_VERSIONS:
        problems.append(
            f"attention.h5 schema_version is {attrs.get('schema_version')!r}, "
            f"expected one of {list(ATTENTION_SCHEMA_VERSIONS)!r}"
        )

    attention = arrays.get(ATTN_ATTENTION)
    if attention is None:
        problems.append("attention dataset is missing")
    else:
        attention = np.asarray(attention, dtype=np.float64).reshape(-1)
        report["rows"] = int(attention.shape[0])
        report["attention_sum"] = float(attention.sum())
        if expected_patch_count is not None and report["rows"] != expected_patch_count:
            problems.append(f"attention has {report['rows']} rows, expected {expected_patch_count}")
        if abs(report["attention_sum"] - 1.0) > _ATTENTION_SUM_TOLERANCE:
            problems.append(f"attention sums to {report['attention_sum']:.6f}, expected 1")

    logits = arrays.get(ATTN_LOGITS)
    logits64 = None if logits is None else np.asarray(logits, dtype=np.float64).reshape(-1)
    contribution = arrays.get(ATTN_CLASS_CONTRIBUTION)
    report["has_class_contribution"] = contribution is not None
    if contribution is not None:
        contribution = np.asarray(contribution, dtype=np.float64)
        if contribution.ndim != 2:
            problems.append(f"class_contribution has shape {tuple(contribution.shape)}, expected [N, C]")
        elif report["rows"] is not None and contribution.shape[0] != report["rows"]:
            problems.append(f"class_contribution has {contribution.shape[0]} rows, attention has {report['rows']}")
        elif logits64 is None:
            problems.append("logits dataset is missing, the contribution residual cannot be computed")
        elif contribution.shape[1] != logits64.shape[0]:
            problems.append(f"class_contribution has {contribution.shape[1]} classes, logits has {logits64.shape[0]}")
        else:
            residual = float(np.max(np.abs(contribution.sum(axis=0) - logits64)))
            report["contribution_residual_max"] = residual
            if residual > _CONTRIBUTION_RESIDUAL_TOLERANCE:
                problems.append(
                    f"class_contribution column sums differ from the logits by {residual:.6g} "
                    f"(tolerance {_CONTRIBUTION_RESIDUAL_TOLERANCE:g})"
                )
    class_attention = arrays.get(ATTN_CLASS_ATTENTION)
    if class_attention is not None:
        # D9/Q6 + notebook 19-03: 1.2 extras. attention [N] stays the predicted-class
        # column of class_attention [N, C] (contract D6); without this check a heatmap
        # could silently show the wrong class.
        if report["schema_version"] != "1.2":
            problems.append("class_attention present but schema_version is not 1.2")
        ca = np.asarray(class_attention, dtype=np.float64)
        if report["rows"] is None or logits64 is None:
            if ca.ndim != 2:
                problems.append(f"class_attention has shape {tuple(ca.shape)}, expected [N, C]")
            elif report["rows"] is not None and ca.shape[0] != report["rows"]:
                problems.append(f"class_attention has {ca.shape[0]} rows, attention has {report['rows']}")
            elif logits64 is not None and ca.shape[1] != logits64.shape[0]:
                problems.append(f"class_attention has {ca.shape[1]} classes, logits has {logits64.shape[0]}")
            else:
                problems.append("class_attention cannot be checked without attention and logits")
        elif ca.ndim != 2 or ca.shape != (report["rows"], logits64.shape[0]):
            problems.append(f"class_attention has shape {tuple(ca.shape)}, expected ({report['rows']}, {logits64.shape[0]})")
        else:
            column_residual = float(np.max(np.abs(ca.sum(axis=0) - 1.0)))
            if column_residual > _CLASS_ATTENTION_COLUMN_SUM_TOLERANCE:
                problems.append(
                    f"class_attention columns sum to 1 ± {column_residual:.3g} "
                    f"(tolerance {_CLASS_ATTENTION_COLUMN_SUM_TOLERANCE:g})"
                )
            predicted = int(np.asarray(logits64).argmax())
            attention_vec = np.asarray(attention, dtype=np.float64).reshape(-1)
            if float(np.max(np.abs(ca[:, predicted] - attention_vec))) > _CLASS_ATTENTION_PREDICTED_COLUMN_TOLERANCE:
                problems.append("attention is not the predicted-class column of class_attention")
    if result is not None:
        if bool(result.get("has_class_contribution")) != report["has_class_contribution"]:
            problems.append("has_class_contribution in result.json disagrees with attention.h5")
        stored = result.get("class_logits")
        names = result.get("class_names")
        if logits64 is None:
            problems.append("logits dataset is missing")
        elif not isinstance(stored, Mapping) or not isinstance(names, list) or set(stored) != set(names):
            report["logits_match_result"] = False
            problems.append("result.json class_logits is missing or does not match class_names")
        elif len(names) != logits64.shape[0]:
            report["logits_match_result"] = False
            problems.append(f"logits has {logits64.shape[0]} classes, result.json has {len(names)}")
        else:
            expected = np.asarray([float(stored[name]) for name in names], dtype=np.float64)
            match = bool(np.all(np.abs(expected - logits64) <= _LOGITS_MATCH_TOLERANCE))
            report["logits_match_result"] = match
            if not match:
                problems.append("attention.h5 logits differ from result.json class_logits")
    report["ok"] = not problems
    return report
