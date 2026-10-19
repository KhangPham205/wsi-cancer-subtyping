"""run_manifest.json writer (EVL-02 manifest part; D-38)."""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest
from wsi_ai.evaluation.protocol import load_protocol, protocol_file_sha256
from wsi_ai.evaluation.run_manifest import (
    HONESTY_LEVELS,
    RUN_MANIFEST_SCHEMA,
    RunManifestError,
    git_state,
    hardware_snapshot,
    honesty_level_for,
    load_run_manifest,
    make_run_id,
    software_snapshot,
    update_run_manifest,
    write_run_manifest,
)
from wsi_ai.runtime.paths import (
    PathLeakError,
    RunDirError,
    eval_protocol_path,
    experiments_runs_dir,
    repo_root,
)

CORE_KEYS = {
    "schema", "run_id", "kind", "status", "created_at", "finished_at", "honesty_level",
    "git", "command", "config", "eval_protocol", "data", "split", "models", "encoders",
    "seeds", "hardware", "software", "gpu_lease", "test_access", "test_access_count",
    "deviations",
}


def _write(name: str = "r1", **kwargs) -> Path:
    base = {
        "run_id": name,
        "kind": "train",
        "honesty_level": "SYNTHETIC-TESTED",
        "data": {"task_id": "t", "dataset_sha256": None, "source": "synthetic"},
    }
    base.update(kwargs)
    return write_run_manifest(experiments_runs_dir() / name, **base)


def test_required_fields_and_protocol_sha() -> None:
    payload = json.loads(_write().read_text(encoding="utf-8"))
    assert CORE_KEYS <= set(payload)
    assert payload["schema"] == RUN_MANIFEST_SCHEMA
    assert payload["eval_protocol"]["sha256"] == protocol_file_sha256()
    assert payload["eval_protocol"]["path"] == "experiments/configs/eval_protocol.yaml"
    # the live protocol is frozen in place by 07-02: compare with what the file says, not a literal
    live_status = load_protocol(eval_protocol_path(), require_frozen=False)["status"]
    assert payload["eval_protocol"]["status"] == live_status
    assert payload["models"] == [] and payload["encoders"] == [] and payload["deviations"] == []
    assert payload["seeds"] is None
    assert payload["test_access_count"] == 0
    assert set(payload["git"]) == {"commit", "dirty", "branch"}


def test_missing_protocol_file_raises(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    import wsi_ai.evaluation.run_manifest as rm

    monkeypatch.setattr(rm, "eval_protocol_path", lambda: tmp_path / "absent.yaml")
    with pytest.raises(RunManifestError):
        _write("r_missing")
    assert not (experiments_runs_dir() / "r_missing" / "run_manifest.json").exists()


def test_make_run_id_format() -> None:
    now = datetime(2026, 10, 6, 9, 5)
    assert make_run_id("train", "ab" * 32, now=now) == "20261006-0905_train_abababab"
    for bad in ("Train", "1x", "", "a" * 40, "a-b"):
        with pytest.raises(ValueError):
            make_run_id(bad, "ab" * 32, now=now)
    with pytest.raises(ValueError):
        make_run_id("train", "abc", now=now)


def test_honesty_level_validated() -> None:
    with pytest.raises(RunManifestError):
        _write("r_bad", honesty_level="PERFECT")
    assert honesty_level_for("synthetic_test_fixture") == "SYNTHETIC-TESTED"
    assert honesty_level_for("trained_on_labeled_data") == "TRAINED-ON-REAL"
    assert set(HONESTY_LEVELS) >= {"SYNTHETIC-TESTED", "TRAINED-ON-REAL"}


def test_absolute_paths_refused() -> None:
    with pytest.raises(PathLeakError):
        _write("r_abs", data={"source": "/home/x/labels.csv"})
    assert not (experiments_runs_dir() / "r_abs" / "run_manifest.json").exists()


def test_run_dir_outside_runs_refused(tmp_path_factory: pytest.TempPathFactory) -> None:
    outside = tmp_path_factory.mktemp("elsewhere")
    with pytest.raises(RunDirError):
        write_run_manifest(
            outside, run_id="x", kind="train", honesty_level="IMPLEMENTED", data={}
        )


def test_extra_merged_without_collision() -> None:
    payload = json.loads(_write("r_extra", extra={"heldout": {"auc": 0.5}}).read_text())
    assert payload["heldout"] == {"auc": 0.5}
    with pytest.raises(RunManifestError):
        _write("r_extra2", extra={"git": {}})


def test_snapshot_imports_no_torch() -> None:
    code = (
        "import sys\n"
        "from wsi_ai.evaluation.run_manifest import hardware_snapshot, software_snapshot\n"
        "hw = hardware_snapshot(); sw = software_snapshot()\n"
        "assert 'torch' not in sys.modules\n"
        "assert 'python' in sw and 'wsi_ai' in sw\n"
        "for k in ('numpy', 'scipy', 'h5py', 'PyYAML', 'torch', 'torchvision', 'timm', 'openslide-python'):\n"
        "    assert k in sw, k\n"
        "assert 'hostname' not in hw and 'user' not in hw\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, cwd=str(repo_root() / "src" / "ai")
    )
    assert result.returncode == 0, result.stderr
    assert isinstance(hardware_snapshot(), dict) and isinstance(software_snapshot(), dict)


def test_git_state_without_repo_returns_reason(tmp_path) -> None:
    state = git_state(tmp_path)
    assert state["commit"] is None and state["dirty"] is None and state["branch"] is None
    assert state["reason"]


def test_update_and_load_roundtrip() -> None:
    path = _write("r_up")
    run_dir = path.parent
    update_run_manifest(run_dir, status="failed")
    loaded = load_run_manifest(run_dir)
    assert loaded["status"] == "failed"
    assert loaded["run_id"] == "r_up" and loaded["eval_protocol"]["sha256"] == protocol_file_sha256()


def test_argv_absolute_paths_reduced(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = repo_root() / "experiments" / "configs" / "train_abmil.yaml"
    monkeypatch.setattr(sys, "argv", ["/usr/local/bin/train_abmil", "--config", str(cfg)])
    payload = json.loads(_write("r_argv").read_text())
    assert payload["command"]["cli"] == "train_abmil"
    assert payload["command"]["argv"] == ["--config", "experiments/configs/train_abmil.yaml"]


def test_argv_flag_equals_absolute_path_reduced(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = repo_root() / "experiments" / "configs" / "train_abmil.yaml"
    monkeypatch.setattr(sys, "argv", ["train", f"--config={cfg}", "--out=/home/alice/x"])
    payload = json.loads(_write("r_argv_eq").read_text())
    assert payload["command"]["argv"] == ["--config=experiments/configs/train_abmil.yaml", "--out=x"]
    assert "alice" not in json.dumps(payload)


def test_scrub_arg_forms(monkeypatch: pytest.MonkeyPatch) -> None:
    """``_scrub_arg`` is total: every absolute-path shape is reduced, nothing raises (WR-01)."""
    from wsi_ai.evaluation.run_manifest import _scrub_arg

    monkeypatch.setenv("HOME", "/home/zed")
    cfg = repo_root() / "experiments" / "configs" / "train_abmil.yaml"

    short = _scrub_arg("-o/home/carol/x")
    assert short == "-ox" and "/home" not in short and "carol" not in short

    roots = _scrub_arg("--roots=data:/home/dave/y")
    assert roots == "--roots=data:y" and "dave" not in roots and "/home" not in roots

    both = _scrub_arg("--x=/tmp/a,/home/bob/b")
    assert both == "--x=a,b" and "/tmp" not in both and "bob" not in both

    home = _scrub_arg("~/cfg.yaml")
    assert home == "cfg.yaml" and "~" not in home and "/home" not in home and "zed" not in home
    assert _scrub_arg("~") == "<path>"  # the home directory's own name is the user name
    assert _scrub_arg("~nosuchuser_wsi/x") == "<path>"  # unexpandable ~user form is redacted

    assert _scrub_arg(str(cfg)) == "experiments/configs/train_abmil.yaml"
    assert _scrub_arg(f"--config={cfg}") == "--config=experiments/configs/train_abmil.yaml"

    assert _scrub_arg(r"C:\Users\eve\run.yaml") == "run.yaml"
    assert _scrub_arg(r"\\srv\share\f.csv") == "f.csv"
    assert "/home" not in _scrub_arg("file:///home/frank/x.csv")
    assert "frank" not in _scrub_arg("file:///home/frank/x.csv")

    for unchanged in ("LUAD/LUSC", "0.5", "--device=cuda:0", "--lr", "", "http://127.0.0.1:11434/api"):
        assert _scrub_arg(unchanged) == unchanged

    for hostile in ("/", "//", "=/", ",/", ":/", "/a\x00b", "~\x00", "-o", "-o/", "--=/x,"):
        assert isinstance(_scrub_arg(hostile), str)  # never raises


def test_manifest_with_hostile_argv(monkeypatch: pytest.MonkeyPatch) -> None:
    from wsi_ai.runtime.paths import assert_no_absolute_paths

    monkeypatch.setenv("HOME", "/home/zed")
    argv = [
        "train",
        "-o/home/carol/x",
        "--roots=data:/home/dave/y",
        "--x=/tmp/a,/home/bob/b",
        "~/cfg.yaml",
        "~",
        "LUAD/LUSC",
        "0.5",
        "--device=cuda:0",
        "/a\x00b",
    ]
    monkeypatch.setattr(sys, "argv", argv)
    path = _write("r_hostile")
    text = path.read_text(encoding="utf-8")
    assert_no_absolute_paths(json.loads(text), where="t")
    for leaked in ("/home", "carol", "dave", "bob", "zed", "~"):
        assert leaked not in text, leaked
    assert json.loads(text)["command"]["argv"][5:8] == ["LUAD/LUSC", "0.5", "--device=cuda:0"]


def test_update_refuses_core_provenance_keys() -> None:
    path = _write("r_up_guard")
    run_dir = path.parent
    with pytest.raises(RunManifestError):
        update_run_manifest(run_dir, honesty_level="REAL-VERIFIED")
    with pytest.raises(RunManifestError):
        update_run_manifest(run_dir, test_access_count=0)
    update_run_manifest(run_dir, status="failed", note_extra="ok")
    loaded = load_run_manifest(run_dir)
    assert loaded["status"] == "failed" and loaded["note_extra"] == "ok"
