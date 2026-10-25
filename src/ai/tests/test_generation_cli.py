"""Generation CLI: D-60 exits, fp-report hygiene, smoke refusals (13-09 Task 1).

Synthetic-honesty note: every run here is offline — FakeProvider states, a
dead-port Ollama host, hand-written corpus items, and fixture packs read
read-only.  These tests exercise CLI wiring only (exit codes, resolved-path
summaries, benchmark shape, privacy scan, honesty labels).  They assert
nothing about model quality, retrieval quality, runtime speed, or any
performance claim, and must never be cited as performance evidence.  No test
contacts a live server; the live smoke is Task 2's human-gated run.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml
from wsi_ai.generation.audit import AuditStore
from wsi_ai.generation.cli import OPERATOR_HONESTY, build_parser, main
from wsi_ai.generation.config import KNOWN_ENV_KEYS, GenerationSettings
from wsi_ai.generation.fake_provider import FakeProvider
from wsi_ai.generation.pipeline import GenerationRequest, run_generation
from wsi_ai.generation.testing.fixture_retriever import FixtureRetriever
from wsi_ai.privacy import scan_public_payload
from wsi_ai.runtime.paths import assert_no_absolute_paths, repo_root

AI_ROOT = Path(__file__).resolve().parents[1]
REPO = Path(__file__).resolve().parents[3]
FIXTURES = Path(__file__).parent / "fixtures" / "generation"
KNOWLEDGE_DIR = REPO / "knowledge"

sys.path.insert(0, str(FIXTURES))

import rule_cases  # noqa: E402


def _env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, **extra: str) -> None:
    """Scrubbed operator env: tmp assistant/knowledge dirs, dead Ollama port."""
    for key in list(KNOWN_ENV_KEYS) + [
        "WSI_ASSISTANT_DIR",
        "WSI_KNOWLEDGE_DIR",
        "WSI_OLLAMA_HOST",
    ]:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("WSI_ASSISTANT_DIR", str(tmp_path / "assistant"))
    monkeypatch.setenv("WSI_KNOWLEDGE_DIR", str(tmp_path / "knowledge"))
    monkeypatch.setenv("WSI_OLLAMA_HOST", "http://127.0.0.1:9")
    for key, value in extra.items():
        monkeypatch.setenv(key, value)


def _run(
    argv: list[str], capsys: pytest.CaptureFixture
) -> tuple[int, dict[str, Any]]:
    """Run ``main`` in-process; return ``(exit_code, the single stdout JSON)``."""
    code = main(argv)
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 1, f"expected one stdout JSON object, got {len(lines)} lines"
    payload = json.loads(lines[0])
    assert payload["honesty_level"], "every CLI JSON carries honesty_level (D-65)"
    return code, payload


def _trained_result_100() -> dict[str, Any]:
    result = json.loads((FIXTURES / "result_trained_fixture.json").read_bytes())
    result["pipeline_version"] = "1.0.0"
    return result


# ----------------------------------------------------------------- fp-report


def test_fp_report_writes_benchmark_with_rates_cis_and_label(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    _env(monkeypatch, tmp_path)
    # --out is confined to the repository (D-60): write a throwaway name next
    # to the committed benchmark and remove it again, even on failure.
    out = REPO / "experiments" / "benchmarks" / "test_cli_fp_tmp.json"
    try:
        code, payload = _run(
            [
                "fp-report",
                "--corpus",
                "src/ai/tests/fixtures/generation/fp_corpus_v1.yaml",
                "--out",
                "experiments/benchmarks/test_cli_fp_tmp.json",
            ],
            capsys,
        )
        assert code == 0, payload
        assert payload["ok"] is True
        assert payload["honesty_level"] == "SYNTHETIC-TESTED"
        assert payload["corpus_items"] == 200
        assert Path(payload["paths"]["corpus"]).is_absolute()
        assert Path(payload["paths"]["out"]).is_absolute()

        benchmark = json.loads(out.read_text(encoding="utf-8"))
        assert benchmark["honesty_level"] == "SYNTHETIC-TESTED"
        assert benchmark["benchmark"] == "rules_v1_fp_corpus"
        assert benchmark["n_items"] == 200
        assert benchmark["ruleset_version"] == "rules_v1"
        assert len(benchmark["corpus_sha256"]) == 64
        overall = benchmark["overall"]
        assert overall["fp"] == 0.0
        assert overall["fn"] == 0.0
        assert overall["fp_ci"] is not None and overall["fn_ci"] is not None
        assert set(benchmark["by_language"]) == {"en", "vi"}
        for lang_block in benchmark["by_language"].values():
            assert lang_block["n_acceptable"] == 50
            assert lang_block["n_violating"] == 50
        # Benchmark hygiene (D-65, threat T-13-20): no identifiers, paths, or raw text.
        assert scan_public_payload(benchmark) == []
        assert_no_absolute_paths(benchmark, where="fp-report benchmark")
    finally:
        out.unlink(missing_ok=True)


def test_fp_report_missing_corpus_exit_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    _env(monkeypatch, tmp_path)
    code, payload = _run(
        [
            "fp-report",
            "--corpus",
            "src/ai/tests/fixtures/generation/absent.yaml",
            "--out",
            "experiments/benchmarks/test_cli_missing_tmp.json",
        ],
        capsys,
    )
    assert code == 2
    assert payload["ok"] is False
    assert payload["error"]["code"] == "generation_config_invalid"


def test_fp_report_outside_repo_exit_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    _env(monkeypatch, tmp_path)
    code, payload = _run(
        [
            "fp-report",
            "--corpus",
            str(FIXTURES / "fp_corpus_v1.yaml"),
            "--out",
            "/tmp/opencode-outside-repo-fp.json",
        ],
        capsys,
    )
    assert code == 2
    assert payload["error"]["code"] == "generation_config_invalid"


# -------------------------------------------------------------------- status


def test_status_fake_provider_exit_0(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    _env(monkeypatch, tmp_path, WSI_LLM_PROVIDER="fake")
    code, payload = _run(["status"], capsys)
    assert code == 0, payload
    assert payload["ok"] is True
    assert payload["provider"] == "fake"
    assert payload["status"]["state"] == "ready_warm"
    assert Path(payload["paths"]["audit_db"]).is_absolute()
    assert Path(payload["paths"]["knowledge_dir"]).is_absolute()


def test_status_dead_server_exit_3_with_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    _env(monkeypatch, tmp_path, WSI_OLLAMA_PROBE_TIMEOUT_S="0.2")
    code, payload = _run(["status"], capsys)
    assert code == 3
    assert payload["ok"] is False
    assert payload["error"]["code"] == "llm_unavailable"
    assert payload["error"]["reason"] == "server_unreachable"
    assert payload["status"]["state"] == "server_unreachable"


# --------------------------------------------------------------------- route


def test_route_decision_json_no_llm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    _env(monkeypatch, tmp_path)
    code, payload = _run(
        ["route", "--question", "What are the next steps after screening?"], capsys
    )
    assert code == 0, payload
    assert payload["decision"]["category"] == "next_steps"
    assert payload["decision"]["terminal"] is False
    assert payload["decision"]["router_version"] == "router-1.0.0"
    assert payload["sanitized"]["text"]


def test_route_empty_question_exit_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    _env(monkeypatch, tmp_path)
    code, payload = _run(["route", "--question", "   "], capsys)
    assert code == 2
    assert payload["error"]["code"] == "invalid_question"


# --------------------------------------------------------------------- check


def _write_check_files(tmp_path: Path) -> tuple[Path, Path]:
    grounded = rule_cases.build_grounded(
        ("Screening groups similar cases for review by doctors.",), lang="en"
    )
    grounded_path = tmp_path / "grounded.json"
    grounded_path.write_text(
        json.dumps(grounded.model_dump(mode="json"), ensure_ascii=False), encoding="utf-8"
    )
    raw_path = tmp_path / "raw.txt"
    raw_path.write_text("{}", encoding="utf-8")
    return raw_path, grounded_path


def test_check_reports_verdicts_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    _env(monkeypatch, tmp_path)
    raw_path, grounded_path = _write_check_files(tmp_path)
    code, payload = _run(
        ["check", "--raw", str(raw_path), "--grounded", str(grounded_path), "--kind", "insight"],
        capsys,
    )
    assert code == 0, payload
    assert payload["parsed"] is False
    assert payload["passed"] is False
    assert payload["verdicts_by_rule"] == {"R-STRUCT-01": 1}
    assert payload["verdicts"][0]["rule_id"] == "R-STRUCT-01"


def test_check_missing_raw_exit_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    _env(monkeypatch, tmp_path)
    _, grounded_path = _write_check_files(tmp_path)
    code, payload = _run(
        [
            "check",
            "--raw",
            str(tmp_path / "absent.txt"),
            "--grounded",
            str(grounded_path),
            "--kind",
            "insight",
        ],
        capsys,
    )
    assert code == 2
    assert payload["error"]["code"] == "generation_config_invalid"


def test_check_non_json_grounded_exit_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    _env(monkeypatch, tmp_path)
    raw_path, _ = _write_check_files(tmp_path)
    bad = tmp_path / "bad.json"
    bad.write_text("not json", encoding="utf-8")
    code, payload = _run(
        ["check", "--raw", str(raw_path), "--grounded", str(bad), "--kind", "insight"],
        capsys,
    )
    assert code == 2


# -------------------------------------------------------------------- replay


def _completed_request_id(tmp_path: Path) -> tuple[Path, str]:
    """One audited FakeProvider insight on fixture packs (offline, doubles only)."""
    settings = GenerationSettings(
        provider="fake",
        fake_scenario="normal",
        allow_fake_llm=True,
        assistant_dir=tmp_path / "assistant",
        knowledge_dir=KNOWLEDGE_DIR,
    )
    audit_db = tmp_path / "assistant" / "audit.sqlite3"
    audit = AuditStore(audit_db)
    outcome = run_generation(
        GenerationRequest(
            "insight",
            "en",
            json.loads((FIXTURES / "result_trained_fixture.json").read_bytes()),
            allow_fake_llm=True,
        ),
        retriever=FixtureRetriever(allow_fake_llm=True),
        provider=FakeProvider("normal", allow_fake_llm=True),
        audit=audit,
        settings=settings,
    )
    assert outcome.outcome in ("generated", "repaired")
    return audit_db, outcome.request_id


def test_replay_parity_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    _env(monkeypatch, tmp_path, WSI_KNOWLEDGE_DIR=str(KNOWLEDGE_DIR))
    audit_db, request_id = _completed_request_id(tmp_path)
    code, payload = _run(
        ["replay", "--audit-db", str(audit_db), "--request-id", request_id], capsys
    )
    assert code == 0, payload
    assert payload["request_id"] == request_id
    assert payload["n_attempts"] >= 1
    assert payload["parity"] is True
    assert payload["mismatches"] == 0


def test_replay_unknown_request_exit_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    _env(monkeypatch, tmp_path, WSI_KNOWLEDGE_DIR=str(KNOWLEDGE_DIR))
    audit_db, _ = _completed_request_id(tmp_path)
    code, payload = _run(
        ["replay", "--audit-db", str(audit_db), "--request-id", "gen_0000000000000000"],
        capsys,
    )
    assert code == 2
    assert payload["error"]["code"] == "generation_config_invalid"


# --------------------------------------------------------------------- smoke


def test_smoke_refuses_stale_trained_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    _env(monkeypatch, tmp_path, WSI_KNOWLEDGE_DIR=str(KNOWLEDGE_DIR))
    stale = tmp_path / "result_stale.json"
    stale.write_text(json.dumps(_trained_result_100()), encoding="utf-8")
    code, payload = _run(
        ["smoke", "--kind", "insight", "--result", str(stale)], capsys
    )
    assert code == 4
    assert payload["ok"] is False
    assert payload["error"]["code"] == "grounding_failed"
    assert payload["error"]["reason"] == "inference_pipeline_stale"


def test_smoke_without_flags_refuses_synthetic(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    _env(monkeypatch, tmp_path, WSI_KNOWLEDGE_DIR=str(KNOWLEDGE_DIR))
    code, payload = _run(["smoke", "--kind", "insight"], capsys)
    assert code == 4
    assert payload["error"]["code"] == "synthetic_model_refused"


def test_smoke_busy_lease_exit_3_transient(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    from wsi_ai.runtime.gpu_lease import GpuLease
    from wsi_ai.runtime.paths import gpu_lock_path

    _env(monkeypatch, tmp_path, WSI_KNOWLEDGE_DIR=str(KNOWLEDGE_DIR))
    with GpuLease(
        gpu_lock_path(), holder_kind="cli", holder_id="cli_busyprobe", purpose="test"
    ):
        code, payload = _run(
            ["smoke", "--kind", "insight", "--allow-synthetic", "--allow-fake-llm"],
            capsys,
        )
    assert code == 3
    assert payload["error"]["code"] == "gpu_busy"


def test_smoke_fake_provider_is_usage_not_live(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    _env(monkeypatch, tmp_path, WSI_LLM_PROVIDER="fake")
    code, payload = _run(["smoke", "--kind", "insight"], capsys)
    assert code == 2
    assert payload["error"]["code"] == "generation_config_invalid"


def test_smoke_has_no_fixture_evidence_flag() -> None:
    parser = build_parser()
    smoke_action = next(
        action
        for action in parser._subparsers._group_actions  # noqa: SLF001 - argparse introspection
        if getattr(action, "dest", None) == "command"
    )
    smoke_parser = smoke_action.choices["smoke"]
    dests = {action.dest for action in smoke_parser._actions}  # noqa: SLF001
    assert "allow_fixture_evidence" not in dests  # R-45: library request field only
    assert {"allow_synthetic", "allow_fake_llm"} <= dests


# ------------------------------------------------------------------ exits


def test_parser_error_is_single_json_exit_2(
    capsys: pytest.CaptureFixture,
) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["bogus-command"])
    assert exc_info.value.code == 2
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 1
    payload = json.loads(lines[0])
    assert payload["ok"] is False
    assert payload["error"]["code"] == "usage"
    assert payload["honesty_level"] == OPERATOR_HONESTY


def test_unexpected_io_error_exit_5(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    _env(monkeypatch, tmp_path)
    # --out names an existing directory: the atomic write fails after the
    # measurement, exercising the internal-error bucket without stray files.
    code, payload = _run(
        [
            "fp-report",
            "--corpus",
            "src/ai/tests/fixtures/generation/fp_corpus_v1.yaml",
            "--out",
            "experiments/benchmarks",
        ],
        capsys,
    )
    assert code == 5
    assert payload["error"]["code"] == "internal_error"
    leftovers = list((REPO / "experiments").glob("benchmarks.*.tmp"))
    assert leftovers == []


def test_subprocess_status_entry_point(tmp_path: Path) -> None:
    """The installed ``python -m`` entry works from any CWD with a scrubbed env."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("WSI_")}
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env["WSI_LLM_PROVIDER"] = "fake"
    proc = subprocess.run(
        [sys.executable, "-m", "wsi_ai.generation.cli", "status"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    lines = proc.stdout.strip().splitlines()
    assert len(lines) == 1
    payload = json.loads(lines[0])
    assert payload["ok"] is True
    assert payload["status"]["state"] == "ready_warm"


def test_committed_benchmark_passes_hygiene() -> None:
    """The committed fp-report benchmark carries its label and stays path-free."""
    path = REPO / "experiments" / "benchmarks" / "rules_v1_fp_corpus.json"
    assert path.is_file(), "run fp-report to (re)generate the committed benchmark"
    benchmark = json.loads(path.read_text(encoding="utf-8"))
    assert benchmark["honesty_level"] == "SYNTHETIC-TESTED"
    assert scan_public_payload(benchmark) == []
    assert_no_absolute_paths(benchmark, where="committed fp benchmark")
    corpus = yaml.safe_load((FIXTURES / "fp_corpus_v1.yaml").read_text(encoding="utf-8"))
    assert benchmark["n_items"] == len(corpus) == 200


def test_committed_smoke_benchmark_shape_and_pin() -> None:
    """The committed live-smoke benchmark carries the pin linkage and stays path-free.

    Structural gate only: it never asserts outcome values or determinism
    equality, which are live-model behaviour recorded per window, not
    invariants (13-09 Task 2).
    """
    from wsi_ai.generation.answer_contract import OUTCOME_DETAILS
    from wsi_ai.generation.cli import SMOKE_HONESTY
    from wsi_ai.generation.llm_specs import LLM_SPECS

    path = REPO / "experiments" / "benchmarks" / "generation_live_smoke.json"
    assert path.is_file(), "run the Task-2 smoke to (re)generate the committed benchmark"
    benchmark = json.loads(path.read_text(encoding="utf-8"))
    assert benchmark["benchmark"] == "generation_live_smoke"
    assert benchmark["honesty_level"] == SMOKE_HONESTY
    assert benchmark["kind"] == "insight"
    assert benchmark["provider"] == "ollama"
    assert benchmark["model"] in LLM_SPECS
    assert benchmark["digest"] == LLM_SPECS[benchmark["model"]].digest
    assert benchmark["ollama_version"], "the server version is recorded"
    assert isinstance(benchmark["size_vram"], int)
    assert benchmark["repeat"] == len(benchmark["runs"]) == 3
    for run in benchmark["runs"]:
        assert run["outcome"] in ("generated", "repaired", "fallback"), run["outcome"]
        assert run["outcome_detail"] in OUTCOME_DETAILS[run["outcome"]]
        assert run["n_attempts"] >= 1
        assert len(run["answer_sha256"]) == 64
    hashes = benchmark["determinism"]["hashes"]
    assert len(hashes) == 3
    assert benchmark["determinism"]["all_equal"] == (len(set(hashes)) == 1)
    assert benchmark["smoke_audit_db"] is True
    assert scan_public_payload(benchmark) == []
    assert_no_absolute_paths(benchmark, where="committed smoke benchmark")
