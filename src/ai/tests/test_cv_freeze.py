"""The frozen site-preserved CV split (07-08; BAS-02, D-13, R-41, XR-02).

Everything runs on SYNTHETIC site cohorts (``SYNPAT-...`` patients, ``slide_`` ids built from ``synthetic/``
refs); nothing here is a performance claim and nothing identifies a TCGA slide or patient.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from site_cohort_fixtures import build_freeze_inputs
from wsi_ai.tasks import cv_freeze
from wsi_ai.tasks.cv_freeze import (
    EXTRA_KEYS,
    build_frozen_split,
)
from wsi_ai.tasks.labels import patient_key
from wsi_ai.tasks.splits import (
    SITE_CV_5X3,
    RefitSplit,
    cv_split_canonical_bytes,
    load_cv_split,
    make_cv_split,
    write_cv_split,
)
from wsi_ai.tasks.splits import test_set_sha256 as set_sha256

PHASE5_TOP_LEVEL_KEYS = {
    "schema", "task_id", "dataset_sha256", "config", "grouping", "n_folds", "n_repeats",
    "test", "repeats", "refit", "warnings", "extra",
}


def _build(world: SimpleNamespace, *, sensitivity: bool = False):
    return build_frozen_split(
        world.dataset,
        world.protocol,
        world.registry,
        protocol_sha256=world.protocol_sha,
        extractions_sha256=world.registry_sha,
        sensitivity=sensitivity,
    )


@pytest.fixture
def world(tmp_path: Path) -> SimpleNamespace:
    """Phase-6-shaped cohort: 10 dev sites x 6 patients (3+3), 2 whole test sites, 5-fold CSV column."""
    return build_freeze_inputs(tmp_path)


@pytest.fixture
def spy(monkeypatch: pytest.MonkeyPatch) -> list[SimpleNamespace]:
    """Record every ``make_cv_split`` call made through the ``cv_freeze`` namespace."""
    calls: list[SimpleNamespace] = []
    real = cv_freeze.make_cv_split

    def recording(dataset, config):
        calls.append(SimpleNamespace(dataset=dataset, config=config))
        return real(dataset, config)

    monkeypatch.setattr(cv_freeze, "make_cv_split", recording)
    return calls


# --------------------------------------------------------------------------- Task 1 (tracer)
def test_single_make_cv_split_call_r41_shape(world, spy):
    split, _ = _build(world)
    assert len(spy) == 1
    (call,) = spy
    assert call.config == SITE_CV_5X3
    assert call.dataset is world.dataset
    assert sum(1 for s in call.dataset.samples if s.split == "test") == len(world.test_ids) == 12
    assert len(split.folds) == 15 == split.config.n_folds * split.config.n_repeats
    assert split.refit.seed == 1337
    document = split.to_dict(world.dataset)
    assert [rep["seed"] for rep in document["repeats"]] == [1337, 1338, 1339]
    assert [rep["fold_source"] for rep in document["repeats"]] == ["column:fold", "assigned", "assigned"]
    assert {f.fold_source for f in split.repeat(0)} == {"column:fold"}
    assert {f.fold_source for f in split.repeat(1) + split.repeat(2)} == {"assigned"}
    assert [f.unit_seed for f in split.folds] == [1337 + 100 * f.repeat + f.fold for f in split.folds]
    assert list(split.test) == world.test_ids
    assert split.test_set_sha256 == set_sha256(world.test_ids)
    assert document["test"]["slide_ids_sha256"] == set_sha256(world.test_ids)


def test_extensions_stored_under_extra_only(world, tmp_path):
    split, extra = _build(world)
    sha = write_cv_split(world.out, split, world.dataset, extra=extra)
    raw = world.out.read_bytes()
    document = json.loads(raw)
    assert set(document) == PHASE5_TOP_LEVEL_KEYS
    assert set(document["extra"]) == set(EXTRA_KEYS) == {
        "cohort_id", "label_csv_sha256", "eval_protocol_sha256", "cohort_extractions_sha256",
        "repeat_index_base", "extraction_ids",
    }
    got = document["extra"]
    assert got["cohort_id"] == world.cohort_id
    assert got["label_csv_sha256"] == world.dataset.sha256
    assert got["eval_protocol_sha256"] == world.protocol_sha
    assert got["cohort_extractions_sha256"] == world.registry_sha
    assert got["repeat_index_base"] == 0
    all_ids = {s.slide_id for s in world.dataset.samples}
    assert set(got["extraction_ids"]) == all_ids
    assert got["extraction_ids"] == world.pins
    assert all(re.fullmatch(r"ext_[0-9a-f]{16}", v) for v in got["extraction_ids"].values())
    assert b"created_at" not in raw
    assert world.out.with_name("cv_split_v1.json.sha256").read_text() == f"{sha}  cv_split_v1.json\n"
    assert raw == cv_split_canonical_bytes(split, world.dataset, extra=extra)
    # the file round-trips through Phase 5 I/O
    loaded = load_cv_split(world.out, world.dataset)
    assert loaded.folds == split.folds and loaded.refit == split.refit and loaded.test == split.test
    assert dict(loaded.extra) == extra


def test_refit_split_comes_from_the_same_call(world, spy):
    split, _ = _build(world)
    assert len(spy) == 1
    assert isinstance(split.refit, RefitSplit) and split.refit.seed == 1337
    # the refit split is Phase 5's own, byte for byte what an independent call produces
    assert split.refit == make_cv_split(world.dataset, SITE_CV_5X3).refit
    by_id = world.dataset.by_slide_id()
    train_patients = {by_id[s].patient_id for s in split.refit.train}
    inner_patients = {by_id[s].patient_id for s in split.refit.inner_val}
    assert inner_patients and not train_patients & inner_patients  # patient-grouped
    assert set(split.refit.train) | set(split.refit.inner_val) == set(world.dev_ids)
    source = Path(cv_freeze.__file__).read_text(encoding="utf-8")
    assert source.count("make_cv_split(") == 1
    assert "RefitSplit(" not in source and "_stratified_holdout" not in source and "CVFold(" not in source


def test_split_file_has_patient_keys_not_patient_ids(world):
    split, extra = _build(world)
    write_cv_split(world.out, split, world.dataset, extra=extra)
    raw = world.out.read_text(encoding="ascii")
    assert "SYNPAT-" not in raw
    document = json.loads(raw)
    keys = document["test"]["patient_keys"]
    assert len(keys) == len(set(keys)) == document["test"]["n_patients"] == 12
    assert all(re.fullmatch(r"pat_[0-9a-f]{16}", k) for k in keys)
    by_id = world.dataset.by_slide_id()
    expected = {patient_key(world.task_id, by_id[s].patient_id) for s in world.test_ids}
    assert set(keys) == expected

