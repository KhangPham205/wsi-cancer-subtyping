"""The Phase 7 batch preparation CLI (``experiments/prepare_features.py``, D-05..D-10) on SYNTHETIC slides.

Every slide here is a tiny tiled TIFF written by the test; every number measured is a pipeline check, never a
performance claim. The tests need the installed resnet weights under the MAIN checkout's
``data/models/encoders`` (pattern of ``test_experiment_scripts.py``) and skip without them.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest
import yaml
from wsi_ai.datasets import cohort_batch
from wsi_ai.slide_identity import compute_slide_id
from wsi_ai.tasks.labels import PATIENT_KEY_PATTERN

prepare_features = pytest.importorskip("prepare_features")
tifffile = pytest.importorskip("tifffile")

EXPERIMENTS = Path(__file__).resolve().parents[1]
REPO = EXPERIMENTS.parent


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
