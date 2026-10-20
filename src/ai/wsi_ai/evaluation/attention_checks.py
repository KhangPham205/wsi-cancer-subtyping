"""Attention sanity-check numerics (XAI-06, D-47): model randomisation, deletion, fold stability.

This module is NumPy-only (no torch, no SciPy), split-agnostic and holds no lock. It works on arrays
and plain records and never receives slide lists, label tables or split names, so it cannot reach
split data by itself (R-49). The torch probes that produce the numbers live in
``wsi_ai.inference.attention_probes``; callers (the Phase 10 CLI, Phase 16 under its own frozen
evaluation subject) decide which bags are probed.

Conventions follow ``stats.py``: an undefined quantity is ``None`` plus a reason, never 0 or 1, and every
confidence interval comes from ``stats.cluster_bootstrap`` with patient clusters.

Phase 16 (16-04) extends this module additively for the held-out attention checks (D-23..D-26). RNG deviation
(D-22/D-23/D-24 amendments, user decision 2026-10-19): the randomisation cascade and the deletion baseline keep the
Phase 10 library RNG (``seed + stage index`` per cumulative stage; ``default_rng((seed, int(q)))`` shared across
slides), not the per-draw ``default_rng([1337, draw, slide_index])`` or ``named_modules()`` reset of the original text.
"""

from __future__ import annotations

import math
from collections.abc import Hashable, Mapping, Sequence
from typing import Any

import numpy as np

from wsi_ai.evaluation import stats

#: Cumulative cascade order: each stage also re-initialises every earlier stage (Adebayo et al. 2018).
CASCADE_STAGES = ("classifier", "attention_w", "attention_uv", "instance_encoder")

#: Heuristic reported next to the randomisation result; a label, not a verdict.
DIFFERS_RULE = "median_rho < 0.5"

CAVEAT = "attention is not explanation (Jain & Wallace 2019); association, not localisation"

#: Method label of every interval in this module (``stats.BootstrapResult.method`` is plain ``percentile``).
CI_METHOD = "cluster_bootstrap_percentile"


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


def topk_jaccard(a: Any, b: Any, fraction: float = 0.10) -> tuple[float | None, str | None]:
    """Jaccard overlap of the top-``fraction`` patch sets of two attention vectors; ``(None, reason)`` if undefined.

    ``k = max(1, ceil(fraction * N))`` rows are taken from each vector, highest value first and ties broken by the
    lower row index (the ``deletion_probe`` order, ``np.lexsort((np.arange(n), -x))``). Identical vectors give 1.0.
    Different lengths give ``(None, "length_mismatch")`` and empty input ``(None, "empty_input")``; non-1-D or
    non-finite input and a ``fraction`` outside ``(0, 1]`` raise ``ValueError``.
    """
    if not 0.0 < fraction <= 1.0:
        raise ValueError(f"fraction must be in (0, 1], got {fraction}.")
    x = _as_vector(a, "a")
    y = _as_vector(b, "b")
    if x.shape != y.shape:
        return None, "length_mismatch"
    n = int(x.size)
    if n == 0:
        return None, "empty_input"
    # round() first: 0.10 * 30 is 3.0000000000000004 in floating point and must not give k = 4.
    k = max(1, math.ceil(round(fraction * n, 9)))
    index = np.arange(n)
    top_a = set(np.lexsort((index, -x))[:k].tolist())
    top_b = set(np.lexsort((index, -y))[:k].tolist())
    return len(top_a & top_b) / len(top_a | top_b), None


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


def _summary_stats(values: Sequence[float]) -> tuple[float | None, float | None]:
    if not values:
        return None, None
    arr = np.asarray(values, dtype=np.float64)
    return float(np.median(arr)), float(arr.mean())


def _mean_or_none(values: Sequence[float]) -> float | None:
    return float(np.mean(values)) if values else None


def summarize_randomization_seeded(
    rows: Sequence[Mapping[str, Any]],
    *,
    groups: Sequence[Hashable],
    B: int,
    seed: int,
    flag_abs_rho: float = 0.5,
    flag_stage: str = "instance_encoder",
) -> dict[str, Any]:
    """Seed-averaged randomisation summary with patient-cluster CIs and the pre-registered flag (D-23).

    Each row is ``{patient_key, stage, seed, rho, jaccard, reason}`` for one (slide, stage, randomisation seed);
    ``rho`` and ``jaccard`` are ``None`` when undefined. A slide may carry an optional ``slide_id`` to separate
    several slides of one patient; it is only used to group rows and never appears in the result. ``groups`` holds
    the bootstrap cluster (patient) of every row and must be constant within a slide.

    Per stage, ``rho`` and ``jaccard`` are first averaged over the seeds with a defined value, per slide. The stage
    reports the median and mean of the per-slide ``rho``, the 95 % interval of that mean from
    ``stats.cluster_bootstrap`` over patient clusters (R-36), the median ``|rho|`` and the mean per-slide Jaccard.
    Undefined rows are counted (``n_undefined``) and never averaged as 0; a slide with no defined ``rho`` is left
    out of the statistics (``n_slides_undefined``). ``insensitive_to_parameters`` is
    ``median |rho| >= flag_abs_rho`` at ``flag_stage`` (a flag, not a gate; ``None`` plus a reason when that stage
    has no defined ``rho``). The result does not depend on the order of ``rows``.
    """
    if len(rows) != len(groups):
        raise ValueError(f"groups has length {len(groups)} but rows has length {len(rows)}.")
    if flag_stage not in CASCADE_STAGES:
        raise ValueError(f"Unknown flag stage {flag_stage!r}; expected one of {CASCADE_STAGES}.")

    # stage -> slide key -> {"cluster", "patient_key", "rows": [(seed, rho, jaccard)]}
    by_stage: dict[str, dict[tuple[str, str], dict[str, Any]]] = {stage: {} for stage in CASCADE_STAGES}
    seeds: set[int] = set()
    for row, group in zip(rows, groups, strict=True):
        stage = row["stage"]
        if stage not in by_stage:
            raise ValueError(f"Unknown cascade stage {stage!r}; expected one of {CASCADE_STAGES}.")
        key = (str(row["patient_key"]), str(row.get("slide_id")))
        unit = by_stage[stage].setdefault(
            key, {"cluster": group, "patient_key": row["patient_key"], "rows": []},
        )
        if unit["cluster"] != group:
            raise ValueError(f"groups differs within slide {row['patient_key']!r} at stage {stage!r}.")
        row_seed = int(row["seed"])
        seeds.add(row_seed)
        rho = row.get("rho")
        jaccard = row.get("jaccard")
        unit["rows"].append((
            row_seed, None if rho is None else float(rho), None if jaccard is None else float(jaccard),
        ))

    stages: list[dict[str, Any]] = []
    for stage in CASCADE_STAGES:
        units = by_stage[stage]
        if not units:
            continue
        per_slide: list[dict[str, Any]] = []
        clusters: list[Hashable] = []
        n_rows = 0
        n_undefined = 0
        for key in sorted(units):
            unit = units[key]
            ordered = sorted(unit["rows"], key=lambda r: r[0])
            rhos = [r[1] for r in ordered if r[1] is not None]
            jaccards = [r[2] for r in ordered if r[2] is not None]
            n_rows += len(ordered)
            n_undefined += len(ordered) - len(rhos)
            per_slide.append({
                "patient_key": unit["patient_key"],
                "rho": _mean_or_none(rhos),
                "jaccard": _mean_or_none(jaccards),
                "n_seeds": len(ordered),
                "n_seeds_defined": len(rhos),
            })
            clusters.append(unit["cluster"])

        defined = [(s["rho"], c) for s, c in zip(per_slide, clusters, strict=True) if s["rho"] is not None]
        rho_values = [v for v, _ in defined]
        rho_clusters = [c for _, c in defined]
        median_rho, mean_rho = _summary_stats(rho_values)
        entry: dict[str, Any] = {
            "stage": stage,
            "n_slides": len(per_slide),
            "n_clusters": len(set(clusters)),
            "n_rows": n_rows,
            "n_undefined": n_undefined,
            "n_slides_undefined": len(per_slide) - len(defined),
            "median": median_rho,
            "mean": mean_rho,
            "ci95": None,
            "ci_method": CI_METHOD,
            "B": int(B),
            "median_abs_rho": _summary_stats([abs(v) for v in rho_values])[0],
            "mean_jaccard": _mean_or_none([s["jaccard"] for s in per_slide if s["jaccard"] is not None]),
            "reason": None,
            "per_slide": per_slide,
        }
        if not defined:
            entry["reason"] = "no_defined_rho"
        else:
            arr = np.asarray(rho_values, dtype=np.float64)
            result = stats.cluster_bootstrap(
                lambda idx, arr=arr: float(arr[idx].mean()) if len(idx) else None,
                rho_clusters,
                n_boot=B,
                seed=seed,
            )
            if result.ci_low is not None and result.ci_high is not None:
                entry["ci95"] = [float(result.ci_low), float(result.ci_high)]
            entry["reason"] = result.reason
        stages.append(entry)

    flag_entry = next((e for e in stages if e["stage"] == flag_stage), None)
    insensitive: bool | None = None
    flag_reason: str | None = None
    if flag_entry is None:
        flag_reason = "flag_stage_not_run"
    elif flag_entry["median_abs_rho"] is None:
        flag_reason = "no_defined_rho"
    else:
        insensitive = bool(flag_entry["median_abs_rho"] >= flag_abs_rho)
    return {
        "stages": stages,
        "seeds": sorted(seeds),
        "flag": {
            "rule": f"median |rho| >= {flag_abs_rho:g} at {flag_stage}",
            "stage": flag_stage,
            "threshold": float(flag_abs_rho),
            "insensitive_to_parameters": insensitive,
            "reason": flag_reason,
        },
        "caveat": CAVEAT,
    }


# --------------------------------------------------------------------------------------
# Deletion
# --------------------------------------------------------------------------------------

DELETION_CI_METHOD = CI_METHOD


def _record_field(record: Any, name: str) -> Any:
    return record[name] if isinstance(record, Mapping) else getattr(record, name)


def _optional_record_entry(record: Any, name: str, index: int) -> Any:
    """Entry ``index`` of an optional per-q tuple field, or ``None`` when the field is absent or not recorded."""
    values = record.get(name) if isinstance(record, Mapping) else getattr(record, name, None)
    return None if values is None else values[index]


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

    ``flip_rate_top`` is the share of records whose argmax class flips after removing the top-attended patches and
    ``flip_rate_random`` the mean over records of the share of random removals that flip it. They come from the
    optional ``flip_top`` and ``flip_random_rate`` record fields (16-04) and are ``None`` when no evaluated record
    carries them, never 0.
    """
    if len(records) != len(groups):
        raise ValueError(f"groups has length {len(groups)} but records has length {len(records)}.")
    per_q: list[dict[str, Any]] = []
    for q in qs:
        tops: list[float] = []
        randoms: list[float] = []
        flips_top: list[float] = []
        flips_random: list[float] = []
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
            flip_top = _optional_record_entry(record, "flip_top", i)
            flip_random = _optional_record_entry(record, "flip_random_rate", i)
            if flip_top is not None:
                flips_top.append(float(flip_top))
            if flip_random is not None:
                flips_random.append(float(flip_random))
        entry: dict[str, Any] = {
            "q": int(q), "n": len(tops), "n_clusters": len(set(clusters)),
            "mean_drop_top": None, "mean_drop_random": None, "mean_diff": None,
            "ci95": None, "ci_method": DELETION_CI_METHOD, "B": int(B), "reason": None,
            "flip_rate_top": None, "flip_rate_random": None,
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
        entry["flip_rate_top"] = _mean_or_none(flips_top)
        entry["flip_rate_random"] = _mean_or_none(flips_random)
        if result.ci_low is not None and result.ci_high is not None:
            entry["ci95"] = [float(result.ci_low), float(result.ci_high)]
        entry["reason"] = result.reason
        per_q.append(entry)
    return {"qs": [int(q) for q in qs], "per_q": per_q}


# --------------------------------------------------------------------------------------
# Fold stability
# --------------------------------------------------------------------------------------


def stability(attn_by_model: Mapping[str, np.ndarray], *, jaccard_fraction: float | None = None) -> dict[str, Any]:
    """Pairwise Spearman rho between the attention of different models on the same bag.

    Pairs follow the sorted model names; ``median_rho`` is over the defined pairs (``None`` if none). With
    ``jaccard_fraction`` (for example 0.10) every pair also carries ``jaccard`` and ``jaccard_reason`` from
    ``topk_jaccard``; without it the pair records are exactly the Phase 10 ones.
    """
    names = sorted(attn_by_model)
    pairs: list[dict[str, Any]] = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            rho, reason = spearman(attn_by_model[a], attn_by_model[b])
            pair: dict[str, Any] = {"a": a, "b": b, "rho": rho, "reason": reason}
            if jaccard_fraction is not None:
                pair["jaccard"], pair["jaccard_reason"] = topk_jaccard(
                    attn_by_model[a], attn_by_model[b], jaccard_fraction,
                )
            pairs.append(pair)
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


def _slide_mean_ci(
    per_slide: Sequence[float | None],
    clusters: Sequence[Hashable],
    n_pairs: int,
    n_undefined_pairs: int,
    *,
    B: int,
    seed: int,
) -> dict[str, Any]:
    """Median, mean and cluster-bootstrap 95 % interval of per-slide values; ``None`` slides are left out."""
    defined = [(v, c) for v, c in zip(per_slide, clusters, strict=True) if v is not None]
    values = [v for v, _ in defined]
    median, mean = _summary_stats(values)
    entry: dict[str, Any] = {
        "n_slides": len(per_slide),
        "n_clusters": len(set(clusters)),
        "n_pairs": n_pairs,
        "n_undefined_pairs": n_undefined_pairs,
        "n_slides_undefined": len(per_slide) - len(defined),
        "median": median,
        "mean": mean,
        "ci95": None,
        "ci_method": CI_METHOD,
        "B": int(B),
        "reason": None,
    }
    if not defined:
        entry["reason"] = "no_defined_values"
        return entry
    arr = np.asarray(values, dtype=np.float64)
    result = stats.cluster_bootstrap(
        lambda idx, arr=arr: float(arr[idx].mean()) if len(idx) else None,
        [c for _, c in defined],
        n_boot=B,
        seed=seed,
    )
    if result.ci_low is not None and result.ci_high is not None:
        entry["ci95"] = [float(result.ci_low), float(result.ci_high)]
    entry["reason"] = result.reason
    return entry


def summarize_stability_ci(
    per_slide: Sequence[Mapping[str, Any]],
    *,
    groups: Sequence[Hashable],
    B: int,
    seed: int,
) -> dict[str, Any]:
    """Slide-level stability of rho and top-k Jaccard with patient-cluster bootstrap intervals (D-25).

    Each row is ``{patient_key, stability}`` where ``stability`` is the ``stability()`` output of that slide (built
    with ``jaccard_fraction`` for the Jaccard part); ``groups`` holds the bootstrap cluster of every row. Per slide
    the defined pair values are averaged, then the median, the mean and the 95 % interval of the mean over slides
    come from ``stats.cluster_bootstrap`` (R-36). A pair whose rho is undefined (a constant attention vector, for
    example) is counted in ``n_undefined_pairs`` and never averaged as 0; a slide without a defined value is left
    out of that statistic (``n_slides_undefined``).
    """
    if len(per_slide) != len(groups):
        raise ValueError(f"groups has length {len(groups)} but per_slide has length {len(per_slide)}.")
    models: set[str] = set()
    values: dict[str, list[float | None]] = {"rho": [], "jaccard": []}
    n_pairs = {"rho": 0, "jaccard": 0}
    n_undefined = {"rho": 0, "jaccard": 0}
    rows: list[dict[str, Any]] = []
    for row in per_slide:
        pairs = row["stability"]["pairs"]
        slide: dict[str, Any] = {"patient_key": row["patient_key"], "n_pairs": len(pairs)}
        for name in ("rho", "jaccard"):
            pair_values = [p[name] for p in pairs if name in p]
            defined = [float(v) for v in pair_values if v is not None]
            n_pairs[name] += len(pair_values)
            n_undefined[name] += len(pair_values) - len(defined)
            mean = _mean_or_none(defined)
            slide[name] = mean
            values[name].append(mean)
        for pair in pairs:
            models.update((pair["a"], pair["b"]))
        rows.append(slide)
    return {
        "models": sorted(models),
        "rho": _slide_mean_ci(values["rho"], groups, n_pairs["rho"], n_undefined["rho"], B=B, seed=seed),
        "jaccard": _slide_mean_ci(values["jaccard"], groups, n_pairs["jaccard"], n_undefined["jaccard"], B=B, seed=seed),
        "per_slide": rows,
        "caveat": CAVEAT,
    }


# --------------------------------------------------------------------------------------
# Channel-gate summary (V4 only)
# --------------------------------------------------------------------------------------

CHANNEL_GATE_LABEL = "channel-gate summary, not importance; association only"


def channel_gate_summary(gate_mean: Any, attention: Any) -> tuple[dict[str, Any] | None, str | None]:
    """Per-branch mean channel gate of one slide and its attention-weighted mean (D-26); ``(None, reason)`` if undefined.

    ``gate_mean`` is the ``[N, B]`` ``channel_gate_mean`` of a channel-attention model (``None`` for models without
    a channel gate gives ``(None, "no_channel_gate")``), ``attention`` the ``[N]`` attention weights, renormalised
    to sum to one. The numbers describe the learned gate, not the importance of a branch.
    Shape mismatches and non-finite or negative values raise ``ValueError``.
    """
    if gate_mean is None:
        return None, "no_channel_gate"
    gate = np.asarray(gate_mean, dtype=np.float64)
    if gate.ndim != 2:
        raise ValueError(f"gate_mean must have shape [N, B], got {gate.shape}.")
    weights = _as_vector(attention, "attention")
    if weights.shape[0] != gate.shape[0]:
        raise ValueError(f"attention has length {weights.shape[0]} but gate_mean has {gate.shape[0]} rows.")
    if not np.isfinite(gate).all():
        raise ValueError("gate_mean contains non-finite values.")
    if bool((weights < 0).any()):
        raise ValueError("attention contains negative values.")
    if gate.shape[0] == 0 or gate.shape[1] == 0:
        return None, "empty_input"
    total = float(weights.sum())
    if not total > 0.0:
        return None, "attention_sum_not_positive"
    return {
        "n_patches": int(gate.shape[0]),
        "n_branches": int(gate.shape[1]),
        "mean_gate": [float(v) for v in gate.mean(axis=0)],
        "attention_weighted_gate": [float(v) for v in (weights / total) @ gate],
        "label": CHANNEL_GATE_LABEL,
    }, None
