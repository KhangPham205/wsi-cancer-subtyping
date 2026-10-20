"""The 10 provenance checks: one fixture per reason code plus order (D-26).

Fixtures use real ``ChunkPayload`` / ``SnapshotEntry`` objects (built the
same way as the Phase 11 payload tests) with duck-typed live-registry,
manifest and KG-edge stubs, so every check body runs exactly as production.
"""

from __future__ import annotations

from types import SimpleNamespace

from wsi_ai.knowledge.canonical import sha256_hex
from wsi_ai.knowledge.ids import compute_chunk_id, compute_doc_id
from wsi_ai.knowledge.payload import ChunkFlags, ChunkPayload, Citation, PayloadLicence
from wsi_ai.knowledge.registry import Licence, Permissions, Pin, SnapshotEntry
from wsi_ai.retrieval.fusion import FusedCandidate, KgSignal
from wsi_ai.retrieval.provenance import (
    ALL_REASONS,
    NON_PROVENANCE_REASONS,
    REASON_CODES,
    ProvenanceContext,
    apply_provenance,
    check_provenance,
)

SOURCE_ID = "test_src"
SOURCE_SHA = "ab" * 32
TEXT = "Lung tumours with gland formation read as adenocarcinoma in this clinic. Biopsy confirms the subtype."
QUOTE = "gland formation read as adenocarcinoma"
SECTION_PATH = ["Guide", "Symptoms"]


def _permissions(**overrides) -> Permissions:
    values = {
        "store": True,
        "index": True,
        "display_excerpt": True,
        "display_translation": True,
        "ground_llm": True,
        "quote_in_repo": True,
        "commercial": True,
    }
    values.update(overrides)
    return Permissions(**values)


def _payload_kwargs(**overrides) -> dict:
    values: dict = {
        "schema_version": "chunk-payload/1.0",
        "chunk_id": compute_chunk_id(SOURCE_ID, SECTION_PATH, TEXT, 1),
        "chunk_ordinal": 0,
        "doc_id": compute_doc_id(SOURCE_ID, SOURCE_SHA),
        "source_id": SOURCE_ID,
        "source_version": "v1",
        "source_sha256": SOURCE_SHA,
        "publication_year": 2024,
        "section": "Symptoms",
        "guideline_context": "Test guideline",
        "citation": {"text": "Guide > Symptoms (v1).", "locator": "Guide > Symptoms"},
        "title": "Test Guide",
        "publisher": "Example Org",
        "url": "https://example.org/guide",
        "section_path": list(SECTION_PATH),
        "merged_sections": [],
        "licence": {"id": "CC-BY-4.0", "display_allowed": True, "display_translation": True, "attribution": "Example Org"},
        "retrieved_at": "2026-03-04T05:06:07Z",
        "language": "en",
        "jurisdiction": "US",
        "audience": "patient",
        "evidence_type": "guideline_recommendation",
        "classification_edition": None,
        "topic": "overview",
        "applicable_labels": ["LUAD"],
        "block_types": ["paragraph"],
        "text": TEXT,
        "text_sha256": sha256_hex(TEXT.encode("utf-8")),
        "embed_text_sha256": "cd" * 32,
        "char_start": 0,
        "char_end": len(TEXT),
        "token_count_est": 11,
        "token_count_embedder": None,
        "chunker_version": "1.0.0",
        "normalizer_version": "norm-1.1.0",
        "flags": {"synthetic": False, "contains_dosage": False, "first_party": False, "undersized": False},
        "dup_index": 1,
    }
    values.update(overrides)
    return values


def _snapshot(**overrides) -> SnapshotEntry:
    values: dict = {
        "source_id": SOURCE_ID,
        "status": "active",
        "title": "Test Guide",
        "publisher": "Example Org",
        "url": "https://example.org/guide",
        "format": "markdown",
        "acquisition": "http",
        "language": "en",
        "audience": "patient",
        "jurisdiction": "US",
        "publication_year": 2024,
        "source_version": "v1",
        "evidence_type": "guideline_recommendation",
        "guideline_context": "Test guideline",
        "licence": Licence(id="CC-BY-4.0", permissions=_permissions()),
        "display_allowed": True,
        "source_sha256": SOURCE_SHA,
        "retrieved_at": "2026-03-04T05:06:07Z",
        "fetch": Pin(
            source_version="v1",
            method="http",
            url="https://example.org/guide",
            raw_file="guide.html",
            sha256=SOURCE_SHA,
            bytes=128,
            retrieved_at="2026-03-04T05:06:07Z",
            pinned_by="student",
            pinned_at="2026-03-04T05:06:07Z",
        ),
    }
    values.update(overrides)
    return SnapshotEntry(**values)


def _chunk_id_for(text: str = TEXT, section_path: list[str] | None = None) -> str:
    return compute_chunk_id(SOURCE_ID, section_path or SECTION_PATH, text, 1)


def _kg_edge(edge_id: str, chunk_ids: list[str], items: list | None = None) -> SimpleNamespace:
    return SimpleNamespace(id=edge_id, evidence_chunk_ids=list(chunk_ids), evidence=items or [])


def _kg_item(chunk_ids: list[str], quote: str, start: int, end: int) -> SimpleNamespace:
    return SimpleNamespace(
        chunk_ids=list(chunk_ids), quote=quote, span=SimpleNamespace(start=start, end=end)
    )


class _Ctx:
    """Mutable fixture context: tweak one aspect per test."""

    def __init__(self) -> None:
        self.store = _payload_kwargs()
        self.row = ChunkPayload(**_payload_kwargs())
        self.snapshot = _snapshot()
        self.live_status = "active"
        self.manifest = {
            SOURCE_ID: {"sections": [list(SECTION_PATH)], "doc_length": len(TEXT) + 100}
        }
        self.predicted_label = "LUAD"
        self.allowed_topics = {"overview"}
        self.linked = frozenset()
        self.edges: dict[str, SimpleNamespace] = {}
        self.chunk_id = self.store["chunk_id"]

    def ctx(self) -> ProvenanceContext:
        live = SimpleNamespace(
            get=lambda sid, status=self: (
                SimpleNamespace(status=status.live_status) if sid == SOURCE_ID else None
            )
        )
        return ProvenanceContext(
            snapshot={SOURCE_ID: self.snapshot},
            live_registry=live,
            manifest_sources=self.manifest,
            predicted_label=self.predicted_label,
            allowed_topics=self.allowed_topics,
            question_linked_seeds=self.linked,
            kg_edges=self.edges,
            payloads={self.chunk_id: self.store},
            rows={self.chunk_id: self.row},
        )

    def candidate(self, **overrides) -> FusedCandidate:
        values = {
            "chunk_id": self.chunk_id,
            "fused_rank": 1,
            "fused_score": 0.05,
            "ranks": {"definition": 1},
            "vector": {"definition": 0.9},
            "kg": (),
        }
        values.update(overrides)
        return FusedCandidate(**values)

    def sync_row(self) -> None:
        """Point the chunks row at the current store bytes (dict copy).

        Mutating the store payload without syncing is exactly what check 6
        must refuse, so every test that changes store content below the
        drift check calls this — except the drift test itself.
        """
        self.row = dict(self.store)

    def check(self, candidate: FusedCandidate | None = None):
        return check_provenance(candidate or self.candidate(), self.ctx())


def test_reason_codes_exported() -> None:
    assert REASON_CODES == (
        "source_not_allowlisted",
        "source_revoked",
        "missing_metadata",
        "snippet_hash_mismatch",
        "metadata_inconsistent",
        "section_inconsistent",
        "payload_drift",
        "label_mismatch",
        "topic_not_allowed",
        "dosage_content",
        "kg_evidence_invalid",
    )
    assert NON_PROVENANCE_REASONS == (
        "below_similarity_floor",
        "duplicate_span_overlap",
        "duplicate_near_vector",
        "budget_items",
        "budget_tokens",
        "per_source_cap",
    )
    assert ALL_REASONS == REASON_CODES + NON_PROVENANCE_REASONS


def test_clean_candidate_passes() -> None:
    fix = _Ctx()
    reason, kept = fix.check()
    assert reason is None
    assert kept == ()


def test_source_not_allowlisted() -> None:
    fix = _Ctx()
    fix.snapshot = _snapshot(status="excluded")
    reason, _ = fix.check()
    assert reason == "source_not_allowlisted"


def test_source_not_allowlisted_without_ground_permission() -> None:
    fix = _Ctx()
    fix.snapshot = _snapshot(licence=Licence(id="CC-BY-4.0", permissions=_permissions(ground_llm=False)))
    reason, _ = fix.check()
    assert reason == "source_not_allowlisted"


def test_source_revoked() -> None:
    fix = _Ctx()
    fix.live_status = "revoked"
    reason, _ = fix.check()
    assert reason == "source_revoked"


def test_missing_metadata() -> None:
    fix = _Ctx()
    del fix.store["title"]
    reason, _ = fix.check()
    assert reason == "missing_metadata"


def test_snippet_hash_mismatch() -> None:
    fix = _Ctx()
    fix.store["text_sha256"] = "00" * 32
    reason, _ = fix.check()
    assert reason == "snippet_hash_mismatch"


def test_snippet_chunk_id_mismatch() -> None:
    fix = _Ctx()
    fix.store["chunk_id"] = "chk_" + "00" * 8
    # A wrong id breaks ChunkPayload validation at check 2 with a hash/id
    # location, which defers to check 3.
    reason, _ = fix.check()
    assert reason == "snippet_hash_mismatch"


def test_metadata_inconsistent() -> None:
    fix = _Ctx()
    fix.store["title"] = "A Different Title"
    reason, _ = fix.check()
    assert reason == "metadata_inconsistent"


def test_section_inconsistent_unknown_section() -> None:
    fix = _Ctx()
    fix.store["section_path"] = ["Guide", "Elsewhere"]
    fix.store["chunk_id"] = compute_chunk_id(SOURCE_ID, ["Guide", "Elsewhere"], TEXT, 1)
    fix.chunk_id = fix.store["chunk_id"]
    reason, _ = fix.check()
    assert reason == "section_inconsistent"


def test_section_inconsistent_over_doc_length() -> None:
    fix = _Ctx()
    fix.store["char_end"] = len(TEXT) + 500
    reason, _ = fix.check()
    assert reason == "section_inconsistent"


def test_section_unbounded_without_doc_length() -> None:
    fix = _Ctx()
    fix.store["char_end"] = len(TEXT) + 500
    fix.manifest[SOURCE_ID] = {"sections": [list(SECTION_PATH)], "doc_length": None}
    fix.sync_row()
    reason, _ = fix.check()
    assert reason is None


def test_payload_drift() -> None:
    fix = _Ctx()
    new_text = TEXT + " An extra sentence."
    fix.store["text"] = new_text
    fix.store["text_sha256"] = sha256_hex(new_text.encode("utf-8"))
    fix.store["chunk_id"] = compute_chunk_id(SOURCE_ID, SECTION_PATH, new_text, 1)
    fix.store["char_end"] = len(new_text)
    fix.chunk_id = fix.store["chunk_id"]
    # The row still holds the old bytes: internally consistent, but drifted.
    fix.row = ChunkPayload(**_payload_kwargs())
    ctx = fix.ctx()
    ctx.payloads[fix.chunk_id] = fix.store
    ctx.rows[fix.chunk_id] = fix.row
    reason, _ = check_provenance(fix.candidate(), ctx)
    assert reason == "payload_drift"


def test_label_mismatch() -> None:
    fix = _Ctx()
    fix.store["applicable_labels"] = ["LUSC"]
    fix.sync_row()
    reason, _ = fix.check()
    assert reason == "label_mismatch"


def test_topic_not_allowed() -> None:
    fix = _Ctx()
    fix.store["topic"] = "molecular_testing"
    fix.sync_row()
    reason, _ = fix.check()
    assert reason == "topic_not_allowed"


def test_followup_all_topics_allowed() -> None:
    fix = _Ctx()
    fix.store["topic"] = "molecular_testing"
    fix.sync_row()
    ctx = fix.ctx()
    object.__setattr__(ctx, "allowed_topics", None)
    reason, _ = check_provenance(fix.candidate(), ctx)
    assert reason is None


def test_dosage_content() -> None:
    fix = _Ctx()
    fix.store["flags"] = {"synthetic": False, "contains_dosage": True, "first_party": False, "undersized": False}
    fix.row = dict(fix.store)
    reason, _ = fix.check()
    assert reason == "dosage_content"


def test_kg_evidence_invalid_unknown_chunk() -> None:
    fix = _Ctx()
    fix.edges["e:1"] = _kg_edge("e:1", ["other_chunk"], [_kg_item(["other_chunk"], QUOTE, 0, 10)])
    candidate = fix.candidate(kg=(KgSignal(edge_id="e:1", hop=1, seed="s", path=("s", "a")),), ranks={"kg": 1}, vector={})
    reason, _ = fix.check(candidate)
    assert reason == "kg_evidence_invalid"


def test_kg_evidence_invalid_quote_absent_span_disjoint() -> None:
    fix = _Ctx()
    span = SimpleNamespace(start=len(TEXT) + 10, end=len(TEXT) + 20)
    fix.edges["e:1"] = _kg_edge(
        "e:1", [fix.chunk_id], [SimpleNamespace(chunk_ids=[fix.chunk_id], quote="words absent from the text here", span=span)]
    )
    candidate = fix.candidate(kg=(KgSignal(edge_id="e:1", hop=1, seed="s", path=("s", "a")),), ranks={"kg": 1}, vector={})
    reason, _ = fix.check(candidate)
    assert reason == "kg_evidence_invalid"


def test_kg_signal_stripped_keeps_vector_route() -> None:
    fix = _Ctx()
    fix.edges["e:bad"] = _kg_edge("e:bad", ["other_chunk"])
    candidate = fix.candidate(
        kg=(KgSignal(edge_id="e:bad", hop=1, seed="s", path=("s",)),),
        ranks={"definition": 1, "kg": 2},
        vector={"definition": 0.9},
    )
    survivors, dropped = apply_provenance([candidate], fix.ctx())
    assert dropped == []
    assert len(survivors) == 1
    assert survivors[0].kg == ()
    assert survivors[0].fused_score == candidate.fused_score


def test_first_failing_check_wins() -> None:
    fix = _Ctx()
    fix.store["text_sha256"] = "00" * 32
    fix.store["section_path"] = ["Guide", "Elsewhere"]
    reason, _ = fix.check()
    assert reason == "snippet_hash_mismatch"

    fix = _Ctx()
    fix.store["section_path"] = ["Guide", "Elsewhere"]
    fix.store["chunk_id"] = compute_chunk_id(SOURCE_ID, ["Guide", "Elsewhere"], TEXT, 1)
    fix.chunk_id = fix.store["chunk_id"]
    fix.store["topic"] = "molecular_testing"
    fix.sync_row()
    reason, _ = fix.check()
    assert reason == "section_inconsistent"


def test_label_exception_question_linked_kg_route() -> None:
    fix = _Ctx()
    fix.store["applicable_labels"] = ["LUSC"]
    fix.sync_row()
    start = TEXT.find(QUOTE)
    fix.edges["e:1"] = _kg_edge(
        "e:1", [fix.chunk_id], [_kg_item([fix.chunk_id], QUOTE, start, start + len(QUOTE))]
    )
    fix.linked = frozenset({"node:q"})
    candidate = fix.candidate(
        kg=(KgSignal(edge_id="e:1", hop=1, seed="node:q", path=("node:q", "a")),),
        ranks={"definition": 2, "kg": 1},
        vector={"definition": 0.8},
    )
    reason, kept = fix.check(candidate)
    assert reason is None
    assert kept == candidate.kg


def test_revocation_without_rebuild() -> None:
    fix = _Ctx()
    assert fix.check()[0] is None
    fix.live_status = "revoked"
    assert fix.check()[0] == "source_revoked"
    fix.live_status = "active"
    assert fix.check()[0] is None


def test_missing_row_is_payload_drift() -> None:
    fix = _Ctx()
    ctx = fix.ctx()
    object.__setattr__(ctx, "rows", {})
    reason, _ = check_provenance(fix.candidate(), ctx)
    assert reason == "payload_drift"
