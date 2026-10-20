"""Held-out aggregation: predictions in, patient-cluster bootstrap metrics out (torch-free, NumPy/SciPy).

This module only wraps and aggregates (R-36, D-15). Every statistic is computed by the Phase 5 owners
(``wsi_ai.evaluation.metrics``, ``calibration``, ``uncertainty`` and ``stats``); nothing here re-implements a
metric, an interval or a resampler. A temperature is only ever *read* from a checkpoint and recorded, it is
never fitted here: this module imports no temperature-fitting function, and the held-out test is scored
once with the temperature that the validation data produced.

Conventions shared with the Phase 5 libraries:

* a prediction file is JSON lines, one row per (member, slide), schema ``heldout-prediction/1.0`` (D-14);
* the held-out set holds exactly one slide per patient (R-09), so a patient-cluster bootstrap resamples whole
  patients and never inflates the precision with two slides of one patient;
* the bootstrap index list is generated once from the rows sorted by ``patient_key`` and shared by every
  member, so paired comparisons see the same replicates (D-15);
* an undefined quantity is ``None`` plus a reason, never 0 (the ``metrics.py`` convention), and every float is
  stored unrounded so that ``json.dumps(result, allow_nan=False)`` succeeds.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from wsi_ai.evaluation import stats
from wsi_ai.evaluation.metrics import binary_auroc

HELDOUT_PREDICTION_SCHEMA = "heldout-prediction/1.0"

REQUIRED_ROW_KEYS = (
    "member_id",
    "variant_id",
    "model_id",
    "weights_sha256_prefix",
    "slide_id",
    "patient_key",
    "site_id",
    "true_index",
    "true_label",
    "logits",
    "probabilities",
    "temperature",
    "calibrated_probabilities",
    "predicted_label",
    "patch_count",
    "bag_feature_key",
)

_CI_CONFIDENCE = 0.95


# --------------------------------------------------------------------------------------
# Loading and the shared bootstrap indices
# --------------------------------------------------------------------------------------


def _reject_constant(token: str) -> Any:
    raise ValueError(f"non-finite JSON constant {token!r} is not allowed")


def load_predictions(path: str | Path) -> list[dict[str, Any]]:
    """Read a ``heldout-prediction/1.0`` JSON-lines file.

    Every row must be a JSON object holding all of :data:`REQUIRED_ROW_KEYS`; a row that carries a ``schema``
    key must carry :data:`HELDOUT_PREDICTION_SCHEMA`. NaN and Infinity literals are refused. An empty file
    raises ``ValueError``. Messages name the file by its base name and the line number only.
    """
    file = Path(path)
    rows: list[dict[str, Any]] = []
    with file.open(encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, start=1):
            text = line.strip()
            if not text:
                continue
            where = f"{file.name}:{line_no}"
            try:
                row = json.loads(text, parse_constant=_reject_constant)
            except ValueError as exc:
                raise ValueError(f"{where}: invalid prediction row ({exc})") from None
            if not isinstance(row, dict):
                raise ValueError(f"{where}: a prediction row must be a JSON object")  # noqa: TRY004
            schema = row.get("schema", HELDOUT_PREDICTION_SCHEMA)
            if schema != HELDOUT_PREDICTION_SCHEMA:
                raise ValueError(f"{where}: schema {schema!r} is not {HELDOUT_PREDICTION_SCHEMA!r}")
            missing = [key for key in REQUIRED_ROW_KEYS if key not in row]
            if missing:
                raise ValueError(f"{where}: missing required keys {missing}")
            rows.append(row)
    if not rows:
        raise ValueError(f"{file.name}: no prediction rows")
    return rows


def _sorted_rows(rows: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Rows sorted by ``patient_key`` (then ``slide_id``), one slide per patient or ``ValueError`` (R-09)."""
    listed = list(rows)
    if not listed:
        raise ValueError("no prediction rows")
    for row in listed:
        for key in ("patient_key", "slide_id", "true_index"):
            if key not in row:
                raise ValueError(f"a prediction row is missing {key!r}")
    ordered = sorted(listed, key=lambda r: (str(r["patient_key"]), str(r["slide_id"])))
    n_slides = len(ordered)
    n_patients = len({r["patient_key"] for r in ordered})
    if n_patients != n_slides:
        raise ValueError(
            f"one slide per patient is required (R-09): {n_slides} slides for {n_patients} patients; "
            "pass the rows of a single member"
        )
    return ordered


def shared_bootstrap_indices(rows: Iterable[Mapping[str, Any]], *, B: int, seed: int) -> list[np.ndarray]:
    """The patient-cluster stratified bootstrap indices shared by every member.

    ``rows`` are the prediction rows of one member. They are sorted by ``patient_key``; the returned arrays
    index that sorted order, which is also the order :func:`heldout_metrics` uses for any row order it is
    given. The Phase 5 cluster bootstrap is called exactly once, with ``strata`` set to ``true_index`` so
    every replicate keeps both classes, and the list is reused unchanged by every member and comparison.
    """
    ordered = _sorted_rows(rows)
    keys = [r["patient_key"] for r in ordered]
    strata = [int(r["true_index"]) for r in ordered]
    return stats.cluster_bootstrap_indices(keys, strata=strata, n_boot=B, seed=seed)


# --------------------------------------------------------------------------------------
# Metric evaluation on one index array
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Prepared:
    y: np.ndarray
    probs: np.ndarray
    logits: np.ndarray
    class_names: tuple[str, ...]
    positive: int

    @property
    def n(self) -> int:
        return int(self.y.shape[0])


def _vector(value: Any, class_names: Sequence[str], what: str) -> list[float]:
    if isinstance(value, Mapping):
        if set(value) != set(class_names):
            raise ValueError(f"{what} must be keyed by exactly the class names {list(class_names)}")
        return [float(value[name]) for name in class_names]
    values = list(value)
    if len(values) != len(class_names):
        raise ValueError(f"{what} must hold {len(class_names)} values, got {len(values)}")
    return [float(v) for v in values]


def _prepare(rows: Iterable[Mapping[str, Any]], class_names: Sequence[str], positive_class: str) -> _Prepared:
    names = tuple(class_names)
    if positive_class not in names:
        raise ValueError(f"positive_class {positive_class!r} is not one of {list(names)}")
    ordered = _sorted_rows(rows)
    y = np.asarray([int(r["true_index"]) for r in ordered], dtype=np.int64)
    if y.min() < 0 or y.max() >= len(names):
        raise ValueError("true_index outside [0, number of classes)")
    for r in ordered:
        if r.get("true_label", names[int(r["true_index"])]) != names[int(r["true_index"])]:
            raise ValueError("true_label disagrees with true_index for a prediction row")
    probs = np.asarray([_vector(r["probabilities"], names, "probabilities") for r in ordered], dtype=np.float64)
    logits = np.asarray([_vector(r["logits"], names, "logits") for r in ordered], dtype=np.float64)
    if not (np.isfinite(probs).all() and np.isfinite(logits).all()):
        raise ValueError("probabilities and logits must be finite")
    return _Prepared(y, probs, logits, names, names.index(positive_class))


def _check_indices(indices: Iterable[Any], n: int) -> list[np.ndarray]:
    replicates = [np.asarray(idx, dtype=np.int64) for idx in indices]
    if not replicates:
        raise ValueError("indices must hold at least one bootstrap replicate")
    for rep in replicates:
        if rep.ndim != 1 or rep.size == 0 or int(rep.min()) < 0 or int(rep.max()) >= n:
            raise ValueError(f"a bootstrap replicate indexes rows outside 0..{n - 1}")
    return replicates


def _finite_or_none(value: Any) -> float | None:
    if value is None:
        return None
    number = float(value)
    return number if np.isfinite(number) else None


_Value = tuple[float | None, str | None]


def _evaluate(prep: _Prepared, idx: np.ndarray) -> dict[str, _Value]:
    """Every reported statistic on the rows ``idx``, each as ``(value | None, reason | None)``."""
    y = prep.y[idx]
    p = prep.probs[idx]
    auc, auc_reason = binary_auroc((y == prep.positive).astype(np.int64), p[:, prep.positive])
    return {"roc_auc": (auc, auc_reason)}


def _summarise(
    point: _Value,
    replicates: Sequence[_Value],
    *,
    n_boot: int,
    n_patients: int,
    n_slides: int,
) -> dict[str, Any]:
    """``{value, ci95, ci_method, n_patients, n_slides, undefined_resamples, reason}`` for one statistic.

    Same rule as ``stats.cluster_bootstrap``: an undefined or non-finite replicate is counted, not dropped
    silently, and the 95 % interval is the percentile interval of the defined replicates.
    """
    value = _finite_or_none(point[0])
    defined: list[float] = []
    undefined = 0
    for rep_value, _ in replicates:
        number = _finite_or_none(rep_value)
        if number is None:
            undefined += 1
        else:
            defined.append(number)
    out: dict[str, Any] = {
        "value": value,
        "ci95": None,
        "ci_method": f"patient-cluster stratified bootstrap, B={n_boot}, percentile",
        "n_patients": n_patients,
        "n_slides": n_slides,
        "undefined_resamples": undefined,
        "reason": None,
    }
    if value is None:
        out["reason"] = point[1] or "statistic undefined on the full sample"
        return out
    if not defined:
        out["reason"] = "all resamples undefined"
        return out
    alpha = 1.0 - _CI_CONFIDENCE
    low, high = np.percentile(np.asarray(defined, dtype=np.float64), [100 * alpha / 2, 100 * (1 - alpha / 2)])
    out["ci95"] = [float(low), float(high)]
    if undefined:
        out["reason"] = f"{undefined} of {n_boot} resamples undefined"
    return out


def heldout_metrics(
    preds: Iterable[Mapping[str, Any]],
    class_names: Sequence[str],
    *,
    indices: Sequence[np.ndarray],
    positive_class: str = "LUSC",
) -> dict[str, Any]:
    """Held-out metrics of one member with patient-cluster bootstrap CIs over the shared ``indices``.

    ``preds`` are the prediction rows of one member in any order; they are sorted by ``patient_key`` so the
    result does not depend on the row order, and ``indices`` must come from :func:`shared_bootstrap_indices`.
    """
    prep = _prepare(preds, class_names, positive_class)
    replicates = _check_indices(indices, prep.n)
    point = _evaluate(prep, np.arange(prep.n, dtype=np.int64))
    sampled = [_evaluate(prep, idx) for idx in replicates]
    common = {"n_boot": len(replicates), "n_patients": prep.n, "n_slides": prep.n}
    return {
        "n_patients": prep.n,
        "n_slides": prep.n,
        "class_names": list(prep.class_names),
        "positive_class": positive_class,
        "roc_auc": _summarise(point["roc_auc"], [s["roc_auc"] for s in sampled], **common),
    }
