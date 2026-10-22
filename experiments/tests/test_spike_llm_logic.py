"""Offline logic tests for SPK-01 (``ollamalib`` + ``spike_llm_runtime``).

No Ollama server is contacted: every request goes to an ``httpx.MockTransport``.
The live measurement is operator-run (D-20), never pytest.
"""

from __future__ import annotations

import argparse
import json

import httpx
import ollamalib
import pytest
import spike_llm_runtime as s
import spikelib

MODEL = s.PINNED_MODEL
DIGEST = s.PINNED_DIGEST

# Final-chunk durations chosen so every rate is an exact, hand-checkable number.
FINAL_CHUNK = {
    "model": MODEL,
    "message": {"role": "assistant", "content": ""},
    "done": True,
    "done_reason": "stop",
    "total_duration": 20_000_000_000,
    "load_duration": 1_500_000_000,
    "prompt_eval_count": 2500,
    "prompt_eval_duration": 5_000_000_000,
    "eval_count": 40,
    "eval_duration": 10_000_000_000,
}
EXPECTED_DECODE_TOK_S = 4.0
EXPECTED_PREFILL_TOK_S = 500.0


def _fake_ollama(*, digest_in_tags: str = f"sha256:{DIGEST}", recorded: list[str] | None = None):
    """MockTransport serving the endpoints the thin SPK-01 path touches."""
    paths = recorded if recorded is not None else []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        path = request.url.path
        if path == "/api/version":
            return httpx.Response(200, json={"version": "0.32.4"})
        if path == "/api/tags":
            return httpx.Response(
                200, json={"models": [{"name": MODEL, "model": MODEL, "digest": digest_in_tags, "size": 4_680_000_000}]}
            )
        if path == "/api/ps":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": MODEL,
                            "model": MODEL,
                            "digest": DIGEST,
                            "size": 6_000_000_000,
                            "size_vram": 3_000_000_000,
                            "expires_at": "2026-10-05T05:00:00Z",
                            "context_length": 8192,
                        }
                    ]
                },
            )
        if path == "/api/chat":
            lines = [
                json.dumps({"model": MODEL, "message": {"role": "assistant", "content": text}, "done": False})
                for text in ("Alpha", " beta", " gamma")
            ]
            lines.append(json.dumps(FINAL_CHUNK))
            return httpx.Response(200, content=("\n".join(lines) + "\n").encode("utf-8"))
        return httpx.Response(404, json={"error": "not served by the fake"})

    return httpx.MockTransport(handler), paths


def _args(out, **over):
    values = dict(
        model=MODEL,
        expect_digest=DIGEST,
        allow_digest_mismatch=False,
        ollama_url="http://127.0.0.1:11434",
        threads="auto,4,8,12",
        overflow_test=False,
        cpu_only_test=False,
        repeat_penalty_test=False,
        out=out,
    )
    values.update(over)
    return argparse.Namespace(**values)


def test_llm_spike_offline_pipeline_writes_clean_envelope(tmp_path):
    fake = FakeOllama()
    client = ollamalib.OllamaClient(transport=fake.transport())
    out = tmp_path / "llm_runtime.json"

    written = s.run(client, _matrix_args(out), allowed_root=tmp_path, probes=_probes())

    assert written == out.resolve()
    env = json.loads(out.read_text(encoding="utf-8"))
    assert env["schema"] == "spike-result/1.0"
    assert env["spike_id"] == "SPK-01"
    assert env["honesty_level"] == "REAL-VERIFIED"
    cold = env["results"]["runs"]["ctx8192"]["cold"]
    assert cold["decode_tok_s"] == pytest.approx(EXPECTED_DECODE_TOK_S)
    assert cold["prefill_tok_s"] == pytest.approx(EXPECTED_PREFILL_TOK_S)
    assert cold["load_s"] == pytest.approx(1.5)
    assert cold["chunks_count"] == 4
    assert cold["ttft_s"] is not None and cold["ttft_s"] <= cold["wall_s"]
    assert env["results"]["preflight"]["digest_match"] is True
    assert env["results"]["placement"]["ctx8192"]["gpu_fraction"] == pytest.approx(0.5)
    assert env["decision"]["adr"] == "ADR-29"
    assert env["decision"]["verdict"] in {"go", "fallback", "blocked"}
    spikelib.sanitize(env, forbid_internal_ids=True)
    assert "/api/pull" not in fake.paths
    assert set(fake.paths) <= ollamalib.ALLOWED_PATHS


def test_llm_spike_blocks_on_digest_mismatch_without_chatting(tmp_path):
    transport, paths = _fake_ollama(digest_in_tags="sha256:" + "0" * 64)
    out = tmp_path / "llm_runtime.json"

    s.run(ollamalib.OllamaClient(transport=transport), _args(out), allowed_root=tmp_path)

    env = json.loads(out.read_text(encoding="utf-8"))
    assert env["honesty_level"] == "BLOCKED"
    assert env["blocked_reason"] == "digest_mismatch"
    assert env["decision"]["verdict"] == "blocked"
    assert "/api/chat" not in paths


def test_rates_from_final_chunk():
    rates = s.rates_from_final_chunk(FINAL_CHUNK)
    assert rates["load_s"] == pytest.approx(1.5)
    assert rates["prefill_tok_s"] == pytest.approx(500.0)
    assert rates["decode_tok_s"] == pytest.approx(4.0)
    zero = dict(FINAL_CHUNK, eval_duration=0, prompt_eval_duration=0)
    assert s.rates_from_final_chunk(zero)["decode_tok_s"] is None
    assert s.rates_from_final_chunk(zero)["prefill_tok_s"] is None


def test_digest_normalisation():
    assert ollamalib.normalise_digest("sha256:ABCDEF") == "abcdef"
    assert ollamalib.normalise_digest("  abcdef ") == "abcdef"
    assert ollamalib.normalise_digest(None) is None
    parsed = ollamalib.parse_ps(
        {"models": [{"name": "m", "digest": "sha256:AB", "size": 100, "size_vram": 25}, {"name": "n", "size": 0}]}
    )
    assert parsed[0]["digest"] == "ab" and parsed[0]["gpu_fraction"] == pytest.approx(0.25)
    assert parsed[1]["gpu_fraction"] is None


def test_ollamalib_never_calls_pull():
    assert not [name for name in dir(ollamalib.OllamaClient) if "pull" in name.lower()]
    transport, paths = _fake_ollama()
    client = ollamalib.OllamaClient(transport=transport)
    for forbidden in ("/api/pull", "/api/PULL", "/api/push", "/api/delete", "/api/create"):
        with pytest.raises(ollamalib.OllamaPolicyError):
            with client._request("POST", forbidden, {"model": MODEL}):
                pass  # pragma: no cover - refused before a request exists
    assert paths == []  # the refusal happens before any request is built
    assert "/api/pull" not in ollamalib.ALLOWED_PATHS


def test_main_resolves_out_before_any_network_call(tmp_path, capsys):
    # A path outside experiments/benchmarks is refused with exit code 2; the URL is unroutable
    # on purpose, so reaching the network would hang or fail differently.
    code = s.main(["--model", "x", "--expect-digest", "y", "--out", "outside.json", "--ollama-url", "http://192.0.2.1:9"])
    assert code == 2
    captured = capsys.readouterr()
    assert captured.out == ""


# =========================================================================== Task 2: full matrix
GIB = 1024**3


def _decide(**over):
    values = dict(
        reachable=True,
        model_present=True,
        digest_match=True,
        allow_digest_mismatch=False,
        size_vram=3_000_000_000,
        gpu_free=True,
        decode_medians_8192_warm=4.0,
        swap_out_pages_delta=0,
        json_valid_rate=1.0,
        enum_valid_rate=1.0,
    )
    values.update(over)
    return s.decide_verdict(**values)


def test_cite_enum_schema_shape():
    schema = s.cite_enum_schema(3)
    assert schema["properties"]["citations"]["items"]["enum"] == ["M1", "E1", "E2", "E3"]
    assert set(schema["required"]) == {"answer", "citations"}
    assert s.cite_enum_schema(8)["properties"]["citations"]["items"]["enum"][-1] == "E8"


def test_validate_structured_output_detects_enum_violation():
    good = json.dumps({"answer": "ok", "citations": ["E1", "M1"]})
    assert s.validate_structured_output(good, 3) == (True, True)
    bad_enum = json.dumps({"answer": "ok", "citations": ["E1", "E9"]})
    assert s.validate_structured_output(bad_enum, 3) == (True, False)
    assert s.validate_structured_output("{not json", 3) == (False, False)
    assert s.validate_structured_output(json.dumps({"answer": 1, "citations": []}), 3) == (False, False)
    assert s.validate_structured_output(json.dumps(["E1"]), 3) == (False, False)


def test_decision_go():
    out = _decide()
    assert out["verdict"] == "go"
    assert out["fallback_candidate"] is None
    assert out["structured_output_ok"] is True
    assert out["recommended"]["num_ctx"] == 8192
    assert out["recommended"]["keep_alive_after_job"] == "10m"
    assert "num_thread" not in out["recommended"]
    with_thread = _decide(recommended_num_thread=8, kv_cache_type="q8_0")
    assert with_thread["recommended"]["num_thread"] == 8
    assert with_thread["recommended"]["kv_cache_type"] == "q8_0"


def test_decision_thresholds_inclusive():
    assert _decide(decode_medians_8192_warm=2.0, swap_out_pages_delta=2560)["verdict"] == "go"
    assert s.DECODE_MIN_TOK_S == 2.0 and s.SWAP_MAX_PAGES == 2560


def test_decision_fallback_slow_decode():
    out = _decide(decode_medians_8192_warm=1.99)
    assert out["verdict"] == "fallback"
    assert out["fallback_candidate"] == "qwen2.5:1.5b-instruct"


def test_decision_fallback_swap():
    out = _decide(swap_out_pages_delta=2561)
    assert out["verdict"] == "fallback"
    assert out["fallback_candidate"] == "qwen2.5:7b-instruct-q4_K_S"
    # swap or RAM trouble is tried first when both limits fail
    both = _decide(swap_out_pages_delta=9999, decode_medians_8192_warm=0.5)
    assert both["fallback_candidate"] == "qwen2.5:7b-instruct-q4_K_S"


def test_decision_blocked_digest_mismatch():
    out = _decide(digest_match=False)
    assert out["verdict"] == "blocked" and "digest_mismatch" in out["reasons"]
    allowed = _decide(digest_match=False, allow_digest_mismatch=True)
    assert allowed["verdict"] == "go"


def test_decision_blocked_no_gpu_offload():
    out = _decide(size_vram=0, gpu_free=True)
    assert out["verdict"] == "blocked" and out["reasons"] == ["ollama_no_gpu"]
    # with a busy GPU a zero offload is not proof that Ollama ignored the GPU
    assert _decide(size_vram=0, gpu_free=False)["verdict"] == "go"


def test_decision_structured_output_failure_is_a_finding_not_a_fallback():
    out = _decide(enum_valid_rate=0.9)
    assert out["verdict"] == "go"
    assert out["structured_output_ok"] is False
    assert any("structured_output" in reason for reason in out["reasons"])
    assert _decide(json_valid_rate=0.89)["structured_output_ok"] is False
    assert _decide(json_valid_rate=0.9)["structured_output_ok"] is True


def test_fallback_candidates_never_include_qwen25_3b():
    assert set(s.FALLBACK_CANDIDATES) == {"swap_or_ram", "slow_decode"}
    assert all("3b" not in tag.lower() for tag in s.FALLBACK_CANDIDATES.values())


def test_fallback_failure_is_blocked_no_feasible_local_llm():
    primary = s.build_decision(_decide(decode_medians_8192_warm=1.0), model=MODEL)
    failed = s.build_decision(_decide(decode_medians_8192_warm=0.5), model="qwen2.5:1.5b-instruct")
    out = s.fallback_outcome(
        primary, failed, fallback_tag="qwen2.5:1.5b-instruct", fallback_digest="a" * 64, evidence="x"
    )
    assert out["verdict"] == "blocked"
    assert out["reasons"] == ["no_feasible_local_llm"]
    assert out["proposed_tag"] is None


def test_fallback_success_proposes_the_measured_tag_and_digest():
    primary = s.build_decision(_decide(decode_medians_8192_warm=1.0), model=MODEL)
    ok = s.build_decision(_decide(decode_medians_8192_warm=9.0), model="qwen2.5:1.5b-instruct")
    ref = "experiments/benchmarks/llm_runtime_qwen2_5_1_5b_instruct.json#/results/runs/ctx8192/summary"
    out = s.fallback_outcome(
        primary, ok, fallback_tag="qwen2.5:1.5b-instruct", fallback_digest="b" * 64, evidence=ref
    )
    assert out["verdict"] == "fallback"
    assert out["proposed_tag"] == "qwen2.5:1.5b-instruct"
    assert out["proposed_digest"] == "b" * 64
    assert out["evidence"] == ref


def test_decision_names_exactly_one_proposed_tag():
    for decide_kwargs, expected in (
        ({}, MODEL),
        ({"decode_medians_8192_warm": 1.0}, "qwen2.5:1.5b-instruct"),
        ({"digest_match": False}, None),
    ):
        decision = s.build_decision(_decide(**decide_kwargs), model=MODEL)
        assert decision["adr"] == "ADR-29"
        assert decision["proposed_tag"] == expected
        tags = [v for k, v in decision.items() if isinstance(v, str) and v.startswith("qwen2.5:")]
        assert tags == ([expected] if expected else [])


def test_recommend_num_thread_prefers_unset_within_5pct():
    assert s.recommend_num_thread({"auto": 100.0, "4": 104.9, "8": 90.0}) is None
    assert s.recommend_num_thread({"auto": 100.0, "4": 105.0, "8": 103.0}) == 4
    assert s.recommend_num_thread({"auto": 100.0, "4": None, "8": 130.0, "12": 120.0}) == 8
    assert s.recommend_num_thread({"4": 130.0}) is None  # no auto baseline to compare against
    assert s.recommend_num_thread({}) is None


def test_tag_slug():
    assert s.tag_slug("qwen2.5:1.5b-instruct") == "qwen2_5_1_5b_instruct"
    assert s.tag_slug("qwen2.5:7b-instruct-q4_K_S") == "qwen2_5_7b_instruct_q4_k_s"


def test_ollama_env_values_redacted_when_unsafe():
    text = (
        "Environment=OLLAMA_HOST=0.0.0.0 OLLAMA_KV_CACHE_TYPE=q8_0 PATH=/usr/bin "
        "OLLAMA_MODELS=/usr/share/ollama/models"
    )
    parsed = s.parse_systemctl_environment(text)
    assert parsed["OLLAMA_MODELS"] == "/usr/share/ollama/models"
    redacted = s.redact_env(parsed)
    assert redacted["OLLAMA_MODELS"] == "redacted"
    assert redacted["OLLAMA_KV_CACHE_TYPE"] == "q8_0"
    assert "PATH" not in redacted
    assert s.redact_env({"OLLAMA_URL_LIKE": "http://x"})["OLLAMA_URL_LIKE"] == "redacted"
    assert s.parse_systemctl_environment(None) == {}


def test_derived_estimates_formula():
    est = s.derived_estimates(500.0, 4.0)
    assert est["est_report_s"]["value"] == pytest.approx(2600 / 500 + 450 / 4)
    assert est["est_followup_s"]["value"] == pytest.approx(2000 / 500 + 300 / 4)
    assert est["est_report_s"]["derived"] is True and "2600" in est["est_report_s"]["formula"]
    cold = s.derived_estimates(500.0, 4.0, cold_load_s=1.5)
    assert cold["est_report_s"]["value"] == pytest.approx(2600 / 500 + 450 / 4 + 1.5)
    assert s.derived_estimates(None, 4.0)["est_report_s"]["value"] is None


def test_classify_truncation():
    kw = dict(num_ctx=8192, estimated_input_tokens=9500)
    assert s.classify_truncation(None, errored=True, **kw) == "error"
    assert s.classify_truncation(8100, **kw) == "truncated_silently"
    assert s.classify_truncation(None, **kw) == "unknown"
    assert s.classify_truncation(9400, **kw) == "unknown"


def test_fixtures_are_marked_synthetic():
    for name in ("llm_prompt_en.json", "llm_prompt_vi.json"):
        fixture = s.load_fixture(s.FIXTURE_DIR / name)
        assert fixture["synthetic"] is True
        assert fixture["content"] == s.CONTENT_NOTE
        assert len(fixture["evidence"]) == 8
        assert [item["id"] for item in fixture["evidence"]] == [f"E{i}" for i in range(1, 9)]


# ----------------------------------------------------------------------- stateful fake server
class FakeOllama:
    """Stateful MockTransport handler: one resident model, content depends on ``format``."""

    def __init__(self, *, models=None, eval_duration_ns=10_000_000_000, resident=None, fail_chat_after=None):
        self.models = models or {MODEL: f"sha256:{DIGEST}"}
        self.eval_duration_ns = eval_duration_ns
        self.loaded = resident
        self.fail_chat_after = fail_chat_after
        self.paths: list[str] = []
        self.chat_bodies: list[dict] = []

    def transport(self):
        return httpx.MockTransport(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.paths.append(path)
        body = json.loads(request.content) if request.content else {}
        if path == "/api/version":
            return httpx.Response(200, json={"version": "0.32.4"})
        if path == "/api/tags":
            return httpx.Response(
                200,
                json={"models": [{"name": t, "model": t, "digest": d, "size": 1} for t, d in self.models.items()]},
            )
        if path == "/api/ps":
            if self.loaded is None:
                return httpx.Response(200, json={"models": []})
            entry = {
                "name": self.loaded,
                "model": self.loaded,
                "digest": (self.models.get(self.loaded) or "sha256:" + "1" * 64),
                "size": 6_000_000_000,
                "size_vram": 3_000_000_000,
                "expires_at": "2026-10-05T05:00:00Z",
                "context_length": 8192,
            }
            return httpx.Response(200, json={"models": [entry]})
        if path == "/api/generate":
            if body.get("keep_alive") == 0:
                self.loaded = None
            return httpx.Response(200, json={"done": True, "done_reason": "unload"})
        if path == "/api/chat":
            self.chat_bodies.append(body)
            if self.fail_chat_after is not None and len(self.chat_bodies) > self.fail_chat_after:
                return httpx.Response(500, json={"error": "model runner has unexpectedly stopped"})
            self.loaded = body["model"]
            pieces = ["Alpha", " beta", " gamma"]
            if body.get("format"):
                pieces = ['{"answer": "x", ', '"citations": ["E1"]}']
            lines = [
                json.dumps({"model": body["model"], "message": {"role": "assistant", "content": p}, "done": False})
                for p in pieces
            ]
            final = dict(FINAL_CHUNK, model=body["model"], eval_duration=self.eval_duration_ns)
            lines.append(json.dumps(final))
            return httpx.Response(200, content=("\n".join(lines) + "\n").encode("utf-8"))
        return httpx.Response(404, json={"error": "not served by the fake"})


class FakeSampler:
    """Replaces ResourceSampler so offline tests do not depend on this machine's /proc."""

    swap = 0

    def __init__(self):
        self.mem_available_min_bytes = 6 * GIB
        self.gpu_used_mib_peak = 3200
        self.pswpout_delta = type(self).swap
        self.ollama_rss_peak = {"vm": 5 * GIB, "anon": 2 * GIB, "file": 3 * GIB}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


JOURNAL = "Oct 05 05:10:00 host ollama[1]: llm_load_tensors: offloaded 20/29 layers to GPU\n"


def _probes(*, gpu=300, mem=4 * GIB, swap=0, environment="Environment=OLLAMA_HOST=0.0.0.0 OLLAMA_MODELS=/x/y"):
    FakeSampler.swap = swap
    return s.Probes(
        gpu_used_mib=lambda: gpu,
        meminfo=lambda: {"MemAvailable": mem, "SwapTotal": 8 * GIB, "SwapFree": 8 * GIB},
        systemctl_environment=lambda: environment,
        journal_since=lambda since: JOURNAL,
        sampler=FakeSampler,
        sleep=lambda seconds: None,
    )


def _matrix_args(out, **over):
    values = dict(threads="auto,4,8,12", fallback_for=None)
    values.update(over)
    return _args(out, **values)


def test_full_matrix_offline_layout(tmp_path):
    fake = FakeOllama(resident="qwen3:30b-a3b-instruct-2507-q4_K_M")
    out = tmp_path / "llm_runtime.json"

    s.run(ollamalib.OllamaClient(transport=fake.transport()), _matrix_args(out), allowed_root=tmp_path, probes=_probes())

    env = json.loads(out.read_text(encoding="utf-8"))
    assert env["honesty_level"] == "REAL-VERIFIED"
    results = env["results"]
    assert "thin_path" not in results
    ctx8192 = results["runs"]["ctx8192"]
    assert ctx8192["cold"]["decode_tok_s"] == pytest.approx(4.0)
    assert len(ctx8192["warm"]) == 3
    assert ctx8192["summary"]["decode_tok_s_median"] == pytest.approx(4.0)
    assert ctx8192["summary"]["reload_detected"] is True  # the fake reports a 1.5 s load on every run
    assert len(results["runs"]["ctx4096"]["warm"]) == 2
    assert results["runs"]["ctx4096"]["summary"]["decode_tok_s_median"] == pytest.approx(4.0)
    placement = results["placement"]["ctx8192"]
    assert placement["gpu_fraction"] == pytest.approx(0.5)
    assert placement["layers_offloaded"] == 20 and placement["layers_total"] == 29
    assert "ps_raw" in placement and "layers_offloaded_reason" in placement
    assert results["memory"]["swap_out_pages_delta"] == 0
    assert results["memory"]["ollama_rss_vm_bytes"] == 5 * GIB
    assert set(results["thread_sweep"]["sweep"]) == {"auto", "4", "8", "12"}
    assert all(len(v["warm"]) == 2 for v in results["thread_sweep"]["sweep"].values())
    assert results["thread_sweep"]["recommended_num_thread"] is None
    structured = results["structured"]
    assert [len(structured[k]["runs"]) for k in ("k3", "k5", "k8")] == [3, 3, 3]
    assert structured["json_valid_rate"] == 1.0 and structured["enum_valid_rate"] == 1.0
    assert structured["k3"]["runs"][0]["chunks_count"] == 3
    assert results["determinism"]["deterministic"] is True and len(results["determinism"]["hashes"]) == 3
    assert len(results["vi"]["runs"]) == 2
    assert isinstance(results["unload"]["ps_empty_s"], float)
    assert isinstance(results["unload"]["vram_recovered_s"], float)
    assert results["derived"]["est_report_s"]["derived"] is True
    assert results["optional"] == {}
    preflight = results["preflight"]
    assert preflight["digest_match"] is True and preflight["ollama_env"]["OLLAMA_MODELS"] == "redacted"
    assert env["decision"]["verdict"] == "go" and env["decision"]["structured_output_ok"] is True
    assert env["decision"]["proposed_tag"] == MODEL
    notes = " ".join(env["notes"])
    assert "qwen3:30b-a3b-instruct-2507-q4_K_M" in notes  # the user's resident model is named
    assert "4.5 GiB" in notes  # MemAvailable of 4 GiB triggers the warning
    # request discipline: allowlisted paths only, num_gpu never sent, num_thread only in the sweep
    assert "/api/pull" not in fake.paths and set(fake.paths) <= ollamalib.ALLOWED_PATHS
    options = [b["options"] for b in fake.chat_bodies]
    assert {o["num_ctx"] for o in options} >= {8192, 4096}
    assert all("num_gpu" not in o for o in options)
    assert {o["num_thread"] for o in options if "num_thread" in o} == {4, 8, 12}
    assert fake.loaded is None  # the matrix ends with the model unloaded
    spikelib.sanitize(env, forbid_internal_ids=True)


def _sequenced_probes(first, later):
    """Probes whose first reading is ``first`` and every later one ``later`` (gpu_mib, mem, swap_used)."""
    import dataclasses

    counts = {"gpu": 0, "mem": 0}

    def gpu():
        counts["gpu"] += 1
        return (first if counts["gpu"] == 1 else later)[0]

    def mem():
        counts["mem"] += 1
        g, available, swap_used = first if counts["mem"] == 1 else later
        return {"MemAvailable": available, "SwapTotal": 8 * GIB, "SwapFree": 8 * GIB - swap_used}

    return dataclasses.replace(_probes(), gpu_used_mib=gpu, meminfo=mem)


def test_conditions_before_come_from_the_start_snapshot_not_write_time(tmp_path):
    """Regression (04-03 Rule 1): conditions.*_before must be the pre-run values."""
    fake = FakeOllama()
    out = tmp_path / "llm_runtime.json"
    probes = _sequenced_probes(first=(111, 7 * GIB, 0), later=(999, 5 * GIB, 6 * GIB))
    s.run(ollamalib.OllamaClient(transport=fake.transport()), _matrix_args(out), allowed_root=tmp_path, probes=probes)
    env = json.loads(out.read_text(encoding="utf-8"))
    cond = env["conditions"]
    assert cond["gpu_used_mib_before"] == 111
    assert cond["mem_available_bytes_before"] == 7 * GIB
    assert cond["swap_used_bytes_before"] == 0
    # later readings differ, so a write-time sample could not have produced the values above
    assert env["results"]["preflight"]["baseline"]["gpu_used_mib"] == 999


def test_blocked_envelope_also_carries_the_start_snapshot(tmp_path):
    def refuse(request):
        raise httpx.ConnectError("refused", request=request)

    out = tmp_path / "llm_runtime.json"
    probes = _sequenced_probes(first=(111, 7 * GIB, 0), later=(999, 5 * GIB, 6 * GIB))
    client = ollamalib.OllamaClient(transport=httpx.MockTransport(refuse))
    s.run(client, _matrix_args(out), allowed_root=tmp_path, probes=probes)
    env = json.loads(out.read_text(encoding="utf-8"))
    assert env["blocked_reason"] == "ollama_unreachable"
    assert env["conditions"]["gpu_used_mib_before"] == 111
    assert env["conditions"]["mem_available_bytes_before"] == 7 * GIB


def test_matrix_verdict_fallback_on_swap_names_q4_k_s(tmp_path):
    fake = FakeOllama()
    out = tmp_path / "llm_runtime.json"
    s.run(
        ollamalib.OllamaClient(transport=fake.transport()),
        _matrix_args(out),
        allowed_root=tmp_path,
        probes=_probes(swap=3000, mem=8 * GIB),
    )
    env = json.loads(out.read_text(encoding="utf-8"))
    assert env["decision"]["verdict"] == "fallback"
    assert env["decision"]["proposed_tag"] == "qwen2.5:7b-instruct-q4_K_S"
    assert "4.5 GiB" not in " ".join(env["notes"])


@pytest.mark.parametrize(
    "probe_kwargs",
    [{"gpu": 2000}, {"mem": 3 * GIB}],
    ids=["gpu_busy", "low_mem_available"],
)
def test_window_refused_writes_nothing(tmp_path, probe_kwargs):
    fake = FakeOllama()
    out = tmp_path / "llm_runtime.json"
    with pytest.raises(s.WindowRefused) as caught:
        s.run(
            ollamalib.OllamaClient(transport=fake.transport()),
            _matrix_args(out),
            allowed_root=tmp_path,
            probes=_probes(**probe_kwargs),
        )
    assert not out.exists()
    assert "/api/chat" not in fake.paths
    assert caught.value.details  # the numbers are reported to the operator


def test_window_refusal_threshold_is_inclusive_at_the_limits(tmp_path):
    fake = FakeOllama()
    out = tmp_path / "llm_runtime.json"
    s.run(
        ollamalib.OllamaClient(transport=fake.transport()),
        _matrix_args(out),
        allowed_root=tmp_path,
        probes=_probes(gpu=1024, mem=int(3.5 * GIB)),
    )
    assert out.exists()  # exactly 1024 MiB and exactly 3.5 GiB are allowed


def test_matrix_midrun_error_is_recorded_as_blocked(tmp_path):
    fake = FakeOllama(fail_chat_after=2)
    out = tmp_path / "llm_runtime.json"
    s.run(ollamalib.OllamaClient(transport=fake.transport()), _matrix_args(out), allowed_root=tmp_path, probes=_probes())
    env = json.loads(out.read_text(encoding="utf-8"))
    assert env["honesty_level"] == "BLOCKED"
    assert env["blocked_reason"].startswith("measurement_failed")
    assert env["decision"]["verdict"] == "blocked"
    assert len(env["results"]["runs"]["ctx8192"]["warm"]) == 1  # what was measured stays visible


def test_fallback_mode_rewrites_only_the_primary_decision(tmp_path):
    bench = tmp_path / "experiments" / "benchmarks"
    primary = bench / "llm_runtime.json"
    s.run(
        ollamalib.OllamaClient(transport=FakeOllama(eval_duration_ns=40_000_000_000).transport()),
        _matrix_args(primary),
        allowed_root=bench,
        probes=_probes(mem=8 * GIB),
    )
    before = json.loads(primary.read_text(encoding="utf-8"))
    assert before["decision"]["verdict"] == "fallback"
    assert before["decision"]["proposed_tag"] == "qwen2.5:1.5b-instruct"  # 1.0 tok/s decode

    small = "qwen2.5:1.5b-instruct"
    small_digest = "c" * 64
    fallback_file = bench / "llm_runtime_qwen2_5_1_5b_instruct.json"
    fake = FakeOllama(models={small: f"sha256:{small_digest}"})
    s.run(
        ollamalib.OllamaClient(transport=fake.transport()),
        _matrix_args(fallback_file, model=small, expect_digest=small_digest, fallback_for=primary),
        allowed_root=bench,
        probes=_probes(mem=8 * GIB),
    )
    assert json.loads(fallback_file.read_text(encoding="utf-8"))["results"]["preflight"]["digest_pin_source"] == (
        "measured_after_user_pull"
    )
    after = json.loads(primary.read_text(encoding="utf-8"))
    assert after["results"] == before["results"]  # only the decision changed
    decision = after["decision"]
    assert decision["verdict"] == "fallback"
    assert decision["proposed_tag"] == small and decision["proposed_digest"] == small_digest
    assert spikelib.resolve_evidence_pointer(decision["evidence"], repo=tmp_path)


def test_fallback_mode_requires_a_fallback_verdict_on_the_primary(tmp_path):
    bench = tmp_path / "experiments" / "benchmarks"
    primary = bench / "llm_runtime.json"
    s.run(
        ollamalib.OllamaClient(transport=FakeOllama().transport()),
        _matrix_args(primary),
        allowed_root=bench,
        probes=_probes(mem=8 * GIB),
    )
    assert json.loads(primary.read_text(encoding="utf-8"))["decision"]["verdict"] == "go"
    small = "qwen2.5:1.5b-instruct"
    fake = FakeOllama(models={small: "sha256:" + "d" * 64})
    with pytest.raises(s.FallbackError):
        s.run(
            ollamalib.OllamaClient(transport=fake.transport()),
            _matrix_args(bench / "llm_runtime_x.json", model=small, expect_digest="d" * 64, fallback_for=primary),
            allowed_root=bench,
            probes=_probes(mem=8 * GIB),
        )
    assert fake.paths == []  # refused before any network call


def test_safe_error_head_truncates_and_redacts():
    assert ollamalib.safe_error_head(None) is None
    assert ollamalib.safe_error_head("x" * 500) == "x" * 200
    assert ollamalib.safe_error_head("cannot open /home/someone/model.gguf") == "redacted: PATH_LIKE"
    assert ollamalib.safe_error_head("see http://example.org/x") == "redacted: URL"
