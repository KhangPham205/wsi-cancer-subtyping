"""Generation conditions: ModeRetriever, optional-condition status, R0, NOROUTER (17-21, D-22, D-23, D-34).

Everything here runs on the synthetic retrieval corpus (``build_synthetic_index``) and Phase 13's scripted
``FakeProvider``; nothing contacts Ollama or opens a production store.

Synthetic-honesty note: these tests prove wiring only (which retriever mode reaches Phase 12, that the Phase 13
protocol is satisfied, that attribution resolves through the wrapped index's snapshot).  They assert nothing about
retrieval or generation quality and must never be cited as performance evidence.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("qdrant_client")

from wsi_ai.evaluation import conditions
from wsi_ai.generation.attribution import RegistrySnapshotResolver
from wsi_ai.generation.audit import AuditStore
from wsi_ai.generation.config import GenerationSettings
from wsi_ai.generation.fake_provider import FakeProvider
from wsi_ai.generation.pipeline import GenerationRequest, Retriever, run_generation
from wsi_ai.retrieval.config import RetrievalSettings, RetrieverConfig
from wsi_ai.retrieval.embedding import make_query_embedder
from wsi_ai.retrieval.index import open_rag_index
from wsi_ai.retrieval.retriever import GraphRAGRetriever
from wsi_ai.retrieval.testing.synthetic import build_synthetic_index, make_index
from wsi_ai.runtime.paths import repo_root

FIXTURES = Path(__file__).parent / "fixtures" / "generation"
KNOWLEDGE_DIR = repo_root() / "knowledge"
SYNTHETIC_ENV = {"WSI_ALLOW_SYNTHETIC_CORPUS": "1"}

#: Query templates matching the topics of the 4-source synthetic corpus (a copy of the Phase 12 retriever-test
#: fixture: the production templates need topics the synthetic index does not carry).
TEMPLATES_YAML = """\
schema_version: "query-templates/1.0"
qf_version: "qf-1.0.0"
relation_priority: {is_a: 1, confirmed_by: 1, has_feature: 2, marker_positive: 2, typically_tested_for: 2, referred_to: 3, next_step: 3, marker_negative: 4}
intents:
  summary:
    topics: [overview, histopathology, ihc, care_pathway]
    relations: {is_a: 1, has_feature: 1, marker_positive: 1, confirmed_by: 1}
    pathway_roots: false
    facets:
      - {id: definition, w: 1.0, t: "{label_en}: definition and place among subtypes"}
      - {id: morphology, w: 1.0, t: "{label_en} features seen on microscopy: {kg.has_feature}"}
  next_steps:
    topics: [care_pathway, ihc, molecular_testing, referral_mdt]
    relations: {confirmed_by: 1, typically_tested_for: 1, referred_to: 2, next_step: 3}
    pathway_roots: true
    facets:
      - {id: confirmation, w: 1.0, t: "after finding {label_en}: review and confirmation, {kg.confirmed_by}"}
      - {id: referral, w: 0.8, t: "{label_en}: specialists involved in care: {kg.referred_to}"}
  follow_up:
    topics: "*"
    relations: {"*": 1}
    pathway_roots: false
    facets:
      - {id: anchor, w: 0.7, t: "{label_en}: {linked_entities_en}", requires: linked_entities}
label_overrides: {}
confidence:
  use: only_if_calibrated
  low_band_max: 0.70
  low_band_facet: {id: differential, w: 0.8, intents: [summary, next_steps], t: "distinguishing {label_en} from {other_labels_en} when findings are ambiguous"}
"""


def _result(name: str = "result_trained_fixture.json") -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_bytes())


@pytest.fixture(scope="module")
def synthetic_rag(tmp_path_factory: pytest.TempPathFactory) -> tuple[Any, Any]:
    """The 4-source synthetic index opened through Phase 12's wrapper, plus its fake query embedder."""
    built = build_synthetic_index(tmp_path_factory.mktemp("eval-cond-synth"), activate=True)
    knowledge_dir = tmp_path_factory.mktemp("eval-cond-knowledge") / "knowledge"
    shutil.copytree(built.knowledge_dir, knowledge_dir)
    (knowledge_dir / "queries").mkdir(parents=True, exist_ok=True)
    (knowledge_dir / "queries" / "templates.yaml").write_text(TEMPLATES_YAML, encoding="utf-8")
    settings = RetrievalSettings.from_env(SYNTHETIC_ENV, indexes_dir=built.indexes_dir, knowledge_dir=knowledge_dir)
    rag = open_rag_index(settings, built.index_id)
    embedder = make_query_embedder(
        dict(rag.manifest.embedder), host="http://127.0.0.1:11434", timeout_s=30, environ=SYNTHETIC_ENV
    )
    return rag, embedder


def _floor_zero() -> RetrieverConfig:
    # The default floor (0.40) refuses the synthetic corpus: token-bucket similarities sit near 0.11.
    return RetrieverConfig(similarity_floor=0.0)


def _generation_settings(tmp_path: Path) -> GenerationSettings:
    return GenerationSettings(
        provider="fake",
        fake_scenario="normal",
        allow_fake_llm=True,
        assistant_dir=tmp_path / "assistant",
        knowledge_dir=KNOWLEDGE_DIR,
    )


# ----------------------------------------------------------------------------- Task 1: ModeRetriever


def test_mode_retriever_satisfies_phase13_retriever_protocol(synthetic_rag: tuple[Any, Any]) -> None:
    """F-03: GraphRAGRetriever alone is not a Phase 13 Retriever; ModeRetriever is, with a non-empty snapshot."""
    rag, embedder = synthetic_rag
    bare = GraphRAGRetriever(rag, embedder, config=_floor_zero())
    assert not isinstance(bare, Retriever), "GraphRAGRetriever gained attribution_snapshot: revisit F-03"

    retriever = conditions.ModeRetriever(rag, embedder, mode="hybrid", config=_floor_zero())
    assert isinstance(retriever, Retriever)
    snapshot = retriever.attribution_snapshot()
    assert snapshot["sources"], "the snapshot must carry a non-empty sources mapping"
    assert dict(snapshot) == rag.registry_snapshot.model_dump(mode="json")
    # The pipeline's resolver accepts it (the run_generation call site).
    RegistrySnapshotResolver(snapshot)


def test_mode_retriever_refuses_an_index_without_a_registry_snapshot(synthetic_rag: tuple[Any, Any]) -> None:
    """T-17-21-03: no snapshot, no attribution; never a borrowed or empty one (make_index sets None)."""
    rag, embedder = synthetic_rag
    unattributed = make_index(
        chunks=rag.chunks, vectors=rag.vectors, kg=rag.kg, spec=rag.embedder_spec,
        templates=rag.templates, store=rag.store,
    )
    assert unattributed.registry_snapshot is None
    retriever = conditions.ModeRetriever(unattributed, embedder, mode="hybrid", config=_floor_zero())
    with pytest.raises(ValueError):
        retriever.attribution_snapshot()


def test_mode_retriever_passes_mode(synthetic_rag: tuple[Any, Any]) -> None:
    """D-22: the mode reaches GraphRAGRetriever's config; the caller's config is not mutated."""
    rag, embedder = synthetic_rag
    base = _floor_zero()
    shas = {}
    for mode in ("hybrid", "vector_only", "kg_only"):
        retriever = conditions.ModeRetriever(rag, embedder, mode=mode, config=base)
        assert retriever.mode == mode
        assert retriever.graph_retriever.config.mode == mode
        assert retriever.config == retriever.graph_retriever.config
        assert retriever.graph_retriever.config.similarity_floor == 0.0
        shas[mode] = retriever.index_identity()["retriever_config_sha256"]
    assert base.mode == "hybrid", "the caller's config must not be mutated"
    assert len(set(shas.values())) == 3, "each mode must change the retriever identity"
    assert conditions.RETRIEVAL_MODES == {"R1": "vector_only", "R2": "kg_only", "R3": "hybrid"}
    with pytest.raises(ValueError):
        conditions.ModeRetriever(rag, embedder, mode="oracle")  # type: ignore[arg-type]


def test_mode_retriever_runs_through_run_generation(synthetic_rag: tuple[Any, Any], tmp_path: Path) -> None:
    """Tracer: R3 and R1 generate through Phase 13's real pipeline; attribution resolves via the snapshot."""
    rag, embedder = synthetic_rag
    signatures: dict[str, str] = {}
    for mode in ("hybrid", "vector_only"):
        retriever = conditions.ModeRetriever(rag, embedder, mode=mode, config=_floor_zero())
        settings = _generation_settings(tmp_path / mode)
        provider = FakeProvider("normal", allow_fake_llm=True)
        outcome = run_generation(
            GenerationRequest(kind="insight", language="en", inference_result=_result(), allow_fake_llm=True),
            retriever=retriever,
            provider=provider,
            audit=AuditStore(settings.audit_db),
            settings=settings,
        )
        assert outcome.outcome == "generated", (mode, outcome.outcome_detail)
        assert [pack["status"] for pack in outcome.evidence_packs] == ["ok", "ok"]
        assert len(provider.calls) == 1
        sources = retriever.attribution_snapshot()["sources"]
        assert outcome.answer.evidence, "an answer with evidence rows is the tracer's observable"
        for entry in outcome.answer.evidence:
            assert entry.source_id in sources
            assert entry.title == sources[entry.source_id]["title"]
            assert entry.licence.id == sources[entry.source_id]["licence"]["id"]
        # The identity the pipeline recorded is the wrapped retriever's, mode included.
        assert outcome.identity is not None
        signatures[mode] = outcome.identity.retrieval_signature
        assert signatures[mode] == retriever.index_identity()["retrieval_signature"]
    assert signatures["hybrid"] != signatures["vector_only"]


def test_kg_only_on_a_kg_poor_index_falls_back_without_calling_the_llm(
    synthetic_rag: tuple[Any, Any], tmp_path: Path
) -> None:
    """R2 on the synthetic index finds no evidence: the pipeline's honest no-evidence fallback, zero provider calls."""
    rag, embedder = synthetic_rag
    retriever = conditions.ModeRetriever(rag, embedder, mode="kg_only", config=_floor_zero())
    settings = _generation_settings(tmp_path)
    provider = FakeProvider("normal", allow_fake_llm=True)
    outcome = run_generation(
        GenerationRequest(kind="insight", language="en", inference_result=_result(), allow_fake_llm=True),
        retriever=retriever,
        provider=provider,
        audit=AuditStore(settings.audit_db),
        settings=settings,
    )
    assert outcome.outcome == "fallback"
    assert outcome.outcome_detail == "insufficient_evidence"
    assert provider.calls == []


def test_optional_conditions_recorded_not_run_with_reasons() -> None:
    """D-22 discretion: R3-O, R3-ENPIVOT and R3-DM are 'not run', each with a reason (replaces the oracle-pack test)."""
    assert set(conditions.OPTIONAL_CONDITION_STATUS) == {"R3-O", "R3-ENPIVOT", "R3-DM"}
    assert set(conditions.OPTIONAL_CONDITION_STATUS) == set(conditions.OPTIONAL_CONDITIONS)
    for name, row in conditions.OPTIONAL_CONDITION_STATUS.items():
        assert row["status"] == "not run", name
        assert len(row["reason"]) > 40, name
    assert "provenance" in conditions.OPTIONAL_CONDITION_STATUS["R3-O"]["reason"]
    assert "route_fn" in conditions.OPTIONAL_CONDITION_STATUS["R3-ENPIVOT"]["reason"]
    assert "route_fn" in conditions.OPTIONAL_CONDITION_STATUS["R3-DM"]["reason"]
    assert conditions.CONDITIONS == ("R0", "R1", "R2", "R3")
    assert not set(conditions.CONDITIONS) & set(conditions.OPTIONAL_CONDITIONS)
