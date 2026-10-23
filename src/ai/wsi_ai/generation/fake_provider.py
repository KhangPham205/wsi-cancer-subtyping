"""Scripted LLM provider for tests (D-13, GEN-01).

:class:`FakeProvider` records every call and serves the locked
:mod:`wsi_ai.generation.testing.fake_scenarios` table.  Test-mode only:
:meth:`chat` raises :class:`TestDoubleRefusedError` unless ``allow_fake_llm``
is set — neither ``allow_fixture_evidence`` nor ``allow_synthetic`` admits
it (D-08).

Synthetic-honesty note: scripted replies exercise plumbing only.  They assert
nothing about model quality or runtime speed.
"""

from __future__ import annotations

import inspect
from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

from wsi_ai.generation.errors import LLMTimeoutError, TestDoubleRefusedError
from wsi_ai.generation.provider import (
    CancelToken,
    ChatMessage,
    ChatProgress,
    ChatResult,
    ProviderIdentity,
    ProviderStatus,
    RunnerOptions,
    SamplingOptions,
)
from wsi_ai.generation.testing import fake_scenarios

__all__ = ["FakeCall", "FakeProvider"]


@dataclass(frozen=True)
class FakeCall:
    """One recorded chat call."""

    messages: tuple[ChatMessage, ...]
    schema: dict[str, Any] | None
    runner: RunnerOptions | None
    sampling: SamplingOptions
    keep_alive: str | int


def _call_scenario(
    scenario: Callable[..., fake_scenarios.FakeReply],
    messages: list[ChatMessage],
    schema: dict[str, Any] | None,
    attempt: int,
) -> fake_scenarios.FakeReply:
    """Call a scenario callable with the attempt index when it accepts one.

    Table callables take ``(messages, schema, attempt=0)``; two-argument
    custom callables (tests, hooks) keep working unchanged.
    """
    try:
        parameters = inspect.signature(scenario).parameters.values()
        takes_attempt = any(
            parameter.kind == inspect.Parameter.VAR_POSITIONAL for parameter in parameters
        ) or len(list(parameters)) >= 3
    except (TypeError, ValueError):
        takes_attempt = False
    if takes_attempt:
        return scenario(messages, schema, attempt)
    return scenario(messages, schema)


@dataclass
class FakeProvider:
    """Scenario-driven test double recording every call (D-13)."""

    scenario: str | Sequence[fake_scenarios.FakeReply] | Callable[[Any, Any], fake_scenarios.FakeReply] = "normal"
    allow_fake_llm: bool = False
    calls: list[FakeCall] = field(default_factory=list)

    def __post_init__(self) -> None:
        if isinstance(self.scenario, str) and self.scenario not in fake_scenarios.FAKE_SCENARIOS:
            from wsi_ai.generation.errors import (  # noqa: PLC0415 - lazy: keep import light
                GenerationConfigError,
            )

            raise GenerationConfigError(f"Unknown fake scenario {self.scenario!r}.")

    # ------------------------------------------------------------------ status
    def status(self) -> ProviderStatus:
        """Follow the scenario name; sequences and callables are ready (D-13)."""
        name = self.scenario if isinstance(self.scenario, str) else "normal"
        mapping: dict[str, ProviderStatus] = {
            "offline": ProviderStatus(
                state="server_unreachable",
                detail="The test server is offline.",
                server_version=None,
                digest_installed=None,
                loaded=False,
                size_vram=None,
            ),
            "model_missing": ProviderStatus(
                state="model_missing",
                detail="The test model is missing.",
                server_version="9.9.9",
                digest_installed=None,
                loaded=False,
                size_vram=None,
            ),
            "digest_mismatch": ProviderStatus(
                state="digest_mismatch",
                detail="The test digest does not match.",
                server_version="9.9.9",
                digest_installed="0" * 64,
                loaded=False,
                size_vram=None,
            ),
        }
        return mapping.get(
            name,
            ProviderStatus(
                state="ready_warm",
                detail="The test double is ready.",
                server_version="9.9.9",
                digest_installed="f" * 64,
                loaded=True,
                size_vram=None,
            ),
        )

    def verify_model(self) -> ProviderIdentity:
        """Static test identity (never a real digest)."""
        return ProviderIdentity(
            provider="fake",
            model_name="fake-test-model",
            model_digest="f" * 64,
            server_version="9.9.9",
        )

    # ------------------------------------------------------------------ chat
    def chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        schema: dict[str, Any] | None,
        runner: RunnerOptions | None,
        sampling: SamplingOptions,
        keep_alive: str | int = "10m",
        on_progress: Callable[[ChatProgress], None] | None = None,
        cancel: CancelToken | None = None,
    ) -> ChatResult:
        """Serve the scenario; refused outside test mode (D-08)."""
        if not self.allow_fake_llm:
            raise TestDoubleRefusedError("Test doubles and fixture evidence are not allowed in this run.")
        self.calls.append(
            FakeCall(
                messages=tuple(messages),
                schema=dict(schema) if schema is not None else None,
                runner=runner,
                sampling=sampling,
                keep_alive=keep_alive,
            )
        )
        name = self.scenario if isinstance(self.scenario, str) else None
        if name == "timeout":
            raise LLMTimeoutError("The test double timed out.", phase="total")
        reply = self._resolve(messages, schema, len(self.calls) - 1)
        for chunk in range(1, max(1, reply.chunks) + 1):
            if on_progress is not None:
                on_progress(ChatProgress(chunks=chunk, first_chunk_received=True))
        return ChatResult(
            text=reply.text,
            done_reason=reply.done_reason,
            prompt_eval_count=reply.prompt_eval_count,
            eval_count=reply.eval_count,
            first_chunk_ms=1.0,
            load_ms=0.0,
            prompt_eval_ms=0.0,
            eval_ms=0.0,
            total_ms=1.0,
        )

    def _resolve(
        self, messages: Sequence[ChatMessage], schema: dict[str, Any] | None, attempt: int
    ) -> fake_scenarios.FakeReply:
        scenario = self.scenario
        if callable(scenario):
            return _call_scenario(scenario, list(messages), schema, attempt)
        if isinstance(scenario, str):
            entry = fake_scenarios.FAKE_SCENARIOS[scenario]
            if callable(entry):
                return _call_scenario(entry, list(messages), schema, attempt)
            if isinstance(entry, Sequence) and not isinstance(entry, fake_scenarios.FakeReply):
                element = entry[min(attempt, len(entry) - 1)]
                if callable(element):
                    return _call_scenario(element, list(messages), schema, attempt)
                return element
            return entry
        element = scenario[min(attempt, len(scenario) - 1)]
        if callable(element):
            return _call_scenario(element, list(messages), schema, attempt)
        return element

    def placement(self) -> dict[str, Any]:
        """No GPU placement behind a double."""
        return {"name": "fake-test-model"}

    def unload(self) -> None:
        """Nothing resident behind a double."""
