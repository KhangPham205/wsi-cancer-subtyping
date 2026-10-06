"""Calibration: ECE, reliability bins and temperature scaling.

NumPy at import time, SciPy only inside functions, never torch. Undefined
quantities (empty input) are reported as ``None`` with a reason, never as a
number.

Conventions (pinned by tests against hand values):

* confidence is the top-label probability (``argmax`` ties go to the lower
  class index); a sample is correct when that label equals ``y_true``;
* equal-width bins are ``[0, 1/n]`` then ``(lo, hi]``; the index is
  ``clip(ceil(round(conf * n, 12)) - 1, 0, n - 1)`` so a confidence that sits
  exactly on an edge (0.6, 0.7, ...) falls into the lower, right-closed bin;
* equal-mass bins are ``np.array_split`` of the stable confidence sort;
* ECE is ``sum_b (count_b / N) * |accuracy_b - mean_confidence_b|`` over the
  non-empty bins, and every bin reports its count.

Temperature scaling fits one scalar ``T`` by minimising NLL over ``log T`` in a
bounded interval. T is never fitted on the test set; Phase 16 asserts this.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Literal

import numpy as np

from wsi_ai.evaluation.metrics import (
    brier_score,
    negative_log_likelihood,
    nll_from_logits,
)

BinStrategy = Literal["equal_width", "equal_mass"]


@dataclass(frozen=True)
class ReliabilityBin:
    """One reliability bin. ``mean_confidence``/``accuracy`` are None when empty."""

    lower: float | None
    upper: float | None
    count: int
    mean_confidence: float | None
    accuracy: float | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CalibrationResult:
    """ECE value (None when undefined), its reliability bins and the reason."""

    value: float | None
    bins: tuple[ReliabilityBin, ...]
    reason: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "value": self.value,
            "bins": [b.to_dict() for b in self.bins],
            "reason": self.reason,
        }


@dataclass(frozen=True)
class TemperatureFit:
    """Result of :func:`fit_temperature`.

    ``n`` and ``method`` record provenance so callers can assert which data the
    temperature was fitted on. ``temperature`` is None only when undefined.
    """

    temperature: float | None
    log_t: float | None
    nll_before: float | None
    nll_after: float | None
    n: int
    converged: bool
    at_bound: bool
    method: str = "minimize_scalar_bounded(log T)"
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _confidence_and_correct(
    y_true: np.ndarray | list[int],
    y_prob: np.ndarray | list[list[float]],
) -> tuple[np.ndarray, np.ndarray] | None:
    """Top-label confidence and correctness, or None for an empty set."""
    y = np.asarray(y_true, dtype=np.int64)
    p = np.asarray(y_prob, dtype=np.float64)
    n = int(y.shape[0]) if y.ndim else 0
    if n == 0 and p.size == 0:
        return None
    if y.ndim != 1 or p.ndim != 2 or p.shape[0] != n or p.shape[1] < 1:
        raise ValueError(f"y_prob must have shape ({n}, num_classes), got {p.shape}.")
    if not np.isfinite(p).all():
        raise ValueError("y_prob contains non-finite values.")
    if y.min() < 0 or y.max() >= p.shape[1]:
        raise ValueError("y_true contains labels outside [0, num_classes).")
    pred = p.argmax(axis=1)  # ties -> lower class index
    return p.max(axis=1), pred == y


def equal_width_bin_index(confidence: np.ndarray, n_bins: int) -> np.ndarray:
    """Right-closed equal-width bin index (0-based); 0.0 falls into bin 0."""
    conf = np.asarray(confidence, dtype=np.float64)
    idx = np.ceil(np.round(conf * n_bins, 12)).astype(np.int64) - 1
    return np.clip(idx, 0, n_bins - 1)


def _make_bin(
    lower: float | None, upper: float | None, conf: np.ndarray, correct: np.ndarray
) -> ReliabilityBin:
    count = int(conf.shape[0])
    if count == 0:
        return ReliabilityBin(lower, upper, 0, None, None)
    return ReliabilityBin(
        lower, upper, count, float(conf.mean()), float(correct.mean())
    )


def expected_calibration_error(
    y_true: np.ndarray | list[int],
    y_prob: np.ndarray | list[list[float]],
    *,
    n_bins: int,
    strategy: BinStrategy,
) -> CalibrationResult:
    """Top-label expected calibration error with its reliability bins.

    ``strategy`` is ``"equal_width"`` or ``"equal_mass"``. An empty input gives
    ``value=None`` and a reason. Calibration quantities are descriptive: any
    temperature used upstream must come from validation data, never the test set.
    """
    if strategy not in ("equal_width", "equal_mass"):
        raise ValueError(f"strategy must be 'equal_width' or 'equal_mass', got {strategy!r}.")
    if not isinstance(n_bins, (int, np.integer)) or isinstance(n_bins, bool) or n_bins < 1:
        raise ValueError(f"n_bins must be an integer >= 1, got {n_bins!r}.")
    n_bins = int(n_bins)
    prepared = _confidence_and_correct(y_true, y_prob)
    if prepared is None:
        return CalibrationResult(None, (), "no samples")
    conf, correct = prepared
    total = int(conf.shape[0])

    bins: list[ReliabilityBin] = []
    if strategy == "equal_width":
        idx = equal_width_bin_index(conf, n_bins)
        for k in range(n_bins):
            mask = idx == k
            bins.append(_make_bin(k / n_bins, (k + 1) / n_bins, conf[mask], correct[mask]))
    else:
        order = np.argsort(conf, kind="stable")
        for part in np.array_split(order, n_bins):
            c = conf[part]
            lo = float(c.min()) if c.size else None
            hi = float(c.max()) if c.size else None
            bins.append(_make_bin(lo, hi, c, correct[part]))

    ece = 0.0
    for b in bins:
        if b.count:
            ece += (b.count / total) * abs(b.accuracy - b.mean_confidence)
    return CalibrationResult(float(ece), tuple(bins), None)


def calibration_summary(
    y_true: np.ndarray | list[int],
    y_prob: np.ndarray | list[list[float]],
    *,
    equal_mass_bins: int = 5,
    equal_width_bins: int = 10,
) -> dict[str, Any]:
    """Brier, NLL, ECE (equal-mass and equal-width) and reliability bins.

    Keys: ``brier``, ``nll``, ``ece_em5``, ``ece_ew10``, ``reliability_em5``,
    ``reliability_ew10`` (lists of bin dicts); plus ``n`` and ``reason``
    (None unless the input is empty, in which case every value is None and the
    reliability lists are empty). The ``em5``/``ew10`` key names are fixed
    labels for the default 5 equal-mass / 10 equal-width bins.
    """
    em = expected_calibration_error(
        y_true, y_prob, n_bins=equal_mass_bins, strategy="equal_mass"
    )
    ew = expected_calibration_error(
        y_true, y_prob, n_bins=equal_width_bins, strategy="equal_width"
    )
    brier, brier_reason = brier_score(y_true, y_prob)
    nll, _ = negative_log_likelihood(y_true, y_prob)
    n = int(np.asarray(y_true).shape[0]) if np.asarray(y_true).ndim else 0
    return {
        "brier": brier,
        "nll": nll,
        "ece_em5": em.value,
        "ece_ew10": ew.value,
        "reliability_em5": [b.to_dict() for b in em.bins],
        "reliability_ew10": [b.to_dict() for b in ew.bins],
        "n": n,
        "reason": brier_reason,
    }


def fit_temperature(
    logits: np.ndarray | list[list[float]],
    y_true: np.ndarray | list[int],
    *,
    log_t_bounds: tuple[float, float] = (-3.0, 3.0),
    xatol: float = 1e-6,
) -> TemperatureFit:
    """Fit a scalar temperature by minimising NLL over ``log T``.

    Uses ``scipy.optimize.minimize_scalar(method="bounded")`` on
    ``log_t_bounds``. ``at_bound`` is True when the optimum lies within
    ``10 * xatol`` of either bound (the fit is then not trustworthy). An empty
    input gives ``temperature=None`` and a reason.

    T is never fitted on the test set; Phase 16 asserts this. ``n`` and
    ``method`` on the result record what the fit used so callers can check it.
    """
    from scipy.optimize import minimize_scalar

    lo, hi = float(log_t_bounds[0]), float(log_t_bounds[1])
    if not (np.isfinite(lo) and np.isfinite(hi) and lo < hi):
        raise ValueError(f"log_t_bounds must be finite with lo < hi, got {log_t_bounds!r}.")
    z = np.asarray(logits, dtype=np.float64)
    y = np.asarray(y_true, dtype=np.int64)
    n = int(y.shape[0]) if y.ndim else 0
    if n == 0 and z.size == 0:
        return TemperatureFit(
            temperature=None, log_t=None, nll_before=None, nll_after=None,
            n=0, converged=False, at_bound=False, reason="no samples",
        )

    def objective(log_t: float) -> float:
        value, _ = nll_from_logits(y, z, float(np.exp(log_t)))
        return float(value)

    nll_before, _ = nll_from_logits(y, z, 1.0)
    result = minimize_scalar(
        objective, bounds=(lo, hi), method="bounded", options={"xatol": xatol}
    )
    log_t = float(result.x)
    temperature = float(np.exp(log_t))
    nll_after, _ = nll_from_logits(y, z, temperature)
    at_bound = min(abs(log_t - lo), abs(hi - log_t)) <= 10.0 * xatol
    return TemperatureFit(
        temperature=temperature,
        log_t=log_t,
        nll_before=nll_before,
        nll_after=nll_after,
        n=n,
        converged=bool(result.success),
        at_bound=bool(at_bound),
    )


def apply_temperature(
    logits: np.ndarray | list[list[float]], temperature: float
) -> np.ndarray:
    """``softmax(logits / temperature)`` row-wise; never changes the argmax.

    ``temperature`` must be a finite number greater than zero (ValueError
    otherwise). An empty input returns an empty ``(0, C)`` array. T is never
    fitted on the test set; Phase 16 asserts this.
    """
    from scipy.special import softmax

    try:
        t = float(temperature)
    except (TypeError, ValueError):
        raise ValueError(f"temperature must be a finite number > 0, got {temperature!r}.") from None
    if not np.isfinite(t) or t <= 0.0:
        raise ValueError(f"temperature must be a finite number > 0, got {temperature!r}.")
    z = np.asarray(logits, dtype=np.float64)
    if z.size == 0:
        return np.zeros((0, z.shape[1] if z.ndim == 2 else 0), dtype=np.float64)
    if z.ndim != 2:
        raise ValueError(f"logits must be 2-D (n, num_classes), got shape {z.shape}.")
    if not np.isfinite(z).all():
        raise ValueError("logits contain non-finite values.")
    return softmax(z / t, axis=1)
