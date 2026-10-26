"""Opt-in live check of the Selene judge on the real local Ollama (17-18; D-53, RESEARCH A5, F-13).

Marked ``ollama``: deselected by default (``addopts`` carries ``-m 'not ollama'``), run with ``-m ollama``. It is the only
Phase 17 test that talks to a live model, and it talks to the Selene judge only (never Qwen or bge-m3). Every other test keeps
``WSI_OLLAMA_HOST=http://127.0.0.1:9`` (``conftest``) and uses ``httpx.MockTransport`` or ``FakeSeleneServer``.

It proves two things the mocks cannot: that the installed Selene tag carries the pinned digest (a mismatch is a failure, not
a skip), and that the ``**Reasoning:** ... **Result:** ...`` parser reads a *real* classification reply and a *real* absolute
reply (``parse_ok`` true). It asserts nothing about judgment quality. The test skips, with a stated reason, when the host is
unreachable, the pinned tag is not installed, or ``MemAvailable`` is below the judge's 5 GiB floor; it never passes silently.
"""

from __future__ import annotations

import os

import httpx
import pytest

pytestmark = pytest.mark.ollama

LIVE_HOST_ENV = "WSI_LIVE_OLLAMA_HOST"
DEFAULT_LIVE_HOST = "http://127.0.0.1:11434"
MIN_FREE_GIB = 5.0
"""The judge's ``min_free_gib`` (D-30): Selene Q4_K_M weights are about 4.9 GB."""


def _live_host() -> str:
    return os.environ.get(LIVE_HOST_ENV, DEFAULT_LIVE_HOST).rstrip("/")


def _skip_reason() -> str | None:
    """The first unmet live precondition, or ``None`` when the judge can run."""
    from wsi_ai.evaluation.evaluator_specs import EVALUATOR_SPECS
    from wsi_ai.evaluation.rag_config import EvalError
    from wsi_ai.evaluation.rag_run import memory_available_gib

    tag = EVALUATOR_SPECS["selene_1_mini_q4km"].ollama_tag
    try:
        response = httpx.get(f"{_live_host()}/api/tags", timeout=5.0)
    except Exception as exc:  # noqa: BLE001 - any transport failure is a skip
        return f"no live Ollama at {_live_host()}: {type(exc).__name__}"
    if response.status_code != 200:
        return f"live Ollama tags check failed with HTTP {response.status_code}"
    try:
        models = response.json().get("models", [])
    except ValueError:
        return "live Ollama tags response is not JSON"
    names = {entry.get("name") for entry in models} | {entry.get("model") for entry in models}
    if tag not in names:
        return f"the pinned Selene tag {tag} is not installed on the live Ollama"
    try:
        available = memory_available_gib()
    except EvalError as exc:
        return f"memory cannot be checked: {exc.message}"
    if available < MIN_FREE_GIB:
        return (
            f"only {available:.1f} GiB of memory is available; the Selene judge needs {MIN_FREE_GIB:.1f} GiB "
            "(refusing to load a second large model into a short machine)"
        )
    return None


def _unload(host: str, tag: str) -> None:
    """Free the GPU and RAM again: ``keep_alive: 0`` for the Selene judge only."""
    try:
        httpx.post(f"{host}/api/generate", json={"model": tag, "keep_alive": 0}, timeout=30.0)
    except httpx.HTTPError:
        pass  # best effort; the caller checks /api/ps


def test_selene_live_digest_and_parse() -> None:
    from wsi_ai.evaluation.judge import SeleneJudge

    reason = _skip_reason()
    if reason is not None:
        pytest.skip(reason)
    host = _live_host()
    judge = SeleneJudge(host, timeout_s=900.0)
    try:
        identity = judge.verify()  # raises EvalError evaluator_digest_mismatch on a different image: a failure, not a skip
        assert identity.model_name == judge.tag
        assert identity.model_digest == judge.digest

        classified = judge.classify(
            "faithfulness",
            "What colour is the sky on a clear day?",
            "On a clear day the sky is blue.",
            context="On a clear day the sky appears blue because air scatters short wavelengths of sunlight.",
        )
        assert classified.parse_ok, f"classification reply did not parse (sha256 {classified.raw_sha256})"
        assert classified.result in ("Yes", "No")
        assert classified.reasoning

        scored = judge.score(
            "relevance",
            "What colour is the sky on a clear day?",
            "On a clear day the sky is blue.",
        )
        assert scored.parse_ok, f"absolute reply did not parse (sha256 {scored.raw_sha256})"
        assert scored.result in (1, 2, 3, 4, 5)
        assert scored.reasoning
    finally:
        _unload(host, judge.tag)
