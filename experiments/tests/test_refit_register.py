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
from pathlib import Path

import analyze_cv
import refit_model
import yaml
from site_cohort_fixtures import (
    make_v2_protocol,
    run_cv_world,
    run_freeze_cli,
    write_v0_config,
)
from test_run_cv import SMALL, cv_run_dirs, run_main
from wsi_ai.datasets import tcga_nsclc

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


def completed_cv_world(tmp_path, capsys, **config_kwargs):
    """The D-17 world frozen, amended to v2 and driven through a complete CV run plus an explicit analysis."""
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
    return world


def run_refit_cli(world, capsys, *extra):
    code = refit_model.main(["--config", str(world.cfg_path), "--cv-run", str(world.cv_dir), *map(str, extra)])
    out = capsys.readouterr()
    return code, out.out, out.err


def refit_run_dirs(tmp_path) -> list[Path]:
    return sorted(p for p in tmp_path.iterdir() if p.is_dir() and "_refit_v0_" in p.name)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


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
    assert cv["eval_protocol_sha256"] == world.v2.v2_sha and cv["cv_run_id"] == world.cv_dir.name
    assert (cv["grouping"], cv["n_folds"], cv["n_repeats"], cv["label"]) == ("site", 3, 2, "model-selection estimate")
    assert set(cv["summary"]) == {"roc_auc", "balanced_accuracy", "accuracy", "brier"}
    assert set(cv["summary"]["roc_auc"]) == {"mean", "sd", "ci95", "ci_method"}
    assert cv["lr_selection"] == {"pilot_run_id": world.v2.pilot_dir.name, "learning_rate": 1e-4}
    assert "fold" not in cv  # a refit is not a fold model

    refit = contract["training"]["refit"]
    assert set(refit) == {"train_n", "inner_val_n", "best_epoch", "stopped_early", "seed"}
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
