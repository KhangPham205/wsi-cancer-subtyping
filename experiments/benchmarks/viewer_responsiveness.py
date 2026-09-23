"""Measure Deep Zoom tile latency with and without a running AI worker job.

Copies a real Phase 2 manifest into a temporary processed directory (so the
feature extraction is cold and the application's cache is untouched), starts
the backend in-process with the job dispatcher enabled, and samples tile
latency for distinct, uncached tiles before and during the extraction job.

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
import tempfile
import time
from pathlib import Path

from app.core.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient


def sample_tiles(client, sid, level, coords, until=None):
    """Request distinct tiles; with ``until``, keep going until it returns True."""
    lat = []
    for col, row in coords:
        if until is not None and until():
            break
        t0 = time.perf_counter()
        r = client.get(f"/api/slides/{sid}/slide_files/{level}/{col}_{row}.jpeg")
        lat.append((time.perf_counter() - t0) * 1000)
        assert r.status_code == 200, r.text
    lat.sort()
    return {"n": len(lat), "p50_ms": round(statistics.median(lat), 2),
            "p95_ms": round(lat[int(0.95 * (len(lat) - 1))], 2), "max_ms": round(lat[-1], 2)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", required=True, type=Path)
    ap.add_argument("--manifest", required=True, type=Path)
    ap.add_argument("--weights-dir", required=True, type=Path)
    ap.add_argument("--tiles", type=int, default=100, help="idle-phase sample size")
    ap.add_argument("--output", type=Path, default=Path("perf_results/phase3_viewer_responsiveness.json"))
    args = ap.parse_args()

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        slide_id = args.manifest.parent.name
        shutil.copytree(args.manifest, tmp / "processed" / slide_id / args.manifest.name)
        settings = Settings(
            data_dir=args.data_dir.resolve(), processed_dir=tmp / "processed", jobs_dir=tmp / "jobs",
            models_dir=tmp / "models", encoder_weights_dir=args.weights_dir.resolve(),
            ai_worker_enabled=True, openslide_cache_bytes=0,
        )
        with TestClient(create_app(settings)) as c:
            dzi = c.get(f"/api/slides/{slide_id}/slide.dzi").text
            meta = c.get(f"/api/slides/{slide_id}").json()
            max_level = math.ceil(math.log2(max(meta["width"], meta["height"])))
            level = max_level - 1  # half resolution: real decoding work per tile
            cols = math.ceil(meta["width"] / 2 / 254)
            rows = math.ceil(meta["height"] / 2 / 254)
            coords = [(c_, r_) for r_ in range(rows) for c_ in range(cols)]
            idle_coords, busy_coords = coords[: args.tiles], coords[args.tiles:]

            idle = sample_tiles(c, slide_id, level, idle_coords)
            job = c.post(f"/api/slides/{slide_id}/features/extract",
                         json={"extraction_id": args.manifest.name}).json()["job"]
            while c.get(f"/api/jobs/{job['job_id']}").json()["stage"] != "feature_extraction":
                time.sleep(0.05)
            job_url = f"/api/jobs/{job['job_id']}"
            done = lambda: c.get(job_url).json()["status"] in ("completed", "failed")  # noqa: E731
            busy = sample_tiles(c, slide_id, level, busy_coords, until=done)
            while not done():
                time.sleep(0.25)
            final = c.get(job_url).json()

    report = {
        "slide_id": slide_id, "deep_zoom_level": level, "dzi_bytes": len(dzi),
        "tile_latency_idle": idle, "tile_latency_during_feature_extraction": busy,
        "busy_sampling": "distinct tiles requested continuously from job start until job completion",
        "job_status": final["status"], "job_runtime": (final.get("result") or {}).get("runtime"),
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2))
    print(json.dumps({k: v for k, v in report.items() if k != "job_runtime"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
