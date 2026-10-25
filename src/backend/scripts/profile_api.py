"""In-process API latency profiler (Phase 18, D-08 part a; budgets B5 and B11).

Runs ``TestClient(create_app(settings))`` over explicit :class:`app.core.config.Settings`:

* the real, **read-only** ``data``, ``processed``, ``models`` and ``encoder weights`` directories (from the
  ``wsi_ai.runtime.paths`` helpers, never the current directory), or - with ``--synthetic DIR`` - a fixture root
  ``DIR/{raw,processed,models}``;
* a temporary jobs directory, assistant directory and audit database (D-05a), the dispatcher and the AI worker off;
* ``_env_file=None``: no ``.env`` file can switch a test double on.

Every route is timed ``--repeats`` times after one untimed warm-up request.  The B5 routes are the torch-free API reads
(assistant status cached, screening, model card, insight GET, evidence chunk, router-terminal answer) and B11 is
``GET /api/slides``.  A route that the app does not have yet (Phases 14 and 15), a route whose path ids the profiled data
cannot supply, and a route that would write under the processed directory in real mode are rows with
``status_codes: {}`` and a ``reason``; they are never filled with a guess, and they make the B5 summary ``complete:
false`` so ``perf_triage`` does not claim a within-budget figure from partial coverage.

Honesty gate (R-32, D-05): without ``--synthetic`` the run first calls ``active_test_doubles(os.environ)`` and refuses
with exit 1 and ``error_code: test_doubles_active`` when any switch is on, so a fixture-backed run is never labelled
``REAL-VERIFIED``.  ``--synthetic`` output is always ``SYNTHETIC-TESTED``.

Read-only proof (Pitfall 8): the ``create_app`` lifespan creates the data and processed directories and the app can write
caches.  A ``(relpath, size, mtime_ns)`` snapshot of both directories is taken before and after; any change fails the
run (exit 1, ``real_dirs_modified``, the changed relpaths on stderr only) and nothing is written.

Output: ``api-latency/1`` through ``wsi_ai.committed_json.write_committed_json`` (route templates only, never ids).  With
``--cprofile`` one ``.pstats`` file per route goes to ``experiments/runs/<YYYYMMDD-HHMM>_profile_api/`` (git-ignored).

Exit codes: 0 written; 1 refused or failed; 2 usage error.
"""

from __future__ import annotations

import argparse
import cProfile
import json
import os
import re
import shutil
import sys
import tempfile
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent.parent

SCHEMA = "api-latency/1"
DEFAULT_OUT_RELATIVE = Path("experiments") / "benchmarks" / "api_latency_v1.json"
PERCENTILE_METHOD = "sorted(values)[int(q * (n - 1))], as the other Phase 10/17 benchmarks"
TIMING_NOTE = (
    "in-process TestClient: each sample includes the httpx and ASGI layers; one untimed warm-up request per route; "
    "no If-None-Match header is sent"
)
EXIT_OK = 0
EXIT_FAILED = 1
MAX_REPORTED_CHANGES = 20
MAX_SLIDES_PROBED = 200

HONESTY_REAL = "REAL-VERIFIED"
HONESTY_SYNTHETIC = "SYNTHETIC-TESTED"


@dataclass(frozen=True)
class RouteSpec:
    """One profiled route: the path template (recorded as is), the ids it needs and what to send."""

    budget_id: str
    method: str
    template: str
    owner: str
    query: Mapping[str, str] | None = None
    body: Mapping[str, Any] | None = None
    writes_processed: bool = False


#: B5 (six routes) and B11 (one route).  The Phase 14/15 templates follow the 14-CONTEXT and 15-CONTEXT contracts.
ROUTES: tuple[RouteSpec, ...] = (
    RouteSpec("B5", "GET", "/api/assistant/status", "14-03"),
    RouteSpec("B5", "GET", "/api/inference/{inference_id}/screening", "Phase 10", query={"lang": "en"}),
    RouteSpec("B5", "GET", "/api/models/{model_id}/card", "Phase 10"),
    RouteSpec("B5", "GET", "/api/inference/{inference_id}/insight", "14-02/15-03", query={"language": "en"}),
    RouteSpec("B5", "GET", "/api/evidence/{index_id}/chunks/{chunk_id}", "14-02", query={"lang": "en"}),
    RouteSpec("B5", "POST", "/api/inference/{inference_id}/followups", "14-02/15-03",
              body={"question": "What dose of this medicine should I take?", "language": "en"},
              writes_processed=True),
    RouteSpec("B11", "GET", "/api/slides", "n/a"),
)
B5_ROUTE_COUNT = sum(1 for spec in ROUTES if spec.budget_id == "B5")

_PARAM = re.compile(r"{([a-z_]+)}")


# --------------------------------------------------------------------------- read-only snapshot (Pitfall 8)
def snapshot_tree(root: Path) -> dict[str, tuple[int, int] | None]:
    """``relpath -> (size, mtime_ns)`` for every file and directory under *root* (symlinks not followed).

    The key ``"."`` is ``None`` when *root* does not exist, so a directory the app creates is a change too.  Directory
    entries carry ``(0, mtime_ns)``: creating or deleting a file inside one moves its mtime.
    """
    root = Path(root)
    result: dict[str, tuple[int, int] | None] = {}
    if not root.is_dir():
        result["."] = None
        return result
    result["."] = (0, root.lstat().st_mtime_ns)
    for current, dirnames, filenames in os.walk(root, followlinks=False):
        base = Path(current)
        for name in dirnames:
            stat = (base / name).lstat()
            result[(base / name).relative_to(root).as_posix()] = (0, stat.st_mtime_ns)
        for name in filenames:
            try:
                stat = (base / name).lstat()
            except FileNotFoundError:  # vanished while walking: recorded as absent by the diff
                continue
            result[(base / name).relative_to(root).as_posix()] = (stat.st_size, stat.st_mtime_ns)
    return result


def diff_snapshots(
    before: Mapping[str, tuple[int, int] | None], after: Mapping[str, tuple[int, int] | None]
) -> list[str]:
    """Sorted relpaths that were added, removed or changed between two :func:`snapshot_tree` results."""
    return sorted(key for key in set(before) | set(after) if before.get(key) != after.get(key))


# --------------------------------------------------------------------------- statistics
def percentile(values: Sequence[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[int(q * (len(ordered) - 1))]


def _ms(value: float) -> float:
    return round(value, 3)


# --------------------------------------------------------------------------- setup
@dataclass(frozen=True)
class Dirs:
    data: Path
    processed: Path
    models: Path
    encoders: Path


def real_dirs() -> Dirs:
    from wsi_ai.runtime import paths

    return Dirs(paths.raw_data_dir(), paths.processed_dir(), paths.models_dir(), paths.encoder_weights_dir())


def synthetic_dirs(root: Path, scratch: Path) -> Dirs:
    return Dirs(root / "raw", root / "processed", root / "models", scratch / "encoders")


def build_settings(dirs: Dirs, scratch: Path, *, synthetic: bool):
    """Explicit :class:`Settings`: temp jobs, assistant and audit, no worker, no ``.env`` (D-05a, R-32)."""
    from app.core.config import Settings

    jobs, assistant, audit = scratch / "jobs", scratch / "assistant", scratch / "audit" / "audit.sqlite3"
    for directory in (jobs, assistant, audit.parent):
        directory.mkdir(parents=True, exist_ok=True)
    kwargs: dict[str, Any] = {
        "data_dir": dirs.data,
        "processed_dir": dirs.processed,
        "models_dir": dirs.models,
        "encoder_weights_dir": dirs.encoders,
        "jobs_dir": jobs,
        "ai_worker_enabled": False,
        "allow_synthetic_models": synthetic,
        "cors_origins": "*",
    }
    # Phase 14 adds these fields (14-02); older Settings classes simply do not have them.
    if "assistant_dir" in Settings.model_fields:
        kwargs["assistant_dir"] = assistant
    if "audit_db" in Settings.model_fields:
        kwargs["audit_db"] = audit
    return Settings(_env_file=None, **kwargs)


# --------------------------------------------------------------------------- measurement
def discover_ids(client: Any) -> dict[str, str]:
    """Ids for the path templates, found through the API itself (never typed, never written to the output).

    ``slide_id`` and ``model_id`` come from ``GET /api/slides`` and ``GET /api/models``; ``inference_id`` from the first
    slide that has a stored inference result.  ``index_id`` and ``chunk_id`` (evidence route, Phase 14) are not
    discoverable yet: 18-22 extends this function once that route exists.
    """
    ids: dict[str, str] = {}
    slides = client.get("/api/slides")
    slide_list = slides.json() if slides.status_code == 200 else []
    if slide_list:
        ids["slide_id"] = slide_list[0]["slide_id"]
    for entry in slide_list[:MAX_SLIDES_PROBED]:
        status = client.get(f"/api/slides/{entry['slide_id']}/analysis-status")
        if status.status_code != 200:
            continue
        results = status.json().get("inference_results") or []
        if results:
            ids["slide_id"] = entry["slide_id"]
            ids["inference_id"] = results[0]["inference_id"]
            break
    # The model card route is profiled on the deployed model (else the first available model that has a valid card),
    # not on whichever model produced the first inference: the card route answers 409 for a model without a valid card.
    models = client.get("/api/models")
    available = [m for m in (models.json() if models.status_code == 200 else []) if m.get("status") == "available"]
    with_card = [m for m in available if m.get("honesty_level") is not None]
    chosen = next((m for m in available if m.get("deployed")), (with_card or available or [None])[0])
    if chosen is not None:
        ids["model_id"] = chosen["model_id"]
    return ids


def _present(app: Any, spec: RouteSpec) -> bool:
    return spec.method.lower() in app.openapi().get("paths", {}).get(spec.template, {})


def _slug(spec: RouteSpec) -> str:
    return re.sub(r"[^a-z0-9]+", "_", f"{spec.method} {spec.template}".lower()).strip("_")


def _gap_row(spec: RouteSpec, reason: str) -> dict[str, Any]:
    return {
        "route": spec.template, "method": spec.method, "budget_id": spec.budget_id, "n": 0,
        "p50_ms": None, "p95_ms": None, "max_ms": None, "status_codes": {}, "reason": reason,
    }


def measure_routes(
    client: Any, ids: Mapping[str, str], *, repeats: int, cprofile_dir: Path | None, real_mode: bool,
    specs: Sequence[RouteSpec] = ROUTES,
) -> list[dict[str, Any]]:
    """One row per route spec, in order: timed rows, or gap rows with a reason."""
    rows: list[dict[str, Any]] = []
    for spec in specs:
        if not _present(client.app, spec):
            rows.append(_gap_row(spec, f"route absent (owner {spec.owner})"))
            continue
        if real_mode and spec.writes_processed:
            rows.append(_gap_row(spec, "route writes under the processed directory; not profiled on the real read-only "
                                       "dirs (measure it on a synthetic root)"))
            continue
        needed = _PARAM.findall(spec.template)
        missing = [name for name in needed if name not in ids]
        if missing:
            rows.append(_gap_row(spec, "no id available in the profiled data for " + ", ".join(missing)))
            continue
        path = spec.template.format(**{name: ids[name] for name in needed})

        def call(spec: RouteSpec = spec, path: str = path) -> int:
            if spec.body is not None:
                return client.request(spec.method, path, params=spec.query, json=dict(spec.body)).status_code
            return client.request(spec.method, path, params=spec.query).status_code

        call()  # warm-up, not timed
        profile = cProfile.Profile() if cprofile_dir is not None else None
        samples: list[float] = []
        codes: dict[str, int] = {}
        for _ in range(repeats):
            started = time.perf_counter()
            if profile is not None:
                profile.enable()
            code = call()
            if profile is not None:
                profile.disable()
            samples.append((time.perf_counter() - started) * 1000.0)
            codes[str(code)] = codes.get(str(code), 0) + 1
        if profile is not None and cprofile_dir is not None:
            cprofile_dir.mkdir(parents=True, exist_ok=True)
            profile.dump_stats(str(cprofile_dir / f"{_slug(spec)}.pstats"))
        rows.append({
            "route": spec.template, "method": spec.method, "budget_id": spec.budget_id, "n": repeats,
            "p50_ms": _ms(percentile(samples, 0.50)), "p95_ms": _ms(percentile(samples, 0.95)),
            "max_ms": _ms(max(samples)), "status_codes": codes,
        })
    return rows


def summarize(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The pointer-friendly block ``perf_triage`` reads: worst B5 p95, B11 p95 and whether coverage is complete."""
    b5 = [row for row in rows if row["budget_id"] == "B5" and row["p95_ms"] is not None]
    b11 = [row for row in rows if row["budget_id"] == "B11" and row["p95_ms"] is not None]
    b5_block: dict[str, Any] = {
        "n_routes": B5_ROUTE_COUNT, "n_routes_measured": len(b5), "complete": len(b5) == B5_ROUTE_COUNT,
    }
    if b5:
        b5_block["p95_ms_max"] = max(row["p95_ms"] for row in b5)
    b11_block: dict[str, Any] = {"complete": bool(b11)}
    if b11:
        b11_block["p95_ms"] = b11[0]["p95_ms"]
    return {"B5": b5_block, "B11": b11_block}


def build_payload(rows: list[dict[str, Any]], *, repeats: int, synthetic: bool, repo_root: Path) -> dict[str, Any]:
    from wsi_ai.committed_json import git_state

    state = git_state(repo_root)
    return {
        "schema": SCHEMA,
        "schema_version": SCHEMA,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "commit": state.commit,
        "dirty": state.dirty,
        "honesty_level": HONESTY_SYNTHETIC if synthetic else HONESTY_REAL,
        "mode": "synthetic" if synthetic else "real",
        "repeats": repeats,
        "percentile_method": PERCENTILE_METHOD,
        "timing": TIMING_NOTE,
        "rows": rows,
        "summary": summarize(rows),
    }


# --------------------------------------------------------------------------- CLI
def _fail(code: str, **detail: object) -> int:
    print(json.dumps({"error_code": code, **detail}), file=sys.stderr)
    return EXIT_FAILED


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repeats", type=int, default=30, help="timed requests per route (default 30)")
    parser.add_argument("--cprofile", action="store_true",
                        help="dump one .pstats per route under experiments/runs/<YYYYMMDD-HHMM>_profile_api/")
    parser.add_argument("--out", type=Path, default=None,
                        help="output JSON (default experiments/benchmarks/api_latency_v1.json under the repo root)")
    parser.add_argument("--synthetic", type=Path, default=None, metavar="DIR",
                        help="absolute fixture root DIR/{raw,processed,models}; output is SYNTHETIC-TESTED")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.repeats < 1:
        build_parser().error("--repeats must be at least 1")
    synthetic = args.synthetic is not None

    from wsi_ai.committed_json import active_test_doubles, write_committed_json
    from wsi_ai.runtime import paths

    if not synthetic:
        switches = active_test_doubles(os.environ)
        if switches:
            return _fail("test_doubles_active", switches=switches,
                         detail="a real-mode measurement is refused while a test double is on; use --synthetic")
    try:
        repo_root = paths.repo_root()
        out = Path(args.out) if args.out is not None else repo_root / DEFAULT_OUT_RELATIVE
        if synthetic and not Path(args.synthetic).is_absolute():
            return _fail("synthetic_root_not_absolute", detail="--synthetic needs an absolute directory")
    except paths.PathConfigError as exc:
        return _fail("path_config", detail=str(exc))

    scratch = Path(tempfile.mkdtemp(prefix="wsi-profile-api-"))
    try:
        try:
            dirs = synthetic_dirs(Path(args.synthetic), scratch) if synthetic else real_dirs()
        except paths.PathConfigError as exc:
            return _fail("path_config", detail=str(exc))
        if synthetic:
            for directory in (dirs.processed, dirs.models):
                directory.mkdir(parents=True, exist_ok=True)
        if not dirs.data.is_dir() or not dirs.processed.is_dir():
            return _fail("real_dir_missing", detail="the data and processed directories must exist; the app would "
                                                    "create them, which is a write")
        if str(BACKEND_DIR) not in sys.path:
            sys.path.insert(0, str(BACKEND_DIR))
        from fastapi.testclient import TestClient

        from app.main import create_app

        guarded = {"data": dirs.data, "processed": dirs.processed}
        if synthetic:
            # The write routes (writes_processed) are profiled on a synthetic root only, and there on a scratch copy of
            # its processed directory, so the fixture root itself stays under the same read-only snapshot proof.
            work_processed = scratch / "processed"
            shutil.copytree(dirs.processed, work_processed, symlinks=True)
            dirs = Dirs(dirs.data, work_processed, dirs.models, dirs.encoders)
        settings = build_settings(dirs, scratch, synthetic=synthetic)
        before = {label: snapshot_tree(path) for label, path in guarded.items()}
        cprofile_dir = None
        if args.cprofile:
            stamp = datetime.now().strftime("%Y%m%d-%H%M")
            cprofile_dir = paths.experiments_runs_dir() / f"{stamp}_profile_api"
        with TestClient(create_app(settings), raise_server_exceptions=False) as client:
            ids = discover_ids(client)
            rows = measure_routes(client, ids, repeats=args.repeats, cprofile_dir=cprofile_dir, real_mode=not synthetic)
        after = {label: snapshot_tree(path) for label, path in guarded.items()}
        changed = {label: diff_snapshots(before[label], after[label]) for label in before}
        if any(changed.values()):
            shown = {label: items[:MAX_REPORTED_CHANGES] for label, items in changed.items() if items}
            return _fail("real_dirs_modified", changed=shown,
                         detail="the profiled data or processed directory changed during the run; nothing was written")
        payload = build_payload(rows, repeats=args.repeats, synthetic=synthetic, repo_root=repo_root)
        try:
            write_committed_json(out, payload)
        except (ValueError, OSError) as exc:
            return _fail("committed_json_refused", detail=type(exc).__name__)
        if cprofile_dir is not None:
            print(f"pstats: {cprofile_dir}")
        measured = sum(1 for row in rows if row["n"])
        print(json.dumps({"rows": len(rows), "measured": measured, "honesty_level": payload["honesty_level"]}))
        return EXIT_OK
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
