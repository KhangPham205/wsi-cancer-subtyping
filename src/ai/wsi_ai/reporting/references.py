"""Report-global citation renumbering (Phase 15, D-40).

Merges evidence by ``(chunk_id, source_id, source_version)`` in
first-appearance order — the insight first, then Q&A answers in the given
order (callers pass ``turn_index`` order) — and rewrites ``cite`` numbers in
copies of the answers. The web keeps per-answer numbering; only the PDF uses
these global numbers (parity ignores the markers, D-62).

API-safe: stdlib plus pydantic (through the answer contract) only.
"""

from __future__ import annotations

from typing import Any

from wsi_ai.generation.answer_contract import AnswerContract, ContractEvidenceItem

__all__ = ["renumber_citations"]


def _merge_key(item: ContractEvidenceItem) -> tuple[str, str, str | None]:
    return (item.chunk_id, item.source_id, item.source_version)


def renumber_citations(
    insight: AnswerContract | None, qa: list[AnswerContract]
) -> tuple[list[AnswerContract], list[dict[str, Any]]]:
    """Renumber citations globally over copies; return ``(answers, references)``.

    ``answers`` holds the insight copy first (when given) followed by the QA
    copies in input order; the inputs are never mutated. ``references`` holds
    one dict per distinct chunk with the global ``n``, ``cited``/``fixture``
    flags carried over, and ``citation_text`` from
    ``attribution.citation`` plus licence, language, credit and notices.
    Uncited fallback sources (``cited: false``) are numbered too.
    """
    ordered: list[AnswerContract] = []
    if insight is not None:
        ordered.append(insight)
    ordered.extend(qa)
    copies = [answer.model_copy(deep=True) for answer in ordered]

    global_n: dict[tuple[str, str, str | None], int] = {}
    references: list[dict[str, Any]] = []
    for answer in copies:
        for item in answer.evidence:
            key = _merge_key(item)
            if key not in global_n:
                global_n[key] = len(global_n) + 1
                references.append(
                    {
                        "n": global_n[key],
                        "cited": item.cited,
                        "fixture": item.fixture,
                        "chunk_id": item.chunk_id,
                        "doc_id": item.doc_id,
                        "source_id": item.source_id,
                        "source_version": item.source_version,
                        "title": item.title,
                        "publisher": item.publisher,
                        "year": item.year,
                        "section": item.section,
                        "citation_text": item.attribution.citation,
                        "url": item.url,
                        "licence_id": item.licence.id,
                        "licence_label": item.licence.label,
                        "language": item.language,
                        "credit_line": item.attribution.credit_line,
                        "translation_notice": item.attribution.translation_notice,
                        "no_endorsement": item.attribution.no_endorsement,
                        "as_at": item.attribution.as_at,
                    }
                )

    for original, copy in zip(ordered, copies):
        for item in copy.evidence:
            item.n = global_n[_merge_key(item)]
        for original_block, copy_block in zip(original.blocks, copy.blocks):
            original_segments = original_block.segments or []
            copy_segments = copy_block.segments or []
            for original_segment, copy_segment in zip(original_segments, copy_segments):
                if original_segment.cite is None:
                    continue
                source_numbers = list(original_segment.cite)
                mapped: list[int] = []
                for number in source_numbers:
                    source_item = next(
                        (entry for entry in original.evidence if entry.n == number),
                        None,
                    )
                    if source_item is None:
                        mapped.append(number)
                        continue
                    mapped.append(global_n[_merge_key(source_item)])
                copy_segment.cite = mapped
            for original_row, copy_row in zip(original_block.items or [], copy_block.items or []):
                for original_segment, copy_segment in zip(original_row, copy_row):
                    if original_segment.cite is None:
                        continue
                    mapped = []
                    for number in list(original_segment.cite):
                        source_item = next(
                            (entry for entry in original.evidence if entry.n == number),
                            None,
                        )
                        mapped.append(global_n[_merge_key(source_item)] if source_item is not None else number)
                    copy_segment.cite = mapped

    references.sort(key=lambda entry: entry["n"])
    return copies, references
