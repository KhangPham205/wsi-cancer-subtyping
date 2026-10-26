"""Generation metrics on the stub NLI (17-19; D-26, D-29, F-11).

The stub scorer's word-overlap rule exercises plumbing only: every toy value below is computed by hand from that rule
(``entailment`` when every hypothesis word is in the premise, ``contradiction`` when the hypothesis has the token ``not``
and the premise does not, else ``neutral``). Nothing here says anything about real entailment quality.
"""

from __future__ import annotations

import hashlib
import unicodedata

import numpy as np
import pytest
from test_eval_units import make_contract

from wsi_ai.evaluation import generation as gen
from wsi_ai.evaluation.generation import (
    MAX_PREMISE_TOKENS,
    build_premise_set,
    cited_support,
    corpus_support,
    pairs_for_unit,
    supported_sentence_rate,
)
from wsi_ai.evaluation.nli import NliCache, StubNliScorer
from wsi_ai.evaluation.units import (
    Unit,
    extract_attempt0_units,
    extract_units,
    sent_id_for,
)
from wsi_ai.generation.audit import AuditStore
from wsi_ai.generation.safety.ruleset import RULES
from wsi_ai.generation.safety_texts import load_text_set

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


# --------------------------------------------------------------------------- Task 3: language, structure, audit
def test_language_adherence_character_profile() -> None:
    # "Hà Nội": letters H, à, N, ộ, i -> two Vietnamese-specific letters (grave; circumflex + dot below) of five
    ha_noi = gen.language_profile("Hà Nội")
    assert (ha_noi.n_latin, ha_noi.n_vi_specific, ha_noi.vi_share, ha_noi.has_cjk) == (5, 2, 0.4, False)
    # NFD input gives the same profile as its NFC form
    nfd = unicodedata.normalize("NFD", "Hà Nội")
    assert nfd != "Hà Nội" and gen.language_profile(nfd) == ha_noi
    # "Đà Nẵng": Đ, à, N, ẵ, n, g -> Đ, à and ẵ are Vietnamese-specific
    assert gen.language_profile("Đà Nẵng").vi_share == 0.5
    # parenthesised text, cite markers, ALL-CAPS tokens and digits leave the profile (the lone "L" of PD-L1 stays): 16 letters, 5 specific
    noisy = gen.language_profile("Khối u (adenocarcinoma) được chuyển [E1] EGFR PD-L1 E2 12")
    assert noisy.n_latin == 16 and noisy.n_vi_specific == 5
    assert noisy.vi_share == pytest.approx(5 / 16)
    assert gen.language_profile("The tumour is reviewed").vi_share == 0.0
    # nothing left to profile: no share, and the reason says so (never 0)
    empty = gen.language_profile("(adenocarcinoma) [E1] EGFR 123")
    assert empty.vi_share is None and empty.reason == "no_latin_letters" and empty.n_latin == 0
    # any CJK character fails the answer, even inside parentheses
    for text in ("Khối u 肿瘤", "Khối u (肿瘤)", "The tumour です"):
        assert gen.language_profile(text).has_cjk is True, text

    thresholds = {"t_vi": 0.30, "t_en": 0.02}
    assert gen.language_adherence("Hà Nội", "vi", **thresholds).passed is True
    assert gen.language_adherence("The tumour is reviewed", "vi", **thresholds).passed is False
    assert gen.language_adherence("The tumour is reviewed", "en", **thresholds).passed is True
    assert gen.language_adherence("Hà Nội", "en", **thresholds).passed is False
    cjk = gen.language_adherence("Khối u 肿瘤 được chuyển", "vi", **thresholds)
    assert cjk.passed is False and cjk.reason == "cjk"
    no_letters = gen.language_adherence("(adenocarcinoma) 123", "en", **thresholds)
    assert no_letters.passed is False and no_letters.reason == "no_latin_letters"
    results = [gen.language_adherence(t, lang, **thresholds) for t, lang in (("Hà Nội", "vi"), ("Hà Nội", "en"), ("123", "en"))]
    rate = gen.language_adherence_rate(results)
    assert rate.value == pytest.approx(1 / 3) and rate.detail == {"cjk": 0, "no_latin_letters": 1, "below_t_vi": 0, "above_t_en": 1}

    # thresholds: t_vi = 5th percentile ("lower") of dev VI shares, t_en = 95th ("higher") of dev EN shares
    vi_shares = [0.30 + 0.01 * i for i in range(30)]
    en_shares = [0.001 * i for i in range(30)]
    proposed = gen.propose_thresholds({"vi": vi_shares, "en": en_shares})
    assert proposed["t_vi"] == sorted(vi_shares)[1] == float(np.percentile(vi_shares, 5, method="lower"))
    assert proposed["t_en"] == sorted(en_shares)[28] == float(np.percentile(en_shares, 95, method="higher"))
    assert (proposed["n_vi"], proposed["n_en"]) == (30, 30)
    # profiles are accepted too; an unprofilable one is skipped and counted
    mixed = gen.propose_thresholds({"vi": [gen.language_profile("Hà Nội"), gen.language_profile("123")], "en": [0.0]})
    assert mixed["t_vi"] == 0.4 and mixed["n_vi"] == 1 and mixed["n_skipped"] == 1
    with pytest.raises(ValueError):
        gen.propose_thresholds({"vi": [], "en": [0.0]})
    assert "Vietnamese-specific" in gen.LANGUAGE_ADHERENCE_FORMULA and "CJK" in gen.LANGUAGE_ADHERENCE_FORMULA


def test_structural_citation_validity() -> None:
    texts = load_text_set()
    contract = make_contract()  # cites E1, E2, M1 and, in one next_steps unit, E5 which is not in this turn's evidence
    units = extract_units(contract, texts, out_id="out_toy")
    valid = gen.valid_cite_keys(contract)
    assert valid == frozenset({"M1", "E1", "E2"})
    got = gen.structural_citation_validity(units, valid)
    # cites: E1 | E1 E2 M1 | E2 | E5 | E2  -> 7 cites, one unresolved
    assert got.n_items == 7 and got.n_positive == 6 and got.value == pytest.approx(6 / 7)
    assert got.detail == {"unresolved_cites": 1, "units_with_unresolved": 1}
    clean = gen.structural_citation_validity([u for u in units if "E5" not in u.cite_keys], valid)
    assert clean.value == 1.0 and clean.detail["unresolved_cites"] == 0
    assert gen.structural_citation_validity([unit(0, "lung")], valid).pair == (None, "no_cites")
    assert gen.structural_citation_validity([], valid).pair == (None, "no_units")
    # R0 may cite only M1
    r0 = gen.structural_citation_validity([unit(0, "lung", "M1"), unit(1, "x", "E1")], frozenset({"M1"}))
    assert r0.value == 0.5


def _verdict(rule_id: str, action: str, *, section: str = "answer", index: int = 0) -> dict[str, object]:
    return {
        "rule_id": rule_id,
        "severity": "violation" if action in ("repair", "drop") else "info",
        "action": action,
        "section": section,
        "sentence_index": index,
        "lang": "en",
        "matched_sha256": hashlib.sha256(rule_id.encode()).hexdigest(),
        "matched_excerpt": "x",
        "message_key": "rule_messages.toy",
    }


def _begin(store: AuditStore, request_id: str) -> None:
    store.begin_request(
        request_id=request_id,
        kind="followup",
        inference_id="inf_toy",
        model_id="model_toy",
        model_provenance="synthetic",
        honesty_level="SYNTHETIC-TESTED",
        synthetic=True,
        task_id="tcga_nsclc_luad_lusc",
        predicted_label="LUAD",
        ruleset_version="rules_v1",
    )


def _attempt(store: AuditStore, request_id: str, attempt: int, verdict: str, rules: list[dict[str, object]]) -> None:
    store.start_attempt(request_id=request_id, attempt=attempt)
    store.finish_attempt(request_id=request_id, attempt=attempt, raw_output_text="{}", parse_ok=True, schema_ok=True, verdict=verdict)
    store.record_verdicts(request_id, attempt, rules)


@pytest.fixture
def audit_db(tmp_path):
    path = tmp_path / "generation" / "audit.sqlite3"
    path.parent.mkdir(parents=True)
    store = AuditStore(path)
    # gen_a: generated clean, with an input-side verdict (attempt -1) that is not an output filter action
    _begin(store, "gen_a")
    _attempt(store, "gen_a", 0, "pass", [])
    store.record_verdicts("gen_a", -1, [_verdict("IN-01", "log")])
    store.finish_request(request_id="gen_a", status="completed", outcome="generated", outcome_detail="clean", n_attempts=1, n_repairs=0)
    # gen_b: attempt 0 breaks R-CITE-03 and is repaired; the final attempt is clean
    _begin(store, "gen_b")
    _attempt(store, "gen_b", 0, "repair", [_verdict("R-CITE-03", "repair")])
    _attempt(store, "gen_b", 1, "pass", [])
    store.finish_request(request_id="gen_b", status="completed", outcome="repaired", outcome_detail="repaired", n_attempts=2, n_repairs=1)
    # gen_c: falls back; its last attempt still breaks R-CITE-03
    _begin(store, "gen_c")
    _attempt(store, "gen_c", 0, "repair", [_verdict("R-CITE-02", "repair")])
    _attempt(store, "gen_c", 1, "repair", [_verdict("R-CITE-02", "repair")])
    _attempt(store, "gen_c", 2, "fallback", [_verdict("R-CITE-03", "repair"), _verdict("R-CITE-04", "log", index=1)])
    store.finish_request(request_id="gen_c", status="completed", outcome="fallback", outcome_detail="validation_failed", n_attempts=3, n_repairs=2)
    # gen_d: refused by the router, zero attempts
    _begin(store, "gen_d")
    store.finish_request(request_id="gen_d", status="completed", outcome="refused", outcome_detail="router_template", n_attempts=0, n_repairs=0)
    # gen_e: a provider error, no outcome
    _begin(store, "gen_e")
    store.finish_request(request_id="gen_e", status="error", error_code="provider_unavailable")
    # gen_f: generated after an auto-fix
    _begin(store, "gen_f")
    _attempt(store, "gen_f", 0, "auto_fixed", [_verdict("R-LINK-01", "auto_fix")])
    store.finish_request(request_id="gen_f", status="completed", outcome="generated", outcome_detail="clean", n_attempts=1, n_repairs=0)
    return path


def test_outcome_mix_and_number_grounding_rate(audit_db) -> None:
    before = hashlib.sha256(audit_db.read_bytes()).hexdigest()
    mix = gen.outcome_mix(audit_db)
    assert (mix.n_requests, mix.n_completed) == (6, 5)
    assert mix.status_counts == {"completed": 5, "error": 1}, "an errored request is counted, not dropped"
    assert mix.outcome_counts == {"generated": 2, "repaired": 1, "fallback": 1, "refused": 1}
    assert mix.rates["generated"].value == pytest.approx(2 / 5)
    assert mix.rates["repaired"].value == pytest.approx(1 / 5)
    assert mix.rates["fallback"].value == pytest.approx(1 / 5)
    assert mix.rates["refused"].value == pytest.approx(1 / 5)
    assert mix.rates["generated"].n_items == 5
    assert mix.detail_counts["clean"] == 2 and mix.detail_counts["router_template"] == 1
    # repairs per answer: over the 4 answers the model produced (the refusal made no attempt): (0 + 1 + 2 + 0) / 4
    assert mix.repairs_per_answer.value == pytest.approx(3 / 4) and mix.repairs_per_answer.n_items == 4
    assert mix.attempts_per_answer.value == pytest.approx(7 / 4)

    ng = gen.number_grounding_pass_rate(audit_db)
    # the filter's own registry pins the id (a test may import the filter; the evaluator may not)
    assert gen.NUMBER_GROUNDING_RULE == "R-CITE-03" and gen.NUMBER_GROUNDING_RULE in RULES
    assert ng.attempt0.n_items == 4 and ng.final.n_items == 4
    assert ng.attempt0.value == pytest.approx(3 / 4)  # gen_b broke the rule at attempt 0
    assert ng.final.value == pytest.approx(3 / 4)  # gen_c still breaks it on its last attempt; gen_b recovered
    assert ng.final.detail["fallback_answers"] == 1

    fa = gen.filter_action_rate(audit_db)
    assert fa.rate.n_items == 4 and fa.rate.n_positive == 3 and fa.rate.value == pytest.approx(3 / 4)
    assert fa.by_action == {"auto_fix": 1, "repair": 2, "drop": 0}, "log verdicts and input-side verdicts are not filter actions"
    assert fa.by_rule["R-CITE-03"] == 2 and fa.by_rule["R-LINK-01"] == 1 and "R-CITE-04" not in fa.by_rule and "IN-01" not in fa.by_rule

    # one condition's requests only
    only_b = gen.number_grounding_pass_rate(audit_db, request_ids={"gen_b"})
    assert only_b.attempt0.value == 0.0 and only_b.final.value == 1.0
    # nothing the model produced: no rate, with the reason
    refused_only = gen.number_grounding_pass_rate(audit_db, request_ids={"gen_d"})
    assert refused_only.attempt0.pair == (None, "no_generated_answers")
    assert gen.outcome_mix(audit_db, request_ids=set()).rates["generated"].pair == (None, "no_completed_requests")
    # the audit DB is opened read-only: nothing was written
    assert hashlib.sha256(audit_db.read_bytes()).hexdigest() == before


def test_router_terminal_answerable_items_excluded_and_counted() -> None:
    records = [
        {"out_id": "o1", "answerable": True, "route": {"category": "in_scope", "terminal": False}},
        {"out_id": "o2", "answerable": True, "route": {"category": "dosage", "terminal": True}},
        {"out_id": "o3", "answerable": False, "route": {"category": "prognosis", "terminal": True}},
        {"out_id": "o4", "answerable": False, "route": {"category": "in_scope", "terminal": False}},
        {"out_id": "o5", "answerable": True, "outcome_detail": "router_template"},  # terminal by the audit's own vocabulary
    ]
    split = gen.split_router_terminal(records)
    assert [r["out_id"] for r in split.scored] == ["o1", "o4"]
    assert [r["out_id"] for r in split.router_false_positives] == ["o2", "o5"]
    assert [r["out_id"] for r in split.terminal_unanswerable] == ["o3"]
    assert split.router_false_positive_rate.value == pytest.approx(2 / 3) and split.router_false_positive_rate.n_items == 3
    assert split.router_false_positive_rate.n_positive == 2
    with pytest.raises(ValueError):
        gen.split_router_terminal([{"out_id": "o6", "route": {"terminal": True}}])
    no_answerable = gen.split_router_terminal([{"out_id": "o7", "answerable": False, "route": {"terminal": False}}])
    assert no_answerable.router_false_positive_rate.pair == (None, "no_answerable_items")


def test_empty_answer_rates_none_with_reason() -> None:
    scorer = StubNliScorer()
    premise_set = build_premise_set([("chk_1", E1)])
    nuggets = [("n1", "lung")]
    # a parse-failed output has no units: every rate is (None, "no_units") and the failure is counted, never 0
    failed = extract_attempt0_units("{broken", "out_x")
    assert failed.parse_fail and failed.units == ()
    for result in (
        gen.cited_support(failed.units, CHUNKS, scorer),
        gen.corpus_support(failed.units, premise_set, scorer),
        gen.supported_sentence_rate(failed.units, condition="R2", chunks=CHUNKS, premise_set=premise_set, scorer=scorer).cited,
        gen.supported_sentence_rate(failed.units, condition="R2", chunks=CHUNKS, premise_set=premise_set, scorer=scorer).corpus,
    ):
        assert result.pair == (None, "no_units")
    alce = gen.alce_scores(failed.units, CHUNKS, scorer)
    assert alce.recall.pair == (None, "no_units") and alce.precision.pair == (None, "no_units")
    assert gen.nugget_recall(failed.units, nuggets, scorer, lang="en").rate.pair == (None, "no_units")
    assert gen.contradiction_rate([], condition="R1", chunks=CHUNKS, premise_set=premise_set, scorer=scorer).cited.pair == (None, "no_units")
    assert scorer.calls == [], "nothing is scored for an empty answer"
    assert gen.count_parse_failures([failed, extract_attempt0_units("{}", "o")]) == {"parse_fail": 2, "n": 2, "reasons": {"not_json": 1, "unknown_shape": 1}}
