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
