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
