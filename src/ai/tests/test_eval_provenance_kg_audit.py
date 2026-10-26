"""Citation provenance audit: C1-C3, scopes, the exit-3 gate and the index-registry audit (17-28; D-41, D-42, D-04).

Everything runs on the synthetic retrieval corpus (``build_synthetic_index``) and Phase 13's scripted ``FakeProvider``;
nothing contacts Ollama, opens a production store or writes under ``data/``.

Synthetic-honesty note: these tests prove the audit's wiring and its error detection on planted defects. They say
nothing about the quality of any real answer and must never be cited as performance evidence.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("qdrant_client")

from test_eval_conditions import SYNTHETIC_ENV, TEMPLATES_YAML, _result
from wsi_ai.evaluation import conditions, provenance_audit
from wsi_ai.evidence_io import write_evidence_json
from wsi_ai.generation.audit import AuditStore
from wsi_ai.generation.config import GenerationSettings
from wsi_ai.generation.fake_provider import FakeProvider
from wsi_ai.generation.pipeline import GenerationRequest, run_generation
from wsi_ai.retrieval.config import RetrievalSettings, RetrieverConfig
from wsi_ai.retrieval.embedding import make_query_embedder
from wsi_ai.retrieval.index import open_rag_index
from wsi_ai.retrieval.testing.synthetic import build_synthetic_index
from wsi_ai.runtime.paths import repo_root

KNOWLEDGE_DIR = repo_root() / "knowledge"


@dataclass(frozen=True)
class Synth:
    """The synthetic world: the built index, a knowledge dir copy with query templates, and the opened index."""

    index_id: str
    indexes_dir: Path
    knowledge_dir: Path
    rag: Any
    embedder: Any

    @property
    def index_dir(self) -> Path:
        return self.indexes_dir / self.index_id


@pytest.fixture(scope="module")
def synth(tmp_path_factory: pytest.TempPathFactory) -> Synth:
    built = build_synthetic_index(tmp_path_factory.mktemp("prov-synth"), activate=True)
    knowledge_dir = tmp_path_factory.mktemp("prov-knowledge") / "knowledge"
    shutil.copytree(built.knowledge_dir, knowledge_dir)
    (knowledge_dir / "queries").mkdir(parents=True, exist_ok=True)
    (knowledge_dir / "queries" / "templates.yaml").write_text(TEMPLATES_YAML, encoding="utf-8")
    settings = RetrievalSettings.from_env(SYNTHETIC_ENV, indexes_dir=built.indexes_dir, knowledge_dir=knowledge_dir)
    rag = open_rag_index(settings, built.index_id)
    embedder = make_query_embedder(
        dict(rag.manifest.embedder), host="http://127.0.0.1:11434", timeout_s=30, environ=SYNTHETIC_ENV
    )
    return Synth(built.index_id, built.indexes_dir, knowledge_dir, rag, embedder)


def _generation_settings(root: Path) -> GenerationSettings:
    return GenerationSettings(
        provider="fake",
        fake_scenario="normal",
        allow_fake_llm=True,
        assistant_dir=root / "assistant",
        knowledge_dir=KNOWLEDGE_DIR,
    )


def _write_run(synth: Synth, run_dir: Path, modes: dict[str, str]) -> None:
    """Generate one output per ``{condition: mode}`` into the run-dir layout the audit reads (FakeProvider, test only)."""
    for condition, mode in modes.items():
        retriever = conditions.ModeRetriever(synth.rag, synth.embedder, mode=mode, config=RetrieverConfig(similarity_floor=0.0))
        settings = _generation_settings(run_dir / condition)
        outcome = run_generation(
            GenerationRequest(kind="insight", language="en", inference_result=_result(), allow_fake_llm=True),
            retriever=retriever,
            provider=FakeProvider("normal", allow_fake_llm=True),
            audit=AuditStore(settings.audit_db),
            settings=settings,
        )
        assert outcome.outcome == "generated", (condition, outcome.outcome_detail)
        out_id = f"out_{condition}"
        answer_rel = f"generation/{condition}/answers/{out_id}.json"
        (run_dir / answer_rel).parent.mkdir(parents=True, exist_ok=True)
        (run_dir / answer_rel).write_text(json.dumps(outcome.answer.model_dump(mode="json")), encoding="utf-8")
        write_evidence_json(provenance_audit.default_evidence_path(run_dir, "generation", condition, out_id), outcome.evidence_packs)
        row = {"out_id": out_id, "condition": condition, "index_id": synth.index_id, "outcome": outcome.outcome, "answer_path": answer_rel}
        with (run_dir / "generation" / condition / "outputs.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row) + "\n")


@pytest.fixture(scope="module")
def clean_run(synth: Synth, tmp_path_factory: pytest.TempPathFactory) -> Path:
    run_dir = tmp_path_factory.mktemp("prov-run")
    _write_run(synth, run_dir, {"R3": "hybrid", "R1": "vector_only"})
    return run_dir


def _audit_main(synth: Synth, citations: list[provenance_audit.Citation], index_dir: Path | None = None) -> provenance_audit.ScopeResult:
    return provenance_audit.audit_scope(
        "main", citations, index_dir=index_dir or synth.index_dir, knowledge_dir=synth.knowledge_dir, allow_fixtures=True
    )


# ----------------------------------------------------------------------------- Task 1: C1-C3 tracer


def test_clean_synthetic_store_zero_errors(synth: Synth, clean_run: Path) -> None:
    """D-41: outputs generated over the synthetic index audit with zero errors, every citation checked by C1-C3."""
    citations = provenance_audit.collect_run_citations(clean_run)
    assert {c.out_id for c in citations} == {"out_R3", "out_R1"}
    assert len(citations) >= 2

    result = _audit_main(synth, citations)
    assert result.errors == [], result.errors
    for check in provenance_audit.IMPLEMENTED_CHECKS:
        assert result.checks[check] == {"checked": len(citations), "errors": 0, "status": "checked"}

    path = provenance_audit.write_audit(clean_run, [result])
    data = json.loads(path.read_text(encoding="utf-8"))
    assert path == clean_run / "provenance" / "audit.json"
    assert data["schema"] == provenance_audit.AUDIT_SCHEMA
    assert data["n_citations"] == len(citations)
    assert data["errors"] == [] and data["errors_total"] == 0
    main = data["scopes"]["main"]
    assert main["errors_total"] == 0
    assert main["index_id"] == synth.index_id
    assert {check: main["checks"][check]["checked"] for check in ("C1", "C2", "C3")} == dict.fromkeys(("C1", "C2", "C3"), len(citations))
    # C4/C5 come with 17-29: unchecked is recorded as unchecked, and a scope with an unchecked check proves nothing.
    assert main["checks"]["C4"]["status"] == main["checks"]["C5"]["status"] == "not_checked"
    assert main["zero_error_proven"] is False and data["zero_error_proven"] is False
    assert set(data["sources"]) <= {"synthetic_guideline_a", "synthetic_review_b", "synthetic_glossary_c", "synthetic_patient_vi_d"}
    assert sum(row["n_citations"] for row in data["sources"].values()) == len(citations)


def test_fabricated_citation_detected(synth: Synth, clean_run: Path) -> None:
    """C1: a cite to an evidence key absent from the answer, and one whose chunk is not in evidence.json, are fabricated."""
    citations = provenance_audit.collect_run_citations(clean_run)
    no_entry = replace(citations[0], out_id="no_entry", n=99, cite="E99", chunk_id=None)
    off_evidence = replace(citations[0], out_id="off_evidence", chunk_id="chk_0123456789abcdef")
    result = _audit_main(synth, [citations[0], no_entry, off_evidence])

    assert result.checks["C1"] == {"checked": 3, "errors": 2, "status": "checked"}
    assert {(row["out_id"], row["code"]) for row in result.errors} == {
        ("no_entry", "fabricated_citation"),
        ("off_evidence", "fabricated_citation"),
    }
    # A citation without an evidence item is not compared further: only the clean one reaches C2 and C3.
    assert result.checks["C2"]["checked"] == result.checks["C3"]["checked"] == 1


def test_missing_evidence_file_is_an_error_not_a_pass(synth: Synth, clean_run: Path, tmp_path: Path) -> None:
    """A turn without a readable evidence.json cannot be traced and never passes."""
    citations = provenance_audit.collect_run_citations(clean_run)
    absent = replace(citations[0], evidence_path=tmp_path / "nope" / "evidence.json")
    unrecorded = replace(citations[0], evidence_path=None)
    result = _audit_main(synth, [absent, unrecorded])
    assert [row["code"] for row in result.errors] == ["evidence_unavailable", "evidence_unavailable"]


def test_chunk_hash_mismatch_detected(synth: Synth, clean_run: Path, tmp_path: Path) -> None:
    """C3: an edited chunk text in a copy of chunks.jsonl breaks the hash chain and the chunk id."""
    citations = provenance_audit.collect_run_citations(clean_run)
    target = citations[0].chunk_id
    copy = tmp_path / synth.index_id
    shutil.copytree(synth.index_dir, copy)
    lines = (copy / "chunks.jsonl").read_text(encoding="utf-8").splitlines()
    edited = []
    for line in lines:
        row = json.loads(line)
        if row["chunk_id"] == target:
            row["text"] = row["text"] + " (edited)"
        edited.append(json.dumps(row, sort_keys=True, ensure_ascii=False))
    (copy / "chunks.jsonl").write_text("\n".join(edited) + "\n", encoding="utf-8")

    result = _audit_main(synth, citations, index_dir=copy)
    assert {row["code"] for row in result.errors} == {"row_text_sha256_mismatch", "chunk_id_mismatch"}
    # Only the edited chunk is flagged, only by C3; citations of untouched chunks still pass.
    assert {row["chunk_id"] for row in result.errors} == {target}
    assert {row["check"] for row in result.errors} == {"C3"}
