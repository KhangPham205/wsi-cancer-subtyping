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
from pathlib import Path
from typing import Any

INFERENCE_DIRNAME = "inference"
INFERENCE_RESULT = "result.json"
INFERENCE_ATTENTION = "attention.h5"
INFERENCE_ID_PATTERN = re.compile(r"^inf_[0-9a-f]{16}$")
INFERENCE_PIPELINE_VERSION = "1.0.0"


def compute_inference_id(feature_id: str, model_id: str, model_weights_sha256: str) -> str:
    """Deterministic ID: same features + same model weights -> same result."""
    raw = f"{feature_id}|{model_id}|{model_weights_sha256}|{INFERENCE_PIPELINE_VERSION}"
    return "inf_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def inference_dir(processed_dir: Path, slide_id: str, inference_id: str) -> Path:
    return Path(processed_dir) / slide_id / INFERENCE_DIRNAME / inference_id


def load_inference_result(processed_dir: Path, slide_id: str, inference_id: str) -> dict[str, Any] | None:
    if not INFERENCE_ID_PATTERN.match(inference_id):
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
        if child.is_dir() and INFERENCE_ID_PATTERN.match(child.name):
            result = load_inference_result(processed_dir, slide_id, child.name)
            if result is not None:
                results.append(result)
    results.sort(key=lambda r: r.get("created_at", ""), reverse=True)
    return results
