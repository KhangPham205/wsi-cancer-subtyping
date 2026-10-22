"""``GET /api/assistant/safety-texts`` serves the merged backend-owned texts (14-02 D-32).

Phase 10 served the 12 v0 keys; Phase 14 merges ``safety_texts.v1`` plus
``assistant_ui.v1`` through the Phase 13 loaders, keeping the ``lang``,
``texts`` and ``unverified_keys`` fields and adding ``sets``. A startup
conflict (a key defined in both sets) aborts startup.

Every test builds ``Settings`` with every data directory under ``tmp_path``
(D-58, R-40): the ``settings`` fixture of ``conftest.py`` does, and nothing
here reads or writes ``data/``.
"""

from __future__ import annotations

import re

import pytest
from app.main import create_app
from app.schemas.assistant import SafetyTextsResponse
from fastapi.testclient import TestClient
from wsi_ai.generation.safety_texts import (
    REQUIRED_V0_KEYS,
    SafetyTextsError,
    TextSetConflictError,
    load_text_set,
    load_texts,
)

URL = "/api/assistant/safety-texts"
TEXT_SETS = ("safety_texts", "assistant_ui", "report_ui")


def test_en_and_vi_payload(client):
    for lang in ("en", "vi"):
        resp = client.get(URL, params={"lang": lang})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["schema_version"] == "safety-texts/0"
        assert body["version"] == "safety_texts.v1"
        assert body["lang"] == lang
        assert {entry["name"] for entry in body["sets"]} == set(TEXT_SETS)
        assert set(REQUIRED_V0_KEYS) <= set(body["texts"])
        assert any(key.startswith("assistant.status.") for key in body["texts"])
        assert re.fullmatch(r"[0-9a-f]{64}", body["sha256"])
        assert set(body["review"]) == {"status", "reviewer", "reviewed_at"}


def test_default_lang_is_en(client):
    assert client.get(URL).json()["lang"] == "en"


def test_texts_come_from_the_merged_sets(client):
    for lang in ("en", "vi"):
        body = client.get(URL, params={"lang": lang}).json()
        assert body["texts"] == dict(sorted(load_texts(lang, TEXT_SETS).items()))
        assert body["sha256"] == load_text_set().sha256
        by_name = {entry["name"]: entry for entry in body["sets"]}
        assert by_name["safety_texts"]["sha256"] == load_text_set().sha256
        assert by_name["assistant_ui"]["sha256"] == load_text_set("assistant_ui").sha256


def test_unverified_keys_vi(client):
    vi = client.get(URL, params={"lang": "vi"}).json()
    assert set(REQUIRED_V0_KEYS) <= set(vi["unverified_keys"])
    assert any(key.startswith("assistant.status.") for key in vi["unverified_keys"])
    assert vi["unverified_keys"] == sorted(vi["unverified_keys"])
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


def test_startup_fails_when_texts_invalid(settings, monkeypatch):
    def broken(version: str = "v0"):
        raise SafetyTextsError("packaged texts are broken")

    monkeypatch.setattr("app.main.load_safety_texts", broken)
    with pytest.raises(SafetyTextsError):
        with TestClient(create_app(settings)):
            pass  # pragma: no cover - startup must abort before the body runs


def test_startup_fails_on_duplicate_text_key(settings, monkeypatch):
    def conflict(*names: str):
        raise TextSetConflictError("text key 'banner' is defined in both sets.")

    monkeypatch.setattr(
        "wsi_ai.generation.safety_texts.check_text_sets_disjoint", conflict)
    with pytest.raises(TextSetConflictError):
        with TestClient(create_app(settings)):
            pass  # pragma: no cover - startup must abort before the body runs
