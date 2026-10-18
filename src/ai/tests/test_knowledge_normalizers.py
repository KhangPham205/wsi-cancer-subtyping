"""Normaliser tracer: Markdown raw to hash-verified NormalizedDoc (KB-03, 11-12 Task 1).

First-party Markdown is parsed to ``RawBlock`` rows, every row is decided by the
D-23 path rules, the kept rows are assembled into a ``NormalizedDoc`` with exact
offsets, and the document round-trips through the atomic store with its
``full_text_sha256`` re-verified on load.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from wsi_ai.knowledge.errors import NormalizationError
from wsi_ai.knowledge.ids import compute_doc_id
from wsi_ai.knowledge.normalizers import markdown as markdown_mod
from wsi_ai.knowledge.normalizers.model import (
    NORMALIZER_VERSION,
    NormalizedDoc,
    assemble_doc,
    load_normalized_doc,
    write_normalized_doc,
)
from wsi_ai.knowledge.normalizers.sections import RuleUsage, decide, finish
from wsi_ai.knowledge.registry import Licence, SectionRule, SourceEntry
from wsi_ai.text.normalize import TEXTNORM_VERSION

SOURCE_SHA = "ab" * 32
LABELS = ("LUAD", "LUSC")


def _entry(
    includes: Sequence[Sequence[str]], default_labels: Sequence[str] = LABELS
) -> SourceEntry:
    return SourceEntry(
        source_id="firstparty_tracer",
        status="proposed",
        format="markdown",
        acquisition="repo",
        licence=Licence(id="MIT"),
        default_applicable_labels=tuple(default_labels),
        sections=tuple(
            SectionRule(path=tuple(path), topic="overview") for path in includes
        ),
    )


def _normalize(
    raw: bytes,
    entry: SourceEntry,
    *,
    source_sha: str = SOURCE_SHA,
    rules_fingerprint: str = "00" * 32,
) -> NormalizedDoc:
    parsed = markdown_mod.parse_markdown(raw)
    usage = RuleUsage()
    kept: list = []
    for block in parsed.blocks:
        decision = decide(entry, list(block.section_path))
        usage.record(decision)
        if decision.kind == "exclude":
            continue
        assert decision.topic is not None
        kept.append((block, decision.topic, list(decision.applicable_labels or ())))
    finish(entry, usage)
    return assemble_doc(
        source_id=entry.source_id,
        source_version="v1",
        source_sha256=source_sha,
        format="markdown",
        profile=None,
        rules_fingerprint=rules_fingerprint,
        language="en",
        title="Tracer",
        kept=kept,
        stats={},
    )


def _tracer_raw() -> bytes:
    return (
        b"<!-- first-party: project-authored (MIT) -->\n"
        b"# Overview\n"
        b"\n"
        b"The model finds associations, not locations.\n"
        b"\n"
        b"- first point\n"
        b"- second point\n"
    )


# ------------------------------------------------------------------ tracer tests


def test_markdown_firstparty_marker_dropped() -> None:
    doc = _normalize(_tracer_raw(), _entry([["Overview"]]))
    assert "first-party" not in doc.full_text
    assert all("first-party" not in block.text for block in doc.blocks)


def test_offsets_exact() -> None:
    doc = _normalize(_tracer_raw(), _entry([["Overview"]]))
    assert [block.ordinal for block in doc.blocks] == list(range(len(doc.blocks)))
    for block in doc.blocks:
        assert doc.full_text[block.char_start : block.char_end] == block.text
    assert doc.full_text == "\n\n".join(block.text for block in doc.blocks)


def test_write_and_load_verifies_sha(tmp_path: Path) -> None:
    doc = _normalize(_tracer_raw(), _entry([["Overview"]]))
    normalized_root = tmp_path / "normalized"
    exclusions = {
        "schema_version": "exclusions/1.0",
        "source_id": doc.source_id,
        "source_version": doc.source_version,
        "counts": {},
        "items": [],
    }
    write_normalized_doc(normalized_root, doc, exclusions)
    assert (normalized_root / doc.source_id / doc.source_version / "doc.json").is_file()
    assert (normalized_root / doc.source_id / doc.source_version / "exclusions.json").is_file()
    reloaded = load_normalized_doc(tmp_path, doc.source_id, doc.source_version)
    assert reloaded == doc
    doc_path = normalized_root / doc.source_id / doc.source_version / "doc.json"
    payload = json.loads(doc_path.read_text(encoding="utf-8"))
    payload["full_text"] = "X" + payload["full_text"][1:]
    doc_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(NormalizationError) as exc_info:
        load_normalized_doc(tmp_path, doc.source_id, doc.source_version)
    assert exc_info.value.reason == "parse_error"
    assert exc_info.value.detail == "full_text_sha256_mismatch"


def test_doc_id_and_versions() -> None:
    doc = _normalize(_tracer_raw(), _entry([["Overview"]]))
    assert doc.doc_id == compute_doc_id("firstparty_tracer", SOURCE_SHA)
    assert doc.normalizer_version == "norm-1.0.0"
    assert NORMALIZER_VERSION == "norm-1.0.0"
    assert doc.textnorm_version == TEXTNORM_VERSION
