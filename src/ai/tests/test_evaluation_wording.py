"""Small-n comparison wording (09-10; D-33; DR-14, Pitfall 8).

Synthetic numbers only: every delta, CI and p below is a made-up value chosen to sit on or around a decision
boundary. Nothing here is evidence of model performance.
"""

from __future__ import annotations

import importlib
import itertools
import sys
from pathlib import Path

import pytest
from wsi_ai.evaluation import wording
from wsi_ai.evaluation.wording import (
    BANNED_PHRASES,
    CODES,
    FAMILIES,
    comparison_wording,
    detectable_delta_statement,
    held_out_access_line,
    held_out_label,
)
from wsi_ai.privacy import scan_public_payload

_EXPERIMENTS_DIR = Path(__file__).resolve().parents[3] / "experiments"


def _word(**overrides):
    kwargs = {
        "a": "V4",
        "b": "V3",
        "metric": "ROC-AUC",
        "delta": 0.03,
        "ci95": [0.01, 0.05],
        "p_adj": 0.01,
        "alpha": 0.05,
        "family": "confirmatory",
    }
    kwargs.update(overrides)
    return comparison_wording(**kwargs)


def test_better_requires_significance_and_ci():
    better = _word(delta=0.03, ci95=[0.01, 0.05], p_adj=0.01)
    assert better["code"] == "better"
    assert better["text"].startswith("V4 scored higher than V3 on ROC-AUC")
    assert "Holm-adjusted p = 0.0100" in better["text"]
    tiny_p = _word(delta=0.03, ci95=[0.01, 0.05], p_adj=0.0004)
    assert "Holm-adjusted p < 0.001" in tiny_p["text"]

    ci_covers_zero = _word(delta=0.02, ci95=[-0.01, 0.05], p_adj=0.01)
    assert ci_covers_zero["code"] == "no_detectable_difference"

    not_significant = _word(delta=0.03, ci95=[0.01, 0.05], p_adj=0.2)
    assert not_significant["code"] == "no_detectable_difference"

    worse = _word(delta=-0.03, ci95=[-0.05, -0.01], p_adj=0.01)
    assert worse["code"] == "worse"
    assert worse["text"].startswith("V4 scored lower than V3 on ROC-AUC")


def test_no_detectable_difference_wording():
    result = _word(delta=0.012, ci95=[-0.010, 0.034], p_adj=0.2)
    assert result["code"] == "no_detectable_difference"
    text = result["text"]
    assert text.startswith("No detectable difference at this sample size between V4 and V3")
    assert "Δ = +0.012" in text
    assert "95 % CI [-0.010, 0.034]" in text
    assert "Holm-adjusted p = 0.200" in text


def test_descriptive_family_never_better():
    result = _word(family="descriptive", delta=0.08, ci95=[0.05, 0.11], p_adj=0.0001)
    assert result["code"] == "descriptive"
    assert result["text"].startswith("Descriptive only: ")


@pytest.mark.parametrize(
    ("overrides", "missing"),
    [
        ({"ci95": None}, "95 % CI is missing"),
        ({"p_adj": None}, "Holm-adjusted p is missing"),
        ({"delta": None}, "delta"),
        ({"ci95": [0.05, 0.01]}, "low <= high"),
        ({"p_adj": float("nan")}, "Holm-adjusted p"),
        ({"delta": 0.2}, "outside its own 95 % CI"),
    ],
)
def test_undefined_when_statistics_missing(overrides, missing):
    result = _word(**overrides)
    assert result["code"] == "undefined"
    assert missing in result["text"]


def test_unknown_family_and_alpha_are_rejected():
    with pytest.raises(ValueError):
        _word(family="exploratory")
    with pytest.raises(ValueError):
        _word(alpha=0.0)


def test_banned_phrases_absent():
    deltas = (-0.2, -0.03, 0.0, 0.004, 0.03, 0.2, None)
    half_widths = (0.0, 0.02, 0.1)
    p_values = (0.0, 0.0004, 0.01, 0.049, 0.05, 0.2, 1.0, None)
    seen_codes = set()
    outputs = []
    for family, delta, hw, p_adj in itertools.product(FAMILIES, deltas, half_widths, p_values):
        ci95 = None if delta is None else [delta - hw, delta + hw]
        result = _word(delta=delta, ci95=ci95, p_adj=p_adj, family=family)
        assert result["code"] in CODES
        seen_codes.add(result["code"])
        outputs.append(result["text"])
    assert seen_codes == set(CODES)
    outputs.append(detectable_delta_statement(120))
    outputs.append(detectable_delta_statement(120, observed_ci_half_width=0.071))
    for text in outputs:
        lowered = text.lower()
        assert not any(phrase in lowered for phrase in BANNED_PHRASES), text


def test_banned_phrase_guard_raises():
    with pytest.raises(ValueError):
        _word(metric="a result that proves nothing")


def test_detectable_delta_statement_a_priori_and_observed():
    a_priori = detectable_delta_statement(120)
    assert "a-priori" in a_priori
    assert "0.04" in a_priori
    observed = detectable_delta_statement(120, observed_ci_half_width=0.071)
    assert "0.07" in observed
    assert "a-priori" not in observed
    with pytest.raises(ValueError):
        detectable_delta_statement(0)
    with pytest.raises(ValueError):
        detectable_delta_statement(120, observed_ci_half_width=-0.1)


def test_held_out_label_renders_access_count_and_passes_privacy_scan():
    first = held_out_label(30, 5, 1)
    assert first == "held-out estimate (site-disjoint test; 30 patients, 5 institutions; test accessed 1 time(s))"
    second = held_out_label(30, 5, 2)
    assert second.endswith("test accessed 2 time(s))")
    for text in (first, second):
        assert text.startswith(wording.HELD_OUT_LABEL_PREFIX)
        assert scan_public_payload(text, forbid_internal_ids=True) == []
    for bad in (0, -1, 1.5, True, "1", None):
        with pytest.raises(ValueError):
            held_out_label(30, 5, bad)
    with pytest.raises(ValueError):
        held_out_label(-1, 5, 1)


def test_held_out_access_line_counts():
    assert held_out_access_line(2, 1) == "test accessed 2 time(s); recomputed 1 time(s)"
    assert held_out_access_line(1, 0) == "test accessed 1 time(s); recomputed 0 time(s)"
    with pytest.raises(ValueError):
        held_out_access_line(0, 0)
    with pytest.raises(ValueError):
        held_out_access_line(1, -1)


def test_synthetic_banner_and_confound_single_source():
    assert wording.SYNTHETIC_FIXTURE_BANNER == "SYNTHETIC FIXTURE — pipeline check only, not performance"
    assert wording.R24_CONFOUND_NOTE.startswith("Confound (R-24): V0 reads 256-native patches")
    sys.path.insert(0, str(_EXPERIMENTS_DIR))
    try:
        stats_compare = importlib.import_module("stats_compare")
    finally:
        sys.path.remove(str(_EXPERIMENTS_DIR))
    assert stats_compare.SYNTHETIC_BANNER is wording.SYNTHETIC_FIXTURE_BANNER
    assert stats_compare.R24_CONFOUND_NOTE is wording.R24_CONFOUND_NOTE
