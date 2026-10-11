"""RUN-01 live check: the GPU lease arbitrates a REAL loaded Ollama model (D-47, plan 05-11).

Two consumers are exercised while an Ollama model is resident in VRAM:

* ``worker_feature_extraction`` - the analysis worker runs a ``feature_extraction`` job on ``cuda``;
* ``cli_train_mil`` - ``experiments/train_mil.py --gpu-lease on`` trains on ``cuda``.

Pass rule per scenario: it completed on ``cuda:*`` and the model is gone from ``/api/ps``, or it
stopped with ``gpu_busy`` (exit 5). Anything that ran on the CPU fails; there is no CPU fallback.

The committed result (``experiments/benchmarks/gpu_lease_live.json``) is closed-schema and carries
role labels and aggregates only: no job/slide/extraction/feature/inference ids, no file names, no
paths, no URLs (R-43). The writer validates before it writes and refuses anything else.

Example::

    python experiments/benchmarks/gpu_lease_live_check.py --model <ollama-tag> --check-preconditions
    python experiments/benchmarks/gpu_lease_live_check.py --model <ollama-tag>
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any

from wsi_ai.runtime.gpu_lease import GpuLeaseConfigError, query_gpu_memory, resolve_ollama_host
from wsi_ai.runtime.paths import encoder_weights_dir, is_absolute_path_string, repo_root

EXPERIMENTS_DIR = Path(__file__).resolve().parents[1]

LIVE_SCHEMA_NAME = "gpu-lease-live/1.0"  # documentation constant, not written to the JSON
LIVE_TOP_KEYS = ("honesty_level", "measured_at", "gpu", "ollama", "scenarios", "passed")
GPU_KEYS = ("name", "driver", "vram_total_mib")
OLLAMA_KEYS = ("version", "model", "digest")
SCENARIO_KEYS = (
    "name", "llm_loaded_before", "size_vram_bytes", "unload_seconds", "vram_free_before_mib",
    "vram_free_after_mib", "outcome", "error_code", "device", "lease_waited_s",
)
SCENARIO_NAMES = ("worker_feature_extraction", "cli_train_mil")
OUTCOMES = ("completed_cuda", "gpu_busy", "ran_on_cpu", "failed")
INTERNAL_ID = re.compile(r"\b(?:slide|inf|job|ext|feat)_[0-9a-f]{16}\b")
_URL = re.compile(r"[A-Za-z][A-Za-z0-9+.\-]*://")
HONESTY_LEVEL = "REAL-VERIFIED"
DEFAULT_OUT = Path("experiments") / "benchmarks" / "gpu_lease_live.json"

# Phase 4's global guard (04-01 spikelib.sanitize) is an ADDITIONAL pass when it is importable.
SPIKELIB_SANITIZE_AVAILABLE = True
_sanitize = None
try:
    sys.path.insert(0, str(EXPERIMENTS_DIR / "spikes"))
    from spikelib import sanitize as _sanitize  # type: ignore[import-not-found]
except ImportError:
    SPIKELIB_SANITIZE_AVAILABLE = False
finally:
    if sys.path and sys.path[0] == str(EXPERIMENTS_DIR / "spikes"):
        sys.path.pop(0)


# ------------------------------------------------------------------ closed-schema payload
def scenario_passes(scenario: dict[str, Any]) -> bool:
    """D-47: completed on cuda with the model gone from /api/ps, or gpu_busy. CPU never passes."""
    outcome = scenario.get("outcome")
    if outcome == "gpu_busy":
        return True
    if outcome == "completed_cuda":
        device = scenario.get("device")
        return (
            isinstance(device, str)
            and device.startswith("cuda")
            and bool(scenario.get("llm_loaded_before"))
            and scenario.get("unload_seconds") is not None
        )
    return False


def build_live_payload(
    *, measured_at: str, gpu: dict[str, Any], ollama: dict[str, Any], scenarios: list[dict[str, Any]]
) -> dict[str, Any]:
    return {
        "honesty_level": HONESTY_LEVEL,
        "measured_at": measured_at,
        "gpu": dict(gpu),
        "ollama": dict(ollama),
        "scenarios": [dict(s) for s in scenarios],
        "passed": bool(scenarios) and all(scenario_passes(s) for s in scenarios),
    }


def _check_keys(obj: Any, keys: tuple[str, ...], where: str) -> None:
    if not isinstance(obj, dict) or set(obj) != set(keys):
        raise ValueError(f"{where}: keys must be exactly {sorted(keys)}.")


def _check_strings(node: Any, where: str) -> None:
    if isinstance(node, str):
        if INTERNAL_ID.search(node):
            raise ValueError(f"{where}: an internal id is not allowed in the live result.")
        if is_absolute_path_string(node):
            raise ValueError(f"{where}: an absolute path is not allowed in the live result.")
        if _URL.search(node):
            raise ValueError(f"{where}: a URL is not allowed in the live result.")
    elif isinstance(node, dict):
        for key, value in node.items():
            _check_strings(key, where)
            _check_strings(value, f"{where}.{key}")
    elif isinstance(node, (list, tuple)):
        for index, value in enumerate(node):
            _check_strings(value, f"{where}[{index}]")


def _is_num(v: Any, *, integer: bool = False, nullable: bool = False) -> bool:
    if v is None:
        return nullable
    if isinstance(v, bool):
        return False
    return isinstance(v, int) if integer else isinstance(v, (int, float))


def validate_live_payload(obj: Any) -> None:
    """Raise ValueError unless *obj* is exactly the D-47 schema and free of ids, paths and URLs."""
    _check_keys(obj, LIVE_TOP_KEYS, "payload")
    if obj["honesty_level"] != HONESTY_LEVEL:
        raise ValueError("payload.honesty_level: unexpected value.")
    if not isinstance(obj["measured_at"], str) or not isinstance(obj["passed"], bool):
        raise ValueError("payload: measured_at must be a string and passed a boolean.")
    _check_keys(obj["gpu"], GPU_KEYS, "payload.gpu")
    _check_keys(obj["ollama"], OLLAMA_KEYS, "payload.ollama")
    scenarios = obj["scenarios"]
    if not isinstance(scenarios, list) or not scenarios:
        raise ValueError("payload.scenarios must be a non-empty list.")
    for index, scenario in enumerate(scenarios):
        where = f"payload.scenarios[{index}]"
        _check_keys(scenario, SCENARIO_KEYS, where)
        if scenario["name"] not in SCENARIO_NAMES:
            raise ValueError(f"{where}.name: unknown scenario name.")
        if scenario["outcome"] not in OUTCOMES:
            raise ValueError(f"{where}.outcome: unknown outcome.")
        if not isinstance(scenario["llm_loaded_before"], bool):
            raise ValueError(f"{where}.llm_loaded_before must be a boolean.")
        for key in ("size_vram_bytes", "vram_free_before_mib", "vram_free_after_mib"):
            if not _is_num(scenario[key], integer=True, nullable=True):
                raise ValueError(f"{where}.{key} must be an integer or null.")
        for key in ("unload_seconds", "lease_waited_s"):
            if not _is_num(scenario[key], nullable=True):
                raise ValueError(f"{where}.{key} must be a number or null.")
        for key in ("error_code", "device"):
            if scenario[key] is not None and not isinstance(scenario[key], str):
                raise ValueError(f"{where}.{key} must be a string or null.")
    if not _is_num(obj["gpu"]["vram_total_mib"], integer=True, nullable=True):
        raise ValueError("payload.gpu.vram_total_mib must be an integer or null.")
    _check_strings(obj, "payload")
    if _sanitize is not None:
        try:
            _sanitize(obj, forbid_internal_ids=True)
        except Exception as exc:  # SanitizeError or any guard failure refuses the write
            raise ValueError(f"payload refused by the global JSON guard: {type(exc).__name__}") from None


def write_live_payload(path: Path, payload: dict[str, Any]) -> Path:
    """Validate, then write sorted indented JSON atomically; output is confined to benchmarks/."""
    allowed = (repo_root() / "experiments" / "benchmarks").resolve()
    target = Path(path)
    if not target.is_absolute():
        target = repo_root() / target
    target = target.resolve()
    if target.parent != allowed:
        raise ValueError("The live-check output must be a file directly inside experiments/benchmarks.")
    validate_live_payload(payload)
    data = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    tmp = target.with_name(target.name + f".tmp{os.getpid()}")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)
    return target


# ------------------------------------------------------------------ environment probes
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _http_json(host: str, path: str, payload: dict | None = None, timeout: float = 30.0) -> Any:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        f"{host}{path}", data=data, method="POST" if data is not None else "GET",
        headers={"Content-Type": "application/json"} if data is not None else {},
    )
    with _OPENER.open(request, timeout=timeout) as response:
        body = response.read().decode("utf-8")
    return json.loads(body) if body.strip() else {}


def _cuda_available() -> bool:
    try:
        import torch

        return bool(torch.cuda.is_available())
    except Exception:
        return False


def _resnet_weights_verified() -> bool:
    try:
        from wsi_ai.features.encoder_specs import DEFAULT_ENCODER_ID, encoder_availability, get_encoder_spec

        return bool(encoder_availability(get_encoder_spec(DEFAULT_ENCODER_ID), encoder_weights_dir())["available"])
    except Exception:
        return False


def _ollama_models(host: str) -> tuple[bool, list[dict[str, Any]]]:
    try:
        _http_json(host, "/api/version", timeout=5.0)
        tags = _http_json(host, "/api/tags", timeout=10.0)
    except Exception:
        return False, []
    return True, [m for m in (tags.get("models") or []) if isinstance(m, dict)]


def check_preconditions(host: str, model: str) -> dict[str, bool]:
    reachable, models = _ollama_models(host)
    names = {str(m.get("name") or m.get("model")) for m in models}
    return {
        "cuda_available": _cuda_available(),
        "resnet_weights_verified": _resnet_weights_verified(),
        "ollama_reachable": reachable,
        "model_present": model in names,
    }


def _gpu_info() -> dict[str, Any]:
    info: dict[str, Any] = {"name": "unknown", "driver": "unknown", "vram_total_mib": None}
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10, check=True,
        ).stdout.strip().splitlines()[0]
        name, driver, total = (part.strip() for part in out.split(","))
        info = {"name": name, "driver": driver, "vram_total_mib": int(total)}
    except Exception:
        pass
    return info


def _free_mib() -> int | None:
    mem = query_gpu_memory(0)
    return None if mem is None else int(mem[0] // 1024**2)


# ------------------------------------------------------------------ Ollama model control
def _load_model(host: str, model: str, timeout_s: float = 180.0) -> tuple[bool, int | None]:
    """Load *model* with a long keep_alive; return (resident, size_vram_bytes)."""
    _http_json(host, "/api/generate", {"model": model, "prompt": "", "keep_alive": "10m"}, timeout=timeout_s)
    deadline = time.monotonic() + 30.0
    while time.monotonic() < deadline:
        for entry in _http_json(host, "/api/ps", timeout=10.0).get("models") or []:
            if model in (entry.get("name"), entry.get("model")):
                size = entry.get("size_vram")
                return True, int(size) if isinstance(size, (int, float)) else None
        time.sleep(0.5)
    return False, None


def _model_resident(host: str, model: str) -> bool:
    try:
        entries = _http_json(host, "/api/ps", timeout=10.0).get("models") or []
    except Exception:
        return True  # unknown counts as still loaded: never claim an unload we did not observe
    return any(model in (e.get("name"), e.get("model")) for e in entries)


def _run_watching_unload(
    command: list[str], env: dict[str, str], host: str, model: str, timeout_s: float
) -> tuple[int, float | None]:
    """Run *command*; return (exit code, seconds until the model left /api/ps or None)."""
    started = time.monotonic()
    unloaded_at: float | None = None
    proc = subprocess.Popen(command, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        while proc.poll() is None:
            if time.monotonic() - started > timeout_s:
                proc.kill()
                proc.wait()
                return 124, unloaded_at
            if unloaded_at is None and not _model_resident(host, model):
                unloaded_at = time.monotonic() - started
            time.sleep(0.25)
    finally:
        if proc.poll() is None:
            proc.kill()
    if unloaded_at is None and not _model_resident(host, model):
        unloaded_at = time.monotonic() - started
    return int(proc.returncode), None if unloaded_at is None else round(unloaded_at, 3)


def _worker_env() -> dict[str, str]:
    env = dict(os.environ)
    ai_src = str(Path(sys.modules["wsi_ai"].__file__).resolve().parents[1])
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [ai_src, env.get("PYTHONPATH", "")]))
    return env


# ------------------------------------------------------------------ synthetic inputs
def _write_synthetic_slide(path: Path) -> None:
    import numpy as np
    import tifffile

    rng = np.random.default_rng(0)
    img = np.full((1024, 1024, 3), 245, np.uint8)
    img[256:768, 256:768] = rng.integers(60, 200, size=(512, 512, 3), dtype=np.uint8)
    with tifffile.TiffWriter(str(path)) as t:
        t.write(img, photometric="rgb", tile=(256, 256))
        t.write(img[::2, ::2], photometric="rgb", tile=(256, 256), subfiletype=1)


def _write_synthetic_training_dir(root: Path) -> Path:
    """Synthetic feature caches plus a train config (provenance: synthetic_test_fixture)."""
    import numpy as np
    import yaml
    from wsi_ai.features.feature_store import FeatureCacheIdentity, FeatureCacheWriter
    from wsi_ai.imaging.patch_manifest import PatchManifest
    from wsi_ai.slide_identity import compute_slide_id

    dim = 16
    patch = {"output_width": 256, "output_height": 256, "resolution_mode": "native_level",
             "target_mpp_x": None, "target_mpp_y": None, "native_level": 0}
    rng = np.random.default_rng(1)
    processed = root / "processed"
    rows = ["slide_id,slide_ref,patient_id,class_label"]
    for p in range(30):
        label = p % 2
        ref = f"syn/p{p}_s0.tif"
        sid = compute_slide_id(ref)
        rows.append(f"{sid},{ref},P{p},{['neg', 'pos'][label]}")
        n = int(rng.integers(15, 40))
        manifest = PatchManifest(
            directory=Path("/nonexistent"),
            metadata={"slide_id": sid, "slide_version": "1:1:1", "extraction_id": "ext_" + "1" * 16,
                      "extraction_config": dict(patch), "native_level": 0, "native_level_downsample": 1.0,
                      "footprint": {"width": 256, "height": 256}, "coordinate_system": "level0_wsi_pixels",
                      "patch_count": n},
            patch_ids=[f"p{i:06d}" for i in range(n)], x_level0=np.arange(n) * 256,
            y_level0=np.zeros(n, np.int64), width_level0=np.full(n, 256), height_level0=np.full(n, 256),
            output_width=256, output_height=256, tissue_fraction=np.ones(n, np.float32),
        )
        ident = FeatureCacheIdentity.build(manifest, encoder_id="test_tiny_cnn", encoder_version="0.0.1",
                                           encoder_weights_sha256="synthetic", preprocessing_fingerprint="fp")
        emb = rng.normal(size=(n, dim)).astype(np.float32)
        emb[: max(1, n // 4), label] += 3.0
        with FeatureCacheWriter(processed, ident, manifest, dim, {"encoder_id": "test_tiny_cnn",
                                                                   "category": "synthetic test fixture"}) as w:
            w.write_batch(np.arange(n), emb)
            w.commit({"note": "synthetic"})
    (root / "labels.csv").write_text("\n".join(rows) + "\n")
    (root / "task.yaml").write_text(yaml.safe_dump({
        "task_id": "synthetic_task", "task_name": "Synthetic live check",
        "label_mapping": {"neg": 0, "pos": 1}, "dataset_manifest": "labels.csv",
        "label_source": "synthetic fixture generated by the live check",
    }))
    cfg = {
        "run_name": "live_check_run", "task_config": "task.yaml", "processed_dir": "processed",
        "output_dir": "runs", "model_id": "synthetic_abmil_live", "provenance": "synthetic_test_fixture",
        "features": {"encoder_id": "test_tiny_cnn", "patch_extraction": dict(patch)},
        "split": {"seed": 3}, "model": {"hidden_dim": 32, "attention_dim": 16},
        "training": {"epochs": 3, "learning_rate": 0.001, "early_stopping_patience": 2, "device": "cuda",
                     "max_instances_train": 16},
    }
    config_path = root / "train.yaml"
    config_path.write_text(yaml.safe_dump(cfg))
    return config_path


# ------------------------------------------------------------------ scenarios
def _blank_scenario(name: str) -> dict[str, Any]:
    return {
        "name": name, "llm_loaded_before": False, "size_vram_bytes": None, "unload_seconds": None,
        "vram_free_before_mib": None, "vram_free_after_mib": None, "outcome": "failed",
        "error_code": None, "device": None, "lease_waited_s": None,
    }


def _device_outcome(device: str | None) -> str:
    if device and device.startswith("cuda"):
        return "completed_cuda"
    return "ran_on_cpu" if device else "failed"


def run_scenario_worker(host: str, model: str, tmp: Path) -> dict[str, Any]:
    from wsi_ai.imaging.patch_extraction import ExtractionResolutionMode, PatchExtractionConfig
    from wsi_ai.imaging.tissue_detection import TissueDetectionConfig
    from wsi_ai.slide_identity import compute_slide_id, slide_file_version
    from wsi_ai.workers.job_store import JobStore

    result = _blank_scenario("worker_feature_extraction")
    sys.path.insert(0, str(EXPERIMENTS_DIR))
    try:
        import prepare_features
    finally:
        sys.path.remove(str(EXPERIMENTS_DIR))
    slide = tmp / "raw" / "live_slide.tif"
    slide.parent.mkdir(parents=True)
    _write_synthetic_slide(slide)
    slide_id = compute_slide_id("live_slide.tif")
    processed = tmp / "processed_a"
    patch_cfg = PatchExtractionConfig(output_width=256, output_height=256,
                                      resolution_mode=ExtractionResolutionMode.NATIVE_LEVEL, native_level=0,
                                      min_tissue_fraction=0.1, max_patch_count=64)
    manifest, _ = prepare_features.prepare_manifest(slide, slide_id, processed, patch_cfg, TissueDetectionConfig())

    jobs_dir = tmp / "jobs"
    jobs_dir.mkdir()
    store = JobStore(jobs_dir / "jobs.db")
    spec = {
        "slide_id": slide_id, "slide_path": str(slide), "expected_slide_version": slide_file_version(slide),
        "extraction_dir": str(manifest.directory), "encoder_id": "resnet50_trunc_imagenet",
        "encoder_weights_dir": str(encoder_weights_dir()), "processed_dir": str(processed),
        "extraction": {"batch_size": 8, "num_workers": 0, "device": "cuda", "precision": "auto"},
        "ollama_host": host,
    }
    store.submit("feature_extraction", slide_id, "live_check_feature", spec)
    job = store.claim_next()
    assert job is not None

    resident, size = _load_model(host, model)
    result["llm_loaded_before"], result["size_vram_bytes"] = resident, size
    result["vram_free_before_mib"] = _free_mib()
    env = _worker_env()
    env.update({
        "WSI_JOBS_DIR": str(jobs_dir),  # absolute (D-49): the worker lock sits next to the job DB
        "WSI_EXPERIMENTS_RUNS_DIR": str(tmp / "runs_a"),
        "WSI_EVAL_LOCKS_DIR": str(tmp / "locks_a"),
        "WSI_OLLAMA_HOST": host,
    })
    code, unload_s = _run_watching_unload(
        [sys.executable, "-m", "wsi_ai.workers.analysis_worker", "--db", str(jobs_dir / "jobs.db"),
         "--job-id", job.job_id], env, host, model, timeout_s=900.0)
    result["unload_seconds"] = unload_s if not _model_resident(host, model) else None
    result["vram_free_after_mib"] = _free_mib()
    record = store.get(job.job_id)
    if record is not None and record.status == "completed":
        device = ((record.result or {}).get("runtime") or {}).get("device") or {}
        result["device"] = device.get("device") if isinstance(device, dict) else None
        result["outcome"] = _device_outcome(result["device"])
    elif record is not None and record.error_code == "gpu_busy":
        result["outcome"], result["error_code"] = "gpu_busy", "gpu_busy"
    else:
        result["error_code"] = record.error_code if record is not None else None
        if code == 5:
            result["outcome"], result["error_code"] = "gpu_busy", "gpu_busy"
    return result


def run_scenario_train(host: str, model: str, tmp: Path) -> dict[str, Any]:
    result = _blank_scenario("cli_train_mil")
    train_dir = tmp / "train_b"
    train_dir.mkdir()
    config_path = _write_synthetic_training_dir(train_dir)
    resident, size = _load_model(host, model)
    result["llm_loaded_before"], result["size_vram_bytes"] = resident, size
    result["vram_free_before_mib"] = _free_mib()
    env = _worker_env()
    # Production gpu_lock_path(): WSI_JOBS_DIR is deliberately left as the operator set it.
    env.update({
        "WSI_EXPERIMENTS_RUNS_DIR": str(train_dir),
        "WSI_EVAL_LOCKS_DIR": str(tmp / "locks_b"),
        "WSI_SPLITS_DIR": str(tmp / "splits_b"),
        "WSI_OLLAMA_HOST": host,
    })
    code, unload_s = _run_watching_unload(
        [sys.executable, str(EXPERIMENTS_DIR / "train_mil.py"), "--config", str(config_path),
         "--gpu-lease", "on", "--ollama-host", host], env, host, model, timeout_s=900.0)
    result["unload_seconds"] = unload_s if not _model_resident(host, model) else None
    result["vram_free_after_mib"] = _free_mib()
    if code == 5:
        result["outcome"], result["error_code"] = "gpu_busy", "gpu_busy"
        return result
    reports = sorted((train_dir / "runs").glob("*/report.json")) if (train_dir / "runs").is_dir() else []
    if code == 0 and reports:
        report = json.loads(reports[-1].read_text())
        device = report.get("device")
        result["device"] = device.get("device") if isinstance(device, dict) else device
        waited = (report.get("gpu_session") or {}).get("waited_s")
        result["lease_waited_s"] = round(float(waited), 3) if isinstance(waited, (int, float)) else None
        result["outcome"] = _device_outcome(result["device"])
    else:
        result["error_code"] = f"exit_{code}"
    return result


# ------------------------------------------------------------------ CLI
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", required=True, help="Ollama model tag that is already installed")
    ap.add_argument("--ollama-host", default=None, help="loopback Ollama URL (default $WSI_OLLAMA_HOST)")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT,
                    help="result file inside experiments/benchmarks (relative paths resolve against the repo root)")
    ap.add_argument("--check-preconditions", action="store_true",
                    help="print the precondition booleans and exit 0/2 without loading anything")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        host = resolve_ollama_host(args.ollama_host)
    except GpuLeaseConfigError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    pre = check_preconditions(host, args.model)
    if args.check_preconditions:
        print(json.dumps(pre))
        return 0 if all(pre.values()) else 2
    failed = [name for name, ok in pre.items() if not ok]
    if failed:
        print("Preconditions not met: " + ", ".join(failed), file=sys.stderr)
        return 2
    try:  # fail on a bad --out before spending minutes on the GPU
        out = Path(args.out)
        out = out if out.is_absolute() else repo_root() / out
        if out.resolve().parent != (repo_root() / "experiments" / "benchmarks").resolve():
            raise ValueError("The live-check output must be a file directly inside experiments/benchmarks.")
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    tmp = Path(tempfile.mkdtemp(prefix="gpu_lease_live_")).resolve()
    try:
        _, models = _ollama_models(host)
        entry = next((m for m in models if args.model in (m.get("name"), m.get("model"))), {})
        try:
            version = str(_http_json(host, "/api/version", timeout=5.0).get("version", "unknown"))
        except Exception:
            version = "unknown"
        ollama = {"version": version, "model": args.model, "digest": str(entry.get("digest", ""))[:12]}
        scenarios = [run_scenario_worker(host, args.model, tmp), run_scenario_train(host, args.model, tmp)]
        payload = build_live_payload(
            measured_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            gpu=_gpu_info(), ollama=ollama, scenarios=scenarios,
        )
        write_live_payload(out, payload)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    summary = ", ".join(f"{s['name']}={s['outcome']}" for s in payload["scenarios"])
    print(f"gpu lease live check: passed={payload['passed']} ({summary})")
    return 0 if payload["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
