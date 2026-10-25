"""Assistant schemas: no-raw walk, contract matrix, sentinel, privacy (14-02 Task 3, D-33).

The schema walk covers every response model including ``$defs`` and the
nested Phase 13 ``AnswerContract``. Field names may match the anchored ban
only when on the reviewed allowlist below (one comment line per entry); the
Phase 13 contract is never changed to satisfy the test.
"""

from __future__ import annotations

import re
import time

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.assistant_fixtures import seed_assistant_settings, seed_synthetic_inference

#: Anchored field-name ban (D-33): no raw/prompt/message/spec/path/dir/host/port/pid
#: field may reach a response. ``prompt_set_version``/``prompt_template`` are
#: version strings such as ``prompts-1.0.0`` and ``report.v1@<sha12>``;
#: ``prompt_templates`` maps template name to ``name@sha12``, never text;
#: ``kg_path`` is a KG node-id triple, never a filesystem path.
#: ``prompts`` (14-02 review): the ``versions.prompts`` status field is a
#: version string such as ``prompts-1.0.0`` from the locked
#: ``GENERATION_VERSIONS`` table, never template text; reviewed because the
#: D-37 ``assistant-status/1`` contract fixes this field name.
_BANNED = re.compile(
    r"^(raw|raw_.+|.+_raw|prompt.*|.+_prompt|messages|.+_messages"
    r"|spec|spec_json|path|.+_path|.+_dir|host|port|pid|worker_pid)$"
)
_ALLOWLIST = {
    # version strings such as prompts-1.0.0 and report.v1@<sha12>, never text.
    "prompt_set_version",
    "prompt_template",
    # map of template name to name@sha12, never template text.
    "prompt_templates",
    # KG node-id triple [subject_id, relation, object_id], never a path.
    "kg_path",
    # versions.prompts status version string (see the review note above).
    "prompts",
}

_RESPONSE_MODELS = [
    "InsightRequest",
    "FollowupRequest",
    "InsightResponse",
    "QATurnResponse",
    "ConversationResponse",
    "ConversationLimits",
    "EvidenceChunkResponse",
    "CitationResponse",
    "LicenceResponse",
    "AttributionResponse",
    "SuggestedQuestion",
    "SafetyTextsResponse",
    "SafetyTextSet",
    "SafetyTextsReview",
    "AssistantStatusResponse",
    "LlmStateResponse",
    "LlmBusyResponse",
    "EmbedderStateResponse",
    "IndexStateResponse",
    "GpuStateResponse",
    "GpuHolderResponse",
    "LaneQueueResponse",
    "QueueStateResponse",
    "VersionsResponse",
    "TestModeResponse",
    "StatusMessageResponse",
]


def _walk_schema_names(schema: dict, definitions: dict, seen: set) -> set[str]:
    names = set()
    for key, value in schema.get("properties", {}).items():
        names.add(key)
        ref = value.get("$ref", "")
        if ref.startswith("#/$defs/") and ref not in seen:
            seen.add(ref)
            names |= _walk_schema_names(definitions[ref.split("/")[-1]], definitions, seen)
        for item in value.get("anyOf", []) + value.get("allOf", []):
            sub_ref = item.get("$ref", "")
            if sub_ref.startswith("#/$defs/") and sub_ref not in seen:
                seen.add(sub_ref)
                names |= _walk_schema_names(definitions[sub_ref.split("/")[-1]], definitions, seen)
        items = value.get("items")
        if isinstance(items, dict):
            sub_ref = items.get("$ref", "")
            if sub_ref.startswith("#/$defs/") and sub_ref not in seen:
                seen.add(sub_ref)
                names |= _walk_schema_names(definitions[sub_ref.split("/")[-1]], definitions, seen)
    return names


def test_response_models_have_no_raw_fields():
    """No response field matches the anchored ban unless allowlisted (D-33)."""
    import app.schemas.assistant as schemas

    violations: list[str] = []
    for name in _RESPONSE_MODELS:
        model = getattr(schemas, name)
        schema = model.model_json_schema()
        definitions = schema.get("$defs", {})
        for field_name in _walk_schema_names(schema, definitions, set()):
            if _BANNED.match(field_name) and field_name not in _ALLOWLIST:
                violations.append(f"{name}.{field_name}")
    assert violations == []


def test_response_models_forbid_extra():
    """Every assistant schema (and the nested contract) forbids extras (D-33)."""
    import app.schemas.assistant as schemas
    from wsi_ai.generation.answer_contract import AnswerContract

    for name in _RESPONSE_MODELS:
        assert getattr(schemas, name).model_config.get("extra") == "forbid", name
    assert AnswerContract.model_config.get("extra") == "forbid"


def _seeded_client(tmp_path, data_dir, wsi_path):
    settings = seed_assistant_settings(tmp_path, data_dir)
    settings.resolved_processed_dir.mkdir(parents=True, exist_ok=True)
    settings.resolved_models_dir.mkdir(parents=True, exist_ok=True)
    fixture = seed_synthetic_inference(
        slide_path=wsi_path, data_dir=data_dir,
        processed_dir=settings.resolved_processed_dir,
        models_dir=settings.resolved_models_dir,
    )
    return settings, fixture


def _poll(client: TestClient, url: str, timeout: float = 180.0) -> dict:
    deadline = time.monotonic() + timeout
    while True:
        body = client.get(url).json()
        if body["status"] in ("completed", "failed"):
            return body
        assert time.monotonic() < deadline, body
        time.sleep(1.0)


def test_question_matrix_contracts_round_trip(tmp_path, data_dir, wsi_path):
    """Every served question shape returns a valid answer contract (D-33).

    All twelve suggested questions (EN+VI) run the job path to completion;
    terminal categories answer inline. Every completed answer validates as
    ``answer/1.0`` with evidence that resolves.
    """
    from wsi_ai.generation.answer_contract import AnswerContract
    from wsi_ai.generation.safety_texts import SUGGESTED_QUESTION_KEYS, load_suggested_questions

    settings, fixture = _seeded_client(tmp_path, data_dir, wsi_path)
    inf_id = fixture.inference_id
    with TestClient(create_app(settings)) as client:
        for lang in ("en", "vi"):
            served = {entry["key"]: entry["text"] for entry in load_suggested_questions(lang)}
            assert list(served) == list(SUGGESTED_QUESTION_KEYS)
            for key, text in served.items():
                resp = client.post(
                    f"/api/inference/{inf_id}/followups",
                    json={"question": text, "language": lang, "suggested_key": key},
                )
                assert resp.status_code == 202, (lang, key, resp.text)
                assert resp.json()["suggested_key"] == key
                done = _poll(client, f"/api/qa/{resp.json()['qa_id']}")
                assert done["status"] == "completed", (lang, key, done)
                contract = AnswerContract.model_validate(done["answer"])
                assert contract.schema_version == "answer/1.0"
                for item in contract.evidence:
                    assert item.cite_key and item.chunk_id and item.source_id
        # An unserved suggested key is nulled, never echoed (cached or fresh).
        resp = client.post(
            f"/api/inference/{inf_id}/followups",
            json={"question": "What tests or evaluations might the doctor recommend?",
                  "language": "en", "suggested_key": "not_a_served_key"},
        )
        assert resp.status_code in (200, 202), resp.text
        assert resp.json()["suggested_key"] is None
        if resp.status_code == 202:
            done = _poll(client, f"/api/qa/{resp.json()['qa_id']}")
            assert done["status"] == "completed", done
            assert done["suggested_key"] is None


def test_raw_sentinel_absent_from_service_surfaces(tmp_path, data_dir, wsi_path):
    """The raw sentinel lives only in the gated audit row (D-33 runtime check)."""
    from wsi_ai.generation.audit import AuditStore

    settings = seed_assistant_settings(tmp_path, data_dir, llm_fake_scenario="raw_sentinel")
    settings.resolved_processed_dir.mkdir(parents=True, exist_ok=True)
    settings.resolved_models_dir.mkdir(parents=True, exist_ok=True)
    fixture = seed_synthetic_inference(
        slide_path=wsi_path, data_dir=data_dir,
        processed_dir=settings.resolved_processed_dir,
        models_dir=settings.resolved_models_dir,
    )
    inf_id = fixture.inference_id
    with TestClient(create_app(settings)) as client:
        posted = client.post(f"/api/inference/{inf_id}/insight", json={"language": "en"})
        assert posted.status_code == 202, posted.text
        insight_id = posted.json()["insight_id"]
        done = _poll(client, f"/api/insights/{insight_id}")
        assert done["status"] == "completed", done
        bodies = [
            posted.json(), done,
            client.get(f"/api/inference/{inf_id}/insight", params={"language": "en"}).json(),
        ]
        for body in bodies:
            assert "RAW-SENTINEL-7f3a" not in str(body)
        job = done["job"]
        assert job is not None
        for key in ("result", "message", "error_message"):
            assert "RAW-SENTINEL-7f3a" not in str(job.get(key))
        log_path = settings.resolved_jobs_dir / "logs" / f"{job['job_id']}.log"
        assert "RAW-SENTINEL-7f3a" not in log_path.read_text(encoding="utf-8", errors="replace")
        # ... while the gated audit row keeps it.
        store = AuditStore(settings.resolved_audit_db)
        request_id = None
        deadline = time.monotonic() + 120.0
        while request_id is None:
            job = client.get(f"/api/insights/{insight_id}").json()["job"]
            request_id = (job.get("result") or {}).get("request_id")
            assert time.monotonic() < deadline, job
            if request_id is None:
                time.sleep(1.0)
        attempts = store.list_attempts(request_id)
        assert attempts and any(
            "RAW-SENTINEL-7f3a" in (attempt.get("raw_output_text") or "")
            for attempt in attempts
        )


def test_public_payloads_pass_privacy_scan(tmp_path, data_dir, wsi_path):
    """Every received body passes the privacy scan (R-28, D-33).

    No PATH_LIKE, TCGA barcode or GDC UUID may appear; opaque ID fields are
    the documented API (INTERNAL_ID stays allowed in ID fields).
    """
    from app.services.assistant_service import EVIDENCE_URL_FIELDS
    from wsi_ai.privacy import scan_public_payload

    settings, fixture = _seeded_client(tmp_path, data_dir, wsi_path)
    inf_id = fixture.inference_id
    with TestClient(create_app(settings)) as client:
        bodies: list[tuple[str, object]] = []
        posted = client.post(f"/api/inference/{inf_id}/insight", json={"language": "en"})
        bodies.append(("post-insight", posted.json()))
        done = _poll(client, f"/api/insights/{posted.json()['insight_id']}")
        bodies.append(("poll-insight", done))
        asked = client.post(
            f"/api/inference/{inf_id}/followups",
            json={"question": "What tests or evaluations might the doctor recommend?",
                  "language": "en"},
        )
        bodies.append(("post-followup", asked.json()))
        if asked.status_code == 202:
            bodies.append(("poll-turn", _poll(client, f"/api/qa/{asked.json()['qa_id']}")))
        bodies.append(("conversation", client.get(
            f"/api/inference/{inf_id}/conversation", params={"language": "en"}).json()))
        bodies.append(("suggested", client.get(
            "/api/assistant/suggested-questions", params={"language": "en"}).json()))
        bodies.append(("texts", client.get(
            "/api/assistant/safety-texts", params={"language": "en"}).json()))
        for name, body in bodies:
            findings = scan_public_payload(body, url_fields=EVIDENCE_URL_FIELDS)
            kinds = {finding.kind for finding in findings}
            assert "PATH_LIKE" not in kinds, (name, findings)
            assert "TCGA_BARCODE" not in kinds, (name, findings)
            assert "GDC_UUID" not in kinds, (name, findings)
