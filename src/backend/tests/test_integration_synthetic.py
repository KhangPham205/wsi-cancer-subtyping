"""End-to-end integration against a synthetic pyramidal TIFF through the API.

This is a real OpenSlide + DeepZoom integration (not a mock): the fixture is a
genuine pyramidal TIFF that OpenSlide opens via its generic-tiff driver, and
tiles are produced by DeepZoomGenerator. It validates the full vertical slice
discovery -> metadata -> DZI -> JPEG tile -> multi-resolution coverage.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

JPEG_MAGIC = b"\xff\xd8\xff"


def test_full_vertical_slice(client, wsi_path) -> None:
    # 1. discovery
    slides = client.get("/api/slides").json()
    assert len(slides) == 1
    sid = slides[0]["slide_id"]

    # 2. metadata
    meta = client.get(f"/api/slides/{sid}").json()
    assert meta["width"] == 4096 and meta["height"] == 4096

    # 3. DZI XML
    dzi = client.get(f"/api/slides/{sid}/slide.dzi")
    assert dzi.status_code == 200
    root = ET.fromstring(dzi.content)
    assert (root.tag.endswith("}Image") or root.tag == "Image") and root.get("Format") == "jpeg"

    # 4. low-resolution tile
    low = client.get(f"/api/slides/{sid}/slide_files/0/0_0.jpeg")
    assert low.status_code == 200 and low.content[:3] == JPEG_MAGIC

    # 5. high-resolution tile (top DZ level)
    with client.app.state.manager.lease(sid) as entry:
        top = entry.dzg.level_count - 1
        cols, rows = entry.dzg.level_tiles[top]
    high = client.get(f"/api/slides/{sid}/slide_files/{top}/{cols-1}_{rows-1}.jpeg")
    assert high.status_code == 200 and high.content[:3] == JPEG_MAGIC

    # 6. intermediate level tile
    mid = (top + 1) // 2
    mid_tile = client.get(f"/api/slides/{sid}/slide_files/{mid}/0_0.jpeg")
    assert mid_tile.status_code == 200 and mid_tile.content[:3] == JPEG_MAGIC


def test_tile_count_at_low_level_is_small(client, wsi_path) -> None:
    """The overview level must not request thousands of tiles."""
    slides = client.get("/api/slides").json()
    sid = slides[0]["slide_id"]
    with client.app.state.manager.lease(sid) as entry:
        cols, rows = entry.dzg.level_tiles[0]
    assert cols * rows < 64, f"overview grid too large: {cols}x{rows}"
