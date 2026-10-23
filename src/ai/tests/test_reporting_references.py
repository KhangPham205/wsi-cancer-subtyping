"""Global citation renumbering checks (Phase 15, D-40).

Covers: first-appearance numbering across insight plus Q&A, copies renumbered
with originals untouched, uncited fallback sources flagged ``cited: false``.
"""

from __future__ import annotations

from typing import Any

from wsi_ai.generation.answer_contract import AnswerContract
from wsi_ai.reporting.references import renumber_citations


def _evidence(n: int, chunk: str, source: str, version: str, cited: bool = True) -> dict[str, Any]:
    return {
        "n": n,
        "cite_key": f"E{min(n, 8)}",
        "cited": cited,
        "chunk_id": chunk,
        "doc_id": f"doc_{source}",
        "source_id": source,
        "source_version": version,
        "title": f"Title {source}",
        "publisher": "NCI",
        "year": 2024,
        "section": "Summary",
        "url": None,
        "language": "en",
        "snippet": f"Snippet {chunk}.",
        "snippet_withheld": None,
        "retrieved_at": "2026-10-22",
        "licence": {"id": "nih", "label": "NIH", "url": None},
        "display_allowed": True,
        "display_translation": False,
        "attribution": {"citation": f"Citation {source}.", "credit_line": "NCI."},
        "retrieval": {"rank": 0, "score": 0.9, "method": "dense", "facet_id": None},
        "kg_path": [],
        "fixture": True,
    }


def _answer(answer_id: str, cites: list[list[int]], chunks: list[tuple[str, str, str, bool]]) -> AnswerContract:
    segments: list[dict[str, Any]] = [{"text": "The screening summary notes the finding"}]
    for group in cites:
        segments.append({"cite": list(group)})
    return AnswerContract.model_validate(
        {
            "schema_version": "answer/1.0",
            "answer_id": answer_id,
            "kind": "insight",
            "language": "en",
            "language_review": None,
            "outcome": "generated",
            "outcome_detail": "clean",
            "synthetic": True,
            "blocks": [
                {
                    "block_id": "b00-result", "type": "paragraph", "role": "result",
                    "owner": "code", "variant": None, "title": None, "segments": segments,
                }
            ],
            "evidence": [_evidence(n + 1, *chunk) for n, chunk in enumerate(chunks)],
            "safety": {},
            "grounding": {
                "sentences_total": 1, "sentences_cited": 1, "sentences_dropped": 0,
                "citation_validation": "passed", "numbers_checked": 0, "numbers_grounded": 0,
                "glossary_terms_checked": 0, "glossary_terms_grounded": 0,
            },
            "provenance": {"inference_id": "inf_0123456789abcdef", "honesty_level": "SYNTHETIC-TESTED"},
        }
    )


def test_global_first_appearance_numbering() -> None:
    insight = _answer(
        "ins_0123456789abcdef", [[1], [2]],
        [("chk_a", "src_a", "v1", True), ("chk_b", "src_b", "v1", True)],
    )
    followup = _answer(
        "ans_0123456789abcdef", [[2, 1]],
        [("chk_b", "src_b", "v1", True), ("chk_c", "src_c", "v1", True)],
    )
    answers, references = renumber_citations(insight, [followup])
    assert [reference["n"] for reference in references] == [1, 2, 3]
    assert [reference["chunk_id"] for reference in references] == ["chk_a", "chk_b", "chk_c"]
    assert references[0]["citation_text"] == "Citation src_a."
    assert all(reference["cited"] for reference in references)
    rewritten = answers[1].blocks[0].segments
    assert rewritten is not None and rewritten[-1].cite == [3, 2]
    assert answers[0].blocks[0].segments is not None
    assert [segment.cite for segment in answers[0].blocks[0].segments if segment.cite] == [[1], [2]]


def test_answer_copies_renumbered_and_originals_untouched() -> None:
    insight = _answer(
        "ins_0123456789abcdef", [[1]],
        [("chk_a", "src_a", "v1", True)],
    )
    followup = _answer(
        "ans_0123456789abcdef", [[1]],
        [("chk_a", "src_a", "v1", True)],
    )
    before = (insight.blocks[0].segments or [])[1].cite
    answers, references = renumber_citations(insight, [followup])
    assert len(references) == 1 and references[0]["n"] == 1
    assert answers[0].evidence[0].n == 1 and answers[1].evidence[0].n == 1
    assert insight.evidence[0].n == 1 and (insight.blocks[0].segments or [])[1].cite == before == [1]
    assert followup.evidence[0].n == 1


def test_uncited_fallback_sources_flagged() -> None:
    answer = _answer(
        "ans_0123456789abcdef", [],
        [("chk_z", "src_z", "v1", False)],
    )
    answers, references = renumber_citations(None, [answer])
    assert len(answers) == 1 and answers[0].evidence[0].n == 1
    assert references[0]["cited"] is False and references[0]["n"] == 1
    assert references[0]["fixture"] is True


def test_chunk_version_distinguishes_references() -> None:
    answer = _answer(
        "ans_0123456789abcdef", [[1], [2]],
        [("chk_a", "src_a", "v1", True), ("chk_a", "src_a", "v2", True)],
    )
    _, references = renumber_citations(None, [answer])
    assert [(entry["source_version"], entry["n"]) for entry in references] == [("v1", 1), ("v2", 2)]
