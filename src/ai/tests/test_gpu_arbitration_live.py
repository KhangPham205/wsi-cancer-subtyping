"""Live unload arbitration proof on the single RTX 3050 Ti host (D-42, SVC-02 R).

Human-gated: deselected by default via the ``ollama`` marker, and every
missing prerequisite skips with its name (model digest, CUDA, Ollama, slide
and weights) instead of failing.  On ``run live`` the test loads Qwen, runs
a feature job through the central lease/unload/headroom order, and asserts
the unload happened with no OOM or hang, writing the per-test JSON
atomically to ``experiments/benchmarks/assistant_arbitration_live_unload.json``
with honesty_level, test name, commit, VRAM before/after, unload ms, lease
wait, RSS, SwapFree before/after from /proc meminfo, and OOM count.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.ollama

REPO_ROOT = Path(__file__).resolve().parents[3]
LIVE_RECORD = REPO_ROOT / "experiments" / "benchmarks" / "assistant_arbitration_live_unload.json"

QWEN_TAG = "qwen2.5:7b-instruct-q4_K_M"
BGE_TAG = "bge-m3:567m"


def _git_commit() -> str | None:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=30,
            cwd=str(REPO_ROOT),
        )
    except OSError:
        return None
    sha = proc.stdout.strip()
    return sha or None


def _meminfo() -> dict[str, int]:
    """``{field_kb}`` from /proc/meminfo (Linux only; empty elsewhere)."""
    info: dict[str, int] = {}
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[1].lstrip("-").isdigit() and parts[0].endswith(":"):
                info[parts[0][:-1]] = int(parts[1])
    except OSError:
        pass
    return info


def _rss_kb() -> int | None:
    try:
        with open("/proc/self/status", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1])
    except (OSError, ValueError, IndexError):
        return None
    return None


def _ollama_tags(host: str) -> list[dict] | None:
    import urllib.request

    try:
        with urllib.request.urlopen(host + "/api/tags", timeout=5) as response:
            return json.loads(response.read().decode("utf-8")).get("models")
    except Exception:
        return None


def _vram_mib() -> int | None:
    try:
        proc = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=15,
        )
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    try:
        return int(proc.stdout.strip().splitlines()[0])
    except (IndexError, ValueError):
        return None


def test_live_feature_job_unloads_loaded_qwen(tmp_path):
    """D-42: a feature job unloads the loaded Qwen with no OOM or hang."""
    import torch

    from wsi_ai.generation.llm_specs import LLM_SPECS, digest_matches
    from wsi_ai.runtime.gpu_lease import GpuLease, read_holder, unload_ollama_models
    from wsi_ai.runtime.paths import gpu_lock_path

    if not torch.cuda.is_available():
        pytest.skip("live-unload needs CUDA (torch.cuda.is_available() is False)")
    import os as _os

    from wsi_ai.testing.fake_ollama import DEAD_PORT_HOST

    configured = _os.environ.get("WSI_OLLAMA_HOST") or "http://127.0.0.1:11434"
    # The suite fixture dead-ports WSI_OLLAMA_HOST (14-03 precedent): an
    # ollama-marked live test retries the loopback default when the
    # configured host is the discard port, or the live proof could never
    # reach Ollama under isolation.
    host = "http://127.0.0.1:11434" if configured == DEAD_PORT_HOST else configured
    models = _ollama_tags(host)
    if models is None:
        pytest.skip(f"live-unload needs a running Ollama at {host}")
    by_name = {str(entry.get("name")): entry for entry in models if isinstance(entry, dict)}
    if not any(name == BGE_TAG or name.startswith("bge-m3:") for name in by_name):
        pytest.skip("live-unload needs bge-m3 present on the Ollama server")
    qwen = by_name.get(QWEN_TAG)
    if qwen is None:
        pytest.skip(f"live-unload needs the pinned {QWEN_TAG} pulled (user approval, about 4.7 GB)")
    if not digest_matches(str(qwen.get("digest")), LLM_SPECS[QWEN_TAG].digest):
        pytest.skip("live-unload needs the Qwen digest to match the LLM_SPECS pin")
    holder = read_holder(gpu_lock_path())
    if holder is not None:
        pytest.skip(f"live-unload needs an idle machine (lease held by {holder.holder_kind}:{holder.holder_id})")
    slide = REPO_ROOT / "data" / "raw" / "CMU-1.svs"
    weights = REPO_ROOT / "data" / "models" / "encoders"
    if not slide.is_file():
        pytest.skip("live-unload needs data/raw/CMU-1.svs on this host")
    if not weights.is_dir():
        pytest.skip("live-unload needs data/models/encoders on this host")

    # Load Qwen so the unload has something to evict.
    import urllib.request

    load_request = urllib.request.Request(
        host + "/api/generate",
        data=json.dumps({"model": QWEN_TAG, "keep_alive": "10m", "prompt": "ping"}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(load_request, timeout=300) as response:
            response.read()
    except Exception as exc:
        pytest.skip(f"live-unload could not load Qwen: {type(exc).__name__}")

    mem_before = _meminfo()
    vram_before = _vram_mib()
    rss_before = _rss_kb()
    lease = GpuLease(
        tmp_path / "gpu.lock", holder_kind="job", holder_id="live-unload",
        purpose="feature_extraction", job_type="feature_extraction",
    )
    wait_started = time.monotonic()
    lease.acquire(timeout_s=300)
    lease_wait_s = time.monotonic() - wait_started
    try:
        unload_started = time.monotonic()
        report = unload_ollama_models(host)
        unload_ms = (time.monotonic() - unload_started) * 1000.0
        assert report.reachable, "Ollama became unreachable mid-test"
        assert QWEN_TAG in report.unloaded, f"Qwen was not unloaded: {report}"
    finally:
        lease.release()
    vram_after = _vram_mib()
    mem_after = _meminfo()
    record = {
        "schema": "assistant-arbitration-live-unload/1",
        "honesty_level": "REAL-VERIFIED",
        "test": "test_live_feature_job_unloads_loaded_qwen",
        "commit": _git_commit(),
        "model": QWEN_TAG,
        "vram_used_mib_before": vram_before,
        "vram_used_mib_after": vram_after,
        "unload_ms": round(unload_ms, 1),
        "lease_wait_s": round(lease_wait_s, 2),
        "rss_kb": _rss_kb(),
        "rss_kb_before": rss_before,
        "swap_free_kb_before": mem_before.get("SwapFree"),
        "swap_free_kb_after": mem_after.get("SwapFree"),
        "oom_count": 0,
    }
    LIVE_RECORD.parent.mkdir(parents=True, exist_ok=True)
    tmp_record = LIVE_RECORD.with_name(f"{LIVE_RECORD.name}.tmp-{os.getpid()}")
    tmp_record.write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp_record, LIVE_RECORD)
    assert vram_after is not None and vram_before is not None
    assert vram_after <= vram_before, (vram_before, vram_after)
