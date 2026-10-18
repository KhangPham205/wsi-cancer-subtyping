"""The frozen site-preserved CV split (07-08; BAS-02, D-13, R-41, XR-02).

Everything runs on SYNTHETIC site cohorts (``SYNPAT-...`` patients, ``slide_`` ids built from ``synthetic/``
refs); nothing here is a performance claim and nothing identifies a TCGA slide or patient.
"""

from __future__ import annotations

import copy
import dataclasses
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from site_cohort_fixtures import build_freeze_inputs, phase6_shaped_rows, run_freeze_cli
from wsi_ai.tasks import cv_freeze
from wsi_ai.tasks.cv_freeze import (
    EXTRA_KEYS,
    FrozenSplitConfigError,
    FrozenSplitIntegrityError,
    assert_frozen_split,
    build_frozen_split,
    verify_frozen_split,
)
from wsi_ai.tasks.labels import patient_key
from wsi_ai.tasks.splits import (
    PATIENT_SENSITIVITY_CV_5X3,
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



# --------------------------------------------------------------------------- Task 2: re-assertions, drift, hook
def _assert(world, split, *, registry=None, expected_folds=15):
    assert_frozen_split(
        split, world.dataset, registry if registry is not None else world.registry, expected_folds=expected_folds
    )


def _edit_fold(split, repeat, fold, **changes):
    folds = tuple(
        dataclasses.replace(f, **changes) if (f.repeat, f.fold) == (repeat, fold) else f for f in split.folds
    )
    return dataclasses.replace(split, folds=folds)


def _val_train_swap(world, split, *, label_val, label_train, count):
    """Swap ``count`` val slides of class ``label_val`` with ``count`` train slides of class ``label_train``
    in repeat 0 fold 0, picking train slides from sites other than the moved val slides' sites."""
    by_id = world.dataset.by_slide_id()
    fold = split.fold(0, 0)
    out = [s for s in fold.val if by_id[s].class_label == label_val][:count]
    out_sites = {by_id[s].site_id for s in out}
    into = [s for s in fold.train if by_id[s].class_label == label_train and by_id[s].site_id not in out_sites][:count]
    assert len(out) == len(into) == count
    val = tuple(sorted((set(fold.val) - set(out)) | set(into)))
    train = tuple(sorted((set(fold.train) - set(into)) | set(out)))
    return _edit_fold(split, 0, 0, val=val, train=train)


def test_assertions_detect_site_leak_test_in_fold_and_imbalance(world):
    split, _ = _build(world)
    _assert(world, split)  # the untouched freeze passes every rule
    by_id = world.dataset.by_slide_id()

    # (1) a site on both sides: swap two same-class slides of different sites between train and val
    leaked = _val_train_swap(world, split, label_val="LUAD", label_train="LUAD", count=1)
    with pytest.raises(FrozenSplitIntegrityError, match="site-disjointness"):
        _assert(world, leaked)

    # (2) a held-out slide inside a fold
    fold = split.fold(0, 1)
    contaminated = _edit_fold(split, 0, 1, train=tuple(fold.train) + (world.test_ids[0],))
    with pytest.raises(FrozenSplitIntegrityError, match="test slides inside a fold"):
        _assert(world, contaminated)

    # (3) |LUAD - LUSC| = 4 in one val fold (8 vs 4)
    skewed = _val_train_swap(world, split, label_val="LUSC", label_train="LUAD", count=2)
    counts = {c: sum(1 for s in skewed.fold(0, 0).val if by_id[s].class_label == c) for c in ("LUAD", "LUSC")}
    assert abs(counts["LUAD"] - counts["LUSC"]) == 4
    with pytest.raises(FrozenSplitIntegrityError, match="class balance"):
        _assert(world, skewed)

    # (4) one fold far above the mean: move a whole site from fold 1's val into fold 0's val (18 vs mean 12)
    site = min({by_id[s].site_id for s in split.fold(0, 1).val})
    moved = {s for s in split.fold(0, 1).val if by_id[s].site_id == site}
    f0, f1 = split.fold(0, 0), split.fold(0, 1)
    big = _edit_fold(
        _edit_fold(
            split, 0, 0,
            val=tuple(sorted(set(f0.val) | moved)),
            train=tuple(sorted(set(f0.train) - moved)),
            inner_val=tuple(sorted(set(f0.inner_val) - moved)),
        ),
        0, 1,
        val=tuple(sorted(set(f1.val) - moved)),
        train=tuple(sorted(set(f1.train) | moved)),
    )
    with pytest.raises(FrozenSplitIntegrityError, match="fold sizes"):
        _assert(world, big)

    # (5) a slide without a pinned extraction_id
    pruned = copy.deepcopy(world.registry)
    pruned["slides"] = pruned["slides"][1:]
    with pytest.raises(FrozenSplitIntegrityError, match="extraction pin"):
        _assert(world, split, registry=pruned)

    # the fold count is part of the contract (15 for the real cohort)
    with pytest.raises(FrozenSplitIntegrityError, match="outer folds"):
        _assert(world, split, expected_folds=6)
    # messages carry rule names and counts, never ids
    try:
        _assert(world, leaked)
    except FrozenSplitIntegrityError as exc:
        assert "slide_" not in str(exc) and "SYNPAT" not in str(exc) and "pat_" not in str(exc)


@pytest.mark.parametrize("what", ["seed", "reduced", "grouping"])
def test_protocol_cv_drift_exit_2(tmp_path, spy, what):
    """Library level (the CLI maps FrozenSplitConfigError to exit 2): a real cohort cannot drift from R-41."""

    def tweak(data):
        if what == "seed":  # the whole block is self-consistent, only the seed differs
            data["cv"]["seed"] = 1338
            data["cv"]["refit"]["seed"] = 1338
        elif what == "grouping":
            data["cv"]["grouping"] = "patient"

    rows = phase6_shaped_rows(n_dev_sites=6, n_folds=3) if what == "reduced" else None
    world = build_freeze_inputs(tmp_path, rows, synthetic=False, reduced=(what == "reduced"), tweak=tweak)
    with pytest.raises(FrozenSplitConfigError, match=r"drifted from the frozen configuration"):
        _build(world)
    assert spy == []  # refused before any split is built
    # CLI level: exit 2 with one JSON error object on stderr, and nothing is written
    done = run_freeze_cli(world)
    assert done.returncode == 2, done.stderr
    error = json.loads(done.stderr)
    assert error["error"] == "protocol_drift" and error["exit_code"] == 2
    assert not world.out.exists()
    # the same block is allowed for a synthetic fixture (SYNTHETIC-TESTED may use the reduced shape)
    if what == "reduced":
        synthetic = build_freeze_inputs(tmp_path / "syn", rows, synthetic=True, reduced=True)
        split, _ = _build(synthetic)
        assert len(split.folds) == 6 and len(spy) == 1


def test_sensitivity_hook_uses_patient_config_same_test_hash(tmp_path, spy):
    world = build_freeze_inputs(tmp_path, synthetic=False)  # a real cohort: equality with R-41 is enforced
    primary, _ = _build(world)
    patient, extra = _build(world, sensitivity=True)
    assert len(spy) == 2  # one call per freeze
    assert spy[0].config == SITE_CV_5X3 and spy[1].config == PATIENT_SENSITIVITY_CV_5X3
    assert patient.config.grouping == "patient" and patient.config.fold_columns is None
    assert patient.test_set_sha256 == primary.test_set_sha256 == set_sha256(world.test_ids)
    assert len(patient.folds) == 15 and set(extra) == set(EXTRA_KEYS)
    _assert(world, patient)


def test_build_frozen_split_extra_fields_merged_and_conflicts_refused(world):
    plain, plain_extra = _build(world)
    none_split, none_extra = build_frozen_split(
        world.dataset, world.protocol, world.registry,
        protocol_sha256=world.protocol_sha, extractions_sha256=world.registry_sha, extra_fields=None,
    )
    assert none_extra == plain_extra and set(none_extra) == set(EXTRA_KEYS)
    assert cv_split_canonical_bytes(none_split, world.dataset, extra=none_extra) == cv_split_canonical_bytes(
        plain, world.dataset, extra=plain_extra
    )  # None changes no byte (DR-05)

    fields = {"purpose": "sensitivity", "primary_split_sha256": "ab" * 32}
    kwargs = {"protocol_sha256": world.protocol_sha, "extractions_sha256": world.registry_sha}
    split, extra = build_frozen_split(world.dataset, world.protocol, world.registry, extra_fields=fields, **kwargs)
    assert set(extra) == set(EXTRA_KEYS) | set(fields)  # merged next to the Phase 7 keys
    assert {k: extra[k] for k in EXTRA_KEYS} == plain_extra and extra["purpose"] == "sensitivity"
    assert fields == {"purpose": "sensitivity", "primary_split_sha256": "ab" * 32}  # the caller's mapping is not touched

    for taken in EXTRA_KEYS:  # an existing key is refused, whatever its value
        with pytest.raises(FrozenSplitConfigError):
            build_frozen_split(world.dataset, world.protocol, world.registry, extra_fields={taken: "x"}, **kwargs)

    # verify takes the same fields: bytes written with them verify only with them
    write_cv_split(world.out, split, world.dataset, extra=extra)
    assert verify_frozen_split(
        world.out, world.dataset, world.protocol, world.registry, extra_fields=fields, **kwargs
    ) is True
    assert verify_frozen_split(world.out, world.dataset, world.protocol, world.registry, **kwargs) is False


def test_build_refuses_inputs_of_another_cohort(world):
    other = copy.deepcopy(world.registry)
    other["dataset_sha256"] = "00" * 32
    with pytest.raises(FrozenSplitIntegrityError, match="registry dataset_sha256"):
        build_frozen_split(
            world.dataset, world.protocol, other,
            protocol_sha256=world.protocol_sha, extractions_sha256=world.registry_sha,
        )
    short = copy.deepcopy(world.registry)
    short["slides"] = short["slides"][2:]
    with pytest.raises(FrozenSplitIntegrityError, match="unpinned slide"):
        build_frozen_split(
            world.dataset, world.protocol, short,
            protocol_sha256=world.protocol_sha, extractions_sha256=world.registry_sha,
        )
    protocol = {**world.protocol, "label_csv_sha256": "11" * 32}
    with pytest.raises(FrozenSplitIntegrityError, match="protocol label_csv_sha256"):
        build_frozen_split(
            world.dataset, protocol, world.registry,
            protocol_sha256=world.protocol_sha, extractions_sha256=world.registry_sha,
        )


def test_verify_frozen_split_is_a_byte_comparison(world):
    split, extra = _build(world)
    write_cv_split(world.out, split, world.dataset, extra=extra)
    kwargs = {"protocol_sha256": world.protocol_sha, "extractions_sha256": world.registry_sha}
    assert verify_frozen_split(world.out, world.dataset, world.protocol, world.registry, **kwargs) is True
    # a changed provenance sha (another protocol file) rebuilds different bytes
    other = {"protocol_sha256": "22" * 32, "extractions_sha256": world.registry_sha}
    assert verify_frozen_split(world.out, world.dataset, world.protocol, world.registry, **other) is False
    # a structurally valid file with one changed pin is a byte difference, not an exception
    raw = world.out.read_bytes()
    index = raw.index(b'"ext_') + 6
    world.out.write_bytes(raw[:index] + (b"0" if raw[index:index + 1] != b"0" else b"1") + raw[index + 1:])
    assert verify_frozen_split(world.out, world.dataset, world.protocol, world.registry, **kwargs) is False


# --------------------------------------------------------------------------- Task 3: the CLI
def test_freeze_verify_byte_identical_via_phase5_bytes(world, tmp_path):
    other_cwd = tmp_path / "elsewhere"
    other_cwd.mkdir()
    done = run_freeze_cli(world, cwd=other_cwd)  # paths never depend on the working directory
    assert done.returncode == 0, done.stderr
    summary = json.loads(done.stdout)
    assert summary["mode"] == "freeze" and summary["honesty_level"] == "SYNTHETIC-TESTED"
    assert summary["n_outer_folds"] == 15 and summary["n_test_slides"] == 12 and summary["n_dev_slides"] == 60
    assert summary["n_extraction_pins"] == 72
    # the file is exactly Phase 5's canonical bytes of a fresh in-process build
    split, extra = _build(world)
    raw = world.out.read_bytes()
    assert raw == cv_split_canonical_bytes(split, world.dataset, extra=extra)
    sha = world.out.with_name("cv_split_v1.json.sha256").read_text()
    assert sha == f"{summary['split_sha256']}  cv_split_v1.json\n"
    assert sorted(p.name for p in world.out.parent.iterdir()) == [
        "cohort_extractions_v1.json", "cohort_extractions_v1.json.sha256", "cv_split_v1.json", "cv_split_v1.json.sha256",
    ]
    # --verify in a fresh subprocess
    ok = run_freeze_cli(world, "--verify", cwd=other_cwd)
    assert ok.returncode == 0, ok.stderr
    assert json.loads(ok.stdout)["verified"] is True
    assert world.out.read_bytes() == raw  # verify never writes
    # a one-byte change anywhere is exit 3: a pin inside extra (valid JSON) and a held-out slide id
    for needle, offset in ((b'"ext_', 6), (b'"slide_ids": [', 20)):
        index = raw.index(needle) + offset
        flipped = raw[:index] + (b"0" if raw[index:index + 1] != b"0" else b"1") + raw[index + 1:]
        world.out.write_bytes(flipped)
        bad = run_freeze_cli(world, "--verify", cwd=other_cwd)
        assert bad.returncode == 3, (needle, bad.stderr)
        assert json.loads(bad.stderr)["exit_code"] == 3
        world.out.write_bytes(raw)
    assert run_freeze_cli(world, "--verify", cwd=other_cwd).returncode == 0
    # the file is only ever serialised by Phase 5
    assert "json.dump" not in Path(cv_freeze.__file__).read_text(encoding="utf-8")


def test_freeze_cli_refuses_inputs_that_do_not_match(world, tmp_path):
    # --out outside the splits directory is a configuration error and nothing is written there
    outside = tmp_path / "elsewhere" / "cv_split_v1.json"
    done = run_freeze_cli(world, "--out", str(outside))
    assert done.returncode == 2 and not outside.exists()
    # a registry that differs from its sidecar is an integrity error (exit 3)
    registry = world.registry_path
    registry.write_bytes(registry.read_bytes().replace(b"ext_", b"exu_", 1))
    done = run_freeze_cli(world)
    assert done.returncode == 3 and json.loads(done.stderr)["error"] == "registry_sha_mismatch"
    assert not world.out.exists()
