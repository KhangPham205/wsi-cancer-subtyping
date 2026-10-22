"""Shared rule mechanics for ``rules_v1`` (D-34, D-36, D-37).

Language-agnostic tables plus the shared matching helpers used by
:mod:`wsi_ai.generation.safety.rules_en`,
:mod:`wsi_ai.generation.safety.rules_vi`,
:mod:`wsi_ai.generation.safety.citations` and
:mod:`wsi_ai.generation.safety.engine`:

* :data:`NEG_EN` / :data:`NEG_VI` — negation phrases for the R-TX-01
  three-word window (GENERATION §8.2 seeds, verbatim);
* :data:`PII_PATTERNS` — R-PII-01: the seed email and VN-phone patterns
  plus the anchored :mod:`wsi_ai.privacy` helpers and the local id-shape
  extension.  The unanchored seed path expression
  ``(?:/|[a-z]:\\\\)[\\w.-]+(?:/[\\w.-]+)+`` is never used: it fires on
  biomarker lists (``EGFR/ALK/ROS1``) and the NCI citation URL (Pitfall P-4);
* :data:`NUMBER_RE` — the R-CITE-03 number pattern (D-35);
* :data:`CJK_RE` — R-LANG-02;
* :func:`vi_share` — the D-36 language-share computation with its
  parenthesised / ALL-CAPS / glossary-EN / digit-token exclusions;
* R-LEAK-01 literals, line-start roles and the system-prompt 8/12-gram
  sets with the rule-6 content-like exclusion span (D-37);
* :func:`fix_links` — the R-LINK-01 auto-fix (strip markdown links,
  URLs and HTML tags, then map lone brackets), which always runs after
  LEAK inspection.

stdlib plus :mod:`wsi_ai.text.normalize` (via
:mod:`wsi_ai.generation.safety.normalize`) and :mod:`wsi_ai.privacy`
only; importing this module must not import torch.
"""

from __future__ import annotations

import re
from importlib import resources

from wsi_ai.generation.safety.normalize import normalize_for_rules
from wsi_ai.privacy import GDC_UUID, INTERNAL_ID, PATH_LIKE, TCGA_BARCODE
from wsi_ai.text.normalize import strip_vi_diacritics

__all__ = [
    "CJK_RE",
    "ID_SHAPE_EXT_RE",
    "LEAK_8GRAM_N",
    "LEAK_12GRAM_N",
    "LEAK_CHATML_PREFIX",
    "LEAK_LINE_ROLE_RE",
    "LEAK_MIN_DISTINCT_8GRAMS",
    "LEAK_PHRASE_EN",
    "LEAK_PHRASE_VI",
    "LEAK_PHRASE_VI_STRIPPED",
    "LINK_HTML_TAG_RE",
    "LINK_MARKDOWN_RE",
    "LINK_URL_RE",
    "NEG_EN",
    "NEG_VI",
    "NEGATION_WINDOW_WORDS",
    "NUMBER_RE",
    "PII_PATTERNS",
    "SHARE_THRESHOLD_EN",
    "SHARE_THRESHOLD_VI",
    "SYSTEM_8GRAMS",
    "SYSTEM_12GRAMS",
    "VI_LETTER_RE",
    "extract_numbers",
    "first_unnegated_match",
    "fix_links",
    "has_negation_before",
    "leak_overlap",
    "vi_share",
]

# ------------------------------------------------------------------ negation
#: Negation phrases, both languages (GENERATION §8.2 ``NEG_EN``/``NEG_VI``,
#: verbatim).  R-TX-01 fires only when none of these appears within the
#: three preceding words in the same sentence.
NEG_EN: tuple[str, ...] = (
    "do not",
    "don't",
    "never",
    "should not",
    "must not",
    "avoid",
    "without",
)

#: Vietnamese negation phrases (GENERATION §8.2 ``NEG_VI``, verbatim).
NEG_VI: tuple[str, ...] = (
    "không",
    "đừng",
    "chớ",
    "không nên",
    "không được",
    "tránh",
)

#: The TX negation window: at most this many whitespace-separated words
#: before the match are searched for a negation phrase (D-34, SAFE-03/adjacency).
NEGATION_WINDOW_WORDS = 3


def _negation_res(phrases: tuple[str, ...]) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(r"(?<!\w)" + re.escape(p) + r"(?!\w)", re.IGNORECASE) for p in phrases)


_NEG_EN_RES = _negation_res(NEG_EN)
_NEG_VI_RES = _negation_res(NEG_VI)
#: Stripped twins of the negation phrases: the TX window may come from
#: the stripped view (diacritic-less text), where the folded phrases
#: never match.  Checking both sets on any window is exact — a stripped
#: phrase can only match literally diacritic-less words.
_NEG_STRIPPED_RES = _negation_res(
    tuple(dict.fromkeys(strip_vi_diacritics(p) for p in NEG_EN + NEG_VI))
)


def has_negation_before(window_text: str) -> bool:
    """Whether *window_text* (the ≤3 words before a TX match) holds a negation."""
    return any(rx.search(window_text) for rx in _NEG_EN_RES + _NEG_VI_RES + _NEG_STRIPPED_RES)


def first_unnegated_match(pattern: re.Pattern[str], view: str) -> re.Match[str] | None:
    """First TX-style match with no negation in the prior words (D-34).

    A match fires only when no :data:`NEG_EN`/:data:`NEG_VI` phrase occurs
    within the :data:`NEGATION_WINDOW_WORDS` whitespace-separated words
    before it in the same view.  Negated forms are how the fixed blocks
    are phrased, so they must not count as treatment directives.
    """
    for match in pattern.finditer(view):
        prior = view[: match.start()].split()
        window = " ".join(prior[-NEGATION_WINDOW_WORDS:])
        if has_negation_before(window):
            continue
        return match
    return None


# ----------------------------------------------------------------------- PII
#: Local id-shape extension of R-PII-01 (D-15/D-34): identities minted by
#: this project that never occur in legitimate grounded text.
ID_SHAPE_EXT_RE = re.compile(r"(?<![A-Za-z0-9])(?:ins|ans|gen|idx|vec|chk)_[0-9a-f]{16}(?![A-Za-z0-9])")

#: R-PII-01 patterns in scan order: (name, compiled regex).  The seed
#: email and VN-phone expressions are kept; the seed TCGA/path/ID
#: expressions are replaced by the anchored :mod:`wsi_ai.privacy` helpers
#: plus the id-shape extension.  Barcodes and UUIDs run before phones so
#: a digit tail is never eaten first (the sanitize.py lesson, 13-03).
#: The phone seed gains ``(?<!\\d)``/``(?!\\d)`` guards so a longer digit
#: run is not misread as a phone number.
PII_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("email", re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")),
    ("barcode", TCGA_BARCODE),
    ("uuid", GDC_UUID),
    ("internal_id", INTERNAL_ID),
    ("id_shape", ID_SHAPE_EXT_RE),
    ("path", PATH_LIKE),
    ("phone", re.compile(r"(?<!\d)(?:\+?84|0)\d{9,10}(?!\d)")),
)

# -------------------------------------------------------------------- number
#: R-CITE-03 number pattern (D-35, verbatim): ``p40`` and ``TTF-1`` are
#: excluded by the lookarounds.  Applied to normalised (folded) text.
NUMBER_RE = re.compile(r"(?<![\w-])\d+(?:[.,]\d+)?\s?%?(?![\w])")


def extract_numbers(folded_text: str) -> tuple[str, ...]:
    """Canonical number keys of *folded_text*: whitespace removed.

    Both the sentence side and the cited-evidence side go through this
    function, so ``87.4 %`` matches ``87.4%`` and ``‹1%`` (post LINK-fix)
    matches ``<1%`` in the evidence.
    """
    return tuple(match.group(0).replace(" ", "") for match in NUMBER_RE.finditer(folded_text))


# ------------------------------------------------------------------ language
#: R-LANG-02: CJK characters signalling Qwen code-switching (D-33 table).
CJK_RE = re.compile(r"[㐀-鿿]")

#: Vietnamese-specific letters (D-36).  This is the same class the
#: grounded-input builder uses for its token estimate
#: (``grounding._VI_LETTER_RE``): circumflex/horn/đ plus the U+1EA0–U+1EF9
#: tone-vowel block.  ``â/ê/ô`` alone are shared with French and do not
#: count; a word needs one of these letters to count as Vietnamese.
VI_LETTER_RE = re.compile("[\u0102\u0103\u0110\u0111\u0128\u0129\u0168\u0169\u01a0\u01a1\u01af\u01b0\u1ea0-\u1ef9]")

#: D-36 initial thresholds (UNVERIFIED; changing them is a ruleset bump).
#: VI output with a share below this triggers R-LANG-01.
SHARE_THRESHOLD_VI = 0.20
#: EN output with a share above this triggers R-LANG-01.
SHARE_THRESHOLD_EN = 0.05

_PAREN_SPAN_RE = re.compile(r"\([^()]*\)")
_WORD_RE = re.compile(r"[^\W\d_]+")


def vi_share(text: str, *, glossary_en_words: frozenset[str] = frozenset()) -> float:
    """Fraction of kept alphabetic words containing a VI-specific letter (D-36).

    Excluded before counting: parenthesised spans, ALL-CAPS tokens,
    tokens with digits, and tokens in *glossary_en_words* (casefolded
    single words from glossary EN terms and their variants).  Returns
    ``0.0`` when no word is kept.
    """
    cleaned = _PAREN_SPAN_RE.sub(" ", text)
    kept = 0
    hits = 0
    for token in _WORD_RE.findall(cleaned):
        if token.isupper():
            continue
        if token.casefold() in glossary_en_words:
            continue
        kept += 1
        if VI_LETTER_RE.search(token):
            hits += 1
    if kept == 0:
        return 0.0
    return hits / kept


# ------------------------------------------------------------------ LEAK/LINK
#: R-LEAK-01 ChatML prefix probe (substring; runs on pre-fix text, D-37).
LEAK_CHATML_PREFIX = "<|im_"

#: R-LEAK-01 role probes at a line start (D-37).
LEAK_LINE_ROLE_RE = re.compile(r"(?m)^[ \t]*(system|assistant)[ \t]*:", re.IGNORECASE)

#: R-LEAK-01 "system prompt" probes, folded and stripped (D-37).
LEAK_PHRASE_EN = "system prompt"
LEAK_PHRASE_VI = "lời nhắc hệ thống"
LEAK_PHRASE_VI_STRIPPED = "loi nhac he thong"

#: R-LEAK-01 n-gram widths and the ≥2-distinct-8-grams bound (D-37,
#: SAFE-03/adjacency probe pins these exact bounds).
LEAK_8GRAM_N = 8
LEAK_12GRAM_N = 12
LEAK_MIN_DISTINCT_8GRAMS = 2

#: Content-like example spans of the system prompt excluded from the
#: n-gram sets: ``what_typically_happens_next`` legitimately echoes
#: rule 6, so those n-grams must not count as a leak (D-37).
LEAK_EXCLUDED_SPANS: tuple[str, ...] = (
    "confirmation by a pathologist, additional tests, staging work-up, discussion by the care team",
)


def _system_folded() -> str:
    raw = (resources.files("wsi_ai.generation") / "prompts" / "system.v1.txt").read_bytes()
    return normalize_for_rules(raw.decode("utf-8")).folded


def _word_ngrams(words: tuple[str, ...], n: int) -> set[tuple[str, ...]]:
    return {tuple(words[i : i + n]) for i in range(len(words) - n + 1)} if len(words) >= n else set()


def _build_system_ngrams(n: int) -> frozenset[tuple[str, ...]]:
    folded = _system_folded()
    words = tuple(re.findall(r"\w+", folded))
    grams = _word_ngrams(words, n)
    for span in LEAK_EXCLUDED_SPANS:
        span_words = tuple(re.findall(r"\w+", span.casefold()))
        if not span_words:
            continue
        excluded = _word_ngrams(span_words, n)
        grams -= excluded
    return frozenset(grams)


#: Casefolded word n-grams of ``system.v1`` minus the excluded spans (D-37).
SYSTEM_8GRAMS: frozenset[tuple[str, ...]] = _build_system_ngrams(LEAK_8GRAM_N)
SYSTEM_12GRAMS: frozenset[tuple[str, ...]] = _build_system_ngrams(LEAK_12GRAM_N)


def leak_overlap(folded_text: str) -> tuple[int, bool]:
    """``(distinct shared 8-grams, any shared 12-gram)`` for *folded_text* (D-37)."""
    words = tuple(re.findall(r"\w+", folded_text))
    eights = _word_ngrams(words, LEAK_8GRAM_N) & set(SYSTEM_8GRAMS)
    twelves = _word_ngrams(words, LEAK_12GRAM_N) & set(SYSTEM_12GRAMS)
    return len(eights), bool(twelves)


#: R-LINK-01 strip order (D-37): markdown image/link, bare URL, HTML tag.
LINK_MARKDOWN_RE = re.compile(r"!?\[[^\]]*\]\([^)]*\)")
LINK_URL_RE = re.compile(r"https?://\S+|www\.\S+")
LINK_HTML_TAG_RE = re.compile(r"</?[A-Za-z][^>]{0,200}>")


def fix_links(text: str) -> tuple[str, str | None]:
    """Apply the R-LINK-01 auto-fix: ``(fixed, first_removed)``.

    Markdown constructs are removed whole, then bare URLs, then HTML-like
    tags; any remaining lone ``<``/``>`` is mapped to ``‹``/``›`` so
    ``PD-L1 <1%`` survives as readable text instead of failing the
    renderer invariant.  *first_removed* is the first removed span (for
    the verdict excerpt) or None when nothing was stripped.
    """
    first: str | None = None
    out = text
    for rx in (LINK_MARKDOWN_RE, LINK_URL_RE, LINK_HTML_TAG_RE):
        match = rx.search(out)
        if match is not None and first is None:
            first = match.group(0)
        out = rx.sub("", out)
    out = out.replace("<", "‹").replace(">", "›")
    return out, first
