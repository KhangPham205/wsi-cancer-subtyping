"""Index activation and pruning (KB-05, D-40; 11-26 Tasks 1-2).

Task 1 ships the ``activate_index`` lifecycle; Task 2 adds the refusals, the
prune protections with tmp clean-up and the invalid-entry flag.  Every test
builds synthetic indexes in tmp dirs through the operator paths — never the
production indexes dir.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from wsi_ai.knowledge.index_files import ACTIVE_SCHEMA
from wsi_ai.knowledge.index_store import activate_index
from wsi_ai.knowledge.testing.synthetic import build_synthetic_index


def _environ() -> dict[str, str]:
    return {**os.environ, "WSI_ALLOW_SYNTHETIC_CORPUS": "1"}


def test_activate_writes_active_json_atomic(tmp_path: Path) -> None:
    """Two activations: the pointer is atomic and records the previous id (D-40)."""
    built = build_synthetic_index(tmp_path / "kb")
    environ = _environ()
    first = activate_index(
        built.indexes_dir,
        built.index_id,
        knowledge_dir=built.knowledge_dir,
        note="first",
        by="tester",
        environ=environ,
    )
    assert first["index_id"] == built.index_id
    pointer = json.loads((built.indexes_dir / "active.json").read_bytes())
    assert pointer["schema_version"] == ACTIVE_SCHEMA
    assert pointer["index_id"] == built.index_id
    assert pointer["previous_index_id"] is None
    assert pointer["activated_by"] == "tester"
    assert pointer["note"] == "first"
    assert pointer["activated_at"].endswith("Z")

    second = activate_index(
        built.indexes_dir,
        built.index_id,
        knowledge_dir=built.knowledge_dir,
        note="second",
        environ=environ,
    )
    assert second["previous_index_id"] == built.index_id
    assert (
        json.loads((built.indexes_dir / "active.json").read_bytes())["note"] == "second"
    )
    leftovers = [
        path.name
        for path in built.indexes_dir.iterdir()
        if path.name.startswith(".tmp-active") or path.name.endswith(".tmp")
    ]
    assert leftovers == []
