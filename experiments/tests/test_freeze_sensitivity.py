"""The patient-grouped sensitivity split of Phase 9 (09-13; FUS-05, D-39, D-43, XR-02) on a SYNTHETIC sited cohort.

``freeze_cv_split.py --grouping patient --purpose sensitivity --primary-split PATH`` freezes the second R-41
configuration through the same single Phase 5 call and canonical I/O as the primary split, on the primary's
held-out set. The cohort is the 5x3 Phase 6-shaped fixture (10 dev sites + 2 test sites, 6 patients each),
so the template protocol applies unreduced. Nothing here is a performance claim.
"""

from __future__ import annotations

import json
from pathlib import Path

from site_cohort_fixtures import build_freeze_inputs, run_freeze_cli
from wsi_ai.tasks.splits import PATIENT_SENSITIVITY_CV_5X3, load_cv_split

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
