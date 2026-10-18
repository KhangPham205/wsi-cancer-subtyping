"""Repo-content gates for KB-01: the real ``knowledge/`` tree validates (11-09).

Read-only: these tests never write to the tree (the R-40 session guard in
``conftest.py`` fails the run if the real lock or data store changes).
"""

from pathlib import Path

from wsi_ai.knowledge import guards, registry

REPO_ROOT = Path(__file__).resolve().parents[3]
KNOWLEDGE_DIR = REPO_ROOT / "knowledge"


def _firstparty_files() -> frozenset:
    """The ``repo_file`` values of first-party entries; empty when unloadable."""
    try:
        loaded = registry.load_registry(KNOWLEDGE_DIR)
    except Exception:
        return frozenset()
    return frozenset(e.repo_file for e in loaded.entries if e.first_party and e.repo_file)


def test_repo_registry_validates():
    """``validate_registry`` and the G1-G4 guards report no issues on the tree."""
    assert registry.validate_registry(KNOWLEDGE_DIR) == []
    assert guards.scan_knowledge_tree(KNOWLEDGE_DIR, firstparty_files=_firstparty_files()) == []


def test_no_fixture_sources_in_production():
    """No fixture id or synthetic flag in the production registry."""
    loaded = registry.load_registry(KNOWLEDGE_DIR)
    for entry in loaded.entries:
        assert not registry.is_fixture_source(entry.source_id, entry.flags), entry.source_id
