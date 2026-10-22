"""BAS-03 statistics: OOF loading, the D-20 summary, pooled bootstrap, temperature, run-dir scan.

Everything is synthetic; these tests verify arithmetic and delegation, not model quality.
"""

from __future__ import annotations

import copy
import json
import re
import subprocess
import sys

import numpy as np
import pytest
from scipy.special import softmax
from scipy.stats import t as t_dist

from wsi_ai.evaluation.bias import (
    confounder_baselines,
    scanner_probe,
    site_probe,
    stratified_metrics,
)
from wsi_ai.evaluation.cv_analysis import (
    CI_METHOD,
    HEADLINE_METRICS,
    MODEL_SELECTION_LABEL,
    OOF_KEYS,
    SYNTHETIC_BANNER,
    TEMPERATURE_TRANSFER_NOTE,
    cv_test_train_ratio,
    fit_and_crossfit_temperature,
    load_oof,
    pooled_oof_metrics,
    render_report_md,
    summarize_cv,
    unit_metrics,
)
from wsi_ai.privacy import PATIENT_KEY, scan_public_payload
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


# ---------------------------------------------------------------------------
# Task 2: pooled bootstrap and temperature (D-20, D-21)
# ---------------------------------------------------------------------------


def _planted_oof(seed: int = 11, n_slides: int = 300, n_repeats: int = 3, temperature: float = 2.5) -> list[dict]:
    """OOF whose labels are drawn from softmax(z / T): the pooled fit must recover T."""
    rng = np.random.default_rng(seed)
    rows: list[dict] = []
    for repeat in range(n_repeats):
        z = rng.normal(0.0, 5.0, (n_slides, 2))
        p_true = softmax(z / temperature, axis=1)
        y = (rng.random(n_slides) < p_true[:, 1]).astype(int)
        p = softmax(z, axis=1)
        for i in range(n_slides):
            rows.append({
                "repeat": repeat,
                "fold": (i + repeat) % N_FOLDS,
                "slide_id": f"slide_{i:016x}",
                "patient_key": f"pat_{i:016x}",
                "site_id": f"site{i % 4}",
                "true_index": int(y[i]),
                "true_label": CLASS_NAMES[int(y[i])],
                "logits": [float(z[i, 0]), float(z[i, 1])],
                "probabilities": {"LUAD": float(p[i, 0]), "LUSC": float(p[i, 1])},
                "unit_model_id": f"unit_{repeat}",
                "seed": 1337,
                "lr": 1e-4,
            })
    return rows


def test_pooled_bootstrap_class_stratified_seeded():
    from wsi_ai.evaluation.metrics import binary_auroc
    from wsi_ai.evaluation.uncertainty import patient_cluster_bootstrap

    rows = [r for r in _oof_rows() if r["repeat"] == 0]
    out = pooled_oof_metrics(rows, CLASS_NAMES, n_boot=200, seed=1337)
    y = np.asarray([r["true_index"] for r in rows])
    p = np.asarray([[r["probabilities"]["LUAD"], r["probabilities"]["LUSC"]] for r in rows])
    keys = [r["patient_key"] for r in rows]
    direct = patient_cluster_bootstrap(
        lambda yt, ys: binary_auroc((yt == 1).astype(int), ys[:, 1]),
        y, p, keys, n_boot=200, seed=1337, stratify_by_label=True,
    )
    assert out["roc_auc"] == direct.to_dict()
    assert out["roc_auc"]["ci_method"] == "percentile"
    assert out["roc_auc"]["undefined_resamples"] == 0  # class-stratified: both classes always present
    assert out["roc_auc"]["n_clusters"] == N_SLIDES
    assert pooled_oof_metrics(rows, CLASS_NAMES, n_boot=200, seed=1337) == out
    assert tuple(m for m in out if m in HEADLINE_METRICS) == HEADLINE_METRICS
    assert out["n"] == N_SLIDES and np.asarray(out["confusion_matrix"]).sum() == N_SLIDES
    assert [c["class_name"] for c in out["per_class"]] == CLASS_NAMES
    assert out["note"] == "patient-level equals slide-level (one slide per patient)"
    other_seed = pooled_oof_metrics(rows, CLASS_NAMES, n_boot=200, seed=7)
    assert other_seed["roc_auc"]["ci95"] != out["roc_auc"]["ci95"]


def test_pooled_oof_single_class_repeat_reports_none_with_reason():
    rows = [r for r in _oof_rows() if r["repeat"] == 0]
    for r in rows:
        r["true_index"], r["true_label"] = 0, "LUAD"
    out = pooled_oof_metrics(rows, CLASS_NAMES, n_boot=50)
    assert out["roc_auc"]["value"] is None and out["roc_auc"]["ci95"] is None
    assert out["roc_auc"]["reason"]
    assert out["accuracy"]["value"] is not None


def test_summary_fills_pooled_oof_per_repeat():
    rows = _oof_rows()
    summary = summarize_cv(
        rows, class_names=CLASS_NAMES, ratio=0.25, label=MODEL_SELECTION_LABEL, n_boot=30, seed=5
    )
    assert set(summary["pooled_oof"]) == {"rep_0", "rep_1", "rep_2"}
    direct = pooled_oof_metrics([r for r in rows if r["repeat"] == 1], CLASS_NAMES, n_boot=30, seed=5)
    assert summary["pooled_oof"]["rep_1"] == direct


def test_temperature_recovers_planted_T():
    rows = _planted_oof()
    temperature, reliability = fit_and_crossfit_temperature(rows)
    assert temperature["temperature"] == pytest.approx(2.5, abs=0.2)
    assert temperature["at_bound"] is False
    assert temperature["n_predictions"] == 900
    assert temperature["repeats"] == 3
    assert set(temperature["per_repeat_t"]) == {"rep_0", "rep_1", "rep_2"}
    assert temperature["log_t"] == pytest.approx(np.log(temperature["temperature"]))
    assert temperature["bounds"] == [-3.0, 3.0]
    # calibration improves: in-sample NLL <= before, cross-fitted close to in-sample
    assert temperature["after_insample"]["nll"] <= temperature["before"]["nll"]
    assert temperature["after_crossfit"]["nll"] == pytest.approx(temperature["after_insample"]["nll"], abs=0.02)
    assert temperature["after_crossfit"]["brier"] < temperature["before"]["brier"]
    assert set(reliability) == {"before", "after_crossfit"}
    for block in reliability.values():
        assert sum(b["count"] for b in block["em5"]) == 900
        assert len(block["ew10"]) == 10


def test_temperature_dict_has_the_d21_keys():
    temperature, _ = fit_and_crossfit_temperature(_planted_oof(n_slides=60))
    assert set(temperature) == {
        "method", "temperature", "log_t", "n_predictions", "fitted_on", "repeats", "per_repeat_t",
        "bounds", "at_bound", "before", "after_crossfit", "after_insample", "transfer_note",
    }
    assert temperature["method"] == "temperature"
    assert temperature["fitted_on"] == "pooled_oof_logits"
    assert set(temperature["before"]) == {"brier", "ece_em5", "ece_ew10", "nll"}
    assert set(temperature["after_crossfit"]) >= {"brier", "ece_em5", "ece_ew10", "nll"}
    assert set(temperature["after_insample"]) >= {"brier", "ece_em5", "ece_ew10", "nll", "label"}
    assert temperature["after_insample"]["label"] == "in-sample for T"
    assert temperature["transfer_note"] == "T from CV fold models applied to the refit model (approximation)"
    json.dumps(temperature)


def test_crossfit_uses_only_other_folds(monkeypatch):
    from wsi_ai.evaluation import cv_analysis

    rows = _planted_oof(n_slides=60)
    row_of = {(round(r["logits"][0], 12), round(r["logits"][1], 12)): (r["repeat"], r["fold"]) for r in rows}
    assert len(row_of) == len(rows)  # every logit pair identifies exactly one row
    calls: list[list[tuple[int, int]]] = []
    real = cv_analysis.fit_temperature

    def spy(logits, y_true, **kwargs):
        calls.append([row_of[(round(a, 12), round(b, 12))] for a, b in np.asarray(logits)])
        return real(logits, y_true, **kwargs)

    monkeypatch.setattr(cv_analysis, "fit_temperature", spy)
    fit_and_crossfit_temperature(rows)

    seen_sets = [frozenset(c) for c in calls]
    all_pairs = {(r["repeat"], r["fold"]) for r in rows}
    for repeat in range(3):
        for fold in range(N_FOLDS):
            others = frozenset(
                (r["repeat"], r["fold"]) for r in rows if r["repeat"] == repeat and r["fold"] != fold
            )
            # fitted rows are identified by (repeat, fold) pairs -> the call for (r, k) fits exactly those
            matching = [c for c in calls if frozenset(c) == others]
            assert len(matching) == 1, (repeat, fold)
            assert (repeat, fold) not in matching[0]
            assert all(rep == repeat for rep, _ in matching[0])
    # every fit is the pooled set, one whole repeat, or one repeat minus one fold; nothing else
    allowed = {frozenset(all_pairs)}
    allowed |= {frozenset(p for p in all_pairs if p[0] == r) for r in range(3)}
    allowed |= {frozenset(p for p in all_pairs if p[0] == r and p[1] != k) for r in range(3) for k in range(N_FOLDS)}
    assert all(s in allowed for s in seen_sets)
    assert len(calls) == 1 + 3 + 15


def test_temperature_rejects_empty():
    with pytest.raises(ValueError):
        fit_and_crossfit_temperature([])


# ---------------------------------------------------------------------------
# Task 3: scan_run_dir (D-03(e), C-07)
# ---------------------------------------------------------------------------

TEST_SLIDE = "slide_" + "ab" * 8
TEST_PATIENT = "pat_" + "cd" * 8
BARCODE = "TCGA-" + "AB" + "-" + "1234"
GDC_UUID_TEXT = "0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"


def _clean_run_dir(root):
    (root / "checkpoint" / "x").mkdir(parents=True)
    (root / "checkpoint" / "x" / "checkpoint.json").write_text(
        json.dumps({"weights_file": "model_weights.pt", "dataset": {"source": "labels_v1.csv"}}), encoding="utf-8"
    )
    (root / "checkpoint" / "x" / "model_weights.pt").write_bytes(
        b"\x00\x01binary " + TEST_SLIDE.encode() + b" " + BARCODE.encode()
    )
    (root / "run_manifest.json").write_text(
        json.dumps({"command": {"argv": ["python", "train.py", "data/raw/x/slides_qc.csv"]}}), encoding="utf-8"
    )
    (root / "REPORT.md").write_text("Joined with slides_qc.csv on slide_id.\n", encoding="utf-8")
    (root / "features.h5").write_bytes(b"\x89HDF" + TEST_PATIENT.encode())
    return root


def _scan(root, **kwargs):
    from wsi_ai.evaluation.cv_analysis import scan_run_dir

    return scan_run_dir(
        root, test_slide_ids=[TEST_SLIDE], test_patient_keys=[TEST_PATIENT], **kwargs
    )


def test_scan_run_dir_flags_test_ids_and_barcodes_not_filenames(tmp_path):
    root = _clean_run_dir(tmp_path / "run")
    clean = _scan(root)
    assert clean == {"files_scanned": 3, "test_id_hits": [], "identifier_hits": [], "clean": True}

    (root / "report.json").write_text(json.dumps({"rows": [{"slide": TEST_SLIDE}]}), encoding="utf-8")
    (root / "oof.jsonl").write_text(
        json.dumps({"k": 1}) + "\n" + json.dumps({"patient": TEST_PATIENT}) + "\n", encoding="utf-8"
    )
    (root / "REPORT.md").write_text(f"Case {BARCODE} was reviewed.\n", encoding="utf-8")
    (root / "checkpoint" / "x" / "checkpoint.json").write_text(
        json.dumps({"note": GDC_UUID_TEXT}), encoding="utf-8"
    )
    result = _scan(root)
    assert result["clean"] is False
    assert result["files_scanned"] == 5
    assert result["test_id_hits"] == ["oof.jsonl", "report.json"]
    hits = {(h["file"], h["kind"]) for h in result["identifier_hits"]}
    assert hits == {("REPORT.md", "TCGA_BARCODE"), ("checkpoint/x/checkpoint.json", "GDC_UUID")}
    assert all(set(h) == {"file", "pointer", "kind"} for h in result["identifier_hits"])
    rendered = json.dumps(result)
    for secret in (TEST_SLIDE, TEST_PATIENT, BARCODE, GDC_UUID_TEXT):
        assert secret not in rendered
    json_hit = next(h for h in result["identifier_hits"] if h["file"].endswith("checkpoint.json"))
    assert json_hit["pointer"] == "/note"


def test_scan_run_dir_check_test_ids_false_keeps_identifier_part(tmp_path):
    root = _clean_run_dir(tmp_path / "run")
    (root / "split.json").write_text(json.dumps({"test": [TEST_SLIDE, TEST_PATIENT]}), encoding="utf-8")
    (root / "notes.txt").write_text(f"see {BARCODE}\n", encoding="utf-8")
    skipped = _scan(root, check_test_ids=False)
    assert skipped["test_id_hits"] == []
    assert [(h["file"], h["kind"]) for h in skipped["identifier_hits"]] == [("notes.txt", "TCGA_BARCODE")]
    assert skipped["clean"] is False
    full = _scan(root)
    assert full["test_id_hits"] == ["split.json"]


def test_scan_run_dir_yaml_jsonl_pointers_and_symlinks(tmp_path):
    root = _clean_run_dir(tmp_path / "run")
    (root / "config.yaml").write_text(f"data:\n  ref: {GDC_UUID_TEXT}\n", encoding="utf-8")
    (root / "log.jsonl").write_text(json.dumps({"a": 1}) + "\n" + json.dumps({"b": BARCODE}) + "\n", encoding="utf-8")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "leak.json").write_text(json.dumps({"x": BARCODE}), encoding="utf-8")
    (root / "linked.json").symlink_to(outside / "leak.json")
    (root / "linkdir").symlink_to(outside, target_is_directory=True)
    result = _scan(root)
    assert {(h["file"], h["pointer"], h["kind"]) for h in result["identifier_hits"]} == {
        ("config.yaml", "/data/ref", "GDC_UUID"),
        ("log.jsonl", "/1/b", "TCGA_BARCODE"),
    }
    assert result["files_scanned"] == 5  # checkpoint.json, run_manifest.json, REPORT.md, config.yaml, log.jsonl


def test_scan_run_dir_ignores_empty_ids_and_rejects_missing_dir(tmp_path):
    from wsi_ai.evaluation.cv_analysis import scan_run_dir

    root = _clean_run_dir(tmp_path / "run")
    assert scan_run_dir(root, test_slide_ids=["", ""], test_patient_keys=[""])["clean"] is True
    with pytest.raises(ValueError):
        scan_run_dir(tmp_path / "absent")
    broken = tmp_path / "run" / "broken.json"
    broken.write_text("{not json " + BARCODE, encoding="utf-8")
    assert [h["kind"] for h in scan_run_dir(root)["identifier_hits"]] == ["TCGA_BARCODE"]


# ---------------------------------------------------------------------------
# 07-15: REPORT.md wording, labels and the torch-free import list
# ---------------------------------------------------------------------------

REPORT_ANALYSIS = {"n_boot": 10000, "bootstrap_seed": 1337, "probe_permutations": 10}


def _report_inputs(*, n_boot: int = 50):
    """Summary, temperature and bias JSON built from synthetic OOF rows through the production functions."""
    from types import SimpleNamespace

    rows = _oof_rows()
    summary = summarize_cv(
        rows, class_names=CLASS_NAMES, ratio=0.25, label=MODEL_SELECTION_LABEL,
        unit_reports=[{"best_epoch": 10 + i, "stopped_early": i % 4 == 0} for i in range(15)],
        n_boot=n_boot,
    )
    temperature, _ = fit_and_crossfit_temperature(rows)
    rng = np.random.default_rng(5)
    slides = [f"slide_{i:016x}" for i in range(N_SLIDES)]
    metadata = {
        sid: {
            "site_id": f"site{i % 4}", "mpp_x": 0.25, "mag_class": "20x" if i % 5 == 0 else "40x",
            "scanner_id": f"SCN-{i % 3}", "compression": "JPEG", "scan_year": 2010 + i % 3, "missing": {},
        }
        for i, sid in enumerate(slides)
    }
    features = {sid: rng.normal(size=8) + (i % 4) for i, sid in enumerate(slides)}
    keys = {sid: patient_key("tcga_nsclc_luad_lusc_v1", f"patient-{i}") for i, sid in enumerate(slides)}
    labels = {sid: i % 2 for i, sid in enumerate(slides)}
    folds = []
    for repeat in range(2):
        for fold in range(3):
            val = [s for i, s in enumerate(slides) if metadata[s]["site_id"] == f"site{fold}" or (fold == 2 and i % 4 == 3)]
            val_sites = {metadata[s]["site_id"] for s in val}
            train = [s for s in slides if metadata[s]["site_id"] not in val_sites]
            folds.append(SimpleNamespace(repeat=repeat, fold=fold, train=train[:-2], inner_val=train[-2:], val=val))
    baselines = confounder_baselines(folds, metadata, labels)
    strata_rows = [{**r, "probabilities": [r["probabilities"]["LUAD"], r["probabilities"]["LUSC"]]} for r in rows]
    strata = stratified_metrics(strata_rows, metadata)
    for stratum, block in strata.items():
        counts: dict[str, dict[str, int]] = {}
        for sid in slides:
            level = str(metadata[sid][stratum])
            counts.setdefault(level, {"LUAD": 0, "LUSC": 0})[CLASS_NAMES[labels[sid]]] += 1
        block["class_counts"] = counts
    bias = {
        "site_probe": site_probe(metadata, features, keys, n_permutations=5),
        "scanner_probe": scanner_probe(metadata, features, keys, n_permutations=5),
        "confounder_baselines": baselines,
        "strata": strata,
        "flags": list(baselines["flags"]),
    }
    return summary, temperature, bias


def _report(honesty: str, *, mean_auc: float | None = None, lr_selection=None) -> str:
    summary, temperature, bias = _report_inputs()
    if honesty == "SYNTHETIC-TESTED":
        summary["label"] = SYNTHETIC_BANNER
    if mean_auc is not None:
        summary["metrics"]["roc_auc"]["mean"] = mean_auc
    return render_report_md(
        summary, temperature, bias, {"analysis": REPORT_ANALYSIS, "test_access_count": 0},
        honesty_level=honesty, lr_selection=lr_selection,
    )


def test_summary_label_and_synthetic_banner():
    synthetic = _report("SYNTHETIC-TESTED")
    assert synthetic.splitlines()[0] == SYNTHETIC_BANNER == "SYNTHETIC FIXTURE — pipeline check only, not performance"
    assert "model-selection estimate" not in synthetic
    assert "Honesty level: SYNTHETIC-TESTED" in synthetic

    real = _report("TRAINED-ON-REAL", lr_selection={"chosen_lr": 1e-4})
    assert not real.startswith(SYNTHETIC_BANNER) and SYNTHETIC_BANNER not in real
    assert MODEL_SELECTION_LABEL == "model-selection estimate (site-preserved 5×3 CV on the development set)"
    assert MODEL_SELECTION_LABEL in real
    assert f"{N_SLIDES} patients, {N_SLIDES} slides" in real  # n patients and n slides
    assert CI_METHOD in real and "resampling unit" in real
    assert "Held-out test accessed 0 times" in real
    assert "Brier" in real and "(p - y)^2" in real  # headline calibration number and its convention (C-09)
    assert "at_bound" in real and TEMPERATURE_TRANSFER_NOTE in real
    assert "after, cross-fitted" in real.lower() and "in-sample for T" in real
    summary, temperature, bias = _report_inputs()
    assert bias["site_probe"]["interpretation"] in real  # printed as the module returned it (D-24)
    assert "Confounder-only baselines" in real and "Stratum mag_class" in real
    assert "0.85" in real and "(E:" in real and "DATASET §7.3" in real
    assert "patient-grouped" in real and "lr chosen on V0 repeat 0; its CV score is slightly optimistic" in real
    assert "Shortcut review required" not in real  # synthetic AUCs stay below 0.95
    for text in (synthetic, real):
        assert not re.search(r"\bbetter\b|outperform", text, re.IGNORECASE)
        assert text.endswith("\n")


def test_report_md_shortcut_section_strictly_above_095():
    assert "Shortcut review required" not in _report("TRAINED-ON-REAL", mean_auc=0.95)
    above = _report("TRAINED-ON-REAL", mean_auc=0.9501)
    assert "## Shortcut review required" in above
    assert "Scanner x class" in above and "Magnification x class" in above
    assert "Probes: " in above and "Strata: " in above
    synthetic = _report("SYNTHETIC-TESTED", mean_auc=0.99)
    assert "## Shortcut review required" in synthetic and "model-selection estimate" not in synthetic


def test_report_md_states_skipped_probes():
    """09-12: null probe entries (analyze_cv --skip-probes) are stated as not run, never read as a clean probe."""
    summary, temperature, bias = _report_inputs()
    bias["site_probe"] = bias["scanner_probe"] = None
    summary["metrics"]["roc_auc"]["mean"] = 0.97  # the shortcut section also reads the probes
    text = render_report_md(
        summary, temperature, bias, {"analysis": REPORT_ANALYSIS, "test_access_count": 0},
        honesty_level="TRAINED-ON-REAL",
    )
    assert "The site and scanner probes were not run for this variant." in text
    assert "Probes: not run for this variant." in text
    assert "Site probe:" not in text and "Scanner probe:" not in text
    assert "Confounder-only baselines" in text and "Stratum mag_class" in text


def test_report_md_has_no_paths_or_ids():
    for honesty in ("TRAINED-ON-REAL", "SYNTHETIC-TESTED"):
        text = _report(honesty, mean_auc=0.97, lr_selection={"chosen_lr": 1e-4})
        assert scan_public_payload(text, forbid_internal_ids=True) == []
        assert PATIENT_KEY.search(text) is None
        assert "slide_" not in text and "pat_" not in text


def test_modules_import_without_torch():
    modules = [
        "wsi_ai.evaluation.cv_analysis", "wsi_ai.evaluation.bias", "wsi_ai.evaluation.protocol",
        "wsi_ai.tasks.cv_freeze", "wsi_ai.datasets.cohort_batch", "wsi_ai.models.model_card",
        "wsi_ai.inference.results",
    ]
    code = (
        "import importlib, sys\n"
        f"for name in {modules!r}:\n"
        "    importlib.import_module(name)\n"
        "assert 'torch' not in sys.modules, 'torch imported'\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
