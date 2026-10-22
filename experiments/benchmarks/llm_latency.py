"""LLM latency scenarios P1, P2, P3 and the optional P9 (Phase 17, D-44, D-45, EVR-05).

A scenario drives the Phase 13 ``run_generation`` path (the shipped prompts, runner options and safety engine) and
records one ``systems-benchmark/1.0`` record per scenario plus a 200 ms resource trace::

    systems/llm_latency.json                  {schema, scenarios: {p1, p2, p3, p9}}, each run merges its scenario
    systems/resource_trace_<scenario>.csv     t_ms,gpu_mem_mib,gpu_util_pct,mem_available_mib,swap_free_mib,
                                              rss_ollama_mib,rss_worker_mib

========  =======================================================================================  =========
scenario  what is measured                                                                         repeats
========  =======================================================================================  =========
p1        cold load: unload every Ollama model, wait for an empty ``/api/ps``, time the first       3
          insight request (identical runner options)
p2        warm insight through ``run_generation`` per label x language, warm-up excluded            10 per cell
p3        warm follow-up: the 6 suggested keys and 4 dev gold questions, per language               1
p9        optional: ``num_thread`` in {4, 8, 12}, each value reloads the model                      1 each
========  =======================================================================================  =========

The driver holds the production ``gpu_lock_path()`` lease with purpose ``eval_systems`` for the whole scenario
(``--gpu-lock`` overrides the path for a dry run) and creates no CUDA context itself.

``--run`` measures against the real Ollama and the real index; it is meant for Phase 17 after the joint freeze (17-44) and
needs a development M1 result (``--inference-result``, repeatable, one per label) and, for P3, ``--gold-dir``.
``--dry-run-fake`` runs the same code on ``FakeProvider`` and the packaged fixture packs: its records are
``SYNTHETIC-TESTED`` plumbing checks and say nothing about speed. Outputs go to ``--systems-dir`` (a real run: inside the
experiments runs directory); a dry run never writes under ``experiments/benchmarks/``.

Exit codes: 0 ok; 2 usage or refused; 4 ``gpu_busy`` / Ollama unavailable; 5 internal error.
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import dataclasses
import json
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:  # the sibling modules of experiments/benchmarks are imported by name (record_frame_time.py does the same)
    sys.path.insert(0, str(HERE))

import resource_sampler as rs
from wsi_ai.generation.audit import AuditStore
from wsi_ai.generation.config import GenerationSettings
from wsi_ai.generation.fake_provider import FakeProvider
from wsi_ai.generation.glossary import load_glossary
from wsi_ai.generation.pipeline import GenerationRequest, run_generation
from wsi_ai.generation.safety_texts import load_text_set
from wsi_ai.runtime import paths

FILE_SCHEMA = "llm-latency/1.0"
SCENARIOS = ("p1", "p2", "p3", "p9")
DEFAULT_REPEATS = {"p1": 3, "p2": 10, "p3": 1, "p9": 1}
LANGUAGES = ("en", "vi")
HONESTY_SYNTHETIC = "SYNTHETIC-TESTED"
HONESTY_REAL = "REAL-VERIFIED"
#: Absolute floor of the abort guard (D-44: guards are absolute, never a relative drop).
DEFAULT_MIN_MEM_AVAILABLE_MIB = 512.0
#: The synthetic result and the repo-relative location of the packaged fixture used by a dry run.
SYNTHETIC_RESULT_PACKAGE = ("wsi_ai.generation", "testing", "results", "result.synthetic.json")

EXIT_OK, EXIT_USAGE, EXIT_BUSY, EXIT_INTERNAL = 0, 2, 4, 5


# ------------------------------------------------------------------------------------------------ provider wrapper
class RecordingProvider:
    """Delegates every call to the real provider and records each ``chat`` result and its wall window.

    ``run_generation`` only needs the provider protocol, so the wrapper changes no behaviour; it replaces reading the
    ``ChatResult`` ms fields back out of the audit database (Phase 13 exposes no ``raw_final``, F-04).
    """

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.results: list[Any] = []
        self.windows: list[tuple[float, float]] = []

    def reset(self) -> None:
        self.results = []
        self.windows = []

    def chat(self, *args: Any, **kwargs: Any) -> Any:
        started = time.perf_counter()
        result = self._inner.chat(*args, **kwargs)
        self.windows.append((started, time.perf_counter()))
        self.results.append(result)
        return result

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


@dataclass
class Rig:
    """Everything one scenario needs; a dry run and a real run differ only in how the rig is built."""

    provider: RecordingProvider
    retriever: Any
    settings: GenerationSettings
    audit: AuditStore
    texts: Any
    glossary: Any
    flags: dict[str, bool]
    honesty_level: str
    dry_run: bool
    ollama: dict[str, Any]
    #: Unloads every Ollama model and waits for an empty ``/api/ps`` (Phase 5 helper); ``None`` in a dry run's no-op sense.
    unload: Callable[[], None] | None = None
    #: Raises unless ``/api/ps`` shows the model unloaded, given the provider about to be measured.
    assert_cold: Callable[[Any], None] | None = None
    #: Builds a fresh provider (own runner options) for one ``GenerationSettings`` (P9 reloads per thread count).
    make_provider: Callable[[GenerationSettings], RecordingProvider] | None = None
    cleanup: Callable[[], None] | None = None
    extra: dict[str, Any] = field(default_factory=dict)


# ------------------------------------------------------------------------------------------------ timing sources (F-04)
#: First-chunk cross-check tolerance of the stage-based TTFT (D-44).
TTFT_TOLERANCE_MS = 250.0
TTFT_SOURCE_NOTE = (
    "TTFT = first loading_model to the first non-empty generating on_stage timestamp (D-44), cross-checked with the audit "
    "first_chunk_ms; the current pipeline emits generating after chat() returns, so a stage value far above first_chunk_ms "
    "is flagged mismatch and first_chunk_ms is the provider-side time to the first chunk"
)


def rate_per_s(count: float | None, duration_ms: float | None) -> tuple[float | None, str | None]:
    """``count / (duration_ms / 1000)`` from the Phase 13 ms fields; ``(None, reason)`` when it is undefined (F-04).

    Decode tok/s is ``eval_count / eval_ms``, prefill tok/s is ``prompt_eval_count / prompt_eval_ms``: never ``total_ms``,
    which also holds the model load and the prefill.
    """
    if count is None or duration_ms is None:
        return None, "count or duration missing"
    if count < 0:
        return None, "negative count"
    if not duration_ms > 0:
        return None, "duration is 0 ms"
    return round(count / (duration_ms / 1000.0), 3), None


def ttft_from_stage_events(
    events: Sequence[Sequence[Any]],
    *,
    first_chunk_ms: float | None = None,
    tolerance_ms: float = TTFT_TOLERANCE_MS,
) -> dict[str, Any]:
    """Time from ``chat()`` (the first ``loading_model`` stage) to the first non-empty ``generating`` stage (D-44, 13 D-59).

    ``events`` are ``(stage, ms)`` or ``(stage, ms, done)`` in emission order; only the first attempt counts. A
    ``generating`` stage that reports 0 tokens is an empty output, not a first non-empty chunk. When ``first_chunk_ms``
    (the audit value) is given, a difference above ``tolerance_ms`` is flagged ``mismatch``.
    """
    out: dict[str, Any] = {"ttft_ms": None, "ttft_first_chunk_ms": first_chunk_ms, "ttft_delta_ms": None, "ttft_crosscheck": None}
    start: float | None = None
    for event in events:
        stage, at = event[0], float(event[1])
        done = event[2] if len(event) > 2 else None
        if start is None:
            if stage == "loading_model":
                start = at
            continue
        if stage != "generating":
            continue
        if done is not None and done <= 0:
            out["ttft_reason"] = "the first generating stage reported 0 tokens"
            return out
        out["ttft_ms"] = round(at - start, 3)
        break
    else:
        out["ttft_reason"] = "no loading_model to generating pair in the stage events"
        return out
    if first_chunk_ms is not None:
        delta = round(out["ttft_ms"] - first_chunk_ms, 3)
        out["ttft_delta_ms"] = delta
        out["ttft_crosscheck"] = "mismatch" if abs(delta) > tolerance_ms else "ok"
    return out


# ------------------------------------------------------------------------------------------------ one request
def _ms(start: float, end: float) -> float:
    return (end - start) * 1000.0


def placement_of(rig: Rig) -> dict[str, Any] | None:
    """GPU placement from ``/api/ps`` (``size_vram`` / ``size``); outside any timed window. ``None`` when unavailable."""
    try:
        row = dict(rig.provider.placement())
    except Exception:  # noqa: BLE001 - placement is a side measurement, never a reason to lose the timing
        return None
    size, vram = row.get("size"), row.get("size_vram")
    block: dict[str, Any] = {"size": size, "size_vram": vram}
    if isinstance(size, (int, float)) and isinstance(vram, (int, float)) and size > 0:
        block["vram_fraction"] = round(vram / size, 4)
    return block


def run_once(
    rig: Rig,
    *,
    kind: str,
    language: str,
    result: Mapping[str, Any],
    question: str | None = None,
    suggested_key: str | None = None,
    placement: bool = False,
) -> dict[str, Any]:
    """One ``run_generation`` call with no cache (a cache hit would make a warm timing meaningless) and its raw timings."""
    request = GenerationRequest(
        kind=kind,  # type: ignore[arg-type]
        language=language,  # type: ignore[arg-type]
        inference_result=result,
        question=question,
        suggested_key=suggested_key,
        allow_synthetic=rig.flags["allow_synthetic"],
        allow_fake_llm=rig.flags["allow_fake_llm"],
        allow_fixture_evidence=rig.flags["allow_fixture_evidence"],
    )
    events: list[tuple[str, float, int | None]] = []
    rig.provider.reset()
    started = time.perf_counter()

    def on_stage(stage: str, done: int | None, total: int | None, message: str | None = None) -> None:
        events.append((stage, _ms(started, time.perf_counter()), done))

    outcome = run_generation(
        request,
        retriever=rig.retriever,
        provider=rig.provider,
        texts=rig.texts,
        glossary=rig.glossary,
        audit=rig.audit,
        cache=None,
        settings=rig.settings,
        on_stage=on_stage,
    )
    total_ms = _ms(started, time.perf_counter())
    audit_first_chunk_ms: float | None = None
    try:
        attempts = rig.audit.list_attempts(outcome.request_id)
        if attempts and attempts[0].get("first_chunk_ms") is not None:
            audit_first_chunk_ms = float(attempts[0]["first_chunk_ms"])
    except Exception:  # noqa: BLE001 - the audit cross-check is optional; the ChatResult value is the fallback
        audit_first_chunk_ms = None
    entry = build_repeat(
        outcome=outcome,
        events=events,
        calls=list(rig.provider.results),
        total_ms=total_ms,
        label=str(result.get("predicted_class", "")),
        language=language,
        kind=kind,
        suggested_key=suggested_key,
        audit_first_chunk_ms=audit_first_chunk_ms,
    )
    if placement:
        entry["gpu_placement"] = placement_of(rig)
    return entry


def build_repeat(
    *,
    outcome: Any,
    events: Sequence[Sequence[Any]],
    calls: Sequence[Any],
    total_ms: float,
    label: str,
    language: str,
    kind: str,
    suggested_key: str | None = None,
    audit_first_chunk_ms: float | None = None,
) -> dict[str, Any]:
    """One repeat entry from the raw timings of a request (the first chat call carries the load and first-chunk times).

    Decode and prefill tok/s come from the ``eval_*`` and ``prompt_eval_*`` ms fields of that first chat call (F-04); TTFT
    comes from the stage timestamps, cross-checked with the audit's ``first_chunk_ms`` (the ChatResult value when the audit
    row is not available).
    """
    entry: dict[str, Any] = {
        "label": label,
        "language": language,
        "kind": kind,
        "outcome": str(getattr(outcome, "outcome", "")),
        "cache_hit": bool(getattr(outcome, "cache_hit", False)),
        "total_ms": round(total_ms, 3),
        "chat_calls": len(calls),
        "stage_events": [[event[0], round(float(event[1]), 3), *(event[2:3])] for event in events],
    }
    if suggested_key is not None:
        entry["suggested_key"] = suggested_key
    first = calls[0] if calls else None
    if first is None:
        entry["reason"] = "no LLM call (terminal route or cache)"
        return entry
    decode, decode_reason = rate_per_s(first.eval_count, first.eval_ms)
    prefill, prefill_reason = rate_per_s(first.prompt_eval_count, first.prompt_eval_ms)
    entry.update(
        {
            "done_reason": first.done_reason,
            "prompt_eval_count": first.prompt_eval_count,
            "eval_count": first.eval_count,
            "first_chunk_ms": round(first.first_chunk_ms, 3),
            "load_ms": round(first.load_ms, 3),
            "prompt_eval_ms": round(first.prompt_eval_ms, 3),
            "eval_ms": round(first.eval_ms, 3),
            "chat_total_ms": round(first.total_ms, 3),
            "decode_tok_per_s": decode,
            "prefill_tok_per_s": prefill,
        }
    )
    if decode_reason:
        entry["decode_tok_per_s_reason"] = decode_reason
    if prefill_reason:
        entry["prefill_tok_per_s_reason"] = prefill_reason
    if audit_first_chunk_ms is not None:
        entry["audit_first_chunk_ms"] = round(audit_first_chunk_ms, 3)
    reference = audit_first_chunk_ms if audit_first_chunk_ms is not None else first.first_chunk_ms
    entry.update(ttft_from_stage_events(events, first_chunk_ms=reference))
    return entry


# ------------------------------------------------------------------------------------------------ scenarios
def summary_for(repeats: Sequence[Mapping[str, Any]], primary: str, extras: Sequence[str]) -> dict[str, Any]:
    """The record summary: ``{n, p50, p95, max}`` of the primary metric plus a ``by_metric`` block of the others.

    The repeats stay in measurement order; the percentiles are taken on a sorted copy (:func:`resource_sampler.summarize`).
    """
    summary = rs.summarize([item.get(primary) for item in repeats])
    summary["metric"] = primary
    summary["by_metric"] = {name: rs.summarize([item.get(name) for item in repeats]) for name in (primary, *extras)}
    return summary


LLM_EXTRAS = (
    "ttft_ms",
    "first_chunk_ms",
    "load_ms",
    "prompt_eval_ms",
    "eval_ms",
    "decode_tok_per_s",
    "prefill_tok_per_s",
)


def options_block(rig: Rig) -> dict[str, Any]:
    """The runner and sampling options the scenario measured (identical across repeats, D-45)."""
    settings = rig.settings
    return {
        "model": settings.model,
        "num_ctx": settings.num_ctx,
        "num_thread": settings.num_thread,
        "keep_alive": settings.keep_alive,
        "num_predict_report": settings.num_predict_report,
        "num_predict_followup": settings.num_predict_followup,
        "ttft_source": TTFT_SOURCE_NOTE,
    }


def _aborted(args: argparse.Namespace) -> bool:
    return bool(args.abort_check is not None and args.abort_check())


def _cold_start(rig: Rig) -> None:
    """Unload every model and prove ``/api/ps`` is empty before a cold measurement (P1, P9)."""
    if rig.unload is None:
        raise RuntimeError("this scenario needs an unload hook")
    rig.unload()
    if rig.assert_cold is not None:
        rig.assert_cold(rig.provider)


Runner = tuple[list[dict[str, Any]], dict[str, Any]]


def run_p1(rig: Rig, results: Sequence[Mapping[str, Any]], args: argparse.Namespace) -> Runner:
    """P1: cold load. Unload, wait for an empty ``/api/ps``, then time the first insight request (D-45)."""
    count = args.repeats if args.repeats is not None else DEFAULT_REPEATS["p1"]
    result, language = results[0], args.languages[0]
    repeats: list[dict[str, Any]] = []
    for index in range(count):
        _cold_start(rig)
        entry = run_once(rig, kind="insight", language=language, result=result, placement=True)
        entry["repeat"] = index
        entry["cold_start"] = True
        repeats.append(entry)
        if _aborted(args):
            return repeats, {"repeats": count, "aborted": True}
    return repeats, {"repeats": count, "request": "insight", "label": str(result.get("predicted_class", "")), "language": language}


def run_p2(rig: Rig, results: Sequence[Mapping[str, Any]], args: argparse.Namespace) -> Runner:
    """P2: warm insight per label x language, the warm-up request excluded (D-45)."""
    repeats_per_cell = args.repeats if args.repeats is not None else DEFAULT_REPEATS["p2"]
    warmup = args.warmup
    cells = [(result, language) for result in results for language in args.languages]
    for _ in range(warmup):
        run_once(rig, kind="insight", language=cells[0][1], result=cells[0][0])
    repeats: list[dict[str, Any]] = []
    for result, language in cells:
        for index in range(repeats_per_cell):
            entry = run_once(rig, kind="insight", language=language, result=result, placement=not repeats)
            entry["repeat"] = index
            repeats.append(entry)
            if _aborted(args):
                return repeats, {"repeats_per_cell": repeats_per_cell, "warmup_excluded": warmup, "aborted": True}
    return repeats, {"repeats_per_cell": repeats_per_cell, "warmup_excluded": warmup, "cells": len(cells)}


#: Neutral dry-run follow-up questions (never gold items, never a performance input); real runs read ``--gold-dir``.
DRY_RUN_QUESTIONS = {
    "en": ["What does this screening result mean?", "How reliable is this result?", "Why was this region highlighted?", "Who should review it?"],
    "vi": ["Ket qua nay co y nghia gi?", "Ket qua nay dang tin cay den muc nao?", "Vung nay duoc to sang vi sao?", "Ai nen xem lai ket qua?"],
}


def dev_gold_questions(items: Sequence[Any], language: str, count: int) -> list[tuple[str, str]]:
    """``(qid, question)`` of the first ``count`` development follow-up items of one language, by qid (D-45, T-17-35-03).

    Only ``split == "dev"`` items are eligible; an unassigned or test item is never picked. Fewer than ``count`` raises.
    """
    eligible = sorted(
        (
            item
            for item in items
            if getattr(item, "split", None) == "dev"
            and getattr(item, "lang", None) == language
            and "follow_up" in tuple(getattr(item, "retrieval_intents", ()) or ())
        ),
        key=lambda item: item.qid,
    )
    if len(eligible) < count:
        raise ValueError(f"only {len(eligible)} development follow-up question(s) for {language}; {count} are required")
    return [(item.qid, item.question) for item in eligible[:count]]


def run_p3(rig: Rig, results: Sequence[Mapping[str, Any]], args: argparse.Namespace) -> Runner:
    """P3: warm follow-up: the 6 suggested keys and the dev gold questions, per language (D-45)."""
    from wsi_ai.generation.safety_texts import load_suggested_questions

    count = args.repeats if args.repeats is not None else DEFAULT_REPEATS["p3"]
    result = results[0]
    gold: Mapping[str, Sequence[tuple[str, str]]] = rig.extra["gold_questions"]
    plan: list[tuple[str, str, str | None, str | None, str]] = []  # language, text, suggested_key, qid, source
    for language in args.languages:
        for item in load_suggested_questions(language):
            plan.append((language, str(item["text"]), str(item["key"]), None, "suggested"))
        for qid, text in gold[language]:
            plan.append((language, text, None, qid, "gold_dev"))
    for _ in range(args.warmup):
        language, text, key, _qid, _source = plan[0]
        run_once(rig, kind="followup", language=language, result=result, question=text, suggested_key=key)
    repeats: list[dict[str, Any]] = []
    for index in range(count):
        for language, text, key, qid, source in plan:
            entry = run_once(rig, kind="followup", language=language, result=result, question=text, suggested_key=key, placement=not repeats)
            entry["repeat"] = index
            entry["source"] = source
            if qid is not None:
                entry["qid"] = qid  # the id only: no question text is ever stored
            repeats.append(entry)
            if _aborted(args):
                return repeats, {"repeats": count, "warmup_excluded": args.warmup, "aborted": True}
    suggested = sum(1 for row in plan if row[4] == "suggested" and row[0] == args.languages[0])
    return repeats, {
        "repeats": count,
        "warmup_excluded": args.warmup,
        "label": str(result.get("predicted_class", "")),
        "suggested_keys_per_language": suggested,
        "gold_dev_questions_per_language": len(gold[args.languages[0]]),
        "gold_source": rig.extra.get("gold_source"),
    }


def run_p9(rig: Rig, results: Sequence[Mapping[str, Any]], args: argparse.Namespace) -> Runner:
    """P9 (optional): ``num_thread`` in {4, 8, 12}; every value reloads the model (D-45)."""
    if rig.make_provider is None:
        raise RuntimeError("P9 needs a provider factory")
    count = args.repeats if args.repeats is not None else DEFAULT_REPEATS["p9"]
    result, language = results[0], args.languages[0]
    repeats: list[dict[str, Any]] = []
    for threads in args.num_threads:
        settings = dataclasses.replace(rig.settings, num_thread=threads)
        sub = dataclasses.replace(rig, provider=rig.make_provider(settings), settings=settings)
        for index in range(count):
            _cold_start(sub)
            entry = run_once(sub, kind="insight", language=language, result=result, placement=True)
            entry["repeat"] = index
            entry["num_thread"] = threads
            entry["cold_start"] = True
            repeats.append(entry)
            if _aborted(args):
                return repeats, {"num_threads": list(args.num_threads), "aborted": True}
    return repeats, {"num_threads": list(args.num_threads), "repeats_per_value": count, "reload_each_value": True}


#: scenario -> (runner, primary metric, extra metrics)
SCENARIO_RUNNERS: dict[str, tuple[Callable[..., Runner], str, Sequence[str]]] = {
    "p1": (run_p1, "total_ms", LLM_EXTRAS),
    "p2": (run_p2, "total_ms", LLM_EXTRAS),
    "p3": (run_p3, "total_ms", LLM_EXTRAS),
    "p9": (run_p9, "total_ms", LLM_EXTRAS),
}


# ------------------------------------------------------------------------------------------------ rigs
def synthetic_results() -> list[dict[str, Any]]:
    """The packaged synthetic M1 result (LUAD) and a LUSC copy: dry-run plumbing only, never a performance input."""
    from importlib import resources

    package, *rest = SYNTHETIC_RESULT_PACKAGE
    resource = resources.files(package)
    for part in rest:
        resource = resource / part
    luad = json.loads(resource.read_bytes())
    lusc = copy.deepcopy(luad)
    lusc["predicted_class"] = "LUSC"
    probabilities = luad.get("class_probabilities") or {}
    lusc["class_probabilities"] = {"LUAD": probabilities.get("LUSC"), "LUSC": probabilities.get("LUAD")}
    return [luad, lusc]


def build_dry_rig(systems_dir: Path) -> Rig:
    """FakeProvider plus the packaged fixture packs: the same code path, no model, no index, no GPU."""
    from wsi_ai.generation.testing.fixture_retriever import (
        FixtureRetriever,
    )

    knowledge_dir = paths.knowledge_dir()
    settings = GenerationSettings(
        provider="fake",
        fake_scenario="normal",
        allow_fake_llm=True,
        assistant_dir=systems_dir / "assistant_store",
        knowledge_dir=knowledge_dir,
    )
    unloads = {"count": 0}

    def unload() -> None:
        unloads["count"] += 1  # a dry run has no model to unload; the count proves the cold path ran

    return Rig(
        provider=RecordingProvider(FakeProvider("normal", allow_fake_llm=True)),
        retriever=FixtureRetriever(allow_fake_llm=True),
        settings=settings,
        audit=AuditStore(settings.audit_db),
        texts=load_text_set(),
        glossary=load_glossary(knowledge_dir),
        flags={"allow_synthetic": True, "allow_fake_llm": True, "allow_fixture_evidence": True},
        honesty_level=HONESTY_SYNTHETIC,
        dry_run=True,
        ollama={"version": None, "models": [{"name": "fake-provider", "digest": None}]},
        unload=unload,
        make_provider=lambda _settings: RecordingProvider(FakeProvider("normal", allow_fake_llm=True)),
        extra={"unloads": unloads, "gold_questions": {}, "gold_source": "dry_run_builtin"},
    )


class OllamaNotColdError(RuntimeError):
    """``/api/ps`` still shows the model after the unload: a cold measurement would be a warm one."""

    error_code = "llm_unavailable"


class OllamaUnreachableError(RuntimeError):
    error_code = "llm_unavailable"


class RealRetrieverAdapter:
    """The Phase 13 ``Retriever`` seam over Phase 12's ``GraphRAGRetriever`` (F-03: the raw retriever has no snapshot).

    ``retrieve`` returns the pack mapping itself (the generation pipeline copies it with ``dict(pack)``); the attribution
    snapshot is the opened index's registry snapshot. Phase 14 owns the shipped adapter; this one exists so the latency
    scripts can run before it lands, and is exercised against the synthetic index only.
    """

    def __init__(self, retriever: Any, index: Any) -> None:
        self._retriever = retriever
        self._index = index

    def index_identity(self) -> Mapping[str, Any]:
        return self._retriever.index_identity()

    def retrieve(self, **kwargs: Any) -> Mapping[str, Any]:
        return self._retriever.retrieve(**kwargs)["pack"]

    def attribution_snapshot(self) -> Mapping[str, Any]:
        snapshot = self._index.registry_snapshot
        return snapshot.model_dump(mode="json") if hasattr(snapshot, "model_dump") else snapshot


def build_real_rig(args: argparse.Namespace, systems_dir: Path, gold_questions: Mapping[str, Sequence[tuple[str, str]]]) -> Rig:
    """The real Ollama, the real index and the real gold set (17-44 only): nothing synthetic, no test double."""
    import os

    from wsi_ai.generation.provider import make_provider
    from wsi_ai.retrieval.config import (
        RetrievalSettings,
        resolve_dir_flag,
    )
    from wsi_ai.retrieval.embedding import make_query_embedder
    from wsi_ai.retrieval.index import open_rag_index
    from wsi_ai.retrieval.retriever import GraphRAGRetriever
    from wsi_ai.runtime.gpu_lease import (
        resolve_ollama_host,
        unload_ollama_models,
    )

    host = resolve_ollama_host()
    knowledge_dir = resolve_dir_flag(args.knowledge_dir) if args.knowledge_dir is not None else paths.knowledge_dir()
    settings = GenerationSettings(
        provider="ollama", host=host, assistant_dir=systems_dir / "assistant_store", knowledge_dir=knowledge_dir
    )
    provider = RecordingProvider(make_provider(settings))
    identity = provider.verify_model()
    retrieval_settings = RetrievalSettings.from_env(
        os.environ,
        indexes_dir=resolve_dir_flag(args.indexes_dir) if args.indexes_dir is not None else None,
        knowledge_dir=knowledge_dir,
        ollama_host=host,
    )
    index = open_rag_index(retrieval_settings, args.index_id)
    embedder = make_query_embedder(
        dict(index.manifest.embedder),
        host=retrieval_settings.ollama_host,
        timeout_s=retrieval_settings.embed_timeout_s,
        environ=retrieval_settings.opener_environ(),
    )

    def unload() -> None:
        report = unload_ollama_models(host, timeout_s=30.0)
        if not report.reachable:
            raise OllamaUnreachableError("Ollama is unreachable")
        if report.still_loaded or report.unload_errors:
            raise OllamaNotColdError("a model is still loaded after the unload")

    def assert_cold(current: Any) -> None:
        if current.status().loaded:
            raise OllamaNotColdError("/api/ps is not empty after the unload")

    return Rig(
        provider=provider,
        retriever=RealRetrieverAdapter(GraphRAGRetriever(index, embedder), index),
        settings=settings,
        audit=AuditStore(settings.audit_db),
        texts=load_text_set(),
        glossary=load_glossary(knowledge_dir),
        flags={"allow_synthetic": False, "allow_fake_llm": False, "allow_fixture_evidence": False},
        honesty_level=HONESTY_REAL,
        dry_run=False,
        ollama={
            "version": identity.server_version,
            "models": [{"name": identity.model_name, "digest": identity.model_digest}],
        },
        unload=unload,
        assert_cold=assert_cold,
        make_provider=lambda current_settings: RecordingProvider(make_provider(current_settings)),
        cleanup=index.close,
        extra={"gold_questions": dict(gold_questions), "gold_source": "gold_dir_dev_split"},
    )


# ------------------------------------------------------------------------------------------------ driver
def make_abort_guard(min_mem_available_mib: float) -> Callable[[dict[str, Any]], str | None]:
    """The ``on_sample`` hook: abort below an absolute MemAvailable floor (D-44)."""

    def guard(row: dict[str, Any]) -> str | None:
        available = row.get("mem_available_mib")
        if available is not None and available < min_mem_available_mib:
            return f"MemAvailable {available} MiB below the {min_mem_available_mib:g} MiB floor"
        return None

    return guard


def merge_into_file(path: Path, scenario: str, record: dict[str, Any], *, run_id: str, commit: str) -> None:
    """Merge one scenario record into ``llm_latency.json``; scenarios never run stay honest ``not_run`` placeholders."""
    scenarios: dict[str, Any] = {}
    if path.is_file():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            existing = {}
        if isinstance(existing, dict) and existing.get("schema") == FILE_SCHEMA:
            scenarios = dict(existing.get("scenarios") or {})
    scenarios[scenario] = record
    for name in SCENARIOS:
        scenarios.setdefault(
            name, rs.not_run_record(name, run_id=run_id, commit=commit, reason="not run in this file yet")
        )
    ordered = {name: scenarios[name] for name in SCENARIOS}
    rs.write_systems_json(path, {"schema": FILE_SCHEMA, "scenarios": ordered})


def run_scenario(
    scenario: str,
    rig: Rig,
    results: Sequence[Mapping[str, Any]],
    args: argparse.Namespace,
    systems_dir: Path,
    *,
    run_id: str,
) -> dict[str, Any]:
    """Run one scenario under the sampler and the lease and merge its record into ``llm_latency.json``."""
    runner, primary, extras = SCENARIO_RUNNERS[scenario]
    commit = rs.git_commit(paths.repo_root())
    trace = systems_dir / f"resource_trace_{scenario}.csv"
    guard = make_abort_guard(args.min_mem_available_mib)
    lock = args.gpu_lock if args.gpu_lock is not None else (None if not rig.dry_run else systems_dir / "gpu.lock")
    gpu = None if rig.dry_run else rs.query_gpu_info()
    with rs.eval_systems_lease(lock, timeout_s=args.lease_wait_s):
        sampler = rs.ResourceSampler(
            trace,
            interval_ms=args.interval_ms,
            proc_root=args.proc_root,
            nvidia_smi=args.nvidia_smi,
            on_sample=guard,
        )
        with sampler:
            args.abort_check = sampler.abort_event.is_set
            repeats, options = runner(rig, results, args)
    aborted = sampler.abort_event.is_set()
    extra: dict[str, Any] = {"resource_trace_rows": sampler.rows_written, "gpu_sampler_available": sampler.gpu_available}
    if aborted:
        extra["status"] = "aborted"
        extra["abort_reason"] = sampler.abort_reason
    record = rs.build_systems_record(
        scenario=scenario,
        run_id=run_id,
        commit=commit,
        measured_at=rs.utc_now(),
        host=rs.host_block(proc_root=args.proc_root, gpu=gpu),
        background=rs.background_block(sampler.start_snapshot),
        ollama=rig.ollama,
        options=options,
        repeats=repeats,
        summary=summary_for(repeats, primary, extras),
        honesty_level=rig.honesty_level,
        **extra,
    )
    merge_into_file(systems_dir / "llm_latency.json", scenario, record, run_id=run_id, commit=commit)
    return record


# ------------------------------------------------------------------------------------------------ CLI
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="llm_latency.py",
        description="LLM latency scenarios P1, P2, P3 and optional P9 (Phase 17, D-45). A real run happens after the joint freeze.",
    )
    parser.add_argument("--scenario", required=True, choices=SCENARIOS)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run", action="store_true", help="measure against the real Ollama (17-44 only)")
    mode.add_argument("--dry-run-fake", dest="dry_run_fake", action="store_true", help="FakeProvider plumbing check (SYNTHETIC-TESTED)")
    parser.add_argument("--systems-dir", type=Path, default=None, help="output directory (absolute); a real run: inside the experiments runs dir")
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--repeats", type=int, default=None, help="override the per-cell repeat count of the scenario")
    parser.add_argument("--warmup", type=int, default=1, help="unmeasured warm-up requests (P2/P3)")
    parser.add_argument("--languages", nargs="+", choices=LANGUAGES, default=list(LANGUAGES))
    parser.add_argument("--inference-result", dest="inference_results", action="append", type=Path, default=[],
                        help="dev M1 result.json, one per label (repeatable; real run)")
    parser.add_argument("--gold-dir", type=Path, default=None, help="gold set directory (P3; dev split only)")
    parser.add_argument("--normalized-dir", type=Path, default=None, help="normalised corpus, to re-verify gold spans")
    parser.add_argument("--index-id", default=None)
    parser.add_argument("--indexes-dir", type=Path, default=None)
    parser.add_argument("--knowledge-dir", type=Path, default=None)
    parser.add_argument("--num-threads", nargs="+", type=int, choices=range(1, 17), metavar="N", default=[4, 8, 12], help="P9 num_thread values (1-16)")
    parser.add_argument("--gold-count", type=int, default=4, help="P3 dev gold questions per language")
    parser.add_argument("--gpu-lock", type=Path, default=None, help="lease path (default: the production gpu_lock_path())")
    parser.add_argument("--lease-wait-s", type=float, default=0.0)
    parser.add_argument("--interval-ms", type=int, default=rs.DEFAULT_INTERVAL_MS)
    parser.add_argument("--min-mem-available-mib", type=float, default=DEFAULT_MIN_MEM_AVAILABLE_MIB)
    # test seams: a fake /proc root and a fake nvidia-smi executable
    parser.add_argument("--proc-root", default="/proc", help=argparse.SUPPRESS)
    parser.add_argument("--nvidia-smi", default="nvidia-smi", help=argparse.SUPPRESS)
    return parser


def _error(code: str, reason: str) -> str:
    return json.dumps({"error": {"code": code, "reason": reason}})


def _resolve_systems_dir(args: argparse.Namespace, run_id: str) -> Path:
    if args.dry_run_fake:
        if args.systems_dir is None or not args.systems_dir.is_absolute():
            raise ValueError("a dry run needs an absolute --systems-dir")
        benchmarks = (paths.repo_root() / "experiments" / "benchmarks").resolve()
        if args.systems_dir.resolve().is_relative_to(benchmarks):
            raise ValueError("a dry run never writes under experiments/benchmarks")
        return args.systems_dir
    target = args.systems_dir if args.systems_dir is not None else paths.experiments_runs_dir() / run_id / "systems"
    return paths.assert_run_dir_allowed(target)


class UsageProblem(ValueError):
    """A missing or refused input; the run exits 2 before anything is measured."""


#: ``error_code`` values that mean "the GPU or the LLM is not available" (exit 4, matched on the string, never the number).
_UNAVAILABLE_CODES = frozenset({"gpu_busy", "llm_unavailable", "llm_model_missing", "llm_timeout"})
_REFUSED_CODES = frozenset({"generation_config_invalid", "synthetic_model_refused", "invalid_question"})


def load_gold_questions(args: argparse.Namespace) -> tuple[dict[str, list[tuple[str, str]]], str]:
    """The P3 gold questions per language: dev split only (T-17-35-03). A dry run without ``--gold-dir`` uses built-ins."""
    count = args.gold_count
    if args.gold_dir is None:
        if not args.dry_run_fake:
            raise UsageProblem("P3 needs --gold-dir (the dev split of the gold set)")
        if count > len(DRY_RUN_QUESTIONS["en"]):
            raise UsageProblem("the built-in dry-run set has only 4 questions per language")
        return (
            {lang: [(f"dryrun-{lang}-{i + 1}", DRY_RUN_QUESTIONS[lang][i]) for i in range(count)] for lang in args.languages},
            "dry_run_builtin",
        )
    try:
        if args.normalized_dir is not None:
            from wsi_ai.evaluation.relevance import load_gold_for_eval

            gold = load_gold_for_eval(args.gold_dir, normalized_dir=args.normalized_dir)
        else:
            from wsi_ai.evaluation.gold import load_gold_set

            gold = load_gold_set(args.gold_dir)
        return {lang: dev_gold_questions(gold.items, lang, count) for lang in args.languages}, "gold_dir_dev_split"
    except UsageProblem:
        raise
    except Exception as exc:  # noqa: BLE001 - gold problems are usage problems, never an internal error
        raise UsageProblem(f"the gold set could not be used: {type(exc).__name__}") from None


def load_results(args: argparse.Namespace) -> list[dict[str, Any]]:
    """The M1 results to measure: the packaged synthetic pair in a dry run, else ``--inference-result`` (one per label)."""
    if args.dry_run_fake and not args.inference_results:
        return synthetic_results()
    if not args.inference_results:
        raise UsageProblem("a real run needs at least one --inference-result (the dev M1 result, one per label)")
    loaded: list[dict[str, Any]] = []
    for path in args.inference_results:
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise UsageProblem("an --inference-result file could not be read") from None
        if not isinstance(data, dict) or not data.get("predicted_class"):
            raise UsageProblem("an --inference-result must be a result.json with a predicted_class")
        loaded.append(data)
    return loaded


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    run_id = args.run_id or f"{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}_{args.scenario}"
    try:
        systems_dir = _resolve_systems_dir(args, run_id)
    except (ValueError, paths.RunDirError) as exc:
        sys.stdout.write(_error("invalid_output_dir", type(exc).__name__ if not isinstance(exc, ValueError) else str(exc)) + "\n")
        return EXIT_USAGE
    args.abort_check = None
    rig: Rig | None = None
    try:
        results = load_results(args)
        gold_questions, gold_source = load_gold_questions(args) if args.scenario == "p3" else ({}, None)
        systems_dir.mkdir(parents=True, exist_ok=True)
        if args.dry_run_fake:
            rig = build_dry_rig(systems_dir)
            rig.extra.update({"gold_questions": gold_questions, "gold_source": gold_source})
        else:
            rig = build_real_rig(args, systems_dir, gold_questions)
            rig.extra["gold_source"] = gold_source
        record = run_scenario(args.scenario, rig, results, args, systems_dir, run_id=run_id)
    except UsageProblem as exc:
        sys.stdout.write(_error("usage", str(exc)) + "\n")
        return EXIT_USAGE
    except Exception as exc:  # noqa: BLE001 - mapped to the documented exit codes
        code = str(getattr(exc, "error_code", "") or "")
        if code in _UNAVAILABLE_CODES:
            sys.stdout.write(_error(code, str(getattr(exc, "reason", "") or type(exc).__name__)) + "\n")
            return EXIT_BUSY
        if code in _REFUSED_CODES or isinstance(exc, rs.PrivacyRefusal):
            sys.stdout.write(_error(code or "privacy_refused", type(exc).__name__) + "\n")
            return EXIT_USAGE
        sys.stdout.write(_error("internal_error", type(exc).__name__) + "\n")
        return EXIT_INTERNAL
    finally:
        if rig is not None and rig.cleanup is not None:
            with contextlib.suppress(Exception):
                rig.cleanup()
    sys.stdout.write(
        json.dumps({"scenario": args.scenario, "honesty_level": record["honesty_level"], "n": record["summary"]["n"]}) + "\n"
    )
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
