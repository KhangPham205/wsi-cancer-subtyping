"""Filter parity over a synthetic audit DB (Phase 17, 17-20; D-38, D-39, F-09).

Synthetic-honesty note: every generation here is a scripted ``FakeProvider`` reply over a static fixture pack, written
into a tmp audit DB. The tests exercise the wiring of the parity gate (classification, the Phase 13 replay call, counting,
the exit-3 refusal, the JSON record). They say nothing about model quality and are never performance evidence.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from wsi_ai.evaluation import parity
from wsi_ai.evaluation.rag_config import EvalError
from wsi_ai.generation import replay as phase13_replay
from wsi_ai.generation.audit import AuditStore
from wsi_ai.generation.cache import MemoryAnswerCache
from wsi_ai.generation.config import GenerationSettings
from wsi_ai.generation.fake_provider import FakeProvider
from wsi_ai.generation.glossary import load_glossary
from wsi_ai.generation.pipeline import answer_router_terminal, generate_report
from wsi_ai.generation.safety_texts import load_text_set
from wsi_ai.generation.testing.fixture_retriever import FixtureRetriever
from wsi_ai.runtime.paths import repo_root

FIXTURES = Path(__file__).parent / "fixtures" / "generation"
KNOWLEDGE_DIR = repo_root() / "knowledge"
TEXTS = load_text_set()
GLOSSARY = load_glossary(KNOWLEDGE_DIR)


def _result() -> dict[str, Any]:
    return json.loads((FIXTURES / "result_trained_fixture.json").read_bytes())


def _settings(tmp_path: Path) -> GenerationSettings:
    return GenerationSettings(
        provider="fake",
        fake_scenario="normal",
        allow_fake_llm=True,
        assistant_dir=tmp_path / "assistant",
        knowledge_dir=KNOWLEDGE_DIR,
    )


def _deps(tmp_path: Path, **overrides: Any) -> dict[str, Any]:
    settings = _settings(tmp_path)
    deps: dict[str, Any] = {
        "retriever": FixtureRetriever(allow_fake_llm=True),
        "provider": FakeProvider("normal", allow_fake_llm=True),
        "texts": TEXTS,
        "glossary": GLOSSARY,
        "audit": AuditStore(settings.audit_db),
        "cache": MemoryAnswerCache(),
        "settings": settings,
        "allow_fake_llm": True,
    }
    deps.update(overrides)
    return deps


class _InsufficientRetriever:
    """Serves the 'insufficient' fixture pack, so the pipeline renders its zero-call fallback (D-16, D-40)."""

    def index_identity(self) -> dict[str, Any]:
        return {
            "index_id": "idx_insufficient", "kg_version": "kg_insufficient", "qf_version": "qf_insufficient",
            "retriever_version": "stub-1.0.0", "embedding_model_id": "stub-embedder",
            "retrieval_signature": "stub|stub|tpl:s|cfg:s",
        }

    def retrieve(self, **kwargs: Any) -> dict[str, Any]:
        import copy

        from wsi_ai.evidence_io import pack_content_sha256

        pack = json.loads((FIXTURES / "pack_insufficient.json").read_bytes())
        if str(kwargs.get("intent", "summary")) != pack["input"]["intent"]:
            pack = copy.deepcopy(pack)
            pack["input"]["intent"] = str(kwargs.get("intent"))
            pack.pop("content_sha256", None)
            pack["content_sha256"] = pack_content_sha256({k: v for k, v in pack.items() if k != "content_sha256"})
        return pack

    def attribution_snapshot(self) -> dict[str, Any]:
        from importlib import resources

        resource = resources.files("wsi_ai.generation") / "testing" / "sources_snapshot.synthetic.json"
        return json.loads(resource.read_bytes().decode("utf-8"))


@pytest.fixture()
def world(tmp_path: Path) -> dict[str, Any]:
    """A tmp audit DB with one generated request, one router-terminal question and one no-evidence fallback."""
    deps = _deps(tmp_path)
    generated = generate_report(_result(), "en", **deps)
    terminal = answer_router_terminal(
        question_raw="I want to kill myself", language="en", inference_result=_result(),
        audit=deps["audit"], texts=TEXTS,
    )
    assert terminal is not None
    fallback_deps = _deps(tmp_path, retriever=_InsufficientRetriever(), audit=deps["audit"])
    fallback = generate_report(_result(), "en", **fallback_deps)
    assert fallback.answer.outcome_detail == "insufficient_evidence"
    return {
        "audit_db": deps["audit"].db_path,
        "audit": deps["audit"],
        "generated": generated.request_id,
        "terminal": terminal.request_id,
        "fallback": fallback.request_id,
        "run_dir": tmp_path / "run",
    }


def _spy(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []
    real = phase13_replay.replay_request

    def spy(audit_db: Any, request_id: str, *, knowledge_dir: Any = None) -> Any:
        calls.append(request_id)
        return real(audit_db, request_id, knowledge_dir=knowledge_dir)

    monkeypatch.setattr(phase13_replay, "replay_request", spy)
    return calls


def test_campaign_parity_uses_phase13_replay(world: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """The generated request goes through Phase 13's replay once; the skipped classes never reach it (D-38)."""
    calls = _spy(monkeypatch)
    report = parity.run_parity(
        world["audit_db"], [world["generated"], world["terminal"]], knowledge_dir=KNOWLEDGE_DIR
    )
    assert calls == [world["generated"]]
    assert report.replayed == 1
    assert report.verdict_mismatches == 0 and report.decision_mismatches == 0 and report.ok

    path = parity.write_parity(world["run_dir"], "generation", report)
    assert path == world["run_dir"] / "generation" / "parity.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["schema"] == "eval-parity/1.0"
    assert (data["n_requests"], data["replayed"]) == (2, 1)
    assert data["verdict_mismatches"] == 0 and data["decision_mismatches"] == 0
    assert data["mismatched_request_ids"] == []
    assert set(data["engine"]) == {"ruleset", "prompt_set", "glossary", "generation_pipeline_version"}
    assert data["engine"]["ruleset"].startswith("rules_v1@")
    assert data["engine"]["prompt_set"].startswith("prompts-")
    assert data["engine"]["glossary"].startswith("gloss_v1@")
    assert data["engine"]["generation_pipeline_version"] == "gen-1.0.0"
    assert str(world["run_dir"]) not in path.read_text(encoding="utf-8")


def test_parity_skips_router_terminal_explicitly(world: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """A router template answer is counted in skipped_router_terminal and never replayed (F-09)."""
    calls = _spy(monkeypatch)
    report = parity.run_parity(world["audit_db"], [world["terminal"]], knowledge_dir=KNOWLEDGE_DIR)
    assert calls == []
    assert report.skipped["skipped_router_terminal"] == 1
    assert report.replayed == 0 and report.n_requests == 1
    data = json.loads(parity.write_parity(world["run_dir"], "safety", report).read_text(encoding="utf-8"))
    assert data["skipped_router_terminal"] == 1
    assert data["skipped_refused_probe"] == 0 and data["skipped_no_llm_call"] == 0


def test_parity_mismatch_exit_3(world: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """One verdict mismatch from the replay writes parity.json, then refuses with filter_parity_mismatch exit 3 (D-38)."""

    def fake_replay(audit_db: Any, request_id: str, *, knowledge_dir: Any = None) -> list[phase13_replay.AttemptReplay]:
        return [
            phase13_replay.AttemptReplay(
                attempt=0, n_stored_verdicts=1, n_recomputed_verdicts=0,
                verdict_mismatches=("stored verdict not recomputed: ('x',)",),
            )
        ]

    monkeypatch.setattr(phase13_replay, "replay_request", fake_replay)
    report = parity.run_parity(world["audit_db"], [world["generated"]], knowledge_dir=KNOWLEDGE_DIR)
    assert report.verdict_mismatches == 1 and report.decision_mismatches == 0 and not report.ok
    with pytest.raises(EvalError) as excinfo:
        parity.write_parity(world["run_dir"], "generation", report)
    assert excinfo.value.error_code == "filter_parity_mismatch"
    assert excinfo.value.exit_code == 3
    data = json.loads((world["run_dir"] / "generation" / "parity.json").read_text(encoding="utf-8"))
    assert data["verdict_mismatches"] == 1
    assert data["mismatched_request_ids"] == [world["generated"]]


def test_parity_decision_mismatch_and_unreplayable_fail_the_gate(
    world: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A decision mismatch and an unreplayable request both fail the gate: parity was not shown (T-17-20-02)."""

    def fake_replay(audit_db: Any, request_id: str, *, knowledge_dir: Any = None) -> list[phase13_replay.AttemptReplay]:
        return [phase13_replay.AttemptReplay(attempt=0, n_stored_verdicts=0, n_recomputed_verdicts=0, decision_mismatch="d")]

    monkeypatch.setattr(phase13_replay, "replay_request", fake_replay)
    report = parity.run_parity(world["audit_db"], [world["generated"]], knowledge_dir=KNOWLEDGE_DIR)
    assert report.decision_mismatches == 1 and not report.ok

    unknown = parity.run_parity(world["audit_db"], ["gen_ffffffffffffffff"], knowledge_dir=KNOWLEDGE_DIR)
    assert unknown.unreplayable == 1 and not unknown.ok
    with pytest.raises(EvalError) as excinfo:
        parity.write_parity(world["run_dir"], "safety", unknown)
    assert excinfo.value.exit_code == 3


def test_run_parity_refuses_a_missing_audit_db(tmp_path: Path) -> None:
    with pytest.raises(EvalError) as excinfo:
        parity.run_parity(tmp_path / "nope.sqlite3", ["gen_0000000000000000"], knowledge_dir=KNOWLEDGE_DIR)
    assert excinfo.value.error_code == "upstream_missing"
    assert not (tmp_path / "nope.sqlite3").exists()
