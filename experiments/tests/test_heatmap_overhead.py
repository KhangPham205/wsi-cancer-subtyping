"""Phase 10 (10-26, D-54, R-43): the tile-latency benchmark script's gate maths, privacy refusal and structure.

Nothing here is a measurement. The CLI smoke runs on a tiny synthetic slide with a handful of tiles, only to prove that
the script's wiring works end to end; the timed run that produces ``heatmap_overhead.json`` is a separate step of 10-30,
alone in its wave. Every output lands in a tmp dir; no identifier appears in an assertion message.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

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
    assert result["schema"] == "heatmap-overhead/1.0" == ho.HEATMAP_OVERHEAD_SCHEMA
    assert result["baseline_p95_ms"] == 11.4
    assert result["baseline_ref"] == "Phase 3 report, tile latency section"
    assert set(result["entries"]) == {"cmu1", "dense"}
    assert set(result["gates"]) == {"cmu1", "dense"}
    assert result["baseline_comparable"] is True
    assert result["runs"] and result["selected_run"] == 1
    assert result["hardware"] == {"cpu_count": 8}
    assert scan_public_payload(result, forbid_internal_ids=True) == []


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
    for flag in ("--data-dir", "--manifest", "--tiles", "--output", "--max-runs"):
        assert flag in proc.stdout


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
    data_dir, manifest_dir = _synthetic_manifest(tmp_path)
    with ho.open_cmu1(data_dir, manifest_dir, tmp_path / "work") as context:
        entry = ho.measure_role(context, tiles=4)

    assert entry["honesty_level"] == "REAL-VERIFIED"
    assert entry["patch_count"] == 256
    for block in ("tile_latency_idle", "tile_latency_during_heatmap_traffic"):
        assert entry[block]["n"] == 4
        assert entry[block]["p95_ms"] > 0
    traffic = entry["traffic"]
    assert traffic["requests"] >= 1 and traffic["errors"] == 0 and traffic["cycles"] >= 0
    assert 0 < traffic["busy_fraction"] <= 1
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


def test_traffic_purge_makes_overview_reads_cold(ho, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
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
        worker = ho.TrafficWorker(client, context.inference_id, context.patch_count, set())
        base = f"/api/inference/{context.inference_id}"
        overview = f"{base}/overview.jpg?variant=heatmap&max_size=1024"
        assert client.get(f"{base}/attention/summary?k=8&bottom=4").status_code == 200
        assert client.get(overview).status_code == 200
        assert client.get(overview).status_code == 200
        assert len(reads) == 1  # the second request is answered from the render cache: why the purge exists

        caches = service.caches
        attention_before, manifests_before = caches.attention, caches.manifests
        assert len(caches.thumbnails) == 1 and len(caches.rendered) == 2  # summary and overview
        worker.purge_overview_caches()
        assert service.caches is caches
        assert len(caches.thumbnails) == 0 and caches.thumbnails.total_bytes == 0
        assert len(caches.rendered) == 1  # the overview left, the summary body stays
        assert caches.attention is attention_before and caches.manifests is manifests_before
        assert len(attention_before) == 1 and len(manifests_before) == 1  # parsed objects survive the purge

        assert client.get(overview).status_code == 200
        assert len(reads) == 2  # cold again: the slide thumbnail is read through the reader handle
        assert len(caches.rendered) == 2


def test_traffic_worker_purges_at_the_start_of_every_cycle(ho) -> None:
    worker = ho.TrafficWorker(client=None, inference_id="inf", patch_count=100, skip=set())
    log: list[str] = []
    requests_per_cycle = 5 + ho.GALLERY_SIZE
    cycles_wanted = 3

    def purge() -> None:
        log.append("purge")

    def get(url: str, headers=None) -> None:
        log.append("get")
        if log.count("get") == requests_per_cycle * cycles_wanted:
            worker.stop_event.set()

    worker.purge_overview_caches = purge  # type: ignore[method-assign]
    worker._get = get  # type: ignore[method-assign]
    worker.run()

    assert log.count("purge") == cycles_wanted
    assert log[0] == "purge"
    for start in range(0, len(log), requests_per_cycle + 1):
        assert log[start] == "purge"
        assert log[start + 1 : start + 1 + requests_per_cycle] == ["get"] * requests_per_cycle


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
