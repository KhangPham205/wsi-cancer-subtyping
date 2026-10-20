"""Knowledge settings and the Phase 11 paths helpers (D-05, R-42, XR-08 consumer side).

Pure path logic: no test creates a knowledge directory or touches ``data/``.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from wsi_ai.knowledge.errors import ConfigError, run_cli
from wsi_ai.knowledge.settings import KnowledgeSettings
from wsi_ai.runtime import paths

AI_ROOT = Path(__file__).resolve().parents[1]
REPO = Path(__file__).resolve().parents[3]

KNOWLEDGE_VARS = ["WSI_KNOWLEDGE_DIR", "WSI_KNOWLEDGE_DATA_DIR", "WSI_INDEXES_DIR"]
RELATIVE_VALUES = ["knowledge", "./k", "../../knowledge"]


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for var in [*KNOWLEDGE_VARS, "WSI_REPO_ROOT"]:
        monkeypatch.delenv(var, raising=False)
    return monkeypatch


@pytest.mark.parametrize("var", KNOWLEDGE_VARS)
@pytest.mark.parametrize("value", RELATIVE_VALUES)
def test_relative_env_rejected_path_config_error(var, value):
    with pytest.raises(paths.PathConfigError) as excinfo:
        KnowledgeSettings.from_env({var: value})
    assert var in str(excinfo.value)
    assert value not in str(excinfo.value)


def test_expanduser_then_absolute_accepted(clean_env, tmp_path):
    clean_env.setenv("HOME", str(tmp_path))
    settings = KnowledgeSettings.from_env({"WSI_KNOWLEDGE_DIR": "~/x"})
    assert settings.knowledge_dir == Path.home() / "x" == tmp_path / "x"


def test_defaults_from_repo_root_not_cwd(clean_env, tmp_path):
    clean_env.chdir(tmp_path)
    settings = KnowledgeSettings.from_env({})
    assert settings.knowledge_dir == paths.repo_root() / "knowledge" == REPO / "knowledge"
    assert settings.knowledge_data_dir == paths.data_root() / "knowledge"
    assert settings.indexes_dir == paths.data_root() / "indexes" / "rag"


def test_knowledge_settings_match_paths_helpers(clean_env, tmp_path):
    other = tmp_path / "cwd"
    other.mkdir()
    absolute = {var: str(tmp_path / var.lower()) for var in KNOWLEDGE_VARS}
    for environ in ({}, absolute):
        seen = []
        for cwd in (REPO, other):
            clean_env.chdir(cwd)
            settings = KnowledgeSettings.from_env(environ)
            dirs = (settings.knowledge_dir, settings.knowledge_data_dir, settings.indexes_dir)
            helpers = (
                paths.knowledge_dir(environ),
                paths.knowledge_data_dir(environ),
                paths.rag_indexes_dir(environ),
            )
            assert dirs == helpers
            assert all(p.is_absolute() for p in dirs)
            seen.append(dirs)
        assert seen[0] == seen[1]


def test_mapping_governs_only_the_knowledge_variables(clean_env, tmp_path):
    clean_env.setenv("WSI_KNOWLEDGE_DIR", str(tmp_path / "from_os"))
    assert paths.knowledge_dir({}) == REPO / "knowledge"
    assert paths.knowledge_dir() == tmp_path / "from_os"
    assert KnowledgeSettings.from_env().knowledge_dir == tmp_path / "from_os"


def test_paths_helpers_extend_phase5_module(tmp_path):
    for name in ("knowledge_dir", "knowledge_data_dir", "rag_indexes_dir"):
        assert getattr(paths, name).__module__ == "wsi_ai.runtime.paths"
    assert not hasattr(paths, "data_dir")
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    env["PYTHONPATH"] = str(AI_ROOT)
    result = subprocess.run(
        [sys.executable, "-m", "wsi_ai.runtime.paths", "--json"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert Path(data["knowledge_dir"]) == REPO / "knowledge"
    assert Path(data["knowledge_data_dir"]) == REPO / "data" / "knowledge"
    assert Path(data["rag_indexes_dir"]) == REPO / "data" / "indexes" / "rag"


@pytest.mark.parametrize("key", ["WSI_KB_TYPO", "WSI_KB_EMBED_TIMEOUT"])
def test_unknown_wsi_kb_key_rejected(key):
    with pytest.raises(ConfigError) as excinfo:
        KnowledgeSettings.from_env({key: "1"})
    assert excinfo.value.reason == "unknown_key"
    assert excinfo.value.error_code == "config_invalid"


def test_known_wsi_kb_keys_and_timeouts():
    settings = KnowledgeSettings.from_env({"WSI_KB_EMBED_TIMEOUT_S": "5", "WSI_KB_HTTP_TIMEOUT_S": "2.5"})
    assert (settings.embed_timeout_s, settings.http_timeout_s) == (5.0, 2.5)
    defaults = KnowledgeSettings.from_env({})
    assert (defaults.embed_timeout_s, defaults.http_timeout_s) == (120.0, 30.0)
    for bad in ("0", "-1", "nan", "soon"):
        with pytest.raises(ConfigError) as excinfo:
            KnowledgeSettings.from_env({"WSI_KB_HTTP_TIMEOUT_S": bad})
        assert excinfo.value.reason == "invalid_value"
        assert bad not in str(excinfo.value)


@pytest.mark.parametrize(
    "host", ["http://10.0.0.5:11434", "http://example.org", "ftp://127.0.0.1:11434"]
)
def test_non_loopback_ollama_rejected(host):
    with pytest.raises(ConfigError) as excinfo:
        KnowledgeSettings.from_env({"WSI_OLLAMA_HOST": host})
    assert excinfo.value.reason == "non_loopback_host"
    assert host not in str(excinfo.value)


def test_ollama_host_default_ignores_process_env(monkeypatch):
    monkeypatch.setenv("WSI_OLLAMA_HOST", "http://127.0.0.1:9")
    assert KnowledgeSettings.from_env({}).ollama_host == "http://127.0.0.1:11434"
    assert KnowledgeSettings.from_env({"WSI_OLLAMA_HOST": "http://localhost:1/"}).ollama_host == (
        "http://localhost:1"
    )


def test_pinned_index_id_pattern():
    assert KnowledgeSettings.from_env({}).pinned_index_id is None
    assert KnowledgeSettings.from_env({"WSI_RAG_INDEX_ID": ""}).pinned_index_id is None
    good = "idx_0123456789abcdef"
    assert KnowledgeSettings.from_env({"WSI_RAG_INDEX_ID": good}).pinned_index_id == good
    for bad in ("idx_0123", "idx_0123456789ABCDEF", "vec_0123456789abcdef", "idx_0123456789abcdef0"):
        with pytest.raises(ConfigError) as excinfo:
            KnowledgeSettings.from_env({"WSI_RAG_INDEX_ID": bad})
        assert excinfo.value.reason == "invalid_value"


def test_ncbi_values_not_in_repr():
    email, key = "student@example.org", "s3cr3t-api-key"
    settings = KnowledgeSettings.from_env(
        {"WSI_NCBI_TOOL": "wsi-kb", "WSI_NCBI_EMAIL": email, "WSI_NCBI_API_KEY": key}
    )
    assert settings.ncbi_email == email and settings.ncbi_api_key == key
    for text in (repr(settings), json.dumps(settings.summary())):
        assert email not in text
        assert key not in text
        assert "wsi-kb" not in text
    assert settings.summary()["ncbi_configured"] is True


def test_environ_holds_only_the_synthetic_switch():
    settings = KnowledgeSettings.from_env({"WSI_ALLOW_SYNTHETIC_CORPUS": "1", "WSI_NCBI_EMAIL": "a@b.c"})
    assert dict(settings.environ) == {"WSI_ALLOW_SYNTHETIC_CORPUS": "1"}
    assert settings.allow_synthetic_corpus is True
    with pytest.raises(TypeError):
        settings.environ["X"] = "1"  # type: ignore[index]
    assert dict(KnowledgeSettings.from_env({}).environ) == {}
    assert KnowledgeSettings.from_env({"WSI_ALLOW_SYNTHETIC_CORPUS": "true"}).allow_synthetic_corpus is False


def test_settings_frozen():
    settings = KnowledgeSettings.from_env({})
    with pytest.raises(AttributeError):
        settings.knowledge_dir = Path("/x")  # type: ignore[misc]


def test_run_cli_path_relative_exit_2(capsys):
    def body():
        KnowledgeSettings.from_env({"WSI_KNOWLEDGE_DIR": "rel"})
        return {}

    assert run_cli("sources validate", body) == 2
    out = capsys.readouterr().out
    lines = out.strip().splitlines()
    assert len(lines) == 1
    payload = json.loads(lines[0])
    assert payload["ok"] is False
    assert payload["command"] == "sources validate"
    assert payload["error"]["code"] == "config_invalid"
    assert payload["error"]["reason"] == "path_relative"
    assert "WSI_KNOWLEDGE_DIR" in payload["error"]["message"]


def test_run_cli_ok_prints_absolute_paths(capsys, tmp_path):
    settings = KnowledgeSettings.from_env({"WSI_INDEXES_DIR": str(tmp_path / "idx" / ".." / "idx")})
    code = run_cli("index list", lambda: {"paths": settings.dirs(), "count": 0})
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True and payload["error"] is None and payload["count"] == 0
    assert payload["paths"]["indexes_dir"] == str((tmp_path / "idx").resolve())
    assert all(Path(p).is_absolute() for p in payload["paths"].values())
