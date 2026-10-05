"""SPK-01: Qwen2.5-7B-Instruct runtime on this machine (Ollama), R-15 go/fallback.

Operator-run measurement script (not pytest, not product code). Measures speed,
memory and placement of the pinned model through the local Ollama server and
writes a ``spike-result/1.0`` envelope to ``experiments/benchmarks/``. The
numbers are runtime measurements on synthetic fixtures only: they are never
quality or product claims.

    src/backend/.venv/bin/python experiments/spikes/spike_llm_runtime.py \\
        --model qwen2.5:7b-instruct-q4_K_M --expect-digest <sha256> \\
        --out experiments/benchmarks/llm_runtime.json

The script never pulls a model (ADR-28): the user pulls. See
``experiments/spikes/README.md`` for the measurement-window rules (D-20).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import ollamalib  # noqa: E402
import spikelib  # noqa: E402

SPIKE_ID = "SPK-01"
ADR = "ADR-29"
RESULT_NAME = "llm_runtime"
PINNED_MODEL = "qwen2.5:7b-instruct-q4_K_M"
PINNED_DIGEST = "845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e"

CONTENT_NOTE = "synthetic fixture; runtime measurement only"
COLD_NOTE = (
    "cold means not resident in Ollama (after a keep_alive 0 unload); "
    "the OS page cache is not dropped because that needs sudo"
)
FIXTURE_DIR = _HERE / "fixtures"
EN_FIXTURE = FIXTURE_DIR / "llm_prompt_en.json"

DECODE_MIN_TOK_S = 2.0  # R-15, inclusive
SWAP_MAX_PAGES = 2560  # R-15, inclusive (10 MiB of 4 KiB pages)
GPU_FREE_MAX_MIB = 1024  # D-20 preflight: non-Ollama GPU use above this is not "free"


# --------------------------------------------------------------------------- pure helpers
def build_request_options(
    num_ctx: int,
    num_predict: int,
    *,
    num_thread: int | None = None,
    num_gpu: int | None = None,
) -> dict[str, Any]:
    """The D-23 request options (the same as the Phase 13 sampling options).

    ``num_thread`` is added only when given (thread sweep); ``num_gpu`` only when
    it is explicitly 0 (the optional ``--cpu-only-test``).
    """
    options: dict[str, Any] = {
        "num_ctx": num_ctx,
        "num_batch": 512,
        "temperature": 0,
        "seed": 42,
        "top_k": 20,
        "top_p": 0.8,
        "repeat_penalty": 1.0,
        "num_predict": num_predict,
    }
    if num_thread is not None:
        options["num_thread"] = num_thread
    if num_gpu == 0:
        options["num_gpu"] = 0
    return options


def _rate(count: Any, duration_ns: Any) -> float | None:
    if not isinstance(count, (int, float)) or not isinstance(duration_ns, (int, float)):
        return None
    if duration_ns <= 0:
        return None
    return count / (duration_ns / 1e9)


def rates_from_final_chunk(final: dict[str, Any]) -> dict[str, Any]:
    """Load time and token rates from the final ``/api/chat`` chunk (D-25).

    Durations are nanoseconds. A zero or missing duration gives ``None``.
    """
    load_ns = final.get("load_duration")
    load_s = load_ns / 1e9 if isinstance(load_ns, (int, float)) else None
    return {
        "load_s": load_s,
        "prefill_tok_s": _rate(final.get("prompt_eval_count"), final.get("prompt_eval_duration")),
        "decode_tok_s": _rate(final.get("eval_count"), final.get("eval_duration")),
        "prompt_eval_count": final.get("prompt_eval_count"),
        "eval_count": final.get("eval_count"),
    }


def decide_verdict(
    *,
    reachable: bool,
    model_present: bool,
    digest_match: bool,
    allow_digest_mismatch: bool,
    size_vram: int | float | None,
    gpu_free: bool,
    decode_medians_8192_warm: float | None,
    swap_out_pages_delta: int | None,
    json_valid_rate: float | None = None,
    enum_valid_rate: float | None = None,
) -> dict[str, Any]:
    """R-15 decision, first version: the BLOCKED rules and the go threshold (D-26).

    Task 2 completes it (fallback candidates, structured-output finding,
    recommended settings).
    """
    recommended: dict[str, Any] = {"num_ctx": 8192, "keep_alive_after_job": "10m"}
    if not reachable:
        return {"verdict": "blocked", "reasons": ["ollama_unreachable"], "recommended": {}}
    if not model_present:
        return {"verdict": "blocked", "reasons": ["model_missing"], "recommended": {}}
    if not digest_match and not allow_digest_mismatch:
        return {"verdict": "blocked", "reasons": ["digest_mismatch"], "recommended": {}}
    if size_vram == 0 and gpu_free:
        return {"verdict": "blocked", "reasons": ["ollama_no_gpu"], "recommended": {}}
    if decode_medians_8192_warm is None or swap_out_pages_delta is None:
        return {"verdict": "blocked", "reasons": ["measurement_incomplete"], "recommended": {}}
    if decode_medians_8192_warm >= DECODE_MIN_TOK_S and swap_out_pages_delta <= SWAP_MAX_PAGES:
        return {"verdict": "go", "reasons": ["decode_and_swap_within_limits"], "recommended": recommended}
    return {"verdict": "fallback", "reasons": ["decode_or_swap_outside_limits"], "recommended": recommended}


# --------------------------------------------------------------------------- fixtures and messages
def load_fixture(path: Path = EN_FIXTURE) -> dict[str, Any]:
    fixture = json.loads(Path(path).read_text(encoding="utf-8"))
    if fixture.get("synthetic") is not True:
        raise ValueError("fixture must be marked synthetic")
    return fixture


def build_messages(fixture: dict[str, Any], *, marker: str | None = None) -> list[dict[str, str]]:
    """System + user messages from a fixture.

    ``marker`` is a short label placed at the start of the user message. Putting
    the varying part first keeps the evidence out of Ollama's prompt-prefix
    cache, so warm runs still measure a real prefill.
    """
    evidence = "\n".join(f"[{item['id']}] {item['text']}" for item in fixture["evidence"])
    head = f"Run label: {marker}\n\n" if marker else ""
    user = f"{head}Evidence:\n{evidence}\n\nQuestion: {fixture['question']}"
    return [
        {"role": "system", "content": fixture["system_prompt"]},
        {"role": "user", "content": user},
    ]


def _find_model_entry(tags_json: dict[str, Any], model: str) -> dict[str, Any] | None:
    wanted = model if ":" in model else f"{model}:latest"
    for entry in tags_json.get("models") or []:
        if wanted in (entry.get("name"), entry.get("model")):
            return entry
    return None


def _median(values: list[float | None]) -> float | None:
    clean = [v for v in values if isinstance(v, (int, float))]
    return float(statistics.median(clean)) if clean else None


def measure_chat(
    client: ollamalib.OllamaClient,
    model: str,
    messages: list[dict[str, str]],
    options: dict[str, Any],
    *,
    format: Any = None,  # noqa: A002
) -> dict[str, Any]:
    """One streamed chat turn reduced to the D-25 per-run metrics (no text kept)."""
    result = client.chat_stream(model, messages, options=options, format=format, keep_alive="10m")
    record = rates_from_final_chunk(result["final"])
    record.update(
        {
            "ttft_s": result["ttft_s"],
            "first_chunk_s": result["first_chunk_s"],
            "chunks_count": result["chunks_count"],
            "wall_s": result["wall_s"],
            "content_sha256": hashlib.sha256(result["content"].encode("utf-8")).hexdigest(),
        }
    )
    return record


# --------------------------------------------------------------------------- run
def _blocked(
    args: argparse.Namespace,
    reason: str,
    preflight: dict[str, Any],
    notes: list[str],
    *,
    version: str | None,
    allowed_root: Path | None,
) -> Path:
    verdict = decide_verdict(
        reachable=reason != "ollama_unreachable",
        model_present=reason != "model_missing",
        digest_match=reason != "digest_mismatch",
        allow_digest_mismatch=False,
        size_vram=None,
        gpu_free=False,
        decode_medians_8192_warm=None,
        swap_out_pages_delta=None,
    )
    decision = {**verdict, "adr": ADR, "structured_output_ok": None, "proposed_tag": None}
    env = spikelib.make_envelope(
        spike_id=SPIKE_ID,
        name=RESULT_NAME,
        results={"preflight": preflight},
        decision=decision,
        honesty_level="BLOCKED",
        blocked_reason=reason,
        conditions={"notes": [CONTENT_NOTE, *notes]},
        packages=("httpx", "numpy", "pydantic"),
        ollama_version=version,
        notes=notes,
    )
    return spikelib.write_result(args.out, env, allowed_root=allowed_root)


def run(client: ollamalib.OllamaClient, args: argparse.Namespace, *, allowed_root: Path | None = None) -> Path:
    """Preflight -> one cold chat at num_ctx 8192 -> rates -> R-15 verdict -> envelope.

    This is the thin end-to-end slice (Task 1); the full D-24 matrix extends it.
    Returns the path of the written JSON.
    """
    notes: list[str] = []
    model = args.model
    digest_expected = ollamalib.normalise_digest(args.expect_digest)
    preflight: dict[str, Any] = {
        "model_present": False,
        "digest_expected": digest_expected,
        "digest_tags": None,
        "digest_match": False,
        "digest_pin_source": "pinned_in_plan",
        "allow_digest_mismatch": bool(args.allow_digest_mismatch),
    }
    try:
        version = client.version()
        tags = client.tags()
    except ollamalib.OllamaUnavailable:
        preflight["reachable"] = False
        return _blocked(args, "ollama_unreachable", preflight, notes, version=None, allowed_root=allowed_root)
    preflight["reachable"] = True
    preflight["ollama_version"] = version

    entry = _find_model_entry(tags, model)
    if entry is None:
        return _blocked(args, "model_missing", preflight, notes, version=version, allowed_root=allowed_root)
    preflight["model_present"] = True
    digest_tags = ollamalib.normalise_digest(entry.get("digest"))
    preflight["digest_tags"] = digest_tags
    preflight["digest_match"] = digest_tags is not None and digest_tags == digest_expected
    if not preflight["digest_match"]:
        if not args.allow_digest_mismatch:
            return _blocked(args, "digest_mismatch", preflight, notes, version=version, allowed_root=allowed_root)
        notes.append("digest mismatch accepted by --allow-digest-mismatch")

    baseline_gpu = spikelib.gpu_used_mib()
    preflight["baseline"] = {"gpu_used_mib": baseline_gpu}
    fixture = load_fixture()
    messages = build_messages(fixture, marker="cold")
    options = build_request_options(8192, 450)
    with spikelib.ResourceSampler() as sampler:
        cold = measure_chat(client, model, messages, options)
    placement_entries = [e for e in ollamalib.parse_ps(client.ps()) if e["name"] == model]
    placement = placement_entries[0] if placement_entries else {}
    size_vram = placement.get("size_vram")
    gpu_free = baseline_gpu is not None and baseline_gpu <= GPU_FREE_MAX_MIB

    verdict = decide_verdict(
        reachable=True,
        model_present=True,
        digest_match=preflight["digest_match"],
        allow_digest_mismatch=bool(args.allow_digest_mismatch),
        size_vram=size_vram,
        gpu_free=gpu_free,
        decode_medians_8192_warm=cold["decode_tok_s"],
        swap_out_pages_delta=sampler.pswpout_delta,
    )
    decision = {
        **verdict,
        "adr": ADR,
        "structured_output_ok": None,
        "proposed_tag": model if verdict["verdict"] == "go" else None,
    }
    results = {
        "thin_path": True,
        "fixture": {
            "name": "llm_prompt_en",
            "synthetic": True,
            "content": CONTENT_NOTE,
            "approx_tokens": fixture.get("approx_tokens"),
        },
        "preflight": preflight,
        "runs": {
            "ctx8192": {
                "cold": cold,
                "warm": [],
                "summary": {
                    "decode_tok_s_median": cold["decode_tok_s"],
                    "prefill_tok_s_median": cold["prefill_tok_s"],
                    "ttft_s_median": cold["ttft_s"],
                    "load_s_cold": cold["load_s"],
                    "basis": "cold_only",
                },
            }
        },
        "placement": {
            "ctx8192": {
                "size": placement.get("size"),
                "size_vram": size_vram,
                "gpu_fraction": placement.get("gpu_fraction"),
            }
        },
        "memory": {
            "mem_available_min_bytes": sampler.mem_available_min_bytes,
            "swap_out_pages_delta": sampler.pswpout_delta,
            "gpu_used_mib_peak": sampler.gpu_used_mib_peak,
            "ollama_rss_vm_bytes": sampler.ollama_rss_peak["vm"],
            "ollama_rss_anon_bytes": sampler.ollama_rss_peak["anon"],
            "ollama_rss_file_bytes": sampler.ollama_rss_peak["file"],
        },
    }
    env = spikelib.make_envelope(
        spike_id=SPIKE_ID,
        name=RESULT_NAME,
        results=results,
        decision=decision,
        honesty_level="REAL-VERIFIED",
        conditions={"notes": [CONTENT_NOTE, COLD_NOTE]},
        packages=("httpx", "numpy", "pydantic"),
        ollama_version=version,
        notes=notes,
    )
    return spikelib.write_result(args.out, env, allowed_root=allowed_root)


# --------------------------------------------------------------------------- CLI
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default=PINNED_MODEL, help="Ollama tag to measure")
    parser.add_argument(
        "--expect-digest",
        default=None,
        help="full sha256 digest the tag must have (defaults to the pinned digest for the pinned tag)",
    )
    parser.add_argument("--allow-digest-mismatch", action="store_true", help="measure anyway (recorded in notes)")
    parser.add_argument("--ollama-url", default=ollamalib.DEFAULT_BASE_URL)
    parser.add_argument("--threads", default="auto,4,8,12", help="num_thread sweep, comma separated")
    parser.add_argument("--overflow-test", action="store_true", help="about 9.5k tokens at num_ctx 8192")
    parser.add_argument("--cpu-only-test", action="store_true", help="num_gpu 0, only with enough free RAM")
    parser.add_argument("--repeat-penalty-test", action="store_true", help="repeat_penalty 1.05 comparison")
    parser.add_argument("--out", required=True, help="result JSON inside experiments/benchmarks/")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        args.out = spikelib.resolve_cli_path(args.out, kind="benchmark_out")
    except spikelib.SpikePathError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.expect_digest is None:
        if args.model != PINNED_MODEL:
            print("error: --expect-digest is required for a model other than the pinned tag", file=sys.stderr)
            return 2
        args.expect_digest = PINNED_DIGEST
    client = ollamalib.OllamaClient(args.ollama_url)
    path = run(client, args)
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
