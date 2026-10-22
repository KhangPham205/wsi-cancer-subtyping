"""SPK-02 (part 1): bge-m3 embedder runtime on this machine (Ollama), ADR-30 draft.

Operator-run measurement script (not pytest, not product code). It measures cold
and warm CPU latency, batching, numerical agreement between batched/single and
CPU/GPU calls, whether ``options.num_gpu: 0`` is honoured while Qwen is resident,
and what ``truncate: false`` does on an over-long input. Numbers are runtime
measurements on synthetic fixtures only.

    src/backend/.venv/bin/python experiments/spikes/spike_embedder_runtime.py \\
        --model bge-m3:567m --expect-digest-prefix 790764642607 \\
        --llm-model qwen2.5:7b-instruct-q4_K_M \\
        --out experiments/benchmarks/embedder_runtime.json

The script never pulls a model (ADR-28). It follows the SPK-01 window rules
(D-20): exit code 3 means the window is not clean and nothing is written.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import ollamalib  # noqa: E402
import spike_llm_runtime as llm  # noqa: E402  (shares the window rules, Probes and BLOCKED shape)
import spikelib  # noqa: E402

SPIKE_ID = "SPK-02"
ADR = "ADR-30"
RESULT_NAME = "embedder_runtime"
MODEL = "bge-m3:567m"
DIGEST_PREFIX = "790764642607"
FIXTURE = _HERE / "fixtures" / "embed_texts.json"

COSINE_TARGET = 0.999  # inclusive (D-28)
EXPECTED_DIM = 1024
OVERFLOW_CHARS = 44_000  # about 10k tokens, more than the 8192-token context
COLD_RUNS = 3
BATCH_RUNS = 3
KEEP_ALIVE_WARM = "5m"

safe_error_head = ollamalib.safe_error_head


# --------------------------------------------------------------------------- pure helpers
def build_embed_body(
    model: str, inputs: Sequence[str] | str, *, keep_alive: str, num_gpu: int | None = 0
) -> dict[str, Any]:
    """The ``/api/embed`` body as Phase 12's query embedder sends it.

    ``truncate`` is always false. ``num_gpu=None`` is the default placement and
    has no ``options`` key (the CPU-vs-GPU comparison run).
    """
    body: dict[str, Any] = {
        "model": model,
        "input": inputs if isinstance(inputs, str) else list(inputs),
        "truncate": False,
        "keep_alive": keep_alive,
    }
    if num_gpu is not None:
        body["options"] = {"num_gpu": num_gpu}
    return body


def embed_call(
    client: ollamalib.OllamaClient,
    model: str,
    inputs: Sequence[str] | str,
    *,
    keep_alive: str,
    num_gpu: int | None = 0,
) -> dict[str, Any]:
    """Send exactly :func:`build_embed_body` through the allowlisted client."""
    return client.embed(
        model,
        inputs,
        truncate=False,
        keep_alive=keep_alive,
        options=None if num_gpu is None else {"num_gpu": num_gpu},
    )


def detect_eviction(
    ps_before: Sequence[Mapping[str, Any]], ps_after: Sequence[Mapping[str, Any]], llm_model: str
) -> dict[str, Any]:
    """Was the LLM still resident after the embed call? (``None`` when it was not loaded before.)"""
    before = next((e for e in ps_before if e["name"] == llm_model), None)
    after = next((e for e in ps_after if e["name"] == llm_model), None)
    evicted: bool | None = None if before is None else after is None
    return {
        "qwen_evicted": evicted,
        "qwen_size_vram_before": before["size_vram"] if before else None,
        "qwen_size_vram_after": after["size_vram"] if after else None,
    }


def num_gpu0_honoured(ps: Sequence[Mapping[str, Any]], model: str) -> bool | None:
    """True only when the embedder entry in ``/api/ps`` has ``size_vram`` exactly 0."""
    entry = next((e for e in ps if e["name"] == model), None)
    if entry is None or not isinstance(entry.get("size_vram"), (int, float)):
        return None
    return entry["size_vram"] == 0


def meets_cosine_target(stats: Mapping[str, Any], min_cos: float = COSINE_TARGET) -> bool:
    """Inclusive: ``min`` equal to the target meets it."""
    return stats["min"] >= min_cos


def decide_embedder(
    *,
    dim: int,
    batched_ok: bool,
    gpu_ok: bool,
    co_residency_measured: bool,
    digest: str | None = None,
) -> dict[str, Any]:
    """ADR-30 verdict for the embedder: ``go`` or ``blocked``.

    A cosine value below the target and an ignored ``num_gpu: 0`` are findings
    (open risks for Phase 12), not blockers.
    """
    if dim != EXPECTED_DIM:
        return {"verdict": "blocked", "reasons": ["dim_not_1024"], "recommended": {}, "adr": ADR}
    if not co_residency_measured:
        return {"verdict": "blocked", "reasons": ["co_residency_not_measured"], "recommended": {}, "adr": ADR}
    reasons = ["embedder_runtime_measured"]
    if not batched_ok:
        reasons.append("open_risk_cosine_batched_vs_single_below_target")
    if not gpu_ok:
        reasons.append("open_risk_cosine_cpu_vs_gpu_below_target")
    return {
        "verdict": "go",
        "reasons": reasons,
        "recommended": {"num_gpu": 0, "keep_alive": KEEP_ALIVE_WARM, "digest": digest},
        "adr": ADR,
    }


def load_fixture(path: Path = FIXTURE) -> dict[str, Any]:
    fixture = json.loads(Path(path).read_text(encoding="utf-8"))
    if fixture.get("synthetic") is not True:
        raise ValueError("fixture must be marked synthetic")
    return fixture


def overflow_text(passages: Sequence[str], chars: int = OVERFLOW_CHARS) -> str:
    """About 10k tokens built by repeating fixture passages (never stored)."""
    pieces: list[str] = []
    total = 0
    index = 0
    while total < chars:
        piece = passages[index % len(passages)]
        pieces.append(piece)
        total += len(piece) + 1
        index += 1
    return " ".join(pieces)


# --------------------------------------------------------------------------- measurement
def _timed_embed(
    client: ollamalib.OllamaClient,
    model: str,
    inputs: Sequence[str] | str,
    *,
    keep_alive: str,
    num_gpu: int | None = 0,
) -> tuple[float, dict[str, Any]]:
    """Wall time in ms and the parsed JSON of a successful embed call (HTTP errors raise)."""
    started = time.perf_counter()
    result = embed_call(client, model, inputs, keep_alive=keep_alive, num_gpu=num_gpu)
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    if result["http_status"] != 200 or not isinstance(result["json"], dict):
        raise ollamalib.OllamaHTTPError(result["http_status"], safe_error_head(result["error_head"]) or "")
    return elapsed_ms, result["json"]


def _ns_to_ms(value: Any) -> float | None:
    return value / 1e6 if isinstance(value, (int, float)) else None


def _array(embeddings: Sequence[Sequence[float]]) -> np.ndarray:
    return np.asarray(embeddings, dtype=np.float32)


def _cosine(a: np.ndarray, b: np.ndarray) -> dict[str, Any]:
    stats = spikelib.cosine_stats(a, b)
    return {**stats, "meets_min_0999": meets_cosine_target(stats)}


def _measure(
    client: ollamalib.OllamaClient,
    args: argparse.Namespace,
    probes: llm.Probes,
    results: dict[str, Any],
    fixture: dict[str, Any],
    llm_present: bool,
) -> dict[str, Any]:
    model = args.model
    queries: list[str] = fixture["queries"]
    passages: list[str] = fixture["passages"]

    # cold CPU: 3 runs, the model unloaded between runs
    cold_runs: list[dict[str, Any]] = []
    results["cold_cpu"] = {"runs": cold_runs, "method": "unload, then one embed with keep_alive 0 on the CPU"}
    for _ in range(COLD_RUNS):
        llm._unload_and_wait(client)
        wall_ms, body = _timed_embed(client, model, [queries[0]], keep_alive="0")
        cold_runs.append({"cold_ms": wall_ms, "load_ms": _ns_to_ms(body.get("load_duration"))})
    results["cold_cpu"]["cold_ms_median"] = statistics.median(r["cold_ms"] for r in cold_runs)

    # warm CPU: 20 single queries after one loading call
    llm._unload_and_wait(client)
    warmup_ms, _ = _timed_embed(client, model, [passages[0]], keep_alive=KEEP_ALIVE_WARM)
    timings = [_timed_embed(client, model, [text], keep_alive=KEEP_ALIVE_WARM)[0] for text in queries]
    pct = spikelib.percentiles(timings, (50, 95))
    results["warm_cpu"] = {
        "n": len(timings),
        "p50_ms": pct["p50"],
        "p95_ms": pct["p95"],
        "warmup_ms": warmup_ms,
        "method": "spikelib.percentiles (linear interpolation, numpy percentile) over single-query calls",
    }

    # batch of 16 passages in one call (3 repeats, median)
    batch_times: list[float] = []
    batched: np.ndarray | None = None
    for _ in range(BATCH_RUNS):
        wall_ms, body = _timed_embed(client, model, passages, keep_alive=KEEP_ALIVE_WARM)
        batch_times.append(wall_ms)
        if batched is None:
            batched = _array(body["embeddings"])
    assert batched is not None
    batch_ms = statistics.median(batch_times)
    results["batch"] = {
        "n_texts": len(passages),
        "approx_tokens_per_text": 320,
        "runs_ms": batch_times,
        "batch_ms": batch_ms,
        "per_item_ms": batch_ms / len(passages),
    }

    # batched vs single (CPU), dimension and norms
    single = _array([_timed_embed(client, model, [text], keep_alive=KEEP_ALIVE_WARM)[1]["embeddings"][0] for text in passages])
    results["cosine"] = {"batched_vs_single": _cosine(batched, single), "target_min": COSINE_TARGET}
    results["dim"] = int(batched.shape[1])
    norms = np.linalg.norm(batched.astype(np.float64), axis=1)
    results["l2_norm"] = {"min": float(norms.min()), "max": float(norms.max())}

    # CPU vs GPU: default placement with no other model loaded
    llm._unload_and_wait(client)
    gpu_ms, body = _timed_embed(client, model, passages, keep_alive=KEEP_ALIVE_WARM, num_gpu=None)
    placement = [e for e in ollamalib.parse_ps(client.ps()) if e["name"] == model]
    gpu = _array(body["embeddings"])
    results["cosine"]["cpu_vs_gpu"] = {
        **_cosine(batched, gpu),
        "gpu_batch_ms": gpu_ms,
        "gpu_run_size_vram": placement[0]["size_vram"] if placement else None,
    }
    llm._unload_and_wait(client)

    # co-residency: Qwen warm, then a CPU embed; does Qwen stay and is num_gpu 0 honoured?
    co_measured = False
    if not llm_present:
        results["co_residency"] = {"honesty_level": "BLOCKED", "reason": "llm_model_missing"}
    else:
        with probes.sampler() as sampler:
            client.chat_stream(
                args.llm_model,
                [{"role": "user", "content": "Reply with the single word ready."}],
                options=llm.build_request_options(8192, 8),
                keep_alive="10m",
            )
            ps_before = ollamalib.parse_ps(client.ps())
            _timed_embed(client, model, [queries[0]], keep_alive=KEEP_ALIVE_WARM)
            ps_after = ollamalib.parse_ps(client.ps())
        bge_after = [e for e in ps_after if e["name"] == model]
        results["co_residency"] = {
            "honesty_level": "REAL-VERIFIED",
            **detect_eviction(ps_before, ps_after, args.llm_model),
            "num_gpu0_honoured": num_gpu0_honoured(ps_after, model),
            "bge_size_vram": bge_after[0]["size_vram"] if bge_after else None,
            "mem_available_min_bytes": sampler.mem_available_min_bytes,
            "swap_out_pages_delta": sampler.pswpout_delta,
            "keep_alive": KEEP_ALIVE_WARM,
        }
        co_measured = True

    # truncate:false overflow: record what actually happens (RESEARCH A1)
    text = overflow_text(passages)
    result = embed_call(client, model, [text], keep_alive="0")
    parsed = result["json"] if isinstance(result["json"], dict) else {}
    results["overflow"] = {
        "input_chars": len(text),
        "http_status": result["http_status"],
        "error_head": safe_error_head(result["error_head"]),
        "prompt_eval_count": parsed.get("prompt_eval_count"),
        "embeddings_returned": len(parsed.get("embeddings") or []) if result["http_status"] == 200 else 0,
        "outcome": "error" if result["http_status"] >= 400 else "accepted",
    }
    return {"co_measured": co_measured, "batched_ok": results["cosine"]["batched_vs_single"]["meets_min_0999"]}


# --------------------------------------------------------------------------- run
def _blocked(
    args: argparse.Namespace,
    reason: str,
    results: dict[str, Any],
    notes: list[str],
    *,
    version: str | None,
    allowed_root: Path | None,
    start_snapshot: dict[str, Any] | None = None,
) -> Path:
    env = spikelib.make_envelope(
        spike_id=SPIKE_ID,
        name=RESULT_NAME,
        results=results,
        decision={"verdict": "blocked", "reasons": [reason], "recommended": {}, "adr": ADR},
        honesty_level="BLOCKED",
        blocked_reason=reason,
        conditions={"notes": [llm.CONTENT_NOTE, *notes]},
        start_snapshot=start_snapshot,
        packages=("httpx", "numpy"),
        ollama_version=version,
        notes=notes,
    )
    return spikelib.write_result(args.out, env, allowed_root=allowed_root)


def run(
    client: ollamalib.OllamaClient,
    args: argparse.Namespace,
    *,
    allowed_root: Path | None = None,
    probes: llm.Probes | None = None,
) -> Path:
    """Preflight -> window check -> bge-m3 measurements -> ADR-30 verdict -> envelope."""
    probes = probes or llm.Probes()
    # taken before anything is unloaded or measured: make_envelope runs after the measurement
    start = spikelib.conditions_snapshot(gpu_probe=probes.gpu_used_mib, mem_probe=probes.meminfo)
    notes: list[str] = []
    prefix = (args.expect_digest_prefix or "").lower()
    preflight: dict[str, Any] = {"model_present": False, "digest_prefix_expected": prefix, "digest_prefix_match": False}
    results: dict[str, Any] = {"preflight": preflight}
    try:
        version = client.version()
        tags = client.tags()
    except ollamalib.OllamaUnavailable:
        preflight["reachable"] = False
        return _blocked(
            args,
            "ollama_unreachable",
            results,
            notes,
            version=None,
            allowed_root=allowed_root,
            start_snapshot=start,
        )
    preflight["reachable"] = True
    preflight["ollama_version"] = version

    entry = llm._find_model_entry(tags, args.model)
    if entry is None:
        return _blocked(
            args,
            "model_missing",
            results,
            notes,
            version=version,
            allowed_root=allowed_root,
            start_snapshot=start,
        )
    preflight["model_present"] = True
    digest = ollamalib.normalise_digest(entry.get("digest")) or ""
    preflight["digest_tags"] = digest
    preflight["digest_prefix_match"] = bool(prefix) and digest.startswith(prefix)
    if not preflight["digest_prefix_match"]:
        return _blocked(
            args,
            "digest_prefix_mismatch",
            results,
            notes,
            version=version,
            allowed_root=allowed_root,
            start_snapshot=start,
        )
    llm_present = llm._find_model_entry(tags, args.llm_model) is not None
    if not llm_present:
        notes.append("the co-residency LLM is not pulled: that item is recorded as BLOCKED")

    try:
        llm._preflight_window(client, probes, notes, preflight)
    except ollamalib.OllamaUnavailable:
        return _blocked(
            args,
            "unload_timeout",
            results,
            notes,
            version=version,
            allowed_root=allowed_root,
            start_snapshot=start,
        )

    fixture = load_fixture()
    results["fixture"] = {
        "name": "embed_texts",
        "synthetic": True,
        "content": llm.CONTENT_NOTE,
        "queries": len(fixture["queries"]),
        "passages": len(fixture["passages"]),
    }
    try:
        measured = _measure(client, args, probes, results, fixture, llm_present)
    except ollamalib.OllamaUnavailable as exc:
        status = getattr(exc, "status", None)
        notes.append(f"measurement stopped: {type(exc).__name__}" + (f" (HTTP {status})" if status else ""))
        try:
            client.unload_all()
        except ollamalib.OllamaUnavailable:
            notes.append("the models could not be unloaded after the failure")
        return _blocked(
            args,
            f"measurement_failed: {type(exc).__name__}",
            results,
            notes,
            version=version,
            allowed_root=allowed_root,
            start_snapshot=start,
        )
    results["digest"] = digest
    try:  # leave Ollama empty (D-20 step 3); a failure here is only a note
        client.unload_all()
        if client.wait_ps_empty(llm.UNLOAD_TIMEOUT_S) is None:
            notes.append("a model was still listed by /api/ps 30 s after the final unload")
    except ollamalib.OllamaUnavailable:
        notes.append("the final unload failed")

    gpu_ok = results["cosine"]["cpu_vs_gpu"]["meets_min_0999"]
    decision = decide_embedder(
        dim=results["dim"],
        batched_ok=measured["batched_ok"],
        gpu_ok=gpu_ok,
        co_residency_measured=measured["co_measured"],
        digest=digest,
    )
    blocked = decision["verdict"] == "blocked"
    env = spikelib.make_envelope(
        spike_id=SPIKE_ID,
        name=RESULT_NAME,
        results=results,
        decision=decision,
        start_snapshot=start,
        honesty_level="BLOCKED" if blocked else "REAL-VERIFIED",
        blocked_reason=decision["reasons"][0] if blocked else None,
        conditions={
            "notes": [
                llm.CONTENT_NOTE,
                llm.COLD_NOTE,
                "the truncate:false overflow outcome is recorded as observed, not assumed (RESEARCH A1)",
            ],
            "percentile_method": "spikelib.percentiles: linear interpolation (numpy percentile)",
        },
        packages=("httpx", "numpy"),
        ollama_version=version,
        unverified=["the tags-endpoint digest equals the registry manifest digest"],
        notes=notes,
    )
    return spikelib.write_result(args.out, env, allowed_root=allowed_root)


# --------------------------------------------------------------------------- CLI
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default=MODEL, help="Ollama embedding tag to measure")
    parser.add_argument("--expect-digest-prefix", default=DIGEST_PREFIX, help="leading hex digits of the digest")
    parser.add_argument("--llm-model", default=llm.PINNED_MODEL, help="LLM used for the co-residency check")
    parser.add_argument("--ollama-url", default=ollamalib.DEFAULT_BASE_URL)
    parser.add_argument("--out", required=True, help="result JSON inside experiments/benchmarks/")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        args.out = spikelib.resolve_cli_path(args.out, kind="benchmark_out")
    except spikelib.SpikePathError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    client = ollamalib.OllamaClient(args.ollama_url)
    try:
        path = run(client, args)
    except llm.WindowRefused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        for key, value in exc.details.items():
            print(f"  {key}: {value}", file=sys.stderr)
        print("free resources and re-run; the thresholds are never lowered (D-20)", file=sys.stderr)
        return 3
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
