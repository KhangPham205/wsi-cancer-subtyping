"""Quote resolution to ``NormalizedDoc`` offsets (D-32 step 2, KG-02)."""

from __future__ import annotations

import pytest
from wsi_ai.knowledge import errors as errors_mod
from wsi_ai.knowledge.errors import KgValidationError
from wsi_ai.knowledge.normalizers.model import RawBlock, assemble_doc
from wsi_ai.knowledge.quotes import (
    QuoteAmbiguousError,
    QuoteSpan,
    QuoteUnresolvedError,
    resolve_quote,
)
from wsi_ai.text.normalize import clean_text

QUOTE = (
    "Adenocarcinoma of the lung shows glandular patterns "
    "and mucin production in tissue samples."
)


def _doc(texts, *, source_id="test_nci_page"):
    kept = [
        (RawBlock(section_path=("Overview",), block_type="paragraph", text=text), "overview", ["LUAD"])
        for text in texts
    ]
    return assemble_doc(
        source_id=source_id,
        source_version="2025-05-15",
        source_sha256="0" * 64,
        format="html",
        profile="cancer_gov",
        rules_fingerprint="test",
        language="en",
        title="Test page",
        kept=kept,
    )


def test_exactly_once():
    doc = _doc(["Leading paragraph here.", QUOTE, "Trailing paragraph here."])
    span = resolve_quote(doc, QUOTE)
    assert isinstance(span, QuoteSpan)
    assert doc.full_text[span.start : span.end] == clean_text(QUOTE)


def test_ambiguous_twice():
    doc = _doc([QUOTE, "A middle paragraph.", QUOTE])
    with pytest.raises(QuoteAmbiguousError) as exc_info:
        resolve_quote(doc, QUOTE)
    assert isinstance(exc_info.value, KgValidationError)
    assert exc_info.value.hint is None
    assert [i.code for i in exc_info.value.issues] == ["ambiguous_evidence"]
    assert errors_mod.exit_code_for(exc_info.value) == 3


def test_unresolved():
    doc = _doc(["Nothing relevant in this paragraph at all."])
    with pytest.raises(QuoteUnresolvedError) as exc_info:
        resolve_quote(doc, "A completely absent statement about prognosis outcomes.")
    assert isinstance(exc_info.value, KgValidationError)
    assert exc_info.value.hint is None
    assert [i.code for i in exc_info.value.issues] == ["unresolved_evidence"]
    assert errors_mod.exit_code_for(exc_info.value) == 3


def test_unresolved_hint_in_excluded_block():
    doc = _doc(["Nothing relevant in this paragraph at all."])
    quote = "A completely absent statement about prognosis outcomes."
    with pytest.raises(QuoteUnresolvedError) as exc_info:
        resolve_quote(
            doc,
            quote,
            excluded_texts=[
                "Dropped dosage paragraph. A completely absent statement "
                "about prognosis outcomes. End of dropped block."
            ],
        )
    assert exc_info.value.hint == "in_excluded_block"
    assert [i.code for i in exc_info.value.issues] == ["unresolved_evidence"]


QUOTE_VI = "Ung thư biểu mô tuyến phổi thường có cấu trúc tuyến rõ rệt."


def test_whitespace_and_nfd_insensitive():
    import unicodedata

    nfd_quote = unicodedata.normalize("NFD", QUOTE_VI)
    assert nfd_quote != QUOTE_VI
    ws_quote = "  Ung   thư\nbiểu mô\t tuyến phổi  thường có cấu trúc tuyến rõ rệt. "
    doc = _doc(["Mở đầu.", QUOTE_VI, "Kết thúc."])
    for variant in (nfd_quote, ws_quote):
        span = resolve_quote(doc, variant)
        assert doc.full_text[span.start : span.end] == clean_text(QUOTE_VI)
