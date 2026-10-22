"""SPK-01: Qwen2.5-7B-Instruct runtime on this machine (Ollama), R-15 go/fallback.

Operator-run measurement script (not pytest, not product code). Measures speed,
memory and placement of the pinned model through the local Ollama server and
writes a ``spike-result/1.0`` envelope to ``experiments/benchmarks/``. The
numbers are runtime measurements on synthetic fixtures only: they are never
quality or product claims.

    src/backend/.venv/bin/python experiments/spikes/spike_llm_runtime.py \\
        --model qwen2.5:7b-instruct-q4_K_M --expect-digest <sha256> \\
        --out experiments/benchmarks/llm_runtime.json

The script never pulls a model (ADR-28): the user pulls. Exit codes: 0 written,
2 bad argument or path, 3 the measurement window is not clean (nothing written).
See ``experiments/spikes/README.md`` for the measurement-window rules (D-20).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shlex
import statistics
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Mapping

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
PREFIX_NOTE = (
    "warm runs differ by a run label placed at the start of the user message (not a trailing "
    "suffix) so Ollama's prompt-prefix cache cannot cover the evidence and prefill stays measurable"
)
FIXTURE_DIR = _HERE / "fixtures"
EN_FIXTURE = FIXTURE_DIR / "llm_prompt_en.json"
VI_FIXTURE = FIXTURE_DIR / "llm_prompt_vi.json"

DECODE_MIN_TOK_S = 2.0  # R-15, inclusive
SWAP_MAX_PAGES = 2560  # R-15, inclusive (10 MiB of 4 KiB pages)
FALLBACK_CANDIDATES = {
    "swap_or_ram": "qwen2.5:7b-instruct-q4_K_S",
    "slow_decode": "qwen2.5:1.5b-instruct",  # Apache-2.0; never Qwen2.5-3B (Qwen Research licence)
}

GIB = 1024**3
GPU_FREE_MAX_MIB = 1024  # D-20 preflight: non-Ollama GPU use above this refuses the window
MEM_REFUSE_BYTES = int(3.5 * GIB)  # MemAvailable below this refuses the window
MEM_WARN_BYTES = int(4.5 * GIB)  # MemAvailable below this only warns
CPU_ONLY_MIN_BYTES = int(6.5 * GIB)  # --cpu-only-test guard
VRAM_RECOVERY_SLACK_MIB = 64
RELOAD_LOAD_S = 1.0  # a warm run with a longer load_duration counts as a reload
THREAD_GAIN_MIN = 0.05  # recommend num_thread only when it beats "auto" by 5 %
STRUCTURED_JSON_VALID_MIN = 0.9
UNLOAD_TIMEOUT_S = 30.0

PREDICT_MAIN = 450  # ctx 8192 / 4096 runs (D-24 (2)-(4))
PREDICT_SWEEP = 150  # thread sweep and VI runs: rates only, fewer tokens keep the matrix short
PREDICT_STRUCTURED = 300
PREDICT_DETERMINISM = 300


class WindowRefused(RuntimeError):
    """The measurement window is not clean (D-20); nothing is written. ``details`` holds the numbers."""

    def __init__(self, reasons: list[str], details: dict[str, Any]) -> None:
        self.reasons = reasons
        self.details = details
        super().__init__("measurement window refused: " + ", ".join(reasons))


class FallbackError(ValueError):
    """``--fallback-for`` does not point at a primary result with a ``fallback`` verdict."""


# --------------------------------------------------------------------------- pure helpers
def build_request_options(
    num_ctx: int,
    num_predict: int,
    *,
    num_thread: int | None = None,
    num_gpu: int | None = None,
    repeat_penalty: float = 1.0,
) -> dict[str, Any]:
    """The D-23 request options (the same as the Phase 13 sampling options).

    ``num_thread`` is added only when given (thread sweep); ``num_gpu`` only when
    it is explicitly 0 (the optional ``--cpu-only-test``); ``repeat_penalty``
    differs from 1.0 only in the optional ``--repeat-penalty-test``.
    """
    options: dict[str, Any] = {
        "num_ctx": num_ctx,
        "num_batch": 512,
        "temperature": 0,
        "seed": 42,
        "top_k": 20,
        "top_p": 0.8,
        "repeat_penalty": repeat_penalty,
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


def cite_enum_schema(k: int) -> dict[str, Any]:
    """Inline JSON schema for structured runs: citations are an enum of ``M1, E1..Ek``."""
    enum = ["M1", *[f"E{i}" for i in range(1, k + 1)]]
    return {
        "type": "object",
        "properties": {
            "answer": {"type": "string"},
            "citations": {"type": "array", "items": {"type": "string", "enum": enum}},
        },
        "required": ["answer", "citations"],
        "additionalProperties": False,
    }


def validate_structured_output(text: str, k: int) -> tuple[bool, bool]:
    """``(json_valid, enum_valid)`` for one structured answer.

    ``json_valid``: a JSON object with a string ``answer`` and a list of string
    ``citations``. ``enum_valid``: additionally every citation is in the enum.
    """
    try:
        data = json.loads(text)
    except ValueError:
        return False, False
    if not isinstance(data, dict):
        return False, False
    answer, citations = data.get("answer"), data.get("citations")
    if not isinstance(answer, str) or not isinstance(citations, list):
        return False, False
    if not all(isinstance(item, str) for item in citations):
        return False, False
    allowed = set(cite_enum_schema(k)["properties"]["citations"]["items"]["enum"])
    return True, all(item in allowed for item in citations)


def structured_output_ok(json_valid_rate: float | None, enum_valid_rate: float | None) -> bool | None:
    """D-26: ``enum_valid_rate == 1.0`` and ``json_valid_rate >= 0.9``; ``None`` when not measured."""
    if json_valid_rate is None or enum_valid_rate is None:
        return None
    return enum_valid_rate == 1.0 and json_valid_rate >= STRUCTURED_JSON_VALID_MIN


def recommend_num_thread(sweep: Mapping[str, float | None]) -> int | None:
    """Best explicit thread count only when it beats ``auto`` by at least 5 %, else ``None``."""
    auto = sweep.get("auto")
    if not isinstance(auto, (int, float)) or auto <= 0:
        return None
    best_label: str | None = None
    best_value: float | None = None
    for label, value in sweep.items():
        if label == "auto" or not isinstance(value, (int, float)):
            continue
        if best_value is None or value > best_value:
            best_label, best_value = label, float(value)
    if best_label is None or best_value is None:
        return None
    if best_value / auto - 1.0 >= THREAD_GAIN_MIN - 1e-9:
        return int(best_label)
    return None


def tag_slug(tag: str) -> str:
    """``qwen2.5:1.5b-instruct`` -> ``qwen2_5_1_5b_instruct`` (file-name safe)."""
    return re.sub(r"[^a-z0-9]+", "_", tag.lower()).strip("_")


def parse_systemctl_environment(text: str | None) -> dict[str, str]:
    """``systemctl show ollama -p Environment`` output -> ``{NAME: value}`` (empty when unreadable)."""
    env: dict[str, str] = {}
    for line in (text or "").splitlines():
        if not line.startswith("Environment="):
            continue
        try:
            tokens = shlex.split(line[len("Environment=") :])
        except ValueError:
            continue
        for token in tokens:
            name, sep, value = token.partition("=")
            if sep and name:
                env[name] = value
    return env


def redact_env(env: Mapping[str, str]) -> dict[str, str]:
    """Keep ``OLLAMA_*`` names; a value the committed-JSON sanitizer would reject becomes ``"redacted"``."""
    kept: dict[str, str] = {}
    for name, value in env.items():
        if not name.startswith("OLLAMA_"):
            continue
        try:
            spikelib.sanitize({"value": value})
        except spikelib.SanitizeError:
            kept[name] = "redacted"
        else:
            kept[name] = value
    return kept


def _estimate(value: float | None, formula: str) -> dict[str, Any]:
    return {"value": value, "derived": True, "formula": formula}


def derived_estimates(
    prefill_tok_s: float | None, decode_tok_s: float | None, cold_load_s: float | None = None
) -> dict[str, Any]:
    """D-25 derived job-time estimates; every number says it is derived and how."""
    report: float | None = None
    follow: float | None = None
    if prefill_tok_s and decode_tok_s:
        report = 2600 / prefill_tok_s + 450 / decode_tok_s
        follow = 2000 / prefill_tok_s + 300 / decode_tok_s
        if cold_load_s is not None:
            report += cold_load_s
    report_formula = "2600/prefill_tok_s + 450/decode_tok_s" + (" + cold_load_s" if cold_load_s is not None else "")
    return {
        "est_report_s": _estimate(report, report_formula),
        "est_followup_s": _estimate(follow, "2000/prefill_tok_s + 300/decode_tok_s"),
    }


def classify_truncation(
    prompt_eval_count: int | None, *, num_ctx: int, estimated_input_tokens: int, errored: bool = False
) -> str:
    """``truncated_silently`` | ``error`` | ``unknown`` for an over-long prompt (D-24 (10))."""
    if errored:
        return "error"
    if not isinstance(prompt_eval_count, int):
        return "unknown"
    if prompt_eval_count <= num_ctx and estimated_input_tokens > num_ctx * 1.05:
        return "truncated_silently"
    return "unknown"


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
    recommended_num_thread: int | None = None,
    kv_cache_type: str | None = None,
) -> dict[str, Any]:
    """R-15 decision (D-26): speed and swap only.

    BLOCKED: unreachable, model missing, digest mismatch without the override, or
    ``size_vram == 0`` with the GPU free. GO: warm 8192 decode median >= 2.0 tok/s
    and swap-out delta <= 2560 pages (both inclusive). FALLBACK otherwise, with a
    candidate by failure kind (swap/RAM first). ``structured_output_ok`` is a
    finding: it never changes the verdict, and a failure is listed as an open risk.
    """
    ok = structured_output_ok(json_valid_rate, enum_valid_rate)
    extras: dict[str, Any] = {"structured_output_ok": ok, "fallback_candidate": None}

    def blocked(reason: str) -> dict[str, Any]:
        return {"verdict": "blocked", "reasons": [reason], "recommended": {}, **extras}

    if not reachable:
        return blocked("ollama_unreachable")
    if not model_present:
        return blocked("model_missing")
    if not digest_match and not allow_digest_mismatch:
        return blocked("digest_mismatch")
    if size_vram == 0 and gpu_free:
        return blocked("ollama_no_gpu")
    if decode_medians_8192_warm is None or swap_out_pages_delta is None:
        return blocked("measurement_incomplete")

    recommended: dict[str, Any] = {"num_ctx": 8192}
    if recommended_num_thread is not None:
        recommended["num_thread"] = recommended_num_thread
    recommended["kv_cache_type"] = kv_cache_type or "default"
    recommended["keep_alive_after_job"] = "10m"

    swap_failed = swap_out_pages_delta > SWAP_MAX_PAGES
    slow = decode_medians_8192_warm < DECODE_MIN_TOK_S
    reasons: list[str] = []
    if swap_failed:
        reasons.append("swap_out_pages_above_limit")
    if slow:
        reasons.append("decode_below_min_tok_s")
    verdict = "fallback" if reasons else "go"
    if verdict == "go":
        reasons.append("decode_and_swap_within_limits")
    else:
        extras["fallback_candidate"] = FALLBACK_CANDIDATES["swap_or_ram" if swap_failed else "slow_decode"]
    if ok is False:
        reasons.append("open_risk_structured_output_not_reliable")
    return {"verdict": verdict, "reasons": reasons, "recommended": recommended, **extras}


def build_decision(verdict: dict[str, Any], *, model: str, adr: str = ADR) -> dict[str, Any]:
    """The ``decision`` block: the verdict plus exactly one proposed tag.

    go -> the measured model; fallback -> the candidate; blocked -> ``None``.
    """
    decision = {key: value for key, value in verdict.items() if key != "fallback_candidate"}
    if verdict["verdict"] == "go":
        proposed: str | None = model
    elif verdict["verdict"] == "fallback":
        proposed = verdict.get("fallback_candidate")
    else:
        proposed = None
    return {**decision, "adr": adr, "proposed_tag": proposed}


def fallback_outcome(
    primary: dict[str, Any],
    fallback: dict[str, Any],
    *,
    fallback_tag: str,
    fallback_digest: str,
    evidence: str,
) -> dict[str, Any]:
    """The primary ``decision`` after a measured fallback run (D-26).

    A fallback that meets R-15 becomes the proposed tag with its measured digest;
    one that does not makes the verdict ``blocked`` (``no_feasible_local_llm``).
    Either way it stays a proposal until the user accepts the ADR-29 draft.
    """
    if fallback.get("verdict") == "go":
        return {
            **primary,
            "reasons": [*primary.get("reasons", []), "fallback_measured_go"],
            "recommended": fallback.get("recommended", {}),
            "structured_output_ok": fallback.get("structured_output_ok"),
            "proposed_tag": fallback_tag,
            "proposed_digest": fallback_digest,
            "evidence": evidence,
        }
    return {
        **primary,
        "verdict": "blocked",
        "reasons": ["no_feasible_local_llm"],
        "recommended": {},
        "previous_verdict": primary.get("verdict"),
        "proposed_tag": None,
        "evidence": evidence,
    }


def parse_layers(journal_text: str | None) -> tuple[int, int] | None:
    """Last ``offloaded N/M layers`` pair in a journal excerpt, or ``None``."""
    matches = re.findall(r"offloaded (\d+)/(\d+) layers", journal_text or "")
    if not matches:
        return None
    offloaded, total = matches[-1]
    return int(offloaded), int(total)


def parse_threads(text: str) -> list[str]:
    """``"auto,4,8,12"`` -> ``["auto", "4", "8", "12"]``; ``ValueError`` on anything else."""
    labels: list[str] = []
    for part in text.split(","):
        label = part.strip().lower()
        if not label:
            continue
        if label != "auto" and not (label.isdigit() and int(label) > 0):
            raise ValueError(f"--threads takes 'auto' or positive integers, got {part.strip()!r}")
        labels.append(label)
    return labels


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


STRUCTURED_SUFFIX = (
    " Reply only with a JSON object with the keys answer (a short string) and citations "
    "(a list of the evidence ids you used, for example E1)."
)


def structured_messages(fixture: dict[str, Any], k: int, *, marker: str) -> list[dict[str, str]]:
    """Messages for a structured run: the first ``k`` evidence items and a JSON-reply instruction."""
    trimmed = {
        **fixture,
        "evidence": fixture["evidence"][:k],
        "system_prompt": fixture["system_prompt"] + STRUCTURED_SUFFIX,
    }
    return build_messages(trimmed, marker=marker)


def overflow_messages(fixture: dict[str, Any], target_tokens: int, tokens_per_char: float) -> tuple[list, int]:
    """A prompt of about ``target_tokens`` built by repeating the fixture evidence (never stored)."""
    needed_chars = int(target_tokens / tokens_per_char)
    pieces: list[str] = []
    total = 0
    index = 0
    items = fixture["evidence"]
    while total < needed_chars:
        text = items[index % len(items)]["text"]
        pieces.append(f"[E{index % len(items) + 1}] {text}")
        total += len(pieces[-1])
        index += 1
    user = "Evidence:\n" + "\n".join(pieces) + f"\n\nQuestion: {fixture['question']}"
    messages = [{"role": "system", "content": fixture["system_prompt"]}, {"role": "user", "content": user}]
    return messages, int(total * tokens_per_char)


def _find_model_entry(tags_json: dict[str, Any], model: str) -> dict[str, Any] | None:
    wanted = model if ":" in model else f"{model}:latest"
    for entry in tags_json.get("models") or []:
        if wanted in (entry.get("name"), entry.get("model")):
            return entry
    return None


def _median(values: list[float | None]) -> float | None:
    clean = [v for v in values if isinstance(v, (int, float))]
    return float(statistics.median(clean)) if clean else None


def _chat_record(result: dict[str, Any]) -> dict[str, Any]:
    """One streamed chat turn reduced to the D-25 per-run metrics (no text kept)."""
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


def measure_chat(
    client: ollamalib.OllamaClient,
    model: str,
    messages: list[dict[str, str]],
    options: dict[str, Any],
    *,
    format: Any = None,  # noqa: A002
) -> dict[str, Any]:
    result = client.chat_stream(model, messages, options=options, format=format, keep_alive="10m")
    return _chat_record(result)


def measure_structured(
    client: ollamalib.OllamaClient, model: str, messages: list[dict[str, str]], options: dict[str, Any], k: int
) -> dict[str, Any]:
    result = client.chat_stream(model, messages, options=options, format=cite_enum_schema(k), keep_alive="10m")
    record = _chat_record(result)
    json_valid, enum_valid = validate_structured_output(result["content"], k)
    record.update({"json_valid": json_valid, "enum_valid": enum_valid})
    return record


def summarize_runs(cold: dict[str, Any], warm: list[dict[str, Any]]) -> dict[str, Any]:
    """Median of the warm runs plus the cold load time; ``reload_detected`` per D-25."""
    return {
        "ttft_s_median": _median([r["ttft_s"] for r in warm]),
        "prefill_tok_s_median": _median([r["prefill_tok_s"] for r in warm]),
        "decode_tok_s_median": _median([r["decode_tok_s"] for r in warm]),
        "load_s_cold": cold["load_s"],
        "reload_detected": any(isinstance(r["load_s"], (int, float)) and r["load_s"] > RELOAD_LOAD_S for r in warm),
        "basis": "warm_runs",
    }


# --------------------------------------------------------------------------- probes (replaceable in tests)
def _run_text(cmd: list[str], timeout: float = 15.0) -> str | None:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return proc.stdout if proc.returncode == 0 else None


def _systemctl_environment() -> str | None:
    return _run_text(["systemctl", "show", "ollama", "-p", "Environment"])


def _journal_since(since: str) -> str | None:
    return _run_text(["journalctl", "-u", "ollama", "--since", since, "--no-pager"])


@dataclass
class Probes:
    """Everything ``run`` reads from this machine; tests replace it with fixed values."""

    gpu_used_mib: Callable[[], int | None] = spikelib.gpu_used_mib
    meminfo: Callable[[], dict[str, int]] = spikelib.meminfo
    systemctl_environment: Callable[[], str | None] = _systemctl_environment
    journal_since: Callable[[str], str | None] = _journal_since
    sampler: Callable[[], Any] = spikelib.ResourceSampler
    sleep: Callable[[float], None] = time.sleep
    extras: dict[str, Any] = field(default_factory=dict)


def _local_stamp() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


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
    verdict = {
        "verdict": "blocked",
        "reasons": [reason],
        "recommended": {},
        "structured_output_ok": None,
        "fallback_candidate": None,
    }
    env = spikelib.make_envelope(
        spike_id=SPIKE_ID,
        name=RESULT_NAME,
        results=results,
        decision=build_decision(verdict, model=args.model),
        honesty_level="BLOCKED",
        blocked_reason=reason,
        conditions={"notes": [CONTENT_NOTE, *notes]},
        start_snapshot=start_snapshot,
        packages=("httpx", "numpy", "pydantic"),
        ollama_version=version,
        notes=notes,
    )
    return spikelib.write_result(args.out, env, allowed_root=allowed_root)


def _check_fallback_target(args: argparse.Namespace) -> Path | None:
    """Validate ``--fallback-for`` before any network call; returns the primary path."""
    target = getattr(args, "fallback_for", None)
    if not target:
        return None
    primary = Path(target)
    try:
        data = json.loads(primary.read_text(encoding="utf-8"))
        verdict = data["decision"]["verdict"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise FallbackError("--fallback-for must name a readable primary result with a decision block") from exc
    if verdict != "fallback":
        raise FallbackError("--fallback-for needs a primary result whose verdict is 'fallback'")
    if Path(args.out).resolve() == primary.resolve():
        raise FallbackError("--out must differ from the primary result")
    return primary


def _unload_and_wait(client: ollamalib.OllamaClient) -> None:
    client.unload_all()
    if client.wait_ps_empty(UNLOAD_TIMEOUT_S) is None:
        raise ollamalib.OllamaUnavailable("a model did not unload within the timeout")


def _placement(client: ollamalib.OllamaClient, model: str, probes: Probes, since: str) -> dict[str, Any]:
    raw = client.ps()
    raw_entries = [m for m in raw.get("models") or [] if (m.get("name") or m.get("model")) == model]
    parsed = [e for e in ollamalib.parse_ps(raw) if e["name"] == model]
    entry = parsed[0] if parsed else {}
    journal = probes.journal_since(since)
    layers = parse_layers(journal)
    reason = None
    if layers is None:
        reason = (
            "journalctl is not readable for this user"
            if journal is None
            else "no 'offloaded N/M layers' line in the journal since this stage started"
        )
    return {
        "size": entry.get("size"),
        "size_vram": entry.get("size_vram"),
        "gpu_fraction": entry.get("gpu_fraction"),
        "ps_raw": raw_entries[0] if raw_entries else None,
        "layers_offloaded": layers[0] if layers else None,
        "layers_total": layers[1] if layers else None,
        "layers_offloaded_reason": reason,
    }


def _preflight_window(
    client: ollamalib.OllamaClient, probes: Probes, notes: list[str], preflight: dict[str, Any]
) -> int | None:
    """Unload resident models, take the baseline and refuse an unclean window (D-20)."""
    unloaded = client.unload_all()
    if unloaded:
        notes.append("unloaded models that were resident before the run: " + ", ".join(unloaded))
        preflight["models_unloaded_before"] = unloaded
    if client.wait_ps_empty(UNLOAD_TIMEOUT_S) is None:
        raise ollamalib.OllamaUnavailable("a resident model did not unload within the timeout")
    mem = probes.meminfo()
    gpu = probes.gpu_used_mib()
    available = mem.get("MemAvailable")
    swap_used = None
    if "SwapTotal" in mem and "SwapFree" in mem:
        swap_used = mem["SwapTotal"] - mem["SwapFree"]
    preflight["baseline"] = {
        "gpu_used_mib": gpu,
        "mem_available_bytes": available,
        "swap_used_bytes": swap_used,
        "limits": {
            "gpu_used_mib_max": GPU_FREE_MAX_MIB,
            "mem_available_bytes_min": MEM_REFUSE_BYTES,
            "mem_available_bytes_warn_below": MEM_WARN_BYTES,
        },
    }
    reasons: list[str] = []
    if gpu is not None and gpu > GPU_FREE_MAX_MIB:
        reasons.append("gpu_busy")
    if available is not None and available < MEM_REFUSE_BYTES:
        reasons.append("mem_available_low")
    if reasons:
        raise WindowRefused(reasons, preflight["baseline"])
    if available is not None and available < MEM_WARN_BYTES:
        notes.append("MemAvailable is below 4.5 GiB at the start of the window: expect swap pressure")
    if gpu is None:
        notes.append("GPU telemetry (nvidia-smi) was unavailable: GPU baseline and VRAM recovery are null")
    return gpu


def _stage_memory(sampler: Any) -> dict[str, Any]:
    return {
        "ollama_rss_vm_bytes": sampler.ollama_rss_peak["vm"],
        "ollama_rss_anon_bytes": sampler.ollama_rss_peak["anon"],
        "ollama_rss_file_bytes": sampler.ollama_rss_peak["file"],
        "mem_available_min_bytes": sampler.mem_available_min_bytes,
        "swap_out_pages_delta": sampler.pswpout_delta,
        "gpu_used_mib_peak": sampler.gpu_used_mib_peak,
    }


def _measure(
    client: ollamalib.OllamaClient,
    args: argparse.Namespace,
    probes: Probes,
    results: dict[str, Any],
    baseline_gpu: int | None,
    en: dict[str, Any],
    vi: dict[str, Any],
) -> dict[str, Any]:
    """The D-24 matrix. ``results`` is filled as it goes, so a failure keeps what was measured."""
    model = args.model
    runs: dict[str, Any] = results.setdefault("runs", {})
    opts_main = build_request_options(8192, PREDICT_MAIN)

    with probes.sampler() as overall:
        # (2)-(3) ctx 8192: one cold run, three warm runs with distinct run labels
        _unload_and_wait(client)
        since = _local_stamp()
        with probes.sampler() as stage8192:
            stage = runs["ctx8192"] = {"cold": None, "warm": []}
            stage["cold"] = measure_chat(client, model, build_messages(en, marker="cold"), opts_main)
            results.setdefault("placement", {})["ctx8192"] = _placement(client, model, probes, since)
            for index in range(1, 4):
                stage["warm"].append(measure_chat(client, model, build_messages(en, marker=f"warm-{index}"), opts_main))
        stage["summary"] = summarize_runs(stage["cold"], stage["warm"])
        swap_8192 = stage8192.pswpout_delta
        stage_memory_8192 = _stage_memory(stage8192)

        # (4) ctx 4096 after an unload: one cold run, two warm runs
        _unload_and_wait(client)
        since = _local_stamp()
        opts_4096 = build_request_options(4096, PREDICT_MAIN)
        stage = runs["ctx4096"] = {"cold": None, "warm": []}
        stage["cold"] = measure_chat(client, model, build_messages(en, marker="cold-4096"), opts_4096)
        results["placement"]["ctx4096"] = _placement(client, model, probes, since)
        for index in range(1, 3):
            stage["warm"].append(
                measure_chat(client, model, build_messages(en, marker=f"warm-4096-{index}"), opts_4096)
            )
        stage["summary"] = summarize_runs(stage["cold"], stage["warm"])

        # (5) num_thread sweep at 8192: reload + two warm runs for each setting
        sweep: dict[str, Any] = {}
        results["thread_sweep"] = {"method": "reload then 2 warm runs per setting at num_ctx 8192", "sweep": sweep}
        for label in parse_threads(args.threads):
            _unload_and_wait(client)
            threads = None if label == "auto" else int(label)
            options = build_request_options(8192, PREDICT_SWEEP, num_thread=threads)
            entry: dict[str, Any] = {"reload": None, "warm": []}
            sweep[label] = entry
            entry["reload"] = measure_chat(client, model, build_messages(en, marker=f"threads-{label}-0"), options)
            for index in (1, 2):
                entry["warm"].append(
                    measure_chat(client, model, build_messages(en, marker=f"threads-{label}-{index}"), options)
                )
            entry["decode_tok_s_median"] = _median([r["decode_tok_s"] for r in entry["warm"]])
            entry["prefill_tok_s_median"] = _median([r["prefill_tok_s"] for r in entry["warm"]])
            entry["load_s"] = entry["reload"]["load_s"]
        recommended_threads = recommend_num_thread({k: v["decode_tok_s_median"] for k, v in sweep.items()})
        results["thread_sweep"]["recommended_num_thread"] = recommended_threads

        # (6) structured output + streaming: cite enum for k in {3, 5, 8} x 3 runs
        structured: dict[str, Any] = {}
        results["structured"] = structured
        options = build_request_options(8192, PREDICT_STRUCTURED)
        json_flags: list[bool] = []
        enum_flags: list[bool] = []
        for k in (3, 5, 8):
            block = structured[f"k{k}"] = {
                "enum": cite_enum_schema(k)["properties"]["citations"]["items"]["enum"],
                "runs": [],
            }
            for index in range(1, 4):
                record = measure_structured(client, model, structured_messages(en, k, marker=f"s{k}-{index}"), options, k)
                block["runs"].append(record)
                json_flags.append(record["json_valid"])
                enum_flags.append(record["enum_valid"])
            block["json_valid_rate"] = sum(r["json_valid"] for r in block["runs"]) / len(block["runs"])
            block["enum_valid_rate"] = sum(r["enum_valid"] for r in block["runs"]) / len(block["runs"])
        structured["json_valid_rate"] = sum(json_flags) / len(json_flags)
        structured["enum_valid_rate"] = sum(enum_flags) / len(enum_flags)
        structured["streams_with_format"] = all(
            r["chunks_count"] > 1 for k in ("k3", "k5", "k8") for r in structured[k]["runs"]
        )

        # (7) determinism: three identical runs -> content hash and eval_count
        det_options = build_request_options(8192, PREDICT_DETERMINISM)
        det_messages = build_messages(en, marker="determinism")
        determinism: dict[str, Any] = {"hashes": [], "eval_counts": []}
        results["determinism"] = determinism
        for _ in range(3):
            record = measure_chat(client, model, det_messages, det_options)
            determinism["hashes"].append(record["content_sha256"])
            determinism["eval_counts"].append(record["eval_count"])
        determinism["deterministic"] = len(set(determinism["hashes"])) == 1 and len(set(determinism["eval_counts"])) == 1

        # (8) VI fixture: two warm runs
        vi_options = build_request_options(8192, PREDICT_SWEEP)
        vi_runs = [
            measure_chat(client, model, build_messages(vi, marker=f"vi-{index}"), vi_options) for index in (1, 2)
        ]
        results["vi"] = {
            "fixture": "llm_prompt_vi",
            "runs": vi_runs,
            "decode_tok_s_median": _median([r["decode_tok_s"] for r in vi_runs]),
            "prefill_tok_s_median": _median([r["prefill_tok_s"] for r in vi_runs]),
            "prompt_eval_count": vi_runs[0]["prompt_eval_count"],
        }

        # (9) unload -> ps_empty_s, then VRAM back to the baseline
        client.unload(model)
        started = time.perf_counter()
        ps_empty_s = client.wait_ps_empty(UNLOAD_TIMEOUT_S)
        vram_recovered_s: float | None = None
        if baseline_gpu is not None:
            target = baseline_gpu + VRAM_RECOVERY_SLACK_MIB
            while True:
                used = probes.gpu_used_mib()
                if used is not None and used <= target:
                    vram_recovered_s = time.perf_counter() - started
                    break
                if time.perf_counter() - started >= UNLOAD_TIMEOUT_S:
                    break
                probes.sleep(0.25)
        results["unload"] = {"ps_empty_s": ps_empty_s, "vram_recovered_s": vram_recovered_s}

    results["memory"] = {**_stage_memory(overall), "by_stage": {"ctx8192": stage_memory_8192}}
    return {
        "swap_8192": swap_8192,
        "recommended_threads": recommended_threads,
        "structured": structured,
    }


def _measure_optional(
    client: ollamalib.OllamaClient,
    args: argparse.Namespace,
    probes: Probes,
    results: dict[str, Any],
    en: dict[str, Any],
) -> None:
    """D-24 (10)-(12). Each test reloads the model; the caller unloads everything afterwards."""
    model = args.model
    optional: dict[str, Any] = results["optional"]
    cold = results["runs"]["ctx8192"]["cold"]
    if args.overflow_test:
        _unload_and_wait(client)
        cold_messages = build_messages(en, marker="cold")
        chars = sum(len(m["content"]) for m in cold_messages)
        per_char = (cold["prompt_eval_count"] or 0) / chars if chars else 0.0
        if per_char > 0:
            messages, estimated = overflow_messages(en, 9500, per_char)
            errored, error_head, count = False, None, None
            try:
                record = measure_chat(client, model, messages, build_request_options(8192, 20))
                count = record["prompt_eval_count"]
            except ollamalib.OllamaHTTPError as exc:
                errored, error_head = True, ollamalib.safe_error_head(exc.body_head)
            optional["overflow"] = {
                "num_ctx": 8192,
                "estimated_input_tokens": estimated,
                "prompt_eval_count": count,
                "truncation_behaviour": classify_truncation(
                    count, num_ctx=8192, estimated_input_tokens=estimated, errored=errored
                ),
                "error_head": error_head,
            }
        else:
            optional["overflow"] = {"skipped": True, "reason": "no prompt token count from the cold run to calibrate"}
    if args.cpu_only_test:
        available = probes.meminfo().get("MemAvailable")
        if available is None or available < CPU_ONLY_MIN_BYTES:
            optional["cpu_only"] = {"skipped": True, "reason": "MemAvailable below 6.5 GiB"}
        else:
            _unload_and_wait(client)
            options = build_request_options(8192, PREDICT_SWEEP, num_gpu=0)
            record = measure_chat(client, model, build_messages(en, marker="cpu-only"), options)
            placement = [e for e in ollamalib.parse_ps(client.ps()) if e["name"] == model]
            optional["cpu_only"] = {"run": record, "size_vram": placement[0]["size_vram"] if placement else None}
    if args.repeat_penalty_test:
        _unload_and_wait(client)
        options = build_request_options(8192, PREDICT_DETERMINISM, repeat_penalty=1.05)
        record = measure_chat(client, model, build_messages(en, marker="determinism"), options)
        baseline_hash = (results.get("determinism", {}).get("hashes") or [None])[0]
        optional["repeat_penalty_1_05"] = {
            "run": record,
            "output_differs_from_default": baseline_hash is not None and record["content_sha256"] != baseline_hash,
        }


def run(
    client: ollamalib.OllamaClient,
    args: argparse.Namespace,
    *,
    allowed_root: Path | None = None,
    probes: Probes | None = None,
) -> Path:
    """Preflight -> window check -> D-24 matrix -> R-15 verdict -> sanitized envelope.

    Returns the path of the written JSON. Raises :class:`WindowRefused` (nothing
    written) when the window is not clean and :class:`FallbackError` (before any
    network call) when ``--fallback-for`` is unusable.
    """
    probes = probes or Probes()
    primary_path = _check_fallback_target(args)
    # taken before anything is unloaded or measured: make_envelope runs after the measurement
    start = spikelib.conditions_snapshot(gpu_probe=probes.gpu_used_mib, mem_probe=probes.meminfo)
    notes: list[str] = []
    model = args.model
    digest_expected = ollamalib.normalise_digest(args.expect_digest)
    preflight: dict[str, Any] = {
        "model_present": False,
        "digest_expected": digest_expected,
        "digest_tags": None,
        "digest_match": False,
        "digest_pin_source": "measured_after_user_pull" if primary_path else "pinned_in_plan",
        "allow_digest_mismatch": bool(args.allow_digest_mismatch),
    }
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

    entry = _find_model_entry(tags, model)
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
    digest_tags = ollamalib.normalise_digest(entry.get("digest"))
    preflight["digest_tags"] = digest_tags
    preflight["digest_match"] = digest_tags is not None and digest_tags == digest_expected
    if not preflight["digest_match"]:
        if not args.allow_digest_mismatch:
            return _blocked(
                args,
                "digest_mismatch",
                results,
                notes,
                version=version,
                allowed_root=allowed_root,
                start_snapshot=start,
            )
        notes.append("digest mismatch accepted by --allow-digest-mismatch")

    env_text = probes.systemctl_environment()
    ollama_env = redact_env(parse_systemctl_environment(env_text))
    preflight["ollama_env"] = ollama_env
    if env_text is None:
        notes.append("systemctl show ollama was not readable: ollama_env is empty")
    try:
        baseline_gpu = _preflight_window(client, probes, notes, preflight)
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
    gpu_free = baseline_gpu is not None and baseline_gpu <= GPU_FREE_MAX_MIB

    en = load_fixture(EN_FIXTURE)
    vi = load_fixture(VI_FIXTURE)
    results["fixture"] = {
        "en": {"name": "llm_prompt_en", "synthetic": True, "content": CONTENT_NOTE, "approx_tokens": en.get("approx_tokens")},
        "vi": {"name": "llm_prompt_vi", "synthetic": True, "content": CONTENT_NOTE, "approx_tokens": vi.get("approx_tokens")},
    }
    results["optional"] = {}

    try:
        measured = _measure(client, args, probes, results, baseline_gpu, en, vi)
        _measure_optional(client, args, probes, results, en)
    except ollamalib.OllamaUnavailable as exc:
        status = getattr(exc, "status", None)
        notes.append(f"measurement stopped: {type(exc).__name__}" + (f" (HTTP {status})" if status else ""))
        try:
            client.unload_all()
        except ollamalib.OllamaUnavailable:
            notes.append("the model could not be unloaded after the failure")
        return _blocked(
            args,
            f"measurement_failed: {type(exc).__name__}",
            results,
            notes,
            version=version,
            allowed_root=allowed_root,
            start_snapshot=start,
        )
    try:  # leave Ollama empty (D-20 step 3); a failure here is only a note
        client.unload_all()
        if client.wait_ps_empty(UNLOAD_TIMEOUT_S) is None:
            notes.append("a model was still listed by /api/ps 30 s after the final unload")
    except ollamalib.OllamaUnavailable:
        notes.append("the final unload failed")

    summary8192 = results["runs"]["ctx8192"]["summary"]
    decode_median = summary8192["decode_tok_s_median"]
    placement8192 = results["placement"]["ctx8192"]
    structured = measured["structured"]
    verdict = decide_verdict(
        reachable=True,
        model_present=True,
        digest_match=preflight["digest_match"],
        allow_digest_mismatch=bool(args.allow_digest_mismatch),
        size_vram=placement8192["size_vram"],
        gpu_free=gpu_free,
        decode_medians_8192_warm=decode_median,
        swap_out_pages_delta=measured["swap_8192"],
        json_valid_rate=structured["json_valid_rate"],
        enum_valid_rate=structured["enum_valid_rate"],
        recommended_num_thread=measured["recommended_threads"],
        kv_cache_type=ollama_env.get("OLLAMA_KV_CACHE_TYPE"),
    )
    decision = build_decision(verdict, model=model)
    decision["basis"] = "warm num_ctx 8192 decode median and swap-out delta over the ctx 8192 stage"
    results["derived"] = {
        **derived_estimates(summary8192["prefill_tok_s_median"], decode_median),
        "est_report_s_with_cold_load": derived_estimates(
            summary8192["prefill_tok_s_median"], decode_median, summary8192["load_s_cold"]
        )["est_report_s"],
    }
    blocked = verdict["verdict"] == "blocked"
    env = spikelib.make_envelope(
        spike_id=SPIKE_ID,
        name=RESULT_NAME,
        results=results,
        decision=decision,
        start_snapshot=start,
        honesty_level="BLOCKED" if blocked else "REAL-VERIFIED",
        blocked_reason=verdict["reasons"][0] if blocked else None,
        conditions={
            "notes": [CONTENT_NOTE, COLD_NOTE, PREFIX_NOTE],
            "num_predict": {
                "ctx_runs": PREDICT_MAIN,
                "thread_sweep_and_vi": PREDICT_SWEEP,
                "structured": PREDICT_STRUCTURED,
                "determinism": PREDICT_DETERMINISM,
            },
            "percentile_method": "median of warm runs (statistics.median)",
        },
        packages=("httpx", "numpy", "pydantic"),
        ollama_version=version,
        unverified=["the tags-endpoint digest equals the registry manifest digest (D-22)"],
        notes=notes,
    )
    written = spikelib.write_result(args.out, env, allowed_root=allowed_root)
    if primary_path is not None:
        _rewrite_primary_decision(primary_path, written, env, model, digest_expected, allowed_root)
    return written


def _rewrite_primary_decision(
    primary_path: Path,
    fallback_path: Path,
    fallback_env: dict[str, Any],
    model: str,
    digest: str | None,
    allowed_root: Path | None,
) -> None:
    """Rewrite only the primary result's ``decision`` after a measured fallback run (D-26)."""
    if fallback_env["honesty_level"] != "REAL-VERIFIED":
        print("note: the fallback run did not complete; the primary decision is unchanged", file=sys.stderr)
        return
    primary = json.loads(primary_path.read_text(encoding="utf-8"))
    evidence = f"experiments/benchmarks/{fallback_path.name}#/results/runs/ctx8192/summary"
    primary["decision"] = fallback_outcome(
        primary["decision"],
        fallback_env["decision"],
        fallback_tag=model,
        fallback_digest=digest or "",
        evidence=evidence,
    )
    spikelib.write_result(primary_path, primary, allowed_root=allowed_root)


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
    parser.add_argument(
        "--fallback-for",
        default=None,
        help="primary result JSON (verdict fallback) whose decision is rewritten after this fallback run",
    )
    parser.add_argument("--out", required=True, help="result JSON inside experiments/benchmarks/")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        args.out = spikelib.resolve_cli_path(args.out, kind="benchmark_out")
        if args.fallback_for:
            args.fallback_for = spikelib.resolve_cli_path(args.fallback_for, kind="benchmark_out")
        parse_threads(args.threads)
    except (spikelib.SpikePathError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.expect_digest is None:
        if args.model != PINNED_MODEL:
            print("error: --expect-digest is required for a model other than the pinned tag", file=sys.stderr)
            return 2
        args.expect_digest = PINNED_DIGEST
    client = ollamalib.OllamaClient(args.ollama_url)
    try:
        path = run(client, args)
    except FallbackError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except WindowRefused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        for key, value in exc.details.items():
            print(f"  {key}: {value}", file=sys.stderr)
        print("free resources and re-run; the thresholds are never lowered (D-20)", file=sys.stderr)
        return 3
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
