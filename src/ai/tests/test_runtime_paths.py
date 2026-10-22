"""Tests for ``wsi_ai.runtime.paths`` (D-01, D-02, D-49 rule helper).

Pure path logic: no test creates a lock file or touches ``data/``.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from wsi_ai.runtime import paths

AI_ROOT = Path(__file__).resolve().parents[1]
REPO = Path(__file__).resolve().parents[3]

ENV_HELPERS = [
    ("WSI_DATA_DIR", paths.raw_data_dir),
    ("WSI_PROCESSED_DIR", paths.processed_dir),
    ("WSI_MODELS_DIR", paths.models_dir),
    ("WSI_ENCODER_WEIGHTS_DIR", paths.encoder_weights_dir),
    ("WSI_JOBS_DIR", paths.jobs_dir),
    ("WSI_EVAL_LOCKS_DIR", paths.eval_locks_dir),
    ("WSI_SPLITS_DIR", paths.splits_dir),
    ("WSI_EXPERIMENTS_RUNS_DIR", paths.experiments_runs_dir),
    ("WSI_KNOWLEDGE_DIR", paths.knowledge_dir),
    ("WSI_KNOWLEDGE_DATA_DIR", paths.knowledge_data_dir),
    ("WSI_INDEXES_DIR", paths.rag_indexes_dir),
]
ALL_DIR_VARS = [var for var, _ in ENV_HELPERS] + ["WSI_REPO_ROOT"]


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """No WSI_* directory variable set: every helper returns its repository default."""
    for var in ALL_DIR_VARS:
        monkeypatch.delenv(var, raising=False)
    return monkeypatch


def _probe_env(**extra: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + existing if existing else "")
    env.update(extra)
    return env


def _probe(cwd: Path, **extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "wsi_ai.runtime.paths", "--json"],
        cwd=cwd,
        env=_probe_env(**extra),
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_repo_root_detected(clean_env, tmp_path):
    root = paths.repo_root()
    assert root == REPO
    assert (root / "src" / "ai" / "wsi_ai").is_dir()
    assert (root / "experiments").is_dir()
    clean_env.setenv("WSI_REPO_ROOT", str(tmp_path))
    with pytest.raises(paths.PathConfigError):
        paths.repo_root()


@pytest.mark.parametrize(("var", "helper"), ENV_HELPERS)
def test_env_absolute_override(clean_env, tmp_path, var, helper):
    target = tmp_path / "custom"
    clean_env.setenv(var, str(target))
    assert helper() == target


def test_env_tilde_expands_under_home(clean_env, tmp_path):
    clean_env.setenv("HOME", str(tmp_path))
    clean_env.setenv("USERPROFILE", str(tmp_path))
    clean_env.setenv("WSI_JOBS_DIR", "~/x")
    assert paths.jobs_dir() == tmp_path / "x"


@pytest.mark.parametrize(("var", "helper"), ENV_HELPERS)
def test_relative_env_rejected(clean_env, var, helper):
    default = helper()
    clean_env.setenv(var, "rel/x")
    with pytest.raises(paths.PathConfigError) as excinfo:
        helper()
    assert var in str(excinfo.value)
    assert "rel/x" not in str(excinfo.value)
    clean_env.setenv(var, "")
    assert helper() == default


def test_cwd_independent(clean_env, tmp_path):
    names = [
        "repo_root", "data_root", "raw_data_dir", "processed_dir", "models_dir",
        "encoder_weights_dir", "jobs_dir", "gpu_lock_path", "eval_locks_dir", "splits_dir",
        "experiments_runs_dir", "experiments_dir", "experiments_configs_dir", "eval_protocol_path",
    ]  # fmt: skip
    before = {n: getattr(paths, n)() for n in names}
    clean_env.chdir(tmp_path)
    after = {n: getattr(paths, n)() for n in names}
    assert before == after
    assert all(p.is_absolute() for p in after.values())


def test_gpu_lock_path_default_and_explicit(clean_env, tmp_path):
    assert paths.gpu_lock_path() == REPO / "data" / "jobs" / "gpu.lock"
    explicit = tmp_path / "j"
    assert paths.gpu_lock_path(explicit) == explicit / "gpu.lock"
    with pytest.raises(paths.PathConfigError):
        paths.gpu_lock_path(Path("rel"))


def test_splits_dir_default_and_override(clean_env, tmp_path):
    assert paths.splits_dir() == REPO / "data" / "splits"
    clean_env.setenv("WSI_SPLITS_DIR", str(tmp_path / "s"))
    assert paths.splits_dir() == tmp_path / "s"


def test_fixed_experiment_paths(clean_env):
    assert paths.experiments_dir() == REPO / "experiments"
    assert paths.experiments_configs_dir() == REPO / "experiments" / "configs"
    assert paths.eval_protocol_path() == REPO / "experiments" / "configs" / "eval_protocol.yaml"


def test_assert_run_dir_allowed_inside_outside_symlink(clean_env, tmp_path):
    runs = tmp_path / "runs"
    inside = runs / "a"
    inside.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    clean_env.setenv("WSI_EXPERIMENTS_RUNS_DIR", str(runs))

    assert paths.assert_run_dir_allowed(inside) == inside.resolve()
    assert paths.assert_run_dir_allowed(inside / "nested" / "refit") == (inside / "nested" / "refit").resolve()
    for bad in (runs, outside, runs / ".." / "escape", Path("../escape")):
        with pytest.raises(paths.RunDirError):
            paths.assert_run_dir_allowed(bad)

    link = runs / "link"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable on this host")
    with pytest.raises(paths.RunDirError):
        paths.assert_run_dir_allowed(link)
    with pytest.raises(paths.RunDirError):
        paths.assert_run_dir_allowed(link / "child")


def test_relative_to_repo(clean_env, tmp_path):
    assert paths.relative_to_repo(REPO / "experiments" / "configs" / "x.yaml") == "experiments/configs/x.yaml"
    jobs = tmp_path / "jobs"
    jobs.mkdir()
    clean_env.setenv("WSI_JOBS_DIR", str(jobs))
    assert paths.relative_to_repo(jobs / "a" / "b.json") == "$WSI_JOBS_DIR/a/b.json"
    assert paths.relative_to_repo(tmp_path / "elsewhere" / "f.txt") == "f.txt"


def test_relative_to_repo_prefers_most_specific_env_root(clean_env, tmp_path):
    jobs = tmp_path / "jobs"
    jobs.mkdir()
    clean_env.setenv("WSI_EXPERIMENTS_RUNS_DIR", str(tmp_path))
    clean_env.setenv("WSI_JOBS_DIR", str(jobs))
    assert paths.relative_to_repo(jobs / "gpu.lock") == "$WSI_JOBS_DIR/gpu.lock"
    assert paths.relative_to_repo(tmp_path / "run_1" / "m.json") == "$WSI_EXPERIMENTS_RUNS_DIR/run_1/m.json"


def test_resolve_run_dir_id_path_direct_child_only(clean_env, tmp_path):
    runs = tmp_path / "runs"
    (runs / "run_1").mkdir(parents=True)
    (runs / "run_1" / "nested").mkdir()
    clean_env.setenv("WSI_EXPERIMENTS_RUNS_DIR", str(runs))

    assert paths.resolve_run_dir("run_1") == (runs / "run_1").resolve()
    with pytest.raises(paths.RunDirError):
        paths.resolve_run_dir("run_2")
    assert paths.resolve_run_dir("run_2", must_exist=False) == (runs / "run_2").resolve()
    assert paths.resolve_run_dir(runs / "run_1") == (runs / "run_1").resolve()
    assert paths.resolve_run_dir(str(runs / "run_1")) == (runs / "run_1").resolve()
    for bad in (runs / "run_1" / "nested", "..", "../run_1", "-bad", "a b", "x" * 129, ""):
        with pytest.raises(paths.RunDirError):
            paths.resolve_run_dir(bad, must_exist=False)


def test_is_absolute_path_string_and_assert_no_absolute_paths():
    for absolute in ("/x", "~/x", "C:\\x", "C:/x", "\\\\host\\s"):
        assert paths.is_absolute_path_string(absolute), absolute
    for relative in ("experiments/runs/x", "$WSI_JOBS_DIR/x", "sha256:ab", "", "run_1"):
        assert not paths.is_absolute_path_string(relative), relative

    paths.assert_no_absolute_paths({"a": ["ok", ("fine", {"b": "rel/x"})], "n": 3, "z": None}, where="m")
    with pytest.raises(paths.PathLeakError) as excinfo:
        paths.assert_no_absolute_paths({"a": ["ok", {"b": "/etc"}]}, where="m")
    message = str(excinfo.value)
    assert "m" in message
    assert "/a/1/b" in message
    assert "/etc" not in message

    with pytest.raises(paths.PathLeakError) as key_error:
        paths.assert_no_absolute_paths({"/secret/key": 1}, where="m")
    assert "/secret/key" not in str(key_error.value)


def test_resolved_paths_summary(tmp_path):
    summary = paths.resolved_paths_summary(a=tmp_path, b=tmp_path / "x" / "..")
    assert summary == {"a": str(tmp_path.resolve()), "b": str(tmp_path.resolve())}


def test_worker_gpu_lock_path_rule(clean_env, tmp_path):
    default_jobs = REPO / "data" / "jobs"
    # unset: DB in the repository default jobs dir is accepted, anywhere else refused
    assert paths.worker_gpu_lock_path(default_jobs / "jobs.sqlite3") == default_jobs / "gpu.lock"
    with pytest.raises(paths.PathConfigError) as excinfo:
        paths.worker_gpu_lock_path(tmp_path / "jobs.sqlite3")
    assert str(tmp_path) not in str(excinfo.value)
    # absolute: lock next to the DB, wherever it lives
    clean_env.setenv("WSI_JOBS_DIR", str(tmp_path / "jobs"))
    other = tmp_path / "other"
    assert paths.worker_gpu_lock_path(other / "jobs.sqlite3") == other.resolve() / "gpu.lock"
    # relative: refused regardless of the DB location
    clean_env.setenv("WSI_JOBS_DIR", "rel/jobs")
    with pytest.raises(paths.PathConfigError):
        paths.worker_gpu_lock_path(default_jobs / "jobs.sqlite3")


def test_paths_cli_json_and_relative_exit_2(tmp_path):
    ok = _probe(tmp_path)
    assert ok.returncode == 0, ok.stderr
    data = json.loads(ok.stdout)
    for key in (
        "repo_root", "data_root", "raw_data_dir", "processed_dir", "models_dir",
        "encoder_weights_dir", "jobs_dir", "eval_locks_dir", "splits_dir",
        "experiments_runs_dir", "experiments_dir", "experiments_configs_dir",
        "eval_protocol_path", "gpu_lock",
    ):  # fmt: skip
        assert key in data, key
    assert Path(data["gpu_lock"]) == REPO / "data" / "jobs" / "gpu.lock"
    assert Path(data["repo_root"]) == REPO

    bad = _probe(tmp_path, WSI_JOBS_DIR="rel/jobs")
    assert bad.returncode == 2
    assert "Traceback" not in bad.stderr
    assert bad.stdout.strip() == ""
    lines = bad.stderr.strip().splitlines()
    assert len(lines) == 1
    assert "WSI_JOBS_DIR" in lines[0]


def test_paths_module_stdlib_only():
    code = (
        "import sys, wsi_ai.runtime.paths; "
        "assert 'numpy' not in sys.modules and 'torch' not in sys.modules, 'heavy import'"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], env=_probe_env(), capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0, result.stderr
