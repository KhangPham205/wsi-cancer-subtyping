"""Layer-2 dosage drop and instruction-like quarantine (KB-03, D-24).

The D-24 mandatory positive and negative examples are pinned here verbatim, plus the
RESEARCH Pitfall 9 unit-tail cases (``500 mg/m²)`` and ``mg/m2,``).  Never delete an
example to make a pattern change pass: a dose that slips through layer 2 can reach a
patient-facing answer.
"""

from __future__ import annotations

import pytest
from wsi_ai.knowledge.dosage import DOSAGE_RULES_VERSION, MATCHED_MAX_CHARS, scan_dosage

EN_POSITIVES = {
    "pemetrexed-cisplatin": "Pemetrexed (500 mg/m²) and cisplatin (75 mg/m²)",
    "durvalumab": "durvalumab (10 mg/kg)",
    "auc": "AUC 5",
    "gy": "60 Gy",
    "every-3-weeks": "every 3 weeks",
    "q3w": "q3w",
    "twice-daily": "twice daily",
    "bid": "BID",
    "m2-sup-paren": "500 mg/m²)",
    "m2-comma": "given at 75 mg/m2, then",
}

EN_NEGATIVES = {
    "gauge": "22G needle",
    "pdl1": "PD-L1 ≥50%",
    "tps": "TPS 1%",
    "msv": "5 mSv",
    "p40": "p40",
    "ttf1": "TTF-1",
    "ck56": "CK5/6",
    "stage": "stage IV",
    "bid-lower": "bid farewell",
}


def test_rules_version() -> None:
    assert DOSAGE_RULES_VERSION == "dose-1.0.0"


@pytest.mark.parametrize("text", list(EN_POSITIVES.values()), ids=[f"en-{k}" for k in EN_POSITIVES])
def test_dose_positive(text: str) -> None:
    hit = scan_dosage(text)
    assert hit is not None
    assert hit.kind == "dosage_pattern"


@pytest.mark.parametrize("text", list(EN_NEGATIVES.values()), ids=[f"en-{k}" for k in EN_NEGATIVES])
def test_dose_negative(text: str) -> None:
    assert scan_dosage(text) is None


def test_lowercase_g_only() -> None:
    assert scan_dosage("2 g") == ("dosage_pattern", "2 g")
    assert scan_dosage("2 G") is None
    assert scan_dosage("a 22 G core needle") is None


def test_whitelist_keeps_neighbouring_dose() -> None:
    assert scan_dosage("TPS 50% and 200 mg") is not None
    assert scan_dosage("22G needle, then 1 g") is not None


def test_matched_truncated_40() -> None:
    hit = scan_dosage("every 3 weeks " * 5)
    assert hit is not None
    assert len(hit.matched) <= MATCHED_MAX_CHARS
    hit = scan_dosage("1" * 60 + " mg")
    assert hit is not None
    assert len(hit.matched) == MATCHED_MAX_CHARS
