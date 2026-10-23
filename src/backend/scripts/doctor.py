"""One read-only health check of the install, the runtime and the release (Phase 18, D-22; DOC-01).

``doctor.py --scope {install,runtime,full} [--json PATH] [--release PATH]`` runs a registry of checks and writes
the report ``doctor/1``::

    {schema_version, generated_at, commit, dirty, scope,
     checks[{id, level: required|recommended|optional, status: ok|warn|fail|skip, observed, expected, hint}],
     summary{ok, warn, fail, skip}, exit_code}

The scopes nest: ``install`` is the clean-venv check ``bootstrap.sh`` runs, ``runtime`` adds everything the demo
needs, ``full`` adds the cohort and the frozen release tree that the reproduction (R02, R10) verifies.

Exit codes: ``0`` no required check failed; ``1`` a required check failed; ``2`` a usage error (a JSON object
``{"error_code": "usage", "detail": ...}`` on stderr).  A check that is not ``required`` reports ``warn`` where a
required one would report ``fail``; a check whose input does not exist yet reports ``skip`` with the owner in its hint.

Rules this module keeps:

* **Read-only.**  Nothing is installed, built, downloaded, pulled, created or deleted.  Ollama is probed with
  ``GET /api/version``, ``/api/tags`` and ``/api/ps`` only (:data:`OLLAMA_READ_ONLY_PATHS`), through one injectable
  httpx client; ``nvidia-smi`` runs with a fixed argv and a timeout and no CUDA context is created; the frontend
  checks look at ``node_modules`` and ``dist`` and never run ``npm`` or ``vite``; the weights check is the existing
  Phase 8 availability logic; the active index is a publication-state check (no hashing).
* **No ``.env`` access.**  The doctor never opens or echoes an ``.env`` file.  It builds the backend ``Settings``
  without a dotenv file and reports whether ``src/backend/.env`` exists, because that file can change the values the
  running app sees.
* **No CWD.**  The repository root comes from this file's location and the data directories from
  :mod:`wsi_ai.runtime.paths`; a relative ``WSI_*`` directory is reported as a failed ``paths.consistent`` instead of
  being resolved against the current directory (R-25).  A relative ``--release`` resolves against the repository root.
* **Repo-relative output.**  The report holds repo-relative paths, ``$WSI_<VAR>/...`` labels or bare names, never an
  absolute path (the report goes through :func:`scrub` and :func:`wsi_ai.runtime.paths.assert_no_absolute_paths`), and
  never a slide file name, a barcode, the contents of a file or the value of an environment variable.
* **Test doubles block the runtime verdict** (R-32): ``env.test_doubles_off`` uses the single Phase 18 definition,
  :func:`wsi_ai.committed_json.active_test_doubles`, and lists switch names only.
* **Torch-free.**  Every module-level import stays torch-free; heavy imports happen in a child process (the
  ``pkg.extras.*`` probes) or lazily inside a check and only from modules that do not pull torch.
"""

from __future__ import annotations

import argparse
import ctypes.util
import importlib.metadata
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, NamedTuple

from wsi_ai.committed_json import git_state
from wsi_ai.runtime import paths as runtime_paths

SCHEMA_VERSION = "doctor/1"
SCOPES = ("install", "runtime", "full")
LEVELS = ("required", "recommended", "optional")
STATUSES = ("ok", "warn", "fail", "skip")

EXIT_OK = 0
EXIT_REQUIRED_FAILED = 1
EXIT_USAGE = 2

#: The repository root: this file is ``<repo>/src/backend/scripts/doctor.py`` (never the CWD).
REPO_ROOT = Path(__file__).resolve().parents[3]
BACKEND_ROOT = REPO_ROOT / "src" / "backend"

# The backend package is normally importable through its editable install; this makes a bare checkout work too
# (appended, so it can never shadow an installed package).
if str(BACKEND_ROOT) not in sys.path:
    sys.path.append(str(BACKEND_ROOT))

#: Default ``--release`` (created by 18-21), relative to the repository root.
DEFAULT_RELEASE_RELATIVE = Path("experiments") / "configs" / "release_v1.yaml"
RELEASE_ABSENT_HINT = "release_v1.yaml absent (created by 18-21)"

#: Constraints file consumed by ``pip install -c`` (D-20), relative to the repository root.
CONSTRAINTS_RELATIVE = Path("requirements") / "constraints-linux-py312.txt"

#: ``pkg.extras.<name>`` -> modules whose import proves the extra is usable.  An extra that
#: ``src/ai/pyproject.toml`` does not declare is a ``skip`` that names its owner.
EXTRA_IMPORTS: Mapping[str, tuple[str, ...]] = {
    "ml": ("torch", "torchvision", "timm", "safetensors"),
    "rag": ("qdrant_client", "networkx"),
    "report": ("weasyprint", "jinja2"),
}
EXTRA_OWNERS: Mapping[str, str] = {
    "ml": "Phase 3 (wsi-ai[ml])",
    "rag": "Phase 12 (12-04)",
    "report": "Phase 15 (15-03, D-45)",
}

#: Seconds an external probe may take.
_EXTRAS_TIMEOUT_S = 180.0
_TOOL_TIMEOUT_S = 10.0

#: Child-process import probe: one JSON object ``{module: "ok" | <exception class name>}``.
_IMPORT_PROBE = (
    "import importlib, json, sys\n"
    "result = {}\n"
    "for name in sys.argv[1:]:\n"
    "    try:\n"
    "        importlib.import_module(name)\n"
    "        result[name] = 'ok'\n"
    "    except Exception as exc:\n"
    "        result[name] = type(exc).__name__\n"
    "print(json.dumps(result))\n"
)

_ABSOLUTE_TOKEN = re.compile(r"(?<![\w.$~/-])/[^\s\"']+")


# --------------------------------------------------------------------------- records
class Outcome(NamedTuple):
    """What a check returns; ``fail`` on a non-required check is reported as ``warn``."""

    status: str
    observed: Any = None
    expected: Any = None
    hint: str | None = None


Runner = Callable[[Sequence[str], float, "Path | None"], "subprocess.CompletedProcess[str] | None"]


def _default_runner(
    argv: Sequence[str], timeout: float, cwd: Path | None = None
) -> subprocess.CompletedProcess[str] | None:
    """Fixed argv, no shell, a timeout; ``None`` when the program is missing, fails to start or times out."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    try:
        return subprocess.run(
            list(argv), capture_output=True, text=True, timeout=timeout, check=False, cwd=cwd, env=env
        )
    except (OSError, subprocess.SubprocessError):
        return None


@dataclass
class Context:
    """Everything a check may use; the seams (``runner``, environment, repository) are injectable for tests."""

    repo: Path = REPO_ROOT
    environ: Mapping[str, str] = field(default_factory=lambda: os.environ)
    release_path: Path = REPO_ROOT / DEFAULT_RELEASE_RELATIVE
    runner: Runner | None = None
    cache: dict[str, Any] = field(default_factory=dict)

    def run(self, argv: Sequence[str], timeout: float, cwd: Path | None = None) -> subprocess.CompletedProcess[str] | None:
        return (self.runner or _default_runner)(argv, timeout, cwd)

    def rel(self, path: Path | str) -> str:
        """A path-leak-free label: repo-relative, ``$WSI_<VAR>/...`` or the bare name."""
        candidate = Path(path)
        try:
            return candidate.resolve().relative_to(self.repo.resolve()).as_posix()
        except ValueError:
            pass
        try:
            return runtime_paths.relative_to_repo(candidate)
        except Exception:
            return candidate.name


@dataclass(frozen=True)
class Check:
    """One registry row: the id, its level, the smallest scope that runs it and the function."""

    id: str
    level: str
    scope: str
    run: Callable[[Context], Outcome]


def _ok(observed: Any = None, expected: Any = None, hint: str | None = None) -> Outcome:
    return Outcome("ok", observed, expected, hint)


def _warn(observed: Any = None, expected: Any = None, hint: str | None = None) -> Outcome:
    return Outcome("warn", observed, expected, hint)


def _fail(observed: Any = None, expected: Any = None, hint: str | None = None) -> Outcome:
    return Outcome("fail", observed, expected, hint)


def _skip(hint: str, observed: Any = None, expected: Any = None) -> Outcome:
    return Outcome("skip", observed, expected, hint)


# --------------------------------------------------------------------------- helpers
def scrub(value: Any) -> Any:
    """Replace every absolute path (a whole string or a token inside a string) by ``[path]``."""
    if isinstance(value, str):
        if runtime_paths.is_absolute_path_string(value):
            return "[path]"
        return _ABSOLUTE_TOKEN.sub("[path]", value)
    if isinstance(value, Mapping):
        return {scrub(str(key)): scrub(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [scrub(item) for item in value]
    return value


def _version_text(value: str) -> tuple[int, ...] | None:
    parts: list[int] = []
    for piece in value.strip().split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts) or None


def _declared_extras(ctx: Context) -> set[str]:
    try:
        data = tomllib.loads((ctx.repo / "src" / "ai" / "pyproject.toml").read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return set()
    extras = data.get("project", {}).get("optional-dependencies", {})
    return set(extras) if isinstance(extras, Mapping) else set()


def _requires_python(ctx: Context) -> tuple[tuple[int, int], tuple[int, int]]:
    """``(lowest, first excluded)`` minor from ``requires-python`` of ``src/ai/pyproject.toml``."""
    default = ((3, 11), (3, 15))
    try:
        data = tomllib.loads((ctx.repo / "src" / "ai" / "pyproject.toml").read_text(encoding="utf-8"))
        spec = str(data["project"]["requires-python"])
    except (OSError, KeyError, tomllib.TOMLDecodeError):
        return default
    low = re.search(r">=\s*(\d+)\.(\d+)", spec)
    high = re.search(r"<\s*(\d+)\.(\d+)", spec)
    if low is None or high is None:
        return default
    return (int(low.group(1)), int(low.group(2))), (int(high.group(1)), int(high.group(2)))


# --------------------------------------------------------------------------- install scope
def check_python_version(ctx: Context) -> Outcome:
    current = sys.version_info[:2]
    low, high = _requires_python(ctx)
    observed = f"{current[0]}.{current[1]}.{sys.version_info[2]}"
    expected = f">={low[0]}.{low[1]},<{high[0]}.{high[1]} (constraints target 3.12)"
    if not low <= current < high:
        return _fail(observed, expected, "use python3.12 (bootstrap.sh refuses any other minor without --allow-python-minor)")
    if current != (3, 12):
        return _warn(observed, expected, "supported, but the pinned constraints were frozen on Python 3.12")
    return _ok(observed, expected)


def check_python_venv_config(ctx: Context) -> Outcome:
    canonical = ctx.repo / "src" / "backend" / ".venv"
    running = f"{sys.version_info[0]}.{sys.version_info[1]}.{sys.version_info[2]}"
    if sys.prefix == sys.base_prefix:
        return _warn({"in_venv": False, "running": running}, {"venv": ctx.rel(canonical)}, "run the doctor with the interpreter of src/backend/.venv")
    prefix = Path(sys.prefix)
    observed: dict[str, Any] = {"in_venv": True, "venv": ctx.rel(prefix), "running": running}
    expected = {"venv": ctx.rel(canonical), "cfg_version_minor": f"{sys.version_info[0]}.{sys.version_info[1]}"}
    cfg = prefix / "pyvenv.cfg"
    try:
        lines = cfg.read_text(encoding="utf-8").splitlines()
    except OSError:
        return _warn(observed, expected, "pyvenv.cfg is not readable")
    recorded: str | None = None
    for line in lines:
        key, _, value = line.partition("=")
        if key.strip() in ("version", "version_info"):
            recorded = value.strip()
            break
    observed["cfg_version"] = recorded
    problems: list[str] = []
    parsed = _version_text(recorded) if recorded else None
    if parsed is None:
        problems.append("pyvenv.cfg records no version")
    elif parsed[:2] != sys.version_info[:2]:
        problems.append(
            f"pyvenv.cfg records Python {recorded} but the interpreter is {running} (a mixed venv; the interpreter is what runs)"
        )
    if prefix.resolve() != canonical.resolve():
        problems.append("this is not the canonical venv src/backend/.venv")
    if problems:
        return _warn(observed, expected, "; ".join(problems) + "; recreate with bootstrap.sh --recreate if it misbehaves")
    return _ok(observed, expected)


def _canonical_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def check_pkg_constraints(ctx: Context) -> Outcome:
    path = ctx.repo / CONSTRAINTS_RELATIVE
    if not path.is_file():
        return _skip("constraints-linux-py312.txt absent (created by 18-14/18-20)", None, ctx.rel(path))
    pins: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith("-") or "==" not in line:
            continue
        name, _, version = line.partition("==")
        pins[_canonical_name(name.strip())] = version.strip().split(";")[0].strip()
    drift: list[str] = []
    for name, pinned in sorted(pins.items()):
        try:
            installed = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            drift.append(f"{name} (missing)")
            continue
        if installed.split("+", 1)[0] != pinned.split("+", 1)[0]:
            drift.append(f"{name} ({installed} != {pinned})")
    observed = {"pinned": len(pins), "drifted": len(drift), "first_drifted": drift[:10]}
    if drift:
        return _fail(observed, "every pin installed at its pinned version", "reinstall with pip install -c requirements/constraints-linux-py312.txt")
    return _ok(observed, "every pin installed at its pinned version")


def _check_extra(extra: str, ctx: Context) -> Outcome:
    modules = EXTRA_IMPORTS[extra]
    if extra not in _declared_extras(ctx):
        return _skip(
            f"the {extra} extra is not declared in src/ai/pyproject.toml (owner {EXTRA_OWNERS[extra]})",
            {"declared": False},
            {"modules": list(modules)},
        )
    proc = ctx.run([sys.executable, "-I", "-c", _IMPORT_PROBE, *modules], _EXTRAS_TIMEOUT_S)
    expected = {"modules": list(modules)}
    if proc is None or proc.returncode != 0:
        return _fail({"probe": "failed to run"}, expected, f'install it with pip install -e "src/ai[{extra}]"')
    try:
        results = json.loads(proc.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return _fail({"probe": "unreadable output"}, expected, "the import probe printed no JSON")
    bad = sorted(name for name, state in results.items() if state != "ok")
    observed = {"modules": {name: results[name] for name in sorted(results)}}
    if bad:
        return _fail(observed, expected, f'missing or broken: {", ".join(bad)}; install with pip install -e "src/ai[{extra}]"')
    return _ok(observed, expected)


def check_pkg_extras_ml(ctx: Context) -> Outcome:
    return _check_extra("ml", ctx)


def check_pkg_extras_rag(ctx: Context) -> Outcome:
    return _check_extra("rag", ctx)


def check_pkg_extras_report(ctx: Context) -> Outcome:
    return _check_extra("report", ctx)


def check_sys_openslide(ctx: Context) -> Outcome:
    try:
        import openslide
    except Exception as exc:
        return _fail({"import": type(exc).__name__}, {"library": "libopenslide >= 3.4"}, "apt install libopenslide0, then reinstall openslide-python")
    return _ok(
        {
            "openslide_python": str(getattr(openslide, "__version__", "unknown")),
            "library": str(getattr(openslide, "__library_version__", "unknown")),
        },
        {"library": "libopenslide >= 3.4"},
    )


def check_sys_pango(ctx: Context) -> Outcome:
    found = ctypes.util.find_library("pango-1.0")
    if found is None:
        return _fail({"found": False}, {"library": "pango-1.0"}, "apt install libpango-1.0-0 (WeasyPrint needs it for the PDF report)")
    return _ok({"found": True}, {"library": "pango-1.0"})


def check_sys_poppler(ctx: Context) -> Outcome:
    tools = ("pdftoppm", "pdftotext")
    missing = [tool for tool in tools if shutil.which(tool) is None]
    observed = {tool: tool not in missing for tool in tools}
    if missing:
        return _fail(observed, {"tools": list(tools)}, "apt install poppler-utils")
    return _ok(observed, {"tools": list(tools)})


def check_sys_node(ctx: Context) -> Outcome:
    expected = {"node": ">=18"}
    if shutil.which("node") is None:
        return _fail({"found": False}, expected, "install Node 18 or newer (the frontend and the demo need it)")
    proc = ctx.run(["node", "--version"], _TOOL_TIMEOUT_S)
    version = proc.stdout.strip().lstrip("v") if proc is not None and proc.returncode == 0 else ""
    parsed = _version_text(version)
    if parsed is None:
        return _fail({"found": True, "version": None}, expected, "node --version gave no readable version")
    if parsed[0] < 18:
        return _fail({"found": True, "version": version}, expected, "Node 18 or newer is required")
    return _ok({"found": True, "version": version}, expected)


#: Backend ``Settings`` fields compared with the ``wsi_ai.runtime.paths`` helper of the same directory.
_BACKEND_DIRS = (
    ("data_dir", "raw_data_dir"),
    ("processed_dir", "processed_dir"),
    ("models_dir", "models_dir"),
    ("encoder_weights_dir", "encoder_weights_dir"),
    ("jobs_dir", "jobs_dir"),
)


def backend_settings(ctx: Context) -> Any:
    """The backend ``Settings`` from the environment only (``_env_file=None``: no dotenv file is ever opened)."""
    if "backend_settings" not in ctx.cache:
        from app.core.config import Settings

        ctx.cache["backend_settings"] = Settings(_env_file=None)
    return ctx.cache["backend_settings"]


def check_paths_consistent(ctx: Context) -> Outcome:
    expected = "backend Settings resolved from src/backend == wsi_ai.runtime.paths (gpu.lock included)"
    settings = backend_settings(ctx)

    def from_backend(value: Path) -> Path:
        # A relative default resolves against src/backend (where the backend is launched), never the CWD.
        return (value if value.is_absolute() else ctx.repo / "src" / "backend" / value).resolve()

    compared: list[str] = []
    mismatched: list[str] = []
    try:
        for setting, helper in _BACKEND_DIRS:
            compared.append(setting)
            if from_backend(getattr(settings, setting)) != getattr(runtime_paths, helper)().resolve():
                mismatched.append(setting)
        compared.append("gpu_lock_path")
        backend_lock = (
            from_backend(settings.gpu_lock_path)
            if settings.gpu_lock_path is not None
            else from_backend(settings.jobs_dir) / runtime_paths.GPU_LOCK_FILENAME
        )
        if backend_lock != runtime_paths.gpu_lock_path().resolve():
            mismatched.append("gpu_lock_path")
        compared.append("repo_root")
        if runtime_paths.repo_root().resolve() != ctx.repo.resolve():
            mismatched.append("repo_root")
    except runtime_paths.PathConfigError as exc:
        return _fail(
            {"path_config_error": str(exc), "compared": compared},
            expected,
            "WSI_* directories must be absolute paths; unset the variable to use the repository default",
        )
    observed = {"compared": compared, "mismatched": mismatched}
    if mismatched:
        return _fail(observed, expected, "the backend and the wsi_ai CLIs would use different directories; set absolute WSI_* values or unset them")
    return _ok(observed, expected)


# --------------------------------------------------------------------------- registry
CHECKS: tuple[Check, ...] = (
    Check("python.version", "required", "install", check_python_version),
    Check("python.venv_config", "recommended", "install", check_python_venv_config),
    Check("pkg.constraints", "recommended", "install", check_pkg_constraints),
    Check("pkg.extras.ml", "required", "install", check_pkg_extras_ml),
    Check("pkg.extras.rag", "required", "install", check_pkg_extras_rag),
    Check("pkg.extras.report", "recommended", "install", check_pkg_extras_report),
    Check("sys.openslide", "required", "install", check_sys_openslide),
    Check("sys.pango", "recommended", "install", check_sys_pango),
    Check("sys.poppler", "recommended", "install", check_sys_poppler),
    Check("sys.node", "recommended", "install", check_sys_node),
    Check("paths.consistent", "required", "install", check_paths_consistent),
)


# --------------------------------------------------------------------------- the report
@dataclass
class DoctorReport:
    """The ``doctor/1`` report."""

    scope: str
    generated_at: str
    commit: str | None
    dirty: bool | None
    checks: list[dict[str, Any]]

    @property
    def summary(self) -> dict[str, int]:
        counts = {status: 0 for status in STATUSES}
        for entry in self.checks:
            counts[entry["status"]] += 1
        return counts

    @property
    def exit_code(self) -> int:
        failed = any(entry["level"] == "required" and entry["status"] == "fail" for entry in self.checks)
        return EXIT_REQUIRED_FAILED if failed else EXIT_OK

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "schema_version": SCHEMA_VERSION,
            "generated_at": self.generated_at,
            "commit": self.commit,
            "dirty": self.dirty,
            "scope": self.scope,
            "checks": self.checks,
            "summary": self.summary,
            "exit_code": self.exit_code,
        }
        cleaned = scrub(payload)
        runtime_paths.assert_no_absolute_paths(cleaned, where="doctor report")
        return cleaned


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _in_scope(check: Check, scope: str) -> bool:
    return SCOPES.index(check.scope) <= SCOPES.index(scope)


def run_checks(scope: str, ctx: Context | None = None, *, only: Sequence[str] | None = None) -> DoctorReport:
    """Run every check of *scope* (and the narrower scopes) in registry order.

    *only* restricts the run to the named check ids (a test seam).  A check that raises is reported as ``fail`` with
    the exception class name only, so one broken probe never hides the others.
    """
    if scope not in SCOPES:
        raise ValueError(f"unknown scope {scope!r}; expected one of {', '.join(SCOPES)}")
    context = ctx or Context()
    selected = None if only is None else set(only)
    entries: list[dict[str, Any]] = []
    for check in CHECKS:
        if not _in_scope(check, scope) or (selected is not None and check.id not in selected):
            continue
        try:
            outcome = check.run(context)
        except Exception as exc:
            outcome = Outcome("fail", {"error": type(exc).__name__}, None, f"the check raised {type(exc).__name__}")
        status = outcome.status
        if status == "fail" and check.level != "required":
            status = "warn"
        entries.append(
            {
                "id": check.id,
                "level": check.level,
                "status": status,
                "observed": outcome.observed,
                "expected": outcome.expected,
                "hint": outcome.hint,
            }
        )
    state = git_state(context.repo)
    return DoctorReport(scope=scope, generated_at=_utc_now(), commit=state.commit, dirty=state.dirty, checks=entries)


# --------------------------------------------------------------------------- CLI
class _UsageError(Exception):
    """An argparse usage problem, turned into exit code 2."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Any:
        raise _UsageError(message)


def _build_parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="doctor.py",
        description="Read-only health check of the install, the runtime and the release (D-22).",
    )
    parser.add_argument("--scope", choices=SCOPES, default="install", help="install (default), runtime or full")
    parser.add_argument("--json", metavar="PATH", default=None, help="write the doctor/1 report to PATH (default: print it)")
    parser.add_argument(
        "--release",
        metavar="PATH",
        default=None,
        help="release manifest (default experiments/configs/release_v1.yaml; a relative path resolves against the repository root)",
    )
    return parser


def _emit_usage_error(detail: str) -> None:
    print(json.dumps({"error_code": "usage", "detail": scrub(detail)}), file=sys.stderr)


def _write_report(path: Path, payload: Mapping[str, Any]) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass
        raise


def _summary_lines(payload: Mapping[str, Any]) -> list[str]:
    counts = payload["summary"]
    lines = [
        f"doctor --scope {payload['scope']}: ok {counts['ok']}, warn {counts['warn']}, "
        f"fail {counts['fail']}, skip {counts['skip']} (exit {payload['exit_code']})"
    ]
    for entry in payload["checks"]:
        if entry["status"] != "ok":
            detail = f": {entry['hint']}" if entry.get("hint") else ""
            lines.append(f"  {entry['status'].upper():4} {entry['id']} [{entry['level']}]{detail}")
    return lines


def main(
    argv: Sequence[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    runner: Runner | None = None,
) -> int:
    """Run the doctor; returns the exit code (0 no required failure, 1 a required failure, 2 usage)."""
    parser = _build_parser()
    try:
        args = parser.parse_args(None if argv is None else list(argv))
    except _UsageError as exc:
        _emit_usage_error(str(exc))
        return EXIT_USAGE
    except SystemExit as exc:  # --help
        return exc.code if isinstance(exc.code, int) else EXIT_OK

    release_path = Path(args.release) if args.release else DEFAULT_RELEASE_RELATIVE
    if not release_path.is_absolute():
        release_path = REPO_ROOT / release_path
    ctx = Context(release_path=release_path, runner=runner)
    if environ is not None:
        ctx.environ = environ

    report = run_checks(args.scope, ctx)
    payload = report.to_dict()
    if args.json:
        try:
            _write_report(Path(args.json), payload)
        except OSError as exc:
            _emit_usage_error(f"cannot write the report ({type(exc).__name__})")
            return EXIT_USAGE
        print("\n".join(_summary_lines(payload)))
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    return report.exit_code


if __name__ == "__main__":
    sys.exit(main())
