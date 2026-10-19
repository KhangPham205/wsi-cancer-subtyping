"""CLI tests for ``experiments/attention_checks.py`` (XAI-06; 10 D-48, D-49, R-25..R-28, R-49).

Everything here runs on SYNTHETIC data: a tiny randomly initialised ABMIL, three synthetic feature caches and
matching ``result.json`` files. Passing these tests shows the CLI wires the library, refuses held-out data and
writes honest, privacy-clean output; it is NOT evidence that attention explains anything.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import numpy as np
import torch
from wsi_ai.features.feature_store import FeatureCacheIdentity, FeatureCacheWriter
from wsi_ai.imaging.patch_manifest import PatchManifest
from wsi_ai.inference.results import INFERENCE_DIRNAME, INFERENCE_RESULT
from wsi_ai.models.abmil import ABMIL, ABMILConfig
from wsi_ai.models.checkpoint import (
    PROVENANCE_SYNTHETIC,
    CheckpointContract,
    patch_signature,
    save_checkpoint,
)
from wsi_ai.slide_identity import compute_slide_id

import attention_checks as cli

DIM = 16
TASK_ID = "synthetic_task"
MODEL_ID = "synthetic_attention_model"
CLASS_NAMES = ("neg", "pos")
ENCODER = {
    "encoder_id": "test_tiny_cnn",
    "encoder_version": "0.0.1",
    "encoder_weights_sha256": "synthetic-test-weights",
    "preprocessing_fingerprint": "fp",
}
PATCH_CFG = {
    "output_width": 256, "output_height": 256, "resolution_mode": "native_level",
    "target_mpp_x": None, "target_mpp_y": None, "native_level": 0,
}
N_SLIDES = 3
RUN_DIR_NAME = re.compile(r"^\d{8}-\d{4}_attention_checks_[0-9a-f]{8}$")


def _patch_manifest(slide_id: str, n: int) -> PatchManifest:
    xs = np.arange(n, dtype=np.int64) * 256
    return PatchManifest(
        directory=Path("/nonexistent"),
        metadata={
            "slide_id": slide_id, "slide_version": "1:1:1", "extraction_id": "ext_" + "0" * 16,
            "extraction_config": PATCH_CFG, "native_level": 0, "native_level_downsample": 1.0,
            "footprint": {"width": 256, "height": 256}, "coordinate_system": "level0_wsi_pixels",
            "patch_count": n,
        },
        patch_ids=[f"p{i:06d}" for i in range(n)],
        x_level0=xs, y_level0=np.zeros(n, np.int64),
        width_level0=np.full(n, 256, np.int64), height_level0=np.full(n, 256, np.int64),
        output_width=256, output_height=256, tissue_fraction=np.ones(n, np.float32),
    )


def _write_cache(processed: Path, slide_id: str, rng: np.random.Generator, n: int) -> str:
    manifest = _patch_manifest(slide_id, n)
    identity = FeatureCacheIdentity.build(manifest, **ENCODER)
    emb = rng.normal(size=(n, DIM)).astype(np.float32)
    with FeatureCacheWriter(processed, identity, manifest, DIM, {"encoder_id": ENCODER["encoder_id"]}) as writer:
        writer.write_batch(np.arange(n), emb)
        entry = writer.commit({"note": "synthetic"})
    return entry.feature_id


def _model(seed: int) -> ABMIL:
    torch.manual_seed(seed)
    config = ABMILConfig(in_dim=DIM, num_classes=2, hidden_dim=8, attention_dim=4, dropout=0.0, gated=True)
    return ABMIL(config).eval()


def _save(directory: Path, model_id: str, seed: int, provenance: str) -> None:
    model = _model(seed)
    contract = CheckpointContract(
        model_id=model_id, model_version="0.0.1", architecture="abmil", model_config=model.config.to_dict(),
        task={"task_id": TASK_ID, "task_name": "Synthetic", "label_mapping": {"neg": 0, "pos": 1},
              "num_classes": 2, "prediction_unit": "slide"},
        embedding_dim=DIM, encoder=dict(ENCODER), patch_extraction=patch_signature(PATCH_CFG),
        feature_algorithm={"name": "frozen_encoder_patch_features", "version": "1.0.0"},
        training={"note": "synthetic, randomly initialised"}, software={"python": "test"},
        provenance=provenance,
    )
    save_checkpoint(directory, contract, model)


def build_synthetic_world(root: Path, *, provenance: str = PROVENANCE_SYNTHETIC) -> dict:
    """A tmp world for the CLI: a registered tiny ABMIL, 2 fold checkpoints, 3 slides with caches and results.

    Importable outside pytest (the Phase 10 exit evidence run reuses it). Returns ``models_dir``,
    ``processed_dir``, ``model_id``, ``inference_ids``, ``fold_checkpoints`` and, for the label CSV helper,
    ``slide_ids`` and ``patients`` (identical order).
    """
    root = Path(root)
    models_dir = root / "models"
    processed_dir = root / "processed"
    _save(models_dir / MODEL_ID, MODEL_ID, 0, provenance)
    folds = []
    for k in range(2):
        directory = root / "folds" / f"fold_{k}"
        _save(directory, f"synthetic_fold_{k}", 1 + k, provenance)
        folds.append(directory)
    rng = np.random.default_rng(0)
    slide_ids, patients, inference_ids = [], [], []
    for i in range(N_SLIDES):
        slide_id = compute_slide_id(f"synthetic/s{i}.tif")
        feature_id = _write_cache(processed_dir, slide_id, rng, int(rng.integers(30, 60)))
        inference_id = "inf_" + hashlib.sha256(f"{slide_id}|{MODEL_ID}".encode()).hexdigest()[:16]
        result_dir = processed_dir / slide_id / INFERENCE_DIRNAME / inference_id
        result_dir.mkdir(parents=True)
        (result_dir / INFERENCE_RESULT).write_text(json.dumps({
            "inference_id": inference_id, "status": "completed", "slide_id": slide_id, "model_id": MODEL_ID,
            "task_id": TASK_ID, "feature_cache_ids": [feature_id], "feature_cache_id": feature_id,
        }))
        slide_ids.append(slide_id)
        patients.append(f"P{i}")
        inference_ids.append(inference_id)
    return {
        "models_dir": models_dir, "processed_dir": processed_dir, "model_id": MODEL_ID,
        "inference_ids": inference_ids, "fold_checkpoints": folds,
        "slide_ids": slide_ids, "patients": patients,
    }


def write_label_csv(path: Path, world: dict, splits: list[str]) -> Path:
    rows = ["slide_id,slide_ref,patient_id,class_label,split"]
    for i, (slide_id, patient) in enumerate(zip(world["slide_ids"], world["patients"], strict=True)):
        rows.append(f"{slide_id},synthetic/s{i}.tif,{patient},{CLASS_NAMES[i % 2]},{splits[i]}")
    path.write_text("\n".join(rows) + "\n")
    return path


def base_args(world: dict, *extra: str) -> list[str]:
    args = ["--models-dir", str(world["models_dir"]), "--model-id", world["model_id"],
            "--processed-dir", str(world["processed_dir"])]
    for inference_id in world["inference_ids"]:
        args += ["--inference-id", inference_id]
    return [*args, *extra]


# --------------------------------------------------------------------------- tracer
def test_cli_synthetic_run_writes_json_labelled_synthetic(tmp_path, capsys):
    world = build_synthetic_world(tmp_path / "world")
    argv = base_args(
        world, "--allow-synthetic", "--device", "cpu", "--gpu-lease", "off",
        "--checks", "randomization,deletion,stability", "--split", "dev",
        *[a for p in world["fold_checkpoints"] for a in ("--fold-checkpoint", str(p))],
    )
    assert cli.main(argv) == 0
    summary = json.loads(capsys.readouterr().out)

    run_dir = Path(summary["run_dir"])
    assert RUN_DIR_NAME.fullmatch(run_dir.name)
    assert run_dir.parent == tmp_path.resolve()  # WSI_EXPERIMENTS_RUNS_DIR is tmp_path
    assert sorted(p.name for p in run_dir.iterdir()) == ["attention_checks.json", "run_manifest.json"]

    doc = json.loads((run_dir / "attention_checks.json").read_text())
    assert doc["schema"] == "attention-checks/1"
    assert doc["honesty_level"] == "SYNTHETIC-TESTED"
    assert doc["model_id"] == MODEL_ID and doc["n_slides"] == N_SLIDES
    assert doc["split"] == "dev" and doc["split_check"] == "not_performed"
    assert doc["caveat"] == "attention is not explanation (Jain & Wallace 2019); association, not localisation"

    stages = [row["stage"] for row in doc["randomization"]["cascade"]]
    assert stages == ["classifier", "attention_w", "attention_uv", "instance_encoder"]
    assert doc["randomization"]["differs_heuristic"]["rule"] == "median_rho < 0.5"
    assert doc["deletion"]["qs"] == [1, 5, 10, 20] and doc["deletion"]["n_random"] == 20
    for per_q in doc["deletion"]["per_q"]:
        assert {"q", "mean_drop_top", "mean_drop_random", "mean_diff", "ci95", "ci_method", "B"} <= set(per_q)
    assert doc["stability"]["models"] == ["fold_0", "fold_1"]
    assert doc["stability"]["pairwise_median_rho"] is not None

    allowed = {"patient_key", "inference_id"}
    for per_slide in (
        doc["randomization"]["cascade"][0]["per_slide"], doc["deletion"]["per_slide"], doc["stability"]["per_slide"]
    ):
        assert len(per_slide) == N_SLIDES
        for row in per_slide:
            assert allowed <= set(row)
            assert re.fullmatch(r"pat_[0-9a-f]{16}", row["patient_key"])
            assert row["inference_id"] in world["inference_ids"]

    manifest = json.loads((run_dir / "run_manifest.json").read_text())
    assert manifest["kind"] == "attention_checks" and manifest["honesty_level"] == "SYNTHETIC-TESTED"
    assert manifest["test_access_count"] == 0 and manifest["run_id"] == run_dir.name


# --------------------------------------------------------------------------- Task 2: guards
def _lock_spy(monkeypatch) -> list[str]:
    """Spy on every grant/acquire entry point of the Phase 5 lock class; the CLI must never reach one."""
    from wsi_ai.evaluation.test_lock import TestLock

    calls: list[str] = []
    for name in ("acquire", "_grant", "_write", "from_cv_split_dict"):
        original = getattr(TestLock, name)

        def spy(*a, _name=name, _original=original, **k):
            calls.append(_name)
            return _original(*a, **k)

        monkeypatch.setattr(TestLock, name, spy)
    return calls


def _eval_locks_listing(tmp_path: Path) -> list[tuple[str, str]]:
    root = tmp_path / "eval_locks"
    if not root.exists():
        return []
    return sorted(
        (p.relative_to(root).as_posix(), hashlib.sha256(p.read_bytes()).hexdigest())
        for p in root.rglob("*") if p.is_file()
    )


def _run_dirs(tmp_path: Path) -> list[Path]:
    return sorted(tmp_path.glob("*_attention_checks_*"))


def _error(capsys) -> dict:
    return json.loads(capsys.readouterr().err.strip().splitlines()[-1])


def test_cli_refuses_test_split_without_grant(tmp_path, monkeypatch, capsys):
    calls = _lock_spy(monkeypatch)
    before = _eval_locks_listing(tmp_path)
    missing = tmp_path / "does_not_exist"

    # (a) --split test exits 4 before any file is opened: every path is missing, a file open would exit 2 or 3
    for value in ("test", "Test", " TEST "):
        code = cli.main(["--models-dir", str(missing), "--model-id", "m", "--processed-dir", str(missing),
                         "--inference-id", "inf_" + "0" * 16, "--label-csv", str(missing / "labels.csv"),
                         "--split", value])
        assert code == cli.EXIT_TEST_ACCESS_REFUSED == 4
        assert _error(capsys)["error"] == "test_access_refused"
    # any other value is a usage error
    for value in ("val", "train", "all", ""):
        assert cli.main(["--models-dir", str(missing), "--model-id", "m", "--split", value]) == cli.EXIT_CONFIG
        capsys.readouterr()

    world = build_synthetic_world(tmp_path / "world")
    ok = base_args(world, "--allow-synthetic", "--gpu-lease", "off", "--checks", "deletion")

    # (b) the removed unlock flags (and their abbreviations) are argparse errors
    assert cli.main([*ok, "--new-test-access", "--reason", "x"]) == 2
    assert cli.main([*ok, "--new_test_access", "--reason", "x"]) == 2
    assert cli.main([*ok, "--new-test", "--reason", "x"]) == 2
    assert cli.main([*ok, "--allow-syn"]) == 2  # abbreviations are off, so none can alias a removed flag
    capsys.readouterr()

    # (c) a dev run whose list holds a slide whose patient is split == test exits 4, writes no run dir
    csv_test = write_label_csv(tmp_path / "labels_test.csv", world, ["train", "val", "test"])
    assert cli.main([*ok, "--label-csv", str(csv_test)]) == 4
    assert _error(capsys)["error"] == "test_access_refused"

    # (d) a blank split, and a slide that is absent from the CSV, also exit 4 (fail-closed)
    csv_blank = write_label_csv(tmp_path / "labels_blank.csv", world, ["train", "val", ""])
    assert cli.main([*ok, "--label-csv", str(csv_blank)]) == 4
    capsys.readouterr()
    csv_absent = tmp_path / "labels_absent.csv"
    csv_absent.write_text("\n".join(
        ["slide_id,slide_ref,patient_id,class_label,split"]
        + [f"{world['slide_ids'][i]},synthetic/s{i}.tif,{world['patients'][i]},{CLASS_NAMES[i % 2]},train"
           for i in range(2)]) + "\n")
    assert cli.main([*ok, "--label-csv", str(csv_absent)]) == 4
    capsys.readouterr()

    assert _run_dirs(tmp_path) == []
    assert calls == []
    assert _eval_locks_listing(tmp_path) == before == []


def test_cli_dev_split_check_accepts_train_and_val(tmp_path, capsys):
    world = build_synthetic_world(tmp_path / "world")
    csv = write_label_csv(tmp_path / "labels.csv", world, ["train", "val", "train"])
    code = cli.main(base_args(world, "--allow-synthetic", "--gpu-lease", "off", "--checks", "deletion",
                              "--label-csv", str(csv)))
    assert code == 0
    summary = json.loads(capsys.readouterr().out)
    doc = json.loads((Path(summary["run_dir"]) / "attention_checks.json").read_text())
    assert doc["split_check"] == "label_csv"
    expected = {cli.patient_key(TASK_ID, p) for p in world["patients"]}
    assert {row["patient_key"] for row in doc["deletion"]["per_slide"]} == expected


def test_cli_does_not_import_the_lock_module():
    import subprocess
    import sys

    code = (
        "import sys; sys.path.insert(0, %r); import attention_checks; "
        "assert not [m for m in sys.modules if m.endswith('test_lock')], 'lock module imported'"
    ) % str(Path(cli.__file__).parent)
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr


def test_cli_refuses_trained_without_labels(tmp_path, capsys):
    world = build_synthetic_world(tmp_path / "world", provenance="trained_on_labeled_data")
    code = cli.main(base_args(world, "--gpu-lease", "off", "--checks", "deletion"))
    assert code == cli.EXIT_CONFIG
    assert "label" in _error(capsys)["message"].lower()
    assert _run_dirs(tmp_path) == []


def test_cli_refuses_trained_fold_with_synthetic_main_without_labels(tmp_path, capsys):
    """CR-AI-01: a synthetic main model must not let trained fold checkpoints skip the development-split proof."""
    world = build_synthetic_world(tmp_path / "syn")
    trained = build_synthetic_world(tmp_path / "tr", provenance="trained_on_labeled_data")
    argv = base_args(
        world, "--allow-synthetic", "--gpu-lease", "off", "--checks", "stability",
        "--fold-checkpoint", str(trained["fold_checkpoints"][0]),
        "--fold-checkpoint", str(trained["fold_checkpoints"][1]),
    )
    assert cli.main(argv) == cli.EXIT_CONFIG
    assert _error(capsys)["error"] == "config"
    assert _run_dirs(tmp_path) == []


def test_cli_refuses_mixed_provenance_even_with_labels(tmp_path, capsys):
    """D-49: synthetic and trained weights in one run have no honest single label, so the run is refused."""
    world = build_synthetic_world(tmp_path / "syn")
    trained = build_synthetic_world(tmp_path / "tr", provenance="trained_on_labeled_data")
    csv = write_label_csv(tmp_path / "labels.csv", world, ["train", "val", "train"])
    argv = base_args(
        world, "--allow-synthetic", "--gpu-lease", "off", "--checks", "stability", "--label-csv", str(csv),
        "--fold-checkpoint", str(trained["fold_checkpoints"][0]),
        "--fold-checkpoint", str(trained["fold_checkpoints"][1]),
    )
    assert cli.main(argv) == cli.EXIT_CONFIG
    assert _error(capsys)["error"] == "config"
    assert _run_dirs(tmp_path) == []


def test_cli_trained_run_with_dev_labels_is_trained_on_real(tmp_path, capsys):
    world = build_synthetic_world(tmp_path / "world", provenance="trained_on_labeled_data")
    csv = write_label_csv(tmp_path / "labels.csv", world, ["train", "val", "train"])
    argv = base_args(world, "--gpu-lease", "off", "--checks", "deletion", "--label-csv", str(csv))
    assert cli.main(argv) == 0
    run_dir = Path(json.loads(capsys.readouterr().out)["run_dir"])
    doc = json.loads((run_dir / "attention_checks.json").read_text())
    assert doc["honesty_level"] == "TRAINED-ON-REAL"
    assert doc["split_check"] == "label_csv"
    assert json.loads((run_dir / "run_manifest.json").read_text())["honesty_level"] == "TRAINED-ON-REAL"


def test_cli_refuses_patient_with_a_test_slide(tmp_path, capsys):
    """WR-AI-08 / XR-15: a patient with any test slide is held out even when the probed slide is train or val."""
    from wsi_ai.slide_identity import compute_slide_id

    world = build_synthetic_world(tmp_path / "world")
    csv = write_label_csv(tmp_path / "labels.csv", world, ["train", "train", "val"])
    extra_id = compute_slide_id("synthetic/extra.tif")
    with csv.open("a") as handle:  # same patient as slide 0, split test; the probed slides are all train or val
        handle.write(f"{extra_id},synthetic/extra.tif,{world['patients'][0]},{CLASS_NAMES[0]},test\n")
    code = cli.main(base_args(world, "--allow-synthetic", "--gpu-lease", "off", "--checks", "deletion",
                              "--label-csv", str(csv)))
    assert code == cli.EXIT_TEST_ACCESS_REFUSED
    assert _error(capsys)["error"] == "test_access_refused"
    assert _run_dirs(tmp_path) == []


def test_cli_synthetic_model_needs_allow_synthetic(tmp_path, capsys):
    world = build_synthetic_world(tmp_path / "world")
    assert cli.main(base_args(world, "--gpu-lease", "off", "--checks", "deletion")) == cli.EXIT_CONFIG
    assert "allow-synthetic" in _error(capsys)["message"]


def test_cli_stability_needs_two_fold_checkpoints(tmp_path, capsys):
    world = build_synthetic_world(tmp_path / "world")
    code = cli.main(base_args(world, "--allow-synthetic", "--gpu-lease", "off", "--checks", "stability",
                              "--fold-checkpoint", str(world["fold_checkpoints"][0])))
    assert code == cli.EXIT_CONFIG
    capsys.readouterr()


def test_cli_paths_resolve_from_repo_root_not_cwd(tmp_path, monkeypatch, capsys):
    import shutil

    tree = tmp_path / "repo"
    (tree / "src" / "ai" / "wsi_ai").mkdir(parents=True)
    (tree / "experiments" / "configs").mkdir(parents=True)
    real_protocol = Path(cli.__file__).parent / "configs" / "eval_protocol.yaml"
    shutil.copy(real_protocol, tree / "experiments" / "configs" / "eval_protocol.yaml")
    world = build_synthetic_world(tree / "data")
    elsewhere = tmp_path / "elsewhere_cwd"
    elsewhere.mkdir()
    monkeypatch.setenv("WSI_REPO_ROOT", str(tree))
    monkeypatch.chdir(elsewhere)

    argv = ["--models-dir", "data/models", "--model-id", world["model_id"], "--processed-dir", "data/processed",
            "--allow-synthetic", "--gpu-lease", "off", "--checks", "randomization"]
    for inference_id in world["inference_ids"]:
        argv += ["--inference-id", inference_id]
    assert cli.main(argv) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["processed_dir"] == str((tree / "data" / "processed").resolve())
    assert summary["models_dir"] == str((tree / "data" / "models").resolve())
    for key in ("run_dir", "attention_checks", "run_manifest", "out_root"):
        assert Path(summary[key]).is_absolute()

    # an --out-root outside the runs directory is refused, absolute or resolved against the repo root
    for out_root in (str(tmp_path.parent / "outside_runs"), "../../outside_runs"):
        assert cli.main([*argv, "--out-root", out_root]) == cli.EXIT_CONFIG
        capsys.readouterr()
    assert not (tmp_path.parent / "outside_runs").exists()


def test_cli_gpu_lease_off_requires_cpu(tmp_path, capsys):
    world = build_synthetic_world(tmp_path / "world")
    # --checks deletion: no other usage guard (such as the two-fold stability rule) can produce this exit 2
    code = cli.main(base_args(world, "--allow-synthetic", "--device", "cuda", "--gpu-lease", "off",
                              "--checks", "deletion"))
    assert code == cli.EXIT_CONFIG
    assert "lease" in _error(capsys)["message"].lower()
    assert _run_dirs(tmp_path) == []


def test_cli_gpu_busy_exits_5_without_cpu_fallback(tmp_path, monkeypatch, capsys):
    from contextlib import contextmanager

    from wsi_ai.runtime.gpu_lease import GpuBusyError

    @contextmanager
    def busy(**kwargs):
        raise GpuBusyError("lease held elsewhere", reason="lease_held")
        yield  # pragma: no cover

    monkeypatch.setattr(cli, "gpu_session", busy)
    world = build_synthetic_world(tmp_path / "world")
    code = cli.main(base_args(world, "--allow-synthetic", "--checks", "deletion"))
    assert code == cli.EXIT_GPU_BUSY == 5
    assert _error(capsys)["error"] == "gpu_busy"
    assert _run_dirs(tmp_path) == []


def test_cli_output_passes_privacy_scan(tmp_path, capsys):
    from wsi_ai.privacy import scan_public_payload

    world = build_synthetic_world(tmp_path / "world")
    csv = write_label_csv(tmp_path / "labels.csv", world, ["train", "val", "train"])
    argv = base_args(world, "--allow-synthetic", "--gpu-lease", "off", "--label-csv", str(csv),
                     *[a for p in world["fold_checkpoints"] for a in ("--fold-checkpoint", str(p))])
    assert cli.main(argv) == 0
    run_dir = Path(json.loads(capsys.readouterr().out)["run_dir"])
    text = (run_dir / "attention_checks.json").read_text()
    doc = json.loads(text)
    assert scan_public_payload(doc) == []
    assert scan_public_payload(json.loads((run_dir / "run_manifest.json").read_text())) == []
    for slide_id in world["slide_ids"]:
        assert slide_id not in text
    assert "synthetic/s" not in text and "P0" not in text.replace("pat_", "")

    def rows(node):
        if isinstance(node, dict):
            if "patient_key" in node:
                yield node
            for value in node.values():
                yield from rows(value)
        elif isinstance(node, list):
            for value in node:
                yield from rows(value)

    found = list(rows(doc))
    assert found
    for row in found:
        for key, value in row.items():
            if key in ("patient_key", "inference_id", "stage", "reason"):
                continue
            assert key in {"rho", "median_rho", "pairs", "stability", "base_prob", "n_patches", "drop_top",
                           "drop_random"}, key


def test_cli_privacy_finding_blocks_every_write(tmp_path, monkeypatch, capsys):
    from wsi_ai.privacy import PrivacyFinding

    monkeypatch.setattr(cli, "scan_public_payload", lambda obj, **k: [PrivacyFinding("/x", "PATH_LIKE")])
    world = build_synthetic_world(tmp_path / "world")
    code = cli.main(base_args(world, "--allow-synthetic", "--gpu-lease", "off", "--checks", "deletion"))
    assert code == cli.EXIT_INTEGRITY
    assert _run_dirs(tmp_path) == []
    capsys.readouterr()


def test_cli_never_overwrites_an_existing_run(tmp_path, monkeypatch, capsys):
    # pin the run id (WR-AI-09): no minute rollover can turn the second run into a legitimate new directory
    monkeypatch.setattr(cli, "make_run_id", lambda kind, sha: "20260101-0000_" + kind + "_" + sha[:8])
    world = build_synthetic_world(tmp_path / "world")
    argv = base_args(world, "--allow-synthetic", "--gpu-lease", "off", "--checks", "deletion")
    assert cli.main(argv) == 0
    first = json.loads(capsys.readouterr().out)
    result = Path(first["run_dir"]) / "attention_checks.json"
    before = result.read_bytes()
    assert cli.main(argv) == cli.EXIT_INTEGRITY
    assert _error(capsys)["error"] == "run_exists"
    assert result.read_bytes() == before
    assert len(_run_dirs(tmp_path)) == 1


def test_cli_model_mismatch_is_an_integrity_error(tmp_path, capsys):
    world = build_synthetic_world(tmp_path / "world")
    other = tmp_path / "world" / "models" / "other_model"
    import shutil

    shutil.copytree(world["models_dir"] / MODEL_ID, other)
    contract_path = other / "checkpoint.json"
    data = json.loads(contract_path.read_text())
    data["model_id"] = "other_model"
    contract_path.write_text(json.dumps(data))
    argv = base_args(world, "--allow-synthetic", "--gpu-lease", "off", "--checks", "deletion")
    argv[argv.index("--model-id") + 1] = "other_model"
    assert cli.main(argv) == cli.EXIT_INTEGRITY
    capsys.readouterr()
