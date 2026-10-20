"""``refit_model.py`` and ``register_model.py`` (07-18; D-28..D-31) on a SYNTHETIC site cohort.

The chain is freeze -> pilot (fixture) -> v2 -> ``run_cv.py`` (CV mode) -> ``analyze_cv.py`` -> ``refit_model.py`` ->
``register_model.py``. The synthetic cohort has placeholder feature identities, so the chain itself runs with
synthetic provenance and every manifest says SYNTHETIC-TESTED. The registration tests that need a model card of a
trained checkpoint use :func:`as_trained`, a COPY of the refit checkpoint whose contract says trained provenance
(the weights, hence ``weights_sha256``, are untouched); registering it needs ``--allow-synthetic`` because the runs
behind it are SYNTHETIC-TESTED. Nothing here is a performance claim, and no test touches the live protocol, the V0
config or the real split.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path

import analyze_cv
import cv_common
import pytest
import refit_model
import register_model
import yaml
from site_cohort_fixtures import (
    IMPOSSIBLE_GUARD,
    make_v2_protocol,
    make_v3_protocol,
    run_cv_world,
    run_freeze_cli,
    synthetic_refit_block,
    write_v0_config,
)
from test_run_cv import SMALL, bump_lock_from_second_read, cv_run_dirs, run_main
from wsi_ai.datasets import tcga_nsclc
from wsi_ai.evaluation.refit_rule import refit_epochs
from wsi_ai.runtime.paths import experiments_runs_dir

TRAINED = "trained_on_labeled_data"
SYNTHETIC = "synthetic_test_fixture"


# --------------------------------------------------------------------------- the synthetic chain
def _document_task(world) -> None:
    """Give the synthetic task the public dataset block a model card is built from (still SYNTHETIC)."""
    task = yaml.safe_load(world.task_path.read_text(encoding="utf-8"))
    task["label_source"] = "Synthetic labels (test fixture)"
    task["class_display_names"] = tcga_nsclc.CLASS_DISPLAY_NAMES
    task["dataset"].update(
        {
            "name": "synthetic_site_cohort",
            "source": "Synthetic test fixture",
            "gdc_data_release": "0.0",
            "dbgap_accession": "phs000000",
            "counts": {
                "patients": len(world.dataset.samples),
                "slides": len(world.dataset.samples),
                "per_class": {"LUAD": len(world.dataset.samples) // 2, "LUSC": len(world.dataset.samples) // 2},
                "institutions": {"selected": 8, "test": 2, "dev": 6},
            },
        }
    )
    world.task_path.write_text(yaml.safe_dump(task, sort_keys=False), encoding="utf-8")


def completed_cv_world(tmp_path, capsys, *, protocol="v3", refit_guard=None, **config_kwargs):
    """The D-17 world frozen, amended to v2, driven through a complete CV run plus an explicit analysis and then
    amended to v3 as ``run_cv.py --record-refit-rule`` would (07-28: a refit needs the pre-registered rule).

    ``protocol="v2"`` leaves the protocol at v2 (the refit must refuse it). ``refit_guard`` is the guard of the
    synthetic ``cv.refit`` block (default: the permissive one, so a few-epoch synthetic refit passes; the
    canonical guard is judged by the 07-25 unit tests and the real runs, never by a synthetic outcome).
    """
    world = run_cv_world(tmp_path)
    _document_task(world)
    done = run_freeze_cli(world)
    assert done.returncode == 0, done.stderr
    world.v2 = make_v2_protocol(world)
    world.cfg_path = write_v0_config(world, world.v2, **config_kwargs)
    code, _, err = run_main(["--config", world.cfg_path, *SMALL], capsys)
    assert code == 0, err[-3000:]
    (world.cv_dir,) = cv_run_dirs(tmp_path)
    assert analyze_cv.main(["--run", str(world.cv_dir), *SMALL]) == 0  # idempotent; do not rely on run_cv's own call
    capsys.readouterr()
    world.v3 = None
    if protocol == "v3":
        world.v3 = make_v3_protocol(world, world.cv_dir, refit_block=synthetic_refit_block(refit_guard))
    return world


def cv_epochs(world) -> list[int]:
    """The best epochs of the CV run's units, as ``refit_model`` reads them."""
    return cv_common.cv_best_epochs(cv_common.load_completed_cv_run(world.cv_dir))


def run_refit_cli(world, capsys, *extra):
    code = refit_model.main(["--config", str(world.cfg_path), "--cv-run", str(world.cv_dir), *map(str, extra)])
    out = capsys.readouterr()
    return code, out.out, out.err


def refit_run_dirs(tmp_path) -> list[Path]:
    return sorted(p for p in tmp_path.iterdir() if p.is_dir() and "_refit_v0_" in p.name)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def as_trained(checkpoint_dir: Path, dest: Path) -> Path:
    """A COPY of a synthetic-provenance checkpoint whose contract says trained provenance (weights untouched)."""
    shutil.copytree(checkpoint_dir, dest)
    path = dest / "checkpoint.json"
    contract = json.loads(path.read_text(encoding="utf-8"))
    contract["provenance"] = TRAINED
    path.write_text(json.dumps(contract, indent=2), encoding="utf-8")
    return dest


def run_register(capsys, *args):
    code = register_model.main([str(a) for a in args])
    out = capsys.readouterr()
    return code, out.out, out.err


def refitted_world(tmp_path, capsys):
    """The completed CV chain plus one refit; returns ``(world, refit run dir, refit checkpoint dir)``."""
    world = completed_cv_world(tmp_path, capsys)
    code, _, err = run_refit_cli(world, capsys)
    assert code == 0, err[-3000:]
    (run_dir,) = refit_run_dirs(tmp_path)
    return world, run_dir, run_dir / "checkpoint" / "synthetic_v0_abmil_v1"


def set_cv_auc(world, mean: float, contract_dir: Path | None = None) -> None:
    """Doctor ``cv/summary.json`` so the CV ROC-AUC mean is exactly ``mean`` (shortcut-rule tests only).

    ``contract_dir`` is a checkpoint copy whose ``training.cv.summary`` is doctored to match: registration binds the
    two (07-REVIEW WR-05), so a test of the shortcut rule keeps them consistent; leave it ``None`` to make them differ.
    """
    path = world.cv_dir / "cv" / "summary.json"
    summary = json.loads(path.read_text(encoding="utf-8"))
    summary["metrics"]["roc_auc"]["mean"] = mean
    path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if contract_dir is not None:
        _edit_json(
            contract_dir / "checkpoint.json",
            lambda c: c["training"]["cv"]["summary"]["roc_auc"].__setitem__("mean", mean),
        )


# --------------------------------------------------------------------------- refit (Task 1)
def test_refit_register_synthetic_writes_card(tmp_path, capsys):
    """First half (07-18 Task 1): a completed CV run yields a calibrated contract 1.1 in a refit run dir."""
    world = completed_cv_world(tmp_path, capsys)
    code, out, err = run_refit_cli(world, capsys)
    assert code == 0, err[-3000:]
    summary = json.loads(out)
    assert summary["honesty_level"] == "SYNTHETIC-TESTED" and summary["test_ids_absent"] is True

    (run_dir,) = refit_run_dirs(tmp_path)
    model_id = "synthetic_v0_abmil_v1"  # refit_model_id of the config
    checkpoint_dir = run_dir / "checkpoint" / model_id
    contract = json.loads((checkpoint_dir / "checkpoint.json").read_text())
    assert contract["format_version"] == "1.1" and contract["model_id"] == model_id
    assert contract["architecture"] == "abmil" and contract["provenance"] == SYNTHETIC
    assert contract["encoders"][0]["encoder_id"] == "resnet50_trunc_imagenet"
    # the real cohort pins preprocessing fingerprint 527fffca099d25b1 through the trained-provenance selector (R-06);
    # synthetic caches carry placeholder identities, so only the identity plumbing is checked here
    assert contract["encoders"][0]["preprocessing_fingerprint"]
    assert contract["encoder"] == {k: contract["encoders"][0][k] for k in contract["encoder"]}

    temperature = json.loads((world.cv_dir / "calibration" / "temperature.json").read_text())
    calibration = contract["calibration"]
    assert calibration["method"] == "temperature"
    assert calibration["temperature"] == temperature["temperature"]  # the CV T, not a refit one
    assert calibration["fitted_on"] == "pooled_oof_logits" and calibration["source_run_id"] == world.cv_dir.name
    assert calibration["n_predictions"] == temperature["n_predictions"] and calibration["repeats"] == 2
    assert calibration["log_t_bounds"] == temperature["bounds"]
    assert set(calibration["after_crossfit"]) == {"brier", "ece_em5", "nll"}
    assert "approximation" in calibration["note"]

    cv = contract["training"]["cv"]
    split_doc = json.loads(world.out.read_text())
    assert cv["cv_split_sha256"] == sha256(world.out)
    assert cv["test_set_sha256"] == split_doc["test"]["slide_ids_sha256"]
    assert cv["eval_protocol_sha256"] == world.v3.sha and cv["cv_run_id"] == world.cv_dir.name
    assert cv["cv_eval_protocol_sha256"] == world.v2.v2_sha  # the protocol copy the CV run itself ran under
    assert (cv["grouping"], cv["n_folds"], cv["n_repeats"], cv["label"]) == ("site", 3, 2, "model-selection estimate")
    assert set(cv["summary"]) == {"roc_auc", "balanced_accuracy", "accuracy", "brier"}
    assert set(cv["summary"]["roc_auc"]) == {"mean", "sd", "ci95", "ci_method"}
    assert cv["lr_selection"] == {"pilot_run_id": world.v2.pilot_dir.name, "learning_rate": 1e-4}
    assert "fold" not in cv  # a refit is not a fold model

    refit = contract["training"]["refit"]
    assert set(refit) == {
        "train_n", "inner_val_n", "seed", "rule", "epochs", "epochs_from", "median", "weights", "lr_scheduler",
        "early_stopping", "inner_val_role", "epochs_source", "best_epoch", "stopped_early",
    }
    assert refit["train_n"] == len(split_doc["refit"]["train_slide_ids"])
    assert refit["inner_val_n"] == len(split_doc["refit"]["inner_val_slide_ids"])
    assert refit["train_n"] + refit["inner_val_n"] == len(world.dev_ids)  # the whole development set
    assert refit["seed"] == split_doc["refit"]["seed"]

    report = json.loads((run_dir / "report.json").read_text())
    assert report["metrics"]["test"] == {"status": "locked"}
    assert set(report["metrics"]) == {"train", "inner_val", "test"}
    assert report["checkpoint"] == {"model_id": model_id, "weights_sha256": contract["weights_sha256"]}
    assert (run_dir / "config.yaml").read_bytes() == world.cfg_path.read_bytes()

    manifest = json.loads((run_dir / "run_manifest.json").read_text())
    assert manifest["kind"] == "refit_v0" and manifest["test_ids_absent"] is True
    assert manifest["models"][0]["weights_sha256"] == contract["weights_sha256"]
    assert manifest["test_access_count"] == 0 and manifest["status"] == "completed"
    assert manifest["gpu_lease"]["mode"] == "not_required"

    # nothing in the refit run dir names a held-out slide or patient
    text = "".join(p.read_text(errors="replace") for p in run_dir.rglob("*") if p.is_file() and p.suffix != ".pt")
    assert not any(sid in text for sid in world.test_ids)

    # ---- second half (07-18 Task 2): registration binds a validated card to this checkpoint ------------------
    from wsi_ai.models.checkpoint import read_contract
    from wsi_ai.models.model_card import (
        HELD_OUT_NOT_EVALUATED,
        load_model_card,
        validate_model_card,
    )

    registry = tmp_path / "registry"
    code, out, err = run_register(
        capsys, "--checkpoint", checkpoint_dir, "--models-dir", registry, "--cv-run", world.cv_dir,
        "--refit-run", run_dir, "--allow-synthetic",
    )
    assert code == 0, err
    registered = registry / model_id
    assert "Held-out test: not yet evaluated" in out
    assert (registered / "checkpoint.json").read_bytes() == (checkpoint_dir / "checkpoint.json").read_bytes()
    card = json.loads((registered / "model_card.json").read_text(encoding="utf-8"))
    assert validate_model_card(card, contract=read_contract(registered)) == []
    assert load_model_card(registered) == card
    assert card["honesty_level"] == "SYNTHETIC-TESTED"  # a synthetic-provenance checkpoint gets the synthetic card
    assert card["model"]["weights_sha256"] == contract["weights_sha256"]
    assert card["held_out_test"]["status"] == "not_yet_evaluated"
    assert card["held_out_test"]["text"] == HELD_OUT_NOT_EVALUATED == "Held-out test: not yet evaluated"

    # the same refit as a trained-provenance copy gets the full model-card/1.0 of D-30
    trained_dir = as_trained(checkpoint_dir, tmp_path / "trained_copy")
    trained_registry = tmp_path / "trained_registry"
    code, out, err = run_register(
        capsys, "--checkpoint", trained_dir, "--models-dir", trained_registry, "--cv-run", world.cv_dir,
        "--refit-run", run_dir, "--allow-synthetic",
    )
    assert code == 0, err
    registered = trained_registry / model_id
    assert (registered / "checkpoint.json").read_bytes() == (trained_dir / "checkpoint.json").read_bytes()
    card = json.loads((registered / "model_card.json").read_text(encoding="utf-8"))
    contract = read_contract(registered)
    assert validate_model_card(card, contract=contract) == [] and load_model_card(registered) == card
    assert card["schema"] == "model-card/1.0"
    # 07-REVIEW CR-01: the cohort and both runs are SYNTHETIC-TESTED, so the card can never read TRAINED-ON-REAL
    assert card["honesty_level"] == "SYNTHETIC-TESTED"
    assert card["honesty_note"] == "Synthetic test fixture with random weights; its outputs carry no diagnostic meaning."
    assert card["provenance"]["run_honesty_levels"] == {"cv": "SYNTHETIC-TESTED", "refit": "SYNTHETIC-TESTED"}
    assert card["model"]["weights_sha256"] == contract.weights_sha256 == sha256(registered / "model_weights.pt")
    assert card["model"]["contract_sha256"] == sha256(registered / "checkpoint.json")
    assert card["held_out_test"] == {
        "status": "not_yet_evaluated", "text": HELD_OUT_NOT_EVALUATED, "test_access_count": 0,
    }
    assert card["calibration"]["temperature"] == temperature["temperature"]
    assert card["calibration"]["before"] == temperature["before"]
    assert card["cv_estimate"]["mean"] == json.loads((world.cv_dir / "cv" / "summary.json").read_text())[
        "metrics"]["roc_auc"]["mean"]
    assert card["protocol"]["refit"] == contract.training["refit"]
    assert card["provenance"]["cv_run_id"] == world.cv_dir.name and card["provenance"]["refit_run_id"] == run_dir.name
    assert set(card["bias_checks"]) == {"site_probe", "scanner_probe", "confounder_baselines", "flags"}
    assert card["shortcut_review"] is None


# --------------------------------------------------------------------------- registration (Task 2)
def test_register_trained_requires_runs(tmp_path, capsys):
    world, _, checkpoint_dir = refitted_world(tmp_path, capsys)
    trained = as_trained(checkpoint_dir, tmp_path / "trained_copy")
    registry = tmp_path / "registry"
    code, _, err = run_register(capsys, "--checkpoint", trained, "--models-dir", registry, "--allow-synthetic")
    assert code == 7
    assert "--cv-run" in err and "--refit-run" in err  # both missing runs are listed
    assert not registry.exists() or not list(registry.iterdir())  # nothing was registered

    code, _, err = run_register(
        capsys, "--checkpoint", trained, "--models-dir", registry, "--cv-run", world.cv_dir, "--allow-synthetic"
    )
    assert code == 7 and "--refit-run" in err and "--cv-run" not in err  # only the missing run is listed
    assert not registry.exists() or not list(registry.iterdir())


def test_register_trained_run_needs_the_synthetic_flag(tmp_path, capsys):
    """Runs that are SYNTHETIC-TESTED can only be registered under --allow-synthetic (exit 2)."""
    world, run_dir, checkpoint_dir = refitted_world(tmp_path, capsys)
    trained = as_trained(checkpoint_dir, tmp_path / "trained_copy")
    registry = tmp_path / "registry"
    code, _, err = run_register(
        capsys, "--checkpoint", trained, "--models-dir", registry, "--cv-run", world.cv_dir, "--refit-run", run_dir
    )
    assert code == 2 and "synthetic" in err.lower()
    assert not registry.exists() or not list(registry.iterdir())


def test_register_shortcut_review_required(tmp_path, capsys):
    world, run_dir, checkpoint_dir = refitted_world(tmp_path, capsys)
    trained = as_trained(checkpoint_dir, tmp_path / "trained_copy")
    runs = ("--cv-run", world.cv_dir, "--refit-run", run_dir, "--allow-synthetic")
    registry = tmp_path / "registry"

    set_cv_auc(world, 0.9501, trained)  # strictly above 0.95
    code, _, err = run_register(capsys, "--checkpoint", trained, "--models-dir", registry, *runs)
    assert code == 8 and "shortcut" in err.lower()
    assert not registry.exists() or not list(registry.iterdir())

    note = "reviewed scanner/magnification tables"
    code, _, err = run_register(
        capsys, "--checkpoint", trained, "--models-dir", registry, *runs, "--shortcut-review-note", note
    )
    assert code == 0, err
    card = json.loads((registry / "synthetic_v0_abmil_v1" / "model_card.json").read_text(encoding="utf-8"))
    assert card["shortcut_review"] == {"triggered": True, "note": note}
    assert card["cv_estimate"]["mean"] == 0.9501

    set_cv_auc(world, 0.95, trained)  # exactly 0.95 needs no note
    other = tmp_path / "other_registry"
    code, _, err = run_register(capsys, "--checkpoint", trained, "--models-dir", other, *runs)
    assert code == 0, err
    card = json.loads((other / "synthetic_v0_abmil_v1" / "model_card.json").read_text(encoding="utf-8"))
    assert card["shortcut_review"] is None and card["cv_estimate"]["mean"] == 0.95


# --------------------------------------------------------------------------- fold checkpoints, run dirs, divergence (Task 3)
def test_register_refuses_fold_checkpoint(tmp_path, capsys):
    """A CV fold model (``training.cv.fold``, no calibration, no refit block) never enters the registry."""
    world, run_dir, _ = refitted_world(tmp_path, capsys)
    fold_dir = world.cv_dir / "cv" / "fold_0_rep_0" / "checkpoint" / "synthetic_v0_abmil__r0f0"
    contract = json.loads((fold_dir / "checkpoint.json").read_text())
    assert contract["training"]["cv"]["fold"] == 0 and contract["calibration"] is None
    assert "refit" not in contract["training"]
    runs = ("--cv-run", world.cv_dir, "--refit-run", run_dir)
    registry = tmp_path / "registry"

    trained_fold = as_trained(fold_dir, tmp_path / "trained_fold")
    for checkpoint, flags in ((trained_fold, ()), (trained_fold, ("--allow-synthetic",)), (fold_dir, ("--allow-synthetic",))):
        code, _, err = run_register(capsys, "--checkpoint", checkpoint, "--models-dir", registry, *runs, *flags)
        assert code == 7, err  # refused as a fold model before the synthetic flag matters
        assert "not a refit checkpoint" in err and "fold" in err
        assert not registry.exists() or not list(registry.iterdir())


def test_refit_run_dir_must_be_inside_runs_root(tmp_path, capsys):
    """``--run-dir`` as Phase 9 D-35 uses it (``<runs>/refit/<V>``) is accepted; anything outside exits 2."""
    world = completed_cv_world(tmp_path, capsys)
    nested = experiments_runs_dir() / "refit" / "V0"
    code, out, err = run_refit_cli(world, capsys, "--run-dir", nested)
    assert code == 0, err[-3000:]
    assert json.loads(out)["run_dir"].endswith("refit/V0")
    checkpoint_dir = nested / "checkpoint" / "synthetic_v0_abmil_v1"
    assert (checkpoint_dir / "checkpoint.json").is_file()
    assert json.loads((nested / "run_manifest.json").read_text())["kind"] == "refit_v0"

    # an existing run directory is never overwritten (exit 3)
    code, _, err = run_refit_cli(world, capsys, "--run-dir", nested)
    assert code == 3, err
    assert (checkpoint_dir / "checkpoint.json").is_file()

    # outside the runs root: exit 2 and nothing is created there
    elsewhere = tmp_path.parent / f"{tmp_path.name}_elsewhere"
    for bad in (elsewhere, experiments_runs_dir()):
        code, _, err = run_refit_cli(world, capsys, "--run-dir", bad)
        assert code == 2, err
    assert not elsewhere.exists()

    # a nested refit run registers too (--refit-run goes through assert_run_dir_allowed)
    code, _, err = run_register(
        capsys, "--checkpoint", checkpoint_dir, "--models-dir", tmp_path / "registry", "--cv-run", world.cv_dir,
        "--refit-run", nested, "--allow-synthetic",
    )
    assert code == 0, err
    # ... and a run dir outside the root is refused with exit 2
    code, _, err = run_register(
        capsys, "--checkpoint", checkpoint_dir, "--models-dir", tmp_path / "registry2", "--cv-run", world.cv_dir,
        "--refit-run", elsewhere, "--allow-synthetic",
    )
    assert code == 2, err


def test_refit_accepts_nested_cv_run(tmp_path, capsys):
    """``--cv-run`` may name ``<runs>/<ablation_run>/variants/V0`` (DR-03); the run-dir refusal is not raised."""
    world = completed_cv_world(tmp_path, capsys)
    nested = experiments_runs_dir() / "20990101-0000_ablation_00000000" / "variants" / "V0"
    nested.parent.mkdir(parents=True)
    shutil.copytree(world.cv_dir, nested)
    world.cv_dir = nested
    code, _, err = run_refit_cli(world, capsys)
    assert code == 0, err[-3000:]
    assert "must lie inside" not in err and "direct child" not in err


def test_refit_divergence_exit_1(tmp_path, capsys, monkeypatch):
    world = completed_cv_world(tmp_path, capsys)

    def diverge(*args, **kwargs):
        raise refit_model.TrainingDivergedError("training")

    monkeypatch.setattr(refit_model, "run_refit", diverge)
    code, out, err = run_refit_cli(world, capsys)
    assert code == 1 and out == ""
    payload = json.loads(err.strip().splitlines()[-1])
    assert payload["error"] == "training_diverged" and payload["stage"] == "training"
    assert refit_run_dirs(tmp_path) == []  # no run directory, hence no checkpoint, is left behind
    assert not list(tmp_path.rglob("checkpoint/synthetic_v0_abmil_v1"))


@pytest.mark.parametrize(
    ("make_error", "code", "name"),
    [
        (lambda: refit_model.GpuBusyError("busy", reason="lease_held"), 5, "gpu_busy"),
        (lambda: refit_model.MissingFeaturesError(1, {"x": ["slide"]}), 6, "missing_features"),
        (
            lambda: refit_model.TestAccessRefused("refused", reason_code="test_id_in_training_sets", access_count=0),
            4,
            "test_access_refused",
        ),
    ],
)
def test_refit_runtime_errors_follow_the_exit_table(tmp_path, capsys, monkeypatch, make_error, code, name):
    world = completed_cv_world(tmp_path, capsys)

    def fail(*args, **kwargs):
        raise make_error()

    monkeypatch.setattr(refit_model, "run_refit", fail)
    got, _, err = run_refit_cli(world, capsys)
    assert got == code
    assert json.loads(err.strip().splitlines()[-1])["error"] == name
    assert refit_run_dirs(tmp_path) == []


def test_refit_needs_a_complete_cv_run(tmp_path, capsys):
    world = completed_cv_world(tmp_path, capsys)
    (world.cv_dir / "calibration" / "temperature.json").unlink()
    code, _, err = run_refit_cli(world, capsys)
    assert code == 2 and "temperature" in err
    assert refit_run_dirs(tmp_path) == []


def test_refit_learning_rate_must_equal_the_cv_runs(tmp_path, capsys):
    world = completed_cv_world(tmp_path, capsys)
    manifest_path = world.cv_dir / "run_manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["learning_rate"] = 0.5
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    code, _, err = run_refit_cli(world, capsys)
    assert code == 3 and json.loads(err.strip().splitlines()[-1])["error"] == "learning_rate_mismatch"
    assert refit_run_dirs(tmp_path) == []


# --------------------------------------------------------------------------- protocol v3 refit (07-28 Task 1)
def test_refit_v3_trains_fixed_epochs_with_final_weights(tmp_path, capsys):
    """GAP-1: E = the lower median of the CV units' best epochs; exactly E epochs, final weights, rule recorded."""
    world = completed_cv_world(tmp_path, capsys)
    best = cv_epochs(world)
    expected = refit_epochs(best)
    code, out, err = run_refit_cli(world, capsys)
    assert code == 0, err[-3000:]
    assert json.loads(out)["refit_epochs"] == expected

    (run_dir,) = refit_run_dirs(tmp_path)
    report = json.loads((run_dir / "report.json").read_text())
    assert len(report["history"]) == expected and report["stopped_early"] is False
    assert report["best_epoch"] == expected  # the final epoch's weights are the kept ones
    contract = json.loads(
        (run_dir / "checkpoint" / "synthetic_v0_abmil_v1" / "checkpoint.json").read_text()
    )
    config = contract["training"]["config"]
    assert config["restore_best"] is False and config["epochs"] == expected
    assert config["lr_scheduler"]["type"] == "none" and config["early_stopping_patience"] == expected
    refit = contract["training"]["refit"]
    assert refit["epochs"] == expected and refit["rule"] == "fixed_epochs" and refit["weights"] == "final_epoch"
    assert refit["epochs_source"] == {
        "cv_run_id": world.cv_dir.name, "n_units": len(best), "statistic": "lower_median",
        "best_epochs_sorted": sorted(best),
    }
    assert report["refit_rule"]["epochs"] == expected and report["refit_rule"]["protocol_version"] == 3
    assert report["refit_rule"]["epochs_source"] == refit["epochs_source"]
    assert report["refit_rule"]["rule"] == "fixed_epochs"
    manifest = json.loads((run_dir / "run_manifest.json").read_text())
    assert manifest["refit_rule"] == report["refit_rule"]


def test_refit_requires_protocol_v3(tmp_path, capsys):
    """A refit under the v2 protocol (no pre-registered rule) is refused before any run dir exists."""
    world = completed_cv_world(tmp_path, capsys, protocol="v2")
    code, out, err = run_refit_cli(world, capsys)
    assert code == 2 and out == ""
    assert "protocol v3" in err
    assert refit_run_dirs(tmp_path) == []


# --------------------------------------------------------------------------- guard and CR-01 ordering (07-28 Task 2)
def _stderr_json(err: str) -> dict:
    return json.loads(err.strip().splitlines()[-1])


def _manifest(run_dir: Path) -> dict:
    return json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))


def test_refit_guard_refusal_exits_9_without_a_completed_manifest(tmp_path, capsys):
    """GAP-2: an uninformative refit is kept as evidence, never marked completed, and exits 9."""
    world = completed_cv_world(tmp_path, capsys, refit_guard=IMPOSSIBLE_GUARD)
    code, out, err = run_refit_cli(world, capsys)
    assert code == cv_common.EXIT_REFIT_UNINFORMATIVE == 9, err[-3000:]
    assert out == ""  # a refused refit prints no success summary
    payload = _stderr_json(err)
    assert payload["error"] == "refit_uninformative"
    assert "train_nll_below_chance" in payload["failed_checks"]
    assert "uninformative" in payload["message"]

    (run_dir,) = refit_run_dirs(tmp_path)  # the evidence is kept
    manifest = _manifest(run_dir)
    assert manifest["status"] == "refused_uninformative"
    assert manifest["refit_guard"]["passed"] is False and manifest["test_ids_absent"] is True
    assert manifest["refit_rule"]["epochs"] == refit_epochs(cv_epochs(world))
    report = json.loads((run_dir / "report.json").read_text())
    assert report["refit_guard"] == manifest["refit_guard"]
    assert (run_dir / "checkpoint" / "synthetic_v0_abmil_v1" / "checkpoint.json").is_file()


def test_refit_lock_change_exits_4_without_a_completed_manifest(tmp_path, capsys, monkeypatch):
    """CR-01: the lock comparison is decided before any completed manifest exists."""
    world = completed_cv_world(tmp_path, capsys)
    bump_lock_from_second_read(monkeypatch)
    code, out, err = run_refit_cli(world, capsys)
    assert code == 4, err[-3000:]
    assert out == ""
    payload = _stderr_json(err)
    assert payload["error"] == "test_access_refused" and payload["reason_code"] == "test_lock_changed"
    (run_dir,) = refit_run_dirs(tmp_path)
    manifest = _manifest(run_dir)
    assert manifest["status"] == "refused_test_lock"
    assert manifest["test_lock"]["access_count_before"] == 0 and manifest["test_lock"]["access_count_after"] == 1


def test_refit_dirty_scan_exits_4(tmp_path, capsys, monkeypatch):
    world = completed_cv_world(tmp_path, capsys)
    monkeypatch.setattr(
        refit_model, "scan_run_dir", lambda *a, **k: {"clean": False, "test_id_hits": ["x"], "identifier_hits": []}
    )
    code, out, err = run_refit_cli(world, capsys)
    assert code == 4, err[-3000:]
    assert out == ""
    payload = _stderr_json(err)
    assert payload["error"] == "test_ids_in_run_dir" and payload["n_test_id_hits"] == 1
    (run_dir,) = refit_run_dirs(tmp_path)
    manifest = _manifest(run_dir)
    assert manifest["status"] == "refused_test_ids" and manifest["test_ids_absent"] is False


def test_refit_happy_path_marks_completed_last(tmp_path, capsys):
    world = completed_cv_world(tmp_path, capsys)
    code, out, err = run_refit_cli(world, capsys)
    assert code == 0, err[-3000:]
    summary = json.loads(out)
    assert summary["refit_guard_passed"] is True and summary["kept_epoch"] == summary["refit_epochs"]
    (run_dir,) = refit_run_dirs(tmp_path)
    manifest = _manifest(run_dir)
    assert manifest["status"] == "completed" and manifest["test_ids_absent"] is True
    assert manifest["test_access_count"] == 0
    assert manifest["refit_guard"]["passed"] is True and len(manifest["refit_guard"]["checks"]) == 4
    report = json.loads((run_dir / "report.json").read_text())
    assert report["refit_guard"] == manifest["refit_guard"]


def test_refit_completed_is_the_last_manifest_write(tmp_path, capsys, monkeypatch):
    """The status passes through 'finalizing' and only the final update writes 'completed'."""
    world = completed_cv_world(tmp_path, capsys)
    seen: list[tuple[str, str | None]] = []
    real_update = refit_model.update_run_manifest
    real_write = refit_model.write_run_manifest

    def spy_update(run_dir, **changes):
        seen.append(("update", changes.get("status")))
        return real_update(run_dir, **changes)

    def spy_write(run_dir, **kwargs):
        seen.append(("write", kwargs.get("status")))
        return real_write(run_dir, **kwargs)

    monkeypatch.setattr(refit_model, "update_run_manifest", spy_update)
    monkeypatch.setattr(refit_model, "write_run_manifest", spy_write)
    code, _, err = run_refit_cli(world, capsys)
    assert code == 0, err[-3000:]
    assert seen[0] == ("write", "finalizing")
    assert seen[-1] == ("update", "completed")
    assert [s for _, s in seen].count("completed") == 1


# --------------------------------------------------------------------------- WR-02 and WR-05 (07-28 Task 3)
def _temperature(world) -> dict:
    return json.loads((world.cv_dir / "calibration" / "temperature.json").read_text(encoding="utf-8"))


def test_refit_calibration_block_carries_the_fit_flags(tmp_path, capsys):
    """WR-02: the checkpoint says whether the shipped temperature's fit hit its bound."""
    world = completed_cv_world(tmp_path, capsys)
    code, _, err = run_refit_cli(world, capsys)
    assert code == 0, err[-3000:]
    temperature = _temperature(world)
    (run_dir,) = refit_run_dirs(tmp_path)
    contract = json.loads((run_dir / "checkpoint" / "synthetic_v0_abmil_v1" / "checkpoint.json").read_text())
    calibration = contract["calibration"]
    assert calibration["at_bound"] is temperature["at_bound"] is False
    assert calibration["n_fits_at_bound"] == temperature["after_crossfit"]["n_fits_at_bound"]
    assert calibration["per_repeat_t"] == temperature["per_repeat_t"] and calibration["per_repeat_t"]
    report = json.loads((run_dir / "report.json").read_text())
    assert report["calibration"]["at_bound"] is False


def test_refit_refuses_an_at_bound_temperature(tmp_path, capsys):
    world = completed_cv_world(tmp_path, capsys)
    path = world.cv_dir / "calibration" / "temperature.json"
    temperature = _temperature(world)
    temperature["at_bound"] = True
    path.write_text(json.dumps(temperature, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    code, out, err = run_refit_cli(world, capsys)
    assert code == 2 and out == ""
    assert "bound" in err
    assert refit_run_dirs(tmp_path) == []


def _config_copy(world, tmp_path, name, edit) -> Path:
    cfg = yaml.safe_load(world.cfg_path.read_text(encoding="utf-8"))
    edit(cfg)
    path = tmp_path / name
    path.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
    return path


def test_refit_config_must_match_the_cv_run_config(tmp_path, capsys):
    """WR-05: the refit recipe is the CV run's recipe; ids, version and lease may differ."""
    world = completed_cv_world(tmp_path, capsys)
    changed = _config_copy(world, tmp_path, "hidden.yaml", lambda cfg: cfg["model"].__setitem__("hidden_dim", 16))
    code = refit_model.main(["--config", str(changed), "--cv-run", str(world.cv_dir)])
    captured = capsys.readouterr()
    assert code == 3, captured.err[-3000:]
    assert "model" in captured.err and "differs from the CV run's config" in captured.err
    assert refit_run_dirs(tmp_path) == []

    renamed = _config_copy(
        world, tmp_path, "renamed.yaml",
        lambda cfg: (cfg.__setitem__("refit_model_id", "synthetic_v0_abmil_other"), cfg.__setitem__("model_version", "9.9.9")),
    )
    code = refit_model.main(["--config", str(renamed), "--cv-run", str(world.cv_dir)])
    captured = capsys.readouterr()
    assert code == 0, captured.err[-3000:]
    (run_dir,) = refit_run_dirs(tmp_path)
    assert (run_dir / "checkpoint" / "synthetic_v0_abmil_other" / "checkpoint.json").is_file()


def test_refit_model_version_from_the_config(tmp_path, capsys):
    world = completed_cv_world(tmp_path, capsys, model_version="1.2.0")
    code, out, err = run_refit_cli(world, capsys)
    assert code == 0, err[-3000:]
    assert json.loads(out)["model_version"] == "1.2.0"
    (run_dir,) = refit_run_dirs(tmp_path)
    contract = json.loads((run_dir / "checkpoint" / "synthetic_v0_abmil_v1" / "checkpoint.json").read_text())
    assert contract["model_version"] == "1.2.0"

    shutil.rmtree(run_dir)
    code, out, err = run_refit_cli(world, capsys, "--model-version", "2.0.0")
    assert code == 0, err[-3000:]
    assert json.loads(out)["model_version"] == "2.0.0"


def test_refit_model_version_defaults_to_1_0_0(tmp_path, capsys):
    world = completed_cv_world(tmp_path, capsys)
    code, out, err = run_refit_cli(world, capsys)
    assert code == 0, err[-3000:]
    assert json.loads(out)["model_version"] == "1.0.0"


# --------------------------------------------------------------------------- registration gate (07-29 Task 1)
def _edit_json(path: Path, edit) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    edit(data)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _registry_untouched(registry: Path) -> bool:
    """Nothing was registered and no hidden temporary copy was left behind."""
    return not registry.exists() or not list(registry.iterdir())


def _register_trained(capsys, world, run_dir, checkpoint_dir, tmp_path, *extra):
    trained = as_trained(checkpoint_dir, tmp_path / "trained_copy")
    registry = tmp_path / "registry"
    code, out, err = run_register(
        capsys, "--checkpoint", trained, "--models-dir", registry, "--cv-run", world.cv_dir,
        "--refit-run", run_dir, "--allow-synthetic", *extra,
    )
    return code, out, err, registry


def test_register_refuses_a_refit_without_a_guard_verdict(tmp_path, capsys):
    """GAP-2: the halted-run shape (no refit_guard, no refit_rule in the manifest) is never registrable."""
    world, run_dir, checkpoint_dir = refitted_world(tmp_path, capsys)

    def halted_shape(manifest: dict) -> None:
        del manifest["refit_guard"]
        del manifest["refit_rule"]

    _edit_json(run_dir / "run_manifest.json", halted_shape)
    code, _, err, registry = _register_trained(capsys, world, run_dir, checkpoint_dir, tmp_path)
    assert code == 7, err
    assert "guard verdict" in err and "protocol v3" in err
    assert _registry_untouched(registry)


def test_register_refuses_a_failed_guard(tmp_path, capsys):
    """GAP-2: a refit the guard refused (exit 9, directory kept as evidence) is never registrable."""
    world, run_dir, checkpoint_dir = _refitted_with_guard(tmp_path, capsys, IMPOSSIBLE_GUARD)
    assert _manifest(run_dir)["refit_guard"]["passed"] is False
    code, _, err, registry = _register_trained(capsys, world, run_dir, checkpoint_dir, tmp_path)
    assert code == 7, err
    assert "guard did not pass" in err
    assert _registry_untouched(registry)


def test_register_refuses_an_inconsistent_guard(tmp_path, capsys):
    """GAP-2: a True verdict that the recorded metrics and thresholds do not reproduce is refused."""
    world, run_dir, checkpoint_dir = refitted_world(tmp_path, capsys)
    assert _manifest(run_dir)["refit_guard"]["passed"] is True

    def tamper(manifest: dict) -> None:  # the verdict stays True, the thresholds are made impossible
        manifest["refit_guard"]["thresholds"] = dict(IMPOSSIBLE_GUARD)

    _edit_json(run_dir / "run_manifest.json", tamper)
    code, _, err, registry = _register_trained(capsys, world, run_dir, checkpoint_dir, tmp_path)
    assert code == 7, err
    assert "does not match" in err and "guard" in err
    assert _registry_untouched(registry)


def _refitted_with_guard(tmp_path, capsys, guard):
    """A world whose refit ran under ``guard``; the refit may be refused (exit 9), its directory is kept."""
    world = completed_cv_world(tmp_path, capsys, refit_guard=guard)
    code, _, err = run_refit_cli(world, capsys)
    assert code in (0, cv_common.EXIT_REFIT_UNINFORMATIVE), err[-3000:]
    (run_dir,) = refit_run_dirs(tmp_path)
    return world, run_dir, run_dir / "checkpoint" / "synthetic_v0_abmil_v1"


@pytest.mark.parametrize("target", ["cv", "refit"])
@pytest.mark.parametrize("field", ["test_access_count", "access_count_after"])
def test_register_refuses_recorded_test_access(tmp_path, capsys, target, field):
    """GAP-3 / CR-01: 'not yet evaluated' is only written for runs that recorded zero held-out accesses."""
    world, run_dir, checkpoint_dir = refitted_world(tmp_path, capsys)
    path = (world.cv_dir if target == "cv" else run_dir) / "run_manifest.json"

    def touch(manifest: dict) -> None:
        if field == "test_access_count":
            manifest["test_access_count"] = 1
        else:
            manifest["test_lock"]["access_count_after"] = 1

    _edit_json(path, touch)
    code, _, err, registry = _register_trained(capsys, world, run_dir, checkpoint_dir, tmp_path)
    assert code == 7, err
    assert "held-out test access" in err
    assert _registry_untouched(registry)


def test_register_refuses_an_at_bound_calibration(tmp_path, capsys):
    """GAP-4 / WR-02: a temperature that sits at its fitting bound is never registered."""
    world, run_dir, checkpoint_dir = refitted_world(tmp_path, capsys)
    trained = as_trained(checkpoint_dir, tmp_path / "trained_copy")
    _edit_json(trained / "checkpoint.json", lambda c: c["calibration"].__setitem__("at_bound", True))
    registry = tmp_path / "registry"
    code, _, err = run_register(
        capsys, "--checkpoint", trained, "--models-dir", registry, "--cv-run", world.cv_dir,
        "--refit-run", run_dir, "--allow-synthetic",
    )
    assert code == 7, err
    assert "fitting bound" in err
    assert _registry_untouched(registry)


def test_register_refuses_a_pre_v3_refit_rule(tmp_path, capsys):
    """GAP-1: a contract whose refit block is not the v3 rule (fixed epochs, final weights) is refused."""
    world, run_dir, checkpoint_dir = refitted_world(tmp_path, capsys)
    trained = as_trained(checkpoint_dir, tmp_path / "trained_copy")
    _edit_json(trained / "checkpoint.json", lambda c: c["training"]["refit"].__setitem__("weights", "best_epoch"))
    registry = tmp_path / "registry"
    code, _, err = run_register(
        capsys, "--checkpoint", trained, "--models-dir", registry, "--cv-run", world.cv_dir,
        "--refit-run", run_dir, "--allow-synthetic",
    )
    assert code == 7, err
    assert "protocol v3" in err
    assert _registry_untouched(registry)


def test_register_trained_real_thresholds_must_be_canonical(tmp_path, capsys):
    """A TRAINED-ON-REAL refit must have been judged by the canonical protocol v3 guard, not a permissive one."""
    world, run_dir, checkpoint_dir = refitted_world(tmp_path, capsys)
    assert _manifest(run_dir)["refit_guard"]["thresholds"] != cv_common_canonical_guard()
    for path in (world.cv_dir / "run_manifest.json", run_dir / "run_manifest.json"):
        _edit_json(path, lambda m: m.__setitem__("honesty_level", "TRAINED-ON-REAL"))
    trained = as_trained(checkpoint_dir, tmp_path / "trained_copy")
    registry = tmp_path / "registry"
    code, _, err = run_register(
        capsys, "--checkpoint", trained, "--models-dir", registry, "--cv-run", world.cv_dir,
        "--refit-run", run_dir,
    )
    assert code == 7, err
    assert "canonical" in err
    assert _registry_untouched(registry)


def cv_common_canonical_guard() -> dict:
    from wsi_ai.evaluation.refit_rule import canonical_refit_block

    return canonical_refit_block()["guard"]


# --------------------------------------------------------------------------- --dry-run (07-29 Task 2)
def _tree_listing(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*")) if root.exists() else []


def test_register_dry_run_writes_nothing(tmp_path, capsys):
    """--dry-run prints the exact card and writes nothing: no registry directory, no hidden temporary copy."""
    world, run_dir, checkpoint_dir = refitted_world(tmp_path, capsys)
    trained = as_trained(checkpoint_dir, tmp_path / "trained_copy")
    registry = tmp_path / "registry"
    before_run, before_ckpt = _tree_listing(run_dir), _tree_listing(trained)
    code, out, err = run_register(
        capsys, "--checkpoint", trained, "--models-dir", registry, "--cv-run", world.cv_dir,
        "--refit-run", run_dir, "--allow-synthetic", "--dry-run",
    )
    assert code == 0, err
    payload = json.loads(out)
    assert set(payload) == {"dry_run", "model_id", "weights_sha256_prefix", "target_exists", "card"}
    assert payload["dry_run"] is True and payload["target_exists"] is False
    assert payload["model_id"] == "synthetic_v0_abmil_v1"
    assert re.fullmatch(r"[0-9a-f]{12}", payload["weights_sha256_prefix"])
    assert payload["weights_sha256_prefix"] == sha256(trained / "model_weights.pt")[:12]
    assert payload["card"]["held_out_test"]["text"] == "Held-out test: not yet evaluated"
    assert "qualification" in payload["card"]["calibration"]
    assert not registry.exists()  # nothing created, not even the (missing) registry directory
    assert _tree_listing(run_dir) == before_run and _tree_listing(trained) == before_ckpt

    # the card printed is the card a real registration writes
    code, _, err = run_register(
        capsys, "--checkpoint", trained, "--models-dir", registry, "--cv-run", world.cv_dir,
        "--refit-run", run_dir, "--allow-synthetic",
    )
    assert code == 0, err
    written = json.loads((registry / payload["model_id"] / "model_card.json").read_text(encoding="utf-8"))
    # the only registration-time field is model.created_at (one-second resolution); compare everything else
    import copy

    stamp = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
    dry_card, real_card = copy.deepcopy(payload["card"]), copy.deepcopy(written)
    dry_stamp, real_stamp = dry_card["model"].pop("created_at"), real_card["model"].pop("created_at")
    assert stamp.fullmatch(dry_stamp) and stamp.fullmatch(real_stamp)
    assert real_stamp >= dry_stamp  # real registration ran after the dry run (ISO UTC sorts lexically)
    assert real_card == dry_card


def test_register_dry_run_still_refuses(tmp_path, capsys):
    """A dry run keeps every refusal: a fold checkpoint exits 7 and an existing target exits 3."""
    world, run_dir, checkpoint_dir = refitted_world(tmp_path, capsys)
    registry = tmp_path / "registry"
    fold_dir = world.cv_dir / "cv" / "fold_0_rep_0" / "checkpoint" / "synthetic_v0_abmil__r0f0"
    code, out, err = run_register(
        capsys, "--checkpoint", as_trained(fold_dir, tmp_path / "trained_fold"), "--models-dir", registry,
        "--cv-run", world.cv_dir, "--refit-run", run_dir, "--allow-synthetic", "--dry-run",
    )
    assert code == 7 and "not a refit checkpoint" in err and out == ""
    assert not registry.exists()

    trained = as_trained(checkpoint_dir, tmp_path / "trained_copy")
    args = ("--checkpoint", trained, "--models-dir", registry, "--cv-run", world.cv_dir, "--refit-run", run_dir,
            "--allow-synthetic")
    assert run_register(capsys, *args)[0] == 0
    code, out, err = run_register(capsys, *args, "--dry-run")
    assert code == 3 and "overwrite" in err and out == ""
    assert sorted(p.name for p in registry.iterdir()) == ["synthetic_v0_abmil_v1"]  # no tmp entry beside the model


def test_register_a_failed_copy_leaves_no_temporary_directory(tmp_path, capsys, monkeypatch):
    """IN-06: copytree runs inside the try, so a failed copy cannot leave a hidden temporary directory."""
    world, run_dir, checkpoint_dir = refitted_world(tmp_path, capsys)
    trained = as_trained(checkpoint_dir, tmp_path / "trained_copy")
    registry = tmp_path / "registry"
    real_copytree = shutil.copytree

    def partial_copy(src, dst, *a, **kw):
        real_copytree(src, dst, *a, **kw)
        raise OSError("disk full")

    monkeypatch.setattr(register_model.shutil, "copytree", partial_copy)
    code, _, err = run_register(
        capsys, "--checkpoint", trained, "--models-dir", registry, "--cv-run", world.cv_dir,
        "--refit-run", run_dir, "--allow-synthetic",
    )
    assert code == 7, err
    assert _registry_untouched(registry)


# --------------------------------------------------------------------------- ablation members (09-17)
ABLATION_RUN_ID = "20990101-0000_ablation_00000000"
VARIANT = "V0"  # the synthetic world's variant: the protocol fixture below makes it the pre-registered deployed one


def _set_deployed_variant(world, variant: str) -> str:
    """Rewrite the live protocol's ``deployed_variant`` (the world's variant is V0) and return the file's new sha."""
    path = world.protocol_path
    text = path.read_text(encoding="utf-8")
    edited = re.sub(r"(?m)^deployed_variant: .*$", f"deployed_variant: {variant}", text)
    assert edited != text or f"deployed_variant: {variant}" in text
    path.write_text(edited, encoding="utf-8")
    return sha256(path)


def _write_comparisons(runs_root: Path, protocol_sha: str, *, complete: bool = True, name: str = ABLATION_RUN_ID) -> Path:
    """A minimal hand-written ``stats/comparisons.json`` (09-20 writes the real one) with H1-H3 and X1."""
    def entry(cid: str, a: str, b: str, family: str) -> dict:
        return {
            "id": cid, "family": family, "a": a, "b": b, "metric": "roc_auc", "J": 6, "mean_delta": 0.011,
            "ci95": [-0.03, 0.052], "p_raw": 0.4, "p_holm": 0.8,
            "conclusion_code": "no_detectable_difference" if family == "confirmatory" else "descriptive",
            "wording": f"No detectable difference at this sample size between {a} and {b}."
            if family == "confirmatory" else f"Descriptive only: {a} against {b}.",
        }

    doc = {
        "schema": "ablation-comparisons/1.0", "run_id": name, "protocol_sha256": protocol_sha,
        "cv_split_sha256": "0" * 64, "honesty_level": "SYNTHETIC-TESTED", "estimate_label": "synthetic fixture",
        "test_access_count": 0, "alpha": 0.05, "J": 6, "complete": complete,
        "comparisons": [
            entry("H1", "V4", "V3", "confirmatory"), entry("H2", "V3", "V1", "confirmatory"),
            entry("H3", "V4", "V0", "confirmatory"), entry("X1", "V1", "V2", "descriptive"),
        ],
    }
    path = runs_root / name / "stats" / "comparisons.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return path


def ablation_world(tmp_path, capsys, *, deployed_variant: str = VARIANT):
    """A refit whose CV run is nested under an ablation run, with the pre-registered deployed variant fixed.

    Returns ``(world, refit run dir, trained-provenance checkpoint copy with a training.ablation block, ablation
    run dir, protocol sha)``. ``world.cv_dir`` is the NESTED copy ``<runs>/<abl>/variants/V0``.
    """
    world, run_dir, checkpoint_dir = refitted_world(tmp_path, capsys)
    protocol_sha = _set_deployed_variant(world, deployed_variant)
    abl_dir = experiments_runs_dir() / ABLATION_RUN_ID
    nested = abl_dir / "variants" / VARIANT
    nested.parent.mkdir(parents=True)
    shutil.copytree(world.cv_dir, nested)
    world.cv_dir = nested
    _write_comparisons(experiments_runs_dir(), protocol_sha)
    trained = as_trained(checkpoint_dir, tmp_path / "trained_copy")

    def add_ablation(contract: dict) -> None:
        cv = contract["training"]["cv"]
        contract["training"]["ablation"] = {
            "variant_id": VARIANT, "table5_row": "synthetic row", "ablation_run_id": ABLATION_RUN_ID,
            "eval_protocol_sha256": protocol_sha, "cv_split_sha256": cv["cv_split_sha256"],
            "test_set_sha256": cv["test_set_sha256"], "deployed_by_protocol": deployed_variant == VARIANT,
        }

    _edit_json(trained / "checkpoint.json", add_ablation)
    return world, run_dir, trained, abl_dir, protocol_sha


def test_register_nested_cv_run_with_ablation_and_deployed(tmp_path, capsys):
    """Tracer (09-17): a nested CV run, --ablation-run and --deployed give a loadable model-card/1.1 card."""
    from wsi_ai.models.checkpoint import read_contract
    from wsi_ai.models.model_card import (
        DEPLOYED_SELECTED_BY,
        load_model_card,
        validate_model_card,
    )

    world, run_dir, trained, abl_dir, protocol_sha = ablation_world(tmp_path, capsys)
    assert world.cv_dir.parent.name == "variants"  # the CV run is nested (DR-03)
    registry = tmp_path / "registry"
    code, _, err = run_register(
        capsys, "--checkpoint", trained, "--models-dir", registry, "--cv-run", world.cv_dir, "--refit-run", run_dir,
        "--ablation-run", abl_dir, "--deployed", "--allow-synthetic",
    )
    assert code == 0, err
    registered = registry / "synthetic_v0_abmil_v1"
    card = load_model_card(registered)
    assert card is not None  # RESEARCH Pitfall 12: an invalid card would make this None
    assert card["schema"] == "model-card/1.1"
    assert card["deployment"] == {
        "status": "deployed", "variant_id": VARIANT, "selected_by": DEPLOYED_SELECTED_BY,
        "eval_protocol_sha256": protocol_sha,
    }
    ablation = card["ablation"]
    assert ablation["run_id"] == ABLATION_RUN_ID and ablation["estimate_label"] == "synthetic fixture"
    assert [h["id"] for h in ablation["hypotheses"]] == ["H1", "H2", "H3"]  # X1 (descriptive) is not a hypothesis
    assert ablation["hypotheses"][0]["comparison"] == "V4 vs V3" and ablation["hypotheses"][0]["p_holm"] == 0.8
    assert ablation["detectable_delta_note"]
    assert validate_model_card(
        card, contract=read_contract(registered), deployed_variant=VARIANT
    ) == []


# --------------------------------------------------------------------------- deployment by pre-registration (09-17 Task 2)
def _ablation_args(world, run_dir, trained, abl_dir, registry, *extra):
    return (
        "--checkpoint", trained, "--models-dir", registry, "--cv-run", world.cv_dir, "--refit-run", run_dir,
        "--ablation-run", abl_dir, "--allow-synthetic", *extra,
    )


def test_register_deployed_requires_protocol_variant(tmp_path, capsys):
    """T-09-58 / D-38: --deployed needs variant == the frozen protocol's deployed_variant (exit 2) and the protocol file
    the checkpoint and comparisons.json recorded (exit 3); nothing reaches the models dir either way."""
    world, run_dir, trained, abl_dir, protocol_sha = ablation_world(tmp_path, capsys, deployed_variant="V4")
    registry = tmp_path / "registry"
    args = _ablation_args(world, run_dir, trained, abl_dir, registry, "--deployed")

    # the protocol says V4, the checkpoint is V0: the results never choose the deployed model
    code, _, err = run_register(capsys, *args)
    assert code == 2, err
    assert "deployed_variant" in err and "V4" in err
    assert _registry_untouched(registry)

    # the same member without --deployed is an ablation member (no deployment claim)
    code, _, err = run_register(capsys, *_ablation_args(world, run_dir, trained, abl_dir, tmp_path / "member"))
    assert code == 0, err

    # a protocol edited after the run: its sha no longer equals the one the checkpoint recorded (exit 3)
    protocol_file = world.protocol_path
    protocol_file.write_text(
        protocol_file.read_text(encoding="utf-8").replace("deployed_variant: V4", "deployed_variant: V0"), encoding="utf-8"
    )
    edited_sha = sha256(protocol_file)
    assert edited_sha != protocol_sha
    code, _, err = run_register(capsys, *args)
    assert code == 3, err
    assert "protocol" in err and "sha" in err
    assert _registry_untouched(registry)

    # a comparisons.json made under another protocol file is refused the same way (exit 3)
    _edit_json(trained / "checkpoint.json", lambda c: c["training"]["ablation"].__setitem__("eval_protocol_sha256", edited_sha))
    code, _, err = run_register(capsys, *args)
    assert code == 3, err
    assert "comparisons" in err
    assert _registry_untouched(registry)

    # all three agree and the variant is the protocol's: accepted
    _write_comparisons(experiments_runs_dir(), edited_sha)
    code, _, err = run_register(capsys, *args)
    assert code == 0, err
    card = json.loads((registry / "synthetic_v0_abmil_v1" / "model_card.json").read_text(encoding="utf-8"))
    assert card["deployment"]["status"] == "deployed" and card["deployment"]["variant_id"] == "V0"


def test_register_ablation_member_card(tmp_path, capsys):
    """--ablation-run without --deployed: deployment.status ablation_member, variant and the ablation run id (D-37)."""
    from wsi_ai.models.model_card import load_model_card

    world, run_dir, trained, abl_dir, protocol_sha = ablation_world(tmp_path, capsys, deployed_variant="V4")
    registry = tmp_path / "registry"
    code, _, err = run_register(capsys, *_ablation_args(world, run_dir, trained, abl_dir, registry))
    assert code == 0, err
    card = load_model_card(registry / "synthetic_v0_abmil_v1")
    assert card is not None and card["schema"] == "model-card/1.1"
    assert card["deployment"] == {"status": "ablation_member", "variant_id": VARIANT, "eval_protocol_sha256": protocol_sha}
    assert "selected_by" not in card["deployment"]  # only a deployed model names who selected it
    assert card["ablation"]["run_id"] == ABLATION_RUN_ID

    # a trained registration needs the COMPLETE ablation (09-20 writes complete: false under --allow-partial); the
    # helper is called directly because the other trained-only refusals would fire first on a synthetic world
    from wsi_ai.models.checkpoint import read_contract

    _write_comparisons(experiments_runs_dir(), protocol_sha, complete=False)
    cv_run = cv_common.load_completed_cv_run(world.cv_dir)
    parsed = register_model.build_parser().parse_args(
        ["--checkpoint", str(trained), "--ablation-run", str(abl_dir)]
    )
    contract = read_contract(trained)
    assert register_model._ablation_problems(parsed, contract, cv_run)[2] == []  # a synthetic run may be partial
    cv_run.manifest["honesty_level"] = "TRAINED-ON-REAL"
    block, deployment, problems = register_model._ablation_problems(parsed, contract, cv_run)
    assert block is None and deployment is None
    assert any("complete" in p for p in problems)


def test_trained_registration_requires_the_ablation_bindings(tmp_path, capsys):
    """WR-03: for a TRAINED card a missing schema, test_access_count or ablation_run_id is not a verified value.

    The helper is called directly (as in ``test_register_ablation_member_card``): the other trained-only refusals
    would fire first on a synthetic world. A synthetic registration keeps the lenient defaults.
    """
    from wsi_ai.models.checkpoint import read_contract

    world, run_dir, trained, abl_dir, protocol_sha = ablation_world(tmp_path, capsys)
    cv_run = cv_common.load_completed_cv_run(world.cv_dir)
    parsed = register_model.build_parser().parse_args(["--checkpoint", str(trained), "--ablation-run", str(abl_dir)])
    comparisons = abl_dir / "stats" / "comparisons.json"

    def problems(*, trained_real: bool) -> list[str]:
        cv_run.manifest["honesty_level"] = "TRAINED-ON-REAL" if trained_real else "SYNTHETIC-TESTED"
        return register_model._ablation_problems(parsed, read_contract(trained), cv_run)[2]

    assert problems(trained_real=True) == [] and problems(trained_real=False) == []  # control: the complete fixture

    # 1. no schema
    _edit_json(comparisons, lambda d: d.pop("schema"))
    assert any("ablation-comparisons/1.0" in p for p in problems(trained_real=True))
    assert problems(trained_real=False) == []  # synthetic keeps the default
    _write_comparisons(experiments_runs_dir(), protocol_sha)

    # 2. no test_access_count (a missing value is not a verified zero)
    _edit_json(comparisons, lambda d: d.pop("test_access_count"))
    assert any("test_access_count" in p for p in problems(trained_real=True))
    assert problems(trained_real=False) == []
    _write_comparisons(experiments_runs_dir(), protocol_sha)
    _edit_json(comparisons, lambda d: d.__setitem__("test_access_count", 1))
    assert any("held-out test access" in p for p in problems(trained_real=True))
    _write_comparisons(experiments_runs_dir(), protocol_sha)
    assert problems(trained_real=True) == []

    # 3. a checkpoint whose training.ablation has no ablation_run_id is not bound to --ablation-run
    _edit_json(trained / "checkpoint.json", lambda c: c["training"]["ablation"].pop("ablation_run_id"))
    assert any("ablation_run_id" in p for p in problems(trained_real=True))
    assert problems(trained_real=False) == []
    _edit_json(trained / "checkpoint.json", lambda c: c["training"]["ablation"].__setitem__("ablation_run_id", "other"))
    assert any("another ablation run" in p for p in problems(trained_real=True))


def test_register_cv_run_outside_runs_dir_exit_2(tmp_path, capsys):
    """T-09-61: --cv-run and --ablation-run resolve through resolve_run_ref; a directory outside the runs dir exits 2."""
    world, run_dir, trained, abl_dir, _ = ablation_world(tmp_path, capsys)
    registry = tmp_path / "registry"
    elsewhere = tmp_path.parent / f"{tmp_path.name}_elsewhere"
    try:
        shutil.copytree(world.cv_dir, elsewhere / "cv")
        shutil.copytree(abl_dir, elsewhere / "abl")
        code, _, err = run_register(
            capsys, "--checkpoint", trained, "--models-dir", registry, "--cv-run", elsewhere / "cv",
            "--refit-run", run_dir, "--ablation-run", abl_dir, "--allow-synthetic",
        )
        assert code == 2, err
        code, _, err = run_register(
            capsys, "--checkpoint", trained, "--models-dir", registry, "--cv-run", world.cv_dir,
            "--refit-run", run_dir, "--ablation-run", elsewhere / "abl", "--allow-synthetic",
        )
        assert code == 2, err
        assert _registry_untouched(registry)
    finally:
        shutil.rmtree(elsewhere, ignore_errors=True)


def test_register_skipped_probe_run_accepted(tmp_path, capsys):
    """09-12: a CV run analysed with --skip-probes registers with null probe entries; a probe file that is simply gone
    (no skipped record) is still refused (D-31)."""
    from wsi_ai.models.model_card import load_model_card

    world, run_dir, checkpoint_dir = refitted_world(tmp_path, capsys)
    trained = as_trained(checkpoint_dir, tmp_path / "trained_copy")
    registry = tmp_path / "registry"
    args = ("--checkpoint", trained, "--models-dir", registry, "--cv-run", world.cv_dir, "--refit-run", run_dir,
            "--allow-synthetic")

    (world.cv_dir / "bias" / "site_probe.json").unlink()  # deleted, not skipped
    assert "probes" not in _manifest(world.cv_dir).get("analysis", {})
    code, _, err = run_register(capsys, *args)
    assert code == 7, err
    assert "bias files" in err
    assert _registry_untouched(registry)

    assert analyze_cv.main(["--run", str(world.cv_dir), *SMALL, "--skip-probes"]) == 0
    capsys.readouterr()
    assert _manifest(world.cv_dir)["analysis"]["probes"] == "skipped"
    assert not (world.cv_dir / "bias" / "site_probe.json").exists()
    assert not (world.cv_dir / "bias" / "scanner_probe.json").exists()
    assert (world.cv_dir / "bias" / "confounder_baselines.json").is_file()
    code, _, err = run_register(capsys, *args)
    assert code == 0, err
    card = load_model_card(registry / "synthetic_v0_abmil_v1")
    assert card is not None
    assert card["bias_checks"]["site_probe"] is None and card["bias_checks"]["scanner_probe"] is None
    assert card["bias_checks"]["confounder_baselines"] and "flags" in card["bias_checks"]

    # a skipped analysis that also lost the confounder baselines is still refused
    other_world = cv_common.load_completed_cv_run(world.cv_dir)
    assert other_world.bias is not None and other_world.bias["site_probe"] is None
    (world.cv_dir / "bias" / "confounder_baselines.json").unlink()
    assert cv_common.load_completed_cv_run(world.cv_dir).bias is None


# --------------------------------------------------------------------------- WR-05 / WR-01 bindings (09-17 Task 3)
def test_register_refuses_temperature_mismatch(tmp_path, capsys):
    """07-REVIEW WR-05: the card's calibration must come from the temperature the checkpoint was refit with."""
    world, run_dir, checkpoint_dir = refitted_world(tmp_path, capsys)
    _edit_json(
        world.cv_dir / "calibration" / "temperature.json", lambda t: t.__setitem__("temperature", t["temperature"] * 1.5)
    )
    code, _, err, registry = _register_trained(capsys, world, run_dir, checkpoint_dir, tmp_path)
    assert code == 7, err
    assert "temperature" in err
    assert _registry_untouched(registry)


def test_register_refuses_summary_mismatch(tmp_path, capsys):
    """07-REVIEW WR-05: cv/summary.json (re-analysed after the refit) must agree with the contract's training.cv.summary."""
    world, run_dir, checkpoint_dir = refitted_world(tmp_path, capsys)
    set_cv_auc(world, 0.5123)  # the CV summary only: the contract still records the value of the refit
    code, _, err, registry = _register_trained(capsys, world, run_dir, checkpoint_dir, tmp_path)
    assert code == 7, err
    assert "summary" in err and "roc_auc" in err
    assert _registry_untouched(registry)


def test_register_refuses_reduced_bootstrap_for_trained(tmp_path, capsys):
    """07-REVIEW WR-05: a TRAINED-ON-REAL run analysed with n_boot below the protocol's bootstrap.B is not registrable."""
    world, run_dir, checkpoint_dir = refitted_world(tmp_path, capsys)
    assert _manifest(world.cv_dir)["analysis"]["n_boot"] == 100  # SMALL, against the protocol's B of 10000
    for path in (world.cv_dir / "run_manifest.json", run_dir / "run_manifest.json"):
        _edit_json(path, lambda m: m.__setitem__("honesty_level", "TRAINED-ON-REAL"))
    code, _, err, registry = _register_trained(capsys, world, run_dir, checkpoint_dir, tmp_path)
    assert code == 7, err
    assert "n_boot" in err and "10000" in err
    assert _registry_untouched(registry)

    # with the protocol's B recorded the n_boot refusal goes away (the canonical-guard refusal of a synthetic refit stays)
    _edit_json(world.cv_dir / "run_manifest.json", lambda m: m["analysis"].__setitem__("n_boot", 10000))
    code, _, err, registry = _register_trained(capsys, world, run_dir, checkpoint_dir, tmp_path / "again")
    assert code == 7, err
    assert "n_boot" not in err and "canonical" in err


def test_register_refuses_live_lock_nonzero(tmp_path, capsys):
    """07-REVIEW WR-01: the live held-out lock is re-read at registration; any access count but 0 refuses (exit 7)."""
    from wsi_ai.evaluation.test_lock import TestLock

    world, run_dir, checkpoint_dir = refitted_world(tmp_path, capsys)
    lock = TestLock.from_cv_split_dict(json.loads(world.out.read_text(encoding="utf-8")))
    assert lock.test_set_sha256 == _manifest(world.cv_dir)["split"]["test_set_sha256"]
    assert lock.access_count() == 0
    code, _, err, registry = _register_trained(capsys, world, run_dir, checkpoint_dir, tmp_path)
    assert code == 0, err  # the untouched lock does not block a registration

    lock.path.parent.mkdir(parents=True, exist_ok=True)
    lock.path.write_text(
        json.dumps({"schema": "test-lock/1.0", "access_count": 1, "accesses": [], "refusals": []}), encoding="utf-8"
    )
    code, _, err, registry = _register_trained(capsys, world, run_dir, checkpoint_dir, tmp_path / "touched")
    assert code == 7, err
    assert "held-out test lock" in err and "1 access" in err
    assert _registry_untouched(registry)

    # a lock key that is not the CV run's test_set_sha256 is refused as well
    lock.path.unlink()
    _edit_json(world.cv_dir / "run_manifest.json", lambda m: m["split"].__setitem__("test_set_sha256", "f" * 64))
    code, _, err, registry = _register_trained(capsys, world, run_dir, checkpoint_dir, tmp_path / "other_key")
    assert code == 7, err
    assert "held-out test lock" in err and "test_set_sha256" in err
    assert _registry_untouched(registry)


def test_refit_seed_override_default_unchanged(tmp_path, capsys):
    """16-07 (D-08, C9, T-16-16): without --seed the refit keeps split.refit.seed (1337) in the contract and the manifest;
    --seed 3337 sets training.refit.seed and seeds.refit to 3337 and trains different weights. Nothing else changes."""
    world = completed_cv_world(tmp_path, capsys)
    default_dir, other_dir = tmp_path / "refit_default_seed", tmp_path / "refit_seed_3337"
    code, out, err = run_refit_cli(world, capsys, "--run-dir", default_dir)
    assert code == 0, err[-3000:]
    default_summary = json.loads(out)
    code, out, err = run_refit_cli(world, capsys, "--run-dir", other_dir, "--seed", 3337)
    assert code == 0, err[-3000:]
    other_summary = json.loads(out)

    def record(run_dir: Path) -> tuple[dict, dict]:
        contract = json.loads((run_dir / "checkpoint" / "synthetic_v0_abmil_v1" / "checkpoint.json").read_text())
        return contract, _manifest(run_dir)

    default_contract, default_manifest = record(default_dir)
    other_contract, other_manifest = record(other_dir)
    assert default_contract["training"]["refit"]["seed"] == 1337
    assert default_manifest["seeds"]["refit"] == 1337
    assert other_contract["training"]["refit"]["seed"] == 3337
    assert other_manifest["seeds"]["refit"] == 3337
    assert default_summary["weights_sha256"] != other_summary["weights_sha256"]
    # the seed changes the init only: the pre-registered E and the calibration are those of the default refit
    assert default_summary["refit_epochs"] == other_summary["refit_epochs"]
    assert default_contract["calibration"]["temperature"] == other_contract["calibration"]["temperature"]
    # the flag is optional: the parser default is None (= today's behaviour)
    assert refit_model.build_parser().parse_args(["--config", "c.yaml", "--cv-run", "r"]).seed is None
