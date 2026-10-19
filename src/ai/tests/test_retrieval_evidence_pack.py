"""EvidencePack 1.0 plus the evidence_io reader/writer (D-33, D-34, XR-16).

Covers extra-field rejection, key contiguity with fact references, timing
independence, the full round-trip order/checksum parity (reordered input
canonicalised; edited, reordered and sha-mismatched files rejected), byte
rejection cases, the stdlib-only import, the nullable-always-present url key
and the no-paths/no-ids privacy scan.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from wsi_ai.evidence_io import (
    canonical_json_bytes,
    evidence_json_bytes,
    pack_content_sha256,
    read_evidence_json,
    write_evidence_json,
)
from wsi_ai.retrieval.errors import BackedFactsInvariantError
from wsi_ai.retrieval.evidence_pack import (
    EvidencePack,
    assert_backed_facts,
    dump_pack,
    load_pack,
)

AI_ROOT = Path(__file__).resolve().parents[1]

INDEX_ID = "idx_0000000000000001"
KG_VERSION = "kg_" + "0" * 64
PLAN_SHA = "aa" * 32
DOC_ID = "doc_1111111111111111"
CHUNK_A = "chk_aaaaaaaaaaaaaaaa"
CHUNK_B = "chk_bbbbbbbbbbbbbbbb"
SOURCE_SHA = "ab" * 32
TEXT_SHA_A = hashlib.sha256(b"synthetic display text A").hexdigest()
TEXT_SHA_B = hashlib.sha256(b"synthetic display text B").hexdigest()


def _metadata(chunk_id: str, text_sha: str, **overrides) -> dict:
    values: dict = {
        "source_id": "synthetic_guideline_a",
        "doc_id": DOC_ID,
        "source_version": "v1",
        "source_sha256": SOURCE_SHA,
        "title": "Synthetic Guideline",
        "publisher": "Synthetic Publisher",
        "url": "https://example.org/synthetic-guide",
        "publication_year": 2024,
        "section": "Overview",
        "section_path": ["Overview"],
        "guideline_context": "Synthetic test guideline",
        "citation": {"text": "Synthetic Guideline > Overview (v1).", "locator": "Overview"},
        "licence": {"id": "CC-BY-4.0", "display_allowed": True, "attribution": "Synthetic Publisher"},
        "language": "en",
        "retrieved_at": "2026-01-01T00:00:00Z",
        "jurisdiction": None,
        "evidence_type": "guideline_recommendation",
        "topic": "overview",
        "applicable_labels": ["LUAD"],
        "char_start": 0,
        "char_end": 24,
        "token_count_est": 11,
        "text_sha256": text_sha,
    }
    values.update(overrides)
    return values


def _item(key: str, chunk_id: str, text_sha: str, rank: int, **overrides) -> dict:
    values: dict = {
        "key": key,
        "chunk_id": chunk_id,
        "fused_rank": rank,
        "fused_score": 0.040534,
        "selected_by": "facet_first",
        "facet_id": "definition",
        "signals": {"vector": [{"facet_id": "definition", "rank": 1, "cosine": 0.9}], "kg": []},
        "text": f"SYNTHETIC TEST TEXT — not medical guidance: display text {key}.",
        "metadata": _metadata(chunk_id, text_sha),
        "flags": {"synthetic": True},
    }
    values.update(overrides)
    return values


def _pack(intent: str = "summary", **overrides) -> dict:
    values: dict = {
        "schema_version": "evidence-pack/1.0",
        "status": "ok",
        "status_reason": "complete",
        "synthetic": True,
        "index_id": INDEX_ID,
        "kg_version": KG_VERSION,
        "qf_version": "qf-1.0.0",
        "retriever_version": "graphrag-rrf-1.0.0",
        "index": {
            "vectors_id": "vec_0000000000000001",
            "corpus_version": "2026.01.0",
            "payload_schema_version": "chunk-payload/1.0",
            "kg_schema_version": "1.0",
            "embedding_model_id": "fake:hash-v1@sha256/" + "cd" * 32,
        },
        "retriever": {
            "config_sha256": "ef" * 32,
            "templates_sha256": "12" * 32,
            "retrieval_signature": "qf-1.0.0|graphrag-rrf-1.0.0|tpl:121212121212|cfg:efefefefefef",
        },
        "input": {
            "task_id": "tcga_nsclc_luad_lusc",
            "predicted_label": "LUAD",
            "label_node_id": "luad",
            "intent": intent,
            "question": None,
            "question_sha256": None,
            "confidence": None,
            "output_language": "en",
        },
        "plan_sha256": PLAN_SHA,
        "queries": [
            {
                "facet_id": "definition",
                "origin": "template",
                "text": "Lung adenocarcinoma: definition and place among subtypes",
                "sha256": "34" * 32,
                "weight": 1.0,
                "kg_terms": [],
            }
        ],
        "kg": {
            "seeds": [{"node_id": "luad", "weight": 1.0, "origin": "label"}],
            "linked_entities": [],
            "nodes": {
                "luad": {"type": "Subtype", "name_en": "Lung adenocarcinoma", "name_vi": "Ung thư biểu mô tuyến phổi"},
                "gland": {"type": "HistologicFeature", "name_en": "Gland formation", "name_vi": "Hình thành tuyến"},
            },
            "facts": [
                {
                    "edge_id": "e1",
                    "subject": "luad",
                    "subject_name_en": "Lung adenocarcinoma",
                    "relation": "has_feature",
                    "object": "gland",
                    "object_name_en": "Gland formation",
                    "qualifier_en": None,
                    "evidence": ["E1"],
                }
            ],
        },
        "items": [
            _item("E1", CHUNK_A, TEXT_SHA_A, 1),
            _item("E2", CHUNK_B, TEXT_SHA_B, 2, selected_by="score_fill"),
        ],
        "dropped": [
            {"chunk_id": "chk_cccccccccccccccc", "stage": "floor", "reason": "below_similarity_floor", "list_id": "definition"},
            {"chunk_id": "chk_dddddddddddddddd", "stage": "provenance", "reason": "label_mismatch", "list_id": None},
        ],
        "budget": {
            "max_items": 6,
            "max_tokens_est": 1800,
            "per_source_cap": 3,
            "used_items": 2,
            "used_tokens_est": 22,
        },
        "content_sha256": "00" * 32,
        "timings_ms": {
            "hydrate": 1.0, "embed": 2.0, "search": 3.0, "kg": 4.0,
            "fuse": 5.0, "provenance": 6.0, "select": 7.0, "total": 28.0,
        },
    }
    values.update(overrides)
    return values


def _hashed(intent: str = "summary", **overrides) -> dict:
    """A valid pack mapping with a correct content hash (single-hash path)."""
    raw = _pack(intent, **overrides)
    parsed = EvidencePack.model_validate(raw)
    return dump_pack(parsed.with_hash())


# ---------------------------------------------------------------- model shape


def test_extra_forbidden() -> None:
    raw = _pack()
    raw["unexpected"] = "nope"
    with pytest.raises(ValidationError):
        EvidencePack.model_validate(raw)
    raw = _pack()
    raw["items"][0]["metadata"]["unexpected"] = 1
    with pytest.raises(ValidationError):
        EvidencePack.model_validate(raw)


def test_keys_contiguous_facts_reference_keys() -> None:
    parsed = EvidencePack.model_validate(_pack())
    assert [item.key for item in parsed.items] == ["E1", "E2"]
    raw = _pack()
    raw["items"][1]["key"] = "E3"
    with pytest.raises(ValidationError, match="contiguous"):
        EvidencePack.model_validate(raw)
    raw = _pack()
    raw["kg"]["facts"][0]["evidence"] = ["E9"]
    with pytest.raises(ValidationError, match="unselected"):
        EvidencePack.model_validate(raw)
    raw = _pack()
    raw["kg"]["facts"][0]["evidence"] = []
    with pytest.raises(ValidationError):
        EvidencePack.model_validate(raw)


def test_dropped_must_be_sorted() -> None:
    raw = _pack()
    raw["dropped"] = list(reversed(raw["dropped"]))
    with pytest.raises(ValidationError, match="sorted"):
        EvidencePack.model_validate(raw)


def test_nodes_must_match_references() -> None:
    raw = _pack()
    del raw["kg"]["nodes"]["gland"]
    with pytest.raises(ValidationError, match="referenced"):
        EvidencePack.model_validate(raw)
    raw = _pack()
    raw["kg"]["nodes"]["extra"] = {"type": "Subtype", "name_en": "X", "name_vi": "Y"}
    with pytest.raises(ValidationError, match="referenced"):
        EvidencePack.model_validate(raw)


def test_status_reason_consistency() -> None:
    raw = _pack(status="ok", status_reason="all_dropped")
    with pytest.raises(ValidationError):
        EvidencePack.model_validate(raw)
    raw = _pack(status="insufficient_evidence", status_reason="all_dropped")
    raw["items"] = []
    raw["kg"]["facts"] = []
    raw["kg"]["nodes"] = {"luad": raw["kg"]["nodes"]["luad"]}
    parsed = EvidencePack.model_validate(raw)
    assert parsed.status_reason == "all_dropped"
    raw = _pack(status="insufficient_evidence", status_reason="complete")
    with pytest.raises(ValidationError):
        EvidencePack.model_validate(raw)


def test_question_sha_consistency() -> None:
    question = "TTF-1 có dương tính không?"
    raw = _pack()
    raw["input"]["intent"] = "follow_up"
    raw["input"]["question"] = question
    raw["input"]["question_sha256"] = hashlib.sha256(question.encode("utf-8")).hexdigest()
    parsed = EvidencePack.model_validate(raw)
    assert parsed.input.question_sha256 is not None
    raw["input"]["question_sha256"] = "ff" * 32
    with pytest.raises(ValidationError, match="question_sha256"):
        EvidencePack.model_validate(raw)


def test_url_key_always_present_nullable() -> None:
    hashed = _hashed()
    assert "url" in hashed["items"][0]["metadata"]
    raw = _pack()
    raw["items"][0]["metadata"]["url"] = None
    parsed = EvidencePack.model_validate(raw)
    assert dump_pack(parsed.with_hash())["items"][0]["metadata"]["url"] is None
    raw["items"][0]["metadata"]["url"] = "http://example.org/plain"
    with pytest.raises(ValidationError, match="https"):
        EvidencePack.model_validate(raw)


def test_synthetic_flag_is_strict_bool() -> None:
    raw = _pack()
    raw["items"][0]["flags"]["synthetic"] = "true"
    with pytest.raises(ValidationError):
        EvidencePack.model_validate(raw)


def test_mode_serialised_only_when_not_hybrid() -> None:
    hybrid = _hashed()
    assert "mode" not in hybrid["retriever"]
    raw = _pack()
    raw["retriever"]["mode"] = "vector_only"
    parsed = EvidencePack.model_validate(raw)
    assert dump_pack(parsed.with_hash())["retriever"]["mode"] == "vector_only"
    raw["retriever"]["mode"] = "hybrid"
    parsed = EvidencePack.model_validate(raw)
    assert "mode" not in dump_pack(parsed.with_hash())["retriever"]


def test_assert_backed_facts() -> None:
    assert_backed_facts(_hashed())
    assert_backed_facts(EvidencePack.model_validate(_hashed()))
    bad: dict = {"items": [{"key": "E1"}], "kg": {"facts": [{"edge_id": "e1", "evidence": ["E2"]}]}}
    with pytest.raises(BackedFactsInvariantError):
        assert_backed_facts(bad)
    empty: dict = {"items": [{"key": "E1"}], "kg": {"facts": [{"edge_id": "e1", "evidence": []}]}}
    with pytest.raises(BackedFactsInvariantError):
        assert_backed_facts(empty)
    assert BackedFactsInvariantError.error_code == "grounding_failed"


# ------------------------------------------------------- content hash + I/O


def test_content_sha_excludes_timings() -> None:
    first = _hashed()
    second = _hashed()
    assert first["content_sha256"] == pack_content_sha256(first)
    assert first["content_sha256"] == second["content_sha256"]
    altered = dict(second)
    altered["timings_ms"] = {key: 99.0 for key in second["timings_ms"]}
    assert pack_content_sha256(altered) == first["content_sha256"]
    assert canonical_json_bytes(altered) != canonical_json_bytes(second)


def test_dump_load_roundtrip() -> None:
    hashed = _hashed()
    assert load_pack(hashed).with_hash().content_sha256 == hashed["content_sha256"]
    tampered = dict(hashed)
    tampered["items"] = [dict(item, text="edited") for item in tampered["items"]]
    with pytest.raises(ValueError, match="content_sha256"):
        load_pack(tampered)


def test_evidence_io_roundtrip_order_and_checksum_parity(tmp_path: Path) -> None:
    summary = _hashed("summary")
    next_steps = _hashed("next_steps")
    target = tmp_path / "evidence.json"
    returned = write_evidence_json(target, [next_steps, summary])
    on_disk = target.read_bytes()
    assert returned == hashlib.sha256(on_disk).hexdigest()
    assert returned == hashlib.sha256(evidence_json_bytes([next_steps, summary])).hexdigest()
    assert json.loads(on_disk.decode("utf-8"))[0]["input"]["intent"] == "summary"
    packs = read_evidence_json(target)
    assert [pack["input"]["intent"] for pack in packs] == ["summary", "next_steps"]
    assert packs[0]["content_sha256"] == summary["content_sha256"]
    # An edited pack on disk is rejected.
    edited = [dict(pack) for pack in json.loads(on_disk.decode("utf-8"))]
    edited[0]["items"][0]["text"] = "edited display text"
    target.write_bytes(canonical_json_bytes(edited))
    with pytest.raises(ValueError, match="content_sha256"):
        read_evidence_json(target)
    # A reordered array is rejected.
    target.write_bytes(canonical_json_bytes([summary, next_steps][::-1]))
    with pytest.raises(ValueError, match="canonical intent order"):
        read_evidence_json(target)
    # An expected-sha mismatch is rejected.
    write_evidence_json(target, [summary, next_steps])
    with pytest.raises(ValueError, match="expected"):
        read_evidence_json(target, expected_sha256="ff" * 32)
    assert read_evidence_json(target, expected_sha256=returned)[0]["input"]["intent"] == "summary"


def test_evidence_json_bytes_rejects_bad_packs() -> None:
    summary = _hashed("summary")
    with pytest.raises(ValueError, match="at most one pack per intent"):
        evidence_json_bytes([summary, _hashed("summary")])
    wrong = dict(summary)
    wrong["content_sha256"] = "ff" * 32
    with pytest.raises(ValueError, match="content_sha256"):
        evidence_json_bytes([wrong])
    shuffled = dict(summary)
    shuffled["items"] = list(reversed(shuffled["items"]))
    for position, item in enumerate(shuffled["items"], start=1):
        item = dict(item)
        item["key"] = f"E{position}"
        shuffled["items"][position - 1] = item
    # Keys were renumbered to stay contiguous: order is now by chunk, still canonical.
    shuffled = {**shuffled, "content_sha256": pack_content_sha256(shuffled)}
    evidence_json_bytes([shuffled])
    misordered = dict(summary)
    misordered["items"] = list(reversed(misordered["items"]))
    misordered = {**misordered, "content_sha256": pack_content_sha256(misordered)}
    with pytest.raises(ValueError, match="contiguous E-key"):
        evidence_json_bytes([misordered])
    bad_drops = dict(summary)
    bad_drops["dropped"] = list(reversed(bad_drops["dropped"]))
    bad_drops = {**bad_drops, "content_sha256": pack_content_sha256(bad_drops)}
    with pytest.raises(ValueError, match="stage then chunk"):
        evidence_json_bytes([bad_drops])


def test_write_is_atomic_and_returns_file_sha(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "evidence.json"
    summary = _hashed("summary")
    returned = write_evidence_json(target, [summary])
    assert target.read_bytes() == evidence_json_bytes([summary])
    assert returned == hashlib.sha256(target.read_bytes()).hexdigest()
    leftovers = [path for path in target.parent.iterdir() if path.name != "evidence.json"]
    assert leftovers == []


def test_evidence_io_is_stdlib_only() -> None:
    code = (
        "import sys; import wsi_ai.evidence_io; "
        "bad = [m for m in ('pydantic', 'wsi_ai.retrieval') if m in sys.modules]; "
        "assert not bad, f'heavy import: {bad}'"
    )
    env = {key: value for key, value in os.environ.items() if not key.startswith("WSI_")}
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    result = subprocess.run(
        [sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr[-2000:]


def test_no_local_paths_or_internal_ids() -> None:
    from wsi_ai.privacy import scan_public_payload

    hashed = _hashed()
    findings = scan_public_payload(hashed, url_fields={"url"}, forbid_internal_ids=True)
    assert findings == []
    leaked = _hashed()
    leaked["items"][0]["text"] = "see slide_aaaaaaaaaaaaaaaa for the region"
    assert scan_public_payload(leaked, url_fields={"url"}, forbid_internal_ids=True) != []
