"""Chunk-payload tracer: schema validators and one section run end to end (KB-04, 11-18 Task 1).

A three-paragraph section under max becomes one ``ChunkSpan`` and one
self-verifying ``ChunkPayload`` whose text, hashes and chunk id recompute;
the dosage flag, first-party consistency, fixture-synthetic rule and the
payload/registry vocabulary pins hold.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from wsi_ai.knowledge import chunking as chunking_mod
from wsi_ai.knowledge import payload as payload_mod
from wsi_ai.knowledge import registry as registry_mod
from wsi_ai.knowledge.canonical import sha256_hex
from wsi_ai.knowledge.ids import compute_chunk_id, compute_doc_id
from wsi_ai.knowledge.normalizers.model import RawBlock, assemble_doc
from wsi_ai.knowledge.payload import (
    TOPICS,
    ChunkFlags,
    ChunkPayload,
    Citation,
    PayloadLicence,
)
from wsi_ai.knowledge.registry import (
    Attribution,
    Licence,
    Permissions,
    Pin,
    RegistryFile,
    SnapshotEntry,
    SourceFlags,
)

SOURCE_SHA = "ab" * 32
LABELS = ("LUAD", "LUSC")
RETRIEVED_AT = "2026-03-04T05:06:07Z"
CITATION_TEMPLATE = "{section} ({source_version}). {url}. Retrieved {retrieved_at:%Y-%m-%d}."
DOCUMENT_TEMPLATE = "{title} — {section_path}\n\n{text}"


def _permissions() -> Permissions:
    return Permissions(
        store=True,
        index=True,
        display_excerpt=True,
        display_translation=True,
        ground_llm=True,
        quote_in_repo=True,
        commercial=True,
    )


def _pin() -> Pin:
    return Pin(
        source_version="v1",
        method="http",
        url="https://example.org/guide",
        raw_file="guide.html",
        sha256=SOURCE_SHA,
        bytes=128,
        retrieved_at=RETRIEVED_AT,
        pinned_by="student",
        pinned_at=RETRIEVED_AT,
    )


def _snapshot(**overrides) -> SnapshotEntry:
    values: dict = {
        "source_id": "guide_src",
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
        "licence": Licence(
            id="CC-BY-4.0",
            url="https://creativecommons.org/licenses/by/4.0/",
            permissions=_permissions(),
        ),
        "display_allowed": True,
        "attribution": Attribution(
            citation=CITATION_TEMPLATE, credit_line="Example Org"
        ),
        "first_party": False,
        "flags": SourceFlags(synthetic=False),
        "source_sha256": SOURCE_SHA,
        "retrieved_at": RETRIEVED_AT,
        "fetch": _pin(),
    }
    values.update(overrides)
    return SnapshotEntry(**values)


def _registry() -> RegistryFile:
    return RegistryFile(
        schema_version="sources/1.0",
        corpus_id="test_corpus",
        corpus_version="2026.10.1",
        labels=LABELS,
        sources=(),
    )


TEXT = "Lung tumours with gland formation read as adenocarcinoma."


def _payload_kwargs(**overrides) -> dict:
    values: dict = {
        "chunk_id": compute_chunk_id("guide_src", ["Guide", "Symptoms"], TEXT, 1),
        "chunk_ordinal": 0,
        "doc_id": compute_doc_id("guide_src", SOURCE_SHA),
        "source_id": "guide_src",
        "source_version": "v1",
        "source_sha256": SOURCE_SHA,
        "publication_year": 2024,
        "section": "Symptoms",
        "guideline_context": "Test guideline — Guide",
        "citation": Citation(
            text="Guide > Symptoms (v1). https://example.org/guide. Retrieved 2026-03-04.",
            locator="Guide > Symptoms",
        ),
        "title": "Test Guide",
        "publisher": "Example Org",
        "url": "https://example.org/guide",
        "section_path": ["Guide", "Symptoms"],
        "merged_sections": [],
        "licence": PayloadLicence(
            id="CC-BY-4.0",
            display_allowed=True,
            display_translation=True,
            attribution="Example Org",
        ),
        "retrieved_at": RETRIEVED_AT,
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
        "normalizer_version": "norm-1.0.0",
        "flags": ChunkFlags(
            synthetic=False,
            contains_dosage=False,
            first_party=False,
            undersized=False,
        ),
        "dup_index": 1,
    }
    values.update(overrides)
    return values


def _three_paragraph_doc():
    paragraphs = [
        "Persistent cough and haemoptysis raise suspicion for lung cancer in clinic. "
        "Imaging follows the referral pathway without delay for these patients.",
        "Adenocarcinoma often grows at the lung periphery with gland formation. "
        "Biopsy confirms the subtype before any treatment planning begins.",
        "Immunohistochemistry with TTF-1 and p40 separates adenocarcinoma from "
        "squamous tumours. Molecular testing then guides the care pathway.",
    ]
    kept = [
        (RawBlock(("Guide", "Symptoms"), "heading", "Symptoms"), "overview", ["LUAD"])
    ]
    for paragraph in paragraphs:
        kept.append(
            (
                RawBlock(("Guide", "Symptoms"), "paragraph", paragraph),
                "overview",
                ["LUAD"],
            )
        )
    return assemble_doc(
        source_id="guide_src",
        source_version="v1",
        source_sha256=SOURCE_SHA,
        format="markdown",
        profile=None,
        rules_fingerprint="00" * 32,
        language="en",
        title="Test Guide",
        kept=kept,
        stats={},
    ), paragraphs


# ---------------------------------------------------------------- validator tests


def test_extra_forbidden() -> None:
    with pytest.raises(ValidationError):
        ChunkPayload(**_payload_kwargs(extra_field="nope"))
    with pytest.raises(ValidationError):
        ChunkFlags(
            synthetic=False,
            contains_dosage=False,
            first_party=False,
            undersized=False,
            extra_flag=True,  # type: ignore[call-arg]
        )


def test_contains_dosage_literal_false() -> None:
    with pytest.raises(ValidationError):
        ChunkFlags(
            synthetic=False,
            contains_dosage=True,  # type: ignore[arg-type]
            first_party=False,
            undersized=False,
        )
    flags = ChunkFlags(
        synthetic=False, contains_dosage=False, first_party=False, undersized=False
    )
    assert flags.contains_dosage is False


def test_hashes_and_chunk_id_recompute() -> None:
    assert ChunkPayload(**_payload_kwargs())
    with pytest.raises(ValidationError):
        ChunkPayload(**_payload_kwargs(text=TEXT + " altered"))
    with pytest.raises(ValidationError):
        ChunkPayload(**_payload_kwargs(text_sha256="00" * 32))
    with pytest.raises(ValidationError):
        ChunkPayload(**_payload_kwargs(chunk_id="chk_" + "00" * 8))
    # dup_index 2 with the dup-1 id is rejected; the dup-2 id is accepted.
    with pytest.raises(ValidationError):
        ChunkPayload(**_payload_kwargs(dup_index=2))
    dup2 = _payload_kwargs(
        dup_index=2,
        chunk_id=compute_chunk_id("guide_src", ["Guide", "Symptoms"], TEXT, 2),
    )
    assert ChunkPayload(**dup2).dup_index == 2


def test_first_party_flag_consistency() -> None:
    with pytest.raises(ValidationError):
        ChunkPayload(**_payload_kwargs(flags=ChunkFlags(
            synthetic=False,
            contains_dosage=False,
            first_party=True,
            undersized=False,
        )))
    with pytest.raises(ValidationError):
        ChunkPayload(**_payload_kwargs(evidence_type="project_statement"))
    ok = _payload_kwargs(
        evidence_type="project_statement",
        url=None,
        flags=ChunkFlags(
            synthetic=False,
            contains_dosage=False,
            first_party=True,
            undersized=False,
        ),
    )
    assert ChunkPayload(**ok).flags.first_party is True


def test_fixture_prefix_forces_synthetic_flag() -> None:
    for source_id in ("synthetic_demo", "evalfixture_demo"):
        with pytest.raises(ValidationError):
            ChunkPayload(**_payload_kwargs(source_id=source_id))
        accepted = _payload_kwargs(
            source_id=source_id,
            chunk_id=compute_chunk_id(source_id, ["Guide", "Symptoms"], TEXT, 1),
            flags=ChunkFlags(
                synthetic=True,
                contains_dosage=False,
                first_party=False,
                undersized=False,
            ),
        )
        assert ChunkPayload(**accepted).flags.synthetic is True


def test_topics_superset_of_phase12_templates() -> None:
    # Pinned from 12 D-15: the summary and next_steps template topic lists.
    assert {"overview", "histopathology", "ihc", "care_pathway"} <= set(TOPICS)
    assert {
        "care_pathway",
        "ihc",
        "molecular_testing",
        "pdl1",
        "staging_workup",
        "referral_mdt",
    } <= set(TOPICS)


def test_section_topics_equal_payload_topics() -> None:
    assert registry_mod.SECTION_TOPICS == payload_mod.TOPICS
    assert payload_mod.EVIDENCE_TYPES is registry_mod.EVIDENCE_TYPES


# ------------------------------------------------------------- end-to-end tracer


def test_single_run_one_chunk_end_to_end() -> None:
    doc, paragraphs = _three_paragraph_doc()
    spans = chunking_mod.chunk_document(doc)
    assert len(spans) == 1
    span = spans[0]
    assert span.section_path == ["Guide", "Symptoms"]
    assert span.merged_sections == []
    assert doc.full_text[span.char_start : span.char_end] == "\n\n".join(paragraphs)

    (payload,) = chunking_mod.build_payloads(
        doc,
        spans,
        snapshot=_snapshot(),
        registry_file=_registry(),
        document_template=DOCUMENT_TEMPLATE,
    )
    assert payload.text == doc.full_text[span.char_start : span.char_end]
    assert payload.text_sha256 == sha256_hex(payload.text.encode("utf-8"))
    assert (
        payload.chunk_id
        == compute_chunk_id("guide_src", ["Guide", "Symptoms"], payload.text, 1)
    )
    assert payload.chunk_ordinal == 0
    assert payload.dup_index == 1
    assert payload.doc_id == doc.doc_id
    assert payload.section == "Symptoms"
    assert payload.guideline_context == "Test guideline — Guide"
    assert payload.citation.locator == "Guide > Symptoms"
    assert payload.flags.first_party is False
    assert payload.flags.synthetic is False
    assert payload.flags.contains_dosage is False
