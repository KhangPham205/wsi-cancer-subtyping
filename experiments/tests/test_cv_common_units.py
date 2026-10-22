"""Direct tests of the unit-loop helpers promoted into ``cv_common`` (09-14; DR-12).

``run_cv.py`` and Phase 9's ``run_ablation.py`` share these helpers, so they get their own tests next to the
Phase 7 CLI tests that already cover them end to end. The specs and inputs are tiny synthetic stand-ins
(``SimpleNamespace``); nothing here trains anything and nothing is a performance claim.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from wsi_ai.evaluation.test_lock import TestAccessRefused
from wsi_ai.models.checkpoint import CHECKPOINT_JSON
from wsi_ai.runtime.gpu_lease import GpuBusyError, GpuLeaseConfigError
from wsi_ai.training.runner import CV_UNIT_REPORT_SCHEMA, FeatureIdentityError, MissingFeaturesError

import cv_common
from cv_common import CliError

CONFIG_SHA = "a" * 64
MODEL_ID = "synthetic__r0f0"


def make_spec(unit_dir: Path, *, repeat: int = 0, fold: int = 0, model_id: str = MODEL_ID) -> SimpleNamespace:
    return SimpleNamespace(unit_dir=unit_dir, model_id=model_id, repeat=repeat, fold=fold)


def write_complete_unit(spec: SimpleNamespace, *, config_sha256: str = CONFIG_SHA) -> None:
    """A unit directory holding everything ``--resume`` reuses: report, OOF rows and the checkpoint json."""
    unit_dir = Path(spec.unit_dir)
    (unit_dir / "checkpoint" / spec.model_id).mkdir(parents=True)
    (unit_dir / "checkpoint" / spec.model_id / CHECKPOINT_JSON).write_text("{}\n", encoding="utf-8")
    (unit_dir / "report.json").write_text(
        json.dumps({"schema": CV_UNIT_REPORT_SCHEMA, "config_sha256": config_sha256}), encoding="utf-8"
    )
    (unit_dir / "oof.jsonl").write_text("", encoding="utf-8")


def test_unit_complete_requires_report_checkpoint_and_config_sha(tmp_path):
    spec = make_spec(tmp_path / "cv" / "fold_0_rep_0")
    assert cv_common.unit_complete(spec, CONFIG_SHA) is False  # nothing on disk yet

    write_complete_unit(spec)
    unit_dir = Path(spec.unit_dir)
    assert cv_common.unit_complete(spec, CONFIG_SHA) is True
    assert cv_common.unit_complete(spec, "b" * 64) is False  # a report written under a different config

    (unit_dir / "failure.json").write_text("{}\n", encoding="utf-8")
    assert cv_common.unit_complete(spec, CONFIG_SHA) is False  # a recorded divergence is never reusable
    (unit_dir / "failure.json").unlink()
    assert cv_common.unit_complete(spec, CONFIG_SHA) is True

    (unit_dir / "oof.jsonl").unlink()
    assert cv_common.unit_complete(spec, CONFIG_SHA) is False
    (unit_dir / "oof.jsonl").write_text("", encoding="utf-8")
    assert cv_common.unit_complete(spec, CONFIG_SHA) is True

    (unit_dir / "checkpoint" / spec.model_id / CHECKPOINT_JSON).unlink()
    assert cv_common.unit_complete(spec, CONFIG_SHA) is False
    (unit_dir / "checkpoint" / spec.model_id / CHECKPOINT_JSON).write_text("{}\n", encoding="utf-8")
    assert cv_common.unit_complete(spec, CONFIG_SHA) is True

    (unit_dir / "report.json").unlink()
    assert cv_common.unit_complete(spec, CONFIG_SHA) is False  # no report


def test_unit_complete_rejects_a_report_of_another_schema_or_shape(tmp_path):
    spec = make_spec(tmp_path / "cv" / "fold_0_rep_0")
    write_complete_unit(spec)
    report = Path(spec.unit_dir) / "report.json"
    report.write_text(json.dumps({"schema": "other/1.0", "config_sha256": CONFIG_SHA}), encoding="utf-8")
    assert cv_common.unit_complete(spec, CONFIG_SHA) is False
    report.write_text("[]", encoding="utf-8")
    assert cv_common.unit_complete(spec, CONFIG_SHA) is False
    report.write_text("{not json", encoding="utf-8")
    assert cv_common.unit_complete(spec, CONFIG_SHA) is False


def test_reset_unit_dir_refuses_outside_cv_dir(tmp_path):
    cv_dir = tmp_path / "run" / "cv"
    cv_dir.mkdir(parents=True)
    outside = tmp_path / "run" / "elsewhere" / "fold_0_rep_0"
    outside.mkdir(parents=True)
    keep = outside / "keep.txt"
    keep.write_text("must survive", encoding="utf-8")

    with pytest.raises(CliError) as refused:
        cv_common.reset_unit_dir(make_spec(outside), cv_dir)
    assert refused.value.code == cv_common.EXIT_INTEGRITY == 3
    assert keep.read_text(encoding="utf-8") == "must survive"

    # the cv directory itself is not a unit directory either
    with pytest.raises(CliError) as refused_cv:
        cv_common.reset_unit_dir(make_spec(cv_dir), cv_dir)
    assert refused_cv.value.code == 3
    assert cv_dir.is_dir()

    # a sibling that merely shares the name prefix is outside too (no string-prefix containment)
    sibling = tmp_path / "run" / "cv_other" / "fold_0_rep_0"
    sibling.mkdir(parents=True)
    with pytest.raises(CliError) as refused_sibling:
        cv_common.reset_unit_dir(make_spec(sibling), cv_dir)
    assert refused_sibling.value.code == 3
    assert sibling.is_dir()

    # a `..` escape is resolved before the check
    with pytest.raises(CliError) as refused_dotdot:
        cv_common.reset_unit_dir(make_spec(cv_dir / ".." / "elsewhere" / "fold_0_rep_0"), cv_dir)
    assert refused_dotdot.value.code == 3
    assert keep.is_file()

    # a unit inside the cv directory is removed; an absent one is a no-op
    inside = cv_dir / "fold_0_rep_0"
    (inside / "checkpoint").mkdir(parents=True)
    (inside / "report.json").write_text("{}", encoding="utf-8")
    cv_common.reset_unit_dir(make_spec(inside), cv_dir)
    assert not inside.exists()
    cv_common.reset_unit_dir(make_spec(inside), cv_dir)
    assert cv_dir.is_dir()


def oof_row(repeat: int, fold: int, slide_id: str) -> dict:
    return {"repeat": repeat, "fold": fold, "slide_id": slide_id, "prob": [0.4, 0.6]}


def aggregate_world(tmp_path, per_unit_rows, *, dev_ids, n_folds):
    """Per-unit ``oof.jsonl`` files under ``<run>/cv`` plus the minimal inputs stub ``aggregate_oof`` reads."""
    run_dir = tmp_path / "run"
    specs = []
    for (repeat, fold), rows in per_unit_rows.items():
        spec = make_spec(run_dir / "cv" / f"fold_{fold}_rep_{repeat}", repeat=repeat, fold=fold)
        spec.unit_dir.mkdir(parents=True)
        cv_common.write_jsonl_atomic(spec.unit_dir / "oof.jsonl", rows)
        specs.append(spec)
    inputs = SimpleNamespace(dev_ids=list(dev_ids), split=SimpleNamespace(config=SimpleNamespace(n_folds=n_folds)))
    return run_dir, specs, inputs


def test_aggregate_oof_sorted_and_one_row_per_dev_slide(tmp_path):
    # Units are given out of order and each unit's rows are shuffled: the output must be sorted by
    # (repeat, fold, slide), one row per development slide in each repeat.
    per_unit = {
        (1, 1): [oof_row(1, 1, "s4"), oof_row(1, 1, "s3")],
        (0, 1): [oof_row(0, 1, "s4"), oof_row(0, 1, "s3")],
        (0, 0): [oof_row(0, 0, "s2"), oof_row(0, 0, "s1")],
        (1, 0): [oof_row(1, 0, "s2"), oof_row(1, 0, "s1")],
    }
    run_dir, specs, inputs = aggregate_world(tmp_path, per_unit, dev_ids=["s1", "s2", "s3", "s4"], n_folds=2)

    rows = cv_common.aggregate_oof(run_dir, specs, inputs)

    keys = [(r["repeat"], r["fold"], r["slide_id"]) for r in rows]
    assert keys == sorted(keys)
    assert keys == [
        (0, 0, "s1"), (0, 0, "s2"), (0, 1, "s3"), (0, 1, "s4"),
        (1, 0, "s1"), (1, 0, "s2"), (1, 1, "s3"), (1, 1, "s4"),
    ]  # fmt: skip
    written = cv_common.read_jsonl(run_dir / "cv" / "oof_predictions.jsonl")
    assert written == rows
    assert not list((run_dir / "cv").glob("*.tmp*"))  # the atomic write left no temporary file behind


def test_aggregate_oof_duplicate_slide_in_a_repeat_is_an_integrity_error(tmp_path):
    per_unit = {
        (0, 0): [oof_row(0, 0, "s1"), oof_row(0, 0, "s2")],
        (0, 1): [oof_row(0, 1, "s2"), oof_row(0, 1, "s3")],  # s2 again in repeat 0
    }
    run_dir, specs, inputs = aggregate_world(tmp_path, per_unit, dev_ids=["s1", "s2", "s3"], n_folds=2)
    with pytest.raises(CliError) as error:
        cv_common.aggregate_oof(run_dir, specs, inputs)
    assert error.value.code == cv_common.EXIT_INTEGRITY == 3
    assert not (run_dir / "cv" / "oof_predictions.jsonl").exists()


def test_aggregate_oof_refuses_rows_outside_dev_and_incomplete_coverage(tmp_path):
    outside = {(0, 0): [oof_row(0, 0, "s1"), oof_row(0, 0, "test_slide")]}
    run_dir, specs, inputs = aggregate_world(tmp_path / "a", outside, dev_ids=["s1", "s2"], n_folds=2)
    with pytest.raises(CliError) as outside_error:
        cv_common.aggregate_oof(run_dir, specs, inputs)
    assert outside_error.value.code == 3

    # every fold of the repeat present but one development slide never predicted
    partial = {(0, 0): [oof_row(0, 0, "s1")], (0, 1): [oof_row(0, 1, "s2")]}
    run_dir, specs, inputs = aggregate_world(tmp_path / "b", partial, dev_ids=["s1", "s2", "s3"], n_folds=2)
    with pytest.raises(CliError) as partial_error:
        cv_common.aggregate_oof(run_dir, specs, inputs)
    assert partial_error.value.code == 3

    # a repeat with fewer folds than n_folds is a partial run: aggregated as it stands, no coverage claim
    run_dir, specs, inputs = aggregate_world(tmp_path / "c", {(0, 0): [oof_row(0, 0, "s1")]}, dev_ids=["s1", "s2"], n_folds=2)
    assert [r["slide_id"] for r in cv_common.aggregate_oof(run_dir, specs, inputs)] == ["s1"]


@pytest.mark.parametrize(
    ("exc", "code", "name"),
    [
        (GpuBusyError("gpu is busy", reason="lease_held"), 5, "gpu_busy"),
        (TestAccessRefused("refused", reason_code="test_lock_changed", access_count=1), 4, "test_access_refused"),
        (MissingFeaturesError(3, {"dev": ["s1", "s2", "s3"]}), 6, "missing_features"),
        (FeatureIdentityError("mixed"), 3, "integrity"),
        (GpuLeaseConfigError("bad lease config"), 2, "config"),
        (ValueError("bad value"), 2, "config"),
    ],
)
def test_runtime_errors_maps_exit_codes(exc, code, name):
    with pytest.raises(CliError) as error, cv_common.runtime_errors():
        raise exc
    assert error.value.code == code
    payload = error.value.stderr_payload()
    assert payload["error"] == name
    if name == "missing_features":
        assert payload["n_missing"] == 3
        assert "s1" not in json.dumps(payload)  # counts only, never slide ids
    if name == "test_access_refused":
        assert payload["reason_code"] == "test_lock_changed"
    if name == "gpu_busy":
        assert payload["reason"] == "lease_held"


def test_runtime_errors_lets_unmapped_exceptions_through():
    with pytest.raises(RuntimeError, match="unmapped"), cv_common.runtime_errors():
        raise RuntimeError("unmapped")
    with cv_common.runtime_errors():
        pass  # no exception: a no-op
