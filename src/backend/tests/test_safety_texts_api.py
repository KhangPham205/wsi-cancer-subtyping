"""Phase 10 (10-10): ``GET /api/assistant/safety-texts`` serves the backend-owned safety texts v0.

Every test builds ``Settings`` with every data directory under ``tmp_path`` (D-58, R-40): the
``settings`` fixture of ``conftest.py`` does, and nothing here reads or writes ``data/``.
"""

from __future__ import annotations

import re

import pytest
from app.core.config import Settings
from app.main import create_app
from app.schemas.assistant import SafetyTextsResponse
from fastapi.testclient import TestClient
from wsi_ai.generation.safety_texts import REQUIRED_V0_KEYS, SafetyTextsError

URL = "/api/assistant/safety-texts"


def test_en_and_vi_payload(client):
    for lang in ("en", "vi"):
        resp = client.get(URL, params={"lang": lang})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["schema_version"] == "safety-texts/0"
        assert body["version"] == "texts-0.1.0"
        assert body["lang"] == lang
        assert len(body["texts"]) == 12
        assert set(body["texts"]) == set(REQUIRED_V0_KEYS)
        assert re.fullmatch(r"[0-9a-f]{16}", body["sha256"])
        assert set(body["review"]) == {"status", "reviewer", "reviewed_at"}


def test_default_lang_is_en(client):
    assert client.get(URL).json()["lang"] == "en"


def test_texts_come_from_the_startup_object(client, app):
    body = client.get(URL, params={"lang": "en"}).json()
    assert body["texts"] == app.state.safety_texts.as_dict("en")
    assert body["sha256"] == app.state.safety_texts.sha256
