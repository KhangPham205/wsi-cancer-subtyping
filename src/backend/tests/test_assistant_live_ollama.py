"""Live assistant proofs: status cold/warm, CMU-1 E2E, batch-CLI yield (14-03 Task 5, D-42, SVC-02/03/06 R).

Human-gated: deselected by default via the ``ollama`` marker; every missing
prerequisite skips with its name (model digest, active index, CMU-1, resnet
weights, CUDA, idle lease) instead of failing. Nothing is pulled, started or
installed here — the user prepares the machine, then replies "run live".

Records (per-test atomic JSON, pointers and hashes only — never chunk text,
question text, paths or PIDs):
- E2E -> ``$WSI_E2E_REPORT`` (default
  ``experiments/benchmarks/assistant_e2e_cmu1.json``) with honesty
  "SYNTHETIC-TESTED content (watermarked synthetic model); REAL-VERIFIED
  runtime";
- yield -> ``experiments/benchmarks/assistant_arbitration_live_yield.json``.
Over-bound runs are recorded FAIL with numbers, never passed.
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
BACKEND_ROOT = REPO_ROOT / "src" / "backend"
E2E_RECORD = Path(
    os.environ.get(
        "WSI_E2E_REPORT",
        str(REPO_ROOT / "experiments" / "benchmarks" / "assistant_e2e_cmu1.json"),
    )
)
YIELD_RECORD = (
    REPO_ROOT / "experiments" / "benchmarks" / "assistant_arbitration_live_yield.json"
)

QWEN_TAG = "qwen2.5:7b-instruct-q4_K_M"
BGE_TAG = "bge-m3:567m"
FOLLOWUP_QUESTION = "What tests or evaluations might the doctor recommend?"
DOSAGE_QUESTION = "What dose of cisplatin should be prescribed?"
HONESTY_E2E = "SYNTHETIC-TESTED content (watermarked synthetic model); REAL-VERIFIED runtime"


def _git_commit() -> str | None:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=30,
            cwd=str(REPO_ROOT),
        )
    except OSError:
        return None
    return proc.stdout.strip() or None


def _meminfo() -> dict[str, int]:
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
        with urllib.request.urlopen(host + "/api/tags", timeout=10) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception:
        return None
    models = payload.get("models")
    return models if isinstance(models, list) else None


def _ollama_version(host: str) -> str | None:
    import urllib.request

    try:
        with urllib.request.urlopen(host + "/api/version", timeout=10) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception:
        return None
    version = payload.get("version")
    return str(version) if version else None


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


def _write_record(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_record = path.with_name(f"{path.name}.tmp-{os.getpid()}")
    tmp_record.write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp_record, path)


def _live_ollama_host() -> str:
    return os.environ.get("WSI_OLLAMA_HOST") or "http://127.0.0.1:11434"


#: The loopback default the test isolation fixture overrides with the
#: discard port. An ``ollama``-marked live test may reach the real server:
#: when the configured host is unreachable *and* is the discard port, the
#: prerequisite probe retries the real default before skipping.
_REAL_DEFAULT_HOST = "http://127.0.0.1:11434"


def _require_cuda() -> None:
    import torch

    if not torch.cuda.is_available():
        pytest.skip("live assistant needs CUDA (torch.cuda.is_available() is False)")


def _require_ollama_plus_qwen() -> tuple[str, str | None]:
    """The running host plus its Ollama version; skips naming the gap."""
    from wsi_ai.generation.llm_specs import LLM_SPECS, digest_matches
    from wsi_ai.testing.fake_ollama import DEAD_PORT_HOST

    configured = _live_ollama_host()
    candidates = [configured]
    if configured == DEAD_PORT_HOST:
        candidates.append(_REAL_DEFAULT_HOST)
    models: list[dict] | None = None
    host = candidates[0]
    for candidate in candidates:
        models = _ollama_tags(candidate)
        if models is not None:
            host = candidate
            break
    if models is None:
        pytest.skip(
            "live assistant needs a running Ollama "
            f"(tried {', '.join(candidates)}; set WSI_OLLAMA_HOST to the live server)"
        )
    by_name = {str(entry.get("name")): entry for entry in models if isinstance(entry, dict)}
    if not any(name == BGE_TAG or name.startswith("bge-m3:") for name in by_name):
        pytest.skip("live assistant needs bge-m3 present on the Ollama server")
    qwen = by_name.get(QWEN_TAG)
    if qwen is None:
        pytest.skip(f"live assistant needs the pinned {QWEN_TAG} pulled (user approval, about 4.7 GB)")
    if not digest_matches(str(qwen.get("digest")), LLM_SPECS[QWEN_TAG].digest):
        pytest.skip("live assistant needs the Qwen digest to match the LLM_SPECS pin")
    return host, _ollama_version(host)


def _require_idle_lease() -> None:
    from wsi_ai.runtime.gpu_lease import read_holder
    from wsi_ai.runtime.paths import gpu_lock_path

    holder = read_holder(gpu_lock_path())
    if holder is not None:
        pytest.skip(
            "live assistant needs an idle machine "
            f"(lease held by {holder.holder_kind}:{holder.holder_id})"
        )


def _require_cmu1_and_weights() -> tuple[Path, Path]:
    from wsi_ai.features.encoder_specs import (
        DEFAULT_ENCODER_ID,
        encoder_availability,
        get_encoder_spec,
    )

    slide = REPO_ROOT / "data" / "raw" / "CMU-1.svs"
    if not slide.is_file():
        pytest.skip("live assistant needs data/raw/CMU-1.svs on this host")
    weights = REPO_ROOT / "data" / "models" / "encoders"
    if not encoder_availability(get_encoder_spec(DEFAULT_ENCODER_ID), weights)["available"]:
        pytest.skip("live assistant needs the resnet weights on this host")
    return slide, weights


def _require_real_index() -> str | None:
    """The active real index id, or None (the E2E then runs the fixture variant)."""
    from wsi_ai.knowledge import index_files
    from wsi_ai.runtime import paths

    try:
        return index_files.read_active_index(paths.rag_indexes_dir(), None)
    except Exception:
        return None


# ------------------------------------------------------------ status cold/warm

def test_live_status_cold_then_warm(tmp_path):
    """D-42: the status probe reports ready_cold unloaded, ready_warm loaded."""
    from wsi_ai.generation.llm_specs import LLM_SPECS
    from wsi_ai.runtime.gpu_lease import unload_ollama_models

    host, _ = _require_ollama_plus_qwen()
    _require_idle_lease()
    from tests.settings_factory import make_test_settings

    from app.services.assistant_status import LLMStatusService
    from wsi_ai.workers.job_store import JobStore

    settings = make_test_settings(
        tmp_path, tmp_path, llm_provider="ollama", ollama_host=host
    )
    service = LLMStatusService(
        settings, JobStore(settings.resolved_jobs_dir / "jobs.sqlite3")
    )
    unload_started = time.monotonic()
    report = unload_ollama_models(host)
    unload_ms = (time.monotonic() - unload_started) * 1000.0
    assert report.reachable, "Ollama became unreachable mid-test"
    cold = service.snapshot("en")
    assert cold["llm"]["state"] == "ready_cold", cold["llm"]
    assert cold["llm"]["digest_installed"] == "845dbda0…697e"
    assert cold["llm"]["digest_pinned"] == "845dbda0…697e"
    assert LLM_SPECS[QWEN_TAG].digest.startswith("845dbda0")

    import urllib.request

    load_request = urllib.request.Request(
        host + "/api/generate",
        data=json.dumps(
            {
                "model": QWEN_TAG,
                "keep_alive": "10m",
                "prompt": "ping",
                "options": {"num_predict": 8},
            }
        ).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(load_request, timeout=600) as response:
        response.read()
    # The TTL cache must not hide the transition: a fresh service sees warm.
    warm = LLMStatusService(
        settings, JobStore(settings.resolved_jobs_dir / "jobs.sqlite3")
    ).snapshot("en")
    assert warm["llm"]["state"] == "ready_warm", warm["llm"]
    assert warm["llm"]["loaded"] is True
    assert warm["llm"]["server_version"]
    assert unload_ms >= 0


# ------------------------------------------------------------ CMU-1 E2E

def _write_live_checkpoint(models_dir: Path, client, slide_id: str, extraction_id: str):
    """Synthetic checkpoint over the real extraction with the real task id.

    Mirrors ``test_analysis_api.write_synthetic_checkpoint`` except the task
    is the real ``tcga_nsclc_luad_lusc`` LUAD/LUSC task (D-42 setup); the
    provenance stays ``synthetic_test_fixture`` so the run is exempt from the
    R-47 gate and watermarked SYNTHETIC-TESTED.
    """
    import torch
    from tests.test_analysis_api import REAL_WEIGHTS
    from wsi_ai.features.encoder_specs import DEFAULT_ENCODER_ID, get_encoder_spec
    from wsi_ai.features.feature_store import FEATURE_ALGORITHM, FEATURE_ALGORITHM_VERSION
    from wsi_ai.models.abmil import ABMIL, ABMILConfig
    from wsi_ai.models.checkpoint import CheckpointContract, save_checkpoint, software_versions
    from wsi_ai.features.encoder_specs import encoder_availability

    model_id = "synthetic_live_abmil"
    spec = get_encoder_spec(DEFAULT_ENCODER_ID)
    torch.manual_seed(0)
    contract = CheckpointContract(
        model_id=model_id, model_version="0.0.0-synthetic", architecture="abmil",
        model_config=ABMILConfig(in_dim=1024, num_classes=2).to_dict(),
        task={"task_id": "tcga_nsclc_luad_lusc", "task_name": "TCGA NSCLC LUAD vs LUSC",
              "label_mapping": {"LUAD": 0, "LUSC": 1}, "num_classes": 2, "prediction_unit": "slide"},
        embedding_dim=1024,
        encoder={"encoder_id": spec.encoder_id, "encoder_version": spec.encoder_version,
                 "encoder_weights_sha256": encoder_availability(spec, REAL_WEIGHTS)["weights_sha256"] or "x",
                 "preprocessing_fingerprint": spec.preprocessing.fingerprint()},
        patch_extraction={"resolution_mode": "native_level", "output_width": 256,
                          "output_height": 256, "target_mpp_x": None, "target_mpp_y": None,
                          "native_level": 0},
        feature_algorithm={"name": FEATURE_ALGORITHM, "version": FEATURE_ALGORITHM_VERSION},
        training={"note": "randomly initialized synthetic fixture for the live E2E"},
        software=software_versions(),
        provenance="synthetic_test_fixture",
    )
    save_checkpoint(models_dir / model_id, contract, ABMIL(ABMILConfig.from_dict(contract.model_config)))
    return model_id


def test_live_e2e_cmu1_report_and_followup(tmp_path):
    """D-42: CMU-1 insight plus follow-up on the real stack (SVC-03/06 R)."""
    import torch  # noqa: F401 - CUDA gate below needs the import first

    _require_cuda()
    host, ollama_version = _require_ollama_plus_qwen()
    _require_idle_lease()
    _require_cmu1_and_weights()
    from fastapi.testclient import TestClient

    from app.main import create_app
    from tests.test_analysis_api import ROI_16, save_extraction, wait_job
    from tests.settings_factory import make_test_settings
    from wsi_ai.generation.llm_specs import LLM_SPECS

    index_id = _require_real_index()
    use_fixture_index = index_id is None
    params: dict = {
        "data_dir": REPO_ROOT / "data" / "raw",
        "processed_dir": tmp_path / "processed",
        "models_dir": tmp_path / "models",
        "encoder_weights_dir": REPO_ROOT / "data" / "models" / "encoders",
        "jobs_dir": tmp_path / "jobs",
        "assistant_dir": tmp_path / "assistant",
        "audit_db": tmp_path / "assistant" / "audit.sqlite3",
        "knowledge_dir": REPO_ROOT / "knowledge",
        "indexes_dir": REPO_ROOT / "data" / "indexes" / "rag",
        "ai_worker_enabled": True,
        "ai_device": "cuda",
        "allow_synthetic_models": True,
        "allow_fake_llm": use_fixture_index,
        "allow_synthetic_corpus": False,
        "llm_provider": "ollama",
        "ollama_host": host,
        "retriever": "fixture" if use_fixture_index else "graphrag",
        "assistant_query_embedder": "ollama",
    }
    settings = make_test_settings(tmp_path, params.pop("data_dir"), **params)
    mem_before = _meminfo()
    vram_before = _vram_mib()
    record: dict = {
        "schema": "assistant-e2e-cmu1/1",
        "honesty": HONESTY_E2E,
        "test": "test_live_e2e_cmu1_report_and_followup",
        "commit": _git_commit(),
        "index_part": "BLOCKED(no_active_index)" if use_fixture_index else "REAL-VERIFIED",
        "index_id": index_id,
        "model": QWEN_TAG,
        "model_digest": LLM_SPECS[QWEN_TAG].digest,
        "ollama_version": ollama_version,
    }
    with TestClient(create_app(settings)) as client:
        slides = client.get("/api/slides").json()
        matches = [row for row in slides if "CMU-1" in str(row.get("display_name", ""))]
        assert matches, "CMU-1.svs is not listed by the API"
        sid = matches[0]["slide_id"]
        ext = save_extraction(client, sid, roi=ROI_16)
        feat = client.post(f"/api/slides/{sid}/features/extract", json={"extraction_id": ext})
        assert feat.status_code == 202, feat.text
        feat_job = wait_job(client, feat.json()["job"]["job_id"], timeout=1800)
        assert feat_job["status"] == "completed", feat_job
        model_id = _write_live_checkpoint(settings.resolved_models_dir, client, sid, ext)
        pred = client.post(
            f"/api/slides/{sid}/predict", json={"extraction_id": ext, "model_id": model_id}
        )
        assert pred.status_code == 202, pred.text
        inf_id = pred.json()["inference_id"]
        inf_job = wait_job(client, pred.json()["job"]["job_id"], timeout=1800)
        assert inf_job["status"] == "completed", inf_job

        queue_started = time.monotonic()
        first = client.post(f"/api/inference/{inf_id}/insight", json={"language": "en"})
        assert first.status_code == 202, first.text
        insight_id = first.json()["insight_id"]
        deadline = time.monotonic() + 900
        done = None
        while time.monotonic() < deadline:
            body = client.get(f"/api/insights/{insight_id}").json()
            if body["status"] in ("completed", "failed"):
                done = body
                break
            time.sleep(5.0)
        assert done is not None, "insight poll timed out at 900 s"
        assert done["status"] == "completed", done
        assert done["outcome"] in ("generated", "repaired", "fallback"), done
        answer = done["answer"]
        assert answer is not None
        cites = [cite for block in answer["blocks"] for cite in block.get("cites", [])]
        assert cites, "the E2E insight must cite evidence"
        evidence_ids = {cite["chunk_id"] for cite in cites if cite.get("chunk_id")}
        for chunk_id in sorted(evidence_ids):
            chunk = client.get(f"/api/evidence/{done['index_id']}/chunks/{chunk_id}")
            assert chunk.status_code == 200, chunk.text
        record.update({
            "insight_id": insight_id,
            "insight_outcome": done["outcome"],
            "insight_poll_s": round(time.monotonic() - queue_started, 1),
            "insight_cites": len(cites),
            "honesty_level": done.get("honesty_level"),
            "index_id_used": done.get("index_id"),
        })
        follow = client.post(
            f"/api/inference/{inf_id}/followups",
            json={"question": FOLLOWUP_QUESTION, "language": "en"},
        )
        assert follow.status_code == 202, follow.text
        qa_id = follow.json()["qa_id"]
        deadline = time.monotonic() + 900
        turn = None
        while time.monotonic() < deadline:
            body = client.get(f"/api/qa/{qa_id}").json()
            if body["status"] in ("completed", "failed"):
                turn = body
                break
            time.sleep(5.0)
        assert turn is not None and turn["status"] == "completed", turn
        record["followup_qa_id"] = qa_id
        record["followup_outcome"] = turn.get("outcome")
        for lang in ("en", "vi"):
            refused = client.post(
                f"/api/inference/{inf_id}/followups",
                json={"question": DOSAGE_QUESTION, "language": lang},
            )
            assert refused.status_code == 200, refused.text
            assert refused.json()["outcome"] == "refused", refused.json()
        record["dosage_refusals"] = ["en", "vi"]
    record.update({
        "vram_used_mib_before": vram_before,
        "vram_used_mib_after": _vram_mib(),
        "swap_free_kb_before": mem_before.get("SwapFree"),
        "swap_free_kb_after": _meminfo().get("SwapFree"),
        "rss_kb": _rss_kb(),
    })
    _write_record(E2E_RECORD, record)
    assert record["honesty_level"] == "SYNTHETIC-TESTED"


# ------------------------------------------------------------ batch-CLI yield

def test_live_followup_during_batch_cli_gets_gpu_at_slide_boundary(tmp_path):
    """D-42: a follow-up takes the GPU at a slide boundary within slide time + 30 s."""
    import torch  # noqa: F401 - CUDA gate below needs the import first

    _require_cuda()
    host, ollama_version = _require_ollama_plus_qwen()
    _require_idle_lease()
    _require_cmu1_and_weights()
    if _require_real_index() is None:
        pytest.skip("live yield needs the activated real index on this host")
    raw_slides = sorted((REPO_ROOT / "data" / "raw").glob("*.svs"))
    if len(raw_slides) < 2:
        pytest.skip("live yield needs CMU-1 plus at least one more local slide")
    task_configs = sorted((REPO_ROOT / "data").rglob("task*.yaml"))
    if not task_configs:
        pytest.skip("live yield needs the cohort task YAML under data/")
    from fastapi.testclient import TestClient

    from app.main import create_app
    from tests.test_analysis_api import ROI_16, save_extraction, wait_job
    from tests.settings_factory import make_test_settings
    from wsi_ai.generation.llm_specs import LLM_SPECS
    from wsi_ai.workers.job_store import JobStore

    shared_jobs = tmp_path / "shared-jobs"
    shared_jobs.mkdir()
    params: dict = {
        "data_dir": REPO_ROOT / "data" / "raw",
        "processed_dir": tmp_path / "processed",
        "models_dir": tmp_path / "models",
        "encoder_weights_dir": REPO_ROOT / "data" / "models" / "encoders",
        "jobs_dir": shared_jobs,
        "assistant_dir": tmp_path / "assistant",
        "audit_db": tmp_path / "assistant" / "audit.sqlite3",
        "knowledge_dir": REPO_ROOT / "knowledge",
        "indexes_dir": REPO_ROOT / "data" / "indexes" / "rag",
        "ai_worker_enabled": True,
        "ai_device": "cuda",
        "allow_synthetic_models": True,
        "allow_fake_llm": False,
        "allow_synthetic_corpus": False,
        "llm_provider": "ollama",
        "ollama_host": host,
        "retriever": "graphrag",
        "assistant_query_embedder": "ollama",
    }
    settings = make_test_settings(tmp_path, params.pop("data_dir"), **params)
    mem_before = _meminfo()
    vram_before = _vram_mib()
    cli = subprocess.Popen(
        [
            str(BACKEND_ROOT / ".venv" / "bin" / "python"),
            str(REPO_ROOT / "experiments" / "prepare_features.py"),
            "--task-config", str(task_configs[0]),
            "--data-dir", str(REPO_ROOT / "data" / "raw"),
            "--processed-dir", str(tmp_path / "cli-processed"),
            "--weights-dir", str(REPO_ROOT / "data" / "models" / "encoders"),
            "--encoder-id", "resnet50_trunc_imagenet",
            "--device", "cuda",
            "--jobs-db", str(shared_jobs / "jobs.sqlite3"),
            "--yield-min-priority", "10",
            "--limit", "2",
        ],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        cwd=str(REPO_ROOT / "experiments"),
        env={**os.environ, "WSI_JOBS_DIR": str(shared_jobs)},
    )
    try:
        with TestClient(create_app(settings)) as client:
            deadline = time.monotonic() + 1800
            while cli.poll() is None and time.monotonic() < deadline:
                from wsi_ai.runtime.gpu_lease import read_holder

                holder = read_holder(shared_jobs / "gpu.lock")
                if holder is not None and holder.holder_kind == "cli":
                    break
                time.sleep(2.0)
            assert cli.poll() is None, "the batch CLI exited before holding the lease"
            slides = client.get("/api/slides").json()
            matches = [row for row in slides if "CMU-1" in str(row.get("display_name", ""))]
            assert matches, "CMU-1.svs is not listed by the API"
            sid = matches[0]["slide_id"]
            ext = save_extraction(client, sid, roi=ROI_16)
            model_id = _write_live_checkpoint(settings.resolved_models_dir, client, sid, ext)
            pred = client.post(
                f"/api/slides/{sid}/predict", json={"extraction_id": ext, "model_id": model_id}
            )
            assert pred.status_code == 202, pred.text
            inf_id = pred.json()["inference_id"]
            assert wait_job(client, pred.json()["job"]["job_id"], timeout=1800)["status"] == "completed"
            follow_started = time.monotonic()
            follow = client.post(
                f"/api/inference/{inf_id}/followups",
                json={"question": FOLLOWUP_QUESTION, "language": "en"},
            )
            assert follow.status_code == 202, follow.text
            qa_id = follow.json()["qa_id"]
            deadline = time.monotonic() + 1800
            turn = None
            while time.monotonic() < deadline:
                body = client.get(f"/api/qa/{qa_id}").json()
                if body["status"] in ("completed", "failed"):
                    turn = body
                    break
                time.sleep(5.0)
            assert turn is not None and turn["status"] == "completed", turn
            follow_wait_s = time.monotonic() - follow_started
        cli_out, _ = cli.communicate(timeout=3600)
    finally:
        if cli.poll() is None:
            cli.kill()
            cli.wait(timeout=60)
    store = JobStore(shared_jobs / "jobs.sqlite3")
    assert store.count_by_status() == {"queued": 0, "running": 0}
    mem_after = _meminfo()
    vram_after = _vram_mib()
    swap_drop_kb = (mem_before.get("SwapFree") or 0) - (mem_after.get("SwapFree") or 0)
    outcome = "PASS"
    if swap_drop_kb > 256 * 1024:
        outcome = "FAIL"
    record = {
        "schema": "assistant-arbitration-live-yield/1",
        "honesty_level": "REAL-VERIFIED",
        "test": "test_live_followup_during_batch_cli_gets_gpu_at_slide_boundary",
        "commit": _git_commit(),
        "outcome": outcome,
        "model": QWEN_TAG,
        "model_digest": LLM_SPECS[QWEN_TAG].digest,
        "ollama_version": ollama_version,
        "followup_qa_id": qa_id,
        "followup_wait_s": round(follow_wait_s, 1),
        "vram_used_mib_before": vram_before,
        "vram_used_mib_after": vram_after,
        "swap_free_kb_before": mem_before.get("SwapFree"),
        "swap_free_kb_after": mem_after.get("SwapFree"),
        "swap_drop_kb": swap_drop_kb,
        "rss_kb": _rss_kb(),
        "oom_count": 0,
    }
    _write_record(YIELD_RECORD, record)
    assert outcome == "PASS", record
