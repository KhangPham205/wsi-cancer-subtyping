"""The Phase 7 batch preparation CLI (``experiments/prepare_features.py``, D-05..D-10) on SYNTHETIC slides.

Every slide here is a tiny tiled TIFF written by the test; every number measured is a pipeline check, never a
performance claim. The tests need the installed resnet weights under the MAIN checkout's
``data/models/encoders`` (pattern of ``test_experiment_scripts.py``) and skip without them.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import wsi_ai
import yaml
from fixtures.committed_artifact_shapes import PHASE7_PILOT
from wsi_ai.datasets import cohort_batch
from wsi_ai.evaluation.cv_analysis import scan_run_dir
from wsi_ai.privacy import PrivacyLeakError, artifact_ref
from wsi_ai.runtime.device import DeviceUnavailableError, ResolvedDevice
from wsi_ai.runtime.paths import assert_no_absolute_paths
from wsi_ai.slide_identity import compute_slide_id
from wsi_ai.tasks.labels import PATIENT_KEY_PATTERN

prepare_features = pytest.importorskip("prepare_features")
tifffile = pytest.importorskip("tifffile")

EXPERIMENTS = Path(__file__).resolve().parents[1]
REPO = EXPERIMENTS.parent
WSI_AI_SRC = Path(wsi_ai.__file__).resolve().parents[1]


def _main_checkout() -> Path:
    try:
        common = subprocess.run(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=REPO,
            capture_output=True, text=True, timeout=30, check=True,
        ).stdout.strip()
        return Path(common).parent
    except (OSError, subprocess.SubprocessError):
        return REPO


WEIGHTS = _main_checkout() / "data" / "models" / "encoders"
pytestmark = pytest.mark.skipif(
    not (WEIGHTS / "resnet50_trunc_imagenet").is_dir(), reason="encoder weights not installed"
)

#: Every key of a D-05 report row (``pilot_role`` only in --pilot runs).
ROW_KEYS = {
    "slide_id", "partition", "patient_key", "status", "error_code", "error", "extraction_id", "feature_id",
    "patch_count", "grid_candidates", "manifest_seconds", "extract_seconds", "patches_per_second",
    "read_wait_share", "peak_gpu_memory_allocated_bytes", "process_peak_rss_bytes", "from_cache",
    "manifest_reused", "feature_cache_hit", "mpp", "mag_class", "compression",
}
TOP_KEYS = {
    "schema", "task_id", "dataset_sha256", "label_csv_sha256", "cohort_id", "encoder_id", "patch_config",
    "tissue_config_key", "paths", "lease", "ollama_unload", "ok", "failed", "slides", "seconds",
}


# --------------------------------------------------------------------------- synthetic world
def write_tiff(path: Path, seed: int, size: int = 512) -> None:
    rng = np.random.default_rng(seed)
    img = np.full((size, size, 3), 245, np.uint8)
    q = size // 4
    img[q : size - q, q : size - q] = rng.integers(60, 200, size=(size - 2 * q, size - 2 * q, 3), dtype=np.uint8)
    with tifffile.TiffWriter(str(path)) as t:
        t.write(img, photometric="rgb", tile=(256, 256))


def make_world(tmp_path: Path, specs: list[dict], *, with_split: bool = True, size: int = 512) -> dict:
    """Write slides, ``labels.csv`` (split / site / fold columns) and a synthetic ``task.yaml``.

    ``specs`` items: ``name``, ``cls`` (neg|pos), ``split`` (train|val|test), ``site``.
    """
    raw = tmp_path / "raw"
    raw.mkdir()
    header = ["slide_id", "slide_ref", "patient_id", "class_label"]
    if with_split:
        header += ["split", "site_id", "fold"]
    lines = [",".join(header)]
    ids = []
    for i, spec in enumerate(specs):
        ref = f"{spec['name']}.tif"
        write_tiff(raw / ref, seed=i, size=size)
        slide_id = compute_slide_id(ref)
        ids.append(slide_id)
        cells = [slide_id, ref, f"PAT{i:03d}", spec["cls"]]
        if with_split:
            split = spec["split"]
            fold = "" if split == "test" else str(i % 3)
            cells += [split, spec.get("site", f"S{i:02d}"), fold]
        lines.append(",".join(cells))
    labels = tmp_path / "labels.csv"
    labels.write_text("\n".join(lines) + "\n")
    task = tmp_path / "task.yaml"
    task.write_text(yaml.safe_dump({
        "task_id": "synthetic_prep", "task_name": "Synthetic prepare", "label_mapping": {"neg": 0, "pos": 1},
        "dataset_manifest": "labels.csv",
        "dataset": {"synthetic": True, "cohort_id": "coh_synthetic0001"},
    }))
    return {"tmp": tmp_path, "raw": raw, "labels": labels, "task": task, "ids": ids, "specs": specs,
            "processed": tmp_path / "processed", "report": tmp_path / "prep_test" / "prepare_report.json"}


def two_slides() -> list[dict]:
    return [{"name": "s0", "cls": "neg", "split": "train"}, {"name": "s1", "cls": "pos", "split": "val"}]


def base_args(world: dict, *extra: str, report: bool = True) -> list[str]:
    args = [
        "--task-config", str(world["task"]), "--data-dir", str(world["raw"]),
        "--processed-dir", str(world["processed"]), "--weights-dir", str(WEIGHTS),
        "--native-level", "0", "--device", "cpu", "--gpu-lease", "off", "--num-workers", "0", "--batch-size", "8",
    ]
    if report:
        args += ["--report", str(world["report"])]
    return [*args, *extra]


def run_main(capsys, args: list[str]) -> tuple[int, str, str]:
    code = prepare_features.main(args)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def load_report(world: dict) -> dict:
    return json.loads(world["report"].read_text())


# --------------------------------------------------------------------------- task 1
def test_report_rows_have_runtime_fields_keep_legacy_keys_no_slide_ref(tmp_path, capsys):
    world = make_world(tmp_path, two_slides())
    code, out, err = run_main(capsys, base_args(world))
    assert code == 0, err[-2000:] + out[-2000:]
    text = world["report"].read_text()
    report = json.loads(text)

    assert report["schema"] == cohort_batch.PREPARE_REPORT_SCHEMA == "prepare-report/1.0"
    assert TOP_KEYS <= set(report)
    assert report["ok"] == 2 and report["failed"] == 0 and len(report["slides"]) == 2  # legacy keys kept
    assert report["label_csv_sha256"] == hashlib.sha256(world["labels"].read_bytes()).hexdigest()
    assert report["cohort_id"] == "coh_synthetic0001"
    assert {"target_mpp", "output_size", "mpp_tolerance", "min_tissue_fraction", "max_patches", "min_patches",
            "batch_size", "precision", "num_workers"} <= set(report["patch_config"])
    assert report["patch_config"]["min_patches"] == 1 and report["patch_config"]["mpp_tolerance"] == 0.05
    assert set(report["lease"]) == {"required", "acquired", "lock_file_rel", "wait_s", "hold_s"}
    assert report["lease"]["required"] is False and report["lease"]["acquired"] is False

    for row, slide_id in zip(report["slides"], world["ids"], strict=True):
        assert ROW_KEYS <= set(row) and "pilot_role" not in row
        assert row["slide_id"] == slide_id and row["status"] == "ok" and row["error_code"] is None
        assert row["patch_count"] > 0 and row["grid_candidates"] >= row["patch_count"]
        assert PATIENT_KEY_PATTERN.fullmatch(row["patient_key"])
        assert row["manifest_reused"] is False and row["feature_cache_hit"] is False and row["from_cache"] is False
        assert row["extract_seconds"] is not None and row["patches_per_second"] is not None
        assert 0.0 <= row["read_wait_share"] <= 1.0
        assert row["process_peak_rss_bytes"] > 0 and row["peak_gpu_memory_allocated_bytes"] is None  # CPU run
    # no slide_ref key and no slide file name anywhere in the file or on stdout (T-07-30)
    assert "slide_ref" not in text and ".tif" not in text and ".tif" not in out
    assert str(tmp_path) not in text  # repo-relative paths only (R-25)
    cohort_batch.check_prepare_report({**report, "rows": report["slides"]})  # registry profile + repo-relative paths

    # the absolute resolved paths are printed on stdout only
    summary = json.loads(out.strip().splitlines()[-1])
    assert summary["resolved_paths"]["processed"] == str(world["processed"].resolve())
    assert summary["ok"] == 2 and "slide_ref" not in out
    for slide_id in world["ids"]:
        assert f"{slide_id}: ok" in out

    # rerun: the same command reuses manifests and caches
    code, _, err = run_main(capsys, base_args(world))
    assert code == 0, err
    again = load_report(world)
    assert all(r["manifest_reused"] and r["feature_cache_hit"] and r["from_cache"] for r in again["slides"])


def test_partition_dev_excludes_test_rows(tmp_path, capsys):
    specs = [
        {"name": "a", "cls": "neg", "split": "train"}, {"name": "b", "cls": "pos", "split": "val"},
        {"name": "c", "cls": "neg", "split": "test"}, {"name": "d", "cls": "pos", "split": "test"},
        {"name": "e", "cls": "neg", "split": "train"},
    ]
    world = make_world(tmp_path, specs)
    ids = dict(zip("abcde", world["ids"], strict=True))

    code, _, err = run_main(capsys, base_args(world, "--partition", "dev"))
    assert code == 0, err
    dev = load_report(world)
    assert dev["partition"] == "dev"
    assert [r["slide_id"] for r in dev["slides"]] == [ids["a"], ids["b"], ids["e"]]
    assert {r["partition"] for r in dev["slides"]} == {"dev"}

    code, _, err = run_main(capsys, base_args(world, "--partition", "test"))
    assert code == 0, err
    test = load_report(world)
    assert [r["slide_id"] for r in test["slides"]] == [ids["c"], ids["d"]]
    assert {r["partition"] for r in test["slides"]} == {"test"}

    code, _, _ = run_main(capsys, base_args(world, "--partition", "all"))
    assert code == 0
    assert [r["partition"] for r in load_report(world)["slides"]] == ["dev", "dev", "test", "test", "dev"]


def test_partition_without_split_column_is_kept_only_by_all(tmp_path, capsys):
    world = make_world(tmp_path, [{"name": "a", "cls": "neg", "split": "train"}], with_split=False)
    code, _, err = run_main(capsys, base_args(world, "--partition", "dev", report=False))
    assert code == 2 and json.loads(err.strip().splitlines()[-1])["error"] == "config"
    code, _, err = run_main(capsys, base_args(world))
    assert code == 0, err
    assert load_report(world)["slides"][0]["partition"] is None


def test_missing_slide_reported_per_slide_not_fatal(tmp_path, capsys):
    world = make_world(tmp_path, two_slides())
    (world["raw"] / "s0.tif").unlink()
    code, out, err = run_main(capsys, base_args(world))
    assert code == 1, err
    report = load_report(world)
    first, second = report["slides"]
    assert first["status"] == "failed" and first["error_code"] == "slide_missing"
    assert first["patch_count"] is None and "s0.tif" not in (first["error"] or "") + out
    assert second["status"] == "ok" and second["patch_count"] > 0
    assert (report["ok"], report["failed"]) == (1, 1)
    assert f"{world['ids'][0]}: failed (slide_missing)" in out


def test_slide_id_mismatch_is_a_code_not_a_refused_dataset(tmp_path, capsys):
    world = make_world(tmp_path, two_slides())
    other = world["raw"] / "s0.tif"
    (world["raw"] / "renamed.tif").write_bytes(other.read_bytes())
    lines = world["labels"].read_text().splitlines()
    cells = lines[1].split(",")
    cells[1] = "renamed.tif"  # slide_id no longer matches slide_ref
    lines[1] = ",".join(cells)
    world["labels"].write_text("\n".join(lines) + "\n")
    code, _, err = run_main(capsys, base_args(world))
    assert code == 1, err
    first, second = load_report(world)["slides"]
    assert first["error_code"] == "slide_id_mismatch" and second["status"] == "ok"


def test_too_few_patches_reported_with_code(tmp_path, capsys):
    world = make_world(tmp_path, two_slides())
    code, _, err = run_main(capsys, base_args(world, "--min-patches", "10000"))
    assert code == 1, err
    report = load_report(world)
    assert [r["error_code"] for r in report["slides"]] == ["too_few_patches", "too_few_patches"]
    assert all(r["status"] == "failed" and r["extraction_id"] for r in report["slides"])  # manifest built, no features
    assert report["patch_config"]["min_patches"] == 10000

    code, _, err = run_main(capsys, base_args(world))  # default --min-patches 1: both ok
    assert code == 0, err
    count = load_report(world)["slides"][0]["patch_count"]

    code, _, _ = run_main(capsys, base_args(world, "--min-patches", str(count)))  # exactly the count: ok
    assert load_report(world)["slides"][0]["status"] == "ok"
    assert code in (0, 1)
    code, _, _ = run_main(capsys, base_args(world, "--min-patches", str(count + 1)))  # one more: fails
    first = load_report(world)["slides"][0]
    assert code == 1 and first["status"] == "failed" and first["error_code"] == "too_few_patches"


# --------------------------------------------------------------------------- task 2
def _subprocess_env(world: dict, **over: str) -> dict[str, str]:
    """Env of a CLI subprocess that resolves wsi_ai and the repo root to this checkout (never the CWD)."""
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(WSI_AI_SRC), env.get("PYTHONPATH", "")]))
    env["WSI_REPO_ROOT"] = str(REPO)
    env["WSI_DATA_DIR"] = str(world["raw"])
    env["WSI_PROCESSED_DIR"] = str(world["processed"])
    env["WSI_ENCODER_WEIGHTS_DIR"] = str(WEIGHTS)
    env.update(over)
    return env


def run_cli(world: dict, args: list[str], *, cwd: Path, **env_over: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(EXPERIMENTS / "prepare_features.py"), *args], cwd=cwd, capture_output=True,
        text=True, timeout=600, check=False, env=_subprocess_env(world, **env_over),
    )


def no_path_args(world: dict, *extra: str) -> list[str]:
    """Arguments without any path flag except the task config and the report (defaults come from WSI_*)."""
    return ["--task-config", str(world["task"]), "--native-level", "0", "--device", "cpu", "--gpu-lease", "off",
            "--num-workers", "0", "--batch-size", "8", *extra]


def test_refuses_silent_cpu_fallback(tmp_path):
    world = make_world(tmp_path, two_slides())
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    args = no_path_args(world, "--report", str(world["report"]))
    args[args.index("--device") + 1] = "auto"
    args[args.index("--gpu-lease") + 1] = "auto"
    refused = run_cli(world, args, cwd=cwd, CUDA_VISIBLE_DEVICES="")
    assert refused.returncode == 2, refused.stderr[-2000:]
    assert json.loads(refused.stderr.strip().splitlines()[-1])["error"] == "cpu_fallback_refused"
    assert not world["report"].exists() and not world["processed"].exists()  # no row processed

    allowed = run_cli(world, [*args, "--allow-cpu"], cwd=cwd, CUDA_VISIBLE_DEVICES="")
    assert allowed.returncode == 0, allowed.stderr[-2000:]
    assert load_report(world)["ok"] == 2


def test_gpu_lease_off_requires_device_cpu(tmp_path, capsys):
    world = make_world(tmp_path, two_slides())
    code, out, err = run_main(capsys, base_args(world, "--device", "cuda", "--gpu-lease", "off"))
    assert code == 2 and out == ""
    assert len(err.strip().splitlines()) == 1 and "Traceback" not in err
    assert not world["processed"].exists() and not world["report"].exists()


def test_lease_and_unload_precede_device_resolution(tmp_path, monkeypatch, capsys):
    import wsi_ai.runtime.gpu_session as gpu_session_module

    calls: list[str] = []

    class FakeLease:
        waited_s = 0.0

        def __init__(self, *_a, **_k) -> None:
            pass

        def acquire(self, _wait_s, on_wait=None) -> None:
            calls.append("acquire")

        def update_holder(self, **_k) -> None:
            pass

        def release(self) -> None:
            calls.append("release")

    class Stop(Exception):
        pass

    def fake_unload(_host=None):
        calls.append("unload")
        return SimpleNamespace(reachable=False, loaded_before=(), unloaded=(), foreign=())

    def fake_headroom(min_free, device_index=0):
        calls.append("headroom")
        return SimpleNamespace(measured=False, free_bytes=None, required_bytes=min_free)

    def fake_resolve(preference="auto"):
        calls.append("resolve_device")
        return ResolvedDevice(requested=preference, device="cuda:0", name="fake", total_memory_bytes=None)

    def fake_load(_config, _device):
        calls.append("load_encoder")
        raise Stop

    monkeypatch.setattr(gpu_session_module, "GpuLease", FakeLease)
    monkeypatch.setattr(gpu_session_module, "unload_ollama_models", fake_unload)
    monkeypatch.setattr(gpu_session_module, "check_cuda_headroom", fake_headroom)
    monkeypatch.setattr(gpu_session_module, "release_cuda_memory", lambda: None)
    monkeypatch.setattr(prepare_features, "resolve_device", fake_resolve)
    monkeypatch.setattr(prepare_features, "load_encoder", fake_load)

    world = make_world(tmp_path, two_slides())
    with pytest.raises(Stop):
        prepare_features.main(base_args(world, "--device", "cuda", "--gpu-lease", "on"))
    assert calls == ["acquire", "unload", "headroom", "resolve_device", "load_encoder", "release"]
    capsys.readouterr()


def test_unavailable_device_is_a_structured_config_error(tmp_path, monkeypatch, capsys):
    """WR-04: ``DeviceUnavailableError`` from ``resolve_device`` exits 2 with one stderr JSON object, no traceback."""
    import wsi_ai.runtime.gpu_session as gpu_session_module

    class FakeLease:
        waited_s = 0.0

        def __init__(self, *_a, **_k) -> None:
            pass

        def acquire(self, _wait_s, on_wait=None) -> None:
            pass

        def update_holder(self, **_k) -> None:
            pass

        def release(self) -> None:
            pass

    def unavailable(preference="auto"):
        raise DeviceUnavailableError(f"requested device {preference!r} is not available")

    monkeypatch.setattr(gpu_session_module, "GpuLease", FakeLease)
    monkeypatch.setattr(gpu_session_module, "unload_ollama_models",
                        lambda _host=None: SimpleNamespace(reachable=False, loaded_before=(), unloaded=(), foreign=()))
    monkeypatch.setattr(gpu_session_module, "check_cuda_headroom",
                        lambda min_free, device_index=0: SimpleNamespace(measured=False, free_bytes=None,
                                                                         required_bytes=min_free))
    monkeypatch.setattr(gpu_session_module, "release_cuda_memory", lambda: None)
    monkeypatch.setattr(prepare_features, "resolve_device", unavailable)

    world = make_world(tmp_path, two_slides())
    code = prepare_features.main(base_args(world, "--device", "cuda", "--gpu-lease", "on"))
    captured = capsys.readouterr()
    lines = [line for line in captured.err.strip().splitlines() if line.strip()]
    payload = json.loads(lines[-1])
    assert code == 2 and payload["error"] == "device_unavailable" and payload["exit_code"] == 2
    assert "Traceback" not in captured.err


def test_paths_independent_of_cwd_and_preflight_lock_path(tmp_path):
    world = make_world(tmp_path, two_slides())
    cwd = tmp_path / "elsewhere"
    cwd.mkdir()
    args = no_path_args(world, "--report", str(world["report"]))

    done = run_cli(world, args, cwd=cwd)
    assert done.returncode == 0, done.stderr[-2000:] + done.stdout[-2000:]
    assert list(cwd.iterdir()) == []  # nothing is created in the CWD
    summary = json.loads(done.stdout.strip().splitlines()[-1])
    resolved = summary["resolved_paths"]
    assert resolved["data"] == str(world["raw"].resolve()) and resolved["processed"] == str(world["processed"].resolve())
    assert resolved["weights"] == str(WEIGHTS.resolve()) and resolved["gpu_lock"] == str(tmp_path / "jobs" / "gpu.lock")
    report = load_report(world)
    assert_no_absolute_paths(report, where="prepare_report")  # the written report is repo-relative only
    assert str(tmp_path) not in world["report"].read_text()

    # --preflight: PASS/FAIL lines, the absolute lock path, nothing created, exit 0
    fresh = make_world_dir_copy(world, tmp_path / "pre")
    ok = run_cli(fresh, no_path_args(fresh, "--preflight"), cwd=cwd)
    assert ok.returncode == 0, ok.stdout + ok.stderr[-2000:]
    lines = ok.stdout.splitlines()
    assert all(line.startswith(("PASS", "FAIL")) for line in lines if line.strip())
    assert not any(line.startswith("FAIL") for line in lines)
    assert any(str(tmp_path / "jobs" / "gpu.lock") in line and "gpu_lock" in line for line in lines)
    assert any("holder" in line and "none" in line for line in lines)
    assert list(cwd.iterdir()) == [] and not fresh["processed"].exists()

    missing = run_cli(fresh, no_path_args(fresh, "--preflight"), cwd=cwd, WSI_ENCODER_WEIGHTS_DIR=str(tmp_path / "nope"))
    assert missing.returncode == 2
    assert any(line.startswith("FAIL") and "weights" in line for line in missing.stdout.splitlines())


def make_world_dir_copy(world: dict, new_tmp: Path) -> dict:
    """A second, independent synthetic world (its own raw dir, labels and task) for the preflight half."""
    new_tmp.mkdir()
    return make_world(new_tmp, world["specs"])


def test_preflight_real_cohort_items(tmp_path, capsys, monkeypatch):
    world = make_world(tmp_path, two_slides())
    qc = tmp_path / "raw" / "tcga_nsclc" / "qc"
    qc.mkdir(parents=True)
    (qc / "qc_final_v1.json").write_text(json.dumps({"status": "complete"}))
    sha = hashlib.sha256(world["labels"].read_bytes()).hexdigest()
    world["task"].write_text(yaml.safe_dump({
        "task_id": "synthetic_prep", "task_name": "Synthetic real-shaped", "label_mapping": {"neg": 0, "pos": 1},
        "dataset_manifest": "labels.csv",
        "dataset": {"synthetic": False, "cohort_id": "coh_synthetic0001", "label_csv_sha256": sha},
    }))
    monkeypatch.setenv("WSI_DATA_DIR", str(world["raw"]))
    real = ["--task-config", str(world["task"]), "--weights-dir", str(WEIGHTS), "--target-mpp", "0.5",
            "--mpp-tolerance", "0.05", "--output-size", "256", "--min-patches", "50", "--device", "cuda",
            "--preflight"]
    code, out, err = run_main(capsys, real)
    assert code == 0, out + err
    for item in ("label sha", "qc_final_v1.json", "slides present 2/2", "encoder weights", "patch config", "processed dir"):
        assert any(line.startswith("PASS") and item in line for line in out.splitlines()), (item, out)

    code, out, _ = run_main(capsys, [*real[:-5], "--min-patches", "1", "--device", "cuda", "--preflight"])
    assert code == 2 and any(line.startswith("FAIL") and "patch config" in line for line in out.splitlines())

    (qc / "qc_final_v1.json").write_text(json.dumps({"status": "incomplete"}))
    code, out, _ = run_main(capsys, real)
    assert code == 2 and any(line.startswith("FAIL") and "qc_final_v1.json" in line for line in out.splitlines())

    # a real cohort outside preflight refuses a patch config that is not PATCH_DEFINITION (exit 2, nothing processed)
    code, _, err = run_main(capsys, [
        "--task-config", str(world["task"]), "--weights-dir", str(WEIGHTS), "--target-mpp", "0.4",
        "--device", "cpu", "--gpu-lease", "off", "--report", str(world["report"]),
    ])
    assert code == 2 and json.loads(err.strip().splitlines()[-1])["error"] == "patch_definition"
    assert not world["report"].exists()


def test_prepare_run_manifest_and_scan(tmp_path, capsys, monkeypatch):
    world = make_world(tmp_path, two_slides())
    code, _, err = run_main(capsys, base_args(world))
    assert code == 0, err
    run_dir = world["report"].parent
    manifest = json.loads((run_dir / "run_manifest.json").read_text())
    assert manifest["kind"] == "prepare" and manifest["run_id"] == "prep_test"
    assert manifest["honesty_level"] == "SYNTHETIC-TESTED"
    assert manifest["data"]["task_id"] == "synthetic_prep" and manifest["data"]["source"] == "cohort"
    assert manifest["data"]["label_csv_sha256"] == hashlib.sha256(world["labels"].read_bytes()).hexdigest()
    assert manifest["data"]["cohort_id"] == "coh_synthetic0001"
    assert manifest["gpu_lease"]["required"] is False
    assert scan_run_dir(run_dir, check_test_ids=False)["clean"] is True

    # a report directly in the runs dir (not strictly inside) gets no manifest
    plain = tmp_path / "prep.json"
    code, _, _ = run_main(capsys, [*base_args(world, report=False), "--report", str(plain)])
    assert code == 0 and not (tmp_path / "run_manifest.json").exists()

    # an identifier in the run directory is exit 4
    monkeypatch.setattr(prepare_features, "scan_run_dir", lambda *_a, **_k: {"clean": False, "identifier_hits": [1]})
    code, _, err = run_main(capsys, base_args(world))
    assert code == 4 and json.loads(err.strip().splitlines()[-1])["error"] == "run_dir_scan"


# --------------------------------------------------------------------------- task 3
def pilot_world(tmp_path: Path) -> tuple[dict, Path]:
    """Ten dev slides (5 per class, distinct sites) and a synthetic ``slides_qc.csv`` with one 20x and one J2K per class."""
    specs = [
        {"name": f"p{i}", "cls": "neg" if i < 5 else "pos", "split": "train" if i % 2 == 0 else "val", "site": f"S{i:02d}"}
        for i in range(10)
    ]
    world = make_world(tmp_path, specs)
    world["report"] = tmp_path / "pilot" / "prepare_report.json"
    lines = ["patient_id,slide_id,class_label,split,site_id,mpp_x,mag_class,compression,est_tissue_patches,qc_status"]
    for i, (spec, slide_id) in enumerate(zip(specs, world["ids"], strict=True)):
        mag = "20x" if i in (1, 6) else "40x"
        compression = "J2K" if i in (2, 7) else "JPEG"
        lines.append(f"PAT{i:03d},{slide_id},{spec['cls']},{spec['split']},{spec['site']},0.5,{mag},{compression},100,pass")
    qc = tmp_path / "slides_qc.csv"
    qc.write_text("\n".join(lines) + "\n")
    return world, qc


def key_tree(value, *, key=None):
    if isinstance(value, dict) and key != "num_workers_trial":
        return {k: key_tree(v, key=k) for k, v in value.items()}
    return None


def run_pilot(world: dict, qc: Path, capsys, *extra: str) -> tuple[int, Path]:
    bench = world["tmp"] / "bench.json"
    code, _, err = run_main(capsys, base_args(world, "--pilot", "10", "--qc-csv", str(qc),
                                              "--benchmark-out", str(bench), *extra))
    assert code == 0, err[-2000:]
    return code, bench


def test_pilot_benchmark_json_public(tmp_path, capsys):
    world, qc = pilot_world(tmp_path)
    _, bench_path = run_pilot(world, qc, capsys)
    bench = json.loads(bench_path.read_text())

    cohort_batch.assert_public_json(bench)  # = privacy.assert_committed_json_clean
    assert key_tree(bench) == key_tree(PHASE7_PILOT)
    assert list(bench["rows"]) == [f"pilot_{n:02d}" for n in range(1, 11)]
    assert bench["honesty_level"] == "SYNTHETIC-TESTED" and bench["schema"] == "bench-tcga-prepare/1.0"
    assert bench["num_workers_trial"] is None and bench["adopted_num_workers"] == 0
    assert {"error", "patient_key", "slide_id"}.isdisjoint(bench["rows"]["pilot_01"])
    text = bench_path.read_text()
    assert ".tif" not in text and str(tmp_path) not in text
    for slide_id in world["ids"]:
        assert slide_id not in text
    # mag / compression come from the qc csv, the role order is class order
    assert [r["mag_class"] for r in bench["rows"].values()].count("20x") == 2
    assert [r["compression"] for r in bench["rows"].values()].count("J2K") == 2

    report_bytes = world["report"].read_bytes()
    assert bench["sources"] == [artifact_ref(
        "tcga_nsclc_prepare_resnet_pilot_v1_prepare_report", hashlib.sha256(report_bytes).hexdigest())]
    report = json.loads(report_bytes)
    assert [r["pilot_role"] for r in report["slides"]] == [f"pilot_{n:02d}" for n in range(1, 11)]
    assert {r["partition"] for r in report["slides"]} == {"dev"} and report["partition"] == "dev"
    assert set(bench["host"]) == set(PHASE7_PILOT["host"]) and set(bench["software"]) == set(PHASE7_PILOT["software"])
    assert set(bench["gpu_idle_snapshot"]) == set(PHASE7_PILOT["gpu_idle_snapshot"])

    for leak in ({"slide_id": "slide_0123456789abcdef"}, {"patient_key": "pat_0123456789abcdef"}):
        bad = json.loads(text)
        bad["rows"]["pilot_01"].update(leak)
        with pytest.raises(PrivacyLeakError):
            cohort_batch.assert_public_json(bad)


def test_benchmark_out_refuses_committed_dir_for_synthetic(tmp_path, capsys):
    world, qc = pilot_world(tmp_path)
    target = REPO / "experiments" / "benchmarks" / "x_synthetic_refused.json"
    code, _, err = run_main(capsys, base_args(world, "--pilot", "10", "--qc-csv", str(qc),
                                              "--benchmark-out", "experiments/benchmarks/x_synthetic_refused.json"))
    assert code == 2 and json.loads(err.strip().splitlines()[-1])["error"] == "benchmark_out"
    assert not target.exists() and not world["processed"].exists()  # refused before any work

    code, _, err = run_main(capsys, base_args(world, "--benchmark-out", str(tmp_path / "b.json")))  # no --pilot
    assert code == 2 and json.loads(err.strip().splitlines()[-1])["error"] == "benchmark_out"
    code, _, err = run_main(capsys, base_args(world, "--pilot", "10", "--qc-csv", str(qc),
                                              "--benchmark-out", str(tmp_path / "b.json"), report=False))  # no --report
    assert code == 2 and not (tmp_path / "b.json").exists()
    code, _, err = run_main(capsys, base_args(world, "--pilot", "10", "--partition", "test", "--qc-csv", str(qc)))
    assert code == 2


def test_worker_trial_rewrites_benchmark(tmp_path, capsys):
    world, qc = pilot_world(tmp_path)
    _, bench_path = run_pilot(world, qc, capsys)
    pilot_report = world["report"]
    report_bytes, before = pilot_report.read_bytes(), json.loads(bench_path.read_text())

    trial_dir = tmp_path / "trial"
    trial_args = ["--num-workers", "2", "--worker-trial-of", str(pilot_report), "--benchmark-out", str(bench_path),
                  "--qc-csv", str(qc)]
    # the default processed dir would hit the pilot caches: refused
    code, _, err = run_main(capsys, base_args(world, *trial_args, report=False))
    assert code == 2 and json.loads(err.strip().splitlines()[-1])["error"] == "worker_trial"
    assert json.loads(bench_path.read_text()) == before

    code, out, err = run_main(capsys, base_args(world, *trial_args, "--processed-dir", str(trial_dir), report=False))
    assert code == 0, err[-2000:]
    assert pilot_report.read_bytes() == report_bytes  # the pilot report is never touched
    after = json.loads(bench_path.read_text())
    trial = after["num_workers_trial"]
    assert {"num_workers", "num_workers_tried", "roles", "median_pps_gain", "peak_rss_bytes_max", "adopted", "note"} <= set(trial)
    assert trial["num_workers_tried"] == 2
    assert len(trial["roles"]) == 2 and set(trial["roles"]) <= set(after["rows"])
    assert "page cache" in trial["note"] and isinstance(trial["adopted"], bool)
    assert after["adopted_num_workers"] == trial["num_workers"] in (0, 2)
    assert after["rows"] == before["rows"] and after["sources"] == before["sources"]
    assert after["host"] == before["host"] and after["measured_at"] == before["measured_at"]
    cohort_batch.assert_public_json(after)
    assert key_tree(after) == key_tree(PHASE7_PILOT)
    assert ".tif" not in bench_path.read_text() and "worker trial" in out.lower()
    assert trial_dir.is_dir()  # the trial caches live under the explicit dir (deleted by the operator, D-08)


def test_extractions_out_written_only_when_all_ok(tmp_path, capsys):
    specs = [
        {"name": "c", "cls": "neg", "split": "test"}, {"name": "a", "cls": "pos", "split": "train"},
        {"name": "b", "cls": "neg", "split": "val"},
    ]
    world = make_world(tmp_path, specs)
    out = tmp_path / "splits" / "synthetic_prep" / "cohort_extractions_v1.json"
    args = base_args(world, "--extractions-out", str(out))

    code, _, err = run_main(capsys, args)
    assert code == 0, err[-2000:]
    sidecar = out.with_name(out.name + ".sha256")
    raw = out.read_bytes()
    assert sidecar.read_text() == f"{hashlib.sha256(raw).hexdigest()}  {out.name}\n"
    registry = json.loads(raw)
    assert registry["schema"] == "cohort-extractions/1.0" and registry["task_id"] == "synthetic_prep"
    assert registry["prepare_report_sha256"] == hashlib.sha256(world["report"].read_bytes()).hexdigest()
    ids = [s["slide_id"] for s in registry["slides"]]
    assert ids == sorted(world["ids"]) and len(ids) == 3
    partition = {s["slide_id"]: s["partition"] for s in registry["slides"]}
    assert partition[world["ids"][0]] == "test" and partition[world["ids"][1]] == partition[world["ids"][2]] == "dev"
    assert all(set(s) == {"slide_id", "partition", "extraction_id", "patch_count", "feature_id"} for s in registry["slides"])
    assert b".tif" not in raw and b"num_workers" not in raw and b"batch_size" not in raw

    code, _, err = run_main(capsys, args)  # identical rerun: no-op, same bytes
    assert code == 0, err[-2000:]
    assert out.read_bytes() == raw

    tampered = json.loads(raw)
    tampered["dataset_sha256"] = "0" * 64
    out.write_text(json.dumps(tampered, indent=2, sort_keys=True) + "\n")
    changed = out.read_bytes()
    code, _, err = run_main(capsys, args)  # different pins: exit 3, file untouched
    assert code == 3 and json.loads(err.strip().splitlines()[-1])["error"] == "extractions_conflict"
    assert out.read_bytes() == changed

    # a failing slide: exit 1 and no registry
    (world["raw"] / "a.tif").unlink()
    other = tmp_path / "splits" / "synthetic_prep" / "other_extractions.json"
    code, _, _ = run_main(capsys, base_args(world, "--extractions-out", str(other)))
    assert code == 1 and not other.exists() and not other.with_name(other.name + ".sha256").exists()

    # usage errors (exit 2): a partition other than all, a selection, no report
    for extra in (["--partition", "dev"], ["--limit", "2"], ["--pilot", "10"]):
        code, _, err = run_main(capsys, base_args(world, *extra, "--extractions-out", str(other)))
        assert code == 2 and not other.exists()
    code, _, _ = run_main(capsys, base_args(world, "--extractions-out", str(other), report=False))
    assert code == 2 and not other.exists()
