"""Generation settings, error taxonomy, and LLM spec pins (D-05, D-06, D-07, D-60, R-45).

Structural honesty note: these are configuration-contract tests over fixed
values and pure parsing.  They assert nothing about runtime speed, model
quality, or any performance claim — synthetic or otherwise.  They must never
be cited as performance evidence.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from wsi_ai.generation import config as gen_config
from wsi_ai.generation.config import GenerationSettings, KNOWN_ENV_KEYS
from wsi_ai.generation.errors import (
    EXIT_INTERNAL,
    EXIT_NOT_READY,
    EXIT_OK,
    EXIT_REFUSED,
    EXIT_USAGE,
    GenerationCancelledError,
    GenerationConfigError,
    GenerationError,
    GroundingError,
    InvalidQuestionError,
    LLMContextOverflowError,
    LLMDigestMismatchError,
    LLMModelMissingError,
    LLMProtocolError,
    LLMTimeoutError,
    LLMUnavailableError,
    LLMUnsupportedVersionError,
    ModelUnavailableError,
    SyntheticModelRefusedError,
    TestDoubleRefusedError,
    UnsupportedTaskError,
    error_code_for,
    exit_code_for,
)
from wsi_ai.generation.llm_specs import LLM_SPECS, digest_matches, normalise_digest
from wsi_ai.runtime.paths import PathConfigError

AI_ROOT = Path(__file__).resolve().parents[1]
SPEC_KEY = "qwen2.5:7b-instruct-q4_K_M"


def test_defaults() -> None:
    settings = GenerationSettings.from_env({})
    assert settings.provider == "ollama"
    assert settings.fake_scenario == "normal"
    assert settings.host == "http://127.0.0.1:11434"
    assert settings.probe_timeout_s == 1.0
    assert settings.model == SPEC_KEY
    assert settings.num_ctx == 8192
    assert settings.num_thread is None
    assert settings.keep_alive == "10m"
    assert (settings.max_repairs_report, settings.max_repairs_followup) == (2, 1)
    assert (settings.num_predict_report, settings.num_predict_followup) == (700, 400)
    assert (settings.first_chunk_timeout_s, settings.idle_timeout_s, settings.total_timeout_s) == (
        180.0,
        60.0,
        300.0,
    )
    assert settings.audit_store_raw is True
    assert settings.allow_synthetic is False
    assert settings.allow_fake_llm is False


def test_non_loopback_host_rejected() -> None:
    for host in (
        "http://example.com:11434",
        "http://192.168.0.1:11434",
        "http://10.0.0.5:11434",
        "ftp://127.0.0.1:11434",
        "http://[::ffff:127.0.0.1]:11434",
    ):
        with pytest.raises(GenerationConfigError):
            GenerationSettings.from_env({"WSI_OLLAMA_HOST": host})
        with pytest.raises(GenerationConfigError):
            GenerationSettings.from_mapping({"host": host})


def test_loopback_hosts_accepted() -> None:
    for host in (
        "http://127.0.0.1:11434",
        "http://localhost:11434",
        "http://[::1]:11434",
    ):
        assert GenerationSettings.from_env({"WSI_OLLAMA_HOST": host}).host == host.rstrip("/")
        assert GenerationSettings.from_mapping({"host": host}).host == host.rstrip("/")


def test_unknown_env_key_rejected() -> None:
    with pytest.raises(GenerationConfigError):
        GenerationSettings.from_env({"WSI_LLM_TYPO": "x"})
    with pytest.raises(GenerationConfigError):
        GenerationSettings.from_env({"WSI_OLLAMA_TYPO": "x"})


def test_unknown_mapping_key_rejected() -> None:
    with pytest.raises(GenerationConfigError):
        GenerationSettings.from_mapping({"bogus": 1})
    with pytest.raises(GenerationConfigError):
        GenerationSettings.from_mapping({"allow_fixture_evidence": True})


def test_env_mapping_parity() -> None:
    env = {
        "WSI_LLM_PROVIDER": "fake",
        "WSI_LLM_FAKE_SCENARIO": "normal",
        "WSI_OLLAMA_HOST": "http://localhost:11434",
        "WSI_LLM_MODEL": SPEC_KEY,
        "WSI_LLM_NUM_CTX": "4096",
        "WSI_LLM_NUM_THREAD": "8",
        "WSI_LLM_KEEP_ALIVE": "5m",
        "WSI_LLM_MAX_REPAIRS_REPORT": "1",
        "WSI_LLM_MAX_REPAIRS_FOLLOWUP": "0",
        "WSI_LLM_NUM_PREDICT_REPORT": "100",
        "WSI_LLM_NUM_PREDICT_FOLLOWUP": "50",
        "WSI_LLM_FIRST_CHUNK_TIMEOUT_S": "10",
        "WSI_LLM_IDLE_TIMEOUT_S": "5",
        "WSI_LLM_TOTAL_TIMEOUT_S": "30",
        "WSI_AUDIT_STORE_RAW": "no",
    }
    mapping = {
        "provider": "fake",
        "fake_scenario": "normal",
        "host": "http://localhost:11434",
        "model": SPEC_KEY,
        "num_ctx": 4096,
        "num_thread": 8,
        "keep_alive": "5m",
        "timeouts": {"first_chunk_s": 10.0, "idle_s": 5.0, "total_s": 30.0},
        "max_repairs": {"report": 1, "followup": 0},
        "num_predict": {"report": 100, "followup": 50},
        "audit_store_raw": False,
    }
    assert GenerationSettings.from_env(env) == GenerationSettings.from_mapping(mapping)


def test_mapping_round_trip() -> None:
    settings = GenerationSettings.from_mapping(
        {
            "provider": "fake",
            "fake_scenario": "normal",
            "host": "http://localhost:11434",
            "model": SPEC_KEY,
            "num_ctx": 4096,
            "num_thread": 12,
            "keep_alive": "5m",
            "timeouts": {"first_chunk_s": 10.0, "idle_s": 5.0, "total_s": 30.0},
            "max_repairs": {"report": 1, "followup": 0},
            "num_predict": {"report": 100, "followup": 50},
            "audit_store_raw": False,
        }
    )
    assert GenerationSettings.from_mapping(settings.to_mapping()) == settings


def test_registered_spec_model_check() -> None:
    with pytest.raises(GenerationConfigError):
        GenerationSettings.from_env({"WSI_LLM_MODEL": "qwen2.5:7b-instruct-q4_K_S"})
    with pytest.raises(GenerationConfigError):
        GenerationSettings.from_mapping({"model": "not-a-spec"})
    assert GenerationSettings.from_env({"WSI_LLM_MODEL": SPEC_KEY}).model == SPEC_KEY


def test_spec_pin_fields() -> None:
    spec = LLM_SPECS[SPEC_KEY]
    assert spec.tag == SPEC_KEY
    assert spec.digest == "845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e"
    assert spec.model_blob_sha256 == "2bada8a7450677000f678be90653b85d364de7db25eb5ea54136ada5f3933730"
    assert spec.size_bytes == 4683073952
    assert spec.licence == "Apache-2.0"
    assert spec.min_ollama_version == "0.5.0"
    assert spec.native_context == 32768


def test_audit_path_under_assistant_dir(tmp_path: Path) -> None:
    settings = GenerationSettings.from_env({"WSI_ASSISTANT_DIR": str(tmp_path / "assistant")})
    assert settings.assistant_dir == tmp_path / "assistant"
    assert settings.audit_db == tmp_path / "assistant" / "audit.sqlite3"
    assert GenerationSettings.from_env({}).audit_db.name == "audit.sqlite3"


def test_paths_ignore_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    before = GenerationSettings.from_env({})
    monkeypatch.chdir(tmp_path)
    assert GenerationSettings.from_env({}) == before


def test_relative_paths_refused() -> None:
    with pytest.raises(PathConfigError):
        GenerationSettings.from_env({"WSI_ASSISTANT_DIR": "relative/assistant"})
    with pytest.raises(PathConfigError):
        GenerationSettings.from_env({"WSI_KNOWLEDGE_DIR": "relative/knowledge"})


def test_gate_separation() -> None:
    synthetic_only = GenerationSettings.from_env({"WSI_ALLOW_SYNTHETIC_MODELS": "1"})
    assert synthetic_only.allow_synthetic is True
    assert synthetic_only.allow_fake_llm is False
    fake_only = GenerationSettings.from_env({"WSI_ALLOW_FAKE_LLM": "yes"})
    assert fake_only.allow_fake_llm is True
    assert fake_only.allow_synthetic is False


def test_no_fixture_evidence_setting() -> None:
    assert not hasattr(GenerationSettings.from_env({}), "allow_fixture_evidence")
    assert "allow_fixture_evidence" not in KNOWN_ENV_KEYS
    assert not any("FIXTURE" in key.upper() for key in KNOWN_ENV_KEYS)
    with pytest.raises(GenerationConfigError):
        GenerationSettings.from_mapping({"allow_fixture_evidence": True})


def test_value_caps() -> None:
    for mapping in (
        {"num_ctx": 1024},
        {"num_ctx": 65536},
        {"num_thread": 0},
        {"num_thread": 17},
        {"max_repairs": {"report": 3}},
        {"max_repairs": {"followup": 2}},
        {"provider": "anthropic"},
    ):
        with pytest.raises(GenerationConfigError):
            GenerationSettings.from_mapping(mapping)


def test_error_code_for_mapping() -> None:
    cases = [
        (LLMUnavailableError(), "llm_unavailable"),
        (LLMUnsupportedVersionError(), "llm_unavailable"),
        (LLMProtocolError(), "llm_unavailable"),
        (LLMModelMissingError(), "llm_model_missing"),
        (LLMDigestMismatchError(), "llm_model_missing"),
        (LLMTimeoutError(phase="idle"), "llm_timeout"),
        (GroundingError(), "grounding_failed"),
        (LLMContextOverflowError(), "grounding_failed"),
        (UnsupportedTaskError(), "grounding_failed"),
        (SyntheticModelRefusedError(), "synthetic_model_refused"),
        (TestDoubleRefusedError(), "synthetic_model_refused"),
        (ModelUnavailableError(), "model_unavailable"),
        (InvalidQuestionError(), "invalid_question"),
        (GenerationCancelledError(), "generation_cancelled"),
        (GenerationConfigError(), "generation_config_invalid"),
    ]
    for exc, code in cases:
        pair = error_code_for(exc)
        assert pair is not None and pair[0] == code, exc
        assert isinstance(pair[1], str) and pair[1]
    assert error_code_for(ValueError("foreign")) is None
    assert error_code_for(KeyError("foreign")) is None


def test_exit_constants() -> None:
    assert (EXIT_OK, EXIT_USAGE, EXIT_NOT_READY, EXIT_REFUSED, EXIT_INTERNAL) == (0, 2, 3, 4, 5)
    assert exit_code_for(LLMUnavailableError()) == EXIT_NOT_READY
    assert exit_code_for(LLMModelMissingError()) == EXIT_NOT_READY
    assert exit_code_for(LLMTimeoutError()) == EXIT_NOT_READY
    assert exit_code_for(ModelUnavailableError()) == EXIT_NOT_READY
    assert exit_code_for(ModelUnavailableError(reason="gpu_busy")) == EXIT_NOT_READY
    assert exit_code_for(GroundingError()) == EXIT_REFUSED
    assert exit_code_for(SyntheticModelRefusedError()) == EXIT_REFUSED
    assert exit_code_for(TestDoubleRefusedError()) == EXIT_REFUSED
    assert exit_code_for(GenerationCancelledError()) == EXIT_REFUSED
    assert exit_code_for(ModelUnavailableError(reason="inference_pipeline_stale")) == EXIT_REFUSED
    assert exit_code_for(InvalidQuestionError()) == EXIT_USAGE
    assert exit_code_for(GenerationConfigError()) == EXIT_USAGE
    assert exit_code_for(PathConfigError("relative")) == EXIT_USAGE
    assert exit_code_for(RuntimeError("foreign")) == EXIT_INTERNAL
    assert isinstance(GenerationError("custom"), GenerationError)


def test_digest_normalisation() -> None:
    assert normalise_digest(None) is None
    assert normalise_digest("ABCDEF") == "abcdef"
    assert normalise_digest("sha256:ABCDEF") == "abcdef"
    assert normalise_digest("  SHA256:AbC  ") == "abc"
    pinned = LLM_SPECS[SPEC_KEY].digest
    assert digest_matches("sha256:" + pinned.upper(), pinned)
    assert not digest_matches("0" * 64, pinned)
    assert not digest_matches(None, pinned)


def test_pytest_ollama_marker_and_addopts() -> None:
    data = tomllib.loads((AI_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    ini = data["tool"]["pytest"]["ini_options"]
    assert any(str(marker).startswith("ollama:") for marker in ini["markers"])
    assert "not ollama" in str(ini["addopts"])


def test_dropped_ollama_gate_stays_dropped() -> None:
    needle = "WSI_RUN_OLLAMA" + "_TESTS"
    offenders = [
        path.name
        for path in sorted((AI_ROOT / "tests").rglob("*.py"))
        if needle in path.read_text(encoding="utf-8")
    ]
    assert not offenders, offenders
