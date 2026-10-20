"""LLM provider protocol plus frozen option/result dataclasses (D-09, GEN-01).

One frozen :class:`RunnerOptions` instance serves every call of
:func:`make_provider`, because changing runner options reloads the model.
``schema=None`` is allowed on :meth:`LLMProvider.chat` for Phase 17's judge.

stdlib plus :mod:`wsi_ai.generation` modules only; importing this module must
not import torch.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Literal, Protocol, Sequence, runtime_checkable

from wsi_ai.generation.config import GenerationSettings
from wsi_ai.generation.llm_specs import LLM_SPECS

__all__ = [
    "ChatMessage",
    "RunnerOptions",
    "SamplingOptions",
    "ChatProgress",
    "ChatResult",
    "ProviderIdentity",
    "ProviderStatus",
    "ProviderState",
    "CancelToken",
    "LLMProvider",
    "make_provider",
]

#: The six provider states (D-09).
ProviderState = Literal[
    "ready_warm",
    "ready_cold",
    "server_unreachable",
    "unsupported_version",
    "model_missing",
    "digest_mismatch",
]


@dataclass(frozen=True)
class ChatMessage:
    """One chat turn."""

    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class RunnerOptions:
    """Model-loading options: frozen, one instance per provider (GENERATION §2.2)."""

    num_ctx: int = 8192
    num_batch: int = 512
    num_thread: int | None = None


@dataclass(frozen=True)
class SamplingOptions:
    """Greedy-by-default sampling (seed 42)."""

    num_predict: int
    temperature: float = 0.0
    seed: int = 42
    top_k: int = 20
    top_p: float = 0.8
    repeat_penalty: float = 1.0


@dataclass(frozen=True)
class ChatProgress:
    """Per-chunk progress (≈ tokens)."""

    chunks: int
    first_chunk_received: bool


@dataclass(frozen=True)
class ChatResult:
    """One completed chat call with counts plus ns-to-ms timings."""

    text: str
    done_reason: str
    prompt_eval_count: int
    eval_count: int
    first_chunk_ms: float
    load_ms: float
    prompt_eval_ms: float
    eval_ms: float
    total_ms: float


@dataclass(frozen=True)
class ProviderIdentity:
    """The verified model identity behind a provider."""

    provider: str
    model_name: str
    model_digest: str
    server_version: str | None


@dataclass(frozen=True)
class ProviderStatus:
    """The six-state provider snapshot; never loads a model."""

    state: ProviderState
    detail: str
    server_version: str | None
    digest_installed: str | None
    loaded: bool
    size_vram: int | None


@runtime_checkable
class CancelToken(Protocol):
    """Cooperative cancellation: the provider polls ``is_cancelled()``."""

    def is_cancelled(self) -> bool: ...  # pragma: no cover


@runtime_checkable
class LLMProvider(Protocol):
    """One LLM backend behind a pinned spec (D-09)."""

    def status(self) -> ProviderStatus: ...  # pragma: no cover

    def verify_model(self) -> ProviderIdentity: ...  # pragma: no cover

    def chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        schema: dict[str, Any] | None,
        runner: RunnerOptions | None,
        sampling: SamplingOptions,
        keep_alive: str | int,
        on_progress: Callable[[ChatProgress], None] | None = None,
        cancel: CancelToken | None = None,
    ) -> ChatResult: ...  # pragma: no cover

    def placement(self) -> dict[str, Any]: ...  # pragma: no cover

    def unload(self) -> None: ...  # pragma: no cover


def make_provider(settings: GenerationSettings) -> LLMProvider:
    """Build the configured provider with one frozen :class:`RunnerOptions`.

    Only ``ollama`` and ``fake`` exist in v1; anything else is a caller bug.
    """
    from wsi_ai.generation.fake_provider import FakeProvider  # noqa: PLC0415 - lazy: keep import light
    from wsi_ai.generation.ollama_provider import (  # noqa: PLC0415 - lazy: keep import light
        OllamaProvider,
    )

    runner = RunnerOptions(
        num_ctx=settings.num_ctx,
        num_batch=512,
        num_thread=settings.num_thread,
    )
    if settings.provider == "fake":
        return FakeProvider(settings.fake_scenario, allow_fake_llm=settings.allow_fake_llm)
    if settings.provider == "ollama":
        spec = LLM_SPECS[settings.model]
        return OllamaProvider(
            host=settings.host,
            model=spec.tag,
            digest=spec.digest,
            min_version=spec.min_ollama_version,
            runner=runner,
            first_chunk_s=settings.first_chunk_timeout_s,
            idle_s=settings.idle_timeout_s,
            total_s=settings.total_timeout_s,
            probe_timeout_s=settings.probe_timeout_s,
        )
    raise ValueError(f"Unknown provider {settings.provider!r}.")  # noqa: TRY004 - spec: ValueError
