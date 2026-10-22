"""Pin tracer: staged fetch -> `sources pin --from-staging` -> immutable raw + sorted lock -> `sources verify`.

Task 1 of 11-11 (KB-02 acquisition CLI). Staging is produced in-process with a
``httpx.MockTransport`` (offline); the pin and verify paths go through the real
CLI in a subprocess from a foreign CWD, with ``WSI_KNOWLEDGE_DATA_DIR`` pointed
at a tmp data dir so the real knowledge store is never touched (R-40).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx
import yaml

AI_ROOT = Path(__file__).resolve().parents[1]
VALID_TREE = AI_ROOT / "tests" / "fixtures" / "knowledge" / "registries" / "valid"
RECORDED = AI_ROOT / "tests" / "fixtures" / "knowledge" / "recorded"

NOW = datetime(2026, 10, 18, 17, 0, 0, tzinfo=UTC)
PINNED_AT = datetime(2026, 10, 18, 17, 5, 0, tzinfo=UTC)

SOURCE_ID = "test_nci_page"
SOURCE_VERSION = "2025-05-15"
PAGE_URL = "https://www.cancer.gov/test/nsclc-patient-page"


def _env(**extra: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env.update(extra)
    return env


def _run_cli(
    cwd: Path,
    *argv: str,
    data_dir: Path,
    pythonpath_extra: Path | None = None,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = _env(WSI_KNOWLEDGE_DATA_DIR=str(data_dir), **(extra_env or {}))
    if pythonpath_extra is not None:
        env["PYTHONPATH"] = str(pythonpath_extra) + os.pathsep + env["PYTHONPATH"]
    return subprocess.run(
        [sys.executable, "-m", "wsi_ai.knowledge.sources", *argv],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


def _one_json(proc: subprocess.CompletedProcess[str]) -> dict:
    lines = proc.stdout.strip().splitlines()
    assert len(lines) == 1, f"expected one stdout JSON object, got {len(lines)}: {proc.stdout[-2000:]}"
    return json.loads(lines[0])


def _copy_valid_tree(dest: Path) -> Path:
    import shutil

    target = dest / "knowledge"
    shutil.copytree(VALID_TREE, target)
    return target


def _stage_http(data_dir: Path):
    """Stage the NCI fixture page in-process (offline MockTransport, fixed clock)."""
    from wsi_ai.knowledge.fetch import Fetcher
    from wsi_ai.knowledge.registry import HtmlOptions, Licence, SourceEntry
    from wsi_ai.knowledge.settings import KnowledgeSettings

    settings = KnowledgeSettings(
        knowledge_dir=data_dir / "knowledge",
        knowledge_data_dir=data_dir,
        indexes_dir=data_dir / "indexes",
        pinned_index_id=None,
        ollama_host="http://127.0.0.1:9",
        embed_timeout_s=120.0,
        http_timeout_s=30.0,
    )
    entry = SourceEntry(
        source_id=SOURCE_ID,
        status="active",
        url=PAGE_URL,
        format="html",
        acquisition="http",
        licence=Licence(id="LicenseRef-NCI-free-of-copyright"),
        html=HtmlOptions(profile="cancer_gov", main_selector="main"),
    )
    body = (RECORDED / "cancer_gov_page.html").read_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8", "etag": '"abc123"'},
            content=body,
        )

    fetcher = Fetcher(
        settings,
        transport=httpx.MockTransport(handler),
        sleep=lambda _s: None,
        clock=lambda: 0.0,
        now=lambda: NOW,
    )
    return fetcher.stage(
        entry,
        "http",
        body,
        url=PAGE_URL,
        final_url=PAGE_URL,
        status=200,
        headers=httpx.Headers({"content-type": "text/html; charset=utf-8"}),
    )


def test_pin_promotes_staging_and_writes_lock_sorted(tmp_path) -> None:
    tree = _copy_valid_tree(tmp_path / "tree")
    data_dir = tmp_path / "data"
    staged = _stage_http(data_dir)

    proc = _run_cli(
        tmp_path,
        "pin",
        "--source-id",
        SOURCE_ID,
        "--pinned-by",
        "Test Curator",
        "--knowledge-dir",
        str(tree),
        "--from-staging",
        staged.ts,
        data_dir=data_dir,
    )
    assert proc.returncode == 0, proc.stderr[-2000:] + proc.stdout[-2000:]
    payload = _one_json(proc)
    assert payload["ok"] is True
    assert payload["command"] == "sources pin"
    assert payload["error"] is None

    raw_file = data_dir / "raw" / SOURCE_ID / SOURCE_VERSION / "page.html"
    assert raw_file.read_bytes() == (RECORDED / "cancer_gov_page.html").read_bytes()
    fetch_record = json.loads((raw_file.parent / "fetch.json").read_bytes())
    assert fetch_record["sha256"] == staged.sha256
    assert not staged.staging_dir.exists(), "staging dir is gone after promotion"

    lock_text = (tree / "sources.lock.yaml").read_text(encoding="utf-8")
    lock = yaml.safe_load(lock_text)
    assert list(lock["pins"]) == sorted(lock["pins"]), "lock keys sorted"
    pin = lock["pins"][SOURCE_ID]
    assert pin["source_version"] == SOURCE_VERSION
    assert pin["method"] == "http"
    assert pin["url"] == PAGE_URL
    assert pin["final_url"] == PAGE_URL
    assert pin["raw_file"] == "page.html"
    assert pin["sha256"] == staged.sha256
    assert pin["bytes"] == len((RECORDED / "cancer_gov_page.html").read_bytes())
    assert pin["retrieved_at"] == staged.fetch_json["retrieved_at"]
    assert pin["pinned_by"] == "Test Curator"
    assert pin["pinned_at"].endswith("Z")


def test_pin_file_library_equals_cli(tmp_path, monkeypatch, capsys) -> None:
    import wsi_ai.knowledge.fetch as fetch_mod
    from wsi_ai.knowledge import sources as sources_mod

    tree_lib = _copy_valid_tree(tmp_path / "tree-lib")
    tree_cli = _copy_valid_tree(tmp_path / "tree-cli")
    data_lib = tmp_path / "data-lib"
    data_cli = tmp_path / "data-cli"
    staged_lib = _stage_http(data_lib)
    staged_cli = _stage_http(data_cli)
    assert staged_lib.sha256 == staged_cli.sha256

    fetch_mod.pin_file(
        tree_lib,
        SOURCE_ID,
        staged_lib.staging_dir / staged_lib.file_name,
        method="http",
        pinned_by="Test Curator",
        retrieved_at=str(staged_lib.fetch_json["retrieved_at"]),
        raw_root=data_lib / "raw",
        staged_fetch=staged_lib,
        pinned_at=PINNED_AT,
    )

    monkeypatch.setenv("WSI_KNOWLEDGE_DATA_DIR", str(data_cli))
    monkeypatch.setattr(fetch_mod, "_utcnow", lambda: PINNED_AT)
    code = sources_mod.main(
        [
            "pin",
            "--source-id",
            SOURCE_ID,
            "--pinned-by",
            "Test Curator",
            "--knowledge-dir",
            str(tree_cli),
            "--from-staging",
            staged_cli.ts,
        ]
    )
    assert code == 0, capsys.readouterr().out[-2000:]

    assert (tree_lib / "sources.lock.yaml").read_bytes() == (
        tree_cli / "sources.lock.yaml"
    ).read_bytes()
    raw_lib = data_lib / "raw" / SOURCE_ID / SOURCE_VERSION / "page.html"
    raw_cli = data_cli / "raw" / SOURCE_ID / SOURCE_VERSION / "page.html"
    assert raw_lib.read_bytes() == raw_cli.read_bytes()


def test_verify_ok_and_sha_mismatch(tmp_path) -> None:
    tree = _copy_valid_tree(tmp_path / "tree")
    data_dir = tmp_path / "data"
    staged = _stage_http(data_dir)
    proc = _run_cli(
        tmp_path,
        "pin",
        "--source-id",
        SOURCE_ID,
        "--pinned-by",
        "Test Curator",
        "--knowledge-dir",
        str(tree),
        "--from-staging",
        staged.ts,
        data_dir=data_dir,
    )
    assert proc.returncode == 0, proc.stderr[-2000:]

    verify = ["verify", "--knowledge-dir", str(tree), "--source-id", SOURCE_ID]
    proc = _run_cli(tmp_path, *verify, data_dir=data_dir)
    assert proc.returncode == 0, proc.stderr[-2000:] + proc.stdout[-2000:]
    payload = _one_json(proc)
    assert payload["ok"] is True
    assert payload["checks"] == [
        {
            "source_id": SOURCE_ID,
            "ok": True,
            "reason": None,
            "expected_sha256": staged.sha256,
            "actual_sha256": staged.sha256,
        }
    ]

    raw_file = data_dir / "raw" / SOURCE_ID / SOURCE_VERSION / "page.html"
    raw_file.write_bytes(b"X" + raw_file.read_bytes()[1:])
    proc = _run_cli(tmp_path, *verify, data_dir=data_dir)
    assert proc.returncode == 3, proc.stderr[-2000:]
    payload = _one_json(proc)
    assert payload["ok"] is False
    assert payload["error"]["code"] == "raw_integrity"
    assert payload["error"]["reason"] == "raw_sha_mismatch"
    assert payload["checks"][0]["ok"] is False
    assert payload["checks"][0]["reason"] == "raw_sha_mismatch"

    raw_file.unlink()
    proc = _run_cli(tmp_path, *verify, data_dir=data_dir)
    assert proc.returncode == 3, proc.stderr[-2000:]
    payload = _one_json(proc)
    assert payload["error"]["reason"] == "raw_missing"


# ------------------------------------------------------------------ Task 2


def _settings_for(data_dir: Path, knowledge_dir: Path | None = None):
    from wsi_ai.knowledge.settings import KnowledgeSettings

    return KnowledgeSettings(
        knowledge_dir=knowledge_dir or data_dir / "knowledge",
        knowledge_data_dir=data_dir,
        indexes_dir=data_dir / "indexes",
        pinned_index_id=None,
        ollama_host="http://127.0.0.1:9",
        embed_timeout_s=120.0,
        http_timeout_s=30.0,
    )


def _quiet_fetcher(settings, handler):
    from wsi_ai.knowledge.fetch import Fetcher

    return Fetcher(
        settings,
        transport=httpx.MockTransport(handler),
        sleep=lambda _s: None,
        clock=lambda: 0.0,
        now=lambda: NOW,
    )


def _http_entry():
    from wsi_ai.knowledge.registry import HtmlOptions, Licence, SourceEntry

    return SourceEntry(
        source_id=SOURCE_ID,
        status="active",
        url=PAGE_URL,
        format="html",
        acquisition="http",
        licence=Licence(id="LicenseRef-NCI-free-of-copyright"),
        html=HtmlOptions(profile="cancer_gov", main_selector="main"),
    )


def _http_handler(body: bytes):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            content=body,
        )

    return handler


def _page_bytes() -> bytes:
    return (RECORDED / "cancer_gov_page.html").read_bytes()


def _changed_page_bytes() -> bytes:
    return (
        b"<html><head><title>Changed</title></head>"
        b"<body><main><p>Changed body.</p></main></body></html>"
    )


def _pin_http_cli(cwd: Path, tree: Path, data_dir: Path, ts: str):
    return _run_cli(
        cwd,
        "pin",
        "--source-id",
        SOURCE_ID,
        "--pinned-by",
        "Test Curator",
        "--knowledge-dir",
        str(tree),
        "--from-staging",
        ts,
        data_dir=data_dir,
    )


def _manual_pin_argv(
    tree: Path, converted: Path, *, original: Path | None = None, retrieved_at: str = "2024-07-01"
) -> list[str]:
    argv = [
        "pin",
        "--source-id",
        "test_cdc_manual",
        "--pinned-by",
        "Test Curator",
        "--knowledge-dir",
        str(tree),
        "--manual",
        "--file",
        str(converted),
        "--acquired-by",
        "Test Curator",
        "--retrieved-at",
        retrieved_at,
        "--acquired-from-url",
        "https://www.cdc.gov/test/lung-cancer-basics.html",
    ]
    if original is not None:
        argv += ["--original-file", str(original)]
    return argv


def _lock_pins(tree: Path) -> dict:
    return yaml.safe_load((tree / "sources.lock.yaml").read_text(encoding="utf-8"))["pins"]


def test_manual_pin_requires_acquired_by_and_date(tmp_path) -> None:
    import pytest

    import wsi_ai.knowledge.fetch as fetch_mod
    from wsi_ai.knowledge.errors import RegistryError

    tree = _copy_valid_tree(tmp_path / "tree")
    data_dir = tmp_path / "data"
    converted = tmp_path / "converted.html"
    converted.write_bytes(_page_bytes())

    with pytest.raises(RegistryError) as excinfo:
        fetch_mod.pin_file(
            tree,
            "test_cdc_manual",
            converted,
            method="manual",
            pinned_by="Test Curator",
            retrieved_at="2024-07-01",
            raw_root=data_dir / "raw",
        )
    codes = [(i.code, i.detail) for i in excinfo.value.issues]
    assert ("lock_invalid", "/pins/test_cdc_manual/acquired_by") in codes

    missing = [
        "pin",
        "--source-id",
        "test_cdc_manual",
        "--pinned-by",
        "Test Curator",
        "--knowledge-dir",
        str(tree),
        "--manual",
        "--file",
        str(converted),
    ]
    proc = _run_cli(tmp_path, *missing, data_dir=data_dir)
    assert proc.returncode == 2, proc.stderr[-2000:]

    argv = _manual_pin_argv(tree, converted, retrieved_at="07/01/2024")
    proc = _run_cli(tmp_path, *argv, data_dir=data_dir)
    assert proc.returncode == 2, proc.stderr[-2000:]
    assert _one_json(proc)["error"]["code"] == "config_invalid"


def test_manual_pin_original_file_sha(tmp_path) -> None:
    tree = _copy_valid_tree(tmp_path / "tree")
    data_dir = tmp_path / "data"
    converted = tmp_path / "converted.html"
    original = tmp_path / "original.doc"
    converted.write_bytes(_page_bytes())
    original.write_bytes(b"\x00\x01 fake word bytes")

    proc = _run_cli(tmp_path, *_manual_pin_argv(tree, converted, original=original), data_dir=data_dir)
    assert proc.returncode == 0, proc.stderr[-2000:] + proc.stdout[-2000:]
    pin = _lock_pins(tree)["test_cdc_manual"]
    import hashlib

    assert pin["method"] == "manual"
    assert pin["acquired_by"] == "Test Curator"
    assert pin["retrieved_at"] == "2024-07-01T00:00:00Z"
    assert pin["sha256"] == hashlib.sha256(_page_bytes()).hexdigest()
    assert pin["original_sha256"] == hashlib.sha256(b"\x00\x01 fake word bytes").hexdigest()
    raw_file = data_dir / "raw" / "test_cdc_manual" / "2024-07-01" / "converted.html"
    assert raw_file.read_bytes() == _page_bytes()


def test_repo_pin_copies_repo_file(tmp_path) -> None:
    tree = _copy_valid_tree(tmp_path / "tree")
    data_dir = tmp_path / "data"
    firstparty = tree / "firstparty"
    firstparty.mkdir()
    note = "<!-- first-party: project-authored (MIT) -->\n\n# Test note\n\nOur own words.\n"
    (firstparty / "test_note.md").write_text(note, encoding="utf-8")

    proc = _run_cli(
        tmp_path,
        "pin",
        "--source-id",
        "firstparty_test_note",
        "--pinned-by",
        "Test Curator",
        "--knowledge-dir",
        str(tree),
        "--from-repo",
        data_dir=data_dir,
    )
    assert proc.returncode == 0, proc.stderr[-2000:] + proc.stdout[-2000:]
    raw_file = data_dir / "raw" / "firstparty_test_note" / "v1" / "test_note.md"
    assert raw_file.read_text(encoding="utf-8") == note
    pin = _lock_pins(tree)["firstparty_test_note"]
    assert pin["method"] == "repo"
    assert pin["retrieved_at"].endswith("Z")
    assert pin["pinned_at"].endswith("Z")

    proc = _run_cli(
        tmp_path,
        "pin",
        "--source-id",
        SOURCE_ID,
        "--pinned-by",
        "Test Curator",
        "--knowledge-dir",
        str(tree),
        "--from-repo",
        data_dir=data_dir,
    )
    assert proc.returncode == 2, proc.stderr[-2000:]


def test_raw_version_conflict(tmp_path) -> None:
    tree = _copy_valid_tree(tmp_path / "tree")
    data_dir = tmp_path / "data"
    settings = _settings_for(data_dir)
    staged = _quiet_fetcher(settings, _http_handler(_page_bytes())).stage(
        _http_entry(),
        "http",
        _page_bytes(),
        url=PAGE_URL,
        final_url=PAGE_URL,
        status=200,
        headers=httpx.Headers({"content-type": "text/html; charset=utf-8"}),
    )
    assert _pin_http_cli(tmp_path, tree, data_dir, staged.ts).returncode == 0
    lock_before = (tree / "sources.lock.yaml").read_bytes()
    raw_file = data_dir / "raw" / SOURCE_ID / SOURCE_VERSION / "page.html"
    raw_before = raw_file.read_bytes()

    from wsi_ai.knowledge.fetch import Fetcher

    fetcher = Fetcher(
        settings,
        transport=httpx.MockTransport(_http_handler(_changed_page_bytes())),
        sleep=lambda _s: None,
        clock=lambda: 10.0,
        now=lambda: datetime(2026, 10, 18, 18, 0, 0, tzinfo=UTC),
    )
    staged2 = fetcher.fetch_http(_http_entry())
    assert staged2.sha256 != staged.sha256

    proc = _pin_http_cli(tmp_path, tree, data_dir, staged2.ts)
    assert proc.returncode == 3, proc.stderr[-2000:]
    payload = _one_json(proc)
    assert payload["error"]["code"] == "raw_integrity"
    assert payload["error"]["reason"] == "raw_version_conflict"
    assert (tree / "sources.lock.yaml").read_bytes() == lock_before
    assert raw_file.read_bytes() == raw_before
    assert staged2.staging_dir.is_dir(), "failed pin changes nothing, staging stays"


def test_same_bytes_pin_idempotent(tmp_path, monkeypatch, capsys) -> None:
    import wsi_ai.knowledge.fetch as fetch_mod
    from wsi_ai.knowledge import sources as sources_mod

    tree = _copy_valid_tree(tmp_path / "tree")
    data_dir = tmp_path / "data"
    settings = _settings_for(data_dir)

    from wsi_ai.knowledge.fetch import Fetcher

    staged1 = _quiet_fetcher(settings, _http_handler(_page_bytes())).stage(
        _http_entry(),
        "http",
        _page_bytes(),
        url=PAGE_URL,
        final_url=PAGE_URL,
        status=200,
        headers=httpx.Headers({"content-type": "text/html; charset=utf-8"}),
    )
    fetcher2 = Fetcher(
        settings,
        transport=httpx.MockTransport(_http_handler(_page_bytes())),
        sleep=lambda _s: None,
        clock=lambda: 10.0,
        now=lambda: datetime(2026, 10, 18, 18, 0, 0, tzinfo=UTC),
    )
    staged2 = fetcher2.fetch_http(_http_entry())
    assert staged1.ts != staged2.ts and staged1.sha256 == staged2.sha256

    monkeypatch.setenv("WSI_KNOWLEDGE_DATA_DIR", str(data_dir))
    monkeypatch.setattr(fetch_mod, "_utcnow", lambda: PINNED_AT)

    def pin(ts: str) -> int:
        code = sources_mod.main(
            [
                "pin",
                "--source-id",
                SOURCE_ID,
                "--pinned-by",
                "Test Curator",
                "--knowledge-dir",
                str(tree),
                "--from-staging",
                ts,
            ]
        )
        capsys.readouterr()
        return code

    assert pin(staged1.ts) == 0
    lock_before = (tree / "sources.lock.yaml").read_bytes()
    raw_file = data_dir / "raw" / SOURCE_ID / SOURCE_VERSION / "page.html"
    raw_before = raw_file.read_bytes()
    assert pin(staged2.ts) == 0
    assert (tree / "sources.lock.yaml").read_bytes() == lock_before
    assert raw_file.read_bytes() == raw_before


def _tamper_staged_url(staging_dir: Path, *, url: str, final_url: str) -> None:
    record_path = staging_dir / "fetch.json"
    record = json.loads(record_path.read_text(encoding="utf-8"))
    record["url"] = url
    record["final_url"] = final_url
    record_path.write_text(json.dumps(record, sort_keys=True), encoding="utf-8")


def test_lock_host_rules_http_efetch_api(tmp_path) -> None:
    from wsi_ai.knowledge.fetch import EFETCH_URL

    tree = _copy_valid_tree(tmp_path / "tree")
    data_dir = tmp_path / "data"
    settings = _settings_for(data_dir)

    staged = _quiet_fetcher(settings, _http_handler(_page_bytes())).stage(
        _http_entry(),
        "http",
        _page_bytes(),
        url=PAGE_URL,
        final_url=PAGE_URL,
        status=200,
        headers=httpx.Headers({"content-type": "text/html; charset=utf-8"}),
    )
    _tamper_staged_url(
        staged.staging_dir,
        url="https://example.invalid/test/nsclc-patient-page",
        final_url="https://example.invalid/test/nsclc-patient-page",
    )
    lock_before = (tree / "sources.lock.yaml").read_bytes()
    proc = _pin_http_cli(tmp_path, tree, data_dir, staged.ts)
    assert proc.returncode == 2, proc.stderr[-2000:]
    payload = _one_json(proc)
    assert payload["error"]["code"] == "registry_invalid"
    details = [i["detail"] for i in payload["issues"]]
    assert any("lock_host_mismatch" == i["code"] for i in payload["issues"])
    assert f"/pins/{SOURCE_ID}/url" in details
    assert not (data_dir / "raw").exists(), "refused before any file is written"
    assert (tree / "sources.lock.yaml").read_bytes() == lock_before

    from wsi_ai.knowledge.fetch import Fetcher
    from wsi_ai.knowledge.registry import Identifiers, Licence, SourceEntry

    efetch_entry = SourceEntry(
        source_id="test_pmc_article",
        status="active",
        url=EFETCH_URL,
        format="jats_xml",
        acquisition="efetch",
        identifiers=Identifiers(pmcid="PMC1234567"),
        licence=Licence(id="CC-BY-4.0"),
    )
    efetch_body = (RECORDED / "efetch_ali_only.xml").read_bytes()
    fetcher = Fetcher(
        settings,
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200, headers={"content-type": "text/xml"}, content=efetch_body
            )
        ),
        sleep=lambda _s: None,
        clock=lambda: 0.0,
        now=lambda: NOW,
    )
    staged_efetch = fetcher.fetch_efetch(efetch_entry)
    _tamper_staged_url(
        staged_efetch.staging_dir,
        url="https://example.invalid/efetch.fcgi?db=pmc&id=1234567&retmode=xml",
        final_url="https://example.invalid/efetch.fcgi?db=pmc&id=1234567&retmode=xml",
    )
    proc = _run_cli(
        tmp_path,
        "pin",
        "--source-id",
        "test_pmc_article",
        "--pinned-by",
        "Test Curator",
        "--knowledge-dir",
        str(tree),
        "--from-staging",
        staged_efetch.ts,
        data_dir=data_dir,
    )
    assert proc.returncode == 2, proc.stderr[-2000:]
    assert any("lock_host_mismatch" == i["code"] for i in _one_json(proc)["issues"])
    assert (tree / "sources.lock.yaml").read_bytes() == lock_before


def _mini_api_tree(dest: Path) -> Path:
    tree = dest / "knowledge"
    tree.mkdir(parents=True)
    (tree / "sources.yaml").write_text(
        """schema_version: "sources/1.0"
corpus_id: test_corpus_mini
corpus_version: "2026.10.0"
labels: [LUAD, LUSC]
sources:
  - source_id: test_gloss_api
    status: approved
    title: "Test glossary API"
    publisher: "National Cancer Institute"
    url: "https://webapis.cancer.gov/glossary/v1/Terms/search/Cancer.gov/Patient/English/Test?matchType=Begins&size=10"
    format: json_api
    acquisition: api
    language: en
    audience: patient
    jurisdiction: US
    publication_year: 2026
    source_version: "2026-10-01"
    evidence_type: terminology
    guideline_context: "Test glossary"
    licence:
      id: LicenseRef-NCI-free-of-copyright
      url: "https://www.cancer.gov/policies/copyright-reuse"
      verified_at: "2026-09-28"
      permissions: {store: true, index: true, display_excerpt: true, display_translation: notice_required,
                    ground_llm: true, quote_in_repo: true, commercial: true}
    attribution:
      citation: "Test glossary. NCI. {url}. Accessed {retrieved_at:%m/%d/%Y}."
      credit_line: "Test glossary was originally published by the National Cancer Institute."
      translation_notice: "The National Cancer Institute does not endorse this translation."
    default_applicable_labels: [LUAD, LUSC]
    sections:
      - {path: ["Terms"], topic: terminology}
    api:
      base_url: "https://webapis.cancer.gov/glossary/v1"
      dictionary: Cancer.gov
      audience: Patient
      language: English
      terms: [{term: "Test term", topic: terminology}]
    refetch: {cadence_days: 90, on_change: re-review}
""",
        encoding="utf-8",
    )
    (tree / "CHANGELOG.md").write_text("# Changelog\n\n## 2026.10.0\n\n- Test.\n", encoding="utf-8")
    return tree


def _stage_api_payload(data_dir: Path, *, url: str) -> str:
    import hashlib

    ts = "2026-10-18T170000Z"
    staging_dir = data_dir / "staging" / "test_gloss_api" / ts
    staging_dir.mkdir(parents=True)
    body = b'{"schema":"nci-glossary-bundle/1.0","terms":[]}\n'
    (staging_dir / "terms.json").write_bytes(body)
    record = {
        "source_id": "test_gloss_api",
        "method": "api",
        "url": url,
        "final_url": url,
        "http_status": 200,
        "headers": {"etag": None, "last_modified": None, "content_type": "application/json"},
        "retrieved_at": "2026-10-18T17:00:00Z",
        "sha256": hashlib.sha256(body).hexdigest(),
        "bytes": len(body),
        "tool_version": "fetch-1.0.0",
    }
    (staging_dir / "fetch.json").write_text(json.dumps(record), encoding="utf-8")
    return ts


def test_lock_host_rules_api(tmp_path) -> None:
    api_url = (
        "https://webapis.cancer.gov/glossary/v1/Terms/search/Cancer.gov/Patient/English/Test"
        "?matchType=Begins&size=10"
    )
    tree = _mini_api_tree(tmp_path / "tree")
    data_dir = tmp_path / "data"

    proc = _run_cli(
        tmp_path, "validate", "--knowledge-dir", str(tree), data_dir=data_dir
    )
    assert proc.returncode == 0, proc.stderr[-2000:] + proc.stdout[-2000:]

    ts = _stage_api_payload(data_dir, url=api_url)
    proc = _run_cli(
        tmp_path,
        "pin",
        "--source-id",
        "test_gloss_api",
        "--pinned-by",
        "Test Curator",
        "--knowledge-dir",
        str(tree),
        "--from-staging",
        ts,
        data_dir=data_dir,
    )
    assert proc.returncode == 0, proc.stderr[-2000:] + proc.stdout[-2000:]
    assert _lock_pins(tree)["test_gloss_api"]["method"] == "api"

    tree2 = _mini_api_tree(tmp_path / "tree2")
    data2 = tmp_path / "data2"
    ts2 = _stage_api_payload(data2, url=api_url)
    _tamper_staged_url(
        data2 / "staging" / "test_gloss_api" / ts2,
        url="https://example.invalid/glossary/v1/Terms",
        final_url="https://example.invalid/glossary/v1/Terms",
    )
    assert not (tree2 / "sources.lock.yaml").exists()
    proc = _run_cli(
        tmp_path,
        "pin",
        "--source-id",
        "test_gloss_api",
        "--pinned-by",
        "Test Curator",
        "--knowledge-dir",
        str(tree2),
        "--from-staging",
        ts2,
        data_dir=data2,
    )
    assert proc.returncode == 2, proc.stderr[-2000:]
    assert any("lock_host_mismatch" == i["code"] for i in _one_json(proc)["issues"])
    assert not (data2 / "raw").exists(), "refused before any file is written"
    assert not (tree2 / "sources.lock.yaml").exists()


def test_concurrent_pins_serialize(tmp_path) -> None:
    import threading

    from wsi_ai.knowledge.fetch import EFETCH_URL, Fetcher
    from wsi_ai.knowledge.registry import Identifiers, Licence, SourceEntry

    tree = _copy_valid_tree(tmp_path / "tree")
    data_dir = tmp_path / "data"
    settings = _settings_for(data_dir)
    staged_http = _quiet_fetcher(settings, _http_handler(_page_bytes())).stage(
        _http_entry(),
        "http",
        _page_bytes(),
        url=PAGE_URL,
        final_url=PAGE_URL,
        status=200,
        headers=httpx.Headers({"content-type": "text/html; charset=utf-8"}),
    )
    efetch_body = (RECORDED / "efetch_ali_only.xml").read_bytes()
    staged_efetch = Fetcher(
        settings,
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200, headers={"content-type": "text/xml"}, content=efetch_body
            )
        ),
        sleep=lambda _s: None,
        clock=lambda: 0.0,
        now=lambda: NOW,
    ).fetch_efetch(
        SourceEntry(
            source_id="test_pmc_article",
            status="active",
            url=EFETCH_URL,
            format="jats_xml",
            acquisition="efetch",
            identifiers=Identifiers(pmcid="PMC1234567"),
            licence=Licence(id="CC-BY-4.0"),
        )
    )

    results: dict[str, int] = {}

    def pin(source_id: str, ts: str) -> None:
        proc = _run_cli(
            tmp_path,
            "pin",
            "--source-id",
            source_id,
            "--pinned-by",
            "Test Curator",
            "--knowledge-dir",
            str(tree),
            "--from-staging",
            ts,
            data_dir=data_dir,
        )
        results[source_id] = proc.returncode

    threads = [
        threading.Thread(target=pin, args=(SOURCE_ID, staged_http.ts)),
        threading.Thread(target=pin, args=("test_pmc_article", staged_efetch.ts)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=180)
    assert results == {SOURCE_ID: 0, "test_pmc_article": 0}
    pins = _lock_pins(tree)
    assert pins[SOURCE_ID]["sha256"] == staged_http.sha256
    assert pins["test_pmc_article"]["sha256"] == staged_efetch.sha256


def test_pin_lock_busy_exit_4(tmp_path, monkeypatch, capsys) -> None:
    import wsi_ai.knowledge.fetch as fetch_mod
    from wsi_ai.knowledge import sources as sources_mod
    from wsi_ai.runtime.filelock import FileLock

    tree = _copy_valid_tree(tmp_path / "tree")
    data_dir = tmp_path / "data"
    staged = _stage_http(data_dir)

    raw_root = data_dir / "raw"
    raw_root.mkdir(parents=True)
    holder = FileLock(raw_root / ".lock-pin")
    holder.acquire(timeout_s=0)
    try:
        monkeypatch.setenv("WSI_KNOWLEDGE_DATA_DIR", str(data_dir))
        monkeypatch.setattr(fetch_mod, "_PIN_LOCK_TIMEOUT_S", 0, raising=False)
        code = sources_mod.main(
            [
                "pin",
                "--source-id",
                SOURCE_ID,
                "--pinned-by",
                "Test Curator",
                "--knowledge-dir",
                str(tree),
                "--from-staging",
                staged.ts,
            ]
        )
    finally:
        holder.release()
    assert code == 4
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["ok"] is False
    assert payload["error"]["code"] == "lock_busy"


def test_interrupted_pin_leaves_consistent_state(tmp_path) -> None:
    tree = _copy_valid_tree(tmp_path / "tree")
    data_dir = tmp_path / "data"
    staged = _stage_http(data_dir)
    assert _pin_http_cli(tmp_path, tree, data_dir, staged.ts).returncode == 0

    version_dir = data_dir / "raw" / SOURCE_ID / SOURCE_VERSION
    planted = version_dir / ".tmp-deadbeef"
    planted.mkdir()
    (planted / "junk.bin").write_bytes(b"partial")

    proc = _run_cli(
        tmp_path, "verify", "--knowledge-dir", str(tree), "--source-id", SOURCE_ID,
        data_dir=data_dir,
    )
    assert proc.returncode == 0, proc.stderr[-2000:] + proc.stdout[-2000:]

    converted = tmp_path / "converted.html"
    converted.write_bytes(_page_bytes())
    proc = _run_cli(tmp_path, *_manual_pin_argv(tree, converted), data_dir=data_dir)
    assert proc.returncode == 0, proc.stderr[-2000:] + proc.stdout[-2000:]
    assert not planted.exists(), "the next pin removes stale .tmp-* dirs"


def _snapshot_state(root: Path) -> dict[str, tuple[int, int]]:
    snapshot: dict[str, tuple[int, int]] = {}
    for path in [root, *root.rglob("*")]:
        if path.is_symlink() or not (path.is_file()):
            continue
        stat = path.stat()
        snapshot[path.relative_to(root).as_posix()] = (stat.st_size, stat.st_mtime_ns)
    return snapshot


def _chmod_tree(root: Path, *, writable: bool) -> None:
    for path in [root, *root.rglob("*")]:
        if path.is_symlink():
            continue
        path.chmod(0o755 if path.is_dir() else (0o644 if writable else 0o444))
    if not writable:
        for path in [root, *sorted(root.rglob("*"), reverse=True)]:
            if not path.is_symlink() and path.is_dir():
                path.chmod(0o555)


_SITECUSTOMIZE = """\
import os
import socket

_LOG = os.environ.get("_WSI_KB_NET_LOG")
_LOOPBACK = {"127.0.0.1", "localhost", "::1"}

_orig_connect = socket.socket.connect


def _guarded_connect(self, address, *args, **kwargs):
    host = address[0] if isinstance(address, tuple) else address
    if host not in _LOOPBACK:
        if _LOG:
            with open(_LOG, "a", encoding="utf-8") as handle:
                handle.write(str(host) + "\\n")
        raise OSError("network blocked in test")
    return _orig_connect(self, address, *args, **kwargs)


socket.socket.connect = _guarded_connect
"""


def test_verify_readonly_raw_dirs_no_writes_no_network(tmp_path) -> None:
    tree = _copy_valid_tree(tmp_path / "tree")
    data_dir = tmp_path / "data"
    staged = _stage_http(data_dir)
    assert _pin_http_cli(tmp_path, tree, data_dir, staged.ts).returncode == 0
    raw_root = data_dir / "raw"

    site_dir = tmp_path / "siteguard"
    site_dir.mkdir()
    (site_dir / "sitecustomize.py").write_text(_SITECUSTOMIZE, encoding="utf-8")
    net_log = tmp_path / "net.log"

    before_tree = _snapshot_state(tree)
    before_raw = _snapshot_state(raw_root)
    _chmod_tree(tree, writable=False)
    _chmod_tree(raw_root, writable=False)
    try:
        proc = _run_cli(
            tmp_path, "validate", "--knowledge-dir", str(tree), data_dir=data_dir,
            pythonpath_extra=site_dir, extra_env={"_WSI_KB_NET_LOG": str(net_log)},
        )
        assert proc.returncode == 0, proc.stderr[-2000:] + proc.stdout[-2000:]
        proc = _run_cli(
            tmp_path,
            "verify",
            "--knowledge-dir",
            str(tree),
            "--raw-dir",
            str(raw_root),
            "--source-id",
            SOURCE_ID,
            data_dir=data_dir,
            pythonpath_extra=site_dir,
            extra_env={"_WSI_KB_NET_LOG": str(net_log)},
        )
        assert proc.returncode == 0, proc.stderr[-2000:] + proc.stdout[-2000:]
        assert _snapshot_state(tree) == before_tree
        assert _snapshot_state(raw_root) == before_raw
        assert not net_log.exists(), "no non-loopback connect was attempted"
    finally:
        _chmod_tree(tree, writable=True)
        _chmod_tree(raw_root, writable=True)


def test_verify_raw_dir_first_match_wins(tmp_path) -> None:
    import shutil

    tree = _copy_valid_tree(tmp_path / "tree")
    data_dir = tmp_path / "data"
    staged = _stage_http(data_dir)
    assert _pin_http_cli(tmp_path, tree, data_dir, staged.ts).returncode == 0

    other = tmp_path / "other-raw"
    wrong_file = other / SOURCE_ID / SOURCE_VERSION / "page.html"
    wrong_file.parent.mkdir(parents=True)
    shutil.copyfile(data_dir / "raw" / SOURCE_ID / SOURCE_VERSION / "page.html", wrong_file)
    wrong_file.write_bytes(b"X" + wrong_file.read_bytes()[1:])

    base = ["verify", "--knowledge-dir", str(tree), "--source-id", SOURCE_ID]
    proc = _run_cli(
        tmp_path, *base, "--raw-dir", str(other), "--raw-dir", str(data_dir / "raw"),
        data_dir=data_dir,
    )
    assert proc.returncode == 3, proc.stderr[-2000:]
    assert _one_json(proc)["error"]["reason"] == "raw_sha_mismatch"

    proc = _run_cli(
        tmp_path, *base, "--raw-dir", str(data_dir / "raw"), "--raw-dir", str(other),
        data_dir=data_dir,
    )
    assert proc.returncode == 0, proc.stderr[-2000:] + proc.stdout[-2000:]


def test_lock_busy_maps_to_exit_4() -> None:
    from wsi_ai.knowledge.errors import error_payload, exit_code_for
    from wsi_ai.runtime.filelock import LockBusyError

    exc = LockBusyError("Lock busy: .lock-pin")
    assert exit_code_for(exc) == 4
    assert error_payload(exc) == {
        "code": "lock_busy",
        "reason": "lock_busy",
        "message": "Lock busy: .lock-pin",
    }

