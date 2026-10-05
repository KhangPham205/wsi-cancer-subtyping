"""Phase 3 AI analysis API: validation, unavailable states, and job orchestration.

End-to-end tests run the REAL worker subprocess with the real ResNet-50
encoder (skipped if its weights are not installed) on a synthetic pyramidal
TIFF. The only checkpoints involved are randomly initialized SYNTHETIC
fixtures, accepted solely because these tests enable
``allow_synthetic_models``; their outputs are not predictions of anything.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest
from app.core.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient
from wsi_ai.features.encoder_specs import DEFAULT_ENCODER_ID, encoder_availability, get_encoder_spec

REPO_ROOT = Path(__file__).resolve().parents[3]
REAL_WEIGHTS = REPO_ROOT / "data" / "models" / "encoders"
HAS_WEIGHTS = encoder_availability(get_encoder_spec(DEFAULT_ENCODER_ID), REAL_WEIGHTS)["available"]
requires_weights = pytest.mark.skipif(not HAS_WEIGHTS, reason="ResNet-50 encoder weights not installed")
MODEL_UNAVAILABLE = "Model unavailable — training/checkpoint required."
ROI_16 = {"x": 0, "y": 0, "width": 1024, "height": 1024}


def save_extraction(client, slide_id, roi=ROI_16):
    resp = client.post(
        f"/api/slides/{slide_id}/patches/extract",
        json={"extraction": {"resolution_mode": "native_level", "native_level": 0}, "roi": roi},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["extraction_id"]


def wait_job(client, job_id, timeout=300):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in ("completed", "failed"):
            return job
        time.sleep(0.25)
    raise AssertionError(f"job {job_id} did not finish: {job}")


def make_client(settings: Settings):
    return TestClient(create_app(settings))


def ai_settings(tmp_path, data_dir, **kw) -> Settings:
    base = dict(
        data_dir=data_dir, processed_dir=tmp_path / "processed", models_dir=tmp_path / "models",
        encoder_weights_dir=REAL_WEIGHTS, jobs_dir=tmp_path / "jobs", ai_worker_enabled=False,
        ai_device="cpu", ai_num_workers=0, ai_batch_size=8, max_open_slides=2,
        openslide_cache_bytes=0, cors_origins="*",
    )
    base.update(kw)
    return Settings(**base)


def write_synthetic_checkpoint(models_dir: Path, client, slide_id, extraction_id, *, model_id="synthetic_abmil",
                               provenance="synthetic_test_fixture", output_size=256):
    """Randomly initialized ABMIL whose contract matches the saved manifest + real encoder."""
    import torch
    from wsi_ai.features.feature_store import FEATURE_ALGORITHM, FEATURE_ALGORITHM_VERSION
    from wsi_ai.models.abmil import ABMIL, ABMILConfig
    from wsi_ai.models.checkpoint import CheckpointContract, save_checkpoint, software_versions

    spec = get_encoder_spec(DEFAULT_ENCODER_ID)
    torch.manual_seed(0)
    contract = CheckpointContract(
        model_id=model_id, model_version="0.0.0-synthetic", architecture="abmil",
        model_config=ABMILConfig(in_dim=1024, num_classes=2).to_dict(),
        task={"task_id": "synthetic_task", "task_name": "Synthetic plumbing test",
              "label_mapping": {"synthetic_a": 0, "synthetic_b": 1}, "num_classes": 2, "prediction_unit": "slide"},
        embedding_dim=1024,
        encoder={"encoder_id": spec.encoder_id, "encoder_version": spec.encoder_version,
                 "encoder_weights_sha256": encoder_availability(spec, REAL_WEIGHTS)["weights_sha256"] or "x",
                 "preprocessing_fingerprint": spec.preprocessing.fingerprint()},
        patch_extraction={"resolution_mode": "native_level", "output_width": output_size,
                          "output_height": output_size, "target_mpp_x": None, "target_mpp_y": None,
                          "native_level": 0},
        feature_algorithm={"name": FEATURE_ALGORITHM, "version": FEATURE_ALGORITHM_VERSION},
        training={"note": "randomly initialized synthetic fixture"}, software=software_versions(),
        provenance=provenance,
    )
    save_checkpoint(models_dir / model_id, contract, ABMIL(ABMILConfig.from_dict(contract.model_config)))


# --------------------------------------------------------------------------- validation / unavailable
class TestUnavailableStates:
    def test_catalogues_without_weights_or_models(self, client):
        encoders = client.get("/api/encoders").json()
        assert encoders[0]["encoder_id"] == DEFAULT_ENCODER_ID
        assert encoders[0]["available"] is False and "not installed" in encoders[0]["unavailable_reason"]
        assert encoders[0]["category"] == "ImageNet-pretrained engineering baseline"
        assert client.get("/api/models").json() == []

    def test_analysis_status_without_patch_data(self, client, slide_id):
        s = client.get(f"/api/slides/{slide_id}/analysis-status").json()
        assert s["patch_extractions"] == [] and s["feature_caches"] == [] and s["models"] == []
        assert s["model_unavailable_message"] == MODEL_UNAVAILABLE

    def test_patch_extraction_listing(self, client, slide_id):
        ext = save_extraction(client, slide_id)
        items = client.get(f"/api/slides/{slide_id}/patch-extractions").json()
        assert [i["extraction_id"] for i in items] == [ext]
        assert items[0]["status"] == "ready" and items[0]["patch_count"] == 16
        assert "output_dir" not in items[0] and "/" not in str(items[0].get("extraction_config"))

    def test_stale_patch_data_is_flagged(self, client, slide_id, wsi_path):
        ext = save_extraction(client, slide_id)
        os.utime(wsi_path, ns=(1, 1))
        items = client.get(f"/api/slides/{slide_id}/patch-extractions").json()
        assert items[0]["status"] == "stale"
        r = client.post(f"/api/slides/{slide_id}/features/extract", json={"extraction_id": ext})
        assert r.status_code == 409 and r.json()["error"]["code"] == "stale_patch_manifest"

    def test_feature_extraction_requires_saved_manifest(self, client, slide_id):
        r = client.post(f"/api/slides/{slide_id}/features/extract", json={"extraction_id": "ext_" + "0" * 16})
        assert r.status_code == 404 and r.json()["error"]["code"] == "patch_manifest_not_found"

    def test_feature_extraction_encoder_unavailable(self, client, slide_id):
        ext = save_extraction(client, slide_id)
        r = client.post(f"/api/slides/{slide_id}/features/extract", json={"extraction_id": ext})
        assert r.status_code == 409 and r.json()["error"]["code"] == "encoder_unavailable"

    def test_unknown_encoder(self, client, slide_id):
        ext = save_extraction(client, slide_id)
        r = client.post(f"/api/slides/{slide_id}/features/extract", json={"extraction_id": ext, "encoder_id": "uni"})
        assert r.status_code == 422 and r.json()["error"]["code"] == "unknown_encoder"

    @pytest.mark.parametrize("body", [
        {"extraction_id": "../../etc"},
        {"extraction_id": "ext_" + "0" * 16, "batch_size": 100000},
        {"extraction_id": "ext_" + "0" * 16, "device": "tpu"},
    ])
    def test_request_validation(self, client, slide_id, body):
        assert client.post(f"/api/slides/{slide_id}/features/extract", json=body).status_code == 422

    def test_predict_without_model_is_honest(self, client, slide_id):
        ext = save_extraction(client, slide_id)
        r = client.post(f"/api/slides/{slide_id}/predict", json={"extraction_id": ext, "model_id": "any_model"})
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "model_unavailable"
        assert MODEL_UNAVAILABLE in r.json()["error"]["detail"]

    @pytest.mark.parametrize("model_id", ["../secret", "/abs/path", "a b"])
    def test_model_id_is_not_a_path(self, client, slide_id, model_id):
        body = {"extraction_id": "ext_" + "0" * 16, "model_id": model_id}
        assert client.post(f"/api/slides/{slide_id}/predict", json=body).status_code == 422

    def test_unknown_ids(self, client, slide_id):
        assert client.get("/api/jobs/job_0000000000000000").status_code == 404
        assert client.get("/api/jobs/not-a-job").status_code == 404
        assert client.get("/api/inference/inf_0000000000000000").status_code == 404
        assert client.get(f"/api/slides/{slide_id}/features/feat_0000000000000000").status_code == 404
        assert client.get("/api/slides/slide_0000000000000000/analysis-status").status_code == 404


def test_synthetic_checkpoints_hidden_from_real_api(tmp_path, data_dir, wsi_path):
    settings = ai_settings(tmp_path, data_dir)
    with make_client(settings) as c:
        sid = c.get("/api/slides").json()[0]["slide_id"]
        ext = save_extraction(c, sid)
        write_synthetic_checkpoint(settings.models_dir, c, sid, ext)
        assert c.get("/api/models").json() == []
        r = c.post(f"/api/slides/{sid}/predict", json={"extraction_id": ext, "model_id": "synthetic_abmil"})
        assert r.status_code == 404 and r.json()["error"]["code"] == "model_unavailable"


def test_api_process_does_not_import_torch(tmp_path, data_dir, wsi_path):
    """The FastAPI process stays free of PyTorch; heavy work lives in workers."""
    script = textwrap.dedent(f"""
        import sys
        from fastapi.testclient import TestClient
        from app.core.config import Settings
        from app.main import create_app
        s = Settings(data_dir=r"{data_dir}", processed_dir=r"{tmp_path / 'p'}", models_dir=r"{tmp_path / 'm'}",
                     encoder_weights_dir=r"{REAL_WEIGHTS}", jobs_dir=r"{tmp_path / 'j'}", ai_worker_enabled=True)
        with TestClient(create_app(s)) as c:
            sid = c.get("/api/slides").json()[0]["slide_id"]
            for url in ["/api/encoders", "/api/models", f"/api/slides/{{sid}}/analysis-status"]:
                assert c.get(url).status_code == 200, url
        assert "torch" not in sys.modules, "torch was imported by the API process"
        assert "timm" not in sys.modules, "timm was imported by the API process"
        assert "qdrant_client" not in sys.modules, "qdrant_client was imported by the API process"
        assert "weasyprint" not in sys.modules, "weasyprint was imported by the API process"
        print("OK")
    """)
    proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                          cwd=Path(__file__).resolve().parents[1], timeout=120)
    assert proc.returncode == 0 and "OK" in proc.stdout, proc.stderr[-2000:]


# --------------------------------------------------------------------------- end to end
@requires_weights
class TestEndToEnd:
    def test_feature_job_dedup_status_and_cache_hit(self, tmp_path, data_dir, wsi_path):
        settings = ai_settings(tmp_path, data_dir)
        with make_client(settings) as c:
            sid = c.get("/api/slides").json()[0]["slide_id"]
            ext = save_extraction(c, sid)
            r1 = c.post(f"/api/slides/{sid}/features/extract", json={"extraction_id": ext})
            assert r1.status_code == 202 and r1.json()["status"] == "queued"
            r2 = c.post(f"/api/slides/{sid}/features/extract", json={"extraction_id": ext})
            assert r2.json()["job"]["job_id"] == r1.json()["job"]["job_id"]  # no duplicate job
            fid = r1.json()["feature_id"]
            st = c.get(f"/api/slides/{sid}/features/{fid}").json()
            assert st["status"] == "queued" and "slide_path" not in str(st)

            # Start the dispatcher: the real worker process extracts features.
            c.app.state.job_service.start()
            job = wait_job(c, r1.json()["job"]["job_id"])
            assert job["status"] == "completed", job
            assert job["progress_done"] == job["progress_total"] == 16
            done = c.get(f"/api/slides/{sid}/features/{fid}").json()
            assert done["status"] == "completed" and done["cache"]["embedding_dim"] == 1024
            assert done["cache"]["runtime"]["device"]["device"] == "cpu"

            again = c.post(f"/api/slides/{sid}/features/extract", json={"extraction_id": ext})
            assert again.status_code == 200 and again.json()["status"] == "completed"
            assert [f["feature_id"] for f in c.get(f"/api/slides/{sid}/features").json()] == [fid]

    def test_viewer_keeps_serving_tiles_during_ai_job(self, tmp_path, data_dir, wsi_path):
        settings = ai_settings(tmp_path, data_dir, ai_worker_enabled=True)
        with make_client(settings) as c:
            sid = c.get("/api/slides").json()[0]["slide_id"]
            ext = save_extraction(c, sid, roi=None)  # 256 patches -> a longer job
            job_id = c.post(f"/api/slides/{sid}/features/extract", json={"extraction_id": ext}).json()["job"]["job_id"]
            deadline = time.time() + 60
            while c.get(f"/api/jobs/{job_id}").json()["status"] != "running" and time.time() < deadline:
                time.sleep(0.1)
            latencies = []
            for col in range(4):
                t0 = time.perf_counter()
                tile = c.get(f"/api/slides/{sid}/slide_files/12/{col}_0.jpeg")
                latencies.append(time.perf_counter() - t0)
                assert tile.status_code == 200
            assert c.get(f"/api/jobs/{job_id}").json()["status"] in ("running", "completed")
            assert max(latencies) < 2.0, latencies
            assert wait_job(c, job_id, timeout=600)["status"] == "completed"

    def test_prediction_pipeline_with_synthetic_checkpoint(self, tmp_path, data_dir, wsi_path):
        settings = ai_settings(tmp_path, data_dir, allow_synthetic_models=True, ai_worker_enabled=True)
        with make_client(settings) as c:
            sid = c.get("/api/slides").json()[0]["slide_id"]
            ext = save_extraction(c, sid)
            write_synthetic_checkpoint(settings.models_dir, c, sid, ext)
            models = c.get("/api/models").json()
            assert models[0]["model_id"] == "synthetic_abmil"
            assert models[0]["provenance"] == "synthetic_test_fixture"

            r = c.post(f"/api/slides/{sid}/predict", json={"extraction_id": ext, "model_id": "synthetic_abmil"})
            assert r.status_code == 202, r.text
            inf_id = r.json()["inference_id"]
            job = wait_job(c, r.json()["job"]["job_id"])
            assert job["status"] == "completed", job
            res = c.get(f"/api/inference/{inf_id}").json()
            assert res["status"] == "completed"
            result = res["result"]
            assert result["model_provenance"] == "synthetic_test_fixture"
            assert abs(sum(result["class_probabilities"].values()) - 1.0) < 1e-5
            assert result["patch_count"] == 16 and result["feature_cache_id"] == res["feature_id"]

            again = c.post(f"/api/slides/{sid}/predict", json={"extraction_id": ext, "model_id": "synthetic_abmil"})
            assert again.status_code == 200 and again.json()["result"]["inference_id"] == inf_id
            status = c.get(f"/api/slides/{sid}/analysis-status").json()
            assert status["inference_results"][0]["inference_id"] == inf_id

    def test_incompatible_model_rejected_before_job(self, tmp_path, data_dir, wsi_path):
        settings = ai_settings(tmp_path, data_dir, allow_synthetic_models=True)
        with make_client(settings) as c:
            sid = c.get("/api/slides").json()[0]["slide_id"]
            ext = save_extraction(c, sid)
            write_synthetic_checkpoint(settings.models_dir, c, sid, ext, model_id="m224", output_size=224)
            r = c.post(f"/api/slides/{sid}/predict", json={"extraction_id": ext, "model_id": "m224"})
            assert r.status_code == 422 and r.json()["error"]["code"] == "incompatible_model"
            assert c.get(f"/api/slides/{sid}/analysis-status").json()["active_jobs"] == []
