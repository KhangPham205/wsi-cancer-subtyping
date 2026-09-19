"""API: DZI XML and tile serving, including invalid coordinates and ETag."""

from __future__ import annotations

import xml.etree.ElementTree as ET

JPEG_MAGIC = b"\xff\xd8\xff"


def _dzi(client, slide_id: str) -> ET.Element:
    resp = client.get(f"/api/slides/{slide_id}/slide.dzi")
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("application/xml")
    return ET.fromstring(resp.content)


def _dz_level_count(client, slide_id: str) -> int:
    with client.app.state.manager.lease(slide_id) as entry:
        return entry.dzg.level_count


def test_dzi_xml_valid(client, wsi_path, slide_id) -> None:
    root = _dzi(client, slide_id)
    assert root.tag.endswith("}Image") or root.tag == "Image"
    assert root.get("TileSize") == "254"
    assert root.get("Overlap") == "1"
    assert root.get("Format") == "jpeg"
    size = next((c for c in root if c.tag.endswith("}Size") or c.tag == "Size"), None)
    assert size is not None
    assert int(size.get("Width")) == 4096
    assert int(size.get("Height")) == 4096


def test_valid_low_tile(client, wsi_path, slide_id) -> None:
    _dzi(client, slide_id)  # ensure openable
    resp = client.get(f"/api/slides/{slide_id}/slide_files/0/0_0.jpeg")
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"] == "image/jpeg"
    assert resp.content[:3] == JPEG_MAGIC
    assert "etag" in {k.lower() for k in resp.headers}


def test_valid_high_tile(client, wsi_path, slide_id) -> None:
    top = _dz_level_count(client, slide_id) - 1
    resp = client.get(f"/api/slides/{slide_id}/slide_files/{top}/0_0.jpeg")
    assert resp.status_code == 200, resp.text
    assert resp.content[:3] == JPEG_MAGIC


def test_invalid_level(client, wsi_path, slide_id) -> None:
    top = _dz_level_count(client, slide_id)
    resp = client.get(f"/api/slides/{slide_id}/slide_files/{top}/0_0.jpeg")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "tile_out_of_bounds"


def test_invalid_col_row(client, wsi_path, slide_id) -> None:
    # Level 0 has a small grid; request a huge column.
    resp = client.get(f"/api/slides/{slide_id}/slide_files/0/99999_99999.jpeg")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "tile_out_of_bounds"


def test_malformed_tile(client, wsi_path, slide_id) -> None:
    resp = client.get(f"/api/slides/{slide_id}/slide_files/0/not_a_tile.jpeg")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "invalid_tile_coordinate"


def test_etag_304(client, wsi_path, slide_id) -> None:
    r1 = client.get(f"/api/slides/{slide_id}/slide_files/0/0_0.jpeg")
    etag = r1.headers["etag"]
    r2 = client.get(
        f"/api/slides/{slide_id}/slide_files/0/0_0.jpeg",
        headers={"If-None-Match": etag},
    )
    assert r2.status_code == 304


def test_dzi_unknown_slide(client) -> None:
    resp = client.get("/api/slides/slide_nope0000000000/slide.dzi")
    assert resp.status_code == 404
