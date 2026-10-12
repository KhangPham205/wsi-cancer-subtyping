"""DATA-06 API part: TCGA barcodes, GDC UUIDs and file names never reach an API body.

SYNTHETIC identifiers only ("TCGA-Z9-A001" is not an assigned tissue-source site).
D-49: the registry shows ``TCGA slide <8 hex>``; D-50: every GET route is scanned.
"""

from __future__ import annotations

from pathlib import Path

from wsi_ai.privacy import scan_public_payload

from tests.conftest import make_pyramidal_tiff

UUID = "0f1e2d3c-4b5a-4968-8778-695a4b3c2d1e"
BARCODE = "TCGA-Z9-A001"
TCGA_FILE_NAME = f"{BARCODE}-01Z-00-DX1.{UUID.upper()}.tif"


def make_tcga_fixture(data_dir: Path) -> Path:
    """Synthetic slide in the final Phase 6 layout: ``tcga_nsclc/slides/<uuid>/<barcode>.<UUID>.tif``."""
    slide_dir = data_dir / "tcga_nsclc" / "slides" / UUID
    slide_dir.mkdir(parents=True)
    return make_pyramidal_tiff(slide_dir / TCGA_FILE_NAME, base=1024, num_levels=3)


def test_tcga_display_name_redacted_in_list_and_metadata(data_dir: Path, client) -> None:
    make_tcga_fixture(data_dir)
    listing = client.get("/api/slides")
    assert listing.status_code == 200
    slides = listing.json()
    assert len(slides) == 1
    slide_id = slides[0]["slide_id"]
    assert slides[0]["display_name"] == f"TCGA slide {slide_id[6:14]}"

    meta = client.get(f"/api/slides/{slide_id}")
    assert meta.status_code == 200
    assert meta.json()["display_name"] == f"TCGA slide {slide_id[6:14]}"

    assert scan_public_payload(listing.json()) == []
    assert scan_public_payload(meta.json()) == []
    for text in (listing.text, meta.text):
        assert BARCODE.lower() not in text.lower()
        assert UUID not in text.lower()
        assert TCGA_FILE_NAME.lower() not in text.lower()


def test_non_tcga_names_unchanged(data_dir: Path, client) -> None:
    make_pyramidal_tiff(data_dir / "sample-a.tif", base=1024, num_levels=3)
    make_tcga_fixture(data_dir)
    names = [s["display_name"] for s in client.get("/api/slides").json()]
    assert len(names) == 2
    assert names[0] == "sample-a"  # plain stem, and it sorts before the redacted name
    assert names[1].startswith("TCGA slide ")
