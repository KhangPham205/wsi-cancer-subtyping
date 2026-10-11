"""Shared, torch-free helpers for the Phase 4 feasibility spikes.

Not product code: nothing under ``src/`` imports this module (D-17). It is
stdlib + numpy only and must never import torch, so any spike (or test) can use
it before the GPU is touched.

It provides

* the ``spike-result/1.0`` envelope (D-18): ``make_envelope`` / ``validate_envelope``;
* the committed-JSON privacy rules (D-04, R-28 patterns, R-43): ``sanitize``;
* leak-safe path resolution and confinement (D-17): ``repo_root``, ``raw_dir``,
  ``resolve_cli_path`` ...;
* atomic, sanitized result writing: ``write_result``;
* host / resource measurement helpers (D-20): ``host_snapshot``,
  ``ResourceSampler`` ...

Resolved absolute paths are printed to stdout by the callers for the operator
and are never written into committed JSON.
"""

from __future__ import annotations

import getpass
import importlib.metadata
import json
import os
import platform
import re
import socket
import subprocess
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

import numpy as np

# --------------------------------------------------------------------------- constants
SPIKE_RESULT_SCHEMA = "spike-result/1.0"
HONESTY_LEVELS = ("REAL-VERIFIED", "BLOCKED")  # ordered strongest -> weakest
ENVELOPE_KEYS = (
    "schema",
    "spike_id",
    "name",
    "honesty_level",
    "measured_at",
    "git",
    "host",
    "software",
    "conditions",
    "results",
    "decision",
    "unverified",
    "notes",
)
DECISION_KEYS = ("verdict", "reasons", "recommended", "adr")

_ADR_RE = re.compile(r"^ADR-\d+$")
_LOCAL_NAME_RE = re.compile(r"^[a-z0-9_]+$")
_EVIDENCE_RE = re.compile(r"^experiments/benchmarks/([A-Za-z0-9_.-]+\.json)#(/.*)$")
_WSI_DIR_VARS = ("WSI_DATA_DIR", "WSI_PROCESSED_DIR", "WSI_ENCODER_WEIGHTS_DIR")


class SpikePathError(ValueError):
    """A path argument or WSI_* value violates the spike path rules (exit code 2)."""


class SanitizeError(ValueError):
    """A value violates the D-04 committed-JSON rules.

    ``pointer`` is the RFC 6901 JSON pointer of the offending value (of its
    parent for a bad key) and ``kind`` the rule that fired. The message never
    carries the matched text.
    """

    def __init__(self, pointer: str, kind: str) -> None:
        self.pointer = pointer
        self.kind = kind
        super().__init__(f"{kind} rule violated at JSON pointer {pointer or '(root)'}")


# --------------------------------------------------------------------------- sanitize patterns
PATH_LIKE = re.compile(
    r"""
    ^/(?!api/(?!.*\.\.)[A-Za-z0-9_./{}-]*$)   # leading slash, except /api/... endpoint names
    | ^[A-Za-z]:[\\/]                          # Windows drive root
    | ^\\\\                                    # UNC share
    | ^~/ | ^file://                           # home-relative and file URLs
    | ^data/                                   # repo data/-relative path
    | tcga_nsclc/ | /home/ | /media/ | /Users/
    | \.(?:svs|tif|tiff|csv|h5|pt|safetensors|part)(?![A-Za-z0-9_])   # artifact file tokens
    """,
    re.VERBOSE | re.IGNORECASE,
)
TCGA_BARCODE = re.compile(r"TCGA-[0-9A-Z]{2}-[0-9A-Z]{4}")
GDC_UUID = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE
)
URL = re.compile(r"\bhttps?://", re.IGNORECASE)
INTERNAL_ID = re.compile(r"\b(?:slide|inf|job|ext|feat)_[0-9a-f]{16}\b")

_TOKEN_CHARS = r"A-Za-z0-9_-"


def _identity_patterns() -> list[tuple[str, re.Pattern[str]]]:
    """Whole-token patterns for the host name and the user name (>= 4 chars)."""
    found: list[tuple[str, re.Pattern[str]]] = []
    candidates: list[tuple[str, Any]] = [("host_name", socket.gethostname), ("user_name", getpass.getuser)]
    for kind, getter in candidates:
        try:
            value = str(getter())
        except Exception:  # pragma: no cover - exotic environments without a user entry
            continue
        if len(value) >= 4:
            found.append(
                (
                    kind,
                    re.compile(
                        rf"(?<![{_TOKEN_CHARS}]){re.escape(value)}(?![{_TOKEN_CHARS}])",
                        re.IGNORECASE,
                    ),
                )
            )
    return found


def _pointer_join(pointer: str, token: Any) -> str:
    return pointer + "/" + str(token).replace("~", "~0").replace("/", "~1")


def _check_text(text: str, *, forbid_internal_ids: bool, identities) -> str | None:
    """Return the rule kind violated by ``text`` or None."""
    if PATH_LIKE.search(text):
        return "path"
    if TCGA_BARCODE.search(text):
        return "tcga_barcode"
    if GDC_UUID.search(text):
        return "gdc_uuid"
    if URL.search(text):
        return "url"
    if forbid_internal_ids and INTERNAL_ID.search(text):
        return "internal_id"
    for kind, pattern in identities:
        if pattern.search(text):
            return kind
    return None


def sanitize(obj: Any, *, forbid_internal_ids: bool = False) -> Any:
    """Check ``obj`` (keys and values, recursively) against the D-04 rules.

    Returns ``obj`` unchanged, or raises :class:`SanitizeError` on the first
    finding. ``forbid_internal_ids=True`` additionally rejects the opaque
    ``slide_/ext_/feat_/inf_/job_`` IDs (R-43); ``write_result`` uses it so that
    committed spike JSON carries role labels only.
    """
    identities = _identity_patterns()

    def walk(value: Any, pointer: str) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                kind = _check_text(str(key), forbid_internal_ids=forbid_internal_ids, identities=identities)
                if kind is not None:
                    # Report the parent: the pointer of a bad key would contain the key.
                    raise SanitizeError(pointer, f"{kind}:key")
                walk(item, _pointer_join(pointer, key))
        elif isinstance(value, (list, tuple)):
            for index, item in enumerate(value):
                walk(item, _pointer_join(pointer, index))
        elif isinstance(value, str):
            kind = _check_text(value, forbid_internal_ids=forbid_internal_ids, identities=identities)
            if kind is not None:
                raise SanitizeError(pointer, kind)
        elif value is None or isinstance(value, (bool, int, float)):
            return
        else:
            raise SanitizeError(pointer, "type")

    walk(obj, "")
    return obj


# --------------------------------------------------------------------------- paths
def repo_root() -> Path:
    """Repository root, derived from this file (independent of the CWD)."""
    return Path(__file__).resolve().parents[2]


def _env_dir(name: str, default: Path) -> Path:
    value = os.environ.get(name)
    if not value:
        return default
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise SpikePathError(
            f"{name} must be an absolute path (the backend would resolve a relative value "
            "against its own working directory)"
        )
    return path


def raw_dir() -> Path:
    return _env_dir("WSI_DATA_DIR", repo_root() / "data" / "raw")


def processed_dir() -> Path:
    return _env_dir("WSI_PROCESSED_DIR", repo_root() / "data" / "processed")


def encoder_weights_dir() -> Path:
    return _env_dir("WSI_ENCODER_WEIGHTS_DIR", repo_root() / "data" / "models" / "encoders")


def spike_local_dir(name: str) -> Path:
    """Git-ignored local working directory ``<repo>/data/spikes/<name>``."""
    if not _LOCAL_NAME_RE.match(name):
        raise SpikePathError("spike local directory names must match ^[a-z0-9_]+$")
    return repo_root() / "data" / "spikes" / name


def benchmarks_dir() -> Path:
    return repo_root() / "experiments" / "benchmarks"


def _resolve_against_repo(value: str | os.PathLike[str]) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = repo_root() / path
    return path.resolve()


def _inside(path: Path, root: Path) -> bool:
    return path.is_relative_to(root.resolve())


def resolve_cli_path(value: str | os.PathLike[str], *, kind: str) -> Path:
    """Resolve and confine an operator-supplied path (D-17).

    ``kind="benchmark_out"``: must end in ``.json`` and lie inside
    ``benchmarks_dir()``. ``kind="local_artifact"``: must lie inside
    ``<repo>/data`` or an absolute ``WSI_*`` directory. Relative values resolve
    against ``repo_root()``, never the CWD. Violations raise ``SpikePathError``.
    """
    path = _resolve_against_repo(value)
    if kind == "benchmark_out":
        if path.suffix != ".json":
            raise SpikePathError("benchmark output must be a .json file")
        if not _inside(path, benchmarks_dir()):
            raise SpikePathError("benchmark output must lie inside experiments/benchmarks")
        return path
    if kind == "local_artifact":
        roots = [repo_root() / "data"]
        for var in _WSI_DIR_VARS:
            if os.environ.get(var):
                roots.append(_env_dir(var, repo_root()))
        if not any(_inside(path, root) for root in roots):
            raise SpikePathError("local artifact must lie inside data/ or a WSI_* directory")
        return path
    raise ValueError(f"unknown path kind: {kind!r}")


# --------------------------------------------------------------------------- host and resources
def _run(cmd: Sequence[str], timeout: float = 10.0) -> str | None:
    try:
        proc = subprocess.run(list(cmd), capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout


def _nvidia_smi(query: str) -> list[list[str]] | None:
    out = _run(["nvidia-smi", f"--query-gpu={query}", "--format=csv,noheader,nounits"])
    if out is None:
        return None
    rows = [[cell.strip() for cell in line.split(",")] for line in out.splitlines() if line.strip()]
    return rows or None


def gpu_used_mib() -> int | None:
    rows = _nvidia_smi("memory.used")
    try:
        return int(float(rows[0][0])) if rows else None
    except ValueError:
        return None


def meminfo() -> dict[str, int]:
    """``/proc/meminfo`` as ``{key: bytes}`` (kB values converted)."""
    info: dict[str, int] = {}
    try:
        text = Path("/proc/meminfo").read_text()
    except OSError:
        return info
    for line in text.splitlines():
        key, _, rest = line.partition(":")
        parts = rest.split()
        if not parts or not parts[0].isdigit():
            continue
        info[key.strip()] = int(parts[0]) * (1024 if len(parts) > 1 and parts[1] == "kB" else 1)
    return info


def vmstat_pswpout() -> int | None:
    try:
        for line in Path("/proc/vmstat").read_text().splitlines():
            if line.startswith("pswpout "):
                return int(line.split()[1])
    except (OSError, ValueError):
        return None
    return None


def ollama_process_rss() -> dict[str, int]:
    """Sum VmRSS / RssAnon / RssFile (bytes) over processes whose comm starts with "ollama"."""
    totals = {"vm": 0, "anon": 0, "file": 0}
    fields = {"VmRSS": "vm", "RssAnon": "anon", "RssFile": "file"}
    try:
        entries = [p for p in Path("/proc").iterdir() if p.name.isdigit()]
    except OSError:
        return totals
    for proc_dir in entries:
        try:
            if not (proc_dir / "comm").read_text().strip().startswith("ollama"):
                continue
            for line in (proc_dir / "status").read_text().splitlines():
                key, _, rest = line.partition(":")
                if key in fields:
                    parts = rest.split()
                    if parts and parts[0].isdigit():
                        totals[fields[key]] += int(parts[0]) * 1024
        except OSError:
            continue  # process exited while scanning
    return totals


def _cpu_model() -> str | None:
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                return line.partition(":")[2].strip()
    except OSError:
        return None
    return None


def host_snapshot() -> dict[str, Any]:
    """Hardware/OS description for the envelope. Never host name, user or home."""
    gpu = _nvidia_smi("name,memory.total,driver_version")
    gpu_name = gpu_total = driver = None
    if gpu and len(gpu[0]) >= 3:
        gpu_name = gpu[0][0]
        try:
            gpu_total = int(float(gpu[0][1]))
        except ValueError:
            gpu_total = None
        driver = gpu[0][2]
    return {
        "platform": platform.platform(),
        "cpu_model": _cpu_model(),
        "logical_cpus": os.cpu_count(),
        "ram_total_bytes": meminfo().get("MemTotal"),
        "gpu_name": gpu_name,
        "gpu_total_mib": gpu_total,
        "nvidia_driver": driver,
    }


def git_info(repo: Path | str | None = None) -> dict[str, Any]:
    repo_path = str(repo if repo is not None else repo_root())
    commit = _run(["git", "-C", repo_path, "rev-parse", "HEAD"])
    status = _run(["git", "-C", repo_path, "status", "--porcelain"])
    return {
        "commit": commit.strip() if commit else None,
        "dirty": bool(status.strip()) if status is not None else None,
    }


def package_versions(names: Iterable[str]) -> dict[str, str | None]:
    versions: dict[str, str | None] = {}
    for name in names:
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    return versions


class ResourceSampler:
    """Context manager sampling memory, GPU, swap-out and Ollama RSS in a daemon thread.

    After exit: ``mem_available_min_bytes``, ``gpu_used_mib_peak``,
    ``pswpout_delta`` and ``ollama_rss_peak`` (``{vm, anon, file}`` peaks, bytes).
    """

    def __init__(self, interval_s: float = 0.5) -> None:
        self.interval_s = interval_s
        self.mem_available_min_bytes: int | None = None
        self.gpu_used_mib_peak: int | None = None
        self.pswpout_delta: int | None = None
        self.ollama_rss_peak: dict[str, int] = {"vm": 0, "anon": 0, "file": 0}
        self._pswpout_base: int | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _sample(self) -> None:
        avail = meminfo().get("MemAvailable")
        if avail is not None and (self.mem_available_min_bytes is None or avail < self.mem_available_min_bytes):
            self.mem_available_min_bytes = avail
        gpu = gpu_used_mib()
        if gpu is not None and (self.gpu_used_mib_peak is None or gpu > self.gpu_used_mib_peak):
            self.gpu_used_mib_peak = gpu
        pswpout = vmstat_pswpout()
        if pswpout is not None and self._pswpout_base is not None:
            self.pswpout_delta = pswpout - self._pswpout_base
        for key, value in ollama_process_rss().items():
            if value > self.ollama_rss_peak[key]:
                self.ollama_rss_peak[key] = value

    def _loop(self) -> None:
        while not self._stop.wait(self.interval_s):
            self._sample()

    def __enter__(self) -> "ResourceSampler":
        self._pswpout_base = vmstat_pswpout()
        self._sample()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc_info: Any) -> bool:
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
        self._sample()
        return False


# --------------------------------------------------------------------------- statistics
def percentiles(xs: Sequence[float], qs: Sequence[float] = (50, 95)) -> dict[str, float]:
    """Linear-interpolation percentiles keyed ``p50``, ``p95`` ... (ValueError when empty)."""
    arr = np.asarray(list(xs), dtype=np.float64)
    if arr.size == 0:
        raise ValueError("percentiles() of an empty sequence")
    return {f"p{q:g}": float(np.percentile(arr, q)) for q in qs}


def cosine_stats(a: Any, b: Any) -> dict[str, float | int]:
    """Row-wise cosine similarity between two equally shaped arrays (float64)."""
    x = np.atleast_2d(np.asarray(a, dtype=np.float64))
    y = np.atleast_2d(np.asarray(b, dtype=np.float64))
    if x.shape != y.shape:
        raise ValueError(f"shape mismatch: {x.shape} vs {y.shape}")
    if x.size == 0:
        raise ValueError("cosine_stats() of empty input")
    nx, ny = np.linalg.norm(x, axis=1), np.linalg.norm(y, axis=1)
    if np.any(nx == 0) or np.any(ny == 0):
        raise ValueError("cosine_stats() needs non-zero rows")
    cos = np.clip(np.einsum("ij,ij->i", x, y) / (nx * ny), -1.0, 1.0)
    return {
        "n": int(cos.shape[0]),
        "min": float(cos.min()),
        "p01": float(np.percentile(cos, 1)),
        "mean": float(cos.mean()),
    }


def weakest_honesty(levels: Iterable[str]) -> str:
    """Weakest of the given honesty levels (REAL-VERIFIED when none are given)."""
    weakest = 0
    for level in levels:
        if level not in HONESTY_LEVELS:
            raise ValueError(f"unknown honesty level: {level!r}")
        weakest = max(weakest, HONESTY_LEVELS.index(level))
    return HONESTY_LEVELS[weakest]


# --------------------------------------------------------------------------- evidence pointers
def resolve_evidence_pointer(ref: str, *, repo: Path | str | None = None) -> Any:
    """Return the value at ``experiments/benchmarks/<name>.json#/<json-pointer>``.

    Any other form, a missing file or a missing key raises ``ValueError``.
    """
    match = _EVIDENCE_RE.match(ref)
    if match is None:
        raise ValueError("evidence pointer must be experiments/benchmarks/<name>.json#/<json-pointer>")
    base = Path(repo) if repo is not None else repo_root()
    file_path = base / "experiments" / "benchmarks" / match.group(1)
    try:
        node: Any = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"evidence file unreadable: experiments/benchmarks/{match.group(1)}") from exc
    for raw in match.group(2).split("/")[1:]:
        token = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict) and token in node:
            node = node[token]
        elif isinstance(node, list) and token.isdigit() and int(token) < len(node):
            node = node[int(token)]
        else:
            raise ValueError(f"evidence pointer target missing: {ref}")
    return node


# --------------------------------------------------------------------------- envelope
def _find_honesty(node: Any) -> list[str]:
    found: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "honesty_level" and isinstance(value, str):
                found.append(value)
            else:
                found.extend(_find_honesty(value))
    elif isinstance(node, (list, tuple)):
        for item in node:
            found.extend(_find_honesty(item))
    return found


def validate_envelope(env: dict[str, Any]) -> None:
    """Check a ``spike-result/1.0`` envelope; raises ``ValueError``."""
    missing = [key for key in ENVELOPE_KEYS if key not in env]
    if missing:
        raise ValueError(f"envelope is missing keys: {', '.join(missing)}")
    if env["schema"] != SPIKE_RESULT_SCHEMA:
        raise ValueError(f"unsupported schema: {env['schema']!r}")
    if env["honesty_level"] not in HONESTY_LEVELS:
        raise ValueError(f"unknown honesty_level: {env['honesty_level']!r}")
    if env["honesty_level"] == "BLOCKED" and not env.get("blocked_reason"):
        raise ValueError("honesty_level BLOCKED requires a blocked_reason")
    decision = env["decision"]
    if not isinstance(decision, dict):
        raise ValueError("decision must be an object")
    missing = [key for key in DECISION_KEYS if key not in decision]
    if missing:
        raise ValueError(f"decision is missing keys: {', '.join(missing)}")
    if not isinstance(decision["verdict"], str) or not decision["verdict"].strip():
        raise ValueError("decision.verdict must be a non-empty string")
    if not isinstance(decision["adr"], str) or not _ADR_RE.match(decision["adr"]):
        raise ValueError("decision.adr must look like ADR-<n>")


def conditions_snapshot(
    *,
    gpu_probe: Callable[[], int | None] | None = None,
    mem_probe: Callable[[], dict[str, int]] | None = None,
) -> dict[str, int | None]:
    """Machine state right now, for ``conditions.*_before`` (D-18).

    A spike calls this at the START of its run, before it unloads, loads or
    measures anything, and passes the result to :func:`make_envelope` as
    ``start_snapshot``. ``make_envelope`` itself runs after the measurement, so
    it must never sample these values. The probes default to :func:`gpu_used_mib`
    and :func:`meminfo` and exist so that tests can substitute fixed readings.
    """
    info = (mem_probe or meminfo)()
    swap_used = None
    if "SwapTotal" in info and "SwapFree" in info:
        swap_used = info["SwapTotal"] - info["SwapFree"]
    return {
        "gpu_used_mib_before": (gpu_probe or gpu_used_mib)(),
        "mem_available_bytes_before": info.get("MemAvailable"),
        "swap_used_bytes_before": swap_used,
    }


def make_envelope(
    *,
    spike_id: str,
    name: str,
    results: Any,
    decision: dict[str, Any],
    honesty_level: str | None = None,
    blocked_reason: str | None = None,
    conditions: dict[str, Any] | None = None,
    start_snapshot: dict[str, Any] | None = None,
    packages: Iterable[str] = (),
    ollama_version: str | None = None,
    unverified: Iterable[str] = (),
    notes: Iterable[str] = (),
) -> dict[str, Any]:
    """Build the D-18 ``spike-result/1.0`` envelope (validated).

    ``start_snapshot`` is the :func:`conditions_snapshot` taken before the
    measurement. Nothing is sampled here: this runs after the measurement, so a
    ``*_before`` value read now would be a post-run value. Without a snapshot
    the three ``*_before`` fields are null (unknown).
    """
    level = honesty_level or weakest_honesty(_find_honesty(results))
    default_conditions: dict[str, Any] = {
        "gpu_used_mib_before": None,
        "mem_available_bytes_before": None,
        "swap_used_bytes_before": None,
        "notes": [],
    }
    default_conditions.update(start_snapshot or {})
    software: dict[str, Any] = {
        "python": platform.python_version(),
        "packages": package_versions(packages),
    }
    if ollama_version is not None:
        software["ollama_version"] = ollama_version
    env: dict[str, Any] = {
        "schema": SPIKE_RESULT_SCHEMA,
        "spike_id": spike_id,
        "name": name,
        "honesty_level": level,
        "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git": git_info(repo_root()),
        "host": host_snapshot(),
        "software": software,
        "conditions": {**default_conditions, **(conditions or {})},
        "results": results,
        "decision": decision,
        "unverified": list(unverified),
        "notes": list(notes),
    }
    if blocked_reason is not None:
        env["blocked_reason"] = blocked_reason
    validate_envelope(env)
    return env


def write_result(path: str | os.PathLike[str], env: dict[str, Any], *, allowed_root: Path | None = None) -> Path:
    """Validate, sanitize and atomically write a spike result; returns the resolved path.

    Order: confinement check -> envelope check -> ``sanitize(forbid_internal_ids=True)``
    (R-43) -> sorted, indented JSON into ``<name>.tmp-<uuid8>`` in the same
    directory -> flush + fsync -> ``os.replace``. Nothing is written when a check
    fails, and the tmp file is removed on any error. The caller prints the
    returned path to stdout; it is never written into the JSON.
    """
    root = (allowed_root if allowed_root is not None else benchmarks_dir()).resolve()
    target = _resolve_against_repo(path)
    if not _inside(target, root):
        raise SpikePathError("result path must lie inside the allowed output directory")
    if env.get("schema") == SPIKE_RESULT_SCHEMA:
        validate_envelope(env)
    sanitize(env, forbid_internal_ids=True)
    payload = json.dumps(env, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f"{target.name}.tmp-{uuid.uuid4().hex[:8]}")
    try:
        with open(tmp, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, target)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return target
