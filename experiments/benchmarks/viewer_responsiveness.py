"""Measure Deep Zoom tile latency with and without a running AI worker job.

Copies a real Phase 2 manifest into a temporary processed directory (so the
feature extraction is cold and the application's cache is untouched), starts
the backend in-process with the job dispatcher enabled, and samples tile
latency for distinct, uncached tiles before and during the extraction job.

``--load`` chooses the background load (Phase 17, D-46): ``feature_extraction`` (the default, the Phase 3
behaviour with its arguments, report keys and default output unchanged), ``llm_report``, ``llm_qa`` and
``extraction+llm``.

Every load builds ``Settings`` with each data directory explicit and absolute (D-52): the processed, jobs, assistant and
audit stores live in a temporary store (the existing temporary directory for the default load, ``<run>/systems/p5_store/``
for the others) and the models, encoder weights, indexes and knowledge directories are the real ones, read-only. The
CWD-relative defaults of ``Settings`` are never used, so the in-process application can never write a production store.

A tile that does not answer 200 is counted (``failed_tiles`` with its status codes), never asserted: the gate of the
benchmark is 0 failed tiles.

Example::

    python experiments/benchmarks/viewer_responsiveness.py --data-dir data/raw \\
        --manifest data/processed/<slide_id>/<extraction_id> --weights-dir data/models/encoders
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import statistics
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:  # the sibling modules of experiments/benchmarks are imported by name (llm_latency.py does the same)
    sys.path.insert(0, str(HERE))

import resource_sampler as rs
from app.core.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient

DEFAULT_LOAD = "feature_extraction"
LOADS = (DEFAULT_LOAD, "llm_report", "llm_qa", "extraction+llm")
DEFAULT_OUTPUT = Path("perf_results/phase3_viewer_responsiveness.json")
#: The top-level keys of the Phase 3 report, kept for the default load (D-46).
DEFAULT_REPORT_KEYS = (
    "slide_id", "deep_zoom_level", "dzi_bytes", "tile_latency_idle", "tile_latency_during_feature_extraction",
    "busy_sampling", "job_status", "job_runtime", "measured_at",
)
TILE_SIZE = 254


# ------------------------------------------------------------------------------------------------ tile sampling
def _latency_block(lat: list[float]) -> dict[str, Any]:
    """``n`` and the percentiles of the answered tiles; no answered tile gives ``None`` (never a crash)."""
    lat = sorted(lat)
    if not lat:
        return {"n": 0, "p50_ms": None, "p95_ms": None, "max_ms": None}
    return {"n": len(lat), "p50_ms": round(statistics.median(lat), 2),
            "p95_ms": round(lat[int(0.95 * (len(lat) - 1))], 2), "max_ms": round(lat[-1], 2)}


def sample_requests(
    client: Any,
    sid: str,
    requests: Iterable[tuple[int, int, int]],
    until: Callable[[], bool] | None = None,
    seen: set[tuple[int, int, int]] | None = None,
) -> dict[str, Any]:
    """Request ``(level, col, row)`` tiles; with ``until``, keep going until it returns True.

    A non-200 answer (or a raised error) is counted in ``failed_tiles`` with its status code and is not part of the
    latency percentiles (D-46). With ``seen`` the block also carries ``tile_reuse_count``: how many requests asked for a
    tile that was already requested in this run.
    """
    lat: list[float] = []
    failed: Counter[str] = Counter()
    reused = 0
    for level, col, row in requests:
        if until is not None and until():
            break
        if seen is not None:
            key = (level, col, row)
            if key in seen:
                reused += 1
            else:
                seen.add(key)
        t0 = time.perf_counter()
        try:
            r = client.get(f"/api/slides/{sid}/slide_files/{level}/{col}_{row}.jpeg")
            code = int(r.status_code)
        except Exception:  # noqa: BLE001 - a crashing tile is a failed tile, not a crashed benchmark
            code = -1
        elapsed = (time.perf_counter() - t0) * 1000
        if code == 200:
            lat.append(elapsed)
        else:
            failed["exception" if code == -1 else str(code)] += 1
    block = _latency_block(lat)
    block["failed_tiles"] = {"count": sum(failed.values()), "status_codes": dict(sorted(failed.items()))}
    if seen is not None:
        block["tile_reuse_count"] = reused
    return block


def sample_tiles(client, sid, level, coords, until=None):
    """Request distinct tiles of one level; with ``until``, keep going until it returns True."""
    return sample_requests(client, sid, ((level, col, row) for col, row in coords), until)


def tile_grid(width: int, height: int, max_level: int, level: int) -> tuple[int, int]:
    """Columns and rows of the tile grid of one Deep Zoom level."""
    scale = 2 ** (max_level - level)
    return math.ceil(width / scale / TILE_SIZE), math.ceil(height / scale / TILE_SIZE)


def level_coords(width: int, height: int, max_level: int, level: int) -> list[tuple[int, int]]:
    cols, rows = tile_grid(width, height, max_level, level)
    return [(c, r) for r in range(rows) for c in range(cols)]


# ------------------------------------------------------------------------------------------------ settings (D-52)
class IsolationError(ValueError):
    """A store directory of the in-process app lies outside the temporary store (T-17-36-01)."""


def _inside(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def inprocess_settings(
    *,
    data_dir: Path,
    store_dir: Path,
    weights_dir: Path,
    models_dir: Path | None = None,
    indexes_dir: Path | None = None,
    knowledge_dir: Path | None = None,
    llm_options: Mapping[str, Any] | None = None,
    **overrides: Any,
) -> Settings:
    """``Settings`` for the in-process app with every directory explicit and absolute (D-52, T-17-36-01).

    The writable stores (``processed_dir``, ``jobs_dir``, ``assistant_dir``, ``audit_db`` and the GPU lock) are placed under
    ``store_dir``; the models, encoder weights, indexes and knowledge directories are the given real directories (read-only
    for the app). ``models_dir`` defaults to an empty ``<store>/models`` (the Phase 3 behaviour of the default load).
    ``llm_options`` maps onto the ``llm_*`` settings (for example ``num_thread`` for P9). Nothing relative is passed.
    """
    from wsi_ai.runtime import paths

    store = Path(store_dir).resolve()
    assistant = store / "assistant"
    settings_kwargs: dict[str, Any] = {
        "data_dir": Path(data_dir).resolve(),
        "processed_dir": store / "processed",
        "jobs_dir": store / "jobs",
        "assistant_dir": assistant,
        "audit_db": assistant / "audit.sqlite3",
        "gpu_lock_path": store / "jobs" / "gpu.lock",
        "models_dir": Path(models_dir).resolve() if models_dir is not None else store / "models",
        "encoder_weights_dir": Path(weights_dir).resolve(),
        "indexes_dir": Path(indexes_dir).resolve() if indexes_dir is not None else paths.rag_indexes_dir().resolve(),
        "knowledge_dir": Path(knowledge_dir).resolve() if knowledge_dir is not None else paths.knowledge_dir().resolve(),
        "ai_worker_enabled": True,
        "openslide_cache_bytes": 0,
    }
    settings_kwargs.update(llm_settings(llm_options or {}))
    settings_kwargs.update(overrides)
    settings = Settings(**settings_kwargs)
    for name, value in (
        ("processed_dir", settings.resolved_processed_dir), ("jobs_dir", settings.resolved_jobs_dir),
        ("assistant_dir", settings.resolved_assistant_dir), ("audit_db", settings.resolved_audit_db),
        ("gpu_lock_path", settings.resolved_gpu_lock_path),
    ):
        if not _inside(Path(value), store):
            raise IsolationError(f"{name} must lie inside the temporary store")
    return settings


#: ``--llm-options`` keys and the ``Settings`` field and type each one sets (P9 uses ``num_thread``).
LLM_OPTION_FIELDS: dict[str, tuple[str, Callable[[str], Any]]] = {
    "num_thread": ("llm_num_thread", int),
    "num_ctx": ("llm_num_ctx", int),
    "keep_alive": ("llm_keep_alive", str),
}


class UsageProblem(ValueError):
    """A missing or refused input; the run exits 2 before anything is measured."""


def parse_llm_options(pairs: Sequence[str]) -> dict[str, Any]:
    """``["num_thread=8"]`` to ``{"num_thread": 8}``; an unknown key or a bad value is a usage problem."""
    options: dict[str, Any] = {}
    for pair in pairs:
        key, separator, raw = pair.partition("=")
        if not separator or key not in LLM_OPTION_FIELDS:
            raise UsageProblem("--llm-options takes key=value pairs with a key of " + ", ".join(sorted(LLM_OPTION_FIELDS)))
        try:
            options[key] = LLM_OPTION_FIELDS[key][1](raw)
        except ValueError:
            raise UsageProblem(f"--llm-options {key} needs a valid value") from None
    if "num_thread" in options and not 1 <= options["num_thread"] <= 16:
        raise UsageProblem("--llm-options num_thread must be 1-16")
    return options


def llm_settings(options: Mapping[str, Any]) -> dict[str, Any]:
    """The ``Settings`` keyword arguments of the parsed ``--llm-options``."""
    return {LLM_OPTION_FIELDS[key][0]: value for key, value in options.items()}


# ------------------------------------------------------------------------------------------------ the default load
def run_default_load(client: Any, slide_id: str, extraction_id: str, *, tiles: int, poll_s: float = 0.05) -> dict[str, Any]:
    """The Phase 3 measurement: idle tiles, then tiles while the feature extraction job runs."""
    dzi = client.get(f"/api/slides/{slide_id}/slide.dzi").text
    meta = client.get(f"/api/slides/{slide_id}").json()
    max_level = math.ceil(math.log2(max(meta["width"], meta["height"])))
    level = max_level - 1  # half resolution: real decoding work per tile
    coords = level_coords(meta["width"], meta["height"], max_level, level)
    idle_coords, busy_coords = coords[:tiles], coords[tiles:]

    idle = sample_tiles(client, slide_id, level, idle_coords)
    job = client.post(f"/api/slides/{slide_id}/features/extract", json={"extraction_id": extraction_id}).json()["job"]
    job_url = f"/api/jobs/{job['job_id']}"
    while True:
        state = client.get(job_url).json()
        if state["stage"] == "feature_extraction" or state["status"] in ("completed", "failed"):
            break
        time.sleep(poll_s)

    def done() -> bool:
        return client.get(job_url).json()["status"] in ("completed", "failed")

    busy = sample_tiles(client, slide_id, level, busy_coords, until=done)
    while not done():
        time.sleep(0.25 if poll_s else 0)
    final = client.get(job_url).json()
    return {
        "slide_id": slide_id, "deep_zoom_level": level, "dzi_bytes": len(dzi),
        "tile_latency_idle": idle, "tile_latency_during_feature_extraction": busy,
        "busy_sampling": "distinct tiles requested continuously from job start until job completion",
        "job_status": final["status"], "job_runtime": (final.get("result") or {}).get("runtime"),
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


# ------------------------------------------------------------------------------------------------ LLM loads (D-46)
TERMINAL_STATUSES = ("completed", "failed")
#: The stages of a Phase 14 insight / follow-up job in order; the busy phase starts at ``generating`` (or later).
LLM_STAGES = ("queued", "starting", "retrieving", "loading_model", "generating", "validating", "persisting")
LLM_TRIGGER = "generating"
#: Stages that may start the busy phase of an LLM job. The Phase 13 pipeline emits ``generating`` only after ``chat()`` returned,
#: so the decode itself runs inside ``loading_model``: ``--trigger-stage loading_model`` samples while the model loads and decodes.
LLM_TRIGGER_STAGES = (LLM_TRIGGER, "loading_model")
EXTRACTION_TRIGGER = "feature_extraction"
#: ``--load`` value to the jobs it submits, in submission order.
LOAD_JOBS: dict[str, tuple[str, ...]] = {
    "llm_report": ("llm_report",),
    "llm_qa": ("llm_qa",),
    "extraction+llm": ("feature_extraction", "llm_report"),
}
HONESTY_REAL = "REAL-VERIFIED"
HONESTY_SYNTHETIC = "SYNTHETIC-TESTED"
REPORT_SCHEMA = "viewer-load/1.0"


class LoadSubmitError(RuntimeError):
    """The application refused a background job (HTTP status only; no body text reaches a message)."""


class LoadJob:
    """One background job being polled: its status URL, trigger stage and whether the trigger was reached."""

    def __init__(self, kind: str, url: str, llm_trigger: str = LLM_TRIGGER) -> None:
        self.kind = kind
        self.url = url
        self.trigger = EXTRACTION_TRIGGER if kind == "feature_extraction" else llm_trigger
        self.stage: str | None = None
        self.status: str | None = None
        self.reached = False

    @property
    def terminal(self) -> bool:
        return self.status in TERMINAL_STATUSES

    def poll(self, client: Any) -> None:
        body = client.get(self.url).json()
        self.stage, self.status = body.get("stage"), body.get("status")
        if self.kind == "feature_extraction":
            seen_trigger = self.stage == EXTRACTION_TRIGGER
        else:
            seen_trigger = self.stage in LLM_STAGES and LLM_STAGES.index(self.stage) >= LLM_STAGES.index(self.trigger)
        if seen_trigger or self.status == "completed":
            self.reached = True  # a job that completed ran through its trigger even when the poll missed it

    def summary(self) -> dict[str, Any]:
        return {"kind": self.kind, "status": self.status, "trigger_stage": self.trigger, "trigger_reached": self.reached}


def _submit(
    client: Any, kind: str, *, slide_id: str, inference_id: str | None, extraction_id: str | None, language: str,
    llm_trigger: str = LLM_TRIGGER,
) -> LoadJob:
    """Submit one background job through the application's own endpoints (Phase 14 insight and follow-up routes)."""
    if kind == "feature_extraction":
        if not extraction_id:
            raise UsageProblem("the feature extraction load needs the extraction id of --manifest")
        reply = client.post(f"/api/slides/{slide_id}/features/extract", json={"extraction_id": extraction_id})
        key, route = "job", "/api/jobs/{}"
    elif kind == "llm_report":
        if not inference_id:
            raise UsageProblem("an LLM load needs --inference-dir")
        reply = client.post(f"/api/inference/{inference_id}/insight", json={"language": language})
        key, route = "insight_id", "/api/insights/{}"
    else:
        if not inference_id:
            raise UsageProblem("an LLM load needs --inference-dir")
        questions = client.get(f"/api/assistant/suggested-questions?lang={language}").json()
        if not questions:
            raise LoadSubmitError("no suggested question is available")
        first = questions[0]
        reply = client.post(
            f"/api/inference/{inference_id}/followups",
            json={"question": first["text"], "language": language, "suggested_key": first["key"]},
        )
        key, route = "qa_id", "/api/qa/{}"
    if reply.status_code not in (200, 202):
        raise LoadSubmitError(f"the {kind} job was refused with HTTP {reply.status_code}")
    body = reply.json()
    identifier = body["job"]["job_id"] if key == "job" else body[key]
    return LoadJob(kind, route.format(identifier), llm_trigger)


def busy_requests(width: int, height: int, max_level: int, skip: int) -> Iterator[tuple[int, int, int]]:
    """The tiles of the busy phase: the unused tiles of level max-1, then level max-2, then both levels over again.

    Everything after the first pass over the two levels asks for a tile that was requested before (tile reuse, D-46); the
    caller counts those through ``seen``. The iterator is endless on purpose: the busy phase stops with the job, not with the
    coordinates.
    """
    levels = [level for level in (max_level - 1, max_level - 2) if level >= 0]
    grids = {level: level_coords(width, height, max_level, level) for level in levels}
    for position, level in enumerate(levels):
        for col, row in grids[level][skip:] if position == 0 else grids[level]:
            yield level, col, row
    if not any(grids.values()):
        return
    while True:
        for level in levels:
            for col, row in grids[level]:
                yield level, col, row


def _wait_until(client: Any, jobs: Sequence[LoadJob], *, poll_s: float, max_wait_s: float, stop: Callable[[LoadJob], bool]) -> None:
    """Poll the jobs that are not yet done (``stop``) until all are, or ``max_wait_s`` has passed."""
    deadline = time.monotonic() + max_wait_s
    while True:
        for job in jobs:
            if not stop(job):
                job.poll(client)
        if all(stop(job) for job in jobs) or time.monotonic() > deadline:
            return
        time.sleep(poll_s)


def run_load(
    client: Any,
    load: str,
    *,
    slide_id: str,
    tiles: int,
    inference_id: str | None = None,
    extraction_id: str | None = None,
    language: str = "en",
    poll_s: float = 0.05,
    max_wait_s: float = 3600.0,
    llm_trigger: str = LLM_TRIGGER,
) -> dict[str, Any]:
    """Tile latency idle, then while the load's job(s) run (D-46): the busy phase starts at the first ``generating`` stage.

    The jobs are submitted through the application's own endpoints; sampling begins only when every job reached its trigger
    stage (``generating`` for the LLM jobs, ``feature_extraction`` for the extraction) and runs until all of them are terminal.
    When the coordinates of level max-1 run out the sampler continues over levels max-1 and max-2 and the report says so
    (``tile_reuse`` with ``tile_reuse_count``). A job that ends before its trigger stage leaves ``status: not_measured`` and
    no busy phase. ``llm_trigger`` (``generating`` by default, D-46) may be ``loading_model``: see ``LLM_TRIGGER_STAGES``.
    """
    if load not in LOAD_JOBS:
        raise ValueError(f"run_load handles {', '.join(LOAD_JOBS)}; the default load is run_default_load")
    meta = client.get(f"/api/slides/{slide_id}").json()
    width, height = meta["width"], meta["height"]
    max_level = math.ceil(math.log2(max(width, height)))
    level = max_level - 1  # half resolution: real decoding work per tile
    coords = level_coords(width, height, max_level, level)
    seen: set[tuple[int, int, int]] = set()
    idle = sample_requests(client, slide_id, ((level, col, row) for col, row in coords[:tiles]), seen=seen)

    jobs = [
        _submit(
            client, kind, slide_id=slide_id, inference_id=inference_id, extraction_id=extraction_id, language=language,
            llm_trigger=llm_trigger,
        )
        for kind in LOAD_JOBS[load]
    ]
    _wait_until(client, jobs, poll_s=poll_s, max_wait_s=max_wait_s, stop=lambda job: job.reached or job.terminal)
    measured = all(job.reached for job in jobs)
    if measured:
        def done() -> bool:
            for job in jobs:
                if not job.terminal:
                    job.poll(client)
            return all(job.terminal for job in jobs)

        busy = sample_requests(client, slide_id, busy_requests(width, height, max_level, tiles), until=done, seen=seen)
    else:
        busy = {**_latency_block([]), "failed_tiles": {"count": 0, "status_codes": {}}, "tile_reuse_count": 0}
    _wait_until(client, jobs, poll_s=poll_s, max_wait_s=max_wait_s, stop=lambda job: job.terminal)

    codes: Counter[str] = Counter()
    for block in (idle, busy):
        codes.update(block["failed_tiles"]["status_codes"])
    reuse = idle.get("tile_reuse_count", 0) + busy.get("tile_reuse_count", 0)
    report: dict[str, Any] = {
        "deep_zoom_level": level,
        "tile_latency_idle": idle,
        "tile_latency_busy": busy,
        "busy_sampling": "tiles of levels max-1 and max-2 requested continuously from the first trigger stage until every job is terminal",
        "failed_tiles": {"count": sum(codes.values()), "status_codes": dict(sorted(codes.items()))},
        "tile_reuse": reuse > 0,
        "tile_reuse_count": reuse,
        "jobs": [job.summary() for job in jobs],
        "status": "ok" if measured else "not_measured",
    }
    if not measured:
        report["reason"] = "a job ended before its trigger stage; no busy phase was sampled"
    return report


def check_slide_allowed(slide_id: str, label_csv: Path | None, *, cmu1: bool) -> None:
    """Refuse a test-split slide (T-17-36-03): LLM loads run on development slides or CMU-1 only."""
    from wsi_ai.evaluation.rag_run import EvalError, assert_not_test_slide

    if label_csv is None:
        raise UsageProblem("an LLM load needs --label-csv to check the slide against the test split")
    try:
        assert_not_test_slide(slide_id, label_csv, allow_non_cohort=cmu1)
    except EvalError as exc:
        raise UsageProblem(f"the slide is refused ({getattr(exc, 'code', 'refused')}): development slides or CMU-1 only") from None


def write_load_report(
    systems_dir: Path, load: str, report: Mapping[str, Any], *, honesty_level: str, llm_options: Mapping[str, Any],
    commit: str | None = None,
) -> Path:
    """Write ``systems/tile_latency_<load>.json`` through the privacy gate (no slide, job or internal id is in the report)."""
    payload = {
        "schema": REPORT_SCHEMA,
        "load": load,
        "honesty_level": honesty_level,
        "llm_options": dict(llm_options),
        "commit": commit,
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        **report,
    }
    return rs.write_systems_json(Path(systems_dir) / f"tile_latency_{load}.json", payload)


# ------------------------------------------------------------------------------------------------ command line
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", required=True, type=Path)
    ap.add_argument("--manifest", required=True, type=Path)
    ap.add_argument("--weights-dir", required=True, type=Path)
    ap.add_argument("--tiles", type=int, default=100, help="idle-phase sample size")
    ap.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="report file of the default load (LLM loads write under --run)")
    ap.add_argument("--load", choices=LOADS, default=DEFAULT_LOAD,
                    help="background load while the tiles are sampled (default: feature_extraction, the Phase 3 behaviour)")
    ap.add_argument("--models-dir", type=Path, default=None,
                    help="real model registry, read-only (default: an empty directory in the temporary store)")
    ap.add_argument("--inference-dir", type=Path, default=None,
                    help="completed inference directory <processed>/<slide_id>/inference/<inference_id>, copied like --manifest "
                         "(LLM loads)")
    ap.add_argument("--indexes-dir", type=Path, default=None, help="real RAG indexes directory, read-only")
    ap.add_argument("--knowledge-dir", type=Path, default=None, help="real knowledge directory, read-only")
    ap.add_argument("--run", default=None, help="run id: LLM loads write experiments/runs/<run>/systems/tile_latency_<load>.json")
    ap.add_argument("--llm-options", nargs="*", default=[], metavar="KEY=VALUE",
                    help="LLM runner options for the loads that use the model (num_thread=N for P9)")
    ap.add_argument("--language", choices=("en", "vi"), default="en")
    ap.add_argument("--trigger-stage", choices=LLM_TRIGGER_STAGES, default=LLM_TRIGGER,
                    help="stage at which the busy phase of an LLM job starts (default generating; the pipeline emits it after the "
                         "decode, so loading_model samples while the model loads and decodes)")
    ap.add_argument("--label-csv", type=Path, default=None, help="label CSV: refuses a test-split slide (LLM loads)")
    ap.add_argument("--cmu1", action="store_true", help="the slide is the CMU-1 benchmark slide (not in the label CSV)")
    ap.add_argument("--gpu-lock", type=Path, default=None, help="lease path (default: the production gpu_lock_path())")
    ap.add_argument("--lease-wait-s", type=float, default=0.0)
    return ap


def _stage_dirs(args: argparse.Namespace, store: Path, slide_id: str) -> str | None:
    """Copy the manifest (and the inference directory) into the temporary processed directory; returns the inference id."""
    shutil.copytree(args.manifest, store / "processed" / slide_id / args.manifest.name)
    if args.inference_dir is None:
        return None
    inference_id = args.inference_dir.name
    shutil.copytree(args.inference_dir, store / "processed" / slide_id / "inference" / inference_id)
    return inference_id


def settings_for_args(args: argparse.Namespace, store: Path, options: Mapping[str, Any]) -> Settings:
    """The in-process ``Settings`` of one parsed command line: every directory explicit and absolute (D-52)."""
    return inprocess_settings(
        data_dir=args.data_dir, store_dir=store, weights_dir=args.weights_dir, models_dir=args.models_dir,
        indexes_dir=args.indexes_dir, knowledge_dir=args.knowledge_dir, llm_options=options,
    )


def _error(code: str, reason: str) -> str:
    return json.dumps({"error": {"code": code, "reason": reason}}) + "\n"


def _llm_systems_dir(args: argparse.Namespace) -> Path:
    """``experiments/runs/<run>/systems`` of ``--run`` (checked against the allowed runs directory)."""
    from wsi_ai.runtime import paths

    if not args.run:
        raise UsageProblem("an LLM load needs --run (it writes experiments/runs/<run>/systems/tile_latency_<load>.json)")
    if not paths.RUN_ID_PATTERN.match(args.run):
        raise UsageProblem("--run is not a valid run id")
    return paths.assert_run_dir_allowed(paths.experiments_runs_dir() / args.run / "systems")


def _check_llm_arguments(args: argparse.Namespace, slide_id: str) -> None:
    if args.models_dir is None:
        raise UsageProblem("an LLM load needs --models-dir (the real model registry, read-only)")
    if args.inference_dir is None:
        raise UsageProblem("an LLM load needs --inference-dir")
    if args.inference_dir.parent.parent.name != slide_id:
        raise UsageProblem("--inference-dir does not belong to the slide of --manifest")
    check_slide_allowed(slide_id, args.label_csv, cmu1=args.cmu1)


def _run_default(args: argparse.Namespace, options: Mapping[str, Any]) -> int:
    with tempfile.TemporaryDirectory() as tmp:
        store = Path(tmp)
        slide_id = args.manifest.parent.name
        _stage_dirs(args, store, slide_id)
        settings = settings_for_args(args, store, options)
        with TestClient(create_app(settings)) as c:
            report = run_default_load(c, slide_id, args.manifest.name, tiles=args.tiles)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2))
    print(json.dumps({k: v for k, v in report.items() if k != "job_runtime"}, indent=2))
    return 0


def _run_llm(args: argparse.Namespace, options: Mapping[str, Any]) -> int:
    slide_id = args.manifest.parent.name
    _check_llm_arguments(args, slide_id)
    systems_dir = _llm_systems_dir(args)
    store = systems_dir / "p5_store" / args.load
    if store.exists():
        raise UsageProblem("the temporary store of this load already exists in the run; use a new --run")
    store.mkdir(parents=True)
    inference_id = _stage_dirs(args, store, slide_id)
    settings = settings_for_args(args, store, options)
    with rs.eval_systems_lease(args.gpu_lock, timeout_s=args.lease_wait_s), TestClient(create_app(settings)) as client:
        report = run_load(
            client, args.load, slide_id=slide_id, tiles=args.tiles, inference_id=inference_id,
            extraction_id=args.manifest.name, language=args.language, llm_trigger=args.trigger_stage,
        )
    honesty = HONESTY_SYNTHETIC if settings.allow_fake_llm else HONESTY_REAL
    from wsi_ai.runtime import paths

    path = write_load_report(
        systems_dir, args.load, report, honesty_level=honesty, llm_options=options, commit=rs.git_commit(paths.repo_root())
    )
    print(json.dumps({"load": args.load, "status": report["status"], "failed_tiles": report["failed_tiles"]["count"], "file": path.name}))
    return 0 if report["status"] == "ok" and report["failed_tiles"]["count"] == 0 else 1


def main(argv: Sequence[str] | None = None) -> int:
    """Exit codes: 0 ok (and 0 failed tiles for the LLM loads); 1 not measured or failed tiles; 2 usage or refused; 4 GPU busy."""
    args = build_parser().parse_args(argv)
    try:
        options = parse_llm_options(args.llm_options)
        return _run_default(args, options) if args.load == DEFAULT_LOAD else _run_llm(args, options)
    except UsageProblem as exc:
        sys.stdout.write(_error("usage", str(exc)))
        return 2
    except LoadSubmitError as exc:
        sys.stdout.write(_error("load_refused", str(exc)))
        return 1
    except Exception as exc:
        code = str(getattr(exc, "error_code", "") or "")
        if code == "gpu_busy":
            sys.stdout.write(_error(code, type(exc).__name__))
            return 4
        if isinstance(exc, (rs.PrivacyRefusal, IsolationError)):
            sys.stdout.write(_error("refused", type(exc).__name__))
            return 2
        raise


if __name__ == "__main__":
    raise SystemExit(main())
