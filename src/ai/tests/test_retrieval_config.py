"""Strict retrieval settings and the frozen retriever config (D-06, D-07, R-42).

Every test builds settings from an explicit environ mapping (never
``os.environ``), with tmp directories; only the CWD varies.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from wsi_ai.knowledge.settings import KnowledgeSettings
from wsi_ai.retrieval.config import RetrieverConfig, RetrievalSettings
from wsi_ai.retrieval.errors import ConfigError
from wsi_ai.runtime import paths
from wsi_ai.runtime.paths import PathConfigError


def _env(**overrides: str) -> dict[str, str]:
    return dict(overrides)


def test_defaults_from_helpers_never_cwd(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    settings = RetrievalSettings.from_env(_env())
    assert settings.indexes_dir == paths.rag_indexes_dir({})
    assert settings.knowledge_dir == paths.knowledge_dir({})
    assert settings.pinned_index_id is None
    assert settings.ollama_host == "http://127.0.0.1:11434"
    assert settings.embed_timeout_s == 60.0
    assert settings.allow_synthetic_corpus is False
    assert settings.opener_environ() == {}


def test_defaults_identical_from_two_cwds(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    from_tmp = RetrievalSettings.from_env(_env())
    monkeypatch.chdir(Path(__file__).resolve().parents[1])
    from_ai = RetrievalSettings.from_env(_env())
    assert from_tmp == from_ai


def test_absolute_env_dirs_accepted(tmp_path) -> None:
    env = _env(
        WSI_INDEXES_DIR=str(tmp_path / "idx"),
        WSI_KNOWLEDGE_DIR=str(tmp_path / "kb"),
    )
    settings = RetrievalSettings.from_env(env)
    assert settings.indexes_dir == tmp_path / "idx"
    assert settings.knowledge_dir == tmp_path / "kb"


def test_home_env_dir_accepted_after_expanduser(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    settings = RetrievalSettings.from_env(_env(WSI_INDEXES_DIR="~/idx"))
    assert settings.indexes_dir == tmp_path / "idx"


@pytest.mark.parametrize("rel", ["rel/idx", "../../knowledge", "idx"])
def test_relative_env_dirs_rejected(rel: str) -> None:
    with pytest.raises(PathConfigError):
        RetrievalSettings.from_env(_env(WSI_INDEXES_DIR=rel))
    with pytest.raises(PathConfigError):
        RetrievalSettings.from_env(_env(WSI_KNOWLEDGE_DIR=rel))


def test_relative_keyword_dirs_rejected(tmp_path) -> None:
    with pytest.raises(PathConfigError):
        RetrievalSettings.from_env(_env(), indexes_dir="rel/idx")
    with pytest.raises(PathConfigError):
        RetrievalSettings.from_env(_env(), knowledge_dir=Path("rel/kb"))


def test_absolute_keyword_dirs_override_env(tmp_path) -> None:
    settings = RetrievalSettings.from_env(
        _env(WSI_INDEXES_DIR=str(tmp_path / "env-idx")),
        indexes_dir=tmp_path / "kw-idx",
        knowledge_dir=str(tmp_path / "kw-kb"),
    )
    assert settings.indexes_dir == tmp_path / "kw-idx"
    assert settings.knowledge_dir == tmp_path / "kw-kb"


def test_settings_match_knowledge_settings_unset_and_absolute(tmp_path, monkeypatch) -> None:
    for cwd in (tmp_path, Path(__file__).resolve().parents[1]):
        monkeypatch.chdir(cwd)
        both_unset = RetrievalSettings.from_env(_env())
        kb_unset = KnowledgeSettings.from_env({})
        assert both_unset.indexes_dir == kb_unset.indexes_dir == paths.rag_indexes_dir({})
        assert both_unset.knowledge_dir == kb_unset.knowledge_dir == paths.knowledge_dir({})

        env = _env(
            WSI_INDEXES_DIR=str(tmp_path / "idx"),
            WSI_KNOWLEDGE_DIR=str(tmp_path / "kb"),
        )
        both_set = RetrievalSettings.from_env(env)
        kb_set = KnowledgeSettings.from_env(env)
        assert both_set.indexes_dir == kb_set.indexes_dir == tmp_path / "idx"
        assert both_set.knowledge_dir == kb_set.knowledge_dir == tmp_path / "kb"


def test_from_env_mapping_never_reads_os_environ(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("WSI_OLLAMA_HOST", "http://localhost:9999")
    monkeypatch.setenv("WSI_ALLOW_SYNTHETIC_CORPUS", "1")
    monkeypatch.setenv("WSI_RAG_INDEX_ID", "idx_" + "b" * 16)
    settings = RetrievalSettings.from_env(_env())
    assert settings.ollama_host == "http://127.0.0.1:11434"
    assert settings.allow_synthetic_corpus is False
    assert settings.pinned_index_id is None


@pytest.mark.parametrize(
    "host", ["http://example.com:11434", "http://192.168.1.10:11434", "ftp://127.0.0.1:11434"]
)
def test_non_loopback_host_rejected(host: str) -> None:
    with pytest.raises(ConfigError):
        RetrievalSettings.from_env(_env(WSI_OLLAMA_HOST=host))


@pytest.mark.parametrize("host", ["http://localhost:11434", "http://127.0.0.1:11434"])
def test_loopback_hosts_accepted(host: str) -> None:
    assert RetrievalSettings.from_env(_env(WSI_OLLAMA_HOST=host)).ollama_host == host


def test_unknown_wsi_rag_key_rejected() -> None:
    with pytest.raises(ConfigError):
        RetrievalSettings.from_env(_env(WSI_RAG_FROBNICATE="1"))


def test_other_wsi_keys_ignored() -> None:
    settings = RetrievalSettings.from_env(
        _env(WSI_KB_EMBED_TIMEOUT_S="30", WSI_JOBS_DIR="/tmp/jobs", WSI_SOMETHING_ELSE="x")
    )
    assert settings.embed_timeout_s == 60.0


def test_pinned_index_id_pattern() -> None:
    good = "idx_" + "0123456789abcdef"
    assert RetrievalSettings.from_env(_env(WSI_RAG_INDEX_ID=good)).pinned_index_id == good
    for bad in ("idx_ABCDEF1234567890", "idx_123", "abc_" + "0" * 16, "", "idx_" + "0" * 15):
        if bad == "":
            assert RetrievalSettings.from_env(_env(WSI_RAG_INDEX_ID=bad)).pinned_index_id is None
        else:
            with pytest.raises(ConfigError):
                RetrievalSettings.from_env(_env(WSI_RAG_INDEX_ID=bad))


@pytest.mark.parametrize("raw", ["abc", "-1", "0", "inf", "nan"])
def test_bad_embed_timeout_rejected(raw: str) -> None:
    with pytest.raises(ConfigError):
        RetrievalSettings.from_env(_env(WSI_RAG_EMBED_TIMEOUT_S=raw))


def test_embed_timeout_env_and_keyword() -> None:
    assert RetrievalSettings.from_env(_env(WSI_RAG_EMBED_TIMEOUT_S="30")).embed_timeout_s == 30.0
    assert RetrievalSettings.from_env(_env(), embed_timeout_s=15.0).embed_timeout_s == 15.0


def test_synthetic_switch_only_from_env() -> None:
    off = RetrievalSettings.from_env(_env())
    assert off.allow_synthetic_corpus is False
    assert off.opener_environ() == {}

    other_values = RetrievalSettings.from_env(_env(WSI_ALLOW_SYNTHETIC_CORPUS="true"))
    assert other_values.allow_synthetic_corpus is False
    assert other_values.opener_environ() == {}

    on = RetrievalSettings.from_env(_env(WSI_ALLOW_SYNTHETIC_CORPUS="1"))
    assert on.allow_synthetic_corpus is True
    assert on.opener_environ() == {"WSI_ALLOW_SYNTHETIC_CORPUS": "1"}


def test_retriever_config_defaults() -> None:
    config = RetrieverConfig()
    assert config.mode == "hybrid"
    assert (config.k_vec, config.k_vec_overfetch) == (20, 5)
    assert config.similarity_floor == 0.40
    assert config.rrf_k == 60
    assert (config.w_question, config.w_kg) == (1.0, 0.7)
    assert (config.max_items, config.max_tokens_est, config.per_source_cap) == (6, 1800, 3)
    assert (config.dedup_span_overlap, config.dedup_cosine) == (0.5, 0.95)
    assert (config.kg_terms_cap, config.max_facts, config.question_max_chars) == (8, 16, 1000)
    assert config.reranker == "none"


def test_retriever_config_sha256_deterministic() -> None:
    first = RetrieverConfig().config_sha256
    assert len(first) == 64 and all(c in "0123456789abcdef" for c in first)
    assert RetrieverConfig().config_sha256 == first
    changed = RetrieverConfig(k_vec=21).config_sha256
    assert changed != first


def test_settings_summary_has_no_synthetic_leak(tmp_path) -> None:
    settings = RetrievalSettings.from_env(_env(WSI_ALLOW_SYNTHETIC_CORPUS="1"))
    summary = settings.summary()
    assert summary["allow_synthetic_corpus"] is True
    assert "WSI_ALLOW_SYNTHETIC_CORPUS" not in str(summary["paths"])
