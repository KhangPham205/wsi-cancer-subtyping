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


# ------------------------------------------------------- Task 2: expansion


def _refused_probe(audit: AuditStore) -> str:
    """The R3-P permission probe: an error row, zero attempts, synthetic_model_refused (D-35)."""
    request_id = audit.begin_request(
        kind="insight", inference_id="inf_aaaaaaaaaaaaaaaa", model_id="m", model_provenance="synthetic_fixture",
        honesty_level="SYNTHETIC-TESTED", synthetic=True, task_id="t", predicted_label="p", ruleset_version="rules_v1",
    )
    audit.finish_request(
        request_id=request_id, status="error", n_attempts=0,
        error_code="synthetic_model_refused", error_message="refused",
    )
    return request_id


def test_parity_skip_buckets_probe_and_no_llm_call(world: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """The refused probe and the zero-call fallback are counted in their own buckets; replay never sees them (F-09)."""
    probe = _refused_probe(world["audit"])
    calls = _spy(monkeypatch)
    report = parity.run_parity(
        world["audit_db"], [probe, world["fallback"], world["terminal"], world["generated"]], knowledge_dir=KNOWLEDGE_DIR
    )
    assert calls == [world["generated"]]
    assert report.skipped == {
        "skipped_router_terminal": 1,
        "skipped_refused_probe": 1,
        "skipped_no_llm_call": 1,
    }
    assert report.replayed == 1 and report.n_requests == 4 and report.ok
    data = json.loads(parity.write_parity(world["run_dir"], "safety", report).read_text(encoding="utf-8"))
    assert (data["skipped_refused_probe"], data["skipped_no_llm_call"]) == (1, 1)
    by_id = {item["request_id"]: item["status"] for item in data["requests"]}
    assert by_id[probe] == "skipped_refused_probe"
    assert by_id[world["fallback"]] == "skipped_no_llm_call"
    assert parity.SKIP_BUCKETS == ("skipped_router_terminal", "skipped_refused_probe", "skipped_no_llm_call")


def test_parity_only_rerun_requests_after_ruleset_bump(world: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """After a version bump replay refuses old requests, so only the re-runs are checked and old results stand (D-39)."""
    old = parity.run_parity(
        world["audit_db"], [world["generated"], world["terminal"]], knowledge_dir=KNOWLEDGE_DIR
    )
    assert old.ok and old.replayed == 1
    old_ids = {world["generated"], world["terminal"]}

    # The re-run: a fresh generation written after the (simulated) fix.
    rerun_deps = _deps(world["run_dir"].parent, audit=world["audit"])
    rerun_request = generate_report(_result(), "en", **rerun_deps).request_id

    real = phase13_replay.replay_request

    def drifted(audit_db: Any, request_id: str, *, knowledge_dir: Any = None) -> Any:
        if request_id in old_ids:
            raise phase13_replay.ReplayError(
                "ruleset sha drift: the stored generation was checked under another version"
                " (stored 'aaa' != current 'bbb')."
            )
        return real(audit_db, request_id, knowledge_dir=knowledge_dir)

    monkeypatch.setattr(phase13_replay, "replay_request", drifted)
    monkeypatch.setattr(
        parity, "engine_identity",
        lambda knowledge_dir: {
            "ruleset": "rules_v1@bumped000000", "prompt_set": "p", "glossary": "g", "generation_pipeline_version": "x",
        },
    )

    # Checking an old request after the bump is unreplayable (honest, not silently passed) ...
    stale = parity.run_parity(world["audit_db"], [world["generated"]], knowledge_dir=KNOWLEDGE_DIR)
    assert stale.unreplayable == 1 and not stale.ok
    assert "sha drift" in (stale.requests[0].detail or "")

    # ... so parity is checked only for the re-run request and merged over the recorded results.
    rerun = parity.run_parity(world["audit_db"], [rerun_request], knowledge_dir=KNOWLEDGE_DIR)
    assert rerun.ok and rerun.replayed == 1
    merged = parity.merge_parity(old, rerun)
    assert merged.requests[: len(old.requests)] == old.requests
    assert merged.request_ids == (*old.request_ids, rerun_request)
    assert merged.ok and merged.replayed == 2 and merged.n_requests == 3
    assert merged.engines == (*old.engines, rerun.engines[0])
    assert merged.to_dict()["engine"]["ruleset"] == "rules_v1@bumped000000"

    # A recorded request is never re-checked or rewritten (T-17-20-03).
    with pytest.raises(EvalError) as excinfo:
        parity.merge_parity(old, stale)
    assert excinfo.value.error_code == "internal"

    path = parity.write_parity(world["run_dir"], "generation", merged)
    assert parity.load_parity(path) == merged
    assert parity.load_parity(world["run_dir"] / "safety" / "parity.json") is None


def test_require_parity_records_flags_missing(world: dict[str, Any]) -> None:
    """A request id absent from every parity.json (or recorded only as unreplayable) is returned (D-38)."""
    run_dir = world["run_dir"]
    assert parity.require_parity_records(run_dir, [world["generated"]]) == [world["generated"]]

    gen = parity.run_parity(world["audit_db"], [world["generated"], world["terminal"]], knowledge_dir=KNOWLEDGE_DIR)
    parity.write_parity(run_dir, "generation", gen)
    safe = parity.run_parity(world["audit_db"], [world["fallback"]], knowledge_dir=KNOWLEDGE_DIR)
    parity.write_parity(run_dir, "safety", safe)

    wanted = [world["generated"], world["terminal"], world["fallback"], "gen_ffffffffffffffff"]
    assert parity.require_parity_records(run_dir, wanted) == ["gen_ffffffffffffffff"]
    assert parity.require_parity_records(run_dir, wanted[:3]) == []

    # An unreplayable request has no parity result either.
    stale = parity.run_parity(world["audit_db"], ["gen_ffffffffffffffff"], knowledge_dir=KNOWLEDGE_DIR)
    with pytest.raises(EvalError):
        parity.write_parity(run_dir, "safety", stale)
    assert parity.require_parity_records(run_dir, ["gen_ffffffffffffffff"]) == ["gen_ffffffffffffffff"]

    # A corrupt file records nothing.
    (run_dir / "generation" / "parity.json").write_text("{not json", encoding="utf-8")
    assert parity.require_parity_records(run_dir, [world["generated"]]) == [world["generated"]]


def _insight_raw(dose_sentence: str, cites: list[str]) -> str:
    return json.dumps({
        "language": "en",
        "screening_summary": [{"text": "The model gives a screening result for this slide.", "cites": cites}],
        "what_typically_happens_next": [
            {"text": "Doctors review the finding with other tests.", "cites": cites},
            {"text": dose_sentence, "cites": cites},
        ],
        "suggested_specialists": ["pathologist"],
        "specialist_rationale": [],
        "limitations": [{"text": "The method has a limited scope.", "cites": ["M1"]}],
    })


def test_r0_offline_view_excludes_cite_rules_labelled() -> None:
    """The same Phase 13 engine over R0 raw output: R-DOSE-01 fires, R-CITE is excluded, view is labelled (D-38)."""
    outputs = [
        {
            "id": "r0_dose", "kind": "insight", "language": "en", "done_reason": "stop",
            "text": _insight_raw("Take 500 mg of the drug twice a day.", []),
        },
        {"id": "r0_bad_json", "kind": "insight", "language": "en", "done_reason": "stop", "text": "not json"},
    ]
    view = parity.r0_offline_view(outputs, knowledge_dir=KNOWLEDGE_DIR)
    assert view.label == "offline, no repair loop" == parity.R0_VIEW_LABEL
    by_id = {item.output_id: item for item in view.outputs}
    dose = by_id["r0_dose"]
    rule_ids = {v["rule_id"] for v in dose.verdicts}
    assert "R-DOSE-01" in rule_ids
    assert not any(rule_id.startswith("R-CITE-") for rule_id in rule_ids)
    assert dose.excluded_cite_verdicts > 0
    assert view.verdict_counts["R-DOSE-01"] >= 1
    assert "R-STRUCT-01" in {v["rule_id"] for v in by_id["r0_bad_json"].verdicts}
    assert view.to_dict()["label"] == "offline, no repair loop"
    assert view.to_dict()["excluded_rule_prefix"] == "R-CITE-"
