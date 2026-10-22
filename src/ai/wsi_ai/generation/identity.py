"""Deterministic generation identities (D-50, GEN-04).

``ins_``/``ans_`` ids hash the full component set through the single
hashing discipline (:func:`wsi_ai.evidence_io.canonical_json_bytes`), so a
cached answer is reused only when every versioned input matches: the five
retrieval components from the retriever identity, the version-at-sha
``ruleset``/``router``/``prompt_set``/``glossary``/``texts`` pins, the pinned
LLM digest, the runner/sampling options hash, the generation and schema
versions, the synthetic flag, and — for follow-ups — the question marker.
A retriever or query-formulation bump therefore changes ``ins_``/``ans_``
(GEN-04, R-17).

Router-terminal ``ans_`` ids use the reduced set only (no index, no LLM),
so the API process can serve safety templates with zero retrieval and
zero provider calls.  Insights carry null ``router`` and null
``question_id_text``.

Only stdlib plus the D-02 allowlisted leaf modules; importing this module
must not import torch, and it never imports ``wsi_ai.retrieval``.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import asdict, dataclass
from typing import Any, Literal, Mapping

from wsi_ai.evidence_io import canonical_json_bytes, sha256_hex
from wsi_ai.generation.config import GenerationSettings
from wsi_ai.generation.glossary import GLOSSARY_VERSION
from wsi_ai.generation.llm_specs import LLM_SPECS
from wsi_ai.generation.prompt_builder import PROMPT_SET_SHA256, PROMPT_SET_VERSION
from wsi_ai.generation.provider import RunnerOptions, SamplingOptions
from wsi_ai.generation.router import ROUTER_VERSION
from wsi_ai.generation.safety.ruleset import RULESET_SHA256, RULESET_VERSION, ROUTER_SHA256
from wsi_ai.generation.safety_texts import TEXT_SET_VERSION, TextSet
from wsi_ai.generation.versions import GENERATION_VERSIONS
from wsi_ai.inference.results import INFERENCE_ID_PATTERN

__all__ = [
    "ANSWER_ID_PATTERN",
    "GENERATION_REQUEST_ID_PATTERN",
    "IDENTITY_KINDS",
    "RETRIEVAL_COMPONENTS",
    "IdentityComponents",
    "components_for",
    "compute_answer_id",
    "compute_insight_id",
    "new_generation_request_id",
    "options_hash",
]

#: Answer id shape: ``ins_``/``ans_`` + 16 hex (D-50).
ANSWER_ID_PATTERN = re.compile(r"^(ins|ans)_[0-9a-f]{16}$")

#: Request id shape: ``gen_`` + 16 hex (the ``job_store.py:176`` style).
GENERATION_REQUEST_ID_PATTERN = re.compile(r"^gen_[0-9a-f]{16}$")

#: The two identity kinds.
IDENTITY_KINDS: tuple[str, ...] = ("insight", "followup")

#: The five retrieval components folded into ``ins_``/``ans_`` (D-50): every
#: key comes from the retriever's ``index_identity()`` superset (Phase 12
#: D-32).  ``retrieval_signature`` rides alongside as the derived formulation
#: fingerprint, so a retriever or query-formulation bump changes the id even
#: when the five version components alone would not.
RETRIEVAL_COMPONENTS: tuple[str, ...] = (
    "index_id",
    "kg_version",
    "qf_version",
    "retriever_version",
    "embedding_model_id",
)


@dataclass(frozen=True)
class IdentityComponents:
    """Everything one cached answer depends on (D-50).

    Versioned components take the form ``version@sha256`` (full hashes, so
    replay and the audit can compare byte for byte).  ``router`` and
    ``question_id_text`` are null for an insight; every retrieval, prompt,
    LLM and options field is null for a router-terminal answer (the reduced
    set of D-50).
    """

    kind: str
    inference_id: str
    index_id: str | None
    kg_version: str | None
    qf_version: str | None
    retriever_version: str | None
    embedding_model_id: str | None
    retrieval_signature: str | None
    language: str
    prompt_set: str | None
    ruleset: str | None
    router: str | None
    glossary: str | None
    texts: str
    llm_provider: str | None
    llm_model: str | None
    llm_digest_pinned: str | None
    options_hash: str | None
    generation_version: str
    answer_schema: str
    synthetic: bool
    question_id_text: str | None

    def to_dict(self) -> dict[str, Any]:
        """Field-ordered mapping; the single hashing input via canonical bytes."""
        return asdict(self)


def options_hash(kind: str, settings: GenerationSettings) -> str:
    """sha256 over runner + sampling + keep-alive + max repairs (D-50).

    The per-kind budget picks the matching ``num_predict``/``max_repairs``
    pair, so an insight and a follow-up built from the same settings hash
    their own LLM call shape (``kind`` itself is also a component).
    """
    if kind == "insight":
        num_predict = settings.num_predict_report
        max_repairs = settings.max_repairs_report
    elif kind == "followup":
        num_predict = settings.num_predict_followup
        max_repairs = settings.max_repairs_followup
    else:
        raise ValueError(f"kind must be 'insight' or 'followup', got {kind!r}.")
    runner = RunnerOptions(
        num_ctx=settings.num_ctx,
        num_batch=512,
        num_thread=settings.num_thread,
    )
    sampling = SamplingOptions(
        num_predict=num_predict,
        temperature=0.0,
        seed=42,
        top_k=20,
        top_p=0.8,
        repeat_penalty=1.0,
    )
    payload = {
        "runner": {"num_batch": runner.num_batch, "num_ctx": runner.num_ctx, "num_thread": runner.num_thread},
        "sampling": {
            "num_predict": sampling.num_predict,
            "repeat_penalty": sampling.repeat_penalty,
            "seed": sampling.seed,
            "temperature": sampling.temperature,
            "top_k": sampling.top_k,
            "top_p": sampling.top_p,
        },
        "keep_alive": settings.keep_alive,
        "max_repairs": max_repairs,
    }
    return sha256_hex(canonical_json_bytes(payload))


def _versioned(version: str, sha: str) -> str:
    return f"{version}@{sha}"


def components_for(
    kind: Literal["insight", "followup"],
    *,
    inference_id: str,
    index_identity: Mapping[str, Any] | None = None,
    language: Literal["en", "vi"],
    synthetic: bool,
    settings: GenerationSettings | None = None,
    texts: TextSet,
    glossary: Any | None = None,
    question_id_text: str | None = None,
    router_terminal: bool = False,
) -> IdentityComponents:
    """Build the identity components for one request (D-50).

    Non-terminal answers hash the full set: *index_identity* (the
    retriever's superset — the five :data:`RETRIEVAL_COMPONENTS` plus
    ``retrieval_signature``), *settings* (provider, model, pinned digest,
    options), *texts* and *glossary*.  A router-terminal answer hashes only
    ``{kind, inference_id, language, question_id_text, router, texts,
    generation_version, synthetic}`` — *index_identity* and *settings* are
    accepted but ignored, so terminal ids need no index or LLM.
    """
    if kind not in IDENTITY_KINDS:
        raise ValueError(f"kind must be 'insight' or 'followup', got {kind!r}.")
    if language not in ("en", "vi"):
        raise ValueError(f"language must be 'en' or 'vi', got {language!r}.")
    if not isinstance(inference_id, str) or INFERENCE_ID_PATTERN.fullmatch(inference_id) is None:
        raise ValueError(f"inference_id must match {INFERENCE_ID_PATTERN.pattern!r}.")
    if not isinstance(synthetic, bool):
        raise ValueError("synthetic must be a bool.")
    texts_component = _versioned(TEXT_SET_VERSION, texts.sha256)
    generation_version = GENERATION_VERSIONS["generation"]
    answer_schema = GENERATION_VERSIONS["answer_schema"]

    if router_terminal:
        if kind != "followup":
            raise ValueError("router-terminal identities are follow-up answers (kind='followup').")
        if not question_id_text:
            raise ValueError("router-terminal identities need a question_id_text.")
        return IdentityComponents(
            kind=kind,
            inference_id=inference_id,
            index_id=None,
            kg_version=None,
            qf_version=None,
            retriever_version=None,
            embedding_model_id=None,
            retrieval_signature=None,
            language=language,
            prompt_set=None,
            ruleset=None,
            router=_versioned(ROUTER_VERSION, ROUTER_SHA256),
            glossary=None,
            texts=texts_component,
            llm_provider=None,
            llm_model=None,
            llm_digest_pinned=None,
            options_hash=None,
            generation_version=generation_version,
            answer_schema=answer_schema,
            synthetic=synthetic,
            question_id_text=question_id_text,
        )

    if kind == "insight":
        if question_id_text is not None:
            raise ValueError("insights carry no question (question_id_text must be None).")
    elif not question_id_text:
        raise ValueError("follow-up identities need a question_id_text.")
    if index_identity is None:
        raise ValueError("non-terminal identities need the retriever index_identity.")
    missing = [key for key in (*RETRIEVAL_COMPONENTS, "retrieval_signature") if not index_identity.get(key)]
    if missing:
        raise ValueError(f"index_identity is missing retrieval components: {missing}.")
    if settings is None:
        raise ValueError("non-terminal identities need the generation settings.")
    if glossary is None:
        raise ValueError("non-terminal identities need the glossary.")
    try:
        digest = LLM_SPECS[settings.model].digest
    except KeyError:
        raise ValueError(f"Unknown model {settings.model!r}; not a registered LLM spec.") from None
    glossary_sha = glossary.sha256 if not isinstance(glossary, Mapping) else glossary.get("sha256")
    if not glossary_sha:
        raise ValueError("glossary carries no sha256.")
    return IdentityComponents(
        kind=kind,
        inference_id=inference_id,
        index_id=str(index_identity["index_id"]),
        kg_version=str(index_identity["kg_version"]),
        qf_version=str(index_identity["qf_version"]),
        retriever_version=str(index_identity["retriever_version"]),
        embedding_model_id=str(index_identity["embedding_model_id"]),
        retrieval_signature=str(index_identity["retrieval_signature"]),
        language=language,
        prompt_set=_versioned(PROMPT_SET_VERSION, PROMPT_SET_SHA256),
        ruleset=_versioned(RULESET_VERSION, RULESET_SHA256),
        router=None if kind == "insight" else _versioned(ROUTER_VERSION, ROUTER_SHA256),
        glossary=_versioned(GLOSSARY_VERSION, str(glossary_sha)),
        texts=texts_component,
        llm_provider=settings.provider,
        llm_model=settings.model,
        llm_digest_pinned=digest,
        options_hash=options_hash(kind, settings),
        generation_version=generation_version,
        answer_schema=answer_schema,
        synthetic=synthetic,
        question_id_text=question_id_text,
    )


def compute_insight_id(components: IdentityComponents) -> str:
    """``ins_`` + sha256(canonical components JSON)[:16] (D-50)."""
    if components.kind != "insight":
        raise ValueError(f"insight ids need kind='insight', got {components.kind!r}.")
    return "ins_" + sha256_hex(canonical_json_bytes(components.to_dict()))[:16]


def compute_answer_id(components: IdentityComponents) -> str:
    """``ans_`` + sha256(canonical components JSON)[:16] (D-50)."""
    if components.kind != "followup":
        raise ValueError(f"answer ids need kind='followup', got {components.kind!r}.")
    return "ans_" + sha256_hex(canonical_json_bytes(components.to_dict()))[:16]


def new_generation_request_id() -> str:
    """``gen_`` + 16 random hex (the ``job_store.py:176`` style, D-50)."""
    return "gen_" + uuid.uuid4().hex[:16]
