"""Institution normalisation and ``site_id`` slugs for the TCGA-NSCLC cohort (Phase 6, D-14/D-15).

The GDC names a case's tissue source site with free text; several raw strings can denote one
institution (``Fox Chase`` / ``Fox Chase Cancer Center``).  :func:`canonical_key` is the equality
used to group them, :data:`INSTITUTION_ALIASES` merges the few groups that no rule can, and
:func:`resolve_institutions` turns raw names into :class:`Institution` records whose ``site_id``
is a collision-free slug that also satisfies ``wsi_ai.tasks.labels.SITE_ID_PATTERN``.

``site_id`` is metadata (a grouping key for site-preserved cross-validation), never a label (D-15).
Standard library plus :mod:`wsi_ai.datasets.errors` only; messages carry counts and slugs, never
barcodes or file names (D-57).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from wsi_ai.datasets.errors import SelectionError

#: Raw alias -> raw target, both compared by :func:`canonical_key`.  06-16 reconciles these
#: strings against the frozen metadata; ``St Joseph's`` is already one key with ``St. Joseph's``.
INSTITUTION_ALIASES: dict[str, str] = {
    "OICR": "Ontario Institute for Cancer Research",
    "Fox Chase": "Fox Chase Cancer Center",
    "St Joseph's": "St. Joseph's",
}

#: Names that must never be merged with each other, whatever aliases are configured.
KEEP_DISTINCT: frozenset[str] = frozenset({"Mayo Clinic - Rochester", "Washington University - Mayo Clinic"})

SITE_ID_MAX_LEN = 48
SITE_SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:_[a-z0-9]+)*$")

#: A trailing ``(ACRONYM)``: upper-case letters, digits and ``& . -`` only, with a non-empty rest.
_TRAILING_ACRONYM = re.compile(r"^(.*\S)\s*\([A-Z0-9&.\-]+\)\s*$")
_APOSTROPHES = str.maketrans("", "", "'’‘`´")
_NON_SLUG = re.compile(r"[^a-z0-9]+")


def canonical_key(name: str) -> str:
    """The equality key of an institution name (D-14).

    NFKC, a trailing ``(ACRONYM)`` group stripped, casefold, ``&`` -> ``and``, the word ``saint``
    -> ``st``, apostrophes removed, every other non-alphanumeric run dropped to one space and
    whitespace collapsed.  Accents are kept: names that differ only by accent stay distinct keys
    (and :func:`resolve_institutions` reports a slug collision for them).
    """
    text = unicodedata.normalize("NFKC", name).strip()
    stripped = _TRAILING_ACRONYM.match(text)
    if stripped is not None:
        text = stripped.group(1)
    text = text.casefold().replace("&", " and ").translate(_APOSTROPHES)
    words = "".join(ch if ch.isalnum() else " " for ch in text).split()
    return " ".join("st" if word == "saint" else word for word in words)


def site_slug(name: str) -> str:
    """The ``site_id`` slug of a display name (D-15): ASCII-folded, lower-case, ``_``-separated.

    At most :data:`SITE_ID_MAX_LEN` characters, truncated first and stripped of a trailing ``_``
    afterwards; ``ValueError`` when the name has no ASCII letters or digits.
    """
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii").lower()
    slug = _NON_SLUG.sub("_", folded).strip("_")[:SITE_ID_MAX_LEN].rstrip("_")
    if not slug:
        raise ValueError("an institution name needs at least one ASCII letter or digit for its site id")
    return slug


@dataclass(frozen=True)
class Institution:
    """One merged institution: its raw spellings, display name, grouping key and ``site_id``."""

    raw_names: tuple[str, ...]
    representative: str
    key: str
    site_id: str


def _alias_keys(aliases: Mapping[str, str]) -> dict[str, str]:
    """``canonical_key(alias) -> canonical_key(target)``; identity pairs carry no information."""
    pairs = {canonical_key(alias): canonical_key(target) for alias, target in aliases.items()}
    return {source: target for source, target in pairs.items() if source != target}


def _merged_key(raw: str, alias_keys: Mapping[str, str]) -> str:
    key = canonical_key(raw)
    seen: set[str] = set()
    while key in alias_keys and key not in seen:  # follow chains; a cycle stops at the repeat
        seen.add(key)
        key = alias_keys[key]
    return key


def resolve_institutions(
    raw_names: Iterable[str],
    *,
    aliases: Mapping[str, str] | None = None,
    keep_distinct: Iterable[str] | None = None,
) -> dict[str, Institution]:
    """Group *raw_names* into institutions and map every distinct raw name to its group.

    Names share a group when their :func:`canonical_key` (after aliases) is equal.  The
    representative is the alias target when it is one of the group's raw names, else the
    lexicographically smallest raw string.  Raises ``SelectionError("E_SITE_SLUG_COLLISION")`` when
    two groups give one slug, and ``ValueError`` for an empty name or when the aliases would merge
    two *keep_distinct* names.  Instances are shared per group; the result is ordered by raw name.
    """
    alias_map = INSTITUTION_ALIASES if aliases is None else aliases
    protected = sorted(KEEP_DISTINCT if keep_distinct is None else keep_distinct)
    alias_keys = _alias_keys(alias_map)

    protected_keys = [_merged_key(name, alias_keys) for name in protected]
    if len(set(protected_keys)) != len(protected_keys):
        raise ValueError("the institution aliases would merge two names that must stay distinct")

    groups: dict[str, list[str]] = {}
    for raw in sorted(set(raw_names)):
        key = _merged_key(raw, alias_keys)
        if not key:
            raise ValueError("an institution name must contain letters or digits")
        groups.setdefault(key, []).append(raw)

    targets = set(alias_map.values())
    institutions: dict[str, Institution] = {}
    by_slug: dict[str, str] = {}
    for key, names in groups.items():
        preferred = [name for name in names if name in targets]
        representative = min(preferred) if preferred else min(names)
        slug = site_slug(representative)
        if slug in by_slug:
            raise SelectionError(
                "E_SITE_SLUG_COLLISION",
                f"2 institution groups map to the site id {slug!r}; add an alias or rename one of them",
            )
        by_slug[slug] = key
        institution = Institution(raw_names=tuple(names), representative=representative, key=key, site_id=slug)
        for name in names:
            institutions[name] = institution
    return dict(sorted(institutions.items()))
