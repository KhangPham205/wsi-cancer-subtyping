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
from wsi_ai.privacy import artifact_ref, assert_committed_json_clean, assert_public_payload_clean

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
