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
