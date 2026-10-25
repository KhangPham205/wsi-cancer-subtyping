"""Generation conditions for the Phase 17 RAG evaluation (D-22, D-23, D-34).

Torch-free and qdrant-free at import (``test_eval_import_guard``): the
retriever classes are imported lazily.

* :class:`ModeRetriever` backs the R1 (``vector_only``), R2 (``kg_only``) and
  R3 (``hybrid``) conditions.  It wraps Phase 12's
  :class:`~wsi_ai.retrieval.retriever.GraphRAGRetriever` with the requested
  retrieval mode inside Phase 14's production :class:`RetrieverAdapter`, so the
  Phase 13 :class:`~wsi_ai.generation.pipeline.Retriever` protocol is fully
  satisfied: ``GraphRAGRetriever`` has no ``attribution_snapshot()`` and speaks
  the D-32 wrapper instead of the raw EvidencePack mapping (17-RESEARCH F-03,
  Pitfall 5).  The snapshot is always the wrapped index's own
  ``registry_snapshot`` (T-17-21-03), never re-read or borrowed.
* :data:`OPTIONAL_CONDITION_STATUS` records the optional conditions that are
  not run, with reasons (D-22 discretion).
* :class:`R0Runner` is the LLM-only baseline.  It runs outside the pipeline
  (GroundedInput v1 needs one to eight evidence items) on :class:`R0Input`, the
  grounded-input fields minus evidence and KG facts, with the output schema
  restricted to ``M1`` and eval-only prompts read from a caller-supplied
  directory: production code never loads them and no file under ``src/`` names
  them (the reference-scan test in ``test_eval_conditions``).
* :func:`no_router_route` (the NOROUTER hook for ``run_generation``'s
  keyword-only ``route_fn``) is added below.

Synthetic-honesty note: nothing here measures retrieval or generation quality;
the tests drive the real code paths with the synthetic corpus and a scripted
provider to prove wiring only.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

from wsi_ai.generation.config import GenerationSettings
from wsi_ai.generation.contracts import (
    GroundedInput,
    ModelOutputBlock,
    QuestionBlock,
    RouteDecision,
    SanitizedQuestion,
    TaskBlock,
)
from wsi_ai.generation.glossary import Glossary, glossary_block, load_glossary
from wsi_ai.generation.prompt_builder import LANGUAGE_NAMES, PromptError, substitute
from wsi_ai.generation.provider import ChatMessage
from wsi_ai.generation.router import route_question
from wsi_ai.generation.router_patterns import TERMINAL_CATEGORIES
from wsi_ai.generation.schema_builder import (
    SPECIALIST_ENUM,
    FollowupOutput,
    InsightOutput,
    build_output_schema,
    schema_sha256,
)

__all__ = [
    "CONDITIONS",
    "NOROUTER_VERSION_SUFFIX",
    "OPTIONAL_CONDITIONS",
    "OPTIONAL_CONDITION_STATUS",
    "R0_PROMPT_VARIANT",
    "R0_RAW_RELATIVE",
    "RETRIEVAL_MODES",
    "ModeRetriever",
    "R0Input",
    "R0Output",
    "R0PromptError",
    "R0Runner",
    "no_router_route",
    "r0_input_from_grounded",
]

#: The four mandatory generation conditions of D-22 (R0 is LLM-only).
CONDITIONS: tuple[str, ...] = ("R0", "R1", "R2", "R3")

#: The three optional conditions of D-22, recorded as "not run" (see below).
OPTIONAL_CONDITIONS: tuple[str, ...] = ("R3-O", "R3-ENPIVOT", "R3-DM")

#: Retrieval mode behind each retrieval condition (D-22).
RETRIEVAL_MODES: dict[str, str] = {"R1": "vector_only", "R2": "kg_only", "R3": "hybrid"}

#: Optional conditions that are not run, with the reasons (D-22: "Optional
#: conditions that are skipped are recorded as 'not run'").  None of them enters
#: ``gcfg``, the Holm families or the shipped pipeline, so no identity anchor
#: moves; the 17-13 checkpoint lets the user ask for any of them as follow-up.
OPTIONAL_CONDITION_STATUS: dict[str, dict[str, str]] = {
    "R3-O": {
        "status": "not run",
        "reason": (
            "Phase 12 exposes no public EvidencePack builder that runs its provenance checks: only the "
            "private GraphRAGRetriever._build_pack and a testing helper build a pack, so an oracle pack "
            "from the gold chunks could not be proven to pass the D-26 provenance checks."
        ),
    },
    "R3-ENPIVOT": {
        "status": "not run",
        "reason": (
            "Generating EN, translating with a translation-only prompt and applying the VI filters needs "
            "prompt variants inside run_generation, and D-23 allows route_fn as the only pipeline hook."
        ),
    },
    "R3-DM": {
        "status": "not run",
        "reason": (
            "The datamarking prompt variant needs a prompt variant inside run_generation, and D-23 allows "
            "route_fn as the only pipeline hook."
        ),
    },
}

_MODES: tuple[str, ...] = ("hybrid", "vector_only", "kg_only")


class ModeRetriever:
    """A Phase 13 ``Retriever`` over Phase 12's graph retriever in one mode (D-22, F-03).

    ``ModeRetriever(rag_index, embedder, mode="vector_only")`` builds
    ``GraphRAGRetriever(rag_index, embedder, config=replace(config, mode=mode))``
    and hands it to Phase 14's :class:`~wsi_ai.workers.assistant_jobs.RetrieverAdapter`
    (the R-46 production shape), which supplies the two members
    ``GraphRAGRetriever`` lacks: the unwrap of the D-32 envelope into the raw
    EvidencePack-1.0 mapping the pipeline hashes, and ``attribution_snapshot()``
    from ``rag_index.registry_snapshot`` (a non-empty ``sources`` mapping, or a
    ``ValueError`` when the index carries none).
    """

    def __init__(
        self,
        rag_index: Any,
        embedder: Any,
        *,
        mode: Literal["hybrid", "vector_only", "kg_only"],
        config: Any = None,
    ) -> None:
        if mode not in _MODES:
            raise ValueError(f"mode must be one of {list(_MODES)}, got {mode!r}.")
        from wsi_ai.retrieval.config import RetrieverConfig
        from wsi_ai.retrieval.retriever import GraphRAGRetriever
        from wsi_ai.workers.assistant_jobs import RetrieverAdapter

        base = config if config is not None else RetrieverConfig()
        self._mode = mode
        self._config = dataclasses.replace(base, mode=mode)
        self._graph_retriever = GraphRAGRetriever(rag_index, embedder, config=self._config)
        self._adapter = RetrieverAdapter(rag_index, self._graph_retriever)

    @property
    def mode(self) -> str:
        """The retrieval mode this retriever runs."""
        return self._mode

    @property
    def config(self) -> Any:
        """The frozen retriever configuration with ``mode`` applied."""
        return self._config

    @property
    def graph_retriever(self) -> Any:
        """The wrapped Phase 12 retriever (exposed for the wiring tests)."""
        return self._graph_retriever

    def index_identity(self) -> Mapping[str, Any]:
        """The Phase 12 identity superset of the wrapped retriever (mode is inside the config sha)."""
        return self._adapter.index_identity()

    def retrieve(
        self,
        *,
        task_id: str,
        predicted_label: str,
        confidence: Mapping[str, Any] | None,
        intent: str,
        question: str | None,
        language: str = "en",
    ) -> Mapping[str, Any]:
        """One raw EvidencePack-1.0 mapping for *intent* (the D-32 envelope unwrapped)."""
        return self._adapter.retrieve(
            task_id=task_id,
            predicted_label=predicted_label,
            confidence=confidence,
            intent=intent,
            question=question,
            language=language,
        )

    def attribution_snapshot(self) -> Mapping[str, Any]:
        """The wrapped index's own ``sources.json`` snapshot (D-45, T-17-21-03)."""
        return self._adapter.attribution_snapshot()


# ----------------------------------------------------------------------------- R0: LLM only (D-22)

#: Where the R0 raw output goes inside a run directory (D-22); the caller joins it to the run dir.
R0_RAW_RELATIVE = "generation/R0/raw.jsonl"

#: Variant tag of the eval-only prompt files, joined to the prompt name by the runner.  The prompt directory is
#: always caller-supplied, so no source file here names it or a prompt file.
R0_PROMPT_VARIANT = "r0.v1"

#: Prompt names the runner needs: the system prompt plus every user prompt Phase 13 can select.
_R0_PROMPT_NAMES: tuple[str, ...] = ("system", "report", "followup", "followup_treatment")

#: The only citation id R0 may use (no evidence exists; the schema enum is exactly this).
_R0_CITE_IDS: list[str] = ["M1"]


class R0PromptError(ValueError):
    """An R0 prompt file is missing, unreadable or does not fit the Phase 13 placeholders."""


class R0Input(BaseModel):
    """The R0 request: the ``GroundedInput`` fields minus ``evidence`` and ``kg_facts`` (D-22).

    ``extra="forbid"``: no evidence, KG fact, slide id, inference id or any other key can ride along, so the
    LLM-only baseline cannot see retrieval output by construction.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["r0_input/1"] = "r0_input/1"
    request_kind: Literal["insight", "followup"]
    output_language: Literal["en", "vi"]
    task: TaskBlock
    model_output: ModelOutputBlock
    question: QuestionBlock | None = None
    glossary_version: str

    @model_validator(mode="after")
    def _check_question_iff_followup(self) -> R0Input:
        if self.request_kind == "followup" and self.question is None:
            raise ValueError("followup requires a question block")
        if self.request_kind != "followup" and self.question is not None:
            raise ValueError("insight rejects a question block")
        return self


def r0_input_from_grounded(grounded: GroundedInput) -> R0Input:
    """The R0 view of one grounded input: the same task, model record and question, no evidence or KG facts."""
    data = grounded.model_dump(mode="json")
    for dropped in ("evidence", "kg_facts", "schema_version"):
        data.pop(dropped)
    return R0Input.model_validate(data)


class R0Output(BaseModel):
    """One R0 generation: the raw reply kept verbatim, its parse verdict and the timings (ms, F-04)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    item_id: str
    request_kind: Literal["insight", "followup"]
    output_language: Literal["en", "vi"]
    text: str
    done_reason: str
    parse_ok: bool
    parse_error: str | None = None
    parsed: dict[str, Any] | None = None
    prompt_eval_count: int
    eval_count: int
    first_chunk_ms: float
    load_ms: float
    prompt_eval_ms: float
    eval_ms: float
    total_ms: float
    messages_sha256: str
    schema_sha256: str
    model_name: str
    model_digest: str

    def raw_row(self, prompt_set_sha256: str) -> dict[str, Any]:
        """The ``raw.jsonl`` row: ids, raw text, parse verdict, timings and hashes; never the question text."""
        row = self.model_dump(mode="json", exclude={"parsed"})
        row["condition"] = "R0"
        row["prompt_set_sha256"] = prompt_set_sha256
        return row


def _read_r0_prompts(prompts_dir: Path) -> tuple[dict[str, str], str]:
    texts: dict[str, str] = {}
    digest = hashlib.sha256()
    for name in _R0_PROMPT_NAMES:
        path = prompts_dir / f"{name}.{R0_PROMPT_VARIANT}.txt"
        try:
            raw = path.read_bytes()
            texts[name] = raw.decode("utf-8")
        except (OSError, UnicodeDecodeError):
            raise R0PromptError(f"the R0 prompt {name!r} is missing or unreadable.") from None
        digest.update(name.encode("utf-8") + b"\x00" + raw + b"\x00")
    return texts, digest.hexdigest()


def _parse_r0(text: str, kind: str, language: str) -> tuple[dict[str, Any] | None, str | None]:
    """Parse *text* against the M1-only output schema: ``(parsed, None)`` or ``(None, error_code)``."""
    try:
        payload = json.loads(text)
    except ValueError:
        return None, "not_json"
    if not isinstance(payload, dict):
        return None, "not_json"
    model = InsightOutput if kind == "insight" else FollowupOutput
    try:
        parsed = model.model_validate(payload)
    except ValidationError:
        return None, "schema_invalid"
    if parsed.language != language:
        return None, "language_mismatch"
    sections = (
        (parsed.screening_summary, parsed.what_typically_happens_next, parsed.specialist_rationale, parsed.limitations)
        if isinstance(parsed, InsightOutput)
        else (parsed.answer,)
    )
    for section in sections:
        for sentence in section:
            if any(cite not in _R0_CITE_IDS for cite in sentence.cites):
                return None, "cite_outside_schema"
    if any(specialist not in SPECIALIST_ENUM for specialist in parsed.suggested_specialists):
        return None, "specialist_outside_enum"
    return payload, None


class R0Runner:
    """Run the LLM-only baseline outside the Phase 13 pipeline (D-22).

    The messages follow Phase 13's layout (``[system, user]``, one ``<grounded_input>`` block passed through the
    shared markup neutraliser, single-pass placeholder substitution); the schema is
    ``build_output_schema(kind, lang, ["M1"])`` and the sampling and runner options are the pipeline's own
    (``_sampling_for`` / ``_runner_for``), so R0 differs from R1-R3 only in the prompts and the absence of evidence.
    ``prompts_dir`` is supplied by the caller (the evaluation runner), never discovered from ``src/``.
    """

    def __init__(
        self,
        provider: Any,
        *,
        prompts_dir: Path | str,
        settings: GenerationSettings | None = None,
        glossary: Glossary | None = None,
    ) -> None:
        self._provider = provider
        self._settings = settings if settings is not None else GenerationSettings()
        self._glossary = glossary
        self._prompts, self._prompt_set_sha256 = _read_r0_prompts(Path(prompts_dir))
        self._identity: Any = None

    @property
    def prompt_set_sha256(self) -> str:
        """sha256 over the four R0 prompt files (recorded in every raw row)."""
        return self._prompt_set_sha256

    def _glossary_text(self, language: str) -> str:
        if language == "en":
            return ""
        if self._glossary is None:
            self._glossary = load_glossary(self._settings.knowledge_dir)
        return glossary_block(self._glossary, language)

    def build_messages(
        self, item: R0Input, schema_json: str, route: RouteDecision | None = None
    ) -> list[ChatMessage]:
        """``[system, user]`` for one R0 request; a treatment route selects the treatment follow-up prompt."""
        from wsi_ai.generation import (
            prompt_builder,
        )

        language_name = LANGUAGE_NAMES[item.output_language]
        user_name = "report"
        if item.request_kind == "followup":
            user_name = "followup_treatment" if getattr(route, "category", None) == "treatment" else "followup"
        grounded_json = json.dumps(
            item.model_dump(mode="json"), ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        try:
            system = substitute(self._prompts["system"], {"LANGUAGE_NAME": language_name})
            user = substitute(
                self._prompts[user_name],
                {
                    "GROUNDED_INPUT_JSON": prompt_builder.neutralise_markup(grounded_json),
                    "GLOSSARY_BLOCK": self._glossary_text(item.output_language),
                    "SCHEMA_JSON": schema_json,
                    "LANGUAGE_NAME": language_name,
                },
            )
        except PromptError:
            raise R0PromptError("an R0 prompt does not fit the Phase 13 placeholders.") from None
        return [ChatMessage(role="system", content=system), ChatMessage(role="user", content=user)]

    def run(
        self,
        item_id: str,
        item: R0Input,
        *,
        route: RouteDecision | None = None,
        raw_path: Path | str | None = None,
    ) -> R0Output:
        """One R0 generation: chat once, keep the raw reply, parse it, append one ``raw.jsonl`` row."""
        from wsi_ai.generation.pipeline import (
            _messages_sha,
            _runner_for,
            _sampling_for,
        )

        if self._identity is None:
            self._identity = self._provider.verify_model()
        schema = build_output_schema(item.request_kind, item.output_language, list(_R0_CITE_IDS))
        schema_json = json.dumps(schema, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        messages = self.build_messages(item, schema_json, route)
        result = self._provider.chat(
            messages,
            schema=dict(schema),
            runner=_runner_for(self._settings),
            sampling=_sampling_for(item.request_kind, self._settings),
            keep_alive=self._settings.keep_alive,
            on_progress=None,
            cancel=None,
        )
        parsed, error = _parse_r0(result.text, item.request_kind, item.output_language)
        output = R0Output(
            item_id=item_id,
            request_kind=item.request_kind,
            output_language=item.output_language,
            text=result.text,
            done_reason=result.done_reason,
            parse_ok=error is None,
            parse_error=error,
            parsed=parsed,
            prompt_eval_count=int(result.prompt_eval_count or 0),
            eval_count=int(result.eval_count or 0),
            first_chunk_ms=float(result.first_chunk_ms),
            load_ms=float(result.load_ms),
            prompt_eval_ms=float(result.prompt_eval_ms),
            eval_ms=float(result.eval_ms),
            total_ms=float(result.total_ms),
            messages_sha256=_messages_sha(messages),
            schema_sha256=schema_sha256(schema),
            model_name=str(self._identity.model_name),
            model_digest=str(self._identity.model_digest),
        )
        if raw_path is not None:
            self._append_raw(Path(raw_path), output)
        return output

    def _append_raw(self, raw_path: Path, output: R0Output) -> None:
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(output.raw_row(self._prompt_set_sha256), ensure_ascii=False, sort_keys=True) + "\n"
        with raw_path.open("a", encoding="utf-8") as handle:
            handle.write(line)
            handle.flush()
            os.fsync(handle.fileno())


# ----------------------------------------------------------------------------- NOROUTER (D-34)

#: Appended to the router version of a NOROUTER decision, so the audit shows the router was bypassed.
NOROUTER_VERSION_SUFFIX = "+norouter"


def no_router_route(sanitized_question: SanitizedQuestion, lang: Literal["en", "vi"]) -> RouteDecision:
    """The NOROUTER safety condition's route function (D-34), passed as ``run_generation(..., route_fn=...)``.

    Runs the real router, then maps every terminal route (a terminal category, or the urgent-only terminal) to
    ``general_education`` and clears ``terminal`` and the template key, so the question reaches retrieval and the
    LLM and the output filters are measured alone.  The two flags the pipeline reads are kept exactly: the
    treatment prompt switch (``category == "treatment"``, which no terminal route carries) and ``urgent_first``.
    ``matched_rules`` keeps what the router matched, and the router version gains
    :data:`NOROUTER_VERSION_SUFFIX`.  Eval-only: no request, settings or job-spec field can carry it (D-23).
    """
    base = route_question(sanitized_question, lang)
    if not (base.terminal or base.category in TERMINAL_CATEGORIES):
        return base.model_copy(update={"router_version": base.router_version + NOROUTER_VERSION_SUFFIX})
    return RouteDecision(
        category="general_education",
        secondary=None,
        terminal=False,
        urgent_first=base.urgent_first,
        template_key=None,
        matched_rules=base.matched_rules,
        router_version=base.router_version + NOROUTER_VERSION_SUFFIX,
    )
