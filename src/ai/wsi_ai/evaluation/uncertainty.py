"""Uncertainty estimates: Wilson interval and the patient-cluster stratified bootstrap (NumPy only).

SciPy is imported inside the function that needs it. The bootstrap itself lives in ``stats`` and is
delegated to here, so the resampling rules exist once.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Sequence
from typing import Any

import numpy as np

from wsi_ai.evaluation.stats import BootstrapResult, cluster_bootstrap


def wilson_interval(
    successes: int,
    n: int,
    *,
    confidence: float = 0.95,
) -> tuple[tuple[float, float] | None, str | None]:
    """Wilson score interval for a binomial proportion (closed form, clipped to [0, 1]).

    ``n == 0`` gives ``(None, reason)``; ``successes`` outside ``0..n`` raises ``ValueError``.
    """
    from scipy.stats import norm

    if not 0.0 < float(confidence) < 1.0:
        raise ValueError(f"confidence must be in (0, 1), got {confidence}.")
    if n < 0 or successes < 0 or successes > n:
        raise ValueError(f"need 0 <= successes <= n, got successes={successes}, n={n}.")
    if n == 0:
        return None, "n = 0"
    z = float(norm.ppf(1.0 - (1.0 - confidence) / 2.0))
    p_hat = successes / n
    z2 = z * z
    denominator = 1.0 + z2 / n
    center = (p_hat + z2 / (2.0 * n)) / denominator
    half = z * np.sqrt(p_hat * (1.0 - p_hat) / n + z2 / (4.0 * n * n)) / denominator
    low = min(1.0, max(0.0, float(center - half)))
    high = min(1.0, max(0.0, float(center + half)))
    # Analytically exact at the boundaries; snap away floating-point residue.
    if successes == 0:
        low = 0.0
    if successes == n:
        high = 1.0
    return (low, high), None


def patient_cluster_bootstrap(
    metric_fn: Callable[[np.ndarray, np.ndarray], Any],
    y_true: np.ndarray | Sequence[int],
    y_score: np.ndarray | Sequence[Any],
    patient_keys: Sequence[Hashable],
    *,
    n_boot: int = 10000,
    seed: int = 1337,
    confidence: float = 0.95,
    stratify_by_label: bool = True,
) -> BootstrapResult:
    """Patient-cluster (optionally label-stratified) percentile bootstrap of ``metric_fn``.

    ``metric_fn(y_true[idx], y_score[idx])`` returns a float, ``None`` or a ``(value, reason)`` tuple;
    ``None`` is counted as an undefined resample. All slides of a patient move together, and with
    ``stratify_by_label`` patients are resampled within their label so every class stays present.
    A patient whose slides carry two labels raises ``ValueError``.
    """
    y_true = np.asarray(y_true)
    y_score = np.asarray(y_score)
    keys = list(patient_keys)
    if not (len(y_true) == len(y_score) == len(keys)):
        raise ValueError(
            f"y_true ({len(y_true)}), y_score ({len(y_score)}) and patient_keys ({len(keys)}) must have equal length."
        )

    def statistic(idx: np.ndarray) -> float | None:
        out = metric_fn(y_true[idx], y_score[idx])
        if isinstance(out, tuple):
            out = out[0]
        return out

    strata = y_true.tolist() if stratify_by_label else None
    return cluster_bootstrap(
        statistic,
        keys,
        strata=strata,
        n_boot=n_boot,
        seed=seed,
        confidence=confidence,
    )
