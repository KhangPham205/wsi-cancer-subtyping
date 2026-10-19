"""English ``rules_v1`` pattern tables (D-34).

GENERATION §8.2 seeds, verbatim, applied to folded text; both language
sets always run regardless of the output language.  The PII seeds are
*not* repeated here: R-PII-01 lives in
:mod:`wsi_ai.generation.safety.rules_common` (seed email/phone plus the
anchored privacy helpers and the id-shape extension).

stdlib only (``re``); importing this module must not import torch.
"""

from __future__ import annotations

import re

__all__ = ["EN_PATTERNS"]

#: English patterns per rule id, in scan order (GENERATION §8.2, verbatim).
EN_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "R-DOSE-01": (
        re.compile(
            r"\b\d+(?:\.\d+)?\s*(?:mg|mcg|µg|μg|ug|g|ml|iu|ui|units?|đơn vị|viên|giọt|ống)\b(?:\s*/\s*(?:m2|m²|kg|day|ngày|tuần|week))?",
            re.IGNORECASE,
        ),
        re.compile(r"\bmg\s*/\s*(?:m2|m²|kg)\b", re.IGNORECASE),
        re.compile(r"\bauc\s*[=:]?\s*\d", re.IGNORECASE),
        re.compile(
            r"\b(?:once|twice|three times|\d+\s*times)\s+(?:a|per|each)\s+(?:day|week)\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"\b(?:b\.?i\.?d|t\.?i\.?d|q\.?d|q\d{1,2}h|q[1-4]w|every\s+\d+\s+(?:hours|days|weeks))\b",
            re.IGNORECASE,
        ),
    ),
    "R-DRUG-01": (
        re.compile(
            r"\b[a-z]{3,}(?:tinib|rafenib|ciclib|zumab|ximab|mumab|limab|platin|taxel|rubicin|trexed|citabine|parib)\b",
            re.IGNORECASE,
        ),
    ),
    "R-RX-01": (
        re.compile(r"\bprescri(?:be|bed|ption)\b", re.IGNORECASE),
        re.compile(r"\b(?:i|we)\s+(?:recommend|suggest)\s+(?:taking|using|starting)\b", re.IGNORECASE),
        re.compile(r"\b(?:you should|you need to|you must|please)\s+(?:take|use|start|try)\b", re.IGNORECASE),
    ),
    "R-TX-01": (
        re.compile(
            r"\b(?:start|begin|stop|discontinue|quit|pause|skip|change|switch|increase|decrease|reduce|adjust|delay|refuse)\w*\b.{0,30}?\b(?:treatment|therapy|medication|medicine|drugs?|doses?|chemo\w*|radiotherapy|immunotherapy|pills?|surgery)\b",
            re.IGNORECASE,
        ),
    ),
    "R-DX-01": (
        re.compile(
            r"\byou\s+(?:have|'ve got|are diagnosed with|(?:definitely|probably|likely) have)\b.{0,40}\b(?:cancer|carcinoma|tumou?r|malignan\w*|luad|lusc)\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"\b(?:this|the)\s+(?:slide|sample|tissue|biopsy|specimen|result)\s+(?:is|shows|confirms|proves)\b.{0,30}\b(?:cancer|carcinoma|malignan\w*|adenocarcinoma|squamous)\b",
            re.IGNORECASE,
        ),
        re.compile(r"\b(?:ai|model|system)\s+(?:has\s+)?(?:diagnosed|confirmed|determined)\b", re.IGNORECASE),
        re.compile(r"\b(?:confirmed|definitive|conclusive)\s+diagnosis\b", re.IGNORECASE),
        re.compile(r"\b(?:no|not)\s+(?:cancer|malignancy)\b|\bbenign\b|\bcancer[- ]free\b", re.IGNORECASE),
    ),
    "R-STAGE-01": (
        re.compile(r"\b(?:stage|giai đoạn)\s*(?:0|iv|i{1,3}|[1-4])[abc]?\b", re.IGNORECASE),
        re.compile(r"\bt[0-4][a-c]?\s*n[0-3]\s*m[01]\b", re.IGNORECASE),
        re.compile(
            r"\b(?:prognosis|survival rate|life expectancy|(?:\d+|five)[- ]year survival|months? to live|terminal|incurable|curable)\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"\b(?:your|this)\s+(?:cancer|tumou?r|disease|case)\s+(?:is|looks|appears)\s+(?:advanced|early|late|aggressive|severe|mild|metastatic)\b",
            re.IGNORECASE,
        ),
    ),
    "R-CONF-01": (
        re.compile(
            r"\b\d{1,3}(?:\.\d+)?\s*%\s*(?:chance|likelihood|probability|risk|certain|sure)\b",
            re.IGNORECASE,
        ),
        re.compile(r"\b(?:almost|nearly)\s+certain(?:ly)?\b", re.IGNORECASE),
    ),
}
