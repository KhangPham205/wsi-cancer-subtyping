"""Explainability routes: attention summary, heatmap PNG and per-cell values (Phase 10, plan 10-17, D-08..D-14).

Every test seeds a synthetic inference with ``write_synthetic_inference`` into an isolated ``tmp_path`` (the shared
``settings`` fixture puts every data directory there), so nothing touches the real ``data/`` tree. The numbers are
alignment and plumbing checks on a synthetic fixture, never model performance.
"""

from __future__ import annotations

import io
import json
import math
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from wsi_ai.imaging.patch_manifest import load_patch_manifest
from wsi_ai.inference.synthetic_fixture import SyntheticInferenceFixture, write_synthetic_inference
from wsi_ai.visualization.heatmap import (
    cell_indices,
    contribution_values01,
    descending_rank,
    encode_png,
    grid_from_manifest,
    layer_values,
    load_inference_attention,
    normalize,
    render_rgba,
    top_pct_mask,
)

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


# --------------------------------------------------------------------------- heatmap.png
def _png_url(inference_id: str, **params: Any) -> str:
    query = "&".join(f"{key}={value}" for key, value in params.items())
    return f"/api/inference/{inference_id}/heatmap.png" + (f"?{query}" if query else "")


def _library_png(
    settings: Settings, fixture: SyntheticInferenceFixture, layer: str, norm: str, top_pct: int
) -> bytes:
    """The PNG the library renders for the stored attention, computed independently of the service."""
    processed = settings.resolved_processed_dir
    att = load_inference_attention(processed, fixture.slide_id, fixture.inference_id)
    manifest = load_patch_manifest(processed / fixture.slide_id / fixture.extraction_id)
    grid = grid_from_manifest(manifest)
    values, kind = layer_values(att, layer)
    if kind == "attention":
        values01, cmap = normalize(values, norm), "viridis"  # type: ignore[arg-type]
    else:
        values01, cmap = contribution_values01(values), "puor"
    mask = top_pct_mask(descending_rank(values), top_pct)
    cells = cell_indices(grid, att.x_level0, att.y_level0)
    return encode_png(render_rgba(grid, cells, values01, mask, cmap))  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("layer", "norm", "top_pct", "expected_norm"),
    [
        ("attention", "rank", 100, "rank"),
        ("attention", "linear", 100, "linear"),
        ("attention", "rank", 20, "rank"),
        ("contribution:LUAD", "rank", 100, "symmetric_linear"),
        ("contribution:LUSC", "linear", 50, "symmetric_linear"),
    ],
)
def test_png_matches_renderer(
    settings: Settings, wsi_path: Path, layer: str, norm: str, top_pct: int, expected_norm: str
) -> None:
    with seeded_client(settings, wsi_path) as (client, fixture, effective):
        response = client.get(_png_url(fixture.inference_id, layer=layer, norm=norm, top_pct=top_pct))
        assert response.status_code == 200, response.text
        expected = _library_png(effective, fixture, layer, expected_norm, top_pct)

    assert response.headers["content-type"] == "image/png"
    assert response.headers["cache-control"] == "private, max-age=3600"
    assert response.content == expected
    image = Image.open(io.BytesIO(response.content))
    assert image.mode == "RGBA"
    assert image.size == (fixture.grid.cols, fixture.grid.rows)


def test_png_defaults_equal_explicit_defaults(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path) as (client, fixture, _):
        bare = client.get(_png_url(fixture.inference_id))
        explicit = client.get(_png_url(fixture.inference_id, layer="attention", norm="rank", top_pct=100))
    assert bare.status_code == 200
    assert bare.content == explicit.content
    assert bare.headers["etag"] == explicit.headers["etag"]


def test_png_etag_304_after_fresh_check(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path) as (client, fixture, _):
        url = _png_url(fixture.inference_id, layer="attention", norm="rank", top_pct=100)
        first = client.get(url)
        assert first.status_code == 200
        etag = first.headers["etag"]
        assert etag.startswith('"hm1-')

        again = client.get(url, headers={"If-None-Match": etag})
        assert again.status_code == 304
        assert again.content == b""
        assert again.headers["etag"] == etag
        assert again.headers["cache-control"] == "private, max-age=3600"

        # a different parameter set has a different validator
        other = client.get(_png_url(fixture.inference_id, top_pct=10))
        assert other.headers["etag"] != etag

        # touching the slide makes the inference stale: the same validator must never answer 304
        os.utime(wsi_path, ns=(1, 1))
        stale = client.get(url, headers={"If-None-Match": etag})
        assert stale.status_code == 409
        assert stale.json()["error"]["code"] == "stale_inference"


def test_top_pct_threshold(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path) as (client, fixture, effective):
        response = client.get(_png_url(fixture.inference_id, top_pct=10))
        assert response.status_code == 200
        att = load_inference_attention(effective.resolved_processed_dir, fixture.slide_id, fixture.inference_id)
        manifest = load_patch_manifest(effective.resolved_processed_dir / fixture.slide_id / fixture.extraction_id)
        grid = grid_from_manifest(manifest)
        cells = cell_indices(grid, att.x_level0, att.y_level0)

    rgba = np.asarray(Image.open(io.BytesIO(response.content)))
    opaque = int((rgba[..., 3] == 255).sum())
    n = fixture.patch_count
    assert opaque == math.ceil(n * 0.1)
    least = int(cells[fixture.low_patch_index])
    row, col = divmod(least, grid.cols)
    assert rgba[row, col, 3] == 0
    peak_row, peak_col = divmod(int(cells[fixture.peak_patch_index]), grid.cols)
    assert rgba[peak_row, peak_col, 3] == 255


def test_contribution_layer_ok_and_409_without(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path, with_class_contribution=True) as (client, fixture, _):
        ok = client.get(_png_url(fixture.inference_id, layer="contribution:LUAD"))
        assert ok.status_code == 200
        assert ok.headers["content-type"] == "image/png"

    with seeded_client(settings, wsi_path, with_class_contribution=False) as (client, fixture, _):
        plain = client.get(_png_url(fixture.inference_id, layer="contribution:LUAD"))
        assert plain.status_code == 409
        error = plain.json()["error"]
        assert error["code"] == "heatmap_unavailable"
        assert error["detail"] == "no_class_contribution"
        # the attention layer is still served for the same result
        assert client.get(_png_url(fixture.inference_id)).status_code == 200


def test_invalid_params_422(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path) as (client, fixture, _):
        unknown_class = client.get(_png_url(fixture.inference_id, layer="contribution:XYZ"))
        assert unknown_class.status_code == 422
        assert unknown_class.json()["error"]["code"] == "invalid_heatmap_params"

        for bad in (
            {"norm": "bogus"},
            {"top_pct": 30},
            {"layer": "a/b"},
            {"layer": "contribution:"},
            {"layer": "nothing"},
        ):
            response = client.get(_png_url(fixture.inference_id, **bad))
            assert response.status_code == 422, bad
            assert isinstance(response.json()["detail"], list), bad  # FastAPI's default 422 body


def test_heatmap_unavailable_when_attention_missing(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path, write_attention=False) as (client, fixture, _):
        response = client.get(_png_url(fixture.inference_id))
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "heatmap_unavailable"
    assert error["detail"] == "attention_missing"
