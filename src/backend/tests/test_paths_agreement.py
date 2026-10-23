"""Path agreement between builders, helpers and CLIs (14-01 D-17; D-13 joins in Task 3).

Every test Settings builder must resolve every data directory under tmp;
nothing may point at the repo ``data/`` or ``knowledge/`` trees except the
reviewed read-only ``REAL_WEIGHTS`` exception (passed explicitly, only by
``requires_weights`` or live tests, and never written).
"""

from __future__ import annotations

from pathlib import Path

from tests.settings_factory import make_test_data_dirs, settings_kwargs
from wsi_ai.runtime.paths import repo_root

REPO_ROOT = repo_root()
REAL_WEIGHTS = REPO_ROOT / "data" / "models" / "encoders"


def _assert_outside_repo_trees(path: Path) -> None:
    resolved = Path(path).resolve()
    assert not resolved.is_relative_to((REPO_ROOT / "data").resolve()), f"{resolved} lies under repo data/"
    assert not resolved.is_relative_to((REPO_ROOT / "knowledge").resolve()), (
        f"{resolved} lies under repo knowledge/"
    )


def test_settings_builders_isolate_all_data_dirs(tmp_path):
    """No builder-resolved directory lies under repo data/ or knowledge/ (R-40)."""
    data_dir = tmp_path / "raw"
    data_dir.mkdir()
    kwargs = settings_kwargs(tmp_path, data_dir)
    for key in ("data_dir", "processed_dir", "models_dir", "encoder_weights_dir", "jobs_dir"):
        resolved = Path(kwargs[key]).resolve()
        assert resolved.is_relative_to(tmp_path.resolve()), f"{key}={resolved} escapes tmp"
        _assert_outside_repo_trees(resolved)
    # Phase 14 (14-02 D-18): the four new path settings resolve under tmp too.
    for key in ("assistant_dir", "audit_db", "indexes_dir", "knowledge_dir"):
        resolved = Path(kwargs[key]).resolve()
        assert resolved.is_relative_to(tmp_path.resolve()), f"{key}={resolved} escapes tmp"
        _assert_outside_repo_trees(resolved)
    # The factory default never uses the reviewed read-only exception.
    assert Path(kwargs["encoder_weights_dir"]).resolve() != REAL_WEIGHTS.resolve()
    # The extra tmp data dirs (assistant, audit, indexes, fixture knowledge copy).
    extra = make_test_data_dirs(tmp_path)
    assert set(extra) == {"assistant", "audit", "indexes", "knowledge"}
    for name, path in extra.items():
        assert path.resolve().is_relative_to(tmp_path.resolve()), f"{name}={path} escapes tmp"
        _assert_outside_repo_trees(path)
    # The fixture knowledge copy materialised (or an empty dir when unresolvable).
    assert extra["knowledge"].is_dir()


def test_backend_settings_and_paths_helper_agree_on_gpu_lock(tmp_path):
    """The backend and every CLI lock the same gpu.lock from any CWD (D-13, R-25).

    Runs as a subprocess with CWD src/backend and Settings(_env_file=None):
    once with no WSI_JOBS_DIR (the CWD-relative default) and once with an
    absolute WSI_JOBS_DIR.  The settings-resolved jobs-dir lock must equal
    the worker D-49 rule (worker_gpu_lock_path) and the canonical helper
    (gpu_lock_path).
    """
    import json
    import os
    import subprocess
    import sys
    import textwrap

    backend_dir = REPO_ROOT / "src" / "backend"
    script = textwrap.dedent(
        """
        import json, sys
        from pathlib import Path
        from app.core.config import Settings
        from wsi_ai.runtime.paths import gpu_lock_path, worker_gpu_lock_path
        kwargs = dict(
            _env_file=None, data_dir=r"@@DATA@@", processed_dir=r"@@PROC@@",
            models_dir=r"@@MODELS@@", encoder_weights_dir=r"@@ENC@@",
            ai_worker_enabled=False,
        )
        if sys.argv[1]:
            kwargs["jobs_dir"] = Path(sys.argv[1])
        settings = Settings(**kwargs)
        db = settings.resolved_jobs_dir / "jobs.sqlite3"
        print(json.dumps({
            "settings_lock": str(settings.resolved_jobs_dir / "gpu.lock"),
            "worker_lock": str(worker_gpu_lock_path(db)),
            "helper_lock": str(gpu_lock_path()),
        }))
        """
    )
    args = {
        "DATA": str(tmp_path / "raw"),
        "PROC": str(tmp_path / "processed"),
        "MODELS": str(tmp_path / "models"),
        "ENC": str(tmp_path / "encoders"),
    }
    probe = str(script)
    for key, value in args.items():
        probe = probe.replace(f"@@{key}@@", value)

    def run(jobs_arg: str, env_extra: dict[str, str]) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
        env.update(env_extra)
        proc = subprocess.run(
            [sys.executable, "-c", probe, jobs_arg], capture_output=True, text=True,
            cwd=str(backend_dir), timeout=120, env=env,
        )
        assert proc.returncode == 0, proc.stderr[-2000:]
        return json.loads(proc.stdout)

    # No WSI_JOBS_DIR: the CWD-relative default resolves against src/backend.
    first = run("", {})
    assert first["settings_lock"] == first["worker_lock"] == first["helper_lock"]
    assert Path(first["settings_lock"]).is_absolute()
    # Absolute WSI_JOBS_DIR: every view follows the override.
    jobs = tmp_path / "jobs"
    second = run(str(jobs), {"WSI_JOBS_DIR": str(jobs)})
    assert second["settings_lock"] == second["worker_lock"] == second["helper_lock"]
    assert Path(second["settings_lock"]).resolve() == jobs.resolve() / "gpu.lock"


def test_assistant_defaults_and_refusal_from_two_cwds(tmp_path):
    """R-42: path defaults come from the helpers (never the CWD); relative values refuse (D-18).

    Runs the same probe with CWD ``src/backend`` and the repo root: the four
    resolved defaults must be identical, and a relative WSI_ASSISTANT_DIR
    must fail from both directories.
    """
    import json
    import os
    import subprocess
    import sys
    import textwrap

    backend_dir = REPO_ROOT / "src" / "backend"
    probe = textwrap.dedent(
        """
        import json
        from app.core.config import Settings
        settings = Settings(_env_file=None, ai_worker_enabled=False)
        print(json.dumps({
            "assistant": str(settings.resolved_assistant_dir),
            "audit": str(settings.resolved_audit_db),
            "knowledge": str(settings.resolved_knowledge_dir),
            "indexes": str(settings.resolved_indexes_dir),
        }))
        """
    )

    def run(cwd: Path, env_extra: dict[str, str]) -> subprocess.CompletedProcess:
        env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
        env.update(env_extra)
        return subprocess.run(
            [sys.executable, "-c", probe], capture_output=True, text=True,
            cwd=str(cwd), timeout=120, env=env,
        )

    first = run(backend_dir, {})
    assert first.returncode == 0, first.stderr[-2000:]
    second = run(REPO_ROOT, {})
    assert second.returncode == 0, second.stderr[-2000:]
    assert json.loads(first.stdout) == json.loads(second.stdout)
    resolved = json.loads(first.stdout)
    for _key, value in resolved.items():
        assert Path(value).is_absolute(), value

    refused_backend = run(backend_dir, {"WSI_ASSISTANT_DIR": "relative/assistant"})
    assert refused_backend.returncode != 0, refused_backend.stdout[-1000:]
    refused_root = run(REPO_ROOT, {"WSI_ASSISTANT_DIR": "relative/assistant"})
    assert refused_root.returncode != 0, refused_root.stdout[-1000:]
