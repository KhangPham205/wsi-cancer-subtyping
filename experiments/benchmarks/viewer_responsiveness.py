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
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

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


# ------------------------------------------------------------------------------------------------ command line
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", required=True, type=Path)
    ap.add_argument("--manifest", required=True, type=Path)
    ap.add_argument("--weights-dir", required=True, type=Path)
    ap.add_argument("--tiles", type=int, default=100, help="idle-phase sample size")
    ap.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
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
    ap.add_argument("--label-csv", type=Path, default=None, help="label CSV: refuses a test-split slide (LLM loads)")
    ap.add_argument("--cmu1", action="store_true", help="the slide is the CMU-1 benchmark slide (not in the label CSV)")
    ap.add_argument("--gpu-lock", type=Path, default=None, help="lease path (default: the production gpu_lock_path())")
    ap.add_argument("--lease-wait-s", type=float, default=0.0)
    return ap


def _stage_dirs(args: argparse.Namespace, store: Path, slide_id: str) -> None:
    """Copy the manifest (and the inference directory) into the temporary processed directory."""
    shutil.copytree(args.manifest, store / "processed" / slide_id / args.manifest.name)


def settings_for_args(args: argparse.Namespace, store: Path, options: Mapping[str, Any]) -> Settings:
    """The in-process ``Settings`` of one parsed command line: every directory explicit and absolute (D-52)."""
    return inprocess_settings(
        data_dir=args.data_dir, store_dir=store, weights_dir=args.weights_dir, models_dir=args.models_dir,
        indexes_dir=args.indexes_dir, knowledge_dir=args.knowledge_dir, llm_options=options,
    )


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        options = parse_llm_options(args.llm_options)
    except UsageProblem as exc:
        sys.stdout.write(json.dumps({"error": {"code": "usage", "reason": str(exc)}}) + "\n")
        return 2
    if args.load != DEFAULT_LOAD:
        sys.stdout.write(json.dumps({"error": {"code": "usage", "reason": "LLM loads are added by the next step"}}) + "\n")
        return 2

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


if __name__ == "__main__":
    raise SystemExit(main())
