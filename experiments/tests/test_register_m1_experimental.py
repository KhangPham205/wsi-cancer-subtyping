"""``register_model.py --experimental`` for the M1 Phase-19/20 layout (20D-D4, Task 3).

Phase-19-layout fixture runs plus a tiny ``context_mil``/mamba checkpoint with random weights in tmp dirs
(never real ``data/`` or the real registry). Nothing here is a performance claim.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest

import register_model
from wsi_ai.evaluation.refit_rule import canonical_refit_block
from wsi_ai.features.encoder_specs import ENCODER_SPECS
from wsi_ai.models.checkpoint import (
    PROVENANCE_TRAINED,
    CheckpointContract,
    read_contract,
    save_checkpoint,
    software_versions,
)
from wsi_ai.models.context_mil import ContextMILConfig
from wsi_ai.models.factory import build_model
from wsi_ai.models.model_card import validate_model_card

SPLIT_SHA = "1" * 64
CACHE_SHA = "2" * 64
BINDING_SHA = "3" * 64
DEFAULTS_SHA = "4" * 64
BEST_EPOCHS = [2, 4, 2, 2, 1, 3, 1, 3, 2, 1, 3, 1, 3, 4, 1]
SELECTED_EPOCHS = 2
LEARNING_RATE = 1e-4
TEMPERATURE = 1.25
MODEL_ID = "tcga_nsclc_m1_context_mil_mamba_phikonv2_v1"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def _write_m1_cv_run(runs: Path) -> Path:
    """The M1-style CV dir: run_config + summary + 15 r{repeat}f{fold} units."""
    cv_dir = runs / "phase20d_m1_cv_v2"
    _write_json(cv_dir / "run_config.json", {
        "architecture": "context_mil", "cache_manifest_sha256": CACHE_SHA,
        "config_sha256": "5" * 64, "extraction_map_sha256": "6" * 64,
        "learning_rate": LEARNING_RATE, "protocol_sha256": register_model.M1_PROTOCOL_SHA256,
        "protocol_status": "signed", "run_binding_sha256": BINDING_SHA,
        "split_sha256": SPLIT_SHA, "training_defaults_sha256": DEFAULTS_SHA, "variant": "M1",
    })
    _write_json(cv_dir / "summary.json", {
        "variant": "M1", "n_units_completed": 15, "n_units_expected": 15, "test_access_count": 0,
        "protocol_sha256": register_model.M1_PROTOCOL_SHA256,
        "best_epoch_distribution": {"max": 4.0, "median": 2.0, "min": 1.0, "n": 15,
                                    "values": [float(e) for e in BEST_EPOCHS]},
        "metrics": {"roc_auc": {"mean": 0.84, "sd": 0.06, "ci95": [0.76, 0.91],
                                "ci_method": "corrected_repeated_cv_t"}},
        "pooled_oof": {"roc_auc": 0.83},
    })
    for repeat in range(3):
        for fold in range(5):
            unit = cv_dir / f"r{repeat}f{fold}"
            _write_json(unit / "report.json", {
                "unit": {"variant": "M1", "repeat": repeat, "fold": fold},
                "best_epoch": BEST_EPOCHS[repeat * 5 + fold],
            })
            oof = [{"repeat": repeat, "fold": fold, "logits": [0.4, -0.4], "true_index": 0}
                   for _ in range(4)]
            _write_json(unit / "oof.json", oof)
    return cv_dir


def _m1_contract() -> CheckpointContract:
    config = ContextMILConfig(
        in_dim=1024, num_classes=2, hidden_dim=16, attention_dim=8, dropout=0.0,
        mixer="mamba",
        mixer_config={"direction": "bi", "positional_encoding": False, "scan_backend": "kernel"},
        max_full_bag=4096,
    )
    encoder = {
        "role": "primary", "encoder_id": "phikon_v2", "encoder_version": "1.0.0",
        "encoder_weights_sha256": "0" * 64, "preprocessing_fingerprint": "9762f2843cec828d",
        "embedding_dim": 1024, "license": ENCODER_SPECS["phikon_v2"].license,
    }
    return CheckpointContract(
        model_id=MODEL_ID, model_version="0.0.1", architecture="context_mil",
        model_config=config.to_dict(),
        task={"task_id": "synthetic_task", "task_name": "Synthetic",
              "label_mapping": {"LUAD": 0, "LUSC": 1}, "num_classes": 2, "prediction_unit": "slide"},
        embedding_dim=1024,
        encoder={k: encoder[k] for k in (
            "encoder_id", "encoder_version", "encoder_weights_sha256", "preprocessing_fingerprint")},
        encoders=[encoder],
        patch_extraction={"resolution_mode": "native_level", "output_width": 256, "output_height": 256,
                          "target_mpp_x": None, "target_mpp_y": None, "native_level": 0},
        feature_algorithm={"name": "frozen_encoder_patch_features", "version": "1.0.0"},
        training={
            "cv": {"n_units": 15, "cv_split_sha256": SPLIT_SHA, "config_sha256": "c" * 64,
                   "source_sha256": "s" * 64},
            "refit": {"train_n": 100, "inner_val_n": 20, "seed": 1337, "rule": "fixed_epochs",
                      "epochs": SELECTED_EPOCHS, "epochs_from": "cv_median_best_epoch", "median": "lower",
                      "weights": "final_epoch", "lr_scheduler": "none", "early_stopping": "none",
                      "inner_val_role": "monitoring_and_guard"},
        },
        software=software_versions(), provenance=PROVENANCE_TRAINED, format_version="1.2",
        requires_coords=True, coord_unit="grid", ordering="hilbert",
        supports_exact_contribution=True, permutation_invariant=True,
        calibration={"method": "temperature", "temperature": TEMPERATURE, "fitted_on": "pooled_oof_logits"},
    )


def _write_m1_checkpoint(tmp_path: Path) -> Path:
    """A tiny context_mil/mamba checkpoint with random weights (never real data)."""
    contract = _m1_contract()
    assert contract.validate() == []
    directory = tmp_path / MODEL_ID
    save_checkpoint(directory, contract, build_model("context_mil", contract.model_config))
    return directory


def _write_m1_refit_run(runs: Path, cv_dir: Path, checkpoint_dir: Path) -> Path:
    """The ``refit_context_baselines.py``-layout refit dir bound to the CV run and the checkpoint."""
    refit_dir = runs / "phase20d_m1_refit"
    _write_json(refit_dir / "refit_source.json", {
        "schema": "phase19-refit-source/1", "variant": "M1",
        "cv_config_sha256": _sha(cv_dir / "run_config.json"),
        "cv_summary_sha256": _sha(cv_dir / "summary.json"),
        "best_epochs": list(BEST_EPOCHS), "selected_epochs": SELECTED_EPOCHS,
        "protocol_sha256": register_model.M1_PROTOCOL_SHA256, "binding_sha256": BINDING_SHA,
        "split_sha256": SPLIT_SHA, "cache_manifest_sha256": CACHE_SHA,
    })
    _write_json(refit_dir / "calibration.json", {
        "schema": "phase19-calibration/1", "method": "temperature", "temperature": TEMPERATURE,
        "fitted_on": "pooled_oof_logits", "repeats": 3,
        "per_repeat_t": {"rep_0": 1.2, "rep_1": 1.25, "rep_2": 1.3},
        "bounds": [-3.0, 3.0], "at_bound": False,
        "before": {"brier": 0.12, "ece_em5": 0.06, "nll": 0.4},
        "after_crossfit": {"brier": 0.1, "ece_em5": 0.03, "nll": 0.3, "n_fits": 45, "n_fits_at_bound": 0},
        "after_insample": {"brier": 0.1, "ece_em5": 0.02, "nll": 0.29},
        "transfer_note": "T is fitted on cross-validation logits and applied to the refit model.",
    })
    _write_json(refit_dir / "refit_result.json", {
        "schema": "phase19-refit-result/1", "variant": "M1", "status": "completed",
        "epochs": SELECTED_EPOCHS, "learning_rate": LEARNING_RATE, "temperature": TEMPERATURE,
        "guard": {"passed": True, "failed": [], "thresholds": canonical_refit_block()["guard"]},
        "source_sha256": _sha(refit_dir / "refit_source.json"),
        "calibration_sha256": _sha(refit_dir / "calibration.json"),
        "checkpoint_sha256": _sha(checkpoint_dir / "checkpoint.json"),
        "weights_sha256": _sha(checkpoint_dir / "model_weights.pt"),
    })
    return refit_dir


def _fixture_world(tmp_path: Path) -> tuple[Path, Path]:
    runs = Path(str(tmp_path))  # WSI_EXPERIMENTS_RUNS_DIR is tmp_path (conftest autouse fixture)
    cv_dir = _write_m1_cv_run(runs)
    checkpoint_dir = _write_m1_checkpoint(tmp_path / "ckpt")
    refit_dir = _write_m1_refit_run(runs, cv_dir, checkpoint_dir)
    return checkpoint_dir, refit_dir


def _dry_run(capsys, checkpoint_dir: Path, *extra) -> tuple[int, dict, str]:
    code = register_model.main([
        "--checkpoint", str(checkpoint_dir), "--cv-run", "phase20d_m1_cv_v2",
        "--refit-run", "phase20d_m1_refit", "--models-dir", str(checkpoint_dir.parent / "registry"),
        "--experimental", "--inference-override", "mixer_config.scan_backend=reference",
        "--dry-run", *[str(a) for a in extra],
    ])
    out = capsys.readouterr()
    payload = json.loads(out.out) if code == 0 else {}
    return code, payload, out.err


def test_experimental_dry_run_passes_with_the_m1_card(tmp_path, capsys):
    checkpoint_dir, _ = _fixture_world(tmp_path)
    code, payload, _ = _dry_run(capsys, checkpoint_dir)
    assert code == 0, payload
    assert payload["dry_run"] is True and payload["model_id"] == MODEL_ID
    assert payload["target_exists"] is False
    card = payload["card"]
    assert card["schema"] == "model-card/1.1"
    assert card["deployment"]["status"] == "experimental"
    assert card["inference_overrides"] == {"mixer_config.scan_backend": "reference"}
    assert card["license_notice"] == ENCODER_SPECS["phikon_v2"].license
    assert [e["encoder_id"] for e in card["encoders"]] == ["phikon_v2"]
    assert card["model"]["variant"] is None
    assert card["cv_estimate"]["mean"] == 0.84 and card["cv_estimate"]["J"] == 15
    assert "not selected under ADR-75" in card["cv_estimate"]["label"]
    assert card["held_out_test"]["status"] == "not_yet_evaluated"
    assert card["held_out_test"]["test_access_count"] == 0
    assert "held_out" not in json.dumps(card["metrics"])
    assert "parity_note" in card and "K-03a" in card["parity_note"]
    contract = read_contract(checkpoint_dir)
    assert validate_model_card(card, contract=contract) == []
    # --dry-run writes nothing: no registry entry appears.
    assert not (checkpoint_dir.parent / "registry" / MODEL_ID).exists()


def test_second_override_exits_2(tmp_path, capsys):
    checkpoint_dir, _ = _fixture_world(tmp_path)
    code = register_model.main([
        "--checkpoint", str(checkpoint_dir), "--cv-run", "phase20d_m1_cv_v2",
        "--refit-run", "phase20d_m1_refit", "--models-dir", str(checkpoint_dir.parent / "registry"),
        "--experimental", "--inference-override", "mixer_config.scan_backend=reference",
        "--inference-override", "mixer_config.scan_backend=kernel", "--dry-run",
    ])
    assert code == 2
    out = capsys.readouterr()
    assert "mixer_config.scan_backend=reference" in out.err


def test_missing_override_exits_2(tmp_path, capsys):
    checkpoint_dir, _ = _fixture_world(tmp_path)
    code = register_model.main([
        "--checkpoint", str(checkpoint_dir), "--cv-run", "phase20d_m1_cv_v2",
        "--refit-run", "phase20d_m1_refit", "--models-dir", str(checkpoint_dir.parent / "registry"),
        "--experimental", "--dry-run",
    ])
    assert code == 2


def test_test_access_in_cv_refuses(tmp_path, capsys):
    checkpoint_dir, _ = _fixture_world(tmp_path)
    runs = Path(str(tmp_path))
    summary_path = runs / "phase20d_m1_cv_v2" / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary["test_access_count"] = 1
    summary_path.write_text(json.dumps(summary, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    code, _, err = _dry_run(capsys, checkpoint_dir)
    assert code == 7
    assert "test_access" in err
