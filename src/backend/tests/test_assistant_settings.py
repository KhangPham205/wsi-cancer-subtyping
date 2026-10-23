"""Assistant settings: refusals, generation mapping, worker env (14-02 Task 1, D-18/D-19).

Every test builds Settings under tmp (R-40: never the real data/assistant).
"""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from app.core.config import Settings
from tests.settings_factory import make_test_settings


def _settings(tmp_path: Path, **overrides) -> Settings:
    data_dir = tmp_path / "raw"
    data_dir.mkdir(exist_ok=True)
    return make_test_settings(tmp_path, data_dir, **overrides)


def test_defaults_are_safe(tmp_path):
    settings = _settings(tmp_path)
    assert settings.assistant_enabled is True
    assert settings.allow_synthetic_corpus is False
    assert settings.allow_fake_llm is False
    assert settings.retriever == "graphrag"
    assert settings.assistant_query_embedder == "ollama"
    assert settings.llm_provider == "ollama"
    assert settings.llm_model == "qwen2.5:7b-instruct-q4_K_M"
    assert settings.llm_max_repairs_report == 2
    assert settings.llm_max_repairs_followup == 1
    assert settings.qa_max_turns == 30
    assert settings.qa_max_question_chars == 500
    assert settings.assistant_status_ttl_s == 5


def test_fake_provider_refused_without_flag(tmp_path):
    with pytest.raises(Exception, match="ALLOW_FAKE_LLM"):
        _settings(tmp_path, llm_provider="fake")


def test_fixture_retriever_refused_without_flag(tmp_path):
    with pytest.raises(Exception, match="ALLOW_FAKE_LLM"):
        _settings(tmp_path, retriever="fixture")


def test_fake_provider_allowed_with_flag(tmp_path):
    settings = _settings(
        tmp_path, llm_provider="fake", retriever="fixture", allow_fake_llm=True,
        allow_synthetic_corpus=True,
    )
    assert settings.llm_provider == "fake"


def test_synthetic_corpus_requires_fake_llm(tmp_path):
    with pytest.raises(Exception, match="ALLOW_FAKE_LLM"):
        _settings(tmp_path, allow_synthetic_corpus=True)


def test_synthetic_corpus_only_string_1_is_true(tmp_path):
    assert _settings(
        tmp_path, allow_synthetic_corpus="1", allow_fake_llm=True,
    ).allow_synthetic_corpus is True
    assert _settings(tmp_path, allow_synthetic_corpus="true").allow_synthetic_corpus is False
    assert _settings(tmp_path, allow_synthetic_corpus="yes").allow_synthetic_corpus is False


def test_fake_embedder_requires_both_flags(tmp_path):
    with pytest.raises(Exception, match="ALLOW_FAKE_LLM|ALLOW_SYNTHETIC_CORPUS"):
        _settings(tmp_path, assistant_query_embedder="fake", allow_fake_llm=True)
    with pytest.raises(Exception, match="ALLOW_FAKE_LLM|ALLOW_SYNTHETIC_CORPUS"):
        _settings(tmp_path, assistant_query_embedder="fake", allow_synthetic_corpus="1")
    settings = _settings(
        tmp_path, assistant_query_embedder="fake",
        allow_fake_llm=True, allow_synthetic_corpus="1",
    )
    assert settings.assistant_query_embedder == "fake"


def test_multi_job_concurrency_refused_with_assistant(tmp_path):
    with pytest.raises(Exception, match="ai_max_concurrent_jobs"):
        _settings(tmp_path, ai_max_concurrent_jobs=2)
    # Disabled assistant lifts the single-lane requirement.
    settings = _settings(tmp_path, assistant_enabled=False, ai_max_concurrent_jobs=2)
    assert settings.ai_max_concurrent_jobs == 2


def test_unpinned_model_refused(tmp_path):
    with pytest.raises(Exception, match="not a registered LLM spec"):
        _settings(tmp_path, llm_model="qwen2.5:7b-instruct-q4_K_S")


def test_overcap_repairs_refused(tmp_path):
    with pytest.raises(Exception, match="repair caps"):
        _settings(tmp_path, llm_max_repairs_report=3)
    with pytest.raises(Exception, match="repair caps"):
        _settings(tmp_path, llm_max_repairs_followup=2)


def test_non_loopback_host_refused(tmp_path):
    with pytest.raises(Exception, match="ollama_host"):
        _settings(tmp_path, ollama_host="http://example.com:11434")


def test_relative_assistant_paths_refused(tmp_path):
    with pytest.raises(Exception):
        _settings(tmp_path, assistant_dir="relative/assistant")
    with pytest.raises(Exception):
        _settings(tmp_path, indexes_dir="relative/indexes")


def test_resolved_dirs_stay_in_tmp(tmp_path):
    settings = _settings(tmp_path)
    for path in (
        settings.resolved_assistant_dir,
        settings.assistant_db_path,
        settings.resolved_audit_db,
        settings.resolved_indexes_dir,
        settings.resolved_knowledge_dir,
    ):
        assert path.is_absolute(), path
        assert path.resolve().is_relative_to(tmp_path.resolve()), path
    assert settings.assistant_db_path.name == "assistant.sqlite3"
    assert settings.resolved_audit_db.name == "audit.sqlite3"


def test_generation_env_round_trip_identity_parity(tmp_path):
    """generation_env -> from_env -> to_mapping -> from_mapping is identical (D-19)."""
    from wsi_ai.generation.config import GenerationSettings, KNOWN_ENV_KEYS
    from wsi_ai.generation.identity import components_for
    from wsi_ai.generation.safety_texts import load_text_set

    # Strict equality needs the helper-defaulted directories (from_mapping has
    # no directory keys by design); construction alone writes nothing (R-40).
    raw = tmp_path / "raw"
    raw.mkdir(exist_ok=True)
    settings = Settings(
        _env_file=None, data_dir=raw, processed_dir=tmp_path / "processed",
        models_dir=tmp_path / "models", encoder_weights_dir=tmp_path / "encoders",
        jobs_dir=tmp_path / "jobs", ai_worker_enabled=False,
    )
    env = settings.generation_env()
    # Every mapped key is a Phase 13-owned name (subset of KNOWN_ENV_KEYS);
    # Phase 14-only keys never use the WSI_LLM_/WSI_OLLAMA_ prefixes.
    assert set(env) <= set(KNOWN_ENV_KEYS)
    assert "allow_fixture_evidence" not in env
    assert not any("fixture_evidence" in value for value in env.values())
    gs = GenerationSettings.from_env(env)
    assert GenerationSettings.from_mapping(gs.to_mapping()) == gs
    texts = load_text_set()
    # Fixed retrieval identity + glossary stand-ins: parity only needs both
    # sides to see the same inputs (no index or glossary reads here).
    index_identity = {
        "index_id": "idx_0123456789abcdef",
        "kg_version": "kg_test",
        "qf_version": "qf-1.0.0",
        "retriever_version": "retrieval-1.0.0",
        "embedding_model_id": "fake",
        "retrieval_signature": "sig_test",
    }
    glossary = {"sha256": "0" * 64}

    def _components(settings):
        return components_for(
            "insight", inference_id="inf_0123456789abcdef", language="en",
            synthetic=False, settings=settings, texts=texts,
            index_identity=index_identity, glossary=glossary,
        )

    assert _components(gs) == _components(GenerationSettings.from_mapping(gs.to_mapping()))
    # The mapping round-trips exactly under the isolated factory too (the
    # directory fields have no mapping keys, so compare mappings + identity).
    isolated = _settings(tmp_path)
    gs_iso = GenerationSettings.from_env(isolated.generation_env())
    assert GenerationSettings.from_mapping(gs_iso.to_mapping()).to_mapping() == gs_iso.to_mapping()
    assert _components(gs_iso) == _components(
        GenerationSettings.from_mapping(gs_iso.to_mapping())
    )


def test_production_never_sets_allow_fixture_evidence(tmp_path):
    """No setting, spec key or route can set allow_fixture_evidence (R-45)."""
    settings = _settings(tmp_path)
    assert "allow_fixture_evidence" not in settings.generation_env()
    assert not hasattr(settings, "allow_fixture_evidence")


def test_phase14_only_keys_avoid_llm_ollama_rag_prefixes():
    """Phase 14-only env names never start with WSI_LLM_/WSI_OLLAMA_ (D-18).

    WSI_RAG_INDEX_ID is Phase 12's owned pin (RetrievalSettings.INDEX_ID_ENV),
    mirrored here so the service resolves the same index — it is not Phase
    14-only, so it is excluded from the prefix ban.
    """
    fields = Settings.model_fields
    phase14_only = (
        "assistant_enabled", "assistant_dir", "audit_db", "knowledge_dir", "indexes_dir",
        "retriever", "allow_synthetic_corpus", "assistant_query_embedder",
        "assistant_status_ttl_s", "qa_max_turns", "qa_max_question_chars",
        "gpu_lease_wait_s", "ai_max_concurrent_cpu_jobs",
    )
    for name in phase14_only:
        env = f"WSI_{name.upper()}"
        assert not env.startswith("WSI_LLM_"), env
        assert not env.startswith("WSI_OLLAMA_"), env
        assert not env.startswith("WSI_RAG_"), env
        assert name in fields, name


def test_worker_env_synthetic_switch(tmp_path, monkeypatch):
    """The synthetic-corpus switch travels only through the child env (D-18)."""
    from wsi_ai.workers.job_store import JobStore

    from app.services.job_service import SYNTHETIC_CORPUS_ENV_VAR, JobService

    monkeypatch.setenv(SYNTHETIC_CORPUS_ENV_VAR, "1")  # inherited value must be scrubbed
    store = JobStore(tmp_path / "jobs" / "jobs.sqlite3")
    plain = JobService(store, tmp_path / "logs")
    assert SYNTHETIC_CORPUS_ENV_VAR not in plain._child_env()
    enabled = JobService(store, tmp_path / "logs", worker_env={SYNTHETIC_CORPUS_ENV_VAR: "1"})
    assert enabled._child_env()[SYNTHETIC_CORPUS_ENV_VAR] == "1"


def test_launch_passes_child_env(tmp_path, monkeypatch):
    """_launch applies the child env to the worker process."""
    import subprocess as _subprocess

    from wsi_ai.workers.job_store import JobStore

    from app.services.job_service import SYNTHETIC_CORPUS_ENV_VAR, JobService

    captured: dict = {}

    class _Proc:
        pid = 1234567

        def poll(self):
            return None

    def _fake_popen(cmd, **kwargs):
        captured.update(kwargs)
        return _Proc()

    monkeypatch.setattr(_subprocess, "Popen", _fake_popen)
    store = JobStore(tmp_path / "jobs" / "jobs.sqlite3")
    logs = tmp_path / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    service = JobService(store, logs, worker_env={SYNTHETIC_CORPUS_ENV_VAR: "1"})
    record, created = store.submit("inference", "global", "dedup-child-env", {"a": 1})
    assert created
    service._launch(record, "gpu")
    assert captured["env"][SYNTHETIC_CORPUS_ENV_VAR] == "1"


def test_ollama_marker_deselects_by_default():
    """A plain pytest run deselects ollama-marked tests (D-41)."""
    import tomllib

    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    ini = data["tool"]["pytest"]["ini_options"]
    assert any(str(mark).startswith("ollama") for mark in ini["markers"])
    assert "not ollama" in ini["addopts"]
