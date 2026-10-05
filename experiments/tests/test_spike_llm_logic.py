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
    transport, paths = _fake_ollama()
    client = ollamalib.OllamaClient(transport=transport)
    out = tmp_path / "llm_runtime.json"

    written = s.run(client, _args(out), allowed_root=tmp_path)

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
    assert "/api/pull" not in paths
    assert set(paths) <= ollamalib.ALLOWED_PATHS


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
