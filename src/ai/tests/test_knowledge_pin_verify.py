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
    cwd: Path, *argv: str, data_dir: Path
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "wsi_ai.knowledge.sources", *argv],
        cwd=cwd,
        env=_env(WSI_KNOWLEDGE_DATA_DIR=str(data_dir)),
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
