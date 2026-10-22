"""Guards G1-G4: forbidden types, 300-char rule (NFC code points), quotes, first-party."""

from __future__ import annotations

import unicodedata
from pathlib import Path

import pytest
from wsi_ai.knowledge import guards
from wsi_ai.knowledge.guards import GuardIssue

MARKER = "<!-- first-party: project-authored (MIT) -->"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _codes(issues: list[GuardIssue]) -> list[str]:
    return [i.code for i in issues]


def test_long_yaml_scalar_flagged(tmp_path):
    secret = "s3cr3t-" + "x" * 300
    _write(tmp_path / "sources.yaml", f'schema_version: "sources/1.0"\ntitle: "{secret}"\n')
    issues = guards.scan_knowledge_tree(tmp_path)
    flagged = [i for i in issues if i.code == "long_text_block"]
    assert flagged, issues
    assert flagged[0].key_path, "key path must be reported"
    for i in flagged:
        assert secret not in repr(i) and secret not in i.key_path


def test_long_text_boundary_code_points(tmp_path):
    ok_300 = "a" * 300
    over_301 = "b" * 301
    _write(tmp_path / "a.yaml", f'k1: "{ok_300}"\n')
    assert not [i for i in guards.scan_knowledge_tree(tmp_path) if i.code == "long_text_block"]
    _write(tmp_path / "a.yaml", f'k1: "{over_301}"\n')
    flagged = [i for i in guards.scan_knowledge_tree(tmp_path) if i.code == "long_text_block"]
    assert len(flagged) == 1 and flagged[0].length == 301
    # Vietnamese: 300 NFC code points written in NFD (more code points) still passes.
    vi_nfc_300 = "hóa " * 75  # 4 NFC code points each -> 300
    assert len(unicodedata.normalize("NFC", vi_nfc_300)) == 300
    vi_nfd = unicodedata.normalize("NFD", vi_nfc_300)
    assert len(vi_nfd) > 300
    _write(tmp_path / "a.yaml", f"k1: {vi_nfd!r}\n".replace("'", '"'))
    assert not [i for i in guards.scan_knowledge_tree(tmp_path) if i.code == "long_text_block"]


def test_md_blockquote_over_300_flagged(tmp_path):
    long_quote = "> " + "q" * 301 + "\n"
    _write(tmp_path / "note.md", long_quote)
    issues = guards.scan_knowledge_tree(tmp_path)
    assert any(i.code == "long_quote" for i in issues)
    _write(tmp_path / "note.md", "> " + "q" * 300 + "\n")
    assert not [i for i in guards.scan_knowledge_tree(tmp_path) if i.code == "long_quote"]


def test_md_curly_quote_span_over_300_flagged(tmp_path):
    inner = "n" * 301
    _write(tmp_path / "note.md", f"Paragraph with \u201c{inner}\u201d inside.\n")
    issues = guards.scan_knowledge_tree(tmp_path)
    assert any(i.code == "long_quote" for i in issues)
    _write(tmp_path / "note.md", "Paragraph with \u201cshort\u201d inside.\n")
    assert not [i for i in guards.scan_knowledge_tree(tmp_path) if i.code == "long_quote"]


def test_md_straight_quote_span_over_300_flagged(tmp_path):
    inner = "s" * 301
    _write(tmp_path / "note.md", f'Paragraph with "{inner}" inside.\n')
    assert any(i.code == "long_quote" for i in guards.scan_knowledge_tree(tmp_path))


def test_md_prose_allowed(tmp_path):
    _write(tmp_path / "note.md", "p" * 2000 + "\n")
    assert not [i for i in guards.scan_knowledge_tree(tmp_path) if i.code == "long_quote"]


@pytest.mark.parametrize(
    "suffix", [".html", ".htm", ".xml", ".pdf", ".doc", ".docx", ".rtf", ".epub"]
)
def test_forbidden_file_types(tmp_path, suffix):
    _write(tmp_path / f"evil{suffix}", "x")
    issues = guards.scan_knowledge_tree(tmp_path)
    assert any(i.code == "forbidden_file_type" and i.relpath == f"evil{suffix}" for i in issues)


def test_firstparty_marker_required(tmp_path):
    _write(tmp_path / "firstparty" / "note.md", "No marker here.\n")
    issues = guards.scan_knowledge_tree(
        tmp_path, firstparty_files=frozenset({"firstparty/note.md"})
    )
    assert any(i.code == "firstparty_marker_missing" for i in issues)
    _write(tmp_path / "firstparty" / "note.md", MARKER + "\nBody.\n")
    assert not [
        i for i in guards.scan_knowledge_tree(tmp_path, firstparty_files=frozenset({"firstparty/note.md"}))
        if i.code == "firstparty_marker_missing"
    ]


def test_firstparty_unreferenced(tmp_path):
    _write(tmp_path / "firstparty" / "orphan.md", MARKER + "\nBody.\n")
    issues = guards.scan_knowledge_tree(tmp_path, firstparty_files=frozenset())
    assert any(
        i.code == "firstparty_unreferenced" and i.relpath == "firstparty/orphan.md"
        for i in issues
    )
    issues2 = guards.scan_knowledge_tree(
        tmp_path, firstparty_files=frozenset({"firstparty/orphan.md"})
    )
    assert not [i for i in issues2 if i.code == "firstparty_unreferenced"]


def test_review_subdirs_still_guarded(tmp_path):
    _write(tmp_path / "reviews" / "approvals" / "x.md", "> " + "z" * 301 + "\n")
    issues = guards.scan_knowledge_tree(tmp_path)
    assert any(i.code == "long_quote" for i in issues)


def test_issues_never_contain_text_and_sorted(tmp_path):
    secret = "tops3cret-" + "y" * 300
    _write(tmp_path / "b.yaml", f'k: "{secret}"\n')
    _write(tmp_path / "a.pdf", "x")
    issues = guards.scan_knowledge_tree(tmp_path)
    assert issues == sorted(issues)
    blob = repr(issues)
    assert secret not in blob
