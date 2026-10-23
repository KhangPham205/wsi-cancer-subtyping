"""Integration against a genuine Aperio SVS, if one is present in data/raw.

Mock-based tests cannot prove real SVS compatibility. This module searches the
configured data directory for a real .svs file and, if found, runs the full
metadata/DZI/tile slice against it. If none is present, the test is skipped with
an explicit message — we never claim SVS compatibility from mocks alone.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from tests.settings_factory import assistant_tmp_kwargs

JPEG_MAGIC = b"\xff\xd8\xff"

# Repo data/raw: tests/ -> backend/ -> src/ -> repo root.
REPO_DATA_RAW = Path(__file__).resolve().parents[3] / "data" / "raw"


def _find_real_svs() -> Path | None:
    if not REPO_DATA_RAW.is_dir():
        return None
    for p in sorted(REPO_DATA_RAW.glob("**/*.svs")):
        if p.is_file() and p.stat().st_size > 0:
            return p
    return None


REAL_SVS = _find_real_svs()
pytestmark = pytest.mark.skipif(REAL_SVS is None, reason="No genuine .svs file in data/raw")


@pytest.fixture
def real_client(tmp_path):
    settings = Settings(
        data_dir=REPO_DATA_RAW, max_open_slides=2, openslide_cache_bytes=0,
        processed_dir=tmp_path / "processed", jobs_dir=tmp_path / "jobs", ai_worker_enabled=False,
        **assistant_tmp_kwargs(tmp_path),
    )
    with TestClient(create_app(settings)) as c:
        yield c


def test_real_svs_metadata(real_client) -> None:
    assert REAL_SVS is not None
    slides = real_client.get("/api/slides").json()
    svs_slides = [s for s in slides if s["display_name"].lower().endswith(".svs") or s["display_name"] != ""]
    assert svs_slides, "No slides discovered from real data dir"
    sid = svs_slides[0]["slide_id"]
    meta = real_client.get(f"/api/slides/{sid}").json()
    assert meta["width"] > 0 and meta["height"] > 0
    assert meta["level_count"] >= 1


def test_real_svs_dzi_and_tiles(real_client) -> None:
    assert REAL_SVS is not None
    slides = real_client.get("/api/slides").json()
    sid = slides[0]["slide_id"]
    dzi = real_client.get(f"/api/slides/{sid}/slide.dzi")
    assert dzi.status_code == 200
    # DZI root element is namespaced: {http://schemas.microsoft.com/deepzoom/2008}Image
    assert ET.fromstring(dzi.content).tag.endswith("}Image")
    low = real_client.get(f"/api/slides/{sid}/slide_files/0/0_0.jpeg")
    assert low.status_code == 200 and low.content[:3] == JPEG_MAGIC
