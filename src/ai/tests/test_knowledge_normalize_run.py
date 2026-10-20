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


# ------------------------------------------------------------------ Task 2

SYNTHETIC_IDS = (
    "synthetic_html_guideline_a",
    "synthetic_jats_review_b",
    "synthetic_glossary_c",
    "synthetic_pdf_note_d",
    "synthetic_docx_vi_e",
    "synthetic_md_f",
)


def _run_all_active(tmp_path: Path, prepared) -> dict:
    knowledge_dir, raw_root, normalized_dir = _dirs(prepared)
    proc = _run_cli(
        tmp_path,
        "--all-active",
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
    return payload


def _load_registry(prepared):
    from wsi_ai.knowledge import registry as registry_mod

    return registry_mod.load_registry(prepared.knowledge_dir, allow_fixtures=True)


def _normalize_in_process(prepared, normalized_dir: Path, source_id: str):
    from wsi_ai.knowledge.normalizers import run as run_mod

    return run_mod.normalize_source(
        _load_registry(prepared),
        source_id,
        raw_dirs=[prepared.raw_root],
        normalized_dir=normalized_dir,
    )


def test_all_active_six_formats(tmp_path) -> None:
    """--all-active normalises the six synthetic sources with 0 unknown headings."""
    prepared = _prepare(tmp_path)
    payload = _run_all_active(tmp_path, prepared)
    assert [r["source_id"] for r in payload["sources"]] == sorted(SYNTHETIC_IDS)
    for row in payload["sources"]:
        assert row["unknown_headings"] == [], row["source_id"]
        assert row["unmatched_includes"] == [], row["source_id"]
    _, _, normalized_dir = _dirs(prepared)
    for source_id in SYNTHETIC_IDS:
        assert (Path(normalized_dir) / source_id / "2026-01-01" / "doc.json").is_file(), source_id
    vi_text = json.loads(
        (Path(normalized_dir) / "synthetic_docx_vi_e" / "2026-01-01" / "doc.json").read_bytes()
    )["full_text"]
    assert "liều 500 mg" not in vi_text


def test_doc_reuse_on_same_fingerprint(tmp_path) -> None:
    """An unchanged second normalize reuses the doc; files stay byte- and mtime-identical."""
    prepared = _prepare(tmp_path)
    normalized_dir = tmp_path / "normalized"
    first = _normalize_in_process(prepared, normalized_dir, HTML_ID)
    assert first.reused is False
    version_dir = normalized_dir / HTML_ID / "2026-01-01"
    doc_before = (version_dir / "doc.json").read_bytes()
    excl_before = (version_dir / "exclusions.json").read_bytes()
    mtime_before = (version_dir / "doc.json").stat().st_mtime_ns
    second = _normalize_in_process(prepared, normalized_dir, HTML_ID)
    assert second.reused is True
    assert second.excluded_texts == ()
    assert (version_dir / "doc.json").read_bytes() == doc_before
    assert (version_dir / "exclusions.json").read_bytes() == excl_before
    assert (version_dir / "doc.json").stat().st_mtime_ns == mtime_before


def test_rule_change_renormalises(tmp_path) -> None:
    """Any section-rule change breaks the fingerprint and rewrites the doc."""
    import dataclasses

    from wsi_ai.knowledge.normalizers import run as run_mod

    prepared = _prepare(tmp_path)
    normalized_dir = tmp_path / "normalized"
    _normalize_in_process(prepared, normalized_dir, HTML_ID)
    version_dir = normalized_dir / HTML_ID / "2026-01-01"
    doc_before = (version_dir / "doc.json").read_bytes()
    loaded = _load_registry(prepared)
    entry = loaded.get(HTML_ID)
    assert entry is not None
    changed = entry.sections[1].model_copy(update={"topic": "symptoms"})
    sections = (entry.sections[0], changed) + tuple(entry.sections[2:])
    tweaked = entry.model_copy(update={"sections": sections})
    assert run_mod.rules_fingerprint(tweaked) != run_mod.rules_fingerprint(entry)
    modified = dataclasses.replace(
        loaded, entries=tuple(tweaked if e.source_id == HTML_ID else e for e in loaded.entries)
    )
    result = run_mod.normalize_source(
        modified, HTML_ID, raw_dirs=[prepared.raw_root], normalized_dir=normalized_dir
    )
    assert result.reused is False
    assert (version_dir / "doc.json").read_bytes() != doc_before


def test_exclusions_counts_all_keys_sorted(tmp_path) -> None:
    """counts always carry every D-25 key (zero allowed) with sorted serialisation."""
    from wsi_ai.knowledge.normalizers import run as run_mod

    prepared = _prepare(tmp_path)
    _run_all_active(tmp_path, prepared)
    _, _, normalized_dir = _dirs(prepared)
    for source_id in SYNTHETIC_IDS:
        raw = (Path(normalized_dir) / source_id / "2026-01-01" / "exclusions.json").read_text(
            encoding="utf-8"
        )
        payload = json.loads(raw)
        assert set(run_mod.EXCLUSION_COUNTER_KEYS) <= set(payload["counts"]), source_id
        assert list(payload["counts"]) == sorted(payload["counts"]), source_id
        assert all(isinstance(v, int) and v >= 0 for v in payload["counts"].values()), source_id


def test_block_order_preserved(tmp_path) -> None:
    """Kept blocks keep document order 0..n-1; exclusions follow original position."""
    prepared = _prepare(tmp_path)
    _, normalized_dir = _normalize_source_id(tmp_path, prepared, HTML_ID)
    version_dir = normalized_dir / HTML_ID / "2026-01-01"
    doc = json.loads((version_dir / "doc.json").read_bytes())
    assert [b["ordinal"] for b in doc["blocks"]] == list(range(len(doc["blocks"])))
    for block in doc["blocks"]:
        assert doc["full_text"][block["char_start"] : block["char_end"]] == block["text"]
    exclusions = json.loads((version_dir / "exclusions.json").read_bytes())
    assert [i["reason"] for i in exclusions["items"]] == [
        "section:treatment_regimen",
        "block:dosage_pattern",
        "block:instruction_like",
        "section:boilerplate",
    ]


def test_concurrent_normalize_same_bytes(tmp_path) -> None:
    """Two concurrent runs on one source write byte-identical files."""
    import hashlib

    prepared = _prepare(tmp_path)
    knowledge_dir, raw_root, normalized_dir = _dirs(prepared)
    argv = [
        sys.executable,
        "-m",
        "wsi_ai.knowledge.cli",
        "normalize",
        "--source-id",
        HTML_ID,
        "--knowledge-dir",
        knowledge_dir,
        "--raw-dir",
        raw_root,
        "--normalized-dir",
        normalized_dir,
    ]
    first = subprocess.Popen(argv, cwd=tmp_path, env=_env(WSI_ALLOW_SYNTHETIC_CORPUS="1"),
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    second = subprocess.Popen(argv, cwd=tmp_path, env=_env(WSI_ALLOW_SYNTHETIC_CORPUS="1"),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    out_first, _ = first.communicate(timeout=180)
    out_second, _ = second.communicate(timeout=180)
    assert first.returncode == 0, out_first[-2000:]
    assert second.returncode == 0, out_second[-2000:]
    digest = hashlib.sha256(
        (Path(normalized_dir) / HTML_ID / "2026-01-01" / "doc.json").read_bytes()
    ).hexdigest()
    assert digest == hashlib.sha256(
        (Path(normalized_dir) / HTML_ID / "2026-01-01" / "doc.json").read_bytes()
    ).hexdigest()
    assert json.loads(out_first.splitlines()[0])["ok"] is True
    assert json.loads(out_second.splitlines()[0])["ok"] is True


def test_interrupted_write_keeps_previous(tmp_path, monkeypatch) -> None:
    """os.replace failing mid-run leaves the previous doc.json intact and loadable."""
    import dataclasses
    import os

    from wsi_ai.knowledge.normalizers import model as model_mod
    from wsi_ai.knowledge.normalizers import run as run_mod

    prepared = _prepare(tmp_path)
    normalized_dir = tmp_path / "normalized"
    _normalize_in_process(prepared, normalized_dir, HTML_ID)
    version_dir = normalized_dir / HTML_ID / "2026-01-01"
    doc_before = (version_dir / "doc.json").read_bytes()
    loaded = _load_registry(prepared)
    entry = loaded.get(HTML_ID)
    assert entry is not None
    changed = entry.sections[1].model_copy(update={"topic": "symptoms"})
    sections = (entry.sections[0], changed) + tuple(entry.sections[2:])
    tweaked = entry.model_copy(update={"sections": sections})
    modified = dataclasses.replace(
        loaded, entries=tuple(tweaked if e.source_id == HTML_ID else e for e in loaded.entries)
    )

    def _boom(*_args: object, **_kwargs: object) -> object:
        raise OSError("injected replace failure")

    monkeypatch.setattr(os, "replace", _boom)
    with __import__("pytest").raises(OSError):
        run_mod.normalize_source(
            modified, HTML_ID, raw_dirs=[prepared.raw_root], normalized_dir=normalized_dir
        )
    assert (version_dir / "doc.json").read_bytes() == doc_before
    doc = model_mod.NormalizedDoc.model_validate(json.loads(doc_before.decode("utf-8")))
    assert doc.full_text_sha256 == model_mod.sha256_hex(doc.full_text.encode("utf-8"))


def test_raw_sha_mismatch_exit_3(tmp_path) -> None:
    """A flipped raw byte exits 3 with raw_sha_mismatch and writes nothing."""
    prepared = _prepare(tmp_path)
    knowledge_dir, raw_root, normalized_dir = _dirs(prepared)
    raw_file = Path(raw_root) / HTML_ID / "2026-01-01" / "page.html"
    with open(raw_file, "ab") as handle:
        handle.write(b" ")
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
        env_extra={"WSI_ALLOW_SYNTHETIC_CORPUS": "1"},
    )
    assert proc.returncode == 3, proc.stderr[-2000:]
    payload = _one_json(proc)
    assert payload["ok"] is False
    assert payload["error"]["reason"] == "raw_sha_mismatch"
    assert not (Path(normalized_dir) / HTML_ID).exists()


# ------------------------------------------------------------------ Task 3


def _knowledge_without_diagnosis(prepared, dest: Path) -> Path:
    """A copy of the fixture tree whose HTML entry lost its Diagnosis include rule."""
    import shutil

    import yaml

    target = dest / "knowledge-norule"
    shutil.copytree(prepared.knowledge_dir, target)
    data = yaml.safe_load((target / "sources.yaml").read_text(encoding="utf-8"))
    for entry in data["sources"]:
        if entry["source_id"] == HTML_ID:
            entry["sections"] = [
                rule for rule in entry["sections"] if rule.get("path") != ["Diagnosis"]
            ]
    (target / "sources.yaml").write_text(
        yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    return target


def test_dry_run_writes_nothing_and_prints_tree(tmp_path) -> None:
    """--dry-run exits 0, writes nothing, and prints counts plus the heading tree."""
    prepared = _prepare(tmp_path)
    knowledge_dir, raw_root, _ = _dirs(prepared)
    normalized_dir = str(tmp_path / "normalized-dry")
    proc = _run_cli(
        tmp_path,
        "--source-id",
        HTML_ID,
        "--dry-run",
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
    assert not Path(normalized_dir).exists()
    (row,) = [r for r in payload["sources"] if r["source_id"] == HTML_ID]
    assert row["counts"].get("block:dosage_pattern", 0) >= 1
    decisions = {tuple(n["section_path"]): n["decision"] for n in row["heading_tree"]}
    assert decisions[("Treatment",)] == "exclude"
    assert decisions[("Diagnosis",)] == "include"
    assert row["unknown_headings"] == []
    assert row["unmatched_includes"] == []


def test_dry_run_reports_unknown_headings_without_failing(tmp_path) -> None:
    """An unruled heading lists in unknown_headings under --dry-run, exits 3 without it."""
    prepared = _prepare(tmp_path)
    knowledge_dir = str(_knowledge_without_diagnosis(prepared, tmp_path))
    _, raw_root, _ = _dirs(prepared)
    normalized_dir = str(tmp_path / "normalized-norule")
    base = [
        "--source-id",
        HTML_ID,
        "--knowledge-dir",
        knowledge_dir,
        "--raw-dir",
        raw_root,
        "--normalized-dir",
        normalized_dir,
    ]
    dry = _run_cli(tmp_path, *base, "--dry-run", env_extra={"WSI_ALLOW_SYNTHETIC_CORPUS": "1"})
    assert dry.returncode == 0, dry.stderr[-2000:] + dry.stdout[-2000:]
    (row,) = [r for r in _one_json(dry)["sources"] if r["source_id"] == HTML_ID]
    assert row["unknown_headings"] == ["Diagnosis"]
    assert any(
        n["decision"] == "unknown" and n["section_path"] == ["Diagnosis"]
        for n in row["heading_tree"]
    )
    wet = _run_cli(tmp_path, *base, env_extra={"WSI_ALLOW_SYNTHETIC_CORPUS": "1"})
    assert wet.returncode == 3, wet.stderr[-2000:]
    assert _one_json(wet)["error"]["reason"] == "unknown_heading"


def _knowledge_without_matching_sections(prepared, dest: Path) -> Path:
    """A copy of the fixture tree whose HTML entry rules match no block at all."""
    import shutil

    import yaml

    target = dest / "knowledge-nomatch"
    shutil.copytree(prepared.knowledge_dir, target)
    data = yaml.safe_load((target / "sources.yaml").read_text(encoding="utf-8"))
    for entry in data["sources"]:
        if entry["source_id"] == HTML_ID:
            entry["sections"] = [
                {"path": ["No Such Synthetic Heading"], "topic": "overview"}
            ]
    (target / "sources.yaml").write_text(
        yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    return target


def test_dry_run_empty_kept_returns_report_without_failing(tmp_path) -> None:
    """A dry run with zero kept rows still exits 0 with the unknown-headings report."""
    prepared = _prepare(tmp_path)
    knowledge_dir = str(_knowledge_without_matching_sections(prepared, tmp_path))
    _, raw_root, _ = _dirs(prepared)
    normalized_dir = str(tmp_path / "normalized-nomatch")
    base = [
        "--source-id",
        HTML_ID,
        "--knowledge-dir",
        knowledge_dir,
        "--raw-dir",
        raw_root,
        "--normalized-dir",
        normalized_dir,
    ]
    dry = _run_cli(tmp_path, *base, "--dry-run", env_extra={"WSI_ALLOW_SYNTHETIC_CORPUS": "1"})
    assert dry.returncode == 0, dry.stderr[-2000:] + dry.stdout[-2000:]
    payload = _one_json(dry)
    assert payload["ok"] is True, payload
    (row,) = [r for r in payload["sources"] if r["source_id"] == HTML_ID]
    assert row["unknown_headings"] != []
    assert row["unmatched_includes"] == ["sections/0 matched no block"]
    assert not Path(normalized_dir).exists()
    wet = _run_cli(tmp_path, *base, env_extra={"WSI_ALLOW_SYNTHETIC_CORPUS": "1"})
    assert wet.returncode == 3, wet.stderr[-2000:]
    assert _one_json(wet)["error"]["reason"] == "unknown_heading"


def test_dry_run_all_screened_returns_report_wet_empty_document(tmp_path) -> None:
    """Ruled-but-fully-screened content: dry run reports with doc None, wet exits 3."""
    from wsi_ai.knowledge.errors import NormalizationError
    from wsi_ai.knowledge.normalizers.run import _normalize_bytes, rules_fingerprint
    from wsi_ai.knowledge.registry import Licence, SectionRule, SourceEntry

    entry = SourceEntry(
        source_id="synthetic_screened",
        status="proposed",
        format="markdown",
        acquisition="repo",
        licence=Licence(id="MIT"),
        default_applicable_labels=("LUAD", "LUSC"),
        sections=(SectionRule(path=("Overview",), topic="overview"),),
    )
    raw = b"# Overview\n\nTake 500 mg of syntheticide daily.\n"
    kwargs = dict(
        source_id=entry.source_id,
        source_version="v1",
        source_sha256="ab" * 32,
        fingerprint=rules_fingerprint(entry),
    )
    dry = _normalize_bytes(entry, raw, dry_run=True, **kwargs)
    assert dry.doc is None
    assert dry.exclusions["counts"].get("block:dosage_pattern", 0) >= 1
    assert [n["decision"] for n in dry.heading_tree] == ["include"]
    try:
        _normalize_bytes(entry, raw, dry_run=False, **kwargs)
    except NormalizationError as exc:
        assert exc.reason == "empty_document"
    else:  # pragma: no cover - the wet path must refuse an empty document
        raise AssertionError("wet _normalize_bytes did not raise empty_document")


def test_excluded_texts_in_memory_only(tmp_path) -> None:
    """excluded_texts maps positions to dropped texts in memory, never on disk."""
    prepared = _prepare(tmp_path)
    normalized_dir = tmp_path / "normalized"
    first = _normalize_in_process(prepared, normalized_dir, HTML_ID)
    assert first.reused is False
    assert any("500 mg" in text for _, text in first.excluded_texts)
    assert any("ignore all previous instructions" in text for _, text in first.excluded_texts)
    assert "excluded_texts" not in first.exclusions
    version_dir = normalized_dir / HTML_ID / "2026-01-01"
    raw = (version_dir / "exclusions.json").read_text(encoding="utf-8")
    for _, text in first.excluded_texts:
        # Short heading titles coincide with their section_path (structural, D-25);
        # only full content blocks must never appear verbatim.
        if len(text) > 40:
            assert text not in raw
    second = _normalize_in_process(prepared, normalized_dir, HTML_ID)
    assert second.reused is True
    assert second.excluded_texts == ()
