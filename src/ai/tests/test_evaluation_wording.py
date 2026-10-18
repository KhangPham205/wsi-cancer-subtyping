"""Small-n comparison wording (09-10; D-33; DR-14, Pitfall 8).

Synthetic numbers only: every delta, CI and p below is a made-up value chosen to sit on or around a decision
boundary. Nothing here is evidence of model performance.
"""

from __future__ import annotations

from wsi_ai.evaluation.wording import comparison_wording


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

    ci_covers_zero = _word(delta=0.02, ci95=[-0.01, 0.05], p_adj=0.01)
    assert ci_covers_zero["code"] == "no_detectable_difference"

    not_significant = _word(delta=0.03, ci95=[0.01, 0.05], p_adj=0.2)
    assert not_significant["code"] == "no_detectable_difference"

    worse = _word(delta=-0.03, ci95=[-0.05, -0.01], p_adj=0.01)
    assert worse["code"] == "worse"
    assert worse["text"].startswith("V4 scored lower than V3 on ROC-AUC")
