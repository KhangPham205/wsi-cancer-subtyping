"""Slide upload and delete (Phase 23)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from wsi_ai.inference.synthetic_fixture import write_synthetic_inference
from wsi_ai.workers.job_kinds import JOB_INFERENCE

from app.main import create_app
from app.services import upload_service
from app.services.upload_service import stored_name
from tests.conftest import make_pyramidal_tiff


@pytest.fixture(scope="module")
def slide_bytes(tmp_path_factory) -> bytes:
    return make_pyramidal_tiff(tmp_path_factory.mktemp("src") / "s.tif", base=1024, num_levels=2).read_bytes()


def _upload(client: TestClient, body: bytes, name: str = "case 1.tif"):
    return client.post("/api/uploads", headers={"X-Upload-Filename": quote(name)}, content=body)


def _code(resp) -> str:
    return resp.json()["error"]["code"]


def _leftovers(data_dir: Path) -> list[str]:
    folder = data_dir / "uploads"
    return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []


# ------------------------------------------------------------------ upload
def test_uploaded_slide_is_listed_and_opens(client, data_dir, slide_bytes) -> None:
    resp = _upload(client, slide_bytes, "ca phổi 1.tif")
    assert resp.status_code == 201, resp.text
    slide = resp.json()
    assert (slide["display_name"], slide["can_delete"], slide["status"]) == ("ca phổi 1", True, "ready")
    assert [s["slide_id"] for s in client.get("/api/slides").json()] == [slide["slide_id"]]
    assert client.get(f"/api/slides/{slide['slide_id']}").json()["width"] == 1024
    assert (data_dir / "uploads" / "ca phổi 1.tif").read_bytes() == slide_bytes
    assert _leftovers(data_dir) == ["ca phổi 1.tif"]


@pytest.mark.parametrize("body, status, code", [
    (b"not a slide" * 100, 422, "slide_unsupported"),
    (b"", 400, "upload_incomplete"),
])
def test_unreadable_file_is_refused_and_removed(client, data_dir, body, status, code) -> None:
    resp = _upload(client, body)
    assert (resp.status_code, _code(resp)) == (status, code)
    assert str(data_dir) not in resp.text
    assert _leftovers(data_dir) == []


def test_truncated_slide_is_refused(client, data_dir, slide_bytes) -> None:
    assert _upload(client, slide_bytes[: len(slide_bytes) // 2]).status_code >= 400
    assert _leftovers(data_dir) == []


def test_short_body_is_refused(client, data_dir, slide_bytes) -> None:
    """The connection ended early: fewer bytes than announced."""
    resp = client.post("/api/uploads", content=iter([slide_bytes[:5000]]),
                       headers={"X-Upload-Filename": "a.tif", "Content-Length": str(len(slide_bytes))})
    assert _code(resp) == "upload_incomplete"
    assert _leftovers(data_dir) == []


def test_size_must_be_announced(client, slide_bytes) -> None:
    resp = client.post("/api/uploads", headers={"X-Upload-Filename": "a.tif"}, content=iter([slide_bytes]))
    assert _code(resp) == "upload_incomplete"


def test_check_and_upload_give_the_same_refusals(client, slide_bytes, monkeypatch) -> None:
    def both(name: str, size: int, body: bytes) -> str:
        check = client.post("/api/uploads/check", json={"filename": name, "size_bytes": size})
        upload = _upload(client, body, name)
        assert (check.status_code, _code(check)) == (upload.status_code, _code(upload))
        return _code(check)

    n = len(slide_bytes)
    assert client.post("/api/uploads/check", json={"filename": "a.tif", "size_bytes": n}).json() == {"stored_name": "a.tif"}
    assert both("notes.pdf", n, slide_bytes) == "slide_unsupported"
    assert _upload(client, slide_bytes, "a.tif").status_code == 201
    assert both("A.tif", n, slide_bytes) == "slide_exists"
    monkeypatch.setattr(upload_service, "FREE_SPACE_RESERVE_BYTES", 10**18)
    assert both("b.tif", n, slide_bytes) == "insufficient_storage"
    monkeypatch.setattr(client.app.state.upload_service, "max_upload_bytes", 10)
    assert both("b.tif", n, slide_bytes) == "upload_too_large"


@pytest.mark.parametrize("raw, stored", [
    ("../../etc/x.svs", "x.svs"),
    ("C:\\slides\\ca phổi.SVS", "ca phổi.SVS"),
    (".hidden.svs", "hidden.svs"),
    ("a\x00b\n:c.tiff", "ab_c.tiff"),
])
def test_stored_name_is_safe(raw, stored) -> None:
    assert stored_name(raw) == stored


@pytest.mark.parametrize("raw", ["", ".svs", "../.svs", "x" * 300 + ".svs", "/"])
def test_unusable_names_are_refused(client, raw) -> None:
    assert client.post("/api/uploads/check", json={"filename": raw or " ", "size_bytes": 5}).status_code == 422


# ------------------------------------------------------------------ delete
def test_delete_removes_everything_derived_from_the_slide(settings, data_dir, tmp_path, slide_bytes) -> None:
    settings = settings.model_copy(update={"allow_synthetic_models": True})
    with TestClient(create_app(settings)) as client:
        slide_id = _upload(client, slide_bytes).json()["slide_id"]
        write_synthetic_inference(
            slide_path=data_dir / "uploads" / "case 1.tif", data_dir=data_dir,
            processed_dir=settings.resolved_processed_dir, models_dir=settings.resolved_models_dir,
        )
        client.get(f"/api/slides/{slide_id}/thumbnail.jpg")
        jobs = client.app.state.job_service.store
        job, _ = jobs.submit(JOB_INFERENCE, slide_id, "inf_" + "1" * 16, {})
        jobs.cancel(job.job_id)
        log = client.app.state.job_service.logs_dir / f"{job.job_id}.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("x")
        conversation = client.app.state.assistant_store.get_or_create_conversation(
            inference_id="inf_" + "1" * 16, slide_id=slide_id, language="en"
        )

        assert client.delete(f"/api/slides/{slide_id}").status_code == 204

        assert client.get("/api/slides").json() == []
        assert client.get(f"/api/slides/{slide_id}").status_code == 404
        assert _leftovers(data_dir) == []
        assert not (settings.resolved_processed_dir / slide_id).exists()
        assert jobs.list_jobs(slide_id) == [] and not log.exists()
        assert client.app.state.assistant_store.get_conversation(conversation["conversation_id"]) is None
        assert _upload(client, slide_bytes).status_code == 201  # the name is free again


def test_only_uploaded_slides_can_be_deleted(client, slide_id, wsi_path) -> None:
    resp = client.delete(f"/api/slides/{slide_id}")
    assert (resp.status_code, _code(resp)) == (403, "slide_not_deletable")
    assert wsi_path.exists()
    assert client.get("/api/slides").json()[0]["can_delete"] is False


def test_a_slide_in_use_by_a_job_is_kept(client, data_dir, slide_bytes) -> None:
    slide_id = _upload(client, slide_bytes).json()["slide_id"]
    jobs = client.app.state.job_service.store
    job, _ = jobs.submit(JOB_INFERENCE, slide_id, "inf_" + "1" * 16, {})
    assert _code(client.delete(f"/api/slides/{slide_id}")) == "slide_busy"
    assert client.get(f"/api/slides/{slide_id}").status_code == 200
    jobs.cancel(job.job_id)
    assert client.delete(f"/api/slides/{slide_id}").status_code == 204


def test_a_cancelled_worker_still_blocks_until_its_process_is_gone(client, slide_bytes) -> None:
    slide_id = _upload(client, slide_bytes).json()["slide_id"]
    service = client.app.state.job_service
    job, _ = service.store.submit(JOB_INFERENCE, slide_id, "inf_" + "1" * 16, {})
    service._orphans[job.job_id] = (1, "gpu")
    service.store.cancel(job.job_id)
    assert _code(client.delete(f"/api/slides/{slide_id}")) == "slide_busy"
    del service._orphans[job.job_id]
    assert client.delete(f"/api/slides/{slide_id}").status_code == 204


def test_a_job_accepted_during_the_delete_puts_the_slide_back(client, slide_bytes, monkeypatch) -> None:
    slide_id = _upload(client, slide_bytes).json()["slide_id"]
    service = client.app.state.upload_service
    real, calls = service._require_idle, []

    def late_job(sid: str) -> None:
        calls.append(sid)
        if len(calls) == 2:
            client.app.state.job_service.store.submit(JOB_INFERENCE, sid, "inf_" + "2" * 16, {})
        real(sid)

    monkeypatch.setattr(service, "_require_idle", late_job)
    assert _code(client.delete(f"/api/slides/{slide_id}")) == "slide_busy"
    assert client.get(f"/api/slides/{slide_id}").status_code == 200


def test_start_up_finishes_what_a_crash_interrupted(settings, data_dir, slide_bytes) -> None:
    with TestClient(create_app(settings)) as client:
        slide_id = _upload(client, slide_bytes).json()["slide_id"]
    uploads = data_dir / "uploads"
    (uploads / "case 1.tif").rename(uploads / f".deleting-{slide_id}")
    (uploads / ".upload-abc.part").write_bytes(b"half")
    derived = settings.resolved_processed_dir / slide_id
    derived.mkdir()
    (derived / "x.json").write_text(json.dumps({}))
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/slides").json() == []
    assert _leftovers(data_dir) == [] and not derived.exists()


def test_a_linked_slide_is_never_deleted(client, data_dir, wsi_path) -> None:
    (data_dir / "uploads").mkdir()
    (data_dir / "uploads" / "link.tif").symlink_to(wsi_path)
    for slide in client.get("/api/slides").json():
        assert client.delete(f"/api/slides/{slide['slide_id']}").status_code == 403
    assert wsi_path.exists()
    shutil.rmtree(data_dir / "uploads")
