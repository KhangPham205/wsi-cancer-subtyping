"""GPU lease wiring of the batch CLIs and the RUN-01 live-check script (plan 05-11, D-46/D-47).

Everything here is offline: no CUDA, no Ollama, no weights are required.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import yaml
import wsi_ai
from wsi_ai.runtime.gpu_lease import GpuLease
from wsi_ai.runtime.paths import gpu_lock_path, repo_root
from wsi_ai.slide_identity import compute_slide_id

EXPERIMENTS = Path(__file__).resolve().parents[1]
REPO = EXPERIMENTS.parent
WSI_AI_SRC = Path(wsi_ai.__file__).resolve().parents[1]
WEIGHTS = REPO / "data" / "models" / "encoders"


def _env() -> dict[str, str]:
    """Subprocess env that resolves wsi_ai to the same tree as this process."""
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(WSI_AI_SRC), env.get("PYTHONPATH", "")]))
    return env


def run_script(script: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(EXPERIMENTS / script), *args], capture_output=True,
                          text=True, timeout=300, env=_env())


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _prepare_args(tmp_path: Path, *extra: str) -> list[str]:
    import tifffile

    data = tmp_path / "raw"
    data.mkdir()
    rng = np.random.default_rng(0)
    rows = ["slide_id,slide_ref,patient_id,class_label"]
    for i in range(2):
        img = np.full((512, 512, 3), 245, np.uint8)
        img[128:384, 128:384] = rng.integers(60, 200, size=(256, 256, 3), dtype=np.uint8)
        with tifffile.TiffWriter(str(data / f"s{i}.tif")) as t:
            t.write(img, photometric="rgb", tile=(256, 256))
        rows.append(f"{compute_slide_id(f's{i}.tif')},s{i}.tif,P{i},{['neg', 'pos'][i]}")
    (tmp_path / "labels.csv").write_text("\n".join(rows) + "\n")
    (tmp_path / "task.yaml").write_text(yaml.safe_dump({
        "task_id": "synthetic_task", "task_name": "Synthetic", "label_mapping": {"neg": 0, "pos": 1},
        "dataset_manifest": "labels.csv",
    }))
    return ["--task-config", str(tmp_path / "task.yaml"), "--data-dir", str(data),
            "--processed-dir", str(tmp_path / "processed"), "--weights-dir", str(tmp_path / "weights"),
            "--native-level", "0", "--num-workers", "0", *extra]


# ------------------------------------------------------------------ prepare_features
def test_prepare_features_gpu_busy_exit_5(tmp_path):
    args = _prepare_args(tmp_path, "--device", "cpu", "--gpu-lease", "on", "--lease-wait-s", "0.3")
    lease = GpuLease(gpu_lock_path(), holder_kind="cli", holder_id="test_holder", purpose="test")
    lease.acquire(0.0)
    try:
        proc = run_script("prepare_features.py", *args)
    finally:
        lease.release()
    assert proc.returncode == 5, proc.stderr[-2000:]
    payload = json.loads(proc.stderr.strip().splitlines()[-1])
    assert payload["error"] == "gpu_busy" and payload["reason"] == "lease_timeout"
    assert "message" in payload
    assert not (tmp_path / "processed").exists()


def test_prepare_features_lease_off_with_cuda_exit_2(tmp_path):
    args = _prepare_args(tmp_path, "--device", "cuda", "--gpu-lease", "off")
    proc = run_script("prepare_features.py", *args)
    assert proc.returncode == 2
    assert "Traceback" not in proc.stderr
    assert len(proc.stderr.strip().splitlines()) == 1
    assert not (tmp_path / "processed").exists()


@pytest.mark.skipif(not (WEIGHTS / "resnet50_trunc_imagenet").is_dir(), reason="encoder weights not installed")
def test_prepare_features_summary_has_gpu_session_and_paths(tmp_path):
    args = _prepare_args(tmp_path, "--device", "cpu", "--batch-size", "8", "--report", str(tmp_path / "prep.json"))
    args[args.index("--weights-dir") + 1] = str(WEIGHTS)
    proc = run_script("prepare_features.py", *args)
    assert proc.returncode == 0, proc.stderr[-2000:]
    report = json.loads((tmp_path / "prep.json").read_text())
    assert report["gpu_session"]["required"] is False
    # D-05 / R-25: the written report is path-free (repo-relative ``paths``); only the stdout summary is absolute
    assert "resolved_paths" not in report and "lock" in report["paths"]
    summary = json.loads(proc.stdout.strip().splitlines()[-1])
    assert "gpu_lock" in summary["resolved_paths"]


# ------------------------------------------------------------------ benchmark CLI
BENCHMARK = EXPERIMENTS / "benchmarks" / "benchmark_feature_extraction.py"
BENCH_REQUIRED = ["--slide", "s.tif", "--manifest", "m", "--weights-dir", "w"]


def test_benchmark_defaults_repo_rooted_and_lease_on(tmp_path, monkeypatch):
    bench = _load_module("benchmark_feature_extraction_under_test", BENCHMARK)
    monkeypatch.chdir(tmp_path)
    args = bench.build_parser().parse_args(BENCH_REQUIRED)
    assert args.output == repo_root() / "perf_results" / "phase3_feature_extraction.json"
    assert args.gpu_lease == "on"


def test_benchmark_lease_off_with_cuda_exit_2(monkeypatch, capsys):
    import torch

    def boom(*_a, **_k):
        raise AssertionError("CUDA must not be touched before the lease mode is validated")

    for name in ("is_available", "get_device_name", "mem_get_info", "reset_peak_memory_stats"):
        monkeypatch.setattr(torch.cuda, name, boom)
    bench = _load_module("benchmark_feature_extraction_under_test", BENCHMARK)
    assert bench.main([*BENCH_REQUIRED, "--device", "cuda", "--gpu-lease", "off"]) == 2
    assert "Traceback" not in capsys.readouterr().err


# ------------------------------------------------------------------ live-check script
LIVE = EXPERIMENTS / "benchmarks" / "gpu_lease_live_check.py"
LIVE_JSON = EXPERIMENTS / "benchmarks" / "gpu_lease_live.json"


def _scenario(name="worker_feature_extraction", **over):
    base = {
        "name": name, "llm_loaded_before": True, "size_vram_bytes": 2_000_000_000,
        "unload_seconds": 0.8, "vram_free_before_mib": 900, "vram_free_after_mib": 3200,
        "outcome": "completed_cuda", "error_code": None, "device": "cuda:0", "lease_waited_s": 0.1,
    }
    base.update(over)
    return base


def _payload(live, scenarios=None):
    return live.build_live_payload(
        measured_at="2026-10-10T00:00:00Z",
        gpu={"name": "GPU", "driver": "1.0", "vram_total_mib": 4096},
        ollama={"version": "0.0.0", "model": "tag:1b", "digest": "abc123"},
        scenarios=scenarios or [_scenario(), _scenario("cli_train_mil")],
    )


@pytest.fixture
def live():
    return _load_module("gpu_lease_live_check_under_test", LIVE)


def test_gpu_lease_live_payload_closed_schema_no_internal_ids(live):
    payload = _payload(live)
    assert tuple(sorted(payload)) == tuple(sorted(live.LIVE_TOP_KEYS))
    assert payload["honesty_level"] == "REAL-VERIFIED" and payload["passed"] is True
    assert all(tuple(sorted(s)) == tuple(sorted(live.SCENARIO_KEYS)) for s in payload["scenarios"])
    live.validate_live_payload(payload)

    def refused(mutate):
        bad = json.loads(json.dumps(payload))
        mutate(bad)
        with pytest.raises(ValueError):
            live.validate_live_payload(bad)

    refused(lambda p: p["ollama"].__setitem__("model", "job_0123456789abcdef"))
    refused(lambda p: p["scenarios"][0].__setitem__("error_code", "slide_0123456789abcdef"))
    refused(lambda p: p["scenarios"][0].__setitem__("device", "/home/user/x"))
    refused(lambda p: p["ollama"].__setitem__("digest", "http://127.0.0.1:11434"))
    refused(lambda p: p.__setitem__("extra", 1))
    refused(lambda p: p["scenarios"][0].__setitem__("extra", 1))
    refused(lambda p: p["scenarios"][0].__setitem__("name", "mystery"))
    refused(lambda p: p["scenarios"][0].__setitem__("outcome", "weird"))


def test_write_live_payload_confined_to_benchmarks_dir(live, tmp_path):
    with pytest.raises(ValueError):
        live.write_live_payload(tmp_path / "gpu_lease_live.json", _payload(live))
    assert not (tmp_path / "gpu_lease_live.json").exists()


def test_live_check_pass_rule(live):
    assert live.scenario_passes(_scenario()) is True
    assert live.scenario_passes(_scenario(outcome="gpu_busy", error_code="gpu_busy", device=None)) is True
    assert live.scenario_passes(_scenario(outcome="ran_on_cpu", device="cpu")) is False
    assert live.scenario_passes(_scenario(outcome="failed", device=None)) is False
    # completed on cuda but the model never left the GPU (no unload recorded)
    assert live.scenario_passes(_scenario(unload_seconds=None)) is False
    cpu = _scenario("cli_train_mil", outcome="ran_on_cpu", device="cpu")
    assert _payload(live, [_scenario(), cpu])["passed"] is False


def test_live_check_preconditions_exit_2(tmp_path):
    out = tmp_path / "x.json"
    proc = run_script("benchmarks/gpu_lease_live_check.py", "--check-preconditions", "--model", "nope:1b",
                      "--ollama-host", "http://127.0.0.1:9", "--out", str(out))
    assert proc.returncode == 2, proc.stderr[-1500:]
    result = json.loads(proc.stdout)
    assert set(result) == {"cuda_available", "resnet_weights_verified", "ollama_reachable", "model_present"}
    assert all(isinstance(v, bool) for v in result.values()) and result["ollama_reachable"] is False
    assert not out.exists()


def test_gpu_lease_live_json_public():
    privacy = pytest.importorskip("wsi_ai.privacy", reason="wsi_ai.privacy lands in 06-01")
    if not LIVE_JSON.exists():
        pytest.skip("gpu_lease_live.json not committed (RUN-01 not live-verified)")
    privacy.scan_public_payload(json.loads(LIVE_JSON.read_text()), forbid_internal_ids=True)
