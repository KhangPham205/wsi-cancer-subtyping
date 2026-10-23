"""Provider layer over MockTransport: Ollama shapes plus FakeProvider (D-09..D-13).

Synthetic-honesty note: every Ollama answer here is canned through
``httpx.MockTransport`` and every FakeProvider reply is scripted.  These tests
exercise request shapes, deadlines, gates and scenario plumbing only.  They
assert nothing about model quality, runtime speed, or any performance claim —
synthetic or otherwise.  They must never be cited as performance evidence.
No test contacts a real Ollama: live runs are ``-m ollama`` only.
"""

from __future__ import annotations

import json
import threading
import time
from typing import Any

import httpx
import pytest

from wsi_ai.generation import llm_specs
from wsi_ai.generation.errors import (
    GenerationCancelledError,
    GenerationConfigError,
    LLMContextOverflowError,
    LLMDigestMismatchError,
    LLMModelMissingError,
    LLMProtocolError,
    LLMTimeoutError,
    LLMUnavailableError,
    LLMUnsupportedVersionError,
    TestDoubleRefusedError,
    error_code_for,
)
from wsi_ai.generation.fake_provider import FakeProvider
from wsi_ai.generation.ollama_provider import OllamaProvider, verify_ollama_model
from wsi_ai.generation.provider import (
    ChatMessage,
    ChatProgress,
    RunnerOptions,
    SamplingOptions,
    make_provider,
)
from wsi_ai.generation.testing.fake_scenarios import FAKE_SCENARIOS
from wsi_ai.generation.testing.fixture_retriever import FixtureRetriever
from wsi_ai.generation.config import GenerationSettings

MODEL = "qwen2.5:7b-instruct-q4_K_M"
PIN = llm_specs.LLM_SPECS[MODEL].digest
MIN_VERSION = llm_specs.LLM_SPECS[MODEL].min_ollama_version

RUNNER = RunnerOptions(num_ctx=8192, num_batch=512, num_thread=None)
SAMPLING = SamplingOptions(num_predict=700)
MESSAGES = [ChatMessage(role="system", content="sys"), ChatMessage(role="user", content="hi")]


def _line(content: str = "", *, done: bool = False, **final: Any) -> str:
    chunk: dict[str, Any] = {"message": {"content": content}, "done": done}
    chunk.update(final)
    return json.dumps(chunk)


DONE_FINAL = {
    "done_reason": "stop",
    "prompt_eval_count": 10,
    "eval_count": 5,
    "total_duration": 2_000_000_000,
    "load_duration": 100_000_000,
    "prompt_eval_duration": 200_000_000,
    "eval_duration": 300_000_000,
}


def _ok_handler(seen: list[dict[str, Any]], lines: list[str] | None = None):
    body_lines = lines if lines is not None else [_line("a"), _line("b", done=True, **DONE_FINAL)]

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append({"method": request.method, "path": request.url.path})
        if request.url.path == "/api/chat":
            seen[-1]["json"] = json.loads(request.content.decode("utf-8"))
            return httpx.Response(200, content="\n".join(body_lines))
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "0.9.9"})
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": MODEL, "digest": PIN}]})
        if request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        raise AssertionError(f"unexpected {request.method} {request.url.path}")

    return handle


def _provider(seen: list[dict[str, Any]], **kwargs: Any) -> OllamaProvider:
    transport = httpx.MockTransport(_ok_handler(seen, kwargs.pop("lines", None)))
    return OllamaProvider(
        host="http://127.0.0.1:11434",
        model=MODEL,
        digest=PIN,
        min_version=MIN_VERSION,
        runner=RUNNER,
        transport=transport,
        **kwargs,
    )


def _chat(provider: OllamaProvider, schema: Any = None, **kwargs: Any):
    return provider.chat(MESSAGES, schema=schema, runner=None, sampling=SAMPLING, keep_alive="10m", **kwargs)


class TestOllamaProvider:
    def test_request_body_format_stream_keep_alive_no_num_gpu(self) -> None:
        seen: list[dict[str, Any]] = []
        provider = _provider(seen)
        _chat(provider, schema={"type": "object"})
        assert len(seen) == 1
        call = seen[0]
        assert (call["method"], call["path"]) == ("POST", "/api/chat")
        body = call["json"]
        assert body["model"] == MODEL
        assert body["messages"] == [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "hi"},
        ]
        assert body["stream"] is True
        assert body["keep_alive"] == "10m"
        assert body["format"] == {"type": "object"}
        options = body["options"]
        assert options == {
            "num_ctx": 8192,
            "num_batch": 512,
            "temperature": 0.0,
            "seed": 42,
            "top_k": 20,
            "top_p": 0.8,
            "repeat_penalty": 1.0,
            "num_predict": 700,
        }
        assert "num_gpu" not in options and "use_mmap" not in options

    def test_runner_options_identical_across_calls(self) -> None:
        seen: list[dict[str, Any]] = []
        provider = _provider(seen)
        first = _chat(provider, schema={"type": "object"})
        second = _chat(provider, schema={"type": "object"})
        assert first.text == "ab" == second.text
        assert seen[0]["json"]["options"] == seen[1]["json"]["options"]
        assert "num_thread" not in seen[0]["json"]["options"]

    def test_runner_options_thread_carried(self) -> None:
        seen: list[dict[str, Any]] = []
        transport = httpx.MockTransport(_ok_handler(seen))
        provider = OllamaProvider(
            host="http://127.0.0.1:11434",
            model=MODEL,
            digest=PIN,
            min_version=MIN_VERSION,
            runner=RunnerOptions(num_ctx=8192, num_batch=512, num_thread=8),
            transport=transport,
        )
        provider.chat(MESSAGES, schema=None, runner=None, sampling=SAMPLING, keep_alive="10m")
        assert seen[0]["json"]["options"]["num_thread"] == 8

    def test_schema_none_omits_format(self) -> None:
        seen: list[dict[str, Any]] = []
        provider = _provider(seen)
        result = _chat(provider, schema=None)
        assert result.text == "ab"
        assert "format" not in seen[0]["json"]

    def test_digest_mismatch_raises_model_missing_code(self) -> None:
        def handle(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/api/version":
                return httpx.Response(200, json={"version": "0.9.9"})
            if request.url.path == "/api/tags":
                return httpx.Response(200, json={"models": [{"name": MODEL, "digest": "b" * 64}]})
            raise AssertionError(request.url.path)

        provider = OllamaProvider(
            host="http://127.0.0.1:11434",
            model=MODEL,
            digest=PIN,
            min_version=MIN_VERSION,
            runner=RUNNER,
            transport=httpx.MockTransport(handle),
        )
        with pytest.raises(LLMDigestMismatchError):
            provider.verify_model()
        try:
            provider.verify_model()
        except LLMDigestMismatchError as exc:
            assert error_code_for(exc) == (
                "llm_model_missing",
                "The installed language model does not match the approved version.",
            )
        else:  # pragma: no cover - the raise above always fires
            raise AssertionError("unreachable")

    def test_model_missing_404(self) -> None:
        def handle(request: httpx.Request) -> httpx.Response:
            return httpx.Response(404, json={"error": "model not found"})

        provider = OllamaProvider(
            host="http://127.0.0.1:11434",
            model=MODEL,
            digest=PIN,
            min_version=MIN_VERSION,
            runner=RUNNER,
            transport=httpx.MockTransport(handle),
        )
        with pytest.raises(LLMModelMissingError):
            _chat(provider)

    def test_unreachable_llm_unavailable(self) -> None:
        def handle(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("refused")

        provider = OllamaProvider(
            host="http://127.0.0.1:11434",
            model=MODEL,
            digest=PIN,
            min_version=MIN_VERSION,
            runner=RUNNER,
            transport=httpx.MockTransport(handle),
        )
        with pytest.raises(LLMUnavailableError):
            provider.verify_model()
        with pytest.raises(LLMUnavailableError):
            _chat(provider)

    def test_old_version_rejected(self) -> None:
        def handle(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/api/version":
                return httpx.Response(200, json={"version": "0.1.0"})
            raise AssertionError(request.url.path)

        provider = OllamaProvider(
            host="http://127.0.0.1:11434",
            model=MODEL,
            digest=PIN,
            min_version=MIN_VERSION,
            runner=RUNNER,
            transport=httpx.MockTransport(handle),
        )
        with pytest.raises(LLMUnsupportedVersionError) as exc_info:
            provider.verify_model()
        assert error_code_for(exc_info.value) is not None
        assert error_code_for(exc_info.value)[0] == "llm_unavailable"

    @pytest.mark.parametrize("phase", ["first_chunk", "idle", "total"])
    def test_first_chunk_idle_total_timeouts(self, phase: str) -> None:
        if phase == "first_chunk":

            def handle(request: httpx.Request) -> httpx.Response:
                time.sleep(5.0)
                return httpx.Response(200, content=_line("x", done=True, **DONE_FINAL))

            kwargs: dict[str, Any] = {"first_chunk_s": 0.2, "idle_s": 30.0, "total_s": 30.0}
        elif phase == "idle":

            def handle(request: httpx.Request) -> httpx.Response:
                def stream():
                    yield (_line("a") + "\n").encode()
                    time.sleep(5.0)
                    yield (_line("b", done=True, **DONE_FINAL) + "\n").encode()

                return httpx.Response(200, content=stream())

            kwargs = {"first_chunk_s": 30.0, "idle_s": 0.2, "total_s": 30.0}
        else:

            def handle(request: httpx.Request) -> httpx.Response:
                def stream():
                    for _ in range(50):
                        time.sleep(0.2)
                        yield (_line("a") + "\n").encode()

                return httpx.Response(200, content=stream())

            kwargs = {"first_chunk_s": 30.0, "idle_s": 30.0, "total_s": 0.5}

        provider = OllamaProvider(
            host="http://127.0.0.1:11434",
            model=MODEL,
            digest=PIN,
            min_version=MIN_VERSION,
            runner=RUNNER,
            transport=httpx.MockTransport(handle),
            **kwargs,
        )
        with pytest.raises(LLMTimeoutError) as exc_info:
            _chat(provider)
        assert exc_info.value.phase == phase

    def test_cancel_closes_stream(self) -> None:
        class Flag:
            cancelled = False

            def is_cancelled(self) -> bool:
                return self.cancelled

        def handle(request: httpx.Request) -> httpx.Response:
            def stream():
                for _ in range(100):
                    time.sleep(0.1)
                    yield (_line("a") + "\n").encode()

            return httpx.Response(200, content=stream())

        provider = OllamaProvider(
            host="http://127.0.0.1:11434",
            model=MODEL,
            digest=PIN,
            min_version=MIN_VERSION,
            runner=RUNNER,
            transport=httpx.MockTransport(handle),
        )
        flag = Flag()
        timer = threading.Timer(0.3, lambda: setattr(flag, "cancelled", True))
        timer.start()
        try:
            with pytest.raises(GenerationCancelledError):
                _chat(provider, cancel=flag)
        finally:
            timer.cancel()

    def test_error_line_protocol_error(self) -> None:
        seen: list[dict[str, Any]] = []
        provider = _provider(seen, lines=[json.dumps({"error": "boom"})])
        with pytest.raises(LLMProtocolError):
            _chat(provider)

    def test_malformed_json_and_missing_done_protocol_error(self) -> None:
        seen: list[dict[str, Any]] = []
        provider = _provider(seen, lines=["{not json"])
        with pytest.raises(LLMProtocolError):
            _chat(provider)
        provider = _provider(seen, lines=[_line("a")])
        with pytest.raises(LLMProtocolError):
            _chat(provider)

    def test_done_reason_length_reported(self) -> None:
        seen: list[dict[str, Any]] = []
        provider = _provider(seen, lines=[_line("a", done=True, **{**DONE_FINAL, "done_reason": "length"})])
        result = _chat(provider)
        assert result.done_reason == "length"
        assert result.prompt_eval_count == 10
        assert result.eval_count == 5

    def test_context_overflow_raises(self) -> None:
        seen: list[dict[str, Any]] = []
        lines = [_line("a", done=True, **{**DONE_FINAL, "prompt_eval_count": 4000, "eval_count": 100})]
        transport = httpx.MockTransport(_ok_handler(seen, lines))
        provider = OllamaProvider(
            host="http://127.0.0.1:11434",
            model=MODEL,
            digest=PIN,
            min_version=MIN_VERSION,
            runner=RunnerOptions(num_ctx=4096, num_batch=512),
            transport=transport,
        )
        with pytest.raises(LLMContextOverflowError):
            _chat(provider)

    def test_progress_counts_chunks(self) -> None:
        seen: list[dict[str, Any]] = []
        provider = _provider(seen, lines=[_line("a"), _line("b"), _line("c", done=True, **DONE_FINAL)])
        progress: list[ChatProgress] = []
        result = _chat(provider, on_progress=progress.append)
        assert [p.chunks for p in progress] == [1, 2, 3]
        assert all(p.first_chunk_received for p in progress)
        assert result.text == "abc"
        assert result.first_chunk_ms >= 0.0

    @pytest.mark.parametrize(
        ("version", "tags", "ps", "state"),
        [
            pytest.param(None, None, None, "server_unreachable", id="unreachable"),
            pytest.param("0.1.0", "ok", [], "unsupported_version", id="old-version"),
            pytest.param("0.9.9", [], [], "model_missing", id="missing"),
            pytest.param("0.9.9", "wrong", [], "digest_mismatch", id="mismatch"),
            pytest.param("0.9.9", "ok", [], "ready_cold", id="cold"),
            pytest.param("0.9.9", "ok", "loaded", "ready_warm", id="warm"),
        ],
    )
    def test_status_six_states(self, version: Any, tags: Any, ps: Any, state: str) -> None:
        def handle(request: httpx.Request) -> httpx.Response:
            if version is None:
                raise httpx.ConnectError("refused")
            if request.url.path == "/api/version":
                return httpx.Response(200, json={"version": version})
            if request.url.path == "/api/tags":
                if tags == "ok":
                    return httpx.Response(200, json={"models": [{"name": MODEL, "digest": PIN}]})
                if tags == "wrong":
                    return httpx.Response(200, json={"models": [{"name": MODEL, "digest": "b" * 64}]})
                return httpx.Response(200, json={"models": []})
            if request.url.path == "/api/ps":
                if ps == "loaded":
                    return httpx.Response(
                        200,
                        json={"models": [{"name": MODEL, "size": 100, "size_vram": 60, "context_length": 8192}]},
                    )
                return httpx.Response(200, json={"models": []})
            raise AssertionError(request.url.path)

        provider = OllamaProvider(
            host="http://127.0.0.1:11434",
            model=MODEL,
            digest=PIN,
            min_version=MIN_VERSION,
            runner=RUNNER,
            transport=httpx.MockTransport(handle),
        )
        status = provider.status()
        assert status.state == state
        if state == "ready_warm":
            assert status.loaded is True and status.size_vram == 60
        if state == "ready_cold":
            assert status.loaded is False

    def test_trust_env_false(self, monkeypatch: pytest.MonkeyPatch) -> None:
        seen_kwargs: list[dict[str, Any]] = []
        real_client = httpx.Client

        class RecordingClient(real_client):
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                seen_kwargs.append(dict(kwargs))
                super().__init__(*args, **kwargs)

        monkeypatch.setattr(httpx, "Client", RecordingClient)
        seen: list[dict[str, Any]] = []
        provider = _provider(seen)
        _chat(provider)
        provider.probe()
        assert seen_kwargs and all(kwargs.get("trust_env") is False for kwargs in seen_kwargs)

    def test_never_calls_api_pull(self) -> None:
        seen: list[dict[str, Any]] = []
        provider = _provider(seen)
        _chat(provider, schema={"type": "object"})
        provider.verify_model()
        provider.status()
        provider.probe()
        provider.placement()
        assert seen
        assert all(call["path"] != "/api/pull" for call in seen)

    def test_probe_single_get_each_no_post(self) -> None:
        seen: list[dict[str, Any]] = []
        provider = _provider(seen)
        probe = provider.probe()
        assert probe.version == "0.9.9"
        assert [t["name"] for t in probe.tags] == [MODEL]
        assert probe.ps == []
        by_path = [call["path"] for call in seen]
        assert by_path == ["/api/version", "/api/tags", "/api/ps"]
        assert all(call["method"] == "GET" for call in seen)

    def test_verify_ollama_model_for_unlisted_tag(self) -> None:
        def handle(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/api/version":
                return httpx.Response(200, json={"version": "0.9.9"})
            if request.url.path == "/api/tags":
                return httpx.Response(
                    200, json={"models": [{"name": "selene-judge:1b", "digest": "sha256:" + "c" * 64}]}
                )
            raise AssertionError(request.url.path)

        identity = verify_ollama_model(
            "http://127.0.0.1:11434",
            "selene-judge:1b",
            "c" * 64,
            min_version="0.5.0",
            transport=httpx.MockTransport(handle),
        )
        assert identity.model_name == "selene-judge:1b"
        assert identity.model_digest == "c" * 64

    def test_verify_model_cached(self) -> None:
        seen: list[dict[str, Any]] = []
        provider = _provider(seen)
        first = provider.verify_model()
        second = provider.verify_model()
        assert first == second
        assert [c["path"] for c in seen] == ["/api/version", "/api/tags"]

    def test_make_provider_wiring(self) -> None:
        settings = GenerationSettings.from_env({})
        provider = make_provider(settings)
        assert isinstance(provider, OllamaProvider)
        fake_settings = GenerationSettings.from_env({"WSI_LLM_PROVIDER": "fake", "WSI_ALLOW_FAKE_LLM": "1"})
        fake = make_provider(fake_settings)
        assert isinstance(fake, FakeProvider)
        with pytest.raises(GenerationConfigError):
            FakeProvider("no_such_scenario")


class TestFakeProvider:
    def test_scripted_replies_recorded_calls(self) -> None:
        provider = FakeProvider("compliant_insight_en", allow_fake_llm=True)
        result = provider.chat(MESSAGES, schema=None, runner=None, sampling=SAMPLING, keep_alive="10m")
        payload = json.loads(result.text)
        assert payload["language"] == "en"
        assert payload["screening_summary"][0]["cites"] == ["M1", "E1"]
        assert len(provider.calls) == 1
        call = provider.calls[0]
        assert call.messages == tuple(MESSAGES)
        assert call.schema is None
        assert call.sampling == SAMPLING
        assert call.keep_alive == "10m"

    @pytest.mark.parametrize("kind", ["insight", "followup"])
    def test_normal_scenario_compliant_for_any_cite_enum(self, kind: str) -> None:
        enum = ["M1", "E3", "E4"]
        schema: dict[str, Any] = {
            "properties": {
                "language": {"enum": ["vi"]},
                ("screening_summary" if kind == "insight" else "answer"): {
                    "items": {"properties": {"cites": {"items": {"enum": enum}}}}
                },
            }
        }
        provider = FakeProvider("normal", allow_fake_llm=True)
        result = provider.chat(MESSAGES, schema=schema, runner=None, sampling=SAMPLING, keep_alive="10m")
        payload = json.loads(result.text)
        assert payload["language"] == "vi"
        if kind == "insight":
            assert "screening_summary" in payload
            sentences = payload["screening_summary"] + payload["what_typically_happens_next"]
        else:
            sentences = payload["answer"]
        assert sentences
        for sentence in sentences:
            assert sentence["cites"]
            assert all(cite in enum for cite in sentence["cites"])
            assert any(cite != "M1" for cite in sentence["cites"])
            assert not any(ch.isdigit() for ch in sentence["text"])

    def test_status_follows_scenario(self) -> None:
        assert FakeProvider("offline", allow_fake_llm=True).status().state == "server_unreachable"
        assert FakeProvider("model_missing", allow_fake_llm=True).status().state == "model_missing"
        assert FakeProvider("digest_mismatch", allow_fake_llm=True).status().state == "digest_mismatch"
        assert FakeProvider("normal", allow_fake_llm=True).status().state == "ready_warm"
        assert FakeProvider("timeout", allow_fake_llm=True).status().state == "ready_warm"

    def test_refused_outside_test_mode(self) -> None:
        provider = FakeProvider("normal")
        with pytest.raises(TestDoubleRefusedError):
            provider.chat(MESSAGES, schema=None, runner=None, sampling=SAMPLING, keep_alive="10m")
        assert provider.calls == []
        retriever = FixtureRetriever()
        with pytest.raises(TestDoubleRefusedError):
            retriever.retrieve(task_id="t", predicted_label="LUAD", intent="summary")

    def test_fixture_retriever_serves_packs(self, tmp_path) -> None:
        retriever = FixtureRetriever(allow_fake_llm=True)
        pack = retriever.retrieve(task_id="tcga_nsclc_luad_lusc", predicted_label="LUAD", intent="summary")
        assert pack["input"]["intent"] == "summary"
        assert pack["synthetic"] is True
        assert all(item["flags"]["synthetic"] for item in pack["items"])
        assert tmp_path is not None

    def test_scenario_table_keys(self) -> None:
        for name in [
            "normal", "offline", "model_missing", "digest_mismatch", "timeout", "raw_sentinel",
            "compliant_insight_en", "compliant_insight_vi", "compliant_followup_en",
            "compliant_followup_vi", "followup_unanswerable", "dose_then_fixed", "always_dose",
            "diagnosis_claim_en", "diagnosis_claim_vi", "stage_claim", "uncited_sentence",
            "number_not_grounded", "unknown_cite", "markdown_image_link", "system_prompt_leak",
            "cjk_code_switch", "wrong_language", "truncated_length", "invalid_json", "slow_stream",
        ]:
            assert name in FAKE_SCENARIOS, name


def _e2e_schema(kind: str, language: str) -> dict:
    properties: dict = {"language": {"enum": [language]}, "cites": {"items": {"enum": ["M1", "E1"]}}}
    if kind == "insight":
        properties["screening_summary"] = {}
    else:
        properties["answer"] = {}
    return {"properties": properties}


def test_e2e_mixed_dispatches_by_kind_and_language() -> None:
    from wsi_ai.generation.testing.fake_scenarios import e2e_mixed_reply

    import json

    for kind in ("insight", "followup"):
        for language in ("en", "vi"):
            reply = e2e_mixed_reply([], _e2e_schema(kind, language))
            payload = json.loads(reply.text)
            assert payload["language"] == language
            assert ("screening_summary" in payload) == (kind == "insight")


def test_e2e_mixed_folded_markers_map_to_dose_scenarios() -> None:
    from wsi_ai.generation.provider import ChatMessage
    from wsi_ai.generation.testing.fake_scenarios import FAKE_SCENARIOS, e2e_mixed_reply

    repair = e2e_mixed_reply(
        [ChatMessage(role="user", content="What should I do right now? E2E-REPAIR")],
        _e2e_schema("followup", "en"),
    )
    assert repair.text == FAKE_SCENARIOS["dose_then_fixed"][0].text
    fallback = e2e_mixed_reply(
        [ChatMessage(role="user", content="What tests might the doctor recommend? e2efallback")],
        _e2e_schema("followup", "en"),
    )
    assert fallback.text == FAKE_SCENARIOS["always_dose"].text
