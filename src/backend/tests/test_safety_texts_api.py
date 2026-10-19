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


def test_unverified_keys_vi(client):
    vi = client.get(URL, params={"lang": "vi"}).json()
    assert vi["unverified_keys"] == sorted(REQUIRED_V0_KEYS)
    assert len(vi["unverified_keys"]) == 12
    assert vi["review"]["status"] == "UNVERIFIED"
    en = client.get(URL, params={"lang": "en"}).json()
    assert en["unverified_keys"] == []
    assert en["review"]["status"] == "SOURCE"


def test_invalid_lang_422(client):
    resp = client.get(URL, params={"lang": "fr"})
    assert resp.status_code == 422
    body = resp.json()
    assert set(body) == {"detail"}  # FastAPI's default validation body, not the app error envelope
    assert isinstance(body["detail"], list) and body["detail"]
    assert body["detail"][0]["loc"] == ["query", "lang"]


def test_response_schema_forbids_extra(client):
    payload = client.get(URL, params={"lang": "en"}).json()
    assert SafetyTextsResponse(**payload).lang == "en"
    with pytest.raises(ValueError):  # pydantic.ValidationError subclasses ValueError
        SafetyTextsResponse(**payload, extra_field=1)
    with pytest.raises(ValueError):
        SafetyTextsResponse(**{**payload, "review": {**payload["review"], "extra_field": 1}})


def test_safety_texts_etag_304(client):
    etags = {}
    for lang in ("en", "vi"):
        resp = client.get(URL, params={"lang": lang})
        etag = resp.headers["ETag"]
        assert re.fullmatch(r'"st1-[0-9a-f]{16}"', etag), etag
        assert resp.headers["Cache-Control"] == "private, no-cache"
        etags[lang] = etag
        again = client.get(URL, params={"lang": lang}, headers={"If-None-Match": etag})
        assert again.status_code == 304
        assert again.headers["ETag"] == etag
        assert again.headers["Cache-Control"] == "private, no-cache"
        assert again.content == b""
    assert etags["en"] != etags["vi"]
    # a different language's ETag is not a match
    other = client.get(URL, params={"lang": "en"}, headers={"If-None-Match": etags["vi"]})
    assert other.status_code == 200


def test_safety_texts_sorted_and_stable(client):
    for lang in ("en", "vi"):
        first = client.get(URL, params={"lang": lang})
        second = client.get(URL, params={"lang": lang})
        assert first.content == second.content
        assert first.headers["ETag"] == second.headers["ETag"]
        body = first.json()
        assert list(body["texts"]) == sorted(body["texts"])
        assert body["unverified_keys"] == sorted(body["unverified_keys"])


def test_startup_fails_when_texts_invalid(settings: Settings, monkeypatch):
    def broken(version: str = "v0"):
        raise SafetyTextsError("packaged texts are broken")

    monkeypatch.setattr("app.main.load_safety_texts", broken)
    with pytest.raises(SafetyTextsError):
        with TestClient(create_app(settings)):
            pass  # pragma: no cover - startup must abort before the body runs
