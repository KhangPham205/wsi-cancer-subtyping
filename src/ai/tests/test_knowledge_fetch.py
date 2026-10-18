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
from wsi_ai.knowledge import _jats
from wsi_ai.knowledge import fetch as fetch_mod
from wsi_ai.knowledge.errors import ConfigError, FetchError
from wsi_ai.knowledge.fetch import EFETCH_URL, USER_AGENT, Fetcher, ensure_gitignored
from wsi_ai.knowledge.registry import (
    ApiOptions,
    ApiTerm,
    Exclusion,
    HtmlOptions,
    Identifiers,
    Licence,
    LockFile,
    Registry,
    RegistryFile,
    SourceEntry,
)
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


def test_efetch_service_host_allowed_with_article_page_url(tmp_path) -> None:
    """11-27: a real-style efetch entry (url = article page) fetches from eutils."""
    settings = _settings(tmp_path)
    requests: list[httpx.Request] = []
    entry = _efetch_entry(url="https://pmc.ncbi.nlm.nih.gov/articles/PMC1234567/")
    staged = _fetcher(
        settings, _efetch_handler(_efetch_fixture("efetch_ali_only.xml"), requests)
    ).fetch_efetch(entry)
    assert staged.fetch_json["method"] == "efetch"
    assert staged.file_name == "PMC1234567.xml"


def test_efetch_redirect_off_service_host_refused(tmp_path) -> None:
    """11-27: the service-host allowance must not bless arbitrary hosts."""
    settings = _settings(tmp_path)
    entry = _efetch_entry(url="https://pmc.ncbi.nlm.nih.gov/articles/PMC1234567/")

    def handler(request: httpx.Request) -> httpx.Response:
        if "eutils.ncbi.nlm.nih.gov" in str(request.url):
            return httpx.Response(302, headers={"location": "https://other.example/x.xml"})
        return httpx.Response(
            200, headers={"content-type": "text/xml"}, content=b"<article/>"
        )

    with pytest.raises(FetchError) as excinfo:
        _fetcher(settings, handler).fetch_efetch(entry)
    assert excinfo.value.reason == "redirect_host"


def test_glossary_service_host_allowed_with_dictionary_page_url(tmp_path) -> None:
    """11-27: a real-style api entry (url = dictionary page) fetches from webapis."""
    settings = _settings(tmp_path)
    requests: list[httpx.Request] = []
    entry = _api_entry(url="https://www.cancer.gov/publications/dictionaries/cancer-terms")
    staged = _fetcher(settings, _glossary_handler(requests)).fetch_glossary(entry)
    assert staged.fetch_json["method"] == "api"
    assert staged.file_name == "terms.json"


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


# ------------------------------------------------------------------ Task 2: efetch + JATS


def _efetch_entry(**overrides) -> SourceEntry:
    kwargs: dict = {
        "source_id": "pmc_example",
        "status": "active",
        "url": EFETCH_URL,
        "format": "jats_xml",
        "acquisition": "efetch",
        "identifiers": Identifiers(pmcid="PMC1234567"),
        "licence": Licence(id="CC-BY-4.0"),
    }
    kwargs.update(overrides)
    return SourceEntry(**kwargs)


def _efetch_fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def _efetch_handler(
    body: bytes, requests: list[httpx.Request], *, status: int = 200
) -> Callable[[httpx.Request], httpx.Response]:
    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            status, headers={"content-type": "text/xml; charset=utf-8"}, content=body
        )

    return handler


def test_efetch_params_rate_and_jats_checks(tmp_path) -> None:
    settings = _settings(tmp_path)
    requests: list[httpx.Request] = []
    sleeps: list[float] = []
    fetcher = _fetcher(
        settings,
        _efetch_handler(_efetch_fixture("efetch_ali_only.xml"), requests),
        sleeps=sleeps,
    )
    entry = _efetch_entry()
    for _ in range(3):
        staged = fetcher.fetch_efetch(entry)
    assert staged.file_name == "PMC1234567.xml"
    assert (staged.staging_dir / "PMC1234567.xml").read_bytes() == _efetch_fixture(
        "efetch_ali_only.xml"
    )
    params = requests[0].url.params
    assert params["db"] == "pmc" and params["id"] == "1234567" and params["retmode"] == "xml"
    assert all(requests[n].url.params["id"] == "1234567" for n in range(3))
    assert sleeps == [0.34, 0.34]
    assert all(s >= 0.34 for s in sleeps)
    assert staged.fetch_json["url"] == f"{EFETCH_URL}?db=pmc&id=1234567&retmode=xml"


def test_efetch_ali_only_licence_accepted(tmp_path) -> None:
    settings = _settings(tmp_path)
    requests: list[httpx.Request] = []
    staged = _fetcher(
        settings, _efetch_handler(_efetch_fixture("efetch_ali_only.xml"), requests)
    ).fetch_efetch(_efetch_entry())
    assert staged.fetch_json["method"] == "efetch"
    assert staged.fetch_json["headers"]["content_type"] == "text/xml; charset=utf-8"


def test_efetch_xlink_licence_accepted(tmp_path) -> None:
    settings = _settings(tmp_path)
    requests: list[httpx.Request] = []
    staged = _fetcher(
        settings, _efetch_handler(_efetch_fixture("efetch_xlink_license.xml"), requests)
    ).fetch_efetch(_efetch_entry())
    assert (staged.staging_dir / "PMC1234567.xml").is_file()


def test_efetch_missing_license_rejected(tmp_path) -> None:
    settings = _settings(tmp_path)
    requests: list[httpx.Request] = []
    with pytest.raises(FetchError) as excinfo:
        _fetcher(
            settings, _efetch_handler(_efetch_fixture("efetch_no_license.xml"), requests)
        ).fetch_efetch(_efetch_entry())
    assert excinfo.value.reason == "licence_missing"
    assert not (settings.knowledge_data_dir / "staging").exists()


def test_efetch_wrong_pmcid_or_no_body_not_jats(tmp_path) -> None:
    settings = _settings(tmp_path)
    requests: list[httpx.Request] = []
    fetcher = _fetcher(
        settings, _efetch_handler(_efetch_fixture("efetch_ali_only.xml"), requests)
    )
    with pytest.raises(FetchError) as excinfo:
        fetcher.fetch_efetch(_efetch_entry(identifiers=Identifiers(pmcid="PMC9999999")))
    assert excinfo.value.reason == "not_jats"

    no_body = (
        b"<article><front><article-meta>"
        b'<article-id pub-id-type="pmcid">PMC1234567</article-id>'
        b"</article-meta></front></article>"
    )
    requests.clear()
    fetcher_nobody = _fetcher(settings, _efetch_handler(no_body, requests))
    with pytest.raises(FetchError) as excinfo:
        fetcher_nobody.fetch_efetch(_efetch_entry())
    assert excinfo.value.reason == "not_jats"

    requests.clear()
    fetcher_garbage = _fetcher(settings, _efetch_handler(b"<html>not xml", requests))
    with pytest.raises(FetchError) as excinfo:
        fetcher_garbage.fetch_efetch(_efetch_entry())
    assert excinfo.value.reason == "not_jats"


def test_xxe_external_entity_not_resolved(tmp_path) -> None:
    from lxml import etree

    settings = _settings(tmp_path)
    requests: list[httpx.Request] = []
    hostile = (
        b'<?xml version="1.0"?>'
        b'<!DOCTYPE article SYSTEM "http://example.invalid/x.dtd" '
        b'[<!ENTITY e SYSTEM "file:///etc/hostname">]>'
        b"<article><front><article-meta>"
        b'<article-id pub-id-type="pmcid">PMC1234567</article-id>'
        b'<permissions><license xmlns:ali="http://www.niso.org/schemas/ali/1.0/">'
        b"<ali:license_ref>https://creativecommons.org/licenses/by/4.0/</ali:license_ref>"
        b"</license></permissions></article-meta></front>"
        b"<body><p>&e;</p></body></article>"
    )
    article = _jats.parse_jats_article(hostile)
    serialised = etree.tostring(article, encoding="unicode")
    assert "&amp;e;" in serialised or "&e;" in serialised
    try:
        hostname = Path("/etc/hostname").read_text(encoding="utf-8").strip()
    except OSError:
        hostname = ""
    if hostname:
        assert hostname not in serialised
    staged = _fetcher(settings, _efetch_handler(hostile, requests)).fetch_efetch(
        _efetch_entry()
    )
    assert (staged.staging_dir / "PMC1234567.xml").is_file()
    assert len(requests) == 1  # no transport request beyond the efetch call itself


def test_jats_licence_urls_normalised() -> None:
    from lxml import etree

    article = etree.fromstring(
        b"<article>"
        b'<permissions xmlns:ali="http://www.niso.org/schemas/ali/1.0/" '
        b'xmlns:xlink="http://www.w3.org/1999/xlink">'
        b"<license><ali:license_ref>http://creativecommons.org/licenses/by/4.0/</ali:license_ref>"
        b'<ali:license_ref>https://creativecommons.org/licenses/by-nc/4.0</ali:license_ref>'
        b"</license>"
        b'<license xlink:href="http://creativecommons.org/licenses/by/4.0/">x</license>'
        b"</permissions></article>"
    )
    assert _jats.jats_licence_urls(article) == [
        "https://creativecommons.org/licenses/by-nc/4.0",
        "https://creativecommons.org/licenses/by/4.0",
    ]
    assert _jats.jats_pmcids(article) == []


def test_challenge_page_refused(tmp_path) -> None:
    settings = _settings(tmp_path)
    body = (FIXTURES / "challenge_page.html").read_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, headers={"content-type": "text/html; charset=utf-8"}, content=body
        )

    entry = _entry(html=HtmlOptions(profile="ncbi_bookshelf"))
    with pytest.raises(FetchError) as excinfo:
        _fetcher(settings, handler).fetch_http(entry)
    assert excinfo.value.reason == "unexpected_content"
    assert not (settings.knowledge_data_dir / "staging").exists()


def test_missing_marker_refused(tmp_path) -> None:
    settings = _settings(tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/html"},
            content=b"<html><head><title>Benign page</title></head>"
            b"<body><div>No main landmark here.</div></body></html>",
        )

    with pytest.raises(FetchError) as excinfo:
        _fetcher(settings, handler).fetch_http(_entry(html=HtmlOptions(profile="cancer_gov")))
    assert excinfo.value.reason == "unexpected_content"


# ------------------------------------------------------------------ Task 3: glossary api


def _api_entry(**overrides) -> SourceEntry:
    kwargs: dict = {
        "source_id": "gloss_example",
        "status": "active",
        "url": "https://webapis.cancer.gov/glossary/v1/Terms/search/Cancer.gov/Patient/English/Adenocarcinoma?matchType=Begins&size=10",
        "format": "json_api",
        "acquisition": "api",
        "api": ApiOptions(
            base_url="https://webapis.cancer.gov/glossary/v1",
            dictionary="Cancer.gov",
            audience="Patient",
            language="English",
            terms=(ApiTerm(term="Adenocarcinoma", topic="terminology"),),
        ),
        "licence": Licence(id="LicenseRef-NCI-free-of-copyright"),
    }
    kwargs.update(overrides)
    return SourceEntry(**kwargs)


def _glossary_handler(
    requests: list[httpx.Request], *, fail_searches: int = 0
) -> Callable[[httpx.Request], httpx.Response]:
    search_body = (FIXTURES / "glossary_search.json").read_bytes()
    results = json.loads(search_body)["results"]
    attempts = itertools.count()

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        path = request.url.path
        if "/Terms/search/" in path:
            if next(attempts) < fail_searches:
                return httpx.Response(429, content=b"slow down")
            return httpx.Response(
                200, headers={"content-type": "application/json"}, content=search_body
            )
        if "/Terms/" in path:
            term_id = path.rsplit("/", 1)[-1]
            pick = next(r for r in results if str(r["termId"]) == term_id)
            detail = {
                "termId": pick["termId"],
                "termName": pick["termName"],
                "definition": {
                    "html": "<p>rich text dropped.</p>",
                    "text": f"SYNTHETIC TEST TEXT — definition of {pick['termName']}.",
                },
                "pronunciation": {"key": "k", "audio": "https://example.invalid/a.mp3"},
                "media": [{"url": "https://example.invalid/m.jpg"}],
            }
            return httpx.Response(
                200,
                headers={"content-type": "application/json"},
                content=json.dumps(detail).encode("utf-8"),
            )
        raise AssertionError(f"unexpected glossary path: {path}")  # pragma: no cover

    return handler


def _two_term_entry() -> SourceEntry:
    return _api_entry(
        api=ApiOptions(
            base_url="https://webapis.cancer.gov/glossary/v1",
            dictionary="Cancer.gov",
            audience="Patient",
            language="English",
            terms=(
                ApiTerm(term="Adenocarcinoma", term_id=10, topic="terminology"),
                ApiTerm(term="Adenocarcinoma in situ", term_id=2, topic="terminology"),
            ),
        )
    )


def test_glossary_api_backoff_and_bundle_sorted(tmp_path) -> None:
    settings = _settings(tmp_path)
    requests: list[httpx.Request] = []
    sleeps: list[float] = []
    clock = itertools.count(0.0, 10.0).__next__
    fetcher = _fetcher(
        settings, _glossary_handler(requests, fail_searches=2), sleeps=sleeps, clock=clock
    )
    staged = fetcher.fetch_glossary(_two_term_entry())
    assert sleeps == [1.0, 2.0]
    assert staged.file_name == "terms.json"
    bundle = json.loads((staged.staging_dir / "terms.json").read_bytes())
    assert bundle["schema"] == "nci-glossary-bundle/1.0"
    assert bundle["dictionary"] == "Cancer.gov"
    assert [term["term_id"] for term in bundle["terms"]] == ["10", "2"]
    assert bundle["terms"][0] == {
        "term_id": "10",
        "term_name": "Adenocarcinoma",
        "definition_text": "SYNTHETIC TEST TEXT — definition of Adenocarcinoma.",
        "api_url": "https://webapis.cancer.gov/glossary/v1/Terms/Cancer.gov/Patient/English/10",
    }
    assert set(bundle["terms"][1]) == {"term_id", "term_name", "definition_text", "api_url"}
    raw = (staged.staging_dir / "terms.json").read_bytes()
    assert raw.endswith(b"\n") and json.loads(raw) == bundle
    assert staged.fetch_json["method"] == "api"


def test_glossary_exact_name_pick(tmp_path) -> None:
    settings = _settings(tmp_path)
    requests: list[httpx.Request] = []
    _fetcher(settings, _glossary_handler(requests)).fetch_glossary(_api_entry())
    detail_urls = [str(r.url) for r in requests if "/Terms/search/" not in r.url.path]
    assert detail_urls == [
        "https://webapis.cancer.gov/glossary/v1/Terms/Cancer.gov/Patient/English/10"
    ]


def test_glossary_no_exact_match_rejected(tmp_path) -> None:
    settings = _settings(tmp_path)
    requests: list[httpx.Request] = []
    entry = _api_entry(
        api=ApiOptions(
            base_url="https://webapis.cancer.gov/glossary/v1",
            dictionary="Cancer.gov",
            audience="Patient",
            language="English",
            terms=(ApiTerm(term="Missing term", topic="terminology"),),
        )
    )
    with pytest.raises(FetchError) as excinfo:
        _fetcher(settings, _glossary_handler(requests)).fetch_glossary(entry)
    assert excinfo.value.reason == "http_status"
    assert excinfo.value.detail == "term_not_found:Missing term"


def test_glossary_rate_spacing(tmp_path) -> None:
    settings = _settings(tmp_path)
    requests: list[httpx.Request] = []
    sleeps: list[float] = []
    _fetcher(settings, _glossary_handler(requests), sleeps=sleeps).fetch_glossary(
        _api_entry()
    )
    assert sleeps == [0.5]
    assert len(requests) == 2


def test_ncbi_email_never_persisted(tmp_path, caplog) -> None:
    tool, email, key = "kb-test-tool", "curator@example.test", "secret-key-123"
    settings = _settings(tmp_path, ncbi_tool=tool, ncbi_email=email, ncbi_api_key=key)
    requests: list[httpx.Request] = []
    with caplog.at_level("INFO", logger="wsi_ai.knowledge.fetch"):
        staged = _fetcher(
            settings, _efetch_handler(_efetch_fixture("efetch_ali_only.xml"), requests)
        ).fetch_efetch(_efetch_entry())
    params = requests[0].url.params
    assert params["tool"] == tool and params["email"] == email and params["api_key"] == key
    record_text = (staged.staging_dir / "fetch.json").read_text(encoding="utf-8")
    assert tool not in record_text and email not in record_text and key not in record_text
    assert tool not in staged.fetch_json["url"]
    assert all(
        tool not in p.name and email not in p.name and key not in p.name
        for p in staged.staging_dir.iterdir()
    )
    assert "pmc_example" in str(staged.staging_dir)
    assert tool not in caplog.text and email not in caplog.text and key not in caplog.text


def test_fetch_source_dispatch_and_skip_manual(tmp_path) -> None:
    settings = _settings(tmp_path)
    page_requests: list[httpx.Request] = []

    def page_handler(request: httpx.Request) -> httpx.Response:
        page_requests.append(request)
        return httpx.Response(
            200, headers={"content-type": "text/html"}, content=_page()
        )

    assert (
        _fetcher(settings, page_handler)
        .fetch_source(_entry())
        .fetch_json["method"]
        == "http"
    )

    efetch_requests: list[httpx.Request] = []
    assert (
        _fetcher(settings, _efetch_handler(_efetch_fixture("efetch_ali_only.xml"), efetch_requests))
        .fetch_source(_efetch_entry())
        .fetch_json["method"]
        == "efetch"
    )

    api_requests: list[httpx.Request] = []
    assert (
        _fetcher(settings, _glossary_handler(api_requests))
        .fetch_source(_api_entry())
        .fetch_json["method"]
        == "api"
    )

    noop: Callable[[httpx.Request], httpx.Response] = lambda request: httpx.Response(200)
    for acquisition in ("manual", "repo"):
        with pytest.raises(ConfigError) as excinfo:
            _fetcher(settings, noop).fetch_source(_entry(acquisition=acquisition))
        assert excinfo.value.reason == "invalid_value"
        assert excinfo.value.detail == "not_auto_fetchable"


def test_fetch_all_auto_selects_auto_sources(tmp_path) -> None:
    settings = _settings(tmp_path)
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.host or "")
        if request.url.host == "eutils.ncbi.nlm.nih.gov":
            return httpx.Response(503, content=b"down")
        if request.url.host == "www.cancer.gov":
            return httpx.Response(
                200, headers={"content-type": "text/html"}, content=_page()
            )
        return _glossary_handler([])(request)

    fetcher = Fetcher(
        settings,
        transport=httpx.MockTransport(handler),
        sleep=lambda s: None,
        clock=itertools.count(0.0, 10.0).__next__,
        now=lambda: NOW,
    )
    registry = Registry(
        knowledge_dir=tmp_path / "knowledge",
        file=RegistryFile(
            schema_version="sources/1.0",
            corpus_id="test_corpus",
            corpus_version="2026.10.0",
            labels=("lung",),
            sources=(),
        ),
        lock=LockFile(),
        entries=(
            _entry(source_id="http_ok"),
            _efetch_entry(source_id="efetch_down"),
            _api_entry(source_id="api_ok"),
            _entry(source_id="manual_one", acquisition="manual", url=None),
            _entry(
                source_id="excluded_one",
                status="excluded",
                exclusion=Exclusion(
                    reason="off topic for this test",
                    evidence_url="https://example.org/evidence",
                    checked_at="2026-10-18",
                ),
            ),
        ),
    )
    outcomes = fetch_mod.fetch_all_auto(registry, fetcher=fetcher)
    by_id = {outcome.source_id: outcome for outcome in outcomes}
    assert sorted(by_id) == ["api_ok", "efetch_down", "http_ok"]
    assert by_id["http_ok"].ok and by_id["http_ok"].staged is not None
    assert by_id["api_ok"].ok and by_id["api_ok"].staged is not None
    assert by_id["efetch_down"].ok is False
    assert by_id["efetch_down"].staged is None
    assert by_id["efetch_down"].error_code == "fetch_failed"
    assert by_id["efetch_down"].reason == "http_status"
