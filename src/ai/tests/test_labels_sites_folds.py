"""Site / fold label columns, patient keys and task provenance (CV-02).

Everything here is SYNTHETIC: ids, sites and folds are invented and say nothing about a real
cohort.
"""

from __future__ import annotations

import copy
import hashlib
import json
import unicodedata
from datetime import date
from pathlib import Path

import pytest
from wsi_ai.slide_identity import compute_slide_id
from wsi_ai.tasks.labels import (
    PATIENT_KEY_PATTERN,
    SITE_ID_PATTERN,
    LabelValidationError,
    load_labeled_dataset,
    patient_key,
)
from wsi_ai.tasks.task_config import (
    GroupingStrategy,
    TaskConfig,
    TaskConfigError,
    public_task_dict,
)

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


def _errors(csv: Path, task: TaskConfig) -> list[str]:
    with pytest.raises(LabelValidationError) as info:
        load_labeled_dataset(csv, task)
    return info.value.errors


def test_one_site_per_patient_enforced(tmp_path):
    rows = [
        {"patient_id": "SYNPAT-0001", "class_label": "class_a", "site_id": "site_a"},
        {"patient_id": "SYNPAT-0001", "class_label": "class_a", "site_id": "site_b"},
        {"patient_id": "SYNPAT-0002", "class_label": "class_b", "site_id": "site_a"},
    ]
    task = make_task()
    errors = _errors(write_label_csv(tmp_path / "labels.csv", rows), task)
    joined = " ".join(errors)
    assert "one site per patient" in joined
    assert patient_key(task.task_id, "SYNPAT-0001") in joined
    assert "SYNPAT-0001" not in joined


def test_site_required_when_grouping_site(tmp_path):
    site_task = make_task(grouping=GroupingStrategy.SITE)
    # (a) no site_id column
    rows = [{"patient_id": "P0", "class_label": "class_a"}, {"patient_id": "P1", "class_label": "class_b"}]
    assert _errors(write_label_csv(tmp_path / "a.csv", rows), site_task)
    # (b) one empty site_id cell
    rows = [
        {"patient_id": "P0", "class_label": "class_a", "site_id": "site_a"},
        {"patient_id": "P1", "class_label": "class_b", "site_id": ""},
    ]
    assert any("site_id" in e for e in _errors(write_label_csv(tmp_path / "b.csv", rows), site_task))
    # (c) no patient_id column
    rows = [
        {"class_label": "class_a", "site_id": "site_a"},
        {"class_label": "class_b", "site_id": "site_b"},
    ]
    assert _errors(write_label_csv(tmp_path / "c.csv", rows), site_task)


def test_fold_integer_range_and_empty_on_test_rows(tmp_path):
    task = make_task()
    for bad in ("x", "-1", "100", "1.5"):
        rows = [{"patient_id": "P0", "class_label": "class_a", "fold": bad}]
        errors = _errors(write_label_csv(tmp_path / "bad.csv", rows), task)
        assert any("fold" in e for e in errors), bad
    rows = [
        {"patient_id": "P0", "class_label": "class_a", "fold": "0"},
        {"patient_id": "P1", "class_label": "class_b", "fold": "99"},
    ]
    ds = load_labeled_dataset(write_label_csv(tmp_path / "ok.csv", rows), task)
    assert [s.fold for s in ds.samples] == [0, 99]
    rows = [
        {"patient_id": "P0", "class_label": "class_a", "split": "test", "fold": "3"},
        {"patient_id": "P1", "class_label": "class_b", "split": "train", "fold": "1"},
    ]
    errors = _errors(write_label_csv(tmp_path / "testfold.csv", rows), task)
    assert any("test" in e and "fold" in e for e in errors)
    rows = [
        {"patient_id": "P0", "class_label": "class_a", "split": "test", "fold": ""},
        {"patient_id": "P1", "class_label": "class_b", "split": "train", "fold": "1"},
    ]
    ds = load_labeled_dataset(write_label_csv(tmp_path / "testempty.csv", rows), task)
    assert ds.samples[0].fold is None and ds.samples[1].fold == 1


def test_fold_consistent_within_patient(tmp_path):
    rows = [
        {"patient_id": "SYNPAT-0003", "class_label": "class_a", "fold": "0"},
        {"patient_id": "SYNPAT-0003", "class_label": "class_a", "fold": "1"},
    ]
    task = make_task()
    errors = _errors(write_label_csv(tmp_path / "labels.csv", rows), task)
    joined = " ".join(errors)
    assert "fold" in joined
    assert patient_key(task.task_id, "SYNPAT-0003") in joined and "SYNPAT-0003" not in joined


def test_label_conflict_warning_lists_patient_keys_not_ids(tmp_path):
    rows = [
        {"patient_id": "SYNPAT-0007", "class_label": "class_a"},
        {"patient_id": "SYNPAT-0007", "class_label": "class_b"},
        {"patient_id": "SYNPAT-0008", "class_label": "class_a"},
    ]
    task = make_task()
    ds = load_labeled_dataset(write_label_csv(tmp_path / "labels.csv", rows), task)
    key = patient_key(task.task_id, "SYNPAT-0007")
    assert any(key in w for w in ds.warnings)
    assert "SYNPAT-0007" not in " ".join(ds.warnings)
    assert "SYNPAT-0007" not in json.dumps(ds.summary())


def test_patient_key_rejects_bad_inputs():
    for task_id, pid in (("Bad Id", "P0"), ("synthetic_task", ""), ("synthetic_task", "   ")):
        with pytest.raises(ValueError):
            patient_key(task_id, pid)


def test_empty_site_and_fold_cells(tmp_path):
    rows = [
        {"patient_id": "P0", "class_label": "class_a", "site_id": "   ", "fold": "  "},
        {"patient_id": "P1", "class_label": "class_b", "site_id": "", "fold": ""},
    ]
    ds = load_labeled_dataset(write_label_csv(tmp_path / "labels.csv", rows), make_task())
    assert all(s.site_id is None and s.fold is None for s in ds.samples)
    errors = _errors(
        write_label_csv(tmp_path / "site.csv", rows), make_task(grouping=GroupingStrategy.SITE)
    )
    assert any("site_id" in e for e in errors)


def test_site_id_pattern_boundaries(tmp_path):
    assert SITE_ID_PATTERN.match("a" * 64)
    assert not SITE_ID_PATTERN.match("a" * 65)
    for bad in ("-site", ".site", "sit\u00e9", "site id", ""):
        assert not SITE_ID_PATTERN.match(bad), bad
    rows = [{"patient_id": "P0", "class_label": "class_a", "site_id": "sit\u00e9"}]
    assert any("site_id" in e for e in _errors(write_label_csv(tmp_path / "labels.csv", rows), make_task()))


def test_patient_key_utf8_bytes():
    nfc = unicodedata.normalize("NFC", "Jos\u00e9")
    nfd = unicodedata.normalize("NFD", "Jos\u00e9")
    assert nfc != nfd
    assert patient_key("synthetic_task", nfc) != patient_key("synthetic_task", nfd)
    expected = "pat_" + hashlib.sha256("synthetic_task|".encode("utf-8") + nfc.encode("utf-8")).hexdigest()[:16]
    assert patient_key("synthetic_task", nfc) == expected


def test_patient_group_id_and_summary_counts(tmp_path):
    csv = write_label_csv(tmp_path / "labels.csv", base_rows())
    ds = load_labeled_dataset(csv, make_task())
    assert [ds.patient_group_id(s) for s in ds.samples] == ["P0", "P1"]
    summary = ds.summary()
    assert summary["num_patients"] == 2 and summary["num_sites"] == 2
    site_ds = load_labeled_dataset(csv, make_task(grouping=GroupingStrategy.SITE))
    assert [site_ds.patient_group_id(s) for s in site_ds.samples] == ["P0", "P1"]

    rows = [{"class_label": "class_a"}, {"class_label": "class_b"}]
    slide_task = make_task(grouping=GroupingStrategy.SLIDE, grouping_justification="one slide per patient")
    slide_ds = load_labeled_dataset(write_label_csv(tmp_path / "slides.csv", rows), slide_task)
    assert [slide_ds.patient_group_id(s) for s in slide_ds.samples] == [s.slide_id for s in slide_ds.samples]
    assert slide_ds.summary()["num_patients"] == 2 and slide_ds.summary()["num_sites"] == 0


def test_task_to_dict_emits_extra_json_safe():
    extra = {"frozen_on": date(2026, 9, 29), "dr": ("46", "0"), "nested": {"k": [1, 2]}}
    task = make_task(extra=extra)
    out = task.to_dict()
    assert out["extra"] == {"frozen_on": "2026-09-29", "dr": ["46", "0"], "nested": {"k": [1, 2]}}
    json.dumps(out)
    out["extra"]["nested"]["k"].append(3)
    assert task.extra["nested"]["k"] == [1, 2]
    with pytest.raises(TaskConfigError):
        make_task(extra={"bad": {1, 2}}).to_dict()
    with pytest.raises(TaskConfigError):
        make_task(extra={"nested": {"deeper": object()}}).to_dict()


def test_task_from_dict_roundtrip_and_duplicate_key_rejected():
    task = make_task(extra={"cohort_id": "synthetic_cohort", "nested": {"k": [1, 2]}, "n": 3})
    assert TaskConfig.from_dict(task.to_dict()) == task

    data = make_task().to_dict()
    data["extra"] = {"alpha": 1}
    data["beta"] = 2
    merged = TaskConfig.from_dict(data)
    assert merged.extra == {"alpha": 1, "beta": 2}

    clash = make_task().to_dict()
    clash["cohort_id"] = "top"
    clash["extra"] = {"cohort_id": "nested"}
    with pytest.raises(TaskConfigError, match="cohort_id"):
        TaskConfig.from_dict(clash)


def test_public_task_dict_strips_nested_paths():
    extra = {
        "label_source_manifest": "/abs/x/manifest.json",
        "qc": {"slides_csv": "/abs/y/slides_qc.csv", "exclusions_path": ["/a/b.csv", "C:\c\d.csv"]},
        "notes": "/not/a/path/key",
        "n": 3,
    }
    task = make_task(dataset_manifest=Path("/abs/data/labels.csv"), extra=extra)
    snapshot = copy.deepcopy(task.extra)
    full = task.to_dict()
    public = public_task_dict(task)
    assert public["dataset_manifest"] == "labels.csv"
    assert public["extra"]["label_source_manifest"] == "manifest.json"
    assert public["extra"]["qc"] == {"slides_csv": "slides_qc.csv", "exclusions_path": ["b.csv", "d.csv"]}
    assert public["extra"]["notes"] == "/not/a/path/key" and public["extra"]["n"] == 3
    rest = {k: v for k, v in public.items() if k not in ("dataset_manifest", "extra")}
    assert rest == {k: v for k, v in full.items() if k not in ("dataset_manifest", "extra")}
    assert task.extra == snapshot
    assert public_task_dict(make_task())["dataset_manifest"] is None


def test_quoted_multiline_field_and_unicode_line_separator_parse(tmp_path):
    rows = base_rows()
    path = write_label_csv(tmp_path / "labels.csv", rows, columns=None)
    text = path.read_text(encoding="utf-8").splitlines()
    sid0 = text[1].split(",")[0]
    sid1 = text[2].split(",")[0]
    body = [
        text[0] + ",notes",
        text[1] + ',"two\nlines here"',
        text[2] + ",plain",
    ]
    assert sid0 != sid1
    path.write_text("\n".join(body) + "\n", encoding="utf-8")
    ds = load_labeled_dataset(path, make_task())
    assert len(ds.samples) == 2
    assert ds.samples[0].extra["notes"] == "two\nlines here"
