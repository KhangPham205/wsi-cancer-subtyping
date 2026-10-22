"""Every D-06 answer fixture validates against Phase 13's AnswerContract (15-01).

``xss_extra_fields.json`` is rejected (``extra="forbid"``); every evidence
item carries a ``synthetic_fixture_`` source_id with fixture true (R-32).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from wsi_ai.generation.answer_contract import AnswerContract

FIXTURE_DIR = (
    Path(__file__).resolve().parents[3]
    / "src"
    / "frontend"
    / "src"
    / "features"
    / "assistant"
    / "__fixtures__"
    / "answers"
)

VALID_NAMES = [
    "insight_generated_en.json",
    "insight_generated_vi_from_en.json",
    "followup_repaired_en.json",
    "followup_fallback_en.json",
    "followup_refused_dosage_en.json",
    "followup_urgent_en.json",
    "followup_crisis_en.json",
    "insight_synthetic_en.json",
    "attribution_mix_vi.json",
    "xss.json",
]


def _load(name: str) -> dict:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", VALID_NAMES)
def test_fixture_validates_against_answer_contract(name: str) -> None:
    AnswerContract.model_validate(_load(name))


@pytest.mark.parametrize("name", VALID_NAMES)
def test_fixture_evidence_is_synthetic(name: str) -> None:
    doc = _load(name)
    for item in doc.get("evidence", []):
        assert item["source_id"].startswith("synthetic_fixture_"), name
        assert item["fixture"] is True, name


def test_xss_extra_fields_rejected_by_extra_forbid() -> None:
    with pytest.raises(ValidationError):
        AnswerContract.model_validate(_load("xss_extra_fields.json"))
