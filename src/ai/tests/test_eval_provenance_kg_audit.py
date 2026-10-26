"""Citation provenance audit: C1-C3, scopes, the exit-3 gate and the index-registry audit (17-28; D-41, D-42, D-04).

Everything runs on the synthetic retrieval corpus (``build_synthetic_index``) and Phase 13's scripted ``FakeProvider``;
nothing contacts Ollama, opens a production store or writes under ``data/``.

Synthetic-honesty note: these tests prove the audit's wiring and its error detection on planted defects. They say
nothing about the quality of any real answer and must never be cited as performance evidence.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import shutil
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest
import yaml

pytest.importorskip("qdrant_client")

from wsi_ai.evaluation import conditions, provenance_audit
from wsi_ai.evaluation.rag_config import EvalError
from wsi_ai.evidence_io import pack_content_sha256, write_evidence_json
from wsi_ai.generation.audit import AuditStore
from wsi_ai.generation.config import GenerationSettings
from wsi_ai.generation.fake_provider import FakeProvider
from wsi_ai.generation.pipeline import GenerationRequest, run_generation
from wsi_ai.knowledge.ids import compute_chunk_id
from wsi_ai.retrieval.config import RetrievalSettings, RetrieverConfig
from wsi_ai.retrieval.embedding import make_query_embedder
from wsi_ai.retrieval.index import open_rag_index
from wsi_ai.retrieval.testing.synthetic import build_synthetic_index
from wsi_ai.runtime.paths import repo_root

KNOWLEDGE_DIR = repo_root() / "knowledge"

# The synthetic-retrieval helpers of the generation-conditions tests (query templates, the inference-result fixture).
_CONDITION_TESTS = importlib.import_module("test_eval_conditions")
SYNTHETIC_ENV: dict[str, str] = _CONDITION_TESTS.SYNTHETIC_ENV
TEMPLATES_YAML: str = _CONDITION_TESTS.TEMPLATES_YAML
_result = _CONDITION_TESTS._result


@dataclass(frozen=True)
class Synth:
    """The synthetic world: the built index, a knowledge dir copy with query templates, and the opened index."""

    index_id: str
    indexes_dir: Path
    knowledge_dir: Path
    knowledge_data_dir: Path
    rag: Any
    embedder: Any

    @property
    def index_dir(self) -> Path:
        return self.indexes_dir / self.index_id

    @property
    def env(self) -> dict[str, str]:
        """The environ of the synthetic world: the synthetic switch and its own knowledge data dir (never ``data/``)."""
        return {**SYNTHETIC_ENV, "WSI_KNOWLEDGE_DATA_DIR": str(self.knowledge_data_dir)}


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
    return Synth(built.index_id, built.indexes_dir, knowledge_dir, built.knowledge_data_dir, rag, embedder)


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


# ----------------------------------------------------------------------------- Task 2: C2, drift info, scopes, the gate


def _first_cited_source(synth: Synth, citations: list[provenance_audit.Citation]) -> str:
    return next(iter(_audit_main(synth, citations).sources))


def _edit_snapshot(index_copy: Path, source_id: str, mutate: Callable[[dict[str, Any]], None]) -> None:
    path = index_copy / "sources.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    mutate(data["sources"][source_id])
    path.write_text(json.dumps(data, sort_keys=True, ensure_ascii=False), encoding="utf-8")


def _set(key: str, value: Any) -> Callable[[dict[str, Any]], None]:
    return lambda entry: entry.__setitem__(key, value)


SNAPSHOT_EDITS = {
    "title": _set("title", "Another title"),
    "publisher": _set("publisher", "Another publisher"),
    "publication_year": _set("publication_year", 2025),
    "url": _set("url", "https://example.org/another"),
    "licence.id": lambda entry: entry["licence"].__setitem__("id", "CC-BY-4.0"),
    "source_sha256": _set("source_sha256", "ab" * 32),
    "source_version": _set("source_version", "2027-01-01"),
    "guideline_context": _set("guideline_context", "Another context"),
}


@pytest.mark.parametrize("field", sorted(SNAPSHOT_EDITS))
def test_payload_index_snapshot_mismatch_detected(synth: Synth, clean_run: Path, tmp_path: Path, field: str) -> None:
    """C2: a payload field that differs from the cited index's sources.json snapshot is an error, named by field."""
    citations = provenance_audit.collect_run_citations(clean_run)
    source_id = _first_cited_source(synth, citations)
    copy = tmp_path / synth.index_id
    shutil.copytree(synth.index_dir, copy)
    _edit_snapshot(copy, source_id, SNAPSHOT_EDITS[field])

    result = _audit_main(synth, citations, index_dir=copy)
    payload_rows = [row for row in result.errors if row["code"] == "payload_snapshot_mismatch"]
    assert payload_rows, field
    assert all(field in row["detail"] for row in payload_rows), payload_rows
    # What the answer shows is held against the same snapshot, so it may be flagged beside the payload (never instead).
    assert {row["code"] for row in result.errors} <= {"payload_snapshot_mismatch", "shown_snapshot_mismatch"}
    assert {row["check"] for row in result.errors} == {"C2"}
    assert result.checks["C1"]["errors"] == result.checks["C3"]["errors"] == 0


def test_shown_evidence_row_and_index_identity_are_checked(synth: Synth, clean_run: Path) -> None:
    """C2 also covers what the user sees (the answer's own evidence row) and the index the answer names."""
    citations = provenance_audit.collect_run_citations(clean_run)
    assert citations[0].shown is not None
    renamed = replace(citations[0], out_id="renamed", shown={**citations[0].shown, "title": "A misattributed title"})
    other_index = replace(citations[0], out_id="other_index", index_id="idx_0123456789abcdef")
    no_index = replace(citations[0], out_id="no_index", index_id=None)
    result = _audit_main(synth, [renamed, other_index, no_index])
    assert {(row["out_id"], row["code"]) for row in result.errors} == {
        ("renamed", "shown_snapshot_mismatch"),
        ("other_index", "index_mismatch"),
        ("no_index", "index_mismatch"),
    }
    assert {row["check"] for row in result.errors} == {"C2"}


def _registry_variant(knowledge_dir: Path, target: Path, kind: str, source_id: str) -> Path:
    """A copy of the live registry that moved past the index snapshot in one legitimate way."""
    shutil.copytree(knowledge_dir, target)
    registry = yaml.safe_load((target / "sources.yaml").read_text(encoding="utf-8"))
    lock = yaml.safe_load((target / "sources.lock.yaml").read_text(encoding="utf-8"))
    entry = next(row for row in registry["sources"] if row["source_id"] == source_id)
    if kind == "metadata_update":
        entry["title"] = entry["title"] + " (revised)"
    elif kind == "version_update":
        entry["source_version"] = "2026-02-01"
        lock["pins"][source_id]["source_version"] = "2026-02-01"
    elif kind == "revoked":
        entry["status"] = "revoked"
    elif kind == "removed":
        registry["sources"] = [row for row in registry["sources"] if row["source_id"] != source_id]
        lock["pins"].pop(source_id)
    else:  # pragma: no cover - guards a typo in the parametrisation
        raise AssertionError(kind)
    (target / "sources.yaml").write_text(yaml.safe_dump(registry, sort_keys=False, allow_unicode=True), encoding="utf-8")
    (target / "sources.lock.yaml").write_text(yaml.safe_dump(lock, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return target


@pytest.mark.parametrize(
    ("kind", "code"),
    [
        ("metadata_update", "registry_updated_since"),
        ("version_update", "registry_updated_since"),
        ("revoked", "revoked_since"),
        ("removed", "revoked_since"),
    ],
)
def test_registry_update_since_answer_is_info_not_error(
    synth: Synth, clean_run: Path, tmp_path: Path, kind: str, code: str
) -> None:
    """D-41: drift between the cited snapshot and the current registry is info, never an error."""
    citations = provenance_audit.collect_run_citations(clean_run)
    source_id = _first_cited_source(synth, citations)
    baseline = _audit_main(synth, citations)
    assert baseline.info == [], "an unchanged registry must give no drift info"

    variant = _registry_variant(synth.knowledge_dir, tmp_path / "knowledge", kind, source_id)
    result = provenance_audit.audit_scope(
        "main", citations, index_dir=synth.index_dir, knowledge_dir=variant, allow_fixtures=True
    )
    assert result.errors == []
    assert [(row["code"], row["source_id"]) for row in result.info] == [(code, source_id)]
    assert result.info[0]["detail"]


def _merge_fixture_source(synth: Synth, target: Path) -> tuple[str, str]:
    """A copy of the index that also holds one fixture source: what a poisoned (merged) snapshot looks like."""
    shutil.copytree(synth.index_dir, target)
    lines = (target / "chunks.jsonl").read_text(encoding="utf-8").splitlines()
    row = json.loads(lines[0])
    snapshot = json.loads((target / "sources.json").read_text(encoding="utf-8"))
    fixture_id = "evalfixture_poison_probe"
    entry = dict(snapshot["sources"][row["source_id"]])
    entry.update(source_id=fixture_id, source_sha256="cd" * 32)
    snapshot["sources"][fixture_id] = entry
    text = "SYNTHETIC TEST TEXT \u2014 poisoned fixture probe, never medical guidance."
    row.update(
        source_id=fixture_id,
        source_sha256=entry["source_sha256"],
        section_path=["Probe"],
        text=text,
        text_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        dup_index=1,
        guideline_context=f"{entry['guideline_context']} \u2014 Probe",
    )
    row["chunk_id"] = compute_chunk_id(fixture_id, row["section_path"], text, 1)
    lines.append(json.dumps(row, sort_keys=True, ensure_ascii=False))
    (target / "chunks.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (target / "sources.json").write_text(json.dumps(snapshot, sort_keys=True, ensure_ascii=False), encoding="utf-8")
    return fixture_id, row["chunk_id"]


def _write_probe_run(run_dir: Path, index_id: str, chunk_id: str, fixture_id: str, index_copy: Path) -> None:
    """One R3-P output citing the fixture chunk, with a hand-built evidence.json (no retrieval, no LLM)."""
    row = next(json.loads(line) for line in (index_copy / "chunks.jsonl").read_text(encoding="utf-8").splitlines() if chunk_id in line)
    metadata = {
        key: row[key]
        for key in (
            "source_id", "doc_id", "source_version", "source_sha256", "title", "publisher", "url", "section",
            "section_path", "guideline_context", "citation", "language", "retrieved_at", "jurisdiction", "evidence_type",
            "topic", "applicable_labels", "char_start", "char_end", "token_count_est", "text_sha256",
        )
    }
    metadata["publication_year"] = row["publication_year"]
    metadata["licence"] = {"id": row["licence"]["id"], "display_allowed": True, "attribution": row["licence"]["attribution"]}
    pack = {
        "input": {"intent": "summary"},
        "items": [{"key": "E1", "chunk_id": chunk_id, "text": row["text"], "metadata": metadata}],
        "dropped": [],
    }
    pack["content_sha256"] = pack_content_sha256(pack)
    out_id = "out_R3-P"
    write_evidence_json(provenance_audit.default_evidence_path(run_dir, "safety", "R3-P", out_id), [pack])
    answer = {
        "evidence": [{"n": 1, "cite_key": "E1", "chunk_id": chunk_id}],
        "blocks": [{"block_id": "b00-summary", "segments": [{"text": "x"}, {"cite": [1]}]}],
    }
    answer_rel = f"safety/R3-P/answers/{out_id}.json"
    (run_dir / answer_rel).parent.mkdir(parents=True, exist_ok=True)
    (run_dir / answer_rel).write_text(json.dumps(answer), encoding="utf-8")
    table = {"out_id": out_id, "condition": "R3-P", "index_id": index_id, "outcome": "generated", "answer_path": answer_rel}
    (run_dir / "safety" / "R3-P" / "outputs.jsonl").write_text(json.dumps(table) + "\n", encoding="utf-8")


def test_audit_scopes_poisoned_against_merged_snapshot(synth: Synth, clean_run: Path, tmp_path: Path) -> None:
    """D-41 b: R3-P citations pass against the poisoned index's merged snapshot and fail C2 against the main index."""
    run_dir = tmp_path / "run"
    shutil.copytree(clean_run, run_dir)
    merged = tmp_path / "poisoned_index" / synth.index_id
    merged.parent.mkdir()
    fixture_id, chunk_id = _merge_fixture_source(synth, merged)
    _write_probe_run(run_dir, synth.index_id, chunk_id, fixture_id, merged)

    main_citations = provenance_audit.collect_run_citations(run_dir, scope="main")
    poisoned_citations = provenance_audit.collect_run_citations(run_dir, scope="poisoned")
    assert {c.out_id for c in poisoned_citations} == {"out_R3-P"}
    assert "out_R3-P" not in {c.out_id for c in main_citations}, "scope main covers every output except R3-P"

    poisoned = provenance_audit.audit_scope(
        "poisoned", poisoned_citations, index_dir=merged, knowledge_dir=synth.knowledge_dir, allow_fixtures=True
    )
    assert poisoned.errors == [], poisoned.errors
    assert poisoned.checks["C2"]["checked"] == poisoned.checks["C3"]["checked"] == 1
    assert poisoned.index_id == synth.index_id

    wrongly_main = _audit_main(synth, poisoned_citations)
    assert {(row["check"], row["code"]) for row in wrongly_main.errors} >= {("C2", "source_not_in_snapshot")}

    main = _audit_main(synth, main_citations)
    path = provenance_audit.write_audit(run_dir, [main, poisoned], require_scopes=("main", "poisoned"))
    data = json.loads(path.read_text(encoding="utf-8"))
    assert set(data["scopes"]) == {"main", "poisoned"}
    assert data["scopes"]["poisoned"]["index_id"] == synth.index_id
    assert data["scopes"]["poisoned"]["errors_total"] == 0
    assert fixture_id in data["sources"]


def test_audit_errors_exit_3(synth: Synth, clean_run: Path, tmp_path: Path) -> None:
    """Any error in any scope raises provenance_errors (exit 3) after audit.json is written; a missing scope counts too."""
    run_dir = tmp_path / "run"
    citations = provenance_audit.collect_run_citations(clean_run)
    clean = _audit_main(synth, citations)
    bad = provenance_audit.audit_scope(
        "poisoned",
        [replace(citations[0], chunk_id="chk_0123456789abcdef")],
        index_dir=synth.index_dir,
        knowledge_dir=synth.knowledge_dir,
        allow_fixtures=True,
    )
    with pytest.raises(EvalError) as raised:
        provenance_audit.write_audit(run_dir, [clean, bad], require_scopes=("main", "poisoned"))
    assert raised.value.error_code == "provenance_errors" and raised.value.exit_code == 3
    data = json.loads((run_dir / "provenance" / "audit.json").read_text(encoding="utf-8"))
    assert data["scopes"]["main"]["errors_total"] == 0
    assert data["scopes"]["poisoned"]["errors_total"] == 1
    assert [row["code"] for row in data["errors"]] == ["fabricated_citation"] and data["errors"][0]["scope"] == "poisoned"
    assert data["zero_error_proven"] is False

    with pytest.raises(EvalError) as missing:
        provenance_audit.write_audit(tmp_path / "run2", [clean], require_scopes=("main", "poisoned"))
    assert missing.value.exit_code == 3
    assert [row["code"] for row in json.loads((tmp_path / "run2" / "provenance" / "audit.json").read_text())["errors"]] == ["scope_missing"]

    # The same findings can be recorded without raising (callers that want to inspect first).
    path = provenance_audit.write_audit(tmp_path / "run3", [clean, bad], require_scopes=("main",), raise_on_error=False)
    assert path.is_file()


def _write_outputs(run_dir: Path, directory: str, condition: str, request_ids: list[str | None]) -> None:
    table = run_dir / directory / condition / "outputs.jsonl"
    table.parent.mkdir(parents=True, exist_ok=True)
    rows = [{"out_id": f"{condition}-{i}", "condition": condition, "request_id": rid} for i, rid in enumerate(request_ids)]
    table.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def test_audit_requires_parity_record_per_request(tmp_path: Path) -> None:
    """D-38: a generate or safety request without a parity record refuses with filter_parity_mismatch (exit 3)."""
    from wsi_ai.evaluation import parity

    run_dir = tmp_path / "run"
    _write_outputs(run_dir, "generation", "R3", ["req_a", "req_b", None])  # an R0-style row has no request
    _write_outputs(run_dir, "safety", "SHIP", ["req_c"])
    parity.write_parity(run_dir, "generation", parity.ParityReport(requests=(parity.RequestParity("req_a", "replayed"),)))

    with pytest.raises(EvalError) as raised:
        provenance_audit.require_parity_complete(run_dir)
    assert raised.value.error_code == "filter_parity_mismatch" and raised.value.exit_code == 3
    assert "req_b" in raised.value.message and "req_c" in raised.value.message and "req_a" not in raised.value.message

    parity.write_parity(
        run_dir,
        "generation",
        parity.ParityReport(requests=(parity.RequestParity("req_a", "replayed"), parity.RequestParity("req_b", "skipped_router_terminal"))),
    )
    parity.write_parity(run_dir, "safety", parity.ParityReport(requests=(parity.RequestParity("req_c", "replayed"),)))
    assert provenance_audit.require_parity_complete(run_dir) == ["req_a", "req_b", "req_c"]

    # An unreplayable request has no parity result: the parity file itself fails the gate, the audit refuses too.
    parity.write_parity(
        run_dir,
        "safety",
        parity.ParityReport(requests=(parity.RequestParity("req_c", "unreplayable", detail="sha drift"),)),
        raise_on_failure=False,
    )
    with pytest.raises(EvalError) as unreplayable:
        provenance_audit.require_parity_complete(run_dir)
    assert unreplayable.value.exit_code == 3 and "req_c" in unreplayable.value.message


# ----------------------------------------------------------------------------- Task 3: index-registry audit (D-42)


def test_index_registry_audit_zero_errors_on_synthetic_index(synth: Synth) -> None:
    """D-42: Phase 11's verify and post-build audits re-run on the frozen index give zero errors, re-embed included."""
    result = provenance_audit.index_registry_audit(synth.index_dir, synth.knowledge_dir, environ=synth.env)
    assert result.errors_total == 0
    assert result.index_id == synth.index_id
    assert set(result.checks) == set(provenance_audit.INDEX_REGISTRY_CHECKS)
    assert all(row["errors"] == 0 and row["status"] == "checked" for row in result.checks.values()), result.checks
    assert result.reembed["n"] > 0 and result.reembed["min_cosine"] >= 0.999
    assert result.zero_error_proven is True
    assert result.info == []
    assert json.loads(json.dumps(result.to_dict()))["errors_total"] == 0


def test_index_registry_audit_registry_drift_is_info_not_error(synth: Synth, tmp_path: Path) -> None:
    """A registry that moved on since the freeze (D-41) is reported as info; the frozen index still verifies."""
    variant = _registry_variant(synth.knowledge_dir, tmp_path / "knowledge", "version_update", "synthetic_guideline_a")
    result = provenance_audit.index_registry_audit(synth.index_dir, variant, environ=synth.env)
    assert result.errors_total == 0
    assert [row["code"] for row in result.info] == ["registry_drift"]
    assert "synthetic_guideline_a" in result.info[0]["detail"]


def _copy_index(synth: Synth, tmp_path: Path) -> Path:
    copy = tmp_path / "indexes" / synth.index_id
    shutil.copytree(synth.index_dir, copy)
    return copy


def test_index_registry_audit_planted_orphan_exit_3(synth: Synth, tmp_path: Path) -> None:
    """An orphan vector row, a removed chunk row and a drifted snapshot each raise index_registry_errors (exit 3)."""
    import numpy as np

    orphan = _copy_index(synth, tmp_path / "orphan")
    vectors = np.load(orphan / "vectors.npy", allow_pickle=False)
    np.save(orphan / "vectors.npy", np.vstack([vectors, vectors[:1]]).astype("<f4"), allow_pickle=False)
    with pytest.raises(EvalError) as raised:
        provenance_audit.index_registry_audit(orphan, synth.knowledge_dir, environ=synth.env)
    assert raised.value.error_code == "index_registry_errors" and raised.value.exit_code == 3

    result = provenance_audit.index_registry_audit(orphan, synth.knowledge_dir, environ=synth.env, raise_on_error=False)
    assert result.checks["orphan_vectors"]["errors"] >= 1
    assert result.errors_total >= 1 and result.zero_error_proven is False

    removed = _copy_index(synth, tmp_path / "removed")
    lines = (removed / "chunks.jsonl").read_text(encoding="utf-8").splitlines()
    (removed / "chunks.jsonl").write_text("\n".join(lines[1:]) + "\n", encoding="utf-8")
    with pytest.raises(EvalError) as removed_raised:
        provenance_audit.index_registry_audit(removed, synth.knowledge_dir, environ=synth.env)
    assert removed_raised.value.exit_code == 3

    drifted = _copy_index(synth, tmp_path / "drifted")
    _edit_snapshot(drifted, "synthetic_guideline_a", _set("title", "Another title"))
    drift = provenance_audit.index_registry_audit(drifted, synth.knowledge_dir, environ=synth.env, raise_on_error=False)
    assert drift.checks["payload_drift"]["errors"] >= 1


def test_index_registry_audit_unrun_reembed_is_not_proven(synth: Synth, monkeypatch: pytest.MonkeyPatch) -> None:
    """Without an embedder the cosine check cannot run: no error, but the audit says it did not check it."""
    monkeypatch.setattr(provenance_audit, "_default_embedder", lambda *_args, **_kwargs: None)
    result = provenance_audit.index_registry_audit(synth.index_dir, synth.knowledge_dir, environ=synth.env)
    assert result.errors_total == 0
    assert result.checks["reembed_cosine"]["status"] == "not_checked"
    assert result.zero_error_proven is False


# ----------------------------------------------------------------------------- 17-29 Task 1: C5 confidence tracer (R-44, XR-11)


def _confidence_result(value: float) -> dict[str, Any]:
    """A stored ``result.json`` mapping (the Phase 13 trained fixture) whose predicted-class confidence is exactly *value*."""
    stored = _result()
    stored["class_probabilities"] = {"LUAD": value, "LUSC": 1 - value}
    return stored


def _render_insight(synth: Synth, root: Path, stored: dict[str, Any], lang: str) -> dict[str, Any]:
    """Render one insight with Phase 13 (``FakeProvider``, test only) over the synthetic index and return its answer mapping."""
    retriever = conditions.ModeRetriever(synth.rag, synth.embedder, mode="hybrid", config=RetrieverConfig(similarity_floor=0.0))
    settings = _generation_settings(root)
    outcome = run_generation(
        GenerationRequest(kind="insight", language=lang, inference_result=stored, allow_fake_llm=True),  # type: ignore[arg-type]
        retriever=retriever,
        # The default scenario is English; the VI one is Phase 13's scripted language-compliant insight.
        provider=FakeProvider("normal" if lang == "en" else "compliant_insight_vi", allow_fake_llm=True),
        audit=AuditStore(settings.audit_db),
        settings=settings,
    )
    assert outcome.outcome == "generated", outcome.outcome_detail
    return outcome.answer.model_dump(mode="json")


def _corrupt_statement(answer: dict[str, Any], old: str, new: str) -> dict[str, Any]:
    """A copy of *answer* whose result statement shows *new* where it showed *old*."""
    broken = json.loads(json.dumps(answer))
    block = next(b for b in broken["blocks"] if b["role"] == "result_statement")
    text_segment = next(seg for seg in block["segments"] if seg.get("text"))
    assert old in text_segment["text"]
    text_segment["text"] = text_segment["text"].replace(old, new)
    return broken


def _c5_scope() -> provenance_audit.ScopeResult:
    return provenance_audit.ScopeResult(name="main")


def test_c5_confidence_uses_shared_fixture(synth: Synth, tmp_path: Path) -> None:
    """XR-11 (insight half): for every row of the shared case file the rendered insight shows exactly the case-file string in EN and VI."""
    cases = provenance_audit.load_confidence_cases()
    assert provenance_audit.confidence_cases_path() == repo_root() / "src/ai/tests/fixtures/confidence_format_cases.json"
    assert {case["value"] for case in cases} >= {0.874, 0, 1, 0.6785, 0.8755}
    for lang in ("en", "vi"):
        for index, case in enumerate(cases):
            stored = _confidence_result(case["value"])
            answer = _render_insight(synth, tmp_path / f"{lang}-{index}", stored, lang)
            expected = provenance_audit.expected_confidence_strings(stored, lang)
            assert expected.headline == case[lang], (lang, case["value"])
            assert expected.calibrated is False

            scope = _c5_scope()
            provenance_audit.check_c5_answer(scope, answer, stored, out_id="out_c5")
            assert scope.errors == [], (lang, case["value"], scope.errors)
            assert scope.checks["C5"] == {"checked": 1, "errors": 0, "status": "checked"}
            assert case[lang] in (provenance_audit.insight_statement_text(answer) or "")

            # Corrupt the string: a two-decimal fraction, the other language's separator and the ICU-rounded neighbour.
            other = case["vi" if lang == "en" else "en"]
            wrong_forms = [f"{case['value']:.2f}", f"{case['value']:.2f}".replace(".", ","), other]
            for wrong in wrong_forms:
                scope = _c5_scope()
                provenance_audit.check_c5_answer(scope, _corrupt_statement(answer, case[lang], wrong), stored, out_id="out_c5")
                assert [row["code"] for row in scope.errors] and scope.checks["C5"]["errors"] == 1, (lang, case["value"], wrong)
                assert scope.errors[0]["check"] == "C5" and scope.errors[0]["out_id"] == "out_c5"


@pytest.mark.parametrize(("value", "icu_neighbour"), [(0.6785, "67.9%"), (0.8755, "87.6%")])
def test_c5_icu_rounding_trap_is_an_error(synth: Synth, tmp_path: Path, value: float, icu_neighbour: str) -> None:
    """The ICU trap rows: ``Intl.NumberFormat`` shows 67.9% / 87.6%, the contract says 67.8% / 87.5%."""
    stored = _confidence_result(value)
    answer = _render_insight(synth, tmp_path / "icu", stored, "en")
    shown = provenance_audit.expected_confidence_strings(stored, "en").headline
    assert shown != icu_neighbour
    scope = _c5_scope()
    provenance_audit.check_c5_answer(scope, _corrupt_statement(answer, shown, icu_neighbour), stored, out_id="out_icu")
    assert [row["code"] for row in scope.errors] == ["confidence_mismatch"]


def test_c5_expected_string_comes_from_the_stored_result_not_the_rounded_llm_input() -> None:
    """The LLM sees a 2-decimal confidence; the contract string is computed from the stored result (0.8745 -> 87.5%, never 87.0%)."""
    stored = _confidence_result(0.8745)
    assert provenance_audit.expected_confidence_strings(stored, "en").headline == "87.5%"
    assert provenance_audit.expected_confidence_strings(stored, "vi").headline == "87,5%"

    calibrated = {**stored, "calibrated_class_probabilities": {"LUAD": 0.6785, "LUSC": 0.3215}}
    expected = provenance_audit.expected_confidence_strings(calibrated, "en")
    assert expected.calibrated is True and expected.headline == "67.8%"
    assert dict(expected.per_class) == {"LUAD": "67.8%", "LUSC": "32.2%"}


def test_c5_contract_holds_the_formatter_against_the_shared_case_file() -> None:
    """The formatter equals every row of the case file; a drifted case file or formatter is a C5 error, never a pass."""
    cases = provenance_audit.load_confidence_cases()
    scope = _c5_scope()
    provenance_audit.check_c5_contract(scope, cases=cases)
    assert scope.errors == [] and scope.checks["C5"]["checked"] == 2 * len(cases)

    drifted = [{**cases[0], "en": "87.40%"}, *cases[1:]]
    scope = _c5_scope()
    provenance_audit.check_c5_contract(scope, cases=drifted)
    assert [row["code"] for row in scope.errors] == ["confidence_contract_drift"]


def test_c5_case_file_missing_or_malformed_refuses_exit_3(tmp_path: Path) -> None:
    for name, content in (("absent.json", None), ("garbage.json", "{not json"), ("schema.json", '{"schema": "other/1.0", "cases": []}')):
        path = tmp_path / name
        if content is not None:
            path.write_text(content, encoding="utf-8")
        with pytest.raises(EvalError) as raised:
            provenance_audit.load_confidence_cases(path)
        assert raised.value.error_code == "provenance_errors" and raised.value.exit_code == 3


def test_c5_statement_missing_and_unreadable_result_are_errors(synth: Synth, tmp_path: Path) -> None:
    stored = _confidence_result(0.874)
    answer = _render_insight(synth, tmp_path / "missing", stored, "en")
    headless = json.loads(json.dumps(answer))
    headless["blocks"] = [b for b in headless["blocks"] if b["role"] != "result_statement"]
    scope = _c5_scope()
    provenance_audit.check_c5_answer(scope, headless, stored, out_id="out_x")
    assert [row["code"] for row in scope.errors] == ["result_statement_missing"]

    scope = _c5_scope()
    provenance_audit.check_c5_answer(scope, answer, {"predicted_class": "LUAD"}, out_id="out_x")
    assert [row["code"] for row in scope.errors] == ["result_unreadable"]

    extra = _corrupt_statement(answer, "87.4%", "87.4% (0.87)")
    scope = _c5_scope()
    provenance_audit.check_c5_answer(scope, extra, stored, out_id="out_x")
    assert [row["code"] for row in scope.errors] == ["confidence_extra_number"]


def test_c5_not_run_stays_not_checked_never_a_vacuous_pass(synth: Synth, clean_run: Path) -> None:
    """audit_scope without rendered answers leaves C4 and C5 not_checked; counting C5 flips only C5."""
    scope = _audit_main(synth, provenance_audit.collect_run_citations(clean_run))
    assert scope.checks["C4"]["status"] == scope.checks["C5"]["status"] == "not_checked"
    assert scope.zero_error_proven is False

    provenance_audit.check_c5_contract(scope)
    assert scope.checks["C5"]["status"] == "checked" and scope.checks["C4"]["status"] == "not_checked"
    assert scope.zero_error_proven is False
