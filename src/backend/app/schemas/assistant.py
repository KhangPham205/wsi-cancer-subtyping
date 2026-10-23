"""Pydantic schemas for the assistant API (Phase 10 safety texts; Phase 14 extends this module).

Every model forbids extras (``ConfigDict(extra="forbid")``). ``answer`` is
Phase 13's ``AnswerContract`` served unchanged; ``stage`` and ``tokens_out``
come from the job record. Field names follow Phase 15 D-04 and satisfy the
D-33 no-raw field-name ban (see ``test_response_models_have_no_raw_fields``).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from wsi_ai.generation.answer_contract import AnswerContract

from app.schemas.analysis import JobInfo


class SafetyTextsReview(BaseModel):
    """Review record of the VI texts; ``status`` is ``SOURCE`` for EN (D-44, D-46)."""

    model_config = ConfigDict(extra="forbid")

    status: str
    reviewer: str | None = None
    reviewed_at: str | None = None


class SafetyTextSet(BaseModel):
    """One merged text set (14-02 D-32)."""

    model_config = ConfigDict(extra="forbid")

    name: str
    version: str
    sha256: str
    review_status: str


class SafetyTextsResponse(BaseModel):
    """``safety-texts/0`` payload served by ``GET /api/assistant/safety-texts`` (D-46, D-32).

    Phase 14 merges ``safety_texts.v1`` plus ``assistant_ui.v1`` through the
    Phase 13 loaders; ``version``/``sha256`` describe the identity set
    (``safety_texts.v1``) while ``sets`` lists every merged set. The Phase 10
    ``lang``, ``texts`` and ``unverified_keys`` fields are kept.
    """

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["safety-texts/0"]
    version: str
    sha256: str
    lang: Literal["en", "vi"]
    texts: dict[str, str]
    unverified_keys: list[str]
    review: SafetyTextsReview
    sets: list[SafetyTextSet] = Field(default_factory=list)


class InsightRequest(BaseModel):
    """Start or poll an insight report for one inference (D-33)."""

    model_config = ConfigDict(extra="forbid")

    language: Literal["en", "vi"]


class FollowupRequest(BaseModel):
    """Ask a follow-up question within an inference conversation (D-33)."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=2000)
    language: Literal["en", "vi"]
    suggested_key: str | None = Field(default=None, pattern=r"^[a-z_]{1,32}$")


class InsightResponse(BaseModel):
    """One insight report: pointers plus the cached answer when complete (D-33)."""

    model_config = ConfigDict(extra="forbid")

    insight_id: str
    inference_id: str
    slide_id: str
    language: Literal["en", "vi"]
    status: Literal["queued", "running", "completed", "failed"]
    stage: str | None = None
    tokens_out: int | None = None
    job: JobInfo | None = None
    outcome: Literal["generated", "repaired", "fallback", "refused"] | None = None
    answer: AnswerContract | None = None
    error_code: str | None = None
    error_message: str | None = None
    synthetic: bool = False
    honesty_level: str | None = None
    index_id: str | None = None
    is_current: bool = True
    stale: bool = False
    created_at: str | None = None
    finished_at: str | None = None


class QATurnResponse(BaseModel):
    """One Q&A turn: the sanitised question plus the answer when complete (D-33)."""

    model_config = ConfigDict(extra="forbid")

    qa_id: str
    conversation_id: str
    inference_id: str
    turn_index: int
    language: Literal["en", "vi"]
    question: str
    suggested_key: str | None = None
    router_category: str | None = None
    urgent_notice: str | None = None
    status: Literal["queued", "running", "completed", "failed"]
    stage: str | None = None
    tokens_out: int | None = None
    job: JobInfo | None = None
    outcome: Literal["generated", "repaired", "fallback", "refused"] | None = None
    answer: AnswerContract | None = None
    error_code: str | None = None
    error_message: str | None = None
    synthetic: bool = False
    honesty_level: str | None = None
    created_at: str | None = None
    finished_at: str | None = None


class ConversationLimits(BaseModel):
    """Public Q&A limits (D-33)."""

    model_config = ConfigDict(extra="forbid")

    question_max_chars: int
    max_turns: int


class ConversationResponse(BaseModel):
    """One inference conversation with its turns in order (D-33)."""

    model_config = ConfigDict(extra="forbid")

    conversation_id: str | None = None
    inference_id: str
    language: Literal["en", "vi"]
    stale: bool = False
    turns: list[QATurnResponse] = Field(default_factory=list)
    limits: ConversationLimits


class CitationResponse(BaseModel):
    """Citation locator of one evidence chunk (D-33)."""

    model_config = ConfigDict(extra="forbid")

    text: str | None = None
    locator: str | None = None


class LicenceResponse(BaseModel):
    """Licence slice of one evidence chunk (D-33)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    display_excerpt: bool = False


class AttributionResponse(BaseModel):
    """Attribution slice of one evidence chunk (D-33)."""

    model_config = ConfigDict(extra="forbid")

    credit_line: str | None = None
    translation_notice: str | None = None
    as_at: str | None = None


class EvidenceChunkResponse(BaseModel):
    """One licence-aware evidence chunk (D-31, D-33)."""

    model_config = ConfigDict(extra="forbid")

    index_id: str
    chunk_id: str
    doc_id: str | None = None
    source_id: str
    source_version: str | None = None
    title: str | None = None
    publisher: str | None = None
    year: int | None = None
    section: str | None = None
    guideline_context: str | None = None
    citation: CitationResponse | None = None
    url: str | None = None
    licence: LicenceResponse | None = None
    language: str | None = None
    snippet: str | None = None
    snippet_withheld: str | None = None
    attribution: AttributionResponse | None = None
    retrieved_at: str | None = None
    source_status: str | None = None
    fixture: bool = False


class SuggestedQuestion(BaseModel):
    """One suggested follow-up question (D-32, D-33)."""

    model_config = ConfigDict(extra="forbid")

    key: str
    text: str
    unverified: bool = False


class LlmBusyResponse(BaseModel):
    """What holds the GPU when the LLM is busy (D-37)."""

    model_config = ConfigDict(extra="forbid")

    purpose: str | None = None
    job_type: str | None = None
    stage: str | None = None
    progress_pct: float | None = None


class LlmStateResponse(BaseModel):
    """LLM slice of ``assistant-status/1`` (D-37)."""

    model_config = ConfigDict(extra="forbid")

    provider: str
    model: str
    state: str
    digest_pinned: str | None = None
    digest_installed: str | None = None
    server_version: str | None = None
    loaded: bool = False
    size_vram: int | None = None
    other_models_loaded: int = 0
    busy: LlmBusyResponse | None = None


class EmbedderStateResponse(BaseModel):
    """Embedder slice of ``assistant-status/1`` (D-37)."""

    model_config = ConfigDict(extra="forbid")

    model: str
    state: str


class IndexStateResponse(BaseModel):
    """Index slice of ``assistant-status/1`` (D-37)."""

    model_config = ConfigDict(extra="forbid")

    state: str
    reason_code: str | None = None
    index_id: str | None = None
    kg_version: str | None = None
    chunk_count: int | None = None
    doc_count: int | None = None
    evidence_languages: list[str] = Field(default_factory=list)
    built_at: str | None = None


class GpuHolderResponse(BaseModel):
    """GPU holder slice of ``assistant-status/1`` (D-37, no PIDs)."""

    model_config = ConfigDict(extra="forbid")

    kind: str | None = None
    purpose: str | None = None
    job_type: str | None = None
    stage: str | None = None
    progress_done: int | None = None
    progress_total: int | None = None


class GpuStateResponse(BaseModel):
    """GPU slice of ``assistant-status/1`` (D-37)."""

    model_config = ConfigDict(extra="forbid")

    state: str
    holder: GpuHolderResponse | None = None


class LaneQueueResponse(BaseModel):
    """Per-lane queue counts of ``assistant-status/1`` (D-37)."""

    model_config = ConfigDict(extra="forbid")

    running: int = 0
    queued: int = 0


class QueueStateResponse(BaseModel):
    """Queue slice of ``assistant-status/1`` (D-37)."""

    model_config = ConfigDict(extra="forbid")

    gpu: LaneQueueResponse = Field(default_factory=LaneQueueResponse)
    cpu: LaneQueueResponse = Field(default_factory=LaneQueueResponse)


class VersionsResponse(BaseModel):
    """Pinned component versions of ``assistant-status/1`` (D-37)."""

    model_config = ConfigDict(extra="forbid")

    router: str | None = None
    prompts: str | None = None
    glossary: str | None = None
    texts: str | None = None
    generation: str | None = None
    inference_pipeline: str | None = None


class TestModeResponse(BaseModel):
    """Test-mode flags of ``assistant-status/1`` (D-37)."""

    model_config = ConfigDict(extra="forbid")

    fake_provider: bool = False
    fixture_retriever: bool = False
    synthetic_models_allowed: bool = False


class StatusMessageResponse(BaseModel):
    """Rendered status message of ``assistant-status/1`` (D-37)."""

    model_config = ConfigDict(extra="forbid")

    key: str
    text: str
    unverified: bool = False
    admin_hint: str | None = None


class AssistantStatusResponse(BaseModel):
    """Contract ``assistant-status/1`` (D-37; served by 14-03)."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["assistant-status/1"] = "assistant-status/1"
    enabled: bool = True
    checked_at: str | None = None
    cache_ttl_s: int = 5
    lang: Literal["en", "vi"] = "en"
    llm: LlmStateResponse | None = None
    embedder: EmbedderStateResponse | None = None
    index: IndexStateResponse | None = None
    gpu: GpuStateResponse | None = None
    queue: QueueStateResponse = Field(default_factory=QueueStateResponse)
    languages: list[str] = Field(default_factory=list)
    ruleset_version: str | None = None
    versions: VersionsResponse = Field(default_factory=VersionsResponse)
    test_mode: TestModeResponse = Field(default_factory=TestModeResponse)
    can_generate: bool = False
    reasons: list[str] = Field(default_factory=list)
    message: StatusMessageResponse | None = None
