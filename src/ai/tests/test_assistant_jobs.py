"""Assistant runners: fixture + production adapter, gate, identity, stages (14-02 Task 2, D-30)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from wsi_ai.generation.config import GenerationSettings
from wsi_ai.generation.identity import components_for, compute_answer_id, compute_insight_id
from wsi_ai.generation.safety_texts import load_text_set
from wsi_ai.generation.sanitize import sanitize_question
from wsi_ai.workers.assistant_store import AssistantStore

TEXTS = load_text_set()
REPO_ROOT = Path(__file__).resolve().parents[3]
GENERATION_FIXTURES = Path(__file__).parent / "fixtures" / "generation"


def _trained_result() -> dict:
    return json.loads((GENERATION_FIXTURES / "result_trained_fixture.json").read_bytes())


def _glossary_knowledge(tmp_path: Path) -> Path:
    """Tmp knowledge dir carrying a copy of the real glossary file (read-only copy)."""
    knowledge = tmp_path / "knowledge"
    target = knowledge / "glossary"
    target.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(
        REPO_ROOT / "knowledge" / "glossary" / "nsclc_terms.en-vi.yaml",
        target / "nsclc_terms.en-vi.yaml",
    )
    return knowledge


def _slide(tmp_path: Path) -> tuple[Path, str]:
    from wsi_ai.slide_identity import slide_file_version

    slide = tmp_path / "slide.svs"
    slide.write_bytes(b"fake-slide-bytes")
    return slide, slide_file_version(slide)


def _write_result(processed: Path, slide_id: str, result: dict) -> None:
    from wsi_ai.inference.results import INFERENCE_DIRNAME, INFERENCE_RESULT

    target = processed / slide_id / INFERENCE_DIRNAME / result["inference_id"]
    target.mkdir(parents=True, exist_ok=True)
    (target / INFERENCE_RESULT).write_text(json.dumps(result), encoding="utf-8")


def _llm_mapping(**overrides) -> dict:
    params = {
        "provider": "fake",
        "fake_scenario": "normal",
        "allow_fake_llm": True,
        "assistant_dir": Path("/tmp") / "assistant",
        "knowledge_dir": REPO_ROOT / "knowledge",
    }
    params.update(overrides)
    return GenerationSettings(**params).to_mapping()


def _spec(
    tmp_path: Path,
    processed: Path,
    slide_id: str,
    slide_path: Path,
    slide_version: str,
    result: dict,
    *,
    retriever: str = "fixture",
    query_embedder: str = "fake",
    index_id: str = "idx_synthetic_fixture",
    llm_provider: str = "fake",
    allow_fake_llm: bool = True,
    allow_synthetic_models: bool = True,
    pipeline_test_mode: bool = True,
    extra: dict | None = None,
) -> dict:
    assistant_db = tmp_path / "assistant.sqlite3"
    audit_db = tmp_path / "audit.sqlite3"
    knowledge = _glossary_knowledge(tmp_path)
    spec = {
        "kind_version": 1,
        "inference_id": result["inference_id"],
        "slide_id": slide_id,
        "slide_path": str(slide_path),
        "expected_slide_version": slide_version,
        "language": "en",
        "index_id": index_id,
        "model_id": result.get("model_id", "fixture_model"),
        "model_weights_sha256": "0" * 64,
        "processed_dir": str(processed),
        "models_dir": str(tmp_path / "models"),
        "indexes_dir": str(tmp_path / "indexes"),
        "knowledge_dir": str(knowledge),
        "assistant_db": str(assistant_db),
        "audit_db": str(audit_db),
        "retriever": retriever,
        "llm": _llm_mapping(provider=llm_provider, allow_fake_llm=allow_fake_llm),
        "allow_synthetic_models": allow_synthetic_models,
        "allow_fake_llm": allow_fake_llm,
        "pipeline_test_mode": pipeline_test_mode,
        "query_embedder": query_embedder,
        "ollama_host": "http://127.0.0.1:11434",
        "gpu_lease_wait_s": 5,
        "_job_id": "job_0123456789abcdef",
    }
    if extra:
        spec.update(extra)
    return spec


def _fixture_components(kind: str, result: dict, settings: GenerationSettings, **kwargs):
    from wsi_ai.generation.glossary import load_glossary
    from wsi_ai.generation.testing.fixture_retriever import FixtureRetriever

    retriever = FixtureRetriever(allow_fake_llm=True)
    glossary = load_glossary(REPO_ROOT / "knowledge")
    return components_for(
        kind,
        inference_id=result["inference_id"],
        index_identity=retriever.index_identity(),
        language="en",
        synthetic=True,
        settings=settings,
        texts=TEXTS,
        glossary=glossary,
        **kwargs,
    )


def _run_insight(spec: dict) -> dict:
    from wsi_ai.workers.assistant_jobs import run_insight_report_job

    stages: list = []

    def _progress(stage, done=None, total=None, message=None):
        stages.append((stage, done, total))

    outcome = run_insight_report_job(dict(spec), _progress)
    return {"pointers": outcome, "stages": stages}


def test_insight_report_job_fixture_path(tmp_path):
    """End-to-end insight job on test doubles: row completed, artifacts on disk."""
    from wsi_ai.inference.results import INFERENCE_PIPELINE_VERSION

    assert INFERENCE_PIPELINE_VERSION == "1.1.0"
    processed = tmp_path / "processed"
    slide_id = "slide_0123456789abcd"
    slide_path, slide_version = _slide(tmp_path)
    result = _trained_result()
    result = {**result, "slide_id": slide_id, "slide_version": slide_version}
    _write_result(processed, slide_id, result)
    settings = GenerationSettings.from_mapping(_llm_mapping())
    insight_id = compute_insight_id(_fixture_components("insight", result, settings))
    spec = _spec(tmp_path, processed, slide_id, slide_path, slide_version, result,
                 extra={"insight_id": insight_id})
    store = AssistantStore(tmp_path / "assistant.sqlite3")
    store.upsert_insight_queued(
        insight_id=insight_id, inference_id=result["inference_id"], slide_id=slide_id,
        model_id=result["model_id"], language="en", index_id="idx_synthetic_fixture",
        identity_json="{}", honesty_level="SYNTHETIC-TESTED", synthetic=True,
    )
    ran = _run_insight(spec)
    pointers = ran["pointers"]
    assert pointers["insight_id"] == insight_id
    assert pointers["outcome"] in ("generated", "repaired", "fallback")
    assert pointers["request_id"].startswith("gen_")
    assert pointers["cache_hit"] is False
    row = store.get_insight(insight_id)
    assert row["status"] == "completed" and row["answer_sha256"]
    # Prune-hook source: the completed row's index is referenced (D-25).
    assert store.referenced_index_ids() == ["idx_synthetic_fixture"]
    entry = processed / slide_id / "insights" / insight_id
    assert (entry / "answer.json").is_file()
    assert (entry / "evidence.json").is_file()
    assert (entry / "identity.json").is_file()
    # Stage sequence: generating carries tokens_out with no total (never a UI percentage).
    generating = [stage for stage in ran["stages"] if stage[0] == "generating"]
    assert generating and all(total is None for _stage, _done, total in generating)
    assert any(stage[0] == "persisting" for stage in ran["stages"])
    # Second run is a cache hit with identical pointers.
    again = _run_insight(spec)
    assert again["pointers"]["cache_hit"] is True
    assert again["pointers"]["request_id"] != pointers["request_id"]


def test_insight_followup_job_completes_sharing_turns(tmp_path):
    """A follow-up job completes every active turn sharing the answer id (R-35 rebuild)."""
    from wsi_ai.generation.glossary import load_glossary
    from wsi_ai.workers.assistant_jobs import run_insight_followup_job

    processed = tmp_path / "processed"
    slide_id = "slide_0123456789abcd"
    slide_path, slide_version = _slide(tmp_path)
    result = _trained_result()
    result = {**result, "slide_id": slide_id, "slide_version": slide_version}
    _write_result(processed, slide_id, result)
    settings = GenerationSettings.from_mapping(_llm_mapping())
    sq = sanitize_question("What tests might the doctor recommend?")
    answer_id = compute_answer_id(_fixture_components(
        "followup", result, settings, question_id_text=sq.id_text))
    store = AssistantStore(tmp_path / "assistant.sqlite3")
    conv = store.get_or_create_conversation(
        inference_id=result["inference_id"], slide_id=slide_id, language="en")
    for index, qa_id in enumerate(("qa_aaaaaaaaaaaaaaaa", "qa_bbbbbbbbbbbbbbbb")):
        store.add_turn(
            qa_id=qa_id, conversation_id=conv["conversation_id"],
            question_text=sq.text, question_id_text=sq.id_text,
            question_sha256=sq.raw_sha256, redactions=sq.redactions,
            truncated=sq.truncated, sanitized_json=sq.model_dump_json(),
            suggested_key=None, answer_id=answer_id, route_category="tests",
            route_urgent=False, router_version="router-1.0.0",
            injection_flags_json=json.dumps(list(sq.injection_flags)),
            index_id="idx_synthetic_fixture", status="queued",
            honesty_level="SYNTHETIC-TESTED", synthetic=True,
        )
    spec = _spec(tmp_path, processed, slide_id, slide_path, slide_version, result,
                 extra={"qa_id": "qa_aaaaaaaaaaaaaaaa", "answer_id": answer_id})
    outcome = run_insight_followup_job(dict(spec), None)
    assert outcome["answer_id"] == answer_id
    assert outcome["outcome"] in ("generated", "repaired", "fallback")
    assert store.get_turn("qa_aaaaaaaaaaaaaaaa")["status"] == "completed"
    assert store.get_turn("qa_bbbbbbbbbbbbbbbb")["status"] == "completed"
    assert store.active_turn(conv["conversation_id"]) is None
    glossary = load_glossary(REPO_ROOT / "knowledge")
    assert glossary.sha256


def test_worker_refuses_stale_pipeline_version(tmp_path):
    """A 1.0.0 trained result fails the job with inference_pipeline_stale (R-47)."""
    from wsi_ai.workers.assistant_jobs import run_insight_report_job
    from wsi_ai.workers.errors import KNOWN_ERROR_CODES

    processed = tmp_path / "processed"
    slide_id = "slide_0123456789abcd"
    slide_path, slide_version = _slide(tmp_path)
    cases = json.loads(
        (Path(__file__).parent / "fixtures" / "inference_pipeline_versions.json").read_bytes()
    )
    stale = next(case["result"] for case in cases["cases"] if case["case_id"] == "real_stale_1_0_0")
    stale = {**stale, "slide_id": slide_id, "slide_version": slide_version}
    _write_result(processed, slide_id, stale)
    spec = _spec(
        tmp_path, processed, slide_id, slide_path, slide_version, stale,
        allow_synthetic_models=False, pipeline_test_mode=False,
        extra={"insight_id": "ins_ffffffffffffffff"},
    )
    store = AssistantStore(tmp_path / "assistant.sqlite3")
    store.upsert_insight_queued(
        insight_id="ins_ffffffffffffffff", inference_id=stale["inference_id"],
        slide_id=slide_id, model_id=stale["model_id"], language="en",
        index_id="idx_0123456789abcdef", identity_json="{}",
        honesty_level="TRAINED-ON-REAL",
    )
    with pytest.raises(Exception):
        run_insight_report_job(dict(spec), None)
    row = store.get_insight("ins_ffffffffffffffff")
    assert row["status"] == "failed"
    assert row["error_code"] == "inference_pipeline_stale"
    assert row["error_code"] in KNOWN_ERROR_CODES


def test_identity_mismatch_marks_row_failed(tmp_path):
    from wsi_ai.workers.assistant_jobs import run_insight_report_job

    processed = tmp_path / "processed"
    slide_id = "slide_0123456789abcd"
    slide_path, slide_version = _slide(tmp_path)
    result = _trained_result()
    result = {**result, "slide_id": slide_id, "slide_version": slide_version}
    _write_result(processed, slide_id, result)
    spec = _spec(tmp_path, processed, slide_id, slide_path, slide_version, result,
                 extra={"insight_id": "ins_ffffffffffffffff"})
    store = AssistantStore(tmp_path / "assistant.sqlite3")
    store.upsert_insight_queued(
        insight_id="ins_ffffffffffffffff", inference_id=result["inference_id"],
        slide_id=slide_id, model_id=result["model_id"], language="en",
        index_id="idx_synthetic_fixture", identity_json="{}",
        honesty_level="SYNTHETIC-TESTED", synthetic=True,
    )
    with pytest.raises(Exception):
        run_insight_report_job(dict(spec), None)
    row = store.get_insight("ins_ffffffffffffffff")
    assert row["status"] == "failed" and row["error_code"] == "identity_mismatch"


def test_missing_result_marks_known_failure_code(tmp_path):
    from wsi_ai.workers.assistant_jobs import run_insight_report_job
    from wsi_ai.workers.errors import KNOWN_ERROR_CODES

    processed = tmp_path / "processed"
    slide_id = "slide_0123456789abcd"
    slide_path, slide_version = _slide(tmp_path)
    result = _trained_result()
    result = {**result, "slide_id": slide_id, "slide_version": slide_version}
    spec = _spec(tmp_path, processed, slide_id, slide_path, slide_version, result,
                 extra={"insight_id": "ins_eeeeeeeeeeeeeeee"})
    store = AssistantStore(tmp_path / "assistant.sqlite3")
    store.upsert_insight_queued(
        insight_id="ins_eeeeeeeeeeeeeeee", inference_id=result["inference_id"],
        slide_id=slide_id, model_id=result["model_id"], language="en",
        index_id="idx_synthetic_fixture", identity_json="{}",
        honesty_level="SYNTHETIC-TESTED", synthetic=True,
    )
    with pytest.raises(Exception):
        run_insight_report_job(dict(spec), None)
    row = store.get_insight("ins_eeeeeeeeeeeeeeee")
    assert row["status"] == "failed" and row["error_code"] in KNOWN_ERROR_CODES


def test_stale_slide_marks_stale_inference(tmp_path):
    from wsi_ai.workers.assistant_jobs import run_insight_report_job

    processed = tmp_path / "processed"
    slide_id = "slide_0123456789abcd"
    slide_path, _version = _slide(tmp_path)
    result = _trained_result()
    result = {**result, "slide_id": slide_id, "slide_version": "stale-version"}
    _write_result(processed, slide_id, result)
    spec = _spec(tmp_path, processed, slide_id, slide_path, "stale-version", result,
                 extra={"insight_id": "ins_dddddddddddddddd"})
    # The slide file changed after the spec was built.
    with open(slide_path, "wb") as handle:
        handle.write(b"changed-bytes")
    store = AssistantStore(tmp_path / "assistant.sqlite3")
    store.upsert_insight_queued(
        insight_id="ins_dddddddddddddddd", inference_id=result["inference_id"],
        slide_id=slide_id, model_id=result["model_id"], language="en",
        index_id="idx_synthetic_fixture", identity_json="{}",
        honesty_level="SYNTHETIC-TESTED", synthetic=True,
    )
    with pytest.raises(Exception):
        run_insight_report_job(dict(spec), None)
    assert store.get_insight("ins_dddddddddddddddd")["error_code"] == "stale_inference"


def test_spec_carries_no_fixture_switch_or_question_text():
    """The spec shape never enables fixture evidence or quotes (R-45/R-46)."""
    import inspect

    import wsi_ai.workers.assistant_jobs as jobs_module

    source = inspect.getsource(jobs_module)
    assert "allow_fixture_evidence" not in source
    assert "allow_synthetic_corpus" not in source
    assert "question_text" not in source


def test_retriever_open_call_shape(tmp_path, monkeypatch):
    """The production open uses the R-46 shape; the synthetic switch is env-only."""
    import wsi_ai.retrieval.index as index_module
    from wsi_ai.retrieval.config import RetrievalSettings
    from wsi_ai.workers import assistant_jobs as jobs_module

    calls: dict = {}
    real_from_env = RetrievalSettings.from_env

    def _spy_from_env(environ=None, **kwargs):
        calls["environ_keys"] = sorted((environ or {}).keys())
        calls["kwargs"] = {key: str(value) for key, value in kwargs.items()}
        return real_from_env(environ, **kwargs)

    def _fake_open(settings, index_id=None, *, embedder=None):
        calls["open"] = {"index_id": index_id, "embedder": type(embedder).__name__}
        raise RuntimeError("stop after shape capture")

    monkeypatch.setattr(RetrievalSettings, "from_env", classmethod(lambda cls, e=None, **k: _spy_from_env(e, **k)))
    monkeypatch.setattr(index_module, "open_rag_index", _fake_open)
    monkeypatch.setattr(
        "wsi_ai.retrieval.knowledge_io.read_index_manifest",
        lambda *args, **kwargs: _ManifestStub(),
    )
    processed = tmp_path / "processed"
    slide_id = "slide_0123456789abcd"
    slide_path, slide_version = _slide(tmp_path)
    result = _trained_result()
    result = {**result, "slide_id": slide_id, "slide_version": slide_version}
    spec = _spec(tmp_path, processed, slide_id, slide_path, slide_version, result,
                 retriever="graphrag", query_embedder="ollama",
                 extra={"insight_id": "ins_cccccccccccccccc"})
    with pytest.raises(RuntimeError, match="stop after shape capture"):
        jobs_module._open_retriever(spec)
    assert calls["open"] == {"index_id": "idx_synthetic_fixture", "embedder": "NoneType"}
    assert Path(calls["kwargs"]["indexes_dir"]).is_absolute()
    assert Path(calls["kwargs"]["knowledge_dir"]).is_absolute()
    assert "WSI_ALLOW_SYNTHETIC_CORPUS" not in calls["environ_keys"]


class _ManifestStub:
    embedder = {"key": "ollama:bge-m3:567m", "digest": "x"}


def test_module_import_is_torch_and_qdrant_free():
    proc = subprocess.run(
        [sys.executable, "-c",
         "import sys, wsi_ai.workers.assistant_jobs; "
         "bad=[m for m in sys.modules if m.split('.')[0] in "
         "('torch','torchvision','timm','qdrant_client')]; "
         "assert not bad, bad"],
        capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0, proc.stderr[-2000:]


def _synth_templates() -> str:
    """The synthetic-scoped query templates (owner: test_retrieval_retriever)."""
    from test_retrieval_retriever import TEMPLATES_YAML

    return TEMPLATES_YAML


_SYNTH_TEMPLATES = None  # reserved name; templates resolve via _synth_templates()


# ------------------------------------------------- production adapter (real synthetic index)

@pytest.fixture(scope="module")
def built_synth(tmp_path_factory):
    """One shared 4-source synthetic build (retrieval testing seam)."""
    from wsi_ai.retrieval.testing.synthetic import build_synthetic_index

    return build_synthetic_index(tmp_path_factory.mktemp("assistant-synth"), activate=True)


@pytest.fixture()
def prod_knowledge(tmp_path, built_synth):
    """Writable knowledge copy with synthetic-scoped templates plus the real glossary file."""
    knowledge = tmp_path / "knowledge"
    shutil.copytree(built_synth.knowledge_dir, knowledge)
    queries = knowledge / "queries"
    queries.mkdir(parents=True, exist_ok=True)
    (queries / "templates.yaml").write_text(_synth_templates(), encoding="utf-8")
    glossary = knowledge / "glossary"
    glossary.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(
        REPO_ROOT / "knowledge" / "glossary" / "nsclc_terms.en-vi.yaml",
        glossary / "nsclc_terms.en-vi.yaml",
    )
    return knowledge


def _prod_spec(tmp_path, processed, slide_id, slide_path, slide_version, result,
               built_synth, knowledge, **overrides):
    params = {
        "retriever": "graphrag",
        "query_embedder": "fake",
        "index_id": built_synth.index_id,
        "extra": {"insight_id": "ins_9999999999999999"},
    }
    params.update(overrides)
    spec = _spec(tmp_path, processed, slide_id, slide_path, slide_version, result, **params)
    spec["indexes_dir"] = str(built_synth.indexes_dir)
    spec["knowledge_dir"] = str(knowledge)
    return spec


def test_production_adapter_shape_and_switch(tmp_path, built_synth, prod_knowledge, monkeypatch):
    """The R-46 open shape works; the synthetic switch travels only in the worker env."""
    from wsi_ai.workers.assistant_jobs import RetrieverAdapter, _open_retriever

    processed = tmp_path / "processed"
    slide_id = "slide_0123456789abcd"
    slide_path, slide_version = _slide(tmp_path)
    result = _trained_result()
    result = {**result, "slide_id": slide_id, "slide_version": slide_version}
    spec = _prod_spec(tmp_path, processed, slide_id, slide_path, slide_version, result,
                      built_synth, prod_knowledge)
    # Without the worker-env switch the synthetic index refuses (synthetic_refused).
    monkeypatch.delenv("WSI_ALLOW_SYNTHETIC_CORPUS", raising=False)
    with pytest.raises(Exception) as caught:
        _open_retriever(spec)
    assert getattr(caught.value, "error_code", None) == "index_incompatible"
    assert getattr(caught.value, "reason", None) == "synthetic_refused"
    # With the switch (JobService worker_env) the adapter opens.
    monkeypatch.setenv("WSI_ALLOW_SYNTHETIC_CORPUS", "1")
    adapter = _open_retriever(spec)
    assert isinstance(adapter, RetrieverAdapter)
    identity = adapter.index_identity()
    assert identity["index_id"] == built_synth.index_id
    assert identity["retrieval_signature"]
    snapshot = adapter.attribution_snapshot()
    assert snapshot["sources"]


def test_embedder_mismatch_refused(tmp_path, built_synth, prod_knowledge, monkeypatch):
    """A manifest/query-embedder provider mismatch is index_incompatible (embedder_mismatch)."""
    from wsi_ai.workers.assistant_jobs import _open_retriever

    monkeypatch.setenv("WSI_ALLOW_SYNTHETIC_CORPUS", "1")
    processed = tmp_path / "processed"
    slide_id = "slide_0123456789abcd"
    slide_path, slide_version = _slide(tmp_path)
    result = _trained_result()
    result = {**result, "slide_id": slide_id, "slide_version": slide_version}
    spec = _prod_spec(tmp_path, processed, slide_id, slide_path, slide_version, result,
                      built_synth, prod_knowledge, query_embedder="ollama")
    with pytest.raises(Exception) as caught:
        _open_retriever(spec)
    assert getattr(caught.value, "error_code", None) == "index_incompatible"
    assert getattr(caught.value, "reason", None) == "embedder_mismatch"


def test_adapter_unwraps_d32_wrapper_to_raw_pack():
    """RetrieverAdapter hands the pipeline the raw EvidencePack-1.0 mapping.

    ``GraphRAGRetriever.retrieve`` speaks the D-32 wrapper
    (``{status, status_reason, index_id, content_sha256, pack}``) while the
    Phase 13 protocol trades the raw pack (the ``FixtureRetriever`` shape the
    pipeline validates). The adapter normalises both to the raw pack; without
    the unwrap the worker hashed a pack with no ``input.intent`` and refused
    with ``grounding_failed`` on healthy retrieval (found live 2026-10-23 in
    14-03 Task 5).
    """
    from wsi_ai.generation.testing.fixture_retriever import FixtureRetriever
    from wsi_ai.workers.assistant_jobs import RetrieverAdapter

    raw = FixtureRetriever(allow_fake_llm=True).retrieve(
        task_id="tcga_nsclc_luad_lusc", predicted_label="LUAD", confidence=None,
        intent="summary", question=None, language="en",
    )
    assert raw["input"]["intent"] == "summary"

    class _WrapperInner:
        def retrieve(self, **kwargs):
            assert kwargs["intent"] == "summary"
            return {
                "status": "ok",
                "status_reason": "complete",
                "index_id": "idx_probe",
                "content_sha256": "0" * 64,
                "pack": json.loads(json.dumps(raw)),
            }

        def index_identity(self):
            return {"index_id": "idx_probe"}

    got = RetrieverAdapter(None, _WrapperInner()).retrieve(
        task_id="t", predicted_label="LUAD", confidence=None,
        intent="summary", question=None, language="en",
    )
    assert got == raw
    assert got["input"]["intent"] == "summary"

    class _RawInner(_WrapperInner):
        def retrieve(self, **kwargs):
            return json.loads(json.dumps(raw))

    passthrough = RetrieverAdapter(None, _RawInner()).retrieve(
        task_id="t", predicted_label="LUAD", confidence=None,
        intent="summary", question=None, language="en",
    )
    assert passthrough == raw


def test_production_job_insufficient_evidence_falls_back_honestly(
    tmp_path, built_synth, prod_knowledge, monkeypatch
):
    """A full production job on the tiny synthetic index falls back honestly (D-16/D-40, D-30).

    The index is made KG-poor (same nodes, no edges): since ADR-63 the
    synthetic KG's evidence survives provenance, so the unmodified index
    generates from graph neighbours even when every vector is under the
    default floor. With nothing to traverse, default-floor retrieval finds no
    candidates for the insight intents, so
    the pipeline renders the no-evidence fallback with zero LLM calls: the
    job returns ``fallback`` and the row completes with no error code. (This
    test previously expected ``failed``/``grounding_failed``; that
    expectation pinned the 14-03 Task 5 live bug where the adapter handed the
    pipeline the D-32 wrapper instead of the raw pack, so even healthy
    retrieval refused inside ``evidence_json_bytes``.)
    """
    import dataclasses
    from types import SimpleNamespace

    from wsi_ai.generation.glossary import load_glossary
    from wsi_ai.retrieval import index as index_mod
    from wsi_ai.workers.assistant_jobs import _open_retriever, run_insight_report_job

    real_open = index_mod.open_rag_index

    def _open_kg_poor(*args, **kwargs):
        rag = real_open(*args, **kwargs)
        return dataclasses.replace(rag, kg=SimpleNamespace(nodes=rag.kg.nodes, edges=[]))

    monkeypatch.setattr(index_mod, "open_rag_index", _open_kg_poor)
    monkeypatch.setenv("WSI_ALLOW_SYNTHETIC_CORPUS", "1")
    processed = tmp_path / "processed"
    slide_id = "slide_0123456789abcd"
    slide_path, slide_version = _slide(tmp_path)
    result = _trained_result()
    result = {**result, "slide_id": slide_id, "slide_version": slide_version}
    _write_result(processed, slide_id, result)
    spec = _prod_spec(tmp_path, processed, slide_id, slide_path, slide_version, result,
                      built_synth, prod_knowledge)
    base_settings = GenerationSettings.from_mapping(spec["llm"])
    settings = dataclasses.replace(
        base_settings, allow_fake_llm=True, allow_synthetic=True)
    adapter = _open_retriever(spec)
    glossary = load_glossary(Path(spec["knowledge_dir"]))
    insight_id = compute_insight_id(components_for(
        "insight", inference_id=result["inference_id"],
        index_identity=adapter.index_identity(), language="en", synthetic=True,
        settings=settings, texts=TEXTS, glossary=glossary,
    ))
    spec["insight_id"] = insight_id
    store = AssistantStore(tmp_path / "assistant.sqlite3")
    store.upsert_insight_queued(
        insight_id=insight_id, inference_id=result["inference_id"], slide_id=slide_id,
        model_id=result["model_id"], language="en", index_id=built_synth.index_id,
        identity_json="{}", honesty_level="SYNTHETIC-TESTED", synthetic=True,
    )
    outcome = run_insight_report_job(dict(spec), None)
    assert outcome["outcome"] == "fallback"
    row = store.get_insight(insight_id)
    assert row["status"] == "completed"
    assert row["outcome"] == "fallback"
    assert row["error_code"] is None


def test_worker_error_single_identity_matrix(tmp_path_factory, tmp_path):
    """Every corruption row + templates_incompatible maps to one code via the worker (XR-10)."""
    from wsi_ai.knowledge.errors import IndexIncompatibleError
    from wsi_ai.knowledge.testing.index_corruptions import (
        INDEX_CORRUPTION_CASES,
        apply_index_corruption,
    )
    from wsi_ai.retrieval import knowledge_io
    from wsi_ai.retrieval.config import RetrievalSettings
    from wsi_ai.retrieval.index import open_rag_index
    from wsi_ai.retrieval.testing.synthetic import build_synthetic_index
    from wsi_ai.workers.analysis_worker import classify_error
    from wsi_ai.workers.errors import KNOWN_ERROR_CODES, PUBLIC_MESSAGES

    assert len(INDEX_CORRUPTION_CASES) == 23
    built = build_synthetic_index(tmp_path_factory.mktemp("assistant-matrix"), activate=True)
    collisions = REPO_ROOT / "src" / "ai" / "tests" / "fixtures" / "knowledge" / "alias_collisions"
    failures: list[str] = []
    for case in INDEX_CORRUPTION_CASES:
        setup = apply_index_corruption(
            built, case.case_id, tmp_root=tmp_path / "cases", alias_fixture_dir=collisions)
        queries = setup.knowledge_dir / "queries"
        queries.mkdir(parents=True, exist_ok=True)
        (queries / "templates.yaml").write_text(_synth_templates(), encoding="utf-8")
        try:
            knowledge_io.open_verified_index(
                setup.indexes_dir, setup.index_id, knowledge_dir=setup.knowledge_dir,
                embedder=setup.embedder, environ=setup.environ)
            failures.append(f"{case.case_id}: opened, expected refusal")
            continue
        except Exception as exc:  # noqa: BLE001 - the matrix asserts on it
            code, message = classify_error(exc, torch_free=True)
            if code != exc.error_code or code not in KNOWN_ERROR_CODES:
                failures.append(f"{case.case_id}: code={code} expected={exc.error_code}")
            elif message != PUBLIC_MESSAGES[code]:
                failures.append(f"{case.case_id}: non-fixed message")
            elif type(exc).__module__.startswith("wsi_ai.workers"):
                failures.append(f"{case.case_id}: worker-owned index class")
    # The Phase 12 wrapper-only reason rides the same single identity.
    knowledge = tmp_path / "knowledge-bad-tpl"
    shutil.copytree(built.knowledge_dir, knowledge)
    queries = knowledge / "queries"
    queries.mkdir(parents=True, exist_ok=True)
    (queries / "templates.yaml").write_text(
        _synth_templates().replace('"qf-1.0.0"', '"qf-9.9.9"'))
    settings = RetrievalSettings.from_env(
        {"WSI_ALLOW_SYNTHETIC_CORPUS": "1"},
        indexes_dir=built.indexes_dir, knowledge_dir=knowledge)
    try:
        open_rag_index(settings, built.index_id)
        failures.append("templates_incompatible: opened, expected refusal")
    except IndexIncompatibleError as exc:
        assert exc.reason == "templates_incompatible"
        code, _message = classify_error(exc, torch_free=True)
        if code != "index_incompatible":
            failures.append(f"templates_incompatible: code={code}")
    assert failures == []


def test_on_disk_index_error_fails_job(tmp_path, built_synth, prod_knowledge, monkeypatch):
    """A corrupted on-disk index fails the job with the mapped worker code."""
    from wsi_ai.knowledge.testing.index_corruptions import apply_index_corruption
    from wsi_ai.workers.assistant_jobs import _open_retriever
    from wsi_ai.workers.errors import KNOWN_ERROR_CODES

    monkeypatch.setenv("WSI_ALLOW_SYNTHETIC_CORPUS", "1")
    case_id = "schema_unsupported"
    setup = apply_index_corruption(
        built_synth, case_id, tmp_root=tmp_path / "corrupt",
        alias_fixture_dir=(
            REPO_ROOT / "src" / "ai" / "tests" / "fixtures" / "knowledge" / "alias_collisions"
        ),
    )
    queries = setup.knowledge_dir / "queries"
    queries.mkdir(parents=True, exist_ok=True)
    (queries / "templates.yaml").write_text(_synth_templates(), encoding="utf-8")
    from wsi_ai.retrieval import knowledge_io

    manifest = knowledge_io.read_index_manifest(setup.indexes_dir, setup.index_id)
    processed = tmp_path / "processed"
    slide_id = "slide_0123456789abcd"
    slide_path, slide_version = _slide(tmp_path)
    result = _trained_result()
    result = {**result, "slide_id": slide_id, "slide_version": slide_version}
    spec = _prod_spec(tmp_path, processed, slide_id, slide_path, slide_version, result,
                      built_synth, prod_knowledge)
    spec["indexes_dir"] = str(setup.indexes_dir)
    spec["knowledge_dir"] = str(setup.knowledge_dir)
    spec["index_id"] = setup.index_id
    assert manifest.index_id == setup.index_id
    with pytest.raises(Exception) as caught:
        _open_retriever(spec)
    assert getattr(caught.value, "error_code", None) in KNOWN_ERROR_CODES
