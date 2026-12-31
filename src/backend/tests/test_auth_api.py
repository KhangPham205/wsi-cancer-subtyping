"""Sign-in, sessions and the access gate (Phase 23)."""

from __future__ import annotations

import io
import stat

import pytest
from fastapi.testclient import TestClient

from app import auth_cli
from app.auth_middleware import PUBLIC_PATHS, SESSION_COOKIE
from app.main import create_app
from app.services import auth_service
from app.services.auth_service import AuthService

PASSWORD = "correct horse battery"


@pytest.fixture
def auth_settings(settings):
    settings = settings.model_copy(update={"auth_enabled": True})
    AuthService(settings.resolved_auth_db).set_password("alice", PASSWORD)
    return settings


@pytest.fixture
def client(auth_settings):
    with TestClient(create_app(auth_settings), base_url="https://testserver") as c:
        yield c


def _login(client, username="alice", password=PASSWORD):
    return client.post("/api/auth/login", json={"username": username, "password": password})


def _code(resp) -> str:
    return resp.json()["error"]["code"]


def test_every_route_needs_a_session(client) -> None:
    """Walks the real route table, so a route added later is covered too."""
    checked = 0
    paths = client.app.openapi()["paths"]
    for path, methods in paths.items():
        for method in methods:
            if path in PUBLIC_PATHS:
                continue
            resp = client.request(method, path.replace("{", "").replace("}", ""))
            assert (resp.status_code, _code(resp)) == (401, "not_signed_in"), path
            checked += 1
    assert checked > 40
    for path in ("/docs", "/openapi.json", "/redoc", "/anything", "/api/auth/session/", "//api/slides"):
        assert client.get(path, follow_redirects=False).status_code == 401, path


def test_sign_in_and_out(client) -> None:
    assert client.get("/api/auth/session").json() == {"auth_required": True, "username": None}
    resp = _login(client, " Alice ")
    assert resp.json() == {"auth_required": True, "username": "alice"}
    cookie = resp.headers["set-cookie"].lower()
    for flag in ("httponly", "secure", "samesite=strict", "path=/"):
        assert flag in cookie
    assert client.get("/api/slides").status_code == 200
    token = client.cookies[SESSION_COOKIE]
    client.post("/api/auth/logout")
    assert client.get("/api/slides").status_code == 401
    # The old token is dead on the server, not only forgotten by the browser.
    assert client.get("/api/slides", headers={"Cookie": f"{SESSION_COOKIE}={token}"}).status_code == 401


def test_wrong_password_and_unknown_user_look_the_same(client) -> None:
    wrong, unknown = _login(client, password="x"), _login(client, "nobody")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert "set-cookie" not in wrong.headers


def test_repeated_failures_are_stopped_even_with_the_right_password(client, monkeypatch) -> None:
    for _ in range(auth_service.MAX_FAILURES_PER_CLIENT):
        assert _login(client, password="x").status_code == 401
    assert _code(_login(client)) == "too_many_attempts"
    monkeypatch.setattr(auth_service, "ATTEMPT_WINDOW_S", 0)
    assert _login(client).status_code == 200


def test_successful_sign_ins_do_not_count_as_failures(client) -> None:
    for _ in range(auth_service.MAX_FAILURES_PER_CLIENT + 2):
        assert _login(client).status_code == 200


def test_session_expires(client, monkeypatch) -> None:
    monkeypatch.setattr(auth_service, "SESSION_HOURS", 0)
    _login(client)
    assert client.app.state.auth_service.user_for(client.cookies.get(SESSION_COOKIE)) is None


@pytest.mark.parametrize("change", ["password", "remove"])
def test_changing_or_removing_an_account_ends_its_sessions(client, auth_settings, change) -> None:
    _login(client)
    other = AuthService(auth_settings.resolved_auth_db)  # the command line, while the app runs
    if change == "password":
        assert other.set_password("alice", "another password") is False
    else:
        assert other.remove_user("alice")
    assert client.get("/api/slides").status_code == 401


def test_nothing_secret_is_stored_in_clear(client, auth_settings) -> None:
    _login(client)
    raw = auth_settings.resolved_auth_db.read_bytes()
    assert PASSWORD.encode() not in raw and client.cookies[SESSION_COOKIE].encode() not in raw
    assert stat.S_IMODE(auth_settings.resolved_auth_db.stat().st_mode) == 0o600


def test_changes_from_another_website_are_refused(client) -> None:
    _login(client)
    evil = {"Sec-Fetch-Site": "cross-site"}
    assert _code(client.delete("/api/slides/slide_" + "0" * 16, headers=evil)) == "cross_site_request"
    assert client.get("/api/slides", headers=evil).status_code == 200


def test_without_sign_in_everything_stays_open(settings) -> None:
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/auth/session").json() == {"auth_required": False, "username": None}
        assert client.get("/api/slides").status_code == 200
        assert client.post("/api/uploads", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert not settings.resolved_auth_db.exists()


def test_the_front_door_never_serves_an_app_without_sign_in(settings, auth_settings) -> None:
    front_door = {"X-WSI-Front-Door": "1"}
    with TestClient(create_app(settings.model_copy(update={"auth_enabled": False}))) as client:
        for path in ("/api/slides", "/api/auth/session"):
            resp = client.get(path, headers=front_door)
            assert (resp.status_code, _code(resp)) == (503, "sign_in_not_configured")
    with TestClient(create_app(auth_settings), base_url="https://testserver") as client:
        assert client.get("/api/auth/session", headers=front_door).status_code == 200


def test_command_line_accounts(auth_settings, monkeypatch, capsys) -> None:
    monkeypatch.setattr(auth_cli, "get_settings", lambda: auth_settings)
    monkeypatch.setattr("sys.stdin", io.StringIO("a long password\n"))
    assert auth_cli.main(["set", "bob", "--password-stdin"]) == 0
    assert auth_cli.main(["list"]) == 0
    assert "alice\nbob" in capsys.readouterr().out
    monkeypatch.setattr("sys.stdin", io.StringIO("short\n"))
    assert auth_cli.main(["set", "eve", "--password-stdin"]) == 1
    assert auth_cli.main(["set", "Not Valid", "--password-stdin"]) == 1
    assert auth_cli.main(["remove", "bob"]) == 0
    assert auth_cli.main(["remove", "bob"]) == 1
