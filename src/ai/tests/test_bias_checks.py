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
    load_acquisition_metadata,
    mean_pooled_features,
    site_probe,
)
from wsi_ai.features.feature_store import FEATURE_MANIFEST, features_root
from wsi_ai.tasks.labels import LabeledDataset, LabeledSample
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
