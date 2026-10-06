"""CV split tests; the pin is written before any edit to wsi_ai.tasks - 05-05/05-01.

The pin guards ``make_split`` against the Generator-stream drift that a CV refactor could
introduce. It is a regression pin for assignments only: no bootstrap or CI values are pinned.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json

import numpy as np
import pytest
from wsi_ai.slide_identity import compute_slide_id
from wsi_ai.tasks.labels import load_labeled_dataset
from wsi_ai.tasks.splits import (
    CrossValidationSplit,
    CVConfig,
    CVFold,
    CVSplitError,
    OuterFold,
    RefitSplit,
    SplitConfig,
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
