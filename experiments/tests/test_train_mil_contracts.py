"""train_mil.py on the Phase 5 contracts: test gate, run manifest, exit-code table, sanitised provenance.

All tests run the real CLI on the SYNTHETIC fixture of ``test_experiment_scripts.py``. Metrics from the
synthetic features say nothing about cancer subtyping.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import yaml
from test_experiment_scripts import (  # noqa: F401  (synthetic_experiment is a fixture import)
    EXPERIMENTS,
    PATCH,
    REPO,
    run,
    synthetic_experiment,
)
from wsi_ai.evaluation.protocol import protocol_file_sha256
from wsi_ai.features.feature_store import FeatureCacheIdentity, FeatureCacheWriter
from wsi_ai.imaging.patch_manifest import PatchManifest


def run_cli(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """Run ``train_mil.py`` with the repository root pinned to this checkout."""
    full_env = {**os.environ, "WSI_REPO_ROOT": str(REPO), **(env or {})}
    return subprocess.run(
        [sys.executable, str(EXPERIMENTS / "train_mil.py"), *args],
        capture_output=True, text=True, timeout=600, env=full_env,
    )


def read_cfg(exp: Path) -> dict:
    return yaml.safe_load((exp / "train.yaml").read_text())


def write_cfg(exp: Path, cfg: dict) -> Path:
    path = exp / "train.yaml"
    path.write_text(yaml.safe_dump(cfg))
    return path


def run_dirs(exp: Path, prefix: str) -> list[Path]:
    return sorted(p for p in (exp / "runs").iterdir() if p.name.startswith(prefix + "-"))


def only_run_dir(exp: Path, prefix: str) -> Path:
    found = run_dirs(exp, prefix)
    assert len(found) == 1, found
    return found[0]


# ---------------------------------------------------------------- tracer (Task 1)
def test_run_manifest_written_with_protocol_sha_and_access_count(synthetic_experiment):
    proc = run_cli("--config", str(synthetic_experiment / "train.yaml"))
    assert proc.returncode == 0, proc.stderr[-3000:] + proc.stdout[-2000:]
    run_dir = only_run_dir(synthetic_experiment, "synthetic_run")

    manifest = json.loads((run_dir / "run_manifest.json").read_text())
    assert manifest["eval_protocol"]["sha256"] == protocol_file_sha256()
    assert manifest["honesty_level"] == "SYNTHETIC-TESTED"
    assert manifest["test_access_count"] == 1
    assert manifest["kind"] == "train"
    assert "Held-out test accessed 1 time(s)" in proc.stdout

    report = json.loads((run_dir / "report.json").read_text())
    assert report["schema"] == "train-report/1.1"
    assert report["test_access"]["status"] == "granted"
    assert report["test_access"]["count"] == 1
    assert report["metrics"]["test"]["n_samples"] > 0


def test_second_test_access_refused_exit_4(synthetic_experiment):
    first = run_cli("--config", str(synthetic_experiment / "train.yaml"))
    assert first.returncode == 0, first.stderr[-3000:] + first.stdout[-2000:]

    cfg = read_cfg(synthetic_experiment)
    cfg["run_name"] = "second_run"
    cfg["model_id"] = "synthetic_abmil_second"
    cfg["training"]["seed"] = 99  # a new checkpoint on the SAME test ids
    second = run_cli("--config", str(write_cfg(synthetic_experiment, cfg)))
    assert second.returncode == 4, second.stderr[-3000:] + second.stdout[-2000:]

    report = json.loads((only_run_dir(synthetic_experiment, "second_run") / "report.json").read_text())
    assert report["test_access"]["status"] == "refused"
    assert report["metrics"]["test"] is None
    assert report["predictions"]["test"] == []


# ------------------------------------------------------- exit-code table (Task 2)
def last_json_line(text: str) -> dict:
    return json.loads(text.strip().splitlines()[-1])


def test_gpu_busy_exit_5(synthetic_experiment):
    from wsi_ai.runtime.gpu_lease import GpuLease
    from wsi_ai.runtime.paths import gpu_lock_path

    lease = GpuLease(gpu_lock_path(), holder_kind="cli", holder_id="test_holder", purpose="test")
    lease.acquire(0.0)
    try:
        proc = run_cli("--config", str(synthetic_experiment / "train.yaml"),
                       "--gpu-lease", "on", "--lease-wait-s", "0.3")
    finally:
        lease.release()
    assert proc.returncode == 5, proc.stderr[-3000:] + proc.stdout[-2000:]
    err = last_json_line(proc.stderr)
    assert err["error"] == "gpu_busy" and err["reason"] == "lease_timeout" and err["message"]
    run_dir = only_run_dir(synthetic_experiment, "synthetic_run")
    assert not (run_dir / "report.json").exists()  # never trained, not even on the CPU
    assert not (run_dir / "checkpoint").exists()
    assert "Training abmil" not in proc.stdout


def missing_features_cfg(exp: Path) -> Path:
    cfg = read_cfg(exp)
    cfg["features"]["patch_extraction"] = {**cfg["features"]["patch_extraction"], "native_level": 1}
    return write_cfg(exp, cfg)


def test_missing_features_exit_6(synthetic_experiment):
    proc = run_cli("--config", str(missing_features_cfg(synthetic_experiment)))
    assert proc.returncode == 6, proc.stderr[-3000:] + proc.stdout[-2000:]
    err = last_json_line(proc.stderr)
    assert err["error"] == "missing_features" and err["n_missing"] > 0
    assert "no compatible feature cache" in err["message"]
    assert not (only_run_dir(synthetic_experiment, "synthetic_run") / "report.json").exists()


def test_missing_features_stderr_has_no_slide_ids(synthetic_experiment):
    proc = run_cli("--config", str(missing_features_cfg(synthetic_experiment)))
    assert proc.returncode == 6
    slide_ids = [line.split(",")[0] for line in (synthetic_experiment / "labels.csv").read_text().splitlines()[1:]]
    assert slide_ids and not any(sid in proc.stderr for sid in slide_ids)
    assert str(synthetic_experiment) not in proc.stderr


def test_lease_off_with_cuda_exit_2(synthetic_experiment):
    cfg = read_cfg(synthetic_experiment)
    cfg["training"]["device"] = "cuda"
    proc = run_cli("--config", str(write_cfg(synthetic_experiment, cfg)), "--gpu-lease", "off")
    assert proc.returncode == 2, proc.stderr[-3000:] + proc.stdout[-2000:]
    assert "lease" in proc.stderr.lower()
    runs = synthetic_experiment / "runs"
    assert not runs.exists() or not any(runs.iterdir())  # rejected before anything was created


def test_run_dir_outside_runs_exit_2(synthetic_experiment, tmp_path):
    outside = tmp_path.parent / f"outside_runs_{tmp_path.name}"
    cfg = read_cfg(synthetic_experiment)
    cfg["output_dir"] = str(outside)
    proc = run_cli("--config", str(write_cfg(synthetic_experiment, cfg)))
    assert proc.returncode == 2, proc.stderr[-3000:] + proc.stdout[-2000:]
    assert not outside.exists()


def test_run_dir_exists_exit_3(synthetic_experiment, monkeypatch, capsys):
    import importlib.util

    spec = importlib.util.spec_from_file_location("train_mil_under_test", EXPERIMENTS / "train_mil.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setenv("WSI_REPO_ROOT", str(REPO))
    monkeypatch.setattr(module.time, "strftime", lambda fmt: "20000101-000000")
    (synthetic_experiment / "runs" / "synthetic_run-20000101-000000").mkdir(parents=True)
    assert module.main(["--config", str(synthetic_experiment / "train.yaml")]) == 3
    assert "exists" in capsys.readouterr().err


def test_new_test_access_without_reason_exit_2(synthetic_experiment):
    proc = run_cli("--config", str(synthetic_experiment / "train.yaml"), "--new-test-access")
    assert proc.returncode == 2, proc.stderr[-3000:] + proc.stdout[-2000:]
    assert "--reason" in proc.stderr


# ------------------------------------------------- new config keys and flags (Task 3)
def rebuild_caches(exp: Path, encoders: list[dict]) -> None:
    """Replace the fixture's caches: one cache per encoder spec for every slide, all from ONE extraction."""
    shutil.rmtree(exp / "processed")
    rng = np.random.default_rng(5)
    rows = (exp / "labels.csv").read_text().splitlines()[1:]
    for row in rows:
        slide_id, _, _, label_name = row.split(",")
        label = {"neg": 0, "pos": 1}[label_name]
        n = int(rng.integers(15, 40))
        manifest = PatchManifest(
            directory=Path("/nonexistent"),
            metadata={"slide_id": slide_id, "slide_version": "1:1:1", "extraction_id": "ext_" + "1" * 16,
                      "extraction_config": dict(PATCH), "native_level": 0, "native_level_downsample": 1.0,
                      "footprint": {"width": 256, "height": 256}, "coordinate_system": "level0_wsi_pixels",
                      "patch_count": n},
            patch_ids=[f"p{i:06d}" for i in range(n)], x_level0=np.arange(n) * 256, y_level0=np.zeros(n, np.int64),
            width_level0=np.full(n, 256), height_level0=np.full(n, 256), output_width=256, output_height=256,
            tissue_fraction=np.ones(n, np.float32),
        )
        for enc in encoders:
            ident = FeatureCacheIdentity.build(
                manifest, encoder_id=enc["encoder_id"], encoder_version="0.0.1",
                encoder_weights_sha256="synthetic", preprocessing_fingerprint=enc["fingerprint"],
            )
            emb = rng.normal(size=(n, enc["dim"])).astype(np.float32)
            emb[: max(1, n // 4), label] += 3.0
            with FeatureCacheWriter(exp / "processed", ident, manifest, enc["dim"],
                                    {"encoder_id": enc["encoder_id"], "category": "synthetic test fixture"}) as w:
                w.write_batch(np.arange(n), emb)
                w.commit({"note": "synthetic"})


REAL_ENCODER = {"encoder_id": "resnet50_trunc_imagenet", "fingerprint": "527fffca099d25b1", "dim": 16}


def real_provenance_cfg(exp: Path, **overrides) -> Path:
    rebuild_caches(exp, [REAL_ENCODER])
    cfg = read_cfg(exp)
    cfg["provenance"] = "trained_on_labeled_data"
    cfg["features"] = {"encoder_id": REAL_ENCODER["encoder_id"], "patch_extraction": dict(PATCH)}
    cfg.update(overrides)
    return write_cfg(exp, cfg)


def test_real_provenance_first_access_needs_confirmation(synthetic_experiment):
    cfg_path = real_provenance_cfg(synthetic_experiment)
    first = run_cli("--config", str(cfg_path))
    assert first.returncode == 0, first.stderr[-3000:] + first.stdout[-2000:]
    assert "NOTE" in first.stdout and "Held-out test accessed 0 time(s)" in first.stdout
    run_dir = only_run_dir(synthetic_experiment, "synthetic_run")
    report = json.loads((run_dir / "report.json").read_text())
    assert report["test_access"]["status"] == "locked_not_evaluated"
    assert report["metrics"]["test"] is None
    manifest = json.loads((run_dir / "run_manifest.json").read_text())
    assert manifest["honesty_level"] == "TRAINED-ON-REAL" and manifest["test_access_count"] == 0

    cfg = read_cfg(synthetic_experiment)
    cfg["run_name"] = "confirmed_run"
    cfg["model_id"] = "synthetic_abmil_confirmed"
    second = run_cli("--config", str(write_cfg(synthetic_experiment, cfg)), "--confirm-test-access")
    assert second.returncode == 0, second.stderr[-3000:] + second.stdout[-2000:]
    report2 = json.loads((only_run_dir(synthetic_experiment, "confirmed_run") / "report.json").read_text())
    assert report2["test_access"]["status"] == "granted" and report2["test_access"]["count"] == 1
    assert report2["metrics"]["test"]["n_samples"] > 0


def test_new_test_access_with_reason_counts_two(synthetic_experiment):
    first = run_cli("--config", str(synthetic_experiment / "train.yaml"))
    assert first.returncode == 0, first.stderr[-3000:] + first.stdout[-2000:]
    cfg = read_cfg(synthetic_experiment)
    cfg["run_name"] = "retrained"
    cfg["model_id"] = "synthetic_abmil_retrained"
    cfg["training"]["seed"] = 77
    second = run_cli("--config", str(write_cfg(synthetic_experiment, cfg)),
                     "--new-test-access", "--reason", "retrained with a different seed")
    assert second.returncode == 0, second.stderr[-3000:] + second.stdout[-2000:]
    report = json.loads((only_run_dir(synthetic_experiment, "retrained") / "report.json").read_text())
    assert report["test_access"]["count"] == 2 and report["test_access"]["is_new"] is True
    assert "Held-out test accessed 2 time(s)" in second.stdout


def test_report_task_extra_sanitised_and_no_raw_patient_ids(synthetic_experiment):
    labels = synthetic_experiment / "labels.csv"
    lines = labels.read_text().splitlines()
    out = [lines[0]]
    for line in lines[1:]:
        slide_id, ref, patient, label = line.split(",")
        out.append(f"{slide_id},{ref},SYNPAT-{int(patient[1:]):04d},{label}")
    labels.write_text("\n".join(out) + "\n")
    task = yaml.safe_load((synthetic_experiment / "task.yaml").read_text())
    task["extra"] = {"cohort": {"label_csv": str(labels)}}
    (synthetic_experiment / "task.yaml").write_text(yaml.safe_dump(task))

    proc = run_cli("--config", str(synthetic_experiment / "train.yaml"))
    assert proc.returncode == 0, proc.stderr[-3000:] + proc.stdout[-2000:]
    run_dir = only_run_dir(synthetic_experiment, "synthetic_run")
    report_text = (run_dir / "report.json").read_text()
    contract_text = (run_dir / "checkpoint" / "synthetic_abmil_script" / "checkpoint.json").read_text()
    for text in (report_text, contract_text):
        assert "SYNPAT" not in text
        assert str(synthetic_experiment) not in text
    assert json.loads(report_text)["task"]["extra"]["cohort"]["label_csv"] == "labels.csv"
    assert json.loads(contract_text)["task"]["extra"]["cohort"]["label_csv"] == "labels.csv"
    assert json.loads(report_text)["task"]["dataset_manifest"] == "labels.csv"


def test_paper_defaults_config_scheduler_logged(synthetic_experiment):
    cfg = read_cfg(synthetic_experiment)
    cfg["training_defaults"] = str(EXPERIMENTS / "configs" / "train_paper_defaults.yaml")
    cfg["training"] = {"learning_rate": 1e-3, "epochs": 3, "device": "cpu"}
    cfg["model"] = {}
    ok = run_cli("--config", str(write_cfg(synthetic_experiment, cfg)))
    assert ok.returncode == 0, ok.stderr[-3000:] + ok.stdout[-2000:]
    report = json.loads((only_run_dir(synthetic_experiment, "synthetic_run") / "report.json").read_text())
    assert report["training_config"]["lr_scheduler"]["type"] == "reduce_on_plateau"
    assert report["history"] and all("lr" in row for row in report["history"])

    del cfg["training"]["learning_rate"]
    cfg["run_name"] = "no_lr"
    bad = run_cli("--config", str(write_cfg(synthetic_experiment, cfg)))
    assert bad.returncode == 2, bad.stderr[-3000:] + bad.stdout[-2000:]
    assert "learning_rate" in bad.stderr


def test_two_encoder_config_contract_11_registers(synthetic_experiment, tmp_path):
    rebuild_caches(synthetic_experiment, [
        {"encoder_id": "test_tiny_cnn", "fingerprint": "fp", "dim": 16},
        {"encoder_id": "test_tiny_cnn_b", "fingerprint": "fp", "dim": 8},
    ])
    cfg = read_cfg(synthetic_experiment)
    cfg["features"] = {
        "encoders": [{"role": "a", "encoder_id": "test_tiny_cnn"}, {"role": "b", "encoder_id": "test_tiny_cnn_b"}],
        "patch_extraction": dict(PATCH),
    }
    proc = run_cli("--config", str(write_cfg(synthetic_experiment, cfg)))
    assert proc.returncode == 0, proc.stderr[-3000:] + proc.stdout[-2000:]
    run_dir = only_run_dir(synthetic_experiment, "synthetic_run")
    ckpt = run_dir / "checkpoint" / "synthetic_abmil_script"
    contract = json.loads((ckpt / "checkpoint.json").read_text())
    assert contract["format_version"] == "1.1"
    assert [e["role"] for e in contract["encoders"]] == ["a", "b"]
    assert contract["embedding_dim"] == 24
    report = json.loads((run_dir / "report.json").read_text())
    assert [e["role"] for e in report["encoders"]] == ["a", "b"]
    assert len(report["feature_selection"]["selectors"]) == 2

    models = tmp_path / "models"
    registered = run("register_model.py", "--checkpoint", str(ckpt), "--models-dir", str(models), "--allow-synthetic")
    assert registered.returncode == 0, registered.stderr[-3000:]


def test_both_feature_styles_exit_2(synthetic_experiment):
    cfg = read_cfg(synthetic_experiment)
    cfg["features"]["encoders"] = [{"role": "a", "encoder_id": "test_tiny_cnn"}]
    proc = run_cli("--config", str(write_cfg(synthetic_experiment, cfg)))
    assert proc.returncode == 2, proc.stderr[-3000:] + proc.stdout[-2000:]


def test_unknown_architecture_exit_2(synthetic_experiment):
    cfg = read_cfg(synthetic_experiment)
    cfg["architecture"] = "not_an_architecture"
    proc = run_cli("--config", str(write_cfg(synthetic_experiment, cfg)))
    assert proc.returncode == 2, proc.stderr[-3000:] + proc.stdout[-2000:]
    assert "architecture" in proc.stderr


# --------------------------------------------- 07-16: divergence, held-out record, D-03(d)
def load_cli():
    """Import ``experiments/train_mil.py`` as a fresh module so tests can monkeypatch its names."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("train_mil_under_test", EXPERIMENTS / "train_mil.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_train_mil_divergence_exit_1(synthetic_experiment, monkeypatch, capsys):
    import wsi_ai.training.trainer as trainer
    from wsi_ai.evaluation.metrics import NonFiniteProbabilitiesError

    def boom(*args, **kwargs):
        raise NonFiniteProbabilitiesError("y_prob contains non-finite values (NaN/inf); refusing to compute metrics.")

    module = load_cli()
    monkeypatch.setenv("WSI_REPO_ROOT", str(REPO))
    monkeypatch.setattr(trainer, "classification_metrics", boom)
    code = module.main(["--config", str(synthetic_experiment / "train.yaml")])
    assert code == 1 and code != 2
    err = last_json_line(capsys.readouterr().err)
    assert err["error"] == "training_diverged" and err["stage"] == "training" and err["message"]
    slide_ids = [ln.split(",")[0] for ln in (synthetic_experiment / "labels.csv").read_text().splitlines()[1:]]
    assert not any(sid in json.dumps(err) for sid in slide_ids)
    run_dir = only_run_dir(synthetic_experiment, "synthetic_run")
    assert not (run_dir / "checkpoint").exists() and not (run_dir / "report.json").exists()


def _granted_synthetic(exp: Path, monkeypatch, module) -> None:
    monkeypatch.setenv("WSI_REPO_ROOT", str(REPO))
    assert module is not None and (exp / "train.yaml").is_file()


def _assert_record_kept(exp: Path, *, eval_error: str) -> dict:
    run_dir = only_run_dir(exp, "synthetic_run")
    report = json.loads((run_dir / "report.json").read_text())
    manifest = json.loads((run_dir / "run_manifest.json").read_text())
    assert report["test_access"]["status"] == "granted_evaluation_failed"
    assert report["test_access"]["count"] == 1
    assert report["test_access"]["eval_error"] == eval_error
    assert report["metrics"]["test"] is None and report["predictions"]["test"] == []
    assert manifest["test_access"]["status"] == "granted_evaluation_failed"
    assert manifest["test_access_count"] == 1
    return report


def test_test_eval_failure_after_grant_keeps_record(synthetic_experiment, monkeypatch, capsys):
    module = load_cli()
    _granted_synthetic(synthetic_experiment, monkeypatch, module)

    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(module, "evaluate_ids", boom)
    code = module.main(["--config", str(synthetic_experiment / "train.yaml")])
    assert code == 3
    err = last_json_line(capsys.readouterr().err)
    assert err["error"] == "test_evaluation_failed" and err["reason"] == "RuntimeError"
    _assert_record_kept(synthetic_experiment, eval_error="RuntimeError")


def test_test_eval_missing_features_after_grant_exit_6(synthetic_experiment, monkeypatch, capsys):
    from wsi_ai.training.runner import MissingFeaturesError

    module = load_cli()
    _granted_synthetic(synthetic_experiment, monkeypatch, module)

    def gone(*args, **kwargs):
        raise MissingFeaturesError(1, {"test": ["x"]})

    monkeypatch.setattr(module, "evaluate_ids", gone)
    code = module.main(["--config", str(synthetic_experiment / "train.yaml")])
    assert code == 6
    err = last_json_line(capsys.readouterr().err)
    assert err["error"] == "missing_features" and err["n_missing"] == 1
    _assert_record_kept(synthetic_experiment, eval_error="MissingFeaturesError")


def test_lock_busy_maps_to_integrity(synthetic_experiment, monkeypatch, capsys):
    from wsi_ai.runtime.filelock import LockBusyError

    module = load_cli()
    _granted_synthetic(synthetic_experiment, monkeypatch, module)

    def busy(self, *args, **kwargs):
        raise LockBusyError("held by someone else: x.lock")

    monkeypatch.setattr(module.TestLock, "acquire", busy)
    code = module.main(["--config", str(synthetic_experiment / "train.yaml")])
    assert code == 3
    assert "busy or unreadable" in capsys.readouterr().err


def test_unreadable_lock_file_maps_to_integrity(synthetic_experiment, monkeypatch, capsys):
    from wsi_ai.evaluation.test_lock import TestLock

    module = load_cli()
    _granted_synthetic(synthetic_experiment, monkeypatch, module)

    def corrupt(self):  # what a half-written / hand-edited lock file does inside acquire()
        json.loads("{not json")

    monkeypatch.setattr(TestLock, "_read", corrupt)
    assert module.main(["--config", str(synthetic_experiment / "train.yaml")]) == 3
    assert "busy or unreadable" in capsys.readouterr().err


def add_split_column(exp: Path) -> None:
    """Predefined patient-level split: P0-P17 train, P18-P23 val, P24-P29 test (the cohort-style layout)."""
    labels = exp / "labels.csv"
    lines = labels.read_text().splitlines()
    out = [lines[0] + ",split"]
    for line in lines[1:]:
        patient = int(line.split(",")[2][1:])
        out.append(line + "," + ("train" if patient < 18 else "val" if patient < 24 else "test"))
    labels.write_text("\n".join(out) + "\n")


def test_train_mil_refuses_locked_test_policy(synthetic_experiment):
    add_split_column(synthetic_experiment)
    cfg = read_cfg(synthetic_experiment)
    cfg["test_policy"] = "locked"
    proc = run_cli("--config", str(write_cfg(synthetic_experiment, cfg)))
    assert proc.returncode == 4, proc.stderr[-3000:] + proc.stdout[-2000:]
    err = last_json_line(proc.stderr)
    assert err["error"] == "test_access_refused" and err["reason"] == "cohort_test_locked"
    assert "run_cv.py" in err["message"]
    assert not (synthetic_experiment / "runs").exists()  # refused before any run dir


def test_train_mil_refuses_real_cohort_test_by_default(synthetic_experiment):
    add_split_column(synthetic_experiment)
    # (a) test rows and no test_policy
    proc = run_cli("--config", str(synthetic_experiment / "train.yaml"))
    assert proc.returncode == 4, proc.stderr[-3000:] + proc.stdout[-2000:]
    assert last_json_line(proc.stderr)["reason"] == "cohort_test_locked"
    assert not (synthetic_experiment / "runs").exists()

    # (b) evaluate needs BOTH the flag and a reason; the config key alone is refused
    cfg = read_cfg(synthetic_experiment)
    cfg["test_policy"] = "evaluate"
    cfg_path = write_cfg(synthetic_experiment, cfg)
    alone = run_cli("--config", str(cfg_path))
    assert alone.returncode == 4, alone.stderr[-3000:] + alone.stdout[-2000:]
    assert not (synthetic_experiment / "runs").exists()
    # ... and the flags alone (no test_policy: evaluate) are refused too
    cfg.pop("test_policy")
    flags_only = run_cli("--config", str(write_cfg(synthetic_experiment, cfg)),
                         "--new-test-access", "--reason", "phase 16 rehearsal")
    assert flags_only.returncode == 4, flags_only.stderr[-3000:] + flags_only.stdout[-2000:]
    assert not (synthetic_experiment / "runs").exists()

    # (c) policy + flag + reason passes the guard; the Phase 5 lock then decides (granted here)
    cfg["test_policy"] = "evaluate"
    ok = run_cli("--config", str(write_cfg(synthetic_experiment, cfg)),
                 "--new-test-access", "--reason", "phase 16 rehearsal")
    assert ok.returncode == 0, ok.stderr[-3000:] + ok.stdout[-2000:]


def test_train_mil_refuses_cohort_declared_in_task_yaml(synthetic_experiment):
    task = yaml.safe_load((synthetic_experiment / "task.yaml").read_text())
    task["dataset"] = {"cohort_id": "coh_0000000000000000", "test_split": "site_disjoint"}
    (synthetic_experiment / "task.yaml").write_text(yaml.safe_dump(task))
    proc = run_cli("--config", str(synthetic_experiment / "train.yaml"))  # no split column in the CSV
    assert proc.returncode == 4, proc.stderr[-3000:] + proc.stdout[-2000:]
    assert last_json_line(proc.stderr)["reason"] == "cohort_test_locked"
    assert not (synthetic_experiment / "runs").exists()


def test_train_mil_unknown_test_policy_exit_2(synthetic_experiment):
    cfg = read_cfg(synthetic_experiment)
    cfg["test_policy"] = "peek"
    proc = run_cli("--config", str(write_cfg(synthetic_experiment, cfg)))
    assert proc.returncode == 2, proc.stderr[-3000:] + proc.stdout[-2000:]
    assert "test_policy" in proc.stderr
