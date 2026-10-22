"""Report API: create/get/pdf/list/delete plus the R-47 gate (15-03 Task 4, D-41..D-44, D-56..D-59).

Fake-component tests run the real worker (synthetic models, fake LLM,
fixture retriever). The R-47 cases run with production-like settings
(test_mode false: no fake LLM, no fixture retriever — reports make no LLM
call) over trained-provenance fixtures, additionally parametrised over the
shared ``inference_pipeline_versions.json`` cases. All directories resolve
under tmp (R-40); the file ends with the privacy scan plus schema walk
(XR-11) and the 0-hit gate-delegation grep (XR-07).
"""

from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.assistant_fixtures import (
    seed_assistant_settings,
    seed_synthetic_inference,
    seed_trained_variant,
)
from wsi_ai.privacy import scan_public_payload

_BANNED_KEY = re.compile(r"^(raw.*|.*_raw|spec|path|.*_path|host|pid)$")


@pytest.fixture
def settings(tmp_path, data_dir):
    return seed_assistant_settings(tmp_path, data_dir)


@pytest.fixture
def app(settings):
    return create_app(settings)


@pytest.fixture
def client(app):
    with TestClient(app) as handle:
        yield handle


@pytest.fixture
def seed(settings, data_dir, wsi_path, slide_id):
    settings.resolved_processed_dir.mkdir(parents=True, exist_ok=True)
    settings.resolved_models_dir.mkdir(parents=True, exist_ok=True)
    fixture = seed_synthetic_inference(
        slide_path=wsi_path,
        data_dir=data_dir,
        processed_dir=settings.resolved_processed_dir,
        models_dir=settings.resolved_models_dir,
    )
    return {"slide_id": slide_id, "fixture": fixture}


def _inf(seed: dict) -> str:
    return seed["fixture"].inference_id


def _poll_report(client: TestClient, report_id: str, timeout: float = 300.0) -> dict:
    deadline = time.monotonic() + timeout
    while True:
        resp = client.get(f"/api/reports/{report_id}")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        if body["status"] in ("completed", "failed"):
            return body
        assert time.monotonic() < deadline, f"poll timeout on {report_id}: {body}"
        time.sleep(1.0)


def _gen_insight(client: TestClient, inf_id: str, language: str = "en") -> dict:
    first = client.post(f"/api/inference/{inf_id}/insight", json={"language": language})
    assert first.status_code in (200, 202), first.text
    deadline = time.monotonic() + 180.0
    while True:
        body = client.get(f"/api/insights/{first.json()['insight_id']}").json()
        if body["status"] in ("completed", "failed"):
            assert body["status"] == "completed", body
            return body
        assert time.monotonic() < deadline, body
        time.sleep(1.0)


def _ask(client: TestClient, inf_id: str, question: str) -> dict:
    first = client.post(
        f"/api/inference/{inf_id}/followups", json={"question": question, "language": "en"}
    )
    assert first.status_code in (200, 202), first.text
    deadline = time.monotonic() + 180.0
    while True:
        body = client.get(f"/api/qa/{first.json()['qa_id']}").json()
        if body["status"] in ("completed", "failed"):
            assert body["status"] == "completed", body
            return body
        assert time.monotonic() < deadline, body
        time.sleep(1.0)


def _report_file(settings, slide_id: str, report_id: str) -> dict:
    path = settings.resolved_processed_dir / slide_id / "reports" / report_id / "report.json"
    return json.loads(path.read_text(encoding="utf-8"))


# ------------------------------------------------------------ basic lifecycle

def test_create_202_poll_completed_then_200_dedup(client, seed, settings):
    inf_id = _inf(seed)
    first = client.post(f"/api/inference/{inf_id}/reports", json={"language": "en"})
    assert first.status_code == 202, first.text
    body = first.json()
    assert body["job"] is not None and body["job"]["lane"] == "cpu"
    assert body["job"]["priority"] == 10
    assert body["download_url"] is None
    done = _poll_report(client, body["report_id"])
    assert done["status"] == "completed", done
    assert done["download_url"] == f"/api/reports/{body['report_id']}/pdf"
    assert done["pages"] and done["pages"] >= 1
    second = client.post(f"/api/inference/{inf_id}/reports", json={"language": "en"})
    assert second.status_code == 200, second.text
    assert second.json()["report_id"] == body["report_id"]
    stored = _report_file(settings, seed["slide_id"], body["report_id"])
    assert stored["schema_version"] == "report-file/1.0"
    assert stored["content"]["insight"]["included"] is False
    assert stored["content"]["insight"]["unavailable_reason"] == "not_generated"


def test_pdf_headers_and_filename(client, seed):
    inf_id = _inf(seed)
    created = client.post(f"/api/inference/{inf_id}/reports", json={"language": "en"})
    report_id = created.json()["report_id"]
    done = _poll_report(client, report_id)
    assert done["status"] == "completed", done
    resp = client.get(f"/api/reports/{report_id}/pdf")
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"] == "application/pdf"
    assert resp.headers["content-disposition"] == f'attachment; filename="AI-Screening-Support-Report_{report_id}.pdf"'
    assert resp.headers["cache-control"] == "private, max-age=3600"
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.content.startswith(b"%PDF-")


def test_failed_row_resets_and_resubmits(client, seed, app):
    inf_id = _inf(seed)
    created = client.post(f"/api/inference/{inf_id}/reports", json={"language": "en"})
    report_id = created.json()["report_id"]
    store = app.state.report_service.store
    store.set_report_status(report_id, "failed", error_code="report_render_failed", error_message="x")
    again = client.post(f"/api/inference/{inf_id}/reports", json={"language": "en"})
    assert again.status_code == 202, again.text
    assert again.json()["report_id"] == report_id
    done = _poll_report(client, report_id)
    assert done["status"] == "completed", done


def test_not_ready_list_and_delete_with_idle_worker(tmp_path, data_dir):
    idle = seed_assistant_settings(tmp_path, data_dir, ai_worker_enabled=False)
    idle.resolved_processed_dir.mkdir(parents=True, exist_ok=True)
    idle.resolved_models_dir.mkdir(parents=True, exist_ok=True)
    from tests.conftest import make_pyramidal_tiff

    tiff = make_pyramidal_tiff(data_dir / "idle.tif", base=1024, num_levels=2)
    fixture = seed_synthetic_inference(
        slide_path=tiff, data_dir=data_dir,
        processed_dir=idle.resolved_processed_dir, models_dir=idle.resolved_models_dir,
    )
    with TestClient(create_app(idle)) as handle:
        created = handle.post(f"/api/inference/{fixture.inference_id}/reports", json={"language": "en"})
        assert created.status_code == 202, created.text
        report_id = created.json()["report_id"]
        assert handle.get(f"/api/reports/{report_id}/pdf").status_code == 409
        listed = handle.get(f"/api/inference/{fixture.inference_id}/reports").json()
        assert [entry["report_id"] for entry in listed] == [report_id]
        # A queued job is active work: delete is refused while it stands.
        busy = handle.delete(f"/api/reports/{report_id}")
        assert busy.status_code == 409, busy.text


def test_delete_completed_removes_row_and_dir(client, seed, settings):
    inf_id = _inf(seed)
    created = client.post(f"/api/inference/{inf_id}/reports", json={"language": "en"})
    report_id = created.json()["report_id"]
    done = _poll_report(client, report_id)
    assert done["status"] == "completed", done
    assert client.delete(f"/api/reports/{report_id}").status_code == 204
    assert client.get(f"/api/reports/{report_id}").status_code == 404
    assert not (settings.resolved_processed_dir / seed["slide_id"] / "reports" / report_id).exists()
    assert client.get(f"/api/inference/{inf_id}/reports").json() == []


def test_bad_report_id_404_and_unknown_history_empty(client):
    assert client.get("/api/reports/rep_ffffffffffffffff").status_code == 404
    assert client.get("/api/reports/not-an-id").status_code == 404
    assert client.delete("/api/reports/rep_ffffffffffffffff").status_code == 404
    assert client.get("/api/inference/inf_ffffffffffffffff/reports").json() == []
    assert client.post("/api/inference/inf_ffffffffffffffff/reports", json={"language": "en"}).status_code == 404


# ------------------------------------------------------------------ selection

def test_invalid_selection_422(client, seed):
    inf_id = _inf(seed)
    bad_insight = client.post(
        f"/api/inference/{inf_id}/reports",
        json={"language": "en", "insight_id": "ins_ffffffffffffffff"},
    )
    assert bad_insight.status_code == 422, bad_insight.text
    bad_qa = client.post(
        f"/api/inference/{inf_id}/reports",
        json={"language": "en", "qa_ids": ["qa_ffffffffffffffff"]},
    )
    assert bad_qa.status_code == 422, bad_qa.text


def test_qa_from_another_inference_rejected_422(client, seed, settings, data_dir):
    from tests.conftest import make_pyramidal_tiff

    inf_id = _inf(seed)
    turn = _ask(client, inf_id, "What tests or evaluations might the doctor recommend?")
    other_tiff = make_pyramidal_tiff(data_dir / "other.tif", base=1024, num_levels=2)
    other = seed_synthetic_inference(
        slide_path=other_tiff, data_dir=data_dir,
        processed_dir=settings.resolved_processed_dir, models_dir=settings.resolved_models_dir,
    )
    resp = client.post(
        f"/api/inference/{other.inference_id}/reports",
        json={"language": "en", "qa_ids": [turn["qa_id"]]},
    )
    assert resp.status_code == 422, resp.text


def test_failed_turns_never_auto_included(client, seed, app):
    inf_id = _inf(seed)
    service = app.state.report_service
    conv = service.store.get_or_create_conversation(
        inference_id=inf_id, slide_id=seed["slide_id"], language="en"
    )
    service.store.add_turn(
        qa_id="qa_aaaaaaaaaaaaaaaa", conversation_id=conv["conversation_id"],
        question_text="Will this fail?", question_id_text="will this fail",
        question_sha256="0" * 64, redactions=0, truncated=False, sanitized_json="{}",
        suggested_key=None, answer_id="ans_aaaaaaaaaaaaaaaa", route_category="other",
        route_urgent=False, router_version="router_v1", injection_flags_json="[]",
        index_id=None, status="failed", honesty_level="SYNTHETIC-TESTED", synthetic=True,
    )
    created = client.post(f"/api/inference/{inf_id}/reports", json={"language": "en"})
    assert created.status_code == 202, created.text
    assert created.json()["qa_count"] == 0


def test_stale_inference_409(client, seed, wsi_path):
    inf_id = _inf(seed)
    wsi_path.write_bytes(b"replaced slide bytes for staleness")
    resp = client.post(f"/api/inference/{inf_id}/reports", json={"language": "en"})
    assert resp.status_code == 409, resp.text
    assert resp.json()["error"]["code"] == "stale_inference"


def test_synthetic_hidden_without_flag_is_404(tmp_path, data_dir):
    strict = seed_assistant_settings(tmp_path, data_dir, allow_synthetic_models=False)
    strict.resolved_processed_dir.mkdir(parents=True, exist_ok=True)
    strict.resolved_models_dir.mkdir(parents=True, exist_ok=True)
    from tests.conftest import make_pyramidal_tiff

    tiff = make_pyramidal_tiff(data_dir / "strict.tif", base=1024, num_levels=2)
    fixture = seed_synthetic_inference(
        slide_path=tiff, data_dir=data_dir,
        processed_dir=strict.resolved_processed_dir, models_dir=strict.resolved_models_dir,
    )
    with TestClient(create_app(strict)) as handle:
        resp = handle.post(f"/api/inference/{fixture.inference_id}/reports", json={"language": "en"})
        assert resp.status_code == 404, resp.text
        assert resp.json()["error"]["code"] == "model_unavailable"


def test_unknown_model_404(client, seed, settings):
    from tests.assistant_fixtures import seed_unknown_model_variant

    inf_id = _inf(seed)
    weird = seed_unknown_model_variant(
        processed_dir=settings.resolved_processed_dir, slide_id=seed["slide_id"], inference_id=inf_id
    )
    resp = client.post(f"/api/inference/{weird}/reports", json={"language": "en"})
    assert resp.status_code == 404, resp.text
    assert resp.json()["error"]["code"] == "model_unavailable"


# ------------------------------------------------- R-47 pipeline gate (XR-07)

def _prod_settings(tmp_path, data_dir, **overrides):
    params = {
        "ai_worker_enabled": True,
        "allow_synthetic_models": True,
        "llm_provider": "ollama",
        "ollama_host": "http://127.0.0.1:9",
        "retriever": "graphrag",
    }
    params.update(overrides)
    return seed_assistant_settings(tmp_path, data_dir, **params)


def _seed_prod(tmp_path, data_dir):
    from tests.conftest import make_pyramidal_tiff

    prod = _prod_settings(tmp_path, data_dir)
    prod.resolved_processed_dir.mkdir(parents=True, exist_ok=True)
    prod.resolved_models_dir.mkdir(parents=True, exist_ok=True)
    tiff = make_pyramidal_tiff(data_dir / "prod.tif", base=1024, num_levels=2)
    fixture = seed_synthetic_inference(
        slide_path=tiff, data_dir=data_dir,
        processed_dir=prod.resolved_processed_dir, models_dir=prod.resolved_models_dir,
    )
    return prod, fixture


def _copy_attention(processed_dir: Path, slide_id: str, src_id: str, dst_id: str) -> None:
    from wsi_ai.inference.results import INFERENCE_DIRNAME, INFERENCE_ATTENTION

    src = processed_dir / slide_id / INFERENCE_DIRNAME / src_id / INFERENCE_ATTENTION
    dst = processed_dir / slide_id / INFERENCE_DIRNAME / dst_id / INFERENCE_ATTENTION
    if src.is_file():
        shutil.copyfile(src, dst)


def test_r47_stale_pipeline_refused_with_no_row_dir_or_job(tmp_path, data_dir):
    prod, fixture = _seed_prod(tmp_path, data_dir)
    stale = seed_trained_variant(
        processed_dir=prod.resolved_processed_dir, slide_id=fixture.slide_id,
        inference_id=fixture.inference_id, pipeline_version="1.0.0",
    )
    with TestClient(create_app(prod)) as handle:
        resp = handle.post(f"/api/inference/{stale}/reports", json={"language": "en"})
        assert resp.status_code == 409, resp.text
        assert resp.json()["error"]["code"] == "inference_pipeline_stale"
        assert handle.get(f"/api/inference/{stale}/reports").json() == []
        assert not (prod.resolved_processed_dir / fixture.slide_id / "reports").exists()


def test_r47_current_pipeline_accepted_and_marks_insight_unavailable(tmp_path, data_dir):
    prod, fixture = _seed_prod(tmp_path, data_dir)
    current = seed_trained_variant(
        processed_dir=prod.resolved_processed_dir, slide_id=fixture.slide_id,
        inference_id=fixture.inference_id, pipeline_version="1.1.0",
    )
    _copy_attention(prod.resolved_processed_dir, fixture.slide_id, fixture.inference_id, current)
    with TestClient(create_app(prod)) as handle:
        resp = handle.post(f"/api/inference/{current}/reports", json={"language": "en"})
        assert resp.status_code == 202, resp.text
        done = _poll_report(handle, resp.json()["report_id"])
        assert done["status"] == "completed", done
        stored = _report_file(prod, fixture.slide_id, resp.json()["report_id"])
        assert stored["content"]["insight"]["included"] is False
        assert stored["content"]["insight"]["unavailable_reason"] == "llm_unavailable"


def test_r47_shared_cases(tmp_path, data_dir):
    import wsi_ai

    pins = Path(wsi_ai.__file__).resolve().parents[1] / "tests" / "fixtures" / "inference_pipeline_versions.json"
    cases = json.loads(pins.read_text(encoding="utf-8"))["cases"]
    trained = [case for case in cases if case["result"].get("model_provenance") == "trained_on_labeled_data"]
    assert len(trained) >= 2
    for case in trained:
        prod, fixture = _seed_prod(tmp_path, data_dir)
        variant = seed_trained_variant(
            processed_dir=prod.resolved_processed_dir, slide_id=fixture.slide_id,
            inference_id=fixture.inference_id, pipeline_version=case["result"]["pipeline_version"],
        )
        with TestClient(create_app(prod)) as handle:
            resp = handle.post(f"/api/inference/{variant}/reports", json={"language": "en"})
            expected = case["expected_phase14"]
            if expected.startswith("409"):
                assert resp.status_code == 409, (case["case_id"], resp.text)
                assert resp.json()["error"]["code"] == "inference_pipeline_stale"
            else:
                assert resp.status_code == 202, (case["case_id"], resp.text)


def test_r47_synthetic_provenance_exempt(tmp_path, data_dir):
    prod, fixture = _seed_prod(tmp_path, data_dir)
    from wsi_ai.inference.results import INFERENCE_DIRNAME, INFERENCE_RESULT

    result_path = prod.resolved_processed_dir / fixture.slide_id / INFERENCE_DIRNAME / fixture.inference_id / INFERENCE_RESULT
    result = json.loads(result_path.read_text(encoding="utf-8"))
    result["pipeline_version"] = "0.0.0"
    result_path.write_text(json.dumps(result), encoding="utf-8")
    with TestClient(create_app(prod)) as handle:
        resp = handle.post(f"/api/inference/{fixture.inference_id}/reports", json={"language": "en"})
        assert resp.status_code == 202, resp.text


def test_r47_test_mode_exempts_trained_result(client, seed, settings):
    stale = seed_trained_variant(
        processed_dir=settings.resolved_processed_dir, slide_id=seed["slide_id"],
        inference_id=_inf(seed), pipeline_version="1.0.0",
    )
    resp = client.post(f"/api/inference/{stale}/reports", json={"language": "en"})
    assert resp.status_code == 202, resp.text


def test_r47_stale_slide_precedes_pipeline_gate(tmp_path, data_dir):
    prod, fixture = _seed_prod(tmp_path, data_dir)
    stale = seed_trained_variant(
        processed_dir=prod.resolved_processed_dir, slide_id=fixture.slide_id,
        inference_id=fixture.inference_id, pipeline_version="1.0.0",
    )
    slide = next(data_dir.glob("prod.tif"))
    slide.write_bytes(b"replaced slide bytes for staleness")
    with TestClient(create_app(prod)) as handle:
        resp = handle.post(f"/api/inference/{stale}/reports", json={"language": "en"})
        assert resp.status_code == 409, resp.text
        assert resp.json()["error"]["code"] == "stale_inference"


def test_r47_no_cache_hit_for_stale_pipeline(tmp_path, data_dir, monkeypatch):
    import wsi_ai.workers.pipeline_gate as gate

    prod, fixture = _seed_prod(tmp_path, data_dir)
    current = seed_trained_variant(
        processed_dir=prod.resolved_processed_dir, slide_id=fixture.slide_id,
        inference_id=fixture.inference_id, pipeline_version="1.1.0",
    )
    _copy_attention(prod.resolved_processed_dir, fixture.slide_id, fixture.inference_id, current)
    with TestClient(create_app(prod)) as handle:
        first = handle.post(f"/api/inference/{current}/reports", json={"language": "en"})
        assert first.status_code == 202, first.text
        done = _poll_report(handle, first.json()["report_id"])
        assert done["status"] == "completed", done
        monkeypatch.setattr(gate, "INFERENCE_PIPELINE_VERSION", "9.9.9")
        again = handle.post(f"/api/inference/{current}/reports", json={"language": "en"})
        assert again.status_code == 409, again.text
        assert again.json()["error"]["code"] == "inference_pipeline_stale"


def test_r47_failed_row_not_resubmitted_for_stale_pipeline(tmp_path, data_dir, app, monkeypatch):
    import wsi_ai.workers.pipeline_gate as gate

    prod, fixture = _seed_prod(tmp_path, data_dir)
    current = seed_trained_variant(
        processed_dir=prod.resolved_processed_dir, slide_id=fixture.slide_id,
        inference_id=fixture.inference_id, pipeline_version="1.1.0",
    )
    _copy_attention(prod.resolved_processed_dir, fixture.slide_id, fixture.inference_id, current)
    with TestClient(create_app(prod)) as handle:
        first = handle.post(f"/api/inference/{current}/reports", json={"language": "en"})
        report_id = first.json()["report_id"]
        done = _poll_report(handle, report_id)
        assert done["status"] == "completed", done
        service = handle.app.state.report_service
        service.store.set_report_status(report_id, "failed", error_code="report_render_failed")
        monkeypatch.setattr(gate, "INFERENCE_PIPELINE_VERSION", "9.9.9")
        again = handle.post(f"/api/inference/{current}/reports", json={"language": "en"})
        assert again.status_code == 409, again.text
        assert service.store.get_report(report_id)["status"] == "failed"


def test_r47_existing_report_stays_listed_downloadable_deletable(tmp_path, data_dir, monkeypatch):
    import wsi_ai.workers.pipeline_gate as gate

    prod, fixture = _seed_prod(tmp_path, data_dir)
    current = seed_trained_variant(
        processed_dir=prod.resolved_processed_dir, slide_id=fixture.slide_id,
        inference_id=fixture.inference_id, pipeline_version="1.1.0",
    )
    _copy_attention(prod.resolved_processed_dir, fixture.slide_id, fixture.inference_id, current)
    with TestClient(create_app(prod)) as handle:
        first = handle.post(f"/api/inference/{current}/reports", json={"language": "en"})
        report_id = first.json()["report_id"]
        done = _poll_report(handle, report_id)
        assert done["status"] == "completed", done
        monkeypatch.setattr(gate, "INFERENCE_PIPELINE_VERSION", "9.9.9")
        assert handle.get(f"/api/reports/{report_id}").status_code == 200
        assert handle.get(f"/api/inference/{current}/reports").status_code == 200
        pdf = handle.get(f"/api/reports/{report_id}/pdf")
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")
        assert handle.delete(f"/api/reports/{report_id}").status_code == 204


def test_r47_gate_delegates_to_phase14(client, seed, settings, monkeypatch):
    import app.services.report_service as service_module

    calls: list[tuple] = []
    real = service_module.require_current_pipeline

    def _spy(result, *, test_mode):
        calls.append((dict(result), test_mode))
        return real(result, test_mode=test_mode)

    monkeypatch.setattr(service_module, "require_current_pipeline", _spy)
    resp = client.post(f"/api/inference/{_inf(seed)}/reports", json={"language": "en"})
    assert resp.status_code == 202, resp.text
    assert len(calls) == 1
    assert calls[0][1] is True

    def _refuse(result, *, test_mode):
        from wsi_ai.workers.errors import InferencePipelineStaleError

        raise InferencePipelineStaleError("refused by spy")

    monkeypatch.setattr(service_module, "require_current_pipeline", _refuse)
    denied = client.post(f"/api/inference/{_inf(seed)}/reports", json={"language": "en"})
    assert denied.status_code == 409, denied.text
    assert denied.json()["error"]["code"] == "inference_pipeline_stale"


# ------------------------------------------------------- lanes and reconcile

def test_report_job_runs_on_cpu_lane(client, seed):
    created = client.post(f"/api/inference/{_inf(seed)}/reports", json={"language": "en"})
    assert created.json()["job"]["lane"] == "cpu"


def test_crashed_job_reconciles_failed(tmp_path, data_dir):
    idle = seed_assistant_settings(tmp_path, data_dir, ai_worker_enabled=False)
    idle.resolved_processed_dir.mkdir(parents=True, exist_ok=True)
    idle.resolved_models_dir.mkdir(parents=True, exist_ok=True)
    from tests.conftest import make_pyramidal_tiff

    tiff = make_pyramidal_tiff(data_dir / "crash.tif", base=1024, num_levels=2)
    fixture = seed_synthetic_inference(
        slide_path=tiff, data_dir=data_dir,
        processed_dir=idle.resolved_processed_dir, models_dir=idle.resolved_models_dir,
    )
    with TestClient(create_app(idle)) as handle:
        created = handle.post(f"/api/inference/{fixture.inference_id}/reports", json={"language": "en"})
        report_id = created.json()["report_id"]
        service = handle.app.state.report_service
        job = service.jobs.latest(report_id)
        assert job is not None
        service.jobs.store.fail(job.job_id, "worker_crashed", "worker_crashed")
        body = handle.get(f"/api/reports/{report_id}").json()
        assert body["status"] == "failed"
        assert body["error"]["code"] == "worker_crashed"
        assert handle.get(f"/api/reports/{report_id}/pdf").status_code == 409


def test_queued_row_without_job_id_left_alone_within_grace(app, seed):
    service = app.state.report_service
    row = service.store.insert_report(
        report_id="rep_bbbbbbbbbbbbbbbb", inference_id=_inf(seed), slide_id=seed["slide_id"],
        language="en", content_sha256="0" * 64, synthetic=True, honesty_level="SYNTHETIC-TESTED",
    )
    assert service._reconcile(dict(row))["status"] == "queued"


# ------------------------------------------- privacy scan plus schema walk

def test_responses_pass_privacy_scan_and_schema_walk(client, seed):
    created = client.post(f"/api/inference/{_inf(seed)}/reports", json={"language": "en"})
    bodies = [created.json(), client.get(f"/api/reports/{created.json()['report_id']}").json()]
    bodies.extend(client.get(f"/api/inference/{_inf(seed)}/reports").json())
    for body in bodies:
        kinds = {finding.kind for finding in scan_public_payload(body)}
        assert not ({"PATH_LIKE", "TCGA_BARCODE", "GDC_UUID"} & kinds)

        def _walk(node):
            if isinstance(node, dict):
                for key, value in node.items():
                    if key != "download_url":
                        assert not _BANNED_KEY.match(str(key)), key
                    _walk(value)
            elif isinstance(node, list):
                for value in node:
                    _walk(value)

        _walk(body)
        assert bodies[0]["download_url"] is None or bodies[0]["download_url"].endswith("/pdf")
