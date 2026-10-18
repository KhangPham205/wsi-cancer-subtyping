"""Shared EN/VI text normalisation and alias keys (R-31 owner, Phase 11 D-07).

stdlib only; imported by the API process; Phases 12 (entity linking) and 13
(router) consume it.  The source sha of this file is pinned against
:data:`TEXTNORM_VERSION` (D-43), so any rule change needs a version bump: an
alias key or a chunk id computed under one rule set must never be compared with
one computed under another.

Pipeline
--------
* :func:`clean_text` = :func:`collapse_ws` ∘ :func:`unify_hyphens` ∘
  :func:`strip_invisible` ∘ :func:`nfc`.  It preserves case and is used for
  normaliser hygiene, headings, quote search and gold spans.
* :func:`fold` = :func:`canonical_vi_tones` ∘ ``casefold`` ∘ :func:`clean_text`.
* :func:`alias_key` folds, then joins hyphen/space variants of short numbered
  markers (``TTF-1 = TTF 1 = TTF1``) without merging distinct markers
  (``p40 ≠ p400``, ``EGFR/ALK/ROS1`` stays three names).

Design notes
------------
* "Word-final" is ``(?!\\w)``, not ``\\b``: Python ``str`` regexes are Unicode
  aware, so a Vietnamese letter after the pair counts as a word character
  (RESEARCH Pitfall 9).
"""

from __future__ import annotations

import re
import unicodedata

TEXTNORM_VERSION = "textnorm-1.0.0"

# --------------------------------------------------------------------------- patterns
#: Zero-width, bidi, word-joiner, BOM and soft-hyphen characters plus C0/C1 controls
#: (``\n``, ``\t`` and ``\r`` are handled first by :data:`_LINE_CONTROLS`).  DEL (U+007F)
#: is a control character too and is removed with them.
_INVISIBLE = re.compile(
    "[​-‏‪-‮⁠-⁤⁦-⁩﻿­"
    "\u0000-\u001f\u007f-\u009f]"
)

#: Line controls that separate words: they become a space instead of being removed.
_LINE_CONTROLS = re.compile("[\n\t\r]")

#: Hyphen-like dashes mapped to ``-``: hyphen, non-breaking hyphen, figure dash, en dash,
#: minus sign.  The em dash (U+2014) is punctuation, not a hyphen, and is kept.
_HYPHENS = re.compile("[‐‑‒–−]")

#: Any run of Unicode whitespace (``str.isspace`` semantics, including NBSP and U+3000).
_WS_RUN = re.compile(r"\s+")

#: Leading or trailing non-word characters of one token (``(TTF-1)`` → ``TTF-1``).
_TOKEN_EDGE = re.compile(r"^\W+|\W+$")

#: A compact marker token whose separators may be dropped (D-07 step 3), e.g. ``ck5/6``.
_MARKER_TOKEN = re.compile(r"^[0-9a-z]+(?:[-_/.][0-9a-z]+)+$")

#: One separator inside a :data:`_MARKER_TOKEN`; the capture keeps it in ``re.split`` output.
_MARKER_SEP = re.compile(r"([-_/.])")

#: An ASCII digit.  Unicode digits such as ``²`` deliberately do not count.
_DIGIT = re.compile(r"[0-9]")

# --------------------------------------------------------------------------- VI tone table
_TONE_MARKS = (
    "́",  # acute
    "̀",  # grave
    "̉",  # hook above
    "̃",  # tilde
    "̣",  # dot below
)
_TONE_PAIRS = ("oa", "oe", "uy")


def _build_tone_table() -> dict[str, str]:
    table: dict[str, str] = {}
    for first, second in _TONE_PAIRS:
        for mark in _TONE_MARKS:
            src = first + unicodedata.normalize("NFC", second + mark)
            dst = unicodedata.normalize("NFC", first + mark) + second
            for case in (str.lower, str.upper, str.capitalize):
                table[case(src)] = case(dst)
    return table


#: Old-style → new-style tone placement for a word-final ``oa``/``oe``/``uy`` (D-07):
#: {oa, oe, uy} × 5 tones × {lower, UPPER, Capitalised} = 45 entries, e.g. ``oá → óa``,
#: ``uỷ → ủy``.  The same direction as Phase 12 D-10 and Phase 13 D-32.
VI_TONE_TABLE: dict[str, str] = _build_tone_table()

#: One alternation over :data:`VI_TONE_TABLE`; ``uy`` pairs are skipped after ``q`` (``quý``)
#: and every pair must not be followed by a letter (``hoàng``, ``ngoài`` unchanged).
_VI_TONE_PAIR = re.compile(
    "(?:"
    + "|".join(
        ("(?<![qQ])" if key[0] in "uU" else "") + re.escape(key)
        for key in sorted(VI_TONE_TABLE)
    )
    + r")(?!\w)"
)


# --------------------------------------------------------------------------- cleaning
def nfc(s: str) -> str:
    """Unicode NFC."""
    return unicodedata.normalize("NFC", s)


def strip_invisible(s: str) -> str:
    """Remove zero-width, bidi, BOM, soft-hyphen and control characters; ``\\n\\t\\r`` → space."""
    return _INVISIBLE.sub("", _LINE_CONTROLS.sub(" ", s))


def unify_hyphens(s: str) -> str:
    """Map ‐ ‑ ‒ – − to ``-``; the em dash is kept."""
    return _HYPHENS.sub("-", s)


def collapse_ws(s: str) -> str:
    """Collapse every Unicode whitespace run to one space and strip the ends."""
    return _WS_RUN.sub(" ", s).strip()


def clean_text(s: str) -> str:
    """``collapse_ws(unify_hyphens(strip_invisible(nfc(s))))``; case is preserved."""
    return collapse_ws(unify_hyphens(strip_invisible(nfc(s))))


def canonical_vi_tones(s: str) -> str:
    """Move the tone of a word-final ``oa``/``oe``/``uy`` onto its first vowel (``hoá`` → ``hóa``).

    Expects NFC input (``fold`` guarantees it).  ``uy`` after ``q`` and a pair followed by a
    letter are unchanged.
    """
    return _VI_TONE_PAIR.sub(lambda match: VI_TONE_TABLE[match.group(0)], s)


def fold(s: str) -> str:
    """``canonical_vi_tones(clean_text(s).casefold())``."""
    return canonical_vi_tones(clean_text(s).casefold())


# --------------------------------------------------------------------------- alias keys
def _short_numbered(group: str) -> bool:
    return len(group) <= 2 and _DIGIT.search(group) is not None


def _join_marker(token: str) -> str:
    if not _MARKER_TOKEN.match(token):
        return token
    parts = _MARKER_SEP.split(token)  # [group, sep, group, sep, group, ...]
    out = [parts[0]]
    for i in range(1, len(parts), 2):
        left, sep, right = parts[i - 1], parts[i], parts[i + 1]
        if not (_short_numbered(left) or _short_numbered(right)):
            out.append(sep)
        out.append(right)
    return "".join(out)


def alias_key(s: str) -> str:
    """The exact alias key of *s* (D-07 steps 1-5).

    1. :func:`fold`;
    2. split on spaces and strip leading/trailing non-word characters from each token;
    3. inside a token matching ``^[0-9a-z]+([-_/.][0-9a-z]+)+$``, drop a separator when the
       group on either side is ≤ 2 characters and contains a digit (``ttf-1`` → ``ttf1``,
       ``egfr/alk/ros1`` unchanged);
    4. join a letters-only token with a following token of ≤ 2 characters that contains a
       digit (``ttf 1`` → ``ttf1``, ``exon 14`` → ``exon14``);
    5. join the tokens with one space.
    """
    tokens = [_TOKEN_EDGE.sub("", token) for token in fold(s).split(" ")]
    tokens = [_join_marker(token) for token in tokens if token]
    joined: list[str] = []
    for token in tokens:
        if joined and joined[-1].isalpha() and _short_numbered(token):
            joined[-1] += token
        else:
            joined.append(token)
    return " ".join(joined)
