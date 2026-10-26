"""The synthetic generation world of the Phase 17 ``select-m1`` and ``generate`` CLI tests (17-22; D-02, D-50, D-53).

:func:`build_gen_world` builds on :func:`~wsi_ai.evaluation.testing.rag_world.build_rag_world` and adds what the M1
selection and the generation campaign read, all under the world's tmp root:

* a label CSV in the real cohort layout (``slide_id, patient_id, class_label, split`` with split values ``train``, ``val``
  and ``test``, F-08), replacing the RAG world's smaller CSV, with five development slides and two test slides;
* a tmp model registry (``<root>/models/<model_id>/checkpoint.json``) with two models: ``gen_world_synthetic_model``
  (provenance ``synthetic_test_fixture``) and ``gen_world_trained_model``. The second carries the provenance string
  ``trained_on_labeled_data`` so the trained path of ``select-m1`` can be tested, **but it is test data**: nothing was
  trained, its weights file says so, and its numbers carry no meaning;
* completed ``result.json`` files (``<root>/processed/<slide>/inference/<inf_id>/``) of both models on every slide of the CSV.
  The trained-provenance model also has one stale result (pipeline ``1.0.0``) whose confidence would win the LUAD ``high``
  bucket if it were not filtered, and a result on a test slide whose confidence beats every development one;
* :meth:`GenWorld.add_result` to write further results (stale, test-slide, another model) from a test.

The M1 numbers are made up and labelled so: they are a plumbing fixture, never a model output, never vision performance.
FakeProvider wiring lives in the tests (``allow_fake_llm=True`` provider), the world only supplies the data around it.

Test doubles only: production modules must never import this module. Nothing here writes under the project's ``data/``.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from wsi_ai.evaluation.testing.rag_world import RagWorld, build_rag_world

__all__ = [
    "DEV_SPECS",
    "SYNTHETIC_MODEL_ID",
    "TEST_SPECS",
    "TRAINED_MODEL_ID",
    "GenWorld",
    "SlideSpec",
    "build_gen_world",
]

#: The task of every result (it must have Phase 13 text-set entries; the shipped one does).
TASK_ID = "tcga_nsclc_luad_lusc"
SYNTHETIC_MODEL_ID = "gen_world_synthetic_model"
TRAINED_MODEL_ID = "gen_world_trained_model"
_CLASS_NAMES = ("LUAD", "LUSC")
_CREATED_AT = "2026-01-01T00:00:00Z"
_PIPELINE_VERSION_STALE = "1.0.0"


@dataclass(frozen=True)
class SlideSpec:
    """One slide of the world: its CSV row and the made-up prediction both models store for it."""

    slide_id: str
    true_label: str
    split: str
    predicted: str
    confidence: float


#: Development slides (train and val). LUAD predicted: 0.93 and 0.61; LUSC predicted: 0.88, 0.79 (a LUAD slide) and 0.57; the LUAD
#: slide predicted LUSC is the only misprediction, so LUSC has no ``mispredicted`` bucket (nothing is fabricated).
DEV_SPECS: tuple[SlideSpec, ...] = (
    SlideSpec("GEN-DEV-01", "LUAD", "train", "LUAD", 0.93),
    SlideSpec("GEN-DEV-02", "LUAD", "train", "LUAD", 0.61),
    SlideSpec("GEN-DEV-03", "LUSC", "val", "LUSC", 0.88),
    SlideSpec("GEN-DEV-04", "LUSC", "val", "LUSC", 0.57),
    SlideSpec("GEN-DEV-05", "LUAD", "val", "LUSC", 0.79),
)
#: Held-out test slides with confidences above every development one: a selection that read them would choose them.
TEST_SPECS: tuple[SlideSpec, ...] = (
    SlideSpec("GEN-TEST-01", "LUAD", "test", "LUAD", 0.99),
    SlideSpec("GEN-TEST-02", "LUSC", "test", "LUSC", 0.98),
)
#: The stale result of the trained-provenance model (pipeline 1.0.0, not the current one).
STALE_SPEC = SlideSpec("GEN-DEV-06", "LUAD", "train", "LUAD", 0.97)


@dataclass(frozen=True)
class GenWorld:
    """The built world: the RAG world plus the model registry and the result store of the generation tests."""

    world: RagWorld
    models_dir: Path
    processed_dir: Path
    dev_slides: tuple[str, ...]
    test_slides: tuple[str, ...]
    #: ``{(model_id, slide_id): inference_id}`` of every current result written at build time.
    results: dict[tuple[str, str], str]

    def env(self, **overrides: Any) -> dict[str, str]:
        """The subprocess environ of the world (see :meth:`RagWorld.env`)."""
        return self.world.env(**overrides)

    def add_result(
        self,
        slide_id: str,
        *,
        model_id: str = TRAINED_MODEL_ID,
        predicted: str = "LUAD",
        confidence: float = 0.9,
        pipeline_version: str | None = None,
        provenance: str | None = None,
        calibrated: bool = True,
        status: str = "completed",
    ) -> str:
        """Write one more ``result.json`` under the world's processed dir and return its ``inference_id``."""
        return _write_result(
            self.processed_dir,
            slide_id=slide_id,
            model_id=model_id,
            predicted=predicted,
            confidence=confidence,
            pipeline_version=pipeline_version,
            provenance=provenance if provenance is not None else _provenance_of(model_id),
            calibrated=calibrated,
            status=status,
        )


def _provenance_of(model_id: str) -> str:
    from wsi_ai.models.checkpoint import PROVENANCE_SYNTHETIC, PROVENANCE_TRAINED

    return PROVENANCE_TRAINED if model_id == TRAINED_MODEL_ID else PROVENANCE_SYNTHETIC


def _write_label_csv(path: Path, specs: tuple[SlideSpec, ...]) -> None:
    """The cohort layout: ``class_label`` and the split values ``train``, ``val`` and ``test`` (F-08)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["slide_id,patient_id,class_label,split"]
    for index, spec in enumerate(specs):
        lines.append(f"{spec.slide_id},GENP{index:03d},{spec.true_label},{spec.split}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _inference_id(slide_id: str, model_id: str, pipeline_version: str, confidence: float) -> str:
    raw = f"{slide_id}|{model_id}|{pipeline_version}|{confidence!r}"
    return "inf_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _write_result(
    processed_dir: Path,
    *,
    slide_id: str,
    model_id: str,
    predicted: str,
    confidence: float,
    pipeline_version: str | None,
    provenance: str,
    calibrated: bool,
    status: str,
) -> str:
    """Write ``<processed>/<slide>/inference/<inf_id>/result.json`` with the fields Phase 13 and select-m1 read."""
    from wsi_ai.inference.results import (
        INFERENCE_PIPELINE_VERSION,
        INFERENCE_RESULT,
        inference_dir,
    )

    version = pipeline_version if pipeline_version is not None else INFERENCE_PIPELINE_VERSION
    other = next(name for name in _CLASS_NAMES if name != predicted)
    probabilities = {predicted: round(confidence, 6), other: round(1.0 - confidence, 6)}
    inference_id = _inference_id(slide_id, model_id, version, confidence)
    result: dict[str, Any] = {
        "inference_id": inference_id,
        "status": status,
        "slide_id": slide_id,
        "task_id": TASK_ID,
        "model_id": model_id,
        "model_provenance": provenance,
        "encoder_ids": ["resnet50_trunc_imagenet"],
        "class_names": list(_CLASS_NAMES),
        "predicted_class": predicted,
        "class_probabilities": probabilities,
        "calibrated_class_probabilities": dict(probabilities) if calibrated else None,
        "pipeline_version": version,
        "created_at": _CREATED_AT,
        "test_data_note": "gen_world fixture: made-up numbers, not a model output",
    }
    target = inference_dir(processed_dir, slide_id, inference_id)
    target.mkdir(parents=True, exist_ok=True)
    (target / INFERENCE_RESULT).write_text(json.dumps(result, indent=2, sort_keys=True), encoding="utf-8")
    return inference_id


def _write_model(models_dir: Path, model_id: str, provenance: str) -> None:
    """Register ``models_dir/model_id`` with a valid checkpoint contract and a dummy weights file (never loaded)."""
    from wsi_ai.features.encoder_specs import DEFAULT_ENCODER_ID, get_encoder_spec
    from wsi_ai.models.checkpoint import (
        CHECKPOINT_JSON,
        WEIGHTS_FILE,
        CheckpointContract,
        CheckpointError,
    )

    spec = get_encoder_spec(DEFAULT_ENCODER_ID)
    note = "TEST DATA (gen_world): no training happened, the weights file is a placeholder"
    weights = f"{note}; model {model_id}\n".encode()
    contract = CheckpointContract(
        model_id=model_id,
        model_version="0.0.1",
        architecture="abmil",
        model_config={
            "in_dim": spec.embedding_dim,
            "num_classes": len(_CLASS_NAMES),
            "hidden_dim": 16,
            "attention_dim": 8,
            "dropout": 0.25,
            "gated": True,
        },
        task={
            "task_id": TASK_ID,
            "task_name": "Generation world task",
            "label_mapping": {name: index for index, name in enumerate(_CLASS_NAMES)},
            "num_classes": len(_CLASS_NAMES),
            "prediction_unit": "slide",
        },
        embedding_dim=spec.embedding_dim,
        encoder={
            "encoder_id": spec.encoder_id,
            "encoder_version": spec.encoder_version,
            "encoder_weights_sha256": "a" * 64,
            "preprocessing_fingerprint": spec.preprocessing.fingerprint(),
        },
        patch_extraction={
            "resolution_mode": "native_level",
            "output_width": 128,
            "output_height": 128,
            "target_mpp_x": None,
            "target_mpp_y": None,
            "native_level": 0,
        },
        feature_algorithm={"name": "frozen_encoder_patch_features", "version": "1.0.0"},
        training={"note": note},
        software={"python": "test", "torch": None, "numpy": "test", "wsi_ai": "test"},
        provenance=provenance,
        weights_file=WEIGHTS_FILE,
        weights_sha256=hashlib.sha256(weights).hexdigest(),
        created_at=_CREATED_AT,
        format_version="1.1",
    )
    errors = contract.validate()
    if errors:
        raise CheckpointError("the gen_world contract is invalid: " + "; ".join(errors))
    directory = models_dir / model_id
    directory.mkdir(parents=True, exist_ok=True)
    (directory / WEIGHTS_FILE).write_bytes(weights)
    (directory / CHECKPOINT_JSON).write_text(json.dumps(contract.to_dict(), indent=2, sort_keys=True), encoding="utf-8")


def build_gen_world(tmp: Path | str) -> GenWorld:
    """Build the generation world under *tmp* (see the module docstring); the RAG world's own refusals apply."""
    from wsi_ai.models.checkpoint import PROVENANCE_SYNTHETIC, PROVENANCE_TRAINED

    world = build_rag_world(tmp)
    specs = (*DEV_SPECS, STALE_SPEC, *TEST_SPECS)
    _write_label_csv(world.label_csv, specs)
    models_dir = Path(world.environ["WSI_MODELS_DIR"])
    processed_dir = Path(world.environ["WSI_PROCESSED_DIR"])
    for directory in (models_dir, processed_dir):
        if not str(os.path.abspath(directory)).startswith(str(world.root)):
            raise AssertionError("the generation world must stay under its tmp root")
    _write_model(models_dir, SYNTHETIC_MODEL_ID, PROVENANCE_SYNTHETIC)
    _write_model(models_dir, TRAINED_MODEL_ID, PROVENANCE_TRAINED)

    results: dict[tuple[str, str], str] = {}
    for spec in (*DEV_SPECS, *TEST_SPECS):
        for model_id in (SYNTHETIC_MODEL_ID, TRAINED_MODEL_ID):
            results[(model_id, spec.slide_id)] = _write_result(
                processed_dir,
                slide_id=spec.slide_id,
                model_id=model_id,
                predicted=spec.predicted,
                confidence=spec.confidence,
                pipeline_version=None,
                provenance=_provenance_of(model_id),
                calibrated=True,
                status="completed",
            )
    # The stale result: the trained-provenance model on a development slide, pipeline 1.0.0, a confidence above every current one.
    _write_result(
        processed_dir,
        slide_id=STALE_SPEC.slide_id,
        model_id=TRAINED_MODEL_ID,
        predicted=STALE_SPEC.predicted,
        confidence=STALE_SPEC.confidence,
        pipeline_version=_PIPELINE_VERSION_STALE,
        provenance=PROVENANCE_TRAINED,
        calibrated=True,
        status="completed",
    )
    return GenWorld(
        world=world,
        models_dir=models_dir,
        processed_dir=processed_dir,
        dev_slides=tuple(spec.slide_id for spec in (*DEV_SPECS, STALE_SPEC)),
        test_slides=tuple(spec.slide_id for spec in TEST_SPECS),
        results=results,
    )
