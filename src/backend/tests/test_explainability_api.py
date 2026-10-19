"""Explainability routes: attention summary, heatmap PNG and per-cell values (Phase 10, plan 10-17, D-08..D-14).

Every test seeds a synthetic inference with ``write_synthetic_inference`` into an isolated ``tmp_path`` (the shared
``settings`` fixture puts every data directory there), so nothing touches the real ``data/`` tree. The numbers are
alignment and plumbing checks on a synthetic fixture, never model performance.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from wsi_ai.imaging.patch_manifest import load_patch_manifest
from wsi_ai.inference.synthetic_fixture import SyntheticInferenceFixture, write_synthetic_inference
from wsi_ai.visualization.heatmap import descending_rank, load_inference_attention

from app.core.config import Settings
from app.main import create_app


@contextmanager
def seeded_client(
    settings: Settings,
    wsi_path: Path,
    *,
    allow_synthetic: bool = True,
    **fixture_kwargs: Any,
) -> Iterator[tuple[TestClient, SyntheticInferenceFixture, Settings]]:
    """Seed one synthetic inference for ``wsi_path`` and serve it from an app built on isolated settings."""
    effective = settings.model_copy(update={"allow_synthetic_models": allow_synthetic})
    fixture = write_synthetic_inference(
        slide_path=wsi_path,
        data_dir=effective.resolved_data_dir,
        processed_dir=effective.resolved_processed_dir,
        models_dir=effective.resolved_models_dir,
        **fixture_kwargs,
    )
    with TestClient(create_app(effective)) as client:
        yield client, fixture, effective


def _summary_url(inference_id: str, **params: Any) -> str:
    query = "&".join(f"{key}={value}" for key, value in params.items())
    return f"/api/inference/{inference_id}/attention/summary" + (f"?{query}" if query else "")


# --------------------------------------------------------------------------- tracer
def test_summary_grid_topk_bottomk(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path) as (client, fixture, effective):
        response = client.get(_summary_url(fixture.inference_id, k=8, bottom=4))
        assert response.status_code == 200, response.text
        body = response.json()
        manifest = load_patch_manifest(effective.resolved_processed_dir / fixture.slide_id / fixture.extraction_id)
        attention = load_inference_attention(
            effective.resolved_processed_dir, fixture.slide_id, fixture.inference_id
        ).attention

    assert response.headers["content-type"] == "application/json"
    assert response.headers["cache-control"] == "private, no-cache"
    assert response.headers["etag"].startswith('"hm1-')
    assert body["schema_version"] == "attention-summary/1"
    assert body["inference_id"] == fixture.inference_id
    assert body["slide_id"] == fixture.slide_id
    assert body["patch_count"] == fixture.patch_count == body["stats"]["n"]
    assert body["grid"] == fixture.grid.to_dict()
    assert body["layers"] == ["attention", "contribution:LUAD", "contribution:LUSC"]
    assert body["has_class_contribution"] is True
    assert body["renderer_version"] == "heatmap-1.0.0"
    assert body["synthetic"] is True
    assert set(body["contribution_top"]) == {"LUAD", "LUSC"}
    assert all(len(entries) == 4 for entries in body["contribution_top"].values())

    top, bottom = body["top_k"], body["bottom_k"]
    assert len(top) == 8 and len(bottom) == 4
    assert top[0]["patch_index"] == fixture.peak_patch_index
    assert top[0]["rank"] == 1
    assert bottom[0]["patch_index"] == fixture.low_patch_index
    expected_rank = descending_rank(attention)
    for entry in top + bottom:
        assert entry["rank"] == expected_rank[entry["patch_index"]]
    assert [entry["attention"] for entry in bottom] == sorted(entry["attention"] for entry in bottom)
    for entry in top + bottom + body["contribution_top"]["LUAD"]:
        assert entry["patch_id"] == manifest.patch_ids[entry["patch_index"]]
        assert entry["rank_pct"] == pytest.approx(100 * entry["rank"] / fixture.patch_count)
    assert [entry["rank"] for entry in top] == sorted(entry["rank"] for entry in top)
    assert body["legend"]["attention"]["norm"] == "rank"
    assert body["legend"]["contribution"]["norm"] == "symmetric_linear"
    assert body["legend"]["contribution"]["cmap"] == "puor"

    text = json.dumps(body)
    for forbidden in (str(settings.resolved_processed_dir), str(settings.resolved_data_dir), str(wsi_path), ".h5"):
        assert forbidden not in text
