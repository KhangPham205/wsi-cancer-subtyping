"""Phase 10 tile-latency gate: does heatmap traffic slow Deep Zoom tile serving? (D-54, R-43)

For each role the script serves a slide in-process (TestClient, as Phase 3 did), samples ``--tiles`` distinct uncached
Deep Zoom tiles with the app idle, then samples another ``--tiles`` distinct tiles while a background thread cycles the
explainability routes: attention summary, heatmap PNG, per-cell values, the overview (heatmap and original) and
12 patch thumbnails. Overview and patch reads use the explainability reader handle (``SlideManager.lease_reader``,
its own lock, no tile lock; gap closure 10-33), so the traffic checks that these reads do not slow tile serving
(D-54). Every cycle starts by dropping the cached overview renders and thumbnails (10-REVIEW WR-01), so each cycle's
heatmap overview reads the slide thumbnail through the reader handle again, as well as its 12 new patch thumbnails;
the summary, PNG and cells bodies and the parsed attention and manifest stay cached, as in a viewer session. It also
records the cold and warm latency and the size of every endpoint.

Roles (no other key ever appears in the output)::

    cmu1   a copy of the CMU-1 patch manifest with SYNTHETIC attention written over it (REAL-VERIFIED systems entry:
           real slide, real manifest, real tile decoding; the attention values are not model output)
    dense  a seeded fixture of at least 30,000 overlapping cells (SYNTHETIC-TESTED)

Gates (D-54), evaluated per role by :func:`evaluate_gates`:

    (a) ratio        tile p95 during heatmap traffic <= 1.10 x the same-run idle p95;
    (b) comparable   the same-run idle p95 lies within +/-20 % of the Phase 3 idle p95 of 11.4 ms.

If (b) fails for ``cmu1`` the competing load is recorded and the whole measurement is re-run, at most ``--max-runs``
times in total. Every run stays in ``runs``; the selected run is the first comparable one (or the last), chosen on
comparability alone and never on the ratio gate. ``baseline_comparable`` is false when no run was comparable, and the
report must then say "tile p95 ratio met; absolute comparison with 11.4 ms not comparable on this run", never
"unchanged vs 11.4 ms".

The output (schema ``heatmap-overhead/1.0``) holds role labels and aggregates only: no ``slide_``/``ext_``/``inf_``/
``job_`` identifier, file name or ``data/`` path, and the ``--manifest`` value is never written. The writer refuses to
write unless ``scan_public_payload(obj, forbid_internal_ids=True)`` is empty. The timed run is a separate step; do not
run it alongside other work, because the gate measures a quiet machine.

Example::

    python experiments/benchmarks/heatmap_overhead.py --manifest data/processed/<slide_id>/<extraction_id>
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import json
import math
import os
import platform
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient
from wsi_ai.evaluation.run_manifest import hardware_snapshot
from wsi_ai.inference.synthetic_fixture import write_synthetic_inference_for_manifest
from wsi_ai.privacy import assert_committed_json_clean, scan_public_payload
from wsi_ai.runtime.paths import raw_data_dir, relative_to_repo, repo_root

HEATMAP_OVERHEAD_SCHEMA = "heatmap-overhead/1.0"

#: Phase 3 idle tile p95 (docs/phase3-report.md, tile latency section) and the two D-54 tolerances.
BASELINE_P95_MS = 11.4
BASELINE_REF = "Phase 3 report, tile latency section"
RATIO_LIMIT = 1.10
COMPARABILITY_TOLERANCE = 0.20

#: Roles and their honesty labels (D-01). The key set of ``entries`` is exactly these.
ROLE_CMU1 = "cmu1"
ROLE_DENSE = "dense"
ROLES = (ROLE_CMU1, ROLE_DENSE)
HONESTY_CMU1 = "REAL-VERIFIED"
HONESTY_DENSE = "SYNTHETIC-TESTED"

#: The dense fixture must hold at least this many cells (D-51, D-54).
MIN_DENSE_CELLS = 30_000
#: The UI gallery requests the top 8 and the bottom 4 patches: 12 thumbnails.
GALLERY_TOP = 8
GALLERY_BOTTOM = 4
GALLERY_SIZE = GALLERY_TOP + GALLERY_BOTTOM

DEFAULT_TILES = 100
DEFAULT_MAX_RUNS = 3
DEFAULT_OUTPUT = "experiments/benchmarks/heatmap_overhead.json"

#: ``overview.jpg`` sizes the traffic thread walks through, largest first. The route snaps ``max_size`` to the four
#: buckets 256, 512, 1024 and 2048 (gap closure 10-33), so these 29 values reach 2048 once, 1024 sixteen times, 512
#: eight times and 256 four times; a size alone no longer makes a read cold. ``TrafficWorker`` drops the cached overview
#: renders and thumbnails at the start of every cycle for that (10-REVIEW WR-01).
OVERVIEW_SIZES = tuple(range(2048, 255, -64))

REPO = repo_root()
BACKEND_SCRIPTS = REPO / "src" / "backend" / "scripts"
BENCHMARKS = Path(__file__).resolve().parent


class PrivacyRefusal(ValueError):
    """The result holds something the privacy scan flags; nothing was written. The message has pointers only."""


# --------------------------------------------------------------------------------------
# Paths and sibling scripts
# --------------------------------------------------------------------------------------


def resolve_path(value: str | Path) -> Path:
    """An absolute path as given; a relative one joined to ``repo_root()``, never the CWD (R-25)."""
    path = Path(value).expanduser()
    return path if path.is_absolute() else REPO / path


def _load_by_path(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:  # pragma: no cover - the file exists in the repository
        raise RuntimeError(f"cannot load {path.name}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def load_sampler() -> Callable[..., dict[str, Any]]:
    """``sample_tiles`` of ``viewer_responsiveness.py`` (the Phase 3 method), loaded by file path."""
    module = sys.modules.get("viewer_responsiveness_for_heatmap")
    if module is None:
        module = _load_by_path("viewer_responsiveness_for_heatmap", BENCHMARKS / "viewer_responsiveness.py")
    return module.sample_tiles


def load_seeder():
    """The Phase 10 E2E seeder module (``src/backend/scripts/seed_e2e_fixture.py``), loaded by file path."""
    module = sys.modules.get("seed_e2e_fixture_for_heatmap")
    if module is None:
        module = _load_by_path("seed_e2e_fixture_for_heatmap", BACKEND_SCRIPTS / "seed_e2e_fixture.py")
    return module


# --------------------------------------------------------------------------------------
# Gate maths
# --------------------------------------------------------------------------------------


def evaluate_gates(idle_p95: float, traffic_p95: float, baseline_p95: float = BASELINE_P95_MS) -> dict[str, Any]:
    """Both D-54 gates for one role.

    ``ratio_met``: ``traffic_p95 <= 1.10 * idle_p95``. ``comparable``: ``idle_p95`` within +/-20 % of ``baseline_p95``
    (bounds rounded to 6 places so 9.12 and 13.68 sit inside for the 11.4 ms baseline).
    """
    if not idle_p95 > 0:
        raise ValueError("idle_p95 must be positive.")
    if not baseline_p95 > 0:
        raise ValueError("baseline_p95 must be positive.")
    low = round(baseline_p95 * (1.0 - COMPARABILITY_TOLERANCE), 6)
    high = round(baseline_p95 * (1.0 + COMPARABILITY_TOLERANCE), 6)
    limit = round(idle_p95 * RATIO_LIMIT, 6)
    return {
        "idle_p95_ms": idle_p95,
        "traffic_p95_ms": traffic_p95,
        "ratio": traffic_p95 / idle_p95,
        "ratio_limit": RATIO_LIMIT,
        "ratio_met": bool(traffic_p95 <= limit + 1e-9),
        "baseline_p95_ms": baseline_p95,
        "comparable": bool(low - 1e-9 <= idle_p95 <= high + 1e-9),
        "comparable_range_ms": [low, high],
    }


def collect_runs(run_once: Callable[[int], dict[str, Any]], max_runs: int) -> tuple[list[dict[str, Any]], int]:
    """Run until the ``cmu1`` idle p95 is comparable with the baseline, at most ``max_runs`` times in total.

    ``run_once(index)`` takes a 1-based run number and returns ``{entries, gates, competing_load}``. Returns every
    run and the zero-based index of the selected one: the first comparable run, else the last. The ratio gate
    never takes part in the selection.
    """
    if max_runs < 1:
        raise ValueError("max_runs must be at least 1.")
    runs: list[dict[str, Any]] = []
    for index in range(1, max_runs + 1):
        run = run_once(index)
        runs.append(run)
        if run["gates"][ROLE_CMU1]["comparable"]:
            return runs, len(runs) - 1
    return runs, len(runs) - 1


# --------------------------------------------------------------------------------------
# Hardware and competing load (no host name, no process names, no paths)
# --------------------------------------------------------------------------------------


def _cpu_model() -> str | None:
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines():
            if line.lower().startswith("model name"):
                return line.partition(":")[2].strip() or None
    except OSError:
        return None
    return platform.processor() or None


def hardware_block() -> dict[str, Any]:
    """CPU model, CPU count, RAM (GiB) and GPU models only."""
    snapshot = hardware_snapshot()
    total_kb = snapshot.get("MemTotal_kB")
    gpus = snapshot.get("gpus") or []
    return {
        "cpu_model": _cpu_model(),
        "cpu_count": snapshot.get("cpu_count"),
        "ram_gb": round(total_kb / 1048576, 1) if isinstance(total_kb, int) else None,
        "gpu_models": [gpu["name"] for gpu in gpus if isinstance(gpu, dict) and isinstance(gpu.get("name"), str)],
    }


def _gpu_load() -> dict[str, int]:
    """GPU utilisation (%) and memory in use (MiB) of the first GPU; empty when ``nvidia-smi`` is unavailable."""
    if shutil.which("nvidia-smi") is None:
        return {}
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout
        first = out.strip().splitlines()[0].split(",")
        return {"gpu_utilization_pct": int(first[0].strip()), "gpu_memory_used_mib": int(first[1].strip())}
    except (OSError, subprocess.SubprocessError, IndexError, ValueError):
        return {}


def _ollama_models_loaded() -> int | None:
    """How many models Ollama holds in memory (a count only); ``None`` when no server answers."""
    host = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
    if "://" not in host:
        host = f"http://{host}"
    try:
        with urllib.request.urlopen(f"{host.rstrip('/')}/api/ps", timeout=2) as response:
            models = json.loads(response.read().decode("utf-8")).get("models")
        return len(models) if isinstance(models, list) else None
    except (OSError, ValueError):
        return None


def competing_load() -> dict[str, int | float | None]:
    """GPU utilisation and memory, Ollama models loaded (a count) and the load average. No names, no paths."""
    gpu = _gpu_load()
    try:
        load_1m, load_5m, _ = os.getloadavg()
    except OSError:
        load_1m = load_5m = None
    return {
        "gpu_utilization_pct": gpu.get("gpu_utilization_pct"),
        "gpu_memory_used_mib": gpu.get("gpu_memory_used_mib"),
        "ollama_models_loaded": _ollama_models_loaded(),
        "load_average_1m": round(load_1m, 2) if load_1m is not None else None,
        "load_average_5m": round(load_5m, 2) if load_5m is not None else None,
    }


# --------------------------------------------------------------------------------------
# Role contexts
# --------------------------------------------------------------------------------------


@dataclass
class RoleContext:
    """An app serving one slide with one seeded inference; ids stay inside the process."""

    role: str
    client: TestClient
    slide_id: str
    inference_id: str
    patch_count: int
    honesty_level: str
    note: str


def _settings(data_dir: Path, work_dir: Path, tag: str) -> Settings:
    return Settings(
        data_dir=data_dir,
        processed_dir=work_dir / f"{tag}_processed",
        models_dir=work_dir / f"{tag}_models",
        jobs_dir=work_dir / f"{tag}_jobs",
        encoder_weights_dir=work_dir / f"{tag}_encoders",
        allow_synthetic_models=True,
        ai_worker_enabled=False,
        max_open_slides=2,
        openslide_cache_bytes=0,
    )


@contextlib.contextmanager
def open_cmu1(data_dir: Path, manifest_dir: Path, work_dir: Path) -> Iterator[RoleContext]:
    """The ``cmu1`` role: a copy of the real manifest with synthetic attention, over the real (read-only) slide."""
    work_dir.mkdir(parents=True, exist_ok=True)
    settings = _settings(Path(data_dir), work_dir, ROLE_CMU1)
    fixture = write_synthetic_inference_for_manifest(
        Path(manifest_dir), processed_dir=settings.resolved_processed_dir, models_dir=settings.resolved_models_dir
    )
    with TestClient(create_app(settings)) as client:
        yield RoleContext(
            role=ROLE_CMU1,
            client=client,
            slide_id=fixture.slide_id,
            inference_id=fixture.inference_id,
            patch_count=fixture.patch_count,
            honesty_level=HONESTY_CMU1,
            note="CMU-1 manifest copy with synthetic attention; real slide and tile decoding, no model output",
        )


@contextlib.contextmanager
def open_dense(work_dir: Path, *, min_cells: int = MIN_DENSE_CELLS) -> Iterator[RoleContext]:
    """The ``dense`` role: the seeded dense fixture (>= ``min_cells`` overlapping cells)."""
    work_dir.mkdir(parents=True, exist_ok=True)
    seeder = load_seeder()
    data_dir = work_dir / "dense_raw"
    data_dir.mkdir(parents=True, exist_ok=True)
    settings = _settings(data_dir, work_dir, ROLE_DENSE)
    for directory in (settings.resolved_processed_dir, settings.resolved_models_dir):
        directory.mkdir(parents=True, exist_ok=True)
    seeded = seeder._seed_dense(data_dir, settings.resolved_processed_dir, settings.resolved_models_dir)
    if int(seeded["patch_count"]) < min_cells:
        raise RuntimeError(f"the dense fixture must hold at least {min_cells} cells, got {seeded['patch_count']}")
    with TestClient(create_app(settings)) as client:
        yield RoleContext(
            role=ROLE_DENSE,
            client=client,
            slide_id=seeded["slide_id"],
            inference_id=seeded["inference_id"],
            patch_count=int(seeded["patch_count"]),
            honesty_level=HONESTY_DENSE,
            note="seeded dense synthetic fixture; overlapping cells, synthetic attention",
        )


# --------------------------------------------------------------------------------------
# Measurement
# --------------------------------------------------------------------------------------

TILE_SEED = 1337


def _ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 3)


def _timed_get(client: TestClient, url: str, headers: dict[str, str] | None = None) -> tuple[float, Any]:
    started = time.perf_counter()
    response = client.get(url, headers=headers or {})
    elapsed = _ms(started)
    if response.status_code != 200:
        raise RuntimeError(f"GET failed with HTTP {response.status_code}")
    return elapsed, response


def _wire_bytes(client: TestClient, url: str, accept_encoding: str) -> int:
    """Bytes the server actually sent for ``url`` (undecoded)."""
    with client.stream("GET", url, headers={"Accept-Encoding": accept_encoding}) as response:
        if response.status_code != 200:
            raise RuntimeError(f"GET failed with HTTP {response.status_code}")
        return sum(len(chunk) for chunk in response.iter_raw())


def tile_plan(client: TestClient, slide_id: str, needed: int) -> tuple[int, list[tuple[int, int]]]:
    """``(deep_zoom_level, coords)`` with at least ``needed`` tiles: half resolution as Phase 3 did, else full."""
    meta = client.get(f"/api/slides/{slide_id}").json()
    tile_size = int(client.app.state.settings.tile_size)
    max_level = math.ceil(math.log2(max(meta["width"], meta["height"])))
    for level in (max_level - 1, max_level):
        scale = 2 ** (max_level - level)
        cols = math.ceil(math.ceil(meta["width"] / scale) / tile_size)
        rows = math.ceil(math.ceil(meta["height"] / scale) / tile_size)
        if cols * rows >= needed:
            return level, [(col, row) for row in range(rows) for col in range(cols)]
    raise RuntimeError(f"the slide has fewer than {needed} tiles at the sampled levels")


def _summarise(values: Sequence[float]) -> dict[str, float]:
    ordered = sorted(values)
    return {
        "p50_ms": round(statistics.median(ordered), 3),
        "max_ms": round(ordered[-1], 3),
        "total_ms": round(sum(ordered), 3),
    }


def measure_endpoints(client: TestClient, inference_id: str) -> dict[str, Any]:
    """Cold and warm latency, and sizes, of every heatmap endpoint (one request cold, the same request again warm).

    Order matters and is part of the record: the heatmap overview goes first (its cold request includes the slide
    thumbnail read), then the original overview (thumbnail already cached, so its cold cost is the JPEG encode).
    """
    base = f"/api/inference/{inference_id}"
    out: dict[str, Any] = {}

    def cold_warm(url: str, headers: dict[str, str] | None = None) -> tuple[dict[str, Any], Any]:
        cold, response = _timed_get(client, url, headers)
        warm, _ = _timed_get(client, url, headers)
        return {"cold_ms": cold, "warm_ms": warm}, response

    summary_url = f"{base}/attention/summary?k={GALLERY_TOP}&bottom={GALLERY_BOTTOM}"
    out["attention_summary"], summary = cold_warm(summary_url)
    body = summary.json()
    out["heatmap_png"], png = cold_warm(f"{base}/heatmap.png")
    out["heatmap_png"]["bytes"] = len(png.content)
    cells_url = f"{base}/attention/cells"
    out["attention_cells"], _ = cold_warm(cells_url, {"Accept-Encoding": "gzip"})
    out["attention_cells"]["raw_bytes"] = _wire_bytes(client, cells_url, "identity")
    out["attention_cells"]["gzip_bytes"] = _wire_bytes(client, cells_url, "gzip")
    out["overview_heatmap"], overview = cold_warm(f"{base}/overview.jpg?variant=heatmap&max_size=1024")
    out["overview_heatmap"]["bytes"] = len(overview.content)
    out["overview_original"], overview = cold_warm(f"{base}/overview.jpg?variant=original&max_size=1024")
    out["overview_original"]["bytes"] = len(overview.content)

    indices = [entry["patch_index"] for entry in body["top_k"]] + [entry["patch_index"] for entry in body["bottom_k"]]
    cold_times: list[float] = []
    warm_times: list[float] = []
    sizes: list[int] = []
    for index in indices:
        url = f"{base}/patches/{index}/image"
        cold, response = _timed_get(client, url)
        cold_times.append(cold)
        sizes.append(len(response.content))
    for index in indices:
        warm, _ = _timed_get(client, f"{base}/patches/{index}/image")
        warm_times.append(warm)
    out["patch_thumbnails"] = {
        "n": len(indices),
        "cold": _summarise(cold_times),
        "warm": _summarise(warm_times),
        "mean_bytes": round(statistics.fmean(sizes), 1),
    }
    out["_gallery_indices"] = indices
    return out


class TrafficWorker(threading.Thread):
    """Cycles the heatmap routes until stopped; every cycle is cold for the overview and the patch thumbnails.

    Each cycle first calls :meth:`purge_overview_caches`, then requests the summary, heatmap PNG, cells (gzip), the
    heatmap and original overview at the next size (largest first) and 12 patch thumbnails not requested before. The
    purge makes the overview reads cold every cycle (10-REVIEW WR-01: after the bucket snap a size alone no longer
    does), so the overview and patch reads keep going through the explainability reader handle instead of being
    answered from the render cache; the traffic checks that these reads do not slow tile serving. The summary, PNG and
    cells bodies stay cached after their first request, as they do in a viewer session.
    """

    def __init__(self, client: TestClient, inference_id: str, patch_count: int, skip: set[int]) -> None:
        super().__init__(name="heatmap-traffic", daemon=True)
        self.client = client
        self.base = f"/api/inference/{inference_id}"
        self.patch_count = patch_count
        self.skip = skip
        self.stop_event = threading.Event()
        self.started_requests = threading.Event()
        self.cycles = 0
        self.requests = 0
        self.errors = 0
        self.busy_s = 0.0
        self._cursor = patch_count // 3

    def _get(self, url: str, headers: dict[str, str] | None = None) -> None:
        if self.stop_event.is_set():
            return
        started = time.perf_counter()
        try:
            response = self.client.get(url, headers=headers or {})
            if response.status_code != 200:
                self.errors += 1
        except Exception:  # noqa: BLE001 - counted and reported, never silently dropped
            self.errors += 1
        self.busy_s += time.perf_counter() - started
        self.requests += 1
        self.started_requests.set()

    def purge_overview_caches(self) -> None:
        """Make the next overview reads cold: drop the cached overview renders and every cached thumbnail (WR-01).

        Only overview entries leave the rendered cache (keys are ``(inference_id, kind, params, version)``), so the
        summary, PNG, cells and patch bodies and the parsed attention and manifest stay. ``ByteLRU`` has no removal
        API, so this reaches into its store under its own lock; ``test_traffic_purge_makes_overview_reads_cold`` fails
        if that layout changes. Only the traffic thread calls this, between two of its own requests, and the tile
        route never touches these caches.
        """
        caches = self.client.app.state.explainability_service.caches
        rendered = caches.rendered
        with rendered._lock:
            for key in [key for key in rendered._items if key[1] == "overview"]:
                _, size = rendered._items.pop(key)
                rendered._total -= size
        thumbnails = caches.thumbnails
        with thumbnails._lock:
            thumbnails._items.clear()
            thumbnails._total = 0

    def _next_patches(self) -> list[int]:
        picked: list[int] = []
        guard = 0
        while len(picked) < GALLERY_SIZE and guard < self.patch_count:
            index = self._cursor % self.patch_count
            self._cursor += 1
            guard += 1
            if index not in self.skip:
                picked.append(index)
        return picked

    def run(self) -> None:
        cycle = 0
        while not self.stop_event.is_set():
            size = OVERVIEW_SIZES[cycle % len(OVERVIEW_SIZES)]
            self.purge_overview_caches()
            self._get(f"{self.base}/attention/summary?k={GALLERY_TOP}&bottom={GALLERY_BOTTOM}")
            self._get(f"{self.base}/heatmap.png")
            self._get(f"{self.base}/attention/cells", {"Accept-Encoding": "gzip"})
            self._get(f"{self.base}/overview.jpg?variant=heatmap&max_size={size}")
            self._get(f"{self.base}/overview.jpg?variant=original&max_size={size}")
            for index in self._next_patches():
                self._get(f"{self.base}/patches/{index}/image")
            if not self.stop_event.is_set():
                self.cycles += 1
            cycle += 1

    def stop(self, window_s: float) -> dict[str, Any]:
        """Stop the thread; ``window_s`` is the length of the tile sampling it ran against.

        ``busy_fraction`` is the share of that window this single thread spent inside a heatmap request, so a value
        near 1 shows a heatmap request was in flight nearly the whole time tiles were being sampled. A cycle that the
        end of the window interrupts is not counted in ``cycles``.
        """
        self.stop_event.set()
        self.join(timeout=120)
        busy = min(self.busy_s / window_s, 1.0) if window_s > 0 else 0.0
        return {
            "cycles": self.cycles,
            "requests": self.requests,
            "errors": self.errors,
            "busy_fraction": round(busy, 3),
        }


def measure_role(context: RoleContext, *, tiles: int) -> dict[str, Any]:
    """One role's entry: endpoint cold/warm, idle tile latency, tile latency during heatmap traffic, sizes."""
    sample_tiles = load_sampler()
    client = context.client
    level, coords = tile_plan(client, context.slide_id, 2 * tiles)
    # Even positions are sampled idle, odd positions during traffic: disjoint, distinct, uncached tiles from the same
    # region, so the two sets carry the same mix of tissue and background (the ratio gate compares them).
    idle_coords = coords[0 : 2 * tiles : 2]
    traffic_coords = coords[1 : 2 * tiles : 2]
    random.Random(TILE_SEED).shuffle(idle_coords)
    random.Random(TILE_SEED + 1).shuffle(traffic_coords)

    endpoints = measure_endpoints(client, context.inference_id)
    gallery = set(endpoints.pop("_gallery_indices"))

    idle = sample_tiles(client, context.slide_id, level, idle_coords)

    worker = TrafficWorker(client, context.inference_id, context.patch_count, gallery)
    worker.start()
    worker.started_requests.wait(timeout=60)
    window_start = time.perf_counter()
    busy_at_start = worker.busy_s
    try:
        during = sample_tiles(client, context.slide_id, level, traffic_coords)
    finally:
        window_s = time.perf_counter() - window_start
        worker.busy_s -= busy_at_start  # count only the time inside the sampling window
        traffic = worker.stop(window_s)
    if traffic["errors"]:
        raise RuntimeError(f"{traffic['errors']} heatmap request(s) failed during the traffic phase")

    cells = endpoints["attention_cells"]
    return {
        "honesty_level": context.honesty_level,
        "note": context.note,
        "patch_count": context.patch_count,
        "deep_zoom_level": level,
        "tile_sampling": "alternate tiles of the first 2N row-major tiles, shuffled with a fixed seed",
        "tile_latency_idle": idle,
        "tile_latency_during_heatmap_traffic": during,
        "traffic": traffic,
        "endpoints": endpoints,
        "png_bytes": endpoints["heatmap_png"]["bytes"],
        "cells_bytes": {"raw": cells["raw_bytes"], "gzip": cells["gzip_bytes"]},
    }


def run_once(index: int, *, data_dir: Path, manifest_dir: Path, tiles: int) -> dict[str, Any]:
    """One full measurement of both roles with fresh apps, caches and temporary directories."""
    load = competing_load()
    entries: dict[str, Any] = {}
    gates: dict[str, Any] = {}
    with tempfile.TemporaryDirectory(prefix="heatmap_overhead_") as tmp:
        work = Path(tmp)
        with open_cmu1(data_dir, manifest_dir, work) as context:
            entries[ROLE_CMU1] = measure_role(context, tiles=tiles)
        with open_dense(work) as context:
            entries[ROLE_DENSE] = measure_role(context, tiles=tiles)
    for role in ROLES:
        entry = entries[role]
        gates[role] = evaluate_gates(
            entry["tile_latency_idle"]["p95_ms"], entry["tile_latency_during_heatmap_traffic"]["p95_ms"]
        )
    # Only the CMU-1 slide is the Phase 3 slide: the baseline comparison does not apply to the dense fixture.
    gates[ROLE_DENSE]["comparable"] = None
    return {"run": index, "entries": entries, "gates": gates, "competing_load": load}


# --------------------------------------------------------------------------------------
# Result
# --------------------------------------------------------------------------------------


def build_result(
    runs: list[dict[str, Any]], *, selected: int, tiles: int, max_runs: int, hardware: dict[str, Any]
) -> dict[str, Any]:
    """The ``heatmap-overhead/1.0`` document: the selected run's entries and gates, every run, the hardware."""
    chosen = runs[selected]
    return {
        "schema": HEATMAP_OVERHEAD_SCHEMA,
        "baseline_p95_ms": BASELINE_P95_MS,
        "baseline_ref": BASELINE_REF,
        "tiles": tiles,
        "max_runs": max_runs,
        "entries": chosen["entries"],
        "gates": chosen["gates"],
        "baseline_comparable": bool(chosen["gates"][ROLE_CMU1]["comparable"]),
        "selected_run": selected + 1,
        "runs": runs,
        "hardware": hardware,
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def write_result(result: dict[str, Any], output: Path) -> None:
    """Write ``result`` as JSON, or raise :class:`PrivacyRefusal` and write nothing (R-43).

    The scan is ``scan_public_payload(result, forbid_internal_ids=True)`` plus the committed-JSON scan the hygiene
    test applies to this schema; the message names JSON pointers and kinds, never the matched text.
    """
    findings = scan_public_payload(result, forbid_internal_ids=True)
    if not findings:
        try:
            assert_committed_json_clean(result)
        except ValueError as err:
            raise PrivacyRefusal(f"the committed-JSON scan refused the result: {type(err).__name__}") from None
    else:
        detail = ", ".join(f"{finding.kind} at {finding.pointer or '/'}" for finding in findings)
        raise PrivacyRefusal(f"refusing to write: {detail}")
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".tmp")
    try:
        temporary.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)


# --------------------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data-dir", type=Path, default=None, help="raw slide directory, read-only (default: the configured raw data dir)")
    parser.add_argument("--manifest", type=Path, required=True, help="the CMU-1 patch manifest directory; never written to the output")
    parser.add_argument("--tiles", type=int, default=DEFAULT_TILES, help="tiles per phase, idle and under traffic (default %(default)s)")
    parser.add_argument("--output", type=Path, default=Path(DEFAULT_OUTPUT), help="output JSON (default %(default)s)")
    parser.add_argument("--max-runs", type=int, default=DEFAULT_MAX_RUNS, help="total runs when the baseline comparison fails (default %(default)s)")
    return parser


def _describe(run: dict[str, Any]) -> str:
    parts = []
    for role in ROLES:
        gate = run["gates"][role]
        parts.append(
            f"{role}: idle p95 {gate['idle_p95_ms']} ms, traffic p95 {gate['traffic_p95_ms']} ms, "
            f"ratio {gate['ratio']:.3f}, ratio_met {gate['ratio_met']}, comparable {gate['comparable']}"
        )
    return "; ".join(parts)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.tiles < 1:
        raise SystemExit("--tiles must be at least 1")
    if args.max_runs < 1:
        raise SystemExit("--max-runs must be at least 1")
    data_dir = resolve_path(args.data_dir) if args.data_dir is not None else raw_data_dir()
    manifest_dir = resolve_path(args.manifest)
    output = resolve_path(args.output)
    if not manifest_dir.is_dir():
        raise SystemExit("--manifest is not a directory")

    def once(index: int) -> dict[str, Any]:
        run = run_once(index, data_dir=data_dir, manifest_dir=manifest_dir, tiles=args.tiles)
        print(f"run {index}: {_describe(run)}", flush=True)
        return run

    runs, selected = collect_runs(once, args.max_runs)
    result = build_result(runs, selected=selected, tiles=args.tiles, max_runs=args.max_runs, hardware=hardware_block())
    write_result(result, output)
    print(f"baseline_comparable {result['baseline_comparable']}; wrote {relative_to_repo(output)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
