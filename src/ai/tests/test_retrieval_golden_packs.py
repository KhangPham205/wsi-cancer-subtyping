"""Golden packs, schema snapshot, both-way Phase 13 conformance, byte pins (D-33, D-34).

The four packs under ``fixtures/retrieval/packs/`` regenerate only through
:mod:`wsi_ai.retrieval.testing.regen_golden` (``make_index`` plus
``ScriptedQueryEmbedder`` over the repo templates).  A one-byte hand edit
fails the byte test; any byte change needs the matching version bump plus
an ADR in the same commit (D-07 regen-only rule).
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest

from wsi_ai.evidence_io import (
    canonical_json_bytes,
    evidence_json_bytes,
    read_evidence_json,
    write_evidence_json,
)
from wsi_ai.retrieval.evidence_pack import EvidencePack, dump_pack, load_pack
from wsi_ai.retrieval.testing import regen_golden

FIXTURES = Path(__file__).parent / "fixtures" / "retrieval"
PACKS_DIR = FIXTURES / "packs"
SCHEMA_PATH = FIXTURES / "evidence_pack.schema.json"

PACK_NAMES = ("summary_luad", "next_steps_luad_low", "follow_up_vi", "insufficient")

# sha256 over the canonical bytes of {"a": "x", "b": [1, 2]}: pins the D-09
# encoding (sorted keys, no whitespace, UTF-8, no trailing newline).  Any
# change to canonical_json_bytes fails loudly here.
CANONICAL_PROBE_SHA = hashlib.sha256(b'{"a":"x","b":[1,2]}').hexdigest()


def _pack_path(name: str) -> Path:
    return PACKS_DIR / f"{name}.json"


def _read_pack(name: str) -> dict:
    return json.loads(_pack_path(name).read_bytes())


# ------------------------------------------------------------- snapshot first


def test_schema_snapshot() -> None:
    """The snapshot equals ``EvidencePack.model_json_schema`` canonical bytes (D-34)."""
    assert SCHEMA_PATH.read_bytes() == regen_golden.schema_snapshot_bytes()
    assert json.loads(SCHEMA_PATH.read_bytes())["title"] == "EvidencePack"


def test_golden_packs_byte_identical() -> None:
    """Regeneration reproduces every committed pack byte for byte (regen-only)."""
    assert sorted(path.name for path in PACKS_DIR.glob("*.json")) == sorted(
        f"{name}.json" for name in PACK_NAMES
    )
    for name in PACK_NAMES:
        assert _pack_path(name).read_bytes() == regen_golden.pack_bytes(name), name


def test_golden_packs_validate_and_synthetic() -> None:
    """Every golden pack parses, hashes clean, and is synthetic-flagged (D-34, D-45)."""
    from wsi_ai.privacy import scan_public_payload
    from wsi_ai.retrieval.testing.synthetic import SYNTHETIC_TEXT_PREFIX

    for name in PACK_NAMES:
        pack = load_pack(_read_pack(name))
        assert pack.synthetic is True, name
        assert pack.input.task_id == regen_golden.TASK_ID, name
        assert pack.qf_version == "qf-1.0.0", name
        assert pack.retriever_version == "graphrag-rrf-1.0.1", name
        for item in pack.items:
            assert item.flags.synthetic is True, name
            assert SYNTHETIC_TEXT_PREFIX in item.text, name
        # No real corpus text, paths or internal ids (D-34, D-45; R-28 scan).
        scan_public_payload(dump_pack(pack), url_fields=("url",))
    summary = load_pack(_read_pack("summary_luad"))
    assert (summary.status, summary.status_reason, summary.input.intent) == ("ok", "complete", "summary")
    assert summary.input.confidence is None
    low = load_pack(_read_pack("next_steps_luad_low"))
    assert low.input.intent == "next_steps"
    assert low.input.confidence is not None and low.input.confidence.band == "low"
    assert any(query.origin == "confidence" for query in low.queries)
    vi = load_pack(_read_pack("follow_up_vi"))
    assert vi.input.intent == "follow_up"
    assert vi.input.output_language == "vi"
    assert vi.input.question == regen_golden.FOLLOW_UP_VI_QUESTION
    assert vi.kg.linked_entities
    empty = load_pack(_read_pack("insufficient"))
    assert (empty.status, empty.status_reason) == ("insufficient_evidence", "no_question_match")
    assert empty.items == [] and empty.kg.facts == []


def test_previous_retriever_version_remains_readable() -> None:
    data = _read_pack("summary_luad")
    data["retriever_version"] = "graphrag-rrf-1.0.0"
    legacy = EvidencePack.model_validate(data).with_hash()
    assert load_pack(dump_pack(legacy)).retriever_version == "graphrag-rrf-1.0.0"


def test_hand_edit_breaks_byte_identity() -> None:
    """A one-byte hand edit fails both the byte test and the content hash."""
    raw = _pack_path("summary_luad").read_bytes()
    data = json.loads(raw)
    assert data["items"], "the tamper probe needs a golden item"
    tampered = copy.deepcopy(data)
    first = tampered["items"][0]
    first["text"] = first["text"] + "!"
    assert canonical_json_bytes(tampered) != raw
    with pytest.raises(ValueError):
        load_pack(tampered)


# ------------------------------------------------- Phase 13 conformance both ways


def test_generation_fixture_packs_validate() -> None:
    """Phase 13's testing packs validate against Phase 12's EvidencePack (D-34)."""
    from wsi_ai.runtime import paths as paths_mod

    packs_dir = Path(paths_mod.repo_root()) / "src" / "ai" / "wsi_ai" / "generation" / "testing" / "packs"
    if not packs_dir.is_dir():
        pytest.skip("Phase 13 generation testing packs are absent.")
    files = sorted(packs_dir.glob("*.json"))
    if not files:
        pytest.skip("Phase 13 generation testing packs are absent.")
    for path in files:
        load_pack(json.loads(path.read_bytes()))


def test_golden_packs_validate_against_phase13_read_model() -> None:
    """Golden packs validate against Phase 13's grounding read model (D-34)."""
    grounding = pytest.importorskip("wsi_ai.generation.grounding", reason="Phase 13 is absent.")
    read_model = getattr(grounding, "EvidencePackIn", None)
    if read_model is None:
        pytest.skip("Phase 13 EvidencePackIn is absent.")
    for name in PACK_NAMES:
        read_model.model_validate(_read_pack(name))


# ------------------------------------------------------- canonical bytes pins


def test_evidence_io_canonical_bytes_pinned() -> None:
    """The D-09 encoding is pinned; the golden round trip preserves order and sha."""
    probe = {"b": [1, 2], "a": "x"}
    assert hashlib.sha256(canonical_json_bytes(probe)).hexdigest() == CANONICAL_PROBE_SHA
    assert canonical_json_bytes(probe) == b'{"a":"x","b":[1,2]}'

    packs = [_read_pack("next_steps_luad_low"), _read_pack("summary_luad")]
    assert [pack["input"]["intent"] for pack in packs] == ["next_steps", "summary"]
    expected = evidence_json_bytes(packs)
    assert json.loads(expected)[0]["input"]["intent"] == "summary"
    assert json.loads(expected)[1]["input"]["intent"] == "next_steps"

    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "evidence.json"
        returned = write_evidence_json(target, packs)
        assert returned == hashlib.sha256(target.read_bytes()).hexdigest()
        assert returned == hashlib.sha256(expected).hexdigest()
        back = read_evidence_json(target, expected_sha256=returned)
        assert [pack["input"]["intent"] for pack in back] == ["summary", "next_steps"]
        by_intent = {pack["input"]["intent"]: pack for pack in packs}
        assert set(by_intent) == {"summary", "next_steps"}
        for round_tripped in back:
            assert round_tripped["content_sha256"] == by_intent[round_tripped["input"]["intent"]]["content_sha256"]

    # Two packs differing only in timings share their content hash (D-33).
    summary = _read_pack("summary_luad")
    retimed = copy.deepcopy(summary)
    retimed["timings_ms"] = {key: 1.5 for key in retimed["timings_ms"]}
    assert EvidencePack.model_validate(retimed).with_hash().content_sha256 == summary["content_sha256"]
