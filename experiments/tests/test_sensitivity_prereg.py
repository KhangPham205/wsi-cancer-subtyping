"""Pre-registration and analysis of a patient-grouped sensitivity CV run (09-15; FUS-05, D-39, DR-04).

The world is the D-17 synthetic cohort (8 sites, 2 held-out, reduced 3-fold x 2-repeat CV): the primary
site-grouped split is frozen under protocol v1, amended to v2 (pilot G) and v3 (refit rule), then the
patient-grouped sensitivity split (``freeze_cv_split.py --grouping patient --purpose sensitivity``, 09-13) is
frozen under that v3 file. A V0 config whose ``cv`` block carries ``role: sensitivity`` and the primary split sha
must pass the same pre-registration and analysis as a primary run. Nothing here is a performance claim.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
import yaml
from site_cohort_fixtures import (
    make_v2_protocol,
    make_v3_protocol,
    run_cv_world,
    run_freeze_cli,
    synthetic_refit_block,
    write_v0_config,
)
from wsi_ai.runtime.paths import experiments_runs_dir

import analyze_cv
import cv_common
import run_cv

SMALL = ["--n-boot", "100", "--probe-permutations", "10"]
PATIENT_NAME = "cv_split_patient_v1.json"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fake_chain_run(world, name: str = "20260102-0000_fake_chain_aaaaaaaa") -> Path:
    """A run directory holding only the byte copy of the CURRENT protocol (enough for the v3 chain)."""
    run = experiments_runs_dir() / name
    run.mkdir(parents=True)
    (run / "eval_protocol.yaml").write_bytes(world.protocol_path.read_bytes())
    return run


def sensitivity_world(tmp_path):
    """Primary split frozen (v1), amended to v2 and v3, then the patient split frozen under the v3 protocol."""
    world = run_cv_world(tmp_path)
    done = run_freeze_cli(world)
    assert done.returncode == 0, done.stderr
    world.primary = world.out
    world.primary_sha = _sha(world.primary)
    world.v2 = make_v2_protocol(world)
    world.v3 = make_v3_protocol(world, fake_chain_run(world), refit_block=synthetic_refit_block())
    done = run_freeze_cli(
        world, "--grouping", "patient", "--purpose", "sensitivity", "--primary-split", str(world.primary)
    )
    assert done.returncode == 0, done.stderr
    world.patient = world.primary.with_name(PATIENT_NAME)
    world.patient_sha = _sha(world.patient)
    assert json.loads(done.stdout)["primary_split_sha256"] == world.primary_sha
    return world


def sensitivity_config(world, *, name: str = "v0_sensitivity.yaml", **cv_overrides) -> Path:
    """A V0 config whose ``cv`` block points at the patient split with the sensitivity role."""

    def tweak(cfg):
        cfg["cv"] = {
            "split_file": str(world.patient),
            "split_sha256": world.patient_sha,
            "role": "sensitivity",
            "primary_split_sha256": world.primary_sha,
        }
        cfg["cv"].update(cv_overrides)
        for key in [k for k, v in cfg["cv"].items() if v is _DROP]:
            del cfg["cv"][key]

    return write_v0_config(world, world.v2, name=name, tweak=tweak)


_DROP = object()


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def prereg(world, cfg_path: Path, mode: str = "cv"):
    cfg = cv_common.load_cv_config(cfg_path)
    inputs = cv_common.load_cv_inputs(cfg, cfg_path)
    return cv_common.check_preregistration(mode, inputs, cfg, cfg_path)


def prereg_error(world, cfg_path: Path, mode: str = "cv") -> cv_common.CliError:
    with pytest.raises(cv_common.CliError) as err:
        prereg(world, cfg_path, mode)
    return err.value


# ---------------------------------------------------------------- Task 1: the tracer
def test_sensitivity_v0_run_passes_preregistration_and_analysis(tmp_path, capsys):
    world = sensitivity_world(tmp_path)
    cfg_path = sensitivity_config(world)

    facts = prereg(world, cfg_path)  # role sensitivity: the amendment chain stands on the PRIMARY split
    assert facts["mode"] == "cv" and facts["protocol_version"] == 3

    assert run_cv.main(["--config", str(cfg_path), *SMALL]) == 0  # trains the reduced CV and analyses it in process
    capsys.readouterr()
    (run_dir,) = sorted(p for p in tmp_path.iterdir() if p.is_dir() and "_cv_v0_" in p.name)

    code = analyze_cv.main(["--run", run_dir.name, *SMALL])
    err = capsys.readouterr().err
    assert code == 0, err[-3000:]

    assert (run_dir / "bias" / "strata.json").is_file()
    baselines = read_json(run_dir / "bias" / "confounder_baselines.json")
    assert baselines["site_preserved_required"] is False  # a patient-grouped fold set is not site-preserved
    assert "site_id" in baselines["factors"]  # the site-only baseline is reported, not refused
    manifest = read_json(run_dir / "run_manifest.json")
    assert manifest["split"]["sha256"] == world.patient_sha  # the run is bound to the patient split, not the primary
    assert manifest["inputs"]["cv_split"]["sha256"] == world.patient_sha
