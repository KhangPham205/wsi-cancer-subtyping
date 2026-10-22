"""Normaliser tracer: Markdown raw to hash-verified NormalizedDoc (KB-03, 11-12 Task 1).

First-party Markdown is parsed to ``RawBlock`` rows, every row is decided by the
D-23 path rules, the kept rows are assembled into a ``NormalizedDoc`` with exact
offsets, and the document round-trips through the atomic store with its
``full_text_sha256`` re-verified on load.
"""

from __future__ import annotations

import io
import json
import unicodedata
from collections.abc import Sequence
from pathlib import Path

import pytest

from wsi_ai.knowledge.errors import NormalizationError
from wsi_ai.knowledge.ids import compute_doc_id
from wsi_ai.knowledge.normalizers import html as html_mod
from wsi_ai.knowledge.normalizers import markdown as markdown_mod
from wsi_ai.knowledge.normalizers import model as model_mod
from wsi_ai.knowledge.normalizers.model import (
    NORMALIZER_VERSION,
    NormalizedDoc,
    assemble_doc,
    load_normalized_doc,
    write_normalized_doc,
)
from wsi_ai.knowledge.normalizers.sections import RuleUsage, decide, finish
from wsi_ai.knowledge.registry import (
    ApiOptions,
    ApiTerm,
    ExcludedSectionRule,
    HeadingRule,
    HtmlOptions,
    Licence,
    SectionRule,
    SourceEntry,
)
from wsi_ai.knowledge.testing.synthetic import (
    SYNTHETIC_CORPUS_DIR,
    SYNTHETIC_TEXT_PREFIX,
    load_raw_spec,
    make_docx,
)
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
    assert doc.normalizer_version == "norm-1.1.0"
    assert NORMALIZER_VERSION == "norm-1.1.0"
    assert doc.textnorm_version == TEXTNORM_VERSION


# ------------------------------------------------------------------ Task 3: glossary, preamble, empty documents


def _glossary_module():
    try:
        from wsi_ai.knowledge.normalizers import glossary_json as module
    except ImportError:
        return None
    return module


def _glossary_entry() -> SourceEntry:
    return SourceEntry(
        source_id="nci_dictionary_terms",
        status="proposed",
        format="json_api",
        acquisition="api",
        licence=Licence(id="LicenseRef-NCI-free-of-copyright"),
        default_applicable_labels=LABELS,
        api=ApiOptions(
            base_url="https://webapis.cancer.gov/glossary/v1",
            dictionary="Cancer.gov",
            audience="Patient",
            language="en",
            terms=(
                ApiTerm(term="Adenocarcinoma", topic="histopathology"),
                ApiTerm(term="Biopsy", topic="staging_workup"),
                ApiTerm(term="Carcinoma", topic="terminology"),
            ),
        ),
    )


def _glossary_bundle(*names: str) -> bytes:
    return json.dumps(
        {
            "schema": "nci-glossary-bundle/1.0",
            "dictionary": "Cancer.gov",
            "audience": "Patient",
            "language": "en",
            "terms": [
                {
                    "term_id": f"C{index}",
                    "term_name": name,
                    "definition_text": f"Definition of {name}.",
                    "api_url": f"https://webapis.cancer.gov/glossary/v1/Terms/C{index}",
                }
                for index, name in enumerate(names)
            ],
        }
    ).encode("utf-8")


def test_preamble_section_constant() -> None:
    assert getattr(model_mod, "PREAMBLE_SECTION", None) == "_preamble"


def test_glossary_one_block_per_term() -> None:
    module = _glossary_module()
    assert module is not None, "glossary_json normaliser missing"
    entry = _glossary_entry()
    parsed = module.parse_glossary_bundle(
        _glossary_bundle("Adenocarcinoma", "Biopsy", "Carcinoma"), entry
    )
    assert len(parsed.blocks) == 3
    assert parsed.stats == {}
    first = parsed.blocks[0]
    assert first.block_type == "term"
    assert first.section_path == ("NCI Dictionary of Cancer Terms", "Adenocarcinoma")
    assert first.text == "Adenocarcinoma: Definition of Adenocarcinoma."
    overrides = module.term_overrides(entry)
    assert overrides["Adenocarcinoma"] == ("histopathology", ("LUAD", "LUSC"))
    with pytest.raises(NormalizationError) as exc_info:
        module.parse_glossary_bundle(_glossary_bundle("UnknownTerm"), entry)
    assert exc_info.value.reason == "unknown_heading"


def test_glossary_bundle_schema_checked() -> None:
    module = _glossary_module()
    assert module is not None, "glossary_json normaliser missing"
    raw = json.dumps({"schema": "other-bundle/9.9", "terms": []}).encode("utf-8")
    with pytest.raises(NormalizationError) as exc_info:
        module.parse_glossary_bundle(raw, _glossary_entry())
    assert exc_info.value.reason == "unsupported_format"


def test_empty_document_rejected() -> None:
    with pytest.raises(NormalizationError) as exc_info:
        _normalize(b"# Only A Heading\n", _entry([["Only A Heading"]]))
    assert exc_info.value.reason == "empty_document"
    module = _glossary_module()
    assert module is not None, "glossary_json normaliser missing"
    entry = _glossary_entry()
    parsed = module.parse_glossary_bundle(_glossary_bundle(), entry)
    assert parsed.blocks == []
    with pytest.raises(NormalizationError) as exc_info:
        assemble_doc(
            source_id=entry.source_id,
            source_version="v1",
            source_sha256=SOURCE_SHA,
            format="json_api",
            profile=None,
            rules_fingerprint="00" * 32,
            language="en",
            title="Empty",
            kept=[],
            stats={},
        )
    assert exc_info.value.reason == "empty_document"


def test_preamble_path_must_be_ruled() -> None:
    raw = b"Leading words before any heading.\n\n# Overview\n\nBody text here.\n"
    parsed = markdown_mod.parse_markdown(raw)
    assert parsed.blocks[0].section_path == ("_preamble",)
    with pytest.raises(NormalizationError) as exc_info:
        _normalize(raw, _entry([["Overview"]]))
    assert exc_info.value.reason == "unknown_heading"
    ruled = _normalize(raw, _entry([["Overview"], ["_preamble"]]))
    assert ruled.blocks[0].section_path == ["_preamble"]


# ------------------------------------------------------------------ Task 1: HTML tracer (generic profile)

HTML_SOURCE_SHA = "cd" * 32


def _page_bytes() -> bytes:
    return (
        SYNTHETIC_CORPUS_DIR / "raw_specs" / "synthetic_html_guideline_a" / "page.html"
    ).read_bytes()


def _html_entry(
    *,
    profile: str = "generic",
    main_selector: str | None = None,
    drop_selectors: Sequence[str] = (),
) -> SourceEntry:
    return SourceEntry(
        source_id="synthetic_html_guideline_a",
        status="proposed",
        format="html",
        acquisition="repo",
        licence=Licence(id="MIT"),
        default_applicable_labels=LABELS,
        sections=tuple(
            SectionRule(path=(name,), topic="overview")
            for name in ("_preamble", "Overview", "Symptoms", "Diagnosis")
        ),
        excluded_sections=(
            ExcludedSectionRule(path=("Treatment",), reason="dosage"),
            ExcludedSectionRule(path=("References",), reason="references"),
        ),
        html=HtmlOptions(
            profile=profile,  # type: ignore[arg-type]
            main_selector=main_selector,
            drop_selectors=tuple(drop_selectors),
        ),
    )


def _normalize_html(
    raw: bytes,
    entry: SourceEntry,
    *,
    source_sha: str = HTML_SOURCE_SHA,
) -> NormalizedDoc:
    parsed = html_mod.parse_html(raw, entry)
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
        format="html",
        profile="generic",
        rules_fingerprint="00" * 32,
        language="en",
        title="Synthetic Lung Nodule Guideline",
        kept=kept,
        stats=dict(parsed.stats),
    )


def test_html_generic_paths_and_list_items() -> None:
    parsed = html_mod.parse_html(_page_bytes(), _html_entry())
    by_text = {block.text: block for block in parsed.blocks}
    assert by_text["Overview"].section_path == ("Overview",)
    assert by_text["Common signs"].section_path == ("Symptoms", "Common signs")
    assert by_text["Cough details"].section_path == (
        "Symptoms",
        "Common signs",
        "Cough details",
    )
    assert all("Synthetic Lung Nodule Guideline" not in block.text for block in parsed.blocks)
    assert all(
        "Synthetic Lung Nodule Guideline" not in part
        for block in parsed.blocks
        for part in block.section_path
    )
    items = {
        block.text for block in parsed.blocks if block.block_type == "list_item"
    }
    assert {"First synthetic sign.", "Second synthetic sign."} <= items


def test_html_citation_markers_removed() -> None:
    parsed = html_mod.parse_html(_page_bytes(), _html_entry())
    text = "\n\n".join(block.text for block in parsed.blocks)
    assert "[1]" not in text
    assert "[2, 3]" not in text
    assert "[4–6]" not in text
    assert "[Level of evidence A1]" not in text
    assert "example guideline text" in text
    assert "https://example.com" not in text


def test_html_end_to_end_offsets() -> None:
    doc = _normalize_html(_page_bytes(), _html_entry())
    assert doc.full_text.startswith(SYNTHETIC_TEXT_PREFIX)
    assert [block.ordinal for block in doc.blocks] == list(range(len(doc.blocks)))
    for block in doc.blocks:
        assert doc.full_text[block.char_start : block.char_end] == block.text
    assert doc.full_text == "\n\n".join(block.text for block in doc.blocks)


# ------------------------------------------------------------------ Task 2: HTML profiles, drops, tables (RED)


def test_html_profile_drops_figures_refs_nav() -> None:
    parsed = html_mod.parse_html(_page_bytes(), _html_entry())
    for key in ("figure", "image", "caption", "navigation", "reference_list"):
        assert parsed.dropped.get(key, 0) >= 1, (key, parsed.dropped)
    text = "\n\n".join(block.text for block in parsed.blocks)
    assert "Figure 1" not in text
    assert "Enlarge" not in text
    assert "Synthetic Author A" not in text
    assert "On this page" not in text


def test_html_table_rows_header_value() -> None:
    parsed = html_mod.parse_html(_page_bytes(), _html_entry())
    tables = [block for block in parsed.blocks if block.block_type == "table"]
    assert len(tables) == 2
    assert tables[0].text.count("Feature:") == 12
    assert tables[1].text.count("Feature:") == 3
    assert tables[0].text.startswith("Feature: Band 01; Finding: finding 01")
    assert "Feature: Band 13; Finding: finding 13" in tables[1].text
    assert "Table 1" not in "\n\n".join(block.text for block in parsed.blocks)


def test_html_anchor_only_heading_promotes_following_paragraph() -> None:
    """An empty id-carrying h2 takes its title from the next <p> (NCI template)."""
    raw = (
        b"<html><body><main>"
        b'<section><h2 id="synthetic-first-topic"></h2><p>Synthetic First Topic</p>'
        b"<p>Body about the synthetic first topic.</p></section>"
        b"<section><h2></h2><p>Paragraph after an id-less empty heading.</p></section>"
        b"</main></body></html>"
    )
    parsed = html_mod.parse_html(raw, _html_entry())
    headings = [block.text for block in parsed.blocks if block.block_type == "heading"]
    assert headings == ["Synthetic First Topic"]
    by_text = {block.text: block for block in parsed.blocks}
    assert by_text["Body about the synthetic first topic."].section_path == (
        "Synthetic First Topic",
    )
    # The promoted title paragraph is consumed, never emitted as a paragraph.
    assert by_text["Synthetic First Topic"].block_type == "heading"
    # Without an anchor id there is no promotion: the paragraph stays content.
    stray = by_text["Paragraph after an id-less empty heading."]
    assert stray.block_type == "paragraph"


def test_html_comments_never_become_blocks() -> None:
    """Template comments (NCI's BEGIN marker) are skipped, never preamble text."""
    raw = (
        b"<html><body><main>"
        b"<!-- *** BEGIN Page Content *** -->"
        b"<h2>Signs</h2><p>Body text.</p>"
        b"</main></body></html>"
    )
    parsed = html_mod.parse_html(raw, _html_entry())
    text = "\n\n".join(block.text for block in parsed.blocks)
    assert "BEGIN" not in text
    assert "Body text." in text


def test_html_main_selector_override_and_drop_selectors() -> None:
    raw = (
        b"<html><body>"
        b'<div class="content"><h2>Kept</h2><p>Kept body.</p>'
        b'<div class="ad">Ad body.</div></div>'
        b"<p>Outside body.</p>"
        b"</body></html>"
    )
    entry = SourceEntry(
        source_id="synthetic_html_override",
        status="proposed",
        format="html",
        acquisition="repo",
        licence=Licence(id="MIT"),
        default_applicable_labels=LABELS,
        sections=(SectionRule(path=("Kept",), topic="overview"),),
        html=HtmlOptions(
            profile="generic",
            main_selector="div.content",
            drop_selectors=(".ad",),
        ),
    )
    parsed = html_mod.parse_html(raw, entry)
    text = "\n\n".join(block.text for block in parsed.blocks)
    assert "Kept body." in text
    assert "Ad body." not in text
    assert "Outside body." not in text


@pytest.mark.parametrize(
    ("profile", "body"),
    [
        ("cancer_gov", "<main><h2>Signs</h2><p>Cancer body.</p></main>"),
        ("cdc_gov", "<main><h2>Signs</h2><p>CDC body.</p></main>"),
        ("nhs_uk", "<main><h2>Signs</h2><p>NHS body.</p></main>"),
        (
            "ncbi_bookshelf",
            '<div class="document"><h2>Chapter</h2><p>Bookshelf body.</p></div>',
        ),
        ("generic", "<article><h2>Note</h2><p>Generic body.</p></article>"),
    ],
)
def test_html_profiles_parametrised(profile: str, body: str) -> None:
    raw = f"<html><body>{body}</body></html>".encode("utf-8")
    entry = _html_entry(profile=profile)
    parsed = html_mod.parse_html(raw, entry)
    headings = [block for block in parsed.blocks if block.block_type == "heading"]
    assert len(headings) == 1
    assert headings[0].section_path == (headings[0].text,)
    assert any(block.block_type == "paragraph" for block in parsed.blocks)


# ------------------------------------------------------------------ Task 3: JATS normaliser (RED)

JATS_SOURCE_SHA = "ef" * 32
CC_BY_40 = "https://creativecommons.org/licenses/by/4.0/"
CC_BY_NC_40 = "https://creativecommons.org/licenses/by-nc/4.0/"


def _jats_module():  # type: ignore[no-untyped-def]
    try:
        from wsi_ai.knowledge.normalizers import jats as module
    except ImportError:
        return None
    return module


def _article_bytes() -> bytes:
    return (
        SYNTHETIC_CORPUS_DIR / "raw_specs" / "synthetic_jats_review_b" / "article.xml"
    ).read_bytes()


def _jats_entry(*, licence_url: str | None = CC_BY_40) -> SourceEntry:
    return SourceEntry(
        source_id="synthetic_jats_review_b",
        status="proposed",
        format="jats_xml",
        acquisition="efetch",
        licence=Licence(id="CC-BY-4.0", url=licence_url),  # type: ignore[arg-type]
        default_applicable_labels=LABELS,
        sections=tuple(
            SectionRule(path=tuple(path), topic="overview")
            for path in (
                ("_preamble",),
                ("1. Background",),
                ("1. Background", "1.1 Size bands"),
                ("2. Adenocarcinoma vs. squamous",),
            )
        ),
    )


def _normalize_jats(
    raw: bytes,
    entry: SourceEntry,
    *,
    source_sha: str = JATS_SOURCE_SHA,
) -> NormalizedDoc:
    module = _jats_module()
    assert module is not None, "jats normaliser missing"
    parsed = module.parse_jats(raw, entry)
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
        format="jats_xml",
        profile=None,
        rules_fingerprint="00" * 32,
        language="en",
        title="Synthetic review",
        kept=kept,
        stats=dict(parsed.stats),
    )


def test_jats_label_title_heading() -> None:
    module = _jats_module()
    assert module is not None, "jats normaliser missing"
    parsed = module.parse_jats(_article_bytes(), _jats_entry())
    by_text = {block.text: block for block in parsed.blocks}
    assert by_text["2. Adenocarcinoma vs. squamous"].section_path == (
        "2. Adenocarcinoma vs. squamous",
    )
    assert by_text["1.1 Size bands"].section_path == (
        "1. Background",
        "1.1 Size bands",
    )


def test_jats_drops_fig_xref_back() -> None:
    module = _jats_module()
    assert module is not None, "jats normaliser missing"
    parsed = module.parse_jats(_article_bytes(), _jats_entry())
    text = "\n\n".join(block.text for block in parsed.blocks)
    assert "A synthetic figure." not in text
    assert "Synthetic Author A" not in text
    assert "[1]" not in text and "[2]" not in text
    assert "Feature: Band A; Finding: finding A" in text
    assert "A synthetic table." not in text
    assert parsed.dropped.get("fig", 0) >= 1
    assert parsed.dropped.get("back", 0) >= 1


def test_jats_license_mismatch_fails() -> None:
    module = _jats_module()
    assert module is not None, "jats normaliser missing"
    with pytest.raises(NormalizationError) as exc_info:
        module.parse_jats(_article_bytes(), _jats_entry(licence_url=CC_BY_NC_40))
    assert exc_info.value.reason == "licence_mismatch"
    ali_only = (
        b'<article xmlns:ali="http://www.niso.org/schemas/ali/1.0/">'
        b"<front><article-meta><permissions>"
        b"<ali:license_ref>https://creativecommons.org/licenses/by/4.0/</ali:license_ref>"
        b"</permissions></article-meta></front>"
        b"<body><sec><title>Only</title><p>Body words.</p></sec></body>"
        b"</article>"
    )
    parsed = module.parse_jats(ali_only, _jats_entry())
    assert any(block.text == "Body words." for block in parsed.blocks)
    extra_cc = _article_bytes().replace(
        b"<ali:license_ref>https://creativecommons.org/licenses/by/4.0/</ali:license_ref>",
        b"<ali:license_ref>https://creativecommons.org/licenses/by/4.0/</ali:license_ref>"
        b"<ali:license_ref>https://creativecommons.org/licenses/by-nc/4.0/</ali:license_ref>",
    )
    with pytest.raises(NormalizationError) as exc_info:
        module.parse_jats(extra_cc, _jats_entry())
    assert exc_info.value.reason == "licence_mismatch"


def test_jats_synthetic_spec_end_to_end() -> None:
    doc = _normalize_jats(_article_bytes(), _jats_entry())
    assert doc.full_text.startswith(SYNTHETIC_TEXT_PREFIX)
    assert [block.ordinal for block in doc.blocks] == list(range(len(doc.blocks)))
    for block in doc.blocks:
        assert doc.full_text[block.char_start : block.char_end] == block.text


# ------------------------------------------------------------------ Task 1: DOCX tracer (11-14)


def _docx_module():  # type: ignore[no-untyped-def]
    try:
        from wsi_ai.knowledge.normalizers import docx as module
    except ImportError:
        return None
    return module


DOCX_H1 = SYNTHETIC_TEXT_PREFIX + ": Tổng quan"


def _docx_entry(
    *,
    heading_rules: Sequence[HeadingRule] = (HeadingRule(level=2, exact=("Kết luận",)),),
) -> SourceEntry:
    return SourceEntry(
        source_id="synthetic_docx_vi_e",
        status="proposed",
        format="docx",
        acquisition="manual",
        licence=Licence(id="MIT"),
        default_applicable_labels=LABELS,
        sections=tuple(
            SectionRule(path=tuple(path), topic="overview")
            for path in (
                (DOCX_H1,),
                (DOCX_H1, "Chẩn đoán"),
                (DOCX_H1, "Kết luận"),
            )
        ),
        heading_rules=tuple(heading_rules),
    )


def _docx_raw() -> bytes:
    module = _docx_module()
    assert module is not None, "docx normaliser missing"
    return make_docx(load_raw_spec("synthetic_docx_vi_e"))


def _normalize_docx(raw: bytes, entry: SourceEntry) -> NormalizedDoc:
    module = _docx_module()
    assert module is not None, "docx normaliser missing"
    parsed = module.parse_docx(raw, entry)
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
        source_sha256="e5" * 32,
        format="docx",
        profile=None,
        rules_fingerprint="00" * 32,
        language="vi",
        title="Tài liệu tổng hợp",
        kept=kept,
        stats=dict(parsed.stats),
    )


def test_docx_heading_styles_vi_nfc() -> None:
    module = _docx_module()
    assert module is not None, "docx normaliser missing"
    parsed = module.parse_docx(_docx_raw(), _docx_entry())
    by_text = {block.text: block for block in parsed.blocks}
    assert by_text[DOCX_H1].block_type == "heading"
    assert by_text[DOCX_H1].section_path == (DOCX_H1,)
    assert by_text["Chẩn đoán"].block_type == "heading"
    assert by_text["Chẩn đoán"].section_path == (DOCX_H1, "Chẩn đoán")
    text = "\n\n".join(block.text for block in parsed.blocks)
    assert "hoá" in text and "hoá" not in text
    assert "miễn dịch" in text
    assert "\u200b" not in text
    assert all(
        block.text == unicodedata.normalize("NFC", block.text) for block in parsed.blocks
    )


def test_docx_generator_deterministic() -> None:
    import zipfile

    spec = load_raw_spec("synthetic_docx_vi_e")
    assert spec["source_id"] == "synthetic_docx_vi_e"
    assert spec["language"] == "vi"
    first = make_docx(spec)
    assert make_docx(spec) == first
    assert make_docx(load_raw_spec("synthetic_docx_vi_e")) == first
    with zipfile.ZipFile(io.BytesIO(first)) as archive:
        assert archive.namelist() == sorted(archive.namelist())
        for info in archive.infolist():
            assert info.date_time == (1980, 1, 1, 0, 0, 0)


def test_docx_heading_rules_fallback() -> None:
    module = _docx_module()
    assert module is not None, "docx normaliser missing"
    parsed = module.parse_docx(_docx_raw(), _docx_entry())
    fallback = next(
        block for block in parsed.blocks if block.text == "Kết luận"
    )
    assert fallback.block_type == "heading"
    assert fallback.section_path == (DOCX_H1, "Kết luận")
    items = [block.text for block in parsed.blocks if block.block_type == "list_item"]
    assert items == ["Bước chuẩn bị mẫu.", "Ghi nhận kết quả."]
    tables = [block for block in parsed.blocks if block.block_type == "table"]
    assert len(tables) == 1
    assert tables[0].text.startswith("Tiêu chí: Kích thước; Mô tả: nhỏ")


def test_docx_member_too_large_refused() -> None:
    import struct

    module = _docx_module()
    assert module is not None, "docx normaliser missing"
    name = b"word/document.xml"
    data = b"<w:document/>"
    local = (
        struct.pack(
            "<IHHHHHIIIHH", 0x04034B50, 20, 0, 0, 0, 0, 0, len(data), len(data),
            len(name), 0,
        )
        + name
        + data
    )
    central = struct.pack(
        "<IHHHHHHIIIHHHHHII", 0x02014B50, 0, 20, 0, 0, 0, 0, 0, len(data),
        60 * 1024 * 1024, len(name), 0, 0, 0, 0, 0, 0,
    ) + name
    tail = struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, 1, 1, len(central), len(local), 0)
    with pytest.raises(NormalizationError) as exc_info:
        module.parse_docx(local + central + tail, _docx_entry())
    assert exc_info.value.reason == "parse_error"


def test_legacy_doc_unsupported() -> None:
    module = _docx_module()
    assert module is not None, "docx normaliser missing"
    raw = b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1" + b"\x00" * 64
    with pytest.raises(NormalizationError) as exc_info:
        module.parse_docx(raw, _docx_entry())
    assert exc_info.value.reason == "unsupported_format"
    assert exc_info.value.detail == "legacy_doc_convert_to_docx"


def test_docx_synthetic_spec_end_to_end() -> None:
    doc = _normalize_docx(_docx_raw(), _docx_entry())
    assert doc.full_text.startswith(SYNTHETIC_TEXT_PREFIX)
    assert "liều 500 mg" in doc.full_text
    assert [block.ordinal for block in doc.blocks] == list(range(len(doc.blocks)))
    for block in doc.blocks:
        assert doc.full_text[block.char_start : block.char_end] == block.text


# ------------------------------------------------------------------ Task 2: PDF normaliser (11-14, RED)


def _pdf_module():  # type: ignore[no-untyped-def]
    try:
        from wsi_ai.knowledge.normalizers import pdf as module
    except ImportError:
        return None
    return module


def _pdf_entry() -> SourceEntry:
    return SourceEntry(
        source_id="synthetic_pdf_note_d",
        status="proposed",
        format="pdf",
        acquisition="manual",
        licence=Licence(id="MIT"),
        default_applicable_labels=LABELS,
        sections=tuple(
            SectionRule(path=tuple(path), topic="overview")
            for path in (
                ("_preamble",),
                ("Background",),
                ("Findings",),
                ("Assessment",),
            )
        ),
        heading_rules=(
            HeadingRule(level=1, exact=("Background", "Findings", "Assessment")),
        ),
    )


def _pdf_raw() -> bytes:
    from wsi_ai.knowledge.testing.synthetic import make_minimal_pdf

    return make_minimal_pdf(load_raw_spec("synthetic_pdf_note_d"))


def _normalize_pdf(raw: bytes, entry: SourceEntry) -> NormalizedDoc:
    module = _pdf_module()
    assert module is not None, "pdf normaliser missing"
    parsed = module.parse_pdf(raw, entry)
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
        source_sha256="9a" * 32,
        format="pdf",
        profile=None,
        rules_fingerprint="00" * 32,
        language="en",
        title="Synthetic note",
        kept=kept,
        stats=dict(parsed.stats),
    )


def test_pdf_headers_footers_removed_and_heading_rules() -> None:
    doc = _normalize_pdf(_pdf_raw(), _pdf_entry())
    assert doc.full_text.startswith(SYNTHETIC_TEXT_PREFIX)
    assert "Synthetic Note" not in doc.full_text
    assert "Page 1" not in doc.full_text
    assert "Page 2" not in doc.full_text
    assert "Page 3" not in doc.full_text
    headings = [block.text for block in doc.blocks if block.block_type == "heading"]
    assert headings == ["Background", "Findings", "Assessment"]
    assert [block.ordinal for block in doc.blocks] == list(range(len(doc.blocks)))
    for block in doc.blocks:
        assert doc.full_text[block.char_start : block.char_end] == block.text


def test_pdf_dehyphenation_lowercase_only() -> None:
    doc = _normalize_pdf(_pdf_raw(), _pdf_entry())
    assert "treatment" in doc.full_text
    assert "treat-" not in doc.full_text
    assert "PD-L1" in doc.full_text
    assert "Ki-67" in doc.full_text


def test_pdf_generator_deterministic() -> None:
    from wsi_ai.knowledge.testing.synthetic import make_minimal_pdf

    first = make_minimal_pdf(load_raw_spec("synthetic_pdf_note_d"))
    assert make_minimal_pdf(load_raw_spec("synthetic_pdf_note_d")) == first
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(first))
    assert len(reader.pages) == 3
    assert all((page.extract_text() or "").strip() for page in reader.pages)


def test_pdf_parser_version_recorded() -> None:
    import pypdf

    module = _pdf_module()
    assert module is not None, "pdf normaliser missing"
    parsed = module.parse_pdf(_pdf_raw(), _pdf_entry())
    assert parsed.stats.get("pypdf") == pypdf.__version__
