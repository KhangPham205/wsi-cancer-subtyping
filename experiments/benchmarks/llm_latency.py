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
    unload: Callable[[], None] | None = None
    make_provider: Callable[[int | None], Any] | None = None
    cleanup: Callable[[], None] | None = None
    extra: dict[str, Any] = field(default_factory=dict)


# ------------------------------------------------------------------------------------------------ one request
def _ms(start: float, end: float) -> float:
    return (end - start) * 1000.0


def run_once(
    rig: Rig,
    *,
    kind: str,
    language: str,
    result: Mapping[str, Any],
    question: str | None = None,
    suggested_key: str | None = None,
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
    events: list[tuple[str, float]] = []
    rig.provider.reset()
    started = time.perf_counter()

    def on_stage(stage: str, done: int | None, total: int | None, message: str | None = None) -> None:
        events.append((stage, _ms(started, time.perf_counter())))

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
    return build_repeat(
        outcome=outcome,
        events=events,
        calls=list(rig.provider.results),
        total_ms=total_ms,
        label=str(result.get("predicted_class", "")),
        language=language,
        kind=kind,
        suggested_key=suggested_key,
    )


def build_repeat(
    *,
    outcome: Any,
    events: Sequence[tuple[str, float]],
    calls: Sequence[Any],
    total_ms: float,
    label: str,
    language: str,
    kind: str,
    suggested_key: str | None = None,
) -> dict[str, Any]:
    """One repeat entry from the raw timings of a request (the first chat call carries the load and first-chunk times)."""
    entry: dict[str, Any] = {
        "label": label,
        "language": language,
        "kind": kind,
        "outcome": str(getattr(outcome, "outcome", "")),
        "cache_hit": bool(getattr(outcome, "cache_hit", False)),
        "total_ms": round(total_ms, 3),
        "chat_calls": len(calls),
        "stage_events": [[stage, round(at, 3)] for stage, at in events],
    }
    if suggested_key is not None:
        entry["suggested_key"] = suggested_key
    first = calls[0] if calls else None
    if first is None:
        entry["reason"] = "no LLM call (terminal route or cache)"
        return entry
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
        }
    )
    return entry


# ------------------------------------------------------------------------------------------------ scenarios
def summary_for(repeats: Sequence[Mapping[str, Any]], primary: str, extras: Sequence[str]) -> dict[str, Any]:
    """The record summary: ``{n, p50, p95, max}`` of the primary metric plus a ``by_metric`` block of the others."""
    summary = rs.summarize([item.get(primary) for item in repeats])
    summary["metric"] = primary
    summary["by_metric"] = {name: rs.summarize([item.get(name) for item in repeats]) for name in (primary, *extras)}
    return summary


P2_EXTRAS = ("first_chunk_ms", "load_ms", "prompt_eval_ms", "eval_ms")


def run_p2(rig: Rig, results: Sequence[Mapping[str, Any]], args: argparse.Namespace) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """P2: warm insight per label x language, the warm-up request excluded (D-45)."""
    repeats_per_cell = args.repeats if args.repeats is not None else DEFAULT_REPEATS["p2"]
    warmup = args.warmup
    cells = [(result, language) for result in results for language in args.languages]
    for _ in range(warmup):
        run_once(rig, kind="insight", language=cells[0][1], result=cells[0][0])
    repeats: list[dict[str, Any]] = []
    for result, language in cells:
        for index in range(repeats_per_cell):
            entry = run_once(rig, kind="insight", language=language, result=result)
            entry["repeat"] = index
            repeats.append(entry)
            if args.abort_check is not None and args.abort_check():
                return repeats, {"repeats_per_cell": repeats_per_cell, "warmup_excluded": warmup, "aborted": True}
    return repeats, {"repeats_per_cell": repeats_per_cell, "warmup_excluded": warmup, "cells": len(cells)}


# scenario name -> (runner, primary metric, extra metrics); filled in as scenarios are implemented
SCENARIO_RUNNERS: dict[str, tuple[Callable[..., Any], str, Sequence[str]]] = {
    "p2": (run_p2, "total_ms", P2_EXTRAS),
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
    parser.add_argument("--num-threads", nargs="+", type=int, default=[4, 8, 12], help="P9 num_thread values")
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


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    run_id = args.run_id or f"{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}_{args.scenario}"
    try:
        systems_dir = _resolve_systems_dir(args, run_id)
    except (ValueError, paths.RunDirError) as exc:
        sys.stdout.write(_error("invalid_output_dir", type(exc).__name__ if not isinstance(exc, ValueError) else str(exc)) + "\n")
        return EXIT_USAGE
    if args.scenario not in SCENARIO_RUNNERS:
        sys.stdout.write(_error("scenario_unavailable", args.scenario) + "\n")
        return EXIT_USAGE
    systems_dir.mkdir(parents=True, exist_ok=True)
    args.abort_check = None
    if args.dry_run_fake:
        rig = build_dry_rig(systems_dir)
        results: Sequence[Mapping[str, Any]] = synthetic_results()
    else:
        sys.stdout.write(_error("real_run_unavailable", "the real-run rig is wired in a later commit of this plan") + "\n")
        return EXIT_USAGE
    try:
        record = run_scenario(args.scenario, rig, results, args, systems_dir, run_id=run_id)
    except Exception as exc:  # noqa: BLE001 - mapped to the documented exit codes
        code = getattr(exc, "error_code", None)
        if code == "gpu_busy":
            sys.stdout.write(_error("gpu_busy", getattr(exc, "reason", "lease_timeout")) + "\n")
            return EXIT_BUSY
        sys.stdout.write(_error("internal_error", type(exc).__name__) + "\n")
        return EXIT_INTERNAL
    finally:
        if rig.cleanup is not None:
            with contextlib.suppress(Exception):
                rig.cleanup()
    sys.stdout.write(
        json.dumps({"scenario": args.scenario, "honesty_level": record["honesty_level"], "n": record["summary"]["n"]}) + "\n"
    )
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
