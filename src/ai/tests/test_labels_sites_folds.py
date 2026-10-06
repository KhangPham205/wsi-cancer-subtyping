"""Site / fold label columns, patient keys and task provenance (CV-02).

Everything here is SYNTHETIC: ids, sites and folds are invented and say nothing about a real
cohort.
"""

from __future__ import annotations

from pathlib import Path

from wsi_ai.slide_identity import compute_slide_id
from wsi_ai.tasks.labels import (
    PATIENT_KEY_PATTERN,
    load_labeled_dataset,
    patient_key,
)
from wsi_ai.tasks.task_config import GroupingStrategy, TaskConfig

MAPPING = {"class_a": 0, "class_b": 1}


def make_task(**kw) -> TaskConfig:
    base = dict(task_id="synthetic_task", task_name="Synthetic test task", label_mapping=MAPPING)
    base.update(kw)
    return TaskConfig(**base)


def write_label_csv(path: Path, rows: list[dict], columns: list[str] | None = None) -> Path:
    """Write a label CSV; each row dict may omit slide_id/slide_ref (derived from ``ref``)."""
    full: list[dict] = []
    for i, row in enumerate(rows):
        row = dict(row)
        ref = row.pop("ref", f"synthetic/s{i}.tif")
        row.setdefault("slide_ref", ref)
        row.setdefault("slide_id", compute_slide_id(ref))
        full.append(row)
    cols = columns or list(full[0].keys())
    lines = [",".join(cols)]
    for row in full:
        lines.append(",".join(str(row.get(c, "")) for c in cols))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def base_rows() -> list[dict]:
    return [
        {"patient_id": "P0", "class_label": "class_a", "site_id": "site_a", "fold": "2", "fold_r1": "1"},
        {"patient_id": "P1", "class_label": "class_b", "site_id": "site_b", "fold": "0", "fold_r1": "0"},
    ]


def test_site_and_fold_first_class_columns_not_in_extra(tmp_path):
    csv = write_label_csv(tmp_path / "labels.csv", base_rows())
    ds = load_labeled_dataset(csv, make_task())
    first = ds.samples[0]
    assert first.site_id == "site_a"
    assert first.fold == 2 and isinstance(first.fold, int)
    assert "site_id" not in first.extra and "fold" not in first.extra
    assert first.extra["fold_r1"] == "1"


def test_grouping_site_enum_and_group_id(tmp_path):
    assert GroupingStrategy("site") is GroupingStrategy.SITE
    csv = write_label_csv(tmp_path / "labels.csv", base_rows())
    ds = load_labeled_dataset(csv, make_task(grouping=GroupingStrategy.SITE))
    assert [ds.group_id(s) for s in ds.samples] == ["site_a", "site_b"]


def test_patient_key_literal_and_pattern(tmp_path):
    key = patient_key("tcga_nsclc_luad_lusc", "TCGA-91-A4BD")
    assert key == "pat_bcd9635319a29fa3"
    assert PATIENT_KEY_PATTERN.match(key)
    csv = write_label_csv(tmp_path / "labels.csv", base_rows())
    task = make_task()
    ds = load_labeled_dataset(csv, task)
    assert ds.patient_key(ds.samples[0]) == patient_key(task.task_id, "P0")
