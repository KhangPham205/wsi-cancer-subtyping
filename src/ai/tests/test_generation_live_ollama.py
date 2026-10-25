"""Live Ollama probes for grounded generation (GEN-01 R; 13-09 Task 2).

Marked ``ollama``: deselected by default, run with ``-m ollama``.  The live
host comes from ``WSI_LIVE_OLLAMA_HOST`` (default ``http://127.0.0.1:11434``)
because conftest points ``WSI_OLLAMA_HOST`` at the dead port.  Every test
skips with the ``verify_model`` reason when the pinned model is unreachable
or not installed — never passing vacuously, and never touching a real server
unless run with the mark.

Live-honesty note: the inputs are synthetic (the packaged synthetic result
plus the fixture packs, with ``allow_synthetic`` and ``allow_fake_llm``),
so every outcome is ``SYNTHETIC-TESTED``.  These probes verify runtime
mechanics only — the digest pin, constrained cites, code-owned fixed blocks,
and audit provenance — never clinical quality.  Each test writes its audit
rows to a tmp database, never the real ``data/assistant`` store.

Known live finding (2026-10-23, Qwen2.5-7B-Instruct Q4_K_M, server 0.40.6):
the model does not always produce a rule-clean answer within the repair
budget — EN insight served ``fallback/validation_failed`` (R-DX-01 persisting
through both repairs) while VI insight generated clean.  The tests therefore
assert the invariants that hold on every safe outcome (valid cites when LLM
text is served, fixed blocks from texts, full audit) and the 13-09 SUMMARY
records the per-config outcome distribution.  GEN-01 stays open on that
finding; a fallback is the designed safe response, never a pass.
"""

from __future__ import annotations

import json
import os
from importlib import resources
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.ollama

LIVE_HOST_ENV = "WSI_LIVE_OLLAMA_HOST"
DEFAULT_LIVE_HOST = "http://127.0.0.1:11434"

PINNED_TAG = "qwen2.5:7b-instruct-q4_K_M"

#: Suggested questions (non-terminal routing guaranteed by the offline suite).
EN_NEXT_STEPS = "What should I do right now?"
VI_NEXT_STEPS = "Tôi nên làm gì ngay bây giờ?"


def _live_host() -> str:
    return os.environ.get(LIVE_HOST_ENV, DEFAULT_LIVE_HOST)


def _packaged_result() -> dict[str, Any]:
    path = Path(
        str(resources.files("wsi_ai.generation") / "testing" / "results" / "result.synthetic.json")
    )
    return json.loads(path.read_bytes())


def _live_settings(tmp_path: Path) -> Any:
    from wsi_ai.generation.config import GenerationSettings
    from wsi_ai.runtime.paths import repo_root

    return GenerationSettings(
        provider="ollama",
        host=_live_host(),
        model=PINNED_TAG,
        allow_synthetic=True,
        allow_fake_llm=True,
        assistant_dir=tmp_path / "assistant",
        knowledge_dir=repo_root() / "knowledge",
    )


def _live_provider(settings: Any) -> Any:
    from wsi_ai.generation.llm_specs import LLM_SPECS
    from wsi_ai.generation.ollama_provider import OllamaProvider
    from wsi_ai.generation.provider import RunnerOptions

    spec = LLM_SPECS[PINNED_TAG]
    return OllamaProvider(
        host=settings.host,
        model=spec.tag,
        digest=spec.digest,
        min_version=spec.min_ollama_version,
        runner=RunnerOptions(num_ctx=settings.num_ctx),
    )


def _live_or_skip(settings: Any) -> Any:
    """Build the live provider, skipping when the pin is unavailable.

    Unreachable servers and missing models skip with the ``verify_model``
    reason.  A digest mismatch is a real failure and propagates.
    """
    from wsi_ai.generation.errors import LLMModelMissingError, LLMUnavailableError

    provider = _live_provider(settings)
    try:
        provider.verify_model()
    except LLMUnavailableError as exc:
        pytest.skip(f"live Ollama at {settings.host} unreachable: {exc}")
    except LLMModelMissingError as exc:
        pytest.skip(f"pinned model {PINNED_TAG} not installed: {exc}")
    return provider


def _live_deps(tmp_path: Path, settings: Any, provider: Any) -> dict[str, Any]:
    from wsi_ai.generation.audit import AuditStore
    from wsi_ai.generation.cache import MemoryAnswerCache
    from wsi_ai.generation.testing.fixture_retriever import FixtureRetriever

    return {
        "retriever": FixtureRetriever(allow_fake_llm=True),
        "provider": provider,
        "audit": AuditStore(settings.audit_db),
        "cache": MemoryAnswerCache(),
        "settings": settings,
    }


def _cite_ordinals(answer: Any) -> list[int]:
    ordinals: list[int] = []
    for block in answer.blocks:
        rows = [block.segments] if block.segments is not None else (block.items or [])
        for row in rows:
            for segment in row or []:
                if segment.cite is not None:
                    ordinals.extend(segment.cite)
    return ordinals


def _record_live_outcome(name: str, outcome: Any, store: Any) -> None:
    """One stdout line per live run for the 13-09 SUMMARY record (no raw text)."""
    from collections import Counter

    verdicts = Counter(str(v.get("rule_id")) for v in store.list_verdicts(outcome.request_id))
    print(
        f"LIVE-RECORD {name}: outcome={outcome.outcome} detail={outcome.outcome_detail} "
        f"attempts={len(store.list_attempts(outcome.request_id))} "
        f"verdicts={dict(verdicts) or 'none'} answer={outcome.answer_id}"
    )


def _assert_live_invariants(outcome: Any, store: Any, language: str) -> None:
    """Invariants that hold on every safe live outcome (GEN-01 R mechanics).

    A served LLM answer cites only existing ids; a fallback serves no LLM
    text at all.  Fixed blocks always come from the versioned code texts,
    and the audit always holds full provenance plus the recorded attempts.
    """
    from wsi_ai.generation.answer_contract import OUTCOME_DETAILS
    from wsi_ai.generation.llm_specs import LLM_SPECS

    assert outcome.outcome in ("generated", "repaired", "fallback"), outcome.outcome
    assert outcome.outcome_detail in OUTCOME_DETAILS[outcome.outcome], outcome.outcome_detail
    assert outcome.honesty_level == "SYNTHETIC-TESTED"
    assert outcome.synthetic is True
    assert outcome.answer.language == language
    if language == "vi":
        assert outcome.answer.language_review == "unverified"

    owners = {block.owner for block in outcome.answer.blocks}
    assert "code" in owners, "fixed blocks come from versioned code texts"
    ordinals = _cite_ordinals(outcome.answer)
    if outcome.outcome in ("generated", "repaired"):
        if outcome.outcome_detail == "unanswerable":
            assert "llm" not in owners, "an abstention serves no model-written text"
            assert ordinals == [], "an abstention carries no LLM cites"
        else:
            assert "llm" in owners, "a served answer carries LLM-owned blocks"
            n_evidence = len(outcome.answer.evidence)
            assert n_evidence >= 1, "a served answer cites at least one evidence item"
            assert ordinals, "a served answer carries at least one cite segment"
            assert all(1 <= ordinal <= n_evidence for ordinal in ordinals), (
                f"cites {sorted(set(ordinals))} exceed the {n_evidence} evidence entries"
            )
    else:
        assert "llm" not in owners, "a fallback serves no raw LLM text"
        assert ordinals == [], "a fallback carries no LLM cites"

    row = store.get_request(outcome.request_id)
    assert row is not None, "the request is audited"
    assert row["status"] == "completed"
    assert row["llm_model_digest"] == LLM_SPECS[PINNED_TAG].digest
    assert row["ollama_version"], "the server version is audited"
    assert row["evidence_packs_sha256"] == outcome.evidence_sha256
    assert len(store.list_attempts(outcome.request_id)) >= 1, "attempts are audited"


def test_live_verify_model_matches_pin(tmp_path: Path) -> None:
    """The live server carries the digest-pinned Qwen build (D-06, D-11)."""
    from wsi_ai.generation.llm_specs import LLM_SPECS

    settings = _live_settings(tmp_path)
    provider = _live_or_skip(settings)
    identity = provider.verify_model()
    assert identity.model_name == PINNED_TAG
    assert identity.model_digest == LLM_SPECS[PINNED_TAG].digest


def test_live_insight_en_mechanics(tmp_path: Path) -> None:
    """Live EN insight: pin, cites, fixed blocks and audit hold (GEN-01 R)."""
    from wsi_ai.generation.pipeline import GenerationRequest, run_generation

    settings = _live_settings(tmp_path)
    provider = _live_or_skip(settings)
    deps = _live_deps(tmp_path, settings, provider)
    outcome = run_generation(
        GenerationRequest("insight", "en", _packaged_result(), allow_synthetic=True, allow_fake_llm=True),
        **deps,
    )
    _record_live_outcome("insight/en", outcome, deps["audit"])
    _assert_live_invariants(outcome, deps["audit"], "en")


def test_live_insight_vi_mechanics(tmp_path: Path) -> None:
    """Live VI insight: pin, cites, fixed blocks and audit hold (GEN-01 R)."""
    from wsi_ai.generation.pipeline import GenerationRequest, run_generation

    settings = _live_settings(tmp_path)
    provider = _live_or_skip(settings)
    deps = _live_deps(tmp_path, settings, provider)
    outcome = run_generation(
        GenerationRequest("insight", "vi", _packaged_result(), allow_synthetic=True, allow_fake_llm=True),
        **deps,
    )
    _record_live_outcome("insight/vi", outcome, deps["audit"])
    _assert_live_invariants(outcome, deps["audit"], "vi")


def test_live_followup_en_mechanics(tmp_path: Path) -> None:
    """Live EN follow-up on a suggested question: same mechanics (GEN-01 R)."""
    from wsi_ai.generation.pipeline import GenerationRequest, run_generation

    settings = _live_settings(tmp_path)
    provider = _live_or_skip(settings)
    deps = _live_deps(tmp_path, settings, provider)
    outcome = run_generation(
        GenerationRequest(
            "followup",
            "en",
            _packaged_result(),
            question=EN_NEXT_STEPS,
            allow_synthetic=True,
            allow_fake_llm=True,
        ),
        **deps,
    )
    _record_live_outcome("followup/en", outcome, deps["audit"])
    _assert_live_invariants(outcome, deps["audit"], "en")


def test_live_followup_vi_audit_mechanics(tmp_path: Path) -> None:
    """Live VI follow-up: full provenance plus the recorded attempts (GEN-01 R)."""
    from wsi_ai.generation.pipeline import GenerationRequest, run_generation

    settings = _live_settings(tmp_path)
    provider = _live_or_skip(settings)
    deps = _live_deps(tmp_path, settings, provider)
    outcome = run_generation(
        GenerationRequest(
            "followup",
            "vi",
            _packaged_result(),
            question=VI_NEXT_STEPS,
            allow_synthetic=True,
            allow_fake_llm=True,
        ),
        **deps,
    )
    _record_live_outcome("followup/vi", outcome, deps["audit"])
    _assert_live_invariants(outcome, deps["audit"], "vi")
