"""Vision predict end-to-end benchmark with cached features (Phase 18, D-08 part b, D-09; budget B10).

Question answered: of the wall time of one vision ``predict`` job whose features are already cached, how much is spawn
plus model load (budget B10: at most 50 %)?

What it does, in order:

1. refuses a real run while a test double is on (``active_test_doubles(os.environ)``, R-32; the same definition
   ``doctor`` uses): exit 1, ``error_code: test_doubles_active``, nothing written, no child started;
2. reads the frozen split (``cv-split/1.0`` under ``WSI_SPLITS_DIR``) and keeps only the **development** partition; a
   test-partition slide is never selected, the lowest ``slide_id`` among the eligible dev slides first;
3. selects ``--slides`` development slides whose manifest and feature caches (for every encoder of the model) exist, and
   copies only those manifests and caches into a temporary processed directory, so every job is a result-cache miss (the
   copy has no ``inference/`` directory; it is removed again after each job);
4. starts ``uvicorn`` on a free loopback port with the dispatcher on and temporary jobs, assistant and audit paths, then
   POSTs ``predict`` per slide per run and polls the job every 0.25 s, recording wall time, stage times and peak RSS
   (process tree of the server) and GPU memory;
5. writes ``inference-e2e/1`` through ``wsi_ai.committed_json.write_committed_json`` with role labels
   ``dev_slide_1..n`` only, never slide ids.

``--dry-run`` prints the plan (roles, counts, any active switch names) and writes nothing.

This script initialises no CUDA (it imports no torch): the worker job holds the GPU lease (R-26), and the lease file is
the production ``gpu_lock_path()`` so no other GPU consumer can overlap with the measurement.  The server child gets
``os.environ`` minus every ``WSI_*`` key plus explicit values, a temporary working directory and ``--app-dir
<repo>/src/backend``: no ``.env`` file is read and no inherited switch can turn a double on.

Resources: Phase 17's ``ResourceSampler`` (``experiments/benchmarks/resource_sampler.py``) supplies GPU memory when it is
importable; otherwise ``nvidia-smi`` is polled directly.  RSS is always the ``/proc`` VmRSS sum over the server's process
tree.  A field that cannot be read is ``null`` and listed in ``resources.not_measured`` - never estimated.

Honesty: ``REAL-VERIFIED`` for a real (non-synthetic) model on real slides; a synthetic model can only be used with
``WSI_ALLOW_SYNTHETIC_MODELS``, which is a test double and refuses the run.

Exit codes: 0 written (or dry run); 1 refused or failed; 2 usage error.
"""

from __future__ import annotations

import argparse
import http.client
import importlib.util
import json
import os
import shutil
import signal
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from wsi_ai.committed_json import active_test_doubles, git_state, write_committed_json
from wsi_ai.runtime import paths

SCHEMA = "inference-e2e/1"
DEFAULT_OUT_RELATIVE = Path("experiments") / "benchmarks" / "inference_e2e_v1.json"
DEFAULT_TASK_ID = "tcga_nsclc_luad_lusc"
SPLIT_FILE_NAME = "cv_split_v1.json"
SPLIT_SCHEMA = "cv-split/1.0"
LOOPBACK = "127.0.0.1"
POLL_INTERVAL_S = 0.25
SAMPLE_INTERVAL_S = 0.2
GPU_POLL_EVERY_TICKS = 5
HEALTH_TIMEOUT_S = 120.0
GPU_LEASE_WAIT_S = "10"
STAGE_FIRST_COMPUTE = ("mil_inference", "result_reused", "completed")

EXIT_OK = 0
EXIT_FAILED = 1

HONESTY_REAL = "REAL-VERIFIED"
HONESTY_SYNTHETIC = "SYNTHETIC-TESTED"


class BenchmarkError(RuntimeError):
    """A refusal or failure with a stable error code; the detail never carries an id or a path."""

    def __init__(self, code: str, detail: str, **extra: object) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.extra = extra


@dataclass(frozen=True)
class Selection:
    """One benchmark slide.  The ids stay in memory: output and plans only ever carry the role label."""

    role: str
    slide_id: str = field(repr=False)
    extraction_id: str = field(repr=False)
    feature_ids: tuple[str, ...] = field(repr=False)


# --------------------------------------------------------------------------- partitions and selection
def load_partitions(split_file: Path) -> tuple[set[str], set[str]]:
    """``(development, test)`` slide-id sets of a ``cv-split/1.0`` file.

    Development is every slide of the refit split (train plus inner validation); test is the held-out set.  Refuses an
    unreadable file, a wrong schema or a development set that overlaps the held-out one.
    """
    try:
        document = json.loads(Path(split_file).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BenchmarkError("split_unreadable", f"the frozen split cannot be read ({type(exc).__name__})") from exc
    if not isinstance(document, dict) or document.get("schema") != SPLIT_SCHEMA:
        raise BenchmarkError("split_unreadable", f"the frozen split is not a {SPLIT_SCHEMA} document")
    try:
        refit = document["refit"]
        development = {*refit["train_slide_ids"], *refit["inner_val_slide_ids"]}
        test = set(document["test"]["slide_ids"])
    except (KeyError, TypeError) as exc:
        raise BenchmarkError("split_unreadable", "the frozen split lacks the refit or test slide lists") from exc
    if development & test:
        raise BenchmarkError("split_inconsistent", "the development and held-out partitions overlap")
    return development, test


def model_encoder_ids(models_dir: Path, model_id: str, *, allow_synthetic: bool = False) -> list[str]:
    """Encoder ids of a registered model, in contract order (reads ``checkpoint.json`` only; no torch)."""
    from wsi_ai.models.checkpoint import CheckpointError
    from wsi_ai.models.model_registry import ModelRegistry

    try:
        contract = ModelRegistry(models_dir, allow_synthetic=allow_synthetic).load_contract(model_id)
    except CheckpointError as exc:
        raise BenchmarkError("model_unavailable", "the model is not available in the trusted registry") from exc
    return [str(part["encoder_id"]) for part in (contract.encoders or [])]


def _cache_encoder(manifest: Mapping[str, Any]) -> str | None:
    identity = manifest.get("identity")
    return identity.get("encoder_id") if isinstance(identity, dict) else None


def _cache_extraction(manifest: Mapping[str, Any]) -> str | None:
    source = manifest.get("source_patch_manifest")
    return source.get("extraction_id") if isinstance(source, dict) else None


def select_slides(
    processed_dir: Path, development: set[str], test: set[str], encoder_ids: Sequence[str], count: int
) -> list[Selection]:
    """The *count* development slides with the lowest ids whose manifest and caches cover every encoder.

    A slide in the test partition, or in neither partition, is skipped.  Raises ``not_enough_slides`` when fewer than
    *count* qualify.
    """
    from wsi_ai.features.feature_store import list_feature_caches
    from wsi_ai.imaging.patch_manifest import list_patch_manifests

    selected: list[Selection] = []
    for slide_id in sorted(development - test):
        if len(selected) == count:
            break
        if not (Path(processed_dir) / slide_id).is_dir():
            continue
        caches = list_feature_caches(Path(processed_dir), slide_id)
        for meta in list_patch_manifests(Path(processed_dir), slide_id):
            extraction_id = str(meta["extraction_id"])
            found: list[str] = []
            for encoder_id in encoder_ids:
                match = next(
                    (c for c in caches if _cache_encoder(c) == encoder_id and _cache_extraction(c) == extraction_id), None
                )
                if match is None:
                    break
                found.append(str(match["feature_id"]))
            if encoder_ids and len(found) == len(encoder_ids):
                selected.append(Selection(f"dev_slide_{len(selected) + 1}", slide_id, extraction_id, tuple(found)))
                break
    if len(selected) < count:
        raise BenchmarkError(
            "not_enough_slides",
            f"only {len(selected)} development slide(s) have cached features for every encoder; {count} needed",
        )
    if {s.slide_id for s in selected} & test:  # defence in depth: the filter above already excludes them
        raise BenchmarkError("test_slide_selected", "a held-out slide reached the selection")
    return selected


def copy_selection(selections: Sequence[Selection], source_processed: Path, dest_processed: Path) -> None:
    """Copy only the manifests and feature caches of the selected slides (no ``inference/``: a result-cache miss)."""
    from wsi_ai.features.feature_store import features_root

    for item in selections:
        shutil.copytree(
            Path(source_processed) / item.slide_id / item.extraction_id,
            Path(dest_processed) / item.slide_id / item.extraction_id,
        )
        for feature_id in item.feature_ids:
            shutil.copytree(
                features_root(Path(source_processed), item.slide_id) / feature_id,
                features_root(Path(dest_processed), item.slide_id) / feature_id,
            )


# --------------------------------------------------------------------------- the server child
def build_child_env(
    environ: Mapping[str, str], *, data_dir: Path, processed_dir: Path, models_dir: Path, encoders_dir: Path,
    scratch: Path, gpu_lock: Path,
) -> dict[str, str]:
    """``environ`` minus every ``WSI_*`` key plus explicit values: no inherited switch or path reaches the child."""
    env = {key: value for key, value in environ.items() if not key.startswith("WSI_")}
    env.update({
        "WSI_DATA_DIR": str(data_dir),
        "WSI_PROCESSED_DIR": str(processed_dir),
        "WSI_MODELS_DIR": str(models_dir),
        "WSI_ENCODER_WEIGHTS_DIR": str(encoders_dir),
        "WSI_JOBS_DIR": str(scratch / "jobs"),
        "WSI_ASSISTANT_DIR": str(scratch / "assistant"),
        "WSI_AUDIT_DB": str(scratch / "audit" / "audit.sqlite3"),
        "WSI_GPU_LOCK_PATH": str(gpu_lock),
        "WSI_GPU_LEASE_WAIT_S": GPU_LEASE_WAIT_S,
        "WSI_AI_WORKER_ENABLED": "true",
        "WSI_ALLOW_SYNTHETIC_MODELS": "false",
    })
    return env


def child_argv(port: int, backend_dir: Path) -> list[str]:
    return [
        sys.executable, "-m", "uvicorn", "app.main:app", "--app-dir", str(backend_dir),
        "--host", LOOPBACK, "--port", str(port), "--no-access-log",
    ]


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind((LOOPBACK, 0))
        return int(probe.getsockname()[1])


def _request(port: int, method: str, path: str, body: Mapping[str, Any] | None = None, timeout: float = 30.0):
    connection = http.client.HTTPConnection(LOOPBACK, port, timeout=timeout)
    try:
        payload = None if body is None else json.dumps(body).encode("utf-8")
        headers = {"Content-Type": "application/json"} if payload is not None else {}
        connection.request(method, path, body=payload, headers=headers)
        response = connection.getresponse()
        data = response.read()
        return response.status, (json.loads(data) if data else None)
    finally:
        connection.close()


def wait_until_healthy(port: int, proc: subprocess.Popen[bytes], timeout_s: float = HEALTH_TIMEOUT_S) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise BenchmarkError("server_exited", "the benchmark server process exited before it became healthy")
        try:
            status, _ = _request(port, "GET", "/api/health", timeout=5.0)
            if status == 200:
                return
        except OSError:
            pass
        time.sleep(0.3)
    raise BenchmarkError("server_timeout", "the benchmark server did not become healthy in time")


def stop_child(proc: subprocess.Popen[bytes], grace_s: float = 20.0) -> None:
    """Stop the server and everything it spawned (it runs in its own session, so the process group is ours)."""
    if proc.poll() is None:
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(proc.pid, sig)
            except ProcessLookupError:
                break
            try:
                proc.wait(grace_s)
                break
            except subprocess.TimeoutExpired:
                continue
    try:
        proc.wait(5)
    except subprocess.TimeoutExpired:
        pass


# --------------------------------------------------------------------------- resources
def _tree_pids(root_pid: int, proc_root: Path = Path("/proc")) -> list[int]:
    parent_of: dict[int, int] = {}
    try:
        entries = [name for name in os.listdir(proc_root) if name.isdigit()]
    except OSError:
        return [root_pid]
    for name in entries:
        try:
            text = (proc_root / name / "stat").read_text(encoding="ascii", errors="replace")
            parent_of[int(name)] = int(text.rpartition(")")[2].split()[1])
        except (OSError, ValueError, IndexError):
            continue
    found, frontier = [root_pid], [root_pid]
    while frontier:
        current = frontier.pop()
        for pid, parent in parent_of.items():
            if parent == current and pid not in found:
                found.append(pid)
                frontier.append(pid)
    return found


def _rss_mib(pid: int, proc_root: Path = Path("/proc")) -> float | None:
    try:
        for line in (proc_root / str(pid) / "status").read_text(encoding="ascii", errors="replace").splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024.0
    except (OSError, ValueError, IndexError):
        return None
    return None


def tree_rss_mib(root_pid: int, proc_root: Path = Path("/proc")) -> float | None:
    values = [v for v in (_rss_mib(pid, proc_root) for pid in _tree_pids(root_pid, proc_root)) if v is not None]
    return round(sum(values), 1) if values else None


def nvidia_used_mib() -> int | None:
    """GPU memory in use from one fixed-argv ``nvidia-smi`` call; ``None`` on any failure (never a CUDA context)."""
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10, check=False,
        )
        return int(result.stdout.strip().splitlines()[0]) if result.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def load_resource_sampler() -> Any | None:
    """Phase 17's ``resource_sampler`` module when it can be imported by path, else ``None`` (the fallback applies)."""
    path = Path(__file__).with_name("resource_sampler.py")
    if not path.is_file():
        return None
    try:
        spec = importlib.util.spec_from_file_location("resource_sampler_for_inference_e2e", path)
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        return module if hasattr(module, "ResourceSampler") else None
    except Exception:  # noqa: BLE001 - any import failure means "use the fallback", recorded in resources.sampler
        sys.modules.pop("resource_sampler_for_inference_e2e", None)
        return None


class ResourceTracker:
    """Peak RSS (server process tree) and GPU memory over one job; use as a context manager, then :meth:`result`."""

    def __init__(self, root_pid: int, trace_path: Path, sampler_module: Any | None) -> None:
        self._pid = root_pid
        self._trace = Path(trace_path)
        self._module = sampler_module
        self._sampler: Any = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._rss_peak: float | None = None
        self._gpu_values: list[int] = []

    def __enter__(self) -> ResourceTracker:
        if self._module is not None:
            self._sampler = self._module.ResourceSampler(self._trace, interval_ms=int(SAMPLE_INTERVAL_S * 1000),
                                                         worker_pid=self._pid)
            self._sampler.__enter__()
        self._thread = threading.Thread(target=self._run, name="e2e-resource-tracker", daemon=True)
        self._thread.start()
        return self

    def _run(self) -> None:
        tick = 0
        while True:
            rss = tree_rss_mib(self._pid)
            if rss is not None:
                self._rss_peak = rss if self._rss_peak is None else max(self._rss_peak, rss)
            if self._module is None and tick % GPU_POLL_EVERY_TICKS == 0:
                used = nvidia_used_mib()
                if used is not None:
                    self._gpu_values.append(used)
            tick += 1
            if self._stop.wait(SAMPLE_INTERVAL_S):
                return

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=10)
        if self._sampler is not None:
            self._sampler.__exit__(None, None, None)
            self._gpu_values = _gpu_column(self._trace)

    def result(self) -> dict[str, float | int | None]:
        return {
            "peak_rss_mib": self._rss_peak,
            "vram_used_before_mib": self._gpu_values[0] if self._gpu_values else None,
            "vram_used_peak_mib": max(self._gpu_values) if self._gpu_values else None,
        }


def _gpu_column(trace: Path) -> list[int]:
    import csv

    values: list[int] = []
    try:
        with Path(trace).open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                cell = (row.get("gpu_mem_mib") or "").strip()
                if cell:
                    values.append(int(float(cell)))
    except (OSError, ValueError):
        return []
    return values


# --------------------------------------------------------------------------- job observation
def stage_times(observations: Sequence[tuple[float, str]], end: float) -> dict[str, float]:
    """Seconds spent per stage from ``(elapsed_s, stage)`` polls: a stage lasts until the next stage is first seen.

    Resolution is the poll interval; a stage that is never observed is absent.
    """
    firsts: list[tuple[float, str]] = []
    for elapsed, stage in observations:
        if not firsts or firsts[-1][1] != stage:
            firsts.append((elapsed, stage))
    durations: dict[str, float] = {}
    for index, (started, stage) in enumerate(firsts):
        finished = firsts[index + 1][0] if index + 1 < len(firsts) else end
        durations[stage] = round(durations.get(stage, 0.0) + (finished - started), 3)
    return durations


def spawn_load_seconds(observations: Sequence[tuple[float, str]]) -> float | None:
    """Seconds from the POST to the first compute stage (queue, spawn, imports, lease, model load); ``None`` if unseen."""
    for elapsed, stage in observations:
        if stage in STAGE_FIRST_COMPUTE:
            return round(elapsed, 3)
    return None


def run_job(port: int, selection: Selection, model_id: str, *, timeout_s: float,
            clock: Callable[[], float] = time.monotonic) -> dict[str, Any]:
    """POST predict for one slide and poll the job to the end; returns wall time, stage times and observations."""
    started = clock()
    status, body = _request(port, "POST", f"/api/slides/{selection.slide_id}/predict",
                            {"extraction_id": selection.extraction_id, "model_id": model_id})
    if status == 200:
        raise BenchmarkError("result_cache_hit", "predict answered from a stored result; the cache miss was not forced")
    if status != 202 or not isinstance(body, dict) or not body.get("job"):
        raise BenchmarkError("predict_refused", f"predict answered HTTP {status}")
    job_id = body["job"]["job_id"]
    observations: list[tuple[float, str]] = []
    while True:
        elapsed = clock() - started
        if elapsed > timeout_s:
            raise BenchmarkError("job_timeout", "the predict job did not finish in time")
        job_status, job = _request(port, "GET", f"/api/jobs/{job_id}")
        if job_status != 200 or not isinstance(job, dict):
            raise BenchmarkError("job_unreadable", f"job status answered HTTP {job_status}")
        observations.append((elapsed, str(job.get("stage") or job.get("status"))))
        if job["status"] == "failed":
            raise BenchmarkError("job_failed", "the predict job failed", job_error_code=job.get("error_code"))
        if job["status"] == "completed":
            end = clock() - started
            return {"wall_s": round(end, 3), "stage_s": stage_times(observations, end),
                    "spawn_load_s": spawn_load_seconds(observations)}
        time.sleep(POLL_INTERVAL_S)


# --------------------------------------------------------------------------- output
def _stats(values: Sequence[float]) -> dict[str, float] | None:
    if not values:
        return None
    return {"median": round(statistics.median(values), 3), "min": round(min(values), 3), "max": round(max(values), 3)}


def summarize(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The pointer-friendly block ``perf_triage`` reads for B10."""
    walls = [float(row["wall_s"]) for row in rows]
    observed = [row for row in rows if row.get("spawn_load_s") is not None]
    summary: dict[str, Any] = {"jobs": len(rows), "jobs_with_stage_observed": len(observed), "wall_s": _stats(walls)}
    if observed:
        spawn = sum(float(row["spawn_load_s"]) for row in observed)
        wall = sum(float(row["wall_s"]) for row in observed)
        summary["spawn_load_s"] = _stats([float(row["spawn_load_s"]) for row in observed])
        summary["spawn_load_share_pct"] = round(100.0 * spawn / wall, 1) if wall > 0 else None
    rss = [row["peak_rss_mib"] for row in rows if row.get("peak_rss_mib") is not None]
    vram = [row["vram_used_peak_mib"] for row in rows if row.get("vram_used_peak_mib") is not None]
    summary["peak_rss_mib"] = max(rss) if rss else None
    summary["vram_used_peak_mib"] = max(vram) if vram else None
    return summary


def honesty_for(*, synthetic_model: bool) -> str:
    return HONESTY_SYNTHETIC if synthetic_model else HONESTY_REAL


def build_payload(rows: list[dict[str, Any]], *, slides: int, runs: int, honesty: str, sampler_name: str,
                  repo_root: Path) -> dict[str, Any]:
    state = git_state(repo_root)
    not_measured = sorted({
        name for name in ("peak_rss_mib", "vram_used_peak_mib") if all(row.get(name) is None for row in rows)
    })
    return {
        "schema": SCHEMA,
        "schema_version": SCHEMA,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "commit": state.commit,
        "dirty": state.dirty,
        "honesty_level": honesty,
        "plan": {
            "slides": slides, "runs": runs, "partition": "development",
            "result_cache": "miss forced: manifests and feature caches copied to a temporary processed directory, "
                            "inference directory removed after each job",
            "dispatcher": "on", "poll_interval_s": POLL_INTERVAL_S,
        },
        "resources": {"sampler": sampler_name, "not_measured": not_measured},
        "rows": rows,
        "summary": summarize(rows),
    }


def plan_text(selections: Sequence[Selection], *, runs: int, doubles: Sequence[str], sampler_name: str) -> dict[str, Any]:
    """The dry-run plan: role labels and counts only, never an id."""
    return {
        "mode": "dry-run",
        "partition": "development",
        "slides": [item.role for item in selections],
        "encoders_per_slide": [len(item.feature_ids) for item in selections],
        "runs": runs,
        "jobs": runs * len(selections),
        "dispatcher": "on",
        "result_cache": "miss forced",
        "resource_sampler": sampler_name,
        "active_test_doubles": list(doubles),
        "writes": "nothing",
    }


# --------------------------------------------------------------------------- CLI
def _fail(code: str, detail: str, **extra: object) -> int:
    print(json.dumps({"error_code": code, "detail": detail, **extra}), file=sys.stderr)
    return EXIT_FAILED


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model-id", required=True, help="the registered model (release.deployed_model_id)")
    parser.add_argument("--slides", type=int, default=3, help="development slides to use (default 3)")
    parser.add_argument("--runs", type=int, default=3, help="jobs per slide (default 3)")
    parser.add_argument("--out", type=Path, default=None,
                        help="output JSON (default experiments/benchmarks/inference_e2e_v1.json under the repo root)")
    parser.add_argument("--dry-run", action="store_true", help="print the plan and write nothing")
    parser.add_argument("--task-id", default=DEFAULT_TASK_ID, help="task whose frozen split is read")
    parser.add_argument("--split-file", type=Path, default=None,
                        help="frozen cv-split/1.0 file (default <WSI_SPLITS_DIR>/<task-id>/cv_split_v1.json)")
    parser.add_argument("--job-timeout-s", type=float, default=1800.0, help="per-job timeout (default 1800)")
    return parser


def _run_real(args: argparse.Namespace, selections: list[Selection], source_processed: Path, repo_root: Path,
              sampler_module: Any | None, out: Path) -> None:
    scratch = Path(tempfile.mkdtemp(prefix="wsi-bench-e2e-"))
    proc: subprocess.Popen[bytes] | None = None
    try:
        dest_processed = scratch / "processed"
        dest_processed.mkdir()
        copy_selection(selections, source_processed, dest_processed)
        for name in ("jobs", "assistant", "audit"):
            (scratch / name).mkdir()
        env = build_child_env(
            os.environ, data_dir=paths.raw_data_dir(), processed_dir=dest_processed, models_dir=paths.models_dir(),
            encoders_dir=paths.encoder_weights_dir(), scratch=scratch, gpu_lock=paths.gpu_lock_path(),
        )
        port = free_port()
        proc = subprocess.Popen(
            child_argv(port, repo_root / "src" / "backend"), cwd=str(scratch), env=env, start_new_session=True,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        wait_until_healthy(port, proc)
        rows: list[dict[str, Any]] = []
        for run in range(1, args.runs + 1):
            for item in selections:
                trace = scratch / f"trace_{run}_{item.role}.csv"
                with ResourceTracker(proc.pid, trace, sampler_module) as tracker:
                    record = run_job(port, item, args.model_id, timeout_s=args.job_timeout_s)
                shutil.rmtree(dest_processed / item.slide_id / "inference", ignore_errors=True)  # next job: cache miss
                rows.append({"run": run, "role": item.role, **record, **tracker.result()})
        sampler_name = "resource_sampler" if sampler_module is not None else "proc_nvidia_smi"
        payload = build_payload(rows, slides=len(selections), runs=args.runs, honesty=honesty_for(synthetic_model=False),
                                sampler_name=sampler_name, repo_root=repo_root)
        write_committed_json(out, payload)
    finally:
        if proc is not None:
            stop_child(proc)
        shutil.rmtree(scratch, ignore_errors=True)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.slides < 1 or args.runs < 1:
        build_parser().error("--slides and --runs must be at least 1")
    doubles = active_test_doubles(os.environ)
    if doubles and not args.dry_run:
        return _fail("test_doubles_active", "a real run is refused while a test double is on; use --dry-run",
                     switches=doubles)
    try:
        repo_root = paths.repo_root()
        out = Path(args.out) if args.out is not None else repo_root / DEFAULT_OUT_RELATIVE
        split_file = args.split_file or paths.splits_dir() / args.task_id / SPLIT_FILE_NAME
        development, test = load_partitions(Path(split_file))
        source_processed = paths.processed_dir()
        encoder_ids = model_encoder_ids(paths.models_dir(), args.model_id)
        selections = select_slides(source_processed, development, test, encoder_ids, args.slides)
        sampler_module = load_resource_sampler()
        sampler_name = "resource_sampler" if sampler_module is not None else "proc_nvidia_smi"
        if args.dry_run:
            print(json.dumps(plan_text(selections, runs=args.runs, doubles=doubles, sampler_name=sampler_name)))
            return EXIT_OK
        _run_real(args, selections, source_processed, repo_root, sampler_module, out)
    except BenchmarkError as exc:
        return _fail(exc.code, exc.detail, **exc.extra)
    except paths.PathConfigError as exc:
        return _fail("path_config", str(exc))
    except (ValueError, OSError) as exc:
        return _fail("failed", type(exc).__name__)
    print(json.dumps({"written": True, "jobs": args.runs * args.slides}))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
