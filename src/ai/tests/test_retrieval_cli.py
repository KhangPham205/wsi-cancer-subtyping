"""search/open CLI: intent rules, exits, out-dir writes, delegation (D-35).

All runs are in-process ``main(argv)`` with tmp dirs (R-40 isolation); the
only Ollama contact is the dead-port default, and every live path stays
gated.  No real-index search runs here beyond the synthetic build.
"""

from __future__ import annotations

import dataclasses
import json
import os
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("qdrant_client")

from wsi_ai.retrieval import cli
from wsi_ai.retrieval.config import RetrieverConfig
from wsi_ai.retrieval.testing.synthetic import CORPUS_DIR, build_synthetic_index, make_index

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


@pytest.fixture(scope="module")
def built_index(tmp_path_factory: pytest.TempPathFactory):
    """One shared activated 4-source synthetic build."""
    return build_synthetic_index(tmp_path_factory.mktemp("retrieval-cli-synth"), activate=True)


@pytest.fixture()
def cli_env(built_index, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """Point the CLI at a fixture knowledge copy carrying templates (R-40)."""
    knowledge_dir = tmp_path / "knowledge"
    shutil.copytree(built_index.knowledge_dir, knowledge_dir)
    queries_dir = knowledge_dir / "queries"
    queries_dir.mkdir(parents=True, exist_ok=True)
    (queries_dir / "templates.yaml").write_text(TEMPLATES_YAML, encoding="utf-8")
    env = {
        "WSI_INDEXES_DIR": str(built_index.indexes_dir),
        "WSI_KNOWLEDGE_DIR": str(knowledge_dir),
        "WSI_JOBS_DIR": str(tmp_path / "jobs"),
        "WSI_EXPERIMENTS_RUNS_DIR": str(tmp_path / "runs"),
        "WSI_ALLOW_SYNTHETIC_CORPUS": "1",
    }
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    for key in ("WSI_RAG_INDEX_ID", "WSI_RAG_EMBED_TIMEOUT_S", "WSI_OLLAMA_HOST"):
        monkeypatch.delenv(key, raising=False)
    return env


def _run(argv: list[str], capsys: pytest.CaptureFixture) -> tuple[int, Any]:
    code = cli.main(argv)
    captured = capsys.readouterr()
    return code, json.loads(captured.out)


def test_search_prints_pack(cli_env, capsys: pytest.CaptureFixture) -> None:
    code, payload = _run(
        ["search", "--label", "LUAD", "--intent", "summary", "--set", "similarity_floor=0.0"], capsys
    )
    assert code == 0
    assert payload["status"] == "ok"
    assert payload["items"]
    assert payload["index_id"].startswith("idx_")
    assert payload["retriever"]["config_sha256"] == RetrieverConfig(similarity_floor=0.0).config_sha256


def test_search_default_floor_is_insufficient(cli_env, capsys: pytest.CaptureFixture) -> None:
    """The default vector floor (0.40) refuses the synthetic corpus (similarities sit near 0.11).

    ``--mode vector_only``: since ADR-63 the hybrid default also draws on KG evidence, which the vector floor does
    not gate (see the companion test below).
    """
    code, payload = _run(["search", "--label", "LUAD", "--intent", "summary", "--mode", "vector_only"], capsys)
    assert code == 0
    assert payload["status"] == "insufficient_evidence"
    assert payload["status_reason"] == "no_candidates"


def test_search_default_floor_keeps_kg_evidence_in_hybrid(cli_env, capsys: pytest.CaptureFixture) -> None:
    """ADR-63: under the default floor the hybrid default still ranks the KG evidence chunks (no vector survives)."""
    code, payload = _run(["search", "--label", "LUAD", "--intent", "summary"], capsys)
    assert code == 0
    assert payload["status"] == "ok"
    assert payload["items"] and all(item["signals"]["kg"] for item in payload["items"])


def test_search_two_intents_print_array(cli_env, capsys: pytest.CaptureFixture) -> None:
    code, payload = _run(
        ["search", "--label", "LUAD", "--intent", "summary", "--intent", "next_steps",
         "--set", "similarity_floor=0.0"],
        capsys,
    )
    assert code == 0
    assert [pack["input"]["intent"] for pack in payload] == ["summary", "next_steps"]


def test_question_implies_follow_up(cli_env, capsys: pytest.CaptureFixture) -> None:
    code, payload = _run(
        ["search", "--label", "LUAD", "--question", "What is TTF-1?",
         "--set", "similarity_floor=0.0"],
        capsys,
    )
    assert code == 0
    assert payload["input"]["intent"] == "follow_up"
    assert payload["input"]["question"] == "What is TTF-1?"


def test_question_with_non_follow_up_intent_exit_2(cli_env, capsys: pytest.CaptureFixture) -> None:
    code, payload = _run(["search", "--label", "LUAD", "--intent", "summary", "--question", "Why?"], capsys)
    assert code == 2
    assert payload["error"]["code"] == "invalid_request"


def test_out_dir_writes_evidence_trace_run(cli_env, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    out = Path(cli_env["WSI_EXPERIMENTS_RUNS_DIR"]) / "r1"
    code, _ = _run(
        ["search", "--label", "LUAD", "--intent", "summary", "--set", "similarity_floor=0.0",
         "--out", str(out), "--trace"],
        capsys,
    )
    assert code == 0
    evidence = json.loads((out / "evidence.json").read_text(encoding="utf-8"))
    assert evidence[0]["status"] == "ok"
    from wsi_ai.evidence_io import read_evidence_json

    assert read_evidence_json(out / "evidence.json")[0]["content_sha256"] == evidence[0]["content_sha256"]
    traces = json.loads((out / "trace.json").read_text(encoding="utf-8"))
    assert traces["traces"][0]["intent"] == "summary"
    assert traces["traces"][0]["trace"]["selected"]
    run = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert run["schema"] == "retrieval-run/1.0"
    assert run["honesty_level"] == "SYNTHETIC-TESTED"
    assert run["synthetic"] is True
    assert run["gpu_lease"] == "not_needed"
    assert run["before_gold_freeze"] is False
    assert run["index_identity"]["index_id"].startswith("idx_")
    assert run["evidence_sha256"]
    assert run["created_at"]
    # No paths leak into run files (D-35, T-12-15).
    text = (out / "run.json").read_text(encoding="utf-8")
    assert str(tmp_path) not in text
    assert ".svs" not in text


def test_out_dir_outside_experiments_runs_refused(cli_env, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    code, _ = _run(["search", "--label", "LUAD", "--intent", "summary", "--out", str(tmp_path / "elsewhere")], capsys)
    assert code == 2


def test_index_search_delegation(cli_env, capsys: pytest.CaptureFixture) -> None:
    from wsi_ai.knowledge import cli as knowledge_cli

    # The stub forwards argv in-process to retrieval main: bare positionals
    # reach retrieval, which refuses them (search takes --question, not
    # positionals).  The exit code proves the forward happened in-process.
    code = knowledge_cli.main(["index", "search", "what", "is", "LUAD"])
    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""


def test_index_search_delegation_with_separator(cli_env, capsys: pytest.CaptureFixture) -> None:
    from wsi_ai.knowledge import cli as knowledge_cli

    code = knowledge_cli.main(
        ["index", "search", "--", "--label", "LUAD", "--intent", "summary", "--mode", "vector_only"]
    )
    captured = capsys.readouterr()
    assert code == 0
    payload = json.loads(captured.out)
    # Every flag after the separator reached retrieval: the mode took effect, and the default vector floor refuses.
    assert payload["retriever"]["mode"] == "vector_only"
    assert payload["status"] == "insufficient_evidence"


def test_index_search_bare_flags_forwarded(cli_env, capsys: pytest.CaptureFixture) -> None:
    """The exact SC-1 flag spelling forwards verbatim (12-11 stub fix, D-35)."""
    from wsi_ai.knowledge import cli as knowledge_cli

    code = knowledge_cli.main(["index", "search", "--label", "LUAD", "--intent", "summary"])
    captured = capsys.readouterr()
    assert code == 0
    payload = json.loads(captured.out)
    # The forwarded flags reached retrieval (the status is not the point: ADR-63 KG evidence keeps hybrid ok).
    assert payload["input"]["predicted_label"] == "LUAD"
    assert payload["input"]["intent"] == "summary"
    assert payload["status"] == "ok"
    assert payload["index_id"].startswith("idx_")


def test_exit_code_3_index_missing(cli_env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                   capsys: pytest.CaptureFixture) -> None:
    monkeypatch.setenv("WSI_INDEXES_DIR", str(tmp_path / "empty-indexes"))
    code, payload = _run(["search", "--label", "LUAD", "--intent", "summary"], capsys)
    assert code == 3
    assert payload["error"]["code"] == "index_unavailable"


def test_open_reports_status(cli_env, capsys: pytest.CaptureFixture) -> None:
    code, payload = _run(["open"], capsys)
    assert code == 0
    assert payload["ok"] is True
    assert payload["index_id"].startswith("idx_")
    assert payload["synthetic"] is True
    assert Path(payload["paths"]["indexes_dir"]).is_absolute()
    # open skips the freeze gate: no gold manifest exists in the fixture tree.
    assert not (Path(cli_env["WSI_KNOWLEDGE_DIR"]) / "eval" / "gold_v1" / "manifest.json").exists()


def test_open_missing_index_exit_3(cli_env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                   capsys: pytest.CaptureFixture) -> None:
    monkeypatch.setenv("WSI_INDEXES_DIR", str(tmp_path / "empty-indexes"))
    code, _ = _run(["open"], capsys)
    assert code == 3


def test_gold_split_test_refused(cli_env, capsys: pytest.CaptureFixture) -> None:
    code, payload = _run(["search", "--label", "LUAD", "--gold-split", "test"], capsys)
    assert code == 2
    assert payload["error"]["reason"] == "gold_split_test"


def _block_gpu_lease(monkeypatch: pytest.MonkeyPatch) -> None:
    """Simulate absence of wsi_ai.runtime.gpu_lease (12-03 import-blocker pattern).

    Poisoning sys.modules alone does not suffice: the parent package already
    holds the attribute, so the lazy ``from`` import would still resolve.
    """
    import importlib.abc

    class _BlockLease(importlib.abc.MetaPathFinder):
        def find_spec(self, name, path=None, target=None):
            if name == "wsi_ai.runtime.gpu_lease":
                raise ImportError("blocked wsi_ai.runtime.gpu_lease for absence simulation")
            return None

    monkeypatch.delitem(sys.modules, "wsi_ai.runtime.gpu_lease", raising=False)
    monkeypatch.setattr(sys, "meta_path", [_BlockLease(), *sys.meta_path])
    import wsi_ai.runtime as _runtime_pkg

    # The parent package still holds the attribute from the earlier import;
    # ``from P import S`` would resolve it without consulting the finder.
    monkeypatch.delattr(_runtime_pkg, "gpu_lease", raising=False)
    assert "wsi_ai.runtime.gpu_lease" not in sys.modules


def _minimal_graph():
    """Two unconnected Subtype nodes: enough for label resolution, no KG evidence."""
    import networkx

    from wsi_ai.retrieval.kg_runtime import KnowledgeGraph

    def node(node_id: str, label: str) -> SimpleNamespace:
        return SimpleNamespace(
            id=node_id, type="Subtype",
            name=SimpleNamespace(en=f"Lung {label}", vi=f"Phoi {label}"),
            aliases=SimpleNamespace(en=[], vi=[]),
            task_labels={"tcga_nsclc_luad_lusc": label},
        )

    graph = networkx.MultiDiGraph()
    for model in (node("subtype:luad", "LUAD"), node("subtype:lusc", "LUSC")):
        graph.add_node(model.id, type=model.type, node=model)
    return KnowledgeGraph(graph)


def _nonsynthetic_rig(monkeypatch: pytest.MonkeyPatch):
    """A non-synthetic in-memory index behind a stubbed opener (gate tests only)."""
    from wsi_ai.knowledge.ids import compute_chunk_id

    from wsi_ai.retrieval.testing.synthetic import ScriptedQueryEmbedder

    text = "SYNTHETIC TEST TEXT — not medical guidance: test guideline passage for the freeze gate."
    chunk_id = compute_chunk_id("test_guideline_a", ["Overview"], text, 1)
    from wsi_ai.knowledge.canonical import sha256_hex
    from wsi_ai.knowledge.payload import ChunkPayload

    chunk = ChunkPayload(
        schema_version="chunk-payload/1.0", chunk_id=chunk_id, chunk_ordinal=0,
        doc_id="doc_2222222222222222", source_id="test_guideline_a", source_version="v1",
        source_sha256="ab" * 32, publication_year=2024, section="Overview",
        guideline_context="Test", citation={"text": "Test > Overview (v1).", "locator": "Overview"},
        title="Test Guide", publisher="Test Org", url="https://example.org/test",
        section_path=["Overview"], merged_sections=[],
        licence={"id": "CC-BY-4.0", "display_allowed": True, "display_translation": True, "attribution": "Test Org"},
        retrieved_at="2026-01-01T00:00:00Z", language="en", jurisdiction="US", audience="patient",
        evidence_type="guideline_recommendation", classification_edition=None, topic="overview",
        applicable_labels=["LUAD"], block_types=["paragraph"], text=text,
        text_sha256=sha256_hex(text.encode("utf-8")), embed_text_sha256="cd" * 32,
        char_start=0, char_end=len(text), token_count_est=11, token_count_embedder=None,
        chunker_version="t", normalizer_version="t",
        flags={"synthetic": False, "contains_dosage": False, "first_party": False, "undersized": False},
        dup_index=1,
    )
    import numpy as np

    # Chunk rows match the fake query-embedder dim (256): the manifest pins
    # fake:hash-v1, so _search_embedder rebuilds that backend.
    matrix = np.ascontiguousarray(np.ones((1, 256), dtype="<f4") / 16.0)
    import yaml

    rag = make_index(chunks=[chunk], vectors=matrix, kg=None, spec=None,
                     templates=yaml.safe_load(TEMPLATES_YAML))
    from wsi_ai.knowledge.embedders import EMBEDDER_SPECS

    spec = EMBEDDER_SPECS["fake:hash-v1"]
    rag = dataclasses.replace(
        rag,
        synthetic=False,
        kg=_minimal_graph(),
        manifest=SimpleNamespace(
            sources={"test_guideline_a": {"sections": [["Overview"]], "doc_length": 100000}},
            topics=["overview", "histopathology", "ihc", "care_pathway",
                    "molecular_testing", "referral_mdt", "terminology"],
            payload_schema_version="chunk-payload/1.0",
            kg_schema_version="1.0",
            embedder={"key": spec.key, "provider": spec.provider, "model": spec.model,
                      "digest": spec.digest, "dim": spec.dim, "max_tokens": spec.max_tokens,
                      "query_template": spec.query_template, "document_template": spec.document_template},
        ),
    )
    monkeypatch.setattr(cli, "open_rag_index", lambda settings, index_id=None: rag)
    return rag


def test_real_index_search_refused_before_gold_freeze(cli_env, monkeypatch: pytest.MonkeyPatch,
                                                      capsys: pytest.CaptureFixture) -> None:
    _nonsynthetic_rig(monkeypatch)
    code, payload = _run(["search", "--label", "LUAD", "--intent", "summary"], capsys)
    assert code == 2
    assert payload["error"]["reason"] == "gold_not_frozen"


def test_before_gold_freeze_override_recorded(cli_env, monkeypatch: pytest.MonkeyPatch,
                                              capsys: pytest.CaptureFixture) -> None:
    _nonsynthetic_rig(monkeypatch)
    out = Path(cli_env["WSI_EXPERIMENTS_RUNS_DIR"]) / "pre"
    code, _ = _run(["search", "--label", "LUAD", "--intent", "summary",
                    "--before-gold-freeze", "--out", str(out)], capsys)
    assert code == 0
    run = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert run["before_gold_freeze"] is True
    assert run["honesty_level"] == "REAL-VERIFIED"


def test_check_gold_freeze_unit(tmp_path: Path) -> None:
    assert cli.check_gold_freeze(tmp_path, synthetic=True, before_freeze=False) is True
    assert cli.check_gold_freeze(tmp_path, synthetic=False, before_freeze=False) is False
    assert cli.check_gold_freeze(tmp_path, synthetic=False, before_freeze=True) is True
    frozen = tmp_path / "eval" / "gold_v1"
    frozen.mkdir(parents=True)
    (frozen / "manifest.json").write_text(json.dumps({"frozen_at": "2026-01-01T00:00:00Z"}), encoding="utf-8")
    assert cli.check_gold_freeze(tmp_path, synthetic=False, before_freeze=False) is True


def test_lease_module_missing_exit_4(cli_env, monkeypatch: pytest.MonkeyPatch,
                                     capsys: pytest.CaptureFixture) -> None:
    from wsi_ai.knowledge.embedders import EMBEDDER_SPECS

    spec = EMBEDDER_SPECS["ollama:bge-m3:567m"]
    rag = dataclasses.replace(
        _nonsynthetic_rig(monkeypatch),
        embedder_spec=spec,
        manifest=SimpleNamespace(
            sources={}, topics=["overview"], payload_schema_version="chunk-payload/1.0",
            kg_schema_version="1.0",
            embedder={"key": spec.key, "provider": "ollama", "model": spec.model,
                      "digest": spec.digest, "dim": spec.dim, "max_tokens": spec.max_tokens,
                      "query_template": spec.query_template, "document_template": spec.document_template},
        ),
    )
    monkeypatch.setattr(cli, "open_rag_index", lambda settings, index_id=None: rag)
    _block_gpu_lease(monkeypatch)
    code, payload = _run(["search", "--label", "LUAD", "--intent", "summary", "--before-gold-freeze"], capsys)
    assert code == 4
    assert payload["error"]["reason"] == "gpu_lease_unavailable"


def test_lease_busy_exit_4(cli_env, monkeypatch: pytest.MonkeyPatch,
                           capsys: pytest.CaptureFixture) -> None:
    from wsi_ai.knowledge.embedders import EMBEDDER_SPECS
    from wsi_ai.runtime.gpu_lease import GpuBusyError, GpuLease

    spec = EMBEDDER_SPECS["ollama:bge-m3:567m"]
    rag = dataclasses.replace(
        _nonsynthetic_rig(monkeypatch),
        embedder_spec=spec,
        manifest=SimpleNamespace(
            sources={}, topics=["overview"], payload_schema_version="chunk-payload/1.0",
            kg_schema_version="1.0",
            embedder={"key": spec.key, "provider": "ollama", "model": spec.model,
                      "digest": spec.digest, "dim": spec.dim, "max_tokens": spec.max_tokens,
                      "query_template": spec.query_template, "document_template": spec.document_template},
        ),
    )
    monkeypatch.setattr(cli, "open_rag_index", lambda settings, index_id=None: rag)

    def _busy(self: GpuLease, timeout_s: float = 0.0, **kwargs) -> GpuLease:
        raise GpuBusyError("GPU busy: held by test.", reason="lease_timeout")

    monkeypatch.setattr(GpuLease, "acquire", _busy)
    code, payload = _run(["search", "--label", "LUAD", "--intent", "summary",
                          "--before-gold-freeze", "--lease-wait-s", "0.1"], capsys)
    assert code == 4
    assert payload["error"]["code"] == "gpu_busy"


def test_result_confidence_via_model_confidence(cli_env, tmp_path: Path,
                                                capsys: pytest.CaptureFixture) -> None:
    # The calibrated map differs from the raw one, so the recorded value proves the
    # confidence came from Phase 7's model_confidence (R-30), not class_probabilities.
    result = {
        "task_id": "tcga_nsclc_luad_lusc", "predicted_class": "LUAD",
        "class_probabilities": {"LUAD": 0.9, "LUSC": 0.1},
        "calibrated_class_probabilities": {"LUAD": 0.62, "LUSC": 0.38},
        "model_provenance": "synthetic",
    }
    path = tmp_path / "result.json"
    path.write_text(json.dumps(result), encoding="utf-8")
    code, payload = _run(["search", "--label", "LUAD", "--intent", "summary", "--result", str(path)], capsys)
    assert code == 0, payload
    confidence = payload["input"]["confidence"]
    assert confidence["value"] == 0.62
    assert confidence["calibrated"] is True
    assert confidence["band"] in {"low", "high"}


def test_formulate_without_vectors(cli_env, capsys: pytest.CaptureFixture) -> None:
    kg = CORPUS_DIR / "kg" / "synthetic.kg.yaml"
    code, payload = _run(
        ["formulate", "--label", "LUAD", "--intent", "summary", "--kg", str(kg)], capsys
    )
    assert code == 0
    assert payload["plan_sha256"]


def test_fail_on_insufficient_exit_6(cli_env, capsys: pytest.CaptureFixture) -> None:
    code, payload = _run(
        ["search", "--label", "LUAD", "--intent", "summary", "--mode", "vector_only", "--fail-on-insufficient"], capsys
    )
    assert code == 6
    assert payload["status"] == "insufficient_evidence"
    # An ok pack (hybrid keeps KG evidence under the default floor, ADR-63) never trips the flag.
    code, payload = _run(["search", "--label", "LUAD", "--intent", "summary", "--fail-on-insufficient"], capsys)
    assert code == 0
    assert payload["status"] == "ok"


def test_unknown_override_exit_2(cli_env, capsys: pytest.CaptureFixture) -> None:
    code, payload = _run(["search", "--label", "LUAD", "--intent", "summary", "--set", "nope=1"], capsys)
    assert code == 2
    assert payload["error"]["code"] == "invalid_request"
