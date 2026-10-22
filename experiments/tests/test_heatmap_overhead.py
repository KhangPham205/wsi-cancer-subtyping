"""Phase 10 (10-26, D-54, R-43): the tile-latency benchmark script's gate maths, privacy refusal and structure.

Nothing here is a measurement. The wiring smoke runs the amended instrument (uvicorn server process, sampler, traffic
process) on a tiny synthetic slide with a handful of tiles and two trials, only to prove that the three processes talk to
each other; the timed run that produces ``heatmap_overhead.json`` is a separate step, alone on the machine. Every output
lands in a tmp dir; no identifier appears in an assertion message.
"""

from __future__ import annotations

import importlib.util
import itertools
import json
import random
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar

import pytest
from wsi_ai.inference.synthetic_fixture import write_synthetic_manifest
from wsi_ai.privacy import scan_public_payload

EXPERIMENTS = Path(__file__).resolve().parents[1]
SCRIPT = EXPERIMENTS / "benchmarks" / "heatmap_overhead.py"
SCRIPTS_DIR = EXPERIMENTS.parent / "src" / "backend" / "scripts"


def _load_module():
    spec = importlib.util.spec_from_file_location("heatmap_overhead_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def ho():
    return _load_module()


# --------------------------------------------------------------------------- gate maths
def test_evaluate_gates_ratio(ho) -> None:
    assert ho.evaluate_gates(11.0, 12.0)["ratio_met"] is True  # 12.0 <= 1.10 * 11.0 = 12.1
    assert ho.evaluate_gates(11.0, 12.2)["ratio_met"] is False
    gates = ho.evaluate_gates(10.0, 11.0)
    assert gates["ratio_met"] is True  # exactly 1.10 x passes
    assert gates["ratio"] == pytest.approx(1.1)
    assert gates["ratio_limit"] == 1.10
    assert gates["idle_p95_ms"] == 10.0 and gates["traffic_p95_ms"] == 11.0


@pytest.mark.parametrize(
    ("idle", "comparable"),
    [(9.12, True), (9.0, False), (13.68, True), (13.7, False), (11.4, True)],
)
def test_evaluate_gates_comparability(ho, idle: float, comparable: bool) -> None:
    gates = ho.evaluate_gates(idle, idle)
    assert gates["comparable"] is comparable
    assert gates["baseline_p95_ms"] == 11.4
    assert gates["comparable_range_ms"] == [9.12, 13.68]


def test_evaluate_gates_custom_baseline(ho) -> None:
    assert ho.evaluate_gates(20.0, 20.0, baseline_p95=20.0)["comparable"] is True
    assert ho.evaluate_gates(11.4, 11.4, baseline_p95=20.0)["comparable"] is False


def test_evaluate_gates_rejects_nonpositive_idle(ho) -> None:
    with pytest.raises(ValueError):
        ho.evaluate_gates(0.0, 1.0)


def test_evaluate_gates_uses_the_upper_bound_when_given(ho) -> None:
    """Amended D-54 (a): the verdict is the upper 95 % bootstrap bound, not the point estimate."""
    point = ho.evaluate_gates(10.0, 10.5)
    assert point["ratio_met"] is True and point["ratio_rule"] == "point estimate <= limit"
    # a good point estimate with a wide interval does not pass
    wide = ho.evaluate_gates(10.0, 10.5, ratio_upper=1.12)
    assert wide["ratio_met"] is False and wide["ratio"] == pytest.approx(1.05) and wide["ratio_upper95"] == 1.12
    assert wide["ratio_rule"] == "upper 95 % bootstrap bound of the pooled ratio <= limit"
    # a point estimate above the limit never passes either
    assert ho.evaluate_gates(10.0, 11.5, ratio_upper=1.20)["ratio_met"] is False
    assert ho.evaluate_gates(10.0, 10.5, ratio_upper=1.10)["ratio_met"] is True  # exactly the limit passes
    assert ho.evaluate_gates(10.0, 10.5, ratio_upper=1.0999)["ratio_met"] is True
    assert ho.evaluate_gates(10.0, 10.5, ratio_upper=1.1001)["ratio_met"] is False
    assert ho.RATIO_LIMIT == 1.10  # the limit itself is not amended


# --------------------------------------------------------------------------- paired statistics
def _trials(rng: random.Random, count: int, traffic_factor: float, n: int = 100) -> tuple[list, list]:
    idle = [[rng.lognormvariate(2.3, 0.06) for _ in range(n)] for _ in range(count)]
    traffic = [[rng.lognormvariate(2.3, 0.06) * traffic_factor for _ in range(n)] for _ in range(count)]
    return idle, traffic


def test_percentile95_is_the_phase3_definition(ho) -> None:
    values = [float(v) for v in range(100, 0, -1)]  # 1..100 in descending order
    assert ho.percentile95(values) == 95.0  # sorted()[int(0.95 * 99)] = [94] = 95
    assert ho.percentile95([3.0]) == 3.0
    with pytest.raises(ValueError):
        ho.percentile95([])


def test_paired_statistics_ratio_interval_and_determinism(ho) -> None:
    idle, traffic = _trials(random.Random(7), 20, 1.04)
    stats = ho.paired_statistics(idle, traffic, resamples=400)
    assert stats["trials"] == 20
    assert stats["idle"]["n"] == stats["traffic"]["n"] == 2000
    assert stats["ratio"] == pytest.approx(stats["traffic"]["p95_ms"] / stats["idle"]["p95_ms"], abs=1e-4)
    low, high = stats["ratio_ci95"]
    assert low <= stats["ratio"] <= high
    assert stats["ratio_upper95"] == high
    assert 1.0 < stats["ratio"] < 1.10 and high < 1.12
    assert ho.paired_statistics(idle, traffic, resamples=400) == stats  # fixed seed, same data, same interval
    other = ho.paired_statistics(idle, traffic, resamples=400, seed=ho.BOOTSTRAP_SEED + 1)
    assert other["ratio"] == stats["ratio"]  # the point estimate does not depend on the seed
    spread = stats["per_trial_ratio"]
    assert spread["min"] <= spread["q25"] <= spread["median"] <= spread["q75"] <= spread["max"]
    assert 0.0 <= stats["fraction_trials_ratio_le_limit"] <= 1.0


def test_paired_statistics_separates_an_inflated_tail_from_none(ho) -> None:
    rng = random.Random(11)
    none = ho.paired_statistics(*_trials(rng, 20, 1.0), resamples=400)
    inflated = ho.paired_statistics(*_trials(rng, 20, 1.25), resamples=400)
    assert none["ratio_ci95"][0] < 1.0 < none["ratio_ci95"][1]  # idle against idle: the interval straddles 1
    assert inflated["ratio_ci95"][0] > 1.10  # a real +25 % tail is clearly above the limit
    assert ho.evaluate_gates(1.0, inflated["ratio"], ratio_upper=inflated["ratio_upper95"])["ratio_met"] is False


def test_bootstrap_resamples_whole_trials(ho) -> None:
    # trial 0 has a huge traffic tail and the others none: the interval must be wide, a pooled-sample bootstrap would not be
    idle = [[10.0] * 100 for _ in range(20)]
    traffic = [[10.0] * 100 for _ in range(20)]
    traffic[0] = [30.0] * 100
    low, high = ho.bootstrap_pooled_ratio(idle, traffic, resamples=400)
    assert low == 1.0 and high >= 3.0  # a resample that holds trial 0 twice or more has its p95 at 30 ms
    with pytest.raises(ValueError):
        ho.bootstrap_pooled_ratio(idle, traffic[:-1])
    with pytest.raises(ValueError):
        ho.bootstrap_pooled_ratio([], [])


def test_trial_plan_balances_order_halves_and_tiles(ho) -> None:
    coords = [(col, row) for row in range(30) for col in range(30)]  # 900 tiles
    tiles = 100
    plans = [ho.trial_plan(coords, trial, tiles) for trial in range(20)]
    assert sum(plan.order == "idle_first" for plan in plans) == 10
    combos = {(plan.order, plan.halves_swapped) for plan in plans}
    assert len(combos) == 4
    for combo in combos:
        assert sum((plan.order, plan.halves_swapped) == combo for plan in plans) == 5
    for plan in plans:
        assert len(plan.idle) == len(plan.traffic) == tiles
        assert not set(plan.idle) & set(plan.traffic)  # disjoint within a trial
        assert len(set(plan.idle)) == tiles
    # windows follow each other until the slide runs out, then wrap
    assert set(plans[0].idle) | set(plans[0].traffic) == set(coords[0:200])
    assert set(plans[1].idle) | set(plans[1].traffic) == set(coords[200:400])
    assert set(plans[4].idle) | set(plans[4].traffic) == set(coords[800:900] + coords[0:100])
    # the same trial always gives the same sets (fixed seeds); warm-up trials use negative numbers
    assert ho.trial_plan(coords, 3, tiles).idle == plans[3].idle
    warm = ho.trial_plan(coords, -1, tiles)
    assert len(warm.idle) == len(warm.traffic) == tiles
    with pytest.raises(ValueError):
        ho.trial_plan(coords[:150], 0, tiles)


# --------------------------------------------------------------------------- traffic cycle and generator
def test_heatmap_cycle_is_the_d54_cycle(ho) -> None:
    cycle = ho.HeatmapCycle("inf_x", patch_count=200, skip={66, 67})
    first = cycle.next_cycle()
    assert len(first) == ho.HeatmapCycle.REQUESTS == 17
    urls = [url for url, _ in first]
    base = "/api/inference/inf_x"
    assert urls[0].startswith(f"{base}/attention/summary?k=8&bottom=4")
    assert urls[1] == f"{base}/heatmap.png"
    assert urls[2] == f"{base}/attention/cells" and first[2][1] == {"Accept-Encoding": "gzip"}
    assert urls[3] == f"{base}/overview.jpg?variant=heatmap&max_size=2048"
    assert urls[4] == f"{base}/overview.jpg?variant=original&max_size=2048"
    patches = [int(url.split("/patches/")[1].split("/")[0]) for url in urls[5:]]
    assert len(patches) == 12 and len(set(patches)) == 12 and not {66, 67} & set(patches)
    second = cycle.next_cycle()
    assert [url for url, _ in second][3].endswith("max_size=1984")  # the size walk continues, largest first
    later = [int(url.split("/patches/")[1].split("/")[0]) for url, _ in second[5:]]
    assert not set(later) & set(patches)  # twelve new patches every cycle
    assert ho.OVERVIEW_SIZES[0] == 2048 and ho.OVERVIEW_SIZES[-1] == 256


def test_traffic_generator_purges_at_the_start_of_every_cycle(ho) -> None:
    """10-REVIEW WR-01: each cycle opens with the purge, so its overview reads reach the slide again."""
    log: list[str] = []
    cycle = ho.HeatmapCycle("inf", patch_count=100, skip=set())

    def fetch(url: str, headers=None) -> int:
        log.append("get")
        return 200

    def purge() -> int:
        log.append("purge")
        return 200

    generator = ho.TrafficGenerator(cycle, fetch, purge)
    generator.begin_window()
    per_cycle = ho.HeatmapCycle.REQUESTS
    for _ in range(per_cycle * 3):
        generator.step()
    assert log.count("purge") == 3
    for start in range(0, len(log), per_cycle + 1):
        assert log[start] == "purge"
        assert log[start + 1 : start + 1 + per_cycle] == ["get"] * per_cycle
    window = generator.window
    assert (window.requests, window.cycles, window.control_requests, window.errors) == (per_cycle * 3, 3, 3, 0)

    # a window that ends mid-cycle hands the rest of the cycle to the next window: no purge in between
    generator.begin_window()
    generator.step()  # opens cycle 4: the purge, then the summary
    assert generator.window.control_requests == 1 and generator.window.cycles == 0
    generator.begin_window()
    generator.step()  # the PNG: the same cycle continues, no purge
    assert generator.window.control_requests == 0 and generator.window.requests == 1 and generator.window.cycles == 0


def test_traffic_generator_counts_failures(ho) -> None:
    def fetch(url: str, headers=None) -> int:
        if "heatmap.png" in url:
            raise OSError("boom")
        return 500 if "attention/cells" in url else 200

    generator = ho.TrafficGenerator(ho.HeatmapCycle("inf", 100), fetch, lambda: 404)
    generator.begin_window()
    for _ in range(ho.HeatmapCycle.REQUESTS):
        generator.step()
    assert generator.window.errors == 3  # the purge (404), the PNG (exception) and the cells (500)
    assert generator.window.requests == ho.HeatmapCycle.REQUESTS


class _StubHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    wbufsize = 65536  # headers and body leave in one send, so Nagle and delayed ACKs cannot slow the stub to 25 requests/s
    disable_nagle_algorithm = True
    seen: ClassVar[list[tuple[float, str]]] = []

    def do_GET(self) -> None:
        type(self).seen.append((time.perf_counter(), self.path))
        body = b"ok"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args) -> None:
        pass


def test_traffic_child_protocol_pacing_and_windows(ho) -> None:
    """The traffic process obeys run/pause, paces its requests, keeps its place in the cycle across windows, and quits."""
    handler = type("Handler", (_StubHandler,), {"seen": []})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    pace_hz = 40.0
    child = ho._Child(
        ho.CHILD_TRAFFIC,
        {"port": server.server_address[1], "inference_id": "inf_t", "patch_count": 500, "skip": [], "pace_hz": pace_hz},
    )
    try:
        child.read_event("ready")
        assert handler.seen == []  # nothing runs before the first window
        child.send({"cmd": "run"})
        child.read_event("started")
        time.sleep(0.5)
        child.send({"cmd": "pause"})
        first = child.read_event("paused")["stats"]
        count_after_first = len(handler.seen)
        time.sleep(0.3)
        assert len(handler.seen) == count_after_first  # nothing runs between windows
        assert first["errors"] == 0 and first["requests"] >= 10
        # requests started at most pace_hz per second (a small margin for the window edges)
        assert first["requests"] / first["window_s"] <= pace_hz * 1.15
        assert first["min_start_gap_s"] >= (1.0 / pace_hz) * 0.95  # the pace limit is on the gap between starts
        paths = [path for _, path in handler.seen]
        assert paths[0] == ho.PURGE_PATH  # the cycle opens with the purge
        assert paths[1].startswith("/api/inference/inf_t/attention/summary")
        assert paths[2].endswith("/heatmap.png")
        # a heatmap request starts at least 1/pace apart (the purge is a control request and is not paced)
        starts = [stamp for stamp, path in handler.seen if path != ho.PURGE_PATH]
        assert min(b - a for a, b in itertools.pairwise(starts)) >= (1.0 / pace_hz) * 0.8

        child.send({"cmd": "run"})
        child.read_event("started")
        time.sleep(0.2)
        child.send({"cmd": "pause"})
        second = child.read_event("paused")["stats"]
        assert second["requests"] >= 1 and second["errors"] == 0
        resumed = [path for _, path in handler.seen][count_after_first:]
        # the second window continues the cycle where the first one stopped: no purge until a cycle has finished
        done_in_first = first["requests"]
        if done_in_first % ho.HeatmapCycle.REQUESTS != 0:
            assert resumed[0] != ho.PURGE_PATH
        child.send({"cmd": "quit"})
        assert child.proc.wait(30) == 0
    finally:
        child.close()
        server.shutdown()
        server.server_close()


# --------------------------------------------------------------------------- re-run policy
def _fake_run(comparable: bool, ratio_met: bool = True) -> dict:
    return {
        "entries": {"cmu1": {}, "dense": {}},
        "gates": {
            "cmu1": {"comparable": comparable, "ratio_met": ratio_met},
            "dense": {"comparable": None, "ratio_met": True},
        },
        "competing_load": {"load_average_1m": 0.1},
    }


def test_collect_runs_stops_at_first_comparable_run(ho) -> None:
    calls = []

    def run_once(index: int) -> dict:
        calls.append(index)
        return _fake_run(comparable=index == 2)

    runs, selected = ho.collect_runs(run_once, max_runs=3)
    assert calls == [1, 2]
    assert len(runs) == 2 and selected == 1  # the second run, zero-based


def test_collect_runs_gives_up_after_max_runs(ho) -> None:
    runs, selected = ho.collect_runs(lambda index: _fake_run(comparable=False), max_runs=3)
    assert len(runs) == 3
    assert selected == 2  # the last run: selection never looks at the ratio gate


def test_collect_runs_selection_ignores_the_ratio_gate(ho) -> None:
    runs, selected = ho.collect_runs(lambda index: _fake_run(comparable=True, ratio_met=False), max_runs=3)
    assert len(runs) == 1 and selected == 0


def test_collect_runs_validates_max_runs(ho) -> None:
    with pytest.raises(ValueError):
        ho.collect_runs(lambda index: _fake_run(True), max_runs=0)


# --------------------------------------------------------------------------- result and privacy
def _result(ho, **overrides):
    runs = [_fake_run(comparable=True)]
    runs[0]["entries"]["cmu1"] = {"honesty_level": "REAL-VERIFIED"}
    runs[0]["entries"]["dense"] = {"honesty_level": "SYNTHETIC-TESTED"}
    result = ho.build_result(runs, selected=0, tiles=100, max_runs=3, hardware={"cpu_count": 8})
    result.update(overrides)
    return result


def test_build_result_shape(ho) -> None:
    result = _result(ho)
    assert result["schema"] == "heatmap-overhead/1.1" == ho.HEATMAP_OVERHEAD_SCHEMA
    assert result["baseline_p95_ms"] == 11.4
    assert result["baseline_ref"] == "Phase 3 report, tile latency section"
    assert set(result["entries"]) == {"cmu1", "dense"}
    assert set(result["gates"]) == {"cmu1", "dense"}
    assert result["baseline_comparable"] is True
    assert result["runs"] and result["selected_run"] == 1
    assert result["hardware"] == {"cpu_count": 8}
    assert scan_public_payload(result, forbid_internal_ids=True) == []


def test_build_result_records_the_amended_method(ho) -> None:
    method = _result(ho)["method"]
    assert method["id"] == ho.METHOD_ID
    assert method["trials"] == ho.DEFAULT_TRIALS == 20 and method["warmup_pairs"] == ho.WARMUP_PAIRS
    assert method["pace_hz"] == ho.DEFAULT_PACE_HZ == 15.0
    assert method["tiles_per_phase"] == 100
    assert method["bootstrap"]["resamples"] == ho.BOOTSTRAP_RESAMPLES and method["bootstrap"]["seed"] == ho.BOOTSTRAP_SEED
    assert "upper 95 % bootstrap bound" in method["verdict_rule"] and "1.10" in method["verdict_rule"]
    assert len(method["amendment_parts"]) == 3
    assert any("1.10" in item for item in method["not_amended"])
    assert any("dense" in item for item in method["not_amended"])
    custom = ho.build_result([_fake_run(True)], selected=0, tiles=50, max_runs=2, hardware={}, trials=30, pace_hz=12.5)
    assert custom["trials"] == 30 and custom["method"]["trials"] == 30 and custom["method"]["pace_hz"] == 12.5


def test_build_result_baseline_comparable_false(ho) -> None:
    runs = [_fake_run(comparable=False) for _ in range(3)]
    result = ho.build_result(runs, selected=2, tiles=100, max_runs=3, hardware={})
    assert result["baseline_comparable"] is False


def test_refuses_to_write_identifiers(ho, tmp_path: Path) -> None:
    output = tmp_path / "out" / "heatmap_overhead.json"
    leaking = _result(ho, note="slide_0123456789abcdef")
    with pytest.raises(ho.PrivacyRefusal) as err:
        ho.write_result(leaking, output)
    assert "slide_0123456789abcdef" not in str(err.value)  # pointers and kinds only
    assert not output.exists()
    assert not list(output.parent.glob("*"))  # no partial or temporary file either


@pytest.mark.parametrize("payload", ["inf_0123456789abcdef", "ext_0123456789abcdef", "job_0123456789abcdef"])
def test_refuses_every_internal_id_kind(ho, tmp_path: Path, payload: str) -> None:
    output = tmp_path / "heatmap_overhead.json"
    with pytest.raises(ho.PrivacyRefusal):
        ho.write_result(_result(ho, note=payload), output)
    assert not output.exists()


def test_refuses_data_paths_and_barcodes(ho, tmp_path: Path) -> None:
    output = tmp_path / "heatmap_overhead.json"
    for payload in ("data/processed/slide_x", "/home/user/data/raw/x.svs", "TCGA" + "-AB-1234-01Z-00-DX1"):
        with pytest.raises(ho.PrivacyRefusal):
            ho.write_result(_result(ho, note=payload), output)
        assert not output.exists()


def test_write_result_writes_clean_json(ho, tmp_path: Path) -> None:
    output = tmp_path / "nested" / "heatmap_overhead.json"
    result = _result(ho)
    ho.write_result(result, output)
    assert json.loads(output.read_text(encoding="utf-8")) == result
    assert output.read_text(encoding="utf-8").endswith("\n")


# --------------------------------------------------------------------------- hardware and competing load
def test_hardware_block_has_no_host_details(ho) -> None:
    block = ho.hardware_block()
    assert set(block) <= {"cpu_model", "cpu_count", "ram_gb", "gpu_models"}
    assert block["cpu_count"] is None or isinstance(block["cpu_count"], int)
    assert isinstance(block.get("gpu_models", []), list)
    assert scan_public_payload(block, forbid_internal_ids=True) == []


def test_hardware_block_filters_the_snapshot(ho, monkeypatch: pytest.MonkeyPatch) -> None:
    snapshot = {
        "platform": "Linux-host-name-1",
        "machine": "x86_64",
        "cpu_count": 16,
        "MemTotal_kB": 33554432,
        "MemAvailable_kB": 1,
        "gpus": [{"name": "Test GPU 1", "driver_version": "1", "memory_total_mib": "8192"}],
        "cuda_runtime": "12.1",
    }
    monkeypatch.setattr(ho, "hardware_snapshot", lambda: snapshot)
    monkeypatch.setattr(ho, "_cpu_model", lambda: "Test CPU")
    assert ho.hardware_block() == {
        "cpu_model": "Test CPU",
        "cpu_count": 16,
        "ram_gb": 32.0,
        "gpu_models": ["Test GPU 1"],
    }


def test_competing_load_has_only_counts_and_loads(ho, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ho, "_gpu_load", lambda: {"gpu_utilization_pct": 3, "gpu_memory_used_mib": 512})
    monkeypatch.setattr(ho, "_ollama_models_loaded", lambda: 2)
    load = ho.competing_load()
    assert set(load) == {
        "gpu_utilization_pct",
        "gpu_memory_used_mib",
        "ollama_models_loaded",
        "load_average_1m",
        "load_average_5m",
    }
    assert load["ollama_models_loaded"] == 2
    assert all(value is None or isinstance(value, (int, float)) for value in load.values())


def test_competing_load_tolerates_missing_tools(ho, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ho, "_gpu_load", dict)
    monkeypatch.setattr(ho, "_ollama_models_loaded", lambda: None)
    load = ho.competing_load()
    assert load["gpu_utilization_pct"] is None and load["ollama_models_loaded"] is None


# --------------------------------------------------------------------------- CLI
def test_cli_help_exits_zero() -> None:
    proc = subprocess.run([sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True, timeout=120, check=False)
    assert proc.returncode == 0, proc.stderr
    for flag in ("--data-dir", "--manifest", "--tiles", "--trials", "--pace-hz", "--output", "--max-runs"):
        assert flag in proc.stdout
    assert "--serve-child" not in proc.stdout and "--traffic-child" not in proc.stdout  # internal flags


def test_cli_refuses_fewer_than_twenty_trials(ho, tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as err:
        ho.main(["--manifest", str(tmp_path), "--trials", "19"])
    assert "at least 20" in str(err.value)
    with pytest.raises(SystemExit) as err:
        ho.main(["--manifest", str(tmp_path), "--pace-hz", "0"])
    assert "--pace-hz" in str(err.value)


def test_cli_requires_manifest(ho) -> None:
    with pytest.raises(SystemExit) as err:
        ho.main([])
    assert err.value.code != 0


def test_resolve_relative_paths_use_the_repo_root(ho) -> None:
    from wsi_ai.runtime.paths import repo_root

    assert ho.resolve_path("experiments/benchmarks/x.json") == repo_root() / "experiments/benchmarks/x.json"
    assert ho.resolve_path("/abs/x.json") == Path("/abs/x.json")


# --------------------------------------------------------------------------- wiring smoke (synthetic, not a measurement)
def _synthetic_manifest(tmp_path: Path) -> tuple[Path, Path]:
    sys.path.insert(0, str(SCRIPTS_DIR))
    try:
        from make_synthetic_wsi import make_pyramidal_tiff
    finally:
        sys.path.remove(str(SCRIPTS_DIR))
    data_dir = tmp_path / "raw"
    data_dir.mkdir()
    slide = make_pyramidal_tiff(data_dir / "tiny.tif", base=2048, num_levels=4)
    manifest = write_synthetic_manifest(
        slide_path=slide, data_dir=data_dir, processed_dir=tmp_path / "src_processed", output_size=128
    )
    return data_dir, tmp_path / "src_processed" / manifest.slide_id / manifest.extraction_id


def test_measure_cmu1_role_wiring_on_a_tiny_synthetic_slide(ho, tmp_path: Path) -> None:
    """The three processes (uvicorn server, sampler, paced traffic) work end to end on a tiny slide; not a measurement."""
    data_dir, manifest_dir = _synthetic_manifest(tmp_path)
    with ho.open_cmu1(data_dir, manifest_dir, tmp_path / "work") as context:
        entry = ho.measure_role(context, tiles=4, trials=3, pace_hz=20.0, warmup_pairs=1)

    assert entry["honesty_level"] == "REAL-VERIFIED"
    assert entry["patch_count"] == 256
    for block in ("tile_latency_idle", "tile_latency_during_heatmap_traffic"):
        assert entry[block]["n"] == 3 * 4  # pooled over the trials
        assert entry[block]["p95_ms"] > 0
    paired = entry["paired"]
    assert paired["trials"] == 3
    assert paired["ratio_ci95"][0] <= paired["ratio"] <= paired["ratio_ci95"][1]
    assert paired["ratio_upper95"] == paired["ratio_ci95"][1]
    rows = entry["trial_rows"]
    assert [row["trial"] for row in rows] == [1, 2, 3]
    assert {row["order"] for row in rows} == {"idle_first", "traffic_first"}
    assert all(row["traffic_requests"] >= 1 and row["idle_p95_ms"] > 0 for row in rows)
    traffic = entry["traffic"]
    assert traffic["windows"] == 3 and traffic["requests"] >= 3 and traffic["errors"] == 0
    assert traffic["control_requests"] >= 0 and traffic["target_pace_hz"] == 20.0  # a tiny window may hold no cycle start
    assert 0 < traffic["busy_fraction"] <= 1
    assert traffic["mean_rate_hz"] <= 20.0 * 1.5  # paced: far from the back-to-back rate of the in-process instrument
    assert traffic["min_start_gap_ms"] is None or traffic["min_start_gap_ms"] >= 1000 / 20.0 * 0.95
    assert entry["tile_windows"]["used"] == 4
    endpoints = entry["endpoints"]
    assert set(endpoints) == {
        "attention_summary",
        "heatmap_png",
        "attention_cells",
        "overview_heatmap",
        "overview_original",
        "patch_thumbnails",
    }
    for name, block in endpoints.items():
        if name != "patch_thumbnails":
            assert block["cold_ms"] > 0 and block["warm_ms"] > 0
    assert endpoints["heatmap_png"]["bytes"] > 0
    cells = endpoints["attention_cells"]
    assert cells["raw_bytes"] > cells["gzip_bytes"] > 0
    assert endpoints["patch_thumbnails"]["n"] == 12
    assert entry["png_bytes"] == endpoints["heatmap_png"]["bytes"]
    assert entry["cells_bytes"] == {"raw": cells["raw_bytes"], "gzip": cells["gzip_bytes"]}
    # no identifier, file name or path anywhere in the aggregates
    assert scan_public_payload(entry, forbid_internal_ids=True) == []
    assert "tiny" not in json.dumps(entry)


def test_purge_overview_caches_makes_overview_reads_cold(ho, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """10-REVIEW WR-01: the bucket snap makes repeated overview sizes cache hits; the purge makes each cycle read again."""
    import app.services.explainability_service as explainability

    reads: list[int] = []
    real_read_thumbnail = explainability.read_thumbnail

    def counting_read_thumbnail(osr, max_size):
        reads.append(int(max_size))
        return real_read_thumbnail(osr, max_size)

    monkeypatch.setattr(explainability, "read_thumbnail", counting_read_thumbnail)
    data_dir, manifest_dir = _synthetic_manifest(tmp_path)
    with ho.open_cmu1(data_dir, manifest_dir, tmp_path / "work") as context:
        client = context.client
        service = client.app.state.explainability_service
        base = f"/api/inference/{context.inference_id}"
        overview = f"{base}/overview.jpg?variant=heatmap&max_size=1024"
        assert client.get(f"{base}/attention/summary?k=8&bottom=4").status_code == 200
        assert client.get(overview).status_code == 200
        assert client.get(overview).status_code == 200
        assert len(reads) == 1  # the second request is answered from the render cache: why the purge exists

        caches = service.caches
        attention_before, manifests_before = caches.attention, caches.manifests
        assert len(caches.thumbnails) == 1 and len(caches.rendered) == 2  # summary and overview
        ho.purge_overview_caches(client.app)
        assert service.caches is caches
        assert len(caches.thumbnails) == 0 and caches.thumbnails.total_bytes == 0
        assert len(caches.rendered) == 1  # the overview left, the summary body stays
        assert caches.attention is attention_before and caches.manifests is manifests_before
        assert len(attention_before) == 1 and len(manifests_before) == 1  # parsed objects survive the purge

        assert client.get(overview).status_code == 200
        assert len(reads) == 2  # cold again: the slide thumbnail is read through the reader handle
        assert len(caches.rendered) == 2


def test_benchmark_app_has_the_purge_route_and_the_product_app_does_not(ho, tmp_path: Path) -> None:
    from app.main import create_app
    from fastapi.testclient import TestClient

    data_dir, manifest_dir = _synthetic_manifest(tmp_path)
    with ho.open_cmu1(data_dir, manifest_dir, tmp_path / "work") as context:
        settings = ho._settings(context.data_dir, context.work_dir, context.tag)
        product = create_app(settings)
        assert ho.PURGE_PATH not in {getattr(route, "path", None) for route in product.routes}
        with TestClient(ho.build_benchmark_app(settings)) as client:
            base = f"/api/inference/{context.inference_id}"
            assert client.get(f"{base}/overview.jpg?variant=heatmap&max_size=512").status_code == 200
            caches = client.app.state.explainability_service.caches
            assert len(caches.thumbnails) == 1
            assert client.get(ho.PURGE_PATH).json() == {"purged": True}
            assert len(caches.thumbnails) == 0
            assert ho.PURGE_PATH not in client.get("/openapi.json").text  # not part of the documented API


def test_open_dense_requires_the_minimum_cell_count(ho, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seeder = ho.load_seeder()
    monkeypatch.setattr(seeder, "DENSE_BASE_SIZE", 1024)
    monkeypatch.setattr(seeder, "DENSE_OUTPUT_SIZE", 32)
    monkeypatch.setattr(seeder, "DENSE_STRIDE", 23)
    with pytest.raises(RuntimeError, match="at least"), ho.open_dense(tmp_path / "work", min_cells=30_000):
        pass
    with ho.open_dense(tmp_path / "work2", min_cells=100) as context:
        assert context.honesty_level == "SYNTHETIC-TESTED"
        assert context.patch_count >= 100
