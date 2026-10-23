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
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from wsi_ai.evaluation import bias, stats, wording
from wsi_ai.evaluation.calibration import apply_temperature, calibration_summary
from wsi_ai.evaluation.cv_analysis import MODEL_SELECTION_LABEL
from wsi_ai.evaluation.metrics import (
    balanced_accuracy,
    binary_auroc,
    brier_score,
    classification_metrics,
    nll_from_logits,
)
from wsi_ai.evaluation.uncertainty import wilson_interval
from wsi_ai.models.model_card import (
    HELD_OUT_RANDOMISATION_FLAG_LEVEL,
    HELD_OUT_RANDOMISATION_LEVELS,
    HELD_OUT_RUN_ID_PATTERN,
)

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

STRATA_LABEL = "descriptive; too small for inference"
SINGLE_CLASS_REASON = "single-class stratum"
MULTIPLICITY_NOTE = "none — descriptive"
#: Smallest number of discordant pairs, all in one direction, that reaches p <= 0.05 in the exact McNemar test.
MIN_DISCORDANT_ONE_DIRECTION_FOR_P05 = 6
H2_COMPARATOR_PLACEHOLDER = "from_phase9_h2_comparator"
#: The deployed member's held-out ROC-AUC above this value (strictly) requires a shortcut review (DATASET 7.3, D-21).
SHORTCUT_ROC_AUC_THRESHOLD = 0.95
BANDS_UNDEFINED_REASON = "no bands defined"
BAND_LABELS = ("low", "moderate", "high")
SELECTIVE_NOTE = "descriptive; the bands are the card's own, none was derived from these slides"
HELD_OUT_COMPARISON_NOTE = "Descriptive only: the held-out set is too small to rank variants."
ATTENTION_OTHER_WEIGHTS_REASON = "attention checks ran on another weights file"
ATTENTION_NOT_RUN_REASON = "attention checks were not run"
_HEX12 = re.compile(r"[0-9a-f]{12}")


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


def _require_pseudonymous(rows: Iterable[Mapping[str, Any]]) -> None:
    """Refuse a row whose ``patient_key`` is not a pseudonymous ``pat_`` key (R-27); the value is never echoed."""
    for row in rows:
        if not str(row["patient_key"]).startswith("pat_"):
            raise ValueError("patient_key must be a pseudonymous 'pat_' key (R-27); an identifier-like value was refused")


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
    ordered = _sorted_rows(preds)
    _require_pseudonymous(ordered)
    prep = _prepare(ordered, names, names[-1])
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


# --------------------------------------------------------------------------------------
# Strata (D-19): descriptive, acquisition metadata joined on slide_id
# --------------------------------------------------------------------------------------


def strata_metrics(
    preds: Iterable[Mapping[str, Any]],
    metadata: Mapping[str, Mapping[str, Any]],
    *,
    strata: Sequence[str],
    class_names: Sequence[str] = DEFAULT_CLASS_NAMES,
    positive_class: str = "LUSC",
) -> dict[str, Any]:
    """Per-level accuracy, Brier and AUC of one member over acquisition strata, labelled descriptive (D-19).

    ``metadata`` is ``bias.load_acquisition_metadata`` output (keyed by ``slide_id``, never by a barcode). The
    Phase 7 :func:`bias.stratified_metrics` supplies accuracy with its Wilson interval and the AUC (the rows are fed
    with ``repeat`` 0, RESEARCH C17); this function adds the class counts and the Brier score per level. A level
    holding one class has ``roc_auc`` null with "single-class stratum"; a stratum with one level is flagged
    ``single_level``; a level with one slide reports ``n`` 1. Every value is descriptive: the levels hold a handful
    of slides, far too few for inference.
    """
    names = tuple(class_names)
    ordered = _sorted_rows(preds)
    _require_pseudonymous(ordered)
    prep = _prepare(ordered, names, positive_class)
    feed = [
        {
            "repeat": 0,
            "slide_id": str(row["slide_id"]),
            "probabilities": prep.probs[i].tolist(),
            "true_index": int(prep.y[i]),
        }
        for i, row in enumerate(ordered)
    ]
    reference = bias.stratified_metrics(feed, metadata, strata=list(strata), positive_index=prep.positive)
    out: dict[str, Any] = {}
    for stratum in strata:
        members: dict[str, list[int]] = {}
        for i, row in enumerate(ordered):
            value = metadata.get(str(row["slide_id"]), {}).get(stratum)
            level = bias.MISSING_LEVEL if value is None else str(value)
            members.setdefault(level, []).append(i)
        by_level = reference[stratum]["rep_0"]
        levels: dict[str, Any] = {}
        for level in sorted(members):
            idx = np.asarray(members[level], dtype=np.int64)
            ref = by_level[level]
            if ref["n"] != idx.size:
                raise ValueError(f"stratum {stratum!r}: level sizes disagree with bias.stratified_metrics")
            y = prep.y[idx]
            counts = {name: int((y == c).sum()) for c, name in enumerate(names)}
            single_class = sum(1 for v in counts.values() if v > 0) < 2
            brier, _ = brier_score(y, prep.probs[idx])
            levels[level] = {
                "n": int(idx.size),
                "n_correct": int(ref["n_correct"]),
                "class_counts": counts,
                "accuracy": float(ref["accuracy"]),
                "accuracy_wilson95": ref["accuracy_ci95"],
                "brier": _finite_or_none(brier),
                "roc_auc": None if single_class else ref["roc_auc"],
                "roc_auc_reason": SINGLE_CLASS_REASON if single_class else ref["roc_auc_reason"],
            }
        out[stratum] = {
            "single_level": bool(reference[stratum]["single_level"]),
            "n_levels": len(levels),
            "levels": levels,
        }
    return {
        "label": STRATA_LABEL,
        "n_slides": prep.n,
        "class_names": list(names),
        "positive_class": positive_class,
        "strata": out,
    }


# --------------------------------------------------------------------------------------
# Descriptive paired comparisons (D-20)
# --------------------------------------------------------------------------------------


def _paired_values(pa: _Prepared, pb: _Prepared, idx: np.ndarray) -> dict[str, tuple[_Value, _Value]]:
    """``{metric: (value of a, value of b)}`` on the rows ``idx``: ROC-AUC, accuracy, balanced accuracy."""
    y = pa.y[idx]
    positive = (y == pa.positive).astype(np.int64)
    classes = len(pa.class_names)
    out: dict[str, tuple[_Value, _Value]] = {}
    sides: list[dict[str, _Value]] = []
    for prep in (pa, pb):
        p = prep.probs[idx]
        pred = p.argmax(axis=1)
        sides.append(
            {
                "roc_auc": binary_auroc(positive, p[:, prep.positive]),
                "accuracy": (float((pred == y).mean()), None),
                "balanced_accuracy": balanced_accuracy(y, pred, classes),
            }
        )
    for name in ("roc_auc", "accuracy", "balanced_accuracy"):
        out[name] = (sides[0][name], sides[1][name])
    return out


def _delta(pair: tuple[_Value, _Value]) -> _Value:
    (value_a, reason_a), (value_b, reason_b) = pair
    number_a, number_b = _finite_or_none(value_a), _finite_or_none(value_b)
    if number_a is None or number_b is None:
        return None, reason_a or reason_b or "a member's statistic is undefined"
    return number_a - number_b, None


def paired_comparison(
    preds_a: Iterable[Mapping[str, Any]],
    preds_b: Iterable[Mapping[str, Any]],
    *,
    indices: Sequence[np.ndarray],
    a: str,
    b: str,
    class_names: Sequence[str] = DEFAULT_CLASS_NAMES,
    positive_class: str = "LUSC",
) -> dict[str, Any]:
    """Descriptive comparison "a minus b" of two members scored on the same patients (D-20).

    ``delta_auc``, ``delta_accuracy`` and ``delta_balanced_accuracy`` carry a paired percentile CI: the same shared
    ``indices`` are applied to both members and the interval is taken over the per-replicate differences. The exact
    McNemar test on the discordant pairs (``b`` = a right and b wrong, ``c`` = a wrong and b right) comes from
    ``stats.mcnemar_exact``; its ``p_value`` is reported as ``p_exact`` (null with the reason when there are no
    discordant pairs). ``multiplicity`` is "none — descriptive" and the wording is the single descriptive wording of
    :mod:`wsi_ai.evaluation.wording`: never better, worse or ranked, and never a significance claim.
    """
    names = tuple(class_names)
    rows_a, rows_b = _sorted_rows(preds_a), _sorted_rows(preds_b)
    _require_pseudonymous(rows_a)
    if [r["patient_key"] for r in rows_a] != [r["patient_key"] for r in rows_b]:
        raise ValueError("both members must be scored on the same patients")
    pa = _prepare(rows_a, names, positive_class)
    pb = _prepare(rows_b, names, positive_class)
    if not np.array_equal(pa.y, pb.y):
        raise ValueError("both members must carry the same true labels for the same patients")
    replicates = _check_indices(indices, pa.n)

    everything = np.arange(pa.n, dtype=np.int64)
    point = _paired_values(pa, pb, everything)
    sampled = [_paired_values(pa, pb, idx) for idx in replicates]
    common = {"n_boot": len(replicates), "n_patients": pa.n, "n_slides": pa.n}

    def delta_entry(name: str) -> dict[str, Any]:
        entry = _summarise(_delta(point[name]), [_delta(s[name]) for s in sampled], **common)
        entry["ci_method"] = "paired " + entry["ci_method"]
        return entry

    delta_auc = delta_entry("roc_auc")
    pred_a, pred_b = pa.probs.argmax(axis=1), pb.probs.argmax(axis=1)
    correct_a, correct_b = pred_a == pa.y, pred_b == pb.y
    only_a = int((correct_a & ~correct_b).sum())
    only_b = int((~correct_a & correct_b).sum())
    exact = stats.mcnemar_exact(only_a, only_b)
    return {
        "a": a,
        "b": b,
        "n_patients": pa.n,
        "metric": "roc_auc",
        "delta_auc": delta_auc,
        "delta_accuracy": delta_entry("accuracy"),
        "delta_balanced_accuracy": delta_entry("balanced_accuracy"),
        "mcnemar": {
            "b": only_a,
            "c": only_b,
            "n_discordant": only_a + only_b,
            "p_exact": exact.p_value,
            "reason": exact.reason,
            "test": "exact two-sided McNemar on the discordant pairs",
        },
        "min_discordant_one_direction_for_p05": MIN_DISCORDANT_ONE_DIRECTION_FOR_P05,
        "multiplicity": MULTIPLICITY_NOTE,
        "wording": wording.descriptive_comparison_wording(
            a, b, "ROC-AUC", delta_auc["value"], delta_auc["ci95"], pa.n
        ),
    }


_T_HYPOTHESIS = re.compile(r"T-H(\d+)")


def build_comparisons(
    predictions_by_variant: Mapping[str, Iterable[Mapping[str, Any]]],
    plan_pairs: Sequence[Mapping[str, Any]],
    phase9_comparisons: Mapping[str, Any],
    *,
    indices: Sequence[np.ndarray],
    class_names: Sequence[str] = DEFAULT_CLASS_NAMES,
    positive_class: str = "LUSC",
) -> dict[str, Any]:
    """All descriptive pairs of the plan (D-10, D-20) over one shared index list.

    ``plan_pairs`` is the plan's ``comparisons.pairs`` (``{id, a, b}``). The placeholder
    ``from_phase9_h2_comparator`` is resolved from ``phase9_comparisons["h2_comparator"]["variant"]``, the Phase 9
    choice made on development data: it is never re-chosen on the test. Each ``T-H<k>`` pair carries the Phase 9
    ``H<k>`` confirmatory wording verbatim as ``cv_confirmatory_wording`` (after checking that the Phase 9 row
    compares the same two variants); the descriptive pairs carry ``None``. A pair that involves V0 ends its wording
    with the R-24 note (from :mod:`wording`).
    """
    h2 = phase9_comparisons.get("h2_comparator")
    h2_variant = h2.get("variant") if isinstance(h2, Mapping) else None
    phase9_rows = {
        str(row.get("id")): row for row in phase9_comparisons.get("comparisons", []) if isinstance(row, Mapping)
    }
    rows_cache: dict[str, list[Mapping[str, Any]]] = {}

    def resolve(name: str, pair_id: str) -> str:
        if name != H2_COMPARATOR_PLACEHOLDER:
            return name
        if not isinstance(h2_variant, str) or not h2_variant:
            raise ValueError(
                f"{pair_id}: the Phase 9 comparisons carry no h2_comparator.variant, so the comparator cannot be resolved"
            )
        return h2_variant

    def rows_of(variant: str) -> list[Mapping[str, Any]]:
        if variant not in predictions_by_variant:
            raise ValueError(f"no predictions for variant {variant!r}")
        if variant not in rows_cache:
            rows_cache[variant] = list(predictions_by_variant[variant])
        return rows_cache[variant]

    pairs: list[dict[str, Any]] = []
    for pair in plan_pairs:
        pair_id = str(pair["id"])
        a, b = resolve(str(pair["a"]), pair_id), resolve(str(pair["b"]), pair_id)
        comparison = paired_comparison(
            rows_of(a), rows_of(b), indices=indices, a=a, b=b, class_names=class_names, positive_class=positive_class
        )
        confirmatory: str | None = None
        match = _T_HYPOTHESIS.fullmatch(pair_id)
        if match:
            phase9_id = f"H{match.group(1)}"
            row = phase9_rows.get(phase9_id)
            if row is None:
                raise ValueError(f"{pair_id}: the Phase 9 comparisons have no row {phase9_id}")
            if (row.get("a"), row.get("b")) != (a, b):
                raise ValueError(
                    f"{pair_id}: the Phase 9 row {phase9_id} compares {row.get('a')} with {row.get('b')}, "
                    f"not {a} with {b}"
                )
            text = row.get("wording")
            if not isinstance(text, str):
                raise ValueError(f"{pair_id}: the Phase 9 row {phase9_id} has no wording text")
            confirmatory = text
        pairs.append({"id": pair_id, **comparison, "cv_confirmatory_wording": confirmatory})
    return {
        "family": "descriptive",
        "multiplicity": MULTIPLICITY_NOTE,
        "tests": ["paired_delta_auc_bootstrap", "mcnemar_exact"],
        "h2_comparator": {
            "variant": h2_variant,
            "source": "Phase 9 stats/comparisons.json h2_comparator, never re-chosen on the test",
            "rule": h2.get("rule") if isinstance(h2, Mapping) else None,
        },
        "pairs": pairs,
    }


# --------------------------------------------------------------------------------------
# CV versus test and the shortcut trigger (D-21)
# --------------------------------------------------------------------------------------

_CV_AUC_KEYS = ("mean", "sd", "ci95_corrected", "n_units", "reason")
_TEST_LEAF_KEYS = ("value", "ci95", "ci_method", "reason")
CV_VS_TEST_DELTA_LABEL = "descriptive; CV model-selection estimate minus held-out test value, from different data"


def cv_vs_test(
    cv_summary_variant: Mapping[str, Any],
    test_metrics_variant: Mapping[str, Any],
    *,
    n_institutions: int,
    test_access_count: int,
    deployed: bool = True,
) -> dict[str, Any]:
    """One variant's CV AUROC next to its held-out AUROC, each labelled, plus the shortcut trigger (D-21).

    ``cv_summary_variant`` is the variant's row of the Phase 9 ``stats/table5.json`` (CV mean, SD, corrected CI and
    pooled out-of-fold AUROC are copied, never recomputed); ``test_metrics_variant`` is :func:`heldout_metrics`.
    The CV label is ``cv_analysis.MODEL_SELECTION_LABEL`` and the test label is rendered by
    ``wording.held_out_label`` from the counts. ``shortcut_review_required`` is true only for the deployed member
    and only when its held-out ROC-AUC is strictly above 0.95 (DATASET 7.3). ``deployed`` defaults to true, so a
    caller that forgets it raises the review flag rather than hiding it.
    """
    cv_auc = cv_summary_variant["roc_auc"]
    test_auc = test_metrics_variant["roc_auc"]
    label = wording.held_out_label(int(test_metrics_variant["n_patients"]), n_institutions, test_access_count)
    cv_mean = _finite_or_none(cv_auc.get("mean"))
    test_value = _finite_or_none(test_auc.get("value"))
    if cv_mean is None or test_value is None:
        delta_value, delta_reason = None, "the CV mean or the held-out ROC-AUC is undefined"
    else:
        delta_value, delta_reason = cv_mean - test_value, None
    shortcut = bool(deployed) and test_value is not None and test_value > SHORTCUT_ROC_AUC_THRESHOLD
    return {
        "variant": cv_summary_variant.get("variant"),
        "cv": {
            "label": MODEL_SELECTION_LABEL,
            "roc_auc": {key: cv_auc.get(key) for key in _CV_AUC_KEYS},
            "pooled_oof_roc_auc": json.loads(json.dumps(cv_summary_variant.get("pooled_oof_roc_auc"))),
        },
        "test": {"label": label, "roc_auc": {key: test_auc.get(key) for key in _TEST_LEAF_KEYS}},
        "delta_cv_minus_test": {"value": delta_value, "reason": delta_reason, "label": CV_VS_TEST_DELTA_LABEL},
        "deployed": bool(deployed),
        "shortcut_review_required": shortcut,
        "shortcut_roc_auc_threshold": SHORTCUT_ROC_AUC_THRESHOLD,
    }


# --------------------------------------------------------------------------------------
# Selective prediction (D-18): only with bands the deployed card already defines
# --------------------------------------------------------------------------------------


def _card_bands(card_bands: Any) -> list[tuple[float, str]]:
    """``(min, label)`` of the usable card bands, ascending; entries that are not ``{label, min}`` are ignored."""
    if isinstance(card_bands, (str, bytes)) or not isinstance(card_bands, Sequence):
        return []
    bands: list[tuple[float, str]] = []
    for entry in card_bands:
        if not isinstance(entry, Mapping) or entry.get("label") not in BAND_LABELS:
            continue
        minimum = entry.get("min")
        if isinstance(minimum, bool) or not isinstance(minimum, (int, float)) or not np.isfinite(minimum):
            continue
        bands.append((float(minimum), str(entry["label"])))
    return sorted(bands)


def selective_prediction(
    card_bands: Any,
    preds: Iterable[Mapping[str, Any]],
    *,
    class_names: Sequence[str] = DEFAULT_CLASS_NAMES,
    wilson_alpha: float = 0.05,
) -> dict[str, Any]:
    """Per-band coverage and accuracy-when-covered on the test, only for bands the deployed card defines (D-18).

    ``card_bands`` is the card's ``confidence_bands`` (``[{label: low|moderate|high, min}]``, chosen on
    out-of-fold data). With none defined the result is ``{"bands": None, "reason": BANDS_UNDEFINED_REASON}``. This
    function reads the card's thresholds and never searches or chooses one on the test. The confidence is the top
    class probability, taken from ``calibrated_probabilities`` when every row has them (as ``model_confidence``
    does for an inference) and from ``probabilities`` otherwise. Each band reports its slides, ``coverage`` (share
    of all slides), accuracy with a Wilson interval, and the same for the slides at or above its threshold, which
    is what abstaining below the band would leave.
    """
    bands = _card_bands(card_bands)
    if not bands:
        return {"bands": None, "reason": BANDS_UNDEFINED_REASON}
    names = tuple(class_names)
    ordered = _sorted_rows(preds)
    _require_pseudonymous(ordered)
    prep = _prepare(ordered, names, names[-1])
    calibrated = all(row.get("calibrated_probabilities") is not None for row in ordered)
    if calibrated:
        probs = np.asarray(
            [_vector(row["calibrated_probabilities"], names, "calibrated_probabilities") for row in ordered],
            dtype=np.float64,
        )
    else:
        probs = prep.probs
    confidence = probs.max(axis=1)
    correct = probs.argmax(axis=1) == prep.y
    position = np.searchsorted(np.asarray([m for m, _ in bands]), confidence, side="right") - 1

    def share(mask: np.ndarray) -> tuple[int, int, float | None, list[float] | None]:
        n_rows = int(mask.sum())
        n_right = int(correct[mask].sum())
        interval, _ = _wilson(n_right, n_rows, wilson_alpha)
        return n_rows, n_right, (n_right / n_rows if n_rows else None), interval

    entries: list[dict[str, Any]] = []
    for k, (minimum, label) in enumerate(bands):
        n_in, right_in, acc_in, ci_in = share(position == k)
        n_up, right_up, acc_up, ci_up = share(position >= k)
        entries.append(
            {
                "label": label,
                "min": minimum,
                "n": n_in,
                "coverage": n_in / prep.n,
                "n_correct": right_in,
                "accuracy": acc_in,
                "wilson95": ci_in,
                "n_at_or_above": n_up,
                "coverage_at_or_above": n_up / prep.n,
                "n_correct_at_or_above": right_up,
                "accuracy_at_or_above": acc_up,
                "wilson95_at_or_above": ci_up,
            }
        )
    return {
        "bands": entries,
        "reason": None,
        "n": prep.n,
        "n_below_lowest_band": int((position < 0).sum()),
        "confidence_kind": "calibrated" if calibrated else "uncalibrated",
        "wilson_confidence": 1.0 - wilson_alpha,
        "note": SELECTIVE_NOTE,
    }


# --------------------------------------------------------------------------------------
# The model-card block (D-15, D-33)
# --------------------------------------------------------------------------------------

_BLOCK_LEAF_KEYS = ("value", "ci95", "ci_method", "reason")


def _leaf(entry: Mapping[str, Any]) -> dict[str, Any]:
    return {key: entry.get(key) for key in _BLOCK_LEAF_KEYS}


def _hex12(value: Any, what: str) -> str:
    prefix = str(value)[:12]
    if not _HEX12.fullmatch(prefix):
        raise ValueError(f"{what} must start with 12 lower-case hex characters")
    return prefix


def _access_int(access: Mapping[str, Any], key: str, *, minimum: int) -> int:
    value = access.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"access {key} must be an integer >= {minimum}")
    return value


def _access_hash(access: Mapping[str, Any], key: str) -> str:
    value = access.get(key)
    if value is None:
        value = access.get(f"{key}_prefix")
    if value is None:
        raise ValueError(f"access is missing {key}")
    return _hex12(value, f"access {key}")


def _attention_leaf(entry: Any) -> dict[str, Any]:
    if isinstance(entry, Mapping):
        return {"value": entry.get("value"), "ci95": entry.get("ci95"), "reason": entry.get("reason")}
    return {"value": None, "ci95": None, "reason": "not provided"}


_RANDOMISATION_LEVEL_KEYS = ("randomisation_stage", "randomisation_level", "attention_uv_median_rho", "attention_uv_level")


def _randomisation_level_keys(summary: Mapping[str, Any]) -> dict[str, Any]:
    """The four additive keys naming the randomisation level (all or none; the pre-registered pair only, D-23).

    ``{}`` when the summary carries none of them (the 16-02 shape). A partial set, or a level and stage outside the
    pre-registered map, is a ``ValueError`` (``update_model_card`` maps it to exit 7).
    """
    present = [key for key in _RANDOMISATION_LEVEL_KEYS if key in summary]
    if not present:
        return {}
    if len(present) != len(_RANDOMISATION_LEVEL_KEYS):
        missing = [key for key in _RANDOMISATION_LEVEL_KEYS if key not in summary]
        raise ValueError(f"attention summary carries only some randomisation level keys; missing {missing}")
    stage, level = summary["randomisation_stage"], summary["randomisation_level"]
    if level != HELD_OUT_RANDOMISATION_FLAG_LEVEL or stage != HELD_OUT_RANDOMISATION_LEVELS.get(level):
        raise ValueError(
            f"randomisation level {level!r} with stage {stage!r} is not the pre-registered flag level "
            f"{HELD_OUT_RANDOMISATION_FLAG_LEVEL!r} ({HELD_OUT_RANDOMISATION_LEVELS})"
        )
    if summary["attention_uv_level"] != "attention_head":
        raise ValueError("attention_uv_level must be 'attention_head'")
    return {
        "randomisation_stage": str(stage),
        "randomisation_level": str(level),
        "attention_uv_median_rho": _attention_leaf(summary["attention_uv_median_rho"]),
        "attention_uv_level": "attention_head",
    }


def held_out_card_block(
    member_metrics: Mapping[str, Any],
    calibration: Mapping[str, Any],
    attention_summary: Mapping[str, Any] | None,
    access: Mapping[str, Any],
    n: Mapping[str, Any],
    *,
    member_id: str,
    member_weights_sha256_prefix: str,
    shortcut_review_note: str | None = None,
) -> dict[str, Any]:
    """The ``held_out_test`` block of a ``model-card/1.2`` card for one member (D-33, the 16-10 field list).

    ``member_metrics`` is :func:`heldout_metrics` and ``calibration`` is :func:`calibration_on_test` of the same
    member over the same indices. ``access`` is the access record: ``test_access_count``, ``rerun_count``,
    ``evaluated_at``, ``test_run_id`` and the subject and lock hashes (``subject_sha256`` and
    ``lock_file_sha256_after``, full or already cut), which are reduced to 12-hex prefixes so the card never holds
    a 64-hex string. ``n`` carries ``n_patients``, ``n_slides``, ``n_institutions`` and ``class_counts`` and must
    agree with the metrics. The label comes from ``wording.held_out_label`` and every sentence passes
    ``wording.check_heldout_text``.

    ``attention_summary`` is ``{member_weights_sha256_prefix, randomisation_median_rho, deletion_d_q10,
    fold_stability_median_rho, caveat}`` (the three values are ``{value, ci95}``) and is attached only when its
    prefix equals ``member_weights_sha256_prefix``; otherwise ``attention_checks`` is null with a reason. It may
    also carry the four additive keys ``randomisation_stage``, ``randomisation_level``, ``attention_uv_median_rho``
    (``{value, ci95, reason}``) and ``attention_uv_level`` (all or none, else ``ValueError``; the pair must be the
    pre-registered flag level and its stage, the second level is ``attention_head``, D-23); they are copied into
    ``attention_checks`` next to ``randomisation_median_rho``.
    ``shortcut_review_note`` becomes ``shortcut_review``. Nothing is validated against a card here: the caller
    applies the block with ``model_card.apply_held_out_results`` and validates the result.
    """
    weights_prefix = _hex12(member_weights_sha256_prefix, "member_weights_sha256_prefix")
    count = _access_int(access, "test_access_count", minimum=1)
    rerun = _access_int(access, "rerun_count", minimum=0)
    evaluated_at = access.get("evaluated_at")
    if not isinstance(evaluated_at, str) or not evaluated_at.strip():
        raise ValueError("access evaluated_at must be a non-empty timestamp string")
    run_id = access.get("test_run_id")
    if not isinstance(run_id, str) or not HELD_OUT_RUN_ID_PATTERN.fullmatch(run_id):
        raise ValueError("access test_run_id must match YYYYMMDD-HHMM_heldout_<8 hex>")
    subject = _access_hash(access, "subject_sha256")
    lock_after = _access_hash(access, "lock_file_sha256_after")

    n_patients = int(n["n_patients"])
    n_slides = int(n["n_slides"])
    n_institutions = int(n["n_institutions"])
    if n_patients != member_metrics.get("n_patients") or calibration.get("n_patients") != n_patients:
        raise ValueError("n_patients disagrees with the member metrics or the calibration")
    if n_slides != member_metrics.get("n_slides"):
        raise ValueError("n_slides disagrees with the member metrics")
    class_counts = {str(name): int(value) for name, value in dict(n["class_counts"]).items()}
    supports = {name: int(entry["support"]) for name, entry in member_metrics["per_class"].items()}
    if class_counts != supports:
        raise ValueError("class_counts disagrees with the class supports of the member metrics")

    label = wording.held_out_label(n_patients, n_institutions, count)
    auc = member_metrics["roc_auc"]
    if auc["value"] is None or auc["ci95"] is None:
        result_text = f"ROC-AUC undefined ({auc.get('reason') or 'no reason recorded'})"
    else:
        result_text = f"ROC-AUC {auc['value']:.2f} (95 % CI {auc['ci95'][0]:.2f}–{auc['ci95'][1]:.2f})"
    text = (
        f"Held-out test (site-disjoint; {n_patients} patients, {n_institutions} institutions; "
        f"test accessed {count} time(s)): {result_text}"
    )

    review: dict[str, str] | None = None
    if shortcut_review_note is not None:
        if not isinstance(shortcut_review_note, str) or not shortcut_review_note.strip():
            raise ValueError("shortcut_review_note must be a non-empty string")
        review = {"note": wording.check_heldout_text(shortcut_review_note.strip())}

    attention: dict[str, Any] | None = None
    attention_reason: str | None = None
    if attention_summary is None:
        attention_reason = ATTENTION_NOT_RUN_REASON
    elif attention_summary.get("member_weights_sha256_prefix") != weights_prefix:
        attention_reason = ATTENTION_OTHER_WEIGHTS_REASON
    else:
        attention = {
            "randomisation_median_rho": _attention_leaf(attention_summary.get("randomisation_median_rho")),
            "deletion_d_q10": _attention_leaf(attention_summary.get("deletion_d_q10")),
            "fold_stability_median_rho": _attention_leaf(attention_summary.get("fold_stability_median_rho")),
            "caveat": wording.check_heldout_text(str(attention_summary.get("caveat", ""))),
        }
        attention.update(_randomisation_level_keys(attention_summary))

    def before_after(name: str) -> dict[str, Any]:
        return {stage: _leaf(calibration[name][stage]) for stage in ("before_t", "after_t")}

    metrics: dict[str, Any] = {
        "roc_auc": _leaf(auc),
        "balanced_accuracy": _leaf(member_metrics["balanced_accuracy"]),
        "accuracy": {**_leaf(member_metrics["accuracy"]), "wilson95": member_metrics["accuracy"]["wilson95"]},
        "macro_f1": _leaf(member_metrics["macro_f1"]),
        "pr_auc": {name: _leaf(entry) for name, entry in member_metrics["pr_auc"].items()},
        **{name: before_after(name) for name in _CALIBRATION_METRICS},
    }
    block: dict[str, Any] = {
        "status": "evaluated",
        "label": label,
        "text": wording.check_heldout_text(text),
        "test_access_count": count,
        "rerun_count": rerun,
        "evaluated_at": evaluated_at,
        "test_run_id": run_id,
        "subject_sha256_prefix": subject,
        "lock_file_sha256_after_prefix": lock_after,
        "member_id": str(member_id),
        "member_weights_sha256_prefix": weights_prefix,
        "n_patients": n_patients,
        "n_slides": n_slides,
        "n_institutions": n_institutions,
        "class_counts": class_counts,
        "metrics": metrics,
        "calibration_note": CALIBRATION_NOTE,
        "comparison_note": wording.check_heldout_text(HELD_OUT_COMPARISON_NOTE),
        "small_n_note": wording.check_heldout_text(
            f"{n_patients} patients: intervals are wide; differences between variants cannot be resolved."
        ),
        "shortcut_review": review,
        "attention_checks": attention,
    }
    if attention_reason is not None:
        block["attention_checks_reason"] = attention_reason
    return block
