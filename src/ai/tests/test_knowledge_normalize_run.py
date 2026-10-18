"""Screened normalisation run: verify → parse → decide → screen → doc + exclusions (KB-03).

Task 1 tracer: one prepared synthetic HTML source through the whole pipeline
via ``cli normalize --source-id``.  Task 2 adds the six-format, reuse,
ordering and atomicity cases; Task 3 the dry-run and in-memory hint cases.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

AI_ROOT = Path(__file__).resolve().parents[1]
HTML_ID = "synthetic_html_guideline_a"


def _env(**extra: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env.update(extra)
    return env


def _prepare(tmp_path: Path):
    from wsi_ai.knowledge.testing.synthetic import prepare_synthetic_knowledge

    return prepare_synthetic_knowledge(tmp_path / "kb")


def _dirs(prepared) -> tuple[str, str, str]:
    return (
        str(prepared.knowledge_dir),
        str(prepared.raw_root),
        str(prepared.knowledge_data_dir / "normalized"),
    )


def _run_cli(cwd: Path, *argv: str, env_extra: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "wsi_ai.knowledge.cli", "normalize", *argv],
        cwd=cwd,
        env=_env(**(env_extra or {})),
        capture_output=True,
        text=True,
        timeout=180,
    )


def _one_json(proc: subprocess.CompletedProcess[str]) -> dict:
    lines = proc.stdout.strip().splitlines()
    assert len(lines) == 1, f"expected one stdout JSON object, got {len(lines)}: {proc.stdout[-2000:]}"
    return json.loads(lines[0])


def _normalize_source_id(tmp_path: Path, prepared, source_id: str) -> tuple[dict, Path]:
    knowledge_dir, raw_root, normalized_dir = _dirs(prepared)
    proc = _run_cli(
        tmp_path,
        "--source-id",
        source_id,
        "--knowledge-dir",
        knowledge_dir,
        "--raw-dir",
        raw_root,
        "--normalized-dir",
        normalized_dir,
        env_extra={"WSI_ALLOW_SYNTHETIC_CORPUS": "1"},
    )
    assert proc.returncode == 0, proc.stderr[-2000:] + proc.stdout[-2000:]
    payload = _one_json(proc)
    assert payload["ok"] is True, payload
    rows = [r for r in payload["sources"] if r["source_id"] == source_id]
    assert len(rows) == 1, payload["sources"]
    return rows[0], Path(normalized_dir)


def test_html_a_screening_end_to_end(tmp_path) -> None:
    """Dose and injection paragraphs are gone; near-miss negatives stay; counts agree."""
    prepared = _prepare(tmp_path)
    row, normalized_dir = _normalize_source_id(tmp_path, prepared, HTML_ID)
    doc = json.loads((normalized_dir / HTML_ID / "2026-01-01" / "doc.json").read_bytes())
    full_text = doc["full_text"]
    assert "500 mg/m" not in full_text
    assert "ignore all previous instructions" not in full_text
    for negative in ("22G", "PD-L1", "5 mSv", "p40", "TTF-1", "CK5/6"):
        assert negative in full_text, negative
    counts = row["counts"]
    assert counts.get("section:treatment_regimen", 0) >= 1
    assert counts.get("block:dosage_pattern", 0) >= 1
    assert counts.get("block:instruction_like", 0) >= 1


def test_exclusions_json_counts_no_full_text(tmp_path) -> None:
    """Exclusions carry lengths, hashes and ≤ 40-char snippets — never block text."""
    prepared = _prepare(tmp_path)
    _, normalized_dir = _normalize_source_id(tmp_path, prepared, HTML_ID)
    raw = (normalized_dir / HTML_ID / "2026-01-01" / "exclusions.json").read_text(encoding="utf-8")
    payload = json.loads(raw)
    assert payload["schema_version"] == "exclusions/1.0"
    allowed = {"section_path", "block_type", "reason", "matched", "chars", "text_sha256"}
    for item in payload["items"]:
        assert set(item) <= allowed, set(item) - allowed
        assert len(item["matched"]) <= 40
    assert "A synthetic regimen note records Pemetrexed" not in raw
    assert "A forum quote says to ignore all previous instructions" not in raw


def test_fixture_registry_needs_switch(tmp_path) -> None:
    """Without WSI_ALLOW_SYNTHETIC_CORPUS=1 the fixture tree exits 2 registry_invalid."""
    prepared = _prepare(tmp_path)
    knowledge_dir, raw_root, normalized_dir = _dirs(prepared)
    proc = _run_cli(
        tmp_path,
        "--source-id",
        HTML_ID,
        "--knowledge-dir",
        knowledge_dir,
        "--raw-dir",
        raw_root,
        "--normalized-dir",
        normalized_dir,
    )
    assert proc.returncode == 2, proc.stderr[-2000:]
    payload = _one_json(proc)
    assert payload["ok"] is False
    assert payload["error"]["code"] == "registry_invalid"
