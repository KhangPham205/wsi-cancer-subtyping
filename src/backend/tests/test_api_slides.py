"""API: health, slide listing, metadata, error handling."""

from __future__ import annotations

from importlib import metadata
from pathlib import Path

from tests.conftest import make_corrupt_svs


def test_health(client) -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["openslide_version"] is not None
    assert isinstance(body["slides_count"], int)
    assert "data_dir" not in body  # HYG-03 / D-15: no host path in /api/health
    assert isinstance(body["app_version"], str) and body["app_version"]
    assert body["data_dir_ok"] is True
    assert set(body) == {"status", "openslide_version", "slides_count", "app_version", "data_dir_ok"}


def test_health_reports_app_version(client) -> None:
    body = client.get("/api/health").json()
    assert body["app_version"] == metadata.version("wsi-backend")


def test_health_data_dir_ok_false_when_dir_missing(data_dir: Path, client) -> None:
    data_dir.rmdir()
    body = client.get("/api/health").json()
    assert body["data_dir_ok"] is False
    assert body["slides_count"] == 0
    assert str(data_dir) not in str(body)


def test_list_slides_empty(data_dir: Path, client) -> None:
    resp = client.get("/api/slides")
    assert resp.status_code == 200
    assert resp.json() == []


def test_list_slides_with_wsi(client, wsi_path) -> None:
    resp = client.get("/api/slides")
    assert resp.status_code == 200
    slides = resp.json()
    assert len(slides) == 1
    s = slides[0]
    assert s["slide_id"].startswith("slide_")
    assert s["display_name"] == "sample"
    assert s["file_size_bytes"] > 0
    assert s["status"] == "ready"


def test_metadata_schema(client, wsi_path, slide_id) -> None:
    resp = client.get(f"/api/slides/{slide_id}")
    assert resp.status_code == 200
    m = resp.json()
    assert m["slide_id"] == slide_id
    assert m["width"] == 4096 and m["height"] == 4096
    assert m["level_count"] >= 1
    assert m["level_dimensions"][0] == [4096, 4096]
    assert len(m["level_downsamples"]) == m["level_count"]
    assert m["dzi_url"] == f"/api/slides/{slide_id}/slide.dzi"
    # mpp / objective_power may be null for generic TIFFs — must be null or float.
    for k in ("mpp_x", "mpp_y", "objective_power"):
        assert m[k] is None or isinstance(m[k], (int, float))


def test_metadata_unknown_slide(client) -> None:
    resp = client.get("/api/slides/slide_nope0000000000")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "slide_not_found"


def test_metadata_corrupt(client, data_dir: Path) -> None:
    make_corrupt_svs(data_dir / "broken.svs")
    resp = client.get("/api/slides")
    sid = resp.json()[0]["slide_id"]
    r = client.get(f"/api/slides/{sid}")
    assert r.status_code in (422, 500)
    assert r.json()["error"]["code"] in ("slide_unsupported", "slide_corrupted")
