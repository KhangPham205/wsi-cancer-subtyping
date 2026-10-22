"""Chunking tests: packing, sentence splits, hard splits, tail merge (KB-04, 11-18 Task 2).

Greedy packing toward the 320 target inside one section run, the
abbreviation-guarded sentence splitter, hard splits at ``;`` / ``,`` / word
boundaries, the below-min tail merge, standalone tables/terms and exact token
estimates at every boundary.
"""

from __future__ import annotations

import math
import random
from fractions import Fraction

from wsi_ai.knowledge import chunking as chunking_mod
from wsi_ai.knowledge.chunking import ChunkerConfig, estimate_tokens
from wsi_ai.knowledge.normalizers.model import RawBlock, assemble_doc

SOURCE_SHA = "ab" * 32
DEFAULT_LABELS = ["LUAD"]


def _words_for_est(target: int, language: str = "vi") -> int:
    """Word count whose estimate is exactly *target* (searches; raises if none)."""
    factor = Fraction(str(ChunkerConfig().token_factors[language]))
    for count in range(1, 10000):
        if math.ceil(count * factor) == target:
            return count
    raise AssertionError(f"no word count estimates {target} in {language}")


def _sentence(words: int) -> str:
    assert words >= 1
    return " ".join(["alpha"] * (words - 1) + ["end."])


def _doc(rows, *, language: str = "vi", source_id: str = "chunk_src"):
    """Assemble a doc from ``(section_path, block_type, text)`` rows."""
    kept = [
        (
            RawBlock(tuple(path), block_type, text),
            "overview",
            list(DEFAULT_LABELS),
        )
        for path, block_type, text in rows
    ]
    return assemble_doc(
        source_id=source_id,
        source_version="v1",
        source_sha256=SOURCE_SHA,
        format="markdown",
        profile=None,
        rules_fingerprint="00" * 32,
        language=language,
        title="Chunking",
        kept=kept,
        stats={},
    )


def _runs(doc):
    """``(start, end)`` full-text spans of the non-heading section runs."""
    runs = []
    index = 0
    while index < len(doc.blocks):
        if doc.blocks[index].block_type == "heading":
            index += 1
            continue
        path = doc.blocks[index].section_path
        end = index + 1
        while (
            end < len(doc.blocks)
            and doc.blocks[end].block_type != "heading"
            and doc.blocks[end].section_path == path
        ):
            end += 1
        runs.append(
            (doc.blocks[index].char_start, doc.blocks[end - 1].char_end)
        )
        index = end
    return runs


def _run_end(doc, span) -> int:
    """End offset of the section run containing *span*."""
    for start, end in _runs(doc):
        if start <= span.char_start and span.char_end <= end:
            return end
    raise AssertionError("chunk outside every section run")


# ------------------------------------------------------------------- packing


def test_never_crosses_section() -> None:
    doc = _doc(
        [
            (("Guide", "A"), "heading", "Alpha"),
            (("Guide", "A"), "paragraph", _sentence(200)),
            (("Guide", "A"), "paragraph", _sentence(200)),
            (("Guide", "B"), "heading", "Beta"),
            (("Guide", "B"), "paragraph", _sentence(200)),
            (("Guide", "B"), "paragraph", _sentence(200)),
        ]
    )
    runs = _runs(doc)
    assert len(runs) == 2
    for span in chunking_mod.chunk_document(doc):
        text = doc.full_text[span.char_start : span.char_end]
        assert text
        if span.merged_sections:
            continue  # rule-7 merges span runs by design (Task 3)
        assert any(
            start <= span.char_start and span.char_end <= end for start, end in runs
        ), "chunk crosses a section run"


def test_max_never_exceeded() -> None:
    rng = random.Random(20261018)
    vocab = ["alpha", "beta", "gamma", "delta", "tumour", "cells", "stain"]
    rows = []
    for section in ("Alpha", "Beta", "Gamma"):
        rows.append((("Guide", section), "heading", section))
        for _ in range(rng.randint(1, 8)):
            kind = rng.random()
            if kind < 0.1:
                rows.append(
                    (
                        ("Guide", section),
                        "term",
                        " ".join(rng.choice(vocab) for _ in range(rng.randint(2, 6))),
                    )
                )
            elif kind < 0.2:
                rows.append(
                    (
                        ("Guide", section),
                        "table",
                        " ".join(rng.choice(vocab) for _ in range(rng.randint(10, 60))),
                    )
                )
            else:
                sentences = " ".join(
                    " ".join(rng.choice(vocab) for _ in range(rng.randint(5, 120)))
                    + " end."
                    for _ in range(rng.randint(2, 8))
                )
                rows.append((("Guide", section), "paragraph", sentences))
    doc = _doc(rows)
    config = ChunkerConfig()
    spans = chunking_mod.chunk_document(doc, config=config)
    assert spans
    previous = None
    previous_run_end = 0
    for span in spans:
        text = doc.full_text[span.char_start : span.char_end]
        assert text
        assert 0 <= span.char_start < span.char_end
        assert estimate_tokens(text, doc.language, config) <= config.max
        if span.merged_sections:
            previous = None
            continue
        run_end = _run_end(doc, span)
        if previous is not None:
            if run_end == previous_run_end:
                assert previous.char_start <= span.char_start
                if span.char_start < previous.char_end:
                    overlap = doc.full_text[span.char_start : previous.char_end]
                    assert estimate_tokens(overlap, doc.language, config) <= 80
            else:
                assert span.char_start >= previous_run_end
        previous = span
        previous_run_end = run_end


def test_tables_and_terms_standalone() -> None:
    table_text = " ".join(f"cell-{index}" for index in range(36))
    rows = [
        (("Guide", "A"), "heading", "Alpha"),
        (("Guide", "A"), "paragraph", _sentence(40)),
        (("Guide", "A"), "table", table_text),
        (("Guide", "A"), "term", "TTF-1 positive"),
        (("Guide", "A"), "paragraph", _sentence(40)),
    ]
    doc = _doc(rows)
    config = ChunkerConfig()
    total = estimate_tokens(doc.full_text, doc.language, config)
    assert total <= config.max  # one run would fit: standalone-ness is the point
    spans = chunking_mod.chunk_document(doc, config=config)
    assert len(spans) == 4
    assert spans[1].block_types == ["table"]
    assert spans[2].block_types == ["term"]
    assert spans[2].undersized is False  # terms are exempt from min
    assert doc.full_text[spans[1].char_start : spans[1].char_end] == table_text
    assert doc.full_text[spans[2].char_start : spans[2].char_end] == "TTF-1 positive"


def test_sentence_split_abbreviation_guard() -> None:
    middles = [
        "Cells stain e.g. TTF-1 positive",
        "Cells stain i.e. TTF-1 positive",
        "Cells stain et al. TTF-1 positive",
        "Cells stain Fig. TTF-1 positive",
        "Cells stain vs. TTF-1 positive",
        "Cells stain No. TTF-1 positive",
        "Cells stain approx. TTF-1 positive",
        "Cells stain Dr. TTF-1 positive",
        "Cells stain St. TTF-1 positive",
    ]
    padding = "here today now daily always never often quite very well end."
    sentences = []
    for middle in middles:
        words = (middle + " " + padding).split()
        # "et al." spends two words; drop one pad word so every sentence is 16 words.
        if len(words) > 16:
            words = words[:15] + words[16:]  # drop one pad word ("well")
        sentences.append(" ".join(words))
    sentences.append(
        "Tumour measures 3.5 cm across here today now daily always never often "
        "quite very well end."
    )
    for sentence in sentences:
        assert len(sentence.split()) == 16
    doc = _doc(
        [(("Guide", "A"), "heading", "Alpha"), (("Guide", "A"), "paragraph", " ".join(sentences))],
        language="en",
    )
    config = ChunkerConfig(target=20, max=30, min=8)
    for sentence in sentences:
        assert estimate_tokens(sentence, "en", config) == 22
    assert estimate_tokens(doc.blocks[1].text, "en", config) > config.max
    spans = chunking_mod.chunk_document(doc, config=config)
    assert [doc.full_text[span.char_start : span.char_end] for span in spans] == sentences


def test_hard_split_flag() -> None:
    doc = _doc(
        [(("Guide", "A"), "heading", "Alpha"), (("Guide", "A"), "paragraph", _sentence(100))],
        language="en",
    )
    config = ChunkerConfig(target=20, max=30, min=8)
    assert estimate_tokens(doc.blocks[1].text, "en", config) == 135
    spans = chunking_mod.chunk_document(doc, config=config)
    assert len(spans) == 5  # 22 + 22 + 22 + 22 + 12 words
    assert all(span.hard_split for span in spans)
    for span in spans:
        text = doc.full_text[span.char_start : span.char_end]
        assert estimate_tokens(text, "en", config) <= config.max
    assert " ".join(
        doc.full_text[span.char_start : span.char_end] for span in spans
    ).split() == doc.blocks[1].text.split()


def test_tail_merge_below_min() -> None:
    first, second, tail = (
        _sentence(_words_for_est(370)),
        _sentence(_words_for_est(370)),
        _sentence(_words_for_est(50)),
    )
    doc = _doc(
        [(("Guide", "A"), "heading", "Alpha"), (("Guide", "A"), "paragraph", " ".join([first, second, tail]))]
    )
    spans = chunking_mod.chunk_document(doc)
    assert len(spans) == 2
    assert doc.full_text[spans[0].char_start : spans[0].char_end] == first
    assert doc.full_text[spans[1].char_start : spans[1].char_end] == second + " " + tail
    assert spans[0].undersized is False
    assert spans[1].undersized is False

    # Merging past max stays flagged undersized instead.
    big, small = _sentence(_words_for_est(400)), _sentence(_words_for_est(50))
    stayed = _doc(
        [(("Guide", "A"), "heading", "Alpha"), (("Guide", "A"), "paragraph", " ".join([big, small]))]
    )
    stayed_spans = chunking_mod.chunk_document(stayed)
    assert len(stayed_spans) == 2
    assert stayed_spans[1].undersized is True


def test_boundary_max_exact() -> None:
    exact = _doc(
        [(("Guide", "A"), "heading", "Alpha"), (("Guide", "A"), "paragraph", _sentence(_words_for_est(420)))]
    )
    assert estimate_tokens(exact.blocks[1].text, "vi") == 420
    assert len(chunking_mod.chunk_document(exact)) == 1

    over = _doc(
        [(("Guide", "A"), "heading", "Alpha"), (("Guide", "A"), "paragraph", _sentence(_words_for_est(421)))]
    )
    assert estimate_tokens(over.blocks[1].text, "vi") == 421
    over_spans = chunking_mod.chunk_document(over)
    assert len(over_spans) > 1
    for span in over_spans:
        text = over.full_text[span.char_start : span.char_end]
        assert estimate_tokens(text, "vi") <= ChunkerConfig().max


def test_boundary_min_exact() -> None:
    head = [(("Guide", "A"), "heading", "Alpha")]

    # A final chunk of exactly 120 tokens is not undersized.
    lead, exact_tail = _sentence(_words_for_est(309)), _sentence(_words_for_est(120))
    exact_doc = _doc(head + [(("Guide", "A"), "paragraph", " ".join([lead, exact_tail]))])
    exact_spans = chunking_mod.chunk_document(exact_doc)
    assert len(exact_spans) == 2
    assert exact_spans[1].undersized is False
    assert (
        exact_doc.full_text[exact_spans[1].char_start : exact_spans[1].char_end]
        == exact_tail
    )

    # 119 merges into the previous chunk when the result is within max.
    first, second = _sentence(_words_for_est(309)), _sentence(_words_for_est(250))
    short_tail = _sentence(_words_for_est(119))
    merged_doc = _doc(
        head + [(("Guide", "A"), "paragraph", " ".join([first, second, short_tail]))]
    )
    merged_spans = chunking_mod.chunk_document(merged_doc)
    assert len(merged_spans) == 2
    assert (
        merged_doc.full_text[merged_spans[1].char_start : merged_spans[1].char_end]
        == second + " " + short_tail
    )
    assert merged_spans[1].undersized is False

    # Merging past max stays flagged undersized instead.
    big = _sentence(_words_for_est(400))
    stayed_doc = _doc(head + [(("Guide", "A"), "paragraph", " ".join([big, short_tail]))])
    stayed_spans = chunking_mod.chunk_document(stayed_doc)
    assert len(stayed_spans) == 2
    assert stayed_spans[1].undersized is True


def test_token_estimate_exact() -> None:
    assert estimate_tokens(" ".join(["word"] * 20), "en") == 27
    assert estimate_tokens(" ".join(["word"] * 10), "vi") == 16


# ------------------------------------------------- Task 3: overlap and merge


def _one_sentence_blocks(section: str, counts: list[int]) -> list:
    rows = [(("Guide", section), "heading", section)]
    for index, words in enumerate(counts):
        rows.append(
            (
                ("Guide", section),
                "paragraph",
                f"S{index:02d} " + "alpha " * (words - 2) + "end.",
            )
        )
    return rows


def test_overlap_bounds_same_section_only() -> None:
    rows = _one_sentence_blocks("A", [26] * 16)
    rows += [(("Guide", "B"), "heading", "Beta")]
    rows.append(
        (("Guide", "B"), "paragraph", _sentence(_words_for_est(200)))
    )
    doc = _doc(rows)
    config = ChunkerConfig()
    spans = chunking_mod.chunk_document(doc, config=config)
    assert len(spans) == 3
    first, second, third = spans
    # The second chunk overlaps exactly the last sentence of the first.
    assert second.char_start == doc.blocks[7].char_start
    assert doc.full_text[second.char_start : second.char_end].startswith("S06")
    overlap_est = estimate_tokens(
        doc.full_text[second.char_start : first.char_end], "vi", config
    )
    assert overlap_est <= config.overlap_max_tokens
    assert overlap_est <= config.overlap_max_frac * estimate_tokens(
        doc.full_text[first.char_start : first.char_end], "vi", config
    )
    assert (
        estimate_tokens(
            doc.full_text[second.char_start : second.char_end], "vi", config
        )
        <= config.max
    )
    # No overlap reaches across the run boundary.
    assert third.char_start == doc.blocks[18].char_start
    assert first.char_start == doc.blocks[1].char_start


def _sibling_doc(x_words: int, y_words: int):
    return _doc(
        [
            (("G", "X"), "heading", "X"),
            (("G", "X"), "paragraph", _sentence(x_words)),
            (("G", "Y"), "heading", "Y"),
            (("G", "Y"), "paragraph", _sentence(y_words)),
        ]
    )


def test_short_sibling_merge_parent_path() -> None:
    rows = [
        (("G", "X"), "heading", "X"),
        (("G", "X"), "paragraph", _sentence(_words_for_est(50))),
        (("G", "Y"), "heading", "Y"),
        (("G", "Y"), "paragraph", _sentence(_words_for_est(200))),
        (("G", "Y"), "paragraph", _sentence(_words_for_est(200))),
        (("G", "Y"), "paragraph", _sentence(_words_for_est(200))),
    ]
    doc = _doc(rows)
    spans = chunking_mod.chunk_document(doc)
    assert len(spans) == 3
    merged = spans[0]
    assert merged.section_path == ["G"]
    assert merged.merged_sections == ["X", "Y"]
    assert "\n\nY\n\n" in doc.full_text[merged.char_start : merged.char_end]
    assert [span.merged_sections for span in spans[1:]] == [[], []]


def test_root_level_short_stays_undersized() -> None:
    doc = _doc(
        [
            (("Solo",), "heading", "Solo"),
            (("Solo",), "paragraph", _sentence(_words_for_est(50))),
        ]
    )
    (span,) = chunking_mod.chunk_document(doc)
    assert span.merged_sections == []
    assert span.undersized is True


def test_sibling_merge_exact_max() -> None:
    x_words = _words_for_est(50)
    # 31 + 1 + 230 words estimate exactly 420 in vi.
    exact = _sibling_doc(x_words, 230)
    exact_spans = chunking_mod.chunk_document(exact)
    assert len(exact_spans) == 1
    assert (
        estimate_tokens(
            exact.full_text[
                exact_spans[0].char_start : exact_spans[0].char_end
            ],
            "vi",
        )
        == 420
    )
    assert exact_spans[0].section_path == ["G"]
    assert exact_spans[0].merged_sections == ["X", "Y"]

    over = _sibling_doc(x_words, 231)
    over_spans = chunking_mod.chunk_document(over)
    assert len(over_spans) == 2
    assert over_spans[0].undersized is True
    assert [span.merged_sections for span in over_spans] == [[], []]


def test_text_equals_full_text_span() -> None:
    nested = _doc(
        [
            (("G", "A"), "heading", "A"),
            (("G", "A"), "paragraph", _sentence(60)),
            (("G", "A", "A1"), "heading", "A1"),
            (("G", "A", "A1"), "paragraph", _sentence(300)),
            (("G", "A", "A1"), "table", " ".join(f"cell-{i}" for i in range(30))),
            (("G", "A", "A1"), "term", "p40 positive"),
            (("G", "B"), "heading", "B"),
            (("G", "B"), "paragraph", _sentence(30)),
        ]
    )
    short_first = _sibling_doc(_words_for_est(50), _words_for_est(200))
    for doc in (nested, short_first):
        spans = chunking_mod.chunk_document(doc)
        assert spans
        for span in spans:
            text = doc.full_text[span.char_start : span.char_end]
            assert text
            assert 0 <= span.char_start < span.char_end <= len(doc.full_text)


def test_single_block_doc_one_chunk() -> None:
    doc = _doc([(("Guide", "A"), "paragraph", _sentence(_words_for_est(50)))])
    (span,) = chunking_mod.chunk_document(doc)
    assert doc.full_text[span.char_start : span.char_end] == doc.blocks[0].text
    assert span.undersized is True

    term = _doc([(("Guide", "A"), "term", "TTF-1 positive")])
    (term_span,) = chunking_mod.chunk_document(term)
    assert term_span.undersized is False


# ------------------------------------------------- rule 8: dosage split (11-31)


def test_merged_drug_lists_split_back() -> None:
    """Rule 7 must not reconstitute a drug-regimen list from clean blocks."""
    from wsi_ai.knowledge.dosage import scan_dosage

    para_a = "Cohort one received osimertinib and sotorasib with tissue review."
    para_b = "Cohort two received larotrectinib and selpercatinib with tissue review."
    assert scan_dosage(para_a) is None
    assert scan_dosage(para_b) is None
    doc = _doc(
        [
            (("G", "X"), "heading", "X"),
            (("G", "X"), "paragraph", para_a),
            (("G", "Y"), "heading", "Y"),
            (("G", "Y"), "paragraph", para_b),
        ],
        language="en",
    )
    spans = chunking_mod.chunk_document(doc)
    # Rule 7 merges the two short sibling sections (four distinct drugs), then
    # rule 8 splits the merged span back: no emitted chunk trips screening.
    assert len(spans) == 2
    for span in spans:
        assert scan_dosage(doc.full_text[span.char_start : span.char_end]) is None
    assert spans[0].section_path == ["G", "X"]
    assert spans[1].section_path == ["G", "Y"]
    assert [span.merged_sections for span in spans] == [[], []]
    assert para_a in doc.full_text[spans[0].char_start : spans[0].char_end]
    assert para_b in doc.full_text[spans[1].char_start : spans[1].char_end]


def test_single_tripping_block_kept_for_layer_3() -> None:
    """A lone tripping block is kept as is; layer 3 refuses fail-closed."""
    from wsi_ai.knowledge.dosage import scan_dosage

    text = (
        "Cohort three received osimertinib, sotorasib and larotrectinib "
        "with tissue review."
    )
    assert scan_dosage(text) is not None
    doc = _doc([(("G", "X"), "heading", "X"), (("G", "X"), "paragraph", text)], language="en")
    (span,) = chunking_mod.chunk_document(doc)
    assert scan_dosage(doc.full_text[span.char_start : span.char_end]) is not None
