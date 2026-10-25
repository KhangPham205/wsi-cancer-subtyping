"""Phase 10 real verification: the registered V0 renders aligned through every explainability route (D-55).

What this test establishes is **alignment and plumbing verification on an in-sample development slide**, not model
performance. The slide it uses is a development-split slide (patient split ``train`` or ``val`` in the label CSV)
that the registered V0 was fitted on, so its prediction and attention say nothing about how the model generalises
(research F7). The test therefore asserts nothing about the true class or the quality of the attention. It checks that:

* the summary grid and the per-cell indices agree with the persisted patch manifest row for row,
* the heatmap PNG paints the top-1 cell with the top of the viridis table,
* the patch thumbnail equals ``read_patch -> LANCZOS 128 -> JPEG q85`` computed independently from the raw slide,
* the screening payload carries the card's honesty level, the held-out wording and the safety-text scope text, and
* no JSON body that the routes return leaks an identifier (``scan_public_payload``).

Split rule (D-55): a completed V0 inference qualifies only when its slide's patient split, looked up in memory from the
label CSV, is ``train`` or ``val``. An inference on a test-split slide is never used; when only such inferences exist
the test skips with a named reason. The label CSV is never printed and no identifier appears in an assertion message.

R-40: the test never writes into the real ``data/processed`` or ``data/models``. The manifest, inference and V0 model
directories are COPIED into ``tmp_path``; the real raw slide directory is read-only; ``jobs_dir``, the encoders
directory and every other writable directory live in ``tmp_path`` and ``ai_worker_enabled`` is False. Real locations
come from ``data_root()`` because the autouse fixture points every ``WSI_*`` variable at tmp.
"""

from __future__ import annotations

import csv
import io
import json
import shutil
from pathlib import Path
from typing import Any

import numpy as np
import openslide
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from wsi_ai.generation.safety_texts import load_safety_texts
from wsi_ai.imaging.patch_extraction import read_patch
from wsi_ai.imaging.patch_manifest import load_patch_manifest
from wsi_ai.models.checkpoint import PROVENANCE_TRAINED
from wsi_ai.models.model_card import HELD_OUT_NOT_EVALUATED, MODEL_CARD_FILE
from wsi_ai.privacy import scan_public_payload
from wsi_ai.runtime.paths import data_root
from wsi_ai.visualization import VIRIDIS_RGB
from wsi_ai.visualization.heatmap import cell_indices, grid_from_manifest, load_inference_attention

from app.core.config import Settings
from app.main import create_app
from tests.test_phase7_real_tcga import expected_held_out_status, real_test_lock_access_count
from tests.settings_factory import assistant_tmp_kwargs

V0_MODEL_ID = "tcga_nsclc_v0_abmil_resnet50trunc_v1"
V4_MODEL_ID = "tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1"
TASK_ID = "tcga_nsclc_luad_lusc"
DEVELOPMENT_SPLITS = frozenset({"train", "val"})
TOP_CELLS = 8
JPEG_MAE_BOUND = 3.0


def _real_locations() -> dict[str, Path]:
    root = data_root()
    return {
        "registered V0 dir": root / "models" / "checkpoints" / V0_MODEL_ID,
        "label CSV": root / "raw" / "tcga_nsclc" / "labels" / "tcga_nsclc_luad_lusc_v1.csv",
        "processed dir": root / "processed",
        "real raw data dir": root / "raw",
    }


def _missing_prerequisite() -> str | None:
    """Reason naming the first missing prerequisite, or ``None`` when the real run can start."""
    locations = _real_locations()
    v0 = locations["registered V0 dir"]
    if not ((v0 / "checkpoint.json").is_file() and (v0 / MODEL_CARD_FILE).is_file()):
        return f"no registered V0 model (checkpoint.json and {MODEL_CARD_FILE} in {V0_MODEL_ID}); run 07-22 first"
    for name in ("label CSV", "processed dir", "real raw data dir"):
        if not locations[name].exists():
            return f"missing {name}"
    return None


_MISSING = _missing_prerequisite()
pytestmark = pytest.mark.skipif(_MISSING is not None, reason=f"Phase 10 real V0 prerequisite: {_MISSING}")


def _slide_splits() -> dict[str, str]:
    """``{slide_id: split}`` from the label CSV, in memory only (R-27); the CSV is never echoed."""
    with _real_locations()["label CSV"].open(encoding="utf-8", newline="") as handle:
        return {row["slide_id"]: row["split"] for row in csv.DictReader(handle)}


def _pick_dev_inference() -> tuple[str, str, str]:
    """``(slide_id, inference_id, extraction_id)`` of a completed real V0 inference on a development-split slide.

    Test-split inferences are never returned. When none qualifies the test skips, naming the reason and never an id.
    """
    processed = _real_locations()["processed dir"]
    splits = _slide_splits()
    seen_v0 = 0
    seen_test_split = 0
    for result_path in sorted(processed.glob("slide_*/inference/inf_*/result.json")):
        try:
            result = json.loads(result_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if result.get("model_id") != V0_MODEL_ID or result.get("status") != "completed":
            continue
        if result.get("model_provenance") != PROVENANCE_TRAINED:
            continue
        if not (result_path.parent / "attention.h5").is_file():
            continue
        seen_v0 += 1
        slide_id = str(result.get("slide_id"))
        split = splits.get(slide_id)
        if split is None:
            continue
        if split not in DEVELOPMENT_SPLITS:
            seen_test_split += 1
            continue
        extraction_id = str(result.get("extraction_id"))
        if (processed / slide_id / extraction_id / "patch_manifest.json").is_file():
            return slide_id, str(result["inference_id"]), extraction_id
    if seen_v0 == 0:
        pytest.skip("no completed real V0 inference with attention in the processed directory")
    if seen_test_split:
        pytest.skip("the only completed real V0 inferences are on test-split slides, which are never used (D-55)")
    pytest.skip("no completed real V0 inference on a development-split slide has its patch manifest")


def _expected_patch(raw_slide: Path, processed: Path, slide_id: str, extraction_id: str, index: int, size: int) -> np.ndarray:
    """The patch as the documented pipeline produces it: read_patch -> LANCZOS -> JPEG q85 -> decode (D-16)."""
    manifest = load_patch_manifest(processed / slide_id / extraction_id)
    osr = openslide.OpenSlide(str(raw_slide))
    try:
        image = read_patch(osr, manifest.patch_record(index), manifest.read_config())
    finally:
        osr.close()
    if image.width > size or image.height > size:
        image = image.resize((size, size), Image.LANCZOS)
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="JPEG", quality=85)
    return np.asarray(Image.open(io.BytesIO(buffer.getvalue())).convert("RGB"), dtype=np.int16)


def _assert_held_out_text_follows_lock(text: str, access_count: int) -> None:
    """The real V0 card's held-out wording follows the real lock (read only, plans 16-01 and 16-23, RESEARCH C15).

    At 0 accesses the card must say exactly ``HELD_OUT_NOT_EVALUATED``. From the first counted access it must be the
    evaluated wording: the D-01 label with the same access count, and never the "not yet evaluated" line.
    """
    if expected_held_out_status(access_count) == "not_yet_evaluated":
        assert text == HELD_OUT_NOT_EVALUATED
        return
    assert text != HELD_OUT_NOT_EVALUATED
    assert text.startswith("Held-out test (site-disjoint;"), text
    assert f"test accessed {access_count} time(s)" in text, text
    assert "ROC-AUC" in text, text


def _assert_public(name: str, payload: object, url_fields: tuple[str, ...] = ()) -> None:
    findings = scan_public_payload(payload, url_fields=url_fields)
    # A finding here is a redaction defect: report its kind and JSON pointer only, never the value.
    assert not findings, f"{name}: identifier leak kinds {sorted({f.kind for f in findings})} at {[f.pointer for f in findings]}"


def test_real_v0_dev_slide_renders_aligned_through_every_backend_route(tmp_path: Path) -> None:
    """Alignment and plumbing verification on an in-sample development slide; it says nothing about performance."""
    locations = _real_locations()
    real_processed = locations["processed dir"]
    slide_id, inference_id, extraction_id = _pick_dev_inference()
    real_inference_dirs_before = sorted(p.name for p in (real_processed / slide_id / "inference").iterdir())

    # Everything the app writes goes to tmp: copies of the persisted artifacts, never the real directories.
    processed = tmp_path / "processed"
    shutil.copytree(real_processed / slide_id / extraction_id, processed / slide_id / extraction_id)
    shutil.copytree(
        real_processed / slide_id / "inference" / inference_id, processed / slide_id / "inference" / inference_id
    )
    models = tmp_path / "models"
    shutil.copytree(locations["registered V0 dir"], models / V0_MODEL_ID)
    v4_dir = data_root() / "models" / "checkpoints" / V4_MODEL_ID
    has_v4 = (v4_dir / "checkpoint.json").is_file() and (v4_dir / MODEL_CARD_FILE).is_file()
    if has_v4:
        shutil.copytree(v4_dir, models / V4_MODEL_ID)
    encoders = tmp_path / "encoders"
    encoders.mkdir()
    jobs = tmp_path / "jobs"

    settings = Settings(
        data_dir=locations["real raw data dir"],  # read-only: slides are only opened
        processed_dir=processed,
        models_dir=models,
        encoder_weights_dir=encoders,
        jobs_dir=jobs,
        ai_worker_enabled=False,
        max_open_slides=2,
        openslide_cache_bytes=0,
        **assistant_tmp_kwargs(tmp_path),
    )
    base = f"/api/inference/{inference_id}"
    with TestClient(create_app(settings)) as client:
        raw_slide = Path(client.app.state.registry.resolve(slide_id).abs_path)

        # ---- summary: the grid and the top-8 equal the persisted manifest (D-55)
        summary_resp = client.get(f"{base}/attention/summary?k={TOP_CELLS}&bottom=4")
        assert summary_resp.status_code == 200, summary_resp.text
        summary = summary_resp.json()
        cells_resp = client.get(f"{base}/attention/cells")
        assert cells_resp.status_code == 200, cells_resp.text
        cells = cells_resp.json()

        manifest = load_patch_manifest(processed / slide_id / extraction_id)
        grid = grid_from_manifest(manifest)
        att = load_inference_attention(processed, slide_id, inference_id)
        assert summary["grid"] == grid.to_dict()
        assert summary["patch_count"] == manifest.patch_count == att.attention.shape[0] == cells["n"]
        assert summary["synthetic"] is False
        assert summary["has_class_contribution"] is False  # V0 predates the contribution output (pipeline 1.0.0)

        top = summary["top_k"]
        assert len(top) == TOP_CELLS
        assert top[0]["rank"] == 1
        for entry in top:
            index = entry["patch_index"]
            assert entry["x_level0"] == int(manifest.x_level0[index])
            assert entry["y_level0"] == int(manifest.y_level0[index])
            assert entry["patch_id"] == manifest.patch_ids[index]
            cell = cells["cell"][index]
            row, col = divmod(cell, grid.cols)
            assert entry["x_level0"] == grid.origin_x + col * grid.cell_w
            assert entry["y_level0"] == grid.origin_y + row * grid.cell_h

        # ---- PNG: the top-1 cell carries VIRIDIS_RGB[255] (default rank normalisation)
        png_resp = client.get(f"{base}/heatmap.png")
        assert png_resp.status_code == 200, png_resp.text
        assert png_resp.headers["content-type"] == "image/png"
        rgba = np.asarray(Image.open(io.BytesIO(png_resp.content)))
        assert rgba.shape == (grid.rows, grid.cols, 4)
        top_cell = cell_indices(grid, att.x_level0, att.y_level0)[top[0]["patch_index"]]
        top_row, top_col = divmod(int(top_cell), grid.cols)
        assert rgba[top_row, top_col, 3] == 255
        assert tuple(int(c) for c in rgba[top_row, top_col, :3]) == tuple(int(c) for c in VIRIDIS_RGB[255])

        # a contribution layer is honestly unavailable on this result
        no_contribution = client.get(f"{base}/heatmap.png?layer=contribution:LUAD")
        assert no_contribution.status_code == 409
        assert no_contribution.json()["error"]["detail"] == "no_class_contribution"

        # ---- patch thumbnail equals the independently computed read_patch -> LANCZOS 128 -> JPEG q85
        for entry in top[:2]:
            index = entry["patch_index"]
            patch_resp = client.get(f"{base}/patches/{index}/image")
            assert patch_resp.status_code == 200, patch_resp.text
            assert patch_resp.headers["content-type"] == "image/jpeg"
            decoded = np.asarray(Image.open(io.BytesIO(patch_resp.content)).convert("RGB"), dtype=np.int16)
            expected = _expected_patch(raw_slide, processed, slide_id, extraction_id, index, 128)
            assert decoded.shape == expected.shape == (128, 128, 3)
            mae = float(np.abs(decoded - expected).mean())
            assert mae < JPEG_MAE_BOUND, f"patch thumbnail mean absolute difference {mae:.2f} not below {JPEG_MAE_BOUND}"

        # ---- overview: both variants decode as JPEG at the same size
        original = client.get(f"{base}/overview.jpg?variant=original&max_size=512")
        overlaid = client.get(f"{base}/overview.jpg?variant=heatmap&max_size=512")
        assert original.status_code == overlaid.status_code == 200
        assert Image.open(io.BytesIO(original.content)).size == Image.open(io.BytesIO(overlaid.content)).size

        # ---- screening: honesty, held-out wording and scope text (D-55, D-23)
        screening_resp = client.get(f"{base}/screening?lang=en")
        assert screening_resp.status_code == 200, screening_resp.text
        screening = screening_resp.json()
        assert screening["honesty_level"] == "TRAINED-ON-REAL"
        assert screening["synthetic"] is False
        assert screening["model_id"] == V0_MODEL_ID
        assert screening["model_card"]["available"] is True
        lock_access_count = real_test_lock_access_count()  # read only: never creates or acquires the lock
        _assert_held_out_text_follows_lock(screening["model_card"]["summary"]["held_out_test_text"], lock_access_count)
        assert screening["heatmap"]["available"] is True
        assert screening["heatmap"]["patch_count"] == manifest.patch_count
        prediction = screening["prediction"]
        texts = load_safety_texts("v0")
        text_key = screening["scope_source"].removeprefix("safety_texts:")
        class_list = " and ".join(prediction["class_display_names"][name] for name in prediction["class_names"])
        assert screening["scope_text"] == texts.get(text_key, "en", class_list=class_list)

        # ---- the real registered V0 card projects with 200 through the card route (10-21 contract binding)
        card_resp = client.get(f"/api/models/{V0_MODEL_ID}/card")
        assert card_resp.status_code == 200, card_resp.text
        card = card_resp.json()
        assert card["model_id"] == V0_MODEL_ID
        assert card["honesty_level"] == "TRAINED-ON-REAL"
        assert card["metrics"]["held_out_test"]["status"] == expected_held_out_status(lock_access_count)
        _assert_held_out_text_follows_lock(card["metrics"]["held_out_test"]["text"], lock_access_count)

        v4_status: int | None = None
        v4_body: Any = None
        if has_v4:
            v4_resp = client.get(f"/api/models/{V4_MODEL_ID}/card")
            v4_status, v4_body = v4_resp.status_code, v4_resp.json()
            assert v4_status == 200, f"the deployed V4 card does not project: HTTP {v4_status}"

        about = client.get("/api/about/data")
        assert about.status_code == 200

        # ---- every JSON body is free of identifiers (R-28)
        _assert_public("attention summary", summary)
        _assert_public("attention cells", cells)
        _assert_public("screening", screening)
        _assert_public("V0 model card view", card)
        _assert_public("about data", about.json(), url_fields=("acknowledgement", "gdc_citation"))
        if v4_body is not None:
            _assert_public("V4 model card view", v4_body)

    # R-40: the real processed directory gained no inference directory; everything was served from tmp.
    real_inference_dirs_after = sorted(p.name for p in (real_processed / slide_id / "inference").iterdir())
    assert real_inference_dirs_after == real_inference_dirs_before
