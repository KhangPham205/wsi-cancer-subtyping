"""Path-policy parity matrix: backend x CLI x worker (D-03, SF-4, XR-08).

Every consumer that can decide where ``gpu.lock`` lives is driven through the same
(value kind) x (working directory) grid and compared, cell by cell, with one literal
``EXPECTED`` table. The final assertion is the one that matters for the user's machine:
per value kind, the set of ``gpu.lock`` paths any accepted cell can acquire has at most
one element, so two processes can never hold "the" GPU lock on two different files.

Nothing here creates or opens a lock file; the matrix only computes paths.
Phase 11 appends a ``KnowledgeSettings`` row and Phase 12 a ``RetrievalSettings`` row to
``PATH_CONSUMERS``; never fork this file.
"""

from __future__ import annotations

import itertools
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from wsi_ai.knowledge.settings import KnowledgeSettings
from wsi_ai.runtime import paths
from wsi_ai.runtime.paths import PathConfigError

from app.core.config import Settings

REPO = Path(__file__).resolve().parents[3]
AI_ROOT = REPO / "src" / "ai"
BACKEND_ROOT = REPO / "src" / "backend"

# Phase 11 appended the KnowledgeSettings row; Phase 12 appends a RetrievalSettings row here.
PATH_CONSUMERS = (
    "backend_settings",
    "cli_probe",
    "worker_lock_rule",
    "knowledge_settings",
    "retrieval_settings",
)
VALUE_KINDS = ("unset", "absolute", "relative")
CWDS = ("backend_launch_cwd", "tmp_outside_repo")

# Symbolic lock locations, resolved per test against the tmp base directory.
REPO_LOCK = "<repo>/data/jobs/gpu.lock"
TMP_LOCK = "<tmp>/gpu.lock"
ACCEPT_REPO = ("accepted", REPO_LOCK)
ACCEPT_TMP = ("accepted", TMP_LOCK)
REFUSED = ("refused", "path_config")

# D-03 policy, literally. unset: the repository default, and the backend only when it
# was launched from src/backend (otherwise its CWD-relative jobs dir lies outside the
# repo: D-49). absolute: the tmp dir for every consumer and CWD. relative: every wsi_ai
# consumer refuses; the backend still resolves it CWD-relative, but the job it would
# launch is refused (D-49).
EXPECTED: dict[tuple[str, str, str], tuple[str, str]] = {
    ("backend_settings", "unset", "backend_launch_cwd"): ACCEPT_REPO,
    ("backend_settings", "unset", "tmp_outside_repo"): REFUSED,
    ("backend_settings", "absolute", "backend_launch_cwd"): ACCEPT_TMP,
    ("backend_settings", "absolute", "tmp_outside_repo"): ACCEPT_TMP,
    ("backend_settings", "relative", "backend_launch_cwd"): REFUSED,
    ("backend_settings", "relative", "tmp_outside_repo"): REFUSED,
    ("cli_probe", "unset", "backend_launch_cwd"): ACCEPT_REPO,
    ("cli_probe", "unset", "tmp_outside_repo"): ACCEPT_REPO,
    ("cli_probe", "absolute", "backend_launch_cwd"): ACCEPT_TMP,
    ("cli_probe", "absolute", "tmp_outside_repo"): ACCEPT_TMP,
    ("cli_probe", "relative", "backend_launch_cwd"): REFUSED,
    ("cli_probe", "relative", "tmp_outside_repo"): REFUSED,
    ("worker_lock_rule", "unset", "backend_launch_cwd"): ACCEPT_REPO,
    ("worker_lock_rule", "unset", "tmp_outside_repo"): ACCEPT_REPO,
    ("worker_lock_rule", "absolute", "backend_launch_cwd"): ACCEPT_TMP,
    ("worker_lock_rule", "absolute", "tmp_outside_repo"): ACCEPT_TMP,
    ("worker_lock_rule", "relative", "backend_launch_cwd"): REFUSED,
    ("worker_lock_rule", "relative", "tmp_outside_repo"): REFUSED,
    # 11-03 (R-42): the three knowledge variables follow the same policy as cli_probe.
    ("knowledge_settings", "unset", "backend_launch_cwd"): ACCEPT_REPO,
    ("knowledge_settings", "unset", "tmp_outside_repo"): ACCEPT_REPO,
    ("knowledge_settings", "absolute", "backend_launch_cwd"): ACCEPT_TMP,
    ("knowledge_settings", "absolute", "tmp_outside_repo"): ACCEPT_TMP,
    ("knowledge_settings", "relative", "backend_launch_cwd"): REFUSED,
    ("knowledge_settings", "relative", "tmp_outside_repo"): REFUSED,
    # 12-01 (R-42): the two retrieval variables follow the same policy.
    ("retrieval_settings", "unset", "backend_launch_cwd"): ACCEPT_REPO,
    ("retrieval_settings", "unset", "tmp_outside_repo"): ACCEPT_REPO,
    ("retrieval_settings", "absolute", "backend_launch_cwd"): ACCEPT_TMP,
    ("retrieval_settings", "absolute", "tmp_outside_repo"): ACCEPT_TMP,
    ("retrieval_settings", "relative", "backend_launch_cwd"): REFUSED,
    ("retrieval_settings", "relative", "tmp_outside_repo"): REFUSED,
}

# SF-4: per value kind, the only gpu.lock any accepted cell may acquire.
EXPECTED_LOCK_SETS = {
    "unset": {REPO_LOCK},
    "absolute": {TMP_LOCK},
    "relative": set(),
}

CELLS = list(itertools.product(PATH_CONSUMERS, VALUE_KINDS, CWDS))

Outcome = tuple[str, "Path | str"]


# ------------------------------------------------------------------ cell helpers
def _apply_value(monkeypatch: pytest.MonkeyPatch, value: str, base: Path) -> None:
    if value == "unset":
        monkeypatch.delenv("WSI_JOBS_DIR", raising=False)
    elif value == "absolute":
        monkeypatch.setenv("WSI_JOBS_DIR", str(base))
    elif value == "relative":
        monkeypatch.setenv("WSI_JOBS_DIR", "rel/jobs")
    else:  # pragma: no cover - table typo guard
        raise AssertionError(value)


def _apply_cwd(monkeypatch: pytest.MonkeyPatch, cwd_kind: str, base: Path) -> Path:
    if cwd_kind == "backend_launch_cwd":
        cwd = BACKEND_ROOT
    elif cwd_kind == "tmp_outside_repo":
        cwd = base / "elsewhere"
        cwd.mkdir(exist_ok=True)
        assert not cwd.resolve().is_relative_to(REPO), "tmp CWD must lie outside the repo"
    else:  # pragma: no cover - table typo guard
        raise AssertionError(cwd_kind)
    monkeypatch.chdir(cwd)
    return cwd


def _worker_outcome(db: Path) -> Outcome:
    try:
        return ("accepted", paths.worker_gpu_lock_path(db))
    except PathConfigError:
        return ("refused", "path_config")


def _cell_backend_settings(value: str, cwd: Path, base: Path) -> Outcome:
    """The DB path the backend would hand to the worker, run through the D-49 rule."""
    db = Settings(_env_file=None).resolved_jobs_dir / "jobs.sqlite3"
    return _worker_outcome(db)


def _cell_cli_probe(value: str, cwd: Path, base: Path) -> Outcome:
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + existing if existing else "")
    if "WSI_JOBS_DIR" in os.environ:
        env["WSI_JOBS_DIR"] = os.environ["WSI_JOBS_DIR"]
    proc = subprocess.run(
        [sys.executable, "-m", "wsi_ai.runtime.paths", "--json"],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if proc.returncode == 2:
        assert "Traceback" not in proc.stderr, proc.stderr
        return ("refused", "path_config")
    assert proc.returncode == 0, proc.stderr
    return ("accepted", Path(json.loads(proc.stdout)["gpu_lock"]))


def _cell_worker_lock_rule(value: str, cwd: Path, base: Path) -> Outcome:
    """The worker rule applied to the jobs dir a launcher would pass for this value kind."""
    jobs = {
        "unset": REPO / "data" / "jobs",
        "absolute": base,
        "relative": Path.cwd() / "rel" / "jobs",
    }[value]
    return _worker_outcome(jobs / "jobs.sqlite3")


KNOWLEDGE_VARS = {
    "WSI_KNOWLEDGE_DIR": "knowledge",
    "WSI_KNOWLEDGE_DATA_DIR": "knowledge_data",
    "WSI_INDEXES_DIR": "indexes_rag",
}


def _cell_knowledge_settings(value: str, cwd: Path, base: Path) -> Outcome:
    """KnowledgeSettings with the three knowledge variables set to the same value kind.

    ``_apply_value`` has already set ``WSI_JOBS_DIR``; an accepted cell reports the
    ``gpu.lock`` its builds would take. Settings-vs-helper equality is tested in
    ``src/ai/tests/test_knowledge_settings_paths.py``.
    """
    with pytest.MonkeyPatch.context() as mp:
        for var, name in KNOWLEDGE_VARS.items():
            if value == "unset":
                mp.delenv(var, raising=False)
            elif value == "absolute":
                mp.setenv(var, str(base / name))
            else:
                mp.setenv(var, f"rel/{name}")
        try:
            KnowledgeSettings.from_env()
        except PathConfigError:
            return REFUSED
        return ("accepted", paths.gpu_lock_path())


RETRIEVAL_VARS = {
    "WSI_INDEXES_DIR": "indexes_rag",
    "WSI_KNOWLEDGE_DIR": "knowledge",
}


def _cell_retrieval_settings(value: str, cwd: Path, base: Path) -> Outcome:
    """RetrievalSettings with the two retrieval variables set to the same value kind.

    ``_apply_value`` has already set ``WSI_JOBS_DIR``; an accepted cell reports the
    ``gpu.lock`` its builds would take. The import stays inside this function so
    the backend's API import guard never sees ``wsi_ai.retrieval`` at collection.
    Settings-vs-helper equality is tested in
    ``src/ai/tests/test_retrieval_config.py``.
    """
    from wsi_ai.retrieval.config import RetrievalSettings

    env = {
        key: val
        for key, val in os.environ.items()
        if not (key.startswith("WSI_RAG_") or key in RETRIEVAL_VARS)
    }
    for var, name in RETRIEVAL_VARS.items():
        if value == "absolute":
            env[var] = str(base / name)
        elif value == "relative":
            env[var] = f"rel/{name}"
    try:
        RetrievalSettings.from_env(env)
    except PathConfigError:
        return REFUSED
    return ("accepted", paths.gpu_lock_path())


CELL_FUNCTIONS = {
    "backend_settings": _cell_backend_settings,
    "cli_probe": _cell_cli_probe,
    "worker_lock_rule": _cell_worker_lock_rule,
    "knowledge_settings": _cell_knowledge_settings,
    "retrieval_settings": _cell_retrieval_settings,
}


def _run_cell(
    consumer: str, value: str, cwd_kind: str, base: Path, monkeypatch: pytest.MonkeyPatch
) -> Outcome:
    _apply_value(monkeypatch, value, base)
    cwd = _apply_cwd(monkeypatch, cwd_kind, base)
    return CELL_FUNCTIONS[consumer](value, cwd, base)


def _resolve_expected(token: str, base: Path) -> Path:
    return {
        REPO_LOCK: REPO / "data" / "jobs" / "gpu.lock",
        TMP_LOCK: base / "gpu.lock",
    }[token].resolve()


def _expected(consumer: str, value: str, cwd_kind: str, base: Path) -> Outcome:
    status, token = EXPECTED[(consumer, value, cwd_kind)]
    if status == "refused":
        return (status, token)
    return (status, _resolve_expected(token, base))


def _normalise(outcome: Outcome) -> Outcome:
    status, detail = outcome
    return (status, Path(detail).resolve()) if status == "accepted" else outcome


# ------------------------------------------------------------------------ tests
def test_expected_table_is_total():
    assert set(EXPECTED) == set(CELLS)
    assert len(CELLS) >= 18


@pytest.mark.parametrize(
    ("consumer", "value", "cwd_kind"), CELLS, ids=["-".join(cell) for cell in CELLS]
)
def test_paths_parity(consumer, value, cwd_kind, tmp_path, monkeypatch):
    outcome = _run_cell(consumer, value, cwd_kind, tmp_path, monkeypatch)
    assert _normalise(outcome) == _expected(consumer, value, cwd_kind, tmp_path)


def test_single_gpu_lock_per_value_kind(tmp_path, monkeypatch):
    """SF-4: at most one gpu.lock per value kind, equal to the expected path when non-empty."""
    accepted: dict[str, set[Path]] = {value: set() for value in VALUE_KINDS}
    for consumer, value, cwd_kind in CELLS:
        status, detail = _normalise(_run_cell(consumer, value, cwd_kind, tmp_path, monkeypatch))
        if status == "accepted":
            accepted[value].add(detail)
    for value, locks in accepted.items():
        assert len(locks) <= 1, f"{value}: more than one gpu.lock reachable: {sorted(locks)}"
        expected = {_resolve_expected(token, tmp_path) for token in EXPECTED_LOCK_SETS[value]}
        assert locks == expected, value


def test_backend_dirs_match_helpers_from_launch_cwd(monkeypatch):
    for var in (
        "WSI_DATA_DIR",
        "WSI_PROCESSED_DIR",
        "WSI_MODELS_DIR",
        "WSI_ENCODER_WEIGHTS_DIR",
        "WSI_JOBS_DIR",
        "WSI_REPO_ROOT",
    ):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.chdir(BACKEND_ROOT)
    settings = Settings(_env_file=None)
    assert settings.resolved_processed_dir == paths.processed_dir().resolve()
    assert settings.resolved_models_dir == paths.models_dir().resolve()
    assert settings.resolved_encoder_weights_dir == paths.encoder_weights_dir().resolve()
    assert settings.resolved_jobs_dir == paths.jobs_dir().resolve()
    assert settings.resolved_data_dir == paths.raw_data_dir().resolve()


@pytest.mark.parametrize("cwd_kind", CWDS)
def test_backend_relative_jobs_dir_is_cwd_relative(cwd_kind, tmp_path, monkeypatch):
    """Why D-49 exists: the backend alone resolves a relative value against its CWD."""
    monkeypatch.setenv("WSI_JOBS_DIR", "rel/jobs")
    cwd = _apply_cwd(monkeypatch, cwd_kind, tmp_path)
    assert Settings(_env_file=None).resolved_jobs_dir == (cwd / "rel" / "jobs").resolve()


def test_isolation_fixture_active(tmp_path):
    assert os.environ["WSI_OLLAMA_HOST"] == "http://127.0.0.1:9"
    for var in ("WSI_JOBS_DIR", "WSI_EVAL_LOCKS_DIR", "WSI_SPLITS_DIR"):
        assert Path(os.environ[var]).is_relative_to(tmp_path), var
