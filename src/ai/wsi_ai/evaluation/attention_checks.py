"""Attention sanity-check numerics (XAI-06, D-47): model randomisation, deletion, fold stability.

This module is NumPy-only (no torch, no SciPy), split-agnostic and holds no lock. It works on arrays
and plain records and never receives slide lists, label tables or split names, so it cannot reach
split data by itself (R-49). The torch probes that produce the numbers live in
``wsi_ai.inference.attention_probes``; callers (the Phase 10 CLI, Phase 16 under its own frozen
evaluation subject) decide which bags are probed.

Conventions follow ``stats.py``: an undefined quantity is ``None`` plus a reason, never 0 or 1, and the
only confidence interval (deletion) comes from ``stats.cluster_bootstrap`` with patient clusters.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

#: Cumulative cascade order: each stage also re-initialises every earlier stage (Adebayo et al. 2018).
CASCADE_STAGES = ("classifier", "attention_w", "attention_uv", "instance_encoder")

#: Heuristic reported next to the randomisation result; a label, not a verdict.
DIFFERS_RULE = "median_rho < 0.5"

CAVEAT = "attention is not explanation (Jain & Wallace 2019); association, not localisation"


# --------------------------------------------------------------------------------------
# Rank correlation
# --------------------------------------------------------------------------------------


def _as_vector(values: Any, name: str) -> np.ndarray:
    arr = np.asarray(values, dtype=np.float64)
    if arr.ndim != 1:
        raise ValueError(f"{name} must be one-dimensional, got shape {arr.shape}.")
    if not np.isfinite(arr).all():
        raise ValueError(f"{name} contains non-finite values.")
    return arr


def _average_ranks(x: np.ndarray) -> np.ndarray:
    """1-based ranks with tied values receiving the mean of the ranks they span."""
    _, inverse, counts = np.unique(x, return_inverse=True, return_counts=True)
    last = np.cumsum(counts)
    first = last - counts + 1
    return ((first + last) / 2.0)[inverse]


def spearman(a: Any, b: Any) -> tuple[float | None, str | None]:
    """Spearman rank correlation (average-rank Pearson); ``(None, reason)`` when it is undefined.

    ``(None, "too_few_values")`` for fewer than two values, ``(None, "constant_input")`` when either
    side is constant. Different lengths, non-1-D or non-finite input raise ``ValueError``.
    """
    x = _as_vector(a, "a")
    y = _as_vector(b, "b")
    if x.shape != y.shape:
        raise ValueError(f"a and b must have the same length, got {x.shape[0]} and {y.shape[0]}.")
    if x.size < 2:
        return None, "too_few_values"
    if bool(np.all(x == x[0])) or bool(np.all(y == y[0])):
        return None, "constant_input"
    rx = _average_ranks(x) - (x.size + 1) / 2.0
    ry = _average_ranks(y) - (x.size + 1) / 2.0
    rho = float((rx @ ry) / np.sqrt((rx @ rx) * (ry @ ry)))
    return max(-1.0, min(1.0, rho)), None


# --------------------------------------------------------------------------------------
# Model randomisation
# --------------------------------------------------------------------------------------


def _summary(values: Sequence[float]) -> tuple[float | None, list[float | None]]:
    if not values:
        return None, [None, None]
    arr = np.asarray(values, dtype=np.float64)
    q25, q75 = np.percentile(arr, [25, 75])
    return float(np.median(arr)), [float(q25), float(q75)]


def summarize_randomization(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Per-stage median rho between original and randomised attention.

    Each row is ``{patient_key, inference_id, stage, rho, reason}`` (``rho`` is ``None`` when undefined).
    Stages without any row are omitted; the rest come out in ``CASCADE_STAGES`` order. The
    ``differs_heuristic`` flag per stage is ``median_rho < 0.5``, or ``None`` when no rho is defined.
    """
    by_stage: dict[str, list[Mapping[str, Any]]] = {stage: [] for stage in CASCADE_STAGES}
    for row in rows:
        stage = row["stage"]
        if stage not in by_stage:
            raise ValueError(f"Unknown cascade stage {stage!r}; expected one of {CASCADE_STAGES}.")
        by_stage[stage].append(row)

    cascade: list[dict[str, Any]] = []
    differs: dict[str, bool | None] = {}
    for stage in CASCADE_STAGES:
        stage_rows = by_stage[stage]
        if not stage_rows:
            continue
        defined = [float(r["rho"]) for r in stage_rows if r.get("rho") is not None]
        median_rho, iqr = _summary(defined)
        cascade.append({
            "stage": stage,
            "median_rho": median_rho,
            "iqr": iqr,
            "n": len(stage_rows),
            "n_undefined": len(stage_rows) - len(defined),
            "per_slide": [
                {
                    "patient_key": r["patient_key"],
                    "inference_id": r["inference_id"],
                    "rho": None if r.get("rho") is None else float(r["rho"]),
                    "reason": r.get("reason"),
                }
                for r in stage_rows
            ],
        })
        differs[stage] = None if median_rho is None else bool(median_rho < 0.5)
    return {"cascade": cascade, "differs_heuristic": {"rule": DIFFERS_RULE, "by_stage": differs}}
