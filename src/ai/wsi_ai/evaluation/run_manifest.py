"""Per-run provenance manifest ``run_manifest.json`` (EVL-02 manifest part; D-38).

Torch-free. Every run records the protocol hash (EVL-03), honesty level and
test-access count; no absolute path, host name or user name ever lands in the
file (D-02).
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path, PureWindowsPath

from wsi_ai.evaluation.protocol import load_protocol, protocol_file_sha256
from wsi_ai.runtime.filelock import FileLock, LockBusyError
from wsi_ai.runtime.paths import (
    PathConfigError,
    assert_no_absolute_paths,
    assert_run_dir_allowed,
    eval_protocol_path,
    is_absolute_path_string,
    relative_to_repo,
    repo_root,
)

RUN_MANIFEST_SCHEMA = "run-manifest/1.0"
HONESTY_LEVELS = ("IMPLEMENTED", "SYNTHETIC-TESTED", "REAL-VERIFIED", "TRAINED-ON-REAL", "BLOCKED")
MANIFEST_FILENAME = "run_manifest.json"

_KIND_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
_HEX8_PATTERN = re.compile(r"^[0-9a-f]{8,}$")
_PROVENANCE_LEVELS = {
    "synthetic_test_fixture": "SYNTHETIC-TESTED",
    "trained_on_labeled_data": "TRAINED-ON-REAL",
}
_SNAPSHOT_PACKAGES = (
    "numpy",
    "scipy",
    "h5py",
    "PyYAML",
    "torch",
    "torchvision",
    "timm",
    "openslide-python",
)

_CORE_KEYS = frozenset(
    {
        "schema", "run_id", "kind", "status", "created_at", "finished_at", "honesty_level",
        "git", "command", "config", "eval_protocol", "data", "split", "models", "encoders",
        "seeds", "hardware", "software", "gpu_lease", "test_access", "test_access_count",
        "deviations",
    }
)


class RunManifestError(ValueError):
    """The run manifest cannot be written or read."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------- ids
def make_run_id(kind: str, config_sha256: str, *, now: datetime | None = None) -> str:
    """``YYYYMMDD-HHMM_<kind>_<sha8>`` (UTC when *now* is None; EVALUATION section 7)."""
    if not isinstance(kind, str) or _KIND_PATTERN.fullmatch(kind) is None:
        raise ValueError("kind must match ^[a-z][a-z0-9_]{0,31}$")
    if not isinstance(config_sha256, str) or _HEX8_PATTERN.fullmatch(config_sha256) is None:
        raise ValueError("config_sha256 must be a lowercase hex digest of at least 8 characters")
    stamp = now if now is not None else datetime.now(timezone.utc)
    return f"{stamp:%Y%m%d-%H%M}_{kind}_{config_sha256[:8]}"


def honesty_level_for(provenance: str) -> str:
    """Map a checkpoint provenance string to a honesty level (training runs)."""
    try:
        return _PROVENANCE_LEVELS[provenance]
    except KeyError:
        raise RunManifestError("unknown provenance; pass the honesty level explicitly") from None


# --------------------------------------------------------------- snapshots
def _run_text(cmd: list[str], cwd: Path | None = None) -> str | None:
    try:
        out = subprocess.run(
            cmd, capture_output=True, text=True, timeout=5, cwd=str(cwd) if cwd else None, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    return out.stdout


def git_state(repo: Path | None = None) -> dict:
    """``{commit, dirty, branch}``; nulls plus ``reason`` without git or outside a work tree."""
    nulls = {"commit": None, "dirty": None, "branch": None}
    if shutil.which("git") is None:
        return {**nulls, "reason": "git executable not available"}
    cwd = Path(repo) if repo is not None else repo_root()
    commit = _run_text(["git", "rev-parse", "HEAD"], cwd)
    if commit is None:
        return {**nulls, "reason": "not a git work tree or git failed"}
    status = _run_text(["git", "status", "--porcelain"], cwd)
    branch = _run_text(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd)
    return {
        "commit": commit.strip(),
        "dirty": None if status is None else bool(status.strip()),
        "branch": branch.strip() if branch is not None else None,
    }


def _meminfo() -> dict:
    result: dict = {"MemTotal_kB": None, "MemAvailable_kB": None}
    try:
        text = Path("/proc/meminfo").read_text(encoding="utf-8")
    except OSError:
        return result
    for line in text.splitlines():
        name, _, rest = line.partition(":")
        if name in ("MemTotal", "MemAvailable"):
            parts = rest.split()
            if parts and parts[0].isdigit():
                result[f"{name}_kB"] = int(parts[0])
    return result


def _gpus() -> list[dict] | None:
    if shutil.which("nvidia-smi") is None:
        return None
    out = _run_text(
        [
            "nvidia-smi",
            "--query-gpu=name,driver_version,memory.total",
            "--format=csv,noheader,nounits",
        ]
    )
    if out is None:
        return None
    gpus = []
    for line in out.strip().splitlines():
        cols = [c.strip() for c in line.split(",")]
        if len(cols) == 3:
            gpus.append({"name": cols[0], "driver_version": cols[1], "memory_total_mib": cols[2]})
    return gpus


def hardware_snapshot() -> dict:
    """Platform, CPU count, memory and GPUs. No host name, no user, no CUDA import."""
    snap = {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
        **_meminfo(),
        "gpus": _gpus(),
        "cuda_runtime": None,
    }
    torch_mod = sys.modules.get("torch")
    if torch_mod is not None:
        snap["cuda_runtime"] = getattr(getattr(torch_mod, "version", None), "cuda", None)
    return snap


def software_snapshot() -> dict:
    """Python and package versions via importlib.metadata (nothing is imported)."""
    snap: dict = {"python": platform.python_version()}
    for name in _SNAPSHOT_PACKAGES:
        try:
            snap[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            snap[name] = None
    try:
        import wsi_ai

        snap["wsi_ai"] = getattr(wsi_ai, "__version__", None)
    except ImportError:  # pragma: no cover - the package is importing us
        snap["wsi_ai"] = None
    return snap


# ------------------------------------------------------------------- write
_REDACTED_PATH = "<path>"
_SHORT_OPTION = re.compile(r"-[A-Za-z]")
_DRIVE_ROOT_AT = re.compile(r"[A-Za-z]:[\\/]")
_HOME_FORM_AT = re.compile(r"~[A-Za-z0-9_.-]*(?=[/\\,:=]|$)")
_TOKEN_START_AFTER = "=:,"
_TOKEN_END_CHARS = ",:="


def _identity_names() -> set[str]:
    """Names that identify the operator: a basename equal to one is a user name, not a file."""
    names = {os.environ.get(var, "") for var in ("USER", "LOGNAME", "USERNAME")}
    try:
        names.add(Path.home().name)
    except (RuntimeError, OSError):  # pragma: no cover - no resolvable home directory
        pass
    return {n for n in names if n}


def _token_start(arg: str, i: int) -> int | None:
    """Where a path token that may begin at *i* really starts, or ``None`` if none does."""
    if arg.startswith("\\\\", i) or _DRIVE_ROOT_AT.match(arg, i):
        return i
    if arg.startswith("/", i):
        if arg.startswith("//", i) and i > 0 and arg[i - 1] == ":":
            # ``scheme://host`` is not a filesystem path; ``file:///abs`` carries one.
            if arg[: i - 1].lower().endswith("file") and arg.startswith("///", i):
                return i + 2
            return None
        return i
    if arg.startswith("~", i) and _HOME_FORM_AT.match(arg, i):
        return i
    return None


def _token_end(arg: str, start: int) -> int:
    """End of the path token at *start*: the next ``,``, ``:`` or ``=`` (or the end of *arg*).

    Whitespace does not end a token: an argv element is one value, and a repository that lives
    under a directory with spaces in its name must still reduce as a whole.
    """
    skip = 2 if (_DRIVE_ROOT_AT.match(arg, start) or arg.startswith("\\\\", start)) else 1
    for j in range(start + skip, len(arg)):
        if arg[j] in _TOKEN_END_CHARS:
            return j
    return len(arg)


def _scrub_token(token: str) -> str:
    """One absolute, home or Windows path token -> a repo-relative label, else ``<path>``."""
    try:
        if _DRIVE_ROOT_AT.match(token) or token.startswith("\\\\"):
            label = PureWindowsPath(token).name
        else:
            expanded = os.path.expanduser(token) if token.startswith("~") else token
            if expanded.startswith("~"):  # ``~user`` that did not expand: do not echo the name
                return _REDACTED_PATH
            label = relative_to_repo(Path(expanded))
    except (PathConfigError, ValueError, OSError, RuntimeError):
        return _REDACTED_PATH
    if not label or is_absolute_path_string(label) or label in _identity_names():
        return _REDACTED_PATH
    return label


def _scrub_arg(arg: str) -> str:
    """Reduce every path inside one argv element; total (never raises, never leaks) (D-02, WR-01).

    A path token is found at the start of the element, right after a short-option prefix
    (``-o/abs``), or right after ``=``, ``:`` or ``,`` (``--k=a:/abs``, ``--x=/a,/b``). It is an
    absolute POSIX path, a ``~``/``~user`` home form, a Windows drive root or a UNC path, and is
    replaced by its repository-relative form or, when none exists, its basename. A name that
    equals the operator's user name, or anything that cannot be reduced, becomes ``<path>``.
    """
    try:
        out: list[str] = []
        pos = i = 0
        while i < len(arg):
            at_start = i == 0 or arg[i - 1] in _TOKEN_START_AFTER or (i == 2 and _SHORT_OPTION.fullmatch(arg[:2]))
            start = _token_start(arg, i) if at_start else None
            if start is None:
                i += 1
                continue
            end = _token_end(arg, start)
            out.append(arg[pos:start])
            out.append(_scrub_token(arg[start:end]))
            pos = i = end
        out.append(arg[pos:])
        return "".join(out)
    except Exception:  # noqa: BLE001 - a manifest write must never fail on an odd argv element
        return _REDACTED_PATH


def _command_block() -> dict:
    argv0 = sys.argv[0] if sys.argv else ""
    args = [_scrub_arg(a) for a in sys.argv[1:]]
    return {"cli": Path(argv0).name if argv0 else None, "argv": args}


def _atomic_write(run_path: Path, payload: Mapping) -> Path:
    run_path.mkdir(parents=True, exist_ok=True)
    target = run_path / MANIFEST_FILENAME
    blob = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    fd, tmp = tempfile.mkstemp(dir=run_path, prefix=".run_manifest.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(blob)
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return target


def write_run_manifest(
    run_dir: Path,
    *,
    run_id: str,
    kind: str,
    honesty_level: str,
    config_path: Path | None = None,
    config_sha256: str | None = None,
    data: Mapping,
    split: Mapping | None = None,
    models: Sequence = (),
    encoders: Sequence = (),
    seeds: object = None,
    gpu_lease: object = None,
    test_access: Mapping | None = None,
    deviations: Sequence = (),
    extra: Mapping | None = None,
    status: str = "completed",
) -> Path:
    """Write ``<run_dir>/run_manifest.json`` atomically and return its path."""
    if honesty_level not in HONESTY_LEVELS:
        raise RunManifestError("honesty_level must be one of " + ", ".join(HONESTY_LEVELS))
    if extra:
        collisions = sorted(set(extra) & _CORE_KEYS)
        if collisions:
            raise RunManifestError("extra keys collide with core keys: " + ", ".join(collisions))
    run_path = assert_run_dir_allowed(Path(run_dir))
    proto_path = eval_protocol_path()
    try:
        proto = load_protocol(proto_path, require_frozen=False)
        proto_sha = protocol_file_sha256(proto_path)
    except (OSError, ValueError, TypeError) as exc:
        raise RunManifestError("the evaluation protocol file is missing or invalid") from exc
    access = dict(test_access) if test_access is not None else None
    now = _now_iso()
    payload: dict = {
        "schema": RUN_MANIFEST_SCHEMA,
        "run_id": run_id,
        "kind": kind,
        "status": status,
        "created_at": now,
        "finished_at": now,
        "honesty_level": honesty_level,
        "git": git_state(),
        "command": _command_block(),
        "config": {
            "path": relative_to_repo(Path(config_path)) if config_path is not None else None,
            "sha256": config_sha256,
        },
        "eval_protocol": {
            "path": relative_to_repo(proto_path),
            "sha256": proto_sha,
            "status": proto["status"],
            "protocol_version": proto["protocol_version"],
        },
        "data": dict(data),
        "split": dict(split) if split is not None else None,
        "models": list(models),
        "encoders": list(encoders),
        "seeds": seeds,
        "hardware": hardware_snapshot(),
        "software": software_snapshot(),
        "gpu_lease": gpu_lease,
        "test_access": access,
        "test_access_count": int(access.get("test_access_count", 0)) if access else 0,
        "deviations": list(deviations),
    }
    if extra:
        payload.update(extra)
    assert_no_absolute_paths(payload, where="run_manifest")
    return _atomic_write(run_path, payload)


def load_run_manifest(run_dir: Path) -> dict:
    """Read ``<run_dir>/run_manifest.json``."""
    run_path = assert_run_dir_allowed(Path(run_dir))
    target = run_path / MANIFEST_FILENAME
    try:
        return json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RunManifestError("run_manifest.json is missing or not valid JSON") from exc


_UPDATABLE_CORE_KEYS = frozenset({"status", "finished_at"})


def update_run_manifest(run_dir: Path, **changes: object) -> Path:
    """Merge *changes* into an existing manifest (same guards, atomic, serialised write).

    Only ``status`` and ``finished_at`` among the core keys may change; provenance fields
    (``honesty_level``, ``test_access``, ``eval_protocol`` ...) are immutable after writing.
    """
    forbidden = sorted((set(changes) & _CORE_KEYS) - _UPDATABLE_CORE_KEYS)
    if forbidden:
        raise RunManifestError("cannot update core provenance keys: " + ", ".join(forbidden))
    run_path = assert_run_dir_allowed(Path(run_dir))
    try:
        lock = FileLock(run_path / (MANIFEST_FILENAME + ".lock")).acquire(timeout_s=30)
    except (OSError, LockBusyError) as exc:
        raise RunManifestError("could not lock run_manifest.json for update") from exc
    try:
        payload = load_run_manifest(run_path)
        payload.update(changes)
        assert_no_absolute_paths(payload, where="run_manifest")
        return _atomic_write(run_path, payload)
    finally:
        lock.release()
