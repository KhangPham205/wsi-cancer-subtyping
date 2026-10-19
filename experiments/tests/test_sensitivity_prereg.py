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
import run_ablation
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


def assert_reason(err: cv_common.CliError, reason: str) -> None:
    """The refusal carries its own D-45 reason, and the ablation runner maps it to the same code (WR-02)."""
    assert err.payload is not None and err.payload["reason"] == reason
    mapped = run_ablation._reason_for_prereg(err)
    assert mapped.code == err.code and mapped.payload["reason"] == mapped.payload["error"] == reason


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


def test_analyze_sensitivity_run_reports_site_baseline(tmp_path, capsys, monkeypatch):
    """A sensitivity run's site-only baseline is reported (not refused); a primary run keeps the leak refusal."""
    seen: list[bool] = []
    real = analyze_cv.confounder_baselines

    def spy(*args, **kwargs):
        seen.append(kwargs["require_site_preserved"])
        return real(*args, **kwargs)

    monkeypatch.setattr(analyze_cv, "confounder_baselines", spy)
    world = sensitivity_world(tmp_path)
    assert run_cv.main(["--config", str(sensitivity_config(world)), *SMALL]) == 0
    capsys.readouterr()
    (run_dir,) = sorted(p for p in tmp_path.iterdir() if p.is_dir() and "_cv_v0_" in p.name)
    assert seen == [False]  # the run's own in-process analysis: the split is purpose sensitivity

    assert analyze_cv.main(["--run", run_dir.name, *SMALL]) == 0
    capsys.readouterr()
    assert seen == [False, False]
    baselines = read_json(run_dir / "bias" / "confounder_baselines.json")
    assert baselines["site_preserved_required"] is False
    assert isinstance(baselines["per_fold_site_auc_ok"], bool)  # computed and reported either way
    rows = baselines["factors"]["site_id"]["per_fold"]
    assert len(rows) == 6 and all({"repeat", "fold", "n_val", "auc"} <= set(r) for r in rows)
    assert "rep_0" in baselines["factors"]["site_id"]["pooled"]
    strata = read_json(run_dir / "bias" / "strata.json")
    assert "site_id" in strata  # the site stratum is analysed on the patient-grouped folds too

    # the reproducibility flag compares fold AUCs with the pilot's SITE-grouped folds: not comparable here
    repro = read_json(run_dir / "cv" / "reproducibility.json")
    assert repro["comparable"] is False and repro["flagged"] is False and "skipped_reason" in repro


def test_primary_run_analysis_keeps_the_site_leak_refusal(tmp_path, capsys, monkeypatch):
    """The prohibition of 09-15: a primary (site-grouped) split is analysed with require_site_preserved True."""
    seen: list[bool] = []
    real = analyze_cv.confounder_baselines

    def spy(*args, **kwargs):
        seen.append(kwargs["require_site_preserved"])
        return real(*args, **kwargs)

    monkeypatch.setattr(analyze_cv, "confounder_baselines", spy)
    world = run_cv_world(tmp_path)
    assert run_freeze_cli(world).returncode == 0
    world.v2 = make_v2_protocol(world)
    cfg_path = write_v0_config(world, world.v2)
    assert run_cv.main(["--config", str(cfg_path), *SMALL]) == 0
    capsys.readouterr()
    assert seen == [True]
    (run_dir,) = sorted(p for p in tmp_path.iterdir() if p.is_dir() and "_cv_v0_" in p.name)
    assert read_json(run_dir / "bias" / "confounder_baselines.json")["site_preserved_required"] is True

    # a site leak in a primary run still ends the analysis with exit 3
    def leaky(*args, **kwargs):
        raise ValueError("site baseline is not 0.5 in a site-preserved fold")

    monkeypatch.setattr(analyze_cv, "confounder_baselines", leaky)
    assert analyze_cv.main(["--run", run_dir.name, *SMALL]) == 3
    capsys.readouterr()


# ---------------------------------------------------------------- Task 2: role refusals
def test_sensitivity_split_treated_as_primary_refused(tmp_path):
    world = sensitivity_world(tmp_path)
    no_role = sensitivity_config(world, role=_DROP, primary_split_sha256=_DROP)
    err = prereg_error(world, no_role)
    assert err.code == 3 and "sensitivity split" in str(err)
    assert_reason(err, "split_config_mismatch")
    explicit = sensitivity_config(world, name="explicit_primary.yaml", role="primary")
    err = prereg_error(world, explicit)
    assert err.code == 3 and "sensitivity split" in str(err)
    assert_reason(err, "split_config_mismatch")
    for mode in ("pilot_g", "refit"):  # a sensitivity split never stands in for the primary in ANY mode
        assert prereg_error(world, no_role, mode).code in (2, 3)


def test_sensitivity_role_on_a_primary_split_refused(tmp_path):
    """T-09-50: role sensitivity on a site-grouped primary split cannot skip the site checks (exit 3)."""
    world = sensitivity_world(tmp_path)

    def tweak(cfg):
        cfg["cv"] = {
            "split_file": str(world.primary), "split_sha256": world.primary_sha,
            "role": "sensitivity", "primary_split_sha256": world.primary_sha,
        }

    cfg_path = write_v0_config(world, world.v2, name="primary_as_sensitivity.yaml", tweak=tweak)
    err = prereg_error(world, cfg_path)
    assert err.code == 3 and "purpose sensitivity" in str(err)
    assert_reason(err, "split_config_mismatch")


def test_sensitivity_requires_primary_sha_match(tmp_path):
    world = sensitivity_world(tmp_path)
    err = prereg_error(world, sensitivity_config(world, primary_split_sha256="0" * 64))
    assert err.code == 3 and "another primary split" in str(err)
    assert_reason(err, "split_sha_mismatch")
    # a missing or malformed sha is a usage error, not an integrity finding
    assert prereg_error(world, sensitivity_config(world, name="no_sha.yaml", primary_split_sha256=_DROP)).code == 2
    assert prereg_error(world, sensitivity_config(world, name="bad_sha.yaml", primary_split_sha256=7)).code == 2
    # the configured sha must also be the one the amendment recorded: another (well-formed) primary sha fails
    other = sensitivity_config(world, name="other.yaml", primary_split_sha256=world.patient_sha)
    assert prereg_error(world, other).code == 3
    assert prereg(world, sensitivity_config(world, name="ok.yaml"))["mode"] == "cv"  # control: the real one passes


def test_sensitivity_split_frozen_under_other_protocol_refused(tmp_path):
    world = sensitivity_world(tmp_path)
    document = json.loads(world.patient.read_bytes())
    document["extra"]["eval_protocol_sha256"] = "f" * 64
    world.patient.write_text(json.dumps(document, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    world.patient.with_name(PATIENT_NAME + ".sha256").write_text(
        f"{_sha(world.patient)}  {PATIENT_NAME}\n", encoding="utf-8"
    )
    world.patient_sha = _sha(world.patient)
    err = prereg_error(world, sensitivity_config(world))
    assert err.code == 3 and "not built under this protocol file" in str(err)
    assert_reason(err, "protocol_sha_mismatch")


def test_reason_code_is_explicit_not_message_text():
    """WR-02: the D-45 reason is read from the error payload, so rewording a message cannot change it."""
    err = cv_common.reasoned_error(3, "split_sha_mismatch", "some entirely reworded sentence")
    assert err.payload["reason"] == "split_sha_mismatch" and err.stderr_payload()["exit_code"] == 3
    mapped = run_ablation._reason_for_prereg(err)
    assert mapped.code == 3 and mapped.payload["reason"] == mapped.payload["error"] == "split_sha_mismatch"
    assert mapped.payload["message"] == "some entirely reworded sentence"
    # legacy payload-less messages keep the substring fallback
    legacy = run_ablation._reason_for_prereg(cv_common.CliError(3, "The shared hparams differ."))
    assert legacy.payload["reason"] == "pin_sha_mismatch"
    unknown = run_ablation._reason_for_prereg(cv_common.CliError(3, "something nobody anticipated"))
    assert unknown.payload["reason"] == "amendment_failed"


def test_refit_with_sensitivity_role_refused(tmp_path):
    world = sensitivity_world(tmp_path)
    cfg_path = sensitivity_config(world)
    for mode in ("refit", "pilot_g"):
        err = prereg_error(world, cfg_path, mode)
        assert err.code == 2 and "sensitivity" in str(err)  # T-09-51: a cv-mode role only
    assert prereg(world, cfg_path, "cv")["protocol_version"] == 3  # control


def test_unknown_role_is_a_usage_error(tmp_path):
    world = sensitivity_world(tmp_path)
    assert prereg_error(world, sensitivity_config(world, role="secondary")).code == 2


def test_primary_preregistration_unchanged_by_the_role_logic(tmp_path):
    """No ``role`` key and ``role: primary`` are the same pre-registration, and the primary mapping stays strict."""
    world = run_cv_world(tmp_path)
    assert run_freeze_cli(world).returncode == 0
    world.v2 = make_v2_protocol(world)
    plain = write_v0_config(world, world.v2)
    explicit = write_v0_config(world, world.v2, name="explicit.yaml", tweak=lambda c: c["cv"].update(role="primary"))
    assert prereg(world, plain) == prereg(world, explicit)
    for mode in ("cv", "refit"):
        assert prereg(world, plain, mode)["protocol_version"] == 2

    protocol = yaml.safe_load(world.protocol_path.read_text(encoding="utf-8"))
    cfg = cv_common.load_cv_config(plain)
    inputs = cv_common.load_cv_inputs(cfg, plain)
    assert cv_common.verify_cv_mapping(protocol, real=False, split_config=inputs.split.config) == inputs.split.config
    sensitivity = cv_common.verify_cv_mapping(protocol, real=False, split_role="sensitivity")
    assert sensitivity.grouping == "patient" and sensitivity != inputs.split.config
    with pytest.raises(cv_common.CliError) as err:  # the site-grouped split under the sensitivity mapping: refused
        cv_common.verify_cv_mapping(protocol, real=False, split_config=inputs.split.config, split_role="sensitivity")
    assert err.value.code == 3
    with pytest.raises(cv_common.CliError) as err:
        cv_common.verify_cv_mapping(protocol, real=False, split_role="other")
    assert err.value.code == 2
