"""Pinned retriever/config/qf/templates versions vs their hashes (D-07, 13 D-62 pattern).

``fixtures/retrieval/version_pins.json`` maps each version string to the
sha256 of its defining source (the default ``RetrieverConfig`` canonical
bytes for ``retriever_version``, the validated repo templates mapping for
``qf_version``).  A hash change without its version bump in the same commit
fails — changing a default or a template needs the version bump plus an ADR.
"""

from __future__ import annotations

import json
from pathlib import Path

from wsi_ai.retrieval import RETRIEVER_VERSION, SUPPORTED_QF_VERSIONS
from wsi_ai.retrieval.config import RetrieverConfig
from wsi_ai.retrieval.testing.regen_golden import repo_templates

FIXTURE = Path(__file__).parent / "fixtures" / "retrieval" / "version_pins.json"

_BUMP_MESSAGE = (
    "hash changed without its version string: bump RETRIEVER_VERSION/qf_version "
    "and record an ADR in the same commit (D-07)."
)


def _pins() -> dict:
    return json.loads(FIXTURE.read_bytes())["pins"]


def test_config_hash_pinned_to_retriever_version() -> None:
    """Default-config sha is pinned; drift without a version bump fails (D-07)."""
    pins = _pins()
    assert set(pins) == {"retriever_version", "qf_version"}
    entry = pins["retriever_version"]
    assert entry["value"] == RETRIEVER_VERSION
    live = RetrieverConfig().config_sha256
    assert live == entry["default_config_sha256"], (
        f"default RetrieverConfig drifted under {entry['value']!r}: {_BUMP_MESSAGE}"
    )


def test_templates_hash_pinned_to_qf_version() -> None:
    """Repo-templates sha is pinned; drift without a version bump fails (D-07)."""
    pins = _pins()
    entry = pins["qf_version"]
    templates = repo_templates()
    assert entry["value"] == templates.qf_version
    assert templates.qf_version in SUPPORTED_QF_VERSIONS
    assert templates.sha256 == entry["templates_sha256"], (
        f"knowledge/queries/templates.yaml drifted under {entry['value']!r}: {_BUMP_MESSAGE}"
    )
