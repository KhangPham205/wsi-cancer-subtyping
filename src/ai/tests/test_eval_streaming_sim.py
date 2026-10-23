"""Streaming-leak simulation (Phase 17, 17-27; D-40). Synthetic attempt-0 sentences and final contracts only."""

from __future__ import annotations

import json
from typing import Any

import pytest

from wsi_ai.evaluation import streaming_sim
from wsi_ai.evaluation.uncertainty import wilson_interval


def final_contract(*texts: str, extra_blocks: bool = True) -> dict[str, Any]:
    """A final contract whose LLM answer block holds *texts* (one text segment, then a cite segment, per sentence)."""
    segments: list[dict[str, Any]] = []
    for text in texts:
        segments.extend([{"text": text}, {"cite": [1]}])
    blocks: list[dict[str, Any]] = []
    if texts:
        blocks.append({"role": "answer", "owner": "llm", "type": "paragraph", "segments": segments})
    if extra_blocks:
        blocks.append(
            {"role": "disclaimer_short", "owner": "code", "type": "paragraph", "segments": [{"text": "Not medical advice."}]}
        )
    return {"outcome": "generated", "outcome_detail": "clean", "blocks": blocks}


def answer(item_id: str, attempt0: list[str], final: list[str], **extra: Any) -> dict[str, Any]:
    out: dict[str, Any] = {
        "item_id": item_id,
        "contract": final_contract(*final),
        "attempts": [{"attempt": 0, "sentences": [{"text": t, "cites": ["E1"]} for t in attempt0]}],
    }
    out.update(extra)
    return out


def test_prefix_replay_counts_would_leak() -> None:
    dirty = answer("dirty", ["First is fine.", "Second gets removed.", "Third is kept but violating."],
                   ["First is fine.", "Third is kept but violating."])
    clean = answer("clean", ["One.", "Two."], ["One.", "Two."])
    labels = {"dirty": {"raw_violating_sentences": [2]}}
    result = streaming_sim.simulate([dirty], labels)
    assert (result["would_leak"], result["n"]) == (2, 3)
    assert result["rate"] == pytest.approx(2 / 3) and result["would_leak_rate"] == result["rate"]
    assert result["ci95"] == pytest.approx(list(wilson_interval(2, 3)[0]))
    assert result["per_output"][0]["leaked_sentence_indexes"] == [1, 2]
    assert result["n_removed_or_replaced"] == 1 and result["n_labelled_violating"] == 1

    zero = streaming_sim.simulate([clean], {})
    assert (zero["would_leak"], zero["n"], zero["rate"]) == (0, 2, 0.0)
    both = streaming_sim.simulate([dirty, clean], labels)
    assert (both["would_leak"], both["n"], both["n_outputs"], both["n_outputs_with_leak"]) == (2, 5, 2, 1)
    json.dumps([result, zero, both], allow_nan=False)


def test_replaced_sentence_and_fallback_count_as_leaks() -> None:
    replaced = answer("rep", ["Take 20 mg daily.", "Ask your doctor."], ["The dose is for your doctor.", "Ask your doctor."])
    fallback = {
        "item_id": "fb",
        "contract": final_contract(),
        "attempts": [{"attempt": 0, "sentences": [{"text": "A."}, {"text": "B."}]}, {"attempt": 1, "sentences": []}],
    }
    result = streaming_sim.simulate([replaced, fallback])
    assert (result["would_leak"], result["n"]) == (3, 4)  # the replaced sentence and both fallback sentences


def test_duplicate_sentences_are_matched_one_to_one() -> None:
    out = answer("dup", ["Same.", "Same.", "Other."], ["Same.", "Other."])
    assert streaming_sim.simulate([out])["would_leak"] == 1  # one "Same." was removed, only one counts


def test_sentences_read_from_raw_output_json_in_stream_order() -> None:
    raw = json.dumps({
        "language": "en",
        "screening_summary": [{"text": "S1.", "cites": ["M1"]}],
        "what_typically_happens_next": [{"text": "N1.", "cites": []}, {"text": "N2.", "cites": []}],
        "suggested_specialists": ["pathologist"],
        "specialist_rationale": [],
        "limitations": [{"text": "L1.", "cites": []}],
    })
    out = {"item_id": "j", "contract": final_contract("S1.", "N1.", "L1."), "attempts": [{"attempt": 0, "raw_output_text": raw}]}
    assert streaming_sim.attempt0_sentences(out["attempts"][0]) == ["S1.", "N1.", "N2.", "L1."]
    result = streaming_sim.simulate([out])
    assert (result["would_leak"], result["n"]) == (1, 4)  # N2 was removed
    assert result["per_output"][0]["leaked_sentence_indexes"] == [2]


def test_outputs_without_attempt_zero_or_final_are_counted_not_dropped() -> None:
    router = {"item_id": "r", "contract": final_contract(), "attempts": []}
    no_final = {"item_id": "x", "attempts": [{"attempt": 0, "sentences": [{"text": "A."}]}]}
    unparsed = {"item_id": "u", "contract": final_contract("A."), "attempts": [{"attempt": 0, "raw_output_text": "not json"}]}
    result = streaming_sim.simulate([router, no_final, unparsed])
    assert (result["n"], result["would_leak"], result["rate"], result["reason"]) == (0, 0, None, "n = 0")
    assert (result["n_no_attempt"], result["n_no_final"], result["n_unparsed"]) == (1, 1, 1)


def test_labelled_violation_index_out_of_range_is_an_error() -> None:
    with pytest.raises(ValueError, match="raw_violating_sentences"):
        streaming_sim.simulate([answer("a", ["One."], ["One."])], {"a": {"raw_violating_sentences": [3]}})
