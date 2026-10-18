"""The ``sources/1.0`` registry validator and loader (KB-01, D-10 to D-13).

Every ``test_rule[<code>]`` case copies the valid fixture tree to ``tmp_path``, applies
one mutation and asserts that exactly that issue code is reported.  The valid tree
itself must validate with zero issues.
"""

from __future__ import annotations

import copy
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from wsi_ai.knowledge import registry
from wsi_ai.knowledge._yaml import load_strict
from wsi_ai.knowledge.errors import RegistryError

VALID_TREE = Path(__file__).parent / "fixtures" / "knowledge" / "registries" / "valid"


class Tree:
    """A writable copy of the valid tree with parsed ``sources.yaml`` and lock."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.sources: dict[str, Any] = load_strict(
            (root / "sources.yaml").read_bytes(), origin="sources.yaml"
        )
        self.lock: dict[str, Any] = load_strict(
            (root / "sources.lock.yaml").read_bytes(), origin="sources.lock.yaml"
        )
        self.raw_sources: str | None = None

    def entry(self, source_id: str) -> dict[str, Any]:
        for entry in self.sources["sources"]:
            if entry["source_id"] == source_id:
                return entry
        raise KeyError(source_id)

    def pin(self, source_id: str) -> dict[str, Any]:
        return self.lock["pins"][source_id]

    def review(self, source_id: str) -> tuple[dict[str, Any], str]:
        text = (self.root / "reviews" / f"{source_id}.md").read_text(encoding="utf-8")
        _, front, body = text.split("---\n", 2)
        return load_strict(front, origin="review"), body

    def set_review(self, source_id: str, **fields: Any) -> None:
        if not (self.root / "reviews" / f"{source_id}.md").is_file():
            return
        front, body = self.review(source_id)
        front.update(fields)
        dumped = yaml.safe_dump(front, sort_keys=False, allow_unicode=True)
        (self.root / "reviews" / f"{source_id}.md").write_text(
            f"---\n{dumped}---\n{body}", encoding="utf-8"
        )

    def rename(self, old: str, new: str) -> None:
        entry = self.entry(old)
        entry["source_id"] = new
        if entry.get("review", {}).get("record"):
            entry["review"]["record"] = f"reviews/{new}.md"
        if old in self.lock["pins"]:
            self.lock["pins"][new] = self.lock["pins"].pop(old)
        review = self.root / "reviews" / f"{old}.md"
        if review.is_file():
            review.rename(self.root / "reviews" / f"{new}.md")
            self.set_review(new, source_id=new)

    def write(self) -> None:
        text = self.raw_sources
        if text is None:
            text = yaml.safe_dump(self.sources, sort_keys=False, allow_unicode=True)
        (self.root / "sources.yaml").write_text(text, encoding="utf-8")
        (self.root / "sources.lock.yaml").write_text(
            yaml.safe_dump(self.lock, sort_keys=True, allow_unicode=True),
            encoding="utf-8",
        )


@pytest.fixture
def tree(tmp_path: Path) -> Tree:
    root = tmp_path / "knowledge"
    shutil.copytree(VALID_TREE, root)
    return Tree(root)


def _codes(root: Path, **kwargs: Any) -> set[str]:
    return {issue.code for issue in registry.validate_registry(root, **kwargs)}


# --------------------------------------------------------------------------- mutations


def _duplicate_id(t: Tree) -> None:
    t.sources["sources"].append(copy.deepcopy(t.entry("test_nci_page")))


def _invalid_id(t: Tree) -> None:
    t.entry("test_nci_page")["source_id"] = "Test-NCI"


def _legacy_fixture(t: Tree) -> None:
    t.entry("test_nci_page")["source_id"] = "EVALFIXTURE_x"


def _exclusion_missing(t: Tree) -> None:
    del t.entry("test_excluded_source")["exclusion"]


def _field_missing(t: Tree) -> None:
    del t.entry("test_nci_page")["guideline_context"]


def _proprietary_not_excluded(t: Tree) -> None:
    entry = t.entry("test_pmc_article")
    entry["status"] = "proposed"
    entry["licence"]["id"] = "LicenseRef-proprietary"


def _fetch_block(t: Tree) -> None:
    t.entry("test_nci_page")["fetch"] = {"method": "http", "sha256": None}


def _schema_invalid(t: Tree) -> None:
    t.entry("test_nci_page")["bogus_key"] = "x"


def _yaml_invalid(t: Tree) -> None:
    text = (t.root / "sources.yaml").read_text(encoding="utf-8")
    t.raw_sources = text.replace(
        "corpus_id: test_corpus\n",
        "corpus_id: test_corpus\ncorpus_id: other_corpus\n",
        1,
    )


def _registry_missing(t: Tree) -> None:
    t.raw_sources = ""


def _empty_registry(t: Tree) -> None:
    t.sources["sources"] = []
    t.lock["pins"] = {}


_SYNTHETIC_EXCLUDED = {
    "source_id": "synthetic_extra",
    "status": "excluded",
    "flags": {"synthetic": True},
    "licence": {"id": "LicenseRef-synthetic-test-fixture"},
    "exclusion": {
        "reason": "test fixture",
        "evidence_url": "https://www.example.org/fixture",
        "checked_at": "2026-10-01",
    },
}


def _flag_mismatch_flag(t: Tree) -> None:
    t.entry("test_nci_page")["flags"] = {"synthetic": True}


def _flag_mismatch_prefix(t: Tree) -> None:
    extra = copy.deepcopy(_SYNTHETIC_EXCLUDED)
    del extra["flags"]
    t.sources["sources"].append(extra)


def _fixture_in_production(t: Tree) -> None:
    t.sources["sources"].append(copy.deepcopy(_SYNTHETIC_EXCLUDED))


def _denylisted(url: str) -> Callable[[Tree], None]:
    def mutate(t: Tree) -> None:
        t.entry("test_pmc_article")["url"] = url

    return mutate


def _permission(source_id: str, key: str, value: Any) -> Callable[[Tree], None]:
    def mutate(t: Tree) -> None:
        t.entry(source_id)["licence"]["permissions"][key] = value

    return mutate


def _drop_attribution(source_id: str, key: str) -> Callable[[Tree], None]:
    def mutate(t: Tree) -> None:
        del t.entry(source_id)["attribution"][key]

    return mutate


def _citation(template: str) -> Callable[[Tree], None]:
    def mutate(t: Tree) -> None:
        t.entry("test_nci_page")["attribution"]["citation"] = template

    return mutate


def _q_c_unconfirmed(t: Tree) -> None:
    licence = t.entry("test_pmc_article")["licence"]
    licence["id"] = "CC-BY-NC-4.0"
    licence["url"] = "https://creativecommons.org/licenses/by-nc/4.0/"
    licence["permissions"]["commercial"] = False
    t.set_review("test_pmc_article", licence_id="CC-BY-NC-4.0")


def _display_false_without_reason(t: Tree) -> None:
    t.entry("test_nci_page")["display_allowed"] = False


def _display_true_without_excerpt(t: Tree) -> None:
    t.entry("test_nci_page")["licence"]["permissions"]["display_excerpt"] = False


def _first_party_publisher(t: Tree) -> None:
    t.entry("firstparty_test_note")["publisher"] = "Someone else"


def _null_url_not_first_party(t: Tree) -> None:
    t.entry("test_pmc_article")["url"] = None


def _ai_approver(t: Tree) -> None:
    t.entry("test_nci_page")["review"]["approved_by"] = "Claude-Assisted"


def _ai_second_approver(t: Tree) -> None:
    t.entry("test_cdc_manual")["review"]["second_approval"]["approved_by"] = "claude"


def _vn_host(t: Tree) -> None:
    t.entry("test_nci_page")["jurisdiction"] = "VN"


RULE_CASES: list[Any] = [
    pytest.param(
        "fixture_flag_mismatch", _flag_mismatch_flag, id="fixture_flag_mismatch"
    ),
    pytest.param(
        "fixture_flag_mismatch",
        _flag_mismatch_prefix,
        id="fixture_flag_mismatch/prefix",
    ),
    pytest.param(
        "fixture_in_production", _fixture_in_production, id="fixture_in_production"
    ),
    pytest.param(
        "denylisted_host",
        _denylisted("https://www.nccn.org/guidelines"),
        id="denylisted_host",
    ),
    pytest.param(
        "denylisted_host",
        _denylisted("https://www.cancer.org/x.html"),
        id="denylisted_host/acs",
    ),
    pytest.param(
        "denylisted_host",
        _denylisted("https://medlineplus.gov/ency/article/000000.htm"),
        id="denylisted_host/ency",
    ),
    pytest.param(
        "permission_exceeds_licence",
        _permission("test_cdc_manual", "display_translation", True),
        id="permission_exceeds_licence",
    ),
    pytest.param(
        "permission_exceeds_licence",
        _permission("test_nci_page", "display_translation", True),
        id="permission_exceeds_licence/nci",
    ),
    pytest.param(
        "attribution_required",
        _drop_attribution("test_nci_page", "translation_notice"),
        id="attribution_required",
    ),
    pytest.param(
        "attribution_required",
        _drop_attribution("test_cdc_manual", "no_endorsement"),
        id="attribution_required/cdc",
    ),
    pytest.param(
        "attribution_required",
        _drop_attribution("test_pmc_article", "adapted_attribution"),
        id="attribution_required/cc_by",
    ),
    pytest.param(
        "citation_template_invalid",
        _citation("{author}. {url}"),
        id="citation_template_invalid",
    ),
    pytest.param(
        "citation_template_invalid",
        _citation("Accessed {retrieved_at}."),
        id="citation_template_invalid/bare_date",
    ),
    pytest.param(
        "citation_template_invalid",
        _citation("Broken {url"),
        id="citation_template_invalid/brace",
    ),
    pytest.param("q_c_unconfirmed", _q_c_unconfirmed, id="q_c_unconfirmed"),
    pytest.param(
        "display_policy_invalid",
        _display_false_without_reason,
        id="display_policy_invalid",
    ),
    pytest.param(
        "display_policy_invalid",
        _display_true_without_excerpt,
        id="display_policy_invalid/no_excerpt",
    ),
    pytest.param(
        "first_party_inconsistent",
        _first_party_publisher,
        id="first_party_inconsistent",
    ),
    pytest.param(
        "first_party_inconsistent",
        _null_url_not_first_party,
        id="first_party_inconsistent/url",
    ),
    pytest.param("ai_approver", _ai_approver, id="ai_approver"),
    pytest.param("ai_approver", _ai_second_approver, id="ai_approver/second"),
    pytest.param("vn_host_not_gov", _vn_host, id="vn_host_not_gov"),
]

RULE_CASES += [
    pytest.param("duplicate_source_id", _duplicate_id, id="duplicate_source_id"),
    pytest.param("invalid_source_id", _invalid_id, id="invalid_source_id"),
    pytest.param(
        "legacy_fixture_spelling", _legacy_fixture, id="legacy_fixture_spelling"
    ),
    pytest.param("exclusion_missing", _exclusion_missing, id="exclusion_missing"),
    pytest.param("field_missing", _field_missing, id="field_missing"),
    pytest.param(
        "proprietary_not_excluded",
        _proprietary_not_excluded,
        id="proprietary_not_excluded",
    ),
    pytest.param("fetch_block_in_registry", _fetch_block, id="fetch_block_in_registry"),
    pytest.param("schema_invalid", _schema_invalid, id="schema_invalid"),
    pytest.param("yaml_invalid", _yaml_invalid, id="yaml_invalid"),
    pytest.param(
        "registry_file_missing", _registry_missing, id="registry_file_missing"
    ),
    pytest.param("empty_registry", _empty_registry, id="empty_registry"),
]


@pytest.mark.parametrize(("code", "mutate"), RULE_CASES)
def test_rule(tree: Tree, code: str, mutate: Callable[[Tree], None]) -> None:
    mutate(tree)
    tree.write()
    if code == "registry_file_missing":
        (tree.root / "sources.yaml").unlink()
    assert _codes(tree.root) == {code}


# --------------------------------------------------------------------------- tracer


def test_valid_fixture_registry_zero_issues() -> None:
    assert registry.validate_registry(VALID_TREE) == []


def test_load_registry_merges_lock_and_get() -> None:
    reg = registry.load_registry(VALID_TREE)
    entry = reg.get("test_nci_page")
    assert entry is not None
    pin = reg.pin("test_nci_page")
    assert pin is not None and entry.pin == pin
    assert entry.source_version == pin.source_version
    assert reg.get("no_such_source") is None
    assert reg.labels == ("LUAD", "LUSC")
    assert reg.knowledge_dir == VALID_TREE
    assert {e.source_id for e in reg.active()} == {
        "test_nci_page",
        "test_pmc_article",
        "test_cdc_manual",
        "firstparty_test_note",
    }
    assert reg.get("test_excluded_source").pin is None
    with pytest.raises(Exception):  # frozen  # noqa: B017
        entry.title = "changed"  # type: ignore[misc]


def test_load_registry_raises_registry_error(tree: Tree) -> None:
    _field_missing(tree)
    tree.write()
    with pytest.raises(RegistryError) as excinfo:
        registry.load_registry(tree.root)
    assert {i.code for i in excinfo.value.issues} == {"field_missing"}


def test_issues_never_echo_values(tree: Tree) -> None:
    tree.entry("test_nci_page")["bogus_key"] = "secret-value-xyz"
    tree.entry("test_nci_page")["fetch"] = {"sha256": "secret-sha-xyz"}
    tree.write()
    issues = registry.validate_registry(tree.root)
    assert issues == sorted(issues, key=lambda i: (i.code, i.source_id or "", i.detail))
    assert all("secret" not in i.detail for i in issues)


def test_empty_registry_rejected(tree: Tree) -> None:
    _empty_registry(tree)
    tree.write()
    assert [i.code for i in registry.validate_registry(tree.root)] == ["empty_registry"]


def test_missing_registry_file(tmp_path: Path) -> None:
    issues = registry.validate_registry(tmp_path)
    assert [i.code for i in issues] == ["registry_file_missing"]


def test_single_excluded_entry_valid(tree: Tree) -> None:
    tree.sources["sources"] = [tree.entry("test_excluded_source")]
    tree.lock["pins"] = {}
    tree.write()
    assert registry.validate_registry(tree.root) == []


# --------------------------------------------------------------------------- licence and fixtures


def test_fixture_allowed_with_allow_fixtures(tree: Tree) -> None:
    _fixture_in_production(tree)
    tree.write()
    assert _codes(tree.root) == {"fixture_in_production"}
    assert registry.validate_registry(tree.root, allow_fixtures=True) == []


def test_cancer_gov_not_denylisted() -> None:
    assert not registry.is_denylisted_url("https://www.cancer.gov/types/lung")
    assert not registry.is_denylisted_url("https://medlineplus.gov/lungcancer.html")
    assert not registry.is_denylisted_url("https://notnccn.org/x")
    assert registry.is_denylisted_url("https://nccn.org/")
    assert registry.is_denylisted_url("https://tumourclassification.iarc.who.int/x")
    assert registry.is_denylisted_url("https://www.cancerresearchuk.org/about-cancer")


def test_licence_class_max_table() -> None:
    table = registry.LICENCE_CLASS_MAX
    assert set(table) == set(registry.LICENCE_IDS)
    keys = set(registry.Permissions.model_fields)
    assert all(set(row) == keys for row in table.values())
    assert table["LicenseRef-CDC-public-domain"]["display_translation"] is False
    assert table["CC-BY-NC-ND-4.0"]["display_translation"] is False
    for licence_id in ("CC-BY-NC-4.0", "CC-BY-NC-ND-4.0", "LicenseRef-VN-IPL-Art15"):
        assert table[licence_id]["commercial"] is False
    assert (
        table["LicenseRef-NCI-free-of-copyright"]["display_translation"]
        == "notice_required"
    )
    assert all(v is False for v in table["LicenseRef-proprietary"].values())
    assert all(v is True for v in table["CC-BY-4.0"].values())
    required = registry.LICENCE_ATTRIBUTION_REQUIRED
    assert set(required["LicenseRef-NCI-free-of-copyright"]) == {
        "credit_line",
        "translation_notice",
    }
    assert set(required["LicenseRef-CDC-public-domain"]) == {"no_endorsement"}
    assert set(required["OGL-UK-3.0"]) == {"as_at_required", "adapted_attribution"}


def test_ogl_requires_as_at_and_adapted(tree: Tree) -> None:
    entry = tree.entry("test_pmc_article")
    entry["licence"]["id"] = "OGL-UK-3.0"
    tree.set_review("test_pmc_article", licence_id="OGL-UK-3.0")
    tree.write()
    assert _codes(tree.root) >= {"attribution_required"}
    entry["attribution"]["as_at_required"] = True
    tree.write()
    assert "attribution_required" not in _codes(tree.root)


def test_mit_only_for_first_party_and_fixture_licence_only_for_fixtures(
    tree: Tree,
) -> None:
    tree.entry("test_excluded_source")["status"] = "proposed"
    tree.write()
    assert "proprietary_not_excluded" in _codes(tree.root)
    tree.entry("test_pmc_article")["licence"]["id"] = (
        "LicenseRef-synthetic-test-fixture"
    )
    tree.set_review("test_pmc_article", licence_id="LicenseRef-synthetic-test-fixture")
    tree.sources["sources"] = [tree.entry("test_pmc_article")]
    tree.lock["pins"] = {"test_pmc_article": tree.pin("test_pmc_article")}
    tree.write()
    assert _codes(tree.root) == {"permission_exceeds_licence"}


@pytest.mark.parametrize(
    ("source_id", "flags", "expected"),
    [
        ("synthetic_x", None, True),
        ("Synthetic_X", None, True),
        ("evalfixture_y", None, True),
        ("EVALFIXTURE_Y", None, True),
        ("nci_x", {"synthetic": True}, True),
        ("nci_x", {"flags": {"synthetic": True}}, True),
        ("nci_x", "SourceFlags", True),
        ("nci_x", None, False),
        ("nci_x", {"synthetic": False}, False),
        ("nci_synthetic_x", {}, False),
    ],
)
def test_is_fixture_source_prefixes_and_flags(
    source_id: str, flags: Any, expected: bool
) -> None:
    if flags == "SourceFlags":
        flags = registry.SourceFlags(synthetic=True)
    assert registry.FIXTURE_SOURCE_PREFIXES == ("synthetic_", "evalfixture_")
    assert registry.is_fixture_source(source_id, flags) is expected


@pytest.mark.parametrize(
    ("environ", "expected"),
    [
        ({"WSI_ALLOW_SYNTHETIC_CORPUS": "1"}, True),
        ({"WSI_ALLOW_SYNTHETIC_CORPUS": "true"}, False),
        ({"WSI_ALLOW_SYNTHETIC_CORPUS": "yes"}, False),
        ({"WSI_ALLOW_SYNTHETIC_CORPUS": "0"}, False),
        ({"WSI_ALLOW_SYNTHETIC_CORPUS": ""}, False),
        ({"WSI_ALLOW_SYNTHETIC_CORPUS": " 1"}, False),
        ({}, False),
    ],
)
def test_synthetic_switch_only_env_value_1(
    environ: dict[str, str], expected: bool
) -> None:
    assert registry.synthetic_corpus_allowed(environ) is expected


def test_synthetic_switch_reads_os_environ(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("WSI_ALLOW_SYNTHETIC_CORPUS", raising=False)
    assert registry.synthetic_corpus_allowed() is False
    monkeypatch.setenv("WSI_ALLOW_SYNTHETIC_CORPUS", "1")
    assert registry.synthetic_corpus_allowed() is True


def test_fixture_helpers_have_no_bypass_parameter() -> None:
    import inspect

    for func in (registry.synthetic_corpus_allowed, registry.is_fixture_source):
        params = inspect.signature(func).parameters
        assert set(params) <= {"environ", "source_id", "flags"}
