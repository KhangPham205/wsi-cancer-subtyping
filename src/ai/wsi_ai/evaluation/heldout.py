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
from wsi_ai.evaluation.calibration import apply_temperature, calibration_summary
from wsi_ai.evaluation.metrics import (
    binary_auroc,
    brier_score,
    classification_metrics,
    nll_from_logits,
)
from wsi_ai.evaluation.uncertainty import wilson_interval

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

AUX_LABEL = "auxiliary model; not an estimate of any deployed model"
BCA_OMITTED_REASON = "not provided by wsi_ai.evaluation.stats"
DEFAULT_ECE_BINS: dict[str, int] = {"equal_mass": 5, "equal_width": 10}
DEFAULT_CLASS_NAMES: tuple[str, ...] = ("LUAD", "LUSC")

CALIBRATION_HEADLINE_NOTE = "Brier is the headline; ECE at n≈30 is noisy and biased upward"
CALIBRATION_NOTE = "T fitted on pooled CV out-of-fold logits, never on the test"
NO_TEMPERATURE_REASON = "no temperature in checkpoint"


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


def _undefined_reason(value: Any, reason: str) -> str | None:
    return None if value is not None else reason


def _evaluate(prep: _Prepared, idx: np.ndarray, ece_bins: Mapping[str, int] | None) -> dict[str, _Value]:
    """Every reported statistic on the rows ``idx``, each as ``(value | None, reason | None)``.

    ``ece_bins=None`` selects the auxiliary set (ROC-AUC and accuracy only, D-16).
    """
    y = prep.y[idx]
    p = prep.probs[idx]
    auc, auc_reason = binary_auroc((y == prep.positive).astype(np.int64), p[:, prep.positive])
    out: dict[str, _Value] = {
        "roc_auc": (auc, auc_reason),
        "accuracy": (float((p.argmax(axis=1) == y).mean()), None),
    }
    if ece_bins is None:
        return out

    cm = classification_metrics(y, p, list(prep.class_names))
    out["balanced_accuracy"] = (cm["balanced_accuracy"], cm["balanced_accuracy_undefined_reason"])
    out["macro_f1"] = (cm["macro_f1"], _undefined_reason(cm["macro_f1"], "no class has a defined F1"))
    for entry in cm["per_class"]:
        name = entry["class_name"]
        out[f"precision:{name}"] = (
            entry["precision"], _undefined_reason(entry["precision"], "class never predicted")
        )
        out[f"recall:{name}"] = (
            entry["recall"], _undefined_reason(entry["recall"], "no true samples of this class")
        )
        out[f"f1:{name}"] = (
            entry["f1"], _undefined_reason(entry["f1"], "class absent from y_true and never predicted")
        )
        out[f"pr_auc:{name}"] = (entry["average_precision"], entry["average_precision_undefined_reason"])
    out["brier"] = brier_score(y, p)
    out["nll"] = nll_from_logits(y, prep.logits[idx], 1.0)
    calibration = calibration_summary(
        y, p, equal_mass_bins=ece_bins["equal_mass"], equal_width_bins=ece_bins["equal_width"]
    )
    out["ece_em5"] = (calibration["ece_em5"], calibration["reason"])
    out["ece_ew10"] = (calibration["ece_ew10"], calibration["reason"])
    return out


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


def _check_ece_bins(ece_bins: Mapping[str, int] | None) -> dict[str, int]:
    bins = dict(DEFAULT_ECE_BINS if ece_bins is None else ece_bins)
    if set(bins) != {"equal_mass", "equal_width"}:
        raise ValueError("ece_bins must have exactly the keys 'equal_mass' and 'equal_width'")
    return bins


def _wilson(successes: int, n: int, alpha: float) -> tuple[list[float] | None, str | None]:
    interval, reason = wilson_interval(int(successes), int(n), confidence=1.0 - alpha)
    if interval is None:
        return None, reason
    return [float(interval[0]), float(interval[1])], None


def _with_wilson(metric: dict[str, Any], successes: int, n: int, alpha: float) -> dict[str, Any]:
    interval, reason = _wilson(successes, n, alpha)
    return {**metric, "wilson95": interval, "wilson_confidence": 1.0 - alpha, "wilson95_reason": reason}


def heldout_metrics(
    preds: Iterable[Mapping[str, Any]],
    class_names: Sequence[str],
    *,
    indices: Sequence[np.ndarray],
    wilson_alpha: float = 0.05,
    ece_bins: Mapping[str, int] | None = None,
    temperature: float | None = None,
    positive_class: str = "LUSC",
) -> dict[str, Any]:
    """Held-out metrics of one member with patient-cluster bootstrap CIs over the shared ``indices`` (D-16).

    ``preds`` are the prediction rows of one member in any order; they are sorted by ``patient_key`` so the
    result does not depend on the row order, and ``indices`` must come from :func:`shared_bootstrap_indices`.
    The scored probabilities are the member's own ``probabilities`` (before any temperature). ``temperature``
    is the checkpoint's value, recorded for the calibration step and never fitted here. Every metric is
    ``{value, ci95, ci_method, n_patients, n_slides, undefined_resamples, reason}``; ``accuracy`` and each
    class recall add ``wilson95``. BCa is omitted with its reason.
    """
    bins = _check_ece_bins(ece_bins)
    if temperature is not None and not (np.isfinite(float(temperature)) and float(temperature) > 0.0):
        raise ValueError(f"temperature must be a finite number > 0 or None, got {temperature!r}")
    prep = _prepare(preds, class_names, positive_class)
    replicates = _check_indices(indices, prep.n)
    point = _evaluate(prep, np.arange(prep.n, dtype=np.int64), bins)
    sampled = [_evaluate(prep, idx, bins) for idx in replicates]
    common = {"n_boot": len(replicates), "n_patients": prep.n, "n_slides": prep.n}

    def metric(name: str) -> dict[str, Any]:
        return _summarise(point[name], [s[name] for s in sampled], **common)

    counts = classification_metrics(prep.y, prep.probs, list(prep.class_names))
    cm = np.asarray(counts["confusion_matrix"], dtype=np.int64)
    per_class: dict[str, Any] = {}
    pr_auc: dict[str, Any] = {}
    for c, name in enumerate(prep.class_names):
        support = int(cm[c].sum())
        per_class[name] = {
            "support": support,
            "precision": metric(f"precision:{name}"),
            "recall": _with_wilson(metric(f"recall:{name}"), int(cm[c, c]), support, wilson_alpha),
            "f1": metric(f"f1:{name}"),
        }
        pr_auc[name] = {**metric(f"pr_auc:{name}"), "prevalence": support / prep.n}

    return {
        "n_patients": prep.n,
        "n_slides": prep.n,
        "class_names": list(prep.class_names),
        "positive_class": positive_class,
        "temperature": None if temperature is None else float(temperature),
        "wilson_alpha": wilson_alpha,
        "ece_bins": bins,
        "roc_auc": metric("roc_auc"),
        "balanced_accuracy": metric("balanced_accuracy"),
        "accuracy": _with_wilson(metric("accuracy"), int(np.trace(cm)), prep.n, wilson_alpha),
        "macro_f1": metric("macro_f1"),
        "per_class": per_class,
        "confusion_matrix": {
            "matrix": cm.tolist(),
            "axes": counts["confusion_matrix_axes"],
            "class_names": list(prep.class_names),
        },
        "pr_auc": pr_auc,
        "brier": metric("brier"),
        "nll": metric("nll"),
        "ece_em5": metric("ece_em5"),
        "ece_ew10": metric("ece_ew10"),
        "bca": {"value": None, "ci95": None, "reason": BCA_OMITTED_REASON},
    }


def aux_metrics(
    preds: Iterable[Mapping[str, Any]],
    class_names: Sequence[str],
    *,
    indices: Sequence[np.ndarray],
    positive_class: str = "LUSC",
) -> dict[str, Any]:
    """ROC-AUC and accuracy only, for an auxiliary (fold or seed) member (D-16).

    The result is labelled :data:`AUX_LABEL`: an auxiliary model is not an estimate of any deployed model.
    """
    prep = _prepare(preds, class_names, positive_class)
    replicates = _check_indices(indices, prep.n)
    point = _evaluate(prep, np.arange(prep.n, dtype=np.int64), None)
    sampled = [_evaluate(prep, idx, None) for idx in replicates]
    common = {"n_boot": len(replicates), "n_patients": prep.n, "n_slides": prep.n}
    return {
        "roc_auc": _summarise(point["roc_auc"], [s["roc_auc"] for s in sampled], **common),
        "accuracy": _summarise(point["accuracy"], [s["accuracy"] for s in sampled], **common),
        "label": AUX_LABEL,
    }


# --------------------------------------------------------------------------------------
# Calibration on the test (D-17): the checkpoint's own temperature, never fitted here
# --------------------------------------------------------------------------------------

_CALIBRATION_METRICS = ("brier", "nll", "ece_em5", "ece_ew10")


def _calibration_values(
    y: np.ndarray, logits: np.ndarray, temperature: float, bins: Mapping[str, int]
) -> dict[str, _Value]:
    """Brier, NLL and both ECEs of ``softmax(logits / temperature)`` on the rows ``y``/``logits``."""
    probs = apply_temperature(logits, temperature)
    summary = calibration_summary(
        y, probs, equal_mass_bins=bins["equal_mass"], equal_width_bins=bins["equal_width"]
    )
    return {
        "brier": (summary["brier"], summary["reason"]),
        "nll": nll_from_logits(y, logits, temperature),
        "ece_em5": (summary["ece_em5"], summary["reason"]),
        "ece_ew10": (summary["ece_ew10"], summary["reason"]),
    }


def _check_temperature(temperature: float | None) -> float | None:
    if temperature is None:
        return None
    value = float(temperature)
    if not (np.isfinite(value) and value > 0.0):
        raise ValueError(f"temperature must be a finite number > 0 or None, got {temperature!r}")
    return value


def calibration_on_test(
    preds: Iterable[Mapping[str, Any]],
    temperature: float | None,
    *,
    ece_bins: Mapping[str, int] | None,
    indices: Sequence[np.ndarray],
    class_names: Sequence[str] = DEFAULT_CLASS_NAMES,
) -> dict[str, Any]:
    """Calibration of one member on the held-out test, before and after its own checkpoint temperature (D-17).

    ``temperature`` is the value stored in the member's checkpoint (fitted on pooled CV out-of-fold logits); it
    is only applied here, never estimated: the module has no fitting path, and a test monkeypatches the fitting
    function of ``wsi_ai.evaluation.calibration`` to raise. Before-T is ``softmax(logits)``, after-T is
    ``calibration.apply_temperature(logits, T)``, so the argmax is unchanged for T > 0 (checked, ``ValueError``
    otherwise). Every ``{brier, nll, ece_em5, ece_ew10}`` entry is ``{before_t, after_t}`` of the same leaf shape as
    :func:`heldout_metrics`, with percentile CIs over the shared ``indices``; ``reliability`` holds the bins
    ``{count, mean_confidence, accuracy}`` (plus the edges) of both ECEs. A missing ``temperature`` gives
    ``after_t`` null with the reason "no temperature in checkpoint".
    """
    bins = _check_ece_bins(ece_bins)
    t_value = _check_temperature(temperature)
    names = tuple(class_names)
    prep = _prepare(preds, names, names[-1])
    replicates = _check_indices(indices, prep.n)

    before_p = apply_temperature(prep.logits, 1.0)
    if t_value is not None:
        after_p = apply_temperature(prep.logits, t_value)
        if not np.array_equal(before_p.argmax(axis=1), after_p.argmax(axis=1)):
            raise ValueError("a positive temperature changed the argmax; refusing to report calibration")

    common = {"n_boot": len(replicates), "n_patients": prep.n, "n_slides": prep.n}

    def stage(temp: float) -> tuple[dict[str, _Value], list[dict[str, _Value]]]:
        point = _calibration_values(prep.y, prep.logits, temp, bins)
        sampled = [_calibration_values(prep.y[idx], prep.logits[idx], temp, bins) for idx in replicates]
        return point, sampled

    before_point, before_sampled = stage(1.0)
    after = stage(t_value) if t_value is not None else None

    result: dict[str, Any] = {
        "n_patients": prep.n,
        "n_slides": prep.n,
        "class_names": list(names),
        "temperature": t_value,
        "temperature_source": "checkpoint calibration.temperature, " + CALIBRATION_NOTE,
        "ece_bins": bins,
        "argmax_unchanged": True,
        "headline_note": CALIBRATION_HEADLINE_NOTE,
        "calibration_note": CALIBRATION_NOTE,
    }
    for name in _CALIBRATION_METRICS:
        result[name] = {
            "before_t": _summarise(before_point[name], [s[name] for s in before_sampled], **common),
            "after_t": (
                _summarise(after[0][name], [s[name] for s in after[1]], **common)
                if after is not None
                else _summarise((None, NO_TEMPERATURE_REASON), [], **common)
            ),
        }

    def reliability(probs: np.ndarray) -> dict[str, list[dict[str, Any]]]:
        summary = calibration_summary(
            prep.y, probs, equal_mass_bins=bins["equal_mass"], equal_width_bins=bins["equal_width"]
        )
        return {"ece_em5": summary["reliability_em5"], "ece_ew10": summary["reliability_ew10"]}

    before_bins = reliability(before_p)
    after_bins = reliability(after_p) if t_value is not None else None
    result["reliability"] = {
        key: {"before_t": before_bins[key], "after_t": None if after_bins is None else after_bins[key]}
        for key in ("ece_em5", "ece_ew10")
    }
    return result
