"""The D-06 error hierarchy, the exit table and the stdout JSON contract (KB-02, R-46)."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest
from wsi_ai.knowledge import errors
from wsi_ai.knowledge.errors import (
    ActivationError,
    ChunkingError,
    ConfigError,
    EmbedderUnavailableError,
    FetchError,
    IndexBuildError,
    IndexIncompatibleError,
    IndexUnavailableError,
    KgValidationError,
    KnowledgeError,
    NormalizationError,
    RawIntegrityError,
    RegistryError,
    RegistryIssue,
    error_payload,
    exit_code_for,
    run_cli,
)
from wsi_ai.runtime.gpu_lease import GpuBusyError
from wsi_ai.runtime.paths import PathConfigError

REPO = Path(__file__).resolve().parents[3]
DECISIONS = REPO / ".planning" / "phases" / "11-knowledge-base-corpus-kg" / "11-01-SUMMARY.md"

ERROR_CODES = [
    (KnowledgeError, "knowledge_error"),
    (ConfigError, "config_invalid"),
    (RegistryError, "registry_invalid"),
    (FetchError, "fetch_failed"),
    (RawIntegrityError, "raw_integrity"),
    (NormalizationError, "normalization_failed"),
    (ChunkingError, "chunking_failed"),
    (KgValidationError, "kg_invalid"),
    (IndexBuildError, "index_build_failed"),
    (ActivationError, "index_activation_refused"),
    (IndexUnavailableError, "index_unavailable"),
    (IndexIncompatibleError, "index_incompatible"),
    (EmbedderUnavailableError, "llm_unavailable"),
]

ISSUE = RegistryIssue("yaml_invalid", None, "sources.yaml:3")


def _make(cls: type[KnowledgeError], reason: str | None) -> KnowledgeError:
    if cls in (RegistryError, KgValidationError):
        return cls([ISSUE])
    return cls("boom", reason=reason)


def _decision(question: str) -> str | None:
    if not DECISIONS.is_file():
        return None
    match = re.search(rf"^\| {question} \| (\S+) \|", DECISIONS.read_text(encoding="utf-8"), re.MULTILINE)
    return match.group(1) if match else None


@pytest.mark.parametrize(("cls", "code"), ERROR_CODES)
def test_error_codes_and_reasons(cls, code):
    assert cls.error_code == code
    assert issubclass(cls, KnowledgeError) and issubclass(cls, RuntimeError)
    assert isinstance(cls.REASONS, frozenset)
    for reason in sorted(cls.REASONS):
        exc = cls("x", reason=reason, detail="not_a_published_index")
        assert exc.reason == reason and exc.detail == "not_a_published_index"
    if cls not in (RegistryError, KgValidationError):
        with pytest.raises(ValueError):
            cls("x", reason="no_such_reason")


def test_d06_reason_sets():
    assert {"http_status", "timeout", "content_type", "too_large", "not_jats", "licence_missing",
            "data_not_gitignored", "unreachable", "redirect_host"} <= FetchError.REASONS  # fmt: skip
    assert RawIntegrityError.REASONS == {"raw_missing", "raw_sha_mismatch", "raw_version_conflict"}
    assert NormalizationError.REASONS == {"unknown_heading", "rule_unmatched", "licence_mismatch",
                                          "parse_error", "empty_document", "unsupported_format"}  # fmt: skip
    assert IndexBuildError.REASONS == {"index_exists_invalid", "lock_busy"}
    assert ActivationError.REASONS == {"index_contains_fixture", "verify_failed"}
    assert IndexUnavailableError.REASONS == {"index_missing", "index_corrupt", "registry_missing"}
    assert IndexIncompatibleError.REASONS == {"schema_unsupported", "embedder_mismatch", "embedder_missing",
                                              "alias_collision", "synthetic_refused", "templates_incompatible"}  # fmt: skip
    assert EmbedderUnavailableError.REASONS == {"unreachable", "timeout", "http_error", "bad_response",
                                                "input_too_long"}  # fmt: skip
    assert ConfigError.REASONS == {"unknown_key", "invalid_value", "non_loopback_host",
                                   "gpu_lease_off_requires_cpu", "rag_build_extra_missing", "unsafe_path"}  # fmt: skip


def test_index_build_prefixed_reasons():
    for reason in ("staged_verify_failed:index_corrupt", "audit_failed:dosage_chunks"):
        assert IndexBuildError("x", reason=reason).reason == reason
    for bad in ("staged_verify_failed:", "audit_failed", "audit_failed:Bad Name", "other:x"):
        with pytest.raises(ValueError):
            IndexBuildError("x", reason=bad)


def test_issues_carried_and_message_has_no_value():
    issues = [ISSUE, RegistryIssue("licence_missing", "cdc_lung", "/sources/0/licence")]
    for cls in (RegistryError, KgValidationError):
        exc = cls(issues)
        assert exc.issues == tuple(issues)
        assert exc.reason is None
        assert "sources.yaml:3" in str(exc)
    with pytest.raises(TypeError):
        RegistryError([("yaml_invalid", None, "x")])  # type: ignore[list-item]


GPU_BUSY_EXIT = 4 if _decision("Q3") in (None, "q3-exit4") else 5

EXIT_TABLE = [
    (ConfigError, "unknown_key", 2),
    (ConfigError, "invalid_value", 2),
    (ConfigError, "non_loopback_host", 2),
    (ConfigError, "gpu_lease_off_requires_cpu", 2),
    (ConfigError, "unsafe_path", 2),
    (ConfigError, "rag_build_extra_missing", 4),
    (RegistryError, None, 2),
    (FetchError, "data_not_gitignored", 2),
    (FetchError, "http_status", 4),
    (FetchError, "timeout", 4),
    (FetchError, "unreachable", 4),
    (FetchError, "content_type", 4),
    (FetchError, "too_large", 4),
    (FetchError, "not_jats", 4),
    (FetchError, "licence_missing", 4),
    (FetchError, "redirect_host", 4),
    (RawIntegrityError, "raw_missing", 3),
    (RawIntegrityError, "raw_sha_mismatch", 3),
    (RawIntegrityError, "raw_version_conflict", 3),
    (NormalizationError, "unknown_heading", 3),
    (NormalizationError, "rule_unmatched", 3),
    (NormalizationError, "parse_error", 3),
    (ChunkingError, None, 3),
    (KgValidationError, None, 3),
    (IndexBuildError, "index_exists_invalid", 2),
    (IndexBuildError, "lock_busy", 4),
    (IndexBuildError, "staged_verify_failed:index_corrupt", 3),
    (IndexBuildError, "audit_failed:dosage_chunks", 3),
    (ActivationError, "index_contains_fixture", 2),
    (ActivationError, "verify_failed", 3),
    (IndexUnavailableError, "index_missing", 4),
    (IndexUnavailableError, "registry_missing", 4),
    (IndexUnavailableError, "index_corrupt", 3),
    (IndexIncompatibleError, "synthetic_refused", 2),
    (IndexIncompatibleError, "schema_unsupported", 3),
    (IndexIncompatibleError, "alias_collision", 3),
    (IndexIncompatibleError, "templates_incompatible", 3),
    (IndexIncompatibleError, "embedder_mismatch", 4),
    (IndexIncompatibleError, "embedder_missing", 4),
    (EmbedderUnavailableError, "unreachable", 4),
    (EmbedderUnavailableError, "timeout", 4),
    (EmbedderUnavailableError, "input_too_long", 4),
]


@pytest.mark.parametrize(("cls", "reason", "code"), EXIT_TABLE)
def test_exit_table(cls, reason, code):
    assert exit_code_for(_make(cls, reason)) == code


def test_exit_table_covers_every_reason():
    covered = {(cls, reason) for cls, reason, _ in EXIT_TABLE}
    for cls, _ in ERROR_CODES[1:]:
        for reason in cls.REASONS:
            exc = cls("x", reason=reason) if cls not in (RegistryError, KgValidationError) else None
            if exc is not None:
                assert exit_code_for(exc) in (2, 3, 4), (cls, reason)
        assert any(c is cls for c, _ in covered), cls


def test_other_exit_codes():
    assert exit_code_for(PathConfigError("WSI_KNOWLEDGE_DIR must be absolute")) == 2
    busy = GpuBusyError("held", reason="lease_held")
    assert exit_code_for(busy) == GPU_BUSY_EXIT == errors.GPU_BUSY_EXIT_CODE
    assert error_payload(busy) == {"code": "gpu_busy", "reason": "lease_held", "message": "held"}
    assert exit_code_for(KeyError("x")) == 5
    assert exit_code_for(KnowledgeError("bare")) == 5


def test_unexpected_content_reason_matches_q4():
    expected = _decision("Q4") or errors.BOT_PAGE_DECISION
    assert expected == errors.BOT_PAGE_DECISION
    assert ("unexpected_content" in FetchError.REASONS) is (expected == "q4-unexpected")
    if expected == "q4-unexpected":
        assert exit_code_for(FetchError("bot page", reason="unexpected_content")) == 4


def test_gpu_busy_matches_q3():
    assert errors.GPU_BUSY_DECISION == (_decision("Q3") or errors.GPU_BUSY_DECISION)
    assert errors.GPU_BUSY_EXIT_CODE == (4 if errors.GPU_BUSY_DECISION == "q3-exit4" else 5)


def test_internal_error_exit_5(capsys):
    def body():
        raise KeyError("/secret/value")

    assert run_cli("index build", body) == 5
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert payload["ok"] is False
    assert payload["error"]["code"] == "internal_error"
    assert "/secret/value" not in payload["error"]["message"]


def test_one_json_object_on_stdout(capsys):
    def body():
        raise FetchError("upstream answered 503", reason="http_status")

    assert run_cli("sources fetch", body, paths={"knowledge_dir": Path("/tmp/k")}) == 4
    captured = capsys.readouterr()
    lines = captured.out.splitlines()
    assert len(lines) == 1
    payload = json.loads(lines[0])
    assert set(payload) >= {"ok", "command", "error", "paths"}
    assert payload["error"] == {"code": "fetch_failed", "reason": "http_status", "message": "upstream answered 503"}
    assert payload["paths"] == {"knowledge_dir": str(Path("/tmp/k").resolve())}
    for line in captured.err.splitlines():
        assert not line.lstrip().startswith("{"), line


def test_gpu_busy_through_run_cli(capsys):
    def body():
        raise GpuBusyError("lease held by another process", reason="lease_held")

    assert run_cli("index build", body) == GPU_BUSY_EXIT
    payload = json.loads(capsys.readouterr().out)
    assert payload["error"]["code"] == "gpu_busy"


def test_exception_classes_defined_once():
    names = {"IndexUnavailableError", "IndexIncompatibleError", "EmbedderUnavailableError"}
    owner = (REPO / "src" / "ai" / "wsi_ai" / "knowledge" / "errors.py").resolve()
    found: dict[str, list[Path]] = {name: [] for name in names}
    for root in (REPO / "src" / "ai" / "wsi_ai", REPO / "src" / "backend" / "app"):
        for path in root.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef) and node.name in names:
                    found[node.name].append(path.resolve())
    for name, where in found.items():
        assert where == [owner], (name, where)
