"""Generation metrics on the stub NLI (17-19; D-26, D-29, F-11).

The stub scorer's word-overlap rule exercises plumbing only: every toy value below is computed by hand from that rule
(``entailment`` when every hypothesis word is in the premise, ``contradiction`` when the hypothesis has the token ``not``
and the premise does not, else ``neutral``). Nothing here says anything about real entailment quality.
"""

from __future__ import annotations

import pytest

from wsi_ai.evaluation.generation import (
    MAX_PREMISE_TOKENS,
    build_premise_set,
    cited_support,
    corpus_support,
    pairs_for_unit,
    supported_sentence_rate,
)
from wsi_ai.evaluation.nli import NliCache, StubNliScorer
from wsi_ai.evaluation.units import Unit, sent_id_for

OUT = "out_toy"


def unit(index: int, text: str, *cites: str, section: str = "answer") -> Unit:
    return Unit(sent_id_for(OUT, section, index, text), section, index, text, tuple(cites))


E1 = "the tumour is a lung adenocarcinoma"
E2 = "screening is not a diagnosis tool"
CHUNKS = {"E1": E1, "E2": E2}


def test_supported_sentence_rate_maps_cited_and_corpus() -> None:
    units = [
        unit(0, "lung adenocarcinoma", "E1", "M1"),  # E1 entails it; M1 is not a premise
        unit(1, "tumour screening", "E1"),  # E1 alone lacks "screening"; no P(item) member has both
        unit(2, "tumour screening is diagnosis", "E1", "E2"),  # only E1+E2 together hold every word
        unit(3, "lung", ),  # uncited, but P(item) holds E1
        unit(4, "tumour"),  # uncited, but P(item) holds E1
    ]
    premise_set = build_premise_set([("chk_1", E1), ("chk_2", E2)], {"chk_gold": "an unrelated sentence"})
    scorer = StubNliScorer()
    got = supported_sentence_rate(units, condition="R1", chunks=CHUNKS, premise_set=premise_set, scorer=scorer)
    assert got.condition == "R1"
    # cited: units 0 (single) and 2 (concatenation) are supported -> 2/5
    assert got.cited.value == pytest.approx(2 / 5) and got.cited.reason is None
    assert got.cited.rate.n_items == 5 and got.cited.rate.n_positive == 2
    assert got.cited.rate.detail["uncited"] == 2
    assert [got.cited.per_unit[u.sent_id] for u in units] == [True, False, True, False, False]
    # corpus: units 0, 3, 4 have a single P(item) member that entails them -> 3/5 (unit 2 needs the concatenation)
    assert got.corpus.value == pytest.approx(3 / 5)
    assert [got.corpus.per_unit[u.sent_id] for u in units] == [True, False, False, True, True]
    # M1 never reaches the scorer as a premise
    assert all("M1" not in premise for call in scorer.calls for premise, _ in call)

    # R0 cites nothing: the cited metric is not applicable, the corpus metric is the same computation
    r0 = supported_sentence_rate(units, condition="R0", chunks={}, premise_set=premise_set, scorer=scorer)
    assert r0.cited.value is None and r0.cited.reason == "r0_no_citations"
    assert r0.corpus.value == pytest.approx(3 / 5)
    value, reason = r0.cited
    assert (value, reason) == (None, "r0_no_citations")


def test_pairs_for_unit_builds_the_d29_pairs() -> None:
    u = unit(0, "tumour screening is diagnosis", "E1", "E2", "M1", "E7")
    premise_set = build_premise_set([("chk_1", E1)])
    built = pairs_for_unit(u, CHUNKS, premise_set)
    hypothesis = u.text
    assert built.cited_keys == ("E1", "E2") and built.unresolved_keys == ("E7",)
    assert [pair for _, pair in built.singles] == [(E1, hypothesis), (E2, hypothesis)]
    assert built.full.pair == (E1 + "\n\n" + E2, hypothesis) and not built.full.overflow
    assert [(key, s.members) for key, s in built.leave_one_out] == [("E1", ("E2",)), ("E2", ("E1",))]
    assert built.corpus == ((E1, hypothesis),)
    assert (E1, hypothesis) in built.pairs() and len(built.pairs()) == len(set(built.pairs()))
    # no leave-one-out pairs unless ALCE asks for them; one cited chunk has no separate concatenation
    plain = pairs_for_unit(unit(1, "lung", "E1"), CHUNKS, alce=False)
    assert plain.leave_one_out == () and plain.full.pair is None and not plain.full.overflow


def test_concatenation_that_does_not_fit_falls_back_to_single_chunks() -> None:
    big = {"E1": "alpha " * 260, "E2": "beta " * 260}  # each ~390 est. tokens (under 420); together over MAX_PREMISE_TOKENS
    assert MAX_PREMISE_TOKENS == 512
    u = unit(0, "alpha beta", "E1", "E2")
    built = pairs_for_unit(u, big)
    assert built.full.pair is None and built.full.overflow
    result = cited_support([u], big, StubNliScorer())
    assert result.value == 0.0 and result.rate.detail["concat_overflow"] == 1


def test_support_goes_through_the_pair_cache(tmp_path) -> None:
    cache = NliCache(tmp_path / "judgments" / "nli" / "cache.jsonl")
    scorer = StubNliScorer()
    units = [unit(0, "lung adenocarcinoma", "E1"), unit(1, "lung adenocarcinoma", "E1")]
    first = cited_support(units, CHUNKS, scorer, cache=cache)
    second = cited_support(units, CHUNKS, scorer, cache=cache)
    assert first.value == second.value == 1.0
    assert len(scorer.calls) == 1, "the second pass is served from the cache (D-29)"
    assert sum(len(call) for call in scorer.calls) == 1, "duplicate pairs are scored once"


def test_corpus_support_requires_the_frozen_premise_set() -> None:
    with pytest.raises(TypeError):
        corpus_support([unit(0, "lung")], {("chk_1", E1)}, StubNliScorer())  # type: ignore[arg-type]
    empty = corpus_support([unit(0, "lung")], build_premise_set(), StubNliScorer())
    assert empty.value == 0.0 and empty.rate.detail["empty_premise_set"] == 1
