"""Agreement statistics and the pre-registered automatic-evaluator headline rule (Phase 17, D-31; 17-07 Task 2).

Synthetic toys only. The bootstrap CI is Phase 5's ``cluster_bootstrap`` with one cluster per item.
"""

from __future__ import annotations

import pytest

from wsi_ai.evaluation import agreement, stats


def _pairs_from_table(table: list[list[int]], labels: tuple) -> list[tuple]:
    """Rows = first rater, columns = second rater."""
    pairs: list[tuple] = []
    for i, row in enumerate(table):
        for j, count in enumerate(row):
            pairs.extend([(labels[i], labels[j])] * count)
    return pairs


def test_cohen_kappa_textbook() -> None:
    # 50 items: observed agreement 35/50 = 0.70, chance agreement 0.5 * 0.6 + 0.5 * 0.4 = 0.50
    pairs = _pairs_from_table([[20, 5], [10, 15]], (0, 1))
    kappa, reason = agreement.cohen_kappa(pairs)
    assert reason is None
    assert kappa == pytest.approx(0.40, abs=1e-12)


def test_quadratic_weighted_kappa_hand() -> None:
    # Hand computation: sum of squared rating gaps over the pairs = 1 + 1 + 4 + 1 + 4 = 11;
    # the same sum over the chance table = 2 * (61 + 29 + 17 + 25 + 53) = 370;
    # kappa_w = 1 - 10 * 11 / 370 = 26 / 37.
    pairs = [(1, 1), (2, 2), (3, 3), (4, 4), (5, 5), (1, 2), (2, 3), (3, 5), (5, 4), (4, 2)]
    kappa, reason = agreement.quadratic_weighted_kappa(pairs)
    assert reason is None
    assert kappa == pytest.approx(26 / 37, abs=1e-9)
    perfect, _ = agreement.quadratic_weighted_kappa([(1, 1), (3, 3), (5, 5), (2, 2)])
    assert perfect == pytest.approx(1.0, abs=1e-12)


def test_kappa_undefined_single_category_reason() -> None:
    assert agreement.cohen_kappa([(1, 1)] * 12) == (None, "single_category")
    assert agreement.quadratic_weighted_kappa([(4, 4)] * 12) == (None, "single_category")
    assert agreement.cohen_kappa([]) == (None, "no_pairs")
    # two raters that each use one different category: chance agreement is 0, not undefined
    kappa, reason = agreement.cohen_kappa([(0, 1)] * 5)
    assert reason is None and kappa == pytest.approx(0.0)


def test_label_outside_declared_categories_is_rejected() -> None:
    with pytest.raises(ValueError, match="category"):
        agreement.cohen_kappa([(0, 1), (1, 2)], categories=(0, 1))
    with pytest.raises(ValueError, match="category"):
        agreement.quadratic_weighted_kappa([(1, 6)])


def test_raw_agreement_and_prevalence_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[list, dict]] = []
    real = stats.cluster_bootstrap

    def spy(statistic, clusters, **kwargs):
        calls.append((list(clusters), kwargs))
        return real(statistic, clusters, **kwargs)

    monkeypatch.setattr(stats, "cluster_bootstrap", spy)
    pairs = _pairs_from_table([[20, 5], [10, 15]], ("no", "yes"))
    report = agreement.agreement_report(pairs, kind="binary", categories=("no", "yes"), n_boot=200)
    assert report["n"] == 50
    assert report["kappa"] == pytest.approx(0.40, abs=1e-12)
    assert report["kappa_reason"] is None
    assert report["raw_agreement"] == pytest.approx(0.70)
    assert report["categories"] == ["no", "yes"]
    assert report["confusion"] == [[20, 5], [10, 15]]  # rows first rater, columns second rater
    assert report["prevalence"]["no"] == {"rater_1": pytest.approx(0.5), "rater_2": pytest.approx(0.6)}
    assert report["prevalence"]["yes"] == {"rater_1": pytest.approx(0.5), "rater_2": pytest.approx(0.4)}
    low, high = report["ci95"]
    assert low <= report["kappa"] <= high
    assert "item bootstrap" in report["ci_method"] and "B=200" in report["ci_method"]
    # one cluster per item, seed 1337 by default
    assert calls[0][0] == list(range(50))
    assert calls[0][1]["seed"] == 1337


def test_agreement_report_default_bootstrap_is_b2000_seed_1337(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict = {}
    real = stats.cluster_bootstrap

    def spy(statistic, clusters, **kwargs):
        seen.update(kwargs)
        return real(statistic, clusters, **kwargs)

    monkeypatch.setattr(stats, "cluster_bootstrap", spy)
    pairs = _pairs_from_table([[8, 2], [1, 9]], (0, 1))
    report = agreement.agreement_report(pairs, kind="binary")
    assert seen["n_boot"] == 2000 and seen["seed"] == 1337
    assert "B=2000" in report["ci_method"]
    assert report["categories"] == [0, 1]
    again = agreement.agreement_report(pairs, kind="binary")
    assert again["ci95"] == report["ci95"]  # seeded, so reproducible


def test_agreement_report_ordinal_and_undefined() -> None:
    pairs = [(1, 1), (2, 2), (3, 3), (4, 4), (5, 5), (1, 2), (2, 3), (3, 5), (5, 4), (4, 2)]
    report = agreement.agreement_report(pairs, kind="ordinal", n_boot=100)
    assert report["kappa"] == pytest.approx(26 / 37, abs=1e-9)
    assert report["categories"] == [1, 2, 3, 4, 5]
    assert len(report["confusion"]) == 5 and sum(map(sum, report["confusion"])) == 10
    undefined = agreement.agreement_report([(1, 1)] * 10, kind="ordinal", n_boot=50)
    assert undefined["kappa"] is None and undefined["kappa_reason"] == "single_category"
    assert undefined["ci95"] is None and undefined["raw_agreement"] == 1.0
    with pytest.raises(ValueError, match="kind"):
        agreement.agreement_report(pairs, kind="nominal")


def test_headline_rule_boundary_kappa_060_n30_unit() -> None:
    assert (agreement.HEADLINE_MIN_KAPPA, agreement.HEADLINE_MIN_N) == (0.60, 30)
    assert agreement.headline_choice(0.60, 30) == "automatic"
    assert agreement.headline_choice(0.5999, 30) == "human"
    assert agreement.headline_choice(0.60, 29) == "human"
    assert agreement.headline_choice(None, 100) == "human"
    assert agreement.headline_choice(0.95, 30) == "automatic"
    # kappa computed from counts that give exactly 0.6 must land on the boundary, not below it
    pairs = _pairs_from_table([[15, 0], [6, 9]], (0, 1))  # 30 items; kappa = 0.6 within rounding
    kappa, _ = agreement.cohen_kappa(pairs)
    assert kappa == pytest.approx(0.6)
    assert agreement.headline_choice(kappa, len(pairs)) == "automatic"  # 270 / 450 is the float 0.6
