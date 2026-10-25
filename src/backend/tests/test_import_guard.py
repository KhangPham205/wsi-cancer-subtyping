"""Extended API-process import guard (14-03 Task 2, D-03-final, D-35-final, D-40).

``FORBIDDEN_MODULES`` must never appear in the API process's ``sys.modules``,
and neither may the worker/retrieval/test-support modules the API must never
import (D-03). Every guard runs in a clean subprocess: the pytest process
itself may hold anything. Two configurations exercise every assistant route:
(a) fake provider plus fixture retriever plus synthetic allowed plus worker
enabled (the full insight-poll-followup-conversation-delete cycle through a
real worker subprocess), and (b) the real provider against the dead-port
host (status plus preflight 503s).
"""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.assistant_fixtures import seed_assistant_settings, seed_synthetic_inference
from tests.conftest import make_pyramidal_tiff
from tests.settings_factory import make_test_settings

#: Heavy modules that must never enter the API process (D-03, D-40).
FORBIDDEN_MODULES = (
    "torch",
    "torchvision",
    "timm",
    "qdrant_client",
    "weasyprint",
    "transformers",
    "sentence_transformers",
    "safetensors.torch",
)

#: Worker, retrieval and test-support modules the API never imports (D-03).
ABSENT_MODULES = (
    "wsi_ai.workers.analysis_worker",
    "wsi_ai.workers.assistant_jobs",
    "wsi_ai.retrieval",
    "wsi_ai.testing",
)

BACKEND_ROOT = Path(__file__).resolve().parents[1]

_GUARD_TAIL = textwrap.dedent("""
    for name in FORBIDDEN_MODULES:
        assert name not in sys.modules, f"{name} was imported by the API process"
    for name in ABSENT_MODULES:
        assert name not in sys.modules, f"{name} was imported by the API process"
    print("OK")
""")

_PREAMBLE = textwrap.dedent("""
    import sys, time
    from pathlib import Path
    from fastapi.testclient import TestClient
    from app.core.config import Settings
    from app.main import create_app
    from tests.conftest import make_pyramidal_tiff
    from tests.settings_factory import settings_kwargs
    from tests.assistant_fixtures import seed_synthetic_inference
    from tests.test_import_guard import FORBIDDEN_MODULES, ABSENT_MODULES
    import shutil
    from wsi_ai.runtime.paths import repo_root

    tmp = Path(r"{tmp}")
    data = Path(r"{data}")
    tiff = make_pyramidal_tiff(data / "guard.tif", base=1024, num_levels=2)
    kw = settings_kwargs(tmp, data, **{overrides!r})
    s = Settings(**kw)
    glossary_target = s.resolved_knowledge_dir / "glossary"
    glossary_target.mkdir(parents=True, exist_ok=True)
    source = repo_root() / "knowledge" / "glossary" / "nsclc_terms.en-vi.yaml"
    target = glossary_target / "nsclc_terms.en-vi.yaml"
    if source.resolve() != target.resolve():
        shutil.copyfile(source, target)
    s.resolved_processed_dir.mkdir(parents=True, exist_ok=True)
    s.resolved_models_dir.mkdir(parents=True, exist_ok=True)
    fixture = seed_synthetic_inference(
        slide_path=tiff, data_dir=data,
        processed_dir=s.resolved_processed_dir, models_dir=s.resolved_models_dir)

    def poll(url, timeout=180.0):
        deadline = time.monotonic() + timeout
        while True:
            body = c.get(url).json()
            if body["status"] in ("completed", "failed"):
                return body
            assert time.monotonic() < deadline, f"poll timeout on {{url}}: {{body}}"
            time.sleep(1.0)
""")


def _run_guarded(script: str, timeout: float = 600.0) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True, text=True, cwd=BACKEND_ROOT, timeout=timeout,
    )
    assert proc.returncode == 0 and "OK" in proc.stdout, (
        f"guard subprocess failed (rc={proc.returncode}):\n"
        f"--- stdout ---\n{proc.stdout[-3000:]}\n--- stderr ---\n{proc.stderr[-3000:]}"
    )
    return proc


def test_forbidden_modules_tuple():
    """The eight-entry contract the guard enforces (D-03, D-40)."""
    assert FORBIDDEN_MODULES == (
        "torch", "torchvision", "timm", "qdrant_client", "weasyprint",
        "transformers", "sentence_transformers", "safetensors.torch",
    )
    assert ABSENT_MODULES == (
        "wsi_ai.workers.analysis_worker", "wsi_ai.workers.assistant_jobs",
        "wsi_ai.retrieval", "wsi_ai.testing",
    )


def test_guard_fake_full_cycle(tmp_path, data_dir):
    """(a) Fake components plus worker: the full assistant route cycle, then the import set."""
    overrides = {
        "ai_worker_enabled": True,
        "allow_synthetic_models": True,
        "allow_fake_llm": True,
        "allow_synthetic_corpus": True,
        "llm_provider": "fake",
        "retriever": "fixture",
        "assistant_query_embedder": "fake",
    }
    body = textwrap.dedent("""
        with TestClient(create_app(s)) as c:
            sid = c.get("/api/slides").json()[0]["slide_id"]
            assert sid == fixture.slide_id
            # Phase 10 GET routes stay inside the guarded app.
            for url in [
                f"/api/inference/{fixture.inference_id}/screening?lang=en",
                "/api/assistant/safety-texts?lang=vi",
                "/api/assistant/suggested-questions?lang=en",
                "/api/about/data",
            ]:
                got = c.get(url)
                assert got.status_code == 200, (url, got.status_code, got.text[:200])
            # Status answers on fake components.
            status = c.get("/api/assistant/status", params={"lang": "en"}).json()
            assert status["schema_version"] == "assistant-status/1", status
            # Insight 202 -> poll -> completed (real worker, fake provider).
            first = c.post(f"/api/inference/{fixture.inference_id}/insight", json={"language": "en"})
            assert first.status_code == 202, first.text
            insight_id = first.json()["insight_id"]
            done = poll(f"/api/insights/{insight_id}")
            assert done["status"] == "completed", done
            assert done["answer"] is not None
            # Follow-up 202 -> poll -> completed, then the conversation read.
            follow = c.post(
                f"/api/inference/{fixture.inference_id}/followups",
                json={"question": "What tests or evaluations might the doctor recommend?", "language": "en"})
            assert follow.status_code == 202, follow.text
            qa_id = follow.json()["qa_id"]
            turn = poll(f"/api/qa/{qa_id}")
            assert turn["status"] == "completed", turn
            conv_id = turn["conversation_id"]
            conv = c.get(f"/api/inference/{fixture.inference_id}/conversation", params={"language": "en"}).json()
            assert conv["conversation_id"] == conv_id and len(conv["turns"]) == 1, conv
            assert c.get(f"/api/conversations/{conv_id}").status_code == 200
            # Delete cascades; the conversation reads back empty.
            assert c.delete(f"/api/conversations/{conv_id}").status_code == 204
            empty = c.get(f"/api/inference/{fixture.inference_id}/conversation", params={"language": "en"}).json()
            assert empty["turns"] == [], empty
    """)
    script = _PREAMBLE.format(tmp=tmp_path, data=data_dir, overrides=overrides) + body + _GUARD_TAIL
    _run_guarded(script)


def test_guard_dead_port_503s(tmp_path, data_dir):
    """(b) Real provider against the dead-port host: status plus preflight 503s."""
    from wsi_ai.testing.fake_ollama import DEAD_PORT_HOST

    overrides = {
        "ai_worker_enabled": False,
        "allow_synthetic_models": True,
        "allow_fake_llm": True,
        "allow_synthetic_corpus": True,
        "llm_provider": "ollama",
        "ollama_host": DEAD_PORT_HOST,
        "retriever": "fixture",
        "assistant_query_embedder": "fake",
    }
    body = textwrap.dedent("""
        with TestClient(create_app(s)) as c:
            status = c.get("/api/assistant/status", params={"lang": "en"}).json()
            assert status["schema_version"] == "assistant-status/1", status
            assert status["reasons"][0] == "llm_unavailable", status
            assert status["can_generate"] is False
            for url in ["/api/assistant/safety-texts?lang=en", "/api/assistant/suggested-questions?lang=en"]:
                assert c.get(url).status_code == 200, url
            refused = c.post(f"/api/inference/{fixture.inference_id}/insight", json={"language": "en"})
            assert refused.status_code == 503, refused.text
            assert refused.json()["error"]["code"] == "llm_unavailable"
            refused_qa = c.post(
                f"/api/inference/{fixture.inference_id}/followups",
                json={"question": "What tests or evaluations might the doctor recommend?", "language": "en"})
            assert refused_qa.status_code == 503, refused_qa.text
            assert refused_qa.json()["error"]["code"] == "llm_unavailable"
    """)
    script = _PREAMBLE.format(tmp=tmp_path, data=data_dir, overrides=overrides) + body + _GUARD_TAIL
    _run_guarded(script)


def test_guard_api_import_allowlist(tmp_path, data_dir):
    """D-03-final: the API imports only allowlisted wsi_ai modules (subprocess)."""
    script = textwrap.dedent("""
        import sys
        from pathlib import Path
        from fastapi.testclient import TestClient
        from tests.settings_factory import make_test_settings
        from app.main import create_app
        tmp = Path(r"{tmp}")
        data = Path(r"{data}")
        s = make_test_settings(tmp, data)
        with TestClient(create_app(s)):
            pass
        allowed = (
            "wsi_ai",
            "wsi_ai.features", "wsi_ai.imaging", "wsi_ai.inference", "wsi_ai.models",
            "wsi_ai.slide_identity", "wsi_ai.privacy", "wsi_ai.datasets", "wsi_ai.tasks",
            "wsi_ai.text", "wsi_ai.evaluation", "wsi_ai.visualization", "wsi_ai.evidence_io",
            "wsi_ai.generation", "wsi_ai.knowledge", "wsi_ai.runtime",
            "wsi_ai.workers.job_kinds", "wsi_ai.workers.job_store", "wsi_ai.workers.errors",
            "wsi_ai.workers.assistant_store", "wsi_ai.workers.answer_cache",
            "wsi_ai.workers.pipeline_gate", "wsi_ai.workers",
            # Phase 15 (15-03 D-45): the API-safe reporting modules the
            # report service reads (snapshot/texts/paths/selection only).
            # Worker-only reporting modules (fetcher/assets/job/renderers
            # need Pillow/OpenSlide/WeasyPrint) stay non-allowlisted.
            "wsi_ai.reporting.snapshot", "wsi_ai.reporting.references",
            "wsi_ai.reporting.fonts", "wsi_ai.reporting.paths",
            "wsi_ai.reporting.renderer", "wsi_ai.reporting.render_weasy",
        )
        violators = [
            name for name in sys.modules
            if (name == "wsi_ai" or name.startswith("wsi_ai."))
            and not any(name == prefix or name.startswith(prefix + ".") for prefix in allowed)
        ]
        assert not violators, f"non-allowlisted wsi_ai imports in the API process: {{violators}}"
        print("OK")
    """).format(tmp=tmp_path, data=data_dir)
    _run_guarded(script, timeout=300.0)


def test_lifespan_order_close_first_and_no_startup_contact(tmp_path, data_dir):
    """D-35-final: status built before the service, closed before the jobs; no startup probe."""
    from app.services.assistant_status import LLMStatusService
    from wsi_ai.testing.fake_ollama import FakeOllamaServer

    with FakeOllamaServer() as fake:
        settings = make_test_settings(
            tmp_path, data_dir, ai_worker_enabled=False, ollama_host=fake.url
        )
        app = create_app(settings)
        order: list[str] = []
        with TestClient(app):
            assert fake.requests() == [], "lifespan must not contact Ollama at startup"
            assert isinstance(app.state.assistant_status, LLMStatusService)
            assert app.state.assistant_service.status is app.state.assistant_status
            app.state.assistant_status.close = lambda: order.append("status")  # type: ignore[method-assign]
            app.state.job_service.stop = lambda: order.append("jobs")  # type: ignore[method-assign]
        assert order == ["status", "jobs"], order


def test_cors_delete_and_disabled_gate(tmp_path, data_dir, wsi_path, slide_id):
    """D-35-final: DELETE in CORS; disabled gates generation while status plus texts answer."""
    settings = seed_assistant_settings(tmp_path, data_dir, assistant_enabled=False)
    settings.resolved_processed_dir.mkdir(parents=True, exist_ok=True)
    settings.resolved_models_dir.mkdir(parents=True, exist_ok=True)
    fixture = seed_synthetic_inference(
        slide_path=wsi_path, data_dir=data_dir,
        processed_dir=settings.resolved_processed_dir, models_dir=settings.resolved_models_dir,
    )
    with TestClient(create_app(settings)) as client:
        preflight = client.options(
            "/api/conversations/conv_0000000000000000",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "DELETE",
            },
        )
        assert preflight.status_code == 200, preflight.text
        assert "DELETE" in preflight.headers.get("access-control-allow-methods", "")
        assert client.get("/api/assistant/status").status_code == 200
        assert client.get("/api/assistant/safety-texts").status_code == 200
        refused = client.post(
            f"/api/inference/{fixture.inference_id}/insight", json={"language": "en"}
        )
        assert refused.status_code == 503, refused.text
        assert refused.json()["error"]["code"] == "assistant_disabled"


def test_api_import_guard_report_endpoints(tmp_path, data_dir):
    """15-03 D-56: exercising the report routes keeps the API process clean."""
    overrides = {
        "ai_worker_enabled": True,
        "allow_synthetic_models": True,
        "allow_fake_llm": True,
        "allow_synthetic_corpus": True,
        "llm_provider": "fake",
        "retriever": "fixture",
        "assistant_query_embedder": "fake",
    }
    body = textwrap.dedent("""
        with TestClient(create_app(s)) as c:
            got = c.get(f"/api/inference/{fixture.inference_id}/screening?lang=en")
            assert got.status_code == 200, (got.status_code, got.text[:200])
            first = c.post(
                f"/api/inference/{fixture.inference_id}/reports", json={"language": "en"})
            assert first.status_code == 202, first.text
            assert first.json()["job"]["lane"] == "cpu", first.json()
            report_id = first.json()["report_id"]
            done = poll(f"/api/reports/{report_id}")
            assert done["status"] == "completed", done
            assert done["download_url"] == f"/api/reports/{report_id}/pdf"
            pdf = c.get(f"/api/reports/{report_id}/pdf")
            assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")
            listed = c.get(f"/api/inference/{fixture.inference_id}/reports").json()
            assert [entry["report_id"] for entry in listed] == [report_id], listed
            assert c.delete(f"/api/reports/{report_id}").status_code == 204
            assert c.get(f"/api/reports/{report_id}").status_code == 404
    """)
    script = _PREAMBLE.format(tmp=tmp_path, data=data_dir, overrides=overrides) + body + _GUARD_TAIL
    _run_guarded(script)
