"""Explainability routes: attention summary, heatmap PNG and per-cell values (Phase 10, plan 10-17, D-08..D-14).

Every test seeds a synthetic inference with ``write_synthetic_inference`` into an isolated ``tmp_path`` (the shared
``settings`` fixture puts every data directory there), so nothing touches the real ``data/`` tree. The numbers are
alignment and plumbing checks on a synthetic fixture, never model performance.
"""

from __future__ import annotations

import gzip
import io
import json
import math
import os
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import numpy as np
import openslide
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from wsi_ai.imaging.patch_extraction import read_patch
from wsi_ai.imaging.tissue_detection import read_thumbnail
from wsi_ai.imaging.patch_manifest import load_patch_manifest
from wsi_ai.inference.results import INFERENCE_RESULT, inference_dir
from wsi_ai.inference.synthetic_fixture import SyntheticInferenceFixture, write_synthetic_inference
from wsi_ai.models.model_registry import MODEL_UNAVAILABLE_MESSAGE
from wsi_ai.privacy import scan_public_payload
from wsi_ai.visualization.heatmap import (
    WATERMARK_OFFSET,
    cell_indices,
    compose_overview,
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
from tests.conftest import make_pyramidal_tiff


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

    assert scan_public_payload(body) == []  # R-28: no path, barcode, GDC UUID or URL outside an allowed field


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


# --------------------------------------------------------------------------- attention/cells
def _cells_url(inference_id: str, **params: Any) -> str:
    query = "&".join(f"{key}={value}" for key, value in params.items())
    return f"/api/inference/{inference_id}/attention/cells" + (f"?{query}" if query else "")


def _overview_url(inference_id: str, **params: Any) -> str:
    query = "&".join(f"{key}={value}" for key, value in params.items())
    return f"/api/inference/{inference_id}/overview.jpg" + (f"?{query}" if query else "")


def _patch_url(inference_id: str, patch_index: int, **params: Any) -> str:
    query = "&".join(f"{key}={value}" for key, value in params.items())
    return f"/api/inference/{inference_id}/patches/{patch_index}/image" + (f"?{query}" if query else "")


#: Every explainability route; the guard tests below run against all five (10-20 extends the three of 10-17).
ALL_ROUTES = ["summary", "heatmap.png", "cells", "overview.jpg", "patches/0/image"]


def _route_urls(inference_id: str) -> dict[str, str]:
    return {
        "summary": _summary_url(inference_id),
        "heatmap.png": _png_url(inference_id),
        "cells": _cells_url(inference_id),
        "overview.jpg": _overview_url(inference_id),
        "patches/0/image": _patch_url(inference_id, 0),
    }


def _raw_body(client: TestClient, url: str, accept_encoding: str) -> tuple[int, dict[str, str], bytes]:
    """The body bytes as sent on the wire (httpx would transparently gunzip ``response.content``)."""
    with client.stream("GET", url, headers={"Accept-Encoding": accept_encoding}) as response:
        return response.status_code, dict(response.headers), b"".join(response.iter_raw())


def test_cells_payload_and_gzip(settings: Settings, wsi_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []
    real_compress = gzip.compress

    def spy(data: bytes, *args: Any, **kwargs: Any) -> bytes:
        calls.append(len(data))
        return real_compress(data, *args, **kwargs)

    monkeypatch.setattr(gzip, "compress", spy)
    with seeded_client(settings, wsi_path) as (client, fixture, effective):
        url = _cells_url(fixture.inference_id)
        att = load_inference_attention(effective.resolved_processed_dir, fixture.slide_id, fixture.inference_id)
        manifest = load_patch_manifest(effective.resolved_processed_dir / fixture.slide_id / fixture.extraction_id)
        grid = grid_from_manifest(manifest)

        status, headers, wire = _raw_body(client, url, "gzip")
        assert status == 200
        assert headers["content-encoding"] == "gzip"
        assert "Accept-Encoding" in [v.strip() for v in headers["vary"].split(",")]
        assert headers["cache-control"] == "private, no-cache"
        assert headers["etag"].startswith('"hm1-')
        assert wire[:2] == b"\x1f\x8b"
        payload = json.loads(gzip.decompress(wire))

        # the client-visible (decoded) body is the same document
        decoded = client.get(url, headers={"Accept-Encoding": "gzip"})
        assert decoded.json() == payload

        status, id_headers, identity = _raw_body(client, url, "identity")
        assert status == 200
        assert "content-encoding" not in id_headers
        assert "Accept-Encoding" in [v.strip() for v in id_headers["vary"].split(",")]
        assert json.loads(identity) == payload
        assert id_headers["etag"] == headers["etag"]

        # an explicit q=0 forbids gzip
        status, q0_headers, _ = _raw_body(client, url, "gzip;q=0, identity")
        assert "content-encoding" not in q0_headers

    assert payload["schema_version"] == "attention-cells/1"
    assert payload["layer"] == "attention"
    assert payload["n"] == fixture.patch_count
    assert (payload["cols"], payload["rows"]) == (grid.cols, grid.rows)
    for name in ("cell", "rank", "value"):
        assert len(payload[name]) == fixture.patch_count
    assert payload["cell"] == [int(c) for c in cell_indices(grid, att.x_level0, att.y_level0)]
    assert payload["rank"] == [int(r) for r in descending_rank(att.attention)]
    peak = fixture.peak_patch_index
    assert payload["value"][peak] == float(f"{float(att.attention[peak]):.6g}")
    assert payload["rank"][peak] == 1
    assert len(calls) == 1, "the gzip body must be compressed once and served from the cache afterwards"


def test_cells_contribution_layer(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path) as (client, fixture, effective):
        response = client.get(_cells_url(fixture.inference_id, layer="contribution:LUAD"))
        assert response.status_code == 200
        att = load_inference_attention(effective.resolved_processed_dir, fixture.slide_id, fixture.inference_id)
        expected, _ = layer_values(att, "contribution:LUAD")
        unknown = client.get(_cells_url(fixture.inference_id, layer="contribution:XYZ"))
        malformed = client.get(_cells_url(fixture.inference_id, layer="a/b"))
    payload = response.json()
    assert payload["layer"] == "contribution:LUAD"
    assert payload["value"] == [float(f"{float(v):.6g}") for v in expected]
    assert payload["value"] != [float(f"{float(v):.6g}") for v in att.attention], "not the attention layer"
    assert unknown.status_code == 422 and unknown.json()["error"]["code"] == "invalid_heatmap_params"
    assert malformed.status_code == 422 and isinstance(malformed.json()["detail"], list)


# --------------------------------------------------------------------------- guards on all three routes
@pytest.mark.parametrize("route", ALL_ROUTES)
def test_stale_inference_409_all_routes(settings: Settings, wsi_path: Path, route: str) -> None:
    with seeded_client(settings, wsi_path) as (client, fixture, _):
        url = _route_urls(fixture.inference_id)[route]
        fresh = client.get(url)
        assert fresh.status_code == 200
        os.utime(wsi_path, ns=(1, 1))
        stale = client.get(url, headers={"If-None-Match": fresh.headers["etag"]})
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "stale_inference"
    assert str(wsi_path) not in stale.text


@pytest.mark.parametrize("route", ALL_ROUTES)
def test_hidden_synthetic_404_before_stale_check(settings: Settings, wsi_path: Path, route: str) -> None:
    with seeded_client(settings, wsi_path, allow_synthetic=False) as (client, fixture, _):
        os.utime(wsi_path, ns=(1, 1))  # also stale: a 409 would reveal that the hidden result exists
        response = client.get(_route_urls(fixture.inference_id)[route], headers={"If-None-Match": '"hm1-0"'})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "model_unavailable"


@pytest.mark.parametrize("route", ALL_ROUTES)
def test_synthetic_result_hidden_without_flag(settings: Settings, wsi_path: Path, route: str) -> None:
    with seeded_client(settings, wsi_path, allow_synthetic=False) as (client, fixture, _):
        response = client.get(_route_urls(fixture.inference_id)[route])
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "model_unavailable"
    assert error["detail"] == MODEL_UNAVAILABLE_MESSAGE


@pytest.mark.parametrize("route", ALL_ROUTES)
def test_extraction_id_revalidated(settings: Settings, wsi_path: Path, route: str) -> None:
    with seeded_client(settings, wsi_path) as (client, fixture, effective):
        result_path = (
            inference_dir(effective.resolved_processed_dir, fixture.slide_id, fixture.inference_id) / INFERENCE_RESULT
        )
        result = json.loads(result_path.read_text())
        result["extraction_id"] = "../x"
        result_path.write_text(json.dumps(result))
        response = client.get(_route_urls(fixture.inference_id)[route])
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "inference_not_found"
    assert "../x" not in response.text


@pytest.mark.parametrize("route", ALL_ROUTES)
@pytest.mark.parametrize("bad_id", ["inf_" + "0" * 16, "abc"])
def test_unknown_and_invalid_ids(settings: Settings, wsi_path: Path, route: str, bad_id: str) -> None:
    with seeded_client(settings, wsi_path) as (client, _fixture, _):
        response = client.get(_route_urls(bad_id)[route], headers={"If-None-Match": '"hm1-0"'})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "inference_not_found"


# --------------------------------------------------------------------------- determinism
def test_summary_ordering_deterministic(settings: Settings, wsi_path: Path) -> None:
    """Tied attention values (the synthetic floor) order by the lower patch index, and repeats are byte-identical."""
    with seeded_client(settings, wsi_path) as (client, fixture, effective):
        url = _summary_url(fixture.inference_id, k=32, bottom=16)
        first = client.get(url)
        second = client.get(url)
        att = load_inference_attention(effective.resolved_processed_dir, fixture.slide_id, fixture.inference_id)
        # a cold app (empty caches) on the same artifacts must produce the same bytes
        with TestClient(create_app(effective)) as cold_client:
            cold = cold_client.get(url)

    assert first.status_code == 200
    assert first.content == second.content == cold.content
    assert first.headers["etag"] == second.headers["etag"] == cold.headers["etag"]

    values = [float(v) for v in att.attention]
    order = sorted(range(len(values)), key=lambda i: (-values[i], i))
    ascending = sorted(range(len(values)), key=lambda i: (values[i], i))
    body = first.json()
    assert [e["patch_index"] for e in body["top_k"]] == order[:32]
    assert [e["patch_index"] for e in body["bottom_k"]] == ascending[:16]
    bottom_values = [e["attention"] for e in body["bottom_k"]]
    assert len(set(bottom_values)) < len(bottom_values), "the fixture must contain tied bottom values"
    for previous, current in zip(body["bottom_k"], body["bottom_k"][1:]):
        if previous["attention"] == current["attention"]:
            assert previous["patch_index"] < current["patch_index"]


def test_etags_differ_per_route_and_params(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path) as (client, fixture, _):
        etags = {
            client.get(_summary_url(fixture.inference_id)).headers["etag"],
            client.get(_summary_url(fixture.inference_id, k=9)).headers["etag"],
            client.get(_png_url(fixture.inference_id)).headers["etag"],
            client.get(_cells_url(fixture.inference_id)).headers["etag"],
            client.get(_cells_url(fixture.inference_id, layer="contribution:LUAD")).headers["etag"],
        }
    assert len(etags) == 5


# --------------------------------------------------------------------------- patch thumbnails (10-20, D-16)
def _expected_patch_jpeg(effective: Settings, fixture: SyntheticInferenceFixture, wsi_path: Path, index: int, size: int):
    """The patch as the documented pipeline produces it: read_patch -> LANCZOS (only if larger) -> JPEG q85 -> decode."""
    manifest = load_patch_manifest(effective.resolved_processed_dir / fixture.slide_id / fixture.extraction_id)
    osr = openslide.OpenSlide(str(wsi_path))
    try:
        image = read_patch(osr, manifest.patch_record(index), manifest.read_config())
    finally:
        osr.close()
    if image.width > size or image.height > size:
        image = image.resize((size, size), Image.LANCZOS)
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="JPEG", quality=85)
    return np.asarray(Image.open(io.BytesIO(buffer.getvalue())).convert("RGB"), dtype=np.int16)


def _mean_abs_diff(a: np.ndarray, b: np.ndarray) -> float:
    assert a.shape == b.shape
    return float(np.abs(a - b).mean())


def test_patch_image_after_restart(settings: Settings, wsi_path: Path) -> None:
    """A freshly created app (empty in-memory state) serves the patch from the persisted manifest (fixes F4)."""
    index = 3
    with seeded_client(settings, wsi_path) as (client, fixture, effective):
        first = client.get(_patch_url(fixture.inference_id, index))
        assert first.status_code == 200, first.text
    # the first TestClient context has exited: lifespan shutdown ran and every in-memory cache is gone
    with TestClient(create_app(effective)) as restarted:
        second = restarted.get(_patch_url(fixture.inference_id, index))
        assert second.status_code == 200, second.text
        large = restarted.get(_patch_url(fixture.inference_id, index, size=256))
        assert large.status_code == 200

    for response in (first, second):
        assert response.headers["content-type"] == "image/jpeg"
        assert response.headers["cache-control"] == "private, max-age=3600"
        assert response.headers["etag"].startswith('"hm1-')
        assert response.content[:3] == b"\xff\xd8\xff"
    assert first.headers["etag"] == second.headers["etag"]
    decoded = np.asarray(Image.open(io.BytesIO(second.content)).convert("RGB"), dtype=np.int16)
    assert decoded.shape == (128, 128, 3)
    expected = _expected_patch_jpeg(effective, fixture, wsi_path, index, 128)
    assert _mean_abs_diff(decoded, expected) < 3
    # a 128 px patch is never upscaled to 256
    assert Image.open(io.BytesIO(large.content)).size == (128, 128)
    # the in-memory /preview route is a different, untouched surface
    assert "/preview/" not in second.text


def test_patch_image_out_of_range_404(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path) as (client, fixture, _):
        n = fixture.patch_count
        last = client.get(_patch_url(fixture.inference_id, n - 1))
        past = client.get(_patch_url(fixture.inference_id, n), headers={"If-None-Match": '"hm1-0"'})
        far = client.get(_patch_url(fixture.inference_id, n + 10_000))
        negative = client.get(_patch_url(fixture.inference_id, -1))
    assert last.status_code == 200
    for response in (past, far):
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "patch_not_found"
    assert negative.status_code == 422 and isinstance(negative.json()["detail"], list)


# --------------------------------------------------------------------------- overview (10-20, D-15)
SYNTHETIC_WATERMARK = "SYNTHETIC TEST FIXTURE"


def _jpeg_array(data: bytes) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(data)).convert("RGB"), dtype=np.int16)


def _expected_overview(
    effective: Settings,
    fixture: SyntheticInferenceFixture,
    wsi_path: Path,
    *,
    max_size: int,
    watermark: str | None,
    top_pct: int = 100,
) -> np.ndarray:
    """compose_overview of the library thumbnail and the library heatmap (alpha 0.5), through the JPEG q85 pipeline."""
    osr = openslide.OpenSlide(str(wsi_path))
    try:
        thumb = read_thumbnail(osr, max_size)
        level0 = osr.dimensions
    finally:
        osr.close()
    manifest = load_patch_manifest(effective.resolved_processed_dir / fixture.slide_id / fixture.extraction_id)
    rgba = np.asarray(Image.open(io.BytesIO(_library_png(effective, fixture, "attention", "rank", top_pct))))
    image = compose_overview(
        Image.fromarray(thumb), level0, grid_from_manifest(manifest), rgba, alpha=0.5, watermark=watermark
    )
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=85)
    return _jpeg_array(buffer.getvalue())


def _cell_centre_px(fixture: SyntheticInferenceFixture, effective: Settings, patch_index: int, scale: float):
    att = load_inference_attention(effective.resolved_processed_dir, fixture.slide_id, fixture.inference_id)
    cell = int(cell_indices(fixture.grid, att.x_level0, att.y_level0)[patch_index])
    row, col = divmod(cell, fixture.grid.cols)
    x = (fixture.grid.origin_x + (col + 0.5) * fixture.grid.cell_w) * scale
    y = (fixture.grid.origin_y + (row + 0.5) * fixture.grid.cell_h) * scale
    return int(round(y)), int(round(x))


def test_overview_original_and_heatmap(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path) as (client, fixture, effective):
        original = client.get(_overview_url(fixture.inference_id, max_size=256))
        heat = client.get(_overview_url(fixture.inference_id, variant="heatmap", max_size=256, top_pct=10))
        assert original.status_code == 200, original.text
        assert heat.status_code == 200, heat.text
        osr = openslide.OpenSlide(str(wsi_path))
        try:
            thumb = read_thumbnail(osr, 256)
            level0_w = osr.dimensions[0]
        finally:
            osr.close()

    for response in (original, heat):
        assert response.headers["content-type"] == "image/jpeg"
        assert response.headers["cache-control"] == "private, max-age=3600"
        assert response.headers["etag"].startswith('"hm1-')
        assert response.content[:3] == b"\xff\xd8\xff"
    assert original.headers["etag"] != heat.headers["etag"]
    base = _jpeg_array(original.content)
    over = _jpeg_array(heat.content)
    assert base.shape == over.shape == (thumb.shape[0], thumb.shape[1], 3)
    assert _mean_abs_diff(base, thumb.astype(np.int16)) < 3  # the original variant is the thumbnail itself

    scale = thumb.shape[1] / level0_w
    py, px = _cell_centre_px(fixture, effective, fixture.peak_patch_index, scale)
    peak_diff = float(np.abs(base[py - 1 : py + 2, px - 1 : px + 2] - over[py - 1 : py + 2, px - 1 : px + 2]).mean())
    assert peak_diff > 20, "the heatmap must visibly cover the peak cell"
    ly, lx = _cell_centre_px(fixture, effective, fixture.low_patch_index, scale)
    low_diff = float(np.abs(base[ly - 1 : ly + 2, lx - 1 : lx + 2] - over[ly - 1 : ly + 2, lx - 1 : lx + 2]).mean())
    assert low_diff < 3, "a cell outside the top 10 % stays transparent (only JPEG noise)"


def test_overview_synthetic_watermark(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path) as (client, fixture, effective):
        response = client.get(_overview_url(fixture.inference_id, variant="heatmap", max_size=256))
        assert response.status_code == 200, response.text
        marked = _expected_overview(effective, fixture, wsi_path, max_size=256, watermark=SYNTHETIC_WATERMARK)
        plain = _expected_overview(effective, fixture, wsi_path, max_size=256, watermark=None)
    got = _jpeg_array(response.content)
    top = slice(WATERMARK_OFFSET[1], WATERMARK_OFFSET[1] + 14)
    assert float(np.abs(marked[top] - plain[top]).mean()) > 3, "the watermark must be visible in the fixture images"
    assert _mean_abs_diff(got[top], marked[top]) < 3
    assert _mean_abs_diff(got[top], plain[top]) > 3, "the synthetic overview carries the server-side watermark"
    assert _mean_abs_diff(got, marked) < 3


def test_overview_is_cached_by_slide_version_and_size(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path) as (client, fixture, _):
        first = client.get(_overview_url(fixture.inference_id, variant="heatmap", max_size=512))
        again = client.get(_overview_url(fixture.inference_id, variant="heatmap", max_size=512))
        small = client.get(_overview_url(fixture.inference_id, variant="heatmap", max_size=256))
        not_modified = client.get(
            _overview_url(fixture.inference_id, variant="heatmap", max_size=512),
            headers={"If-None-Match": first.headers["etag"]},
        )
    assert first.status_code == again.status_code == small.status_code == 200
    assert first.content == again.content and first.headers["etag"] == again.headers["etag"]
    assert small.headers["etag"] != first.headers["etag"]
    assert Image.open(io.BytesIO(small.content)).width < Image.open(io.BytesIO(first.content)).width
    assert not_modified.status_code == 304 and not_modified.content == b""


def test_overview_contribution_layer(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path) as (client, fixture, _):
        ok = client.get(_overview_url(fixture.inference_id, variant="heatmap", layer="contribution:LUAD", max_size=256))
        unknown = client.get(_overview_url(fixture.inference_id, variant="heatmap", layer="contribution:XYZ"))
    assert ok.status_code == 200
    assert unknown.status_code == 422 and unknown.json()["error"]["code"] == "invalid_heatmap_params"


def test_patch_image_concurrent_requests_identical(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path) as (client, fixture, _):
        barrier = threading.Barrier(8)

        def fetch(index: int):
            barrier.wait(timeout=30)
            response = client.get(_patch_url(fixture.inference_id, index))
            return response.status_code, response.content, response.headers.get("etag")

        with ThreadPoolExecutor(max_workers=8) as pool:
            same = list(pool.map(fetch, [5] * 8))
        barrier = threading.Barrier(8)
        with ThreadPoolExecutor(max_workers=8) as pool:
            different = list(pool.map(fetch, range(8)))

    assert {status for status, _, _ in same} == {200}
    assert len({body for _, body, _ in same}) == 1
    assert len({etag for _, _, etag in same}) == 1
    assert {status for status, _, _ in different} == {200}
    assert len({etag for _, _, etag in different}) == 8
    assert all(body[:3] == b"\xff\xd8\xff" for _, body, _ in different)


def test_image_params_422(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path) as (client, fixture, _):
        bad_urls = [
            _overview_url(fixture.inference_id, max_size=100),
            _overview_url(fixture.inference_id, max_size=4096),
            _overview_url(fixture.inference_id, variant="bogus"),
            _overview_url(fixture.inference_id, variant="heatmap", norm="bogus"),
            _overview_url(fixture.inference_id, variant="heatmap", top_pct=30),
            _patch_url(fixture.inference_id, 0, size=64),
            _patch_url(fixture.inference_id, 0, size="x"),
        ]
        responses = [client.get(url) for url in bad_urls]
        edge = [
            client.get(_overview_url(fixture.inference_id, max_size=256)),
            client.get(_overview_url(fixture.inference_id, max_size=2048)),
        ]
    for url, response in zip(bad_urls, responses):
        assert response.status_code == 422, url
        assert isinstance(response.json()["detail"], list), url
    assert [r.status_code for r in edge] == [200, 200]


# --------------------------------------------------------------------------- gap closure 10-33 (max_size buckets, WR-BE-01)
@pytest.mark.parametrize(
    ("requested", "expected"),
    [(256, 256), (511, 256), (512, 512), (1023, 512), (1024, 1024), (2047, 1024), (2048, 2048)],
)
def test_snap_overview_size_buckets(requested: int, expected: int) -> None:
    from app.services.explainability_service import snap_overview_size

    assert snap_overview_size(requested) == expected


@pytest.mark.parametrize("outside", [255, 2049])
def test_snap_overview_size_rejects_outside_range(outside: int) -> None:
    from app.services.explainability_service import snap_overview_size

    with pytest.raises(ValueError):
        snap_overview_size(outside)


def test_overview_max_size_boundaries_http(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path) as (client, fixture, _):
        inf = fixture.inference_id
        low = client.get(_overview_url(inf, max_size=255))
        high = client.get(_overview_url(inf, max_size=2049))
        b512 = client.get(_overview_url(inf, max_size=512))
        b1000 = client.get(_overview_url(inf, max_size=1000))
        b1024 = client.get(_overview_url(inf, max_size=1024))
        b2047 = client.get(_overview_url(inf, max_size=2047))
        heat512 = client.get(_overview_url(inf, variant="heatmap", max_size=512))
        heat1000 = client.get(_overview_url(inf, variant="heatmap", max_size=1000))
    for response in (low, high):
        assert response.status_code == 422
        assert isinstance(response.json()["detail"], list)
    assert b512.status_code == b1000.status_code == b1024.status_code == b2047.status_code == 200
    assert b1000.content == b512.content and b1000.headers["etag"] == b512.headers["etag"]
    assert b2047.content == b1024.content and b2047.headers["etag"] == b1024.headers["etag"]
    assert b1024.headers["etag"] != b512.headers["etag"]
    assert max(Image.open(io.BytesIO(b1000.content)).size) <= 512
    assert heat1000.content == heat512.content and heat1000.headers["etag"] == heat512.headers["etag"]


def test_summary_304_requires_valid_attention(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path) as (client, fixture, effective):
        url = _summary_url(fixture.inference_id)
        first = client.get(url)
        assert first.status_code == 200
        etag = first.headers["etag"]
        intact = client.get(url, headers={"If-None-Match": etag})
        assert intact.status_code == 304
        attention = inference_dir(effective.resolved_processed_dir, fixture.slide_id, fixture.inference_id) / "attention.h5"
        assert attention.is_file()
        attention.unlink()
        with TestClient(create_app(effective)) as fresh_client:
            gone = fresh_client.get(url, headers={"If-None-Match": etag})
    assert gone.status_code == 409
    assert gone.json()["error"]["code"] == "heatmap_unavailable"


# --------------------------------------------------------------------------- cross-route privacy scan (D-58, R-28)
def test_public_payloads_pass_privacy_scan(settings: Settings, wsi_path: Path) -> None:
    """Every Phase 10 JSON body and error body scans clean with ``wsi_ai.privacy.scan_public_payload``.

    One isolated root holds a healthy inference, one without ``attention.h5``, one whose slide changed after the
    inference, and one each for a missing and an invalid model card. ``url_fields`` is passed only for the
    acknowledgement and the GDC citation of the About-data body.
    """
    effective = settings.model_copy(update={"allow_synthetic_models": True})
    data_dir = effective.resolved_data_dir

    def seed(path: Path, **kwargs: Any) -> SyntheticInferenceFixture:
        return write_synthetic_inference(
            slide_path=path,
            data_dir=data_dir,
            processed_dir=effective.resolved_processed_dir,
            models_dir=effective.resolved_models_dir,
            **kwargs,
        )

    def extra_slide(name: str) -> Path:
        return make_pyramidal_tiff(data_dir / f"{name}.tif", base=1024, num_levels=2)

    healthy = seed(wsi_path)
    noattn = seed(extra_slide("noattn"), write_attention=False)
    stale_path = extra_slide("stale")
    stale = seed(stale_path)
    os.utime(stale_path, ns=(1, 1))
    nocard = seed(extra_slide("nocard"), model_id="synthetic_fixture_nocard", card="missing")
    badcard = seed(extra_slide("badcard"), model_id="synthetic_fixture_badcard", card="invalid")
    hid = healthy.inference_id

    json_urls = [
        f"/api/inference/{hid}/attention/summary",
        f"/api/inference/{hid}/attention/summary?k=32&bottom=16",
        f"/api/inference/{hid}/attention/cells",
        f"/api/inference/{hid}/attention/cells?layer=contribution:LUSC",
        f"/api/inference/{hid}/screening?lang=en",
        f"/api/inference/{hid}/screening?lang=vi",
        f"/api/models/{healthy.model_id}/card",
        "/api/assistant/safety-texts?lang=en",
        "/api/assistant/safety-texts?lang=vi",
    ]
    error_urls = {
        "inference_not_found": (404, "/api/inference/inf_" + "0" * 16 + "/attention/summary"),
        "stale_inference": (409, f"/api/inference/{stale.inference_id}/screening?lang=en"),
        "heatmap_unavailable": (409, f"/api/inference/{noattn.inference_id}/attention/summary"),
        "invalid_heatmap_params": (422, f"/api/inference/{hid}/attention/cells?layer=contribution:XYZ"),
        "model_card_not_found": (404, f"/api/models/{nocard.model_id}/card"),
        "model_card_invalid": (409, f"/api/models/{badcard.model_id}/card"),
    }

    with TestClient(create_app(effective)) as client:
        for url in json_urls:
            response = client.get(url)
            assert response.status_code == 200, (url, response.text)
            assert scan_public_payload(response.json()) == [], url

        about = client.get("/api/about/data")
        assert about.status_code == 200
        assert scan_public_payload(about.json(), url_fields=("acknowledgement", "gdc_citation")) == []

        for code, (status, url) in error_urls.items():
            response = client.get(url)
            assert response.status_code == status, (code, response.text)
            body = response.json()
            assert body["error"]["code"] == code, body
            assert scan_public_payload(body) == [], code

        # FastAPI's own 422 body (a list of validation errors) is public too.
        validation = client.get(f"/api/inference/{hid}/attention/summary?k=0")
        assert validation.status_code == 422
        assert scan_public_payload(validation.json()) == []
