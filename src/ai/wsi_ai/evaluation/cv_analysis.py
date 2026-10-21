"""Cross-validation analysis core for the baseline MIL study (BAS-03, D-19..D-21, D-03(e)).

Torch-free. NumPy at import time, SciPy only inside the Phase 5 functions this module
delegates to. Nothing here implements a statistic: every confidence interval, bootstrap,
temperature fit and calibration number is computed by ``wsi_ai.evaluation.stats``,
``uncertainty``, ``calibration`` or ``metrics`` (R-36, C-09). This module only loads the
out-of-fold (OOF) predictions, groups them into units, and arranges the results into the
JSON shapes that REPORT.md, the model card and Phase 9 read:

* ``cv/summary.json`` (D-20) from :func:`summarize_cv`;
* ``calibration/temperature.json`` and ``calibration/oof_reliability.json`` (D-21) from
  :func:`fit_and_crossfit_temperature`;
* the run-directory leak scan (D-03(e), C-07) from :func:`scan_run_dir`.

The headline of the phase is a *model-selection estimate* (site-preserved 5x3 CV on the
development set), never a test performance; :data:`MODEL_SELECTION_LABEL` is the wording.

Undefined quantities are ``None`` plus a reason (never 0, never a zero-width interval):

* a metric that is undefined for one unit (for example ROC-AUC on a single-class fold) is
  ``None`` in ``unit_values``; it is excluded from the mean, SD and CI, and the number of
  excluded units is reported as ``n_excluded``;
* a repeat whose pooled OOF lacks a class reports ``None`` plus a reason for that metric;
* fewer than two defined units gives ``ci95: None`` with the Phase 5 reason.
"""

from __future__ import annotations

import json
import math
import os
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from wsi_ai.evaluation import wording
from wsi_ai.evaluation.calibration import (
    apply_temperature,
    calibration_summary,
    expected_calibration_error,
    fit_temperature,
)
from wsi_ai.evaluation.metrics import (
    balanced_accuracy,
    binary_auroc,
    brier_score,
    classification_metrics,
    negative_log_likelihood,
)
from wsi_ai.evaluation.stats import corrected_cv_mean_ci
from wsi_ai.evaluation.uncertainty import patient_cluster_bootstrap
from wsi_ai.privacy import scan_public_payload

#: Keys of one OOF line (D-19). There is deliberately no ``patient_id``.
OOF_KEYS = frozenset({
    "repeat", "fold", "slide_id", "patient_key", "site_id", "true_index", "true_label",
    "logits", "probabilities", "unit_model_id", "seed", "lr",
})

#: Wording of the headline numbers (EVALUATION §3.8): a model-selection estimate, not a test result.
MODEL_SELECTION_LABEL = "model-selection estimate (site-preserved 5×3 CV on the development set)"

#: First line of every synthetic report (D-01): a pipeline check, never a performance claim.
SYNTHETIC_BANNER = wording.SYNTHETIC_FIXTURE_BANNER

#: Metrics summarised per unit and pooled (D-20).
HEADLINE_METRICS = (
    "roc_auc", "balanced_accuracy", "accuracy", "macro_f1", "brier", "nll", "ece_em5", "ece_ew10",
)

CI_METHOD = "corrected_repeated_cv_t"
TEMPERATURE_TRANSFER_NOTE = "T from CV fold models applied to the refit model (approximation)"
INSAMPLE_LABEL = "in-sample for T"

#: File suffixes the run-dir scan reads (binary weights and feature files are skipped).
SCAN_SUFFIXES = frozenset({".json", ".jsonl", ".yaml", ".yml", ".md", ".txt"})
#: Identifier kinds that count as a leak in a run directory (C-07 part (ii)).
SCAN_IDENTIFIER_KINDS = frozenset({"TCGA_BARCODE", "GDC_UUID"})


# --------------------------------------------------------------------------------------
# OOF loading (D-19)
# --------------------------------------------------------------------------------------


def _check_row(row: Any, where: str) -> None:
    if not isinstance(row, Mapping):
        raise ValueError(f"{where}: an OOF row must be a JSON object.")
    if "patient_id" in row:
        raise ValueError(f"{where}: OOF rows must not carry patient_id (R-27); use patient_key.")
    missing = sorted(OOF_KEYS - set(row))
    if missing:
        raise ValueError(f"{where}: OOF row is missing keys {missing}.")
    logits, probs = row["logits"], row["probabilities"]
    if not isinstance(logits, Sequence) or isinstance(logits, (str, bytes)) or len(logits) < 2:
        raise ValueError(f"{where}: logits must be a list with one value per class.")
    if not isinstance(probs, Mapping) or len(probs) != len(logits):
        raise ValueError(f"{where}: probabilities must map every class name to a value.")
    if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in logits):
        raise ValueError(f"{where}: logits must be finite numbers.")


def _check_once_per_repeat(rows: Sequence[Mapping[str, Any]], dev_slide_ids: Iterable[str] | None) -> None:
    """Every dev slide appears exactly once per repeat (D-19); errors carry counts, never slide ids."""
    by_repeat: dict[int, list[str]] = {}
    for row in rows:
        by_repeat.setdefault(int(row["repeat"]), []).append(str(row["slide_id"]))
    if not by_repeat:
        raise ValueError("OOF has no rows.")
    if dev_slide_ids is not None:
        expected = set(dev_slide_ids)
    else:
        expected = set(by_repeat[min(by_repeat)])
    for repeat in sorted(by_repeat):
        slides = by_repeat[repeat]
        counts = Counter(slides)
        duplicated = sum(1 for c in counts.values() if c > 1)
        if duplicated:
            raise ValueError(
                f"repeat {repeat}: {duplicated} dev slide(s) appear more than once "
                f"({len(slides)} rows for {len(counts)} distinct slides)."
            )
        seen = set(counts)
        missing, unexpected = len(expected - seen), len(seen - expected)
        if missing or unexpected:
            raise ValueError(
                f"repeat {repeat}: {missing} dev slide(s) missing and {unexpected} unexpected "
                f"(expected {len(expected)}, found {len(seen)})."
            )


def load_oof(path: str | os.PathLike[str], *, dev_slide_ids: Iterable[str] | None = None) -> list[dict[str, Any]]:
    """Read an OOF JSONL file (D-19) and assert the once-per-repeat rule.

    Refuses any row carrying ``patient_id`` and any row missing a D-19 key. With ``dev_slide_ids``
    every repeat must contain exactly those slides once; without it the slide set of the first
    repeat is the reference. Errors name the repeat and counts only, never a slide id.
    """
    rows: list[dict[str, Any]] = []
    with open(path, encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"line {number}: not valid JSON ({exc.msg}).") from None
            _check_row(row, f"line {number}")
            rows.append(row)
    _check_once_per_repeat(rows, dev_slide_ids)
    return rows


# --------------------------------------------------------------------------------------
# Metrics of one set of predictions (delegates to metrics.py / calibration.py)
# --------------------------------------------------------------------------------------

_MetricFn = Callable[[np.ndarray, np.ndarray, Sequence[str]], tuple[float | None, str | None]]


def _fn_roc_auc(y: np.ndarray, p: np.ndarray, names: Sequence[str]) -> tuple[float | None, str | None]:
    return binary_auroc((y == 1).astype(np.int64), p[:, 1])


def _fn_balanced_accuracy(y: np.ndarray, p: np.ndarray, names: Sequence[str]) -> tuple[float | None, str | None]:
    return balanced_accuracy(y, p.argmax(axis=1), len(names))


def _fn_accuracy(y: np.ndarray, p: np.ndarray, names: Sequence[str]) -> tuple[float | None, str | None]:
    if y.shape[0] == 0:
        return None, "no samples"
    return float((p.argmax(axis=1) == y).mean()), None


def _fn_macro_f1(y: np.ndarray, p: np.ndarray, names: Sequence[str]) -> tuple[float | None, str | None]:
    value = classification_metrics(y, p, list(names)).get("macro_f1")
    return value, (None if value is not None else "no class with a defined F1")


def _fn_brier(y: np.ndarray, p: np.ndarray, names: Sequence[str]) -> tuple[float | None, str | None]:
    return brier_score(y, p)


def _fn_nll(y: np.ndarray, p: np.ndarray, names: Sequence[str]) -> tuple[float | None, str | None]:
    return negative_log_likelihood(y, p)


def _fn_ece(n_bins: int, strategy: str) -> _MetricFn:
    def fn(y: np.ndarray, p: np.ndarray, names: Sequence[str]) -> tuple[float | None, str | None]:
        result = expected_calibration_error(y, p, n_bins=n_bins, strategy=strategy)  # type: ignore[arg-type]
        return result.value, result.reason

    return fn


_METRIC_FNS: dict[str, _MetricFn] = {
    "roc_auc": _fn_roc_auc,
    "balanced_accuracy": _fn_balanced_accuracy,
    "accuracy": _fn_accuracy,
    "macro_f1": _fn_macro_f1,
    "brier": _fn_brier,
    "nll": _fn_nll,
    "ece_em5": _fn_ece(5, "equal_mass"),
    "ece_ew10": _fn_ece(10, "equal_width"),
}
assert tuple(_METRIC_FNS) == HEADLINE_METRICS


def _arrays(rows: Sequence[Mapping[str, Any]], class_names: Sequence[str]) -> tuple[np.ndarray, np.ndarray]:
    """``(y_true, probabilities)`` as arrays, probabilities ordered like ``class_names``."""
    if len(class_names) != 2:
        raise ValueError(f"cv_analysis handles the two-class task only, got {len(class_names)} classes.")
    y = np.asarray([int(r["true_index"]) for r in rows], dtype=np.int64)
    p = np.asarray([[float(r["probabilities"][c]) for c in class_names] for r in rows], dtype=np.float64)
    return y, p.reshape(len(rows), len(class_names))


def _metrics_of(y: np.ndarray, p: np.ndarray, class_names: Sequence[str]) -> dict[str, Any]:
    values: dict[str, float | None] = {}
    reasons: dict[str, str] = {}
    for name in HEADLINE_METRICS:
        value, reason = _METRIC_FNS[name](y, p, class_names)
        values[name] = None if value is None else float(value)
        if value is None:
            reasons[name] = reason or "undefined"
    return {**values, "reasons": reasons}


def unit_metrics(rows: Sequence[Mapping[str, Any]], class_names: Sequence[str]) -> dict[str, Any]:
    """Headline metrics of one unit (one outer fold's OOF rows).

    Returns ``{<metric>: float | None, ..., "n": int, "reasons": {<metric>: reason}}``; a metric that
    is undefined (single-class fold, ...) is ``None`` with its reason, never a placeholder number.
    ROC-AUC is the one-vs-rest AUROC of the positive (second) class.
    """
    y, p = _arrays(rows, class_names)
    out = _metrics_of(y, p, class_names)
    out["n"] = int(y.shape[0])
    return out


def cv_test_train_ratio(split: Any) -> float:
    """Mean over folds of ``|outer val| / (|outer train| + |inner val|)`` (≈ 0.25 for 5-fold; D-20, 09 D-26)."""
    folds = list(split.folds)
    if not folds:
        raise ValueError("split has no folds.")
    return float(np.mean([len(f.val) / (len(f.train) + len(f.inner_val)) for f in folds]))


# --------------------------------------------------------------------------------------
# summarize_cv (D-20)
# --------------------------------------------------------------------------------------


def _sd(values: Sequence[float]) -> float | None:
    return float(np.std(np.asarray(values, dtype=np.float64), ddof=1)) if len(values) >= 2 else None


def _mean(values: Sequence[float]) -> float | None:
    return float(np.mean(np.asarray(values, dtype=np.float64))) if values else None


def _units(rows: Sequence[Mapping[str, Any]]) -> list[tuple[tuple[int, int], list[Mapping[str, Any]]]]:
    grouped: dict[tuple[int, int], list[Mapping[str, Any]]] = {}
    for row in rows:
        grouped.setdefault((int(row["repeat"]), int(row["fold"])), []).append(row)
    return sorted(grouped.items())


def _metric_block(
    unit_values: list[float | None],
    unit_repeats: list[int],
    reasons: list[str | None],
    ratio: float,
) -> dict[str, Any]:
    defined = [v for v in unit_values if v is not None]
    ci = corrected_cv_mean_ci(defined, ratio).to_dict()  # delegation only (R-36)
    repeat_means: list[float | None] = []
    for repeat in sorted(set(unit_repeats)):
        in_repeat = [v for v, r in zip(unit_values, unit_repeats, strict=True) if r == repeat and v is not None]
        repeat_means.append(_mean(in_repeat))
    defined_repeat_means = [m for m in repeat_means if m is not None]
    excluded_reasons = sorted({r for v, r in zip(unit_values, reasons, strict=True) if v is None and r})
    return {
        "unit_values": unit_values,
        "mean": ci["mean"],
        "sd": _sd(defined),
        "repeat_means": repeat_means,
        "sd_repeat_means": _sd(defined_repeat_means),
        "ci95": ci["ci"],
        "ci_method": CI_METHOD,
        "ratio": float(ratio),
        "correction_factor": ci["correction_factor"],
        "ci_reason": ci["reason"],
        "n_excluded": len(unit_values) - len(defined),
        "excluded_reasons": excluded_reasons,
    }


def _distribution(values: list[float]) -> dict[str, Any] | None:
    if not values:
        return None
    arr = np.asarray(values, dtype=np.float64)
    return {
        "n": int(arr.size),
        "min": float(arr.min()),
        "median": float(np.median(arr)),
        "max": float(arr.max()),
        "values": [float(v) for v in values],
    }


def _report_numbers(value: Any) -> list[float]:
    if value is None:
        return []
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return [float(value)]
    return [float(v) for v in value]


def summarize_cv(
    oof_rows: Sequence[Mapping[str, Any]],
    *,
    class_names: Sequence[str],
    ratio: float,
    label: str,
    variant: str = "V0",
    unit_reports: Sequence[Mapping[str, Any]] | None = None,
    test_access_count: int = 0,
    n_boot: int = 10000,
    seed: int = 1337,
) -> dict[str, Any]:
    """The D-20 summary (``cv/summary.json``).

    ``metrics[<m>]`` aggregates the per-unit values (J units, ordered by repeat then fold): mean, SD,
    repeat means, SD of the repeat means and the corrected 95 % CI from
    :func:`wsi_ai.evaluation.stats.corrected_cv_mean_ci` with the given test/train ``ratio``
    (``MeanCI.ci`` is stored as ``ci95``; the correction factor and the Phase 5 reason for a missing
    CI are kept next to it). ``pooled_oof["rep_<r>"]`` comes from :func:`pooled_oof_metrics`.

    ``unit_reports`` (one mapping per unit, optional) may carry ``best_epoch``, ``stopped_early`` and
    ``epoch_seconds`` (a number or a list of numbers); they fill ``best_epoch_distribution``,
    ``stopped_early_count`` and ``epoch_seconds`` and are ``None`` when absent.
    """
    _check_once_per_repeat(oof_rows, None)
    units = _units(oof_rows)
    unit_repeats = [key[0] for key, _ in units]
    per_unit = [_metrics_of(*_arrays(rows, class_names), class_names) for _, rows in units]

    metrics = {
        name: _metric_block(
            [u[name] for u in per_unit],
            unit_repeats,
            [u["reasons"].get(name) for u in per_unit],
            ratio,
        )
        for name in HEADLINE_METRICS
    }

    first_repeat = min(unit_repeats)
    reference = [r for r in oof_rows if int(r["repeat"]) == first_repeat]
    patients_by_class: dict[str, set[str]] = {name: set() for name in class_names}
    for r in reference:
        patients_by_class.setdefault(str(r["true_label"]), set()).add(str(r["patient_key"]))
    sites = {r["site_id"] for r in reference if r["site_id"] is not None}

    pooled: dict[str, Any] = {}
    for repeat in sorted(set(unit_repeats)):
        pooled[f"rep_{repeat}"] = pooled_oof_metrics(
            [r for r in oof_rows if int(r["repeat"]) == repeat], class_names, n_boot=n_boot, seed=seed
        )

    best_epochs: list[float] = []
    stopped_early: int | None = None
    epoch_seconds: list[float] = []
    if unit_reports is not None:
        stopped_early = 0
        for report in unit_reports:
            best_epochs.extend(_report_numbers(report.get("best_epoch")))
            epoch_seconds.extend(_report_numbers(report.get("epoch_seconds")))
            stopped_early += 1 if report.get("stopped_early") else 0
    seconds = None
    if epoch_seconds:
        arr = np.asarray(epoch_seconds, dtype=np.float64)
        seconds = {"median": float(np.median(arr)), "p90": float(np.percentile(arr, 90)), "n": int(arr.size)}

    return {
        "variant": variant,
        "label": label,
        "n_patients": len({str(r["patient_key"]) for r in reference}),
        "n_slides": len(reference),
        "class_counts": {name: len(keys) for name, keys in patients_by_class.items()},
        "n_institutions": len(sites),
        "metrics": metrics,
        "pooled_oof": pooled,
        "best_epoch_distribution": _distribution(best_epochs),
        "stopped_early_count": stopped_early,
        "epoch_seconds": seconds,
        "test_access_count": int(test_access_count),
    }


# --------------------------------------------------------------------------------------
# Pooled OOF with the patient-cluster, class-stratified bootstrap (D-20)
# --------------------------------------------------------------------------------------


def pooled_oof_metrics(
    rows: Sequence[Mapping[str, Any]],
    class_names: Sequence[str],
    *,
    n_boot: int = 10000,
    seed: int = 1337,
) -> dict[str, Any]:
    """Pooled metrics of one repeat's OOF rows with percentile bootstrap CIs.

    Each headline metric is the ``BootstrapResult.to_dict()`` of
    :func:`wsi_ai.evaluation.uncertainty.patient_cluster_bootstrap` (cluster = ``patient_key``,
    class-stratified, percentile; ``undefined_resamples`` counts resamples where the metric was
    undefined). Beside the metrics: ``n``, the confusion matrix, per-class P/R/F1/AP with
    prevalence, and a ``note`` when every patient has one slide.
    """
    if not rows:
        raise ValueError("pooled_oof_metrics needs at least one row.")
    y, p = _arrays(rows, class_names)
    keys = [str(r["patient_key"]) for r in rows]

    def make_fn(name: str) -> Callable[[np.ndarray, np.ndarray], tuple[float | None, str | None]]:
        fn = _METRIC_FNS[name]
        return lambda yt, ys: fn(yt, ys, class_names)

    out: dict[str, Any] = {}
    for name in HEADLINE_METRICS:
        result = patient_cluster_bootstrap(
            make_fn(name), y, p, keys, n_boot=n_boot, seed=seed, stratify_by_label=True
        )
        out[name] = result.to_dict()

    full = classification_metrics(y, p, list(class_names))
    out["n"] = int(y.shape[0])
    out["confusion_matrix"] = full["confusion_matrix"]
    out["confusion_matrix_axes"] = full["confusion_matrix_axes"]
    out["per_class"] = full["per_class"]
    if len(set(keys)) == len(keys):
        out["note"] = "patient-level equals slide-level (one slide per patient)"
    return out


# --------------------------------------------------------------------------------------
# Pooled and cross-fitted temperature (D-21)
# --------------------------------------------------------------------------------------


def _calibration_block(summary: Mapping[str, Any]) -> dict[str, Any]:
    return {key: summary[key] for key in ("brier", "ece_em5", "ece_ew10", "nll")}


def _reliability_block(summary: Mapping[str, Any]) -> dict[str, Any]:
    return {"em5": summary["reliability_em5"], "ew10": summary["reliability_ew10"]}


def fit_and_crossfit_temperature(
    rows: Sequence[Mapping[str, Any]],
    *,
    log_t_bounds: tuple[float, float] = (-3.0, 3.0),
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Fit one temperature on all pooled OOF logits and cross-fit the "after" metrics (D-21).

    Returns ``(temperature.json dict, oof_reliability.json dict)``. The pooled T minimises NLL over
    every row of every repeat (``calibration.fit_temperature`` over log T in ``log_t_bounds``);
    ``per_repeat_t`` is the T of each repeat alone. ``after_crossfit`` scales fold k of repeat r
    with a T fitted on the other folds of repeat r only, so no row is scaled by a T that saw it;
    ``after_insample`` applies the pooled T to all rows and is labelled "in-sample for T".
    A temperature is only ever fitted on OOF logits, never on held-out test logits.
    """
    if not rows:
        raise ValueError("fit_and_crossfit_temperature needs at least one row.")
    logits = np.asarray([[float(v) for v in r["logits"]] for r in rows], dtype=np.float64)
    y = np.asarray([int(r["true_index"]) for r in rows], dtype=np.int64)
    repeats = np.asarray([int(r["repeat"]) for r in rows], dtype=np.int64)
    folds = np.asarray([int(r["fold"]) for r in rows], dtype=np.int64)
    bounds = (float(log_t_bounds[0]), float(log_t_bounds[1]))

    pooled = fit_temperature(logits, y, log_t_bounds=bounds)
    if pooled.temperature is None:
        raise ValueError(f"pooled temperature is undefined: {pooled.reason}")

    repeat_ids = sorted(set(repeats.tolist()))
    per_repeat_t: dict[str, float | None] = {}
    for repeat in repeat_ids:
        mask = repeats == repeat
        per_repeat_t[f"rep_{repeat}"] = fit_temperature(logits[mask], y[mask], log_t_bounds=bounds).temperature

    crossfit_probs = np.zeros_like(logits)
    n_fits = 0
    n_fits_at_bound = 0
    for repeat in repeat_ids:
        in_repeat = repeats == repeat
        for fold in sorted(set(folds[in_repeat].tolist())):
            held_out = in_repeat & (folds == fold)
            fit_rows = in_repeat & (folds != fold)
            if not fit_rows.any():
                raise ValueError(f"repeat {repeat}: no other folds to fit a temperature for fold {fold}.")
            fit = fit_temperature(logits[fit_rows], y[fit_rows], log_t_bounds=bounds)
            if fit.temperature is None:
                raise ValueError(f"repeat {repeat}: temperature undefined for fold {fold}: {fit.reason}")
            n_fits += 1
            n_fits_at_bound += int(fit.at_bound)
            crossfit_probs[held_out] = apply_temperature(logits[held_out], fit.temperature)

    before = calibration_summary(y, apply_temperature(logits, 1.0))
    crossfit = calibration_summary(y, crossfit_probs)
    insample = calibration_summary(y, apply_temperature(logits, pooled.temperature))

    temperature = {
        "method": "temperature",
        "temperature": pooled.temperature,
        "log_t": pooled.log_t,
        "n_predictions": int(y.shape[0]),
        "fitted_on": "pooled_oof_logits",
        "repeats": len(repeat_ids),
        "per_repeat_t": per_repeat_t,
        "bounds": [bounds[0], bounds[1]],
        "at_bound": bool(pooled.at_bound),
        "before": _calibration_block(before),
        "after_crossfit": {**_calibration_block(crossfit), "n_fits": n_fits, "n_fits_at_bound": n_fits_at_bound},
        "after_insample": {**_calibration_block(insample), "label": INSAMPLE_LABEL},
        "transfer_note": TEMPERATURE_TRANSFER_NOTE,
    }
    reliability = {
        "before": _reliability_block(before),
        "after_crossfit": _reliability_block(crossfit),
    }
    return temperature, reliability


# --------------------------------------------------------------------------------------
# Run-directory leak scan (D-03(e), C-07)
# --------------------------------------------------------------------------------------


def _documents(suffix: str, text: str) -> list[tuple[str, Any]]:
    """``(pointer prefix, parsed object)`` pairs; unparsable content stays one string."""
    if suffix == ".json":
        try:
            return [("", json.loads(text))]
        except (ValueError, RecursionError):
            return [("", text)]
    if suffix == ".jsonl":
        documents: list[tuple[str, Any]] = []
        for number, line in enumerate(text.splitlines()):
            if not line.strip():
                continue
            try:
                documents.append((f"/{number}", json.loads(line)))
            except (ValueError, RecursionError):
                documents.append((f"/{number}", line))
        return documents
    if suffix in (".yaml", ".yml"):
        import yaml

        try:
            return [("", yaml.safe_load(text))]
        except (yaml.YAMLError, ValueError, RecursionError):
            return [("", text)]
    return [("", text)]


def _identifier_findings(suffix: str, text: str) -> list[tuple[str, str]]:
    """``(pointer, kind)`` for every TCGA barcode / GDC UUID in one file (registry-profile scanner)."""
    found: list[tuple[str, str]] = []
    for prefix, document in _documents(suffix, text):
        try:
            findings = scan_public_payload(document)
        except TypeError:  # a YAML type the walker refuses (fail-closed): scan the raw text instead
            findings = scan_public_payload(text)
            prefix = ""
        found.extend((prefix + f.pointer, f.kind) for f in findings if f.kind in SCAN_IDENTIFIER_KINDS)
    return found


def scan_run_dir(
    run_dir: str | os.PathLike[str],
    *,
    test_slide_ids: Iterable[str] = (),
    test_patient_keys: Iterable[str] = (),
    check_test_ids: bool = True,
) -> dict[str, Any]:
    """The D-03(e) scan of a training run directory (C-07): prove "no test id, no TCGA identity".

    Every regular file under ``run_dir`` with a suffix in ``.json .jsonl .yaml .yml .md .txt`` is read
    (checkpoints included; symlinks are never followed, binary ``.pt``/``.h5`` files are skipped):

    (i)  when ``check_test_ids``: no test ``slide_id`` and no test ``patient_key`` may occur as a
         substring of the file text (label-free prepare and freeze-split runs pass
         ``check_test_ids=False`` because they legitimately list test slides);
    (ii) no ``TCGA_BARCODE`` or ``GDC_UUID`` finding of :func:`wsi_ai.privacy.scan_public_payload`
         (registry profile) in the parsed JSON / each JSONL line / YAML, or in the raw text of
         ``.md`` / ``.txt`` files and of files that do not parse.

    ``PATH_LIKE`` is deliberately not part of this scan (C-07): the registry profile flags legitimate
    content such as ``model_weights.pt`` in every ``checkpoint.json``, a ``*.csv`` basename in
    ``training.dataset.source`` and repo-relative ``data/raw/...`` argv entries in manifests. File
    names are therefore not violations; the writers of run-level JSON/MD enforce the full registry
    profile on their own payloads before writing.

    Returns ``{"files_scanned", "test_id_hits": [relative path, ...], "identifier_hits":
    [{"file", "pointer", "kind"}, ...], "clean"}``. Paths are relative to ``run_dir`` and findings
    never contain the matched text (T-07-22). A missing ``run_dir`` raises ``ValueError`` because an
    empty scan would report a false "clean".
    """
    root = Path(run_dir)
    if not root.is_dir():
        raise ValueError("run_dir does not exist or is not a directory.")
    needles = tuple(sorted({str(i) for i in (*test_slide_ids, *test_patient_keys) if str(i)}))

    files_scanned = 0
    test_id_hits: list[str] = []
    identifier_hits: list[dict[str, str]] = []
    for current, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames.sort()
        for name in sorted(filenames):
            path = Path(current) / name
            suffix = path.suffix.lower()
            if suffix not in SCAN_SUFFIXES or path.is_symlink() or not path.is_file():
                continue
            relative = path.relative_to(root).as_posix()
            text = path.read_text(encoding="utf-8", errors="replace")
            files_scanned += 1
            if check_test_ids and any(needle in text for needle in needles):
                test_id_hits.append(relative)
            for pointer, kind in _identifier_findings(suffix, text):
                identifier_hits.append({"file": relative, "pointer": pointer, "kind": kind})
    test_id_hits.sort()
    identifier_hits.sort(key=lambda h: (h["file"], h["pointer"], h["kind"]))
    return {
        "files_scanned": files_scanned,
        "test_id_hits": test_id_hits,
        "identifier_hits": identifier_hits,
        "clean": not test_id_hits and not identifier_hits,
    }


# --------------------------------------------------------------------------------------
# REPORT.md (D-01, D-20..D-26): rendered from the JSON files only, never from raw rows
# --------------------------------------------------------------------------------------

_METRIC_TITLES = {
    "roc_auc": "ROC-AUC",
    "balanced_accuracy": "Balanced accuracy",
    "accuracy": "Accuracy",
    "macro_f1": "Macro-F1",
    "brier": "Brier",
    "nll": "NLL",
    "ece_em5": "ECE (5 equal-mass bins)",
    "ece_ew10": "ECE (10 equal-width bins)",
}


def _num(value: Any) -> str:
    """Three decimals; an undefined value is the word ``undefined`` (never a placeholder number)."""
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return "undefined"
    return f"{float(value):.3f}"


def _interval(ci: Any) -> str:
    if not ci:
        return "undefined"
    return f"[{_num(ci[0])}, {_num(ci[1])}]"


def _reason(value: Any, reason: Any) -> str:
    """A number, or ``undefined`` with its reason in parentheses."""
    text = _num(value)
    if text == "undefined" and reason:
        return f"undefined ({reason})"
    return text


def _table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(row) + " |" for row in rows]
    return out + [""]


#: Tables of the "Shortcut review required" section (D-22) and the order of the strata of D-26.
SHORTCUT_FACTORS = (("scanner_id", "Scanner"), ("mag_class", "Magnification"))
STRATA_ORDER = ("mag_class", "compression", "scanner_id", "site_id", "scan_year")
SHORTCUT_THRESHOLD = 0.95
EXPECTED_AUC_RANGE = "0.85–0.93"


def _headline_lines(summary: Mapping[str, Any], analysis: Mapping[str, Any]) -> list[str]:
    first = summary["metrics"]["roc_auc"]
    n_units, n_repeats = len(first["unit_values"]), len(first["repeat_means"])
    lines = [
        "## Headline metrics",
        "",
        f"Mean over {n_units} CV units ({n_repeats} repeats). Interval: corrected repeated-CV t interval "
        f"(method {first['ci_method']}, test/train ratio {first['ratio']:.3f}, correction factor "
        f"{_num(first['correction_factor'])}); resampling unit: the CV unit (repeat, fold). Intervals are not clipped to [0, 1].",
        "Brier is the mean of (p - y)^2 in [0, 1] (the two-class score is halved); a lower value means "
        "probabilities closer to the outcomes. Brier is the headline calibration number and ECE is secondary.",
        "",
    ]
    rows = []
    for name in HEADLINE_METRICS:
        block = summary["metrics"][name]
        rows.append([
            _METRIC_TITLES[name], _num(block["mean"]), _num(block["sd"]), _interval(block["ci95"]),
            ", ".join(_num(v) for v in block["repeat_means"]),
        ])
    lines += _table(["Metric", "Mean", "SD", "Corrected 95 % CI", "Repeat means"], rows)
    excluded = [
        f"{_METRIC_TITLES[n]}: {summary['metrics'][n]['n_excluded']} unit(s) excluded "
        f"({'; '.join(summary['metrics'][n]['excluded_reasons']) or 'undefined'})"
        for n in HEADLINE_METRICS if summary["metrics"][n]["n_excluded"]
    ]
    if excluded:
        lines += ["Units with an undefined metric are excluded from its mean, SD and interval: " + "; ".join(excluded) + ".", ""]
    sd_rep = first["sd_repeat_means"]
    lines += [f"SD of the repeat means (ROC-AUC): {_num(sd_rep)}.", ""]
    return lines


def _pooled_lines(summary: Mapping[str, Any], analysis: Mapping[str, Any]) -> list[str]:
    pooled = summary["pooled_oof"]
    repeats = sorted(pooled)
    n_boot = analysis.get("n_boot")
    size = f"B = {n_boot}" if n_boot is not None else "B not recorded"
    seed = analysis.get("bootstrap_seed")
    lines = [
        "## Pooled out-of-fold predictions (secondary)",
        "",
        f"Each repeat pools every development slide once. Interval: percentile bootstrap, resampling unit: "
        f"patient (cluster), class-stratified, {size}" + (f", seed {seed}." if seed is not None else "."),
        "",
    ]
    if n_boot is not None and int(n_boot) != 10000:
        lines += [f"The bootstrap size differs from the pre-registered B = 10000 ({n_boot}); this is a diagnostic run.", ""]
    rows = []
    for name in HEADLINE_METRICS:
        cells = []
        for rep in repeats:
            block = pooled[rep][name]
            cells.append(f"{_num(block['value'])} {_interval(block['ci95'])}")
        rows.append([_METRIC_TITLES[name], *cells])
    lines += _table(["Metric", *repeats], rows)
    undefined = {
        rep: {n: pooled[rep][n]["undefined_resamples"] for n in HEADLINE_METRICS if pooled[rep][n]["undefined_resamples"]}
        for rep in repeats
    }
    if any(undefined.values()):
        lines += ["Undefined bootstrap resamples: " + "; ".join(
            f"{rep} " + ", ".join(f"{_METRIC_TITLES[n]} {k}" for n, k in counts.items())
            for rep, counts in undefined.items() if counts
        ) + ".", ""]
    else:
        lines += ["Undefined bootstrap resamples: 0 for every metric and repeat.", ""]
    if any("note" in pooled[rep] for rep in repeats):
        lines += ["Patient-level equals slide-level here (one slide per patient).", ""]
    return lines


def _calibration_lines(temperature: Mapping[str, Any] | None) -> list[str]:
    lines = ["## Calibration (temperature scaling)", ""]
    if temperature is None:
        return lines + ["Calibration was not computed for this report.", ""]
    after, insample, before = temperature["after_crossfit"], temperature["after_insample"], temperature["before"]
    lines += [
        f"One temperature T = {_num(temperature['temperature'])} (log T = {_num(temperature['log_t'])}, "
        f"at_bound: {'yes' if temperature['at_bound'] else 'no'}) is fitted on the pooled out-of-fold logits "
        f"({temperature['n_predictions']} predictions over {temperature['repeats']} repeats). "
        f"T per repeat: " + ", ".join(f"{k} {_num(v)}" for k, v in sorted(temperature["per_repeat_t"].items())) + ".",
        "",
    ]
    rows = []
    for key, title in (("brier", "Brier (headline)"), ("ece_em5", "ECE (5 equal-mass bins)"),
                       ("ece_ew10", "ECE (10 equal-width bins)"), ("nll", "NLL")):
        rows.append([title, _num(before[key]), _num(after[key]), _num(insample[key])])
    lines += _table(["Metric", "Before (T = 1)", "After, cross-fitted", f"After, {insample['label']}"], rows)
    lines += [
        f"The cross-fitted values scale fold k of a repeat with a T fitted on the other folds of that repeat "
        f"({after['n_fits']} fits, {after['n_fits_at_bound']} at the bound), so no prediction is scaled by a T "
        "that saw it. The in-sample values are labelled in-sample for T.",
        f"Transfer note: {temperature['transfer_note']}.",
        "",
    ]
    return lines


def _probe_line(name: str, probe: Mapping[str, Any]) -> str:
    if probe.get("balanced_accuracy") is None:
        return f"{name}: undefined ({probe.get('reason') or probe.get('balanced_accuracy_reason') or 'no reason recorded'})."
    p = probe.get("p_value")
    p_text = _num(p) if p is not None else f"undefined ({probe.get('p_reason')})"
    return (
        f"{name}: {probe['n_levels']} levels over {probe['n_slides']} slides, balanced accuracy "
        f"{_num(probe['balanced_accuracy'])} against chance {_num(probe['chance'])} (top-1 accuracy "
        f"{_num(probe['top1_accuracy'])}, majority baseline {_num(probe['majority_baseline'])}); permutation p = "
        f"{p_text} with {probe['n_permutations']} permutations; method {probe['method']}, PCA dimension "
        f"{probe['pca_dim']}."
    )


def _strata_lines(strata: Mapping[str, Any], factors: Sequence[str]) -> list[str]:
    lines: list[str] = []
    for factor in factors:
        block = strata.get(factor)
        if not block or "rep_0" not in block:
            continue
        levels = block["rep_0"]
        rows = []
        for level in sorted(levels):
            cell = levels[level]
            rows.append([
                level, str(cell["n"]), _num(cell["accuracy"]), _interval(cell["accuracy_ci95"]),
                _reason(cell["roc_auc"], cell.get("roc_auc_reason")),
            ])
        title = f"{factor}" + (" (single level)" if block.get("single_level") else "")
        lines += [f"Stratum {title}, repeat 0:", ""]
        lines += _table(["Level", "n", "Accuracy", "Wilson 95 % CI", "ROC-AUC"], rows)
    return lines


def _bias_lines(bias: Mapping[str, Any] | None) -> list[str]:
    lines = ["## Bias checks", ""]
    if bias is None:
        return lines + ["Bias checks were not computed for this report.", ""]
    site, scanner = bias.get("site_probe"), bias.get("scanner_probe")
    if site is None or scanner is None:  # analyze_cv --skip-probes: absence is stated, never read as a clean probe
        lines += ["The site and scanner probes were not run for this variant.", ""]
    else:
        lines += [_probe_line("Site probe", site), "", f"Interpretation: {site['interpretation']}", ""]
        lines += [_probe_line("Scanner probe", scanner), ""]
    baselines = bias["confounder_baselines"]
    repeats = sorted({rep for f in baselines["factors"].values() for rep in f["pooled"]})
    rows = []
    for factor, entry in baselines["factors"].items():
        rows.append([factor, *[_reason(entry["pooled"][r]["auc"], entry["pooled"][r].get("auc_reason")) if r in entry["pooled"] else "-" for r in repeats]])
    lines += ["Confounder-only baselines: pooled out-of-fold ROC-AUC of the class from one acquisition factor alone.", ""]
    lines += _table(["Factor", *repeats], rows)
    site_ok = baselines.get("per_fold_site_auc_ok")
    lines += [
        "Per-fold site-only ROC-AUC is exactly 0.5 or undefined in every fold: " + ("yes" if site_ok else "not checked") + ".",
    ]
    flags = list(bias.get("flags") or baselines.get("flags") or [])
    if flags:
        lines += ["", "Flags (a pooled AUC above 0.60 is reported, never a pass/fail verdict on the model):", ""]
        lines += [f"- {flag}" for flag in flags]
    else:
        lines += ["", f"Flags: no factor has a pooled AUC above {baselines['flag_threshold']:.2f}."]
    lines += ["", "Strata of the out-of-fold predictions (repeat 0 here; every repeat is in the bias JSON):", ""]
    lines += _strata_lines(bias["strata"], STRATA_ORDER)
    return lines


def _shortcut_lines(summary: Mapping[str, Any], bias: Mapping[str, Any] | None, class_names: Sequence[str]) -> list[str]:
    mean = summary["metrics"]["roc_auc"]["mean"]
    lines = [
        "## Shortcut review required",
        "",
        f"The mean CV ROC-AUC ({_num(mean)}) is above {SHORTCUT_THRESHOLD:.2f}. Before this result is relied on, "
        "check that the model does not read the scanner, the magnification or the site instead of the tissue.",
        "",
    ]
    if bias is None:
        return lines + ["The bias checks were not computed, so the review tables are unavailable.", ""]
    strata = bias["strata"]
    for factor, title in SHORTCUT_FACTORS:
        block = strata.get(factor) or {}
        counts, levels = block.get("class_counts") or {}, (block.get("rep_0") or {})
        if not counts:
            lines += [f"{title} x class: not available.", ""]
            continue
        rows = []
        for level in sorted(counts):
            cell = levels.get(level) or {}
            rows.append([
                level, *[str(counts[level].get(c, 0)) for c in class_names], str(cell.get("n", "-")),
                _num(cell.get("accuracy")), _reason(cell.get("roc_auc"), cell.get("roc_auc_reason")),
            ])
        lines += [f"{title} x class (development slides; accuracy and ROC-AUC from repeat 0):", ""]
        lines += _table([title, *class_names, "n scored", "Accuracy", "ROC-AUC"], rows)
    site, scanner = bias.get("site_probe"), bias.get("scanner_probe")
    probes = (
        "Probes: not run for this variant."
        if site is None or scanner is None
        else "Probes: " + _probe_line("site", site) + " " + _probe_line("scanner", scanner)
    )
    lines += [
        probes,
        "",
        "Strata: see the bias section above for every stratum with Wilson intervals.",
        "",
    ]
    return lines


def _limitation_lines(summary: Mapping[str, Any], temperature: Mapping[str, Any] | None) -> list[str]:
    best = summary.get("best_epoch_distribution")
    stopped = summary.get("stopped_early_count")
    epochs = (
        f" Best epoch over the units: minimum {best['min']:g}, median {best['median']:g}, maximum {best['max']:g}"
        + (f"; {stopped} unit(s) stopped early." if stopped is not None else ".")
        if best else ""
    )
    return [
        "## Limitations",
        "",
        "- TCGA-NSCLC is a research cohort, not a screening population.",
        "- Only FFPE diagnostic slides are used.",
        "- The encoder is an ImageNet ResNet-50, an engineering baseline and not a pathology foundation model.",
        "- There is no external test set.",
        "- Site and scanner effects may remain in the features (see the bias checks above).",
        "- Attention weights are not an explanation of the prediction.",
        "- The learning rate was chosen on V0 repeat 0, so that repeat's score is slightly optimistic.",
        "- The temperature comes from the CV fold models and is applied to the refit model as an approximation.",
        "- The model outputs LUAD or LUSC for any slide, including slides that are neither.",
        "- The inner early-stopping split is patient-grouped within the outer-train sites, so early stopping sees "
        "validation patients from training sites; this affects only the stopping epoch, not the outer-fold estimate."
        + epochs,
        "",
    ]


def render_report_md(
    summary: Mapping[str, Any],
    temperature: Mapping[str, Any] | None,
    bias: Mapping[str, Any] | None,
    manifest: Mapping[str, Any],
    *,
    honesty_level: str,
    lr_selection: Mapping[str, Any] | None = None,
) -> str:
    """REPORT.md of one CV run, from ``cv/summary.json``, ``calibration/temperature.json`` and the bias JSON.

    ``honesty_level`` ``TRAINED-ON-REAL`` states the model-selection label; every other level is a synthetic
    fixture and the text starts with :data:`SYNTHETIC_BANNER` and never uses the model-selection wording (D-01).
    ``bias`` is ``{site_probe, scanner_probe, confounder_baselines, strata, flags}`` (or ``None``);
    ``manifest["analysis"]`` (optional) carries the bootstrap size the analysis used. The text carries
    aggregates only (no path, barcode, GDC id, internal id or patient key) and never compares models: there
    is no comparison before Phase 9.
    """
    synthetic = honesty_level != "TRAINED-ON-REAL"
    analysis = manifest.get("analysis") or {}
    class_names = list(summary["class_counts"])
    lines: list[str] = []
    if synthetic:
        lines += [SYNTHETIC_BANNER, ""]
    lines += ["# Baseline MIL cross-validation report", "", f"Honesty level: {honesty_level}.", ""]
    if not synthetic:
        lines += [f"Every metric below is a {summary['label']}.", ""]

    counts = ", ".join(f"{name} {n}" for name, n in summary["class_counts"].items())
    lines += [
        f"Data: {summary['n_patients']} patients, {summary['n_slides']} slides "
        f"({counts} patients per class), {summary['n_institutions']} institutions.",
        f"Held-out test accessed {summary['test_access_count']} times.",
        "",
    ]
    lines += _headline_lines(summary, analysis)
    lines += _pooled_lines(summary, analysis)
    lines += _calibration_lines(temperature)
    lines += _bias_lines(bias)
    lines += [
        "## Context",
        "",
        f"The expected ROC-AUC range of this kind of baseline is {EXPECTED_AUC_RANGE} (E: estimate from the "
        "literature, DATASET §7.3). It is context only, not a target, and this report compares nothing.",
        "",
    ]
    if lr_selection is not None:
        chosen = lr_selection.get("chosen_lr")
        lines += [
            "## Learning rate",
            "",
            "lr chosen on V0 repeat 0; its CV score is slightly optimistic."
            + (f" Chosen learning rate: {chosen:g}." if isinstance(chosen, (int, float)) and not isinstance(chosen, bool) else ""),
            "",
        ]
    mean_auc = summary["metrics"]["roc_auc"]["mean"]
    if mean_auc is not None and mean_auc > SHORTCUT_THRESHOLD:
        lines += _shortcut_lines(summary, bias, class_names)
    lines += _limitation_lines(summary, temperature)
    return "\n".join(lines)
