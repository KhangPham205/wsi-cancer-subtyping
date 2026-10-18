"""Phase 8 additions of ``experiments/prepare_features.py`` (08-13): the cohort multi-encoder run and ``--verify-only``.

Everything is SYNTHETIC: tiny tiled TIFFs, randomly initialised tiny encoders registered under synthetic encoder ids
(dummy weight files whose sha is the pin) and the real resnet weights (CPU) for part 0, so a Phase 7 run can write the
manifests, the part-0 caches and the pinned registry the Phase 8 run then reads. Nothing here is a performance claim, and
every output lands in a tmp dir (``--device cpu --gpu-lease off``, tmp ``WSI_JOBS_DIR``; D-48).
"""

from __future__ import annotations

import dataclasses
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Self

import pytest
from test_prepare_features_batch import (
    EXPERIMENTS,
    WEIGHTS,
    WSI_AI_SRC,
    make_world,
    run_main,
)
from wsi_ai.datasets import cohort_batch
from wsi_ai.features.encoder_specs import (
    DEFAULT_ENCODER_ID,
    ENCODER_SPECS,
    encoder_weights_path,
    file_sha256,
)
from wsi_ai.features.feature_store import FEATURE_MANIFEST, features_root
from wsi_ai.tasks.labels import load_labeled_dataset
from wsi_ai.tasks.splits import CVConfig, make_cv_split, write_cv_split
from wsi_ai.tasks.task_config import load_task_config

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


def _frozen_split(world: dict) -> Path:
    """A real frozen ``cv-split/1.0`` of the world's dataset (written once per world; 1 repeat x 2 folds)."""
    path = world["tmp"] / "splits" / "synthetic_prep" / "cv_split_for_verify.json"
    if not path.exists():
        task = load_task_config(world["task"])
        dataset = load_labeled_dataset(task.dataset_manifest, task, data_dir=None, require_files=False)
        config = CVConfig(n_folds=2, n_repeats=1, grouping="patient", test_strategy="predefined",
                          on_missing_class="warn")  # three tiny slides: a class may be absent from a fold
        write_cv_split(path, make_cv_split(dataset, config), dataset)
    return path


def verify_args(world: dict, synthetic: Synthetic, registry: Path, features_out: Path, *ids: str, report: Path | None = None) -> list[str]:
    """The documented 5b command shape: no patch flags, no --gpu-lease/--device/--num-workers (``--split-file`` is required)."""
    args = [
        "--task-config", str(world["task"]), "--data-dir", str(world["raw"]),
        "--processed-dir", str(world["processed"]), "--weights-dir", str(synthetic.weights_dir),
        *encoder_flags(*ids), "--partition", "all", "--extractions-in", str(registry),
        "--verify-only", "--features-out", str(features_out), "--split-file", str(_frozen_split(world)),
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


def test_verify_only_without_split_file_is_a_config_error(tmp_path, monkeypatch, capsys, synthetic):
    """WR-02: the coverage registry is never written without the frozen-split binding (cv_split_sha256)."""
    world = make_world(tmp_path, cohort_specs())
    registry = phase7_run(world, synthetic, capsys)
    features_out = tmp_path / "splits" / "synthetic_prep" / "cohort_features_v1.json"
    args = verify_args(world, synthetic, registry, features_out, DEFAULT_ENCODER_ID)
    at = args.index("--split-file")
    code, out, err = run_main(capsys, args[:at] + args[at + 2:])
    payload = last_error(err)
    assert code == 2 and out == "" and payload["error"] == "config" and "--split-file" in payload["message"]
    assert not features_out.exists()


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


# --------------------------------------------------------------------------- task 2: upstream preconditions and integrity
def split_specs() -> list[dict]:
    """Two held-out and four development slides: enough for a 2-fold patient-grouped split."""
    specs = [{"name": "t0", "cls": "neg", "split": "test"}, {"name": "t1", "cls": "pos", "split": "test"}]
    specs += [{"name": f"d{i}", "cls": ["neg", "pos"][i % 2], "split": "train"} for i in range(4)]
    return specs


def freeze_split(world: dict) -> tuple[Path, str]:
    """A real frozen ``cv-split/1.0`` file plus its sidecar (``write_cv_split``), as 07-02 would have written it."""
    task = load_task_config(world["task"])
    dataset = load_labeled_dataset(task.dataset_manifest, task, data_dir=None, require_files=False)
    split = make_cv_split(dataset, CVConfig(n_folds=2, n_repeats=1, grouping="patient", test_strategy="predefined"))
    path = world["tmp"] / "splits" / "synthetic_prep" / "cv_split_v1.json"
    return path, write_cv_split(path, split, dataset)


def rewrite_pinned(path: Path, payload: dict) -> None:
    """Rewrite a registry file and its sidecar consistently (so only the content, not the sidecar, is wrong)."""
    data = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode()
    path.write_bytes(data)
    path.with_name(path.name + ".sha256").write_text(f"{hashlib.sha256(data).hexdigest()}  {path.name}\n")


def forbid_gpu(monkeypatch) -> None:
    """Fail the test if the lease, the device resolution or a GPU session is touched."""
    import wsi_ai.runtime.gpu_session as gpu_session_module

    def forbidden(name):
        def _fail(*_a, **_k):
            raise AssertionError(f"must not call {name}")
        return _fail

    monkeypatch.setattr(gpu_session_module, "GpuLease", forbidden("GpuLease"))
    monkeypatch.setattr(prepare_features, "gpu_session", forbidden("gpu_session"))
    monkeypatch.setattr(prepare_features, "resolve_device", forbidden("resolve_device"))


def last_error(err: str) -> dict:
    return json.loads(err.strip().splitlines()[-1])


def test_missing_registry_exits_2_naming_07_01(tmp_path, monkeypatch, capsys, synthetic):
    world = make_world(tmp_path, cohort_specs())
    forbid_gpu(monkeypatch)
    absent = _registry_path(world)
    code, out, err = run_main(capsys, _args(world, synthetic, "--extractions-in", str(absent)))
    assert code == 2 and out == ""
    payload = last_error(err)
    assert payload["error"] == "precondition_missing" and "07-01" in payload["message"]
    assert synthetic.loaded == [] and not world["processed"].exists()  # nothing extracted, no lease


def test_missing_split_exits_2_naming_the_07_02_split_freeze(tmp_path, monkeypatch, capsys, synthetic):
    world = make_world(tmp_path, cohort_specs())
    registry = phase7_run(world, synthetic, capsys)
    forbid_gpu(monkeypatch)
    absent = tmp_path / "splits" / "synthetic_prep" / "cv_split_v1.json"
    before = manifest_tree(world)
    code, out, err = run_main(capsys, _args(world, synthetic, "--extractions-in", str(registry), "--split-file", str(absent)))
    assert code == 2 and out == ""
    payload = last_error(err)
    assert payload["error"] == "precondition_missing" and "07-02 split freeze" in payload["message"]
    assert synthetic.loaded == [] and manifest_tree(world) == before


def test_prepare_features_split_sha_mismatch_exits_3(tmp_path, monkeypatch, capsys, synthetic):
    world = make_world(tmp_path, split_specs())
    registry = phase7_run(world, synthetic, capsys)
    split, split_sha = freeze_split(world)
    run_report = tmp_path / "p8_run" / "prepare_report.json"
    flags = ["--extractions-in", str(registry), "--split-file", str(split)]

    code, out, err = run_main(capsys, _args(world, synthetic, *flags, "--report", str(run_report)))  # the frozen split is accepted
    assert code == 0, err[-2000:] + out[-2000:]
    assert json.loads(run_report.read_text())["cv_split_sha256"] == split_sha
    features_out = tmp_path / "splits" / "synthetic_prep" / "cohort_features_v1.json"
    code, out, err = run_main(capsys, [*verify_args(world, synthetic, registry, features_out, DEFAULT_ENCODER_ID),
                                       "--split-file", str(split)])
    assert code == 0, err[-2000:]
    assert json.loads(features_out.read_text())["cv_split_sha256"] == split_sha  # recorded in the registry (R-41)

    forbid_gpu(monkeypatch)
    synthetic.loaded.clear()
    sidecar = split.with_name(split.name + ".sha256")
    original = split.read_bytes()
    split.write_bytes(original + b"\n")  # bytes differ from the sidecar sha
    code, out, err = run_main(capsys, _args(world, synthetic, *flags))
    assert code == 3 and out == "" and "sidecar" in last_error(err)["error"]
    split.write_bytes(original)
    stated = sidecar.read_text()
    sidecar.unlink()  # an unverifiable split is refused too
    code, _, err = run_main(capsys, _args(world, synthetic, *flags))
    assert code == 3
    sidecar.write_text(stated)
    code, out, err = run_main(capsys, [*verify_args(world, synthetic, registry, features_out, DEFAULT_ENCODER_ID),
                                       "--split-file", str(split)])
    assert code == 0, err[-2000:]
    assert synthetic.loaded == []


def test_registry_sidecar_and_schema_mismatch_exit_3(tmp_path, monkeypatch, capsys, synthetic):
    world = make_world(tmp_path, cohort_specs())
    registry = phase7_run(world, synthetic, capsys)
    forbid_gpu(monkeypatch)
    original = registry.read_bytes()
    payload = json.loads(original)

    registry.write_bytes(original + b" ")  # edited bytes, stale sidecar
    code, _, err = run_main(capsys, _args(world, synthetic, "--extractions-in", str(registry)))
    assert code == 3 and "sidecar" in last_error(err)["error"]

    rewrite_pinned(registry, {**payload, "schema": "cohort-extractions/9.9"})  # consistent sidecar, wrong schema
    code, _, err = run_main(capsys, _args(world, synthetic, "--extractions-in", str(registry)))
    assert code == 3 and last_error(err)["error"] == "extractions_schema"
    assert synthetic.loaded == []


def test_prepare_features_extractions_in_mismatch_fails_loudly(tmp_path, monkeypatch, capsys, synthetic):
    world = make_world(tmp_path, cohort_specs())
    registry = phase7_run(world, synthetic, capsys)
    forbid_gpu(monkeypatch)
    before = manifest_tree(world)
    code, out, err = run_main(capsys, _args(world, synthetic, "--extractions-in", str(registry), "--output-size", "128"))
    assert code == 3 and out == ""  # no slide was started
    payload = last_error(err)
    assert payload["error"] == "extractions_drift" and "output_size" in payload["message"]
    assert synthetic.loaded == [] and manifest_tree(world) == before


def test_tampered_or_deleted_manifest_rows_fail_without_writing(tmp_path, capsys, synthetic):
    world = make_world(tmp_path, cohort_specs())
    registry = phase7_run(world, synthetic, capsys)
    payload = json.loads(registry.read_text())
    by_id = {row["slide_id"]: row for row in payload["slides"]}
    tampered_id, deleted_id, ok_id = world["ids"][0], world["ids"][1], world["ids"][2]
    by_id[tampered_id]["extraction_id"] = "ext_0000000000000000"  # the recomputed id will differ
    rewrite_pinned(registry, payload)
    pinned_dir = world["processed"] / deleted_id / by_id[deleted_id]["extraction_id"]
    shutil.move(str(pinned_dir), str(tmp_path / "moved_away"))  # absent manifest dir
    before = manifest_tree(world)

    run_report = tmp_path / "p8_run" / "prepare_report.json"
    code, out, err = run_main(capsys, _args(world, synthetic, "--extractions-in", str(registry), "--report", str(run_report)))
    assert code == 1, err[-2000:] + out[-2000:]
    rows = {row["slide_id"]: row for row in json.loads(run_report.read_text())["slides"]}
    assert rows[tampered_id]["status"] == "failed" and rows[tampered_id]["error_code"] == "manifest_mismatch"
    assert rows[deleted_id]["status"] == "failed" and rows[deleted_id]["error_code"] == "manifest_missing"
    assert rows[ok_id]["status"] == "ok"
    assert manifest_tree(world) == before  # nothing written to a manifest dir (and none created)
    assert not (world["processed"] / tampered_id / "ext_0000000000000000").exists()


def test_prepare_features_rejects_duplicate_encoder_ids(tmp_path, monkeypatch, capsys, synthetic):
    world = make_world(tmp_path, cohort_specs())
    forbid_gpu(monkeypatch)
    code, out, err = run_main(capsys, _args(world, synthetic, *encoder_flags(SYN_A, SYN_B, SYN_A)))
    assert code == 2 and out == "" and last_error(err)["error"] == "config"
    assert synthetic.loaded == [] and not world["processed"].exists()
    code, _, _ = run_main(capsys, _args(world, synthetic, *encoder_flags(SYN_A, SYN_B), "--extractions-out",
                                        str(_registry_path(world)), "--report", str(world["report"])))
    assert code == 2  # the Phase 7 registry pins one feature_id per slide


def test_min_free_gb_boundary(tmp_path, monkeypatch, capsys, synthetic):
    world = make_world(tmp_path, cohort_specs())
    one_gb = 10**9
    seen: list[int] = []

    def fake_usage(_path):
        seen.append(1)
        return SimpleNamespace(total=10**12, used=0, free=free[0])

    monkeypatch.setattr(prepare_features.shutil, "disk_usage", fake_usage)
    free = [one_gb - 1]
    code, out, err = run_main(capsys, _args(world, synthetic, "--min-free-gb", "1", "--limit", "1"))
    assert code == 2 and last_error(err)["error"] == "disk_space" and seen
    assert synthetic.loaded == [] and not world["processed"].exists()
    free[0] = one_gb  # exactly the minimum passes
    code, out, err = run_main(capsys, _args(world, synthetic, "--min-free-gb", "1", "--limit", "1"))
    assert code == 0, err[-2000:] + out[-2000:]


def test_phase8_writers_exit_3_not_4(tmp_path, monkeypatch, capsys, synthetic):
    world = make_world(tmp_path, cohort_specs())
    registry = phase7_run(world, synthetic, capsys)
    real_verify = cohort_batch.verify_cohort_features

    def leaky(*args, **kwargs):
        result = real_verify(*args, **kwargs)
        result["encoders"][0]["license_id"] = "TCGA-AB-1234-01A-01-TS1.8a9b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d"
        return result

    monkeypatch.setattr(cohort_batch, "verify_cohort_features", leaky)
    features_out = tmp_path / "splits" / "synthetic_prep" / "cohort_features_v1.json"
    verify_report = tmp_path / "p8_verify" / "verify_report.json"
    code, out, err = run_main(capsys, verify_args(world, synthetic, registry, features_out, DEFAULT_ENCODER_ID,
                                                  report=verify_report))
    assert code == 3 and last_error(err)["error"] == "privacy_leak"
    assert "TCGA-AB" not in err and "TCGA-AB" not in out
    assert not features_out.exists() and not features_out.with_name(features_out.name + ".sha256").exists()
    assert not verify_report.exists() and not (verify_report.parent / "failures.json").exists()
    assert prepare_features.EXIT_LEAK == 4  # Phase 7's leak paths keep their code


# --------------------------------------------------------------------------- task 3: XR-12 and XR-17 acceptance
#: The shared exit-code table as D-50 applies it to ``prepare_features.py``; 4, 7 and 8 never occur in Phase 8.
PHASE8_EXIT_CODES = {0, 1, 2, 3, 5, 6}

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


def build_caches(world: dict, synthetic: Synthetic, capsys, *ids: str) -> tuple[Path, list[dict]]:
    """Phase 7 run, then a Phase 8 run of ``ids``: every cache exists. Returns the registry and the Phase 8 rows."""
    registry = phase7_run(world, synthetic, capsys)
    report = world["tmp"] / "p8_run" / "prepare_report.json"
    code, out, err = run_main(
        capsys, _args(world, synthetic, *encoder_flags(*ids), "--extractions-in", str(registry), "--report", str(report))
    )
    assert code == 0, err[-2000:] + out[-2000:]
    synthetic.loaded.clear()
    return registry, json.loads(report.read_text())["slides"]


def _case_gpu_busy(world, synthetic, capsys, monkeypatch):
    registry = phase7_run(world, synthetic, capsys)
    resolved: list[str] = []
    monkeypatch.setattr(prepare_features, "resolve_device", lambda *_a, **_k: resolved.append("resolve_device"))
    report = world["tmp"] / "p8_run" / "prepare_report.json"
    with HeldLease():
        code, _, err = run_main(capsys, [
            *_args(world, synthetic, *encoder_flags(DEFAULT_ENCODER_ID, SYN_A), "--extractions-in", str(registry),
                   "--report", str(report)),
            "--gpu-lease", "on", "--lease-wait-s", "0", "--device", "cuda",
        ])
    payload = last_error(err)
    assert payload["error"] == "gpu_busy" and payload["reason"] and payload["message"]
    assert synthetic.loaded == [] and resolved == []  # no encoder load, no device resolution: never a CPU fallback
    assert not report.exists()  # no row was processed
    return code, 5


def _case_missing(world, synthetic, capsys, monkeypatch):
    ids = (DEFAULT_ENCODER_ID, SYN_A, SYN_B)
    registry, rows = build_caches(world, synthetic, capsys, *ids)
    victim = rows[1]
    cache = features_root(world["processed"], victim["slide_id"]) / victim["feature_ids"][SYN_A]
    shutil.rmtree(cache)
    features_out = world["tmp"] / "splits" / "synthetic_prep" / "cohort_features_v1.json"
    report = world["tmp"] / "p8_verify" / "verify_report.json"
    code, _, err = run_main(capsys, verify_args(world, synthetic, registry, features_out, *ids, report=report))
    payload = last_error(err)
    assert payload["error"] == "missing_features" and payload["reason"] == "missing"
    assert payload["n_missing"] == 1 and payload["n_misaligned"] == 0 and payload["exit_code"] == 6
    registry_out = json.loads(features_out.read_text())  # written although coverage is incomplete
    status = {s["slide_id"]: s for s in registry_out["slides"]}
    assert status[victim["slide_id"]]["status"] == "missing"
    assert status[victim["slide_id"]]["error_code"] == "missing_features"
    assert registry_out["summary"]["n_ok"] == 2 and registry_out["summary"]["n_slides"] == 3
    failures = json.loads((report.parent / "failures.json").read_text())
    assert [(f["slide_id"], f["missing_encoder_ids"]) for f in failures] == [(victim["slide_id"], [SYN_A])]
    assert json.loads(report.read_text())["ok"] is False
    return code, 6


def _case_misaligned(world, synthetic, capsys, monkeypatch):
    ids = (DEFAULT_ENCODER_ID, SYN_B)
    registry, rows = build_caches(world, synthetic, capsys, *ids)
    victim = rows[0]
    manifest_path = features_root(world["processed"], victim["slide_id"]) / victim["feature_ids"][SYN_B] / FEATURE_MANIFEST
    manifest = json.loads(manifest_path.read_text())
    manifest["patch_count"] += 1  # a cache that no longer matches the patch manifest
    manifest_path.write_text(json.dumps(manifest))
    features_out = world["tmp"] / "splits" / "synthetic_prep" / "cohort_features_v1.json"
    code, _, err = run_main(capsys, verify_args(world, synthetic, registry, features_out, *ids))
    payload = last_error(err)
    assert payload["error"] == "missing_features" and payload["reason"] == "misaligned"
    assert payload["n_misaligned"] == 1 and payload["n_missing"] == 0
    status = {s["slide_id"]: s["status"] for s in json.loads(features_out.read_text())["slides"]}
    assert status[victim["slide_id"]] == "misaligned"
    return code, 6


def _case_split_sidecar(world, synthetic, capsys, monkeypatch):
    registry = phase7_run(world, synthetic, capsys)
    split, _ = freeze_split(world)
    split.write_bytes(split.read_bytes() + b"\n")
    code, _, err = run_main(capsys, _args(world, synthetic, "--extractions-in", str(registry), "--split-file", str(split)))
    assert "sidecar" in last_error(err)["error"] and synthetic.loaded == []
    return code, 3


def _case_lease_off_cuda(world, synthetic, capsys, monkeypatch):
    code, _, err = run_main(capsys, _args(world, synthetic, "--device", "cuda", "--gpu-lease", "off"))
    assert last_error(err)["error"] == "config" and synthetic.loaded == [] and not world["processed"].exists()
    return code, 2


XR12_CASES = {
    "a_gpu_busy": (_case_gpu_busy, cohort_specs),
    "b_missing": (_case_missing, cohort_specs),
    "c_misaligned": (_case_misaligned, cohort_specs),
    "d_split_sidecar": (_case_split_sidecar, split_specs),
    "e_lease_off_cuda": (_case_lease_off_cuda, cohort_specs),
}


@pytest.mark.parametrize("case", sorted(XR12_CASES))
def test_phase8_cli_exit_codes_follow_shared_table(case, tmp_path, monkeypatch, capsys, synthetic):
    """XR-12 acceptance: held lease 5, missing/misaligned features 6, sidecar mismatch 3, misuse 2; never 4, 7, 8."""
    run_case, specs = XR12_CASES[case]
    world = make_world(tmp_path, specs())
    code, expected = run_case(world, synthetic, capsys, monkeypatch)
    assert code == expected
    assert code in PHASE8_EXIT_CODES and code not in {4, 7, 8}


def test_phase8_clis_refuse_missing_upstream_artifacts(tmp_path, monkeypatch, capsys, synthetic):
    """XR-17 runtime check (the prepare_features half): nothing is extracted and no lease is taken."""
    world = make_world(tmp_path, cohort_specs())
    registry = phase7_run(world, synthetic, capsys)  # a real registry for the "registry present, split missing" half
    forbid_gpu(monkeypatch)  # the lease, the device and any GPU session are off limits in every refusal below
    absent_registry = tmp_path / "splits" / "synthetic_prep" / "absent_extractions.json"
    absent_split = tmp_path / "splits" / "synthetic_prep" / "cv_split_v1.json"
    lease_on = ["--gpu-lease", "on", "--device", "cpu"]
    before = manifest_tree(world)

    # no registry: exit 2 naming 07-01 (the registry is checked before the split)
    code, out, err = run_main(capsys, _args(world, synthetic, "--extractions-in", str(absent_registry),
                                            "--split-file", str(absent_split), *lease_on))
    payload = last_error(err)
    assert code == 2 and out == "" and payload["error"] == "precondition_missing" and "07-01" in payload["message"]

    # --verify-only refuses the missing registry the same way
    code, out, err = run_main(capsys, [*verify_args(world, synthetic, absent_registry, tmp_path / "splits" / "f.json",
                                                    DEFAULT_ENCODER_ID), "--split-file", str(absent_split)])
    assert code == 2 and "07-01" in last_error(err)["message"]

    # registry present, split missing: exit 2 naming the 07-02 split freeze
    code, out, err = run_main(capsys, _args(world, synthetic, "--extractions-in", str(registry),
                                            "--split-file", str(absent_split), *lease_on))
    payload = last_error(err)
    assert code == 2 and out == "" and payload["error"] == "precondition_missing" and "07-02 split freeze" in payload["message"]

    assert synthetic.loaded == [] and manifest_tree(world) == before
    assert not (tmp_path / "jobs" / "gpu.lock").exists()  # no lease was ever created
