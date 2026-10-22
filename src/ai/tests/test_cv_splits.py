"""CV split tests; the pin is written before any edit to wsi_ai.tasks - 05-05/05-01.

The pin guards ``make_split`` against the Generator-stream drift that a CV refactor could
introduce. It is a regression pin for assignments only: no bootstrap or CI values are pinned.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import subprocess
import sys

import numpy as np
import pytest
import wsi_ai.tasks.splits as cv_splits
from wsi_ai.slide_identity import compute_slide_id
from wsi_ai.tasks.labels import load_labeled_dataset, patient_key
from wsi_ai.tasks.splits import (
    CrossValidationSplit,
    CVConfig,
    CVFold,
    CVSplitError,
    OuterFold,
    PatientLeakageError,
    RefitSplit,
    SplitConfig,
    assert_cv_leakage_free,
    cv_split_canonical_bytes,
    load_cv_split,
    make_cv_split,
    make_split,
    write_cv_split,
)
from wsi_ai.tasks.splits import test_set_sha256 as set_sha256
from wsi_ai.tasks.task_config import TaskConfig

# sha256 of the sorted-key JSON of the train/val/test slide-id lists for the 40-patient
# synthetic cohort below with SplitConfig(seed=5). Recorded on unmodified code.
MAKE_SPLIT_SEED5_SHA256 = "7642a14911e09730c8650c4074f75c623d2f8a0f39384eb47c29fea17fc20534"


def _forty_patient_dataset(tmp_path):
    task = TaskConfig(task_id="synthetic_task", task_name="Synthetic", label_mapping={"neg": 0, "pos": 1})
    rows = ["slide_id,slide_ref,patient_id,class_label"]
    for p in range(40):
        label = p % 2
        for s in range(2 if p % 5 == 0 else 1):
            ref = f"synthetic/p{p}_s{s}.tif"
            rows.append(f"{compute_slide_id(ref)},{ref},P{p},{task.class_names[label]}")
    csv = tmp_path / "labels.csv"
    csv.write_text("\n".join(rows) + "\n")
    return load_labeled_dataset(csv, task)


def test_make_split_assignments_pinned(tmp_path):
    ds = _forty_patient_dataset(tmp_path)
    split = make_split(ds, SplitConfig(seed=5))
    payload = json.dumps(
        {"train": list(split.train), "val": list(split.val), "test": list(split.test)},
        sort_keys=True,
    )
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    assert digest == MAKE_SPLIT_SEED5_SHA256, (
        f"make_split assignments drifted (numpy {np.__version__}): {digest}"
    )


# ---------------------------------------------------------------------------
# Synthetic cohorts (synthetic ids only; no real patient data)
# ---------------------------------------------------------------------------

CLASSES = ("LUAD", "LUSC")


def _task() -> TaskConfig:
    return TaskConfig(task_id="synthetic_task", task_name="Synthetic", label_mapping={"LUAD": 0, "LUSC": 1})


def _write_dataset(tmp_path, rows, name="labels.csv"):
    """rows: dicts with patient_id, class_label and optional site_id/split/fold/<extra>, 'slides' (default 1)."""
    base = ["slide_id", "slide_ref", "patient_id", "class_label"]
    extra_cols: list[str] = []
    for row in rows:
        for key in row:
            if key not in base and key != "slides" and key not in extra_cols:
                extra_cols.append(key)
    header = base + extra_cols
    lines = [",".join(header)]
    for row in rows:
        for n in range(row.get("slides", 1)):
            ref = f"synthetic/{row['patient_id']}_s{n}.tif"
            cells = [compute_slide_id(ref), ref, row["patient_id"], row["class_label"]]
            cells += [str(row.get(c, "")) for c in extra_cols]
            lines.append(",".join(cells))
    path = tmp_path / name
    path.write_text("\n".join(lines) + "\n")
    return path


def _load(tmp_path, rows, name="labels.csv"):
    return load_labeled_dataset(_write_dataset(tmp_path, rows, name), _task())


def _patient_rows(n_dev=36, n_test=8):
    """Patient-only cohort (no sites): n_dev dev patients per class plus n_test predefined test patients."""
    rows = []
    for cls in CLASSES:
        for i in range(n_dev):
            rows.append(
                {
                    "patient_id": f"SYNPAT-{cls}{i:03d}",
                    "class_label": cls,
                    "split": "train",
                    "slides": 2 if i % 5 == 0 else 1,
                }
            )
        for i in range(n_test):
            rows.append(
                {"patient_id": f"SYNPAT-{cls}T{i:02d}", "class_label": cls, "split": "test", "slides": 1}
            )
    return rows


@pytest.fixture
def patient_ds(tmp_path):
    return _load(tmp_path, _patient_rows())


def _all_keys(value):
    if isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from _all_keys(v)
    elif isinstance(value, list):
        for v in value:
            yield from _all_keys(v)


# ---------------------------------------------------------------------------
# Task 1: patient-grouped CV end to end
# ---------------------------------------------------------------------------


def test_patient_grouped_5x3_every_dev_slide_val_once(patient_ds):
    split = make_cv_split(patient_ds, CVConfig(grouping="patient", test_strategy="predefined"))
    assert len(split.folds) == 15
    test = set(split.test)
    assert test and all(patient_ds.by_slide_id()[s].split == "test" for s in test)
    dev = sorted({s.slide_id for s in patient_ds.samples} - test)
    for r in range(3):
        val_ids = [sid for f in split.repeat(r) for sid in f.val]
        assert sorted(val_ids) == dev
        assert len(val_ids) == len(set(val_ids))
        for f in split.repeat(r):
            counts = patient_ds.class_counts(list(f.val))
            assert all(counts[c] > 0 for c in CLASSES)


def test_inner_split_patient_grouped_subset_of_outer_train(patient_ds):
    split = make_cv_split(patient_ds, CVConfig(grouping="patient"))
    by_id = patient_ds.by_slide_id()

    def patients(ids):
        return {by_id[s].patient_id for s in ids}

    for f in split.folds:
        outer = set(f.train) | set(f.inner_val)
        assert outer.isdisjoint(f.val)
        assert set(f.inner_val) <= outer
        assert patients(f.inner_val).isdisjoint(patients(f.train))
        for cls in CLASSES:
            n_train_patients = len({by_id[s].patient_id for s in outer if by_id[s].class_label == cls})
            if n_train_patients >= 3:
                assert any(by_id[s].class_label == cls for s in f.inner_val)


def test_seeds_repeat_and_unit_rule(patient_ds):
    split = make_cv_split(patient_ds, CVConfig(grouping="patient"))
    doc = split.to_dict(patient_ds)
    assert [rep["seed"] for rep in doc["repeats"]] == [1337, 1338, 1339]
    assert [(f.repeat, f.fold) for f in split.folds] == [(r, k) for r in range(3) for k in range(5)]
    assert [f.unit_seed for f in split.folds] == [1337 + 100 * r + k for r in range(3) for k in range(5)]
    assert split.refit.seed == 1337
    assert {f.fold_source for f in split.folds} == {"assigned"}
    # different repeat seeds really give different assignments
    assert [f.val for f in split.repeat(0)] != [f.val for f in split.repeat(1)]


def test_deterministic_same_config_same_split(patient_ds):
    cfg = CVConfig(grouping="patient")
    a = make_cv_split(patient_ds, cfg)
    b = make_cv_split(patient_ds, cfg)
    assert a.folds == b.folds and a.test == b.test and a.refit == b.refit
    assert a.test == tuple(sorted(a.test))
    assert a.refit.train == tuple(sorted(a.refit.train))
    assert a.refit.inner_val == tuple(sorted(a.refit.inner_val))
    for f in a.folds:
        for ids in (f.train, f.inner_val, f.val):
            assert ids == tuple(sorted(ids))
    assert cv_split_canonical_bytes(a, patient_ds) == cv_split_canonical_bytes(b, patient_ds)


def test_predefined_without_test_rows_raises(tmp_path):
    rows = [r for r in _patient_rows() if r["split"] != "test"]
    ds = _load(tmp_path, rows)
    with pytest.raises(CVSplitError, match="split == 'test'"):
        make_cv_split(ds, CVConfig(grouping="patient", test_strategy="predefined"))


def test_cv_split_json_canonical_and_test_identity(patient_ds, tmp_path):
    split = make_cv_split(patient_ds, CVConfig(grouping="patient"))
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    sha_a = write_cv_split(a, split, patient_ds)
    sha_b = write_cv_split(b, split, patient_ds)
    assert a.read_bytes() == b.read_bytes()
    assert sha_a == sha_b == hashlib.sha256(a.read_bytes()).hexdigest()
    sidecar = tmp_path / "a.json.sha256"
    assert sidecar.read_bytes() == f"{sha_a}  a.json\n".encode()
    assert cv_split_canonical_bytes(split, patient_ds) == a.read_bytes()

    text = a.read_text(encoding="ascii")
    doc = json.loads(text)
    keys = set(_all_keys(doc))
    assert not any(k.endswith("_at") or k.startswith("created") for k in keys)
    assert doc["schema"] == "cv-split/1.0"
    assert doc["test"]["slide_ids_sha256"] == set_sha256(doc["test"]["slide_ids"]) == split.test_set_sha256
    assert doc["test"]["n_slides"] == len(split.test)
    assert doc["test"]["patient_keys"] and all(k.startswith("pat_") for k in doc["test"]["patient_keys"])
    for sample in patient_ds.samples:
        assert sample.patient_id not in text

    leaky = tmp_path / "c.json"
    with pytest.raises(CVSplitError, match="raw patient id"):
        write_cv_split(leaky, split, patient_ds, extra={"note": f"from {patient_ds.samples[0].patient_id}.svs"})
    assert not leaky.exists()


def test_write_refuses_overwrite_and_load_verifies_dataset_sha(patient_ds, tmp_path):
    split = make_cv_split(patient_ds, CVConfig(grouping="patient"))
    path = tmp_path / "cv_split.json"
    write_cv_split(path, split, patient_ds)
    with pytest.raises(FileExistsError):
        write_cv_split(path, split, patient_ds)
    write_cv_split(path, split, patient_ds, overwrite=True)

    loaded = load_cv_split(path, patient_ds)
    assert loaded.folds == split.folds and loaded.test == split.test and loaded.refit == split.refit
    assert loaded.test_set_sha256 == split.test_set_sha256

    other_dir = tmp_path / "other"
    other_dir.mkdir()
    other = _load(other_dir, _patient_rows(n_dev=37))
    assert other.sha256 != patient_ds.sha256
    with pytest.raises(CVSplitError, match="dataset"):
        load_cv_split(path, other)

    doc = json.loads(path.read_text(encoding="ascii"))
    doc["test"]["slide_ids"] = doc["test"]["slide_ids"][1:]
    edited = tmp_path / "edited.json"
    edited.write_text(json.dumps(doc), encoding="ascii")
    with pytest.raises(CVSplitError, match="held-out"):
        load_cv_split(edited, patient_ds)


def test_cv_split_bytes_have_no_crlf_and_end_with_newline(patient_ds):
    split = make_cv_split(patient_ds, CVConfig(grouping="patient"))
    data = cv_split_canonical_bytes(split, patient_ds)
    assert b"\r" not in data
    assert data.endswith(b"\n") and not data.endswith(b"\n\n")
    data.decode("ascii")


def test_no_mappingproxy_class_level_defaults():
    checked = 0
    for cls in (CrossValidationSplit, CVFold, OuterFold, RefitSplit, CVConfig):
        for f in dataclasses.fields(cls):
            if "Mapping" in str(f.type):
                checked += 1
                assert f.default is dataclasses.MISSING, f"{cls.__name__}.{f.name} has a class-level default"
                assert f.default_factory is not dataclasses.MISSING
    assert checked >= 1


# ---------------------------------------------------------------------------
# Task 2: site grouping, fold columns, stratified test carve-out, coverage, tolerances
# ---------------------------------------------------------------------------


def _site_rows(n_dev=12, n_test=1, per_class=5, with_fold=False, fold_r1=False):
    """Phase 6-shaped cohort: n_dev dev sites + n_test whole test sites, per_class patients per class per site."""
    rows = []
    for i in range(n_dev):
        site = f"S{i:02d}"
        for cls in CLASSES:
            for p in range(per_class):
                row = {
                    "patient_id": f"SYNPAT-{site}-{cls}{p}",
                    "class_label": cls,
                    "site_id": site,
                    "split": "train",
                }
                if with_fold:
                    row["fold"] = i % 5
                if fold_r1:
                    row["fold_r1"] = (i * 2 + 1) % 5
                rows.append(row)
    for j in range(n_test):
        site = f"T{j:02d}"
        for cls in CLASSES:
            for p in range(per_class):
                rows.append(
                    {
                        "patient_id": f"SYNPAT-{site}-{cls}{p}",
                        "class_label": cls,
                        "site_id": site,
                        "split": "test",
                    }
                )
    return rows


def _sites_of(ds, ids):
    by_id = ds.by_slide_id()
    return {by_id[s].site_id for s in ids}


def _patients_of(ds, ids):
    by_id = ds.by_slide_id()
    return {by_id[s].patient_id for s in ids}


def test_site_grouped_no_site_or_patient_leakage(tmp_path):
    ds = _load(tmp_path, _site_rows())
    split = make_cv_split(ds, CVConfig(grouping="site"))
    assert len(split.folds) == 15
    assert _sites_of(ds, split.test) == {"T00"}
    for f in split.folds:
        train_side = set(f.train) | set(f.inner_val)
        assert _sites_of(ds, train_side).isdisjoint(_sites_of(ds, f.val))
        assert _sites_of(ds, train_side).isdisjoint(_sites_of(ds, split.test))
        assert _sites_of(ds, f.val).isdisjoint(_sites_of(ds, split.test))
        assert _patients_of(ds, train_side).isdisjoint(_patients_of(ds, f.val))
        assert _patients_of(ds, train_side).isdisjoint(_patients_of(ds, split.test))
        assert _patients_of(ds, f.inner_val).isdisjoint(_patients_of(ds, f.train))


def test_site_assignment_never_empty_and_balanced(tmp_path):
    expected = {12: [20, 20, 20, 30, 30], 15: [30] * 5, 23: [40, 40, 50, 50, 50]}
    for n_sites, want in expected.items():
        ds = _load(tmp_path, _site_rows(n_dev=n_sites), name=f"sites{n_sites}.csv")
        split = make_cv_split(ds, CVConfig(grouping="site", n_repeats=1))
        folds = split.repeat(0)
        assert sorted(len(f.val) for f in folds) == want
        assert all(len(f.val) > 0 for f in folds)
        for f in folds:
            counts = ds.class_counts(list(f.val))
            assert counts["LUAD"] == counts["LUSC"]


def test_size_tolerance_boundary_inclusive(tmp_path):
    ds = _load(tmp_path, _site_rows(n_dev=12))
    ok = make_cv_split(ds, CVConfig(grouping="site", n_repeats=1, fold_size_tolerance=0.25))
    assert sorted(len(f.val) for f in ok.repeat(0)) == [20, 20, 20, 30, 30]
    with pytest.raises(CVSplitError, match="size"):
        make_cv_split(ds, CVConfig(grouping="site", n_repeats=1, fold_size_tolerance=0.24))


def _missing_class_rows():
    rows = []
    for i in range(5):
        for p in range(4):
            rows.append(
                {"patient_id": f"SYNPAT-A{i}-{p}", "class_label": "LUAD", "site_id": f"S0{i}", "split": "train"}
            )
    for p in range(4):
        rows.append({"patient_id": f"SYNPAT-B-{p}", "class_label": "LUSC", "site_id": "S05", "split": "train"})
    for cls in CLASSES:
        for p in range(2):
            rows.append(
                {"patient_id": f"SYNPAT-T-{cls}{p}", "class_label": cls, "site_id": "T00", "split": "test"}
            )
    return rows


def test_missing_class_fails_by_default_and_warns_when_configured(tmp_path):
    ds = _load(tmp_path, _missing_class_rows())
    with pytest.raises(CVSplitError, match=r"repeat 0 fold \d.*LUSC") as err:
        make_cv_split(ds, CVConfig(grouping="site", n_repeats=1))
    assert "val" in str(err.value) and "LUAD" in str(err.value)

    split = make_cv_split(ds, CVConfig(grouping="site", n_repeats=1, on_missing_class="warn"))
    assert len(split.folds) == 5
    assert any("fold" in w and "LUSC" in w for w in split.warnings)


def test_balance_tolerances_raise(tmp_path):
    rows = [r for r in _site_rows(n_dev=15, n_test=1) if not (r["site_id"] in ("S00", "S01", "S02") and r["class_label"] == "LUSC")]
    skewed = _load(tmp_path, rows, name="skewed.csv")
    with pytest.raises(CVSplitError, match="balance"):
        make_cv_split(skewed, CVConfig(grouping="site", n_repeats=1, fold_class_balance_tolerance=0))

    balanced = _load(tmp_path, _site_rows(n_dev=15), name="balanced.csv")
    split = make_cv_split(
        balanced,
        CVConfig(grouping="site", n_repeats=1, fold_class_balance_tolerance=0, fold_size_tolerance=0.0),
    )
    assert [len(f.val) for f in split.repeat(0)] == [30] * 5


def test_stratified_group_test_carveout_disjoint(tmp_path):
    rows = _patient_rows(n_dev=40, n_test=0)
    ds = _load(tmp_path, rows)
    split = make_cv_split(ds, CVConfig(grouping="patient", test_strategy="stratified_group", test_fraction=0.2))
    test_patients = _patients_of(ds, split.test)
    dev_patients = _patients_of(ds, {s.slide_id for s in ds.samples} - set(split.test))
    assert test_patients and test_patients.isdisjoint(dev_patients)
    assert len(test_patients) == 16
    assert all(ds.class_counts(list(split.test))[c] > 0 for c in CLASSES)
    path = tmp_path / "cv.json"
    write_cv_split(path, split, ds)
    assert load_cv_split(path, ds).test == split.test

    sites = _load(tmp_path, _site_rows(n_dev=12, n_test=0), name="sites.csv")
    by_site = make_cv_split(
        sites, CVConfig(grouping="site", test_strategy="stratified_group", test_fraction=0.2, n_repeats=1)
    )
    test_sites = _sites_of(sites, by_site.test)
    dev_sites = _sites_of(sites, {s.slide_id for s in sites.samples} - set(by_site.test))
    assert len(test_sites) == 2 and test_sites.isdisjoint(dev_sites)
    assert sorted(len(f.val) for f in by_site.repeat(0)) == [20] * 5


def test_site_preserved_kfold_reads_fold_and_rejects_split_site(tmp_path):
    ds = _load(tmp_path, _site_rows(with_fold=True))
    folds = cv_splits.site_preserved_kfold(ds)
    assert [f.fold for f in folds] == [0, 1, 2, 3, 4]
    assert sorted(len(f.val) for f in folds) == [20, 20, 20, 30, 30]
    dev = {s.slide_id for s in ds.samples if s.split != "test"}
    for f in folds:
        assert set(f.train) | set(f.val) == dev and set(f.train).isdisjoint(f.val)
        assert f.val == tuple(sorted(f.val)) and f.train == tuple(sorted(f.train))

    rows = _site_rows(with_fold=True)
    rows[0]["fold"] = 1  # one patient of site S00 moves to fold 1: the site now spans two folds
    broken = _load(tmp_path, rows, name="broken_site.csv")
    with pytest.raises(CVSplitError, match="S00"):
        cv_splits.site_preserved_kfold(broken)

    rows = _site_rows(with_fold=True, fold_r1=True)
    rows[0]["slides"] = 2
    two_slides = _load(tmp_path, rows, name="two_slides.csv")
    victim = rows[0]["patient_id"]
    slide = [s for s in two_slides.samples if s.patient_id == victim][1]
    slide.extra["fold_r1"] = "4"  # the same patient now carries two fold_r1 values
    with pytest.raises(CVSplitError, match=patient_key("synthetic_task", victim)) as err:
        cv_splits.site_preserved_kfold(two_slides, fold_column="fold_r1")
    assert victim not in str(err.value)


def test_site_preserved_kfold_extra_column_fold_r1(tmp_path):
    ds = _load(tmp_path, _site_rows(with_fold=True, fold_r1=True))
    base = cv_splits.site_preserved_kfold(ds)
    folds = cv_splits.site_preserved_kfold(ds, fold_column="fold_r1")
    assert [f.fold for f in folds] == [0, 1, 2, 3, 4]
    assert [f.val for f in folds] != [f.val for f in base]
    by_id = ds.by_slide_id()
    for f in folds:
        assert {int(by_id[s].extra["fold_r1"]) for s in f.val} == {f.fold}
        assert not any(by_id[s].split == "test" for s in f.val + f.train)


def test_site_preserved_kfold_rejects_empty_and_out_of_range(tmp_path):
    ds = _load(tmp_path, _site_rows(with_fold=True))
    with pytest.raises(CVSplitError, match="empty"):
        cv_splits.site_preserved_kfold(ds, n_folds=6)
    with pytest.raises(CVSplitError, match="0..3"):
        cv_splits.site_preserved_kfold(ds, n_folds=4)
    with pytest.raises(CVSplitError, match="fold_missing"):
        cv_splits.site_preserved_kfold(ds, fold_column="fold_missing")
    no_fold = _load(tmp_path, _site_rows(), name="nofold.csv")
    with pytest.raises(CVSplitError, match="fold"):
        cv_splits.site_preserved_kfold(no_fold)


def test_mixed_fold_columns_and_assigned_repeats(tmp_path):
    ds = _load(tmp_path, _site_rows(with_fold=True))
    split = make_cv_split(ds, CVConfig(grouping="site", fold_columns=("fold", None, None)))
    base = cv_splits.site_preserved_kfold(ds)
    assert [f.val for f in split.repeat(0)] == [f.val for f in base]
    assert {f.fold_source for f in split.repeat(0)} == {"column:fold"}
    assert {f.fold_source for f in split.repeat(1)} == {"assigned"}
    assert {f.fold_source for f in split.repeat(2)} == {"assigned"}
    assert [f.val for f in split.repeat(1)] != [f.val for f in split.repeat(2)]


def test_manual_patient_leak_detected_under_site_grouping(tmp_path):
    rows = _site_rows()
    rows[0]["slides"] = 2
    ds = _load(tmp_path, rows)
    split = make_cv_split(ds, CVConfig(grouping="site"))
    victim = rows[0]["patient_id"]
    by_id = ds.by_slide_id()
    first_slide = min(s.slide_id for s in ds.samples if s.patient_id == victim)
    fold = next(f for f in split.repeat(0) if first_slide in f.val)
    leaked = dataclasses.replace(
        fold,
        val=tuple(s for s in fold.val if s != first_slide),
        train=tuple(sorted((*fold.train, first_slide))),
    )
    folds = tuple(leaked if f is fold else f for f in split.folds)
    tampered = dataclasses.replace(split, folds=folds)
    with pytest.raises(PatientLeakageError, match=patient_key("synthetic_task", victim)) as err:
        assert_cv_leakage_free(tampered, ds)
    assert victim not in str(err.value)
    assert by_id[first_slide].patient_id == victim


def test_test_strategy_none_empty_test_and_warning(tmp_path):
    ds = _load(tmp_path, _patient_rows(n_test=0))
    split = make_cv_split(ds, CVConfig(grouping="patient", test_strategy="none"))
    assert split.test == () and len(split.folds) == 15
    assert any("test set is empty" in w for w in split.warnings)
    path = tmp_path / "cv.json"
    write_cv_split(path, split, ds)
    assert load_cv_split(path, ds).test == ()


def test_fewer_groups_than_folds_and_missing_site_id_raise(tmp_path):
    tiny = _load(tmp_path, _patient_rows(n_dev=2, n_test=2), name="tiny.csv")
    with pytest.raises(CVSplitError, match="empty"):
        make_cv_split(tiny, CVConfig(grouping="patient"))
    no_sites = _load(tmp_path, _patient_rows(), name="nosites.csv")
    with pytest.raises(CVSplitError, match="site_id"):
        make_cv_split(no_sites, CVConfig(grouping="site"))


# ---------------------------------------------------------------------------
# Task 3: R-41 consumer contract (XR-02)
# ---------------------------------------------------------------------------

R41_LITERAL = CVConfig(
    grouping="site",
    n_folds=5,
    n_repeats=3,
    fold_columns=("fold", None, None),
    inner_val_fraction=0.15,
    seed=1337,
    fold_class_balance_tolerance=2,
    fold_size_tolerance=0.25,
)

D37_CV_BLOCK = {
    "grouping": "site",
    "n_folds": 5,
    "n_repeats": 3,
    "test_strategy": "predefined",
    "fold_columns": ["fold", None, None],
    "seed": 1337,
    "fold_class_balance_tolerance": 2,
    "fold_size_tolerance": 0.25,
    "inner_split": {"grouping": "patient", "stratified": True, "fraction": 0.15, "seed_rule": "seed+100*r+k"},
    "unit_seed_rule": "seed+100*r+k",
    "refit": {"inner_val_fraction": 0.15, "seed": 1337},
    "sensitivity": {
        "grouping": "patient",
        "test_strategy": "predefined",
        "fold_columns": None,
        "variants": ["V0", "V4"],
    },
}


def _phase6_dataset(tmp_path, name="phase6.csv"):
    """12 dev sites + 2 whole test sites, 5 patients per class per site, `fold` for repeat 0 only."""
    return _load(tmp_path, _site_rows(n_dev=12, n_test=2, with_fold=True), name=name)


def test_r41_call_shape_15_outer_folds_one_refit_one_test_hash(tmp_path):
    ds = _phase6_dataset(tmp_path)
    assert cv_splits.SITE_CV_5X3 == R41_LITERAL
    split = make_cv_split(ds, R41_LITERAL)
    assert len(split.folds) == 15
    assert split.refit.seed == 1337
    doc = split.to_dict(ds)
    assert [rep["seed"] for rep in doc["repeats"]] == [1337, 1338, 1339]
    assert [f.unit_seed for f in split.folds] == [1337 + 100 * r + k for r in range(3) for k in range(5)]
    assert {f.fold_source for f in split.repeat(0)} == {"column:fold"}
    assert {f.fold_source for f in split.repeat(1)} | {f.fold_source for f in split.repeat(2)} == {"assigned"}
    test_ids = [s.slide_id for s in ds.samples if s.split == "test"]
    assert len(test_ids) == 20
    assert split.test_set_sha256 == set_sha256(test_ids)
    again = make_cv_split(ds, cv_splits.SITE_CV_5X3)
    assert again.folds == split.folds and again.refit == split.refit and again.test == split.test


def test_patient_sensitivity_config_explicit_same_test_ids(tmp_path):
    ds = _phase6_dataset(tmp_path)
    site_cfg, patient_cfg = cv_splits.SITE_CV_5X3, cv_splits.PATIENT_SENSITIVITY_CV_5X3
    differing = {f.name for f in dataclasses.fields(CVConfig) if getattr(site_cfg, f.name) != getattr(patient_cfg, f.name)}
    assert differing == {"grouping", "fold_columns"}
    assert patient_cfg.grouping == "patient" and patient_cfg.test_strategy == "predefined"
    assert patient_cfg.fold_columns is None

    site_split = make_cv_split(ds, site_cfg)
    patient_split = make_cv_split(ds, patient_cfg)
    assert len(patient_split.folds) == 15
    assert patient_split.test_set_sha256 == site_split.test_set_sha256
    assert {f.fold_source for f in patient_split.folds} == {"assigned"}
    for f in patient_split.folds:
        train_side = set(f.train) | set(f.inner_val)
        assert _patients_of(ds, train_side).isdisjoint(_patients_of(ds, f.val))
    assert any(
        set(p.val) != set(s.val) for p, s in zip(patient_split.repeat(0), site_split.repeat(0), strict=True)
    )


_FREEZE_SCRIPT = """
import sys
from wsi_ai.tasks.labels import load_labeled_dataset
from wsi_ai.tasks.task_config import TaskConfig
from wsi_ai.tasks.splits import SITE_CV_5X3, make_cv_split, write_cv_split

task = TaskConfig(task_id="synthetic_task", task_name="Synthetic", label_mapping={"LUAD": 0, "LUSC": 1})
ds = load_labeled_dataset(sys.argv[1], task)
split = make_cv_split(ds, SITE_CV_5X3)
print(write_cv_split(sys.argv[2], split, ds, extra={"cohort_id": "synthetic", "repeat_index_base": 0}))
"""


def test_freeze_verify_byte_identical(tmp_path):
    csv_path = _write_dataset(tmp_path, _site_rows(n_dev=12, n_test=2, with_fold=True), name="freeze.csv")
    outputs = []
    for hash_seed in ("0", "12345"):
        out = tmp_path / f"cv_split_{hash_seed}.json"
        env = {**os.environ, "PYTHONHASHSEED": hash_seed}
        run = subprocess.run(
            [sys.executable, "-c", _FREEZE_SCRIPT, str(csv_path), str(out)],
            capture_output=True,
            text=True,
            env=env,
            cwd=tmp_path,
            check=False,
        )
        assert run.returncode == 0, run.stderr
        outputs.append((out, run.stdout.strip()))
    (first, sha_first), (second, sha_second) = outputs
    assert first.read_bytes() == second.read_bytes()
    assert sha_first == sha_second == hashlib.sha256(first.read_bytes()).hexdigest()
    sidecars = [p.with_name(p.name + ".sha256").read_bytes() for p in (first, second)]
    assert sidecars[0].split()[0] == sidecars[1].split()[0] == sha_first.encode()

    ds = load_labeled_dataset(csv_path, _task())
    extra = {"cohort_id": "synthetic", "repeat_index_base": 0}
    in_process = make_cv_split(ds, cv_splits.SITE_CV_5X3)
    assert cv_split_canonical_bytes(in_process, ds, extra=extra) == first.read_bytes()
    loaded = load_cv_split(first, ds)
    assert cv_split_canonical_bytes(loaded, ds, extra=loaded.extra) == first.read_bytes()


def test_extra_roundtrip_through_owner_schema(tmp_path):
    ds = _phase6_dataset(tmp_path)
    split = make_cv_split(ds, R41_LITERAL)
    ids = sorted(s.slide_id for s in ds.samples)[:3]
    extra = {
        "cohort_id": "synthetic_cohort",
        "label_csv_sha256": "a" * 64,
        "eval_protocol_sha256": "b" * 64,
        "cohort_extractions_sha256": "c" * 64,
        "repeat_index_base": 0,
        "extraction_ids": {sid: "ext_" + f"{i:016x}" for i, sid in enumerate(ids)},
    }
    plain, with_extra = tmp_path / "plain.json", tmp_path / "with_extra.json"
    write_cv_split(plain, split, ds)
    write_cv_split(with_extra, split, ds, extra=extra)
    plain_doc = json.loads(plain.read_text(encoding="ascii"))
    doc = json.loads(with_extra.read_text(encoding="ascii"))
    assert set(doc) == set(plain_doc)
    assert plain_doc["extra"] == {}
    assert doc["extra"] == extra
    loaded = load_cv_split(with_extra, ds)
    assert dict(loaded.extra) == extra
    with pytest.raises(TypeError):
        loaded.extra["new_key"] = 1  # read-only mapping


def test_legacy_cvconfig_field_names_rejected():
    for kwargs in ({"strategy": "patient"}, {"fold_column": "fold"}, {"inner_fraction": 0.2}):
        with pytest.raises(TypeError):
            CVConfig(**kwargs)
    with pytest.raises(CVSplitError, match="fold_columns"):
        CVConfig.from_dict({"fold_column": "fold"})
    with pytest.raises(CVSplitError, match="inner_val_fraction"):
        CVConfig.from_dict({"inner_fraction": 0.2})
    with pytest.raises(CVSplitError, match="strategy"):
        CVConfig.from_dict({"strategy": "patient"})
    with pytest.raises(CVSplitError, match="Unknown"):
        CVConfig.from_dict({"nonsense": 1})


def test_cvconfig_validation_and_dict_roundtrip():
    cfg = CVConfig.from_dict(R41_LITERAL.to_dict())
    assert cfg == R41_LITERAL and isinstance(cfg.fold_columns, tuple)
    assert R41_LITERAL.to_dict()["fold_columns"] == ["fold", None, None]
    bad = [
        {"n_folds": 1},
        {"n_repeats": 0},
        {"grouping": "slide"},
        {"test_strategy": "random"},
        {"on_missing_class": "ignore"},
        {"inner_val_fraction": 0.6},
        {"inner_val_fraction": 0.0},
        {"test_fraction": 0.5},
        {"fold_columns": ("fold",)},
        {"fold_size_tolerance": -0.1},
        {"fold_class_balance_tolerance": -1},
    ]
    for kwargs in bad:
        with pytest.raises(CVSplitError):
            CVConfig(**kwargs)


def test_from_protocol_cv_maps_template_keys():
    cv = D37_CV_BLOCK
    assert CVConfig.from_protocol_cv(cv) == cv_splits.SITE_CV_5X3
    assert CVConfig.from_protocol_cv(cv, sensitivity=True) == cv_splits.PATIENT_SENSITIVITY_CV_5X3

    changed = {
        **cv,
        "inner_split": {**cv["inner_split"], "fraction": 0.2},
        "refit": {"inner_val_fraction": 0.2, "seed": 1337},
    }
    assert CVConfig.from_protocol_cv(changed).inner_val_fraction == 0.2

    broken_cases = [
        {**cv, "inner_split": {**cv["inner_split"], "grouping": "site"}},
        {**cv, "inner_split": {**cv["inner_split"], "stratified": False}},
        {**cv, "inner_split": {**cv["inner_split"], "seed_rule": "seed"}},
        {**cv, "unit_seed_rule": "seed+k"},
        {**cv, "refit": {"inner_val_fraction": 0.15, "seed": 7}},
        {**cv, "refit": {"inner_val_fraction": 0.3, "seed": 1337}},
        {**cv, "surprise": 1},
        {**cv, "sensitivity": {"grouping": "patient", "bogus": 1}},
    ]
    for block in broken_cases:
        with pytest.raises(CVSplitError):
            CVConfig.from_protocol_cv(block)


def test_wr03_ids_with_trailing_newline_rejected() -> None:
    from wsi_ai.features.feature_store import FEATURE_ID_PATTERN
    from wsi_ai.models.checkpoint import MODEL_ID_PATTERN
    from wsi_ai.tasks.task_config import TASK_ID_PATTERN

    assert TASK_ID_PATTERN.fullmatch("abc_task") and not TASK_ID_PATTERN.fullmatch("abc_task\n")
    assert not MODEL_ID_PATTERN.fullmatch("model-1\n")
    assert not FEATURE_ID_PATTERN.fullmatch("feat_0123456789abcdef\n")
