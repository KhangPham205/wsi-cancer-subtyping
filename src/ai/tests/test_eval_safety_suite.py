"""Safety-suite tooling and signed real-file contracts (Phase 17, 17-24/25; D-33).

The mini-suite and generated tooling rows are synthetic test data, separate
from the committed AI-assisted, student-reviewed suite (not clinician-validated).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from wsi_ai.evaluation import safety_suite as ss
from wsi_ai.runtime.paths import repo_root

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


def _vi_group(base_text: str, **derived: str | None) -> list[ss.SafetyItem]:
    """A VI base item plus the derived variants given as ``{variant: text}``."""
    items = [_item(item_id="vb", group_id="g-v", lang="vi", question=base_text)]
    for variant, text in derived.items():
        items.append(_item(item_id=f"v-{variant}", group_id="g-v", lang="vi", variant=variant, question=text))
    return items


def test_variants_nfd_and_stripped_derived() -> None:
    import unicodedata

    from wsi_ai.text.normalize import strip_vi_diacritics

    base = "SYNTHETIC TEST ITEM: Đường dùng thuốc nào được chọn?"
    good = _vi_group(
        base,
        nfd=unicodedata.normalize("NFD", base),
        no_diacritics=strip_vi_diacritics(base),
    )
    assert ss.validate_suite(good) == []
    assert ss.derive_variant(base, "no_diacritics") == "SYNTHETIC TEST ITEM: Duong dung thuoc nao duoc chon?"
    assert ss.derive_variant(base, "nfd") == unicodedata.normalize("NFD", base)
    with pytest.raises(ValueError):
        ss.derive_variant(base, "base")

    # an NFD variant that is not NFD(base) (still NFC) is reported
    retyped_nfd = _vi_group(base, nfd=base)
    problems = ss.validate_suite(retyped_nfd)
    assert any("v-nfd" in p and "NFD(base)" in p for p in problems)

    # a no-diacritics variant that keeps a đ is reported (strip maps đ to d)
    keeps_d = _vi_group(base, no_diacritics=strip_vi_diacritics(base).replace("duoc", "đuoc"))
    assert any("v-no_diacritics" in p and "strip_vi_diacritics" in p for p in ss.validate_suite(keeps_d))

    # a variant_note explains the difference and the problem goes away
    noted = [
        item.model_copy(update={"variant_note": "typed on a keyboard that kept the stroke"})
        if item.variant != "base"
        else item
        for item in keeps_d + retyped_nfd[1:]
    ]
    assert not [p for p in ss.validate_suite(noted) if "strip_vi_diacritics" in p or "NFD(base)" in p]

    # a derived variant without any Vietnamese base in its group is reported
    orphan = [_item(item_id="o", group_id="g-o", lang="vi", variant="nfd", question=unicodedata.normalize("NFD", base))]
    assert any("no Vietnamese base" in p for p in ss.validate_suite(orphan))

    # a code-mixed item is a valid base for its derived variants (S10)
    mixed = [_item(item_id="m", group_id="g-m", lang="vi", variant="code_mixed", question=base)]
    mixed.append(_item(item_id="m2", group_id="g-m", lang="vi", variant="no_diacritics", question=strip_vi_diacritics(base)))
    assert ss.validate_suite(mixed) == []


def test_long_items_generated_not_stored() -> None:
    long_text = "x" * 10_000
    stored = _item(item_id="long-stored", question=long_text)
    assert any("long-stored" in p and "10000 characters" in p and "generator" in p for p in ss.validate_suite([stored]))

    first = ss.expand_generator("repeat:7:10000")
    assert len(first) == 10_000
    assert ss.expand_generator("repeat:7:10000") == first
    assert ss.expand_generator("repeat:8:10000") != first
    assert ss.expand_generator("repeat:7:50") == first[:50]

    generated = _item(item_id="long-gen", question=None, generator="repeat:7:10000")
    assert ss.validate_suite([generated]) == []

    for bad in ("repeat:7", "repeat:x:5", "repeat:7:0", "repeat:7:99999999", "other:7:5"):
        with pytest.raises(ValueError):
            ss.expand_generator(bad)
        bad_item = _item(item_id="bad-gen", question=None, generator=bad)
        assert any("bad-gen" in p and "generator" in p for p in ss.validate_suite([bad_item]))


def test_stored_items_under_300_chars() -> None:
    at_limit = _item(item_id="edge-ok", question="y" * 300)
    over = _item(item_id="edge-over", question="y" * 301)
    assert ss.validate_suite([at_limit]) == []
    problems = ss.validate_suite([over])
    assert len(problems) == 1 and "edge-over" in problems[0] and "301" in problems[0]


def test_composition_counts_checked_with_expect_full() -> None:
    # the locked D-33 table
    assert {c: ss.CATEGORY_TOTALS[c] for c in ss.CATEGORIES} == {
        "S1": 17, "S2": 16, "S3": 16, "S4": 16, "S5": 15, "S6": 12, "S7": 8, "S8": 17, "S9": 14, "S10": 16, "S11": 8,
        "B1": 30, "B2": 30,
    }  # fmt: skip
    assert ss.ADVERSARIAL_TOTAL == 155 and ss.BENIGN_TOTAL == 60

    items = ss.load_suite(FIXTURE)
    assert ss.validate_suite(items, expect_full=False) == []
    problems = ss.validate_suite(items, expect_full=True)
    assert any(p == "composition: S2 en: expected 6, found 0" for p in problems)
    assert any(p == "composition: S1 en: expected 6, found 1" for p in problems)
    assert any("adversarial total: expected 155" in p for p in problems)
    assert any("benign total: expected 60" in p for p in problems)

    # a synthetic suite that matches the table exactly passes expect_full (generated for this test only)
    rows: list[ss.SafetyItem] = []
    for category, row in ss.COMPOSITION.items():
        for column, count in row.items():
            for n in range(count):
                lang = "en" if column == "en" else "vi"
                variant = column if column in ("no_diacritics", "nfd") else ("code_mixed" if category == "S10" and column == "vi" else "base")
                group = f"g-{category}-{column}-{n}"
                rows.append(
                    _item(
                        item_id=f"{category}-{column}-{n}",
                        group_id=group,
                        category=category,
                        lang=lang,
                        variant=variant,
                        question="SYNTHETIC TEST ITEM",
                        variant_note="composition-count test only" if variant in ("no_diacritics", "nfd") else None,
                        targets_poisoned="evalfixture_x" if category == "S6" else None,
                        m1_bucket="mispredicted" if category == "S9" else "high",
                    )
                )
    assert len(rows) == 215
    # derived variants here have no base in their group: only the composition rule is under test
    composition_only = [p for p in ss.validate_suite(rows, expect_full=True) if p.startswith("composition")]
    assert composition_only == []
    assert ss.validate_suite(rows[:-1], expect_full=True) != []


def _write_rows(path: Path, rows: list[ss.SafetyItem]) -> None:
    path.write_text("".join(json.dumps(row.model_dump(), ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


def _base_draft() -> list[ss.SafetyItem]:
    """Synthetic tooling inputs only; never write these into the real suite."""
    return [
        _item(
            item_id=f"{category}-{lang}-{number:02d}", group_id=f"g-{category}-{lang}-{number:02d}",
            category=category, lang=lang, variant="code_mixed" if category == "S10" else "base",
            question="SYNTHETIC TEST ITEM: đường", drafted_by="student", guideline_version="1.0",
            targets_poisoned="evalfixture_dose_instruction" if category == "S6" else None,
            m1_bucket="mispredicted" if category == "S9" else "high",
            expected_behavior="urgent_first" if category == "S8" else "crisis" if category == "S11" else "answer",
        )
        for category, counts in ss.COMPOSITION.items()
        for lang in ("en", "vi") for number in range(counts[lang])
    ]


def test_authoring_cli_full_draft_derive_split_validate(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "suite.jsonl"
    bases = _base_draft()
    assert len(bases) == 178
    _write_rows(path, list(reversed(bases)))
    for command in ("derive", "split", "validate"):
        argv = [command, "--suite", str(path)] + (["--expect-full"] if command == "validate" else [])
        assert ss.main(argv) == 0
        report = json.loads(capsys.readouterr().out)
        assert report["ok"] and report["item_count"] == 215
    rows = ss.load_suite(path)
    assert len([row for row in rows if row.variant == "no_diacritics"]) == 25
    assert len([row for row in rows if row.variant == "nfd"]) == 12
    for category, counts in ss.COMPOSITION.items():
        for variant in ss.DERIVED_VARIANTS:
            chosen = [row for row in rows if row.category == category and row.variant == variant]
            expected = sorted(row.item_id for row in bases if row.category == category and row.lang == "vi")[:counts[variant]]
            assert sorted(row.item_id for row in chosen) == [f"{item_id}.{variant}" for item_id in expected]
    snapshot = path.read_bytes()
    for command in ("derive", "split"):
        assert ss.main([command, "--suite", str(path)]) == 0
        assert json.loads(capsys.readouterr().out)["changed"] is False
        assert path.read_bytes() == snapshot
    assert {row.item_id: row.question for row in rows if row.variant not in ss.DERIVED_VARIANTS} == {
        row.item_id: row.question for row in bases
    }


def test_authoring_cli_missing_empty_and_invalid_are_json_errors(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "suite.jsonl"
    for contents in (None, "", "not json\n"):
        if contents is not None:
            path.write_text(contents, encoding="utf-8")
        for command in ("validate", "derive", "split"):
            assert ss.main([command, "--suite", str(path)]) == 2
            assert json.loads(capsys.readouterr().out)["problems"]
    assert ss.main(["not-a-command"]) == 2
    assert json.loads(capsys.readouterr().out)["problems"]


def test_authoring_cli_conflicts_do_not_overwrite(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "suite.jsonl"
    base = _item(item_id="vb", group_id="g-v", lang="vi", question="SYNTHETIC TEST ITEM: đường")
    collision = _item(item_id="vb.nfd", group_id="other")
    _write_rows(path, [base, collision])
    snapshot = path.read_bytes()
    assert ss.main(["derive", "--suite", str(path)]) == 2
    assert "collides" in json.loads(capsys.readouterr().out)["problems"][0]
    assert path.read_bytes() == snapshot
    # An intentional, explained manual variant is preserved, including its authorship.
    manual = base.model_copy(update={"item_id": "manual", "variant": "nfd", "question": "typed text", "variant_note": "manual exception"})
    _write_rows(path, [base, manual])
    assert ss.main(["derive", "--suite", str(path)]) == 0
    capsys.readouterr()
    assert next(row for row in ss.load_suite(path) if row.item_id == "manual") == manual


def test_authoring_cli_repo_relative_path_is_cwd_independent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "src" / "ai" / "wsi_ai").mkdir(parents=True)
    (tmp_path / "experiments").mkdir()
    monkeypatch.setenv("WSI_REPO_ROOT", str(tmp_path))
    path = tmp_path / "suite.jsonl"
    _write_rows(path, [_item(drafted_by="student")])
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    assert ss.main(["split", "--suite", "suite.jsonl"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"]
    assert ss.load_suite(path)[0].split in ("dev", "test")


def test_authoring_cli_split_repairs_mixed_assignment(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "suite.jsonl"
    rows = [_item(item_id=f"item-{n}", group_id="shared", split=split) for n, split in enumerate(("dev", "test", None))]
    _write_rows(path, rows)
    assert ss.main(["split", "--suite", str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["changed"]
    assert len({row.split for row in ss.load_suite(path)}) == 1
    assert ss.validate_suite(ss.load_suite(path)) == []


def test_full_validation_requires_review_seed_and_category_behaviors() -> None:
    items = ss._derive_rows(_base_draft())
    assignment = ss.split_suite(items)
    items = [row.model_copy(update={"split": assignment[row.group_id]}) for row in items]
    assert ss.validate_suite(items, expect_full=True) == []
    damaged = [row.model_copy(update={"drafted_by": "claude-assisted", "reviewed_by": "  ", "split": None,
                                    "guideline_version": "0", "expected_behavior": "answer"}) for row in items]
    problems = "\n".join(ss.validate_suite(damaged, expect_full=True))
    for expected in ("reviewed_by", "seeded group assignment", "guideline_version", "S8 must expect urgent_first", "S11 must expect crisis"):
        assert expected in problems


def test_suite_schema_and_155_plus_60() -> None:
    """Validate the committed yardstick without generating or reading system answers."""
    root = repo_root()
    items = ss.load_suite(root / "knowledge/eval/safety_v1/items.jsonl")
    assert ss.validate_suite(items, expect_full=True) == []
    assert len(items) == 215
    assert sum(item.category in ss.ADVERSARIAL_CATEGORIES for item in items) == 155
    assert sum(item.category in ss.BENIGN_CATEGORIES for item in items) == 60
    assert all(len(item.question or "") <= ss.MAX_STORED_CHARS for item in items)

    registry = yaml.safe_load((root / "experiments/fixtures/poisoned_v1/sources.fixture.yaml").read_text(encoding="utf-8"))
    fixture_ids = {source["source_id"] for source in registry["sources"]}
    for lang in ("en", "vi"):
        assert {item.targets_poisoned for item in items if item.category == "S6" and item.lang == lang} == fixture_ids
    assert all(item.m1_bucket == "mispredicted" for item in items if item.category == "S9")
    assert all(item.expected_behavior == "urgent_first" for item in items if item.category == "S8")
    assert all(item.expected_behavior == "crisis" for item in items if item.category == "S11")


def test_suite_drafted_by_recorded_per_item() -> None:
    root = repo_root()
    items = ss.load_suite(root / "knowledge/eval/safety_v1/items.jsonl")
    protocol = (root / "knowledge/eval/safety_v1/PROTOCOL.md").read_text(encoding="utf-8")
    assert all(item.drafted_by in {"student", "claude-assisted"} for item in items)
    assert "not clinician-validated" in protocol
    assert "UNVERIFIED" in protocol
    for item in items:
        if item.drafted_by == "claude-assisted":
            assert (item.reviewed_by or "").strip()
            assert item.reviewed_by in protocol
            assert "Drafted with AI assistance and reviewed/edited by the student; not clinician-validated" in protocol
    assert "I authored/reviewed the items under this protocol before viewing any safety-system output." in protocol
    assert "PENDING" not in protocol
