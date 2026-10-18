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


RULE_CASES: list[Any] = [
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
