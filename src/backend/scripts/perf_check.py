"""Phase 1 performance check: measure metadata + tile latency, concurrency, RSS.

Self-contained: generates a synthetic pyramidal WSI in a temp dir, spawns the
FastAPI backend via uvicorn, measures real HTTP latency with httpx, reports a
JSON summary, and tears the backend down.

Usage: python scripts/perf_check.py [--base 4096] [--port 8000]
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

BACKEND_DIR = Path(__file__).resolve().parent.parent
VENV_PY = BACKEND_DIR / ".venv" / "bin" / "python"
sys.path.insert(0, str(BACKEND_DIR / "scripts"))
from make_synthetic_wsi import make_pyramidal_tiff  # noqa: E402


def p95(values: list[float]) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    return s[min(len(s) - 1, int(len(s) * 0.95))]


def read_rss_mb(pid: int) -> int | None:
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) // 1024  # kB -> MB
    except OSError:
        return None
    return None


def wait_for_health(client: httpx.Client, timeout: float = 30.0) -> None:
    start = time.time()
    while time.time() - start < timeout:
        try:
            if client.get("/api/health", timeout=2).status_code == 200:
                return
        except Exception:
            pass
        time.sleep(0.3)
    raise RuntimeError("backend did not become healthy in time")


def time_n(fn, n: int) -> list[float]:
    out = []
    for _ in range(n):
        t0 = time.perf_counter()
        fn()
        out.append((time.perf_counter() - t0) * 1000)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", type=int, default=4096)
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()

    tmp = Path(tempfile.mkdtemp(prefix="wsi-perf-"))
    make_pyramidal_tiff(tmp / "perf_sample.tif", base=args.base, num_levels=4)

    env = os.environ.copy()
    env["WSI_DATA_DIR"] = str(tmp)
    env["WSI_MAX_OPEN_SLIDES"] = "4"
    env["WSI_OPENSILIDE_CACHE_BYTES"] = "134217728"

    proc = subprocess.Popen(
        [str(VENV_PY), "-m", "uvicorn", "app.main:app", "--port", str(args.port), "--no-access-log"],
        cwd=str(BACKEND_DIR),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base_url = f"http://localhost:{args.port}"
    result: dict = {}
    try:
        with httpx.Client(base_url=base_url, timeout=15) as c:
            wait_for_health(c)
            slides = c.get("/api/slides").json()
            if not slides:
                raise RuntimeError("no slides discovered")
            sid = slides[0]["slide_id"]

            meta_times = time_n(lambda: c.get(f"/api/slides/{sid}"), 20)
            meta = c.get(f"/api/slides/{sid}").json()
            w, h = meta["width"], meta["height"]
            top = math.ceil(math.log2(max(w, h))) + 1

            tiles: dict = {}
            for name, lvl in {"low (0)": 0, "mid": top // 2, "high (top-1)": top - 1}.items():
                url = f"/api/slides/{sid}/slide_files/{lvl}/0_0.jpeg"
                r = c.get(url)
                if r.status_code != 200:
                    tiles[name] = {"status": r.status_code}
                    continue
                cold = time.perf_counter()
                c.get(url)
                cold_ms = (time.perf_counter() - cold) * 1000
                warm = time_n(lambda u=url: c.get(u), 30)
                tiles[name] = {
                    "cold_ms": round(cold_ms, 2),
                    "warm_mean_ms": round(statistics.mean(warm), 2),
                    "warm_p95_ms": round(p95(warm), 2),
                    "jpeg_bytes": len(r.content),
                }

            concurrency: dict = {}
            high_urls = [
                f"/api/slides/{sid}/slide_files/{top - 1}/{col}_{row}.jpeg"
                for col in range(6)
                for row in range(6)
            ]
            for n in (8, 16):
                urls = (high_urls * (n // len(high_urls) + 1))[: max(n, 16)]
                t0 = time.perf_counter()
                with httpx.Client(base_url=base_url, timeout=15) as cc:
                    with concurrent.futures.ThreadPoolExecutor(max_workers=n) as ex:
                        futs = [ex.submit(lambda u=u: cc.get(u)) for u in urls]
                        resp = [f.result() for f in futs]
                dur = time.perf_counter() - t0
                ok = sum(1 for r in resp if r.status_code == 200)
                concurrency[f"{n}_workers"] = {
                    "requests": len(resp),
                    "ok": ok,
                    "wall_s": round(dur, 3),
                    "rps": round(len(resp) / dur, 1) if dur > 0 else 0,
                }

            result = {
                "slide": {"slide_id": sid, "width": w, "height": h, "native_levels": meta["level_count"]},
                "metadata_ms": {"mean": round(statistics.mean(meta_times), 2), "p95": round(p95(meta_times), 2)},
                "tiles": tiles,
                "concurrency": concurrency,
                "backend_rss_mb": read_rss_mb(proc.pid),
            }
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()

    print(json.dumps(result, indent=2))
    out = BACKEND_DIR.parent.parent / "perf_results" / "phase1.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2))
    print(f"\nwrote {out}")


if __name__ == "__main__":
    main()
