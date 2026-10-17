"""Phase 8 additions of ``experiments/prepare_features.py`` (08-13): the cohort multi-encoder run and ``--verify-only``.

Everything is SYNTHETIC: tiny tiled TIFFs, randomly initialised tiny encoders registered under synthetic encoder ids
(dummy weight files whose sha is the pin) and the real resnet weights (CPU) for part 0, so a Phase 7 run can write the
manifests, the part-0 caches and the pinned registry the Phase 8 run then reads. Nothing here is a performance claim, and
every output lands in a tmp dir (``--device cpu --gpu-lease off``, tmp ``WSI_JOBS_DIR``; D-48).
"""

from __future__ import annotations

import dataclasses
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from test_prepare_features_batch import (
    EXPERIMENTS,
    WEIGHTS,
    WSI_AI_SRC,
    make_world,
    run_main,
)
from wsi_ai.features.encoder_specs import (
    DEFAULT_ENCODER_ID,
    ENCODER_SPECS,
    encoder_weights_path,
    file_sha256,
)

prepare_features = pytest.importorskip("prepare_features")
pytestmark = pytest.mark.skipif(
    not (WEIGHTS / DEFAULT_ENCODER_ID).is_dir(), reason="encoder weights not installed"
)

SYN_A, SYN_B = "syn_enc_a", "syn_enc_b"
SYNTHETIC_DIMS = {SYN_A: 16, SYN_B: 8}


def _shared_make_tiny_encoder():
    """``make_tiny_encoder`` of ``src/ai/tests/conftest.py`` (loaded by path: ``conftest`` names a different module here)."""
    path = Path(WSI_AI_SRC) / "tests" / "conftest.py"
    spec = importlib.util.spec_from_file_location("wsi_ai_tests_shared_conftest", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module.make_tiny_encoder


class Synthetic:
    """Registers synthetic encoders (dummy weights pinned by sha) and routes ``load_encoder`` to them or the real one."""

    def __init__(self, monkeypatch, tmp_path: Path) -> None:
        make_tiny_encoder = _shared_make_tiny_encoder()
        self.make_tiny_encoder = make_tiny_encoder
        self.weights_dir = tmp_path / "weights"
        self.weights_dir.mkdir()
        (self.weights_dir / DEFAULT_ENCODER_ID).symlink_to(WEIGHTS / DEFAULT_ENCODER_ID)
        self.loaded: list[str] = []
        self.shas: dict[str, str] = {}
        for encoder_id, dim in SYNTHETIC_DIMS.items():
            tiny = make_tiny_encoder("cpu", dim, encoder_id=encoder_id, resize_to=64, resize_backend="torch")
            spec = dataclasses.replace(tiny.spec, weights_filename="weights.bin")
            path = encoder_weights_path(spec, self.weights_dir)
            path.parent.mkdir(parents=True)
            path.write_bytes(f"synthetic weights of {encoder_id}".encode())
            self.shas[encoder_id] = file_sha256(path)
            monkeypatch.setitem(
                ENCODER_SPECS, encoder_id, dataclasses.replace(spec, weights_sha256_prefix=self.shas[encoder_id])
            )
        self._real_load = prepare_features.load_encoder
        monkeypatch.setattr(prepare_features, "load_encoder", self._load)

    def _load(self, config, device="auto"):
        self.loaded.append(config.encoder_id)
        if config.encoder_id in SYNTHETIC_DIMS:
            return self.make_tiny_encoder(
                "cpu", SYNTHETIC_DIMS[config.encoder_id], encoder_id=config.encoder_id, resize_to=64,
                resize_backend="torch", weights_sha256=self.shas[config.encoder_id],
            )
        return self._real_load(config, device)


@pytest.fixture
def synthetic(monkeypatch, tmp_path) -> Synthetic:
    return Synthetic(monkeypatch, tmp_path)


def cohort_specs() -> list[dict]:
    return [
        {"name": "c", "cls": "neg", "split": "test"},
        {"name": "a", "cls": "pos", "split": "train"},
        {"name": "b", "cls": "neg", "split": "val"},
    ]


def _args(world: dict, synthetic: Synthetic, *extra: str) -> list[str]:
    """The Phase 7 flag set of ``base_args`` with the synthetic weights dir and no default report."""
    return [
        "--task-config", str(world["task"]), "--data-dir", str(world["raw"]),
        "--processed-dir", str(world["processed"]), "--weights-dir", str(synthetic.weights_dir),
        "--native-level", "0", "--device", "cpu", "--gpu-lease", "off", "--num-workers", "0", "--batch-size", "8",
        *extra,
    ]


def _registry_path(world: dict) -> Path:
    return world["tmp"] / "splits" / "synthetic_prep" / "cohort_extractions_v1.json"


def phase7_run(world: dict, synthetic: Synthetic, capsys) -> Path:
    """A Phase 7 run (part 0 only): manifests, resnet caches and the pinned registry + sidecar."""
    registry = _registry_path(world)
    report = world["tmp"] / "p7_run" / "prepare_report.json"
    code, out, err = run_main(capsys, _args(world, synthetic, "--report", str(report), "--extractions-out", str(registry)))
    assert code == 0, err[-2000:] + out[-2000:]
    assert registry.is_file() and synthetic.loaded == [DEFAULT_ENCODER_ID]
    synthetic.loaded.clear()
    return registry


def encoder_flags(*ids: str) -> list[str]:
    flags: list[str] = []
    for encoder_id in ids:
        flags += ["--encoder-id", encoder_id]
    return flags


def manifest_tree(world: dict) -> dict[str, list[str]]:
    """``{<slide>/<extraction dir>: sorted file names}`` of every manifest dir: the part that must stay read-only."""
    tree = {}
    for slide_dir in sorted(world["processed"].iterdir()):
        for sub in sorted(slide_dir.iterdir()):
            if sub.is_dir() and sub.name.startswith("ext_"):
                tree[f"{slide_dir.name}/{sub.name}"] = sorted(
                    f"{p.name}:{p.stat().st_mtime_ns}" for p in sub.iterdir()
                )
    return tree


def verify_args(world: dict, synthetic: Synthetic, registry: Path, features_out: Path, *ids: str, report: Path | None = None) -> list[str]:
    """The documented 5b command shape: no patch flags, no --gpu-lease/--device/--num-workers."""
    args = [
        "--task-config", str(world["task"]), "--data-dir", str(world["raw"]),
        "--processed-dir", str(world["processed"]), "--weights-dir", str(synthetic.weights_dir),
        *encoder_flags(*ids), "--partition", "all", "--extractions-in", str(registry),
        "--verify-only", "--features-out", str(features_out),
    ]
    if report is not None:
        args += ["--report", str(report)]
    return args


# --------------------------------------------------------------------------- task 1: the tracer
def test_prepare_features_multi_then_verify_only_ok(tmp_path, monkeypatch, capsys, synthetic):
    world = make_world(tmp_path, cohort_specs())
    registry = phase7_run(world, synthetic, capsys)
    manifests_before = manifest_tree(world)
    ids = (DEFAULT_ENCODER_ID, SYN_A, SYN_B)

    # ---- Phase 8 run: three encoders on the pinned grid, nothing written to a manifest dir
    run_report = tmp_path / "p8_run" / "prepare_report.json"
    code, out, err = run_main(
        capsys, _args(world, synthetic, *encoder_flags(*ids), "--extractions-in", str(registry), "--report", str(run_report))
    )
    assert code == 0, err[-2000:] + out[-2000:]
    assert synthetic.loaded == list(ids)  # every encoder loaded once, in --encoder-id order
    assert manifest_tree(world) == manifests_before
    report = json.loads(run_report.read_text())
    assert report["encoder_id"] == DEFAULT_ENCODER_ID and report["encoder_ids"] == list(ids)
    assert report["ok"] == 3 and report["failed"] == 0
    assert set(report["memory"]) == {
        "sampler_interval_s", "system_mem_available_min_mib", "process_tree_peak_rss_mib",
        "process_tree_peak_pss_mib", "swap_used_delta_mib", "gpu_used_peak_mib",
    }
    for row in report["slides"]:
        assert set(row["feature_ids"]) == set(ids) == set(row["cache_hits"]) == set(row["encode_seconds"])
        assert row["cache_hits"][DEFAULT_ENCODER_ID] is True  # part 0 came from the Phase 7 run
        assert row["cache_hits"][SYN_A] is False and row["cache_hits"][SYN_B] is False
        assert row["feature_id"] == row["feature_ids"][DEFAULT_ENCODER_ID] and row["feature_cache_hit"] is True
        assert row["from_cache"] is False and row["manifest_reused"] is True
    assert ".tif" not in run_report.read_text()

    # ---- --verify-only: not a GPU consumer
    import wsi_ai.runtime.gpu_session as gpu_session_module

    def forbidden(name):
        def _fail(*_a, **_k):
            raise AssertionError(f"--verify-only must not call {name}")
        return _fail

    synthetic.loaded.clear()
    monkeypatch.setattr(gpu_session_module, "GpuLease", forbidden("GpuLease"))
    monkeypatch.setattr(prepare_features, "gpu_session", forbidden("gpu_session"))
    monkeypatch.setattr(prepare_features, "resolve_device", forbidden("resolve_device"))
    features_out = tmp_path / "splits" / "synthetic_prep" / "cohort_features_v1.json"
    verify_report = tmp_path / "p8_verify" / "verify_report.json"
    code, out, err = run_main(capsys, verify_args(world, synthetic, registry, features_out, *ids, report=verify_report))
    assert code == 0, err[-2000:] + out[-2000:]
    assert synthetic.loaded == []
    features = json.loads(features_out.read_text())
    assert features["schema"] == "cohort-features/1.0"
    assert features["summary"]["n_slides"] == features["summary"]["n_ok"] == 3
    assert [e["encoder_id"] for e in features["encoders"]] == list(ids)
    assert all(s["status"] == "ok" and set(s["feature_ids"]) == set(ids) for s in features["slides"])
    assert json.loads((verify_report.parent / "failures.json").read_text()) == []
    assert json.loads(verify_report.read_text())["ok"] is True
    summary = json.loads(out.strip().splitlines()[-1])
    assert summary["mode"] == "verify_only" and summary["n_ok"] == summary["n_slides"] == 3

    # ---- --gpu-lease on together with --verify-only is a usage error
    code, _, err = run_main(capsys, [*verify_args(world, synthetic, registry, features_out, *ids), "--gpu-lease", "on"])
    assert code == 2 and json.loads(err.strip().splitlines()[-1])["error"] == "config"


def test_verify_only_subprocess_never_imports_torch(tmp_path, capsys, synthetic):
    world = make_world(tmp_path, cohort_specs())
    registry = phase7_run(world, synthetic, capsys)
    features_out = tmp_path / "splits" / "synthetic_prep" / "cohort_features_v1.json"
    args = verify_args(world, synthetic, registry, features_out, DEFAULT_ENCODER_ID)
    code = (
        "import json, sys; sys.path.insert(0, sys.argv[1]); import prepare_features; "
        "rc = prepare_features.main(json.loads(sys.argv[2])); "
        "print('TORCH_IMPORTED', 'torch' in sys.modules); sys.exit(rc)"
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(WSI_AI_SRC), env.get("PYTHONPATH", "")]))
    proc = subprocess.run(
        [sys.executable, "-c", code, str(EXPERIMENTS), json.dumps(args)],
        capture_output=True, text=True, timeout=300, check=False, env=env,
    )
    assert proc.returncode == 0, proc.stderr[-2000:] + proc.stdout[-2000:]
    assert "TORCH_IMPORTED False" in proc.stdout
    assert json.loads(features_out.read_text())["summary"]["n_ok"] == 3
