"""Acquisition fetchers: http staging, efetch JATS acceptance and the glossary API (KB-02).

Every test is offline: ``httpx.MockTransport`` serves recorded synthetic fixtures,
and the clock/sleep/now injections make rate limits and timestamps deterministic.
"""

from __future__ import annotations

import itertools
import json
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from wsi_ai.knowledge import fetch as fetch_mod
from wsi_ai.knowledge.errors import ConfigError, FetchError
from wsi_ai.knowledge.fetch import USER_AGENT, Fetcher, ensure_gitignored
from wsi_ai.knowledge.registry import Licence, SourceEntry
from wsi_ai.knowledge.settings import KnowledgeSettings

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "knowledge" / "recorded"
NOW = datetime(2026, 10, 18, 17, 0, 0, tzinfo=UTC)


def _settings(tmp_path: Path, **overrides) -> KnowledgeSettings:
    kwargs = {
        "knowledge_dir": tmp_path / "knowledge",
        "knowledge_data_dir": tmp_path / "data" / "knowledge",
        "indexes_dir": tmp_path / "data" / "indexes" / "rag",
        "pinned_index_id": None,
        "ollama_host": "http://127.0.0.1:11434",
        "embed_timeout_s": 120.0,
        "http_timeout_s": 30.0,
    }
    kwargs.update(overrides)
    return KnowledgeSettings(**kwargs)


def _entry(**overrides) -> SourceEntry:
    kwargs: dict = {
        "source_id": "cancer_gov_example",
        "status": "active",
        "url": "https://www.cancer.gov/example",
        "format": "html",
        "acquisition": "http",
        "licence": Licence(id="LicenseRef-NCI-free-of-copyright"),
    }
    kwargs.update(overrides)
    return SourceEntry(**kwargs)


def _fetcher(
    settings: KnowledgeSettings,
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    sleeps: list[float] | None = None,
    clock: Callable[[], float] | None = None,
    now: Callable[[], datetime] | None = None,
) -> Fetcher:
    record: list[float] = [] if sleeps is None else sleeps
    return Fetcher(
        settings,
        transport=httpx.MockTransport(handler),
        sleep=record.append,
        clock=clock if clock is not None else (lambda: 0.0),
        now=now if now is not None else (lambda: NOW),
    )


def _page() -> bytes:
    return (FIXTURES / "cancer_gov_page.html").read_bytes()


# ------------------------------------------------------------------ Task 1: http tracer


def test_http_fetch_to_staging_with_fetch_json(tmp_path) -> None:
    settings = _settings(tmp_path)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8", "etag": '"abc123"'},
            content=_page(),
        )

    staged = _fetcher(settings, handler).fetch_http(_entry())

    assert seen[0].headers["user-agent"] == USER_AGENT
    assert staged.source_id == "cancer_gov_example"
    assert staged.ts == "2026-10-18T170000Z"
    assert staged.file_name == "page.html"
    assert (staged.staging_dir / "page.html").read_bytes() == _page()
    assert staged.bytes == len(_page())
    record = json.loads((staged.staging_dir / "fetch.json").read_bytes())
    assert record == {
        "source_id": "cancer_gov_example",
        "method": "http",
        "url": "https://www.cancer.gov/example",
        "final_url": "https://www.cancer.gov/example",
        "http_status": 200,
        "headers": {
            "etag": '"abc123"',
            "last_modified": None,
            "content_type": "text/html; charset=utf-8",
        },
        "retrieved_at": "2026-10-18T17:00:00Z",
        "sha256": staged.sha256,
        "bytes": len(_page()),
        "tool_version": fetch_mod.TOOL_VERSION,
    }
    import hashlib

    assert staged.sha256 == hashlib.sha256(_page()).hexdigest()


def test_http_size_cap_refuses_large_body(tmp_path) -> None:
    settings = _settings(tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, headers={"content-type": "text/html"}, content=b"x" * (10 * 2**20 + 1)
        )

    with pytest.raises(FetchError) as excinfo:
        _fetcher(settings, handler).fetch_http(_entry())
    assert excinfo.value.reason == "too_large"
    assert not (settings.knowledge_data_dir / "staging").exists()


def test_http_wrong_content_type_refused(tmp_path) -> None:
    settings = _settings(tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, headers={"content-type": "application/pdf"}, content=b"%PDF-1.4 synthetic"
        )

    with pytest.raises(FetchError) as excinfo:
        _fetcher(settings, handler).fetch_http(_entry())
    assert excinfo.value.reason == "content_type"


def test_redirect_to_other_host_refused(tmp_path) -> None:
    settings = _settings(tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://www.cancer.gov/example":
            return httpx.Response(302, headers={"location": "https://other.example/page"})
        return httpx.Response(
            200, headers={"content-type": "text/html"}, content=_page()
        )

    with pytest.raises(FetchError) as excinfo:
        _fetcher(settings, handler).fetch_http(_entry())
    assert excinfo.value.reason == "redirect_host"


def test_redirect_within_registry_hosts_allowed(tmp_path) -> None:
    settings = _settings(tmp_path)
    entry = _entry(alt_urls=("https://www.cancer.gov/alt",))

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://www.cancer.gov/example":
            return httpx.Response(302, headers={"location": "https://www.cancer.gov/alt"})
        return httpx.Response(
            200, headers={"content-type": "text/html"}, content=_page()
        )

    staged = _fetcher(settings, handler).fetch_http(entry)
    assert staged.fetch_json["final_url"] == "https://www.cancer.gov/alt"


def test_retry_backoff_then_success(tmp_path) -> None:
    settings = _settings(tmp_path)
    sleeps: list[float] = []
    calls = itertools.count()

    def handler(request: httpx.Request) -> httpx.Response:
        if next(calls) < 2:
            return httpx.Response(503, content=b"busy")
        return httpx.Response(
            200, headers={"content-type": "text/html"}, content=_page()
        )

    clock = itertools.count(0.0, 10.0).__next__  # pacing never fires; only backoff sleeps
    staged = _fetcher(settings, handler, sleeps=sleeps, clock=clock).fetch_http(_entry())
    assert sleeps == [1.0, 2.0]
    assert (staged.staging_dir / "page.html").read_bytes() == _page()


def test_retry_exhausted_raises_http_status(tmp_path) -> None:
    settings = _settings(tmp_path)
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, content=b"down")

    with pytest.raises(FetchError) as excinfo:
        clock = itertools.count(0.0, 10.0).__next__
        _fetcher(settings, handler, sleeps=sleeps, clock=clock).fetch_http(_entry())
    assert excinfo.value.reason == "http_status"
    assert sleeps == [1.0, 2.0, 4.0]


def test_refuses_when_data_not_gitignored(tmp_path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    settings = _settings(repo)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, headers={"content-type": "text/html"}, content=_page()
        )

    fetcher = _fetcher(settings, handler)
    with pytest.raises(FetchError) as excinfo:
        fetcher.fetch_http(_entry())
    assert excinfo.value.reason == "data_not_gitignored"
    assert not (settings.knowledge_data_dir / "staging").exists()

    (repo / ".gitignore").write_text("/data/*\n", encoding="utf-8")
    staged = fetcher.fetch_http(_entry())
    assert (staged.staging_dir / "page.html").read_bytes() == _page()


def test_guard_skipped_outside_work_tree(tmp_path, monkeypatch) -> None:
    outside = tmp_path / "plain"
    outside.mkdir()
    settings = _settings(outside)
    monkeypatch.chdir(outside)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, headers={"content-type": "text/html"}, content=_page()
        )

    staged = _fetcher(settings, handler).fetch_http(_entry())
    assert staged.staging_dir.is_dir()


def test_ensure_gitignored_fail_closed_on_git_error(tmp_path, monkeypatch) -> None:
    def boom(*args, **kwargs):
        raise OSError("no git")

    monkeypatch.setattr(fetch_mod.subprocess, "run", boom)
    with pytest.raises(FetchError) as excinfo:
        ensure_gitignored(tmp_path / "data" / "knowledge" / "staging" / "x" / "y" / "page.html")
    assert excinfo.value.reason == "data_not_gitignored"


def test_fetch_http_without_url_is_config_error(tmp_path) -> None:
    settings = _settings(tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        return httpx.Response(200, content=b"unreachable")

    with pytest.raises(ConfigError) as excinfo:
        _fetcher(settings, handler).fetch_http(_entry(url=None))
    assert excinfo.value.reason == "invalid_value"
