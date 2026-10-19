"""Phase 8 multi-encoder benchmark CLI (08-14): the CMU-1 style ``--multi`` mode of ``benchmark_feature_extraction.py``.

Everything is SYNTHETIC: a tiny textured TIFF, its Phase 2 manifest and randomly initialised tiny encoders registered
under the three catalogue encoder ids (``load_encoder`` of the script is monkeypatched, so no weights are read). Nothing
here is a performance claim; every output lands in a tmp dir (``--device cpu --gpu-lease off``, tmp
``WSI_EXPERIMENTS_RUNS_DIR`` / ``WSI_JOBS_DIR`` from the autouse fixture of ``experiments/conftest.py``).
"""

from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Self

import pytest
import wsi_ai
import yaml
from fixtures.committed_artifact_shapes import (
    PHASE8_BENCH_CMU1,
    PHASE8_BENCH_IDS_SIDECAR,
    PHASE8_BENCH_TCGA40X,
)
from test_benchmark_json_hygiene import _deep_key_tree
from wsi_ai.features.extractor import (
    FeatureExtractionConfig,
    build_feature_identity,
    extract_features,
)
from wsi_ai.imaging.patch_manifest import MANIFEST_FILENAME
from wsi_ai.privacy import (
    artifact_ref,
    assert_committed_json_clean,
    assert_public_payload_clean,
)
from wsi_ai.runtime.paths import gpu_lock_path, repo_root
from wsi_ai.slide_identity import compute_slide_id, slide_file_version
from wsi_ai.tasks.labels import load_labeled_dataset
from wsi_ai.tasks.splits import CVConfig, make_cv_split, write_cv_split
from wsi_ai.tasks.task_config import load_task_config

EXPERIMENTS = Path(__file__).resolve().parents[1]
BENCHMARK = EXPERIMENTS / "benchmarks" / "benchmark_feature_extraction.py"
WSI_AI_TESTS = EXPERIMENTS.parent / "src" / "ai" / "tests"
WSI_AI_SRC = Path(wsi_ai.__file__).resolve().parents[1]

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


def tiny_loader(shared, *, catalogue_pins: bool = False):
    """A ``load_encoder`` replacement: a tiny torch-backend encoder under the requested catalogue id.

    ``catalogue_pins`` gives each encoder a weights sha256 that starts with its catalogue pin (the "real weights" look).
    """
    loaded: list[str] = []

    def load(config, device="auto"):
        loaded.append(config.encoder_id)
        extra = {}
        if catalogue_pins:
            from wsi_ai.features.encoder_specs import get_encoder_spec

            extra["weights_sha256"] = get_encoder_spec(config.encoder_id).weights_sha256_prefix + "ff"
        return shared.make_tiny_encoder(
            "cpu", DIMS[config.encoder_id], encoder_id=config.encoder_id, resize_to=64, resize_backend="torch", **extra,
        )

    load.loaded = loaded
    return load


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A synthetic slide with its manifest, the script module with the tiny encoders, and the standard argument list."""
    shared = _shared_conftest()
    data = tmp_path / "raw"
    data.mkdir()
    # a synthetic stand-in at the pinned CMU-1 location of the raw root: the benchmark recognises it by its slide id
    monkeypatch.setenv("WSI_DATA_DIR", str(data))
    bench = _load_script()
    slide = shared.make_textured_tiff(data / bench.CMU1_RELATIVE_PATH)
    manifest = shared.build_manifest(slide, data, tmp_path / "manifests")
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
    assert str(world.tmp) not in text and "CMU-1" not in text and "data/" not in text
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
    assert "CMU-1" not in out and "CMU-1" not in err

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
    on_real_cuda = {"slide_is_real": True, "device_is_cuda": True}
    assert bench.honesty_level(real, world.tmp, **on_real_cuda) == "REAL-VERIFIED"
    synthetic = [encoder(RESNET, "synthetic-test-weights"), *real[1:]]  # one synthetic encoder taints the run
    assert bench.honesty_level(synthetic, world.tmp, **on_real_cuda) == "SYNTHETIC-TESTED"
    # CR-01: real weights alone are not enough, the slide must be real and the device CUDA
    assert bench.honesty_level(real, world.tmp, slide_is_real=False, device_is_cuda=True) == "SYNTHETIC-TESTED"
    assert bench.honesty_level(real, world.tmp, slide_is_real=True, device_is_cuda=False) == "SYNTHETIC-TESTED"
    monkeypatch.setattr(bench, "encoder_availability", lambda spec, weights_dir: {"available": False})
    assert bench.honesty_level(real, world.tmp, **on_real_cuda) == "SYNTHETIC-TESTED"  # pin matches, weights not installed


def _adhoc_world(world):
    """A second synthetic slide that is NOT the CMU-1 reference (other name in the raw root) with its manifest."""
    slide = world.shared.make_textured_tiff(world.tmp / "raw" / "other_slide.tif", seed=1)
    manifest = world.shared.build_manifest(slide, world.tmp / "raw", world.tmp / "manifests_adhoc")
    manifest_dir = world.tmp / "manifests_adhoc" / manifest.slide_id / manifest.extraction_id
    return slide, manifest, manifest_dir


def _real_weights_look(world, monkeypatch):
    """Encoders whose sha256 matches the catalogue pins, with the weights reported installed."""
    loader = tiny_loader(world.shared, catalogue_pins=True)
    monkeypatch.setattr(world.bench, "load_encoder", loader)
    monkeypatch.setattr(world.bench, "encoder_availability", lambda spec, weights_dir: {"available": True})


def test_benchmark_recognises_only_the_pinned_cmu1_reference(world, tmp_path, monkeypatch):
    bench = world.bench
    assert bench.is_cmu1_reference(world.slide)
    other, _, _ = _adhoc_world(world)
    assert not bench.is_cmu1_reference(other)
    (tmp_path / "elsewhere").mkdir()
    outside = world.shared.make_textured_tiff(tmp_path / "elsewhere" / bench.CMU1_RELATIVE_PATH)
    assert not bench.is_cmu1_reference(outside)  # same file name, but not at the raw-root-relative CMU-1 location
    monkeypatch.setenv("WSI_DATA_DIR", "relative/raw")  # a refused data root never makes a slide "real"
    assert not bench.is_cmu1_reference(world.slide)


def test_benchmark_real_weights_on_a_non_cmu1_slide_is_synthetic_and_not_written_to_benchmarks(world, capsys, monkeypatch):
    """CR-01: an arbitrary slide with real-looking weights is never REAL-VERIFIED, role cmu1 or a committed-file write."""
    _real_weights_look(world, monkeypatch)
    other, _, other_manifest_dir = _adhoc_world(world)
    committed = EXPERIMENTS / "benchmarks" / "phase8_multi_encoder_cmu1.json"
    before = committed.read_bytes() if committed.exists() else None
    adhoc_args = [("--slide", str(other)), ("--manifest", str(other_manifest_dir))]

    # explicit scratch output: written, but labelled SYNTHETIC-TESTED with the ad hoc role (never cmu1)
    args = multi_args(world)
    for flag, value in adhoc_args:
        args[args.index(flag) + 1] = value
    code = world.bench.main(args)
    captured = capsys.readouterr()
    assert code == 0, captured.err[-2000:]
    payload = json.loads(world.output.read_text(encoding="utf-8"))
    assert payload["honesty_level"] == "SYNTHETIC-TESTED" and payload["slide_role"] == "adhoc_slide"
    assert (world.tmp / "phase8_benchmarks" / "phase8_bench_ids_adhoc_slide.json").is_file()
    assert not world.sidecar.exists()  # no cmu1 sidecar for a slide that is not CMU-1

    # default --output (the committed CMU-1 evidence file) is refused before any measurement
    default_args = [a for i, a in enumerate(args) if a != "--output" and args[i - 1] != "--output"]
    code = world.bench.main(default_args)
    err = capsys.readouterr().err
    payload = last_error(err)
    assert code == 2 and payload["error"] == "config" and payload["reason"] == "unrecognised_slide_output"
    assert (committed.read_bytes() if committed.exists() else None) == before  # the committed file is untouched
    # an explicit --output inside experiments/benchmarks is refused the same way
    code = world.bench.main([*default_args, "--output", str(EXPERIMENTS / "benchmarks" / "adhoc_probe.json")])
    assert code == 2 and last_error(capsys.readouterr().err)["reason"] == "unrecognised_slide_output"
    assert not (EXPERIMENTS / "benchmarks" / "adhoc_probe.json").exists()


def test_benchmark_real_weights_on_cpu_are_synthetic_even_for_the_cmu1_slide(world, capsys, monkeypatch):
    """CR-01: ``--device cpu`` with pin-matching installed weights on the CMU-1 reference is SYNTHETIC-TESTED."""
    _real_weights_look(world, monkeypatch)
    code, _, err = run(world, capsys)
    assert code == 0, err[-2000:]
    payload = json.loads(world.output.read_text(encoding="utf-8"))
    assert payload["slide_role"] == "cmu1" and payload["honesty_level"] == "SYNTHETIC-TESTED"
    assert world.bench.load_encoder.loaded == list(CATALOGUE)  # the pin-matching encoders really were the ones loaded


# --------------------------------------------------------------------------- task 3: guards, exit table, CWD-independent lock
def one_error_line(err: str) -> dict:
    lines = [line for line in err.strip().splitlines() if line.strip()]
    assert len(lines) == 1 and "Traceback" not in err, err
    return json.loads(lines[0])


def test_benchmark_slide_flags_guard(world, capsys):
    bench = world.bench
    both = ["--multi", "--device", "cpu", "--gpu-lease", "off", "--output", str(world.output)]
    cases = {
        "slide_without_manifest": [*both, "--slide", str(world.slide)],
        "manifest_without_slide": [*both, "--manifest", str(world.manifest_dir)],
        "no_slide_mode": both,  # neither (and no --auto-select yet)
    }
    for reason, argv in cases.items():
        assert bench.main(argv) == 2, reason
        payload = one_error_line(capsys.readouterr().err)
        assert payload["error"] == "usage" and payload["reason"] == reason and payload["message"]
    assert bench.main(["--device", "cpu", "--gpu-lease", "off"]) == 2  # the legacy mode needs a slide source too
    assert one_error_line(capsys.readouterr().err)["reason"] == "no_slide_mode"
    assert not world.output.exists() and not world.sidecar.exists()


def test_benchmark_other_usage_errors_exit_2_before_any_work(world, capsys, monkeypatch):
    def forbidden(*_a, **_k):
        raise AssertionError("no device resolution or encoder load may happen for a usage error")

    monkeypatch.setattr(world.bench, "resolve_device", forbidden)
    monkeypatch.setattr(world.bench, "load_encoder", forbidden)
    cases = {
        "duplicate_encoder_id": ((), {"ids": (RESNET, RESNET)}),
        "unknown_encoder": ((), {"ids": ("no_such_encoder",)}),
        "thermal_not_available": (("--thermal-minutes", "5"), {}),
        "usage": (("--batch-sizes", "0"), {}),
        "compare_cache_needs_resnet": (("--compare-cache", str(world.tmp)), {"ids": (CONVNEXT,)}),
    }
    for reason, (extra, kwargs) in cases.items():
        code, _, err = run(world, capsys, *extra, **kwargs)
        assert code == 2, reason
        assert one_error_line(err)["reason"] == reason or one_error_line(err)["error"] == reason, reason
    assert not world.output.exists()


_HOLDER = (
    "import sys; from wsi_ai.runtime.gpu_lease import GpuLease; from wsi_ai.runtime.paths import gpu_lock_path; "
    "lease = GpuLease(gpu_lock_path(), holder_kind='cli', holder_id='helper', purpose='test'); lease.acquire(0.0); "
    "print('held', flush=True); sys.stdin.read(); lease.release()"
)


class HeldLease:
    """A helper process that holds the lease on the (tmp) ``gpu_lock_path()`` until the block exits."""

    def __enter__(self) -> Self:
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(WSI_AI_SRC), env.get("PYTHONPATH", "")]))
        self.proc = subprocess.Popen([sys.executable, "-c", _HOLDER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True, env=env)
        assert self.proc.stdout.readline().strip() == "held", self.proc.stderr.read()
        return self

    def __exit__(self, *_exc) -> None:
        self.proc.stdin.close()
        self.proc.wait(timeout=30)


@pytest.fixture
def scoped_monkeypatch():
    """A second MonkeyPatch for patches a test undoes mid-test.

    ``monkeypatch.undo()`` would also drop the autouse isolation env of ``experiments/conftest.py``
    (``WSI_EXPERIMENTS_RUNS_DIR``, ``WSI_JOBS_DIR``, ...), so the next benchmark run in the test would write
    its id sidecars into the real ``experiments/runs/phase8_benchmarks`` (08-18 finding).
    """
    with pytest.MonkeyPatch.context() as mp:
        yield mp


def test_phase8_benchmark_exit_codes_follow_shared_table(world, capsys, monkeypatch, scoped_monkeypatch):
    """XR-12 acceptance for the benchmark: gpu_busy 5 (no encoder load, no CPU fallback), cuda guard 2, integrity 3, missing 6."""
    import torch

    observed: dict[str, int] = {}
    touched: list[str] = []
    real_resolve = world.bench.resolve_device

    def recording_resolve(*args, **kwargs):
        touched.append("resolve_device")
        return real_resolve(*args, **kwargs)

    monkeypatch.setattr(world.bench, "resolve_device", recording_resolve)

    # (a) a lease held by another process: exit 5, never a CPU run
    with HeldLease():
        code, _, err = run(world, capsys, "--gpu-lease", "on", "--lease-wait-s", "0")
    payload = last_error(err)
    assert payload["error"] == "gpu_busy" and payload["reason"] and payload["message"]
    assert world.loader.loaded == [] and touched == []  # no encoder load, no device resolution
    assert not world.output.exists() and not world.sidecar.exists()
    observed["gpu_busy"] = code

    # (b) --gpu-lease off without --device cpu: exit 2 before any CUDA call
    def boom(*_a, **_k):
        raise AssertionError("CUDA must not be touched before the lease mode is validated")

    for name in ("is_available", "get_device_name", "mem_get_info", "reset_peak_memory_stats"):
        scoped_monkeypatch.setattr(torch.cuda, name, boom)
    code = world.bench.main(multi_args(world, "--device", "cuda", "--gpu-lease", "off"))
    err = capsys.readouterr().err
    assert one_error_line(err)["error"] == "gpu_lease_config"
    assert world.loader.loaded == [] and touched == []
    observed["lease_off_cuda"] = code
    scoped_monkeypatch.undo()  # drop the torch.cuda patches only; the isolation env and the loader patch stay

    # (c) integrity: --expect-feature-id differs
    code, _, err = run(world, capsys, "--expect-feature-id", f"{RESNET}=feat_ffffffffffffffff")
    assert last_error(err)["error"] == "feature_id_mismatch"
    observed["feature_id_mismatch"] = code

    # (d) missing features: --compare-cache holds no resnet cache
    empty = world.tmp / "no_cache"
    empty.mkdir()
    code, _, err = run(world, capsys, "--compare-cache", str(empty))
    assert last_error(err)["error"] == "missing_features"
    observed["missing_features"] = code

    assert observed == {"gpu_busy": 5, "lease_off_cuda": 2, "feature_id_mismatch": 3, "missing_features": 6}
    assert not {4, 7, 8} & set(observed.values())  # these codes never occur


def test_benchmark_lock_path_independent_of_cwd(world, capsys, monkeypatch):
    """The lock is ``gpu_lock_path()`` under the tmp ``WSI_JOBS_DIR`` whatever the CWD (D-46); paths resolve against the repo root."""
    expected = world.tmp / "jobs" / "gpu.lock"
    foreign = world.tmp / "elsewhere"
    foreign.mkdir()
    seen = []
    for cwd in (foreign, repo_root() / "src" / "backend"):
        monkeypatch.chdir(cwd)
        assert world.bench.gpu_lock_path() == gpu_lock_path() == expected
        code, out, err = run(world, capsys, output=world.tmp / f"out_{cwd.name}.json")
        assert code == 0, err[-2000:]
        seen.append(json.loads(out.strip().splitlines()[-1])["resolved_paths"]["gpu_lock"])
        assert world.bench._resolve("experiments/x.json") == repo_root() / "experiments" / "x.json"
    assert seen == [str(expected), str(expected)]
    assert list(foreign.iterdir()) == []  # nothing is created in the CWD


# =========================================================================== 08-15: --auto-select 40x (TCGA mode)
TCGA_ROLE, J2K_ROLE = "tcga_40x_bench_a", "tcga_j2k_bench_b"
BARCODE, UUID = "TCGA-AB-1234-01Z-00-DX1", "0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0"

#: ``(name, class, split, compression, mag_class, base pixels)``: three development slides per acquisition kind with
#: 4, 9 and 16 patches (the median pick is the 9-patch one) and one held-out slide per kind.
COHORT_SPECS = (
    ("d_jpeg_small", "neg", "train", "JPEG", "40x", 512),
    ("d_jpeg_mid", "pos", "val", "JPEG", "40x", 768),
    ("d_jpeg_big", "neg", "train", "JPEG", "40x", 1024),
    ("d_j2k_small", "pos", "train", "J2K", "40x", 512),
    ("d_j2k_mid", "neg", "val", "J2K", "40x", 768),
    ("d_j2k_big", "pos", "train", "J2K", "40x", 1024),
    ("t_jpeg", "neg", "test", "JPEG", "40x", 512),
    ("t_j2k", "pos", "test", "J2K", "40x", 512),
)
QC_HEADER = ["patient_id", "slide_id", "gdc_file_id", "class_label", "site_id", "split", "fold", "mpp_x",
             "objective_power", "mag_class", "compression", "qc_status"]


def write_pinned(path: Path, payload: dict) -> str:
    """A registry-style file plus its ``"<sha>  <name>"`` sidecar; returns the sha256."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode()
    path.write_bytes(data)
    sha = hashlib.sha256(data).hexdigest()
    path.with_name(path.name + ".sha256").write_text(f"{sha}  {path.name}\n")
    return sha


def write_qc(path: Path, cohort, **override) -> None:
    """``slides_qc.csv`` rows of the synthetic cohort (barcodes and GDC ids included: they must never leave the CLI)."""
    rows = []
    for i, (name, cls, split, compression, mag, _base) in enumerate(COHORT_SPECS):
        row = {
            "patient_id": f"{BARCODE[:12]}{i:02d}", "slide_id": cohort.ids[name], "gdc_file_id": UUID, "class_label": cls,
            "site_id": f"S{i:02d}", "split": split, "fold": "" if split == "test" else str(i % 3), "mpp_x": "0.2525",
            "objective_power": "40.0", "mag_class": mag, "compression": compression, "qc_status": "pass",
        }
        row.update(override.get(name, {}))
        rows.append(row)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=QC_HEADER)
        writer.writeheader()
        writer.writerows(rows)


@pytest.fixture
def cohort(tmp_path, monkeypatch):
    """A synthetic cohort: tiny slides, labels + task, manifests and resnet caches, QC table, registry and frozen split."""
    shared = _shared_conftest()
    raw, manifests = tmp_path / "cohort_raw", tmp_path / "cohort_manifests"
    raw.mkdir()
    lines = ["slide_id,slide_ref,patient_id,class_label,split,site_id,fold"]
    ids, slides, loaded = {}, {}, {}
    tiny_resnet = shared.make_tiny_encoder("cpu", DIMS[RESNET], encoder_id=RESNET, resize_to=64, resize_backend="torch")
    registry_rows = []
    for i, (name, cls, split, _comp, _mag, base) in enumerate(COHORT_SPECS):
        ref = f"{name}.tif"
        slides[name] = shared.make_textured_tiff(raw / ref, base=base, levels=1, seed=i)
        ids[name] = compute_slide_id(ref)
        fold = "" if split == "test" else str(i % 3)
        lines.append(",".join([ids[name], ref, f"PAT{i:03d}", cls, split, f"S{i:02d}", fold]))
        manifest = shared.build_manifest(slides[name], raw, manifests)
        outcome = extract_features(
            slide_path=slides[name], current_slide_version=slide_file_version(slides[name]), manifest=manifest,
            encoder=tiny_resnet, processed_dir=manifests, config=FeatureExtractionConfig(batch_size=8, num_workers=0, device="cpu"),
        )
        loaded[name] = manifest
        registry_rows.append({
            "slide_id": ids[name], "partition": "test" if split == "test" else "dev", "extraction_id": manifest.extraction_id,
            "patch_count": manifest.patch_count, "feature_id": outcome.entry.feature_id,
        })
    labels = tmp_path / "cohort_labels.csv"
    labels.write_text("\n".join(lines) + "\n")
    task_path = tmp_path / "cohort_task.yaml"
    task_path.write_text(yaml.safe_dump({
        "task_id": "synthetic_cohort", "task_name": "Synthetic cohort", "label_mapping": {"neg": 0, "pos": 1},
        "dataset_manifest": labels.name, "dataset": {"synthetic": True, "cohort_id": "coh_synthetic0002"},
    }))
    task = load_task_config(task_path)
    dataset = load_labeled_dataset(task.dataset_manifest, task, data_dir=None, require_files=False)
    splits_dir = tmp_path / "splits" / "synthetic_cohort"
    split_path = splits_dir / "cv_split_v1.json"
    split_sha = write_cv_split(
        split_path, make_cv_split(dataset, CVConfig(n_folds=2, n_repeats=1, grouping="patient", test_strategy="predefined")),
        dataset,
    )
    registry_path = splits_dir / "cohort_extractions_v1.json"
    registry_sha = write_pinned(registry_path, {
        "schema": "cohort-extractions/1.0", "task_id": task.task_id, "cohort_id": "coh_synthetic0002",
        "dataset_sha256": dataset.sha256, "encoder_id": RESNET, "slides": registry_rows,
    })
    bench = _load_script()
    loader = tiny_loader(shared)
    monkeypatch.setattr(bench, "load_encoder", loader)
    world = SimpleNamespace(
        tmp=tmp_path, shared=shared, raw=raw, manifests=manifests, task=task_path, ids=ids, slides=slides,
        manifest_of=loaded, registry=registry_path, registry_sha=registry_sha, registry_rows=registry_rows,
        split=split_path, split_sha=split_sha, qc=tmp_path / "slides_qc.csv", bench=bench, loader=loader,
        output=tmp_path / "out" / "phase8_multi_encoder_tcga40x.json", sidecar_dir=tmp_path / "phase8_benchmarks",
        dataset=dataset, rewrite_registry=lambda payload: write_pinned(registry_path, payload),
    )
    write_qc(world.qc, world)
    return world


def auto_args(cohort, *extra: str, ids: tuple[str, ...] = CATALOGUE, output: Path | None = None) -> list[str]:
    return [
        "--auto-select", "40x", "--task-config", str(cohort.task), "--data-dir", str(cohort.raw),
        "--manifests-root", str(cohort.manifests), "--extractions-in", str(cohort.registry),
        "--split-file", str(cohort.split), "--qc-csv", str(cohort.qc), "--weights-dir", str(cohort.tmp / "weights"),
        *encoder_flags(*ids), "--device", "cpu", "--gpu-lease", "off", "--subset", "64", "--read-workers", "0",
        "--num-workers-list", "2,4", "--thermal-minutes", "0.02", "--thermal-interval-s", "0.5",
        "--output", str(output or cohort.output), *extra,
    ]


def run_auto(cohort, capsys, *extra: str, **kwargs) -> tuple[int, str, str]:
    code = cohort.bench.main(auto_args(cohort, *extra, **kwargs))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def sidecar_path(cohort, role: str) -> Path:
    return cohort.sidecar_dir / f"phase8_bench_ids_{role}.json"


# --------------------------------------------------------------------------- 08-15 task 1 (tracer): TCGA mode end to end
def test_benchmark_auto_select_tcga_payload_shape(cohort, capsys):
    code, out, err = run_auto(cohort, capsys)
    assert code == 0, err[-2000:] + out[-2000:]
    assert cohort.loader.loaded == list(CATALOGUE)  # every encoder loaded once, after the gate

    text = cohort.output.read_text(encoding="utf-8")
    committed = json.loads(text)
    assert _deep_key_tree(committed) == _deep_key_tree(PHASE8_BENCH_TCGA40X)
    assert_committed_json_clean(committed)
    assert committed["slide_role"] == TCGA_ROLE and committed["honesty_level"] == "SYNTHETIC-TESTED"
    jpeg_id, j2k_id = cohort.ids["d_jpeg_mid"], cohort.ids["d_j2k_mid"]  # the median dev slide of each kind
    assert committed["patch_count"] == cohort.manifest_of["d_jpeg_mid"].patch_count == 9
    assert committed["slide"] == {"mpp_x": 0.2525, "mag_class": "40x", "objective_power": 40.0, "compression": "JPEG"}
    assert committed["selection"] == {"rule": "D-42", "mag_class": "40x", "compression": "JPEG",
                                      "compression_relaxed": False, "n_candidates": 3}

    j2k = committed["j2k"]
    assert j2k["slide_role"] == J2K_ROLE and j2k["patch_count"] == cohort.manifest_of["d_j2k_mid"].patch_count
    assert j2k["slide"]["compression"] == "J2K"
    assert j2k["selection"] == {"rule": "D-42", "mag_class": "40x", "compression": "J2K",
                                "compression_relaxed": False, "n_candidates": 3}
    assert [r["num_workers"] for r in j2k["read_throughput"]] == [2, 2, 4, 4]  # a cold pass and a warm repeat each
    assert {(tuple(c["encoders"]), c["num_workers"]) for c in j2k["configs"]} >= {((CONVNEXT, SWIN), 2), ((CONVNEXT, SWIN), 4)}
    assert {(c["encoders"] == [CONVNEXT, SWIN], c["num_workers"]) for c in committed["configs"]} >= {(True, 2), (True, 4)}

    projection = committed["cohort_projection"]
    assert projection["total_patches"] == sum(r["patch_count"] for r in cohort.registry_rows) == 66
    assert {c: v["patches"] for c, v in projection["by_compression"].items()} == {"JPEG": 33, "J2K": 33}
    assert all(v["dual_patches_per_second"] > 0 for v in projection["by_compression"].values())
    assert projection["num_workers"] in (2, 4) and projection["projected_hours_dual"] >= 0
    assert projection["split_across_nights"] is False

    thermal = committed["thermal"]
    assert thermal["minutes"] == 0.02 and thermal["sample_interval_s"] == 0.5 and thermal["samples"]
    assert {"t_s", "patches_per_second", "read_wait_share", "temperature_c", "sw_power_cap"} <= set(thermal["samples"][0])
    assert set(thermal["power"]) == {"ac_online", "power_profile"}

    # inputs[]: the two id sidecars (exact bytes), then the frozen split and the extraction registry
    sidecars = {role: sidecar_path(cohort, role) for role in (TCGA_ROLE, J2K_ROLE)}
    assert committed["inputs"] == [
        artifact_ref(f"phase8_bench_ids_{TCGA_ROLE}", hashlib.sha256(sidecars[TCGA_ROLE].read_bytes()).hexdigest()),
        artifact_ref(f"phase8_bench_ids_{J2K_ROLE}", hashlib.sha256(sidecars[J2K_ROLE].read_bytes()).hexdigest()),
        artifact_ref("cv_split_v1", hashlib.sha256(cohort.split.read_bytes()).hexdigest()),
        artifact_ref("cohort_extractions_v1", hashlib.sha256(cohort.registry.read_bytes()).hexdigest()),
    ]
    assert committed["inputs"][2]["sha256"] == cohort.split_sha and committed["inputs"][3]["sha256"] == cohort.registry_sha

    # id sidecars: the real ids and pins, registry profile
    jpeg_side, j2k_side = (json.loads(sidecars[r].read_text()) for r in (TCGA_ROLE, J2K_ROLE))
    assert _deep_key_tree(jpeg_side) == _deep_key_tree(PHASE8_BENCH_IDS_SIDECAR)
    assert set(j2k_side) == set(PHASE8_BENCH_IDS_SIDECAR) and j2k_side["resnet_parity"] is None
    for sidecar, slide_id, name in ((jpeg_side, jpeg_id, "d_jpeg_mid"), (j2k_side, j2k_id, "d_j2k_mid")):
        assert_public_payload_clean(sidecar)
        manifest = cohort.manifest_of[name]
        assert (sidecar["slide_id"], sidecar["extraction_id"], sidecar["patch_count"]) == (
            slide_id, manifest.extraction_id, manifest.patch_count)
        assert sidecar["partition"] == "dev" and set(sidecar["feature_ids"]) == set(CATALOGUE)
        assert sidecar["cv_split_sha256"] == cohort.split_sha and sidecar["cohort_extractions_sha256"] == cohort.registry_sha
    registry_resnet_id = next(r["feature_id"] for r in cohort.registry_rows if r["slide_id"] == jpeg_id)
    assert jpeg_side["resnet_parity"] == {"expected_feature_id": registry_resnet_id, "feature_id": registry_resnet_id}
    assert committed["resnet_parity"]["feature_id_equal"] is True and committed["resnet_parity"]["min_cos"] >= 0.9999
    from wsi_ai.features.extractor import build_feature_identity as identity_of

    j2k_encoder = cohort.shared.make_tiny_encoder("cpu", DIMS[CONVNEXT], encoder_id=CONVNEXT, resize_to=64, resize_backend="torch")
    assert j2k_side["feature_ids"][CONVNEXT] == identity_of(cohort.manifest_of["d_j2k_mid"], j2k_encoder).feature_id()

    # privacy: ids only in the sidecars; no file name, barcode, UUID or path anywhere else
    everything = text + out + err
    for forbidden in (".tif", "d_jpeg", "d_j2k", "t_jpeg", "t_j2k", "TCGA-", BARCODE[:12], UUID, "cohort_raw"):
        assert forbidden not in everything, forbidden  # stdout has absolute output paths, never a slide path
    assert str(cohort.tmp) not in text  # the committed file has no path at all
    assert not re.search(r"(slide|ext|feat|inf|job|pat)_[0-9a-f]{16}", text)
    for sidecar_file in sidecars.values():
        assert BARCODE[:12] not in sidecar_file.read_text() and UUID not in sidecar_file.read_text()
    summary = json.loads(out.strip().splitlines()[-1])
    assert summary["slide_id"] == jpeg_id and summary["j2k"] == {"slide_role": J2K_ROLE, "slide_id": j2k_id}
    assert summary["cohort_rule"]["num_workers"] == projection["num_workers"]


# --------------------------------------------------------------------------- 08-15 task 2: thermal sampling, cold reads, power state
SMI_LINE = "41, 1755, 35.20, 97, 2310, 0x0000000000000001, Not Active, Not Active, Active"


def test_parse_thermal_sample():
    bench = _load_script()
    assert bench.parse_thermal_sample(SMI_LINE) == {
        "temperature_c": 41, "clocks_sm_mhz": 1755, "power_draw_w": 35.2, "utilization_gpu_percent": 97,
        "memory_used_mib": 2310, "clocks_event_reasons_active": "0x0000000000000001",
        "hw_thermal_slowdown": False, "sw_thermal_slowdown": False, "sw_power_cap": True,
    }
    sample = bench.parse_thermal_sample("[N/A], 1755, [N/A], 97, 2310, [N/A], [Not Supported], Active, Not Active")
    assert sample["temperature_c"] is None and sample["power_draw_w"] is None
    assert sample["clocks_event_reasons_active"] is None and sample["hw_thermal_slowdown"] is None
    assert sample["clocks_sm_mhz"] == 1755 and sample["sw_thermal_slowdown"] is True and sample["sw_power_cap"] is False
    assert set(bench.parse_thermal_sample("garbage").values()) == {None}  # malformed line: all None, no exception
    assert set(bench.parse_thermal_sample("").values()) == {None}


def test_query_thermal_sample_uses_fixed_argv_and_survives_a_missing_binary(monkeypatch):
    bench = _load_script()
    seen = {}

    def fake_run(argv, **kwargs):
        seen.update(argv=argv, kwargs=kwargs)
        return SimpleNamespace(stdout=SMI_LINE + "\n", returncode=0)

    monkeypatch.setattr(bench.subprocess, "run", fake_run)
    assert bench.query_thermal_sample()["temperature_c"] == 41
    assert isinstance(seen["argv"], list) and seen["argv"][0] == "nvidia-smi"
    assert "clocks_event_reasons.sw_power_cap" in seen["argv"][1] and seen["kwargs"]["timeout"] == 10
    assert "shell" not in seen["kwargs"]

    def missing(*_a, **_k):
        raise FileNotFoundError("nvidia-smi")

    monkeypatch.setattr(bench.subprocess, "run", missing)
    assert set(bench.query_thermal_sample().values()) == {None}


def test_drift_pct_rounding_and_zero():
    bench = _load_script()
    assert bench.drift_pct(150.0, 141.0) == 6.0
    assert bench.drift_pct(150.0, 140.9) == 6.07
    assert bench.drift_pct(100.0, 103.5) == -3.5  # a rate that rose is a negative drift
    assert bench.drift_pct(150.0, 150.0) == 0.0
    assert bench.drift_pct(0, 141.0) is None and bench.drift_pct(None, 141.0) is None
    assert bench.drift_pct(150.0, None) is None


class FakeClock:
    """A deterministic clock: every ``step`` advances it by 0.125 s (exact in binary floating point)."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_thermal_loop_records_windows():
    bench = _load_script()
    clock = FakeClock()

    def step():
        clock.now += 0.125
        # the first 1.5 s read 8 patches per step (64/s), later windows 4 per step (32/s); 0.01 s of every step is data wait
        return (8 if clock.now <= 1.5 else 4), 0.01

    result = bench.thermal_loop(
        step, minutes=0.05, interval_s=0.5, clock=clock,
        query=lambda: {"temperature_c": 61, "sw_power_cap": False}, power=lambda: {"ac_online": True, "power_profile": "performance"},
    )
    samples = result["samples"]
    assert len(samples) == 6 and result["minutes"] == 0.05 and result["sample_interval_s"] == 0.5
    assert [s["t_s"] for s in samples] == [0.5, 1.0, 1.5, 2.0, 2.5, 3.0]
    for sample in samples:
        assert {"t_s", "patches_per_second", "read_wait_share", "temperature_c", "sw_power_cap"} <= set(sample)
        assert sample["read_wait_share"] == 0.08  # 4 steps x 0.01 s over 0.5 s
    assert [s["patches_per_second"] for s in samples] == [64.0, 64.0, 64.0, 32.0, 32.0, 32.0]
    # span = min(300, 3 s / 3) = 1 s: the first window pair against the last window pair
    assert result["rate_first_5min"] == 64.0 and result["rate_last_5min"] == 32.0 and result["drift_pct"] == 50.0
    assert result["power"] == {"ac_online": True, "power_profile": "performance"}


def test_thermal_loop_with_the_real_clock_and_a_short_run():
    bench = _load_script()
    import time

    def step():
        time.sleep(0.01)
        return 2, 0.001

    result = bench.thermal_loop(step, minutes=0.01, interval_s=0.2, query=dict, power=dict)
    assert len(result["samples"]) >= 2
    assert result["rate_first_5min"] is not None and result["drift_pct"] is not None
    only = bench.thermal_loop(step, minutes=0.005, interval_s=30.0, query=dict, power=dict)
    assert len(only["samples"]) == 1  # a run shorter than half an interval still records its single window


def test_gpu_memory_probe_spawns_no_process(monkeypatch):
    """WR-06: the sampler's GPU probe is an in-process ``torch.cuda.mem_get_info`` call, never an ``nvidia-smi`` spawn."""
    bench = _load_script()

    def no_spawn(*_a, **_k):
        raise AssertionError("the GPU probe must not spawn a process")

    monkeypatch.setattr(bench.subprocess, "run", no_spawn)
    monkeypatch.setattr(bench.torch.cuda, "mem_get_info", lambda: (3 * 2**30, 8 * 2**30))
    assert bench.gpu_memory_used_mib() == 5 * 1024

    def broken():
        raise RuntimeError("no CUDA driver")

    monkeypatch.setattr(bench.torch.cuda, "mem_get_info", broken)
    assert bench.gpu_memory_used_mib() is None


def test_drop_page_cache_advises_dontneed(tmp_path, monkeypatch):
    bench = _load_script()
    target = tmp_path / "slide_stand_in.bin"
    target.write_bytes(b"x")
    calls = []
    monkeypatch.setattr(os, "posix_fadvise", lambda fd, offset, length, advice: calls.append((offset, length, advice)))
    assert bench.drop_page_cache(target) is True
    assert calls == [(0, 0, os.POSIX_FADV_DONTNEED)]
    assert bench.drop_page_cache(tmp_path / "missing.bin") is False
    monkeypatch.delattr(os, "posix_fadvise")  # a platform without it: nothing is dropped and the caller labels cold: false
    assert bench.drop_page_cache(target) is False


def test_cold_measurements_drop_page_cache(cohort, capsys, monkeypatch):
    bench = cohort.bench
    real = bench.drop_page_cache
    dropped: list[Path] = []
    monkeypatch.setattr(bench, "drop_page_cache", lambda path: dropped.append(Path(path)) or True)
    code, out, err = run_auto(cohort, capsys)
    assert code == 0, err[-2000:] + out[-2000:]
    committed = json.loads(cohort.output.read_text())
    jpeg, j2k = cohort.slides["d_jpeg_mid"], cohort.slides["d_j2k_mid"]

    # a cold pass (page cache dropped first) and then a warm repeat per worker count; every config is a cold pass
    assert [(r["num_workers"], r["cold"]) for r in committed["read_throughput"]] == [(0, True), (0, False)]
    assert [(r["num_workers"], r["cold"]) for r in committed["j2k"]["read_throughput"]] == [
        (2, True), (2, False), (4, True), (4, False)]
    assert all(c["cold"] is True for c in [*committed["configs"], *committed["j2k"]["configs"]])
    # one drop per cold measurement and none before a warm one; the full cold extraction drops too
    jpeg_drops = 1 + len(committed["configs"]) + 1
    j2k_drops = 2 + len(committed["j2k"]["configs"])
    assert dropped.count(jpeg) == jpeg_drops and dropped.count(j2k) == j2k_drops and len(dropped) == jpeg_drops + j2k_drops

    # a platform without posix_fadvise: nothing is dropped and nothing is labelled cold
    monkeypatch.setattr(bench, "drop_page_cache", real)
    monkeypatch.delattr(os, "posix_fadvise")
    code, out, err = run_auto(cohort, capsys)
    assert code == 0, err[-2000:] + out[-2000:]
    committed = json.loads(cohort.output.read_text())
    rows = [*committed["read_throughput"], *committed["configs"], *committed["j2k"]["read_throughput"], *committed["j2k"]["configs"]]
    assert rows and all(r["cold"] is False for r in rows)


def test_cmu1_mode_is_warm_and_only_the_cold_extraction_drops_the_cache(world, capsys, monkeypatch):
    dropped: list[Path] = []
    monkeypatch.setattr(world.bench, "drop_page_cache", lambda path: dropped.append(Path(path)) or True)
    code, out, err = run(world, capsys)
    assert code == 0, err[-2000:] + out[-2000:]
    committed = json.loads(world.output.read_text())
    assert all(r["cold"] is False for r in [*committed["read_throughput"], *committed["configs"]])
    assert dropped == [world.slide]  # the "cold" extraction measurement only


def test_power_state_absent_is_none(tmp_path, monkeypatch):
    bench = _load_script()

    def missing(*_a, **_k):
        raise FileNotFoundError("powerprofilesctl")

    monkeypatch.setattr(bench.subprocess, "run", missing)
    assert bench.power_state(root=tmp_path / "no_power_supply") == {"ac_online": None, "power_profile": None}

    supplies = tmp_path / "power_supply"
    for name, kind, online in (("AC", "Mains", "1"), ("BAT0", "Battery", None), ("USB", "USB", "0")):
        (supplies / name).mkdir(parents=True)
        (supplies / name / "type").write_text(kind + "\n")
        if online is not None:
            (supplies / name / "online").write_text(online + "\n")
    calls = []

    def fake_run(argv, **kwargs):
        calls.append((argv, kwargs))
        return SimpleNamespace(stdout="performance\n", returncode=0)

    monkeypatch.setattr(bench.subprocess, "run", fake_run)
    assert bench.power_state(root=supplies) == {"ac_online": True, "power_profile": "performance"}
    assert calls[0][0] == ["powerprofilesctl", "get"] and "shell" not in calls[0][1] and calls[0][1]["timeout"] <= 10
    (supplies / "AC" / "online").write_text("0\n")  # on battery: the mains supply is offline, the USB one is ignored
    assert bench.power_state(root=supplies)["ac_online"] is False
    monkeypatch.setattr(bench.subprocess, "run", lambda *_a, **_k: SimpleNamespace(stdout="not a profile!\n", returncode=0))
    assert bench.power_state(root=supplies)["power_profile"] is None  # junk output is never recorded


# --------------------------------------------------------------------------- 08-15 task 3: auto-select guards and the XR-17 benchmark half
def forbid_work(cohort, monkeypatch) -> list[str]:
    """Fail the test if a GPU session, a device resolution, an encoder load or a cold read is attempted."""
    import wsi_ai.runtime.gpu_session as gpu_session_module

    touched: list[str] = []

    def forbidden(name):
        def _fail(*_a, **_k):
            touched.append(name)
            raise AssertionError(f"must not call {name}")
        return _fail

    monkeypatch.setattr(gpu_session_module, "GpuLease", forbidden("GpuLease"))
    for name in ("gpu_session", "resolve_device", "load_encoder", "drop_page_cache", "measure_multi"):
        monkeypatch.setattr(cohort.bench, name, forbidden(name))
    return touched


def assert_nothing_happened(cohort, touched: list[str]) -> None:
    """No lease file, no sidecar, no committed file, no encoder, no processed output."""
    assert touched == [] and cohort.loader.loaded == []
    jobs = cohort.tmp / "jobs"
    assert not jobs.exists() or list(jobs.iterdir()) == []  # no lease taken
    assert not cohort.output.exists() and not cohort.sidecar_dir.exists()


def one_line_error(err: str) -> dict:
    return one_error_line(err)


def test_benchmark_cli_guards(cohort, capsys, monkeypatch):
    touched = forbid_work(cohort, monkeypatch)
    bench = cohort.bench
    base = auto_args(cohort)

    def without(*flags: str) -> list[str]:
        out, skip = [], 0
        for i, arg in enumerate(base):
            if skip:
                skip -= 1
            elif arg in flags:
                skip = 1
            else:
                out.append(arg)
        return out

    cases = {
        # both modes, neither mode, only one worker count
        "auto_select_with_slide": [*base, "--slide", str(cohort.slides["d_jpeg_mid"]), "--manifest", str(cohort.tmp)],
        "auto_select_with_slide_only_manifest": [*base, "--manifest", str(cohort.tmp)],
        "no_slide_mode": ["--multi", "--device", "cpu", "--gpu-lease", "off", "--output", str(cohort.output)],
        "workers_2_and_4_required": [*without("--num-workers-list"), "--num-workers-list", "2"],
        "workers_2_and_4_required_only_4": [*without("--num-workers-list"), "--num-workers-list", "0,4"],
        # WR-01: the D-43 rule reads one dual config per worker count, so one batch size only
        "single_batch_size_required": [*without("--batch-sizes"), "--batch-sizes", "16,32"],
        # missing inputs / dual encoders / foreign flags / thermal interval
        "auto_select_inputs": without("--qc-csv"),
        "dual_encoders_required": [*without("--encoder-id"), "--encoder-id", RESNET],
        "expect_feature_id_with_auto_select": [*base, "--expect-feature-id", f"{RESNET}=feat_0000000000000000"],
        "thermal_interval": [*without("--thermal-interval-s"), "--thermal-interval-s", "61"],
        "thermal_interval_zero": [*without("--thermal-interval-s"), "--thermal-interval-s", "0"],
        "usage": [*without("--thermal-minutes"), "--thermal-minutes", "-1"],
        "auto_flags_without_auto_select": [
            "--multi", "--slide", str(cohort.slides["d_jpeg_mid"]), "--manifest", str(cohort.tmp), "--qc-csv", str(cohort.qc),
            "--device", "cpu", "--gpu-lease", "off",
        ],
    }
    for name, argv in cases.items():
        code = bench.main(argv)
        payload = one_line_error(capsys.readouterr().err)
        assert code == 2, name
        assert payload["error"] == "usage" and payload["message"], name
        expected_reason = name.removesuffix("_only_manifest").removesuffix("_only_4").removesuffix("_zero")
        assert payload["reason"] in (expected_reason, name) or name == "usage", (name, payload)
    # --gpu-lease off without --device cpu is refused before any CUDA call, in this mode too
    code = bench.main(auto_args(cohort, "--device", "cuda", "--gpu-lease", "off"))
    assert code == 2 and one_line_error(capsys.readouterr().err)["error"] == "gpu_lease_config"
    assert_nothing_happened(cohort, touched)


def snapshot(*paths: Path) -> dict[Path, bytes]:
    return {path: path.read_bytes() for path in paths}


def restore(saved: dict[Path, bytes]) -> None:
    for path, data in saved.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def test_benchmark_refuses_missing_upstream_artifacts(cohort, capsys, scoped_monkeypatch):
    """XR-17 runtime check: no QC, registry or split -> exit 2 naming the upstream plan; a pin that differs -> exit 3."""
    touched = forbid_work(cohort, scoped_monkeypatch)
    registry_sidecar = cohort.registry.with_name(cohort.registry.name + ".sha256")
    split_sidecar = cohort.split.with_name(cohort.split.name + ".sha256")
    pinned = snapshot(cohort.qc, cohort.registry, registry_sidecar, cohort.split, split_sidecar)

    def refused(expected_code: int) -> dict:
        code, out, err = run_auto(cohort, capsys, "--gpu-lease", "on")  # a lease would be taken if the gate let it through
        payload = one_line_error(err)
        assert code == expected_code and out == "", (code, payload)
        assert_nothing_happened(cohort, touched)
        return payload

    # absent artefacts: exit 2 precondition_missing naming the plan that produces each one
    for path, token in ((cohort.qc, "06-03"), (cohort.registry, "07-01"), (cohort.split, "07-02 split freeze")):
        path.unlink()
        payload = refused(2)
        assert payload["error"] == "precondition_missing" and token in payload["message"], token
        restore(pinned)
    cohort.qc.unlink()  # upstream order: the QC gate (06-03) is named first when several artefacts are missing
    cohort.registry.unlink()
    assert "06-03" in refused(2)["message"]
    restore(pinned)

    # pins that differ: exit 3 (a sidecar that disagrees, is missing or a file of another dataset)
    registry_sidecar.write_text(f"{'0' * 64}  {cohort.registry.name}\n")
    assert refused(3)["error"] == "extractions_sidecar_mismatch"
    restore(pinned)
    registry_sidecar.unlink()
    assert refused(3)["error"] == "extractions_sidecar_missing"
    restore(pinned)
    split_sidecar.write_text(f"{'1' * 64}  {cohort.split.name}\n")
    assert refused(3)["error"] == "split_sidecar_mismatch"
    restore(pinned)
    registry = json.loads(cohort.registry.read_text())
    registry["dataset_sha256"] = "2" * 64
    cohort.rewrite_registry(registry)
    assert refused(3)["error"] == "extractions_mismatch"
    restore(pinned)
    split = json.loads(cohort.split.read_text())
    split["dataset_sha256"] = "3" * 64
    write_pinned(cohort.split, split)
    assert refused(3)["error"] == "split_integrity"
    restore(pinned)

    # the same command runs once everything is restored (the gate is the only thing that stopped it)
    scoped_monkeypatch.undo()  # the forbid_work patches only: the isolation env must stay (sidecars go to tmp)
    code, out, err = run_auto(cohort, capsys)
    assert code == 0, err[-2000:] + out[-2000:]
    assert cohort.sidecar_dir.is_dir() and any(cohort.sidecar_dir.iterdir())  # written under tmp, never the real runs dir


def test_benchmark_blocked_without_j2k_or_dev_candidate(cohort, capsys, monkeypatch):
    touched = forbid_work(cohort, monkeypatch)
    dev_j2k = ("d_j2k_small", "d_j2k_mid", "d_j2k_big")

    def blocked(label: str) -> None:
        code, out, err = run_auto(cohort, capsys, "--gpu-lease", "on")
        assert code == 2 and f"BLOCKED: {label}" in out, (out, err)
        payload = one_line_error(err)
        assert payload["error"] == "blocked" and payload["message"].startswith(label)
        for name, slide_id in cohort.ids.items():  # neither ids nor file names of any slide in the message
            assert slide_id not in out + err and name not in out + err
        assert_nothing_happened(cohort, touched)

    # no development J2K slide (the held-out J2K slide exists but a test slide is never used; J2K never relaxes)
    write_qc(cohort.qc, cohort, **{name: {"compression": "JPEG"} for name in dev_j2k})
    blocked("J2K")
    # only held-out 40x slides: no development candidate of any kind
    write_qc(cohort.qc, cohort, **{name: {"mag_class": "20x"} for name, *_ in COHORT_SPECS if not name.startswith("t_")})
    blocked("JPEG")
    # a failed QC row is never a candidate either
    write_qc(cohort.qc, cohort, **{name: {"qc_status": "fail"} for name in dev_j2k})
    blocked("J2K")


def test_benchmark_vocabulary_drift_exits_3(cohort, capsys, monkeypatch):
    touched = forbid_work(cohort, monkeypatch)
    write_qc(cohort.qc, cohort, d_jpeg_mid={"compression": "jpeg2000"})  # not a Phase 6 vocabulary value
    code, out, err = run_auto(cohort, capsys, "--gpu-lease", "on")
    assert code == 3 and one_line_error(err)["error"] == "qc_inconsistent"
    assert_nothing_happened(cohort, touched)
    write_qc(cohort.qc, cohort, d_jpeg_mid={"split": "test"})  # the QC split disagrees with the registry partition
    code, out, err = run_auto(cohort, capsys, "--gpu-lease", "on")
    assert code == 3 and one_line_error(err)["error"] == "qc_inconsistent"
    assert_nothing_happened(cohort, touched)


def test_benchmark_missing_manifest_exits_6(cohort, capsys, scoped_monkeypatch):
    touched = forbid_work(cohort, scoped_monkeypatch)
    jpeg, j2k = cohort.manifest_of["d_jpeg_mid"], cohort.manifest_of["d_j2k_mid"]
    registry_by_id = {r["slide_id"]: r for r in cohort.registry_rows}

    def failing(expected_code: int, error: str, reason: str) -> None:
        code, out, err = run_auto(cohort, capsys, "--gpu-lease", "on")
        payload = one_line_error(err)
        assert (code, payload["error"], payload["reason"]) == (expected_code, error, reason), payload
        for slide_id in cohort.ids.values():
            assert slide_id not in out + err
        assert_nothing_happened(cohort, touched)

    # the picked JPEG slide's manifest directory is absent
    backup = cohort.tmp / "manifest_backup"
    shutil.move(str(jpeg.directory), str(backup))
    failing(6, "missing_features", "manifest_missing")
    shutil.move(str(backup), str(jpeg.directory))
    # ... or the J2K slide's
    shutil.move(str(j2k.directory), str(backup))
    failing(6, "missing_features", "manifest_missing")
    shutil.move(str(backup), str(j2k.directory))
    # the registry's resnet cache of the JPEG slide is absent
    cache = cohort.manifests / jpeg.slide_id / "features" / registry_by_id[jpeg.slide_id]["feature_id"]
    shutil.move(str(cache), str(backup))
    failing(6, "missing_features", "resnet_cache_missing")
    shutil.move(str(backup), str(cache))
    # a manifest that reports another slide id or another extraction id is an integrity error (exit 3)
    manifest_file = jpeg.directory / MANIFEST_FILENAME
    original = manifest_file.read_bytes()
    for key in ("slide_id", "extraction_id"):
        meta = json.loads(original)
        meta[key] = cohort.manifest_of["d_jpeg_small"].metadata[key]
        manifest_file.write_text(json.dumps(meta))
        failing(3, "manifest_mismatch", "manifest_mismatch")
    manifest_file.write_bytes(original)
    # the slide file itself is missing under --data-dir: a precondition, not a measurement
    slide = cohort.slides["d_jpeg_mid"]
    slide.rename(slide.with_suffix(".moved"))
    failing(2, "precondition_missing", "slide_missing")
    slide.with_suffix(".moved").rename(slide)

    scoped_monkeypatch.undo()  # the forbid_work patches only: the isolation env must stay (sidecars go to tmp)
    code, out, err = run_auto(cohort, capsys)
    assert code == 0, err[-2000:] + out[-2000:]  # restored: the run goes through
    assert cohort.sidecar_dir.is_dir() and any(cohort.sidecar_dir.iterdir())  # written under tmp, never the real runs dir
