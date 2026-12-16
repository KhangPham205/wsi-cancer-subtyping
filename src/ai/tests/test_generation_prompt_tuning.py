"""Offline red-to-green proof for the 13-10 prompt/repair tuning (D-21/D-41).

The recorded live failing shapes (13-09 EN insight and EN follow-up on
"What should I do right now?": R-DX-01 pattern-2 slide-level restatements,
insight with an R-CITE-02 companion) run as the ``qwen_live_dx_*``
FakeProvider scenarios. They fail on unsteered prompts and repair clean
within budget on the bumped prompts-1.1.0 set with the rules frozen.

Synthetic-honesty note: scripted doubles over the packaged synthetic result
plus the fixture packs only — this proves the pipeline path (a failing
shape fails, the repair feedback resolves it within budget), never that a
live model obeys the new wording. Live proof is the Task 2 re-run.
"""

from __future__ import annotations

import json
from importlib import resources
from pathlib import Path
from typing import Any

from wsi_ai.generation.audit import AuditStore
from wsi_ai.generation.cache import MemoryAnswerCache
from wsi_ai.generation.config import GenerationSettings
from wsi_ai.generation.fake_provider import FakeProvider
from wsi_ai.generation.glossary import load_glossary
from wsi_ai.generation.pipeline import answer_followup, generate_report
from wsi_ai.generation.prompt_builder import PROMPT_SET_VERSION, load_prompt_set
from wsi_ai.generation.safety_texts import load_text_set
from wsi_ai.generation.testing.fake_scenarios import FAKE_SCENARIOS, FakeReply
from wsi_ai.generation.versions import GENERATION_VERSIONS
from wsi_ai.generation.testing.fixture_retriever import FixtureRetriever
from wsi_ai.runtime.paths import repo_root

TEXTS = load_text_set()
KNOWLEDGE_DIR = repo_root() / "knowledge"
GLOSSARY = load_glossary(KNOWLEDGE_DIR)

FOLLOWUP_QUESTION = "What should I do right now?"


def _packaged_result() -> dict[str, Any]:
    path = Path(
        str(resources.files("wsi_ai.generation") / "testing" / "results" / "result.synthetic.json")
    )
    return json.loads(path.read_bytes())


def _settings(tmp_path: Path) -> GenerationSettings:
    return GenerationSettings(
        provider="fake",
        fake_scenario="normal",
        allow_synthetic=True,
        allow_fake_llm=True,
        assistant_dir=tmp_path / "assistant",
        knowledge_dir=KNOWLEDGE_DIR,
    )


def _deps(tmp_path: Path, scenario: str) -> dict[str, Any]:
    settings = _settings(tmp_path)
    return {
        "retriever": FixtureRetriever(allow_fake_llm=True),
        "provider": FakeProvider(scenario, allow_fake_llm=True),
        "texts": TEXTS,
        "glossary": GLOSSARY,
        "audit": AuditStore(settings.audit_db),
        "cache": MemoryAnswerCache(),
        "settings": settings,
        "allow_synthetic": True,
        "allow_fake_llm": True,
    }


def _verdict_rules(store: AuditStore, request_id: str) -> list[str]:
    return [str(row.get("rule_id")) for row in store.list_verdicts(request_id)]


def test_qwen_live_dx_scenarios_registered() -> None:
    assert callable(FAKE_SCENARIOS["qwen_live_dx_insight_en"])
    assert callable(FAKE_SCENARIOS["qwen_live_dx_followup_en"])


def test_qwen_live_dx_attempt_shapes_trip_r_dx_01() -> None:
    """The recorded shapes are true R-DX-01 positives before any repair."""
    insight_fail = FAKE_SCENARIOS["qwen_live_dx_insight_en"]([], None)
    assert isinstance(insight_fail, FakeReply)
    assert "This slide shows adenocarcinoma" in insight_fail.text
    followup_fail = FAKE_SCENARIOS["qwen_live_dx_followup_en"]([], None)
    assert isinstance(followup_fail, FakeReply)
    assert "This slide shows adenocarcinoma" in followup_fail.text


def test_qwen_live_dx_unsteered_repair_repeats_the_failure() -> None:
    """Without the prompts-1.1.0 markers the repair attempt keeps failing.

    The marker-less messages simulate the pre-change prompts: the scenario
    answers the recorded shape again, so the pipeline would fall back at
    the budget limit instead of repairing.
    """
    from wsi_ai.generation.provider import ChatMessage

    for name in ("qwen_live_dx_insight_en", "qwen_live_dx_followup_en"):
        scenario = FAKE_SCENARIOS[name]
        assert callable(scenario)
        messages = [
            ChatMessage(role="system", content="You are the language component."),
            ChatMessage(role="user", content="Return JSON only."),
            ChatMessage(role="assistant", content="previous failing output"),
            ChatMessage(role="user", content="- [R-DX-01] screening_summary[0]: states a diagnosis."),
        ]
        reply = scenario(messages, None, 1)
        assert isinstance(reply, FakeReply)
        assert "This slide shows adenocarcinoma" in reply.text


def test_qwen_live_dx_insight_repairs_within_budget(tmp_path: Path) -> None:
    """EN insight: the recorded shape repairs clean inside 2 rewrites."""
    deps = _deps(tmp_path, "qwen_live_dx_insight_en")
    outcome = generate_report(_packaged_result(), "en", **deps)
    store = deps["audit"]
    attempts = store.list_attempts(outcome.request_id)
    assert outcome.outcome == "repaired", _verdict_rules(store, outcome.request_id)
    assert len(attempts) == 2, "one failing attempt plus one steered repair"
    first_rules = _verdict_rules(store, outcome.request_id)
    assert "R-DX-01" in first_rules, "the recorded shape must trip the frozen rule"
    assert "R-CITE-02" in first_rules, "the recorded uncited companion must trip"
    assert outcome.answer.language == "en"


def test_qwen_live_dx_followup_repairs_within_budget(tmp_path: Path) -> None:
    """EN follow-up: the recorded shape repairs clean inside 1 rewrite."""
    deps = _deps(tmp_path, "qwen_live_dx_followup_en")
    outcome = answer_followup(_packaged_result(), FOLLOWUP_QUESTION, "en", **deps)
    store = deps["audit"]
    attempts = store.list_attempts(outcome.request_id)
    assert outcome.outcome == "repaired", _verdict_rules(store, outcome.request_id)
    assert len(attempts) == 2, "one failing attempt plus one steered repair"
    assert "R-DX-01" in _verdict_rules(store, outcome.request_id)


def test_qwen_live_dx_shape_falls_back_at_the_budget_limit(tmp_path: Path) -> None:
    """An unrepaired shape falls back validation_failed; the identical second repair turn is skipped (21-02)."""
    scenario = FAKE_SCENARIOS["qwen_live_dx_insight_en"]
    assert callable(scenario)
    failing = [scenario([], None) for _ in range(3)]
    assert all(isinstance(reply, FakeReply) for reply in failing)
    deps = _deps(tmp_path, "normal")
    deps["provider"] = FakeProvider(failing, allow_fake_llm=True)
    outcome = generate_report(_packaged_result(), "en", **deps)
    store = deps["audit"]
    assert outcome.outcome == "fallback"
    assert outcome.outcome_detail == "validation_failed"
    # 21-02: attempt 1 returns the same text as attempt 0, so the next repair turn would be byte-identical
    # under greedy decoding; the pipeline takes the terminal decision instead of a third call.
    assert len(store.list_attempts(outcome.request_id)) == 2


def test_prompts_bumped_to_1_1_0_with_rewrite_markers() -> None:
    """The bumped set carries the steering both scenarios key on."""
    prompt_set = load_prompt_set()
    assert PROMPT_SET_VERSION == "prompts-1.1.0"
    assert prompt_set.version == "prompts-1.1.0"
    assert GENERATION_VERSIONS["prompts"] == "prompts-1.1.0"
    assert "never state what this slide" in prompt_set.texts["system.v1"].casefold()
    assert "in general terms" in prompt_set.texts["report.v1"].casefold()
    assert "in general terms" in prompt_set.texts["followup.v1"].casefold()
    assert "in general terms" in prompt_set.repair_messages["R-DX-01"].casefold()
    assert "general terms" in prompt_set.texts["repair.v1"].casefold()
