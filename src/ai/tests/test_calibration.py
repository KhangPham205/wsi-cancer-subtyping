"""Calibration: temperature scaling, ECE, reliability bins (hand values).

Everything is synthetic; these tests verify arithmetic, not model quality.
"""

from __future__ import annotations

import subprocess
import sys

import numpy as np
import pytest
from scipy.special import softmax
from wsi_ai.evaluation.calibration import (
    apply_temperature,
    calibration_summary,
    equal_width_bin_index,
    expected_calibration_error,
    fit_temperature,
)
from wsi_ai.evaluation.metrics import negative_log_likelihood, nll_from_logits


def _planted(seed: int = 7, n: int = 4000, temperature: float = 2.5):
    rng = np.random.default_rng(seed)
    z = rng.normal(0.0, 5.0, (n, 2))
    p = softmax(z / temperature, axis=1)
    y = (rng.random(n) < p[:, 1]).astype(np.int64)
    return z, y


def test_fit_temperature_recovers_planted_T():
    z, y = _planted()
    fit = fit_temperature(z, y)
    assert fit.temperature == pytest.approx(2.5, abs=0.2)
    assert fit.converged is True
    assert fit.at_bound is False
    assert fit.n == 4000
    assert fit.nll_after <= fit.nll_before
    assert fit.method == "minimize_scalar_bounded(log T)"
    assert fit.to_dict()["temperature"] == fit.temperature


@pytest.mark.parametrize("t", [0.5, 1.0, 3.0])
def test_apply_temperature_keeps_argmax(t):
    rng = np.random.default_rng(0)
    z = rng.normal(0.0, 3.0, (50, 4))
    p = apply_temperature(z, t)
    assert (p.argmax(axis=1) == z.argmax(axis=1)).all()
    assert np.allclose(p.sum(axis=1), 1.0)


@pytest.mark.parametrize("bad", [0, -1, float("nan"), float("inf")])
def test_apply_temperature_rejects_bad_temperature(bad):
    with pytest.raises(ValueError):
        apply_temperature(np.zeros((2, 2)), bad)


def test_apply_temperature_empty_returns_empty_array():
    out = apply_temperature(np.zeros((0, 3)), 2.0)
    assert out.shape == (0, 3)


def test_nll_from_logits_matches_probs():
    rng = np.random.default_rng(1)
    z = rng.normal(0.0, 2.0, (30, 3))
    y = rng.integers(0, 3, 30)
    from_logits, _ = nll_from_logits(y, z, 1.0)
    from_probs, _ = negative_log_likelihood(y, softmax(z, axis=1))
    assert from_logits == pytest.approx(from_probs, abs=1e-12)
    big, reason = nll_from_logits([0, 1], [[1000.0, -1000.0], [-1000.0, 1000.0]], 1.0)
    assert reason is None and np.isfinite(big)
    wrong, _ = nll_from_logits([1, 0], [[1000.0, -1000.0], [-1000.0, 1000.0]], 1.0)
    assert np.isfinite(wrong) and wrong > 100.0


def test_nll_from_logits_rejects_bad_temperature():
    with pytest.raises(ValueError):
        nll_from_logits([0], [[1.0, 0.0]], 0.0)


def test_calibration_import_without_torch():
    code = (
        "import sys, wsi_ai.evaluation.calibration as c, wsi_ai.evaluation.metrics;"
        "assert 'torch' not in sys.modules, 'torch imported';"
        "assert 'scipy' not in sys.modules, 'scipy imported at module import'"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def test_calibration_summary_runs_end_to_end():
    z, y = _planted(n=500)
    fit = fit_temperature(z, y)
    probs = apply_temperature(z, fit.temperature)
    summary = calibration_summary(y, probs)
    assert set(summary) >= {
        "brier", "nll", "ece_em5", "ece_ew10", "reliability_em5", "reliability_ew10",
    }
    assert summary["nll"] == pytest.approx(fit.nll_after, abs=1e-9)
    assert 0.0 <= summary["brier"] <= 1.0
    assert sum(b["count"] for b in summary["reliability_em5"]) == 500
    assert len(summary["reliability_ew10"]) == 10


# ---------------------------------------------------------------------------
# ECE hand values (RESEARCH P6) and temperature bounds (RESEARCH P7)
# ---------------------------------------------------------------------------

_HAND_Y = np.array([0, 1, 1, 0, 1, 0, 1, 0])
_HAND_P1 = np.array([0.1, 0.65, 0.9, 0.6, 0.45, 0.3, 0.95, 0.2])
_HAND_PROBS = np.column_stack([1.0 - _HAND_P1, _HAND_P1])


def test_ece_equal_width_hand():
    result = expected_calibration_error(
        _HAND_Y, _HAND_PROBS, n_bins=10, strategy="equal_width"
    )
    assert result.reason is None
    assert result.value == pytest.approx(0.28125)


def test_ece_equal_mass_hand():
    two = expected_calibration_error(_HAND_Y, _HAND_PROBS, n_bins=2, strategy="equal_mass")
    four = expected_calibration_error(_HAND_Y, _HAND_PROBS, n_bins=4, strategy="equal_mass")
    assert two.value == pytest.approx(0.11875)
    assert four.value == pytest.approx(0.28125)


def test_ece_boundary_confidences_right_closed():
    idx = equal_width_bin_index(np.array([0.6, 0.7, 0.8, 0.9, 0.0, 1.0, 0.1]), 10)
    assert idx.tolist() == [5, 6, 7, 8, 0, 9, 0]


def test_reliability_bins_counts_sum_to_n():
    for strategy, n_bins in (("equal_width", 10), ("equal_mass", 3)):
        result = expected_calibration_error(
            _HAND_Y, _HAND_PROBS, n_bins=n_bins, strategy=strategy
        )
        assert len(result.bins) == n_bins
        assert sum(b.count for b in result.bins) == len(_HAND_Y)
    wide = expected_calibration_error(_HAND_Y, _HAND_PROBS, n_bins=10, strategy="equal_width")
    empty = [b for b in wide.bins if b.count == 0]
    assert empty, "the hand data leaves some equal-width bins empty"
    for b in empty:
        assert b.mean_confidence is None and b.accuracy is None
    assert (wide.bins[0].lower, wide.bins[0].upper) == (0.0, 0.1)
    assert wide.to_dict()["bins"][0]["count"] == wide.bins[0].count


def test_temperature_bounds_flag():
    rng = np.random.default_rng(11)
    z = rng.normal(0.0, 2.0, (2000, 2))
    y = rng.integers(0, 2, 2000)  # labels independent of the logits
    noisy = fit_temperature(z, y)
    assert noisy.at_bound is True
    assert abs(noisy.log_t - 3.0) < 1e-5
    planted_z, planted_y = _planted()
    assert fit_temperature(planted_z, planted_y).at_bound is False


def test_ece_empty_input_none_with_reason():
    result = expected_calibration_error([], np.zeros((0, 2)), n_bins=5, strategy="equal_mass")
    assert result.value is None and result.reason
    summary = calibration_summary(np.zeros(0, dtype=np.int64), np.zeros((0, 2)))
    for key in ("brier", "nll", "ece_em5", "ece_ew10"):
        assert summary[key] is None
    assert summary["reason"]
    assert summary["reliability_em5"] == [] and summary["reliability_ew10"] == []
    fit = fit_temperature(np.zeros((0, 2)), np.zeros(0, dtype=np.int64))
    assert fit.temperature is None and fit.reason


def test_ece_rejects_bad_arguments():
    with pytest.raises(ValueError):
        expected_calibration_error(_HAND_Y, _HAND_PROBS, n_bins=5, strategy="quantile")
    with pytest.raises(ValueError):
        expected_calibration_error(_HAND_Y, _HAND_PROBS, n_bins=0, strategy="equal_width")
    with pytest.raises(ValueError):
        expected_calibration_error(_HAND_Y, _HAND_PROBS[:, :1], n_bins=5, strategy="equal_width")
