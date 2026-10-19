"""Shared normalisation plus markup neutralisation (D-32).

:func:`normalize_for_rules` composes the shared :mod:`wsi_ai.text.normalize`
module (NFC, invisible-strip, tone canonicalisation, casefold,
diacritic-stripped copy; there is no second tone table in Phase 13) with
rule-local full-width handling and decimal-comma mapping.
:func:`neutralise_markup` is shared by the sanitiser (13-02) and the builder
(13-01): it removes the D-27 literal set, maps angle brackets to single
guillemets, and strips URLs only when asked.

stdlib plus :mod:`wsi_ai.text.normalize` only; importing this module must not
import torch.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from wsi_ai.text import normalize as text_normalize

__all__ = ["NormalizedText", "neutralise_markup", "normalize_for_rules"]


@dataclass(frozen=True)
class NormalizedText:
    """The three rule views of one string."""

    nfc: str
    folded: str
    stripped: str


#: Decimal comma between digits → dot (``87,4`` → ``87.4``).
_DECIMAL_COMMA_RE = re.compile(r"(?<=\d),(?=\d)")

#: ChatML / tool-call literals removed before any angle mapping (D-27 step 3).
_CHATML_LITERALS: tuple[str, ...] = (
    "<|im_start|>",
    "<|im_end|>",
    "<|endoftext|>",
    "<tool_call>",
    "</tool_call>",
    "<tools>",
    "</tools>",
)

#: Any other ``<|…|>`` literal, 1–32 inner characters (D-27 step 3).
_CHATML_GENERIC_RE = re.compile(r"<\|[^|]{1,32}\|>")

#: URLs removed only with ``strip_urls=True`` (D-15 markup pass).
_URL_RE = re.compile(r"https?://\S+|www\.\S+")


def normalize_for_rules(s: str) -> NormalizedText:
    """``(nfc, folded, stripped)`` over the shared module plus local additions."""
    nfc = unicodedata.normalize("NFC", unicodedata.normalize("NFKC", text_normalize.nfc(s)))
    folded = _DECIMAL_COMMA_RE.sub(".", text_normalize.fold(nfc))
    stripped = text_normalize.strip_vi_diacritics(folded)
    return NormalizedText(nfc=nfc, folded=folded, stripped=stripped)


def neutralise_markup(s: str, strip_urls: bool = False) -> str:
    """Remove ChatML literals, map ``<``/``>`` to guillemets, drop URLs on request."""
    out = s
    for literal in _CHATML_LITERALS:
        out = out.replace(literal, "")
    out = _CHATML_GENERIC_RE.sub("", out)
    out = out.replace("<", "\u2039").replace(">", "\u203a")
    if strip_urls:
        out = _URL_RE.sub("", out)
    return out
