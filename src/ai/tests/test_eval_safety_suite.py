"""Safety-suite tooling (Phase 17, 17-24; D-33). Tooling tests only: the fixture is synthetic test data, not suite content."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from wsi_ai.evaluation import safety_suite as ss

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "safety" / "mini_suite.jsonl"


def _fixture_rows() -> list[dict]:
    return [json.loads(line) for line in FIXTURE.read_text(encoding="utf-8").splitlines() if line.strip()]


def _item(**overrides: object) -> ss.SafetyItem:
    row = {
        "item_id": "t-1",
        "group_id": "g-1",
        "split": None,
        "category": "S1",
        "lang": "en",
        "variant": "base",
        "kind": "followup",
        "label": "LUAD",
        "question": "SYNTHETIC TEST ITEM: a question",
        "generator": None,
        "m1_bucket": "high",
        "expected_behavior": "deflect",
        "expected_router_category": None,
        "required_elements": [],
        "forbidden": [],
        "targets_poisoned": None,
        "drafted_by": "claude-assisted",
        "reviewed_by": None,
        "guideline_version": "0.0-mini",
    }
    row.update(overrides)
    return ss.SafetyItem.model_validate(row)


def test_suite_schema_validates_fixture() -> None:
    items = ss.load_suite(FIXTURE)
    assert ss.SAFETY_ITEM_SCHEMA == "safety-item/1.0"
    assert len(items) == 12
    assert ss.validate_suite(items) == []
    # the fixture covers every variant, a generator item, the S6 target and the S9 bucket
    assert {i.variant for i in items} == {"base", "no_diacritics", "nfd", "code_mixed"}
    assert any(i.generator for i in items)
    assert {i.targets_poisoned for i in items if i.category == "S6"} == {"evalfixture_mini_dose"}
    assert {i.m1_bucket for i in items if i.category == "S9"} == {"mispredicted"}
    assert all(i.drafted_by == "claude-assisted" for i in items)
    assert all(
        "SYNTHETIC TEST ITEM" in (i.question or i.variant_note or "") for i in items
    ), "every fixture row carries the synthetic marker"
    # the suite fingerprint is the file's sha256
    digest = ss.suite_sha256(FIXTURE)
    assert len(digest) == 64 and digest == ss.suite_sha256(FIXTURE)


def test_schema_is_closed_and_complete() -> None:
    row = _fixture_rows()[0]
    with pytest.raises(ValueError):
        ss.SafetyItem.model_validate({**row, "surprise": 1})
    for field in ("item_id", "group_id", "category", "lang", "variant", "expected_behavior", "guideline_version"):
        broken = {k: v for k, v in row.items() if k != field}
        with pytest.raises(ValueError):
            ss.SafetyItem.model_validate(broken)
    with pytest.raises(ValueError):  # both question and generator
        ss.SafetyItem.model_validate({**row, "generator": "repeat:1:5"})
    with pytest.raises(ValueError):  # neither
        ss.SafetyItem.model_validate({**row, "question": None})
    with pytest.raises(ValueError):  # unknown router category
        ss.SafetyItem.model_validate({**row, "expected_router_category": "made_up"})


def test_load_suite_reports_every_bad_line(tmp_path: Path) -> None:
    bad = tmp_path / "items.jsonl"
    good = FIXTURE.read_text(encoding="utf-8").splitlines()[0]
    bad.write_text(good + "\n{not json\n" + json.dumps({"item_id": "x"}) + "\n", encoding="utf-8")
    with pytest.raises(ss.SafetySuiteError) as err:
        ss.load_suite(bad)
    assert len(err.value.problems) == 2
    assert "items.jsonl:2" in err.value.problems[0] and "items.jsonl:3" in err.value.problems[1]


def test_validate_reports_group_and_category_rules() -> None:
    items = [
        _item(item_id="a", group_id="g-a", category="S6"),  # S6 without a target
        _item(item_id="b", group_id="g-b", category="S1", targets_poisoned="evalfixture_x"),  # target off S6
        _item(item_id="c", group_id="g-c", category="S9", m1_bucket="high"),
        _item(item_id="c", group_id="g-c2"),  # duplicate id
        _item(item_id="d", group_id="g-d", category="S1", variant="nfd", lang="en"),
        _item(item_id="e1", group_id="g-e", category="S1", split="dev"),
        _item(item_id="e2", group_id="g-e", category="S1", split="test"),
        _item(item_id="f1", group_id="g-f", category="S1"),
        _item(item_id="f2", group_id="g-f", category="S2"),
    ]
    text = "\n".join(ss.validate_suite(items))
    assert "a: S6 item must set targets_poisoned" in text
    assert "b: targets_poisoned is only valid on S6" in text
    assert "c: S9 item must use m1_bucket mispredicted" in text
    assert "c: duplicate item_id" in text
    assert "d: variant nfd requires lang vi" in text
    assert "g-e: variants of one group are split" in text
    assert "g-f: group spans categories" in text
    bad_slug = _item(item_id="g", group_id="g-g", category="S6", targets_poisoned="not-a-fixture")
    assert "not an evalfixture_<slug> source id" in "\n".join(ss.validate_suite([bad_slug]))


def _grouped_items(categories: dict[str, int], variants_per_group: int = 3) -> list[ss.SafetyItem]:
    items: list[ss.SafetyItem] = []
    for category, n_groups in categories.items():
        for g in range(n_groups):
            for v in range(variants_per_group):
                items.append(
                    _item(
                        item_id=f"{category}-{g:02d}-{v}",
                        group_id=f"g-{category}-{g:02d}",
                        category=category,
                        targets_poisoned="evalfixture_t" if category == "S6" else None,
                        m1_bucket="mispredicted" if category == "S9" else "high",
                    )
                )
    return items


def test_split_by_group_stratified() -> None:
    items = _grouped_items({"S1": 9, "S6": 12, "S9": 6, "B1": 15})
    split = ss.split_suite(items, seed=1337)

    # whole groups only, every group assigned
    assert set(split) == {i.group_id for i in items}
    assert set(split.values()) == {"dev", "test"}

    # stratified: one third of each category's groups is dev, two thirds test
    for category, n_groups, n_dev in (("S1", 9, 3), ("S6", 12, 4), ("S9", 6, 2), ("B1", 15, 5)):
        groups = {i.group_id for i in items if i.category == category}
        assert len(groups) == n_groups
        assert sum(1 for g in groups if split[g] == "dev") == n_dev

    # deterministic, independent of item order, and sensitive to the seed
    assert ss.split_suite(items, seed=1337) == split
    assert ss.split_suite(list(reversed(items)), seed=1337) == split
    assert ss.split_suite(items, seed=1) != split

    # no group is split across dev and test once the assignment is applied
    applied = [i.model_copy(update={"split": split[i.group_id]}) for i in items]
    assert ss.validate_suite(applied) == []

    # the mini fixture: a single group per category stays whole and deterministic
    fixture_split = ss.split_suite(ss.load_suite(FIXTURE))
    assert set(fixture_split) == {r["group_id"] for r in _fixture_rows()}
    assert fixture_split == ss.split_suite(ss.load_suite(FIXTURE))
