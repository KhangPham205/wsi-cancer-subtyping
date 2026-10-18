"""Packaged synthetic corpus `synthetic_kb`: registry, reviews and builder (KB-03, D-42).

The corpus under ``wsi_ai.knowledge.testing.corpus`` is project-authored test
data: six active fixture sources covering html, jats_xml, json_api, pdf, docx
and markdown.  Every text starts with ``SYNTHETIC_TEXT_PREFIX``; nothing here
is medical guidance and nothing is ever reported as corpus statistics (R-23).
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from wsi_ai.knowledge import registry
from wsi_ai.knowledge.testing.synthetic import SYNTHETIC_CORPUS_DIR, SYNTHETIC_TEXT_PREFIX
from wsi_ai.runtime import paths as paths_mod

SYNTHETIC_IDS = (
    "synthetic_html_guideline_a",
    "synthetic_jats_review_b",
    "synthetic_glossary_c",
    "synthetic_pdf_note_d",
    "synthetic_docx_vi_e",
    "synthetic_md_f",
)


def _copy_knowledge(tmp_path: Path) -> Path:
    """A writable copy of the packaged fixture registry."""
    dest = tmp_path / "knowledge-copy"
    shutil.copytree(SYNTHETIC_CORPUS_DIR / "knowledge", dest)
    return dest


def _issue_codes(issues: list) -> list[str]:
    return sorted(f"{i.code}:{i.source_id}" for i in issues)


def test_corpus_validates_with_fixtures(tmp_path: Path) -> None:
    """The copied corpus needs only pins, then validates cleanly once prepared."""
    from wsi_ai.knowledge.testing.synthetic import prepare_synthetic_knowledge

    knowledge_dir = _copy_knowledge(tmp_path)
    before = registry.validate_registry(knowledge_dir, allow_fixtures=True)
    assert _issue_codes(before) == sorted(f"pin_missing:{sid}" for sid in SYNTHETIC_IDS)

    out_root = tmp_path / "prepared"
    prepared = prepare_synthetic_knowledge(out_root)
    assert prepared.knowledge_dir.is_dir()
    assert registry.validate_registry(prepared.knowledge_dir, allow_fixtures=True) == []


def test_corpus_refused_in_production(tmp_path: Path) -> None:
    """Without `--allow-fixtures` every synthetic source is refused (R-32)."""
    knowledge_dir = _copy_knowledge(tmp_path)
    issues = registry.validate_registry(knowledge_dir)
    refused = {i.source_id for i in issues if i.code == "fixture_in_production"}
    assert refused == set(SYNTHETIC_IDS)


def _first_paragraph_text(raw: str, tag: str = "p") -> str:
    match = re.search(rf"<{tag}>(.*?)</{tag}>", raw, re.DOTALL)
    assert match is not None, f"no <{tag}> element in raw spec"
    text = re.sub(r"<[^>]+>", "", match.group(1))
    return " ".join(text.split())


def test_every_synthetic_text_has_prefix() -> None:
    """Every text-bearing raw spec and glossary definition starts with the prefix."""
    specs = SYNTHETIC_CORPUS_DIR / "raw_specs"
    page = (specs / "synthetic_html_guideline_a" / "page.html").read_text(encoding="utf-8")
    assert _first_paragraph_text(page).startswith(SYNTHETIC_TEXT_PREFIX)
    article = (specs / "synthetic_jats_review_b" / "article.xml").read_text(encoding="utf-8")
    assert _first_paragraph_text(article).startswith(SYNTHETIC_TEXT_PREFIX)

    from wsi_ai.knowledge.testing.synthetic import load_raw_spec

    pdf_spec = load_raw_spec("synthetic_pdf_note_d")
    assert str(pdf_spec["title"]).startswith(SYNTHETIC_TEXT_PREFIX)
    assert str(pdf_spec["pages"][0]["lines"][0]).startswith(SYNTHETIC_TEXT_PREFIX)
    docx_spec = load_raw_spec("synthetic_docx_vi_e")
    assert str(docx_spec["title"]).startswith(SYNTHETIC_TEXT_PREFIX)
    first_para = docx_spec["paragraphs"][0]
    first_text = first_para.get("text", first_para.get("runs", [""])[0])
    assert str(first_text).startswith(SYNTHETIC_TEXT_PREFIX)

    note = (specs / "synthetic_md_f" / "note.md").read_text(encoding="utf-8")
    first_text_line = next(
        line.strip()
        for line in note.splitlines()
        if line.strip() and not line.strip().startswith("#")
    )
    assert first_text_line.startswith(SYNTHETIC_TEXT_PREFIX)

    bundle = json.loads((specs / "synthetic_glossary_c" / "terms.json").read_text(encoding="utf-8"))
    assert bundle["schema"] == "nci-glossary-bundle/1.0"
    assert len(bundle["terms"]) == 5
    for term in bundle["terms"]:
        assert str(term["definition_text"]).startswith(SYNTHETIC_TEXT_PREFIX), term["term_name"]


_QUOTED_SPAN = re.compile(r"“([^”]+)”|\"([^\"]+)\"")


def _quoted_sentences(review: Path) -> list[str]:
    """Sentences quoted as licence evidence in one real review record (G3 spans)."""
    text = review.read_text(encoding="utf-8")
    if text.startswith("---"):
        _, _, text = text.split("---", 2)
    spans: list[str] = []
    for line in text.splitlines():
        if line.startswith(">"):
            spans.append(line.lstrip(">").strip())
        for match in _QUOTED_SPAN.finditer(line):
            spans.append(next(g for g in match.groups() if g))
    sentences: list[str] = []
    for span in spans:
        sentences.extend(
            sentence.strip()
            for sentence in re.split(r"[.!?]+\s+", span)
            if len(sentence.strip()) >= 30
        )
    return sentences


def test_no_real_excerpt() -> None:
    """No synthetic raw contains a sentence quoted in a real review (D-42, R-23)."""
    specs = SYNTHETIC_CORPUS_DIR / "raw_specs"
    synthetic_blob = "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted(specs.rglob("*"))
        if path.is_file()
    )
    real_reviews = sorted((paths_mod.knowledge_dir() / "reviews").glob("*.md"))
    assert real_reviews, "real review records missing; cannot prove no-excerpt"
    checked = 0
    for review in real_reviews:
        for sentence in _quoted_sentences(review):
            assert sentence not in synthetic_blob, f"{review.name}: {sentence[:60]}…"
            checked += 1
    assert checked > 0, "no quoted sentences found in real reviews"
