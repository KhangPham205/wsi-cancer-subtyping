"""Phase 10 tile-latency gate: does heatmap traffic slow Deep Zoom tile serving? (D-54, R-43)

Method (D-54 (a) as amended by the user on 2026-10-20, debug session ``tile-p95-heatmap-traffic``). Three processes:

    server   the app under uvicorn in its own process (no TestClient); a benchmark-only route that exists only in this
             process purges the overview renders and thumbnails (:func:`build_benchmark_app`);
    sampler  this process: ``http.client`` with keep-alive requests ``--tiles`` distinct Deep Zoom tiles at a time;
    traffic  a third process that walks the explainability cycle (attention summary, heatmap PNG, per-cell values, the
             overview in the heatmap and original variants and 12 patch thumbnails) at no more than ``--pace-hz``
             requests per second, like a viewer, instead of back-to-back.

Every cycle starts by dropping the cached overview renders and thumbnails (10-REVIEW WR-01), so each cycle's two
overviews read the slide thumbnail through the explainability reader handle again (``SlideManager.lease_reader``, its
own lock, no tile lock; gap closure 10-33), as do its 12 new patch thumbnails; the summary, PNG and cells bodies and the
parsed attention and manifest stay cached, as in a viewer session.

A role is measured with ``--trials`` (at least 20) interleaved paired trials after unmeasured warm-up pairs. A trial is
one idle block and one traffic block of ``--tiles`` tiles from one window of the slide, the order alternating between
trials. The ratio is the pooled traffic p95 over the pooled idle p95; the gate passes only if the upper bound of its 95 %
bootstrap interval (trials resampled) is at most 1.10. The cold and warm latency and the size of every endpoint are
still measured in-process with TestClient (they are not part of the gate).

Roles (no other key ever appears in the output)::

    cmu1   a copy of the CMU-1 patch manifest with SYNTHETIC attention written over it (REAL-VERIFIED systems entry:
           real slide, real manifest, real tile decoding; the attention values are not model output)
    dense  a seeded fixture of at least 30,000 overlapping cells (SYNTHETIC-TESTED)

Gates (D-54), evaluated per role by :func:`evaluate_gates`:

    (a) ratio        the upper 95 % bootstrap bound of (traffic p95 / idle p95) <= 1.10, pooled over the trials;
    (b) comparable   the pooled idle p95 lies within +/-20 % of the Phase 3 idle p95 of 11.4 ms.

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
import collections
import contextlib
import http.client
import importlib.util
import json
import math
import os
import platform
import queue
import random
import select
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient
from wsi_ai.evaluation.run_manifest import hardware_snapshot
from wsi_ai.inference.synthetic_fixture import write_synthetic_inference_for_manifest
from wsi_ai.privacy import assert_committed_json_clean, scan_public_payload
from wsi_ai.runtime.paths import raw_data_dir, relative_to_repo, repo_root

HEATMAP_OVERHEAD_SCHEMA = "heatmap-overhead/1.1"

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

#: The amended D-54 (a) measurement method (user-authored 2026-10-20): at least 20 interleaved paired trials, traffic
#: paced to a viewer-like rate, and a verdict on the upper bound of a bootstrap interval of the pooled p95 ratio.
METHOD_ID = "out-of-process-paced-paired/1"
DEFAULT_TRIALS = 20
MIN_TRIALS = 20
#: Unmeasured idle+traffic pairs before the trials: they warm the server process (imports, allocator, first cold reads).
WARMUP_PAIRS = 2
#: Upper limit of heatmap requests per second (start to start). The old in-process instrument issued about 150 back to
#: back; the debug session measured the tile p95 inflation falling with the rate (1.131 unpaced, 1.100 at 43, 1.070 at 15).
DEFAULT_PACE_HZ = 15.0
BOOTSTRAP_RESAMPLES = 2000
BOOTSTRAP_SEED = 20_261_020
BOOTSTRAP_INTERVAL = "2.5th and 97.5th percentile of the resampled pooled ratios"

#: Benchmark-only route, added by :func:`build_benchmark_app` inside the benchmark's own server process only.
PURGE_PATH = "/__benchmark__/purge-overview"
LOOPBACK = "127.0.0.1"
CHILD_SERVE = "--serve-child"
CHILD_TRAFFIC = "--traffic-child"
#: A child that does not answer within this many seconds is a failure of the run, never a silent hang.
CHILD_TIMEOUT_S = 180.0

#: ``overview.jpg`` sizes the traffic walks through, largest first. The route snaps ``max_size`` to the four buckets
#: 256, 512, 1024 and 2048 (gap closure 10-33), so these 29 values reach 2048 once, 1024 sixteen times, 512 eight times
#: and 256 four times; a size alone no longer makes a read cold. Every traffic cycle starts with a purge of the cached
#: overview renders and thumbnails for that (10-REVIEW WR-01, :func:`purge_overview_caches`).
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


def load_seeder():
    """The Phase 10 E2E seeder module (``src/backend/scripts/seed_e2e_fixture.py``), loaded by file path."""
    module = sys.modules.get("seed_e2e_fixture_for_heatmap")
    if module is None:
        module = _load_by_path("seed_e2e_fixture_for_heatmap", BACKEND_SCRIPTS / "seed_e2e_fixture.py")
    return module


# --------------------------------------------------------------------------------------
# Gate maths
# --------------------------------------------------------------------------------------


def percentile95(values: Sequence[float]) -> float:
    """The p95 the Phase 3 sampler uses: ``sorted(values)[int(0.95 * (n - 1))]`` (no interpolation)."""
    if not values:
        raise ValueError("no values")
    ordered = sorted(values)
    return ordered[int(0.95 * (len(ordered) - 1))]


def _pool(trials: Sequence[Sequence[float]]) -> list[float]:
    return [value for trial in trials for value in trial]


def bootstrap_pooled_ratio(
    idle: Sequence[Sequence[float]],
    traffic: Sequence[Sequence[float]],
    *,
    resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = BOOTSTRAP_SEED,
) -> tuple[float, float]:
    """95 % interval of ``p95(pooled traffic) / p95(pooled idle)``, resampling whole trials with replacement.

    ``idle[i]`` and ``traffic[i]`` are the latencies (ms) of trial ``i``. The interval is the sorted resampled ratios at
    ``int(0.025 * resamples)`` and ``int(0.975 * resamples)`` (:data:`BOOTSTRAP_INTERVAL`); the seed is fixed so the same
    data always gives the same interval.
    """
    if len(idle) != len(traffic) or not idle:
        raise ValueError("idle and traffic need the same, non-zero number of trials")
    if resamples < 2:
        raise ValueError("resamples must be at least 2")
    rng = random.Random(seed)
    count = len(idle)
    ratios: list[float] = []
    for _ in range(resamples):
        picks = [rng.randrange(count) for _ in range(count)]
        ratios.append(percentile95(_pool([traffic[i] for i in picks])) / percentile95(_pool([idle[i] for i in picks])))
    ratios.sort()
    return ratios[int(0.025 * resamples)], ratios[min(int(0.975 * resamples), resamples - 1)]


def _spread(values: Sequence[float]) -> dict[str, float]:
    ordered = sorted(values)
    return {
        "median": round(statistics.median(ordered), 4),
        "q25": round(ordered[int(0.25 * (len(ordered) - 1))], 4),
        "q75": round(ordered[int(0.75 * (len(ordered) - 1))], 4),
        "min": round(ordered[0], 4),
        "max": round(ordered[-1], 4),
    }


def paired_statistics(
    idle: Sequence[Sequence[float]],
    traffic: Sequence[Sequence[float]],
    *,
    resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = BOOTSTRAP_SEED,
) -> dict[str, Any]:
    """Pooled idle and traffic latency, the pooled p95 ratio with its bootstrap interval, and the per-trial spread.

    The pooled p95 values are rounded to 3 decimals first and the ratio is taken from those, so the ratio the gate sees
    equals ``traffic_p95_ms / idle_p95_ms`` as written in the JSON. The per-trial ratios are for information (a single
    100-sample p95 is noisy; the verdict never rests on one of them).
    """
    if len(idle) != len(traffic) or not idle:
        raise ValueError("idle and traffic need the same, non-zero number of trials")
    pooled_idle, pooled_traffic = _pool(idle), _pool(traffic)
    idle_p95 = round(percentile95(pooled_idle), 3)
    traffic_p95 = round(percentile95(pooled_traffic), 3)
    low, high = bootstrap_pooled_ratio(idle, traffic, resamples=resamples, seed=seed)
    per_trial = [percentile95(t) / percentile95(i) for i, t in zip(idle, traffic, strict=True)]

    def block(values: list[float], p95: float) -> dict[str, float]:
        return {
            "n": len(values),
            "p50_ms": round(statistics.median(values), 3),
            "p95_ms": p95,
            "max_ms": round(max(values), 3),
        }

    return {
        "trials": len(idle),
        "idle": block(pooled_idle, idle_p95),
        "traffic": block(pooled_traffic, traffic_p95),
        "ratio": round(traffic_p95 / idle_p95, 4),
        "ratio_ci95": [round(low, 4), round(high, 4)],
        "ratio_upper95": round(high, 4),
        "per_trial_ratio": _spread(per_trial),
        "fraction_trials_ratio_le_limit": round(sum(r <= RATIO_LIMIT for r in per_trial) / len(per_trial), 3),
    }


def evaluate_gates(
    idle_p95: float,
    traffic_p95: float,
    baseline_p95: float = BASELINE_P95_MS,
    *,
    ratio_upper: float | None = None,
) -> dict[str, Any]:
    """Both D-54 gates for one role.

    ``ratio_met`` (amended method): the upper bound of the 95 % bootstrap interval of the pooled ratio, ``ratio_upper``,
    is at most 1.10. Without ``ratio_upper`` it is the original point rule, ``traffic_p95 <= 1.10 * idle_p95``.
    ``comparable``: ``idle_p95`` within +/-20 % of ``baseline_p95`` (bounds rounded to 6 places so 9.12 and 13.68 sit
    inside for the 11.4 ms baseline).
    """
    if not idle_p95 > 0:
        raise ValueError("idle_p95 must be positive.")
    if not baseline_p95 > 0:
        raise ValueError("baseline_p95 must be positive.")
    low = round(baseline_p95 * (1.0 - COMPARABILITY_TOLERANCE), 6)
    high = round(baseline_p95 * (1.0 + COMPARABILITY_TOLERANCE), 6)
    limit = round(idle_p95 * RATIO_LIMIT, 6)
    gates: dict[str, Any] = {
        "idle_p95_ms": idle_p95,
        "traffic_p95_ms": traffic_p95,
        "ratio": traffic_p95 / idle_p95,
        "ratio_limit": RATIO_LIMIT,
        "baseline_p95_ms": baseline_p95,
        "comparable": bool(low - 1e-9 <= idle_p95 <= high + 1e-9),
        "comparable_range_ms": [low, high],
    }
    if ratio_upper is None:
        gates["ratio_rule"] = "point estimate <= limit"
        gates["ratio_met"] = bool(traffic_p95 <= limit + 1e-9)
    else:
        gates["ratio_rule"] = "upper 95 % bootstrap bound of the pooled ratio <= limit"
        gates["ratio_upper95"] = ratio_upper
        gates["ratio_met"] = bool(ratio_upper <= RATIO_LIMIT + 1e-9)
    return gates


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
    #: What the benchmark's own server process needs to serve the same app over HTTP (:func:`serve_child_main`).
    data_dir: Path
    work_dir: Path
    tag: str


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
            data_dir=Path(data_dir),
            work_dir=work_dir,
            tag=ROLE_CMU1,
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
            data_dir=data_dir,
            work_dir=work_dir,
            tag=ROLE_DENSE,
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


# --------------------------------------------------------------------------------------
# Traffic: the D-54 cycle, the purge route and the pacing loop
# --------------------------------------------------------------------------------------


def purge_overview_caches(app: Any) -> None:
    """Make the next overview reads cold: drop the cached overview renders and every cached thumbnail (WR-01).

    Only overview entries leave the rendered cache (keys are ``(inference_id, kind, params, version)``), so the
    summary, PNG, cells and patch bodies and the parsed attention and manifest stay. ``ByteLRU`` has no removal API, so
    this reaches into its store under its own lock; ``test_purge_overview_caches_makes_overview_reads_cold`` fails if
    that layout changes. The tile route never touches these caches.
    """
    caches = app.state.explainability_service.caches
    rendered = caches.rendered
    with rendered._lock:
        for key in [key for key in rendered._items if key[1] == "overview"]:
            _, size = rendered._items.pop(key)
            rendered._total -= size
    thumbnails = caches.thumbnails
    with thumbnails._lock:
        thumbnails._items.clear()
        thumbnails._total = 0


def build_benchmark_app(settings: Settings) -> Any:
    """``create_app(settings)`` plus the benchmark-only purge route.

    Used only inside the benchmark's own server process: the product app has no such route (a test asserts it), and the
    route costs one request per traffic cycle (17 heatmap requests) that reads no slide.
    """
    app = create_app(settings)

    def purge_overview() -> dict[str, bool]:
        purge_overview_caches(app)
        return {"purged": True}

    app.add_api_route(PURGE_PATH, purge_overview, methods=["GET"], include_in_schema=False)
    return app


class HeatmapCycle:
    """The requests of the D-54 traffic cycle, in order; no I/O.

    Every cycle asks for the summary, the heatmap PNG, the cells (gzip), the heatmap and the original overview at the
    next size (largest first) and 12 patch thumbnails not requested before, so a cycle is 17 requests. The caller purges
    the overview caches before each cycle (WR-01).
    """

    REQUESTS = 5 + GALLERY_SIZE

    def __init__(self, inference_id: str, patch_count: int, skip: Sequence[int] = ()) -> None:
        self.base = f"/api/inference/{inference_id}"
        self.patch_count = patch_count
        self.skip = set(skip)
        self._cursor = patch_count // 3
        self._index = 0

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

    def next_cycle(self) -> list[tuple[str, dict[str, str] | None]]:
        size = OVERVIEW_SIZES[self._index % len(OVERVIEW_SIZES)]
        self._index += 1
        requests: list[tuple[str, dict[str, str] | None]] = [
            (f"{self.base}/attention/summary?k={GALLERY_TOP}&bottom={GALLERY_BOTTOM}", None),
            (f"{self.base}/heatmap.png", None),
            (f"{self.base}/attention/cells", {"Accept-Encoding": "gzip"}),
            (f"{self.base}/overview.jpg?variant=heatmap&max_size={size}", None),
            (f"{self.base}/overview.jpg?variant=original&max_size={size}", None),
        ]
        requests.extend((f"{self.base}/patches/{index}/image", None) for index in self._next_patches())
        return requests


@dataclass
class WindowStats:
    """What the traffic generator did during one measurement window."""

    requests: int = 0
    errors: int = 0
    busy_s: float = 0.0
    cycles: int = 0
    control_requests: int = 0


class TrafficGenerator:
    """One heatmap request per :meth:`step`, whatever the transport; a purge request opens every cycle (WR-01).

    ``fetch(url, headers)`` and ``purge()`` return an HTTP status (an exception counts as a failure). The pacing loop
    lives in the caller (:func:`traffic_child_main`); a cycle interrupted by the end of a window continues in the next
    one, so over many windows every kind of request is in the traffic in proportion.
    """

    def __init__(
        self,
        cycle: HeatmapCycle,
        fetch: Callable[[str, dict[str, str] | None], int],
        purge: Callable[[], int],
    ) -> None:
        self.cycle = cycle
        self._fetch = fetch
        self._purge = purge
        self._pending: collections.deque[tuple[str, dict[str, str] | None]] = collections.deque()
        self.window = WindowStats()

    def begin_window(self) -> None:
        self.window = WindowStats()

    def step(self) -> None:
        window = self.window
        if not self._pending:
            try:
                status = self._purge()
            except Exception:  # noqa: BLE001 - counted and reported, never silently dropped
                status = -1
            window.control_requests += 1
            if status != 200:
                window.errors += 1
            self._pending.extend(self.cycle.next_cycle())
        url, headers = self._pending.popleft()
        started = time.perf_counter()
        try:
            status = self._fetch(url, headers)
        except Exception:  # noqa: BLE001 - counted and reported, never silently dropped
            status = -1
        window.busy_s += time.perf_counter() - started
        window.requests += 1
        if status != 200:
            window.errors += 1
        if not self._pending:
            window.cycles += 1


# --------------------------------------------------------------------------------------
# The three processes
# --------------------------------------------------------------------------------------


def serve_child_main(stdin: Any) -> int:
    """The server process: the benchmark app under uvicorn; ends when the parent closes this process's stdin.

    The first stdin line is a JSON object ``{data_dir, work_dir, tag, port}``; the processed and models directories hold
    the seeded inference the parent wrote before it started this process.
    """
    import logging

    import uvicorn

    config = json.loads(stdin.readline())
    logging.disable(logging.INFO)  # per-request logging is not part of what is measured
    settings = _settings(Path(config["data_dir"]), Path(config["work_dir"]), str(config["tag"]))
    server = uvicorn.Server(
        uvicorn.Config(
            build_benchmark_app(settings),
            host=LOOPBACK,
            port=int(config["port"]),
            log_level="critical",
            access_log=False,
            timeout_keep_alive=3600,  # the sampler keeps one connection for the whole run
        )
    )

    def watch_parent() -> None:
        for _ in stdin:
            pass
        server.should_exit = True

    threading.Thread(target=watch_parent, name="parent-watch", daemon=True).start()
    server.run()
    return 0


def traffic_child_main(stdin: Any, stdout: Any) -> int:
    """The traffic process: paced heatmap requests while a window is open, nothing while it is closed.

    Protocol (JSON lines). stdin: a config object ``{port, inference_id, patch_count, skip, pace_hz}``, then commands
    ``{"cmd": "run"}`` (open a window), ``{"cmd": "pause"}`` (close it) and ``{"cmd": "quit"}``; end of input quits.
    stdout: ``{"event": "ready"}``, ``{"event": "started"}`` (the first request of a window is done) and
    ``{"event": "paused", "stats": {...}}`` (sent after the request in flight at the pause has finished, so nothing
    runs once the parent has read it). Requests start at least ``1 / pace_hz`` apart; a slow request is never
    followed by a burst to catch up.
    """
    config = json.loads(stdin.readline())
    commands: queue.Queue[tuple[str, float]] = queue.Queue()

    def read_commands() -> None:
        for line in stdin:
            line = line.strip()
            if line:
                commands.put((str(json.loads(line)["cmd"]), time.perf_counter()))
        commands.put(("quit", time.perf_counter()))

    threading.Thread(target=read_commands, name="commands", daemon=True).start()
    connection = http.client.HTTPConnection(LOOPBACK, int(config["port"]), timeout=CHILD_TIMEOUT_S)

    def fetch(url: str, headers: dict[str, str] | None) -> int:
        try:
            connection.request("GET", url, headers=headers or {})
            response = connection.getresponse()
            response.read()
            return response.status
        except Exception:
            connection.close()
            raise

    def emit(payload: dict[str, Any]) -> None:
        stdout.write(json.dumps(payload) + "\n")
        stdout.flush()

    generator = TrafficGenerator(
        HeatmapCycle(str(config["inference_id"]), int(config["patch_count"]), config.get("skip", [])),
        fetch,
        lambda: fetch(PURGE_PATH, None),
    )
    interval = 1.0 / float(config["pace_hz"])
    running = False
    announced = False
    window_opened = 0.0
    next_slot = 0.0
    last_started: float | None = None
    min_gap: float | None = None
    emit({"event": "ready"})
    while True:
        timeout = max(0.0, next_slot - time.perf_counter()) if running else None
        try:
            command, stamp = commands.get(timeout=timeout)
        except queue.Empty:
            command, stamp = "", 0.0
        if command == "quit":
            break
        if command == "run":
            generator.begin_window()
            running, announced = True, False
            window_opened = stamp
            next_slot = time.perf_counter()
            last_started = min_gap = None
        elif command == "pause":
            window = generator.window
            emit(
                {
                    "event": "paused",
                    "stats": {
                        "requests": window.requests,
                        "errors": window.errors,
                        "cycles": window.cycles,
                        "control_requests": window.control_requests,
                        "busy_s": round(window.busy_s, 6),
                        "window_s": round(stamp - window_opened, 6) if running else 0.0,
                        "min_start_gap_s": None if min_gap is None else round(min_gap, 6),
                    },
                }
            )
            running = False
        elif running:
            started = time.perf_counter()
            if last_started is not None:
                gap = started - last_started
                min_gap = gap if min_gap is None else min(min_gap, gap)
            last_started = started
            generator.step()
            next_slot = started + interval
            if not announced:
                announced = True
                emit({"event": "started"})
    return 0


class _Lines:
    """Newline-delimited reader over a child's stdout pipe, with a timeout and no read-ahead beyond the pipe."""

    def __init__(self, fd: int) -> None:
        self._fd = fd
        self._buffer = b""

    def readline(self, timeout: float) -> str:
        deadline = time.monotonic() + timeout
        while b"\n" not in self._buffer:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("a benchmark child process did not answer in time")
            ready, _, _ = select.select([self._fd], [], [], remaining)
            if not ready:
                continue
            chunk = os.read(self._fd, 65536)
            if not chunk:
                raise EOFError("a benchmark child process closed its output")
            self._buffer += chunk
        line, _, self._buffer = self._buffer.partition(b"\n")
        return line.decode("utf-8")


class _Child:
    """A benchmark child process (this script run with a child flag) with JSON-line messages in and out."""

    def __init__(self, flag: str, config: dict[str, Any]) -> None:
        self._stderr = tempfile.TemporaryFile()  # noqa: SIM115 - closed in close(); a file, so a chatty child never blocks on a full pipe
        self.proc = subprocess.Popen(
            [sys.executable, "-I", str(Path(__file__).resolve()), flag],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self._stderr,
            bufsize=0,
        )
        assert self.proc.stdin is not None and self.proc.stdout is not None
        self._lines = _Lines(self.proc.stdout.fileno())
        self.send(config)

    def send(self, payload: dict[str, Any]) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write((json.dumps(payload) + "\n").encode("utf-8"))

    def detail(self) -> str:
        self._stderr.seek(0)
        tail = self._stderr.read()[-800:].decode("utf-8", "replace").strip()
        return f"exit status {self.proc.poll()}; stderr tail: {tail or '(empty)'}"

    def read_event(self, expected: str, timeout: float = CHILD_TIMEOUT_S) -> dict[str, Any]:
        try:
            event = json.loads(self._lines.readline(timeout))
        except (TimeoutError, EOFError) as err:
            raise RuntimeError(f"{err} ({self.detail()})") from None
        if event.get("event") != expected:
            raise RuntimeError(f"expected a {expected!r} message from a benchmark child, got {event.get('event')!r}")
        return event

    def close(self, grace_s: float = 20.0) -> None:
        try:
            if self.proc.stdin is not None:
                self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(grace_s)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        finally:
            self._stderr.close()


class TrafficProcess:
    """The parent's handle on the traffic child: open a window, sample tiles, close it and read what it did."""

    def __init__(self, *, port: int, inference_id: str, patch_count: int, skip: Sequence[int], pace_hz: float) -> None:
        self._child = _Child(
            CHILD_TRAFFIC,
            {
                "port": port,
                "inference_id": inference_id,
                "patch_count": patch_count,
                "skip": sorted(skip),
                "pace_hz": pace_hz,
            },
        )
        self._child.read_event("ready")

    def start_window(self) -> None:
        self._child.send({"cmd": "run"})
        self._child.read_event("started")

    def end_window(self) -> dict[str, Any]:
        self._child.send({"cmd": "pause"})
        return self._child.read_event("paused")["stats"]

    def close(self) -> None:
        try:
            self._child.send({"cmd": "quit"})
        except OSError:
            pass
        self._child.close()


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind((LOOPBACK, 0))
        return int(probe.getsockname()[1])


def wait_until_healthy(port: int, child: _Child, timeout_s: float = CHILD_TIMEOUT_S) -> None:
    """Poll ``/api/health`` until the server child answers 200; fail loudly if it exits or never answers."""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if child.proc.poll() is not None:
            raise RuntimeError(f"the benchmark server process exited ({child.detail()})")
        probe = http.client.HTTPConnection(LOOPBACK, port, timeout=5)
        try:
            probe.request("GET", "/api/health")
            response = probe.getresponse()
            response.read()
            if response.status == 200:
                return
        except OSError:
            pass
        finally:
            probe.close()
        time.sleep(0.1)
    raise RuntimeError(f"the benchmark server process did not answer in {timeout_s:.0f} s ({child.detail()})")


class HttpSession:
    """One keep-alive HTTP connection to the benchmark server (the tile sampler's client)."""

    def __init__(self, port: int) -> None:
        self._connection = http.client.HTTPConnection(LOOPBACK, port, timeout=CHILD_TIMEOUT_S)

    def get(self, url: str) -> bytes:
        self._connection.request("GET", url)
        response = self._connection.getresponse()
        body = response.read()
        if response.status != 200:
            raise RuntimeError(f"GET failed with HTTP {response.status}")
        return body

    def close(self) -> None:
        self._connection.close()


def sample_tiles_http(session: HttpSession, slide_id: str, level: int, coords: Sequence[tuple[int, int]]) -> list[float]:
    """Latency (ms) of each distinct Deep Zoom tile request, in order."""
    latencies: list[float] = []
    for col, row in coords:
        started = time.perf_counter()
        session.get(f"/api/slides/{slide_id}/slide_files/{level}/{col}_{row}.jpeg")
        latencies.append((time.perf_counter() - started) * 1000)
    return latencies


# --------------------------------------------------------------------------------------
# Paired trials
# --------------------------------------------------------------------------------------


@dataclass
class TrialPlan:
    """The tile sets and the phase order of one paired trial."""

    trial: int
    order: str  # "idle_first" | "traffic_first"
    halves_swapped: bool
    idle: list[tuple[int, int]] = field(default_factory=list)
    traffic: list[tuple[int, int]] = field(default_factory=list)


def trial_plan(coords: Sequence[tuple[int, int]], trial: int, tiles: int) -> TrialPlan:
    """Tile sets and order of one trial; warm-up trials use negative numbers (-1, -2, ...).

    A trial takes a window of ``2 * tiles`` consecutive row-major tiles (windows follow each other and wrap around), puts
    alternate tiles of it in the idle set and the others in the traffic set, and shuffles both with fixed seeds, so the
    two sets carry the same mix of tissue and background. The order alternates every trial and the halves swap every
    second trial, so across four trials every combination of order and half occurs once.
    """
    size = 2 * tiles
    total = len(coords)
    if total < size:
        raise ValueError(f"the slide has {total} tiles at the sampled level, fewer than {size}")
    start = (trial * size) % total
    window = [coords[(start + offset) % total] for offset in range(size)]
    first, second = window[0::2], window[1::2]
    swapped = (trial // 2) % 2 == 1
    idle, traffic = (second, first) if swapped else (first, second)
    random.Random(TILE_SEED + 2 * trial).shuffle(idle)
    random.Random(TILE_SEED + 2 * trial + 1).shuffle(traffic)
    return TrialPlan(
        trial=trial,
        order="idle_first" if trial % 2 == 0 else "traffic_first",
        halves_swapped=swapped,
        idle=idle,
        traffic=traffic,
    )


def run_trial(
    session: HttpSession, traffic: TrafficProcess, slide_id: str, level: int, plan: TrialPlan
) -> dict[str, Any]:
    """One idle block and one traffic block of tiles, in the planned order; the traffic window wraps only its block."""
    result: dict[str, Any] = {"load_average_1m": round(os.getloadavg()[0], 2)}

    def idle_phase() -> None:
        result["idle"] = sample_tiles_http(session, slide_id, level, plan.idle)

    def traffic_phase() -> None:
        traffic.start_window()
        try:
            result["traffic"] = sample_tiles_http(session, slide_id, level, plan.traffic)
        finally:
            result["traffic_stats"] = traffic.end_window()

    if plan.order == "idle_first":
        idle_phase()
        traffic_phase()
    else:
        traffic_phase()
        idle_phase()
    return result


def _trial_row(plan: TrialPlan, result: dict[str, Any]) -> dict[str, Any]:
    idle, traffic = result["idle"], result["traffic"]
    stats = result["traffic_stats"]
    idle_p95, traffic_p95 = percentile95(idle), percentile95(traffic)
    window_s = stats["window_s"]
    return {
        "trial": plan.trial + 1,
        "order": plan.order,
        "halves_swapped": plan.halves_swapped,
        "idle_p50_ms": round(statistics.median(idle), 3),
        "idle_p95_ms": round(idle_p95, 3),
        "traffic_p50_ms": round(statistics.median(traffic), 3),
        "traffic_p95_ms": round(traffic_p95, 3),
        "ratio": round(traffic_p95 / idle_p95, 4),
        "traffic_requests": stats["requests"],
        "traffic_rate_hz": round(stats["requests"] / window_s, 2) if window_s > 0 else 0.0,
        "load_average_1m": result["load_average_1m"],
    }


TILE_SAMPLING = (
    "per trial one window of 2N consecutive row-major tiles (windows follow each other and wrap), alternate tiles idle "
    "and traffic, halves swapped every second trial, both shuffled with fixed seeds"
)


def measure_role(
    context: RoleContext,
    *,
    tiles: int,
    trials: int = DEFAULT_TRIALS,
    pace_hz: float = DEFAULT_PACE_HZ,
    warmup_pairs: int = WARMUP_PAIRS,
) -> dict[str, Any]:
    """One role's entry: endpoint cold/warm (in-process), then the paired trials against the server process (D-54 (a)).

    ``trials`` below :data:`MIN_TRIALS` is allowed here (the wiring tests use a handful); the CLI refuses it.
    """
    if trials < 1:
        raise ValueError("trials must be at least 1")
    if pace_hz <= 0:
        raise ValueError("pace_hz must be positive")
    client = context.client
    level, coords = tile_plan(client, context.slide_id, 2 * tiles)
    endpoints = measure_endpoints(client, context.inference_id)
    gallery = set(endpoints.pop("_gallery_indices"))

    port = free_port()
    server = _Child(
        CHILD_SERVE,
        {"data_dir": str(context.data_dir), "work_dir": str(context.work_dir), "tag": context.tag, "port": port},
    )
    session: HttpSession | None = None
    traffic: TrafficProcess | None = None
    idle_samples: list[list[float]] = []
    traffic_samples: list[list[float]] = []
    rows: list[dict[str, Any]] = []
    windows: list[dict[str, Any]] = []
    warmup_errors = 0
    try:
        wait_until_healthy(port, server)
        session = HttpSession(port)
        traffic = TrafficProcess(
            port=port, inference_id=context.inference_id, patch_count=context.patch_count, skip=gallery, pace_hz=pace_hz
        )
        for warmup in range(1, warmup_pairs + 1):
            warm = run_trial(session, traffic, context.slide_id, level, trial_plan(coords, -warmup, tiles))
            warmup_errors += warm["traffic_stats"]["errors"]
        load_start = round(os.getloadavg()[0], 2)
        for trial in range(trials):
            plan = trial_plan(coords, trial, tiles)
            result = run_trial(session, traffic, context.slide_id, level, plan)
            idle_samples.append(result["idle"])
            traffic_samples.append(result["traffic"])
            windows.append(result["traffic_stats"])
            rows.append(_trial_row(plan, result))
        load_end = round(os.getloadavg()[0], 2)
    finally:
        if traffic is not None:
            traffic.close()
        if session is not None:
            session.close()
        server.close()

    errors = sum(window["errors"] for window in windows) + warmup_errors
    if errors:
        raise RuntimeError(f"{errors} heatmap request(s) failed during the traffic phases")
    paired = paired_statistics(idle_samples, traffic_samples)
    window_total = sum(window["window_s"] for window in windows)
    requests = sum(window["requests"] for window in windows)
    gaps = [window["min_start_gap_s"] for window in windows if window["min_start_gap_s"] is not None]
    busy = min(sum(window["busy_s"] for window in windows) / window_total, 1.0) if window_total > 0 else 0.0
    cells = endpoints["attention_cells"]
    return {
        "honesty_level": context.honesty_level,
        "note": context.note,
        "patch_count": context.patch_count,
        "deep_zoom_level": level,
        "tile_sampling": TILE_SAMPLING,
        "tile_windows": {
            "available": len(coords) // (2 * tiles),
            "used": trials + warmup_pairs,
            "reused": (trials + warmup_pairs) * 2 * tiles > len(coords),
        },
        "tile_latency_idle": paired["idle"],
        "tile_latency_during_heatmap_traffic": paired["traffic"],
        "paired": {
            key: paired[key]
            for key in ("trials", "ratio", "ratio_ci95", "ratio_upper95", "per_trial_ratio", "fraction_trials_ratio_le_limit")
        },
        "trial_rows": rows,
        "traffic": {
            "target_pace_hz": pace_hz,
            "windows": len(windows),
            "requests": requests,
            "errors": errors,
            "cycles": sum(window["cycles"] for window in windows),
            "control_requests": sum(window["control_requests"] for window in windows),
            # requests per second of window; a short window counts the request that opens it, so on the 2 ms dense tile
            # (windows of about 0.25 s) this can read above the pace limit, which bounds the gap between starts instead
            "mean_rate_hz": round(requests / window_total, 2) if window_total > 0 else 0.0,
            "min_start_gap_ms": round(1000 * min(gaps), 2) if gaps else None,
            "busy_fraction": round(busy, 3),
        },
        "load_average_1m": {"start": load_start, "end": load_end},
        "endpoints": endpoints,
        "png_bytes": endpoints["heatmap_png"]["bytes"],
        "cells_bytes": {"raw": cells["raw_bytes"], "gzip": cells["gzip_bytes"]},
    }


def run_once(
    index: int,
    *,
    data_dir: Path,
    manifest_dir: Path,
    tiles: int,
    trials: int = DEFAULT_TRIALS,
    pace_hz: float = DEFAULT_PACE_HZ,
) -> dict[str, Any]:
    """One full measurement of both roles with fresh apps, caches and temporary directories."""
    load = competing_load()
    entries: dict[str, Any] = {}
    gates: dict[str, Any] = {}
    with tempfile.TemporaryDirectory(prefix="heatmap_overhead_") as tmp:
        work = Path(tmp)
        with open_cmu1(data_dir, manifest_dir, work) as context:
            entries[ROLE_CMU1] = measure_role(context, tiles=tiles, trials=trials, pace_hz=pace_hz)
        with open_dense(work) as context:
            entries[ROLE_DENSE] = measure_role(context, tiles=tiles, trials=trials, pace_hz=pace_hz)
    for role in ROLES:
        entry = entries[role]
        gates[role] = evaluate_gates(
            entry["tile_latency_idle"]["p95_ms"],
            entry["tile_latency_during_heatmap_traffic"]["p95_ms"],
            ratio_upper=entry["paired"]["ratio_upper95"],
        )
    # Only the CMU-1 slide is the Phase 3 slide: the baseline comparison does not apply to the dense fixture.
    gates[ROLE_DENSE]["comparable"] = None
    return {"run": index, "entries": entries, "gates": gates, "competing_load": load}


# --------------------------------------------------------------------------------------
# Result
# --------------------------------------------------------------------------------------


def method_block(*, tiles: int, trials: int, pace_hz: float) -> dict[str, Any]:
    """The measurement method as it was run, recorded in the JSON (D-54 (a) as amended by the user on 2026-10-20)."""
    return {
        "id": METHOD_ID,
        "amends": "Phase 10 CONTEXT D-54 (a); the three parts the user selected, user-authored 2026-10-20",
        "amendment_parts": [
            "separate server and client processes (uvicorn server, http.client sampler, separate traffic process)",
            "paced viewer-like heatmap traffic with cold overviews every cycle (10-REVIEW WR-01)",
            "at least 20 interleaved paired trials and an interval rule for the verdict",
        ],
        "not_amended": [
            "the 1.10 ratio limit (both roles)",
            "the roadmap success-criterion sentence",
            "no absolute millisecond budget for the dense role (offered and declined)",
        ],
        "verdict_rule": "ratio_met when the upper 95 % bootstrap bound of the pooled p95 ratio is at most 1.10",
        "ratio_estimator": "p95 of all traffic-phase tile latencies / p95 of all idle-phase tile latencies, pooled over the trials",
        "percentile": "p95 = sorted(latencies)[int(0.95 * (n - 1))], as the Phase 3 sampler",
        "bootstrap": {
            "unit": "trial (a trial's idle and traffic samples stay together)",
            "resamples": BOOTSTRAP_RESAMPLES,
            "seed": BOOTSTRAP_SEED,
            "interval": BOOTSTRAP_INTERVAL,
        },
        "trials": trials,
        "warmup_pairs": WARMUP_PAIRS,
        "tiles_per_phase": tiles,
        "trial_design": "idle block and traffic block per trial, order alternating, tile halves swapped every second trial",
        "server": "the app under uvicorn in its own process; a benchmark-only purge route exists only in that process",
        "sampler": "http.client with keep-alive, one request at a time, in the harness process",
        "traffic": (
            "a third process walking summary, heatmap PNG, cells (gzip), heatmap and original overview and 12 patch "
            "thumbnails per cycle, cold overviews each cycle, requests started at least 1/pace apart "
            "(traffic.min_start_gap_ms records the smallest gap)"
        ),
        "pace_hz": pace_hz,
        "per_trial_raw_latencies_stored": False,
    }


def build_result(
    runs: list[dict[str, Any]],
    *,
    selected: int,
    tiles: int,
    max_runs: int,
    hardware: dict[str, Any],
    trials: int = DEFAULT_TRIALS,
    pace_hz: float = DEFAULT_PACE_HZ,
) -> dict[str, Any]:
    """The ``heatmap-overhead/1.1`` document: the method, the selected run's entries and gates, every run, the hardware."""
    chosen = runs[selected]
    return {
        "schema": HEATMAP_OVERHEAD_SCHEMA,
        "baseline_p95_ms": BASELINE_P95_MS,
        "baseline_ref": BASELINE_REF,
        "method": method_block(tiles=tiles, trials=trials, pace_hz=pace_hz),
        "tiles": tiles,
        "trials": trials,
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
    parser.add_argument("--trials", type=int, default=DEFAULT_TRIALS, help=f"interleaved paired trials per role, at least {MIN_TRIALS} (default %(default)s)")
    parser.add_argument("--pace-hz", type=float, default=DEFAULT_PACE_HZ, help="upper limit of heatmap requests per second (default %(default)s)")
    parser.add_argument("--output", type=Path, default=Path(DEFAULT_OUTPUT), help="output JSON (default %(default)s)")
    parser.add_argument("--max-runs", type=int, default=DEFAULT_MAX_RUNS, help="total runs when the baseline comparison fails (default %(default)s)")
    return parser


def _describe(run: dict[str, Any]) -> str:
    parts = []
    for role in ROLES:
        gate = run["gates"][role]
        parts.append(
            f"{role}: idle p95 {gate['idle_p95_ms']} ms, traffic p95 {gate['traffic_p95_ms']} ms, "
            f"ratio {gate['ratio']:.3f} (upper 95 % bound {gate.get('ratio_upper95')}), "
            f"ratio_met {gate['ratio_met']}, comparable {gate['comparable']}"
        )
    return "; ".join(parts)


def main(argv: Sequence[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    # The benchmark runs two copies of itself as children (server, traffic); the flags are internal, not in --help.
    if arguments[:1] == [CHILD_SERVE]:
        return serve_child_main(sys.stdin)
    if arguments[:1] == [CHILD_TRAFFIC]:
        protocol_out, sys.stdout = sys.stdout, sys.stderr  # nothing but protocol lines may reach the parent's pipe
        return traffic_child_main(sys.stdin, protocol_out)
    args = build_parser().parse_args(arguments)
    if args.tiles < 1:
        raise SystemExit("--tiles must be at least 1")
    if args.trials < MIN_TRIALS:
        raise SystemExit(f"--trials must be at least {MIN_TRIALS} (the amended D-54 rule)")
    if not args.pace_hz > 0:
        raise SystemExit("--pace-hz must be positive")
    if args.max_runs < 1:
        raise SystemExit("--max-runs must be at least 1")
    data_dir = resolve_path(args.data_dir) if args.data_dir is not None else raw_data_dir()
    manifest_dir = resolve_path(args.manifest)
    output = resolve_path(args.output)
    if not manifest_dir.is_dir():
        raise SystemExit("--manifest is not a directory")

    def once(index: int) -> dict[str, Any]:
        run = run_once(
            index,
            data_dir=data_dir,
            manifest_dir=manifest_dir,
            tiles=args.tiles,
            trials=args.trials,
            pace_hz=args.pace_hz,
        )
        print(f"run {index}: {_describe(run)}", flush=True)
        return run

    runs, selected = collect_runs(once, args.max_runs)
    result = build_result(
        runs,
        selected=selected,
        tiles=args.tiles,
        max_runs=args.max_runs,
        hardware=hardware_block(),
        trials=args.trials,
        pace_hz=args.pace_hz,
    )
    write_result(result, output)
    print(f"baseline_comparable {result['baseline_comparable']}; wrote {relative_to_repo(output)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
