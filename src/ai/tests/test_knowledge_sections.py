"""The complete D-23 section-rule engine: matchers, specificity and failure modes (KB-03).

A heading path is compared after :func:`~wsi_ai.text.normalize.clean_text`,
case-sensitively.  A ``path`` rule covers the section and its descendants unless
``self_only``; ``match_prefix`` is a prefix of the ``" > "``-joined path and
``match`` a substring of it.  Specificity is the matched depth, the most
specific rule wins, and an include/exclude tie excludes the block.  A path with
no matching rule raises ``unknown_heading``; an include rule that matched
nothing raises ``rule_unmatched``; an unused exclude rule only warns.
"""

from __future__ import annotations

import pytest

from wsi_ai.knowledge.errors import NormalizationError
from wsi_ai.knowledge.normalizers.sections import (
    RuleUsage,
    decide,
    finish,
    match_depth,
)
from wsi_ai.knowledge.registry import (
    ExcludedSectionRule,
    Licence,
    SectionRule,
    SourceEntry,
)

LABELS = ("LUAD", "LUSC")


def _entry(
    includes: list | None = None,
    excludes: list | None = None,
) -> SourceEntry:
    return SourceEntry(
        source_id="section_probe",
        status="proposed",
        format="markdown",
        acquisition="repo",
        licence=Licence(id="MIT"),
        default_applicable_labels=LABELS,
        sections=tuple(includes or ()),
        excluded_sections=tuple(excludes or ()),
    )


def _include(path=None, topic="overview", **kwargs) -> SectionRule:
    return SectionRule(path=tuple(path) if path is not None else None, topic=topic, **kwargs)


def _exclude(reason="dosage", path=None, **kwargs) -> ExcludedSectionRule:
    return ExcludedSectionRule(
        path=tuple(path) if path is not None else None, reason=reason, **kwargs
    )


def test_path_covers_descendants() -> None:
    entry = _entry(includes=[_include(["A"])])
    assert decide(entry, ["A"]).kind == "include"
    assert decide(entry, ["A", "B"]).kind == "include"
    assert decide(entry, ["A", "B", "C"]).kind == "include"


def test_self_only() -> None:
    entry = _entry(
        includes=[
            _include(["A"], self_only=True, topic="overview"),
            _include(["A", "B"], topic="staging_workup"),
        ]
    )
    assert decide(entry, ["A"]).topic == "overview"
    assert decide(entry, ["A", "B"]).topic == "staging_workup"
    child_only = _entry(includes=[_include(["A"], self_only=True, topic="overview")])
    with pytest.raises(NormalizationError) as exc_info:
        decide(child_only, ["A", "B"])
    assert exc_info.value.reason == "unknown_heading"


def test_match_prefix_and_match_substring() -> None:
    entry = _entry(
        includes=[SectionRule(match_prefix="A", topic="overview")],
        excludes=[ExcludedSectionRule(match_prefix="A > Dosage", reason="dosage")],
    )
    assert decide(entry, ["A", "Background"]).kind == "include"
    decision = decide(entry, ["A", "Dosage"])
    assert decision.kind == "exclude"
    assert decision.reason == "dosage"
    assert match_depth(SectionRule(match_prefix="A", topic="overview"), ["A", "B"]) == 1
    assert (
        match_depth(SectionRule(match_prefix="A > B", topic="overview"), ["A", "B", "C"])
        == 2
    )
    assert match_depth(SectionRule(match="Dosa", topic="overview"), ["A", "Dosage"]) == 2
    assert match_depth(SectionRule(match="Missing", topic="overview"), ["A", "B"]) is None


def test_most_specific_wins() -> None:
    entry = _entry(
        includes=[_include(["A"]), _include(["A", "B"])],
        excludes=[_exclude(path=["A"])],
    )
    assert decide(entry, ["A", "B"]).kind == "include"
    assert decide(entry, ["A", "Other"]).kind == "exclude"
    assert decide(entry, ["A", "B", "C"]).kind == "include"


def test_tie_goes_to_exclude() -> None:
    entry = _entry(includes=[_include(["A"])], excludes=[_exclude(path=["A"])])
    assert decide(entry, ["A"]).kind == "exclude"
    assert decide(entry, ["A", "B"]).kind == "exclude"


def test_unknown_heading_fails() -> None:
    entry = _entry(includes=[_include(["A"], self_only=True, topic="overview")])
    with pytest.raises(NormalizationError) as exc_info:
        decide(entry, ["A", "Unknown"])
    assert exc_info.value.reason == "unknown_heading"
    assert exc_info.value.detail == "A > Unknown"


def test_unmatched_include_fails() -> None:
    entry = _entry(includes=[_include(["A"]), _include(["Ghost"])])
    usage = RuleUsage()
    usage.record(decide(entry, ["A"]))
    with pytest.raises(NormalizationError) as exc_info:
        finish(entry, usage)
    assert exc_info.value.reason == "rule_unmatched"


def test_unmatched_exclude_warns() -> None:
    entry = _entry(includes=[_include(["A"])], excludes=[_exclude(path=["Ghost"])])
    usage = RuleUsage()
    usage.record(decide(entry, ["A"]))
    assert finish(entry, usage) == ["excluded_sections/0 matched no block"]


def test_case_sensitive_after_clean_text() -> None:
    entry = _entry(includes=[_include(["Treatment Options"])])
    # NBSP collapses to a plain space under clean_text, so this matches ...
    assert decide(entry, ["Treatment\u00a0Options"]).kind == "include"
    with pytest.raises(NormalizationError) as exc_info:
        decide(entry, ["treatment options"])
    assert exc_info.value.reason == "unknown_heading"


def test_exclusion_reason_recorded() -> None:
    entry = _entry(
        includes=[_include(["A"])],
        excludes=[
            _exclude(reason="dosage", path=["A", "Dosage"]),
            _exclude(reason="treatment_regimen", path=["A", "Regimen"]),
        ],
    )
    assert decide(entry, ["A", "Dosage"]).reason == "dosage"
    assert decide(entry, ["A", "Regimen"]).reason == "treatment_regimen"
