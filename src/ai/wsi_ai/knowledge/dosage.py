"""Layer-2 dosage drop: dose patterns, whitelist and scan (KB-03, Phase 11 D-24).

stdlib plus :mod:`wsi_ai.text.normalize` only.  The source sha of this file is
pinned against :data:`DOSAGE_RULES_VERSION` in 11-26's ``version_pins.json``
(D-43), so any pattern change needs a version bump: a block kept under one rule
set must never be mixed into an index built under another.

The knowledge base must never carry a dose amount, a regimen schedule or a
drug-regimen list that an LLM could repeat to a patient.  Layer 1 drops whole
sections (``excluded_sections``), layer 3 re-scans the built index (11-22); this
module is layer 2, applied to every normalised block.

Design notes
------------
* :func:`scan_dosage` works on :func:`~wsi_ai.text.normalize.clean_text`, blanks
  every whitelist span with spaces (offsets are kept, so a dose next to a
  whitelisted span still matches on its own), then returns the first hit.
* Unit tails use ``\\b`` or ``(?!\\w)`` as D-24 writes them.  Python ``str``
  regexes are Unicode aware, so ``²`` counts as a word character and ``m²)`` still
  ends a word at ``)`` (RESEARCH Pitfall 9).
* Every quantifier is bounded or anchored on digits and short literals; blocks
  are single paragraphs, so there is no catastrophic backtracking (T-11-19).
"""

from __future__ import annotations

import re
from typing import NamedTuple

from wsi_ai.text.normalize import clean_text

DOSAGE_RULES_VERSION = "dose-1.0.0"

#: The longest ``matched`` excerpt a hit reports (D-25 ``items[].matched``).
MATCHED_MAX_CHARS = 40

# --------------------------------------------------------------------------- EN patterns
#: English dose amounts and schedules (D-24 layer 2, EN), in scan order.
EN_DOSE_PATTERNS: tuple[re.Pattern[str], ...] = (
    # an amount with a unit, optionally per body surface / weight / day: "500 mg/m²", "10 mg/kg"
    re.compile(
        r"\b\d+(?:[.,]\d+)?\s?(?:mg|mcg|µg|μg|mL|ml|IU|units?)(?:\s?/\s?(?:m2|m²|kg|day|d))?\b",
        re.IGNORECASE,
    ),
    # grams, lower-case "g" only: "2 g" is a dose, "2 G" is not (and "22 G" is a gauge)
    re.compile(r"\b\d+(?:[.,]\d+)?\s?g\b"),
    # carboplatin target exposure: "AUC 5"
    re.compile(r"\bAUC\s?\d", re.IGNORECASE),
    # radiotherapy dose: "60 Gy"
    re.compile(r"\b\d+(?:\.\d+)?\s?Gy\b", re.IGNORECASE),
    # cycle schedules: "every 3 weeks", "q3w"
    re.compile(r"\bevery\s+\d+\s+(?:days|weeks)\b", re.IGNORECASE),
    re.compile(r"\bq\d+w\b", re.IGNORECASE),
    # daily frequency: "twice daily", "three times a daily"
    re.compile(r"\b(?:once|twice|three times)\s+(?:a\s+)?daily\b", re.IGNORECASE),
    # Latin frequency abbreviations, case-sensitive: "BID" is a dose, "bid farewell" is not
    re.compile(r"\b(?:BID|TID|QID)\b"),
)

# --------------------------------------------------------------------------- VI patterns
#: Vietnamese dose amounts and schedules (D-24 layer 2, VI), in scan order.  The unit tail
#: is ``(?!\w)`` so ``mg`` followed by a Vietnamese letter is not a unit.
VI_DOSE_PATTERNS: tuple[re.Pattern[str], ...] = (
    # an amount with a unit, optionally per body surface / weight / day: "75 mg/m2", "10 mg/kg/ngày"
    re.compile(
        r"\d+(?:[.,]\d+)?\s?(?:mg|mcg|µg|μg|ml|UI|đơn vị)(?:\s?/\s?(?:m2|m²|kg|ngày))?(?!\w)",
        re.IGNORECASE,
    ),
    # "liều" (dose) as a word
    re.compile(r"\bliều\b", re.IGNORECASE),
    # cycle counts: "6 chu kỳ", "chu kỳ 4"; never a bare "chu kỳ", so "chu kỳ tế bào" stays
    re.compile(r"\d+\s?chu kỳ|chu kỳ\s?\d+", re.IGNORECASE),
    # schedules: "mỗi 3 tuần" (every 3 weeks), "ngày 1, 8" (days 1 and 8)
    re.compile(r"\bmỗi\s+\d+\s+tuần\b", re.IGNORECASE),
    re.compile(r"\bngày\s?\d+(?:\s?,\s?\d+)+", re.IGNORECASE),
)

#: Every layer-2 dose pattern, EN first.
DOSE_PATTERNS: tuple[re.Pattern[str], ...] = EN_DOSE_PATTERNS + VI_DOSE_PATTERNS

# --------------------------------------------------------------------------- drug list
#: NSCLC targeted, immunotherapy and chemotherapy names (lower case).  A block naming
#: :data:`DRUG_LIST_MIN_DISTINCT` or more distinct names is a regimen list and is dropped,
#: even when it is biomarker prose (RESEARCH Pitfall 8: dosage safety wins).
DRUG_LEXICON: frozenset[str] = frozenset(
    {
        # targeted therapy
        "osimertinib",
        "gefitinib",
        "erlotinib",
        "afatinib",
        "dacomitinib",
        "mobocertinib",
        "lazertinib",
        "amivantamab",
        "alectinib",
        "brigatinib",
        "lorlatinib",
        "crizotinib",
        "ceritinib",
        "ensartinib",
        "entrectinib",
        "repotrectinib",
        "larotrectinib",
        "capmatinib",
        "tepotinib",
        "selpercatinib",
        "pralsetinib",
        "dabrafenib",
        "trametinib",
        "sotorasib",
        "adagrasib",
        # immunotherapy
        "pembrolizumab",
        "nivolumab",
        "atezolizumab",
        "durvalumab",
        "cemiplimab",
        "tislelizumab",
        "ipilimumab",
        "tremelimumab",
        # chemotherapy and anti-angiogenic / anti-EGFR antibodies
        "cisplatin",
        "carboplatin",
        "pemetrexed",
        "docetaxel",
        "paclitaxel",
        "nab-paclitaxel",
        "gemcitabine",
        "vinorelbine",
        "etoposide",
        "bevacizumab",
        "ramucirumab",
        "necitumumab",
    }
)

#: Distinct :data:`DRUG_LEXICON` names that make a block a drug-regimen list (D-24).
DRUG_LIST_MIN_DISTINCT = 3

#: Whole-word, case-insensitive alternation over :data:`DRUG_LEXICON`; longest names first,
#: so ``nab-paclitaxel`` is one hit, not also ``paclitaxel``.
_DRUG_NAME = re.compile(
    r"(?<!\w)(?:"
    + "|".join(re.escape(name) for name in sorted(DRUG_LEXICON, key=lambda n: (-len(n), n)))
    + r")(?!\w)",
    re.IGNORECASE,
)

# --------------------------------------------------------------------------- whitelist
#: Spans blanked before the dose patterns run (D-24 whitelist), case-sensitive as written.
WHITELIST_PATTERNS: tuple[re.Pattern[str], ...] = (
    # radiation exposure of imaging: "5 mSv"
    re.compile(r"\b\d+(?:[.,]\d+)?\s?mSv\b"),
    # PD-L1 / TPS percentages: "PD-L1 ≥50%", "TPS 1%"
    re.compile(r"\d+\s?%"),
    # biopsy needle gauges 14-27: "22G needle", "18-gauge"
    re.compile(r"\b(?:1[4-9]|2[0-7])\s?-?\s?(?:G|gauge)\b"),
)


# --------------------------------------------------------------------------- scan
class DosageHit(NamedTuple):
    """One layer-2 hit: ``kind`` is ``dosage_pattern`` or ``drug_list``; ``matched`` ≤ 40 chars."""

    kind: str
    matched: str


def _blank(text: str, patterns: tuple[re.Pattern[str], ...]) -> str:
    """Replace every span of *patterns* in *text* with as many spaces (offsets are kept)."""
    for pattern in patterns:
        text = pattern.sub(lambda match: " " * len(match.group(0)), text)
    return text


def _excerpt(s: str) -> str:
    return s.strip()[:MATCHED_MAX_CHARS]


def _drug_names(text: str) -> list[str]:
    """The distinct :data:`DRUG_LEXICON` names in *text*, lower case, in order of first use."""
    names: dict[str, None] = {}
    for match in _DRUG_NAME.finditer(text):
        names.setdefault(match.group(0).lower(), None)
    return list(names)


def scan_dosage(text: str) -> DosageHit | None:
    """The first layer-2 hit in *text*, or None when the block may be kept.

    Runs on ``clean_text(text)`` with the whitelist spans blanked.  The dose patterns
    (:data:`DOSE_PATTERNS`) are tried in order and the first one that matches wins; then a
    block naming ≥ :data:`DRUG_LIST_MIN_DISTINCT` distinct drugs is a ``drug_list`` hit whose
    ``matched`` is the names joined with ``", "``.
    """
    screened = _blank(clean_text(text), WHITELIST_PATTERNS)
    for pattern in DOSE_PATTERNS:
        match = pattern.search(screened)
        if match is not None:
            return DosageHit("dosage_pattern", _excerpt(match.group(0)))
    names = _drug_names(screened)
    if len(names) >= DRUG_LIST_MIN_DISTINCT:
        return DosageHit("drug_list", _excerpt(", ".join(names)))
    return None
