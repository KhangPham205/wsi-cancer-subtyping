"""Post-build audits over the packaged synthetic corpus (KB-05, D-38).

Task 1 tracer: a test fixture builds the in-memory artifacts from the prepared
synthetic corpus with ``FakeHashEmbedder`` once per session in tmp; a correct
synthetic build is provably clean on every D-38 audit.  Task 2 plants one
error per audit and proves each audit catches exactly its own failure.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pytest

AI_ROOT = Path(__file__).resolve().parents[1]

FIXTURE_KG = (
    AI_ROOT
    / "wsi_ai"
    / "knowledge"
    / "testing"
    / "corpus"
    / "knowledge"
    / "kg"
    / "synthetic_kb.kg.yaml"
)

#: A fixed valid index id, so the re-embed sample is deterministic.
SYNTHETIC_INDEX_ID = "idx_0123456789abcdef"


@dataclass(frozen=True)
class SyntheticArtifacts:
    """In-memory artifacts of the prepared synthetic corpus (Task 1 helper)."""

    prepared: object
    registry: object
    docs: dict
    chunks: tuple
    vectors: object
    compiled_kg: object
    snapshot: object
    embedder: object
    document_template: str
    index_id: str
    exclusions: dict


def _locator(chunk) -> str:
    locator = " > ".join(chunk.section_path)
    if chunk.merged_sections:
        locator += " > " + "; ".join(chunk.merged_sections)
    return locator


def build_synthetic_artifacts(root: Path) -> SyntheticArtifacts:
    """Prepare, normalise, chunk, compile and fake-embed the synthetic corpus."""
    from wsi_ai.knowledge import kg as kg_mod
    from wsi_ai.knowledge.chunking import ChunkerConfig, build_payloads, chunk_document
    from wsi_ai.knowledge.embedders import EMBEDDER_SPECS, FakeHashEmbedder
    from wsi_ai.knowledge.index_files import SourcesSnapshot
    from wsi_ai.knowledge.normalizers import run as normalize_run
    from wsi_ai.knowledge.registry import load_registry
    from wsi_ai.knowledge.normalizers.model import load_normalized_doc
    from wsi_ai.knowledge.testing.synthetic import prepare_synthetic_knowledge

    prepared = prepare_synthetic_knowledge(root / "kb")
    registry = load_registry(prepared.knowledge_dir, allow_fixtures=True)
    normalize_run.normalize_all_active(
        registry,
        raw_dirs=[prepared.raw_root],
        normalized_dir=prepared.knowledge_data_dir / "normalized",
    )
    template = EMBEDDER_SPECS["fake:hash-v1"].document_template
    docs: dict = {}
    chunks: list = []
    exclusions: dict = {}
    for entry in sorted(registry.active(), key=lambda item: item.source_id):
        doc = load_normalized_doc(
            prepared.knowledge_data_dir, entry.source_id, entry.source_version
        )
        docs[entry.source_id] = doc
        spans = chunk_document(doc, config=ChunkerConfig())
        chunks.extend(
            build_payloads(
                doc,
                spans,
                snapshot=registry.snapshot_entry(entry.source_id),
                registry_file=registry.file,
                document_template=template,
            )
        )
        exclusions_path = (
            prepared.knowledge_data_dir
            / "normalized"
            / entry.source_id
            / entry.source_version
            / "exclusions.json"
        )
        exclusions[entry.source_id] = json.loads(exclusions_path.read_bytes().decode("utf-8"))
    graph = kg_mod.load_kg_file(FIXTURE_KG)
    compiled = kg_mod.compile_kg(graph, registry, docs, chunks)
    embedder = FakeHashEmbedder(
        EMBEDDER_SPECS["fake:hash-v1"], {"WSI_ALLOW_SYNTHETIC_CORPUS": "1"}
    )
    texts = [
        template.format(title=chunk.title, section_path=_locator(chunk), text=chunk.text)
        for chunk in chunks
    ]
    vectors = embedder.embed_documents(texts).vectors
    snapshot = SourcesSnapshot(
        corpus_id=registry.file.corpus_id,
        corpus_version=registry.file.corpus_version,
        labels=list(registry.file.labels),
        sources={
            entry.source_id: registry.snapshot_entry(entry.source_id)
            for entry in sorted(registry.active(), key=lambda item: item.source_id)
        },
    )
    return SyntheticArtifacts(
        prepared=prepared,
        registry=registry,
        docs=docs,
        chunks=tuple(chunks),
        vectors=vectors,
        compiled_kg=compiled,
        snapshot=snapshot,
        embedder=embedder,
        document_template=template,
        index_id=SYNTHETIC_INDEX_ID,
        exclusions=exclusions,
    )


def make_audit_inputs(arts: SyntheticArtifacts, **overrides):
    """An :class:`AuditInputs` over session artifacts (copies for isolation)."""
    from wsi_ai.knowledge.audits import AuditInputs

    values = {
        "index_id": arts.index_id,
        "docs": dict(arts.docs),
        "chunks": list(arts.chunks),
        "vectors": arts.vectors.copy(),
        "compiled_kg": arts.compiled_kg,
        "snapshot": arts.snapshot,
        "synthetic": True,
        "embedder": arts.embedder,
        "document_template": arts.document_template,
    }
    values.update(overrides)
    return AuditInputs(**values)


@pytest.fixture(scope="session")
def synthetic_artifacts(tmp_path_factory: pytest.TempPathFactory) -> SyntheticArtifacts:
    return build_synthetic_artifacts(tmp_path_factory.mktemp("synth_audits"))


# --------------------------------------------------------------------------- Task 1


def test_synthetic_pipeline_all_audits_pass(synthetic_artifacts: SyntheticArtifacts) -> None:
    """A correct synthetic build is clean on every D-38 audit."""
    from wsi_ai.knowledge.audits import failed_audits, run_audits

    results = run_audits(make_audit_inputs(synthetic_artifacts))
    assert results.dosage_chunks == 0
    assert results.instruction_like_chunks == 0
    assert results.registry_errors == 0
    assert results.coverage_gaps == 0
    assert results.kg_resolution.rate == 1.0
    assert results.kg_resolution.quotes > 0
    assert results.reembed.min_cosine is not None
    assert results.reembed.min_cosine >= 1 - 1e-6
    assert results.nli_budget_warnings == []
    assert failed_audits(results) == []
    assert results.passed is True


def test_fixture_source_fully_excluded_warns(
    synthetic_artifacts: SyntheticArtifacts,
) -> None:
    """A vanished fixture source warns instead of failing the registry audit."""
    from wsi_ai.knowledge.audits import run_audits

    arts = synthetic_artifacts
    victim = sorted({chunk.source_id for chunk in arts.chunks})[0]
    keep = [pos for pos, chunk in enumerate(arts.chunks) if chunk.source_id != victim]
    results = run_audits(
        make_audit_inputs(
            arts,
            chunks=[arts.chunks[pos] for pos in keep],
            vectors=arts.vectors[keep],
        )
    )
    assert results.registry_errors == 0
    assert f"fixture_source_fully_excluded:{victim}" in results.warnings
