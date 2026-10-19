"""`sources check` (http conditional GET) and the never-modify guarantee (KB-02, 11-17).

Task 1 (tracer): a pinned http source is re-validated with a conditional GET
(``If-None-Match``/``If-Modified-Since`` from the pin); ``304`` and a ``200``
with the same sha are ``unchanged``, a different body is ``changed``.  With
``--write-staging`` a changed source is staged like ``fetch``; without it
nothing is written, and ``raw/`` + the lock are never touched either way.

Every test is offline: ``httpx.MockTransport`` serves the bytes.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import httpx

from wsi_ai.knowledge import fetch as fetch_mod
from wsi_ai.knowledge import sources as sources_mod
from wsi_ai.knowledge.canonical import sha256_hex
from wsi_ai.knowledge.fetch import CHECK_STATES, Fetcher, check_source
from wsi_ai.knowledge.registry import (
    Licence,
    LockFile,
    Pin,
    Refetch,
    Registry,
    RegistryFile,
    SourceEntry,
)
from wsi_ai.knowledge.settings import KnowledgeSettings

RECORDED = Path(__file__).resolve().parent / "fixtures" / "knowledge" / "recorded"
NOW = datetime(2026, 10, 18, 17, 0, 0, tzinfo=UTC)
PAGE_URL = "https://www.cancer.gov/example"
OTHER_URL = "https://www.cancer.gov/other"
ETAG = '"example-etag-1"'
LAST_MODIFIED = "Wed, 01 Oct 2026 00:00:00 GMT"


def _settings(tmp_path: Path) -> KnowledgeSettings:
    return KnowledgeSettings(
        knowledge_dir=tmp_path / "knowledge",
        knowledge_data_dir=tmp_path / "data" / "knowledge",
        indexes_dir=tmp_path / "data" / "indexes" / "rag",
        pinned_index_id=None,
        ollama_host="http://127.0.0.1:9",
        embed_timeout_s=120.0,
        http_timeout_s=30.0,
    )


def _entry(source_id: str = "check_example", url: str = PAGE_URL) -> SourceEntry:
    return SourceEntry(
        source_id=source_id,
        status="active",
        url=url,
        format="html",
        acquisition="http",
        licence=Licence(id="LicenseRef-NCI-free-of-copyright"),
    )


def _pin(body: bytes, **overrides) -> Pin:
    kwargs: dict = {
        "source_version": "2025-05-15",
        "method": "http",
        "url": PAGE_URL,
        "final_url": PAGE_URL,
        "raw_file": "page.html",
        "sha256": sha256_hex(body),
        "bytes": len(body),
        "retrieved_at": "2026-10-01T00:00:00Z",
        "http_last_modified": LAST_MODIFIED,
        "etag": ETAG,
        "content_type": "text/html; charset=utf-8",
        "acquired_by": None,
        "pinned_by": "Test Curator",
        "pinned_at": "2026-10-01T00:00:00Z",
        "original_sha256": None,
    }
    kwargs.update(overrides)
    return Pin(**kwargs)


def _registry(
    tmp_path: Path, entries: list[SourceEntry], pins: dict[str, Pin]
) -> Registry:
    return Registry(
        knowledge_dir=tmp_path / "knowledge",
        file=RegistryFile(
            schema_version="sources/1.0",
            corpus_id="test_corpus",
            corpus_version="2026.10.0",
            labels=("LUAD", "LUSC"),
            sources=tuple(entries),
        ),
        lock=LockFile(schema_version="sources-lock/1.0", pins=pins),
        entries=tuple(entries),
    )


def _fetcher(
    settings: KnowledgeSettings, handler, *, now=None
) -> Fetcher:
    return Fetcher(
        settings,
        transport=httpx.MockTransport(handler),
        sleep=lambda _s: None,
        clock=lambda: 0.0,
        now=now if now is not None else (lambda: NOW),
    )


def _page() -> bytes:
    return (RECORDED / "cancer_gov_page.html").read_bytes()


def _ok_page(body: bytes, headers: dict | None = None) -> httpx.Response:
    merged = {"content-type": "text/html; charset=utf-8"}
    merged.update(headers or {})
    return httpx.Response(200, headers=merged, content=body)


# ------------------------------------------------------------------ Task 1: http tracer


def test_check_states_cover_the_reported_vocabulary() -> None:
    assert CHECK_STATES == (
        "unchanged",
        "changed",
        "retracted",
        "correction_notice",
        "overdue",
        "unreachable",
    )


def test_check_conditional_get_unchanged_304(tmp_path) -> None:
    settings = _settings(tmp_path)
    body = _page()
    entry = _entry()
    registry = _registry(tmp_path, [entry], {entry.source_id: _pin(body)})
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(304, headers={}, content=b"")

    outcome = check_source(_fetcher(settings, handler), registry, entry.source_id)

    assert seen[0].headers["if-none-match"] == ETAG
    assert seen[0].headers["if-modified-since"] == LAST_MODIFIED
    assert (outcome.source_id, outcome.state, outcome.staged) == (
        entry.source_id,
        "unchanged",
        None,
    )
    assert outcome.detail == "not_modified"
    assert not (settings.knowledge_data_dir / "staging").exists()


def test_check_200_same_sha_unchanged(tmp_path) -> None:
    settings = _settings(tmp_path)
    body = _page()
    entry = _entry()
    registry = _registry(tmp_path, [entry], {entry.source_id: _pin(body)})

    def handler(request: httpx.Request) -> httpx.Response:
        return _ok_page(body, {"etag": ETAG, "last-modified": LAST_MODIFIED})

    outcome = check_source(_fetcher(settings, handler), registry, entry.source_id)

    assert outcome.state == "unchanged"
    assert outcome.detail == "same_sha"
    assert outcome.staged is None


def test_check_200_changed_without_staging_writes_nothing(tmp_path) -> None:
    settings = _settings(tmp_path)
    entry = _entry()
    registry = _registry(tmp_path, [entry], {entry.source_id: _pin(_page())})
    changed = _page().replace(b"Synthetic", b"Altered")

    def handler(request: httpx.Request) -> httpx.Response:
        return _ok_page(changed, {"etag": '"v2"'})

    outcome = check_source(
        _fetcher(settings, handler), registry, entry.source_id, write_staging=False
    )

    assert outcome.state == "changed"
    assert outcome.detail == "sha_changed"
    assert outcome.staged is None
    assert not (settings.knowledge_data_dir / "staging").exists()


def test_check_200_changed_with_write_staging_stages_like_fetch(tmp_path) -> None:
    settings = _settings(tmp_path)
    entry = _entry()
    registry = _registry(tmp_path, [entry], {entry.source_id: _pin(_page())})
    changed = _page().replace(b"Synthetic", b"Altered")

    def handler(request: httpx.Request) -> httpx.Response:
        return _ok_page(changed, {"etag": '"v2"'})

    outcome = check_source(
        _fetcher(settings, handler), registry, entry.source_id, write_staging=True
    )

    assert outcome.state == "changed"
    assert outcome.staged is not None
    assert outcome.staged.sha256 == sha256_hex(changed)
    staged_file = outcome.staged.staging_dir / "page.html"
    assert staged_file.read_bytes() == changed
    record = json.loads((outcome.staged.staging_dir / "fetch.json").read_bytes())
    assert record["method"] == "http"
    assert record["sha256"] == sha256_hex(changed)


# ------------------------------------------------- never modifies raw, lock or registry


def _write_tree(tree: Path, data_dir: Path) -> None:
    """A minimal file-backed tree: two approved http sources, no review records needed."""
    entry_yaml = """\
  - source_id: {sid}
    status: approved
    title: "Test page {sid}"
    publisher: "National Cancer Institute"
    url: "{url}"
    format: html
    acquisition: http
    language: en
    audience: patient
    jurisdiction: US
    publication_year: 2025
    source_version: "2025-05-15"
    evidence_type: patient_education
    guideline_context: "Test page"
    licence:
      id: LicenseRef-NCI-free-of-copyright
      url: "https://www.cancer.gov/policies/copyright-reuse"
      verified_at: "2026-09-28"
      verified_quote: "Test licence statement."
      permissions: {{store: true, index: true, display_excerpt: true, display_translation: notice_required,
                    ground_llm: true, quote_in_repo: true, commercial: true}}
    display_allowed: true
    attribution:
      citation: "Test page. NCI. {{url}}. Accessed {{retrieved_at:%m/%d/%Y}}. Section: {{section}}."
      credit_line: "Originally published by the National Cancer Institute."
      translation_notice: "NCI does not endorse this translation."
    default_applicable_labels: [LUAD, LUSC]
    sections:
      - {{path: ["Overview"], topic: overview}}
    excluded_block_types: [figure, image, caption, reference_list, navigation]
    unknown_heading_policy: fail
    html: {{profile: cancer_gov, main_selector: "main"}}
    refetch: {{cadence_days: 90, on_change: re-review}}
"""
    tree.mkdir(parents=True, exist_ok=True)
    (tree / "sources.yaml").write_text(
        "# Test-only registry (11-17): two approved http sources.\n"
        'schema_version: "sources/1.0"\n'
        "corpus_id: test_corpus\n"
        'corpus_version: "2026.10.0"\n'
        "labels: [LUAD, LUSC]\n"
        "non_commercial_use: null\n"
        "sources:\n"
        + entry_yaml.format(sid="check_page_a", url=PAGE_URL)
        + entry_yaml.format(sid="check_page_b", url=OTHER_URL),
        encoding="utf-8",
    )
    (tree / "sources.lock.yaml").write_text(
        'schema_version: "sources-lock/1.0"\npins: {}\n', encoding="utf-8"
    )
    (tree / "CHANGELOG.md").write_text("## 2026.10.0\n", encoding="utf-8")
    (tree / "reviews").mkdir(exist_ok=True)


def _stage_and_pin(
    tree: Path, data_dir: Path, source_id: str, url: str
) -> fetch_mod.StagedFetch:
    from wsi_ai.knowledge.fetch import Fetcher, pin_file
    from wsi_ai.knowledge.settings import KnowledgeSettings

    settings = KnowledgeSettings(
        knowledge_dir=tree,
        knowledge_data_dir=data_dir,
        indexes_dir=data_dir / "indexes",
        pinned_index_id=None,
        ollama_host="http://127.0.0.1:9",
        embed_timeout_s=120.0,
        http_timeout_s=30.0,
    )
    body = _page()

    def handler(request: httpx.Request) -> httpx.Response:
        return _ok_page(body, {"etag": ETAG, "last-modified": LAST_MODIFIED})

    fetcher = Fetcher(
        settings,
        transport=httpx.MockTransport(handler),
        sleep=lambda _s: None,
        clock=lambda: 0.0,
        now=lambda: NOW,
    )
    from wsi_ai.knowledge.registry import SourceEntry as Entry

    staged = fetcher.fetch_http(
        Entry(
            source_id=source_id,
            status="approved",
            url=url,
            format="html",
            acquisition="http",
            licence=Licence(id="LicenseRef-NCI-free-of-copyright"),
        )
    )
    pin_file(
        tree,
        source_id,
        None,
        method="http",
        pinned_by="Test Curator",
        retrieved_at="2026-10-01T00:00:00Z",
        raw_root=data_dir / "raw",
        staged_fetch=staged,
    )
    return staged


def _snapshot(root: Path) -> dict[str, tuple[bytes, int]]:
    found: dict[str, tuple[bytes, int]] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file() and not path.is_symlink():
            stat = path.stat()
            found[str(path.relative_to(root))] = (path.read_bytes(), stat.st_mtime_ns)
    return found


def test_check_never_modifies_raw_or_lock(tmp_path, monkeypatch, capsys) -> None:
    tree = tmp_path / "knowledge"
    data_dir = tmp_path / "data" / "knowledge"
    _write_tree(tree, data_dir)
    _stage_and_pin(tree, data_dir, "check_page_a", PAGE_URL)
    _stage_and_pin(tree, data_dir, "check_page_b", OTHER_URL)

    raw_before = _snapshot(data_dir / "raw")
    content_before = {k: v for k, v in raw_before.items() if not k.endswith(".lock-pin")}
    assert len(content_before) == 4  # page.html + fetch.json per source
    lock_path = tree / "sources.lock.yaml"
    lock_before = (lock_path.read_bytes(), lock_path.stat().st_mtime_ns)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(304, headers={}, content=b"")

    monkeypatch.setenv("WSI_KNOWLEDGE_DIR", str(tree))
    monkeypatch.setenv("WSI_KNOWLEDGE_DATA_DIR", str(data_dir))
    # Only WSI_* keys the settings accept may stay; drop any others (e.g. NCBI).
    for key in [k for k in __import__("os").environ if k.startswith("WSI_KB_")]:
        monkeypatch.delenv(key, raising=False)

    code = sources_mod.main(["check", "--all"], _transport=httpx.MockTransport(handler))

    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["ok"] is True
    assert payload["command"] == "sources check"
    assert payload["results"] == {"check_page_a": "unchanged", "check_page_b": "unchanged"}
    assert set(payload["details"]) == {"check_page_a", "check_page_b"}
    assert "different raw bytes" in payload["note"]
    assert _snapshot(data_dir / "raw") == raw_before
    assert (lock_path.read_bytes(), lock_path.stat().st_mtime_ns) == lock_before


def test_check_refetch_entry_fields_present() -> None:
    # The manual/repo overdue branch (Task 2) reads cadence_days off SourceEntry.refetch.
    entry = _entry()
    assert entry.refetch is None
    manual = SourceEntry(
        source_id="check_manual",
        status="active",
        url=PAGE_URL,
        format="html",
        acquisition="manual",
        licence=Licence(id="LicenseRef-CDC-public-domain"),
        refetch=Refetch(cadence_days=90, on_change="re-review"),
    )
    assert manual.refetch is not None and manual.refetch.cadence_days == 90


# ------------------------------------------------------------------ Task 2: efetch + api + manual


def _epmc_result(name: str) -> dict:
    payload = json.loads((RECORDED / name).read_bytes())
    return payload["resultList"]["result"][0]


def test_classify_epmc_pubtype_retracted_case_insensitive() -> None:
    from wsi_ai.knowledge.fetch import classify_epmc

    assert classify_epmc({"pubTypeList": {"pubType": ["retracted publication"]}}) == "retracted"
    assert classify_epmc(_epmc_result("europepmc_retracted.json")) == "retracted"


def test_classify_epmc_retraction_comment() -> None:
    from wsi_ai.knowledge.fetch import classify_epmc

    result = {"commentCorrectionList": {"commentCorrection": [{"type": "RETRACTION IN"}]}}
    assert classify_epmc(result) == "retracted"


def test_classify_epmc_correction_types() -> None:
    from wsi_ai.knowledge.fetch import classify_epmc

    for kind in ("Erratum in", "Correction in", "Expression of concern in"):
        result = {"commentCorrectionList": {"commentCorrection": [{"type": kind}]}}
        assert classify_epmc(result) == "correction_notice", kind
    assert classify_epmc(_epmc_result("europepmc_erratum.json")) == "correction_notice"


def test_classify_epmc_clean_and_missing_keys() -> None:
    from wsi_ai.knowledge.fetch import classify_epmc

    assert classify_epmc(_epmc_result("europepmc_clean.json")) == "unchanged"
    assert classify_epmc({}) == "unchanged"
    assert classify_epmc({"pubTypeList": {"pubType": ["Research Article"]}}) == "unchanged"


def _pmc_entry(**overrides) -> SourceEntry:
    from wsi_ai.knowledge.registry import Identifiers

    kwargs: dict = {
        "source_id": "check_pmc",
        "status": "active",
        "url": "https://pmc.ncbi.nlm.nih.gov/articles/PMC1234567/",
        "identifiers": Identifiers(pmcid="PMC1234567"),
        "format": "jats_xml",
        "acquisition": "efetch",
        "licence": Licence(
            id="CC-BY-4.0", url="https://creativecommons.org/licenses/by/4.0/"
        ),
    }
    kwargs.update(overrides)
    return SourceEntry(**kwargs)


def _jats_body() -> bytes:
    return (RECORDED / "efetch_ali_only.xml").read_bytes()


def _changed_jats_body() -> bytes:
    body = _jats_body().replace(
        b"Synthetic article body.", b"Revised article body with new findings."
    )
    return body.replace(
        b"http://creativecommons.org/licenses/by/4.0/",
        b"https://creativecommons.org/licenses/by-nc/4.0/",
    )


def _stage_jats(settings: KnowledgeSettings, entry: SourceEntry, body: bytes) -> Pin:
    """The pin for serving *body* (pins are plain values; no registry tree needed)."""
    return _pin(
        body,
        source_version="2018-03-14",
        method="efetch",
        url="https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=1234567&retmode=xml",
        raw_file="PMC1234567.xml",
    )


def _write_raw(settings: KnowledgeSettings, source_id: str, version: str, name: str, body: bytes) -> None:
    target = settings.knowledge_data_dir / "raw" / source_id / version / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(body)


def _efetch_handler(jats: bytes, epmc_name: str):
    epmc = (RECORDED / epmc_name).read_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if "ebi.ac.uk" in host:
            return httpx.Response(200, headers={"content-type": "application/json"}, content=epmc)
        return httpx.Response(200, headers={"content-type": "text/xml"}, content=jats)

    return handler


def test_check_clean_efetch_unchanged(tmp_path) -> None:
    settings = _settings(tmp_path)
    entry = _pmc_entry()
    body = _jats_body()
    pin = _stage_jats(settings, entry, body)
    registry = _registry(tmp_path, [entry], {entry.source_id: pin})

    outcome = check_source(
        _fetcher(settings, _efetch_handler(body, "europepmc_clean.json")), registry, entry.source_id
    )

    assert outcome.state == "unchanged"
    assert outcome.staged is None


def test_check_retraction_flag(tmp_path) -> None:
    settings = _settings(tmp_path)
    entry = _pmc_entry()
    body = _jats_body()
    registry = _registry(tmp_path, [entry], {entry.source_id: _stage_jats(settings, entry, body)})

    outcome = check_source(
        _fetcher(settings, _efetch_handler(body, "europepmc_retracted.json")),
        registry,
        entry.source_id,
    )

    assert outcome.state == "retracted"
    assert outcome.staged is None


def test_check_correction_notice(tmp_path) -> None:
    settings = _settings(tmp_path)
    entry = _pmc_entry()
    body = _jats_body()
    registry = _registry(tmp_path, [entry], {entry.source_id: _stage_jats(settings, entry, body)})

    outcome = check_source(
        _fetcher(settings, _efetch_handler(body, "europepmc_erratum.json")),
        registry,
        entry.source_id,
    )

    assert outcome.state == "correction_notice"
    assert outcome.staged is None


def test_check_efetch_licence_change_reported(tmp_path) -> None:
    settings = _settings(tmp_path)
    entry = _pmc_entry()
    old = _jats_body()
    new = _changed_jats_body()
    assert sha256_hex(old) != sha256_hex(new)
    version = "2018-03-14"
    _write_raw(settings, entry.source_id, version, "PMC1234567.xml", old)
    pin = _pin(old, source_version=version, method="efetch", raw_file="PMC1234567.xml")
    registry = _registry(tmp_path, [entry], {entry.source_id: pin})

    outcome = check_source(
        _fetcher(settings, _efetch_handler(new, "europepmc_clean.json")),
        registry,
        entry.source_id,
    )

    assert outcome.state == "changed"
    assert outcome.detail == "licence_changed"
    assert outcome.staged is None


def _api_entry(**overrides) -> SourceEntry:
    from wsi_ai.knowledge.registry import ApiOptions, ApiTerm

    kwargs: dict = {
        "source_id": "check_terms",
        "status": "active",
        "url": "https://www.cancer.gov/publications/dictionaries/cancer-terms",
        "format": "json_api",
        "acquisition": "api",
        "licence": Licence(id="LicenseRef-NCI-free-of-copyright"),
        "api": ApiOptions(
            base_url="https://webapis.cancer.gov/glossary/v1",
            dictionary="Cancer.gov",
            audience="Patient",
            language="en",
            terms=(ApiTerm(term="Anemia", topic="terminology"),),
        ),
    }
    kwargs.update(overrides)
    return SourceEntry(**kwargs)


def _glossary_handler(definition: str):
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "/Terms/search/" in url:
            return httpx.Response(
                200, json={"results": [{"termId": "CDR0000045332", "termName": "Anemia"}]}
            )
        if "/Terms/" in url:
            return httpx.Response(200, json={"definition": {"text": definition}})
        raise AssertionError(f"unexpected glossary call: {url}")

    return handler


def _stage_terms(settings: KnowledgeSettings, entry: SourceEntry, definition: str):
    """Stage one glossary bundle over the mock transport; return its bytes (no lock write)."""
    from wsi_ai.knowledge.fetch import Fetcher

    fetcher = _fetcher(settings, _glossary_handler(definition))
    try:
        staged = fetcher.fetch_glossary(entry)
    finally:
        fetcher.close()
    return (staged.staging_dir / "terms.json").read_bytes()


def test_check_api_bundle_changed(tmp_path) -> None:
    settings = _settings(tmp_path)
    entry = _api_entry()
    pinned = _stage_terms(settings, entry, "A low red blood cell count.")
    registry = _registry(
        tmp_path,
        [entry],
        {
            entry.source_id: _pin(
                pinned, source_version="2025-05-15", method="api", raw_file="terms.json"
            )
        },
    )

    outcome = check_source(
        _fetcher(settings, _glossary_handler("A changed definition text.")),
        registry,
        entry.source_id,
    )

    assert outcome.state == "changed"
    assert outcome.staged is None


def test_check_manual_overdue(tmp_path) -> None:
    settings = _settings(tmp_path)
    entry = SourceEntry(
        source_id="check_manual",
        status="active",
        url=PAGE_URL,
        format="html",
        acquisition="manual",
        licence=Licence(id="LicenseRef-CDC-public-domain"),
        refetch=Refetch(cadence_days=90, on_change="re-review"),
    )
    pin = _pin(b"", retrieved_at="2026-01-01T00:00:00Z", method="manual")
    registry = _registry(tmp_path, [entry], {entry.source_id: pin})

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("manual check must not touch the network")

    outcome = check_source(
        _fetcher(settings, handler),
        registry,
        entry.source_id,
        now=datetime(2026, 10, 18, tzinfo=UTC),
    )

    assert outcome.state == "overdue"
    assert outcome.staged is None


def test_check_manual_fresh_unchanged_and_repo_acquisition(tmp_path) -> None:
    settings = _settings(tmp_path)
    entries = [
        SourceEntry(
            source_id="check_manual",
            status="active",
            url=PAGE_URL,
            format="html",
            acquisition="manual",
            licence=Licence(id="LicenseRef-CDC-public-domain"),
            refetch=Refetch(cadence_days=90, on_change="re-review"),
        ),
        SourceEntry(
            source_id="check_repo",
            status="active",
            url=None,
            format="markdown",
            acquisition="repo",
            first_party=True,
            licence=Licence(id="MIT"),
            repo_file="firstparty/note.md",
        ),
    ]
    pins = {
        "check_manual": _pin(b"", retrieved_at="2026-10-01T00:00:00Z", method="manual"),
        "check_repo": _pin(b"", retrieved_at="2026-10-01T00:00:00Z", method="repo"),
    }
    registry = _registry(tmp_path, entries, pins)

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("manual/repo check must not touch the network")

    for sid in ("check_manual", "check_repo"):
        outcome = check_source(
            _fetcher(settings, handler),
            registry,
            sid,
            now=datetime(2026, 10, 18, tzinfo=UTC),
        )
        assert outcome.state == "unchanged", sid
        assert outcome.detail == "re-acquire by hand", sid
        assert outcome.staged is None


def test_check_unreachable(tmp_path) -> None:
    settings = _settings(tmp_path)
    http_entry = _entry("check_http_ok")
    pmc_entry = _pmc_entry()
    body = _page()
    registry = _registry(
        tmp_path,
        [http_entry, pmc_entry],
        {
            http_entry.source_id: _pin(body),
            pmc_entry.source_id: _pin(
                _jats_body(), source_version="2018-03-14", method="efetch", raw_file="PMC1234567.xml"
            ),
        },
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if "eutils" in request.url.host:
            raise httpx.ConnectError("upstream down")
        return _ok_page(body)

    fetcher = _fetcher(settings, handler)
    pmc_outcome = check_source(fetcher, registry, pmc_entry.source_id)
    http_outcome = check_source(fetcher, registry, http_entry.source_id)

    assert pmc_outcome.state == "unreachable"
    assert pmc_outcome.staged is None
    assert (http_outcome.state, http_outcome.detail) == ("unchanged", "same_sha")


# ------------------------------------------------------------------ Task 3: diff


def _html_entry(**overrides) -> SourceEntry:
    from wsi_ai.knowledge.registry import HtmlOptions, SectionRule

    kwargs: dict = {
        "source_id": "diff_page",
        "status": "active",
        "url": "https://www.cancer.gov/diff",
        "format": "html",
        "acquisition": "http",
        "language": "en",
        "title": "Diff page",
        "source_version": "2025-05-15",
        "licence": Licence(id="LicenseRef-NCI-free-of-copyright"),
        "html": HtmlOptions(profile="generic"),
        "sections": (
            SectionRule(path=("Overview",), topic="overview"),
            SectionRule(path=("Methods",), topic="molecular_testing"),
        ),
    }
    kwargs.update(overrides)
    return SourceEntry(**kwargs)


def _left_html() -> bytes:
    return (
        b"<html><body><main>"
        b"<h2>Overview</h2><p>Alpha beta gamma delta.</p>"
        b"<h2>Methods</h2><p>Testing uses standard assays.</p>"
        b"</main></body></html>"
    )


def _right_html() -> bytes:
    return (
        b"<html><body><main>"
        b"<h2>Overview</h2><p>Alpha beta gamma delta.</p>"
        b"<p>Patients received pemetrexed 500 mg per square meter.</p>"
        b"<h2>Methods</h2><p>Testing uses standard assays.</p>"
        b"<p>An extra validation sentence.</p>"
        b"<h2>New Section</h2><p>Fresh unruled words here.</p>"
        b"</main></body></html>"
    )


def test_diff_reports_headings_and_dosage_delta(tmp_path, monkeypatch, capsys) -> None:
    from wsi_ai.knowledge.sources import main as sources_main

    tree = tmp_path / "knowledge"
    data_dir = tmp_path / "data" / "knowledge"
    _write_diff_tree(tree)
    left, right = _left_html(), _right_html()
    staged_ts = _pin_left_and_stage_right(tree, data_dir, left, right)

    before = _snapshot_all(tree, data_dir)
    monkeypatch.setenv("WSI_KNOWLEDGE_DIR", str(tree))
    monkeypatch.setenv("WSI_KNOWLEDGE_DATA_DIR", str(data_dir))
    code = sources_main(["diff", "--source-id", "diff_page", "--to", f"staging:{staged_ts}"])

    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["ok"] is True
    assert payload["command"] == "sources diff"
    assert "New Section" in payload["headings_added"]
    assert payload["headings_removed"] == []
    assert "New Section" in payload["unknown_headings"]
    assert payload["licence_changed"] is False
    assert payload["dosage_scan_delta"] == 1
    assert payload["block_delta"] == 1
    assert _snapshot_all(tree, data_dir) == before


def test_diff_section_change_ratio(tmp_path) -> None:
    from wsi_ai.knowledge.normalizers.run import normalize_raw_bytes
    from wsi_ai.knowledge.sources import _diff_docs, _normalize_side

    entry = _html_entry()
    left = (
        b"<html><body><main>"
        b"<h2>Overview</h2><p>Alpha beta gamma.</p>"
        b"<h2>Methods</h2><p>Stable text here.</p>"
        b"</main></body></html>"
    )
    right = left.replace(b"Alpha beta gamma.", b"Alpha beta delta.")
    left_res, left_urls, left_headings = _normalize_side(
        entry, left, source_sha256=sha256_hex(left)
    )
    right_res, right_urls, right_headings = _normalize_side(
        entry, right, source_sha256=sha256_hex(right)
    )
    assert left_urls == right_urls == set()
    report = _diff_docs(
        left_res,
        right_res,
        left_headings=left_headings,
        right_headings=right_headings,
        left_licence_urls=left_urls,
        right_licence_urls=right_urls,
    )

    ratio = report["section_change_ratio"]["Overview"]
    assert 0.0 < ratio <= 1.0
    assert report["section_change_ratio"]["Methods"] == 0.0
    assert report["licence_changed"] is False


def _jats_side(licence_ref: str, paragraph: str = "Kept introduction words.") -> bytes:
    return (
        "<article "
        'xmlns:ali="http://www.niso.org/schemas/ali/1.0/">'
        "<front><article-meta>"
        '<article-id pub-id-type="pmcid">PMC9999999</article-id>'
        "<permissions><license>"
        f"<ali:license_ref>{licence_ref}</ali:license_ref>"
        "</license></permissions>"
        "</article-meta></front>"
        "<body><sec><title>1. Introduction</title>"
        f"<p>{paragraph}</p>"
        "</sec></body></article>"
    ).encode("utf-8")


def _jats_entry(**overrides) -> SourceEntry:
    from wsi_ai.knowledge.registry import SectionRule

    kwargs: dict = {
        "source_id": "diff_jats",
        "status": "active",
        "url": "https://pmc.ncbi.nlm.nih.gov/articles/PMC9999999/",
        "format": "jats_xml",
        "acquisition": "efetch",
        "language": "en",
        "title": "Diff article",
        "source_version": "2024-01-01",
        "licence": Licence(
            id="CC-BY-4.0", url="https://creativecommons.org/licenses/by/4.0/"
        ),
        "sections": (SectionRule(path=("1. Introduction",), topic="ihc"),),
    }
    kwargs.update(overrides)
    return SourceEntry(**kwargs)


def test_diff_licence_change_jats(tmp_path) -> None:
    from wsi_ai.knowledge.sources import _diff_docs, _normalize_side

    entry = _jats_entry()
    left = _jats_side("http://creativecommons.org/licenses/by/4.0/")
    right = _jats_side("https://creativecommons.org/licenses/by-nc/4.0/")
    left_res, left_urls, _ = _normalize_side(entry, left, source_sha256=sha256_hex(left))
    right_res, right_urls, _ = _normalize_side(
        entry, right, source_sha256=sha256_hex(right)
    )
    report = _diff_docs(
        left_res,
        right_res,
        left_headings=["1. Introduction"],
        right_headings=["1. Introduction"],
        left_licence_urls=left_urls,
        right_licence_urls=right_urls,
    )

    assert report["licence_changed"] is True
    assert left_urls == {"https://creativecommons.org/licenses/by/4.0"}
    assert right_urls == {"https://creativecommons.org/licenses/by-nc/4.0"}


def test_diff_writes_nothing(tmp_path, monkeypatch, capsys) -> None:
    from wsi_ai.knowledge.sources import main as sources_main

    tree = tmp_path / "knowledge"
    data_dir = tmp_path / "data" / "knowledge"
    _write_diff_tree(tree)
    staged_ts = _pin_left_and_stage_right(tree, data_dir, _left_html(), _right_html())

    before = _snapshot_all(tree, data_dir)
    monkeypatch.setenv("WSI_KNOWLEDGE_DIR", str(tree))
    monkeypatch.setenv("WSI_KNOWLEDGE_DATA_DIR", str(data_dir))
    code = sources_main(["diff", "--source-id", "diff_page", "--to", f"staging:{staged_ts}"])
    after = _snapshot_all(tree, data_dir)

    assert code == 0
    assert after == before


def _write_diff_tree(tree: Path) -> None:
    """A minimal file-backed tree with one approved html entry (Overview + Methods)."""
    tree.mkdir(parents=True, exist_ok=True)
    (tree / "sources.yaml").write_text(
        "# Test-only registry (11-17): one approved html source for diff.\n"
        'schema_version: "sources/1.0"\n'
        "corpus_id: test_corpus\n"
        'corpus_version: "2026.10.0"\n'
        "labels: [LUAD, LUSC]\n"
        "non_commercial_use: null\n"
        "sources:\n"
        '  - source_id: diff_page\n'
        "    status: approved\n"
        '    title: "Test diff page"\n'
        '    publisher: "National Cancer Institute"\n'
        '    url: "https://www.cancer.gov/diff"\n'
        "    format: html\n"
        "    acquisition: http\n"
        "    language: en\n"
        "    audience: patient\n"
        "    jurisdiction: US\n"
        "    publication_year: 2025\n"
        '    source_version: "2025-05-15"\n'
        "    evidence_type: patient_education\n"
        '    guideline_context: "Test diff page"\n'
        "    licence:\n"
        "      id: LicenseRef-NCI-free-of-copyright\n"
        '      url: "https://www.cancer.gov/policies/copyright-reuse"\n'
        '      verified_at: "2026-09-28"\n'
        '      verified_quote: "Test licence statement."\n'
        "      permissions: {store: true, index: true, display_excerpt: true,\n"
        "                    display_translation: notice_required, ground_llm: true,\n"
        "                    quote_in_repo: true, commercial: true}\n"
        "    display_allowed: true\n"
        "    attribution:\n"
        '      citation: "Test diff page. NCI. {url}. Accessed {retrieved_at:%m/%d/%Y}. Section: {section}."\n'
        '      credit_line: "Originally published by the National Cancer Institute."\n'
        '      translation_notice: "NCI does not endorse this translation."\n'
        "    default_applicable_labels: [LUAD, LUSC]\n"
        "    sections:\n"
        "      - {path: [Overview], topic: overview}\n"
        "      - {path: [Methods], topic: molecular_testing}\n"
        "    excluded_block_types: [figure, image, caption, reference_list, navigation]\n"
        "    unknown_heading_policy: fail\n"
        '    html: {profile: generic, main_selector: "main"}\n'
        "    refetch: {cadence_days: 90, on_change: re-review}\n",
        encoding="utf-8",
    )
    (tree / "sources.lock.yaml").write_text(
        'schema_version: "sources-lock/1.0"\npins: {}\n', encoding="utf-8"
    )
    (tree / "CHANGELOG.md").write_text("## 2026.10.0\n", encoding="utf-8")
    (tree / "reviews").mkdir(exist_ok=True)


def _pin_left_and_stage_right(
    tree: Path, data_dir: Path, left: bytes, right: bytes
) -> str:
    """Pin *left* as the raw version, stage *right*; return the staging ts."""
    from wsi_ai.knowledge.fetch import Fetcher, pin_file
    from wsi_ai.knowledge.settings import KnowledgeSettings

    settings = KnowledgeSettings(
        knowledge_dir=tree,
        knowledge_data_dir=data_dir,
        indexes_dir=data_dir / "indexes",
        pinned_index_id=None,
        ollama_host="http://127.0.0.1:9",
        embed_timeout_s=120.0,
        http_timeout_s=30.0,
    )
    entry = SourceEntry(
        source_id="diff_page",
        status="approved",
        url="https://www.cancer.gov/diff",
        format="html",
        acquisition="http",
        licence=Licence(id="LicenseRef-NCI-free-of-copyright"),
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return _ok_page(left, {"etag": ETAG, "last-modified": LAST_MODIFIED})

    fetcher = Fetcher(
        settings,
        transport=httpx.MockTransport(handler),
        sleep=lambda _s: None,
        clock=lambda: 0.0,
        now=lambda: NOW,
    )
    try:
        staged = fetcher.fetch_http(entry)
        pin_file(
            tree,
            "diff_page",
            None,
            method="http",
            pinned_by="Test Curator",
            retrieved_at="2026-10-01T00:00:00Z",
            raw_root=data_dir / "raw",
            staged_fetch=staged,
        )
        moment = datetime(2026, 10, 19, 8, 0, 0, tzinfo=UTC)
        fetcher._now = lambda: moment  # noqa: SLF001 - deterministic staging ts
        staged_right = fetcher.stage(
            entry,
            "http",
            right,
            url="https://www.cancer.gov/diff",
            final_url="https://www.cancer.gov/diff",
            status=200,
            headers=httpx.Headers({"content-type": "text/html; charset=utf-8"}),
        )
    finally:
        fetcher.close()
    return staged_right.ts


def _snapshot_all(tree: Path, data_dir: Path) -> dict[str, tuple[bytes, int]]:
    merged: dict[str, tuple[bytes, int]] = {}
    for label, root in (("tree", tree), ("data", data_dir)):
        for path in sorted(root.rglob("*")):
            if path.is_file() and not path.is_symlink():
                stat = path.stat()
                merged[f"{label}/{path.relative_to(root)}"] = (
                    path.read_bytes(),
                    stat.st_mtime_ns,
                )
    return merged
