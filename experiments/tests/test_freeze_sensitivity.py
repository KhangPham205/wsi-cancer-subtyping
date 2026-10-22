"""The patient-grouped sensitivity split of Phase 9 (09-13; FUS-05, D-39, D-43, XR-02) on a SYNTHETIC sited cohort.

``freeze_cv_split.py --grouping patient --purpose sensitivity --primary-split PATH`` freezes the second R-41
configuration through the same single Phase 5 call and canonical I/O as the primary split, on the primary's
held-out set. The cohort is the 5x3 Phase 6-shaped fixture (10 dev sites + 2 test sites, 6 patients each),
so the template protocol applies unreduced. Nothing here is a performance claim.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from site_cohort_fixtures import build_freeze_inputs, run_freeze_cli
from wsi_ai.tasks import cv_freeze
from wsi_ai.tasks.cv_freeze import build_frozen_split
from wsi_ai.tasks.splits import (
    PATIENT_SENSITIVITY_CV_5X3,
    CVConfig,
    RefitSplit,
    load_cv_split,
    write_cv_split,
)

import freeze_cv_split

PATIENT_NAME = "cv_split_patient_v1.json"
PATIENT_RUN_ID = "tcga_nsclc_cv_split_patient_v1"


def frozen_primary(tmp_path: Path):
    """The 5x3 world with its primary (site-grouped) split frozen."""
    world = build_freeze_inputs(tmp_path)
    done = run_freeze_cli(world)
    assert done.returncode == 0, done.stderr
    world.primary = world.out
    world.patient_out = world.out.with_name(PATIENT_NAME)
    return world


def patient_args(world) -> list[str]:
    return ["--grouping", "patient", "--purpose", "sensitivity", "--primary-split", str(world.primary)]


def test_patient_freeze_then_verify_tracer(tmp_path):
    world = frozen_primary(tmp_path)

    done = run_freeze_cli(world, *patient_args(world))
    assert done.returncode == 0, done.stderr
    summary = json.loads(done.stdout)
    assert summary["mode"] == "freeze" and summary["grouping"] == "patient" and summary["purpose"] == "sensitivity"

    # the file and its Phase 5 sidecar sit under the (test-isolated) splits dir, next to the primary split
    sidecar = world.patient_out.with_name(PATIENT_NAME + ".sha256")
    assert world.patient_out.is_file() and sidecar.is_file()
    assert world.patient_out.parent == world.primary.parent

    verified = run_freeze_cli(world, *patient_args(world), "--verify")
    assert verified.returncode == 0, verified.stderr
    assert json.loads(verified.stdout)["verified"] is True

    split = load_cv_split(world.patient_out, world.dataset)
    assert split.extra["purpose"] == "sensitivity"
    primary_sha = json.loads(done.stdout)["primary_split_sha256"]
    assert split.extra["primary_split_sha256"] == primary_sha

    # its own run manifest, not the primary's
    manifest = json.loads((tmp_path / PATIENT_RUN_ID / "run_manifest.json").read_text())
    assert manifest["kind"] == "freeze_split"
    assert manifest["provenance"]["purpose"] == "sensitivity"
    assert manifest["provenance"]["primary_split_sha256"] == primary_sha
    assert manifest["split"]["test_set_sha256"] == split.test_set_sha256
    assert (tmp_path / "tcga_nsclc_cv_split_v1" / "run_manifest.json").is_file()  # the primary's is untouched

    # the primary is untouched
    assert load_cv_split(world.primary, world.dataset).extra.get("purpose") is None
    assert PATIENT_SENSITIVITY_CV_5X3.grouping == split.config.grouping == "patient"


@pytest.fixture
def spy(monkeypatch: pytest.MonkeyPatch) -> list[SimpleNamespace]:
    """Record every ``make_cv_split`` call made through the ``cv_freeze`` namespace (the one Phase 5 call site)."""
    calls: list[SimpleNamespace] = []
    real = cv_freeze.make_cv_split

    def recording(dataset, config):
        calls.append(SimpleNamespace(dataset=dataset, config=config))
        return real(dataset, config)

    monkeypatch.setattr(cv_freeze, "make_cv_split", recording)
    return calls


def main_args(world, *extra: str) -> list[str]:
    return [
        "--task-config", str(world.task_path),
        "--protocol", str(world.protocol_path),
        "--extractions", str(world.registry_path),
        *extra,
    ]


def run_main(world, capsys, *extra: str) -> tuple[int, str, str]:
    """``freeze_cv_split.main`` in process (so the spy sees the call); returns ``(exit code, stdout, stderr)``."""
    code = freeze_cv_split.main(main_args(world, *extra))
    out = capsys.readouterr()
    return code, out.out, out.err


def test_sensitivity_split_single_phase5_call_and_byte_identical(tmp_path, capsys, spy):
    world = frozen_primary(tmp_path)
    primary_doc = json.loads(world.primary.read_bytes())
    assert spy == []  # the primary was frozen in another process

    code, out, err = run_main(world, capsys, *patient_args(world))
    assert code == 0, err
    assert json.loads(out)["grouping"] == "patient"

    # exactly ONE Phase 5 call, with the patient configuration the protocol's overlay names (never spelled out here)
    assert len(spy) == 1
    (call,) = spy
    want = CVConfig.from_protocol_cv(world.protocol["cv"], sensitivity=True)
    assert call.config == want == PATIENT_SENSITIVITY_CV_5X3  # the 5x3 template protocol is unreduced
    assert call.dataset is not None and sum(1 for s in call.dataset.samples if s.split == "test") == len(world.test_ids)

    split = load_cv_split(world.patient_out, world.dataset)
    assert split.config == want
    assert len(split.folds) == split.config.n_folds * split.config.n_repeats == 15
    assert isinstance(split.refit, RefitSplit) and split.refit.seed == 1337  # one refit split
    assert [f.unit_seed for f in split.folds] == [1337 + 100 * f.repeat + f.fold for f in split.folds]
    document = json.loads(world.patient_out.read_bytes())
    assert document["test"]["slide_ids_sha256"] == primary_doc["test"]["slide_ids_sha256"]  # same TestLock key
    assert list(split.test) == world.test_ids
    assert document["grouping"] == "patient"

    # load -> write reproduces identical bytes
    again = tmp_path / "again" / PATIENT_NAME
    write_cv_split(again, split, world.dataset, extra=dict(split.extra))
    assert again.read_bytes() == world.patient_out.read_bytes()

    # --verify rebuilds through the same single call and exits 0
    spy.clear()
    code, out, err = run_main(world, capsys, *patient_args(world), "--verify")
    assert code == 0, err
    assert json.loads(out)["verified"] is True
    assert len(spy) == 1 and spy[0].config == want


def test_patient_freeze_requires_primary_split(tmp_path):
    world = frozen_primary(tmp_path)
    missing = run_freeze_cli(world, "--grouping", "patient", "--purpose", "sensitivity")
    assert missing.returncode == 2, missing.stderr
    error = json.loads(missing.stderr)
    assert set(error) == {"error", "message", "exit_code"} and error["exit_code"] == 2
    wrong_purpose = run_freeze_cli(
        world, "--grouping", "patient", "--purpose", "primary", "--primary-split", str(world.primary)
    )
    assert wrong_purpose.returncode == 2, wrong_purpose.stderr
    # the converse combinations are refused too: the site (primary) mode takes neither flag
    for extra in (("--purpose", "sensitivity"), ("--primary-split", str(world.primary))):
        stray = run_freeze_cli(world, "--verify", *extra)
        assert stray.returncode == 2, (extra, stray.stderr)
    assert not world.patient_out.exists()
    assert not (tmp_path / PATIENT_RUN_ID).exists()


def test_patient_freeze_refuses_primary_sha_mismatch(tmp_path):
    world = frozen_primary(tmp_path)
    sidecar = world.primary.with_name(world.primary.name + ".sha256")
    good = sidecar.read_text(encoding="utf-8")

    sidecar.write_text(("0" if good[0] != "0" else "1") + good[1:], encoding="utf-8")  # edited sidecar
    edited = run_freeze_cli(world, *patient_args(world))
    assert edited.returncode == 3, edited.stderr
    assert json.loads(edited.stderr)["error"] == "primary_split_mismatch"

    sidecar.unlink()  # no sidecar at all
    assert run_freeze_cli(world, *patient_args(world)).returncode == 3

    sidecar.write_text(good, encoding="utf-8")  # sidecar restored, file edited behind it
    raw = world.primary.read_bytes()
    world.primary.write_bytes(raw.replace(b"ext_", b"exu_", 1))
    changed = run_freeze_cli(world, *patient_args(world))
    assert changed.returncode == 3 and json.loads(changed.stderr)["error"] == "primary_split_mismatch"

    assert not world.patient_out.exists() and not (tmp_path / PATIENT_RUN_ID).exists()


def test_patient_freeze_never_overwrites(tmp_path):
    world = frozen_primary(tmp_path)
    assert run_freeze_cli(world, *patient_args(world)).returncode == 0
    frozen = world.patient_out.read_bytes()
    again = run_freeze_cli(world, *patient_args(world))
    assert again.returncode == 3, again.stderr
    assert json.loads(again.stderr)["error"] == "split_exists"
    assert world.patient_out.read_bytes() == frozen
    # a sensitivity split is no primary: it cannot be the base of another one
    other = world.patient_out.with_name("other_patient.json")
    as_primary = run_freeze_cli(
        world, "--grouping", "patient", "--purpose", "sensitivity",
        "--primary-split", str(world.patient_out), "--out", str(other),
    )
    assert as_primary.returncode == 3 and json.loads(as_primary.stderr)["error"] == "primary_split_mismatch"
    assert not other.exists()


def test_sensitivity_assertions_refuse_config_drift_and_another_test_set(tmp_path):
    world = frozen_primary(tmp_path)
    primary = load_cv_split(world.primary, world.dataset)
    patient, _ = build_frozen_split(
        world.dataset, world.protocol, world.registry,
        protocol_sha256=world.protocol_sha, extractions_sha256=world.registry_sha, sensitivity=True,
    )
    freeze_cv_split._assert_sensitivity_matches_primary(patient, primary)  # the honest pair passes

    drifted = SimpleNamespace(
        config=dataclasses.replace(patient.config, seed=patient.config.seed + 1),
        test_set_sha256=patient.test_set_sha256,
    )
    with pytest.raises(freeze_cv_split.CliError) as drift:
        freeze_cv_split._assert_sensitivity_matches_primary(drifted, primary)
    assert drift.value.code == 3 and drift.value.error == "split_config_drift"

    moved = SimpleNamespace(config=patient.config, test_set_sha256="ab" * 32)
    with pytest.raises(freeze_cv_split.CliError) as test_set:
        freeze_cv_split._assert_sensitivity_matches_primary(moved, primary)
    assert test_set.value.code == 3 and test_set.value.error == "test_set_mismatch"
