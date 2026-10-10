"""train_mil.py on the Phase 5 contracts: test gate, run manifest, exit-code table, sanitised provenance.

All tests run the real CLI on the SYNTHETIC fixture of ``test_experiment_scripts.py``. Metrics from the
synthetic features say nothing about cancer subtyping.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import yaml
from test_experiment_scripts import EXPERIMENTS, REPO, synthetic_experiment  # noqa: F401  (fixture import)
from wsi_ai.evaluation.protocol import protocol_file_sha256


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
