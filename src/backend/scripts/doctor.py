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
import csv
import ctypes.util
import hashlib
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
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NamedTuple

import httpx
from wsi_ai.committed_json import TEST_DOUBLE_SWITCHES, active_test_doubles, git_state
from wsi_ai.features.encoder_specs import ENCODER_SPECS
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
_GIT_TIMEOUT_S = 30.0
_OLLAMA_TIMEOUT_S = 5.0

#: The only Ollama endpoints the doctor requests (T-18-09-01): never pull, delete, create, generate, chat or embed.
OLLAMA_READ_ONLY_PATHS = ("/api/version", "/api/tags", "/api/ps")

#: ``disk.free`` warns below this many GiB (D-22).
MIN_FREE_GIB = 20.0

#: Tracked files allowed under ``data/`` (``git.data_ignored``; ``test_repo_hygiene.py`` holds the same rule).
TRACKED_DATA_ALLOWED = frozenset({"data/raw/README.txt"})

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
    #: The httpx transport of the Ollama probes (tests inject ``httpx.MockTransport``); ``None`` is the real network.
    transport: httpx.BaseTransport | None = None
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


# --------------------------------------------------------------------------- release manifest (shared by many checks)
class ReleaseState(NamedTuple):
    """The release manifest as loaded once per run: ``state`` is ``ok``, ``absent`` or ``invalid``."""

    release: Any
    state: str
    reason: str | None


def release_state(ctx: Context) -> ReleaseState:
    if "release" not in ctx.cache:
        if not ctx.release_path.is_file():
            ctx.cache["release"] = ReleaseState(None, "absent", None)
        else:
            from wsi_ai.release import ReleaseError, load_release

            try:
                ctx.cache["release"] = ReleaseState(load_release(ctx.release_path), "ok", None)
            except ReleaseError as exc:
                ctx.cache["release"] = ReleaseState(None, "invalid", str(exc))
    return ctx.cache["release"]


def need_release(ctx: Context) -> tuple[Any, Outcome | None]:
    """``(release, None)`` when the manifest loads, else ``(None, the outcome a release-dependent check returns)``."""
    state = release_state(ctx)
    if state.state == "absent":
        return None, _skip(RELEASE_ABSENT_HINT)
    if state.state == "invalid":
        return None, _fail({"release": "invalid"}, {"release": "a valid release/1 manifest"}, f"the release file is invalid: {state.reason}")
    return state.release, None


# --------------------------------------------------------------------------- Ollama (read-only)
@dataclass(frozen=True)
class OllamaSnapshot:
    """One read-only look at the server: three GETs at most, never a request that changes the model store."""

    host: str | None
    #: ``None`` when reachable, else ``config``, ``unreachable``, ``timeout`` or ``bad_response``.
    error: str | None
    version: str | None = None
    #: ``/api/tags`` as ``{name or model: normalised sha256 digest}`` (both spellings are keys).
    installed: Mapping[str, str | None] = field(default_factory=dict)
    #: Number of models ``/api/ps`` reports as loaded; ``None`` when that endpoint did not answer.
    loaded: int | None = None


class _ProbeError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _get_json(client: httpx.Client, host: str, path: str) -> Mapping[str, Any]:
    if path not in OLLAMA_READ_ONLY_PATHS:  # belt and braces: the probe can only ever GET these three paths
        raise ValueError("refusing a non-read-only Ollama endpoint")
    response = client.get(host + path)
    if response.status_code >= 400:
        raise _ProbeError("bad_response")
    try:
        payload = response.json()
    except ValueError:
        raise _ProbeError("bad_response") from None
    return payload if isinstance(payload, dict) else {}


def ollama_snapshot(ctx: Context) -> OllamaSnapshot:
    """GET ``/api/version``, ``/api/tags`` and ``/api/ps`` once each through one client; cached per run.

    The client is ``httpx.Client(transport=ctx.transport, timeout=5, trust_env=False)``: no proxy variable can
    redirect the loopback traffic, and a test injects a recording ``MockTransport``.
    """
    if "ollama" in ctx.cache:
        return ctx.cache["ollama"]
    from wsi_ai.generation import llm_specs
    from wsi_ai.runtime.gpu_lease import GpuLeaseConfigError, resolve_ollama_host

    try:
        host = resolve_ollama_host(ctx.environ.get("WSI_OLLAMA_HOST") or None)
    except GpuLeaseConfigError:
        snapshot = OllamaSnapshot(None, "config")
    else:
        try:
            with httpx.Client(transport=ctx.transport, timeout=httpx.Timeout(_OLLAMA_TIMEOUT_S), trust_env=False) as client:
                version = _get_json(client, host, "/api/version").get("version")
                installed: dict[str, str | None] = {}
                for entry in _get_json(client, host, "/api/tags").get("models", []):
                    if isinstance(entry, dict):
                        digest = llm_specs.normalise_digest(entry.get("digest"))
                        for key in ("name", "model"):
                            if isinstance(entry.get(key), str):
                                installed[entry[key]] = digest
                loaded: int | None
                try:
                    models = _get_json(client, host, "/api/ps").get("models", [])
                    loaded = len(models) if isinstance(models, list) else None
                except (_ProbeError, httpx.HTTPError):
                    loaded = None
            snapshot = OllamaSnapshot(host, None, version if isinstance(version, str) else None, installed, loaded)
        except httpx.TimeoutException:
            snapshot = OllamaSnapshot(host, "timeout")
        except httpx.HTTPError:
            snapshot = OllamaSnapshot(host, "unreachable")
        except _ProbeError as exc:
            snapshot = OllamaSnapshot(host, exc.code)
    ctx.cache["ollama"] = snapshot
    return snapshot


_OLLAMA_HINTS = {
    "config": "WSI_OLLAMA_HOST must be an http(s) loopback URL (127.0.0.1, localhost or ::1)",
    "unreachable": "start the Ollama server (ollama serve) or fix WSI_OLLAMA_HOST",
    "timeout": "the Ollama server did not answer in 5 s",
    "bad_response": "the Ollama server gave an unreadable answer",
}


def _ollama_unavailable(snapshot: OllamaSnapshot, expected: Any) -> Outcome:
    return _fail({"reachable": False, "error": snapshot.error}, expected, _OLLAMA_HINTS.get(str(snapshot.error)))


def _llm_floor(release: Any) -> str:
    from wsi_ai.generation.llm_specs import LLM_SPECS

    if release is not None and release.llm["tag"] in LLM_SPECS:
        return LLM_SPECS[release.llm["tag"]].min_ollama_version
    return next(iter(LLM_SPECS.values())).min_ollama_version


# --------------------------------------------------------------------------- runtime scope
def check_gpu_nvidia_smi(ctx: Context) -> Outcome:
    expected = {"gpu": "one NVIDIA GPU visible to nvidia-smi"}
    argv = [
        "nvidia-smi",
        "--query-gpu=name,driver_version,memory.used,memory.total,utilization.gpu",
        "--format=csv,noheader,nounits",
    ]
    proc = ctx.run(argv, _TOOL_TIMEOUT_S)
    if proc is None or proc.returncode != 0 or not proc.stdout.strip():
        return _fail({"gpus": []}, expected, "no NVIDIA GPU is visible; GPU jobs refuse to run (there is no silent CPU fallback)")

    def number(text: str) -> int | None:
        try:
            return int(float(text))
        except ValueError:
            return None

    gpus = []
    for line in proc.stdout.strip().splitlines():
        fields = [part.strip() for part in line.split(",")]
        if len(fields) < 5:
            continue
        gpus.append(
            {
                "name": fields[0],
                "driver": fields[1],
                "memory_used_mib": number(fields[2]),
                "memory_total_mib": number(fields[3]),
                "utilization_percent": number(fields[4]),
            }
        )
    if not gpus:
        return _fail({"gpus": []}, expected, "nvidia-smi printed no readable GPU row")
    return _ok({"gpus": gpus}, expected)


def _check_weights(encoder_id: str, ctx: Context) -> Outcome:
    from wsi_ai.features.encoder_specs import encoder_availability

    spec = ENCODER_SPECS[encoder_id]
    info = encoder_availability(spec, runtime_paths.encoder_weights_dir())
    expected = {"installed": True, "checksum": "pinned", "license_accepted": bool(spec.license_requires_acceptance) or None}
    digest = info.get("weights_sha256")
    observed = {
        "available": bool(info["available"]),
        "license_accepted": info.get("license_accepted"),
        "weights_sha256": digest[:16] if isinstance(digest, str) else None,
    }
    if not info["available"]:
        return _fail(observed, expected, info.get("reason"))
    return _ok(observed, expected)


def _weights_checks() -> tuple[Check, ...]:
    def make(encoder_id: str) -> Callable[[Context], Outcome]:
        return lambda ctx: _check_weights(encoder_id, ctx)

    return tuple(Check(f"weights.{encoder_id}", "required", "runtime", make(encoder_id)) for encoder_id in ENCODER_SPECS)


def _check_registered_model(ctx: Context, role: str, attribute: str) -> Outcome:
    release, early = need_release(ctx)
    if early is not None:
        return early
    from wsi_ai.models.checkpoint import CheckpointError, read_contract

    model_id = getattr(release, attribute)
    expected = {"role": role, "model_id": model_id, "registered": True, "synthetic": False}
    try:
        contract = read_contract(runtime_paths.models_dir() / model_id)
    except CheckpointError:
        return _fail({"model_id": model_id, "registered": False}, expected, "the model is not registered; register it with experiments/register_model.py")
    pinned = release.model_weights_sha256.get(model_id)
    matches = None if pinned is None else contract.weights_sha256 == pinned
    observed = {
        "model_id": model_id,
        "registered": True,
        "synthetic": bool(contract.is_synthetic),
        "weights_sha256_matches_release": matches,
    }
    if contract.model_id != model_id:
        return _fail(observed, expected, "the checkpoint contract names another model id than its directory")
    if contract.is_synthetic:
        return _fail(observed, expected, "the registered checkpoint is a synthetic fixture, never a release model")
    if matches is False:
        return _fail(observed, expected, "the registered weights differ from the release manifest")
    return _ok(observed, expected)


def check_models_deployed(ctx: Context) -> Outcome:
    return _check_registered_model(ctx, "deployed", "deployed_model_id")


def check_models_baseline(ctx: Context) -> Outcome:
    return _check_registered_model(ctx, "baseline", "baseline_model_id")


def check_models_synthetic_hidden(ctx: Context) -> Outcome:
    from wsi_ai.models.checkpoint import CHECKPOINT_JSON, CheckpointError, read_contract

    root = runtime_paths.models_dir()
    synthetic = 0
    if root.is_dir():
        for child in sorted(root.iterdir()):
            if not child.is_dir() or child.name.startswith(".") or not (child / CHECKPOINT_JSON).is_file():
                continue
            try:
                if read_contract(child).is_synthetic:
                    synthetic += 1
            except CheckpointError:
                continue
    allowed = bool(backend_settings(ctx).allow_synthetic_models)
    observed = {"synthetic_checkpoints": synthetic, "registry_lists_synthetic": allowed and synthetic > 0}
    expected = {"synthetic_checkpoints_visible": 0}
    if allowed and synthetic:
        return _fail(observed, expected, "synthetic checkpoints are visible to the model registry; unset WSI_ALLOW_SYNTHETIC_MODELS")
    return _ok(observed, expected)


def check_ollama_server(ctx: Context) -> Outcome:
    floor = _llm_floor(release_state(ctx).release)
    expected = {"min_version": floor}
    snapshot = ollama_snapshot(ctx)
    if snapshot.error is not None:
        return _ollama_unavailable(snapshot, expected)
    observed = {"reachable": True, "version": snapshot.version, "loaded_models": snapshot.loaded}
    server = _version_text(snapshot.version or "")
    wanted = _version_text(floor)
    if server is None or wanted is None:
        return _fail(observed, expected, "the Ollama server reported no readable version")
    if server < wanted:
        return _fail(observed, expected, f"update Ollama to {floor} or newer")
    return _ok(observed, expected)


def check_ollama_llm_digest(ctx: Context) -> Outcome:
    release, early = need_release(ctx)
    if early is not None:
        return early
    from wsi_ai.generation import llm_specs
    from wsi_ai.generation.errors import (
        LLMDigestMismatchError,
        LLMModelMissingError,
        LLMProtocolError,
        LLMUnavailableError,
        LLMUnsupportedVersionError,
    )
    from wsi_ai.generation.ollama_provider import verify_ollama_model

    tag = release.llm["tag"]
    digest = llm_specs.normalise_digest(release.llm["digest"]) or ""
    expected = {"tag": tag, "digest": f"{digest[:16]}", "chain": "installed == LLM_SPECS[tag] == release.llm.digest"}
    spec = llm_specs.LLM_SPECS.get(tag)
    if spec is None:
        return _fail({"tag_pinned": False}, expected, "release.llm.tag is not pinned in LLM_SPECS (code-reviewed table)")
    if not llm_specs.digest_matches(spec.digest, digest):
        return _fail({"tag_pinned": True, "release_matches_spec": False}, expected, "release.llm.digest differs from LLM_SPECS")
    snapshot = ollama_snapshot(ctx)
    if snapshot.error is not None or snapshot.host is None:
        return _ollama_unavailable(snapshot, expected)
    observed: dict[str, Any] = {"tag_pinned": True, "release_matches_spec": True}
    try:
        verify_ollama_model(
            snapshot.host, tag, spec.digest, min_version=spec.min_ollama_version, timeout_s=_OLLAMA_TIMEOUT_S, transport=ctx.transport
        )
    except LLMUnsupportedVersionError:
        return _fail({**observed, "installed": "server below the floor"}, expected, f"update Ollama to {spec.min_ollama_version} or newer")
    except LLMDigestMismatchError:
        return _fail({**observed, "installed": "different digest"}, expected, "the installed model is not the pinned build; fetching it is a human step (ollama pull)")
    except LLMModelMissingError:
        return _fail({**observed, "installed": "missing"}, expected, "the pinned model is not installed; fetching it is a human step (ollama pull)")
    except (LLMUnavailableError, LLMProtocolError):
        return _ollama_unavailable(OllamaSnapshot(snapshot.host, "unreachable"), expected)
    return _ok({**observed, "installed": "matches"}, expected)


def _active_index(ctx: Context) -> tuple[Any, str | None, str | None]:
    """``(manifest, active index id, failure hint)`` from Phase 11's publication-state readers (no hashing)."""
    from wsi_ai.knowledge.errors import IndexUnavailableError
    from wsi_ai.knowledge.index_files import read_active_index, read_index_manifest

    indexes = runtime_paths.rag_indexes_dir()
    try:
        active = read_active_index(indexes)
        if active is None:
            return None, None, "no index is activated; build and activate one (python -m wsi_ai.knowledge.cli index activate)"
        return read_index_manifest(indexes, active), active, None
    except IndexUnavailableError as exc:
        reason = getattr(exc, "reason", "index_unavailable")
        return None, None, f"the active index is unusable ({reason}); verify it with python -m wsi_ai.knowledge.cli index verify"


def check_ollama_embedder_digest(ctx: Context) -> Outcome:
    from wsi_ai.generation import llm_specs

    state = release_state(ctx)
    if state.state == "invalid":
        return need_release(ctx)[1]  # type: ignore[return-value]
    manifest, active, problem = _active_index(ctx)
    if manifest is None:
        return _fail({"active_index": None}, {"chain": "installed == release.embedder == index manifest"}, problem)
    embedder = manifest.embedder
    model = str(embedder.get("model"))
    pinned = llm_specs.normalise_digest(str(embedder.get("digest"))) or ""
    expected = {"tag": model, "digest": pinned[:16], "chain": "installed == release.embedder == index manifest"}
    if embedder.get("provider") != "ollama":
        return _fail({"provider": embedder.get("provider")}, expected, "the active index was not built with the Ollama embedder")
    release = state.release
    if release is not None and (
        release.embedder["tag"] != model or llm_specs.normalise_digest(release.embedder["digest"]) != pinned
    ):
        return _fail({"release_matches_manifest": False}, expected, "release.embedder differs from the active index manifest")
    snapshot = ollama_snapshot(ctx)
    if snapshot.error is not None:
        return _ollama_unavailable(snapshot, expected)
    if model not in snapshot.installed:
        return _fail({"installed": "missing"}, expected, "the pinned embedder is not installed; fetching it is a human step (ollama pull)")
    if snapshot.installed[model] != pinned:
        return _fail({"installed": "different digest"}, expected, "the installed embedder is not the build the index was made with")
    return _ok({"installed": "matches", "release_checked": release is not None}, expected)


def check_index_active(ctx: Context) -> Outcome:
    state = release_state(ctx)
    if state.state == "invalid":
        return need_release(ctx)[1]  # type: ignore[return-value]
    manifest, active, problem = _active_index(ctx)
    release = state.release
    expected = {"index_id": release.index_id if release is not None else "an activated, completed index", "synthetic": False}
    if manifest is None:
        return _fail({"active_index": None}, expected, problem)
    observed = {"active_index": active, "manifest": "completed", "synthetic": bool(manifest.synthetic)}
    if release is not None and active != release.index_id:
        return _fail(observed, expected, "the active index is not the release index; activate it with index activate --index-id")
    if manifest.synthetic:
        return _fail(observed, expected, "the active index is synthetic; a demo must never show it as real")
    hint = None if release is not None else f"{RELEASE_ABSENT_HINT}: the index id was not compared with the release"
    return _ok(observed, expected, hint)


def check_knowledge_registry(ctx: Context) -> Outcome:
    from wsi_ai.knowledge import registry

    issues = registry.validate_registry(runtime_paths.knowledge_dir())
    codes = sorted({str(code) for code in (getattr(issue, "code", None) for issue in issues) if code})
    observed = {"issues": len(issues), "codes": codes[:10]}
    expected = {"issues": 0}
    if issues:
        return _fail(observed, expected, "the knowledge registry does not validate; run python -m wsi_ai.knowledge.sources validate")
    return _ok(observed, expected)


def check_disk_free(ctx: Context) -> Outcome:
    target = runtime_paths.data_root()
    free_gib = round(shutil.disk_usage(target if target.exists() else ctx.repo).free / 2**30, 1)
    observed = {"free_gib": free_gib}
    expected = {"min_free_gib": MIN_FREE_GIB}
    if free_gib < MIN_FREE_GIB:
        return _warn(observed, expected, "less than 20 GiB free where data/ lives")
    return _ok(observed, expected)


def check_frontend_deps(ctx: Context) -> Outcome:
    frontend = ctx.repo / "src" / "frontend"
    modules = frontend / "node_modules"
    expected = {"node_modules": "present and complete for package.json"}
    try:
        manifest = json.loads((frontend / "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _fail({"package_json": "unreadable"}, expected, "src/frontend/package.json is missing or invalid")
    declared = sorted({*manifest.get("dependencies", {}), *manifest.get("devDependencies", {})})
    if not modules.is_dir():
        return _fail({"node_modules": False, "declared": len(declared)}, expected, "run npm ci in src/frontend (bootstrap.sh --with-frontend)")
    missing = [name for name in declared if not (modules / name / "package.json").is_file()]
    observed = {"node_modules": True, "declared": len(declared), "missing": len(missing), "first_missing": missing[:10]}
    if missing:
        return _fail(observed, expected, "node_modules is incomplete; run npm ci in src/frontend")
    return _ok(observed, expected)


def _newest_mtime(paths: Sequence[Path]) -> float:
    newest = 0.0
    for root in paths:
        if root.is_file():
            newest = max(newest, root.stat().st_mtime)
        elif root.is_dir():
            for directory, _, names in os.walk(root):
                for name in names:
                    try:
                        newest = max(newest, (Path(directory) / name).stat().st_mtime)
                    except OSError:
                        continue
    return newest


def check_frontend_build(ctx: Context) -> Outcome:
    frontend = ctx.repo / "src" / "frontend"
    index = frontend / "dist" / "index.html"
    expected = {"dist": "index.html present and newer than src/"}
    if not index.is_file():
        return _fail({"dist": False}, expected, "run_demo.sh builds the frontend when dist/index.html is missing")
    sources = (frontend / "src", frontend / "package.json", frontend / "vite.config.ts", frontend / "index.html")
    stale = _newest_mtime(sources) > index.stat().st_mtime
    observed = {"dist": True, "stale": stale}
    if stale:
        return _warn(observed, expected, "dist/ is older than the sources; run_demo.sh rebuilds it")
    return _ok(observed, expected)


#: ``WSI_*`` names that are neither ``Settings`` fields nor ``wsi_ai.runtime.paths`` directories, each with its reason.
_EXTRA_WSI_KEYS: Mapping[str, str] = {
    "WSI_REPO_ROOT": "wsi_ai.runtime.paths repository root override",
    "WSI_NCBI_TOOL": "knowledge acquisition (NCBI E-utilities) identification",
    "WSI_NCBI_EMAIL": "knowledge acquisition (NCBI E-utilities) identification",
    "WSI_NCBI_API_KEY": "knowledge acquisition (NCBI E-utilities) key",
    "WSI_GDC_API_URL": "GDC API base URL override (cohort CLIs)",
    "WSI_RAG_INDEX_ID": "retrieval: pinned index id (wsi_ai.retrieval.config)",
    "WSI_RAG_EMBED_TIMEOUT_S": "retrieval: embed timeout (wsi_ai.retrieval.config)",
    "WSI_GIT_COMMIT": "generation audit commit override",
    "WSI_API_PROXY_TARGET": "vite preview proxy target (vite.config.ts)",
    "WSI_E2E_REPORT": "Phase 14 end-to-end report switch (tests)",
    "WSI_RUN_OLLAMA": "live Ollama test gate",
    "WSI_LIVE_OLLAMA_HOST": "live Ollama test host",
    "WSI_TEST_ENCODER_WEIGHTS_DIR": "test harness encoder weights directory",
    "WSI_TEST_WRITE_GOLDEN": "test harness golden-file switch",
}


def allowed_wsi_keys() -> dict[str, str]:
    """Every ``WSI_*`` name the code reads, each with the reason it is allowed (``extra="ignore"`` hides typos)."""
    from wsi_ai.generation.config import KNOWN_ENV_KEYS
    from wsi_ai.knowledge import settings as knowledge_settings

    from app.core.config import Settings

    allowed: dict[str, str] = {f"WSI_{name.upper()}": "backend Settings field" for name in Settings.model_fields}
    for var in runtime_paths._DIR_ENV_VARS:
        allowed[var] = "wsi_ai.runtime.paths directory variable"
    for var in knowledge_settings.KNOWN_KB_KEYS:
        allowed[var] = "knowledge setting (wsi_ai.knowledge.settings)"
    for var in (knowledge_settings.INDEX_ID_ENV, knowledge_settings.OLLAMA_HOST_ENV, knowledge_settings.SYNTHETIC_CORPUS_ENV):
        allowed.setdefault(var, "knowledge setting (wsi_ai.knowledge.settings)")
    for var in KNOWN_ENV_KEYS:
        allowed.setdefault(var, "generation setting (wsi_ai.generation.config)")
    for var in TEST_DOUBLE_SWITCHES:
        allowed.setdefault(var, "test-double switch (reported by env.test_doubles_off)")
    for var, reason in _EXTRA_WSI_KEYS.items():
        allowed.setdefault(var, reason)
    return allowed


def check_env_unknown_wsi_keys(ctx: Context) -> Outcome:
    allowed = allowed_wsi_keys()
    unknown = sorted(key for key in ctx.environ if key.upper().startswith("WSI_") and key.upper() not in allowed)
    dotenv = (ctx.repo / "src" / "backend" / ".env").is_file()
    observed = {"unknown": unknown, "backend_dotenv_present": dotenv}
    expected = {"unknown": []}
    if unknown:
        return _warn(observed, expected, "Settings ignores unknown WSI_* names (extra='ignore'), so a misspelt key silently does nothing")
    if dotenv:
        return _ok(observed, expected, "src/backend/.env exists; pydantic-settings loads it and it can change the effective values (the doctor never opens it)")
    return _ok(observed, expected)


def check_env_test_doubles_off(ctx: Context) -> Outcome:
    from pydantic import ValidationError

    active = set(active_test_doubles(ctx.environ))
    try:
        allowed: bool | None = bool(backend_settings(ctx).allow_synthetic_models)
    except ValidationError:
        # 14-02's Settings validators refuse some doubles outright (WSI_LLM_PROVIDER=fake without WSI_ALLOW_FAKE_LLM, ...);
        # the switches are still active and must still be named, so the check fails with them instead of raising.
        allowed = None
    if allowed:
        active.add("WSI_ALLOW_SYNTHETIC_MODELS")  # pydantic accepts spellings (t, y) the shared definition does not
    names = sorted(active)
    observed = {"active_switches": names, "backend_allow_synthetic_models": allowed}
    expected = {"active_switches": []}
    if names:
        return _fail(observed, expected, "unset these test-double switches; a demo must never show test doubles as real (R-32)")
    return _ok(observed, expected)


# --------------------------------------------------------------------------- full scope
def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _cohort_root() -> Path:
    from wsi_ai.datasets import cohort_io

    return runtime_paths.raw_data_dir() / cohort_io.COHORT_DIR


def check_cohort_labels(ctx: Context) -> Outcome:
    release, early = need_release(ctx)
    if early is not None:
        return early
    from wsi_ai.datasets import cohort_io

    path = _cohort_root() / cohort_io.LABELS_DIR / cohort_io.LABEL_NAME
    expected = {"sha256": release.cohort["label_csv_sha256"][:16]}
    if not path.is_file():
        return _fail({"present": False}, expected, "the cohort label file is not on this machine (data/ is git-ignored)")
    digest = _file_sha256(path)
    observed = {"present": True, "sha256": digest[:16], "matches_release": digest == release.cohort["label_csv_sha256"]}
    if not observed["matches_release"]:
        return _fail(observed, expected, "the label file differs from the release cohort hash")
    return _ok(observed, expected)


def check_cohort_slides(ctx: Context) -> Outcome:
    from wsi_ai.datasets import cohort_io, download

    root = _cohort_root()
    slides = root / "slides"
    if not slides.is_dir():
        return _fail({"slide_directories": 0, "verified": 0}, {"verified": "every selected slide"}, "the cohort slides are not on this machine (data/ is git-ignored)")
    directories = 0
    verified = 0
    for child in slides.iterdir():
        if not child.is_dir():
            continue
        directories += 1
        try:
            sidecar = json.loads((child / download.SIDECAR_NAME).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(sidecar, dict) and sidecar.get("downloader") in download.ACCEPTED_SIDECAR_DOWNLOADERS:
            verified += 1
    selected: int | None = None
    try:
        with (root / cohort_io.MANIFEST_DIR / cohort_io.SELECTION_NAME).open(newline="", encoding="utf-8") as stream:
            selected = max(sum(1 for _ in csv.reader(stream)) - 1, 0)
    except OSError:
        selected = None
    observed = {"slide_directories": directories, "verified": verified, "selected": selected}
    expected = {"verified": selected if selected is not None else "every selected slide"}
    if verified == 0 or (selected is not None and verified < selected):
        return _fail(observed, expected, "some selected slides lack a verified sidecar; run experiments/datasets/tcga_nsclc/download.py status")
    return _ok(observed, expected)


def check_git_data_ignored(ctx: Context) -> Outcome:
    proc = ctx.run(["git", "ls-files", "-z", "--", "data"], _GIT_TIMEOUT_S, ctx.repo)
    expected = {"tracked_under_data": sorted(TRACKED_DATA_ALLOWED)}
    if proc is None or proc.returncode != 0:
        return _fail({"git": "unavailable"}, expected, "git ls-files could not run in the repository")
    tracked = [name for name in proc.stdout.split("\0") if name]
    unexpected = [name for name in tracked if name not in TRACKED_DATA_ALLOWED]
    observed = {"tracked_under_data": len(tracked), "unexpected": len(unexpected)}
    if unexpected:
        return _fail(observed, expected, "files under data/ are tracked by git; data/ must stay git-ignored (names are not listed here)")
    return _ok(observed, expected)


def check_release_frozen_tree(ctx: Context) -> Outcome:
    release, early = need_release(ctx)
    if early is not None:
        return early
    from wsi_ai.release import ReleaseError, compute_frozen_tree

    expected = {"sha256": release.frozen_tree.sha256[:16], "files": len(release.frozen_tree.files)}
    try:
        tree = compute_frozen_tree(ctx.repo, release.frozen_tree.patterns)
    except ReleaseError as exc:
        return _fail({"error": str(exc)}, expected, "the frozen tree could not be recomputed")
    recorded = dict(release.frozen_tree.files)
    current = dict(tree.files)
    removed = sorted(recorded.keys() - current.keys())
    added = sorted(current.keys() - recorded.keys())
    changed = sorted(name for name in recorded.keys() & current.keys() if recorded[name] != current[name])
    matches = tree.sha256 == release.frozen_tree.sha256 and not (removed or added or changed)
    observed = {
        "sha256": tree.sha256[:16],
        "files": len(current),
        "matches_release": matches,
        "removed": len(removed),
        "added": len(added),
        "changed": len(changed),
        "first_differing": (removed + added + changed)[:10],
    }
    if not matches:
        return _fail(observed, expected, "the frozen tree differs from the release manifest (run python -m wsi_ai.release check)")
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
    Check("gpu.nvidia_smi", "recommended", "runtime", check_gpu_nvidia_smi),
    *_weights_checks(),
    Check("models.deployed", "required", "runtime", check_models_deployed),
    Check("models.baseline", "required", "runtime", check_models_baseline),
    Check("models.synthetic_hidden", "required", "runtime", check_models_synthetic_hidden),
    Check("ollama.server", "required", "runtime", check_ollama_server),
    Check("ollama.llm_digest", "required", "runtime", check_ollama_llm_digest),
    Check("ollama.embedder_digest", "required", "runtime", check_ollama_embedder_digest),
    Check("index.active", "required", "runtime", check_index_active),
    Check("knowledge.registry", "required", "runtime", check_knowledge_registry),
    Check("disk.free", "recommended", "runtime", check_disk_free),
    Check("frontend.deps", "required", "runtime", check_frontend_deps),
    Check("frontend.build", "recommended", "runtime", check_frontend_build),
    Check("env.unknown_wsi_keys", "recommended", "runtime", check_env_unknown_wsi_keys),
    Check("env.test_doubles_off", "required", "runtime", check_env_test_doubles_off),
    Check("cohort.labels", "required", "full", check_cohort_labels),
    Check("cohort.slides", "required", "full", check_cohort_slides),
    Check("git.data_ignored", "required", "full", check_git_data_ignored),
    Check("release.frozen_tree", "required", "full", check_release_frozen_tree),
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
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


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
    transport: httpx.BaseTransport | None = None,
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
    ctx = Context(release_path=release_path, runner=runner, transport=transport)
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
