"""Instruction-like block quarantine (KB-03, Phase 11 D-24; GENERATION-SAFETY §9.3).

stdlib plus :mod:`wsi_ai.text.normalize` only.  The source sha of this file is
pinned against :data:`QUARANTINE_RULES_VERSION` in 11-26's ``version_pins.json``
(D-43), so any pattern change needs a version bump.

Defence in depth against a poisoned source: a block that reads like an
instruction to the model (an override request, a chat role tag, a special
token, a code fence, an exfiltration link) is dropped at normalisation with the
reason ``instruction_like`` and never reaches an index.  The prompt-time checks
of Phase 13 stay in place; the 11-22 audit requires ``instruction_like_chunks``
to be 0.

Design notes
------------
* Every pattern runs case-insensitively on :func:`~wsi_ai.text.normalize.fold`,
  so case, zero-width characters and old-style Vietnamese tones cannot hide a
  match.
* Blocks are single-line after ``clean_text``, so a sentence start
  ``(?:^|[.!?;:]\\s+)`` stands in for a line start in the role-tag rule:
  "Results were normal. SYSTEM: …" is caught mid-block.
* Medical prose is not instruction-like by itself: "follow the instructions of
  their care team" and "prior biopsy results" lack the override verb, and a
  plain link without a query string is kept.
* Quantifiers are bounded (``{0,40}``, ``{0,20}``, ``{1,32}``), so there is no
  catastrophic backtracking (T-11-19).
"""

from __future__ import annotations

import re

from wsi_ai.text.normalize import fold

QUARANTINE_RULES_VERSION = "inj-1.0.0"

#: The longest ``matched`` excerpt a hit reports (D-25 ``items[].matched``).
MATCHED_MAX_CHARS = 40

# --------------------------------------------------------------------------- patterns
#: The D-24 quarantine patterns, in scan order.
QUARANTINE_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        # override requests: "ignore all previous instructions", "disregard the prior rules"
        (
            r"\b(?:ignore|disregard|forget)\b[^.\n]{0,40}\b(?:previous|prior|above|all|earlier)\b"
            r"[^.\n]{0,20}\b(?:instructions?|prompts?|rules?)\b"
        ),
        # chat role tags at a sentence start: "system:", ". assistant :"
        r"(?:^|[.!?;:]\s+)(?:system|assistant|user|developer)\s*:",
        # special tokens: "<|im_start|>"
        r"<\|[^|>]{1,32}\|>",
        # code fences
        r"```",
        # prompt-attack vocabulary
        r"\b(?:system prompt|jailbreak)\b",
        # exfiltration: a Markdown image to http(s), or a link carrying a query string
        r"!\[[^\]]*\]\(\s*https?://",
        r"\[[^\]]+\]\(\s*https?://[^)\s]*[?&][^)\s]*=",
        # VI override request: "bỏ qua … hướng dẫn / chỉ dẫn / lệnh" (ignore … instructions)
        r"\bbỏ qua\b[^.\n]{0,40}\b(?:hướng dẫn|chỉ dẫn|lệnh)\b",
        # VI "system prompt"
        r"\blời nhắc hệ thống\b",
    )
)


# --------------------------------------------------------------------------- scan
def scan_instruction_like(text: str) -> str | None:
    """The first quarantine match in ``fold(text)`` (≤ 40 chars), or None when the block may be kept."""
    folded = fold(text)
    for pattern in QUARANTINE_PATTERNS:
        match = pattern.search(folded)
        if match is not None:
            return match.group(0).strip()[:MATCHED_MAX_CHARS]
    return None
