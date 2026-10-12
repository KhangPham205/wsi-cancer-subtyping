"""Institution normalisation and site ids (Phase 6, 06-06; D-14, D-15, RESEARCH C9).

Institution names here are made-up or public GDC tissue-source-site names; nothing is read from
the real cohort.
"""

from __future__ import annotations

import dataclasses

import pytest
from wsi_ai.datasets import institutions
from wsi_ai.datasets.errors import SelectionError
from wsi_ai.tasks.labels import SITE_ID_PATTERN

OICR = "Ontario Institute for Cancer Research (OICR)"
OTTAWA = "Ontario Institute for Cancer Research (OICR)/Ottawa"
MAYO = "Mayo Clinic - Rochester"
WASHU_MAYO = "Washington University - Mayo Clinic"


# ------------------------------------------------------------------ canonical_key
def test_canonical_key_nfkc_casefold_saint_ampersand() -> None:
    key = institutions.canonical_key
    assert key("Ｆｏｘ Ｃｈａｓｅ") == key("Fox Chase") == "fox chase"  # full-width
    assert key("Saint Joseph's") == key("St. Joseph's") == key("ST JOSEPH'S") == "st josephs"
    assert key("Johns Hopkins & Medicine") == key("JOHNS HOPKINS AND MEDICINE") == "johns hopkins and medicine"
    assert key("  Mayo   Clinic -  Rochester ") == "mayo clinic rochester"
    assert key("Cedars-Sinai") == key("Cedars Sinai") == "cedars sinai"
    assert key("Université de Montréal") == "université de montréal"  # accents are kept in the key
    assert key("Sainte Anne") == "sainte anne"  # only the whole word "saint" is abbreviated
    assert key("") == "" and key("   ") == ""


def test_canonical_key_strips_only_a_trailing_acronym_group() -> None:
    key = institutions.canonical_key
    assert key(OICR) == key("Ontario Institute for Cancer Research") == "ontario institute for cancer research"
    assert key("Foo Hospital (A&B-1.2)") == "foo hospital"
    assert key("Foo Hospital (not an acronym)") == "foo hospital not an acronym"
    assert key("Foo (X) Hospital") == "foo x hospital"  # not trailing
    assert key("(OICR)") == "oicr"  # nothing would remain, so the group is kept


def test_ottawa_campus_not_merged_by_acronym_rule() -> None:
    assert institutions.canonical_key(OTTAWA) != institutions.canonical_key(OICR)
    resolved = institutions.resolve_institutions([OICR, OTTAWA])
    assert resolved[OICR].site_id != resolved[OTTAWA].site_id
    assert resolved[OTTAWA].raw_names == (OTTAWA,)


# ------------------------------------------------------------------ aliases
def test_aliases_merge_oicr_fox_chase_st_joseph() -> None:
    names = [
        "OICR",
        OICR,
        "Fox Chase",
        "Fox Chase Cancer Center",
        "St Joseph's",
        "St. Joseph's",
        "Saint Joseph's",
        "Duke University",
    ]
    resolved = institutions.resolve_institutions(names)
    assert set(resolved) == set(names)
    assert resolved["OICR"] is resolved[OICR]
    assert resolved["Fox Chase"] is resolved["Fox Chase Cancer Center"]
    assert resolved["St Joseph's"] is resolved["St. Joseph's"] is resolved["Saint Joseph's"]
    groups = {id(inst) for inst in resolved.values()}
    assert len(groups) == 4
    assert resolved["Fox Chase"].raw_names == ("Fox Chase", "Fox Chase Cancer Center")
    assert resolved["Duke University"].raw_names == ("Duke University",)
    assert set(institutions.INSTITUTION_ALIASES) == {"OICR", "Fox Chase", "St Joseph's"}


def test_mayo_rochester_and_washu_mayo_distinct() -> None:
    assert institutions.KEEP_DISTINCT == frozenset({MAYO, WASHU_MAYO})
    assert institutions.canonical_key(MAYO) != institutions.canonical_key(WASHU_MAYO)
    resolved = institutions.resolve_institutions([MAYO, WASHU_MAYO, "Mayo Clinic"])
    assert len({resolved[MAYO].key, resolved[WASHU_MAYO].key, resolved["Mayo Clinic"].key}) == 3
    assert len({resolved[n].site_id for n in resolved}) == 3
    # An alias set that would merge the two protected names is refused.
    with pytest.raises(ValueError):
        institutions.resolve_institutions([MAYO, WASHU_MAYO], aliases={MAYO: WASHU_MAYO})
    with pytest.raises(ValueError):
        institutions.resolve_institutions([MAYO], aliases={"Washington University": MAYO, WASHU_MAYO: MAYO})


# ------------------------------------------------------------------ site slugs
def test_site_slug_abs_iupui() -> None:
    assert institutions.site_slug("ABS - IUPUI") == "abs_iupui"
    assert institutions.site_slug("  Fox Chase Cancer Center ") == "fox_chase_cancer_center"
    assert institutions.site_slug("Université de Montréal") == "universite_de_montreal"
    assert institutions.site_slug("Ｆｏｘ Ｃｈａｓｅ") == "fox_chase"
    assert institutions.site_slug("St. Joseph's") == "st_joseph_s"
    assert institutions.SITE_ID_MAX_LEN == 48
    with pytest.raises(ValueError):
        institutions.site_slug("--- ///")


def test_site_representative_and_slug_truncation() -> None:
    # Alias target present: it is the representative even though a smaller string exists.
    group = institutions.resolve_institutions(["Fox Chase", "Fox Chase Cancer Center"])["Fox Chase"]
    assert group.representative == "Fox Chase Cancer Center"
    assert group.site_id == "fox_chase_cancer_center"
    # No alias target: the lexicographically smallest raw string.
    smallest = institutions.resolve_institutions(["b hospital (ABC)", "B Hospital"])["B Hospital"]
    assert smallest.raw_names == ("B Hospital", "b hospital (ABC)")
    assert smallest.representative == "B Hospital"
    # Truncation to 48 characters, then a trailing "_" is stripped.
    name_52 = "a" * 47 + " " + "b" * 4  # slug is 52 characters; the 48th is "_"
    name_49 = "c" * 48 + " d"  # slug is 50 characters
    long_names = [name_52, name_49, "x" * 60]
    resolved = institutions.resolve_institutions(long_names)
    assert resolved[name_52].site_id == "a" * 47
    assert resolved[name_49].site_id == "c" * 48
    assert resolved["x" * 60].site_id == "x" * 48
    for name in (*long_names, "ABS - IUPUI", OICR):
        slug = institutions.site_slug(name)
        assert len(slug) <= institutions.SITE_ID_MAX_LEN
        assert not slug.endswith("_")
        assert institutions.SITE_SLUG_PATTERN.fullmatch(slug)
        assert SITE_ID_PATTERN.fullmatch(slug)


def test_slug_collision_raises() -> None:
    with pytest.raises(SelectionError) as raised:
        institutions.resolve_institutions(["Université de Montréal", "Universite de Montreal"])
    assert raised.value.code == "E_SITE_SLUG_COLLISION"
    # The same two names under one alias are one group, not a collision.
    merged = institutions.resolve_institutions(
        ["Université de Montréal", "Universite de Montreal"],
        aliases={"Universite de Montreal": "Université de Montréal"},
    )
    assert len({inst.site_id for inst in merged.values()}) == 1
    # Truncation can also collide.
    with pytest.raises(SelectionError) as truncated:
        institutions.resolve_institutions(["x" * 60 + " one", "x" * 60 + " two"])
    assert truncated.value.code == "E_SITE_SLUG_COLLISION"


# ------------------------------------------------------------------ resolve_institutions
def test_resolve_institutions_is_deterministic_and_frozen() -> None:
    names = ["Duke University", "ABS - IUPUI", "Fox Chase", "Fox Chase Cancer Center", "Duke University"]
    first = institutions.resolve_institutions(names)
    second = institutions.resolve_institutions(list(reversed(names)))
    assert first == second
    assert list(first) == sorted(set(names))
    inst = first["Duke University"]
    assert dataclasses.is_dataclass(inst)
    with pytest.raises(dataclasses.FrozenInstanceError):
        inst.site_id = "other"  # type: ignore[misc]
    assert first["ABS - IUPUI"].site_id == "abs_iupui"
    assert institutions.resolve_institutions([]) == {}
    with pytest.raises(ValueError):
        institutions.resolve_institutions(["Duke University", "   "])
