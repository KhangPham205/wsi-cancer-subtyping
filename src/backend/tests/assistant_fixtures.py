"""Seed helpers for assistant API tests (14-02 Task 3).

Writes CheckpointContract checkpoints plus ``compute_inference_id``
``result.json`` files under a synthetic TIFF with the Phase 13 fixture task
(``tcga_nsclc_luad_lusc``), and builds isolated fake-component Settings with
the glossary copied into tmp knowledge. Everything resolves under tmp
(R-40); nothing touches the real data trees.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from tests.settings_factory import make_test_settings

#: The Phase 13 fixture task every assistant seed uses (retrieval filters on it).
FIXTURE_TASK_ID = "tcga_nsclc_luad_lusc"
FIXTURE_LABELS = ("LUAD", "LUSC")


def seed_assistant_settings(tmp_path: Path, data_dir: Path, **overrides: Any):
    """Isolated fake-component Settings plus the glossary copy the service needs."""
    from app.core.config import Settings

    params: dict[str, Any] = {
        "ai_worker_enabled": True,
        "allow_synthetic_models": True,
        "allow_fake_llm": True,
        "allow_synthetic_corpus": True,
        "llm_provider": "fake",
        "retriever": "fixture",
        "assistant_query_embedder": "fake",
    }
    params.update(overrides)
    settings: Settings = make_test_settings(tmp_path, data_dir, **params)
    glossary_target = settings.resolved_knowledge_dir / "glossary"
    glossary_target.mkdir(parents=True, exist_ok=True)
    from wsi_ai.runtime.paths import repo_root

    source = repo_root() / "knowledge" / "glossary" / "nsclc_terms.en-vi.yaml"
    target = glossary_target / "nsclc_terms.en-vi.yaml"
    if source.resolve() != target.resolve():
        shutil.copyfile(source, target)
    return settings


def seed_synthetic_inference(
    *, slide_path: Path, data_dir: Path, processed_dir: Path, models_dir: Path,
    task_id: str = FIXTURE_TASK_ID,
):
    """Manifest, synthetic checkpoint and completed inference (synthetic, current)."""
    from wsi_ai.inference.synthetic_fixture import write_synthetic_inference

    return write_synthetic_inference(
        slide_path=slide_path,
        data_dir=data_dir,
        processed_dir=processed_dir,
        models_dir=models_dir,
        class_names=FIXTURE_LABELS,
        task_id=task_id,
    )


def _read_result(processed_dir: Path, slide_id: str, inference_id: str) -> dict[str, Any]:
    from wsi_ai.inference.results import INFERENCE_DIRNAME, INFERENCE_RESULT

    path = processed_dir / slide_id / INFERENCE_DIRNAME / inference_id / INFERENCE_RESULT
    return json.loads(path.read_text(encoding="utf-8"))


def seed_trained_variant(
    *, processed_dir: Path, slide_id: str, inference_id: str, pipeline_version: str,
) -> str:
    """Copy a seeded inference dir to a new id with trained provenance plus a version.

    Returns the new inference id. Used for the R-47 API tests (1.0.0 stale,
    1.1.0 current) and the watermark-exempt synthetic control.
    """
    import hashlib

    from wsi_ai.inference.results import INFERENCE_DIRNAME, INFERENCE_RESULT

    from wsi_ai.models.checkpoint import PROVENANCE_TRAINED

    result = _read_result(processed_dir, slide_id, inference_id)
    result["model_provenance"] = PROVENANCE_TRAINED
    result["pipeline_version"] = pipeline_version
    new_id = "inf_" + hashlib.sha256(
        f"{inference_id}|{pipeline_version}".encode()).hexdigest()[:16]
    result["inference_id"] = new_id
    target = processed_dir / slide_id / INFERENCE_DIRNAME / new_id
    target.mkdir(parents=True, exist_ok=True)
    (target / INFERENCE_RESULT).write_text(json.dumps(result), encoding="utf-8")
    return new_id


def seed_unknown_model_variant(*, processed_dir: Path, slide_id: str, inference_id: str) -> str:
    """Copy a seeded inference dir to a new id with an unregistered model id."""
    import hashlib

    from wsi_ai.inference.results import INFERENCE_DIRNAME, INFERENCE_RESULT

    result = _read_result(processed_dir, slide_id, inference_id)
    result["model_id"] = "model_that_was_never_registered"
    new_id = "inf_" + hashlib.sha256(f"{inference_id}|unknown-model".encode()).hexdigest()[:16]
    result["inference_id"] = new_id
    target = processed_dir / slide_id / INFERENCE_DIRNAME / new_id
    target.mkdir(parents=True, exist_ok=True)
    (target / INFERENCE_RESULT).write_text(json.dumps(result), encoding="utf-8")
    return new_id
