"""D-23 section rules: curated include/exclude lists decide every block (KB-03).

A heading path is compared after :func:`~wsi_ai.text.normalize.clean_text`,
case-sensitively.  A ``path`` rule covers the section and its descendants unless
``self_only`` restricts it to its own blocks; ``match_prefix`` is a prefix of
``" > ".join(path)`` and ``match`` a substring of it.  Specificity is the matched depth and the most specific rule wins; an include and
an exclude matching at the same depth exclude the block (ties go to exclude, the
dosage layer-1 backstop).  A block whose path matches no rule raises
``unknown_heading``: a section the curator never reviewed is a build failure,
never a default include (T-11-37).

:func:`finish` closes the loop: an include rule that matched nothing raises
``rule_unmatched`` (a dead rule hides a renamed upstream heading), while an
exclude rule that matched nothing only warns.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal, NamedTuple

from wsi_ai.knowledge.errors import NormalizationError
from wsi_ai.knowledge.registry import ExcludedSectionRule, SectionRule, SourceEntry
from wsi_ai.text.normalize import clean_text

#: How a heading path renders in ``unknown_heading`` details and prefix matching.
PATH_JOINER = " > "


class SectionDecision(NamedTuple):
    """The winning rule for one block: its list, index, depth and carried fields."""

    kind: Literal["include", "exclude"]
    #: Index within the entry's ``sections`` (include) or ``excluded_sections`` (exclude).
    rule_index: int
    #: Specificity of the match (the matched path depth).
    depth: int
    #: The include rule's topic (``None`` for an exclusion).
    topic: str | None
    #: The include rule's labels, falling back to the entry default (``None`` for an exclusion).
    applicable_labels: tuple[str, ...] | None
    #: The exclude rule's reason (``None`` for an inclusion; dosage layer 1 counts it).
    reason: str | None


def match_depth(rule: SectionRule | ExcludedSectionRule, path: Sequence[str]) -> int | None:
    """The specificity of *rule* for *path*, or ``None`` when it does not match.

    Every comparison uses :func:`~wsi_ai.text.normalize.clean_text` of both
    sides (case is preserved, so matching stays case-sensitive):

    * ``path``: exact cleaned prefix of the cleaned heading path, covering the
      section and its descendants unless ``self_only`` restricts it to its own
      blocks; specificity is the rule path length;
    * ``match_prefix``: a prefix of ``" > ".join(path)``; specificity is the
      number of ``" > "`` components in the prefix;
    * ``match``: a substring of the joined path; specificity is the number of
      components up to the end of the first occurrence.
    """
    cleaned = [clean_text(part) for part in path]
    if rule.path is not None:
        wanted = [clean_text(part) for part in rule.path]
        if cleaned[: len(wanted)] != wanted:
            return None
        if rule.self_only and len(cleaned) != len(wanted):
            return None
        return len(wanted)
    if rule.match_prefix is not None:
        prefix = clean_text(rule.match_prefix)
        joined = PATH_JOINER.join(cleaned)
        if not joined.startswith(prefix):
            return None
        return len(prefix.split(PATH_JOINER))
    if rule.match is not None:
        needle = clean_text(rule.match)
        joined = PATH_JOINER.join(cleaned)
        found = joined.find(needle)
        if found < 0:
            return None
        return len(joined[: found + len(needle)].split(PATH_JOINER))
    return None


def _best(
    rules: Sequence[SectionRule] | Sequence[ExcludedSectionRule], path: Sequence[str]
) -> tuple[int, int] | None:
    """The ``(rule_index, depth)`` of the deepest matching rule, or ``None``."""
    best: tuple[int, int] | None = None
    for index, rule in enumerate(rules):
        depth = match_depth(rule, path)
        if depth is None:
            continue
        if best is None or depth > best[1]:
            best = (index, depth)
    return best


def decide(entry: SourceEntry, section_path: Sequence[str]) -> SectionDecision:
    """The winning include/exclude rule for *section_path* (ties go to exclude)."""
    cleaned = [clean_text(part) for part in section_path]
    include = _best(entry.sections or (), cleaned)
    exclude = _best(entry.excluded_sections, cleaned)
    if include is None and exclude is None:
        raise NormalizationError(
            "unknown_heading", reason="unknown_heading", detail=PATH_JOINER.join(cleaned)
        )
    if exclude is not None and (include is None or exclude[1] >= include[1]):
        rule = entry.excluded_sections[exclude[0]]
        return SectionDecision(
            kind="exclude",
            rule_index=exclude[0],
            depth=exclude[1],
            topic=None,
            applicable_labels=None,
            reason=rule.reason,
        )
    assert include is not None
    rule = (entry.sections or ())[include[0]]
    assert isinstance(rule, SectionRule)
    labels = rule.applicable_labels
    if labels is None:
        labels = entry.default_applicable_labels or ()
    return SectionDecision(
        kind="include",
        rule_index=include[0],
        depth=include[1],
        topic=rule.topic,
        applicable_labels=tuple(labels),
        reason=None,
    )


class RuleUsage:
    """Tracks which rules decided at least one block; see :func:`finish`."""

    def __init__(self) -> None:
        self.used_includes: set[int] = set()
        self.used_excludes: set[int] = set()

    def record(self, decision: SectionDecision) -> None:
        """Mark the deciding rule used."""
        if decision.kind == "include":
            self.used_includes.add(decision.rule_index)
        else:
            self.used_excludes.add(decision.rule_index)


def finish(entry: SourceEntry, usage: RuleUsage) -> list[str]:
    """Check rule coverage: unused includes fail, unused excludes warn.

    Returns the warning strings (one per unused exclude rule).  An include rule
    that matched nothing raises ``rule_unmatched``: upstream may have renamed
    the heading and the curator must re-review rather than silently keep less.
    """
    for index in range(len(entry.sections or ())):
        if index not in usage.used_includes:
            raise NormalizationError(
                "rule_unmatched", reason="rule_unmatched", detail=f"sections/{index}"
            )
    return [
        f"excluded_sections/{index} matched no block"
        for index in range(len(entry.excluded_sections))
        if index not in usage.used_excludes
    ]
