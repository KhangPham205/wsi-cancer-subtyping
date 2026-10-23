"""Web/PDF text parity helpers (Phase 15, D-62).

:func:`flatten_answer_text` is the Python twin of the TypeScript
``flattenAnswerText`` (``answerModel.ts``): block titles plus text segments in
contract order, NFC, whitespace collapsed. Both drop cite and model markers,
so parity ignores the per-answer versus global numbering difference (D-40).

API-safe: stdlib plus the answer contract only.
"""

from __future__ import annotations

import re
import unicodedata

from wsi_ai.generation.answer_contract import AnswerContract

__all__ = ["flatten_answer_text", "normalize_for_parity"]

_CITE_MARKER = re.compile(r"\[(?:\d+(?:,\s*\d+)*|M)\]")
_SOFT_HYPHEN = "\u00ad"


def flatten_answer_text(answer: AnswerContract) -> str:
    """Block titles plus text segments in order, NFC, whitespace collapsed."""
    parts: list[str] = []
    for block in answer.blocks:
        if block.title:
            parts.append(unicodedata.normalize("NFC", block.title))
        for row in ([block.segments] if block.segments is not None else (block.items or [])):
            for segment in row or []:
                if segment.text:
                    parts.append(unicodedata.normalize("NFC", segment.text))
    return unicodedata.normalize("NFC", re.sub(r"\s+", " ", " ".join(parts)).strip())


def normalize_for_parity(text: str) -> str:
    """Normalise extracted PDF text for containment checks (D-61, D-62)."""
    normalised = unicodedata.normalize("NFC", text)
    normalised = _CITE_MARKER.sub("", normalised)
    normalised = normalised.replace(_SOFT_HYPHEN, "")
    return unicodedata.normalize("NFC", re.sub(r"\s+", " ", normalised).strip())
