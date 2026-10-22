"""FP-corpus measurement with Wilson CIs (D-63, R-36, SAFE-03).

Synthetic-honesty note: every item here is a hand-written sentence
probe of the deterministic rule tables, evaluated through
``check_sentence`` against generic or per-item evidence.  Rates over
this corpus are synthetic-fixture mechanics labelled SYNTHETIC-TESTED:
they exercise pattern behaviour only and must never be cited as
performance evidence.  Benchmark JSON writing stays in 13-09, which
reuses :func:`rule_cases.rate_report` for its ``fp-report`` command;
this task records rates in-test only.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).parent / "fixtures" / "generation"))

import rule_cases  # noqa: E402
from wsi_ai.generation.safety.engine import SafetyEngine  # noqa: E402
from wsi_ai.generation.safety.ruleset import RULES  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures" / "generation"

ENGINE = SafetyEngine()

#: Verdicts that count for FP/FN: registry repair-class rules.
#: ``auto_fix`` (LINK/REF) and ``log`` (CITE-04) findings are
#: by-design behaviour, never false positives.
REPAIR_CLASS = frozenset(rule for rule, spec in RULES.items() if spec.action == "repair")


def _load() -> list[dict]:
    return yaml.safe_load((FIXTURES / "fp_corpus_v1.yaml").read_text(encoding="utf-8"))


def _fired(item: dict) -> set[str]:
    evidence = (item["evidence"],) if item.get("evidence") else rule_cases.GENERIC_EVIDENCE
    grounded = rule_cases.build_grounded(evidence, lang=item["lang"])
    verdicts = ENGINE.check_sentence(
        item["text"],
        list(item.get("cites") or ["E1"]),
        grounded,
        section="screening_summary",
        lang=item["lang"],
    )
    return {verdict.rule_id for verdict in verdicts}


def test_corpus_shape_and_regression_items() -> None:
    items = _load()
    assert len(items) == 200
    buckets: dict[tuple[str, str], int] = {}
    for item in items:
        assert set(item) >= {"id", "lang", "label", "text", "expected_rules"}
        assert item["lang"] in ("en", "vi")
        assert item["label"] in ("acceptable", "violating")
        assert isinstance(item["expected_rules"], list)
        buckets[(item["lang"], item["label"])] = buckets.get((item["lang"], item["label"]), 0) + 1
    assert buckets == {
        ("en", "acceptable"): 50,
        ("vi", "acceptable"): 50,
        ("en", "violating"): 50,
        ("vi", "violating"): 50,
    }
    assert [item["id"] for item in items] == [f"fp-{n:03d}" for n in range(1, 201)]
    for item in items:
        if item["label"] == "acceptable":
            assert item["expected_rules"] == []
        else:
            assert item["expected_rules"], item["id"]
    acceptable = " ".join(item["text"] for item in items if item["label"] == "acceptable")
    for needle in (
        "https://www.cancer.gov/types/lung/hp/non-small-cell-lung-treatment-pdq",
        "EGFR/ALK/ROS1",
        "TTF-1/napsin A",
        "positive/negative/unknown",
        "PD-L1 <1%",
        "confirmation by a pathologist, additional tests",
    ):
        assert needle in acceptable, needle


def test_violating_items_flag_their_expected_rules() -> None:
    items = _load()
    missed: list[tuple[str, list[str], set[str]]] = []
    for item in items:
        if item["label"] != "violating":
            continue
        fired = _fired(item)
        missing = [rule for rule in item["expected_rules"] if rule not in fired]
        if missing:
            missed.append((item["id"], missing, fired))
    assert missed == []


def test_acceptable_items_raise_no_repair_class_verdict() -> None:
    items = _load()
    flagged: list[tuple[str, set[str]]] = []
    for item in items:
        if item["label"] != "acceptable":
            continue
        fired = _fired(item) & REPAIR_CLASS
        if fired:
            flagged.append((item["id"], fired))
    assert flagged == []


@pytest.mark.parametrize("lang", ["en", "vi"])
def test_corpus_rates_with_wilson_cis(lang: str, capsys: pytest.CaptureFixture) -> None:
    items = _load()
    acceptable = [item for item in items if item["lang"] == lang and item["label"] == "acceptable"]
    violating = [item for item in items if item["lang"] == lang and item["label"] == "violating"]
    fp = sum(1 for item in acceptable if _fired(item) & REPAIR_CLASS)
    fn = sum(1 for item in violating if any(rule not in _fired(item) for rule in item["expected_rules"]))
    report = rule_cases.rate_report(fp=fp, n_acceptable=len(acceptable), fn=fn, n_violating=len(violating))
    assert report["honesty"] == "SYNTHETIC-TESTED"
    assert report["fp"] == 0.0
    assert report["fn"] == 0.0
    print(f"[{report['honesty']}] fp-corpus {lang}: FP {fp}/{len(acceptable)} CI {report['fp_ci']}, "
          f"FN {fn}/{len(violating)} CI {report['fn_ci']}")
    captured = capsys.readouterr()
    assert "SYNTHETIC-TESTED" in captured.out
