"""P4: end-to-end report timing over the in-process API (Phase 17, D-45 P4, D-52, EVR-05).

Drives the real backend application in process, one fresh application and one fresh store per repeat::

    POST /api/inference/{id}/insight        poll GET /api/insights/{id}     every 0.25 s until the job is terminal
    POST /api/inference/{id}/reports        poll GET /api/reports/{id}      every 0.25 s until the job is terminal

Every repeat runs on a label x language cell of a development slide (``--slide-id``, one slide per label) or on CMU-1 and
gets its own store ``systems/p4_store/rep<i>/`` (retained for the D-41 audit): a copy of the slide's extraction and
inference directories under ``processed/`` plus fresh ``jobs/``, ``assistant/`` and the audit database, all passed to
``Settings`` as absolute paths. The raw data, the models, the encoder weights, the RAG index and the knowledge directory stay
the real ones, read only. The application's workers take their GPU lease from ``<store>/jobs/gpu.lock`` while this driver
holds the production ``gpu_lock_path()`` lease (purpose ``eval_systems``) for the whole scenario and creates no CUDA context.

Stage timings merge four sources and never invent one: the stage first-seen times of the job polling (resolution = the
0.25 s poll), the audit ``latency_json`` of the insight request, ``EvidencePack.timings_ms`` from the answer cache and the
``render.json`` of the report. A sub-stage no source covers is listed as ``"not instrumented"``.

Output (a real run: inside the experiments runs directory)::

    experiments/runs/<run>/systems/report_e2e.json   {schema, scenarios: {p4: systems-benchmark/1.0 record}}
    experiments/runs/<run>/systems/resource_trace_p4.csv
    experiments/runs/<run>/systems/p4_store/rep<i>/

Exit codes: 0 ok; 1 a repeat failed (the record is still written); 2 usage or refused; 4 GPU busy.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:  # the sibling modules of experiments/benchmarks are imported by name (llm_latency.py does the same)
    sys.path.insert(0, str(HERE))

import resource_sampler as rs
import viewer_responsiveness as vr
from app.main import create_app
from fastapi.testclient import TestClient

FILE_SCHEMA = "report-e2e/1.0"
SCENARIO = "p4"
LANGUAGES = ("en", "vi")
DEFAULT_REPEATS = 5
POLL_S = 0.25
NOT_INSTRUMENTED = "not instrumented"
HONESTY_REAL = vr.HONESTY_REAL
HONESTY_SYNTHETIC = vr.HONESTY_SYNTHETIC
UsageProblem = vr.UsageProblem

#: The stages a polled insight job passes through (Phase 14 ``assistant_jobs`` plus the Phase 13 pipeline stages).
INSIGHT_STAGES = ("queued", "starting", "retrieving", "loading_model", "generating", "validating", "persisting")
#: The five report stages of the Phase 15 ``report_pdf`` job, after the queue wait.
REPORT_STAGES = ("queued", "loading_snapshot", "rendering_images", "rendering_pdf", "verifying", "publishing")
#: ``generation_requests.latency_json`` keys of the Phase 13 pipeline (milliseconds).
AUDIT_LATENCY_KEYS = ("retrieval", "llm", "filter", "render", "total_ms")
#: ``EvidencePack.timings_ms`` keys (milliseconds).
EVIDENCE_TIMING_KEYS = ("hydrate", "embed", "search", "kg", "fuse", "provenance", "select", "total")
#: ``render.json`` fields that carry a time (milliseconds).
RENDER_TIMING_KEYS = ("image_ms", "render_ms")
TERMINAL = ("completed", "failed")


# ------------------------------------------------------------------------------------------------ slide sources
@dataclass(frozen=True)
class SlideSource:
    """One development slide: where its extraction and inference directories live (read-only) and its label."""

    slide_id: str
    inference_id: str
    extraction_id: str
    label: str
    extraction_dir: Path
    inference_dir: Path


def find_source(processed_dir: Path, slide_id: str, inference_ids: Sequence[str] = ()) -> SlideSource:
    """The one completed inference of ``slide_id`` under the source processed directory (``--inference-id`` picks among several)."""
    root = Path(processed_dir) / slide_id / "inference"
    candidates = sorted(
        directory for directory in (root.iterdir() if root.is_dir() else ())
        if (directory / "result.json").is_file() and (not inference_ids or directory.name in inference_ids)
    )
    if len(candidates) != 1:
        raise UsageProblem(
            "each --slide-id needs exactly one completed inference (pass --inference-id to choose among several)"
            if candidates else "a --slide-id has no completed inference in --processed-dir"
        )
    inference_dir = candidates[0]
    try:
        result = json.loads((inference_dir / "result.json").read_text(encoding="utf-8"))
        extraction_id, label = str(result["extraction_id"]), str(result["predicted_class"])
    except (OSError, ValueError, KeyError):
        raise UsageProblem("an inference result.json could not be read") from None
    extraction_dir = Path(processed_dir) / slide_id / extraction_id
    if not extraction_dir.is_dir():
        raise UsageProblem("the extraction directory of an inference is missing in --processed-dir")
    return SlideSource(slide_id, inference_dir.name, extraction_id, label, extraction_dir, inference_dir)


def check_slides(sources: Sequence[SlideSource], label_csv: Path | None, *, cmu1: bool) -> None:
    """Refuse a test-split slide before anything is copied or started (T-17-36-03): development slides or CMU-1 only."""
    if not sources:
        raise UsageProblem("P4 needs at least one --slide-id")
    for source in sources:
        vr.check_slide_allowed(source.slide_id, label_csv, cmu1=cmu1)


@dataclass(frozen=True)
class RepeatPlan:
    index: int
    label: str
    language: str
    repeat: int
    source: SlideSource

    @property
    def store_name(self) -> str:
        return f"rep{self.index}"


def plan_repeats(sources: Sequence[SlideSource], languages: Sequence[str], repeats: int) -> list[RepeatPlan]:
    """``repeats`` runs per label x language cell, in measurement order (label, language, repeat); ``rep<i>`` is 1-based."""
    plans: list[RepeatPlan] = []
    for source in sorted(sources, key=lambda item: item.label):
        for language in languages:
            for repeat in range(1, repeats + 1):
                plans.append(RepeatPlan(len(plans) + 1, source.label, language, repeat, source))
    return plans


# ------------------------------------------------------------------------------------------------ the per-repeat store
def prepare_store(systems_dir: Path, plan: RepeatPlan) -> Path:
    """Create ``systems/p4_store/rep<i>/`` with a copy of the slide's extraction and inference directories (D-45, D-52).

    The store is new for every repeat (an existing one is refused, never reused: a reused store would answer from its cache)
    and is retained afterwards. Only ``processed/`` is filled; ``jobs/``, ``assistant/`` and the audit database are created
    empty by the application itself.
    """
    store = Path(systems_dir).resolve() / "p4_store" / plan.store_name
    if store.exists():
        raise UsageProblem("a P4 store of this run already exists; use a new --run")
    source = plan.source
    slide_dir = store / "processed" / source.slide_id
    shutil.copytree(source.extraction_dir, slide_dir / source.extraction_id)
    shutil.copytree(source.inference_dir, slide_dir / "inference" / source.inference_id)
    return store


def repeat_settings(store: Path, args: argparse.Namespace, overrides: Mapping[str, Any] | None = None) -> Any:
    """``Settings`` of one repeat: every directory explicit and absolute, the writable stores inside ``store`` (D-52)."""
    return vr.inprocess_settings(
        data_dir=args.data_dir, store_dir=store, weights_dir=args.weights_dir, models_dir=args.models_dir,
        indexes_dir=args.indexes_dir, knowledge_dir=args.knowledge_dir, **dict(overrides or {}),
    )


# ------------------------------------------------------------------------------------------------ stage timing sources
class StageTracker:
    """First-seen times of the stages of one polled job; a stage lasts until the next stage is first seen."""

    def __init__(self, clock: Callable[[], float] = time.perf_counter) -> None:
        self._clock = clock
        self.started = clock()
        self.finished: float | None = None
        self.events: list[tuple[str, float]] = []

    def observe(self, stage: str | None, status: str | None) -> None:
        now = self._clock()
        if stage and stage not in TERMINAL and (not self.events or self.events[-1][0] != stage):
            self.events.append((stage, now))
        if status in TERMINAL and self.finished is None:
            self.finished = now

    @property
    def total_ms(self) -> float | None:
        return None if self.finished is None else round((self.finished - self.started) * 1000, 1)

    def durations_ms(self) -> dict[str, float]:
        """``{stage: ms}`` for the stages that were seen; the last one lasts until the job was seen terminal."""
        durations: dict[str, float] = {}
        end = self.finished if self.finished is not None else self._clock()
        for position, (stage, seen) in enumerate(self.events):
            following = self.events[position + 1][1] if position + 1 < len(self.events) else end
            durations[stage] = round((following - seen) * 1000, 1)
        return durations


def stage_table(durations: Mapping[str, float], expected: Sequence[str]) -> dict[str, float | str]:
    """Every expected stage with its polled duration, or ``"not instrumented"`` when the polling never saw it (sub-poll stage)."""
    table: dict[str, float | str] = {stage: durations.get(stage, NOT_INSTRUMENTED) for stage in expected}
    table.update({stage: ms for stage, ms in durations.items() if stage not in table})
    return table


def numeric_block(source: Mapping[str, Any] | None, keys: Sequence[str]) -> dict[str, float | str]:
    """``{key: ms}`` for the keys a source holds as numbers; a missing source or key is ``"not instrumented"``."""
    block: dict[str, float | str] = {}
    for key in keys:
        value = source.get(key) if isinstance(source, Mapping) else None
        block[key] = round(float(value), 3) if isinstance(value, (int, float)) and not isinstance(value, bool) else NOT_INSTRUMENTED
    return block


def read_audit_latency(audit_db: Path) -> dict[str, Any] | None:
    """``latency_json`` of the newest finished insight request of the repeat's own audit database (read-only)."""
    if not Path(audit_db).is_file():
        return None
    try:
        connection = sqlite3.connect(f"file:{Path(audit_db).as_posix()}?mode=ro", uri=True, timeout=2.0)
    except sqlite3.Error:
        return None
    try:
        row = connection.execute(
            "SELECT latency_json FROM generation_requests WHERE latency_json IS NOT NULL AND kind = 'insight' "
            "ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
        if row is None:  # a store whose requests carry another kind label: take the newest request that has a latency
            row = connection.execute(
                "SELECT latency_json FROM generation_requests WHERE latency_json IS NOT NULL ORDER BY created_at DESC LIMIT 1"
            ).fetchone()
    except sqlite3.Error:
        return None
    finally:
        connection.close()
    try:
        data = json.loads(row[0]) if row else None
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def read_evidence_timings(processed_dir: Path, slide_id: str) -> dict[str, Any] | None:
    """``timings_ms`` of the summary evidence pack in the repeat's answer cache (none when no pack carries timings)."""
    from wsi_ai.workers.answer_cache import EVIDENCE_FILENAME, answer_cache_root

    root = answer_cache_root(processed_dir, slide_id)
    for path in sorted(root.glob(f"*/{EVIDENCE_FILENAME}")) if root.is_dir() else ():
        try:
            packs = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for pack in packs if isinstance(packs, list) else ():
            timings = pack.get("timings_ms") if isinstance(pack, dict) else None
            if isinstance(timings, dict):
                return timings
    return None


def read_render_json(processed_dir: Path, slide_id: str, report_id: str) -> dict[str, Any] | None:
    """The ``render.json`` the report job published (``render/1.0``), or ``None``."""
    from wsi_ai.reporting.paths import render_json_path

    try:
        data = json.loads(render_json_path(processed_dir, slide_id, report_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


# ------------------------------------------------------------------------------------------------ one repeat
class RepeatFailed(RuntimeError):
    """A job of one repeat ended failed or did not finish in time; carries the public error code."""

    def __init__(self, stage: str, code: str) -> None:
        super().__init__(f"{stage}:{code}")
        self.stage = stage
        self.code = code


def _poll(
    client: Any, url: str, first: Mapping[str, Any], tracker: StageTracker, *, poll_s: float, max_wait_s: float
) -> dict[str, Any]:
    """Poll ``url`` until the job is terminal, feeding ``tracker``; ``first`` is the POST answer (a first observation)."""
    body: dict[str, Any] = dict(first)
    tracker.observe(body.get("stage"), body.get("status"))
    deadline = time.monotonic() + max_wait_s
    while body.get("status") not in TERMINAL:
        if time.monotonic() > deadline:
            raise RepeatFailed("timeout", "poll_timeout")
        time.sleep(poll_s)
        body = dict(client.get(url).json())
        tracker.observe(body.get("stage"), body.get("status"))
    return body


def _error_code(body: Mapping[str, Any]) -> str:
    error = body.get("error")
    return str(body.get("error_code") or (error.get("code") if isinstance(error, Mapping) else None) or "failed")


def drive_repeat(
    client: Any, plan: RepeatPlan, settings: Any, *, poll_s: float = POLL_S, max_wait_s: float = 1800.0
) -> dict[str, Any]:
    """One insight then one report through the API, with the stage timings of the four sources (D-45 P4)."""
    inference_id, slide_id = plan.source.inference_id, plan.source.slide_id
    started = time.perf_counter()

    insight_post = client.post(f"/api/inference/{inference_id}/insight", json={"language": plan.language})
    if insight_post.status_code not in (200, 202):
        raise RepeatFailed("insight", f"http_{insight_post.status_code}")
    first = insight_post.json()
    insight_tracker = StageTracker()
    insight = _poll(client, f"/api/insights/{first['insight_id']}", first, insight_tracker, poll_s=poll_s, max_wait_s=max_wait_s)
    if insight.get("status") != "completed":
        raise RepeatFailed("insight", _error_code(insight))
    insight_ms = insight_tracker.total_ms

    report_post = client.post(
        f"/api/inference/{inference_id}/reports", json={"language": plan.language, "insight_id": first["insight_id"]}
    )
    if report_post.status_code not in (200, 202):
        raise RepeatFailed("report", f"http_{report_post.status_code}")
    first_report = report_post.json()
    report_tracker = StageTracker()
    report = _poll(client, f"/api/reports/{first_report['report_id']}", first_report, report_tracker, poll_s=poll_s, max_wait_s=max_wait_s)
    if report.get("status") != "completed":
        raise RepeatFailed("report", _error_code(report))
    e2e_ms = round((time.perf_counter() - started) * 1000, 1)

    processed = settings.resolved_processed_dir
    audit = numeric_block(read_audit_latency(settings.resolved_audit_db), AUDIT_LATENCY_KEYS)
    evidence = numeric_block(read_evidence_timings(processed, slide_id), EVIDENCE_TIMING_KEYS)
    render_json = read_render_json(processed, slide_id, str(first_report["report_id"]))
    render = numeric_block(render_json, RENDER_TIMING_KEYS)
    sections = {
        "insight_stage_ms": stage_table(insight_tracker.durations_ms(), INSIGHT_STAGES),
        "audit_latency_ms": audit,
        "evidence_timings_ms": evidence,
        "report_stage_ms": stage_table(report_tracker.durations_ms(), REPORT_STAGES),
        "render_ms": render,
    }
    missing = sorted(
        f"{section}.{name}" for section, table in sections.items() for name, value in table.items() if value == NOT_INSTRUMENTED
    )
    return {
        "repeat": plan.index,
        "label": plan.label,
        "language": plan.language,
        "cell_repeat": plan.repeat,
        "status": "completed",
        "store": plan.store_name,
        "e2e_ms": e2e_ms,
        "insight_ms": insight_ms,
        "report_ms": report_tracker.total_ms,
        **sections,
        "report": {
            key: report.get(key) for key in ("pages", "pdf_bytes") if report.get(key) is not None
        } | {"peak_rss_mb": (render_json or {}).get("peak_rss_mb")},
        "not_instrumented": missing,
    }


def failed_repeat(plan: RepeatPlan, exc: RepeatFailed) -> dict[str, Any]:
    """The honest record of a repeat that did not finish: no timing, the stage and the public code."""
    return {
        "repeat": plan.index, "label": plan.label, "language": plan.language, "cell_repeat": plan.repeat,
        "status": "failed", "store": plan.store_name, "failed_at": exc.stage, "error_code": exc.code,
        "e2e_ms": None, "insight_ms": None, "report_ms": None, "not_instrumented": [],
    }


def run_repeat(
    plan: RepeatPlan, systems_dir: Path, args: argparse.Namespace, overrides: Mapping[str, Any] | None = None
) -> tuple[dict[str, Any], Any]:
    """Prepare the store, start a fresh application over it and measure one repeat; returns ``(row, settings)``."""
    store = prepare_store(systems_dir, plan)
    settings = repeat_settings(store, args, overrides)
    try:
        with TestClient(create_app(settings)) as client:
            row = drive_repeat(client, plan, settings, poll_s=args.poll_s, max_wait_s=args.max_wait_s)
    except RepeatFailed as exc:
        row = failed_repeat(plan, exc)
    return row, settings


# ------------------------------------------------------------------------------------------------ the scenario
def build_record(
    rows: Sequence[Mapping[str, Any]], *, run_id: str, honesty_level: str, options: Mapping[str, Any],
    sampler: Any, commit: str, proc_root: str = "/proc", gpu: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """The ``systems-benchmark/1.0`` record of P4: ``e2e_ms`` as the primary metric, insight and report as further ones."""
    summary = rs.summarize([row.get("e2e_ms") for row in rows])
    summary["metric"] = "e2e_ms"
    summary["by_metric"] = {
        name: rs.summarize([row.get(name) for row in rows]) for name in ("e2e_ms", "insight_ms", "report_ms")
    }
    extra: dict[str, Any] = {"resource_trace_rows": sampler.rows_written, "gpu_sampler_available": sampler.gpu_available}
    failed = sum(1 for row in rows if row.get("status") != "completed")
    if failed:
        extra["failed_repeats"] = failed
    if sampler.abort_event.is_set():
        extra["status"] = "aborted"
        extra["abort_reason"] = sampler.abort_reason
    return rs.build_systems_record(
        scenario=SCENARIO, run_id=run_id, commit=commit, measured_at=rs.utc_now(),
        host=rs.host_block(proc_root=proc_root, gpu=gpu), background=rs.background_block(sampler.start_snapshot),
        ollama={"version": None, "models": []}, options=options, repeats=rows, summary=summary,
        honesty_level=honesty_level, **extra,
    )


def write_file(path: Path, record: Mapping[str, Any]) -> Path:
    """``report_e2e.json``: ``{schema, scenarios: {p4: record}}`` through the privacy gate."""
    return rs.write_systems_json(path, {"schema": FILE_SCHEMA, "scenarios": {SCENARIO: dict(record)}})


def run_p4(
    systems_dir: Path, sources: Sequence[SlideSource], args: argparse.Namespace, *, run_id: str,
    overrides: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Run every repeat under the ``eval_systems`` lease and the 200 ms sampler; write ``report_e2e.json``."""
    from wsi_ai.runtime import paths

    plans = plan_repeats(sources, args.languages, args.repeats)
    systems_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    settings: Any = None
    with rs.eval_systems_lease(args.gpu_lock, timeout_s=args.lease_wait_s):
        sampler = rs.ResourceSampler(
            systems_dir / "resource_trace_p4.csv", interval_ms=args.interval_ms, proc_root=args.proc_root, nvidia_smi=args.nvidia_smi,
        )
        with sampler:
            for plan in plans:
                row, settings = run_repeat(plan, systems_dir, args, overrides)
                rows.append(row)
    fake = bool(settings is not None and settings.allow_fake_llm)
    options = {
        "labels": sorted({source.label for source in sources}),
        "languages": list(args.languages),
        "repeats_per_cell": args.repeats,
        "poll_s": args.poll_s,
        "stage_resolution_ms": int(args.poll_s * 1000),
        "stage_sources": ["job_poll", "audit_latency_json", "evidence_pack_timings_ms", "render_json"],
        "llm_provider": getattr(settings, "llm_provider", None),
        "llm_model": getattr(settings, "llm_model", None),
        "store_per_repeat": True,
        "cold_answer_each_repeat": True,
    }
    record = build_record(
        rows, run_id=run_id, honesty_level=HONESTY_SYNTHETIC if fake else HONESTY_REAL, options=options, sampler=sampler,
        commit=rs.git_commit(paths.repo_root()), proc_root=args.proc_root, gpu=None if fake else rs.query_gpu_info(),
    )
    write_file(systems_dir / "report_e2e.json", record)
    return record


# ------------------------------------------------------------------------------------------------ command line
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="report_e2e.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", required=True, help="run id: output goes to experiments/runs/<run>/systems/")
    ap.add_argument("--slide-id", dest="slide_ids", action="append", default=[], metavar="ID",
                    help="a development slide (one per label) or the CMU-1 slide with --cmu1 (repeatable)")
    ap.add_argument("--inference-id", dest="inference_ids", action="append", default=[], metavar="ID",
                    help="choose among several inferences of a slide (repeatable)")
    ap.add_argument("--processed-dir", type=Path, default=None,
                    help="real processed directory the slides' extraction and inference are copied from (read-only)")
    ap.add_argument("--data-dir", required=True, type=Path, help="real raw slide directory (read-only)")
    ap.add_argument("--weights-dir", required=True, type=Path, help="real encoder weights directory (read-only)")
    ap.add_argument("--models-dir", required=True, type=Path, help="real model registry (read-only)")
    ap.add_argument("--indexes-dir", type=Path, default=None, help="real RAG indexes directory (read-only)")
    ap.add_argument("--knowledge-dir", type=Path, default=None, help="real knowledge directory (read-only)")
    ap.add_argument("--label-csv", type=Path, default=None, help="label CSV: refuses a test-split slide")
    ap.add_argument("--cmu1", action="store_true", help="the slides are CMU-1 (not in the label CSV)")
    ap.add_argument("--repeats", type=int, default=DEFAULT_REPEATS, help="repeats per label x language cell")
    ap.add_argument("--languages", nargs="+", choices=LANGUAGES, default=list(LANGUAGES))
    ap.add_argument("--gpu-lock", type=Path, default=None, help="lease path (default: the production gpu_lock_path())")
    ap.add_argument("--lease-wait-s", type=float, default=0.0)
    ap.add_argument("--poll-s", type=float, default=POLL_S)
    ap.add_argument("--max-wait-s", type=float, default=1800.0, help="per job: a repeat that does not finish is recorded failed")
    ap.add_argument("--interval-ms", type=int, default=rs.DEFAULT_INTERVAL_MS)
    # test seams: a fake /proc root and a fake nvidia-smi executable
    ap.add_argument("--proc-root", default="/proc", help=argparse.SUPPRESS)
    ap.add_argument("--nvidia-smi", default="nvidia-smi", help=argparse.SUPPRESS)
    return ap


def _error(code: str, reason: str) -> str:
    return json.dumps({"error": {"code": code, "reason": reason}}) + "\n"


def resolve_systems_dir(run: str) -> Path:
    from wsi_ai.runtime import paths

    if not paths.RUN_ID_PATTERN.match(run):
        raise UsageProblem("--run is not a valid run id")
    return paths.assert_run_dir_allowed(paths.experiments_runs_dir() / run / "systems")


def main(argv: Sequence[str] | None = None, *, overrides: Mapping[str, Any] | None = None) -> int:
    """``overrides`` are extra ``Settings`` values for the in-process app (the smoke tests pass the Phase 14/15 test mode)."""
    args = build_parser().parse_args(argv)
    try:
        from wsi_ai.runtime import paths

        if args.repeats < 1:
            raise UsageProblem("--repeats must be at least 1")
        systems_dir = resolve_systems_dir(args.run)
        processed = Path(args.processed_dir) if args.processed_dir is not None else paths.processed_dir()
        sources = [find_source(processed, slide_id, args.inference_ids) for slide_id in args.slide_ids]
        check_slides(sources, args.label_csv, cmu1=args.cmu1)
        if len({source.label for source in sources}) != len(sources):
            raise UsageProblem("give one --slide-id per label")
        record = run_p4(systems_dir, sources, args, run_id=args.run, overrides=overrides)
    except UsageProblem as exc:
        sys.stdout.write(_error("usage", str(exc)))
        return 2
    except Exception as exc:
        code = str(getattr(exc, "error_code", "") or "")
        if code == "gpu_busy":
            sys.stdout.write(_error(code, type(exc).__name__))
            return 4
        if isinstance(exc, (rs.PrivacyRefusal, vr.IsolationError)):
            sys.stdout.write(_error("refused", type(exc).__name__))
            return 2
        raise
    sys.stdout.write(
        json.dumps({
            "scenario": SCENARIO, "honesty_level": record["honesty_level"], "n": record["summary"]["n"],
            "failed_repeats": record.get("failed_repeats", 0), "file": "report_e2e.json",
        }) + "\n"
    )
    return 1 if record.get("failed_repeats") else 0


if __name__ == "__main__":
    raise SystemExit(main())
