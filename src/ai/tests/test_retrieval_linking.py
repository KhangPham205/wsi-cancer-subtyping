"""Question normalisation plus AliasIndex and link_entities (D-10..D-13, RET-02).

Task 1 covers the defence-in-depth normaliser, the D-12 acceptance pairs, the
p40/p400 boundary, longest-wins, VI NFD/tone variants, the multisyllable-only
stripped fallback and EN+VI same-node linking.  Task 2 adds the XR-14
triple-outcome collision tests and the no-second-normaliser guards below in
this same file.  Nothing here is ever skipped: every test runs on synthetic
fixtures in-process.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from wsi_ai.retrieval import linking
from wsi_ai.retrieval.config import RetrieverConfig
from wsi_ai.retrieval.errors import RequestValidationError
from wsi_ai.retrieval.knowledge_io import load_kg_file
from wsi_ai.retrieval.linking import AliasIndex, link_entities, normalize_question

SYNTHETIC_KG = (
    Path(__file__).resolve().parents[1]
    / "wsi_ai"
    / "retrieval"
    / "testing"
    / "corpus"
    / "kg"
    / "synthetic.kg.yaml"
)


@pytest.fixture(scope="module")
def synthetic_index() -> AliasIndex:
    return AliasIndex.build(load_kg_file(SYNTHETIC_KG))


def _node(node_id: str, node_type: str, en: str, vi: str, aliases_en=(), aliases_vi=()):
    from wsi_ai.knowledge.kg import Node

    return Node(
        id=node_id,
        type=node_type,
        name={"en": en, "vi": vi},
        aliases={"en": list(aliases_en), "vi": list(aliases_vi)},
    )


def _kg(nodes) -> AliasIndex:
    from wsi_ai.knowledge.kg import KnowledgeGraphFile

    graph = KnowledgeGraphFile(
        kg_schema_version="1.0",
        kg_id="linking_probe",
        kg_label="probe",
        ncit_version="26.08e",
        vi_review={"status": "STUDENT_REVIEWED", "reviewer": "T", "reviewed_at": "2026-10-19"},
        nodes=nodes,
        edges=[],
    )
    return AliasIndex.build(graph)


@pytest.fixture(scope="module")
def marker_index() -> AliasIndex:
    return _kg(
        [
            _node(
                "marker:ttf1",
                "IHCMarker",
                "Thyroid transcription factor 1",
                "Dấu ấn TTF-1",
                aliases_en=["TTF-1", "TTF1", "TTF 1"],
            ),
            _node(
                "marker:pdl1",
                "IHCMarker",
                "Programmed death-ligand 1",
                "Dấu ấn PD-L1",
                aliases_en=["PD-L1", "PDL1"],
            ),
            _node(
                "marker:ck56",
                "IHCMarker",
                "Cytokeratin 5/6",
                "Dấu ấn CK5/6",
                aliases_en=["CK5/6", "CK 5/6"],
            ),
        ]
    )


# --------------------------------------------------------------------------- D-11


def test_question_nfc_composes() -> None:
    import unicodedata

    composed = "Sừng hóa panel"
    decomposed = unicodedata.normalize("NFD", composed)
    assert decomposed != composed
    assert normalize_question(decomposed).text == composed


def test_question_strips_invisible_and_collapses() -> None:
    raw = "  TTF-1\u200b\u200e  \n\t positive\u00a0\u00a0result  "
    assert normalize_question(raw).text == "TTF-1 positive result"


def test_question_caps_at_max_chars() -> None:
    long_text = "TTF-1 " * 500
    capped = normalize_question(long_text, max_chars=1000)
    assert len(capped.text) == 1000
    assert capped.question_sha256 == hashlib.sha256(capped.text.encode("utf-8")).hexdigest()
    defaulted = normalize_question(long_text)
    assert len(defaulted.text) == RetrieverConfig.question_max_chars


def test_question_empty_rejected() -> None:
    for raw in ("", "   ", "\u200b \n\t "):
        with pytest.raises(RequestValidationError) as exc_info:
            normalize_question(raw)
        assert exc_info.value.error_code == "invalid_request"


def test_question_sha256_deterministic() -> None:
    first = normalize_question("PD-L1 testing")
    second = normalize_question("PD-L1  testing")
    assert first.text == second.text == "PD-L1 testing"
    assert first.question_sha256 == second.question_sha256
    assert first.question_sha256 == hashlib.sha256(b"PD-L1 testing").hexdigest()


def test_question_cap_matches_retriever_config() -> None:
    assert RetrieverConfig.question_max_chars == 1000


# --------------------------------------------------------------------------- D-12 pairs


def test_marker_token_variants_link_same_node(marker_index: AliasIndex) -> None:
    for surface in ("TTF-1", "TTF1", "TTF 1"):
        hits = link_entities(f"{surface} positive", marker_index)
        assert [(hit.node_id, hit.matched_key) for hit in hits] == [
            ("marker:ttf1", "ttf1")
        ]
    for surface in ("PD-L1", "PDL1"):
        hits = link_entities(f"{surface} ordered", marker_index)
        assert [(hit.node_id, hit.matched_key) for hit in hits] == [
            ("marker:pdl1", "pdl1")
        ]
    for surface in ("CK5/6", "CK 5/6"):
        hits = link_entities(f"{surface} stain", marker_index)
        assert [(hit.node_id, hit.matched_key) for hit in hits] == [
            ("marker:ck56", "ck56")
        ]


def test_word_boundary_p40_not_p400() -> None:
    from wsi_ai.text.normalize import alias_key

    assert alias_key("p40") == "p40"
    assert alias_key("p400") == "p400"
    index = _kg(
        [
            _node("marker:p40", "IHCMarker", "p40 protein", "Protein p40", aliases_en=["p40"]),
            _node(
                "marker:p400",
                "IHCMarker",
                "p400 protein",
                "Protein p400",
                aliases_en=["p400"],
            ),
        ]
    )
    assert [hit.node_id for hit in link_entities("p40 staining", index)] == ["marker:p40"]
    assert [hit.node_id for hit in link_entities("p400 assay", index)] == ["marker:p400"]
    assert [hit.node_id for hit in link_entities("p400", index)] == ["marker:p400"]


def test_napsin_a_key_stable() -> None:
    from wsi_ai.text.normalize import alias_key

    assert alias_key("Napsin A") == "napsin a"
    index = _kg(
        [_node("marker:napsin", "IHCMarker", "Napsin-A protein", "Protein Napsin-A",
               aliases_en=["Napsin A"])]
    )
    hits = link_entities("Napsin A positive", index)
    assert [(hit.node_id, hit.matched_key, hit.lang) for hit in hits] == [
        ("marker:napsin", "napsin a", "en")
    ]


def test_longest_match_wins() -> None:
    index = _kg(
        [
            _node("feature:tuyen", "HistologicFeature", "Gland line", "Tuyến"),
            _node("feature:tuyen_phoi", "HistologicFeature", "Lung line", "Tuyến phổi"),
        ]
    )
    hits = link_entities("tuyến phổi", index)
    assert [(hit.node_id, hit.matched_key) for hit in hits] == [
        ("feature:tuyen_phoi", "tuyến phổi")
    ]


def test_vi_nfd_and_tone_variants_link(synthetic_index: AliasIndex) -> None:
    import unicodedata

    new_style = "Sừng hóa"
    old_style = "Sừng hoá"
    nfd_style = unicodedata.normalize("NFD", new_style)
    assert nfd_style != new_style
    for surface in (new_style, old_style, nfd_style):
        hits = link_entities(f"{surface} observed", synthetic_index)
        assert [hit.node_id for hit in hits] == ["feature:keratin"]
        assert hits[0].lang == "vi"
        assert hits[0].via == "exact"


def test_no_diacritics_fallback_only_multisyllable(synthetic_index: AliasIndex) -> None:
    hits = link_entities("ung thu bieu mo tuyen phoi", synthetic_index)
    assert [(hit.node_id, hit.via, hit.lang) for hit in hits] == [
        ("subtype:luad", "stripped", "vi")
    ]
    exact_hits = link_entities("Ung thư biểu mô tuyến phổi", synthetic_index)
    assert [(hit.node_id, hit.via) for hit in exact_hits] == [("subtype:luad", "exact")]
    single = _kg([_node("marker:hoa", "IHCMarker", "Hoa assay", "Xét nghiệm", aliases_vi=["Hóa"])])
    assert link_entities("hoa", single) == []
    assert [hit.node_id for hit in link_entities("hóa", single)] == ["marker:hoa"]


def test_en_and_vi_aliases_same_node(synthetic_index: AliasIndex) -> None:
    assert [hit.node_id for hit in link_entities("TTF-1", synthetic_index)] == [
        "marker:ttf1"
    ]
    hits = link_entities("Dấu ấn TTF-1", synthetic_index)
    assert [hit.node_id for hit in hits] == ["marker:ttf1"]
    assert hits[0].lang == "vi"


def test_link_output_ordered_one_per_node(synthetic_index: AliasIndex) -> None:
    hits = link_entities("PDL1 then TTF-1 then PDL1 again", synthetic_index)
    assert [hit.node_id for hit in hits] == ["marker:pdl1", "marker:ttf1"]
    assert [hit.start for hit in hits] == sorted(hit.start for hit in hits)
    assert all(hits[pos].start < hits[pos + 1].start for pos in range(len(hits) - 1))


def test_alias_keys_match_kg_compile_normaliser(synthetic_index: AliasIndex) -> None:
    import wsi_ai.text.normalize as text_normalize

    assert linking.alias_key is text_normalize.alias_key
    graph = load_kg_file(SYNTHETIC_KG)
    for node in graph.nodes:
        for text in [node.name.en, *node.aliases.en]:
            key = text_normalize.alias_key(text)
            assert synthetic_index.exact[key].node_id == node.id
        for text in [node.name.vi, *node.aliases.vi]:
            keys = text_normalize.alias_keys(text, "vi")
            assert synthetic_index.exact[keys.exact].node_id == node.id
            if keys.stripped is not None:
                assert synthetic_index.stripped[keys.stripped].node_id == node.id
    assert len(synthetic_index.exact) > 0
    assert len(synthetic_index.stripped) > 0
# ---------------------------------------------------------------------------
# Task 2: XR-14 triple-outcome collisions (D-12, R-48) plus absence guards

COLLISION_FIXTURES = (
    Path(__file__).resolve().parent / "fixtures" / "knowledge" / "alias_collisions"
)
COLLISION_CASES = (
    ("per_language", "kg_alias_collision_per_language"),
    ("cross_language", "kg_alias_collision_cross_language"),
    ("stripped_key", "kg_alias_collision_stripped_key"),
)
VALID_REGISTRY = (
    Path(__file__).resolve().parent / "fixtures" / "knowledge" / "registries" / "valid"
)


@pytest.fixture(scope="module")
def collision_registry(tmp_path_factory: pytest.TempPathFactory):
    import shutil

    from wsi_ai.knowledge.registry import load_registry

    root = tmp_path_factory.mktemp("registry") / "knowledge"
    shutil.copytree(VALID_REGISTRY, root)
    return load_registry(root)


@pytest.fixture(scope="module")
def built_index(tmp_path_factory: pytest.TempPathFactory):
    from wsi_ai.knowledge.testing.synthetic import build_synthetic_index

    return build_synthetic_index(tmp_path_factory.mktemp("kb"))


@pytest.mark.parametrize("fixture_name,case_id", COLLISION_CASES)
def test_alias_collision_same_outcome_compile_open_link(
    fixture_name: str,
    case_id: str,
    collision_registry,
    built_index,
    tmp_path: Path,
) -> None:
    """XR-14: compile, open and linking fail identically on every fixture kind."""
    from wsi_ai.knowledge.errors import (
        IndexIncompatibleError as KnowledgeIndexIncompatibleError,
    )
    from wsi_ai.knowledge.kg import load_kg_file, validate_kg
    from wsi_ai.knowledge.testing.index_corruptions import apply_index_corruption
    from wsi_ai.retrieval.errors import (
        IndexIncompatibleError as RetrievalIndexIncompatibleError,
    )
    from wsi_ai.retrieval.knowledge_io import open_verified_index

    assert RetrievalIndexIncompatibleError is KnowledgeIndexIncompatibleError

    path = COLLISION_FIXTURES / f"{fixture_name}.kg.yaml"
    graph = load_kg_file(path)
    assert {issue.code for issue in validate_kg(graph, collision_registry)} == {
        "alias_collision"
    }

    # Open leg: through Phase 11's public opener, the exact check the 12-05
    # wrapper will delegate to (the wrapper is still the 12-01 honest
    # placeholder, so the seam carries this leg until 12-05).
    setup = apply_index_corruption(
        built_index, case_id, tmp_root=tmp_path, alias_fixture_dir=COLLISION_FIXTURES
    )
    with pytest.raises(RetrievalIndexIncompatibleError) as exc_info:
        open_verified_index(
            setup.indexes_dir,
            setup.index_id,
            knowledge_dir=setup.knowledge_dir,
            environ=setup.environ,
            embedder=setup.embedder,
        )
    assert type(exc_info.value) is KnowledgeIndexIncompatibleError
    assert exc_info.value.reason == "alias_collision"
    assert exc_info.value.error_code == "index_incompatible"

    with pytest.raises(RetrievalIndexIncompatibleError) as link_exc:
        AliasIndex.build(load_kg_file(path))
    assert type(link_exc.value) is KnowledgeIndexIncompatibleError
    assert link_exc.value.reason == "alias_collision"
    assert link_exc.value.error_code == "index_incompatible"


def test_phase11_build_rejects_alias_collisions(collision_registry) -> None:
    """Consumer acceptance: Phase 11's compile entry refuses all three fixtures."""
    from wsi_ai.knowledge.errors import KgValidationError
    from wsi_ai.knowledge.kg import compile_kg, load_kg_file

    for fixture_name, _ in COLLISION_CASES:
        graph = load_kg_file(COLLISION_FIXTURES / f"{fixture_name}.kg.yaml")
        with pytest.raises(KgValidationError) as exc_info:
            compile_kg(graph, collision_registry, {}, [])
        assert "alias_collision" in {issue.code for issue in exc_info.value.issues}


def test_no_collision_tolerance_identifier() -> None:
    """No tolerance flag may appear in production code: collisions always fail."""
    root = Path(__file__).resolve().parents[1] / "wsi_ai"
    offenders = [
        str(path)
        for path in sorted(root.rglob("*.py"))
        if "__pycache__" not in path.parts
        and "ambiguous_ok" in path.read_text(encoding="utf-8")
    ]
    assert offenders == []


def test_no_second_alias_implementation() -> None:
    """No second tone table or alias-key implementation under wsi_ai.retrieval."""
    import re

    root = Path(__file__).resolve().parents[1] / "wsi_ai" / "retrieval"
    offenders = []
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        if "TONE" in text:
            offenders.append(f"{path.name}: tone-table identifier")
        for name in (
            "alias_key",
            "alias_keys",
            "stripped_alias_key",
            "canonical_vi_tones",
            "strip_vi_diacritics",
            "syllable_count",
        ):
            if re.search(rf"^def {name}\b", text, flags=re.MULTILINE):
                offenders.append(f"{path.name}: def {name}")
    assert offenders == []
