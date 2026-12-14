"""CPU-only tests for the M1-capable ``experiments/refit_context_baselines.py``.

No GPU, no real data, no training: :func:`validate_cv_output` is exercised on a
small synthetic CV directory (2 repeats x 2 folds with fabricated
``report.json``/``oof.json`` under ``tmp_path``), and the ``--variant`` choices
are checked through the script's ``--help`` text. Everything here is SYNTHETIC.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
import refit_context_baselines as refit

SCRIPT = Path(__file__).resolve().parent.parent / "refit_context_baselines.py"

PINS = {
    "protocol_sha256": "p" * 64,
    "split_sha256": "s" * 64,
    "cache_manifest_sha256": "c" * 64,
    "run_binding_sha256": "b" * 64,
    "training_defaults_sha256": "d" * 64,
}


def _expected(variant: str = "M1") -> dict:
    return {
        "variant": variant, "learning_rate": 1e-4, "protocol_status": "signed", **PINS,
    }


def _write_cv_dir(root: Path, *, variant: str = "M1", repeats: int = 2, folds: int = 2,
                  rows_per_unit: int = 2) -> Path:
    """Fabricate a small CV output dir; slide ids repeat across repeats (same dev set)."""
    cv_dir = root / variant / "lr1e-4"
    cv_dir.mkdir(parents=True)
    (cv_dir / "run_config.json").write_text(
        json.dumps(_expected(variant), sort_keys=True) + "\n", encoding="utf-8")
    (cv_dir / "summary.json").write_text(
        json.dumps({
            "variant": variant, "n_units_completed": repeats * folds,
            "n_units_expected": repeats * folds, "test_access_count": 0,
            "protocol_sha256": PINS["protocol_sha256"],
        }, sort_keys=True) + "\n", encoding="utf-8")
    for repeat in range(repeats):
        for fold in range(folds):
            unit = cv_dir / f"r{repeat}f{fold}"
            unit.mkdir(parents=True)
            (unit / "report.json").write_text(
                json.dumps({"unit": {"repeat": repeat, "fold": fold, "variant": variant},
                            "best_epoch": 1 + (repeat + fold) % 3}, sort_keys=True) + "\n",
                encoding="utf-8")
            oof = [{"repeat": repeat, "fold": fold,
                    "slide_id": f"slide_syn_f{fold}i{i:02d}",
                    "logits": [0.2, -0.1], "true_index": 0}
                   for i in range(rows_per_unit)]
            (unit / "oof.json").write_text(
                json.dumps(oof, sort_keys=True) + "\n", encoding="utf-8")
    return cv_dir


def test_variant_choices_include_m1() -> None:
    proc = subprocess.run([sys.executable, str(SCRIPT), "--help"],
                          capture_output=True, text=True, cwd=SCRIPT.parent)
    assert proc.returncode == 0, proc.stderr[-1000:]
    variant_line = next(line for line in proc.stdout.splitlines() if "--variant" in line)
    assert "M1" in variant_line and "P1" in variant_line and "P1-cls" in variant_line


def test_validate_cv_output_accepts_synthetic_m1_dir(tmp_path: Path) -> None:
    cv_dir = _write_cv_dir(tmp_path)
    out = refit.validate_cv_output(cv_dir, variant="M1", expected=_expected(),
                                   repeats=2, folds=2)
    assert out["n_units"] == 4
    assert out["best_epochs"] == [1, 2, 2, 3]
    assert len(out["rows"]) == 8


def test_validate_cv_output_rejects_tampered_variant(tmp_path: Path) -> None:
    cv_dir = _write_cv_dir(tmp_path, variant="P1")
    with pytest.raises(ValueError, match="does not match the frozen refit inputs"):
        refit.validate_cv_output(cv_dir, variant="M1", expected=_expected("M1"),
                                 repeats=2, folds=2)


def test_validate_cv_output_rejects_config_mismatch(tmp_path: Path) -> None:
    cv_dir = _write_cv_dir(tmp_path)
    config_path = cv_dir / "run_config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["protocol_sha256"] = "0" * 64
    config_path.write_text(json.dumps(config, sort_keys=True) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="does not match the frozen refit inputs"):
        refit.validate_cv_output(cv_dir, variant="M1", expected=_expected(),
                                 repeats=2, folds=2)


def test_validate_cv_output_rejects_accessed_test(tmp_path: Path) -> None:
    cv_dir = _write_cv_dir(tmp_path)
    summary_path = cv_dir / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary["test_access_count"] = 1
    summary_path.write_text(json.dumps(summary, sort_keys=True) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="incomplete or disagrees"):
        refit.validate_cv_output(cv_dir, variant="M1", expected=_expected(),
                                 repeats=2, folds=2)


def test_validate_cv_output_rejects_incomplete_coverage(tmp_path: Path) -> None:
    cv_dir = _write_cv_dir(tmp_path)
    oof_path = cv_dir / "r1f1" / "oof.json"
    oof = json.loads(oof_path.read_text(encoding="utf-8"))
    oof_path.write_text(json.dumps(oof[:-1], sort_keys=True) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="same development slides"):
        refit.validate_cv_output(cv_dir, variant="M1", expected=_expected(),
                                 repeats=2, folds=2)


# --- refit model config must equal the CV run's (2026-12-14: the first M1 refit recorded scan_backend "auto"
# while the signed M1 CV recorded "kernel", because the refit script never passed --scan-backend) ---------------

M1_CV_MODEL = {"attention_dim": 128, "dropout": 0.25, "hidden_dim": 256, "max_full_bag": 32768, "mixer": "mamba",
               "mixer_config": {"direction": "bi", "positional_encoding": False, "scan_backend": "kernel"}}


def test_refit_model_check_accepts_identical_config() -> None:
    cfg = {"architecture": "context_mil", "model": json.loads(json.dumps(M1_CV_MODEL))}
    refit.check_refit_model_matches_cv(cfg, {"architecture": "context_mil", "model": M1_CV_MODEL})


def test_refit_model_check_rejects_other_scan_backend() -> None:
    model = json.loads(json.dumps(M1_CV_MODEL))
    model["mixer_config"]["scan_backend"] = "auto"
    with pytest.raises(ValueError, match="refit model differs"):
        refit.check_refit_model_matches_cv({"architecture": "context_mil", "model": model},
                                           {"architecture": "context_mil", "model": M1_CV_MODEL})


def test_refit_model_check_rejects_other_architecture() -> None:
    with pytest.raises(ValueError, match="refit architecture differs"):
        refit.check_refit_model_matches_cv({"architecture": "abmil", "model": M1_CV_MODEL},
                                           {"architecture": "context_mil", "model": M1_CV_MODEL})


def test_scan_backend_flag_is_exposed() -> None:
    out = subprocess.run([sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True, check=True).stdout
    assert "--scan-backend" in out and "kernel" in out


def test_real_m1_cv_config_records_kernel_scan() -> None:
    real = Path(__file__).resolve().parents[2] / "data/kaggle-output-phase20b-m1-cv-v2/runs/M1/lr1e-4/run_config.json"
    if not real.is_file():
        pytest.skip("signed M1 CV output not on this host (git-ignored data/)")
    cfg = json.loads(real.read_text(encoding="utf-8"))
    assert cfg["model"]["mixer_config"]["scan_backend"] == "kernel"


def test_model_id_flag_is_exposed() -> None:
    out = subprocess.run([sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True, check=True).stdout
    assert "--model-id" in out
