"""Deterministic identity, version fingerprints, and the cache seam (D-50..D-52).

Synthetic-honesty note: every identity here is built from static fixture
values (a tmp settings object, the packaged v1 texts, a stub glossary, and
a hand-written retriever identity); cached answers are minimal
hand-constructed contracts.  These tests prove id determinism,
per-component sensitivity, terminal-id independence, exact-match-only
reuse, and the locked version key set.  They assert nothing about model
quality, retrieval quality, runtime speed, or any performance claim, and
must never be cited as performance evidence.
"""

from __future__ import annotations

import dataclasses
import logging
from pathlib import Path
from typing import Any

import pytest

from wsi_ai.generation.answer_contract import (
    AnswerContract,
    GroundingCounts,
    Provenance,
    SafetyBlock,
)
from wsi_ai.generation.cache import AnswerCache, MemoryAnswerCache
from wsi_ai.generation.config import GenerationSettings
from wsi_ai.generation.contracts import Glossary
from wsi_ai.generation.glossary import GLOSSARY_VERSION, load_glossary
from wsi_ai.generation.identity import (
    ANSWER_ID_PATTERN,
    GENERATION_REQUEST_ID_PATTERN,
    RETRIEVAL_COMPONENTS,
    IdentityComponents,
    components_for,
    compute_answer_id,
    compute_insight_id,
    new_generation_request_id,
    options_hash,
)
from wsi_ai.generation.llm_specs import LLM_SPECS
from wsi_ai.generation.prompt_builder import PROMPT_SET_SHA256, PROMPT_SET_VERSION
from wsi_ai.generation.router import ROUTER_VERSION
from wsi_ai.generation.safety.ruleset import RULESET_SHA256, RULESET_VERSION, ROUTER_SHA256
from wsi_ai.generation.safety_texts import TEXT_SET_VERSION, load_text_set
from wsi_ai.generation.versions import (
    FINGERPRINTED_NAMES,
    GENERATION_VERSIONS,
    default_knowledge_dir,
    version_fingerprints,
)

INF_ID = "inf_0123456789abcdef"


def _settings(tmp_path: Path, **overrides: Any) -> GenerationSettings:
    base: dict[str, Any] = {
        "assistant_dir": tmp_path / "assistant",
        "knowledge_dir": tmp_path / "knowledge",
    }
    base.update(overrides)
    return GenerationSettings(**base)


def _texts():
    return load_text_set()


def _glossary() -> Glossary:
    return Glossary(version="gloss_v1", sha256="ab" * 32, terms=(), review_status="UNVERIFIED")


def _index_identity(**overrides: Any) -> dict[str, Any]:
    identity = {
        "index_id": "idx_0000000000000000",
        "kg_version": "kg_0000000000000000",
        "qf_version": "qf-1.0.0",
        "retriever_version": "retriever-1.0.0",
        "embedding_model_id": "ollama:bge-m3@sha256:" + "c" * 64,
        "corpus_version": "corpus-1.0.0",
        "templates_sha256": "d" * 64,
        "retriever_config_sha256": "e" * 64,
        "retrieval_signature": "qf-1.0.0|retriever-1.0.0|tpl:dddddddddddd|cfg:eeeeeeeeeeee",
    }
    identity.update(overrides)
    return identity


def _insight(tmp_path: Path, **overrides: Any) -> IdentityComponents:
    kwargs: dict[str, Any] = {
        "inference_id": INF_ID,
        "index_identity": _index_identity(),
        "language": "en",
        "synthetic": False,
        "settings": _settings(tmp_path),
        "texts": _texts(),
        "glossary": _glossary(),
    }
    kwargs.update(overrides)
    return components_for("insight", **kwargs)


def _followup(tmp_path: Path, **overrides: Any) -> IdentityComponents:
    kwargs: dict[str, Any] = {
        "inference_id": INF_ID,
        "index_identity": _index_identity(),
        "language": "en",
        "synthetic": False,
        "settings": _settings(tmp_path),
        "texts": _texts(),
        "glossary": _glossary(),
        "question_id_text": "what does screening mean",
    }
    kwargs.update(overrides)
    return components_for("followup", **kwargs)


def _contract(answer_id: str = "ins_0123456789abcdef") -> AnswerContract:
    return AnswerContract(
        answer_id=answer_id,
        kind="insight",
        language="en",
        language_review=None,
        outcome="generated",
        outcome_detail="clean",
        synthetic=False,
        question=None,
        blocks=[
            {
                "block_id": "b00-disclaimer",
                "type": "paragraph",
                "role": "disclaimer",
                "owner": "code",
                "segments": [{"text": "Screening support only."}],
            }
        ],
        evidence=[],
        safety=SafetyBlock(),
        grounding=GroundingCounts(
            sentences_total=0,
            sentences_cited=0,
            sentences_dropped=0,
            citation_validation="not_applicable",
            numbers_checked=0,
            numbers_grounded=0,
            glossary_terms_checked=0,
            glossary_terms_grounded=0,
        ),
        provenance=Provenance(),
    )


# ---------------------------------------------------------------- id shapes


def test_id_patterns_and_request_ids() -> None:
    assert ANSWER_ID_PATTERN.fullmatch("ins_0123456789abcdef")
    assert ANSWER_ID_PATTERN.fullmatch("ans_0123456789abcdef")
    assert not ANSWER_ID_PATTERN.fullmatch("gen_0123456789abcdef")
    assert GENERATION_REQUEST_ID_PATTERN.fullmatch(new_generation_request_id())
    assert GENERATION_REQUEST_ID_PATTERN.fullmatch(new_generation_request_id())
    assert len({new_generation_request_id() for _ in range(50)}) == 50


def test_insight_and_answer_ids_are_deterministic(tmp_path: Path) -> None:
    assert compute_insight_id(_insight(tmp_path)) == compute_insight_id(_insight(tmp_path))
    assert compute_answer_id(_followup(tmp_path)) == compute_answer_id(_followup(tmp_path))
    assert ANSWER_ID_PATTERN.fullmatch(compute_insight_id(_insight(tmp_path)))
    assert ANSWER_ID_PATTERN.fullmatch(compute_answer_id(_followup(tmp_path)))


def test_insight_carries_null_router_and_question(tmp_path: Path) -> None:
    components = _insight(tmp_path)
    assert components.router is None
    assert components.question_id_text is None
    assert components.prompt_set == f"{PROMPT_SET_VERSION}@{PROMPT_SET_SHA256}"
    assert components.ruleset == f"{RULESET_VERSION}@{RULESET_SHA256}"
    assert components.glossary == f"{GLOSSARY_VERSION}@{'ab' * 32}"
    assert components.texts == f"{TEXT_SET_VERSION}@{_texts().sha256}"
    assert components.llm_digest_pinned == LLM_SPECS["qwen2.5:7b-instruct-q4_K_M"].digest


def test_followup_carries_router_and_question(tmp_path: Path) -> None:
    components = _followup(tmp_path)
    assert components.router == f"{ROUTER_VERSION}@{ROUTER_SHA256}"
    assert components.question_id_text == "what does screening mean"


# ------------------------------------------------- per-component sensitivity


_SENSITIVE_FIELDS = (
    "inference_id",
    "index_id",
    "kg_version",
    "qf_version",
    "retriever_version",
    "embedding_model_id",
    "retrieval_signature",
    "language",
    "prompt_set",
    "ruleset",
    "router",
    "glossary",
    "texts",
    "llm_provider",
    "llm_model",
    "llm_digest_pinned",
    "options_hash",
    "generation_version",
    "answer_schema",
    "synthetic",
    "question_id_text",
)


@pytest.mark.parametrize("field", _SENSITIVE_FIELDS)
def test_every_component_changes_id(tmp_path: Path, field: str) -> None:
    base = _followup(tmp_path)
    base_id = compute_answer_id(base)
    current = getattr(base, field)
    if isinstance(current, bool):
        variant = not current
    elif current is None:
        variant = "present"
    else:
        variant = f"{current}-other"
    if field == "language":
        variant = "vi"
    tweaked = dataclasses.replace(base, **{field: variant})
    assert compute_answer_id(tweaked) != base_id, field


def test_all_five_retrieval_components_change_ids(tmp_path: Path) -> None:
    assert tuple(RETRIEVAL_COMPONENTS) == (
        "index_id",
        "kg_version",
        "qf_version",
        "retriever_version",
        "embedding_model_id",
    )
    base_id = compute_answer_id(_followup(tmp_path))
    for field in RETRIEVAL_COMPONENTS:
        tweaked = _followup(tmp_path, index_identity=_index_identity(**{field: f"{field}-bump"}))
        assert compute_answer_id(tweaked) != base_id, field


@pytest.mark.parametrize("kind", ["insight", "followup"])
def test_retriever_or_formulation_bump_changes_ids(tmp_path: Path, kind: str) -> None:
    base = _insight(tmp_path) if kind == "insight" else _followup(tmp_path)
    compute = compute_insight_id if kind == "insight" else compute_answer_id
    base_id = compute(base)
    maker = _insight if kind == "insight" else _followup
    bumped_retriever = maker(tmp_path, index_identity=_index_identity(retriever_version="retriever-2.0.0"))
    assert compute(bumped_retriever) != base_id
    bumped_qf = maker(
        tmp_path,
        index_identity=_index_identity(
            qf_version="qf-2.0.0",
            retrieval_signature="qf-2.0.0|retriever-1.0.0|tpl:dddddddddddd|cfg:eeeeeeeeeeee",
        ),
    )
    assert compute(bumped_qf) != base_id


@pytest.mark.parametrize(
    "override",
    [
        {"num_ctx": 16384},
        {"num_thread": 8},
        {"keep_alive": "5m"},
        {"max_repairs_report": 1},
        {"num_predict_report": 500},
        {"provider": "fake"},
        {"model": "qwen2.5:7b-instruct-q4_K_M"},
    ],
)
def test_settings_changes_change_ids(tmp_path: Path, override: dict[str, Any]) -> None:
    base_id = compute_insight_id(_insight(tmp_path))
    if override == {"model": "qwen2.5:7b-instruct-q4_K_M"}:
        # Same model string is a no-op; the digest twin proves the pin is read.
        assert compute_insight_id(_insight(tmp_path)) == base_id
        return
    tweaked = _insight(tmp_path, settings=_settings(tmp_path, **override))
    assert compute_insight_id(tweaked) != base_id, override


def test_options_hash_is_stable_and_kind_specific(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    assert options_hash("insight", settings) == options_hash("insight", settings)
    assert options_hash("insight", settings) != options_hash("followup", settings)


# ------------------------------------------------------- router-terminal ids


def _terminal(tmp_path: Path, **overrides: Any) -> IdentityComponents:
    kwargs: dict[str, Any] = {
        "inference_id": INF_ID,
        "language": "en",
        "synthetic": False,
        "texts": _texts(),
        "question_id_text": "can you prescribe a dose",
        "router_terminal": True,
    }
    kwargs.update(overrides)
    return components_for("followup", **kwargs)


def test_terminal_ids_need_no_index_or_llm(tmp_path: Path) -> None:
    components = _terminal(tmp_path)
    assert components.index_id is None
    assert components.kg_version is None
    assert components.qf_version is None
    assert components.retriever_version is None
    assert components.embedding_model_id is None
    assert components.retrieval_signature is None
    assert components.prompt_set is None
    assert components.ruleset is None
    assert components.glossary is None
    assert components.llm_provider is None
    assert components.llm_model is None
    assert components.llm_digest_pinned is None
    assert components.options_hash is None
    assert components.router == f"{ROUTER_VERSION}@{ROUTER_SHA256}"
    assert components.texts == f"{TEXT_SET_VERSION}@{_texts().sha256}"
    assert ANSWER_ID_PATTERN.fullmatch(compute_answer_id(components))


def test_terminal_ids_ignore_index_and_settings(tmp_path: Path) -> None:
    plain = compute_answer_id(_terminal(tmp_path))
    with_extras = compute_answer_id(
        _terminal(
            tmp_path,
            index_identity=_index_identity(),
            settings=_settings(tmp_path, num_ctx=16384),
            glossary=_glossary(),
        )
    )
    assert plain == with_extras


def test_terminal_ids_vary_by_question_language_synthetic(tmp_path: Path) -> None:
    base = compute_answer_id(_terminal(tmp_path))
    assert compute_answer_id(_terminal(tmp_path, question_id_text="another question")) != base
    assert compute_answer_id(_terminal(tmp_path, language="vi")) != base
    assert compute_answer_id(_terminal(tmp_path, synthetic=True)) != base


# ------------------------------------------------------------------- errors


def test_components_for_rejects_bad_inputs(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        components_for(
            "summary",  # type: ignore[arg-type]
            inference_id=INF_ID,
            language="en",
            synthetic=False,
            texts=_texts(),
        )
    with pytest.raises(ValueError):
        _insight(tmp_path, language="fr")
    with pytest.raises(ValueError):
        _insight(tmp_path, inference_id="not-an-inference-id")
    with pytest.raises(ValueError):
        _insight(tmp_path, question_id_text="insights carry no question")
    with pytest.raises(ValueError):
        _followup(tmp_path, question_id_text=None)
    with pytest.raises(ValueError):
        _insight(tmp_path, index_identity=None)
    with pytest.raises(ValueError):
        _insight(tmp_path, settings=None)
    with pytest.raises(ValueError):
        _insight(tmp_path, glossary=None)
    with pytest.raises(ValueError):
        _insight(tmp_path, index_identity={"index_id": "idx_0000000000000000"})
    with pytest.raises(ValueError):
        _terminal(tmp_path, question_id_text="")
    with pytest.raises(ValueError):
        components_for(
            "insight",
            inference_id=INF_ID,
            language="en",
            synthetic=False,
            texts=_texts(),
            question_id_text="x",
            router_terminal=True,
        )
    with pytest.raises(ValueError):
        compute_insight_id(_followup(tmp_path))
    with pytest.raises(ValueError):
        compute_answer_id(_insight(tmp_path))


# ------------------------------------------------------------------ versions


def test_generation_versions_locked() -> None:
    assert GENERATION_VERSIONS == {
        "generation": "gen-1.0.1",
        "prompts": "prompts-1.1.0",
        "ruleset": "rules_v1",
        "router": "router-1.0.0",
        "glossary": "gloss_v1",
        "texts": "safety_texts.v1",
        "answer_schema": "answer/1.0",
        "grounded_input": "grounded_input/1",
    }


def test_version_fingerprints_key_set_and_form() -> None:
    fingerprints = version_fingerprints()
    assert set(fingerprints) == set(FINGERPRINTED_NAMES) == {
        "ruleset",
        "router",
        "prompts",
        "texts",
        "glossary",
    }
    assert fingerprints["ruleset"] == f"{RULESET_VERSION}@{RULESET_SHA256[:12]}"
    assert fingerprints["router"] == f"{ROUTER_VERSION}@{ROUTER_SHA256[:12]}"
    assert fingerprints["prompts"] == f"{PROMPT_SET_VERSION}@{PROMPT_SET_SHA256[:12]}"
    assert fingerprints["texts"] == f"{TEXT_SET_VERSION}@{load_text_set().sha256[:12]}"
    expected_glossary = load_glossary(default_knowledge_dir()).sha256[:12]
    assert fingerprints["glossary"] == f"{GLOSSARY_VERSION}@{expected_glossary}"
    for name, value in fingerprints.items():
        version, _, short = value.partition("@")
        assert version == GENERATION_VERSIONS[name]
        assert len(short) == 12 and all(c in "0123456789abcdef" for c in short), name
    assert version_fingerprints() is fingerprints


# --------------------------------------------------------------------- cache


def test_cache_protocol_shape() -> None:
    assert isinstance(MemoryAnswerCache(), AnswerCache)


def test_cache_hit_on_exact_match_only(tmp_path: Path, caplog: Any) -> None:
    cache = MemoryAnswerCache()
    components = _insight(tmp_path)
    answer_id = compute_insight_id(components)
    answer = _contract(answer_id)
    packs = [{"input": {"intent": "summary"}}]
    cache.put(answer_id, components, answer, packs, evidence_sha256="f" * 64)
    assert len(cache) == 1
    assert cache.get(answer_id, components) is answer
    assert cache.get("ins_ffffffffffffffff", components) is None
    other = dataclasses.replace(components, language="vi")
    with caplog.at_level(logging.INFO, logger="wsi_ai.generation.cache"):
        assert cache.get(answer_id, other) is None
    assert "cache_identity_mismatch" in caplog.text


def test_cache_put_requires_evidence_sha(tmp_path: Path) -> None:
    cache = MemoryAnswerCache()
    components = _followup(tmp_path)
    with pytest.raises(ValueError):
        cache.put(compute_answer_id(components), components, _contract(), [], evidence_sha256="")
