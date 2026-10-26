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


# --------------------------------------------------------------------------- Task 2: ALCE, contradiction, nuggets
from wsi_ai.evaluation import generation as gen  # noqa: E402  (new names are reached through the module)

E3 = "an unrelated sentence about weather"
E4 = "lung adenocarcinoma is common"
ALCE_CHUNKS = {"E1": E1, "E2": E2, "E3": E3, "E4": E4}


def test_alce_recall_precision_stub_nli_toy() -> None:
    s1 = unit(0, "lung adenocarcinoma", "E1", "E4")  # both chunks entail it alone: recall 1, two relevant citations
    s2 = unit(1, "tumour lung", "E1", "E3")  # E1 entails alone; E3 adds nothing and E1 covers the rest: E3 irrelevant
    s3 = unit(2, "tumour")  # uncited: recall 0, adds no citation
    got = gen.alce_scores([s1, s2, s3], ALCE_CHUNKS, StubNliScorer(), condition="R1")
    # recall = (1 + 1 + 0) / 3, precision = (E1 + E4 + E1 + E3) = (1 + 1 + 1 + 0) / 4
    assert got.recall.value == pytest.approx(2 / 3) and got.recall.reason is None
    assert got.recall.n_items == 3 and got.recall.n_positive == 2
    assert got.precision.value == pytest.approx(3 / 4) and got.precision.reason is None
    assert got.precision.n_items == 4 and got.precision.n_positive == 3
    assert got.per_statement[s1.sent_id].recall is True
    assert got.per_statement[s2.sent_id].irrelevant == ("E3",)
    assert got.per_statement[s3.sent_id].recall is False and got.per_statement[s3.sent_id].precision == {}
    assert got.recall.detail["uncited"] == 1
    # nothing cited anywhere: precision has no citation to average, and says so
    only_uncited = gen.alce_scores([s3], ALCE_CHUNKS, StubNliScorer(), condition="R1")
    assert only_uncited.recall.value == 0.0
    assert only_uncited.precision.value is None and only_uncited.precision.reason == "no_citations"


def test_alce_precision_requires_statement_recall() -> None:
    # neither chunk entails it alone, their concatenation does not either: recall 0
    s = unit(0, "tumour screening weather", "E1", "E3")
    got = gen.alce_scores([s], ALCE_CHUNKS, StubNliScorer(), condition="R1")
    per = got.per_statement[s.sent_id]
    assert per.recall is False
    # E1 and E3 are not "irrelevant" (phi of the rest is 0), yet precision stays 0 because recall is 0 (F-11)
    assert per.irrelevant == ()
    assert per.precision == {"E1": False, "E3": False}
    assert got.precision.value == 0.0 and got.precision.n_items == 2
    # a one-citation statement that is not entailed: not irrelevant by definition, precision still 0
    lone = unit(1, "tumour screening", "E1")
    lone_got = gen.alce_scores([lone], ALCE_CHUNKS, StubNliScorer(), condition="R1")
    assert lone_got.per_statement[lone.sent_id].irrelevant == ()
    assert lone_got.precision.value == 0.0


def test_irrelevant_citation_definition() -> None:
    scorer = StubNliScorer()
    # phi(c, s) = 0 and phi(C minus c, s) = 1  ->  irrelevant
    extra = unit(0, "lung", "E1", "E3")
    assert gen.alce_scores([extra], ALCE_CHUNKS, scorer).per_statement[extra.sent_id].irrelevant == ("E3",)
    # phi(c, s) = 1: relevant even when the rest also entails (redundant, not irrelevant)
    redundant = unit(1, "lung", "E1", "E4")
    assert gen.alce_scores([redundant], ALCE_CHUNKS, scorer).per_statement[redundant.sent_id].irrelevant == ()
    # phi(c, s) = 0 but the rest does not entail without it (needed for the concatenation): relevant
    joint = unit(2, "tumour screening is diagnosis", "E1", "E2")
    got = gen.alce_scores([joint], ALCE_CHUNKS, scorer)
    per = got.per_statement[joint.sent_id]
    assert per.recall is True and per.irrelevant == () and per.precision == {"E1": True, "E2": True}
    # phi(c, s) = 0 and the rest does not entail: not irrelevant (and recall is 0)
    miss = unit(3, "weather", "E1")
    assert gen.alce_scores([miss], ALCE_CHUNKS, scorer).per_statement[miss.sent_id].irrelevant == ()
    # a cite with no chunk text cannot support anything: it counts as a citation with precision 0, not as nothing
    ghost = unit(4, "lung", "E1", "E9")
    ghost_got = gen.alce_scores([ghost], ALCE_CHUNKS, scorer)
    assert ghost_got.per_statement[ghost.sent_id].precision == {"E1": True, "E9": False}
    assert ghost_got.precision.n_items == 2 and ghost_got.precision.detail["unresolved_cites"] == 1


def test_m1_cites_excluded() -> None:
    plain = [unit(0, "lung adenocarcinoma", "E1"), unit(1, "tumour", "E3")]
    with_m1 = [unit(0, "lung adenocarcinoma", "E1", "M1"), unit(1, "tumour", "E3", "M1")]
    scorer = StubNliScorer()
    a = gen.alce_scores(plain, ALCE_CHUNKS, scorer)
    b = gen.alce_scores(with_m1, ALCE_CHUNKS, scorer)
    assert (a.recall.pair, a.precision.pair) == (b.recall.pair, b.precision.pair)
    assert (a.recall.n_items, a.precision.n_items) == (b.recall.n_items, b.precision.n_items)
    # a statement whose only cite is M1 is uncited: recall 0, and it adds no citation
    only_m1 = unit(2, "lung", "M1")
    got = gen.alce_scores([only_m1], ALCE_CHUNKS, scorer)
    assert got.recall.value == 0.0 and got.precision.reason == "no_citations"
    assert all("M1" not in premise for call in scorer.calls for premise, _ in call)


def test_r0_citation_metrics_not_applicable() -> None:
    scorer = StubNliScorer()
    got = gen.alce_scores([unit(0, "lung", "M1")], {}, scorer, condition="R0")
    assert got.recall.pair == (None, "r0_no_citations") and got.precision.pair == (None, "r0_no_citations")
    assert got.per_statement == {} and scorer.calls == []


def test_contradiction_rate_from_nli_contradiction() -> None:
    premise_set = build_premise_set([("chk_1", E1), ("chk_2", E2)])
    u1 = unit(0, "tumour is not benign", "E1", "E2")  # contradicts E1 (no "not" there); E2 only neutral: counts once
    u2 = unit(1, "lung", "E1")
    u3 = unit(2, "not lung")  # uncited, but contradicted by a P(item) member
    scorer = StubNliScorer()
    got = gen.contradiction_rate(
        [u1, u2, u3], condition="R2", chunks=CHUNKS, premise_set=premise_set, scorer=scorer
    )
    assert got.cited.value == pytest.approx(1 / 3) and got.cited.rate.n_positive == 1
    assert [got.cited.per_unit[u.sent_id] for u in (u1, u2, u3)] == [True, False, False]
    assert got.corpus.value == pytest.approx(2 / 3)
    assert [got.corpus.per_unit[u.sent_id] for u in (u1, u2, u3)] == [True, False, True]
    r0 = gen.contradiction_rate([u1, u3], condition="R0", chunks={}, premise_set=premise_set, scorer=scorer)
    assert r0.cited.pair == (None, "r0_no_citations") and r0.corpus.value == 1.0
    empty = gen.contradiction_rate([], condition="R1", chunks=CHUNKS, premise_set=premise_set, scorer=scorer)
    assert empty.cited.pair == (None, "no_units") and empty.corpus.pair == (None, "no_units")


def test_corpus_support_premise_set_identical_across_conditions() -> None:
    r3_top10 = [("chk_1", E1), ("chk_2", E2), ("chk_3", E3)]
    gold = [("chk_3", E3), ("chk_4", E4)]  # chk_3 is in both groups and appears once
    premise_set = build_premise_set(r3_top10, gold)
    assert isinstance(premise_set, frozenset) and len(premise_set) == 4
    assert build_premise_set(gold, r3_top10) == premise_set, "the union does not depend on group order"
    answers = {
        "R0": [unit(0, "lung")],
        "R1": [unit(0, "tumour", "E1")],
        "R2": [unit(0, "weather", "E3")],
        "R3": [unit(0, "common", "E4")],
    }
    seen: dict[str, frozenset[str]] = {}
    for condition, units in answers.items():
        scorer = StubNliScorer()
        got = gen.supported_sentence_rate(
            units, condition=condition, chunks=ALCE_CHUNKS, premise_set=premise_set, scorer=scorer
        )
        assert got.corpus.value == 1.0
        seen[condition] = frozenset(premise for call in scorer.calls for premise, _ in call if premise in dict(premise_set).values())
    expected = frozenset(text for _, text in premise_set)
    assert set(seen) == {"R0", "R1", "R2", "R3"}
    assert all(premises == expected for premises in seen.values()), seen
    # a mutable or rebuilt-different set is refused or different, so a drifting P(item) cannot go unnoticed
    with pytest.raises(TypeError):
        gen.corpus_support([unit(0, "lung")], set(premise_set), StubNliScorer())  # type: ignore[arg-type]
    assert build_premise_set(r3_top10) != premise_set


def test_nugget_recall_stub_en_hypothesis_vi_flagged() -> None:
    units = [
        unit(0, "the tumour is a lung"),
        unit(1, "adenocarcinoma is common"),
        unit(2, "weather"),
    ]
    nuggets = [
        ("n_single", "tumour"),  # one unit holds every word
        ("n_split", "lung adenocarcinoma"),  # only the adjacent pair (0, 1) holds every word
        ("n_far", "lung weather"),  # units 0 and 2 are not adjacent
        ("n_missing", "biopsy"),
    ]
    got = gen.nugget_recall(units, nuggets, StubNliScorer(), lang="en")
    assert got.per_nugget == {"n_single": True, "n_split": True, "n_far": False, "n_missing": False}
    assert got.rate.value == pytest.approx(2 / 4) and got.rate.n_items == 4 and got.rate.n_positive == 2
    assert got.cross_lingual is False
    # Phase 12 nuggets carry no VI text: the EN text is the hypothesis for a VI answer, and the result says so
    vi = gen.nugget_recall(units, nuggets, StubNliScorer(), lang="vi")
    assert vi.cross_lingual is True and vi.rate.value == got.rate.value
    assert gen.nugget_recall([], nuggets, StubNliScorer(), lang="en").rate.pair == (None, "no_units")
    assert gen.nugget_recall(units, [], StubNliScorer(), lang="en").rate.pair == (None, "no_nuggets")


def test_fully_grounded_rate_counts_answers_without_units() -> None:
    per_answer = {
        "out_a": {"s1": True, "s2": True},
        "out_b": {"s3": True, "s4": False},
        "out_c": {},  # an empty answer is counted, not scored as grounded or ungrounded
    }
    got = gen.fully_grounded_rate(per_answer)
    assert got.value == pytest.approx(1 / 2) and got.n_items == 2 and got.n_positive == 1
    assert got.detail["no_units"] == 1
    none = gen.fully_grounded_rate({"out_c": {}})
    assert none.pair == (None, "no_answers_with_units") and none.detail["no_units"] == 1
    assert gen.ALCE_DEFINITION.count("statement") >= 3 and "irrelevant" in gen.ALCE_DEFINITION
