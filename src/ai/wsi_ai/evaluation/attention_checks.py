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

from wsi_ai.evaluation import stats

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


# --------------------------------------------------------------------------------------
# Deletion
# --------------------------------------------------------------------------------------

DELETION_CI_METHOD = "cluster_bootstrap_percentile"


def _record_field(record: Any, name: str) -> Any:
    return record[name] if isinstance(record, Mapping) else getattr(record, name)


def summarize_deletion(
    records: Sequence[Any],
    qs: Sequence[int],
    *,
    groups: Sequence[Any],
    B: int = 2000,
    seed: int = 1337,
) -> dict[str, Any]:
    """Top-attention vs random deletion per removal fraction ``q`` (percent of patches).

    ``records`` are ``DeletionRecord`` objects or mappings with ``qs``, ``drop_top`` and ``drop_random``
    (tuples aligned with ``qs``; ``None`` where ``k_q >= N`` so the q was not evaluated). ``groups`` are
    the patient keys, one per record. The 95 % interval of ``mean_diff = mean(drop_top - drop_random)``
    comes from ``stats.cluster_bootstrap`` over those patient clusters (R-36); there is no resampling
    code here. Records whose q was not evaluated are left out of that q's statistics.
    """
    if len(records) != len(groups):
        raise ValueError(f"groups has length {len(groups)} but records has length {len(records)}.")
    per_q: list[dict[str, Any]] = []
    for q in qs:
        tops: list[float] = []
        randoms: list[float] = []
        clusters: list[Any] = []
        for record, group in zip(records, groups, strict=True):
            record_qs = tuple(_record_field(record, "qs"))
            if q not in record_qs:
                raise ValueError(f"q={q} was not probed (record has qs={record_qs}).")
            i = record_qs.index(q)
            top = _record_field(record, "drop_top")[i]
            rand = _record_field(record, "drop_random")[i]
            if top is None or rand is None:
                continue
            tops.append(float(top))
            randoms.append(float(rand))
            clusters.append(group)
        entry: dict[str, Any] = {
            "q": int(q), "n": len(tops), "n_clusters": len(set(clusters)),
            "mean_drop_top": None, "mean_drop_random": None, "mean_diff": None,
            "ci95": None, "ci_method": DELETION_CI_METHOD, "B": int(B), "reason": None,
        }
        if not tops:
            entry["reason"] = "no_evaluated_records"
            per_q.append(entry)
            continue
        diffs = np.asarray(tops) - np.asarray(randoms)
        result = stats.cluster_bootstrap(
            lambda idx, diffs=diffs: float(diffs[idx].mean()) if len(idx) else None,
            clusters,
            n_boot=B,
            seed=seed,
        )
        entry["mean_drop_top"] = float(np.mean(tops))
        entry["mean_drop_random"] = float(np.mean(randoms))
        entry["mean_diff"] = float(diffs.mean())
        if result.ci_low is not None and result.ci_high is not None:
            entry["ci95"] = [float(result.ci_low), float(result.ci_high)]
        entry["reason"] = result.reason
        per_q.append(entry)
    return {"qs": [int(q) for q in qs], "per_q": per_q}


# --------------------------------------------------------------------------------------
# Fold stability
# --------------------------------------------------------------------------------------


def stability(attn_by_model: Mapping[str, np.ndarray]) -> dict[str, Any]:
    """Pairwise Spearman rho between the attention of different models on the same bag.

    Pairs follow the sorted model names; ``median_rho`` is over the defined pairs (``None`` if none).
    """
    names = sorted(attn_by_model)
    pairs: list[dict[str, Any]] = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            rho, reason = spearman(attn_by_model[a], attn_by_model[b])
            pairs.append({"a": a, "b": b, "rho": rho, "reason": reason})
    defined = [p["rho"] for p in pairs if p["rho"] is not None]
    return {"pairs": pairs, "median_rho": float(np.median(defined)) if defined else None}


def summarize_stability(per_slide: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Pool ``stability`` results over slides.

    Each row is ``{patient_key, inference_id, stability}`` where ``stability`` is the ``stability()``
    output for that slide. ``pairwise_median_rho`` is the median over every defined (slide, pair) rho.
    """
    models: set[str] = set()
    pooled: list[float] = []
    rows: list[dict[str, Any]] = []
    for row in per_slide:
        result = row["stability"]
        for pair in result["pairs"]:
            models.update((pair["a"], pair["b"]))
            if pair["rho"] is not None:
                pooled.append(float(pair["rho"]))
        rows.append({
            "patient_key": row["patient_key"],
            "inference_id": row["inference_id"],
            "median_rho": result["median_rho"],
            "pairs": result["pairs"],
        })
    return {
        "models": sorted(models),
        "pairwise_median_rho": float(np.median(pooled)) if pooled else None,
        "per_slide": rows,
    }
