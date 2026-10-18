"""Bias checks for the baseline MIL study (BAS-03, DATASET 3.4, D-23..D-26).

Torch-free. NumPy at import time; SciPy only inside the functions that need it, so importing this
module pulls in neither torch nor scipy. Nothing here implements a statistic: p-values come from
``wsi_ai.evaluation.stats.monte_carlo_p_value``, intervals from ``uncertainty.wilson_interval`` and
AUC / balanced accuracy from ``metrics`` (R-36). This module only arranges the data and the probe
model and returns the JSON shapes written by ``experiments/analyze_cv.py`` to ``bias/*.json``:

* :func:`load_acquisition_metadata` (D-23): site from the label CSV, the rest from ``slides_qc.csv``;
* :func:`mean_pooled_features` (D-24, C-14): one mean-pooled vector per slide from the pinned cache;
* :func:`site_probe` / :func:`scanner_probe` (D-24, D-25): can the acquisition factor be read back
  from the features? Leave-one-patient-out, z-score, PCA, multinomial L2 logistic regression;
* :func:`confounder_baselines` (D-25): how well does the factor alone predict the class?
* :func:`stratified_metrics` (D-26): out-of-fold accuracy and ROC-AUC per level of each factor.

Honesty rules: acquisition values come from the QC table only and are never inferred from file
names, barcodes or paths (D-23). A missing value stays missing with a reason; the level name used in
the probes and strata is ``missing`` (its own level, never merged into ``other``). A flag is reported,
never turned into a pass/fail verdict on the model (D-25). Warnings and outputs carry counts,
``slide_id`` and level names only, never a patient identifier.
"""

from __future__ import annotations

import csv
import time
import warnings
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from wsi_ai.evaluation.metrics import balanced_accuracy, binary_auroc
from wsi_ai.evaluation.stats import monte_carlo_p_value
from wsi_ai.evaluation.uncertainty import wilson_interval

#: D-24 interpretation sentence, verbatim. Used when the probe shows the factor is identifiable.
SITE_PROBE_INTERPRETATION = (
    "site is identifiable from features; within-site class balance plus site-preserved folds mean "
    "this does not by itself inflate the LUAD/LUSC CV estimate"
)
#: Used instead when the permutation test does not show identifiability (never claim what is not shown).
SITE_PROBE_NOT_IDENTIFIABLE = (
    "site is not shown to be identifiable from features at the 0.05 level in this probe; this does not "
    "prove that no site signal exists"
)

#: Acquisition fields that come from ``slides_qc.csv`` (D-43 columns), in output order.
QC_FIELDS = ("mpp_x", "mag_class", "scanner_id", "compression", "scan_year")
#: Fields cross-checked against the label CSV ``extra`` (D-23).
CROSS_CHECKED_FIELDS = ("mag_class", "compression")

MISSING_LEVEL = "missing"
OTHER_LEVEL = "other"
DEFAULT_STRATA = ("mag_class", "compression", "scanner_id", "site_id", "scan_year")
DEFAULT_CONFOUNDERS = ("scanner_id", "mag_class", "compression", "scan_year", "site_id")

_PCA_FALLBACKS = (24, 16)
_PCA_MIN_CONDITION = 1e-8
_KFOLD = 5


# --------------------------------------------------------------------------- #
# D-23: acquisition metadata
# --------------------------------------------------------------------------- #
def _typed(field: str, text: str) -> Any:
    if field == "mpp_x":
        return float(text)
    if field == "scan_year":
        return int(float(text))
    return text


def load_acquisition_metadata(dataset: Any, qc_csv: Path | None = None) -> dict[str, dict[str, Any]]:
    """``{slide_id: {site_id, mpp_x, mag_class, scanner_id, compression, scan_year, missing}}`` (D-23).

    ``site_id`` is the first-class ``LabeledSample.site_id``. The other fields are read from
    ``slides_qc.csv`` joined on ``slide_id`` (the patient column is never read). A value that is not
    available is ``None`` and ``missing[field]`` carries the reason. ``mag_class`` and ``compression``
    are cross-checked with the label CSV ``extra``; a disagreement emits one ``UserWarning`` that
    carries counts only. Nothing is inferred from file names.
    """
    qc_rows: dict[str, dict[str, str]] | None = None
    qc_columns: set[str] = set()
    if qc_csv is not None:
        with open(qc_csv, newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            qc_columns = set(reader.fieldnames or [])
            qc_rows = {}
            for row in reader:
                sid = (row.get("slide_id") or "").strip()
                if sid:
                    qc_rows[sid] = {f: (row.get(f) or "").strip() for f in QC_FIELDS if f in qc_columns}

    result: dict[str, dict[str, Any]] = {}
    mismatches = {f: 0 for f in CROSS_CHECKED_FIELDS}
    for sample in dataset.samples:
        entry: dict[str, Any] = {"site_id": sample.site_id}
        missing: dict[str, str] = {}
        if sample.site_id is None:
            missing["site_id"] = "absent in label CSV"
        qc_row = None if qc_rows is None else qc_rows.get(sample.slide_id)
        for field in QC_FIELDS:
            value: Any = None
            if qc_rows is None:
                missing[field] = "no slides_qc.csv given"
            elif field not in qc_columns:
                missing[field] = "absent in slides_qc.csv"
            elif qc_row is None:
                missing[field] = "slide absent from slides_qc.csv"
            elif qc_row[field] == "":
                missing[field] = "empty in slides_qc.csv"
            else:
                try:
                    value = _typed(field, qc_row[field])
                except ValueError:
                    missing[field] = "unparseable in slides_qc.csv"
            entry[field] = value
        for field in CROSS_CHECKED_FIELDS:
            label_value = (sample.extra or {}).get(field)
            qc_value = entry[field]
            if (
                label_value not in (None, "")
                and qc_value is not None
                and str(label_value).strip().lower() != str(qc_value).strip().lower()
            ):
                mismatches[field] += 1
        entry["missing"] = missing
        result[sample.slide_id] = entry

    total = sum(mismatches.values())
    if total:
        detail = ", ".join(f"{f}: {n}" for f, n in mismatches.items() if n)
        warnings.warn(
            f"{total} slide field value(s) differ between slides_qc.csv and the label CSV ({detail}); "
            "slides_qc.csv is used.",
            UserWarning,
            stacklevel=2,
        )
    return result


# --------------------------------------------------------------------------- #
# D-24 features: mean-pooled pinned cache
# --------------------------------------------------------------------------- #
def mean_pooled_features(
    processed_dir: Path, feature_ids: Mapping[str, str | Sequence[str]]
) -> tuple[list[str], np.ndarray]:
    """Mean-pool each slide's pinned cache(s): ``(sorted slide_ids, float64 [n_slides, d])``.

    ``feature_ids`` maps ``slide_id`` to the pinned ``feature_id`` (one cache) or to an ordered sequence of
    ``feature_id`` (Phase 9, one cache per encoder): each part is mean-pooled on its own and the parts are
    concatenated in the given order. Only the named caches are read (C-14), one slide at a time, through
    ``feature_store.open_feature_cache`` and ``load_embeddings``; a single id gives the single-cache result.
    """
    from wsi_ai.features.feature_store import features_root, open_feature_cache

    slide_ids = sorted(feature_ids)
    rows: list[np.ndarray] = []
    for sid in slide_ids:
        spec = feature_ids[sid]
        parts_ids = [spec] if isinstance(spec, str) else list(spec)
        if not parts_ids:
            raise ValueError("a slide needs at least one feature id to pool")
        parts = []
        for fid in parts_ids:
            entry = open_feature_cache(features_root(Path(processed_dir), sid) / fid)
            parts.append(entry.load_embeddings().astype(np.float64).mean(axis=0))
        rows.append(parts[0] if len(parts) == 1 else np.concatenate(parts))
    if not rows:
        return [], np.zeros((0, 0), dtype=np.float64)
    return slide_ids, np.vstack(rows)


# --------------------------------------------------------------------------- #
# D-24 probe core
# --------------------------------------------------------------------------- #
def _prepare_fold(
    features: np.ndarray, train: np.ndarray, test: np.ndarray, n_components: int
) -> dict[str, Any]:
    """Labels-independent part of one fold: training z-score then PCA (so permutations reuse it)."""
    x_train = features[train]
    mean = x_train.mean(axis=0)
    std = x_train.std(axis=0)
    std = np.where(std == 0.0, 1.0, std)
    z_train = (x_train - mean) / std
    z_test = (features[test] - mean) / std
    _, singular, vt = np.linalg.svd(z_train, full_matrices=False)
    max_k = max(1, min(z_train.shape[1], z_train.shape[0] - 1, singular.shape[0]))
    candidates: list[int] = []
    for c in (n_components, *_PCA_FALLBACKS):
        if c <= n_components and c not in candidates:
            candidates.append(c)
    reason = None
    k = 1
    accepted = False
    for c in candidates:
        k = max(1, min(c, max_k))
        ratio = singular[k - 1] / singular[0] if singular[0] > 0 else 0.0
        if ratio >= _PCA_MIN_CONDITION:
            accepted = True
            break
    if not accepted:
        reason = "training covariance ill-conditioned even at the smallest dimension"
    elif k < n_components:
        if k == min(n_components, max_k):
            reason = "limited by feature dimension or training size"
        else:
            reason = "training covariance ill-conditioned at the requested dimension"
    basis = vt[:k].T
    return {
        "train": train,
        "test": test,
        "x_train": z_train @ basis,
        "x_test": z_test @ basis,
        "pca_dim": k,
        "pca_reason": reason,
    }


def _fit_logistic(x: np.ndarray, y: np.ndarray, n_classes: int, lam: float) -> tuple[np.ndarray, np.ndarray]:
    """Multinomial logistic regression: mean cross-entropy + lam * ||W||^2 (bias unpenalised), L-BFGS-B."""
    from scipy.optimize import minimize
    from scipy.special import logsumexp

    n, k = x.shape
    onehot = np.zeros((n, n_classes))
    onehot[np.arange(n), y] = 1.0

    def objective(theta: np.ndarray) -> tuple[float, np.ndarray]:
        w = theta[: k * n_classes].reshape(k, n_classes)
        b = theta[k * n_classes :]
        logits = x @ w + b
        lse = logsumexp(logits, axis=1)
        loss = float(np.mean(lse - logits[np.arange(n), y]) + lam * np.sum(w * w))
        probs = np.exp(logits - lse[:, None])
        g = (probs - onehot) / n
        grad_w = x.T @ g + 2.0 * lam * w
        return loss, np.concatenate([grad_w.ravel(), g.sum(axis=0)])

    res = minimize(objective, np.zeros(k * n_classes + n_classes), jac=True, method="L-BFGS-B",
                   options={"maxiter": 500})
    theta = res.x
    return theta[: k * n_classes].reshape(k, n_classes), theta[k * n_classes :]


def _predict_folds(prepared: Sequence[dict[str, Any]], y: np.ndarray) -> np.ndarray:
    """Held-out prediction for every slide; -1 marks a slide that no fold predicted (never happens)."""
    pred = np.full(y.shape[0], -1, dtype=np.int64)
    for fold in prepared:
        y_train = y[fold["train"]]
        classes = np.unique(y_train)  # sorted: ties resolve to the lower sorted label
        if classes.shape[0] == 1:
            pred[fold["test"]] = classes[0]
            continue
        remap = {int(c): i for i, c in enumerate(classes)}
        y_local = np.array([remap[int(v)] for v in y_train], dtype=np.int64)
        w, b = _fit_logistic(fold["x_train"], y_local, classes.shape[0], 1.0 / y_train.shape[0])
        scores = fold["x_test"] @ w + b
        pred[fold["test"]] = classes[np.argmax(scores, axis=1)]
    return pred


def _majority_accuracy(prepared: Sequence[dict[str, Any]], y: np.ndarray, n_levels: int) -> float:
    correct = 0
    total = 0
    for fold in prepared:
        counts = np.bincount(y[fold["train"]], minlength=n_levels)
        majority = int(np.argmax(counts))
        correct += int((y[fold["test"]] == majority).sum())
        total += int(fold["test"].shape[0])
    return correct / total if total else float("nan")


def _group_stratified_folds(
    group_labels: np.ndarray, n_groups: int, k: int, seed: int
) -> np.ndarray:
    """Fold index per group: groups dealt round-robin within each label, shuffled by ``seed``."""
    rng = np.random.default_rng(seed)
    fold_of = np.zeros(n_groups, dtype=np.int64)
    offset = 0
    for level in np.unique(group_labels):
        members = np.flatnonzero(group_labels == level)
        members = members[rng.permutation(members.shape[0])]
        for i, g in enumerate(members):
            fold_of[g] = (offset + i) % k
        offset += members.shape[0]
    return fold_of


def _folds(
    method: str, group_index: np.ndarray, group_labels: np.ndarray, n_groups: int, seed: int
) -> list[tuple[np.ndarray, np.ndarray]]:
    n = group_index.shape[0]
    if method == "leave_one_patient_out":
        return [
            (np.flatnonzero(group_index != g), np.flatnonzero(group_index == g)) for g in range(n_groups)
        ]
    k = min(_KFOLD, n_groups)
    fold_of_group = _group_stratified_folds(group_labels, n_groups, k, seed)
    slide_fold = fold_of_group[group_index]
    folds = []
    for f in range(k):
        test = np.flatnonzero(slide_fold == f)
        train = np.flatnonzero(slide_fold != f)
        if test.shape[0] and train.shape[0]:
            folds.append((train, test))
    assert sum(t.shape[0] for _, t in folds) == n
    return folds


def _undefined_probe(reason: str, level_counts: dict[str, int], n_slides: int) -> dict[str, Any]:
    return {
        "n_slides": n_slides,
        "n_levels": len(level_counts),
        "level_counts": level_counts,
        "top1_accuracy": None,
        "balanced_accuracy": None,
        "chance": None,
        "majority_baseline": None,
        "n_permutations": 0,
        "permutation_seed": None,
        "p_value": None,
        "p_reason": reason,
        "method": None,
        "pca_dim": None,
        "seconds": 0.0,
        "reason": reason,
    }


def _probe(
    features: np.ndarray,
    labels: Sequence[str],
    groups: Sequence[str],
    *,
    n_components: int = 32,
    n_permutations: int = 200,
    seed: int = 1337,
    max_minutes: float = 30.0,
) -> dict[str, Any]:
    """Can ``labels`` be read back from ``features``? Leave-one-group-out with a permutation null."""
    start = time.perf_counter()
    features = np.asarray(features, dtype=np.float64)
    n = features.shape[0]
    levels = sorted(set(labels))
    level_counts = {lvl: int(sum(1 for v in labels if v == lvl)) for lvl in levels}
    if len(levels) < 2:
        return _undefined_probe("fewer than 2 levels", level_counts, n)
    unique_groups = sorted(set(groups))
    if len(unique_groups) < 2:
        return _undefined_probe("fewer than 2 groups", level_counts, n)
    n_levels = len(levels)
    level_index = {lvl: i for i, lvl in enumerate(levels)}
    y = np.array([level_index[v] for v in labels], dtype=np.int64)
    group_pos = {g: i for i, g in enumerate(unique_groups)}
    group_index = np.array([group_pos[g] for g in groups], dtype=np.int64)
    n_groups = len(unique_groups)

    # Group-level label (permuted at the group level when every group has a single label).
    group_label_sets: list[set[int]] = [set() for _ in range(n_groups)]
    for gi, yi in zip(group_index, y):
        group_label_sets[int(gi)].add(int(yi))
    constant_groups = all(len(s) == 1 for s in group_label_sets)
    group_labels = np.array([min(s) for s in group_label_sets], dtype=np.int64)

    def build(method: str) -> tuple[list[dict[str, Any]], float]:
        t0 = time.perf_counter()
        prepared = [
            _prepare_fold(features, tr, te, n_components)
            for tr, te in _folds(method, group_index, group_labels, n_groups, seed)
        ]
        return prepared, time.perf_counter() - t0

    method = "leave_one_patient_out"
    fallback_reason = None
    prepared, t_prepare = build(method)
    t0 = time.perf_counter()
    pred = _predict_folds(prepared, y)
    t_fit = time.perf_counter() - t0
    projected = t_prepare + t_fit * (1 + n_permutations)
    if projected > max_minutes * 60.0:
        method = f"{_KFOLD}fold_group_stratified_cv"
        fallback_reason = (
            f"leave-one-patient-out projected {projected / 60.0:.1f} min exceeds {max_minutes:g} min"
        )
        prepared, _ = build(method)
        pred = _predict_folds(prepared, y)

    bal, bal_reason = balanced_accuracy(y, pred, n_levels)
    observed = float(bal) if bal is not None else float("nan")
    top1 = float((pred == y).mean())
    majority = _majority_accuracy(prepared, y, n_levels)

    rng = np.random.default_rng(seed)
    null: list[float] = []
    for _ in range(int(n_permutations)):
        if constant_groups:
            y_perm = group_labels[rng.permutation(n_groups)][group_index]
        else:
            y_perm = y[rng.permutation(n)]
        value, _ = balanced_accuracy(y_perm, _predict_folds(prepared, y_perm), n_levels)
        if value is not None:
            null.append(float(value))
    if bal is None:
        p_value, p_reason = None, bal_reason
    else:
        p_value, p_reason = monte_carlo_p_value(observed, null, alternative="greater")

    dims = [f["pca_dim"] for f in prepared]
    reasons = sorted({f["pca_reason"] for f in prepared if f["pca_reason"]})
    return {
        "n_slides": int(n),
        "n_groups": int(n_groups),
        "n_levels": int(n_levels),
        "level_counts": level_counts,
        "top1_accuracy": top1,
        "balanced_accuracy": bal,
        "balanced_accuracy_reason": bal_reason,
        "chance": 1.0 / n_levels,
        "majority_baseline": majority,
        "n_permutations": int(n_permutations),
        "permutation_seed": int(seed),
        "permutation_level": "group" if constant_groups else "slide",
        "null_balanced_accuracy_mean": float(np.mean(null)) if null else None,
        "p_value": p_value,
        "p_reason": p_reason,
        "method": method,
        "method_reason": fallback_reason,
        "pca_dim_requested": int(n_components),
        "pca_dim": int(min(dims)),
        "pca_reason": "; ".join(reasons) if reasons else None,
        "seconds": time.perf_counter() - start,
        "reason": None,
    }


def _probe_inputs(
    slide_ids: Sequence[str],
    features_by_slide: Mapping[str, Any],
    patient_keys: Mapping[str, str],
) -> tuple[list[str], np.ndarray, list[str]]:
    ids = sorted(s for s in slide_ids if s in features_by_slide and s in patient_keys)
    if not ids:
        return [], np.zeros((0, 0)), []
    matrix = np.vstack([np.asarray(features_by_slide[s], dtype=np.float64) for s in ids])
    return ids, matrix, [patient_keys[s] for s in ids]


def site_probe(
    metadata: Mapping[str, Mapping[str, Any]],
    features_by_slide: Mapping[str, Any],
    patient_keys: Mapping[str, str],
    **kw: Any,
) -> dict[str, Any]:
    """Howard-style site probe (D-24): is ``site_id`` readable from mean-pooled features?

    Slides without a ``site_id`` are left out and counted. ``interpretation`` is the D-24 sentence when
    the permutation test shows identifiability (p < 0.05 and balanced accuracy above chance); otherwise
    it says the probe does not show it.
    """
    candidates = [s for s in metadata if metadata[s].get("site_id") is not None]
    ids, matrix, groups = _probe_inputs(candidates, features_by_slide, patient_keys)
    labels = [str(metadata[s]["site_id"]) for s in ids]
    result = _probe(matrix, labels, groups, **kw) if ids else _undefined_probe("no slides", {}, 0)
    result["n_excluded_without_site"] = int(len(metadata) - len(ids))
    p, bal, chance = result.get("p_value"), result.get("balanced_accuracy"), result.get("chance")
    identifiable = bool(p is not None and bal is not None and chance is not None and p < 0.05 and bal > chance)
    result["identifiable"] = identifiable
    result["interpretation"] = SITE_PROBE_INTERPRETATION if identifiable else SITE_PROBE_NOT_IDENTIFIABLE
    return result


def _scanner_levels(values: Mapping[str, Any]) -> tuple[dict[str, str], int]:
    """Level per slide: present levels with < 2 slides become ``other``; absent ones are ``missing``."""
    counts: dict[str, int] = {}
    for v in values.values():
        if v is not None:
            counts[str(v)] = counts.get(str(v), 0) + 1
    merged = {lvl for lvl, c in counts.items() if c < 2}
    out = {}
    for sid, v in values.items():
        if v is None:
            out[sid] = MISSING_LEVEL
        elif str(v) in merged:
            out[sid] = OTHER_LEVEL
        else:
            out[sid] = str(v)
    return out, len(merged)


def scanner_probe(
    metadata: Mapping[str, Mapping[str, Any]],
    features_by_slide: Mapping[str, Any],
    patient_keys: Mapping[str, str],
    **kw: Any,
) -> dict[str, Any]:
    """Scanner probe (D-25): the site-probe method on ``scanner_id``.

    Present levels with fewer than 2 slides are merged into ``other``; slides without a ``scanner_id``
    form their own ``missing`` level (RESEARCH Pitfall 9) so their class signal is never hidden.
    """
    ids, matrix, groups = _probe_inputs(list(metadata), features_by_slide, patient_keys)
    if not ids:
        result = _undefined_probe("no slides", {}, 0)
        result["n_levels_merged_into_other"] = 0
        return result
    levels, merged = _scanner_levels({s: metadata[s].get("scanner_id") for s in ids})
    result = _probe(matrix, [levels[s] for s in ids], groups, **kw)
    result["n_levels_merged_into_other"] = int(merged)
    return result


# --------------------------------------------------------------------------- #
# D-25: confounder-only baselines
# --------------------------------------------------------------------------- #
def _level_of(metadata: Mapping[str, Mapping[str, Any]], slide_id: str, factor: str) -> str:
    value = metadata.get(slide_id, {}).get(factor)
    return MISSING_LEVEL if value is None else str(value)


def confounder_baselines(
    folds: Sequence[Any],
    metadata: Mapping[str, Mapping[str, Any]],
    labels_by_slide: Mapping[str, int],
    *,
    factors: Sequence[str] = DEFAULT_CONFOUNDERS,
    positive_index: int = 1,
    flag_threshold: float = 0.60,
    require_site_preserved: bool = True,
) -> dict[str, Any]:
    """Class prediction from one acquisition factor alone, on each unit's outer split (D-25).

    Per fold the outer-train is ``train + inner_val``; the positive rate per level is
    ``(n_positive + 0.5) / (n + 1)`` and a level unseen in outer-train gets the outer-train overall
    rate. The outer val is scored; AUC is per fold and pooled out-of-fold per repeat. Any pooled AUC
    above ``flag_threshold`` is listed in ``flags`` (reported, never a gate). For ``site_id`` the val
    sites are unseen, so every score of a fold equals that fold's prior and the per-fold AUC must be
    exactly 0.5 (or undefined when the fold lacks a class); anything else means a site leak and
    raises ``ValueError``. The pooled site AUC is reported, not asserted.

    ``require_site_preserved=False`` (09-15, DR-04) is for a split that is NOT site-grouped by design (the
    patient-grouped sensitivity split, whose validation folds share sites with their training folds): the site
    baseline is then a real, reported confounder estimate and a non-0.5 per-fold site AUC never raises.
    ``per_fold_site_auc_ok`` is still computed and returned, and ``site_preserved_required`` records which
    assertion applied. The default keeps the site-leak refusal for every primary run.
    """
    per_factor: dict[str, Any] = {}
    flags: list[str] = []
    site_ok: bool | None = None
    for factor in factors:
        per_fold: list[dict[str, Any]] = []
        pooled_scores: dict[int, list[float]] = {}
        pooled_y: dict[int, list[int]] = {}
        for fold in folds:
            outer_train = list(fold.train) + list(fold.inner_val)
            y_train = np.array([int(labels_by_slide[s]) == positive_index for s in outer_train], dtype=np.int64)
            overall = float(y_train.mean()) if y_train.shape[0] else 0.5
            tallies: dict[str, list[int]] = {}
            for sid, yi in zip(outer_train, y_train):
                t = tallies.setdefault(_level_of(metadata, sid, factor), [0, 0])
                t[0] += int(yi)
                t[1] += 1
            rate = {lvl: (pos + 0.5) / (n + 1) for lvl, (pos, n) in tallies.items()}
            val = list(fold.val)
            scores = np.array([rate.get(_level_of(metadata, s, factor), overall) for s in val], dtype=np.float64)
            y_val = np.array([int(labels_by_slide[s]) == positive_index for s in val], dtype=np.int64)
            auc, reason = binary_auroc(y_val, scores)
            per_fold.append({
                "repeat": int(fold.repeat), "fold": int(fold.fold), "n_val": len(val),
                "auc": auc, "auc_reason": reason,
            })
            pooled_scores.setdefault(int(fold.repeat), []).extend(scores.tolist())
            pooled_y.setdefault(int(fold.repeat), []).extend(y_val.tolist())
        pooled: dict[str, Any] = {}
        for repeat in sorted(pooled_scores):
            auc, reason = binary_auroc(np.array(pooled_y[repeat]), np.array(pooled_scores[repeat]))
            pooled[f"rep_{repeat}"] = {"auc": auc, "auc_reason": reason}
            if auc is not None and auc > flag_threshold:
                flags.append(f"{factor}: pooled AUC {auc:.3f} > {flag_threshold:.2f} (repeat {repeat})")
        entry: dict[str, Any] = {"per_fold": per_fold, "pooled": pooled}
        missing_slides = {s for f in folds for s in (*f.val,) if _level_of(metadata, s, factor) == MISSING_LEVEL}
        if missing_slides:
            entry["missing_level"] = {
                "n_slides_in_val": len(missing_slides),
                "n_positive": int(sum(int(labels_by_slide[s]) == positive_index for s in missing_slides)),
            }
        per_factor[factor] = entry
        if factor == "site_id":
            site_ok = all(r["auc"] is None or r["auc"] == 0.5 for r in per_fold)
    result = {
        "positive_index": int(positive_index),
        "flag_threshold": float(flag_threshold),
        "factors": per_factor,
        "flags": flags,
        "per_fold_site_auc_ok": site_ok,
        "site_preserved_required": bool(require_site_preserved),
    }
    if site_ok is False and require_site_preserved:
        raise ValueError("site baseline is not 0.5 in a site-preserved fold")
    return result


# --------------------------------------------------------------------------- #
# D-26: strata
# --------------------------------------------------------------------------- #
def stratified_metrics(
    oof_rows: Sequence[Mapping[str, Any]],
    metadata: Mapping[str, Mapping[str, Any]],
    *,
    strata: Sequence[str] = DEFAULT_STRATA,
    positive_index: int = 1,
) -> dict[str, Any]:
    """OOF accuracy (Wilson CI) and ROC-AUC per level of each stratum and repeat (D-26).

    ``{stratum: {"rep_<r>": {level: {n, n_correct, accuracy, accuracy_ci95, roc_auc, roc_auc_reason}},
    "single_level": bool}}``. The predicted class is the argmax of the OOF probabilities; AUC uses the
    positive-class probability and only when both classes are present in the stratum level. A missing
    value is level ``missing``; an empty stratum level is omitted.
    """
    out: dict[str, Any] = {}
    for stratum in strata:
        by_repeat: dict[int, dict[str, list[Mapping[str, Any]]]] = {}
        for row in oof_rows:
            level = _level_of(metadata, str(row["slide_id"]), stratum)
            by_repeat.setdefault(int(row["repeat"]), {}).setdefault(level, []).append(row)
        block: dict[str, Any] = {}
        all_levels: set[str] = set()
        for repeat in sorted(by_repeat):
            per_level: dict[str, Any] = {}
            for level in sorted(by_repeat[repeat]):
                all_levels.add(level)
                rows = by_repeat[repeat][level]
                probs = [np.asarray(r["probabilities"], dtype=np.float64) for r in rows]
                y = np.array([int(r["true_index"]) for r in rows], dtype=np.int64)
                pred = np.array([int(np.argmax(p)) for p in probs], dtype=np.int64)
                n = len(rows)
                n_correct = int((pred == y).sum())
                ci, _ = wilson_interval(n_correct, n)
                is_binary = all(p.shape[0] == 2 for p in probs)
                y_pos = (y == positive_index).astype(np.int64)
                if not is_binary:
                    auc, reason = None, "not a binary task"
                elif len(set(y.tolist())) < 2:
                    auc, reason = None, "single class in stratum"
                else:
                    auc, reason = binary_auroc(y_pos, np.array([p[positive_index] for p in probs]))
                per_level[level] = {
                    "n": n,
                    "n_correct": n_correct,
                    "accuracy": n_correct / n,
                    "accuracy_ci95": None if ci is None else [float(ci[0]), float(ci[1])],
                    "roc_auc": auc,
                    "roc_auc_reason": reason,
                }
            block[f"rep_{repeat}"] = per_level
        block["single_level"] = len(all_levels) == 1
        out[stratum] = block
    return out
