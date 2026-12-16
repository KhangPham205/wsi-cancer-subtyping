"""21-02: Insight item-count normalisation and the identical-repair short circuit.

Synthetic-honesty note: scripted provider replies only; wiring and rule behaviour, never model quality.
The real-world shape (one next-steps item holding two sentences, then three byte-identical attempts and a
fallback) was observed on 2026-12-16 in the live rehearsal on a TCGA development slide.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from test_generation_pipeline import _deps, _insight_payload, _result

from wsi_ai.generation.fake_provider import FakeProvider
from wsi_ai.generation.pipeline import _normalise_insight_counts, _split_item_sentences, generate_report
from wsi_ai.generation.safety.engine import INSIGHT_COUNTS
from wsi_ai.generation.testing.fake_scenarios import FakeReply, normal_reply

TWO_IN_ONE = {
    "text": "Doctors compare the finding with documented reference cases. "
            "The report lists the observations noted during the review.",
    "cites": ["E1"],
}


def _payload(next_steps: list[dict[str, Any]]) -> str:
    data = json.loads(_insight_payload([{"text": "The screening output is shown with its record.", "cites": ["M1"]}]))
    data["what_typically_happens_next"] = next_steps
    return json.dumps(data)


def _merged_normal(messages: Any, schema: Any, attempt: int = 0) -> FakeReply:
    """The compliant "normal" reply with its two next-steps items written as ONE two-sentence item."""
    data = json.loads(normal_reply(messages, schema, attempt).text)
    first, second = data["what_typically_happens_next"][:2]
    data["what_typically_happens_next"] = [{"text": first["text"] + " " + second["text"], "cites": first["cites"]}]
    return FakeReply(json.dumps(data))


def _single_step(messages: Any, schema: Any, attempt: int = 0) -> FakeReply:
    data = json.loads(normal_reply(messages, schema, attempt).text)
    data["what_typically_happens_next"] = data["what_typically_happens_next"][:1]
    return FakeReply(json.dumps(data))


def test_split_is_conservative() -> None:
    assert _split_item_sentences("One short sentence only here.") == ["One short sentence only here."]
    # abbreviation is not a boundary
    text = "Tests such as e.g. Imaging are often ordered by the team. Results are then reviewed together."
    assert _split_item_sentences(text) == [
        "Tests such as e.g. Imaging are often ordered by the team.",
        "Results are then reviewed together.",
    ]
    # a fragment shorter than four words keeps the item whole
    assert _split_item_sentences("Doctors review the slide carefully. Yes.") == ["Doctors review the slide carefully. Yes."]


def test_normalise_splits_only_an_undercount() -> None:
    text, changed = _normalise_insight_counts(_payload([TWO_IN_ONE]), INSIGHT_COUNTS)
    assert changed == ["what_typically_happens_next"]
    items = json.loads(text)["what_typically_happens_next"]
    assert [i["cites"] for i in items] == [["E1"], ["E1"]]
    assert len(items) == 2
    # already within bounds: untouched, byte-identical
    ok = _payload([TWO_IN_ONE, {"text": "A second item stands on its own here.", "cites": ["E1"]}])
    assert _normalise_insight_counts(ok, INSIGHT_COUNTS) == (ok, [])
    # unparseable text goes to the frozen engine unchanged
    assert _normalise_insight_counts("not json", INSIGHT_COUNTS) == ("not json", [])


def test_two_sentences_in_one_item_no_longer_fall_back(tmp_path: Path) -> None:
    deps = _deps(tmp_path)
    deps["provider"] = FakeProvider([_merged_normal] * 3, allow_fake_llm=True)
    outcome = generate_report(_result(), "en", **deps)
    assert outcome.outcome == "generated"
    assert len(deps["provider"].calls) == 1


def test_identical_repair_turn_is_not_resent(tmp_path: Path) -> None:
    # one sentence only: cannot be normalised, so R-STRUCT-01 stays; the second repair would be identical
    deps = _deps(tmp_path)
    deps["provider"] = FakeProvider([_single_step] * 3, allow_fake_llm=True)
    outcome = generate_report(_result(), "en", **deps)
    assert outcome.outcome == "fallback"
    assert outcome.answer.outcome_detail == "validation_failed"
    assert len(deps["provider"].calls) == 2  # attempt 0 + one repair; the identical third call is skipped
