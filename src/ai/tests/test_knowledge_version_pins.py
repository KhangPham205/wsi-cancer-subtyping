"""Pinned algorithm versions vs their defining sources (KB-05, D-43; 11-26 Task 3).

``fixtures/knowledge/version_pins.json`` maps each version constant to the
sha256 of its defining source file (every ``normalizers/*.py`` for
``NORMALIZER_VERSION``, the payload schema projection for ``PAYLOAD_SCHEMA``).
A source change without a version bump in the same commit fails — the same
rule as the Phase 3 regression pins.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

FIXTURE = Path(__file__).parent / "fixtures" / "knowledge" / "version_pins.json"

REPO = Path(__file__).resolve().parents[3]

#: ``version constant -> module attribute`` for the single-file pins (D-43).
_SINGLE_FILE_PINS = {
    "TEXTNORM_VERSION": ("src/ai/wsi_ai/text/normalize.py", "wsi_ai.text.normalize"),
    "DOSAGE_RULES_VERSION": ("src/ai/wsi_ai/knowledge/dosage.py", "wsi_ai.knowledge.dosage"),
    "QUARANTINE_RULES_VERSION": (
        "src/ai/wsi_ai/knowledge/quarantine.py",
        "wsi_ai.knowledge.quarantine",
    ),
    "CHUNKER_VERSION": ("src/ai/wsi_ai/knowledge/chunking.py", "wsi_ai.knowledge.chunking"),
    "KG_COMPILER_VERSION": ("src/ai/wsi_ai/knowledge/kg.py", "wsi_ai.knowledge.kg"),
}

NORMALIZERS_GLOB = "src/ai/wsi_ai/knowledge/normalizers/*.py"
NORMALIZERS_MODULE = "wsi_ai.knowledge.normalizers.model"
NORMALIZERS_VERSION = "NORMALIZER_VERSION"


def _sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_versions_pinned_to_sources() -> None:
    """Each pinned value equals the module constant and each sha matches the source (D-43)."""
    import importlib

    pins = json.loads(FIXTURE.read_bytes())["pins"]
    assert set(pins) == {
        "TEXTNORM_VERSION",
        "NORMALIZER_VERSION",
        "DOSAGE_RULES_VERSION",
        "QUARANTINE_RULES_VERSION",
        "CHUNKER_VERSION",
        "KG_COMPILER_VERSION",
        "PAYLOAD_SCHEMA",
    }

    for name, (relpath, module_name) in _SINGLE_FILE_PINS.items():
        entry = pins[name]
        module = importlib.import_module(module_name)
        assert entry["value"] == getattr(module, name), name
        assert entry["source_sha256"] == _sha_file(REPO / relpath), name

    normalizer_files = sorted(REPO.glob(NORMALIZERS_GLOB))
    assert normalizer_files, NORMALIZERS_GLOB
    normalizer_entry = pins["NORMALIZER_VERSION"]
    model = importlib.import_module(NORMALIZERS_MODULE)
    assert normalizer_entry["value"] == getattr(model, NORMALIZERS_VERSION)
    assert set(normalizer_entry["sources"]) == {
        str(path.relative_to(REPO)) for path in normalizer_files
    }
    for relpath, sha in sorted(normalizer_entry["sources"].items()):
        assert sha == _sha_file(REPO / relpath), relpath

    from wsi_ai.knowledge.canonical import canonical_json_bytes, sha256_hex
    from wsi_ai.knowledge.payload import PAYLOAD_SCHEMA, ChunkPayload

    payload_entry = pins["PAYLOAD_SCHEMA"]
    assert payload_entry["value"] == PAYLOAD_SCHEMA
    projection = sha256_hex(canonical_json_bytes(ChunkPayload.model_json_schema()))
    assert payload_entry["source_sha256"] == projection
