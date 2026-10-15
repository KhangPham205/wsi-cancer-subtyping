"""BAS-03 statistics: OOF loading, the D-20 summary, pooled bootstrap, temperature, run-dir scan.

Everything is synthetic; these tests verify arithmetic and delegation, not model quality.
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys

import numpy as np
import pytest
from scipy.special import softmax
from scipy.stats import t as t_dist

from wsi_ai.evaluation.cv_analysis import (
    CI_METHOD,
    HEADLINE_METRICS,
    MODEL_SELECTION_LABEL,
    OOF_KEYS,
    cv_test_train_ratio,
    load_oof,
    summarize_cv,
    unit_metrics,
)
from wsi_ai.tasks.labels import patient_key

CLASS_NAMES = ["LUAD", "LUSC"]
N_REPEATS, N_FOLDS, N_SLIDES = 3, 5, 24


def _oof_rows(seed: int = 3, n_slides: int = N_SLIDES, n_repeats: int = N_REPEATS) -> list[dict]:
    """Synthetic OOF: ``n_slides`` dev slides, every slide once per repeat, both classes in each fold."""
    rng = np.random.default_rng(seed)
    rows: list[dict] = []
    for repeat in range(n_repeats):
        for i in range(n_slides):
            y = i % 2
            signal = (2 * y - 1) * 1.0 + rng.normal(0.0, 1.5)
            logits = [-signal, signal]
            probs = softmax(np.asarray(logits))
            rows.append({
                "repeat": repeat,
                "fold": (i + repeat) % N_FOLDS,
                "slide_id": f"slide_{i:016x}",
                "patient_key": patient_key("tcga_nsclc_luad_lusc_v1", f"patient-{i}"),
                "site_id": f"site{i % 4}",
                "true_index": y,
                "true_label": CLASS_NAMES[y],
                "logits": logits,
                "probabilities": {"LUAD": float(probs[0]), "LUSC": float(probs[1])},
                "unit_model_id": f"unit_{repeat}_{(i + repeat) % N_FOLDS}",
                "seed": 1337 + repeat,
                "lr": 1e-4,
            })
    return rows


def _write_jsonl(path, rows) -> None:
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Task 1: OOF loading and the corrected-CI summary
# ---------------------------------------------------------------------------


def test_oof_each_dev_slide_once_per_repeat(tmp_path):
    rows = _oof_rows()
    path = tmp_path / "oof.jsonl"
    _write_jsonl(path, rows)
    loaded = load_oof(path)
    assert len(loaded) == N_REPEATS * N_SLIDES
    assert set(loaded[0]) >= OOF_KEYS
    dev = {r["slide_id"] for r in rows if r["repeat"] == 0}
    assert len(load_oof(path, dev_slide_ids=dev)) == len(loaded)

    duplicated = rows + [copy.deepcopy(rows[N_SLIDES + 2])]  # a second row for a repeat-1 slide
    _write_jsonl(path, duplicated)
    with pytest.raises(ValueError, match=r"repeat 1: 1 dev slide\(s\) appear more than once"):
        load_oof(path)

    missing = [r for r in rows if not (r["repeat"] == 2 and r["slide_id"] == f"slide_{3:016x}")]
    _write_jsonl(path, missing)
    with pytest.raises(ValueError, match=r"repeat 2: 1 dev slide\(s\) missing"):
        load_oof(path)

    _write_jsonl(path, rows)
    with pytest.raises(ValueError, match=r"repeat 0: 1 dev slide\(s\) missing"):
        load_oof(path, dev_slide_ids=dev | {"slide_" + "f" * 16})

    with_id = copy.deepcopy(rows)
    with_id[4]["patient_id"] = "x"
    _write_jsonl(path, with_id)
    with pytest.raises(ValueError, match="patient_id"):
        load_oof(path)

    short = copy.deepcopy(rows)
    del short[0]["site_id"]
    _write_jsonl(path, short)
    with pytest.raises(ValueError, match="missing keys"):
        load_oof(path)


def test_corrected_cv_mean_ci_hand_computed():
    rows = _oof_rows()
    ratio = 0.25
    summary = summarize_cv(rows, class_names=CLASS_NAMES, ratio=ratio, label=MODEL_SELECTION_LABEL)
    block = summary["metrics"]["roc_auc"]
    values = np.asarray(block["unit_values"], dtype=float)
    assert values.shape == (15,)
    j = 15
    mean = values.mean()
    s2 = values.var(ddof=1)
    half = t_dist.ppf(0.975, j - 1) * np.sqrt((1.0 / j + ratio) * s2)
    assert block["ci95"][0] == pytest.approx(mean - half, abs=1e-12)
    assert block["ci95"][1] == pytest.approx(mean + half, abs=1e-12)
    assert block["mean"] == pytest.approx(mean, abs=1e-12)
    assert round(block["correction_factor"], 4) == 0.3167
    assert block["correction_factor"] == pytest.approx(1 / 15 + 0.25)
    assert block["ci_method"] == CI_METHOD == "corrected_repeated_cv_t"
    assert block["ratio"] == 0.25
    assert block["n_excluded"] == 0
    assert block["sd"] == pytest.approx(np.sqrt(s2), abs=1e-12)
    assert len(block["repeat_means"]) == 3
    assert block["repeat_means"][0] == pytest.approx(values[:5].mean(), abs=1e-12)
    assert block["sd_repeat_means"] == pytest.approx(np.std(block["repeat_means"], ddof=1), abs=1e-12)


def test_summary_maps_meanci_keys():
    rows = _oof_rows()
    # make unit (repeat 0, fold 0) single-class: every true label 0
    for r in rows:
        if r["repeat"] == 0 and r["fold"] == 0:
            r["true_index"], r["true_label"] = 0, "LUAD"
    summary = summarize_cv(rows, class_names=CLASS_NAMES, ratio=0.25, label=MODEL_SELECTION_LABEL)
    block = summary["metrics"]["roc_auc"]
    assert block["unit_values"][0] is None
    assert block["n_excluded"] == 1
    assert "no positive samples" in block["excluded_reasons"]
    defined = np.asarray([v for v in block["unit_values"] if v is not None])
    assert len(defined) == 14
    # corrected CI over the 14 defined units, ci stored under ci95
    half = t_dist.ppf(0.975, 13) * np.sqrt((1 / 14 + 0.25) * defined.var(ddof=1))
    assert block["ci95"] == pytest.approx([defined.mean() - half, defined.mean() + half], abs=1e-12)
    assert block["ci_reason"] is None
    assert summary["metrics"]["accuracy"]["unit_values"][0] is not None  # accuracy stays defined

    # J < 2 -> ci95 None with Phase 5's reason, never a zero-width interval
    one_unit = [r for r in rows if r["repeat"] == 1 and r["fold"] == 0]
    one = summarize_cv(one_unit, class_names=CLASS_NAMES, ratio=0.25, label="x")
    assert one["metrics"]["roc_auc"]["ci95"] is None
    assert "fewer than 2" in one["metrics"]["roc_auc"]["ci_reason"]
    assert one["metrics"]["roc_auc"]["sd"] is None


def test_summary_shape_and_counts():
    rows = _oof_rows()
    reports = [{"best_epoch": 10 + i, "stopped_early": i % 3 == 0, "epoch_seconds": [1.0, 2.0]} for i in range(15)]
    summary = summarize_cv(
        rows, class_names=CLASS_NAMES, ratio=0.25, label=MODEL_SELECTION_LABEL,
        unit_reports=reports, test_access_count=0,
    )
    assert set(summary) == {
        "variant", "label", "n_patients", "n_slides", "class_counts", "n_institutions", "metrics",
        "pooled_oof", "best_epoch_distribution", "stopped_early_count", "epoch_seconds", "test_access_count",
    }
    assert summary["variant"] == "V0"
    assert summary["label"] == MODEL_SELECTION_LABEL
    assert summary["n_slides"] == summary["n_patients"] == N_SLIDES
    assert summary["class_counts"] == {"LUAD": 12, "LUSC": 12}
    assert summary["n_institutions"] == 4
    assert tuple(summary["metrics"]) == HEADLINE_METRICS
    assert summary["stopped_early_count"] == 5
    assert summary["best_epoch_distribution"]["median"] == 17.0
    assert summary["epoch_seconds"]["median"] == 1.5
    assert summary["test_access_count"] == 0
    bare = summarize_cv(rows, class_names=CLASS_NAMES, ratio=0.25, label="x")
    assert bare["best_epoch_distribution"] is None and bare["stopped_early_count"] is None
    json.dumps(summary)  # JSON-serialisable


def test_unit_metrics_defined_and_undefined():
    rows = [r for r in _oof_rows() if r["repeat"] == 0 and r["fold"] == 1]
    out = unit_metrics(rows, CLASS_NAMES)
    assert out["n"] == len(rows)
    assert all(out[m] is not None for m in HEADLINE_METRICS)
    assert out["reasons"] == {}
    for r in rows:
        r["true_index"], r["true_label"] = 1, "LUSC"
    out = unit_metrics(rows, CLASS_NAMES)
    assert out["roc_auc"] is None and out["reasons"]["roc_auc"] == "no negative samples"
    assert out["balanced_accuracy"] is None and "absent" in out["reasons"]["balanced_accuracy"]


def test_cv_test_train_ratio_mean_over_folds():
    class F:
        def __init__(self, tr, iv, va):
            self.train, self.inner_val, self.val = tr, iv, va

    class S:
        folds = [F(range(70), range(10), range(20)), F(range(60), range(20), range(40))]

    assert cv_test_train_ratio(S()) == pytest.approx((20 / 80 + 40 / 80) / 2)
    S.folds = []
    with pytest.raises(ValueError):
        cv_test_train_ratio(S())


def test_cv_analysis_imports_without_torch():
    code = (
        "import sys, wsi_ai.evaluation.cv_analysis as m;"
        "assert 'torch' not in sys.modules, 'torch imported';"
        "assert 'scipy' not in sys.modules, 'scipy imported at module import'"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
