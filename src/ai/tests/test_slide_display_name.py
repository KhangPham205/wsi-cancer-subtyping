"""D-49: ``public_display_name`` redacts TCGA barcodes and GDC UUIDs (DATA-06).

SYNTHETIC identifiers only ("TCGA-Z9-A001" is not an assigned tissue-source site).
"""

from __future__ import annotations

from wsi_ai.slide_identity import compute_slide_id, public_display_name

UUID = "0f1e2d3c-4b5a-4968-8778-695a4b3c2d1e"
TCGA_REL = f"tcga_nsclc/slides/{UUID}/TCGA-Z9-A001-01Z-00-DX1.{UUID.upper()}.tif"


def test_tcga_barcode_redacted() -> None:
    sid = compute_slide_id(TCGA_REL)
    name = public_display_name(TCGA_REL, sid)
    assert name == f"TCGA slide {sid[6:14]}"
    assert "TCGA-Z9" not in name and UUID not in name.lower()


def test_uuid_only_redacted() -> None:
    rel = f"other/{UUID}/scan.tif"
    sid = compute_slide_id(rel)
    assert public_display_name(rel, sid) == f"Slide {sid[6:14]}"


def test_cmu1_unchanged() -> None:
    sid = compute_slide_id("CMU-1.svs")
    assert public_display_name("CMU-1.svs", sid) == "CMU-1"
    # A backslash-separated relative path is treated like "/".
    rel = f"tcga_nsclc\\slides\\{UUID}\\scan.tif"
    sid2 = compute_slide_id("x.tif")
    assert public_display_name(rel, sid2) == f"Slide {sid2[6:14]}"
    assert public_display_name("folder\\CMU-1.svs", sid) == "CMU-1"


def test_barcode_wins_over_uuid_and_matches_in_directory_part() -> None:
    rel = f"TCGA-Z9-A001/{UUID}/plain.tif"
    sid = compute_slide_id(rel)
    assert public_display_name(rel, sid) == f"TCGA slide {sid[6:14]}"


def test_non_ascii_stem_unchanged() -> None:
    sid = compute_slide_id("Lam-dong-đồng-1.svs")
    assert public_display_name("Lam-dong-đồng-1.svs", sid) == "Lam-dong-đồng-1"
