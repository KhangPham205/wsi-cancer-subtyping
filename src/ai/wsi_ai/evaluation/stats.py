"""Statistics library: the single implementation of every interval and test (NumPy; SciPy inside functions).

Conventions (shared with ``metrics.py``):

* scalar functions return ``(value | None, reason | None)``;
* structured results are frozen dataclasses with ``reason: str | None`` and ``to_dict()``;
* an undefined quantity is ``None`` plus a reason, never 0 or 1;
* NumPy is imported at the top, SciPy only inside the functions that need it, and torch never.

This module returns numbers, labels and reasons only. It never phrases a result as a verdict about
which variant is preferred; wording for small-sample reporting belongs to the reporting layer.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

MAX_RESAMPLES = 100_000


def _check_resample_count(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
        raise TypeError(f"{name} must be an integer in 1..{MAX_RESAMPLES}, got {value!r}.")
    if not 1 <= int(value) <= MAX_RESAMPLES:
        raise ValueError(f"{name} must be in 1..{MAX_RESAMPLES}, got {value}.")
    return int(value)


def _check_confidence(confidence: float) -> float:
    if not 0.0 < float(confidence) < 1.0:
        raise ValueError(f"confidence must be in (0, 1), got {confidence}.")
    return float(confidence)


# --------------------------------------------------------------------------------------
# Cluster bootstrap
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class BootstrapResult:
    """Percentile cluster-bootstrap summary of one statistic."""

    value: float | None
    ci_low: float | None
    ci_high: float | None
    n_boot: int
    n_undefined: int
    n_clusters: int
    n_samples: int
    seed: int
    method: str = "percentile"
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        has_ci = self.ci_low is not None and self.ci_high is not None
        return {
            "value": self.value,
            "ci95": [self.ci_low, self.ci_high] if has_ci else None,
            "ci_method": self.method,
            "n_clusters": self.n_clusters,
            "n_samples": self.n_samples,
            "undefined_resamples": self.n_undefined,
            "reason": self.reason,
        }


def _sort_key(key: Hashable) -> tuple[str, str]:
    return (str(key), type(key).__name__)


def cluster_bootstrap_indices(
    clusters: Sequence[Hashable],
    *,
    strata: Sequence[Hashable] | None = None,
    n_boot: int = 10000,
    seed: int = 1337,
) -> list[np.ndarray]:
    """Resample whole clusters (with replacement) within strata; return row-index arrays.

    Unique clusters are sorted by ``str(key)`` inside each stratum and strata are processed in sorted
    order, with one ``np.random.default_rng(seed)`` stream, so the result does not depend on the order of
    the input rows. Each replicate draws ``len(stratum clusters)`` clusters per stratum (``rng.integers``)
    and appends each drawn cluster's member rows in ascending index order. A stratum that varies within
    one cluster raises ``ValueError``.
    """
    n_boot = _check_resample_count(n_boot, "n_boot")
    cluster_list = list(clusters)
    n = len(cluster_list)
    if strata is None:
        strata_list: list[Hashable] = [None] * n
    else:
        strata_list = list(strata)
        if len(strata_list) != n:
            raise ValueError(f"strata has length {len(strata_list)} but clusters has length {n}.")
    if n == 0:
        return []

    members: dict[Hashable, list[int]] = {}
    cluster_stratum: dict[Hashable, Hashable] = {}
    for i, (cluster, stratum) in enumerate(zip(cluster_list, strata_list, strict=True)):
        if cluster in cluster_stratum and cluster_stratum[cluster] != stratum:
            raise ValueError(
                f"cluster {cluster!r} spans more than one stratum "
                f"({cluster_stratum[cluster]!r} and {stratum!r}); a stratum must be constant within a cluster."
            )
        cluster_stratum[cluster] = stratum
        members.setdefault(cluster, []).append(i)

    by_stratum: dict[Hashable, list[Hashable]] = {}
    for cluster, stratum in cluster_stratum.items():
        by_stratum.setdefault(stratum, []).append(cluster)
    plan: list[list[np.ndarray]] = []
    for stratum in sorted(by_stratum, key=_sort_key):
        ordered = sorted(by_stratum[stratum], key=_sort_key)
        plan.append([np.asarray(sorted(members[c]), dtype=np.int64) for c in ordered])

    rng = np.random.default_rng(seed)
    replicates: list[np.ndarray] = []
    for _ in range(n_boot):
        parts: list[np.ndarray] = []
        for stratum_members in plan:
            draws = rng.integers(0, len(stratum_members), size=len(stratum_members))
            parts.extend(stratum_members[j] for j in draws)
        replicates.append(np.concatenate(parts))
    return replicates


def cluster_bootstrap(
    statistic: Callable[[np.ndarray], float | None],
    clusters: Sequence[Hashable],
    *,
    strata: Sequence[Hashable] | None = None,
    n_boot: int = 10000,
    seed: int = 1337,
    confidence: float = 0.95,
) -> BootstrapResult:
    """Percentile CI of ``statistic(row_indices)`` under a cluster bootstrap.

    ``value`` is the statistic on all rows. A replicate whose statistic is ``None`` or non-finite is an
    undefined resample: it is counted in ``n_undefined`` and excluded from the percentile interval.
    """
    n_boot = _check_resample_count(n_boot, "n_boot")
    confidence = _check_confidence(confidence)
    cluster_list = list(clusters)
    n = len(cluster_list)
    n_clusters = len(set(cluster_list))
    if n == 0:
        return BootstrapResult(None, None, None, n_boot, 0, 0, 0, seed, reason="no clusters")

    raw = statistic(np.arange(n, dtype=np.int64))
    value = _finite_or_none(raw)
    if value is None:
        return BootstrapResult(
            None, None, None, n_boot, 0, n_clusters, n, seed,
            reason="statistic undefined on the full sample",
        )

    defined: list[float] = []
    n_undefined = 0
    for idx in cluster_bootstrap_indices(cluster_list, strata=strata, n_boot=n_boot, seed=seed):
        replicate = _finite_or_none(statistic(idx))
        if replicate is None:
            n_undefined += 1
        else:
            defined.append(replicate)
    if not defined:
        return BootstrapResult(
            value, None, None, n_boot, n_undefined, n_clusters, n, seed,
            reason="all resamples undefined",
        )
    alpha = 1.0 - confidence
    low, high = np.percentile(np.asarray(defined, dtype=np.float64), [100 * alpha / 2, 100 * (1 - alpha / 2)])
    reason = f"{n_undefined} of {n_boot} resamples undefined" if n_undefined else None
    return BootstrapResult(value, float(low), float(high), n_boot, n_undefined, n_clusters, n, seed, reason=reason)


def _finite_or_none(x: Any) -> float | None:
    if x is None:
        return None
    x = float(x)
    return x if np.isfinite(x) else None


# --------------------------------------------------------------------------------------
# Input helpers
# --------------------------------------------------------------------------------------


def _as_finite_vector(values: Any, name: str) -> np.ndarray:
    arr = np.asarray(values, dtype=np.float64)
    if arr.ndim != 1:
        raise ValueError(f"{name} must be one-dimensional, got shape {arr.shape}.")
    if not np.isfinite(arr).all():
        raise ValueError(f"{name} contains non-finite values.")
    return arr


def _check_ratio(test_train_ratio: float) -> float:
    ratio = float(test_train_ratio)
    if not np.isfinite(ratio) or ratio < 0.0:
        raise ValueError(f"test_train_ratio must be a finite number >= 0, got {test_train_ratio}.")
    return ratio


_ALTERNATIVES = ("two-sided", "greater", "less")


def _check_alternative(alternative: str) -> str:
    if alternative not in _ALTERNATIVES:
        raise ValueError(f"alternative must be one of {_ALTERNATIVES}, got {alternative!r}.")
    return alternative


# --------------------------------------------------------------------------------------
# Nadeau-Bengio corrected repeated-CV t-test and mean CI
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class TTestResult:
    """Corrected resampled t-test: ``t = mean / sqrt((1/J + ratio) * s^2)``, ``df = J - 1``."""

    statistic: float | None
    df: int | None
    p_value: float | None
    mean: float | None
    variance: float | None
    correction_factor: float | None
    n: int
    alternative: str
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "statistic": self.statistic,
            "df": self.df,
            "p_value": self.p_value,
            "mean": self.mean,
            "variance": self.variance,
            "correction_factor": self.correction_factor,
            "n": self.n,
            "alternative": self.alternative,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class MeanCI:
    """Mean and corrected confidence interval over repeated-CV fold values."""

    mean: float | None
    ci_low: float | None
    ci_high: float | None
    confidence: float
    correction_factor: float | None
    n: int
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        has_ci = self.ci_low is not None and self.ci_high is not None
        return {
            "mean": self.mean,
            "ci": [self.ci_low, self.ci_high] if has_ci else None,
            "confidence": self.confidence,
            "correction_factor": self.correction_factor,
            "n": self.n,
            "reason": self.reason,
        }


def _corrected_moments(
    values: np.ndarray, ratio: float
) -> tuple[float | None, float | None, float | None, str | None]:
    """Return ``(mean, s2, factor, reason)``; ``reason`` is set when the spread is undefined."""
    j = int(values.shape[0])
    if j == 0:
        return None, None, None, "no values (J = 0)"
    mean = float(values.mean())
    factor = 1.0 / j + ratio
    if j < 2:
        return mean, None, factor, f"fewer than 2 values (J = {j})"
    if float(np.ptp(values)) == 0.0:
        return mean, 0.0, factor, "zero variance across the values"
    return mean, float(values.var(ddof=1)), factor, None


def corrected_repeated_cv_ttest(
    differences: Sequence[float] | np.ndarray,
    test_train_ratio: float,
    *,
    confidence: float = 0.95,
    alternative: str = "two-sided",
) -> TTestResult:
    """Nadeau-Bengio corrected resampled t-test on per-fold differences (``ddof=1`` variance).

    ``J < 2`` or zero variance gives ``None`` statistic/p-value plus a reason. ``confidence`` is validated for
    signature symmetry with :func:`corrected_cv_mean_ci` and does not affect the test.
    """
    from scipy.stats import t as t_dist

    _check_confidence(confidence)
    alternative = _check_alternative(alternative)
    ratio = _check_ratio(test_train_ratio)
    d = _as_finite_vector(differences, "differences")
    n = int(d.shape[0])
    mean, s2, factor, reason = _corrected_moments(d, ratio)
    if reason is not None:
        return TTestResult(None, None, None, mean, s2, factor, n, alternative, reason)
    t_stat = mean / float(np.sqrt(factor * s2))
    df = n - 1
    if alternative == "two-sided":
        p = 2.0 * float(t_dist.sf(abs(t_stat), df))
    elif alternative == "greater":
        p = float(t_dist.sf(t_stat, df))
    else:
        p = float(t_dist.cdf(t_stat, df))
    return TTestResult(t_stat, df, min(1.0, p), mean, s2, factor, n, alternative)


def corrected_cv_mean_ci(
    values: Sequence[float] | np.ndarray,
    test_train_ratio: float,
    *,
    confidence: float = 0.95,
) -> MeanCI:
    """Mean of fold values with the Nadeau-Bengio corrected t interval (``t.ppf`` with ``J - 1`` df)."""
    from scipy.stats import t as t_dist

    confidence = _check_confidence(confidence)
    ratio = _check_ratio(test_train_ratio)
    v = _as_finite_vector(values, "values")
    n = int(v.shape[0])
    mean, s2, factor, reason = _corrected_moments(v, ratio)
    if reason is not None:
        return MeanCI(mean, None, None, confidence, factor, n, reason)
    half = float(t_dist.ppf(1.0 - (1.0 - confidence) / 2.0, n - 1)) * float(np.sqrt(factor * s2))
    return MeanCI(mean, mean - half, mean + half, confidence, factor, n)


# --------------------------------------------------------------------------------------
# Holm step-down
# --------------------------------------------------------------------------------------


def holm_adjust(p_values: Mapping[str, float | None] | Sequence[float | None]) -> Any:
    """Holm step-down adjusted p-values, returned in the same shape and order as the input.

    ``None`` entries pass through unchanged and are excluded from the family size ``m``. Adjusted values are
    capped at 1 and are monotone in the sorted raw order.
    """
    keys = list(p_values.keys()) if isinstance(p_values, Mapping) else None
    raw: list[float | None] = list(p_values.values()) if isinstance(p_values, Mapping) else list(p_values)
    defined = [i for i, p in enumerate(raw) if p is not None]
    for i in defined:
        if not 0.0 <= float(raw[i]) <= 1.0:
            raise ValueError(f"p-values must lie in [0, 1], got {raw[i]!r}.")
    m = len(defined)
    adjusted: list[float | None] = [None] * len(raw)
    running = 0.0
    for rank, i in enumerate(sorted(defined, key=lambda k: (float(raw[k]), k))):
        running = max(running, min(1.0, (m - rank) * float(raw[i])))
        adjusted[i] = running
    if keys is not None:
        return dict(zip(keys, adjusted, strict=True))
    return adjusted


# --------------------------------------------------------------------------------------
# Effect sizes, win/tie/loss, Welch, paper-style column
# --------------------------------------------------------------------------------------


def dz_effect_size(differences: Sequence[float] | np.ndarray) -> tuple[float | None, str | None]:
    """Paired effect size ``d_z = mean(d) / sd(d, ddof=1)``."""
    d = _as_finite_vector(differences, "differences")
    if d.shape[0] < 2:
        return None, f"fewer than 2 differences (n = {d.shape[0]})"
    if float(np.ptp(d)) == 0.0:
        return None, "zero standard deviation of the differences"
    return float(d.mean() / d.std(ddof=1)), None


def win_tie_loss(
    differences: Sequence[float] | np.ndarray,
    *,
    tie_tolerance: float = 0.0,
) -> dict[str, int]:
    """Count differences above, within and below ``+-tie_tolerance`` (``d = a - b``; positive favours ``a``)."""
    tol = float(tie_tolerance)
    if not np.isfinite(tol) or tol < 0.0:
        raise ValueError(f"tie_tolerance must be a finite number >= 0, got {tie_tolerance}.")
    d = _as_finite_vector(differences, "differences")
    win = int((d > tol).sum())
    loss = int((d < -tol).sum())
    return {"win": win, "tie": int(d.shape[0]) - win - loss, "loss": loss}


@dataclass(frozen=True)
class WelchResult:
    """Welch-Satterthwaite unequal-variance t-test (two-sided)."""

    statistic: float | None
    df: float | None
    p_value: float | None
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"statistic": self.statistic, "df": self.df, "p_value": self.p_value, "reason": self.reason}


def welch_ttest(a: Sequence[float] | np.ndarray, b: Sequence[float] | np.ndarray) -> WelchResult:
    """Welch's t-test with Welch-Satterthwaite degrees of freedom and a two-sided p-value."""
    from scipy.stats import t as t_dist

    x = _as_finite_vector(a, "a")
    y = _as_finite_vector(b, "b")
    na, nb = int(x.shape[0]), int(y.shape[0])
    if na < 2 or nb < 2:
        return WelchResult(None, None, None, f"each group needs at least 2 values (n_a = {na}, n_b = {nb})")
    va, vb = float(x.var(ddof=1)) / na, float(y.var(ddof=1)) / nb
    se2 = va + vb
    if se2 == 0.0:
        return WelchResult(None, None, None, "zero variance in both groups")
    t_stat = (float(x.mean()) - float(y.mean())) / float(np.sqrt(se2))
    df = se2**2 / (va**2 / (na - 1) + vb**2 / (nb - 1))
    return WelchResult(t_stat, float(df), min(1.0, 2.0 * float(t_dist.sf(abs(t_stat), df))))


def cohens_d_pooled(
    a: Sequence[float] | np.ndarray,
    b: Sequence[float] | np.ndarray,
) -> tuple[float | None, str | None]:
    """Cohen's d with the pooled standard deviation (``ddof=1``): ``(mean(a) - mean(b)) / s_pooled``."""
    x = _as_finite_vector(a, "a")
    y = _as_finite_vector(b, "b")
    na, nb = int(x.shape[0]), int(y.shape[0])
    if na < 2 or nb < 2:
        return None, f"each group needs at least 2 values (n_a = {na}, n_b = {nb})"
    pooled = float(np.sqrt(((na - 1) * x.var(ddof=1) + (nb - 1) * y.var(ddof=1)) / (na + nb - 2)))
    if pooled == 0.0:
        return None, "zero pooled standard deviation"
    return (float(x.mean()) - float(y.mean())) / pooled, None


PAPER_STYLE_LABEL = (
    "paper-style (Welch + pooled-SD Cohen's d; anti-conservative, assumptions violated; comparability only)"
)


def paper_style_comparison(a: Sequence[float] | np.ndarray, b: Sequence[float] | np.ndarray) -> dict[str, Any]:
    """The labelled paper-style column: Welch t-test plus pooled-SD Cohen's d, for comparability only."""
    d, reason = cohens_d_pooled(a, b)
    return {
        "label": PAPER_STYLE_LABEL,
        "welch": welch_ttest(a, b).to_dict(),
        "cohens_d": {"value": d, "reason": reason},
    }


# --------------------------------------------------------------------------------------
# Monte-Carlo p-value and paired sign-flip permutation test
# --------------------------------------------------------------------------------------

MAX_EXACT_N = 20
_EXACT_CHUNK = 1 << 16
_MC_CHUNK_CELLS = 2_000_000
_EXACT_TOLERANCE = 1e-12


def monte_carlo_p_value(
    observed: float,
    null_values: Sequence[float] | np.ndarray,
    *,
    alternative: str = "greater",
) -> tuple[float | None, str | None]:
    """Simulation p-value ``(1 + #{null >= observed}) / (1 + B)`` (never 0).

    ``"less"`` counts ``null <= observed``; ``"two-sided"`` compares absolute values. ``B = 0`` gives
    ``(None, reason)``. This is the single place the +1 correction is applied.
    """
    alternative = _check_alternative(alternative)
    null = np.asarray(null_values, dtype=np.float64)
    if null.ndim != 1:
        raise ValueError(f"null_values must be one-dimensional, got shape {null.shape}.")
    obs = float(observed)
    if not np.isfinite(obs) or not np.isfinite(null).all():
        raise ValueError("observed and null_values must be finite.")
    b = int(null.shape[0])
    if b == 0:
        return None, "no null samples"
    if alternative == "greater":
        extreme = int((null >= obs).sum())
    elif alternative == "less":
        extreme = int((null <= obs).sum())
    else:
        extreme = int((np.abs(null) >= abs(obs)).sum())
    return (1 + extreme) / (1 + b), None


@dataclass(frozen=True)
class PermutationResult:
    """Paired sign-flip permutation test on the mean difference."""

    statistic: float | None
    p_value: float | None
    method: str | None
    n_permutations: int
    n: int
    alternative: str
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "statistic": self.statistic,
            "p_value": self.p_value,
            "method": self.method,
            "n_permutations": self.n_permutations,
            "n": self.n,
            "alternative": self.alternative,
            "reason": self.reason,
        }


def _tail_mask(stat: np.ndarray, observed: float, alternative: str) -> np.ndarray:
    if alternative == "greater":
        return stat >= observed - _EXACT_TOLERANCE
    if alternative == "less":
        return stat <= observed + _EXACT_TOLERANCE
    return np.abs(stat) >= abs(observed) - _EXACT_TOLERANCE


def _exact_sign_flip_p(d: np.ndarray, observed: float, alternative: str) -> float:
    n = int(d.shape[0])
    total = 1 << n
    shifts = np.arange(n, dtype=np.int64)
    extreme = 0
    for start in range(0, total, _EXACT_CHUNK):
        codes = np.arange(start, min(start + _EXACT_CHUNK, total), dtype=np.int64)
        signs = ((codes[:, None] >> shifts) & 1) * 2.0 - 1.0
        extreme += int(_tail_mask(signs @ d / n, observed, alternative).sum())
    return extreme / total


def _sign_flip_null(d: np.ndarray, n_permutations: int, seed: int) -> np.ndarray:
    n = int(d.shape[0])
    rng = np.random.default_rng(seed)
    rows_per_chunk = max(1, _MC_CHUNK_CELLS // n)
    parts: list[np.ndarray] = []
    remaining = n_permutations
    while remaining > 0:
        rows = min(rows_per_chunk, remaining)
        signs = rng.integers(0, 2, size=(rows, n)) * 2.0 - 1.0
        parts.append(signs @ d / n)
        remaining -= rows
    return np.concatenate(parts)


def paired_permutation_test(
    a: Sequence[float] | np.ndarray,
    b: Sequence[float] | np.ndarray | None = None,
    *,
    alternative: str = "two-sided",
    exact_max_n: int = 16,
    n_permutations: int = 10000,
    seed: int = 1337,
) -> PermutationResult:
    """Sign-flip permutation test on ``d = a - b`` (or ``a`` when ``b`` is ``None``); statistic is ``mean(d)``.

    Zero differences are kept. For ``n <= exact_max_n`` all ``2**n`` sign vectors are enumerated
    (vectorised) and counted with a ``1e-12`` tolerance; above that, ``n_permutations`` random sign flips are
    drawn and the p-value comes from :func:`monte_carlo_p_value`. ``exact_max_n`` above 20 and
    ``n_permutations`` outside ``1..100000`` raise ``ValueError``; ``n = 0`` gives ``None`` plus a reason.
    """
    alternative = _check_alternative(alternative)
    n_permutations = _check_resample_count(n_permutations, "n_permutations")
    if isinstance(exact_max_n, bool) or not isinstance(exact_max_n, (int, np.integer)):
        raise TypeError(f"exact_max_n must be an integer in 0..{MAX_EXACT_N}, got {exact_max_n!r}.")
    if not 0 <= int(exact_max_n) <= MAX_EXACT_N:
        raise ValueError(f"exact_max_n must be in 0..{MAX_EXACT_N}, got {exact_max_n}.")

    x = _as_finite_vector(a, "a")
    if b is None:
        d = x
    else:
        y = _as_finite_vector(b, "b")
        if x.shape != y.shape:
            raise ValueError(f"a and b must have the same length, got {x.shape[0]} and {y.shape[0]}.")
        d = x - y
    n = int(d.shape[0])
    if n == 0:
        return PermutationResult(None, None, None, 0, 0, alternative, "no differences (n = 0)")
    observed = float(d.mean())
    if n <= int(exact_max_n):
        p = _exact_sign_flip_p(d, observed, alternative)
        return PermutationResult(observed, p, "exact", 1 << n, n, alternative)
    null = _sign_flip_null(d, n_permutations, seed)
    p, reason = monte_carlo_p_value(observed, null, alternative=alternative)
    return PermutationResult(observed, p, "monte_carlo", n_permutations, n, alternative, reason)


# --------------------------------------------------------------------------------------
# Exact McNemar
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class McNemarResult:
    """Exact (binomial) McNemar test on the discordant counts ``b`` and ``c``."""

    b: int
    c: int
    p_value: float | None
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"b": self.b, "c": self.c, "p_value": self.p_value, "reason": self.reason}


def mcnemar_exact(b: int, c: int) -> McNemarResult:
    """Two-sided exact McNemar p-value ``min(1, 2 * binom.cdf(min(b, c), b + c, 0.5))``."""
    from scipy.stats import binom

    if b < 0 or c < 0 or int(b) != b or int(c) != c:
        raise ValueError(f"b and c must be non-negative integers, got b={b}, c={c}.")
    b, c = int(b), int(c)
    if b + c == 0:
        return McNemarResult(b, c, None, "no discordant pairs (b + c = 0)")
    return McNemarResult(b, c, min(1.0, 2.0 * float(binom.cdf(min(b, c), b + c, 0.5))))


def mcnemar_from_predictions(
    y_true: Sequence[int] | np.ndarray,
    pred_a: Sequence[int] | np.ndarray,
    pred_b: Sequence[int] | np.ndarray,
) -> McNemarResult:
    """McNemar from paired predictions: ``b`` = a right and b wrong, ``c`` = a wrong and b right."""
    y = np.asarray(y_true)
    pa = np.asarray(pred_a)
    pb = np.asarray(pred_b)
    if not (y.shape == pa.shape == pb.shape) or y.ndim != 1:
        raise ValueError(f"y_true, pred_a and pred_b must be 1-D with equal length, got {y.shape}, {pa.shape}, {pb.shape}.")
    correct_a = pa == y
    correct_b = pb == y
    return mcnemar_exact(int((correct_a & ~correct_b).sum()), int((~correct_a & correct_b).sum()))
