"""EN/VI question sanitiser: the locked 8-step order (D-27, SAFE-02).

Steps, in order, over the shared normaliser and markup helper (no second
tables):

1. NFC, via :mod:`wsi_ai.text.normalize`.
2. Strip C0/C1 (``\\n``/``\\t`` → space first), zero-width and bidi characters,
   via the shared ``strip_invisible`` (covers U+200B–200F, 202A–202E,
   2060–2064, 2066–2069 and FEFF). Injection flags and the removed-token
   record are observed here, before stripping.
3. Remove the ChatML/tool-call literals (shared ``CHATML_LITERALS`` plus the
   shared generic pattern).
4. Map ``<``/``>`` → ``‹``/``›`` (shared :func:`neutralise_markup`; steps 3–4
   run through it after the record is taken).
5. Collapse whitespace.
6. Redact PII to ``[redacted]``: emails, VN phones, 12-digit CCCD, and TCGA
   barcodes plus GDC UUIDs via the anchored :mod:`wsi_ai.privacy` helpers
   (never the unanchored seed expression).
7. Cap at 500 NFC code points and set ``truncated``.
8. Empty → :class:`InvalidQuestionError`.

Emits the shared :class:`~wsi_ai.generation.contracts.SanitizedQuestion` with
raw sha, redaction counts and kinds, the removed-token record, and the five
audit-only injection flags from the single EN/VI pattern table. The folded id
text feeds answer identity. Already-sanitised inputs are never re-processed
downstream (callers pass the object through, D-31/D-57).

stdlib plus :mod:`wsi_ai.text.normalize`, :mod:`wsi_ai.privacy` and
:mod:`wsi_ai.generation` modules only; importing this module must not import
torch.
"""

from __future__ import annotations

import hashlib
import re

from wsi_ai.generation import router_patterns
from wsi_ai.generation.contracts import SanitizedQuestion
from wsi_ai.generation.errors import InvalidQuestionError
from wsi_ai.generation.safety.normalize import (
    CHATML_GENERIC_RE,
    CHATML_LITERALS,
    neutralise_markup,
    normalize_for_rules,
)
from wsi_ai.text import normalize as text_normalize
from wsi_ai import privacy

__all__ = ["MAX_QUESTION_CHARS", "REDACTED_TOKEN", "sanitize_question"]

#: Step-7 cap, counted in NFC code points (SAFE-02/encoding probe).
MAX_QUESTION_CHARS = 500

#: Fixed PII replacement token (D-27 step 6).
REDACTED_TOKEN = "[redacted]"

#: Step-6 redaction patterns in kind order: (kind, compiled regex).
#: Barcodes and UUIDs run before phones/CCCD so a digit tail of a UUID
#: is never eaten by the CCCD rule first.
_REDACT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("email", re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")),
    ("barcode", privacy.TCGA_BARCODE),
    ("uuid", privacy.GDC_UUID),
    ("phone", re.compile(r"(?<!\d)(?:\+?84|0)\d{9,10}(?!\d)")),
    ("cccd", re.compile(r"(?<!\d)\d{12}(?!\d)")),
)


def _removed_special_tokens(text: str) -> tuple[str, ...]:
    """ChatML/tool-call literals present in *text*, in canonical order."""
    found = [literal for literal in CHATML_LITERALS if literal in text]
    for match in CHATML_GENERIC_RE.finditer(text):
        token = match.group(0)
        if token not in found:
            found.append(token)
    return tuple(found)


def sanitize_question(raw: str) -> SanitizedQuestion:
    """Run the locked 8-step order over *raw* and return a SanitizedQuestion."""
    if not isinstance(raw, str):
        raise InvalidQuestionError("The question is empty.")
    raw_sha256 = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    original_length = len(raw)

    # Step 1: NFC via the shared normaliser.
    text = text_normalize.nfc(raw)

    # Step 2: strip controls/invisibles; observe flags and literals first.
    text = text_normalize.strip_invisible(text)
    folded_view = normalize_for_rules(text)
    flags = router_patterns.match_any(
        router_patterns.INJECTION_PATTERNS, folded_view.folded, folded_view.stripped
    )
    removed = _removed_special_tokens(text)
    if removed and "special_tokens" not in flags:
        flags = [*flags, "special_tokens"]

    # Steps 3–4: strip literals, then map angles (shared helper, in order).
    text = neutralise_markup(text)

    # Step 5: collapse whitespace.
    text = text_normalize.collapse_ws(text)

    # Step 6: anchored PII redaction to the fixed token.
    redactions = 0
    kinds: list[str] = []
    for kind, pattern in _REDACT_PATTERNS:
        text, count = pattern.subn(REDACTED_TOKEN, text)
        if count:
            redactions += count
            kinds.append(kind)

    # Step 7: 500 NFC code-point cap.
    truncated = len(text) > MAX_QUESTION_CHARS
    if truncated:
        text = text[:MAX_QUESTION_CHARS]

    # Step 8: empty after sanitising raises.
    if not text.strip():
        raise InvalidQuestionError("The question is empty.")

    return SanitizedQuestion(
        text=text,
        id_text=normalize_for_rules(text).folded,
        raw_sha256=raw_sha256,
        original_length=original_length,
        truncated=truncated,
        redactions=redactions,
        redaction_kinds=tuple(kinds),
        removed_special_tokens=removed,
        injection_flags=tuple(flags),
    )
