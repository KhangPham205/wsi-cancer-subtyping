"""Seeded, torch-free synthetic inference fixture (Phase 10, D-50).

Every Phase 10 backend and E2E test needs a completed inference next to a real patch manifest without running
a network. :func:`write_synthetic_inference` writes one from a slide file alone: a Phase 2 manifest, a model
directory (``checkpoint.json`` format 1.1 with a dummy weights file, optionally a model card), a completed
``result.json`` carrying every ``InferenceResult`` field and an ``attention.h5`` with a Gaussian peak.

``architecture="context_mil"`` (Phase 20D-D5) writes the M1-shaped variant instead: a format 1.2 contract that
``requires_coords`` with a single ``phikon_v2`` encoder entry, contributions written and schema 1.1 stamped —
mirroring what the real M1 writer produces (never the 1.2 ``class_attention`` writer). The Phikon-v2 entry is
shape only; no weights are ever loaded here.

Everything written is labelled synthetic: the checkpoint provenance is ``synthetic_test_fixture`` and the card
(when present) is ``SYNTHETIC-TESTED``. The numbers carry no diagnostic meaning and must never be reported as
performance (AGENTS.md). Import rule: stdlib, numpy, h5py and openslide (slide dimensions only) plus torch-free
``wsi_ai`` modules; this module never imports torch (tested in a subprocess).
"""

from __future__ import annotations

import ast
import hashlib
import json
import platform
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np

import wsi_ai
from wsi_ai.features.encoder_specs import DEFAULT_ENCODER_ID, get_encoder_spec
from wsi_ai.imaging.patch_extraction import (
    ExtractionResolutionMode,
    PatchExtractionConfig,
)
from wsi_ai.imaging.patch_manifest import (
    PatchManifest,
    atomic_publish_dir,
    compute_extraction_id,
    load_patch_manifest,
    write_patch_manifest,
)
from wsi_ai.imaging.patch_sampling import PatchGridConfig, generate_patch_grid
from wsi_ai.inference.results import (
    ATTENTION_SCHEMA_VERSION,
    ATTN_ATTENTION,
    ATTN_CLASS_CONTRIBUTION,
    ATTN_LOGITS,
    INFERENCE_ATTENTION,
    INFERENCE_PIPELINE_VERSION,
    INFERENCE_RESULT,
    bag_feature_key,
    compute_inference_id,
    inference_dir,
)
from wsi_ai.models.checkpoint import (
    CHECKPOINT_JSON,
    PROVENANCE_SYNTHETIC,
    WEIGHTS_FILE,
    CheckpointContract,
    CheckpointError,
    patch_signature,
)
from wsi_ai.models.model_card import MODEL_CARD_FILE, build_synthetic_card
from wsi_ai.slide_identity import compute_slide_id, slide_file_version
from wsi_ai.visualization.heatmap import HeatmapGrid, cell_indices, grid_from_manifest

#: Checkpoint provenance of every fixture model (``wsi_ai.models.checkpoint.PROVENANCE_SYNTHETIC``).
SYNTHETIC_PROVENANCE = PROVENANCE_SYNTHETIC

#: Fixed timestamp, so a fixture written twice is byte-identical.
SYNTHETIC_CREATED_AT = "2026-01-01T00:00:00Z"

#: Gaussian attention peak: width in grid cells and the floor every patch keeps before normalisation (D-50).
PEAK_SIGMA_CELLS = 1.5
ATTENTION_FLOOR = 1e-4
CALIBRATION_TEMPERATURE = 1.3
#: Placeholder checksum of the encoder weights recorded in the contract; no encoder weights ever exist here.
_ENCODER_WEIGHTS_SHA256 = "a" * 64
_CARD_MODES = ("valid", "missing", "invalid")


@dataclass(frozen=True)
class SyntheticInferenceFixture:
    """What :func:`write_synthetic_inference` wrote; ids only, never paths."""

    slide_id: str
    extraction_id: str
    model_id: str
    inference_id: str
    patch_count: int
    peak_patch_index: int
    low_patch_index: int
    grid: HeatmapGrid


# --------------------------------------------------------------------------------------
# Manifest
# --------------------------------------------------------------------------------------


def write_synthetic_manifest(
    *,
    slide_path: Path,
    data_dir: Path,
    processed_dir: Path,
    output_size: int = 128,
    stride: int | None = None,
) -> PatchManifest:
    """Write a Phase 2 manifest (native level 0, no tissue mask) for ``slide_path`` and load it back."""
    import openslide

    slide_path, data_dir, processed_dir = Path(slide_path), Path(data_dir), Path(processed_dir)
    slide_id = compute_slide_id(slide_path.relative_to(data_dir))
    config = PatchExtractionConfig(
        output_width=output_size,
        output_height=output_size,
        resolution_mode=ExtractionResolutionMode.NATIVE_LEVEL,
        native_level=0,
        stride_x=stride,
        stride_y=stride,
    )
    osr = openslide.OpenSlide(str(slide_path))
    try:
        width, height = osr.dimensions
        downsamples = [float(d) for d in osr.level_downsamples]
    finally:
        osr.close()
    result = generate_patch_grid(PatchGridConfig(extraction=config), width, height, downsamples)
    extraction_id = compute_extraction_id(slide_id, config, None, None)
    out = write_patch_manifest(
        processed_dir / slide_id / extraction_id,
        slide_id=slide_id,
        slide_version=slide_file_version(slide_path),
        slide_width=width,
        slide_height=height,
        extraction_id=extraction_id,
        tissue_mask_id=None,
        config=config,
        result=result,
    )
    return load_patch_manifest(out)


# --------------------------------------------------------------------------------------
# Numbers
# --------------------------------------------------------------------------------------


def _softmax(values: np.ndarray) -> np.ndarray:
    shifted = values - float(values.max())
    exp = np.exp(shifted)
    return exp / exp.sum()


def _logits(num_classes: int) -> np.ndarray:
    """Deterministic logits: class 0 predicted, the rest descending (no randomness, so seeds never flip it)."""
    return np.asarray([1.2] + [-0.6 - 0.3 * k for k in range(num_classes - 1)], dtype=np.float64)


def _gaussian_attention(manifest: PatchManifest, grid: HeatmapGrid, peak_cell: tuple[int, int] | None) -> np.ndarray:
    """Per-patch weights: ``floor + exp(-d^2 / (2 sigma^2))`` around ``peak_cell`` (col, row), summing to 1."""
    cells = cell_indices(grid, manifest.x_level0, manifest.y_level0)
    col, row = cells % grid.cols, cells // grid.cols
    peak_col, peak_row = peak_cell if peak_cell is not None else (grid.cols // 2, grid.rows // 2)
    dist2 = (col - int(peak_col)) ** 2 + (row - int(peak_row)) ** 2
    raw = ATTENTION_FLOOR + np.exp(-dist2 / (2.0 * PEAK_SIGMA_CELLS**2))
    return raw / raw.sum()


def _class_contribution(attention: np.ndarray, logits: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """``a_i * (logit_c + noise_ic + shift_c)`` with ``shift_c`` chosen so each column sums to ``logit_c``.

    ``attention`` sums to 1, so adding ``a_i * (logit_c - S_c)`` to the column moves its sum from ``S_c`` to
    exactly ``logit_c`` while every row stays proportional to its attention (the Phase 9 definition).
    """
    n, c = attention.shape[0], logits.shape[0]
    raw = attention[:, None] * (logits[None, :] + rng.normal(0.0, 0.3, size=(n, c)))
    return raw + attention[:, None] * (logits - raw.sum(axis=0))[None, :]


def _disclaimer() -> str:
    """The pipeline DISCLAIMER read from ``pipeline.py`` with ``ast`` (importing it would pull in torch)."""
    import wsi_ai.inference as inference_pkg

    source = (Path(inference_pkg.__file__).parent / "pipeline.py").read_text(encoding="utf-8")
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "DISCLAIMER" for t in node.targets):
            return str(ast.literal_eval(node.value))
    raise RuntimeError("pipeline.py defines no DISCLAIMER.")


# --------------------------------------------------------------------------------------
# Model directory
# --------------------------------------------------------------------------------------


def _build_contract(
    manifest: PatchManifest,
    *,
    model_id: str,
    class_names: tuple[str, ...],
    task_id: str,
    calibrated: bool,
    weights_sha256: str,
    architecture: Literal["abmil", "context_mil"] = "abmil",
) -> CheckpointContract:
    if architecture not in ("abmil", "context_mil"):
        raise ValueError(f"architecture must be 'abmil' or 'context_mil', got {architecture!r}.")
    spec = get_encoder_spec("phikon_v2" if architecture == "context_mil" else DEFAULT_ENCODER_ID)
    encoder = {
        "encoder_id": spec.encoder_id,
        "encoder_version": spec.encoder_version,
        "encoder_weights_sha256": _ENCODER_WEIGHTS_SHA256,
        "preprocessing_fingerprint": spec.preprocessing.fingerprint(),
    }
    num_classes = len(class_names)
    if architecture == "context_mil":
        # The M1 shape (20D-D5): format 1.2, coords required, one phikon_v2 part, mamba mixer
        # pinned to the kernel scan (the recorded reference override is applied at load, never here).
        contract = CheckpointContract(
            model_id=model_id,
            model_version="0.0.1",
            architecture="context_mil",
            model_config={
                "in_dim": spec.embedding_dim,
                "num_classes": num_classes,
                "hidden_dim": 16,
                "attention_dim": 8,
                "dropout": 0.25,
                "mixer": "mamba",
                "mixer_config": {"direction": "bi", "positional_encoding": False, "scan_backend": "kernel"},
                "max_full_bag": 4096,
            },
            task={
                "task_id": task_id,
                "task_name": "Synthetic fixture task",
                "label_mapping": {name: i for i, name in enumerate(class_names)},
                "num_classes": num_classes,
                "prediction_unit": "slide",
            },
            embedding_dim=spec.embedding_dim,
            encoder=encoder,
            encoders=[
                {
                    "role": "primary",
                    **encoder,
                    "embedding_dim": spec.embedding_dim,
                    "license": spec.license,
                }
            ],
            patch_extraction=patch_signature(manifest.extraction_config),
            feature_algorithm={"name": "frozen_encoder_patch_features", "version": "1.0.0"},
            training={"note": "synthetic fixture, no training"},
            software={
                "python": platform.python_version(),
                "torch": None,
                "numpy": np.__version__,
                "wsi_ai": wsi_ai.__version__,
            },
            provenance=SYNTHETIC_PROVENANCE,
            weights_file=WEIGHTS_FILE,
            weights_sha256=weights_sha256,
            created_at=SYNTHETIC_CREATED_AT,
            format_version="1.2",
            requires_coords=True,
            coord_unit="grid",
            ordering="hilbert",
            supports_exact_contribution=True,
            permutation_invariant=False,
            calibration=(
                {
                    "method": "temperature",
                    "temperature": CALIBRATION_TEMPERATURE,
                    "fitted_on": "synthetic_fixture_logits",
                }
                if calibrated
                else None
            ),
        )
        errors = contract.validate()
        if errors:
            raise CheckpointError("Synthetic fixture contract is invalid: " + "; ".join(errors))
        return contract
    contract = CheckpointContract(
        model_id=model_id,
        model_version="0.0.1",
        architecture="abmil",
        model_config={
            "in_dim": spec.embedding_dim,
            "num_classes": num_classes,
            "hidden_dim": 16,
            "attention_dim": 8,
            "dropout": 0.25,
            "gated": True,
        },
        task={
            "task_id": task_id,
            "task_name": "Synthetic fixture task",
            "label_mapping": {name: i for i, name in enumerate(class_names)},
            "num_classes": num_classes,
            "prediction_unit": "slide",
        },
        embedding_dim=spec.embedding_dim,
        encoder=encoder,
        patch_extraction=patch_signature(manifest.extraction_config),
        feature_algorithm={"name": "frozen_encoder_patch_features", "version": "1.0.0"},
        training={"note": "synthetic fixture, no training"},
        software={
            "python": platform.python_version(),
            "torch": None,
            "numpy": np.__version__,
            "wsi_ai": wsi_ai.__version__,
        },
        provenance=SYNTHETIC_PROVENANCE,
        weights_file=WEIGHTS_FILE,
        weights_sha256=weights_sha256,
        created_at=SYNTHETIC_CREATED_AT,
        format_version="1.1",  # The synthetic V0 fixture preserves its released checkpoint shape.
        calibration=(
            {
                "method": "temperature",
                "temperature": CALIBRATION_TEMPERATURE,
                "fitted_on": "synthetic_fixture_logits",
            }
            if calibrated
            else None
        ),
    )
    errors = contract.validate()
    if errors:
        raise CheckpointError("Synthetic fixture contract is invalid: " + "; ".join(errors))
    return contract


def _write_model_dir(
    models_dir: Path,
    manifest: PatchManifest,
    *,
    model_id: str,
    class_names: tuple[str, ...],
    task_id: str,
    calibrated: bool,
    card: Literal["valid", "missing", "invalid"],
    architecture: Literal["abmil", "context_mil"] = "abmil",
) -> tuple[CheckpointContract, str]:
    """Publish ``models_dir/model_id`` (contract, dummy weights, optional card); returns the contract and weights hash."""
    weights = f"synthetic fixture weights for {model_id}; not a trained model\n".encode()
    weights_sha256 = hashlib.sha256(weights).hexdigest()
    contract = _build_contract(
        manifest,
        model_id=model_id,
        class_names=class_names,
        task_id=task_id,
        calibrated=calibrated,
        weights_sha256=weights_sha256,
        architecture=architecture,
    )
    contract_text = json.dumps(contract.to_dict(), indent=2)
    final = Path(models_dir) / model_id
    final.parent.mkdir(parents=True, exist_ok=True)
    tmp = final.parent / f".{model_id}.tmp-{uuid.uuid4().hex[:8]}"
    tmp.mkdir()
    try:
        (tmp / WEIGHTS_FILE).write_bytes(weights)
        (tmp / CHECKPOINT_JSON).write_text(contract_text, encoding="utf-8")
        if card != "missing":
            model_card = build_synthetic_card(
                contract, contract_sha256=hashlib.sha256(contract_text.encode("utf-8")).hexdigest()
            )
            if card == "invalid":
                del model_card["honesty_level"]  # a required key: validate_model_card must reject the card
            (tmp / MODEL_CARD_FILE).write_text(json.dumps(model_card, indent=2), encoding="utf-8")
        atomic_publish_dir(tmp, final)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return contract, weights_sha256


# --------------------------------------------------------------------------------------
# Inference artifacts
# --------------------------------------------------------------------------------------


def _write_attention_h5(
    path: Path,
    manifest: PatchManifest,
    attention: np.ndarray,
    *,
    inference_id: str,
    class_names: tuple[str, ...],
    logits: np.ndarray,
    contribution: np.ndarray | None,
) -> None:
    import h5py

    n = int(attention.shape[0])
    with h5py.File(str(path), "w") as f:
        f.create_dataset(ATTN_ATTENTION, data=attention.astype(np.float32))
        f.create_dataset("patch_index", data=np.arange(n, dtype=np.int64))
        f.create_dataset("x_level0", data=np.asarray(manifest.x_level0, dtype=np.int64))
        f.create_dataset("y_level0", data=np.asarray(manifest.y_level0, dtype=np.int64))
        f.create_dataset("width_level0", data=np.asarray(manifest.width_level0, dtype=np.int64))
        f.create_dataset("height_level0", data=np.asarray(manifest.height_level0, dtype=np.int64))
        if contribution is not None:
            dataset = f.create_dataset(ATTN_CLASS_CONTRIBUTION, data=contribution.astype(np.float32))
            dataset.attrs["definition"] = "a_i*(W_c h_i + b_c); column sums equal the logits"
            dataset.attrs["logit_space"] = "raw (pre-temperature)"
            f.create_dataset(ATTN_LOGITS, data=logits.astype(np.float32))
            f.attrs["class_names"] = json.dumps(list(class_names))
        f.attrs["inference_id"] = inference_id
        f.attrs["note"] = "Synthetic test fixture; not a model output."
        f.attrs["schema_version"] = ATTENTION_SCHEMA_VERSION if contribution is not None else "1.0"
        f.attrs["pipeline_version"] = INFERENCE_PIPELINE_VERSION


def _write_inference(
    manifest: PatchManifest,
    *,
    slide_version: str,
    processed_dir: Path,
    models_dir: Path,
    model_id: str,
    class_names: tuple[str, ...],
    task_id: str,
    peak_cell: tuple[int, int] | None,
    with_class_contribution: bool,
    calibrated: bool,
    card: Literal["valid", "missing", "invalid"],
    write_attention: bool,
    seed: int,
    architecture: Literal["abmil", "context_mil"] = "abmil",
) -> SyntheticInferenceFixture:
    if card not in _CARD_MODES:
        raise ValueError(f"card must be one of {_CARD_MODES}, got {card!r}.")
    if len(class_names) < 2 or len(set(class_names)) != len(class_names):
        raise ValueError("class_names needs at least two distinct names.")
    grid = grid_from_manifest(manifest)
    contract, weights_sha256 = _write_model_dir(
        models_dir, manifest, model_id=model_id, class_names=class_names, task_id=task_id, calibrated=calibrated, card=card,
        architecture=architecture,
    )

    feature_id = "feat_" + hashlib.sha256(f"synthetic|{manifest.fingerprint}|{seed}".encode()).hexdigest()[:16]
    inference_id = compute_inference_id(bag_feature_key([feature_id]), model_id, weights_sha256)

    rng = np.random.default_rng(seed)
    attention = _gaussian_attention(manifest, grid, peak_cell)
    stored = attention.astype(np.float32)
    logits = _logits(len(class_names))
    contribution = _class_contribution(attention, logits, rng) if with_class_contribution else None
    probabilities = _softmax(logits)
    predicted_index = int(np.argmax(probabilities))
    # The M1-shaped variant reports its real single-encoder entry (shape only, never loaded).
    spec = get_encoder_spec(
        contract.encoders[0]["encoder_id"] if architecture == "context_mil" else DEFAULT_ENCODER_ID
    )
    n = int(attention.shape[0])

    result: dict[str, Any] = {
        "inference_id": inference_id,
        "status": "completed",
        "slide_id": manifest.slide_id,
        "slide_version": slide_version,
        "extraction_id": manifest.extraction_id,
        "task_id": task_id,
        "task_name": contract.task.get("task_name"),
        "model_id": model_id,
        "model_version": contract.model_version,
        "model_architecture": contract.architecture,
        "model_provenance": contract.provenance,
        "encoder_id": spec.encoder_id,
        "encoder_version": spec.encoder_version,
        "encoder_category": spec.category,
        "feature_cache_id": feature_id,
        "feature_cache_hit": False,
        "encoder_ids": [spec.encoder_id],
        "feature_cache_ids": [feature_id],
        "feature_cache_hits": [False],
        "bag_feature_key": feature_id,
        "model_fusion": None,
        "class_names": list(class_names),
        "predicted_class": class_names[predicted_index],
        "predicted_index": predicted_index,
        "class_probabilities": {name: float(probabilities[i]) for i, name in enumerate(class_names)},
        "calibration": None,
        "calibrated_class_probabilities": None,
        "class_logits": {name: float(logits[i]) for i, name in enumerate(class_names)} if with_class_contribution else None,
        "has_class_contribution": with_class_contribution,
        "class_contribution_residual_max": (
            float(np.max(np.abs(contribution.astype(np.float32).astype(np.float64).sum(axis=0) - logits)))
            if contribution is not None
            else None
        ),
        "attention_schema_version": ATTENTION_SCHEMA_VERSION if with_class_contribution else "1.0",
        "patch_count": n,
        "attention_available": write_attention,
        "device": {"type": "cpu", "name": "synthetic fixture"},
        "runtime": {"total_seconds": 0.0, "mil_inference_seconds": 0.0, "feature_extraction": None},
        "pipeline_version": INFERENCE_PIPELINE_VERSION,
        "disclaimer": _disclaimer(),
        "created_at": SYNTHETIC_CREATED_AT,
    }
    if calibrated:
        calibrated_probabilities = _softmax(logits / CALIBRATION_TEMPERATURE)
        result["calibration"] = {"method": "temperature", "temperature": CALIBRATION_TEMPERATURE, "source": "checkpoint"}
        result["calibrated_class_probabilities"] = {
            name: float(calibrated_probabilities[i]) for i, name in enumerate(class_names)
        }

    final = inference_dir(Path(processed_dir), manifest.slide_id, inference_id)
    final.parent.mkdir(parents=True, exist_ok=True)
    tmp = final.parent / f".{inference_id}.tmp-{uuid.uuid4().hex[:8]}"
    tmp.mkdir()
    try:
        if write_attention:
            _write_attention_h5(
                tmp / INFERENCE_ATTENTION,
                manifest,
                attention,
                inference_id=inference_id,
                class_names=class_names,
                logits=logits,
                contribution=contribution,
            )
        (tmp / INFERENCE_RESULT).write_text(json.dumps(result, indent=2), encoding="utf-8")
        atomic_publish_dir(tmp, final)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise

    return SyntheticInferenceFixture(
        slide_id=manifest.slide_id,
        extraction_id=manifest.extraction_id,
        model_id=model_id,
        inference_id=inference_id,
        patch_count=n,
        # float32 is what the file stores and every reader sees; ties resolve to the lower index (argmax/argmin).
        peak_patch_index=int(np.argmax(stored)),
        low_patch_index=int(np.argmin(stored)),
        grid=grid,
    )


def write_synthetic_inference(
    *,
    slide_path: Path,
    data_dir: Path,
    processed_dir: Path,
    models_dir: Path,
    output_size: int = 128,
    stride: int | None = None,
    model_id: str = "synthetic_fixture_abmil",
    class_names: tuple[str, ...] = ("LUAD", "LUSC"),
    task_id: str = "synthetic_fixture_task",
    peak_cell: tuple[int, int] | None = None,
    with_class_contribution: bool = True,
    calibrated: bool = False,
    card: Literal["valid", "missing", "invalid"] = "valid",
    write_attention: bool = True,
    seed: int = 1337,
    architecture: Literal["abmil", "context_mil"] = "abmil",
) -> SyntheticInferenceFixture:
    """Write a manifest, a synthetic model and a completed inference for ``slide_path`` (D-50).

    ``peak_cell`` is the (col, row) grid cell of the Gaussian attention peak (default: the grid centre).
    ``with_class_contribution`` adds the schema 1.1 ``class_contribution``/``logits``; ``calibrated`` adds the
    Phase 7 calibration fields; ``card`` is ``valid`` (SYNTHETIC-TESTED), ``missing`` (no model_card.json) or
    ``invalid`` (fails ``validate_model_card``); ``write_attention=False`` writes no ``attention.h5``;
    ``architecture="context_mil"`` writes the M1-shaped format-1.2 variant (20D-D5).
    """
    manifest = write_synthetic_manifest(
        slide_path=slide_path, data_dir=data_dir, processed_dir=processed_dir, output_size=output_size, stride=stride
    )
    return _write_inference(
        manifest,
        slide_version=slide_file_version(slide_path),
        processed_dir=processed_dir,
        models_dir=models_dir,
        model_id=model_id,
        class_names=tuple(class_names),
        task_id=task_id,
        peak_cell=peak_cell,
        with_class_contribution=with_class_contribution,
        calibrated=calibrated,
        card=card,
        write_attention=write_attention,
        seed=seed,
        architecture=architecture,
    )


def write_synthetic_inference_for_manifest(
    manifest_dir: Path,
    *,
    processed_dir: Path,
    models_dir: Path,
    model_id: str = "synthetic_fixture_abmil",
    class_names: tuple[str, ...] = ("LUAD", "LUSC"),
    task_id: str = "synthetic_fixture_task",
    peak_cell: tuple[int, int] | None = None,
    with_class_contribution: bool = True,
    calibrated: bool = False,
    card: Literal["valid", "missing", "invalid"] = "valid",
    write_attention: bool = True,
    seed: int = 1337,
    architecture: Literal["abmil", "context_mil"] = "abmil",
) -> SyntheticInferenceFixture:
    """Like :func:`write_synthetic_inference` for an EXISTING manifest (e.g. a benchmark slide's).

    The manifest directory is copied under ``processed_dir/<slide_id>/<extraction_id>`` (the original is never
    touched) and only the model, ``result.json`` and ``attention.h5`` are written; ``slide_version`` comes from
    the manifest metadata, so no slide file is needed.
    """
    manifest = load_patch_manifest(Path(manifest_dir))
    target = Path(processed_dir) / manifest.slide_id / manifest.extraction_id
    if target.resolve() != Path(manifest_dir).resolve():
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(manifest_dir, target)
        manifest = load_patch_manifest(target)
    return _write_inference(
        manifest,
        slide_version=manifest.slide_version,
        processed_dir=processed_dir,
        models_dir=models_dir,
        model_id=model_id,
        class_names=tuple(class_names),
        task_id=task_id,
        peak_cell=peak_cell,
        with_class_contribution=with_class_contribution,
        calibrated=calibrated,
        card=card,
        write_attention=write_attention,
        seed=seed,
        architecture=architecture,
    )


__all__ = [
    "ATTENTION_FLOOR",
    "CALIBRATION_TEMPERATURE",
    "PEAK_SIGMA_CELLS",
    "SYNTHETIC_CREATED_AT",
    "SYNTHETIC_PROVENANCE",
    "SyntheticInferenceFixture",
    "write_synthetic_inference",
    "write_synthetic_inference_for_manifest",
    "write_synthetic_manifest",
]
