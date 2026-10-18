"""Bias checks (BAS-03, D-23..D-26) on SYNTHETIC data.

The planted-signal and null tests show the probes detect an injected acquisition offset and stay near
chance on noise; they are NOT evidence about the real cohort or about model performance.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from test_training_runner import write_cache

from wsi_ai.evaluation.bias import (
    confounder_baselines,
    load_acquisition_metadata,
    mean_pooled_features,
    scanner_probe,
    site_probe,
    stratified_metrics,
)
from wsi_ai.features.feature_store import FEATURE_MANIFEST, features_root
from wsi_ai.tasks.labels import LabeledDataset, LabeledSample
from wsi_ai.tasks.splits import CVFold
from wsi_ai.tasks.task_config import TaskConfig

TASK = TaskConfig(task_id="synthetic_task", task_name="Synthetic", label_mapping={"neg": 0, "pos": 1})


def sid(i: int) -> str:
    return f"slide_{i:016x}"


def make_dataset(n: int, *, sites=None, extra=None) -> LabeledDataset:
    samples = []
    for i in range(n):
        samples.append(
            LabeledSample(
                slide_id=sid(i), slide_ref=f"synthetic/s{i}.tif", class_label="neg" if i % 2 == 0 else "pos",
                label_index=i % 2, patient_id=f"P{i}", site_id=None if sites is None else sites[i],
                extra={} if extra is None else dict(extra.get(i, {})),
            )
        )
    return LabeledDataset(task=TASK, samples=samples, source_name="synthetic", sha256="0" * 64)


def write_qc(path: Path, rows: list[dict[str, str]], columns: list[str]) -> Path:
    lines = [",".join(columns)] + [",".join(r.get(c, "") for c in columns) for r in rows]
    path.write_text("\n".join(lines) + "\n")
    return path


# ---------------------------------------------------------------------------
# Task 1: acquisition metadata, mean pooling, site probe
# ---------------------------------------------------------------------------


def test_acquisition_metadata_from_slides_qc_mismatch_warns(tmp_path):
    n = 5
    dataset = make_dataset(
        n,
        sites=["s_a", "s_a", "s_b", "s_b", None],
        extra={i: {"mag_class": "40x", "compression": "J2K"} for i in range(n)},
    )
    columns = ["patient_id", "slide_id", "mpp_x", "mag_class", "compression", "scan_year"]
    rows = []
    for i in range(n):
        rows.append({
            "patient_id": f"TCGA-XX-{i:04d}", "slide_id": sid(i), "mpp_x": "0.2325",
            # slides 1 and 3 disagree with the label CSV extra on mag_class
            "mag_class": "20x" if i in (1, 3) else "40x", "compression": "J2K",
            "scan_year": "" if i == 2 else "2010",
        })
    qc = write_qc(tmp_path / "slides_qc.csv", rows, columns)

    with pytest.warns(UserWarning) as record:
        meta = load_acquisition_metadata(dataset, qc)
    messages = [str(w.message) for w in record]
    assert any("2" in m for m in messages)
    for m in messages:
        assert "slide_" not in m and "TCGA" not in m and "P1" not in m

    assert set(meta) == {sid(i) for i in range(n)}
    first = meta[sid(0)]
    assert first["site_id"] == "s_a" and first["mpp_x"] == pytest.approx(0.2325)
    assert first["scan_year"] == 2010 and isinstance(first["scan_year"], int)
    # the QC table has no scanner_id column
    assert first["scanner_id"] is None
    assert first["missing"]["scanner_id"] == "absent in slides_qc.csv"
    assert meta[sid(2)]["scan_year"] is None and meta[sid(2)]["missing"]["scan_year"] == "empty in slides_qc.csv"
    assert meta[sid(4)]["site_id"] is None and "site_id" in meta[sid(4)]["missing"]


def test_acquisition_metadata_without_qc_csv_is_all_missing():
    meta = load_acquisition_metadata(make_dataset(2, sites=["a", "b"]), None)
    for entry in meta.values():
        assert entry["mag_class"] is None and entry["missing"]["mag_class"] == "no slides_qc.csv given"


def test_mean_pooled_features_reads_pinned_cache(tmp_path):
    rng = np.random.default_rng(0)
    processed = tmp_path / "processed"
    slide = sid(1)
    # two caches for the same slide: different encoders give different feature_ids
    pinned = write_cache(processed, slide, 0, rng, encoder_id="enc_a", dim=8, n=20)
    other = write_cache(processed, slide, 1, rng, encoder_id="enc_b", dim=8, n=20)
    assert pinned != other
    from wsi_ai.features.feature_store import open_feature_cache

    expected = open_feature_cache(features_root(processed, slide) / pinned).load_embeddings().astype(np.float64).mean(0)
    other_mean = open_feature_cache(features_root(processed, slide) / other).load_embeddings().astype(np.float64).mean(0)
    assert not np.allclose(expected, other_mean)

    ids, matrix = mean_pooled_features(processed, {slide: pinned})
    assert ids == [slide] and matrix.dtype == np.float64 and matrix.shape == (1, 8)
    np.testing.assert_allclose(matrix[0], expected)
    assert (features_root(processed, slide) / pinned / FEATURE_MANIFEST).is_file()


def test_mean_pooled_features_concatenates_parts(tmp_path):
    """09-12 (DR-08): a sequence of ids pools each part and concatenates the means in the given order."""
    from wsi_ai.features.feature_store import open_feature_cache

    rng = np.random.default_rng(3)
    processed = tmp_path / "processed"
    ids: dict[str, list[str]] = {}
    expected: dict[str, np.ndarray] = {}
    for i in (1, 2):
        slide = sid(i)
        cnn = write_cache(processed, slide, 0, rng, encoder_id="enc_cnn", dim=4, n=20 + i)
        transformer = write_cache(processed, slide, 1, rng, encoder_id="enc_tr", dim=3, n=25 + i)
        ids[slide] = [cnn, transformer]
        parts = [
            open_feature_cache(features_root(processed, slide) / fid).load_embeddings().astype(np.float64).mean(0)
            for fid in (cnn, transformer)
        ]
        expected[slide] = np.concatenate(parts)
    slide_ids, matrix = mean_pooled_features(processed, ids)
    assert slide_ids == [sid(1), sid(2)]
    assert matrix.dtype == np.float64 and matrix.shape == (2, 7)
    for row, slide in zip(matrix, slide_ids):
        np.testing.assert_allclose(row, expected[slide])
    reversed_ids = {slide: list(reversed(fids)) for slide, fids in ids.items()}
    _, flipped = mean_pooled_features(processed, reversed_ids)
    assert flipped.shape == (2, 7) and not np.allclose(flipped, matrix)  # the order is the caller's order
    np.testing.assert_allclose(flipped[0], np.concatenate([expected[sid(1)][4:], expected[sid(1)][:4]]))


def test_mean_pooled_single_id_unchanged(tmp_path):
    """A string id (and a one-element sequence) gives the single-cache result of the Phase 7 call."""
    from wsi_ai.features.feature_store import open_feature_cache

    rng = np.random.default_rng(4)
    processed = tmp_path / "processed"
    fids = {sid(i): write_cache(processed, sid(i), i, rng, encoder_id="enc_a", dim=5, n=20) for i in range(3)}
    slide_ids, matrix = mean_pooled_features(processed, fids)
    assert slide_ids == sorted(fids) and matrix.shape == (3, 5)
    for row, slide in zip(matrix, slide_ids):
        expected = open_feature_cache(features_root(processed, slide) / fids[slide]).load_embeddings()
        np.testing.assert_array_equal(row, expected.astype(np.float64).mean(axis=0))
    _, as_lists = mean_pooled_features(processed, {slide: [fid] for slide, fid in fids.items()})
    np.testing.assert_array_equal(as_lists, matrix)
    assert mean_pooled_features(processed, {}) [0] == []


def _cohort(tmp_path, n_sites: int, per_site: int, *, planted: bool, seed: int = 0, dim: int = 6):
    """Caches for ``n_sites * per_site`` slides, one patient per slide."""
    rng = np.random.default_rng(seed)
    processed = tmp_path / "processed"
    feature_ids, metadata, patient_keys = {}, {}, {}
    k = 0
    for site in range(n_sites):
        for _ in range(per_site):
            slide = sid(k)
            n_patches = int(rng.integers(20, 30))
            # planted: a per-site offset in its own column; null: every slide gets the same (site 0) shape
            feature_ids[slide] = write_cache(processed, slide, site if planted else 0, rng,
                                             encoder_id="enc_a", dim=dim, n=n_patches)
            metadata[slide] = {"site_id": f"site_{site}"}
            patient_keys[slide] = f"pat_{k:016x}"
            k += 1
    ids, matrix = mean_pooled_features(processed, feature_ids)
    return metadata, dict(zip(ids, matrix)), patient_keys


def test_site_probe_detects_planted_site_offset(tmp_path):
    metadata, features, patients = _cohort(tmp_path, 6, 8, planted=True)
    result = site_probe(metadata, features, patients, n_permutations=50)
    assert result["chance"] == pytest.approx(1 / 6)
    assert result["balanced_accuracy"] >= 0.8
    assert result["p_value"] < 0.05
    assert result["method"] == "leave_one_patient_out"
    assert result["majority_baseline"] < result["top1_accuracy"]
    assert result["identifiable"] is True
    assert "site is identifiable from features" in result["interpretation"]
    assert result["permutation_seed"] == 1337 and result["n_permutations"] == 50


def test_site_probe_null_near_chance(tmp_path):
    metadata, features, patients = _cohort(tmp_path, 6, 8, planted=False, seed=1)
    result = site_probe(metadata, features, patients, n_permutations=50)
    assert abs(result["balanced_accuracy"] - result["chance"]) <= 0.15
    assert result["p_value"] >= 0.05
    assert result["identifiable"] is False
    assert "not shown" in result["interpretation"]


def test_site_probe_is_deterministic_and_falls_back_to_kfold_on_time_budget(tmp_path):
    metadata, features, patients = _cohort(tmp_path, 3, 6, planted=True, seed=2)
    a = site_probe(metadata, features, patients, n_permutations=10)
    b = site_probe(metadata, features, patients, n_permutations=10)
    for key in ("balanced_accuracy", "top1_accuracy", "p_value", "null_balanced_accuracy_mean"):
        assert a[key] == b[key]
    slow = site_probe(metadata, features, patients, n_permutations=10, max_minutes=0.0)
    assert slow["method"] == "5fold_group_stratified_cv"
    assert "exceeds" in slow["method_reason"]
    assert slow["balanced_accuracy"] is not None


def test_site_probe_fewer_than_two_levels_is_undefined():
    metadata = {sid(i): {"site_id": "only"} for i in range(4)}
    features = {sid(i): np.arange(4.0) + i for i in range(4)}
    patients = {sid(i): f"pat_{i}" for i in range(4)}
    result = site_probe(metadata, features, patients)
    assert result["balanced_accuracy"] is None and result["reason"] == "fewer than 2 levels"
    assert result["identifiable"] is False


def test_bias_imports_without_torch():
    code = (
        "import sys, wsi_ai.evaluation.bias;"
        "assert 'torch' not in sys.modules, 'torch imported';"
        "assert 'scipy' not in sys.modules, 'scipy imported at module import'"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr


# ---------------------------------------------------------------------------
# Task 2: scanner probe and confounder-only baselines (D-25)
# ---------------------------------------------------------------------------


def test_scanner_probe_other_and_missing_levels():
    rng = np.random.default_rng(3)
    scanners = ["scan_a"] * 8 + ["scan_b"] * 8 + ["scan_c"] + ["scan_d"] + [None] * 3
    n = len(scanners)
    metadata = {sid(i): {"scanner_id": scanners[i]} for i in range(n)}
    features = {sid(i): rng.normal(size=6) for i in range(n)}
    patients = {sid(i): f"pat_{i:016x}" for i in range(n)}
    result = scanner_probe(metadata, features, patients, n_permutations=5)
    assert result["level_counts"] == {"missing": 3, "other": 2, "scan_a": 8, "scan_b": 8}
    assert result["n_levels"] == 4 and result["n_levels_merged_into_other"] == 2
    assert result["chance"] == pytest.approx(0.25)
    assert result["n_permutations"] == 5 and result["p_value"] is not None


def _site_folds(labels: dict[str, int], sites: dict[str, str], n_folds: int = 4) -> list[CVFold]:
    """Site-preserved folds: every site is in exactly one val fold and never in that fold's train."""
    site_list = sorted(set(sites.values()))
    folds = []
    for f in range(n_folds):
        val_sites = {s for i, s in enumerate(site_list) if i % n_folds == f}
        val = tuple(sorted(x for x in labels if sites[x] in val_sites))
        rest = sorted(x for x in labels if sites[x] not in val_sites)
        folds.append(CVFold(repeat=0, fold=f, unit_seed=1, fold_source="assigned",
                            train=tuple(rest[2:]), inner_val=tuple(rest[:2]), val=val))
    return folds


def _confounder_world(aligned: bool, seed: int = 4):
    rng = np.random.default_rng(seed)
    n_sites, per_site = 12, 4
    labels, sites, metadata = {}, {}, {}
    for k in range(n_sites * per_site):
        slide = sid(k)
        label = int(rng.integers(0, 2))
        labels[slide] = label
        sites[slide] = f"site_{k // per_site}"
        metadata[slide] = {
            "site_id": sites[slide],
            "mag_class": ("40x" if label else "20x") if aligned else ("40x" if rng.random() < 0.5 else "20x"),
            "compression": "J2K" if rng.random() < 0.5 else "JPEG",
            "scanner_id": None if k % 7 == 0 else f"scan_{k % 3}",
            "scan_year": None if k % 7 == 0 else 2008 + k % 3,
        }
    return labels, sites, metadata


def test_site_confounder_baseline_half_per_fold():
    labels, sites, metadata = _confounder_world(aligned=False)
    folds = _site_folds(labels, sites)
    result = confounder_baselines(folds, metadata, labels)
    per_fold = result["factors"]["site_id"]["per_fold"]
    assert len(per_fold) == 4
    for row in per_fold:
        assert row["auc"] is None or row["auc"] == 0.5
    assert result["per_fold_site_auc_ok"] is True
    # the pooled value is reported without assertion
    assert "auc" in result["factors"]["site_id"]["pooled"]["rep_0"]
    assert set(result["factors"]) == {"scanner_id", "mag_class", "compression", "scan_year", "site_id"}
    # the missing scanner level stays explicit
    assert result["factors"]["scanner_id"]["missing_level"]["n_slides_in_val"] > 0


def test_site_confounder_baseline_raises_when_a_site_leaks():
    """Val sites that also occur in outer-train (a site leak) give a non-0.5 site baseline: refuse."""
    labels = {sid(0): 1, sid(1): 1, sid(2): 0, sid(3): 0, sid(4): 1, sid(5): 0}
    sites = {sid(0): "A", sid(1): "A", sid(2): "B", sid(3): "B", sid(4): "A", sid(5): "B"}
    metadata = {k: {"site_id": v} for k, v in sites.items()}
    leaky = CVFold(repeat=0, fold=0, unit_seed=1, fold_source="assigned",
                   train=(sid(0), sid(2)), inner_val=(sid(1), sid(3)), val=(sid(4), sid(5)))
    with pytest.raises(ValueError, match="site baseline is not 0.5"):
        confounder_baselines([leaky], metadata, labels, factors=("site_id",))


def test_confounder_baselines_keyword():
    """09-15 (DR-04): a patient-grouped fold set (sites shared between val and train) has a non-0.5 site baseline.

    By default it is a site leak and raises; with ``require_site_preserved=False`` the baseline is reported with
    ``per_fold_site_auc_ok`` still computed (False) and ``site_preserved_required`` False.
    """
    labels = {sid(0): 1, sid(1): 1, sid(2): 0, sid(3): 0, sid(4): 1, sid(5): 0}
    sites = {sid(0): "A", sid(1): "A", sid(2): "B", sid(3): "B", sid(4): "A", sid(5): "B"}
    metadata = {k: {"site_id": v} for k, v in sites.items()}
    patient_grouped = CVFold(repeat=0, fold=0, unit_seed=1, fold_source="assigned",
                             train=(sid(0), sid(2)), inner_val=(sid(1), sid(3)), val=(sid(4), sid(5)))
    with pytest.raises(ValueError, match="site baseline is not 0.5"):
        confounder_baselines([patient_grouped], metadata, labels, factors=("site_id",))
    with pytest.raises(ValueError, match="site baseline is not 0.5"):
        confounder_baselines([patient_grouped], metadata, labels, factors=("site_id",), require_site_preserved=True)

    result = confounder_baselines(
        [patient_grouped], metadata, labels, factors=("site_id",), require_site_preserved=False
    )
    assert result["per_fold_site_auc_ok"] is False
    assert result["site_preserved_required"] is False
    (row,) = result["factors"]["site_id"]["per_fold"]
    assert row["auc"] is not None and row["auc"] != 0.5  # the site-only baseline is reported, not hidden
    assert "auc" in result["factors"]["site_id"]["pooled"]["rep_0"]

    # the default result records that the site-preserved assertion applied
    labels2, sites2, metadata2 = _confounder_world(aligned=False)
    default = confounder_baselines(_site_folds(labels2, sites2), metadata2, labels2)
    assert default["site_preserved_required"] is True and default["per_fold_site_auc_ok"] is True


def test_confounder_baseline_flags_planted_confounder():
    labels, sites, metadata = _confounder_world(aligned=True)
    result = confounder_baselines(_site_folds(labels, sites), metadata, labels)
    assert result["factors"]["mag_class"]["pooled"]["rep_0"]["auc"] > 0.60
    assert any(f.startswith("mag_class:") and "> 0.60" in f for f in result["flags"])
    assert result["per_fold_site_auc_ok"] is True


# ---------------------------------------------------------------------------
# Task 3: stratified OOF metrics with Wilson CIs (D-26)
# ---------------------------------------------------------------------------


def _oof(slide: int, repeat: int, true_index: int, p_pos: float) -> dict:
    return {"repeat": repeat, "fold": 0, "slide_id": sid(slide), "true_index": true_index,
            "probabilities": [1.0 - p_pos, p_pos]}


def test_stratified_metrics_single_class_undefined_reason():
    # level "40x": both classes; level "20x": only class 1 (all correct); one slide has no QC mag_class
    metadata = {
        sid(0): {"mag_class": "40x"}, sid(1): {"mag_class": "40x"}, sid(2): {"mag_class": "40x"},
        sid(3): {"mag_class": "20x"}, sid(4): {"mag_class": "20x"}, sid(5): {"mag_class": None},
    }
    rows = [
        _oof(0, 0, 1, 0.9), _oof(1, 0, 0, 0.2), _oof(2, 0, 1, 0.4),
        _oof(3, 0, 1, 0.8), _oof(4, 0, 1, 0.7), _oof(5, 0, 0, 0.1),
    ]
    result = stratified_metrics(rows, metadata, strata=("mag_class",))
    block = result["mag_class"]["rep_0"]
    assert list(block) == ["20x", "40x", "missing"]  # levels sorted, missing is its own level
    single = block["20x"]
    assert single["n"] == 2 and single["n_correct"] == 2 and single["accuracy"] == 1.0
    lo, hi = single["accuracy_ci95"]
    assert 0.0 < lo < 1.0 and hi == pytest.approx(1.0)
    assert single["roc_auc"] is None and single["roc_auc_reason"] == "single class in stratum"
    both = block["40x"]
    assert both["n"] == 3 and both["n_correct"] == 2
    assert both["roc_auc"] == pytest.approx(1.0) and both["roc_auc_reason"] is None  # 0.9, 0.4 > 0.2
    assert result["mag_class"]["single_level"] is False


def test_stratified_metrics_single_level_stratum():
    metadata = {sid(i): {"mag_class": "40x", "site_id": f"s{i % 2}"} for i in range(4)}
    rows = [_oof(i, r, i % 2, 0.8 if i % 2 else 0.2) for r in (0, 1) for i in range(4)]
    result = stratified_metrics(rows, metadata, strata=("mag_class", "site_id"))
    assert result["mag_class"]["single_level"] is True
    assert list(result["mag_class"]["rep_0"]) == ["40x"]
    assert result["site_id"]["single_level"] is False
    # keyed per repeat, all repeats present
    assert {"rep_0", "rep_1"} <= set(result["mag_class"])
    assert result["mag_class"]["rep_1"]["40x"]["roc_auc"] == pytest.approx(1.0)
