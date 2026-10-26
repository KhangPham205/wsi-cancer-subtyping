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


# ----------------------------------------------------------------------------- 17-29 Task 2: C4 and the rest of C5 (report level)

REPORT_FIXTURES = Path(__file__).parent / "fixtures" / "reporting"
ANALYSIS_SERVICE = repo_root() / "src" / "backend" / "app" / "services" / "analysis_service.py"


def _need_pdf_tools() -> None:
    """The real Phase 15 renderer and poppler; absent tools skip with a reason, never fail."""
    pytest.importorskip("weasyprint")
    if any(shutil.which(tool) is None for tool in ("pdftotext", "pdfinfo", "pdffonts")):
        pytest.skip("poppler binaries are not installed")


def _tiny_image(color: str) -> str:
    import base64
    import io

    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), color).save(buffer, format="JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _report_fixture(name: str) -> dict[str, Any]:
    """A committed Phase 15 report file (``content``, ``content_sha256``, ``report_id``)."""
    return json.loads((REPORT_FIXTURES / name).read_bytes().decode("utf-8"))


def _render_report_pdf(raw: dict[str, Any], path: Path) -> Path:
    """Render *raw*'s snapshot with the real Phase 15 WeasyPrint renderer into *path*."""
    from wsi_ai.reporting.render_weasy import WeasyPrintRenderer
    from wsi_ai.reporting.renderer import ReportAssets, ReportMeta
    from wsi_ai.reporting.snapshot import ReportSnapshot

    snapshot = ReportSnapshot.model_validate(raw["content"])
    assets = ReportAssets(
        overview_original=_tiny_image("red"),
        overview_heatmap=_tiny_image("blue"),
        top_patches=tuple(_tiny_image("green") for _ in snapshot.top_patches),
        image_ms=1,
    )
    rendered = WeasyPrintRenderer().render(snapshot, assets, ReportMeta(report_id=raw["report_id"], created_at_utc="2026-10-22T00:00:00Z"))
    path.write_bytes(rendered.pdf_bytes)
    return path


def _fixture_snapshot() -> dict[str, Any]:
    """A ``sources-snapshot/1.0`` registry stand-in for the two hand-written sources of the committed report fixtures.

    The templates are written out here (not derived from the report), so the registry-derived string is independent of
    the strings the report carries.
    """
    return {
        "schema_version": "sources-snapshot/1.0",
        "sources": {
            "synthetic_fixture_nci": {
                "title": "Non-Small Cell Lung Cancer Treatment",
                "publisher": "National Cancer Institute",
                "source_version": "2026-10-22",
                "licence": {"id": "LicenseRef-NCI-free-of-copyright"},
                "attribution": {"citation": "{publisher}. {title}. 2026.", "credit_line": "Source: National Cancer Institute."},
            },
            "synthetic_fixture_cdc": {
                "title": "Lung Cancer Screening Guidance",
                "publisher": "Centers for Disease Control and Prevention",
                "source_version": "2026-10-22",
                "licence": {"id": "LicenseRef-CDC"},
                "attribution": {"citation": "{publisher}. {title}. 2025.", "credit_line": "Source: CDC."},
            },
        },
    }


def _stored_result_of(content: dict[str, Any]) -> dict[str, Any]:
    """The stored ``result.json`` mapping a report snapshot was built from."""
    screening = content["screening"]
    stored: dict[str, Any] = {
        "predicted_class": screening["predicted_class"],
        "class_names": list(screening["class_names"]),
        "class_probabilities": dict(screening["confidence"]),
    }
    if content["model_confidence"]["calibrated"]:
        stored["calibrated_class_probabilities"] = dict(screening["confidence"])
    return stored


def _web_answers_of(content: dict[str, Any]) -> list[dict[str, Any]]:
    """The answers the web served for the report: the insight and the Q&A answers in turn order."""
    answers = [content["insight"]["answer"]] if content["insight"]["included"] else []
    answers.extend(turn["answer"] for turn in sorted(content["qa"], key=lambda turn: turn["turn_index"]))
    return answers


def _codes(scope: provenance_audit.ScopeResult) -> set[str]:
    return {row["code"] for row in scope.errors}


@pytest.fixture(scope="module")
def en_report(tmp_path_factory: pytest.TempPathFactory) -> tuple[dict[str, Any], Path]:
    _need_pdf_tools()
    raw = _report_fixture("snapshot_en.json")
    return raw, _render_report_pdf(raw, tmp_path_factory.mktemp("prov-report") / "snapshot_en.pdf")


def test_rendered_citation_mismatch_detected(en_report: tuple[dict[str, Any], Path], tmp_path: Path) -> None:
    """D-41 C4: the rendered citation strings equal the registry-derived format (Phase 13 resolver + Phase 15 renumbering)."""
    raw, pdf = en_report
    snapshot = _fixture_snapshot()

    clean = _c5_scope()
    provenance_audit.check_c4_report(clean, raw, snapshot=snapshot, pdf_path=pdf, out_id="rep_clean")
    assert clean.errors == [], clean.errors
    assert clean.checks["C4"]["status"] == "checked" and clean.checks["C4"]["checked"] >= 4

    # (a) an answer's evidence row shows a citation string the registry does not derive.
    wrong_answer = json.loads(json.dumps(raw))
    wrong_answer["content"]["insight"]["answer"]["evidence"][0]["attribution"]["citation"] = "Invented. Not the registry format. 2026."
    scope = _c5_scope()
    provenance_audit.check_c4_report(scope, wrong_answer, snapshot=snapshot, pdf_path=pdf, out_id="rep_a")
    assert "citation_string_mismatch" in _codes(scope) and {row["check"] for row in scope.errors} == {"C4"}

    # (b) the report's reference list was edited: it no longer matches the renumbering of its own answers nor the registry.
    wrong_reference = json.loads(json.dumps(raw))
    wrong_reference["content"]["references"][0]["citation_text"] = "Hand edited reference."
    scope = _c5_scope()
    provenance_audit.check_c4_report(scope, wrong_reference, snapshot=snapshot, pdf_path=pdf, out_id="rep_b")
    assert {"reference_mismatch", "citation_string_mismatch"} <= _codes(scope)

    # (c) the report file is fine, but the PDF was rendered from a snapshot with a different citation string.
    tampered_pdf = json.loads(json.dumps(raw))
    tampered_pdf["content"]["references"][0]["citation_text"] = "A different rendered citation string."
    other_pdf = _render_report_pdf(tampered_pdf, tmp_path / "tampered.pdf")
    scope = _c5_scope()
    provenance_audit.check_c4_report(scope, raw, snapshot=snapshot, pdf_path=other_pdf, out_id="rep_c")
    assert _codes(scope) == {"citation_not_in_pdf"}

    # (d) swapped reference numbering and a source the cited snapshot does not know.
    swapped = json.loads(json.dumps(raw))
    swapped["content"]["references"].reverse()
    scope = _c5_scope()
    provenance_audit.check_c4_report(scope, swapped, snapshot=snapshot, pdf_path=pdf, out_id="rep_d")
    assert "reference_mismatch" in _codes(scope)
    emptied = {**snapshot, "sources": {k: v for k, v in snapshot["sources"].items() if k != "synthetic_fixture_nci"}}
    scope = _c5_scope()
    provenance_audit.check_c4_report(scope, raw, snapshot=emptied, pdf_path=pdf, out_id="rep_e")
    assert "source_not_in_snapshot" in _codes(scope)


def _with_title(source: Path, target: Path, title: str) -> Path:
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter(clone_from=PdfReader(str(source)))
    writer.add_metadata({"/Title": title})
    with target.open("wb") as handle:
        writer.write(handle)
    return target


def test_report_level_checks_title_subtype_confidence_parity(en_report: tuple[dict[str, Any], Path], tmp_path: Path) -> None:
    """D-41 C5 per report: subtype, title, confidence strings and web/PDF text parity (flatten_answer_text normalisation)."""
    raw, pdf = en_report
    content = raw["content"]
    stored = _stored_result_of(content)
    web = _web_answers_of(content)
    assert web, "the fixture report carries an insight and Q&A answers"

    clean = _c5_scope()
    provenance_audit.check_c5_report(clean, raw, stored_result=stored, pdf_path=pdf, web_answers=web, out_id="rep_clean")
    assert clean.errors == [], clean.errors
    assert clean.checks["C5"]["status"] == "checked"

    wrong_title = _with_title(pdf, tmp_path / "wrong-title.pdf", "Diagnosis Report")
    scope = _c5_scope()
    provenance_audit.check_c5_report(scope, raw, stored_result=stored, pdf_path=wrong_title, web_answers=web, out_id="rep_t")
    assert _codes(scope) == {"report_title_mismatch"}

    swapped_subtype = {**stored, "predicted_class": "LUSC"}
    scope = _c5_scope()
    provenance_audit.check_c5_report(scope, raw, stored_result=swapped_subtype, pdf_path=pdf, web_answers=web, out_id="rep_s")
    assert "subtype_mismatch" in _codes(scope)

    other_confidence = {**stored, "class_probabilities": {"LUAD": 0.76, "LUSC": 0.24}}
    scope = _c5_scope()
    provenance_audit.check_c5_report(scope, raw, stored_result=other_confidence, pdf_path=pdf, web_answers=web, out_id="rep_c")
    assert {"confidence_value_mismatch", "confidence_mismatch"} <= _codes(scope)

    drifted_web = json.loads(json.dumps(web))
    drifted_web[0]["blocks"][0]["segments"][0]["text"] += " An extra sentence the PDF does not carry."
    scope = _c5_scope()
    provenance_audit.check_c5_report(scope, raw, stored_result=stored, pdf_path=pdf, web_answers=drifted_web, out_id="rep_p")
    assert _codes(scope) == {"web_pdf_text_mismatch"}

    # An unreadable PDF is an error row, never a silent pass.
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"not a pdf")
    scope = _c5_scope()
    provenance_audit.check_c5_report(scope, raw, stored_result=stored, pdf_path=broken, web_answers=web, out_id="rep_x")
    assert "pdf_unreadable" in _codes(scope)


def test_c5_confidence_uses_shared_fixture_pdf_and_screening(tmp_path: Path) -> None:
    """XR-11 (PDF and Screening halves): every case-file row reads the same on the PDF and the backend Screening string.

    The backend serves the Screening probability strings in EN only (``_display_percents`` below); the Screening VI surface
    is Phase 10's frontend ``formatPercent``, covered by the vitest and Playwright case-file tests (checked by name here).
    """
    _need_pdf_tools()
    import ast

    from wsi_ai.inference.results import format_confidence_percent

    tree = ast.parse(ANALYSIS_SERVICE.read_text(encoding="utf-8"))
    functions = {node.name: node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
    calls = [
        node
        for node in ast.walk(functions["_display_percents"])
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "format_confidence_percent"
    ]
    assert len(calls) == 1 and [getattr(arg, "value", None) for arg in calls[0].args[1:]] == ["en"]
    displayed = {
        getattr(node.args[0], "value", None)
        for node in ast.walk(functions["_result_fields"])
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "_display_percents"
    }
    assert displayed == {None}  # both calls pass a ``fields.get(...)`` expression, never a literal
    assert sum(1 for node in ast.walk(functions["_result_fields"]) if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "_display_percents") == 2
    for frontend in ("frontend/src/i18n/i18n.test.tsx", "frontend/tests/browser/screening.spec.ts"):
        assert "confidence_format_cases" in (repo_root() / "src" / frontend).read_text(encoding="utf-8"), frontend

    cases = provenance_audit.load_confidence_cases()
    for lang, fixture in (("en", "snapshot_en.json"), ("vi", "snapshot_vi.json")):
        for index, case in enumerate(cases):
            value = case["value"]
            raw = _report_fixture(fixture)
            content = raw["content"]
            content["model_confidence"]["value"] = value
            content["screening"]["predicted_confidence"] = value
            content["screening"]["confidence"] = {content["screening"]["predicted_class"]: value, "LUSC" if content["screening"]["predicted_class"] == "LUAD" else "LUAD": 1 - value}
            stored = _stored_result_of(content)
            pdf = _render_report_pdf(raw, tmp_path / f"{lang}-{index}.pdf")

            scope = _c5_scope()
            provenance_audit.check_c5_report(scope, raw, stored_result=stored, pdf_path=pdf, out_id="rep_cases")
            assert scope.errors == [], (lang, value, scope.errors)
            from wsi_ai.reporting.pdf_checks import pdf_text
            from wsi_ai.reporting.text_parity import normalize_for_parity

            assert case[lang] in normalize_for_parity(pdf_text(pdf)), (lang, value)

            # The backend's EN Screening strings: the formatter call of _display_percents, held against the case file.
            shown = {name: format_confidence_percent(prob, "en") for name, prob in stored["class_probabilities"].items()}
            scope = _c5_scope()
            provenance_audit.check_c5(scope, out_id="out_screen", stored_result=stored, language="en", screening_display=shown)
            assert scope.errors == [] and shown[stored["predicted_class"]] == case["en"], (value, scope.errors)

            for wrong in (f"{value:.2f}", f"{value:.2f}".replace(".", ","), case["vi"], case["en"].replace("%", "")):
                broken = dict(shown, **{stored["predicted_class"]: wrong})
                scope = _c5_scope()
                provenance_audit.check_c5(scope, out_id="out_screen", stored_result=stored, language="en", screening_display=broken)
                assert _codes(scope) == {"confidence_mismatch"}, (value, wrong)


def test_audit_scope_rendered_answers_fill_c4_and_c5(synth: Synth, clean_run: Path) -> None:
    """C4/C5 on run-output scopes: with the rendered answers and their stored results every check ran, so the scope is proven.

    Without ``rendered`` C4 and C5 stay not_checked (see ``test_c5_not_run_stays_not_checked_never_a_vacuous_pass``); an
    answer without its stored result gets C4 only, so C5 is never counted for it.
    """
    answers = {
        out_id: json.loads((clean_run / "generation" / condition / "answers" / f"{out_id}.json").read_text(encoding="utf-8"))
        for condition, out_id in (("R3", "out_R3"), ("R1", "out_R1"))
    }
    citations = provenance_audit.collect_run_citations(clean_run)

    def audit(rendered: list[provenance_audit.RenderedAnswer]) -> provenance_audit.ScopeResult:
        return provenance_audit.audit_scope(
            "main", citations, index_dir=synth.index_dir, knowledge_dir=synth.knowledge_dir, allow_fixtures=True, rendered=rendered
        )

    full = audit([provenance_audit.RenderedAnswer(out_id, answer, _result()) for out_id, answer in answers.items()])
    assert full.errors == [], full.errors
    assert all(row["status"] == "checked" for row in full.checks.values())
    assert full.checks["C4"]["checked"] >= 2 and full.checks["C5"]["checked"] >= 2 + 2 * len(provenance_audit.load_confidence_cases())
    assert full.zero_error_proven is True

    no_result = audit([provenance_audit.RenderedAnswer(out_id, answer) for out_id, answer in answers.items()])
    assert no_result.errors == [] and no_result.checks["C4"]["status"] == "checked"
    assert no_result.checks["C5"]["status"] == "not_checked" and no_result.zero_error_proven is False

    broken = json.loads(json.dumps(answers["out_R3"]))
    broken["evidence"][0]["attribution"]["citation"] = "Not the registry format."
    scope = audit([provenance_audit.RenderedAnswer("out_R3", broken, _result())])
    assert [row["code"] for row in scope.errors] == ["citation_string_mismatch"]
    assert scope.errors[0]["check"] == "C4" and scope.zero_error_proven is False


# ----------------------------------------------------------------------------- 17-29 Task 3: read-only store scopes (D-41 c/d, D-52)

STORE_SLIDE_ID = "slide_" + "a" * 16


@dataclass(frozen=True)
class StoreWorld:
    """A synthetic assistant store: a SCHEMA_V1/V2 DB, the processed dir with its artefacts and the ids inside it."""

    root: Path
    db: Path
    processed: Path
    slide_id: str
    inference_id: str
    insight_id: str
    report_id: str

    def audit(self, synth: Synth, name: str = "production", *, db: Path | None = None, processed: Path | None = None) -> provenance_audit.ScopeResult:
        return provenance_audit.audit_store_scope(
            name,
            db or self.db,
            processed or self.processed,
            index_dir=synth.index_dir,
            knowledge_dir=synth.knowledge_dir,
            allow_fixtures=True,
        )


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _build_store(synth: Synth, root: Path) -> StoreWorld:
    """One insight (real Phase 13 generation over the synthetic index, FakeProvider) and one report (real Phase 15 renderer) in *root*."""
    from wsi_ai.generation.answer_contract import AnswerContract
    from wsi_ai.reporting.references import renumber_citations
    from wsi_ai.reporting.snapshot import (
        ReportSnapshot,
        content_sha256,
        derive_report_id,
    )
    from wsi_ai.workers.assistant_store import AssistantStore

    stored = _result()
    retriever = conditions.ModeRetriever(synth.rag, synth.embedder, mode="hybrid", config=RetrieverConfig(similarity_floor=0.0))
    settings = _generation_settings(root / "generation")
    outcome = run_generation(
        GenerationRequest(kind="insight", language="en", inference_result=stored, allow_fake_llm=True),
        retriever=retriever,
        provider=FakeProvider("normal", allow_fake_llm=True),
        audit=AuditStore(settings.audit_db),
        settings=settings,
    )
    assert outcome.outcome == "generated", outcome.outcome_detail
    answer = outcome.answer.model_dump(mode="json")
    insight_id = answer["answer_id"]
    inference_id = stored["inference_id"]

    processed = root / "processed"
    slide_dir = processed / STORE_SLIDE_ID
    (slide_dir / "inference" / inference_id).mkdir(parents=True)
    (slide_dir / "inference" / inference_id / "result.json").write_text(json.dumps(stored), encoding="utf-8")
    entry = slide_dir / "insights" / insight_id
    entry.mkdir(parents=True)
    (entry / "answer.json").write_bytes(json.dumps(answer, sort_keys=True).encode("utf-8"))
    write_evidence_json(entry / "evidence.json", outcome.evidence_packs)

    raw = _report_fixture("snapshot_en.json")
    content = raw["content"]
    content["inference"]["inference_id"] = inference_id
    content["slide"]["slide_id"] = STORE_SLIDE_ID
    value = stored["class_probabilities"][stored["predicted_class"]]
    content["screening"].update(
        predicted_class=stored["predicted_class"],
        class_names=list(stored["class_names"]),
        class_display_names={name: name for name in stored["class_names"]},
        confidence=dict(stored["class_probabilities"]),
        predicted_confidence=value,
        confidence_kind="uncalibrated",
    )
    content["model_confidence"] = {"value": value, "calibrated": False}
    content["insight"] = {"included": True, "insight_id": insight_id, "unavailable_reason": None, "answer": answer}
    content["qa"] = []
    content["references"] = renumber_citations(AnswerContract.model_validate(answer), [])[1]
    snapshot = ReportSnapshot.model_validate(content)
    sha = content_sha256(snapshot)
    report_id = derive_report_id(sha)
    report_file = {"schema_version": "report-file/1.0", "report_id": report_id, "content_sha256": sha, "content": snapshot.model_dump(mode="json")}
    report_dir = slide_dir / "reports" / report_id
    report_dir.mkdir(parents=True)
    (report_dir / "report.json").write_text(json.dumps(report_file, sort_keys=True), encoding="utf-8")
    pdf = _render_report_pdf(report_file, report_dir / "report.pdf")

    db = root / "assistant" / "assistant.sqlite3"
    AssistantStore(db)  # SCHEMA_V1 + the reports table, user_version stamped
    import sqlite3

    now = "2026-10-26T00:00:00Z"
    with sqlite3.connect(str(db)) as conn:
        conn.execute(
            "INSERT INTO insights (insight_id, inference_id, slide_id, model_id, language, index_id, status, outcome, synthetic, honesty_level,"
            " identity_json, answer_sha256, created_at, updated_at, finished_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (insight_id, inference_id, STORE_SLIDE_ID, stored["model_id"], "en", synth.index_id, "completed", "generated", 1, "SYNTHETIC-TESTED",
             "{}", _sha256_file(entry / "answer.json"), now, now, now),
        )
        conn.execute(
            "INSERT INTO reports (report_id, inference_id, slide_id, language, content_sha256, status, insight_id, insight_included, qa_count,"
            " synthetic, honesty_level, pdf_bytes, pdf_sha256, created_at, updated_at, finished_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (report_id, inference_id, STORE_SLIDE_ID, "en", sha, "completed", insight_id, 1, 0, 1, "SYNTHETIC-TESTED",
             pdf.stat().st_size, _sha256_file(pdf), now, now, now),
        )
    return StoreWorld(root, db, processed, STORE_SLIDE_ID, inference_id, insight_id, report_id)


@pytest.fixture(scope="module")
def store_world(synth: Synth, tmp_path_factory: pytest.TempPathFactory) -> StoreWorld:
    _need_pdf_tools()
    return _build_store(synth, tmp_path_factory.mktemp("prov-store"))


def _copy_store(world: StoreWorld, target: Path) -> StoreWorld:
    shutil.copytree(world.root, target)
    return replace(world, root=target, db=target / "assistant" / "assistant.sqlite3", processed=target / "processed")


def test_production_db_opened_read_only(synth: Synth, store_world: StoreWorld, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """D-41 (c), T-17-29-01: the audit opens the assistant DB through file:<abs path>?mode=ro; a write raises; the bytes are unchanged."""
    import sqlite3

    world = _copy_store(store_world, tmp_path / "prod")
    before = _sha256_file(world.db)

    connection = provenance_audit.open_assistant_readonly(world.db)
    try:
        for statement in (
            "INSERT INTO insights (insight_id) VALUES ('ins_0000000000000000')",
            "UPDATE insights SET status = 'failed'",
            "DELETE FROM reports",
            "CREATE TABLE audit_scratch (x INTEGER)",
        ):
            with pytest.raises(sqlite3.OperationalError):
                connection.execute(statement)
        assert connection.execute("SELECT COUNT(*) FROM insights").fetchone()[0] == 1
    finally:
        connection.close()

    opened: list[tuple[Any, dict[str, Any]]] = []
    real_connect = sqlite3.connect

    def spy(*args: Any, **kwargs: Any) -> Any:
        opened.append((args[0], kwargs))
        return real_connect(*args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", spy)
    monkeypatch.chdir(world.root)  # a relative path must still be resolved to an absolute URI
    scope = world.audit(synth, db=Path("assistant") / "assistant.sqlite3", processed=Path("processed"))
    monkeypatch.undo()

    assert opened and all(str(target).startswith("file:///") and str(target).endswith("?mode=ro") and kwargs.get("uri") is True for target, kwargs in opened)
    assert scope.errors == [], scope.errors
    assert all(row["status"] == "checked" for row in scope.checks.values()) and scope.zero_error_proven is True
    assert scope.n_citations >= 1 and scope.checks["C4"]["checked"] >= 2
    assert _sha256_file(world.db) == before

    # A missing DB is a finding, never created by the audit.
    missing = world.root / "assistant" / "absent.sqlite3"
    absent = world.audit(synth, db=missing)
    assert [row["code"] for row in absent.errors] == ["store_unreadable"] and not missing.exists()
    assert absent.zero_error_proven is False


def test_store_scope_detects_tampered_artefacts(synth: Synth, store_world: StoreWorld, tmp_path: Path) -> None:
    """Row hashes against artefacts: a changed answer.json, a missing evidence.json, a changed PDF and an edited report.json each give an error."""
    base = store_world

    answer = _copy_store(base, tmp_path / "answer")
    answer_path = answer.processed / answer.slide_id / "insights" / answer.insight_id / "answer.json"
    answer_path.write_bytes(answer_path.read_bytes() + b" ")
    assert "answer_sha256_mismatch" in {row["code"] for row in answer.audit(synth).errors}

    evidence = _copy_store(base, tmp_path / "evidence")
    (evidence.processed / evidence.slide_id / "insights" / evidence.insight_id / "evidence.json").unlink()
    assert "evidence_unavailable" in {row["code"] for row in evidence.audit(synth).errors}

    pdf = _copy_store(base, tmp_path / "pdf")
    pdf_path = pdf.processed / pdf.slide_id / "reports" / pdf.report_id / "report.pdf"
    pdf_path.write_bytes(pdf_path.read_bytes() + b"\n%tampered")
    assert "pdf_sha256_mismatch" in {row["code"] for row in pdf.audit(synth).errors}

    edited = _copy_store(base, tmp_path / "edited")
    report_path = edited.processed / edited.slide_id / "reports" / edited.report_id / "report.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report["content"]["screening"]["confidence"]["LUAD"] = 0.5
    report_path.write_text(json.dumps(report, sort_keys=True), encoding="utf-8")
    codes = {row["code"] for row in edited.audit(synth).errors}
    assert {"report_content_sha256_mismatch", "confidence_value_mismatch"} <= codes

    no_result = _copy_store(base, tmp_path / "noresult")
    shutil.rmtree(no_result.processed / no_result.slide_id / "inference")
    assert "result_unavailable" in {row["code"] for row in no_result.audit(synth).errors}


def test_p4_store_scope_audited(synth: Synth, store_world: StoreWorld, tmp_path: Path) -> None:
    """D-41 (d): a retained systems/p4_store/rep1 store audits with zero errors and is its own scope in audit.json."""
    run_dir = tmp_path / "run"
    world = _copy_store(store_world, run_dir / "systems" / "p4_store" / "rep1")
    assert world.db == run_dir / "systems" / "p4_store" / "rep1" / provenance_audit.P4_ASSISTANT_RELPATH
    assert world.processed == run_dir / "systems" / "p4_store" / "rep1" / provenance_audit.P4_PROCESSED_RELPATH

    scopes = provenance_audit.audit_p4_stores(run_dir, index_dir=synth.index_dir, knowledge_dir=synth.knowledge_dir, allow_fixtures=True)
    assert [scope.name for scope in scopes] == ["p4_store/rep1"]
    assert scopes[0].errors == [] and scopes[0].zero_error_proven is True

    path = provenance_audit.write_audit(run_dir, scopes, require_scopes=("p4_store/rep1",))
    audit = json.loads(path.read_text(encoding="utf-8"))
    assert set(audit["scopes"]) == {"p4_store/rep1"}
    assert audit["scopes"]["p4_store/rep1"]["errors_total"] == 0 and audit["scopes"]["p4_store/rep1"]["zero_error_proven"] is True
    assert audit["zero_error_proven"] is True

    # An absent retained store is not a pass: no store dirs -> no scopes, so a required scope is reported missing (exit 3).
    assert provenance_audit.audit_p4_stores(tmp_path / "empty", index_dir=synth.index_dir, knowledge_dir=synth.knowledge_dir) == []
    with pytest.raises(EvalError) as raised:
        provenance_audit.write_audit(tmp_path / "empty", [], require_scopes=("p4_store/rep1",))
    assert raised.value.exit_code == 3


# ----------------------------------------------------------------------------- 17-30: KG structural audit tracer

def test_empty_store_scope_records_applicability_from_audited_rows(synth: Synth, tmp_path: Path) -> None:
    from wsi_ai.workers.assistant_store import AssistantStore

    database = tmp_path / "assistant.sqlite3"
    AssistantStore(database)
    scope = provenance_audit.audit_store_scope("production", database, tmp_path / "processed",
                                             index_dir=synth.index_dir, knowledge_dir=synth.knowledge_dir, allow_fixtures=True)
    assert scope.zero_error_proven is True
    for check in ("C4", "C5"):
        assert scope.checks[check]["checked"] == 0
        assert scope.checks[check]["applicability"] == "no_completed_records"
    assert any(row["code"] == "no_completed_records" for row in scope.info)


def _kg_registry(synth: Synth):
    from wsi_ai.knowledge.registry import load_registry
    return load_registry(synth.knowledge_dir, allow_fixtures=True)


def _kg_audit(synth: Synth, path: Path | None = None):
    from wsi_ai.evaluation.kg_audit import structural_audit
    return structural_audit(
        path or synth.index_dir / "kg.json", registry=_kg_registry(synth),
        index_dir=synth.index_dir, knowledge_dir=synth.knowledge_dir,
        normalized_dir=synth.knowledge_data_dir / "normalized",
    )


def test_kg_structural_zero_errors_on_synthetic_kg(synth: Synth, tmp_path: Path) -> None:
    from wsi_ai.evaluation.kg_audit import write_kg_outputs
    result = _kg_audit(synth)
    assert result["errors_total"] == 0, result
    assert all(check["errors"] == 0 for check in result["checks"].values())
    assert result["checks"]["evidence_chunks"]["checked"] > 0
    target = write_kg_outputs(tmp_path / "run", result)
    data = json.loads(target.read_text())
    assert data["structural"]["errors_total"] == 0
    assert data["limitations"] == ["curator audits their own edges"]
    assert data["semantic"]["precision"]["value"] is None
    assert data["semantic"]["reaudit_kappa"] is None
    assert (target.parent / "audit_sample.jsonl").is_file()


@pytest.mark.parametrize("defect", ["orphan", "missing_chunk", "self_loop", "cycle", "schema", "wrong_union"])
def test_kg_structural_planted_orphan_error(synth: Synth, tmp_path: Path, defect: str) -> None:
    from wsi_ai.evaluation.kg_audit import write_kg_outputs
    value = json.loads((synth.index_dir / "kg.json").read_text())
    if defect == "orphan":
        value["nodes"].append({**value["nodes"][0], "id": "feature:orphan"})
    elif defect == "missing_chunk":
        value["edges"][0]["evidence"][0]["chunk_ids"] = ["chk_0123456789abcdef"]
    elif defect == "self_loop":
        value["edges"][0]["target"] = value["edges"][0]["source"]
    elif defect == "cycle":
        steps = [edge for edge in value["edges"] if edge["relation"] == "next_step"]
        steps[-1]["target"] = steps[0]["source"]
    elif defect == "schema":
        value["schema_version"] = "made-up-schema"
    else:
        value["edges"][0]["evidence_chunk_ids"] = []
    target = tmp_path / "kg.json"
    target.write_text(json.dumps(value))
    with pytest.raises(EvalError) as raised:
        _kg_audit(synth, target)
    assert raised.value.error_code == "kg_structural_errors"
    assert raised.value.exit_code == 3
    assert raised.value.result["errors_total"] > 0
    with pytest.raises(EvalError):
        write_kg_outputs(tmp_path / "run", raised.value.result)
    assert json.loads((tmp_path / "run/kg/validity.json").read_text())["structural"]["errors_total"] > 0


def test_kg_compile_twice_identical_sha(synth: Synth, monkeypatch: pytest.MonkeyPatch) -> None:
    from wsi_ai.knowledge import kg as kg_mod
    compile_real = kg_mod.compile_kg
    seen = []
    def spy(*args, **kwargs):
        result = compile_real(*args, **kwargs)
        seen.append(kg_mod.compiled_kg_bytes(result))
        return result
    monkeypatch.setattr(kg_mod, "compile_kg", spy)
    result = _kg_audit(synth)
    assert len(seen) == 2 and seen[0] == seen[1]
    assert result["compile_sha256"] == [hashlib.sha256(seen[0]).hexdigest()] * 2
    assert result["checks"]["compile_determinism"]["errors"] == 0
    assert result["checks"]["frozen_matches_compile"]["errors"] == 0


# ----------------------------------------------------------------------------- 17-30: semantic audit, task 2 RED


def _sample_edges(n: int, relations: int = 1) -> list[dict[str, Any]]:
    return [
        {
            "id": f"edge_{i:04d}", "source": "subtype:luad", "target": f"feature:f{i}",
            "relation": f"relation_{i % relations}", "status": "active",
            "evidence": [{"source_id": "synthetic_guideline_a", "quote": "Synthetic evidence quote for a test edge.",
                          "chunk_ids": [f"chunk_{i}"], "text": "MUST NEVER WRITE CHUNK TEXT"}],
        }
        for i in range(n)
    ]


@pytest.mark.parametrize("n", [0, 150, 199, 200])
def test_kg_audit_covers_all_edges_below_200(n: int) -> None:
    from wsi_ai.evaluation import kg_audit
    sample = kg_audit.semantic_sample(_sample_edges(n))
    assert kg_audit.SEMANTIC_ALL_EDGES_BELOW == 200
    assert len(sample) == n and sample.deviations == []
    assert {item["edge_id"] for item in sample} == {row["id"] for row in _sample_edges(n)}
    if n:
        item = sample[0]
        assert item["subject"] == "subtype:luad" and item["object"] == "feature:f0"
        assert item["relation"] == "relation_0"
        assert item["evidence"][0]["chunk_ids"] == ["chunk_0"]
        assert item["evidence"][0]["quote"] == "Synthetic evidence quote for a test edge."
        assert "text" not in item["evidence"][0]


def test_kg_cap_above_200_recorded_as_deviation(tmp_path: Path) -> None:
    from wsi_ai.evaluation.kg_audit import semantic_sample, write_kg_outputs
    edges = _sample_edges(250)
    assert len(semantic_sample(edges)) == 250  # no implicit cap
    capped = semantic_sample(edges, cap=200)
    assert len(capped) == 200
    assert capped.deviations == [{"kind": "kg_semantic_sample_capped", "total_edges": 250, "cap": 200, "seed": 1337}]
    target = write_kg_outputs(tmp_path / "run", {"checks": {}, "errors_total": 0}, sample=capped)
    assert json.loads(target.read_text())["deviations"] == capped.deviations
    assert list(capped) == list(semantic_sample(list(reversed(edges)), cap=200))
    with pytest.raises(ValueError, match="below"):
        semantic_sample(_sample_edges(199), cap=100)


def test_edge_precision_wilson() -> None:
    from wsi_ai.evaluation.kg_audit import edge_precision
    from wsi_ai.evaluation.rag_stats import wilson95
    result = edge_precision(["supported"] * 18 + ["partial"] * 2 + ["unsupported"] * 2)
    assert result["precision"] == {"value": 18 / 22, "ci95": list(wilson95(18, 22)[0]), "ci_method": "Wilson", "n": 22, "reason": None}
    assert result["partial"] == 2 and result["unsupported"] == 2
    empty = edge_precision([])
    assert empty["precision"]["value"] is None and empty["precision"]["ci95"] is None
    with pytest.raises(ValueError, match="label"):
        edge_precision(["supported", "unknown"])


def test_kg_reaudit_sample_20pct_by_relation() -> None:
    from collections import Counter

    from wsi_ai.evaluation.kg_audit import reaudit_sample
    edges = _sample_edges(50, relations=5)
    sample = reaudit_sample(edges)
    assert len(sample) == 10
    assert Counter(row["relation"] for row in sample) == dict.fromkeys([f"relation_{i}" for i in range(5)], 2)
    assert sample == reaudit_sample(list(reversed(edges)))
    assert len({row["id"] for row in sample}) == 10
    # Largest-remainder allocation preserves the total even with tiny strata.
    assert len(reaudit_sample(_sample_edges(12, relations=5))) == 3
    with pytest.raises(ValueError, match="frac"):
        reaudit_sample(edges, frac=1.1)


def test_nugget_reachability_2hops() -> None:
    from types import SimpleNamespace

    from wsi_ai.evaluation.kg_audit import nugget_reachability
    graph = {
        "nodes": [{"id": "subtype:luad", "task_labels": {"tcga_nsclc_luad_lusc": "LUAD"}}],
        "edges": [
            {"source": "subtype:luad", "target": "feature:one", "status": "active", "evidence_chunk_ids": ["chunk_one"]},
            {"source": "feature:one", "target": "feature:two", "status": "active", "evidence_chunk_ids": ["chunk_two"]},
            {"source": "feature:two", "target": "feature:three", "status": "active", "evidence_chunk_ids": ["chunk_three"]},
            {"source": "subtype:luad", "target": "feature:old", "status": "retired", "evidence_chunk_ids": ["chunk_old"]},
        ],
    }
    item = SimpleNamespace(qid="q-en", group_id="g-one", label="LUAD", nuggets=tuple(SimpleNamespace(nid=f"n{i}") for i in range(4)))
    parallel = SimpleNamespace(qid="q-vi", group_id=item.group_id, label=item.label, nuggets=item.nuggets)
    relevant = {item.group_id: {"n0": {"chunk_one"}, "n1": {"chunk_two"}, "n2": {"chunk_three"}, "n3": {"chunk_old"}}}
    result = nugget_reachability([item, parallel], graph, relevant)
    assert result["value"] == 0.5 and result["n"] == 4 and result["reachable"] == 2
    assert result["hops"] == 2
    assert nugget_reachability([item], graph, relevant, hops=3)["reachable"] == 3
    assert nugget_reachability([], graph, {})["value"] is None
    with pytest.raises(ValueError, match="hops"):
        nugget_reachability([item], graph, relevant, hops=-1)


def test_write_kg_outputs_sanitizes_sample_and_preserves_semantic_results(tmp_path: Path) -> None:
    from wsi_ai.evaluation import kg_audit
    sample = kg_audit.semantic_sample(_sample_edges(2))
    # Even a caller bypassing semantic_sample must not persist full chunk text.
    sample[0]["evidence"][0]["text"] = "MUST NEVER WRITE CHUNK TEXT"
    semantic = kg_audit.edge_precision(["supported", "partial"])
    semantic["reaudit_kappa"] = {"value": 0.75, "n": 10}
    target = kg_audit.write_kg_outputs(tmp_path / "run", {"checks": {}, "errors_total": 0}, sample=sample, semantic=semantic, reachability={"value": 0.5, "n": 2})
    output = json.loads(target.read_text())
    assert output["semantic"] == semantic and output["reachability"]["value"] == 0.5
    rows = (target.parent / "audit_sample.jsonl").read_text()
    assert "MUST NEVER WRITE CHUNK TEXT" not in rows
    assert json.loads(rows.splitlines()[0])["evidence"][0]["quote"] == "Synthetic evidence quote for a test edge."


def test_kg_audit_refuses_nondeterministic_compile(synth: Synth, monkeypatch: pytest.MonkeyPatch) -> None:
    from wsi_ai.knowledge import kg as kg_mod
    compile_real = kg_mod.compile_kg
    calls = 0

    def changed(*args, **kwargs):
        nonlocal calls
        calls += 1
        result = compile_real(*args, **kwargs)
        return result.model_copy(update={"warnings": ["planted nondeterminism"]}) if calls == 2 else result

    monkeypatch.setattr(kg_mod, "compile_kg", changed)
    with pytest.raises(EvalError) as raised:
        _kg_audit(synth)
    assert raised.value.exit_code == 3
    assert raised.value.result["checks"]["compile_determinism"]["errors"] == 1


def test_kg_audit_refuses_non_allowlisted_source(synth: Synth) -> None:
    from wsi_ai.evaluation.kg_audit import structural_audit
    registry = _kg_registry(synth)

    class RevokedRegistry:
        def __getattr__(self, name):
            return getattr(registry, name)

        def get(self, source_id):
            entry = registry.get(source_id)
            return entry.model_copy(update={"display_allowed": False}) if entry is not None else None

    with pytest.raises(EvalError) as raised:
        structural_audit(synth.index_dir / "kg.json", registry=RevokedRegistry(), index_dir=synth.index_dir,
                         knowledge_dir=synth.knowledge_dir, normalized_dir=synth.knowledge_data_dir / "normalized")
    assert raised.value.exit_code == 3
    assert "evidence_source_not_allowed" in {row["code"] for row in raised.value.result["errors"]}
