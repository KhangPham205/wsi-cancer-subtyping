"""Task contract, labeled-dataset validation, and leakage-free splitting."""

from __future__ import annotations

from pathlib import Path

import pytest
from wsi_ai.slide_identity import compute_slide_id
from wsi_ai.tasks.labels import LabelValidationError, load_labeled_dataset
from wsi_ai.tasks.splits import (
    DatasetSplit,
    PatientLeakageError,
    SplitConfig,
    SplitError,
    assert_no_group_leakage,
    make_split,
)
from wsi_ai.tasks.task_config import TaskConfig, TaskConfigError, load_task_config

MAPPING = {"class_a": 0, "class_b": 1}


def task(**kw) -> TaskConfig:
    base = dict(task_id="synthetic_task", task_name="Synthetic test task", label_mapping=MAPPING)
    base.update(kw)
    return TaskConfig(**base)


def write_csv(path: Path, rows: list[dict], columns: list[str] | None = None) -> Path:
    columns = columns or list(rows[0].keys())
    lines = [",".join(columns)] + [",".join(str(r.get(c, "")) for c in columns) for r in rows]
    path.write_text("\n".join(lines) + "\n")
    return path


def rows_for(n_patients: int, slides_per_patient: int = 1, split=None) -> list[dict]:
    rows = []
    for p in range(n_patients):
        label = "class_a" if p % 2 == 0 else "class_b"
        for s in range(slides_per_patient):
            ref = f"cohort/p{p:03d}_s{s}.svs"
            row = {
                "slide_id": compute_slide_id(ref),
                "slide_ref": ref,
                "patient_id": f"P{p:03d}",
                "class_label": label,
            }
            if split is not None:
                row["split"] = split(p)
            rows.append(row)
    return rows


# --------------------------------------------------------------------------- task config
class TestTaskConfig:
    def test_valid(self):
        t = task()
        assert t.num_classes == 2
        assert t.class_names == ["class_a", "class_b"]

    @pytest.mark.parametrize(
        "mapping",
        [{"a": 0}, {"a": 0, "b": 2}, {"a": 1, "b": 1}, {" a": 0, "b": 1}, {"a": 0, "b": True}],
    )
    def test_invalid_label_mapping(self, mapping):
        with pytest.raises(TaskConfigError):
            task(label_mapping=mapping)

    def test_invalid_task_id(self):
        with pytest.raises(TaskConfigError):
            task(task_id="Bad Task!")

    def test_slide_grouping_requires_justification(self):
        from wsi_ai.tasks.task_config import GroupingStrategy

        with pytest.raises(TaskConfigError, match="justification"):
            task(grouping=GroupingStrategy.SLIDE)
        assert task(grouping=GroupingStrategy.SLIDE, grouping_justification="one slide per patient").grouping

    def test_num_classes_mismatch_in_file(self, tmp_path):
        p = tmp_path / "task.yaml"
        p.write_text("task_id: t_one\ntask_name: T\nlabel_mapping: {a: 0, b: 1}\nnum_classes: 3\n")
        with pytest.raises(TaskConfigError, match="num_classes"):
            load_task_config(p)

    def test_load_yaml_resolves_manifest(self, tmp_path):
        p = tmp_path / "task.yaml"
        p.write_text("task_id: t_one\ntask_name: T\nlabel_mapping: {a: 0, b: 1}\ndataset_manifest: labels.csv\n")
        t = load_task_config(p)
        assert t.dataset_manifest == (tmp_path / "labels.csv").resolve()


# --------------------------------------------------------------------------- labels
class TestLabeledDataset:
    def test_valid_dataset(self, tmp_path):
        ds = load_labeled_dataset(write_csv(tmp_path / "l.csv", rows_for(12)), task(), data_dir=tmp_path)
        assert len(ds.samples) == 12
        assert ds.class_counts() == {"class_a": 6, "class_b": 6}
        assert len(ds.sha256) == 64

    def test_missing_patient_column(self, tmp_path):
        rows = [{k: v for k, v in r.items() if k != "patient_id"} for r in rows_for(4)]
        with pytest.raises(LabelValidationError, match="patient_id"):
            load_labeled_dataset(write_csv(tmp_path / "l.csv", rows), task())

    def test_unknown_label_is_rejected_not_mapped(self, tmp_path):
        rows = rows_for(4)
        rows[1]["class_label"] = "Class_A"  # no case-folding / inference
        with pytest.raises(LabelValidationError, match="not in label_mapping"):
            load_labeled_dataset(write_csv(tmp_path / "l.csv", rows), task())

    def test_unlabeled_slide_is_rejected(self, tmp_path):
        rows = rows_for(4)
        rows[2]["class_label"] = ""
        with pytest.raises(LabelValidationError, match="unlabeled"):
            load_labeled_dataset(write_csv(tmp_path / "l.csv", rows), task())

    def test_duplicate_slide(self, tmp_path):
        rows = rows_for(3)
        rows.append(dict(rows[0]))
        with pytest.raises(LabelValidationError, match="duplicate slide_id"):
            load_labeled_dataset(write_csv(tmp_path / "l.csv", rows), task())

    def test_slide_id_must_match_slide_ref(self, tmp_path):
        rows = rows_for(3)
        rows[0]["slide_id"] = compute_slide_id("other/file.svs")
        with pytest.raises(LabelValidationError, match="does not match"):
            load_labeled_dataset(write_csv(tmp_path / "l.csv", rows), task(), data_dir=tmp_path)

    def test_path_traversal_ref_rejected(self, tmp_path):
        rows = rows_for(2)
        rows[0]["slide_ref"] = "../outside.svs"
        with pytest.raises(LabelValidationError, match="relative path"):
            load_labeled_dataset(write_csv(tmp_path / "l.csv", rows), task())

    def test_missing_file_when_required(self, tmp_path):
        with pytest.raises(LabelValidationError, match="does not exist"):
            load_labeled_dataset(
                write_csv(tmp_path / "l.csv", rows_for(2)), task(), data_dir=tmp_path, require_files=True
            )

    def test_patient_level_label_conflict(self, tmp_path):
        from wsi_ai.tasks.task_config import PredictionUnit

        rows = rows_for(2, slides_per_patient=2)
        rows[1]["class_label"] = "class_b"  # patient P000 now has both labels
        csv_path = write_csv(tmp_path / "l.csv", rows)
        ds = load_labeled_dataset(csv_path, task())  # slide-level: warning only
        assert any("different labels" in w for w in ds.warnings)
        with pytest.raises(LabelValidationError, match="patient-level"):
            load_labeled_dataset(csv_path, task(prediction_unit=PredictionUnit.PATIENT))

    def test_small_class_warning(self, tmp_path):
        ds = load_labeled_dataset(write_csv(tmp_path / "l.csv", rows_for(6)), task())
        assert any("fewer than 10" in w for w in ds.warnings)


# --------------------------------------------------------------------------- splits
class TestSplits:
    def test_patient_grouping_prevents_leakage(self, tmp_path):
        ds = load_labeled_dataset(write_csv(tmp_path / "l.csv", rows_for(20, slides_per_patient=3)), task())
        split = make_split(ds, SplitConfig(seed=7))
        by_id = ds.by_slide_id()
        parts = split.partition_of()
        for patient in {s.patient_id for s in ds.samples}:
            assert len({parts[s.slide_id] for s in ds.samples if s.patient_id == patient}) == 1
        assert split.train and split.val and split.test
        assert len(parts) == len(by_id)

    def test_deterministic_for_seed(self, tmp_path):
        ds = load_labeled_dataset(write_csv(tmp_path / "l.csv", rows_for(30)), task())
        a = make_split(ds, SplitConfig(seed=1))
        b = make_split(ds, SplitConfig(seed=1))
        c = make_split(ds, SplitConfig(seed=2))
        assert (a.train, a.val, a.test) == (b.train, b.val, b.test)
        assert (a.train, a.val, a.test) != (c.train, c.val, c.test)

    def test_stratified(self, tmp_path):
        ds = load_labeled_dataset(write_csv(tmp_path / "l.csv", rows_for(40)), task())
        split = make_split(ds, SplitConfig(seed=3, val_fraction=0.2, test_fraction=0.2))
        info = split.describe(ds)
        for part in ("train", "val", "test"):
            counts = info["partitions"][part]["class_counts"]
            assert counts["class_a"] > 0 and counts["class_b"] > 0

    def test_predefined_split_leakage_detected(self, tmp_path):
        rows = rows_for(4, slides_per_patient=2, split=lambda p: "train")
        rows[1]["split"] = "test"  # patient P000 in train and test
        ds = load_labeled_dataset(write_csv(tmp_path / "l.csv", rows), task())
        with pytest.raises(PatientLeakageError):
            make_split(ds, SplitConfig(strategy="predefined"))

    def test_predefined_split_requires_values(self, tmp_path):
        rows = rows_for(4, split=lambda p: "train" if p else "")
        ds = load_labeled_dataset(write_csv(tmp_path / "l.csv", rows), task())
        with pytest.raises(SplitError, match="no split value"):
            make_split(ds, SplitConfig(strategy="predefined"))

    def test_manual_leaking_split_detected(self, tmp_path):
        ds = load_labeled_dataset(write_csv(tmp_path / "l.csv", rows_for(3, slides_per_patient=2)), task())
        ids = [s.slide_id for s in ds.samples]
        leaked = DatasetSplit(train=[ids[0]], val=[ids[1]], test=ids[2:], strategy="manual", seed=None, grouping="patient")
        with pytest.raises(PatientLeakageError):
            assert_no_group_leakage(leaked, ds)

    def test_tiny_class_warns(self, tmp_path):
        rows = rows_for(10)
        rows = [r for r in rows if r["class_label"] == "class_a"] + [r for r in rows if r["class_label"] == "class_b"][:2]
        ds = load_labeled_dataset(write_csv(tmp_path / "l.csv", rows), task())
        split = make_split(ds, SplitConfig(seed=0))
        assert any("class_b" in w for w in split.warnings)
