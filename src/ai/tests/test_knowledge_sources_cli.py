"""Task 1 tracer: `sources validate` runs CWD-independently with the D-06 JSON contract."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx

AI_ROOT = Path(__file__).resolve().parents[1]
REPO = Path(__file__).resolve().parents[3]
VALID_TREE = AI_ROOT / "tests" / "fixtures" / "knowledge" / "registries" / "valid"
RECORDED = AI_ROOT / "tests" / "fixtures" / "knowledge" / "recorded"


def _env(**extra: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env.update(extra)
    return env


def _run_cli(cwd: Path, *argv: str, env_extra: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = _env(**(env_extra or {}))
    return subprocess.run(
        [sys.executable, "-m", "wsi_ai.knowledge.sources", *argv],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


def _copy_valid_tree(dest: Path) -> Path:
    target = dest / "knowledge"
    shutil.copytree(VALID_TREE, target)
    return target


def _add_efetch_alt_url(tree: Path) -> None:
    """Give the copied tree's efetch entry an eutils ``alt_url``.

    ``fetch`` refuses a final host outside the entry's ``url``/``alt_urls``
    hosts (D-18); the shared fixture entry names only the article page, so the
    test copy gains the E-utilities endpoint the fetcher actually calls.  Real
    registry entries carry their fetch endpoints the same way.
    """
    sources_yaml = tree / "sources.yaml"
    text = sources_yaml.read_text(encoding="utf-8")
    marker = '    url: "https://pmc.ncbi.nlm.nih.gov/articles/PMC1234567/"\n'
    assert marker in text
    sources_yaml.write_text(
        text.replace(
            marker,
            marker + '    alt_urls: ["https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"]\n',
            1,
        ),
        encoding="utf-8",
    )


def _one_json(proc: subprocess.CompletedProcess[str]) -> dict:
    lines = proc.stdout.strip().splitlines()
    assert len(lines) == 1, f"expected one stdout JSON object, got {len(lines)} lines: {proc.stdout[-2000:]}"
    return json.loads(lines[0])


def test_validate_fixture_tree_exit_0(tmp_path):
    tree = _copy_valid_tree(tmp_path)
    proc = _run_cli(tmp_path, "validate", "--knowledge-dir", str(tree))
    assert proc.returncode == 0, proc.stderr[-2000:]
    payload = _one_json(proc)
    assert payload["ok"] is True
    assert payload["command"] == "sources validate"
    assert payload["error"] is None
    assert Path(payload["paths"]["knowledge_dir"]).is_absolute()


def test_validate_invalid_tree_exit_2(tmp_path):
    tree = _copy_valid_tree(tmp_path)
    sources_yaml = tree / "sources.yaml"
    text = sources_yaml.read_text(encoding="utf-8")
    # Duplicate the first source entry by appending a copy with the same source_id.
    marker = "\n  - source_id: test_nci_page"
    assert marker in text
    first_block_end = text.index("\n  - source_id: test_pmc_article")
    first_block = text[text.index(marker) : first_block_end]
    sources_yaml.write_text(text + first_block, encoding="utf-8")
    proc = _run_cli(tmp_path, "validate", "--knowledge-dir", str(tree))
    assert proc.returncode == 2, proc.stderr[-2000:]
    payload = _one_json(proc)
    assert payload["ok"] is False
    assert payload["error"]["code"] == "registry_invalid"
    codes = [i["code"] for i in payload["issues"]]
    assert "duplicate_source_id" in codes


def test_relative_dir_flags_resolve_against_repo_root(tmp_path):
    rel = "src/ai/tests/fixtures/knowledge/registries/valid"
    proc = _run_cli(tmp_path, "validate", "--knowledge-dir", rel)
    assert proc.returncode == 0, proc.stderr[-2000:]
    payload = _one_json(proc)
    assert payload["ok"] is True
    printed = payload["paths"]["knowledge_dir"]
    assert printed.startswith(str(REPO)), printed
    assert not printed.startswith(str(tmp_path)), printed


def test_relative_env_exit_2_path_relative(tmp_path):
    proc = _run_cli(tmp_path, "validate", env_extra={"WSI_KNOWLEDGE_DIR": "rel"})
    assert proc.returncode == 2, proc.stderr[-2000:]
    payload = _one_json(proc)
    assert payload["ok"] is False
    assert payload["error"]["reason"] == "path_relative"


def test_usage_error_exit_2_json(tmp_path):
    proc = _run_cli(tmp_path, "frobnicate")
    assert proc.returncode == 2, proc.stderr[-2000:]
    payload = _one_json(proc)
    assert payload["ok"] is False
    assert payload["error"]["code"] == "usage"


def test_validate_reports_guard_and_glossary_issues(tmp_path):
    tree = _copy_valid_tree(tmp_path)
    (tree / "evil.pdf").write_bytes(b"%PDF-1.4 fake")
    proc = _run_cli(tmp_path, "validate", "--knowledge-dir", str(tree))
    assert proc.returncode == 2, proc.stderr[-2000:]
    payload = _one_json(proc)
    assert payload["ok"] is False
    assert payload["guard_issues"][0]["code"] == "forbidden_file_type"


def test_validate_kg_hook_not_available(tmp_path):
    tree = _copy_valid_tree(tmp_path)
    proc = _run_cli(tmp_path, "validate", "--knowledge-dir", str(tree))
    assert proc.returncode == 0, proc.stderr[-2000:]
    payload = _one_json(proc)
    assert payload["kg"] == "not_available"


def test_list_sorted_and_status_filter(tmp_path):
    tree = _copy_valid_tree(tmp_path)
    proc = _run_cli(tmp_path, "list", "--knowledge-dir", str(tree), "--status", "active")
    assert proc.returncode == 0, proc.stderr[-2000:]
    payload = _one_json(proc)
    assert payload["ok"] is True
    assert payload["command"] == "sources list"
    ids = [e["source_id"] for e in payload["entries"]]
    assert ids == sorted(ids)
    assert len(ids) == 4
    assert all(e["status"] == "active" for e in payload["entries"])
    for e in payload["entries"]:
        assert set(e) >= {"source_id", "status", "format", "acquisition", "licence_id", "language"}


def test_list_all_statuses(tmp_path):
    tree = _copy_valid_tree(tmp_path)
    proc = _run_cli(tmp_path, "list", "--knowledge-dir", str(tree))
    assert proc.returncode == 0, proc.stderr[-2000:]
    payload = _one_json(proc)
    assert len(payload["entries"]) == 5


def test_umbrella_cli_same_output(tmp_path):
    tree = _copy_valid_tree(tmp_path)
    direct = _run_cli(tmp_path, "validate", "--knowledge-dir", str(tree))
    assert direct.returncode == 0, direct.stderr[-2000:]
    env = _env()
    umbrella = subprocess.run(
        [sys.executable, "-m", "wsi_ai.knowledge.cli", "sources", "validate",
         "--knowledge-dir", str(tree)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert umbrella.returncode == 0, umbrella.stderr[-2000:]
    direct_payload = _one_json(direct)
    umbrella_lines = umbrella.stdout.strip().splitlines()
    assert len(umbrella_lines) == 1
    umbrella_payload = json.loads(umbrella_lines[0])
    assert umbrella_payload["command"] == "sources validate"
    assert umbrella_payload == direct_payload


# ------------------------------------------------------------------ Task 3: fetch


def _fetch_route(request: httpx.Request) -> httpx.Response:
    host = request.url.host
    if "cancer.gov" in host:
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            content=(RECORDED / "cancer_gov_page.html").read_bytes(),
        )
    if "nih.gov" in host:
        return httpx.Response(
            200,
            headers={"content-type": "text/xml"},
            content=(RECORDED / "efetch_ali_only.xml").read_bytes(),
        )
    raise AssertionError(f"unexpected fetch host: {request.url}")  # pragma: no cover


def _fetch_main(argv: list[str], transport: httpx.BaseTransport, capsys) -> tuple[int, dict]:
    from wsi_ai.knowledge import sources as sources_mod

    code = sources_mod.main(argv, _transport=transport)
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 1, f"expected one stdout JSON object: {lines[-3:]}"
    return code, json.loads(lines[0])


def _row(payload: dict, source_id: str) -> dict:
    rows = [r for r in payload["sources"] if r["source_id"] == source_id]
    assert len(rows) == 1, payload["sources"]
    return rows[0]


def test_fetch_cli_source_id_and_all_auto(tmp_path, monkeypatch, capsys) -> None:
    tree = _copy_valid_tree(tmp_path)
    _add_efetch_alt_url(tree)
    monkeypatch.setenv("WSI_KNOWLEDGE_DATA_DIR", str(tmp_path / "data"))
    transport = httpx.MockTransport(_fetch_route)

    code, payload = _fetch_main(
        ["fetch", "--source-id", "test_nci_page", "--knowledge-dir", str(tree)],
        transport,
        capsys,
    )
    assert code == 0, payload
    assert payload["ok"] is True
    assert payload["command"] == "sources fetch"
    row = _row(payload, "test_nci_page")
    page = (RECORDED / "cancer_gov_page.html").read_bytes()
    assert row["ok"] is True
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{6}Z", row["staging_ts"]) is not None
    assert row["sha256"] == hashlib.sha256(page).hexdigest()
    assert row["bytes"] == len(page)
    assert row["licence_url"] == "https://www.cancer.gov/policies/copyright-reuse"
    assert row["licence_quote"] == "Test licence statement."
    assert row["headers"]["content_type"] == "text/html; charset=utf-8"
    assert row["bot_check"] == "pass"
    assert row["error"] is None

    code, payload = _fetch_main(
        ["fetch", "--all-auto", "--knowledge-dir", str(tree)], transport, capsys
    )
    assert code == 0, payload
    assert {r["source_id"] for r in payload["sources"]} == {"test_nci_page", "test_pmc_article"}
    assert payload["staged"] == 2 and payload["failed"] == 0
    efetch_row = _row(payload, "test_pmc_article")
    assert efetch_row["ok"] is True
    assert efetch_row["licence_url"] == "https://creativecommons.org/licenses/by/4.0"
    assert efetch_row["bot_check"] == "not_applicable"
    assert (tmp_path / "data" / "staging" / "test_pmc_article").is_dir()


def test_fetch_cli_partial_failure_exit_4(tmp_path, monkeypatch, capsys) -> None:
    tree = _copy_valid_tree(tmp_path)
    _add_efetch_alt_url(tree)
    monkeypatch.setenv("WSI_KNOWLEDGE_DATA_DIR", str(tmp_path / "data"))

    def route(request: httpx.Request) -> httpx.Response:
        if "nih.gov" in request.url.host:
            return httpx.Response(404, content=b"gone")
        return _fetch_route(request)

    code, payload = _fetch_main(
        ["fetch", "--all-auto", "--knowledge-dir", str(tree)],
        httpx.MockTransport(route),
        capsys,
    )
    assert code == 4, payload
    assert payload["ok"] is False
    assert payload["staged"] == 1 and payload["failed"] == 1
    assert _row(payload, "test_nci_page")["ok"] is True
    failed = _row(payload, "test_pmc_article")
    assert failed["ok"] is False
    assert failed["error"]["code"] == "fetch_failed"
    assert failed["error"]["reason"] == "http_status"
    assert failed["bot_check"] == "not_checked"
    assert (tmp_path / "data" / "staging" / "test_nci_page").is_dir()


def _stage_http_for_pin(data_dir: Path):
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
        source_id="test_nci_page",
        status="active",
        url="https://www.cancer.gov/test/nsclc-patient-page",
        format="html",
        acquisition="http",
        licence=Licence(id="LicenseRef-NCI-free-of-copyright"),
        html=HtmlOptions(profile="cancer_gov", main_selector="main"),
    )
    body = (RECORDED / "cancer_gov_page.html").read_bytes()
    fetcher = Fetcher(
        settings,
        transport=httpx.MockTransport(_fetch_route),
        sleep=lambda _s: None,
        clock=lambda: 0.0,
        now=lambda: datetime(2026, 10, 18, 17, 0, 0, tzinfo=UTC),
    )
    return fetcher.stage(
        entry,
        "http",
        body,
        url="https://www.cancer.gov/test/nsclc-patient-page",
        final_url="https://www.cancer.gov/test/nsclc-patient-page",
        status=200,
        headers=httpx.Headers({"content-type": "text/html; charset=utf-8"}),
    )


def _pin_cli(cwd: Path, *argv: str, data_dir: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "wsi_ai.knowledge.sources", *argv],
        cwd=cwd,
        env=_env(WSI_KNOWLEDGE_DATA_DIR=str(data_dir)),
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_paths_printed_absolute(tmp_path) -> None:
    tree = _copy_valid_tree(tmp_path)
    data_dir = tmp_path / "data"
    staged = _stage_http_for_pin(data_dir)

    proc = _pin_cli(
        tmp_path,
        "pin",
        "--source-id",
        "test_nci_page",
        "--pinned-by",
        "Test Curator",
        "--knowledge-dir",
        str(tree),
        "--from-staging",
        staged.ts,
        data_dir=data_dir,
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    for value in _one_json(proc)["paths"].values():
        assert Path(value).is_absolute(), value

    converted = tmp_path / "converted.html"
    converted.write_bytes((RECORDED / "cancer_gov_page.html").read_bytes())
    proc = _pin_cli(
        tmp_path,
        "pin",
        "--source-id",
        "test_cdc_manual",
        "--pinned-by",
        "Test Curator",
        "--knowledge-dir",
        str(tree),
        "--manual",
        "--file",
        "converted.html",
        "--acquired-by",
        "Test Curator",
        "--retrieved-at",
        "2024-07-01",
        data_dir=data_dir,
    )
    assert proc.returncode == 0, proc.stderr[-2000:] + proc.stdout[-2000:]
    assert _one_json(proc)["paths"]["file"] == str(converted)

    proc = _pin_cli(
        tmp_path,
        "verify",
        "--knowledge-dir",
        str(tree),
        "--source-id",
        "test_nci_page",
        data_dir=data_dir,
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    payload = _one_json(proc)
    for value in payload["paths"].values():
        assert Path(value).is_absolute(), value
    assert all(Path(value).is_absolute() for value in payload["raw_dirs"])


def test_pin_verify_relative_dir_flags_resolve_against_repo_root(tmp_path) -> None:
    tree = _copy_valid_tree(tmp_path / "tree")
    data_dir = tmp_path / "data"
    staged = _stage_http_for_pin(data_dir)
    lock_before = (tree / "sources.lock.yaml").read_bytes()

    proc = _pin_cli(
        tmp_path,
        "pin",
        "--source-id",
        "test_nci_page",
        "--pinned-by",
        "Test Curator",
        "--knowledge-dir",
        "tree/knowledge",
        "--from-staging",
        staged.ts,
        data_dir=data_dir,
    )
    assert proc.returncode == 2, proc.stderr[-2000:]
    assert (tree / "sources.lock.yaml").read_bytes() == lock_before
    assert staged.staging_dir.is_dir(), "refused pin consumes nothing"

    proc = _pin_cli(
        tmp_path,
        "verify",
        "--knowledge-dir",
        "tree/knowledge",
        "--source-id",
        "test_nci_page",
        data_dir=data_dir,
    )
    assert proc.returncode == 2, proc.stderr[-2000:]
