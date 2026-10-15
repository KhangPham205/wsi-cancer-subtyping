"""Inference-result identity and storage (no PyTorch import).

Used by the inference pipeline (writer) and by the API process (reader), so
the backend can report results without loading any model code.

Layout::

    <processed_dir>/<slide_id>/inference/<inference_id>/
        result.json    prediction, probabilities, model/encoder/feature metadata
        attention.h5   ABMIL attention per patch row (aligned with the manifest)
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
INFERENCE_PIPELINE_VERSION = "1.0.0"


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
