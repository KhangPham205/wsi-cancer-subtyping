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
