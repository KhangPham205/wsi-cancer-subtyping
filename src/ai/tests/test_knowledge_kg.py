"""The ``kg-schema/1.0`` models and the D-31 validator (KG-01).

Task 1 tracer: a minimal curated graph loads, validates its structure and
resolves its evidence; the id/prefix/format/domain-range rules reject their
violations.  Tasks 2-3 extend this file with the remaining D-31 rules, the
alias-collision fixtures and the ``validate_kg_tree`` hook.
"""

from __future__ import annotations

import copy
import shutil
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError
from wsi_ai.knowledge import kg
from wsi_ai.knowledge.kg import (
    KnowledgeGraphFile,
    KgIssue,
    load_kg_file,
    validate_kg,
)
from wsi_ai.knowledge.registry import load_registry

VALID_TREE = Path(__file__).parent / "fixtures" / "knowledge" / "registries" / "valid"

QUOTE = (
    "Adenocarcinoma of the lung shows glandular patterns "
    "and mucin production in tissue samples."
)


@pytest.fixture
def registry(tmp_path: Path):
    root = tmp_path / "knowledge"
    shutil.copytree(VALID_TREE, root)
    return load_registry(root)


def _evidence(**over):
    item = {"source_id": "test_nci_page", "quote": QUOTE}
    item.update(over)
    return item


def _edge(edge_id, source, relation, target, **over):
    edge = {
        "id": edge_id,
        "source": source,
        "relation": relation,
        "target": target,
        "evidence": [_evidence()],
        "curated_by": "Test Curator",
        "reviewed_by": "Test Curator",
        "reviewed_at": "2026-10-01",
        "status": "active",
    }
    edge.update(over)
    return edge


def _subtype(node_id, label, en, vi, **over):
    node = {
        "id": node_id,
        "type": "Subtype",
        "name": {"en": en, "vi": vi},
        "aliases": {"en": [], "vi": []},
        "task_labels": {"tcga_nsclc_luad_lusc": label},
    }
    node.update(over)
    return node


def base_kg_dict() -> dict:
    return {
        "kg_schema_version": "1.0",
        "kg_id": "test_corpus",
        "kg_label": "Test graph",
        "ncit_version": "26.08e",
        "vi_review": {
            "status": "STUDENT_REVIEWED",
            "reviewer": "Test Curator",
            "reviewed_at": "2026-10-02",
        },
        "nodes": [
            _subtype(
                "subtype:luad",
                "LUAD",
                "Lung adenocarcinoma",
                "Ung thư biểu mô tuyến phổi",
                aliases={"en": ["Adenocarcinoma of lung"], "vi": []},
            ),
            _subtype(
                "subtype:lusc",
                "LUSC",
                "Lung squamous cell carcinoma",
                "Ung thư biểu mô vảy phổi",
                aliases={"en": ["Squamous carcinoma of lung"], "vi": []},
            ),
            {
                "id": "feature:glandular_growth",
                "type": "HistologicFeature",
                "name": {"en": "Glandular growth pattern", "vi": "Kiểu tăng sinh tuyến"},
                "aliases": {"en": [], "vi": []},
            },
        ],
        "edges": [
            _edge(
                "e:luad.has_feature.glandular_growth",
                "subtype:luad",
                "has_feature",
                "feature:glandular_growth",
            ),
            _edge(
                "e:lusc.has_feature.glandular_growth",
                "subtype:lusc",
                "has_feature",
                "feature:glandular_growth",
            ),
        ],
    }


def _codes(issues) -> set[str]:
    return {issue.code for issue in issues}


def test_minimal_kg_valid(registry):
    graph = KnowledgeGraphFile.model_validate(base_kg_dict())
    assert validate_kg(graph, registry) == []


def test_load_kg_file_roundtrip(registry, tmp_path: Path):
    path = tmp_path / "test.kg.yaml"
    path.write_text(yaml.safe_dump(base_kg_dict(), allow_unicode=True), encoding="utf-8")
    graph = load_kg_file(path)
    assert isinstance(graph, KnowledgeGraphFile)
    assert validate_kg(graph, registry) == []


def test_rule_domain_range(registry):
    data = base_kg_dict()
    data["edges"][0] = _edge(
        "e:glandular_growth.has_feature.luad",
        "feature:glandular_growth",
        "has_feature",
        "subtype:luad",
    )
    graph = KnowledgeGraphFile.model_validate(data)
    assert "domain_range" in _codes(validate_kg(graph, registry))


def test_rule_duplicate_node_id(registry):
    data = base_kg_dict()
    data["nodes"].append(copy.deepcopy(data["nodes"][0]))
    graph = KnowledgeGraphFile.model_validate(data)
    assert "duplicate_node_id" in _codes(validate_kg(graph, registry))


def test_rule_edge_id_format(registry):
    data = base_kg_dict()
    data["edges"][0]["id"] = "not-a-valid-edge-id"
    graph = KnowledgeGraphFile.model_validate(data)
    assert "edge_id_format" in _codes(validate_kg(graph, registry))


def test_rule_node_id_prefix(registry):
    data = base_kg_dict()
    data["nodes"][0]["id"] = "luad"
    data["edges"][0]["source"] = "luad"
    graph = KnowledgeGraphFile.model_validate(data)
    assert "node_id_prefix" in _codes(validate_kg(graph, registry))


def test_kg_issue_ref_aliases_source_id():
    issue = KgIssue("alias_collision", "subtype:a subtype:b", "same_language:pdl1")
    assert issue.ref == "subtype:a subtype:b"
    assert issue.source_id == "subtype:a subtype:b"
    assert tuple(issue) == ("alias_collision", "subtype:a subtype:b", "same_language:pdl1")
    assert kg.ID_PREFIXES["Subtype"] == "subtype:"
    assert kg.RELATIONS["is_a"] == (("Subtype",), ("Subtype",), 1)


def test_kg_issue_ref_aliases_source_id():
    issue = KgIssue("alias_collision", "subtype:a subtype:b", "same_language:pdl1")
    assert issue.ref == "subtype:a subtype:b"
    assert issue.source_id == "subtype:a subtype:b"
    assert tuple(issue) == ("alias_collision", "subtype:a subtype:b", "same_language:pdl1")
    assert kg.ID_PREFIXES["Subtype"] == "subtype:"
    assert kg.RELATIONS["is_a"] == (("Subtype",), ("Subtype",), 1)


# --------------------------------------------------------------------------- Task 2


def test_rule_self_loop(registry):
    data = base_kg_dict()
    data["edges"].append(
        _edge("e:luad.is_a.luad", "subtype:luad", "is_a", "subtype:luad")
    )
    graph = KnowledgeGraphFile.model_validate(data)
    assert "self_loop" in _codes(validate_kg(graph, registry))


def test_rule_duplicate_triple(registry):
    data = base_kg_dict()
    data["edges"].append(copy.deepcopy(data["edges"][0]))
    graph = KnowledgeGraphFile.model_validate(data)
    assert "duplicate_triple" in _codes(validate_kg(graph, registry))


def test_rule_orphan_node(registry):
    data = base_kg_dict()
    data["nodes"].append(
        {
            "id": "marker:ttf1_lone",
            "type": "IHCMarker",
            "name": {"en": "Lone TTF-1 marker", "vi": "Dấu ấn TTF-1 đơn độc"},
            "aliases": {"en": [], "vi": []},
        }
    )
    graph = KnowledgeGraphFile.model_validate(data)
    assert "orphan_node" in _codes(validate_kg(graph, registry))


def _step_node(node_id, en, vi):
    return {
        "id": node_id,
        "type": "CarePathwayStep",
        "name": {"en": en, "vi": vi},
        "aliases": {"en": [], "vi": []},
    }


def test_rule_next_step_cycle(registry):
    data = base_kg_dict()
    data["nodes"].extend(
        [
            _step_node("step:referral_a", "Referral step A", "Bước giới thiệu A"),
            _step_node("step:referral_b", "Referral step B", "Bước giới thiệu B"),
        ]
    )
    data["edges"].extend(
        [
            _edge(
                "e:referral_a.next_step.referral_b",
                "step:referral_a",
                "next_step",
                "step:referral_b",
            ),
            _edge(
                "e:referral_b.next_step.referral_a",
                "step:referral_b",
                "next_step",
                "step:referral_a",
            ),
        ]
    )
    graph = KnowledgeGraphFile.model_validate(data)
    assert "next_step_cycle" in _codes(validate_kg(graph, registry))


def test_next_step_chain_acyclic(registry):
    data = base_kg_dict()
    data["nodes"].extend(
        [
            _step_node("step:referral_a", "Referral step A", "Bước giới thiệu A"),
            _step_node("step:referral_b", "Referral step B", "Bước giới thiệu B"),
        ]
    )
    data["edges"].append(
        _edge(
            "e:referral_a.next_step.referral_b",
            "step:referral_a",
            "next_step",
            "step:referral_b",
        )
    )
    graph = KnowledgeGraphFile.model_validate(data)
    assert validate_kg(graph, registry) == []


def test_rule_task_label_mapping(registry):
    data = base_kg_dict()
    data["nodes"][1]["task_labels"] = {}
    graph = KnowledgeGraphFile.model_validate(data)
    assert "task_label_mapping" in _codes(validate_kg(graph, registry))


def test_rule_unreviewed_active(registry):
    data = base_kg_dict()
    data["edges"][0]["reviewed_by"] = None
    data["edges"][0]["reviewed_at"] = None
    graph = KnowledgeGraphFile.model_validate(data)
    assert "unreviewed_active" in _codes(validate_kg(graph, registry))


def test_rule_ai_reviewer(registry):
    data = base_kg_dict()
    data["edges"][0]["reviewed_by"] = "Claude"
    graph = KnowledgeGraphFile.model_validate(data)
    assert "ai_reviewer" in _codes(validate_kg(graph, registry))


def test_curated_by_may_be_claude_assisted(registry):
    data = base_kg_dict()
    data["edges"][0]["curated_by"] = "claude-assisted"
    graph = KnowledgeGraphFile.model_validate(data)
    assert validate_kg(graph, registry) == []


def test_rule_evidence_source_not_allowed(registry):
    data = base_kg_dict()
    data["edges"][0]["evidence"] = [
        _evidence(source_id="firstparty_test_note", quote=QUOTE)
    ]
    graph = KnowledgeGraphFile.model_validate(data)
    assert "evidence_source_not_allowed" in _codes(validate_kg(graph, registry))


def _copy_tree(tmp_path: Path) -> Path:
    root = tmp_path / "knowledge"
    shutil.copytree(VALID_TREE, root)
    return root


def _rewrite_sources(root: Path, mutate) -> None:
    path = root / "sources.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    mutate(data)
    path.write_text(
        yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )


def _entry_mutator(source_id, mutate):
    def _apply(data) -> None:
        for entry in data["sources"]:
            if entry["source_id"] == source_id:
                mutate(entry)
                return
        raise KeyError(source_id)

    return _apply


def test_evidence_source_variants(tmp_path: Path):
    cases = {
        "quote_in_repo_false": _entry_mutator(
            "test_nci_page",
            lambda e: e["licence"]["permissions"].__setitem__("quote_in_repo", False),
        ),
        "display_not_allowed": _entry_mutator(
            "test_nci_page",
            lambda e: (
                e.__setitem__("display_allowed", False),
                e.__setitem__("display_policy_reason", "Test policy reason."),
            ),
        ),
        "revoked_status": _entry_mutator(
            "test_nci_page", lambda e: e.__setitem__("status", "revoked")
        ),
    }
    for name, mutate in cases.items():
        root = _copy_tree(tmp_path / name)
        _rewrite_sources(root, mutate)
        mutated = load_registry(root)
        graph = KnowledgeGraphFile.model_validate(base_kg_dict())
        assert "evidence_source_not_allowed" in _codes(
            validate_kg(graph, mutated)
        ), name


def test_empty_kg_fails_task_labels(registry):
    data = base_kg_dict()
    data["nodes"] = []
    data["edges"] = []
    graph = KnowledgeGraphFile.model_validate(data)
    assert "task_label_mapping" in _codes(validate_kg(graph, registry))


def test_edge_requires_evidence():
    edge = _edge("e:x.has_feature.y", "subtype:a", "has_feature", "feature:b")
    edge["evidence"] = []
    with pytest.raises(ValidationError):
        kg.Edge.model_validate(edge)


def test_quote_length_code_points():
    ok_20 = "aa bb cc dd ee ff gg"
    assert len(ok_20) == 20
    kg.Evidence.model_validate({"source_id": "test_nci_page", "quote": ok_20})
    ok_300 = " ".join(["ab"] * 99 + ["abc"])
    assert len(ok_300) == 300
    kg.Evidence.model_validate({"source_id": "test_nci_page", "quote": ok_300})
    bad_19 = "aa bb cc dd ee ff g"
    assert len(bad_19) == 19
    with pytest.raises(ValidationError):
        kg.Evidence.model_validate({"source_id": "test_nci_page", "quote": bad_19})
    bad_301 = " ".join(["ab"] * 99 + ["abcd"])
    assert len(bad_301) == 301
    with pytest.raises(ValidationError):
        kg.Evidence.model_validate({"source_id": "test_nci_page", "quote": bad_301})
    with pytest.raises(ValidationError):
        kg.Evidence.model_validate(
            {"source_id": "test_nci_page", "quote": "hoá mô miễn dịch xét nghiệm mô bệnh học"}
        )


def test_quote_min_words():
    with pytest.raises(ValidationError):
        kg.Evidence.model_validate(
            {"source_id": "test_nci_page", "quote": "a" * 20}
        )
    kg.Evidence.model_validate({"source_id": "test_nci_page", "quote": "aaaaa bbbb cccc dddd"})


def _fixture_registry(dest: Path):
    dest.mkdir(parents=True, exist_ok=True)
    root = _copy_tree(dest)

    def _mutate(data) -> None:
        data["labels"] = ["LUAD", "LUSC", "synthetic_a", "synthetic_b"]
        for entry in data["sources"]:
            if entry["source_id"] == "test_pmc_article":
                entry["source_id"] = "synthetic_review_b"
                entry["flags"] = {"synthetic": True}
                entry["licence"]["id"] = "LicenseRef-synthetic-test-fixture"
                entry["review"]["record"] = "reviews/synthetic_review_b.md"

    _rewrite_sources(root, _mutate)
    review = root / "reviews" / "test_pmc_article.md"
    review.rename(root / "reviews" / "synthetic_review_b.md")
    front = (root / "reviews" / "synthetic_review_b.md").read_text(encoding="utf-8")
    front = front.replace("test_pmc_article", "synthetic_review_b").replace(
        "CC-BY-4.0", "LicenseRef-synthetic-test-fixture"
    )
    (root / "reviews" / "synthetic_review_b.md").write_text(front, encoding="utf-8")
    lock_path = root / "sources.lock.yaml"
    lock = yaml.safe_load(lock_path.read_text(encoding="utf-8"))
    lock["pins"]["synthetic_review_b"] = lock["pins"].pop("test_pmc_article")
    lock_path.write_text(
        yaml.safe_dump(lock, sort_keys=True, allow_unicode=True), encoding="utf-8"
    )
    return load_registry(root, allow_fixtures=True)


def _synthetic_nodes() -> list[dict]:
    return [
        {
            "id": "subtype:synthetic_a",
            "type": "Subtype",
            "name": {"en": "Synthetic A", "vi": "Tổng hợp A"},
            "aliases": {"en": [], "vi": []},
            "task_labels": {"synthetic_task": "synthetic_a"},
        },
        {
            "id": "subtype:synthetic_b",
            "type": "Subtype",
            "name": {"en": "Synthetic B", "vi": "Tổng hợp B"},
            "aliases": {"en": [], "vi": []},
            "task_labels": {"synthetic_task": "synthetic_b"},
        },
    ]


def test_fixture_task_labels_allowed_only_with_fixture_registry(tmp_path: Path, registry):
    data = base_kg_dict()
    data["nodes"].extend(_synthetic_nodes())
    graph = KnowledgeGraphFile.model_validate(data)
    assert "task_label_mapping" in _codes(validate_kg(graph, registry))
    fixture = _fixture_registry(tmp_path / "fixture")
    assert validate_kg(graph, fixture) == []


def _bulk_kg(n_extra_subtypes, n_features, n_active_edges, n_retired_edges=0) -> dict:
    data = base_kg_dict()
    nodes = data["nodes"][:2]
    for i in range(n_extra_subtypes):
        nodes.append(
            {
                "id": f"subtype:bulk_{i:03d}",
                "type": "Subtype",
                "name": {"en": f"Bulk subtype {i}", "vi": f"Phân nhóm số {i}"},
                "aliases": {"en": [], "vi": []},
            }
        )
    features = []
    for j in range(n_features):
        fid = f"feature:bulk_{j:03d}"
        features.append(fid)
        nodes.append(
            {
                "id": fid,
                "type": "HistologicFeature",
                "name": {"en": f"Bulk feature {j}", "vi": f"Đặc điểm số {j}"},
                "aliases": {"en": [], "vi": []},
            }
        )
    data["nodes"] = nodes
    subtypes = [node["id"] for node in nodes if node["type"] == "Subtype"]
    edges = []
    for source in subtypes:
        for target in features:
            if len(edges) >= n_active_edges:
                break
            edges.append(
                _edge(
                    f"e:{source.split(':')[1]}.has_feature.{target.split(':')[1]}",
                    source,
                    "has_feature",
                    target,
                )
            )
        if len(edges) >= n_active_edges:
            break
    assert len(edges) == n_active_edges
    for k in range(n_retired_edges):
        retired = copy.deepcopy(edges[k % len(edges)])
        retired["status"] = "retired"
        edges.append(retired)
    data["edges"] = edges
    return data


def test_v1_size_gate(registry):
    small = KnowledgeGraphFile.model_validate(_bulk_kg(37, 0, 0))
    assert "size_out_of_range" in _codes(validate_kg(small, registry, v1_size=True))
    assert validate_kg(small, registry) == []
    few_edges = KnowledgeGraphFile.model_validate(_bulk_kg(38, 2, 79))
    assert "size_out_of_range" in _codes(validate_kg(few_edges, registry, v1_size=True))
    full = KnowledgeGraphFile.model_validate(_bulk_kg(38, 2, 80))
    assert validate_kg(full, registry, v1_size=True) == []
    with_retired = KnowledgeGraphFile.model_validate(_bulk_kg(38, 2, 80, 5))
    assert "size_out_of_range" not in _codes(
        validate_kg(with_retired, registry, v1_size=True)
    )


def test_proposed_edges_rejected_unless_allowed(registry):
    data = base_kg_dict()
    data["edges"].append(
        _edge(
            "e:luad.is_a.lusc",
            "subtype:luad",
            "is_a",
            "subtype:lusc",
            status="proposed",
        )
    )
    graph = KnowledgeGraphFile.model_validate(data)
    assert "proposed_edge" in _codes(validate_kg(graph, registry))
    assert validate_kg(graph, registry, allow_proposed=True) == []


def test_ncit_version_rule(registry):
    for version in ("26.08e", "25.12a"):
        data = base_kg_dict()
        data["ncit_version"] = version
        graph = KnowledgeGraphFile.model_validate(data)
        assert validate_kg(graph, registry) == [], version
    for version in ("bad", "26.08", "26.08E", "2608e"):
        data = base_kg_dict()
        data["ncit_version"] = version
        graph = KnowledgeGraphFile.model_validate(data)
        assert "ncit_version_invalid" in _codes(validate_kg(graph, registry)), version


def test_ambiguous_ok_field_rejected():
    data = base_kg_dict()
    data["nodes"][0]["ambiguous_ok"] = True
    with pytest.raises(ValidationError):
        KnowledgeGraphFile.model_validate(data)
    package = Path(kg.__file__).parent
    hits = [
        path
        for path in sorted(package.rglob("*.py"))
        if "ambiguous_ok" in path.read_text(encoding="utf-8")
    ]
    assert hits == []


# --------------------------------------------------------------------------- Task 3

COLLISION_FIXTURES = (
    Path(__file__).parent / "fixtures" / "knowledge" / "alias_collisions"
)


def _collision_codes(name: str, registry) -> set[str]:
    graph = load_kg_file(COLLISION_FIXTURES / name)
    return _codes(validate_kg(graph, registry))


def test_alias_collision_per_language(registry):
    assert _collision_codes("per_language.kg.yaml", registry) == {"alias_collision"}


def test_alias_collision_cross_language(registry):
    assert _collision_codes("cross_language.kg.yaml", registry) == {"alias_collision"}


def test_alias_collision_stripped_key(registry):
    assert _collision_codes("stripped_key.kg.yaml", registry) == {"alias_collision"}


def test_redundant_alias_warning_only(registry):
    data = base_kg_dict()
    data["nodes"][0]["aliases"] = {"en": ["PD-L1", "PDL1"], "vi": []}
    graph = KnowledgeGraphFile.model_validate(data)
    assert validate_kg(graph, registry) == []
    _, warnings = kg.alias_collisions(graph.nodes)
    assert [warning.code for warning in warnings] == ["redundant_alias"]


def test_node_alias_keys():
    node = KnowledgeGraphFile.model_validate(base_kg_dict()).nodes[0]
    assert kg.node_alias_keys(node) == {
        "en": ["adenocarcinoma of lung", "lung adenocarcinoma"],
        "vi": ["ung thư biểu mô tuyến phổi"],
        "vi_stripped": ["ung thu bieu mo tuyen phoi"],
    }


def test_sources_validate_reports_kg_issues(tmp_path: Path, capsys):
    import json

    from wsi_ai.knowledge import sources as sources_mod

    root = tmp_path / "knowledge"
    shutil.copytree(VALID_TREE, root)
    (root / "kg").mkdir()
    shutil.copy(
        COLLISION_FIXTURES / "per_language.kg.yaml", root / "kg" / "x.kg.yaml"
    )
    code = sources_mod.main(["validate", "--knowledge-dir", str(root)])
    lines = capsys.readouterr().out.strip().splitlines()
    assert code == 2
    assert len(lines) == 1
    payload = json.loads(lines[0])
    assert payload["ok"] is False
    assert payload["error"]["code"] == "registry_invalid"
    assert isinstance(payload["kg"], list)
    assert "alias_collision" in {issue["code"] for issue in payload["kg"]}
    (root / "kg" / "x.kg.yaml").unlink()
    (root / "kg" / "ok.kg.yaml").write_text(
        yaml.safe_dump(base_kg_dict(), sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    code = sources_mod.main(["validate", "--knowledge-dir", str(root)])
    lines = capsys.readouterr().out.strip().splitlines()
    assert code == 0, lines
    assert json.loads(lines[0])["kg"] == "ok"

