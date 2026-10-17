"""Phase 8 multi-encoder benchmark CLI (08-14): the CMU-1 style ``--multi`` mode of ``benchmark_feature_extraction.py``.

Everything is SYNTHETIC: a tiny textured TIFF, its Phase 2 manifest and randomly initialised tiny encoders registered
under the three catalogue encoder ids (``load_encoder`` of the script is monkeypatched, so no weights are read). Nothing
here is a performance claim; every output lands in a tmp dir (``--device cpu --gpu-lease off``, tmp
``WSI_EXPERIMENTS_RUNS_DIR`` / ``WSI_JOBS_DIR`` from the autouse fixture of ``experiments/conftest.py``).
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fixtures.committed_artifact_shapes import PHASE8_BENCH_CMU1, PHASE8_BENCH_IDS_SIDECAR
from test_benchmark_json_hygiene import _deep_key_tree
from wsi_ai.features.extractor import FeatureExtractionConfig, build_feature_identity, extract_features
from wsi_ai.privacy import artifact_ref, assert_committed_json_clean, assert_public_payload_clean
from wsi_ai.slide_identity import slide_file_version

EXPERIMENTS = Path(__file__).resolve().parents[1]
BENCHMARK = EXPERIMENTS / "benchmarks" / "benchmark_feature_extraction.py"
WSI_AI_TESTS = EXPERIMENTS.parent / "src" / "ai" / "tests"

RESNET, CONVNEXT, SWIN = "resnet50_trunc_imagenet", "convnextv2_tiny_in22k_imagenet", "swin_tiny_in22k_imagenet"
CATALOGUE = (RESNET, CONVNEXT, SWIN)
DIMS = {RESNET: 16, CONVNEXT: 12, SWIN: 8}
MEMORY_KEYS = {
    "sampler_interval_s", "system_mem_available_min_mib", "process_tree_peak_rss_mib",
    "process_tree_peak_pss_mib", "swap_used_delta_mib", "gpu_used_peak_mib",
}


def _shared_conftest():
    """``src/ai/tests/conftest.py`` (tiny encoder, synthetic TIFF and manifest builders), loaded by path once."""
    name = "wsi_ai_tests_shared_conftest"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, WSI_AI_TESTS / "conftest.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _load_script(name: str = "benchmark_feature_extraction_multi_under_test"):
    spec = importlib.util.spec_from_file_location(name, BENCHMARK)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def tiny_loader(shared):
    """A ``load_encoder`` replacement: a tiny torch-backend encoder under the requested catalogue id."""
    loaded: list[str] = []

    def load(config, device="auto"):
        loaded.append(config.encoder_id)
        return shared.make_tiny_encoder(
            "cpu", DIMS[config.encoder_id], encoder_id=config.encoder_id, resize_to=64, resize_backend="torch",
        )

    load.loaded = loaded
    return load


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A synthetic slide with its manifest, the script module with the tiny encoders, and the standard argument list."""
    shared = _shared_conftest()
    data = tmp_path / "raw"
    data.mkdir()
    slide = shared.make_textured_tiff(data / "bench_sample.tif")
    manifest = shared.build_manifest(slide, data, tmp_path / "manifests")
    bench = _load_script()
    loader = tiny_loader(shared)
    monkeypatch.setattr(bench, "load_encoder", loader)
    return SimpleNamespace(
        tmp=tmp_path, shared=shared, slide=slide, manifest=manifest, bench=bench, loader=loader,
        manifest_dir=tmp_path / "manifests" / manifest.slide_id / manifest.extraction_id,
        output=tmp_path / "out" / "phase8_multi_encoder_cmu1.json",
        sidecar=tmp_path / "phase8_benchmarks" / "phase8_bench_ids_cmu1.json",
    )


def encoder_flags(*ids: str) -> list[str]:
    flags: list[str] = []
    for encoder_id in ids:
        flags += ["--encoder-id", encoder_id]
    return flags


def multi_args(world, *extra: str, ids: tuple[str, ...] = CATALOGUE, output: Path | None = None) -> list[str]:
    return [
        "--multi", "--slide", str(world.slide), "--manifest", str(world.manifest_dir),
        "--weights-dir", str(world.tmp / "weights"), *encoder_flags(*ids),
        "--device", "cpu", "--gpu-lease", "off", "--subset", "64", "--read-workers", "0", "--num-workers-list", "0",
        "--output", str(output or world.output), *extra,
    ]


def run(world, capsys, *extra: str, **kwargs) -> tuple[int, str, str]:
    code = world.bench.main(multi_args(world, *extra, **kwargs))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def last_error(err: str) -> dict:
    return json.loads(err.strip().splitlines()[-1])


# --------------------------------------------------------------------------- task 1 (tracer): XR-09 acceptance
def test_benchmark_committed_json_role_labels_and_sidecar_ref(world, capsys, monkeypatch):
    code, out, err = run(world, capsys)
    assert code == 0, err[-2000:] + out[-2000:]
    assert world.loader.loaded == list(CATALOGUE)  # every encoder loaded once

    text = world.output.read_text(encoding="utf-8")
    committed = json.loads(text)
    sidecar_bytes = world.sidecar.read_bytes()
    sidecar = json.loads(sidecar_bytes)

    # committed file: the CMU-1 shape fixture, role labels only, clean under the committed-JSON profile
    assert _deep_key_tree(committed) == _deep_key_tree(PHASE8_BENCH_CMU1)
    assert_committed_json_clean(committed)
    assert committed["slide_role"] == "cmu1" and committed["honesty_level"] == "SYNTHETIC-TESTED"
    assert committed["patch_count"] == world.manifest.patch_count
    assert not re.search(r"(slide|ext|feat|inf|job|pat)_[0-9a-f]{16}", text)
    assert "TCGA-" not in text and ".svs" not in text and ".tif" not in text
    assert not re.search(r"(?<![\w.])/[\w.\-]+/[\w.\-]", text)  # no absolute path shape
    assert str(world.tmp) not in text and "bench_sample" not in text and "data/" not in text
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", text)  # no UUID
    assert "patient_key" not in text
    assert committed["inputs"][0] == artifact_ref("phase8_bench_ids_cmu1", hashlib.sha256(sidecar_bytes).hexdigest())
    assert len(committed["inputs"]) == 1

    # id sidecar: the shape fixture, registry profile, the real ids
    assert _deep_key_tree(sidecar) == _deep_key_tree(PHASE8_BENCH_IDS_SIDECAR)
    assert_public_payload_clean(sidecar)
    assert sidecar["slide_role"] == "cmu1" and sidecar["slide_id"] == world.manifest.slide_id
    assert sidecar["extraction_id"] == world.manifest.extraction_id
    assert sidecar["patch_count"] == world.manifest.patch_count and sidecar["partition"] is None
    assert set(sidecar["feature_ids"]) == set(CATALOGUE)
    assert sidecar["resnet_parity"]["feature_id"] == sidecar["feature_ids"][RESNET]
    assert sidecar["resnet_parity"]["expected_feature_id"] is None  # no --expect-feature-id given

    # stdout: the one place with absolute paths; the slide file name never appears
    summary = json.loads(out.strip().splitlines()[-1])
    assert summary["slide_id"] == world.manifest.slide_id
    assert summary["resolved_paths"]["output"] == str(world.output.resolve())
    assert "bench_sample" not in out and "bench_sample" not in err

    # an id injected into the committed payload makes the writer exit 3 and write neither file
    world.output.unlink()
    world.sidecar.unlink()
    real_write = world.bench.write_benchmark_artifacts

    def inject(payload, sidecars, **kwargs):
        leaking = dict(payload)
        leaking["slide"] = {**payload["slide"], "slide_id": sidecars["cmu1"]["slide_id"]}
        return real_write(leaking, sidecars, **kwargs)

    monkeypatch.setattr(world.bench, "write_benchmark_artifacts", inject)
    code, out, err = run(world, capsys)
    assert code == 3 and last_error(err)["error"] == "privacy_leak"
    assert world.manifest.slide_id not in err and world.manifest.slide_id not in out
    assert not world.output.exists() and not world.sidecar.exists()


def test_benchmark_synthetic_run_refused_in_committed_benchmarks_dir(world, capsys):
    """Honesty (T-08-48): a SYNTHETIC-TESTED measurement may not be written to ``experiments/benchmarks``."""
    target = EXPERIMENTS / "benchmarks" / "phase8_multi_encoder_cmu1_synthetic_probe.json"
    assert not target.exists()
    code, _, err = run(world, capsys, output=target)
    assert code == 2 and last_error(err)["error"] == "synthetic_in_committed_dir"
    assert not target.exists() and not world.sidecar.exists()


# --------------------------------------------------------------------------- task 2: parity and measurement edge cases
def resnet_feature_id(world) -> str:
    """The feature id the benchmark's tiny resnet encoder gets on the synthetic manifest (same identity inputs)."""
    encoder = world.shared.make_tiny_encoder(
        "cpu", DIMS[RESNET], encoder_id=RESNET, resize_to=64, resize_backend="torch"
    )
    return build_feature_identity(world.manifest, encoder).feature_id()


def write_single_encoder_cache(world, directory: Path) -> str:
    """The existing application-style resnet cache (single-encoder extraction path) that ``--compare-cache`` reads."""
    encoder = world.shared.make_tiny_encoder(
        "cpu", DIMS[RESNET], encoder_id=RESNET, resize_to=64, resize_backend="torch"
    )
    outcome = extract_features(
        slide_path=world.slide, current_slide_version=slide_file_version(world.slide), manifest=world.manifest,
        encoder=encoder, processed_dir=directory,
        config=FeatureExtractionConfig(batch_size=8, num_workers=0, device="cpu"),
    )
    return outcome.entry.feature_id


def test_benchmark_expect_feature_id_mismatch_exits_3(world, capsys):
    code, out, err = run(world, capsys, "--expect-feature-id", f"{RESNET}=feat_0000000000000000")
    payload = last_error(err)
    assert code == 3 and payload["error"] == "feature_id_mismatch" and payload["message"]
    assert "feat_0000000000000000" not in err and world.manifest.slide_id not in err  # no ids on the terminal
    assert not world.output.exists() and not world.sidecar.exists()  # nothing written


def test_benchmark_expect_feature_id_match_is_recorded(world, capsys):
    expected = resnet_feature_id(world)
    code, out, err = run(world, capsys, "--expect-feature-id", f"{RESNET}={expected}")
    assert code == 0, err[-2000:] + out[-2000:]
    committed = json.loads(world.output.read_text())
    assert committed["resnet_parity"] == {"feature_id_equal": True, "min_cos": None, "mean_cos": None}
    sidecar = json.loads(world.sidecar.read_text())
    assert sidecar["resnet_parity"] == {"expected_feature_id": expected, "feature_id": expected}
    assert expected not in world.output.read_text()  # the ids live in the sidecar only


def test_benchmark_expect_feature_id_usage_errors_exit_2(world, capsys):
    for bad in (f"{CONVNEXT}=feat_0000000000000000", "resnet50_trunc_imagenet=notanid", "no-equals-sign"):
        code, _, err = run(world, capsys, "--expect-feature-id", bad, ids=(RESNET,))
        assert code == 2 and last_error(err)["error"] == "usage", bad
    assert not world.output.exists()


def test_benchmark_compare_cache_cosine(world, capsys):
    compare = world.tmp / "existing_cache"
    feature_id = write_single_encoder_cache(world, compare)
    assert feature_id == resnet_feature_id(world)

    code, out, err = run(world, capsys, "--compare-cache", str(compare))
    assert code == 0, err[-2000:] + out[-2000:]
    parity = json.loads(world.output.read_text())["resnet_parity"]
    assert parity["min_cos"] >= 0.9999 and parity["mean_cos"] >= parity["min_cos"]
    assert parity["feature_id_equal"] is None  # no --expect-feature-id given

    # without --compare-cache the cosines are null
    world.output.unlink()
    code, out, err = run(world, capsys)
    assert code == 0, err[-2000:]
    parity = json.loads(world.output.read_text())["resnet_parity"]
    assert parity == {"feature_id_equal": None, "min_cos": None, "mean_cos": None}


def test_benchmark_compare_cache_without_matching_cache_exits_6(world, capsys):
    empty = world.tmp / "empty_cache"
    empty.mkdir()
    code, _, err = run(world, capsys, "--compare-cache", str(empty))
    assert code == 6 and last_error(err)["error"] == "missing_features"
    assert not world.output.exists() and not world.sidecar.exists()


def test_benchmark_resnet_parity_is_null_without_the_resnet_encoder(world, capsys):
    code, out, err = run(world, capsys, ids=(CONVNEXT, SWIN))
    assert code == 0, err[-2000:]
    committed = json.loads(world.output.read_text())
    assert committed["resnet_parity"] is None
    assert json.loads(world.sidecar.read_text())["resnet_parity"] is None
    assert [c["encoders"] for c in committed["configs"]] == [[CONVNEXT], [SWIN], [CONVNEXT, SWIN]]


def test_benchmark_precision_parity_rows(world, capsys):
    code, out, err = run(world, capsys, "--precision-rows", "5")
    assert code == 0, err[-2000:]
    parity = json.loads(world.output.read_text())["precision_parity"]
    assert set(parity) == set(CATALOGUE)
    for entry in parity.values():  # CPU: the candidate is fp32, so the parity is exact
        assert entry["rows"] == 5 and entry["candidate"] == "fp32" and entry["passes"] is True
        assert entry["min_cos"] >= 0.999 and entry["mean_cos"] >= entry["min_cos"]
    world.output.unlink()
    code, _, err = run(world, capsys)  # default 256 rows, capped by the patch count
    assert code == 0, err[-2000:]
    rows = {e["rows"] for e in json.loads(world.output.read_text())["precision_parity"].values()}
    assert rows == {min(256, world.manifest.patch_count)}


def test_benchmark_full_extraction_and_cache_hit(world, capsys, monkeypatch):
    scratch = world.tmp / "scratch_tmp"
    scratch.mkdir()
    monkeypatch.setattr(world.bench.tempfile, "tempdir", str(scratch))  # where the default --processed-dir lives
    code, out, err = run(world, capsys)
    assert code == 0, err[-2000:]
    full = json.loads(world.output.read_text())["full_extraction"]
    assert full["rows_loaded"] == world.manifest.patch_count
    assert 0 < full["cache_hit_seconds"] < full["cold_wall_seconds"]
    assert set(full["cache_size_mb"]) == set(CATALOGUE) and all(v > 0 for v in full["cache_size_mb"].values())
    assert full["runtime"]["device"] == "cpu" and set(full["runtime"]["precision"]) == set(CATALOGUE)
    assert list(scratch.iterdir()) == []  # the default processed dir was a temp dir and is gone
    assert not (world.tmp / "processed").exists()  # the application cache location (WSI_PROCESSED_DIR) is untouched


def test_benchmark_explicit_processed_dir_receives_the_caches_and_stays_cold(world, capsys):
    target = world.tmp / "bench_processed"
    for _ in range(2):  # the second run finds the first run's caches and still measures a cold pass (force)
        code, out, err = run(world, capsys, "--processed-dir", str(target))
        assert code == 0, err[-2000:]
        assert json.loads(world.output.read_text())["full_extraction"]["rows_loaded"] == world.manifest.patch_count
    features = target / world.manifest.slide_id / "features"
    assert len([p for p in features.iterdir() if p.name.startswith("feat_")]) == len(CATALOGUE)  # + lock files
    assert not (world.tmp / "processed").exists()


def test_benchmark_memory_in_every_entry(world, capsys):
    code, out, err = run(world, capsys, "--read-workers", "0,2", "--batch-sizes", "8,16", "--num-workers-list", "0,2")
    assert code == 0, err[-2000:]
    committed = json.loads(world.output.read_text())
    assert [r["num_workers"] for r in committed["read_throughput"]] == [0, 2]
    assert len(committed["configs"]) == 2 * 2 * 5  # batch sizes x worker counts x (3 singles + dual + triple)
    assert {(c["batch_size"], c["num_workers"]) for c in committed["configs"]} == {(8, 0), (8, 2), (16, 0), (16, 2)}
    for entry in [*committed["read_throughput"], *committed["configs"]]:
        assert set(entry["memory"]) == MEMORY_KEYS
        assert entry["memory"]["process_tree_peak_rss_mib"] > 0 and entry["memory"]["system_mem_available_min_mib"] > 0


def test_benchmark_honesty_level_needs_catalogue_pins_and_available_weights(world, monkeypatch):
    bench = world.bench
    from wsi_ai.features.encoder_specs import get_encoder_spec

    def encoder(encoder_id: str, sha: str):
        return world.shared.make_tiny_encoder(
            "cpu", DIMS[encoder_id], encoder_id=encoder_id, resize_to=64, resize_backend="torch", weights_sha256=sha
        )

    pins = {eid: get_encoder_spec(eid).weights_sha256_prefix for eid in CATALOGUE}
    real = [encoder(eid, pins[eid] + "ff") for eid in CATALOGUE]  # sha256 starts with the catalogue pin
    monkeypatch.setattr(bench, "encoder_availability", lambda spec, weights_dir: {"available": True})
    assert bench.honesty_level(real, world.tmp) == "REAL-VERIFIED"
    synthetic = [encoder(RESNET, "synthetic-test-weights"), *real[1:]]  # one synthetic encoder taints the run
    assert bench.honesty_level(synthetic, world.tmp) == "SYNTHETIC-TESTED"
    monkeypatch.setattr(bench, "encoder_availability", lambda spec, weights_dir: {"available": False})
    assert bench.honesty_level(real, world.tmp) == "SYNTHETIC-TESTED"  # pin matches but the weights are not installed
