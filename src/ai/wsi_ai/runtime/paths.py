"""Repo-rooted, absolute-only path policy shared by every ``wsi_ai`` consumer (D-01).

One rule covers every ``WSI_*`` directory value read by ``wsi_ai``: the value is
``expanduser()``-ed and must then be absolute. A relative value raises
:class:`PathConfigError`; an unset or empty value falls back to the repository
default. Consequently no ``wsi_ai`` path is ever relative to the current working
directory, and two processes started from different directories can never
resolve one variable to two different ``gpu.lock`` files (R-42, XR-08).

Command-line *arguments* (as opposed to environment values) may be relative;
they resolve against :func:`repo_root`.

The module imports the standard library only, so the FastAPI process, the CLIs
and the workers can all import it without pulling in numpy or torch.

Ownership: this file is created by plan 05-04 and by no other plan. Later
phases extend it in place (for example Phase 11 appends knowledge directories)
under the same absolute-only policy and without changing any helper below.

No helper creates a directory. Error messages name the variable or a JSON
pointer, never the offending value.

``python -m wsi_ai.runtime.paths --json`` prints the resolved paths for every
helper plus ``gpu_lock`` and exits 2 (message only, no traceback) when a
``WSI_*`` value is relative.

Phase 11 knowledge directories (11 D-05): :func:`knowledge_dir`,
:func:`knowledge_data_dir` and :func:`rag_indexes_dir` take an optional
``environ`` mapping (``None`` means ``os.environ``). The mapping governs only
``WSI_KNOWLEDGE_DIR``, ``WSI_KNOWLEDGE_DATA_DIR`` and ``WSI_INDEXES_DIR``; the
defaults still go through :func:`repo_root`, which keeps reading
``os.environ`` (``WSI_REPO_ROOT``).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

GPU_LOCK_FILENAME = "gpu.lock"
RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")

_REPO_ROOT_ENV = "WSI_REPO_ROOT"
_JOBS_DIR_ENV = "WSI_JOBS_DIR"
_RUNS_DIR_ENV = "WSI_EXPERIMENTS_RUNS_DIR"

# Directory variables eligible for the "$WSI_<VAR>/<rel>" form of relative_to_repo().
_DIR_ENV_VARS = (
    "WSI_DATA_DIR",
    "WSI_ENCODER_WEIGHTS_DIR",
    "WSI_EVAL_LOCKS_DIR",
    "WSI_EXPERIMENTS_RUNS_DIR",
    "WSI_INDEXES_DIR",
    "WSI_JOBS_DIR",
    "WSI_KNOWLEDGE_DATA_DIR",
    "WSI_KNOWLEDGE_DIR",
    "WSI_MODELS_DIR",
    "WSI_PROCESSED_DIR",
    "WSI_SPLITS_DIR",
)

_DRIVE_ROOT = re.compile(r"^[A-Za-z]:[\\/]")


class PathConfigError(ValueError):
    """A ``WSI_*`` path value (or explicit path argument) violates the path policy."""


class RunDirError(PathConfigError):
    """A run directory lies outside ``experiments_runs_dir()`` or has the wrong shape."""


class PathLeakError(ValueError):
    """A structure that must be path-free contains an absolute path."""


# ----------------------------------------------------------------- env policy
def _env_dir(var: str, default: Callable[[], Path], environ: Mapping[str, str] | None = None) -> Path:
    """The single resolver: unset/empty -> default, else expanduser() and absolute.

    *environ* (default ``os.environ``) is the mapping *var* is read from.
    """
    value = (os.environ if environ is None else environ).get(var)
    if value is None or value == "":
        return default()
    try:
        path = Path(value).expanduser()
    except RuntimeError:
        raise PathConfigError(
            f"{var} could not be expanded; set it to an absolute path or unset it."
        ) from None
    if not path.is_absolute():
        raise PathConfigError(
            f"{var} must be an absolute path; unset it to use the repository default."
        )
    return path


def _env_is_set(var: str) -> bool:
    return bool(os.environ.get(var))


# ---------------------------------------------------------------- directories
def repo_root() -> Path:
    """Repository root: ``$WSI_REPO_ROOT`` or derived from this file's location."""
    root = _env_dir(_REPO_ROOT_ENV, lambda: Path(__file__).resolve().parents[4])
    if not (root / "src" / "ai" / "wsi_ai").is_dir() or not (root / "experiments").is_dir():
        raise PathConfigError(
            "The repository root must contain src/ai/wsi_ai and experiments; "
            f"check {_REPO_ROOT_ENV} or run from a source checkout."
        )
    return root


def data_root() -> Path:
    """``<repo>/data``. Not overridable: backend ``WSI_DATA_DIR`` means the raw-slide dir."""
    return repo_root() / "data"


def raw_data_dir() -> Path:
    """Raw slides: ``$WSI_DATA_DIR`` or ``<repo>/data/raw``."""
    return _env_dir("WSI_DATA_DIR", lambda: data_root() / "raw")


def processed_dir() -> Path:
    """Generated artifacts: ``$WSI_PROCESSED_DIR`` or ``<repo>/data/processed``."""
    return _env_dir("WSI_PROCESSED_DIR", lambda: data_root() / "processed")


def models_dir() -> Path:
    """Trusted checkpoint registry: ``$WSI_MODELS_DIR`` or ``<repo>/data/models/checkpoints``."""
    return _env_dir("WSI_MODELS_DIR", lambda: data_root() / "models" / "checkpoints")


def encoder_weights_dir() -> Path:
    """Installed encoder weights: ``$WSI_ENCODER_WEIGHTS_DIR`` or ``<repo>/data/models/encoders``."""
    return _env_dir("WSI_ENCODER_WEIGHTS_DIR", lambda: data_root() / "models" / "encoders")


def _jobs_dir() -> Path:
    return _env_dir(_JOBS_DIR_ENV, lambda: data_root() / "jobs")


def jobs_dir() -> Path:
    """Job store and lock directory: ``$WSI_JOBS_DIR`` or ``<repo>/data/jobs``."""
    return _jobs_dir()


def gpu_lock_path(jobs_dir: Path | None = None) -> Path:
    """``<jobs dir>/gpu.lock``. An explicit argument must be absolute."""
    if jobs_dir is None:
        base = _jobs_dir()
    else:
        base = Path(jobs_dir)
        if not base.is_absolute():
            raise PathConfigError("gpu_lock_path: the jobs directory must be an absolute path.")
    return base / GPU_LOCK_FILENAME


def eval_locks_dir() -> Path:
    """Test-set lock root: ``$WSI_EVAL_LOCKS_DIR`` or ``<repo>/data/eval_locks``."""
    return _env_dir("WSI_EVAL_LOCKS_DIR", lambda: data_root() / "eval_locks")


def splits_dir() -> Path:
    """Split artifacts (``<splits_dir>/<task_id>/``): ``$WSI_SPLITS_DIR`` or ``<repo>/data/splits``."""
    return _env_dir("WSI_SPLITS_DIR", lambda: data_root() / "splits")


def experiments_runs_dir() -> Path:
    """Run outputs: ``$WSI_EXPERIMENTS_RUNS_DIR`` or ``<repo>/experiments/runs``."""
    return _env_dir(_RUNS_DIR_ENV, lambda: repo_root() / "experiments" / "runs")


def experiments_dir() -> Path:
    return repo_root() / "experiments"


def experiments_configs_dir() -> Path:
    return experiments_dir() / "configs"


def eval_protocol_path() -> Path:
    return experiments_configs_dir() / "eval_protocol.yaml"


def knowledge_dir(environ: Mapping[str, str] | None = None) -> Path:
    """Curated knowledge registry: ``$WSI_KNOWLEDGE_DIR`` or ``<repo>/knowledge`` (11 D-05)."""
    return _env_dir("WSI_KNOWLEDGE_DIR", lambda: repo_root() / "knowledge", environ)


def knowledge_data_dir(environ: Mapping[str, str] | None = None) -> Path:
    """Knowledge store: ``$WSI_KNOWLEDGE_DATA_DIR`` or ``<repo>/data/knowledge`` (11 D-05)."""
    return _env_dir("WSI_KNOWLEDGE_DATA_DIR", lambda: data_root() / "knowledge", environ)


def rag_indexes_dir(environ: Mapping[str, str] | None = None) -> Path:
    """Published RAG indexes: ``$WSI_INDEXES_DIR`` or ``<repo>/data/indexes/rag`` (11 D-05)."""
    return _env_dir("WSI_INDEXES_DIR", lambda: data_root() / "indexes" / "rag", environ)


# ----------------------------------------------------------------- run dirs
def assert_run_dir_allowed(path: Path) -> Path:
    """Return the resolved *path* if it lies strictly inside ``experiments_runs_dir()``.

    Symlinks are followed before the check, so a link inside the runs directory
    that points outside is refused. Relative paths resolve against
    :func:`repo_root`, never the current directory. Nested outputs (for example a
    refit directory below a run) use this function; direct run directories use
    :func:`resolve_run_dir`.
    """
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = repo_root() / candidate
    resolved = candidate.resolve()
    runs = experiments_runs_dir().resolve()
    if resolved == runs or not resolved.is_relative_to(runs):
        raise RunDirError("The run directory must lie inside the experiments runs directory.")
    return resolved


def resolve_run_dir(ref: str | Path, *, must_exist: bool = True) -> Path:
    """Resolve a run id or a run-directory path to a DIRECT child of the runs dir.

    A ``str`` without a path separator is a run id (``RUN_ID_PATTERN``) and maps
    to ``experiments_runs_dir()/<id>``. Anything else is a path; a relative one
    resolves against :func:`repo_root`. Symlinks are followed, and the result's
    parent must be the resolved runs directory, otherwise :class:`RunDirError`.
    Nested outputs use :func:`assert_run_dir_allowed` instead.
    """
    runs = experiments_runs_dir()
    if isinstance(ref, str) and "/" not in ref and "\\" not in ref:
        if RUN_ID_PATTERN.fullmatch(ref) is None:
            raise RunDirError("The run id is not valid.")
        candidate = runs / ref
    else:
        candidate = Path(ref)
        if not candidate.is_absolute():
            candidate = repo_root() / candidate
    resolved = candidate.resolve()
    if resolved.parent != runs.resolve():
        raise RunDirError("The run directory must be a direct child of the experiments runs directory.")
    if must_exist and not resolved.is_dir():
        raise RunDirError("The run directory does not exist.")
    return resolved


# -------------------------------------------------------- repo-relative output
def relative_to_repo(path: Path) -> str:
    """A path-leak-free label for *path* (D-02).

    A path inside the repository gives its posix relative path. Otherwise a path
    inside an absolute ``WSI_*`` directory gives ``"$WSI_<VAR>/<posix rel>"``
    (the most specific root wins, ties broken by variable name). Any other path
    gives its basename.
    """
    root = repo_root().resolve()
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = root / candidate
    resolved = candidate.resolve()
    if resolved.is_relative_to(root):
        return resolved.relative_to(root).as_posix()
    matches: list[tuple[int, str, Path]] = []
    for var in _DIR_ENV_VARS:
        if not _env_is_set(var):
            continue
        base = _env_dir(var, lambda: root).resolve()
        if resolved == base or resolved.is_relative_to(base):
            matches.append((-len(base.parts), var, base))
    if matches:
        _, var, base = min(matches, key=lambda m: (m[0], m[1]))
        rel = resolved.relative_to(base).as_posix()
        return f"${var}" if rel == "." else f"${var}/{rel}"
    return resolved.name


def is_absolute_path_string(s: str) -> bool:
    """True for POSIX ``/x``, home ``~/x``, drive ``C:\\x`` / ``C:/x`` and UNC ``\\\\host``."""
    return (
        s.startswith("/")
        or s.startswith("~/")
        or s.startswith("~\\")
        or s.startswith("\\\\")
        or _DRIVE_ROOT.match(s) is not None
    )


def _pointer_token(token: object) -> str:
    return str(token).replace("~", "~0").replace("/", "~1")


def assert_no_absolute_paths(obj: object, *, where: str) -> None:
    """Raise :class:`PathLeakError` at the first absolute-path string in *obj*.

    Walks dict keys and values, lists and tuples. The message carries a JSON
    pointer to the offender, never its value.
    """

    def walk(node: object, pointer: str) -> None:
        if isinstance(node, str):
            if is_absolute_path_string(node):
                raise PathLeakError(f"{where}: absolute path at {pointer or '(root)'}")
        elif isinstance(node, dict):
            for key, value in node.items():
                if isinstance(key, str) and is_absolute_path_string(key):
                    raise PathLeakError(f"{where}: absolute path in a key under {pointer or '(root)'}")
                walk(value, f"{pointer}/{_pointer_token(key)}")
        elif isinstance(node, (list, tuple)):
            for index, value in enumerate(node):
                walk(value, f"{pointer}/{index}")

    walk(obj, "")


def resolved_paths_summary(**paths: Path) -> dict[str, str]:
    """``{name: absolute string}`` for CLI stdout summaries only (never written to artifacts)."""
    return {name: str(Path(p).resolve()) for name, p in paths.items()}


# ------------------------------------------------------------- worker lock rule
def worker_gpu_lock_path(db_path: str | Path) -> Path:
    """The D-49 rule as a pure function: the ``gpu.lock`` a worker for *db_path* may use.

    ``jobs_dir()`` is evaluated first, so a relative ``WSI_JOBS_DIR`` raises. When
    ``WSI_JOBS_DIR`` is unset the database directory must be the repository
    default, otherwise a second ``gpu.lock`` would silently exist. With an
    absolute ``WSI_JOBS_DIR`` the lock sits next to the database.
    """
    default_jobs = _jobs_dir()
    db_dir = Path(db_path).resolve().parent
    if not _env_is_set(_JOBS_DIR_ENV) and db_dir != default_jobs.resolve():
        raise PathConfigError(
            "The jobs directory differs from the repository default; "
            "start the backend from src/backend or export an absolute WSI_JOBS_DIR."
        )
    return gpu_lock_path(db_dir)


# ------------------------------------------------------------------------ CLI
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m wsi_ai.runtime.paths",
        description="Print the resolved wsi_ai paths (the D-03 CLI probe).",
    )
    parser.add_argument("--json", action="store_true", help="print the summary as JSON (default)")
    parser.parse_args(argv)
    try:
        summary = resolved_paths_summary(
            repo_root=repo_root(),
            data_root=data_root(),
            raw_data_dir=raw_data_dir(),
            processed_dir=processed_dir(),
            models_dir=models_dir(),
            encoder_weights_dir=encoder_weights_dir(),
            jobs_dir=jobs_dir(),
            eval_locks_dir=eval_locks_dir(),
            splits_dir=splits_dir(),
            experiments_runs_dir=experiments_runs_dir(),
            experiments_dir=experiments_dir(),
            experiments_configs_dir=experiments_configs_dir(),
            eval_protocol_path=eval_protocol_path(),
            knowledge_dir=knowledge_dir(),
            knowledge_data_dir=knowledge_data_dir(),
            rag_indexes_dir=rag_indexes_dir(),
            gpu_lock=gpu_lock_path(),
        )
    except PathConfigError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
